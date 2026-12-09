#!/usr/bin/env python3
# test_ptyhost_issue663.py — Issue663_7 PW-2 회귀 (hub 내장 pty 관리자 ptyhost.py)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 무엇을 지키나 — tmux 가 하던 4가지(창 띄우기·글자 보내기·화면 읽기·닫기)를 tmux 없이도 3 OS 에서 한다.
#   1. 화면 모델 Screen — capture-pane 대체. claude TUI(Ink)는 «커서 위로 + 줄 지우기» 로 다시 그리므로
#      바이트 흐름을 그대로 쌓으면 옛 화면과 새 화면이 섞인다. 판정(BUSY_RE·❯)은 «지금 보이는 화면» 이어야 한다
#   2. 백엔드 선택 단일 지점 pick_backend — OS 가 아니라 도구 가용성으로(windows-port 원칙 3-1)
#      pipe(=TTY 없음)는 대화형 몸체를 띄우지 못한다 → 거짓 성공 대신 거부
#   3. 호스트 데몬 + CLI 왕복 — 호스트는 hub 와 별도 프로세스라 hub 재기동에 몸체가 죽지 않는다(tmux 서버와 같은 구조)
#      루프백만 bind · 토큰 파일 0600 · 틀린 토큰 거부
#   4. tmux 백엔드 — 같은 CLI 로 기존 tmux 경로를 탄다(호출측이 분기하지 않게). tmux 없으면 skip
#
# 실행: python3 services/hub/test_ptyhost_issue663.py
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ptyhost  # noqa: E402

PASS = FAIL = SKIP = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


def skip(name, why):
    global SKIP
    SKIP += 1
    print(f"  skip {name} — {why}")


def feed(data, cols=40, rows=6):
    s = ptyhost.Screen(cols=cols, rows=rows)
    s.feed(data)
    return s


print("[test_ptyhost_issue663]")
print("- 1. 화면 모델")
check("줄바꿈", feed("ab\r\ncd\r\n").lines() == ["ab", "cd"], feed("ab\r\ncd\r\n").lines())
check("CR 덮어쓰기", feed("hello\rHE").lines() == ["HEllo"], feed("hello\rHE").lines())
# Ink 재그리기: 2줄 그린 뒤 커서 1줄 위 + 줄 지우기 ×2 → 새 2줄
ink = "busy 1\r\nline b\r\n" + "\x1b[2K\x1b[1A\x1b[2K\x1b[1A\x1b[2K\r" + "done\r\n❯ \r\n"
check("커서 위로+줄 지우기 재그리기 — 옛 화면이 남지 않는다", feed(ink).lines() == ["done", "❯"], feed(ink).lines())
check("ED 2J 전체 지우기 + 홈", feed("old\r\n\x1b[2J\x1b[Hnew").lines() == ["new"], feed("old\r\n\x1b[2J\x1b[Hnew").lines())
check("SGR·OSC 제거", feed("\x1b]0;title\x07\x1b[1;32mgreen\x1b[0m").lines() == ["green"],
      feed("\x1b]0;title\x07\x1b[1;32mgreen\x1b[0m").lines())
check("열 폭 초과 자동 줄바꿈", feed("abcdef", cols=4).lines() == ["abcd", "ef"], feed("abcdef", cols=4).lines())
sc = feed("".join(f"L{i}\r\n" for i in range(10)), rows=4)
check("행 초과 시 스크롤 — 화면은 마지막 행들", sc.lines(screen_only=True)[-1] == "L9", sc.lines(screen_only=True))
check("스크롤백 보존 — capture 는 지난 줄도", sc.lines()[0] == "L0" and sc.lines()[-1] == "L9", sc.lines())
check("CUP 위치 지정", feed("\x1b[2;3Hx").lines() == ["", "  x"], feed("\x1b[2;3Hx").lines())
check("BS", feed("abc\x08\x08X").lines() == ["aXc"], feed("abc\x08\x08X").lines())
check("EL 0 줄 끝까지 지우기", feed("abcdef\r\x1b[2C\x1b[K").lines() == ["ab"], feed("abcdef\r\x1b[2C\x1b[K").lines())
alt = feed("main\r\n\x1b[?1049hALT\x1b[?1049l")
check("대체 화면 — 나오면 원래 화면 복원", alt.lines() == ["main"], alt.lines())
check("전각(한글) 폭 2", feed("가나x", cols=4).lines() == ["가나", "x"], feed("가나x", cols=4).lines())
check("잘린 이스케이프가 다음 feed 로 이어져도 해석", (lambda s: (s.feed("ab\x1b["), s.feed("2Kc"), s.lines())[-1])(
    ptyhost.Screen(cols=10, rows=3)) == ["  c"])

print("- 2. 백엔드 선택")
pb = ptyhost.pick_backend
check("auto + POSIX pty → posix", pb("auto", posix=True, winpty=False, tmux=True) == "posix")
check("auto + Windows + pywinpty → conpty", pb("auto", posix=False, winpty=True, tmux=False) == "conpty")
check("auto + Windows 도구 없음 → pipe", pb("auto", posix=False, winpty=False, tmux=False) == "pipe")
check("명시 tmux 는 tmux", pb("tmux", posix=True, winpty=False, tmux=True) == "tmux")
try:
    pb("tmux", posix=True, winpty=False, tmux=False)
    check("tmux 명시인데 tmux 없음 → 거부", False)
except ptyhost.PtyError as e:
    check("tmux 명시인데 tmux 없음 → 거부", "tmux" in str(e))
try:
    pb("conpty", posix=False, winpty=False, tmux=False)
    check("conpty 명시인데 pywinpty 없음 → 거부(설치 명령 안내)", False)
except ptyhost.PtyError as e:
    check("conpty 명시인데 pywinpty 없음 → 거부(설치 명령 안내)", "pywinpty" in str(e))
try:
    pb("bogus", posix=True, winpty=False, tmux=False)
    check("모르는 이름 거부", False)
except ptyhost.PtyError:
    check("모르는 이름 거부", True)
check("pipe 는 대화형이 아니다", ptyhost.BACKEND_INTERACTIVE["pipe"] is False
      and ptyhost.BACKEND_INTERACTIVE["posix"] is True and ptyhost.BACKEND_INTERACTIVE["conpty"] is True)

# conpty 는 pywinpty 가 문자열 명령을 다시 파싱·재인용한다 — list2cmdline 문자열을 넘기면 `-c "코드"` 인자가 깨져
# 자식이 출력 없이 exit 0 으로 끝난다(jpc1 실측). argv 리스트를 그대로 넘겨야 한다. 가짜 winpty 로 어느 OS 에서나 검증
import types  # noqa: E402


class _FakePty:
    seen = []

    @classmethod
    def spawn(cls, argv, **kw):
        cls.seen.append(argv)
        return cls()

    pid, exitstatus = 1, 0

    def read(self, n):
        return ""

    def isalive(self):
        return False


_saved_winpty = sys.modules.get("winpty")
sys.modules["winpty"] = types.SimpleNamespace(PtyProcess=_FakePty)
try:
    _argv = ["python.exe", "-c", "print('a b')"]
    ptyhost.Session("fake", "conpty", _argv, os.getcwd(), 80, 24, {})
    check("conpty spawn 은 argv 리스트를 그대로 넘긴다(문자열 재인용 금지)", _FakePty.seen[-1:] == [_argv], _FakePty.seen)
finally:
    if _saved_winpty is None:
        sys.modules.pop("winpty", None)
    else:
        sys.modules["winpty"] = _saved_winpty

print("- 3. 호스트 데몬 + CLI 왕복")
D = tempfile.mkdtemp(prefix="pty663-")
PY = sys.executable
CLI = os.path.join(HERE, "ptyhost.py")


def cli(*args, backend=None, env_extra=None):
    env = dict(os.environ, FPM_PTY_DIR=D)
    if backend:
        env["FPM_PTY_BACKEND"] = backend
    env.update(env_extra or {})
    r = subprocess.run([PY, CLI, *args], capture_output=True, text=True, env=env, timeout=30)
    return r.returncode, r.stdout, r.stderr


def wait_for(fn, timeout=25.0):   # 전체 재생목록 병렬 부하에서 8초가 모자란 실측(Issue663_7)
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    return fn()


rc, out, err = cli("capture", "--name", "x")
check("호스트 미기동이면 capture rc 3(침묵 성공 금지)", rc == 3, f"rc={rc} err={err.strip()}")

ECHO = [PY, "-c", "import sys;print('tty=%s' % sys.stdin.isatty());print('hello');sys.stdout.flush();"
                  "l=input();print('got:'+l);sys.stdout.flush();input()"]
CHOSEN = ptyhost.resolve_backend()   # 이 머신의 auto — Windows 에 pywinpty 가 없으면 pipe(대화형 불가)
TTY = ptyhost.BACKEND_INTERACTIVE[CHOSEN]
rc, out, err = cli("spawn", "--name", "a", "--cwd", D, *(["--interactive"] if TTY else []), "--", *ECHO)
check("spawn 이 호스트를 자동 기동하고 rc 0", rc == 0, f"rc={rc} out={out!r} err={err.strip()}")
hj = os.path.join(D, "host.json")
info = json.load(open(hj)) if os.path.exists(hj) else {}
check("host.json 기록 — 루프백 bind", info.get("host") == "127.0.0.1", info)
if os.name == "posix":
    check("host.json 권한 0600", oct(os.stat(hj).st_mode & 0o777) == "0o600", oct(os.stat(hj).st_mode & 0o777))
cap = wait_for(lambda: (lambda r: r[1] if "hello" in r[1] else "")(cli("capture", "--name", "a")))
check("capture 에 출력이 보인다", "hello" in cap, repr(cap))
check(f"{CHOSEN} 백엔드 자식의 TTY 여부가 정직하다", f"tty={TTY}" in cap, repr(cap))
if not TTY:
    rc, out, err = cli("spawn", "--name", "i", "--interactive", "--", PY, "-c", "pass")
    check("TTY 없는 머신은 대화형 spawn 을 pywinpty 설치 안내와 함께 거부", rc == 1 and "pywinpty" in err, f"rc={rc} err={err.strip()}")
rc, _, err = cli("send", "--name", "a", "--text", "xyz")
check("send rc 0", rc == 0, err)
rc, _, err = cli("key", "--name", "a", "Enter")
check("key Enter rc 0", rc == 0, err)
cap = wait_for(lambda: (lambda r: r[1] if "got:xyz" in r[1] else "")(cli("capture", "--name", "a")))
check("보낸 글자+Enter 가 자식 stdin 에 닿는다", "got:xyz" in cap, repr(cap))
rc, out, err = cli("spawn", "--name", "a", "--", PY, "-c", "pass")
check("이름 중복 spawn 거부 rc 1", rc == 1 and "a" in err, f"rc={rc} err={err.strip()}")
rc, out, err = cli("list")
rows = [json.loads(x) for x in out.splitlines() if x.strip()]
row = next((r for r in rows if r.get("name") == "a"), {})
check("list 에 살아 있는 창", row.get("alive") is True and row.get("backend") == CHOSEN and row.get("pid"), rows)
rc, out, err = cli("key", "--name", "a", "C-c")
gone = wait_for(lambda: (lambda rr: next((json.loads(x) for x in rr[1].splitlines()
                                          if json.loads(x).get("name") == "a" and not json.loads(x).get("alive")), None))(cli("list")))
check("C-c 로 자식이 끝나면 list alive=false(창은 남아 화면 열람 가능)", bool(gone), gone)
rc, out, err = cli("capture", "--name", "a")
check("끝난 창도 마지막 화면을 읽을 수 있다", "got:xyz" in out, repr(out))
rc, _, err = cli("kill", "--name", "a")
rc2, out, _ = cli("list")
check("kill 이 창을 지운다", rc == 0 and '"a"' not in out, f"rc={rc} out={out!r}")
rc, _, err = cli("kill", "--name", "nope")
check("없는 창 kill rc 1", rc == 1, f"rc={rc}")
# 토큰
s = socket.create_connection(("127.0.0.1", info["port"]), timeout=5)
s.sendall((json.dumps({"op": "list", "token": "wrong"}) + "\n").encode())
resp = json.loads(s.makefile().readline() or "{}")
s.close()
check("틀린 토큰 거부", resp.get("ok") is False and "token" in resp.get("error", ""), resp)
# 대화형 거부(pipe)
rc, out, err = cli("spawn", "--name", "p", "--interactive", "--", PY, "-c", "pass", backend="pipe")
check("pipe 백엔드는 --interactive spawn 을 거부 rc 1", rc == 1 and "pipe" in err, f"rc={rc} err={err.strip()}")
rc, out, err = cli("spawn", "--name", "p2", "--", PY, "-c", "import sys;print('tty=%s'%sys.stdin.isatty())", backend="pipe")
cap = wait_for(lambda: (lambda r: r[1] if "tty=" in r[1] else "")(cli("capture", "--name", "p2")))
check("pipe 백엔드 비대화 명령은 돌고 TTY 아님을 정직하게", rc == 0 and "tty=False" in cap, f"rc={rc} cap={cap!r} err={err}")
rc, _, _ = cli("stop")
check("stop 후 host.json 제거", rc == 0 and wait_for(lambda: not os.path.exists(hj), 5), f"rc={rc}")
rc, _, _ = cli("list")
check("stop 후 list rc 3", rc == 3)

print("- 3-1. SIGINT 무시 부모(Issue666)")
# 비대화형 셸의 `cmd &` 는 자식의 SIGINT 를 무시로 둔다 — 그 아래서 뜬 호스트가 pty 자식에게 무시를 물려주면 C-c 가 버려진다
if CHOSEN != "posix":
    skip("SIGINT 무시 부모에서도 C-c 가 닿는다", f"{CHOSEN} 백엔드는 pty.fork 자식 구간이 없다(posix 전용)")
else:
    import signal
    D2 = tempfile.mkdtemp(prefix="fpmpty666-")

    def cli_ign(*args):
        env = dict(os.environ, FPM_PTY_DIR=D2)
        r = subprocess.run([PY, CLI, *args], capture_output=True, text=True, env=env, timeout=30,
                           preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN))
        return r.returncode, r.stdout, r.stderr

    rc, out, err = cli_ign("spawn", "--name", "g", "--cwd", D2, "--interactive", "--", *ECHO)
    check("무시 부모 아래서 spawn rc 0", rc == 0, f"rc={rc} err={err.strip()}")
    wait_for(lambda: "hello" in cli_ign("capture", "--name", "g")[1])
    cli_ign("key", "--name", "g", "C-c")
    gone = wait_for(lambda: (lambda rr: next((json.loads(x) for x in rr[1].splitlines()
                                              if json.loads(x).get("name") == "g" and not json.loads(x).get("alive")), None))(cli_ign("list")))
    check("SIGINT 무시 부모에서도 C-c 로 자식이 끝난다", bool(gone), gone)
    cli_ign("stop")
    shutil.rmtree(D2, ignore_errors=True)

print("- 4. tmux 백엔드")
if os.name == "nt":
    # Windows 의 기본 백엔드는 conpty(auto 는 tmux 를 고르지 않는다). Windows tmux 포트(jpc1 3.7b)는 -F 의 탭을 '_' 로
    # 바꿔 출력하고(창 이름 t → t_<pid>_0_) shlex 의 POSIX 인용을 cmd.exe 가 못 읽는다 — 미지원(Issue663_7 jpc1 실측)
    skip("tmux 백엔드", "Windows tmux 포트 미지원 — conpty 가 Windows 백엔드")
elif shutil.which("tmux"):
    sock = f"fpmpty663-{os.getpid()}"
    ex = {"FPM_PTY_TMUX_SOCKET": sock}
    rc, out, err = cli("spawn", "--name", "t", "--cwd", D, "--interactive", "--", *ECHO, backend="tmux", env_extra=ex)
    check("tmux spawn rc 0", rc == 0, err)
    cap = wait_for(lambda: (lambda r: r[1] if "hello" in r[1] else "")(cli("capture", "--name", "t", backend="tmux", env_extra=ex)))
    check("tmux capture", "hello" in cap and "tty=True" in cap, repr(cap))
    cli("send", "--name", "t", "--text", "q1", backend="tmux", env_extra=ex)
    cli("key", "--name", "t", "Enter", backend="tmux", env_extra=ex)
    cap = wait_for(lambda: (lambda r: r[1] if "got:q1" in r[1] else "")(cli("capture", "--name", "t", backend="tmux", env_extra=ex)))
    check("tmux send+Enter", "got:q1" in cap, repr(cap))
    rc, out, _ = cli("list", backend="tmux", env_extra=ex)
    check("tmux list", '"t"' in out, out)
    rc, _, _ = cli("kill", "--name", "t", backend="tmux", env_extra=ex)
    rc2, out, _ = cli("list", backend="tmux", env_extra=ex)
    check("tmux kill", rc == 0 and '"t"' not in out, out)
    subprocess.run(["tmux", "-L", sock, "kill-server"], capture_output=True)
else:
    skip("tmux 백엔드", "tmux 없음")

shutil.rmtree(D, ignore_errors=True)
print(f"\n결과: PASS {PASS} / FAIL {FAIL} / SKIP {SKIP}")
sys.exit(1 if FAIL else 0)
