#!/usr/bin/env python3
"""aoa-mq-judge.py — «사람 결정 대기» 판정 함수 (prj3#Issue1322_2)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «판정 함수»

왜: 세션 주입·digest·prj1 hub 가 «결정 대기» 를 각자 세어 숫자가 갈렸다(waiting 포함 여부·due 판정). 이 파일이 정의 한 곳이다.
  «사람 결정 대기» = **due 인** `[컨펌]`·`[사람]`·needs_human 보유 항목. waiting(event·time)·pending(미래)·in_progress·done_unacked 는 세지 않는다.

사용법
  aoa-mq-judge.py waiting-human [--json] [--now <ISO>]    큐 폴더는 AOA_MQ_DIR (기본 ~/.claude/data/aoa/mq)
  aoa-mq-judge.py auto-closed [--json] [--days N]          bind 채널이 자동 정리한 항목(queue_done · acked_by auto:source-closed)

JSON 출력은 **계약**이다(prj1#Issue738 이 소비 — 필드명 변경은 그쪽과 합의): 06-event-lifecycle.md «판정 함수» 참조.
읽기 전용 — 큐를 고치지 않는다.
"""
import argparse
import datetime
import json
import os
import sys
from pathlib import Path


def mq_dir() -> Path:
    return Path(os.environ.get("AOA_MQ_DIR") or (Path.home() / ".claude" / "data" / "aoa" / "mq"))


def parse_ts(v):
    """로컬 표기 ISO(날짜만=09:00 · 분 단위=:00 보정). 해석 불가는 None."""
    t = str(v if v is not None else "")[:19]
    if len(t) == 10:
        t += "T09:00:00"
    elif len(t) == 16:
        t += ":00"
    try:
        return datetime.datetime.strptime(t, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def effective_wait_on(item) -> list:
    """`wait_on` 배열, 없으면 옛 `wait_for: mq:<id>` 를 `mq.closed:<id>` 로 읽는다(읽기 호환)."""
    w = item.get("wait_on")
    if isinstance(w, list) and w:
        return [{k: x[k] for k in ("topic", "key") if k in x} for x in w if isinstance(x, dict) and x.get("topic")]
    wf = item.get("wait_for")
    if isinstance(wf, str) and wf.startswith("mq:") and len(wf) > 3:
        return [{"topic": "mq.closed", "key": wf[3:]}]
    return []


def kinds_of(item) -> list:
    msg = str(item.get("message") or "")
    nh = item.get("needs_human")
    out = []
    if "[컨펌]" in msg:
        out.append("confirm")
    if "[사람]" in msg:
        out.append("human")
    if (isinstance(nh, list) and nh) or (isinstance(nh, str) and nh):
        out.append("needs_human")
    return out


def state_of(item, now) -> str:
    st = str(item.get("status") or "")
    if st == "waiting":
        return "waiting"
    if st == "in_progress":
        return "in_progress"
    if st == "done_unacked":
        return "done_unacked"
    due = parse_ts(item.get("due_ts"))
    if st == "due" or (st == "pending" and (due is None or due <= now)):
        return "due"
    return "pending"          # 미래 예약 · watching 등 — 아직 사람 차례가 아니다


def waiting_human(qdir: Path, now=None) -> dict:
    now = now or datetime.datetime.now()
    by = {"due": 0, "waiting_event": 0, "waiting_time": 0, "pending": 0, "in_progress": 0, "done_unacked": 0}
    items, human = [], 0
    for f in sorted(qdir.glob("*.json")) if qdir.is_dir() else []:
        try:
            it = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(it, dict):
            continue
        s = state_of(it, now)
        wo = effective_wait_on(it)
        wk = None
        if s == "waiting":
            wk = "event" if wo else "time"
            by["waiting_" + wk] += 1
        else:
            by[s] += 1
        kinds = kinds_of(it)
        if s == "due" and kinds:
            human += 1
        created = parse_ts(it.get("created_ts"))
        items.append({"id": it.get("id") or f.stem, "state": s, "wait_kind": wk, "kinds": kinds,
                      "anchor": it.get("anchor"), "wait_on": wo,
                      "age_h": round((now - created).total_seconds() / 3600, 1) if created else None,
                      "ask_count": int(it.get("ask_count") or 0),
                      "message": " ".join(str(it.get("message") or "").split())[:120]})
    return {"human_waiting": human, "by_state": by, "items": items}


def auto_closed(ddir: Path, days: int, now=None) -> list:
    now = now or datetime.datetime.now()
    out = []
    for f in sorted(ddir.glob("*.json")) if ddir.is_dir() else []:
        try:
            it = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(it, dict) or it.get("acked_by") != "auto:source-closed":
            continue
        t = parse_ts(it.get("ack_ts"))
        if days and t and (now - t).total_seconds() > days * 86400:
            continue
        out.append({"id": it.get("id") or f.stem, "status": it.get("status"), "anchor": it.get("anchor"),
                    "ack_ts": it.get("ack_ts"), "note": it.get("ack_note"),
                    "message": " ".join(str(it.get("message") or "").split())[:120]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aoa-mq-judge.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("waiting-human")
    p.add_argument("--json", action="store_true")
    p.add_argument("--now", help="판정 기준 시각(ISO) — 테스트용")
    p = sub.add_parser("auto-closed")
    p.add_argument("--json", action="store_true")
    p.add_argument("--days", type=int, default=7)
    a = ap.parse_args(argv)
    mq = mq_dir()
    if a.cmd == "waiting-human":
        now = parse_ts(a.now) if a.now else None
        res = waiting_human(mq / "queue", now)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            b = res["by_state"]
            print(f"사람 결정 대기 {res['human_waiting']}건 (due {b['due']} · 대기 event {b['waiting_event']} / time {b['waiting_time']}"
                  f" · pending {b['pending']} · 진행 {b['in_progress']} · 확인대기 {b['done_unacked']})")
        return 0
    rows = auto_closed(mq / "queue_done", a.days)
    if a.json:
        print(json.dumps({"count": len(rows), "items": rows}, ensure_ascii=False, indent=2))
    else:
        print(f"자동 정리 {len(rows)}건 (최근 {a.days}일)")
        for r in rows:
            print(f"  {r['id']}  {r['status']}  {r.get('anchor') or '-'}  {r.get('note') or ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
