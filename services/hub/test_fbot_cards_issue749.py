#!/usr/bin/env python3
# test_fbot_cards_issue749.py — hub fbot-map 결정 카드·받은 일 표시 보정 (Issue749, prj3#Issue1341·1342 의 prj1 몫)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 픽스처 입력만 쓴다 — 실데이터(queue·요청 원장) 무접촉.
# 왜: 나래 카드의 «사람 결정대기»·«받은 일» 이 길고 줄줄이 늘어 «링크만 나와 거기 가서 해결» 하게 됐다(2026-11-11 실측).
#   ① 서버가 mq message 전문(600자)을 카드에 그대로 넣는다 — title 이 있어도 전문이 나온다
#   ② 레거시 anchor(Req 아님) 항목은 결정 버튼이 아니라 «종결만» 인데 라벨이 ✓ 완료·✕ 취소 라 결정처럼 읽힌다
#   ③ «받은 일» = 나에게 온 open 요청 전부(46건, 최근 창 없음·accepted 포함) — 인박스(open ∧ result IS NULL)와 숫자가 어긋난다
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_cards_issue749.py
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ok   {name}")
    else:
        FAIL += 1; print(f"  FAIL {name}")


ACC = json.dumps({"status": "accepted", "body": "수령", "by": "narae", "at": 300})
FULL = {"nodes": [{"bot_id": "narae", "title": "나래(총괄핀봇)", "role": "chief", "state": "working", "core": True}],
        "edges": []}
NOW = 100 * 86400
DAY = 86400


def _req(rid, age_days, result=None, status="open", extra=None):
    pl = {"from": "sess-a", "body": rid}
    pl.update(extra or {})
    return {"id": rid, "kind": "fbot_request", "status": status, "owner": "narae",
            "payload": json.dumps(pl), "result": result, "created_at": NOW - int(age_days * DAY)}


def t_decision_title():
    print("[① 결정 카드 — title 우선·본문 분리]")
    long_body = "[컨펌] [H:공개] 둘째 줄부터 본문\n" + "가" * 500
    mq = [
        {"id": "m-title", "status": "due", "source": "narae@___common", "title": "배포 승인 — 0.8.4",
         "message": "[컨펌] [H:배포] 상세 사유 " + "나" * 300, "anchor": "prj1#Req7"},
        {"id": "m-notitle", "status": "due", "source": "narae@___common", "message": long_body, "anchor": "fbotreq-1"},
        {"id": "m-short", "status": "due", "source": "narae@___common", "message": "[컨펌] [H:비용] 한 줄"},
    ]
    d = server._fbot_board_payload(FULL, {}, mq_items=mq, now=NOW)
    rows = {x["id"]: x for x in d["bots"]["narae"]["decisions"]}
    t = rows.get("m-title", {})
    check("title 필드가 있으면 그대로 제목", t.get("title") == "배포 승인 — 0.8.4")
    check("title 이 있으면 본문 = message 전문(제목과 겹치지 않음)", t.get("body", "").startswith("[컨펌] [H:배포]"))
    n = rows.get("m-notitle", {})
    check("title 이 없으면 message 첫 줄(꼬리표 [컨펌]·[H:..] 제외)이 제목", n.get("title") == "둘째 줄부터 본문")
    check("title 이 첫 줄이면 본문은 그 뒤만", n.get("body", "").startswith("가") and "[컨펌]" not in n.get("body", ""))
    s = rows.get("m-short", {})
    check("한 줄짜리는 제목만 · 본문 빈 문자열", s.get("title") == "한 줄" and s.get("body") == "")
    check("기존 message 필드는 유지(회귀 가드 — 버튼 경로가 쓴다)", t.get("message", "").startswith("[컨펌]"))
    check("제목 길이 상한", len(t.get("title", "")) <= 120)


def t_decision_screen():
    print("\n[②·③ 결정 카드 화면 — 제목·접기·상한·«종결만»]")
    src = server._FBOT_BOARD_JS
    check("제목 요소 fb-dtitle", "fb-dtitle" in src)
    check("본문은 <details>(기본 접힘 — open 속성 없음)", '<details class="fb-dbody">' in src)
    check("본문 표시 상한 200자 상수", "DBODY_MAX=200" in src)
    check("초과분은 «더보기» 로 접어 둔다", "더보기" in src)
    check("레거시 anchor 버튼 «종결만» 라벨", "종결만(완료)" in src and "종결만(취소)" in src)
    check("레거시 행에 결정 Req 없음을 말한다", "결정 Req 없음" in src)
    check("결정 Req 행(isReqDec)은 결정 버튼 그대로", "isReqDec" in src and 'data-dec="approve"' in src)


def t_received_window():
    print("\n[④ 받은 일 — 인박스 술어 + 최근 창 14일]")
    check("창 상수 14일", getattr(server, "FBOT_REQ_RECENT_SECS", None) == 14 * DAY)
    xs = [
        _req("r-unans-old", 40),                                # 미수락 — 오래돼도 인박스라 보인다
        _req("r-acc-recent", 5, ACC),                           # 수락 — 최근 창 안
        _req("r-acc-old", 30, ACC),                             # 수락 — 창 밖 → 받은 일에서 빠진다
        _req("r-done", 1, ACC, status="done"),                  # 종결 — 원래 제외
        _req("r-q", 1, None, extra={"kind": "question"}),       # 질문은 인박스가 아니다
    ]
    d = server._fbot_board_payload(FULL, {}, extra_jobs=xs, now=NOW)
    rec = d["bots"]["narae"]["work"]["received"]
    check("미수락은 창과 무관하게 받은 일", "r-unans-old" in rec)
    check("수락 + 14일 안 → 받은 일", "r-acc-recent" in rec)
    check("수락 + 14일 밖 → 받은 일에서 제외", "r-acc-old" not in rec)
    check("종결 요청은 받은 일 아님", "r-done" not in rec)
    check("질문은 받은 일 아님(인박스와 같은 술어)", "r-q" not in rec)
    check("제외돼도 jobs(타임라인·상세)에는 남는다", "r-acc-old" in d["jobs"])
    pred = getattr(server, "_fbot_req_received", None)
    check("판정은 한 함수(_fbot_req_received)", callable(pred))
    if callable(pred):
        check("함수 판정 = 화면 목록(미수락)", pred(d["jobs"]["r-unans-old"]) is True)
        check("함수 판정 = 화면 목록(창 밖 수락)", pred(d["jobs"]["r-acc-old"]) is False)


if __name__ == "__main__":
    t_decision_title()
    t_decision_screen()
    t_received_window()
    print(f"\n결과: PASS={PASS} FAIL={FAIL}")
    sys.exit(1 if FAIL else 0)
