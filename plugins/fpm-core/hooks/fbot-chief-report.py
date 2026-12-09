#!/usr/bin/env python3
"""fbot-chief-report.py — 총괄핀봇 보고 파이프라인 (Issue436_3 s6 보고 계열).

계약: ~/.claude/_doc_arch/fbot-arch.md §조직(총괄핀봇 — daily report·온디맨드 현황) ·
      §hub 주입(보고 폴백 사다리 3단, 각 단 전환 fail-loud) ·
      §범용 배포 요건(Discord/openclaw = 옵션 플러그 · 외부 발신은 sanitize 계열 필터 경유) ·
      §Discord 발신 경로 확정행(2026-08-25 실측) · §작업 기록(F4 — 봇 전용 대장 금지).
      계약은 참조만 하며 여기서 재결정하지 않는다.

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

서브커맨드
  daily [--dry-run] [--target ID] [--cwd DIR] [--no-record]
      일일 보고 조립·발신. ① 재료 수집(registry.db 봇 현황·상태별 수·채용/배분 원장 +
      aoa-mq digest + job 원장 요약) ② sanitize 필터 ③ 폴백 사다리 발신
      ④ 총괄핀봇 **개체**(대장 role=chief) 귀속 job 기록(kind=fbot_report) — Issue528
  now   [--dry-run] [--target ID] [--cwd DIR] [--no-record]
      온디맨드 현황 스냅샷. daily 보다 간략 — 지금 상태만(원장 breakdown·큐 상세 없음)

폴백 사다리 3단 (계약)
  ① Discord(openclaw message send --channel discord --account clawm4)
  ② hub 렌더 — `<cwd>/_doc_work/htm/` 에 파일 생성. **hub OFF·수면 중이면 건너뜀**
  ③ 파일 보고 단독 — ~/.claude/data/fbot/reports/YYYY-MM-DD.md (최후 단, 항상 성립)
  각 단 전환은 fail-loud: stderr 1줄 + router.log(JSONL) + 폴백 보고문 안 "폴백 사유" 절.
  무음 스킵 금지 — openclaw 부재·gateway 미기동·발신 실패 전부 사유를 남기고 내려간다.

sanitize 가드 (새 외부 출구 — Discord)
  3단 + 발신 직전 assert.
    A. 이슈 제목 축약 — `Issue<N>: <제목 전문>` → `Issue<N>(요약…)` (비공개 정보 유출 차단)
    B. 리터럴 치환 — prj1 `scripts/fpm-sanitize.sh` **호출**(재구현 아님). publishable-policy.yml
       의 sanitize[] 쌍(개인 경로·계정·호스트·사설 프로젝트명)을 그대로 적용. 부재 시 경고 후 C 만.
    C. 구조 패턴 — `/Users/<user>`→`$HOME` · 이메일 · 토큰(sk-/ghp_/xox)·32자+ hex → 치환
    D. **발신 직전 assert** — 위 패턴 잔존 검사. 1건이라도 걸리면 발신 중단(fail-loud, exit 3).
       assert 는 sanitize 안이 아니라 **발신 경계**에 있다 — 필터를 우회해 들어온 텍스트도 막는다.

테스트 훅 (검증 전용 — 운영 경로 아님)
  FBOT_REPORT_TEST_MATERIAL : sanitize **전**에 본문에 덧붙임 → 필터가 지우는지 확인용
  FBOT_REPORT_TEST_INJECT   : sanitize **후**에 덧붙임 → 발신 직전 assert 가 막는지 확인용
  FBOT_REPORT_OPENCLAW      : openclaw 실행 파일 경로 강제(빈 값 = 부재로 취급, 폴백 시험)

설계 원칙 (fbot-state.py·fbot-lead.py·fbot-manual-review.py 승계)
  * 표준 라이브러리만 사용(무의존). policy.yml 은 평탄 키라 정규식으로 읽는다.
  * 판정 단일 지점 재사용 — hub on/off = hooks/hub-scope.sh `hub_effective`,
    수면 = hooks/sleep-state.sh `sleep_is_active`, 리터럴 치환 = prj1 fpm-sanitize.sh.
    어느 것도 여기서 재구현하지 않는다.
  * aoa-mq digest 는 **큐 사본 샌드박스**에서 호출한다(AOA_MQ_DIR) — 타 repo 산출물
    (Aoa-mq-list.md) 을 건드리지 않으면서 생성기 포맷을 그대로 쓴다.
  * 실발신은 외부 노출이다 — `--dry-run` 은 openclaw `--dry-run` 으로 그대로 전달된다.
"""

import argparse
import glob
import importlib.util
import json
import urllib.request
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime

# ── 경로 ─────────────────────────────────────────────────────────────────────

HOME = os.path.expanduser("~")
# 경로 계약 (Issue450) — env 가 정식 설정. 미설정 시 제품 중립 기본(prj5 미클론 머신 대응).
# prj3#Issue1198 — 판정은 hooks/lib/fbot-aoa-dir.py 한 곳(Issue1187). 여기 AOA_DIR 은 검증 없는 «후보»(policy.yml같은 폴더의 다른 파일용 — mq 큐는 해당 없음, Issue1210 lib/aoa-mq-dir.py)이고
#   원장을 여는 `connect()` 가 `guard_registry_path` 로 스텁·env 누락을 막는다.
_asp = importlib.util.spec_from_file_location(
    "fbot_aoa_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-aoa-dir.py"))
_AOA = importlib.util.module_from_spec(_asp)
_asp.loader.exec_module(_AOA)
AOA_DIR = _AOA.candidate_dir()
REGISTRY_DB = os.path.join(AOA_DIR, "registry.db")
# prj3#Issue626 — 정책 수치 정본은 prj3. 데이터는 prj5 유지라 경로가 갈린다.
#   aoa_dir 우선(테스트 픽스처 존중) → 없으면 prj3.
POLICY_YML = os.path.join(AOA_DIR, "policy.yml")
if not os.path.exists(POLICY_YML):
    # ⓒ prj3#Issue696 — prj3 policy.yml 도 없으면 배포 기본값 policy_org.yml
    for _name in ("policy.yml", "policy_org.yml"):
        _P3 = os.path.join(HOME, ".claude", "data", "aoa", _name)
        if os.path.exists(_P3):
            POLICY_YML = _P3
            break
# prj3#Issue1210 — aoa-mq 큐 경로는 서버 계약(`AOA_MQ_DIR` or `~/.claude/data/aoa/mq`) 한 곳(hooks/lib/aoa-mq-dir.py).
#   registry.db 폴더(candidate_dir)에서 파생하지 않는다 — Issue1198 회귀(--same-mq 항상 거부)
_msp = importlib.util.spec_from_file_location("aoa_mq_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "aoa-mq-dir.py"))
_MQD = importlib.util.module_from_spec(_msp)
_msp.loader.exec_module(_MQD)
MQ_DIR = _MQD.mq_dir()
_bsp = importlib.util.spec_from_file_location("bash_resolve", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "bash-resolve.py"))
_BASH = importlib.util.module_from_spec(_bsp)   # .sh 호출 argv 단일 지점 — Windows 는 shebang 미해석 (prj3#Issue1225)
_bsp.loader.exec_module(_BASH)
MQ_DIGEST_SH = os.path.join(HOME, ".claude", "mcp", "aoa-mq", "aoa-mq-digest.sh")
FPM_SANITIZE_SH = os.path.join(HOME, "_git", "___pm", "scripts", "fpm-sanitize.sh")
HUB_SCOPE_SH = os.path.join(HOME, ".claude", "hooks", "hub-scope.sh")
SLEEP_STATE_SH = os.path.join(HOME, ".claude", "hooks", "sleep-state.sh")

REPORT_DIR = os.environ.get("FBOT_REPORT_DIR") or os.path.join(HOME, ".claude", "data", "fbot", "reports")
ROUTER_LOG = os.path.join(REPORT_DIR, "router.log")
FALLBACK_HTM_DIR = os.path.join(HOME, ".claude", "_doc_work", "htm")

# ── 상수 (계약 고정값) ────────────────────────────────────────────────────────

EXEC_ROLE = "chief"              # 기록 귀속 주체의 **직능**. 개체 id 는 대장에서 해소한다 (Issue528)
JOB_KIND = "fbot_report"        # registry.job 보고 기록 kind
JOB_STORE = "fbot"
DISCORD_CHANNEL = "discord"
DISCORD_ACCOUNT = "clawm4"      # 계약 §Discord 발신 경로 확정행(2026-08-25 실측)
POLICY_TARGET_KEY = "fbot_report_discord_target"

ISSUE_SUMMARY_LEN = 24          # 이슈 제목 축약 길이 — 번호 + 한 줄 요약만 내보낸다
ISSUE_LABEL_LEN = 40            # daily «완료» 절 식별자 축약 — topic 배분은 문장 전체가 식별자다 (prj3#Issue750)
JOB_RECENT_SECS = 24 * 3600     # job 원장 요약 창

ROLE_KO = {
    "chief": "총괄", "hr": "인사", "lead": "팀장", "design": "설계",
    "planner": "기획", "qa": "QA", "research": "조사",
}
STATE_KO = {
    "checkin": "출근중", "working": "작업중", "waiting_input": "수신대기",
    "waiting_child": "완료대기", "checkout": "퇴근",
}
STATE_BADGE = {
    "checkin": "🔵", "working": "🟢", "waiting_input": "🟡",
    "waiting_child": "🟡", "checkout": "⚪",
}
ACTIVE_STATES = ("checkin", "working", "waiting_input", "waiting_child")


class FbotError(Exception):
    """fail-loud — 인프라·입력 오류. stderr + exit 2."""


class SanitizeError(Exception):
    """발신 직전 assert 실패 — 발신 중단. stderr + exit 3."""


# ── sanitize ─────────────────────────────────────────────────────────────────

# A. 이슈 제목 축약: `Issue436_3: 제목 전문…` → `Issue436_3(제목 전문… 앞 24자)`
ISSUE_TITLE_RE = re.compile(r"(Issue\d+(?:_\d+)*)\s*[::]\s*([^\n|]+)")

# C. 구조 패턴 (치환) — 순서 고정. 경로가 먼저여야 경로 안 이메일 오탐이 없다.
STRUCTURAL_SUBS = [
    (re.compile(r"/Users/[A-Za-z0-9._-]+"), "$HOME"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{6,}"), "<redacted-token>"),
    (re.compile(r"\bghp_[A-Za-z0-9]{10,}"), "<redacted-token>"),
    (re.compile(r"\bxox[A-Za-z]-?[A-Za-z0-9\-]{6,}"), "<redacted-token>"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "<redacted-email>"),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), "<redacted-hex>"),
]

# D. 발신 직전 assert (잔존 검사) — 치환 목록과 같은 축. 1건이라도 걸리면 발신 중단.
RESIDUAL_CHECKS = [
    ("절대경로(/Users/…)", re.compile(r"/Users/[A-Za-z0-9._-]+")),
    ("토큰(sk-)", re.compile(r"\bsk-[A-Za-z0-9_\-]{6,}")),
    ("토큰(ghp_)", re.compile(r"\bghp_[A-Za-z0-9]{10,}")),
    ("토큰(xox)", re.compile(r"\bxox[A-Za-z]-?[A-Za-z0-9\-]{6,}")),
    ("이메일", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("32자+ hex", re.compile(r"\b[0-9a-fA-F]{32,}\b")),
]


def _collapse_issue_titles(text: str) -> str:
    def rep(m):
        num, title = m.group(1), m.group(2).strip()
        if len(title) > ISSUE_SUMMARY_LEN:
            title = title[:ISSUE_SUMMARY_LEN] + "…"
        return f"{num}({title})"
    return ISSUE_TITLE_RE.sub(rep, text)


def _fpm_literal_stage(text: str, warnings: list) -> str:
    """prj1 fpm-sanitize.sh 호출 — 리터럴 치환쌍 재사용(재구현 금지).

    스크립트는 트리 대상 in-place 치환이므로 임시 트리에 본문을 놓고 돌린다.
    부재·실패는 fail-loud 경고를 남기고 구조 패턴 단계로만 진행한다(조용한 통과 금지).
    """
    if not os.path.exists(FPM_SANITIZE_SH):
        warnings.append(f"sanitize B단계 생략 — prj1 fpm-sanitize.sh 없음({FPM_SANITIZE_SH})")
        return text
    with tempfile.TemporaryDirectory(prefix="fbot-sanitize-") as td:
        fp = os.path.join(td, "body.md")
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(text)
        proc = subprocess.run(_BASH.argv_for(FPM_SANITIZE_SH, td), capture_output=True, text=True)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()
            warnings.append(
                "sanitize B단계 실패(exit %d) — 구조 패턴만 적용: %s"
                % (proc.returncode, tail[-1] if tail else "출력 없음")
            )
            return text
        with open(fp, encoding="utf-8") as fh:
            return fh.read()


def sanitize_text(text: str, warnings: list | None = None) -> str:
    """A→B→C 3단 필터. 발신 직전 assert(D)는 별도 — assert_clean() 가 경계에서 본다."""
    warnings = warnings if warnings is not None else []
    out = _collapse_issue_titles(text)
    out = _fpm_literal_stage(out, warnings)
    for pat, repl in STRUCTURAL_SUBS:
        out = pat.sub(repl, out)
    return out


def assert_clean(text: str) -> None:
    """발신 직전 잔존 검사. 걸리면 SanitizeError — 발신하지 않는다(fail-loud)."""
    hits = []
    for name, pat in RESIDUAL_CHECKS:
        found = pat.findall(text)
        if found:
            hits.append(f"{name} {len(found)}건")
    if hits:
        raise SanitizeError(
            "발신 중단 — sanitize 잔존 검사 실패: " + " · ".join(hits)
            + " (필터 우회 경로 의심 — 본문 조립부를 점검할 것)"
        )


# ── policy / DB ──────────────────────────────────────────────────────────────

def load_report_target() -> str:
    """aoa policy.yml 의 fbot_report_discord_target. 파일·키 부재·공백 = 빈 문자열(→ 폴백)."""
    if not os.path.exists(POLICY_YML):
        return ""
    pat = re.compile(r"^%s:\s*(.*)$" % re.escape(POLICY_TARGET_KEY))
    with open(POLICY_YML, encoding="utf-8") as fh:
        for line in fh:
            m = pat.match(line)
            if not m:
                continue
            val = m.group(1)
            val = re.sub(r"\s+#.*$", "", val).strip().strip("\"'")
            return val
    return ""


def _db():
    """원장 접속·삼킴 기록 단일 지점(hooks/lib/fbot-db.py, prj3#Issue1188) — 처음 쓸 때 적재한다."""
    import importlib.util as _ild
    if "fbot_db" in sys.modules:
        return sys.modules["fbot_db"]
    _dsp = _ild.spec_from_file_location("fbot_db", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-db.py"))
    _m = _ild.module_from_spec(_dsp)
    sys.modules["fbot_db"] = _m
    _dsp.loader.exec_module(_m)
    return _m


def connect() -> sqlite3.Connection:
    try:
        db_path = _AOA.guard_registry_path(REGISTRY_DB)
    except _AOA.AoaDirError as e:
        raise FbotError(str(e))
    if not os.path.exists(db_path):
        raise FbotError(f"레지스트리 DB 없음: {db_path} (AOA_MEMORY_DIR 확인)")
    # Issue527 — FK(job.owner_id→bot.bot_id)는 **연결마다** 켜야 강제된다(래퍼가 건다). 여기가 job 원장에 쓰는 지점이므로
    #   꺼진 채로 들어오면 대장에 없는 id 로 다시 쌓인다.
    return _db().connect(db_path)


def resolve_bot_id(con) -> str:
    """기록 귀속 **개체** id 를 `bot` 대장에서 해소한다 (Issue528).

    이전에는 ``BOT_ID = "fbot-exec"`` 상수였다. 그것은 **직능(role) id 이지 개체가 아니다** —
    계약([`fbot-arch.md`](../_doc_arch/fbot-arch.md) §조직 "명명된 개체")은 머신마다 개체명을
    다르게 두라고 정한다(jm4 = ``fbot-chief-narae`` · fg1 = ``fbot-exec-mireu``). 상수를 쓰면
    기록이 대장에 없는 문자열로 귀속돼 **조회가 조용히 빈다** — 실제로 18건이 그렇게 쌓였다.

    ⚠️ 개체명을 하드코딩하지 않는다. ``fbot-chief-narae`` 로 못박으면 fg1 에 mireu 가 생기는
    순간 같은 갈림이 되풀이된다. 대장의 ``role='chief'`` 을 조회하면 *"총괄핀봇 전역 1개"*
    계약이 곧 유일성 보장이 되고, 머신마다 그 머신의 개체가 답이 된다.

    fail-loud — 0건·복수건은 **조용히 폴백하지 않는다**. 폴백하면 다시 대장에 없는 id 로
    기록이 쌓이고, 그것이 바로 Issue528 이 고친 실패다.
    """
    rows = [r["bot_id"] for r in con.execute(
        "SELECT bot_id FROM bot WHERE role = ? ORDER BY bot_id", (EXEC_ROLE,)).fetchall()]
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise FbotError(
            f"총괄핀봇 개체가 대장에 없다 (role='{EXEC_ROLE}', DB: {REGISTRY_DB}) — "
            "fbot-state.py register 로 이 머신의 개체를 먼저 등재하라. "
            "역할 id 로 폴백하지 않는다(Issue528: 그것이 고아 기록의 원인이었다)")
    raise FbotError(
        f"총괄핀봇 개체가 {len(rows)}건이다 ({', '.join(rows)}) — 계약 §조직 '전역 1개' 위반. "
        "어느 쪽에 귀속할지 코드가 임의로 못 정한다. 대장을 먼저 정리하라")


def month_key(now: float | None = None) -> str:
    return time.strftime("%Y-%m", time.localtime(now if now is not None else time.time()))


def kv_int(con, ns: str, key: str) -> int:
    row = con.execute("SELECT value FROM kv WHERE ns = ? AND key = ?", (ns, key)).fetchone()
    try:
        return int(row["value"]) if row is not None else 0
    except (TypeError, ValueError):
        return 0


def collect_registry(con) -> dict:
    """봇 현황·상태별 수·채용/배분 건수·job 원장 요약 (재료 ①③)."""
    bots = [dict(r) for r in con.execute(
        "SELECT bot_id, title, role, state, current_task, prj, lease_expires FROM bot"
        " ORDER BY role, bot_id").fetchall()]
    by_state = {}
    for b in bots:
        by_state[b["state"]] = by_state.get(b["state"], 0) + 1
    month = month_key()
    active_dispatch = con.execute(
        "SELECT COUNT(*) c FROM job WHERE kind='fbot_dispatch' AND status IN ('open','blocked')"
    ).fetchone()["c"]
    since = int(time.time()) - JOB_RECENT_SECS
    recent = [dict(r) for r in con.execute(
        "SELECT kind, status, COUNT(*) c FROM job WHERE created_at >= ?"
        " GROUP BY kind, status ORDER BY c DESC", (since,)).fetchall()]
    totals = [dict(r) for r in con.execute(
        "SELECT kind, COUNT(*) c FROM job GROUP BY kind ORDER BY c DESC").fetchall()]
    return {
        "completed_24h": collect_completed(con, since),
        "decisions_24h": collect_decisions(con, since),
        "meetings_24h": collect_meetings(con, since),
        "audit_7d": collect_audit(con),
        "bots": bots,
        "by_state": by_state,
        "active": sum(by_state.get(s, 0) for s in ACTIVE_STATES),
        "month": month,
        "hired": kv_int(con, "fbot:budget", month),
        "dispatched": kv_int(con, "fbot:dispatch", month),
        "active_dispatch": active_dispatch,
        "job_recent": recent,
        "job_totals": totals,
    }


def collect_completed(con, since: int) -> dict:
    """최근 창에 끝난 일 — sweep 완료가 mq 에서 빠진 자리를 받는다 (prj3#Issue750).

    * 배분 완료: `fbot_dispatch` status=done 중 판정 시각(`swept_at`·`closed_at`)이 창 안
    * 봇 작업 완료: `fbot_session` done 중 **배분에 매이지 않은** 것(sweep 과 같은 역참조)
    """
    rows = con.execute(
        "SELECT payload FROM job WHERE kind='fbot_dispatch' AND status='done'"
        " AND COALESCE(json_extract(result,'$.swept_at'), json_extract(result,'$.closed_at')) >= ?"
        " ORDER BY created_at DESC", (since,)).fetchall()
    issues = []
    for r in rows:
        try:
            ident = (json.loads(r["payload"] or "{}") or {}).get("issue")
        except ValueError:
            ident = None
        ident = str(ident).strip()[:ISSUE_LABEL_LEN] if ident else ""   # topic 배분은 식별자가 문장이다
        if ident and ident not in issues:
            issues.append(ident)
    sessions = con.execute(
        "SELECT COUNT(*) c FROM job s WHERE s.kind='fbot_session' AND s.status='done'"
        " AND s.created_at >= ? AND NOT EXISTS (SELECT 1 FROM job d WHERE d.kind='fbot_dispatch'"
        " AND json_extract(d.result,'$.session_job_id') = s.id)", (since,)).fetchone()["c"]
    return {"dispatch": len(rows), "sessions": sessions, "issues": issues}


def collect_decisions(con, since: int) -> dict:
    """최근 창의 전결 기록 — 사람이 승인하지 않고 **훑는** 창 (prj3#Issue756).

    `fbot-state.py decide` 가 남긴 `fbot_event` type=decision. detail 머리 `[C]`·`[L]` 로 등급을 가른다.
    C(총괄 전결)는 본문까지 싣는다 — 사후 거부권은 무엇을 정했는지 보여야 행사된다.
    L(팀장 전결)은 건수만 — 자기 prj 안의 되돌릴 수 있는 결정이라 원장 기록으로 충분하다.
    """
    # prj3#Issue1185 — 사후 거부권의 실효는 **번복률**로만 보인다. veto 이벤트(ref=decision id)를 되물어
    #   24h·7d 번복률과 basis(«애매하면 C» = ambiguous) 분포를 함께 낸다. 7d 창은 since 와 무관하게 지금 기준.
    now = int(time.time())
    since7 = now - 7 * 86400
    rows = con.execute(
        "SELECT j.id, j.owner, j.payload, j.created_at, b.title FROM job j LEFT JOIN bot b ON b.bot_id = j.owner"
        " WHERE j.kind='fbot_event' AND j.created_at >= ?"
        " AND json_extract(j.payload,'$.type')='decision' ORDER BY j.created_at", (min(since, since7),)).fetchall()
    vetoes = {}
    for v in con.execute(
            "SELECT owner, payload FROM job WHERE kind='fbot_event' AND json_extract(payload,'$.type')='veto'").fetchall():
        try:
            ref = json.loads(v["payload"] or "{}").get("ref") or ""
        except ValueError:
            continue
        if ref and ref not in vetoes:
            vetoes[ref] = v["owner"]
    out = {"C": 0, "L": 0, "items": [], "veto_24h": 0, "decisions_7d": 0, "veto_7d": 0,
           "basis": {"outside-list": 0, "reversible": 0, "internal": 0, "ambiguous": 0, "none": 0}}
    for r in rows:
        try:
            pl = json.loads(r["payload"] or "{}")
        except ValueError:
            continue
        detail = pl.get("detail") or ""
        grade = detail[1:2] if detail.startswith("[") else "?"
        if grade not in ("C", "L"):
            continue
        vetoed = vetoes.get(r["id"])
        if r["created_at"] >= since7:
            out["decisions_7d"] += 1
            if vetoed:
                out["veto_7d"] += 1
        if r["created_at"] < since:
            continue
        out[grade] += 1
        if vetoed:
            out["veto_24h"] += 1
        basis = pl.get("basis") or "none"
        out["basis"][basis if basis in out["basis"] else "none"] += 1
        if grade == "C":
            out["items"].append({"id": r["id"], "by": r["title"] or r["owner"], "detail": detail[4:],
                                 "ref": pl.get("ref") or "", "vetoed": vetoed or ""})
    return out


MEETING_PAIRS_N = 5
MEETING_FORM_KO = {"meeting": "협의", "report": "보고", "directive-unrecorded": "지시(미기록)"}


def collect_meetings(con, since: int) -> dict:
    """최근 창의 회의 — `fbot_event type=meeting` (prj3#Issue1298 · 기록은 prj3#Issue1290 sendmessage-record).

    지시(배분)와 회의를 따로 센다 — 사람도 지시와 회의는 다르다(prj3#Issue1290 사용자 결정). 본문(detail)은 싣지 않는다
    (외부 채널 발신 — 건수·짝만). 짝은 말한 쪽 → 들은 쪽: direction=out 이면 owner → peer, in 이면 peer → owner.
    """
    now = int(time.time())
    since7 = now - 7 * 86400
    titles = {r["bot_id"]: (r["title"] or r["bot_id"]) for r in con.execute("SELECT bot_id, title FROM bot").fetchall()}
    out = {"total": 0, "forms": {}, "total_7d": 0, "pairs": []}
    pairs = {}
    for r in con.execute(
            "SELECT owner, payload, created_at FROM job WHERE kind='fbot_event' AND created_at >= ?"
            " AND json_extract(payload,'$.type')='meeting'", (min(since, since7),)).fetchall():
        if r["created_at"] >= since7:
            out["total_7d"] += 1
        if r["created_at"] < since:
            continue
        try:
            pl = json.loads(r["payload"] or "{}")
        except ValueError:
            pl = {}
        form = pl.get("form") or "meeting"
        out["total"] += 1
        out["forms"][form] = out["forms"].get(form, 0) + 1
        me = titles.get(r["owner"], r["owner"])
        peer = str(pl.get("peer") or "?")
        peer = titles.get(peer, peer)
        key = (peer, me) if pl.get("direction") == "in" else (me, peer)
        pairs[key] = pairs.get(key, 0) + 1
    top = sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))[:MEETING_PAIRS_N]
    out["pairs"] = [{"src": a, "dst": b, "n": c} for (a, b), c in top]
    return out


AUDIT_SAMPLE_N = 10


def collect_audit(con) -> dict:
    """«재분류 감사» 재료 (prj3#Issue1186) — 최근 7일 C·L 결정 중 아직 감사되지 않은 것에서 무작위 표본(≤10)을 뽑고,
    7일 안의 audit 이벤트를 verdict 별로 센다. 하향 오분류 = should-be-H 전부 + L 결정의 should-be-C.
    표본은 날짜를 시드로 뽑아 같은 날엔 같은 목록이다(사람이 보고를 두 번 열어도 표본이 바뀌지 않는다)."""
    import random
    now = int(time.time())
    since7 = now - 7 * 86400
    audited, verdicts, downgraded, n7 = {}, {}, 0, 0
    for a in con.execute(
            "SELECT payload, created_at FROM job WHERE kind='fbot_event' AND json_extract(payload,'$.type')='audit'"
            " ORDER BY created_at").fetchall():
        try:
            pl = json.loads(a["payload"] or "{}")
        except ValueError:
            continue
        ref, verdict, grade = pl.get("ref") or "", pl.get("verdict") or "?", pl.get("grade") or "?"
        if ref:
            audited[ref] = verdict
        if a["created_at"] >= since7:
            n7 += 1
            verdicts[verdict] = verdicts.get(verdict, 0) + 1
            if verdict == "should-be-H" or (verdict == "should-be-C" and grade == "L"):
                downgraded += 1
    pool = []
    for r in con.execute(
            "SELECT j.id, j.owner, j.payload, b.title FROM job j LEFT JOIN bot b ON b.bot_id = j.owner"
            " WHERE j.kind='fbot_event' AND j.created_at >= ? AND json_extract(j.payload,'$.type')='decision'"
            " ORDER BY j.created_at", (since7,)).fetchall():
        try:
            pl = json.loads(r["payload"] or "{}")
        except ValueError:
            continue
        detail = pl.get("detail") or ""
        grade = detail[1:2] if detail.startswith("[") else "?"
        if grade not in ("C", "L") or r["id"] in audited:
            continue
        pool.append({"id": r["id"], "grade": grade, "detail": detail, "by": r["title"] or r["owner"]})
    rnd = random.Random(datetime.now().strftime("%Y-%m-%d"))
    sample = rnd.sample(pool, min(AUDIT_SAMPLE_N, len(pool))) if pool else []
    return {"sample": sample, "pool": len(pool), "audited": n7, "verdicts": verdicts, "downgraded": downgraded}


# ── aoa-mq digest (재료 ②) ───────────────────────────────────────────────────

MQ_COUNT_RE = re.compile(r"미종결\s*(\d+)\s*건")
MQ_ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")


def collect_mq(warnings: list) -> dict:
    """digest 스크립트가 있으면 **큐 사본 샌드박스**에서 호출(타 repo 산출물 불변).

    부재·실패 시 큐 JSON 직접 집계로 내려가되 사유를 warnings 에 남긴다(무음 금지).
    """
    queue = os.path.join(MQ_DIR, "queue")
    if not os.path.isdir(queue):
        warnings.append(f"aoa-mq 큐 디렉토리 없음 — 대기 큐 재료 생략: {queue}")
        return {"source": "none", "pending": 0, "due": 0, "items": []}

    if os.path.exists(MQ_DIGEST_SH):
        with tempfile.TemporaryDirectory(prefix="fbot-mq-") as td:
            try:
                shutil.copytree(queue, os.path.join(td, "queue"))
                env = dict(os.environ, AOA_MQ_DIR=td)
                proc = subprocess.run(_BASH.argv_for(MQ_DIGEST_SH), capture_output=True, text=True, env=env)
                listmd = os.path.join(td, "Aoa-mq-list.md")
                if proc.returncode == 0 and os.path.exists(listmd):
                    with open(listmd, encoding="utf-8") as fh:
                        text = fh.read()
                    m = MQ_COUNT_RE.search(text)
                    pending = int(m.group(1)) if m else 0
                    items, due = [], 0
                    for line in text.splitlines():
                        rm = MQ_ROW_RE.match(line)
                        if not rm or rm.group(1).startswith((":", "상태")):
                            continue
                        when, msg, src, mid = (g.strip() for g in rm.groups())
                        if "due" in when:
                            due += 1
                        items.append({"when": when, "summary": msg, "id": mid})
                    return {"source": "digest", "pending": pending, "due": due, "items": items}
                tail = (proc.stderr or proc.stdout).strip().splitlines()
                warnings.append(
                    "aoa-mq digest 호출 실패(exit %d) — 큐 직접 집계로 대체: %s"
                    % (proc.returncode, tail[-1] if tail else "출력 없음")
                )
            except OSError as e:
                warnings.append(f"aoa-mq digest 샌드박스 준비 실패 — 큐 직접 집계로 대체: {e}")
    else:
        warnings.append(f"aoa-mq digest 스크립트 없음 — 큐 직접 집계로 대체: {MQ_DIGEST_SH}")

    items, due = [], 0
    for fp in sorted(glob.glob(os.path.join(queue, "*.json"))):
        try:
            with open(fp, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, json.JSONDecodeError) as e:
            warnings.append(f"큐 파일 파싱 실패 — 집계 제외: {os.path.basename(fp)} ({e})")
            continue
        if d.get("acked"):
            continue
        status = str(d.get("status", ""))
        if status == "due":
            due += 1
        msg = re.sub(r"\s+", " ", str(d.get("message", "")))[:80]
        items.append({"when": f"{d.get('due_ts', '?')} {status}", "summary": msg,
                      "id": str(d.get("id", "?"))})
    return {"source": "queue", "pending": len(items), "due": due, "items": items}


# ── 본문 조립 ────────────────────────────────────────────────────────────────

def _bot_row(b: dict) -> str:
    badge = STATE_BADGE.get(b["state"], "⚫")
    role = ROLE_KO.get(b["role"], b["role"])
    title = b["title"] or b["bot_id"]
    task = (b["current_task"] or "—").strip() or "—"
    return f"| {title} | {role} | {badge} {STATE_KO.get(b['state'], b['state'])} | {task} |"


def hub_links() -> list:
    """prj1#Issue427: 보고 말미에 붙일 hub 링크 — **hub 에 물어서** 만든다.

    이 링크가 이 체인의 존재 이유다. Discord 알림을 외부망(셀룰러)에서 받았을 때
    눌러서 넘어갈 대상이 없으면, 알림은 "무슨 일이 있었다" 만 알리고 끝난다.

    ⚠️ 주소를 하드코딩하지 않는다(Issue425) — `/healthz` 의 `advertise_url` 을 쓴다.
       그 값이 없으면(= 사용자가 외부 공유를 켜지 않았거나 루프백 전용 머신)
       **링크를 만들지 않는다.** localhost 로 때우면 폰에서 열리지 않는 링크가 가고,
       받는 쪽은 그것이 죽은 링크인지 hub 가 꺼진 것인지 구분할 수 없다.
    """
    port = os.environ.get("HTM_SERVER_PORT", "9876")
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/healthz", timeout=3) as r:
            base = (json.loads(r.read().decode("utf-8")) or {}).get("advertise_url")
    except Exception:
        return []
    if not base:
        return []
    return ["", "---", "", f"* 예약 큐 열기 → {base}/mq", f"* hub 열기 → {base}/hub"]


def build_daily(reg: dict, mq: dict, warnings: list) -> str:
    now = datetime.now()
    lines = [f"# 총괄핀봇 일일 보고 — {now:%Y-%m-%d} ({now:%H:%M})", ""]
    lines += [f"## 봇 현황 — 총 {len(reg['bots'])} · 활성 {reg['active']}", ""]
    if reg["bots"]:
        lines += ["| 호칭 | 종류 | 상태 | 현재 작업 |", "| :--- | :--- | :--- | :--- |"]
        lines += [_bot_row(b) for b in reg["bots"]]
    else:
        lines.append("* 등재 봇 없음")
    lines.append("")
    by_state = " · ".join(f"{STATE_KO.get(k, k)} {v}" for k, v in sorted(reg["by_state"].items()))
    lines.append("* 상태별: " + (by_state or "—"))
    lines += ["", f"## 인사·배분 — {reg['month']}", "",
              f"* 채용(스폰) {reg['hired']}건 · 배분 {reg['dispatched']}건 · 활성 배분 {reg['active_dispatch']}건"]
    done = reg.get("completed_24h") or {}
    lines += ["", "## 완료 (최근 24시간)", "",
              f"* 배분 완료 {done.get('dispatch', 0)}건 · 봇 작업 완료 {done.get('sessions', 0)}건"
              " — 건별 기록은 hub `/fbot-map` 타임라인 (mq 에는 싣지 않는다 · prj3#Issue750)"]
    if done.get("issues"):
        head = done["issues"][:5]
        more = f" 외 {len(done['issues']) - 5}건" if len(done["issues"]) > 5 else ""
        lines.append("    - " + " · ".join(head) + more)
    dec = reg.get("decisions_24h") or {}
    lines += ["", "## 대신 결정한 것 (최근 24시간)", "",
              f"* 총괄 전결 C {dec.get('C', 0)}건 · 팀장 전결 L {dec.get('L', 0)}건"
              " — 승인이 아니라 훑기다. 되돌릴 것만 지시한다 (prj3#Issue756)"]
    if "veto_24h" in dec:   # prj3#Issue1185 — 번복률·basis 분포. 거부권은 쓰여야 통제다
        n24 = dec.get("C", 0) + dec.get("L", 0)
        basis = dec.get("basis") or {}
        lines.append(f"* 번복 {dec['veto_24h']}/{n24}(24h) · {dec.get('veto_7d', 0)}/{dec.get('decisions_7d', 0)}(7d)"
                     " — 사후 거부권 실효(prj3#Issue1185) · basis: "
                     + " · ".join(f"{k} {v}" for k, v in basis.items() if v) if any(basis.values())
                     else f"* 번복 {dec['veto_24h']}/{n24}(24h) · {dec.get('veto_7d', 0)}/{dec.get('decisions_7d', 0)}(7d)"
                     " — 사후 거부권 실효(prj3#Issue1185) · basis 없음")
    for it in (dec.get("items") or [])[:10]:
        flag = f" ⛔ 번복({it['vetoed']})" if it.get("vetoed") else ""
        lines.append(f"    - {it['detail']} — {it['by']}" + (f" ({it['ref']})" if it["ref"] else "") + flag)
        if it.get("id") and not it.get("vetoed"):   # 되돌릴 명령 1줄 — 복사해 실행한다
            lines.append(f"        veto: `fbot-state.py veto --target {it['id']} --by human:<채널> --reason \"…\"`")
    if len(dec.get("items") or []) > 10:
        lines.append(f"    - … 외 {len(dec['items']) - 10}건 — `/fbot-map` 타임라인")
    mt = reg.get("meetings_24h")
    if mt is not None:   # prj3#Issue1298 — 회의는 지시(배분)와 따로 센다. 본문은 싣지 않는다
        lines += ["", "## 회의 (최근 24시간)", ""]
        if mt.get("total"):
            forms = mt.get("forms") or {}
            fx = " · ".join(f"{MEETING_FORM_KO.get(k, k)} {forms[k]}" for k in
                            [*[k for k in MEETING_FORM_KO if k in forms], *sorted(k for k in forms if k not in MEETING_FORM_KO)])
            lines.append(f"* 회의 {mt['total']}건 ({fx}) · 7일 {mt.get('total_7d', 0)}건"
                         " — 배분과 따로 센다. 내용은 hub `/fbot-map` 활동 (prj3#Issue1290)")
            for pr in mt.get("pairs") or []:
                lines.append(f"    - {pr['src']} → {pr['dst']} {pr['n']}건")
        else:
            lines.append(f"* 회의 기록 없음 · 7일 {mt.get('total_7d', 0)}건")
    au = reg.get("audit_7d")
    if au is not None:   # prj3#Issue1186 — 무작위 재분류 감사. 게이트는 태그 존재만 보므로 하향 오분류는 사람만 잡는다
        v = au.get("verdicts") or {}
        lines += ["", "## 재분류 감사 (최근 7일)", "",
                  f"* 감사 {au.get('audited', 0)}건 · 하향 오분류 {au.get('downgraded', 0)}건"
                  f"(should-be-H {v.get('should-be-H', 0)} · L→should-be-C {max(0, au.get('downgraded', 0) - v.get('should-be-H', 0))})"
                  f" · ok {v.get('ok', 0)} · 미감사 풀 {au.get('pool', 0)}건 — 표본을 다시 분류해 기록한다 (prj3#Issue1186)"]
        for it in au.get("sample") or []:
            lines.append(f"    - {it['detail']} — {it['by']}")
            lines.append(f"        audit: `fbot-state.py audit --target {it['id']} --verdict ok|should-be-H|should-be-C|should-be-L`")
        if not au.get("sample"):
            lines.append("    - 표본 없음(최근 7일 미감사 C·L 결정 0건)")
    lines += ["", "## 작업 원장 (최근 24시간)", ""]
    if reg["job_recent"]:
        lines += [f"* {r['kind']} / {r['status']} — {r['c']}건" for r in reg["job_recent"]]
    else:
        lines.append("* 최근 24시간 신규 job 없음")
    lines.append("* 누적: " + (" · ".join(f"{r['kind']} {r['c']}" for r in reg["job_totals"]) or "—"))
    lines += ["", f"## 대기 큐 (aoa-mq · 출처 {mq['source']})", "",
              f"* 미종결 {mq['pending']}건 (기한 도래 {mq['due']}건)"]
    for it in mq["items"][:3]:
        lines.append(f"    - {it['when']} — {it['summary']}")
    if len(mq["items"]) > 3:
        lines.append(f"    - … 외 {len(mq['items']) - 3}건")
    if warnings:
        lines += ["", "## 수집 경고 (fail-loud)", ""] + [f"* {w}" for w in warnings]
    extra = os.environ.get("FBOT_REPORT_TEST_MATERIAL")
    if extra:
        lines += ["", "## 테스트 재료 (FBOT_REPORT_TEST_MATERIAL)", "", extra]
    return "\n".join(lines) + "\n"


def build_now(reg: dict, mq: dict, warnings: list) -> str:
    now = datetime.now()
    lines = [f"# 총괄핀봇 현황 — {now:%Y-%m-%d %H:%M}", ""]
    lines.append("* 봇 %d (활성 %d / 퇴근 %d) · 활성 배분 %d · 대기 큐 %d(도래 %d)" % (
        len(reg["bots"]), reg["active"], reg["by_state"].get("checkout", 0),
        reg["active_dispatch"], mq["pending"], mq["due"]))
    active = [b for b in reg["bots"] if b["state"] in ACTIVE_STATES]
    if active:
        lines += ["", "| 호칭 | 상태 | 현재 작업 |", "| :--- | :--- | :--- |"]
        for b in active:
            badge = STATE_BADGE.get(b["state"], "⚫")
            lines.append("| %s | %s %s | %s |" % (
                b["title"] or b["bot_id"], badge, STATE_KO.get(b["state"], b["state"]),
                (b["current_task"] or "—").strip() or "—"))
    else:
        lines.append("* 활성 봇 없음 (전원 퇴근)")
    if warnings:
        lines.append("* ⚠️ " + " / ".join(warnings))
    extra = os.environ.get("FBOT_REPORT_TEST_MATERIAL")
    if extra:
        lines.append("* 테스트 재료: " + extra)
    return "\n".join(lines) + "\n"


# ── 폴백 사다리 ──────────────────────────────────────────────────────────────

def _sh_func(script: str, call: str) -> str:
    """판정 단일 지점(bash 헬퍼) 호출 — 재구현 금지."""
    proc = subprocess.run(["bash", "-c", f'. "{script}" >/dev/null 2>&1; {call}'],
                          capture_output=True, text=True)
    return (proc.stdout or "").strip()


def hub_is_on(cwd: str) -> bool:
    if not os.path.exists(HUB_SCOPE_SH):
        return False
    return _sh_func(HUB_SCOPE_SH, f'hub_effective "{cwd}"') == "on"


def sleep_is_active(cwd: str) -> bool:
    if not os.path.exists(SLEEP_STATE_SH):
        return False
    proc = subprocess.run(
        ["bash", "-c", f'. "{SLEEP_STATE_SH}" >/dev/null 2>&1; sleep_is_active "{cwd}"'],
        capture_output=True, text=True)
    return proc.returncode == 0


def openclaw_bin() -> str:
    """openclaw 실행 파일 탐지.

    prj3#Issue475: `shutil.which` 만으로는 부족하다 — **설치돼 있어도 못 찾는다.**
      fg1 실측: openclaw 가 nvm 아래(`~/.nvm/versions/node/<ver>/bin/openclaw`)에
      설치돼 gateway 까지 돌고 있는데, nvm 은 셸 초기화 스크립트가 PATH 에 넣어 주는
      구조라 **로그인 셸에서조차 안 잡혔다**. hook·cron 은 그 초기화를 거치지 않으므로
      which 는 영원히 None 이고, rung1(Discord)은 한 번도 쓰이지 못한 채 파일로만
      떨어진다 — "미설치" 와 구분되지 않는 조용한 실패였다.
      (jm4 는 homebrew 설치라 PATH 에 있어 이 함정이 드러나지 않았다.)
    """
    forced = os.environ.get("FBOT_REPORT_OPENCLAW")
    if forced is not None:            # 빈 문자열 = 의도적 부재(폴백 시험)
        return forced if forced and os.path.exists(forced) else ""
    found = shutil.which("openclaw")
    if found:
        return found
    # 셸 초기화에 의존하는 설치 경로들. 최신 node 버전 우선(역순 정렬).
    cands = sorted(glob.glob(os.path.expanduser(
        "~/.nvm/versions/node/*/bin/openclaw")), reverse=True)
    cands += ["/opt/homebrew/bin/openclaw", "/usr/local/bin/openclaw",
              os.path.expanduser("~/.local/bin/openclaw")]
    for c in cands:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return ""


def log_transition(entry: dict) -> None:
    os.makedirs(REPORT_DIR, exist_ok=True)
    with open(ROUTER_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def fallback_streak_days() -> int:
    """마지막 ① 성공 이후 경과 일수 — 폴백 장기화를 보고문에 병기(plan 리스크 완화)."""
    if not os.path.exists(ROUTER_LOG):
        return 0
    last = None
    try:
        with open(ROUTER_LOG, encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if e.get("rung") == 1 and not e.get("dry_run"):
                    last = e.get("ts")
    except OSError:
        return 0
    if not last:
        return -1                      # ① 성공 이력 자체가 없음
    try:
        return (datetime.now() - datetime.fromisoformat(last)).days
    except ValueError:
        return 0


def send_discord(body: str, target: str, dry_run: bool) -> tuple[bool, str]:
    binp = openclaw_bin()
    if not binp:
        return False, "openclaw 미탐지(PATH·FBOT_REPORT_OPENCLAW) — Discord 단 불가"
    if not target:
        return False, (f"발신 대상 미설정 — aoa policy.yml `{POLICY_TARGET_KEY}` 공백이고 "
                       "--target 도 없음")
    assert_clean(body)                 # ⚠️ 발신 경계 assert — 여기를 통과해야만 나간다
    cmd = [binp, "message", "send", "--channel", DISCORD_CHANNEL,
           "--account", DISCORD_ACCOUNT, "--target", target, "--message", body, "--json"]
    if dry_run:
        cmd.append("--dry-run")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip().splitlines()
        return False, ("openclaw 발신 실패(exit %d): %s"
                       % (proc.returncode, tail[-1] if tail else "출력 없음"))
    return True, (proc.stdout or "").strip()[:400]


def hub_available(cwd: str) -> tuple[bool, str]:
    """② 단 가용성 판정만 — 쓰기 없음. 사유 절을 붙인 최종 본문을 **한 번만** 쓰기 위해 분리."""
    if sleep_is_active(cwd):
        return False, "수면 모드 활성 — hub 렌더 단 건너뜀(계약 §hub 주입)"
    if not hub_is_on(cwd):
        return False, f"hub OFF(effective) — hub 렌더 단 건너뜀 (cwd={cwd})"
    return True, ""


def render_hub(body: str, cwd: str, mode: str) -> tuple[bool, str]:
    out_dir = os.path.join(cwd, "_doc_work", "htm")
    if not os.path.isdir(out_dir):
        out_dir = FALLBACK_HTM_DIR
    os.makedirs(out_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(out_dir, f"hub_htm_{ts}_a_fbot-{mode}-report.md")
    fm = ("---\n"
          f"name: fbot-{mode}-report\n"
          f"description: \"총괄핀봇 {mode} 보고 — Discord 단 불가로 hub 렌더 폴백\"\n"
          f"date: {datetime.now():%Y.%m.%d}\n"
          "---\n\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(fm + body)
    return True, path


def write_file_report(body: str) -> tuple[bool, str]:
    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, f"{datetime.now():%Y-%m-%d}.md")
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8") as fh:
        if new:
            fh.write("---\n"
                     f"name: fbot-report-{datetime.now():%Y.%m.%d}\n"
                     "description: \"총괄핀봇 보고 — 파일 보고 단독(폴백 사다리 3단)\"\n"
                     f"date: {datetime.now():%Y.%m.%d}\n"
                     "---\n\n")
        else:
            fh.write("\n---\n\n")
        fh.write(body)
    return True, path


def route(body: str, *, mode: str, target: str, dry_run: bool, cwd: str) -> dict:
    """폴백 사다리 3단. 각 단 전환은 fail-loud — stderr + router.log + 보고문 사유 절."""
    transitions = []

    ok, info = send_discord(body, target, dry_run)
    if ok:
        result = {"rung": 1, "channel": "discord", "detail": info, "transitions": transitions}
    else:
        transitions.append({"rung": 1, "reason": info})
        print(f"🚨 폴백 ①→② (Discord 단 불가): {info}", file=sys.stderr)

        streak = fallback_streak_days()
        streak_txt = ("① 성공 이력 없음" if streak < 0 else f"마지막 Discord 발신 이후 {streak}일")
        notice_src = ["", "---", "", "## 폴백 사유 (fail-loud)", ""]
        notice_src += [f"* ① Discord — {t['reason']}" for t in transitions]

        ok2, why2 = hub_available(cwd)
        if not ok2:
            transitions.append({"rung": 2, "reason": why2})
            print(f"🚨 폴백 ②→③ (hub 렌더 단 불가): {why2}", file=sys.stderr)
            notice_src.append(f"* ② hub 렌더 — {why2}")
        notice_src.append(f"* 폴백 지속: {streak_txt}")
        notice = sanitize_text("\n".join(notice_src) + "\n")
        full = body + notice          # 폴백 산출물은 사유 절을 **본문 안에** 달고 나간다
        assert_clean(full)            # ⚠️ 폴백 산출물도 같은 경계 assert 를 지난다

        # 산출 쓰기는 단 1회 — 가용성 판정과 분리해 중복 파일 생성을 막는다
        if ok2:
            _, info2 = render_hub(full, cwd, mode)
            result = {"rung": 2, "channel": "hub", "detail": info2, "transitions": transitions}
        else:
            _, info3 = write_file_report(full)
            result = {"rung": 3, "channel": "file", "detail": info3, "transitions": transitions}

    log_transition({
        "ts": datetime.now().isoformat(timespec="seconds"), "mode": mode,
        "rung": result["rung"], "channel": result["channel"], "dry_run": dry_run,
        "transitions": transitions, "detail": result["detail"],
    })
    return result


# ── 작업 기록 (F4) ───────────────────────────────────────────────────────────

def record_job(con, *, bot_id: str, mode: str, result: dict, dry_run: bool,
               target_set: bool, body: str) -> str:
    now = int(time.time())
    job_id = f"fbotrep-{now}-{os.urandom(4).hex()}"
    payload = {"mode": mode, "dry_run": dry_run, "target_set": target_set,
               "bytes": len(body.encode("utf-8"))}
    res = {"rung": result["rung"], "channel": result["channel"],
           "detail": result["detail"][:200],
           "transitions": [t["reason"][:120] for t in result["transitions"]]}
    con.execute(
        "INSERT INTO job (id, store, kind, status, payload, result, attempts,"
        " owner, lease_until, blocked_since, created_at) VALUES (?,?,?,?,?,?,?,?,NULL,NULL,?)",
        (job_id, JOB_STORE, JOB_KIND, "done", json.dumps(payload, ensure_ascii=False),
         json.dumps(res, ensure_ascii=False), 1, bot_id, now))
    return job_id


# ── 커맨드 ───────────────────────────────────────────────────────────────────

def _run(mode: str, args) -> int:
    cwd = os.path.abspath(args.cwd or os.getcwd())
    warnings: list = []
    con = connect()
    try:
        # Issue528 — 기록 귀속 주체는 상수가 아니라 대장에서 해소한다. 조립 전에 확정해
        # 두어야 발신까지 끝낸 뒤 기록 단계에서 터지는 일이 없다(fail-loud 를 앞으로 당김).
        bot_id = resolve_bot_id(con)
        reg = collect_registry(con)
        mq = collect_mq(warnings)
        raw = build_daily(reg, mq, warnings) if mode == "daily" else build_now(reg, mq, warnings)
        body = sanitize_text(raw, warnings)
        # prj1#Issue427: hub 링크는 **sanitize 뒤에** 붙인다 (사용자 판정: 링크만 예외).
        #   sanitize 는 개인 호스트명을 host.tailnet.ts.net 으로 마스킹하는데, 그러면
        #   **눌러도 열리지 않는 주소**가 되어 링크의 존재 이유가 사라진다. 이 보고는
        #   본인 DM·Agent 채널로만 가고, tailnet 주소는 tailscale 로그인 없이는 접근
        #   자체가 불가하므로 실주소를 낸다. 본문의 다른 개인 경로·계정·사설 프로젝트명은
        #   그대로 마스킹된다 — 예외는 이 링크 줄에 한정된다.
        #   경계 assert(assert_clean)는 절대경로·토큰·이메일만 보므로 정상 통과한다.
        body = body.rstrip("\n") + "\n" + "\n".join(hub_links()) + "\n"

        inject = os.environ.get("FBOT_REPORT_TEST_INJECT")
        if inject:                     # 필터 우회 시나리오 — 경계 assert 가 잡아야 한다
            body += "\n" + inject + "\n"

        target = args.target or load_report_target()
        result = route(body, mode=mode, target=target, dry_run=args.dry_run, cwd=cwd)

        job_id = None
        if not args.no_record:
            job_id = record_job(con, bot_id=bot_id, mode=mode, result=result,
                                dry_run=args.dry_run, target_set=bool(target), body=body)
    finally:
        con.close()

    print(body)
    print(json.dumps({
        "ok": True, "mode": mode, "rung": result["rung"], "channel": result["channel"],
        "dry_run": args.dry_run, "target_set": bool(target),
        "transitions": result["transitions"], "detail": result["detail"],
        "job_id": job_id, "bot_id": bot_id, "kind": JOB_KIND,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_daily(args) -> int:
    return _run("daily", args)


def cmd_now(args) -> int:
    return _run("now", args)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="fbot-chief-report.py",
        description="총괄핀봇 보고 — daily/온디맨드 조립 → sanitize → 폴백 사다리 3단 발신")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, helptxt in (
        ("daily", cmd_daily, "일일 보고 — registry+mq digest+job 원장 조합 후 발신"),
        ("now", cmd_now, "온디맨드 현황 — 지금 상태 스냅샷(daily 보다 간략)"),
    ):
        sp = sub.add_parser(name, help=helptxt)
        sp.add_argument("--dry-run", action="store_true",
                        help="openclaw --dry-run 으로 전달 — 실발신 0")
        sp.add_argument("--target", help=f"Discord 대상 id (미지정 시 policy {POLICY_TARGET_KEY})")
        sp.add_argument("--cwd", help="hub 스코프 판정·htm 출력 기준 디렉토리 (기본 현재 디렉토리)")
        sp.add_argument("--no-record", action="store_true", help="job 기록 생략(검증용)")
        sp.set_defaults(func=fn)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SanitizeError as e:
        # QA 발견 ② — assert 는 log_transition 이전이라 그대로 두면 "보고 완전 소실"이
        # 로그에 흔적조차 없다. 본문은 남기지 않고(유출 방지) 사실만 기록한다.
        print(f"🚨 {e}", file=sys.stderr)
        try:
            log_transition({"ts": int(time.time()), "event": "sanitize_abort",
                            "reason": str(e), "sent": False, "body_logged": False})
        except Exception:   # swallow-ok: 로깅 실패가 차단을 무르게 하지 않는다(위에서 stderr 로 이미 알렸다)
            pass
        return 3
    except FbotError as e:
        print(f"🚨 {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
