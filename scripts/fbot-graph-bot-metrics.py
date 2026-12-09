#!/usr/bin/env python3
"""Graph·Bot 지표 읽기 전용 측정 (Issue683 · Req8 plan S0-g · 1-5-0 재현 쿼리 사양).

plan `_doc_work/plan/2026.10.31_v0.8.4-direction_plan.md` «1-5-0» 표의 고정 값을 코드로 옮긴 것이다.
P3(prj3 표지) 없이 지금 잡히는 값만 낸다 — 확정 표지가 필요한 값은 «상한»·«프록시» 로 이름을 붙인다.

  M9a  depends 구동 배분 — 읽기 전용 **상한**(대상 이슈에 `* depends:` 줄이 있는 배분) + auto-deps **프록시**
  M9c  의존 순서 준수율 — 후행 이슈 배분 시각 ⨝ 선행 이슈 완료 커밋 시각
  M10b 몸체 흔적 ∧ 증적 (done 중)
  M10c 트리당 배분·6+홉 트리 비율·분포 + hop_reason 분포(prj3#Issue1235 이후 행만)
  M10d 강제 퇴근(reaped + lease-expired) 비율 — 총괄 / 그 외 분리
  층화: 전체 · `9t` 제외 · 총괄 봇 제외 · 역할 · 형태

원장 쓰기 0 — sqlite 는 `mode=ro` URI 로만 연다. git 은 `log`/`show` 만 부른다.
python3 표준 라이브러리만 쓴다(3 OS).

사용:
  python3 scripts/fbot-graph-bot-metrics.py                 # 사양 고정 기간(10/1 00:00 ~ 10/31 22:00 KST)
  python3 scripts/fbot-graph-bot-metrics.py --until now     # 종료를 지금으로(기준선 아님)
  python3 scripts/fbot-graph-bot-metrics.py --out <파일>     # 결과 JSON 저장(기본: _doc_work/metrics/s0g/)
  python3 scripts/fbot-graph-bot-metrics.py --print-only    # 저장 없이 표만
"""
import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
SPEC_SINCE = 1790780400   # 2026-10-01 00:00 KST
SPEC_UNTIL = 1793451600   # 2026-10-31 22:00:00 KST — 고정 종료(기준선)
CHIEF = "fbot-chief-narae"
EXCL_PRJ = "9t"
RE_ISSUE = re.compile(r"^Issue\d+(_\d+)*$")
RE_REQ = re.compile(r"^Req\d+$")
RE_PROXY = re.compile(r"이슈\d+ 해결")
FORCED = ("reaped", "lease-expired")
RE_DEP_TOKEN = re.compile(r"(?:prj(?P<prj>[0-9A-Za-z]+)#)?Issue(?P<num>\d+(?:_\d+)*)")
RE_SOLVED = re.compile(r"해결:[^)]*?commit:\s*([0-9a-f]{7,40})")
RE_SOLVED_DATE = re.compile(r"해결:\s*(\d{4})[-.](\d{2})[-.](\d{2})")
KST = dt.timezone(dt.timedelta(hours=9))


def default_db():
    env = os.environ.get("AOA_MEMORY_DIR")
    cands = [os.path.join(env, "registry.db")] if env else []
    cands.append(os.path.expanduser("~/_git/___common/data/aoa/registry.db"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return cands[-1]


def jget(text, key, default=None):
    if not text:
        return default
    try:
        v = json.loads(text)
    except ValueError:
        return default
    return v.get(key, default) if isinstance(v, dict) else default


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


# ── Issue.md 블록 파서 (규칙 고정 — 1-5-0 «depends» 행) ─────────────────────────
#   블록 = `## Issue<N>` 헤더(뒤에 `:`·공백·`(` 중 하나)부터 다음 `## `·`# ` 헤더 직전까지.
#   대상 파일 = 그 prj 의 `Issue.md` + `_doc_work/issue_OLD.md`(아카이브). 먼저 찾은 것 우선.
#   depends = 블록 안 `* depends:` 줄의 `Issue<M>` · `prj<N>#Issue<M>` 토큰.
#   완료 커밋 = 헤더의 `(해결: …, commit: <hash>)` 첫 해시.
class IssueIndex:
    def __init__(self, repo, projects_dir=None):
        self.repo = repo
        self.projects_dir = projects_dir or os.path.join(repo, "projects")   # worktree 사본엔 비추적 번호 파일이 없다 — --projects-dir 로 본 저장소를 가리킨다
        self.paths = {}
        self.blocks = {}
        self.sections = {}   # prj → {Issue<N>: 블록이 속한 `# ` 섹션 제목} — M9b 보류·취소 후행 제외용
        self.commit_ts = {}

    def prj_path(self, prj):
        prj = str(prj)
        if prj not in self.paths:
            f = os.path.join(self.projects_dir, prj)
            p = None
            if os.path.isfile(f):
                raw = open(f, encoding="utf-8").read().strip().splitlines()
                if raw:
                    p = os.path.expanduser(raw[0].strip())
            self.paths[prj] = p if p and os.path.isdir(p) else None
        return self.paths[prj]

    def _load(self, prj):
        if prj in self.blocks:
            return self.blocks[prj]
        out = {}
        secs = self.sections.setdefault(prj, {})
        root = self.prj_path(prj)
        if root:
            for rel in ("Issue.md", os.path.join("_doc_work", "issue_OLD.md"), "Issue.old.md"):
                f = os.path.join(root, rel)
                if not os.path.isfile(f):
                    continue
                cur, buf, sec = None, [], ""
                for line in open(f, encoding="utf-8", errors="ignore"):
                    m = re.match(r"^## (Issue\d+(?:_\d+)*)[:\s(]", line)
                    if m or line.startswith("# ") or line.startswith("## "):
                        if cur and cur not in out:
                            out[cur] = buf
                        if line.startswith("# "):
                            sec = line.strip()
                        cur, buf = (m.group(1), [line]) if m else (None, [])
                        if m and m.group(1) not in out and m.group(1) not in secs:
                            secs[m.group(1)] = sec
                    elif cur:
                        buf.append(line)
                if cur and cur not in out:
                    out[cur] = buf
        self.blocks[prj] = out
        return out

    def all_prjs(self):
        base = self.projects_dir
        names = [n for n in os.listdir(base) if not n.startswith(".")] if os.path.isdir(base) else []
        return sorted((n for n in names if self.prj_path(n)), key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else 0, x))

    def section(self, prj, issue):
        self._load(str(prj))
        return self.sections.get(str(prj), {}).get(issue, "")

    def block(self, prj, issue):
        return self._load(str(prj)).get(issue)

    def depends(self, prj, issue):
        b = self.block(prj, issue)
        if not b:
            return None  # 블록 없음 — 판정 불가
        deps = []
        for line in b:
            if line.lstrip().startswith("* depends:"):
                for m in RE_DEP_TOKEN.finditer(line):
                    deps.append((m.group("prj") or str(prj), "Issue" + m.group("num")))
        return deps

    def done_ts(self, prj, issue):
        """선행 완료 시각 → (ts, 정밀도). 정밀도: commit(커밋 시각) · day(해결 날짜만 — KST 하루 범위)
        · open(블록은 있으나 미완료) · None(블록 없음·완료 표시는 있으나 시각 없음)."""
        b = self.block(prj, issue)
        if not b:
            return None, None
        head = b[0]
        m = RE_SOLVED.search(head)
        if m:
            root = self.prj_path(prj)
            key = (root, m.group(1))
            if key not in self.commit_ts:
                ts = None
                try:
                    r = subprocess.run(["git", "-C", root, "show", "-s", "--format=%ct", m.group(1)],
                                       capture_output=True, text=True, timeout=10)
                    if r.returncode == 0 and r.stdout.strip().isdigit():
                        ts = int(r.stdout.strip())
                except (OSError, subprocess.TimeoutExpired):
                    ts = None
                self.commit_ts[key] = ts
            if self.commit_ts[key] is not None:
                return self.commit_ts[key], "commit"
        d = RE_SOLVED_DATE.search(head)
        if d:
            day = dt.datetime(int(d.group(1)), int(d.group(2)), int(d.group(3)), tzinfo=KST)
            return int(day.timestamp()), "day"
        if "✅" in head or "🚫" in head:
            return None, None  # 완료 표시는 있으나 시각 없음 — 판정 불가
        return None, "open"


def load(db, since, until):
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    con.row_factory = sqlite3.Row
    bots = {r["bot_id"]: dict(r) for r in con.execute("SELECT bot_id, role, prj, form FROM bot")}
    disp = [dict(r) for r in con.execute(
        "SELECT id, status, payload, result, owner, created_at FROM job "
        "WHERE kind='fbot_dispatch' AND created_at >= ? AND created_at < ?", (since, until))]
    bodies = [dict(r) for r in con.execute(
        "SELECT id, status, payload, result, owner, created_at FROM job "
        "WHERE kind='fbot_body' AND created_at >= ? AND created_at < ?", (since, until))]
    # 배분 → 실행 세션(fbot_session) → session_id — 형태 층화용 조인 키
    sess = {r[0]: r[1] for r in con.execute(
        "SELECT id, json_extract(payload,'$.session_id') FROM job WHERE kind='fbot_session' AND created_at >= ?",
        (since - 86400,))}
    con.close()
    return bots, disp, bodies, sess


def enrich_dispatch(d, bots, sess=None, body_form=None):
    p = json.loads(d["payload"] or "{}")
    r = json.loads(d["result"] or "{}") if d["result"] else {}
    issue = str(p.get("issue") or "")
    worker = p.get("worker_bot_id") or ""
    d.update(
        issue=issue, prj=str(p.get("prj") if p.get("prj") is not None else ""),
        target="issue" if RE_ISSUE.match(issue) else ("req" if RE_REQ.match(issue) else "free"),
        root=p.get("root_dispatch_id") or d["id"],
        hop_reason=p.get("hop_reason"),
        graph_source=p.get("graph_source"), graph_edges=p.get("graph_edges") or [],
        role=(bots.get(worker) or {}).get("role") or p.get("role") or "?",
        form="?",
        evidence=bool(r.get("evidence")) if isinstance(r, dict) else False,
        body_trace=bool(r.get("session_job_id")) if isinstance(r, dict) else False,
        closed_at=r.get("closed_at") if isinstance(r, dict) else None,
        dispatcher=d["owner"],
    )
    d["external"] = bool(d["closed_at"]) and not d["body_trace"]
    # 형태 = 이 배분을 실행한 몸체의 form (배분 → fbot_session → session_id → fbot_body). 몸체 흔적 없으면 none
    if d["body_trace"]:
        sid = (sess or {}).get(r.get("session_job_id"))
        # 관리직 몸체에 조인되면 그 form, 아니면 워커 — 워커는 몸체 원장이 bot 행이라 bot.form(미기재 = p)
        d["form"] = (body_form or {}).get(sid) or ((bots.get(worker) or {}).get("form") or "p")
    else:
        d["form"] = "none"
    return d


def enrich_body(b, bots):
    p = json.loads(b["payload"] or "{}")
    r = json.loads(b["result"] or "{}") if b["result"] else {}
    reason = p.get("closed_reason") or (r.get("closed_reason") if isinstance(r, dict) else None)
    bot = bots.get(b["owner"]) or {}
    # form 미기재 몸체는 fpm-do 스폰(-p) 경로 — 결속 세션은 session·Agent 는 agent 를 적는다
    b.update(reason=reason, role=bot.get("role") or "?", prj=str(bot.get("prj") or ""),
             form=p.get("form") or "p", session_id=p.get("session_id"))
    return b


def dispatch_stats(rows):
    n = len(rows)
    done = [d for d in rows if d["status"] == "done"]
    ev = [d for d in done if d["evidence"]]
    both = [d for d in done if d["evidence"] and d["body_trace"]]
    ext = [d for d in done if d["external"]]
    trees = {}
    for d in rows:
        trees[d["root"]] = trees.get(d["root"], 0) + 1
    sizes = list(trees.values())
    dist = {"1": 0, "2": 0, "3-5": 0, "6+": 0}
    for s in sizes:
        dist["1" if s == 1 else "2" if s == 2 else "3-5" if s <= 5 else "6+"] += 1
    hop = {}
    for d in rows:
        if d["root"] != d["id"]:
            k = d["hop_reason"] or "(미분류)"
            hop[k] = hop.get(k, 0) + 1
    return {
        "dispatch": n,
        "target_issue": sum(1 for d in rows if d["target"] == "issue"),
        "target_req": sum(1 for d in rows if d["target"] == "req"),
        "done": len(done),
        "evidence": len(ev), "evidence_pct": pct(len(ev), len(done)),
        "M10b_body_and_evidence": len(both), "M10b_pct": pct(len(both), len(done)),
        "completed_external": len(ext), "completed_external_pct": pct(len(ext), len(done)),
        "trees": len(sizes), "per_tree": round(n / len(sizes), 2) if sizes else None,
        "tree_dist": dist, "trees_6plus": dist["6+"], "trees_6plus_pct": pct(dist["6+"], len(sizes)),
        "tree_max": max(sizes) if sizes else 0,
        "child_hops": sum(hop.values()), "hop_reason": hop,
    }


def body_stats(rows):
    forced = [b for b in rows if b["reason"] in FORCED]
    return {"bodies": len(rows), "forced": len(forced), "forced_pct": pct(len(forced), len(rows)),
            "reasons": _count(rows, "reason")}


def _count(rows, key):
    out = {}
    for r in rows:
        k = str(r.get(key))
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def graph_stats(rows, idx, deleg_log, since, until):
    issue_rows = [d for d in rows if d["target"] == "issue"]
    with_dep, no_block = 0, 0
    order_ok = order_bad = order_unknown = 0
    for d in issue_rows:
        deps = idx.depends(d["prj"], d["issue"])
        if deps is None:
            no_block += 1
            continue
        if not deps:
            continue
        with_dep += 1
        # M9c — 이 배분 시각에 선행이 모두 끝나 있었나
        #   bad     = 선행 하나라도 배분 뒤에 완료(커밋 시각 > 배분) · 해결 날짜가 배분 날짜보다 뒤 · 지금도 미완료
        #   ok      = 선행 전부 배분 전에 완료 확인
        #   unknown = 선행 블록 없음 · 완료 시각 없음 · 해결 날짜가 배분과 같은 날(날짜 정밀도 한계)
        verdict = "ok"
        for (pp, pi) in deps:
            ts, prec = idx.done_ts(pp, pi)
            if prec == "open":
                v = "bad"
            elif ts is None:
                v = "unknown"
            elif prec == "commit":
                v = "bad" if ts > d["created_at"] else "ok"
            else:  # day — ts 는 그날 00:00 KST
                v = "ok" if ts + 86400 <= d["created_at"] else ("bad" if ts > d["created_at"] else "unknown")
            if v == "bad":
                verdict = "bad"
                break
            if v == "unknown":
                verdict = "unknown"
        if verdict == "ok":
            order_ok += 1
        elif verdict == "bad":
            order_bad += 1
        else:
            order_unknown += 1
    proxy = 0
    if deleg_log and os.path.isfile(deleg_log):
        for line in open(deleg_log, encoding="utf-8", errors="ignore"):
            try:
                j = json.loads(line)
            except ValueError:
                continue
            ts = j.get("created_at")
            if not isinstance(ts, (int, float)) or not (since <= ts < until):
                continue
            if RE_PROXY.search(json.dumps(j.get("payload"), ensure_ascii=False)):
                proxy += 1
    measurable = order_ok + order_bad
    return {
        "issue_target": len(issue_rows), "block_missing": no_block,
        "M9a_upper_with_depends": with_dep, "M9a_upper_pct_of_issue": pct(with_dep, len(issue_rows)),
        "M9a_upper_pct_of_all": pct(with_dep, len(rows)),
        "M9a_proxy_auto_deps": proxy,
        "M9c_order_ok": order_ok, "M9c_order_bad": order_bad, "M9c_unknown": order_unknown,
        "M9c_compliance_pct": pct(order_ok, measurable),
    }


def strata(disp, bodies):
    out = {
        "all": (disp, bodies),
        "excl_9t": ([d for d in disp if d["prj"] != EXCL_PRJ], [b for b in bodies if b["prj"] != EXCL_PRJ]),
        "excl_chief": ([d for d in disp if d["dispatcher"] != CHIEF], [b for b in bodies if b["owner"] != CHIEF]),
        "chief_only": ([d for d in disp if d["dispatcher"] == CHIEF], [b for b in bodies if b["owner"] == CHIEF]),
    }
    for role in sorted(set(d["role"] for d in disp) | set(b["role"] for b in bodies)):
        out["role:" + role] = ([d for d in disp if d["role"] == role], [b for b in bodies if b["role"] == role])
    for form in sorted(set(d["form"] for d in disp) | set(b["form"] for b in bodies)):
        out["form:" + form] = ([d for d in disp if d["form"] == form], [b for b in bodies if b["form"] == form])
    return out


# ── 표지 기반 측정 (Issue707 S4-c · Issue708 S4-d) ────────────────────────────────
#   위의 «상한·프록시» 값(graph·strata)과 **이름을 갈라** `marker` 아래에 따로 낸다. 표지는 P3 착지 뒤 행에만 있다.
#   P3 착지 시각 = prj3(또는 ~/.bin) 커밋 시각 — 근거 표시용 상수이고 측정 기간의 시작으로 쓴다(--p3-override 로 시험용 교체)
P3_LANDING = {
    "P3-a": (1793457200, "prj3#Issue1233 4b3b77fd — 몸체 원장 계약(정본 = 관리직 fbot_body open 행 · 워커 bot 행)"),
    "P3-b": (1793464669, "prj3#Issue1234 35ccbe75 — 관리직 회수 단위 = 몸체(정책 결정 문서 ef61634d 1793461421)"),
    "P3-c": (1793457221, "prj3#Issue1235 417827fb — payload.hop_reason(hierarchy·guard·redispatch·human)"),
    "P3-d": (1793459517, "prj3#Issue1236 e8bfaae3 — payload.graph_source·graph_preds·graph_edges(dispatch --from-graph)"),
    "P3-e": (1793499036, "~/.bin 58dd318 — 위임 로그 top-level auto_deps {auto_deps:true, for_issue}"),
}
OBSERVE_SECS = 86400        # M9b 관찰 상한 C (초안 24h — v2 부칙)
M10A_MIN_SNAPSHOTS = 10     # M10a 정기 스냅샷 최소 행(정보가 있는 행 = n>=1)
# 표본 부족 기준(초안 — v2 부칙). 이보다 작으면 값은 내되 판정 보류
MIN_N = {"M9a_issue_dispatch": 100, "M9b_events": 30, "M9c_dispatch": 30, "M10b_done": 100, "M10c_trees": 300, "M10d_chief_bodies": 300, "M10d_other_bodies": 1000}
# 고정 목표(fpm-competitive-benchmark.md «목표 수치 (고정)») — 바꾸지 않는다
TARGET = {"M9a_op_min": 11.0, "M10c_all_max": 5.0, "M10c_excl9t_max": 6.0, "M10d_chief_max": 7.0, "M10d_other_max": 1.5}


# v2 부칙 **초안**(측정 전 제안 — 벤치마크 문서에 고정되기 전까지 «초안» 표기). 근거는 보고서 «부칙 초안»
DRAFT = {"M9b_cross_min": 30.0, "M9c_driven_violation_max": 0.0, "M9c_all_violation_max": 27.1,
         "M10a_lenient_min": 90.0, "M10b_all_min": 70.0, "M10b_excl9t_min": 58.0, "M10b_external_max": 25.0}


def parse_p3_override(text):
    out = dict((k, v[0]) for k, v in P3_LANDING.items())
    for part in (text or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = int(v)
    return out


def verdict(value, n, min_n, kind, limit):
    """kind: 'max'(상한) | 'min'(하한). 표본이 min_n 보다 작으면 판정 보류."""
    if value is None or n < min_n:
        return "표본 부족 — 판정 보류 (n=%d < %d)" % (n, min_n)
    ok = value <= limit if kind == "max" else value >= limit
    return ("충족" if ok else ("초과 — 정책 조정 대상(기능 축소 아님)" if kind == "max" else "미달")) + " (%s %s %s)" % (value, "≤" if kind == "max" else "≥", limit)


def read_deleg(deleg_log):
    rows = []
    if deleg_log and os.path.isfile(deleg_log):
        for line in open(deleg_log, encoding="utf-8", errors="ignore"):
            try:
                j = json.loads(line)
            except ValueError:
                continue
            if isinstance(j, dict) and isinstance(j.get("created_at"), (int, float)):
                rows.append(j)
    return rows


def auto_deps_marks(deleg_rows, since, until):
    """표지가 찍힌 위임 행 → {for_issue: [ts…]} 와 distinct job id 집합. 한 job 이 running→done 으로 여러 행을 남기므로 id 로 접는다."""
    by_issue, jobs = {}, set()
    for j in deleg_rows:
        ad = j.get("auto_deps")
        if isinstance(ad, dict) and ad.get("auto_deps") and since <= j["created_at"] < until:
            jobs.add(j.get("id"))
            by_issue.setdefault(str(ad.get("for_issue") or ""), []).append(j["created_at"])
    return by_issue, jobs


def m9a_marker(disp, idx, deleg_rows, since, until, since_e):
    rows = [d for d in disp if since <= d["created_at"] < until and d["target"] == "issue"]
    driven = [d for d in rows if d.get("graph_source") == "issue-map"]
    with_dep = 0
    for d in rows:
        dp = idx.depends(d["prj"], d["issue"])
        if dp:
            with_dep += 1
    _, jobs = auto_deps_marks(deleg_rows, since_e, until)
    n = len(rows)
    return {
        "window": {"since": since, "until": until},
        "issue_target": n, "M9a_marker": len(driven), "M9a_marker_pct": pct(len(driven), n),
        "driven_without_edges": sum(1 for d in driven if not d.get("graph_edges")),
        "same_window_depends_upper": with_dep, "same_window_depends_upper_pct": pct(with_dep, n),
        "auto_deps_jobs": len(jobs), "auto_deps_since": since_e,
        "auto_deps_note": "위임 로그(선행 위임) 모집단 — 배분 원장 분자에 합산하지 않는다(모집단이 다르다)",
        "target_op_min_pct": TARGET["M9a_op_min"],
        "verdict": verdict(pct(len(driven), n), n, MIN_N["M9a_issue_dispatch"], "min", TARGET["M9a_op_min"]),
    }


def m9b_events(idx, disp, deleg_rows, since, until, window=OBSERVE_SECS):
    """M9b — 후행 이슈 «마지막 차단 해소» 사건 대비 관찰 상한(window) 안 표지 배분·위임 생성.
    사건 = 후행 이슈의 모든 선행이 커밋 시각으로 완료된 순간(최댓값). 일부 선행만 종결·선행 미완료(pending_blocker)·보류/취소 후행(hold)·
    완료 시각을 못 박는 선행(unknown_time: 블록 없음·날짜 정밀도)은 분모 밖. 사건이 since 이전이면 표지 기능 착지 전(pre_landing)이라
    구조적 0 — 기준선으로만 센다. 사건이 until-window 이후면 관찰 중(observing)."""
    marks, anyd = {}, {}
    for d in disp:
        if d["target"] == "issue":
            anyd.setdefault((d["prj"], d["issue"]), []).append(d["created_at"])
            if d.get("graph_source") == "issue-map":
                marks.setdefault((d["prj"], d["issue"]), []).append(d["created_at"])
    by_issue, _ = auto_deps_marks(deleg_rows, 0, until + 10 ** 9)
    cnt = {"excluded_hold": 0, "pending_blocker": 0, "unknown_time": 0, "unknown_time_postlanding": 0}
    events, baseline, observing = [], [], []
    for prj in idx.all_prjs():
        for issue in list(idx._load(prj).keys()):
            deps = idx.depends(prj, issue)
            if not deps:
                continue
            head = (idx.block(prj, issue) or [""])[0]
            sec = idx.section(prj, issue)
            if any(x in head or x in sec for x in ("⏸️", "🚫")):
                cnt["excluded_hold"] += 1
                continue
            state, tss, newest = "resolved", [], 0
            for (pp, pi) in deps:
                ts, prec = idx.done_ts(pp, pi)
                if prec == "open":
                    state = "pending_blocker"
                    break
                if ts is not None:
                    newest = max(newest, ts + (86400 if prec == "day" else 0))
                if ts is None or prec != "commit":
                    state = "unknown_time"
                else:
                    tss.append(ts)
            if state != "resolved":
                cnt[state] += 1
                if state == "unknown_time" and newest >= since:
                    cnt["unknown_time_postlanding"] += 1
                continue
            ev = max(tss)
            cross = any(str(dp) != str(prj) for dp, _ in deps)
            e = {"prj": str(prj), "issue": issue, "event_ts": ev, "cross": cross,
                 "recognized_dispatch": any(ev <= t <= ev + window for t in marks.get((str(prj), issue), [])),
                 "recognized_deleg": any(ev <= t <= ev + window for t in by_issue.get(issue, [])),
                 "any_dispatch": any(ev <= t <= ev + window for t in anyd.get((str(prj), issue), []))}
            if ev < since:
                if ev >= SPEC_SINCE and ev <= until - window:
                    baseline.append(e)       # 표지 기능 착지 전 — 자연 후행 착수율(표지 무관)을 부칙 목표의 천장으로 본다
                continue
            (observing if ev > until - window else events).append(e)

    def agg(sel):
        n = len(sel)
        rec = sum(1 for e in sel if e["recognized_dispatch"] or e["recognized_deleg"])
        recd = sum(1 for e in sel if e["recognized_dispatch"])
        return {"denominator": n, "recognized": rec, "recognized_dispatch_only": recd,
                "pct": pct(rec, n), "pct_dispatch_only": pct(recd, n)}
    out = {"window_secs": window, "events_since": since, "until": until}
    out.update(cnt)
    out["all"] = agg(events)
    out["cross"] = agg([e for e in events if e["cross"]])
    # 관찰 중 — 24h 가 아직 안 찼다. 분모에 넣지 않고 현재까지의 인정만 참고로 낸다
    out["observing"] = dict(agg(observing), cross=sum(1 for e in observing if e["cross"]), note="관찰 상한 미경과 — 분모 밖(참고)")
    nat = lambda sel: {"denominator": len(sel), "any_dispatch_24h": sum(1 for e in sel if e["any_dispatch"]),
                       "pct": pct(sum(1 for e in sel if e["any_dispatch"]), len(sel))}
    out["pre_landing_baseline"] = {"note": "P3-d 착지 전(2026-10 이후) 사건 — 표지가 있을 수 없어 인정 0 은 구조적. any_dispatch_24h = 표지 무관 후행 배분 비율(자연 착수율)",
                                   "all": nat(baseline), "cross": nat([e for e in baseline if e["cross"]])}
    out["verdict"] = "[초안 ≥%s%%] " % DRAFT["M9b_cross_min"] + verdict(out["cross"]["pct"], out["cross"]["denominator"], MIN_N["M9b_events"], "min", DRAFT["M9b_cross_min"])
    out["events"] = sorted(events + observing, key=lambda e: e["event_ts"])[:200]
    return out


def tree_stats(rows):
    """트리 단위 M10c + 사유 분해. guard 홉을 뺀 «보정 6+» 를 함께 낸다 — 사유 미분류·hierarchy·redispatch·human 은 Bot 비용으로 셈."""
    trees = {}
    for d in rows:
        trees.setdefault(d["root"], []).append(d)
    n = len(trees)
    six = six_adj = 0
    dist = {"1": 0, "2": 0, "3-5": 0, "6+": 0}
    hop = {}
    for members in trees.values():
        size = len(members)
        guard = sum(1 for m in members if m["root"] != m["id"] and m.get("hop_reason") == "guard")
        dist["1" if size == 1 else "2" if size == 2 else "3-5" if size <= 5 else "6+"] += 1
        six += size >= 6
        six_adj += (size - guard) >= 6
        for m in members:
            if m["root"] != m["id"]:
                k = m.get("hop_reason") or "(미분류)"
                hop[k] = hop.get(k, 0) + 1
    child = sum(hop.values())
    return {"trees": n, "dispatch": len(rows), "per_tree": round(len(rows) / n, 2) if n else None,
            "tree_dist": dist, "trees_6plus": six, "trees_6plus_pct": pct(six, n),
            "trees_6plus_excl_guard": six_adj, "trees_6plus_excl_guard_pct": pct(six_adj, n),
            "child_hops": child, "hop_reason": hop,
            "unclassified_hops": hop.get("(미분류)", 0), "unclassified_pct": pct(hop.get("(미분류)", 0), child)}


def m10c_marker(disp, since):
    """P3-c 이후 **새로 시작한 트리**(루트가 since 이후) — 하위 배분은 그 뒤에 더 붙을 수 있다(젊은 트리)."""
    by_id = {d["id"]: d for d in disp}
    keep = []
    first = {}
    for d in disp:
        r = by_id.get(d["root"])
        rts = r["created_at"] if r else None
        first[d["root"]] = min(first.get(d["root"], d["created_at"]), d["created_at"])
        d["_rts"] = rts if rts is not None else None
    for d in disp:
        rts = d["_rts"] if d["_rts"] is not None else first[d["root"]]
        if rts >= since:
            keep.append(d)
    out = {"since": since, "all": tree_stats(keep), "excl_9t": tree_stats([d for d in keep if d["prj"] != EXCL_PRJ])}
    out["all"]["verdict"] = verdict(out["all"]["trees_6plus_pct"], out["all"]["trees"], MIN_N["M10c_trees"], "max", TARGET["M10c_all_max"])
    out["excl_9t"]["verdict"] = verdict(out["excl_9t"]["trees_6plus_pct"], out["excl_9t"]["trees"], MIN_N["M10c_trees"], "max", TARGET["M10c_excl9t_max"])
    out["all"]["verdict_excl_guard"] = verdict(out["all"]["trees_6plus_excl_guard_pct"], out["all"]["trees"], MIN_N["M10c_trees"], "max", TARGET["M10c_all_max"])
    out["note"] = "사유 미분류는 Bot 비용으로 센다(보수적). 보정값은 guard 홉(Harness 결함)만 뺀다 — redispatch·human 은 빼지 않는다"
    return out


def m10d_marker(bodies, since):
    sub = [b for b in bodies if b["created_at"] >= since]
    chief = [b for b in sub if b["owner"] == CHIEF]
    other = [b for b in sub if b["owner"] != CHIEF]
    out = {"since": since}
    for name, rows, key, lim in (("chief", chief, "M10d_chief_bodies", TARGET["M10d_chief_max"]),
                                 ("others", other, "M10d_other_bodies", TARGET["M10d_other_max"])):
        s = body_stats(rows)
        s["closed"] = sum(1 for b in rows if b["reason"])
        s["forced_of_closed_pct"] = pct(s["forced"], s["closed"])
        s["verdict"] = verdict(s["forced_pct"], s["bodies"], MIN_N[key], "max", lim)
        out[name] = s
    return out


# ── M10a — 정본 원장 ↔ 실세션 스냅샷 (P3-a: 정본 = 관리직 fbot_body open 행 · 워커 bot 행) ──────────────────────
CANON_SQL = """
SELECT b.bot_id AS bot_id, b.role AS role, b.session_id AS sid, 'bot' AS src, b.tmux_target AS pane
  FROM bot b
 WHERE b.state != 'checkout'
   AND NOT EXISTS (SELECT 1 FROM job j WHERE j.kind = 'fbot_body' AND j.owner = b.bot_id AND j.status = 'open')
UNION ALL
SELECT j.owner, b.role, json_extract(j.payload, '$.session_id'), 'fbot_body', json_extract(j.payload, '$.pane')
  FROM job j JOIN bot b ON b.bot_id = j.owner
 WHERE j.kind = 'fbot_body' AND j.status = 'open'
"""


def tmux_panes():
    try:
        r = subprocess.run(["tmux", "list-panes", "-a", "-F", "#{session_name}:#{window_name}.#{pane_index}"],
                           capture_output=True, text=True, timeout=5)
        return set(r.stdout.split()) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def ps_text():
    try:
        r = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, timeout=10)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def transcript_age(projects_dir, sid, now):
    import glob
    best = None
    for f in glob.glob(os.path.join(projects_dir, "*", sid + ".jsonl")):
        try:
            age = now - os.path.getmtime(f)
        except OSError:
            continue
        best = age if best is None else min(best, age)
    return best


def snapshot(db, a, now):
    """정본 몸체 집합 1회 ↔ 실세션 증거 대조. 실세션 증거 우선순위:
      ① SessionEnd 기록(fbot_session.end_reason) 있음 → 원장은 낡음(mismatch_ended)
      ② 프로세스 인자에 session id(ps) · ③ 몸체가 가리키는 tmux pane 생존 · ④ transcript 가 live_secs 안에 갱신 → match_strong
      ⑤ 증거 없으나 transcript 가 idle_secs 안 → idle_unverified(수신대기 유휴는 transcript 를 안 쓴다 — 엄격 일치율에서는 불일치로, 관대 일치율에서는 일치로)
      ⑥ 그 외 → mismatch_no_evidence"""
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    con.row_factory = sqlite3.Row
    canon = [dict(r) for r in con.execute(CANON_SQL)]
    excl_bots = set(a.exclude_bot or [])
    if os.environ.get("FBOT_ID"):
        excl_bots.add(os.environ["FBOT_ID"])
    excl_sess = set(a.exclude_session or [])
    ps = None if a.no_ps else ps_text()
    panes = None if a.no_tmux else tmux_panes()
    pdir = a.claude_projects_dir or os.path.expanduser("~/.claude/projects")
    rows, excluded = [], 0
    for c in canon:
        if c["bot_id"] in excl_bots or (c["sid"] and c["sid"] in excl_sess):
            excluded += 1
            continue
        sid = c["sid"] or ""
        ended = bool(sid) and con.execute(
            "SELECT 1 FROM job WHERE kind='fbot_session' AND json_extract(payload,'$.session_id')=? "
            "AND json_extract(payload,'$.end_reason') IS NOT NULL LIMIT 1", (sid,)).fetchone() is not None
        age = transcript_age(pdir, sid, now) if sid else None
        ev = None
        if ended:
            v = "mismatch_ended"
        elif sid and ps and sid in ps:
            v, ev = "match_strong", "process"
        elif c["pane"] and panes is not None and c["pane"] in panes:
            v, ev = "match_strong", "tmux-pane"
        elif age is not None and age <= a.live_secs:
            v, ev = "match_strong", "transcript-fresh"
        elif age is not None and age <= a.idle_secs:
            v, ev = "idle_unverified", "transcript-idle"
        else:
            v = "mismatch_no_evidence"
        rows.append({"bot_id": c["bot_id"], "role": c["role"], "src": c["src"], "sid": sid, "verdict": v, "evidence": ev,
                     "transcript_age_secs": None if age is None else int(age)})
    con.close()
    k = lambda name: sum(1 for r in rows if r["verdict"] == name)
    return {"kind": "m10a_snapshot", "ts": int(now),
            "ts_kst": dt.datetime.fromtimestamp(now, KST).strftime("%Y-%m-%d %H:%M:%S"),
            "n": len(rows), "excluded": excluded, "match_strong": k("match_strong"), "idle_unverified": k("idle_unverified"),
            "mismatch_ended": k("mismatch_ended"), "mismatch_no_evidence": k("mismatch_no_evidence"),
            "probes": {"ps": ps is not None, "tmux": panes is not None, "live_secs": a.live_secs, "idle_secs": a.idle_secs},
            "bodies": rows}


def m10a_aggregate(path):
    rows = []
    if path and os.path.isfile(path):
        for line in open(path, encoding="utf-8", errors="ignore"):
            try:
                j = json.loads(line)
            except ValueError:
                continue
            if isinstance(j, dict) and j.get("kind") == "m10a_snapshot":
                rows.append(j)
    info = [r for r in rows if r.get("n", 0) >= 1]
    n = sum(r["n"] for r in info)
    strong = sum(r["match_strong"] for r in info)
    idle = sum(r["idle_unverified"] for r in info)
    ok = len(info) >= M10A_MIN_SNAPSHOTS
    return {"snapshot_file": path, "snapshots": len(rows), "snapshots_with_bodies": len(info), "min_snapshots": M10A_MIN_SNAPSHOTS,
            "sufficient": ok, "bodies": n, "match_strong": strong, "idle_unverified": idle,
            "mismatch_ended": sum(r["mismatch_ended"] for r in info), "mismatch_no_evidence": sum(r["mismatch_no_evidence"] for r in info),
            "strict_pct": pct(strong, n), "lenient_pct": pct(strong + idle, n),
            "verdict": ("[초안 lenient ≥%s%%] " % DRAFT["M10a_lenient_min"] + verdict(pct(strong + idle, n), n, 1, "min", DRAFT["M10a_lenient_min"])
                        + " · strict %s%%" % pct(strong, n)) if ok
            else "표본 부족 — 판정 보류 (정보 있는 스냅샷 %d행 < %d)" % (len(info), M10A_MIN_SNAPSHOTS)}


def m9c_marker(disp, idx, since, until):
    """표지 배분의 의존 순서 위반(구조적으로 0 이어야 한다 — --from-graph 는 착수 불가를 거부) ↔ 같은 기간 전체 이슈 배분."""
    sub = [d for d in disp if since <= d["created_at"] < until]
    drv = graph_stats([d for d in sub if d.get("graph_source") == "issue-map"], idx, None, since, until)
    allr = graph_stats(sub, idx, None, since, until)

    def viol(g):
        m = g["M9c_order_ok"] + g["M9c_order_bad"]
        return {"ok": g["M9c_order_ok"], "bad": g["M9c_order_bad"], "unknown": g["M9c_unknown"], "measurable": m,
                "violation_pct": pct(g["M9c_order_bad"], m), "compliance_pct": g["M9c_compliance_pct"]}
    out = {"since": since, "graph_driven": viol(drv), "all_issue": viol(allr)}
    out["verdict_driven"] = "[초안 위반 ≤%s%%] " % DRAFT["M9c_driven_violation_max"] + verdict(out["graph_driven"]["violation_pct"], out["graph_driven"]["measurable"], MIN_N["M9c_dispatch"], "max", DRAFT["M9c_driven_violation_max"])
    out["verdict_all"] = "[초안 위반 ≤%s%%] " % DRAFT["M9c_all_violation_max"] + verdict(out["all_issue"]["violation_pct"], out["all_issue"]["measurable"], MIN_N["M9c_dispatch"], "max", DRAFT["M9c_all_violation_max"])
    return out


def m10b_marker(post_a, since):
    a, b = dispatch_stats(post_a), dispatch_stats([d for d in post_a if d["prj"] != EXCL_PRJ])
    out = {"since": since, "all": a, "excl_9t": b}
    out["verdict_all"] = "[초안 ≥%s%%] " % DRAFT["M10b_all_min"] + verdict(a["M10b_pct"], a["done"], MIN_N["M10b_done"], "min", DRAFT["M10b_all_min"])
    out["verdict_excl_9t"] = "[초안 ≥%s%%] " % DRAFT["M10b_excl9t_min"] + verdict(b["M10b_pct"], b["done"], MIN_N["M10b_done"], "min", DRAFT["M10b_excl9t_min"])
    out["verdict_external"] = "[초안 사후확인 ≤%s%%] " % DRAFT["M10b_external_max"] + verdict(a["completed_external_pct"], a["done"], MIN_N["M10b_done"], "max", DRAFT["M10b_external_max"])
    return out


def marker_section(disp, bodies, idx, deleg_rows, p3, until, snap_file):
    since_c, since_d = p3["P3-c"], p3["P3-d"]
    seen = {}
    for d in disp:
        if d.get("hop_reason"):
            seen["P3-c"] = min(seen.get("P3-c", d["created_at"]), d["created_at"])
        if d.get("graph_source"):
            seen["P3-d"] = min(seen.get("P3-d", d["created_at"]), d["created_at"])
    landing = {k: {"ts": p3[k], "kst": dt.datetime.fromtimestamp(p3[k], KST).strftime("%Y-%m-%d %H:%M:%S"),
                   "ref": P3_LANDING[k][1], "first_seen_in_ledger": seen.get(k)} for k in P3_LANDING}
    post_a = [d for d in disp if d["created_at"] >= p3["P3-a"]]
    return {
        "landing": landing,
        "M9a": m9a_marker(disp, idx, deleg_rows, since_d, until, p3["P3-e"]),
        "M9b": m9b_events(idx, disp, deleg_rows, since_d, until),
        "M9c": m9c_marker(disp, idx, since_d, until),
        "M10b": m10b_marker(post_a, p3["P3-a"]),
        "M10c": m10c_marker(disp, since_c),
        "M10d": m10d_marker(bodies, p3["P3-b"]),
        "M10a": m10a_aggregate(snap_file),
        "notes": ["marker = 표지 기반 값, graph/strata = 읽기 전용 상한·프록시 — 서로 합산하지 않는다",
                  "표지 기간 = P3 착지 커밋 시각 이후. 착지 직후라 표본이 작으면 verdict 는 «표본 부족»",
                  "M9a 분모 = 이슈번호 대상 배분(엄격 분류) · 분자 = payload.graph_source=='issue-map'",
                  "M9b 사건 = 모든 선행이 커밋 시각으로 완료된 후행(보류·취소 후행 제외, 일부 선행 종결 제외). 인정 = 해소 후 24h 안 표지 배분 또는 auto_deps 위임 행(위임은 prj 를 알 수 없어 이슈 번호만 대조 — recognized_dispatch_only 를 함께 본다)"],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=default_db())
    ap.add_argument("--since", type=int, default=SPEC_SINCE)
    ap.add_argument("--until", default=str(SPEC_UNTIL), help="epoch 또는 now")
    ap.add_argument("--deleg-log", default=os.path.expanduser("~/_git/___common/data/aoa/deleg/log.jsonl"))
    ap.add_argument("--out", help="결과 JSON 경로")
    ap.add_argument("--print-only", action="store_true")
    # 표지 기반 확장 (Issue707·Issue708)
    ap.add_argument("--projects-dir", default=None, help="prj 번호 → 경로 파일 디렉토리(기본 <repo>/projects). worktree 에서 돌릴 땐 본 저장소 projects 를 가리킨다")
    ap.add_argument("--p3-override", default="", help="시험용 P3 착지 시각 교체: P3-c=0,P3-d=0 …")
    ap.add_argument("--snapshot", action="store_true", help="M10a 스냅샷 1회(정본 몸체 ↔ 실세션) → --snapshot-file 에 1행 append 후 종료")
    ap.add_argument("--snapshot-file", default=os.path.join(REPO, "_doc_work", "metrics", "s0g", "m10a_snapshots.jsonl"))
    ap.add_argument("--exclude-bot", action="append", help="스냅샷 표본에서 뺄 bot_id(측정 주체) — 반복 가능, 환경변수 FBOT_ID 도 뺀다")
    ap.add_argument("--exclude-session", action="append", help="스냅샷 표본에서 뺄 session_id")
    ap.add_argument("--claude-projects-dir", default=None, help="transcript 위치(기본 ~/.claude/projects)")
    ap.add_argument("--no-ps", action="store_true", help="프로세스 인자 검색 생략")
    ap.add_argument("--no-tmux", action="store_true", help="tmux pane 생존 검사 생략")
    ap.add_argument("--live-secs", type=int, default=1800, help="transcript 신선도 기준(초) — 이 안이면 match_strong")
    ap.add_argument("--idle-secs", type=int, default=7200, help="수신대기 유휴 유예(초) — idle_ttl_secs 와 같은 값")
    a = ap.parse_args()
    if a.snapshot:
        if not os.path.isfile(a.db):
            print("원장 없음: %s" % a.db, file=sys.stderr)
            return 2
        row = snapshot(a.db, a, time.time())
        os.makedirs(os.path.dirname(a.snapshot_file), exist_ok=True)
        with open(a.snapshot_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print("M10a 스냅샷 %s · 정본 몸체 n=%d(제외 %d) · 일치 %d · 유휴미확인 %d · 종료불일치 %d · 무증거 %d → %s" % (
            row["ts_kst"], row["n"], row["excluded"], row["match_strong"], row["idle_unverified"],
            row["mismatch_ended"], row["mismatch_no_evidence"], a.snapshot_file))
        return 0
    until = int(time.time()) if a.until == "now" else int(a.until)
    if not os.path.isfile(a.db):
        print("원장 없음: %s" % a.db, file=sys.stderr)
        return 2
    bots, disp, bodies, sess = load(a.db, a.since, until)
    bodies = [enrich_body(b, bots) for b in bodies]
    body_form = {b["session_id"]: b["form"] for b in bodies if b.get("session_id")}
    disp = [enrich_dispatch(d, bots, sess, body_form) for d in disp]
    idx = IssueIndex(REPO, a.projects_dir)
    layers = {}
    for name, (ds, bs) in strata(disp, bodies).items():
        layers[name] = {"dispatch": dispatch_stats(ds), "body": body_stats(bs)}
    measured_at = int(time.time())
    res = {
        "spec": "Req8 plan 1-5-0 (Issue683)",
        "window": {"since": a.since, "until": until, "fixed_baseline": until == SPEC_UNTIL},
        "measured_at": measured_at,
        "measured_at_kst": dt.datetime.fromtimestamp(measured_at, dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S"),
        "graph": graph_stats(disp, idx, a.deleg_log, a.since, until),
        "strata": layers,
        "notes": [
            "M9a 는 현재 Issue.md 기준 상한 — 확정 표지는 prj3#Issue1236(P3-d)·#Issue1237(P3-e) 착지 뒤",
            "hop_reason 은 prj3#Issue1235(417827fb) 이후 행에만 있다 — 그 이전 하위 배분은 (미분류) = Bot 비용으로 셈",
            "M9c: 선행이 지금도 미완료 → bad · 커밋 시각 > 배분 → bad · 블록 미발견·완료 시각 없음·같은 날 해결 → unknown",
            "블록 미발견: prj3 는 2026-10-18 a14f3fec 로 완료 이슈를 Issue.md 에서 걷어내(로컬 Issue.old.md, 현재 부재) 선행·후행 블록을 못 찾는 행이 많다",
            "형태(form) 층 — 배분은 실행 몸체의 form(관리직: fbot_session.session_id ⨝ fbot_body · 워커: 현재 bot.form, 이력 아님), 흔적 없으면 none · form 미기재 = fpm-do 스폰(p)",
        ],
    }
    p3 = parse_p3_override(a.p3_override)
    res["marker"] = marker_section(disp, bodies, idx, read_deleg(a.deleg_log), p3, until, a.snapshot_file)
    L = layers
    print("기간 %s ~ %s (고정 기준선=%s) · 측정 %s" % (a.since, until, res["window"]["fixed_baseline"], res["measured_at_kst"]))
    print("%-22s %8s %10s %12s %10s %14s %16s" % ("층", "배분", "done", "M10b(%)", "사후확인%", "트리·트리당", "6+홉(%)·최대"))
    for name in ("all", "excl_9t", "excl_chief", "chief_only"):
        s = L[name]["dispatch"]
        print("%-22s %8d %10d %12s %10s %14s %16s" % (name, s["dispatch"], s["done"],
              "%d(%s)" % (s["M10b_body_and_evidence"], s["M10b_pct"]), s["completed_external_pct"],
              "%d·%s" % (s["trees"], s["per_tree"]), "%d(%s)·%d" % (s["trees_6plus"], s["trees_6plus_pct"], s["tree_max"])))
    print("몸체·강제퇴근: 전체 %(bodies)d·%(forced)d(%(forced_pct)s%%)" % L["all"]["body"],
          "| 총괄 %(bodies)d·%(forced)d(%(forced_pct)s%%)" % L["chief_only"]["body"],
          "| 총괄 제외 %(bodies)d·%(forced)d(%(forced_pct)s%%)" % L["excl_chief"]["body"])
    g = res["graph"]
    print("M9a 상한: 이슈대상 %(issue_target)d 중 depends %(M9a_upper_with_depends)d (%(M9a_upper_pct_of_issue)s%% · 전체 %(M9a_upper_pct_of_all)s%%) · 프록시 %(M9a_proxy_auto_deps)d · 블록 미발견 %(block_missing)d" % g)
    print("M9c 준수: ok %(M9c_order_ok)d · bad %(M9c_order_bad)d · unknown %(M9c_unknown)d → %(M9c_compliance_pct)s%%" % g)
    print("hop_reason(전체):", L["all"]["dispatch"]["hop_reason"])
    for k in sorted(L):
        if k.startswith("form:") or (k.startswith("role:") and L[k]["dispatch"]["dispatch"] >= 100):
            s, b = L[k]["dispatch"], L[k]["body"]
            print("  %-26s 배분 %5d · M10b %s%% · 트리당 %s · 몸체 %5d · 강제 %s%%" % (
                k, s["dispatch"], s["M10b_pct"], s["per_tree"], b["bodies"], b["forced_pct"]))
    mk = res["marker"]
    print("── 표지 기반(marker) — P3 착지 이후, 상한·프록시와 별개 ──")
    for k, v in mk["landing"].items():
        print("  %s 착지 %s · 원장 첫 표지 %s · %s" % (k, v["kst"], v["first_seen_in_ledger"], v["ref"]))
    m = mk["M9a"]
    print("M9a 표지: 이슈대상 %(issue_target)d 중 그래프 구동 %(M9a_marker)d (%(M9a_marker_pct)s%%) · 같은 기간 depends 상한 %(same_window_depends_upper)d · auto_deps 위임 job %(auto_deps_jobs)d → %(verdict)s" % m)
    m = mk["M9b"]
    print("M9b: 사건 전체 %d 중 인정 %d (%s%%) · 교차 %d 중 인정 %d (%s%%) · 관찰중 %d(교차 %d·현재 인정 %d) · 제외 hold %d·선행미완 %d·시각불명 %d(착지후 %d) → %s" % (
        m["all"]["denominator"], m["all"]["recognized"], m["all"]["pct"], m["cross"]["denominator"], m["cross"]["recognized"], m["cross"]["pct"],
        m["observing"]["denominator"], m["observing"]["cross"], m["observing"]["recognized"],
        m["excluded_hold"], m["pending_blocker"], m["unknown_time"], m["unknown_time_postlanding"], m["verdict"]))
    b = m["pre_landing_baseline"]
    print("   착지 전 기준선(10월~): 사건 %d(교차 %d) · 표지 무관 24h 안 후행 배분 %s%%(교차 %s%%) — 표지 인정은 구조적 0" % (
        b["all"]["denominator"], b["cross"]["denominator"], b["all"]["pct"], b["cross"]["pct"]))
    m = mk["M10c"]
    print("M10c 표지(P3-c 이후 새 트리): 전체 트리 %(trees)d · 6+ %(trees_6plus)d(%(trees_6plus_pct)s%%) · guard 제외 %(trees_6plus_excl_guard)d · 하위 %(child_hops)d 중 미분류 %(unclassified_hops)d · 사유 %(hop_reason)s → %(verdict)s" % m["all"])
    print("M10c 표지 9t 제외: 트리 %(trees)d · 6+ %(trees_6plus)d(%(trees_6plus_pct)s%%) → %(verdict)s" % m["excl_9t"])
    m = mk["M10d"]
    print("M10d 표지(P3-b 이후): 총괄 몸체 %(bodies)d·강제 %(forced)d(%(forced_pct)s%%) → %(verdict)s" % m["chief"])
    print("                      그 외 몸체 %(bodies)d·강제 %(forced)d(%(forced_pct)s%%) → %(verdict)s" % m["others"])
    m = mk["M10b"]["all"]
    print("M10b 표지(P3-a 이후): 완료 %(done)d 중 몸체∧증적 %(M10b_body_and_evidence)d (%(M10b_pct)s%%) · 사후확인 %(completed_external_pct)s%% → " % m + mk["M10b"]["verdict_all"])
    m = mk["M9c"]
    print(
          "M9c 표지(P3-d 이후): 표지 배분 위반 %d/%d → %s | 전체 이슈 배분 위반 %s%%(ok %d·bad %d·unknown %d) → %s" % (
              m["graph_driven"]["bad"], m["graph_driven"]["measurable"], m["verdict_driven"], m["all_issue"]["violation_pct"],
              m["all_issue"]["ok"], m["all_issue"]["bad"], m["all_issue"]["unknown"], m["verdict_all"]))
    m = mk["M10a"]
    print("M10a: 스냅샷 %(snapshots)d행(정보 있는 행 %(snapshots_with_bodies)d) · 몸체 %(bodies)d · strict %(strict_pct)s%% · lenient %(lenient_pct)s%% → %(verdict)s" % m)
    if not a.print_only:
        out = a.out or os.path.join(REPO, "_doc_work", "metrics", "s0g",
                                    "%s_until-%d.json" % (dt.datetime.now().strftime("%Y.%m.%d_%H%M%S"), until))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
        print("결과:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
