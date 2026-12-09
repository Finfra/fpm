"""fbot_review_exec — diff 리뷰 결정(승인·반려·재배분) 쓰기 실행기와 쓰기 인증 (prj1#Issue663_11_3 ⓒ).

정본 계약: _doc_work/design/diff-review/data-contract.md §6 · 결정: information-design.md §8-1 (D-R1·D-R2·D-R3·D-R6·D-R7).
  · **판정·병합을 복제하지 않는다** — 병합·반려·정리는 prj3 CLI(`fbot-lead.py isolation approve|reject`), 재배분은 `fbot-lead.py dispatch`
    를 호출만 한다. git 은 승인 **뒤** main 승격(`promote_branch`)·원장 종결 확인에만 쓴다(Issue697)
  · 호출자 권한(D-R6)은 prj3 정책 한 곳 — `fbot-diff-authority.py` 의 `load_policy`·`actor_rank`. 접두어·위험 대상 목록을 여기 두지 않는다.
    정책을 못 읽으면 기본값 폴백이 아니라 `ExecError`(서버는 «사람만» 으로 닫는다)
  · 쓰기 인증(D-R1) — 루프백 접속 + 같은 origin + 프로세스별 CSRF 토큰. 외부(tailscale) 접속은 읽기만
  · 먼저 온 쪽만(D-R7) — 직렬화 잠금 + 파일 잠금. 같은 `idempotency_key` 재요청은 같은 응답(R6)
  · D-R2 — 승인 뒤 장부(Issue.md)는 이 모듈이 `issue-tx.py` 로만 닫는다(prj1#Issue697, plan S1-a): prj3 `isolation approve --commit` 이 작업 브랜치에
    커밋(`merge_sha`) → **main 승격**(ff-only·로컬 ref 만 — push·태그 없음) → **원장 종결**(issue-tx move + 헤더 `(해결: 날짜, commit: hash) ✅` + 이슈 블록만
    커밋) → 원장 커밋도 main 으로. 승인 판정은 `fbot_review.finalize`·`check_decision_request` 단일 지점 그대로 — 여기는 판정이 아니라 실행이다.
    프로젝트 경로(prj_dir)를 못 풀면 종전처럼 커밋·승격·종결 없이 `ledger_skipped` 로만 알린다(추측 금지)
"""
import hashlib
import hmac
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

import fbot_review as R

HERE = os.path.dirname(os.path.abspath(__file__))
CSRF_HEADER = "X-FBot-CSRF"
LOOPBACK_NAMES = ("localhost", "127.0.0.1", "::1")
KEEP_DAYS = 7
IDENTITY_ENV = ("FBOT_ID", "CLAUDE_CODE_SESSION_ID")
LOCK_STALE_S = 900
CLI_TIMEOUT_S = 120
_ISSUE_RE = re.compile(r"Issue\d+(?:_\d+)*")
GIT_TIMEOUT_S = 60
PROMOTE_ENV = "FPM_REVIEW_PROMOTE_TO"
PROMOTE_DEFAULT = "main"
PROMOTE_OFF = ("off", "none", "no", "false", "0")


class ExecError(Exception):
    pass


# ── 정책 (prj3 소유 — 읽기만) ────────────────────────────────────────────────

def _bundle_root():
    return os.path.normpath(os.path.join(HERE, "..", ".."))


def authority_lib_path():
    for p in (os.environ.get("FBOT_DIFF_AUTHORITY_LIB"),
              os.path.join(os.environ.get("FBOT_ROOT") or os.path.expanduser("~/.claude"), "hooks", "lib", "fbot-diff-authority.py"),
              os.path.join(_bundle_root(), "hooks", "lib", "fbot-diff-authority.py")):
        if p and os.path.exists(p):
            return p
    raise ExecError("fbot-diff-authority.py 없음 — 승인 권한 판정 lib(prj3#Issue1191 D-R6)을 찾지 못함")


_LIB = {}


def _lib():
    p = authority_lib_path()
    if p not in _LIB:
        try:
            sp = importlib.util.spec_from_file_location("fbot_diff_authority", p)
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
        except Exception as e:                       # noqa: BLE001 — 적재 실패 사유를 그대로 올린다
            raise ExecError(f"authority lib 적재 실패: {p}: {e}")
        for fn in ("load_policy", "actor_rank", "can_approve"):
            if not hasattr(m, fn):
                raise ExecError(f"authority lib 에 {fn} 없음 — 버전 불일치: {p}")
        _LIB[p] = m
    return _LIB[p]


def authority_policy_path():
    return _lib().POLICY_PATH


class Authority:
    """호출자 등급 판정 — `rank(actor)` 는 1(lead)·2(chief)·3(human)·0(승인 불가). 값은 전부 prj3 정책."""

    def __init__(self, mod, pol):
        self._mod, self._pol = mod, pol

    def rank(self, actor):
        return self._mod.actor_rank(self._pol, actor)

    def can_approve(self, actor, authority):
        return self._mod.can_approve(self._pol, actor, authority)


class HumanOnly:
    """정책을 못 읽을 때의 닫힌 쪽 — 사람만 승인(prj3 CLI 와 같은 안전 방향)."""

    @staticmethod
    def rank(actor):
        return R.RANK["human"] if actor == "human" else 0


def load_authority(policy_path=None):
    m = _lib()
    try:
        pol = m.load_policy(policy_path)
    except m.PolicyError as e:
        raise ExecError(str(e))
    return Authority(m, pol)


# ── D-R1 쓰기 인증 ───────────────────────────────────────────────────────────

def _hdr(headers, name):
    try:
        v = headers.get(name)
        if v is not None:
            return v
    except AttributeError:
        pass
    low = name.lower()
    for k, v in (headers.items() if hasattr(headers, "items") else []):
        if str(k).lower() == low:
            return v
    return None


def _host_name(host):
    h = (host or "").strip().lower()
    if h.startswith("["):
        return h[1:h.find("]")] if "]" in h else h
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


class WriteGuard:
    """쓰기 엔드포인트 인증. 토큰은 프로세스 비밀로 만든 HMAC — 재기동하면 옛 토큰은 무효다."""

    def __init__(self, loopback=frozenset(("127.0.0.1", "::1"))):
        self._secret = os.urandom(32)
        self.loopback = loopback

    def token(self):
        return hmac.new(self._secret, b"fbot-review-decision-write", hashlib.sha256).hexdigest()

    def _origin_problem(self, headers, write):
        host = _hdr(headers, "Host") or ""
        if _host_name(host) not in LOOPBACK_NAMES:
            return ("host", "Host 가 루프백 이름이 아님 — 외부 도메인이 이 PC 로 향한 요청(rebinding)일 수 있음")
        sfs = _hdr(headers, "Sec-Fetch-Site")
        if sfs is not None and sfs != "same-origin" and not (sfs == "none" and not write):
            return ("origin", f"교차 출처 요청(Sec-Fetch-Site={sfs})")
        origin = _hdr(headers, "Origin")
        if origin is None:
            return ("origin", "Origin 헤더 없음") if write else None
        try:
            parts = urlsplit(origin)
        except ValueError:
            return ("origin", "Origin 해석 불가")
        if parts.scheme not in ("http", "https") or parts.netloc.lower() != host.strip().lower():
            return ("origin", "Origin 이 이 서버와 다름(같은 origin 만 허용)")
        return None

    def check_write(self, client_ip, headers, loopback=None):
        """None = 통과, 아니면 (사유 코드, 메시지). 순서: 접속 위치 → Host → origin → CSRF 토큰."""
        if client_ip not in (self.loopback if loopback is None else loopback):
            return ("remote", "외부 접속은 읽기만 가능 — 결정은 이 PC 의 http://127.0.0.1 화면에서 한다(D-R1)")
        prob = self._origin_problem(headers, write=True)
        if prob:
            return prob
        got = _hdr(headers, CSRF_HEADER) or ""
        if not hmac.compare_digest(got.encode("utf-8"), self.token().encode("utf-8")):
            return ("csrf", "CSRF 토큰 없음·불일치 — 화면을 새로 고침")
        return None

    def session(self, client_ip, headers, loopback=None):
        """화면이 쓰기 가능 여부와 토큰을 얻는 응답. 쓸 수 없으면 사유만 주고 토큰은 주지 않는다."""
        if client_ip not in (self.loopback if loopback is None else loopback):
            return {"writable": False, "reason": "외부 접속은 읽기만 가능 — 결정은 이 PC 의 http://127.0.0.1 화면에서 한다(D-R1)"}
        prob = self._origin_problem(headers, write=False)
        if prob:
            return {"writable": False, "reason": prob[1]}
        return {"writable": True, "reason": None, "token": self.token(), "header": CSRF_HEADER}


# ── prj3 CLI 호출 ────────────────────────────────────────────────────────────

def lead_cli_path():
    for p in (os.environ.get("FBOT_LEAD_CLI"),
              os.path.join(os.environ.get("FBOT_ROOT") or os.path.expanduser("~/.claude"), "hooks", "fbot-lead.py"),
              os.path.join(_bundle_root(), "hooks", "fbot-lead.py")):
        if p and os.path.exists(p):
            return p
    return None


class CliRunner:
    """`fbot-lead.py <args>` 를 부른다. 리뷰 디렉터리를 환경으로 넘겨 CLI 가 쓰는 요약 문서와 hub 가 읽는 문서가 같게 한다."""

    def __init__(self, cli, review_dir, python=None, aoa_dir=None):
        self.cli, self.review_dir, self.python = cli, review_dir, python or sys.executable
        self.aoa_dir = aoa_dir

    def run(self, args):
        if not self.cli:
            raise ExecError("fbot-lead.py 없음 — prj3 결정 CLI 를 찾지 못함")
        # hub 는 화면 앞 사람의 대리이지 봇이 아니다 — hub 를 띄운 봇 세션의 신원(FBOT_ID·세션 id)이 자식 CLI 로 새면 prj3 사칭 가드가
        # `--by human` 을 «봇이 사람을 사칭» 으로 거부한다(실측). 신원을 물려주지 않는다
        env = {k: v for k, v in os.environ.items() if k not in IDENTITY_ENV}
        env["FBOT_REVIEW_DIR"] = self.review_dir
        # hub 가 읽는 원장을 자식에 명시한다(Issue678) — env 없이 뜬 hub(launchd 등)는 AOA_MEMORY_DIR 가 없어 prj3 CLI 가
        # fail-loud(prj3#Issue1187)로 멈추고, 상속값이 달라도 hub 와 CLI 가 다른 원장을 본다. hub 쪽 경로가 이긴다
        if self.aoa_dir:
            env["AOA_MEMORY_DIR"] = self.aoa_dir
        try:
            p = subprocess.run([self.python, self.cli, *args], capture_output=True, text=True, timeout=CLI_TIMEOUT_S, env=env)
        except subprocess.TimeoutExpired:
            raise ExecError(f"fbot-lead 응답 없음({CLI_TIMEOUT_S}s)")
        return p.returncode, p.stdout, p.stderr


def _parse(out):
    out = (out or "").strip()
    for cand in (out, out[out.rfind("\n{"):].strip() if "\n{" in out else ""):
        if cand.startswith("{"):
            try:
                return json.loads(cand)
            except ValueError:
                continue
    return None


# ── main 승격 · 원장 종결 (prj1#Issue697, plan S1-a) ─────────────────────────

def issue_tx_path():
    """원장 도구 해석 단일 지점 — env → 번들 사본(`<bundle>/sh/issue-tx.py`, Issue692) → 전역 `~/.claude/sh/issue-tx.py`."""
    for p in (os.environ.get("FPM_ISSUE_TX"),
              os.path.join(_bundle_root(), "sh", "issue-tx.py"),
              os.path.join(os.environ.get("FBOT_ROOT") or os.path.expanduser("~/.claude"), "sh", "issue-tx.py")):
        if p and os.path.exists(p):
            return p
    raise ExecError("issue-tx.py 없음 — 번들 sh/ 에도 전역 ~/.claude/sh/ 에도 없어 원장을 닫을 수 없음")


def _git(repo, *args):
    """→ (rc, stdout, stderr). 저장소 `repo` 안에서만 실행한다."""
    try:
        p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise ExecError(f"git {args[0]} 응답 없음({GIT_TIMEOUT_S}s)")
    except OSError as e:
        raise ExecError(f"git 실행 불가: {e}")
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def _worktree_of(repo, branch):
    """`branch` 가 체크아웃된 worktree 경로(없으면 None)."""
    rc, out, _ = _git(repo, "worktree", "list", "--porcelain")
    if rc != 0:
        return None
    path = None
    for ln in out.splitlines():
        if ln.startswith("worktree "):
            path = ln[len("worktree "):]
        elif ln == f"branch refs/heads/{branch}":
            return path
    return None


def promote_target(configured=None):
    """승격 대상 브랜치 — 인자 > env `FPM_REVIEW_PROMOTE_TO` > `main`. 꺼짐 값이면 None."""
    v = configured if configured is not None else os.environ.get(PROMOTE_ENV, PROMOTE_DEFAULT)
    v = (v or "").strip()
    return None if (not v or v.lower() in PROMOTE_OFF) else v


def promote_branch(repo, sha, target):
    """작업 브랜치 커밋 `sha` 를 `target`(main) 으로 **fast-forward 만** 승격한다 → {state: done|skipped|failed, detail}.
    로컬 ref 만 옮긴다(push·태그 없음). ff 불가(main 이 앞서거나 갈라짐)·다른 worktree 가 dirty 면 실패로 알리고 아무것도 바꾸지 않는다.
    멱등 — 이미 `sha` 가 target 에 들어 있으면 done."""
    if not target:
        return {"state": "skipped", "detail": f"승격 꺼짐({PROMOTE_ENV})"}
    if not sha:
        return {"state": "skipped", "detail": "승격할 커밋 없음"}
    rc, _, _ = _git(repo, "cat-file", "-e", sha + "^{commit}")
    if rc != 0:
        return {"state": "failed", "detail": f"커밋 {sha[:8]} 이 대상 저장소에 없음 — prj 경로 불일치?"}
    rc, cur, _ = _git(repo, "symbolic-ref", "-q", "--short", "HEAD")
    if rc == 0 and cur == target:
        return {"state": "done", "detail": f"작업 브랜치가 곧 {target} — 승격 불요"}
    rc, tip, _ = _git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{target}^{{commit}}")
    if rc != 0:
        return {"state": "failed", "detail": f"{target} 브랜치 없음 — 승격 대상을 못 찾음"}
    if _git(repo, "merge-base", "--is-ancestor", sha, tip)[0] == 0:
        return {"state": "done", "detail": f"이미 {target} 에 포함"}
    if _git(repo, "merge-base", "--is-ancestor", tip, sha)[0] != 0:
        return {"state": "failed", "detail": f"{target} 이 앞서거나 갈라져 ff 불가 — 수동 병합 필요(자동 병합 안 함)"}
    wt = _worktree_of(repo, target)
    if wt:                                     # ref 만 옮기면 그 worktree 의 인덱스·파일이 낡는다 — 그쪽에서 ff merge, dirty 면 건드리지 않는다
        rc, dirty, _ = _git(wt, "status", "--porcelain", "--untracked-files=no")
        if rc != 0 or dirty:
            return {"state": "failed", "detail": f"다른 worktree({os.path.basename(wt)})에 체크아웃된 {target} 이 dirty — 건드리지 않음"}
        rc, _, err = _git(wt, "merge", "--ff-only", "-q", sha)
        if rc != 0:
            return {"state": "failed", "detail": _short(f"{target} ff merge 실패: {err}", 100)}
    else:
        rc, _, err = _git(repo, "update-ref", "-m", "fbot-review promote (Issue697)", f"refs/heads/{target}", sha, tip)
        if rc != 0:
            return {"state": "failed", "detail": _short(f"{target} ref 갱신 실패: {err}", 100)}
    return {"state": "done", "detail": f"{target} ff {tip[:8]}..{sha[:8]}"}


def _block_state(lines, ident):
    """원장에서 `Issue<ident>` 헤더를 찾는다 → (줄 번호, 헤더 깊이 2|3, 소속 `# ` 섹션) 또는 None."""
    pat = re.compile(r"^(##+) Issue" + re.escape(ident) + r"(?!\w)")
    sec = ""
    for i, ln in enumerate(lines):
        if re.match(r"^# ", ln):
            sec = ln
        m = pat.match(ln)
        if m:
            return i, len(m.group(1)), sec
    return None


def _ref_id(ref):
    m = re.search(r"Issue(\d+(?:_\d+)*)", ref or "")
    return m.group(1) if m else None


def _mark_header(path, ident, text):
    """헤더 줄 끝에 완료 표기를 붙인다(이미 `(해결:` 가 있으면 그대로). 헤더 한 줄만 바꾼다."""
    with open(path, encoding="utf-8", newline="") as f:
        lines = f.read().splitlines(keepends=True)
    st = _block_state([x.rstrip("\r\n") for x in lines], ident)
    if st is None:
        return False
    i = st[0]
    if "(해결:" in lines[i]:
        return True
    body = lines[i].rstrip("\r\n")
    lines[i] = body + " " + text + lines[i][len(body):]
    tmp = path + ".issue697.tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write("".join(lines))
    os.replace(tmp, path)
    return True


def close_ledger(repo, issue, merge_sha, tx_path=None):
    """승인된 이슈를 `issue-tx.py` 로 완료 섹션에 옮기고 hash 를 헤더에 적은 뒤 **그 이슈 블록만** 커밋한다 → {state, detail, sha}.
    서브(`###`)는 따로 옮기지 않는다(issue-g 규칙6 — 부모 종결 때 함께). `close_plan.closes_parent` 면 부모 블록을 함께 닫는다.
    멱등 — 이미 완료 섹션에 해결 표기가 있으면 다시 옮기지 않는다. 장부 파일 전체를 쓸어담지 않는다(타 세션 미커밋분 무접촉, 규칙10)."""
    ledger = os.path.join(repo, "Issue.md")
    if not os.path.exists(ledger):
        return {"state": "skipped", "detail": "대상 저장소에 Issue.md 없음 — 닫을 장부가 없음", "sha": None}
    plan = issue.get("close_plan") or {}
    move_to = plan.get("move_to") or "✅ 완료"
    own = issue.get("id") or _ref_id(issue.get("ref"))
    if not own:
        return {"state": "failed", "detail": "이슈 id 를 해석하지 못함", "sha": None}
    with open(ledger, encoding="utf-8") as f:
        lines = f.read().splitlines()
    cand, seen = [], {}
    for ident in (own, _ref_id((issue.get("parent") or {}).get("ref")) if plan.get("closes_parent") and issue.get("parent") else None):
        if not ident:
            continue
        st = _block_state(lines, ident)
        seen[ident] = st
        if st and st[1] == 2:
            cand.append(ident)
    if not cand:
        if seen.get(own) is None:
            return {"state": "failed", "detail": _short(f"원장에 Issue{own} 블록이 없음 — 코드는 이미 반영됨, 장부만 수동 확인", 120), "sha": None}
        return {"state": "skipped", "detail": _short(f"Issue{own} 는 서브(###) — 부모 종결 때 함께 이동(규칙6)", 120), "sha": None}
    h = merge_sha[:8] if (plan.get("record_hash", True) and merge_sha) else "없음 — hash 기록 안 함"
    mark = f"(해결: {time.strftime('%Y-%m-%d')}, commit: {h}) ✅"
    tx = tx_path or issue_tx_path()
    for ident in cand:
        cur = _block_state(lines, ident)
        if cur and "완료" in cur[2] and "(해결:" in lines[cur[0]]:
            continue                                                         # 이미 닫힘(재시도)
        rc, _, err = _run_tx(tx, repo, ["move", "--to", move_to, ident])
        if rc != 0:
            return {"state": "failed", "detail": _short(f"issue-tx move Issue{ident} 실패(rc={rc}): {err}", 120), "sha": None}
        if not _mark_header(ledger, ident, mark):
            return {"state": "failed", "detail": _short(f"Issue{ident} 헤더를 이동 뒤 찾지 못함", 120), "sha": None}
        with open(ledger, encoding="utf-8") as f:
            lines = f.read().splitlines()
    rc, out, err = _run_tx(tx, repo, ["commit", "--issues", ",".join(cand), "-m", f"Docs: Close {', '.join('Issue' + c for c in cand)} (Hash: {h})"])
    if rc not in (0, 4, 5):                       # 4·5 = 커밋은 성립하고 공유 인덱스 동기만 경고(issue-tx 계약)
        if "커밋할 변경이 없다" in (out + err) or "변경 없음" in (out + err):          # 재시도 — 종결은 이미 커밋돼 있다. 승격할 커밋은 장부를 마지막으로 건드린 것
            rc3, last, _ = _git(repo, "log", "-1", "--format=%H", "--", "Issue.md")
            return {"state": "done", "detail": f"Issue{','.join(cand)} 이미 종결 커밋됨", "sha": last if rc3 == 0 and last else None}
        return {"state": "failed", "detail": _short(f"issue-tx commit 실패(rc={rc}): {err or out}", 120), "sha": None}
    rc2, head, _ = _git(repo, "rev-parse", "HEAD")
    return {"state": "done", "detail": _short(f"Issue{','.join(cand)} → {move_to} · hash {h} · 이슈 블록만 커밋", 120), "sha": head if rc2 == 0 else None}


def _run_tx(tx, repo, args):
    """`issue-tx.py --file Issue.md <args>` — 인터프리터는 hub 가 도는 그것(`sys.executable`, 해석은 fbot-python.sh 가 hub 기동 때 끝냄)."""
    try:
        p = subprocess.run([sys.executable, tx, "--file", "Issue.md", *args], cwd=repo, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=CLI_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise ExecError(f"issue-tx 응답 없음({CLI_TIMEOUT_S}s)")
    except OSError as e:
        raise ExecError(f"issue-tx 실행 불가: {e}")
    return p.returncode, p.stdout.strip(), p.stderr.strip()


# ── 실행기 ───────────────────────────────────────────────────────────────────

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _job_lock(job):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(job, threading.Lock())


def _err(status, code, message, **extra):
    return R._err(status, code, message, **extra)


def _short(s, n=120):
    return R._cut(s, n)


class Executor:
    def __init__(self, store, runner, auth, promote_to=None, issue_tx=None):
        self.store, self.runner, self.auth = store, runner, auth
        self.dir = os.path.join(store.dir, "_decisions")
        self.promote_to = promote_target(promote_to)       # None = 승격 꺼짐 · 기본 main(env FPM_REVIEW_PROMOTE_TO)
        self.issue_tx = issue_tx                           # None = issue_tx_path() 해석(번들 사본 → 전역)

    # 멱등 기록 — 성공 응답만 남긴다(R6)
    def _rec_path(self, job):
        return os.path.join(self.dir, job + ".json")

    def _replay(self, job, key):
        try:
            with open(self._rec_path(job), encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            return None
        hit = (rec.get("keys") or {}).get(key) if isinstance(rec, dict) else None
        return (hit["status"], hit["body"]) if isinstance(hit, dict) else None

    def _remember(self, job, key, status, body):
        os.makedirs(self.dir, exist_ok=True)
        try:
            with open(self._rec_path(job), encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            rec = {}
        rec.setdefault("keys", {})[key] = {"status": status, "body": body, "ts": int(time.time())}
        tmp = self._rec_path(job) + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp, self._rec_path(job))

    # 프로세스 간 잠금 — 다른 hub·CLI 가 같은 건을 동시에 처리하지 못하게(D-R7)
    def _claim(self, job):
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, job + ".lock")
        for _ in range(2):
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()} {int(time.time())}".encode())
                os.close(fd)
                return path
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(path) > LOCK_STALE_S:
                        os.remove(path)
                        continue
                except OSError:
                    continue
                return None
        return None

    def execute(self, job, req, prj_dir=None):
        """→ (HTTP 상태, 본문). 판정은 `check_decision_request`, 실행은 prj3 CLI."""
        with _job_lock(job):
            rv = self.store.get(job)
            if rv is None:
                return _err(404, "job_unknown", f"리뷰 대상 {job} 없음")
            key = req.get("idempotency_key") if isinstance(req, dict) else None
            if isinstance(key, str):
                hit = self._replay(job, key)
                if hit:
                    return hit
            status, body = R.check_decision_request(rv, req, rank_of=self.auth.rank)
            if status != 200:
                return status, body
            lock = self._claim(job)
            if lock is None:
                return _err(409, "already_decided", "다른 처리가 진행 중")
            try:
                try:
                    run = self._retry if req.get("retry") else {"approve": self._approve, "reject": self._reject, "reassign": self._reassign}[req["action"]]
                    status, body = run(job, rv, req, prj_dir)
                except ExecError as e:
                    return _err(502, "executor_failed", _short(str(e), 300))
            finally:
                try:
                    os.remove(lock)
                except OSError:
                    pass
            if status == 200 and isinstance(key, str):
                self._remember(job, key, status, body)
            return status, body

    # 단계 ----------------------------------------------------------------

    def _cli(self, args):
        rc, out, err = self.runner.run(args)
        return rc, _parse(out), (err or out or "").strip()

    def _fail(self, rc, parsed, text):
        res = (parsed or {}).get("result") or {}
        if res.get("state") == "conflict":
            return _err(412, "precondition_failed", _short("병합 충돌 — " + str(res.get("reason") or "patch 가 본 트리에 안 맞음"), 300),
                        reasons=["merge_conflict"])
        return _err(409 if rc else 502, "executor_failed", _short(text or "CLI 가 사유 없이 실패", 300))

    def _next_job(self, job):
        try:
            for row in self.store.list({}, int(time.time()))["rows"]:
                if row["job_id"] != job:
                    return row["job_id"]
        except ValueError:
            pass
        return None

    def _decided(self, action, req, now, merge_sha=None):
        return {"action": action, "by": req["actor"], "ts": now, "note": (req.get("note") or None), "merge_sha": merge_sha}

    def _approve(self, job, rv, req, prj_dir):
        args = ["isolation", "approve", "--job-id", job, "--by", req["actor"]]
        if prj_dir:
            args.append("--commit")        # 작업 브랜치 커밋(merge_sha)이 main 승격·원장 hash 의 원천 — 경로를 못 풀면 종전처럼 커밋 안 함
        rc, parsed, text = self._cli(args)
        res = (parsed or {}).get("result") or {}
        if rc != 0 or res.get("state") != "approved":
            return self._fail(rc, parsed, text)
        skipped = [p for p in (res.get("ledger_skipped") or []) if isinstance(p, str)]
        n = len(res.get("applied") or [])
        if not prj_dir:
            now = int(time.time())
            steps = [{"id": "merge", "state": "done", "detail": _short(f"본 트리에 {n}개 파일 반영 — 커밋은 이슈 종결 흐름 몫" if n else str(res.get("note") or "반영할 diff 없음 — 정리만")), "sha": None},
                     {"id": "ledger", "state": "skipped", "detail": _short("장부는 반영하지 않음(D-R2) — " + (", ".join(skipped) if skipped else "해당 파일 없음") + " · prj 경로를 못 풀어 issue-tx 로 별도 반영"), "sha": None},
                     {"id": "cleanup", "state": "done", "detail": "격리 worktree·브랜치 정리", "sha": None},
                     {"id": "job_close", "state": "skipped", "detail": "배분 종결은 sweep 이 완료를 대조해 닫음", "sha": None}]
            return self._record(job, req, steps, None, skipped)
        merge_sha = res.get("merge_sha") if isinstance(res.get("merge_sha"), str) else None
        note = f"본 트리에 {n}개 파일 반영" if n else str(res.get("note") or "반영할 diff 없음 — 정리만")
        steps = self._close_flow(rv, prj_dir, merge_sha, note)
        return self._record(job, req, steps, merge_sha, [])

    def _retry(self, job, rv, req, prj_dir):
        """partial 의 `ledger` 단계만 이어서 닫는다 — 병합(prj3 CLI)은 다시 실행하지 않는다. main 승격이 덜 됐으면 승격부터(멱등)."""
        if req.get("retry") != "ledger":
            return _err(501, "executor_unavailable", f"{req.get('retry')} 단계 재시도 실행기 없음 — ledger 만 이어 닫을 수 있다(cleanup·job_close 는 승인 때 끝난다)")
        dec = (rv.get("review") or {}).get("decided") or {}
        merge_sha = dec.get("merge_sha") if isinstance(dec.get("merge_sha"), str) else None
        if not prj_dir or not merge_sha:
            return _err(501, "executor_unavailable", "재시도 불가 — prj 경로 또는 승인 커밋(decided.merge_sha)을 알 수 없음")
        steps = self._close_flow(rv, prj_dir, merge_sha, "본 트리 반영은 승인 때 끝남")
        return self._record(job, req, steps, merge_sha, [])

    def _close_flow(self, rv, prj_dir, merge_sha, note):
        """승인 뒤 단계(계약 4 코드 커밋 → 6 main 승격 → 8 원장 종결) → steps 4개. 순서가 계약이다: main 에 닿기 전에는 장부를 닫지 않는다."""
        merge = {"id": "merge", "state": "done", "detail": _short(note), "sha": merge_sha[:8] if merge_sha else None}
        ledger = {"id": "ledger", "state": "pending", "detail": "", "sha": None}
        if merge_sha:
            pr = promote_branch(prj_dir, merge_sha, self.promote_to)
            merge["detail"] = _short(f"{note} · 커밋 {merge_sha[:8]} · {pr['detail']}")
            if pr["state"] == "failed":
                merge["state"] = "failed"
                ledger["detail"] = "main 에 닿지 못해 장부를 닫지 않음 — 승격 정리 뒤 retry"
            else:
                led = close_ledger(prj_dir, rv["issue"], merge_sha, self.issue_tx)
                ledger.update(state=led["state"], detail=led["detail"], sha=(led["sha"] or "")[:8] or None)
                if led["state"] == "done" and led["sha"]:                      # 원장 커밋도 main 에 실어 간다
                    pr2 = promote_branch(prj_dir, led["sha"], self.promote_to)
                    if pr2["state"] == "failed":
                        ledger.update(state="failed", detail=_short(f"원장 종결 커밋 {led['sha'][:8]} 은 만들었으나 {self.promote_to} 미반영: {pr2['detail']}"))
        else:
            merge["detail"] = _short(note)
            ledger.update(state="skipped", detail="승인 커밋 없음(반영할 diff 없음) — 원장 종결 보류")
        return [merge, ledger, {"id": "cleanup", "state": "done", "detail": "격리 worktree·브랜치 정리", "sha": None},
                {"id": "job_close", "state": "skipped", "detail": "배분 종결은 sweep 이 완료를 대조해 닫음", "sha": None}]

    def _record(self, job, req, steps, merge_sha, skipped):
        """steps → 요약 문서 상태(merged | partial) 기록 + 응답. 하나라도 failed 면 partial — 숨기지 않는다."""
        now = int(time.time())
        state = "partial" if any(x["state"] == "failed" for x in steps) else "merged"
        try:
            self.store.mark_decided(job, state, self._decided("approve", req, now, merge_sha))
        except ValueError as e:
            state = "partial"                                   # 병합은 됐는데 상태를 못 적었다 — 숨기지 않는다
            steps[3] = {"id": "job_close", "state": "failed", "detail": _short("상태 기록 실패: " + str(e)), "sha": None}
        return 200, {"schema": R.SCHEMA, "state": state, "steps": steps, "ledger_skipped": skipped, "next_job": self._next_job(job)}

    def _reject(self, job, rv, req, _prj):
        rc, parsed, text = self._cli(["isolation", "reject", "--job-id", job])
        res = (parsed or {}).get("result") or {}
        if rc != 0 or res.get("state") != "rejected":
            return self._fail(rc, parsed, text)
        try:
            self.store.mark_decided(job, "rejected", self._decided("reject", req, int(time.time())))
        except ValueError as e:
            return _err(502, "executor_failed", _short("반려는 처리됐으나 상태 기록 실패: " + str(e), 300))
        # 계약은 7일 보관 ref 를 말하지만 prj3 `isolation reject` 는 브랜치까지 정리한다 → 보관하지 않은 것을 보관한다고 말하지 않는다
        return 200, {"schema": R.SCHEMA, "state": "rejected", "keep_until": None, "next_job": self._next_job(job)}

    def _reassign(self, job, rv, req, prj_dir):
        if not prj_dir:
            return _err(412, "precondition_failed", "대상 프로젝트 경로를 해석하지 못함 — 추측으로 배분하지 않는다", reasons=[])
        j = rv["job"]
        m = _ISSUE_RE.search(j.get("issue_ref") or "")
        if not m:
            return _err(412, "precondition_failed", "배분의 이슈 참조를 해석하지 못함", reasons=[])
        args = ["dispatch", "--role", j["dst_role"], "--issue", m.group(0), "--cwd", prj_dir, "--parent-dispatch", job,
                "--bot-id", req.get("reassign_to") or j["dst"], "--note", req["note"], "--isolate"]
        rc, parsed, text = self._cli(args)
        if rc != 0 or not (parsed or {}).get("job_id"):
            return _err(502 if not rc else 409, "executor_failed", _short(text or "dispatch 가 배분 id 없이 끝남", 300))
        try:
            self.store.mark_decided(job, "reassigned", self._decided("reassign", req, int(time.time())))
        except ValueError as e:
            return _err(502, "executor_failed", _short(f"새 배분 {parsed['job_id']} 은 만들어졌으나 상태 기록 실패: {e}", 300))
        return 200, {"schema": R.SCHEMA, "state": "reassigned", "redispatch_job": parsed["job_id"], "next_job": self._next_job(job)}
