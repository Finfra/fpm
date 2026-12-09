#!/usr/bin/env python3
# fbot-isolation.py — 배분 worktree 격리 결과 회수·승인/반려 반영·정리 (prj3#Issue1191 ①)
#
# ⚠️ 글로벌 SCAR — 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후).
# 🔒 집행: passive — fbot-lead.py `isolation` 서브커맨드가 부르는 라이브러리
# 📚 분류: 예방적 — 배분 결과가 공유 워킹트리를 직접 건드리면 diff 승인 단계가 의미를 잃는다
#
# 역할 경계(prj3#Issue1193 D7) — worktree **생성·cwd 는 네이티브**가 맡는다(`Agent(isolation:"worktree")` ·
#   몸체 기동 `claude --worktree <name>`). 이 모듈은 생성 로직이 없다. 네이티브가 만든 worktree 를 이름으로 찾아
#   ① 결과를 내부 형식(record)으로 회수하고 ② 승인 시 본 워킹트리에 반영 ③ 반려·승인 뒤 정리한다.
#   record 는 **내부 회수 형식**이다(approve 가 patch 를 쓴다) — 화면 payload(`fbot-review/1`, prj1#Issue663_11_3 ⓐ 계약)
#   직렬화는 `lib/fbot-review-export.py` 가 이 record 위에 얹는다(prj3#Issue1191 ②). 이 모듈은 계약 필드를 모른다.
#
# prj3#Issue1221 — ① 반려는 결과를 `refs/fbot/rejected/<job>` 보관 ref(7일)로 남기고 만료 시 `purge_expired` 가 지운다
#   ② 승인은 `commit_msg` 를 줄 때만 반영 경로만 커밋해 `merge_sha` 를 돌려준다(기본은 종전대로 커밋 안 함)
"""배분 worktree 격리 결과 회수·반영·정리."""
import os
import re
import shutil
import subprocess
import tempfile
import time

NAME_PREFIX = "iso-"
# 셸 안전 — fpm-do 가 대상 zsh 로 재파싱하는 값. `iso-` = 배분이 정한 이름(claude -w) · `agent-` = 하네스가 정한 이름
# (실측 2026-10-30: Agent isolation:"worktree" 는 `.claude/worktrees/agent-<agentId>` 로 만들어 이름을 고를 수 없다)
NAME_RE = re.compile(r"(?:iso|agent)-[A-Za-z0-9-]+")
TAIL_BYTES = 2000
TEST_TIMEOUT = 600
# 반려 보관 ref(prj3#Issue1221 ①, prj1 data-contract 5-8) — refs/heads 밖이라 브랜치 목록·HEAD 에 안 뜬다
KEEP_REF_PREFIX = "refs/fbot/rejected/"
KEEP_DAYS = 7
KEEP_AS_RE = re.compile(r"[A-Za-z0-9_-]+")          # ref 이름 안전 — 배분 id 모양만
KEEP_UNTIL_RE = re.compile(r"^keep_until: (\d+)$", re.M)


class IsolationError(Exception):
    pass


def _env():
    e = dict(os.environ)
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):   # hook env 누수 방지(타 repo git 이 엉뚱한 트리를 봄)
        e.pop(k, None)
    return e


def _git(repo, *args, env=None, check=True, inp=None):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, env=env or _env(), input=inp)
    if check and r.returncode != 0:
        raise IsolationError(f"git {' '.join(args[:3])} rc={r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r


def _out(repo, *args, env=None):
    return _git(repo, *args, env=env).stdout.decode("utf-8", "replace")


def worktree_name(disp_id: str) -> str:
    """배분 id → 격리 이름. 셸 안전 문자(영숫자·-)만 남긴다."""
    s = re.sub(r"[^A-Za-z0-9-]+", "", (disp_id or "").replace("_", "-"))
    if not s:
        raise IsolationError("배분 id 가 비어 격리 이름을 만들 수 없다")
    return NAME_PREFIX + s


def safe_name(name) -> bool:
    return isinstance(name, str) and NAME_RE.fullmatch(name) is not None


def find_worktree(repo: str, name: str) -> dict:
    """`git worktree list` 에서 이름에 맞는 격리 worktree 를 찾는다 — 경로 끝(`worktrees/<name>`)이나 브랜치(`*<name>`).

    메인 워킹트리는 어떤 이름으로도 고르지 않는다(정리 대상이 될 수 없다).
    """
    if not safe_name(name):
        raise IsolationError(f"격리 이름 형식 아님: {name!r} (iso-|agent-<영숫자·-> 만)")
    main = os.path.realpath(_out(repo, "rev-parse", "--show-toplevel").strip())
    cur = {}
    found = []
    for line in _out(repo, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line.strip():
            if cur.get("path"):
                found.append(cur)
            cur = {}
        elif line.startswith("worktree "):
            cur["path"] = line[9:]
        elif line.startswith("branch "):
            cur["branch"] = line[7:].replace("refs/heads/", "", 1)
        elif line.startswith("HEAD "):
            cur["head"] = line[5:]
    for w in found:
        if os.path.realpath(w["path"]) == main:
            continue
        base = os.path.basename(w["path"].rstrip("/"))
        br = w.get("branch") or ""
        if base == name or br == name or br == f"worktree-{name}":
            return {"path": w["path"], "branch": br or None, "head": w.get("head")}
    raise IsolationError(f"격리 worktree 없음: {name}")


def _tail(b: bytes) -> str:
    return b[-TAIL_BYTES:].decode("utf-8", "replace")


ROW_RESULTS = ("pass", "fail", "skip", "partial")


RED_STATES = ("observed", "green_first", "none")


def _read_rows(path: str) -> list:
    """러너 `--rows-out` TSV(`행 id <TAB> 결과 <TAB> 비고`, 계약 §3-7) → 행 목록. 파일이 없거나 비면 [].

    `FPM_ROWS_EXT=1` 로 돈 러너(prj1#Issue671)는 뒤에 `ms · red · log` 3열을 붙인다 — 4~6열이 모양에 맞을 때만
    `ms`(int)·`red`·`log` 키로 싣고, 3열 TSV·모양이 안 맞는 꼬리는 종전대로 비고에 둔다(관측 없이 확장 값을 만들지 않는다).
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    rows = []
    for ln in lines:
        c = ln.split("\t", 5)
        if len(c) < 2 or not c[0].strip():
            continue
        res = c[1].strip()
        ext = None
        if len(c) == 6 and c[3].strip().isdigit() and c[4].strip() in RED_STATES:
            ext = {"ms": int(c[3].strip()), "red": c[4].strip(), "log": c[5].strip()}
            note = c[2].strip()
        else:
            note = "\t".join(c[2:]).strip() if len(c) > 2 else ""
            note = note.replace("\t", " ")
        if res not in ROW_RESULTS:                    # 모르는 결과어는 통과로 두지 않는다
            note, res = f"결과어 {res!r} — {note}".strip(" —"), "fail"
        row = {"id": c[0].strip(), "result": res, "note": note}
        if ext:
            row.update(ext)
        rows.append(row)
    return rows


def run_tests(path: str, test_cmd=None) -> dict:
    """worktree 에서 테스트 명령을 돌린다. 명령은 env `FBOT_ROWS_OUT` 경로에 러너 행 TSV 를 쓸 수 있다(playlist-run.py --rows-out · env `FPM_ROWS_EXT=1` 로 ms·red·log 열 요청)."""
    if not test_cmd:
        return {"status": "not_run"}
    fd, rows_out = tempfile.mkstemp(prefix="fbot-iso-rows-")
    os.close(fd)
    base = {"command": test_cmd}
    try:
        try:
            r = subprocess.run(["bash", "-c", test_cmd], cwd=path, capture_output=True, timeout=TEST_TIMEOUT,
                               env={**_env(), "FBOT_ROWS_OUT": rows_out, "FPM_ROWS_EXT": "1"})
        except subprocess.TimeoutExpired:
            return {**base, "status": "fail", "rc": None, "reason": "timeout", "tail": "", "ran_at": int(time.time()),
                    "rows": _read_rows(rows_out)}
        return {**base, "status": "pass" if r.returncode == 0 else "fail", "rc": r.returncode,
                "tail": _tail(r.stdout + r.stderr), "ran_at": int(time.time()), "rows": _read_rows(rows_out)}
    finally:
        if os.path.exists(rows_out):
            os.remove(rows_out)


def _tree_diff(path: str, base: str):
    """worktree 의 «base 대비 전부»(커밋 + 미커밋 + 미추적) 를 patch·numstat·name-status 로. worktree 를 바꾸지 않는다.

    임시 인덱스에 `add -A` 한 뒤 `diff --cached base` — 실제 인덱스·작업 파일은 건드리지 않는다.
    """
    idx = _out(path, "rev-parse", "--git-path", "index").strip()
    idx = idx if os.path.isabs(idx) else os.path.join(path, idx)
    fd, tmp_idx = tempfile.mkstemp(prefix="fbot-iso-idx-")
    os.close(fd)
    try:
        if os.path.exists(idx):
            shutil.copy2(idx, tmp_idx)           # mtime 보존 — git 의 racy-clean 판정(같은 초·같은 크기 재작성)이 임시 인덱스에서도 유지된다
        env = {**_env(), "GIT_INDEX_FILE": tmp_idx}
        _git(path, "add", "-A", env=env)
        patch = _git(path, "-c", "core.quotepath=false", "diff", "--cached", "--binary", "--no-color", "--no-ext-diff",
                     "--no-renames", base, env=env).stdout
        ns = _out(path, "-c", "core.quotepath=false", "diff", "--cached", "--numstat", "--no-renames", base, env=env)
        st = _out(path, "-c", "core.quotepath=false", "diff", "--cached", "--name-status", "--no-renames", base, env=env)
        stat = _out(path, "-c", "core.quotepath=false", "diff", "--cached", "--stat", "--no-renames", base, env=env)
    finally:
        if os.path.exists(tmp_idx):
            os.remove(tmp_idx)
    status = {}
    for line in st.splitlines():
        s, _, p = line.partition("\t")
        status[p] = s[:1]
    files = []
    for line in ns.splitlines():
        a, d, p = line.split("\t", 2)
        files.append({"path": p, "status": status.get(p, "M"), "binary": a == "-",
                      "added": 0 if a == "-" else int(a), "deleted": 0 if d == "-" else int(d)})
    return patch, files, stat


def _branch_of(repo: str):
    r = _git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False)
    b = r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""
    return None if b in ("", "HEAD") else b


def _created_ts(path: str) -> int:
    st = os.stat(path)
    return int(getattr(st, "st_birthtime", st.st_ctime))


def collect(repo: str, name: str, test_cmd=None, base=None) -> dict:
    """격리 worktree 결과를 내부 형식으로 회수한다. 본 워킹트리·HEAD·worktree 인덱스는 바뀌지 않는다."""
    wt = find_worktree(repo, name)
    path = wt["path"]
    if base is None:
        head = _out(path, "rev-parse", "HEAD").strip()
        base = _out(repo, "merge-base", "HEAD", head).strip()
    patch, files, stat = _tree_diff(path, base)
    return {"schema": "fbot-isolation/internal-0", "name": name, "path": path, "branch": wt["branch"], "base": base,
            "base_branch": _branch_of(repo), "created_ts": _created_ts(path),
            "head": _out(path, "rev-parse", "HEAD").strip(), "files": files, "stat": stat,
            "patch": patch.decode("utf-8", "surrogateescape") if isinstance(patch, bytes) else patch,
            "tests": run_tests(path, test_cmd), "state": "collected"}


def cleanup(repo: str, name: str) -> bool:
    """worktree·브랜치 제거. 멱등 — 이미 없으면 False(예외 없음). 메인 워킹트리는 find_worktree 가 고르지 않는다."""
    try:
        wt = find_worktree(repo, name)
    except IsolationError:
        wt = None
    if wt:
        # 실측(Issue1191 ⓑ): 네이티브 `claude -w` 는 세션이 끝나도 worktree 를 잠가 둔다(`locked claude session <이름> …`).
        # 잠긴 채로는 remove --force 1회·prune·branch -D 가 모두 실패해 등록·브랜치가 남는다 — 찾은 격리 worktree 만 먼저 푼다
        _git(repo, "worktree", "unlock", wt["path"], check=False)
        _git(repo, "worktree", "remove", "--force", wt["path"], check=False)
        if os.path.exists(wt["path"]):                     # 잠금·미등록 잔재 — 격리 경로 안일 때만 강제 삭제
            shutil.rmtree(wt["path"], ignore_errors=True)
        _git(repo, "worktree", "prune", check=False)
        if wt.get("branch"):
            _git(repo, "branch", "-D", wt["branch"], check=False)
        return True
    _git(repo, "worktree", "prune", check=False)
    _git(repo, "branch", "-D", f"worktree-{name}", check=False)
    return False


def _head_sha(repo: str) -> str:
    return _out(repo, "rev-parse", "HEAD").strip()


def _commit_applied(repo: str, paths: list, msg: str) -> str:
    """반영된 경로만 커밋한다 — `commit --only` 라 다른 세션이 스테이징해 둔 파일은 쓸어담지 않는다(prj3#Issue754)."""
    _git(repo, "add", "-A", "--", *paths)
    _git(repo, "commit", "-q", "-m", msg, "--only", "--", *paths)
    return _head_sha(repo)


def approve(repo: str, record: dict, exclude=(), commit_msg=None) -> dict:
    """승인 — record.patch 를 본 워킹트리에 반영하고 격리를 정리한다. 기본은 커밋하지 않는다(종결 커밋은 이슈 흐름 몫).

    `exclude` 는 반영하지 않을 경로(장부 — D-R2: worktree 안 Issue.md 편집은 규칙10 충돌이라 반영하지 않고 승인 2단계가 issue-tx 로 옮긴다).
    본 워킹트리가 같은 자리를 이미 바꿔 patch 가 안 맞으면 `state=conflict` — 아무것도 바꾸지 않고 worktree 도 보존한다.
    `commit_msg`(prj3#Issue1221 ②) 를 주면 반영된 경로만 커밋하고 `merge_sha` 를 돌려준다. 커밋이 실패(훅 거부 등)하면 반영을 되돌리고
    `state=conflict` — 본 트리·HEAD 무변경, worktree 보존(반쯤 반영된 상태를 승인으로 보고하지 않는다). 커밋할 경로가 없으면 `merge_sha=None`.
    """
    name = record["name"]
    patch = record.get("patch") or ""
    skip = [p for p in dict.fromkeys(exclude or ()) if any(f.get("path") == p for f in record.get("files", []))]
    todo = [f["path"] for f in record.get("files", []) if f.get("path") not in skip]
    extra = {"ledger_skipped": skip} if skip else {}
    if not patch.strip() or (skip and not todo):
        cleanup(repo, name)
        return {"state": "approved", "applied": [], "merge_sha": None, "note": "반영할 diff 없음 — 정리만", **extra}
    data = patch.encode("utf-8", "surrogateescape")
    flags = [f"--exclude={p}" for p in skip]
    chk = _git(repo, "apply", "--check", "--whitespace=nowarn", *flags, check=False, inp=data)
    if chk.returncode != 0:
        return {"state": "conflict", "reason": chk.stderr.decode("utf-8", "replace").strip()[:400]}
    _git(repo, "apply", "--whitespace=nowarn", *flags, inp=data)
    merge_sha = None
    if commit_msg and todo:
        try:
            merge_sha = _commit_applied(repo, todo, commit_msg)
        except IsolationError as e:
            _git(repo, "reset", "-q", "--", *todo, check=False)          # 스테이징 되돌림 → 반영 되돌림
            rv = _git(repo, "apply", "-R", "--whitespace=nowarn", *flags, check=False, inp=data)
            undo = "" if rv.returncode == 0 else f" · 반영 되돌리기도 실패(본 트리 수동 확인 필요): {rv.stderr.decode('utf-8', 'replace').strip()[:200]}"
            return {"state": "conflict", "reason": f"commit 실패 — 반영을 되돌렸다: {e}{undo}"}
    cleanup(repo, name)
    return {"state": "approved", "applied": todo, "merge_sha": merge_sha, **extra}


def _keep_until_of(repo: str, ref: str):
    """보관 ref 커밋 메시지의 `keep_until: <epoch>` — ref 가 없거나 못 읽으면 None."""
    r = _git(repo, "log", "-1", "--format=%B", ref, check=False)
    if r.returncode != 0:
        return None
    m = KEEP_UNTIL_RE.search(r.stdout.decode("utf-8", "replace"))
    return int(m.group(1)) if m else None


def _snapshot_ref(repo: str, record: dict, ref: str, keep_until: int, label: str) -> None:
    """record.patch 를 base 위에 얹은 커밋을 `ref` 로 남긴다 — worktree·브랜치·본 트리·인덱스를 건드리지 않는다(임시 인덱스)."""
    base = record.get("base")
    if not base:
        raise IsolationError("record.base 없음 — 보관 커밋의 부모를 알 수 없다")
    fd, tmp_idx = tempfile.mkstemp(prefix="fbot-iso-keep-")
    os.close(fd)
    os.remove(tmp_idx)                           # 빈 파일이 아니라 «없음» 에서 시작 — read-tree 가 만든다
    try:
        env = {**_env(), "GIT_INDEX_FILE": tmp_idx}
        if not _git(repo, "config", "user.name", check=False).stdout.strip():     # 사용자 신원이 없는 환경(CI·격리 계정)에서도 보관은 되어야 한다
            env.update(GIT_AUTHOR_NAME="fbot-isolation", GIT_AUTHOR_EMAIL="fbot@localhost",
                       GIT_COMMITTER_NAME="fbot-isolation", GIT_COMMITTER_EMAIL="fbot@localhost")
        _git(repo, "read-tree", base, env=env)
        _git(repo, "apply", "--cached", "--whitespace=nowarn", env=env, inp=record["patch"].encode("utf-8", "surrogateescape"))
        tree = _out(repo, "write-tree", env=env).strip()
        msg = f"fbot rejected: {label}\n\nkeep_until: {keep_until}\nname: {record.get('name')}\n"
        commit = _git(repo, "commit-tree", tree, "-p", base, env=env, inp=msg.encode("utf-8")).stdout.decode().strip()
        _git(repo, "update-ref", ref, commit)
    finally:
        if os.path.exists(tmp_idx):
            os.remove(tmp_idx)


def reject(repo: str, record: dict, keep_as=None, now=None, keep_days=KEEP_DAYS) -> dict:
    """반려 — 반영 없이 정리. 멱등.

    `keep_as`(배분 id, prj3#Issue1221 ①) 를 주면 정리 전에 결과를 `refs/fbot/rejected/<keep_as>` 보관 ref 로 남기고
    `keep_ref`·`keep_until`(=now+keep_days 일, epoch) 을 돌려준다. 보관을 못 만들면 정리하지 않고 예외 — 지우고 보관했다고 말하지 않는다.
    보관할 diff 가 없으면 ref 없이 `keep_until=None`. 이미 보관 ref 가 있으면 최초 keep_until 을 유지한다(재반려로 연장하지 않는다).
    """
    out = {"state": "rejected"}
    if keep_as is not None:
        if not isinstance(keep_as, str) or not KEEP_AS_RE.fullmatch(keep_as):
            raise IsolationError(f"보관 ref 이름 형식 아님: {keep_as!r} (영숫자·_·- 만)")
        ref = KEEP_REF_PREFIX + keep_as
        until = _keep_until_of(repo, ref)
        if until is not None:
            out.update(keep_ref=ref, keep_until=until)
        elif (record.get("patch") or "").strip():
            until = int(now if now is not None else time.time()) + int(keep_days) * 86400
            _snapshot_ref(repo, record, ref, until, keep_as)
            out.update(keep_ref=ref, keep_until=until)
        else:
            out.update(keep_ref=None, keep_until=None)
    cleanup(repo, record["name"])
    return out


def purge_expired(repo: str, now=None) -> list:
    """만료(keep_until ≤ now)된 보관 ref 를 지우고 지운 ref 목록을 돌려준다. 멱등. keep_until 을 못 읽는 ref 는 건드리지 않는다."""
    now = int(now if now is not None else time.time())
    refs = _out(repo, "for-each-ref", "--format=%(refname)", KEEP_REF_PREFIX).split()
    purged = []
    for ref in refs:
        until = _keep_until_of(repo, ref)
        if until is not None and until <= now:
            _git(repo, "update-ref", "-d", ref)
            purged.append(ref)
    return purged
