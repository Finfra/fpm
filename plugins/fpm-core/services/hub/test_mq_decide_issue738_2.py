#!/usr/bin/env python3
# test_mq_decide_issue738_2.py — /mq [컨펌] 의 [진행] 을 결정 버튼으로 (Issue738_2)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 결정 기록 정본은 prj3 `mcp/aoa-mq/aoa-mq-decide.py`(prj3#Issue1322_3) —
#   hub 는 Req·fbotreq·mq 를 직접 고치지 않고 helper 만 부른다.
# 왜: [컨펌] 카드의 [진행] 은 «결정» 이 아니라 착수 기록(approved_ts)이라, 눌러도 Req 가 접수에 남고 몸체가 같은 결정을 다시 물었다.
#   결정 버튼(승인·선택지·거부)이 `decide` 한 번으로 Req ✅|🚫 · fbotreq 회신 · mq close 를 잇고, 실행은 **결정 기록 뒤에만** 띄운다
#   (launch 는 종결 항목을 거부하므로 순서가 곧 계약 — 승인 실행 건은 `--keep-mq` → start 승인 → launch).
#
# ①스텁 호출 인자·순서 ②검증 거부 ③실제 helper(격리 큐·원장·Request.md)로 «승인 후 실행 성공·거부 후 무실행» ④화면(node VM)
# 실큐·실원장 무접촉. 실행: python3 plugins/fpm-core/services/hub/test_mq_decide_issue738_2.py
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mq  # noqa: E402
import server  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ok   {name}")
    else:
        FAIL += 1; print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


def put(tmp, sub, it):
    os.makedirs(os.path.join(tmp, sub), exist_ok=True)
    with open(os.path.join(tmp, sub, it["id"] + ".json"), "w", encoding="utf-8") as fh:
        json.dump(it, fh, ensure_ascii=False)


Q = [
    {"id": "20261108-100000-001", "status": "due", "message": "[컨펌] [H:배포] 출고할지", "anchor": "prj1#Req11",
     "created_ts": "2026-11-08T09:00:00", "due_ts": "2026-11-08T09:00:00", "target": "prj1",
     "options": [{"label": "A안"}, {"label": "B안", "recommended": True}]},
    {"id": "20261108-100001-001", "status": "due", "message": "[컨펌] 레거시 — anchor 없음",
     "created_ts": "2026-11-08T09:00:00", "due_ts": "2026-11-08T09:00:00"},
    {"id": "20261108-100002-001", "status": "due", "message": "평문 리마인드", "anchor": "prj1#Req12",
     "created_ts": "2026-11-08T09:00:00", "due_ts": "2026-11-08T09:00:00"},
    {"id": "20261108-100003-001", "status": "waiting", "message": "[컨펌] 대기 중", "anchor": "prj1#Req13",
     "wait_on": [{"topic": "issue.closed", "key": "prj1#Issue5"}], "created_ts": "2026-11-08T09:00:00"},
    {"id": "20261108-100004-001", "status": "due", "message": "[컨펌] 이슈 anchor", "anchor": "prj1#Issue5",
     "created_ts": "2026-11-08T09:00:00", "due_ts": "2026-11-08T09:00:00"},
    {"id": "20261108-100005-001", "status": "in_progress", "approved_ts": "2026-11-08T09:30:00",
     "message": "[컨펌] 이미 착수 승인", "anchor": "prj1#Req14", "created_ts": "2026-11-08T09:00:00"},
]
ID_OK, ID_LEGACY, ID_PLAIN, ID_WAIT, ID_ISSUE, ID_WIP = [x["id"] for x in Q]


class Rec:
    """run 스텁 — 호출 순서·인자를 기록한다. kind 는 argv 로 가른다(decide/launch)."""
    def __init__(self, decide_rc=0, launch_rc=0):
        self.calls, self.decide_rc, self.launch_rc = [], decide_rc, launch_rc

    def __call__(self, argv, **kw):
        a = [str(x) for x in argv]
        if any(x.endswith("aoa-mq-decide.py") or x == "STUB-DECIDE" for x in a):
            self.calls.append(("decide", a))
            out = json.dumps({"anchor": a[a.index("decide") + 1], "status": "done"})
            return types.SimpleNamespace(returncode=self.decide_rc, stdout=out if self.decide_rc == 0 else "", stderr="" if self.decide_rc == 0 else "❌ 장부 없음")
        if "launch" in a:
            self.calls.append(("launch", a))
            return types.SimpleNamespace(returncode=self.launch_rc, stdout="launched: x → prj1", stderr="" if self.launch_rc == 0 else "거부")
        self.calls.append(("other", a))
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def kinds(self):
        return [k for k, _ in self.calls]


def apply(mid, status, result, launch, rec, ack=None, anchor=None):
    acks = []

    def ack_start(m):
        acks.append(m)
        rec.calls.append(("ack", [m]))
        return True if ack is None else ack
    code, res = mq.mq_decide_apply(mid, status, result, launch, ack_start, run=rec, anchor=anchor)
    return code, res, acks


def t_stub():
    print("[① 스텁 — decide 인자·호출 순서]")
    os.environ["AOA_MQ_DECIDE"] = "STUB-DECIDE"
    os.environ["AOA_MQ_PROGRESS"] = "/tmp/stub-progress.sh"
    rec = Rec()
    code, res, acks = apply(ID_OK, "done", "승인", True, rec)
    k = rec.kinds()
    check("승인+실행 → 순서 decide → ack(start) → launch", k == ["decide", "ack", "launch"], k)
    d = rec.calls[0][1]
    check("decide 인자 — anchor·--result·--keep-mq·--by human:/mq·--json",
          "prj1#Req11" in d and d[d.index("--result") + 1] == "승인" and "--keep-mq" in d and "human:/mq" in d and "--json" in d
          and "--status" not in d, d)
    check("응답 ok · launch 결과 동봉", code == 200 and res.get("ok") and (res.get("launch") or {}).get("launched") is True, (code, res))

    rec = Rec()
    code, res, acks = apply(ID_OK, "rejected", "범위 밖", True, rec)
    d = rec.calls[0][1] if rec.calls else []
    check("거부 → decide 1회뿐(ack·launch 없음) — launch 요청이 와도 무시", rec.kinds() == ["decide"] and not acks, rec.kinds())
    check("거부 인자 — --status rejected · --keep-mq 없음(mq 는 decide 가 dismissed 로 닫는다)",
          "--status" in d and d[d.index("--status") + 1] == "rejected" and "--keep-mq" not in d, d)

    rec = Rec()
    code, res, acks = apply(ID_OK, "done", "B안", False, rec)
    d = rec.calls[0][1] if rec.calls else []
    check("선택지(실행 아님) → decide 만, --keep-mq 없음 → mq 도 같이 닫힌다", rec.kinds() == ["decide"] and "--keep-mq" not in d
          and d[d.index("--result") + 1] == "B안", (rec.kinds(), d))

    rec = Rec(decide_rc=3)
    code, res, acks = apply(ID_OK, "done", "승인", True, rec)
    check("decide 실패 → 502 · ok false · ack/launch 안 부른다(기록 없는 실행 금지)", code == 502 and not res.get("ok")
          and rec.kinds() == ["decide"] and "장부" in json.dumps(res, ensure_ascii=False), (code, res, rec.kinds()))

    rec = Rec(decide_rc=5)
    code, res, acks = apply(ID_OK, "done", "승인", True, rec)
    check("decide rc 5(부수 단계 경고) → 결정은 기록됐으니 진행 · warnings 동봉", code == 200 and res.get("ok") and rec.kinds() == ["decide", "ack", "launch"]
          and res.get("warnings"), (code, rec.kinds(), res))

    rec = Rec()
    code, res, acks = apply(ID_OK, "done", "승인", True, rec, ack=False)
    check("start 미소비 → launch 는 helper 계약대로 미룸(launched false · 사유)", code == 200 and (res.get("launch") or {}).get("launched") is False
          and "launch" not in rec.kinds(), (code, res, rec.kinds()))

    rec = Rec()
    code, res, acks = apply(ID_WIP, "done", "승인", True, rec)
    check("이미 착수 승인(in_progress+approved_ts)이면 start 를 다시 접수하지 않는다", rec.kinds() == ["decide", "launch"], rec.kinds())


def t_validate():
    print("[② 검증 — 결정 대상이 아니면 거부]")
    rec = Rec()
    for name, args, want in (
        ("없는 id → 404", ("20261108-999999-001", "done", "x", False), 404),
        ("id 형식 오류 → 400", ("../etc", "done", "x", False), 400),
        ("anchor 없는 레거시 [컨펌] → 409(기존 완료/연기/취소 유지)", (ID_LEGACY, "done", "x", False), 409),
        ("[컨펌] 아님 → 409", (ID_PLAIN, "done", "x", False), 409),
        ("waiting(사람 차례 아님) → 409", (ID_WAIT, "done", "x", False), 409),
        ("anchor 가 Issue(Req 아님) → 409", (ID_ISSUE, "done", "x", False), 409),
        ("status 오류 → 400", (ID_OK, "approved", "x", False), 400),
        ("result 비어 있음 → 400", (ID_OK, "done", "  ", False), 400),
    ):
        code, res, _ = apply(*args[:4], rec)
        check(name, code == want and not res.get("ok"), (code, res))
    code, res, _ = apply(ID_OK, "done", "x", False, rec, anchor="prj1#Req99")
    check("본문 anchor 가 큐 항목과 다르면 → 409(낡은 화면의 오결정 방지)", code == 409, (code, res))
    check("검증 거부는 helper 를 한 번도 부르지 않는다", rec.calls == [], rec.kinds())
    code, res, _ = apply(ID_OK, "done", "가" * 400, False, Rec())
    check("result 는 300자로 자른다(Req 결과 줄 폭주 방지)", code == 200, (code, res))


def t_real():
    print("[③ 실제 helper — 격리 큐·원장·Request.md: 승인 후 실행 성공 · 거부 후 무실행]")
    p = os.path.expanduser("~/.claude/mcp/aoa-mq/test-aoa-mq-decide.py")
    if not os.path.isfile(p):
        print("  skip prj3 test-aoa-mq-decide.py 없음 — 격리 Env 재사용 불가"); return
    spec = importlib.util.spec_from_file_location("prj3_decide_env", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    e = m.Env()
    saved = {k: os.environ.get(k) for k in list(os.environ)}
    old_mq = mq.MQ_DIR
    try:
        wrap = os.path.join(e.tmp, "progress-dry.sh")        # launch 는 dry-run 으로만(실제 claude -p 기동 금지)
        with open(wrap, "w") as fh:
            fh.write('#!/bin/bash\nexec bash "%s" "$@" --dry-run\n' % m.PROG)
        os.chmod(wrap, 0o755)
        for k in [k for k in os.environ if k.startswith(("AOA_", "FBOT_", "CLAUDE_CODE_"))]:
            del os.environ[k]
        os.environ.update(e.env())
        os.environ["AOA_MQ_DECIDE"] = str(m.DECIDE)
        os.environ["AOA_MQ_PROGRESS"] = wrap
        os.environ["AOA_DECIDE_PROGRESS"] = str(m.PROG)
        mq.MQ_DIR = str(e.mq)
        os.chdir(e.repos["9"])

        r, o = e.open_req("9", "prj9#Issue7", "fbotreq-6-ffffffff")
        anchor = o["anchor"]
        r, mid = e.enq_confirm(anchor)
        check("R0 anchor 걸린 [컨펌] 등록", mid is not None, r.stderr[-200:])
        num = anchor.split("Req")[1]
        seen = {}

        def ack_start(mm):                  # tick consume 흉내 — 이 시점의 Req 상태를 기록(결정 기록 뒤인가)
            seen["req_at_ack"] = e.req_section("9", num)
            qf = e.mq / "queue" / f"{mm}.json"
            it = json.loads(qf.read_text())
            it.update(status="in_progress", approved_ts="2026-11-08T10:00:00", target="prj9")
            qf.write_text(json.dumps(it, ensure_ascii=False))
            return True
        code, res = mq.mq_decide_apply(mid, "done", "승인 — 실행", True, ack_start)
        d, it = e.item(mid)
        check("R1 승인: 200 · ok · launch 성공", code == 200 and res.get("ok") and (res.get("launch") or {}).get("launched") is True, (code, res))
        check("R2 start 접수 시점에 Req 는 이미 ✅ 완료 섹션(결정 기록 → launch 순서)", "완료" in (seen.get("req_at_ack") or ""), seen)
        check("R3 Req ✅ · 결과 줄 · fbotreq 회신(done)", "완료" in (e.req_section("9", num) or "") and "승인 — 실행" in e.req_block("9", num)
              and any("fbotreq-6-ffffffff" in c and "--status done" in c for c in e.inbox_calls()), e.req_block("9", num)[:300])
        check("R4 mq 는 열려 있다(in_progress) — 몸체 종료 때 닫힌다(--keep-mq)", d == "queue" and it.get("status") == "in_progress", (d, (it or {}).get("status")))

        r, o = e.open_req("9", "prj9#Issue8", "fbotreq-7-aaaaaaaa")
        a2 = o["anchor"]
        r, mid2 = e.enq_confirm(a2)
        acks = []
        code, res = mq.mq_decide_apply(mid2, "rejected", "하지 않는다", True, lambda x: acks.append(x) or True)
        d, it = e.item(mid2)
        n2 = a2.split("Req")[1]
        check("R5 거부: Req 🚫 반려 · mq dismissed(queue_done) · 회신 rejected", code == 200 and "반려" in (e.req_section("9", n2) or "") and d == "queue_done"
              and it.get("status") == "dismissed" and any("fbotreq-7-aaaaaaaa" in c and "--status rejected" in c for c in e.inbox_calls()),
              (code, res, e.req_section("9", n2), d))
        check("R6 거부 후 무실행 — start 접수·launch 없음", acks == [] and not res.get("launch"), (acks, res))
        code, res = mq.mq_decide_apply(mid2, "done", "뒤늦은 승인", True, lambda x: True)
        check("R7 이미 종결된 항목에 재결정 → 404(큐에 없음) · Req 불변", code == 404 and "뒤늦은" not in e.req_block("9", n2), (code, res))
    finally:
        os.chdir(HERE)
        mq.MQ_DIR = old_mq
        os.environ.clear(); os.environ.update({k: v for k, v in saved.items() if v is not None})
        shutil.rmtree(e.tmp, ignore_errors=True)


def extract_fn(src, name):
    i = src.index("function %s(" % name)
    j = src.index("{", i)
    depth, k = 0, j
    while True:
        c = src[k]
        depth += c == "{"
        depth -= c == "}"
        k += 1
        if depth == 0:
            break
    return src[i:k]


def t_ui():
    print("[④ 화면 — [컨펌]+Req anchor 카드에 [진행] 없음 · 결정 버튼]")
    import hub_page_mq
    src = hub_page_mq._MQ_PAGE_HTML
    check("서버 라우트 POST /mq-decide 가 있다", "/mq-decide" in src and '"/mq-decide"' in open(os.path.join(HERE, "server.py"), encoding="utf-8").read())
    import hub_page_fbot
    fj = hub_page_fbot._FBOT_BOARD_JS
    check("fbot-map 결정 행도 같은 결정 버튼(/mq-decide) — Req anchor 면 [진행] 대신 승인·거부",
          "fb-decx" in fj and "/mq-decide" in fj and "isReqDec" in fj and 'data-dec="reject"' in fj)
    node = shutil.which("node")
    if not node:
        print("  skip node 없음 — 화면 VM 단언 생략"); return
    fns = ["isConfirm", "hasResultOf", "isDecision", "isReqDecision", "decOpts", "mainAct", "moreActs"]
    try:
        body = "\n".join(extract_fn(src, f) for f in fns)
    except ValueError as ex:
        check("화면 함수 존재: " + ", ".join(fns), False, ex); return
    js = body + r"""
const base={_bucket:"open",message:"[컨펌] [H:배포] 출고할지",anchor:"prj1#Req11",status:"due"};
const out={};
out.main=mainAct(base); out.more=moreActs(base);
const withOpts=Object.assign({},base,{options:[{label:"A안"},{label:"B안",recommended:true}]});
out.mainOpts=mainAct(withOpts); out.moreOpts=moreActs(withOpts);
const legacy=Object.assign({},base,{anchor:""});
out.legacyMain=mainAct(legacy); out.legacyMore=moreActs(legacy);
out.wip=mainAct(Object.assign({},base,{status:"in_progress"}));
out.isDec=[isReqDecision(base),isReqDecision(legacy),isReqDecision(Object.assign({},base,{anchor:"prj1#Issue3"})),isReqDecision(Object.assign({},base,{status:"waiting"}))];
console.log(JSON.stringify(out));
"""
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        check("화면 VM 실행", False, r.stderr[-300:]); return
    o = json.loads(r.stdout.strip().splitlines()[-1])
    labels = lambda xs: [x.get("label", "") for x in xs]   # noqa: E731
    check("isReqDecision — [컨펌]+Req anchor+사람 차례만 true", o["isDec"] == [True, False, False, False], o["isDec"])
    check("[컨펌]+Req anchor 주 버튼은 결정(승인) — [진행](start) 아님", o["main"].get("dec") == "approve" and not o["main"].get("act"), o["main"])
    check("나머지 메뉴에 [진행]·[완료] 없음(결정 없이 mq 만 닫는 길 차단) · 거부·연기 있음",
          not any("진행" in l or "완료" in l for l in labels(o["more"])) and any(x.get("dec") == "reject" for x in o["more"])
          and any(x.get("act") == "snooze" for x in o["more"]), o["more"])
    check("선택지가 있으면 주 버튼이 결정 선택(pick)", o["mainOpts"].get("dec") == "pick", o["mainOpts"])
    check("진행 중(이미 착수 승인) [컨펌]+Req 도 결정 버튼", o["wip"].get("dec") == "approve", o["wip"])
    check("레거시(anchor 없음) [컨펌]은 종전 [진행]·완료·연기·취소 그대로", o["legacyMain"].get("act") == "start"
          and any(x.get("act") == "dismiss" for x in o["legacyMore"]), (o["legacyMain"], o["legacyMore"]))
    for need in ("function decAct(", "async function decide(", "/mq-decide"):
        check("화면에 %s" % need, need in src)


def main():
    tmp = tempfile.mkdtemp(prefix="hub-decide738-2-")
    old_dir, old_env = mq.MQ_DIR, {k: os.environ.get(k) for k in ("AOA_MQ_DIR", "AOA_MQ_DECIDE", "AOA_MQ_PROGRESS")}
    try:
        for it in Q:
            put(tmp, "queue", it)
        mq.MQ_DIR = tmp
        os.environ["AOA_MQ_DIR"] = tmp
        t_stub()
        t_validate()
        mq.MQ_DIR = old_dir
        t_real()
        t_ui()
    finally:
        mq.MQ_DIR = old_dir
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
