#!/usr/bin/env python3
# playlist-run.py — 재생목록 md 표를 위에서 아래로 실행하고 행별 결과를 낸다 (Issue543 M1-0·M1-2)
#
# 왜: tdd/playlist.md·tdd/release.md 는 «무엇을 어떤 순서로 돌리나» 의 인덱스인데, 행을 실제로
#   돌리고 결과를 모으는 주체가 없었다(codex plan-check high, 2026-09-27). 사람이 행마다 명령을
#   복사해 돌리면 건너뛴 행이 «통과» 로 기억된다. 인덱스를 그대로 읽어 돌리면 표가 곧 실행 계획이다.
#
# 행 분류 — 실행 열(헤더 `실행`)을 본다:
#   none      `—` 로 시작 — 실행 수단이 아직 없다(🚧 plan). 셀 안의 백틱 경로를 **실행하지 않는다**
#   manual    `수동` 으로 시작 — `--manual <id>=<결과>[:<근거>]` 로만 결과가 생긴다
#   hub       `hub 기동 필요` 문구 — 러너가 **후보의 hub** 를 임시 포트·격리 상태로 띄워 그 hub 에 대해 돌린다
#             (Issue662). 셀 안의 백틱 명령을 **전부** 차례로 돈다. 명령은 env FPM_HUB_BASE 로 hub 를 받는다
#   external  `기동 필요`·`외부 대기` 문구(hub 외) — 후보 코드가 아닌 외부 상태를 검사하게 되므로 돌리지 않는다
#   command   첫 백틱 명령(`bash …`·`python3 …`·`node …` 또는 `*.sh|*.py|*.js` 경로)
# 결과: rc 0 → pass · rc 3 → partial(하위 러너가 건너뛴 행을 보고) · 그 외 → fail · 분류 none·manual(미기록)·external → skip
#   hub 기동 실패는 fail 이다 — skip 으로 두면 «hub 행이 영원히 안 돈다» 가 partial 뒤에 숨는다(Issue662 의 원인)
#
# hub 격리 (Issue662): 운영 hub(9876)를 검사하면 후보가 아니라 지금 떠 있는 코드를 본다. 그래서
#   <repo>/plugins/fpm-core/services/hub/server.py 를 HTM_SERVER_HOST=127.0.0.1 · 빈 포트 ·
#   FPM_TMP_ROOT=<임시>(pid·tokens·log 분리 — Issue518) 로 띄우고 /healthz 200 을 기다린다.
#   첫 hub 행에서 1회 띄워 같은 실행의 hub 행이 공유하고, 실행이 끝나면(성공·실패·중단) 종료·임시 폴더 삭제.
#   기동 대기 상한: env FPM_PLAYLIST_HUB_WAIT 초(기본 40)
#
# 사용: python3 tdd/playlist-run.py <playlist.md> [--rows-out <tsv>] [--rows-ext] [--red-ledger <tsv>]
#                                 [--manual id=result[:note]]... [--only id,id] [--timeout 초] [--log-dir <dir>] [--list]
#                                 [--version X.Y.Z]   (출고 버전 — `best-effort <X.Y.Z>` 표지 행 판정, Issue779)
#                                 [--changed [--changed-range A..B [--git-root <repo>]]]
#   --changed-range: --changed 의 기준을 작업트리 대신 두 커밋 사이 diff 로 (Issue764 — run-remote.sh --changed 가 후보 커밋 기준으로 고른다)
#   --authoring-only: 실행 열에 `저작 머신 전용` 을 적은 행 id 만 출력(Issue769)
# exit: 0 전 행 pass · 3 fail 없이 skip·partial 존재 · 1 fail 존재 · 2 입력 오류(표 없음·행 0건·잘못된 --manual)
#
# 증적 확장 (Issue671 — prj3 격리 diff 리뷰 `fbot-review/1` tests 블록의 원천):
#   --rows-out TSV 는 기본 3열(`id · 결과 · 비고`)이다 — 기존 소비자(fpm-deploy-record·prj3 fbot-isolation `_read_rows` 는
#   비고를 «둘째 탭 이후 전부» 로 읽는다)가 있어 기본 출력은 바이트 단위로 불변이다.
#   --rows-ext (또는 env FPM_ROWS_EXT=1) 일 때만 뒤에 3열이 붙는다(앞 3열·순서 불변):
#     4 ms   행 명령의 실행 시간(정수 ms) — 안 돈 행·재사용 행은 0
#     5 red  `observed`(이 행의 «첫 실행» 이 rc≠0 — 구현 전 red 먼저를 관측) · `green_first`(첫 실행이 통과) ·
#            `none`(장부에 기록 없음). 관측 없이 observed 로 올리지 않는다
#     6 log  --log-dir 의 행 로그 경로(없으면 빈칸)
#   red 장부(--red-ledger, 기본 <repo>/tdd/results/red-first.tsv — gitignore 폴더라 작업 diff 를 오염시키지 않는다):
#     행 id 별 «이 checkout 에서의 첫 실행» 1줄을 append-only 로 남긴다 — `id · epoch · rc · 결과 · 발췌`.
#     실행 수단이 없거나(skip) 판정 불가(partial rc 3·timeout rc 124)인 실행은 기록하지 않아 다음 실행이 «첫 실행» 이 된다.
#     장부는 --rows-ext 와 무관하게 항상 쓴다 — 워커가 구현 전에 평범하게 돌린 실행이 곧 red 관측이다
#
# 같은 실행 안의 중복 명령: env FPM_PLAYLIST_MEMO=<dir> 가 있으면 명령 문자열 기준으로 결과를 재사용한다
#   (release.md 1행이 부르는 개발 재생목록 안의 release-check 를 2행이 다시 돌리지 않게 — 분 단위다).
import argparse
import hashlib
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import shlex
import time
import urllib.error
import urllib.request

RESULTS = ("pass", "fail", "skip", "partial")
# 실행 열 표지 — 저작 머신(prj3 도구 보유)에서만 성립하는 행. 소비자엔 그 도구가 없어 영구 partial 이다(Issue769).
#   저작 머신의 전 행 실행은 그대로 돌린다 — 거르는 곳은 원격 러너(tdd/run-remote.sh)의 행 선택뿐이다
AUTHORING_MARK = "저작 머신 전용"
# 실행 열 표지 — `best-effort <X.Y.Z>`: 출고 버전(--version)이 X.Y.Z **미만**이면 이 행의 fail·partial 이
#   러너 rc 를 막지 않는다. 행 결과는 바꾸지 않고(숨기지 않는다) 비고 머리에 `[best-effort <X.Y.Z]` 를 붙여
#   기록기(scripts/fpm-deploy-record.sh)가 버전을 재확인해 result 를 정한다. 첫 사용: native-windows 행
#   (Windows 는 0.8.4 비공식·0.8.5 부터 공식 — _doc_arch/decisions.md «Windows 공식 지원 시점», Issue779)
BEST_EFFORT = re.compile(r"best-effort\s*<\s*(\d+(?:\.\d+)*)")


def ver_tuple(v):
    try:
        return tuple(int(x) for x in v.strip().lstrip("v").split("."))
    except ValueError:
        return None


def best_effort_until(run, version):
    """행이 `best-effort <X>` 표지를 달고 출고 버전이 X 미만이면 X(문자열), 아니면 None."""
    m = BEST_EFFORT.search(run)
    if not m or not version:
        return None
    v, lim = ver_tuple(version), ver_tuple(m.group(1))
    if v is None or lim is None or v >= lim:
        return None
    return m.group(1)
CMD_HEAD = re.compile(r"^(bash|sh|python3|python|node|env)\s")
PY_HEAD = re.compile(r"^python3?\s+")
CMD_PATH = re.compile(r"^[\w./-]+\.(sh|py|js)(\s|$)")
# .py 행은 이 러너를 띄운 인터프리터로 — 러너는 sh/fbot-python.sh 가 고른 것(run-playlist.sh)이다.
#   맨 "python3" 는 Windows 스토어 스텁·3.10 호스트에서 다른 판을 집는다 (Issue663_5)
INTERP = {"sh": "bash", "py": shlex.quote(sys.executable), "js": "node"}


def split_row(line):
    s = line.strip().replace("\\|", "\x00")
    if not (s.startswith("|") and s.endswith("|")):
        return None
    return [c.strip().replace("\x00", "|") for c in s[1:-1].split("|")]


def parse(path):
    """첫 번째 `id`·`실행` 헤더를 가진 표의 행 목록."""
    lines = open(path, encoding="utf-8").read().splitlines()
    rows, cols = [], None
    for line in lines:
        cells = split_row(line)
        if cells is None:
            if cols is not None and rows:
                break  # 표 끝
            continue
        if cols is None:
            if "id" in cells and "실행" in cells:
                cols = {name: i for i, name in enumerate(cells)}
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            continue  # 구분 행
        rid = cells[cols["id"]].strip("` ") if len(cells) > cols["id"] else ""
        run = cells[cols["실행"]] if len(cells) > cols["실행"] else ""
        if rid:
            rows.append((rid, run))
    return rows


def row_lines(path):
    """id → 그 행의 원문 줄 (parse 와 같은 표·같은 id 판정). --changed 의 «새로 쓰거나 고친 행» 대조용."""
    out, cols, seen_row = {}, None, False
    for line in open(path, encoding="utf-8").read().splitlines():
        cells = split_row(line)
        if cells is None:
            if cols is not None and seen_row:
                break
            continue
        if cols is None:
            if "id" in cells and "실행" in cells:
                cols = {name: i for i, name in enumerate(cells)}
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            continue
        rid = cells[cols["id"]].strip("` ") if len(cells) > cols["id"] else ""
        if rid:
            out[rid] = line
            seen_row = True
    return out


# Issue715 — --changed 판정. 러너 자체가 바뀌면 어느 행이 닿는지 말할 수 없으므로 전건
RUNNER_FILES = ("tdd/playlist-run.py", "tdd/run-playlist.sh")


def changed_rows(root, pl, rows, rng="", git_root=""):
    """작업트리 변경(미추적 포함)이 닿는 행 id 집합, 또는 None(=전건 — git 판정 불가·러너 변경).

    prj3 tdd/run.sh --changed 와 같은 휴리스틱(Issue715): 행 실행 열의 백틱 명령 문자열 + 그 명령이 부르는
    파일 본문 1단계가 변경 파일의 경로·basename 을 언급하면 «닿는다». 재생목록에서 새로 쓰거나 고친 행은 무조건.
    휴리스틱이라 놓칠 수 있다 — 종결용 최소선이고, 놓침은 전건 실행(배치·출고 R1)이 잡는다.

    rng = `A..B` 이면 작업트리 대신 **두 커밋 사이 변경**을 본다(Issue764 — 원격 러너의 후보는 커밋이라
    미커밋 변경이 실리지 않는다). git 은 git_root(기본 root)에서 돈다 — 원격 러너는 후보 트리를 임시 폴더에
    펴고 그 재생목록을 넘기므로, 행·명령 본문은 후보 트리(root)에서, 커밋 대조는 원본 repo 에서 읽는다."""
    def git(*args):
        return subprocess.run(["git", "-C", git_root or root, *args], capture_output=True, text=True)

    if rng:
        base, _, rev = rng.partition("..")
        if not base or not rev:
            return None
        # --no-renames: 이름 바꾸기를 삭제+추가로 받아 구·신 경로가 모두 변경으로 잡힌다(작업트리 판정의 R 처리와 같은 효과)
        st = git("diff", "--name-only", "--no-renames", "-z", base, rev)
        if st.returncode != 0:
            return None
        changed = [t for t in st.stdout.split("\0") if t]
        old_rev = base
    else:
        st = git("status", "--porcelain", "-uall", "-z")
        if st.returncode != 0:
            return None
        changed, toks, i = [], st.stdout.split("\0"), 0
        while i < len(toks):
            ent = toks[i]
            i += 1
            if len(ent) <= 3:
                continue
            changed.append(ent[3:])
            if ent[0] in "RC" and i < len(toks):  # rename·copy 는 다음 토큰이 상태 접두 없는 구 경로
                if toks[i]:
                    changed.append(toks[i])
                i += 1
        old_rev = "HEAD"
    if not changed:
        return set()
    if any(f in changed for f in RUNNER_FILES):
        return None
    pl_rel = os.path.relpath(pl, root).replace(os.sep, "/")
    hit = set()
    if pl_rel in changed:
        old = set(git("show", old_rev + ":" + pl_rel).stdout.splitlines())
        hit |= {rid for rid, line in row_lines(pl).items() if line not in old}
    paths = [c for c in changed if c != pl_rel]
    base = {os.path.basename(c) for c in paths}
    for rid, run in rows:
        text = " ".join(re.findall(r"`([^`]+)`", run))
        for tok in re.findall(r"[^\s'\"();&|<>=]+", text):  # 명령이 부르는 파일 본문 1단계
            f = os.path.join(root, tok)
            if os.path.isfile(f) and os.path.getsize(f) < 1_000_000:
                try:
                    text += "\n" + open(f, encoding="utf-8", errors="ignore").read()
                except OSError:
                    pass
        if any(p in text for p in paths) or any(b in text for b in base):
            hit.add(rid)
    return hit


def classify(run):
    t = run.strip()
    if t.startswith("—") or t.startswith("-") or not t:
        return "none", t.lstrip("—- ").strip()
    if t.startswith("수동"):
        return "manual", t
    if "hub 기동 필요" in t:
        cmds = commands(t)
        return ("hub", " && ".join(cmds)) if cmds else ("none", t)
    if "기동 필요" in t or "외부 대기" in t:
        return "external", t
    cmds = commands(t)
    return ("command", cmds[0]) if cmds else ("none", t)


def commands(cell):
    """셀 안 백틱 명령들 — 실행 가능한 것만, 나온 순서대로."""
    out = []
    for span in re.findall(r"`([^`]+)`", cell):
        span = span.strip()
        py = PY_HEAD.match(span)
        if py:  # 행에 적힌 `python3 …` 도 같은 인터프리터로 (Issue663_5)
            out.append(f"{INTERP['py']} {span[py.end():]}")
            continue
        if CMD_HEAD.match(span):
            out.append(span)
            continue
        m = CMD_PATH.match(span)
        if m:
            out.append(f"{INTERP[m.group(1)]} {span}")
    return out


class IsolatedHub:
    """후보 repo 의 hub 를 격리 상태로 1회 띄운다 (Issue662). start() 는 (base_url, None) 또는 (None, 사유)."""

    def __init__(self, root, log_dir):
        self.server = os.path.join(root, "plugins", "fpm-core", "services", "hub", "server.py")
        self.log_dir = log_dir
        self.proc = None
        self.tmp = ""
        self.result = None  # 첫 start() 결과를 같은 실행 안에서 재사용 — 실패도 다시 시도하지 않는다

    def start(self):
        if self.result is None:
            self.result = self._start()
        return self.result

    def _start(self):
        if not os.path.isfile(self.server):
            return None, f"hub 기동 실패 — 후보에 hub 없음: {os.path.relpath(self.server)}"
        self.tmp = tempfile.mkdtemp(prefix="playlist-hub.")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log_path = os.path.join(self.log_dir or self.tmp, "hub.log")
        env = dict(os.environ, HTM_SERVER_HOST="127.0.0.1", HTM_SERVER_PORT=str(port),
                   FPM_TMP_ROOT=os.path.join(self.tmp, "root"),
                   AOA_MQ_TICK=os.path.join(self.tmp, "no-aoa-mq-tick"))  # 운영 큐 무접촉
        self.log = open(log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen([sys.executable, self.server], env=env, stdout=self.log,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     start_new_session=True)
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + float(os.environ.get("FPM_PLAYLIST_HUB_WAIT", "40"))
        while time.time() < deadline:
            if self.proc.poll() is not None:
                return None, f"hub 기동 실패 — 종료 rc {self.proc.returncode}: {self._log_tail(log_path)}"
            try:
                with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                    if r.status == 200:
                        print(f"  ⓗ hub 격리 기동 {base} (pid {self.proc.pid})", flush=True)
                        return base, None
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.3)
        return None, f"hub 기동 실패 — healthz 대기 초과: {self._log_tail(log_path)}"

    def _log_tail(self, path):
        try:
            self.log.flush()
            return last_line(open(path, encoding="utf-8", errors="replace").read()) or "(출력 없음)"
        except OSError:
            return "(로그 없음)"

    def _kill(self, hard):
        # POSIX 는 새 세션의 프로세스 그룹째 보낸다. 네이티브 Windows 에는 os.killpg·SIGKILL 이 없다 —
        #   자식 하나(hub 서버)만 띄우므로 Popen.terminate()/kill() 로 충분하다(Issue770: AttributeError 로 hub 가 남아
        #   임시 폴더 삭제가 «Device or resource busy» 로 막혔다)
        if hasattr(os, "killpg"):
            os.killpg(self.proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
        elif hard:
            self.proc.kill()
        else:
            self.proc.terminate()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self._kill(False)
                self.proc.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    self._kill(True)
                    self.proc.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        if self.proc:
            self.log.close()
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)


def last_line(text):
    for ln in reversed(text.splitlines()):
        ln = re.sub(r"\x1b\[[0-9;]*m", "", ln).strip()
        if ln:
            return ln[:160]
    return ""


LEDGER_HEAD = "# id\tepoch\trc\t결과\t발췌 — 행 id 별 첫 실행 (playlist-run.py, Issue671)\n"
TIMEOUT_RC = 124


def ledger_read(path):
    """장부 → {행 id: (epoch, rc, 결과, 발췌)}. 없거나 깨진 줄은 무시 — 기록 없음은 none 이다."""
    out = {}
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return out
    for ln in lines:
        c = ln.split("\t", 4)
        if ln.startswith("#") or len(c) < 4 or not c[0].strip() or c[0] in out:
            continue
        out[c[0]] = (c[1], c[2], c[3], c[4] if len(c) > 4 else "")
    return out


def ledger_append(path, rid, rc, res, tail):
    """첫 실행 1줄 append. results 폴더에는 `*` gitignore 를 둔다(없을 때만)."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    gi = os.path.join(d, ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w", encoding="utf-8") as f:
            f.write("*\n")
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8") as f:
        if new:
            f.write(LEDGER_HEAD)
        f.write(f"{rid}\t{int(time.time())}\t{rc}\t{res}\t{tail.replace(chr(9), ' ').replace(chr(10), ' ')}\n")


def red_state(entry):
    """장부 항목 → observed | green_first | none. 첫 실행이 실패(rc≠0)일 때만 observed."""
    if not entry:
        return "none"
    return {"fail": "observed", "pass": "green_first"}.get(entry[2], "none")


# bash 해석 (Issue764) — Windows 네이티브 python 의 subprocess(["bash", …]) 는 CreateProcess 규칙상 PATH 보다
#   System32 의 WSL 스텁(bash.exe)을 먼저 잡는다(2026.11.16 jpc1 실측: 행이 «https://aka.ms/wslstore» rc 1 로 전멸).
#   해석은 번들 단일 지점 hooks/lib/bash-resolve.py 에 맡긴다(prj3 소유 — 여기 후보 목록을 복제하지 않는다).
#   그 모듈이 없는 트리(재생목록만 든 fixture 등)에서는 종전대로 맨 "bash" 다
_BASH_RESOLVE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "plugins", "fpm-core", "hooks", "lib", "bash-resolve.py")


def bash_bin(env=None, is_windows=None, exists=None):
    """행 명령을 돌릴 bash. Windows 에서 Git Bash 를 못 찾으면 None — 호출자는 WSL 스텁으로 폴백하지 않고 fail 로 낸다."""
    if not os.path.isfile(_BASH_RESOLVE):
        return "bash"
    import importlib.util
    spec = importlib.util.spec_from_file_location("fpm_bash_resolve", _BASH_RESOLVE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.resolve_bash(env=env, is_windows=is_windows, exists=exists)


def run_cmd(cmd, cwd, timeout, log_path, extra_env=None):
    memo_dir = os.environ.get("FPM_PLAYLIST_MEMO", "")
    key = hashlib.sha1(f"{cwd}\n{cmd}".encode()).hexdigest()
    memo = os.path.join(memo_dir, key) if memo_dir else ""
    if memo and os.path.isfile(memo):
        rc, tail = open(memo, encoding="utf-8").read().split("\t", 1)
        return int(rc), tail, 0.0, True
    t0 = time.time()
    env = dict(os.environ, REPO_DIR=cwd, **(extra_env or {}))
    bash = bash_bin()
    try:
        if not bash:
            rc, out = 127, "bash 해석 실패 — Git Bash 를 찾지 못함(FPM_BASH 로 지정 · WSL 스텁으로 폴백하지 않는다)"
        else:
            p = subprocess.run([bash, "-c", cmd], cwd=cwd, env=env, capture_output=True,
                               text=True, errors="replace", timeout=timeout)
            rc, out = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        rc = 124
        out = ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""))
        out += f"\ntimeout {timeout}s"
    dt = time.time() - t0
    if log_path:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(f"$ {cmd}\n# rc={rc} {dt:.1f}s\n{out}")
    tail = last_line(out)
    if memo:
        os.makedirs(memo_dir, exist_ok=True)
        with open(memo, "w", encoding="utf-8") as f:
            f.write(f"{rc}\t{tail}")
    return rc, tail, dt, False


def main():
    ap = argparse.ArgumentParser(description="재생목록 md 표 실행기 (Issue543)")
    ap.add_argument("playlist")
    ap.add_argument("--rows-out", default="")
    ap.add_argument("--rows-ext", action="store_true", default=os.environ.get("FPM_ROWS_EXT") == "1")
    ap.add_argument("--red-ledger", default="")
    ap.add_argument("--manual", action="append", default=[])
    ap.add_argument("--only", default="")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--version", default="",
                    help="출고 버전 — 실행 열 `best-effort <X.Y.Z>` 표지 행은 이 버전이 X.Y.Z 미만일 때 rc 를 막지 않는다 (Issue779)")
    ap.add_argument("--log-dir", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--authoring-only", action="store_true",
                    help="실행 열에 `저작 머신 전용` 을 적은 행의 id 만 한 줄씩 출력하고 끝낸다 (Issue769 — 원격 러너가 소비자에 못 싣는 행을 거른다)")
    ap.add_argument("--changed", action="store_true",
                    help="작업트리 변경이 닿는 행만 (Issue715 — 핀봇 배분 기본 완료 조항의 «영향 행 회귀»)")
    ap.add_argument("--changed-range", default="", metavar="A..B",
                    help="--changed 의 기준을 작업트리 대신 두 커밋 사이 변경으로 (Issue764 — 원격 러너 후보 커밋)")
    ap.add_argument("--git-root", default="",
                    help="--changed-range 의 git 을 돌릴 repo (기본 = 재생목록의 repo)")
    a = ap.parse_args()
    if a.changed_range:
        a.changed = True

    pl = os.path.abspath(a.playlist)
    if not os.path.isfile(pl):
        print(f"❌ 재생목록 없음: {a.playlist}", file=sys.stderr)
        return 2
    # 재생목록은 <repo>/tdd/ 에 있다 — 명령은 repo 루트 기준 상대경로다
    root = os.path.dirname(os.path.dirname(pl))
    rows = parse(pl)
    if not rows:
        print(f"❌ 행 0건 — `id`·`실행` 헤더 표를 찾지 못했다: {a.playlist}", file=sys.stderr)
        return 2

    if a.authoring_only:
        for rid, run in rows:
            if AUTHORING_MARK in run:
                print(rid)
        return 0

    manual = {}
    for m in a.manual:
        rid, _, rest = m.partition("=")
        res, _, note = rest.partition(":")
        if not rid or res not in RESULTS:
            print(f"❌ --manual 형식: <id>=<{'|'.join(RESULTS)}>[:근거] (got {m!r})", file=sys.stderr)
            return 2
        manual[rid] = (res, note)
    only = {x.strip() for x in a.only.split(",") if x.strip()}

    # --changed: 닿지 않는 행은 skip 으로 남기지 않고 아예 뺀다 — skip 은 rc 3(partial)을 만들어
    #   «영향 행 green» 을 rc 로 판정할 수 없게 한다. 0행이면 rc 0 (Issue715)
    if a.changed:
        hit = changed_rows(root, pl, rows, a.changed_range, a.git_root)
        if hit is None:
            print("── --changed: git 변경 판정 불가·러너 변경 → 전건", flush=True)
        else:
            rows = [r for r in rows if r[0] in hit]
            print(f"── --changed: 변경이 닿는 행 {len(rows)}개" + (f" ({', '.join(r[0] for r in rows)})" if rows else ""),
                  flush=True)

    if a.list:
        for rid, run in rows:
            kind, what = classify(run)
            print(f"{rid}\t{kind}\t{what}")
        return 0

    if a.log_dir:
        os.makedirs(a.log_dir, exist_ok=True)
    out_rows = []
    ledger = a.red_ledger or os.path.join(root, "tdd", "results", "red-first.tsv")
    first_seen = ledger_read(ledger)
    hub = IsolatedHub(root, a.log_dir)
    # 중단(SIGTERM)에도 finally 가 돌아 hub 를 거둔다 — 고아 hub 가 포트·프로세스로 남지 않게
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    waived = set()   # best-effort 표지로 rc 를 막지 않는 fail·partial 행 (Issue779)
    try:
        for n, (rid, run) in enumerate(rows, 1):
            kind, what = classify(run)
            extra = None
            ms, log = 0, ""
            if only and rid not in only:
                res, note = "skip", "--only 제외"
            elif kind == "manual":
                res, note = manual.get(rid, ("skip", "수동 행 — --manual <id>=pass:<근거> 로 기록"))
                note = note or "수동 기록"
            elif kind == "external":
                res, note = "skip", f"외부 대기 — {what}"
            elif kind == "none":
                res, note = "skip", "실행 수단 없음" + (f" — {what}" if what else "")
            else:
                if kind == "hub":
                    base, why = hub.start()
                    extra = {"FPM_HUB_BASE": base} if base else None
                if kind == "hub" and not base:
                    res, note = "fail", why
                else:
                    log = os.path.join(a.log_dir, f"{n:02d}-{rid}.log") if a.log_dir else ""
                    rc, tail, dt, reused = run_cmd(what, root, a.timeout, log, extra)
                    res = "pass" if rc == 0 else ("partial" if rc == 3 else "fail")
                    log = log if (not reused and os.path.isfile(log or "")) else ""
                    if not reused:
                        ms = int(dt * 1000)
                        if rid not in first_seen and (res == "pass" or (res == "fail" and rc != TIMEOUT_RC)):
                            ledger_append(ledger, rid, rc, res, tail)
                            first_seen[rid] = (str(int(time.time())), str(rc), res, tail)
                    if reused:
                        note = f"재사용 — 같은 실행에서 이미 돈 명령 (rc {rc})"
                    elif res == "pass":
                        note = f"rc 0 ({dt:.0f}s)" + (" · 격리 hub" if kind == "hub" else "")
                    else:
                        note = f"rc {rc} — {tail}" if tail else f"rc {rc}"
            lim = best_effort_until(run, a.version) if res in ("fail", "partial") else None
            if lim:
                note = f"[best-effort <{lim}] " + note
                waived.add(rid)
            mark = {"pass": "✅", "fail": "❌", "skip": "⏭ ", "partial": "◐ "}[res]
            print(f"  {mark} {n:>2} {rid:<24} {res:<7} {note}", flush=True)
            out_rows.append((rid, res, note, ms, log))
    finally:
        hub.stop()

    if a.rows_out:
        with open(a.rows_out, "w", encoding="utf-8") as f:
            for rid, res, note, ms, log in out_rows:
                line = f"{rid}\t{res}\t{note.replace(chr(9), ' ')}"
                if a.rows_ext:
                    line += f"\t{ms}\t{red_state(first_seen.get(rid))}\t{log.replace(chr(9), ' ')}"
                f.write(line + "\n")
    cnt = {k: sum(1 for r in out_rows if r[1] == k and r[0] not in waived) for k in RESULTS}
    # 요약 줄이 곧 상위 러너의 비고가 된다(마지막 출력 줄) — 수만이 아니라 어느 행인지 싣는다
    def part(k):
        ids = [r[0] for r in out_rows if r[1] == k]
        return f"{k} {len(ids)}" + (f" ({', '.join(ids)})" if ids and k != "pass" else "")
    print("결과: " + " · ".join(part(k) for k in RESULTS)
          + (f" · best-effort 비차단 {len(waived)} ({', '.join(sorted(waived))})" if waived else ""))
    if cnt["fail"]:
        return 1
    if cnt["skip"] or cnt["partial"]:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
