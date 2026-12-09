#!/usr/bin/env python3
"""fbot-registry-health.py — 핀봇 원장(registry.db) 무결성 감시 (prj3#Issue1175)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

왜 있나 — 2026-10-26 00:32 원장이 끊긴 채(헤더 12951쪽 · 파일 12950쪽, 마지막 페이지 쓰기 유실) 22시간 동안 아무도 몰랐다.
  tick 은 `enqueue 실패 rc=1` 을 로그에만 남기고 계속 돌았고(fail-soft), 사람은 조직이 서고 나서야 알았다.
  감시 자체가 없던 것이 2차 결함이다. 이 도구는 tick 이 매번 부르는 값싼 검사(수 초)다.

검사 3종 (순서대로, 하나라도 걸리면 손상):
  ① 부재 — 파일이 없다. 조용한 «봇 0기» 와 «원장 없음» 은 다른 사실이다(prj3#Issue519 와 같은 이유)
  ② 헤더 대 크기 — 헤더가 말하는 페이지 수 × 페이지 크기 > 파일 크기. **이번 사고의 지문**이다. sqlite 를 열지 않고 첫 100바이트만
     읽으므로 열기조차 실패하는 상태에서도 사유를 말할 수 있다. 헤더는 `version-valid-for == change counter` 일 때만 믿는다
  ③ quick_check — 페이지 내용 손상. 열기 자체가 실패해도 손상이다

사용: fbot-registry-health.py check [--db PATH] [--alert] [--json]
  rc 0 건강 · 1 손상(사유 stdout) · 2 사용 오류
  --alert  손상이면 aoa-mq alert 1회. **같은 증상은 24시간 안에 다시 올리지 않는다**(tick 이 30분마다 부른다 — 하루 48통 금지)
           증상이 달라지면(예: 헤더 지문 → quick_check 실패) 새로 올린다. 마커 `data/fbot/.registry-health-alert`
env: AOA_MEMORY_DIR(원장 위치) · FBOT_MQ_ENQUEUE(알림 helper — 시험용) · FBOT_REGISTRY_HEALTH_MARKER(마커 — 시험용)
"""
import argparse
import importlib.util
import hashlib
import json
import os
import sqlite3
import struct
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
DEFAULT_MARKER = os.path.join(HOME, ".claude", "data", "fbot", ".registry-health-alert")
DEFAULT_ENQUEUE = os.path.join(HOME, ".claude", "mcp", "aoa-mq", "aoa-mq-enqueue.sh")
ALERT_WINDOW_SECS = 24 * 3600
SQLITE_MAGIC = b"SQLite format 3\x00"


def _aoa_dir_mod():
    """원장 디렉토리 판정 단일 지점(hooks/lib/fbot-aoa-dir.py, prj3#Issue1187·1198)."""
    sp = importlib.util.spec_from_file_location(
        "fbot_aoa_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-aoa-dir.py"))
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    return m


def default_db() -> str:
    """검사 후보 — 검증 없음. 이 도구는 손상된 원장도 **열어서 진단**해야 하므로 후보를 먼저 파일 수준으로 검사하고(`inspect`),
    판정(스텁·env 누락)은 `cmd_check` 가 그 뒤에 한다."""
    return os.path.join(_aoa_dir_mod().candidate_dir(), "registry.db")


def header_problem(path: str) -> str:
    """② 헤더 대 크기 — sqlite 를 열지 않는다. 문제 없으면 빈 문자열."""
    size = os.path.getsize(path)
    if size == 0:
        return ""        # 갓 만든 빈 파일 — 스키마가 없는 것은 ③ 이 아니라 호출자(init_stores)의 소관이다
    with open(path, "rb") as fh:
        head = fh.read(100)
    if len(head) < 100 or head[:16] != SQLITE_MAGIC:
        return "헤더가 SQLite 형식이 아니다(%d바이트)" % size
    page_size = struct.unpack(">H", head[16:18])[0]
    page_size = 65536 if page_size == 1 else page_size
    change_counter = struct.unpack(">I", head[24:28])[0]
    header_pages = struct.unpack(">I", head[28:32])[0]
    valid_for = struct.unpack(">I", head[92:96])[0]
    if header_pages and valid_for == change_counter:
        want = header_pages * page_size
        if size < want:
            return ("헤더는 %d 페이지(%d바이트)인데 파일은 %d 페이지(%d바이트) — 마지막 페이지 %d쪽 유실"
                    % (header_pages, want, size // page_size, size, header_pages - size // page_size))
    return ""


def quick_check_problem(path: str) -> str:
    """③ quick_check — 열기 실패도 손상이다. 읽기 연결이지만 `-readonly` 는 쓰지 않는다
    (WAL 인데 -shm 이 없는 순간 readonly 로 열면 정상 원장도 «unable to open» 이 된다 — fbot-checkin.sh 실측)."""
    try:
        con = sqlite3.connect(path, timeout=10)
        try:
            rows = [r[0] for r in con.execute("PRAGMA quick_check(5)").fetchall()]
        finally:
            con.close()
    except sqlite3.Error as ex:
        return "열기·검사 실패 — %s" % ex
    return "" if rows == ["ok"] else "quick_check: %s" % "; ".join(rows)


def inspect(path: str) -> list:
    if not os.path.exists(path):
        return ["원장 파일 없음: %s" % path]
    problems = []
    try:
        hp = header_problem(path)
    except OSError as ex:
        hp = "헤더 읽기 실패 — %s" % ex
    if hp:
        problems.append(hp)
    qp = quick_check_problem(path)
    if qp:
        problems.append(qp)
    return problems


def signature(problems: list) -> str:
    """증상 지문 — 사유 문장에서 숫자·경로의 변동을 걷어 «같은 증상» 을 같게 센다."""
    kinds = []
    for p in problems:
        if p.startswith("원장 파일 없음"):
            kinds.append("missing")
        elif p.startswith("원장 경로 판정 실패"):
            kinds.append("path")
        elif "유실" in p or "헤더" in p:
            kinds.append("header")
        else:
            kinds.append("check")
    return hashlib.sha1(",".join(kinds).encode()).hexdigest()[:12]


def alert(problems: list, db: str) -> bool:
    """mq alert 1회 — 같은 지문이 윈도 안에 있었으면 올리지 않는다. 올렸으면 True."""
    marker = os.environ.get("FBOT_REGISTRY_HEALTH_MARKER") or DEFAULT_MARKER
    sig = signature(problems)
    now = int(time.time())
    try:
        last = json.load(open(marker, encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    if last.get("sig") == sig and now - int(last.get("at", 0)) < ALERT_WINDOW_SECS:
        return False
    helper = os.environ.get("FBOT_MQ_ENQUEUE") or DEFAULT_ENQUEUE
    msg = ("[원장 손상] 핀봇 원장 %s 이상 — %s. 배분·결속·sweep·기상이 정지한다. "
           "복구: prj3#Issue1175 (sqlite3 .recover 사본 → 교체, 손상본 보존)" % (db, " / ".join(problems)))
    r = subprocess.run([helper, "--message", msg, "--alert", "--source", "fbot-registry-health"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("⚠️ 경보 등록 실패 rc=%d — %s" % (r.returncode, (r.stderr or r.stdout).strip()), file=sys.stderr)
        return False         # 마커를 쓰지 않는다 — 다음 tick 이 다시 시도한다
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    with open(marker, "w", encoding="utf-8") as fh:
        json.dump({"sig": sig, "at": now, "problems": problems}, fh, ensure_ascii=False)
    return True


def cmd_check(args) -> int:
    db = args.db or default_db()
    problems = inspect(db)
    if not problems and not args.db:
        # Issue1198 — 파일은 멀쩡한데 «엉뚱한 파일» 일 수 있다: env 를 못 받은 launchd 가 4KB 스텁을 정상으로 감시하던 침묵 실패.
        #   손상 진단(위)이 먼저고, 깨끗할 때만 판정한다 — 손상된 실원장이 «스텁» 으로 오인되지 않게.
        m = _aoa_dir_mod()
        try:
            m.resolve_aoa_dir()
        except m.AoaDirError as ex:
            problems.append("원장 경로 판정 실패: %s" % ex)
    alerted = alert(problems, db) if (problems and args.alert) else False
    if args.json:
        print(json.dumps({"ok": not problems, "db": db, "problems": problems, "alerted": alerted}, ensure_ascii=False))
    elif problems:
        for p in problems:
            print("❌ 원장 손상 — %s" % p)
        if alerted:
            print("📣 mq alert 등록")
    return 1 if problems else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="핀봇 원장 무결성 감시 (prj3#Issue1175)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("check", help="원장 검사 — 손상이면 rc 1")
    sp.add_argument("--db", default=None, help="검사할 원장 (기본 $AOA_MEMORY_DIR/registry.db)")
    sp.add_argument("--alert", action="store_true", help="손상이면 mq alert 1회(같은 증상 24시간 중복 억제)")
    sp.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    return cmd_check(args)


if __name__ == "__main__":
    sys.exit(main())
