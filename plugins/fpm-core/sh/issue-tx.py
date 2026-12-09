#!/usr/bin/env python3
"""Issue.md 동시편집 트랜잭션 도구 (Issue664).

같은 `Issue.md` 를 두 세션이 고칠 때 나는 세 가지 사고를 각각 막는다.

* ``alloc``  — 번호 발급을 원자화한다. HWM 을 **읽는 즉시 올려** 예약하므로
               블록을 나중에 써도 그 번호를 남이 가져가지 못한다 (축A).
* ``stage``  — 공유 파일에서 **내 이슈 블록만** 인덱스에 올린다.
               ``git add Issue.md`` 가 타 세션 미커밋분을 쓸어담는 것을 막는다 (축B).
* ``check``  — 커밋 직전 «스테이징된 것이 내 변경만인가» 를 판정한다 (축B 사후 게이트).
* ``commit``  — **지정 경로만** 임시 인덱스로 커밋한다. 공유 인덱스에 올라 있는 타 세션
               스테이징분을 싣지 않는다 (Issue754). 뒤이은 공유 인덱스 동기는 한 번에 쓰고
               ``index.lock`` 경합이면 재시도하며, 끝내 못 쓰면 rc 4 + 복구 명령 (Issue766).
* ``precommit`` — 커밋 **순간** «인덱스가 지금 HEAD 기준인가» 를 이슈 번호 없이 판정한다.
               스테이징 뒤 남이 커밋하면 낡은 blob 이 그것을 되돌린다 (Issue752).
* ``bounds`` / ``move`` — 블록 끝을 «다음 ``## `` **또는** 다음 ``# `` 섹션 헤더» 로
               잡는다. 섹션 헤더를 통째로 끌고 가는 부수 사고를 막는다 (명세 ③).
               ``move`` 는 이동 전후 **이슈 번호 집합 + 블록 본문**까지 대조한다 —
               양 끝만 보면 «그 사이에 끼어든 이웃» 이 딸려 사라진다 (Issue670).

* ``find`` / ``show`` — 조회를 한 번에 — 키워드가 든 이슈 목록, 또는 블록 전문(없으면 issue_OLD.md).
               grep·sed 여러 번은 호출마다 컨텍스트 전체를 다시 읽는다 (Issue779_6).
* ``archive`` — 완료 섹션(✅·🏁, ``--section`` 지정 가능)의 최근 K건만 남기고 issue_OLD.md 끝에 새 절로
               옮긴다. ``move`` 와 같은 번호 집합 대조를 거친다 — 중복 번호는 거부, ``--skip-dup`` 이면 남김
               (Issue779_6 · Issue1228).

⚠️ 락은 **발급 구간에만** 건다. 편집 전체를 잠그면 해제·생사 판정이 따라오고
   (Issue633·644 에서 배운 그대로) 해제 없는 락이 다음 사고가 된다.
   락은 ``fcntl.flock`` 이다 (Issue1183) — 구 디렉토리 락은 탈취·해제의 «판정 뒤 경로 삭제» 가
   상호 배제를 깼다(2026-10-25 재실험 20·30 프로세스 모두 라운드당 수 %). ``alloc`` 은 쓰기 뒤 HWM 을
   다시 읽어 어긋나면 rc 5 — 조용한 중복 금지.
"""
from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import os
import re
import select
import signal
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter

# 블록 접두 — `Issue.md` 는 `Issue`, 업무 접수대장 `Request.md` 는 `Req` (Issue1096_2).
#   판정은 ``set_ledger`` 한 곳 — 아래 정규식·표시가 전부 이 접두를 따른다
PREFIX = "Issue"
OLD_NAME = "issue_OLD.md"
# `## Issue<N>_<M>` 서브 블록도 한 블록이다 (Issue886) — 키는 부모 int · 서브 (N, M)
ISSUE_RE = re.compile(r"^## Issue(\d+)(?:_(\d+))?(?![\w])")
# 블록 종료 경계: 다음 `## ` 또는 다음 `# ` 섹션 헤더(+ 헤더를 품은 줄머리 주석). `### ` 서브이슈는 블록에 남는다.
BOUNDARY_RE = re.compile(r"^#{1,2} ")
# 줄머리에서 열리는 HTML 주석 — 닫히기 전에 헤더 줄을 품으면 그 주석도 블록 경계다 (Issue1398, ``comment_boundary``)
COMMENT_OPEN = "<!--"
COMMENT_CLOSE = "-->"
HWM_RE = re.compile(r"^(\s*\*\s*Issue HWM:\s*)(\d+)\s*$")
SECTION_RE = re.compile(r"^# (.+?)\s*$")
# 입력 이슈 번호 — `Issue`·`Req` 접두 선택·서브 `N_M` (Issue785). 파싱은 ``parse_issue_id`` 한 곳.
#   접두는 파일과 무관하게 받는다 — argparse 가 `--issues` 를 ``--file`` 반영 전에 검증하기 때문이다
ISSUE_ID_RE = re.compile(r"(?:Issue|Req)?([0-9]+)(?:_([0-9]+))?", re.I)


def ledger_prefix(path: str) -> str:
    """파일 이름 → 블록 접두. `Request*.md` 면 `Req`, 그 밖은 `Issue` (Issue1096_2)."""
    return "Req" if os.path.basename(path).lower().startswith("request") else "Issue"


def set_ledger(path: str) -> None:
    """``--file`` 에 맞춰 접두·정규식·옛 파일 이름을 바꾼다 — main 이 파싱 직후 1회 부른다."""
    global PREFIX, OLD_NAME, ISSUE_RE, HWM_RE
    PREFIX = ledger_prefix(path)
    OLD_NAME = "issue_OLD.md" if PREFIX == "Issue" else "request_OLD.md"
    ISSUE_RE = re.compile(r"^## " + PREFIX + r"(\d+)(?:_(\d+))?(?![\w])")
    HWM_RE = re.compile(r"^(\s*\*\s*" + PREFIX + r" HWM:\s*)(\d+)\s*$")

LOCK_ROOT = os.environ.get("ISSUE_TX_LOCK_ROOT") or os.path.join(os.path.expanduser("~"), ".claude", "cache", "issue-tx.lock.d")
# 락은 ``fcntl.flock`` 이다 (Issue1183). 구 설계(디렉토리 mkdir + pid 판정 + 경로 rmtree)는 «판정한 뒤 경로로
#   지운다» 가 탈취·해제에 공통이라, 판정과 삭제 사이에 남이 같은 경로에 잡은 새 락을 지웠다 — 2026-10-25 재실험에서
#   20·30 프로세스 모두 라운드당 수 %(3/120 · 5/151) 로 상호 배제가 깨졌다(zarxiv P09 §5.2). flock 은 주인이 죽으면
#   커널이 놓으므로 stale 판정·탈취·pid 유예가 통째로 필요 없다. LOCK_ROOT 는 로컬 파일시스템이어야 한다(NFS 금지).
LOCK_POLL_SECS = 0.05

# 공유 인덱스 동기의 index.lock 경합 재시도 상한(초) — backoff 0.05s 부터 배증, 한 번에 최대 0.5s (Issue766)
INDEX_LOCK_WAIT_DEFAULT = 5.0
# 커밋 직전 HEAD 가 움직였을 때 처음부터 다시 하는 횟수 상한 (Issue817)
COMMIT_ATTEMPTS = 3
# post-commit 훅을 공유 인덱스 동기 **뒤로** 미룬다(Issue1164) — 훅이 수 분 걸리거나 정체해도 동기는 끝나 있다.
#   ISSUE_TX_POST_COMMIT_DEFER=0 이면 git 이 커밋 안에서 훅을 돌리던 옛 순서. 미룬 훅의 실행 상한(초)은 아래 환경변수
POST_COMMIT_TIMEOUT_DEFAULT = 60.0


# ── 파싱 ────────────────────────────────────────────────────────────────────

def read_lines(path: str) -> list[str]:
    with open(path, encoding="utf-8") as fh:
        return fh.read().splitlines(keepends=True)


BKey = "int | tuple[int, int]"


def fmt_key(k) -> str:
    """블록 키 표시 — 부모 `Issue<N>` · 서브 `Issue<N>_<M>`."""
    return f"{PREFIX}{k}" if isinstance(k, int) else f"{PREFIX}{k[0]}_{k[1]}"


def fmt_set(keys) -> str:
    """블록 키 집합 표시 — 부모뿐이면 `Issue[100, 101]`, 서브가 끼면 `Issue[100, 100_1]`."""
    return PREFIX + "[" + ", ".join(fmt_key(k)[len(PREFIX):] for k in sorted(keys, key=sort_key)) + "]"


def sort_key(k) -> tuple:
    """블록 키 정렬 — 부모가 서브보다 앞. None(meta)은 맨 뒤."""
    if k is None:
        return (1, 0, 0)
    return (0, k, 0) if isinstance(k, int) else (0, k[0], k[1] + 1)


def comment_boundary(lines: list[str], j: int) -> bool:
    """``lines[j]`` 줄머리에서 열린 HTML 주석이 **닫히기 전에 `#`·`##` 헤더 줄을 품는가** (Issue1398).

    양식은 견본(`## Req{#}: …`)을 주석 안에 넣어 마지막 섹션 꼬리에 둔다. 헤더만 경계로 보면 주석 직전 블록이
    주석 머리(안쪽 첫 헤더 줄 직전까지)를 본문으로 삼켜, 그 섹션으로 들어가는 첫 이동이 본문 대조 가드에 걸리고
    (rc 4), 그 블록을 내보내는 이동은 주석을 찢어 끌고 간다. 헤더를 품지 않은 주석(본문 속 한 줄 메모 등)은
    블록이 통째로 품을 수 있으므로 경계가 아니다 — 그것까지 경계로 삼으면 메모 뒤 본문이 블록에서 떨어져 나간다.
    """
    if not lines[j].startswith(COMMENT_OPEN):
        return False
    if COMMENT_CLOSE in lines[j][len(COMMENT_OPEN):]:
        return False                              # 한 줄 주석
    for k in range(j + 1, len(lines)):
        if BOUNDARY_RE.match(lines[k]):
            return True
        if COMMENT_CLOSE in lines[k]:
            return False
    return False                                  # 닫히지 않은 주석 — 헤더가 없으면 종전대로 본문


def block_spans(lines: list[str]) -> list[tuple]:
    """블록 출현 목록 (번호, start, end) — 같은 번호가 두 번 나오면 **두 번** 담는다."""
    out: list[tuple[int, int, int]] = []
    for i, ln in enumerate(lines):
        m = ISSUE_RE.match(ln)
        if not m:
            continue
        end = len(lines)
        for j in range(i + 1, len(lines)):
            if BOUNDARY_RE.match(lines[j]) or comment_boundary(lines, j):
                end = j
                break
        key = int(m.group(1)) if m.group(2) is None else (int(m.group(1)), int(m.group(2)))
        out.append((key, i, end))
    return out


def blocks(lines: list[str]) -> dict:
    """이슈 번호 → (start, end) 0-indexed 반행구간. end 는 배타적.
    ⚠️ 번호 키 dict 라 같은 번호 두 벌은 **뒤의 것만** 남는다 — 중복 판정에는 ``block_spans`` 를 쓴다."""
    return {n: (s, e) for n, s, e in block_spans(lines)}


def owner_map(lines: list[str]) -> list:
    """각 줄의 소유 이슈 번호. 이슈 블록 밖은 None."""
    own: list = [None] * len(lines)
    for num, (s, e) in blocks(lines).items():
        for i in range(s, e):
            own[i] = num
    return own


def sections(lines: list[str]) -> list[tuple[str, int, int]]:
    """(제목, start, end) — start 는 `# ` 헤더 줄, end 는 배타적."""
    heads = [(m.group(1), i) for i, ln in enumerate(lines) if (m := SECTION_RE.match(ln))]
    out = []
    for k, (title, i) in enumerate(heads):
        end = heads[k + 1][1] if k + 1 < len(heads) else len(lines)
        out.append((title, i, end))
    return out


# ── 락 ──────────────────────────────────────────────────────────────────────

def acquire(path: str, wait: float = 10.0) -> int:
    """원장 경로 하나에 flock 하나 — 잡으면 fd 를 돌려준다(release 에 그대로 넘긴다).

    LOCK_NB 폴링이라 대기 상한이 선다. 락 파일은 지우지 않는다 — 지우면 다음 주자가 다른 inode 에 잠가
    둘이 동시에 쥔다(«삭제» 가 경쟁을 만든다는 것이 구 설계의 교훈).
    """
    import fcntl
    key = hashlib.sha1(os.path.abspath(path).encode()).hexdigest()[:16]
    os.makedirs(LOCK_ROOT, exist_ok=True)
    fd = os.open(os.path.join(LOCK_ROOT, key + ".flock"), os.O_RDWR | os.O_CREAT, 0o644)
    deadline = time.time() + wait
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.time() > deadline:
                os.close(fd)
                raise SystemExit(f"issue-tx: 락 대기 초과 ({key}) — 선행 세션이 발급 중")
            time.sleep(LOCK_POLL_SECS)
            continue
        try:   # 진단용 — 누가 쥐었는지. 실패해도 락은 유효하다
            os.ftruncate(fd, 0); os.pwrite(fd, f"{os.getpid()} {time.strftime('%Y-%m-%dT%H:%M:%S')}\n".encode(), 0)
        except OSError:
            pass
        return fd


def release(lock: int) -> None:
    import fcntl
    try:
        fcntl.flock(lock, fcntl.LOCK_UN)
    finally:
        os.close(lock)


def verify_written(path: str, nums: list[int], title: bool = False) -> str | None:
    """쓰기 뒤 파일을 다시 읽어 발급이 실제로 남았는지 — 어긋나면 사유, 맞으면 None (Issue1183).

    락이 뚫리면 «마지막 쓰기 승리» 로 내 발급이 조용히 사라진다. 조용한 중복은 쓸어담기보다 나쁘다 —
    호출자가 받은 번호를 믿고 블록을 쓰기 때문이다. 임시 파일명을 고정(`.issue-tx.tmp`)으로 둔 것도 같은
    이유다: 둘이 동시에 쓰면 `os.replace` 가 터져 **들린다**.
    """
    lines = read_lines(path)
    hwm = next((int(m.group(2)) for ln in lines if (m := HWM_RE.match(ln))), None)
    if hwm != nums[-1]:
        return f"쓰기 뒤 재검증 실패 — HWM {hwm} ≠ 발급 최대 {nums[-1]} (다른 쓰기가 끼어듦)"
    if title:
        have = set(blocks(lines))
        miss = [n for n in nums if n not in have]
        if miss:
            return f"쓰기 뒤 재검증 실패 — 블록 {', '.join(fmt_key(n) for n in miss)} 이 파일에 없다"
    return None


# ── git ─────────────────────────────────────────────────────────────────────

def git(*args: str, cwd: str, check: bool = True, stdin: bytes | None = None):
    # core.quotepath=false 고정 — 기본(true)이면 경로 출력이 한글을 `"\353\254…"` 로 이스케이프해
    #   인자 경로와 집합 대조가 어긋난다(사후 검증 «지정 밖 경로» rc 3, Issue1050)
    p = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=cwd, input=stdin,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and p.returncode != 0:
        raise SystemExit(f"issue-tx: git {' '.join(args)} 실패 — {p.stderr.decode(errors='replace').strip()}")
    return p


def repo_root(path: str) -> str:
    d = os.path.dirname(os.path.abspath(path)) or "."
    p = git("rev-parse", "--show-toplevel", cwd=d)
    return p.stdout.decode().strip()


def rel(path: str, root: str) -> str:
    return os.path.relpath(os.path.abspath(path), root)


def blob_lines(rev: str, relpath: str, root: str) -> list[str] | None:
    p = git("show", f"{rev}:{relpath}", cwd=root, check=False)
    if p.returncode != 0:
        return None
    return p.stdout.decode("utf-8").splitlines(keepends=True)


# ── 선택 병합 ───────────────────────────────────────────────────────────────

class Tok:
    """병합 단위. ⚠️ 단위를 **줄**로 두면 서로 다른 이슈의 `* 목적:` 줄끼리 짝지어져
    opcode 가 블록을 가로지르고, 그러면 소유자가 섞여 내 변경까지 거부된다
    (2026-09-20 실측: 한 블록의 섹션 간 이동이 인접 블록과 한 덩어리로 묶여
    통째로 떨어졌다).
    블록을 **토큰 하나**로 올리면 그 짝짓기가 원천적으로 불가능해진다."""

    __slots__ = ("key", "owner", "lines", "blank")

    def __init__(self, key, owner, lines):
        self.key, self.owner, self.lines = key, owner, lines
        self.blank = all(not ln.strip() for ln in lines)

    def __eq__(self, other): return self.key == other.key
    def __hash__(self): return hash(self.key)


def tokenize(lines: list[str]) -> list[Tok]:
    ranges = sorted(blocks(lines).items(), key=lambda kv: kv[1][0])
    toks: list[Tok] = []
    i = 0
    for n, (s, e) in ranges:
        while i < s:
            toks.append(Tok(("L", lines[i]), None, [lines[i]])); i += 1
        body = lines[s:e]
        toks.append(Tok(("B", n, "".join(body)), n, body)); i = e
    while i < len(lines):
        toks.append(Tok(("L", lines[i]), None, [lines[i]])); i += 1
    return toks


def _owners(toks: list[Tok], lo: int, hi: int) -> set[int | None]:
    """구간의 소유자 집합. ⚠️ **빈 줄은 세지 않는다** — 구분자일 뿐이라 소유를 주장하면
    안 된다. 블록을 옮기면 앞뒤 빈 줄이 딸려 오는데 그것을 «메타» 로 보면 이동 전체가
    거부돼 **내 변경이 조용히 떨어진다**(2026-09-20 실측)."""
    return {t.owner for t in toks[lo:hi] if not t.blank}


def _all_hwm(toks: list[Tok], lo: int, hi: int) -> bool:
    live = [t for t in toks[lo:hi] if not t.blank]
    return bool(live) and all(t.owner is None and HWM_RE.match(t.lines[0]) for t in live)


def _sections_of(toks: list[Tok]) -> list[str | None]:
    """각 토큰이 속한 섹션 제목(``# `` 헤더). 헤더 이전은 None."""
    out: list[str | None] = []
    cur = None
    for t in toks:
        if t.key[0] == "L" and (m := SECTION_RE.match(t.lines[0])):
            cur = m.group(1)
        out.append(cur)
    return out


def _scope(toks: list[Tok]) -> list[str | None]:
    """각 토큰의 ``--section`` 판정용 섹션 — ``_sections_of`` 와 같되 **헤더 줄 자체는 None**(섹션 몫이 아니다, Issue981)."""
    return [None if (t.key[0] == "L" and SECTION_RE.match(t.lines[0])) else s
            for t, s in zip(toks, _sections_of(toks))]


def _governors(toks: list[Tok]) -> list[int | None]:
    """빈 줄 토큰이 따르는 토큰 번호 — 바로 앞 비어 있지 않은 토큰, 없으면 바로 뒤. 빈 줄 아니면 None."""
    gov: list[int | None] = [None] * len(toks)
    last = None
    for i, t in enumerate(toks):
        if t.blank:
            gov[i] = last
        else:
            last = i
    nxt = None
    for i in range(len(toks) - 1, -1, -1):
        if not toks[i].blank:
            nxt = i
        elif gov[i] is None:
            gov[i] = nxt
    return gov


def _is_section_header(t: Tok, sections: frozenset) -> bool:
    """``sections`` 에 든 ``# `` 섹션 헤더 줄 토큰인가."""
    if t.key[0] != "L" or not t.lines:
        return False
    m = SECTION_RE.match(t.lines[0])
    return bool(m) and m.group(1) in sections


def selective_merge(base: list[str], work: list[str], allow: set[int],
                    meta: bool, sections: frozenset = frozenset()) -> tuple[list[str], set[int | None]]:
    """base 를 바닥에 깔고, 허용된 이슈에 속하는 변경만 work 에서 가져온다.

    반환: (결과 줄, 제외된 소유자 집합)

    구성 (Issue760 에서 다시 짰다 — 파일 전체 한 번):
      ① **골격 = HEAD 토큰에서 «내 몫» 을 뺀 것, HEAD 순서 그대로.** 남의 블록·메타는 HEAD 판이
         HEAD 자리에 남는다 — 남이 지우거나 옮기거나 고치거나 새로 쓴 것은 저절로 빠진다.
      ② **내 몫은 워킹트리 판을 워킹트리 기준점 뒤에 끼운다.** 기준점 = 워킹트리에서 그 토큰 앞쪽의
         가장 가까운 «안정 토큰» — 이미 끼운 내 토큰 · 남이 **섹션을 옮기지 않은** 남의 블록(번호) ·
         메타 줄(섹션 헤더 등, 남이 고친 줄은 순서로 짝지음) 중 골격과 순서가 맞는 것. 앞에 없으면 뒤쪽
         기준점 앞에 끼운다. 기준점 사이의 «고아»(남이 지우거나 옮긴 HEAD 토큰)와는 HEAD 순서를 따른다.
      «내 몫» = 허용 블록 · ``meta`` 면 메타 줄 · ``sections`` 에 든 섹션의 메타 줄(헤더 줄 제외, Issue981) · HWM 줄(단조 카운터라 항상 최신값) · 그것들을 따르는 빈 줄.

    🔴 초판은 difflib opcode 구간마다 따로 판정하고(`_refine`) «워킹트리에서 빠진 HEAD 블록» 을 구간
       **끝**에 되살렸다. ⓐ 허용 블록까지 되살려 옛 자리 + 새 자리 **두 벌**을 만들었고(Issue37 —
       옮긴 블록의 이웃을 타 세션이 고치는 중이면 «내 블록 삭제 + 이웃 수정» 이 한 구간으로 묶인다)
       ⓑ 남의 블록은 끝에 붙어 순서가 뒤바뀌어 사후 검증이 내 무관한 수정까지 rc 3 으로 막았고
       ⓒ 남이 블록을 섹션 간 옮기면 구간 정렬 자체가 흔들려 내 블록이 엉뚱한 섹션에 끼었다.
       구간은 difflib 가 **남의 변경까지 섞어** 자른 것이라 구간 안에서는 기준점을 가릴 수 없다.
    """
    bt, wt = tokenize(base), tokenize(work)
    scope = {id(t): s for toks in (bt, wt) for t, s in zip(toks, _scope(toks))}

    def mine(t: Tok) -> bool:
        if t.blank:
            return False
        if t.key[0] == "B":
            return t.key[1] in allow
        return meta or bool(HWM_RE.match(t.lines[0])) or scope.get(id(t)) in sections

    def is_mine(toks: list[Tok], gov: list[int | None], i: int) -> bool:
        if toks[i].blank:
            g = gov[i]
            # 선택 섹션 헤더 바로 뒤 빈 줄도 섹션 몫 — 아니면 워킹트리가 헤더 아래에 항목을 끼워 그 빈 줄이
            #   «항목 뒤 빈 줄» 로 밀렸을 때 HEAD 의 헤더 뒤 빈 줄과 겹쳐 두 벌이 된다 (Issue1045)
            return g is not None and (mine(toks[g]) or _is_section_header(toks[g], sections))
        return mine(toks[i])

    bgov, wgov = _governors(bt), _governors(wt)
    out = [t for i, t in enumerate(bt) if not is_mine(bt, bgov, i)]          # ① 골격
    wsec, bsec = _sections_of(wt), _sections_of(bt)
    base_sec = {t.key[1]: bsec[i] for i, t in enumerate(bt) if t.key[0] == "B"}
    skel_b = {t.key[1]: t for t in out if t.key[0] == "B"}
    # 기준점 후보 — 워킹트리의 «내 몫 아닌» 토큰을 골격 토큰에 잇는다. 블록은 번호로(남이 섹션을 옮겼으면
    #   잇지 않는다), 메타 줄은 같은 줄끼리 정렬하고 남는 것은 순서대로 짝짓는다 — 남이 고친 `> 메모` 도
    #   «그 자리» 로는 쓸 수 있다(못 쓰면 바로 아래 내 블록이 메모 위로 올라가 메모를 제 본문으로 먹는다)
    sl = [t for t in out if t.key[0] == "L" and not t.blank]
    wl = [(i, t) for i, t in enumerate(wt) if t.key[0] == "L" and not t.blank and not mine(t)]
    cand: dict[int, Tok] = {}
    sm = difflib.SequenceMatcher(None, [t.key for t in sl], [t.key for _, t in wl], autojunk=False)
    for tag, a1, a2, b1, b2 in sm.get_opcodes():
        if tag in ("equal", "replace"):
            for x, y in zip(range(a1, a2), range(b1, b2)):
                cand[wl[y][0]] = sl[x]
    for i, t in enumerate(wt):
        n = t.key[1] if t.key[0] == "B" else None
        if n is not None and n not in allow and n in skel_b and base_sec.get(n) == wsec[i]:
            cand[i] = skel_b[n]
    # 기준점 = 후보 중 **골격 순서와 워킹트리 순서가 맞는 것만** — 남이 같은 섹션 안에서 순서를 바꾼 블록은
    #   HEAD 자리와 워킹트리 자리가 달라 기준으로 쓰면 내 블록이 엉뚱한 곳에 낀다
    ci = sorted(cand)
    sk = [x for x in out if not x.blank]
    sm = difflib.SequenceMatcher(None, [id(x) for x in sk], [id(cand[i]) for i in ci], autojunk=False)
    link: dict[int, Tok] = {ci[y]: cand[ci[y]] for tag, _, _, b1, b2 in sm.get_opcodes()
                            if tag == "equal" for y in range(b1, b2)}
    placed: set[int] = set()
    # 고아 = 기준점으로 이어지지 않은 골격 토큰(남이 지웠거나 옮긴 블록 · 남이 지운 메타 줄)과 그것을 따르는 빈 줄.
    #   워킹트리는 고아와 내 토큰 사이의 순서를 알려 주지 못하므로 HEAD 순서를 따른다.
    linked = {id(v) for v in link.values()}
    ogov = _governors(out)
    orphan = {id(t) for k, t in enumerate(out)
              if (not t.blank and id(t) not in linked)
              or (t.blank and ogov[k] is not None and id(out[ogov[k]]) not in linked)}
    # 내 토큰의 HEAD 위치 — 고아와의 앞뒤를 HEAD 순서로 가리는 데 쓴다. 블록은 같은 섹션에 원래 있던 것만,
    #   메타 줄(``meta``·HWM)은 양쪽 메타 줄 정렬로 짝지은 것만 갖는다. 새로 쓰거나 옮겨 온 것은 None
    bidx = {id(t): k for k, t in enumerate(bt)}
    bpos = {t.key[1]: k for k, t in enumerate(bt) if t.key[0] == "B"}
    lpos: dict[int, int] = {}
    bl = [(k, t) for k, t in enumerate(bt) if t.key[0] == "L" and not t.blank]
    wl2 = [(i, t) for i, t in enumerate(wt) if t.key[0] == "L" and not t.blank]
    sm = difflib.SequenceMatcher(None, [t.key for _, t in bl], [t.key for _, t in wl2], autojunk=False)
    for tag, a1, a2, b1, b2 in sm.get_opcodes():
        if tag in ("equal", "replace"):
            for x, y in zip(range(a1, a2), range(b1, b2)):
                lpos[wl2[y][0]] = bl[x][0]

    def head_pos(i: int) -> int | None:
        t = wt[i]
        if t.blank:
            return None
        if t.key[0] == "B":
            return bpos.get(t.key[1]) if base_sec.get(t.key[1]) == wsec[i] else None
        return lpos.get(i)

    def anchor(i: int) -> Tok | None:
        t = wt[i]
        return t if id(t) in placed else link.get(i)

    def index(x: Tok) -> int:
        return next(k for k, o in enumerate(out) if o is x)

    for i, t in enumerate(wt):                                              # ② 끼우기 — 워킹트리 순서
        if not is_mine(wt, wgov, i):
            continue
        mypos = head_pos(i)
        at, gap = None, False
        for k in range(i - 1, -1, -1):                                      # 앞쪽 기준점 바로 뒤
            a = anchor(k)
            if a is not None:
                at = index(a) + 1
                gap = id(a) not in placed and any(wt[q].blank for q in range(k + 1, i))
                break
        if at is None:                                                      # 없으면 뒤쪽 기준점 바로 앞
            for k in range(i + 1, len(wt)):
                a = anchor(k)
                if a is not None:
                    at = index(a)
                    # 그 앞의 고아 중 HEAD 에서 내 뒤에 있던 것은 내 뒤로 보낸다
                    while (at > 0 and mypos is not None and id(out[at - 1]) in orphan
                           and bidx[id(out[at - 1])] > mypos):
                        at -= 1
                    break
        if at is None:
            at = 0
        # 기준점 뒤 빈 줄(워킹트리에도 사이에 빈 줄이 있었을 때)과, HEAD 에서 내 앞에 있던 고아는 지나서 끼운다
        while at < len(out) and id(out[at]) not in placed:
            o = out[at]
            if gap and o.blank:
                at += 1
            elif mypos is not None and id(o) in orphan and bidx[id(o)] < mypos:
                at += 1
            else:
                break
        out.insert(at, t)
        placed.add(id(t))

    skipped: set[int | None] = set()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, bt, wt, autojunk=False).get_opcodes():
        if tag == "equal" or _all_hwm(bt, i1, i2) or _all_hwm(wt, j1, j2):
            continue
        skipped |= {o for o in _owners(bt, i1, i2) | _owners(wt, j1, j2)
                    if not ((o in allow) if o is not None else meta)
                    and not (o is None and _in_sections(bt, i1, i2, wt, j1, j2, sections))}
    return [ln for t in out for ln in t.lines], skipped


def verify_merge(base: list[str], work: list[str], merged: list[str],
                 allow: set[int]) -> list[str]:
    """병합 결과가 의도대로인지 **사후 검증**한다 — 조용한 누락이 가장 나쁜 실패다.

    허용 이슈는 work 판과 «본문 + 소속 섹션» 이 같아야 하고,
    그 밖의 이슈는 base 판과 같아야 한다.

    🔴 **블록 다중집합**으로 비교한다 (Issue760). 번호 키 dict 는 같은 번호 두 벌을 하나로
    덮어 «옛 자리 + 새 자리» 중복 스테이징을 성공으로 보고했다 — ``--meta`` 우회 시 침묵 성공.
    """
    b, w, m = _occ(base), _occ(work), _occ(merged)
    bad = []

    def where(c: Counter) -> str:
        return "/".join(sec for (sec, _), k in sorted(c.items()) for _ in range(k)) or "없음"

    for n in sorted({x[0] for x in b + w + m}, key=sort_key):
        want = Counter(x[1:] for x in (w if n in allow else b) if x[0] == n)
        got = Counter(x[1:] for x in m if x[0] == n)
        if want == got:
            continue
        k = sum(got.values())
        if k > max(1, sum(want.values())):
            bad.append(f"{fmt_key(n)}: 병합 결과에 {k}벌 — 두 벌 스테이징 (merged={where(got)})")
        elif n in allow:
            bad.append(f"{fmt_key(n)}: 워킹트리 판이 인덱스에 반영되지 않았다 "
                       f"(work={where(want)} · merged={where(got)})")
        else:
            bad.append(f"{fmt_key(n)}: 내 범위 밖인데 인덱스가 바뀌었다")
    return bad


def _occ(lines: list[str]) -> list[tuple[int, str, str]]:
    """블록 출현 목록 (번호, 소속 섹션, 본문) — 중복까지 센다. 꼬리 빈 줄은 strip (``_snap`` 과 같은 잣대)."""
    secs = sections(lines)
    return [(n, next((t[0] for t in secs if t[1] <= s < t[2]), "?"), "".join(lines[s:e]).strip())
            for n, s, e in block_spans(lines)]


def _snap(lines: list[str]) -> dict[int, tuple[str, str]]:
    """이슈 번호 → (소속 섹션, 본문). 블록 꼬리 빈 줄은 배치에 따라 달라지므로 strip 한다."""
    secs = sections(lines)
    out = {}
    for n, (s, e) in blocks(lines).items():
        sec = next((t[0] for t in secs if t[1] <= s < t[2]), "?")
        out[n] = (sec, "".join(lines[s:e]).strip())
    return out


def _meta(lines: list[str]) -> list[str]:
    """이슈 블록 밖 줄(빈 줄·HWM 제외) — HWM 은 단조 카운터라 따로 본다."""
    return [ln.rstrip("\n") for ln, o in zip(lines, owner_map(lines))
            if o is None and ln.strip() and not HWM_RE.match(ln)]


def _hwm(lines: list[str]) -> int | None:
    for ln in lines:
        if m := HWM_RE.match(ln):
            return int(m.group(2))
    return None


def stale_reverts(head: list[str], idx: list[str], work: list[str]) -> list[str]:
    """인덱스가 **아무도 고치지 않은 것**을 바꾸고 있는가 (Issue752).

    판정 한 줄: HEAD 와 워킹트리가 같은 블록(또는 메타 줄)을 인덱스만 다르게 갖고 있으면
    그 인덱스는 «HEAD 가 움직이기 전» 에 만든 낡은 blob 이다 — 커밋하면 그 사이 남이 커밋한
    것을 조용히 되돌린다(2026-09-27 23:43 Issue746 소실 실측).

    이슈 번호를 몰라도 성립한다 — 그래서 pre-commit 에서 돈다. 정상 경로는 구조적으로 통과한다:
    `stage` 는 남의 블록을 HEAD 그대로 두고, `git add` 는 인덱스가 워킹트리와 같다.
    내가 스테이징 뒤 내 블록을 더 고친 경우는 HEAD≠워킹트리라 판정 대상이 아니다.
    """
    h, i, w = _snap(head), _snap(idx), _snap(work)
    out = []
    for n in sorted(set(h) | set(i) | set(w), key=sort_key):
        if h.get(n) == w.get(n) and i.get(n) != h.get(n):
            what = "삭제" if n not in i else ("부활" if n not in h else "되돌림")
            out.append(f"{fmt_key(n)}: HEAD·워킹트리는 같은데 인덱스만 다르다({what})")
    if _meta(head) == _meta(work) and _meta(idx) != _meta(head):
        out.append("meta(이슈 블록 밖): HEAD·워킹트리는 같은데 인덱스만 다르다")
    hh, ih = _hwm(head), _hwm(idx)
    if hh is not None and ih is not None and ih < hh:
        out.append(f"HWM 역행: 인덱스 {ih} < HEAD {hh}")
    return out


def _in_sections(bt: list[Tok], i1: int, i2: int, ot: list[Tok], j1: int, j2: int, sections) -> bool:
    """구간의 블록 밖 줄이 전부 ``sections`` 안(헤더 줄 제외)·HWM 인가 — ``--section`` 이 허용하는 변경 (Issue981)."""
    if not sections:
        return False
    bs, os_ = _scope(bt), _scope(ot)
    live = [(t, bs[k]) for k, t in enumerate(bt[i1:i2], i1)] + [(t, os_[k]) for k, t in enumerate(ot[j1:j2], j1)]
    return all(s in sections or HWM_RE.match(t.lines[0]) for t, s in live if t.owner is None and not t.blank)


def touched(base: list[str], other: list[str], sections: frozenset = frozenset()) -> set[int | None]:
    bt, ot = tokenize(base), tokenize(other)
    hit: set[int | None] = set()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, bt, ot, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if _all_hwm(bt, i1, i2) or _all_hwm(ot, j1, j2):
            continue
        owners = _owners(bt, i1, i2) | _owners(ot, j1, j2)
        if None in owners and _in_sections(bt, i1, i2, ot, j1, j2, sections):
            owners.discard(None)
        hit |= owners
    return hit


# ── 서브커맨드 ──────────────────────────────────────────────────────────────

GRADE_STATIC = {"📕": "important", "📙": "general", "📗": "optional"}


PRJ_ID_RE = re.compile(r"^\d+(?:[a-z][a-z0-9]*)?$")   # prj id 형식 — hooks/lib/fbot-prj.py 와 같은 꼴(번들 배치라 자체 포함)


def _prj_of(path: str):
    """Issue.md 위치 → prj id(문자열) 또는 None (Issue1307).

    프로젝트 대장 `$ISSUE_TX_PROJECTS_DIR`(테스트 대역) → `$FPM_BASE/projects` → `~/_git/fpm/projects` 의 파일
    (이름 = prj id · 내용 = 경로 1줄, `~` 허용) 중 Issue.md 가 든 가장 긴 경로. 대장이 없거나(소비자 머신) 못 풀면 None."""
    pdir = os.environ.get("ISSUE_TX_PROJECTS_DIR") or os.path.join(
        os.environ.get("FPM_BASE") or os.path.expanduser("~/_git/fpm"), "projects")
    try:
        here = os.path.realpath(os.path.dirname(os.path.abspath(path)))
        names = os.listdir(pdir)
    except OSError:
        return None
    best, best_len = None, -1
    for name in names:
        if not PRJ_ID_RE.match(name):
            continue
        try:
            with open(os.path.join(pdir, name), encoding="utf-8") as fh:
                line = fh.readline().strip()
        except (OSError, UnicodeDecodeError):
            continue
        if not line:
            continue
        root = os.path.realpath(os.path.expanduser(line))
        if (here == root or here.startswith(root.rstrip(os.sep) + os.sep)) and len(root) > best_len:
            best, best_len = name, len(root)
    return best


def _jev_grade_shadow(section: str, title: str, num: int, path: str) -> None:
    """번호 발급 직후 Jev shadow(kind issue.grade)를 분리 기동한다 — 기다리지 않고, 실패는 발급을 막지 않는다 (Issue1253).

    issue.grade 는 «세션이 판정마다 부른다» 는 문서 지시뿐이라 90일 0건이었다. 모든 이슈 등록이 지나는 실행체가 이 자리라
    여기서 결정적으로 부른다. static = 사람이 고른 섹션(📕·📙·📗) — 등급 섹션이 아니면 기준선을 흐리므로 부르지 않는다.
    끄개 ISSUE_TX_JEV=0 · 대역 ISSUE_TX_SHADOW_CMD(테스트) · 임시 폴더의 원장은 대역 없이는 부르지 않는다(테스트가 실 Jev 를 부르지 않게).
    """
    if PREFIX != "Issue" or os.environ.get("ISSUE_TX_JEV") == "0":
        return
    static = next((v for k, v in GRADE_STATIC.items() if k in section), None)
    if static is None:
        return
    fake = os.environ.get("ISSUE_TX_SHADOW_CMD")
    if fake:
        cmd = [fake]
    else:
        tmp = os.path.realpath(tempfile.gettempdir())
        if os.path.realpath(path).startswith(tmp + os.sep) or os.path.realpath(path).startswith("/private/tmp/"):
            return
        sel = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks", "lib", "selection.py")
        if not os.path.exists(sel):
            return
        cmd = [sys.executable, sel]
    # corr 는 prj 접두(규칙11 표기) — 번호만 넘기면 다른 repo 의 같은 번호가 한 묶음이 돼 stats «재호출» 을 부풀린다(Issue1307)
    prj = _prj_of(path)
    cmd += ["shadow", "--kind", "issue.grade", "--text", title, "--static", static,
            "--corr", f"prj{prj}#Issue{num}" if prj else f"Issue{num}"]
    if prj and prj.isdigit():       # 원장 prj 필드는 정수 — 접미 prj(9a 등)는 corr 로만 남긴다
        cmd += ["--prj", prj]
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except Exception:
        pass


def cmd_alloc(a) -> int:
    """번호 발급. ``--title`` 이면 같은 잠금 안에서 블록까지 삽입한다 — «번호만 있는 이슈» 구간을 없앤다 (Issue1110_1)."""
    title = (a.title or "").strip() if a.title is not None else None
    if a.title is not None:
        if a.count is not None:
            print("issue-tx alloc: --title 과 --count 는 함께 쓸 수 없다 — 제목이 하나라 번호가 여럿이면 모호하다", file=sys.stderr)
            return 2
        if not title or "\n" in title:
            print("issue-tx alloc: --title 이 비었거나 여러 줄이다", file=sys.stderr)
            return 2
    elif a.section or a.source or a.as_system is not None:
        print("issue-tx alloc: --section·--source·--as-system 은 --title 과 함께만 쓴다", file=sys.stderr)
        return 2
    boundary_meta = ""
    if a.as_system is not None and not a.as_system.strip():
        print("issue-tx alloc: --as-system 은 사유가 필수다(비어 있다) — 왜 시스템 변경인지 한 줄", file=sys.stderr)
        return 2
    if title is not None:
        rc, boundary_meta = boundary_gate(title, a.file, a.as_system)
        if rc:
            return rc          # 번호·HWM·블록 어느 것도 쓰기 전에 나간다 — 번호만 새는 사고를 만들지 않는다
    count = 1 if a.count is None else a.count
    lock = acquire(a.file)
    try:
        lines = read_lines(a.file)
        known = blocks(lines)
        hwm = 0
        hwm_idx = -1
        for i, ln in enumerate(lines):
            m = HWM_RE.match(ln)
            if m:
                hwm, hwm_idx = int(m.group(2)), i
                break
        if hwm_idx < 0:
            raise SystemExit(f"issue-tx: `* {PREFIX} HWM: N` 줄을 찾지 못했다")
        # 🔑 파일 실측 최대와 HWM 중 큰 값에서 출발한다 — 한쪽만 믿으면 이미 쓰인 번호를 다시 낸다
        base = max([hwm, *(k for k in known if isinstance(k, int))])
        nums = list(range(base + 1, base + 1 + count))
        m = HWM_RE.match(lines[hwm_idx])
        lines[hwm_idx] = f"{m.group(1)}{nums[-1]}\n"
        if title is not None:
            # 섹션을 못 찾으면 HWM 도 올리지 않는다 — 번호만 새는 것이 이 옵션이 막으려는 사고다
            want = a.section or ("📙" if PREFIX == "Issue" else "📥")      # 접수대장 기본은 📥 접수
            hit = next((i for t, i, _ in sections(lines) if want in t), None)
            if hit is None:
                have = ", ".join(t for t, _, _ in sections(lines)) or "없음"
                print(f"issue-tx alloc: --section «{want}» 에 맞는 섹션이 없다 — 있는 섹션: {have}", file=sys.stderr)
                return 2
            meta = f"등록: {time.strftime('%Y-%m-%d')}" if PREFIX == "Issue" else f"접수: {time.strftime('%Y-%m-%d')}"
            if a.source:
                meta += f", {'출처' if PREFIX == 'Issue' else '요청'}: {a.source.strip()}"
            meta += boundary_meta
            field = "목적" if PREFIX == "Issue" else "요청"
            block = [f"## {PREFIX}{nums[0]}: {title} ({meta})\n", f"* {field}: (작성 중)\n", "\n"]
            pos = hit + 1
            if pos < len(lines) and not lines[pos].strip():
                pos += 1                              # 헤더 뒤 빈 줄은 그대로 두고 그 아래에 넣는다
            else:
                block.insert(0, "\n")                  # 헤더에 붙어 있으면 빈 줄을 하나 둔다
            if pos > 0 and not lines[pos - 1].endswith("\n"):
                lines[pos - 1] += "\n"
            lines[pos:pos] = block
        tmp = a.file + ".issue-tx.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(lines))
        os.replace(tmp, a.file)
        bad = verify_written(a.file, nums, title=title is not None)
        if bad:
            print(f"issue-tx alloc: {bad} — 받은 번호를 쓰지 말 것", file=sys.stderr)
            return 5
        if title is None:  # 경고를 번호보다 먼저 — `alloc 2>&1 | tail -1` 호출이 경고를 번호로 집지 않게
            print(f"issue-tx alloc: 경고 — 블록이 아직 없다. 쓰기 전까지 show/find 는 없음으로 판정한다 "
                  f"(--title 로 블록까지 한 번에 발급할 수 있다)", file=sys.stderr, flush=True)
        print(" ".join(str(n) for n in nums), flush=True)
        if title is not None:
            _jev_grade_shadow(want, title, nums[0], a.file)
        return 0
    finally:
        release(lock)


def cmd_bounds(a) -> int:
    lines = read_lines(a.file)
    bs = blocks(lines)
    key = pick_block(bs, a.issue)
    if key not in bs:
        print(f"issue-tx: {fmt_key(a.issue)} 없음", file=sys.stderr)
        return 1
    s, e = bs[key]
    print(f"{s + 1} {e}")          # 1-indexed 포함 구간
    if a.show:
        sys.stdout.write("".join(lines[s:e]))
    return 0


# ── 완료 표기 경고 (Issue944) ──────────────────────────────────────────
# 완료 섹션에 옮겼지만 헤더 완료 신호도 본문 해시도 없는 블록은 fbot sweep 이 영원히 미완료로 읽는다(실측 231건 중 31건).
# 옮기거나 올리는 순간 알린다 — **경고만**(stderr 한 블록 한 줄, rc 불변). 판정은 sweep 과 같은 공유 모듈 한 곳이다.
COMPLETION_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                             "hooks", "lib", "issue-completion.py")
_COMPLETION = None


def _completion():
    global _COMPLETION
    if _COMPLETION is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("issue_tx_completion", COMPLETION_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _COMPLETION = mod
    return _COMPLETION


# ── 경계 판정 (Issue1390 S3) ───────────────────────────────────────────
# «Request.md 로 가야 할 업무가 Issue.md 로 등록되는» 오분류를 등록 순간에 막는다 — 판정은 공유 모듈 한 곳이다.
# 모듈을 못 읽으면 등록을 막지 않는다(게이트 부재가 번호 발급을 죽이면 안 된다) — 사실만 stderr 한 줄.
BOUNDARY_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                           "hooks", "lib", "issue-boundary.py")
_BOUNDARY = None


def _boundary():
    global _BOUNDARY
    if _BOUNDARY is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("issue_tx_boundary", BOUNDARY_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _BOUNDARY = mod
    return _BOUNDARY


def boundary_gate(title: str, path: str, as_system: str | None) -> tuple[int, str]:
    """경계 판정 — (rc, 헤더에 덧붙일 메타). Issue.md: rc 6 = 확신 높은 업무형 차단 · maybe 는 경고만.
    Request.md(역방향): 시스템 변경형이면 advisory 경고만(rc 0). 판정은 전부 lib/issue-boundary.py 한 곳."""
    try:
        if PREFIX == "Req":
            rv, rwhy = _boundary().classify_request(title)
            if rv == "system":
                print("issue-tx alloc: " + _boundary().explain_reverse(title, rwhy), file=sys.stderr)
            return 0, ""
        if PREFIX != "Issue":
            return 0, ""
        verdict, why = _boundary().classify(title)
    except Exception as exc:   # noqa: BLE001 — 판정 모듈 결함이 번호 발급을 막지 않는다
        print(f"issue-tx: 경계 판정 생략 — 판정 모듈({BOUNDARY_PY}) 로드 실패: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 0, ""
    if verdict == "maybe":
        print("issue-tx alloc: " + _boundary().explain_maybe(title, why), file=sys.stderr)
        return 0, ""
    if verdict != "work":
        return 0, ""
    if as_system is None:
        print("⛔ issue-tx alloc: " + _boundary().explain(title, why, path), file=sys.stderr)
        return 6, ""
    reason = re.sub(r"[()\n\r]+", " ", as_system).strip()
    print(f"issue-tx alloc: 경계 판정 우회(--as-system) — {why} · 사유: {reason}", file=sys.stderr)
    return 0, f", {_boundary().BYPASS_MARK} — {reason}"


def warn_unmarked(lines: list[str], keys) -> int:
    """``keys`` 블록 중 완료 섹션에 있으나 완료 판정을 통과 못 하는 것마다 stderr 경고 1줄 — 낸 줄 수를 돌려준다.
    판정 모듈을 못 읽으면 점검을 건너뛰고 그 사실을 1줄 알린다(본 명령은 계속 — 게이트가 아니다)."""
    try:
        mod = _completion()
        bad = [k for k in sorted(keys, key=sort_key) if mod.done_unmarked(lines, fmt_key(k))]
    except Exception as exc:   # noqa: BLE001 — 경고 경로가 이동·커밋을 죽이면 안 된다
        print(f"issue-tx: 완료 표기 점검 생략 — 판정 모듈({COMPLETION_PY}) 로드 실패: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 0
    for k in bad:
        print(f"⚠️ issue-tx: {fmt_key(k)} 완료 섹션인데 완료 표기 없음 — sweep 이 완료로 못 본다. "
              "헤더에 `(해결: YYYY-MM-DD, commit: <hash>) ✅` (해시가 없으면 `commit: 없음 — 사유`) · /issue-closer-g §2",
              file=sys.stderr)
    return len(bad)


# ── 수명 이벤트 발행 (Issue1322_1) ────────────────────────────────────
# ✅·🚫 로 옮기는 순간을 토픽 이벤트로 남긴다 — mq 항목이 매달린 원천(이슈·Req)이 닫혔음을 bind 채널이 알게 한다.
#   이동이 끝난 **뒤**에 발행하고, 실패는 이동을 되돌리지 않는다(경고 1줄 + `$AOA_MQ_DIR/topic-publish-fail.log` 기록).
#   등록 prj 밖(임시 폴더·fixture)에서는 `--require-prj` 가 막아 실원장을 오염시키지 않는다.
#   설계 06-event-lifecycle.md «이름공간·신설 토픽»
TOPIC_ENGINE_REL = ("mcp", "aoa-mq", "aoa-topic.py")


def _lifecycle_topic(section: str):
    """이동 대상 섹션 → (토픽 | None). Issue.md: ✅/🏁 → issue.closed · 🚫 → issue.cancelled / Request.md: req.closed · req.rejected."""
    done = "✅" in section or "🏁" in section
    gone = "🚫" in section
    if not (done or gone):
        return None
    if PREFIX == "Req":
        return "req.closed" if done else "req.rejected"
    return "issue.closed" if done else "issue.cancelled"


def _publish_fail_log(topic: str, key: str, why: str) -> None:
    mq = os.environ.get("AOA_MQ_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "data", "aoa", "mq")
    try:
        os.makedirs(mq, exist_ok=True)
        with open(os.path.join(mq, "topic-publish-fail.log"), "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {topic} {key} {why}\n")
    except OSError:
        pass


def publish_lifecycle(file: str, issue_key: str, section: str) -> None:
    topic = _lifecycle_topic(section)
    if topic is None:
        return
    if os.environ.get("ISSUE_TX_NO_LIFECYCLE") == "1":
        return                                   # 호출자가 발행 시점을 직접 정한다 — 결정 helper(aoa-mq-decide.py)가 mq close 뒤에 req.closed 를 낸다(Issue1322_3)
    engine = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), *TOPIC_ENGINE_REL)
    if not os.path.isfile(engine):
        return                                   # 토픽 엔진이 없는 배치(소비자 번들 등) — 발행 층이 없으니 조용히 건너뛴다
    cwd = os.path.dirname(os.path.abspath(file))
    try:
        r = subprocess.run([sys.executable, engine, "publish", topic, "--issue", issue_key, "--require-prj", "--once",
                            "--source", "issue-tx", "--message", f"{issue_key} → {section}", "--key", "@auto"],
                           cwd=cwd, capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"⚠️ issue-tx: {topic} 발행 실패(이동은 유지) — {type(exc).__name__}: {exc}", file=sys.stderr)
        _publish_fail_log(topic, issue_key, f"{type(exc).__name__}")
        return
    if r.returncode == 0:
        return
    if r.returncode == 2 and "--require-prj" in r.stderr:
        return                                   # 등록 prj 밖 — 의도된 건너뜀
    why = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["rc=%d" % r.returncode]
    print(f"⚠️ issue-tx: {topic} 발행 실패(이동은 유지, rc {r.returncode}) — {why[0][:160]}", file=sys.stderr)
    _publish_fail_log(topic, issue_key, f"rc={r.returncode} {why[0][:120]}")


def cmd_move(a) -> int:
    lines = read_lines(a.file)
    bs = blocks(lines)
    key = pick_block(bs, a.issue, strict=True)
    if key is None:
        print(f"issue-tx: {fmt_key(a.issue)} 는 `##` 블록이 아니다 — `### ` 서브는 부모 {PREFIX}{a.issue[0]} 블록 안에 있어 "
              f"서브만 옮길 수 없다(부모를 옮기려면 {a.issue[0]})", file=sys.stderr)
        return 2
    if key not in bs:
        print(f"issue-tx: {fmt_key(a.issue)} 없음", file=sys.stderr)
        return 1
    s, e = bs[key]
    body = lines[s:e]
    # ③ 경계가 섹션 헤더에서 끊겼는지 확인 — 헤더를 끌고 가면 안 된다
    assert not any(SECTION_RE.match(x) for x in body), "블록에 섹션 헤더가 섞였다"
    rest = lines[:s] + lines[e:]
    secs = sections(rest)
    target = next((t for t in secs if a.to in t[0]), None)
    if target is None:
        print(f"issue-tx: 섹션 '{a.to}' 없음 — 있는 것: {[t[0] for t in secs]}", file=sys.stderr)
        return 1
    _, hs, he = target
    ins = hs + 1
    while ins < he and rest[ins].strip() == "":
        ins += 1
    # 규칙0 — 완료 섹션은 최상단 삽입(완료 시각 역순)
    if body and not body[-1].endswith("\n"):
        body[-1] += "\n"
    new = rest[:ins] + body + (["\n"] if body[-1].strip() else []) + rest[ins:]
    # ① 이동 **전후 이슈 번호 집합**이 같아야 한다 (Issue670 — 경로 ①).
    #    양 끝 assert 는 «그 사이에 끼어든 이웃» 을 못 잡는다 — 양 끝은 의도대로 맞기
    #    때문이다(2026-09-19 Issue495 이동이 같은 시각의 Issue508 을 지웠다).
    #    집합 비교는 위치·순서에 영향받지 않으므로 그 누락을 정면으로 잡는다.
    before, after = blocks(lines), blocks(new)
    lost = sorted(set(before) - set(after), key=sort_key)
    gained = sorted(set(after) - set(before), key=sort_key)
    if lost or gained:
        d = ", ".join([f"-{fmt_key(n)}" for n in lost] + [f"+{fmt_key(n)}" for n in gained])
        print(f"issue-tx: 이동 전후 이슈 번호 집합이 달라졌다 → {d} (파일을 건드리지 않았다)",
              file=sys.stderr)
        return 4
    # ② 집합이 같아도 **본문이 되돌아갈** 수 있다 — 블록 본문까지 대조한다
    def _body(src, span):
        return "".join(src[span[0]:span[1]]).strip()
    moved = [n for n in before if _body(lines, before[n]) != _body(new, after[n])]
    if moved:
        d = ", ".join(fmt_key(n) for n in sorted(moved, key=sort_key))
        print(f"issue-tx: 이동이 블록 본문을 바꿨다 → {d} (파일을 건드리지 않았다)",
              file=sys.stderr)
        return 4
    tmp = a.file + ".issue-tx.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("".join(new))
    os.replace(tmp, a.file)
    print(f"{fmt_key(a.issue)} → {target[0]} (원 {s + 1}~{e}행, {len(body)}줄)")
    warn_unmarked(new, {key})          # 완료 섹션으로 옮겼는데 표기가 없으면 알린다 (Issue944)
    publish_lifecycle(a.file, fmt_key(a.issue), target[0])   # 이동 먼저 — 발행 실패는 경고뿐 (Issue1322_1)
    return 0


# ── 조회·아카이브 (Issue779_6) ─────────────────────────────────────────
# 조회가 grep·sed 여러 번으로 흩어지면 호출마다 그 시점 컨텍스트 전체를 다시 읽는다(9/19~28 4,206회).
# 한 번에 목록(find)이나 블록(show)만 돌려준다. archive 는 완료 섹션이 다시 불어나지 않게 옮긴다.

def _old_path(a) -> str:
    # 상대경로면 dirname 이 비어 makedirs('') 가 죽는다 — 절대경로로 정규화 (Issue885)
    return os.path.abspath(a.old_file) if a.old_file else os.path.join(os.path.dirname(os.path.abspath(a.file)), "_doc_work", OLD_NAME)


def _section_of(secs: list[tuple[str, int, int]], i: int) -> str:
    return next((t for t, s, e in secs if s <= i < e), "-")


def cmd_find(a) -> int:
    try:
        pat = re.compile(a.pattern, re.I)
    except re.error:
        pat = re.compile(re.escape(a.pattern), re.I)
    paths = [a.file] + ([_old_path(a)] if a.old else [])
    n_out = 0
    for path in paths:
        if not os.path.exists(path):
            continue
        lines = read_lines(path)
        secs = sections(lines)
        tag = "" if path == a.file else f"{os.path.basename(path)} "
        for num, s, e in block_spans(lines):
            hits = len(pat.findall("".join(lines[s:e])))
            if not hits:
                continue
            title = re.sub(r"^## " + PREFIX + r"\d+(?:_\d+)?:\s*", "", lines[s].strip())[:90]
            print(f"{fmt_key(num)} [{tag}{_section_of(secs, s)}] {title} ({hits})")
            n_out += 1
            if n_out >= a.limit:
                print(f"… 상한 {a.limit} — 좁히려면 패턴을 구체화")
                return 0
    return 0 if n_out else 1


def cmd_show(a) -> int:
    for path in (a.file, _old_path(a)):
        if not os.path.exists(path):
            continue
        lines = read_lines(path)
        bs = blocks(lines)
        key = pick_block(bs, a.issue)
        if key in bs:
            s, e = bs[key]
            print(f"# {os.path.basename(path)}:{s + 1}-{e}")
            sys.stdout.write("".join(lines[s:e]))
            return 0
    print(f"issue-tx: {fmt_key(a.issue)} 없음 ({os.path.basename(a.file)} · {OLD_NAME})", file=sys.stderr)
    return 1


DONE_MARKS = ("✅", "🏁")   # issue-g 가 허용하는 완료 섹션 변형(`✅ 완료` · `🏁 완료-해결순`) — Issue1228


def is_done_section(title: str, want: str | None = None) -> bool:
    """완료 섹션 판정 단일 지점. ``want`` (``--section``) 가 있으면 그 부분일치만, 없으면 `완료` + 완료 마크."""
    if want:
        return want in title
    return "완료" in title and any(m in title for m in DONE_MARKS)


def cmd_archive(a) -> int:
    old = _old_path(a)
    lock = acquire(a.file)
    try:
        lines = read_lines(a.file)
        done = next(((t, s, e) for t, s, e in sections(lines) if is_done_section(t, a.section)), None)
        if done is None:
            what = f"`{a.section}` 를 포함하는 섹션" if a.section else f"완료 섹션(`완료` + {'·'.join(DONE_MARKS)})"
            print(f"issue-tx: {what} 없음 — 다른 이름이면 --section <부분일치> 로 지정", file=sys.stderr)
            return 1
        _, ds, de = done
        spans = [(n, s, e) for n, s, e in block_spans(lines) if ds < s < de]
        # 막 끝난 블록은 남긴다 — fbot sweep·fpm-do 는 Issue.md 완료 마커만 본다(Issue399 규약).
        #   날짜는 제목의 해결·완료일, 없으면 등록일. min_age 일을 **넘긴** 것만 옮긴다
        today = time.strptime(a.today, "%Y-%m-%d") if a.today else time.localtime()
        t0 = time.mktime(time.struct_time((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1)))

        def _age(s: int) -> float:
            h = lines[s]
            m = re.search(r"(?:해결|완료)[:：]\s*(\d{4}-\d{2}-\d{2})", h) or re.search(r"등록[:：]\s*(\d{4}-\d{2}-\d{2})", h)
            if not m:
                return -1.0                     # 날짜 불명 → 옮기지 않는다(안전측)
            return (t0 - time.mktime(time.strptime(m.group(1), "%Y-%m-%d"))) / 86400

        move = [sp for sp in spans[a.keep:] if _age(sp[1]) > a.min_age]   # 규칙0 — 최상단이 최근 완료
        # 번호 중복 — 한 벌만 옮기고 다른 벌이 남으면 번호 집합 대조가 깨진다(Issue1228).
        #   기본은 거부(안전측), --skip-dup 이면 그 번호 블록만 남기고 나머지를 옮긴다
        moving = {s for _, s, _ in move}
        split = sorted({n for n, s, _ in block_spans(lines) if s not in moving} & {n for n, _, _ in move}, key=sort_key)
        if split:
            names = ", ".join(fmt_key(n) for n in split)
            if not a.skip_dup:
                print(f"issue-tx: 번호 중복 블록 {names} — 한 벌만 옮기면 번호가 갈린다. 파일을 건드리지 않았다 "
                      f"(그 번호만 남기고 옮기려면 --skip-dup)", file=sys.stderr)
                return 4
            move = [sp for sp in move if sp[0] not in split]
            print(f"번호 중복 {names} 은 남김 (--skip-dup)")
        if not move:
            print(f"아카이브할 것 없음 — 완료 {len(spans)}건 · 유지 {a.keep}건 · {a.min_age}일을 넘긴 것 0건")
            return 0
        nums = [n for n, _, _ in move]
        if a.dry_run:
            print(f"(dry-run) 옮길 {len(move)}건: " + ", ".join(fmt_key(n) for n in nums))
            return 0
        drop = set()
        for _, s, e in move:
            drop.update(range(s, e))
        new = [ln for i, ln in enumerate(lines) if i not in drop]
        # 옮긴 번호 외에는 잃거나 얻지 않는다 (move 의 Issue670 대조와 같은 원칙)
        lost, gained = set(blocks(lines)) - set(blocks(new)), set(blocks(new)) - set(blocks(lines))
        if lost != set(nums) or gained or [t for t, _, _ in sections(new)] != [t for t, _, _ in sections(lines)]:
            print("issue-tx: 아카이브 전후 대조 불일치 — 파일을 건드리지 않았다", file=sys.stderr)
            return 4
        body = "".join("".join(lines[s:e]) for _, s, e in move)
        if not body.endswith("\n"):
            body += "\n"
        head = (f"\n# 📦 {time.strftime('%Y-%m-%d')} 아카이브 — 완료 {len(move)}건 "
                f"({fmt_key(min(nums, key=sort_key))}~{fmt_key(max(nums, key=sort_key))})\n\n"
                f"> `{os.path.basename(a.file)}` 완료 섹션에서 이관(`issue-tx archive`, Issue779_6). 최근 {a.keep}건은 남겼다.\n\n")
        os.makedirs(os.path.dirname(old), exist_ok=True)
        with open(old, "a", encoding="utf-8") as fh:        # 옛 파일을 먼저 — 중간에 죽어도 유실은 없다
            fh.write(head + body)
        tmp = a.file + ".issue-tx.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(new))
        os.replace(tmp, a.file)
        if set(blocks(read_lines(a.file))) != set(blocks(new)):   # 쓰기 뒤 재검증 (Issue1183)
            print("issue-tx: 아카이브 쓰기 뒤 재검증 실패 — 다른 쓰기가 끼어듦. issue_OLD.md 는 이미 append 됨", file=sys.stderr)
            return 5
        print(f"아카이브 {len(move)}건 → {old} (유지 {a.keep}건)")
        print(f"커밋: python3 sh/issue-tx.py commit --issues {','.join(fmt_key(n)[len(PREFIX):] for n in nums)} "
              f"-m '…' {os.path.relpath(old)}")
        return 0
    finally:
        release(lock)


def parse_issue_id(tok: str) -> tuple[int, int | None]:
    """이슈 번호 입력 한 토큰 → (번호, 서브 번호|None). 입력 경로는 전부 이 함수를 거친다 (Issue785).
    `Issue` 접두는 선택. ⚠️ ``int()`` 에 맡기지 않는다 — ``int('424_1')`` 은 `_` 를 숫자 구분자로 읽어 4241 이다."""
    m = ISSUE_ID_RE.fullmatch(tok.strip())
    if not m:
        raise ValueError(f"이슈 번호가 아니다: {tok!r} — 형식 <N> · <N>_<M> · Issue<N> · Issue<N>_<M> · Req<N>")
    return int(m.group(1)), (int(m.group(2)) if m.group(2) else None)


def _issue_set(spec: str, lines: list[str] | None = None, base: list[str] | None = None) -> set:
    """쉼표·공백 목록 → 블록 키 집합 (판정 단일 지점, Issue886).
    `N_M` 은 파일에 `## Issue<N>_<M>` 블록이 있으면 그 서브 블록 `(N, M)`, 없으면 `### ` 서브 이슈로 보아 부모 `N` 이다.
    `N` 은 부모 블록만 — `##` 서브 블록은 따로 지정해야 한다. ``lines`` 없이 부르면 문법 검증용(서브는 부모로 읽음).
    ``base``(병합 바닥 — HEAD 판)도 «있음» 에 넣는다: 워킹트리에서 지운·이관한 서브 블록은 ``lines`` 에 없어
    부모로 읽히면 삭제분이 «타 세션 몫» 으로 빠진다(Issue1396 — archive 안내 커밋 뒤 HEAD 잔존)."""
    have = blocks(lines) if lines is not None else {}
    if base is not None:
        have = {**blocks(base), **have}
    out: set = set()
    for x in re.split(r"[,\s]+", spec.strip()):
        if not x:
            continue
        n, m = parse_issue_id(x)
        out.add((n, m) if m is not None and (n, m) in have else n)
    return out


def _issues_arg(spec: str) -> str:
    """argparse 용 — `--issues` 를 파싱 시점에 검증해 잘못된 입력을 트레이스백 대신 rc 2 로 낸다."""
    try:
        _issue_set(spec)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    return spec


def _issue_arg(tok: str):
    """argparse 용 — 블록 조회(bounds·show) 위치 인자. `N_M` 은 키 `(N, M)` — 서브 블록이 없으면 ``pick_block`` 이 부모로 읽는다."""
    try:
        n, m = parse_issue_id(tok)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    return n if m is None else (n, m)


def _block_issue_arg(tok: str):
    """argparse 용 — 블록을 옮기는 move. 서브는 `##` 블록으로 있을 때만 옮길 수 있다(``cmd_move`` 가 판정)."""
    return _issue_arg(tok)


def pick_block(bs: dict, key, strict: bool = False):
    """입력 키 → 실제 블록 키. 서브 `(N, M)` 블록이 없으면 `### ` 서브로 보아 부모 N (``strict`` 면 None — 부모를 통째로 옮기면 안 되는 move)."""
    if key in bs or isinstance(key, int):
        return key
    return None if strict else key[0]


def _warn_stdin() -> None:
    """stdin 에 내용이 실려 오면 알린다 — 블록을 heredoc 으로 넘기면 읽히지 않는다 (Issue1110, 1108 사고).
    TTY·빈 stdin·닫힌 stdin·EOF 없는 빈 파이프는 조용히 지나간다(읽다가 멈추지 않도록 select 로 즉시 판정)."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return
        fd = sys.stdin.fileno()
        if not select.select([fd], [], [], 0)[0]:
            return
        if not os.read(fd, 1):
            return
    except (OSError, ValueError):
        return
    print("issue-tx: 경고 — stdin 은 무시된다. 블록은 파일에 직접 쓴다 (stdin 으로 넘긴 내용은 어디에도 반영되지 않았다)",
          file=sys.stderr)


def _has_heading(lines: list[str], depth: int, n: int, m: int | None) -> bool:
    """`#`*depth 헤더로 ``PREFIX<n>[_<m>]`` 블록이 있는가 — 번호 경계는 ISSUE_RE 와 같다."""
    pat = re.compile("^" + "#" * depth + " " + PREFIX + str(n) + r"(?:_(\d+))?(?![\w])")
    for ln in lines:
        mt = pat.match(ln)
        if mt and (int(mt.group(1)) if mt.group(1) else None) == m:
            return True
    return False


def _block_exists(lines: list[str], n: int, m: int | None) -> bool:
    """키 한 개가 파일에 블록으로 있는가. 서브 `N_M` 은 부모 `## N` 블록이 있으면 인정한다 —
    `_issue_set` 이 서브를 부모로 읽어 스테이징 범위가 부모 블록이므로, 서브 헤더 유무는 «HWM 만 실리는 커밋» 과 무관하다."""
    if _has_heading(lines, 2, n, m):
        return True
    return m is not None and _has_heading(lines, 2, n, None)


def _check_issue_blocks(spec: str, path: str, root: str) -> str | None:
    """``--issues`` 로 지정한 블록이 실재하는가 — 아니면 사유 문자열 (Issue1110·Issue1119).
    워킹트리·HEAD **어느 한쪽**에 있으면 통과(종결 이동·삭제는 한쪽에만 남는다). 둘 다 없으면 HWM 줄만 실리는 가짜 «등록» 커밋이 된다.
    대장에 `## ` 블록이 하나도 없는데 `### ` 가 있으면 양식 이탈(섹션 깊이)로 따로 알린다."""
    work = read_lines(path)
    name = os.path.basename(path)
    if not any(ISSUE_RE.match(ln) for ln in work) and any(
            re.match("^### " + PREFIX + r"\d+", ln) for ln in work):
        return (f"{name} 양식 이탈 — `## {PREFIX}<N>` 블록이 없고 `### {PREFIX}<N>` 만 있다(섹션·이슈 깊이가 한 단계 깊다). "
                f"블록을 찾지 못해 HWM 줄만 커밋될 수 있어 거부한다 — 대장 양식을 맞춘 뒤 다시 한다")
    head = blob_lines("HEAD", rel(path, root), root) or []
    missing = []
    for tok in re.split(r"[,\s]+", spec.strip()):
        if not tok:
            continue
        n, m = parse_issue_id(tok)
        if not (_block_exists(work, n, m) or _block_exists(head, n, m)):
            missing.append(f"{PREFIX}{n}" + (f"_{m}" if m is not None else ""))
    if missing:
        return "\n".join(f"{k} 블록이 {name} 에 없다 — 먼저 파일에 쓰고 stage" for k in missing)
    return None


def cmd_stage(a) -> int:
    _warn_stdin()
    bad = _check_issue_blocks(a.issues, a.file, repo_root(a.file))
    if bad:
        print(f"issue-tx: {bad}", file=sys.stderr)
        return 2
    root = repo_root(a.file)
    return _stage_selective(a.file, _issue_set(a.issues, read_lines(a.file), blob_lines("HEAD", rel(a.file, root), root)), a.meta)


def _graft_new_sections(base: list[str], work: list[str], allow: set) -> list[str]:
    """허용 블록이 든 섹션이 base 에 아직 없으면 그 `# ` 헤더를 base 에 미리 끼운다.

    섹션 헤더 줄은 이슈 블록 밖(메타)이라 선택 병합이 가져오지 못한다 — 워킹트리에서 `# 📗 선택` 같은
    새 섹션을 만들고 그 아래 이슈를 등록하면 블록이 HEAD 의 다른 섹션으로 밀려 사후 검증이 거부했다
    (work=📗 선택 · merged=📙 일반). 헤더는 «내 블록의 거처» 라 내 몫이다. 허용 블록이 없는 새 섹션
    (타 세션이 만든 것)은 끼우지 않는다. 위치는 워킹트리 순서상 뒤따르는 base 섹션 앞, 없으면 맨 끝."""
    have = {t for t, _, _ in sections(base)}
    wsecs = sections(work)
    spans = [(n, s) for n, s, _ in block_spans(work) if n in allow]
    out = list(base)
    for k, (title, s, e) in enumerate(wsecs):
        if title in have or not any(s <= bs < e for _, bs in spans):
            continue
        after = next((t for t, _, _ in wsecs[k + 1:] if t in have), None)
        if after is not None:
            at = next(a for t, a, _ in sections(out) if t == after)
        else:
            at = len(out)
            if at and out[-1].strip():
                out.append("\n"); at += 1
        out[at:at] = [work[s] if work[s].endswith("\n") else work[s] + "\n", "\n"]
        have.add(title)
    return out


def _stage_selective(path: str, allow: set, meta: bool, rev: str = "HEAD", sections: frozenset = frozenset()) -> int:
    """HEAD(``rev``) 를 바닥에 깔고 허용 이슈의 변경만 인덱스(GIT_INDEX_FILE 을 따른다)에 쓴다."""
    root = repo_root(path)
    r = rel(path, root)
    base = blob_lines(rev, r, root)
    if base is None:
        raise SystemExit(f"issue-tx: HEAD 에 {r} 가 없다 — 신규 파일은 선택 스테이징 대상이 아니다")
    work = read_lines(path)
    base = _graft_new_sections(base, work, allow)
    merged, skipped = selective_merge(base, work, allow, meta, sections)
    bad = verify_merge(base, work, merged, allow)
    # verify_merge 는 **이슈 블록만** 본다. 메타 줄이 딸려 들어가는 것은 못 잡으므로
    # `check` 와 같은 잣대(touched)로 결과를 한 번 더 판정한다 (Issue670).
    out_of = {o for o in touched(base, merged, sections)
              if not ((o in allow) if o is not None else meta)}
    if out_of:
        shown = ", ".join("meta(이슈 블록 밖)" if o is None else fmt_key(o)
                          for o in sorted(out_of, key=sort_key))
        bad.append(f"내 범위 밖 변경이 병합 결과에 남았다 → {shown}")
    if bad:
        print("issue-tx: 병합 사후 검증 실패 — 인덱스를 건드리지 않았다", file=sys.stderr)
        for b in bad:
            print(f"  · {b}", file=sys.stderr)
        return 3
    payload = "".join(merged).encode("utf-8")
    sha = git("hash-object", "-w", "--stdin", cwd=root, stdin=payload).stdout.decode().strip()
    git("update-index", "--cacheinfo", f"100644,{sha},{r}", cwd=root)
    print(f"staged: {r} ← {fmt_set(allow)}" + (" +meta" if meta else "")
          + "".join(f" +section[{s}]" for s in sorted(sections)))
    if skipped:
        shown = ", ".join("meta" if o is None else fmt_key(o) for o in sorted(skipped, key=sort_key))
        print(f"제외(타 세션 몫으로 남김): {shown}")
    return 0


# ── 지정 경로 커밋 (Issue754) ──────────────────────────────────────────

@contextlib.contextmanager
def _index_file(path: str):
    """이 블록 안의 git 호출을 임시 인덱스로 돌린다(자식 프로세스·훅까지 env 로 상속)."""
    old = os.environ.get("GIT_INDEX_FILE")
    os.environ["GIT_INDEX_FILE"] = path
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("GIT_INDEX_FILE", None)
        else:
            os.environ["GIT_INDEX_FILE"] = old


def _idx_sha(root: str, path: str) -> str | None:
    """현재 인덱스(GIT_INDEX_FILE 을 따른다)의 그 경로 blob sha. 없으면 None."""
    out = git("ls-files", "-s", "--", path, cwd=root).stdout.decode().split()
    return out[1] if len(out) >= 2 else None


def _tree_entry(root: str, rev: str, path: str) -> tuple[str, str] | None:
    """커밋 트리의 (mode, sha). 없으면 None."""
    out = git("ls-tree", rev, "--", path, cwd=root, check=False).stdout.decode().split()
    return (out[0], out[2]) if len(out) >= 3 else None


def _lock_wait() -> float:
    try:
        return max(0.0, float(os.environ.get("ISSUE_TX_INDEX_LOCK_WAIT", INDEX_LOCK_WAIT_DEFAULT)))
    except ValueError:
        return INDEX_LOCK_WAIT_DEFAULT


def _my_commit(root: str, pre: str, tree: str) -> tuple[str | None, bool]:
    """``pre`` 이후 계보에서 **내** 커밋을 찾는다 — (sha, 트리로 확정했나).

    🔴 커밋 뒤 ``rev-parse HEAD`` 는 내 커밋이 아닐 수 있다: ``git commit`` 은 post-commit 훅(graphify 재빌드,
       수 초)을 마친 뒤에 돌아오고, 그 사이 타 세션이 커밋하면 HEAD 는 그쪽이다(2026-09-28 실측 — 실제
       331ddbcc 를 257ce79d 로 보고). 임시 인덱스로 만든 트리가 같은 커밋을 고른다.
    """
    revs = git("rev-list", "--reverse", "--ancestry-path", f"{pre}..HEAD", cwd=root,
               check=False).stdout.decode().split()
    for r in revs:
        if git("rev-parse", f"{r}^{{tree}}", cwd=root, check=False).stdout.decode().strip() == tree:
            return r, True
    return (revs[0], False) if revs else (None, False)


def _empty_blob(root: str) -> str:
    """이 저장소 해시 알고리즘의 빈 blob sha (sha1 이면 e69de29…)."""
    return git("hash-object", "-t", "blob", "--stdin", cwd=root, check=False, stdin=b"").stdout.decode().strip()


def _is_past_blob(root: str, path: str, sha: str | None) -> bool:
    """인덱스 엔트리가 이 경로의 **과거 커밋 blob** 인가 — 그렇다면 누가 스테이징한 게 아니라 HEAD 가 앞서 나가며
    낡은 것이다(내 커밋 사이에 타 세션이 같은 경로를 커밋하고 자기 임시 인덱스로 공유 인덱스를 못 올린 경우 ·
    Issue1024 재현 ⓒ). 새 내용을 스테이징한 남의 엔트리는 어느 과거 blob 과도 같지 않다."""
    if not sha:
        return False
    revs = git("log", "-n", "30", "--format=%H", "--", path, cwd=root, check=False).stdout.decode().split()
    for r in revs:
        e = _tree_entry(root, r, path)
        if e and e[1] == sha:
            return True
    return False


def _sync_plan(root: str, mine: str, changed: list[str], old_head: dict):
    """공유 인덱스 동기 대상 — 엔트리가 «커밋 전 HEAD» · «내 커밋» · «지금 HEAD» 판 중 하나일 때만(그 밖은
    남이 스테이징해 둔 것이라 건드리지 않는다). 올릴 값은 **지금 HEAD 판**이다 — 내 뒤에 타 세션이 같은 경로를
    이어서 커밋했으면 내 판으로 맞추는 순간 그 커밋을 되돌리는 낡은 blob 이 된다.
    반환 (entries[(경로, (mode, sha) | None=삭제)], kept[남이 스테이징해 둔 경로])"""
    entries, kept = [], []
    for p in changed:
        cur = _idx_sha(root, p)
        before = old_head.get(p)
        own = _tree_entry(root, mine, p)
        now = _tree_entry(root, "HEAD", p)
        # intent-to-add(`git add -N`) 신규 파일은 인덱스에 빈 blob 으로 잡힌다 — 아무도 내용을 스테이징하지 않은 것이라
        #   «남의 스테이징» 이 아니다(없던 경로의 빈 blob 만 해당 · Issue1024 재현 ⓑ)
        ita = before is None and cur == _empty_blob(root)
        if (ita or cur == (before[1] if before else None) or cur in {e[1] for e in (own, now) if e}
                or _is_past_blob(root, p, cur)):
            entries.append((p, now))
        else:
            kept.append(p)
    return entries, kept


def _sync_shared_index(root: str, mine: str, changed: list[str], old_head: dict, wait: float):
    """공유 인덱스를 새 커밋에 맞춘다 — **한 번의** ``update-index -z --index-info`` 로 쓴다 (Issue766).

    경로마다 따로 쓰면 도중에 ``index.lock`` 경합으로 끊겼을 때 앞 경로만 새 blob, 나머지는 옛 blob
    (신규 파일은 항목이 없어 ``D``)으로 남는다(2026-09-28 실측 2건 — graphify 재빌드와 경합). 한 번에
    쓰면 전부 아니면 전무다. 경합이면 backoff(0.05s 배증·최대 0.5s) 로 ``wait`` 초까지 재시도하고,
    매 시도 전에 대상을 **다시 판정**한다 — lock 을 쥐고 있던 쪽이 같은 경로를 스테이징했을 수 있다.

    반환 (성공, entries, kept, 시도 횟수, 마지막 오류)
    """
    null = "0" * len(mine)
    deadline = time.time() + wait
    delay, tries = 0.05, 0
    while True:
        entries, kept = _sync_plan(root, mine, changed, old_head)
        if not entries:
            return True, entries, kept, tries, ""
        payload = "".join(f"{new[0]} {new[1]}\t{p}\0" if new else f"0 {null}\t{p}\0"
                          for p, new in entries).encode("utf-8")
        tries += 1
        r = git("update-index", "-z", "--index-info", cwd=root, check=False, stdin=payload)
        if r.returncode == 0:
            return True, entries, kept, tries, ""
        err = r.stderr.decode(errors="replace").strip()
        if "index.lock" not in err or time.time() >= deadline:
            return False, entries, kept, tries, err.splitlines()[0] if err else f"rc={r.returncode}"
        time.sleep(min(delay, max(0.0, deadline - time.time())))
        delay = min(delay * 2, 0.5)


COMMIT_LOCK_WAIT_DEFAULT = 120.0


def _acquire_commit_lock(root: str) -> list:
    """git-dir 하나에 flock 하나 — 동시 ``git commit`` 이 서로의 메시지를 덮어 읽지 못하게 직렬화한다 (Issue1323).

    ``git commit -F`` 는 메시지를 repo 공유 파일 ``.git/COMMIT_EDITMSG`` 에 쓰고 **다시 읽어** 커밋 객체를 만든다(2026-11-08 실측:
    FIFO·issue-tx 없는 맨 ``git commit -m`` 두 개 동시 30회에서도 절반이 상대 메시지로 남음 — FIFO 가설은 오진). 임시 인덱스는
    분리돼도 이 파일은 분리되지 않는다. 커밋 훅(pre-commit)은 막지 않고 건너뛸 수 없어 ``commit-tree`` 우회 대신 잠근다.
    주인이 죽으면 커널이 놓는다(``acquire`` 와 같은 flock). 대기 상한 ``ISSUE_TX_COMMIT_LOCK_WAIT``(초, 기본 120).
    돌려주는 ``[fd]`` 는 ``_release_commit_lock`` 이 멱등으로 푼다.
    """
    gd = git("rev-parse", "--absolute-git-dir", cwd=root).stdout.decode().strip()
    try:
        wait = float(os.environ.get("ISSUE_TX_COMMIT_LOCK_WAIT", COMMIT_LOCK_WAIT_DEFAULT))
    except ValueError:
        wait = COMMIT_LOCK_WAIT_DEFAULT
    return [acquire(os.path.join(gd, "COMMIT_EDITMSG.issue-tx"), wait)]


def _release_commit_lock(clock: list) -> None:
    if clock:
        release(clock.pop())


def _commit_at(root: str, pre: str, msg: str, env: dict, tmpdir: str, git_args: list[str] | None = None):
    """``git commit`` 을 **기대 부모 ``pre``** 위에서만 성립시킨다 — (rc, HEAD 이동?, stdout, stderr) (Issue817).

    git commit 은 기동 시 HEAD 를 읽고 ref 갱신은 CAS 로 한다(2026-09-29 실측 — pre-commit 훅 안에서 남이 커밋하면
    «cannot lock ref» 로 실패). 남는 창은 «``pre`` 를 읽은 뒤 ~ git commit 이 HEAD 를 읽기 전» 이다 — 그 사이 남이
    커밋하면 옛 HEAD 로 깐 트리가 그 커밋을 **되돌린다**. 메시지를 FIFO(``-F``)로 주면 git 은 HEAD 를 읽고 pre-commit
    훅을 마친 **뒤에** FIFO 를 연다: 그 순간 HEAD 가 ``pre`` 인지 보고, 아니면 메시지를 주기 전에 끊는다(커밋 객체도
    ref 갱신도 없다). 그 뒤의 이동은 git 의 CAS 가 막는다 — 훅 설치 여부와 무관하다.
    """
    fifo = os.path.join(tmpdir, "msg.fifo")
    os.mkfifo(fifo)
    out, err = tempfile.TemporaryFile(), tempfile.TemporaryFile()   # PIPE 는 훅 출력이 차면 git 이 막혀 교착
    p = subprocess.Popen(["git", *(git_args or []), "commit", "-q", "-F", fifo], cwd=root, stdout=out, stderr=err, env=env)
    box: dict = {}
    th = threading.Thread(target=lambda: box.setdefault("fd", os.open(fifo, os.O_WRONLY)), daemon=True)
    th.start()                                   # 쓰기 open 은 git 이 FIFO 를 읽으려 열 때까지 막힌다
    while th.is_alive() and p.poll() is None:
        th.join(0.01)
    moved = False
    if th.is_alive():                            # FIFO 를 열기 전에 끝났다(훅 거부 등) — 스스로 열어 스레드를 푼다
        r = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        th.join()
        os.close(box["fd"])
        os.close(r)
    elif git("rev-parse", "HEAD", cwd=root).stdout.decode().strip() != pre:
        moved = True
        p.terminate()                            # 메시지를 받기 전(read 에서 대기 중)이라 아무것도 쓰이지 않았다
        p.wait()
        os.close(box["fd"])
    else:
        try:
            with os.fdopen(box["fd"], "wb") as fh:
                fh.write(msg.encode("utf-8"))
        except BrokenPipeError:
            pass
    rc = p.wait()
    if rc != 0 and not moved:                    # git CAS 거부 등 — HEAD 가 움직였으면 재시도 대상
        moved = git("rev-parse", "HEAD", cwd=root).stdout.decode().strip() != pre
    out.seek(0)
    err.seek(0)
    return rc, moved, out.read().decode(errors="replace"), err.read().decode(errors="replace")


def _defer_post_commit(root: str, tmpdir: str) -> tuple[list[str], str | None]:
    """post-commit 훅만 빼고 나머지 훅을 그대로 거는 ``core.hooksPath`` 를 만든다 — (git ``-c`` 인자, 미룬 훅 경로) (Issue1164).

    ``git commit`` 은 post-commit 훅(graphify 재빌드 등)을 마친 **뒤에** 돌아온다. 훅이 호출자 상한(Bash 120초·``-p`` 몸체
    종료)을 넘기면 호출자가 먼저 끊겨 공유 인덱스 동기가 안 돌고 옛 blob 이 남는다(2026-10-25 실측 · 다음 맨 ``git commit``
    이 직전 커밋을 되돌린다). pre-commit 등은 래퍼(``exec 원본``)로 그대로 걸어 ``$0`` 도 원본 경로다.
    """
    if os.environ.get("ISSUE_TX_POST_COMMIT_DEFER", "1") == "0":
        return [], None
    hooks = git("rev-parse", "--git-path", "hooks", cwd=root, check=False).stdout.decode().strip()
    src = os.path.abspath(os.path.join(root, hooks)) if hooks else ""
    post = os.path.join(src, "post-commit")
    if not (src and os.path.isfile(post) and os.access(post, os.X_OK)):
        return [], None
    dst = os.path.join(tmpdir, "hooks")
    os.mkdir(dst)
    for name in os.listdir(src):
        f = os.path.join(src, name)
        if name == "post-commit" or name.endswith(".sample") or not (os.path.isfile(f) and os.access(f, os.X_OK)):
            continue
        w = os.path.join(dst, name)
        with open(w, "w", encoding="utf-8") as fh:
            fh.write(f'#!/bin/sh\nexec {shlex.quote(f)} "$@"\n')
        os.chmod(w, 0o755)
    return ["-c", f"core.hooksPath={dst}"], post


def _run_post_commit(root: str, post: str) -> None:
    """미룬 post-commit 훅을 공유 인덱스 동기 뒤에 돌린다 — 상한을 넘기면 프로세스 그룹째 끊고 경고만 낸다(커밋·인덱스는 이미 확정)."""
    try:
        limit = float(os.environ.get("ISSUE_TX_POST_COMMIT_TIMEOUT", POST_COMMIT_TIMEOUT_DEFAULT))
    except ValueError:
        limit = POST_COMMIT_TIMEOUT_DEFAULT
    sys.stdout.flush()
    sys.stderr.flush()
    p = subprocess.Popen([post], cwd=root, start_new_session=True)
    try:
        p.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(p.pid, sig)
            try:
                p.wait(timeout=3)
                break
            except subprocess.TimeoutExpired:
                continue
        print(f"⚠️ issue-tx commit: post-commit 훅이 {limit:g}s 를 넘겨 끊었다 — 커밋·공유 인덱스는 이미 확정", file=sys.stderr)


def _check_sections(names: list[str], work: list[str], head: list[str] | None) -> str | None:
    """``--section`` 이름이 워킹트리·HEAD 양쪽에 **정확히 하나씩** 있는가 — 아니면 사유 문자열 (Issue981)."""
    for name in names:
        for label, lines in (("워킹트리", work), ("HEAD", head)):
            n = sum(1 for t, _, _ in sections(lines or []) if t == name)
            if n != 1:
                have = ", ".join(t for t, _, _ in sections(lines or [])) or "없음"
                return f"«{name}» 가 {label} 에 {n}개다(정확히 1개여야 한다) — 있는 섹션: {have}"
    return None


def cmd_commit(a) -> int:
    """지정 경로만 커밋한다 — 공유 인덱스의 타 세션 스테이징분을 건드리지 않는다 (Issue754).

    같은 작업 폴더를 여러 세션이 쓰면 git 인덱스도 공유된다. 맨 `git commit` 은 그 순간 인덱스에
    올라 있는 **남의 스테이징분**까지 싣는다(2026-09-28 08:32 — img-annotate 3파일 혼입 실측).
    그래서 임시 인덱스에 HEAD 를 깔고 지정 경로만 올려 커밋한 뒤, 공유 인덱스는 **내가 커밋한 경로
    중 남이 손대지 않은 것만** 새 HEAD 로 맞춘다. 훅은 임시 인덱스를 본다(env 상속).

    rc: 0 커밋 · 1 변경 없음·커밋 거부(훅)·커밋 직전 HEAD 연속 이동(Issue817) · 2 입력 오류 · 3 사후 검증 실패 ·
        5 **커밋 성립** · 공유 인덱스에 동기 생략 경로 잔존(마지막 stderr 줄에 복구 명령 · Issue1024) ·
        4 **커밋 성립** · 공유 인덱스 동기 실패(``index.lock`` 경합 상한 초과 등 — 잔여 경로·복구 명령 출력, Issue766)
    """
    msg = a.message
    if msg is None and a.msgfile:
        with open(a.msgfile, encoding="utf-8") as fh:
            msg = fh.read()
    if not (msg or "").strip():
        print("issue-tx commit: 커밋 메시지(-m 또는 -F)가 없다", file=sys.stderr)
        return 2
    if not a.paths and not a.issues and not a.hunk and not a.section:
        print("issue-tx commit: 커밋할 경로도 --issues 도 --hunk 도 --section 도 없다", file=sys.stderr)
        return 2
    root = repo_root(a.file)
    issue_rel = rel(a.file, root)
    _warn_stdin()
    if a.issues:
        bad = _check_issue_blocks(a.issues, a.file, root)
        if bad:
            print(f"issue-tx commit: {bad}", file=sys.stderr)
            return 2
    if a.section:
        if a.meta:
            print("issue-tx commit: --section 과 --meta 는 함께 쓸 수 없다 — --meta 가 블록 밖 전부를 싣는다", file=sys.stderr)
            return 2
        bad = _check_sections(a.section, read_lines(a.file), blob_lines("HEAD", issue_rel, root))
        if bad:
            print(f"issue-tx commit: --section {bad}", file=sys.stderr)
            return 2
    paths: list[str] = []
    hunk_sel: dict[str, str] = {}
    for hp, sel in a.hunk:
        r = os.path.relpath(os.path.abspath(hp), root)
        if r.startswith(".."):
            print(f"issue-tx commit: 저장소 밖 경로 — {hp}", file=sys.stderr)
            return 2
        if r == issue_rel:
            print(f"issue-tx commit: {issue_rel} 는 --hunk 대상이 아니다 — --issues 로 블록 단위 커밋", file=sys.stderr)
            return 2
        if r in hunk_sel or r in [os.path.relpath(os.path.abspath(x), root) for x in a.paths]:
            print(f"issue-tx commit: {r} 가 --hunk 와 일반 경로(또는 --hunk 중복)에 함께 지정됐다", file=sys.stderr)
            return 2
        hunk_sel[r] = sel
        paths.append(r)
    for p in a.paths:
        r = os.path.relpath(os.path.abspath(p), root)
        if r.startswith(".."):
            print(f"issue-tx commit: 저장소 밖 경로 — {p}", file=sys.stderr)
            return 2
        if r not in paths:
            paths.append(r)
    if issue_rel in paths and not a.issues and not a.section:
        print(f"issue-tx commit: {issue_rel} 는 --issues <내 이슈> 로 블록 단위로만 커밋한다 — "
              "파일째 올리면 타 세션 미커밋분을 쓸어담는다", file=sys.stderr)
        return 2
    if (a.issues or a.section) and issue_rel not in paths:
        paths.append(issue_rel)
    # 올리는 내 블록이 완료 섹션에 있는데 표기가 없으면 알린다 — 커밋은 그대로 진행 (Issue944).
    #   내 블록·소속 섹션은 병합 결과와 워킹트리가 같다(verify_merge 가 보장) — 워킹트리 판으로 판정한다
    if a.issues and os.path.isfile(a.file):
        work = read_lines(a.file)
        warn_unmarked(work, _issue_set(a.issues, work))
    # tagcheck ② 선언 인정 (Issue793 ⓒ) — Issue.md 무수정 작업자 커밋도 `--issues` 번호를 다룬 이슈로 본다
    env = dict(os.environ)
    if a.issues:
        env["ISSUE_TX_ISSUES"] = a.issues
    # 커밋 직전 HEAD 가 움직이면 **처음부터** 다시 한다 — 옛 HEAD 로 깐 트리는 그 커밋을 되돌린다 (Issue817)
    for attempt in range(1, COMMIT_ATTEMPTS + 1):
        rc = _commit_attempt(a, root, issue_rel, paths, msg, env, hunk_sel)
        if rc != "moved":
            break
        if attempt < COMMIT_ATTEMPTS:
            print(f"⚠️ issue-tx commit: 커밋 직전 HEAD 이동(다른 세션 커밋) — 새 HEAD 위에서 처음부터 다시 "
                  f"({attempt + 1}/{COMMIT_ATTEMPTS})", file=sys.stderr)
    else:
        print(f"❌ issue-tx commit: 커밋 직전 HEAD 가 {COMMIT_ATTEMPTS}회 연속 움직여 커밋하지 않았다 — "
              "HEAD·공유 인덱스 불변(다시 실행)", file=sys.stderr)
        return 1
    return rc


def _split_hunks(diff: str) -> tuple[str, list[str]]:
    """``git diff -U0`` 한 파일분 → (헤더, [hunk 텍스트…]). hunk 는 ``@@`` 줄부터 다음 ``@@`` 전까지."""
    parts = re.split(r"(?m)^(?=@@ )", diff)
    return parts[0], parts[1:]


def _pick_hunks(hunks: list[str], sel: str) -> list[str] | None:
    """SEL → 선택된 hunk. 번호 목록(`1,3`)이면 1부터의 순번, 아니면 +/- 줄에 맞는 정규식. 범위 밖 번호·잘못된 정규식은 None."""
    if re.fullmatch(r"\d+(\s*,\s*\d+)*", sel.strip()):
        idx = [int(x) for x in sel.split(",")]
        if any(i < 1 or i > len(hunks) for i in idx):
            return None
        return [hunks[i - 1] for i in sorted(set(idx))]
    try:
        rx = re.compile(sel)
    except re.error:
        return None
    return [h for h in hunks
            if any(rx.search(ln[1:]) for ln in h.splitlines()[1:] if ln[:1] in ("+", "-"))]


HUNK_HEAD_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _rebase_hunks(picked: list[str]) -> list[str]:
    """고른 hunk 만으로 일관된 패치가 되게 각 머리의 새 쪽 시작을 다시 쓴다 (Issue999).

    ``-U0`` 머리의 새 쪽 시작 ``b`` 에는 **고르지 않은** 앞쪽 hunk 의 줄 편차까지 들어 있다. 문맥 없는 순수 삽입 hunk
    (``-a,0``)는 ``git apply --unidiff-zero`` 가 ``b`` 로 자리를 잡으므로 그 편차만큼 엇나간다(749b9b43 — 7줄 아래 삽입).
    새 쪽 시작 = 옛 쪽 시작 + 앞서 **고른** hunk 누적 편차 — 순수 삽입은 +1(``a`` 는 «그 줄 뒤»), 순수 삭제는 −1.
    """
    out, delta = [], 0
    for h in picked:
        m = HUNK_HEAD_RE.match(h)
        if not m:
            out.append(h)
            continue
        a, old_n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
        new_n = int(m.group(4) if m.group(4) is not None else 1)
        b = a + delta + (1 if old_n == 0 else -1 if new_n == 0 else 0)
        old_spec = f"{a},{old_n}" if m.group(2) is not None else f"{a}"
        new_spec = f"{b},{new_n}" if m.group(4) is not None else f"{b}"
        out.append(f"@@ -{old_spec} +{new_spec} @@" + h[m.end():])
        delta += new_n - old_n
    return out


def _shell_interpreter(data: bytes) -> str:
    """``.sh`` 구문 검사용 해석기 — shebang 이 절대경로면 그 해석기를 쓴다 (Issue1201).

    PATH 의 ``bash`` 는 brew bash 5 라 ``#!/bin/bash``(macOS 3.2)에서만 터지는 구문(``$( )`` 안 case 의 짝 없는 ``)``)을
    통과시킨다 — tick 이 9일간 죽은 원인. ``#!/usr/bin/env bash``·shebang 없음은 실행 때도 PATH 를 따르므로 ``bash`` 그대로.
    """
    first = data.split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
    if first.startswith("#!"):
        parts = first[2:].split()
        if parts and parts[0].startswith("/") and os.path.basename(parts[0]) == "bash" and os.access(parts[0], os.X_OK):
            return parts[0]
    return "bash"


def _syntax_error(path: str, data: bytes) -> str | None:
    """구문 게이트 1건 — ``.py`` ast · ``.sh``/``.bash`` ``bash -n`` · ``.json`` json. 대상 밖 확장자는 None (Issue999)."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".py":
            import ast
            ast.parse(data, filename=path)
        elif ext == ".json":
            import json
            json.loads(data.decode("utf-8"))
        elif ext in (".sh", ".bash"):
            p = subprocess.run([_shell_interpreter(data), "-n"], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if p.returncode != 0:
                return p.stderr.decode(errors="replace").strip() or "bash -n 실패"
    except (SyntaxError, ValueError) as exc:   # UnicodeDecodeError·JSONDecodeError 는 ValueError
        return f"{type(exc).__name__}: {exc}"
    return None


ALLOW_BROKEN_ENV = "ISSUE_TX_ALLOW_BROKEN"


def _allow_broken() -> bool:
    return os.environ.get(ALLOW_BROKEN_ENV, "") == "1"


def _gate_syntax(root: str, pre: str, path: str) -> int | None:
    """임시 인덱스에 조립된 ``path`` blob 의 구문 게이트 — 실패면 rc 2 (Issue999).

    HEAD blob 이 이미 실패해도 조립 blob 이 여전히 깨졌으면 거부한다 — «HEAD 도 실패면 통과» 는 첫 파손(e654c6a5)
    뒤의 모든 커밋을 통과시켜 파손을 영구화했다(Issue1195). 복구 커밋(조립 blob 이 정상)은 HEAD 가 깨져 있어도 통과한다.
    의도적 예외(깨진 픽스처 등)는 ``ISSUE_TX_ALLOW_BROKEN=1`` — 경고를 남기고 통과.
    """
    staged = git("show", f":{path}", cwd=root, check=False)
    if staged.returncode != 0:   # 삭제로 조립됐다 — 검사할 blob 이 없다
        return None
    err = _syntax_error(path, staged.stdout)
    if err is None:
        return None
    if _allow_broken():
        print(f"⚠️ issue-tx commit: {path} — 구문 실패지만 {ALLOW_BROKEN_ENV}=1 이라 통과: {err}", file=sys.stderr)
        return None
    base = git("show", f"{pre}:{path}", cwd=root, check=False)
    already = base.returncode == 0 and _syntax_error(path, base.stdout) is not None
    print(f"❌ issue-tx commit: {path} — 조립한 blob 이 구문 검사 실패(커밋 거부 · HEAD 불변): {err}", file=sys.stderr)
    if already:
        print("   HEAD 의 이 파일도 이미 깨져 있다 — 이 커밋이 고쳐야 한다(복구 hunk 를 함께 고르거나 파일째 커밋)", file=sys.stderr)
    else:
        print("   hunk 선택을 고치거나(짝 hunk 함께) 파일 전체를 일반 경로로 커밋", file=sys.stderr)
    print(f"   의도적 예외만: {ALLOW_BROKEN_ENV}=1", file=sys.stderr)
    return 2


def _stage_hunks(root: str, pre: str, path: str, sel: str):
    """``path`` 의 워킹트리 변경 중 ``sel`` 에 맞는 hunk 만 **임시 인덱스**에 올린다 — 워킹트리 무접촉 (Issue872).

    «HEAD+내 hunk 임시본으로 파일을 바꿨다 복원» 방식은 그 사이 타 세션 Edit 을 지운다. 여기서는 워킹트리를 읽기만 하고
    ``git apply --cached`` 로 임시 인덱스(= ``pre`` 트리)에 패치를 얹는다. -U0 이라 인접 변경도 따로 고를 수 있다.
    고른 hunk 의 머리는 ``_rebase_hunks`` 로 다시 쓴다. 조립 blob 의 구문 게이트는 ``_commit_attempt`` 가 올라간 전 경로에 건다 (Issue999·1195).
    rc: None 성공 · 2 선택 0건·범위 밖·적용 실패.
    """
    r = git("diff", "--no-color", "--no-ext-diff", "-U0", pre, "--", path, cwd=root, check=False)
    diff = r.stdout.decode("utf-8", errors="surrogateescape")
    if not diff.strip():
        print(f"issue-tx commit: {path} 에 HEAD 대비 변경이 없다", file=sys.stderr)
        return 2
    if "GIT binary patch" in diff or "Binary files" in diff:
        print(f"issue-tx commit: {path} 는 이진 파일 — --hunk 불가", file=sys.stderr)
        return 2
    head, hunks = _split_hunks(diff)
    picked = _pick_hunks(hunks, sel)
    if not picked:
        why = "선택에 맞는 hunk 가 없다" if picked is not None else "범위 밖 번호이거나 잘못된 정규식"
        print(f"issue-tx commit: {path} — {why} (hunk {len(hunks)}개, SEL={sel!r})", file=sys.stderr)
        return 2
    patch = (head + "".join(_rebase_hunks(picked))).encode("utf-8", errors="surrogateescape")
    ap = git("apply", "--cached", "--unidiff-zero", "-", cwd=root, check=False, stdin=patch)
    if ap.returncode != 0:
        print(f"issue-tx commit: {path} hunk 적용 실패 — {ap.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return 2
    print(f"hunk: {path} — {len(picked)}/{len(hunks)}개 선택")
    return None


def _commit_attempt(a, root: str, issue_rel: str, paths: list[str], msg: str, env: dict, hunk_sel: dict | None = None):
    """``cmd_commit`` 1회 시도 — rc(int) 또는 ``"moved"``(커밋 직전 HEAD 이동 · 아무것도 쓰지 않았다)."""
    # git-dir 단위 직렬화 (Issue1323) — 아래 «커밋 구간» 이 끝날 때까지 쥔다. ``pre`` 읽기 전에 잡아야 줄 서 있던 사이
    #   남이 커밋해도 새 HEAD 를 ``pre`` 로 읽어 «moved» 재시도를 소모하지 않는다
    clock = _acquire_commit_lock(root)
    pre = git("rev-parse", "HEAD", cwd=root).stdout.decode().strip()
    old_head = {p: _tree_entry(root, pre, p) for p in paths}

    tmpdir = tempfile.mkdtemp(prefix="issue-tx-commit.")
    deferred: str | None = None      # 커밋이 성립했을 때만 채운다 — 공유 인덱스 동기 뒤에 돌릴 post-commit 훅
    try:
        with _index_file(os.path.join(tmpdir, "index")):
            git("read-tree", pre, cwd=root)
            for p in paths:
                if p == issue_rel:
                    rc = _stage_selective(a.file, _issue_set(a.issues or "", read_lines(a.file),
                                                              blob_lines(pre, issue_rel, root)), a.meta, pre,
                                         frozenset(a.section))   # 임시 인덱스와 같은 바닥
                    if rc:
                        return rc
                elif hunk_sel and p in hunk_sel:
                    rc = _stage_hunks(root, pre, p, hunk_sel[p])
                    if rc:
                        return rc
                else:
                    git("add", "-A", "--", p, cwd=root)
            changed = [x for x in git("diff", "--cached", "--name-only", cwd=root)
                       .stdout.decode().splitlines() if x]
            extra = sorted(set(changed) - set(paths))
            if extra:   # 임시 인덱스는 HEAD 에서 출발했으므로 구조적으로 0 이어야 한다
                print(f"issue-tx commit: 사후 검증 실패 — 지정 밖 경로가 올랐다: {extra}", file=sys.stderr)
                return 3
            if not changed:
                print("issue-tx commit: 지정 경로에 커밋할 변경이 없다", file=sys.stderr)
                return 1
            # 구문 게이트 — hunk 조립분뿐 아니라 파일째·디렉터리 경로도 (Issue1195: 파일째 경로는 게이트가 없었다)
            for gp in changed:
                rc = _gate_syntax(root, pre, gp)
                if rc:
                    return rc
            tree = git("write-tree", cwd=root).stdout.decode().strip()      # 내 커밋을 가려낼 지문
            git_args, post = _defer_post_commit(root, tmpdir)
            crc, moved, cout, cerr = _commit_at(root, pre, msg, {**env, "GIT_INDEX_FILE": os.environ["GIT_INDEX_FILE"]},
                                                tmpdir, git_args)
            _release_commit_lock(clock)      # COMMIT_EDITMSG 를 다 읽었다 — 공유 인덱스 동기·post-commit 은 잠금 밖
            if moved:
                return "moved"
            if crc == 0:
                deferred = post
            sys.stdout.write(cout)
            sys.stderr.write(cerr)
            if crc != 0:
                print("❌ issue-tx commit: 커밋 거부 — HEAD·공유 인덱스 불변", file=sys.stderr)
                return 1

        # ── 여기부터 커밋은 **성립**했다. 이후 실패는 rc 1(커밋 미성립)과 섞이지 않게 rc 4 로 낸다 (Issue766)
        mine, sure = _my_commit(root, pre, tree)
        if mine is None:
            print(f"❌ issue-tx commit: 커밋은 성립했으나 {pre[:8]}..HEAD 계보에서 찾지 못했다 — "
                  "공유 인덱스 동기 생략(git log 로 확인)", file=sys.stderr)
            return 4
        short = git("rev-parse", "--short", mine, cwd=root, check=False).stdout.decode().strip() or mine[:8]
        print(f"committed: {short} ← {', '.join(changed)}", flush=True)   # 뒤이은 stderr 경고보다 먼저 보이게
        if not sure:
            print(f"⚠️ 커밋 해시를 트리로 확정하지 못했다(훅이 인덱스를 고쳤나) — {pre[:8]} 다음 커밋으로 보고", file=sys.stderr)
        unchanged = [p for p in paths if p not in changed]
        if unchanged:
            print(f"변경 없어 제외: {', '.join(unchanged)}")
        # 공유 인덱스 동기 — 아무도 스테이징하지 않은 엔트리만 지금 HEAD 판으로 올린다(``_sync_plan``).
        #   남이 같은 경로를 스테이징해 뒀으면 건드리지 않는다: 그 스테이징분은 남의 것이다.
        wait = _lock_wait()
        try:
            ok, entries, kept, tries, err = _sync_shared_index(root, mine, changed, old_head, wait)
        except (Exception, SystemExit) as exc:  # noqa: BLE001 — 커밋 뒤 오류는 rc 4 로 모은다
            ok, entries, kept, tries, err = False, [(p, _tree_entry(root, "HEAD", p)) for p in changed], [], 0, str(exc)
        for p in kept:
            print(f"⚠️ 공유 인덱스 동기 생략: {p} — 다른 세션이 스테이징해 둔 엔트리가 있다(그대로 둔다)",
                  file=sys.stderr)
        if ok and kept:
            # 커밋은 성립했으나 공유 인덱스에 남의(또는 원인 미상) 엔트리가 남았다 — 0 으로 두면 파이프(`| tail`)에 묻힌다.
            #   마지막 줄에 경로·복구 명령을 다시 낸다 (Issue1024)
            print(f"⚠️ 공유 인덱스 {len(kept)}개 경로가 새 HEAD 와 다르다(rc 5 · 커밋은 성립) — 내 스테이징이 아니면 "
                  f"`git -C {shlex.quote(root)} restore --staged -- {' '.join(shlex.quote(p) for p in kept)}`",
                  file=sys.stderr)
            return 5
        if ok:
            return 0
        print(f"❌ issue-tx commit: 커밋은 성립({short}) · 공유 인덱스 동기 실패 — 시도 {tries}회 · 상한 {wait:g}s",
              file=sys.stderr)
        print(f"   원인: {err}", file=sys.stderr)
        print(f"   동기 못 한 경로 {len(entries)}개 — 공유 인덱스가 옛 blob 을 들고 있다(신규 파일은 삭제 `D` 로 보인다). "
              "그대로 두면 다른 세션의 맨 `git commit` 이 이 커밋을 되돌린다(신규 파일은 지운다)", file=sys.stderr)
        print("   lock 이 풀린 뒤 복구(각 줄 그대로 실행 · --add 는 기존 경로에도 무해):", file=sys.stderr)
        for p, new in entries:
            if new:
                cmd = f"update-index --add --cacheinfo {shlex.quote(f'{new[0]},{new[1]},{p}')}"
            else:
                cmd = f"update-index --force-remove -- {shlex.quote(p)}"
            print(f"    git -C {shlex.quote(root)} {cmd}", file=sys.stderr)
        return 4
    finally:
        _release_commit_lock(clock)     # 커밋 전 조기 반환(rc 1·2·3)·예외 경로의 해제 보장(멱등)
        if deferred:
            _run_post_commit(root, deferred)    # 공유 인덱스 동기(위 return 들) **뒤** — 호출자가 여기서 끊겨도 인덱스는 맞다
        shutil.rmtree(tmpdir, ignore_errors=True)


def cmd_check(a) -> int:
    root = repo_root(a.file)
    r = rel(a.file, root)
    base = blob_lines("HEAD", r, root)
    idx = blob_lines("", r, root)      # `git show :path` = 인덱스
    if base is None or idx is None:
        raise SystemExit(f"issue-tx: HEAD 또는 인덱스에 {r} 가 없다")
    allow = _issue_set(a.issues, read_lines(a.file), base)
    hit = touched(base, idx)
    extra = {o for o in hit if not ((o in allow) if o is not None else a.meta)}
    if not extra:
        print(f"OK: 스테이징된 {r} 변경은 {fmt_set(allow)}" + (" +meta" if a.meta else "") + " 범위 안이다")
        return 0
    shown = ", ".join("meta(이슈 블록 밖)" if o is None else fmt_key(o) for o in sorted(extra, key=sort_key))
    print(f"FAIL: 내 범위 밖 변경이 스테이징돼 있다 → {shown}", file=sys.stderr)
    print(f"      되돌리기: git restore --staged {r} 후 `issue-tx.py stage --issues {a.issues}`", file=sys.stderr)
    return 1


def _precommit_syntax(root: str) -> int:
    """스테이징된 추가·수정 파일 중 .py·.sh·.json 의 구문 실패를 막는다 (Issue1195). 훅 안에서는 GIT_INDEX_FILE 을 따른다.

    rc: 0 통과 · 1 거부. 도구 자체 오류는 경고 후 0. 우회: ``ISSUE_TX_ALLOW_BROKEN=1``(경고 동반).
    """
    try:
        names = [x for x in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z", cwd=root,
                                check=False).stdout.decode("utf-8", errors="surrogateescape").split("\0") if x]
        bad = []
        for n in names:
            if os.path.splitext(n)[1].lower() not in (".py", ".json", ".sh", ".bash"):
                continue
            blob = git("show", f":{n}", cwd=root, check=False)
            if blob.returncode != 0:
                continue
            err = _syntax_error(n, blob.stdout)
            if err:
                bad.append((n, err))
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        print(f"⚠️ [issue-tx precommit] 구문 검사 생략 — 판정 불가: {exc}", file=sys.stderr)
        return 0
    if not bad:
        return 0
    if _allow_broken():
        for n, err in bad:
            print(f"⚠️ [issue-tx precommit] {n} — 구문 실패지만 {ALLOW_BROKEN_ENV}=1 이라 통과: {err}", file=sys.stderr)
        return 0
    print("❌ [issue-tx] 스테이징된 파일의 구문 검사 실패 — 커밋 거부 (Issue1195)", file=sys.stderr)
    for n, err in bad:
        print(f"   · {n}: {err}", file=sys.stderr)
    print("   원인 후보: hunk 를 손으로 조립해 임시 인덱스에 올렸다(짝 hunk 누락) — `issue-tx commit --hunk` 를 쓴다", file=sys.stderr)
    print(f"   우회(의도적 예외만): {ALLOW_BROKEN_ENV}=1 git commit …", file=sys.stderr)
    return 1


def cmd_precommit(a) -> int:
    """커밋 시점 게이트 — 낡은 blob 차단 (Issue752). pre-commit 훅이 부른다.

    `check` 는 «커밋 직전» 에 돌려야 유효한데, 스테이징과 커밋 사이에 HEAD 가 움직이면
    (거부·재시도·지연) 그 보장이 사라진다. 커밋 순간에 도는 것은 훅뿐이라 여기 둔다.
    구문 게이트(Issue1195) — 스테이징된 .py·.sh·.json blob 이 깨졌으면 거부한다. issue-tx 를 거치지 않은 맨 ``git commit``·
    수동 임시 인덱스 커밋(e654c6a5)도 막는 유일한 자리다.
    rc: 0 통과 · 1 낡은 blob·구문 실패. 도구 자체 오류는 경고 후 0 — 게이트 고장이 모든 커밋을 막으면 안 된다.
    """
    try:
        root = repo_root(a.file)
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        print(f"⚠️ [issue-tx precommit] 판정 불가 — 검사 생략: {exc}", file=sys.stderr)
        return 0
    rc = _precommit_syntax(root)
    if rc:
        return rc
    try:
        r = rel(a.file, root)
        head = blob_lines("HEAD", r, root)
        idx = blob_lines("", r, root)       # 훅 안에서는 GIT_INDEX_FILE(임시 인덱스 포함)을 따른다
        if head is None or idx is None or head == idx:
            return 0                         # 신규·미추적·미스테이징 — 대상 아님
        bad = stale_reverts(head, idx, read_lines(a.file))
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        print(f"⚠️ [issue-tx precommit] 판정 불가 — 검사 생략: {exc}", file=sys.stderr)
        return 0
    if not bad:
        return 0
    print(f"❌ [issue-tx] 스테이징된 {r} 가 지금 HEAD 기준이 아니다 — 커밋 거부 (Issue752)", file=sys.stderr)
    for b in bad:
        print(f"   · {b}", file=sys.stderr)
    print("   원인: 스테이징 뒤 다른 세션이 이 파일을 커밋했다. 이대로 커밋하면 그 커밋분이 되돌려진다", file=sys.stderr)
    print(f"   해소: git restore --staged {r} → issue-tx.py stage --issues <내 이슈> 재실행 → 커밋", file=sys.stderr)
    print("   우회: SKIP_ISSUE_TX_PRECOMMIT=1 git commit …  (의도적 예외만)", file=sys.stderr)
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(prog="issue-tx.py", description="Issue.md 동시편집 트랜잭션 도구 (Issue664)")
    ap.add_argument("--file", default="Issue.md",
                    help="대상 파일 — `Request.md`(업무 접수대장)면 블록 접두가 `Req` 다 (Issue1096_2)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("alloc", help="이슈 번호를 원자적으로 발급하고 HWM 을 즉시 올린다")
    p.add_argument("--count", type=int, default=None, help="발급 개수(기본 1) — --title 과 배타")
    p.add_argument("--title", default=None,
                   help="주면 같은 잠금 안에서 `## <접두><N>: <제목> (등록: …)` + `* 목적: (작성 중)` 블록까지 삽입 (Issue1110_1)")
    p.add_argument("--section", default=None, help="--title 의 삽입 섹션 — 헤더 부분일치(기본 Issue.md 📙 · Request.md 📥)")
    p.add_argument("--source", default=None, help="--title 블록 헤더의 출처")
    p.add_argument("--as-system", dest="as_system", default=None, metavar="사유",
                   help="Issue.md 제목이 업무형으로 판정돼 차단(rc 6)될 때, 시스템 변경이 맞다는 사유 — 헤더 `경계:` 에 남는다 (Issue1390)")
    p.set_defaults(fn=cmd_alloc)

    p = sub.add_parser("bounds", help="이슈 블록의 행 구간을 낸다 (섹션 헤더 보존)")
    p.add_argument("issue", type=_issue_arg)
    p.add_argument("--show", action="store_true")
    p.set_defaults(fn=cmd_bounds)

    p = sub.add_parser("find", help="키워드가 든 이슈만 한 줄씩 — Issue<N> [섹션] 제목 (적중 수) (Issue779_6)")
    p.add_argument("pattern")
    p.add_argument("--old", action="store_true", help="issue_OLD.md 도 찾는다")
    p.add_argument("--old-file", default=None)
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(fn=cmd_find)

    p = sub.add_parser("show", help="이슈 블록 전문 — Issue.md 에 없으면 issue_OLD.md (Issue779_6)")
    p.add_argument("issue", type=_issue_arg)
    p.add_argument("--old-file", default=None)
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("archive", help="완료 섹션(✅·🏁)의 최근 K건만 남기고 issue_OLD.md 로 옮긴다 (Issue779_6)")
    p.add_argument("--keep", type=int, default=10)
    p.add_argument("--section", default=None, help="완료 섹션명 부분일치 — 판정 밖 이름의 대장용 (Issue1228)")
    p.add_argument("--skip-dup", action="store_true", help="번호 중복 블록은 남기고 나머지를 옮긴다 (Issue1228)")
    p.add_argument("--min-age", type=int, default=7, help="완료(없으면 등록) 뒤 이 일수를 넘긴 것만 옮긴다")
    p.add_argument("--today", default=None, help="기준일 YYYY-MM-DD (테스트용, 기본 오늘)")
    p.add_argument("--old-file", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_archive)

    p = sub.add_parser("move", help="이슈 블록을 다른 섹션으로 옮긴다")
    p.add_argument("issue", type=_block_issue_arg)
    p.add_argument("--to", required=True, help="대상 섹션명 부분일치 (ex: ✅ 완료)")
    p.set_defaults(fn=cmd_move)

    p = sub.add_parser("stage", help="내 이슈 블록만 인덱스에 올린다")
    p.add_argument("--issues", required=True, type=_issues_arg)
    p.add_argument("--meta", action="store_true", help="이슈 블록 밖 변경도 함께 올린다")
    p.set_defaults(fn=cmd_stage)

    p = sub.add_parser("check", help="스테이징된 변경이 내 범위 안인지 판정한다")
    p.add_argument("--issues", required=True, type=_issues_arg)
    p.add_argument("--meta", action="store_true")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("commit", help="지정 경로만 임시 인덱스로 커밋 — 공유 인덱스의 타 세션 스테이징분 무접촉 (Issue754)")
    p.add_argument("paths", nargs="*", help="커밋할 경로. Issue.md 는 --issues 필수(--issues 만 주면 Issue.md 블록만)")
    p.add_argument("-m", dest="message", default=None, help="커밋 메시지")
    p.add_argument("-F", dest="msgfile", default=None, help="커밋 메시지 파일")
    p.add_argument("--issues", default=None, type=_issues_arg, help="Issue.md 에서 올릴 내 이슈 번호(쉼표) — 지정 시 Issue.md 자동 포함")
    p.add_argument("--meta", action="store_true", help="Issue.md 이슈 블록 밖 변경도 함께")
    p.add_argument("--section", action="append", default=[], metavar="NAME",
                   help="Issue.md 의 최상위 `# NAME` 섹션 구간 변경만 함께(반복 가능, 헤더 줄 제외). 이름은 정확히 1개여야 하며 "
                        "--meta 와 배타 (Issue981)")
    p.add_argument("--hunk", nargs=2, action="append", default=[], metavar=("PATH", "SEL"),
                   help="PATH 의 변경 중 SEL 에 맞는 hunk 만 커밋(반복 가능, 경로 자동 포함). SEL = 번호 목록 `1,3`(1부터, "
                        "`git diff -U0 HEAD` 순서) 또는 hunk 의 +/- 줄에 맞는 정규식. 워킹트리는 건드리지 않는다 (Issue872)")
    p.set_defaults(fn=cmd_commit)

    p = sub.add_parser("precommit", help="커밋 시점 게이트 — 스테이징 뒤 HEAD 가 움직인 낡은 blob 차단 (Issue752)")
    p.set_defaults(fn=cmd_precommit)

    a = ap.parse_args()
    set_ledger(a.file)
    if not os.path.exists(a.file):
        print(f"issue-tx: {a.file} 없음", file=sys.stderr)
        return 2
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
