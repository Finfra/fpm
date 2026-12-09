#!/usr/bin/env python3
# test_mq_judge_issue738_1.py — /fbot-map 결정 집계·/mq 대기 사유를 prj3 판정 JSON 으로 (Issue738_1)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 판정 정본은 prj3 `mcp/aoa-mq/aoa-mq-judge.py`(prj3#Issue1322_2) —
#   hub 는 «결정 대기» 를 다시 짜지 않고 `waiting-human --json`·`auto-closed --json` 만 읽는다.
# 왜: /fbot-map 결정 수가 queue/ 의 [컨펌] 전체(waiting 포함)라 «나래 17» 이 이슈를 지워도 줄지 않았다(2026-11-07).
#   사람 차례(due)만 «결정», 무엇을 기다리는지(wait_on)·왜 자동으로 닫혔는지(auto:source-closed)는 화면에 보이게 한다.
#
# 픽스처 queue/ 만 쓴다 — 실큐 무접촉(AOA_MQ_DIR 임시 폴더).
# 실행: python3 plugins/fpm-core/services/hub/test_mq_judge_issue738_1.py
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mq  # noqa: E402
import server  # noqa: E402

PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ok   {name}")
    else:
        FAIL += 1; print(f"  FAIL {name}")


FULL = {"nodes": [{"bot_id": "narae", "title": "나래(총괄핀봇)", "role": "chief", "state": "working", "core": True},
                  {"bot_id": "lead-cg", "title": "cg 팀장핀봇", "role": "lead", "state": "checkout"}], "edges": []}

NOW = "2026-11-08T12:00:00"
QUEUE = [
    {"id": "m-due1", "status": "due", "source": "narae@___common", "message": "[컨펌] [H:배포] 출고할지",
     "anchor": "prj1#Req1", "created_ts": "2026-11-07T09:00:00", "due_ts": "2026-11-07T09:00:00"},
    {"id": "m-due2", "status": "due", "source": "narae@___common", "message": "[컨펌] [H:공개] 재발행",
     "created_ts": "2026-11-07T10:00:00", "due_ts": "2026-11-07T10:00:00"},
    {"id": "m-wev", "status": "waiting", "source": "narae@___common", "message": "[컨펌] [H:비용] 이슈 종결 기다림",
     "anchor": "prj1#Issue5", "wait_on": [{"topic": "issue.closed", "key": "prj1#Issue5"}], "wait_from": "due",
     "created_ts": "2026-11-07T11:00:00", "recheck_ts": "2026-11-20T09:00:00"},
    {"id": "m-wtm", "status": "waiting", "source": "narae@___common", "message": "[컨펌] [H:계정] 내일 다시",
     "wait_from": "due", "created_ts": "2026-11-07T12:00:00", "recheck_ts": "2026-11-09T09:00:00"},
    {"id": "m-other", "status": "due", "source": "lead-cg@___cg", "message": "[컨펌] [H:브랜드] 아이콘",
     "created_ts": "2026-11-07T13:00:00", "due_ts": "2026-11-07T13:00:00"},
    {"id": "m-prog", "status": "in_progress", "source": "narae@___common", "message": "[컨펌] [H:배포] 착수 승인됨",
     "created_ts": "2026-11-07T14:00:00"},
    {"id": "m-plain", "status": "due", "source": "narae@___common", "message": "리마인드 — 결정 아님",
     "created_ts": "2026-11-07T15:00:00", "due_ts": "2026-11-07T15:00:00"},
]
# 판정기 auto-closed 는 실시간 now 기준 --days 7 창으로 거른다 — ack_ts 를 날짜로 박으면 시한폭탄이다(Issue768: 2026.11.08 고정이 9일 뒤 탈락).
_RECENT = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S")
DONE = [
    {"id": "d-auto", "status": "dismissed", "source": "narae@___common", "message": "[컨펌] 옛 결정", "anchor": "prj1#Issue9",
     "acked_by": "auto:source-closed", "ack_ts": _RECENT,
     "ack_note": "auto:source-closed: 원천 prj1#Issue9 이슈 done", "created_ts": "2026-11-01T09:00:00"},
    {"id": "d-human", "status": "confirmed", "source": "narae@___common", "message": "[컨펌] 사람이 답함",
     "acked_by": "human:/mq", "ack_ts": "2026-11-08T01:00:00", "created_ts": "2026-11-01T10:00:00"},
]


def write_fixture(tmp):
    for sub, rows in (("queue", QUEUE), ("queue_done", DONE)):
        os.makedirs(os.path.join(tmp, sub), exist_ok=True)
        for r in rows:
            with open(os.path.join(tmp, sub, r["id"] + ".json"), "w", encoding="utf-8") as fh:
                json.dump(r, fh, ensure_ascii=False)


def t_adapter(tmp):
    print("[① 판정 어댑터 — judge CLI 의 JSON 을 그대로 읽는다]")
    mq._mq_judge_cache.clear()
    j = mq.mq_judge_waiting()
    check("waiting-human JSON 을 읽는다(dict·items)", isinstance(j, dict) and isinstance(j.get("items"), list))
    by = {i["id"]: i for i in (j or {}).get("items", [])}
    check("due [컨펌] = 사람 차례 — m-due1·m-due2·m-other", all(by.get(k, {}).get("state") == "due" for k in ("m-due1", "m-due2", "m-other")))
    check("waiting:event — wait_kind=event · wait_on 보존", by.get("m-wev", {}).get("wait_kind") == "event"
          and by["m-wev"]["wait_on"] == [{"topic": "issue.closed", "key": "prj1#Issue5"}])
    check("waiting:time — wait_kind=time", by.get("m-wtm", {}).get("wait_kind") == "time")
    check("집계 human_waiting = due ∧ 결정류 (m-prog·waiting·평문 제외 → due 4: m-due1·2·other·plain 중 결정류 3)",
          (j or {}).get("human_waiting") == 3)
    a = mq.mq_judge_auto_closed()
    check("auto-closed JSON — 자동 정리 1건(사람이 닫은 건 제외)", isinstance(a, dict) and [x["id"] for x in a.get("items", [])] == ["d-auto"])
    t0 = mq._mq_judge_cache.get(("waiting-human", mq.MQ_DIR))
    j2 = mq.mq_judge_waiting()
    check("짧은 TTL 캐시 — 같은 큐를 연달아 읽어도 CLI 를 다시 띄우지 않는다", t0 is not None and mq._mq_judge_cache.get(("waiting-human", mq.MQ_DIR)) is t0 and j2 is j)


def t_missing():
    print("\n[② 판정 함수가 없으면 — 조용한 0 이 아니라 사유를 낸다]")
    old = os.environ.get("AOA_MQ_JUDGE")
    os.environ["AOA_MQ_JUDGE"] = "/nonexistent/aoa-mq-judge.py"
    try:
        mq._mq_judge_cache.clear()
        check("판정 함수 없음 → None", mq.mq_judge_waiting() is None)
        c = server._mq_collect()
        check("_mq_collect 가 judge_error 를 싣는다(ok 는 그대로 — 큐 수집 자체는 성공)", bool(c.get("judge_error")) and c.get("ok") is True)
        check("판정 없는 항목에는 _judge 가 없다(재구현 금지)", all("_judge" not in it for it in c["items"]))
        d = server._fbot_board_payload(FULL, {}, mq_items=QUEUE, mq_judge=None, now=1000)
        check("판정 없으면 종전 집계로 폴백하고 basis=legacy 로 알린다", d["summary"].get("decision_basis") == "legacy")
    finally:
        if old is None:
            os.environ.pop("AOA_MQ_JUDGE", None)
        else:
            os.environ["AOA_MQ_JUDGE"] = old
        mq._mq_judge_cache.clear()


def t_collect():
    print("\n[③ /mq 수집 — 판정 결과를 항목에 붙인다(원 필드는 그대로)]")
    mq._mq_judge_cache.clear()
    c = server._mq_collect()
    by = {it["id"]: it for it in c["items"]}
    check("judge_error 없음", not c.get("judge_error"))
    check("waiting 항목에 _judge(state·wait_kind·wait_on)", (by["m-wev"].get("_judge") or {}).get("wait_kind") == "event"
          and by["m-wev"]["_judge"]["wait_on"][0]["topic"] == "issue.closed")
    check("due 결정 항목에 _judge.state=due", (by["m-due1"].get("_judge") or {}).get("state") == "due")
    check("원 필드 통과(anchor·wait_on)", by["m-wev"].get("anchor") == "prj1#Issue5" and by["m-wev"].get("wait_on"))
    check("자동 정리된 종결 항목에 _auto_closed 근거 note", "원천 prj1#Issue9" in (by["d-auto"].get("_auto_closed") or ""))
    check("사람이 닫은 종결 항목에는 없다", "_auto_closed" not in by["d-human"])
    check("판정 요약 — human_waiting·auto_closed_count", c.get("human_waiting") == 3 and c.get("auto_closed_count") == 1)


def t_board():
    print("\n[④ /fbot-map 집계 — due 만 «결정», waiting 은 «대기»]")
    mq._mq_judge_cache.clear()
    j = mq.mq_judge_waiting()
    items = [dict(r) for r in QUEUE]
    d = server._fbot_board_payload(FULL, {}, mq_items=items, mq_judge=j, now=1000)
    n, c = d["bots"]["narae"], d["bots"]["lead-cg"]
    check("narae 결정 = due [컨펌] 만(m-due1·m-due2)", sorted(x["id"] for x in n["decisions"]) == ["m-due1", "m-due2"])
    check("waiting·진행·평문은 결정이 아니다", not {"m-wev", "m-wtm", "m-prog", "m-plain"} & {x["id"] for x in n["decisions"]})
    check("narae 대기 = waiting:event·waiting:time", sorted(x["id"] for x in n["waits"]) == ["m-wev", "m-wtm"])
    w = {x["id"]: x for x in n["waits"]}
    check("대기 행 — wait_kind·wait_on·anchor·recheck_ts", w["m-wev"]["wait_kind"] == "event" and w["m-wev"]["wait_on"] == [{"topic": "issue.closed", "key": "prj1#Issue5"}]
          and w["m-wev"]["anchor"] == "prj1#Issue5" and w["m-wtm"]["wait_kind"] == "time" and w["m-wtm"]["recheck_ts"] == "2026-11-09T09:00:00")
    check("다른 봇 결정은 그 봇에", [x["id"] for x in c["decisions"]] == ["m-other"] and c["waits"] == [])
    check("결정 행에 anchor", next(x for x in n["decisions"] if x["id"] == "m-due1").get("anchor") == "prj1#Req1")
    s = d["summary"]
    check("summary — 결정 3 · 대기 2 · basis=judge", s.get("decisions") == 3 and s.get("waits") == 2 and s.get("decision_basis") == "judge")
    d0 = server._fbot_board_payload(FULL, {}, now=1000)
    check("mq 없으면 빈 배열(결정·대기)", d0["bots"]["narae"]["decisions"] == [] and d0["bots"]["narae"]["waits"] == [])


def t_screen():
    print("\n[⑤ 화면 — 대기 사유·자동 정리 이력이 보인다]")
    import hub_page_mq
    mq_src = hub_page_mq._MQ_PAGE_HTML if hasattr(hub_page_mq, "_MQ_PAGE_HTML") else open(hub_page_mq.__file__, encoding="utf-8").read()
    check("/mq — wait_on(무엇을 기다리나) 표시", "_judge" in mq_src and "wait_on" in mq_src and "이벤트 대기" in mq_src)
    check("/mq — anchor 칩", "⚓" in mq_src)
    check("/mq — 자동 정리 이력(근거 note)", "_auto_closed" in mq_src and "자동 정리" in mq_src)
    fb = server._FBOT_BOARD_JS
    check("/fbot-map — «기다리는 중» 칸(wait_kind·wait_on)", "기다리는 중" in fb and "b.waits" in fb)
    check("/fbot-map — 대기 배지는 결정 배지와 별개", "대기 ${" in fb)


def main():
    tmp = tempfile.mkdtemp(prefix="mq738_1-")
    old_dir = mq.MQ_DIR
    old_env = os.environ.get("AOA_MQ_DIR")
    try:
        write_fixture(tmp)
        mq.MQ_DIR = tmp
        os.environ["AOA_MQ_DIR"] = tmp
        t_adapter(tmp)
        t_collect()
        t_board()
        t_missing()
        t_screen()
    finally:
        mq.MQ_DIR = old_dir
        if old_env is None:
            os.environ.pop("AOA_MQ_DIR", None)
        else:
            os.environ["AOA_MQ_DIR"] = old_env
        mq._mq_judge_cache.clear()
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
