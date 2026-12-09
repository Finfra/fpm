#!/usr/bin/env python3
# test_fbot_map_v2_issue663_11.py — Issue663_11_1 회귀 테스트 (fbot-map 화면 계약 v2)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 왜: `/fbot-map.json`(v1)은 «전체 원장 덤프» 7.4MB 라 화면이 무엇을 쓰는지 계약이 없고, 상태 판정이 서버·JS
#   두 곳에 갈라져 증상 단위 수정이 30일에 약 20건 반복됐다(structure-diagnosis 2절). prj7 Req21 의
#   `data-contract.md` 를 코드로 고정한다. 지키는 것:
#     ① v1 → v2 변환은 순수 함수(`fbot_map_v2.build`) — 뷰가 그리는 구획만(≤100KB), 세션 내부 필드 무노출(D7)
#     ② 닫힌 집합(state·status·kind·h_class·event type)·길이 상한·prj 문자열(C3·C4·C8) 을 검증기가 red 로 잡는다
#     ③ 판정은 서버가(C7) — h_class 파싱·stuck.kind/actions·activity.visible·teams.title
#     ④ `/fbot-map.json?v=2` 만 v2 — 기본은 v1 유지(기존 4탭 무영향)
#   운영 hub(9876)는 건드리지 않는다 — 합성 v1 픽스처와 함수 직접 호출만.
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_map_v2_issue663_11.py
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


NOW = 1793000000
LONG = "긴 설명 " * 80


def make_v1():
    """실서버 v1 모양의 합성 픽스처 — 세션 내부 필드(session_id·tmux_target·icon_uri)를 일부러 채운다."""
    def bot(bid, title, role, state, prj, parent="", task="", **kw):
        b = {"bot_id": bid, "title": title, "role": role, "state": state, "state_label": "", "career": "active",
             "grade": "", "employment": "", "prj": prj, "seat": "s1", "parent": parent, "root": "fbot-chief",
             "session_id": "SESSION-SECRET-1", "tmux_target": "pm:7.1", "sessions": 2, "current_task": task,
             "last_task": "", "lease_expires": NOW + 100, "last_active_at": NOW - 6, "inbox_open": 1, "escalated": 0,
             "color": "#abcdef", "icon_uri": "data:image/svg+xml;base64," + "A" * 4000, "core": False, "nonexec": False,
             "decisions": [], "asking": [], "questions": [], "bodies": [{"session": "S"}], "directing": []}
        b.update(kw)
        return b
    bots = {
        "fbot-chief": bot("fbot-chief", "총괄핀봇", "chief", "working", None, task="전체 조율 " + LONG),
        "fbot-lead-7": bot("fbot-lead-7", "cg 팀장핀봇", "lead", "waiting_child", 7, "fbot-chief", "배분 대기",
                           directing=[{"job": "fbotdisp-1-aa", "to": "fbot-dev-7", "to_title": "개발", "issue": "Issue1 " + LONG,
                                       "ts": NOW - 50, "cwd": "/x", "issue_map": False}], escalated=1),
        "fbot-dev-7": bot("fbot-dev-7", "cg 개발핀봇", "developer", "working", 7, "fbot-lead-7", "코딩", last_active_at=NOW - 3),
        "fbot-qa-9t": bot("fbot-qa-9t", "9t 검증핀봇", "qa", "checkin", "9t", "fbot-lead-7", "", last_active_at=NOW - 90),
        "fbot-gone": bot("fbot-gone", "퇴근핀봇", "advisor", "checkout", 55, "fbot-lead-7"),
    }
    bots["fbot-chief"]["decisions"] = [
        {"id": "20261026-231728-001", "message": "[컨펌] [H:법무] [H:법무] 수락(총괄) — 라이선스 문구를 정해야 함. " + LONG,
         "status": "due", "due_ts": "2026-10-20T09:00:00", "has_result": False},
        {"id": "20261027-000001-002", "message": "[컨펌] [H:없는분류] 배포 승인 부탁 " + LONG, "status": "in_progress",
         "due_ts": NOW - 100, "has_result": True},
        {"id": "20261027-000002-003", "message": "[컨펌] [H:파괴] 브랜치 삭제 승인", "status": "due",
         "due_ts": NOW - 100000, "has_result": False},
    ]
    bots["fbot-dev-7"]["asking"] = [{"id": "q1", "asker": "fbot-dev-7", "asker_title": "cg 개발핀봇", "to_bot": "fbot-lead-7",
                                     "to_title": "cg 팀장핀봇", "answer_here": False, "body": "어느 쪽으로? " + LONG,
                                     "options": ["가", "나"], "task": "", "dispatch": "", "ts": NOW - 20}]
    bots["fbot-lead-7"]["questions"] = list(bots["fbot-dev-7"]["asking"])
    dispatch = [
        {"job_id": "fbotdisp-1-aa", "src": "fbot-lead-7", "dst": "fbot-dev-7", "issue": "Issue1", "role": "developer",
         "status": "open", "sign": "⏳", "ts": NOW - 50, "recent": True, "problem": False, "parent": None,
         "parent_via": "", "task_ref": "", "cwd": "/x", "blocked_by": "", "note": ""},
        {"job_id": "fbotdisp-2-bb", "src": "fbot-lead-7", "dst": "fbot-qa-9t", "issue": "Issue2 " + LONG, "role": "qa",
         "status": "blocked", "sign": "⛔", "ts": NOW - 400, "recent": True, "problem": True, "parent": None,
         "parent_via": "", "task_ref": "", "cwd": "", "blocked_by": "worker_died", "note": "워커 사망 " + LONG},
        {"job_id": "fbotdisp-3-cc", "src": "fbot-lead-7", "dst": "fbot-qa-9t", "issue": "Issue3", "role": "qa",
         "status": "blocked", "sign": "⛔", "ts": NOW - 300, "recent": True, "problem": True, "parent": None,
         "parent_via": "", "task_ref": "", "cwd": "", "blocked_by": "", "note": "사유"},
        {"job_id": "fbotdisp-4-dd", "src": "fbot-chief", "dst": "fbot-lead-7", "issue": "끝난 일", "role": "lead",
         "status": "done", "sign": "✓", "ts": NOW - 9000, "recent": False, "problem": False, "parent": None,
         "parent_via": "", "task_ref": "", "cwd": "", "blocked_by": "", "note": ""},
    ]
    events = [{"ts": NOW - i * 10, "bot": "fbot-dev-7", "type": t, "id": f"ev{i}", "by_session": "S",
               "detail": f"fbotreq-123-abc 를 fbot-dev-7 가 처리 {LONG}", "ref": "fbotdisp-1-aa" if i == 0 else ""}
              for i, t in enumerate(["dispatch", "launch-perm", "wake", "body-open", "state:working", "done"] * 8)]
    scopes = [
        {"prj": None, "title": "본사", "depts": [{"id": "d", "label": "부서", "seats": [
            {"addr": "a", "id": "i", "role": "chief", "reports_to": "", "source": "central", "vacant": False, "bot_id": "fbot-chief"}]}],
         "seats": 1, "formed": True, "formed_reason": "", "idle_days": None, "disbanded_at": None},
        {"prj": 7, "title": "cg", "depts": [{"id": "d", "label": "부서", "seats": [
            {"addr": "b", "id": "j", "role": "lead", "reports_to": "", "source": "central", "vacant": False, "bot_id": "fbot-lead-7"},
            {"addr": "c", "id": "k", "role": "developer", "reports_to": "", "source": "central", "vacant": True, "bot_id": ""}]}],
         "seats": 2, "formed": True, "formed_reason": "", "idle_days": 0.5, "disbanded_at": None},
        {"prj": 55, "title": "본사", "depts": [{"id": "d", "label": "부서", "seats": [
            {"addr": "e", "id": "m", "role": "advisor", "reports_to": "", "source": "central", "vacant": False, "bot_id": "fbot-gone"}]}],
         "seats": 1, "formed": False, "formed_reason": "해산", "idle_days": 12.0, "disbanded_at": NOW - 86400},
        {"prj": "9t", "title": "t9", "depts": [{"id": "d", "label": "부서", "seats": [
            {"addr": "f", "id": "n", "role": "qa", "reports_to": "", "source": "central", "vacant": False, "bot_id": "fbot-qa-9t"}]}],
         "seats": 1, "formed": True, "formed_reason": "", "idle_days": 1.0, "disbanded_at": None},
    ]
    inbox = [
        {"id": "ib1", "owner": "fbot-chief", "owner_title": "총괄핀봇", "from": "fbot-lead-7", "body": "상신 요청\n둘째 줄 " + LONG,
         "ts": NOW - 60, "escalated": True},
        {"id": "ib2", "owner": "fbot-chief", "owner_title": "총괄핀봇", "from": "x", "body": "일반", "ts": NOW - 70, "escalated": False},
    ]
    return {
        "generated": NOW,
        "summary": {"working": 2, "waiting_input": 0, "waiting_child": 1, "checkin": 1, "checkout": 1,
                    "open_dispatch": 1, "events_24h": 48, "seats": 5, "vacant": 1, "decisions": 3, "questions": 1},
        "scopes": scopes, "bots": bots, "inbox": inbox, "dispatch": dispatch,
        "jobs": {f"j{i}": {"id": f"j{i}", "kind": "dispatch"} for i in range(50)},
        "timeline": {}, "events": events, "cascade": {"roots": [], "nodes": []},
        "deadlocks": {"orphaned": [], "stale": [], "cycles": [], "spawning": [], "waiting_child": [],
                      "child_held": [{"job_id": "fbotdisp-5-ee", "src": "fbot-chief", "dst": "fbot-lead-7",
                                      "issue": "하위 진행 중", "why": "하위 진행 중 " + LONG, "ts": NOW - 500}]},
        "org_available": True, "org_reason": "", "legacy": {"hires": [], "roots": [], "root_filter": ""},
        "labels": {"state": {"checkin": "출근중", "working": "작업중", "waiting_input": "수신대기",
                             "waiting_child": "완료대기", "checkout": "퇴근"},
                   "emoji": {"working": "🟢"}, "sign": {"done": "✓", "open": "⏳", "blocked": "⛔"}},
    }


def walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk_keys(v)


def main():
    import fbot_map_v2 as m
    v1 = make_v1()
    names = {"7": "cg", "55": "claude", "9t": "qa9t"}
    v2 = m.build(v1, now=NOW, scope={"prj": None, "root": None}, prj_names=names)

    print("[봉투]")
    check("schema fbot-map/2", v2["schema"] == "fbot-map/2")
    check("generated = now", v2["generated"] == NOW)
    check("scope 가 요청 범위", v2["scope"] == {"prj": None, "root": None})
    check("degraded 빈 배열 · stale False · error 없음",
          v2["degraded"] == [] and v2["stale"] is False and v2.get("error") is None)
    check("seq = 마지막 원장 이벤트 시각(응답 시각 아님)", isinstance(v2["seq"], int) and 0 < v2["seq"] <= NOW)
    check("검증기 위반 0", m.validate(v2) == [])

    print("[D7 — 세션 내부·무거운 필드 무노출]")
    keys = set(walk_keys(v2))
    for bad in ("session_id", "tmux_target", "icon_uri", "color", "sessions", "bodies", "lease_expires", "cascade", "jobs", "timeline", "legacy"):
        check(f"금지 키 없음: {bad}", bad not in keys)
    check("v1 비밀 문자열이 어디에도 없음", "SESSION-SECRET-1" not in json.dumps(v2, ensure_ascii=False))

    print("[counts]")
    c = v2["counts"]
    check("decisions 3 · questions 1 · my_turn 4", (c["decisions"], c["questions"], c["my_turn"]) == (3, 1, 4))
    check("escalations 1 (escalated 만)", c["escalations"] == 1)
    check("stuck 2 · held 1", c["stuck"] == 2 and len(v2["held"]) == 1)
    check("active 4 (checkout 제외) · bots_total 5 · checked_out 1", (c["active"], c["bots_total"], c["checked_out"]) == (4, 5, 1))
    check("working·waiting_child·open_dispatch 는 v1 summary", (c["working"], c["waiting_child"], c["open_dispatch"]) == (2, 1, 1))
    check("seats·vacant", (c["seats"], c["vacant"]) == (5, 1))
    check("events_24h 는 events 상한(200) 미달이면 capped False", c["events_24h"] == 48 and c["events_24h_capped"] is False)

    print("[my_turn.decisions]")
    ds = v2["my_turn"]["decisions"]
    check("overdue 큰 순 정렬", [d["id"] for d in ds][0] == "20261026-231728-001"
          and [d["overdue_s"] for d in ds] == sorted((d["overdue_s"] for d in ds), reverse=True))
    d0 = ds[0]
    check("h_class 중복 표기는 1개로 파싱", d0["h_class"] == "법무")
    check("닫힌 집합 밖 h_class 는 None", next(d for d in ds if d["id"] == "20261027-000001-002")["h_class"] is None)
    check("ISO due_ts → epoch int", isinstance(d0["due_ts"], int) and d0["due_ts"] < NOW)
    check("overdue_s = generated - due_ts", d0["overdue_s"] == NOW - d0["due_ts"])
    check("title ≤ 64 · ask ≤ 140", all(len(d["title"]) <= 64 and len(d["ask"]) <= 140 for d in ds))
    check("title 에서 [컨펌]·[H:…]·수락(총괄) 접두 제거", d0["title"].startswith("라이선스"))
    check("원천 없는 title 은 title_source=heuristic", all(d["title_source"] == "heuristic" for d in ds))
    check("options 기본 빈 배열 · status 닫힌 집합", all(d["options"] == [] and d["status"] in ("due", "in_progress") for d in ds))
    check("has_result 보존", next(d for d in ds if d["id"] == "20261027-000001-002")["has_result"] is True)
    q = v2["my_turn"]["questions"]
    check("questions 는 asking·questions 를 id 로 1건", len(q) == 1 and q[0]["id"] == "q1" and q[0]["owner"] == "fbot-dev-7")
    check("questions 도 decisions 와 같은 형태(title·ask·options·overdue_s)",
          all(k in q[0] for k in ("title", "ask", "options", "overdue_s", "due_ts", "status", "has_result"))
          and q[0]["options"][0] == {"label": "가", "recommended": False})
    es = v2["my_turn"]["escalations"]
    check("escalations 는 escalated 만 · summary 첫 줄 ≤120", len(es) == 1 and "\n" not in es[0]["summary"] and len(es[0]["summary"]) <= 120
          and es[0]["from"] == "fbot-lead-7")

    print("[stuck · held]")
    st = v2["stuck"]
    check("blocked 만 · ts 내림차순", [s["job"] for s in st] == ["fbotdisp-3-cc", "fbotdisp-2-bb"])
    kinds = {s["job"]: s["kind"] for s in st}
    check("kind: worker_died 보존 · 빈 blocked_by → blocked", kinds == {"fbotdisp-2-bb": "worker_died", "fbotdisp-3-cc": "blocked"})
    acts = {s["job"]: s["actions"] for s in st}
    check("actions 서버 판정(C7): worker_died 만 reassign", "reassign" in acts["fbotdisp-2-bb"] and "reassign" not in acts["fbotdisp-3-cc"])
    check("모든 stuck 에 open·cancel 허용", all({"open", "cancel"} <= set(a) for a in acts.values()))
    check("stuck issue ≤70 · note ≤80", all(len(s["issue"]) <= 70 and len(s["note"]) <= 80 for s in st))
    check("held why ≤ 40", len(v2["held"][0]["why"]) <= 40 and v2["held"][0]["job"] == "fbotdisp-5-ee")

    print("[bots_active]")
    ba = v2["bots_active"]
    check("checkout 제외 4명", {b["bot_id"] for b in ba} == {"fbot-chief", "fbot-lead-7", "fbot-dev-7", "fbot-qa-9t"})
    check("정렬: working → waiting_child → checkin, 같으면 last_active 내림",
          [b["bot_id"] for b in ba] == ["fbot-dev-7", "fbot-chief", "fbot-lead-7", "fbot-qa-9t"])
    check("prj 는 문자열 또는 None (C8)", all(b["prj"] is None or isinstance(b["prj"], str) for b in ba))
    check("task ≤100 · directing issue ≤60", all(len(b["task"]) <= 100 for b in ba)
          and all(len(x["issue"]) <= 60 for b in ba for x in b["directing"]))
    check("directing 은 job·to·issue·ts 만", set(next(b for b in ba if b["bot_id"] == "fbot-lead-7")["directing"][0]) == {"job", "to", "issue", "ts"})

    print("[teams]")
    tm = v2["teams"]
    check("prj 문자열화", [t["prj"] for t in tm if t["prj"] is not None] and all(t["prj"] is None or isinstance(t["prj"], str) for t in tm))
    check("정렬: 편성 먼저 → active 내림", [t["formed"] for t in tm] == sorted((t["formed"] for t in tm), reverse=True))
    t55 = next(t for t in tm if t["prj"] == "55")
    check("teams.title 은 레지스트리 이름으로 정정(본사 오표기 해소)", t55["title"] == "claude")
    check("레지스트리에 없는 prj 는 scopes title 유지 · prj None 은 본사", next(t for t in tm if t["prj"] is None)["title"] == "본사")
    t7 = next(t for t in tm if t["prj"] == "7")
    check("seats·vacant·active 집계", (t7["seats"], t7["vacant"], t7["active"]) == (2, 1, 1))
    check("teams 에 depts 없음(org.json 소관)", all("depts" not in t for t in tm))
    check("해산 팀 active 0 (퇴근 봇은 안 센다)", t55["active"] == 0 and t55["formed"] is False)

    print("[activity]")
    ac = v2["activity"]
    check("최대 30건 · ts 내림차순", len(ac) == 30 and [a["ts"] for a in ac] == sorted((a["ts"] for a in ac), reverse=True))
    check("시스템 이벤트 visible False", all(a["visible"] is False for a in ac if a["type"] in ("launch-perm", "wake", "body-open")))
    check("사용자 이벤트 visible True", all(a["visible"] is True for a in ac if a["type"] in ("dispatch", "done", "state:working")))
    check("내부 id(fbotreq-…) 제거 · 봇 id 는 title 로 치환", all("fbotreq-" not in a["detail"] and "fbot-dev-7" not in a["detail"] for a in ac)
          and "cg 개발핀봇" in ac[0]["detail"])
    check("bot_title 행에 포함 · detail ≤90", all(a["bot_title"] == "cg 개발핀봇" and len(a["detail"]) <= 90 for a in ac))
    check("ref 없으면 None", ac[1]["ref"] is None and ac[0]["ref"] == "fbotdisp-1-aa")

    print("[links · labels]")
    check("links 템플릿: 기존 4종 포함(리뷰 4종은 663_11_3 ⓑ 가 추가)", {"bot", "flow", "ledger", "org"} <= set(v2["links"]))
    lb = v2["labels"]
    check("labels 는 v1 state·emoji·sign 을 그대로 + 사전 4종",
          lb["state"]["working"] == "작업중" and all(k in lb for k in ("role", "h_class", "stuck_kind", "event_type")))
    check("labels.role 에 chief·lead 한글", lb["role"].get("chief") and lb["role"].get("lead"))

    print("[크기 예산 — 실서버 규모(봇 416·배분 2252·아이콘 177KB)]")
    big = copy.deepcopy(v1)
    for i in range(400):
        big["bots"][f"fbot-x{i}"] = dict(big["bots"]["fbot-gone"], bot_id=f"fbot-x{i}", icon_uri="data:image/svg+xml;base64," + "B" * 440)
    big["dispatch"] = big["dispatch"] + [dict(big["dispatch"][3], job_id=f"fbotdisp-{i}-zz") for i in range(2248)]
    raw1 = len(json.dumps(big, ensure_ascii=False).encode())
    big2 = m.build(big, now=NOW, prj_names=names)
    raw2 = len(json.dumps(big2, ensure_ascii=False, separators=(",", ":")).encode())
    check(f"v1 {raw1 // 1024}KB → v2 {raw2 // 1024}KB ≤ 100KB", raw2 <= 100 * 1024 and raw1 > 10 * raw2)
    check("대형 입력도 검증기 위반 0", m.validate(big2) == [])
    check("stuck 은 막힌 것만(이력 2250건이 안 실림)", len(big2["stuck"]) == 2)

    print("[검증기가 위반을 red 로 잡는다 (C3·C4·C8·D7)]")
    def mutate(fn):
        x = copy.deepcopy(v2)
        fn(x)
        return m.validate(x)
    check("모르는 state", mutate(lambda x: x["bots_active"][0].update(state="sleeping")) != [])
    check("모르는 stuck.kind", mutate(lambda x: x["stuck"][0].update(kind="weird")) != [])
    check("모르는 h_class", mutate(lambda x: x["my_turn"]["decisions"][0].update(h_class="신비")) != [])
    check("모르는 event type", mutate(lambda x: x["activity"][0].update(type="nope")) != [])
    check("title 길이 초과", mutate(lambda x: x["my_turn"]["decisions"][0].update(title="가" * 65)) != [])
    check("prj 가 int (C8)", mutate(lambda x: x["teams"][0].update(prj=7)) != [])
    check("금지 키 session_id 혼입", mutate(lambda x: x["bots_active"][0].update(session_id="s")) != [])
    check("필수 키 누락(schema)", mutate(lambda x: x.pop("schema")) != [])
    check("시간이 문자열(C2)", mutate(lambda x: x["activity"][0].update(ts="2026-10-29")) != [])
    check("recommended 2개", mutate(lambda x: x["my_turn"]["decisions"][0].update(
        options=[{"label": "a", "recommended": True}, {"label": "b", "recommended": True}])) != [])

    print("[v1 실패 → v2 error 봉투 (전체 실패만 error)]")
    ev = m.build({"generated": NOW, "error": "registry 읽기 실패", "summary": {}, "scopes": [], "bots": {}, "dispatch": []}, now=NOW)
    check("error {code,message}", ev["error"]["code"] and "registry" in ev["error"]["message"])
    check("error 봉투도 검증 통과 · 구획은 비어 있음",
          m.validate(ev) == [] and ev["stuck"] == [] and ev["bots_active"] == [] and ev["counts"]["active"] == 0)
    od = copy.deepcopy(v1)
    od["org_available"] = False
    od["org_reason"] = "registry 없음"
    ov = m.build(od, now=NOW)
    check("조직 원천 실패는 degraded=[teams] 로 부분 실패", ov["degraded"] == ["teams"] and ov.get("error") is None)

    print("[서버 연결 — ?v=2 만 v2, 기본 v1]")
    import server
    orig = server._fbot_board_data
    try:
        server._fbot_board_data = lambda root="", org_prj=None: copy.deepcopy(v1)
        b1 = server._fbot_map_json_payload("", None, "")
        b2 = server._fbot_map_json_payload("", None, "2")
        check("v 없음 → v1 그대로(jobs·cascade 포함)", "jobs" in b1 and "schema" not in b1)
        check("v=2 → v2 (schema·검증 통과)", b2.get("schema") == "fbot-map/2" and m.validate(b2) == [])
        check("v=2 범위 echo: root·prj", server._fbot_map_json_payload("fbot-lead-7", "7", "2")["scope"] == {"prj": "7", "root": "fbot-lead-7"})

        def boom(root="", org_prj=None):
            raise RuntimeError("원장 잠김")
        server._fbot_board_data = boom
        e1 = server._fbot_map_json_payload("", None, "")
        e2 = server._fbot_map_json_payload("", None, "2")
        check("v1 예외는 기존 fail-soft(error 문자열)", e1.get("error") == "원장 잠김" and e1["bots"] == {})
        check("v2 예외는 error 봉투 + 검증 통과", e2["schema"] == "fbot-map/2" and e2["error"]["message"] == "원장 잠김" and m.validate(e2) == [])
    finally:
        server._fbot_board_data = orig
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py"), encoding="utf-8").read()
    check("핸들러가 v 쿼리를 읽어 payload 함수에 위임", '_fbot_map_json_payload(root, org_prj' in src)

    print(f"\n결과: PASS {PASS} · FAIL {FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
