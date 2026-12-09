#!/usr/bin/env python3
# test_session_face_issue771.py — Issue771 회귀 테스트: Orca 세션 문서 헤더 세션 버튼 = Orca 아이콘 · «Orca 에서 이 세션 열기»
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. 판정 단일 지점 `_session_face(sid)` → (표시 호스트, 열기 가능) — orca 세션은 ("orca", 능력표 native 여부)
#   B. 헤더 렌더 — orca 면 Orca 아이콘(/editor-icon/orca.png) · 배지 폴백 · «Orca 에서 이 세션 열기» · data-editor=orca
#   C. 능력표 open_session 이 native 가 아니면 종전 규칙(아이콘만 · 앱 포커스 문구)
#   D. VSCode/Zed/terminal 세션 헤더 불변(terminal 은 기본 에디터 얼굴 — 세션 버튼 대상 호스트가 아니다)
#   E. md 문서·라이브 뷰 두 serve 경로가 같은 판정(_session_face)을 쓴다
#   F. /editor-icon/orca.png 가 Orca 앱 번들에서 생성 가능한 이름이다
#
# 실행: python3 plugins/fpm-core/services/hub/test_session_face_issue771.py
import inspect
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("HOST_CAPS_FILE", None)
import server  # noqa: E402
import md_shell  # noqa: E402
import open_handlers  # noqa: E402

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


H = "h771"
server.sessions[(H, "sid-orca")] = {"capabilities": {"host": "orca", "orca_terminal": "term_x"}}
server.sessions[(H, "sid-vs")] = {"capabilities": {"entrypoint": "claude-vscode"}}
server.sessions[(H, "sid-zed")] = {"capabilities": {"entrypoint": "sdk-ts", "editor": "zed"}}
server.sessions[(H, "sid-term")] = {"capabilities": {"entrypoint": "cli"}}

print("A. 판정 단일 지점")
face = getattr(server, "_session_face", None)
check("_session_face 존재", callable(face))
if callable(face):
    check("orca 세션 → (orca, 열기 가능)", face("sid-orca") == ("orca", True))
    check("vscode 세션 → 종전 (vscode, True)", face("sid-vs") == ("vscode", True))
    check("zed 세션 → 종전 (zed, False)", face("sid-zed") == ("zed", False))
    ed_t, can_t = face("sid-term")
    check("terminal 세션 → 기본 에디터 얼굴 · 열기 불가", can_t is False and ed_t in ("vscode", "zed"))
    check("_session_open_mode 는 불변(orca → 기본 에디터 · False)",
          server._session_open_mode("sid-orca")[1] is False and server._session_open_mode("sid-orca")[0] in ("vscode", "zed"))

print("B. 헤더 렌더 — orca")
h = md_shell.render_header("t", "/p", "p", "sid-orca", editor="orca", can_open=True)
check("Orca 아이콘 src", 'src="/editor-icon/orca.png"' in h)
check("data-editor=orca", 'data-editor="orca"' in h)
check("«Orca 에서 이 세션 열기» 툴팁", "Orca 에서 이 세션 열기" in h)
check("VSCode 문구 없음", "VSCode" not in h)
check("배지 폴백 문자(Orca)", 'data-fallback="\U0001F40B"' in h)
check("열기 버튼 문구", "열기</a>" in h)

print("C. 능력표가 native 가 아니면 종전 규칙")
h2 = md_shell.render_header("t", "/p", "p", "sid-orca", editor="orca", can_open=False)
check("아이콘만(열기 문구 없음)", "열기</a>" not in h2 and 'data-open="0"' in h2)
check("앱 이동 문구", "Orca 앱으로 이동" in h2)

print("D. 다른 호스트 헤더 불변")
hv = md_shell.render_header("t", "/p", "p", "sid-vs", editor="vscode", can_open=True)
check("vscode: 아이콘·툴팁 불변", 'src="/editor-icon/vscode.png"' in hv and "VSCode 에서 이 세션 열기" in hv)
hz = md_shell.render_header("t", "/p", "p", "sid-zed", editor="zed", can_open=False)
check("zed: 아이콘만", 'src="/editor-icon/zed.png"' in hz and "열기</a>" not in hz)
ht = md_shell.render_header("t", "/p", "p", "sid-term", editor="terminal", can_open=False)
check("terminal 이 넘어와도 에디터(vscode) 얼굴로 — 세션 버튼 대상 아님", "/editor-icon/vscode.png" in ht)

print("E. 두 serve 경로가 같은 판정")
for fn_name in ("_serve_md_doc", "_serve_live_shell"):
    pass
src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
check("md 문서 serve 가 _session_face 사용", "_session_face(_sid)" in src)
check("라이브 serve 가 _session_face 사용", re.search(r"_ed, _can = _session_face\(sid\)", src) is not None)

print("F. 아이콘 이름")
check("_EDITOR_APP_CANDIDATES 에 orca", "orca" in open_handlers._EDITOR_APP_CANDIDATES)

print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
