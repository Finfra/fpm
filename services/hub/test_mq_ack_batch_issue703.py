#!/usr/bin/env python3
# test_mq_ack_batch_issue703.py — Issue703 회귀 테스트 (tdd playlist `mq-ack-batch-server`)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). /mq 일괄 처리의 서버 쪽을 검증한다.
#
#   ① `_mq_ack_batch_plan(items)` — 화면 payload → tick inbox 시그니처(`aoa-mq-ack:<id>:<action>[:<일수>]`) 목록.
#      허용 action 은 ack·confirm·dismiss·snooze 뿐(▶ 진행은 즉시 기동이 붙어 일괄 대상이 아니다) ·
#      id 형식·중복·상한·snooze 일수를 거른다
#   ② `_mq_ack_batch(items, inbox)` — 항목마다 inbox 파일 1개(종전 단건 계약 그대로 — tick 계약 변경 0)를 쓰고
#      `--consume-only` 를 **한 번만** 태운다. 실 tick 으로 격리 큐를 소비해 종결까지 본다
#
#   격리: FPM_TMP_ROOT·AOA_MQ_DIR·AOA_MQ_INBOX_DIR 를 임시 폴더로(실 큐·운영 hub 무접촉).
#         실 tick 은 파일이 있을 때만 돈다(prj3 미설치 머신은 ② 의 소비 판정을 건너뜀).
#
# 실행: python3 plugins/fpm-core/services/hub/test_mq_ack_batch_issue703.py
"""mq 일괄 처리 서버 테스트."""
import json
import os
import shutil
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="hub-batch703-")
_MQ = os.path.join(_TMP, "home", "data", "aoa", "mq")
_IB = os.path.join(_TMP, "inbox")
for d in ("queue", "queue_done", "handoff"):
    os.makedirs(os.path.join(_MQ, d))
os.makedirs(_IB)
with open(os.path.join(_MQ, "policy.yml"), "w") as fh:
    fh.write("allow_wip_autostart: false\nexpire: off\n")
os.environ.update({"FPM_TMP_ROOT": _TMP, "AOA_MQ_DIR": _MQ, "AOA_MQ_INBOX_DIR": _IB, "AOA_MQ_CWD": _TMP,
                   "AOA_MQ_LOCK_WAIT": "3", "HTM_SERVER_PORT": "1",
                   "SELECTION_POLICY": os.path.join(_TMP, "no.yml"), "AOA_MEMORY_DIR": os.path.join(_TMP, "no-aoa")})
os.environ.pop("FBOT_ID", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mq  # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + name + ("" if cond else "  — " + str(detail)))
    if not cond:
        FAIL.append(name)


print("① _mq_ack_batch_plan")
P = mq._mq_ack_batch_plan
q, e = P([{"id": "A1", "action": "ack"}, {"id": "B2", "action": "confirm"},
          {"id": "C3", "action": "dismiss"}, {"id": "D4", "action": "snooze", "days": 7}])
check("시그니처 4종", e is None and q == ["aoa-mq-ack:A1:ack", "aoa-mq-ack:B2:confirm", "aoa-mq-ack:C3:dismiss",
                                       "aoa-mq-ack:D4:snooze:7"], (q, e))
for bad, why in (([], "빈 목록"), ([{"id": "A1", "action": "start"}], "▶ 진행은 일괄 불가"),
                 ([{"id": "A1", "action": "defer"}], "모르는 action"),
                 ([{"id": "../x", "action": "ack"}], "id 형식"),
                 ([{"id": "A1", "action": "snooze", "days": 0}], "snooze 0일"),
                 ([{"id": "A1", "action": "snooze", "days": "7d"}], "snooze 일수 형식"),
                 ([{"id": "A1", "action": "ack"}, {"id": "A1", "action": "dismiss"}], "중복 id"),
                 ([{"id": "X%d" % i, "action": "ack"} for i in range(201)], "상한 200"),
                 ("x", "목록 아님")):
    q, e = P(bad)
    check("거부: " + why, q is None and bool(e), (q, e))


def put(mid, body):
    it = {"id": mid, "type": "scheduled", "kind": "pre", "ask_count": 0, "source": "claude@x",
          "created_ts": "2026-10-01T10:00:00", "due_ts": "2026-10-01T10:00:00", "message": "본문"}
    it.update(body)
    with open(os.path.join(_MQ, "queue", mid + ".json"), "w") as fh:
        json.dump(it, fh, ensure_ascii=False)


def done(mid):
    fp = os.path.join(_MQ, "queue_done", mid + ".json")
    return json.load(open(fp)) if os.path.exists(fp) else None


print("② _mq_ack_batch — inbox N개 · consume 1회")
put("T1", {"status": "due", "message": "낡은 리마인드"})
put("T2", {"status": "due", "message": "[컨펌] 오래된 결정"})
put("T3", {"type": "alert", "status": "done_unacked", "message": "[drift] 알림"})
put("T4", {"status": "due", "message": "연기할 것"})
runs = []
real_consume = mq._mq_run_tick_consume


# 실 tick 소비 대기 상한 (Issue718) — 프로덕션은 8초로 끊고 못 소비하면 pending 으로 남기는 것이 계약이다.
#   이 테스트는 «소비되면 4건이 종결된다» 를 보는 것이라, 부하 구간(CPU 포화 시 tick 이 8초+ — 5/5 재현)의 타임아웃이
#   계약 위반으로 오판되지 않게 대기 한도만 넉넉히 둔다(소비 못 하는 경로는 ③ 에서 따로 검증)
TICK_TIMEOUT = float(os.environ.get("FPM_TEST_TICK_TIMEOUT", "90"))


def spy(fp, timeout=8):
    runs.append(fp)
    return real_consume(fp, timeout=max(timeout, TICK_TIMEOUT))


mq._mq_run_tick_consume = spy
items = [{"id": "T1", "action": "confirm"}, {"id": "T2", "action": "dismiss"},
         {"id": "T3", "action": "ack"}, {"id": "T4", "action": "snooze", "days": 7}]
if os.path.isfile(mq.AOA_MQ_TICK):
    r = mq._mq_ack_batch(items, _IB)
    check("응답 ok · 접수 4", r.get("ok") and r.get("written") == 4, r)
    check("consume 은 1회만", len(runs) == 1, runs)
    check("inbox 가 비었다(tick 이 4건 소비)", os.listdir(_IB) == [], os.listdir(_IB))
    check("consumed=true · pending 없음", r.get("consumed") is True and r.get("pending") == [], r)
    d1, d2, d3 = done("T1"), done("T2"), done("T3")
    check("T1 confirm → confirmed 종결", d1 and d1.get("status") == "confirmed", d1)
    check("T2 dismiss → dismissed 종결", d2 and d2.get("status") == "dismissed", d2)
    check("T3 ack → acked_done 종결", d3 and d3.get("status") == "acked_done", d3)
    t4 = json.load(open(os.path.join(_MQ, "queue", "T4.json")))
    check("T4 snooze → 미종결 유지 · 기한 연기", t4.get("due_ts", "") > "2026-11-01", t4.get("due_ts"))
else:
    print("  (실 tick 없음 — 소비 판정 건너뜀)")
    mq._mq_run_tick_consume = lambda fp, timeout=8: (False, "", None)
    r = mq._mq_ack_batch(items, _IB)
    check("tick 없이도 접수 4 · pending 4", r.get("written") == 4 and len(r.get("pending") or []) == 4, r)

print("③ 계약 — 단건과 같은 파일 형식")
for f in os.listdir(_IB):
    os.remove(f and os.path.join(_IB, f))
mq._mq_run_tick_consume = lambda fp, timeout=8: (False, "", None)
r = mq._mq_ack_batch([{"id": "Z1", "action": "ack"}, {"id": "Z2", "action": "dismiss"}], _IB)
fs = sorted(os.listdir(_IB))
body = [json.load(open(os.path.join(_IB, f))) for f in fs]
check("항목별 파일 1개씩(2)", len(fs) == 2, fs)
check("파일 내용 = [{question, answers:[action]}]",
      sorted(b[0]["question"] for b in body) == ["aoa-mq-ack:Z1:ack", "aoa-mq-ack:Z2:dismiss"]
      and all(b[0]["answers"] == [b[0]["question"].split(":")[2]] for b in body), body)
check("소비 못 하면 consumed=false · pending 에 id", r.get("consumed") is False and sorted(r.get("pending")) == ["Z1", "Z2"], r)
r = mq._mq_ack_batch([{"id": "Z1", "action": "start"}], _IB)
check("잘못된 요청 → ok=false · 파일 안 씀", r.get("ok") is False and len(os.listdir(_IB)) == 2, r)

shutil.rmtree(_TMP, ignore_errors=True)
print("\n결과: %s" % ("전건 통과" if not FAIL else "실패 %d — %s" % (len(FAIL), ", ".join(FAIL))))
sys.exit(1 if FAIL else 0)
