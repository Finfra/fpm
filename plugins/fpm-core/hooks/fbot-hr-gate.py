#!/usr/bin/env python3
"""fbot 인사핀봇(HR) 게이트 (Issue436_3 s2 — T2).

계약: ~/.claude/_doc_arch/fbot-arch.md §호출 경계(F3) — 판정 5종·게이트 CLI 계약.
      미해결 표 s2 확정(2026-08-24): helper 스크립트 형태, MCP tool 승격은 수요 실증 후.
      계약 참조만 하며 여기서 재결정하지 않는다.

CLI (계약 그대로)
    hire  --bot-id --role --title [--parent] [--prj] [--career probation]
          판정 5종 계약 순서 — ① 레지스트리 조회(중복 bot_id 거부 + role 카탈로그 검증)
          ② policy 판정(값 로드 실패 시 fail-loud) ③ 예산(상한 도달 시 거부 — 차감은
          전 판정 통과 확정 후 원자적) ④ 스폰 깊이(parent 체인 역추적 ≤ limit)
          ⑤ 동시 상주(state != checkout 봇 수 < limit).
          전부 통과 → fbot-state.py register 호출로 채용 완료 + 허가 JSON.
    check --parent <bot_id|-> [--kind delegate]
          일반 위임(비봇 — 채용 아님): ④ 깊이 + ⑤ 동시 상주만. 등록·차감 없음.
    status
          이번 달 예산 소진·동시 상주 수·limit 출력.

종료코드 계약 (prj3#Issue930) — 호출자는 «거부» 와 «게이트 호출 불능» 을 이 숫자로 가른다
    0  허가·성공
    1  거부 — 판정 ①~⑤ 거부 · 입력이 가리키는 대상 부재(미등록 봇·미등록 parent) · parent 순환
    2  사용법 오류 — argparse(인자 누락·형식 오류·알 수 없는 서브커맨드) · CLI 인자 조합 위반
    3  내부 오류 — 판정 불능(DB 오류·레지스트리·policy·카탈로그 로드 실패·하위 호출 실패·예기치 못한 예외).
       허가가 아니다 — 호출자는 차단한다. 일시 DB 잠금은 읽기 전용 명령(check·status)만 1회 재시도한 뒤 3
    `Reject` 의 첫 인자(판정 번호 ①~⑤)는 종료코드가 아니다 — 종료코드는 `Reject.rc` 가 지닌다(기본 1).
    ⚠️ 종전에는 미등록·순환·DB 오류가 argparse 와 같은 2 라 `~/.bin/fpm-do` 가 거부를 «호출 불능» 으로 읽고 통과시켰다.

설계 원칙 (fbot-state.py 승계)
* 표준 라이브러리만 사용(무의존). policy.yml·catalog.yml 은 평탄 키라 정규식으로 읽는다.
* fail-loud: 거부는 `판정 ③ 거부: <사유>` 형식(판정 번호+사유) + exit 1. silent fail 금지.
* 채용 원장: registry.kv ns=`fbot:budget` key=YYYY-MM — 월별 채용 **집계**(차단 아님, prj3#Issue697).
* 상한 수치는 aoa policy.yml `fbot_*` 2키(깊이·동시 상주)가 SSOT — 하드코딩 금지.
* `AOA_MEMORY_DIR` env 존중(fbot-state.py 와 동일 방식).
"""

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import importlib.util

# prj3#Issue1061 — prj id 판정 단일 지점(숫자 int · 접미 `9t` str)
_psp = importlib.util.spec_from_file_location("fbot_prj", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib/fbot-prj.py"))
_PRJ = importlib.util.module_from_spec(_psp)
_psp.loader.exec_module(_PRJ)
# prj3#Issue1188 — 원장 접속·삼킴 기록 단일 지점
_dsp = importlib.util.spec_from_file_location("fbot_db", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib/fbot-db.py"))
_DB = importlib.util.module_from_spec(_dsp)
_dsp.loader.exec_module(_DB)

# 경로 계약 (Issue450) — env 가 정식 설정. 미설정 시 제품 중립 기본(prj5 미클론 머신 대응) — 판정은 lib/fbot-aoa-dir.py (Issue1198).

# role 카탈로그 SSOT — fbot-icon 스킬 소유 (fbot-arch.md §조직 role 등록 절차 ⑤단계).
#   env 는 테스트 픽스처 주입용(fbot-scout.py 와 동일 규약).
CATALOG_PATH = os.environ.get("FBOT_CATALOG") or os.path.join(
    os.path.expanduser("~"), ".claude", "data", "fbot", "icons", "catalog.yml")

# policy.yml 필수 키 2종 — 로드 실패 시 판정 ② fail-loud
# prj3#Issue697 — 월 채용 상한(`fbot_spawn_budget_monthly`)은 제거했다. 정상 몰림만 막았고
#   (9/19 30 소진 → 45 상향, 9월 41/45), 운영 hire 호출자는 `fbot-lead dispatch` 하나라 채용은
#   이미 배분 패턴 가드(Issue696 — 속도·이슈 반복·연속 실패) 뒤에 있다. 공급측 폭주 억제는
#   ④ 깊이 ⑤ 동시 상주가 그대로 맡는다. 판정 번호 ③ 은 비워 둔다(번호 재배치는 로그 해석을 깬다).
POLICY_KEYS = ("fbot_spawn_depth_limit", "fbot_concurrent_limit")

# 수명주기 판정 키 (prj3#Issue481) — 배치(hire) 판정과 **축이 다르므로 따로 로드**한다.
#   같은 튜플에 넣으면 키 하나가 없을 때 배치까지 죽는다(가용성 축 분리).
LIFECYCLE_KEYS = ("fbot_promote_job_min", "fbot_promote_fail_pct_max",
                  "fbot_idle_archive_days", "fbot_unused_archive_days")

# 봇 귀속 job kind — `job` 테이블은 봇 전용이 아니다. aoa-memory 배치(`consolidation`,
#   owner=`jm4/12345`)가 수백 건 섞여 있어, kind 로 거르지 않으면 승격 판정이 통째로 오염된다.
FBOT_JOB_KINDS = ("fbot_session", "fbot_dispatch", "fbot_report")

# 상비 role — 값의 SSOT 는 fbot-state.py CORE_ROLES 다(여기는 후보 스캔용 사본).
#   ⚠️ 값을 바꿀 일이 생기면 그쪽을 먼저 고친다. 판정 자체는 기록 계층이 최종 방어한다.
CORE_ROLES = ("chief", "scout", "hr", "lead")

BUDGET_NS = "fbot:budget"  # registry.kv 예산 원장 네임스페이스 (registry budget/budget_monthly 재사용 금지 — 계약 T2)

CIRCLED = {1: "①", 2: "②", 3: "③", 4: "④", 5: "⑤"}

STATE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-state.py")
# 아이콘 생성기 — fbot-icon 스킬 소유(카탈로그와 같은 SSOT). 색·도형·경로 규약을 여기서
#   복제하지 않고 `gen --json` 으로 **물어본다**(fbot-arch §F1 판정 단일 지점).
ICON_GEN = os.path.join(os.path.expanduser("~"), ".claude", "skills", "fbot-icon",
                        "scripts", "fbot-icon-gen.py")


# 종료코드 계약 (prj3#Issue930) — 모듈 docstring «종료코드 계약» 이 정본 서술
RC_OK = 0
RC_DENY = 1       # 거부 — 호출자는 사유를 사람에게 보인다
RC_USAGE = 2      # 사용법 오류 — argparse 가 쓰는 값과 같다(호출 계약이 깨졌다는 뜻)
RC_INTERNAL = 3   # 내부 오류 — 판정 불능. 허가가 아니다

RETRY_WAIT = 0.3  # 일시 DB 잠금 재시도 전 대기(초) — 읽기 전용 명령만 1회 재시도한다


class FbotError(Exception):
    """fail-loud 용 — 판정 이전 단계의 인프라 오류. 종료코드 3(내부 오류)."""


class Reject(Exception):
    """게이트 판정 실패 — 판정 번호 + 사유. 종료코드는 `rc`(기본 1 거부).

    ⚠️ 첫 인자 `n` 은 판정 번호(① 레지스트리 ② policy ④ 깊이 ⑤ 동시 상주)이지 종료코드가 아니다.
    판정 불능(policy 로드 실패·하위 호출 실패)은 거부가 아니라 내부 오류라 `rc=RC_INTERNAL`,
    CLI 인자 조합 위반은 `rc=RC_USAGE` 로 명시한다(prj3#Issue930).
    """

    def __init__(self, n: int, reason: str, rc: int = RC_DENY):
        self.n = n
        self.reason = reason
        self.rc = rc
        super().__init__(f"판정 {CIRCLED[n]} 거부: {reason}")


# ── 경로·정책·카탈로그 ──────────────────────────────────────────────────────

def _aoa_dir_mod():
    """원장 디렉토리 판정 단일 지점(hooks/lib/fbot-aoa-dir.py, prj3#Issue1187·1198) — 스텁·env 누락을 조용히 읽지 않는다."""
    _sp = importlib.util.spec_from_file_location(
        "fbot_aoa_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-aoa-dir.py"))
    _m = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(_m)
    return _m


def aoa_dir() -> str:
    """원장 폴더 후보 — **검증 없음**(policy.yml 처럼 같은 폴더의 다른 파일을 찾는 자리용)."""
    return _aoa_dir_mod().candidate_dir()


def registry_path() -> str:
    """원장 DB 경로 — 진짜 원장이 아니면(스텁·부재·env 누락 후 빈 기본 위치) FbotError."""
    m = _aoa_dir_mod()
    try:
        return m.resolve_registry_path()
    except m.AoaDirError as e:
        raise FbotError(str(e))


def load_policy(keys=POLICY_KEYS) -> dict:
    """aoa policy.yml 의 fbot_* 키 로드. 파일·키 부재 = 판정 ② fail-loud (기본값 폴백 금지).

    `keys` 로 검증 대상을 갈아끼운다 — 배치(POLICY_KEYS)와 수명주기(LIFECYCLE_KEYS)는
    축이 달라, 한쪽 키 부재가 다른 쪽 기능을 죽이면 안 된다.
    """
    # prj3#Issue626 — **정책 수치의 정본은 prj3** 다. 데이터(registry.db·learn.db)는 용량 때문에
    #   prj5 에 남지만(zshenv 명시 결정) 수치는 prj3 소관이다. 폴백 순서가 핵심이다:
    #   ⓐ `aoa_dir()` 에 있으면 그것 — **테스트가 픽스처에 쓴 policy 를 계속 읽는다**
    #   ⓑ 없으면 prj3. 운영에서는 prj5 사본을 걷었으므로 여기로 온다
    #   순서를 뒤집으면 테스트가 운영 policy 를 읽어 픽스처가 무력해진다.
    #   ⓒ prj3#Issue696 — 그것도 없으면 배포 기본값 `policy_org.yml`. aoa_dir 쪽은 찾지 않는다.
    path = os.path.join(aoa_dir(), "policy.yml")
    if not os.path.exists(path):
        for _name in ("policy.yml", "policy_org.yml"):
            _p3 = os.path.join(os.path.expanduser("~"), ".claude", "data", "aoa", _name)
            if os.path.exists(_p3):
                path = _p3
                break
    if not os.path.exists(path):
        raise Reject(2, f"policy 로드 실패 — 파일 없음: {path}", rc=RC_INTERNAL)
    pol = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"^(fbot_[a-z_]+):\s*(\d+)", line)
            if m:
                pol[m.group(1)] = int(m.group(2))
    missing = [k for k in keys if k not in pol]
    if missing:
        raise Reject(2, f"policy 로드 실패 — {path} 에 키 부재: {', '.join(missing)}", rc=RC_INTERNAL)
    bad = [k for k in keys if pol[k] <= 0]
    if bad:
        raise Reject(2, f"policy 값 불량(양수 아님): {', '.join(f'{k}={pol[k]}' for k in bad)}", rc=RC_INTERNAL)
    return pol


# ── 수명주기 판정 (prj3#Issue481) ────────────────────────────────────────────

def bot_job_stats(con: sqlite3.Connection, bot_id: str) -> dict:
    """봇 귀속 job 통계 — 완료·실패 건수와 마지막 활동 시각.

    ⚠️ `cancelled` 는 완료에도 실패에도 넣지 않는다. 계약 §배분 상태가 *"취소는 성과가
       아니다"* 로 done 과 분리했듯, 워커가 일했다고 주장하지 않는 사건이라 실패율의
       분모에도 들어가면 안 된다 — 넣으면 취소가 많은 봇이 무능한 봇으로 오판된다.
    """
    ph = ",".join("?" * len(FBOT_JOB_KINDS))
    row = con.execute(
        f"SELECT SUM(status = 'done') AS done, SUM(status = 'failed') AS failed,"
        f" COUNT(*) AS total, MAX(created_at) AS last_at"
        f" FROM job WHERE owner = ? AND kind IN ({ph})",
        (bot_id, *FBOT_JOB_KINDS),
    ).fetchone()
    done = row["done"] or 0
    failed = row["failed"] or 0
    judged = done + failed
    return {
        "done": done, "failed": failed, "total": row["total"] or 0,
        "last_at": row["last_at"],
        "fail_pct": round(failed * 100 / judged, 1) if judged else 0.0,
    }


def judge_promote(stats: dict, pol: dict) -> tuple:
    """승격 요건 판정 (s2 확정: job N건 + 실패율 <M%). 사람 승인은 호출자 몫."""
    reasons = []
    if stats["done"] < pol["fbot_promote_job_min"]:
        reasons.append(f"완료 {stats['done']}건 < 요건 {pol['fbot_promote_job_min']}건")
    if stats["fail_pct"] >= pol["fbot_promote_fail_pct_max"]:
        reasons.append(f"실패율 {stats['fail_pct']}% ≥ 상한 {pol['fbot_promote_fail_pct_max']}%")
    return (not reasons), reasons


def judge_archive(bot: sqlite3.Row, stats: dict, pol: dict, now: int) -> tuple:
    """유휴 판정 2축 — ⓐ 마지막 job 이후 유휴 ⓑ 배치 후 무활동 조기회수.

    ⓑ 가 없으면 **한 번도 일하지 않은 봇은 판정 자체가 성립하지 않는다** — "마지막 job"
    이 없기 때문이다. 실측(2026-08-31)에서 13봇 중 8봇이 그 상태였다.
    """
    if stats["last_at"]:
        days = (now - stats["last_at"]) // 86400
        limit = pol["fbot_idle_archive_days"]
        return (days >= limit), f"마지막 활동 {days}일 전 (임계 {limit}일)", days
    days = (now - bot["created_at"]) // 86400
    limit = pol["fbot_unused_archive_days"]
    return (days >= limit), f"배치 {days}일 경과·활동 0건 (조기회수 임계 {limit}일)", days


def load_catalog() -> dict:
    """role 카탈로그 로드 — {role: base_color}. 카탈로그 부재는 fail-loud (판정 ① 의 전제).

    `status=archived` 인 role 은 **로드 자체에서 뺀다** (prj3#Issue480 직능 아카이브) —
    판정 ① 이 "미등재" 와 동일하게 거부하게 되어, 아카이브 검사 지점이 따로 늘지 않는다.
    부활(revive)은 status 제거 1줄이므로 이 함수는 상태를 캐시하지 않는다.
    """
    if not os.path.exists(CATALOG_PATH):
        raise FbotError(f"role 카탈로그 없음: {CATALOG_PATH} — fbot-icon 스킬로 초기화하라")
    roles = {}
    with open(CATALOG_PATH, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"^([a-z][a-z0-9_-]*):\s*shape=\S+\s+base=(#[0-9A-Fa-f]{6})", line)
            if m and "status=archived" not in line:
                roles[m.group(1)] = m.group(2)
    if not roles:
        raise FbotError(f"role 카탈로그 파싱 결과 0건: {CATALOG_PATH} — 형식 확인")
    return roles


# ── 외부 엔진 배정 (prj3#Issue1245) ───────────────────────────────────────────
# 사용자 지시(2026-11-01) «인사핀봇이 agy·codex 를 적극 사용해야 한다». 실측 30일 실업무 배분 developer 805건이 전부
#   Claude 몸체였고 codex-patcher 호출은 25건 — 채용은 사람(봇)만 앉히고 도구는 몸체 재량이었다. 인사가 배분마다
#   직능별 외부 엔진 기본 경로를 «배정»해 출근 컨텍스트에 싣는다(fbot-lead `outer_section`). 배분을 막지 않는다(판정 ⑥ 아님).
# 배정 원천 = 카탈로그 `tools=a|b` (직능 속성 SSOT — engine·checker 와 같은 자리). 용도 문구는 아래 표, 엔진은 이름 접두로 판다.
#   표 밖 이름은 엔진 None·용도 빈칸으로 그대로 싣는다(카탈로그가 이긴다 — 표는 설명일 뿐).
OUTER_TOOL_USE = {
    "codex-patcher": "테스트 러너가 있는 구현·버그 수정이면(격리 worktree 에서 patch 회수)",
    "codex-migrator": "3개 파일 이상 기계적 변경(이름·경로·API 이행·형식 통일)이면",
    "codex-test-auditor": "테스트가 주장한 성질을 실제로 검증하는지 볼 때",
    "codex-diff-reviewer": "커밋 전 변경분 독립 리뷰가 필요하면(버그·계약 위반·침묵 실패)",
    "codex-plan-checker": "plan·task 를 확정하기 전 실행 가능성 점검이 필요하면",
    "codex-arch-checker": "설계 문서와 구현이 어긋났는지 대조할 때",
    "codex-completion-auditor": "완료를 보고하기 전 명세 대비 HEAD 독립 검증",
    "agy-file-processor": "10KB 넘는 로그·문서를 읽어 요약해야 하면",
    # prj3#Issue1375_1 — 2차(prj3#Issue1347) lane 을 배정에 싣는다. agy 안 Claude 는 «독립된 눈» 이 아니므로 검증 자리 문구는 두지 않는다
    "agy-claude-worker": "여러 파일을 읽어 조사·검토만 하면 되는 일(호출처 추적·선례 조사·문서 대조)이면",
    "agy-patcher": "codex-patcher 가 불가(rc 3·4)일 때 같은 계약(worktree·patch)으로",
    "agy-visual-qa": "화면·캡처가 기대 상태인지 판정할 때",
    "agy-image-describer": "이미지 내용을 판독해야 하면",
    "agy-scrapper": "웹 페이지를 수집·요약해야 하면",
    "agy-diff-reviewer": "변경분 2차 의견이 필요하면(Gemini)",
    "img-add-codex": "삽화·이미지를 생성해야 하면",
}
OUTER_BRIEF_MAX = 900     # 출근 컨텍스트 몫(전체 상한 fbot-checkin.sh FBOT_CHECKIN_CTX_MAX 8,000)
# 증적 (prj3#Issue1247) — 배정을 안 쓴 몸체는 사유를 남긴다. **비차단**: 사용자 결정(2026-11-01) «Claude 가 메인 — 구독이 가장 큼» 이라
#   외부 엔진 호출을 완료 조건으로 걸지 않는다. 원장은 사용률 3분류(호출·예외·무응답)의 재료일 뿐이다. 🧪 FBOT_OUTER_EXEMPT 는 테스트 주입구
OUTER_EXEMPT_PATH = os.environ.get("FBOT_OUTER_EXEMPT") or os.path.join(
    os.path.expanduser("~"), ".claude", "data", "fbot", "outer-exempt.jsonl")
OUTER_EXEMPT_CMD = "python3 ~/.claude/hooks/fbot-hr-gate.py outer-exempt"


# 호출 방식 — agent 정의(`agents/<n>.md`)면 Agent, 스킬(`skills/<n>/`)이면 Skill. 🧪 FBOT_SCAR_ROOT 는 fbot-scout 와 같은 주입구
OUTER_SCAR_ROOT = os.environ.get("FBOT_SCAR_ROOT") or os.path.join(os.path.expanduser("~"), ".claude")


def tool_via(name: str):
    if os.path.exists(os.path.join(OUTER_SCAR_ROOT, "agents", f"{name}.md")):
        return "agent"
    if os.path.isdir(os.path.join(OUTER_SCAR_ROOT, "skills", name)):
        return "skill"
    return None


def _tool_engine(name: str):
    if name.startswith("codex-") or name.endswith("-codex"):
        return "codex"
    if name.startswith("agy-"):
        return "agy"
    return None


def _catalog_line_attrs(role: str) -> dict:
    """카탈로그에서 그 role 한 줄의 k=v 속성 — 아카이브·미등재·부재는 {} (배정은 판정 ① 과 달리 fail-loud 하지 않는다)."""
    if not role or not os.path.exists(CATALOG_PATH):
        return {}
    with open(CATALOG_PATH, encoding="utf-8") as fh:
        for line in fh:
            if not line.startswith(f"{role}:"):
                continue
            attrs = dict(kv.split("=", 1) for kv in line.split(":", 1)[1].split() if "=" in kv)
            return {} if attrs.get("status") == "archived" else attrs
    return {}


def outer_assignment(role) -> dict:
    """직능의 외부 엔진 배정 — 판정 단일 지점 (prj3#Issue1245). `{role, tools:[{name,engine,use}], engines}`."""
    names = [n for n in (_catalog_line_attrs(role).get("tools") or "").split("|") if n]
    tools = [{"name": n, "engine": _tool_engine(n), "via": tool_via(n), "use": OUTER_TOOL_USE.get(n, "")} for n in names]
    return {"role": role, "tools": tools, "engines": sorted({t["engine"] for t in tools if t["engine"]})}


# 유휴 신호 (prj3#Issue1375_1) — «지금 남는 한도와 거기로 가는 도구». 판정 기준은 outer-quota `is_idle`(balance) 그대로 읽기만 하고,
#   **쿼터 캐시만** 본다(출근·hook 경로에서 실측 금지 — 실측 약 6초, checkin-slow.log 재발 방지). 캐시가 없거나 낡으면 신호 없음.
#   Claude Max(몸체 자신)는 외부 엔진 묶음이 아니므로 뺀다. 묶음 → 배정 도구: codex=codex 엔진 · Claude·GPT=agy 안 Claude lane ·
#   Gemini=그 밖의 agy 도구
OUTER_IDLE_MAX_AGE_MIN = 360   # 캐시가 이보다 낡으면 유휴 줄 생략 (outer-quota claude_pressed_max_age_min 기본과 같은 값)
OUTER_AGY_CLAUDE_LANE = ("agy-claude-worker", "agy-patcher")
OUTER_QUOTA_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sh", "outer-quota.py")


def outer_idle_bundles(now=None) -> list:
    """유휴 외부 엔진 묶음 — balance() 의 idle 행 중 캐시가 OUTER_IDLE_MAX_AGE_MIN 이내인 것. 실패·캐시 없음은 [](fail-soft)."""
    try:
        sp = importlib.util.spec_from_file_location("_outer_quota_idle", OUTER_QUOTA_PY)
        oq = importlib.util.module_from_spec(sp); sp.loader.exec_module(oq)
        rows = oq.balance(now)
    except Exception:   # noqa: BLE001 — 안내 부속물이라 출근을 막지 않는다
        return []
    return [r for r in rows if r.get("idle") and r.get("provider") != "claude"
            and r.get("age_min") is not None and r["age_min"] <= OUTER_IDLE_MAX_AGE_MIN]


def _idle_tools(bundle: dict, tools: list) -> list:
    if bundle["provider"] == "codex":
        return [t["name"] for t in tools if t["engine"] == "codex"]
    lane = bundle["bundle"] == "Claude·GPT"
    return [t["name"] for t in tools if t["engine"] == "agy" and (t["name"] in OUTER_AGY_CLAUDE_LANE) == lane]


def outer_idle_line(role, now=None) -> str:
    """출근 안내 끝 유휴 묶음 1줄 — 유휴 묶음이 없거나 캐시가 없·낡으면 빈 문자열."""
    idle = outer_idle_bundles(now)
    if not idle:
        return ""
    tools = outer_assignment(role)["tools"]
    parts = []
    for b in idle:
        names = _idle_tools(b, tools)
        parts.append(f"{b['bundle']} {b['used_pct']:.0f}%" + (f" → `{'`·`'.join(names)}`" if names else ""))
    return "💤 남는 한도(2일 안 초기화·30% 미만 — 안 쓰면 소멸): " + " · ".join(parts)


# 배분 시점 외부 구현 적격 1줄 (prj3#Issue1375_4) — fbot-lead `outer_fit` 이 payload 에 fit=true 를 남긴 배분에만 싣는다.
#   상한 900자 안에 들이려 기존 문구를 줄였다(상한은 올리지 않는다 — 최악 길이는 test-fbot-outer-assign Q 가 고정)
#   F1 규모·F2 러너·F3 격리·F4 코드(정의는 fbot-lead `outer_fit`)
OUTER_FIT_LINE = "🎯 외부 구현 적격(F1~F4) — `codex-patcher` 먼저 · 안 맡기면 outer-exempt 에 틀린 조건(prj3#Issue1375_4)"


def outer_brief(role, now=None, fit=False) -> str:
    """출근 컨텍스트 «외부 엔진 배정» 절 — 배정이 없으면 빈 문자열. 끝에 유휴 묶음 1줄(쿼터 캐시만, Issue1375_1)과
    배분이 외부 구현 적격(`fit=True`)이면 적격 1줄(Issue1375_4). 넘치면 적격 줄이 아니라 앞 문구를 자른다."""
    a = outer_assignment(role)
    if not a["tools"]:
        return ""
    # prj3#Issue1270 — «상황 → 도구» 형태. 몸체가 목록을 훑고 지나치지 않게 트리거(상황)를 앞에, 도구를 뒤에 둔다
    lines = [f"## 외부 엔진 배정 — 인사핀봇 (prj3#Issue1245·1270)", "",
             f"주 실행자·판단은 Claude(나)다({role}). 아래 상황이면 **먼저 맡기고** 결과를 "
             "판단·적용·커밋한다(agent=Agent `subagent_type`, skill=Skill):"]
    for t in a["tools"]:
        tag = " · ".join(x for x in (t["engine"], t["via"]) if x)
        lines.append(f"- {t['use'] or '(상황 미기재)'} → `{t['name']}`" + (f" ({tag})" if tag else ""))
    lines.append("안 맡길 때(도구 불가 rc 3·몇 줄 수정·판단·설계)는 끝내기 전 1회: "
                 f"`{OUTER_EXEMPT_CMD} --reason '<사유>'`. 기록 없이 끝내면 1회 환기 — 완료는 막지 않는다(prj3#Issue1247·1270).")
    idle = outer_idle_line(role, now)
    if idle:
        lines.append(idle)
    tail = OUTER_FIT_LINE if fit else ""
    text = "\n".join(lines)
    room = OUTER_BRIEF_MAX - (len(tail) + 1 if tail else 0)
    if len(text) > room:
        text = text[:room - 1].rstrip() + "…"
    return text + ("\n" + tail if tail else "")


# 사용률 — 배분 직능별 «외부 엔진을 부른 봇» 비율. 사용 원장(data/{codex,agy}/usage.jsonl)의 `bot`(llm-gate 가 몸체 env
#   FBOT_ID 로 남김) 또는 종전 형태 `agent=fbot-…` 를 그 봇으로 셈한다. 테스트 픽스처 배분(임시 cwd)은 뺀다.
#   🧪 FBOT_OUTER_USAGE(os.pathsep 구분)는 테스트 주입구
OUTER_USAGE_PATHS = ([p for p in os.environ["FBOT_OUTER_USAGE"].split(os.pathsep) if p] if os.environ.get("FBOT_OUTER_USAGE") else
                     [os.path.join(os.path.expanduser("~"), ".claude", "data", p, "usage.jsonl") for p in ("codex", "agy")])
_TEST_CWD = ("/private/", "/var/", "/tmp")


def _usage_ts(rec) -> float:
    ts = rec.get("ts")
    if isinstance(ts, (int, float)):
        return float(ts)
    try:
        return time.mktime(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return 0.0


def _usage_kind(rec):
    """원장 한 줄의 종류 — 호출 정의의 **단일 지점**(prj3#Issue1356).
    `("call", None)` 실행 시도(ok·실행 실패·대체 실행 relay) · `("skip", 원인)` 실행 안 됨(policy-skip·gate-block·원인 불명 unavailable) ·
    `("none", None)` 호출이 아닌 알림 행(`notify:*` — codex-gate·agy-gate 의 차단·복구 통지). 종전엔 봇 귀속 행이면 결과와 무관하게 호출로 셌다."""
    res, cause = str(rec.get("result") or ""), rec.get("cause")
    if res.startswith("notify:"):
        return "none", None
    if cause in ("policy-skip", "gate-block"):
        return "skip", cause
    if res == "unavailable" or (rec.get("rc") == 3 and not res.startswith("relay:")):
        return "skip", "unavailable"                    # cause 필드 이전의 옛 행 — rc 3(도구 불가)은 실행되지 않았다
    return "call", None


def _row_bot(rec):
    agent = rec.get("agent") or "?"
    return rec.get("bot") or (agent if agent.startswith("fbot-") else None)


def _exempts(path, cut, until=None) -> dict:
    """{bot: [사유…]} — 기간 안 outer-exempt 기록(`until` 을 주면 그 시각 미만만 — prj3#Issue1355). 원장 부재·깨진 줄은 건너뛴다."""
    out = {}
    try:
        fh = open(path, encoding="utf-8")
    except (OSError, TypeError):
        return out
    with fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("bot") and _usage_ts(rec) >= cut and (until is None or _usage_ts(rec) < until):
                out.setdefault(rec["bot"], []).append(rec.get("reason") or "")
    return out


def outer_report(con, usage_paths, days: int = 30, now=None, exempt_path=None) -> dict:
    now = int(now or time.time())
    cut = now - days * 86400
    # 직능 귀속은 봇별 «배분 job 시각 순 목록» — 같은 worker 봇이 여러 직능 배분에 나와도 마지막 직능으로 덮어쓰지 않는다(prj3#Issue1356).
    #   호출 행은 그 시각 이전 가장 가까운 배분의 직능으로(앞선 기록이면 가장 이른 배분)
    bot_disp, roles = {}, {}
    # 구간은 [now-days, now) — 과거 시각을 now 로 주면(--until) 그 뒤 기록이 섞이지 않는다(prj3#Issue1355)
    for (pl_raw, created) in con.execute("SELECT payload, created_at FROM job WHERE kind = 'fbot_dispatch' AND created_at >= ? AND created_at < ?", (cut, now)):
        try:
            pl = json.loads(pl_raw or "{}")
        except ValueError:
            continue
        if (pl.get("cwd") or "").startswith(_TEST_CWD):
            continue
        role, wid = pl.get("role") or "?", pl.get("worker_bot_id") or ""
        r = roles.setdefault(role, {"dispatches": 0, "bots": set(), "used": set(), "calls": {}, "skipped": {}, "relay": 0,
                                    "fit_judged": 0, "fit_bots": set()})
        r["dispatches"] += 1
        if "outer_fit" in pl:                           # prj3#Issue1375_4 — 판정이 기록된 배분(null 포함 · 기능 이전 배분은 키 없음)
            r["fit_judged"] += 1
            if wid and isinstance(pl["outer_fit"], dict) and pl["outer_fit"].get("fit") is True:
                r["fit_bots"].add(wid)
        if wid:
            r["bots"].add(wid)
            bot_disp.setdefault(wid, []).append((created or 0, role))
    for lst in bot_disp.values():
        lst.sort()

    def role_of(bot, ts):
        lst = bot_disp.get(bot)
        if not lst:
            return None
        hit = lst[0][1]
        for t, rl in lst:
            if t <= ts:
                hit = rl
            else:
                break
        return hit

    unattributed = unattributed_skipped = 0
    for path in usage_paths:
        try:
            fh = open(path, encoding="utf-8")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                ts = _usage_ts(rec)
                if not (cut <= ts < now):
                    continue
                kind, cause = _usage_kind(rec)
                if kind == "none":
                    continue                                    # 알림 행 — 호출도 생략도 아니다
                bot = _row_bot(rec)
                role = role_of(bot, ts) if bot else None
                if not role:
                    if kind == "skip":
                        unattributed_skipped += 1
                    else:
                        unattributed += 1
                    continue
                r = roles[role]
                agent = rec.get("agent") or "?"
                if kind == "skip":                              # 실행 안 됨 — «생략·차단» 열로만 센다(사용한 봇이 아니다)
                    r["skipped"][cause] = r["skipped"].get(cause, 0) + 1
                    continue
                r["used"].add(bot)
                tool = agent if not agent.startswith("fbot-") else "(종전 기록)"
                r["calls"][tool] = r["calls"].get(tool, 0) + 1
                if str(rec.get("result") or "").startswith("relay:"):
                    r["relay"] += 1                             # codex 를 못 쓰고 agy·Sonnet 이 대신 실행한 호출
    ex = _exempts(exempt_path, cut, until=now)
    out = {}
    total = {"bots": 0, "used_bots": 0, "exempt_bots": 0, "silent_bots": 0, "skipped": 0}
    for role, r in roles.items():
        tools = [t["name"] for t in outer_assignment(role)["tools"]]
        exempt = {b for b in r["bots"] if b in ex and b not in r["used"]}
        rest = len(r["bots"] - r["used"] - exempt)
        # 배정 없는 직능(관리직·도구 미기재)은 응답할 배정이 없다 — «무응답» 이 아니라 «해당 없음»(prj3#Issue1355)
        v = {"dispatches": r["dispatches"], "bots": len(r["bots"]), "used_bots": len(r["used"]),
             "exempt_bots": len(exempt), "silent_bots": rest if tools else 0, "na_bots": 0 if tools else rest,
             "assigned": bool(tools), "exempt_reasons": [x for b in sorted(exempt) for x in ex[b]][:5],
             "calls": r["calls"], "skipped": r["skipped"], "relay_calls": r["relay"], "tools": tools,
             # prj3#Issue1375_4 — 적격 대비 호출률: 적격 배분을 받은 봇 수 · 그중 외부 엔진을 부른 봇 수(같은 직능 구간 귀속)
             "fit_judged": r["fit_judged"], "fit_bots": len(r["fit_bots"]), "fit_used_bots": len(r["fit_bots"] & r["used"])}
        out[role] = v
        if tools:
            for k in total:
                total[k] += v[k] if k != "skipped" else sum(r["skipped"].values())
    return {"days": days, "until": now, "roles": out, "assigned_total": total,
            "unattributed": unattributed, "unattributed_skipped": unattributed_skipped}


# ── 강화 (prj3#Issue1270) — 몸체 단위 상태·끝내기 직전 환기·팀장 수령 표시. 전부 **비차단** (Claude 가 메인) ──────────

def outer_usage(bot, since, usage_paths=None, exempt_path=None) -> dict:
    """한 봇이 `since`(epoch) 이후 남긴 외부 엔진 호출·생략·예외 — `{n, calls:{도구:수}, skipped:수, exempt:[사유…]}`. 원장 부재·깨진 줄은 0 으로 센다.
    호출 정의는 `outer_report` 와 같다(`_usage_kind` — 실행 시도만 n, 생략·차단은 skipped, 알림 행은 무시, prj3#Issue1356)."""
    paths = OUTER_USAGE_PATHS if usage_paths is None else usage_paths
    calls, skipped = {}, 0
    for path in paths:
        try:
            fh = open(path, encoding="utf-8")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if _usage_ts(rec) < since:
                    continue
                agent = rec.get("agent") or "?"
                if _row_bot(rec) != bot:
                    continue
                kind, _ = _usage_kind(rec)
                if kind == "skip":
                    skipped += 1
                elif kind == "call":
                    tool = agent if not agent.startswith("fbot-") else "(종전 기록)"
                    calls[tool] = calls.get(tool, 0) + 1
    ex = _exempts(OUTER_EXEMPT_PATH if exempt_path is None else exempt_path, since)
    return {"n": sum(calls.values()), "calls": calls, "skipped": skipped, "exempt": ex.get(bot, [])}


def outer_line(bot, role, since, usage_paths=None, exempt_path=None) -> str:
    """팀장·인사가 한눈에 보는 한 줄 — 호출 n / 예외 사유 / 무응답. 배정 없는 직능·봇 없음은 빈 문자열(표시하지 않는다)."""
    tools = [t["name"] for t in outer_assignment(role)["tools"]]
    if not bot or not tools:
        return ""
    u = outer_usage(bot, since, usage_paths, exempt_path)
    if u["n"]:
        s = "외부 엔진 호출 %d(%s)" % (u["n"], ", ".join(f"{k} {v}" for k, v in sorted(u["calls"].items(), key=lambda kv: -kv[1])))
    elif u["exempt"]:
        s = "외부 엔진 예외 — " + u["exempt"][0].replace("\n", " ")[:80]
    elif u["skipped"]:
        s = "외부 엔진 생략·차단 %d(시도했으나 정책·게이트로 실행 안 됨)" % u["skipped"]
    else:
        s = "외부 엔진 무응답(배정 %s)" % "|".join(tools)
    return s[:200]


HANDOFF_DIR = os.environ.get("FBOT_HANDOFF_DIR")     # 🧪 테스트 주입구 — 기본 ~/.claude/.fbot-handoff (fbot-idle.sh 와 같은 마커 자리)
_SID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def _bot_role(bot) -> str:
    try:
        con = connect()
        try:
            row = con.execute("SELECT role FROM bot WHERE bot_id = ?", (bot,)).fetchone()
        finally:
            con.close()
        return (row[0] if row else "") or ""
    except Exception:  # noqa: BLE001 — 환기 판정 불능은 «환기 없음» (완료를 막지 않는다)
        return ""


def cmd_outer_nudge(args) -> int:
    """몸체가 끝내기 직전(Stop) 1회 환기 — 배정 도구를 한 번도 안 부르고 outer-exempt 도 없으면 block JSON 1줄 (prj3#Issue1270).

    **비차단**: 같은 몸체(세션)에 1회뿐이고 두 번째 Stop 은 무조건 통과한다. 어떤 실패도 rc 0 + 빈 출력(환기 없음)이다.
    몸체 시작 = 결속 마커 `sid-<SID>.id` 의 mtime — 그 이전 호출은 이 몸체 몫이 아니다."""
    try:
        sid, bot = (args.session_id or "").strip(), (args.bot_id or os.environ.get("FBOT_ID") or "").strip()
        if not bot or not _SID_RE.match(sid):
            return 0
        hd = HANDOFF_DIR or os.path.join(os.path.expanduser("~"), ".claude", ".fbot-handoff")
        marker, once = os.path.join(hd, f"sid-{sid}.id"), os.path.join(hd, f"outer-nudged-{sid}")
        if not os.path.exists(marker) or os.path.exists(once):
            return 0
        role = args.role or _bot_role(bot)
        tools = [t["name"] for t in outer_assignment(role)["tools"]]
        if not tools:
            return 0
        u = outer_usage(bot, os.path.getmtime(marker))
        if u["n"] or u["exempt"] or u["skipped"]:       # 생략·차단도 «시도» 의 증적이다 — 다시 환기하지 않는다(prj3#Issue1356)
            return 0
        open(once, "w").close()
        print(json.dumps({"decision": "block",     # Stop 훅 출력은 한 줄 JSON — dispatch-stop 이 block 사유를 병합한다
              "reason": ("[외부 엔진 환기 1회 — 완료를 막지 않는 환기다] 이번 작업에서 배정 도구(%s)를 한 번도 부르지 않았고 예외 기록도 없다. "
                         "맡길 상황이 남았으면 지금 먼저 맡기고, 아니면 `%s --reason '<사유 1줄>'` 를 남긴 뒤 그대로 끝내라. "
                         "이 환기는 같은 몸체에 1회뿐이다(prj3#Issue1270).") % ("·".join(tools), OUTER_EXEMPT_CMD)}, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001 — 환기 실패가 몸체 종료를 막지 않는다(삼킴은 기록한다)
        _DB.swallowed("hr.outer-nudge", e)
    return 0


# ── DB ──────────────────────────────────────────────────────────────────────

def _busy_ms():
    """잠금 대기(ms) 주입 — `FBOT_HR_GATE_BUSY_MS`. **테스트 전용**(진짜 잠금을 수십 ms 로 재현). 미설정·불량이면 None → 기본값."""
    try:
        v = int(os.environ.get("FBOT_HR_GATE_BUSY_MS", ""))
    except ValueError:
        return None
    return v if v >= 0 else None


def connect() -> sqlite3.Connection:
    return _DB.connect(registry_path(), busy_ms=_busy_ms())


def month_key(now: float | None = None) -> str:
    return time.strftime("%Y-%m", time.localtime(now if now is not None else time.time()))


def budget_spent(con: sqlite3.Connection, month: str) -> int:
    row = con.execute(
        "SELECT value FROM kv WHERE ns = ? AND key = ?", (BUDGET_NS, month)
    ).fetchone()
    return int(row["value"]) if row is not None else 0


def chain_depth(con: sqlite3.Connection, parent_id: str | None, limit: int) -> tuple[int, list]:
    """신규 스폰의 깊이 = parent 체인 길이 + 1. 부모 없음(root) = 1.

    체인 역추적은 limit+2 스텝에서 중단(순환 방어 — 초과분은 어차피 거부).
    미등록 parent·parent 순환은 **거부**(판정 ④, 종료코드 1) — 유령 부모를 조상으로 인정하지 않는다.
    종전엔 FbotError(종료코드 2)라 argparse 오류와 구분되지 않아 호출자가 fail-open 했다(prj3#Issue930).
    """
    chain = []
    cur = parent_id
    while cur is not None:
        row = con.execute(
            "SELECT bot_id, parent_bot_id FROM bot WHERE bot_id = ?", (cur,)
        ).fetchone()
        if row is None:
            raise Reject(4, f"미등록 parent 봇: {cur} — 체인 역추적 불가")
        if cur in chain:
            raise Reject(4, f"parent 체인 순환 감지: {' → '.join(chain + [cur])}")
        chain.append(cur)
        if len(chain) > limit + 1:  # 이미 상한 초과 확정 — 더 걸을 이유 없음
            break
        cur = row["parent_bot_id"]
    return len(chain) + 1, chain


BODY_KIND = "fbot_body"   # fbot-state.py BODY_KIND — 관리직 몸체 원장(prj3#Issue757 T15)


def active_count(con: sqlite3.Connection) -> int:
    """동시 상주 = **몸체 수** (계약 판정 ⑤ · prj3#Issue757 T15 ③ — 설계 fbot-arch §다중성 «몸체 원장»).

    활성 봇(state != checkout) 1개 = 몸체 1 이 기본이고, 관리직이 살아 있는 몸체를 여럿 가지면 그 초과분을 더한다.
    몸체 원장을 쓰지 않는 워커·스위치 꺼짐에서는 종전 «활성 봇 수» 와 같다."""
    now = int(time.time())
    return con.execute(
        "SELECT (SELECT COUNT(*) FROM bot WHERE state != 'checkout')"
        " + COALESCE((SELECT SUM(n - 1) FROM (SELECT COUNT(*) AS n FROM job j JOIN bot b ON b.bot_id = j.owner"
        "   WHERE j.kind = ? AND j.status = 'open' AND (j.lease_until IS NULL OR j.lease_until > ?)"
        "     AND b.state != 'checkout' GROUP BY j.owner)), 0) AS c",
        (BODY_KIND, now)).fetchone()["c"]


def ensure_bot_icon(bot_id: str, role: str) -> tuple:
    """채용 시 개체 아이콘을 생성하고 (상대경로, 개체색) 을 돌려준다.

    왜 채용 경로에 있는가 — 아이콘·색은 레지스트리 레코드의 필드이고, 그 레코드를 만드는
    유일한 지점이 채용이다(prj3#Issue438 실측: 이 배선이 없어 13봇 중 12봇의 icon 이 NULL
    이었고, color 에는 role 기본색이 들어가 같은 role 봇이 전부 동색이었다).

    실패는 fail-soft — 아이콘은 **표시 품질**이지 채용 판정 요소가 아니다. 다만 조용히
    넘기지 않고 (None, None) 을 돌려 호출부가 경고를 기록하게 한다.
    """
    if not os.path.exists(ICON_GEN):
        return (None, None)
    try:
        proc = subprocess.run(
            [sys.executable, ICON_GEN, "gen", "--role", role, "--bot-id", bot_id, "--json"],
            capture_output=True, text=True, timeout=10)
        if proc.returncode != 0:
            return (None, None)
        d = json.loads(proc.stdout)
        return (d.get("rel_path"), d.get("color"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return (None, None)


def emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ── 판정 ④⑤ 공통 (hire·check 공용 — 판정 로직 중복 구현 금지) ──────────────

def depth_reject(con, who, reason: str):
    """스폰 깊이 거부 — 원장 이벤트 `hr-reject` 1건 + Reject(4). 깊이 거부의 단일 기록 지점 (prj3#Issue905).
    기록 실패는 조용히 넘어간다(record_event 계약) — 거부 자체는 그대로 난다."""
    st = _state_mod()
    if st is not None:
        st.record_event(con, who or "-", "hr-reject", f"depth · {reason}")
    raise Reject(4, reason)


def judge_depth(con, parent_id, pol, who=None) -> int:
    limit = pol["fbot_spawn_depth_limit"]
    depth, chain = chain_depth(con, parent_id, limit)
    if depth > limit:
        depth_reject(con, who or parent_id,
                     f"스폰 깊이 초과 — 깊이 {depth} > 상한 {limit} (체인: {' → '.join(reversed(chain))} → 신규)")
    return depth


def judge_concurrent(con, pol) -> int:
    limit = pol["fbot_concurrent_limit"]
    n = active_count(con)
    if n >= limit:
        raise Reject(5, f"동시 상주 초과 — 활성 몸체(활성 봇 + 관리직 추가 몸체) {n}개 ≥ 상한 {limit}")
    return n


def validate_hire_bot_id(bot_id: str) -> str:
    """Issue834 — 채용 id 가 매뉴얼 파생 색인의 project_id 이름공간을 침범하지 않게 한다."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-manual-review.py")
    spec = importlib.util.spec_from_file_location("_fbot_manual_review_for_hr", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        raise FbotError(f"매뉴얼 색인 예약어 로드 실패: {e}")
    if bot_id == mod.INDEX_PROJECT_ID:
        raise Reject(1, f"채용 bot_id 예약어 충돌: {bot_id!r} — 매뉴얼 색인 project_id 이름공간")
    return bot_id


# ── 서브커맨드 ──────────────────────────────────────────────────────────────

def cmd_hire(args) -> int:
    """채용 — 판정 5종 계약 순서. 전부 통과 → 예산 원자 차감 → fbot-state.py register."""
    validate_hire_bot_id(args.bot_id)
    con = connect()
    try:
        # ① 레지스트리 조회 — 중복 bot_id 거부 + role 카탈로그 검증
        dup = con.execute("SELECT bot_id FROM bot WHERE bot_id = ?", (args.bot_id,)).fetchone()
        if dup is not None:
            raise Reject(1, f"중복 bot_id: {args.bot_id} — 이미 레지스트리에 등록된 봇")
        catalog = load_catalog()
        if args.role not in catalog:
            raise Reject(1, f"미등재 role: {args.role!r} — 카탈로그 허용값 {', '.join(sorted(catalog))} (등록은 fbot-icon 스킬 ⑤단계 절차)")

        # ② policy 판정 — 값 로드 실패 시 fail-loud
        pol = load_policy()

        # ③ (prj3#Issue697 제거) 월 채용 상한 — 번호만 비워 둔다
        month = month_key()

        # ④ 스폰 깊이 — parent_bot_id 체인 역추적 ≤ limit
        depth = judge_depth(con, args.parent, pol)

        # ⑤ 동시 상주 — state != checkout 봇 수 < limit
        actives = judge_concurrent(con, pol)

        # ── 전 판정 통과 → 월 채용 집계 증분 (차단 아님 — prj3#Issue697) ──
        now = int(time.time())
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute(
                "INSERT INTO kv (ns, key, value, expires_at, updated_at, updated_by)"
                " VALUES (?,?,?,NULL,?,'fbot-hr-gate')"
                " ON CONFLICT(ns, key) DO UPDATE SET"
                "   value = CAST(CAST(value AS INT) + 1 AS TEXT), updated_at = excluded.updated_at",
                (BUDGET_NS, month, "1", now),
            )
        except Exception:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
        spent_after = budget_spent(con, month)
    finally:
        con.close()

    # ── 채용 완료 = fbot-state.py register 호출 (등록 로직 중복 구현 금지) ──
    # 아이콘·개체색은 생성기에 물어본다. 계약은 "종류별 동형 도형 + **개체별** 색"이므로
    #   role 기본색은 생성기가 실패했을 때의 최후 폴백일 뿐이다.
    icon_rel, icon_color = ensure_bot_icon(args.bot_id, args.role)
    reg_cmd = [
        sys.executable, STATE_PY, "register",
        "--bot-id", args.bot_id, "--role", args.role, "--title", args.title,
        "--career", args.career,
        "--color", args.color or icon_color or load_catalog()[args.role],
    ]
    if args.parent:
        reg_cmd += ["--parent", args.parent]
    if args.prj is not None:
        reg_cmd += ["--prj", str(args.prj)]
    if args.icon or icon_rel:
        reg_cmd += ["--icon", args.icon or icon_rel]
    if getattr(args, "tmux_target", None):
        reg_cmd += ["--tmux-target", args.tmux_target]
    if getattr(args, "session_id", None):
        reg_cmd += ["--session-id", args.session_id]
    if getattr(args, "state", None):
        # prj3#Issue796 — 몸체 없는 채용(총괄 staffing 생성)은 cold 로 적는다. 판정은 여기, 등록은 register (중복 구현 금지)
        reg_cmd += ["--state", args.state]
    proc = subprocess.run(reg_cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        # register 실패 → 차감분 환불 후 fail-loud (예산 유령 차감 금지)
        con = connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "UPDATE kv SET value = CAST(MAX(CAST(value AS INT) - 1, 0) AS TEXT), updated_at = ?"
                " WHERE ns = ? AND key = ?",
                (int(time.time()), BUDGET_NS, month_key()),
            )
            con.execute("COMMIT")
        finally:
            con.close()
        raise FbotError(
            f"판정 5종 통과했으나 register 실패(예산 환불 완료): {proc.stderr.strip() or proc.stdout.strip()}"
        )
    bot = json.loads(proc.stdout).get("bot", {})

    out = {
        "ok": True, "action": "hire", "verdict": "허가",
        "bot_id": args.bot_id, "role": args.role, "depth": depth,
        "active_before": actives,
        "budget": {"ns": BUDGET_NS, "month": month, "spent": spent_after, "blocking": False},
        "bot": bot,
        "outer_tools": [t["name"] for t in outer_assignment(args.role)["tools"]],   # prj3#Issue1245 — 채용 때 배정 공개
    }
    if not icon_rel:
        # 아이콘 생성 실패는 채용을 막지 않지만 조용히 넘기지도 않는다 — hub 카드가
        #   색 dot 으로만 뜨는 이유를 나중에 추적할 수 있어야 한다.
        out["warning"] = ("아이콘 생성 실패 — 개체 아이콘 없이 등록됨"
                          f" (생성기: {ICON_GEN}). hub 는 role 아이콘·색 dot 으로 폴백한다")
    if args.role == "lead" and args.prj is not None:
        out["seat"] = _bind_lead_seat(args.bot_id, args.prj)
    emit(out)
    return 0


def _bind_lead_seat(bot_id: str, prj: int) -> dict:
    """prj3#Issue689 — 채용한 팀장을 그 prj 의 **빈 lead 자리**에 앉힌다.

    채용이 자리를 안 채워 `fbot-lead-cg`(2026-09-24)가 `prj=7`·`seat_id=NULL` 로 남았고,
    그 결과 상비 보호(자리 요구)에서 빠지고 보드에서도 사라졌다. 자리 판정·기록은
    `fbot-org.py bind` 가 소유하므로 여기서는 부르기만 한다. 실패해도 채용은 유효하다
    (fail-soft) — 대신 결과에 남겨 `check-pm` 의 `unseated` 와 함께 추적되게 한다.
    """
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-org.py")
    try:
        spec = importlib.util.spec_from_file_location("fbot_org", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        got = mod.resolve(prj)
        seats = [s for s in (got.get("seats") or []) if s.get("role") == "lead"]
        if not seats:
            return {"ok": False, "error": f"prj{prj} 조직 선언에 lead 자리 없음"}
        con = connect()
        try:
            taken = {r[0] for r in con.execute(
                "SELECT seat_id FROM bot WHERE seat_id IS NOT NULL AND bot_id != ?", (bot_id,))}
        finally:
            con.close()
        free = [s for s in seats if s["addr"] not in taken]
        if not free:
            return {"ok": False, "error": f"prj{prj} lead 자리 전부 점유 — 수동 bind 필요"}
        return mod.bind(bot_id, free[0]["addr"], prj=prj, apply=True)
    except Exception as e:                       # 채용을 되돌리지 않는다 — 기록만 남긴다
        return {"ok": False, "error": f"자리 결속 실패: {e}"}


def move_career(bot_id: str, to: str, reason: str) -> None:
    """기록은 state.py 가 한다 — `hire`→`register` 와 동일한 판정/기록 분리.

    상비 role 보호·전이 규칙은 그쪽 계층이 소유하므로, 게이트가 판정을 통과시켜도
    기록 계층이 거부하면 그대로 실패한다(이중 방어).
    """
    r = subprocess.run(
        [sys.executable, STATE_PY, "career", "--bot-id", bot_id, "--to", to, "--reason", reason],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise Reject(2, f"career 전이 실패({bot_id} → {to}): {(r.stderr or r.stdout).strip()}", rc=RC_INTERNAL)


def lifecycle_candidates(con, pol, now, mode):
    """수명주기 후보 스캔 — 상비봇과 이미 해고된 봇은 대상에서 뺀다.

    ⚠️ 상비 판정은 **role + parent 없음**이다. role 만 보면 `fbot-chief-issue331`
       (role=chief, parent=fbot-lead) 같은 이슈 워커까지 영구 보호되어, 정작 정리
       대상인 워커가 상비봇 행세를 하며 남는다(2026-08-31 실측으로 좁힌 조건).
       최종 방어는 기록 계층(fbot-state.py `is_core_bot`)이 한 번 더 한다 — 여기는
       후보에서 빼는 것이고 거기는 전이 자체를 막는 것이라 역할이 다르다.
    """
    out = []
    # prj3#Issue887 — 상비 판정은 `fbot-state.is_core_bot` 단일 지점이다. 사본을 두면 한쪽만 갱신돼 갈라진다
    #   (Issue614 ⓑ 본사 축이 여기만 빠져 본사 팀장이 휴직·해고 후보로 잡혔다).
    #   적재 실패 시에만 아래 폴백(ⓐ·ⓑ 모두 반영한 사본)으로 떨어진다 — 후보 스캔은 HR 을 멈추지 않는다.
    _sm = _state_mod()

    def _is_core(b) -> bool:
        if _sm is not None:
            return bool(_sm.is_core_bot(b))
        if b["role"] == "lead":
            return bool(b["seat_id"]) and (b["prj"] is not None or b["parent_bot_id"] is None)
        return b["role"] in CORE_ROLES and b["parent_bot_id"] is None

    for bot in con.execute("SELECT * FROM bot ORDER BY created_at").fetchall():
        _core = _is_core(bot)
        if _core:
            continue  # 계약 §조직 — 상비봇 영구 제외
        if bot["career"] == "terminated":
            continue
        stats = bot_job_stats(con, bot["bot_id"])
        if mode == "promote":
            if bot["career"] != "probation":
                continue
            ok, why = judge_promote(stats, pol)
            if ok:
                out.append({"bot_id": bot["bot_id"], "title": bot["title"], "role": bot["role"],
                            "career": bot["career"], "stats": stats, "verdict": "승격 가능"})
            continue
        if mode == "archive":
            if bot["career"] == "leave":
                continue
            hit, why, days = judge_archive(bot, stats, pol, now)
            if hit:
                out.append({"bot_id": bot["bot_id"], "title": bot["title"], "role": bot["role"],
                            "career": bot["career"], "idle_days": days, "reason": why,
                            "stats": stats})
            continue
        if mode == "fire":
            # 해고 후보는 **휴직자 중에서만** 나온다 — 되돌릴 수 있는 단계를 반드시 거친다
            if bot["career"] != "leave":
                continue
            hit, why, days = judge_archive(bot, stats, pol, now)
            if hit:
                out.append({"bot_id": bot["bot_id"], "title": bot["title"], "role": bot["role"],
                            "career": bot["career"], "idle_days": days, "reason": why,
                            "stats": stats})
    return out


def _state_mod():
    """fbot-state.py 모듈 적재 — 판정 함수 재사용용. 실패는 None(호출처가 종전 경로로 떨어진다)."""
    try:
        import importlib.util as _il
        sp = _il.spec_from_file_location("fbot_state_v", STATE_PY)
        mod = _il.module_from_spec(sp); sp.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def _bind_verdict(row) -> str:
    """fbot-state.py `bind_occupancy_verdict` 재사용 (prj3#Issue734) — 판정을 복제하면 두 벌이 되어 갈라진다.
    wake 는 결속 세션을 들고 오지 않으므로 incoming_sid 는 빈 값이다. 로드 실패는 `unknown`(종전 경로)."""
    mod = _state_mod()
    try:
        return mod.bind_occupancy_verdict(row, "")[0] if mod else "unknown"
    except Exception:
        return "unknown"


def _manager_live_bodies(con, row):
    """관리직 생존 몸체 수 — fbot-state `_manager_live_bodies` 재사용 (prj3#Issue1234_1).
    None = 관리직 아님(종전 1:1 판정) · 정수 = 생존 몸체 수. 판정 재료를 못 얻으면 1(모르면 산 것으로 — 강제 회수 금지)."""
    mod = _state_mod()
    try:
        if not (mod and mod.multibody_enabled() and mod._is_nonexec(row["role"], on_error=False)):
            return None
        return int(mod._manager_live_bodies(con, row["bot_id"], int(time.time())))
    except Exception:
        return 1


def _body_add_verdict(con, row, flow) -> bool:
    """prj3#Issue757 T15 ③ — 살아 있는 관리직에 **새 흐름**이면 거절 대신 몸체 추가(상한 안).

    판정은 fbot-state 단일 지점 — 스위치(`multibody_enabled`) · 관리직(`_is_nonexec`, 적재 실패는 False) ·
    흐름 잠금·상한(`body_admit`, 결속과 같은 함수). 흐름이 없거나 판정 재료가 없으면 False(종전 «활동 중» 거절)."""
    if not flow:
        return False
    mod = _state_mod()
    if mod is None:
        return False
    try:
        if not (mod.multibody_enabled() and mod._is_nonexec(row["role"], on_error=False)):
            return False
        mod.body_admit(con, row, flow, int(time.time()))
    except mod.FbotError as e:
        raise Reject(1, f"몸체 추가 불가: {e}")
    return True


def _never_attended(row) -> bool:
    """fbot-state.py `never_attended` 재사용 (prj3#Issue970) — 미출근 신규(checkin·세션·활동 기록 없음)는 cold 와 같이 깨운다.
    등록 경로(배분 동반 채용 = 기본 checkin · staffing 생성 = checkout, prj3#Issue796)가 무엇이든 wake 판정은 같다.
    로드 실패는 False(종전 «활동 중» 판정 — fail-closed)."""
    mod = _state_mod()
    try:
        return bool(mod.never_attended(row)) if mod else False
    except Exception:
        return False


def cmd_wake(args) -> int:
    """`hire` 의 형제 (prj3#Issue498 ⓐ) — 있는 개체를 깨운다.

    hire=없는 개체를 만든다(카탈로그+예산+등록) / wake=있는 개체의 세션을 다시 띄운다.
    새 개체가 아니므로 예산 차감 없음 — 판정은 **동시 상주 상한 하나**다(폭주 가드는 유지).
    세션 기동 집행은 dispatch 와 같은 계약으로 **호출자(fpm-do/Agent) 몫** — 여기는 판정과
    복귀 기록까지. `checkout` 은 부재가 아니라 cold(대기)다 — 계약 §상태 기계 ⓓ.
    """
    pol = load_policy()
    con = connect()
    body_add = False
    try:
        row = con.execute("SELECT * FROM bot WHERE bot_id = ?", (args.bot,)).fetchone()
        if row is None:
            raise Reject(1, f"미등록 봇: {args.bot} — 없는 개체는 wake 가 아니라 hire 다")
        if row["career"] == "terminated":
            raise Reject(1, f"해고된 봇: {args.bot} — 종결 상태는 깨우지 않는다(재채용은 hire)")
        # prj3#Issue839 ① — 정직(suspended)은 인사 판정의 결과라 기상이 풀지 않는다. 정직은 career 사영에
        #   대응값이 없어(grade 로 보인다) career 만 보면 휴직 복귀와 같은 «허가» 로 흘러간다 — 재직 축을 본다.
        #   reap 보다 앞에서 거절한다(거절할 개체의 잔류 몸체를 건드리지 않는다). 해제는 `employment --to employed`
        if "employment" in row.keys() and row["employment"] == "suspended":
            raise Reject(1, f"정직 중인 봇: {args.bot} — wake 는 정직을 풀지 않는다"
                            "(인사 판정 해제: fbot-state.py employment --to employed)")
        if row["state"] != "checkout" and not _never_attended(row):
            # prj3#Issue734 — 생사 판정은 bind 와 **같은 함수**(`bind_occupancy_verdict`)가 한다. 종전엔
            #   reap 의 idle 유예(2h) 뒤에 숨어, bind 가 `dead` 로 보는 몸체(lease 만료·입력 대기)를 wake 는
            #   «활동 중» 으로 거절했다(2026-09-27 나래 실측 — 인박스 3건 방치). dead 면 reap 에 --force 를 준다.
            live = _manager_live_bodies(con, row)
            if live:
                # prj3#Issue1234_1 (C1) — 관리직에 생존 몸체가 있으면 bind 판정(lease 만 봄)의 dead 로 `--force` 회수하지 않는다.
                #   몸체별 사망 판정은 reap 의 body_liveness 가 한다(유휴 ≠ 사망 — 수신대기 몸체는 닫히지 않는다). 새 흐름은 아래 몸체 추가
                verdict = "body_liveness"
            else:
                # 워커(1:1)와 생존 몸체 0 인 관리직은 종전 판정 — `--force` 가 닫을 살아 있는 몸체가 없다
                verdict = _bind_verdict(row)
            # prj3#Issue699_5 — 원장이 «활동 중» 이어도 몸체가 이미 죽었을 수 있다(SessionEnd 누락).
            #   그때 거절만 하면 reap 유예가 끝날 때까지 교착한다(2026-09-26 실측 — 나래 수동 checkout).
            #   사망 판정은 reap 한 곳이 소유한다 — 여기서 새로 판정하지 않고 그 봇만 reap 시켜 본다.
            r = subprocess.run([sys.executable, STATE_PY, "reap", "--apply", "--bot-id", args.bot]
                               + (["--force"] if verdict == "dead" else []),
                               capture_output=True, text=True)
            try:
                rp = json.loads(r.stdout or "")
            except ValueError:
                rp = None
            if r.returncode != 0 or not isinstance(rp, dict):
                # 잔류 판정을 못 한 것이지 «활동 중» 을 확인한 것이 아니다 — 원인을 가리지 않는다
                raise Reject(2, f"잔류 판정 실패(reap rc={r.returncode}): "
                                f"{((r.stderr or r.stdout) or '').strip()[:300]}", rc=RC_INTERNAL)
            if args.bot not in (rp.get("reaped") or []):
                body_add = _body_add_verdict(con, row, getattr(args, "flow", None))
                if not body_add:
                    raise Reject(1, f"이미 활동 중: {args.bot} (state={row['state']} · 점유 판정 {verdict}) — wake 불요, "
                                    "SendMessage 로 직접(매니저면 인박스 넛지가 본다)")
            row = con.execute("SELECT * FROM bot WHERE bot_id = ?", (args.bot,)).fetchone()
        judge_concurrent(con, pol)   # ⑤ 동시 상주 상한 — hire 와 같은 판정 재사용
    finally:
        con.close()
    # career 휴직이면 복귀(계약 §career 전이: 재출근=자동 복귀·승인 불요) — 기록은 state.py 경유
    revived = False
    if row["career"] == "leave":
        r = subprocess.run([sys.executable, STATE_PY, "career", "--bot-id", args.bot,
                            "--to", "active", "--reason", "wake 재출근 자동 복귀 (Issue498)"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise Reject(2, f"휴직 복귀 실패: {(r.stderr or r.stdout).strip()}", rc=RC_INTERNAL)
        revived = True
    out = {"ok": True, "action": "wake", "verdict": "허가", "bot_id": args.bot,
           "career_revived": revived,
           "next": "세션 기동은 호출자 몫(fpm-do/Agent — dispatch 와 동일 계약). "
                   "기동되면 SessionStart 훅이 checkin 을 기록한다"}
    if getattr(args, "flow", None):
        out["flow"] = args.flow
    if body_add:
        # prj3#Issue757 T15 ③ — 몸체는 새 세션이 `bind --flow` 로 결속할 때 생긴다(여기는 판정만 — 기동은 호출자)
        out.update({"body_add": True,
                    "next": f"관리직 몸체 추가 — 호출자가 env FBOT_FLOW={args.flow} 로 새 세션을 기동한다(checkin 이 합류)"})
    emit(out)
    return 0


def cmd_promote(args) -> int:
    """승격 판정 — 기본은 후보 목록만. `--apply --bot-id` 가 사람 승인 1회를 대신한다."""
    pol = load_policy(LIFECYCLE_KEYS)
    now = int(time.time())
    con = connect()
    try:
        cands = lifecycle_candidates(con, pol, now, "promote")
    finally:
        con.close()
    if not args.apply:
        emit({"ok": True, "action": "promote", "mode": "판정만", "count": len(cands),
              "candidates": cands,
              "next": "집행은 --apply --bot-id ID (자동 승격 금지 — s2 확정 '사람 승인 1회')"})
        return 0
    if not args.bot_id:
        raise Reject(2, "--apply 는 --bot-id 를 함께 요구한다 — 일괄 승격은 승인 게이트를 무력화한다", rc=RC_USAGE)
    if args.bot_id not in [c["bot_id"] for c in cands]:
        raise Reject(1, f"승격 요건 미충족·대상 아님: {args.bot_id}")
    move_career(args.bot_id, "active", args.reason or "승격 요건 충족(사람 승인)")
    emit({"ok": True, "action": "promote", "mode": "집행", "bot_id": args.bot_id})
    return 0


def cmd_archive(args) -> int:
    """유휴 개체 아카이브(휴직). 되돌리기가 값싸므로 `--apply` 는 일괄 집행을 허용한다."""
    pol = load_policy(LIFECYCLE_KEYS)
    now = int(time.time())
    con = connect()
    try:
        cands = lifecycle_candidates(con, pol, now, "archive")
    finally:
        con.close()
    if not args.apply:
        emit({"ok": True, "action": "archive", "mode": "dry-run", "count": len(cands),
              "candidates": cands, "next": "집행은 --apply (휴직은 복귀 1회로 되돌아온다)"})
        return 0
    moved = []
    for c in cands:
        if args.bot_id and c["bot_id"] != args.bot_id:
            continue
        move_career(c["bot_id"], "leave", c["reason"])
        moved.append(c["bot_id"])
    emit({"ok": True, "action": "archive", "mode": "집행", "count": len(moved), "moved": moved})
    return 0


def cmd_fire(args) -> int:
    """해고 — **제안이 기본**이고 집행은 개체 단위 명시 + 사유 필수.

    휴직자만 후보가 된다(§수명주기: leave → terminated 만 허용). 되돌릴 수 없는 전이라
    일괄 집행 경로를 두지 않는다 — 그것이 이 커맨드와 archive 의 유일한 설계 차이다.
    """
    pol = load_policy(LIFECYCLE_KEYS)
    now = int(time.time())
    con = connect()
    try:
        cands = lifecycle_candidates(con, pol, now, "fire")
    finally:
        con.close()
    if not args.apply:
        emit({"ok": True, "action": "fire", "mode": "제안", "count": len(cands),
              "candidates": cands,
              "next": "집행은 --apply --bot-id ID --reason '사유' (되돌릴 수 없다 — 사람 승인 필수)"})
        return 0
    if not args.bot_id or not args.reason:
        raise Reject(2, "--apply 는 --bot-id 와 --reason 을 함께 요구한다 (비가역 전이)", rc=RC_USAGE)
    if args.bot_id not in [c["bot_id"] for c in cands]:
        raise Reject(1, f"해고 후보 아님: {args.bot_id} — 휴직 상태 + 유휴 임계 경과만 대상이다")
    move_career(args.bot_id, "terminated", args.reason)
    emit({"ok": True, "action": "fire", "mode": "집행", "bot_id": args.bot_id,
          "reason": args.reason, "note": "기록은 영속 — homunculus 학습 원천 유지(계약 §수명주기)"})
    return 0


def cmd_check(args) -> int:
    """일반 위임(비봇) 게이트 — 판정 ④ 깊이 + ⑤ 동시 상주만. 등록·차감 없음.

    prj3#Issue842 — 호출 프로세스의 `FBOT_ID` 가 `--parent` 와 같으면 **그 봇 자신의 몸체 기동**이다
    (fpm-do 계약: FBOT_ID = 새 창이 결속할 봇). 새 자식이 아니므로 깊이 = 그 봇의 기존 체인 깊이.
    종전엔 몸체를 봇의 자식(+1)으로 세어, 부모 있는 팀장이 낸 워커(깊이 3)가 몸체에서 4 로 거부됐다.
    """
    parent = None if args.parent == "-" else args.parent
    body = parent is not None and parent == os.environ.get("FBOT_ID")
    pol = load_policy()  # check 도 policy 로드 실패는 fail-loud (판정 ②와 동일 기준)
    con = connect()
    try:
        if body:
            row = con.execute("SELECT parent_bot_id FROM bot WHERE bot_id = ?", (parent,)).fetchone()
            if row is None:
                raise Reject(4, f"미등록 봇 몸체: {parent} — 체인 역추적 불가")
            depth = judge_depth(con, row["parent_bot_id"], pol, who=parent)
        else:
            depth = judge_depth(con, parent, pol)
        # --depth: 레지스트리 밖 체인(fpm-do 일반 위임 PM_DO_DEPTH)의 깊이 신고값.
        # 레지스트리 역추적과 max 취합 — 어느 축이든 상한을 넘으면 거부 (판정 ④ 단일 지점).
        if args.depth is not None:
            limit = pol["fbot_spawn_depth_limit"]
            if args.depth > limit:
                depth_reject(con, parent, f"스폰 깊이 초과 — 신고 깊이 {args.depth} > 상한 {limit} (fpm-do 체인)")
            depth = max(depth, args.depth)
        actives = judge_concurrent(con, pol)
    finally:
        con.close()
    emit({
        "ok": True, "action": "check", "verdict": "허가", "kind": args.kind,
        "parent": parent, "body": body, "depth": depth, "depth_limit": pol["fbot_spawn_depth_limit"],
        "active": actives, "concurrent_limit": pol["fbot_concurrent_limit"],
    })
    return 0


def cmd_status(args) -> int:
    """이번 달 채용 집계·동시 상주 수·limit 출력."""
    pol = load_policy()
    month = month_key()
    con = connect()
    try:
        spent = budget_spent(con, month)
        actives = active_count(con)
    finally:
        con.close()
    emit({
        "ok": True, "action": "status", "month": month,
        # prj3#Issue697 — 월 채용은 집계만 한다(상한 없음)
        "budget": {"ns": BUDGET_NS, "spent": spent, "blocking": False},
        "concurrent": {"active": actives, "limit": pol["fbot_concurrent_limit"]},
        "depth_limit": pol["fbot_spawn_depth_limit"],
    })
    return 0


def cmd_outer(args) -> int:
    """외부 엔진 배정 조회 (prj3#Issue1245) — 배분을 막지 않으므로 미등재도 rc 0(빈 배정)."""
    if args.json:
        emit(outer_assignment(args.role))
    else:
        print(outer_brief(args.role) or f"{args.role}: 외부 엔진 배정 없음(카탈로그 tools 미기재)")
    return 0


def cmd_outer_idle(args) -> int:
    """유휴 외부 엔진 묶음 (prj3#Issue1375_1) — bulk-read-nudge 가 읽는다. 쉼표 목록(없으면 빈 줄). 캐시만·항상 rc 0."""
    print(",".join(b["bundle"] for b in outer_idle_bundles()))
    return 0


def cmd_outer_exempt(args) -> int:
    """배정을 안 쓴 사유 기록 (prj3#Issue1247) — 몸체 env FBOT_ID(또는 --bot-id). 비차단 증적이라 거부(1) 없음 — 입력 오류만 2."""
    bot = (args.bot_id or os.environ.get("FBOT_ID") or "").strip()
    reason = (args.reason or "").strip()
    if not bot or not reason:
        print("❌ outer-exempt: 봇(env FBOT_ID 또는 --bot-id)과 비지 않은 --reason 이 필요하다", file=sys.stderr)
        return 2
    rec = {"ts": int(time.time()), "bot": bot, "reason": reason[:300],
           "flow": os.environ.get("FBOT_FLOW") or None, "task": os.environ.get("FBOT_TASK") or None}
    os.makedirs(os.path.dirname(OUTER_EXEMPT_PATH), exist_ok=True)
    with open(OUTER_EXEMPT_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    emit({"ok": True, "action": "outer-exempt", "bot": bot, "reason": rec["reason"]})
    return 0


def _until_ts(s: str) -> int:
    """`--until` 값 → epoch. 날짜만이면 그날 0시."""
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return int(time.mktime(time.strptime(s, fmt)))
        except ValueError:   # swallow-ok: 날짜 형식 후보 순회 — 불일치는 다음 형식을 시도하고 전부 실패하면 아래서 ArgumentTypeError
            pass
    raise argparse.ArgumentTypeError(f"--until 형식 YYYY-MM-DD[THH:MM]: {s}")


def cmd_outer_report(args) -> int:
    con = connect()
    try:
        r = outer_report(con, OUTER_USAGE_PATHS, days=args.days, now=args.until, exempt_path=OUTER_EXEMPT_PATH)
    finally:
        con.close()
    if args.json:
        emit(r)
        return 0
    end = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["until"]))
    print(f"외부 엔진 사용률 — {end} 까지 {r['days']}일 (배분 직능별 · 봇 = 호출(실행 시도) + 예외(outer-exempt) + 무응답 · 배정 없는 직능은 «해당 없음» · 생략·차단은 호출이 아니다)")
    for role, v in sorted(r["roles"].items(), key=lambda kv: -kv[1]["dispatches"]):
        calls = " · ".join(f"{k} {n}" for k, n in sorted(v["calls"].items(), key=lambda kv: -kv[1])) or "-"
        tools = "|".join(v["tools"]) or "(배정 없음)"
        last = f"무응답 {v['silent_bots']}" if v["assigned"] else f"해당 없음 {v['na_bots']}"
        sk = " · ".join(f"{k} {n}" for k, n in sorted(v["skipped"].items(), key=lambda kv: -kv[1])) or "-"
        print(f"  {role:<20} 배분 {v['dispatches']:>4} · 봇 {v['bots']} = 호출 {v['used_bots']} + 예외 {v['exempt_bots']}"
              f" + {last} · 호출 {calls}" + (f"(대체 실행 {v['relay_calls']})" if v["relay_calls"] else "")
              + f" · 생략·차단 {sk} · 배정 {tools}"
              + (f" · 적격 {v['fit_bots']} · 그중 호출 {v['fit_used_bots']}" if v.get("fit_judged") else ""))
    t = r["assigned_total"]
    pct = lambda n: f"{n}({100 * n // t['bots']}%)" if t["bots"] else str(n)
    print(f"  배정 있는 직능 합계 — 봇 {t['bots']} = 호출 {pct(t['used_bots'])} + 예외 {pct(t['exempt_bots'])} + 무응답 {pct(t['silent_bots'])}"
          f" · 생략·차단 {t.get('skipped', 0)}건(호출 아님)")
    print(f"  (봇 미귀속 외부 호출 {r['unattributed']}건 · 생략·차단 {r.get('unattributed_skipped', 0)}건 — 세션·hook 직접 호출 또는 결속 없는 몸체. 알림 행은 제외)")
    return 0


# ── CLI ─────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="fbot-hr-gate.py",
        description="fbot 인사핀봇(HR) 게이트 (Issue436_3 s2) — 계약 fbot-arch.md §호출 경계(F3)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("hire", help="채용 — 판정 5종 통과 시 register 까지 수행")
    sp.add_argument("--bot-id", required=True)
    sp.add_argument("--role", required=True)
    sp.add_argument("--title", required=True)
    sp.add_argument("--parent", default=None, help="스폰 부모 bot_id(상비 봇·사람 기동은 생략)")
    sp.add_argument("--prj", type=_PRJ.prj_arg, default=None, help="주 담당 prj 번호(전역봇은 생략)")
    sp.add_argument("--career", default="probation", help="기본 probation (채용 = 수습 시작)")
    sp.add_argument("--icon", default=None)
    sp.add_argument("--color", default=None, help="생략 시 role 카탈로그 base 색")
    # Issue448 ② — 스폰 시점에 실행 형태를 알면 결속을 함께 기록한다.
    #   ⚠️ 모르면 넘기지 않는다(NULL). Agent 형태는 pane 이 없고, tmux 위임도 창을
    #   나중에 만들면 hire 시점엔 미상이다 — 그 경우 출근 훅이 채운다.
    sp.add_argument("--tmux-target", default=None, help="tmux 'session:window.pane' (모르면 생략)")
    sp.add_argument("--session-id", default=None, help="claude 세션 id (모르면 생략)")
    sp.add_argument("--state", default=None, choices=("checkin", "checkout"),
                    help="초기 state — 생략 시 register 기본(checkin) · 몸체 없는 채용(staffing 생성)은 checkout (prj3#Issue796)")
    sp.set_defaults(func=cmd_hire)

    sp = sub.add_parser("check", help="일반 위임(비봇) — 깊이·동시 상주만, 등록·차감 없음")
    sp.add_argument("--parent", required=True, help="부모 bot_id, 루트(부모 없음)는 '-'")
    sp.add_argument("--kind", default="delegate")
    sp.add_argument("--depth", type=int, default=None, help="레지스트리 밖 체인 깊이 신고값(fpm-do PM_DO_DEPTH) — 역추적과 max 취합")
    # 읽기 전용(depth 거부 시 이벤트 1건만 기록) — 일시 DB 잠금을 1회 재시도한다. 부작용 있는 hire·wake 등은 재시도하지 않는다(Issue930)
    sp.set_defaults(func=cmd_check, retry_transient=True)

    sp = sub.add_parser("wake", help="퇴근(cold) 봇 재기동 판정 — hire 의 형제, 상주 상한만 확인 (Issue498)")
    sp.add_argument("--bot", required=True)
    sp.add_argument("--flow", default=None,
                    help="지휘 흐름 키(배분·인박스 요청 id) — 살아 있는 관리직이면 몸체 추가 판정 (prj3#Issue757 T15 ③)")
    sp.set_defaults(func=cmd_wake)

    for name, helptext, fn in (
        ("promote", "승격 판정 — 기본 후보 목록, --apply --bot-id 로 집행(사람 승인 1회)", cmd_promote),
        ("archive", "유휴 개체 아카이브(휴직) — 기본 dry-run, --apply 로 집행", cmd_archive),
        ("fire", "해고 제안 — 휴직자만 후보. --apply 는 --bot-id+--reason 필수(비가역)", cmd_fire),
    ):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--apply", action="store_true", help="판정만 하지 않고 집행")
        sp.add_argument("--bot-id", default=None)
        sp.add_argument("--reason", default=None, help="전이 사유(감사 기록용)")
        sp.set_defaults(func=fn)

    sp = sub.add_parser("status", help="이번 달 예산 소진·동시 상주·limit")
    sp.set_defaults(func=cmd_status, retry_transient=True)

    sp = sub.add_parser("outer", help="외부 엔진 배정 — 직능별 codex·agy 기본 경로(prj3#Issue1245). 거부 없음")
    sp.add_argument("--role", required=True)
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_outer)

    sp = sub.add_parser("outer-idle", help="유휴 외부 엔진 묶음 쉼표 목록 — 쿼터 캐시만(prj3#Issue1375_1). 항상 rc 0")
    sp.set_defaults(func=cmd_outer_idle)

    sp = sub.add_parser("outer-exempt", help="배정 도구를 안 쓴 사유 기록 — 비차단 증적(prj3#Issue1247)")
    sp.add_argument("--reason", required=True)
    sp.add_argument("--bot-id", default=None, help="생략 시 env FBOT_ID")
    sp.set_defaults(func=cmd_outer_exempt)

    sp = sub.add_parser("outer-nudge", help="끝내기 직전 1회 환기 — Stop 훅용, 비차단(prj3#Issue1270)")
    sp.add_argument("--bot-id", default=None, help="생략 시 env FBOT_ID")
    sp.add_argument("--session-id", required=True)
    sp.add_argument("--role", default=None, help="생략 시 원장의 봇 직능(테스트·점검용 주입)")
    sp.set_defaults(func=cmd_outer_nudge)

    sp = sub.add_parser("outer-report",help="외부 엔진 사용률 — 배분 직능별 외부 엔진을 부른 봇 비율(prj3#Issue1245)")
    sp.add_argument("--days", type=int, default=30)
    sp.add_argument("--until", type=_until_ts, default=None,
                    help="구간 끝 YYYY-MM-DD[THH:MM] (기본 지금) — 과거 구간 전후 비교용(prj3#Issue1355)")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_outer_report, retry_transient=True)

    return p


def _transient_db_error(e: sqlite3.Error) -> bool:
    """재시도할 가치가 있는 일시 오류 — 잠금·바쁨. 손상·스키마 오류는 다시 해도 같다."""
    if not isinstance(e, sqlite3.OperationalError):
        return False
    msg = str(e).lower()
    return "locked" in msg or "busy" in msg


def main(argv=None) -> int:
    """종료코드 계약(모듈 docstring) — 거부 1 · 사용법 2(argparse) · 내부 오류 3. 허가는 0."""
    args = build_parser().parse_args(argv)   # 사용법 오류는 argparse 가 2 로 끝낸다
    retry_left = 1 if getattr(args, "retry_transient", False) else 0
    retried = False
    while True:
        try:
            return args.func(args)
        except Reject as e:
            print(str(e), file=sys.stderr)
            return e.rc
        except FbotError as e:
            print(f"❌ {e}", file=sys.stderr)
            return RC_INTERNAL
        except sqlite3.Error as e:
            if retry_left and _transient_db_error(e):
                retry_left -= 1
                retried = True
                time.sleep(RETRY_WAIT)
                continue
            print(f"❌ DB 오류: {e}" + (" (일시 오류 — 재시도 1회 후에도)" if retried else ""), file=sys.stderr)
            return RC_INTERNAL
        except Exception as e:  # noqa: BLE001 — 예기치 못한 예외가 파이썬 기본 종료코드 1 로 «거부» 위장하지 않게 한다
            import traceback
            traceback.print_exc()
            print(f"❌ 내부 오류: {type(e).__name__}: {e}", file=sys.stderr)
            return RC_INTERNAL


if __name__ == "__main__":
    sys.exit(main())
