#!/usr/bin/env python3
# test_fbot_map_sub_issue663_11_2.py — Issue663_11_2 회귀 테스트 (fbot-map 서브 엔드포인트 4종·ETag/304·부분 실패)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 짝: test_fbot_map_v2_issue663_11.py (목록 계약 v2)
# 왜: 663_11_1 이 «지금 뷰» 목록을 ≤100KB 로 줄이며 이력(배분 2,252건·체인·퇴근 봇 405명)을 «요청 시» 로 미뤘다.
#   data-contract §2·§4·§7 의 그 서브 엔드포인트를 고정한다. 지키는 것:
#     ① bot·flow·ledger·org 4종은 v1 에서 파생하는 순수 함수 — 예산(≤30/50/60/20KB)·닫힌 집합·길이 상한·커서 이음
#     ② 부분 실패는 구획 단위(degraded) — 한 구획이 죽어도 200 으로 나머지를 주고, 실패는 on_error 로 드러난다
#     ③ ETag/304 — seq 만으로는 mq 결정 추가가 304 에 가려지므로 내용 해시(휘발 필드는 분 단위)
#     ④ 원장 조회 서버 상한 3초 — 넘으면 마지막 캐시본 + stale:true
#   운영 hub(9876)는 건드리지 않는다 — 합성 v1 픽스처 + 임시 포트(127.0.0.1:0) 서버만.
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_map_sub_issue663_11_2.py
import copy
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_fbot_map_v2_issue663_11 import make_v1, NOW, LONG  # noqa: E402

# 임시 서버 HTTP 대기 상한 (Issue718) — 첫 /fbot-map 은 콜드 캐시로 부하 시 8초+ 걸려(실측 load 50대 8.6초, 캐시 후 0.4초)
#   종전 5초 고정은 전체 재생목록 직렬 실행의 부하 구간에서 TimeoutError 로 flaky 였다. 계약 검증이 아니라 대기 한도라 넉넉히 둔다
HTTP_TIMEOUT = float(os.environ.get("FPM_TEST_HTTP_TIMEOUT", "60"))

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {str(detail)[:200]}")


def drow(jid, src, dst, status="open", ts=NOW - 100, parent=None, via="", issue="이슈", **kw):
    r = {"job_id": jid, "src": src, "dst": dst, "issue": issue, "role": "developer", "status": status, "sign": "⏳",
         "ts": ts, "recent": True, "problem": False, "parent": parent, "parent_via": via, "task_ref": "", "cwd": "",
         "blocked_by": "", "note": ""}
    r.update(kw)
    return r


def make_v1_sub():
    """663_11_1 픽스처 위에 체인(4-dd → 1-aa → 6-ff)·이벤트 ref·request/event 잡·work 를 얹는다."""
    v1 = make_v1()
    by = {e["job_id"]: e for e in v1["dispatch"]}
    by["fbotdisp-1-aa"].update(parent="fbotdisp-4-dd", parent_via="ledger")
    v1["dispatch"].append(drow("fbotdisp-6-ff", "fbot-dev-7", "fbot-qa-9t", ts=NOW - 30, parent="fbotdisp-1-aa",
                               via="inferred", issue="Issue6 " + LONG, note="메모 " + LONG))
    v1["events"] = v1["events"] + [
        {"ts": NOW - 40, "bot": "fbot-dev-7", "type": "assigned", "id": "evA", "detail": "받음", "ref": "fbotdisp-1-aa", "by_session": "S"},
        {"ts": NOW - 35, "bot": "fbot-dev-7", "type": "state:working", "id": "evB", "detail": "시작", "ref": "fbotdisp-1-aa", "by_session": "S"},
        {"ts": NOW - 8000, "bot": "fbot-lead-7", "type": "close", "id": "evC", "detail": "종결", "ref": "fbotdisp-4-dd", "by_session": "S"},
        {"ts": NOW - 29, "bot": "fbot-dev-7", "type": "dispatch", "id": "evD", "detail": "배분", "ref": "fbotdisp-6-ff", "by_session": "S"},
    ]
    b = v1["bots"]
    b["fbot-dev-7"]["work"] = {"received": ["fbotdisp-1-aa"], "doing": ["fbotdisp-1-aa"], "deferred": [], "directed": ["fbotdisp-6-ff"]}
    b["fbot-lead-7"]["work"] = {"received": ["fbotdisp-4-dd", "fbotreq-1-x"], "doing": [],
                                "deferred": [{"id": "fbotdisp-2-bb", "why": "gate"}], "directed": ["fbotdisp-1-aa"]}
    b["fbot-dev-7"]["directing"] = [{"job": "fbotdisp-6-ff", "to": "fbot-qa-9t", "to_title": "9t 검증핀봇",
                                      "issue": "Issue6 " + LONG, "ts": NOW - 30, "cwd": "", "issue_map": False}]
    b["fbot-dev-7"]["bodies"] = [{"session": "S1", "flow": "pm-do", "state": "open", "started_at": NOW - 500, "tmux": "x"}]
    v1["jobs"] = {
        "fbotreq-1-x": {"id": "fbotreq-1-x", "kind": "request", "status": "open", "owner": "fbot-chief", "dst": "fbot-lead-7",
                        "issue": "요청 " + LONG, "role": "", "ts": NOW - 200, "done_ts": 0, "parent": None, "problem": True, "payload": {}},
        "fbotreq-2-y": {"id": "fbotreq-2-y", "kind": "request", "status": "done", "owner": "fbot-chief", "dst": "fbot-lead-7",
                        "issue": "옛 요청", "role": "", "ts": NOW - 5 * 86400, "done_ts": 0, "parent": None, "problem": False, "payload": {}},
        "evx-1": {"id": "evx-1", "kind": "event", "status": "", "owner": "fbot-dev-7", "dst": "", "issue": "이벤트 한 줄",
                  "role": "", "ts": NOW - 60, "done_ts": 0, "parent": None, "problem": False, "payload": {"type": "dispatch"}},
        "sess-1": {"id": "sess-1", "kind": "session", "status": "", "owner": "fbot-dev-7", "dst": "", "issue": "세션",
                   "role": "", "ts": NOW - 70, "done_ts": 0, "parent": None, "problem": False, "payload": {}},
    }
    return v1


def walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk_keys(v)


def kb(o):
    return len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode()) / 1024


def main():
    import fbot_map_v2 as m
    v1 = make_v1_sub()
    names = {"7": "cg", "55": "claude", "9t": "qa9t"}

    print("[봇 서랍 — build_bot]")
    bt = m.build_bot(v1, "fbot-dev-7", NOW)
    check("봉투 schema·kind·generated·seq", bt and bt["schema"] == "fbot-map/2" and bt["kind"] == "bot"
          and bt["generated"] == NOW and isinstance(bt["seq"], int))
    check("정체 필드", all(k in bt for k in ("bot_id", "title", "role", "state", "prj", "seat", "parent", "career", "employment", "sessions")))
    check("prj 문자열(C8) · sessions int", bt["prj"] == "7" and isinstance(bt["sessions"], int))
    check("지금 — current_task ≤600 · last_active_at int", len(bt["current_task"]) <= 600 and isinstance(bt["last_active_at"], int) and "last_task" in bt)
    check("chain 최상위→이 봇", [c["bot_id"] for c in bt["chain"]] == ["fbot-chief", "fbot-lead-7", "fbot-dev-7"]
          and set(bt["chain"][0]) == {"bot_id", "title", "role"})
    check("body — 몸체 탭에서만 session_id·tmux_target 허용", bt["body"]["session_id"] == "SESSION-SECRET-1"
          and bt["body"]["tmux_target"] == "pm:7.1" and isinstance(bt["body"]["lease_expires"], int))
    check("bodies 는 session·flow·state·started_at 만", bt["body"]["bodies"] == [{"session": "S1", "flow": "pm-do", "state": "open", "started_at": NOW - 500}])
    check("directing 행 {job,to,to_title,issue,ts,status}", bt["directing"][0]["job"] == "fbotdisp-6-ff" and set(bt["directing"][0]) == {"job", "to", "to_title", "issue", "ts", "status"}
          and bt["directing"][0]["to_title"] == "9t 검증핀봇" and len(bt["directing"][0]["issue"]) <= 120)
    check("work 개수 + recent", bt["work"]["received"] == 1 and bt["work"]["doing"] == 1 and bt["work"]["deferred"] == 0
          and bt["work"]["directed"] == 1 and bt["work"]["recent"][0]["id"] == "fbotdisp-1-aa")
    lead = m.build_bot(v1, "fbot-lead-7", NOW)
    check("work.recent 는 request 잡도 찾는다 · ts 내림차순 · ≤10", [r["id"] for r in lead["work"]["recent"]] == ["fbotreq-1-x", "fbotdisp-4-dd"]
          and len(lead["work"]["recent"]) <= 10 and set(lead["work"]["recent"][0]) == {"id", "ts", "issue", "status"})
    check("work.deferred 는 개수", lead["work"]["deferred"] == 1)
    check("events — 이 봇 것만 ≤30 · ts 내림차순 · 활동 행 형태",
          bt["events"] and all(e["bot"] == "fbot-dev-7" for e in bt["events"]) and len(bt["events"]) <= 30
          and [e["ts"] for e in bt["events"]] == sorted((e["ts"] for e in bt["events"]), reverse=True)
          and set(bt["events"][0]) == {"id", "ts", "bot", "bot_title", "type", "visible", "detail", "ref", "form"})   # form — Issue729
    check("없는 봇은 None (404)", m.build_bot(v1, "fbot-nope", NOW) is None)
    cyc = copy.deepcopy(v1)
    cyc["bots"]["fbot-chief"]["parent"] = "fbot-dev-7"
    check("보고 라인 순환도 멈춘다", len(m.build_bot(cyc, "fbot-dev-7", NOW)["chain"]) <= 3)
    check("검증기 통과(body 의 session_id 는 서랍이라 허용)", m.validate_sub("bot", bt) == [], m.validate_sub("bot", bt))
    check("bot 서랍 ≤ 30KB", kb(bt) <= 30, kb(bt))

    print("[흐름 — build_flow]")
    fl = m.build_flow(v1, "fbotdisp-1-aa", NOW, prj_names=names)
    check("봉투 kind=flow", fl and fl["kind"] == "flow" and fl["schema"] == "fbot-map/2")
    check("root 는 사슬의 뿌리", fl["root"]["job_id"] == "fbotdisp-4-dd")
    ids = [n["job_id"] for n in fl["nodes"]]
    check("조상·자손만(형제 2-bb·3-cc 제외) · 뿌리부터", ids == ["fbotdisp-4-dd", "fbotdisp-1-aa", "fbotdisp-6-ff"], ids)
    check("depth 0·1·2 · parent 연결", [n["depth"] for n in fl["nodes"]] == [0, 1, 2]
          and [n["parent"] for n in fl["nodes"]] == [None, "fbotdisp-4-dd", "fbotdisp-1-aa"])
    check("via: 뿌리 None · ledger · inferred", [n["via"] for n in fl["nodes"]] == [None, "ledger", "inferred"])
    check("phase: 종결 → closed · 이벤트 최대 단계 → working · dispatch 만 → dispatched",
          [n["phase"] for n in fl["nodes"]] == ["closed", "working", "dispatched"])
    check("phase_source: 종결 상태는 status · 이벤트 근거는 events",
          [n["phase_source"] for n in fl["nodes"]] == ["status", "events", "events"])
    check("노드에 src_title·dst_title · issue ≤120 · note ≤80", all(n["src_title"] and n["dst_title"] and len(n["issue"]) <= 120 and len(n["note"]) <= 80 for n in fl["nodes"]))
    check("origin 은 원천이 없어 null", fl["origin"] is None)
    check("truncated False · selected 표지", fl["truncated"] is False and fl["selected"] == "fbotdisp-1-aa")
    check("끝 노드를 골라도 같은 사슬", [n["job_id"] for n in m.build_flow(v1, "fbotdisp-6-ff", NOW)["nodes"]] == ids)
    check("뿌리를 골라도 같은 사슬", [n["job_id"] for n in m.build_flow(v1, "fbotdisp-4-dd", NOW)["nodes"]] == ids)
    check("없는 배분은 None (404)", m.build_flow(v1, "fbotdisp-nope", NOW) is None)
    lone = m.build_flow(v1, "fbotdisp-2-bb", NOW)
    check("부모·자식 없는 배분 = 자기 한 노드", [n["job_id"] for n in lone["nodes"]] == ["fbotdisp-2-bb"] and lone["root"]["job_id"] == "fbotdisp-2-bb")
    check("status 7종 밖이 없다 · phase 닫힌 집합", m.validate_sub("flow", fl) == [], m.validate_sub("flow", fl))
    loop = copy.deepcopy(v1)
    for e in loop["dispatch"]:
        if e["job_id"] == "fbotdisp-4-dd":
            e["parent"] = "fbotdisp-6-ff"
    lp = m.build_flow(loop, "fbotdisp-1-aa", NOW)
    check("부모 순환이어도 멈춘다(노드 중복 없음)", len({n["job_id"] for n in lp["nodes"]}) == len(lp["nodes"]) <= 3)
    deep = copy.deepcopy(v1)
    deep["dispatch"] = [drow(f"fbotdisp-d{i}", "fbot-lead-7", "fbot-dev-7", ts=NOW - 5000 + i, parent=(f"fbotdisp-d{i-1}" if i else None),
                             via="ledger", issue="깊은 사슬 " + LONG, note=LONG) for i in range(300)]
    df = m.build_flow(deep, "fbotdisp-d150", NOW)
    check("노드 상한 · truncated True · 선택 노드는 남는다", len(df["nodes"]) <= m.FLOW_NODES_MAX and df["truncated"] is True
          and df["total_nodes"] == 300 and any(n["job_id"] == "fbotdisp-d150" for n in df["nodes"]))
    check("flow ≤ 50KB (300노드 입력)", kb(df) <= 50, kb(df))
    check("깊은 사슬도 검증기 통과", m.validate_sub("flow", df) == [], m.validate_sub("flow", df))

    print("[원장 — build_ledger]")
    lg = m.build_ledger(v1, {}, NOW)
    check("기본 kind=dispatch · rows 형태", lg["kind"] == "ledger" and lg["rows"] and all(r["kind"] == "dispatch" for r in lg["rows"])
          and set(lg["rows"][0]) >= {"job_id", "kind", "src", "src_title", "dst", "dst_title", "issue", "status", "ts", "done_ts", "blocked_by", "note", "role"})
    check("ts 내림차순 · total = 필터 후 전체", [r["ts"] for r in lg["rows"]] == sorted((r["ts"] for r in lg["rows"]), reverse=True)
          and lg["total"] == len(v1["dispatch"]) and lg["next_before"] is None)
    check("kind=request — jobs 의 request 만, 기본 since(now−3일) 밖은 제외", [r["job_id"] for r in m.build_ledger(v1, {"kind": "request"}, NOW)["rows"]] == ["fbotreq-1-x"])
    check("since 를 넓히면 옛 request 도", {r["job_id"] for r in m.build_ledger(v1, {"kind": "request", "since": NOW - 10 * 86400}, NOW)["rows"]} == {"fbotreq-1-x", "fbotreq-2-y"})
    ev = m.build_ledger(v1, {"kind": "event"}, NOW)["rows"]
    check("kind=event — type 을 싣는다", ev and ev[0]["job_id"] == "evx-1" and ev[0]["type"] == "dispatch")
    check("status 쉼표 목록", {r["status"] for r in m.build_ledger(v1, {"status": "open,blocked"}, NOW)["rows"]} <= {"open", "blocked"}
          and m.build_ledger(v1, {"status": "open,blocked"}, NOW)["total"] == 4)
    check("q — 이슈명 부분 일치(대소문자 무시)", [r["job_id"] for r in m.build_ledger(v1, {"q": "끝난"}, NOW)["rows"]] == ["fbotdisp-4-dd"])
    check("q — 봇 이름 부분 일치", {r["job_id"] for r in m.build_ledger(v1, {"q": "9t 검증"}, NOW)["rows"]} == {"fbotdisp-2-bb", "fbotdisp-3-cc", "fbotdisp-6-ff"})
    check("since 이후만", {r["job_id"] for r in m.build_ledger(v1, {"since": NOW - 100}, NOW)["rows"]} == {"fbotdisp-1-aa", "fbotdisp-6-ff"})
    for bad in ({"kind": "weird"}, {"limit": "x"}, {"limit": 0}, {"before": "abc"}, {"since": "abc"}):
        try:
            m.build_ledger(v1, bad, NOW)
            ok = False
        except ValueError:
            ok = True
        check(f"잘못된 파라미터 {bad} → ValueError(400)", ok)
    check("limit 100 초과는 100 으로", len(m.build_ledger(dict(v1, dispatch=[drow(f"j{i}", "a", "b", ts=NOW - i) for i in range(150)]), {"limit": 500}, NOW)["rows"]) == 100)

    big = copy.deepcopy(v1)
    big["dispatch"] = [drow(f"fbotdisp-{i}-zz", "fbot-lead-7", "fbot-dev-7", ts=NOW - i * 10, issue="긴 이슈 " + LONG, note=LONG) for i in range(300)]
    seen, cur, pages = [], None, 0
    while True:
        pg = m.build_ledger(big, {"limit": 100, **({"before": cur} if cur is not None else {})}, NOW)
        seen += [r["job_id"] for r in pg["rows"]]
        pages += 1
        check(f"쪽 {pages}: ≤ 60KB · total 일정", kb(pg) <= 60 and pg["total"] == 300, kb(pg))
        if pg["next_before"] is None or pages > 10:
            break
        cur = pg["next_before"]
    check("커서 이음 — 300건 빠짐·중복 없음(최대 길이 행은 바이트 예산이 limit 보다 먼저 닿아 쪽이 더 많다)", len(seen) == 300 == len(set(seen)) and 3 <= pages <= 8, (len(seen), pages))
    tie = copy.deepcopy(v1)
    tie["dispatch"] = [drow(f"t{i:03d}", "fbot-lead-7", "fbot-dev-7", ts=NOW - (i // 40) * 10) for i in range(120)]   # 40건씩 같은 ts
    seen, cur, pages = [], None, 0
    while pages < 10:
        pg = m.build_ledger(tie, {"limit": 30, **({"before": cur} if cur is not None else {})}, NOW)
        seen += [r["job_id"] for r in pg["rows"]]
        pages += 1
        if pg["next_before"] is None:
            break
        cur = pg["next_before"]
    check("같은 ts 묶음이 쪽 경계에 걸려도 빠짐·중복 없음", len(seen) == 120 == len(set(seen)), (len(seen), len(set(seen))))
    check("검증기 통과", m.validate_sub("ledger", lg) == [] and m.validate_sub("ledger", m.build_ledger(v1, {"kind": "request"}, NOW)) == [])

    print("[조직 — build_org]")
    og = m.build_org(v1, "7", NOW, prj_names=names)
    check("봉투 kind=org · prj·title·formed", og["kind"] == "org" and og["prj"] == "7" and og["title"] == "cg" and og["formed"] is True)
    seats = [s for d in og["depts"] for s in d["seats"]]
    check("자리 {addr,role,vacant,bot_id,bot_title,state,source}", set(seats[0]) == {"addr", "role", "vacant", "bot_id", "bot_title", "state", "source"})
    occ = next(s for s in seats if s["role"] == "lead")
    vac = next(s for s in seats if s["vacant"])
    check("점유 자리는 봇 제목·상태 · 공석은 빈 값", occ["bot_title"] == "cg 팀장핀봇" and occ["state"] == "waiting_child"
          and vac["bot_id"] == "" and vac["bot_title"] == "" and vac["state"] == "")
    check("depts[].id·label", set(og["depts"][0]) == {"id", "label", "seats"})
    hq = m.build_org(v1, None, NOW, prj_names=names)
    check("prj None = 본사", hq["prj"] is None and hq["title"] == "본사")
    check("레지스트리 이름 정정(55 → claude) · 해산 팀 formed False", m.build_org(v1, "55", NOW, prj_names=names)["title"] == "claude"
          and m.build_org(v1, "55", NOW, prj_names=names)["formed"] is False)
    check("영숫자 prj(9t)", m.build_org(v1, "9t", NOW, prj_names=names)["prj"] == "9t")
    check("prj int 도 문자열로 정규화", m.build_org(v1, 7, NOW, prj_names=names)["prj"] == "7")
    check("없는 팀은 None (404)", m.build_org(v1, "99", NOW, prj_names=names) is None)
    check("검증기 통과", m.validate_sub("org", og) == [], m.validate_sub("org", og))
    bo = copy.deepcopy(v1)
    bo["scopes"][1]["depts"] = [{"id": f"d{k}", "label": "부서 " + LONG[:20], "seats": [
        {"addr": f"a{k}.{i}", "id": f"i{i}", "role": "developer", "reports_to": "", "source": "central", "vacant": i % 5 == 0,
         "bot_id": "" if i % 5 == 0 else "fbot-dev-7"} for i in range(10)]} for k in range(6)]
    check("org ≤ 20KB (자리 60개)", kb(m.build_org(bo, "7", NOW, prj_names=names)) <= 20, kb(m.build_org(bo, "7", NOW, prj_names=names)))

    print("[검증기가 서브 응답 위반을 잡는다]")
    def mut(kind, obj, fn):
        x = copy.deepcopy(obj)
        fn(x)
        return m.validate_sub(kind, x)
    check("flow: 모르는 phase", mut("flow", fl, lambda x: x["nodes"][0].update(phase="zzz")) != [])
    check("flow: 모르는 status", mut("flow", fl, lambda x: x["nodes"][0].update(status="zzz")) != [])
    check("flow: issue 길이 초과", mut("flow", fl, lambda x: x["nodes"][0].update(issue="가" * 121)) != [])
    check("flow: via 닫힌 집합", mut("flow", fl, lambda x: x["nodes"][1].update(via="guess")) != [])
    check("ledger: dispatch 행의 모르는 status", mut("ledger", lg, lambda x: x["rows"][0].update(status="zzz")) != [])
    check("ledger: ts 문자열(C2)", mut("ledger", lg, lambda x: x["rows"][0].update(ts="어제")) != [])
    check("bot: 모르는 state", mut("bot", bt, lambda x: x.update(state="sleeping")) != [])
    check("bot: events 30건 초과", mut("bot", bt, lambda x: x.update(events=x["events"] * 20)) != [])
    check("bot: prj 가 int (C8)", mut("bot", bt, lambda x: x.update(prj=7)) != [])
    check("org: 모르는 source", mut("org", og, lambda x: x["depts"][0]["seats"][0].update(source="zz")) != [])
    check("schema 누락", mut("org", og, lambda x: x.pop("schema")) != [])
    check("kind 불일치", m.validate_sub("flow", og) != [])

    print("[부분 실패 — degraded 는 구획 단위]")
    errs = []
    pf = copy.deepcopy(v1)
    pf["dispatch"] = pf["dispatch"] + ["깨진 행"]
    pf["events"] = pf["events"] + [7]
    v2 = m.build(pf, now=NOW, on_error=lambda k, e: errs.append((k, type(e).__name__)))
    check("깨진 구획만 degraded — 계약 순서(stuck, activity)", v2["degraded"] == ["stuck", "activity"], v2["degraded"])
    check("실패 구획은 빈 값 · 나머지는 정상", v2["stuck"] == [] and v2["activity"] == [] and len(v2["bots_active"]) == 4 and len(v2["my_turn"]["decisions"]) == 3)
    check("counts 는 실패 구획을 0 으로(거짓 수치 없음)", v2["counts"]["stuck"] == 0 and v2["counts"]["active"] == 4)
    check("에러 없음 · 검증기 통과 · stale False", v2["error"] is None and m.validate(v2) == [] and v2["stale"] is False)
    check("on_error 로 실패가 드러난다(삼키지 않음)", [k for k, _ in errs] == ["stuck", "activity"], errs)
    check("on_error 없이도 죽지 않는다", m.build(pf, now=NOW)["degraded"] == ["stuck", "activity"])
    org_down = copy.deepcopy(pf)
    org_down["org_available"] = False
    check("조직 원천 실패 + 구획 실패는 합쳐 계약 순서", m.build(org_down, now=NOW)["degraded"] == ["stuck", "teams", "activity"])
    mt_bad = copy.deepcopy(v1)
    mt_bad["bots"]["fbot-chief"]["decisions"] = ["깨진 결정"]
    check("my_turn 실패는 my_turn 만", m.build(mt_bad, now=NOW)["degraded"] == ["my_turn"] and m.build(mt_bad, now=NOW)["counts"]["my_turn"] == 0)
    check("seq 는 깨진 행이 있어도 계산된다", m.build(pf, now=NOW)["seq"] > 0)

    print("[seq — 원장 변경 번호]")
    s0 = m.build(v1, now=NOW)["seq"]
    v1q = copy.deepcopy(v1)
    v1q["inbox"].append({"id": "ib9", "owner": "fbot-chief", "owner_title": "총괄", "from": "x", "body": "새 요청", "ts": NOW + 5, "escalated": False})
    check("인박스 ts 도 seq 에 반영", m.build(v1q, now=NOW + 10)["seq"] == NOW + 5 > s0)

    print("[ETag]")
    e0 = m.etag_of(m.build(v1, now=NOW))
    check("약한 ETag 형식", e0.startswith('W/"') and e0.endswith('"'))
    check("같은 분 안의 generated·overdue_s 변화는 같은 ETag(30초 폴링이 304)", m.etag_of(m.build(v1, now=NOW + 5)) == e0)
    check("분이 바뀌면 overdue 가 바뀌므로 다른 ETag", m.etag_of(m.build(v1, now=NOW + 120)) != e0)
    vd = copy.deepcopy(v1)
    vd["bots"]["fbot-chief"]["decisions"].append({"id": "20261029-000001-009", "message": "[컨펌] [H:배포] 새 결정", "status": "due", "due_ts": NOW + 50, "has_result": False})
    check("mq 결정이 추가되면 seq 가 같아도 다른 ETag(304 에 가려지지 않음)", m.build(vd, now=NOW)["seq"] == m.build(v1, now=NOW)["seq"] and m.etag_of(m.build(vd, now=NOW)) != e0)
    check("서브 응답도 ETag", m.etag_of(bt).startswith('W/"') and m.etag_of(bt) == m.etag_of(copy.deepcopy(bt)))
    check("etag_matches — 정확 일치·목록·W/ 무시", m.etag_matches(e0, e0) and m.etag_matches('"zz", ' + e0, e0) and m.etag_matches(e0.replace("W/", ""), e0))
    check("etag_matches — 와일드카드 *", m.etag_matches("*", e0))
    check("etag_matches — 불일치·빈 값·None", not m.etag_matches('W/"other"', e0) and not m.etag_matches("", e0) and not m.etag_matches(None, e0))

    print("[서버 연결 — 함수 단위]")
    import server
    orig_data = server._fbot_board_data
    orig_budget = server.FBOT_MAP_BUDGET_S if hasattr(server, "FBOT_MAP_BUDGET_S") else None
    calls = {"n": 0}

    def good(root="", org_prj=None):
        calls["n"] += 1
        return copy.deepcopy(v1)
    try:
        server._fbot_board_data = good
        server._FBOT_V1_CACHE.clear()
        st, body, stale = server._fbot_map_sub_payload("bot", "fbot-dev-7", {}, "", None)
        check("bot → 200 · 본문 · stale False", st == 200 and body["bot_id"] == "fbot-dev-7" and stale is False and body["stale"] is False)
        check("flow → 200", server._fbot_map_sub_payload("flow", "fbotdisp-1-aa", {}, "", None)[0] == 200)
        st, body, _ = server._fbot_map_sub_payload("ledger", "", {"kind": "request"}, "", None)
        check("ledger → 200 (쿼리 dict 전달)", st == 200 and body["kind"] == "ledger" and body["rows"][0]["job_id"] == "fbotreq-1-x")
        st, body, _ = server._fbot_map_sub_payload("org", "", {"prj": "7"}, "", "7")
        check("org → 200 · 레지스트리 이름", st == 200 and body["prj"] == "7")
        check("없는 봇 → 404 error 봉투", server._fbot_map_sub_payload("bot", "nope", {}, "", None)[:1] == (404,)
              and server._fbot_map_sub_payload("bot", "nope", {}, "", None)[1]["error"]["code"] == "not-found")
        check("잘못된 파라미터 → 400", server._fbot_map_sub_payload("ledger", "", {"kind": "weird"}, "", None)[0] == 400)
        check("없는 팀 → 404", server._fbot_map_sub_payload("org", "", {"prj": "99"}, "", "99")[0] == 404)
        main2 = server._fbot_map_json_payload("", None, "2")
        check("?v=2 본문에 stale 필드(False)", main2["stale"] is False and m.validate(main2) == [])
        check("v 없음은 v1 그대로(무변경)", "jobs" in server._fbot_map_json_payload("", None, "") and "stale" not in server._fbot_map_json_payload("", None, ""))

        def boom(root="", org_prj=None):
            raise RuntimeError("원장 잠김")
        server._fbot_board_data = boom
        server._FBOT_V1_CACHE.clear()
        st, body, _ = server._fbot_map_sub_payload("bot", "fbot-dev-7", {}, "", None)
        check("원장 예외 → 503 error 봉투(캐시 있어도 예외는 stale 로 가리지 않음)", st == 503 and body["error"]["message"] == "원장 잠김")
        e2 = server._fbot_map_json_payload("", None, "2")
        check("?v=2 예외는 종전대로 error 봉투", e2["error"]["message"] == "원장 잠김" and m.validate(e2) == [])

        print("[서버 상한 3초 — 초과하면 캐시본 + stale]")
        server.FBOT_MAP_BUDGET_S = 0.25
        server._FBOT_V1_CACHE.clear()

        gate = threading.Event()

        def slow(root="", org_prj=None):
            gate.wait(10)                                   # 테스트가 풀어 줄 때까지 «느린 원장»
            return copy.deepcopy(v1)

        def settle():
            gate.set()
            for _ in range(100):                            # 진행 중이던 조회 스레드가 끝날 때까지
                if not any(t.name == "fbot-map-v1" for t in threading.enumerate()):
                    break
                time.sleep(0.02)
            gate.clear()
        server._fbot_board_data = good
        server._fbot_map_json_payload("", None, "2")                         # 캐시 채움
        server._fbot_board_data = slow
        t0 = time.time()
        sv = server._fbot_map_json_payload("", None, "2")
        dt = time.time() - t0
        check("상한 초과 → 캐시본 + stale True (대기는 상한 근처)", sv["stale"] is True and sv["schema"] == "fbot-map/2" and sv.get("error") is None and dt < 1.5, (sv.get("stale"), dt))
        check("stale 본문도 계약 검증 통과", m.validate(sv) == [])
        st, body, stale = server._fbot_map_sub_payload("bot", "fbot-dev-7", {}, "", None)
        check("서브도 stale 표지", st == 200 and stale is True and body["stale"] is True)
        settle()                                                            # 느린 조회 완료 → 캐시 갱신
        server._fbot_board_data = good
        check("조회가 끝나면 다시 신선", server._fbot_map_json_payload("", None, "2")["stale"] is False)
        server._FBOT_V1_CACHE.clear()
        server._fbot_board_data = slow
        ns = server._fbot_map_json_payload("", None, "2")
        check("캐시가 없으면 error 봉투(거짓 빈 화면 아님)", ns["error"] and "초과" in ns["error"]["message"] and m.validate(ns) == [])
        settle()
        server._FBOT_V1_CACHE.clear()
        server._fbot_board_data = slow
        for _ in range(4):
            server._fbot_map_json_payload("", None, "2")
        alive = sum(1 for t in threading.enumerate() if t.name == "fbot-map-v1")
        check("느린 조회가 진행 중이면 새 조회를 쌓지 않는다(조회 스레드 1개)", alive == 1, alive)
        settle()
    finally:
        server._fbot_board_data = orig_data
        if orig_budget is not None:
            server.FBOT_MAP_BUDGET_S = orig_budget
        server._FBOT_V1_CACHE.clear()

    print("[HTTP — 임시 포트 서버 · 라우트·ETag·304]")
    server._fbot_board_data = good
    srv = server.HubHTTPServer(("127.0.0.1", 0), server.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"

    def get(path, inm=None):
        req = urllib.request.Request(base + path)
        if inm:
            req.add_header("If-None-Match", inm)
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
    try:
        s, h, b = get("/fbot-map.json?v=2")
        etag = h.get("ETag")
        check("?v=2 → 200 · ETag · Cache-Control no-cache", s == 200 and etag and etag.startswith('W/"') and "no-cache" in h.get("Cache-Control", ""), (s, h))
        s2, h2, b2 = get("/fbot-map.json?v=2", etag)
        check("If-None-Match 일치 → 304 · 빈 본문 · ETag 유지", s2 == 304 and b2 == b"" and h2.get("ETag") == etag, (s2, len(b2)))
        s3, _, b3 = get("/fbot-map.json?v=2", 'W/"stale-etag"')
        check("불일치 → 200 전체 본문", s3 == 200 and json.loads(b3)["schema"] == "fbot-map/2")
        s4, h4, b4 = get("/fbot-map.json")
        check("v 없음(v1)은 ETag/304 없이 종전 그대로", s4 == 200 and "jobs" in json.loads(b4) and "ETag" not in h4)
        for path, key in (("/fbot-map/bot/fbot-dev-7.json", "bot_id"), ("/fbot-map/flow/fbotdisp-1-aa.json", "nodes"),
                          ("/fbot-map/ledger.json?kind=request&limit=10", "rows"), ("/fbot-map/org.json?prj=7", "depts")):
            s, h, b = get(path)
            check(f"{path} → 200 · {key}", s == 200 and key in json.loads(b) and h.get("ETag"), s)
            s, _, b = get(path, h.get("ETag"))
            check(f"{path} 재요청 304", s == 304 and b == b"")
        check("없는 봇 → 404 JSON", get("/fbot-map/bot/nope.json")[0] == 404)
        check("잘못된 ledger 파라미터 → 400", get("/fbot-map/ledger.json?kind=weird")[0] == 400)
        check("없는 팀 → 404", get("/fbot-map/org.json?prj=99")[0] == 404)
        check("모르는 하위 경로 → 404", get("/fbot-map/zzz")[0] == 404 and get("/fbot-map/bot/../../etc/passwd.json")[0] == 404)
        check("경로에 허용 밖 문자가 든 id → 404", get("/fbot-map/bot/a%20b.json")[0] == 404)
        # 기본 /fbot-map(v1)은 실 레지스트리를 읽는다 — 핀봇 원장이 비면(소비자 머신) «핀봇이 아직 없습니다» 안내 404 가 정상 (Issue776 · fg1 실측)
        _s0, _, _b0 = get("/fbot-map")
        check("HTML 조직도 /fbot-map 은 종전 그대로(원장 있으면 200 · 비면 안내 404)",
              _s0 == 200 or (_s0 == 404 and "핀봇이 아직 없습니다" in (_b0.decode("utf-8", "replace") if isinstance(_b0, bytes) else str(_b0))))
        s, _, b = get("/fbot-map/bot/fbot-dev-7.json")
        j = json.loads(b)
        check("서브 응답 본문 검증기 통과", m.validate_sub("bot", j) == [], m.validate_sub("bot", j))
    finally:
        srv.shutdown()
        srv.server_close()
        server._fbot_board_data = orig_data

    print("[정적 — 핸들러 배선]")
    src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
    check("do_GET 이 /fbot-map/ 하위를 서브 핸들러로", "_handle_fbot_map_sub" in src and 'startswith("/fbot-map/")' in src)
    check("ETag 응답은 _send_json_etag 단일 지점", "def _send_json_etag" in src and "etag_matches" in src)

    print(f"\n결과: PASS {PASS} · FAIL {FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
