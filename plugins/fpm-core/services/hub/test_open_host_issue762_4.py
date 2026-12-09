#!/usr/bin/env python3
# test_open_host_issue762_4.py — Issue762_4 회귀 테스트: 열기 분기를 세션 호스트로 가른다
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 인자를 받아 적는 가짜 `orca` 를 PATH 앞에 둬
#   서버 → 번들 Orca 어댑터(hooks/lib/orca-adapter.sh) → orca CLI 까지 실제 경로를 태운다.
#   A. /open-session — Orca 세션은 그 터미널로(terminal switch) · 실패·핸들 없음·원격 → 대화 기록 뷰어 · VSCode 세션 불변
#   B. /open-local   — 문서 sid 가 Orca 세션이면 Orca 로(file open · worktree activate) · 실패 → 종전 경로 · sid 없음 → 종전
#   C. /open-project · /open-prj — sid 가 Orca 세션이면 worktree activate · 없으면 종전 에디터
#   D. /open-simple-browser — Orca 세션 문서는 VSCode Simple Browser 가 아니라 Orca 탭으로 · 실패 → 바깥 브라우저
#   E. 화면 계약 — 파일 링크 주소에 sid · 헤더 프로젝트 배지가 sid 를 싣는다 · 대시보드 Orca 행이 /open-session 을 먼저 묻는다
#   F. 문서 주소 hook — Orca CLI 직접 호출 0 · 어댑터(orca_open_doc) 경유
#   G. 우회 FPM_OPEN_NO_ORCA=1 → orca 를 부르지 않고 대체 경로
#
# 실행: python3 plugins/fpm-core/services/hub/test_open_host_issue762_4.py
import os
import re
import stat
import sys
import tempfile
from urllib.parse import quote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("HOST_CAPS_FILE", None)
os.environ.pop("FPM_OPEN_NO_ORCA", None)

TD = os.path.realpath(tempfile.mkdtemp(prefix="oh762."))
HOME_T = os.path.join(TD, "home")
PRJ = os.path.join(HOME_T, "prj")
SUB = os.path.join(PRJ, "sub")
FILE = os.path.join(PRJ, "a.md")
os.makedirs(SUB)
open(FILE, "w").write("x\n")
BIN = os.path.join(TD, "bin")
os.makedirs(BIN)
LOG = os.path.join(TD, "orca.log")
FAKE = os.path.join(BIN, "orca")
open(FAKE, "w").write("""#!/bin/bash
echo "$*" >> "$ORCA_LOG"
[ "${FAKE_ORCA_FAIL:-0}" = "1" ] && { echo '{"ok":false,"error":{"code":"not_found"}}'; exit 1; }
case "$1 $2" in
  "tab list") echo '{"ok":true,"result":{"tabs":[]}}' ;;
  *) echo '{"ok":true,"result":{}}' ;;
esac
""")
os.chmod(FAKE, os.stat(FAKE).st_mode | stat.S_IEXEC)
os.environ["PATH"] = BIN + os.pathsep + os.environ.get("PATH", "")
os.environ["ORCA_LOG"] = LOG

import server  # noqa: E402
import open_handlers  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {extra}")


def orca_log():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


def reset():
    calls.clear()
    if os.path.exists(LOG):
        os.remove(LOG)
    os.environ.pop("FAKE_ORCA_FAIL", None)
    os.environ.pop("FPM_OPEN_NO_ORCA", None)


H = "h762x"
SID_O = "orca-sid-7620004"
SID_ON = "orca-nohandle-762"
SID_V = "vscode-sid-762004"
server.sessions[(H, SID_O)] = {"capabilities": {"host": "orca", "orca_terminal": "term-7", "orca_worktree": "wt-1"}}
server.sessions[(H, SID_ON)] = {"capabilities": {"host": "orca"}}
SID_OC = "orca-chat-sid-777"   # Issue777: 채팅 세션 — 터미널 핸들 없음 · 채팅 id 만
server.sessions[(H, SID_OC)] = {"capabilities": {"host": "orca", "orca_session_id": "claude_chat_777"}}
server.sessions[(H, SID_V)] = {"capabilities": {"host": "vscode", "entrypoint": "claude-vscode"}}

calls = []
_saved = {k: getattr(server, k) for k in ("_open_editor_then_uri", "_open_target", "_resolve_project_root",
                                           "_reveal_in_file_manager", "_load_projects_colors", "_open_cmd",
                                           "load_registry", "_load_hub_setting", "_focus_editor_cmd")}
_saved_editor_file = open_handlers.EDITOR_SETTING_FILE
server._open_editor_then_uri = lambda ws, ed, uri, delay=0.4: calls.append(("ws+uri", ws, ed, uri))
server._open_target = lambda target, editor=None, what="": calls.append(("open", target, editor))
server._resolve_project_root = lambda p: {"path": PRJ} if (p == PRJ or p.startswith(PRJ + os.sep)) else {}
server._reveal_in_file_manager = lambda p, delay=0.0, what="": calls.append(("fm", p))
server._load_projects_colors = lambda: {PRJ: "#fff"}
# hub-patch-ok: _open_cmd — open_handlers 의 읽기(_open_target·_open_editor_then_uri·_file_manager_cmd·_focus_editor_cmd)는 위에서 그 호출자(_open_target·_open_editor_then_uri·_reveal_in_file_manager·_focus_editor_cmd)를 같은 테스트가 패치해 가려진다. 이 재바인딩은 server 핸들러(/open-* 의 바깥 브라우저 폴백)의 읽기에만 쓰인다
server._open_cmd = lambda target, editor=None: (calls.append(("cmd", target, editor)) or ["true"])
server._focus_editor_cmd = lambda ed, ws: (calls.append(("focus", ed, ws)) or ["true"])
open_handlers.EDITOR_SETTING_FILE = os.path.join(TD, "absent-editor.yml")   # 기본 에디터 = vscode
_orig_home = os.environ.get("HOME")
os.environ["HOME"] = HOME_T


class _Hdr(dict):
    def get(self, k, d=None):
        return dict.get(self, k, d)


class _FakeHandler(server.Handler):
    def __init__(self, body=None, ip="127.0.0.1"):
        self.client_address = (ip, 0)
        self.responses = []
        self._body = body or {}
        self._status = None
        self.headers = _Hdr({})

    def _read_json_body(self):
        return self._body, None

    def _send_json(self, status, body):
        self.responses.append((status, body))

    def send_response(self, status, *a):
        self._status = status

    def send_header(self, *a):
        pass

    def end_headers(self):
        pass


def resp(h):
    return h.responses[-1] if h.responses else (h._status, {})


try:
    print("A. /open-session")
    reset()
    h = _FakeHandler({"cwd": PRJ, "sid": SID_O})
    h._handle_open_session(None)
    st, body = resp(h)
    check("A1 Orca 세션 → orca terminal switch --terminal term-7",
          any("terminal switch --terminal term-7" in l for l in orca_log()), repr(orca_log()))
    check("A1 응답 opened-host · host=orca", body.get("status") == "opened-host" and body.get("host") == "orca", repr(body))
    check("A1 VSCode·에디터 앱 포커스 없음", not [c for c in calls if c[0] in ("ws+uri", "focus", "cmd")], repr(calls))

    reset()
    os.environ["FAKE_ORCA_FAIL"] = "1"
    h = _FakeHandler({"cwd": PRJ, "sid": SID_O})
    h._handle_open_session(None)
    st, body = resp(h)
    check("A2 Orca 실패 → viewer + 사유", body.get("status") == "viewer" and "view_url" in body and body.get("reason"), repr(body))
    check("A2 실패해도 VSCode 로 가지 않는다", not [c for c in calls if c[0] in ("ws+uri", "focus", "cmd")], repr(calls))

    reset()
    h = _FakeHandler({"cwd": PRJ, "sid": SID_ON})
    h._handle_open_session(None)
    st, body = resp(h)
    check("A3 터미널 핸들 없음 → viewer · orca 미호출", body.get("status") == "viewer" and not orca_log(), repr((body, orca_log())))

    # Issue777: 터미널 핸들 없는 채팅 세션 → 어댑터에 ["", 채팅 id, 작업 폴더] — agent show 로 작업 폴더를 찾아 activate
    reset()
    h = _FakeHandler({"cwd": PRJ, "sid": SID_OC})
    h._handle_open_session(None)
    st, body = resp(h)
    check("A3c 채팅 세션 → orca agent show orca_session_id:<id>",
          any(l.startswith("agent show orca_session_id:claude_chat_777") for l in orca_log()), repr(orca_log()))
    check("A3c 채팅 세션 → worktree activate(작업 폴더 폴백 path:)",
          any(l.startswith("worktree activate --worktree path:" + PRJ) for l in orca_log()), repr(orca_log()))
    check("A3c 응답 opened-host · host=orca · 사유 동반", body.get("status") == "opened-host" and body.get("host") == "orca"
          and body.get("reason"), repr(body))
    check("A3c 브라우저 뷰어·VSCode 로 가지 않는다", "view_url" not in body and not [c for c in calls if c[0] in ("ws+uri", "focus", "cmd")],
          repr((body, calls)))

    reset()
    os.environ["FAKE_ORCA_FAIL"] = "1"
    h = _FakeHandler({"cwd": PRJ, "sid": SID_OC})
    h._handle_open_session(None)
    st, body = resp(h)
    check("A3d 채팅 세션인데 Orca 실패 → viewer + 사유", body.get("status") == "viewer" and body.get("reason"), repr(body))

    reset()
    h = _FakeHandler({"cwd": PRJ, "sid": SID_O}, ip="100.64.0.9")
    server_ip_allowed = server._ip_allowed
    server._ip_allowed = lambda ip: True
    try:
        h._handle_open_session(None)
    finally:
        server._ip_allowed = server_ip_allowed
    st, body = resp(h)
    check("A4 원격 클라이언트 → jm4 의 Orca 를 움직이지 않고 viewer", body.get("status") == "viewer" and not orca_log(),
          repr((body, orca_log())))

    reset()
    h = _FakeHandler({"cwd": PRJ, "sid": SID_V})
    h._handle_open_session(None)
    check("A5 VSCode 세션 → 종전 딥링크(불변) · orca 미호출",
          any(c[0] == "ws+uri" and c[2] == "vscode" and SID_V in c[3] for c in calls) and not orca_log(), repr((calls, orca_log())))

    print("B. /open-local")

    def ol(path, sid=None, line=None):
        reset_keep = os.environ.get("FAKE_ORCA_FAIL"), os.environ.get("FPM_OPEN_NO_ORCA")
        calls.clear()
        if os.path.exists(LOG):
            os.remove(LOG)
        h = _FakeHandler()
        q = "path=" + quote(path, safe="") + (f"&line={line}" if line else "") + (f"&sid={quote(sid, safe='')}" if sid else "")
        h._handle_open_local(urlparse("/open-local?" + q))
        return h

    reset()
    h = ol(FILE, SID_O, 42)
    check("B1 Orca 세션 문서의 파일 링크 → orca file open <파일> --line 42",
          any(l.startswith("file open " + FILE) and "--line 42" in l for l in orca_log()), repr(orca_log()))
    check("B1 204 · 에디터로 안 감", resp(h)[0] == 204 and not [c for c in calls if c[0] in ("ws+uri", "open")], repr(calls))
    reset()
    h = ol(SUB, SID_O)
    check("B2 폴더 → orca worktree activate path:<프로젝트 루트> + Finder",
          any(f"worktree activate --worktree path:{PRJ}" in l for l in orca_log()) and ("fm", SUB) in calls
          and not [c for c in calls if c[0] == "open"], repr((orca_log(), calls)))
    reset()
    os.environ["FAKE_ORCA_FAIL"] = "1"
    h = ol(FILE, SID_O)
    check("B3 Orca 실패 → 종전 경로(프로젝트 창 보장 후 vscode://file)",
          calls == [("ws+uri", PRJ, "vscode", "vscode://file" + FILE)], repr(calls))
    reset()
    h = ol(FILE)
    check("B4 sid 없음 → 종전 · orca 미호출", calls == [("ws+uri", PRJ, "vscode", "vscode://file" + FILE)] and not orca_log(),
          repr((calls, orca_log())))
    reset()
    h = ol(FILE, "../evil")
    check("B5 잘못된 sid → 무시(종전)", calls == [("ws+uri", PRJ, "vscode", "vscode://file" + FILE)] and not orca_log(),
          repr((calls, orca_log())))
    reset()
    h = ol(FILE, SID_V)
    check("B6 VSCode 세션 sid → 종전", calls == [("ws+uri", PRJ, "vscode", "vscode://file" + FILE)] and not orca_log(),
          repr((calls, orca_log())))
    reset()
    os.environ["FPM_OPEN_NO_ORCA"] = "1"
    h = ol(FILE, SID_O)
    check("G1 FPM_OPEN_NO_ORCA=1 → orca 미호출 · 종전 경로", not orca_log() and calls == [("ws+uri", PRJ, "vscode", "vscode://file" + FILE)],
          repr((calls, orca_log())))

    print("C. /open-project · /open-prj")
    reset()
    h = _FakeHandler({"cwd": PRJ, "sid": SID_O})
    h._handle_open_project(None)
    check("C1 /open-project sid=Orca → worktree activate · 에디터 미실행",
          any(f"worktree activate --worktree path:{PRJ}" in l for l in orca_log()) and not [c for c in calls if c[0] == "cmd"],
          repr((orca_log(), calls)))
    check("C1 응답 opened", resp(h)[1].get("status") == "opened", repr(resp(h)))
    reset()
    h = _FakeHandler({"cwd": PRJ})
    h._handle_open_project(None)
    check("C2 /open-project sid 없음 → 종전 에디터", ("cmd", PRJ, "vscode") in calls and not orca_log(), repr((calls, orca_log())))
    reset()
    os.environ["FAKE_ORCA_FAIL"] = "1"
    h = _FakeHandler({"cwd": PRJ, "sid": SID_O})
    h._handle_open_project(None)
    check("C3 Orca 실패 → 종전 에디터", ("cmd", PRJ, "vscode") in calls, repr(calls))

    os.makedirs(os.path.join(TD, "projects"), exist_ok=True)
    open(os.path.join(TD, "projects", "1"), "w").write(PRJ + "\n")
    _saved_root = server.REPO_ROOT
    server.REPO_ROOT = TD
    idx = os.path.join(server.REPO_ROOT, "projects", "1")
    if os.path.isfile(idx):
        tgt = PRJ
        reset()
        h = _FakeHandler()
        h._handle_open_prj(urlparse(f"/open-prj?id=1&sid={SID_O}"))
        check("C4 /open-prj sid=Orca → worktree activate", any(f"worktree activate --worktree path:{tgt}" in l for l in orca_log())
              and not [c for c in calls if c[0] == "cmd"], repr((orca_log(), calls)))
        reset()
        h = _FakeHandler()
        h._handle_open_prj(urlparse("/open-prj?id=1"))
        check("C5 /open-prj sid 없음 → 종전", ("cmd", tgt, "vscode") in calls and not orca_log(), repr((calls, orca_log())))
    else:
        check("C4·C5 projects/1 인덱스 있음", False)
    server.REPO_ROOT = _saved_root

    print("D. /open-simple-browser")
    DOC = os.path.join(PRJ, "r.md")
    open(DOC, "w").write("# r\n")
    # hub-patch-ok: load_registry — 이 패치는 server._handle_open_simple_browser 의 문서 레지스트리 조회(server 안 읽기)용이다. ask 모듈의 읽기(_ask_pending_find 등)는 D 절 어떤 단언도 거치지 않는다(D4 의 ask 는 id 문자열을 주소에 붙일 뿐)
    server.load_registry = lambda p: [{"path": DOC, "cwd": PRJ, "sid": SID_O}]
    server._load_hub_setting = lambda: {"render_tab_mode": "browser-tab", "simple_browser_focus": "always"}
    reset()
    h = _FakeHandler({"path": DOC})
    h._handle_open_simple_browser(None)
    st, body = resp(h)
    check("D1 Orca 세션 문서 → orca tab create(Orca 탭)", any(l.startswith("tab create --url ") and "md-doc" in l for l in orca_log()),
          repr(orca_log()))
    check("D1 VSCode Simple Browser 미호출", not [c for c in calls if c[0] == "ws+uri"] and body.get("host") == "orca", repr((calls, body)))
    reset()
    os.environ["FAKE_ORCA_FAIL"] = "1"
    h = _FakeHandler({"path": DOC})
    h._handle_open_simple_browser(None)
    st, body = resp(h)
    check("D2 Orca 실패 → 바깥 브라우저(VSCode 아님)", any(c[0] == "cmd" and str(c[1]).startswith("http") for c in calls)
          and not [c for c in calls if c[0] == "ws+uri"], repr((calls, body)))
    server.load_registry = lambda p: [{"path": DOC, "cwd": PRJ, "sid": SID_V}]
    reset()
    h = _FakeHandler({"path": DOC})
    h._handle_open_simple_browser(None)
    reset()
    h = _FakeHandler({"path": DOC, "ask": "q-1"})
    h._handle_open_simple_browser(None)
    check("D4 ask 필드 → 문서 주소에 &ask= (prj3#Issue500 · 미정의 변수 결함 회귀)",
          any(c[0] == "ws+uri" and "ask%3Dq-1" in c[3] for c in calls), repr((calls, h.responses)))
    reset()
    h = _FakeHandler({"path": DOC})
    h._handle_open_simple_browser(None)
    check("D3 VSCode 세션 문서 → 종전 Simple Browser", any(c[0] == "ws+uri" and "fpm-simple-browser" in c[3] for c in calls)
          and not orca_log(), repr((calls, orca_log())))
finally:
    for k, v in _saved.items():
        setattr(server, k, v)
    open_handlers.EDITOR_SETTING_FILE = _saved_editor_file
    if _orig_home is not None:
        os.environ["HOME"] = _orig_home

print("E. 화면 계약")
import md_shell  # noqa: E402
js = md_shell.RENDER_JS
check("E1 파일 링크 주소에 sid 를 싣는다(openLocal)", "&sid=" in js and "opts.sid" in js)
page = md_shell.render_md_shell("---\nsid: abc-1\n---\n# t", "t", "/x/a.md", "n", proj_cwd="/x", proj_label="x")
check("E2 md 문서 md-links 에 문서 sid", b'"sid": "abc-1"' in page if isinstance(page, bytes) else '"sid": "abc-1"' in page)
check("E3 헤더 프로젝트 배지가 sid 를 싣는다", re.search(r"post\('/open-project',\{cwd:pb\.dataset\.cwd,sid:", md_shell.HEADER_JS) is not None)
check("E4 헤더 세션 버튼이 viewer 응답을 연다", "j.view_url" in md_shell.HEADER_JS)
import hub_page_dash  # noqa: E402
dsrc = open(hub_page_dash.__file__, encoding="utf-8").read()
check("E5 대시보드 Orca 행 → /open-session 먼저(openSessionOnHost)", "openSessionOnHost(" in dsrc)
live_src = open(md_shell.__file__, encoding="utf-8").read()
check("E6 라이브 텍스트 블록 링크에도 sid", "sid: CFG.sid" in live_src)

print("F. 문서 주소 hook")
hook = os.path.join(os.path.dirname(os.path.dirname(HERE)), "hooks", "fpm-browser-open.sh")
hsrc = open(hook, encoding="utf-8").read()
code = "\n".join(l for l in hsrc.splitlines() if not l.lstrip().startswith("#"))
check("F1 Orca CLI 직접 호출 0(orca tab …)", re.search(r"(^|[\s;(|&])orca\s+(tab|terminal|worktree|file)\b", code) is None)
check("F2 어댑터 source + orca_open_doc 경유", "orca-adapter.sh" in code and "orca_open_doc" in code)

print("H. bash 해석 — Windows 에서 맨 bash(WSL 스텁)를 잡지 않는다")
_rec = []


class _RecPopen:
    def __init__(self, argv, *a, **k):
        _rec.append(list(argv))
        self.returncode = 0

    def communicate(self, timeout=None):
        return "", ""

    def kill(self):
        pass


_saved_popen = open_handlers._REAL_POPEN
_saved_fpm_bash = os.environ.get("FPM_BASH")
_my_bash = os.path.join(tempfile.mkdtemp(prefix="open-host-bash-"), "my-bash")
with open(_my_bash, "w") as f:
    f.write("#!/bin/sh\n")
os.chmod(_my_bash, 0o755)
try:
    open_handlers._REAL_POPEN = _RecPopen
    os.environ["FPM_BASH"] = _my_bash
    ok, why = open_handlers._orca_adapter_call("open_project", "/x")
    check("H1 어댑터 호출 argv[0] = bash-resolve 해석 결과(FPM_BASH)",
          bool(_rec) and _rec[-1][0] == _my_bash, repr(_rec[-1:]))
    check("H2 맨 'bash' 를 argv[0] 로 쓰지 않는다", not any(r[0] == "bash" for r in _rec), repr(_rec))
    del _rec[:]
    try:
        mod = open_handlers._load_bash_resolve_mod()
        _saved_rb = mod.resolve_bash
        mod.resolve_bash = lambda *a, **k: None
        try:
            ok, why = open_handlers._orca_adapter_call("open_project", "/x")
        finally:
            mod.resolve_bash = _saved_rb
        check("H3 bash 를 못 찾으면 실행 없이 실패 + 사유(bash 없음)",
              ok is False and "bash" in why and not _rec, repr((ok, why, _rec)))
    except Exception as e:
        check(f"H3 bash 해석 모듈 적재({type(e).__name__}: {e})", False)
finally:
    open_handlers._REAL_POPEN = _saved_popen
    if _saved_fpm_bash is None:
        os.environ.pop("FPM_BASH", None)
    else:
        os.environ["FPM_BASH"] = _saved_fpm_bash

print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
