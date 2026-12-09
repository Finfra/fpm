#!/usr/bin/env python3
# ptyhost.py — hub 내장 pty 관리자 (Issue663_7 PW-2). 설계: _doc_arch/windows-port.md «7.»
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유 — services/hub).
# 왜: 핀봇 몸체·board worker·cdf 분할이 tmux 에 기대 Windows 에서 기능이 성립하지 않았다(D4).
#   tmux 가 하던 일은 4가지뿐이다 — 창 띄우기(spawn)·글자 보내기(send·key)·화면 읽기(capture)·닫기(kill).
#   이 4가지를 한 인터페이스로 두고 백엔드를 도구 가용성으로 고른다(windows-port 원칙 3-1).
#
#   백엔드   조건                         TTY  비고
#   tmux     tmux 실행 파일               예   기존 경로 그대로 — 호출측이 분기하지 않게 같은 CLI 로 감싼다
#   posix    POSIX + 표준 pty 모듈        예   macOS·Linux 기본(auto)
#   conpty   Windows + pywinpty           예   Windows 기본(auto) — 없으면 설치 명령을 안내
#   pipe     항상                         아니오 대화형(--interactive) spawn 은 거부한다(거짓 성공 금지)
#
#   posix·conpty·pipe 창은 **호스트 데몬**(이 파일 `serve`)이 소유한다. hub 와 별도 프로세스라
#   hub 재기동(배포 전파마다 일어난다)에 몸체가 죽지 않는다 — tmux 서버와 같은 구조다.
#   데몬은 127.0.0.1 에만 bind 하고, 요청마다 host.json(0600)의 토큰을 요구한다.
#
# CLI (호출측 계약 — board runner·supervisor·핀봇 몸체 기동·cdf):
#   ptyhost.py spawn --name N [--cwd D] [--cols C --rows R] [--interactive] -- CMD...   # 호스트 자동 기동
#   ptyhost.py send --name N --text T         # 글자 그대로(tmux send-keys -l)
#   ptyhost.py key  --name N KEY...           # Enter·C-c·Escape·Tab·BSpace·Up·Down·Left·Right·C-<a-z>
#   ptyhost.py capture --name N [--lines 40]  # 지금 보이는 화면(+스크롤백) — capture-pane 대체
#   ptyhost.py list                           # JSON 1줄/창: name·backend·pid·alive·exit_code
#   ptyhost.py kill --name N · stop · backend · serve
#   env: FPM_PTY_BACKEND=auto|tmux|posix|conpty|pipe · FPM_PTY_DIR(기본 <FPM_TMP_ROOT|/tmp/___pm>/pty)
#        FPM_PTY_TMUX_SOCKET(-L 이름, '/' 포함이면 -S 경로) · FPM_PTY_TMUX_SESSION(기본 pm)
#   rc: 0 성공 · 1 요청 거부·실패 · 2 사용법 · 3 호스트 미기동(spawn 외)
import argparse
import codecs
import json
import os
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata


class PtyError(Exception):
    pass


BACKENDS = ("tmux", "posix", "conpty", "pipe")
BACKEND_INTERACTIVE = {"tmux": True, "posix": True, "conpty": True, "pipe": False}
KEYS = {"Enter": "\r", "Escape": "\x1b", "Tab": "\t", "BSpace": "\x7f", "Space": " ",
        "Up": "\x1b[A", "Down": "\x1b[B", "Right": "\x1b[C", "Left": "\x1b[D"}


def key_bytes(key: str, tty: bool = True) -> str:
    if key == "Enter" and not tty:
        return "\n"            # TTY 가 없으면 줄 끝 변환(icrnl)도 없다 — 줄 단위 입력은 LF 라야 끝난다
    if key in KEYS:
        return KEYS[key]
    if len(key) == 3 and key[:2] == "C-" and key[2].isalpha():
        return chr(ord(key[2].lower()) - 96)
    raise PtyError(f"모르는 키 {key!r} — {', '.join(KEYS)} · C-<a-z>")


# ── 화면 모델 ─────────────────────────────────────────────────────────────────
# capture-pane 대체. claude TUI(Ink)는 «커서 위로 + 줄 지우기» 로 다시 그리므로 바이트를 그대로 쌓으면
# 옛 화면과 새 화면이 섞여 BUSY_RE·❯ 판정이 틀린다. 판정이 보는 것은 «지금 보이는 화면» 이어야 한다.
# 범위: 커서 이동·지우기·스크롤·대체 화면·전각 폭. 색·속성은 버린다(판정에 쓰지 않는다).
def _width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


class Screen:
    SCROLLBACK = 2000

    def __init__(self, cols: int = 200, rows: int = 50):
        self.cols, self.rows = max(1, cols), max(1, rows)
        self.grid = [self._blank() for _ in range(self.rows)]
        self.r = self.c = 0
        self.saved = (0, 0)
        self.alt = None             # 대체 화면 진입 시 (grid, r, c) 보관
        self.scrollback = []
        self.pend = ""              # 잘린 이스케이프 — 다음 feed 와 이어 해석

    def _blank(self):
        return [" "] * self.cols

    def _linefeed(self):
        if self.r < self.rows - 1:
            self.r += 1
            return
        top = self.grid.pop(0)
        if self.alt is None:        # 대체 화면(전체화면 앱)은 스크롤백에 남기지 않는다
            self.scrollback.append("".join(top).rstrip())
            del self.scrollback[:-self.SCROLLBACK]
        self.grid.append(self._blank())

    def _put(self, ch: str):
        w = _width(ch)
        if w == 0:
            if self.c > 0:
                self.grid[self.r][self.c - 1] += ch
            return
        if self.c + w > self.cols:
            self.c = 0
            self._linefeed()
        row = self.grid[self.r]
        row[self.c] = ch
        if w == 2:
            row[self.c + 1] = ""    # 전각의 오른쪽 반 — 합칠 때 사라진다
        self.c += w

    def _erase_line(self, mode: int):
        row = self.grid[self.r]
        lo, hi = {0: (self.c, self.cols), 1: (0, self.c + 1), 2: (0, self.cols)}.get(mode, (0, 0))
        for i in range(lo, min(hi, self.cols)):
            row[i] = " "

    def _erase_display(self, mode: int):
        if mode in (2, 3):
            self.grid = [self._blank() for _ in range(self.rows)]
            if mode == 3:
                self.scrollback = []
            return
        self._erase_line(mode)
        rng = range(self.r + 1, self.rows) if mode == 0 else range(0, self.r)
        for i in rng:
            self.grid[i] = self._blank()

    def _csi(self, body: str, final: str):
        priv = body.startswith("?")
        ps = [int(p) if p.isdigit() else 0 for p in body.lstrip("?>=").split(";")] if body.lstrip("?>=") else []
        n = (ps[0] if ps and ps[0] else 1)
        if priv:
            if final in "hl" and any(p in (47, 1047, 1049) for p in ps):
                if final == "h" and self.alt is None:
                    self.alt = (self.grid, self.r, self.c)
                    self.grid = [self._blank() for _ in range(self.rows)]
                    self.r = self.c = 0
                elif final == "l" and self.alt is not None:
                    self.grid, self.r, self.c = self.alt
                    self.alt = None
            return
        if final == "A":
            self.r = max(0, self.r - n)
        elif final in "Be":
            self.r = min(self.rows - 1, self.r + n)
        elif final in "Ca":
            self.c = min(self.cols - 1, self.c + n)
        elif final == "D":
            self.c = max(0, self.c - n)
        elif final == "E":
            self.r, self.c = min(self.rows - 1, self.r + n), 0
        elif final == "F":
            self.r, self.c = max(0, self.r - n), 0
        elif final in "G`":
            self.c = min(self.cols - 1, n - 1)
        elif final == "d":
            self.r = min(self.rows - 1, n - 1)
        elif final in "Hf":
            row = ps[0] if len(ps) > 0 and ps[0] else 1
            col = ps[1] if len(ps) > 1 and ps[1] else 1
            self.r, self.c = min(self.rows - 1, row - 1), min(self.cols - 1, col - 1)
        elif final == "J":
            self._erase_display(ps[0] if ps else 0)
        elif final == "K":
            self._erase_line(ps[0] if ps else 0)
        elif final == "X":
            row = self.grid[self.r]
            for i in range(self.c, min(self.cols, self.c + n)):
                row[i] = " "
        elif final == "P":
            row = self.grid[self.r]
            del row[self.c:self.c + n]
            row.extend([" "] * (self.cols - len(row)))
        elif final == "@":
            row = self.grid[self.r]
            row[self.c:self.c] = [" "] * n
            del row[self.cols:]
        elif final == "s":
            self.saved = (self.r, self.c)
        elif final == "u":
            self.r, self.c = self.saved
        # m(색)·r(스크롤 영역)·그 밖은 버린다

    def feed(self, data: str):
        s = self.pend + data
        self.pend = ""
        i, n = 0, len(s)
        while i < n:
            ch = s[i]
            if ch == "\x1b":
                if i + 1 >= n:
                    self.pend = s[i:]
                    return
                nx = s[i + 1]
                if nx == "[":
                    j = i + 2
                    while j < n and not ("\x40" <= s[j] <= "\x7e"):
                        j += 1
                    if j >= n:
                        self.pend = s[i:]
                        return
                    self._csi(s[i + 2:j], s[j])
                    i = j + 1
                    continue
                if nx in "]PX^_":            # OSC·DCS·… — BEL 또는 ST(ESC \) 까지 버린다
                    j = i + 2
                    while j < n and s[j] != "\x07" and not (s[j] == "\x1b" and j + 1 < n and s[j + 1] == "\\"):
                        j += 1
                    if j >= n:
                        self.pend = s[i:]
                        return
                    i = j + (1 if s[j] == "\x07" else 2)
                    continue
                if nx in "()*+#%":           # 문자 집합 지정 — 한 글자 더
                    if i + 2 >= n:
                        self.pend = s[i:]
                        return
                    i += 3
                    continue
                if nx == "7":
                    self.saved = (self.r, self.c)
                elif nx == "8":
                    self.r, self.c = self.saved
                elif nx == "M":
                    self.r = max(0, self.r - 1)
                elif nx == "c":
                    self.__init__(self.cols, self.rows)
                i += 2
                continue
            if ch == "\r":
                self.c = 0
            elif ch == "\n" or ch in "\x0b\x0c":
                self._linefeed()
            elif ch == "\x08":
                self.c = max(0, self.c - 1)
            elif ch == "\t":
                self.c = min(self.cols - 1, (self.c // 8 + 1) * 8)
            elif ch >= " " and ch != "\x7f":
                self._put(ch)
            i += 1

    def lines(self, screen_only: bool = False):
        rows = ["".join(r).rstrip() for r in self.grid]
        out = rows if screen_only else self.scrollback + rows
        while out and not out[-1]:
            out = out[:-1]
        return out


# ── 백엔드 선택 단일 지점 ─────────────────────────────────────────────────────
def detect():
    try:
        import pty  # noqa: F401
        posix = os.name == "posix"
    except ImportError:
        posix = False
    try:
        import winpty  # noqa: F401
        wp = True
    except ImportError:
        wp = False
    return {"posix": posix, "winpty": wp, "tmux": bool(shutil.which("tmux"))}


def pick_backend(name: str, posix: bool, winpty: bool, tmux: bool) -> str:
    name = (name or "auto").strip().lower()
    if name == "auto":
        return "posix" if posix else ("conpty" if winpty else "pipe")
    if name not in BACKENDS:
        raise PtyError(f"모르는 백엔드 {name!r} — auto·{'·'.join(BACKENDS)}")
    if name == "tmux" and not tmux:
        raise PtyError("FPM_PTY_BACKEND=tmux 인데 tmux 가 없다 — auto 로 두면 이 OS 의 pty 를 쓴다")
    if name == "posix" and not posix:
        raise PtyError("FPM_PTY_BACKEND=posix 인데 POSIX pty 가 없다(Windows) — auto 또는 conpty")
    if name == "conpty" and not winpty:
        raise PtyError("FPM_PTY_BACKEND=conpty 인데 pywinpty 가 없다 — 설치: python -m pip install pywinpty")
    return name


def resolve_backend() -> str:
    return pick_backend(os.environ.get("FPM_PTY_BACKEND", "auto"), **detect())


def pty_dir() -> str:
    d = os.environ.get("FPM_PTY_DIR", "").strip()
    if d:
        return d
    root = os.environ.get("FPM_TMP_ROOT", "").strip() or os.path.join(
        "/tmp" if os.name == "posix" else tempfile.gettempdir(), "___pm")   # server._tmp_root 와 같은 규칙
    return os.path.join(root, "pty")


# ── 호스트 데몬 쪽 창 ─────────────────────────────────────────────────────────
class Session:
    def __init__(self, name, backend, cmd, cwd, cols, rows, env):
        self.name, self.backend, self.cmd, self.cwd = name, backend, cmd, cwd
        self.screen = Screen(cols, rows)
        self.lock = threading.Lock()
        self.alive, self.exit_code, self.pid = True, None, None
        self.started = time.time()
        self.tty = BACKEND_INTERACTIVE[backend]
        dec = codecs.getincrementaldecoder("utf-8")("replace")
        env = dict(os.environ, **(env or {}), TERM="xterm-256color", COLUMNS=str(cols), LINES=str(rows))
        if backend == "posix":
            import fcntl
            import pty
            import struct
            import termios
            pid, fd = pty.fork()
            if pid == 0:                     # 자식 — pty.fork 가 setsid·제어 터미널을 맡는다(C-c 가 SIGINT 로)
                try:
                    # 부모가 `cmd &` 등으로 SIGINT 를 무시 상태로 뒀으면 execve 가 그대로 물려줘 C-c 가 버려진다(Issue666)
                    for sig in ("SIGINT", "SIGQUIT", "SIGPIPE", "SIGHUP"):
                        signal.signal(getattr(signal, sig), signal.SIG_DFL)
                    signal.pthread_sigmask(signal.SIG_SETMASK, set())
                    os.chdir(cwd)
                    os.execvpe(cmd[0], cmd, env)
                except Exception as e:      # noqa: BLE001 — exec 실패를 화면에 남기고 127
                    os.write(2, f"ptyhost: exec 실패 {cmd[0]}: {e}\r\n".encode())
                os._exit(127)
            self.pid, self.fd = pid, fd
            fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            self._read = lambda: os.read(fd, 65536)
            self._write = lambda b: os.write(fd, b)
        elif backend == "conpty":
            from winpty import PtyProcess
            # argv 리스트 그대로 — pywinpty 는 문자열 명령을 다시 파싱·재인용해 `-c "코드"` 가 깨진다(jpc1 실측)
            self.proc = PtyProcess.spawn(list(cmd), cwd=cwd, env=env, dimensions=(rows, cols))
            self.pid = self.proc.pid
            self._read = lambda: self.proc.read(65536).encode("utf-8", "replace")
            self._write = lambda b: self.proc.write(b.decode("utf-8", "replace"))
        else:                                # pipe — TTY 없음
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            self.proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, creationflags=flags,
                                         start_new_session=(os.name == "posix"))
            self.pid = self.proc.pid
            self._read = lambda: os.read(self.proc.stdout.fileno(), 65536)

            def w(b):
                self.proc.stdin.write(b)
                self.proc.stdin.flush()
            self._write = w
        self._dec = dec
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        while True:
            try:
                b = self._read()
            except (OSError, EOFError):     # Linux pty 는 자식 종료 시 EIO
                b = b""
            except Exception:               # noqa: BLE001 — pywinpty 는 종료 시 자체 예외
                b = b""
            if not b:
                break
            with self.lock:
                self.screen.feed(self._dec.decode(b))
        self.exit_code = self._wait()
        self.alive = False

    def _wait(self):
        try:
            if self.backend == "posix":
                _, st = os.waitpid(self.pid, 0)
                return os.waitstatus_to_exitcode(st)
            if self.backend == "conpty":
                for _ in range(50):
                    if not self.proc.isalive():
                        break
                    time.sleep(0.1)
                return self.proc.exitstatus
            return self.proc.wait()
        except (ChildProcessError, OSError):
            return None

    def write(self, text: str):
        if not self.alive:
            raise PtyError(f"창 {self.name} 의 프로세스가 끝났다(exit {self.exit_code})")
        self._write(text.encode("utf-8"))

    def key(self, k: str):
        if k == "C-c" and self.backend == "pipe":   # TTY 가 없으면 ^C 글자는 시그널이 아니다
            if os.name == "posix":
                os.killpg(self.pid, signal.SIGINT)
            else:
                os.kill(self.pid, signal.CTRL_BREAK_EVENT)
            return
        self.write(key_bytes(k, self.tty))

    def capture(self, lines: int):
        with self.lock:
            return "\n".join(self.screen.lines()[-lines:]) if lines > 0 else "\n".join(self.screen.lines())

    def terminate(self):
        try:
            if self.backend == "posix":
                if self.alive:
                    os.killpg(self.pid, signal.SIGTERM)
                    for _ in range(20):
                        if not self.alive:
                            break
                        time.sleep(0.1)
                    if self.alive:
                        os.killpg(self.pid, signal.SIGKILL)
                os.close(self.fd)
            elif self.backend == "conpty":
                self.proc.terminate(force=True)
            elif self.alive:
                self.proc.kill()
        except (OSError, ProcessLookupError):
            pass

    def row(self):
        return {"name": self.name, "backend": self.backend, "pid": self.pid, "alive": self.alive,
                "exit_code": self.exit_code, "cwd": self.cwd, "started": int(self.started)}


class Host:
    def __init__(self, d):
        self.d = d
        self.sessions = {}
        self.lock = threading.Lock()
        self.token = secrets.token_hex(16)
        self.stop_ev = threading.Event()

    def handle(self, req):
        if not secrets.compare_digest(str(req.get("token", "")), self.token):
            raise PtyError("token 불일치 — host.json 의 토큰이 필요하다")
        op = req.get("op")
        if op == "list":
            with self.lock:
                return {"rows": [s.row() for s in self.sessions.values()]}
        if op == "stop":
            self.stop_ev.set()
            return {}
        name = str(req.get("name", "")).strip()
        if not name:
            raise PtyError("name 이 없다")
        if op == "spawn":
            backend = req.get("backend") or "posix"
            if backend not in ("posix", "conpty", "pipe"):
                raise PtyError(f"호스트가 맡지 않는 백엔드 {backend!r}")
            if req.get("interactive") and not BACKEND_INTERACTIVE[backend]:
                raise PtyError(f"{backend} 백엔드는 TTY 가 없어 대화형 창을 띄울 수 없다 — "
                               "Windows 는 python -m pip install pywinpty 후 auto(conpty)")
            cmd = req.get("cmd") or []
            if not cmd:
                raise PtyError("cmd 가 없다")
            cwd = req.get("cwd") or os.getcwd()
            if not os.path.isdir(cwd):
                raise PtyError(f"cwd 없음: {cwd}")
            with self.lock:
                if name in self.sessions:
                    raise PtyError(f"창 {name} 이 이미 있다 — kill 후 다시")
                self.sessions[name] = Session(name, backend, cmd, cwd, int(req.get("cols") or 200),
                                              int(req.get("rows") or 50), req.get("env"))
                return {"row": self.sessions[name].row()}
        with self.lock:
            s = self.sessions.get(name)
        if s is None:
            raise PtyError(f"창 {name} 이 없다")
        if op == "send":
            s.write(str(req.get("text", "")))
            return {}
        if op == "key":
            for k in req.get("keys") or []:
                s.key(k)
            return {}
        if op == "capture":
            return {"text": s.capture(int(req.get("lines") or 0))}
        if op == "kill":
            s.terminate()
            with self.lock:
                self.sessions.pop(name, None)
            return {}
        raise PtyError(f"모르는 op {op!r}")

    def serve(self):
        os.makedirs(self.d, exist_ok=True)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))           # 루프백만 — hub 개방 모드(0.0.0.0)와 무관하게 원격에서 창을 못 띄운다
        srv.listen(16)
        srv.settimeout(0.5)
        hj = os.path.join(self.d, "host.json")
        tmp = hj + f".{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"host": "127.0.0.1", "port": srv.getsockname()[1], "token": self.token,
                       "pid": os.getpid(), "started": int(time.time())}, f)
        os.replace(tmp, hj)
        try:
            while not self.stop_ev.is_set():
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                threading.Thread(target=self._conn, args=(conn,), daemon=True).start()
        finally:
            with self.lock:
                for s in list(self.sessions.values()):
                    s.terminate()
                self.sessions.clear()
            try:
                if json.load(open(hj)).get("pid") == os.getpid():
                    os.remove(hj)
            except (OSError, ValueError):
                pass
            srv.close()

    def _conn(self, conn):
        with conn:
            try:
                conn.settimeout(10)
                line = conn.makefile("r", encoding="utf-8").readline()
                resp = dict(self.handle(json.loads(line or "{}")), ok=True)
            except PtyError as e:
                resp = {"ok": False, "error": str(e)}
            except Exception as e:          # noqa: BLE001 — 데몬은 요청 하나 때문에 죽지 않는다, 원인은 답에 싣는다
                resp = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            try:
                conn.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            except OSError:
                pass


# ── 클라이언트 ────────────────────────────────────────────────────────────────
class NotRunning(Exception):
    pass


def _host_info(d):
    try:
        return json.load(open(os.path.join(d, "host.json")))
    except (OSError, ValueError):
        raise NotRunning(f"pty 호스트 미기동({d}) — spawn 이 자동 기동한다")


def _call(d, req):
    info = _host_info(d)
    try:
        s = socket.create_connection((info["host"], info["port"]), timeout=10)
    except OSError:
        raise NotRunning(f"pty 호스트 응답 없음(pid {info.get('pid')}, 남은 host.json) — spawn 이 다시 기동한다")
    with s:
        s.sendall((json.dumps(dict(req, token=info["token"])) + "\n").encode("utf-8"))
        resp = json.loads(s.makefile("r", encoding="utf-8").readline() or "{}")
    if not resp.get("ok"):
        raise PtyError(resp.get("error") or "호스트가 빈 답을 냈다")
    return resp


def _ensure_host(d):
    try:
        _call(d, {"op": "list"})
        return
    except NotRunning:
        pass
    os.makedirs(d, exist_ok=True)
    try:
        os.remove(os.path.join(d, "host.json"))   # 응답 없는 남은 파일 — 새 호스트가 덮어쓴다
    except OSError:
        pass
    log = open(os.path.join(d, "host.log"), "ab")
    kw = {"start_new_session": True} if os.name == "posix" else {
        "creationflags": getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve"], stdin=subprocess.DEVNULL,
                     stdout=log, stderr=log, env=dict(os.environ, FPM_PTY_DIR=d), **kw)
    for _ in range(100):
        time.sleep(0.05)
        try:
            _call(d, {"op": "list"})
            return
        except NotRunning:
            continue
    raise PtyError(f"pty 호스트 기동 실패 — {os.path.join(d, 'host.log')} 확인")


class Tmux:
    """tmux 백엔드 — 기존 경로를 같은 CLI 로. 끝난 창도 화면을 읽도록 remain-on-exit."""

    def __init__(self):
        sock = os.environ.get("FPM_PTY_TMUX_SOCKET", "").strip()
        self.base = ["tmux"] + ((["-S", sock] if "/" in sock else ["-L", sock]) if sock else [])
        self.sess = os.environ.get("FPM_PTY_TMUX_SESSION", "pm").strip() or "pm"

    def run(self, *a, check=True):
        r = subprocess.run(self.base + list(a), capture_output=True, text=True)
        if check and r.returncode:
            raise PtyError(f"tmux {a[0]} 실패: {r.stderr.strip()}")
        return r

    def names(self):
        r = self.run("list-windows", "-t", self.sess, "-F", "#{window_name}\t#{pane_pid}\t#{pane_dead}\t#{pane_dead_status}",
                     check=False)
        rows = []
        for ln in r.stdout.splitlines() if r.returncode == 0 else []:
            n, pid, dead, st = (ln.split("\t") + ["", "", "", ""])[:4]
            rows.append({"name": n, "backend": "tmux", "pid": int(pid) if pid.isdigit() else None,
                         "alive": dead != "1", "exit_code": int(st) if st.lstrip("-").isdigit() else None})
        return rows

    def tgt(self, name):
        if not any(r["name"] == name for r in self.names()):
            raise PtyError(f"창 {name} 이 없다")
        return f"{self.sess}:{name}"

    def spawn(self, name, cmd, cwd, cols, rows, interactive, env):
        if any(r["name"] == name for r in self.names()):
            raise PtyError(f"창 {name} 이 이미 있다 — kill 후 다시")
        line = shlex.join(cmd)
        if self.run("has-session", "-t", self.sess, check=False).returncode:
            self.run("new-session", "-d", "-s", self.sess, "-n", name, "-c", cwd, "-x", str(cols), "-y", str(rows), line)
        else:
            self.run("new-window", "-d", "-t", f"{self.sess}:", "-n", name, "-c", cwd, line)
        self.run("set-option", "-w", "-t", f"{self.sess}:{name}", "remain-on-exit", "on", check=False)

    def send(self, name, text):
        self.run("send-keys", "-t", self.tgt(name), "-l", text)

    def key(self, name, keys):
        t = self.tgt(name)
        for k in keys:
            key_bytes(k)                      # 같은 키 어휘만 받는다(검증)
            self.run("send-keys", "-t", t, k)

    def capture(self, name, lines):
        a = ["capture-pane", "-p", "-J", "-t", self.tgt(name)]
        if lines > 0:
            a += ["-S", f"-{lines}"]
        out = self.run(*a).stdout.rstrip("\n").split("\n")
        while out and not out[-1].rstrip():
            out.pop()
        return "\n".join(x.rstrip() for x in (out[-lines:] if lines > 0 else out))

    def kill(self, name):
        self.run("kill-window", "-t", self.tgt(name))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ptyhost.py", description="hub 내장 pty 관리자 (Issue663_7)")
    sub = ap.add_subparsers(dest="op", required=True)
    sp = sub.add_parser("spawn")
    sp.add_argument("--name", required=True)
    sp.add_argument("--cwd", default=os.getcwd())
    sp.add_argument("--cols", type=int, default=200)
    sp.add_argument("--rows", type=int, default=50)
    sp.add_argument("--interactive", action="store_true", help="TTY 필수(대화형 몸체) — pipe 백엔드면 거부")
    sp.add_argument("cmd", nargs=argparse.REMAINDER)
    s = sub.add_parser("send")
    s.add_argument("--name", required=True)
    s.add_argument("--text", required=True)
    k = sub.add_parser("key")
    k.add_argument("--name", required=True)
    k.add_argument("keys", nargs="+")
    c = sub.add_parser("capture")
    c.add_argument("--name", required=True)
    c.add_argument("--lines", type=int, default=0)
    kl = sub.add_parser("kill")
    kl.add_argument("--name", required=True)
    for n in ("list", "stop", "backend", "serve"):
        sub.add_parser(n)
    a = ap.parse_args(argv)
    d = pty_dir()
    try:
        if a.op == "serve":
            Host(d).serve()
            return 0
        if a.op == "backend":
            print(json.dumps(dict(detect(), chosen=resolve_backend())))
            return 0
        if a.op == "stop":
            _call(d, {"op": "stop"})
            return 0
        backend = resolve_backend()
        tm = Tmux() if backend == "tmux" else None
        if a.op == "spawn":
            cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
            if not cmd:
                print("⛔ spawn: -- 뒤에 명령이 없다", file=sys.stderr)
                return 2
            if tm:
                tm.spawn(a.name, cmd, a.cwd, a.cols, a.rows, a.interactive, None)
            else:
                _ensure_host(d)
                _call(d, {"op": "spawn", "name": a.name, "cmd": cmd, "cwd": os.path.abspath(a.cwd), "cols": a.cols,
                          "rows": a.rows, "interactive": a.interactive, "backend": backend})
            print(a.name)
        elif a.op == "send":
            tm.send(a.name, a.text) if tm else _call(d, {"op": "send", "name": a.name, "text": a.text})
        elif a.op == "key":
            tm.key(a.name, a.keys) if tm else _call(d, {"op": "key", "name": a.name, "keys": a.keys})
        elif a.op == "capture":
            txt = tm.capture(a.name, a.lines) if tm else _call(d, {"op": "capture", "name": a.name, "lines": a.lines})["text"]
            print(txt)
        elif a.op == "kill":
            tm.kill(a.name) if tm else _call(d, {"op": "kill", "name": a.name})
        elif a.op == "list":
            rows = tm.names() if tm else _call(d, {"op": "list"})["rows"]
            for r in rows:
                print(json.dumps(r, ensure_ascii=False))
        return 0
    except NotRunning as e:
        print(f"⛔ {e}", file=sys.stderr)
        return 3
    except PtyError as e:
        print(f"⛔ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
