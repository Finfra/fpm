#!/usr/bin/env python3
# test_ledger_close_issue697.py — prj1#Issue697 (plan S1-a) 회귀 테스트: approve → main 승격 → D-R2 원장 종결
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 짝: test_fbot_review_exec_issue663_11_3.py(실행기 본체) · 계약 _doc_arch/diff-review-flow.md
# 왜: 승인 실행이 작업 브랜치 반영에서 멈추고 장부는 `ledger_skipped` 로 알리기만 했다 — main 도달·원장 종결이 없어 M3a·M3b 측정이 불가했다.
#   지키는 것:
#     ① 승인 → 작업 브랜치 커밋(prj3 `--commit`) → main 승격(ff-only, 로컬 ref 만 — push·태그 없음) → 원장 종결(issue-tx move + 해결 표기 + 이슈 블록만 커밋)
#     ② 타 세션 미커밋분 무접촉 — 다른 이슈 블록의 미커밋 수정·다른 파일 staged·untracked 가 그대로 남는다(issue-tx commit --issues 회귀)
#     ③ 부분 실패는 숨기지 않는다 — main 이 ff 불가면 200 partial(merge=failed·ledger=pending, 장부 무변경) → `retry:"ledger"` 로 이어 닫는다
#     ④ 판정은 `fbot_review.finalize` 단일 지점 그대로 — 이 테스트는 새 판정을 만들지 않고 실행 결과만 본다
#   임시 git repo fixture + 스텁 prj3 CLI 만 쓴다 — 본 저장소·~/.claude 의 원장·git 은 건드리지 않는다(issue-tx 락도 임시 경로).
#
# 실행: python3 plugins/fpm-core/services/hub/test_ledger_close_issue697.py
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FIX = os.path.join(HERE, "fixtures", "fbot-review")
READY = "fbotdisp-1793273000-a1c9e2d4"
PASS = FAIL = 0
TMP = tempfile.mkdtemp(prefix="ledger-close-697-")
os.environ["ISSUE_TX_LOCK_ROOT"] = os.path.join(TMP, "lock")          # issue-tx 락을 ~/.claude/cache 에 만들지 않는다
GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
os.environ.update({k: GIT_ENV[k] for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM")})


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {str(detail)[:400]}")


def git(repo, *a, ok=True):
    p = subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, env=GIT_ENV)
    if ok and p.returncode != 0:
        raise RuntimeError(f"git {a}: {p.stderr}")
    return p.stdout.strip()


def is_ancestor(repo, a, b):
    return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", a, b], env=GIT_ENV).returncode == 0


ISSUE_MD = """# Issue Management

* Issue HWM: 7

# 🚧 진행중

## Issue5: 대상 이슈 (등록: 2026-11-01)
* 목적: 대상 본문

### Issue5_1: 서브 (등록: 2026-11-01)
* 목적: 서브 본문

## Issue6: 타 세션 이슈 (등록: 2026-11-01)
* 목적: 남의 것

## Issue7: 두번째 대상 (등록: 2026-11-01)
* 목적: 부모 종결 검증용

# ✅ 완료

## Issue1: 옛 이슈 (해결: 2026-10-01, commit: abcd1234) ✅
* 목적: 옛

# ⏸️ 보류
"""

# 스텁 prj3 CLI — `isolation approve` 를 prj3 fbot-isolation.approve 와 같게 흉내낸다(반영 경로만 `commit --only` 커밋 → merge_sha).
# 호출 인자를 기록해 `--commit` 전달을 검증한다. 실제 patch 적용은 하지 않고 고정 파일을 쓴다(판정·병합 복제 0 — 호출만 검증).
STUB = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
a = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(a) + "\n")
repo = os.environ["STUB_REPO"]
env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
def g(*x):
    return subprocess.run(["git", "-C", repo, *x], capture_output=True, text=True, env=env, check=True).stdout.strip()
if a[:2] == ["isolation", "approve"]:
    paths = ["src/feature.py", "tdd/playlist.md"]
    for p in paths:
        os.makedirs(os.path.dirname(os.path.join(repo, p)), exist_ok=True)
        open(os.path.join(repo, p), "a", encoding="utf-8").write("# 격리 결과 반영\n")
    sha = None
    if "--commit" in a:
        g("add", "-A", "--", *paths)
        g("commit", "-q", "-m", "Merge(isolation): test", "--only", "--", *paths)
        sha = g("rev-parse", "HEAD")
    print(json.dumps({"ok": True, "action": "isolation.approve", "result": {"state": "approved", "applied": paths, "merge_sha": sha, "ledger_skipped": ["Issue.md"]}}))
    sys.exit(0)
print(json.dumps({"ok": True, "result": {"state": "rejected"}}))
'''


def load_ready():
    with open(os.path.join(FIX, READY + ".json"), encoding="utf-8") as f:
        return json.load(f)


def make_review_dir(issue_id="5", parent=None):
    d = tempfile.mkdtemp(prefix="rv-", dir=TMP)
    doc = load_ready()
    doc["issue"]["id"], doc["issue"]["ref"] = issue_id, f"prj1#Issue{issue_id}"
    if parent is not None:
        doc["issue"]["parent"] = parent
        doc["issue"]["close_plan"]["closes_parent"] = not parent["open_children"]
    json.dump(doc, open(os.path.join(d, READY + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
    shutil.copy(os.path.join(FIX, READY + ".diff.json"), d)
    return d, doc


def make_repo(branch="release/0.8.4", with_noise=True):
    """main 위에 작업 브랜치 1커밋 + (선택) 타 세션 미커밋분. 반환: repo 경로."""
    repo = tempfile.mkdtemp(prefix="repo-", dir=TMP)
    git(repo, "init", "-q", "-b", "main")
    open(os.path.join(repo, "Issue.md"), "w", encoding="utf-8").write(ISSUE_MD)
    open(os.path.join(repo, "README.md"), "w", encoding="utf-8").write("init\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    if branch != "main":
        git(repo, "switch", "-q", "-c", branch)
        open(os.path.join(repo, "work.txt"), "w", encoding="utf-8").write("작업 브랜치 선행 커밋\n")
        git(repo, "add", "work.txt")
        git(repo, "commit", "-q", "-m", "work")
    if with_noise:                       # 타 세션 흔적 — 어느 것도 이 승인 흐름이 쓸어담으면 안 된다
        p = os.path.join(repo, "Issue.md")
        s = open(p, encoding="utf-8").read().replace("* 목적: 남의 것", "* 목적: 남의 것 (타 세션 미커밋 수정)")
        open(p, "w", encoding="utf-8").write(s)
        open(os.path.join(repo, "other.txt"), "w", encoding="utf-8").write("타 세션 staged\n")
        git(repo, "add", "other.txt")
        open(os.path.join(repo, "scratch.tmp"), "w", encoding="utf-8").write("untracked\n")
    return repo


def calls(log):
    try:
        return [json.loads(x) for x in open(log, encoding="utf-8").read().splitlines() if x.strip()]
    except OSError:
        return []


def main():
    import fbot_review as r
    import fbot_review_exec as ex

    stub = os.path.join(TMP, "stub-fbot-lead.py")
    open(stub, "w", encoding="utf-8").write(STUB)
    os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC)
    log = os.path.join(TMP, "calls.log")
    os.environ["STUB_LOG"] = log
    ready = load_ready()
    head = ready["isolation"]["head_sha"]
    auth = ex.load_authority()

    def req(**kw):
        q = dict(action="approve", expected_head=head, idempotency_key="idem-key-" + str(time.time_ns()), actor="human", ack=[], note=None)
        q.update(kw)
        return q

    def mk(repo, issue_id="5", parent=None, **exkw):
        os.environ["STUB_REPO"] = repo
        d, _ = make_review_dir(issue_id, parent)
        store = r.ReviewStore(d)
        e = ex.Executor(store, ex.CliRunner(stub, review_dir=d, python=sys.executable), auth, **exkw)
        open(log, "w").close()
        return store, e

    def steps_of(b):
        return {s["id"]: s for s in b.get("steps", [])}

    def issue_text(repo, rev):
        return git(repo, "show", f"{rev}:Issue.md") if rev else open(os.path.join(repo, "Issue.md"), encoding="utf-8").read()

    def header(repo, rev, n):
        m = re.search(rf"^##+ Issue{n}[: ].*$", issue_text(repo, rev), re.M)
        return m.group(0) if m else None

    def section_of(repo, rev, n):
        sec = None
        for ln in issue_text(repo, rev).splitlines():
            if re.match(r"^# ", ln):
                sec = ln
            if re.match(rf"^## Issue{n}[: ]", ln):
                return sec
        return None

    # ── ① issue-tx 경로 해석 단일 지점 ────────────────────────────────────────
    print("[issue-tx 경로 해석 — 번들 사본 우선 → ~/.claude 폴백, 단일 지점]")
    bundle_tx = os.path.join(ex._bundle_root(), "sh", "issue-tx.py")
    old = {k: os.environ.pop(k, None) for k in ("FPM_ISSUE_TX", "FBOT_ROOT")}
    got = ex.issue_tx_path() if hasattr(ex, "issue_tx_path") else "issue_tx_path 없음"
    check("번들 sh/issue-tx.py 가 있으면 그것을 고른다(Issue692 번들 사본)", os.path.exists(bundle_tx) and got == bundle_tx, got)
    os.environ["FPM_ISSUE_TX"] = os.path.join(TMP, "custom-tx.py")
    open(os.environ["FPM_ISSUE_TX"], "w").write("# x\n")
    check("env FPM_ISSUE_TX 가 최우선(테스트·격리 주입)", hasattr(ex, "issue_tx_path") and ex.issue_tx_path() == os.environ["FPM_ISSUE_TX"])
    os.environ.pop("FPM_ISSUE_TX")
    for k, v in old.items():
        if v is not None:
            os.environ[k] = v

    # ── ② 정상 경로 — 작업 브랜치 → main → 원장 ───────────────────────────────
    print("[정상: approve → 커밋 → main 승격 → 원장 종결 · 타 세션 미커밋분 무접촉]")
    repo = make_repo()
    store, e = mk(repo)
    st, b = e.execute(READY, req(), prj_dir=repo)
    cl = calls(log)
    check("approve 200 · state=merged · steps 4개 고정 순서", st == 200 and b.get("state") == "merged" and [s["id"] for s in b.get("steps", [])] == list(r.STEP_IDS), (st, b))
    check("prj3 CLI 에 `--commit` 을 넘긴다(작업 브랜치 커밋 hash = main 승격·원장 hash 의 원천)", len(cl) == 1 and "--commit" in cl[0], cl)
    s = steps_of(b)
    work_head = git(repo, "rev-parse", "release/0.8.4")
    check("main 이 작업 브랜치 끝까지 승격됨(ff) — 승인 결과 + 원장 종결 커밋이 main 에 도달", git(repo, "rev-parse", "main") == work_head, (git(repo, "rev-parse", "main"), work_head))
    merge_sha = git(repo, "log", "--format=%H", "--grep=Merge(isolation)", "-1")
    check("main 에 격리 결과 커밋이 들어 있다", bool(merge_sha) and is_ancestor(repo, merge_sha, "main"))
    check("steps.merge=done · sha=작업 브랜치 커밋 8자 · 상세에 main 승격", s.get("merge", {}).get("state") == "done" and s["merge"]["sha"] == merge_sha[:8] and "main" in s["merge"]["detail"], s.get("merge"))
    check("steps.ledger=done(skipped 아님) · sha=원장 커밋 8자", s.get("ledger", {}).get("state") == "done" and re.fullmatch(r"[0-9a-f]{8}", s["ledger"]["sha"] or ""), s.get("ledger"))
    check("응답은 더 이상 ledger_skipped 로 «장부 미반영» 을 알리지 않는다", not b.get("ledger_skipped"), b.get("ledger_skipped"))
    check("steps.state 닫힌 5종 · detail ≤120자", bool(s) and all(x["state"] in ("pending", "running", "done", "failed", "skipped") and len(x["detail"]) <= 120 for x in b["steps"]))
    led = git(repo, "log", "--format=%H", "-1")
    check("원장 커밋은 Issue.md 한 파일만", git(repo, "show", "--name-only", "--format=", led).split() == ["Issue.md"], git(repo, "show", "--name-only", "--format=", led))
    check("커밋된 Issue.md: Issue5 가 ✅ 완료 섹션으로 이동", section_of(repo, led, 5) == "# ✅ 완료", section_of(repo, led, 5))
    h = header(repo, led, 5) or ""
    check("헤더에 `(해결: YYYY-MM-DD, commit: <작업 브랜치 커밋 8자>) ✅` hash 기록", f"commit: {merge_sha[:8]}) ✅" in h and re.search(r"\(해결: \d{4}-\d{2}-\d{2}, commit:", h), h)
    check("타 세션 이슈 Issue6 는 커밋본에서 그대로 🚧 (미커밋 수정 미포함)", section_of(repo, led, 6) == "# 🚧 진행중" and "타 세션 미커밋 수정" not in issue_text(repo, led))
    check("타 세션 Issue6 의 미커밋 수정이 워킹트리에 그대로 남아 있다", "남의 것 (타 세션 미커밋 수정)" in issue_text(repo, None))
    d_after = git(repo, "diff", "HEAD", "--", "Issue.md")
    check("Issue.md 의 남은 미커밋 diff 는 타 세션 수정 1줄뿐(내 블록 변경은 전부 커밋됨)", d_after.count("\n-* ") == 1 and d_after.count("\n+* ") == 1 and "Issue5" not in d_after, d_after)
    check("타 세션이 staged 한 other.txt 는 staged 로 남고 커밋에 안 들어감", git(repo, "diff", "--cached", "--name-only") == "other.txt"
          and "other.txt" not in git(repo, "log", "--name-only", "--format=", "-3"), git(repo, "diff", "--cached", "--name-only"))
    check("untracked scratch.tmp 무접촉", os.path.exists(os.path.join(repo, "scratch.tmp")) and "scratch.tmp" in git(repo, "status", "--short"))
    check("remote·tag 무변경(push·태그 없음) — 로컬 ref 승격만", git(repo, "tag") == "" and git(repo, "remote") == "")
    after = store.get(READY)
    check("요약 state=merged · decided.merge_sha=작업 브랜치 커밋 · 검증 통과", after["review"]["state"] == "merged" and after["review"]["decided"]["merge_sha"] == merge_sha and r.validate_review(after) == [], after["review"])
    st2, b2 = e.execute(READY, req(idempotency_key="idem-key-again"), prj_dir=repo)
    check("D-R7: 처리된 건에 새 키 → 409 already_decided(원장 이중 종결 없음)", st2 == 409 and b2["error"]["code"] == "already_decided", (st2, b2))

    # ── ③ main 이 앞서가 ff 불가 → partial, 장부 무변경, retry ledger 로 이어 닫기 ──
    print("[부분 실패: main ff 불가 → 200 partial · 장부 무변경 · retry:ledger]")
    repo = make_repo()
    git(repo, "switch", "-q", "main")                                        # main 에 별도 커밋 → 갈라짐
    open(os.path.join(repo, "main-only.txt"), "w", encoding="utf-8").write("main 선행\n")
    git(repo, "add", "main-only.txt")
    git(repo, "commit", "-q", "-m", "main diverge")
    diverged = git(repo, "rev-parse", "main")
    git(repo, "switch", "-q", "release/0.8.4")
    issue_before = issue_text(repo, None)
    store, e = mk(repo)
    st, b = e.execute(READY, req(), prj_dir=repo)
    s = steps_of(b)
    check("200 정상 응답 + state=partial(오류 아님 — 계약 부분 실패)", st == 200 and b.get("state") == "partial", (st, b))
    check("merge=failed(커밋은 됐으나 main 미도달 — 사유 표기) · ledger=pending(순서: main 이 닫히기 전 장부를 닫지 않는다)",
          s.get("merge", {}).get("state") == "failed" and "main" in s["merge"]["detail"] and s.get("ledger", {}).get("state") == "pending", s)
    check("main 은 그대로(강제 이동·병합 없음)", git(repo, "rev-parse", "main") == diverged)
    check("Issue.md 무변경(장부는 main 도달 뒤에만)", issue_text(repo, None) == issue_before)
    rv = store.get(READY)
    check("요약 state=partial 로 기록 · decided.merge_sha 보존(재시도 원천)", rv["review"]["state"] == "partial" and rv["review"]["decided"]["merge_sha"], rv["review"])
    # 사람이 main 을 정리(ff 가능 상태로) — main 을 작업 브랜치의 조상으로 되돌림
    git(repo, "branch", "-f", "main", git(repo, "merge-base", "main", "release/0.8.4"))
    st, b = e.execute(READY, req(retry="ledger"), prj_dir=repo)
    s = steps_of(b)
    check("retry:ledger → 200 merged · main 승격 → 원장 종결까지 이어서 닫음(merge 는 다시 실행하지 않음: CLI 호출 1회 유지)",
          st == 200 and b.get("state") == "merged" and s.get("ledger", {}).get("state") == "done" and s["merge"]["state"] == "done" and len(calls(log)) == 1, (st, b, calls(log)))
    check("retry 뒤 main == 작업 브랜치 · Issue5 ✅ 이동", git(repo, "rev-parse", "main") == git(repo, "rev-parse", "release/0.8.4") and section_of(repo, "HEAD", 5) == "# ✅ 완료")
    check("요약 state=merged", store.get(READY)["review"]["state"] == "merged")
    st, b = e.execute(READY, req(retry="ledger", idempotency_key="idem-key-retry2"), prj_dir=repo)
    check("merged 된 건의 재시도는 409 already_decided(이중 종결 없음)", st == 409, (st, b))

    # ── ④ 경계 케이스 ───────────────────────────────────────────────────────
    print("[경계: 작업 브랜치=main · 승격 끔 · 다른 worktree 의 main · 서브 이슈 · 부모 종결 · 경로 미해석 · 블록 부재]")
    repo = make_repo(branch="main", with_noise=False)
    store, e = mk(repo)
    st, b = e.execute(READY, req(), prj_dir=repo)
    check("작업 브랜치가 곧 main → 승격은 noop(done) · 원장은 종결", st == 200 and b.get("state") == "merged" and steps_of(b)["merge"]["state"] == "done"
          and steps_of(b)["ledger"]["state"] == "done" and section_of(repo, "HEAD", 5) == "# ✅ 완료", (st, b))

    repo = make_repo(with_noise=False)
    main0 = git(repo, "rev-parse", "main")
    store, e = mk(repo, promote_to="off")
    st, b = e.execute(READY, req(), prj_dir=repo)
    check("승격 끔(promote_to=off) → main 무변경 · merge 상세에 «꺼짐» · 원장은 종결", st == 200 and b.get("state") == "merged" and git(repo, "rev-parse", "main") == main0
          and "꺼" in steps_of(b)["merge"]["detail"] and steps_of(b)["ledger"]["state"] == "done", (st, b))

    repo = make_repo(with_noise=False)
    wt = os.path.join(TMP, "wt-main-" + str(time.time_ns()))
    git(repo, "worktree", "add", "-q", wt, "main")                           # main 이 다른 worktree 에 체크아웃돼 있다
    store, e = mk(repo)
    st, b = e.execute(READY, req(), prj_dir=repo)
    check("main 이 다른 worktree 에 clean 체크아웃 → 그 worktree 에서 ff merge(ref 만 옮기면 그쪽 인덱스가 낡는다)",
          st == 200 and b.get("state") == "merged" and git(wt, "rev-parse", "HEAD") == git(repo, "rev-parse", "release/0.8.4") and git(wt, "status", "--porcelain") == "", (st, b))
    repo = make_repo(with_noise=False)
    wt = os.path.join(TMP, "wt-main-dirty-" + str(time.time_ns()))
    git(repo, "worktree", "add", "-q", wt, "main")
    open(os.path.join(wt, "README.md"), "w", encoding="utf-8").write("dirty\n")
    store, e = mk(repo)
    st, b = e.execute(READY, req(), prj_dir=repo)
    check("그 worktree 가 dirty 면 건드리지 않고 partial(merge=failed)", st == 200 and b.get("state") == "partial" and steps_of(b)["merge"]["state"] == "failed"
          and open(os.path.join(wt, "README.md"), encoding="utf-8").read() == "dirty\n", (st, b))

    repo = make_repo(with_noise=False)
    store, e = mk(repo, issue_id="5_1")
    st, b = e.execute(READY, req(), prj_dir=repo)
    check("서브 이슈(`###`)는 따로 옮기지 않는다 — ledger=skipped + «부모 종결 때 함께» · Issue.md 무변경 · 승인 자체는 merged",
          st == 200 and b.get("state") == "merged" and steps_of(b)["ledger"]["state"] == "skipped" and "부모" in steps_of(b)["ledger"]["detail"]
          and section_of(repo, "HEAD", 5) == "# 🚧 진행중", (st, b))

    repo = make_repo(with_noise=False)
    store, e = mk(repo, issue_id="5_1", parent={"ref": "prj1#Issue5", "open_children": []})
    st, b = e.execute(READY, req(ack=["closes_parent"]), prj_dir=repo)
    h5 = header(repo, "HEAD", 5) or ""
    check("서브가 마지막 열린 서브(closes_parent) → 부모 Issue5 블록을 완료로 이동 · hash 기록", st == 200 and b.get("state") == "merged" and steps_of(b)["ledger"]["state"] == "done"
          and section_of(repo, "HEAD", 5) == "# ✅ 완료" and "commit:" in h5 and "✅" in h5, (st, b, h5))

    repo = make_repo()
    store, e = mk(repo)
    st, b = e.execute(READY, req(), prj_dir=None)
    cl = calls(log)
    check("prj_dir 미해석이면 종전 그대로(추측 금지): `--commit` 없음 · main/장부 무접촉 · ledger=skipped + ledger_skipped 알림",
          st == 200 and b.get("state") == "merged" and cl and "--commit" not in cl[-1] and steps_of(b)["ledger"]["state"] == "skipped" and b.get("ledger_skipped") == ["Issue.md"]
          and git(repo, "rev-parse", "main") != git(repo, "rev-parse", "release/0.8.4"), (st, b))

    repo = make_repo(with_noise=False)
    p = os.path.join(repo, "Issue.md")
    open(p, "w", encoding="utf-8").write(open(p, encoding="utf-8").read().replace("## Issue5:", "## Issue99:"))
    git(repo, "commit", "-qam", "issue5 사라짐")
    store, e = mk(repo)
    st, b = e.execute(READY, req(), prj_dir=repo)
    check("원장에 대상 블록이 없으면 침묵 성공 없이 partial(ledger=failed) — 코드는 이미 main 에 있다", st == 200 and b.get("state") == "partial"
          and steps_of(b)["ledger"]["state"] == "failed" and steps_of(b)["merge"]["state"] == "done", (st, b))

    # 멱등: 이미 종결·커밋된 장부에 다시 닫기 → 새 커밋 없이 done · 승격할 커밋(장부를 마지막으로 건드린 것)을 돌려준다
    repo = make_repo(with_noise=False)
    os.environ["STUB_REPO"] = repo
    rv_issue = load_ready()["issue"]
    rv_issue["id"], rv_issue["ref"] = "5", "prj1#Issue5"
    first = ex.close_ledger(repo, rv_issue, "a" * 40)
    n_commits = git(repo, "rev-list", "--count", "HEAD")
    again = ex.close_ledger(repo, rv_issue, "a" * 40)
    check("close_ledger 멱등: 두 번째는 새 커밋 없이 done · sha=장부를 마지막으로 건드린 커밋", first["state"] == "done" and again["state"] == "done"
          and git(repo, "rev-list", "--count", "HEAD") == n_commits and again["sha"] == git(repo, "log", "-1", "--format=%H", "--", "Issue.md") == first["sha"], (first, again))
    rv_issue["close_plan"]["record_hash"] = False
    repo = make_repo(with_noise=False)
    nohash = ex.close_ledger(repo, rv_issue, "b" * 40)
    check("close_plan.record_hash=false → hash 대신 «없음 — 사유» 표기(완료 판정이 통과하는 형식)", nohash["state"] == "done" and "commit: 없음 — " in (header(repo, "HEAD", 5) or ""), header(repo, "HEAD", 5))

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
