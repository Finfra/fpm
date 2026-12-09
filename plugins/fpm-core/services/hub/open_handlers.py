"""hub 열기 — 플랫폼별 '열기' 명령 조립·에디터 어댑터·Simple Browser 포커스 게이트·SSH 원격 URI (Issue699 U4 · 설계 hub-server-modules.md 2.2 U4).

server.py 에서 **원문 그대로** 떼어낸 모듈 수준 상수·함수다. server 는 같은 이름으로 재노출한다(`from open_handlers import …`).
방향 규칙(설계 2.1 2항): hub_core 와 stdlib 만 import 한다 — server 를 import 하지 않는다.

옮기지 않은 것 — Handler 메서드(`/open-*`·`/open-session`·`/open-simple-browser` 분기)는 `self`·`REPO_ROOT`·`_send_json`·`_ip_allowed` 에 의존해
Handler 분리 단위(S3-c)에서 다룬다. 이 모듈은 그 분기들이 부르는 **순수 조립 함수**만 소유한다.

패치 지점(R1·R2) — 이 모듈이 값을 소유하는 것(A 전략: 패치 대상 이전):
  * `EDITOR_SETTING_FILE`·`EDITOR_ICON_DIR` — `_editor_cfg`·`_editor_icon_file` 만 읽는다. 패치는 `open_handlers.X = …`.
    `server.EDITOR_SETTING_FILE`·`server.EDITOR_ICON_DIR` 은 모듈 `__getattr__` 로 **현재 값 읽기 호환**만 한다(server 본문 읽기 0).
  * `platform.system`·`shutil.which`·`subprocess.Popen` 등 표준 모듈 패치는 모듈 객체가 같아 어느 쪽에서 해도 닿는다.
경로 상수는 import 시점 값 `hub_core.HUB_REPO_ROOT` 에서 유도한다(server.REPO_ROOT 와 같은 출처). `EDITOR_ICON_DIR` 은 이 파일이 hub 디렉터리에 있어 종전과 같은 위치다.
"""

import os
import platform
import re
import shutil
import subprocess
import threading
import time

from hub_core import HUB_REPO_ROOT, log

def _platform_key() -> str:
    """플랫폼 정규화 1단어 — Darwin | Windows | Linux (Issue466).

    `platform.system()` 원문은 분기에 쓰기 나쁘다 — Windows 는 실행 셸에 따라
    `Windows` / `MINGW64_NT-…` / `MSYS_NT-…` / `CYGWIN_NT-…` 로 제각각이다.
    셸쪽 `_fpm_platform`(sh/fpm_function.sh)과 같은 취지의 단일 판정 지점.
    """
    sysname = platform.system()
    if sysname == "Darwin":
        return "Darwin"
    if sysname == "Windows" or sysname.startswith(("MINGW", "MSYS", "CYGWIN")):
        return "Windows"
    return "Linux"                       # Linux·WSL·기타 POSIX


def _open_cmd(target: str, editor: str | None = None) -> list:
    """플랫폼별 '열기' 명령 조립 (Issue432 · 에디터 지정 3축화 Issue466).

    종전엔 `["open", …]` 를 7곳에서 직접 썼고 **플랫폼 분기가 없었다.**
    `open` 은 macOS 전용이라 Linux·Windows 에서 그대로 깨진다 — fg1(Linux)에서
    드러나지 않은 이유는 헤드리스라 "열기" 를 쓸 일이 없었을 뿐이다.
    cdf(Issue340)가 셸 함수 쪽은 고쳤으나 이 서버는 손대지 않은 채였다.

    `editor` 미지정 = **기본 연결 프로그램**으로 열기
      macOS `open` / Linux `xdg-open` / Windows `cmd /c start "" …`

    `editor` 지정(vscode|zed) = **그 에디터로 열기** (Issue466)
      · macOS — `open -a "<앱 표시 이름>"`. 표시 이름 계약은 `_editor_app_name()` 소유
      · 그 외 — "앱 표시 이름" 개념 자체가 없다. **실행 파일을 직접 호출**한다
                (`_editor_bin()` — 셸 `_fpm_editor_bin` 과 같은 해석 순서)
      · Windows 의 `code.cmd` 등 배치 런처는 CreateProcess 가 직접 못 띄우므로
        `cmd /c` 를 앞에 붙인다

    ⚠️ 종전 인자는 `app`(macOS 표시 이름)이었다. 표시 이름은 macOS 밖에서 의미가
    없어 비-macOS 가 통째로 무시할 수밖에 없었던 것이 Issue466 의 원인 — 그래서
    계약을 **에디터 식별자**로 바꿨다. 표시 이름 해석은 이 안에서만 일어난다.
    """
    plat = _platform_key()
    if plat == "Darwin":
        app = _editor_app_name(editor) if editor else None
        return ["open"] + (["-a", app] if app else []) + [target]
    if editor:
        binp = _editor_bin(editor)
        if binp:
            if plat == "Windows" and binp.lower().endswith((".cmd", ".bat")):
                # `.cmd`/`.bat` 은 CreateProcess 가 직접 실행하지 못한다(cmd 해석 필요).
                return ["cmd", "/c", binp, target]
            return [binp, target]
        # 조용한 무시 금지 — 왜 기본 연결로 떨어졌는지 남긴다.
        log(f"[open] 에디터 지정 폴백({plat}) — '{editor}' 실행 파일 미탐지. "
            f"data/editor.yml 의 bin_{editor} 에 절대경로를 지정하면 해소됨: {target}")
    if plat == "Windows":
        # `start` 는 cmd 내장이라 셸을 거쳐야 한다. 첫 "" 는 창 제목 자리(필수).
        return ["cmd", "/c", "start", "", target]
    return ["xdg-open", target]          # Linux·기타 POSIX


def _open_target(target: str, editor: str | None = None, what: str = "") -> None:
    """열기 실행 + 실패를 삼키지 않는다."""
    try:
        subprocess.Popen(_open_cmd(target, editor),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        log(f"[open] 실패({_platform_key()}): {what or target} — {e}")


def _open_editor_then_uri(workspace: str, editor: str, uri: str,
                          delay: float = 0.4) -> None:
    """워크스페이스 창을 먼저 보장·전면화한 뒤(delay 초) URI 로 탭을 포커스 (Issue466).

    종전엔 `bash -c 'open -a <앱> <cwd>; sleep 0.4; open <uri>'` 셸 문자열이었다 —
    `open` 이 macOS 전용인 데다 `bash` 존재까지 전제해 **2중으로 macOS 전용**이었다.
    두 단계를 각각 `_open_cmd()` 로 조립하고 순서만 지연 스레드가 지킨다(셸 의존 0).

    첫 spawn 은 **동기**로 낸다 — 호출부가 예외를 500 으로 변환하는 계약을 유지하기
    위함. 지연 후 URI 는 배경 스레드가 내고 실패는 로그로 남긴다.
    """
    subprocess.Popen(_open_cmd(workspace, editor),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _later():
        time.sleep(delay)
        try:
            subprocess.Popen(_open_cmd(uri),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
            log(f"[open] URI 열기 실패({_platform_key()}): {uri} — {e}")

    threading.Thread(target=_later, daemon=True, name="open-editor-uri").start()


# Issue722: 폴더지만 macOS 가 «문서·앱» 으로 다루는 번들 — `open <dir>` 이면 실행·열기가 돼 버린다
_FM_BUNDLE_EXTS = (".app", ".bundle", ".framework", ".plugin", ".kext", ".xcodeproj", ".xcworkspace",
                   ".playground", ".pkg", ".mpkg", ".photoslibrary", ".rtfd", ".scptd", ".prefpane")


def _file_manager_cmd(path: str) -> list:
    """폴더를 OS 파일 관리자(Finder·xdg-open·Explorer)로 여는 명령 조립 (Issue722).

    macOS 번들 폴더(`.app` 등)는 `open <dir>` 이 앱 실행·문서 열기가 되므로 `open -R` 로
    Finder 에서 선택 표시만 한다. 그 외는 `_open_cmd(path)` 기본 연결과 같다(폴더 → 파일 관리자).
    """
    if _platform_key() == "Darwin" and path.rstrip("/").lower().endswith(_FM_BUNDLE_EXTS):
        return ["open", "-R", path]
    return _open_cmd(path)


def _reveal_in_file_manager(path: str, delay: float = 0.0, what: str = "") -> None:
    """폴더를 파일 관리자로 연다 (Issue722). `delay` > 0 이면 배경 스레드가 그만큼 기다린 뒤 연다 —
    직전에 띄운 에디터 창 전면화가 끝난 뒤 Finder 가 맨 앞에 오도록. 실패는 로그로 남긴다."""
    def _run():
        if delay > 0:
            time.sleep(delay)
        try:
            subprocess.Popen(_file_manager_cmd(path),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
            log(f"[open] 파일 관리자 열기 실패({_platform_key()}): {what or path} — {e}")

    if delay > 0:
        threading.Thread(target=_run, daemon=True, name="open-file-manager").start()
    else:
        _run()


def _frontmost_app_window() -> tuple:
    """macOS 최전면 프로세스명 + 그 프로세스의 front window 제목 (Issue288).

    반환 ("Code", "Issue.md — ___pm") 형태. 실패(비-macOS·접근성 권한 부재·osascript
    오류·timeout)면 ("", "") — 호출자는 **fail-open**(기존 동작 유지) 할 것. 조용히
    기능을 무력화하지 않기 위해 실패는 WARNING 으로 남긴다."""
    script = ('tell application "System Events"\n'
              '  set pname to name of first process whose frontmost is true\n'
              '  try\n'
              '    set wname to name of front window of process pname\n'
              '  on error\n'
              '    set wname to ""\n'
              '  end try\n'
              '  return pname & tab & wname\n'
              'end tell')
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True,
                           text=True, timeout=3)
    except Exception as e:
        log(f"_frontmost_app_window failed: {e}", "WARNING")
        return ("", "")
    if r.returncode != 0:
        log(f"_frontmost_app_window osascript rc={r.returncode}: "
            f"{(r.stderr or '').strip()[:200]}", "WARNING")
        return ("", "")
    parts = (r.stdout or "").strip().split("\t", 1)
    return (parts[0].strip(), parts[1].strip() if len(parts) > 1 else "")


def _simple_browser_focus_skip(mode: str, front_proc: str, front_win: str,
                               target_cwd: str) -> str:
    """Issue288 포커스 게이트 판정 (순수 함수 — 부수효과 없음, 단위검증용).

    반환: skip 사유 문자열, 빈 문자열이면 진행(=open 실행).
      - never       → 항상 skip
      - always/미지 → 항상 진행 (구 동작)
      - gate        → VSCode 가 전면이고 그 창이 owner 프로젝트가 아니면 skip.
                      VSCode 가 전면이 아니면(iTerm 등) 진행 — 그 세션과 상호작용
                      중일 가능성이 높다. 판정 실패(front_proc="")도 fail-open."""
    if mode == "never":
        return "focus-never"
    if mode != "gate":
        return ""
    # Issue327: Zed 가 전면이면 skip — Simple Browser 는 VSCode 전용 표면이라 여기서 열면
    #   Zed 에서 타이핑 중인 사용자의 포커스를 VSCode 가 빼앗는다(창 제목 일치 여부와 무관).
    if front_proc == "Zed":
        return "zed-frontmost"
    if front_proc not in ("Code", "Electron"):
        return ""
    owner_base = os.path.basename(target_cwd) if target_cwd else ""
    if owner_base and owner_base in front_win:
        return ""
    return "not-frontmost"


# ── 에디터 어댑터 (Issue327) ────────────────────────────────────────────────
# data/editor.yml(flat key:value) 를 읽어 앱 이름·기본 에디터를 결정한다.
# 하드코딩 `open -a "Visual Studio Code"` 를 대체 — Zed 사용자가 hub 에서 무엇을 눌러도
# VSCode 가 뜨던 결함(설계 인벤토리 #13)의 수정.
EDITOR_SETTING_FILE = os.path.join(HUB_REPO_ROOT, "data", "editor.yml")

# ── 열기 면 (Issue762_3) ────────────────────────────────────────────────────
# 호스트별 «보이는 것» 상수의 단일 출처 — 이름 · 배지(아이콘 404 폴백 문자) · 앱 이름 기본값 · 종류.
#   «할 수 있는 것» 은 여기 두지 않는다 — 호스트 능력표(prj3 hooks/lib/host-caps.yml)가 소유하고 `_host_cap` 으로 읽는다.
#   kind=editor 만 에디터 어댑터(앱 열기 · 실행 파일)의 대상이다. md_shell `_EDITOR_META` 가 이 표를 읽는다.
HOST_FACE = {
    "vscode":   {"name": "VSCode", "badge": "\U0001F19A", "app": "Visual Studio Code", "kind": "editor"},
    "zed":      {"name": "Zed",    "badge": "\U0001F169", "app": "Zed",                "kind": "editor"},
    "orca":     {"name": "Orca",   "badge": "\U0001F40B", "app": "Orca",               "kind": "host"},
    "terminal": {"name": "터미널", "badge": "⌨️", "app": "",                  "kind": "host"},
}
_EDITOR_APP_DEFAULT = {h: f["app"] for h, f in HOST_FACE.items() if f["kind"] == "editor"}

# ── 호스트 능력표 읽기 (Issue762_3) ─────────────────────────────────────────
# 능력표 원본은 prj3 hooks/lib/host-caps.yml, 읽기 함수는 그 옆 host-caps.py(번들 사본). hub 는 그 함수를 거쳐서만 읽는다.
#   경로는 이 파일의 실경로 기준(`services/hub` 는 번들로 가는 심볼릭 링크 — realpath 면 운영·번들 설치 모두 plugins/fpm-core/hooks/lib).
#   읽을 수 없으면(함수 부재 · 표 부재 · 칸 부재) **종전 상수**로 폴백하고 사유를 서버 로그에 남긴다 — 화면이 바뀌지 않는다.
#   ⚠️ host-caps.py 자체의 «지금 동작» 기본값(open_session=fallback)을 그대로 쓰면 VSCode 세션 버튼이 사라진다 — 그래서 폴백은 hub 쪽 표다.
_HOST_CAPS_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))),
                              "hooks", "lib", "host-caps.py")
_HOST_CAP_LEGACY = {("vscode", "open_session"): "native", ("zed", "open_session"): "fallback"}   # Issue542 종전 딥링크 표
_host_caps_mod_cache: dict = {}
_host_cap_logged: set = set()


def _load_host_caps_mod():
    if "mod" in _host_caps_mod_cache:
        return _host_caps_mod_cache["mod"]
    mod = None
    try:
        import importlib.util
        if os.path.isfile(_HOST_CAPS_LIB):
            spec = importlib.util.spec_from_file_location("fpm_host_caps", _HOST_CAPS_LIB)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
    except Exception as e:   # 읽기 함수가 깨져도 hub 는 종전 화면으로 돈다
        log(f"host-caps: 읽기 함수 적재 실패 {_HOST_CAPS_LIB}: {e!r}", "WARN")
        mod = None
    _host_caps_mod_cache["mod"] = mod
    return mod


def _host_cap(host: str, cell: str) -> tuple:
    """Issue762_3: 호스트 능력표 칸 → (값 native|fallback|none, 폴백 사유). 정상이면 사유 "".

    폴백 값은 hub 의 종전 동작(`_HOST_CAP_LEGACY`, 없으면 fallback)이다. 사유는 (호스트, 칸, 사유)별 1회 로그.
    """
    mod = _load_host_caps_mod()
    if mod is None:
        why = f"능력표 읽기 함수 부재({_HOST_CAPS_LIB})"
    else:
        try:
            val, why = mod.cap(host, cell)
        except Exception as e:
            val, why = "", f"능력표 읽기 오류({e!r})"
        if not why:
            return val, ""
    val = _HOST_CAP_LEGACY.get((host, cell), "fallback")
    key = (host, cell, why)
    if key not in _host_cap_logged:
        _host_cap_logged.add(key)
        log(f"host-caps: {host}.{cell} 폴백 → 종전 동작 {val} — {why}", "WARN")
    return val, why


# Issue762_4: 열기 분기 — 세션 호스트가 Orca 이고 능력표 칸이 native 면 번들 Orca 어댑터(hooks/lib/orca-adapter.sh)로 연다.
#   서버는 orca CLI 를 직접 부르지 않는다(호출 문장은 어댑터에만). 어댑터 실패·우회(FPM_OPEN_NO_ORCA=1)·칸 부재면
#   호출자가 준 대체 경로(종전 동작)로 조용히 가고 사유를 서버 기록에 남긴다.
_ORCA_ADAPTER_LIB = os.path.join(os.path.dirname(_HOST_CAPS_LIB), "orca-adapter.sh")
_ORCA_OPEN_FNS = {"open_project": "orca_open_project", "open_file": "orca_open_file",
                  "open_doc": "orca_open_doc", "open_session": "orca_open_session"}
_ORCA_CALL_TIMEOUT = 8   # 어댑터 자체 한도(2초 × 탭 계획 2회) 위의 안전판
_REAL_POPEN = subprocess.Popen   # 테스트가 subprocess.Popen 을 갈아 끼워도 어댑터 호출은 실제로 돈다
# Windows 에서 맨 "bash" 는 System32 의 WSL 런처(설치 안내 스텁)를 잡는다 — bash 해석은 번들 단일 지점 bash-resolve.py 로만.
_BASH_RESOLVE_LIB = os.path.join(os.path.dirname(_HOST_CAPS_LIB), "bash-resolve.py")
_bash_resolve_mod_cache: dict = {}


def _load_bash_resolve_mod():
    if "mod" in _bash_resolve_mod_cache:
        return _bash_resolve_mod_cache["mod"]
    mod = None
    try:
        import importlib.util
        if os.path.isfile(_BASH_RESOLVE_LIB):
            spec = importlib.util.spec_from_file_location("fpm_bash_resolve", _BASH_RESOLVE_LIB)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
    except Exception as e:
        log(f"bash-resolve: 적재 실패 {_BASH_RESOLVE_LIB}: {e!r}", "WARN")
        mod = None
    _bash_resolve_mod_cache["mod"] = mod
    return mod


def _orca_adapter_call(cell: str, *args) -> tuple:
    """Orca 어댑터의 열기 함수 하나를 부른다 → (성공 여부, 실패 사유)."""
    fn = _ORCA_OPEN_FNS.get(cell)
    if not fn:
        return False, f"어댑터에 없는 칸({cell})"
    if not os.path.isfile(_ORCA_ADAPTER_LIB):
        return False, f"Orca 어댑터 부재({_ORCA_ADAPTER_LIB})"
    mod = _load_bash_resolve_mod()
    if mod is None:
        return False, f"bash 해석 함수 부재({_BASH_RESOLVE_LIB})"
    bash = mod.resolve_bash()
    if not bash:
        return False, "bash 없음(Git for Windows 미설치 · FPM_BASH 미지정)"
    script = ('. "$1" || exit 90; shift; "$@"; rc=$?; '
              'printf "%s" "${ORCA_ADAPTER_REASON:-}" >&2; exit $rc')
    try:
        p = _REAL_POPEN([bash, "-c", script, "_", _ORCA_ADAPTER_LIB, fn, *[str(a) for a in args]],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            out, err = p.communicate(timeout=_ORCA_CALL_TIMEOUT)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            return False, f"어댑터 응답 시간 초과({_ORCA_CALL_TIMEOUT}s)"
    except Exception as e:
        return False, f"어댑터 실행 실패({e!r})"
    if p.returncode == 0:
        # Issue777: 성공해도 어댑터 사유(ORCA_ADAPTER_REASON — ex) 채팅 탭 포커스 불가·작업 폴더까지만)를 돌려준다
        return True, (err or "").strip().splitlines()[-1].strip() if (err or "").strip() else ""
    lines = [l for l in (err or "").splitlines() + (out or "").splitlines() if l.strip()]
    return False, (lines[-1].strip() if lines else f"rc={p.returncode}")


def _open_on_host(host: str, cell: str, args, fallback=None, what: str = "") -> tuple:
    """Issue762_4: 열기 분기 단일 지점 → ("native"|"fallback", 사유).

    host 가 orca 이고 능력표 칸이 native 면 어댑터로 연다. 아니면(또는 실패하면) fallback() 을 부른다(None 이면 부르지 않음).
    vscode·zed·terminal 은 지금 서버 경로가 곧 그 칸의 구현이라 fallback(=종전 동작)이 그대로 맞다.
    """
    why = ""
    if host == "orca":
        val, cap_why = _host_cap("orca", cell)
        if val == "native":
            ok, why = _orca_adapter_call(cell, *args)
            if ok:
                log(f"{what} — Orca 로 열림({cell})" + (f" · {why}" if why else ""))
                return "native", why
            log(f"{what} — Orca 열기 실패 → 대체 경로: {why}", "WARN")
        else:
            why = f"능력표 orca.{cell}={val}" + (f" ({cap_why})" if cap_why else "")
    if fallback is not None:
        fallback()
    return "fallback", why


# 아이콘 캐시 — 앱 번들 .icns 에서 첫 요청 시 생성(타사 로고를 repo 에 커밋하지 않기 위함)
EDITOR_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "editor")
_EDITOR_APP_CANDIDATES = {
    "vscode": ["/Applications/Visual Studio Code.app",
               "/Applications/_editor/Visual Studio Code.app",
               os.path.expanduser("~/Applications/Visual Studio Code.app")],
    "zed": ["/Applications/Zed.app",
            "/Applications/_editor/Zed.app",
            os.path.expanduser("~/Applications/Zed.app")],
    # Issue771: 세션 버튼 아이콘용 — 에디터 어댑터(실행 파일·앱 열기)의 대상은 아니다(_EDITOR_EXE_CANDIDATES 에 없음)
    "orca": ["/Applications/Orca.app", os.path.expanduser("~/Applications/Orca.app")],
}
# Issue466: 비-macOS 의 에디터 **실행 파일** 후보.
#   macOS 는 `open -a "<표시 이름>"` 계약이라 실행 파일이 필요 없지만, Linux·Windows 에는
#   "앱 표시 이름" 개념 자체가 없어 실행 파일을 직접 호출해야 한다. 해석 순서는 셸의
#   `_fpm_editor_bin`(sh/fpm_editors.sh)과 동일하게 두어, 에디터를 추가할 때 고칠 곳이
#   셸·python 두 군데를 넘지 않게 한다.
_EDITOR_EXE = {"vscode": ["code", "code-insiders"], "zed": ["zed", "zeditor"]}
_EDITOR_EXE_CANDIDATES = {
    "vscode": {
        "Darwin": [a + "/Contents/Resources/app/bin/code"
                   for a in _EDITOR_APP_CANDIDATES["vscode"]],
        "Linux": ["/usr/bin/code", "/usr/local/bin/code", "/usr/share/code/bin/code",
                  "/snap/bin/code", "/opt/visual-studio-code/bin/code",
                  os.path.expanduser("~/.local/bin/code")],
        # `%VAR%` 는 os.path.expandvars 가 Windows 에서 푼다(다른 OS 에선 후보 자체가 미사용)
        "Windows": [r"%LOCALAPPDATA%\Programs\Microsoft VS Code\bin\code.cmd",
                    r"%PROGRAMFILES%\Microsoft VS Code\bin\code.cmd",
                    r"%PROGRAMFILES(X86)%\Microsoft VS Code\bin\code.cmd"],
    },
    "zed": {
        "Darwin": [a + "/Contents/MacOS/cli" for a in _EDITOR_APP_CANDIDATES["zed"]],
        "Linux": [os.path.expanduser("~/.local/bin/zed"), "/usr/bin/zed",
                  "/usr/local/bin/zed", "/snap/bin/zed",
                  os.path.expanduser("~/.local/zed.app/bin/zed"), "/opt/zed.app/bin/zed"],
        "Windows": [r"%LOCALAPPDATA%\Programs\Zed\Zed.exe",
                    r"%LOCALAPPDATA%\Zed\Zed.exe",
                    r"%PROGRAMFILES%\Zed\Zed.exe"],
    },
}


def _editor_cfg(key: str, default: str = "") -> str:
    """data/editor.yml flat key:value 조회. 파일·키 부재 시 default."""
    try:
        with open(EDITOR_SETTING_FILE, encoding="utf-8") as fh:
            for line in fh:
                m = re.match(r"\s*" + re.escape(key) + r"\s*:\s*(.*)$", line)
                if m:
                    v = re.sub(r"\s*#.*$", "", m.group(1)).strip()
                    return v or default
    except OSError:
        pass
    return default


def _default_editor() -> str:
    ed = _editor_cfg("default_editor", "vscode").lower()
    return ed if ed in _EDITOR_APP_DEFAULT else "vscode"


def _editor_app_name(editor: str = "") -> str:
    """macOS `open -a` 대상 앱 이름. editor.yml 의 app_<editor> 로 override 가능.

    ⚠️ **macOS 전용 계약**이다 — 다른 OS 에는 앱 표시 이름 개념이 없다.
    비-macOS 의 대응물은 `_editor_bin()`(실행 파일 경로).
    """
    ed = (editor or _default_editor()).lower()
    if ed not in _EDITOR_APP_DEFAULT:
        ed = "vscode"
    return _editor_cfg(f"app_{ed}", "") or _EDITOR_APP_DEFAULT[ed]


def _editor_bin(editor: str = "") -> str:
    """에디터 CLI 실행 파일 절대경로. 못 찾으면 빈 문자열 (Issue466).

    해석 순서는 셸 `_fpm_editor_bin`(sh/fpm_editors.sh)과 **동일**하다 —
    번호 런처(cdfv)·경로 런처(v/z)·hub 서버가 같은 규칙을 공유해야 하기 때문:

      1) env override  `FPM_EDITOR_BIN_VSCODE` / `FPM_EDITOR_BIN_ZED`
      2) data/editor.yml 의 `bin_<editor>`
      3) PATH 탐색 (`code` / `zed`)
      4) 플랫폼별 관례 설치 경로 후보
      5) 실패 → "" (fail-loud 는 호출부 `_open_cmd()` 가 로그로 낸다)

    macOS 도 후보를 갖는다 — `open -a` 를 못 쓰는 맥락(직접 실행)에 대비한 대칭이며,
    tdd 가 세 플랫폼 분기를 한 머신에서 드라이런할 수 있게 하는 근거이기도 하다.
    """
    ed = (editor or "").lower()
    if ed not in _EDITOR_APP_DEFAULT:
        return ""

    def _usable(p: str) -> str:
        p = os.path.expanduser(os.path.expandvars(p or ""))
        # Windows 는 X_OK 가 사실상 무의미(존재=실행 가능) → isfile 로 충분
        if p and os.path.isfile(p) and (_platform_key() == "Windows" or os.access(p, os.X_OK)):
            return p
        return ""

    # 1) env override
    got = _usable(os.environ.get(f"FPM_EDITOR_BIN_{ed.upper()}", "").strip())
    if got:
        return got
    # 2) editor.yml
    got = _usable(_editor_cfg(f"bin_{ed}", "").strip())
    if got:
        return got
    # 3) PATH
    for exe in _EDITOR_EXE.get(ed, []):
        found = shutil.which(exe)
        if found:
            return found
    # 4) 관례 설치 경로
    for cand in _EDITOR_EXE_CANDIDATES.get(ed, {}).get(_platform_key(), []):
        got = _usable(cand)
        if got:
            return got
    # 5) 미탐지
    return ""


# Issue542: 에디터별 세션 딥링크 능력표 — "그 세션 탭을 직접 열 수 있는가".
#   vscode 는 `vscode://anthropic.claude-code/open?session=` 로 탭 포커스, zed 는 딥링크 없음
#   (Issue327 능력 매트릭스 session_deeplink). 헤더 버튼 표시와 /open-session 동작이 공유한다.
# Issue762_3: 값은 능력표 칸 `<에디터>.open_session` 이 native 인가로 정한다(상수 아님). 능력표를 못 읽으면 종전 표와 같다.
def _session_deeplink_table() -> dict:
    return {ed: _host_cap(ed, "open_session")[0] == "native" for ed in _EDITOR_APP_DEFAULT}


_EDITOR_SESSION_DEEPLINK = _session_deeplink_table()


def _focus_editor_cmd(editor: str, workspace: str) -> list:
    """Issue542: 에디터 앱 포커스만 하는 명령. macOS 는 `open -a <앱>`(경로 없음 → 창 전면화만).

    다른 OS 에는 "앱만 전면화" 하는 공통 수단이 없어 워크스페이스 열기로 대신한다
    (이미 열린 창이면 에디터가 그 창을 전면화한다).
    """
    if _platform_key() == "Darwin":
        return ["open", "-a", _editor_app_name(editor)]
    return _open_cmd(workspace, editor)


def _editor_icon_file(editor: str) -> str:
    """에디터 아이콘 PNG 경로. 없으면 앱 번들 .icns 에서 1회 생성(실패 시 빈 문자열).

    타사 상표 이미지를 repo 에 커밋하지 않기 위해 런타임 생성·캐시한다.
    """
    ed = (editor or "").lower()
    if ed not in _EDITOR_APP_CANDIDATES:
        return ""
    out = os.path.join(EDITOR_ICON_DIR, f"{ed}.png")
    if os.path.isfile(out):
        return out
    app = next((a for a in _EDITOR_APP_CANDIDATES[ed] if os.path.isdir(a)), "")
    if not app:
        return ""
    res = os.path.join(app, "Contents", "Resources")
    icns = ""
    try:
        for fn in sorted(os.listdir(res)):
            if fn.endswith(".icns") and "document" not in fn.lower():
                icns = os.path.join(res, fn)
                break
    except OSError:
        return ""
    if not icns:
        return ""
    try:
        os.makedirs(EDITOR_ICON_DIR, exist_ok=True)
        subprocess.run(["sips", "-s", "format", "png", icns, "--out", out,
                        "--resampleWidth", "64"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except Exception:
        return ""
    return out if os.path.isfile(out) else ""


def _ssh_remote_uri(cwd: str, alias: str) -> str:
    """Issue237: Remote-SSH 워크스페이스 열기 URI.
    클라이언트(브라우저) OS 의 vscode-remote:// 핸들러가 alias 로 이미 연결된
    창을 재사용해 cwd 를 연다. alias 는 클라이언트 ~/.ssh/config 기준 Host 이름이며
    절대경로 cwd 를 변환 없이 그대로 사용(Remote-SSH 는 서버 파일시스템 경로 그대로)."""
    return f"vscode-remote://ssh-remote+{alias}{cwd}"
