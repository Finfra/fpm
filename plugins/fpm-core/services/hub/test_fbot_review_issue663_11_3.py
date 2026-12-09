#!/usr/bin/env python3
# test_fbot_review_issue663_11_3.py — Issue663_11_3 ⓐ 회귀 테스트 (격리 배분 diff 리뷰 payload 계약 `fbot-review/1`)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 짝: test_fbot_map_sub_issue663_11_2.py (같은 ETag/304·임시 포트 서버 패턴)
# 왜: 격리 배분(네이티브 worktree) 결과를 한 화면에서 보고 승인·반려·재배분하는 화면의 데이터 계약을 코드로 먼저 고정한다.
#   prj3#Issue1191(원천 공급)과 663_11_3 ⓑ(화면)가 서로를 기다리는 순환을 «계약 우선» 으로 끊는 단계다.
#   정본 계약: _doc_work/design/diff-review/data-contract.md (prj7 Req28 반환물). 지키는 것:
#     ① 검증기 — 필수 키·닫힌 집합·길이 상한·합계 일치·정렬·금지 키·크기 예산 (fixture 2종이 골든)
#     ② 판정 일관성(계약 §8 핵심) — actions.enabled·verdict.blockers 는 서버가 판정(R1), 화면이 조합하지 않는다
#     ③ 쓰기 전 검사 — head_moved·already_decided·권한 403·412·note/ack 422 (실행기·인증은 test_fbot_review_exec_issue663_11_3.py)
#     ④ 저장소(manifest 자리) 읽기 — 목록·요약·diff, 경로 순회 차단, 점검은 읽기 전용
#     ⑤ HTTP 라우트 — 임시 포트 서버에서 200/304/404/400/403/409/412/422 (결정 POST 는 D-R1 인증 헤더를 붙여 검사 단계만 — 실행에 닿는 요청은 여기서 보내지 않는다)
#   운영 hub(9876)·실제 작업트리는 건드리지 않는다 — fixture 디렉터리 + 임시 포트(127.0.0.1:0) 서버만.
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_review_issue663_11_3.py
import copy
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FIX = os.path.join(HERE, "fixtures", "fbot-review")
READY = "fbotdisp-1793273000-a1c9e2d4"
BLOCKED = "fbotdisp-1793273000-b7e03f19"
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {str(detail)[:240]}")


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def kb(o):
    return len(json.dumps(o, ensure_ascii=False).encode("utf-8")) / 1024


def main():
    import fbot_review as r

    ready, blocked = load(READY + ".json"), load(BLOCKED + ".json")
    diffs = load(READY + ".diff.json")
    golden_list = load("_golden.reviews.list.json")

    print("[검증기 — fixture 골든]")
    check("ready 요약 통과", r.validate_review(ready) == [], r.validate_review(ready))
    check("blocked 요약 통과", r.validate_review(blocked) == [], r.validate_review(blocked))
    check("schema 상수", r.SCHEMA == "fbot-review/1" and r.LIST_SCHEMA == "fbot-review-list/1")
    check("diff 6파일 전부 통과", all(r.validate_diff(v, ready) == [] for v in diffs.values()),
          [r.validate_diff(v, ready) for v in diffs.values()])
    gl = copy.deepcopy(golden_list)
    for row in gl["rows"]:
        row.pop("_synthetic", None)
    check("목록 골든 통과(합성 표지 제외)", r.validate_list(gl) == [], r.validate_list(gl))
    check("요약 ≤ 40KB · 목록 ≤ 20KB · diff ≤ 80KB", kb(ready) <= 40 and kb(blocked) <= 40 and kb(gl) <= 20
          and all(kb(v) <= 80 for v in diffs.values()))
    check("모르는 객체는 오류", r.validate_review([]) != [] and r.validate_review({}) != [])

    def bad(mut, why, base=ready):
        o = copy.deepcopy(base)
        mut(o)
        errs = r.validate_review(o)
        check(f"red — {why}", errs != [], "검증기가 통과시킴")
        return errs

    print("[검증기 — 닫힌 집합·형태 위반은 red]")
    bad(lambda o: o["review"].__setitem__("state", "weird"), "review.state 닫힌 집합")
    bad(lambda o: o["review"].__setitem__("authority", "boss"), "authority 닫힌 집합")
    bad(lambda o: o["files"][0].__setitem__("kind", "binaryish"), "files.kind 닫힌 집합")
    bad(lambda o: o["files"][0].__setitem__("apply", "ftp"), "files.apply 닫힌 집합")
    bad(lambda o: o["tests"]["rows"][0].__setitem__("red_first", "maybe"), "rows.red_first 닫힌 집합")
    bad(lambda o: o["tests"]["rows"][0].__setitem__("result", "ok"), "rows.result 닫힌 집합")
    bad(lambda o: o["merge"].__setitem__("method", "rebase"), "merge.method 닫힌 집합")
    bad(lambda o: o["scope"].__setitem__("verdict", "maybe"), "scope.verdict 닫힌 집합")
    bad(lambda o: o["verdict"]["blockers"].append("because"), "blockers 닫힌 집합")
    bad(lambda o: o["actions"][0]["requires_ack"].append("trust_me"), "requires_ack 닫힌 집합")
    bad(lambda o: o["job"].__setitem__("status", "weird"), "job.status 닫힌 집합")
    bad(lambda o: o["isolation"].__setitem__("engine", "docker"), "isolation.engine 닫힌 집합")
    bad(lambda o: o.__setitem__("degraded", ["tests", "weird"]), "degraded 닫힌 집합")
    bad(lambda o: o["review"].__setitem__("h_class", "잡일"), "h_class 닫힌 10종")
    bad(lambda o: o.__setitem__("extra", 1), "최상위에 모르는 키")
    bad(lambda o: o["files"][0].pop("symbols"), "files 필수 키 누락")
    bad(lambda o: o["files"][0].__setitem__("symbols", list("abcdef")), "symbols 최대 5개")
    bad(lambda o: o["tests"]["rows"][0].__setitem__("note", "x" * 121), "row.note ≤ 120자")
    bad(lambda o: o["job"].__setitem__("title", "x" * 121), "job.title ≤ 120자")
    bad(lambda o: o["job"]["report"].__setitem__("text", "x" * 601), "report.text ≤ 600자")
    bad(lambda o: o["job"].__setitem__("prj", 1), "prj 는 문자열(C8)")
    bad(lambda o: o.__setitem__("generated", "now"), "시간은 epoch int(C2)")
    bad(lambda o: o["isolation"].__setitem__("head_sha", "abc"), "sha 는 8자")

    print("[검증기 — 비밀·경로 최소 노출(R7)]")
    bad(lambda o: o["isolation"].__setitem__("path_hint", "$HOME/_git/___pm/.claude/worktrees/x"), "path_hint 절대경로 금지")
    bad(lambda o: o["job"].__setitem__("session_id", "S-1"), "session_id 금지")
    bad(lambda o: o["isolation"].__setitem__("tmux_target", "pm:1.1"), "tmux_target 금지")

    print("[검증기 — 합계·정렬·판정 일관성(계약 §8)]")
    bad(lambda o: o["stats"].__setitem__("add", o["stats"]["add"] + 1), "stats.add ≠ Σ files")
    bad(lambda o: o["stats"].__setitem__("files", 99), "stats.files ≠ 파일 수")
    bad(lambda o: o["tests"].__setitem__("pass", o["tests"]["pass"] + 1), "tests.pass 합계")
    bad(lambda o: o["tests"]["rows"].reverse(), "rows 정렬(fail→partial→skip→pass)", base=blocked)
    bad(lambda o: o["files"].reverse(), "files 정렬(C6)")
    bad(lambda o: o["actions"].reverse(), "actions 순서 고정(승인·재배분·반려)")
    bad(lambda o: o["actions"][0].__setitem__("enabled", False), "approve 판정이 서버 계산과 다름(R1)")
    bad(lambda o: o["actions"][0].__setitem__("enabled", True), "blocked 인데 approve 켜짐 ①", base=blocked)
    bad(lambda o: o["verdict"].__setitem__("can_approve", True), "can_approve ↔ approve.enabled", base=blocked)
    bad(lambda o: o["verdict"]["blockers"].remove("tests_fail"), "blockers 가 서버 계산과 다름", base=blocked)
    bad(lambda o: o["actions"][0].__setitem__("reason", None), "비활성인데 reason 없음", base=blocked)

    def stale(o):                       # ② 테스트가 다른 커밋에서 돌았다 → stale·승인 불가
        o["tests"]["tested_sha"] = "deadbeef"
    errs = bad(stale, "② tested_sha ≠ head_sha 인데 verdict=pass 주장")

    def stale_ok(o):
        stale(o)
        o["tests"]["verdict"] = "stale"
        o["verdict"]["tests"] = "stale"
        o["verdict"]["blockers"] = ["tests_stale"]
        o["verdict"]["can_approve"] = False
        o["actions"][0].update(enabled=False, reason="테스트가 현재 커밋(head)이 아닌 시점의 결과")
    o = copy.deepcopy(ready)
    stale_ok(o)
    check("② stale 로 맞춰 쓰면 통과(승인 불가)", r.validate_review(o) == [], r.validate_review(o))

    def no_tests(o):                    # ③ R3 — 알 수 없음은 통과가 아니다
        o["tests"] = None
    bad(no_tests, "③ tests=null 인데 verdict.tests 가 none 이 아님")
    o = copy.deepcopy(ready)
    j_actions, j_verdict = r.judge(dict(o, tests=None))
    check("③ tests=null → 판정 none·tests_none·승인 불가(R3)", j_verdict["tests"] == "none" and "tests_none" in j_verdict["blockers"]
          and j_verdict["can_approve"] is False and j_actions[0]["enabled"] is False, (j_verdict, j_actions[0]))
    o["tests"] = None
    o["verdict"], o["actions"] = j_verdict, j_actions
    check("③ tests=null 로 맞춰 쓰면 통과", r.validate_review(o) == [], r.validate_review(o))

    def overlap(o):                     # ④ 공유 트리 겹침 하나면 승인 불가
        o["merge"]["worktree_overlap"] = [o["files"][0]["path"]]
    bad(overlap, "④ worktree_overlap 인데 승인 가능 주장")
    _, jv = r.judge(dict(copy.deepcopy(ready), merge=dict(ready["merge"], worktree_overlap=["x.py"])))
    check("④ overlap 목록 하나로 worktree_overlap 차단", "worktree_overlap" in jv["blockers"] and not jv["can_approve"], jv)

    def ledger_conflict(o):             # ⑤ 장부 파일은 충돌 판정에서 빠진다
        led = [f for f in o["files"] if f["kind"] == "ledger"][0]
        o["merge"]["conflicts"].append(led["path"])
        led["conflict"] = True
    errs = bad(ledger_conflict, "⑤ ledger 파일이 merge.conflicts 에 들어감")
    check("⑤ 오류가 ledger 충돌을 직접 지목", any("ledger" in e for e in errs), errs)
    bad(lambda o: [f for f in o["files"] if f["kind"] == "ledger"][0].__setitem__("apply", "git"), "ledger↔issue-tx 짝")
    bad(lambda o: o["files"][0].__setitem__("conflict", True), "files.conflict ↔ merge.conflicts")

    def parent_mismatch(o):             # ⑥ closes_parent ↔ open_children
        o["issue"]["parent"]["open_children"] = []
    bad(parent_mismatch, "⑥ open_children 비었는데 closes_parent=false")
    o = copy.deepcopy(ready)
    o["issue"]["parent"]["open_children"] = []
    o["issue"]["close_plan"]["closes_parent"] = True
    o["actions"], o["verdict"] = r.judge(o)
    check("⑥ 마지막 서브면 closes_parent=true + approve 가 closes_parent ack 요구",
          r.validate_review(o) == [] and o["actions"][0]["requires_ack"] == ["closes_parent"], (r.validate_review(o), o["actions"][0]))

    print("[판정 — judge 가 fixture 의 서버 값을 재현한다]")
    for name, doc in (("ready", ready), ("blocked", blocked)):
        ja, jv = r.judge(doc)
        check(f"{name}: actions 3개 순서·enabled·reason·ack 재현",
              [(a["id"], a["enabled"], a["reason"], a["requires_ack"], a["needs_note"]) for a in ja]
              == [(a["id"], a["enabled"], a["reason"], a["requires_ack"], a["needs_note"]) for a in doc["actions"]],
              [(a["id"], a["enabled"], a["reason"]) for a in ja])
        check(f"{name}: verdict 3칸·can_approve·blockers 재현", jv == doc["verdict"], jv)
    ja, _ = r.judge(ready, caller="lead")
    check("호출자 lead 는 lead 건 승인 가능", ja[0]["enabled"])
    h = copy.deepcopy(ready)
    h["review"]["authority"] = "human"
    ja, jv = r.judge(h, caller="lead")
    check("lead 가 human 건은 승인 불가 · blockers=authority · 이유에 human",
          not ja[0]["enabled"] and jv["blockers"] == ["authority"] and "human" in ja[0]["reason"], (jv, ja[0]))
    m2 = copy.deepcopy(ready)
    m2["review"]["state"] = "merged"
    ja, jv = r.judge(m2)
    check("merged 면 승인·재배분·반려 전부 비활성 · not_ready", not any(a["enabled"] for a in ja) and "not_ready" in jv["blockers"], jv)
    m3 = copy.deepcopy(ready)
    m3["issue"]["section"] = "✅ 완료"
    m3["isolation"]["exists"] = False
    _, jv = r.judge(m3)
    check("issue_not_open · isolation_missing 차단", {"issue_not_open", "isolation_missing"} <= set(jv["blockers"]), jv)
    m4 = copy.deepcopy(ready)
    m4["merge"]["verdict"] = "behind"
    ja, _ = r.judge(m4)
    check("behind 는 승인 가능 + merge_behind 확인(ack) 요구", ja[0]["enabled"] and ja[0]["requires_ack"] == ["merge_behind"], ja[0])
    m5 = copy.deepcopy(blocked)
    check("blocked 의 reassign 메모 초안은 실패 행·충돌·명세 밖에서 만든다",
          all(s in (r.suggest_note(m5) or "") for s in ("충돌", "server.py")) and len(r.suggest_note(m5)) <= 400, r.suggest_note(m5))
    check("ready 는 메모 초안 없음(고칠 것이 없다)", r.suggest_note(ready) is None)
    drift = copy.deepcopy(ready)
    stale(drift)                        # 테스트 sha 만 바뀌고 판정 필드는 pass 로 남은 저장본
    fixed = r.finalize(drift)
    check("finalize — 저장된 판정이 어긋나 있어도 서버 계산으로 덮어쓴다(stale→tests_stale)",
          fixed["tests"]["verdict"] == "stale" and fixed["verdict"]["blockers"] == ["tests_stale"] and r.validate_review(fixed) == [],
          (fixed["verdict"], r.validate_review(fixed)))
    tamper = copy.deepcopy(blocked)
    tamper["verdict"]["can_approve"] = True
    tamper["actions"][0]["enabled"] = True
    check("finalize — 변조된 can_approve/enabled 를 되돌린다(R1)", r.finalize(tamper)["verdict"]["can_approve"] is False
          and r.finalize(tamper)["actions"][0]["enabled"] is False)

    print("[쓰기 전 검사 — check_decision_request]")
    ok_req = dict(action="approve", expected_head=ready["isolation"]["head_sha"], idempotency_key="idem-key-test", actor="human", ack=[], note=None)

    def req(rv=ready, **kw):
        q = dict(ok_req)
        q.update(kw)
        return r.check_decision_request(rv, q)
    s, b = req()
    check("정상 승인 요청 → 200 검증 통과", s == 200 and b["accepted"] is True and b["action"] == "approve", (s, b))
    check("expected_head 불일치 → 409 head_moved", req(expected_head="deadbeef")[0] == 409 and req(expected_head="deadbeef")[1]["error"]["code"] == "head_moved")
    mm = copy.deepcopy(ready)
    mm["review"]["state"] = "merged"
    check("이미 처리됨 → 409 already_decided", req(mm)[0] == 409 and req(mm)[1]["error"]["code"] == "already_decided")
    s, b = req(blocked, expected_head=blocked["isolation"]["head_sha"], ack=["scope_out_of_spec"])
    check("approve 비활성 → 412 precondition_failed + reasons(blockers)", s == 412 and b["error"]["code"] == "precondition_failed"
          and b["reasons"] == blocked["verdict"]["blockers"], (s, b))
    check("재배분은 메모 필수 → 422 note_required", req(action="reassign")[0] == 422 and req(action="reassign")[1]["error"]["code"] == "note_required")
    check("반려 메모 공백 → 422 note_required", req(action="reject", note="   ")[0] == 422)
    check("메모가 있으면 재배분 통과", req(action="reassign", note="테스트 보강")[0] == 200)
    check("메모 800자 초과 → 400", req(action="reject", note="x" * 801)[0] == 400)
    o = copy.deepcopy(ready)
    o["merge"]["verdict"] = "behind"
    o["actions"], o["verdict"] = r.judge(o)
    s, b = req(o)
    check("requires_ack 누락 → 422 ack_required + missing", s == 422 and b["error"]["code"] == "ack_required" and b["missing"] == ["merge_behind"], (s, b))
    check("ack 를 채우면 통과", req(o, ack=["merge_behind"])[0] == 200)
    hh = copy.deepcopy(ready)
    hh["review"]["authority"] = "human"
    check("팀장 봇이 human 건 승인 → 403 authority", req(hh, actor="fbot-lead-pm")[0] == 403 and req(hh, actor="fbot-lead-pm")[1]["error"]["code"] == "authority")
    check("워커 봇은 어떤 건도 승인 못 한다 → 403", req(actor="fbot-developer-x")[0] == 403)
    check("팀장 봇은 lead 건 승인 가능", req(actor="fbot-lead-pm")[0] == 200)
    check("human 은 human 건 승인 가능", req(hh, actor="human")[0] == 200)
    for bad_req, why in (({"action": "merge"}, "모르는 action"), ({"expected_head": "x"}, "expected_head 형식"),
                         ({"idempotency_key": ""}, "idempotency_key 누락"), ({"actor": ""}, "actor 누락"),
                         ({"ack": "scope_out_of_spec"}, "ack 는 목록"), ({"retry": "merge"}, "retry=merge 는 partial 에서도 재실행 금지"),
                         ({"retry": "ledger"}, "partial 이 아닌데 retry")):
        s, b = req(**bad_req)
        check(f"잘못된 요청 → 4xx — {why}", s in (400, 412) and b.get("error"), (s, b))
    pp = copy.deepcopy(ready)
    pp["review"]["state"] = "partial"
    pp["actions"], pp["verdict"] = r.judge(pp)
    check("partial 에서 retry=ledger 는 통과(완료 단계는 건너뜀)", req(pp, retry="ledger")[0] == 200, req(pp, retry="ledger"))
    check("partial 에서 retry=merge 는 거절(이미 반영됨)", req(pp, retry="merge")[0] == 400)
    check("partial 에서 retry 없는 approve 는 거절", req(pp)[0] == 412)
    check("본문 응답에 절대경로·session_id 없음", "session_id" not in json.dumps(req(blocked)[1]) and "/Users/" not in json.dumps(req(blocked)[1]))

    print("[저장소 — manifest 자리(읽기 전용)]")
    st = r.ReviewStore(FIX)
    check("요약 읽기 + finalize + 검증 통과", r.validate_review(st.get(READY)) == [] and st.get(READY)["verdict"]["can_approve"] is True)
    check("없는 job → None", st.get("fbotdisp-nope") is None)
    for evil in ("../../etc/passwd", "a/b", ".hidden", "", "x" * 200, "a b", "..", "_golden.reviews.list"):
        check(f"경로 순회·부적격 id 차단 {evil[:20]!r}", st.get(evil) is None and st.diff(evil, "x") is None)
    d = st.diff(READY, "tdd/playlist.md")
    check("diff 본문 읽기 · 검증 통과", d and d["path"] == "tdd/playlist.md" and r.validate_diff(d, ready) == [])
    check("요약 files 에 없는 경로는 None(404)", st.diff(READY, "etc/passwd") is None and st.diff(READY, "../x") is None)
    ex = tempfile.mkdtemp(prefix="fbot-review-x-")
    try:
        shutil.copy(os.path.join(FIX, READY + ".json"), ex)
        m = dict(diffs)
        m["secret/not-in-summary.txt"] = dict(diffs["Issue.md"], path="secret/not-in-summary.txt")
        json.dump(m, open(os.path.join(ex, READY + ".diff.json"), "w", encoding="utf-8"), ensure_ascii=False)
        check("diff 맵에 있어도 요약 files 에 없는 경로는 내보내지 않는다", r.ReviewStore(ex).diff(READY, "secret/not-in-summary.txt") is None)
    finally:
        shutil.rmtree(ex, ignore_errors=True)
    check("diff 파일이 없는 job 은 None", st.diff(BLOCKED, blocked["files"][0]["path"]) is None)
    tmp = tempfile.mkdtemp(prefix="fbot-review-")
    try:
        for n in os.listdir(FIX):
            if n.startswith("fbotdisp"):
                shutil.copy(os.path.join(FIX, n), tmp)
        chief = copy.deepcopy(ready)
        chief["job"]["job_id"] = "fbotdisp-1793273000-c05d8a71"
        chief["job"]["report"]["ts"] = ready["job"]["report"]["ts"] - 5000
        chief["review"]["authority"] = "human"
        chief["review"]["h_class"] = "배포"
        chief["issue"]["ref"] = "prj3#Issue1203"
        json.dump(chief, open(os.path.join(tmp, chief["job"]["job_id"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        done = copy.deepcopy(ready)
        done["job"]["job_id"] = "fbotdisp-1793273000-d00e0001"
        done["review"]["state"] = "merged"
        json.dump(done, open(os.path.join(tmp, done["job"]["job_id"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        open(os.path.join(tmp, "fbotdisp-broken.json"), "w").write("{not json")
        before = sorted(os.listdir(tmp))
        s2 = r.ReviewStore(tmp)
        lst = s2.list({}, now=ready["generated"])
        check("목록 검증 통과", r.validate_list(lst) == [], r.validate_list(lst))
        ids = [x["job_id"] for x in lst["rows"]]
        check("기본 state=ready,partial — merged 제외 · 깨진 파일은 건너뜀", len(ids) == 3 and done["job"]["job_id"] not in ids, ids)
        check("정렬 authority(human→lead) → ready_ts 오래된 순", ids[0] == chief["job"]["job_id"], ids)
        check("counts — ready 건수와 권한별", lst["counts"] == {"ready": 3, "human": 1, "lead": 2, "chief": 0}, lst["counts"])
        row = lst["rows"][0]
        check("행에 이름 포함(C5) · 칩 원천 · ready_ts=보고 시각", row["dst_title"] and row["src_title"] and row["tests"] == "pass"
              and row["ready_ts"] == chief["job"]["report"]["ts"] and row["h_class"] == "배포", row)
        check("테스트 실패 건을 위로 올리지 않는다(정렬 계약)", ids.index(BLOCKED) > ids.index(READY) or
              lst["rows"][ids.index(BLOCKED)]["ready_ts"] >= lst["rows"][ids.index(READY)]["ready_ts"])
        check("state 필터 merged", [x["job_id"] for x in s2.list({"state": "merged"}, now=1)["rows"]] == [done["job"]["job_id"]])
        check("authority 필터", [x["job_id"] for x in s2.list({"authority": "human"}, now=1)["rows"]] == [chief["job"]["job_id"]])
        check("prj 필터", s2.list({"prj": "99"}, now=1)["rows"] == [] and len(s2.list({"prj": "1"}, now=1)["rows"]) == 3)
        check("limit", len(s2.list({"limit": "1"}, now=1)["rows"]) == 1)
        for q in ({"limit": "0"}, {"limit": "51"}, {"limit": "x"}, {"state": "weird"}, {"authority": "boss"}):
            try:
                s2.list(q, now=1)
                check(f"잘못된 파라미터 ValueError {q}", False)
            except ValueError:
                check(f"잘못된 파라미터 ValueError {q}", True)
        for i in range(60):
            c = copy.deepcopy(ready)
            c["job"]["job_id"] = f"fbotdisp-1793273000-9{i:07d}"
            c["job"]["title"] = "긴 제목 " * 20
            json.dump(c, open(os.path.join(tmp, c["job"]["job_id"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        big = s2.list({"limit": "50"}, now=1)
        check("행이 많아도 목록 ≤ 20KB · 50행 상한", kb(big) <= 20 and len(big["rows"]) <= 50 and r.validate_list(big) == [], (kb(big), len(big["rows"])))
        check("읽기 전용 — 점검 전후 저장소 파일 목록 같음(깨진 파일 포함)", [n for n in before if n in os.listdir(tmp)] == before)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    missing = r.ReviewStore(os.path.join(FIX, "nope"))
    check("저장소 디렉터리 부재 → 빈 목록(오류 아님) · get None", missing.list({}, now=1)["rows"] == [] and missing.get(READY) is None)

    print("[diff 예산 — fit_diff]")
    huge = {"path": "a.py", "head_sha": "1b122cf5", "hunks_total": 200, "total_lines": 200 * 120, "truncated": False,
            "hunks": [{"old_start": i * 130, "old_lines": 120, "new_start": i * 130, "new_lines": 120, "header": "def f():",
                       "lines": [{"t": "+", "o": None, "n": i * 130 + k, "s": "x" * 380} for k in range(120)]} for i in range(200)]}
    fit = r.fit_diff(copy.deepcopy(huge))
    check("80KB 초과 diff 는 구간 단위로 잘리고 truncated=true", kb(fit) <= 80 and fit["truncated"] is True and 0 < len(fit["hunks"]) < 200
          and fit["hunks_total"] == 200, (kb(fit), len(fit["hunks"])))
    check("자른 diff 도 검증 통과", r.validate_diff(fit, {"files": [{"path": "a.py"}], "isolation": {"head_sha": "1b122cf5"}}) == [])
    small = r.fit_diff(copy.deepcopy(diffs["Issue.md"]))
    check("작은 diff 는 그대로", small == diffs["Issue.md"])
    bd = copy.deepcopy(diffs["Issue.md"])
    bd["hunks"][0]["lines"][0]["t"] = "?"
    check("red — diff 줄 t 닫힌 3종", r.validate_diff(bd, ready) != [])
    bd = copy.deepcopy(diffs["Issue.md"])
    bd["path"] = "elsewhere"
    check("red — diff path 가 요약 files 에 없음", r.validate_diff(bd, ready) != [])
    bd = copy.deepcopy(diffs["Issue.md"])
    bd["head_sha"] = "00000000"
    check("diff head_sha 가 요약과 다르면 오류가 아니라 stale 표지 대상(검증은 통과, 별도 판정)",
          r.diff_is_stale(bd, ready) is True and r.diff_is_stale(diffs["Issue.md"], ready) is False)

    print("[HTTP — 임시 포트 서버 · 라우트·ETag·304·쓰기 전 검사]")
    import server
    orig_dir = getattr(server, "FBOT_REVIEW_DIR", None)
    server.FBOT_REVIEW_DIR = FIX
    srv = server.HubHTTPServer(("127.0.0.1", 0), server.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def call(path, method="GET", body=None, inm=None, headers=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        rq = urllib.request.Request(base + path, data=data, method=method)
        if data is not None:
            rq.add_header("Content-Type", "application/json")
        for hk, hv in (headers or {}).items():
            rq.add_header(hk, hv)
        if inm:
            rq.add_header("If-None-Match", inm)
        try:
            with urllib.request.urlopen(rq, timeout=5) as rs:
                return rs.status, dict(rs.headers), rs.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
    try:
        s, h, b = call(f"/fbot-map/review/{READY}.json")
        j = json.loads(b) if b else {}
        etag = h.get("ETag")
        check("요약 200 · schema · 검증 통과 · ETag · no-cache", s == 200 and j.get("schema") == "fbot-review/1" and r.validate_review(j) == []
              and etag and "no-cache" in h.get("Cache-Control", ""), (s, h))
        s2, h2, b2 = call(f"/fbot-map/review/{READY}.json", inm=etag)
        check("If-None-Match 일치 → 304 · 빈 본문", s2 == 304 and b2 == b"")
        check("blocked 요약 200 · 승인 불가", json.loads(call(f"/fbot-map/review/{BLOCKED}.json")[2])["verdict"]["can_approve"] is False)
        s, _, b = call("/fbot-map/review/fbotdisp-nope.json")
        j = json.loads(b)
        check("없는 job → 404 error.code=job_unknown 봉투", s == 404 and j["error"]["code"] == "job_unknown" and j["schema"] == "fbot-review/1"
              and r.validate_review(j) == [], (s, j))
        check("허용 밖 id → 404", call("/fbot-map/review/a%20b.json")[0] == 404 and call("/fbot-map/review/..%2f..%2fetc.json")[0] == 404)
        s, h, b = call(f"/fbot-map/review/{READY}/diff.json?path=tdd/playlist.md")
        j = json.loads(b)
        check("diff 200 · 검증 통과 · ETag", s == 200 and j["path"] == "tdd/playlist.md" and r.validate_diff(j, ready) == [] and h.get("ETag"), (s, b[:120]))
        check("diff 304", call(f"/fbot-map/review/{READY}/diff.json?path=tdd/playlist.md", inm=h.get("ETag"))[0] == 304)
        check("요약에 없는 경로 → 404 path_unknown", call(f"/fbot-map/review/{READY}/diff.json?path=etc/passwd")[0] == 404
              and json.loads(call(f"/fbot-map/review/{READY}/diff.json?path=etc/passwd")[2])["error"]["code"] == "path_unknown")
        check("path 누락 → 400", call(f"/fbot-map/review/{READY}/diff.json")[0] == 400)
        check("ctx 범위 밖 → 400", call(f"/fbot-map/review/{READY}/diff.json?path=Issue.md&ctx=99")[0] == 400)
        check("diff 원천이 없는 job → 404 diff_unavailable", call(f"/fbot-map/review/{BLOCKED}/diff.json?path={blocked['files'][0]['path']}")[0] == 404)
        s, h, b = call("/fbot-map/reviews.json")
        j = json.loads(b)
        check("목록 200 · 검증 통과 · ETag", s == 200 and r.validate_list(j) == [] and h.get("ETag") and {x["job_id"] for x in j["rows"]} == {READY, BLOCKED}, (s, b[:160]))
        check("목록 잘못된 파라미터 → 400", call("/fbot-map/reviews.json?limit=0")[0] == 400)
        check("기존 v2 라우트 무영향(모르는 하위 경로는 종전처럼 404)", call("/fbot-map/zzz")[0] == 404)
        sess = json.loads(call("/fbot-map/review-session.json")[2])
        auth_h = {"Origin": base, "X-FBot-CSRF": sess.get("token", "")}
        post = lambda job, body: call(f"/fbot-map/review/{job}/decision", "POST", body, headers=auth_h)
        good = dict(ok_req)
        s, _, b = call(f"/fbot-map/review/{READY}/decision", "POST", good)
        j = json.loads(b)
        check("인증(D-R1) 없는 승인은 검사 이전에 403 write_forbidden — 아무것도 실행되지 않는다", s == 403 and j["error"]["code"] == "write_forbidden", (s, b))
        check("head_moved → 409", post(READY, dict(good, expected_head="deadbeef"))[0] == 409)
        check("승인 불가 건 → 412", post(BLOCKED, dict(good, expected_head=blocked["isolation"]["head_sha"], ack=["scope_out_of_spec"]))[0] == 412)
        check("메모 없는 반려 → 422", post(READY, dict(good, action="reject"))[0] == 422)
        check("워커 actor → 403", post(READY, dict(good, actor="fbot-developer-x"))[0] == 403)
        check("모르는 job → 404", post("fbotdisp-nope", good)[0] == 404)
        check("JSON 아닌 본문 → 400", call(f"/fbot-map/review/{READY}/decision", "POST", None, headers=auth_h)[0] == 400)
        check("decision 은 POST 만 — GET 은 404/405", call(f"/fbot-map/review/{READY}/decision")[0] in (404, 405))
        check("응답 본문 어디에도 절대경로·session_id·tmux_target 없음", all(
            ("/Users/" not in call(p)[2].decode() and "session_id" not in call(p)[2].decode() and "tmux_target" not in call(p)[2].decode())
            for p in (f"/fbot-map/review/{READY}.json", f"/fbot-map/review/{BLOCKED}.json", "/fbot-map/reviews.json")))
    finally:
        srv.shutdown()
        srv.server_close()
        if orig_dir is not None:
            server.FBOT_REVIEW_DIR = orig_dir

    print("[정적 — 배선]")
    src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
    check("server.py 가 fbot_review 모듈을 쓴다(판정 단일 지점)", "import fbot_review" in src and "FBOT_REVIEW_DIR" in src)
    check("server.py 에 승인 판정(blockers) 로직을 복제하지 않는다", "tests_stale" not in src and "worktree_overlap" not in src)
    mod = open(os.path.join(HERE, "fbot_review.py"), encoding="utf-8").read()
    check("모듈은 쓰기·git 변경 명령을 호출하지 않는다(읽기 전용)", not any(w in mod for w in ("subprocess", "os.remove", "shutil.rmtree", "os.rename", "git merge", "git checkout")))

    print(f"\n결과: PASS {PASS} · FAIL {FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
