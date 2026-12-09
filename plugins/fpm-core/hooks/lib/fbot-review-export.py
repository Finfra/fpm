#!/usr/bin/env python3
# fbot-review-export.py — 격리 회수 record 를 diff 리뷰 payload `fbot-review/1` 로 직렬화 (prj3#Issue1191 ②)
#
# ⚠️ 글로벌 SCAR — 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후).
# 🔒 집행: passive — fbot-lead.py `isolation` 서브커맨드가 부르는 라이브러리
# 📚 분류: 예방적 — 계약 밖 필드를 추측해 직렬화하면 prj1 hub 화면이 침묵 실패한다
#
# 계약 정본: ~/_git/___pm/_doc_work/design/diff-review/data-contract.md (§3 필드 · §5-1 manifest · §5-2 테스트 기록 · §9 구현 메모).
#   · 필드명·타입·닫힌 집합은 계약 그대로다 — 이 모듈은 필드를 더하지 않는다
#   · 판정(actions·verdict·tests.verdict)은 prj1 `fbot_review.finalize` 한 곳이 한다 — **복제하지 않고 import** 한다(R1).
#     위치(후보 탐색 순서, Issue1220): ① $FBOT_REVIEW_CONTRACT ② <이 lib>/../../services/hub/fbot_review.py(번들 배치) ③ ~/_git/___pm/plugins/fpm-core/services/hub/fbot_review.py.
#     후보 전부 없으면 fail-loud(ReviewExportError — 탐색한 후보를 오류에 담는다)
#   · 직렬화 결과는 같은 모듈의 `validate_review`·`validate_diff` 를 통과해야 쓴다 — 어긋나면 쓰지 않고 사유를 던진다
#   · 파일 분류 값은 data/aoa/diff-review-classify.yml (R5: 분류는 한 곳). 승인 권한 값은 diff-review-authority.yml — 섞지 않는다
#   · 알 수 없음은 통과가 아니다(R3): 테스트 원천 없음 → tests=null, Issue 블록 못 찾음 → degraded=[issue]
"""fbot-review/1 직렬화."""
import fnmatch
import importlib.util
import json
import os
import re
import subprocess
import tempfile
import time

import yaml

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA = os.path.join(os.path.dirname(os.path.dirname(_HERE)), "data")
CLASSIFY_PATH = os.environ.get("FBOT_DIFF_CLASSIFY_POLICY") or os.path.join(_DATA, "aoa", "diff-review-classify.yml")
DEV_CONTRACT = "~/_git/___pm/plugins/fpm-core/services/hub/fbot_review.py"   # ③ 개발 머신 홈 절대 경로
KIND_ORDER = {"code": 0, "test": 1, "doc": 2, "config": 2, "ledger": 3, "generated": 4}
STATE_OF_JOB = {"open": "running", "blocked": "running", "deferred": "ready", "done": "ready", "logged": "ready",
                "cancelled": "expired", "reaped": "expired"}
ISSUE_BLOCK_RE = re.compile(r"^## Issue(\d+(?:_\d+)*)\s*[:：]\s*(.*)$")
ISSUE_REF_RE = re.compile(r"(?:prj(\w+)#)?Issue(\d+(?:_\d+)*)")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")
SYMBOL_RE = re.compile(r"(?:^|\s)(?:def|class|function|func|fn|struct|enum|interface)\s+([A-Za-z_][A-Za-z0-9_]*)")
SHELL_FN_RE = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{?")
SPEC_TOKEN_RE = re.compile(r"`([^`\n]+)`")
SPEC_PATH_RE = re.compile(r"^[\w@.+\-/]+$")
SPEC_EXT_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,5}$")
NOT_OPEN_SECTIONS = ("✅", "🚫")
TITLE_TAIL_RE = re.compile(r"\s*\((?:등록|해결)[^)]*\).*$")


class ReviewExportError(Exception):
    pass


# ── 계약 모듈 (prj1 소유 — 읽기만) ───────────────────────────────────────────

_CONTRACT = None


def contract_candidates():
    """계약 모듈 후보 경로(우선순위 순) — ① env ② 번들 상대(lib = plugins/fpm-core/hooks/lib) ③ 홈 개발 경로. 호출 시점에 평가한다."""
    out = []
    env = os.environ.get("FBOT_REVIEW_CONTRACT")
    if env:
        out.append(env)
    out.append(os.path.normpath(os.path.join(_HERE, "..", "..", "services", "hub", "fbot_review.py")))
    out.append(os.path.expanduser(DEV_CONTRACT))
    return out


def contract():
    """prj1 `fbot_review` 모듈 — 판정·검증은 이 모듈 한 곳이 한다. 후보 전부 없으면 fail-loud."""
    global _CONTRACT
    if _CONTRACT is None:
        cands = contract_candidates()
        cpath = next((c for c in cands if os.path.isfile(c)), None)
        if cpath is None:
            raise ReviewExportError("fbot-review/1 계약 모듈 없음 — 탐색한 후보: " + " · ".join(cands)
                                    + " — 판정·검증을 복제하지 않는다(prj1 소유, 읽기만)")
        try:
            sp = importlib.util.spec_from_file_location("fbot_review", cpath)
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
        except Exception as e:                  # noqa: BLE001 — 적재 실패 사유를 그대로 올린다
            raise ReviewExportError(f"fbot-review/1 계약 모듈 적재 실패: {cpath}: {e}")
        for fn in ("finalize", "validate_review", "validate_diff", "fit_diff"):
            if not hasattr(m, fn):
                raise ReviewExportError(f"계약 모듈에 {fn} 없음 — 계약 버전 불일치: {cpath}")
        _CONTRACT = m
    return _CONTRACT


# ── 분류 (값 파일 한 곳) ─────────────────────────────────────────────────────

_POLICY = {}


def policy(path=None):
    path = path or CLASSIFY_PATH
    if path not in _POLICY:
        try:
            with open(path, encoding="utf-8") as f:
                p = yaml.safe_load(f)
        except (OSError, yaml.YAMLError) as e:
            raise ReviewExportError(f"분류 정책 로드 실패: {path}: {e}")
        for k in ("ledger", "generated", "test", "doc_ext", "config_ext", "convention", "symbol_ext"):
            if not isinstance(p, dict) or not isinstance(p.get(k), list):
                raise ReviewExportError(f"분류 정책 키 부재·형식 불량: {k} ({path})")
        _POLICY[path] = p
    return _POLICY[path]


def _match(path, patterns):
    base = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, g) or fnmatch.fnmatchcase(base, g) for g in patterns)


def classify(path):
    """경로 → {kind, apply, collapsed, generated}. 우선순위 ledger > generated > test > doc > config > code (R5)."""
    pol = policy()
    base = path.rsplit("/", 1)[-1]
    ext = os.path.splitext(base)[1].lower()
    if base in pol["ledger"]:
        kind = "ledger"
    elif _match(path, pol["generated"]):
        kind = "generated"
    elif _match(path, pol["test"]):
        kind = "test"
    elif ext in pol["doc_ext"]:
        kind = "doc"
    elif ext in pol["config_ext"]:
        kind = "config"
    else:
        kind = "code"
    return {"kind": kind, "apply": "issue-tx" if kind == "ledger" else "git",
            "collapsed": kind in ("ledger", "generated"), "generated": kind == "generated"}


def ledger_paths(files):
    """승인이 diff 로 반영하지 않는 장부 경로(D-R2) — `files` 는 {path} 목록."""
    return [f["path"] for f in files if classify(f["path"])["kind"] == "ledger"]


# ── git 보조 (읽기 전용 — 본 워킹트리·인덱스·HEAD 무변경) ────────────────────

def _env():
    e = dict(os.environ)
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        e.pop(k, None)
    return e


def _git(repo, *args, env=None, inp=None):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, env=env or _env(), input=inp)


def _gout(repo, *args):
    r = _git(repo, *args)
    if r.returncode != 0:
        raise ReviewExportError(f"git {' '.join(args[:3])} rc={r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout.decode("utf-8", "replace").strip()


def _cut(s, n):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


# ── patch 파싱 (unified diff → 계약 §4-1 hunks) ──────────────────────────────

def _clean(s):
    return s.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def parse_patch(patch):
    """`git diff --binary --no-renames` → {path: {binary, hunks:[{old_start,old_lines,new_start,new_lines,header,lines:[{t,o,n,s}]}]}}."""
    out, cur, hunk, o, n = {}, None, None, 0, 0
    for raw in (patch or "").split("\n"):
        if raw.startswith("diff --git a/"):
            rest = raw[len("diff --git a/"):]            # `P b/P` — 이름 변경 없음(--no-renames) 이라 양쪽이 같다
            path = rest[:(len(rest) - 3) // 2]
            cur, hunk = out.setdefault(path, {"binary": False, "hunks": []}), None
            continue
        if cur is None:
            continue
        if raw.startswith("GIT binary patch") or raw.startswith("Binary files "):
            cur["binary"] = True
            continue
        m = HUNK_RE.match(raw)
        if m:
            o, n = int(m.group(1)), int(m.group(3))
            hunk = {"old_start": o, "old_lines": int(m.group(2) or 1), "new_start": n, "new_lines": int(m.group(4) or 1),
                    "header": _cut(_clean(m.group(5).strip()), 80), "lines": []}
            cur["hunks"].append(hunk)
            continue
        if hunk is None or raw.startswith("\\") or raw == "":
            continue
        t, body = raw[0], _clean(raw[1:])
        if t not in (" ", "+", "-"):
            continue
        s = body if len(body) <= 400 else body[:399] + "…"
        if t == " ":
            hunk["lines"].append({"t": " ", "o": o, "n": n, "s": s}); o += 1; n += 1
        elif t == "-":
            hunk["lines"].append({"t": "-", "o": o, "n": None, "s": s}); o += 1
        else:
            hunk["lines"].append({"t": "+", "o": None, "n": n, "s": s}); n += 1
    return out


def _symbols(path, parsed):
    """바뀐 정의 이름 — hunk 머리글의 함수·클래스 + 추가된 정의 줄. 코드 확장자만, 최대 5개(기계적 사실)."""
    if os.path.splitext(path)[1].lower() not in policy()["symbol_ext"] or not parsed:
        return []
    names = []

    def add(x):
        if x and x not in names:
            names.append(x)
    for h in parsed["hunks"]:
        m = SYMBOL_RE.search(h["header"]) or SHELL_FN_RE.match(h["header"])
        if m:
            add(m.group(1))
    for h in parsed["hunks"]:
        for ln in h["lines"]:
            if ln["t"] == "+":
                m = SYMBOL_RE.search(ln["s"]) or SHELL_FN_RE.match(ln["s"])
                if m:
                    add(m.group(1))
    return names[:5]


# ── Issue.md 블록 (읽기 전용) ────────────────────────────────────────────────

def _issue_blocks(repo):
    p = os.path.join(repo, "Issue.md")
    try:
        with open(p, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return {}, []
    blocks, sec = {}, None
    for i, ln in enumerate(lines):
        if ln.startswith("# "):
            sec = ln[2:].strip()
            continue
        m = ISSUE_BLOCK_RE.match(ln)
        if m:
            blocks[m.group(1)] = {"section": sec or "", "start": i, "title": _cut(TITLE_TAIL_RE.sub("", m.group(2)).replace("✅", "").strip(), 120)}
    return blocks, lines


def _spec_files(lines, start):
    """블록의 `* 구현 명세` 필드 안 백틱 경로(최대 20). 필드가 없으면 []."""
    body, on = [], False
    for ln in lines[start + 1:]:
        if ln.startswith("## ") or ln.startswith("# "):
            break
        if re.match(r"^\* \S", ln):
            on = ln.startswith("* 구현 명세")
            if not on and body:
                break
        if on:
            body.append(ln)
    out = []
    for tok in SPEC_TOKEN_RE.findall("\n".join(body)):
        tok = tok.strip()
        if SPEC_PATH_RE.match(tok) and not tok.startswith(("-", "/")) and ("/" in tok or SPEC_EXT_RE.search(tok)) and tok not in out:
            out.append(tok)
    return out[:20]


def _in_spec(path, specs):
    return any(path == s or path.endswith("/" + s) or s.endswith("/" + path) or (s.endswith("/") and path.startswith(s)) for s in specs)


def _natural(s):
    return [int(x) for x in s.split("_")]


# ── 병합 점검 (대상 작업트리를 바꾸지 않는다) ────────────────────────────────

_FAIL_RES = (re.compile(r"^error: patch failed: (.+?):\d+$"), re.compile(r"^error: (.+?): patch does not apply$"),
             re.compile(r"^error: (.+?): already exists in (?:index|working directory)$"),
             re.compile(r"^error: (.+?): does not exist in index$"))


def _status_paths(repo):
    r = _git(repo, "status", "--porcelain", "-z")
    if r.returncode != 0:
        raise ReviewExportError(f"git status rc={r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    ents = r.stdout.decode("utf-8", "replace").split("\0")
    out, i = [], 0
    while i < len(ents):
        e = ents[i]
        i += 1
        if len(e) < 4:
            continue
        out.append(e[3:])
        if e[0] in "RC":                              # 이름 변경·복사는 원래 경로 항목이 뒤따른다
            i += 1
    return out


def _merge_check(repo, record, files, now):
    """충돌(= 대상 HEAD 트리에 patch 가 안 맞는 파일) · 대상이 앞선 정도 · 공유 작업트리 미커밋 겹침. 읽기 전용.

    인덱스는 임시 파일 — 실제 인덱스·작업 파일은 건드리지 않는다. 장부는 승인이 diff 로 반영하지 않으므로 점검에서도 뺀다.
    """
    target_head = _gout(repo, "rev-parse", "HEAD")
    base = record["base"]
    behind = int(_gout(repo, "rev-list", "--count", f"{base}..{target_head}"))
    ledger = set(ledger_paths(files))
    gen = {f["path"] for f in files if classify(f["path"])["generated"]}
    patch = (record.get("patch") or "").encode("utf-8", "surrogateescape")
    conflicts = []
    todo = [f["path"] for f in files if f["path"] not in ledger]
    if patch.strip() and todo:
        fd, tmp = tempfile.mkstemp(prefix="fbot-review-idx-")
        os.close(fd)
        try:
            env = {**_env(), "GIT_INDEX_FILE": tmp}
            rt = _git(repo, "read-tree", "HEAD", env=env)
            if rt.returncode != 0:
                raise ReviewExportError(f"git read-tree rc={rt.returncode}: {rt.stderr.decode('utf-8', 'replace').strip()[:200]}")
            chk = _git(repo, "apply", "--cached", "--check", "--whitespace=nowarn", *[f"--exclude={p}" for p in ledger], env=env, inp=patch)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        if chk.returncode != 0:
            bad = []
            for ln in chk.stderr.decode("utf-8", "replace").splitlines():
                for rx in _FAIL_RES:
                    mm = rx.match(ln.strip())
                    if mm and mm.group(1) not in bad:
                        bad.append(mm.group(1))
            conflicts = [p for p in (bad or todo) if p not in ledger and p not in gen]     # 파싱 불가면 보수적으로 전부(장부·생성 제외)
    dirty = set(_status_paths(repo))
    overlap = sorted(p for p in todo if p in dirty or any(d.endswith("/") and p.startswith(d) for d in dirty))
    verdict = "conflict" if conflicts else "overlap" if overlap else "behind" if behind > 0 else "clean"
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.decode("utf-8", "replace").strip()
    return {"target": record.get("base_branch") or (branch if branch != "HEAD" else "(detached)"), "method": "squash",
            "target_head_sha": target_head[:8], "behind": behind, "verdict": verdict, "conflicts": sorted(conflicts),
            "worktree_overlap": overlap, "regen": [f["path"] for f in files if classify(f["path"])["generated"]],
            "ledger_apply": sorted(ledger), "checked_at": now}


# ── 테스트 (러너 TSV → rows) ─────────────────────────────────────────────────

_PL_ROW_RE = re.compile(r"^\|\s*(\d+)\s*\|\s*`?([^`|]+?)`?\s*\|")
_PL_ADDED_RE = re.compile(r"^\+\|\s*(\d+)\s*\|")


def _playlist_names(wt_path):
    names = {}
    try:
        with open(os.path.join(wt_path, "tdd", "playlist.md"), encoding="utf-8") as f:
            for ln in f:
                m = _PL_ROW_RE.match(ln)
                if m:
                    names[m.group(1)] = m.group(2).strip()
    except OSError:
        pass
    return names


def _red_ledger(wt_path):
    """워커 worktree 의 red 장부(`tdd/results/red-first.tsv` — `행id · epoch · rc · 결과 · 발췌`, prj1#Issue671) → {행 id: 발췌}.

    장부가 없거나 못 읽으면 {} — 관측 기록 없음이다(observed 를 만들지 않는다).
    """
    out = {}
    try:
        with open(os.path.join(wt_path, "tdd", "results", "red-first.tsv"), encoding="utf-8", errors="replace") as f:
            for ln in f:
                if ln.startswith("#"):
                    continue
                c = ln.rstrip("\n").split("\t", 4)
                if len(c) >= 4 and c[0].strip() and c[0].strip() not in out:      # 행당 «첫 실행» 1줄 — 앞선 줄이 이긴다
                    out[c[0].strip()] = (c[4] if len(c) > 4 else "").strip() or f"첫 실행 rc {c[2].strip()}"
    except OSError:
        pass
    return out


def _evidence(wt_path, rows_in, ledger):
    """observed 행이 있을 때만 증적 경로(장부 + 행 로그, 최대 3줄 × 90자, 절대경로 금지). 없으면 []."""
    obs = [r for r in rows_in if r.get("red") == "observed"]
    if not obs:
        return []
    ev = []
    if ledger:
        ev.append(_cut("red 장부 tdd/results/red-first.tsv", 90))
    for r in obs:
        lg = (r.get("log") or "").strip()
        if not lg or len(ev) >= 3:
            continue
        rel = os.path.relpath(lg, wt_path) if os.path.isabs(lg) and wt_path else lg
        if rel.startswith(".."):
            rel = "…/" + "/".join(lg.rstrip("/").split("/")[-3:])
        ev.append(_cut(f"로그 {rel}", 90))
    return ev


def _tests_block(record, parsed, head8):
    t = record.get("tests") or {}
    if t.get("status", "not_run") == "not_run":
        return None                                       # 원천 없음은 null — 통과가 아니다(R3)
    rows_in = list(t.get("rows") or [])
    rc = t.get("rc")
    if (not rows_in) or ((rc not in (0, None)) and not any(r["result"] == "fail" for r in rows_in)):
        # 러너 행이 없거나(rc 만 있는 명령), rc≠0 인데 실패 행이 없다 — 숨기지 않고 명령 한 행으로 표현한다
        rows_in.append({"id": "cmd", "result": "pass" if rc == 0 else "fail",
                        "note": f"rc {rc}" + (f" — {t.get('reason')}" if t.get("reason") else "") + (f" · {(t.get('tail') or '').strip()[-100:]}" if rc != 0 else "")})
    added = set()
    for h in (parsed.get("tdd/playlist.md") or {}).get("hunks", []):
        for ln in h["lines"]:
            m = _PL_ADDED_RE.match("+" + ln["s"]) if ln["t"] == "+" else None
            if m:
                added.add(m.group(1))
    wt = record.get("path") or ""
    names = _playlist_names(wt)
    ledger = _red_ledger(wt)
    order = {"fail": 0, "partial": 1, "skip": 2, "pass": 3}
    rows = []
    for r in rows_in:
        new = r["id"] in added
        observed = r.get("red") == "observed"         # 러너가 «이 checkout 첫 실행 rc≠0» 으로 관측한 행만(R3 — 관측 없이 observed 금지)
        rows.append({"id": r["id"], "name": _cut(names.get(r["id"]) or (f"명령 {t.get('command', '')}" if r["id"] == "cmd" else f"행 {r['id']}"), 60),
                     "kind": "new" if new else "regression", "result": r["result"], "ms": int(r.get("ms") or 0), "note": _cut(r.get("note", ""), 120),
                     "red_first": "observed" if observed else ("none" if new else "n_a"),
                     "red_note": _cut(ledger.get(r["id"]) or "", 80) or None if observed else None,
                     "fail_excerpt": _cut(r.get("note", ""), 240) if r["result"] == "fail" else None})
    rows.sort(key=lambda x: (order[x["result"]], 0 if x["kind"] == "new" else 1))
    cnt = {k: sum(1 for r in rows if r["result"] == k) for k in order}
    return {"command": _cut(t.get("command", ""), 120), "ran_at": int(t.get("ran_at") or 0), "tested_sha": head8, "head_sha": head8,
            "verdict": "none", "total": len(rows), **cnt, "new": sum(1 for r in rows if r["kind"] == "new"),
            "regression": sum(1 for r in rows if r["kind"] == "regression"), "evidence": _evidence(wt, rows_in, ledger), "rows": rows}


# ── 직렬화 ───────────────────────────────────────────────────────────────────

def _hint(repo, path):
    rel = os.path.relpath(path, repo)
    return "…/" + (rel if not rel.startswith("..") else "/".join(path.rstrip("/").split("/")[-2:]))


ENGINES = frozenset({"claude-w", "agent"})   # prj1 fbot-review/1 계약의 isolation.engine 닫힌 집합


def build_review(repo, record, job, now=None):
    """회수 record + 배분 정보 → `fbot-review/1` 요약 문서. 검증기를 통과하지 못하면 ReviewExportError.

    job: {job_id, ident, prj, status, src, src_title, dst, dst_title, dst_role, dispatched_ts, report:{text,ts}|None, engine(필수 — claude-w|agent)}
    """
    C = contract()
    now = int(now or time.time())
    m = ISSUE_REF_RE.search(job.get("ident") or "")
    if not m:
        raise ReviewExportError(f"배분 식별자에서 이슈 번호를 못 뽑음: {_cut(job.get('ident') or '', 60)!r} — 요약은 이슈 종결 연결(§3-10)이 필수")
    iid = m.group(2)
    prj = m.group(1) or (str(job["prj"]) if job.get("prj") not in (None, "") else "")
    ref = (f"prj{prj}#" if prj else "") + f"Issue{iid}"

    files_in = record.get("files") or []
    parsed = parse_patch(record.get("patch") or "")
    head8, base8 = (record.get("head") or "")[:8], (record.get("base") or "")[:8]

    # issue · scope 원천
    blocks, lines = _issue_blocks(repo)
    blk = blocks.get(iid)
    degraded = []
    if blk:
        specs = _spec_files(lines, blk["start"])
        par_id = iid.rsplit("_", 1)[0] if "_" in iid else None
        parent = None
        if par_id:
            kids = sorted((b for b, v in blocks.items() if b.startswith(par_id + "_") and b.count("_") == par_id.count("_") + 1
                           and b != iid and not v["section"].startswith(NOT_OPEN_SECTIONS)), key=_natural)
            parent = {"ref": (f"prj{prj}#" if prj else "") + f"Issue{par_id}", "open_children": kids}
        issue = {"ref": ref, "prj": prj, "id": iid, "title": blk["title"], "section": blk["section"], "parent": parent,
                 "close_plan": {"move_to": "✅ 완료", "record_hash": True, "tool": "issue-tx.py move",
                                "closes_parent": bool(parent) and not parent["open_children"]},
                 "spec_files": specs}
    else:
        degraded.append("issue")                         # 못 찾으면 «진행중이 아님» 으로 닫는다 — 승인 불가
        specs = []
        issue = {"ref": ref, "prj": prj, "id": iid, "title": _cut(job.get("ident") or ref, 120), "section": "(Issue.md 에서 못 찾음)",
                 "parent": None, "close_plan": {"move_to": "✅ 완료", "record_hash": True, "tool": "issue-tx.py move", "closes_parent": False},
                 "spec_files": []}

    # files
    conv = policy()["convention"]
    files, exempt = [], {"ledger": 0, "generated": 0, "convention": 0}
    merge = _merge_check(repo, record, files_in, now)
    for f in files_in:
        p, c = f["path"], classify(f["path"])
        if c["kind"] == "ledger":
            in_scope, why = True, "장부 — 승인이 반영"; exempt["ledger"] += 1
        elif c["generated"]:
            in_scope, why = True, "자동 생성 — 병합 뒤 재생성"; exempt["generated"] += 1
        elif _match(p, conv):
            in_scope, why = True, "TDD 등록부 관례"; exempt["convention"] += 1
        elif not specs:
            in_scope, why = None, "명세에 경로 없음"
        elif _in_spec(p, specs):
            in_scope, why = True, "구현 명세 명시"
        else:
            in_scope, why = False, "구현 명세에 없는 파일"
        files.append({"path": p, "status": f["status"], "old_path": None, "add": f["added"], "del": f["deleted"],
                      "binary": bool(f.get("binary")), "kind": c["kind"], "collapsed": c["collapsed"], "generated": c["generated"],
                      "apply": c["apply"], "in_scope": in_scope, "scope_reason": why, "symbols": _symbols(p, parsed.get(p)),
                      "conflict": p in merge["conflicts"]})
    files.sort(key=lambda f: (0 if f["in_scope"] is False else 1, 0 if f["conflict"] else 1, KIND_ORDER.get(f["kind"], 9), -(f["add"] + f["del"]), f["path"]))
    by_kind = {}
    for f in files:
        b = by_kind.setdefault(f["kind"], {"files": 0, "add": 0, "del": 0})
        b["files"] += 1; b["add"] += f["add"]; b["del"] += f["del"]
    out_n = sum(1 for f in files if f["in_scope"] is False)
    scope = {"verdict": "unknown" if not specs else ("warn" if out_n else "ok"), "basis": "issue_spec" if specs else "none",
             "out_of_scope": out_n, "exempt": exempt}

    # job · isolation · review
    engine = job.get("engine")                    # ⓑ — 배분이 payload 에 남긴 값만 쓴다. 없다고 claude-w 로 추정하지 않는다(실측: agent 엔진은 모양이 다르다)
    if engine not in ENGINES:
        raise ReviewExportError(f"격리 engine 값 없음·불명: {engine!r} (허용 {sorted(ENGINES)}) — 배분 payload.isolate_engine 을 확인")
    rep = job.get("report") or {}
    job_ts = int(rep.get("ts") or job.get("dispatched_ts") or now)
    path = record.get("path") or ""
    commits = int(_gout(repo, "rev-list", "--count", f"{record['base']}..{record['head']}"))
    state = STATE_OF_JOB.get(job.get("status"), "running")
    doc = {
        "schema": C.SCHEMA, "generated": now, "seq": now, "stale": False, "degraded": degraded, "error": None,
        "job": {"job_id": job["job_id"], "issue_ref": ref, "title": issue["title"], "src": job.get("src") or "", "src_title": job.get("src_title") or "",
                "dst": job.get("dst") or "", "dst_title": job.get("dst_title") or "", "dst_role": job.get("dst_role") or "",
                "prj": prj or None, "dispatched_ts": int(job.get("dispatched_ts") or now), "done_ts": int(rep["ts"]) if rep.get("ts") else None,
                "status": job.get("status") or "open",
                "report": {"text": _cut(rep.get("text") or "(워커 보고 없음)", 600), "source": "defer", "ts": job_ts}},
        "isolation": {"kind": "worktree", "engine": engine, "path_hint": _hint(repo, path),
                      "branch": record.get("branch") or "", "base_branch": record.get("base_branch") or "(detached)",
                      "base_sha": base8, "head_sha": head8, "commits": commits, "created_ts": int(record.get("created_ts") or now),
                      "exists": os.path.isdir(path)},
        "review": {"state": state, "authority": record.get("authority") or "human",
                   "authority_reason": record.get("authority_reason") or "권한 판정 기록 없음 → 안전 쪽 사람 승인",
                   "h_class": record.get("h_class"), "decided": None},
        "stats": {"files": len(files), "add": sum(f["add"] for f in files), "del": sum(f["del"] for f in files), "by_kind": by_kind},
        "scope": scope, "files": files, "tests": _tests_block(record, parsed, head8), "merge": merge, "issue": issue,
    }
    doc = C.finalize(doc, "human")                        # actions·verdict·tests.verdict — 판정은 prj1 한 곳(R1)
    errs = C.validate_review(doc)
    if errs:
        raise ReviewExportError("fbot-review/1 검증 실패: " + " | ".join(errs[:5]))
    return doc


def build_diffs(record, doc):
    """경로 → diff 본문(계약 §4-1). 80KB 예산은 prj1 `fit_diff` 가 구간 단위로 자른다."""
    C = contract()
    parsed = parse_patch(record.get("patch") or "")
    head8 = doc["isolation"]["head_sha"]
    out = {}
    for f in doc["files"]:
        p = parsed.get(f["path"]) or {"binary": bool(f["binary"]), "hunks": []}
        body = {"path": f["path"], "head_sha": head8, "hunks": p["hunks"], "hunks_total": len(p["hunks"]),
                "total_lines": sum(len(h["lines"]) for h in p["hunks"]), "truncated": False}
        if p["binary"] or f["binary"]:
            body.update(hunks=[], hunks_total=0, total_lines=0, binary=True)
        body = C.fit_diff(body)
        errs = C.validate_diff(body, doc)
        if errs:
            raise ReviewExportError(f"diff 검증 실패 {f['path']}: " + " | ".join(errs[:3]))
        out[f["path"]] = body
    return out


def update_state(doc, state, decided, now=None, exists=False):
    """결정(승인·반려) 뒤 요약 문서의 상태만 바꾼다 — 판정 필드는 다시 서버 규칙으로 계산한다. 입력 불변."""
    C = contract()
    now = int(now or time.time())
    out = json.loads(json.dumps(doc))
    out["review"]["state"], out["review"]["decided"] = state, decided
    out["isolation"]["exists"] = bool(exists)
    out["generated"] = out["seq"] = now
    out = C.finalize(out, "human")
    errs = C.validate_review(out)
    if errs:
        raise ReviewExportError("fbot-review/1 상태 갱신 검증 실패: " + " | ".join(errs[:5]))
    return out


# ── 쓰기 (원자적) ────────────────────────────────────────────────────────────

def review_dir():
    return os.environ.get("FBOT_REVIEW_DIR") or os.path.join(
        os.environ.get("AOA_MEMORY_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "aoa-memory"), "fbot-review")


def _atomic(path, obj):
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def write_review(doc, diffs=None, directory=None):
    """`{job}.json`(요약) · `{job}.diff.json`(경로→diff) — prj1 ReviewStore 가 읽는 자리. 쓴 경로를 돌려준다."""
    d = directory or review_dir()
    os.makedirs(d, exist_ok=True)
    jid = doc["job"]["job_id"]
    out = {"file": os.path.join(d, f"{jid}.json")}
    _atomic(out["file"], doc)
    if diffs is not None:
        out["diff_file"] = os.path.join(d, f"{jid}.diff.json")
        _atomic(out["diff_file"], diffs)
    return out


def read_review(job_id, directory=None):
    try:
        with open(os.path.join(directory or review_dir(), f"{job_id}.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None
