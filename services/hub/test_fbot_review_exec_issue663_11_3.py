#!/usr/bin/env python3
# test_fbot_review_exec_issue663_11_3.py — Issue663_11_3 ⓒ 회귀 테스트 (결정 쓰기 실행기 · D-R1 인증 · D-R6 authority · 실데이터 연결)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 짝: test_fbot_review_issue663_11_3.py(ⓐ 계약) · test_fbot_review_ui_issue663_11_3.py(ⓑ 화면)
# 왜: 지금까지 `POST …/decision` 은 검사만 하고 501 이었다. 실행기를 붙이면서 «첫 쓰기 엔드포인트» 의 인증(D-R1)과 권한 판정(D-R6)을
#   같이 닫지 않으면 같은 PC 의 다른 웹페이지(CSRF·DNS rebinding)나 tailscale 접속이 병합을 일으킬 수 있다. 지키는 것:
#     ① D-R6 — 호출자 권한은 prj3 정책(`fbot-diff-authority.py` load_policy·can_approve) 한 곳. fbot_review 에 접두어 하드코딩 복제 금지
#     ② D-R1 — 같은 origin + CSRF 토큰 필수 · 루프백만 쓰기 · Host 가 루프백 이름 아니면 거부(rebinding) · 토큰 엔드포인트는 ACAO 없음
#     ③ 실행기 — approve/reject/reassign 이 prj3 CLI(`fbot-lead.py isolation …`·`dispatch`)를 호출만 한다(판정·병합 복제 0). 멱등(R6)·
#        D-R7 먼저 온 쪽만(409)·D-R2 장부 미반영 알림(ledger_skipped)·충돌/실패 시 상태 불변
#     ④ 실데이터 — prj3 export 가 쓴 {job}.json·{job}.diff.json 을 ReviewStore 가 읽고, 결정 뒤 상태 갱신이 prj3 update_state 와 같은 결과
#   운영 hub(9876)·실제 작업트리·실제 원장은 건드리지 않는다 — fixture 복사본 + 임시 포트 + 스텁 CLI 만.
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_review_exec_issue663_11_3.py
import copy
import importlib.util
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import time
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
        print(f"  FAIL {name} {str(detail)[:300]}")


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def fresh_dir(*jobs, mutate=None):
    d = tempfile.mkdtemp(prefix="fbot-review-exec-")
    for j in jobs:
        for suf in (".json", ".diff.json"):
            src = os.path.join(FIX, j + suf)
            if os.path.exists(src):
                shutil.copy(src, os.path.join(d, j + suf))
    if mutate:
        for j, fn in mutate.items():
            p = os.path.join(d, j + ".json")
            doc = json.load(open(p, encoding="utf-8"))
            fn(doc)
            json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return d


STUB = r'''#!/usr/bin/env python3
# 스텁 fbot-lead.py — 호출 인자를 기록하고 시나리오(STUB_MODE)대로 prj3 CLI 의 JSON 출력을 흉내낸다
import json, os, sys, time
log = os.environ["STUB_LOG"]
with open(log, "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
with open(log + ".env", "a", encoding="utf-8") as f:
    f.write(json.dumps({"FBOT_ID": os.environ.get("FBOT_ID"), "CLAUDE_CODE_SESSION_ID": os.environ.get("CLAUDE_CODE_SESSION_ID"), "FBOT_REVIEW_DIR": os.environ.get("FBOT_REVIEW_DIR")}) + "\n")
mode = os.environ.get("STUB_MODE", "ok")
time.sleep(float(os.environ.get("STUB_SLEEP", "0")))
a = sys.argv[1:]
if a[0] == "dispatch":
    if mode == "dispatch_fail":
        sys.stderr.write("HR 게이트 거부\n"); sys.exit(1)
    print(json.dumps({"ok": True, "action": "dispatch", "job_id": "fbotdisp-9999999999-deadbeef"})); sys.exit(0)
act = a[1]
if mode == "conflict":
    print(json.dumps({"ok": False, "action": "isolation.approve", "result": {"state": "conflict", "reason": "patch 불일치"}})); sys.exit(1)
if mode == "reject_text":
    sys.stderr.write("이미 approved: x\n"); sys.exit(1)
if act == "approve":
    print(json.dumps({"ok": True, "action": "isolation.approve", "result": {"state": "approved", "applied": ["a.py"], "ledger_skipped": ["Issue.md"]}}))
else:
    print(json.dumps({"ok": True, "action": "isolation.reject", "result": {"state": "rejected"}}))
'''


def make_stub(tmp):
    p = os.path.join(tmp, "stub-fbot-lead.py")
    open(p, "w", encoding="utf-8").write(STUB)
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return p


def calls(log):
    try:
        return [json.loads(x) for x in open(log, encoding="utf-8").read().splitlines() if x.strip()]
    except OSError:
        return []


def main():
    import fbot_review as r
    import fbot_review_exec as ex

    tmp = tempfile.mkdtemp(prefix="fbot-exec-tmp-")
    stub, log = make_stub(tmp), os.path.join(tmp, "calls.log")
    os.environ["STUB_LOG"] = log
    ready = load(READY + ".json")
    head = ready["isolation"]["head_sha"]

    def req(**kw):
        q = dict(action="approve", expected_head=head, idempotency_key="idem-key-" + str(time.time_ns()), actor="human", ack=[], note=None)
        q.update(kw)
        return q

    # ── ① D-R6 — 권한은 정책 한 곳 ───────────────────────────────────────────
    print("[D-R6 — authority 정책 단일 지점]")
    auth = ex.load_authority()
    check("정책 lib·값 파일이 적재된다(번들/전역 해석)", auth is not None and auth.rank("human") == 3 and auth.rank("fbot-chief-x") == 2 and auth.rank("fbot-lead-pm") == 1, getattr(auth, "__dict__", auth))
    check("표에 없는 주체(워커·빈 값)는 0 — 어느 건도 승인 불가", auth.rank("fbot-developer-x") == 0 and auth.rank("") == 0 and auth.rank(None) == 0)
    human_rv = r.finalize({**copy.deepcopy(ready), "review": {**ready["review"], "authority": "human", "authority_reason": "병합 대상 main → 사람 승인"}}, "human")
    st, body = r.check_decision_request(human_rv, req(actor="fbot-lead-pm"), rank_of=auth.rank)
    check("human 건을 팀장 봇이 승인 → 403 authority", st == 403 and body["error"]["code"] == "authority", (st, body))
    st, body = r.check_decision_request(human_rv, req(actor="human"), rank_of=auth.rank)
    check("human 건을 human 이 승인 → 200", st == 200, (st, body))
    st, body = r.check_decision_request(ready, req(actor="fbot-lead-pm"), rank_of=auth.rank)
    check("lead 건을 팀장 봇이 승인 → 200", st == 200, (st, body))
    custom = os.path.join(tmp, "custom-authority.yml")
    pol_src = open(ex.authority_policy_path(), encoding="utf-8").read().replace("lead_prefix: fbot-lead", "lead_prefix: zzlead-")
    open(custom, "w", encoding="utf-8").write(pol_src)
    auth2 = ex.load_authority(policy_path=custom)
    st, body = r.check_decision_request(ready, req(actor="fbot-lead-pm"), rank_of=auth2.rank)
    check("접두어를 정책에서 바꾸면 판정이 따라간다(하드코딩 아님) → 403", st == 403, (st, body))
    broken = os.path.join(tmp, "broken.yml")
    open(broken, "w", encoding="utf-8").write("version: 1\n")
    try:
        ex.load_authority(policy_path=broken)
        loaded = True
    except ex.ExecError:
        loaded = False
    check("정책 불량은 기본값 폴백이 아니라 fail-loud(ExecError)", loaded is False)
    check("fbot_review.py 에 권한 정책값(접두어·위험 브랜치)을 새로 복제하지 않는다",
          "release/*" not in open(os.path.join(HERE, "fbot_review.py"), encoding="utf-8").read().split("def check_decision_request")[1])

    # ── ② D-R1 — 쓰기 인증 ──────────────────────────────────────────────────
    print("[D-R1 — 같은 origin + CSRF · 루프백만 쓰기]")
    g = ex.WriteGuard(loopback=frozenset(("127.0.0.1", "::1")))
    tok = g.token()
    ok_h = {"Host": "127.0.0.1:9876", "Origin": "http://127.0.0.1:9876", "X-FBot-CSRF": tok}
    check("루프백+같은 origin+토큰 → 통과", g.check_write("127.0.0.1", ok_h) is None)
    check("토큰 없음 → 403 csrf", (g.check_write("127.0.0.1", {k: v for k, v in ok_h.items() if k != "X-FBot-CSRF"}) or ("", ""))[0] == "csrf")
    check("틀린 토큰 → 403 csrf", (g.check_write("127.0.0.1", {**ok_h, "X-FBot-CSRF": "0" * len(tok)}) or ("", ""))[0] == "csrf")
    check("다른 origin(교차 사이트 폼) → 403 origin", (g.check_write("127.0.0.1", {**ok_h, "Origin": "http://evil.example"}) or ("", ""))[0] == "origin")
    check("Origin 헤더 없는 쓰기 → 403 origin(브라우저 POST 는 항상 보냄)", (g.check_write("127.0.0.1", {k: v for k, v in ok_h.items() if k != "Origin"}) or ("", ""))[0] == "origin")
    check("Origin 이 Host 와 같아도 Host 가 루프백 이름이 아니면(rebinding) → 403 host",
          (g.check_write("127.0.0.1", {**ok_h, "Host": "evil.example:9876", "Origin": "http://evil.example:9876"}) or ("", ""))[0] == "host")
    check("localhost·[::1] Host 는 허용", g.check_write("::1", {**ok_h, "Host": "[::1]:9876", "Origin": "http://[::1]:9876"}) is None
          and g.check_write("127.0.0.1", {**ok_h, "Host": "localhost:9876", "Origin": "http://localhost:9876"}) is None)
    check("외부(tailscale) 접속은 읽기만 → 403 remote", (g.check_write("100.64.1.2", ok_h) or ("", ""))[0] == "remote")
    check("Sec-Fetch-Site: cross-site → 403 origin", (g.check_write("127.0.0.1", {**ok_h, "Sec-Fetch-Site": "cross-site"}) or ("", ""))[0] == "origin")
    check("세션 정보: 루프백+same-origin → writable+토큰", g.session("127.0.0.1", {"Host": "127.0.0.1:9876", "Sec-Fetch-Site": "same-origin"})["writable"] is True
          and g.session("127.0.0.1", {"Host": "127.0.0.1:9876", "Sec-Fetch-Site": "same-origin"})["token"] == tok)
    s_remote = g.session("100.64.1.2", {"Host": "host.tailnet.ts.net:9876"})
    check("세션 정보: 외부는 writable=false · 토큰 미공개 · 사유", s_remote["writable"] is False and "token" not in s_remote and s_remote["reason"], s_remote)
    s_cross = g.session("127.0.0.1", {"Host": "127.0.0.1:9876", "Origin": "http://evil.example", "Sec-Fetch-Site": "cross-site"})
    check("세션 정보: 교차 사이트 요청엔 토큰 미공개", s_cross["writable"] is False and "token" not in s_cross, s_cross)
    check("토큰은 프로세스마다 다르다(재기동 후 옛 토큰 무효)", ex.WriteGuard().token() != ex.WriteGuard().token())

    # ── ③ 실행기 ────────────────────────────────────────────────────────────
    print("[실행기 — approve/reject/reassign · 멱등 · D-R7 · D-R2]")
    os.environ["STUB_MODE"] = "ok"

    def mk(*jobs, mutate=None):
        d = fresh_dir(*jobs, mutate=mutate)
        store = r.ReviewStore(d)
        e = ex.Executor(store, ex.CliRunner(stub, review_dir=d, python=sys.executable), auth)
        return d, store, e

    d, store, e = mk(READY)
    open(log, "w").close()
    open(log + ".env", "w").close()
    os.environ["FBOT_ID"], os.environ["CLAUDE_CODE_SESSION_ID"] = "fbot-leaked-bot", "sess-leaked"      # hub 가 봇 세션에서 떴다고 가정
    q = req()
    st, b = e.execute(READY, q)
    cl = calls(log)
    envs = [json.loads(x) for x in open(log + ".env", encoding="utf-8").read().splitlines()]
    os.environ.pop("FBOT_ID"), os.environ.pop("CLAUDE_CODE_SESSION_ID")
    check("CLI 자식 프로세스에 hub 를 띄운 봇 신원(FBOT_ID·세션 id)을 물려주지 않는다 — hub 는 화면 앞 사람의 대리이고 봇이 아니다(prj3 사칭 가드 오작동 방지) · 리뷰 디렉터리는 hub 와 같다",
          envs and envs[0]["FBOT_ID"] is None and envs[0]["CLAUDE_CODE_SESSION_ID"] is None and envs[0]["FBOT_REVIEW_DIR"] == d, envs)
    check("approve 200 · state=merged · steps 4개 고정 순서", st == 200 and b["state"] == "merged" and [s["id"] for s in b["steps"]] == list(r.STEP_IDS), (st, b))
    check("prj3 CLI `isolation approve --job-id <job> --by <actor>` 만 호출(커밋·git 직접 호출 0)",
          len(cl) == 1 and cl[0][:2] == ["isolation", "approve"] and cl[0][cl[0].index("--job-id") + 1] == READY and cl[0][cl[0].index("--by") + 1] == "human", cl)
    steps = {s["id"]: s for s in b["steps"]}
    check("D-R2: 장부는 반영하지 않고 ledger_skipped 로 알린다(steps.ledger=skipped)",
          steps["ledger"]["state"] == "skipped" and b.get("ledger_skipped") == ["Issue.md"] and steps["merge"]["state"] == "done" and steps["cleanup"]["state"] == "done", b)
    check("steps.state 는 닫힌 5종 · detail ≤120자", all(s["state"] in ("pending", "running", "done", "failed", "skipped") and len(s["detail"]) <= 120 for s in b["steps"]))
    after = store.get(READY)
    check("요약 문서 state=merged · decided={action,by,ts,note,merge_sha}", after["review"]["state"] == "merged" and set(after["review"]["decided"]) == {"action", "by", "ts", "note", "merge_sha"}
          and after["review"]["decided"]["by"] == "human" and r.validate_review(after) == [], after["review"])
    st2, b2 = e.execute(READY, q)
    check("멱등(R6): 같은 키 재요청 = 같은 응답 · CLI 재호출 0", st2 == st and b2 == b and len(calls(log)) == 1, (st2, b2))
    st3, b3 = e.execute(READY, req())
    check("D-R7: 처리된 건에 새 키 → 409 already_decided", st3 == 409 and b3["error"]["code"] == "already_decided", (st3, b3))
    check("실행기가 만든 파일은 리뷰 디렉터리 안(_decisions/)뿐 — 요약 목록을 어지럽히지 않는다",
          r.validate_list(store.list({"state": "merged,ready,partial"}, int(time.time()))) == [])
    shutil.rmtree(d)

    # D-R7 동시성 — 먼저 온 쪽만
    d, store, e = mk(READY)
    open(log, "w").close()
    os.environ["STUB_SLEEP"] = "0.4"
    res = []
    th = [threading.Thread(target=lambda: res.append(e.execute(READY, req()))) for _ in range(4)]
    [t.start() for t in th]
    [t.join() for t in th]
    os.environ["STUB_SLEEP"] = "0"
    codes = sorted(s for s, _ in res)
    check("D-R7: 동시 4요청 → 200 정확히 1 · 나머지 409 · CLI 1회", codes == [200, 409, 409, 409] and len(calls(log)) == 1, (codes, calls(log)))
    shutil.rmtree(d)

    # 실행기가 호출자 등급을 정책에서 얻는다(fbot_review 임시 규칙 아님) — 정책이 정한 접두어만 팀장으로 통한다
    d, store, e = mk(READY)
    e2 = ex.Executor(store, ex.CliRunner(stub, review_dir=d, python=sys.executable), auth2)
    open(log, "w").close()
    check("실행기: 정책에서 lead 접두어를 zzlead- 로 바꾸면 zzlead-pm 이 팀장으로 통과(200), fbot-lead-pm 은 403 — 접두어 하드코딩 아님",
          e2.execute(READY, req(actor="fbot-lead-pm"))[0] == 403 and e2.execute(READY, req(actor="zzlead-pm"))[0] == 200, calls(log))
    shutil.rmtree(d)

    # 권한/상태 거부는 CLI 를 부르지 않는다
    d, store, e = mk(READY, BLOCKED, mutate={READY: lambda x: x["review"].update(authority="human", authority_reason="병합 대상 main → 사람 승인")})
    open(log, "w").close()
    check("권한 부족(403) · 승인 불가(412) · head_moved(409) 는 CLI 를 부르지 않는다",
          e.execute(READY, req(actor="fbot-lead-pm"))[0] == 403 and e.execute(BLOCKED, req(expected_head=load(BLOCKED + ".json")["isolation"]["head_sha"], ack=["scope_out_of_spec"]))[0] == 412
          and e.execute(READY, req(expected_head="deadbeef"))[0] == 409 and calls(log) == [], calls(log))
    shutil.rmtree(d)

    # 충돌: 상태 불변
    os.environ["STUB_MODE"] = "conflict"
    d, store, e = mk(READY)
    st, b = e.execute(READY, req())
    check("병합 충돌(CLI conflict) → 412 precondition_failed · reasons=[merge_conflict] · 요약 state 불변(ready)",
          st == 412 and b["error"]["code"] == "precondition_failed" and b.get("reasons") == ["merge_conflict"] and store.get(READY)["review"]["state"] == "ready", (st, b))
    os.environ["STUB_MODE"] = "reject_text"
    st, b = e.execute(READY, req())
    check("CLI 가 JSON 없이 거부(rc≠0) → 409/502 오류 봉투 · 사유가 stderr 그대로 · 상태 불변", st in (409, 502) and "이미 approved" in b["error"]["message"] and store.get(READY)["review"]["state"] == "ready", (st, b))
    shutil.rmtree(d)
    os.environ["STUB_MODE"] = "ok"

    # 반려
    d, store, e = mk(READY)
    open(log, "w").close()
    st, b = e.execute(READY, req(action="reject", note="범위 밖 변경이 섞임"))
    cl = calls(log)
    check("reject 200 · state=rejected · steps 없음 · keep_until=null(prj3 reject 는 브랜치까지 정리 — 보관하지 않은 것을 보관한다고 말하지 않는다)",
          st == 200 and b["state"] == "rejected" and "steps" not in b and "keep_until" in b and b["keep_until"] is None, (st, b))
    check("reject → prj3 CLI `isolation reject` 호출", cl[0][:2] == ["isolation", "reject"], cl)
    dec = store.get(READY)["review"]["decided"]
    check("반려 사유(note)가 decided.note 에 남는다 · state=rejected", store.get(READY)["review"]["state"] == "rejected" and dec["action"] == "reject" and dec["note"] == "범위 밖 변경이 섞임", dec)
    shutil.rmtree(d)

    # 재배분
    d, store, e = mk(READY)
    open(log, "w").close()
    st, b = e.execute(READY, req(action="reassign", note="테스트 1행 수정"), prj_dir="/tmp/prj-x")
    cl = calls(log)
    flat = cl[0] if cl else []
    check("reassign 200 · state=reassigned · redispatch_job 에 새 배분 id(next_job 은 다음 «검토 대기» 건이라 섞지 않는다)",
          st == 200 and b["state"] == "reassigned" and b.get("redispatch_job") == "fbotdisp-9999999999-deadbeef" and b.get("next_job") != b.get("redispatch_job"), (st, b))
    check("reassign → `dispatch --role --issue --note --cwd --parent-dispatch --bot-id` (워커·이슈는 요약에서, 메모는 지시문으로)",
          flat[:1] == ["dispatch"] and flat[flat.index("--role") + 1] == "developer" and flat[flat.index("--issue") + 1] == "Issue663_11_2"
          and flat[flat.index("--note") + 1] == "테스트 1행 수정" and flat[flat.index("--parent-dispatch") + 1] == READY
          and flat[flat.index("--bot-id") + 1] == "fbot-developer-issue588" and flat[flat.index("--cwd") + 1] == "/tmp/prj-x", flat)
    check("재배분 뒤 요약 state=reassigned · decided.note", store.get(READY)["review"]["state"] == "reassigned" and store.get(READY)["review"]["decided"]["note"] == "테스트 1행 수정")
    shutil.rmtree(d)
    os.environ["STUB_MODE"] = "dispatch_fail"
    d, store, e = mk(READY)
    st, b = e.execute(READY, req(action="reassign", note="x"), prj_dir="/tmp/prj-x")
    check("재배분 dispatch 실패 → 오류 봉투 · 요약 state 불변(ready) · 침묵 성공 없음", st >= 400 and "HR 게이트" in b["error"]["message"] and store.get(READY)["review"]["state"] == "ready", (st, b))
    st, b = e.execute(READY, req(action="reassign", note="x", reassign_to="fbot-developer-other"), prj_dir=None)
    check("prj 경로를 못 풀면 dispatch 를 부르지 않고 오류(추측 금지)", st >= 400 and b["error"]["code"] in ("precondition_failed", "bad_request"), (st, b))
    shutil.rmtree(d)
    os.environ["STUB_MODE"] = "ok"
    d, store, e = mk(READY, mutate={READY: lambda x: x["review"].update(state="partial")})
    st, b = e.execute(READY, req(retry="ledger"))
    check("retry 는 단계 단위 실행기가 없어 솔직히 501(단일 호출 승인은 partial 을 만들지 않는다)", st == 501 and b["error"]["code"] == "executor_unavailable", (st, b))
    shutil.rmtree(d)

    # ── ④ 실데이터 — prj3 export 와 맞물림 ───────────────────────────────────
    print("[실데이터 — prj3 fbot-review-export 계약 일치]")
    rx_path = os.environ.get("FBOT_REVIEW_EXPORT") or os.path.expanduser("~/.claude/hooks/lib/fbot-review-export.py")
    if not os.path.exists(rx_path):
        print(f"  skip prj3 export 없음: {rx_path}")
    else:
        os.environ["FBOT_REVIEW_CONTRACT"] = os.path.join(HERE, "fbot_review.py")
        sp = importlib.util.spec_from_file_location("fbot_review_export", rx_path)
        rx = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(rx)
        d = tempfile.mkdtemp(prefix="fbot-review-rx-")
        doc, diffs = load(READY + ".json"), load(READY + ".diff.json")
        rx.write_review(doc, diffs, directory=d)
        store = r.ReviewStore(d)
        got = store.get(READY)
        check("export.write_review 가 쓴 {job}.json·.diff.json 을 ReviewStore 가 읽는다(요약·diff·목록)",
              got is not None and r.validate_review(got) == [] and store.diff(READY, "tdd/playlist.md") is not None
              and [x["job_id"] for x in store.list({}, int(time.time()))["rows"]] == [READY])
        dec = {"action": "approve", "by": "human", "ts": 1793400000, "note": None, "merge_sha": None}
        theirs = rx.update_state(doc, "merged", dec, now=1793400000, exists=False)
        mine = store.mark_decided(READY, "merged", dec, now=1793400000)
        check("store.mark_decided 결과 == prj3 export.update_state 결과(상태 갱신 계약 일치)", mine == theirs and r.validate_review(mine) == [], [k for k in mine if mine.get(k) != theirs.get(k)])
        on_disk = json.load(open(os.path.join(d, READY + ".json"), encoding="utf-8"))
        check("mark_decided 는 디스크에 원자적으로 쓴다(.part 잔재 0) · 다시 읽으면 state=merged",
              on_disk["review"]["state"] == "merged" and not [n for n in os.listdir(d) if n.endswith(".part")])
        shutil.rmtree(d)

    # ── ⑤ HTTP 종단 ─────────────────────────────────────────────────────────
    print("[HTTP — 임시 포트 서버 · 인증·실행 종단]")
    import server
    d = fresh_dir(READY, BLOCKED)
    o_dir, o_loop = server.FBOT_REVIEW_DIR, server.Handler._FBOT_WRITE_GUARD.loopback
    server.FBOT_REVIEW_DIR = d
    os.environ["FBOT_LEAD_CLI"] = stub
    open(log, "w").close()
    srv = server.HubHTTPServer(("127.0.0.1", 0), server.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def call(path, method="GET", body=None, headers=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        rq = urllib.request.Request(base + path, data=data, method=method)
        if data is not None:
            rq.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            rq.add_header(k, v)
        try:
            with urllib.request.urlopen(rq, timeout=8) as rs:
                return rs.status, dict(rs.headers), rs.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
    try:
        s, h, b = call("/fbot-map/review-session.json", headers={"Sec-Fetch-Site": "same-origin"})
        sess = json.loads(b)
        check("세션 엔드포인트: 같은 origin 이면 writable+토큰 · ACAO 없음 · no-store", s == 200 and sess["writable"] is True and sess["token"]
              and "Access-Control-Allow-Origin" not in h and "no-store" in h.get("Cache-Control", ""), (s, h, sess))
        s, h, b = call("/fbot-map/review-session.json", headers={"Origin": "http://evil.example", "Sec-Fetch-Site": "cross-site"})
        check("세션 엔드포인트: 교차 사이트 요청엔 토큰이 없다", json.loads(b).get("writable") is False and "token" not in json.loads(b) and "Access-Control-Allow-Origin" not in h)
        s, h, b = call("/fbot-map/review-session.json", headers={"Host": "evil.example:1"})
        check("세션 엔드포인트: Host 가 루프백 이름이 아니면(rebinding) 토큰 없음", json.loads(b).get("writable") is False and "token" not in json.loads(b))
        url = f"/fbot-map/review/{READY}/decision"
        good = req()
        hdr = {"Origin": base, "X-FBot-CSRF": sess["token"]}
        s, _, b = call(url, "POST", good, headers={"Origin": base})
        check("토큰 없는 POST → 403 write_forbidden(csrf) · 아무것도 실행 안 됨", s == 403 and json.loads(b)["error"]["code"] == "write_forbidden" and calls(log) == [], (s, b))
        s, _, b = call(url, "POST", good, headers={"Origin": "http://evil.example", "X-FBot-CSRF": sess["token"]})
        check("교차 origin POST → 403 write_forbidden", s == 403 and json.loads(b)["error"]["code"] == "write_forbidden" and calls(log) == [])
        server.Handler._FBOT_WRITE_GUARD.loopback = frozenset()              # 클라이언트 IP 가 루프백이 아닌 상황을 흉내
        s, _, b = call(url, "POST", good, headers=hdr)
        check("외부(비루프백) 접속 POST → 403 write_forbidden · 읽기(GET)는 그대로 200",
              s == 403 and json.loads(b)["error"]["code"] == "write_forbidden" and call(f"/fbot-map/review/{READY}.json")[0] == 200 and calls(log) == [])
        server.Handler._FBOT_WRITE_GUARD.loopback = o_loop
        s, _, b = call(url, "POST", dict(good, actor="fbot-developer-x"), headers=hdr)
        check("워커 actor → 403 authority (D-R6 정책)", s == 403 and json.loads(b)["error"]["code"] == "authority", (s, b))
        s, _, b = call(url, "POST", good, headers=hdr)
        j = json.loads(b)
        check("인증 통과한 승인 → 200 merged · 501 아님 · 스텁 CLI 1회", s == 200 and j["state"] == "merged" and len(calls(log)) == 1, (s, b))
        s, h, b = call(f"/fbot-map/review/{READY}.json")
        check("결정 뒤 GET 요약 state=merged(ETag 가 바뀌어 화면이 갱신)", json.loads(b)["review"]["state"] == "merged")
        s, _, b = call(url, "POST", req(), headers=hdr)
        check("처리된 건 재결정(새 키) → 409 already_decided(D-R7)", s == 409 and json.loads(b)["error"]["code"] == "already_decided")
        s, _, b = call(url, "POST", good, headers=hdr)
        check("같은 키 재전송 → 같은 200 응답(멱등)", s == 200 and json.loads(b) == j and len(calls(log)) == 1)
        s, _, b = call(f"/fbot-map/review/{BLOCKED}/decision", "POST", req(expected_head=load(BLOCKED + ".json")["isolation"]["head_sha"]), headers=hdr)
        check("승인 불가 건 → 412(서버 판정) · CLI 추가 호출 0", s == 412 and len(calls(log)) == 1)
    finally:
        server.Handler._FBOT_WRITE_GUARD.loopback = o_loop
        server.FBOT_REVIEW_DIR = o_dir
        os.environ.pop("FBOT_LEAD_CLI", None)
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(d, ignore_errors=True)

    print("[정적 — 배선]")
    src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
    check("server.py 는 501 executor_unavailable 을 더 이상 내지 않는다(retry 는 실행기 안)", "검사는 통과했으나 쓰기 실행기가 아직 없음" not in src)
    check("server.py 가 승인 판정·병합 로직을 복제하지 않는다(git apply·merge 호출 0)", "git apply" not in src.split("_handle_fbot_review")[1][:6000])
    exm = open(os.path.join(HERE, "fbot_review_exec.py"), encoding="utf-8").read()
    # Issue697(S1-a) — 승인 «뒤» main 승격(ff-only)·원장 종결 확인은 prj1 몫이라 git 읽기/ff 만 부른다. 병합·반영·되돌리기·원격 쓰기는 여전히 prj3 CLI 위임
    check("실행기는 병합·반영 git 을 직접 호출하지 않는다(apply·cherry-pick·reset·checkout·push·tag 0 — 승격은 ff-only 뿐, 병합은 prj3 CLI)",
          not re.search(r'_git\([^)]*"(apply|cherry-pick|reset|checkout|push|tag|rebase|commit|add)"', exm) and 'subprocess.run(["git"' in exm.replace("\n", " ") and "--ff-only" in exm)
    check("실행기는 정책 파일을 직접 파싱하지 않는다(load_policy·can_approve 위임)", "yaml" not in exm.replace("diff-review-authority.yml", ""))
    uijs = open(os.path.join(HERE, "assets", "fbot-map", "fbot-map.js"), encoding="utf-8").read()
    check("화면은 세션 엔드포인트의 writable 로 쓰기를 켠다(상수 DECISION_WRITE=false 고정 해제)", "var DECISION_WRITE = false;" not in uijs and "review_session" in uijs and "X-FBot-CSRF" in uijs)

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n결과: PASS {PASS} · FAIL {FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
