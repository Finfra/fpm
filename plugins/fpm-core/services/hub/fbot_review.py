"""fbot_review — 격리 배분 diff 리뷰 payload 계약 `fbot-review/1` (prj1#Issue663_11_3 ⓐ).

정본 계약: _doc_work/design/diff-review/data-contract.md (prj7 Req28 반환물). 여기는 그 계약의 코드판이다.
  · 판정(`judge`)·검증(`validate_*`)·쓰기 전 검사(`check_decision_request`)·저장소(`ReviewStore`) — 전부 **읽기 전용·IO 최소**
  · 판정은 서버가 한 번만 한다(R1) — `actions[].enabled`·`verdict.blockers` 를 화면이 조합하지 않는다
  · 알 수 없음은 통과가 아니다(R3) — `tests=null` 이면 승인 불가
  · 병합·반려·재배분 **실행**은 이 모듈에 없다 — 검사까지만 한다. 실행기·쓰기 인증(D-R1)·권한 정책(D-R6)은 `fbot_review_exec.py`
  · 원천(review manifest)은 prj3#Issue1191 export 가 `FBOT_REVIEW_DIR` 에 쓴다. 이 모듈은 읽고, 결정 뒤 상태만 `mark_decided` 로 갱신한다
"""
import json
import os
import re
import time

SCHEMA = "fbot-review/1"
LIST_SCHEMA = "fbot-review-list/1"

SUMMARY_KB, DIFF_KB, LIST_KB = 40, 80, 20

H_CLASSES = ("공개", "방침", "법무", "파괴", "스토어", "브랜드", "비용", "배포", "계정", "보안")
DEGRADED = ("tests", "merge", "scope", "issue", "files")

STATES = ("running", "ready", "merging", "merged", "partial", "rejected", "reassigned", "expired")
AUTHORITIES = ("lead", "chief", "human")                         # 낮은 → 높은 권한
RANK = {a: i + 1 for i, a in enumerate(AUTHORITIES)}
KINDS = ("code", "test", "doc", "config", "generated", "ledger")
KIND_ORDER = {"code": 0, "test": 1, "doc": 2, "config": 2, "ledger": 3, "generated": 4}
APPLY = ("git", "issue-tx")
JOB_STATUS = ("open", "blocked", "deferred", "done", "cancelled", "reaped", "logged")
ENGINES = ("claude-w", "agent")
TEST_VERDICT = ("pass", "fail", "stale", "none")
MERGE_VERDICT = ("clean", "conflict", "behind", "overlap")
MERGE_METHOD = ("squash", "merge", "cherry-pick")
SCOPE_VERDICT = ("ok", "warn", "unknown")
ROW_KIND = ("new", "regression")
ROW_RESULT = ("pass", "fail", "skip", "partial")
RED_FIRST = ("observed", "declared", "none", "n_a")
ACTION_IDS = ("approve", "reassign", "reject")
ACKS = ("scope_out_of_spec", "closes_parent", "merge_behind")
BLOCKERS = ("not_ready", "tests_fail", "tests_stale", "tests_none", "merge_conflict", "worktree_overlap",
            "isolation_missing", "issue_not_open", "authority")      # 이 순서가 blockers 의 서버 정렬이다
STEP_IDS = ("merge", "ledger", "cleanup", "job_close")
RETRY_IDS = ("ledger", "cleanup", "job_close")                   # merge 는 partial 에서 다시 실행하지 않는다
DONE_STATES = ("merged", "rejected", "reassigned", "expired", "merging")
OPEN_FOR_REVIEW = ("ready", "partial")
FORBIDDEN_KEYS = ("session_id", "tmux_target", "icon_uri")
ERROR_CODES = ("job_unknown", "isolation_missing", "path_unknown", "diff_unavailable", "bad_request", "head_moved",
               "already_decided", "precondition_failed", "ack_required", "note_required", "authority",
               "executor_unavailable", "write_forbidden", "executor_failed")

ENVELOPE = ("schema", "generated", "seq", "stale", "degraded", "error")
TOP = ENVELOPE + ("job", "isolation", "review", "stats", "scope", "files", "tests", "merge", "issue", "actions", "verdict")
JOB_KEYS = ("job_id", "issue_ref", "title", "src", "src_title", "dst", "dst_title", "dst_role", "prj",
            "dispatched_ts", "done_ts", "status", "report")
ISO_KEYS = ("kind", "engine", "path_hint", "branch", "base_branch", "base_sha", "head_sha", "commits", "created_ts", "exists")
REVIEW_KEYS = ("state", "authority", "authority_reason", "h_class", "decided")
FILE_KEYS = ("path", "status", "old_path", "add", "del", "binary", "kind", "collapsed", "generated", "apply",
             "in_scope", "scope_reason", "symbols", "conflict")
TEST_KEYS = ("command", "ran_at", "tested_sha", "head_sha", "verdict", "total", "pass", "fail", "skip", "partial",
             "new", "regression", "evidence", "rows")
ROW_KEYS = ("id", "name", "kind", "result", "ms", "note", "red_first", "red_note", "fail_excerpt")
MERGE_KEYS = ("target", "method", "target_head_sha", "behind", "verdict", "conflicts", "worktree_overlap", "regen",
              "ledger_apply", "checked_at")
SCOPE_KEYS = ("verdict", "basis", "out_of_scope", "exempt")
ISSUE_KEYS = ("ref", "prj", "id", "title", "section", "parent", "close_plan", "spec_files")
PLAN_KEYS = ("move_to", "record_hash", "tool", "closes_parent")
ACTION_KEYS = ("id", "enabled", "reason", "requires_ack", "needs_note")
VERDICT_KEYS = ("tests", "merge", "scope", "can_approve", "blockers")
LIST_ROW_KEYS = ("job_id", "issue_ref", "title", "dst_title", "src_title", "files", "add", "del", "tests",
                 "tests_total", "merge", "scope", "authority", "h_class", "state", "ready_ts", "report_line")
DIFF_KEYS = ("path", "head_sha", "hunks", "hunks_total", "total_lines", "truncated")
HUNK_KEYS = ("old_start", "old_lines", "new_start", "new_lines", "header", "lines")

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,159}$")
_SHA_RE = re.compile(r"^[0-9a-f]{8}$")


# ── 작은 도구 ────────────────────────────────────────────────────────────────

def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _kb(o):
    return len(json.dumps(o, ensure_ascii=False).encode("utf-8")) / 1024.0


def _walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_keys(v)


def _cut(s, n):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def _tests_verdict(t, head):
    """테스트 판정 — 서버 한 곳. 전 행 pass ∧ 같은 커밋이어야 pass, 다른 커밋이면 stale, 원천이 없으면 none (R2·R3)."""
    if not t or not t.get("rows") and not t.get("total"):
        return "none"
    if t.get("tested_sha") != head:
        return "stale"
    return "pass" if t.get("pass") == t.get("total") and t.get("total", 0) > 0 else "fail"


# ── 판정 (R1) ────────────────────────────────────────────────────────────────

def _phrase(code, rv):
    t, mg = rv.get("tests") or {}, rv.get("merge") or {}
    if code == "not_ready":
        return f"검토 상태가 {rv['review']['state']} — ready 가 아님"
    if code == "tests_fail":
        n = (t.get("fail", 0) + t.get("partial", 0) + t.get("skip", 0)) or 1
        return f"테스트 실패 {n}행"
    if code == "tests_stale":
        return "테스트가 현재 커밋(head)이 아닌 시점의 결과"
    if code == "tests_none":
        return "테스트 결과 없음"
    if code == "merge_conflict":
        return f"병합 충돌 {len(mg.get('conflicts') or []) or 1}파일"
    if code == "worktree_overlap":
        return "공유 트리에 같은 파일 미커밋 변경"
    if code == "isolation_missing":
        return "격리 worktree·브랜치가 없음"
    if code == "issue_not_open":
        return "이슈가 진행중(🚧)이 아님"
    return f"권한 부족 — {rv['review']['authority']} 이상 필요"


def _blockers(rv, caller):
    out = []
    if rv["review"]["state"] != "ready":
        out.append("not_ready")
    tv = _tests_verdict(rv.get("tests"), rv["isolation"]["head_sha"])
    if tv != "pass":
        out.append({"fail": "tests_fail", "stale": "tests_stale", "none": "tests_none"}[tv])
    mg = rv["merge"]
    if mg["verdict"] == "conflict":
        out.append("merge_conflict")
    if mg["verdict"] == "overlap" or mg.get("worktree_overlap"):
        out.append("worktree_overlap")
    if not rv["isolation"]["exists"]:
        out.append("isolation_missing")
    if not str(rv["issue"]["section"]).startswith("🚧"):
        out.append("issue_not_open")
    if RANK.get(caller, 0) < RANK[rv["review"]["authority"]]:
        out.append("authority")
    return [b for b in BLOCKERS if b in out]


def suggest_note(rv):
    """재배분 메모 초안(≤400자) — 실패 행·충돌·명세 밖에서 만든다. 고칠 것이 없으면 None."""
    parts = []
    t = rv.get("tests") or {}
    for row in (t.get("rows") or []):
        if row["result"] in ("fail", "partial"):
            parts.append(f"{row['id']} {row['name']} 실패 수정")
    mg = rv["merge"]
    if mg.get("conflicts"):
        parts.append(f"{mg['target']} 최신으로 리베이스 후 {', '.join(os.path.basename(p) for p in mg['conflicts'])} 충돌 해소")
    outs = [os.path.basename(f["path"]) for f in rv["files"] if f.get("in_scope") is False]
    if outs:
        parts.append(f"{', '.join(outs)} 변경은 명세 밖이라 분리")
    return _cut(" · ".join(parts), 400) if parts else None


def judge(rv, caller="human"):
    """(actions, verdict) — 요약 문서의 판정 필드를 서버 규칙으로 다시 계산한다. 호출자 권한(`caller`)이 낮으면 authority 가 막는다."""
    blockers = _blockers(rv, caller)
    can = not blockers
    reason = _cut(" · ".join(_phrase(b, rv) for b in blockers), 120) if blockers else None
    acks = []
    if rv["scope"]["out_of_scope"] > 0:
        acks.append("scope_out_of_spec")
    if rv["issue"]["close_plan"]["closes_parent"]:
        acks.append("closes_parent")
    if rv["merge"]["verdict"] == "behind":
        acks.append("merge_behind")
    state_ok = rv["review"]["state"] in OPEN_FOR_REVIEW
    authority_ok = RANK.get(caller, 0) >= RANK[rv["review"]["authority"]]
    other_reason = None
    if not (state_ok and authority_ok):
        other_reason = _cut(" · ".join(([f"검토 상태가 {rv['review']['state']} — 재배분·반려는 ready·partial 에서만"] if not state_ok else [])
                                       + ([_phrase("authority", rv)] if not authority_ok else [])), 120)
    other_ok = other_reason is None
    actions = [
        {"id": "approve", "enabled": can, "reason": reason, "requires_ack": acks, "needs_note": False},
        {"id": "reassign", "enabled": other_ok, "reason": other_reason, "requires_ack": [], "needs_note": True},
        {"id": "reject", "enabled": other_ok, "reason": other_reason, "requires_ack": [], "needs_note": True},
    ]
    verdict = {"tests": _tests_verdict(rv.get("tests"), rv["isolation"]["head_sha"]), "merge": rv["merge"]["verdict"],
               "scope": rv["scope"]["verdict"], "can_approve": can, "blockers": blockers}
    return actions, verdict


def finalize(rv, caller="human"):
    """저장된 요약을 서버 판정으로 덮어쓴다 — 저장본의 판정·verdict 가 어긋나거나 변조돼도 화면에는 서버 계산만 나간다(R1)."""
    rv = json.loads(json.dumps(rv))                                  # 깊은 복사 — 입력 불변
    if rv.get("tests"):
        rv["tests"]["verdict"] = _tests_verdict(rv["tests"], rv["isolation"]["head_sha"])
    actions, verdict = judge(rv, caller)
    note = next((a.get("suggested_note") for a in rv.get("actions") or [] if a.get("id") == "reassign"), None) or suggest_note(rv)
    if note:
        actions[1]["suggested_note"] = note
    rv["actions"], rv["verdict"] = actions, verdict
    return rv


# ── 검증기 ───────────────────────────────────────────────────────────────────

def _keys(errs, p, o, want, opt=()):
    if not isinstance(o, dict):
        errs.append(f"{p}: 객체가 아님")
        return False
    miss, extra = set(want) - set(o), set(o) - set(want) - set(opt)
    if miss:
        errs.append(f"{p}: 필수 키 누락 {sorted(miss)}")
    if extra:
        errs.append(f"{p}: 모르는 키 {sorted(extra)}")
    return not miss and not extra


def _one(errs, p, v, closed):
    if v not in closed:
        errs.append(f"{p}: 닫힌 집합 밖 {v!r}")


def _str(errs, p, v, n, null=False):
    if v is None and null:
        return
    if not isinstance(v, str):
        errs.append(f"{p}: 문자열이 아님")
    elif len(v) > n:
        errs.append(f"{p}: {n}자 초과({len(v)})")


def _sha(errs, p, v):
    if not (isinstance(v, str) and _SHA_RE.match(v)):
        errs.append(f"{p}: sha 8자(hex) 아님 {v!r}")


def _envelope(errs, o):
    if o.get("schema") != SCHEMA:
        errs.append(f"schema: {SCHEMA} 아님")
    for k in ("generated", "seq"):
        if not _int(o.get(k)):
            errs.append(f"{k}: epoch/정수 아님(C2)")
    if not isinstance(o.get("stale"), bool):
        errs.append("stale: bool 아님")
    dg = o.get("degraded")
    if not isinstance(dg, list):
        errs.append("degraded: 목록 아님")
    else:
        for d in dg:
            _one(errs, "degraded[]", d, DEGRADED)
    e = o.get("error")
    if e is not None:
        if not (isinstance(e, dict) and set(e) == {"code", "message"} and isinstance(e["code"], str) and isinstance(e["message"], str)):
            errs.append("error: {code,message} 아님")


def validate_review(o):
    """`GET /fbot-map/review/{job}.json` 본문 검증 → 오류 문자열 목록(빈 목록 = 통과)."""
    errs = []
    if not isinstance(o, dict):
        return ["본문이 객체가 아님"]
    if o.get("error"):                                               # 전체 실패 봉투 — 본문 구획 없음
        if set(o) != set(ENVELOPE):
            errs.append(f"error 봉투는 {list(ENVELOPE)} 만: {sorted(set(o) ^ set(ENVELOPE))}")
        _envelope(errs, o)
        return errs
    if not _keys(errs, "최상위", o, TOP):
        return errs
    _envelope(errs, o)
    for k in _walk_keys(o):
        if k in FORBIDDEN_KEYS:
            errs.append(f"금지 키 {k}(R7)")
    if _kb(o) > SUMMARY_KB:
        errs.append(f"요약 {SUMMARY_KB}KB 초과")
    j, iso, rv = o["job"], o["isolation"], o["review"]
    if _keys(errs, "job", j, JOB_KEYS):
        _str(errs, "job.title", j["title"], 120)
        _one(errs, "job.status", j["status"], JOB_STATUS)
        _str(errs, "job.prj", j["prj"], 20, null=True)
        for k in ("dispatched_ts",):
            if not _int(j[k]):
                errs.append(f"job.{k}: int 아님")
        if j["done_ts"] is not None and not _int(j["done_ts"]):
            errs.append("job.done_ts: int|null 아님")
        if _keys(errs, "job.report", j["report"], ("text", "source", "ts")):
            _str(errs, "job.report.text", j["report"]["text"], 600)
            _one(errs, "job.report.source", j["report"]["source"], ("defer", "issue_result"))
    if _keys(errs, "isolation", iso, ISO_KEYS):
        _one(errs, "isolation.kind", iso["kind"], ("worktree",))
        _one(errs, "isolation.engine", iso["engine"], ENGINES)
        _sha(errs, "isolation.base_sha", iso["base_sha"])
        _sha(errs, "isolation.head_sha", iso["head_sha"])
        if str(iso["path_hint"]).startswith("/") or "/Users/" in str(iso["path_hint"]):
            errs.append("isolation.path_hint: 절대경로 금지(R7)")
        if not isinstance(iso["exists"], bool):
            errs.append("isolation.exists: bool 아님")
    if _keys(errs, "review", rv, REVIEW_KEYS):
        _one(errs, "review.state", rv["state"], STATES)
        _one(errs, "review.authority", rv["authority"], AUTHORITIES)
        _str(errs, "review.authority_reason", rv["authority_reason"], 100)
        if rv["h_class"] is not None:
            _one(errs, "review.h_class", rv["h_class"], H_CLASSES)
    files = o["files"] if isinstance(o["files"], list) else []
    st = o["stats"]
    if _keys(errs, "stats", st, ("files", "add", "del", "by_kind")):
        if st["files"] != len(files):
            errs.append("stats.files ≠ 파일 수")
        if st["add"] != sum(f.get("add", 0) for f in files) or st["del"] != sum(f.get("del", 0) for f in files):
            errs.append("stats.add/del ≠ Σ files")
        bk = st["by_kind"]
        if isinstance(bk, dict):
            for k in bk:
                _one(errs, "stats.by_kind", k, KINDS)
            if sum(v.get("add", 0) for v in bk.values()) != st["add"] or sum(v.get("files", 0) for v in bk.values()) != st["files"]:
                errs.append("stats.by_kind 합 ≠ stats")
    conflicts = set(o["merge"].get("conflicts") or []) if isinstance(o["merge"], dict) else set()
    for f in files:
        if not _keys(errs, f"files[{f.get('path') if isinstance(f, dict) else '?'}]", f, FILE_KEYS):
            continue
        _one(errs, "files.kind", f["kind"], KINDS)
        _one(errs, "files.apply", f["apply"], APPLY)
        _one(errs, "files.status", f["status"], ("A", "M", "D", "R"))
        if (f["apply"] == "issue-tx") != (f["kind"] == "ledger"):
            errs.append(f"ledger↔issue-tx 짝 불일치 {f['path']}")
        if len(f["symbols"]) > 5:
            errs.append(f"symbols 최대 5개 {f['path']}")
        _str(errs, "files.scope_reason", f["scope_reason"], 40)
        if f["kind"] == "ledger" and f["path"] in conflicts:
            errs.append(f"ledger 파일이 merge.conflicts 에 포함 {f['path']}")
        if f["conflict"] != (f["path"] in conflicts):
            errs.append(f"files.conflict ↔ merge.conflicts 불일치 {f['path']}")
    if len(files) > 1 and all(isinstance(f, dict) and set(FILE_KEYS) <= set(f) for f in files):
        keys = [(0 if f["in_scope"] is False else 1, 0 if f["conflict"] else 1, KIND_ORDER.get(f["kind"], 9), -(f["add"] + f["del"])) for f in files]
        if keys != sorted(keys):
            errs.append("files 정렬 위반(C6: 명세 밖 → 충돌 → kind → 변경량)")
    t = o["tests"]
    if t is not None and _keys(errs, "tests", t, TEST_KEYS):
        _one(errs, "tests.verdict", t["verdict"], TEST_VERDICT)
        _sha(errs, "tests.tested_sha", t["tested_sha"])
        if t["head_sha"] != iso["head_sha"]:
            errs.append("tests.head_sha ≠ isolation.head_sha")
        _str(errs, "tests.command", t["command"], 120)
        if len(t["evidence"]) > 3 or any(len(x) > 90 for x in t["evidence"]):
            errs.append("tests.evidence 최대 3줄 × 90자")
        rows = t["rows"]
        for row in rows:
            if _keys(errs, f"tests.rows[{row.get('id') if isinstance(row, dict) else '?'}]", row, ROW_KEYS):
                _one(errs, "rows.kind", row["kind"], ROW_KIND)
                _one(errs, "rows.result", row["result"], ROW_RESULT)
                _one(errs, "rows.red_first", row["red_first"], RED_FIRST)
                _str(errs, "rows.note", row["note"], 120)
                _str(errs, "rows.red_note", row["red_note"], 80, null=True)
                _str(errs, "rows.fail_excerpt", row["fail_excerpt"], 240, null=True)
        if all(isinstance(x, dict) and "result" in x for x in rows):
            for k in ROW_RESULT:
                if sum(1 for x in rows if x["result"] == k) != t[k]:
                    errs.append(f"tests.{k} 합계 불일치")
            if len(rows) != t["total"]:
                errs.append("tests.total 불일치")
            if sum(1 for x in rows if x["kind"] == "new") != t["new"] or sum(1 for x in rows if x["kind"] == "regression") != t["regression"]:
                errs.append("tests.new/regression 불일치")
            order = {"fail": 0, "partial": 1, "skip": 2, "pass": 3}
            ks = [(order[x["result"]], 0 if x["kind"] == "new" else 1) for x in rows if x["result"] in order and x["kind"] in ROW_KIND]
            if ks != sorted(ks):
                errs.append("tests.rows 정렬 위반(fail→partial→skip→pass, new→regression)")
    mg = o["merge"]
    if _keys(errs, "merge", mg, MERGE_KEYS):
        _one(errs, "merge.verdict", mg["verdict"], MERGE_VERDICT)
        _one(errs, "merge.method", mg["method"], MERGE_METHOD)
        _sha(errs, "merge.target_head_sha", mg["target_head_sha"])
    sc = o["scope"]
    if _keys(errs, "scope", sc, SCOPE_KEYS):
        _one(errs, "scope.verdict", sc["verdict"], SCOPE_VERDICT)
        _one(errs, "scope.basis", sc["basis"], ("issue_spec", "none"))
        if sc["out_of_scope"] != sum(1 for f in files if isinstance(f, dict) and f.get("in_scope") is False):
            errs.append("scope.out_of_scope ≠ in_scope=false 파일 수")
    iss = o["issue"]
    if _keys(errs, "issue", iss, ISSUE_KEYS):
        _str(errs, "issue.title", iss["title"], 120)
        if len(iss["spec_files"]) > 20:
            errs.append("issue.spec_files 최대 20개")
        if _keys(errs, "issue.close_plan", iss["close_plan"], PLAN_KEYS):
            par = iss["parent"]
            want = (not par["open_children"]) if par else False
            if iss["close_plan"]["closes_parent"] != want:
                errs.append("close_plan.closes_parent ↔ parent.open_children 불일치")
    acts = o["actions"]
    if not (isinstance(acts, list) and [a.get("id") for a in acts if isinstance(a, dict)] == list(ACTION_IDS)):
        errs.append("actions 는 승인·재배분·반려 3개 순서 고정")
    else:
        for a in acts:
            _keys(errs, f"actions[{a['id']}]", a, ACTION_KEYS, opt=("suggested_note",))
            for x in a.get("requires_ack", []):
                _one(errs, "requires_ack", x, ACKS)
            _str(errs, "actions.reason", a.get("reason"), 120, null=True)
            if a.get("suggested_note") is not None:
                if a["id"] != "reassign":
                    errs.append("suggested_note 는 reassign 에서만")
                _str(errs, "actions.suggested_note", a["suggested_note"], 400)
    v = o["verdict"]
    if _keys(errs, "verdict", v, VERDICT_KEYS):
        for b in v["blockers"]:
            _one(errs, "verdict.blockers", b, BLOCKERS)
    # 판정 일관성(계약 §8) — 저장된 판정이 서버 계산과 같아야 한다(R1·R2·R3)
    if not errs:
        ja, jv = judge(o)
        if t is not None and t["verdict"] != jv["tests"]:
            errs.append(f"tests.verdict {t['verdict']} ≠ 서버 판정 {jv['tests']}")
        if v != jv:
            errs.append(f"verdict 가 서버 계산과 다름: 저장 {v} / 서버 {jv}")
        for a, b in zip(acts, ja):
            for k in ("enabled", "reason", "requires_ack", "needs_note"):
                if a[k] != b[k]:
                    errs.append(f"actions[{a['id']}].{k} 가 서버 계산과 다름(R1): {a[k]!r} ≠ {b[k]!r}")
        if sc["verdict"] == "ok" and sc["out_of_scope"] > 0 or sc["verdict"] == "warn" and sc["out_of_scope"] == 0:
            errs.append("scope.verdict ↔ out_of_scope 불일치")
    return errs


def validate_diff(o, review=None):
    """`GET …/diff.json` 본문 검증. `review` 를 주면 path 가 요약 files 에 있는지 대조한다."""
    errs = []
    if not isinstance(o, dict):
        return ["본문이 객체가 아님"]
    if not _keys(errs, "diff", o, DIFF_KEYS, opt=("binary",)):
        return errs
    _sha(errs, "diff.head_sha", o["head_sha"])
    if review is not None and o["path"] not in {f["path"] for f in review.get("files", [])}:
        errs.append("diff.path 가 요약 files 에 없음(경로 순회 방지)")
    if _kb(o) > DIFF_KB:
        errs.append(f"diff {DIFF_KB}KB 초과")
    if not (_int(o["hunks_total"]) and _int(o["total_lines"]) and isinstance(o["truncated"], bool)):
        errs.append("hunks_total/total_lines/truncated 형식")
    shown = sum(len(h.get("lines") or []) for h in o["hunks"] if isinstance(h, dict))
    if o["truncated"] and not (o["hunks_total"] > len(o["hunks"]) or o["total_lines"] > shown):
        errs.append("truncated=true 인데 잘린 구간도 줄도 없음(hunks_total·total_lines 가 응답과 같음)")
    if not o["truncated"] and o["hunks_total"] != len(o["hunks"]):
        errs.append("truncated=false 인데 hunks_total ≠ hunks 수")
    for h in o["hunks"]:
        if _keys(errs, "hunk", h, HUNK_KEYS):
            _str(errs, "hunk.header", h["header"], 80)
            for ln in h["lines"]:
                if not (isinstance(ln, dict) and set(ln) == {"t", "o", "n", "s"}):
                    errs.append("line 키는 t,o,n,s")
                    break
                _one(errs, "line.t", ln["t"], (" ", "+", "-"))
                if len(ln["s"]) > 400:
                    errs.append("line.s 400자 초과")
                    break
    return errs


def validate_list(o):
    errs = []
    if not isinstance(o, dict):
        return ["본문이 객체가 아님"]
    if not _keys(errs, "목록", o, ("schema", "generated", "seq", "counts", "rows")):
        return errs
    if o["schema"] != LIST_SCHEMA:
        errs.append(f"schema: {LIST_SCHEMA} 아님")
    for k in ("generated", "seq"):
        if not _int(o[k]):
            errs.append(f"{k}: int 아님")
    _keys(errs, "counts", o["counts"], ("ready", "human", "lead", "chief"))
    if _kb(o) > LIST_KB:
        errs.append(f"목록 {LIST_KB}KB 초과")
    for row in o["rows"]:
        if _keys(errs, "행", row, LIST_ROW_KEYS):
            _one(errs, "행.tests", row["tests"], TEST_VERDICT)
            _one(errs, "행.merge", row["merge"], MERGE_VERDICT)
            _one(errs, "행.scope", row["scope"], SCOPE_VERDICT)
            _one(errs, "행.authority", row["authority"], AUTHORITIES)
            _one(errs, "행.state", row["state"], STATES)
            if row["h_class"] is not None:
                _one(errs, "행.h_class", row["h_class"], H_CLASSES)
            _str(errs, "행.report_line", row["report_line"], 100)
            _str(errs, "행.title", row["title"], 120)
    ao = {"human": 0, "chief": 1, "lead": 2}
    ks = [(ao.get(r.get("authority"), 9), r.get("ready_ts", 0)) for r in o["rows"] if isinstance(r, dict)]
    if ks != sorted(ks):
        errs.append("목록 정렬 위반(authority human→chief→lead, ready_ts 오래된 순)")
    return errs


def diff_is_stale(diff, review):
    """diff 가 요약보다 낡았는가 — 화면이 «새 커밋 도착» 띠를 그린다(검증 오류는 아님)."""
    return diff.get("head_sha") != review["isolation"]["head_sha"]


def fit_diff(o, limit_kb=DIFF_KB):
    """예산(80KB)을 넘으면 뒤쪽 구간부터 버리고 `truncated=true` — 구간 단위로만 자른다."""
    o = dict(o)
    hunks = list(o.get("hunks") or [])
    o["hunks"] = hunks
    while hunks and _kb(o) > limit_kb:
        hunks.pop()
        o["truncated"] = True
    return o


# ── 쓰기 전 검사 (실행은 범위 밖) ────────────────────────────────────────────

def actor_level(actor):
    """actor → 권한 등급 이름(`human`·`chief`·`lead`). 워커·모르는 주체는 None — 승인 권한이 없다."""
    if actor == "human":
        return "human"
    if isinstance(actor, str) and actor.startswith("fbot-chief"):
        return "chief"
    if isinstance(actor, str) and actor.startswith("fbot-lead"):
        return "lead"
    return None


def _err(status, code, message, **extra):
    body = {"schema": SCHEMA, "error": {"code": code, "message": message}}
    body.update(extra)
    return status, body


def check_decision_request(rv, req, rank_of=None):
    """`POST …/decision` 요청을 **실행 없이** 검사 → (HTTP 상태, 본문). 200 = 실행해도 되는 요청.
    순서: 형식 400 → 권한 403 → 이미 처리됨 409 → head_moved 409 → 비활성 412 → 메모 422 → 확인 422.
    `rank_of(actor)` → 1(lead)·2(chief)·3(human)·0(승인 불가) — 호출자 등급의 단일 지점(D-R6, prj3 정책 `can_approve`/`actor_rank`).
    주지 않으면 종전 임시 규칙(`actor_level`)이다 — 실행기(fbot_review_exec)는 항상 정책에서 만든 `rank_of` 를 넘긴다."""
    if not isinstance(req, dict):
        return _err(400, "bad_request", "본문이 객체가 아님")
    action, note, ack, retry = req.get("action"), req.get("note"), req.get("ack", []), req.get("retry")
    if action not in ACTION_IDS:
        return _err(400, "bad_request", f"action 은 {'·'.join(ACTION_IDS)}")
    if not (isinstance(req.get("expected_head"), str) and _SHA_RE.match(req["expected_head"])):
        return _err(400, "bad_request", "expected_head 는 8자 sha")
    key = req.get("idempotency_key")
    if not (isinstance(key, str) and 8 <= len(key) <= 80):
        return _err(400, "bad_request", "idempotency_key 는 8~80자")
    if not (isinstance(req.get("actor"), str) and req["actor"]):
        return _err(400, "bad_request", "actor 필수")
    if note is not None and not (isinstance(note, str) and len(note) <= 800):
        return _err(400, "bad_request", "note 는 800자 이하 문자열")
    if not (isinstance(ack, list) and all(isinstance(x, str) for x in ack)):
        return _err(400, "bad_request", "ack 는 문자열 목록")
    if retry is not None and (retry not in RETRY_IDS or action != "approve"):
        return _err(400, "bad_request", f"retry 는 approve 의 {'·'.join(RETRY_IDS)} 만(merge 는 다시 실행하지 않음)")
    level = actor_level(req["actor"]) if rank_of is None else (AUTHORITIES[rank_of(req["actor"]) - 1] if 1 <= rank_of(req["actor"]) <= len(AUTHORITIES) else None)
    if RANK.get(level, 0) < RANK[rv["review"]["authority"]]:
        return _err(403, "authority", f"{rv['review']['authority']} 이상만 처리할 수 있음")
    state = rv["review"]["state"]
    if state in DONE_STATES:
        return _err(409, "already_decided", f"이미 처리됨({state})")
    if req["expected_head"] != rv["isolation"]["head_sha"]:
        return _err(409, "head_moved", "워커가 새 커밋을 얹음 — 다시 보기")
    if retry is not None:
        if state != "partial":
            return _err(412, "precondition_failed", "retry 는 partial 에서만", reasons=["not_ready"])
        if retry not in RETRY_IDS:
            return _err(400, "bad_request", "retry 단계 오류")
        return 200, {"schema": SCHEMA, "accepted": True, "action": action, "retry": retry}
    acts, verdict = judge(rv, level)
    cur = next(a for a in acts if a["id"] == action)
    if not cur["enabled"]:
        reasons = verdict["blockers"] if action == "approve" else (["not_ready"] if state not in OPEN_FOR_REVIEW else ["authority"])
        return _err(412, "precondition_failed", cur["reason"] or "지금은 처리할 수 없음", reasons=reasons)
    if cur["needs_note"] and not (isinstance(note, str) and note.strip()):
        return _err(422, "note_required", "메모 필수")
    missing = [a for a in cur["requires_ack"] if a not in ack]
    if missing:
        return _err(422, "ack_required", "확인 항목을 체크해야 함", missing=missing)
    return 200, {"schema": SCHEMA, "accepted": True, "action": action}


# ── 저장소 (manifest 자리 — 읽기 전용) ───────────────────────────────────────

class ReviewStore:
    """`{dir}/{job_id}.json`(요약)·`{job_id}.diff.json`(경로→diff 본문 맵) 을 읽는다. 쓰는 것은 `mark_decided` 의 상태 갱신 하나뿐.
    원천은 prj3#Issue1191 export(`fbot-review-export.py write_review`)가 같은 디렉터리·같은 계약으로 쓴다."""

    def __init__(self, directory):
        self.dir = directory

    def _path(self, job_id, suffix=".json"):
        if not (isinstance(job_id, str) and _ID_RE.match(job_id)) or job_id.endswith(".diff") or ".." in job_id:
            return None
        return os.path.join(self.dir, job_id + suffix)

    @staticmethod
    def _read(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def get(self, job_id, caller="human"):
        p = self._path(job_id)
        doc = self._read(p) if p else None
        if not isinstance(doc, dict) or doc.get("error"):
            return None
        try:
            return finalize(doc, caller)
        except (KeyError, TypeError):
            return None                                              # 형태가 깨진 저장본은 없는 것으로 — 목록이 죽지 않게

    def diff(self, job_id, path):
        rv = self.get(job_id)
        if rv is None or path not in {f["path"] for f in rv["files"]}:
            return None
        p = self._path(job_id, ".diff.json")
        m = self._read(p) if p else None
        body = m.get(path) if isinstance(m, dict) else None
        return fit_diff(body) if isinstance(body, dict) else None

    def _all(self):
        try:
            names = sorted(os.listdir(self.dir))
        except OSError:
            return []
        out = []
        for n in names:
            if not n.endswith(".json") or n.endswith(".diff.json") or not _ID_RE.match(n[:-5]):
                continue
            rv = self.get(n[:-5])
            if rv is not None:
                out.append(rv)
        return out

    @staticmethod
    def _row(rv):
        j, t = rv["job"], rv.get("tests") or {}
        first = re.split(r"(?<=[.。!?])\s", j["report"]["text"].strip(), maxsplit=1)[0]
        return {"job_id": j["job_id"], "issue_ref": j["issue_ref"], "title": _cut(j["title"], 120), "dst_title": j["dst_title"],
                "src_title": j["src_title"], "files": rv["stats"]["files"], "add": rv["stats"]["add"], "del": rv["stats"]["del"],
                "tests": rv["verdict"]["tests"], "tests_total": t.get("total", 0), "merge": rv["merge"]["verdict"],
                "scope": rv["scope"]["verdict"], "authority": rv["review"]["authority"], "h_class": rv["review"]["h_class"],
                "state": rv["review"]["state"], "ready_ts": j["report"]["ts"], "report_line": _cut(first, 100)}

    def list(self, query, now):
        q = query or {}
        csv = lambda k, closed, default: [x for x in (q.get(k) or default).split(",") if x] if (q.get(k) or default) else []
        states = csv("state", STATES, "ready,partial")
        auths = csv("authority", AUTHORITIES, "")
        for s in states:
            if s not in STATES:
                raise ValueError(f"state 형식 오류: {s!r}")
        for a in auths:
            if a not in AUTHORITIES:
                raise ValueError(f"authority 형식 오류: {a!r}")
        raw = q.get("limit")
        try:
            limit = 20 if raw in (None, "") else int(raw)
        except ValueError:
            raise ValueError(f"limit 형식 오류: {raw!r}")
        if not 1 <= limit <= 50:
            raise ValueError("limit 은 1~50")
        prj = (q.get("prj") or "").strip() or None
        every = self._all()
        counts = {"ready": 0, "human": 0, "lead": 0, "chief": 0}
        for rv in every:
            if rv["review"]["state"] == "ready":
                counts["ready"] += 1
                counts[rv["review"]["authority"]] += 1
        rows = [self._row(rv) for rv in every
                if rv["review"]["state"] in states and (not auths or rv["review"]["authority"] in auths)
                and (prj is None or rv["job"]["prj"] == prj)]
        ao = {"human": 0, "chief": 1, "lead": 2}
        rows.sort(key=lambda x: (ao[x["authority"]], x["ready_ts"]))
        rows = rows[:limit]
        out = {"schema": LIST_SCHEMA, "generated": now, "seq": max([rv["seq"] for rv in every] or [0]), "counts": counts, "rows": rows}
        while rows and _kb(out) > LIST_KB:
            rows.pop()
        return out

    def mark_decided(self, job_id, state, decided, now=None):
        """결정 뒤 요약 문서의 상태만 바꾼다 — prj3 export `update_state` 와 같은 결과(`isolation.exists=false`·generated=seq=now).
        판정 필드는 다시 서버 규칙으로 계산하고(R1) 검증을 통과해야만 원자적으로 쓴다. 쓴 문서를 돌려준다."""
        p = self._path(job_id)
        doc = self._read(p) if p else None
        if not isinstance(doc, dict):
            raise ValueError(f"요약 문서 없음: {job_id}")
        if state not in STATES:
            raise ValueError(f"state 형식 오류: {state!r}")
        out = json.loads(json.dumps(doc))
        out["review"]["state"], out["review"]["decided"] = state, decided
        out["isolation"]["exists"] = False
        out["generated"] = out["seq"] = int(now or time.time())
        out = finalize(out, "human")
        errs = validate_review(out)
        if errs:
            raise ValueError("fbot-review/1 상태 갱신 검증 실패: " + " | ".join(errs[:5]))
        tmp = p + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
        os.replace(tmp, p)
        return out
