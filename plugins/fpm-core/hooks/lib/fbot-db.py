#!/usr/bin/env python3
"""fbot-db.py — 원장(registry.db) 접속·삼킴 기록의 단일 지점 (prj3#Issue1188)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

접속 설정이 store·fbot-state·fbot-lead·fbot-hr-gate·fbot-inbox 에 복제돼 있어 한쪽만 갱신돼 갈라졌다
(Issue1175: `checkpoint_fullfsync` 를 3곳에 같은 문구로 걸어야 했다). 이 모듈이 그 줄을 소유한다.

* `connect(path)`        — WAL · busy_timeout · foreign_keys · checkpoint_fullfsync · Row · autocommit(isolation_level=None)
* `immediate(con)`       — `BEGIN IMMEDIATE … COMMIT/ROLLBACK` 컨텍스트 (예외면 롤백 후 재전파)
* `rollback(con, where)` — 롤백 실패를 삼키지 않고 `swallowed` 로 남긴다
* `swallowed(where, exc)`— best-effort 로 넘기는 실패의 **기록** — 조용히 사라지는 침묵 실패를 없앤다
* 셸은 `sqlite3 -init hooks/lib/fbot-db.init` 로 같은 PRAGMA 줄을 읽는다(복제 없음)

공통 import: `importlib.util.spec_from_file_location("fbot_db", ".../lib/fbot-db.py")` (하이픈 파일명 관행).
"""
import contextlib
import os
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
INIT_FILE = os.path.join(HERE, "fbot-db.init")
BUSY_MS = 5000
SWALLOW_LOG_MAX = 1_000_000          # 이 크기를 넘으면 뒤쪽 200줄만 남기고 줄인다
SWALLOW_LOG_KEEP = 200


def init_statements() -> list:
    """`fbot-db.init` 의 PRAGMA 문들 — 셸(sqlite3 -init)과 파이썬이 같은 파일을 읽는다."""
    out = []
    with open(INIT_FILE, encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s and not s.startswith("--"):
                out.append(s.rstrip(";"))
    return out


def apply_pragmas(con: sqlite3.Connection, busy_ms=None) -> None:
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=%d" % int(BUSY_MS if busy_ms is None else busy_ms))
    for stmt in init_statements():
        con.execute(stmt)


def connect(path: str, *, busy_ms=None, readonly: bool = False, row_factory=sqlite3.Row,
            autocommit: bool = True) -> sqlite3.Connection:
    """원장 커넥션. 다중 프로세스 동시 접근이 전제다.

    readonly — `mode=ro` 로 열어 쓰기를 막는다(WAL 모드 DB 는 `-shm` 이 없는 순간 readonly 가 실패할 수 있다 — 호출자가 정한다).
    busy_ms  — 잠금 대기(ms). 미지정이면 `BUSY_MS`. 시험이 진짜 잠금을 짧게 재현할 때만 준다.
    autocommit — True(기본)면 `isolation_level=None` — 트랜잭션은 호출자가 `BEGIN IMMEDIATE`/`immediate` 로 명시한다.
                 False 는 파이썬 암묵 트랜잭션(DML 시 자동 BEGIN, `commit()` 으로 확정)에 기대는 옛 코드 전용."""
    timeout = 10 if busy_ms is None else busy_ms / 1000
    if readonly:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)
        con.execute("PRAGMA busy_timeout=%d" % int(BUSY_MS if busy_ms is None else busy_ms))
    else:
        con = sqlite3.connect(path, timeout=timeout, **({"isolation_level": None} if autocommit else {}))
        apply_pragmas(con, busy_ms)
    if row_factory is not None:
        con.row_factory = row_factory
    return con


@contextlib.contextmanager
def immediate(con: sqlite3.Connection, where: str = "immediate"):
    """쓰기 트랜잭션 — 판정과 쓰기 사이의 경합을 BEGIN IMMEDIATE 로 막는다. 예외면 롤백하고 다시 던진다."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        rollback(con, where)
        raise
    else:
        con.execute("COMMIT")


def rollback(con: sqlite3.Connection, where: str = "rollback") -> None:
    """ROLLBACK — 이미 트랜잭션이 없으면 sqlite 가 오류를 내므로(무해) 그것만 조용히 넘기고 나머지는 기록한다."""
    try:
        con.execute("ROLLBACK")
    except sqlite3.OperationalError as e:
        if "no transaction is active" not in str(e):
            swallowed(where + ":rollback", e)
    except sqlite3.Error as e:
        swallowed(where + ":rollback", e)


def swallow_log_path() -> str:
    return os.environ.get("FBOT_SWALLOW_LOG") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "data", "fbot", "logs",
                                                             "swallowed.log")


def swallowed(where: str, exc=None) -> None:
    """best-effort 로 넘긴 실패를 **기록**한다 — `except: pass` 를 대체한다 (prj3#Issue1188).

    로그 한 줄(`ts \\t where \\t 예외형: 메시지`) + stderr 한 줄. 호출자는 계속 진행한다(부가 기능 실패가 본 작업을 막지 않는다).
    ⚠️ 이 함수 자신은 절대 던지지 않는다 — 기록 실패는 더 올릴 곳이 없다."""
    kind = type(exc).__name__ if exc is not None else "-"
    msg = " ".join(str(exc).split())[:300] if exc is not None else ""
    line = "%s\t%s\t%s: %s" % (time.strftime("%Y-%m-%dT%H:%M:%S"), where, kind, msg)
    try:
        sys.stderr.write("⚠️ fbot 실패 삼킴 — %s\n" % line.split("\t", 1)[1].replace("\t", " · "))
    except (OSError, ValueError):   # swallow-ok: 로그 장치 자체의 실패는 더 올릴 곳이 없다
        pass
    try:
        path = swallow_log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > SWALLOW_LOG_MAX:
            with open(path, encoding="utf-8", errors="replace") as fh:
                tail = fh.readlines()[-SWALLOW_LOG_KEEP:]
            with open(path, "w", encoding="utf-8") as fh:
                fh.writelines(tail)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:   # swallow-ok: 로그 장치 자체의 실패는 더 올릴 곳이 없다
        pass
