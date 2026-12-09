#!/usr/bin/env python3
# test_open_handlers_issue699.py — open_handlers 추출 회귀 테스트 (Issue699 U4 · 설계 hub-server-modules.md 2.2 U4/3.4)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. server 재노출 — 이동한 객체가 server 와 open_handlers 에서 같은 객체
#   B. 방향 규칙 — open_handlers 는 server 를 import 하지 않는다(hub_core 와 stdlib 만)
#   C. 경로 상수 — EDITOR_SETTING_FILE 은 open_handlers 소유(패치 대상 이전, A 전략).
#      server 본문에는 맨 이름 읽기가 남아 있지 않고(남으면 거짓 green) server.X 는 읽기 호환(__getattr__)
#   D. _platform_key — platform.system() 정규화(Darwin | Windows | Linux)
#   E. _open_cmd — 3축(macOS open / Linux xdg-open / Windows cmd start) 조립 + 에디터 지정
#   F. editor.yml 조회 — _editor_cfg·_default_editor·_editor_app_name·_editor_bin(env override)
#   G. 순수·보조 — _simple_browser_focus_skip 표, _ssh_remote_uri, _focus_editor_cmd, _editor_icon_file(미지원 에디터)
#   H. 실행 — _frontmost_app_window 실패 fail-open, _open_editor_then_uri 가 Popen 두 번(워크스페이스 → URI)
#   I. 단일 정의 — server.py 에 이동한 def 가 남아 있지 않다
#
# 이동 **전에** 먼저 써서 모듈 부재로 red 를 기록했다(Issue699 보고).
# 실행: python3 services/hub/test_open_handlers_issue699.py   (운영 로그 무접촉: FPM_TMP_ROOT 격리)
import os
import re
import stat
import sys
import tempfile
import time
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="open-handlers-test.")
os.environ["FPM_TMP_ROOT"] = os.path.join(_TMP, "root")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import open_handlers  # noqa: E402
import hub_core  # noqa: E402
import server  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


# A. 같은 객체
NAMES = ["_platform_key", "_open_cmd", "_open_target", "_open_editor_then_uri", "_frontmost_app_window",
         "_simple_browser_focus_skip", "_EDITOR_APP_DEFAULT", "_EDITOR_APP_CANDIDATES", "_EDITOR_EXE",
         "_EDITOR_EXE_CANDIDATES", "_editor_cfg", "_default_editor", "_editor_app_name", "_editor_bin",
         "_EDITOR_SESSION_DEEPLINK", "_focus_editor_cmd", "_editor_icon_file", "_ssh_remote_uri"]
for nm in NAMES:
    check(f"A {nm}: server 와 open_handlers 가 같은 객체", getattr(server, nm) is getattr(open_handlers, nm))

# B. 방향 규칙
_src = open(os.path.join(HERE, "open_handlers.py"), encoding="utf-8").read()
check("B open_handlers 는 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server import)", _src, re.M))
_mods = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][\w]*)", _src, re.M))
check("B hub 형제 모듈은 hub_core 만 import", {m for m in _mods if os.path.isfile(os.path.join(HERE, m + ".py"))} <= {"hub_core"})

# C. 경로 상수 소유
_srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
_srv_code = re.sub(r"#.*", "", _srv)
check("C server 본문에 EDITOR_SETTING_FILE/EDITOR_ICON_DIR 맨 이름 읽기 0",
      not re.search(r'''(?<![\w."'])EDITOR_(SETTING_FILE|ICON_DIR)\b''', _srv_code))
check("C server.EDITOR_SETTING_FILE 읽기 호환 = open_handlers 현재 값",
      server.EDITOR_SETTING_FILE == open_handlers.EDITOR_SETTING_FILE and server.EDITOR_ICON_DIR == open_handlers.EDITOR_ICON_DIR)
check("C 기본 경로가 hub_core.HUB_REPO_ROOT 에서 유도",
      open_handlers.EDITOR_SETTING_FILE == os.path.join(hub_core.HUB_REPO_ROOT, "data", "editor.yml")
      and open_handlers.EDITOR_ICON_DIR == os.path.join(HERE, "assets", "editor"))

# D. _platform_key
for sysname, want in [("Darwin", "Darwin"), ("Windows", "Windows"), ("MINGW64_NT-10.0", "Windows"),
                      ("MSYS_NT-10.0", "Windows"), ("CYGWIN_NT-10.0", "Windows"), ("Linux", "Linux"), ("FreeBSD", "Linux")]:
    with mock.patch.object(open_handlers.platform, "system", return_value=sysname):
        check(f"D _platform_key({sysname}) == {want}", server._platform_key() == want)


# E. _open_cmd 3축
def cmd(sysname, which, *a, isfile=False):
    with mock.patch.object(open_handlers.platform, "system", return_value=sysname), \
         mock.patch.object(open_handlers.shutil, "which", side_effect=lambda x: which.get(x)), \
         mock.patch.object(open_handlers.os.path, "isfile", return_value=isfile):
        return server._open_cmd(*a)


w = {"code": "/usr/bin/code"}
check("E Darwin + vscode → open -a 'Visual Studio Code'", cmd("Darwin", {}, "/p", "vscode")[:3] == ["open", "-a", "Visual Studio Code"])
check("E Darwin 에디터 미지정 → open <target>", cmd("Darwin", {}, "/p") == ["open", "/p"])
check("E Linux + vscode → 실행 파일 직접", cmd("Linux", w, "/p", "vscode") == ["/usr/bin/code", "/p"])
check("E Linux 에디터 미지정 → xdg-open", cmd("Linux", {}, "/p") == ["xdg-open", "/p"])
check("E Windows(MSYS) + .cmd → cmd /c 앞붙임", cmd("MSYS_NT-10.0", {"code": "C:/c/code.cmd"}, "/p", "vscode")[:2] == ["cmd", "/c"])
check("E Windows 에디터 미지정 → cmd /c start ''", cmd("Windows", {}, "/p") == ["cmd", "/c", "start", "", "/p"])

# F. editor.yml 조회
_yml = os.path.join(_TMP, "editor.yml")
open(_yml, "w", encoding="utf-8").write("# 주석\ndefault_editor: zed   # 인라인\napp_zed: Zed Preview\nbin_vscode: " + os.path.join(_TMP, "fakecode") + "\n")
_fake = os.path.join(_TMP, "fakecode")
open(_fake, "w").write("#!/bin/sh\n")
os.chmod(_fake, os.stat(_fake).st_mode | stat.S_IXUSR)
_orig_file = open_handlers.EDITOR_SETTING_FILE
try:
    open_handlers.EDITOR_SETTING_FILE = _yml
    check("F _editor_cfg: 키 조회·인라인 주석 제거", server._editor_cfg("default_editor") == "zed")
    check("F _editor_cfg: 부재 키 → default", server._editor_cfg("nope", "x") == "x")
    check("F _default_editor: yml 값(zed)", server._default_editor() == "zed")
    check("F _editor_app_name: app_<ed> override", server._editor_app_name("zed") == "Zed Preview")
    check("F _editor_app_name: 기본 표시 이름", server._editor_app_name("vscode") == "Visual Studio Code")
    with mock.patch.dict(os.environ, {"FPM_EDITOR_BIN_VSCODE": ""}):
        check("F _editor_bin: editor.yml bin_<ed> 사용", server._editor_bin("vscode") == _fake)
    with mock.patch.dict(os.environ, {"FPM_EDITOR_BIN_VSCODE": _fake}):
        check("F _editor_bin: env override 우선", server._editor_bin("vscode") == _fake)
    check("F _editor_bin: 미지 에디터 → ''", server._editor_bin("emacs") == "")
    open_handlers.EDITOR_SETTING_FILE = os.path.join(_TMP, "absent.yml")
    check("F 파일 부재 → _default_editor vscode", server._default_editor() == "vscode")
    check("F server.EDITOR_SETTING_FILE 도 패치 값을 따라간다(__getattr__)", server.EDITOR_SETTING_FILE == os.path.join(_TMP, "absent.yml"))
finally:
    open_handlers.EDITOR_SETTING_FILE = _orig_file

# G. 순수·보조
S = server._simple_browser_focus_skip
check("G focus never", S("never", "Code", "x", "/a/b") == "focus-never")
check("G focus always → 진행", S("always", "Code", "x", "/a/b") == "")
check("G gate + Zed 전면 → zed-frontmost", S("gate", "Zed", "", "/a/b") == "zed-frontmost")
check("G gate + iTerm 전면 → 진행", S("gate", "iTerm2", "", "/a/b") == "")
check("G gate + VSCode 전면·owner 창 → 진행", S("gate", "Code", "Issue.md — b", "/a/b") == "")
check("G gate + VSCode 전면·타 프로젝트 → not-frontmost", S("gate", "Code", "Issue.md — zzz", "/a/b") == "not-frontmost")
check("G _ssh_remote_uri", server._ssh_remote_uri("/home/u/p", "gl") == "vscode-remote://ssh-remote+gl/home/u/p")
with mock.patch.object(open_handlers.platform, "system", return_value="Darwin"):
    check("G _focus_editor_cmd Darwin → open -a <앱>", server._focus_editor_cmd("zed", "/p") == ["open", "-a", "Zed"])
with mock.patch.object(open_handlers.platform, "system", return_value="Linux"), \
     mock.patch.object(open_handlers.shutil, "which", side_effect=lambda x: None):
    check("G _focus_editor_cmd Linux(실행 파일 미탐지) → xdg-open 폴백", server._focus_editor_cmd("emacs", "/p") == ["xdg-open", "/p"])
check("G _editor_icon_file 미지원 에디터 → ''", server._editor_icon_file("emacs") == "")
check("G _EDITOR_SESSION_DEEPLINK 능력표", server._EDITOR_SESSION_DEEPLINK == {"vscode": True, "zed": False})

# H. 실행
with mock.patch.object(open_handlers.subprocess, "run", side_effect=OSError("boom")):
    check("H _frontmost_app_window: 실패 → ('', '') fail-open", server._frontmost_app_window() == ("", ""))
_ok = mock.Mock(returncode=0, stdout="Code\tIssue.md — b\n", stderr="")
with mock.patch.object(open_handlers.subprocess, "run", return_value=_ok):
    check("H _frontmost_app_window: 정상 파싱", server._frontmost_app_window() == ("Code", "Issue.md — b"))
calls = []
with mock.patch.object(open_handlers.subprocess, "Popen", side_effect=lambda c, **k: calls.append(c)):
    server._open_editor_then_uri("/p", "vscode", "vscode://x/open", delay=0.0)
    for _ in range(50):
        if len(calls) >= 2:
            break
        time.sleep(0.02)
check("H _open_editor_then_uri: Popen 2회(워크스페이스 → URI)", len(calls) == 2 and calls[1][-1] == "vscode://x/open" and calls[0][-1] == "/p")
calls2 = []
with mock.patch.object(open_handlers.subprocess, "Popen", side_effect=OSError("nope")):
    server._open_target("/p", None, "t")    # 예외를 삼키지 않고 로그로 — 던지지 않아야 한다
check("H _open_target: Popen 실패해도 던지지 않는다(로그)", True)

# I. 단일 정의
for nm in ["_platform_key", "_open_cmd", "_open_target", "_open_editor_then_uri", "_frontmost_app_window",
           "_simple_browser_focus_skip", "_editor_cfg", "_default_editor", "_editor_app_name", "_editor_bin",
           "_focus_editor_cmd", "_editor_icon_file", "_ssh_remote_uri"]:
    check(f"I server.py 에 def {nm} 없음(단일 정의)", not re.search(r"^def " + nm + r"\(", _srv, re.M))

print(f"\n결과: ok={PASS} fail={FAIL}")
sys.exit(1 if FAIL else 0)
