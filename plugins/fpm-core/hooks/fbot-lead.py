#!/usr/bin/env python3
"""fbot 팀장핀봇(lead) 판정 코어 (Issue436_3 s3 — 단계 3·4·5·6).

계약: ~/.claude/_doc_arch/fbot-arch.md §조직(팀장핀봇 임무·수요측 가드) ·
      §워크플로우 어댑터(nPTiR/칸반 — 코어 중립) · §호출 경계(스폰=HR 게이트 경유,
      `[컨펌]` 응답 승인은 사람 전용) · §작업 기록(F4 — 봇이 자기만 보는 작업 대장 금지 · 업무 접수는 공용 repo 장부 Request.md, Issue1096).
      어댑터 설정 위치는 s3 확정(2026-08-24): 프로젝트 `.claude/fbot.yml`
      `workflow: nptir|kanban` (파일·키 부재 = nptir). 계약 참조만 하며 재결정하지 않는다.

CLI
    pending  [--cwd DIR]
        issue-map `--json` 소비 → 펜딩 큐 뷰(startable/blocked 분류) 출력.
        펜딩 큐 = Issue.md·issue-map 의 **파생 뷰**다 — 봇 전용 작업 대장 파일을 만들지
        않는다(F4). 남이 맡긴 업무는 repo 공용 장부 `Request.md`(`Req<N>`)에 받는다(Issue1096). `--json` 부재·실패 시 fail-loud(빈 목록으로 오독 금지).
        칸반 어댑터면 pull 안내 + WIP 잔여(= 수요측 동시 상한 그대로)를 함께 표시 —
        판정 코어는 어댑터 중립, 표시만 갈린다.
    dispatch (--issue ID | --topic TEXT) --role ROLE [--cwd DIR] [--bot-id ID [--new-bot]] [--loan-key KEY] [--dry-run]
        배분 **요청**: ① 수요측 가드 판정(동시·같은 일 반복·되풀이 속도·배분자 백스톱·연속 실패 — 단일 지점. 월 상한은 알림 전용)
        ② 통과 시 HR 게이트 `hire` 호출로 워커 봇 채용까지(스폰 집행은 fpm-do/Agent
        몫 — 여기서는 채용+배분 기록. 게이트 없는 스폰 경로 금지)
        ③ bot_id=fbot-lead 귀속으로 registry.job 에 배분 기록(kind=fbot_dispatch).
        착수 가능 판정은 pending(issue-map) 소관 — 여기서 재판정하지 않는다.
    watch    [--cwd DIR]
        진행 감시: 배분 기록 vs bot.state·lease_expires 대조 → 적체 2종 판정
        (A: 미배분 startable 적체 — --cwd 지정 시만, issue-map 필요 /
         B: 배분 후 진행 신호 없음 — bot 부재·퇴근·lease 만료)
        → 재시도 카운트(상한 RETRY_LIMIT — 공통 실행 제약 2 «같은 설정 재시도») → 초과 시 에스컬레이션:
        aoa-mq enqueue helper `--alert` 호출(직접 큐 파일 Write 금지).
        진입 시 `sweep`(완료 감지)을 **선행**한다.
    sweep    [--dry-run]
        완료 감지(Issue438 ④): 배분 워커가 `checkout` + 그 봇의 `fbot_session` job 이
        done(배분 생성 이후) 이면 배분 완료 → job status=done 갱신. 완료는 **로그**라 mq 에
        싣지 않는다(prj3#Issue750) — fbot-map 타임라인·hub SSE·daily 보고가 받는다.
        watch 는 이 스윕을 **선행** 실행한다 —
        완료한 워커도 퇴근 상태라 순서를 바꾸면 정상 완료가 거짓 에스컬레이션이 된다.
    status
        이번 달 배분 수·상한·활성 배분 목록 + **취소 집계**(이번 달 건수·최근 5건
        사유). 취소는 `done` 과 합산하지 않는다 — 성과가 아니다(Issue446).

설계 원칙 (fbot-state.py·fbot-hr-gate.py 승계)
* 표준 라이브러리만 사용(무의존). policy.yml·fbot.yml 은 평탄 키라 정규식으로 읽는다.
* fail-loud: issue-map 부재·policy 키 부재·미정의 어댑터 값 전부 명시 에러 + exit != 0.
* 상한 수치는 aoa policy.yml `fbot_dispatch_*` 2키가 SSOT — 하드코딩 금지.
* 배분 원장: registry.kv ns=`fbot:dispatch` key=YYYY-MM — HR 예산 원장(ns=fbot:budget)과
  같은 패턴. 신규 월 키 생성이 곧 리셋(리셋 잡 없음). 증분은 BEGIN IMMEDIATE 재검증.
* ⚠️ mq `[컨펌]` 응답 승인 호출 절대 금지 — 봇은 enqueue·리마인드·snooze **제안까지만**
  (`[컨펌]` 처리는 사람 전용 — 계약 §호출 경계). 본 코드에 해당 호출 경로가 없다.
* `AOA_MEMORY_DIR` env 존중(fbot-state.py 와 동일 방식).
"""

import argparse
import glob
import importlib.util
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import unicodedata
import uuid

# prj3#Issue1196 — 안내 문구 속 hooks 경로 해석 단일 지점(lib/hooks-dir.py). `~/.claude/hooks` 하드코딩은 플러그인 전용 설치에서 깨진다
import importlib.util as _ilh
_hdsp = _ilh.spec_from_file_location("hooks_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "hooks-dir.py"))
_hdmod = _ilh.module_from_spec(_hdsp)
_hdsp.loader.exec_module(_hdmod)
HOOKS_GUIDE = _hdmod.guide_dir()

# prj3#Issue1061 — prj id 판정 단일 지점(숫자 int · 접미 `9t` str). 지연 적재 — lib 이 없어도 fbot-lead 적재는 산다
#   (prj3#Issue944 `lib/issue-completion.py` 와 같은 계약: 판정을 안 쓰는 서브커맨드는 lib 부재에 죽지 않는다)
_PRJ_MOD = None


def _prj():
    global _PRJ_MOD
    if _PRJ_MOD is None:
        import importlib.util as _ilp
        _psp = _ilp.spec_from_file_location(
            "fbot_prj", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib/fbot-prj.py"))
        _PRJ_MOD = _ilp.module_from_spec(_psp)
        _psp.loader.exec_module(_PRJ_MOD)
    return _PRJ_MOD


def _prj_arg(v):
    """argparse `type=` — 판정은 lib/fbot-prj.py `prj_arg`."""
    return _prj().prj_arg(v)

# 경로 계약 (Issue450) — env 가 정식 설정. 미설정 시 제품 중립 기본(prj5 미클론 머신 대응) — 판정은 lib/fbot-aoa-dir.py (Issue1187).

# issue-map 이미터 (s3 확장 ① — 파서 재사용, htm 스크레이핑 금지)
ISSUE_MAP_PY = os.path.join(
    os.path.expanduser("~"), ".claude", "skills", "issue-map", "build_issue_map.py"
)

# prj 해소 resolver (prj3#Issue479) — 계약 §기존 규약 접점 "projects map".
#   ⚠️ 파일 값 = projects 디렉토리 **절대경로 그 자체**다. 추가 `/projects` join 금지
#      (fpm MCP `_base_dir()` 와 동일 구현 — 개인 경로 하드코딩 폴백도 금지).
PM_BASE_FILE = os.path.join(os.path.expanduser("~"), ".info", "__pmBasePath.txt")

# HR 게이트 (스폰 판정 단일 SSOT — 판정 로직 중복 구현 금지)
TASKMGR_ID = "fbot-lead"
HR_GATE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-hr-gate.py")

# 봇 신호 발행구 — mq alert 직접 적재 대신 토픽 발행(prj3#Issue1322_4). 발행 명령 주입구는 AOA_SIGNAL_CMD(테스트 전용)
#   ⚠️ 지연 적재 — 발행구 파일이 없어도 이 모듈의 적재는 산다(신호를 안 내는 서브커맨드·격리 사본 테스트)
_SIGNAL_MOD = None


def _signal():
    global _SIGNAL_MOD
    if _SIGNAL_MOD is None:
        sp = importlib.util.spec_from_file_location("aoa_signal", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "aoa-signal.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        _SIGNAL_MOD = m
    return _SIGNAL_MOD


# prj3#Issue947 — mq helper 호출 상한(초). 넘으면 프로세스 그룹째 끊고 실패로 올린다(tick 을 붙잡지 않게).
#   «완료 미확인» 포기 표지의 고착 창 하한(UNCONF_GIVEUP_STALE_MIN_S)보다 충분히 짧아야 한다 — 진행 중인 경보를 다른 sweep 이
#   고착으로 오인해 이중 경보하지 않게. 정상 enqueue 는 1초 안쪽
MQ_ALERT_TIMEOUT_S = 60

BOT_ID = "fbot-lead"  # 배분자 **기본값** (F4). prj3#Issue538 로 prj별 PM 이 생기면서

# prj3#Issue608 → prj3#Issue757 F — 배분 계층. 총괄이 직접 부릴 수 있는 상대다.
#   종전(Issue608)엔 관리자 전부(`lead`·`hr`·`scout`·`chief`)였으나, *"총괄은 팀장과만 대화한다 —
#   인사·발굴·설계·QA 를 부리는 것은 팀장"*(사용자 지시 2026-09-28)으로 **팀장과 동급 총괄**로 좁혔다.
#   실측(2026-09-28 원장): 총괄 배분 176건 중 팀장 174 · 발굴 직행 2 — 운영은 이미 이 모양이었다.
#   워커 role 을 열거하지 않는 이유는 그대로다 — 직능은 발굴로 계속 늘어난다. **허용 목록만 고정**한다.
CHIEF_TARGET_ROLES = ("lead",)
#   ⚠️ 동급 총괄(나래↔미르)과는 **배분이 아니라 대화**다(인박스·머신 간 outbox). `--role chief` 로컬 배분은
#   상비 총괄을 가리키지 못하고 `fbot-chief-<이슈>` 워커를 새로 채용할 뿐이다(plan 재점검 지적 4).


def chief_target_reject(dispatcher_role, target_role):
    """총괄의 배분 대상 판정 — 거부 사유 문자열 또는 None (prj3#Issue757 F, 판정 단일 지점).

    총괄이 아닌 배분자(팀장 등)는 대상 role 을 가리지 않는다 — 팀장이 인사·발굴·워커를 부리는 것이
    임무다. PM 부재·퇴근은 거부 사유가 아니다: `--role lead` 가 그 prj 팀장을 해소해 없으면 HR 게이트로
    자동 채용하고(Issue692) 퇴근 중이면 기상시킨다 — 총괄이 인사핀봇을 부를 일이 없다.
    """
    if (dispatcher_role or "") != "chief" or (target_role or "") in CHIEF_TARGET_ROLES:
        return None
    return (f"총괄은 팀장에게만 배분한다 (대상 role={target_role}). 동급 총괄과는 인박스로 대화한다. "
            f"인사·발굴·설계·QA 를 부리는 것은 그 prj 의 팀장이다 — "
            f"--role lead --cwd <prj 경로> --topic '<요지>' 로 배분하면 팀장이 없을 때는 자동 채용, "
            f"퇴근 중이면 기상한다. 자리 밖 인력은 팀장이 총괄에 요청하면 총괄이 차용·생성으로 푼다(Issue757)")
#   배분자가 여럿이 됐다 — `dispatch --by` 로 지정하지 않으면 이 전역 봇이 배분자다.
#   ⚠️ 예산·상한 원장 키는 **전역 합산 그대로**다(아래 dispatch 주석 참조).

# policy.yml 필수 키 2종 (s3 편입분 — 수요측 가드) — 로드 실패 시 fail-loud
POLICY_KEYS = ("fbot_dispatch_monthly_limit", "fbot_dispatch_concurrent_limit")
# prj3#Issue613 — 배분자별 상한은 **선택 키**다. 부재 시 기본값으로 돈다(fail-soft) —
#   필수로 두면 policy 미갱신 머신에서 배분이 통째로 막힌다.
# prj3#Issue696 — 패턴 가드 3종도 같은 이유로 선택 키다. 기본값은 **여기 한 곳**에만 둔다
#   (정본 수치는 policy.yml · 부재 시에만 이 값). 값의 근거는 policy.yml 주석이 답한다.
OPTIONAL_POLICY_DEFAULTS = {
    "fbot_dispatch_actor_limit": 10,
    "fbot_dispatch_issue_repeat_limit": 4,
    "fbot_dispatch_fail_streak_limit": 3,
    "fbot_dispatch_pattern_window_hours": 24,
    # prj3#Issue755 — 전역 `fbot_dispatch_hourly_limit` 를 두 키로 대체했다(폭주 판별)
    "fbot_dispatch_repeat_hourly_limit": 5,
    "fbot_dispatch_actor_hourly_limit": 40,
}
# prj3#Issue814 — 출근 유예(분). `dispatch --spawn` 뒤 이 시간 안에 출근 이벤트가 없으면 watch 적체.
#   선택 키 — 부재 시 기본값. 패턴 가드가 아니라 OPTIONAL_POLICY_DEFAULTS 에 섞지 않는다(status 출력 분류).
CHECKIN_GRACE_KEY = "fbot_checkin_grace_minutes"
CHECKIN_GRACE_DEFAULT_MIN = 5
# prj3#Issue947 — «완료 미확인» 재통지 상한·백오프(`unconfirmed_notify_policy`). 선택 키 — 부재 시 아래 기본값(정본 수치는
#   policy.yml). 패턴 가드가 아니라 OPTIONAL_POLICY_DEFAULTS 에 섞지 않는다(CHECKIN_GRACE 와 같은 이유 — status 출력 분류).
UNCONF_NOTIFY_LIMIT_KEY = "fbot_unconfirmed_notify_limit"
UNCONF_NOTIFY_LIMIT_DEFAULT = 5
UNCONF_NOTIFY_BACKOFF_KEY = "fbot_unconfirmed_notify_backoff_minutes"
UNCONF_NOTIFY_BACKOFF_DEFAULT_MIN = 30   # = sweep 주기(worker tick 30분 — fbot-worker-plist.sh)
# 포기 표지 고착 판정 하한(초) — 표지만 있고 경보 기록이 없는 행을 «고착» 으로 볼 최소 경과. 창 = max(백오프 기준, 이 값).
#   정상 경로는 표지 직후 수 초 안에 경보 id 를 쓴다 — 정책 백오프를 아주 작게 둬도 경보 진행 중인 표지를 다시 집지 않게
UNCONF_GIVEUP_STALE_MIN_S = 600
# 포기·경보 대상 판정(`unconfirmed_notify_state`) — 상한 도달(`exhausted`) + 표지 고착 재경보(`stale`) + 경보 실패 뒤 백오프 경과(`alert_retry`)
GIVE_UP_STATES = ("exhausted", "stale", "alert_retry")
# prj3#Issue1013 — 쿼터로 죽은 배분의 자동 재개. 선택 키 — 부재 시 아래 기본값(정본 수치는 policy.yml).
#   유예 = `payload.quota.resets_at` 뒤 기다리는 분(리셋 직후 한도가 아직 안 풀린 경계 회피) · 회차 상한 = sweep 1회가 재개하는 최대 건수
#   (한꺼번에 띄워 다시 한도를 치지 않게 나눈다). 연속 사망 경보 = 같은 배분이 쿼터로 연달아 죽은 횟수
QUOTA_RESUME_GRACE_KEY = "fbot_quota_resume_grace_minutes"
QUOTA_RESUME_GRACE_DEFAULT_MIN = 5
QUOTA_RESUME_BATCH_KEY = "fbot_quota_resume_batch"
QUOTA_RESUME_BATCH_DEFAULT = 4
QUOTA_STREAK_ALERT = 3
QUOTA_STREAK_LIMIT_KEY = "fbot_quota_resume_streak_limit"   # prj3#Issue1016 — 연속 쿼터 사망이 이 값을 넘으면 자동 재개를 멈춘다
QUOTA_STREAK_LIMIT_DEFAULT = 5
# 출근으로 치는 이벤트 — 새 봇은 register 기본 state=checkin 이라 출근 훅의 checkin 전이가 막히고
#   `state:working` 만 남는다(fbot-checkin.sh). 둘 중 하나면 세션이 떴다.
CHECKIN_EVENTS = ("state:checkin", "state:working")
# 서킷브레이커가 «실패» 로 세는 종결 상태 — done 이 하나라도 끼면 연속이 끊긴다
FAIL_STATUSES = ("reaped", "cancelled")
# prj3#Issue952 — `cancel --verdict` 닫힌 라벨. gate_failed = 정상 게이트가 막아 취소한 것 — 스폰·lease 결함이 아니라
#   서킷브레이커가 세지 않는다. cancelled_obsolete(기본값)는 명시 취소 전체라 계속 센다
# prj3#Issue997 ③ — cancelled_duplicate = 다른 몸체·배분과 겹친 중복 정리 취소. 워커 실패가 아니라 세지 않는다
#   (2026-10-09 00:28 정리 취소 4건이 나래 배분을 전면 거부시켰다)
CANCEL_VERDICTS = ("cancelled_obsolete", "gate_failed", "cancelled_duplicate")
BREAKER_EXEMPT_VERDICTS = ("gate_failed", "cancelled_duplicate")
# prj3#Issue997 재작업 — 재배분 상한(ⓑ 같은 일·ⓓ 되풀이·ⓔ 백스톱)도 중복 정리 취소는 세지 않는다(같은 판정 `cancelled_with`)
COUNT_EXEMPT_VERDICTS = ("cancelled_duplicate",)


def cancelled_with(row: dict, verdicts) -> bool:
    """배분 행이 `verdicts` 중 하나로 취소됐는가 — 브레이커(ⓒ)와 재배분 상한 셈이 같은 판정을 쓴다(사본 금지)."""
    return row.get("status") == "cancelled" and (row.get("result") or {}).get("verdict") in verdicts

DISPATCH_NS = "fbot:dispatch"  # registry.kv 배분 원장 네임스페이스 (HR ns=fbot:budget 과 분리)
JOB_KIND = "fbot_dispatch"     # registry.job 배분 기록 kind
# prj3#Issue612 — 분업 우회 기록. **배분과 kind 를 섞지 않는다**: 섞으면 우회가 배분 실적으로
#   잡혀 조직 판정(부하·결원)이 정확히 반대로 읽는다(취소를 완료와 분리한 것과 같은 이유).
SOLO_JOB_KIND = "fbot_solo"
SESSION_JOB_KIND = "fbot_session"  # 퇴근 훅(fbot-checkout.sh)이 남기는 세션 기록 kind
# 통지 워터마크 — 배분에 매이지 않은 봇 세션 완료를 어디까지 알렸는지(Issue438 ④ 명세 정합).
#   배분 완료는 job status 전이가 곧 중복 방지지만, 세션 완료는 그 보장이 없어 워터마크가 필요하다.
NOTIFY_NS = "fbot:notify"
NOTIFY_SESSION_KEY = "session_watermark"

# 재시도 상한 — «같은 설정» 재시도 2회 연속 실패 시 보고·대기(공통 실행 제약 2 — 정본
# _doc_arch/rules-ondemand/opus-execution-detail.md «1~4», Issue1350_5 이관). 정책 수치가 아니라 실행 규칙 상수라
# policy.yml 에 넣지 않는다. «설정을 바꾼 재시도» 는 model-tier.yml `escalation` 사다리 몫이다(Issue1350_6 · Issue1350_8 부터 enforce).
RETRY_LIMIT = 2

# 워크플로우 어댑터 허용값 (계약 §워크플로우 어댑터 — 표준 2종)
ADAPTERS = ("nptir", "kanban")

CIRCLED = {1: "①", 2: "②"}


class FbotError(Exception):
    """fail-loud 용 — 인프라·입력 오류. stderr + exit 2."""


class Reject(Exception):
    """수요측 가드 거부 — 판정 번호 + 사유. exit 1."""

    def __init__(self, n: int, reason: str):
        self.n = n
        self.reason = reason
        super().__init__(f"{self._label()}: {reason}")

    def _label(self) -> str:
        """메시지 머리 — 하위 거부(PlacementReject)가 라벨만 바꾼다(prj3#Issue945)."""
        return f"수요측 판정 {CIRCLED[self.n]} 거부"


class PlacementReject(Reject):
    """배치 판정 거부 — 차용(`loan_reject`)·채용 사다리(`hire_ladder_verdict`)·⓪ cross(남의 prj 일). exit 1 은 종전 그대로.

    수요측 가드(①)가 아니다 — 종전엔 `Reject(1)` 로 나가 «수요측 판정 ① 거부» 라벨을 달아, 받는 팀장이 동시·반복·속도 가드에
    걸린 줄로 읽었다(prj3#Issue945). `n` 은 호출자 계약(rc·`e.n == 1`)을 지키려 1 로 둔다. 사유는 안내 명령을 싣는다 —
    받는 쪽(`spawn_dispatch` 등)이 자르지 않는다."""

    def __init__(self, reason: str):
        super().__init__(1, reason)

    def _label(self) -> str:
        return "배치 판정 거부(인력 확보 사다리)"


# ── 경로·정책·어댑터 ────────────────────────────────────────────────────────

def _aoa_dir_mod():
    """원장 디렉토리 판정 단일 지점(hooks/lib/fbot-aoa-dir.py, prj3#Issue1187) — 스텁·env 누락을 조용히 읽지 않는다."""
    import importlib.util as _il
    _sp = _il.spec_from_file_location(
        "fbot_aoa_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-aoa-dir.py"))
    _m = _il.module_from_spec(_sp); _sp.loader.exec_module(_m)
    return _m


def aoa_dir() -> str:
    """원장 폴더 후보 — `AOA_MEMORY_DIR` → 기본 위치. **검증 없음**(policy.yml 처럼 같은 폴더의 다른 파일을 찾는 자리용)."""
    return _aoa_dir_mod().candidate_dir()


def registry_path() -> str:
    """원장 DB 경로 — 진짜 원장이 아니면(스텁·부재·env 누락 후 빈 기본 위치) FbotError (Issue1187)."""
    m = _aoa_dir_mod()
    try:
        return m.resolve_registry_path()
    except m.AoaDirError as e:
        raise FbotError(str(e))


def load_policy() -> dict:
    """aoa policy.yml 의 fbot_dispatch_* 2키 로드. 파일·키 부재 = fail-loud (기본값 폴백 금지)."""
    # prj3#Issue626 — **정책 수치의 정본은 prj3** 다. 데이터(registry.db·learn.db)는 용량 때문에
    #   prj5 에 남지만(zshenv 명시 결정) 수치는 prj3 소관이다. 폴백 순서가 핵심이다:
    #   ⓐ `aoa_dir()` 에 있으면 그것 — **테스트가 픽스처에 쓴 policy 를 계속 읽는다**
    #   ⓑ 없으면 prj3. 운영에서는 prj5 사본을 걷었으므로 여기로 온다
    #   순서를 뒤집으면 테스트가 운영 policy 를 읽어 픽스처가 무력해진다.
    #   ⓒ prj3#Issue696 — 그것도 없으면 배포 기본값 `policy_org.yml`(hook-say-setting `_org` 관례).
    #      aoa_dir 쪽에는 _org 를 찾지 않는다 — 테스트 픽스처가 운영 기본값에 오염되지 않게.
    path = os.path.join(aoa_dir(), "policy.yml")
    if not os.path.exists(path):
        for _name in ("policy.yml", "policy_org.yml"):
            _p3 = os.path.join(os.path.expanduser("~"), ".claude", "data", "aoa", _name)
            if os.path.exists(_p3):
                path = _p3
                break
    if not os.path.exists(path):
        raise FbotError(f"policy 로드 실패 — 파일 없음: {path}")
    pol = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"^(fbot_[a-z_]+):\s*(\d+)", line)
            if m:
                pol[m.group(1)] = int(m.group(2))
    missing = [k for k in POLICY_KEYS if k not in pol]
    if missing:
        raise FbotError(f"policy 로드 실패 — {path} 에 키 부재: {', '.join(missing)}")
    bad = [k for k in POLICY_KEYS if pol[k] <= 0]
    if bad:
        raise FbotError(f"policy 값 불량(양수 아님): {', '.join(f'{k}={pol[k]}' for k in bad)}")
    return pol


def pm_projects_dir():
    """projects/ 디렉토리 절대경로. 부재·빈 값은 None (fpm MCP `_base_dir()` 동형)."""
    if not os.path.isfile(PM_BASE_FILE):
        return None
    with open(PM_BASE_FILE, encoding="utf-8") as fh:
        raw = fh.read().strip()
    return os.path.expanduser(os.path.expandvars(raw)) if raw else None


def resolve_prj(cwd: str, base=None):
    """cwd → 등록 prj 번호. **최장 prefix 일치**(hub `_resolve_project_root` 와 동일 정책).

    왜 fail-loud 가 아닌가 — `prj` 는 주 담당을 가리키는 **메타 필드**이고, 미등록 경로에서의
    배분은 정당하다(s3 실증이 `/tmp/fbot-s3/demo-prj` 에서 돈다). 해소 실패로 배분 자체를
    막으면 가용성 손실이 더 크다. 대신 **조용히 넘어가지 않는다** — resolver 부재는 stderr
    경고를 낸다(설정 사고와 정상적인 미등록을 구분하기 위함).

    접미 prj(`9t`·`42a`)도 후보다(prj3#Issue1061 — 원장 `bot.prj` 가 ANY 로 확장됨). 하위 경로 접미 prj 는
    최장 prefix 로 그것에 귀속된다(실측: `42a`=Projects_deck 은 `42`=m2slide 하위 → 종전 42, 이제 `42a`).
    반환은 `fbot-prj.norm_prj` 형 — 숫자 int · 접미 str.
    """
    if base is None:
        base = pm_projects_dir()
    if not base or not os.path.isdir(base):
        print(f"[fbot-lead] ⚠️ prj resolver 없음({PM_BASE_FILE}) — prj 미기록으로 진행",
              file=sys.stderr)
        return None

    target = os.path.realpath(os.path.expanduser(cwd))
    best_num, best_len = None, -1
    for name in os.listdir(base):
        if not _prj().is_prj_name(name):
            continue  # README 등 — prj id 형식 밖
        entry = os.path.join(base, name)
        if not os.path.isfile(entry):
            continue
        with open(entry, encoding="utf-8") as fh:
            raw = fh.read().strip()
        if not raw:
            continue
        root = os.path.realpath(os.path.expanduser(raw))
        # 경계 검사 — 순수 문자열 prefix 로 보면 `…/m2slide-other` 가 `…/m2slide` 에 걸린다
        if target == root or target.startswith(root.rstrip(os.sep) + os.sep):
            if len(root) > best_len:
                best_num, best_len = _prj().norm_prj(name), len(root)
    return best_num


def load_workflow(cwd: str) -> str:
    """프로젝트 `.claude/fbot.yml` 의 `workflow:` 키 (s3 확정 — per-prj 선택값).

    파일·키 부재 = 기본 nptir. 미정의 값은 fail-loud — 어댑터 오독으로 흐름이
    갈라지는 것을 막는다(silent 기본값 강등 금지).
    """
    path = os.path.join(cwd, ".claude", "fbot.yml")
    if not os.path.exists(path):
        return "nptir"
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"^workflow:\s*(\S+)", line)
            if m:
                val = m.group(1)
                if val not in ADAPTERS:
                    raise FbotError(
                        f"미정의 워크플로우 어댑터: {val!r} ({path}) — 허용값 {', '.join(ADAPTERS)}"
                    )
                return val
    return "nptir"


# ── issue-map 소비 (판정 재료 — 재판정 금지) ────────────────────────────────

def load_issue_map(cwd: str) -> dict:
    """issue-map `--json` 실행·파싱. 부재·실패는 전부 fail-loud — 빈 목록으로 오독 금지.

    판정(startable/blocked_by)은 issue-map 소유다 — 여기서는 소비만 한다.
    """
    if not os.path.exists(ISSUE_MAP_PY):
        raise FbotError(f"issue-map 스크립트 없음: {ISSUE_MAP_PY}")
    proc = subprocess.run(
        [sys.executable, ISSUE_MAP_PY, "--json"],
        cwd=cwd, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise FbotError(
            f"issue-map --json 실패(exit {proc.returncode}) — 판정불가, 빈 큐로 오독 금지: "
            f"{(proc.stderr or proc.stdout).strip().splitlines()[-1] if (proc.stderr or proc.stdout).strip() else '출력 없음'}"
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise FbotError(f"issue-map --json 출력 파싱 실패 — 판정불가: {e}")
    for key in ("root", "issues"):
        if key not in data:
            raise FbotError(f"issue-map --json 스키마 위반 — {key!r} 필드 부재")
    return data


def graph_marks(cwd: str, ident: str) -> dict:
    """`dispatch --from-graph` — issue-map startable 을 입력으로 쓴 배분의 **실행 그래프 구동 표지** (prj3#Issue1236, prj1 P3-d).

    판정은 issue-map 소유(`startable`·`edge_ids` — 엣지 id 의 단일 정의 지점)이고 여기서는 소비만 한다(재판정 금지).
    그래프가 «착수 불가» 라 한 이슈를 그래프 구동으로 표지하면 거짓 기록이므로 거부한다(Reject — 원장·채용 부작용 전).
      graph_source  `issue-map` (그래프가 입력이었다는 표지 — 이게 있으면 그래프 구동 배분)
      graph_preds   선행 이슈 목록(depends 그대로) · 선행이 없으면 키 없음
      graph_edges   들어오는 엣지 id(`<선행>-><후행>`) · 종결 알림 이벤트 `corr`(`build_issue_map.py --unlock`)와 같은 키"""
    data = load_issue_map(cwd)    # 부재·실패는 fail-loud(FbotError) — 빈 그래프로 오독 금지
    item = next((it for it in data["issues"] if it.get("id") == ident), None)
    if item is None:
        raise Reject(1, f"--from-graph: {ident} 가 issue-map 에 없다 — 그래프 입력이 아닌 배분은 --from-graph 없이 보낸다")
    if not item.get("startable"):
        raise Reject(1, f"--from-graph: {ident} 는 착수 불가(state={item.get('state')}, blocked_by={item.get('blocked_by') or '-'}) — "
                        "그래프를 거스른 배분을 그래프 구동으로 표지하지 않는다")
    marks = {"graph_source": "issue-map"}
    edges = item.get("edge_ids") or []
    if edges:
        marks["graph_edges"] = list(edges)
        marks["graph_preds"] = list(item.get("depends") or [])
    return marks


TERMINAL_RE = re.compile(r"완료|취소")  # 종결 섹션은 펜딩 뷰에서 제외 (뷰 필터일 뿐 판정 아님)


def classify(issues: list) -> tuple[list, list]:
    """펜딩 이슈를 startable/blocked 로 분류 — issue-map 의 startable 판정을 그대로 쓴다."""
    startable, blocked = [], []
    for it in issues:
        if TERMINAL_RE.search(str(it.get("section", ""))) or TERMINAL_RE.search(str(it.get("state", ""))):
            continue
        (startable if it.get("startable") else blocked).append(it)
    return startable, blocked


# ── DB ──────────────────────────────────────────────────────────────────────

_DB_MOD = None


def _db():
    """원장 접속·삼킴 기록 단일 지점(hooks/lib/fbot-db.py, prj3#Issue1188) — 처음 쓸 때 적재한다."""
    global _DB_MOD
    if _DB_MOD is None:
        import importlib.util as _ild
        _dsp = _ild.spec_from_file_location(
            "fbot_db", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib/fbot-db.py"))
        _DB_MOD = _ild.module_from_spec(_dsp)
        _dsp.loader.exec_module(_DB_MOD)
    return _DB_MOD


def connect() -> sqlite3.Connection:
    return _db().connect(registry_path())


def month_key(now: float | None = None) -> str:
    return time.strftime("%Y-%m", time.localtime(now if now is not None else time.time()))


def dispatched_this_month(con: sqlite3.Connection, month: str) -> int:
    row = con.execute(
        "SELECT value FROM kv WHERE ns = ? AND key = ?", (DISPATCH_NS, month)
    ).fetchone()
    return int(row["value"]) if row is not None else 0


def active_dispatches(con: sqlite3.Connection) -> list:
    """미종결 fbot_dispatch job 전체 (open=진행, blocked=사람 ACK 대기, logged=사후 기록).

    ⚠️ 동시 상한(WIP) 판정은 호출측이 `status=="open"` 만 필터한다 — blocked 는
    사람 판단 대기라 WIP 슬롯을 점유하지 않는 것이 의도(s3 QA 발견 ② 명문화).

    prj3#Issue514 (2026-09-03) — **`logged` 를 미종결로 확정하고 여기 편입한다.**
      `logged` 는 `fbot-state.py dispatch-record` 가 남기는 **사후 기록**이다(이슈 번호 없는
      크로스 프로젝트 작업 등, `lead dispatch` 를 쓸 수 없는 경로). 종전에는 이 술어에
      없어서 **어떤 자동 경로로도 닫히지 않았다** — `status` 에 안 보이고(`active_dispatches: []`)
      `sweep` 도 감지하지 못해(`detected: 0`) 사람이 손으로 정리해야 했다.
      실측 2026-09-03: 나래의 리서치봇 2기가 정상 완료·퇴근했는데 배분 2건이 `logged` 로 잔류.

      🔴 **WIP 는 여전히 점유하지 않는다.** `logged` 는 *이미 일어난 일* 의 기록이지 슬롯
      예약이 아니다(`dispatch-record` 가 상한 판정을 두지 않는 것과 같은 이유). 호출측
      필터가 `=="open"` 이므로 편입해도 동시 상한은 불변이다 — 보이게만 만든다.

    prj3#Issue686 (2026-09-26) — **`deferred`(명시 보류)도 미종결로 편입한다.** 봇이 스스로
      뒤로 미룬 일은 종전 원장에 표현 수단이 없어 보드가 파생 판정으로만 추정했다.
      편입 이유는 `logged` 와 같다 — 보이고(`status`), 닫을 수 있어야(`close`·`cancel`) 한다.
      🔴 WIP 미점유(호출측 `=="open"` 필터) · 정체 감시 제외(`watch` 도 `open` 만 본다) ·
      **sweep 은 완료로 보지 않는다**(`detect_completions` 가 명시 제외 — 미룬 일이 끝났을 리 없다).

    prj3#Issue795 — 술어는 fbot-state `LINEAGE_LIVE` 단일 지점을 읽는다. 여기와 계보가 따로 적혀
      있어 `deferred` 편입(prj3#Issue686)이 이쪽만 갱신됐다 — 보류 배분이 계보·출근 후보에서 빠졌다.
    """
    live = _lineage_live()
    rows = con.execute(
        "SELECT * FROM job WHERE kind = ? AND status IN (" + ",".join("?" * len(live)) + ")"
        " ORDER BY created_at",
        (JOB_KIND,) + tuple(live),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d["payload"]) if d["payload"] else {}
        except json.JSONDecodeError:
            d["payload"] = {"raw": d["payload"]}
        out.append(d)
    return out


def cancelled_dispatches(con: sqlite3.Connection) -> list:
    """취소(cancelled) 배분 전체 — 종결분이라 `active_dispatches` 가 보지 않는 축이다.

    왜 별도 함수인가 (Issue446) — `cancel` 경로 신설로 `cancelled` 상태가 생겼으나 관측이
    따라오지 않아 원장에만 존재하고 어느 뷰에도 안 나왔다. ⚠️ **`done` 과 합산 금지** —
    분리한 이유가 "취소를 성과로 집계하지 않는 것" 이다(cmd_cancel 주석 참조).

    시각 키가 2종인 것은 이력 때문이다: `cancel` 명령이 쓰는 `cancelled_at` 과, 명령
    신설 이전에 총괄핀봇이 직접 UPDATE 로 화해한 건의 `swept_at`. 둘 다 없으면 생성
    시각으로 떨어진다 — 시각 부재를 "취소 없음" 으로 읽지 않기 위한 폴백이다.
    주체 키도 같은 이유로 `cancelled_by`/`detected_by` 2종을 본다.
    """
    rows = con.execute(
        "SELECT * FROM job WHERE kind = ? AND status = 'cancelled' ORDER BY created_at",
        (JOB_KIND,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for k in ("payload", "result"):
            try:
                d[k] = json.loads(d[k]) if d[k] else {}
            except json.JSONDecodeError:
                d[k] = {"raw": d[k]}
        res = d["result"]
        d["cancelled_at"] = res.get("cancelled_at") or res.get("swept_at") or d["created_at"]
        d["cancelled_by"] = res.get("cancelled_by") or res.get("detected_by") or "unknown"
        out.append(d)
    out.sort(key=lambda d: d["cancelled_at"])
    return out


def _state_mod():
    """fbot-state.py 의 record_event/notify_hub_event 재사용 (prj3#Issue575). 부재·실패는 조용히 None."""
    try:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-state.py")
        spec = importlib.util.spec_from_file_location("fbot_state", path)
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


_STATE_MOD = None


def _state_required(what):
    """fbot-state 모듈 — 적재 실패는 fail-loud(`what` = 읽으려던 것). 단일 지점 어휘는 사본 폴백을 두지 않는다."""
    global _STATE_MOD
    if _STATE_MOD is None:
        _STATE_MOD = _state_mod() or False
    if not _STATE_MOD:
        raise FbotError(f"fbot-state.py 적재 실패 — {what} 를 읽을 수 없다")
    return _STATE_MOD


def _lineage_live():
    """미종결 배분 술어 — fbot-state `LINEAGE_LIVE` 단일 지점(prj3#Issue795). 적재 실패는 fail-loud —
    사본 폴백을 두면 두 술어가 다시 갈라진다."""
    return _state_required("미종결 배분 술어(LINEAGE_LIVE)").LINEAGE_LIVE


def _unconfirmed():
    """«완료 미확인» 어휘 — fbot-state `UNCONFIRMED` 단일 지점(prj3#Issue929). 배분 `blocked_by` 사유·payload 키·
    인박스 통지 kind 가 같은 값이다(fbot-inbox `close_fulfilled`·fbot-manual-review 도 같은 곳을 읽는다)."""
    return _state_required("«완료 미확인» 어휘(UNCONFIRMED)").UNCONFIRMED


def _never_attended(bot) -> bool:
    """미출근 신규 판정 — fbot-state `never_attended` 단일 지점(prj3#Issue970 — HR wake 와 같은 함수).
    적재 실패는 fail-loud — 사본을 두면 wake 와 watch 의 판정이 다시 갈라진다."""
    return bool(_state_required("미출근 판정(never_attended)").never_attended(bot))


def _report_statuses():
    """워커 보고의 명시 status 어휘 — fbot-state `REPORT_STATUSES` 단일 지점(fbot-inbox `defer --status` 검증과 같은 값)."""
    return _state_required("보고 status 어휘(REPORT_STATUSES)").REPORT_STATUSES


_ISSUE_KEY = None


def _issue_key():
    """이슈 키 표기 정규화 lib(`lib/fbot-issue-key.py`, prj3#Issue1204) — 한 번만 적재한다(sweep 이 배분마다 부른다).
    적재 실패는 fail-loud — 사본 폴백을 두면 표기별 판정이 다시 갈라진다(이 이슈의 원인)."""
    global _ISSUE_KEY
    if _ISSUE_KEY is None:
        import importlib.util as _il
        _sp = _il.spec_from_file_location(
            "fbot_issue_key", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-issue-key.py"))
        _ISSUE_KEY = _il.module_from_spec(_sp)
        _sp.loader.exec_module(_ISSUE_KEY)
    return _ISSUE_KEY


_ISOLATION = None


def _isolation():
    """배분 worktree 격리 lib(`lib/fbot-isolation.py`, prj3#Issue1191) — 한 번만 적재한다. 적재 실패는 fail-loud."""
    global _ISOLATION
    if _ISOLATION is None:
        import importlib.util as _il
        _sp = _il.spec_from_file_location(
            "fbot_isolation", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-isolation.py"))
        _ISOLATION = _il.module_from_spec(_sp)
        _sp.loader.exec_module(_ISOLATION)
    return _ISOLATION


def _isolate_engine(prj) -> str:
    """격리 배분의 네이티브 엔진 — 기동 형태(`_spawn_commands` 의 run)와 같은 규칙 한 곳 (prj3#Issue1191 ⓑ).

    prj 가 있으면 fpm-do 몸체(`claude --worktree` → `claude-w`), 없으면 Agent 몸체(`isolation:'worktree'` → `agent`).
    claude-w 는 worktree 이름을 배분이 정하고(`iso-<배분 id>`), agent 는 하네스가 정한다(`agent-<agentId>`)."""
    return "claude-w" if prj is not None else "agent"


def _git_top(path):
    """`path` 의 git toplevel(realpath) — git repo 가 아니면 None."""
    try:
        r = subprocess.run(["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return os.path.realpath(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def _isolate_gate(cwd, prj) -> None:
    """`dispatch --isolate` 격리 가능 판정 단일 지점 (prj3#Issue1222 · Req77) — 불가면 Reject(2), 원장 기록 전에 부른다.

    engine=agent(prj 미등록 cwd)의 `Agent(isolation='worktree')` 는 `--cwd` 가 아니라 **배분자 세션 repo** 에 worktree 를 만든다.
    회수(`isolation collect`)는 `payload.cwd` repo 를 보므로 두 repo 가 다르면 회수·승인이 성립하지 않는다 — 배분자(이 CLI 의
    프로세스 cwd)와 `--cwd` 의 toplevel 이 같을 때만 허가한다. engine=claude-w 는 fpm-do 가 prj 경로에서 기동하므로 해당 없음."""
    if _isolate_engine(prj) != "agent":
        return
    alt = "등록 prj 경로를 --cwd 로 주거나(fpm-do 몸체 `claude --worktree`), 대상 repo 에서 배분하거나, --isolate 없이 배분한다"
    top = _git_top(cwd)
    if top is None:
        raise Reject(2, f"--isolate 격리 불가 — --cwd({cwd})가 git repo 가 아니다(worktree 를 만들 수 없음). {alt}")
    base = _git_top(os.getcwd())
    if base != top:
        raise Reject(2, f"--isolate 격리 불가 — prj 미등록 cwd 는 Agent(isolation='worktree') 몸체라 worktree 가 --cwd repo({top})가 아니라 "
                        f"배분자 세션 repo({base or '없음 — git 밖'})에 생긴다(회수는 --cwd repo 를 본다). {alt}")


_REVIEW_EXPORT = None


def _review_export():
    """격리 결과 → `fbot-review/1` 직렬화 lib(`lib/fbot-review-export.py`, prj3#Issue1191 ②) — 한 번만 적재한다. 적재 실패는 fail-loud."""
    global _REVIEW_EXPORT
    if _REVIEW_EXPORT is None:
        import importlib.util as _il
        _sp = _il.spec_from_file_location(
            "fbot_review_export", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-review-export.py"))
        _REVIEW_EXPORT = _il.module_from_spec(_sp)
        _sp.loader.exec_module(_REVIEW_EXPORT)
    return _REVIEW_EXPORT


_DIFF_AUTH = None


def _diff_authority():
    """diff 리뷰 authority 판정 lib(`lib/fbot-diff-authority.py`, prj3#Issue1191 D-R6) — 한 번만 적재한다. 적재 실패는 fail-loud."""
    global _DIFF_AUTH
    if _DIFF_AUTH is None:
        import importlib.util as _il
        _sp = _il.spec_from_file_location(
            "fbot_diff_authority", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-diff-authority.py"))
        _DIFF_AUTH = _il.module_from_spec(_sp)
        _sp.loader.exec_module(_DIFF_AUTH)
    return _DIFF_AUTH


def _canon_issue(text):
    """이슈 식별자 기록 형식 — lib `canon_issue` 단일 지점(prj3#Issue761: 맨 숫자 `727` → `Issue` 접두)."""
    return _issue_key().canon_issue(text)


def _hit_issue(payload, issue):
    """`--issue` 지목이 이 배분 행인가 — lib `row_matches` 단일 지점(prj3#Issue1204: `prj3#Issue1196` ↔ `Issue1196` 같은 키)."""
    return bool(issue) and _issue_key().row_matches(payload, issue)


def _ev(con, bot, etype, detail="", ref=""):
    m = _state_mod()
    if m:
        try:
            m.record_event(con, bot, etype, detail, ref)
        except Exception as e:   # 이벤트 원장 기록 실패가 본 작업을 막지는 않되, 사라진 사실을 남긴다(prj3#Issue1188)
            _db().swallowed("lead._ev.record_event:" + str(etype), e)


def _ev_notify(bot, etype, ref=""):
    m = _state_mod()
    if m:
        try:
            m.notify_hub_event(bot, etype, ref)
        except Exception as e:   # hub 알림은 best-effort(내부에서도 삼킨다) — 여기까지 올라온 예외는 기록한다(prj3#Issue1188)
            _db().swallowed("lead._ev_notify:" + str(etype), e)


def emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ── 수요측 가드 (판정 단일 지점 — dispatch·dry-run 공용) ────────────────────

def _opt(pol, key):
    v = pol.get(key)
    return v if v else OPTIONAL_POLICY_DEFAULTS[key]


def work_key(prj, ident, role) -> tuple:
    """prj3#Issue755 — «같은 일» 의 판정 키 `(prj, 정규화 식별자, 직능)`.

    직능을 넣는 이유: 한 이슈를 lead·planner·advisor·qa·contractor 가 나눠 받는 **단계 분업**은
      서로 다른 일이다 — 종전 설계가 «Issue415 7회 루프» 로 읽은 것이 실측상 이것이었다.
    식별자는 NFKC·소문자·공백/구두점 접기로 정규화한다 — 표기만 다른 재배분을 새 일로 오판하지 않는다.
    """
    # prj3#Issue1204 — 이슈 표기(`Issue1198`·`prj3#Issue1198`·맨 숫자)는 lib 가 (유효 prj, 정규 식별자) 로 접는다. 주제 문장만 아래 접기
    wi = _issue_key().work_ident(ident, prj)
    if wi is not None:
        return (wi[0], wi[1], role or "")
    s = unicodedata.normalize("NFKC", ident or "").lower()
    return (prj, re.sub(r"[\W_]+", " ", s).strip(), role or "")


IDEMPOTENT_STATUSES = ("open", "deferred")   # prj3#Issue997 ② — blocked 재배분(재시도)은 막지 않는다


def existing_dispatch(con, cwd, prj, ident, role, bot_id=None):
    """prj3#Issue997 ② — 같은 일의 활성 배분이 있으면 그 행(dict), 없으면 None. `dispatch` 멱등의 판정 한 곳.

    키 = cwd + `work_key`(prj·정규화 식별자·직능) [+ 지정 봇 `--bot-id`]. 상태는 open·deferred 만 —
    blocked 는 재배분이 곧 재시도라 종전대로 새로 만든다. 2026-10-09 prj1 팀장 몸체 둘이 같은 prj1#Issue617 을 같은 워커에
    동시 배분(`9a1d1572`·`e953c3eb`)한 것이 이 판정이 막는 모양이다."""
    key = work_key(prj, ident, role)
    for r in con.execute("SELECT id, status, owner, payload FROM job WHERE kind = ? AND status IN (%s)"
                         " ORDER BY created_at" % ",".join("?" * len(IDEMPOTENT_STATUSES)),
                         (JOB_KIND, *IDEMPOTENT_STATUSES)).fetchall():
        try:
            pl = json.loads(r["payload"] or "{}")
        except (TypeError, ValueError):
            continue
        if pl.get("cwd") != cwd or work_key(pl.get("prj"), pl.get("issue"), pl.get("role")) != key:
            continue
        if bot_id and pl.get("worker_bot_id") != bot_id:
            continue
        return {"id": r["id"], "status": r["status"], "owner": r["owner"], "payload": pl}
    return None


def _existing_result(ex) -> dict:
    """멱등 응답 — 새 배분을 만들지 않았다. 기동 명령(next_step)은 싣지 않는다(이중 기동 방지)."""
    pl = ex["payload"]
    return {"ok": True, "action": "dispatch", "verdict": "기존", "idempotent": True,
            "job_id": ex["id"], "status": ex["status"], "issue": pl.get("issue"), "role": pl.get("role"),
            "worker_bot_id": pl.get("worker_bot_id"), "dispatched_by": ex["owner"],
            **({"loan_id": pl["loan_id"], "loan_from": pl.get("loan_from")} if pl.get("loan_id") else {}),
            **({"by_session": pl["by_session"]} if pl.get("by_session") else {}),
            "next": f"같은 일의 활성 배분 {ex['id']} 이 이미 있다 — 새로 만들지 않았다(prj3#Issue997 ②). "
                    f"기동이 안 됐으면 `spawn --job-id {ex['id']}`"}


def request_refs(ident, request=None) -> list:
    """prj3#Issue997 ① — 배분이 잇는 인박스 요청 id — 명시 `--request` + topic 안 요청 id(중복 제거·순서 유지)."""
    out = [request] if request else []
    if "fbotreq-" in (ident or ""):                            # 요청 id 가 없으면 inbox 를 부르지 않는다
        for x in _inbox_mod().REQ_REF_RE.findall(ident):       # 요청 id 형식은 fbot-inbox 한 곳
            if x not in out:
                out.append(x)
    return out


def _worker_body_alive(con, bot_id) -> bool:
    """워커 봇의 몸체가 지금 존재하는가 — fbot-state `row_presence` 단일 지점(prj3#Issue1169). 판정 불가(unknown)·봇 부재·적재 실패는 False.

    «생존» 만 면제 사유다 — 모르는 것을 살아 있다고 지어내면 진짜 사망을 브레이커가 못 센다."""
    if not bot_id:
        return False
    try:
        row = con.execute("SELECT * FROM bot WHERE bot_id = ?", (bot_id,)).fetchone()
        return row is not None and _state_required("몸체 생존 판정(row_presence)").row_presence(row) == "present"
    except (FbotError, sqlite3.Error):
        return False


def _body_dead(bot, now) -> bool:
    """워커 봇 몸체가 **죽었다고 판정**되는가 — fbot-state `body_liveness` 단일 지점 (prj3#Issue1188).

    lease 만료만으로 적체 B 로 올리지 않는다 — 감시 대기 중인 살아 있는 몸체는 lease 를 못 올린다(prj3#Issue1169).
    판정 모듈을 못 적재하면 종전 판정(lease 만료 = 문제)으로 떨어지되 사실을 기록한다."""
    try:
        return _state_required("몸체 생존 판정(body_liveness)").body_liveness(bot, now)[0] == "dead"
    except FbotError as e:
        _db().swallowed("lead.watch.body_liveness", e)
        return True


def _verify_breaker_ack(con, ack_id: str, counted: list) -> str:
    """prj3#Issue952 — 서킷브레이커 «원인 확정 후 해제» 증적 검증. 통과면 "", 아니면 거부 사유.

    ack 배분 = kind fbot_dispatch·done · 셈에 든 가장 오래된 실패 이후 생성 · issue/topic/`parent_dispatch_id` 가
    셈에 든 실패 id(전체 또는 꼬리 8자리)를 참조. 배분자 일치는 요구하지 않는다(조사는 보통 총괄 명의).
    """
    row = con.execute("SELECT status, payload, created_at FROM job WHERE kind = ? AND id = ?",
                      (JOB_KIND, ack_id)).fetchone()
    if not row:
        return f"{ack_id} 는 배분 기록에 없다"
    if row["status"] != "done":
        return f"{ack_id} 는 done 이 아니다({row['status']}) — 조사 배분이 끝나야 증적이다"
    if row["created_at"] <= min(c["created_at"] for c in counted):
        return f"{ack_id} 는 셈에 든 가장 오래된 실패보다 먼저 만든 배분이다 — 원인 확정 증적이 아니다"
    try:
        pl = json.loads(row["payload"] or "{}")
    except (TypeError, ValueError):
        pl = {}
    text = " ".join(str(pl.get(k) or "") for k in ("issue", "topic", "parent_dispatch_id"))
    ids = [c["id"] for c in counted]
    if not any(i in text or i.rsplit("-", 1)[-1] in text for i in ids):
        return f"{ack_id} 의 issue/topic/parent_dispatch_id 가 셈에 든 실패 id({', '.join(ids)})를 참조하지 않는다"
    return ""


def judge_demand_guard(con, pol, actor: str = "", ident: str = "", prj=None, role=None,
                       now: int | None = None, breaker_ack: str | None = None) -> dict:
    """수요측 폭주 가드. HR 공급측 가드(세션 수)와 2중 차단 — 계약 §조직.

    ⓐ 동시 배분 상한 — 전역 + 배분자별 (활성 open fbot_dispatch job 수) — **자원** 한계
    ⓑ 같은 일 반복 — 같은 일 키(prj·식별자·직능)를 창 안에 N회 넘게 배분하지 않는다
    ⓒ 연속 실패 서킷브레이커 — 배분자의 창 안 최근 N건이 전부 reaped/cancelled 면 정지
    ⓓ 되풀이 속도 — 배분자가 최근 1시간에 «이미 배분한 일» 을 다시 보낸 수
    ⓔ 배분자 백스톱 — 배분자의 최근 1시간 전체 배분 수(새 일처럼 보이는 연발을 받친다)

    prj3#Issue696 — **월 배분 상한은 차단하지 않는다**(알림 전용 — `cmd_dispatch` 가 도달 시 mq).
      월 누적은 폭주와 정상 몰림을 구별하지 못해, 9월에만 세 번 상향됐다(30→60→70→100).
    prj3#Issue755 — **폭주 판별은 건수가 아니라 «같은 일의 되풀이»** 다. 종전 ⓓ 는 배분자·일과
      무관한 전역 1시간 건수(20)라 도입 이튿날부터 팬아웃(9/27 prj 20곳)·테스트 웨이브(9/28)가
      한도를 채워 남의 정상 배분까지 막았다. 원장 248건 중 238건이 서로 다른 일이었고 속도형
      폭주는 0건이었다 — 새 일로 퍼지는 것은 팬아웃이고, 자원 한계는 ⓐ 가 이미 막는다.
    """
    now = int(now if now is not None else time.time())
    month = month_key(now)
    m_limit = pol["fbot_dispatch_monthly_limit"]
    spent = dispatched_this_month(con, month)
    c_limit = pol["fbot_dispatch_concurrent_limit"]
    active = [j for j in active_dispatches(con) if j["status"] == "open"]

    # prj3#Issue613 — ⓒ **유령은 슬롯을 먹지 않는다.** 워커가 대장에 없으면 `sweep` 이
    #   영원히 못 닫아 슬롯을 무기한 점유한다(실측: `fbot-taskmgr-claude` 배분이 4일 점유).
    #   상한은 *지금 도는 몸체* 를 세려는 것이지 닫히지 않는 기록을 세려는 것이 아니다.
    known = {r[0] for r in con.execute("SELECT bot_id FROM bot")}
    ghosts = [j for j in active
              if (j.get("payload") or {}).get("worker_bot_id") not in known]
    active = [j for j in active if j not in ghosts]

    # prj3#Issue613 — ⓐ **축을 가른다.** 종전에는 상위→하위와 하위→더하위가 같은 전역
    #   카운터를 써서, *내가 일을 받았다는 사실이 내가 일을 내려보낼 슬롯을 먹었다*.
    #   Issue612 가 배분을 **의무**로 만든 뒤 이 충돌이 상시화됐다(팀장이 qa 에 배분하려는
    #   순간 거부 — 규칙이 요구하는 행동을 게이트가 막는다). 폭주 가드의 취지는
    #   *"동시에 몇 개의 몸체가 도는가"* 이므로 **배분자별 상한 + 전역 상한** 2단이면 취지가 산다.
    by = _opt(pol, "fbot_dispatch_actor_limit")
    actor = actor or ""
    # prj3#Issue688 — 배분자는 **`job.owner`** 가 정본이다(`dispatch` 가 owner 에만 쓴다).
    #   종전에는 payload.by 를 읽어 실측 전건이 None → 이 상한이 한 번도 발동하지 않았다.
    mine = [j for j in active if j.get("owner") == actor] if actor else []
    if actor and len(mine) >= by:
        raise Reject(2, f"배분자 동시 상한 도달 — {actor} 의 활성 배분 {len(mine)}건 ≥ 상한 {by}건. "
                        f"자기 배분을 먼저 sweep/cancel 하거나 상한(fbot_dispatch_actor_limit)을 조정한다")
    if len(active) >= c_limit:
        raise Reject(2, f"동시 배분 상한 도달 — 활성 배분 {len(active)}건 ≥ 상한 {c_limit}건"
                        + (f" (유령 {len(ghosts)}건은 제외했다)" if ghosts else ""))

    # ── 패턴 가드 (prj3#Issue696) — 창 안의 배분 기록 전체(종결 포함)를 본다 ──
    win_h = _opt(pol, "fbot_dispatch_pattern_window_hours")
    recent = [dict(r) for r in con.execute(
        "SELECT id, status, payload, result, owner, created_at FROM job"
        " WHERE kind = ? AND created_at >= ? ORDER BY created_at DESC",
        (JOB_KIND, now - win_h * 3600))]
    for r in recent:
        try:
            r["payload"] = json.loads(r["payload"] or "{}")
        except (TypeError, ValueError):
            r["payload"] = {}
        r["result"] = _json_or_empty(r["result"])
    # prj3#Issue997 — 중복 정리 취소는 일을 한 번 더 시킨 것이 아니다. 상한 셈(ⓑ·ⓓ·ⓔ)에서 뺀다
    #   (prj15 Issue989 지휘 흐름: 정리 취소가 developer 4/4 를 소모해 정상 종결 배분을 거부시켰다)
    recent = [r for r in recent if not cancelled_with(r, COUNT_EXEMPT_VERDICTS)]

    # prj3#Issue755 — 창 안 기록을 오래된 것부터 훑어 «되풀이»(앞선 같은 일 키가 창 안에 있음)를
    #   표시한다. 창 밖 선행은 보지 않는다 — 하루 지난 재배분은 새 라운드다(ⓑ 와 같은 창).
    seen = set()
    for r in reversed(recent):                       # recent 는 DESC
        p = r["payload"]
        k = work_key(p.get("prj"), p.get("issue"), p.get("role"))
        r["repeat"] = k in seen
        seen.add(k)
    key = work_key(prj, ident, role)
    is_repeat = bool(ident) and key in seen
    hour = [r for r in recent if r["created_at"] >= now - 3600]
    last_hour = len(hour)   # 전역 — 관측값일 뿐 판정에 쓰지 않는다(Issue755)

    # ⓑ 같은 일 반복 — 한 일을 창 안에 r_limit 번 배분했으면 거부. 식별자가 없으면 건너뛴다.
    #   prj3#Issue755 — 키에 직능을 넣었다. 종전(prj·식별자)은 5단계 정상 파이프라인도 막았다.
    r_limit = _opt(pol, "fbot_dispatch_issue_repeat_limit")
    same = 0
    if ident:
        same = sum(1 for r in recent
                   if work_key(r["payload"].get("prj"), r["payload"].get("issue"),
                               r["payload"].get("role")) == key)
        if same >= r_limit:
            raise Reject(1, f"같은 일 재배분 상한 도달 — prj{prj} '{ident[:60]}'({role or '-'}) 를 "
                            f"최근 {win_h}시간에 {same}건 배분했다(상한 {r_limit}). 반복 원인을 사람이 판단한다")

    # ⓓ 되풀이 속도 — 여러 일을 돌아가며 다시 보내는 루프(키마다 ⓑ 미달)를 잡는다. **이번 배분이
    #   되풀이일 때만** 막는다 — 같은 배분자라도 새 일은 새 수요다. 남의 되풀이는 세지 않는다.
    rep_limit = _opt(pol, "fbot_dispatch_repeat_hourly_limit")
    reps = sum(1 for r in hour if r["owner"] == actor and r["repeat"]) if actor else 0
    if actor and is_repeat and reps >= rep_limit:
        raise Reject(1, f"되풀이 속도 상한 도달 — {actor} 가 최근 1시간에 이미 배분한 일을 다시 보낸 것이 "
                        f"{reps}건이다(상한 {rep_limit}). 같은 일을 도는 루프인지 확인한다 — "
                        f"새 일은 이 가드에 걸리지 않는다(fbot_dispatch_repeat_hourly_limit)")

    # ⓔ 배분자 백스톱 — 문구만 바꿔 새 일처럼 보이는 연발을 받친다. 배분자 동시 상한(ⓐ) 아래에서
    #   이 수에 닿으려면 몸체 평균 수명이 60×동시/백스톱 분 이하여야 한다 — 정상 작업의 모양이 아니다.
    #   **배분자별**이다(Issue613 교훈): 한 배분자(테스트 포함)의 연발이 남의 배분을 막지 않는다.
    a_limit = _opt(pol, "fbot_dispatch_actor_hourly_limit")
    mine_hour = sum(1 for r in hour if r["owner"] == actor) if actor else 0
    if actor and mine_hour >= a_limit:
        raise Reject(2, f"배분자 시간당 백스톱 도달 — {actor} 가 최근 1시간 {mine_hour}건 배분(상한 {a_limit}). "
                        f"서로 다른 일이라도 이 속도면 몸체가 비정상적으로 빨리 끝나고 있다 — 문구만 바꾼 "
                        f"루프인지 확인한다. 다른 배분자는 막지 않는다(fbot_dispatch_actor_hourly_limit)")

    # ⓒ 연속 실패 — 배분자의 창 안 최근 N건이 전부 실패면 정지. done 1건이면 끊기고,
    #   창을 벗어나면 자동 해제된다(사람이 원인을 고칠 시간). 진행 중(open 등)은 세지 않는다.
    #   prj3#Issue819 — hub 원클릭 회수분(`RECLAIM_CALLERS`)은 세지도 끊지도 않는다. 원장 청소이지
    #   스폰·lease 결함의 신호가 아니다(2026-09-29 실측: 회수 5건이 팀장 배분을 막았다).
    f_limit = _opt(pol, "fbot_dispatch_fail_streak_limit")
    streak = 0
    counted = []
    ack_used = None
    if actor:
        for r in recent:
            if r["owner"] != actor:
                continue
            # prj3#Issue952 — breaker_ack 로 열린 배분은 상태와 무관하게 연속을 끊는다(그 뒤 새 3연속은 재차단)
            if r["payload"].get("breaker_ack"):
                break
            # prj3#Issue788_2 — reap 이 이슈 미완료 배분을 `reaped` 대신 `blocked(worker_died)` 로 둔다. lease 사망이라는
            #   신호는 같으므로 reap 발은 실패로 센다(회수 발 worker_died 는 청소라 세지 않는다 — `RECLAIM_CALLERS`)
            died = (r["status"] == "blocked" and r["payload"].get("blocked_by") == "worker_died"
                    and (r["payload"].get("worker_died") or {}).get("by") == "reap")
            if not died and r["status"] not in FAIL_STATUSES + ("done",):
                continue
            # prj3#Issue1349 — 호스트 비정상 재부팅 사건(`blocked(host_reboot)` 는 위 died 가 아니라 이미 빠진다 · topic·완료 판정으로 reaped 된
            #   건은 result.cause)은 스폰·lease 결함의 신호가 아니다 — 몸체 일괄 사망 3건이 «연속 3실패» 로 배분자를 막지 않게 세지도 끊지도 않는다
            if r["status"] in FAIL_STATUSES and r["result"].get("cause") == "host_reboot":
                continue
            # prj3#Issue1169 — 몸체가 지금 살아 있는 워커의 reap 발 worker_died 는 lease 만료 오판이다(Monitor 대기 등 툴 호출 없는
            #   구간엔 heartbeat 가 lease 를 못 올린다). 스폰·lease 결함의 신호가 아니므로 세지도 끊지도 않는다
            if died and _worker_body_alive(con, r["payload"].get("worker_bot_id")):
                continue
            if r["status"] == "cancelled" and r["result"].get("cancelled_by") in RECLAIM_CALLERS:
                continue
            # prj3#Issue952 — 정상 게이트 차단 취소(gate_failed)는 스폰·lease 결함 신호가 아니다
            if cancelled_with(r, BREAKER_EXEMPT_VERDICTS):
                continue
            # prj3#Issue986 — 하네스 고정 오버헤드로 난 spawn_failed 는 배분자가 고칠 수 없는 입력이 아니다(줄일 topic 이 없다)
            if r["status"] == "cancelled" and r["result"].get("verdict") == "spawn_failed" \
                    and r["result"].get("cause") == "harness_overhead":
                continue
            if r["status"] == "done":
                break
            streak += 1
            counted.append(r)
        if streak >= f_limit:
            if breaker_ack:
                why = _verify_breaker_ack(con, breaker_ack, counted)
                if why:
                    raise Reject(2, f"--breaker-ack 거부 — {why}")
                ack_used = breaker_ack
            else:
                raise Reject(1, f"연속 실패 서킷브레이커 — 셈 주체(--by) {actor} 의 최근 배분 {streak}건이 연달아 "
                                f"reaped/cancelled 다(상한 {f_limit}). 내 배분이 아니라면 --by 가 내 신원인지 확인한다"
                                f"(생략 시 결속 신원, 신원 없으면 전역 팀장). 스폰·lease 결함부터 확인한다. "
                                f"{win_h}시간 창을 벗어나거나 done 이 생기면 자동 해제. 원인 조사가 끝났다면 "
                                f"그 조사 배분(done)을 `dispatch --breaker-ack <job_id>` 로 연결해 푼다")

    return {"month": month, "spent": spent, "monthly_limit": m_limit,
            "monthly_over": spent >= m_limit,
            "active": len(active), "concurrent_limit": c_limit,
            "actor": actor, "actor_active": len(mine), "actor_limit": by,
            "ghosts_excluded": len(ghosts),
            "last_hour": last_hour, "repeat": is_repeat,
            "repeat_last_hour": reps, "repeat_hourly_limit": rep_limit,
            "actor_last_hour": mine_hour, "actor_hourly_limit": a_limit,
            "issue_repeat": same, "issue_repeat_limit": r_limit,
            "fail_streak": streak, "fail_streak_limit": f_limit, "breaker_ack": ack_used}


# ── mq alert 발신 (helper 경유 — 제안까지만, 사람 응답 대기) ────────────────

def mq_alert(message: str, topic: str = "fbot.dispatch.stuck", key: str = None) -> str:
    """봇 신호 발신 — **토픽 발행**이다(prj3#Issue1322_4). 종전엔 `aoa-mq-enqueue.sh --alert` 로 사람 큐에 직접 적재해
    사람이 할 일이 없는 신호(적체·쿼터 사망·월 배분 도달)가 큐를 채웠다. 받는 곳·등급은 호출자가 아니라 토픽 등록부가 정한다 —
    `fbot.dispatch.stuck`(notify → session:prj3)·`fbot.cost.guard`(log → digest «봇 신호»). 함수 이름은 호출자·테스트 호환으로 유지.

    사람 판단이 필요한 **이벤트**(watch 적체 에스컬레이션·쿼터 차단·월 배분 기준 도달·«완료 미확인» 통지 포기 — prj3#Issue947)의 발신구다.
    완료(sweep)는 로그라 여기로 오지 않는다(prj3#Issue750). 반환은 발행 id — 호출자가 `notify_alert_id` 로 저장한다.
    ⚠️ 호출측은 **건당 1회가 아니라 묶음 1회**로 부른다 (Issue399 규약: 통지 1회·묶음). key 를 생략하면 본문 해시라 같은 본문은 1회다.
    prj3#Issue947 — 상한 MQ_ALERT_TIMEOUT_S: 발행 프로세스를 새 세션(프로세스 그룹)으로 띄워 넘으면 그룹째 끊는다(aoa-signal.publish).
    """
    sig = _signal()
    try:
        return sig.publish(topic, message, key=key, source=BOT_ID, timeout=MQ_ALERT_TIMEOUT_S)
    except sig.SignalError as e:
        raise FbotError(f"에스컬레이션 발행 실패: {e}")


# ── 완료 감지·통지 (Issue438 ④ — 상태 전이 시점 통지) ──────────────────────

# 완료 판정(`ISSUE_HASH_RE`·`issue_completed_in`)은 공유 모듈 lib/issue-completion.py 한 곳이다 (prj3#Issue944).
#   `sh/issue-tx.py` 의 완료 표기 경고가 sweep 과 같은 판정을 쓰도록 뽑았다 — 규칙과 근거(prj3#Issue693_2·790)는 그쪽.
#   이 모듈의 이름은 그대로 내보낸다 — fbot-state(`lead.issue_completed_in`)·테스트 대역 주입(`m.issue_completed_in = …`)이 쓴다.
#   적재는 **처음 쓸 때** 한다(fbot-ident·selection 과 같은 방식) — lib 가 깨져도 완료 판정을 안 쓰는 서브커맨드와
#   fbot-state `_lead_mod()`(적재 실패를 삼키고 worker_died 재배분을 끈다)가 함께 죽지 않게 한다.
_ISSUE_COMPLETION = None


def _issue_completion():
    global _ISSUE_COMPLETION
    if _ISSUE_COMPLETION is None:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib/issue-completion.py")
        spec = importlib.util.spec_from_file_location("fbot_issue_completion", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _ISSUE_COMPLETION = mod
    return _ISSUE_COMPLETION


def issue_completed_in(cwd, issue):
    return _issue_completion().issue_completed_in(cwd, issue)


def _is_req_ident(pl) -> bool:
    """topic 배분이 업무 접수 `Req<N>` 을 지목하는가 (prj3#Issue1173 ⓒ).
    🔧 prj3#Issue1284 — 맨 식별자(`Req42`)뿐 아니라 맨 앞 지목(`Req42 처리 — …`)도 Req 배분이다. 판정은 lib `req_ref` 한 곳."""
    return pl.get("ident_kind") == "topic" and _req_ref(pl.get("issue")) is not None


def _is_req_bare(pl) -> bool:
    """topic 이 맨 Req 식별자(`Req42`)인가 — 종전(prj3#Issue1173 ⓒ) 판정. 세션 0 상향 생략은 이것만 받는다(자유 문장 후속 배분이
    이미 완료된 부모 Req 때문에 «몸체 미기동» 상향을 잃지 않게 — prj3#Issue1284 2차 리뷰)."""
    return pl.get("ident_kind") == "topic" and _ledger_file((pl.get("issue") or "").strip()) == "Request.md"


def _req_ledger_ok(con, job, since) -> bool:
    """Request.md 완료 소속을 topic 배분의 증거로 써도 되는가 — 워커의 **명시 거부**가 없을 때만 (prj3#Issue1284 2차 리뷰).

    `topic_evidence` 의 ⓐ(마지막 명시 status ≠ done)·ⓑ(`--expect` 계약)는 워커 본인의 말·배분 계약이라 장부가 덮지 못한다.
    덮으면 이미 완료된 부모 Req 의 후속·하위 배분(`Req42 후속 보완`)이 미완 회신·산출 부재인 채 닫힌다."""
    pl = job.get("payload") or {}
    if any(isinstance(p, str) and p for p in (pl.get("expect") or [])):
        return False
    stated = [r for r in worker_reports(con, job, since) if r["status"] in _report_statuses()]
    return not stated or stated[-1]["status"] == "done"


def _req_parent(req):
    """서브 항목(`Req43_2`) → 부모(`Req43`) — 이동 단위는 `## Req<N>` 블록이다(`issue-tx move` 는 `###` 단독 이동 불가)."""
    return req.split("_", 1)[0] if req else req


def _req_ref(text):
    """맨 앞에서 지목한 Req 의 장부 키(`Req42`, prj 접두 제거) — 없으면 None. 판정은 lib 한 곳 (prj3#Issue1284)."""
    return _issue_completion().req_ref(text or "")


def _req_of(pl):
    """배분 payload 가 다루는 Req 장부 키 — topic 지목 또는 `--issue Req<N>`. Req 가 아니면 None (prj3#Issue1284)."""
    kind = (pl or {}).get("ident_kind")
    if kind == "topic":
        return _req_ref(pl.get("issue"))
    if kind == "issue" and _ledger_file((pl.get("issue") or "").strip()) == "Request.md":
        return _req_ref(pl.get("issue"))
    return None


def request_from_req_header(con, cwd, ident, dispatcher):
    """배분이 처리하는 **인박스 요청**을 `Request.md` 의 Req 헤더에서 건진다 — 연결 판정 단일 지점 (prj3#Issue1387 ⓐ).

    팀장이 요청을 자기 `Request.md` 의 Req 로 접수하고 `--issue Req37_1` 식으로만 배분하면 원장에 배분↔요청 연결(`payload.request_id`)이 없어
    하위가 전부 done 이어도 `close_fulfilled` 가 요청을 못 닫는다(2026-11-23 `fbotreq-1795405157-75abee09`, `dispatches: []`). 헤더의
    `요청: fbotreq-…` 가 그 연결의 사람 쪽 기록이므로 **후보가 정확히 1건**일 때만 잇는다 — 0건·2건 이상은 추정하지 않고(None) 명시 `--request` 를 기다린다.
    그 1건도 `request_link_error` 를 통과해야 한다(자기 앞 열린 요청·질문 아님) — 남의 요청·닫힌 요청은 잇지 않는다. 어떤 실패도 None."""
    try:
        req = _req_ref(ident)
        if not req:
            return None
        ids = _issue_completion().req_header_requests(cwd, _req_parent(req))
        if len(ids) != 1:
            return None
        return None if _inbox_mod().request_link_error(con, ids[0], dispatcher) else ids[0]
    except Exception:
        return None


def topic_req_warning(topic):
    """`dispatch --topic` 이 Req 번호로 시작하는 **자유 문장**이면 경고 1줄 — 아니면 None (prj3#Issue1284 ②).

    실측 2026-11-03 prj7 — `--topic "Req42 처리 — …"` 는 Req 장부 대조 없이 topic 증적만으로 닫혀 Req 가 접수에 남았다.
    자동 승격(`--issue Req<N>`)은 하지 않는다 — 한 Req 를 나눈 하위 배분(Req43 26 job)이 멱등 판정(같은 식별자·직능)에
    합쳐져 첫 배분만 남는다. 단건이면 배분자가 `--issue` 로 고쳐 내고, 분할이면 마지막 하위 뒤 이동 대기가 brief 에 뜬다."""
    t = (topic or "").strip()
    req = _req_ref(t)
    if not req:
        return None
    if _ledger_file(t) == "Request.md":   # 맨 식별자 — topic 배분은 워커 done 보고만으로도 닫혀 장부 대조가 강제되지 않는다
        return (f"`--topic {req}` 대신 `--issue {req}` 로 배분한다 — issue 배분은 Request.md 에서 {req} 가 ✅ 완료로 옮겨져야 "
                f"sweep 이 닫는다(워커가 종결 때 옮긴다). 지시 본문은 `--note` (prj3#Issue1284)")
    return (f"topic 이 {req} 로 시작하는 자유 문장이다 — 단건 처리면 `--issue {req} --note '<본문>'` 으로 배분한다"
            f"(sweep 이 Request.md 완료를 대조하고, 워커가 종결 때 {req} 를 ✅ 완료로 옮긴다). 한 Req 를 나눈 하위 배분이면 그대로 두되 "
            f"마지막 하위가 끝나면 배분자가 {req} 를 옮긴다 — brief «Req 완료 이동 대기» (prj3#Issue1284)")


# prj3#Issue1284 — «Req 완료 이동 대기» 를 찾는 종결 배분 창(일). 그보다 오래된 종결은 원장 정리 대상이라 보지 않는다
REQ_STRANDED_DAYS = 14


def _req_move_cmd(cwd, req) -> str:
    return (f"① {req} 헤더 끝에 (완료: YYYY.MM.DD, commit: <hash>|없음 — 사유) ✅ ② cd {cwd} && "
            f"python3 ~/.claude/sh/issue-tx.py --file Request.md move {req} --to '✅ 완료'")


def _req_key(pl):
    """이동 대기 묶음 키의 Req — 서브 지목은 부모로 접는다 (prj3#Issue1284 2차 리뷰)."""
    return _req_parent(_req_of(pl))


def req_stranded(con, owner=None, keys=None, days=REQ_STRANDED_DAYS, acts=None) -> list:
    """«Req 완료 이동 대기» — 그 Req 를 다룬 배분이 **전부 종결**(done)됐는데 Request.md 에서 아직 접수·처리중인 Req (prj3#Issue1284).

    종결 주체: 단건 `--issue Req<N>` 은 워커가 종결 때 옮긴다(`/issue-closer-g` Req 절 — 안 옮기면 sweep 이 닫지 않는다).
    topic 배분(하위 분할 포함)은 마지막 하위가 끝난 뒤 **배분자**가 옮긴다 — 이 목록이 그 압박이다(brief 절·sweep `req_followup`).
    파생 뷰다(표지 없음) — 옮기면 다음 조회에서 빠진다. 판정 불가(Request.md 부재·항목 없음)는 넣지 않는다.
    서브 지목(`Req43_2 …`)은 부모 `Req43` 으로 묶는다 — 형제 하위가 살아 있으면 대기 아님, 이동 명령도 부모 블록.
    완료 섹션으로 옮겼으나 완료 표기가 없는 Req 도 넣는다(`why`) — sweep 이 영원히 미완료로 읽는 자리다(Issue944 와 같은 사각).
    `keys` = 볼 (cwd, req) 집합(없으면 전부) · `owner` = 배분자 필터 · `acts` = 호출자가 이미 읽은 active_dispatches.
    반환 `[{req, cwd, prj, owners, last_job, why, cmd}]`."""
    since = int(time.time()) - days * 86400
    groups, live = {}, set()
    for d in (acts if acts is not None else active_dispatches(con)):
        r = _req_key(d.get("payload") or {})
        if r:
            live.add((os.path.abspath(os.path.expanduser((d["payload"] or {}).get("cwd") or "")), r))
    for row in con.execute("SELECT id, owner, payload, created_at FROM job WHERE kind = ? AND status = 'done'"
                           " AND created_at >= ? AND payload LIKE '%Req%' ORDER BY created_at", (JOB_KIND, since)).fetchall():
        pl = _json_or_empty(row["payload"])
        r = _req_key(pl)
        if not r or not pl.get("cwd"):
            continue
        key = (os.path.abspath(os.path.expanduser(pl["cwd"])), r)
        if keys is not None and key not in keys:
            continue
        g = groups.setdefault(key, {"owners": set(), "last_job": None, "prj": pl.get("prj")})
        if row["owner"]:
            g["owners"].add(row["owner"])
        g["last_job"] = row["id"]
    ic, ledgers, out = _issue_completion(), {}, []
    for (cwd, r), g in groups.items():
        if (cwd, r) in live:
            continue   # 같은 Req 의 하위 배분이 살아 있다 — 마지막 하위가 끝난 뒤 본다
        if owner and owner not in g["owners"]:
            continue
        if cwd not in ledgers:   # Request.md 는 cwd 당 1회 읽는다
            try:
                with open(os.path.join(cwd, "Request.md"), encoding="utf-8") as f:
                    ledgers[cwd] = f.read().split("\n")
            except OSError:
                ledgers[cwd] = None
        lines = ledgers[cwd]
        if not lines:
            continue   # 판정 불가
        sec = ic.section_of(lines, r)
        if sec is None:
            continue
        if any(w in sec for w in ic._REQ_WAIT_SECTIONS):
            why = "접수·처리중 잔류"
        elif ic.is_done_section(sec) and ic.done_unmarked(lines, r):
            why = "완료 섹션이나 완료 표기 누락 — 헤더 끝 (완료: …) ✅"
        else:
            continue   # 이미 옮겼다(완료·보류·반려)
        out.append({"req": r, "cwd": cwd, "prj": g["prj"], "owners": sorted(g["owners"]),
                    "last_job": g["last_job"], "why": why, "cmd": _req_move_cmd(cwd, r)})
    return out


def _req_followups(con, done) -> list:
    """이번 sweep 에서 닫힌 배분이 «Req 완료 이동 대기» 를 만들었으면 completed 항목에 `req_followup` 을 단다 (prj3#Issue1284 ③)."""
    keys, by_job = set(), {}
    for c in done:
        row = con.execute("SELECT payload FROM job WHERE id = ?", (c.get("job_id"),)).fetchone()
        pl = _json_or_empty(row["payload"]) if row else {}
        r = _req_key(pl)
        if r and pl.get("cwd"):
            k = (os.path.abspath(os.path.expanduser(pl["cwd"])), r)
            keys.add(k)
            by_job[c.get("job_id")] = k
    if not keys:
        return []
    hit = {(x["cwd"], x["req"]): x for x in req_stranded(con, keys=keys)}
    out = []
    for c in done:
        x = hit.get(by_job.get(c.get("job_id")))
        if x:
            c["req_followup"] = {"req": x["req"], "cwd": x["cwd"], "prj": x["prj"], "cmd": x["cmd"]}
            if x not in out:
                out.append(x)
    return out


def _ledger_file(issue) -> str:
    """식별자가 사는 장부 파일 — `Req<N>` 은 Request.md, 그 밖은 Issue.md. 판정은 lib 한 곳 (prj3#Issue1096)."""
    try:
        return _issue_completion().ledger_file(issue or "")
    except Exception:
        return "Issue.md"


def issue_done_unmarked(cwd, issue):
    """완료 섹션에 있는데 완료 표기 누락인가 — True/False/None(판독 불가). 판정은 lib 한 곳 (prj3#Issue968)."""
    return _issue_completion().issue_done_unmarked(cwd, issue)


def __getattr__(name):   # PEP 562 — `lead.ISSUE_HASH_RE` 도 지연 적재로 내보낸다
    if name == "ISSUE_HASH_RE":
        return _issue_completion().ISSUE_HASH_RE
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _json_or_empty(text) -> dict:
    try:
        v = json.loads(text or "{}")
    except (ValueError, TypeError):
        return {}
    return v if isinstance(v, dict) else {}


def session_token_usage(payload: dict) -> dict:
    """워커 세션의 **Claude 쪽** 토큰 합계 — 배분 완료 기록에 싣는다 (prj3#Issue699_2).

    왜 — 비용 원장(`data/codex/usage.jsonl`)에는 codex 토큰만 남아 «외부에 맡겨 얼마나
    아꼈나» 를 잴 반대편 숫자가 없었다. 세션 기록(`fbot_session.payload.session_id`)으로
    transcript 를 찾아 assistant 메시지 usage 를 더한다.
    ⚠️ 스트리밍은 같은 `message.id` 를 content block 마다 되풀이한다 — id 로 한 번만 센다.
    ⚠️ agent 형태(`source=agent-done`)는 session_id 가 **부모** 세션이라 분리할 수 없다 —
       부모 합계를 워커 몫으로 적으면 거짓이므로 `unmeasured` 로 남긴다.
    반환 status: ok · missing(transcript 없음) · unmeasured(측정 불가 — reason 동반).
    """
    sid = (payload or {}).get("session_id") or ""
    if not sid:
        return {"status": "unmeasured", "reason": "세션 기록에 session_id 없음"}
    if (payload or {}).get("source") == "agent-done":
        return {"status": "unmeasured", "reason": "agent 형태 — session_id 가 부모 세션이라 분리 불가"}
    root = os.environ.get("FBOT_TRANSCRIPT_ROOT") or os.path.expanduser("~/.claude/projects")
    hits = glob.glob(os.path.join(glob.escape(root), "*", glob.escape(sid) + ".jsonl"))
    if not hits:
        return {"status": "missing", "session_id": sid}
    seen, counted, tot = set(), 0, {"input": 0, "output": 0, "cache_creation": 0, "cache_read": 0}
    try:
        with open(hits[0], encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                msg = d.get("message") if isinstance(d, dict) else None
                u = msg.get("usage") if isinstance(msg, dict) else None
                if not isinstance(u, dict):
                    continue
                mid = msg.get("id")
                if mid:
                    if mid in seen:
                        continue
                    seen.add(mid)
                tot["input"] += int(u.get("input_tokens") or 0)
                tot["output"] += int(u.get("output_tokens") or 0)
                tot["cache_creation"] += int(u.get("cache_creation_input_tokens") or 0)
                tot["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
                counted += 1
    except OSError as e:
        return {"status": "unmeasured", "reason": f"transcript 읽기 실패: {e}"}
    if not counted:
        # 파일은 찾았는데 usage 가 1건도 없다 — 0 토큰이 아니라 **측정 실패**다(codex 3회차 medium)
        return {"status": "unmeasured", "reason": "transcript 에 usage 행 없음", "session_id": sid}
    return {"status": "ok", **tot, "total": sum(tot.values()), "messages": counted}


def detect_completions(con: sqlite3.Connection) -> list:
    """미종결 배분 중 **완료된 것**을 골라낸다 — `detect_closures` 의 completed 만.

    판정(계약 Issue438 ④): 배분의 워커 봇이 `checkout` 이고, 그 봇 귀속
    `fbot_session` job(status=done — 퇴근 훅이 남긴다)이 **배분 생성 이후**에
    존재하면 배분 완료다.

    ⚠️ `created_at >= 배분 시각` 조건이 핵심이다 — 같은 bot_id 로 재배분한 경우
    직전 배분의 낡은 세션 기록이 새 배분을 완료로 오판하는 것을 막는다.
    ⚠️ reap(lease 만료 강제 퇴근)은 세션 기록을 남기지 않는다 — 즉 **퇴근 상태만으로는
    완료가 아니다**. 그 경우는 watch 의 적체 B 판정으로 남는다(오판 금지).
    🔧 prj3#Issue929 — topic 배분은 퇴근만으로 완료가 아니다. 산출 증적(`topic_evidence`)이 없으면
    «완료 미확인»(`verdict: unconfirmed`)이라 여기서는 빠진다 — brief «완료 감지» 가 그것을 완료로 세지 않게.
    """
    return [c for c in detect_closures(con) if c["verdict"] == "completed"]


# prj3#Issue929 — blocked 하위 사유: 워커는 퇴근(세션 done)했으나 topic 배분의 산출 증적이 없다.
#   `question`(Issue749)·`worker_died`(prj3#Issue788_2) 와 같은 축이다 — WIP 미점유(호출측 `open` 필터)·watch 적체 B 밖(open 만)·
#   매니저 부모 보류(`child_is_live`)·`close`/`cancel` 로 정리. 증적이 뒤늦게 오면 다음 sweep 이 completed 로 올린다.
#   어휘(`unconfirmed`·보고 status)는 fbot-state 단일 지점을 읽는다 — `_unconfirmed()`·`_report_statuses()`
REQUEST_KIND = "fbot_request"            # fbot-inbox.py KIND — 워커 상향 보고(defer)가 실리는 원장 kind
HASH_PROBE_MAX = 12                      # 배분 1건당 커밋 대조 상한 — 미확인 배분은 sweep 마다 재평가된다
GIT_PROBE_SECS = 5


def worker_reports(con: sqlite3.Connection, job: dict, since: int) -> list:
    """배분 `job` 에 대한 **워커의 상향 보고** — `since` 이후, 생성 순 (prj3#Issue929).

    짝 = 인박스 `fbot_request` 중 `from` = 워커 · (`corr_id` = 배분 id 또는 `dispatch_id` = 배분 id). defer 는 활성 배분 id 를
    `corr_id` 로 달고, 기원 요청으로 간 보고는 `dispatch_id` 로 잇는다(fbot-inbox `defer`). `nodelegate_records` 와 같은 짝이다.
    질문(`question`)은 진행 중 결정 요구라 완료 보고가 아니다.
    """
    wid = (job.get("payload") or {}).get("worker_bot_id")
    if not wid:
        return []
    out = []
    skip = ("question", _unconfirmed())
    for r in con.execute(
            "SELECT id, payload, created_at FROM job WHERE kind = ? AND created_at >= ?"
            " AND json_extract(payload, '$.from') = ?"
            " AND (json_extract(payload, '$.corr_id') = ? OR json_extract(payload, '$.dispatch_id') = ?)"
            " ORDER BY created_at, rowid", (REQUEST_KIND, since, wid, job["id"], job["id"])).fetchall():
        pl = _json_or_empty(r["payload"])
        if pl.get("kind") in skip:
            continue
        out.append({"id": r["id"], "at": r["created_at"], "body": str(pl.get("body") or ""),
                    "status": pl.get("report_status")})
    return out


def _git_env() -> dict:
    """상속된 GIT_DIR 류를 걷은 env — 훅 안에서 불리면 호출측 repo 를 가리킨다."""
    return {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}


def _git_fail(e) -> str:
    if isinstance(e, subprocess.TimeoutExpired):
        return f"시간 초과 {GIT_PROBE_SECS}s"
    return f"{type(e).__name__}: {e}"[:120]


def _git_probe(cwd: str):
    """`cwd` 가 git 으로 **조회되는가** — `(True, None)` 또는 `(False, 사유)` (prj3#Issue929 검토 ⑤).
    비repo·safe.directory 거부(dubious ownership)·시간 초과·git 부재를 «해시가 repo 에 없다» 와 가른다 —
    둘을 한 문구로 내면 매니저가 «워커가 거짓 해시를 냈다» 로 오진한다."""
    try:
        r = subprocess.run(["git", "-C", os.path.expanduser(cwd), "rev-parse", "--git-dir"],
                           capture_output=True, text=True, timeout=GIT_PROBE_SECS, env=_git_env())
    except (OSError, subprocess.SubprocessError) as e:
        return False, _git_fail(e)
    if r.returncode != 0:
        msg = (r.stderr or "").strip().splitlines()
        return False, (msg[-1] if msg else f"rc={r.returncode}")[:120]
    return True, None


def _commit_time(cwd: str, h: str):
    """`cwd` repo 의 커밋 `h` 시각 — 반환 `(epoch | None, 조회 실패 사유 | None)`.
    `(None, None)` = 조회는 됐고 그 커밋이 없다(rc≠0). `(None, 사유)` = 시간 초과·실행 실패·출력 해석 불가 — 판정 불가다."""
    try:
        r = subprocess.run(["git", "-C", os.path.expanduser(cwd), "show", "-s", "--format=%ct", h + "^{commit}", "--"],
                           capture_output=True, text=True, timeout=GIT_PROBE_SECS, env=_git_env())
    except (OSError, subprocess.SubprocessError) as e:
        return None, _git_fail(e)
    if r.returncode != 0:
        return None, None
    try:
        return int(r.stdout.strip().splitlines()[-1]), None
    except (ValueError, IndexError):
        return None, f"출력 해석 불가: {r.stdout.strip()[:60]!r}"


# prj3#Issue1226 — topic 배분이 이슈를 지목하면(`Issue<N> 해결 …`) 완료 증적은 **그 이슈의 산출**이어야 한다.
TOPIC_TARGET_RE = re.compile(r"^\s*(?:prj\d+#)?Issue(\d+(?:_\d+)?)(?![\w])")


def _topic_target_issue(topic):
    """topic 문구가 맨 앞에서 지목한 이슈 번호(`1224`·`1224_2`) — 지목이 없으면 None.
    맨 앞 토큰만 본다: 본문 중간에 스친 번호(선례·부수 작업)는 배분 대상이 아니다."""
    mo = TOPIC_TARGET_RE.match(topic or "")
    return mo.group(1) if mo else None


def _commit_names_issue(cwd, h, num):
    """커밋 `h` 의 메시지가 이슈 `num` 을 가리키는가 — 반환 `(True|False, 조회 실패 사유 | None)`.
    번호 뒤에 숫자가 이어지면(`…99210` ↔ `9921`) 다른 이슈다. 서브 이슈 표기(`…9921_2`)는 부모(`9921`) 지목에 귀속된다."""
    try:
        r = subprocess.run(["git", "-C", os.path.expanduser(cwd), "show", "-s", "--format=%B", h + "^{commit}", "--"],
                           capture_output=True, text=True, timeout=GIT_PROBE_SECS, env=_git_env())
    except (OSError, subprocess.SubprocessError) as e:
        return False, _git_fail(e)
    if r.returncode != 0:
        return False, None
    return re.search(r"Issue" + re.escape(num) + r"(?!\d)", r.stdout) is not None, None


def _fresh_path(path: str, cwd: str, since: int) -> bool:
    """선언 산출이 실재하고 배분(재개·reopen) 이후 갱신됐는가 — 전부터 있던 파일은 이번 산출이 아니다."""
    p = os.path.expanduser(path)
    if not os.path.isabs(p) and cwd:
        p = os.path.join(os.path.expanduser(cwd), p)
    try:
        mtime = os.path.getmtime(p)
    except OSError:
        return False
    # prj3#Issue959 ② — 추적·무변경 파일의 내용은 **마지막 커밋** 때 정해졌다. mtime 은 checkout·restore 로도 움직이고(정방향 오인),
    #   reopen 전에 쓰고 뒤에 커밋한 산출은 mtime 이 낡아 보인다(역방향 오인 — `1a7060b8`). 추적·수정 중·미추적·git 실패는 종전 mtime.
    d, name = os.path.dirname(p) or ".", os.path.basename(p)
    # prj3#Issue971 ② — `-- <name>` 은 pathspec 이라 `*`·`?`·`[` 가 glob 으로 풀려 이웃 파일의 커밋을 제 것으로 읽는다(신선 오판정)
    env = dict(_git_env(), GIT_LITERAL_PATHSPECS="1")
    try:
        def _git(*a):
            return subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, timeout=GIT_PROBE_SECS, env=env)
        if _git("ls-files", "--error-unmatch", "--", name).returncode == 0:
            st = _git("status", "--porcelain", "--", name)
            if st.returncode == 0 and not st.stdout.strip():
                lg = _git("log", "-1", "--format=%ct", "--", name)
                if lg.returncode == 0 and lg.stdout.strip():
                    return int(lg.stdout.strip().splitlines()[-1]) >= since
    except (OSError, subprocess.SubprocessError, ValueError):   # swallow-ok: git 증거 조회 실패 = 증거 없음(비-git 디렉토리·git 부재는 정상 경로)
        pass
    return mtime >= since


def done_evidenced(status, payload, result) -> bool:
    """`done` 이 **증적 있는 완료**인가 — 미룬 배분 승격(`promote_deferred`)의 판정 단일 지점 (prj3#Issue929 ②).

    topic 배분은 `result.evidence` 가 있어야 한다 — sweep 은 증적을 찾아야 completed 로 닫고(`topic_evidence`),
    `close` 는 `--evidence` 를 강제한다. 증적 없는 topic done(Issue929 이전 sweep 이 남긴 거짓 완료 포함)은 승격 근거가 아니다.
    이슈 배분·구 기록(ident_kind 없음)·사후 기록은 종전대로 done 이면 충분하다 — 이슈 완료 대조가 독립 증거다.
    """
    if status != "done":
        return False
    pl = payload if isinstance(payload, dict) else _json_or_empty(payload)
    if pl.get("ident_kind") != "topic":
        return True
    res = result if isinstance(result, dict) else _json_or_empty(result)
    return bool(res.get("evidence"))


def topic_evidence(con: sqlite3.Connection, job: dict, since: int, closing=frozenset()):
    """topic 배분의 **산출 증적** — 판정 단일 지점 (prj3#Issue929 ①). 반환 `(evidence | None, 사유)`.
    `closing` = 이번 sweep 에서 이미 completed 로 판정된 배분 id(`detect_closures`) — ⓔ 가 아직 커밋 전(open)인 자식을 센다.

    왜 필요한가 (2026-10-04 실측 Issue823 ③): topic 배분은 대조할 이슈가 없어 «워커 퇴근 + 세션 done» 만으로
      completed 가 됐다. 워커가 «완료하지 못했다» 고 보고하고 퇴근해도 done 이었고(`fbotdisp-1791105699-e4ca5e1d`·
      `…8e2b6ddc`), 그 done 이 미룬 배분을 조기 승격했다(`…f95b5876`). 산출 deck-review.md 는 끝내 없었다.
    판정 (앞에서부터, 처음 걸리는 것):
      ⓐ 워커 보고의 **명시 status**(`defer --status`) 중 마지막이 done 이 아니면 미확인 — 워커 본인의 말이 가장 강하다
      ⓑ 배분이 산출을 선언했으면(`dispatch --expect PATH`) 전부 실재·배분 뒤 갱신이어야 한다 — 계약이라 회신·해시로 메우지 못한다
      ⓒ 명시 status=done → 증적(report)
      ⓓ 보고 본문의 커밋 해시가 대상 repo 에 있고 **커밋 시각 ≥ since** → 증적(commit). 배분 전 커밋은 선례 인용이다
      ⓔ 매니저 배분 — 하위 배분 중 증적 있는 done(또는 **이번 회차 completed** = `closing`)이 있으면 증적(children).
         자식이 남아 있으면 애초에 보류된다(Issue781). 자식이 같은 회차에 닫히면 DB 는 아직 open 이라 `closing` 이 그것을 센다
         반려가 풀리지 않은 하위가 하나라도 있으면 증적 아님(prj3#Issue1002 ②)
    ⚠️ 본문에 적힌 **경로**는 증적이 아니다 — 실측 «미완» 보고도 `.md.draft` 를 언급했다. 산출 경로는 `--expect` 로 선언한다.
    🔧 prj3#Issue1226 — topic 이 이슈를 맨 앞에서 지목하면(`Issue<N> 해결 …`) ⓒ·ⓓ 는 **귀속**도 본다: 보고 해시의 커밋 메시지가
      그 번호를 담거나(`_commit_names_issue`) 대상 repo 완료 섹션에 그 이슈가 있어야 한다. 다른 이슈의 done 보고로 닫히던 사고 대응.
      지목이 없는 topic·ⓑ(`--expect` 계약)는 종전 그대로. 이슈 배분(`--issue`)은 애초에 완료 섹션 대조라 대상 아님.
    ⚠️ `EVIDENCE_HASH_RE` 는 fbot id 의 hex 꼬리(`fbotreq-…-c59ad182`)도 잡는다 — repo 대조가 그것을 거른다.
    사유는 «git 조회 실패»(비repo·safe.directory·시간 초과)·«repo 에 없거나 배분 전 커밋»·«해시 없음» 을 가른다(검토 ⑤).
    """
    pl = job.get("payload") or {}
    reps = worker_reports(con, job, since)
    stated = [r for r in reps if r["status"] in _report_statuses()]
    last = stated[-1] if stated else None
    if last and last["status"] != "done":
        return None, f"워커 회신 status={last['status']} ({last['id']})"
    expect = [p for p in (pl.get("expect") or []) if isinstance(p, str) and p]
    if expect:
        missing = [p for p in expect if not _fresh_path(p, pl.get("cwd") or "", since)]
        if missing:
            return None, "선언 산출 부재·배분 뒤 갱신 없음: " + ", ".join(missing[:3])
        return {"kind": "expect", "paths": expect}, ""
    cwd = pl.get("cwd")
    hashes, seen = [], set()   # 최근 보고부터 — (해시, 보고 id)
    for r in reversed(reps):
        for h in EVIDENCE_HASH_RE.findall(r["body"]):
            if h.lower() in seen or len(hashes) >= HASH_PROBE_MAX:
                continue
            seen.add(h.lower())
            hashes.append((h, r["id"]))
    # prj3#Issue1226 — 이슈를 지목한 topic 은 증적(보고 status·해시)이 **그 이슈의 산출**이어야 한다. 종전 ⓒ 는 명시 status=done 만 보고
    #   닫았다(실측 `fbotdisp-1793376023-fd0ecbbc`: «<이슈> 해결» 배분이 다른 이슈 이야기의 done 보고로 closed). 귀속 확인 두 길:
    #   보고 해시의 커밋 메시지가 지목 이슈 번호를 담거나 · 대상 repo 장부에서 지목 이슈가 완료 섹션에 있다. 지목이 없으면 종전 그대로
    target = _topic_target_issue(pl.get("issue"))
    git_err, mismatch = None, []
    commit_hit = None
    if cwd and hashes and (target or not last):
        ok, git_err = _git_probe(cwd)
        if ok:
            for h, rid in hashes:
                ct, err = _commit_time(cwd, h)
                if err:
                    git_err = err   # 판정 불가 — «없다» 로 단정하지 않는다. 같은 원인이 반복될 것이라 더 묻지 않는다
                    break
                if ct is None or ct < since:
                    continue
                if target:
                    named, err = _commit_names_issue(cwd, h, target)
                    if err:
                        git_err = err
                        break
                    if not named:
                        mismatch.append(h[:8])   # 배분 뒤 커밋이나 다른 이슈의 산출이다
                        continue
                commit_hit = {"kind": "commit", "hash": h, "request_id": rid}
                break

    def _ledger_has_target():
        return bool(target) and issue_completed_in(cwd, f"Issue{target}") is True

    if last:
        if target and not commit_hit and not _ledger_has_target():
            return None, (f"워커 회신 status=done 이나 배분 이슈 Issue{target} 의 산출이 아니다 — 보고 해시가 그 이슈를 가리키지 않고"
                          f"{'(다른 이슈 해시 ' + ', '.join(mismatch[:3]) + ')' if mismatch else ' 해시 없음'}, 완료 섹션에도 없다")
        return {"kind": "report", "request_id": last["id"], **({"hash": commit_hit["hash"]} if commit_hit else {})}, ""
    if commit_hit:
        return commit_hit, ""
    if _is_nonexec(pl.get("role")):
        rows = con.execute(
            "SELECT id, status, payload, result FROM job WHERE kind = ?"
            " AND json_extract(payload, '$.parent_dispatch_id') = ?", (JOB_KIND, job["id"])).fetchall()
        # prj3#Issue1002 ② — 하위 종결은 completed 여야 하고(취소는 done_evidenced 에서 빠진다) 팀장이 반려한 채 재작업이
        #   끝나지 않은 하위가 있으면 children 증적이 아니다. 반려 판정은 fbot-state `rejected_unresolved` 한 곳
        rej = _state_required("반려 판정(rejected_unresolved)").rejected_unresolved
        tree = [r["id"] for r in rows]
        for r in rows:
            why = rej(con, r["id"], tree)
            if why:
                return None, f"하위 배분 {r['id']} 보고 반려 미해소({why}) — 재작업이 끝나야 children 증적"
        kids = [r["id"] for r in rows
                if r["id"] in closing or done_evidenced(r["status"], r["payload"], r["result"])]
        if kids:
            return {"kind": "children", "dispatches": kids[:10]}, ""
    if not reps:
        return None, "워커 보고 없음"
    if target and _ledger_has_target():
        return {"kind": "issue", "issue": f"Issue{target}"}, ""   # 해시는 못 맞췄어도 장부가 지목 이슈의 완료를 말한다
    if hashes:
        if mismatch and not git_err:
            return None, (f"보고의 커밋 해시 {', '.join(mismatch[:3])} 는 배분 이슈 Issue{target} 를 가리키지 않는다"
                          " — 다른 이슈의 산출이다")
        if not cwd:
            return None, "배분 cwd 없음 — 보고의 커밋 해시를 대조할 repo 를 모른다"
        if git_err:
            return None, f"커밋 대조 불가 — git 조회 실패({git_err})"
        return None, f"보고의 커밋 해시 {len(hashes)}개가 대상 repo 에 없거나 배분 전 커밋이다"
    return None, "보고에 증적 없음 — 명시 status·선언 산출·커밋 해시 없음(본문 경로는 증적 아님)"


def _dispatch_since(job: dict) -> int:
    """배분의 **증거 시작 시각** — 생성 · 마지막 재개(Issue815) · reopen(Issue929 ③, **topic 배분만**) 중 가장 늦은 것.

    reopen 은 `session_job_id` 를 `reopened_from` 으로 옮겨 claimed 집합에서 빠지게 한다. since 가 생성 시각 그대로면
    거짓 완료를 낸 바로 그 세션이 다시 증거가 돼 재종결됐다 — topic 배분은 reopen 이전의 세션·보고를 증거에서 뺀다.
    ⚠️ 이슈 배분에는 걸지 않는다(검토 ②) — 완료 섹션 대조가 독립 증거라 세션은 «워커가 퇴근했다» 는 것만 말한다.
      reopen 시각을 걸면 이슈가 이미 완료인 배분(reaped 뒤 reopen 실측 형태)이 새 세션 전까지 영구 open 이 된다.
      구 기록(ident_kind 없음)도 종전 그대로다(소급 판정 변경 없음 — 같은 세션으로 재종결될 수 있다).
    """
    pl = job.get("payload") or {}
    res = _json_or_empty(job.get("result")) if not isinstance(job.get("result"), dict) else job["result"]
    reopened = int(res.get("reopened_at") or 0) if pl.get("ident_kind") == "topic" else 0
    return max([job["created_at"], reopened, int((pl.get("host_reboot_prev") or {}).get("resumed_at") or 0)]   # prj3#Issue1349 — 재부팅 재배분 이후
               + [h.get("resumed_at") or 0 for h in pl.get("defer_history") or []])


def detect_closures(con: sqlite3.Connection, exclude=()) -> list:
    """미종결 배분 중 **워커 퇴근으로 닫을 후보** — `verdict` 로 completed·unconfirmed 를 가른다 (prj3#Issue929).

    completed = 종전 완료(이슈 배분은 완료 섹션 대조, topic 배분은 산출 증적 `topic_evidence`, 구 기록은 세션).
    unconfirmed = topic 배분인데 증적이 없다 — sweep 이 `blocked(unconfirmed)` 로 두고 defer 와 같은 상향 사슬의 매니저 인박스에 올린다.
    이미 `blocked(unconfirmed)` 인 배분은 재평가해 증적이 생겼을 때만 completed 로 낸다(여기서는 다시 내지 않는다 — 실패한 통지의 재시도는 sweep `unnotified_unconfirmed` 몫).
    `exclude` = 판정에서 뺄 배분 id — 명시 `cancel` 의 대상(취소 직전 sweep 이 그것을 먼저 닫지 않게, Issue929 ③).
      계보 구조(부모 보류·다음 배분 창)에는 남긴다 — 취소가 확정되기 전 부모를 먼저 닫지 않는다.
    prj3#Issue968 — 판정 불가 배분도 unconfirmed 로 낸다(침묵 잔류 금지): ② 워커 퇴근 + 배분 뒤 증거 세션 0 + 유예 경과
      ① 이슈가 완료 섹션에 있으나 완료 표기 누락(Issue944 — 판정 regex 는 그대로, 감지·통지만). 유예는 출근 유예(Issue814)를 재사용하며
      정책 판독은 회차당 1회다(키·파일 부재 시 기본값 폴백 — sweep 이 죽지 않게).
    """
    found = []
    try:
        grace_s = int(load_policy().get(CHECKIN_GRACE_KEY) or CHECKIN_GRACE_DEFAULT_MIN) * 60
    except Exception:
        grace_s = CHECKIN_GRACE_DEFAULT_MIN * 60
    # 🔴 배분↔세션 1:1 (prj3#Issue751_7) — «배분 이후 가장 최근 세션» 은 배분이 하나일 때만 맞다. 같은 봇에
    #   연속 배분 T1·T2 가 있으면 T2 의 세션 하나가 T1 까지 닫았다(Issue753 실측 fbotjob-1790552419).
    #   배분을 생성 순으로 돌며 ① 이미 다른 배분이 가져간 세션은 빼고 ② 같은 워커의 **다음 배분 생성 전까지**
    #   (그 배분의 창)에서 마지막 세션을 고른다 — 한 배분의 세션이 여럿이면(질문 재개) 종전대로 마지막.
    #   창이 비면(다음 배분이 생긴 뒤에 끝난 세션) 가장 이른 미사용 세션 — 겹친 배분이 영구 미종결로 남지 않게.
    #   남는 세션이 없으면 topic 배분은 닫지 않는다(증거 없음). 이슈 배분은 이슈 완료가 독립 증거라 공유를 허용한다.
    claimed = {
        r["sid"] for r in con.execute(
            "SELECT json_extract(result, '$.session_job_id') AS sid FROM job"
            " WHERE kind = ? AND result IS NOT NULL", (JOB_KIND,)).fetchall()
        if r["sid"]
    }
    active = sorted(active_dispatches(con), key=lambda j: (j["created_at"], j["id"]))
    # prj3#Issue929 — 미확인 배분이 물고 있는 세션은 그 배분 것이다. 다른 배분이 가져가 닫지 못하게 한다
    unconf_claim = {}
    uc = _unconfirmed()
    for j in active:
        jp = j["payload"] or {}
        if j["status"] == "blocked" and jp.get("blocked_by") == uc:
            sid = (jp.get(uc) or {}).get("session_job_id")
            if sid:
                unconf_claim[sid] = j["id"]
    # prj3#Issue781 — 자식이 남은 매니저 배분은 건너뛴다. 자식이 이번 회차에 닫히면 부모도 같은 회차에 닫히도록
    #   고정점까지 반복한다(사슬 깊이만큼 — 한 회차에 새로 잡히는 것이 없으면 끝).
    #   `handled` = 이번 sweep 에서 판정이 끝난 배분 · `closing` = 그중 completed — 부모 보류는 closing 만 푼다
    #   (미확인 자식은 `child_is_live` 인 blocked 로 남으므로 부모를 닫지 않는다).
    handled, closing = set(exclude), set()
    while True:
        holding = parents_with_live_children(active, closing)
        before = len(found)
        _detect_pass(con, active, claimed, holding, handled, closing, found, unconf_claim, grace_s)
        if len(found) == before:
            break
    return found


def _detect_pass(con, active, claimed, holding, handled, closing, found, unconf_claim,
                 grace_s=CHECKIN_GRACE_DEFAULT_MIN * 60):
    """`detect_closures` 의 한 회차 — 판정 본문(아래 주석은 그대로 계약이다).

    prj3#Issue968 — 판정 불가를 침묵 잔류시키지 않는다. 이 함수가 unconfirmed 판정의 단일 지점이다:
      ② 증거 세션 0(rows 0) + 유예 경과 · ① 이슈 배분이 완료 섹션에 있으나 표기 누락 → `verdict: unconfirmed`.
      ident_kind 없는 구 기록·사후 기록은 종전 판정 그대로(소급 추정 금지). 겹치면 ①(더 구체적) 사유.
    """
    def _unconf(job, pl, wid, row, why):
        uc = _unconfirmed()
        if row is not None:
            claimed.add(row["id"])
        handled.add(job["id"])
        if job["status"] == "blocked" and pl.get("blocked_by") == uc:
            return   # 이미 미확인 — 재방출 금지(멱등). 실패한 통지의 재시도는 sweep 몫(`unnotified_unconfirmed`)
        found.append({
            "verdict": uc, "job_id": job["id"], "from_status": job["status"],
            "issue": pl.get("issue"), "role": pl.get("role"), "owner": job.get("owner"),
            "worker_bot_id": wid, "session_job_id": row["id"] if row is not None else None,
            "completed_at": row["created_at"] if row is not None else None,
            "reason": why,
        })

    for i, job in enumerate(active):
        if job["id"] in handled:
            continue
        if job["status"] == "deferred":
            continue   # prj3#Issue686 — 보류는 완료 후보가 아니다. 재개(`resume`) 후 판정한다
        if job["id"] in holding:
            continue   # prj3#Issue781 — 매니저 배분은 자식 배분이 전부 끝난 뒤에야 완료다(팀장 퇴근 즉시 닫지 않는다)
        if job["status"] == "blocked" and (job["payload"] or {}).get("blocked_by") == "question":
            continue   # prj3#Issue749 — 질문하고 정상 종료한 몸체다. 답이 와서 재개·재기동된 뒤 판정한다
        wid = job["payload"].get("worker_bot_id")
        if not wid:
            continue
        bot = con.execute("SELECT state FROM bot WHERE bot_id = ?", (wid,)).fetchone()
        if bot is None or bot["state"] != "checkout":
            continue
        # prj3#Issue815 — resume 된 배분은 **마지막 재개 이후** 세션만 증거다. 보류 전·보류 중의 세션은 다른 일의 것이다
        #   (실측 `fbotdisp-1790627956-0cbc6cb0` — resume 12초 뒤 resume 전 세션으로 done → 집행 스폰이 그림자 행)
        # prj3#Issue929 ③ — reopen 된 배분은 **reopen 이후** 세션만 증거다(`_dispatch_since`)
        since = _dispatch_since(job)
        rows = con.execute(
            "SELECT id, created_at, payload FROM job"
            " WHERE kind = ? AND status = 'done' AND owner = ? AND created_at >= ?"
            " ORDER BY created_at, id",
            (SESSION_JOB_KIND, wid, since),
        ).fetchall()
        free = [r for r in rows if r["id"] not in claimed and unconf_claim.get(r["id"], job["id"]) == job["id"]]
        nxt = next((j["created_at"] for j in active[i + 1:]
                    if (j["payload"] or {}).get("worker_bot_id") == wid), None)
        in_win = [r for r in free if nxt is None or r["created_at"] < nxt]
        row = in_win[-1] if in_win else (free[0] if free else None)
        if row is None and rows and (job["payload"] or {}).get("ident_kind") == "issue":
            row = rows[-1]   # 이슈 배분 — 아래 이슈 완료 대조가 독립 증거다(한 세션이 이슈 둘을 끝낼 수 있다)
        if row is None:
            # prj3#Issue968 ② — 증거 세션 0: 배분 뒤 몸체가 뜨지 않은 채 워커만 퇴근. 유예(출근 유예 재사용)가 지나면 상향
            pl = job["payload"]
            kind = pl.get("ident_kind")
            if rows or kind not in ("topic", "issue") or time.time() - since < grace_s:
                continue
            if job["status"] != "open":
                continue   # 침묵하던 것은 open 뿐이다 — blocked(worker_died·quota·에스컬레이션)는 이미 드러났고 사유·재배분 명령을 덮지 않는다
            if pl.get("spawn_pending"):
                continue   # prj3#Issue904 기동 대기 — tick `spawn --pending` 은 open 만 띄운다. 막히면 watch `spawn_pending` 적체가 드러낸다
            if con.execute("SELECT 1 FROM job WHERE kind = ? AND owner = ? AND created_at >= ? LIMIT 1",
                           (SESSION_JOB_KIND, wid, since)).fetchone():
                continue   # 몸체는 떴다(done 아닌 세션 — 쿼터·API 오류 종료 등). watch quota·재시도 경로 몫(prj3#Issue743)
            # prj3#Issue1173 ⓑ — 몸체가 늦게 떴을 뿐이다: 배분 뒤 기동 단계(`launch-perm`)까지 갔으면 «미기동» 이 아니다.
            #   창 셸 준비 전 send-keys 로 launch 줄이 늦게 실행돼 정상 배분 7건이 유예 뒤 상향됐다. 진짜 미출근은 watch no_checkin 몫
            if _launched_since(con, wid, since):
                continue
            why = "증거 세션 없음 — 배분 뒤 몸체 미기동"
            if kind == "issue":
                canon = _canon_issue(pl.get("issue") or "")
                if issue_completed_in(pl.get("cwd"), canon) is True:
                    continue   # 이슈 완료가 독립 증거 — 종전대로
                if issue_done_unmarked(pl.get("cwd"), canon) is True:
                    why = "완료 섹션이나 완료 표기 누락 — Issue944"   # ① 우선(더 구체적)
            elif _is_req_bare(pl) and issue_completed_in(pl.get("cwd"), _req_ref(pl.get("issue"))) is True:
                continue   # prj3#Issue1173 ⓒ — Request.md 완료 소속이 독립 증거(이슈 배분의 완료 대조와 같은 자리)
            _unconf(job, pl, wid, None, why)
            continue
        # 🔴 배분 단위 확인 (prj3#Issue644 ⑥ — 2026-09-19 거짓 완료 실발생 대응)
        #   위 판정은 **세션 단위**다. 한 워커가 배분 3건을 물고 있으면 세션 done 기록
        #   하나가 셋 모두를 만족시켜 **끝나지 않은 배분까지 done 으로 닫힌다**.
        #   실측: 배분 639·640·636 이 같은 `fbotjob-…c5791a29` 로 일괄 completed 처리됐고
        #   실제 완료는 639 하나였다. 원장이 «했다» 고 답하니 사람이 사후에 발견해야 했다.
        #   그래서 이슈 배분은 **그 이슈가 실제로 완료 섹션에 있는지**를 따로 본다.
        #   ⚠️ 판정 불가(None)는 미완료로 보지 않는다 — 닫지도 않지만 오탐도 내지 않는다.
        #   🔧 prj3#Issue929 — topic 배분(`ident_kind == "topic"`)은 산출 증적(`topic_evidence`)을 본다. 종전엔 «대조할 대상이
        #   없다» 며 세션만으로 닫았고, 워커 «미완» 회신 뒤 퇴근도 completed 였다. 증적이 없으면 unconfirmed 로 낸다.
        #   ident_kind 가 없는 구 기록·사후 기록(`logged`)은 종전 판정 그대로다(소급 추정 금지).
        pl = job["payload"]
        evidence = None
        if pl.get("ident_kind") == "issue":
            # prj3#Issue761 — 구 기록은 맨 숫자(`727`)다. `727:` 헤더는 없으니 대조가 영원히 미완료였다
            canon = _canon_issue(pl.get("issue") or "")
            verdict = issue_completed_in(pl.get("cwd"), canon)
            if verdict is not True:
                # prj3#Issue968 ① — 완료 섹션에 있는데 표기 누락이면 영구 open 대신 상향(판정은 그대로, 통지만)
                if issue_done_unmarked(pl.get("cwd"), canon) is True:
                    _unconf(job, pl, wid, row, "완료 섹션이나 완료 표기 누락 — Issue944")
                continue
            evidence = {"kind": "issue", "issue": canon}
        elif pl.get("ident_kind") == "topic":
            evidence, why = topic_evidence(con, job, since, closing)
            if evidence is None and _is_req_ident(pl) and _req_ledger_ok(con, job, since):
                # prj3#Issue1173 ⓒ — Req 배분은 대상 repo Request.md 완료 소속이 독립 증거다(보고·해시 없이 닫혀도 장부가 말한다)
                canon = _req_ref(pl.get("issue"))   # prj3#Issue1284 — `Req42 처리 — …` 도 장부 키 Req42 로 대조
                if issue_completed_in(pl.get("cwd"), canon) is True:
                    evidence = {"kind": "issue", "issue": canon}
            if evidence is None:
                _unconf(job, pl, wid, row, why)   # 이미 미확인이면 증적이 올 때까지 둔다(멱등)
                continue
        claimed.add(row["id"])
        handled.add(job["id"])
        closing.add(job["id"])
        found.append({
            "verdict": "completed", "job_id": job["id"], "from_status": job["status"],
            "issue": job["payload"].get("issue"), "role": job["payload"].get("role"),
            "worker_bot_id": wid, "session_job_id": row["id"],
            "completed_at": row["created_at"], "evidence": evidence,
            "claude_tokens": session_token_usage(_json_or_empty(row["payload"])),
        })


# prj3#Issue781 — 매니저 배분을 살아 있게 하는 자식 술어. 스펙은 open·blocked·deferred(`logged` 는 사후 기록이라 제외 —
#   Issue815 그림자 행이 부모를 영구 미종결로 만들지 않게).
#   술어 본체는 fbot-org `child_class`(live·held) 단일 지점 — hub 보드가 같은 분류를 빌려 쓴다(Issue1023). sweep 동작은 live·held 모두 부모 보류 그대로.
def child_is_live(status) -> bool:
    return bool(_org_mod().child_class(status))


def ambiguous_parent_candidates(child: dict, dispatches: list) -> list:
    """모호 자식(`parent_ambiguous`)의 **후보 부모 배분 전부** — 판정 단일 지점 (prj3#Issue781 부수 · Issue827 재사용).

    배분자가 미종결 배분 2건+ 를 물고 있으면 fbot-state `dispatch_lineage` 는 부모를 고르지 않는다. 후보 = `dispatches` 중
    그 배분자(`child.owner`)를 워커로 둔 **매니저(nonexec) 배분** 가운데 자식보다 앞선 것(자기 자신 제외).
    계보가 확정된 자식(`parent_dispatch_id` 있음)이나 모호 표시가 없는 자식은 빈 목록 — 추정하지 않는다.
    레코드 모양은 `active_dispatches` 와 같다(`id`·`owner`·`payload`·`created_at`).
    호출처: `parents_with_live_children`(부모를 늦게 닫는 쪽) · `nodelegate_records`(후보 전부를 «위임» 으로 세는 쪽).
    """
    pl = child.get("payload") or {}
    if pl.get("parent_dispatch_id") or not pl.get("parent_ambiguous"):
        return []
    # 값싼 비교(id·워커·시각)를 먼저, 카탈로그 조회(`_is_nonexec`)는 마지막에 — 모두 AND 라 결과는 같고, 배분 수천 건 × 모호 자식에서
    #   조회가 47만 번 불리던 것이 status 50초+ 의 주범이었다(prj3#Issue1160)
    owner = child.get("owner")
    return [p for p in dispatches
            if p["id"] != child["id"]
            and (p.get("payload") or {}).get("worker_bot_id") == owner
            and p["created_at"] <= child["created_at"]
            and _is_nonexec((p.get("payload") or {}).get("role"))]


def parents_with_live_children(active: list, closing: set = frozenset()) -> set:
    """계보상 **미종결 자식(손자 포함)** 을 둔 매니저(nonexec) 배분의 id 집합 (prj3#Issue781).

    왜 필요한가 (2026-09-29 00:33~00:40 실측, 5분 안에 5건) — 팀장 몸체는 워커에 배분만 하고 턴을 끝낸다
    (defer·checkout). 종전 `detect_completions` 는 «워커 퇴근 + 세션 done» 만 보므로 팀장 배분이 **그 즉시**
    `completed` 로 닫혔다(`fbotdisp-1790609595-186bbebc` — 자식 `…e940fc63` open 인 채). 부모가 먼저 닫히면
    ① 총괄 동시 상한(actor)이 부모만 세어 실효 무력화 ② 부모 종결을 기다리는 상위 수합이 조기 착수 ③ 완료 통지 오판.
    매니저 배분의 «완료» 는 자식이 끝나고 결과가 상향된 뒤다 — 자식 전부 종결 후 **다음 sweep** 에서 닫힌다.

    판정: `payload.parent_dispatch_id` 로 부모→자식을 잇고, 매니저 배분마다 후손을 걸어 `child_is_live`(live·held) 인 것이 하나라도
    있으면 잡는다. 계보 기록은 fbot-state `dispatch_lineage` 단일 지점(Issue739) — 여기서는 읽기만 한다.
    구 레코드(계보 없음)는 자식으로 보이지 않으므로 종전 판정 그대로다(소급 추정 금지).
    ⚠️ 워커(비관리직) 배분은 대상이 아니다 — 워커는 배분하지 않으므로 자식이 있을 리 없고, 있어도 종전 판정.
    `closing` 은 **이번 sweep 에서 이미 완료로 잡힌** 배분 — 자식이 이번 회차에 닫히면 부모도 같은 회차에
    닫힌다(총괄 → 팀장 → 워커 사슬이 회차마다 한 층씩 닫히지 않게, `detect_completions` 가 고정점까지 반복).
    """
    kids = {}
    for j in active:
        pid = (j.get("payload") or {}).get("parent_dispatch_id")
        if pid and pid != j["id"]:
            kids.setdefault(pid, []).append(j)
    # 모호 자식 (Issue781 부수 — `parent_ambiguous`) — 배분자가 미종결 배분 2건+ 를 물고 있으면 계보 판정이 고르지 않는다
    #   (fbot-state `dispatch_lineage`). 실측 2026-09-29: 팀장 `fbot-lead-claude` 가 총괄 배분 2건을 동시에 물어 워커
    #   배분 5건이 전부 부모 없음이었다. 고르지 않은 자식은 **후보 전부**(그 배분자를 워커로 둔, 자식보다 앞선 매니저 배분)를
    #   붙잡는다 — 틀린 쪽으로 닫는 것보다 자식이 끝날 때까지 늦게 닫는 것이 안전하다. 원장에 부모를 적지는 않는다(추정 금지).
    for j in active:
        for p in ambiguous_parent_candidates(j, active):
            kids.setdefault(p["id"], []).append(j)
    out = set()
    for j in active:
        if not _is_nonexec((j.get("payload") or {}).get("role")):
            continue
        stack, seen = list(kids.get(j["id"], [])), set()
        while stack:
            k = stack.pop()
            if k["id"] in seen:
                continue
            seen.add(k["id"])
            if child_is_live(k["status"]) and k["id"] not in closing:
                out.add(j["id"])
                break
            stack.extend(kids.get(k["id"], []))
    return out


def last_session_end(con: sqlite3.Connection, wid: str, since: int):
    """워커의 `since` 이후 **마지막 세션 기록**과 그 종료 사유 (prj3#Issue743).

    판정은 하지 않는다 — 퇴근 훅이 `lib/session-end.py` 로 판정해 `fbot_session` 에 적은 것을
    읽기만 한다(판정 단일 지점). 쿼터로 죽은 세션은 `status='failed'` + `payload.end_reason='quota'`.
    구 기록(end_reason 없음)은 `None` 으로 돌려준다 — 모르는 것을 normal 로 지어내지 않는다.
    """
    row = con.execute(
        "SELECT id, status, payload, created_at FROM job"
        " WHERE kind = ? AND owner = ? AND created_at >= ?"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (SESSION_JOB_KIND, wid, since),
    ).fetchone()
    if row is None:
        return None
    pl = _json_or_empty(row["payload"])
    return {"session_job_id": row["id"], "status": row["status"], "at": row["created_at"],
            "end_reason": pl.get("end_reason"), "resets_at": pl.get("resets_at"),
            "limit_type": pl.get("limit_type"), "error": pl.get("error")}


_HUMAN_RESIDUE = re.compile(r"\[(사람|승인)\]")


def _human_residue(con: sqlite3.Connection, job: dict, since: int):
    """배분 `job` 워커의 **마지막** 상향 보고에 사람 몫 잔여 태그([사람]·[승인] — 남은 일 보고 규약 prj3#Issue1008)가 있나 (prj3#Issue1397).

    반환 `{id, tags}` 또는 None. 마지막 보고만 본다 — 앞 보고의 잔여를 뒤 보고가 해소했을 수 있다. `[세션]` 은 워커 자신의 몫이라 아니다."""
    reps = worker_reports(con, job, since)
    if not reps:
        return None
    tags = sorted({f"[{t}]" for t in _HUMAN_RESIDUE.findall(reps[-1]["body"])})
    return {"id": reps[-1]["id"], "tags": "·".join(tags)} if tags else None


def quota_since(job: dict) -> int:
    """쿼터 종료 판정의 세션 하한 — 배분 생성·몸체 기동·자동 재개 중 **가장 늦은** 시각 (prj3#Issue1013).

    세션 기록은 퇴근 때 적힌다. 재기동한 몸체가 아직 살아 있으면 «마지막 세션» 은 재기동 **전** 의 쿼터 세션이다 —
    하한 없이 읽으면 살아 있는 몸체를 낡은 기록으로 다시 막고, 자동 재개가 표시→재개를 무한 반복한다.
    """
    pl = job.get("payload") or {}
    qp = pl.get("quota_prev") or {}
    return max(int(job.get("created_at") or 0), int(pl.get("spawned_at") or 0), int(qp.get("resumed_at") or 0))


def _clean_session_between(con: sqlite3.Connection, wid, since: int, exclude_id: str) -> bool:
    """`since` 이후 `exclude_id` 가 아닌 워커 세션 중 `end_reason != quota` 가 있나 — 연속 쿼터 사망의 끊김 판정 (prj3#Issue1016 ②)."""
    if not wid or not since:
        return False
    for row in con.execute("SELECT payload FROM job WHERE kind = ? AND owner = ? AND created_at >= ? AND id != ?",
                           (SESSION_JOB_KIND, wid, since, exclude_id)):
        if _json_or_empty(row["payload"]).get("end_reason") != "quota":
            return True
    return False


def quota_mark(con: sqlite3.Connection, job: dict, end: dict, now: int):
    """open 배분 → `blocked` + `payload.quota` — 쿼터 종료 표시의 **단일 지점** (watch·sweep 공용, prj3#Issue1013).

    `quota.streak` = 같은 배분이 쿼터로 연달아 죽은 횟수(직전 자동 재개의 `quota_prev` 에서 이어 센다). 경보 대상(streak ≥
    QUOTA_STREAK_ALERT 이고 아직 안 알림)이면 `alerted_at` 을 같은 UPDATE 에 적는다 — 배분당 1회. 조건부 UPDATE(open 만)라
    경합·재실행에 멱등이다. 반환 `(quota, alert)` · 이미 다른 상태면 None.
    """
    prev = dict((job.get("payload") or {}).get("quota_prev") or {})
    if prev and _clean_session_between(con, end.get("worker") or (job.get("payload") or {}).get("worker_bot_id"),
                                       int(prev.get("resumed_at") or 0), end["session_job_id"]):
        prev = {}      # prj3#Issue1016 ② — 재개 뒤 쿼터 아닌 사유로 끝난 세션이 끼었다: 연속이 끊겼다(streak·경보 표지 리셋)
    streak = int(prev.get("streak") or 0) + 1
    quota = {"resets_at": end.get("resets_at"), "limit_type": end.get("limit_type"),
             "session_job_id": end["session_job_id"], "detected_at": now, "streak": streak}
    if prev.get("alerted_at"):
        quota["alerted_at"] = prev["alerted_at"]
    alert = streak >= QUOTA_STREAK_ALERT and not prev.get("alerted_at")
    if alert:
        quota["alerted_at"] = now
    cur = con.execute(
        "UPDATE job SET status = 'blocked', blocked_since = ?,"
        " payload = json_set(payload, '$.quota', json(?)) WHERE id = ? AND status = 'open'",
        (now, json.dumps(quota), job["id"]))
    return (quota, alert) if cur.rowcount == 1 else None


def quota_entry(job: dict, wid: str, quota: dict) -> dict:
    """mq 묶음 알림·반환용 요약 — 수동 재위임 명령(`respawn`)을 곁들인다(자동 재개 실패 때의 백스톱)."""
    pl = job["payload"]
    spawn = _spawn_commands(wid, pl.get("issue") or pl.get("topic") or "", pl.get("cwd") or "",
                            pl.get("prj"), role=pl.get("role"), disp_id=job["id"],
                            model=pl.get("model_override"), isolate=pl.get("isolate"))
    return {"job_id": job["id"], "issue": pl.get("issue") or pl.get("topic"), "worker_bot_id": wid, **quota,
            "respawn": spawn.get(spawn.get("run", "agent"))}


def mark_quota_dispatches(con: sqlite3.Connection, now: int, skip=(), dry_run: bool = False) -> list:
    """open 배분 중 워커 마지막 세션이 `end_reason=quota` 인 것을 blocked 로 표시 (prj3#Issue1013 ①).

    판정은 `last_session_end` 를 읽기만 한다(판정 단일 지점). 기동 대기(`spawn_pending`)·몸체 없는 배분은 대상 밖.
    재시도·에스컬레이션은 watch 몫 그대로 — 여기는 «쿼터로 죽었다» 는 사실만 원장에 적는다. 반환 = 표시한(dry-run 은 표시할) 항목
    `quota_entry` + `alert`(연속 사망 경보 대상).
    """
    out = []
    skip = set(skip)
    for job in [j for j in active_dispatches(con) if j["status"] == "open" and j["id"] not in skip]:
        wid = job["payload"].get("worker_bot_id")
        if not wid or job["payload"].get("spawn_pending"):
            continue
        end = last_session_end(con, wid, quota_since(job))
        if not end or end.get("end_reason") != "quota":
            continue
        if dry_run:
            out.append(dict(quota_entry(job, wid, {"resets_at": end.get("resets_at"), "limit_type": end.get("limit_type"),
                                                   "session_job_id": end["session_job_id"]}), alert=False))
            continue
        marked = quota_mark(con, job, end, now)
        if marked:
            _ev(con, wid, "blocked", f"{job['id']}: 쿼터 소진 종료 — 해소 {_hhmm(end.get('resets_at'))}"[:120], job["id"])
            out.append(dict(quota_entry(job, wid, marked[0]), alert=marked[1]))
    return out


def alert_quota_streak(entries: list) -> None:
    """연속 사망(streak ≥ QUOTA_STREAK_ALERT) 첫 관측만 mq 경보 — 자동 재개가 헛돌고 있다는 사람 판단 이벤트 (prj3#Issue1013 ③)."""
    for q in entries:
        if q.get("alert"):
            mq_alert(f"[fbot-lead] 쿼터 연속 사망 {q['streak']}회 — {q.get('issue') or '?'}({q['worker_bot_id']}) 배분 {q['job_id']}: "
                     f"자동 재개 뒤 다시 쿼터로 종료(한도 {q.get('limit_type') or '?'}, 해소 {_hhmm(q.get('resets_at'))}). "
                     f"한도 종류가 주간이거나 작업이 한도를 혼자 소진하는지 확인 필요")
            q["alert"] = False   # 발신 완료 표지 — 같은 항목을 호출자가 겹쳐 경보하지 않게


def resume_quota_blocked(now=None, dry_run: bool = False, batch=None, pol=None) -> dict:
    """리셋이 지난 쿼터 `blocked` 배분을 `open` + `spawn_pending` 으로 되돌린다 (prj3#Issue1013 ②④).

    기동은 호출자(`cmd_sweep`)가 `spawn_pending(only=…)` 로 잇는다 — 배치(wake)·동시 상한 판정은 `spawn_dispatch` 한 곳.
    관리직(팀장) 배분도 같은 경로다(④): 배분 role 이 lead 면 `_place_worker` 가 그 팀장을 wake 한다.
    ⚠️ 새 배분이 아니다 — 월 예산·수요측 가드(반복·배분자 시간당)를 다시 태우지 않는다(`resume`·승격과 같은 셈). 상한은 두 겹:
      회차당 `batch` 건(정책 `fbot_quota_resume_batch`)으로 나눠 다시 한도를 치지 않게 하고, 동시 상한은 `spawn_dispatch` 가
      `wait` 로 돌려 표지를 유지한다(다음 tick 의 `spawn --pending`).
    대상 = `payload.quota` 가 있는 blocked 중 `resets_at + 유예 ≤ now`(resets_at 미상이면 detected_at 기준). 리셋 시각 순.
    쿼터 기록은 `quota_prev`(+`resumed_at`)로 옮긴다 — 다음 사망의 streak 이 이어 세고, 세션 하한(`quota_since`)이 낡은 세션을 거른다.
    반환 `{resumed: [{job_id, issue, role, worker_bot_id, resets_at}], deferred_count}` (dry-run 은 재개 예정분, 원장 무변경).
    """
    pol = pol if pol is not None else load_policy()
    now = int(now if now is not None else time.time())
    grace = int(pol.get(QUOTA_RESUME_GRACE_KEY) or QUOTA_RESUME_GRACE_DEFAULT_MIN) * 60
    limit = int(batch or pol.get(QUOTA_RESUME_BATCH_KEY) or QUOTA_RESUME_BATCH_DEFAULT)
    streak_limit = int(pol.get(QUOTA_STREAK_LIMIT_KEY) or QUOTA_STREAK_LIMIT_DEFAULT)
    con = connect()
    try:
        ready = []
        halted = []
        for j in active_dispatches(con):
            q = (j["payload"] or {}).get("quota")
            if j["status"] != "blocked" or not isinstance(q, dict):
                continue
            if int(q.get("streak") or 0) > streak_limit:     # prj3#Issue1016 ① — 폭주 상한: 재개하지 않고 blocked 유지
                if not q.get("halt_alerted_at"):
                    halted.append((j, q))
                continue
            base = q.get("resets_at") or q.get("detected_at") or 0
            if int(base) + grace <= now:
                ready.append((int(base), j["created_at"], j))
        ready.sort(key=lambda x: (x[0], x[1]))
        picked = [x[2] for x in ready[:limit]]
        rows = [{"job_id": j["id"], "issue": j["payload"].get("issue"), "role": j["payload"].get("role"),
                 "worker_bot_id": j["payload"].get("worker_bot_id"),
                 "resets_at": (j["payload"].get("quota") or {}).get("resets_at")} for j in picked]
        rest = max(0, len(ready) - len(picked))
        if not dry_run:
            for j, q in halted:       # 사람 경보 — 배분당 1회(표지는 payload.quota.halt_alerted_at)
                cur = con.execute(
                    "UPDATE job SET payload = json_set(payload, '$.quota.halt_alerted_at', ?)"
                    " WHERE id = ? AND status = 'blocked' AND json_extract(payload, '$.quota.halt_alerted_at') IS NULL",
                    (now, j["id"]))
                if cur.rowcount == 1:
                    con.commit()
                    mq_alert(f"[fbot-lead] 쿼터 자동 재개 중지 — {j['payload'].get('issue') or '?'}({j['payload'].get('worker_bot_id')}) "
                             f"배분 {j['id']}: 연속 사망 {q.get('streak')}회가 상한 {streak_limit}회를 넘었다. blocked 유지 — "
                             f"원인(한도 종류·작업 크기) 확인 뒤 수동 재개 필요")
        if dry_run or not picked:
            return {"resumed": rows, "deferred_count": rest, "mode": "dry-run" if dry_run else "apply"}
        con.execute("BEGIN IMMEDIATE")
        applied = []
        for j, r in zip(picked, rows):
            pl = dict(j["payload"])
            pl["quota_prev"] = dict(pl.pop("quota"), resumed_at=now)
            for k in ("spawned_at", "spawn_placed_at", "spawn_attempts", "spawn_error", "spawn_gave_up"):
                pl.pop(k, None)       # 새 몸체로 다시 배치·기동 — 낡은 기동 기록이 spawn_pending 의 «이미 기동됨» 가드를 켜지 않게
            pl["spawn_pending"] = True
            _ev(con, BOT_ID, "resume", f"{j['id']}: 쿼터 리셋 뒤 자동 재개 (streak {pl['quota_prev'].get('streak')})"[:120], j["id"])
            cur = con.execute(
                "UPDATE job SET status = 'open', blocked_since = NULL, payload = ?"
                " WHERE id = ? AND status = 'blocked'", (json.dumps(pl, ensure_ascii=False), j["id"]))
            if cur.rowcount == 1:
                applied.append(r)
        con.execute("COMMIT")
    finally:
        con.close()
    return {"resumed": applied, "deferred_count": rest, "mode": "apply"}


def resume_host_reboot(now=None, dry_run: bool = False, batch=None, pol=None) -> dict:
    """호스트 비정상 재부팅으로 `blocked(host_reboot)` 가 된 배분을 `open` + `spawn_pending` 으로 **1회** 되돌린다 (prj3#Issue1349 ③).

    reap 이 부팅 시각 > 마지막 heartbeat 인 몸체를 lease 만료 대기 없이 `blocked(host_reboot)` 로 접는다(fbot-state `cmd_reap`).
    이 함수는 tick 의 sweep 이 부팅 직후 첫 회차에 부르는 자동 재배분이다 — 사람·팀장이 몸체 일괄 사망을 손으로 잇지 않는다.
    기동은 호출자(`cmd_sweep`)가 `spawn_pending(only=…)` 로 잇는다 — 배치(wake)·동시 상한·**미커밋 작업물 이어받기 지시**는
    `spawn_dispatch` 한 곳(`host_reboot_prev` 표지를 보고 resume 형태로 띄운다).
    ⚠️ 새 배분이 아니다 — 월 예산·수요측 가드를 다시 태우지 않는다(`resume_quota_blocked` 와 같은 셈). 회차당 `batch` 건(쿼터 재개 상한 공유).
    **1회성**: `payload.host_reboot` 를 `host_reboot_prev`(+`resumed_at`)로 옮기고 blocked 표지를 걷는다 — 같은 호출 재실행은 대상 없음.
    `worker_died`(부팅 증거 없는 사망) 건은 대상이 아니다 — 종전 경로(사람·팀장 판단). 반환 `{resumed: [{job_id, issue, role, worker_bot_id,
    boottime}], deferred_count, mode}` (dry-run 은 재개 예정분, 원장 무변경).
    """
    pol = pol if pol is not None else load_policy()
    now = int(now if now is not None else time.time())
    limit = int(batch or pol.get(QUOTA_RESUME_BATCH_KEY) or QUOTA_RESUME_BATCH_DEFAULT)
    con = connect()
    try:
        ready = []
        for j in active_dispatches(con):
            hr = (j["payload"] or {}).get("host_reboot")
            if j["status"] != "blocked" or (j["payload"] or {}).get("blocked_by") != "host_reboot" or not isinstance(hr, dict):
                continue
            ready.append((int(hr.get("at") or 0), j["created_at"], j))
        ready.sort(key=lambda x: (x[0], x[1]))
        picked = [x[2] for x in ready[:limit]]
        rows = [{"job_id": j["id"], "issue": j["payload"].get("issue"), "role": j["payload"].get("role"),
                 "worker_bot_id": j["payload"].get("worker_bot_id"),
                 "boottime": (j["payload"].get("host_reboot") or {}).get("boottime")} for j in picked]
        rest = max(0, len(ready) - len(picked))
        if dry_run or not picked:
            return {"resumed": rows, "deferred_count": rest, "mode": "dry-run" if dry_run else "apply"}
        con.execute("BEGIN IMMEDIATE")
        applied = []
        for j, r in zip(picked, rows):
            pl = dict(j["payload"])
            pl["host_reboot_prev"] = dict(pl.pop("host_reboot"), resumed_at=now)
            pl.pop("blocked_by", None)
            for k in ("spawned_at", "spawn_placed_at", "spawn_attempts", "spawn_error", "spawn_gave_up"):
                pl.pop(k, None)       # 새 몸체로 다시 배치·기동 — 낡은 기동 기록이 spawn_pending 의 «이미 기동됨» 가드를 켜지 않게
            pl["spawn_pending"] = True
            _ev(con, BOT_ID, "resume", f"{j['id']}: 호스트 재부팅 뒤 자동 재배분"[:120], j["id"])
            cur = con.execute(
                "UPDATE job SET status = 'open', blocked_since = NULL, payload = ?"
                " WHERE id = ? AND status = 'blocked'", (json.dumps(pl, ensure_ascii=False), j["id"]))
            if cur.rowcount == 1:
                applied.append(r)
        con.execute("COMMIT")
    finally:
        con.close()
    return {"resumed": applied, "deferred_count": rest, "mode": "apply"}


def _hhmm(epoch) -> str:
    return time.strftime("%H:%M", time.localtime(epoch)) if epoch else "미상"


def session_watermark(con: sqlite3.Connection) -> int:
    """세션 완료 통지 워터마크. 부재 시 **오늘 자정**으로 출발한다.

    왜 0 이 아닌가 — 0 이면 첫 실행에서 과거 전체(누적 세션 기록)를 한꺼번에 알린다.
    왜 '지금'이 아닌가 — 그러면 오늘 이미 끝난 작업을 영영 못 알린다. 자정이 그 사이다.
    """
    row = con.execute("SELECT value FROM kv WHERE ns = ? AND key = ?",
                      (NOTIFY_NS, NOTIFY_SESSION_KEY)).fetchone()
    if row is not None:
        try:
            return int(row["value"])
        except (TypeError, ValueError) as e:   # kv 값이 정수가 아니다 — 기본값으로 가되 오염 사실을 남긴다(prj3#Issue1188)
            _db().swallowed("lead.notify-session-kv", e)
    return int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")))


def detect_session_completions(con: sqlite3.Connection, watermark: int) -> list:
    """**배분에 매이지 않은** 봇 세션 완료를 골라낸다 (Issue438 ④).

    왜 필요한가 (2026-08-26 실측) — `detect_completions()` 는 `active_dispatches` 만 돈다.
    즉 lead 로 배분된 작업만 완료가 통지된다. 그런데 봇을 fpm-do 로 **직접 위임**하면
    배분 원장에 없으므로, 봇이 일을 끝내도 **아무도 알리지 않는다**. 나래의 prj61 검토가
    정확히 그랬고 사람이 폴링해서야 알았다 — Issue438 이 없애려던 상황 그 자체다.

    계약 ④ 는 "배분 완료·QA 판정 등 **상태 전이 시점**에 통지" 다. 판정의 기준은
    배분 원장이 아니라 **봇이 일을 마쳤는가** 여야 한다.

    중복 방지: 배분 완료는 job status 전이가 구조적 보장이 되지만, 세션 기록은 done 인 채로
    남으므로 워터마크로 막는다. 배분으로 이미 통지된 세션은 `session_job_id` 역참조로 뺀다.
    """
    rows = con.execute(
        "SELECT id, owner, created_at FROM job"
        " WHERE kind = ? AND status = 'done' AND created_at > ?"
        " ORDER BY created_at",
        (SESSION_JOB_KIND, watermark),
    ).fetchall()
    if not rows:
        return []
    claimed = {
        r["sid"] for r in con.execute(
            "SELECT json_extract(result, '$.session_job_id') AS sid FROM job"
            " WHERE kind = ? AND result IS NOT NULL", (JOB_KIND,)).fetchall()
        if r["sid"]
    }
    out = []
    for r in rows:
        if r["id"] in claimed:
            continue   # 배분 완료로 이미 통지된 세션 — 두 번 알리지 않는다
        bot = con.execute("SELECT title, current_task FROM bot WHERE bot_id = ?",
                          (r["owner"],)).fetchone()
        out.append({
            "session_job_id": r["id"], "bot_id": r["owner"],
            "title": (bot["title"] if bot else None) or r["owner"],
            "task": (bot["current_task"] if bot else None) or "",
            "completed_at": r["created_at"],
        })
    return out


def open_human_gates(con: sqlite3.Connection, dispatch_id: str) -> list:
    """선행 배분 계보에 걸린 **열린 사람 결정** 요청 id 목록 (prj3#Issue953 ①).

    왜 필요한가 (2026-10-05 prj5#Issue112): 선행 배분이 증적 있는 done 이어도 같은 계보에서 매니저가 «수락 + 사람 결정 대기»
      (`reply --needs-human`)로 답해 두었으면 그 결정이 닫히기 전에 미룬 배분을 열면 안 된다 — 결정이 요청 result 에만 남아
      원장 상태로는 안 이어졌고, 승격이 결정을 앞질렀다.
    계보 = 선행 `dispatch_id` + 후손(`payload.parent_dispatch_id` 로 이어진 하위 배분 전체). 게이트 = `fbot_request` 중
      status `open` · `result.needs_human` 이 있고 `corr_id`(또는 `dispatch_id`)가 계보에 속하는 것(fbot-inbox `reply`·`_raise_to_human`).
    ⚠️ 회신 result 로 보류를 **추론**하지 않는다 — done 회신은 단순 수령에도 쓰여 거짓 보류가 된다. 사람 결정 표지만 본다.
    """
    lineage = {dispatch_id}
    frontier = [dispatch_id]
    for _ in range(8):   # 상한 — 계보 깊이(체인 상한과 같은 자릿수) 안에서 끝난다
        if not frontier:
            break
        marks = ",".join("?" * len(frontier))
        nxt = [r[0] for r in con.execute(
            "SELECT id FROM job WHERE kind = ? AND json_extract(payload, '$.parent_dispatch_id') IN (" + marks + ")",
            (JOB_KIND, *frontier)).fetchall() if r[0] not in lineage]
        lineage.update(nxt)
        frontier = nxt
    marks = ",".join("?" * len(lineage))
    ids = tuple(sorted(lineage))
    return [r[0] for r in con.execute(
        "SELECT id FROM job WHERE kind = ? AND status = 'open'"
        " AND json_extract(result, '$.needs_human') IS NOT NULL"
        " AND (json_extract(payload, '$.corr_id') IN (" + marks + ") OR json_extract(payload, '$.dispatch_id') IN (" + marks + "))"
        " ORDER BY created_at, id", (REQUEST_KIND, *ids, *ids)).fetchall()]


def promote_deferred(con: sqlite3.Connection, dry_run: bool = False, extra_done=(), held_out=None) -> list:
    """미룬 배분 승격 — 선행 배분이 `done` 이 된 `deferred` 행을 `open` 으로 당긴다 (prj3#Issue861).

    왜 필요한가 (2026-10-02 실측): 총괄·팀장이 순차 배분으로 뒤로 미룬 일(`prj1#Issue588` 등)이 원장 어디에도 없어
      몸체가 끝나자 45분간 미배분이었다. sweep 은 원장만 본다 — 미룬 일을 `dispatch --deferred-until <job_id>` 로 적어 두면
      sweep 이 선행의 done 을 보고 이 함수로 당긴다. 몸체 생존에 기대지 않는 것이 핵심이다.
    ⚠️ 대상은 `payload.deferred_until_job` 이 있는 행뿐이다 — 수동 보류(`defer`)는 자동 재개하지 않는다(Issue686 계약).
    ⚠️ 선행이 원장에 없거나 `done` 이 아니면(취소·미종결) 열지 않는다 — 선행이 사라진 일을 조용히 시작하지 않는다.
      deferred 로 남아 보드에 보이고 사람·매니저가 `resume`/`cancel` 로 정한다.
    🔧 prj3#Issue929 ② — 선행의 done 은 **증적 있는 done**(`done_evidenced`)이어야 한다. topic 선행이 산출 없이 done 으로
      닫혀 미룬 ②가 «전제 불일치» 로 조기 승격됐다(2026-10-04 `…f95b5876`). 선행이 «완료 미확인»(blocked)이면 당연히 열지 않고,
      매니저가 `close --evidence` 로 확정하면 다음 sweep 이 당긴다.
    🔧 prj3#Issue953 ① — 선행 계보에 **열린 사람 결정**(`open_human_gates`)이 있으면 증적 있는 done 이어도 당기지 않는다.
      보류분은 `held_out`(호출측 리스트)에 `{job_id, until_job, held_by}` 로 싣고, 적용 모드면 `payload.promote_held_by` 에 남긴다 —
      결정 요청이 닫힌 뒤 다음 sweep 이 승격한다.
    ⚠️ 전역 동시 상한(`resume` 과 같은 셈)을 넘기면 남은 자리만큼만 당긴다 — 나머지는 다음 sweep.
    `extra_done` = 이번 sweep 에서 막 done 이 되는 선행 id(dry-run 에서 미리 보이게). 열린 행은 이 함수가 채용·기동하지 않는다 —
      `spawn_pending` 표지만 남기고, 몸체는 tick 의 `spawn --pending`(`spawn_pending`)이 세운다 (prj3#Issue904).
      sweep 은 무인 주기에 얹는 최소 부작용 단위라 프로세스 기동을 싣지 않는다.
    """
    rows = con.execute("SELECT * FROM job WHERE kind = ? AND status = 'deferred' ORDER BY created_at",
                       (JOB_KIND,)).fetchall()
    ready = []
    for r in rows:
        try:
            pl = json.loads(r["payload"]) if r["payload"] else {}
        except json.JSONDecodeError:
            continue
        pre = pl.get("deferred_until_job")
        if not pre:
            continue
        prow = con.execute("SELECT status, payload, result FROM job WHERE id = ?", (pre,)).fetchone()
        if (prow is not None and done_evidenced(prow["status"], prow["payload"], prow["result"])) or pre in extra_done:
            gates = open_human_gates(con, pre)
            if gates:
                if held_out is not None:
                    held_out.append({"job_id": r["id"], "issue": pl.get("issue"), "until_job": pre, "held_by": gates})
                if not dry_run and pl.get("promote_held_by") != gates:
                    pl["promote_held_by"] = gates
                    con.execute("UPDATE job SET payload = ? WHERE id = ? AND status = 'deferred'",
                                (json.dumps(pl, ensure_ascii=False), r["id"]))
                continue
            ready.append((r, pl, pre))
    if not ready:
        return []
    try:
        pol = load_policy()
        known = {x[0] for x in con.execute("SELECT bot_id FROM bot")}
        live = [j for j in active_dispatches(con) if j["status"] == "open"
                and (j.get("payload") or {}).get("worker_bot_id") in known]
        room = max(pol["fbot_dispatch_concurrent_limit"] - len(live), 0)
        ready = ready[:room]
    except Exception as _e:   # 정책 판독 실패가 승격을 막지 않는다 — 상한 없이 진행하되 드러낸다
        print(f"[fbot-lead] 미룬 배분 승격 상한 판독 실패(상한 없이 진행): {_e}", file=sys.stderr)
    out = [{"job_id": r["id"], "issue": pl.get("issue"), "role": pl.get("role"),
            "worker_bot_id": pl.get("worker_bot_id"), "until_job": pre} for r, pl, pre in ready]
    if dry_run or not ready:
        return out
    now = int(time.time())
    applied = []
    con.execute("BEGIN IMMEDIATE")
    for (r, pl, pre), o in zip(ready, out):
        hist = {k[len("deferred_"):]: pl.pop(k) for k in
                ("deferred_reason", "deferred_until", "deferred_by", "deferred_at") if k in pl}
        pl.pop("deferred_until_job", None)
        pl.pop("promote_held_by", None)            # prj3#Issue953 ① — 홀드 해제(결정 요청이 닫혔다)
        pl["spawn_pending"] = True                 # prj3#Issue904 — 몸체 기동 대기 표지(tick `spawn --pending` 이 걷는다)
        hist.update({"until_job": pre, "resumed_by": BOT_ID, "resumed_at": now})
        pl.setdefault("defer_history", []).append(hist)
        _ev(con, BOT_ID, "resume", f"{r['id']}: 선행 {pre} 완료 — 미룬 배분 승격"[:120], r["id"])
        cur = con.execute("UPDATE job SET status = 'open', payload = ? WHERE id = ? AND status = 'deferred'",
                          (json.dumps(pl, ensure_ascii=False), r["id"]))
        if cur.rowcount == 1:
            applied.append(o)
    con.execute("COMMIT")
    return applied


def run_sweep(dry_run: bool = False, exclude=()) -> dict:
    """완료 감지 → job status=done 갱신 → hub SSE. **완료는 mq 로 통지하지 않는다** (prj3#Issue750) — 예외는 사람 판단이
    필요한 이벤트인 «완료 미확인» 통지 포기 경보 1회뿐이다(prj3#Issue947, 아래).

    완료는 사람이 조치할 것이 없는 **로그**다. 종전(Issue438 ④)엔 묶음 1회 mq alert 를
    보냈으나, 묶음이 sweep 1회 안에서만 성립해 팬아웃 배분에서는 tick 마다 1건씩 쌓였다
    (2026-09-27 실측: mq 미종결 20건 중 17건). 진짜 [컨펌]·에스컬레이션이 그 사이에 묻힌다.
    완료의 자리는 원장 전이(이 함수) + fbot-map 타임라인 + daily 보고의 «완료» 절이다.
    mq 에는 사람 판단이 필요한 **이벤트**만 간다 — 적체 에스컬레이션·쿼터 차단(watch).
    반환 `message` 는 로그·디버그용으로 유지한다(`enqueued` 는 항상 None).

    🔧 prj3#Issue929 — **완료 미확인**(topic 배분·산출 증적 없음)은 done 이 아니라 `blocked(unconfirmed)` 로 두고
      defer 와 같은 상향 사슬의 매니저 인박스에 올린다(`_notify_unconfirmed` — 적재만, 기동 없음: sweep 은 무인 주기의 최소 부작용 단위다.
      퇴근 매니저는 tick 의 `wake-pending` 이 깨운다). 반환 `unconfirmed` 는 **이번 회차에 새로** 미확인이 된 것.
      통지 결과는 `payload.unconfirmed` 에 남긴다 — 성공 `notified_request_id`·`notified_to`·`notified_at`, 실패
      `notify_attempts`·`notify_error`. 성공 기록이 없는 미확인은 이후 sweep 이 다시 통지한다(`unconfirmed_renotify` — 배분당
      성공 1회. 종전엔 blocked 전이 뒤 통지가 실패하면 조건부 UPDATE 가 재진입을 막아 영구 누락이었다 — 검토 ③).
      `exclude` = 판정에서 뺄 배분 id(명시 `cancel` 대상 — `detect_closures`).
    🔧 prj3#Issue947 — 재통지는 **상한·지수 백오프**를 둔다(`unconfirmed_notify_state`). 받을 매니저가 영구히 없으면 종전엔
      sweep 마다 같은 실패를 되풀이했다. 실패 k번 뒤 다음 시도는 `backoff × 2^(k-1)` 뒤, 누적 실패가 상한(policy
      `fbot_unconfirmed_notify_limit`)에 닿으면 재통지를 멈추고 mq 경보 **묶음**(`_give_up_unconfirmed` — 표지
      `notify_gave_up_at`. 정상 배분당 1회, 경보 실패·표지 고착이면 백오프 뒤 재경보). 반환 `unconfirmed_gave_up` = 이번 회차에 포기·경보한 배분(dry-run 은 포기 예정분, 경보 없음 —
      표지만 남고 결과 기록이 없는 고착 행의 재경보 `notify_state: stale` · 경보 실패 뒤 백오프가 지난 재경보 `alert_retry` 포함).
      증적 재평가(`detect_closures`)는 이 표지와 무관하다 — 포기 뒤에도 회신·커밋이 오면 completed 로 닫힌다.
    """
    now = int(time.time())
    con = connect()
    try:
        closures = detect_closures(con, exclude=exclude)
        uc = _unconfirmed()
        done = [c for c in closures if c["verdict"] == "completed"]
        unconf = [c for c in closures if c["verdict"] == uc]
        npol = unconfirmed_notify_policy()   # prj3#Issue947 — (상한, 백오프 초) 회차당 1회 판독
        nskip = {c["job_id"] for c in closures} | set(exclude or ())
        renotify = unnotified_unconfirmed(con, skip=nskip, now=now, policy=npol)
        exhausted = unnotified_unconfirmed(con, skip=nskip, now=now, policy=npol, want=GIVE_UP_STATES)
        wm = session_watermark(con)
        # prj3#Issue750 — 이번 sweep 에서 배분을 닫는 세션은 «봇 작업 완료» 로 또 세지 않는다.
        #   detect_session_completions 의 claimed 역참조는 **이미 기록된** 배분 result 만 보므로,
        #   같은 회차에 닫히는 배분의 세션이 두 번 잡혔다(실문구 «배분 완료 1건 — (이슈) /
        #   봇 작업 완료 1건 — claude 팀장핀봇»). 미확인 배분의 세션도 그 배분 몫이다(Issue929).
        claimed_now = {c["session_job_id"] for c in closures}
        sessions = [x for x in detect_session_completions(con, wm)
                    if x["session_job_id"] not in claimed_now]
        if dry_run or not (done or unconf or sessions or renotify or exhausted):
            # prj3#Issue1013 ① — 쿼터로 죽은 open 배분 표시. 이 경로는 이번 회차에 닫을 배분이 없으니 skip 불필요
            quota_blocked = mark_quota_dispatches(con, now, dry_run=dry_run)
            alert_quota_streak(quota_blocked)
            # prj3#Issue861 — 선행이 close 등 sweep 밖에서 done 이 된 미룬 배분도 여기서 당긴다
            held = []
            resumed = promote_deferred(con, dry_run=dry_run, extra_done={c["job_id"] for c in done}, held_out=held)
            return {"detected": len(done), "completed": done,
                    "unconfirmed_detected": len(unconf), "unconfirmed": unconf,
                    "unconfirmed_renotify": renotify, "unconfirmed_gave_up": exhausted,
                    "sessions_detected": len(sessions), "sessions": sessions,
                    "resumed": resumed, "held": held, "quota_blocked": quota_blocked,
                    "watermark": wm, "enqueued": None,
                    "mode": "dry-run" if dry_run else "apply"}
        for c in done:   # prj3#Issue1270 — 팀장 수령 시 외부 엔진 상태 한 줄(비차단 표시)
            _o = outer_status(con, c)
            if _o:
                c["outer"] = _o
        con.execute("BEGIN IMMEDIATE")
        for c in done:
            _ev(con, c.get("worker_bot_id") or BOT_ID, "done", f"완료 판정: {(c.get('issue') or '')[:80]}", c.get("job_id") or "")   # prj3#Issue575
            con.execute(
                "UPDATE job SET status = 'done', blocked_since = NULL, result = ?"
                # prj3#Issue514 — `logged`(사후 기록분)도 완료로 닫는다. 종결 경로가 없어
                #   영구 잔류하던 것이 이 술어의 누락이었다.
                " WHERE id = ? AND status IN ('open','blocked','logged')",
                (json.dumps({"verdict": "completed", "detected_by": BOT_ID,
                             "session_job_id": c["session_job_id"],
                             "evidence": c.get("evidence"),               # prj3#Issue929 — 무엇이 완료를 보증했나
                             "claude_tokens": c.get("claude_tokens"),     # prj3#Issue699_2
                             **({"outer": c["outer"]} if c.get("outer") else {}),   # prj3#Issue1270
                             "from_status": c["from_status"], "swept_at": now},
                            ensure_ascii=False), c["job_id"]),
            )
        applied_unconf = []
        for c in unconf:
            # prj3#Issue929 — result 는 건드리지 않는다(종결이 아니다). 사유·세션은 payload 에 남긴다 — hub 보드는 blocked 를
            #   ⛔ 게이트로 그린다(교착·완료로 오분류 없음). 조건부 UPDATE 가 **지금 blocked(unconfirmed)** 인 행의 재전이를 막는다(멱등).
            #   검토 ④ — 술어는 status 와 함께 본다. blocked_by 만 보면 미확인 → close → reopen 으로 open 이 된 배분에 남은
            #   낡은 사유가 새 미확인 전이를 막아 open 인 채 통지도 없었다. 새 전이는 `payload.unconfirmed` 를 통째로 바꾼다(통지 기록 초기화)
            cur = con.execute(
                "UPDATE job SET status = 'blocked', blocked_since = ?,"
                " payload = json_set(payload, '$.blocked_by', ?, '$." + uc + "', json(?))"
                " WHERE id = ? AND status IN ('open','blocked','logged')"
                " AND NOT (status = 'blocked' AND COALESCE(json_extract(payload, '$.blocked_by'), '') = ?)",
                (now, uc,
                 json.dumps({"session_job_id": c["session_job_id"], "at": now, "reason": c.get("reason"),
                             "from_status": c["from_status"], "detected_by": BOT_ID}, ensure_ascii=False),
                 c["job_id"], uc))
            if cur.rowcount == 1:
                _ev(con, c.get("worker_bot_id") or BOT_ID, "blocked",
                    f"{c['job_id']}: 완료 미확인 — {c.get('reason') or ''}"[:120], c["job_id"])
                applied_unconf.append(c)
        unconf = applied_unconf
        release_loans(con, [c["job_id"] for c in done])   # prj3#Issue757 T13 — 작업 종결 시 차용 자동 해제
        # 워터마크는 같은 트랜잭션에서 전진시킨다 — 다음 sweep 이 같은 세션을 다시 세지 않는다.
        if sessions:
            newest = max(x["completed_at"] for x in sessions)
            con.execute(
                "INSERT INTO kv (ns, key, value, expires_at, updated_at, updated_by)"
                " VALUES (?,?,?,NULL,?,?)"
                " ON CONFLICT(ns, key) DO UPDATE SET"
                "   value = excluded.value, updated_at = excluded.updated_at",
                (NOTIFY_NS, NOTIFY_SESSION_KEY, str(newest), now, BOT_ID),
            )
        con.execute("COMMIT")
        # prj3#Issue1013 ① — 닫힌(완료·미확인) 배분은 제외하고 표시한다. 완료 증적이 쿼터 종료보다 우선
        quota_blocked = mark_quota_dispatches(con, now, skip={c["job_id"] for c in done} | {c["job_id"] for c in unconf})
        alert_quota_streak(quota_blocked)
        held = []
        resumed = promote_deferred(con, held_out=held)   # prj3#Issue861 — 이번 회차 done 을 반영한 뒤 미룬 배분 승격
        try:   # prj3#Issue1284 ③ — 닫힌 배분이 Req 의 마지막이었는데 Req 가 접수·처리중이면 이동 대기. 표시용이라 실패가 종결을 막지 않는다
            req_wait = _req_followups(con, done)
        except Exception as _e:
            _db().swallowed("lead.run_sweep.req_followups", _e)
            req_wait = []
    finally:
        con.close()

    # prj3#Issue773 ③ — 배분이 처리한 인박스 요청(`dispatch --request`)도 닫는다. 판정은 fbot-inbox `close_fulfilled`
    #   (연결 배분이 전부 끝났고 done 이 하나 이상일 때만). 실패해도 배분 종결은 되돌리지 않는다 — stderr 로 드러낸다
    if done:
        try:
            _inbox_mod().close_fulfilled([c.get("job_id") for c in done])
        except Exception as _e:
            print(f"[fbot-lead] 요청 종결 실패(배분 종결은 유지): {_e}", file=sys.stderr)
        _notify_requesters([c.get("job_id") for c in done])   # prj3#Issue989 — 최상위 배분의 의뢰 세션에 완료 통지
    # hub SSE 는 커밋 **후** — 보드가 빈 원장을 읽지 않게(notify_hub_event 계약). best-effort 다:
    #   완료의 정본은 방금 커밋한 원장 전이이고, SSE 가 빠져도 fbot-map 은 다음 로드에 읽는다.
    for c in done:
        _ev_notify(c.get("worker_bot_id") or BOT_ID, "done", c.get("job_id") or "")
    for c in unconf:
        c["notified"] = _notify_unconfirmed(c)
        _ev_notify(c.get("worker_bot_id") or BOT_ID, "blocked", c.get("job_id") or "")
    for c in renotify:
        c["notified"] = _notify_unconfirmed(c)
    _record_notices(unconf + renotify)
    # prj3#Issue947 — 기록 **뒤**에 본다: 이번 회차 실패로 상한에 닿은 배분도 같은 회차에 포기·경보한다(다음 sweep 까지 미루지 않는다)
    gave_up = _give_up_unconfirmed(npol[0], skip=set(exclude or ()), base_s=npol[1])
    parts = []
    if done:
        parts.append("배분 완료 {}건 — {}".format(len(done), " · ".join(
            f"{c['issue'] or '?'}({c['role'] or '?'}/{c['worker_bot_id']})"
            + ("[에스컬레이션 해소]" if c["from_status"] == "blocked" else "")
            + (f"[{c['outer']}]" if c.get("outer") else "")   # prj3#Issue1270
            for c in done)))
    if unconf:
        parts.append("완료 미확인 {}건 — {}".format(len(unconf), " · ".join(
            f"{c['issue'] or '?'}({c['role'] or '?'}/{c['worker_bot_id']})" for c in unconf)))
    if renotify:
        parts.append("완료 미확인 재통지 {}건 — {}".format(len(renotify), " · ".join(
            f"{c['job_id']}({'ok' if (c.get('notified') or {}).get('ok') else '실패'})" for c in renotify)))
    if gave_up:
        parts.append("완료 미확인 통지 포기 {}건 — {}".format(len(gave_up), " · ".join(
            f"{c['job_id']}({'경보 실패 — 백오프 뒤 재경보' if c.get('alert_error') else 'mq 경보'}"
            + {"stale": " · 표지 고착 재경보", "alert_retry": " · 경보 재시도"}.get(c.get("notify_state"), "") + ")"
            for c in gave_up)))
    if sessions:
        parts.append("봇 작업 완료 {}건 — {}".format(len(sessions), " · ".join(
            f"{x['title']}" + (f": {x['task'][:40]}" if x["task"] else "")
            for x in sessions)))
    if req_wait:   # prj3#Issue1284 ③
        parts.append("Req 완료 이동 대기 {}건 — {}".format(len(req_wait), " · ".join(
            f"{x['req']}(prj{x['prj']})" if x.get("prj") else x["req"] for x in req_wait)))
    if resumed:
        parts.append("미룬 배분 승격 {}건 — {}".format(len(resumed), " · ".join(
            f"{x['issue'] or '?'}({x['role'] or '?'}) ← {x['until_job']}" for x in resumed)))
    msg = "[fbot-lead] " + " / ".join(parts)
    return {"detected": len(done), "completed": done,
            "unconfirmed_detected": len(unconf), "unconfirmed": unconf, "unconfirmed_renotify": renotify,
            "unconfirmed_gave_up": gave_up,
            "sessions_detected": len(sessions), "sessions": sessions, "resumed": resumed, "held": held,
            "quota_blocked": quota_blocked,
            "watermark": wm, "enqueued": None, "message": msg, "mode": "apply"}


def unconfirmed_notify_policy(pol=None) -> tuple:
    """«완료 미확인» 재통지 `(상한 회수, 백오프 기준 초)` — 판독 단일 지점 (prj3#Issue947).

    `pol` 생략 시 `load_policy()`. 판독 실패는 sweep 을 멈추지 않는다 — 기본값으로 돌고 stderr 로 드러낸다
    (`promote_deferred` 상한 판독과 같은 축: 정책 파일 하나가 완료 판정 전체를 세우면 안 된다).
    """
    if pol is None:
        try:
            pol = load_policy()
        except Exception as e:
            print(f"[fbot-lead] 미확인 재통지 정책 판독 실패(기본값 {UNCONF_NOTIFY_LIMIT_DEFAULT}회·"
                  f"{UNCONF_NOTIFY_BACKOFF_DEFAULT_MIN}분으로 진행): {e}", file=sys.stderr)
            pol = {}
    limit = pol.get(UNCONF_NOTIFY_LIMIT_KEY) or UNCONF_NOTIFY_LIMIT_DEFAULT
    base = pol.get(UNCONF_NOTIFY_BACKOFF_KEY) or UNCONF_NOTIFY_BACKOFF_DEFAULT_MIN
    return int(limit), int(base) * 60


def unconfirmed_backoff_window(k: int, base_s: int) -> int:
    """실패 k(≥1)번 뒤 다음 시도까지(초) — `base_s × 2^(k-1) − base_s//2` (prj3#Issue947, 백오프 식 단일 지점).

    반 주기 여유를 뺀다(틱 지터: 30분 틱의 다음 회차 sweep 이 29분대에 와도 그 회차가 시도한다 — 여유가 없으면 창이 사실상
    한 주기씩 밀린다). 재통지(`notify_*`)와 경보 재시도(`notify_alert_*`)가 같은 식을 쓴다. ⚠️ SQL 짝은 `_give_up_unconfirmed`
    선점 술어(`? * (1 << (k - 1)) - ? / 2`) — 식을 바꾸면 함께 바꾼다."""
    return base_s * (2 ** (max(k, 1) - 1)) - base_s // 2


def unconfirmed_notify_state(u: dict, now: int, limit: int, base_s: int) -> str:
    """통지 성공 기록이 없는 미확인 배분의 재통지·경보 판정 (prj3#Issue947, 판정 단일 지점).

    `u` = 배분 `payload.unconfirmed`. 앞에서부터 처음 걸리는 것:
      ⓐ 포기 표지 `notify_gave_up_at` 이 있으면 통지는 끝났다(포기는 최종 — 상한을 올려도 되살리지 않는다). 남은 일은 경보:
         · 경보 기록 `notify_alert_id` 있음 → `gave_up` (빈 문자열도 기록이다 — helper stdout 이 빌 수 있다)
         · 마지막 선점의 경보가 실패로 기록됨(`notify_alert_failed_at` ≥ 표지) → 경보 재시도도 같은 지수 백오프
           (`unconfirmed_backoff_window(notify_alert_attempts)`) — 창 밖 `alert_retry`(재경보 대상) · 창 안 `alert_backoff`.
           helper 가 영구히 실패해도 sweep 마다 쓰기·호출이 되풀이되지 않는다
         · 결과 기록 없음 — 표지가 고착 창(`max(base_s, UNCONF_GIVEUP_STALE_MIN_S)`)보다 오래면 `stale`(선점 뒤 경보 전에 죽었거나
           결과 기록 쓰기가 실패한 행 — 재경보 대상), 창 안이면 경보가 진행 중일 수 있어 `gave_up`(이중 경보 방지)
      ⓑ 누적 실패 `notify_attempts` ≥ `limit` → `exhausted` (재통지 중단 · 포기·경보 대상 — `_give_up_unconfirmed`)
      ⓒ 실패 k(≥1)번 뒤 다음 시도는 마지막 시도(`notify_failed_at`, 없으면 전이 시각 `at`)로부터 `unconfirmed_backoff_window(k)` 뒤
         — sweep 주기의 1·2·4·8배(반 주기 여유). 창 안이면 `backoff`
      ⓓ 그 밖(시도 기록 없음 포함) → `due`
    재경보 대상(`GIVE_UP_STATES`) = `exhausted`·`stale`·`alert_retry`. ⚠️ `_give_up_unconfirmed` 선점 술어가 이 판정을 SQL 로 다시 본다 — 함께 바꾼다.
    시각 기준이 sweep 횟수가 아닌 이유: sweep 은 tick 말고도 매니저가 배분 뒤 손으로 돈다 — 횟수로 세면 수동 sweep 몇 번에 상한이 탄다.
    ⚠️ 통지에만 걸린다 — 증적 재평가(`detect_closures`)는 이 판정을 보지 않는다(포기 뒤에도 회신·커밋이 오면 completed).
    """
    g = u.get("notify_gave_up_at")
    if g is not None:
        if u.get("notify_alert_id") is not None:
            return "gave_up"
        g = int(g)
        fa = u.get("notify_alert_failed_at")
        if fa is not None and int(fa) >= g:
            ka = int(u.get("notify_alert_attempts") or 0)
            return "alert_retry" if now - int(fa) >= unconfirmed_backoff_window(ka, base_s) else "alert_backoff"
        return "stale" if now - g >= max(base_s, UNCONF_GIVEUP_STALE_MIN_S) else "gave_up"
    k = int(u.get("notify_attempts") or 0)
    if k >= limit:
        return "exhausted"
    if k <= 0:
        return "due"
    last = int(u.get("notify_failed_at") or u.get("at") or 0)
    return "due" if now - last >= unconfirmed_backoff_window(k, base_s) else "backoff"


def unnotified_unconfirmed(con: sqlite3.Connection, skip=(), now=None, policy=None, want=("due",)) -> list:
    """`blocked(unconfirmed)` 인데 통지 성공 기록(`payload.unconfirmed.notified_request_id`)이 없는 배분 — 재통지 대상 (검토 ③).

    워커 상태·세션과 무관하게 원장만 본다 — 재평가(`detect_closures`)는 워커가 퇴근 상태일 때만 돌아, 거기에 묶으면
    워커가 다른 일로 출근해 있는 동안 재통지가 밀린다. `skip` = 이번 회차 판정이 끝난 배분(completed·신규 미확인)·cancel 대상.
    🔧 prj3#Issue947 — `want` = 돌려줄 재통지 판정(`unconfirmed_notify_state`). 기본 `due`(지금 보낼 것) — 백오프 창 안·상한
      도달·포기분은 빠진다. `GIVE_UP_STATES`(`exhausted`·`stale`·`alert_retry`)면 포기·경보 대상. `policy` = `(상한, 백오프 초)`(생략 시 `unconfirmed_notify_policy()`).
    레코드 모양은 `detect_closures` 의 unconfirmed 와 같다(+ `renotify: True`·`notify_state`·`notify_error`)."""
    uc = _unconfirmed()
    now = int(time.time()) if now is None else now
    limit, base_s = policy if policy is not None else unconfirmed_notify_policy()
    out = []
    for r in con.execute(
            "SELECT id, owner, payload FROM job WHERE kind = ? AND status = 'blocked'"
            " AND json_extract(payload, '$.blocked_by') = ?"
            " AND json_extract(payload, '$." + uc + ".notified_request_id') IS NULL"
            " ORDER BY created_at, id", (JOB_KIND, uc)).fetchall():
        if r["id"] in skip:
            continue
        pl = _json_or_empty(r["payload"])
        u = pl.get(uc) or {}
        state = unconfirmed_notify_state(u, now, limit, base_s)
        if state not in want:
            continue
        out.append({"verdict": uc, "renotify": True, "job_id": r["id"], "from_status": "blocked",
                    "issue": pl.get("issue"), "role": pl.get("role"), "owner": r["owner"],
                    "worker_bot_id": pl.get("worker_bot_id"), "session_job_id": u.get("session_job_id"),
                    "reason": u.get("reason"), "attempts": int(u.get("notify_attempts") or 0),
                    "notify_state": state, "notify_error": u.get("notify_error"),
                    "alert_attempts": int(u.get("notify_alert_attempts") or 0)})
    return out


def _give_up_unconfirmed(limit: int, skip=(), base_s=None) -> list:
    """재통지 상한에 닿은 미확인 배분 — 재통지를 멈추고 mq 경보 **묶음 1회** (prj3#Issue947).

    받을 매니저가 영구히 없으면(배분자·부모가 대장에서 빠짐 — 퇴사·이름 변경) 인박스 통지는 끝내 성공하지 못한다. 사람에게
    한 번 드러내고(배분 id·통지 오류·미확인 사유·정리 명령) 그 배분의 통지는 끝낸다. 대상 = 판정 `GIVE_UP_STATES`. 순서:
      ① 표지 `payload.unconfirmed.notify_gave_up_at` 를 조건부 UPDATE 로 먼저 세운다(선점 — 값 = 이번 회차 시각, 결과 기록의 짝 키).
         동시 sweep(tick·수동)이 같은 배분을 두 번 올리지 않게. 후보 SELECT 는 트랜잭션 밖이라 술어가 판정 ⓐⓑ 를 SQL 로 **다시** 본다:
         · 새 포기 — 표지 없음 ∧ `notify_attempts` ≥ `limit` (그 사이 close → reopen → 새 전이가 끼면 집지 않는다)
         · 경보 재시도 — 경보 기록 없음 ∧ 마지막 선점의 실패 기록(`notify_alert_failed_at` ≥ 표지) ∧ 경보 백오프 경과
         · 고착 — 경보 기록 없음 ∧ 결과 기록 없음 ∧ 표지가 고착 창보다 오래됨(경보 진행 중인 다른 sweep 의 표지를 가로채지 않는다)
      ② 세운 것만 묶어 `mq_alert` 1회(Issue399 규약 — 건당이 아니라 묶음) → 성공은 `notify_alert_id` 기록
      ③ 경보가 실패하면(시간 초과 포함 — `MQ_ALERT_TIMEOUT_S`) **표지는 둔다**(포기는 최종 — 상한을 올려도 재통지로 돌아가지
         않는다) — `notify_alert_error`·`notify_alert_failed_at`·`notify_alert_attempts`(누적)를 남기고 stderr 1줄. 재경보는
         재통지와 같은 지수 백오프 뒤(`alert_retry`) — helper 가 영구히 실패해도 sweep 마다 되풀이하지 않는다(조용히 삼키지도 않는다)
    ①과 ② 사이에 죽거나 ②·③의 결과 기록이 실패하면 «표지 有·결과 기록 無» 가 남는다 — 판정이 고착 창 뒤 `stale` 로 다시 내고
    여기서 경보만 마저 낸다(침묵 방지 — 경보는 성공했는데 id 기록만 실패한 행은 한 번 더 올라갈 수 있다: 침묵보다 중복).
    표지는 `payload.unconfirmed` 안이라 새 미확인 전이(close → reopen → 재퇴근)가 통째로 바꿔 초기화한다.
    완료 판정과 무관하다 — `detect_closures` 는 이 표지를 보지 않는다. 반환 = 이번 회차에 포기·재경보한 배분(+ `alert`·`alert_error`).
    `base_s` = 백오프 기준 초(경보 백오프·고착 창 산정 — 생략 시 `unconfirmed_notify_policy()`)."""
    uc = _unconfirmed()
    base = "$." + uc
    now = int(time.time())
    if base_s is None:
        base_s = unconfirmed_notify_policy()[1]
    stale_s = max(base_s, UNCONF_GIVEUP_STALE_MIN_S)
    try:
        con = connect()
    except Exception as e:
        print(f"[fbot-lead] 미확인 통지 포기 판정 실패(연결): {e}", file=sys.stderr)
        return []

    def jx(k):
        return "json_extract(payload, '" + base + "." + k + "')"
    g, aid, afa = jx("notify_gave_up_at"), jx("notify_alert_id"), jx("notify_alert_failed_at")
    claimed = []
    try:
        cands = unnotified_unconfirmed(con, skip=skip, now=now, policy=(limit, base_s), want=GIVE_UP_STATES)
        if cands:
            con.execute("BEGIN IMMEDIATE")
            for c in cands:
                cur = con.execute(
                    "UPDATE job SET payload = json_set(payload, '" + base + ".notify_gave_up_at', ?)"
                    " WHERE id = ? AND kind = ? AND status = 'blocked' AND json_extract(payload, '$.blocked_by') = ?"
                    " AND " + jx("notified_request_id") + " IS NULL"
                    " AND ((" + g + " IS NULL AND COALESCE(" + jx("notify_attempts") + ", 0) >= ?)"
                    # 경보 재시도 — 백오프 식은 unconfirmed_backoff_window 의 SQL 짝(? * 2^(k-1) − ? / 2)
                    "   OR (" + g + " IS NOT NULL AND " + aid + " IS NULL AND COALESCE(" + afa + ", -1) >= " + g +
                    "       AND ? - " + afa + " >= ? * (1 << (max(COALESCE(" + jx("notify_alert_attempts") + ", 0), 1) - 1)) - ? / 2)"
                    "   OR (" + aid + " IS NULL AND " + g + " <= ? AND COALESCE(" + afa + ", -1) < " + g + "))",
                    (now, c["job_id"], JOB_KIND, uc, limit, now, base_s, base_s, now - stale_s))
                if cur.rowcount == 1:
                    claimed.append(c)
            con.execute("COMMIT")
    except Exception as e:
        _db().rollback(con, "lead.rollback#1")
        print(f"[fbot-lead] 미확인 통지 포기 표지 실패(다음 sweep 재시도): {e}", file=sys.stderr)
        return []
    finally:
        con.close()
    if not claimed:
        return []
    tag = {"stale": " [표지 고착 재경보 — 앞선 포기의 경보 결과 기록 없음]"}
    lines = [f"[fbot-lead] 완료 미확인 통지 포기 {len(claimed)}건 — 인박스 통지가 재통지 상한({limit}회)까지 실패해 재통지를 멈췄다"
             f"(받을 매니저 부재 등). 원장은 blocked(unconfirmed) 그대로 — 증적이 오면 sweep 이 completed 로 닫는다. 사람 판단 필요:"]
    for c in claimed:
        lines.append(f"· {c['job_id']} ({c.get('issue') or '?'} · {c.get('role') or '?'}/{c.get('worker_bot_id') or '?'},"
                     f" 배분자 {c.get('owner') or '?'}) — 통지 {c.get('attempts', '?')}회 실패: {c.get('notify_error') or '?'}"
                     f" · 미확인 사유: {c.get('reason') or '?'}"
                     + (f" [경보 재시도 — 앞선 경보 {c.get('alert_attempts') or '?'}회 실패]" if c.get("notify_state") == "alert_retry"
                        else tag.get(c.get("notify_state"), "")))
    lines.append(f"정리: python3 {HOOKS_GUIDE}/fbot-lead.py close --job-id <id> --evidence \"<커밋 해시·산출 경로>\""
                 " | cancel --job-id <id> --reason \"<사유>\" (다시 시킬 일이면 cancel 뒤 dispatch)")
    try:
        alert_id, err = mq_alert("\n".join(lines)), None
    except Exception as e:
        alert_id, err = None, f"{type(e).__name__}: {e}"
    try:
        con = connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            for c in claimed:
                guard = " WHERE id = ? AND kind = ? AND " + g + " = ?"   # 이번 선점의 표지가 그대로인 행만(그 사이 새 전이면 건드리지 않는다)
                if err is None:
                    con.execute("UPDATE job SET payload = json_set(payload, '" + base + ".notify_alert_id', ?)" + guard,
                                (alert_id, c["job_id"], JOB_KIND, now))
                else:
                    con.execute("UPDATE job SET payload = json_set(payload, '" + base + ".notify_alert_error', ?, '"
                                + base + ".notify_alert_failed_at', ?, '" + base + ".notify_alert_attempts',"
                                " COALESCE(" + jx("notify_alert_attempts") + ", 0) + 1)" + guard,
                                (err[:200], now, c["job_id"], JOB_KIND, now))
            con.execute("COMMIT")
        finally:
            con.close()
    except Exception as e:
        print(f"[fbot-lead] 미확인 통지 포기 결과 기록 실패(고착 창 뒤 sweep 이 다시 경보): {e}", file=sys.stderr)
    if err is not None:
        print(f"[fbot-lead] 미확인 통지 포기 경보 실패 — 표지는 두고 백오프 뒤 sweep 이 다시 경보: {err}", file=sys.stderr)
    for c in claimed:
        c.update({"gave_up_at": now, "alert": alert_id, "alert_error": err})
    return claimed


def _record_notices(items: list) -> None:
    """통지 결과를 배분 `payload.unconfirmed` 에 남긴다 — 재통지 판정(`unnotified_unconfirmed`)의 근거.
    지금도 blocked(unconfirmed) 인 행만 고친다(그 사이 close·cancel 된 배분은 건드리지 않는다). 실패는 stderr —
    통지 자체는 이미 일어났고, 기록이 빠지면 다음 sweep 이 한 번 더 보낼 뿐이다(같은 본문·corr 가 open 이고
    `SEND_DEDUP_WINDOW` 창 안이면 인박스 `send` 멱등이 흡수 — prj3#Issue892)."""
    if not items:
        return
    uc = _unconfirmed()
    base = "$." + uc
    now = int(time.time())
    try:
        con = connect()
    except Exception as e:
        print(f"[fbot-lead] 통지 기록 실패(연결): {e}", file=sys.stderr)
        return
    try:
        con.execute("BEGIN IMMEDIATE")
        for c in items:
            n = c.get("notified") or {}
            guard = " WHERE id = ? AND kind = ? AND status = 'blocked' AND json_extract(payload, '$.blocked_by') = ?"
            if n.get("ok"):
                con.execute("UPDATE job SET payload = json_set(payload, '" + base + ".notified_request_id', ?, '"
                            + base + ".notified_to', ?, '" + base + ".notified_route', ?, '" + base + ".notified_at', ?)"
                            + guard, (n.get("request_id"), n.get("to"), n.get("route"), now, c["job_id"], JOB_KIND, uc))
            else:
                con.execute("UPDATE job SET payload = json_set(payload, '" + base + ".notify_attempts',"
                            " COALESCE(json_extract(payload, '" + base + ".notify_attempts'), 0) + 1, '"
                            + base + ".notify_error', ?, '" + base + ".notify_failed_at', ?)" + guard,
                            (str(n.get("error") or "?")[:200], now, c["job_id"], JOB_KIND, uc))
        con.execute("COMMIT")
    except Exception as e:
        _db().rollback(con, "lead.rollback#2")
        print(f"[fbot-lead] 통지 기록 실패: {e}", file=sys.stderr)
    finally:
        con.close()


def _notify_unconfirmed(c: dict) -> dict:
    """«완료 미확인» 을 인박스에 올린다 (prj3#Issue929 ①) — 실패해도 원장 전이는 유지(stderr · `_record_notices` 가 남긴다).

    수신자 해소는 fbot-inbox `notify_unconfirmed` 단일 지점 — 워커 보고(`defer`)와 **같은 상향 사슬**(배분자 → 워커의 부모 →
    워커 팀의 팀장 → 총괄, 받을 수 없는 매니저는 건너뜀)이다. 여기서 수신자를 따로 고르면 defer 와 갈라진다(검토 ③).
    발신은 sweep(봇·세션 없음)이라 사람 지시로 읽히지 않는다. `spawn=False` — sweep 은 무인 주기라 몸체를 띄우지 않는다.
    퇴근 매니저는 tick `wake-pending` 이 깨우고, 30분 넘게 답이 없으면 `escalate` 가 mq 로 올린다.
    본문에 정리 명령 셋(close·cancel·재배분)을 싣는다.
    """
    jid, wid = c["job_id"], c.get("worker_bot_id") or "?"
    body = (f"[완료 미확인] 배분 {jid} ({c.get('issue') or '?'} · {c.get('role') or '?'}/{wid}) — 워커는 퇴근했으나 "
            f"산출 증적이 없다: {c.get('reason') or '?'}. 원장은 blocked(unconfirmed) 로 두었다(완료로 세지 않음).\n"
            f"- 산출을 확인했으면: python3 {HOOKS_GUIDE}/fbot-lead.py close --job-id {jid} --evidence \"<커밋 해시·산출 경로>\"\n"
            f"- 무의미해졌으면: python3 {HOOKS_GUIDE}/fbot-lead.py cancel --job-id {jid} --reason \"<사유>\"\n"
            f"- 다시 시킬 일이면: cancel 뒤 dispatch --topic … (산출을 --expect PATH 로 선언)\n"
            f"- 결정·확인을 기다리며 미룰 일이면: python3 {HOOKS_GUIDE}/fbot-lead.py defer --job-id {jid} --reason \"<사유>\" "
            f"(close 는 선행 완료로 오인돼 종속 배분을 승격시킨다)")
    extra = {"dispatch_id": jid, "worker_bot_id": wid, "session_job_id": c.get("session_job_id")}
    try:
        out = _inbox_mod().notify_unconfirmed(jid, body, extra)
    except Exception as e:
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if out.get("ok"):
        return {"ok": True, "to": out.get("to"), "route": out.get("route"), "request_id": out.get("id")}
    print(f"[fbot-lead] 완료 미확인 통지 실패({jid}): {out.get('error')} — 백오프 뒤 sweep 이 재시도"
          f"(상한 도달 시 mq 경보 — prj3#Issue947)", file=sys.stderr)
    return {"ok": False, "error": out.get("error"), "tried": out.get("tried") or []}


def cmd_session_end(args) -> int:
    """워커의 `--since` 이후 마지막 세션 종료 사유 조회 (prj3#Issue743 — fpm-do 감시용).

    fpm-do 는 워커 pane 이 죽었을 때 이것으로 «쿼터로 죽었나» 를 묻는다. 재판정은 없다 —
    퇴근 훅이 원장에 적은 것을 그대로 돌려준다. 세션 기록이 아직 없으면 `end: null`.
    """
    con = connect()
    try:
        end = last_session_end(con, args.worker, args.since)
    finally:
        con.close()
    emit({"ok": True, "action": "session-end", "worker": args.worker, "since": args.since, "end": end})
    return 0


RESUME_GRACE_SECS = 180      # 답 직후 재기동 몸체가 출근하기까지 «재기동 중» 으로 보는 상한(초) — 넘으면 미완료 종료로 판정한다


def worker_end_verdict(con: sqlite3.Connection, wid, since: int, job_id=None, now=None) -> dict:
    """격리 배분 워커의 «몸체가 끝났는데 완료 마커가 없을 때» 판정 **단일 지점** (prj3#Issue1279) — fpm-do 대기가 이 출력만 읽는다.

    fpm-do(저장소 밖)는 격리 worktree 의 완료 마커만 보고(prj3#Issue1263 ①) 워커 세션이 마커 없이 normal 종료한 것을 몰라 PM_DO_TIMEOUT 1800초를
    채웠다(워커가 착수 대신 질문으로 끝난 실측). 마커가 없는 경우의 갈래만 여기서 가른다 — 마커가 있으면 fpm-do 가 먼저 완료로 본다.

    verdict:
      · `running`        — 세션 기록이 아직 없거나(몸체 실행 중) 종료 뒤 새 몸체가 출근했다(재기동된 몸체가 일하는 중) → 계속 기다린다
      · `other`          — normal 이 아닌 종료(quota·api_error·interrupted·구 기록) — 쿼터는 fpm-do 기존 경로(rc 6), 나머지는 종전 대기
      · `waiting_answer` — normal 종료 + 이 워커·배분 앞으로 열린 요청(질문/defer, 팀장 답 미도착) → 답과 재기동을 기다린다
      · `resuming`       — 답이 방금 왔고(`resumed_at` ≥ 종료, 유예 안) 재기동 몸체 출근 전 → 기다린다
      · `unfinished`     — normal 종료 + 열린 요청 없음 + 재기동 징후 없음 → **미완료 종료**: 기다려도 마커는 오지 않는다 → fpm-do 가 즉시 rc≠0
    판정은 원장 읽기만 한다(재판정 없음 — 종료 사유는 퇴근 훅이 적은 것)."""
    now = int(now or time.time())
    if not wid:
        return {"verdict": "running", "reason": "worker 미지정 — 판정 재료 없음(종전 대기)"}
    end = last_session_end(con, wid, int(since or 0))
    if end is None:
        return {"verdict": "running", "reason": "세션 종료 기록 없음 — 몸체 실행 중"}
    if end.get("end_reason") != "normal":
        return {"verdict": "other", "end": end, "reason": f"종료 사유 {end.get('end_reason')!r} — normal 아님(종전 경로)"}
    end_at = int(end.get("at") or 0)
    ci = con.execute("SELECT MAX(created_at) FROM job WHERE kind = 'fbot_event' AND owner = ?"
                     " AND json_extract(payload, '$.type') = 'state:checkin'", (wid,)).fetchone()
    if int((ci[0] if ci else 0) or 0) > end_at:
        return {"verdict": "running", "end": end, "reason": "종료 뒤 새 몸체가 출근했다(재기동된 몸체 실행 중)"}
    reqs = []
    for r in con.execute("SELECT id, payload FROM job WHERE kind = 'fbot_request' AND status = 'open' AND result IS NULL"
                         " AND json_extract(payload, '$.from') = ? ORDER BY created_at", (wid,)):
        rp = _json_or_empty(r["payload"])
        if not job_id or job_id in (rp.get("dispatch"), rp.get("dispatch_id"), rp.get("corr_id")):
            reqs.append(r["id"])
    if reqs:
        return {"verdict": "waiting_answer", "end": end, "requests": reqs,
                "reason": f"워커가 질문/보고로 끝냈고 답 대기 중 — 팀장 답(reply)이 오면 같은 worktree 로 재기동된다: {', '.join(reqs)}"}
    resumed_at = 0
    if job_id:
        jr = con.execute("SELECT payload FROM job WHERE id = ? AND kind = 'fbot_dispatch'", (job_id,)).fetchone()
        resumed_at = int(_json_or_empty(jr["payload"] if jr else None).get("resumed_at") or 0)
    if resumed_at >= end_at and now - resumed_at < RESUME_GRACE_SECS:
        return {"verdict": "resuming", "end": end, "resumed_at": resumed_at,
                "reason": f"답이 도착해 재기동 중({now - resumed_at}s 전) — 새 몸체 출근 대기"}
    iso = f"iso-{job_id}" if job_id else "iso-<배분 id>"
    return {"verdict": "unfinished", "end": end,
            "reason": "워커 세션이 normal 로 끝났으나 완료 마커가 없고 열린 질문도 없다 — 기다려도 완료는 오지 않는다",
            "hint": (f"워커 {wid} 가 일을 끝내지 않고 종료했다. 확인: 격리 worktree({iso}) 의 변경·transcript → "
                     f"결과가 있으면 `fbot-lead.py isolation collect --job-id {job_id or '<배분 id>'}`, 없으면 `fbot-lead.py cancel`·재배분")}


def cmd_worker_end(args) -> int:
    """격리 배분 워커 종료 판정 조회 (prj3#Issue1279) — fpm-do 대기가 부른다. 원장 읽기 전용."""
    con = connect()
    try:
        v = worker_end_verdict(con, args.worker, args.since, args.job_id)
    finally:
        con.close()
    emit({"ok": True, "action": "worker-end", "worker": args.worker, "since": args.since, "job_id": args.job_id, **v})
    return 0


def cmd_sweep(args) -> int:
    """완료 감지 스윕 — 상태 전이 시점 통지의 진입점(tick worker 주기 편입)."""
    out = run_sweep(dry_run=args.dry_run)
    if not args.dry_run and out.get("resumed"):
        # prj3#Issue992 ② — 승격분은 tick 30분 주기를 기다리지 않고 이 호출이 이어 기동한다(공백 동안 몸체 없음 → 보드 오판).
        #   tick 의 `spawn --pending` 은 실패·대기분 백스톱으로 남는다. 판정·재시도 계약은 spawn_pending 한 곳
        ids = {r.get("job_id") for r in out["resumed"] if isinstance(r, dict) and r.get("job_id")}
        try:
            out["spawned_resumed"] = spawn_pending(only=ids) if ids else []
        except Exception as _e:  # noqa: BLE001 — 기동 실패가 sweep 결과를 막지 않는다(tick 백스톱)
            out["spawned_resumed"] = []
            print(f"[fbot-lead] 승격분 이어 기동 실패(tick 백스톱 대기): {_e}", file=sys.stderr)
    if out.get("mode") == "dry-run":
        try:   # 재개 예정분만 보여준다 — 원장 무변경
            out["quota_resume_targets"] = resume_quota_blocked(dry_run=True)["resumed"]
        except Exception as _e:  # noqa: BLE001
            print(f"[fbot-lead] 쿼터 재개 예정 조회 실패: {_e}", file=sys.stderr)
        try:
            out["host_reboot_resume_targets"] = resume_host_reboot(dry_run=True)["resumed"]
        except Exception as _e:  # noqa: BLE001
            print(f"[fbot-lead] 호스트 재부팅 재배분 예정 조회 실패: {_e}", file=sys.stderr)
    else:
        # prj3#Issue1013 ②④ — 리셋이 지난 쿼터 blocked 배분을 open 으로 되돌리고 이어 기동한다. 사람·팀장이 watch 를 돌리지 않아도
        #   tick 의 sweep 한 번으로 재개된다(쿼터는 감시자도 함께 죽인다). 실패는 sweep 결과를 막지 않는다 — 표지가 남아 tick `spawn --pending` 이 잇는다
        try:
            qr = resume_quota_blocked()
            out["quota_resumed"] = qr["resumed"]
            out["quota_resume_deferred"] = qr["deferred_count"]
            qids = {r["job_id"] for r in qr["resumed"]}
            out["quota_spawned"] = spawn_pending(only=qids) if qids else []
        except Exception as _e:  # noqa: BLE001
            out.setdefault("quota_resumed", [])
            print(f"[fbot-lead] 쿼터 재개 실패(tick 백스톱 대기): {_e}", file=sys.stderr)
        # prj3#Issue1349 ③ — 호스트 비정상 재부팅으로 blocked(host_reboot) 가 된 배분을 1회 open 으로 되돌리고 이어 기동한다.
        #   reap 이 부팅 시각 > heartbeat 로 분류한 직후 같은 tick 의 sweep 이다(부팅 직후 wake 1회) — 사람이 몸체 일괄 사망을 손으로 잇지 않는다
        try:
            hr = resume_host_reboot()
            out["host_reboot_resumed"] = hr["resumed"]
            out["host_reboot_deferred"] = hr["deferred_count"]
            hids = {r["job_id"] for r in hr["resumed"]}
            out["host_reboot_spawned"] = spawn_pending(only=hids) if hids else []
        except Exception as _e:  # noqa: BLE001
            out.setdefault("host_reboot_resumed", [])
            print(f"[fbot-lead] 호스트 재부팅 재배분 실패(tick `spawn --pending` 백스톱 대기): {_e}", file=sys.stderr)
    emit({"ok": True, "action": "sweep", **out})
    return 0


def _notify_requesters(job_ids, by_session=None):
    """done 이 된 배분 중 **최상위**(사람 세션이 직접 낸 것)를 그 의뢰 세션에 알린다 (prj3#Issue989).
    판정·전달은 fbot-inbox `notify_requester_done` 한 곳(질문 중계 Issue749 와 같은 마커·음성 경로). 실패해도 종결은 유지(stderr).
    prj7#Issue51 실측: 팀장 상향 보고를 lease 만료 뒤 자동 기동된 총괄 몸체가 받아 사람 세션은 완료를 몰랐다."""
    if not job_ids:
        return
    try:
        _inbox_mod().notify_requester_done(job_ids, by_session=by_session)
    except Exception as _e:
        print(f"[fbot-lead] 의뢰 세션 완료 통지 실패(배분 종결은 유지): {_e}", file=sys.stderr)


def _close_requests(applied, by):
    """수동 종결(close·cancel) 뒤 연결 인박스 요청 종결 — 판정은 fbot-inbox `close_fulfilled` 한 곳(prj3#Issue816).
    sweep 만 부르면 마지막 배분이 수동으로 닫힌 요청이 영구 open 이 된다. 실패해도 배분 종결은 유지(stderr)."""
    if not applied:
        return
    try:
        _inbox_mod().close_fulfilled([r["job_id"] for r in applied], by=by)
    except Exception as _e:
        print(f"[fbot-lead] 요청 종결 실패(배분 종결은 유지): {_e}", file=sys.stderr)


def cmd_cancel(args) -> int:
    """배분 취소 — 완료가 아니라 **무의미해진 배분의 명시 종결**이다.

    왜 필요한가 (2026-08-26 실측 — 총괄핀봇 처분건):
      `detect_completions()` 는 reap(lease 만료 강제 퇴근)된 워커를 완료로 보지 않는다.
      세션 done 기록이 없으니 보수적으로 남기는 것이 **옳다**(오판 금지 — 그 주석 참조).
      빠져 있던 것은 그 다음이다: 배분이 **다른 주체가 일을 끝내버려 무의미해진** 경우
      종결할 경로가 없어 `open`/`blocked` 로 영구 잔류한다. `open` 은 동시 상한(WIP)을
      포화시켜 **신규 배분을 전면 차단**한다 — 실측에서 3/3 포화로 조직이 멈춰 있었다.
      경로가 없으니 총괄핀봇이 registry.db 를 직접 UPDATE 했다. 그 우회를 없애는 것이 본 명령이다.

    ⚠️ 완료(`sweep`)와 취소(`cancel`)는 **다른 사건**이다. 취소는 워커가 일을 했다고 주장하지
      않으며, status 를 `done` 이 아니라 `cancelled` 로 둔다 — `done` 에 섞으면 `/fbot` 의
      "오늘 완료 N건" 집계가 오염된다(취소가 성과로 잡힌다).
    ⚠️ `--reason` 필수 — 근거 없는 원장 정리를 금지한다. 누가·왜 지웠는지 남지 않는 취소는
      나중에 "이 배분은 왜 사라졌나" 를 되짚을 수 없다.
    ⚠️ mq 통지 없음 — 취소는 사람·총괄이 **알고서 명시 호출**하는 사건이라 되알림이 노이즈다
      (sweep 의 통지는 무인 주기가 발견한 사건이라 성격이 다르다).

    🔧 prj3#Issue819 — **취소 전 sweep 1회.** hub fbot-map 「⏳ 원클릭 회수」가 완료-미수령 4건(Issue.md ✅+해시)과
      진행 중 1건을 `cancelled_obsolete` 로 굳혔다(2026-09-29 07:07 실측). cancelled 는 terminal 이라 완료 hash 가
      취소 행으로 남았다. 이제 sweep 이 완료로 판정한 건은 done 으로 먼저 빠지고 `swept` 로 보고된다(오류 아님).
      **회수 모드**(`--reclaim` 또는 `RECLAIM_CALLERS` 주체)는 남은 건을 한 번 더 가른다(`_reclaim_action`) —
      이슈 완료면 done(completed_external) · 이슈 미완료+워커 퇴근이면 `blocked(worker_died)`(재배분 경로 —
      reap 사망 처리 계획과 같은 상태) · 그 밖·두 번째 회수는 종전대로 취소. 명시 취소(회수 아님)는 판정을 바꾸지 않는다.
    🔧 prj3#Issue929 ③ — 명시 취소(회수 아님)는 취소 대상 **topic 배분**을 그 sweep 에서 **뺀다**(`run_sweep(exclude=…)`) — 대상은 cancelled 다.
      이슈 배분은 종전대로(완료 섹션 대조가 독립 증거 — 끝났으면 done 으로 먼저 빠진다).
      «완료 미확인»(`blocked(unconfirmed)`) 배분도 이 경로로 정리한다.
    """
    reclaim = bool(getattr(args, "reclaim", False)) or args.by in RECLAIM_CALLERS

    def _hit(j_id, issue, payload=None):
        return bool((args.job_id and j_id == args.job_id)
                    or _hit_issue(payload if payload is not None else {"issue": issue}, args.issue))

    # prj3#Issue929 ③ — **명시 취소**의 대상은 취소 직전 sweep 에서 뺀다. 종전엔 그 sweep 이 대상을 먼저 completed 로
    #   닫아 «취소» 가 «완료» 로 바뀌었다(취소가 성과로 집계되고 미룬 배분이 승격). 취소는 주체가 알고서 내린 판단이다.
    #   회수 모드는 종전대로 포함한다 — 원장만 안 닫힌 완료-미수령을 치우는 클릭이라 완료가 먼저다(prj3#Issue819 H1).
    #   제외는 **topic 배분만** — 이슈 배분은 완료 섹션 대조가 독립 증거라 종전대로 직전 sweep 이 완료를 먼저 닫는다
    #   (끝난 이슈 작업이 «취소» 로 굳고 그 선행의 미룬 배분이 막히지 않게).
    exclude = ()
    if not reclaim:
        _c = connect()
        try:
            exclude = tuple(j["id"] for j in active_dispatches(_c)
                            if j["payload"].get("ident_kind") == "topic" and _hit(j["id"], j["payload"].get("issue"), j["payload"]))
        finally:
            _c.close()
    sw = run_sweep(dry_run=args.dry_run, exclude=exclude)
    swept = [{"job_id": c["job_id"], "issue": c.get("issue"), "worker_bot_id": c.get("worker_bot_id"),
              "session_job_id": c.get("session_job_id")}
             for c in sw.get("completed") or [] if _hit(c["job_id"], c.get("issue"))]
    swept_ids = {c["job_id"] for c in swept}
    con = connect()
    try:
        targets = [j for j in active_dispatches(con)
                   if _hit(j["id"], j["payload"].get("issue"), j["payload"]) and j["id"] not in swept_ids]
        if not targets and not swept:
            key = args.job_id or args.issue
            # Reject 는 **수요측 가드 판정 번호** 전용이다(①~⑤) — 취소 대상 부재는 그 축이 아니다.
            raise FbotError(f"취소 대상 없음: {key} — 미종결(open/blocked/logged/deferred) 배분이 아니다")
        rows = [{"job_id": j["id"], "issue": j["payload"].get("issue"),
                 "role": j["payload"].get("role"), "worker_bot_id": j["payload"].get("worker_bot_id"),
                 "from_status": j["status"],
                 "action": _reclaim_action(con, j) if reclaim else "cancel", "_job": j} for j in targets]
        if args.dry_run:
            emit({"ok": True, "action": "cancel", "mode": "dry-run", "reclaim": reclaim, "swept": swept,
                  "count": len(rows), "targets": [{k: v for k, v in r.items() if k != "_job"} for r in rows]})
            return 0
        now = int(time.time())
        # BEGIN IMMEDIATE — 판정과 쓰기 사이에 sweep 이 같은 건을 done 으로 옮겼을 수 있다.
        con.execute("BEGIN IMMEDIATE")
        applied, blocked, closed = [], [], []
        for r in rows:
            j, act = r.pop("_job"), r["action"]
            if act == "worker_died":
                _ev(con, args.by or BOT_ID, "blocked", f"{r['job_id']}: worker_died — {args.reason or ''}"[:120], r["job_id"])
                cur = con.execute(
                    "UPDATE job SET status = 'blocked', blocked_since = ?,"
                    " payload = json_set(payload, '$.blocked_by', 'worker_died', '$.worker_died', json(?))"
                    " WHERE id = ? AND status = ?",
                    (now, json.dumps({"by": args.by, "reason": args.reason, "at": now,
                                      "from_status": r["from_status"]}, ensure_ascii=False),
                     r["job_id"], r["from_status"]))
                if cur.rowcount == 1:
                    pl = j["payload"]
                    spawn = _spawn_commands(r["worker_bot_id"], pl.get("issue") or "", pl.get("cwd") or "",
                                            pl.get("prj"), role=pl.get("role"), disp_id=r["job_id"],
                                            model=pl.get("model_override"), isolate=pl.get("isolate"))
                    blocked.append({**r, "respawn": spawn.get(spawn.get("run", "agent"))})
                continue
            if act == "done_external":
                _ev(con, args.by or BOT_ID, "close", f"{r['job_id']}: 회수 전 이슈 완료 확인"[:120], r["job_id"])
                cur = con.execute(
                    "UPDATE job SET status = 'done', blocked_since = NULL, result = ? WHERE id = ? AND status = ?",
                    (json.dumps({"verdict": "completed_external",
                                 "evidence": f"{_canon_issue(r['issue'] or '')} 완료 섹션({_ledger_file(_canon_issue(r['issue'] or ''))})",
                                 "reason": args.reason, "detected_by": "reclaim:%s" % args.by,
                                 "from_status": r["from_status"], "closed_at": now}, ensure_ascii=False),
                     r["job_id"], r["from_status"]))
                if cur.rowcount == 1:
                    closed.append(r)
                continue
            _ev(con, args.by or BOT_ID, "cancel", f"{r['job_id']}: {args.reason or ''}"[:120], r["job_id"])   # prj3#Issue575
            cur = con.execute(
                "UPDATE job SET status = 'cancelled', result = ? WHERE id = ? AND status = ?",
                (json.dumps({"verdict": args.verdict, "reason": args.reason,
                             "cancelled_by": args.by, "from_status": r["from_status"],
                             "cancelled_at": now}, ensure_ascii=False),
                 r["job_id"], r["from_status"]),
            )
            if cur.rowcount == 1:
                applied.append(r)
        release_loans(con, [r["job_id"] for r in closed])
        con.execute("COMMIT")
    finally:
        con.close()
    _close_requests(applied + closed, "cancel")
    live = _notify_live_workers(applied, args.reason, args.by)
    skipped = [r for r in rows if r not in applied and r not in closed
               and r["job_id"] not in {b["job_id"] for b in blocked}]
    emit({"ok": True, "action": "cancel", "mode": "apply", "verdict": args.verdict, "reclaim": reclaim,
          "swept": swept, "closed": closed, "blocked": blocked,
          "cancelled": applied, "skipped_raced": skipped, "count": len(applied), "live_worker": live})
    return 0


def _notify_live_workers(applied, reason, by) -> list:
    """취소된 배분의 **살아 있는 워커 몸체**를 찾아 알리고 호출자에게 돌려준다 (prj3#Issue1224).

    실측 2026-10-31: 취소 응답만 본 팀장이 «산출물 없음» 을 총괄에 보고했는데, 이미 돌던 워커가 작업을 마쳐 커밋했다.
    생존 판정은 fbot-state `body_liveness` 단일 지점(`alive` 만 — 모르는 것을 산 것으로 지어내지 않는다). 살아 있으면 워커 앞에
    취소 통지를 적재한다(`notify_worker_cancelled` — 몸체는 **강제 종료하지 않는다**, 파괴 동작). 통지 실패는 취소를 되돌리지 않고
    항목의 `notice_error` 로 드러낸다. 퇴근·사망·판정 불가 워커는 빈 결과."""
    out = []
    todo = [r for r in applied if r.get("worker_bot_id")]
    if not todo:
        return out
    con = connect()
    try:
        for r in todo:
            wid = r["worker_bot_id"]
            bot = con.execute("SELECT * FROM bot WHERE bot_id = ?", (wid,)).fetchone()
            if bot is None:
                continue
            try:
                verdict, why = _state_required("몸체 생존 판정(body_liveness)").body_liveness(bot, int(time.time()))
            except FbotError as e:
                _db().swallowed("lead.cancel.body_liveness", e)
                continue
            if verdict != "alive":
                continue
            try:
                sid = bot["session_id"]
            except (IndexError, KeyError):
                sid = None
            item = {"job_id": r["job_id"], "bot_id": wid, "session": sid, "liveness": why}
            try:
                n = _inbox_mod().notify_worker_cancelled(r["job_id"], wid, reason or "", by or "")
            except Exception as e:                       # 통지 실패가 이미 커밋된 취소를 막지 않는다
                n = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            if n.get("ok"):
                item["notice_id"] = n.get("id")
            else:
                item["notice_error"] = n.get("error")
                print(f"[fbot-lead] 취소 통지 실패({r['job_id']} → {wid}): {n.get('error')}", file=sys.stderr)
            out.append(item)
    finally:
        con.close()
    return out


# prj3#Issue819 — `cancel` 을 **회수**로 읽는 주체. hub fbot-map 원클릭은 «원장만 안 닫힌 것» 을 치우려는
#   클릭이지 «이 일은 무의미해졌다» 는 판단이 아니다. CLI 는 `--reclaim` 으로 같은 판정을 탄다.
RECLAIM_CALLERS = ("hub-fbot-map",)


def _reclaim_action(con, job) -> str:
    """회수 대상 배분의 처분 — `done_external` · `worker_died` · `cancel` (prj3#Issue819).

    이슈 배분만 가른다(topic 은 대조할 증거가 없어 종전 취소). 이슈 판정 불가(None)도 취소 — 모르는 것을
    완료·사망으로 지어내지 않는다. 이미 `blocked(worker_died)` 인 건의 재회수는 사람의 두 번째 판단이라 취소다.
    """
    pl = job["payload"] or {}
    if pl.get("blocked_by") == "worker_died" or pl.get("ident_kind") != "issue":
        return "cancel"
    verdict = issue_completed_in(pl.get("cwd"), _canon_issue(pl.get("issue") or ""))
    if verdict is True:
        return "done_external"
    wid = pl.get("worker_bot_id")
    bot = con.execute("SELECT state FROM bot WHERE bot_id = ?", (wid,)).fetchone() if wid else None
    if verdict is False and bot is not None and bot["state"] == "checkout":
        return "worker_died"
    return "cancel"


# prj3#Issue819 — cancelled 되살림의 증적은 **커밋 해시**다(16진 7~40자, 숫자만은 시각값과 섞여 제외).
EVIDENCE_HASH_RE = re.compile(r"(?<![0-9a-z])(?=[0-9]*[a-f])[0-9a-f]{7,40}(?![0-9a-z])", re.I)


# reopen 이 되살리는 종결 status (prj3#Issue693_1). `cancelled`·`deferred` 는 판단이라 제외 —
#   단 `cancelled` 는 커밋 해시 증적(`--evidence`)이 있으면 대상이다(prj3#Issue819).
REOPENABLE = ("done", "reaped")


def cmd_reopen(args) -> int:
    """거짓 완료 복구 — `done` 으로 닫힌 배분을 `open` 으로 되돌린다 (prj3#Issue644 ⑦).

    왜 필요한가 (2026-09-19 실측): `sweep` 이 세션 단위로 판정해 **끝나지 않은 배분 2건을
    done 으로 닫았다**. 되돌릴 수단이 없어 남은 길은 재배분뿐이었는데, 그러면 월 예산을
    소모하고 원장에는 같은 이슈의 완료가 **두 번** 남는다. 원장이 사실과 어긋난 채로
    누적되면 보드·집계·월 상한이 전부 그 위에서 계산된다.

    ⚠️ `cancel` 의 반대가 아니다 — `cancel` 은 «무의미해진 배분의 종결»이고 이쪽은
      «잘못 닫힌 배분의 되살림»이다. 그래서 `cancelled` 는 대상이 아니다(취소는 판단이었다).
    ⚠️ 원래 `result` 를 지우지 않는다 — `reopened_from` 에 통째로 보존한다. 무엇이 왜
      잘못 닫혔는지가 사라지면 같은 오판을 다시 진단해야 한다.
    ⚠️ `--reason` 필수 — `cancel` 과 같은 이유다. 근거 없는 원장 되돌림을 금지한다.

    🔧 prj3#Issue693_1 — **`reaped` 도 대상이다.** reap 은 «lease 만료» 만 알고 «일이 끝났다»
      는 모른다(`fbot-state.py` DISPATCH_REAPED 주석). 그런데 lease 는 살아 있는 세션에서도
      끊긴다 — 단일 도구 호출이 TTL 보다 길거나(codex 5분) 부모가 백그라운드 Agent 를 기다릴
      때다. 2026-09-24 실측: 살아 있는 배분 `fbotdisp-1790228633-0f7e4ef2`(Issue685)가
      `reaped` 로 닫혔는데 여기가 `done` 만 봐서 **복구 경로가 없었다**. 거짓 종결이라는
      점에서 거짓 `done` 과 같은 사건이다.

    🔧 prj3#Issue1169 — **reap 발 `blocked(worker_died)` 도 대상이다 — 워커 몸체가 지금 살아 있을 때만**(fbot-state `row_presence`).
      lease 만료 오판으로 접힌 생존 몸체 배분을 `open` 으로 되돌려 서킷브레이커 «연속 실패» 에서 뺀다. reap 사유·재배분 명령은
      `reopened_from.worker_died` 에 보존. ⚠️ 워커 봇 자체의 상태(reap 이 퇴근시킨 `checkout`)는 건드리지 않는다 — 전이표상
      checkout → working 직행이 없으므로 몸체 세션이 `fbot-state transition --to checkin` 으로 재출근한다.

    🔧 prj3#Issue929 ③ — `reopened_at` 이 sweep 의 증거 시작 시각이 된다(`_dispatch_since`). 원 result 를 `reopened_from` 으로
      옮기면 그 `session_job_id` 가 claimed 집합에서 빠지는데, since 가 배분 생성 시각 그대로라 거짓 완료를 낸 바로 그 세션이
      다음 sweep 에 다시 증거가 돼 재종결됐다. reopen 이전의 세션·보고는 이제 증거가 아니다 — 새 세션(재기동)이 있어야 닫힌다.
    """
    evidence = getattr(args, "evidence", None)
    if evidence and not EVIDENCE_HASH_RE.search(evidence):
        raise FbotError(f"증적에 커밋 해시가 없다: {evidence!r} — cancelled 되살림은 커밋 해시(7~40자)로만")
    # prj3#Issue819 — `cancelled` 는 판단이었으므로 커밋 해시 증적이 있을 때만 대상이다
    statuses = REOPENABLE + (("cancelled",) if evidence else ())
    st_sql = "(" + ",".join("'%s'" % s for s in statuses) + ")"
    con = connect()
    try:
        rows = []
        no_alive = []   # prj3#Issue1169 — reap 발 worker_died 지만 몸체 생존이 확인되지 않아 되살리지 않은 배분
        for r in con.execute(
                "SELECT id, status, payload, result FROM job WHERE kind = ?"
                " AND (status IN " + st_sql + " OR status = 'blocked')"
                " ORDER BY created_at DESC", (JOB_KIND,)).fetchall():
            try:
                pl = json.loads(r["payload"] or "{}")
            except (ValueError, TypeError):
                continue
            if r["status"] == "blocked":
                # prj3#Issue1169 — `blocked(worker_died, by: reap)` 는 몸체 생존이 **지금 확인될 때만** 되살린다(lease 만료 오판 복구).
                #   그 밖의 blocked(미확인·에스컬레이션·회수 발 worker_died)는 사람 판단 대기라 대상이 아니다
                if pl.get("blocked_by") != "worker_died" or (pl.get("worker_died") or {}).get("by") != "reap":
                    continue
                if not ((args.job_id and r["id"] == args.job_id) or _hit_issue(pl, args.issue)):
                    continue
                if not _worker_body_alive(con, pl.get("worker_bot_id")):
                    no_alive.append(r["id"])
                    continue
            if (args.job_id and r["id"] == args.job_id) or _hit_issue(pl, args.issue):
                rows.append({"job_id": r["id"], "from_status": r["status"], "issue": pl.get("issue"),
                             "role": pl.get("role"), "worker_bot_id": pl.get("worker_bot_id"),
                             "result": r["result"], "worker_died": pl.get("worker_died")})
        if not rows:
            key = args.job_id or args.issue
            if no_alive:
                raise FbotError(f"되살릴 수 없음: {', '.join(no_alive)} — reap 발 blocked(worker_died) 는 워커 몸체가 지금 살아 있을 때만 "
                                f"open 으로 되돌린다(fbot-state `row_presence` 판정 — 몸체 없음·판정 불가). 몸체가 죽었으면 재배분 명령(`payload.worker_died.respawn`)으로 간다")
            raise FbotError(f"되살릴 대상 없음: {key} — `done`·`reaped` 상태의 배분이 아니다"
                            + ("" if evidence else " (`cancelled` 는 --evidence <커밋 해시> 가 있어야 대상)"))
        if args.dry_run:
            emit({"ok": True, "action": "reopen", "mode": "dry-run",
                  "count": len(rows),
                  "targets": [{k: v for k, v in r.items() if k != "result"} for r in rows]})
            return 0
        now = int(time.time())
        con.execute("BEGIN IMMEDIATE")
        applied = []
        for r in rows:
            _ev(con, args.by or BOT_ID, "reopen", f"{r['job_id']}: {args.reason}"[:120], r["job_id"])
            if r["from_status"] == "blocked":
                # prj3#Issue1169 — reap 발 worker_died: 사유·재배분 명령은 `reopened_from` 에 보존하고 blocked 표지를 걷는다
                cur = con.execute(
                    "UPDATE job SET status = 'open', blocked_since = NULL, result = ?,"
                    " payload = json_remove(payload, '$.blocked_by', '$.worker_died') WHERE id = ? AND status = 'blocked'",
                    (json.dumps({"reopened_by": args.by, "reason": args.reason, "evidence": evidence,
                                 "reopened_at": now, "reopened_from": {"worker_died": r["worker_died"]},
                                 "reopened_from_status": "blocked"}, ensure_ascii=False), r["job_id"]))
            else:
                cur = con.execute(
                    "UPDATE job SET status = 'open', result = ? WHERE id = ? AND status IN " + st_sql,
                    (json.dumps({"reopened_by": args.by, "reason": args.reason, "evidence": evidence,
                                 "reopened_at": now, "reopened_from": r["result"],
                                 "reopened_from_status": r["from_status"]},
                                ensure_ascii=False), r["job_id"]))
            if cur.rowcount == 1:
                applied.append({k: v for k, v in r.items() if k != "result"})
        con.execute("COMMIT")
    finally:
        con.close()
    emit({"ok": True, "action": "reopen", "mode": "apply",
          "reopened": applied, "count": len(applied)})
    return 0


def _check_rechain(con: sqlite3.Connection, until_job: str, target_ids) -> None:
    """`defer --until-job` 선행 재걸기 검증 — 거부면 `FbotError`(전건 무변경) (prj3#Issue1386).

    ① 새 선행이 원장의 **미종결 배분**이어야 한다(없거나 done·cancelled 등 종결이면 거부 — 이미 끝난 선행은 sweep 이 즉시 승격한다).
    ② 자기 자신 거부. ③ 순환 거부 — 새 선행에서 `deferred_until_job` 을 거슬러 올라가 대상 행에 닿으면(새 선행이 대상의 후행 체인) 거부.
    """
    live = {j["id"]: j for j in active_dispatches(con)}
    if until_job not in live:
        row = con.execute("SELECT status FROM job WHERE id = ? AND kind = ?", (until_job, JOB_KIND)).fetchone()
        why = "원장에 없다" if row is None else f"이미 종결({row['status']})이다 — 즉시 재개 판정은 sweep 이 한다"
        raise FbotError(f"선행 job 거부: {until_job} {why}")
    for tid in target_ids:
        if tid == until_job:
            raise FbotError(f"선행 job 거부: {until_job} 은 자기 자신이다")
    targets = set(target_ids)
    seen = set()
    cur = until_job
    while cur and cur not in seen:   # 새 선행 → 그 선행의 선행 → … (체인을 거슬러 대상에 닿으면 순환)
        seen.add(cur)
        pre = (live.get(cur, {}).get("payload") or {}).get("deferred_until_job")
        if pre in targets:
            raise FbotError(f"선행 job 거부: {until_job} 은 {pre} 의 후행 체인에 있다 — 순환")
        cur = pre


def cmd_defer(args) -> int:
    """명시 보류 — `open` 배분을 `deferred` 로 옮긴다 (prj3#Issue686).

    왜 필요한가 (2026-09-24, prj1#Issue523 보드 재설계 컨펌): 보드는 「미룬 일」을
      파생 판정(blocked·정체·요청 미수락)으로만 추정한다. 봇이 **스스로 뒤로 미룬 일**은
      원장에 표현 수단이 없어 `open` 인 채로 WIP 를 먹고 `watch` 의 정체 경보까지 낸다.
    ⚠️ `blocked` 와 다른 사건이다 — `blocked` 는 무인 감시가 발견한 적체(사람 판단 대기),
      `deferred` 는 주체가 **알고서** 미룬 것이다. 그래서 `open` 만 대상이다.
    ⚠️ `--reason` 필수 — `cancel` 과 같은 이유(근거 없는 원장 변경 금지). `--until` 은 기록만
      한다 — 자동 재개는 없다(만료 재개는 무인 전이라 별건 판단이다).
    ⚠️ 원장 필드는 `payload.deferred_reason/deferred_until/deferred_by/deferred_at` —
      prj1 hub `_fbot_board_payload` 가 `status == "deferred"` 로 읽는다.
    🔧 prj3#Issue953 ② — **`blocked(unconfirmed)` 도 받는다.** «완료 미확인» 뒤 매니저·사람의 결정이 «보류» 일 때 close(증적 없이
      선행 완료로 오인돼 종속이 승격된다)·cancel(일을 버린다) 말고 갈 곳이 없었다. 전환 시 `blocked_by`·`unconfirmed` 를
      `defer_history` 로 옮기고 `blocked_since` 를 비운다 — 재개(`resume`) 뒤 증거 시작 시각은 `resumed_at`(`_dispatch_since`)이라
      낡은 incomplete 보고·세션은 자연히 증거에서 빠진다. 그 «완료 미확인» 통지는 `close_fulfilled(by=defer)` 로 종결한다.
      다른 blocked(사람 ACK·질문·쿼터)는 여전히 받지 않는다 — 사건이 다르다.
    🔧 prj3#Issue1055 — **선행 대기 `deferred`(`deferred_until_job`)도 받아 수동 보류로 바꾼다.** 순차 배분으로 미룬 행에
      매니저가 보류를 결정해도 원장에 걸 수단이 없어 `decide` 기록에만 남았고, 선행 done 에 sweep 이 자동 재개·기동했다
      (Issue1049 `a1534e0d`). 선행 대기·옛 사유는 `defer_history`(`deferred_from: until_job`·`held_by`)로 옮긴다 —
      `promote_deferred` 는 `deferred_until_job` 있는 행만 보므로 재개 판정이 원장 한 곳에서 끝난다. 이미 수동 보류인
      `deferred` 는 대상 아님(사유 덮어쓰기 금지).
    🔧 prj3#Issue1386 — **`--until-job <job_id>` 선행 재걸기.** 순서를 바꿔 선행을 다른 job 으로 미루려 하면 종전 `defer` 는
      수동 보류로만 떨어져(위 Issue1055) 자동 재개가 끊겼다(prj41 Req37_3 → Req38 체인 정지). 이 옵션은 대상 행을 `deferred` +
      `deferred_until_job=<새 선행>` 으로 **교체**한다 — 옛 선행·옛 사유는 `defer_history`(`deferred_from`: until_job·manual·open)로.
      대상은 open·blocked(unconfirmed)·선행 대기에 더해 **이미 수동 보류로 떨어진 `deferred`** 도 받는다(체인 복구 — 이 옵션이 있을 때만).
      거부: 새 선행이 원장에 없음 · 종결(`done`·cancelled 등 — 즉시 재개 판정은 sweep 몫) · 자기 자신 · **순환**(새 선행이 이 행의 후행
      체인에 있음 = 새 선행에서 `deferred_until_job` 을 거슬러 올라가면 이 행에 닿음). 하나라도 거부면 전건 무변경. 재개는 `promote_deferred`
      (sweep) 한 곳 — 새 선행의 증적 있는 done 에서만 승격한다.
    """
    reason = (args.reason or "").strip()
    if not reason:
        raise FbotError("--reason 이 비었다 — 근거 없는 보류 금지")
    until_job = (getattr(args, "until_job", None) or "").strip() or None   # prj3#Issue1386
    con = connect()
    try:
        uc = _unconfirmed()
        targets = [j for j in active_dispatches(con)
                   if (j["status"] == "open"
                       or (j["status"] == "blocked" and j["payload"].get("blocked_by") == uc)   # prj3#Issue953 ②
                       or (j["status"] == "deferred" and (j["payload"].get("deferred_until_job")   # prj3#Issue1055
                                                          or until_job)))                          # prj3#Issue1386 — 수동 보류 복구
                   and ((args.job_id and j["id"] == args.job_id)
                        or _hit_issue(j["payload"], args.issue))]
        if not targets:
            raise FbotError(f"보류 대상 없음: {args.job_id or args.issue} — "
                            "`open`·`blocked(unconfirmed)`·선행 대기(`deferred_until_job`) 배분이 아니다")
        if until_job:
            _check_rechain(con, until_job, [j["id"] for j in targets])
        rows = [{"job_id": j["id"], "issue": j["payload"].get("issue"),
                 "role": j["payload"].get("role"),
                 "worker_bot_id": j["payload"].get("worker_bot_id"),
                 "status": j["status"], "payload": j["payload"]} for j in targets]
        if args.dry_run:
            emit({"ok": True, "action": "defer", "mode": "dry-run", "count": len(rows),
                  "targets": [{k: v for k, v in r.items() if k not in ("payload", "status")} for r in rows]})
            return 0
        now = int(time.time())
        con.execute("BEGIN IMMEDIATE")
        applied = []
        unconf_ids = []
        for r in rows:
            pl = dict(r["payload"])
            from_unconf = pl.get("blocked_by") == uc
            if from_unconf:   # prj3#Issue953 ② — 미확인 사유·통지 기록은 이력으로(재개 뒤 새 미확인이 깨끗이 시작한다)
                hist = {"blocked_by": pl.pop("blocked_by"), uc: pl.pop(uc, None), "deferred_from": "blocked", "at": now}
                pl.setdefault("defer_history", []).append(hist)
            if pl.get("deferred_until_job"):   # prj3#Issue1055 — 선행 대기 → 수동 보류. 선행 대기를 지워야 sweep 이
                #   선행 done 에 자동 재개하지 않는다(promote_deferred 는 deferred_until_job 있는 행만 본다 — 판정은 원장 한 곳)
                hist = {k[len("deferred_"):]: pl.pop(k) for k in
                        ("deferred_reason", "deferred_until", "deferred_by", "deferred_at") if k in pl}
                hist.update({"until_job": pl.pop("deferred_until_job"), "deferred_from": "until_job",
                             "held_by": args.by or BOT_ID, "held_at": now})
                if until_job:
                    hist["rechained_to"] = until_job
                pl.pop("promote_held_by", None)
                pl.setdefault("defer_history", []).append(hist)
            elif until_job and r["status"] == "deferred":   # prj3#Issue1386 — 수동 보류 → 선행 대기 복구(옛 사유는 이력으로)
                hist = {k[len("deferred_"):]: pl.pop(k) for k in
                        ("deferred_reason", "deferred_until", "deferred_by", "deferred_at") if k in pl}
                hist.update({"deferred_from": "manual", "rechained_to": until_job,
                             "held_by": args.by or BOT_ID, "held_at": now})
                pl.setdefault("defer_history", []).append(hist)
            pl.update({"deferred_reason": reason, "deferred_until": args.until,
                       "deferred_by": args.by, "deferred_at": now})
            if until_job:   # prj3#Issue1386 — 새 선행. 홀드 표지는 옛 선행의 것이라 비운다
                pl["deferred_until_job"] = until_job
                pl.pop("promote_held_by", None)
            _ev(con, args.by or BOT_ID, "defer", f"{r['job_id']}: {reason}"[:120], r["job_id"])
            cur = con.execute(
                "UPDATE job SET status = 'deferred', blocked_since = NULL, payload = ? WHERE id = ?"
                " AND status IN ('open','blocked','deferred')",
                (json.dumps(pl, ensure_ascii=False), r["job_id"]))
            if cur.rowcount == 1:
                applied.append({k: v for k, v in r.items() if k not in ("payload", "status")})
                if from_unconf:
                    unconf_ids.append(r["job_id"])
        con.execute("COMMIT")
    finally:
        con.close()
    if unconf_ids:   # prj3#Issue953 ② — 보류로 «완료 미확인» 통지의 용무가 끝났다. 실패해도 전이는 유지(stderr)
        try:
            _inbox_mod().close_fulfilled(unconf_ids, by="defer")
        except Exception as _e:
            print(f"[fbot-lead] 미확인 통지 종결 실패(보류는 유지): {_e}", file=sys.stderr)
    emit({"ok": True, "action": "defer", "mode": "apply", "reason": reason,
          "until": args.until, "until_job": until_job, "deferred": applied, "count": len(applied)})
    return 0


def cmd_resume(args) -> int:
    """보류 재개 — `deferred` 배분을 `open` 으로 되돌린다 (prj3#Issue686).

    ⚠️ 재개는 WIP 슬롯을 **다시 점유**한다 — 그래서 전역 동시 상한만 판정한다(유령 제외,
      `judge_demand_guard` ② 와 같은 셈). 월 예산은 차감하지 않는다 — 새 배분이 아니다.
    ⚠️ 보류 이력(`deferred_*`)은 지우지 않고 `defer_history` 로 옮긴다 — 보드는 현재
      `deferred_reason` 유무를 보지 않지만(상태로 판정), 왜 미뤘었는지는 남아야 한다.
    """
    pol = load_policy()
    no_spawn = bool(getattr(args, "no_spawn", False))
    con = connect()
    try:
        targets = [j for j in active_dispatches(con)
                   if j["status"] == "deferred"
                   and ((args.job_id and j["id"] == args.job_id)
                        or _hit_issue(j["payload"], args.issue))]
        if not targets:
            raise FbotError(f"재개 대상 없음: {args.job_id or args.issue} — `deferred` 배분이 아니다")
        known = {r[0] for r in con.execute("SELECT bot_id FROM bot")}
        live = [j for j in active_dispatches(con) if j["status"] == "open"
                and (j.get("payload") or {}).get("worker_bot_id") in known]
        c_limit = pol["fbot_dispatch_concurrent_limit"]
        if len(live) + len(targets) > c_limit:
            raise Reject(2, f"동시 배분 상한 — 활성 {len(live)}건 + 재개 {len(targets)}건 > 상한 {c_limit}건")
        rows = [{"job_id": j["id"], "issue": j["payload"].get("issue"),
                 "role": j["payload"].get("role"),
                 "worker_bot_id": j["payload"].get("worker_bot_id"),
                 "payload": j["payload"]} for j in targets]
        if args.dry_run:
            emit({"ok": True, "action": "resume", "mode": "dry-run", "count": len(rows),
                  "targets": [{k: v for k, v in r.items() if k != "payload"} for r in rows]})
            return 0
        now = int(time.time())
        con.execute("BEGIN IMMEDIATE")
        applied = []
        for r in rows:
            pl = dict(r["payload"])
            hist = {k[len("deferred_"):]: pl.pop(k) for k in
                    ("deferred_reason", "deferred_until", "deferred_by", "deferred_at") if k in pl}
            hist.update({"resumed_by": args.by, "resumed_at": now})
            pl.setdefault("defer_history", []).append(hist)
            if not no_spawn:      # prj3#Issue1400 — 새 몸체로 다시 배치·기동: 낡은 기동 기록이 «이미 기동됨»·배치 재사용으로 읽히지 않게
                for k in ("spawned_at", "spawn_placed_at", "spawn_attempts", "spawn_error", "spawn_gave_up", "spawn_pending"):
                    pl.pop(k, None)
            _ev(con, args.by or BOT_ID, "resume", f"{r['job_id']}: {args.reason or ''}"[:120], r["job_id"])
            cur = con.execute(
                "UPDATE job SET status = 'open', payload = ? WHERE id = ? AND status = 'deferred'",
                (json.dumps(pl, ensure_ascii=False), r["job_id"]))
            if cur.rowcount == 1:
                applied.append({k: v for k, v in r.items() if k != "payload"})
        con.execute("COMMIT")
    finally:
        con.close()
    # prj3#Issue1400 — 재개 = 재기동. 종전엔 원장만 open 으로 바꿔 팀장이 «재개했다» 고 믿는 동안 워커가 뜨지 않았다
    #   (2026-11-28 prj7 Req57 실측 2회). 기동 판정은 `spawn_dispatch` 한 곳(배치·동시 상한·next_step) — 사람·팀장이 부르는
    #   수동 경로라 unattended=False(`spawn --job-id` 와 같은 셈: Agent 형태는 next_step.agent 를 호출자가 띄운다).
    #   기동 실패는 재개(원장 전이)를 되돌리지 않는다 — `ok` 는 그대로 두고 행별 `spawn_error`·집계 `spawn_failed` 로 드러낸다
    failed = 0
    if not no_spawn:
        for a in applied:
            try:
                sr = spawn_dispatch(a["job_id"], by=args.by)
            except (Reject, FbotError) as e:
                sr = {"ok": False, "error": getattr(e, "reason", None) or str(e)}
            a["spawned"] = {k: v for k, v in sr.items()
                            if k != "next_step" or (v or {}).get("run") == "agent"}
            if not sr.get("ok") and (sr.get("next_step") or {}).get("run") != "agent":
                a["spawn_error"] = str(sr.get("error") or "기동 실패")[:300]
                failed += 1
    out = {"ok": True, "action": "resume", "mode": "apply", "resumed": applied, "count": len(applied)}
    if no_spawn:
        out["spawn"] = "skipped(--no-spawn) — 몸체는 `spawn --job-id <id>` 로 따로 세운다"
    else:
        out["spawn_failed"] = failed
    emit(out)
    return 0


# ── 서브커맨드 ──────────────────────────────────────────────────────────────

def cmd_pending(args) -> int:
    """펜딩 큐 뷰 — Issue.md·issue-map 파생 뷰(F4: 봇 전용 작업 대장 파일 생성 금지 — 업무 접수는 Request.md, Issue1096)."""
    cwd = os.path.abspath(os.path.expanduser(args.cwd))
    if not os.path.isdir(cwd):
        raise FbotError(f"디렉토리 아님: {cwd}")
    workflow = load_workflow(cwd)
    data = load_issue_map(cwd)
    startable, blocked = classify(data["issues"])

    print(f"# 펜딩 큐 — {data['root']} (어댑터: {workflow} · 생성: {data.get('generated', '?')})")
    if workflow == "kanban":
        pol = load_policy()
        con = connect()
        try:
            active = [j for j in active_dispatches(con) if j["status"] == "open"]
        finally:
            con.close()
        wip_limit = pol["fbot_dispatch_concurrent_limit"]  # WIP 제한 = 수요측 상한 그대로 (계약)
        print(f"  [kanban·pull] 워커가 아래 착수 가능 목록에서 스스로 인출한다 — "
              f"WIP 잔여 {max(wip_limit - len(active), 0)}/{wip_limit} (활성 배분 {len(active)}건)")
    print(f"\n## 착수 가능 (startable) — {len(startable)}건")
    for it in startable:
        print(f"  * {it['id']}: {it.get('title', '')} [{it.get('section', '?')}]")
    if not startable:
        print("  (없음)")
    print(f"\n## 차단 (blocked) — {len(blocked)}건")
    for it in blocked:
        by = ", ".join(it.get("blocked_by") or []) or "사유 미상"
        print(f"  * {it['id']}: {it.get('title', '')} [{it.get('section', '?')}] ← 차단: {by}")
    if not blocked:
        print("  (없음)")
    return 0


def pending_view(cwd: str) -> dict:
    """펜딩 큐 뷰의 구조화 본문 — `wake` 용(prj3#Issue1150). 판정은 `load_issue_map`·`classify` 한 곳, 읽기 전용."""
    cwd = os.path.abspath(os.path.expanduser(cwd))
    if not os.path.isdir(cwd):
        raise FbotError(f"디렉토리 아님: {cwd}")
    data = load_issue_map(cwd)
    startable, blocked = classify(data["issues"])
    slim = lambda it: {"id": it["id"], "title": it.get("title", ""), "section": it.get("section", "?")}   # noqa: E731
    return {"root": data["root"], "workflow": load_workflow(cwd),
            "startable": [slim(it) for it in startable],
            "blocked": [dict(slim(it), blocked_by=it.get("blocked_by") or []) for it in blocked]}


class _WakeSectionTimeout(Exception):
    pass


def _wake_section(fn, limit=None):
    """한 절의 실패가 나머지를 막지 않는다 — 그 절만 `{"error": …}`(침묵 빈 값 금지: 오류는 오류로 드러난다).

    `limit`(초)을 주면 그 절이 넘길 때 중단하고 error 로 돌린다(prj3#Issue1160 — status 가 멈춰 wake 전체가 결과를 못 냈다).
    SIGALRM 기반이라 메인 스레드의 파이썬 코드 구간에서만 끊긴다 — 그래서 원장 연결은 절 안쪽 `finally` 가 닫는다.
    """
    prev = None
    if limit and hasattr(signal, "SIGALRM"):
        def _on_alarm(signum, frame):
            raise _WakeSectionTimeout(f"{limit}초 시간 상한 초과")
        try:
            prev = signal.signal(signal.SIGALRM, _on_alarm)
            signal.setitimer(signal.ITIMER_REAL, float(limit))
        except ValueError:      # 메인 스레드가 아니면 상한 없이 진행(종전 동작)
            prev = None
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    finally:
        if prev is not None:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, prev)


WAKE_STATUS_LIMIT = 30      # wake 의 status 절 시간 상한(초) — 환경변수 FBOT_WAKE_STATUS_LIMIT 로 덮는다(테스트)


def _wake_status_limit():
    try:
        return float(os.environ.get("FBOT_WAKE_STATUS_LIMIT") or WAKE_STATUS_LIMIT)
    except ValueError:
        return WAKE_STATUS_LIMIT


def cmd_wake(args) -> int:
    """기상 1회 순찰을 **읽기 전용 1회 호출**로(prj3#Issue1150) — sweep(dry-run)·status·inbox·pending·brief.

    팀장 기상 몸체가 이 다섯을 따로 부르며 호출당 ≈13k 가중을 냈다(fTyping 10-16~17). 여기서는 원장·파일을 쓰지 않는다:
    sweep 은 `dry_run=True` 판정(완료 전이·통지·재개 기동 없음 — 실제 전이가 필요하면 `sweep` 을 따로 부른다).
    """
    bot = args.bot or os.environ.get("FBOT_ID") or None

    def _sweep():
        out = run_sweep(dry_run=True)
        try:
            out["quota_resume_targets"] = resume_quota_blocked(dry_run=True)["resumed"]
        except Exception as e:  # noqa: BLE001
            out["quota_resume_targets_error"] = f"{type(e).__name__}: {e}"
        return out

    def _inbox():
        out = _inbox_mod().pending(bot, None)
        out.pop("ok", None); out.pop("action", None)
        return out

    def _brief():
        con = connect()
        try:
            return brief_lines(con, bot)
        finally:
            con.close()

    def _status():
        # 기상에는 집계만 — 취소·우회·무배분의 `recent` 목록과 가드 표는 빼고(≈7KB), 필요하면 `status` 를 따로 부른다
        out = status_payload()
        out.pop("pattern_guards", None)
        for k in ("cancelled", "solo", "nodelegate"):
            if isinstance(out.get(k), dict):
                out[k].pop("recent", None)
        return out

    emit({"ok": True, "action": "wake", "bot": bot,
          "sweep": _wake_section(_sweep),
          "status": _wake_section(_status, _wake_status_limit()),
          "inbox": _wake_section(_inbox),
          "pending": _wake_section(lambda: pending_view(args.cwd)),
          "brief": _wake_section(_brief)})
    return 0


def _is_nonexec(role) -> bool:
    """관리직(총괄·팀장) 판정 — 카탈로그 `nonexec` 단일 지점(fbot-org.is_nonexec, prj3#Issue757).
    해소기 적재 실패는 False — 모르면 종전 동작(워커 취급)으로 둔다."""
    if not role:
        return False
    try:
        return bool(_org_mod().is_nonexec(role))
    except Exception:
        return False


def _multibody_on() -> bool:
    """관리직 몸체 원장 스위치(fbot-state 단일 지점). 꺼져 있으면 흐름 키를 싣지 않는다 — fpm-do 가 흐름마다 창을 열면
    종전 1:1 결속과 어긋난다(두 번째 몸체가 결속 거부로 봇 없이 돈다). 판정 불가는 False."""
    m = _state_mod()
    try:
        return bool(m and m.multibody_enabled())
    except Exception:
        return False


FLOW_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.-]{0,95}$")   # 흐름 키 — 셸에 그대로 싣는 값이라 안전 문자만


WORKER_SLUG_HEAD = 48
WORKER_SLUG_MAX = WORKER_SLUG_HEAD + 7          # 머리 48자 + `-` + 해시 6자
BOT_ID_MAX = 64                                 # Agent 도구 name 정규식 `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$` 의 상한 (prj3#Issue1182)


def worker_slug(ident: str, prefix_len: int = 0) -> str:
    """`worker_bot_id` 의 식별자 슬러그 — 판정 단일 지점 (prj3#Issue786_2).

    구분자는 삭제하지 않고 `-` 로 치환한다(prj3#Issue515 ⓒ — `Issue436_3` 과 `Issue43_63` 충돌 방지).
    `--topic` 전문이 그대로 붙으면 bot_id 가 330자까지 늘어 fpm-do 의 tmux 기동 명령이 중간에 잘렸다
    (2026-09-29 `fbotdisp-1790610009-48c8307e` 실측 — 출근 0회로 reaped). 상한을 넘으면 머리 48자 +
    ident 해시 6자로 줄인다 — 같은 topic 은 같은 id(재배분이 wake 로 같은 개체를 찾는다), 앞이 같은
    다른 topic 은 해시로 갈린다. 결과는 `[a-z0-9-]` 뿐이라 멀티바이트 경계에서 잘릴 여지가 없다.
    ⚠️ 상한 이내의 id 는 종전 그대로다 — 기발급 id 를 소급 변경하지 않는다.

    prj3#Issue1182 — `prefix_len` = 슬러그 앞에 붙는 접두(`fbot-{role}-` 또는 `fbot-{role}-prj{N}-`)의 길이. 접두+슬러그
    전체가 `BOT_ID_MAX`(64 — Agent name 상한)를 넘으면 슬러그 예산을 `64 - 접두`로 줄여 같은 규칙(머리 + 해시 6자)으로 줄인다.
    접미 해시는 보존된다. 접두가 길어 머리가 0 이하가 되는 극단은 머리 1자를 남긴다(해시가 구분을 맡는다).
    """
    import hashlib
    s = re.sub(r"[^a-z0-9]+", "-", (ident or "").lower()).strip("-")
    if not s:
        return uuid.uuid4().hex[:6]
    limit = min(WORKER_SLUG_MAX, max(BOT_ID_MAX - prefix_len, 8))
    if len(s) > limit:
        h = hashlib.sha1((ident or "").encode("utf-8")).hexdigest()[:6]
        head = min(WORKER_SLUG_HEAD, limit - 7)
        s = f"{s[:head].rstrip('-')}-{h}"
    return s


def default_worker_id(con, prj, role: str, ident: str) -> str:
    """`--bot-id` 생략 시 워커 기본 이름 — 판정 단일 지점 (prj3#Issue890).

    기본은 `fbot-{role}-{slug}` (prj 축 없음 — 기발급 id 무변경). 같은 이름이 **다른 prj 소속** 개체로 이미 있으면
    우연한 이름 일치(prj6 Issue23 ↔ prj7 Issue23)이므로 `fbot-{role}-prj{N}-{slug}` 로 비켜 간다 —
    종전엔 남의 팀 개체로 resolve 돼 차용 거부(T13 ⑭)·staffing 거부의 고리에 갇혔다.
    소속 없는 개체(prj NULL)·같은 prj 는 충돌이 아니다(재배분은 기존 개체 wake).
    """
    pre = "fbot-{}-".format(role)
    base = pre + worker_slug(ident, len(pre))            # prj3#Issue1182 — 접두 포함 전체 ≤ 64
    if prj is None:
        return base
    r = con.execute("SELECT prj FROM bot WHERE bot_id=?", (base,)).fetchone()
    if r is not None and r["prj"] is not None and r["prj"] != prj:
        pre = "fbot-{}-prj{}-".format(role, prj)
        return pre + worker_slug(ident, len(pre))
    return base


# prj3#Issue786_1 — 워커 fpm-do 프롬프트 바이트 예산. 종전 400B 는 fpm-do 기동 줄 한도(MAX_CANON 1024B)에서 역산한 값이었다.
#   prj3#Issue1047 로 기동 줄이 파일로 넘어가 그 한도가 사라졌다(prj3#Issue1047_1) — 이제는 **가독 상한**이다: 이보다 긴 지시만
#   자르고 전문 조회 줄을 남긴다. 종전엔 topic 을 120자·400B 에서 잘라 제약(빌드·pkill·push 금지)이 유실됐다(`fbotdisp-1790609651-9530bdbf`).
#   topic 전문 정본은 배분 원장 `payload.issue` — 잘리면 조회 명령 한 줄을 남긴다(대상 repo 에 파일을 쓰지 않는다).
PROMPT_BUDGET = 4000
TOPIC_CMD = f"{HOOKS_GUIDE}/fbot-lead.py topic"   # Issue824 — 실행 비트 있음, `python3 ` 접두는 기동 줄 예산만 먹는다


PROMPT_MIN_BODY = 24   # prj3#Issue965 — 절단 뒤 본문 하한(B). 미만이면 본문을 비운다
_ID_CHAR_RE = re.compile(r"[A-Za-z0-9#_]")
_ID_TAIL_RE = re.compile(r"[A-Za-z0-9#_]+$")
# 식별자(`prj<N>#Issue<N>_<N>`·`Req<N>` — Issue1096)의 앞부분 조각 — 이 모양으로 끝난 채 잘렸으면 번호가 바뀐다
_ID_PART_RE = re.compile(r"^(?:p(?:r(?:j\d*#?)?)?)?(?:I(?:s(?:s(?:u(?:e)?)?)?)?|R(?:e(?:q)?)?)?\d*(?:_\d*)?$")


def fit_prompt(text: str, ref=None, budget: int = PROMPT_BUDGET, hint=None) -> str:
    """fpm-do 프롬프트 본문을 바이트 예산에 맞춘다 — 판정 단일 지점 (prj3#Issue786_1).

    한 줄로 편다(send-keys 는 개행을 그대로 흘린다). 넘치면 UTF-8 경계에서 자르고 전문 조회 한 줄을 붙인다 —
    `ref`(배분 id)가 있으면 `topic <배분id>`, `hint`(조회 명령)가 있으면(wake 인박스) 그 명령, 없으면(resume) 원장 질문·답변을 가리킨다.
    ⚠️ 셸 이스케이프는 호출자가 **자른 뒤** 한다 — 역순이면 `'\\''` 가 잘려 인용이 깨진다.
    """
    s = " ".join((text or "").split())
    if len(s.encode("utf-8")) <= budget:
        return s
    if ref:
        note = f" — topic 잘림: {TOPIC_CMD} {ref}"
    elif hint:      # prj3#Issue1026 — wake 의 잘린 지시는 질문이 아니라 인박스 요청이다(qa 가 아닌 인박스 조회)
        note = f" — 잘림 — 전문은 {hint}"
    else:
        note = " — 잘림 — 전문은 원장 질문·답변(fbot-inbox.py qa)"
    room = max(budget - len(note.encode("utf-8")), 0)
    raw = s.encode("utf-8")
    head = raw[:room].decode("utf-8", "ignore")
    # prj3#Issue965 — 식별자 중간 절단(`Issue956` → `Issue9`)은 실재하는 다른 이슈 번호로 읽힌다 → 그 토큰을 통째로 버린다
    rest = raw[len(head.encode("utf-8")):].decode("utf-8", "ignore")
    if rest[:1] and _ID_CHAR_RE.match(rest[0]):
        m = _ID_TAIL_RE.search(head)
        if m and _ID_PART_RE.match(m.group(0)):
            head = head[:m.start()]
    head = head.rstrip()
    if len(head.encode("utf-8")) < PROMPT_MIN_BODY:     # 남은 본문이 식별 불가 조각이면 비우고 조회 줄만 남긴다
        head = ""
    return head + note


def _sq(s: str) -> str:
    return s.replace("'", "'\\''")


_ISSUE_IDENT_RE = re.compile(r"^(?:prj\d+#)?Issue\d+(?:_\d+)*$")   # 이슈형 식별자 — fpm-do 가 /issue-* 로 변환할 수 있는 것


# prj3#Issue779_3 — 총괄·팀장(nonexec) 몸체만 auto-compact 기준을 낮춘다(사용자 결정 D1, 전역은 현행 ~967k).
#   fpm-do 가 이 값을 env 가 아니라 `claude --autocompact` **플래그**로 바꾼다 — env 로 넘기면 몸체의 자식
#   (워커를 띄우는 fpm-do 등)까지 상속돼 워커도 300k 가 된다. 빈 값(`FBOT_MANAGER_AUTOCOMPACT=`)이면 끈다.
MANAGER_AUTOCOMPACT = os.environ.get("FBOT_MANAGER_AUTOCOMPACT", "300k")
_AUTOCOMPACT_RE = re.compile(r"auto|\d+[kKmM]?")

# prj3#Issue849 — 몸체 모델. fpm-do 기동 줄에 `--model` 이 없으면 몸체는 settings `model`(사람이 `/model` 로 고른 값 —
#   2026-10-02 실측 claude-fable-5-1)을 상속해, 직능과 무관하게 조직 전체가 사람의 선택을 따라 돌았다.
#   직능 → 티어는 정책 파일(data/model-tier.yml)이 정하고 판정은 여기 한 곳이다. 운반은 FBOT_MODEL → fpm-do 플래그.
#   설계: _doc_arch/fbot-arch.md «몸체 모델» · 티어 기준: _doc_arch/claude-model-rules.md «모델 배정 정책»
MODEL_TIER_PATH = os.environ.get("FBOT_MODEL_TIER") or os.path.expanduser("~/.claude/data/model-tier.yml")
MODEL_ALIASES = ("haiku", "sonnet", "opus", "fable")   # 별칭만 — 셸 기동 줄에 그대로 실리는 값이다(주입 방지)
MODEL_FALLBACK = "sonnet"                              # 정책을 못 읽을 때 — 상속(=사람이 고른 값)으로 새지 않는다


def _model_tier() -> dict:
    """정책 파일 로드 — 없거나 깨지면 빈 dict(호출자가 fail-safe 기본값을 쓴다)."""
    try:
        import yaml
        with open(MODEL_TIER_PATH, encoding="utf-8") as fh:
            d = yaml.safe_load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def model_for(role, override=None, agent_model=None) -> str:
    """몸체 모델 별칭 — 판정 단일 지점 (prj3#Issue849).

    순서: override(`dispatch --model`) > `fbot.roles.<role>` > `fbot.default` > MODEL_FALLBACK.
    `agent_model`(결속 agent frontmatter `model:` — prj3#Issue1073)은 override 다음·직능 기본값 앞이다. 직능 하한(`fbot.floors`)
    아래면 하한으로 올리고, 허용 목록 밖 직능의 fable 이면 버리고 직능 기본값으로 간다(거부 아님 — 정의 오타가 배분을 못 막게).
    허용 목록(`fable_allowed.fbot_roles`) 밖의 fable · 별칭 밖 override 는 ValueError — 배분 진입이 거부한다.
    정책 파일의 직능 값이 별칭 밖이면 그 값은 버리고 기본값으로 간다(오타가 몸체를 못 띄우게 하지 않는다).
    """
    pol = _model_tier()
    fb = pol.get("fbot") if isinstance(pol.get("fbot"), dict) else {}
    roles = fb.get("roles") if isinstance(fb.get("roles"), dict) else {}
    default = fb.get("default") if fb.get("default") in MODEL_ALIASES and fb.get("default") != "fable" else MODEL_FALLBACK
    if override:
        if override not in MODEL_ALIASES:
            raise ValueError(f"모델은 별칭만 받는다({'·'.join(MODEL_ALIASES)}): {override!r}")
        m = override
    else:
        m = roles.get(role or "") if roles.get(role or "") in MODEL_ALIASES else default
        if agent_model in MODEL_ALIASES:
            fa0 = pol.get("fable_allowed") if isinstance(pol.get("fable_allowed"), dict) else {}
            ok_fable = agent_model != "fable" or (role or "") in (fa0.get("fbot_roles") if isinstance(fa0.get("fbot_roles"), list) else [])
            if ok_fable:
                m = agent_model
                floors = fb.get("floors") if isinstance(fb.get("floors"), dict) else {}
                lo = floors.get(role or "")
                if lo in _TIER_ORDER and m in _TIER_ORDER and _TIER_ORDER.index(m) < _TIER_ORDER.index(lo):
                    m = lo
    if m == "fable":
        fa = pol.get("fable_allowed") if isinstance(pol.get("fable_allowed"), dict) else {}
        allowed = fa.get("fbot_roles") if isinstance(fa.get("fbot_roles"), list) else []
        if (role or "") not in allowed:
            raise ValueError(f"Fable 은 허용 목록(data/model-tier.yml fable_allowed.fbot_roles) 밖 직능에 쓰지 않는다: {role!r}")
    return m


def wake_pilot_model(worker, role=None):
    """기상 몸체 시범 모델 — 대상 봇이 아니거나 기간이 끝났거나 하한 아래면 None (prj3#Issue1151).

    정책 `fbot.wake_pilot`: `bots`(봇 id 목록 — 시범 대상 팀) · `model`(별칭) · `until`(YYYY-MM-DD, 이 날부터 해제).
    기상 트리거(`_spawn_commands(mode="wake")`)만 부른다. 원복 = bots 에서 빼기, 방치해도 until 에서 자동 해제.
    판정 실패(형식 오류·별칭 밖·fable)는 전부 None — 시범이 몸체 기동을 막거나 비싼 쪽으로 새지 않는다.
    하한(`fbot.floors`) 아래로는 내리지 않는다(총괄 opus 하한 보존)."""
    fb = _model_tier().get("fbot")
    wp = fb.get("wake_pilot") if isinstance(fb, dict) else None
    if not isinstance(wp, dict):
        return None
    bots = wp.get("bots")
    m = wp.get("model")
    if not isinstance(bots, list) or worker not in bots or m not in MODEL_ALIASES or m == "fable":
        return None
    try:
        import datetime
        if datetime.date.today() >= datetime.date.fromisoformat(str(wp.get("until"))):
            return None
    except (ValueError, TypeError):
        return None
    floors = fb.get("floors") if isinstance(fb.get("floors"), dict) else {}
    lo = floors.get(role or "")
    if lo in _TIER_ORDER and m in _TIER_ORDER and _TIER_ORDER.index(m) < _TIER_ORDER.index(lo):
        return None
    return m


# prj3#Issue863_6 — 배분 몸체 모델에 Jev 선택 연결. 사용자 결정 2026-10-02(D3 재결정): «팀장 몸체는 Jev 로 sonnet 하향 허용».
#   Jev 를 부르는 직능은 `data/selection.yml` `dispatch.jev_roles` 목록뿐 — 배분 topic 이 외부(TypeSafe)로 나가는 범위가 곧
#   이 목록이다(selection-arch §외부 전송 경계). 하한·상한은 selection.py clamp 가 model-tier `fbot.floors`·직능 선언 티어로 건다.
SELECTION_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "selection.py")
_SELECTOR = None   # 테스트 대역 주입 지점 — None 이면 selection.select_model 을 지연 로드한다


def _selection_policy() -> dict:
    path = os.environ.get("SELECTION_POLICY") or os.path.expanduser("~/.claude/data/selection.yml")
    try:
        import yaml
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            d = yaml.safe_load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _jev_dispatch_roles() -> set:
    d = _selection_policy().get("dispatch")
    roles = d.get("jev_roles") if isinstance(d, dict) else None
    return {str(r) for r in roles} if isinstance(roles, list) else set()


def _selector():
    global _SELECTOR
    if _SELECTOR is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("_fbot_selection", SELECTION_PY)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _SELECTOR = m.select_model
        except Exception:
            return None
    return _SELECTOR


_TIER_ORDER = ("haiku", "sonnet", "opus")


def _has_range(role, static) -> bool:
    """Jev 가 고를 폭이 있나 — 하한(`fbot.floors`, 부재 haiku) < 상한(`fbot.ceilings`, 부재 = 직능 선언 티어).
    clamp 규칙은 selection.py `_clamp_model` 과 같다(그쪽이 판정 정본 — 여기는 «부를 가치가 있나» 만 본다)."""
    fb = _model_tier().get("fbot")
    fb = fb if isinstance(fb, dict) else {}
    floors = fb.get("floors") if isinstance(fb.get("floors"), dict) else {}
    ceilings = fb.get("ceilings") if isinstance(fb.get("ceilings"), dict) else {}
    lo = floors.get(role) if floors.get(role) in _TIER_ORDER else "haiku"
    hi = ceilings.get(role) if ceilings.get(role) in _TIER_ORDER else (static if static in _TIER_ORDER else "opus")
    return _TIER_ORDER.index(lo) < _TIER_ORDER.index(hi)


# prj3#Issue1343 S3 — 직능 → 호출자 힌트 task_kind (agent.situation ctx 의 task 와 같은 어휘). 맵에 없는 직능은 힌트 없음.
#   키 이름(열거값)만 Jev state 로 나간다 — 프로젝트 번호·원문은 아니다
ROLE_TASK_KIND = {"qa": "verify", "research": "read", "developer": "impl", "fileops": "edit"}


def _dispatch_context_policy() -> tuple:
    """(mode, spec_lines) — 정책 `dispatch.context`(prj3#Issue1343 S1). mode off(기본)|shadow|enforce.
    사람 결정 2026-11-11: shadow 비교부터 — 본 판정은 topic 만, 확장 입력은 같은 일을 shadow 로 한 번 더."""
    d = _selection_policy().get("dispatch")
    c = d.get("context") if isinstance(d, dict) else None
    if not isinstance(c, dict) or c.get("mode") not in ("shadow", "enforce"):
        return "off", 3
    n = c.get("spec_lines")
    return c["mode"], (n if isinstance(n, int) and 0 <= n <= 5 else 3)


def dispatch_model(role, override, question, prj, dry_run=False, extra_context=None):
    """배분 몸체 모델 — (별칭, meta). 판정 순서: override > (jev_roles · dry-run 아님) Jev > 직능 기본값(model_for).

    override 의 허용 목록 밖 fable·별칭 밖 값은 ValueError(종전 계약 — 배분 진입이 rc 2 로 거부).
    Jev 경로는 절대 배분을 막지 않는다 — 예외·별칭 밖·fable·빈 응답은 직능 기본값으로 떨어진다(fail-safe).
    selection 이 소진·쿨다운·키 부재로 static 을 돌려주면 그 값은 model_for 와 같다(같은 단일 지점을 감싼다)."""
    static = model_for(role, override)
    if override:
        return static, {"source": "override", "reason": "", "static": static}
    roles = _jev_dispatch_roles()
    if role not in roles and "*" not in roles:
        return static, {"source": "static", "reason": "role_not_enabled", "static": static}
    if not _has_range(role, static):
        # prj3#Issue863_7 — 하한=상한(chief·architect·planner 의 opus, research 의 haiku)이면 Jev 가 고를 것이 없다.
        #   부르면 외부 전송·지연만 든다
        return static, {"source": "static", "reason": "no_range", "static": static}
    if dry_run:
        return static, {"source": "static", "reason": "dry_run", "static": static}
    sel = _selector()
    if sel is None:
        return static, {"source": "static", "reason": "selector_unavailable", "static": static}
    # prj3#Issue1343 — 호출자 힌트(S3)·입력 확장(S1). 추가 인자는 있을 때만 넘긴다(종전 선택기 대역·호출 계약 불변)
    kw = {}
    kind = ROLE_TASK_KIND.get(role or "")
    if kind:
        kw["hints"] = {"task_kind": kind}
    ctx_mode = _dispatch_context_policy()[0] if extra_context else "off"
    ask = "%s\n%s" % (question, extra_context) if ctx_mode == "enforce" else question
    try:
        r = sel(ask, role=role, prj=prj, **kw)
    except Exception as e:  # noqa: BLE001
        return static, {"source": "static", "reason": "selector_error:%s" % type(e).__name__, "static": static}
    if ctx_mode == "shadow":
        # 같은 일을 확장 입력으로 shadow 판정 — corr 로 본 판정과 묶여 원장 jev_conf 차이로 비교된다. 실패는 본 판정에 영향 없다
        try:
            sel("%s\n%s" % (question, extra_context), role=role, prj=prj, force_mode="shadow",
                corr="ctxcmp:%s" % ((r or {}).get("event_id") if isinstance(r, dict) else ""), **kw)
        except Exception:  # noqa: BLE001  # swallow-ok: shadow 비교 실패는 판정·배분에 영향이 없다
            pass
    m = (r or {}).get("model") if isinstance(r, dict) else None
    if m not in MODEL_ALIASES or m == "fable":
        return static, {"source": "static", "reason": "bad_model", "static": static}
    return m, {"source": r.get("source") or "static", "reason": r.get("reason") or "", "static": static,
               "event_id": r.get("event_id")}


# prj3#Issue931 ② — 잘린 배분의 몸체 하한(보조 — 본 대책은 출근 컨텍스트 전문 주입 `checkin_brief`).
#   잘리면 프롬프트엔 머리 + 조회 포인터만 남고, haiku 몸체는 포인터를 따르지 않아 «지시 미수신» defer 했다.
#   selection-arch «판정기는 낮추기만»과의 대조: **하한만** 올린다 — 상한(`fbot.ceilings`, 부재 = 직능 선언 티어) 위로는
#   올리지 않고(research 선언 haiku 는 잘려도 haiku — 올리기는 H:비용), 호출자 명시(`--model`)는 clamp 밖이라 건드리지 않는다.
#   하한 값은 정책 `fbot.cut_floor`(data/model-tier.yml), 부재·별칭 밖이면 sonnet.
CUT_FLOOR_DEFAULT = "sonnet"


def cut_floor_model(role, override, model, meta, cut):
    """(별칭, meta) — 잘린 배분(`cut`)이면 몸체 모델을 하한까지 올린다 (prj3#Issue931 ②).

    상한 규칙은 `_has_range`·selection.py `_clamp_model` 과 같다(ceiling 부재 = 직능 선언 티어). 하한이 상한보다
    높으면 상한이 이긴다(clamp 규칙 ②). 올렸으면 `meta.reason = cut_floor` — 원장 `model_reason` 으로 남는다."""
    meta = dict(meta or {})
    if not cut or override or model not in _TIER_ORDER:
        return model, meta
    fb = _model_tier().get("fbot")
    fb = fb if isinstance(fb, dict) else {}
    lo = fb.get("cut_floor") if fb.get("cut_floor") in _TIER_ORDER else CUT_FLOOR_DEFAULT
    ceilings = fb.get("ceilings") if isinstance(fb.get("ceilings"), dict) else {}
    static = _body_model(role)
    hi = ceilings.get(role) if ceilings.get(role) in _TIER_ORDER else (static if static in _TIER_ORDER else "opus")
    target = lo if _TIER_ORDER.index(lo) <= _TIER_ORDER.index(hi) else hi
    if _TIER_ORDER.index(model) >= _TIER_ORDER.index(target):
        return model, meta
    meta["reason"] = "cut_floor"
    return target, meta


# prj3#Issue1153 — 프로젝트 일일 비용 가드. 폭주 가드(위 judge_demand_guard)는 배분 **건수**만 봐서 하루 182M·272M 몰림을 못 막았다.
#   판정은 hooks/lib/fbot-cost-guard.py 한 곳(일별 캐시·평시 분포 상위 백분위·주간 % 선택 반영). 여기는 소비처 — **차단이 아니라 강등**:
#   발동한 프로젝트의 몸체 모델을 정책 `demote_to`(sonnet) 상한으로 **낮추기만** 한다(올리지 않고, `--model` 명시·직능 하한
#   `fbot.floors` 는 보존). 대기 쪽 소비처는 fbot-inbox `wake_debounced`(비긴급 기상 창 연장). 발동 알림은 (프로젝트, 날짜)당 mq 1회.
#   판정·알림 실패는 전부 종전 동작(가드 결함이 배분·기동을 막지 않는다).
_COST_GUARD_MOD = None
_COST_GUARD_SEND = None      # 테스트 주입 지점 — None 이면 aoa-mq helper


def _cost_guard_mod():
    global _COST_GUARD_MOD
    if _COST_GUARD_MOD is None:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-cost-guard.py")
        spec = importlib.util.spec_from_file_location("fbot_cost_guard", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _COST_GUARD_MOD = mod
    return _COST_GUARD_MOD


def cost_guard_model(role, override, model, meta, cwd):
    """(별칭, meta) — 일일 비용 가드가 발동한 프로젝트면 몸체 모델을 `demote_to` 로 낮춘다 (prj3#Issue1153).

    낮추기만: 이미 같거나 낮은 티어·티어 밖 값(fable)·`--model` 명시(override)는 그대로. 직능 하한(`fbot.floors` — chief opus)이
    `demote_to` 보다 높으면 하한이 이긴다. 낮췄으면 `meta.reason = cost_guard` — 원장 `model_reason` 으로 남는다."""
    meta = dict(meta or {})
    if override or model not in _TIER_ORDER or not cwd:
        return model, meta
    try:
        g = _cost_guard_mod()
        v = g.judge(g.proj_key(cwd))
        if not v["over"]:
            return model, meta
        pol = g.policy()
        fb = _model_tier().get("fbot")
        floors = fb.get("floors") if isinstance(fb, dict) and isinstance(fb.get("floors"), dict) else {}
        target = pol["demote_to"] if pol["demote_to"] in _TIER_ORDER else CUT_FLOOR_DEFAULT
        lo = floors.get(role or "")
        if lo in _TIER_ORDER and _TIER_ORDER.index(lo) > _TIER_ORDER.index(target):
            target = lo
        lowered = _TIER_ORDER.index(model) > _TIER_ORDER.index(target)
        res = g.alert_over(v, f"몸체 모델 {target} 상한으로 강등" if lowered else "몸체 모델은 이미 상한 이하 — 비긴급 기상은 대기",
                           send=_COST_GUARD_SEND)
        if res.startswith("error"):
            print(f"[fbot-lead] 비용 가드 알림 실패(강등은 진행): {res}", file=sys.stderr)
        if not lowered:
            return model, meta
        meta["reason"] = "cost_guard"
        meta["cost_guard"] = v["reason"]
        return target, meta
    except Exception as e:  # noqa: BLE001
        print(f"[fbot-lead] 비용 가드 판정 실패(종전 동작): {type(e).__name__}: {e}", file=sys.stderr)
        return model, meta


def _issue_title(cwd, ident) -> str:
    """Jev 질문용 — 대상 repo 장부의 `## Issue<N>: 제목` 한 줄(없으면 식별자만). 본문은 보내지 않는다.
    `Req<N>` 은 업무 접수대장 Request.md 에서 찾는다 (prj3#Issue1096)."""
    try:
        pat = re.compile(r"^##+\s+%s:\s*(.+)$" % re.escape(ident))
        with open(os.path.join(cwd, _ledger_file(ident)), encoding="utf-8") as fh:
            for line in fh:
                mm = pat.match(line)
                if mm:
                    return "%s: %s" % (ident, re.sub(r"\s*\((등록|해결|접수|완료).*$", "", mm.group(1)).strip())
    except OSError:   # swallow-ok: 원장 파일(Issue.md·Request.md) 부재·읽기 실패 = 제목 없음 — 호출자가 식별자만 쓴다
        pass
    return ident


def _issue_context(cwd, ident, spec_lines=3) -> str:
    """Jev 질문 보강용(prj3#Issue1343 S1) — 대상 repo 장부 이슈 블록의 `* 목적:` 한 줄 + `* 구현 명세:` 첫 N줄.

    전송 범위는 이것뿐이다(상세·결과·나머지 명세는 보내지 않는다). 마스킹·`max_state_chars` 절단은 selection.py 가 한다.
    블록·파일 부재·판독 실패는 빈 문자열 — 배분을 막지 않는다."""
    try:
        head = re.compile(r"^##+\s+%s:" % re.escape(ident))
        nxt = re.compile(r"^#{1,3}\s+\S")
        purpose, spec, in_block, in_spec = "", [], False, False
        with open(os.path.join(cwd, _ledger_file(ident)), encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not in_block:
                    in_block = bool(head.match(line))
                    continue
                if nxt.match(line):
                    break
                m = re.match(r"^\*\s+([^:：]+)[:：]\s*(.*)$", line)   # 최상위 필드 `* 필드: 값`
                if m:
                    in_spec = m.group(1).strip() == "구현 명세"
                    if m.group(1).strip() == "목적" and not purpose:
                        purpose = m.group(2).strip()
                    elif in_spec and m.group(2).strip():
                        spec.append(m.group(2).strip())
                    continue
                if in_spec and line.strip() and len(spec) < spec_lines:
                    spec.append(re.sub(r"^\s*[-*]\s+", "", line).strip())
        out = []
        if purpose:
            out.append("목적: " + purpose)
        if spec:
            out.append("명세: " + "\n".join(spec[:spec_lines]))
        return "\n".join(out)
    except OSError:   # swallow-ok: 장부 파일 부재·읽기 실패 = 문맥 없음 — 호출자는 topic 만으로 판정한다
        return ""


# prj3#Issue1375_4 — 배분 시점 외부 구현 적격 판정 `outer_fit`(설계 _doc_arch/fbot-arch/11-dispatch-state.md «배분 직능 라우팅»).
#   구현 일이 전부 developer 로 가서 «소규모라 직접» 예외로 끝나던 것을, «언제 맡기나» 를 몸체 재량에서 배분 시점 정적 판정 한 곳으로 옮긴다.
#   developer + `--issue` 배분만 계산한다(그 밖은 None). 네 조건이 모두 참이면 fit=true — **비차단**: 배분·완료를 막지 않고 기록·안내만.
#   조정 지점 = 정책 `data/selection.yml` `dispatch.outer_fit.*`(min_files·runner_paths·doc_globs). Jev 는 shadow 기록만(판정에 섞지 않음)
OUTER_FIT_DEFAULTS = {"min_files": 3, "runner_paths": ["tdd/playlist.md", "tdd/run.sh"],
                      "doc_globs": ["*.md", "Issue.md", "_doc_*", "rules/*", "skills/*", "commands/*"]}
OUTER_FIT_ROLE = "developer"
_OUTER_FIT_JUDGE = None   # 테스트 대역 주입 지점 — None 이면 selection.shadow 를 지연 로드한다
# 경로로 읽는 토큰 — 확장자가 있는 파일 이름(디렉터리 접두 선택). URL 안 조각은 앞 글자가 `:`·`/`·단어 문자라 걸리지 않는다
_OUTER_FIT_PATH_RE = re.compile(
    r"(?<![\w/.~:-])((?:~/|/)?(?:[\w.-]+/)*[\w.-]+\.(?:py|sh|bash|zsh|js|mjs|cjs|ts|tsx|jsx|swift|go|rs|java|kt|rb|php|c|h|cc|cpp|hpp|m|mm|cs|lua"
    r"|sql|yml|yaml|json|jsonl|toml|md|html|htm|css|scss|txt|plist|xml))(?![\w])")


def _outer_fit_policy() -> dict:
    """`dispatch.outer_fit` 정책 — 빠진 키는 OUTER_FIT_DEFAULTS. 정책 부재·깨짐도 기본값."""
    d = _selection_policy().get("dispatch")
    of = d.get("outer_fit") if isinstance(d, dict) else None
    out = dict(OUTER_FIT_DEFAULTS)
    if isinstance(of, dict):
        if isinstance(of.get("min_files"), int) and of["min_files"] >= 0:
            out["min_files"] = of["min_files"]
        for k in ("runner_paths", "doc_globs"):
            if isinstance(of.get(k), list):
                out[k] = [str(x) for x in of[k]]
    return out


def _issue_fields(cwd, ident):
    """장부 이슈 블록의 최상위 필드 `{이름: 본문(하위 줄 포함)}` — 블록이 없으면 None. 파일 부재·읽기 실패는 OSError 를 그대로 낸다."""
    head = re.compile(r"^##+\s+%s:" % re.escape(ident))
    nxt = re.compile(r"^#{1,3}\s+\S")
    fields, cur, found = {}, None, False
    with open(os.path.join(cwd, _ledger_file(ident)), encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not found:
                found = bool(head.match(line))
                continue
            if nxt.match(line):
                break
            m = re.match(r"^\*\s+([^:：]+)[:：]\s*(.*)$", line)
            if m:
                cur = m.group(1).strip()
                fields[cur] = fields.get(cur, "") + m.group(2) + "\n"
            elif cur is not None:
                fields[cur] += line + "\n"
    return fields if found else None


def _outer_fit_is_doc(path, globs) -> bool:
    import fnmatch
    p = path.lstrip("~/")
    base = os.path.basename(p)
    return any(fnmatch.fnmatch(p, g) or fnmatch.fnmatch(base, g) or fnmatch.fnmatch(p, "*/" + g) for g in globs)


def _outer_fit_judge():
    if _OUTER_FIT_JUDGE is not None:
        return _OUTER_FIT_JUDGE
    import importlib.util
    spec = importlib.util.spec_from_file_location("_fbot_selection_outer_fit", SELECTION_PY)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.shadow


def outer_fit(cwd, issue, role, prj=None, jev=True):
    """외부 구현 적격 판정 단일 지점 (prj3#Issue1375_4) — `{fit, why:[거짓 조건], files, jev}` 또는 None(해당 없음).

    F1 규모: `* 구현 명세`·`* 상세` 의 코드 파일 경로 수 ≥ min_files 또는 `* plan:` 존재 · F2 러너: repo 에 runner_paths 중 하나 ·
    F3 격리: `_git_top(cwd)` 값 있음 · F4 금지 범위 아님: 언급 경로가 있고 전부 doc_globs 면 거짓.
    이슈 본문을 못 찾으면 fit None · why ["no_issue"]. Jev(`issue.complexity` shadow)는 `jev` 에 라벨만 남긴다 — fit 을 바꾸지 않는다.
    git 조회 등 내부 예외는 그대로 낸다(삼킴은 배분 진입 `dispatch_outer_fit` 몫)."""
    ident = (issue or "").strip()
    if role != OUTER_FIT_ROLE or not _ISSUE_IDENT_RE.match(ident):
        return None
    local = ident.split("#", 1)[-1]                       # prj<N># 접두 — 장부는 대상 repo(cwd) 의 것
    try:
        fields = _issue_fields(cwd, local)
    except OSError:
        fields = None
    if fields is None:
        return {"fit": None, "why": ["no_issue"], "files": 0, "jev": None}
    pol = _outer_fit_policy()
    text = (fields.get("구현 명세") or "") + "\n" + (fields.get("상세") or "")
    paths = sorted(set(_OUTER_FIT_PATH_RE.findall(text)))
    code = [p for p in paths if not _outer_fit_is_doc(p, pol["doc_globs"])]
    top = _git_top(cwd)
    root = top or cwd
    conds = [("F1", len(code) >= pol["min_files"] or bool((fields.get("plan") or "").strip())),
             ("F2", any(os.path.exists(os.path.join(root, rp)) for rp in pol["runner_paths"])),
             ("F3", top is not None),
             ("F4", not (paths and not code))]
    why = [k for k, ok in conds if not ok]
    label = None
    if jev:
        try:                                              # 전송 범위는 배분 모델 판정과 같다 — 제목 + (dispatch.context 켜짐일 때만) 목적·명세 첫 줄들
            _cm, _cn = _dispatch_context_policy()
            r = _outer_fit_judge()("issue.complexity", _issue_title(cwd, local),
                                   static="medium" if conds[0][1] else "simple",
                                   context=(_issue_context(cwd, local, _cn) or None) if _cm != "off" else None, prj=prj)
            label = ((r or {}).get("jev") or {}).get("label")
        except Exception as e:  # noqa: BLE001 — shadow 기록 실패는 판정을 바꾸지 않는다
            _db().swallowed("lead.dispatch.outer_fit.jev", e)
            label = None
    return {"fit": not why, "why": why, "files": len(code), "jev": label}


def dispatch_outer_fit(cwd, ident, ident_kind, role, prj, jev=True):
    """배분 진입 래퍼 — 예외를 내지 않는다. 판정 실패는 `{fit: None, why: ["error:<타입>"]}` + 삼킴 기록 `lead.dispatch.outer_fit`."""
    if ident_kind != "issue":
        return None
    try:
        return outer_fit(cwd, ident, role, prj=prj, jev=jev)
    except Exception as e:  # noqa: BLE001 — 적격 판정이 배분을 막지 않는다
        try:
            _db().swallowed("lead.dispatch.outer_fit", e)
        except Exception:  # noqa: BLE001  # swallow-ok: 삼킴 기록(원장 잠김 등) 실패가 배분을 막지 않는다 — 결과의 why 에 error:<타입> 이 남는다
            pass
        return {"fit": None, "why": ["error:" + type(e).__name__], "files": 0, "jev": None}


def _agent_model_of(worker):
    """워커가 앉은 자리의 결속 agent 가 정한 모델 별칭(prj3#Issue1073) — 없거나 판독 실패는 None."""
    try:
        return _org_mod().seat_agent_model(worker)
    except Exception:
        return None


def _seat_agent_name_of(worker):
    """워커 자리의 결속 agent 이름(해소값, 기본 fbot-<role> 포함) — 없으면 None. 판독 실패도 None 이지만 stderr 1줄을 남긴다 (Issue1248 B · M1)."""
    try:
        return _org_mod().seat_agent_name(worker)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("seat-agent 판독 실패(%s): %s\n" % (worker, e))
        return None


def _role_wants_agentdef(role):
    """직능이 정의(`agents/fbot-<role>.md`)를 기대하는가 — 판정 단일 지점 fbot-org.role_agentdef. 판독 실패는 False + stderr (M1)."""
    try:
        return bool(_org_mod().role_agentdef(role))
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("role_agentdef 판독 실패(%s): %s\n" % (role, e))
        return False


def _body_model(role, override=None, worker=None) -> str:
    """재기동·기상 경로용 — 거부 대신 기본값. 배분은 진입에서 이미 판정했고, 여기서 막으면 몸체가 영영 안 뜬다.
    `worker` 가 결속 agent 자리면 그 agent 의 `model:` 이 직능 기본값을 대신한다(override 가 없을 때 — Issue1073)."""
    am = None if override else _agent_model_of(worker)
    try:
        return model_for(role, override, am)
    except ValueError:
        try:
            return model_for(role, None, am)
        except ValueError:
            return MODEL_FALLBACK


def _role_of(bot_id):
    """원장 bot.role — role 없이 부르는 경로(fbot-inbox 의 wake·resume)의 자동 압축 판정 재료.
    조회 실패는 None(종전 동작 — 플래그 없음)."""
    try:
        con = connect()
        try:
            r = con.execute("SELECT role FROM bot WHERE bot_id=?", (bot_id,)).fetchone()
            return r[0] if r else None
        finally:
            con.close()
    except Exception:
        return None


PUBLISH_APPROVAL_ID_RE = re.compile(r"fbotpapp-[0-9]+-[0-9a-z]+")   # prj3#Issue1043 — 셸 안전 id 형식


def _spawn_commands(worker: str, ident: str, cwd: str, prj, mode: str = "dispatch", prompt: str = "",
                    role=None, disp_id=None, flow=None, model=None, publish_approval=None, isolate=None, effort=None):
    """dispatch 응답의 `next_step` — 워커 몸체를 띄우는 두 형태 (prj3#Issue554).

    * fpm-do: prj 매핑이 있을 때. `FBOT_ID` 가 출근 훅을 켜고 `FBOT_TASK` 가 current_task 를 채운다
      (fpm-do 가 tmux 새 창에 env 를 실어 보낸다 — Issue438·462).
    * Agent: pane 이 없는 형태. `name=<worker>` 로 띄우면 fbot-agent-bind.sh(PreToolUse) 가 결속한다.
    * mode="resume"(prj3#Issue749): 질문에 답이 온 봇의 재기동. `prompt` = 원 작업 + Q&A **한 줄**.
      이슈 변환·완료 감시를 끄고(답을 든 이어하기지 새 이슈 착수가 아니다) 발신자를 막지 않게 --no-wait.
    * prj3#Issue757 — **관리직 대상 배분은 실행 명령으로 바꾸지 않는다.** 종전엔 총괄→팀장 배분도 워커와
      같은 `fpm-do <prj> '<task>'` 였고, fpm-do 가 이슈 번호를 `/issue-fix N` 으로 바꿔 팀장 몸체의 첫
      지시가 «고쳐라» 였다(solo 141건 중 69건의 사유). 대상 role 이 `nonexec` 면 변환을 끄고 지휘 지시문을
      싣는다. 이슈 식별자는 그대로 둔다 — fpm-do 완료 감시는 명령 문자열에서 번호를 뽑는다(변환과 무관).
    * prj3#Issue757 T15 ④ — 관리직 대상이면 **흐름 키**를 env `FBOT_FLOW` 로 싣는다(배분은 배분 id, 기상은
      받은 요청 id). 출근 훅의 bind 가 읽어 몸체에 적는다(몸체 원장). 워커·셸 안전 문자 밖의 값은 싣지 않는다.
    * prj3#Issue1043 — `publish_approval`(원장 publish 승인 id, `dispatch --publish-approved-by` 가 소진한 것)이 있으면 모든
      fpm-do 형태가 `--approve publish --approval-id <id>` 를 싣는다. 위임 세션 안 `--approve` 거부(Issue995)는 fpm-do 가
      이 id 를 `publish-approval-verify` 로 검증할 때만 푼다. id 형식이 셸 안전 문자 밖이면 싣지 않는다.
    * prj3#Issue1191 — `isolate`(격리 이름 `iso-…`, `dispatch --isolate`)가 있으면 **워커 배분 형태에만** 네이티브 격리를 싣는다:
      fpm-do 는 env `FBOT_WORKTREE`(fpm-do 가 `claude --worktree <이름>` 으로), Agent 는 `isolation='worktree'`.
      worktree 생성·cwd 는 네이티브 몫 — 여기서 만들지 않는다(prj3#Issue1193 D7). 이름이 셸 안전 형식 밖이면 싣지 않는다.
    * prj3#Issue849 — **모든 형태에 몸체 모델**을 싣는다: fpm-do 는 env `FBOT_MODEL`(fpm-do 가 `--model` 플래그로),
      Agent 는 `model=`. `model` 인자는 배분 override 이고, 판정은 `_body_model`(role 없으면 원장 role) 한 곳이다.
    """
    task = (ident or "")[:120].replace("'", "'\\''")   # 표시용(FBOT_TASK) — 자른 뒤 이스케이프(역순이면 인용이 깨진다)
    nonexec = mode == "dispatch" and _is_nonexec(role)
    fk = flow or (disp_id if nonexec else None)
    fenv = f"FBOT_FLOW={fk} " if fk and FLOW_KEY_RE.match(fk) and _is_nonexec(role) and _multibody_on() else ""
    # Issue779_3 — 자동 압축 판정만 원장 role 로 보강한다(지휘 지시문 판정 `nonexec` 는 종전대로 role 인자만)
    aenv = ""
    if prj is not None and MANAGER_AUTOCOMPACT and _AUTOCOMPACT_RE.fullmatch(MANAGER_AUTOCOMPACT) \
            and _is_nonexec(role or _role_of(worker)):
        aenv = f"FBOT_AUTOCOMPACT={MANAGER_AUTOCOMPACT} "
    # prj3#Issue1047_1 — 기동 줄 예산(prj3#Issue824 fit_line)은 은퇴했다. 프롬프트 몫은 PROMPT_BUDGET(가독 상한) 하나다
    pa = (f"--approve publish --approval-id {publish_approval} "
          if publish_approval and PUBLISH_APPROVAL_ID_RE.fullmatch(publish_approval) else "")   # prj3#Issue1043
    mdl = _body_model(role or _role_of(worker), model, worker)              # Issue849 — 별칭만 나온다(셸 안전)
    if mode == "wake" and not model:                                         # Issue1151 — 기상 시범(대상 팀·기간 한정)
        mdl = wake_pilot_model(worker, role or _role_of(worker)) or mdl
        mdl = cost_guard_model(role or _role_of(worker), None, mdl, {}, cwd)[0]       # Issue1153 — 일일 비용 가드(강등)
    menv = f"FBOT_MODEL={mdl} "
    # prj3#Issue1350_7 — 승급 사다리 칸의 effort. fpm-do 가 `claude --effort` 플래그로 바꾼다(env 상속 금지 — 모델과 같은 이유).
    #   별칭만 싣는다(셸 기동 줄 — 주입 방지). FBOT_MODEL 바로 뒤에 붙여 «FBOT_ID=… FBOT_TASK=» 머리 계약을 지킨다
    if effort and effort in _esc().ALLOWED_EFFORTS:
        menv += f"FBOT_EFFORT={effort} "
    # 이슈가 아닌 topic 워커 배분은 fpm-do 변환을 끈다 — topic 이 `/issue-*` 로 바뀌는 것은 오변환이다(resolve_cmd 가
    #   `ioreg`·`fixture` 같은 부분 문자열에 걸린다 — 🌱 후보). 변환 몫은 이슈형 식별자 배분에만 잡는다.
    topic_worker = mode == "dispatch" and not nonexec and not _ISSUE_IDENT_RE.match((ident or "").strip())
    # prj3#Issue931 — 잘림 판정 단일 지점. 실제로 실린 프롬프트(마지막 fit)가 원문 한 줄과 다르면 잘린 것이다.
    #   출근 훅(checkin_brief)·몸체 하한(cut_floor_model)이 이 값을 읽는다 — 바이트 셈 사본을 따로 두지 않는다
    _cut = {"v": False}

    def _fit(text, ref, r, hint=None):
        s = fit_prompt(text, ref, r, hint=hint)
        _cut["v"] = s != " ".join((text or "").split())
        return s
    if nonexec:
        did = f" {disp_id}" if disp_id else ""
        # prj3#Issue824 — 지휘 지시문 꼬리는 짧게(«명세는 Issue.md» 는 팀장 매뉴얼이 이미 가리킨다)
        head, tail_ = f"[지휘{did}] ", " — 직접 수행 금지·지휘만"
        room = PROMPT_BUDGET - len((head + tail_).encode("utf-8"))

        def _cmd(r):
            body = _fit(ident, disp_id, r)
            # prj3#Issue849 — 잘리면 전문 조회 줄(`topic <배분id>`)이 id 를 이미 싣는다 → 머리표의 id 중복(32B)을 뺀다
            h = "[지휘] " if disp_id and body != " ".join((ident or "").split()) else head
            return h + body + tail_
        raw = _cmd(room)
    else:
        raw = _fit(ident, disp_id, PROMPT_BUDGET)
    agent_prompt = _sq(raw)                                                  # prj3#Issue786_1 — 가독 상한(prj3#Issue1047_1)
    # prj3#Issue1279 — 질문 답 재기동(resume)도 **같은 격리 worktree** 로 띄운다. 종전엔 dispatch 형태에만 실려 재기동 몸체가 격리 밖
    #   본 트리에서 돌았다(워커가 격리 브랜치에 쌓던 작업과 갈라진다). 관리직(nonexec)은 격리 대상이 아니다 — resume 은 role 로 다시 판정한다
    _nx_iso = nonexec if mode == "dispatch" else (mode == "resume" and _is_nonexec(role or _role_of(worker)))
    _iso_ok = bool(isolate) and mode in ("dispatch", "resume") and not _nx_iso and _isolation().safe_name(isolate)   # prj3#Issue1191
    _iso_agent = "isolation='worktree', " if _iso_ok and mode == "dispatch" else ""
    # Issue1248 B — 자리 해소값이 직능 정의(fbot-*)면 Agent 도구가 그 정의로 띄운다(launch-flags --agent 와 같은 이름)
    _seat_agent = _seat_agent_name_of(worker)
    _sub = f"subagent_type='{_seat_agent}', " if _seat_agent and _seat_agent.startswith("fbot-") else ""
    out = {"agent": f"Agent(name='{worker}', model='{mdl}', {_sub}{_iso_agent}prompt='{agent_prompt} — cwd {cwd}')"}
    # prj3#Issue1372_6 1단계 — 호스트 기동(Orca 창)용 구조화 명세. 셸 문자열(fpm_do)을 다시 파싱하지 않게 같은 값을 따로 싣는다.
    #   `gaps` = fpm-do 기동 줄은 싣는데 호스트 기동(결속 env·권한·모델·세션 이름·프롬프트만 운반 — prj3#Issue1372_11)이 못 싣는 것 — 하나라도 있으면 `_spawn_route` 가 fpm-do 로 간다
    #   (진입 시 분기 — 수단을 몰래 바꾸는 «실패 시 전환» 이 아니다). 권한 등급·직능 정의는 기동 시점에 `_spawn_route` 가 더한다
    _gaps = ([g for g, on in (("publish_approval", pa), ("effort", "FBOT_EFFORT=" in menv), ("autocompact", aenv),
                              ("flow", fenv), ("isolate", _iso_ok)) if on])

    def _hl(text, no_transform, no_watch):
        # fbot_task — fpm-do 줄의 FBOT_TASK 와 같은 표시값(인용 전 원문). Orca 기동 줄이 결속 env 로 싣는다(prj3#Issue1372_11)
        return {"prj": prj, "worker": worker, "task": text, "model": mdl, "fbot_task": (ident or "")[:120],
                "no_transform": no_transform, "no_watch": no_watch, "gaps": list(_gaps)}
    if prj is not None and nonexec:
        out["fpm_do"] = (f"FBOT_ID={worker} {fenv}{aenv}{menv}FBOT_TASK='{task}' PM_DO_NO_TRANSFORM=1 "
                         f"fpm-do {pa}{prj} '{agent_prompt}'")
        out["run"] = "fpm_do"
        out["host_launch"] = _hl(raw, True, False)
    elif prj is not None and mode == "resume":
        _rbody = _fit(prompt or ident, disp_id, PROMPT_BUDGET)
        body = _sq(_rbody)                                          # prj3#Issue786_1
        renv = f"FBOT_WORKTREE={isolate} " if _iso_ok else ""      # prj3#Issue1279 — 격리 배분의 재기동은 같은 worktree(fpm-do 가 claude --worktree 로)
        out["fpm_do"] = (f"FBOT_ID={worker} {fenv}{aenv}{menv}FBOT_TASK='{task}' {renv}PM_DO_NO_TRANSFORM=1 PM_DO_NO_WATCH=1 "
                         f"fpm-do --no-wait {pa}{prj} '{body}'")
        out["run"] = "fpm_do"
        out["host_launch"] = _hl(_rbody, True, True)
    elif prj is not None and mode == "wake":
        # prj3#Issue734 — 인박스 기상. 이슈 작업이 아니므로 /issue-fix 변환·완료 감시를 끄고,
        #   요청 발신자(send)가 블로킹되지 않게 --no-wait. 출근 훅(FBOT_ID)이 인박스를 주입한다.
        #   prj3#Issue1047_1 — 종전 `[:120]` 선절단은 안내 없이 잘랐다(잘림 note 는 기동 줄 예산이 낼 때만 붙었다).
        #   자르기는 _fit 한 곳 — PROMPT_BUDGET 을 넘을 때만 자르고 인박스 조회 명령을 붙인다
        wtask = _sq(_fit(ident or "", None, PROMPT_BUDGET, f"{INBOX_CMD} {worker}"))
        out["fpm_do"] = (f"FBOT_ID={worker} {fenv}{aenv}{menv}FBOT_TASK='{task}' PM_DO_NO_TRANSFORM=1 PM_DO_NO_WATCH=1 "
                         f"fpm-do --no-wait {pa}{prj} '{wtask}'")
        out["run"] = "fpm_do"
    elif prj is not None:
        ntx = "PM_DO_NO_TRANSFORM=1 " if topic_worker else ""
        # Issue849 — FBOT_MODEL 은 FBOT_TASK 뒤에 — 워커 명령이 `FBOT_ID=… FBOT_TASK=` 로 시작하는 계약(fbot-manager-smoke E3)
        wenv = f"FBOT_WORKTREE={isolate} " if _iso_ok else ""           # prj3#Issue1191 — 네이티브 격리(fpm-do 가 claude --worktree 로)
        out["fpm_do"] = f"FBOT_ID={worker} FBOT_TASK='{task}' {menv}{wenv}{ntx}fpm-do {pa}{prj} '{agent_prompt}'"
        out["run"] = "fpm_do"
        out["host_launch"] = _hl(raw, bool(ntx), False)
    else:
        out["run"] = "agent"
        _rl = role or _role_of(worker)
        if not _seat_agent and _rl and _role_wants_agentdef(_rl):
            # Issue1248 B M1 — 정의가 기대되는데 자리 agent 가 해소되지 않는다: Agent 는 종전 형태로 뜨되 경고를 싣는다
            out["warning"] = "정의 부재 — agentdef sync --role %s 필요 (직능 정의가 기대되는데 자리 agent 가 해소되지 않음)" % _rl
        if _iso_ok:                               # prj3#Issue1222 — Agent 격리 worktree 는 --cwd 가 아니라 배분자 세션 repo 에 생긴다
            out["isolate_note"] = ("worktree 는 배분자 세션 repo 의 .claude/worktrees/agent-<agentId> 에 생긴다(--cwd 무관) — "
                                   "회수는 `isolation collect --worktree agent-<agentId>` 필수")
    out["prompt_cut"] = _cut["v"]                # prj3#Issue931 — 실린 프롬프트(마지막 fit)가 잘렸나
    return out


def prompt_cut(worker, ident, cwd, prj, role, disp_id, model=None) -> bool:
    """배분 지시가 기동 줄 예산으로 잘리나 — 판정 단일 지점 (prj3#Issue931).

    `_spawn_commands` 를 그대로 돌려 `prompt_cut` 을 읽는다(바이트 셈 사본을 만들지 않는다 — 기동이 쓰는 함수가 곧 판정).
    인자는 dispatch·spawn 이 `_spawn_commands` 에 넘기는 값 그대로다. 원장에서 다시 판정할 때 모델은 payload
    `model_override or model`(cmd_spawn 과 같다). 판정 불가(예외)는 False — 모르면 종전 동작(포인터만)이다."""
    try:
        return bool(_spawn_commands(worker, ident or "", cwd or "", prj, role=role, disp_id=disp_id,
                                    model=model).get("prompt_cut"))
    except Exception:  # noqa: BLE001 — 판정 보조 경로가 배분·출근을 막지 않는다
        return False


# prj3#Issue931 ① — 잘린 배분 지시의 전문을 출근 컨텍스트에 싣는다. 잘리면 몸체는 머리 + 조회 포인터만 받는데, 포인터를
#   따르지 않는 몸체(haiku)는 «지시 미수신» defer 했고 sonnet 몸체는 산출 0 거짓 완료를 냈다(prj42 scout
#   `fbotdisp-1791106489-a06b18f6`). 출근 훅(fbot-checkin.sh)이 `checkin-brief` 로 부른다 — 실패는 훅이 버린다(fail-open).
#   ⚠️ Claude Code 는 훅 주입 문자열이 10,000자를 넘으면 파일 + 앞 2,000자 미리보기로 바꾼다(전문이 다시 포인터가 된다).
#   이 절의 몫이 CHECKIN_BRIEF_MAX, 출근 컨텍스트 전체 상한은 fbot-checkin.sh `FBOT_CHECKIN_CTX_MAX`(기본 8,000 — 형제
#   SessionStart 훅 몫을 남긴다). 전체 상한과 부딪치면 훅이 인박스·kv·매뉴얼을 먼저 뺀다 — topic 우선.
CHECKIN_BRIEF_MAX = 6000
INBOX_CMD = f"python3 {HOOKS_GUIDE}/fbot-inbox.py inbox --bot-id"   # prj3#Issue1026 — wake 잘림 안내(요청 전문)
QA_CMD = f"python3 {HOOKS_GUIDE}/fbot-inbox.py qa --id"   # fbot-inbox `_resume_prompt` 가 남기는 포인터와 같은 명령


def _clip(text: str, room: int, pointer: str) -> str:
    """글자 수 상한 — 넘치면 자르고 조회 포인터 한 줄을 붙인다(최후 수단 — 6,000자 넘는 지시는 드물다)."""
    if len(text) <= room:
        return text
    note = f"\n… (출근 주입 상한 {room}자 — 나머지: {pointer})"
    return text[:max(room - len(note), 0)].rstrip() + note


# prj3#Issue929 — topic 배분의 «완료 보고» 안내. sweep 은 topic 배분을 산출 증적(명시 status·`--expect` 산출·배분 뒤 커밋)이
#   있어야 completed 로 닫는다(`topic_evidence`). 워커가 보고 방법을 모르면 커밋 없는 조회·검토 배분이 전부 «완료 미확인» 으로
#   배분자 인박스에 오른다 — 매뉴얼(data/fbot/manuals/) 대신 출근 컨텍스트에서 그 배분에 맞춰 알린다(잘림과 무관하게 항상).
REPORT_CMD = f"python3 {HOOKS_GUIDE}/fbot-inbox.py defer"   # fbot-inbox `defer` 서브커맨드 — `--status`·`--body`·`--from-bot`
REPORT_EXPECT_SHOW = 5


def report_guide(bot_id: str, chosen: dict) -> str:
    """topic 배분 몸체에 싣는 «완료 보고» 안내(머리 + 2~3줄) — 이슈 배분·topic 없는 배분은 빈 문자열.
    `--from-bot` 을 명시한다 — 수동 결속 몸체에는 `FBOT_ID` env 가 없을 수 있다(defer 의 기본값)."""
    if (chosen or {}).get("ident_kind") != "topic" or not (chosen.get("issue") or "").strip():
        return ""
    jid = chosen.get("_id") or "?"
    lines = [f"## 완료 보고 — `{jid}` (prj3#Issue929)", "",
             f"끝나면 `{REPORT_CMD} --from-bot {bot_id} --status done --body '<산출 경로·커밋 해시 요약>'`, "
             f"못 끝냈으면 같은 명령을 `--status incomplete` 로 올린다.",
             "보고 없이 퇴근하면 이 배분은 «완료 미확인»(blocked)으로 배분자에게 올라간다 — 증적은 명시 status·선언 산출·"
             "배분 뒤 커밋 해시뿐이다(본문에 적은 경로는 증적이 아니다).",
             "커밋은 `python3 ~/.claude/sh/issue-tx.py commit --issues <N> -m … <내 파일>` 로만"
             "(업무 접수대장 `Request.md` 는 git 미추적이라 커밋하지 않는다 — prj3#Issue1096) — 맨 `git add Issue.md`·"
             "`git commit -a`·`git add -A`·`git add .` 는 남의 미커밋분을 쓸어담아 봇 몸체에서 거부된다(prj3#Issue1000)."]
    expect = [p for p in (chosen.get("expect") or []) if isinstance(p, str) and p]
    if expect:
        more = len(expect) - REPORT_EXPECT_SHOW
        lines.append("선언 산출(`--expect`) — 실재하고 배분 뒤 갱신돼야 완료다: "
                     + " · ".join(f"`{p}`" for p in expect[:REPORT_EXPECT_SHOW])
                     + (f" 외 {more}개" if more > 0 else ""))
    return "\n".join(lines)


# prj3#Issue1081 ⓑ — 상위 지시 상속. 팀장이 총괄 지시를 «Issue1078» 한 줄 topic 으로 줄여 워커에 배분하면 상위의 검증·금지
#   조항(tdd 전체 실행·push 금지·비밀 점검·이슈 등록)이 워커에 닿지 않는다(실측 1078: 워커 payload.issue == "Issue1078" →
#   tdd 14 회귀 행 미실행). dispatch 가 상위 배분 topic + 연결 요청 본문을 **지시서 파일**(저장소 안)로 상속하고, 출근 컨텍스트가
#   그것을 싣는다. 기동 줄 예산(1000B)은 지시서 경로 포인터로 우회한다. 누락 조항은 검출해 payload.brief_missing 에 남긴다.
BRIEF_KEYWORDS = ("금지", "비밀", "이슈 등록", "push", "회귀")
# prj3#Issue1268 — 회귀 러너 명령 키워드는 고정 `tdd/run.sh` 가 아니라 repo 가 선언한 러너(ex) `tdd/run-playlist.sh`)까지 — 검출된 토큰 그대로 보고
BRIEF_RUNNER_RE = re.compile(r"tdd/[\w.-]+\.(?:sh|py)")
BRIEF_CLAUSE_TAIL = "(상위 지시에 더 구체적인 검증 조항이 있으면 그쪽이 우선)."
BRIEF_INLINE_MAX = 2500   # 출근 컨텍스트에 싣는 지시서 글자 상한 — 넘치면 경로 포인터


def regress_cmd(repo):
    """대상 repo 의 «변경이 닿는 회귀 행» 명령 — 해석 단일 지점 (prj3#Issue1268).

    ① `tdd/playlist.md` frontmatter `regress_changed:` 선언값(따옴표·인라인 주석 제거) ② 없고 `tdd/run.sh` 가 있으면
    `bash tdd/run.sh --changed`(prj3 러너) ③ 둘 다 없으면 None. 종전엔 모든 prj 에 ② 를 강제해 타 repo 워커가 없는 명령을 지시받았다."""
    if not repo:
        return None
    pl = os.path.join(repo, "tdd", "playlist.md")
    try:
        with open(pl, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
    except OSError:
        lines = []
    if lines and lines[0].strip() == "---":
        for ln in lines[1:]:
            if ln.strip() == "---":
                break
            mm = re.match(r"regress_changed\s*:\s*(.*)$", ln)
            if mm:
                v = mm.group(1).strip()
                if v[:1] in ("'", '"') and v[0] in v[1:]:
                    v = v[1:v.index(v[0], 1)]
                else:
                    v = re.split(r"\s+#", v, 1)[0].strip()
                if v:
                    return v
    if os.path.isfile(os.path.join(repo, "tdd", "run.sh")):
        return "bash tdd/run.sh --changed"
    return None


def default_clause(repo) -> str:
    """지시서 «기본 완료 조항» — `regress_cmd(repo)` 결과로 만든다 (prj3#Issue1268). 러너가 없으면 없는 명령을 지시하지 않는다."""
    cmd = regress_cmd(repo)
    if cmd:
        return f"완료 전 영향받는 기존 회귀 행을 실행한다 — `{cmd}` green 확인 후 보고" + BRIEF_CLAUSE_TAIL
    return ("이 repo 에 재생목록 러너 없음 — 이슈 `* 구현 명세` 의 검증 명령을 실행해 green 확인 후 보고" + BRIEF_CLAUSE_TAIL)


def target_repo(payload, base=None):
    """배분의 대상 repo 루트 (prj3#Issue1268) — ① `payload.prj` → `projects/<N>` 경로(기존 prj 해석 경로) ② `payload.cwd` 의
    git 루트(.git 이 있는 가장 가까운 상위) ③ cwd 그대로 · 아무것도 없으면 None."""
    pl = payload or {}
    prj = pl.get("prj")
    if prj not in (None, ""):
        if base is None:
            base = pm_projects_dir()
        if base:
            entry = os.path.join(base, str(prj))
            try:
                with open(entry, encoding="utf-8") as fh:
                    raw = fh.read().strip()
            except OSError:
                raw = ""
            if raw:
                root = os.path.expanduser(raw.splitlines()[0].strip())
                if os.path.isdir(root):
                    return root
    cwd = pl.get("cwd")
    if not cwd:
        return None
    cwd = os.path.expanduser(cwd)
    d = cwd
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return cwd
        d = up


def _brief_dir() -> str:
    """🧪 FBOT_BRIEF_DIR 는 테스트 주입구(실 data 오염 방지)."""
    return os.environ.get("FBOT_BRIEF_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "data", "fbot", "dispatch-brief")


def upstream_sources(con, payload: dict, ident: str, request_id=None) -> list:
    """상속할 상위 지시 `[(출처 라벨, 본문)]` — 배분자의 `--note` 지시 본문 + 상위 배분 topic(워커 topic 과 다를 때) + 연결 요청 본문(이 배분의 `--request`·
    상위 배분의 request_id). 상위가 없으면 빈 목록(추정하지 않는다)."""
    out, seen = [], set()

    def add(label, text):
        t = (text or "").strip()
        if t and t != (ident or "").strip() and t not in seen:
            seen.add(t); out.append((label, t))

    add("배분자 지시 본문 (`dispatch --note`, prj3#Issue1178)", (payload or {}).get("note"))
    rids = [request_id]
    parent = (payload or {}).get("parent_dispatch_id")
    if parent:
        r = con.execute("SELECT payload FROM job WHERE id = ? AND kind = ?", (parent, JOB_KIND)).fetchone()
        if r:
            ppl = json.loads(r[0] or "{}")
            add(f"상위 배분 지시 `{parent}`", ppl.get("issue"))
            rids.append(ppl.get("request_id"))
    for rid in rids:
        if not rid:
            continue
        r = con.execute("SELECT payload FROM job WHERE id = ?", (rid,)).fetchone()
        if r:
            add(f"연결 요청 본문 `{rid}`", json.loads(r[0] or "{}").get("body"))
    return out


def brief_missing(topic: str, sources: list) -> list:
    """상위 지시에는 있고 워커 topic 에는 없는 조항 키워드 — 누락 검출(경고용, 거부하지 않는다)."""
    up = "\n".join(t for _, t in sources)
    runners = list(dict.fromkeys(BRIEF_RUNNER_RE.findall(up)))   # prj3#Issue1268 — 선언 러너도 검출(토큰 그대로)
    return [k for k in runners + list(BRIEF_KEYWORDS) if k in up and k not in (topic or "")]


def write_brief(job_id: str, ident: str, sources: list, repo=None) -> str:
    """지시서 파일을 쓰고 경로를 돌려준다(배분 id 가 파일명 — 재호출 멱등). `repo` 는 기본 완료 조항의 회귀 명령을
    해석할 대상 repo 루트(`target_repo(payload)`, prj3#Issue1268) — None 이면 «러너 없음» 조항."""
    d = _brief_dir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"{job_id}.md")
    parts = [f"# 상위 지시 상속 — `{job_id}` · `{ident}` (prj3#Issue1081)", "",
             "배분 topic 은 요지만 담는다. 아래는 상위(총괄·팀장) 원문이다 — **topic 에 없는 조항(검증·금지·등록)도 이것을 따른다**.", ""]
    for label, text in sources:
        parts += [f"## {label}", "", text, ""]
    parts += ["## 기본 완료 조항", "", default_clause(repo), ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return path


def brief_section(chosen: dict) -> str:
    """출근 컨텍스트 «상위 지시 상속» 절 — payload.brief_path 의 지시서(상한 `BRIEF_INLINE_MAX`, 넘치면 경로 포인터)."""
    bp = (chosen or {}).get("brief_path")
    if not bp:
        return ""
    try:
        with open(bp, encoding="utf-8") as f:
            txt = f.read().strip()
    except OSError:
        return f"## 상위 지시 상속 (prj3#Issue1081)\n\n지시서를 읽지 못했다 — 경로: {bp}"
    if len(txt) > BRIEF_INLINE_MAX:
        txt = txt[:BRIEF_INLINE_MAX].rstrip() + f"\n… (상한 {BRIEF_INLINE_MAX}자 — 전문: {bp})"
    else:
        txt += f"\n\n(지시서 전문 경로: {bp})"
    return "## 상위 지시 상속 (prj3#Issue1081)\n\n" + txt


_HR_MOD = None


def _hr_mod():
    """fbot-hr-gate.py — 외부 엔진 배정 판정 단일 지점(`outer_brief`, prj3#Issue1245)을 재사용한다."""
    global _HR_MOD
    if _HR_MOD is None:
        import importlib.util as _il
        _sp = _il.spec_from_file_location("fbot_hr_gate", HR_GATE_PY)
        _hm = _il.module_from_spec(_sp); _sp.loader.exec_module(_hm)
        _HR_MOD = _hm
    return _HR_MOD


# prj3#Issue1283 ③ — 이슈 배분 착수 절차. 워커(haiku)가 «`tdd/playlist.md` 없음·🚧 미등록» 을 착수 게이트로 들어 질문으로 끝났다(1279 ①·1283 실측).
#   위임문 첫 줄(`fpm-do` 의 «Issue.md 의 IssueN … 을 구현한다»)은 저장소 밖이고 `^Issue\d+$` 원문에만 붙으므로, 이 저장소가 소유하는 출근 컨텍스트에 싣는다
START_CLAUSE = ("## 착수 절차 (prj3#Issue1283)\n\n"
                "`🚧 진행중` 이동과 `tdd/playlist.md` 부재 시 생성은 **위임 범위 안**이다 — 묻지 말고 진행한다(착수 게이트를 이유로 질문·중단 금지). "
                "`(!)` 제목·depends 미충족처럼 명세가 막는 경우만 사유와 함께 보고한다.")


def start_section(chosen) -> str:
    """출근 컨텍스트 «착수 절차» 절 (prj3#Issue1283 ③) — 이슈형 식별자 배분에만. topic 배분·배분 없음은 빈 문자열."""
    ident = ((chosen or {}).get("issue") or "").strip()
    return START_CLAUSE if ident and _ISSUE_IDENT_RE.match(ident) else ""


def outer_section(chosen) -> str:
    """출근 컨텍스트 «외부 엔진 배정» 절 (prj3#Issue1245) — 판정은 인사 게이트 `outer_brief` 한 곳. 배정 없음·판정 실패는 빈 문자열
    (출근을 막지 않는다 — 실패는 삼킴 기록)."""
    role = (chosen or {}).get("role")
    if not role:
        return ""
    try:
        _of = (chosen or {}).get("outer_fit")              # prj3#Issue1375_4 — 배분 시점 적격(true 일 때만 1줄)
        return _hr_mod().outer_brief(role, fit=isinstance(_of, dict) and _of.get("fit") is True)
    except Exception as e:  # noqa: BLE001 — 배정 안내가 출근을 막지 않는다
        _db().swallowed("lead.checkin.outer", e)
        return ""


def outer_status(con, c) -> str:
    """팀장 완료 수령 시 그 배분의 외부 엔진 상태 한 줄 — 호출 n / 예외 사유 / 무응답 (prj3#Issue1270).

    기간 = 그 배분 생성 이후, 봇 = 배분 워커. 판정은 인사 게이트 `outer_line` 한 곳. 배정 없는 직능·판정 실패는 빈 문자열 —
    **표시일 뿐 완료 처리를 막지 않는다**(비차단 — Claude 가 메인). 실패는 삼킴 기록."""
    try:
        wid, role, jid = (c or {}).get("worker_bot_id"), (c or {}).get("role"), (c or {}).get("job_id")
        if not (wid and role and jid):
            return ""
        row = con.execute("SELECT created_at FROM job WHERE id = ?", (jid,)).fetchone()
        if row is None:
            return ""
        return _hr_mod().outer_line(wid, role, row[0])
    except Exception as e:  # noqa: BLE001 — 표시가 종결을 막지 않는다
        _db().swallowed("lead.outer.status", e)
        return ""


def checkin_brief(con, bot_id, flow=None, hint=None, limit: int = CHECKIN_BRIEF_MAX) -> dict:
    """출근 컨텍스트의 «배분 지시 전문»·«완료 보고» 절 — `{text, job_id, topic_cut, qa, report_guide}` (prj3#Issue931·929).

    * 이 몸체의 배분 = fbot-state `worker_dispatch`(출근 훅 `set-task --from-dispatch` 와 같은 단일 지점 —
      몸체 흐름 `FBOT_FLOW` > `FBOT_TASK` 가 가리키는 이슈 > 미종결 정확히 1건, 못 가르면 고르지 않는다)
    * topic 전문(payload.issue)을 싣는 때: 기동 시와 같은 판정(`prompt_cut`)으로 잘렸거나, 질문답 재개(payload.qa)라
      재개 지시가 원 작업을 요지로만 실었을 때(fbot-inbox `_resume_prompt` — 원 작업 50자·답 100자·질문 0자)
    * 질문·답 원문: payload.qa 마다 질문은 fbot-inbox `qa`(재개 지시의 포인터가 가리키는 그 조회 — 원문), 실패하면 payload
      사본(500자). 답은 payload 의 원문
    * 상한 `limit`(글자) 안에서 topic 이 먼저다 — 질문·답은 남은 몫, 넘치면 오래된 것부터 뺀다
    * prj3#Issue929 — topic 배분이면 **항상** 맨 뒤에 «완료 보고» 안내(`report_guide`)를 붙인다. 잘림·질문답이 없으면 안내만
      낸다(전문 없음). 안내 몫은 `limit` 에서 먼저 뺀다(전문이 상한에 닿아도 안내는 잘리지 않는다). 이슈 배분·배분 없음은 종전대로 빈 출력
    """
    empty = {"text": "", "job_id": None, "topic_cut": False, "qa": 0, "report_guide": False}
    sm = _state_mod()
    if sm is None:
        return empty
    chosen, _cands = sm.worker_dispatch(con, bot_id, hint=hint, flow=flow)
    if not chosen:
        return empty
    jid = chosen.get("_id")
    topic = (chosen.get("issue") or "").strip()
    guide = report_guide(bot_id, chosen)
    _ss = start_section(chosen)
    if _ss:                                        # prj3#Issue1283 ③ — 이슈 배분 착수 절차(🚧 이동·playlist 생성은 위임 범위 안)
        guide = _ss + ("\n\n" + guide if guide else "")
    _bs = brief_section(chosen)
    if _bs:                                        # prj3#Issue1081 — 상위 지시 상속 절(이슈 배분 포함). 안내와 같은 몫으로 먼저 뺀다
        guide = _bs + ("\n\n" + guide if guide else "")
    _os = outer_section(chosen)
    if _os:                                        # prj3#Issue1245 — 인사 외부 엔진 배정(이슈 배분 포함). 맨 뒤 — 안내와 같은 몫
        guide = (guide + "\n\n" if guide else "") + _os
    cut = prompt_cut(bot_id, topic, chosen.get("cwd") or "", chosen.get("prj"), chosen.get("role"), jid,
                     chosen.get("model_override") or chosen.get("model"))
    qa = [e for e in chosen["qa"] if isinstance(e, dict)] if isinstance(chosen.get("qa"), list) else []
    if not topic or (not cut and not qa):
        return dict(empty, job_id=jid, text=guide, report_guide=bool(guide))
    limit = limit - (len(guide) + 2 if guide else 0)   # 안내 몫을 먼저 뺀다 — 아래 전문·질문답이 남은 몫을 나눈다
    why = ("기동 지시(`-p`)는 기동 줄 바이트 예산으로 **잘렸다**" if cut
           else "질문 답변 재개 지시는 원 작업을 **요지로만** 실었다")
    text = _clip(f"## 배분 지시 전문 — `{jid}` (prj3#Issue931)\n\n{why}. 아래가 원장 정본(배분 payload) 전문이다 — "
                 f"잘린 지시·조회 포인터가 아니라 **이것을 따른다**.\n\n{topic}", limit, f"{TOPIC_CMD} {jid}")
    if qa:
        try:
            ib = _inbox_mod()
        except Exception:  # noqa: BLE001 — 원문 조회 실패는 payload 사본으로
            ib = None
        blocks = []
        for e in qa:
            qid = e.get("qid") or ""
            q = e.get("q") or ""
            try:
                r = ib.qa(qid) if (ib is not None and qid) else None
                if r and r.get("ok") and r.get("question"):
                    q = r["question"]
            except Exception as e:  # noqa: BLE001 — 질문 원문 조회 실패 시 e["q"] 로 간다. 조회가 죽은 사실은 남긴다(prj3#Issue1188)
                _db().swallowed("lead.digest.qa-lookup", e)
            st = "답" if (e.get("status") or "done") == "done" else "답하지 않기로 함"
            blocks.append(f"### `{qid or '?'}` — {st}\n\n- 질문: {q}\n- 답: {e.get('a') or ''}")
        qhead = ("\n\n## 질문·답 원문 — 이 배분에서 받은 답 (prj3#Issue931)\n\n재개 지시는 답 요지만 싣는다 — "
                 "아래가 원장 원문이다(마지막이 최근).")
        room = limit - len(text)
        dropped = 0
        while len(blocks) > 1 and len(qhead) + len("\n\n".join(blocks)) + 80 > room:
            blocks.pop(0)                                   # 오래된 것부터 — 최근 답이 이 재개의 이유다
            dropped += 1
        if dropped:
            qhead += f" 앞선 {dropped}건은 상한으로 생략 — `{QA_CMD} <질문 id>`"
        if room > 0:
            text += _clip(qhead + "\n\n" + "\n\n".join(blocks), room, f"{QA_CMD} {qa[-1].get('qid') or '?'}")
    if guide:
        text += "\n\n" + guide
    return {"text": text, "job_id": jid, "topic_cut": cut, "qa": len(qa), "report_guide": bool(guide)}


def cmd_checkin_brief(args) -> int:
    """출근 훅 전용 (prj3#Issue931·929) — 이 몸체 배분의 지시 전문·완료 보고 절을 평문으로(실을 것이 없으면 빈 출력).
    흐름·단서는 출근 훅과 같은 env(`FBOT_FLOW`·`FBOT_TASK`)에서 읽는다. 오류는 rc≠0 — 훅이 출력째 버린다(fail-open)."""
    bot = args.bot_id or os.environ.get("FBOT_ID") or ""
    if not bot:
        return 0
    con = connect()
    try:
        r = checkin_brief(con, bot, flow=os.environ.get("FBOT_FLOW") or None,
                          hint=os.environ.get("FBOT_TASK") or None)
    finally:
        con.close()
    if getattr(args, "json", False):
        emit(r)
    elif r["text"]:
        print(r["text"])
    return 0


_ORG_MOD = None
_INBOX_MOD = None


def _inbox_mod():
    """fbot-inbox.py — `requester_of`(의뢰 세션 판정 단일 지점, prj3#Issue749)를 재사용한다."""
    global _INBOX_MOD
    if _INBOX_MOD is None:
        import importlib.util as _il
        _sp = _il.spec_from_file_location(
            "fbot_inbox", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-inbox.py"))
        _im = _il.module_from_spec(_sp); _sp.loader.exec_module(_im)
        _INBOX_MOD = _im
    return _INBOX_MOD


def _org_mod():
    """fbot-org.py 를 한 번만 적재한다 — 팀장 판정(`pm_bot`)·조직 선언(`resolve`)·prj 경로(`prj_path`)의
    단일 원천. 테스트는 `_ORG_MOD` 에 스텁을 꽂는다. 적재 실패는 호출 측이 잡는다 — 여기서 None 을
    돌려주면 "조직 없음" 과 구분되지 않는다."""
    global _ORG_MOD
    if _ORG_MOD is None:
        import importlib.util as _il
        _sp = _il.spec_from_file_location(
            "fbot_org", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-org.py"))
        _om = _il.module_from_spec(_sp); _sp.loader.exec_module(_om)
        _ORG_MOD = _om
    return _ORG_MOD


def lead_prj_name(prj):
    """prj3#Issue731 — 팀장 호칭·채용 id 슬러그에 쓰는 **prj 이름 단일 지점**. 해소 순서:
      ① 조직 선언(`data/fbot/org/{prj}.yml`) title
      ② `projects/{prj}` 경로의 basename — 사람이 부르는 폴더명. 호출자가 `--bot-id fbot-lead-stt` 로
         넣던 바로 그 이름이다
      ③ `prj{N}`
    ②가 없으면 미선언 prj 는 전부 `prj44 팀장핀봇` 이 된다 — 번호는 이름이 아니다."""
    om = _org_mod()
    try:
        t = (om.resolve(prj) or {}).get("title")
    except Exception:
        t = None
    if not t:
        try:
            p = om.prj_path(prj)
        except Exception:
            p = None
        if p:
            t = os.path.basename(os.path.normpath(p))
    return t or f"prj{prj}"


def lead_hire_title(prj, name=None):
    """팀장 호칭 = `{prj명} 팀장핀봇` (Issue692 규칙의 단일 표현). `name` 을 주면 재해소하지 않는다."""
    return f"{name or lead_prj_name(prj)} 팀장핀봇"


def hire_title(role, prj, ident):
    """채용 호칭 단일 지점 (prj3#Issue731). **lead 는 `--bot-id` 유무·`--topic` 과 무관하게 팀장 호칭**이다.

    종전엔 `--bot-id` 명시 경로가 `resolve_lead_target` 을 건너뛰어(`not args.bot_id` 조건) 워커 템플릿
    `{ident} 담당 lead 워커` 로 떨어졌고, `ident` 가 `--topic` 원문이라 작업 문구 전문이 호칭이 됐다
    (2026-09-27 26 prj 웨이브 — 팀장 17명이 `TDD 첫 실행 — … 담당 lead 워커`). topic 은 job payload 에만
    남는다. prj 없는 lead(전역봇)와 워커는 종전 템플릿 그대로다.
    """
    if role == "lead" and prj is not None:
        return lead_hire_title(prj)
    # prj3#Issue1033 — 워커 호칭은 개체의 정체(prj·직능)만 말한다. 종전 `{ident} 담당 {role} 워커` 는 `--topic` 이면 작업
    #   문구 전문이 호칭이 됐고, Issue838 seat_pick 재사용 워커는 채용 때 이슈명에 고정돼 «Issue838 담당» 이 Issue1024 를
    #   했다(호칭은 채용 1회뿐). 하는 일은 current_task·job payload 가 말한다. prj 없는 워커만 짧은 꼬리표가 남는다
    if prj is not None:
        return f"{lead_prj_name(prj)} {role} 워커"
    return f"{_title_tag(ident)} 담당 {role} 워커"


TITLE_TAG_MAX = 24


def _title_tag(ident):
    """prj 없는 워커 호칭의 꼬리표 — 첫 구절만, `TITLE_TAG_MAX` 자 상한 (Issue1033)."""
    t = re.split(r"\s[—–\-:·]\s|[:(\n]", (ident or "").strip(), maxsplit=1)[0].strip()
    return (t[:TITLE_TAG_MAX].rstrip() or "작업")


def resolve_lead_target(prj):
    """prj3#Issue692 — lead 배분 대상 해소. 반환 `(bot_id, hire_title)`.

    **팀장(lead)은 prj 당 하나**다. 종전엔 `--bot-id` 없이 lead 로 배분하면 이슈명으로 id 를 만들어
    (`fbot-lead-issue4`) 그 prj 에 팀장이 있어도 **새로 채용**했다 → prj60 에 팀장 2명, 이름은
    «Issue4 담당 lead 워커». 판정은 fbot-org.py `pm_bot`(팀장 판정 단일 지점, Issue689)에 묻는다.
      · 기존 팀장 있음 → `(그 bot_id, None)` — 호출 측이 wake 한다
      · 없음 → `("fbot-lead-{prj명}", "{prj명} 팀장핀봇")` — 채용
      · 해소기 부재·실패 → `(None, None)` — 종전 규칙(배분을 막지 않는다)
    prj3#Issue731 — prj명은 `lead_prj_name` 한 곳이 준다(채용 id 슬러그와 호칭이 한 원천).
    """
    try:
        pm = _org_mod().pm_bot(prj)
    except Exception:
        return None, None
    if pm:
        return pm, None
    t = lead_prj_name(prj)
    return "fbot-lead-" + (re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-") or str(prj)), lead_hire_title(prj, t)

# ── 인력 확보 사다리 ② — 차용·생성 (prj3#Issue757 T13) ─────────────────────────────
#   사용자 결정 ③(2026-09-28): *«팀에 핀봇이 없으면 총괄이 다른 팀에서 가져오거나 생성한다 — prj42 슬라이드 핀봇을
#   다른 프로젝트에서 쓰도록 총괄이 연결»*. 차용은 **기록**이다: 소속·자리·기록 귀속은 원 팀 그대로이고, 요청 팀장이
#   그 기록을 근거로 배분한다(plan 열린 질문 13 ⓐ). 기록 없는 타 팀 개체 배분은 `loan_reject` 가 막는다(⑭).
LOAN_KIND = "fbot_loan"
LOAN_DAYS_DEFAULT = 7
EMPLOYMENT_LABELS = {"employed": "재직", "suspended": "정직", "leave": "휴직", "terminated": "해고"}   # 표시용 — 정본 fbot-state EMPLOYMENT_LABEL


def _row(con, bot_id):
    return con.execute("SELECT bot_id, role, prj, parent_bot_id, career FROM bot WHERE bot_id=?", (bot_id,)).fetchone()


def _seat_of(con, bot_id):
    """개체 자리(`seat_id`) — 팀 소속 판정(`team_prj`) 재료. 열 부재(구 스키마)·행 부재는 None."""
    if "seat_id" not in {c[1] for c in con.execute("PRAGMA table_info(bot)")}:
        return None
    row = con.execute("SELECT seat_id FROM bot WHERE bot_id=?", (bot_id,)).fetchone()
    return row[0] if row else None


_LOAN_KEY_CHAR = re.compile(r"[A-Za-z0-9_-]")   # 키 접두 경계 — `_names_bot` 과 같은 ASCII 식별자 문자


def loan_key_match(key, ident, loan_key=None) -> bool:
    """차용 일 키 대조 — 판정 단일 지점 (Issue933). `loan_reject` 만 부른다.

    · 키 없는 차용 — 만료 전 그 팀장의 배분 전부(종전)
    · 배분이 차용 키를 따로 밝혔으면(`dispatch --loan-key` → payload `loan_key`) 그 값과 정확 일치만 — topic 은 보지 않는다
    · 밝히지 않았으면 키가 배분 식별자(topic·issue)의 **접두** — 정확 일치(종전 계약)는 그 특수형. 종전엔 정확 일치만 허가해
      범위 지시(«원본 무수정·리포트만»)를 topic 에 붙이면 거부됐고, 키 그대로 배분하면 그 지시가 워커 프롬프트에서 빠졌다
      (prj6 Issue823 실증②). 키 끝과 다음 글자가 둘 다 식별자 문자면 접두가 아니다 — `deck823` 키가 `deck8234` 에 걸리지 않게
    """
    key = (key or "").strip()
    if not key:
        return True
    lk = (loan_key or "").strip()
    if lk:
        return lk == key
    ident = (ident or "").strip()
    if ident == key:
        return True
    if not ident.startswith(key):
        return False
    return not (_LOAN_KEY_CHAR.match(key[-1]) and _LOAN_KEY_CHAR.match(ident[len(key)]))


def _loan_key_arg(key) -> str:
    """안내문용 `--loan-key <키>` — 공백·한글 키도 그대로 붙여 넣을 수 있게 셸 인용 (Issue933)."""
    import shlex as _shlex
    return "--loan-key " + _shlex.quote(str(key))


def loan_reject(con, dispatcher, bot_id, ident, now, loan_key=None):
    """다른 prj 의 비관리직 개체 배분 판정 — (거부 사유 | None, 차용 id | None).

    대상: 관리직 아님 · prj 소속 있음 · 배분자 prj 와 다름(재점검 지적 3 — 총괄 → 팀장·본사 봇 배분은 대상 밖).
    유효 차용 = `fbot_loan` open · 빌리는 팀장 = 배분자 · 같은 봇 · 만료 전 · 일 키 대조 통과(`loan_key_match` — Issue933).
    dispatch(실배분·dry-run)·spawn·seat_pick 이 모두 이 함수로 판정한다 — 판정이 갈리면 dry-run 이 실배분을 예측하지 못한다."""
    r = _row(con, bot_id)
    if not r or _is_nonexec(r["role"]) or r["prj"] is None:
        return None, None
    d = _row(con, dispatcher)
    dprj = None
    if d is not None:
        # 배분자의 팀 — «팀 소속» 판정은 fbot-org `team_prj` 한 곳(prj3#Issue945 추출). 본사 개체의 팀 = 본사 몸체 prj
        #   (`_hq.yml` — prj3#Issue734): 본사 팀장이 prj3 워커를 부르는 것은 타 팀 차용이 아니다. ⓪ cross 와 같은 규칙이다
        try:
            dprj = _org_mod().team_prj(d["prj"], _seat_of(con, dispatcher))
        except Exception:  # noqa: BLE001 — 해소기 부재는 prj 열(종전 개체 축)
            dprj = d["prj"]
    if d is not None and dprj == r["prj"]:
        return None, None
    keyed = []                                    # Issue933 — 그 봇의 유효 차용이 있는데 일 키만 안 맞는 것
    for j in con.execute("SELECT id, payload FROM job WHERE kind=? AND status='open' AND owner=? ORDER BY created_at DESC",
                         (LOAN_KIND, dispatcher)).fetchall():
        try:
            pl = json.loads(j["payload"] or "{}")
        except ValueError:
            continue
        if pl.get("bot") == bot_id and int(pl.get("expires_at") or 0) > now:
            if loan_key_match(pl.get("key"), ident, loan_key):
                return None, j["id"]
            keyed.append((j["id"], str(pl.get("key"))))
    if keyed:
        lid, key = keyed[0]
        how = (f"밝힌 차용 키 {loan_key.strip()!r} 와 다르다" if (loan_key or "").strip()
               else "배분 식별자(topic·issue)가 그 키로 시작하지 않는다")
        return (f"{bot_id} 차용({lid})은 일 키 {key!r} 에만 유효하다 — {how}(Issue933). "
                f"그 일이면 topic 을 키로 시작하거나 dispatch {_loan_key_arg(key)} 로 밝힌다 · 다른 일이면 총괄에 차용을 다시 요청한다"), None
    return (f"{bot_id} 는 prj{r['prj']} 팀 개체다 — 차용 기록 없이 다른 팀 개체를 부를 수 없다(prj3#Issue757 사다리 ②). "
            f"총괄에 인력 요청: python3 {HOOKS_GUIDE}/fbot-inbox.py staffing --by {dispatcher} --role {r['role']} "
            f"--body \"<요지>\" — 총괄이 소유 팀장 동의를 받아 차용을 잇는다"), None


def release_loans(con, dispatch_ids):
    """배분 종결 → 그 배분이 쓴 차용을 해제한다(«작업 종결 시 자동 해제»). 호출자의 트랜잭션 안에서 부른다."""
    n = 0
    for did in dispatch_ids or []:
        row = con.execute("SELECT payload FROM job WHERE id=? AND kind=?", (did, JOB_KIND)).fetchone()
        try:
            lid = json.loads(row["payload"] or "{}").get("loan_id") if row else None
        except ValueError:
            lid = None
        if lid:
            n += con.execute("UPDATE job SET status='released', result=? WHERE id=? AND kind=? AND status='open'",
                             (json.dumps({"released_by": "dispatch-closed", "dispatch": did, "at": int(time.time())}),
                              lid, LOAN_KIND)).rowcount
    return n


def _ident_mod():
    """봇 신원 대조 판정 단일 지점(hooks/lib/fbot-ident.py, prj3#Issue832) — `FBOT_ID == --by` 를 복제하지 않는다."""
    import importlib.util as _il
    _sp = _il.spec_from_file_location(
        "fbot_ident", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-ident.py"))
    _m = _il.module_from_spec(_sp); _sp.loader.exec_module(_m)
    return _m


def _require_chief(con, by, what):
    """상비 총괄 본인 확인 — 호출 세션(FBOT_ID) = --by · role=chief · parent 없음 · 해고 아님."""
    err = _ident_mod().impersonation_error(by, what)
    if err:
        raise Reject(2, err)
    r = _row(con, by)
    if not r or r["role"] != "chief" or r["parent_bot_id"] or r["career"] == "terminated":
        raise Reject(2, f"{what} 는 상비 총괄만 — {by} 는 자격 없음")
    return r


def _reply_staffing(req_id, verdict, body, by):
    if not req_id:
        return None
    out = _inbox_mod().reply(req_id, "done", body, by, spawn=False, verdict=verdict)
    if not out.get("ok"):
        print(f"[fbot-lead] 인력 요청 응답 실패({req_id}): {out.get('error')}", file=sys.stderr)
    return out


def _names_bot(pl, bot_id):
    """동의 요청이 그 봇에 관한 것인가 — `payload.bot` 일치 또는 본문에 봇 id 가 **단어로** 있음(`S4` 가 `S42` 에 걸리지 않게)."""
    if not isinstance(pl, dict) or not bot_id:
        return False
    if pl.get("bot") == bot_id:
        return True
    # 경계는 ASCII 만 — 한글 조사가 바로 붙는 «S42를» 도 언급이다(\w 는 한글을 포함한다)
    return re.search(r"(?<![A-Za-z0-9_-])" + re.escape(bot_id) + r"(?![A-Za-z0-9_-])", str(pl.get("body") or "")) is not None


def cmd_loan(args) -> int:
    """차용 기록 — 총괄이 다른 팀 개체를 요청 팀장에게 잇는다(C 결정). 배분은 요청 팀장이 한다."""
    now = int(time.time())
    con = connect()
    try:
        _require_chief(con, args.by, "차용 기록")
        b = _row(con, args.bot)
        if not b:
            raise Reject(1, f"대장에 없는 봇: {args.bot}")
        if _is_nonexec(b["role"]) or b["prj"] is None:
            raise Reject(1, f"{args.bot} 은 차용 대상이 아니다 — 관리직·본사 개체는 차용하지 않는다")
        # prj3#Issue822 — 재직(employed)만 잇는다. 휴직·정직을 이으면 dispatch 의 HR wake 가 휴직을 풀어 인사 판정을
        #   무력화한다. 판정은 fbot-org `loanable` 한 곳(find_role·ladder_step 과 같은 술어)
        _has_emp = "employment" in {r[1] for r in con.execute("PRAGMA table_info(bot)")}
        _emp = con.execute("SELECT %s, career FROM bot WHERE bot_id=?" % ("employment" if _has_emp else "NULL"),
                           (args.bot,)).fetchone()
        _om = _org_mod()
        if not _om.loanable(_emp[0], _emp[1]):
            _e = _om.effective_employment(_emp[0], _emp[1])
            raise Reject(1, f"{args.bot} 은 {EMPLOYMENT_LABELS.get(_e, _e)} 상태다 — 차용은 재직 개체만 잇는다"
                            f"(prj3#Issue822). 복귀는 인사 판정(fbot-state.py employment)이 먼저다 · 후보는 fbot-org.py find --role {b['role']}")
        t = _row(con, args.to)
        if not t or t["role"] != "lead":
            raise Reject(1, f"빌리는 쪽은 팀장이어야 한다: {args.to}")
        if t["prj"] == b["prj"]:
            raise Reject(1, "같은 팀 개체다 — 차용이 아니라 배분이다")
        owners = {b["parent_bot_id"]} | {r["bot_id"] for r in con.execute(
            "SELECT bot_id FROM bot WHERE role='lead' AND prj=? AND career != 'terminated'", (b["prj"],)).fetchall()}
        c = con.execute("SELECT owner, payload, result FROM job WHERE id=? AND kind='fbot_request'", (args.consent or "",)).fetchone()
        try:
            cres = json.loads(c["result"] or "{}") if c else {}
        except ValueError:
            cres = {}
        if not c or c["owner"] not in owners - {None}:
            raise Reject(2, f"소유 팀장 동의 요청이 아니다: {args.consent} — prj{b['prj']} 팀장({', '.join(sorted(o for o in owners if o))})에게 "
                            "인박스로 묻고 그 요청 id 를 넘긴다")
        if cres.get("status") not in ("accepted", "done"):
            raise Reject(2, f"소유 팀장 동의가 없다(응답 {cres.get('status')}) — 동의(accepted) 뒤에 잇는다")
        # prj3#Issue832 — «누가 무엇에 동의했나» 를 증명한다: 응답자가 소유 팀장이고, 그 요청이 이 봇에 관한 것이어야 한다.
        #   종전엔 소유 팀장 앞 요청이 accepted 이기만 하면 통과했다(응답자·대상 무검사 — 무관한 요청의 동의가 차용 근거가 됐다)
        if cres.get("by") not in owners - {None}:
            raise Reject(2, f"동의 응답자가 소유 팀장이 아니다(응답자 {cres.get('by')!r}) — prj{b['prj']} 팀장이 직접 답한 동의만 근거다")
        try:
            cpl = json.loads(c["payload"] or "{}")
        except ValueError:
            cpl = {}
        if not _names_bot(cpl, args.bot):
            raise Reject(2, f"동의 요청이 {args.bot} 에 관한 것이 아니다 — 본문 또는 payload.bot 에 대상 봇 id 를 적어 묻는다")
        lid = f"fbotloan-{now}-{uuid.uuid4().hex[:8]}"
        days = int(getattr(args, "days", None) or LOAN_DAYS_DEFAULT)
        pl = {"bot": args.bot, "role": b["role"], "from_prj": b["prj"], "to_lead": args.to, "to_prj": t["prj"],
              "key": (getattr(args, "key", "") or "").strip(), "expires_at": now + days * 86400,
              "decided_by": args.by, "consent": args.consent, "reason": (args.reason or "").strip(),
              "request": getattr(args, "request", None)}
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO job (id, store, kind, status, payload, result, attempts, owner, lease_until, blocked_since, created_at)"
                    " VALUES (?,?,?,?,?,NULL,0,?,NULL,NULL,?)",
                    (lid, "fbot", LOAN_KIND, "open", json.dumps(pl, ensure_ascii=False), args.to, now))
        _ev(con, args.by, "decision", f"[C] 차용 {args.bot}(prj{b['prj']}) → {args.to}: {pl['reason']}"[:300], lid)
        con.execute("COMMIT")
    finally:
        con.close()
    # Issue933 — 키 있는 차용은 배분 식별자가 그 키로 시작하거나 --loan-key 로 밝혀야 통과한다. 안내에 대조 방법을 싣는다
    kx = f" {_loan_key_arg(pl['key'])}" if pl["key"] else ""
    _reply_staffing(getattr(args, "request", None), "loan",
                    f"차용 연결 {args.bot}(prj{b['prj']}) — {lid} · 배분은 fbot-lead.py dispatch --by {args.to} --bot-id {args.bot} --role {b['role']}{kx}",
                    args.by)
    emit({"ok": True, "action": "loan", "loan_id": lid, **pl,
          "next": f"요청 팀장이 배분한다: fbot-lead.py dispatch --by {args.to} --bot-id {args.bot} --role {b['role']}{kx} …"})
    return 0


def _cross_verdict(prj, role, by, by_source=None):
    """dispatch 입구의 ⓪ cross 판정 (prj3#Issue945) — fbot-org `ladder_step(by=…)` 의 맨 앞 단(`cross_step`)만 부른다.

    `ladder_step` 전체(자리·직능 탐색 — 조직 선언 전수 해소)는 dispatch 입구에서 필요 없다 — ⓪ 은 같은 함수 `cross_step` 으로
    판정하고 나머지 단은 배치 판정(`_place_worker` → `hire_ladder_verdict`)이 종전대로 탄다. 해소기 부재·예외는 None
    (배분을 막지 않는다 — fail-soft)."""
    try:
        _c = connect()                            # 배분 원장과 같은 대장을 본다(배분자 행·그 prj 팀장 행)
        try:
            return _org_mod().cross_step(prj, role, by, con=_c, by_source=by_source)
        finally:
            _c.close()
    except Exception as e:  # noqa: BLE001
        print(f"[fbot-lead] ⓪ cross 판정 불가(배분은 진행): {str(e)[:160]}", file=sys.stderr)
        return None


def hire_ladder_verdict(prj, role, dispatcher, drole):
    """dispatch 채용 경로의 사다리 판정 단일 지점 (prj3#Issue821 — plan 열린 질문 4 판정, L).

    반환 `{reject: 사유|None, seat: 자리 주소|None, parent: parent_bot_id, step}`. 판정 한 줄은 사다리와 같다 —
    **자리 안이면 팀장, 자리 밖이면 총괄, 카탈로그 밖이면 발굴**. 종전 HR hire 는 카탈로그·깊이·상주만 봐서
    자리 밖 직능도 채용됐고(사다리 ② 건너뜀), 채용 개체가 `seat_id` NULL 이라 공석 표시가 남았다.
      · 관리직 직능 — 판정 대상 밖(팀장 해소·자리 결속은 `resolve_lead_target`·HR 게이트 `_bind_lead_seat` 몫)
      · 카탈로그 밖·아카이브 — 거부 + 발굴 경로(ⓐ — `fbot-icon` 안내가 아니라 `dispatch --role scout`)
      · 전역(prj 없음)·조직 선언 없는 prj — 종전 허용(선언이 없으면 자리 판정 불가 — 선언 도입 전 prj 보호)
      · 자리 안 — 허용 + 그 자리 `seat_id`(ⓒ). 공석을 먼저, 다 차 있으면 첫 자리(겸원 — 워커는 일마다 1:1 개체다)
      · 자리 밖이지만 본사 자리 직능(발굴 등 `_hq.yml`) — 전역 단일 직능이라 prj 자리 판정 대상 밖
      · 자리 밖 — 거부 + 총괄 인력 요청(`fbot-inbox.py staffing`). 총괄의 차용·생성이 끝나면 자리·차용 기록이 생겨 통과
    parent = **배분한 팀장**(ⓑ — `staff-create` 와 같은 규칙). 배분자가 팀장이 아니면 종전 전역 배분자.
      · ⓪ 남의 prj 일(prj3#Issue945) — 거부 + 그 prj 팀장 인박스. 종전엔 팀 대조가 없어 한가한 대상 prj 개체가 없으면
        **남의 prj 자리에 배분자 팀장을 parent 로 채용**했다(prj3 자리 · parent=prj42 팀장 — 격리 실측). 판정은
        `ladder_step(by=…)` → `cross_step` 한 곳 — dispatch 입구·staffing 과 같다. dispatch 입구가 먼저 거르므로 여기는
        원장에 이미 있는 배분의 `spawn` 과 직접 호출의 최종 방어다
    해소기 부재·예외는 종전 동작 — 배분을 막지 않는다(`resolve_lead_target` 과 같은 fail-soft)."""
    out = {"reject": None, "seat": None, "parent": TASKMGR_ID, "step": None}
    try:
        om = _org_mod()
        if om.is_manager(role):
            return dict(out, step="manager")
        out["parent"] = dispatcher if drole == "lead" else TASKMGR_ID
        st = om.ladder_step(prj, role, by=dispatcher)
    except Exception as e:  # noqa: BLE001 — 해소 실패는 판정 불가일 뿐 거부 근거가 아니다
        return dict(out, step="unresolved", note=str(e)[:120])
    out["step"] = st.get("step")
    if st.get("step") == "cross":
        return dict(out, reject=st.get("reason"), lead=st.get("to"))
    if st.get("step") == "scout":
        return dict(out, reject=(
            f"미등재(또는 아카이브) 직능 {role} — 카탈로그 밖이다(인력 확보 사다리 ③ · prj3#Issue821). 채용이 아니라 발굴이 먼저다: "
            f"python3 {HOOKS_GUIDE}/fbot-lead.py dispatch --by {dispatcher} --role scout --cwd <prj 경로> "
            f"--topic \"{role} 직능 신설\" — 발굴핀봇이 직능을 등재하고 요청 prj 자리에 먼저 세운다"))
    if st.get("step") == "tool":                  # prj3#Issue1240 — 도구 직능은 자리 밖이어도 채용(자리 결속 없음)
        return out
    if prj is None or st.get("declared") is False:
        return out
    if st.get("step") == "team":
        seats = st.get("seats") or []
        con = connect()
        try:
            cols = {r[1] for r in con.execute("PRAGMA table_info(bot)")}
            taken = {r[0] for r in con.execute(
                "SELECT seat_id FROM bot WHERE seat_id IS NOT NULL AND career != 'terminated'"
                + (" AND COALESCE(employment,'') != 'terminated'" if "employment" in cols else ""))} \
                if "seat_id" in cols else set()
        finally:
            con.close()
        free = [a for a in seats if a not in taken]
        return dict(out, seat=(free or seats or [None])[0])
    try:
        hq = {s.get("role") for s in (om.resolve(None).get("seats") or [])}
    except Exception:  # noqa: BLE001
        hq = set()
    if role in hq:
        return dict(out, step="hq")
    cands = [c.get("bot_id") for c in st.get("candidates") or []]
    return dict(out, reject=(
        f"{role} 은 prj{prj} 조직 선언의 자리 밖이다(인력 확보 사다리 ② · prj3#Issue821). 팀장은 자리 밖 직능을 채용하지 않는다 — "
        f"총괄에 인력 요청: python3 {HOOKS_GUIDE}/fbot-inbox.py staffing --by {dispatcher} --role {role} --body \"<요지>\" "
        f"— 총괄이 차용(loan) 또는 생성(staff-create — 자리 추가)을 마치면 그 개체·자리로 다시 배분한다"
        + (f" · 다른 팀 재직 후보: {', '.join(cands[:5])}" if cands else "")))


SEAT_PICK_STATES = ("checkout", "waiting_input")      # cold·수신대기 — working·checkin·waiting_child 는 몸체가 일하는 중
DISPATCH_OPEN_STATUSES = ("open", "blocked", "deferred")   # 미종결 배분 — 이 개체의 몸체 몫이 아직 남았다


def _loaned_bots(con, dispatcher, now) -> set:
    """배분자 앞 open·만료 전 차용 기록의 봇 — seat_pick 이 «차용 개체가 후보에서 빠진 사유» 를 알릴 대상 (Issue933).
    유효성(일 키) 판정이 아니다 — 판정은 `loan_reject` 한 곳. 알림 재료일 뿐이라 조회 실패는 빈 집합(선택을 막지 않는다)."""
    out = set()
    try:
        rows = con.execute("SELECT payload FROM job WHERE kind=? AND status='open' AND owner=?",
                           (LOAN_KIND, dispatcher)).fetchall()
    except sqlite3.Error:
        return out
    for j in rows:
        try:
            pl = json.loads(j[0] or "{}")
            if pl.get("bot") and int(pl.get("expires_at") or 0) > now:
                out.add(pl["bot"])
        except (ValueError, TypeError, AttributeError):
            continue
    return out


def _seat_skip_note(bot_id, why):
    """차용 개체가 seat_pick 후보에서 빠질 때 사유 1줄 (Issue933) — 종전엔 조용히 빼고 새 워커 채용으로 빠졌다."""
    line = " ".join(str(why).split())
    print(f"[fbot-lead] seat_pick: 차용 개체 {bot_id} 후보 제외 — {line[:300]}", file=sys.stderr)


def seat_pick(con, prj, role, dispatcher, ident, now, loan_key=None):
    """`--bot-id` 생략 배분의 자리 개체 선택 — 판정 단일 지점 (prj3#Issue838 · 총괄 C 결정 2026-09-29).

    반환 `{bot_id, via: seat|loan, loan_id}` 또는 None(종전 채용). 종전엔 이슈명으로 새 id 를 만들어 **항상 채용**했다 →
    총괄이 `staff-create`·`loan` 으로 만든(잇는) 개체가 배분 0(운영 관측: prj55·58 생성 개체 뒤 새 워커 3명 채용).
      · 후보 — 같은 직능 · 재직(`loanable` — 휴직·정직·해고 제외) · (그 prj 소속 + 그 prj 자리 `seat_id`) 또는
        배분자 앞 유효 차용(판정은 `loan_reject` 한 곳 — 일 키 `loan_key` 도 그대로 넘긴다, Issue933)
      · 한가함 — state `checkout`(cold)·`waiting_input` + 미종결 배분 없음(워커 1:1 — 배분 1 = 몸체 1)
      · 순서 — cold 먼저(wake 가 확실히 허가) · 자기 팀 자리 먼저 · 오래된 개체 먼저
      · Issue933 — 배분자 앞 차용 기록이 있는 타 팀 개체가 후보에서 빠지면 stderr 에 사유 1줄(`_seat_skip_note`)
    관리직(팀장 해소는 `resolve_lead_target`)·prj 미해소는 대상 밖. 해소기 예외는 None(배분을 막지 않는다)."""
    if prj is None:
        return None
    try:
        om = _org_mod()
        if om.is_manager(role):
            return None
        cols = {r[1] for r in con.execute("PRAGMA table_info(bot)")}
        if "seat_id" not in cols:
            return None
        emp = "employment" if "employment" in cols else "NULL"
        rows = con.execute(f"SELECT bot_id, prj, seat_id, state, career, {emp} AS employment FROM bot"
                           " WHERE role=? AND career != 'terminated' ORDER BY created_at, bot_id", (role,)).fetchall()
        busy = {r[0] for r in con.execute(
            "SELECT json_extract(payload,'$.worker_bot_id') FROM job WHERE kind=? AND status IN ({})".format(
                ",".join("?" * len(DISPATCH_OPEN_STATUSES))), (JOB_KIND, *DISPATCH_OPEN_STATUSES))}
        lent = _loaned_bots(con, dispatcher, now)
        picks = []
        for r in rows:
            loaned = r["bot_id"] in lent and r["prj"] is not None and r["prj"] != prj
            if r["state"] not in SEAT_PICK_STATES or r["bot_id"] in busy or not om.loanable(r["employment"], r["career"]):
                if loaned:
                    _seat_skip_note(r["bot_id"], f"state {r['state']}" if r["state"] not in SEAT_PICK_STATES
                                    else "미종결 배분 보유(워커 1:1)" if r["bot_id"] in busy else "재직 아님(휴직·정직)")
                continue
            if r["prj"] == prj and str(r["seat_id"] or "").startswith(f"{prj}/"):
                picks.append((r["state"] != "checkout", 0, {"bot_id": r["bot_id"], "via": "seat", "loan_id": None}))
                continue
            if r["prj"] is not None and r["prj"] != prj:
                why, lid = loan_reject(con, dispatcher, r["bot_id"], ident, now, loan_key)
                if why is None and lid:
                    picks.append((r["state"] != "checkout", 1, {"bot_id": r["bot_id"], "via": "loan", "loan_id": lid}))
                elif loaned and why:
                    _seat_skip_note(r["bot_id"], why)
    except Exception:  # noqa: BLE001 — 선택 실패는 종전 채용일 뿐 거부 근거가 아니다
        return None
    return min(picks, key=lambda p: p[:2])[2] if picks else None


def _hr_gate_run(argv):
    """HR 게이트 호출 seam (prj3#Issue904) — 배치 판정 `_place_worker` 의 wake·hire. 테스트가 바꿔 끼운다."""
    return subprocess.run([sys.executable, HR_GATE_PY] + list(argv), capture_output=True, text=True)


def _hire(bot_id, role, title, parent, prj, state=None):
    """HR 게이트 채용 — 테스트는 이 함수를 바꿔 끼운다(게이트 없는 스폰 금지 원칙은 게이트 쪽이 지킨다).
    `state`: 초기 state — 배분 동반 채용은 None(게이트 기본 checkin, 곧 세션이 뜬다) · 몸체 없는 생성은 "checkout" (Issue796)."""
    cmd = [sys.executable, HR_GATE_PY, "hire", "--bot-id", bot_id, "--role", role, "--title", title, "--parent", parent]
    if prj is not None:
        cmd += ["--prj", str(prj)]
    if state:
        cmd += ["--state", state]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise FbotError(f"HR 게이트 채용 거부·실패(exit {r.returncode}): {(r.stderr or r.stdout).strip()}")
    return {"ok": True}


def cmd_staff_create(args) -> int:
    """생성 — 카탈로그 직능인데 쓸 개체가 없으면 요청 팀 자리를 더하고 HR 게이트로 채용한다(parent = 요청 팀장).
    총괄은 **배분하지 않는다** — 채용까지이고, 일은 요청 팀장이 배분한다."""
    con = connect()
    try:
        _require_chief(con, args.by, "생성")
        t = _row(con, args.to)
        if not t or t["role"] != "lead" or t["prj"] != args.prj:
            raise Reject(1, f"요청 팀장이 prj{args.prj} 팀장이 아니다: {args.to}")
        base = f"fbot-{args.role}-prj{args.prj}"
        bot_id, k = base, 1
        while _row(con, bot_id):
            k += 1
            bot_id = f"{base}-{k}"
    finally:
        con.close()
    seat = _org_mod().add_seat(args.prj, args.role, dept=getattr(args, "dept", None) or "dev", apply=True,
                               note=f"총괄 생성 — {args.to} 인력 요청")
    if not seat.get("ok"):
        raise Reject(1, f"자리 추가 실패: {seat.get('error')}")
    # prj3#Issue796 결정(L) ② — 생성은 세션 없는 채용이라 cold(checkout) 로 적는다. checkin 으로 적으면 팀장의 첫
    #   dispatch 를 HR wake 가 «이미 활동 중(점유 free)» 으로 거절해 lease 만료까지 배분이 막힌다(2026-09-29 prj55 실측)
    _hire(bot_id, args.role, hire_title(args.role, args.prj, f"prj{args.prj}"), args.to, args.prj, state="checkout")
    # prj3#Issue821 ⓒ — 생성 개체는 방금 더한 자리에 앉힌다(운영 관측 2026-09-29: prj55·58 생성 개체 seat_id NULL).
    #   자리 판정·기록은 fbot-org `bind` 소유 · 실패해도 채용은 유효(fail-soft) — 결과에 남긴다
    try:
        seat["bind"] = _org_mod().bind(bot_id, seat.get("seat_id") or "", prj=args.prj, apply=True)
    except Exception as e:  # noqa: BLE001
        seat["bind"] = {"ok": False, "error": f"자리 결속 실패: {e}"}
    _reply_staffing(getattr(args, "request", None), "created",
                    f"생성 {bot_id}(prj{args.prj} {seat.get('seat_id')}) — 배분은 fbot-lead.py dispatch --by {args.to} --bot-id {bot_id} --role {args.role}",
                    args.by)
    emit({"ok": True, "action": "staff-create", "bot_id": bot_id, "seat": seat, "parent": args.to,
          "next": f"요청 팀장이 배분한다: fbot-lead.py dispatch --by {args.to} --bot-id {bot_id} --role {args.role} …"})
    return 0


def _expect_paths(args, cwd) -> list:
    """`dispatch --expect PATH` → 절대경로 목록 (prj3#Issue929). 상대경로는 배분 cwd 기준 — 판정 시점 cwd 와 갈리지 않게."""
    base = os.path.expanduser(cwd or "")
    out = []
    for p in getattr(args, "expect", None) or []:
        p = os.path.expanduser((p or "").strip())
        if not p:
            continue
        p = os.path.normpath(p if os.path.isabs(p) or not base else os.path.join(base, p))
        if p not in out:
            out.append(p)
    return out


def _record_deferred_dispatch(args, ident, ident_kind, body_model, mmeta, mo, cwd, workflow, prj,
                              dispatcher, lead_target, outer_fit=None) -> int:
    """`dispatch --deferred-until <job_id>` — 미룬 배분을 `deferred` 로 원장에 적는다 (prj3#Issue861).

    가드·배분자·계층 판정은 호출 전에 끝났다. 여기서는 **채용·기상·기동을 하지 않는다** — 같은 봇 몸체 동시 기동의 흐름 잠금
    충돌(Issue843 계열)을 피해 미룬 것이다. 승격(`promote_deferred`)은 `spawn_pending` 표지를 남기고, 몸체는 tick 의
    `spawn --pending` 이 dispatch 와 같은 배치 판정(`_place_worker`)으로 세운다(prj3#Issue904 — 종전 «매니저의 다음 기상» 은
    집행 경로가 없어 «워커 봇 레코드 부재» 로 정체했다).
    월 배분 원장은 올리지 않는다 — 실제 배분(기동)이 아니다. WIP 도 점유하지 않는다(`deferred` 는 호출측 `open` 필터 밖).
    """
    pre = args.deferred_until
    con = connect()
    try:
        prow = con.execute("SELECT status FROM job WHERE id = ? AND kind = ?", (pre, JOB_KIND)).fetchone()
    finally:
        con.close()
    if prow is None:
        raise Reject(2, f"--deferred-until 선행 배분이 원장에 없다: {pre}")
    if prow["status"] in ("cancelled", "reaped"):
        raise Reject(2, f"--deferred-until 선행 배분이 이미 {prow['status']} — 기다릴 이유가 없다: {pre}")
    # prj3#Issue997 ② — 미룬 배분의 멱등은 선행 검증 **뒤**(입력 오류가 기존 행 반환에 가려지지 않게)
    _c = connect()
    try:
        _ex = existing_dispatch(_c, cwd, prj, ident, args.role, args.bot_id)
    finally:
        _c.close()
    if _ex:
        emit(_existing_result(_ex))
        return 0
    bot_id = args.bot_id or lead_target[0]
    if not bot_id:
        _c = connect()
        try:
            bot_id = default_worker_id(_c, prj, args.role, ident)
        finally:
            _c.close()
    now = int(time.time())
    job_id = f"fbotdisp-{now}-{uuid.uuid4().hex[:8]}"
    payload = {"issue": ident, "ident_kind": ident_kind, "role": args.role, "model": body_model,
               "worker_bot_id": bot_id, "cwd": cwd, "workflow": workflow, "prj": prj,
               "deferred_reason": f"순차 배분 — 선행 {pre} 완료 후", "deferred_until_job": pre,
               "deferred_by": dispatcher, "deferred_at": now,
               "bot_explicit": bool(args.bot_id),    # prj3#Issue904 — spawn 이 dispatch 와 같은 자리 개체 선택(seat_pick) 여부를 재현한다
               "outer_fit": outer_fit}               # prj3#Issue1375_4 — 승격 뒤 출근 brief 도 같은 판정을 쓴다
    if getattr(args, "isolate", False):           # prj3#Issue1191 — 승격 뒤 기동도 같은 격리 이름을 쓴다
        payload["isolate"] = _isolation().worktree_name(job_id)
        payload["isolate_engine"] = _isolate_engine(prj)
    _lk = (getattr(args, "loan_key", None) or "").strip()
    if _lk:                                          # Issue933 — 승격 뒤 spawn 이 같은 차용 키로 판정한다
        payload["loan_key"] = _lk
    if mo:
        payload["model_override"] = mo
    payload["model_source"] = mmeta.get("source")
    payload["model_reason"] = mmeta.get("reason")
    if getattr(args, "request", None):
        payload["request_id"] = args.request
    if (getattr(args, "note", None) or "").strip():   # prj3#Issue1178 — 지시 본문. 승격 뒤에도 지시서가 이어 싣는다
        payload["note"] = args.note.strip()
    if _expect_paths(args, cwd):                  # prj3#Issue929 — 승격 뒤 sweep 이 산출 증적으로 대조한다
        payload["expect"] = _expect_paths(args, cwd)
    _sm = _state_mod()
    if _sm is not None:
        payload.update(_sm.body_stamp())
    con = connect()
    try:
        try:
            _req = ({"session": args.requester_session, "via": "explicit", "ref": None, "ambiguous": False}
                    if getattr(args, "requester_session", None)
                    else _inbox_mod().requester_of(con, dispatcher, env=os.environ))
        except Exception as _e:
            print(f"[fbot-lead] requester 판정 실패(미룸은 진행): {_e}", file=sys.stderr)
            _req = None
        if _req:
            payload.update({"requester_session": _req["session"], "requester_via": _req["via"]})
            if _req.get("ref"):
                payload["requester_ref"] = _req["ref"]
        if _sm is not None:
            _lin = _sm.dispatch_lineage(con, dispatcher, getattr(args, "parent_dispatch", None),
                                        os.environ.get("FBOT_FLOW") or None)
            payload.update(_sm.lineage_fields(_lin, job_id))
            # prj3#Issue1235 P3-c — 홉 사유(hierarchy·guard·redispatch·human). 판정은 fbot-state `hop_reason_fields` 단일 지점
            payload.update(_sm.hop_reason_fields(con, _lin, getattr(args, "hop_reason", None),
                                                 payload.get("issue"), payload.get("prj")))
        # prj3#Issue1080 ⓒ — 상위 지시 상속(Issue1081 ⓑ 와 같은 판정). 승격 뒤 몸체의 출근 컨텍스트가 payload.brief_path 를 싣는다
        try:
            _bsrc = upstream_sources(con, payload, ident, getattr(args, "request", None))
            if _bsrc:
                payload["brief_path"] = write_brief(job_id, ident, _bsrc, repo=target_repo(payload))
                _miss = brief_missing(ident, _bsrc)
                if _miss:
                    payload["brief_missing"] = _miss
                    print(f"[fbot-lead] 상위 지시의 조항이 topic 에 없다({', '.join(_miss)}) — 지시서 {payload['brief_path']} 로 상속", file=sys.stderr)
        except Exception as _e:   # noqa: BLE001
            print(f"[fbot-lead] 상위 지시 상속 실패(미룸은 진행): {_e}", file=sys.stderr)
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "INSERT INTO job (id, store, kind, status, payload, result, attempts,"
            " owner, lease_until, blocked_since, created_at)"
            " VALUES (?,?,?,?,?,NULL,0,?,NULL,NULL,?)",
            (job_id, "fbot", JOB_KIND, "deferred", json.dumps(payload, ensure_ascii=False), dispatcher, now))
        _ev(con, dispatcher, "defer", f"{ident[:60]} ← 선행 {pre}", job_id)
        con.execute("COMMIT")
    finally:
        con.close()
    emit({"ok": True, "action": "dispatch", "verdict": "허가", "placement": "deferred",
          "issue": ident, "role": args.role, "worker_bot_id": bot_id, "dispatched_by": dispatcher,
          "job_id": job_id, "deferred_until_job": pre,
          "next": "채용·기동 없음 — 선행 배분 done 을 sweep 이 보면 open 으로 당기고 tick 이 `spawn --pending` 으로 몸체를 세운다"})
    return 0


def seat_occupants(con, prj, role):
    """그 prj 자리(`seat_id` = `{prj}/…`)에 앉은 같은 직능 재직 봇 id 목록 — 오래된 순 (prj3#Issue1080).
    휴직·정직·해고(`loanable` 밖)는 제외한다. 해소기 예외는 빈 목록(배분을 막지 않는다)."""
    try:
        om = _org_mod()
        cols = {r[1] for r in con.execute("PRAGMA table_info(bot)")}
        if "seat_id" not in cols:
            return []
        emp = "employment" if "employment" in cols else "NULL"
        rows = con.execute(f"SELECT bot_id, seat_id, career, {emp} AS employment FROM bot"
                           " WHERE role=? AND prj=? AND career != 'terminated' ORDER BY created_at, bot_id", (role, prj)).fetchall()
        return [r["bot_id"] for r in rows
                if str(r["seat_id"] or "").startswith(f"{prj}/") and om.loanable(r["employment"], r["career"])]
    except Exception:  # noqa: BLE001 — 판정 불가는 거부 근거가 아니다(seat_pick 과 같은 fail-soft)
        return []


def seat_bot_id_reject(prj, role, bot_id, new_bot=False):
    """`--bot-id` 새 id 가 재직 자리 봇을 건너뛰는 배분의 거부 사유 — 없으면 None (prj3#Issue1080).

    자리당 재직 봇 하나가 조직 계약이다. `--bot-id` 생략은 seat_pick 이 자리 봇을 깨우지만, 미등록 새 id 를 주면 경고 없이
    hire 해 자리에 봇이 쌓였다(prj9t 11자리 25봇). 새 봇은 `--new-bot` 명시로만. 등록된 id 지정(wake)·관리직·prj 미해소·
    재직 봇 없는 직능은 대상 밖이다. 판정 단일 지점 — dispatch(dry-run·미룬·실배분)가 입구에서 한 번 건다.
    `--seat` 는 넣지 않았다: 같은 직능 자리가 둘 이상인 실측이 prj9t ko·en 한 곳뿐이고 그쪽은 등록된 id 지정으로 충분하다."""
    if not bot_id or new_bot or prj is None:
        return None
    try:
        if _org_mod().is_manager(role):
            return None
    except Exception:  # noqa: BLE001
        return None
    con = connect()
    try:
        if con.execute("SELECT 1 FROM bot WHERE bot_id=?", (bot_id,)).fetchone():
            return None
        occ = seat_occupants(con, prj, role)
    finally:
        con.close()
    if not occ:
        return None
    return (f"prj{prj} {role} 자리에 재직 봇이 있다: {', '.join(occ)} — 미등록 --bot-id {bot_id} 는 자리 봇을 건너뛰고 새로 채용한다"
            f"(자리당 재직 봇 하나). --bot-id 를 생략하면 자리 봇을 깨우고, 등록된 위 id 를 지정해도 된다. "
            f"새 봇이 정말 필요하면 --new-bot 을 명시한다(prj3#Issue1080)")


def _place_worker(prj, role, ident, dispatcher, drole, bot_id=None, explicit=False, lead_bot=None, job_id=None,
                  loan_key=None, dry_run=False) -> dict:
    """배분 몸체 배치 판정 단일 지점 — 기존 개체 wake(·몸체 추가) 또는 HR 게이트 채용 (prj3#Issue904 추출).

    `dispatch` 와 `spawn`(원장에 이미 있는 open 배분)이 같은 함수를 탄다. 종전엔 이 판정이 cmd_dispatch 안에만 있어
    승격된 미룬 배분의 몸체를 세울 길이 없었다(«워커 봇 레코드 부재» 정체 — 2026-10-03 882·887·864).
    `explicit` = 호출자가 bot_id 를 지정했나(자리 개체 선택 생략) · `lead_bot` = 팀장 해소 결과 · `job_id` = 이미 기록된
    배분 id(spawn) — None 이면 새로 발급한다. 반환 `{bot_id, placement, job_id, loan_id, loan_from, seat, picked}`.
    거부·실패는 Reject·FbotError 로 올린다(메시지는 종전 dispatch 그대로).
    Issue933 — `loan_key` = 배분이 밝힌 차용 일 키(`dispatch --loan-key` · payload `loan_key`) — 차용 판정(`loan_reject`)·
    자리 개체 선택에 그대로 넘긴다. `dry_run` = **HR 게이트 호출 직전까지** 같은 판정(자리 개체 선택·직능 대조·차용·채용 사다리)을
    하고 예측 배치(`wake`·`hire`)를 돌려준다 — 종전 dry-run 은 이 함수를 건너뛰고 «허가» 를 돌려줘 실배분과 판정이 갈렸다.
    게이트의 wake 거절·몸체 추가 여부는 dry-run 이 예측하지 않는다(게이트 무접촉).
    """
    # slug 는 구분자를 **삭제하지 않고 치환**한다 (prj3#Issue515 ⓒ) — 삭제하면
    #   `Issue436_3` → `fbot-research-issue4363` 이 되어 `Issue43_63` 과 같은 bot_id 로
    #   충돌한다. 치환하면 `issue436-3` / `issue43-63` 으로 갈라진다.
    #   ⚠️ 기존에 발급된 id 는 소급 변경하지 않는다(대장·원장 참조가 깨진다).
    #   `--topic` 도 같은 치환 규칙을 탄다 — 자유 문자열이라 공백·한글이 섞이지만
    #   `[^a-z0-9]+` 치환이 전부 `-` 로 접어 주고, 남는 게 없으면 uuid 로 떨어진다.
    #   길이 상한(머리 48자 + 해시)은 prj3#Issue786_2 — 규칙은 worker_slug 한 곳.
    if not bot_id:
        _c = connect()
        try:
            bot_id = default_worker_id(_c, prj, role, ident)   # prj3#Issue890 — 타 팀 개체와의 이름 일치는 prj 축으로 비킨다
        finally:
            _c.close()
    # prj3#Issue692 — lead 는 prj 당 하나: 기존 팀장이면 wake, 없으면 prj명으로 채용(resolve_lead_target)
    if lead_bot:
        bot_id = lead_bot
    # prj3#Issue838 — `--bot-id` 생략이면 한가한 자리 개체(생성·차용분)를 먼저 깨운다. 판정은 seat_pick 한 곳
    hire_bot_id, picked = bot_id, None
    if not explicit and not lead_bot:
        _c = connect()
        try:   # 같은 일의 기존 워커(이슈명 id)가 이미 있으면 종전대로 그 개체를 깨운다 — 자리 선택은 새 채용 대신일 때만
            if not _c.execute("SELECT 1 FROM bot WHERE bot_id=?", (bot_id,)).fetchone():
                picked = seat_pick(_c, prj, role, dispatcher, ident, int(time.time()), loan_key=loan_key)
        finally:
            _c.close()
        if picked:
            bot_id = picked["bot_id"]
    # prj3#Issue554 — **이미 등록된 개체**(prj PM·상비봇)에 배분하면 채용이 아니라 **재기동(wake)** 이다.
    #   종전엔 무조건 hire 라 "중복 bot_id" 로 거부됐다(2026-09-06 실측: 중역 → PM 배분이 이 자리에서
    #   막혀 체인이 원장에 남을 수 없었다). `checkout` 은 cold 다(계약 §상태 기계 ⓓ) — 배분 도착이 곧
    #   wake 트리거이고, 집행체는 hire 의 형제 `wake`(상주 상한만 판정·예산 무차감)다.
    _c = connect()
    try:
        existing = _c.execute("SELECT role, career FROM bot WHERE bot_id=?", (bot_id,)).fetchone()
    finally:
        _c.close()
    loan_id = lfrom = hire_seat = placement = None
    if existing:
        if existing["role"] != role:
            raise Reject(1, f"배분 대상 {bot_id} 의 role 은 {existing['role']} — --role {role} 과 다르다")
        # prj3#Issue757 T13 ⑭ — 다른 팀 개체는 차용 기록이 있어야 부른다(총괄 → 팀장·본사 봇은 대상 밖)
        _c = connect()
        try:
            _why, loan_id = loan_reject(_c, dispatcher, bot_id, ident, int(time.time()), loan_key)
            lfrom = (_row(_c, bot_id) or {"prj": None})["prj"] if loan_id else None
        finally:
            _c.close()
        if _why:
            raise PlacementReject(_why)           # prj3#Issue945 — 배치 판정 라벨(수요측 ① 아님)
        # prj3#Issue1025 — 사람 세션이 결속된 **살아 있는** 관리직엔 배분 경로도 자동 흐름 몸체를 더하지 않는다. 판정은
        #   fbot-state `human_body_alive` 한 곳(Issue990 인박스 기상과 같은 함수) — 퇴근(cold) 개체는 종전 wake. 배분은 open 으로
        #   남고 사람 세션의 넛지가 본다(응답 `human_session_reason`). 사람 세션 유휴가 길면 tick wake-pending·escalate 가 올린다
        if _is_nonexec(role) and _multibody_on():
            _c = connect()
            try:
                _hrow = _c.execute("SELECT * FROM bot WHERE bot_id=?", (bot_id,)).fetchone()
                _human = (_state_required("사람 세션 몸체 판정(human_body_alive)").human_body_alive(_c, _hrow)
                          if _hrow is not None and _hrow["state"] != "checkout" else "")
            finally:
                _c.close()
            if _human:
                return {"bot_id": bot_id, "placement": "human_session", "human_session_reason": _human,
                        "job_id": None if dry_run else (job_id or f"fbotdisp-{int(time.time())}-{uuid.uuid4().hex[:8]}"),
                        "loan_id": loan_id, "loan_from": lfrom, "seat": None, "picked": picked}
        if dry_run:                               # Issue933 — 게이트 wake 직전까지가 dry-run 의 판정이다
            return {"bot_id": bot_id, "placement": "wake", "job_id": None, "loan_id": loan_id,
                    "loan_from": lfrom, "seat": None, "picked": picked}
        # prj3#Issue757 J — 관리직 대상이면 **이 배분 id 가 흐름**이다. 살아 있는 관리직도 새 흐름이면 게이트가
        #   «몸체 추가» 를 판정한다(상한·흐름 잠금). 종전엔 흐름을 넘기지 않아 바쁜 팀장·총괄에 대한 배분이
        #   «이미 활동 중» 으로 중단됐다(2026-09-29 codex-arch-checker high). id 는 배분 기록과 같은 값을 쓴다
        jid = job_id or f"fbotdisp-{int(time.time())}-{uuid.uuid4().hex[:8]}"
        gflow = ["--flow", jid] if (_is_nonexec(role) and _multibody_on()) else []
        gate = _hr_gate_run(["wake", "--bot", bot_id] + gflow)
        if gate.returncode != 0 and picked:
            # prj3#Issue838 — 자동 선택 개체를 게이트가 거절하면(수신대기 몸체가 아직 살아 있음 등) 종전 채용으로 물러선다
            picked = dict(picked, fallback=f"wake 거절(exit {gate.returncode}): {(gate.stderr or gate.stdout).strip()[:200]}")
            bot_id, existing, loan_id = hire_bot_id, None, None
        elif gate.returncode != 0:
            raise FbotError(
                f"HR 게이트 재기동 거부·실패(exit {gate.returncode}) — 배분 중단: "
                f"{(gate.stderr or gate.stdout).strip()}"
            )
        else:
            try:
                _g = json.loads(gate.stdout or "{}")
            except ValueError:
                _g = {}
            placement = "body_add" if _g.get("body_add") else "wake"
            job_id = jid
    if not existing:
        # prj3#Issue821 — 채용 경로의 사다리 판정(자리 밖 거부·발굴 안내·parent·seat_id)은 hire_ladder_verdict 한 곳
        ladder = hire_ladder_verdict(prj, role, dispatcher, drole)
        if ladder["reject"]:
            raise PlacementReject(ladder["reject"])
        if dry_run:                               # Issue933 — 게이트 hire 직전까지가 dry-run 의 판정이다(자리 결속 없음)
            return {"bot_id": bot_id, "placement": "hire", "job_id": None, "loan_id": None,
                    "loan_from": None, "seat": ladder["seat"], "picked": picked}
        hire_argv = ["hire", "--bot-id", bot_id, "--role", role,
                     # prj3#Issue731 — 호칭은 hire_title 한 곳. lead 는 --bot-id 명시라도 팀장 호칭이다
                     "--title", hire_title(role, prj, ident),
                     # 체인 기록 필수 — parent 는 깊이 판정(④)의 데이터 원천 (계약 F1 parent_bot_id)
                     #   prj3#Issue821 ⓑ — parent = 배분한 팀장(staff-create 와 같은 규칙). 팀장 아닌 배분자는 종전 전역
                     "--parent", ladder["parent"]]
        if prj is not None:
            # 미해소는 --prj 를 아예 넘기지 않는다 — 게이트가 "전역봇(NULL)" 로 해석한다
            hire_argv += ["--prj", str(prj)]
        hire = _hr_gate_run(hire_argv)
        if hire.returncode != 0:
            raise FbotError(
                f"HR 게이트 채용 거부·실패(exit {hire.returncode}) — 배분 중단: "
                f"{(hire.stderr or hire.stdout).strip()}"
            )
        placement = "hire"
        if ladder["seat"]:                        # prj3#Issue821 ⓒ — 자리 안 채용은 그 자리에 앉힌다(bind 소유 · fail-soft)
            try:
                hire_seat = _org_mod().bind(bot_id, ladder["seat"], prj=prj, apply=True)
            except Exception as e:  # noqa: BLE001
                hire_seat = {"ok": False, "error": f"자리 결속 실패: {e}"}
        # wake·body_add 는 게이트에 흐름으로 넘긴 id 를 그대로 쓴다 — 채용(물러섬 포함)은 새로 발급(spawn 은 기록된 id)
        job_id = job_id or f"fbotdisp-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    return {"bot_id": bot_id, "placement": placement, "job_id": job_id, "loan_id": loan_id,
            "loan_from": lfrom, "seat": hire_seat, "picked": picked}


def host_reboot_resume_prompt(ident: str) -> str:
    """호스트 재부팅 재배분의 이어하기 프롬프트 (prj3#Issue1349 ③) — 원 식별자 + 미커밋 작업물 이어받기 지시. 한 줄."""
    return (f"{ident} 이어서 진행 — 호스트 비정상 재부팅으로 이전 몸체가 중단됐다. 먼저 git status·git diff 로 작업 트리의 "
            f"미커밋 작업물을 확인해 이어받고(되돌리거나 버리지 않는다) 명세의 남은 부분을 마저 구현·검증·커밋한다")


def spawn_dispatch(job_id, by=None, unattended=False) -> dict:
    """원장에 이미 있는 open 배분의 몸체를 세운다 — 배치(`_place_worker`) → next_step → 기동 → spawned_at (prj3#Issue904).

    왜 필요한가 (2026-10-03 실측): `promote_deferred` 가 open 으로 당긴 배분 3건(882 `881eeeb3`·887 `d2a4314b`·864 `05f0369c`)이
      채용·기동 없이 «워커 봇 레코드 부재» 로 정체했다. 몸체를 세우는 판정이 `cmd_dispatch` 안에만 있어 팀장이 cancel·재배분으로
      우회했고, 그때마다 배분자 시간당 백스톱을 썼다.
    ⚠️ 새 배분이 아니다 — 수요측 가드(`judge_demand_guard`)·월 원장은 건드리지 않는다. 전역 동시 상한만 본다(`resume` 과 같은 셈, 자기 제외).
    ⚠️ 살아 있는 몸체 판정은 HR 게이트(wake) 한 곳 — 여기서 다시 하지 않는다.
    ⚠️ 배치는 됐는데 기동만 실패한 행(`spawn_placed_at`·`spawned_at` 없음)은 재시도 때 배치를 건너뛴다 — 방금 채용한 개체는
      checkin 이라 wake 가 «이미 활동 중» 으로 거절한다.
    `unattended`(tick `--pending`) — Agent 형태(prj 미해소)는 무인으로 띄울 수 없어 배치 전에 `drop` 으로 돌려준다.
    반환 `{ok, job_id, worker_bot_id, placement, next_step, spawned}` · 실패는 `ok: False` + `error`(+ `wait`·`drop`).
    입력 오류(배분 없음·open 아님)는 Reject.
    """
    by = by or BOT_ID
    con = connect()
    try:
        row = con.execute("SELECT * FROM job WHERE id = ? AND kind = ?", (job_id, JOB_KIND)).fetchone()
        if row is None:
            raise Reject(1, f"배분 없음: {job_id}")
        if row["status"] != "open":
            raise Reject(1, f"open 배분이 아니다({row['status']}): {job_id} — 미룬 배분은 승격(sweep)·resume 뒤에 기동한다")
        pl = json.loads(row["payload"] or "{}")
        dispatcher = row["owner"]
        drow = con.execute("SELECT role FROM bot WHERE bot_id=?", (dispatcher,)).fetchone()
        drole = (drow["role"] or "") if drow else ""
        known = {r[0] for r in con.execute("SELECT bot_id FROM bot")}
        live = [j for j in active_dispatches(con) if j["status"] == "open" and j["id"] != job_id
                and (j.get("payload") or {}).get("worker_bot_id") in known]
    finally:
        con.close()
    role, ident, prj = pl.get("role"), pl.get("issue") or "", pl.get("prj")
    base = {"job_id": job_id, "issue": ident, "role": role, "worker_bot_id": pl.get("worker_bot_id")}
    if unattended and prj is None:
        return dict(base, ok=False, drop=True, error="prj 미해소 — Agent 형태라 무인 기동 불가(`spawn --job-id` 로 next_step.agent 회수)")
    c_limit = load_policy()["fbot_dispatch_concurrent_limit"]
    if len(live) + 1 > c_limit:
        return dict(base, ok=False, wait=True, error=f"동시 배분 상한 — 활성 {len(live)}건 + 이 배분 > 상한 {c_limit}건")
    wid = pl.get("worker_bot_id")
    if pl.get("spawn_placed_at") and not pl.get("spawned_at") and wid in known:
        pw = {"bot_id": wid, "placement": pl.get("placement"), "loan_id": None, "loan_from": None, "seat": None, "picked": None}
    else:
        explicit = bool(pl.get("bot_explicit"))
        lead_target = (resolve_lead_target(prj) if role == "lead" and prj is not None and not explicit else (None, None))
        try:
            pw = _place_worker(prj, role, ident, dispatcher, drole, bot_id=wid, explicit=explicit,
                               lead_bot=lead_target[0], job_id=job_id,
                               loan_key=pl.get("loan_key"))   # Issue933 — dispatch 가 밝힌 차용 키로 같은 판정
        except (Reject, FbotError) as e:
            # prj3#Issue945 검토 S5 — 배치 거부 사유는 갈 곳(그 prj 팀장 인박스 명령)을 끝에 싣는다. 300자 절단이 운영 id
            #   길이에서 그 명령을 잘랐다(⓪ 사유 332자+). 배치 거부는 전문, 그 밖(인프라 오류 등)은 종전 절단
            res = dict(base, ok=False, error=str(e) if isinstance(e, PlacementReject) else str(e)[:300])
            # prj3#Issue970 ② — 수동 기동(사람·매니저)의 거부는 기동 0회 배분을 open 으로 두지 않는다. 무인(--pending)은
            #   종전 재시도 계약(spawn_attempts → spawn_gave_up)을 따르고, 몸체가 섰던 배분(spawned_at)은 일하는 중일 수 있어 둔다
            if not unattended and not pl.get("spawned_at"):
                res.update(_block_spawn_refused(job_id, dispatcher, by, res["error"], ident, role))
            return res
    wid = pw["bot_id"]
    if pw["placement"] == "human_session":        # prj3#Issue1025 — 사람 세션 결속 관리직: 기동 없음, 배분은 open 유지
        return dict(base, ok=True, worker_bot_id=wid, placement="human_session", spawned={"skipped": "human_session"},
                    human_session_reason=pw.get("human_session_reason"))
    # prj3#Issue1073 — 미룬 배분은 배치 전에 모델을 판정해 payload.model 이 직능 기본값이다. 워커가 정해진 지금 결속 agent 의
    #   model 을 다시 본다(`--model` 명시=model_override 가 있으면 그대로)
    _pm = pl.get("model_override") or pl.get("model")
    if not pl.get("model_override"):
        _am = _agent_model_of(wid)
        if _am:
            try:
                _pm = model_for(role, None, _am)
            except ValueError as e:   # 직능·모델 조합이 해소되지 않으면 override 없이 간다 — 사실은 남긴다(prj3#Issue1188)
                _db().swallowed("lead.dispatch.model_for", e)
    _pm, _pe = esc_body(pl, _pm)                     # prj3#Issue1350_7 — 승급 사다리 칸(enforce 가 watch 에서 실은 값). 비용 가드보다 먼저
    if not _fixed_model(pl):                          # prj3#Issue1153 — 승격 시점의 일일 비용 가드(강등) — 사다리보다 뒤라 비용 가드가 이긴다
        #   prj3#Issue1350_8 — Jev 선택(model_source jev)도 고정이 아니라 건다(사다리가 Jev 시작 칸 위로 올린 값을 비용 가드가 누른다)
        _pm = cost_guard_model(role, None, _pm, {}, pl.get("cwd"))[0]
    # prj3#Issue1349 ③ — 호스트 재부팅 재배분(`host_reboot_prev`)은 이슈 변환·완료 감시를 끈 이어하기 형태로 띄우고 미커밋 작업물 이어받기를
    #   지시한다(원 몸체가 부팅과 함께 죽어 작업 트리에 미커밋 변경이 남아 있다 — 새 이슈 착수로 읽혀 되돌리거나 덮어쓰지 않게). 관리직은 지휘 지시문 그대로
    if pl.get("host_reboot_prev") and not _is_nonexec(role):
        next_step = _spawn_commands(wid, ident, pl.get("cwd") or "", prj, mode="resume", role=role, disp_id=job_id, model=_pm,
                                    isolate=pl.get("isolate"), prompt=host_reboot_resume_prompt(ident), effort=_pe)
    else:
        next_step = _spawn_commands(wid, ident, pl.get("cwd") or "", prj, role=role, disp_id=job_id, model=_pm,
                                    isolate=pl.get("isolate"), effort=_pe)
    # prj3#Issue1204 — 배치 결과(워커·배치 형태)를 **기동 전에** 행에 적는다. 미룬 배분의 `worker_bot_id` 는 배치 전 후보라 낡았을 수 있고,
    #   기동한 fpm-do 가 끝에 `dispatch-record --worker <배치된 봇>` 으로 사후 기록한다 — 그 시점에 행이 아직 낡은 워커면 결속하지
    #   못해 같은 이슈가 `prj3#Issue<N>` 새 행(`parent_ambiguous`)으로 이중 배분됐다(2026-10-27 Issue1198·1196 실측)
    _pre = int(time.time())
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute("SELECT payload FROM job WHERE id = ?", (job_id,)).fetchone()
        p1 = json.loads(cur["payload"] or "{}")
        p1.update({"worker_bot_id": wid, "placement": pw["placement"], "spawn_placed_at": p1.get("spawn_placed_at") or _pre})
        if pw["loan_id"]:
            p1.update({"loan_id": pw["loan_id"], "loan_from": pw["loan_from"]})
        con.execute("UPDATE job SET payload = ? WHERE id = ?", (json.dumps(p1, ensure_ascii=False), job_id))
        con.execute("COMMIT")
    finally:
        con.close()
    # 무인 여부는 문맥으로 넘긴다 — `_spawn_now(next_step)` 1인자 호출 계약을 바꾸면 그것을 바꿔 끼우는 회귀 가짜가 깨진다(prj3#Issue1372_6)
    _SPAWN_CTX["unattended"] = bool(unattended)
    try:
        spawned = _spawn_now(next_step)
    finally:
        _SPAWN_CTX["unattended"] = False
    now = int(time.time())
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute("SELECT payload FROM job WHERE id = ?", (job_id,)).fetchone()
        p2 = json.loads(cur["payload"] or "{}")
        p2.update({"worker_bot_id": wid, "placement": pw["placement"], "spawn_placed_at": p2.get("spawn_placed_at") or now})
        if pw["loan_id"]:
            p2.update({"loan_id": pw["loan_id"], "loan_from": pw["loan_from"]})
        if spawned.get("ok"):
            p2["spawned_at"] = now                 # prj3#Issue814 — watch 출근 유예의 기준 시각
            p2.setdefault("spawned_by", SPAWN_MARK_BY)   # prj3#Issue1034 — 퇴근 해제(dispatch-claim --release)가 걸리는 표지
        _hlr = _host_launch_record(spawned)        # prj3#Issue1372_6 — Orca 경로의 기동 결과(성공·오류)를 원장에. fpm-do 경로는 빈 값
        if _hlr:
            p2["host_launch"] = _hlr
        con.execute("UPDATE job SET payload = ? WHERE id = ?", (json.dumps(p2, ensure_ascii=False), job_id))
        _ev(con, by, "spawn", f"{job_id} → {wid} ({pw['placement']}){'' if spawned.get('ok') else ' 기동 실패'}"[:120], job_id)
        _ev(con, wid, "assigned", f"← {dispatcher}: {ident[:80]}", job_id)
        con.execute("COMMIT")
    finally:
        con.close()
    res = dict(base, ok=bool(spawned.get("ok")), worker_bot_id=wid, placement=pw["placement"],
               next_step=next_step, spawned=spawned)
    if pw["seat"] is not None:
        res["seat"] = pw["seat"]
    if pw["picked"]:
        res["seat_pick"] = pw["picked"]
    if not spawned.get("ok"):
        res["error"] = str(spawned.get("reason") or spawned.get("error") or spawned)[:200]
        if next_step.get("run") != "fpm_do":
            res["drop"] = True                     # Agent 형태 — 무인 재시도로는 안 뜬다
    return res


def _block_spawn_refused(job_id, dispatcher, by, error, ident, role) -> dict:
    """기동 0회 배분의 배치 거부 → `blocked(spawn_refused)` + 배분자 통지 (prj3#Issue970 ②) — spawn 결과에 합칠 dict.

    종전엔 거부 뒤에도 open 이라 watch 적체 B 의 «정상»(checkin·lease 유효)에 숨어 lease 만료 reap 까지 무신호였다.
    조건부 UPDATE(open 만)라 경합·재실행에 멱등. 통지는 기동 주체가 배분자가 아닐 때만 — 배분자 본인은 이 결과를 받는다.
    통지 실패는 원장 전이를 되돌리지 않는다(blocked 는 hub 보드 ⛔ 로 보인다)."""
    now = int(time.time())
    info = {"error": str(error)[:600], "at": now, "by": by or BOT_ID}
    con = connect()
    try:
        cur = con.execute(
            "UPDATE job SET status = 'blocked', blocked_since = ?,"
            " payload = json_set(payload, '$.blocked_by', 'spawn_refused', '$.spawn_refused', json(?))"
            " WHERE id = ? AND kind = ? AND status = 'open'",
            (now, json.dumps(info, ensure_ascii=False), job_id, JOB_KIND))
        if cur.rowcount != 1:
            return {}
        _ev(con, by or BOT_ID, "blocked", f"{job_id}: spawn_refused — {info['error']}"[:120], job_id)
    finally:
        con.close()
    out = {"blocked": "spawn_refused",
           "next": (f"배분 {job_id} 를 blocked(spawn_refused) 로 두었다 — 원인을 해소한 뒤 cancel --job-id {job_id} 하고 "
                    f"다시 dispatch --spawn 한다(거부 사유는 위 error)")}
    if dispatcher and dispatcher != (by or BOT_ID):
        body = (f"[기동 거부] 배분 {job_id} ({ident or '?'} · {role or '?'}) — {by or BOT_ID} 의 기동이 배치 판정에서 거부돼 "
                f"워커가 한 번도 뜨지 않았다: {info['error'][:300]}. 원장은 blocked(spawn_refused).\n"
                f"- 다시 시킬 일이면: python3 {HOOKS_GUIDE}/fbot-lead.py cancel --job-id {job_id} --reason \"<사유>\" 뒤 dispatch --spawn\n"
                f"- 무의미해졌으면: cancel 만")
        try:
            r = _inbox_mod().send(dispatcher, body, from_bot=by or "", req_kind="defer", corr_id=job_id,
                                  spawn=False, from_human=False)
            out["notified"] = {"to": dispatcher, "ok": bool(r.get("ok")), "id": r.get("id"), "error": r.get("error")}
        except Exception as e:  # noqa: BLE001 — 통지 실패가 원장 전이를 되돌리지 않는다
            out["notified"] = {"to": dispatcher, "ok": False, "error": f"{type(e).__name__}: {e}"}
    return out


def spawn_pending(by=None, dry_run=False, only=None) -> list:
    """`spawn_pending` 표지가 있는 open 배분을 전부 기동한다 — tick worker 가 sweep 뒤에 돈다 (prj3#Issue904).

    표지는 `promote_deferred` 가 승격과 함께 남긴다. 결과별 처리(판정은 이 함수 한 곳):
      · 성공 → 표지 해제 · 동시 상한(`wait`) → 표지 유지·시도 미계수(다음 tick)
      · 무인 불가(`drop` — Agent 형태)·입력 오류(open 아님) → 표지 해제 + `spawn_gave_up`
      · 그 밖의 실패 → `spawn_attempts` +1, `RETRY_LIMIT` 에 이르면 표지 해제 + `spawn_gave_up` — 그 뒤는 watch 적체가 드러낸다
    이미 기동된 행(`spawned_at`)은 대상이 아니다 — 중복 기동 방지(prj3#Issue992 ②). 남은 낡은 표지는 실행 때 걷는다(watch 적체 가림 방지).
    `only` 가 있으면 그 job id 만(sweep 이 방금 승격한 분을 이어 기동 — tick 주기 공백 제거).
    """
    con = connect()
    try:
        marked = [j for j in active_dispatches(con)
                  if j["status"] == "open" and (j.get("payload") or {}).get("spawn_pending")
                  and (only is None or j["id"] in only)]
        rows = [j for j in marked if not j["payload"].get("spawned_at")]
        stale = [j["id"] for j in marked if j["payload"].get("spawned_at")]
        if stale and not dry_run:
            con.execute("BEGIN IMMEDIATE")
            for jid in stale:
                con.execute("UPDATE job SET payload = json_remove(payload, '$.spawn_pending') WHERE id = ?", (jid,))
            con.execute("COMMIT")
    finally:
        con.close()
    if dry_run:
        return [{"job_id": j["id"], "issue": j["payload"].get("issue"), "role": j["payload"].get("role"),
                 "worker_bot_id": j["payload"].get("worker_bot_id")} for j in rows]
    out = []
    for j in rows:
        try:
            r = spawn_dispatch(j["id"], by=by, unattended=True)
        except Reject as e:
            r = {"job_id": j["id"], "ok": False, "drop": True, "error": e.reason}
        con = connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute("SELECT payload FROM job WHERE id = ?", (j["id"],)).fetchone()
            p2 = json.loads(cur["payload"] or "{}") if cur else {}
            if r.get("ok"):
                p2.pop("spawn_pending", None)
            elif not r.get("wait"):
                n = int(p2.get("spawn_attempts") or 0) + (0 if r.get("drop") else 1)
                p2["spawn_attempts"] = n
                p2["spawn_error"] = str(r.get("error") or "")[:200]
                if r.get("drop") or n >= RETRY_LIMIT:
                    p2.pop("spawn_pending", None)
                    p2["spawn_gave_up"] = int(time.time())
            if cur:
                con.execute("UPDATE job SET payload = ? WHERE id = ?", (json.dumps(p2, ensure_ascii=False), j["id"]))
            con.execute("COMMIT")
        finally:
            con.close()
        out.append({k: v for k, v in r.items() if k != "next_step"})
    return out


def cmd_spawn(args) -> int:
    """open 배분 몸체 기동 (prj3#Issue904) — `--pending`(승격 표지 전부, tick) 또는 `--job-id`(한 건, 매니저·사람)."""
    if args.pending:
        rows = spawn_pending(by=args.by, dry_run=args.dry_run)
        emit({"ok": True, "action": "spawn", "mode": "dry-run" if args.dry_run else "apply",
              ("targets" if args.dry_run else "spawned"): rows, "count": len(rows)})
        return 0
    if args.dry_run:
        con = connect()
        try:
            r = con.execute("SELECT status, payload FROM job WHERE id = ? AND kind = ?", (args.job_id, JOB_KIND)).fetchone()
        finally:
            con.close()
        if not r:
            raise Reject(1, f"배분 없음: {args.job_id}")
        p = json.loads(r["payload"] or "{}")
        emit({"ok": r["status"] == "open", "action": "spawn", "mode": "dry-run", "job_id": args.job_id,
              "status": r["status"], "worker_bot_id": p.get("worker_bot_id"), "role": p.get("role"), "prj": p.get("prj")})
        return 0
    res = spawn_dispatch(args.job_id, by=args.by)
    emit(dict(res, action="spawn"))
    # Agent 형태(prj 미해소)는 실패가 아니다 — dispatch 와 같이 next_step.agent 를 호출자가 Agent 도구로 띄운다
    return 0 if res.get("ok") or (res.get("next_step") or {}).get("run") == "agent" else 2


def resolve_dispatcher(by) -> str:
    """배분자(--by) 해소 단일 지점 (prj3#Issue1177) — 신원 판정은 fbot-ident 한 곳(`caller_bot`·`bot_caller_error`).

    * 명시 `--by`: 봇 세션이면 호출 세션 본인이어야 한다(남의 이름 금지 — prj3#Issue960 계약). 사람 세션은 종전대로 통과
    * 생략: 호출 세션의 결속 신원(`FBOT_ID` → 결속 슬롯). 신원이 없을 때(사람 세션)만 전역 팀장 `BOT_ID`
    기본값이 전역 팀장으로 고정돼 있으면 결속 봇이 `--by` 를 빠뜨릴 때 남의 서킷브레이커에 막히고 원장 체인이 오염된다.
    """
    ident = _ident_mod()
    explicit = (by or "").strip()
    who = explicit or ident.caller_bot()
    err = ident.bot_caller_error(who, "배분")
    if err:
        raise Reject(2, err)
    return who or BOT_ID


def cmd_dispatch(args) -> int:
    """배분 요청 — ① 수요측 가드 ② HR 게이트 hire(채용) ③ 배분 기록(F4).

    스폰 **집행**은 fpm-do/Agent 몫이다 — 여기서는 채용과 기록까지만.
    착수 가능 판정은 pending(issue-map)이 재료다 — 배분 요청은 그 판정을 재현하지 않는다.
    """
    # prj3#Issue1259 — 배분자 신원 출처: 명시 `--by` · 결속(FBOT_ID·슬롯) · 폴백(신원 없는 사람 세션 → 전역 팀장 기본값).
    #   해소 뒤에는 구분이 사라지므로 해소 **전에** 잡는다. ⓪ cross 거부 문구가 폴백일 때만 사람 세션용으로 바뀐다(판정은 그대로)
    _by_src = ("explicit" if (getattr(args, "by", None) or "").strip()
               else "bound" if _ident_mod().caller_bot() else "default")
    args.by = resolve_dispatcher(getattr(args, "by", None))   # prj3#Issue1177 — 이하 모든 `args.by` 는 해소된 배분자
    # Issue526 — 식별자 축을 넓힌다. 단일 `--issue` 가 없는 작업(크로스 프로젝트 조사 등)이
    #   정규 경로를 못 써서 `dispatch-record` 로 우회하던 것이 `logged` 의 발생 원인이었다.
    #   ⚠️ payload 키는 `issue` 그대로 둔다 — status/sweep/queue 등 소비처 9곳이 전부
    #   `payload.get("issue")` 를 읽는다. 키를 바꾸면 그 전부가 조용히 빈 값을 보게 된다.
    #   구분이 필요하면 `ident_kind` 를 본다.
    # prj3#Issue874 — 동시 지정은 topic 이 payload·워커 프롬프트 어디에도 안 남고 버려진다(2026-09-29 scout draft 재작성
    #   지시 유실 실발생 `fbotdisp-1790634781-d5f9e19b`). payload.issue 계약(위)을 지키려 부가 지시 보존 대신 거부한다
    if args.issue and (getattr(args, "topic", None) or "").strip():
        raise Reject(2, "--issue 와 --topic 은 동시에 줄 수 없다 — topic 이 워커에 전달되지 않고 버려진다. "
                        "지시를 전하려면 이슈 본문(`* 상세`)에 적거나 --topic 만 쓴다")
    if (getattr(args, "publish_approved_by", None) or "").strip() and getattr(args, "deferred_until", None):
        raise Reject(2, "--publish-approved-by 는 --deferred-until 과 함께 줄 수 없다 — 승인은 24시간 1회용이라 미룬 배분의 "
                        "승격 기동에 닿지 못한다(prj3#Issue1043). 승격 뒤 새 승인으로 배분한다")
    ident = (args.issue or getattr(args, "topic", None) or "").strip()
    if not ident:
        raise Reject(2, "배분 식별자가 없다 — --issue 또는 --topic 중 하나는 필수다")
    ident_kind = "issue" if args.issue else "topic"
    # prj3#Issue1284 ② — Req 를 지목한 topic 은 경고. dry-run·미룬 배분 반환보다 앞에서 계산해 모든 경로가 stderr 로 받는다
    _rq_warn = topic_req_warning(ident) if ident_kind == "topic" else None
    if _rq_warn:
        print(f"[fbot-lead] ⚠️ {_rq_warn}", file=sys.stderr)
    if args.issue:
        # prj3#Issue761 — `--issue 727`(맨 숫자)을 그대로 적으면 sweep 대조(`Issue<N>:` 헤더)·중복 판정·이슈맵이
        #   전부 빗나가 open 이 영구 잔류하고 fpm-do 사후 기록이 두 번째 줄로 붙었다. 기록 형식으로 적는다
        ident = _canon_issue(ident)
    # prj3#Issue849 — 몸체 모델 판정은 가드·채용·기록 **전**에 한다. 허용 목록 밖 fable·별칭 밖 값이면
    #   배분 행을 남기지 않고 거부한다(rc 2 — 입력 오류). 통과한 값은 payload 에 남아 재스폰이 같은 override 를 쓴다
    _mo = getattr(args, "model", None)
    try:
        body_model = model_for(args.role, _mo)
    except ValueError as e:
        raise Reject(2, str(e))

    cwd = os.path.abspath(os.path.expanduser(args.cwd))
    workflow = load_workflow(cwd)
    # prj 해소 (prj3#Issue479) — cwd 는 workflow 만 해소하고 prj 는 버려지고 있었다. 그 결과
    #   전 봇이 prj=NULL 로 등록되어 "어느 prj 담당인가" 를 물을 수 없었다(2026-08-31 실측 13/13).
    prj = resolve_prj(cwd)
    if getattr(args, "isolate", False):           # prj3#Issue1222 — 격리 불가 조합은 멱등·가드·채용·기록 전에 거부(미룬 배분 포함)
        _isolate_gate(cwd, prj)
    # prj3#Issue945 — 인력 확보 사다리 ⓪ cross: 팀장이 **남의 prj 일**을 시키면 그 prj 팀장 인박스로 보낸다.
    #   대상 prj 를 cwd 로 확정한 직후 — 자리 개체 선택(`seat_pick`)·차용(`loan_reject`)·채용 사다리가 그 prj 자리를 «내 팀
    #   자리» 로 잘못 고르기 전이고, Jev 모델 판정(외부 호출)·수요측 가드보다 앞이다. 판정은 fbot-org `cross_step` 한 곳 —
    #   `staffing`·`hire_ladder_verdict` 가 `ladder_step(by=…)` 로 같은 함수를 탄다. dry-run·미룬 배분도 여기서 같은 거부
    _xs = _cross_verdict(prj, args.role, getattr(args, "by", None) or BOT_ID, by_source=_by_src)
    if _xs:
        raise PlacementReject(_xs["reason"])
    # prj3#Issue997 ② — 멱등: 같은 일의 활성 배분이 있으면 기존 job id 를 돌려준다. Jev 판정·수요 가드·채용 **전** —
    #   이미 세어진 배분이라 가드에 다시 걸 일도, 새로 채용할 일도 없다. 미룬 배분은 선행 검증 뒤(`_record_deferred_dispatch`)
    _ex = None
    if not getattr(args, "deferred_until", None):
        _c = connect()
        try:
            _ex = existing_dispatch(_c, cwd, prj, ident, args.role, args.bot_id)
        finally:
            _c.close()
    if _ex:
        emit(_existing_result(_ex))
        return 0
    # prj3#Issue1236 P3-d — 실행 그래프 구동 표지. 거부는 Jev·가드·채용·기록 **전**(원장 무변화). 판정은 issue-map 소유
    _graph = {}
    if getattr(args, "from_graph", False):
        if ident_kind != "issue":
            raise Reject(2, "--from-graph 는 --issue 배분에만 쓴다 — 그래프 노드는 이슈다(topic 배분은 노드가 없다)")
        if getattr(args, "deferred_until", None):
            raise Reject(2, "--from-graph 는 --deferred-until 과 함께 줄 수 없다 — 그래프 상태는 미룬 사이에 바뀐다. 승격 뒤 다시 판정해 배분한다")
        _graph = graph_marks(cwd, ident)
    # prj3#Issue863_6 — `--model` 이 없고 직능이 정책 `dispatch.jev_roles` 에 있으면 Jev 가 몸체 모델을 고른다(위 model_for 는
    #   입력 검증·기본값). 질문 = topic, 이슈 배분은 대상 repo 의 이슈 제목 한 줄. dry-run 은 부르지 않는다(기록 없음 계약)
    _q = ident if ident_kind == "topic" else _issue_title(cwd, ident)
    #   prj3#Issue1343 S1 — 정책 `dispatch.context` 가 켜져 있으면(shadow·enforce) 이슈 목적·명세 첫 줄들을 질문에 보강한다
    _cm, _cn = _dispatch_context_policy()
    _xc = _issue_context(cwd, ident, _cn) if (_cm != "off" and ident_kind == "issue") else ""
    body_model, _mmeta = dispatch_model(args.role, _mo, _q, prj, dry_run=bool(getattr(args, "dry_run", False)), extra_context=_xc or None)
    pol = load_policy()
    _actor = getattr(args, "by", None) or BOT_ID   # prj3#Issue613 — 배분자별 축
    con = connect()
    try:
        guard = judge_demand_guard(con, pol, _actor, ident, prj, role=args.role,
                                   breaker_ack=getattr(args, "breaker_ack", None))  # ① 통과 못 하면 Reject → exit 1
    finally:
        con.close()

    # prj3#Issue538: 배분자 실재 확인. `job.owner_id` 가 `bot(bot_id)` FK 라 없는 봇이면
    #   INSERT 가 실패한다. **dry-run 보다 앞**에 둔다 — dry-run 의 계약이 "가드 판정까지"
    #   (Issue933 — 게이트 호출 직전의 배치 판정까지 확장)이고 배분자 실재는 가드의 일부다. 뒤에 두면 dry-run 이 없는 배분자를 허가한다.
    #   ⚠️ sqlite3.Connection 의 `with` 는 트랜잭션 컨텍스트일 뿐 커넥션을 닫지 않는다.
    dispatcher = getattr(args, "by", None) or BOT_ID
    _c = connect()
    try:
        _drow = _c.execute("SELECT role FROM bot WHERE bot_id=?", (dispatcher,)).fetchone()
        if not _drow:
            if not str(dispatcher).startswith("fbot-"):   # prj3#Issue1259 — 봇 id 형식이 아니면 사람 세션 id 등 — 채용 대상이 아니다
                raise Reject(1, f"배분자가 대장에 없다: {dispatcher} — 사람 세션은 배분자가 아니다(채용 대상도 아니다). 타 prj 일이면 그 prj 팀장 "
                                f"인박스로 보낸다: fbot-inbox.py send --to <팀장 bot_id> --from-session <세션 id> --prj <번호> --body \"<요지·기한>\"")
            raise Reject(1, f"배분자가 대장에 없다: {dispatcher} (채용이 먼저다)")
        # prj3#Issue608 — **계층 건너뛰기 금지** (사용자 지적 2026-09-09):
        #   *"회장이나 사장이 말단 사원에게 일을 시키는 꼴이다. 전체 구조를 아는 관리자가 시켜야 한다."*
        #   prj3#Issue757 F — 총괄의 상대는 **팀장(과 동급 총괄)뿐**이다. 판정은 `chief_target_reject` 한 곳.
        _drole = (_drow[0] or "") if not isinstance(_drow, dict) else (_drow["role"] or "")
        _why = chief_target_reject(_drole, args.role or "")
        if _why:
            raise Reject(1, _why)
        # prj3#Issue1387 ⓐ — 명시 `--request` 가 없으면 배분 식별자가 지목한 Req 헤더의 요청 id 로 잇는다(후보 정확히 1건일 때만)
        if not getattr(args, "request", None):
            args.request = request_from_req_header(_c, cwd, ident, dispatcher) or getattr(args, "request", None)
        # prj3#Issue773 ③ — 이 배분이 처리하는 인박스 요청. 판정은 fbot-inbox `request_link_error` 한 곳
        if getattr(args, "request", None):
            _rerr = _inbox_mod().request_link_error(_c, args.request, dispatcher)
            if _rerr:
                raise Reject(1, _rerr)
        # prj3#Issue997 ① — 잇는 요청(명시·topic 안 id)을 다른 살아 있는 몸체가 집었으면 거부. 판정은 fbot-inbox 한 곳
        _refs = request_refs(ident, getattr(args, "request", None))
        for _ref in _refs:
            _cerr = _inbox_mod().dispatch_claim_error(_c, _ref, dispatcher)
            if _cerr:
                raise Reject(1, _cerr)
    finally:
        _c.close()

    lead_target = (resolve_lead_target(prj) if args.role == "lead" and prj is not None
                   and not args.bot_id else (None, None))
    # prj3#Issue1080 — 재직 자리 봇을 건너뛰는 미등록 --bot-id 는 입구에서 거부(dry-run·미룬·실배분 공통)
    _seat_why = seat_bot_id_reject(prj, args.role, args.bot_id, bool(getattr(args, "new_bot", False))) \
        if not lead_target[0] else None
    if _seat_why:
        raise PlacementReject(_seat_why)
    # Issue933 — 차용 일 키를 topic 과 분리한다. 기록(payload `loan_key`)은 spawn·재스폰이 같은 키로 판정하게 하려는 것
    loan_key = (getattr(args, "loan_key", None) or "").strip() or None
    # prj3#Issue1375_4 — 외부 구현 적격(F1~F4). 비차단(실패는 fit None) · developer+이슈 배분 밖은 None(기록은 null — 기능 이전 배분과 구분)
    #   dry-run 은 Jev shadow 를 부르지 않는다(기록 없음 계약)
    _ofit = dispatch_outer_fit(cwd, ident, ident_kind, args.role, prj, jev=not args.dry_run)
    if args.dry_run:
        # Issue933 — 실배분과 같은 배치 판정(_place_worker)을 게이트 호출 직전까지 탄다. 거부는 실배분과 같은 Reject(rc 1).
        #   미룬 배분은 기록 시점에 배치하지 않으므로(승격 뒤 spawn 이 배치) dry-run 도 배치를 보지 않는다
        pv = None
        if not getattr(args, "deferred_until", None):
            pv = _place_worker(prj, args.role, ident, dispatcher, _drole, bot_id=args.bot_id,
                               explicit=bool(args.bot_id), lead_bot=lead_target[0], loan_key=loan_key, dry_run=True)
        emit({"ok": True, "action": "dispatch", "mode": "dry-run", "verdict": "허가",
              "dispatched_by": dispatcher,
              "issue": ident, "ident_kind": ident_kind, "role": args.role,
              "workflow": workflow, "prj": prj, "guard": guard,
              **({"deferred_until": args.deferred_until} if getattr(args, "deferred_until", None) else {}),
              # Issue692 — lead 배분이 누구에게 가는지(기존 팀장 wake / 신규 채용 이름)를 미리 보인다
              **({"lead_target": {"bot_id": lead_target[0],
                                  "hire_title": lead_target[1]}} if lead_target[0] else {}),
              **({"worker_bot_id": pv["bot_id"], "placement": pv["placement"],
                  **({"loan_id": pv["loan_id"], "loan_from": pv["loan_from"]} if pv["loan_id"] else {}),
                  **({"seat": pv["seat"]} if pv["seat"] else {}),
                  **({"seat_pick": pv["picked"]} if pv["picked"] else {})} if pv else {}),
              **({"loan_key": loan_key} if loan_key else {}),
              "outer_fit": _ofit})
        return 0

    if getattr(args, "deferred_until", None):
        return _record_deferred_dispatch(args, ident, ident_kind, body_model, _mmeta, _mo, cwd, workflow, prj,
                                         dispatcher, lead_target, outer_fit=_ofit)

    # ② HR 게이트 경유 배치 — 게이트 없는 스폰 경로 금지 (계약 §호출 경계). 판정은 _place_worker 한 곳(prj3#Issue904 — spawn 공용)
    pw = _place_worker(prj, args.role, ident, dispatcher, _drole, bot_id=args.bot_id,
                       explicit=bool(args.bot_id), lead_bot=lead_target[0], loan_key=loan_key)
    bot_id, placement, job_id = pw["bot_id"], pw["placement"], pw["job_id"]
    loan_id, _lfrom, hire_seat, picked = pw["loan_id"], pw["loan_from"], pw["seat"], pw["picked"]

    # ③ 배분 기록 — bot_id=fbot-lead 귀속(F4) + 원장 증분(BEGIN IMMEDIATE 재검증)
    now = int(time.time())
    # prj3#Issue931 ② — 잘린 배분의 몸체 하한. 잘림은 워커 id 가 정해진 **뒤**에야 판정된다(기동 줄 길이가 id 에 달렸다) —
    #   판정은 기동과 같은 함수(prompt_cut → _spawn_commands). `--model` 명시면 판정하지 않는다(clamp 밖)
    # prj3#Issue1073 — 결속 agent 자리면 그 agent 의 frontmatter `model:` 이 몸체 모델이다(Jev·직능 기본값 대신). 자리는 워커 id 가
    #   정해진 뒤에야 안다. `--model` 명시는 그대로 이긴다. 하한·Fable 허용 목록은 model_for 가 적용한다
    _am = None if _mo else _agent_model_of(bot_id)
    if _am:
        _bm = model_for(args.role, None, _am)
        if _bm != body_model or _mmeta.get("source") == "jev":
            body_model, _mmeta = _bm, {"source": "agent", "reason": "agent_model", "static": _bm}
    body_model, _mmeta = cut_floor_model(args.role, _mo, body_model, _mmeta, not _mo and prompt_cut(
        bot_id, ident, cwd, prj, args.role, job_id, body_model))
    body_model, _mmeta = cost_guard_model(args.role, _mo, body_model, _mmeta, cwd)   # prj3#Issue1153 — 일일 비용 가드(강등)
    # 계약 §레지스트리 스키마: "어느 prj 일을 했나" 는 **작업 기록**이 답한다 — bot.prj(주 담당)와
    #   축이 다르므로 배분 원장에도 남긴다(겸임은 기록 레벨에서 표현된다).
    payload = {"issue": ident, "ident_kind": ident_kind, "role": args.role, "model": body_model,
               "worker_bot_id": bot_id, "cwd": cwd, "workflow": workflow, "prj": prj,
               "summary": dispatch_summary(ident)}   # prj3#Issue1011 — hub 카드용 1줄(topic 폴백 가능)
    if _mo:                                       # prj3#Issue849 — 재스폰(worker_died·quota·resume)이 같은 override 를 쓴다
        payload["model_override"] = _mo
    payload["outer_fit"] = _ofit                  # prj3#Issue1375_4 — 출근 brief 적격 1줄·outer-report «적격 n · 그중 호출 m» 의 재료
    payload["model_source"] = _mmeta.get("source")   # prj3#Issue863_6 — override·jev·static
    payload["model_reason"] = _mmeta.get("reason")
    if _mmeta.get("event_id"):                    # prj3#Issue863_2 — 선택 기록(sel_event)과 배분 결과를 잇는 키(selection.py stats)
        payload["sel_event"] = _mmeta["event_id"]
    _msrc = _mmeta.get("source")
    if _msrc == "jev" and not _mo:                # 재기동·기상은 재판정하지 않는다 — 고른 모델을 override 자리에 남긴다
        payload["model_override"] = body_model
    if getattr(args, "isolate", False):           # prj3#Issue1191 — 배분 결과를 격리 worktree 에서 받는다(네이티브 격리 옵션을 기동 줄에 싣는다)
        payload["isolate"] = _isolation().worktree_name(job_id)
        payload["isolate_engine"] = _isolate_engine(prj)   # ⓑ — 회수·요약이 기본값을 추정하지 않게 배분 시점에 남긴다
    if getattr(args, "request", None):            # prj3#Issue773 ③ — sweep 이 이 배분을 닫으면 요청도 닫힌다
        payload["request_id"] = args.request
    if (getattr(args, "note", None) or "").strip():   # prj3#Issue1178 — 지시 본문(topic 은 요지만). 지시서가 워커 출근 컨텍스트에 싣는다
        payload["note"] = args.note.strip()
    if _expect_paths(args, cwd):                  # prj3#Issue929 — 산출 계약. sweep 이 topic 배분 완료 증적으로 대조한다
        payload["expect"] = _expect_paths(args, cwd)
    if loan_id:                                   # prj3#Issue757 T13 — 차용 배분: 소속은 원 팀 그대로, 기록만 잇는다
        payload.update({"loan_id": loan_id, "loan_from": _lfrom})
    if loan_key:                                  # Issue933 — 재스폰·spawn 이 같은 차용 키로 판정한다
        payload["loan_key"] = loan_key
    if guard.get("breaker_ack"):                  # prj3#Issue952 — 서킷브레이커 해제 증적. streak 루프가 여기서 끊는다
        payload["breaker_ack"] = guard["breaker_ack"]
    _sm = _state_mod()                            # prj3#Issue757 T15 ⑥ — 어느 몸체(세션·흐름)가 배분했나
    if _sm is not None:
        payload.update(_sm.body_stamp())
    con = connect()
    try:
        # prj3#Issue749 — «사람에게 의뢰를 받은 세션» 기록. 워커의 질문이 이 세션으로 올라간다.
        #   판정은 fbot-inbox.py requester_of 단일 지점(사람 세션 env > 받은 배분 상속 > 인박스 요청).
        _req = None
        if getattr(args, "requester_session", None):
            _req = {"session": args.requester_session, "via": "explicit", "ref": None, "ambiguous": False}
        else:
            try:
                _req = _inbox_mod().requester_of(con, dispatcher, env=os.environ)
            except Exception as _e:   # 기록 실패가 배분을 막지 않는다 — 질문 시점에 계보로 다시 판정한다
                print(f"[fbot-lead] requester 판정 실패(배분은 진행): {_e}", file=sys.stderr)
        if _req:
            payload.update({"requester_session": _req["session"], "requester_via": _req["via"]})
            if _req.get("ref"):
                payload["requester_ref"] = _req["ref"]
            if _req.get("ambiguous"):
                payload["requester_ambiguous"] = True
        # prj3#Issue739 M1-2 — 배분 계보. 판정은 fbot-state `dispatch_lineage` 단일 지점(dispatch-record 와 같은 규칙):
        #   명시 --parent-dispatch > 몸체 흐름 FBOT_FLOW(T15) > 배분자가 worker 인 미종결 배분 1건 > root · 2건+ 는 고르지 않는다
        if _sm is not None:
            _lin = _sm.dispatch_lineage(con, dispatcher, getattr(args, "parent_dispatch", None),
                                        os.environ.get("FBOT_FLOW") or None)
            payload.update(_sm.lineage_fields(_lin, job_id))   # root_dispatch_id 는 부모 없으면 자기 id
            # prj3#Issue1235 P3-c — 홉 사유. 같은 판정 단일 지점(fbot-state `hop_reason_fields`) — 필드명 `payload.hop_reason`
            payload.update(_sm.hop_reason_fields(con, _lin, getattr(args, "hop_reason", None),
                                                 payload.get("issue"), payload.get("prj")))
        payload.update(_graph)                        # prj3#Issue1236 P3-d — 실행 그래프 구동 표지(--from-graph 일 때만)
        # prj3#Issue1081 ⓑ — 상위 지시 상속. 실패가 배분을 막지 않는다(경고만)
        try:
            _bsrc = upstream_sources(con, payload, ident, getattr(args, "request", None))
            if _bsrc:
                payload["brief_path"] = write_brief(job_id, ident, _bsrc, repo=target_repo(payload))
                _miss = brief_missing(ident, _bsrc)
                if _miss:
                    payload["brief_missing"] = _miss
                    print(f"[fbot-lead] 상위 지시의 조항이 topic 에 없다({', '.join(_miss)}) — 지시서 {payload['brief_path']} 로 상속", file=sys.stderr)
        except Exception as _e:   # noqa: BLE001
            print(f"[fbot-lead] 상위 지시 상속 실패(배분은 진행): {_e}", file=sys.stderr)
        # 쓰기 도중 예외는 close 시 미커밋 트랜잭션이 자동 폐기된다(원자성 유지).
        # prj3#Issue696 — 월 상한 재검증 거부는 없앴다(월 상한은 알림 전용). 원장 증분은 유지 —
        #   비용 추세를 보는 계기판이다.
        con.execute("BEGIN IMMEDIATE")
        # prj3#Issue997 — 앞 판정과 이 쓰기 사이에 다른 몸체가 같은 일·요청을 기록했을 수 있다(실측 3초 간격). 락 안 재검증
        _ex = existing_dispatch(con, cwd, prj, ident, args.role, args.bot_id)
        if _ex:
            con.execute("ROLLBACK")
            emit(_existing_result(_ex))
            return 0
        for _ref in _refs:
            _cerr = _inbox_mod().dispatch_claim_error(con, _ref, dispatcher)
            if _cerr:
                con.execute("ROLLBACK")
                raise Reject(1, _cerr)
        # prj3#Issue1043 — publish 승인 id 소진: 검증·open→consumed·그 봇 귀속을 배분 기록과 한 트랜잭션에(거부면 배분 행 없음)
        _pa = (getattr(args, "publish_approved_by", None) or "").strip()
        if _pa:
            try:
                _consume_publish_approval(con, _pa, prj, bot_id, now)
            except Reject:
                con.execute("ROLLBACK")
                raise
            payload["publish_approval"] = _pa
        month = month_key()
        con.execute(
            "INSERT INTO kv (ns, key, value, expires_at, updated_at, updated_by)"
            " VALUES (?,?,?,NULL,?,?)"
            " ON CONFLICT(ns, key) DO UPDATE SET"
            "   value = CAST(CAST(value AS INT) + 1 AS TEXT), updated_at = excluded.updated_at",
            (DISPATCH_NS, month, "1", now, BOT_ID),
        )
        # prj3#Issue538: `owner` 는 **배분자**다. 전역 하나로 고정하면 prj PM 이 배분해도
        #   원장에는 전역 봇이 시킨 것으로 남아 **총괄→PM→워커 체인이 원리적으로
        #   기록될 수 없다**(실측: dispatch 1건이 전부 taskmgr owner).
        # ⚠️ 예산·상한 원장 키(DISPATCH_NS)는 위에서 **BOT_ID 로 전역 합산**한다 —
        #   배분자별로 갈리면 PM 을 늘리는 것만으로 3중 폭주 가드를 우회할 수 있다.
        con.execute(
            "INSERT INTO job (id, store, kind, status, payload, result, attempts,"
            " owner, lease_until, blocked_since, created_at)"
            " VALUES (?,?,?,?,?,NULL,0,?,NULL,NULL,?)",
            (job_id, "fbot", JOB_KIND, "open", json.dumps(payload, ensure_ascii=False),
             dispatcher, now),
        )
        _ev(con, dispatcher, "dispatch", f"→ {bot_id}: {ident[:80]}", job_id)     # prj3#Issue575
        _ev(con, bot_id, "assigned", f"← {dispatcher}: {ident[:80]}", job_id)
        con.execute("COMMIT")
        _ev_notify(dispatcher, "dispatch", job_id)
        spent_after = dispatched_this_month(con, month)
    finally:
        con.close()

    # prj3#Issue696 — 월 상한 **도달 알림**(차단 아님). 증분이 락 안에서 1씩 오르므로
    #   정확히 상한과 같아지는 배분은 달마다 하나뿐이다 — 별도 중복 억제 원장이 필요 없다.
    m_limit = pol["fbot_dispatch_monthly_limit"]
    if spent_after == m_limit:
        try:
            mq_alert(f"fbot 월 배분 {month} {spent_after}건 — 알림 기준 {m_limit}건 도달(차단 아님). "
                     f"비용 추세 확인용. 폭주 차단은 동시·같은 일 반복·되풀이 속도·배분자 백스톱·연속 실패 가드가 맡는다",
                     topic="fbot.cost.guard", key=f"dispatch-month:{month}")      # prj3#Issue1322_4 — 사람 할 일 없음: log + digest
        except Exception as _e:  # 알림 실패가 배분을 되돌리지 않는다 — 이미 기록됐다
            print(f"[fbot-lead] 월 배분 알림 실패: {_e}", file=sys.stderr)

    # prj3#Issue538: 조직 부활 — **깨우는 것은 시간이 아니라 일이다.**
    #   집행 지점을 배분 1곳에 둔다. 조직도 렌더나 hub 요청이 부활시키면 관측이 상태를
    #   바꾸는 것이라 원장이 거짓말을 시작한다. 실패해도 배분을 막지 않는다(fail-soft) —
    #   조직 기능은 표시 계층이고 배분은 작업 계층이다.
    woke = None
    if prj is not None:
        try:
            import importlib.util as _il
            _op = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fbot-org.py")
            if os.path.exists(_op):
                _sp = _il.spec_from_file_location("fbot_org", _op)
                _m = _il.module_from_spec(_sp); _sp.loader.exec_module(_m)
                _r = _m.wake(prj, reason=f"배분 {job_id}")
                woke = bool(_r.get("changed"))
        except Exception as _e:
            log(f"org wake(prj={prj}) skipped: {_e}") if "log" in dir() else None

    # prj3#Issue554 — 집행 명령을 응답에 싣는다. 매뉴얼이 명령을 복제하면 낡는다;
    #   배분자는 이 값을 **그대로 실행**한다. 실행하지 않으면 워커는 출근 0회로 reap 된다
    #   (2026-09-06 실측: 배분 2건 전부 reaped, session_id NULL).
    res = {
        "ok": True, "action": "dispatch", "verdict": "허가",
        "issue": args.issue, "role": args.role, "worker_bot_id": bot_id,
        "dispatched_by": dispatcher, "placement": placement,
        "job_id": job_id, "workflow": workflow, "org_woke": woke,
        "ledger": {"ns": DISPATCH_NS, "month": month, "spent": spent_after,
                   "limit": pol["fbot_dispatch_monthly_limit"]},
        "next": "스폰 집행은 fpm-do/Agent 몫 — 본 기록은 채용+배분까지 (계약 §호출 경계)",
        "next_step": _spawn_commands(bot_id, ident, cwd, prj, role=args.role, disp_id=job_id, model=_mo or body_model,
                                    publish_approval=(getattr(args, "publish_approved_by", None) or "").strip() or None,
                                    isolate=payload.get("isolate")),
    }
    if placement == "human_session":              # prj3#Issue1025 — 기동 없음. 사람 세션 넛지가 배분을 본다
        res["human_session_reason"] = pw["human_session_reason"]
        res["next"] = f"기동 없음 — 사람 세션({pw['human_session_reason']})이 결속된 관리직. 배분 {job_id} 은 open 유지, 사람 세션 넛지가 본다"
        res.pop("next_step", None)
    if _rq_warn:                                  # prj3#Issue1284 ② — Req 를 지목한 topic(위에서 계산·stderr 출력)
        res.setdefault("warnings", []).append(_rq_warn)
    if hire_seat is not None:                     # prj3#Issue821 ⓒ
        res["seat"] = hire_seat
    if picked:                                    # prj3#Issue838 — 자리 개체 선택(via seat|loan · 물러섬 사유)
        res["seat_pick"] = picked
    # prj3#Issue779_8 — --spawn 이면 fpm-do 기동까지 이 호출에서 끝낸다(별도 도구 호출 1회 절약)
    if getattr(args, "spawn", False) and placement != "human_session":
        res["spawned"] = _spawn_now(res["next_step"])
        _record_host_launch(job_id, res["spawned"])   # prj3#Issue1372_6 — Orca 경로면 기동 결과(오류 포함)를 원장에 먼저 남긴다
        # prj3#Issue903 — fpm-do 형태인데 기동이 실패했으면 배분을 자동 취소한다(Agent 형태 «직접 띄울 것» 은 실패가 아니다)
        if not res["spawned"].get("ok") and (res["next_step"] or {}).get("run") == "fpm_do":
            try:
                if _cancel_failed_spawn(job_id, dispatcher, res["spawned"]):
                    res["spawned"]["cancelled"] = True
                    res["next"] = (f"spawn 실패 — 배분 {job_id} 자동 취소(spawn_failed): "
                                   f"{str(res['spawned'].get('reason') or res['spawned'].get('error') or '')[:100]}")
            except Exception as _e:  # noqa: BLE001 — 취소 실패는 보고만(배분 기록은 이미 있다)
                res["spawned"]["cancel_error"] = str(_e)[:100]
        if res["spawned"].get("ok"):
            res["next"] = "기동 완료(분리 실행) — 수령은 sweep"
            # prj3#Issue814 — 출근 유예의 기준 시각. watch 가 이 뒤 N분 내 출근 이벤트가 없으면 적체로 드러낸다
            _mark_spawned(job_id)
    emit(res)
    return 0


def _checked_in_since(con, wid, since) -> bool:
    """`since` 이후 워커의 출근 이벤트(CHECKIN_EVENTS) 유무 (prj3#Issue814). 이벤트 원장은 fbot-state `record_event`."""
    ph = ",".join("?" * len(CHECKIN_EVENTS))
    return con.execute(
        f"SELECT 1 FROM job WHERE kind = 'fbot_event' AND owner = ? AND created_at >= ?"
        f" AND json_extract(payload, '$.type') IN ({ph}) LIMIT 1",
        (wid, since, *CHECKIN_EVENTS)).fetchone() is not None


def _launched_since(con, wid, since) -> bool:
    """`since` 이후 워커의 기동 단계 증거(`launch-perm` — fpm-do 가 claim 을 지나 claude 를 띄우기 직전 남긴다) 유무 (prj3#Issue1162).
    출근 이벤트의 보완 증거일 뿐 출근을 대체하지 않는다 — 출근 무기록 판정(watch no_checkin)은 `_checked_in_since` 그대로다."""
    return con.execute(
        "SELECT 1 FROM job WHERE kind = 'fbot_event' AND owner = ? AND created_at >= ?"
        " AND json_extract(payload, '$.type') = 'launch-perm' LIMIT 1", (wid, since)).fetchone() is not None


# prj3#Issue1350_6·1350_7 — 실패 누적 승급 사다리. 판정은 hooks/lib/fbot-escalation.py `step()`·`decide_retry()` 한 곳, 선언은
#   data/model-tier.yml `escalation`. 여기는 watch 재시도 시점의 소비처다:
#   * shadow — 배분 원장에 «다음 재기동이라면 어느 칸인가»·«enforce 였다면 사람에게 올렸는가(would)» 만 남긴다. 실제 동작 불변
#   * enforce — 같은 칸 재시도 상한(RETRY_LIMIT)과 사다리 최상단(stop)을 갈라 사람에게 올릴지 정하고, 다음 기동 칸을
#     payload `esc_model`·`esc_effort` 에 싣는다(spawn_dispatch 가 `esc_body` 로 읽는다)
#   비용 가드(fbot-cost-guard)가 발동한 프로젝트는 오르지 않는다(비용 가드 우선). 기록 실패는 watch 를 막지 않는다(삼킴 기록).
_ESC_MOD = None
ESC_MODES = ("shadow", "enforce")


def _esc():
    """승급 사다리 판정 모듈(hooks/lib/fbot-escalation.py) — 처음 쓸 때 적재한다(하이픈 파일명 관행)."""
    global _ESC_MOD
    if _ESC_MOD is None:
        import importlib.util as _ile
        _sp = _ile.spec_from_file_location(
            "fbot_escalation", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-escalation.py"))
        _m = _ile.module_from_spec(_sp); _sp.loader.exec_module(_m)
        _ESC_MOD = _m
    return _ESC_MOD


def cost_guard_over(cwd) -> bool:
    """일일 비용 가드 발동 여부만 — 알림·강등 없음 (prj3#Issue1350_7 사다리 상한용). 판정 실패·cwd 없음은 False(종전 동작)."""
    if not cwd:
        return False
    try:
        g = _cost_guard_mod()
        return bool(g.judge(g.proj_key(cwd)).get("over"))
    except Exception as e:  # noqa: BLE001
        _db().swallowed("lead.cost_guard_over", e)
        return False


def _fixed_model(pl: dict) -> bool:
    """배분 몸체 모델이 사람이 고정한 값인가 — `--model` 명시만 True (prj3#Issue1350_8).

    Jev 가 고른 모델도 재판정 방지로 `model_override` 자리에 남는데(`model_source: jev`), 그것은 사다리의 «시작 칸» 이지
    고정이 아니다 — 사다리 칸·비용 가드가 그 위에 건다. `model_source` 가 없는 옛 배분(Issue863_6 이전)의 override 는 명시다."""
    return bool(pl.get("model_override")) and pl.get("model_source") != "jev"


def esc_body(pl: dict, model):
    """(모델, effort) — 배분 payload 의 사다리 칸(`esc_model`·`esc_effort`)을 기동 모델에 얹는다 (prj3#Issue1350_7).

    `--model` 명시(`_fixed_model`)는 칸보다 우선이다(effort 는 싣는다). Jev 선택은 시작 칸이라 칸이 이긴다(Issue1350_8).
    별칭 밖 값은 버린다 — 셸 기동 줄에 그대로 실린다. 비용 가드 강등은 이 뒤에 건다(비용 가드가 이긴다)."""
    em, ee = pl.get("esc_model"), pl.get("esc_effort")
    if em in MODEL_ALIASES and not _fixed_model(pl):
        model = em
    return model, (ee if ee in _esc().ALLOWED_EFFORTS else None)


def escalation_step(con, job: dict, wid, stall_kind: str, now: int):
    """watch 재시도 1건의 사다리 칸·재시도 판정을 배분 payload `escalation_log` 목록에 덧붙인다 (prj3#Issue1350_6·1350_7).

    정책 `escalation.mode` 가 shadow·enforce 가 아니면 None(아무것도 쓰지 않는다 — 호출자는 종전 RETRY_LIMIT). 배분 실패는
    «모델을 올려 나아질 수 있는» 갈래만 센다(`dispatch_failure_counts`) — 누적은 payload `esc_dispatch_failed`. 테스트 red 반복·
    같은 오류 재발은 몸체 hook(fbot-fail-signal.sh)이 원장 kv 에 남긴 신호를 배분 생성 이후로 읽어 센다.
    반환 entry 의 `decision`(enforce)·`would`(shadow) = retry|human. enforce 만 `esc_model`·`esc_effort`·`esc_level`·`esc_same` 을 쓴다.
    """
    try:
        tier = _model_tier()
        esc_pol = tier.get("escalation") if isinstance(tier.get("escalation"), dict) else None
        mode = (esc_pol or {}).get("mode")
        if mode not in ESC_MODES:
            return None
        m = _esc()
        pl = job.get("payload") or {}
        counted = bool(m.dispatch_failure_counts(stall_kind))
        n = int(pl.get("esc_dispatch_failed") or 0) + (1 if counted else 0)
        sigs = m.signals_since(con, wid, int(job["created_at"])) if wid else []
        enabled = set(esc_pol.get("signals") or []) or None
        counts = m.count_failures(n, sigs, enabled=enabled)
        role = pl.get("role") or ""
        res = m.step(role, pl.get("model") or model_for(role), counts["total"], tier, cost_over=cost_guard_over(pl.get("cwd")))
        dec = m.decide_retry(pl.get("esc_level"), pl.get("esc_same"), RETRY_LIMIT, res)
        entry = {"at": now, "stall": stall_kind, "counted": counted, "counts": counts,
                 "action": res.get("action"), "model": res.get("model"), "effort": res.get("effort"),
                 "level": res.get("level"), ("decision" if mode == "enforce" else "would"): dec["decision"]}
        for k in ("blocked_by", "capped_by"):
            if res.get(k):
                entry[k] = res[k]
        if dec.get("why"):
            entry["why"] = dec["why"]
        sets = [("$.esc_dispatch_failed", n)]
        if mode == "enforce":
            sets += [("$.esc_level", int(res.get("level") or 0)), ("$.esc_same", dec["same_attempts"]),
                     ("$.esc_model", res.get("model")), ("$.esc_effort", res.get("effort"))]
        con.execute(
            "UPDATE job SET payload = json_set(json_set(payload, " + ", ".join(f"'{k}', ?" for k, _ in sets) + "),"
            " '$.escalation_log', json_insert(COALESCE(json_extract(payload, '$.escalation_log'), json('[]')), '$[#]', json(?)))"
            " WHERE id = ?",
            (*[v for _, v in sets], json.dumps(entry, ensure_ascii=False), job["id"]))
        return entry
    except Exception as e:
        _db().swallowed("lead.watch.escalation_step", e)
        return None


def cmd_watch(args) -> int:
    """진행 감시 — **완료 스윕 선행** → 적체 2종 판정 → 재시도 카운트 → 초과 시 에스컬레이션.

    ⚠️ 순서가 계약이다. 완료한 워커도 `checkout` 이라 적체 B 와 겉모습이 같다 —
    스윕을 뒤에 두면 정상 완료가 먼저 에스컬레이션되어 거짓 경보가 된다.

    prj3#Issue1085 — tick 이 무인으로 부르는 모드: `--wake`(퇴근·부재 워커의 열린 배분을 재시도 때마다 `spawn_dispatch` 로 다시 띄운다.
      재시도 상한을 넘기면 기동 대신 종전 에스컬레이션 — mq alert + blocked) · `--no-sweep`(tick 이 바로 앞서 sweep 을 돌렸다 — 이중 통지 방지).
      `--wake` 는 하위 배분이 가동 중인 매니저(`waiting_child`)를 적체에서 뺀다 — 워커 보고를 기다리는 중이라 깨울 일도 사람에게 올릴 일도 아니다.
    """
    pol = load_policy()
    now = int(time.time())
    wake = bool(getattr(args, "wake", False))
    if getattr(args, "no_sweep", False):
        swept = {"detected": 0, "enqueued": 0}
    else:
        swept = run_sweep(dry_run=False)   # 선행 — 완료분은 done 으로 빠져 적체 판정 대상에서 제외
    stalls, retried, escalated, to_wake = [], [], [], []
    to_notify_hw = []   # prj3#Issue1397 — 사람 결정 대기로 미룬 배분의 배분자 통지(연결을 닫은 뒤 발신)
    quota_blocked = list(swept.get("quota_blocked") or [])   # prj3#Issue1013 — 스윕이 먼저 표시한 쿼터 종료도 묶음 알림 1회에 든다
    grace = pol.get(CHECKIN_GRACE_KEY) or CHECKIN_GRACE_DEFAULT_MIN   # prj3#Issue814

    con = connect()
    try:
        # ── 적체 B: 배분 후 진행 신호 없음 (bot 부재·퇴근·lease 만료·스폰 뒤 출근 무기록 — Issue814) ──
        active_all = active_dispatches(con)
        waiting_parents = parents_with_live_children(active_all) if wake else set()   # prj3#Issue1085 — 완료대기 매니저는 적체가 아니다
        for job in [j for j in active_all if j["status"] == "open"]:
            if job["id"] in waiting_parents:
                continue
            wid = job["payload"].get("worker_bot_id")
            bot = con.execute("SELECT * FROM bot WHERE bot_id = ?", (wid,)).fetchone() if wid else None
            spawned_at = job["payload"].get("spawned_at")
            kind = "no_progress"
            if job["payload"].get("spawn_pending"):
                # prj3#Issue904 — 승격 배분의 기동 대기. tick `spawn --pending` 몫이라 재시도를 태우지 않는다(상한 뒤 표지가 걷히면 아래로)
                stalls.append({"kind": "spawn_pending", "job_id": job["id"],
                               "reason": f"승격 배분 기동 대기 — tick `spawn --pending`: {wid}"})
                continue
            if bot is None:
                reason = f"워커 봇 레코드 부재: {wid} — 조치: fbot-lead.py spawn --job-id {job['id']} (prj3#Issue904)"
            elif bot["state"] == "checkout":
                reason = f"워커 봇 퇴근 상태(작업 미완): {wid} — 조치: fbot-hr-gate.py wake --bot {wid} (Issue498)"
            elif bot["lease_expires"] is not None and bot["lease_expires"] < now and _body_dead(bot, now):
                reason = f"워커 봇 lease 만료({now - bot['lease_expires']}초 경과): {wid}"
            elif spawned_at and now - int(spawned_at) > grace * 60 \
                    and not _checked_in_since(con, wid, job["created_at"]):
                # prj3#Issue814 — 스폰 3초 창은 통과했으나 세션이 안 뜬 워커. 봇은 register 기본(checkin·lease 2h)이라
                #   위 세 갈래에 안 걸려 reap 까지 안 보였다. 아래 재시도·에스컬레이션을 그대로 탄다
                reason = (f"워커 출근 무기록 — 스폰 {(now - int(spawned_at)) // 60}분 경과(유예 {grace}분)"
                          f"·state:checkin 없음: {wid}")
                kind = "no_checkin"
            elif not spawned_at and not job["payload"].get("spawn_placed_at") \
                    and now - int(job["created_at"]) > grace * 60 and _never_attended(bot):
                # prj3#Issue970 — 기동 0회 배분. 배분 동반 채용은 checkin·lease 2h 로 태어나 위 갈래에 안 걸렸다 —
                #   팀장이 기동 거부를 «불요» 로 읽고 떠나면 lease 만료 reap 까지 무신호였다(2026-10-05 prj12 실측)
                reason = (f"워커 기동 0회 — 배분 {(now - int(job['created_at'])) // 60}분 경과(유예 {grace}분)"
                          f"·세션·출근 기록 없음: {wid} — 조치: fbot-lead.py spawn --job-id {job['id']} (prj3#Issue970)")
                kind = "no_spawn"
            else:
                continue  # 진행 신호 정상
            # prj3#Issue743 — 쿼터로 죽은 워커는 **재시도가 무의미하다**(해소 전엔 다시 띄워도 같다).
            #   재시도 카운트를 태우지 않고 즉시 blocked + 사유·해소 시각을 원장에 남긴다.
            #   쿼터는 모든 세션에 동시에 걸리므로 알림은 아래에서 **묶음 1회**다.
            end = last_session_end(con, wid, quota_since(job)) if wid else None   # prj3#Issue1013 — 재기동 전 낡은 세션 제외
            if end and end.get("end_reason") == "quota":
                marked = quota_mark(con, job, end, now)
                if marked:
                    quota_blocked.append(dict(quota_entry(job, wid, marked[0]), alert=marked[1]))
                stalls.append({"kind": "quota", "job_id": job["id"],
                               "reason": f"쿼터 소진 종료({end.get('limit_type') or '?'}, 해소 {_hhmm(end.get('resets_at'))}): {wid}"})
                continue
            # prj3#Issue1397 — 정상 종료했고 마지막 보고의 남은 일이 사람 몫([사람]·[승인])이면 «모델을 올리면 나아질 실패» 가 아니다.
            #   종전엔 checkout_unfinished 로 세어 30분마다 재기동·sonnet→opus→fable 로 올렸다(2026-11-24 prj6 실측 8건).
            #   재기동·attempts·사다리에서 빼고 deferred(사유) + 배분자 통지 1회 — 재개는 사람 결정 뒤 팀장 `resume`(재기동 포함, prj3#Issue1400)
            if bot is not None and kind == "no_progress" and bot["state"] == "checkout" \
                    and end and end.get("end_reason") == "normal":
                hw = _human_residue(con, job, quota_since(job))
                if hw:
                    pl_hw = dict(job["payload"])
                    pl_hw.update({"deferred_reason": f"사람 결정 대기 — 워커 정상 종료 + 보고 잔여 {hw['tags']} (watch, prj3#Issue1397)",
                                  "deferred_by": BOT_ID, "deferred_at": now, "deferred_report": hw["id"]})
                    cur = con.execute("UPDATE job SET status = 'deferred', payload = ? WHERE id = ? AND status = 'open'",
                                      (json.dumps(pl_hw, ensure_ascii=False), job["id"]))
                    if cur.rowcount == 1:
                        _ev(con, BOT_ID, "defer", f"{job['id']}: 사람 결정 대기 {hw['tags']} — 사다리 제외"[:120], job["id"])
                        to_notify_hw.append((job, wid, hw))
                    stalls.append({"kind": "human_wait", "job_id": job["id"],
                                   "reason": f"정상 종료 + 사람 결정 대기 {hw['tags']}: {wid} — deferred, 재기동·승급 없음"})
                    continue
            if end and end.get("end_reason") == "api_error":
                reason += f" · 마지막 세션 API 오류({end.get('error') or '?'})"
            attempts = (job["attempts"] or 0) + 1
            # prj3#Issue1350_6 — 승급 후보 기록(shadow). 갈래 이름은 사다리의 «셀 것/안 셀 것» 판정 입력이다
            esc_kind = ("bot_missing" if bot is None else "checkout_unfinished" if bot["state"] == "checkout"
                        else "lease_expired") if kind == "no_progress" else kind
            esc_entry = escalation_step(con, job, wid, esc_kind, now)
            # prj3#Issue1350_7 — enforce 면 «같은 칸 재시도 상한 초과 또는 사다리 최상단 실패» 일 때만 사람에게. 그 밖은 종전 RETRY_LIMIT
            esc_on = bool(esc_entry) and "decision" in esc_entry
            if (esc_entry["decision"] == "human") if esc_on else (attempts > RETRY_LIMIT):
                # 재시도 상한 초과 → 에스컬레이션(1회) + blocked 전환(반복 alert 방지)
                msg = (f"[fbot-lead] 배분 적체 에스컬레이션 — job {job['id']} "
                       f"(이슈 {job['payload'].get('issue', '?')}): {reason}. "
                       + (f"승급 사다리 최상단({esc_entry.get('model')}·{esc_entry.get('effort')})에서도 실패 — 사람 판단 필요"
                          if esc_on and esc_entry.get("why") == "stop" else f"재시도 {RETRY_LIMIT}회 초과 — 사람 판단 필요"))
                enq = mq_alert(msg)
                con.execute(
                    "UPDATE job SET status = 'blocked', blocked_since = ?, attempts = ? WHERE id = ?",
                    (now, attempts, job["id"]),
                )
                escalated.append({"job_id": job["id"], "reason": reason, "enqueued": enq,
                                  **({"escalation": esc_entry} if esc_entry else {})})
            else:
                con.execute("UPDATE job SET attempts = ? WHERE id = ?", (attempts, job["id"]))
                retried.append({"job_id": job["id"], "reason": reason,
                                "attempts": attempts, "limit": RETRY_LIMIT,
                                **({"escalation": esc_entry} if esc_entry else {})})
                # prj3#Issue1085 — 몸체가 없는 갈래(레코드 부재·퇴근·기동 0회)만 다시 띄운다. lease 만료·출근 무기록은 몸체가 있었거나
                #   떠 있을 수 있어 여기서 겹쳐 띄우지 않는다(기존 재시도·에스컬레이션 몫). 기동은 연결을 닫은 뒤(아래) — 쓰기 잠금 충돌 방지
                if wake and (bot is None or bot["state"] == "checkout" or kind == "no_spawn"):
                    to_wake.append(job["id"])
            stalls.append({"kind": kind, "job_id": job["id"], "reason": reason})

        # ── 적체 A: 미배분 startable 적체 (--cwd 지정 시만 — issue-map 필요) ──
        idle_pending = None
        if args.cwd is not None:
            cwd = os.path.abspath(os.path.expanduser(args.cwd))
            data = load_issue_map(cwd)  # 부재·실패 시 fail-loud
            startable, _ = classify(data["issues"])
            dispatched_ids = {j["payload"].get("issue")
                              for j in active_dispatches(con)}
            idle_pending = []
            for it in startable:
                if it["id"] in dispatched_ids:
                    con.execute("DELETE FROM kv WHERE ns = ? AND key = ?",
                                (DISPATCH_NS, f"idle:{data['root']}:{it['id']}"))
                    continue
                key = f"idle:{data['root']}:{it['id']}"
                row = con.execute("SELECT value FROM kv WHERE ns = ? AND key = ?",
                                  (DISPATCH_NS, key)).fetchone()
                seen = (int(row["value"]) if row else 0) + 1
                con.execute(
                    "INSERT INTO kv (ns, key, value, expires_at, updated_at, updated_by)"
                    " VALUES (?,?,?,NULL,?,?)"
                    " ON CONFLICT(ns, key) DO UPDATE SET value = excluded.value,"
                    " updated_at = excluded.updated_at",
                    (DISPATCH_NS, key, str(seen), now, BOT_ID),
                )
                item = {"issue": it["id"], "watch_count": seen, "limit": RETRY_LIMIT}
                if seen == RETRY_LIMIT + 1:  # 상한 초과 첫 관측에서만 1회 alert
                    msg = (f"[fbot-lead] 미배분 적체 에스컬레이션 — {data['root']} "
                           f"이슈 {it['id']} 이(가) 착수 가능 상태로 감시 {seen}회 연속 미배분. "
                           f"배분 또는 보류 판단 필요")
                    item["enqueued"] = mq_alert(msg)
                    escalated.append({"issue": it["id"], "reason": "미배분 적체",
                                      "enqueued": item["enqueued"]})
                idle_pending.append(item)
                stalls.append({"kind": "undispatched", "issue": it["id"], "seen": seen})
        else:
            idle_note = "미배분 적체 판정 생략 — --cwd 미지정(issue-map 대상 프로젝트 없음)"
    finally:
        con.close()

    human_wait = []
    for job, wid, hw in to_notify_hw:
        disp_by = job.get("owner") or ""
        ent = {"job_id": job["id"], "worker_bot_id": wid, "tags": hw["tags"], "report": hw["id"]}
        if disp_by and disp_by != BOT_ID:
            body = (f"[사람 결정 대기] 배분 {job['id']} ({(job['payload'] or {}).get('issue') or '?'}) — 워커 {wid} 가 정상 종료했고 "
                    f"마지막 보고({hw['id']})의 남은 일이 {hw['tags']} 다. 모델 승급·재기동 대상에서 빼고 deferred 로 두었다.\n"
                    f"- 사람 결정이 나면: python3 {HOOKS_GUIDE}/fbot-lead.py resume --job-id {job['id']} --by <내 id> (재개 = 재기동)\n"
                    f"- 더 할 일이 없으면: close 또는 cancel")
            try:
                r = _inbox_mod().send(disp_by, body, from_bot=BOT_ID, req_kind="defer", corr_id=job["id"],
                                      spawn=False, from_human=False)
                ent["notified"] = {"to": disp_by, "ok": bool(r.get("ok")), "id": r.get("id")}
            except Exception as e:  # noqa: BLE001 — 통지 실패가 원장 전이를 되돌리지 않는다(보드에 deferred 로 보인다)
                ent["notified"] = {"to": disp_by, "ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
        human_wait.append(ent)

    woken = []
    for jid in to_wake:
        try:
            r = spawn_dispatch(jid, unattended=True)
        except Exception as e:  # noqa: BLE001 — 한 건의 기동 실패가 감시·에스컬레이션을 막지 않는다(다음 tick 재시도·상한 뒤 mq)
            r = {"ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
        woken.append({"job_id": jid, "ok": bool(r.get("ok")), **({"error": r["error"]} if r.get("error") else {})})

    # prj3#Issue743 — 쿼터 종료 묶음 통지 1회. 커밋(connection close) **후** 발신한다 —
    #   쓰기가 실패한 건을 알리지 않는다(sweep 과 같은 순서). blocked 는 다음 watch 의
    #   대상(open)이 아니므로 재통지는 구조적으로 없다.
    quota_enq = None
    alert_quota_streak(quota_blocked)   # 스윕분은 run_sweep 이 이미 경보하고 alert 를 내렸다 — 여기는 watch 가 직접 표시한 분만
    if quota_blocked:
        resets = sorted({q["resets_at"] for q in quota_blocked if q.get("resets_at")})
        msg = ("[fbot-lead] 쿼터 소진으로 워커 종료 {}건 — {} · 해소 {}. 쿼터 해소 후 재위임: {}".format(
            len(quota_blocked),
            " · ".join(f"{q['issue'] or '?'}({q['worker_bot_id']})" for q in quota_blocked),
            ", ".join(_hhmm(r) for r in resets) or "미상",
            " / ".join(q["respawn"] for q in quota_blocked if q.get("respawn"))))
        quota_enq = mq_alert(msg)
        escalated.append({"kind": "quota", "count": len(quota_blocked), "enqueued": quota_enq})

    out = {"ok": True, "action": "watch", "now": now,
           "swept": {"detected": swept["detected"], "enqueued": swept["enqueued"],
                     "unconfirmed": swept.get("unconfirmed_detected", 0),   # prj3#Issue929 — 완료 미확인(배분자 인박스 행)
                     "gave_up": len(swept.get("unconfirmed_gave_up") or [])},   # prj3#Issue947 — 미확인 통지 포기·고착 재경보(mq 경보)
           "stall_count": len(stalls), "stalls": stalls,
           "retried": retried, "escalated": escalated, "quota_blocked": quota_blocked}
    if human_wait:
        out["human_wait"] = human_wait
    if wake:
        out["woken"] = woken
    if args.cwd is not None:
        out["undispatched_startable"] = idle_pending
    else:
        out["note"] = idle_note
    emit(out)
    return 0


def _isolation_pending(job_id, payload):
    """격리 배분(`payload.isolate`)의 회수 미결정 상태 (prj3#Issue1260) — 격리 아니거나 approve/reject 가 끝났으면 None.

    판정 근거는 `FBOT_ISOLATION_DIR/<job>.json` 의 `state` 한 곳(`cmd_isolation` 이 쓴다). 기록 없음 = «미회수»,
    `collected`·`conflict` 등 approved/rejected 가 아닌 값은 그 값 그대로(결정 전). 원장 status 는 보지 않는다 —
    done 으로 이미 닫힌 배분도 이 기록으로 판정한다."""
    if not (payload or {}).get("isolate"):
        return None
    try:
        with open(os.path.join(_isolation_dir(), f"{job_id}.json"), encoding="utf-8") as f:
            st = (json.load(f) or {}).get("state")
    except (OSError, ValueError):
        st = None
    if st in ("approved", "rejected"):
        return None
    return st or "미회수"


def cmd_close(args) -> int:
    """**외부 증적으로 확정된 완료**를 원장에 반영한다 (prj3#Issue514, prj3#Issue495 예외의 경로화).

    🔧 prj3#Issue1260 — **격리 배분(`dispatch --isolate`)은 회수(`isolation approve|reject`) 전에 닫지 않는다.** 정상 종결 경로는
      `isolation collect → approve [--commit]`(결과를 본 워킹트리에 반영, D-R2)인데 close 가 이를 건너뛰면 결과는 `worktree-iso-…`
      브랜치에만 남고 원장은 완료가 된다(2026-11-01 prj102 실측). 거부(Reject 2) + 회수 안내. 우회는 `--skip-isolation` +
      `--reason`(필수)뿐이며 사유는 결과 `isolation_skipped` 에 남는다. `--dry-run` 은 거부 대신 `isolation_blocked` 로 알린다.

    왜 필요한가 — `sweep` 의 완료 판정은 원장 안의 증거(`fbot_session` done + 워커 `checkout`)
      를 요구한다. 그것이 옳다: 원장 밖 주장으로 완료를 찍으면 원장이 거짓말을 하기 시작한다.
      그런데 **증거가 원장에서 사라지는 경로가 실재**한다 —
        ⓐ prj3#Issue495: Agent 형태 봇이 퇴근 훅을 못 받아 세션 기록을 아예 못 남긴 경우
        ⓑ prj3#Issue514: 워커를 **해고**하면서 그 봇 행·세션 기록이 함께 지워진 경우(2026-09-03 실측)
      두 경우 모두 일은 **끝났고** 커밋·리포트라는 외부 증적이 있는데, `sweep` 은 영원히 못 닫고
      `cancel` 은 완료를 "무의미해짐" 으로 적어 거짓이 된다.

    🔴 prj3#Issue495 는 이 상황에서 **직접 UPDATE 를 1회 집행**하고 이렇게 적었다 —
      *"같은 상황이 재발하면 예외가 아니라 경로 부재의 신호로 읽는다."* 재발했다(prj3#Issue514).
      그래서 예외를 반복하는 대신 **경로를 만든다**. 이것이 그 경로다.

    ⚠️ `--evidence` 필수 — 원장 밖 증거를 원장 안에 **박아 둔다**(커밋 해시·리포트 경로·이슈).
      증적 없는 close 는 `sweep` 의 판정 규율을 우회하는 뒷문이 될 뿐이다.
    ⚠️ `verdict` 는 `completed_external` 로 `sweep` 의 `completed` 와 **구분**한다 — 나중에
      *"이 완료는 무엇이 보증했나"* 를 물을 수 있어야 한다.
    ⚠️ mq 통지 없음 — `cancel` 과 같은 이유다(사람이 알고서 명시 호출하는 사건).
    🔧 prj3#Issue819 — `--job-id` 로 지목한 **`cancelled`** 도 커밋 해시 증적이면 닫는다. 완료된 일이 회수로
      취소 행에 굳은 경우(hub 원클릭 실측)의 복구 경로다. 취소 기록은 `cancelled_from` 에 통째로 보존한다.
    """
    con = connect()
    try:
        targets = [j for j in active_dispatches(con)
                   if (args.job_id and j["id"] == args.job_id)
                   or _hit_issue(j["payload"], args.issue)
                   or (args.worker and j["payload"].get("worker_bot_id") == args.worker)]
        prior = {}
        if not targets and args.job_id:
            r = con.execute("SELECT id, status, payload, result FROM job WHERE kind = ? AND id = ?"
                            " AND status = 'cancelled'", (JOB_KIND, args.job_id)).fetchone()
            if r is not None:
                if not EVIDENCE_HASH_RE.search(args.evidence or ""):
                    raise FbotError(f"cancelled 배분 {args.job_id} 은 커밋 해시 증적으로만 닫는다 — "
                                    f"--evidence {args.evidence!r} 에 해시(7~40자)가 없다")
                targets = [{"id": r["id"], "status": r["status"], "payload": _json_or_empty(r["payload"])}]
                prior[r["id"]] = _json_or_empty(r["result"])
        if not targets:
            key = args.job_id or args.issue or args.worker
            raise FbotError(f"종결 대상 없음: {key} — 미종결(open/blocked/logged/deferred) 배분이 아니다"
                            " (cancelled 는 --job-id 로 지목)")
        rows = [{"job_id": j["id"], "issue": j["payload"].get("issue"),
                 "role": j["payload"].get("role"),
                 "worker_bot_id": j["payload"].get("worker_bot_id"),
                 "from_status": j["status"]} for j in targets]
        for r in rows:   # prj3#Issue1270 — 외부 엔진 상태 한 줄(비차단 표시)
            _o = outer_status(con, r)
            if _o:
                r["outer"] = _o
        # prj3#Issue1260 — 격리 배분 회수 게이트. 판정은 `_isolation_pending` 한 곳
        iso_pending = {}
        for j in targets:
            _st = _isolation_pending(j["id"], j["payload"])
            if _st:
                iso_pending[j["id"]] = _st
        iso_blocked = [{"job_id": k, "isolation": v,
                        "next": f"isolation collect --job-id {k} → isolation approve --job-id {k} [--commit] | isolation reject --job-id {k}"}
                       for k, v in iso_pending.items()]
        skip_iso = bool(getattr(args, "skip_isolation", False))
        if args.dry_run:
            emit({"ok": True, "action": "close", "mode": "dry-run",
                  "count": len(rows), "targets": rows, "evidence": args.evidence,
                  **({"isolation_blocked": iso_blocked} if iso_blocked else {})})
            return 0
        if iso_pending and skip_iso and not (args.reason or "").strip():
            raise Reject(2, "--skip-isolation 은 --reason 에 사유(왜 회수 없이 닫는가)가 필수다 — 근거 없는 우회 금지 (prj3#Issue1260)")
        if iso_pending and not skip_iso:
            lines = "; ".join(f"{b['job_id']}({b['isolation']})" for b in iso_blocked)
            raise Reject(2, f"격리 배분은 회수 없이 닫지 않는다 — 결과가 격리 브랜치에만 남은 채 완료로 굳는다: {lines}. "
                            f"먼저 `fbot-lead.py {iso_blocked[0]['next']}` 로 회수한다(done 배분도 동작). "
                            "이미 다른 경로로 반영했다면 `--skip-isolation --reason <사유>` 로만 우회한다 (prj3#Issue1260)")
        now = int(time.time())
        con.execute("BEGIN IMMEDIATE")
        applied = []
        for r in rows:
            _ev(con, args.by or BOT_ID, "close", f"{r.get('id','')}: {args.evidence or ''}"[:120], r.get("id",""))   # prj3#Issue575
            cur = con.execute(
                "UPDATE job SET status = 'done', blocked_since = NULL, result = ?"
                " WHERE id = ? AND status = ?",
                (json.dumps({"verdict": "completed_external",
                             "evidence": args.evidence, "reason": args.reason,
                             "detected_by": "manual:%s" % args.by,
                             "from_status": r["from_status"], "closed_at": now,
                             **({"outer": r["outer"]} if r.get("outer") else {}),   # prj3#Issue1270
                             **({"cancelled_from": prior[r["job_id"]]} if r["job_id"] in prior else {}),
                             **({"isolation_skipped": {"reason": (args.reason or "").strip(), "state": iso_pending[r["job_id"]]}}
                                if r["job_id"] in iso_pending else {})},
                            ensure_ascii=False),
                 r["job_id"], r["from_status"]),
            )
            if cur.rowcount == 1:
                applied.append(r)
        release_loans(con, [r["job_id"] for r in applied])   # prj3#Issue757 T13 — 작업 종결 시 차용 자동 해제
        con.execute("COMMIT")
    finally:
        con.close()
    _close_requests(applied, "close")
    _notify_requesters([r["job_id"] for r in applied],
                       by_session=os.environ.get("CLAUDE_CODE_SESSION_ID")
                       if os.environ.get("FPM_SESSION_ORIGIN") != "pm-do" else None)
    skipped = [r for r in rows if r not in applied]
    emit({"ok": True, "action": "close", "mode": "apply", "verdict": "completed_external",
          "evidence": args.evidence, "closed": applied,
          "skipped_raced": skipped, "count": len(applied)})
    return 0


SOLO_APPROVAL_KIND = "fbot_solo_approval"   # prj3#Issue757 C — 사람 세션이 남기는 직접 수행 승인
SOLO_APPROVAL_TTL = 86400                    # 승인 유효 24시간 — 오래된 승인으로 창을 이어 붙이지 못하게(codex 리뷰 1차)


def _session_bound() -> str:
    """Issue830 — 사람 세션 판정은 fbot-state 단일 지점을 재사용한다."""
    global _STATE_MOD
    if _STATE_MOD is None:
        _STATE_MOD = _state_mod() or False
    if not _STATE_MOD:
        raise FbotError("fbot-state.py 적재 실패 — 사람 세션 판정을 수행할 수 없다")
    try:
        return _STATE_MOD.human_session_rejection()
    except _STATE_MOD.FbotError as e:
        raise FbotError(str(e))


def cmd_solo_approve(args) -> int:
    """사람의 직접 수행 승인 — **사람 세션 전용** 기록 (prj3#Issue757 C).

    왜 원장인가 (codex 리뷰 1차 — 추가 확인분, 2026-09-28): 1차 구현은 mq `[컨펌] [H:방침]` 의 confirmed 를 승인으로 셌다. 그러나
      mq ACK 는 주체를 기록하지 않아(`aoa_mq_ack` 는 어느 세션이든 부른다) 사람의 승인임을 증명하지 못하고,
      `-p` 로 뜬 팀장은 mq 를 거치지 않는다(Issue749 — 질문은 평문으로 올라간다). 그래서 승인은 질문을 받은
      **사람 세션이 원장에 남긴다**. 봇 세션은 여기서(FBOT_ID·세션 결속) 한 번, 쓰기 가드에서 한 번 막힌다."""
    _why = _session_bound()
    if _why:
        raise Reject(2, f"{_why} — 사람 승인은 결속 없는 사람 세션에서만 남긴다")
    reason = (args.reason or "").strip()
    if len(reason) < 8:
        raise Reject(2, "승인 사유가 너무 짧다(8자 이상) — 감사에서 읽히는 문장으로")
    con = connect()
    try:
        row = con.execute("SELECT role FROM bot WHERE bot_id=?", (args.bot,)).fetchone()
        if not row:
            raise Reject(1, f"대장에 없는 봇이다: {args.bot}")
        now = int(time.time())
        sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        jid = f"fbotappr-{now}-{uuid.uuid4().hex[:8]}"
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "INSERT INTO job (id, store, kind, status, payload, result, attempts,"
            " owner, lease_until, blocked_since, created_at)"
            " VALUES (?,?,?,?,?,NULL,0,?,NULL,NULL,?)",
            (jid, "fbot", SOLO_APPROVAL_KIND, "open",
             json.dumps({"bot": args.bot, "reason": reason, "session": sid}, ensure_ascii=False),
             ("human:" + sid) if sid else "human", now))
        _ev(con, args.bot, "solo-approval", reason[:80], jid)
        con.execute("COMMIT")
    finally:
        con.close()
    emit({"ok": True, "action": "solo-approve", "approval_id": jid, "bot": args.bot, "reason": reason,
          "note": f"이 id 를 그 봇에게 답으로 돌려준다 — solo --approved-by {jid} (그 봇 전용·1회·24시간)"})
    return 0


def _use_solo_approval(con, approval_id, by, now) -> None:
    """승인 검증 + «사용됨» 전이 — 호출자의 트랜잭션 안에서 부른다(1회용 보장). 아니면 Reject."""
    approval_id = (approval_id or "").strip()
    if not approval_id:
        raise Reject(2, "solo 는 사람 승인이 있어야 한다 — --approved-by <승인 id> 필수. 팀장은 일을 직접 하지 않는다"
                        "(prj3#Issue757): 자리 안의 일은 dispatch, 자리 밖이면 총괄에 인력 요청. 그래도 직접 해야 하면"
                        " 평문으로 묻고 턴을 끝낸다 — 사람이 승인하면 그 세션이 solo-approve 로 남긴 id 가 답으로 온다")
    row = con.execute("SELECT status, payload, created_at FROM job WHERE id=? AND kind=?",
                      (approval_id, SOLO_APPROVAL_KIND)).fetchone()
    if not row:
        raise Reject(2, f"승인 기록이 없다: {approval_id} — 없는 id 로는 직접 수행할 수 없다")
    try:
        pl = json.loads(row[1] or "{}")
    except ValueError:
        pl = {}
    if pl.get("bot") != by:
        raise Reject(2, f"다른 봇의 승인이다({pl.get('bot')}) — 승인은 그 봇 전용이다")
    if row[0] != "open":
        raise Reject(2, f"이미 쓴 승인이다({approval_id}) — 승인은 1회용이다")
    if now - int(row[2] or 0) > SOLO_APPROVAL_TTL:
        raise Reject(2, f"승인이 만료됐다({approval_id}, 24시간) — 새 승인을 받는다")
    con.execute("UPDATE job SET status='used', result=? WHERE id=?",
                (json.dumps({"used_at": now}), approval_id))


PUBLISH_APPROVAL_KIND = "fbot_publish_approval"   # prj3#Issue1043 — 사람 세션이 남기는 «공개 채널 게시» 승인 (open→consumed→used)


def cmd_publish_approve(args) -> int:
    """공개 채널 게시(`fpm-do --approve publish`)의 위임 전달 승인 — **사람 세션 전용** 기록 (prj3#Issue1043).

    solo-approve 와 같은 사람 세션 판정(`_session_bound`)이다. 워커 봇은 배분 때에야 정해지므로 발급은 **prj 전용**이고,
    `dispatch --publish-approved-by` 가 소진하며 그 봇에 묶는다(그 봇·prj 전용·1회·24시간)."""
    _why = _session_bound()
    if _why:
        raise Reject(2, f"{_why} — publish 승인은 결속 없는 사람 세션에서만 남긴다")
    reason = (args.reason or "").strip()
    if len(reason) < 8:
        raise Reject(2, "승인 사유가 너무 짧다(8자 이상) — 감사에서 읽히는 문장으로")
    con = connect()
    try:
        now = int(time.time())
        sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        jid = f"fbotpapp-{now}-{uuid.uuid4().hex[:8]}"
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "INSERT INTO job (id, store, kind, status, payload, result, attempts,"
            " owner, lease_until, blocked_since, created_at)"
            " VALUES (?,?,?,?,?,NULL,0,?,NULL,NULL,?)",
            (jid, "fbot", PUBLISH_APPROVAL_KIND, "open",
             json.dumps({"prj": args.prj, "reason": reason, "session": sid}, ensure_ascii=False),
             ("human:" + sid) if sid else "human", now))
        _ev(con, "", "publish-approval", f"prj{args.prj}: {reason[:80]}", jid)
        con.execute("COMMIT")
    finally:
        con.close()
    emit({"ok": True, "action": "publish-approve", "approval_id": jid, "prj": args.prj, "reason": reason,
          "note": f"배분자에게 이 id 를 전한다 — dispatch --publish-approved-by {jid} (prj{args.prj} 전용·1회·24시간)"})
    return 0


def _consume_publish_approval(con, approval_id, prj, bot, now) -> None:
    """open→consumed 전이 + 그 봇 귀속 — 호출자의 트랜잭션 안에서 부른다. 아니면 Reject (prj3#Issue1043)."""
    approval_id = (approval_id or "").strip()
    row = con.execute("SELECT status, payload, created_at FROM job WHERE id=? AND kind=?",
                      (approval_id, PUBLISH_APPROVAL_KIND)).fetchone()
    if not row:
        raise Reject(2, f"publish 승인 기록이 없다: {approval_id} — 사람 세션의 publish-approve 가 먼저다")
    try:
        pl = json.loads(row[1] or "{}")
    except ValueError:
        pl = {}
    if _prj().try_prj(pl.get("prj")) != _prj().try_prj(prj):
        raise Reject(2, f"다른 prj 의 publish 승인이다(승인 prj{pl.get('prj')} ≠ 배분 prj{prj}) — 승인은 그 prj 전용이다")
    if row[0] != "open":
        raise Reject(2, f"이미 쓴 publish 승인이다({approval_id}) — 승인은 1회용이다")
    if now - int(row[2] or 0) > SOLO_APPROVAL_TTL:
        raise Reject(2, f"publish 승인이 만료됐다({approval_id}, 24시간) — 새 승인을 받는다")
    pl.update({"bot": bot, "consumed_at": now})
    con.execute("UPDATE job SET status='consumed', payload=? WHERE id=?",
                (json.dumps(pl, ensure_ascii=False), approval_id))


def cmd_publish_approval_verify(args) -> int:
    """fpm-do `approve_validate` 가 위임 세션 안에서 부른다 — 0 통과(+사용됨 전이) · 1 거부 (prj3#Issue1043).

    통과 조건: 소진된(consumed) 승인 · 귀속 봇 == 호출 env `FBOT_ID`(fpm-do 기동 줄이 `FBOT_ID=<워커>` 를 싣는다) · 24시간 이내.
    통과하면 같은 트랜잭션에서 used 로 굳힌다(1회용). 이유는 stderr 로만 — fpm-do 가 stdout 을 버린다."""
    aid = (args.approval_id or "").strip()
    bot = os.environ.get("FBOT_ID", "")
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT status, payload, created_at FROM job WHERE id=? AND kind=?",
                          (aid, PUBLISH_APPROVAL_KIND)).fetchone()
        why = None
        if not row:
            why = "승인 기록 없음"
        else:
            try:
                pl = json.loads(row[1] or "{}")
            except ValueError:
                pl = {}
            now = int(time.time())
            if row[0] != "consumed":
                why = f"상태 {row[0]} (소진된 승인만 통과 — 이미 사용됐거나 dispatch 가 소진하기 전)"
            elif not bot or pl.get("bot") != bot:
                why = f"다른 봇의 승인({pl.get('bot')} ≠ {bot or '-'})"
            elif now - int(row[2] or 0) > SOLO_APPROVAL_TTL:
                why = "24시간 만료"
        if why:
            con.execute("ROLLBACK")
            print(f"[fbot-lead] publish-approval-verify 거부: {why}", file=sys.stderr)
            return 1
        con.execute("UPDATE job SET status='used', result=? WHERE id=?",
                    (json.dumps({"used_at": now, "used_by": bot}), aid))
        con.execute("COMMIT")
    finally:
        con.close()
    return 0


def cmd_solo(args) -> int:
    """분업 우회 기록 — 팀장이 **직접 수행하는 사유**를 원장에 남긴다 (prj3#Issue612 → prj3#Issue757 C 사람 승인).

    🔧 **prj3#Issue757 C 개정** — 사유만으로는 통과하지 않는다. `--approved-by` 가 사람 세션이 남긴 승인
      (`solo-approve` — 그 봇 전용·1회·24시간)이어야 하고, 쓰기 가드는 payload 의 `approved_by` 가 있는 solo 만
      창 안 통과로 센다. 아래 «왜 필요한가» 는 종전 근거다 — 우회로 자체는 남기되 결정권을 사람에게 옮겼다.

    왜 필요한가:
      Issue612 는 *"직능 자리가 있으면 배분 의무"* 를 확정하고 [`fbot-writeguard.sh`](fbot-writeguard.sh)
      로 집행한다. 그런데 **모든 직접 수행이 위반은 아니다** — 자리 없는 일(조직 선언에 없는 직능),
      워커를 띄우는 비용이 작업보다 큰 한 줄 수정, 배분 자체를 성립시키기 위한 선행 작업이 있다.
      우회로가 없으면 가드가 팀장의 손을 통째로 묶고, 묶인 가드는 곧 꺼진다(prj1#Issue480 실패형).

    ⚠️ **우회는 무료가 아니다 — 사유가 원장에 남는다.** 그래서 감사에서 *"이 팀장은 배분 0건에
      우회 12건"* 이 보인다. 가드가 막는 것은 직접 수행이 아니라 **말없는 직접 수행**이다.
    ⚠️ 배분(`fbot_dispatch`)과 **kind 를 분리**한다. 같은 kind 로 섞으면 우회가 배분 실적으로
      잡혀 조직 판정(HR 부하·발굴 필요)이 정확히 반대로 읽는다 — 취소를 완료와 분리한 것과 같은 이유.
    ⚠️ 예산(`kv fbot:dispatch`)은 차감하지 않는다. 우회는 워커를 띄우지 않으므로 스폰 비용이 없다.
    """
    by = getattr(args, "by", None) or os.environ.get("FBOT_ID", "") or BOT_ID
    reason = (args.reason or "").strip()
    if len(reason) < 8:
        raise Reject(2, "우회 사유가 너무 짧다(8자 이상) — 감사에서 읽히지 않는 사유는 사유가 아니다")
    approved = (getattr(args, "approved_by", None) or "").strip()
    cwd = os.path.abspath(os.path.expanduser(args.cwd))
    prj = resolve_prj(cwd)
    con = connect()
    try:
        row = con.execute("SELECT role FROM bot WHERE bot_id=?", (by,)).fetchone()
        if not row:
            raise Reject(1, f"우회 주체가 대장에 없다: {by} (결속·채용이 먼저다)")
        role = row["role"] if not isinstance(row, tuple) else row[0]
        now = int(time.time())
        job_id = f"fbotsolo-{now}-{uuid.uuid4().hex[:8]}"
        payload = {"reason": reason, "scope": (args.scope or "").strip(),
                   "role": role, "cwd": cwd, "prj": prj, "approved_by": approved}
        con.execute("BEGIN IMMEDIATE")
        try:
            _use_solo_approval(con, approved, by, now)   # prj3#Issue757 C — 검증·사용됨 전이를 기록과 한 트랜잭션에
        except Reject:
            con.execute("ROLLBACK")
            raise
        con.execute(
            "INSERT INTO job (id, store, kind, status, payload, result, attempts,"
            " owner, lease_until, blocked_since, created_at)"
            " VALUES (?,?,?,?,?,NULL,0,?,NULL,NULL,?)",
            (job_id, "fbot", SOLO_JOB_KIND, "logged",
             json.dumps(payload, ensure_ascii=False), by, now),
        )
        _ev(con, by, "solo", f"{(args.scope or '')[:40]}: {reason[:80]}", job_id)
        con.execute("COMMIT")
    finally:
        con.close()
    emit({"ok": True, "action": "solo", "job_id": job_id, "by": by, "role": role,
          "reason": reason, "scope": payload["scope"], "prj": prj, "cwd": cwd,
          "approved_by": payload["approved_by"],
          "note": "사람 승인 직접 수행 — 쓰기 가드가 창(기본 6시간) 안에서 통과시킨다(prj3#Issue757 C)"})
    return 0


def solo_records(con: sqlite3.Connection) -> list:
    """우회 기록 조회 — 감사용(status 가 배분·취소와 **나란히** 보여준다)."""
    rows = con.execute(
        "SELECT id, owner, payload, created_at FROM job WHERE kind = ? ORDER BY created_at",
        (SOLO_JOB_KIND,),
    ).fetchall()
    out = []
    for r in rows:
        try:
            payload = json.loads(r["payload"] or "{}")
        except (ValueError, TypeError):
            payload = {}
        out.append({"id": r["id"], "owner": r["owner"], "payload": payload,
                    "created_at": r["created_at"]})
    return out


def nodelegate_records(con: sqlite3.Connection) -> dict:
    """감사 축 «배분 0 보고» (prj3#Issue757 E) — 관리직이 받은 일을 아무에게도 시키지 않고 결과를 올린 건.

    *"실작업인가"* 는 판정 영역이라 기계가 가를 수 없다. 대신 원장 사실 셋을 조인한다:
      ① 관리직(카탈로그 `nonexec`)이 받은 배분 D(`payload.worker_bot_id` = 그 봇)
      ② 그 봇의 상향 보고 — `fbot_request` 중 `from` = 그 봇 · `corr_id` = D (defer 가 배분 id 를 단다)
      ③ D 이후 첫 보고까지 그 봇이 낸 하위 배분
    판정 (prj3#Issue827 — 짝 1순위를 Issue739 계보로):
      ⓐ ③ 중 **계보가 D 를 가리키는** 하위가 있으면 **위임** — `parent_dispatch_id` = D · `requester_ref` = D ·
         모호 자식(`parent_ambiguous`)은 후보 배분 전부(`ambiguous_parent_candidates` — Issue781 과 같은 규칙)
      ⓑ 없으면 종전 일 키 — 같은 일 키(`payload.issue`) 하위가 있으면 **위임** · 하위가 0건이면 **nodelegate**
      ⓒ 둘 다 없으면 **unknown** — 키가 다른(계보가 남을 가리키는) 하위만 있거나 D 의 키가 비면(인박스 기상 등).
      같은 팀장의 병행 작업이 서로를 가리지 않게 계보·일 키 어느 쪽으로도 안 이어지면 확정하지 않는다(codex plan 점검 medium 3).
      topic 지휘 배분(일 키 없음)도 ⓐ 로 위임이 선다 — 실측 `fbotdisp-1790632081-fcc1bb87`(하위 9건 `requester_ref`).
    """
    roles = {r[0]: r[1] for r in con.execute("SELECT bot_id, role FROM bot")}
    disp = []
    for r in con.execute("SELECT id, owner, payload, created_at FROM job WHERE kind = ? ORDER BY created_at",
                         (JOB_KIND,)):
        try:
            pl = json.loads(r[2] or "{}")
        except (ValueError, TypeError):
            pl = {}
        disp.append({"id": r[0], "owner": r[1], "pl": pl, "at": r[3],
                     "payload": pl, "created_at": r[3]})     # `ambiguous_parent_candidates` 레코드 모양
    reports = {}
    for r in con.execute("SELECT payload, created_at FROM job WHERE kind = 'fbot_request' ORDER BY created_at"):
        try:
            pl = json.loads(r[0] or "{}")
        except (ValueError, TypeError):
            continue
        key = (pl.get("from") or "", pl.get("corr_id") or "")
        if key[0] and key[1] and key not in reports:
            reports[key] = r[1]
    out = {"nodelegate": [], "unknown": [], "delegated": 0}
    # 모호 자식의 후보 부모는 자식마다 한 번만 센다 — 배분 d 마다 전체 `disp` 를 다시 훑으면 O(d×자식×배분)이다
    #   (실측 2051건·모호 356건에서 status 50초+, prj3#Issue1160)
    _ambig_memo = {}

    def _ambig_ids(k):
        if k["id"] not in _ambig_memo:
            _ambig_memo[k["id"]] = {p["id"] for p in ambiguous_parent_candidates(k, disp)}
        return _ambig_memo[k["id"]]

    for d in disp:
        bot = d["pl"].get("worker_bot_id") or ""
        if not bot or not _is_nonexec(roles.get(bot)):
            continue
        rep_at = reports.get((bot, d["id"]))
        if rep_at is None:
            continue
        key = (d["pl"].get("issue") or "").strip()
        kids = [k for k in disp if k["owner"] == bot and d["at"] <= k["at"] <= rep_at and k["id"] != d["id"]]
        item = {"job_id": d["id"], "bot": bot, "issue": key, "dispatcher": d["owner"],
                "received_at": d["at"], "reported_at": rep_at}
        lineage = [k for k in kids
                   if d["id"] in (k["pl"].get("parent_dispatch_id"), k["pl"].get("requester_ref"))
                   or d["id"] in _ambig_ids(k)]
        if lineage or (key and any((k["pl"].get("issue") or "").strip() == key for k in kids)):
            out["delegated"] += 1
        elif key and not kids:
            out["nodelegate"].append(item)
        else:
            out["unknown"].append(item)
    return out


# ── brief (prj3#Issue779_7) ─────────────────────────────────────────────────
# 관리 조회는 `status`(JSON 1.6KB)·`fbot-state get`·`list`·`fbot-inbox pending` 을 조합해 읽었다 — 4일 약 250회.
# 호출 1회는 그 시점 컨텍스트 전체를 다시 읽으므로, 봇 기준으로 필요한 것만 **한 번에·30줄 이내** 텍스트로 낸다.

def _age(ts) -> str:
    s = max(int(time.time()) - int(ts or 0), 0)
    return f"{s // 60}분" if s < 3600 else (f"{s // 3600}시간" if s < 86400 else f"{s // 86400}일")


def _disp_line(j) -> str:
    pl = j.get("payload") or {}
    what = pl.get("issue") or pl.get("topic") or "?"
    return (f"- {j['id']} {what} → {pl.get('worker_bot_id') or '?'}({pl.get('role') or '?'}) "
            f"{j['status']} · {_age(j.get('created_at'))} 전")


def brief_lines(con, bot_id=None, limit=30) -> list:
    """봇 기준 상태 요약 — 나·내가 낸 배분·내게 온 배분·인박스·완료 감지. bot_id 가 없으면 조직 요약."""
    acts = active_dispatches(con)
    try:
        done_ids = {d.get("job_id") or d.get("id") for d in detect_completions(con)}
    except Exception:
        done_ids = set()
    out = []
    if bot_id:
        b = con.execute("SELECT * FROM bot WHERE bot_id=?", (bot_id,)).fetchone()
        if not b:
            return [f"대장에 없는 봇: {bot_id}"]
        b = dict(b)
        out.append(f"# {bot_id} — {b.get('role')}·{b.get('state')} · 현재 작업: {b.get('current_task') or '(없음)'}")
        mine = [j for j in acts if j.get("owner") == bot_id]
        out.append(f"## 내가 낸 배분 {len(mine)}건" + (f" · 완료 감지 {len([j for j in mine if j['id'] in done_ids])}건 → sweep"
                                                   if any(j["id"] in done_ids for j in mine) else ""))
        out += [_disp_line(j) for j in mine[:8]]
        try:   # prj3#Issue1284 ② — 내가 낸 Req 배분이 전부 끝났는데 Req 가 접수에 남아 있다 — 옮기는 것은 배분자 몫.
            #   인박스·내게 온 배분보다 앞에 둔다 — 뒤에 두면 `limit` 절단에 조용히 잘린다(2차 리뷰)
            _rw = req_stranded(con, owner=bot_id, acts=acts)
        except Exception as e:
            _rw, out = [], out + [f"## Req 완료 이동 대기 — 조회 실패: {str(e)[:80]}"]
        if _rw:
            out.append(f"## Req 완료 이동 대기 {len(_rw)}건 (배분 전부 종결 · Request.md 미이동 — 확인 후 옮긴다)")
            out += [f"- {x['req']}" + (f"(prj{x['prj']})" if x.get("prj") else "") + f" [{x['why']}]: {x['cmd']}" for x in _rw[:3]]
        got = [j for j in acts if (j.get("payload") or {}).get("worker_bot_id") == bot_id]
        if got:
            out.append(f"## 내게 온 배분 {len(got)}건")
            out += [_disp_line(j) for j in got[:5]]
        try:
            _pd = _inbox_mod().pending(bot_id=bot_id, limit=5) or {}
            items, dsp = _pd.get("items") or [], _pd.get("dispatching") or []
        except Exception as e:
            items, dsp, out = [], [], out + [f"## 인박스 — 조회 실패: {str(e)[:80]}"]
        if items:
            out.append(f"## 인박스 미처리 {len(items)}건 (reply 로 답한다)")
            out += [f"- {it['id']} ← {it.get('from') or it.get('from_session') or '?'} [{it.get('kind') or 'ask'}]: "
                    f"{(it.get('body') or '').strip()[:80]}" for it in items]
        if dsp:   # prj3#Issue816 — 넛지에서 빠진 요청. 연결 배분이 닫히면 sweep·close 가 요청도 닫는다
            out.append(f"## 인박스 배분 중 {len(dsp)}건: " + " · ".join(f"{x['id']} → {x['dispatch']}" for x in dsp[:5]))
    else:
        work = con.execute("SELECT bot_id, role, state, current_task FROM bot WHERE state<>'checkout'"
                           " ORDER BY role, bot_id").fetchall()
        out.append(f"# 조직 — 근무 중 {len(work)} · 열린 배분 {len(acts)} · 완료 감지 {len(done_ids & {j['id'] for j in acts})} → sweep")
        out += [f"- {r['bot_id']}({r['role']}·{r['state']}): {(r['current_task'] or '')[:60]}" for r in work[:12]]
        if acts:
            out.append("## 열린 배분 (최근)")
            out += [_disp_line(j) for j in acts[-10:]]
    return out[:limit]


def cmd_brief(args) -> int:
    con = connect()
    try:
        for ln in brief_lines(con, args.bot or os.environ.get("FBOT_ID") or None):
            print(ln)
    finally:
        con.close()
    return 0


# prj3#Issue786_2 부수 — fpm-do 즉시 실패(가드 거부·경로 오류) 확인 창(팀장 L 결정 `fbotev-1790626491-8dc4e0d4`).
#   이 창 안에 비0 으로 끝나면 `spawned.ok=false`. 출근 무기록 감지는 watch 몫이다(여기서 기다리지 않는다).
SPAWN_PROBE_SECS = 3
# prj3#Issue1038 — 몸체 출근 확인 창. ok 는 «fpm-do 가 안 죽었다» 가 아니라 «몸체가 출근했다» 여야 한다.
#   env `FBOT_SPAWN_READY_SECS` 로 조정(테스트·느린 부팅)
SPAWN_READY_SECS = int(os.environ.get("FBOT_SPAWN_READY_SECS") or 90)


def _cancel_failed_spawn(job_id, by, spawned) -> bool:
    """spawn 실패 배분을 `cancelled`(spawn_failed)로 닫는다 (prj3#Issue903) — 기록만 있고 몸체가 없는 open 잔류 방지.
    출근 전(open)인 배분만 대상이라 이미 움직인 배분은 건드리지 않는다. 취소하면 True."""
    con = connect()
    try:
        _ev(con, by or BOT_ID, "cancel", f"{job_id}: spawn_failed"[:120], job_id)
        cur = con.execute(
            "UPDATE job SET status = 'cancelled', result = ? WHERE id = ? AND status = 'open'",
            (json.dumps({"verdict": "spawn_failed", "reason": "spawn_failed: " + str(
                (spawned or {}).get("reason") or (spawned or {}).get("error") or spawned)[:200],
                **({"cause": "harness_overhead"} if (spawned or {}).get("cause") == "harness_overhead" else {}),   # prj3#Issue986
                "cancelled_by": by, "from_status": "open", "cancelled_at": int(time.time())},
                ensure_ascii=False), job_id))
        con.commit()
        return cur.rowcount == 1
    finally:
        con.close()


SPAWN_MARK_BY = "fbot-lead:spawn"   # prj3#Issue1034 — fpm-do claim 이 못 박은 기동 행의 spawned_by 기본값


def _mark_spawned(job_id, by=SPAWN_MARK_BY) -> None:
    """기동 표지 단일 지점 (prj3#Issue1034) — `spawned_at` 과 `spawned_by` 를 함께 남긴다.

    `spawned_by` 가 없으면 퇴근 훅의 `dispatch-claim --release` 가 그 행을 지나쳐 잠금·`claim_history` 가 비게 된다.
    fpm-do 의 선점(dispatch-claim)이 이미 박은 `spawned_by` 는 덮어쓰지 않는다.
    """
    con = connect()
    try:
        con.execute("UPDATE job SET payload = json_set(payload, '$.spawned_at', ?, '$.spawned_by', "
                    "COALESCE(NULLIF(json_extract(payload, '$.spawned_by'), ''), ?)) WHERE id = ?",
                    (int(time.time()), by, job_id))
        con.commit()
    finally:
        con.close()


# ── prj3#Issue1372_6 1단계 — 호스트가 Orca 면 몸체를 Orca 창으로 띄우는 기동 경로 ─────────────────────────────────
#   설계: `_doc_arch/fbot-arch/18-host-boundary.md` «단계» · 위임 진입 «수송 수단 고르기»(rules-ondemand/session-delegation-rules.md).
#   판정(누구에게·어느 prj·권한)과 원장 기록은 fpm-do 경로와 같다 — 갈리는 것은 «몸체를 누가 띄우나» 뿐이다.
#   ⚠️ 켜기 스위치는 policy `fbot_orca_spawn: 1`(기본 0 = 꺼짐) — 꺼져 있으면 호스트 판정조차 하지 않는다(지금과 같음).
#      결속 공백(prj3#Issue1372_11 로 메움) — `agent launch` 는 env 를 못 실어 몸체가 출근하지 못했다. 이제 어댑터 `orca_terminal_launch`
#      (terminal create + 기동 줄 파일 source)로 fpm-do 와 같은 `FBOT_ID=… FBOT_TASK=… claude …` 줄을 보낸다. 켤지 여부는 실기 1건 뒤 사람이 정한다.
#   호스트 판정은 판정기(host-detect.sh) 한 곳, Orca CLI 호출은 어댑터(orca-adapter.sh) 한 곳 — 이 파일은 둘을 부를 뿐이다.
_HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
HOST_DETECT_SH = os.path.join(_HOOKS_DIR, "lib", "host-detect.sh")
ORCA_ADAPTER_SH = os.path.join(_HOOKS_DIR, "lib", "orca-adapter.sh")
ORCA_SPAWN_KEY = "fbot_orca_spawn"     # policy.yml 정수 키 — 1 이면 켬. 부재·0·판독 실패 = 꺼짐
ORCA_SPAWN_AGENT = "claude"            # 기동 줄의 몸체 실행 파일(prj3#Issue1372_11 전에는 `agent launch --agent` 값)


def _fpm_contract_path() -> str:
    return os.environ.get("FBOT_FPM_CONTRACT") or os.path.join(os.path.expanduser("~"), ".bin", "fpm-contract")


def _orca_spawn_on() -> bool:
    """Orca 기동 경로 스위치 — policy `fbot_orca_spawn` 이 1 일 때만 참. 판독 실패는 꺼짐(지금 경로)."""
    try:
        return int(load_policy().get(ORCA_SPAWN_KEY, 0)) == 1
    except Exception:  # noqa: BLE001 — 스위치 판독 실패가 배분을 막지 않는다. swallow-ok: 꺼짐 = 종전 fpm-do 경로
        return False


def _host_detect() -> tuple:
    """배분하는 세션의 호스트 — 판정기(host-detect.sh) 결과 `(host, reason)`. 실패는 `("terminal", 사유)`(Orca 로 보지 않는다).
    테스트는 이 함수를 바꿔 끼우거나(판정기 주입), 가짜 `orca` 셸 스텁을 PATH 에 두고 판정기를 그대로 돌린다."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    try:
        p = subprocess.run(["bash", "-c", '. "$1" || exit 9; host_detect "$2" "$3"; printf "%s\\n%s\\n" "$HOST" "$HOST_REASON"',
                            "_", HOST_DETECT_SH, sid, str(os.getppid())],
                           capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        return "terminal", f"판정기 실행 실패: {e}"[:200]
    lines = (p.stdout or "").splitlines()
    if p.returncode != 0 or not lines or not lines[0].strip():
        return "terminal", f"판정기 실패 rc={p.returncode}: {(p.stderr or '').strip()[:160]}"
    return lines[0].strip(), (lines[1].strip() if len(lines) > 1 else "")


def _spawn_route(next_step, unattended=False) -> dict:
    """몸체를 띄울 수단 — **진입 시 분기 단일 지점** (prj3#Issue1372_6). `{via: orca|fpm_do, why, host?, gaps?}`.

    orca 조건: 스위치 켬 · 사람 앞 기동(무인 tick 아님 — 창 없이 무인으로 돌릴 때는 fpm-do) · 호스트 판정 orca ·
    운반 못 하는 속성(gaps) 없음. gaps = 기동 명세의 것(격리·게시 승인·effort·자동 압축·흐름 키) + 권한 등급이 bypass 가 아님
    (floor 자리를 호스트 기본 권한으로 띄우면 등급 세탁이다) + 직능 정의(`--agent`)가 붙는 자리."""
    hl = (next_step or {}).get("host_launch")
    if not _orca_spawn_on():
        return {"via": "fpm_do", "why": "switch_off"}
    if unattended:
        return {"via": "fpm_do", "why": "unattended"}
    if not hl:
        return {"via": "fpm_do", "why": "no_host_launch"}
    host, reason = _host_detect()
    if host != "orca":
        return {"via": "fpm_do", "why": "host_not_orca", "host": host, "host_reason": reason}
    gaps = list(hl.get("gaps") or [])
    worker = hl.get("worker")
    try:
        mode = (_org_mod().launch_permission(worker) or {}).get("mode")
    except Exception as e:  # noqa: BLE001 — 권한을 모르면 Orca 로 띄우지 않는다(넓히는 쪽으로 실패하지 않는다)
        mode = f"unknown({type(e).__name__})"
    if mode != "bypass":
        gaps.append(f"permission:{mode}")
    agent = _seat_agent_name_of(worker)
    if agent and agent.startswith("fbot-"):
        gaps.append(f"agent_def:{agent}")
    if gaps:
        return {"via": "fpm_do", "why": "host_gaps", "host": host, "host_reason": reason, "gaps": gaps}
    return {"via": "orca", "why": "host_orca", "host": host, "host_reason": reason}


def _orca_guard() -> str:
    """임시 원장(테스트)에서 실 Orca·실 기동 기록을 건드리지 않게 막는다 — `_run_spawn` 의 prj3#Issue993 가드와 같은 이유.
    임시 원장이면 PATH 의 `orca` 가 임시 디렉터리 안(가짜 스텁)이고 기동 기록(PM_DO_LOG)이 지정돼 있어야 한다. 막으면 사유."""
    if not _inbox_mod()._scratch_ledger():
        return ""
    import shutil
    import tempfile
    roots = {os.path.realpath(tempfile.gettempdir()), os.path.realpath("/tmp")}
    ob = shutil.which("orca")
    if not ob or not any(os.path.realpath(ob).startswith(r + os.sep) for r in roots):
        return "임시 원장에서 실 Orca 기동 금지 — 테스트는 임시 디렉터리의 가짜 orca 스텁을 PATH 앞에 둔다 (prj3#Issue1372_6)"
    if not os.environ.get("PM_DO_LOG"):
        return "임시 원장에서 실 기동 기록 금지 — 테스트는 PM_DO_LOG 를 임시 파일로 준다 (prj3#Issue1372_6)"
    return ""


_ORCA_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")     # 봇 명명 문자 집합 — fpm-do `-n`·창 이름과 같은 판정(대상 셸 재파싱 — 주입 방지)


def _orca_launch_line(hl, prompt) -> tuple:
    """Orca 터미널에 보낼 몸체 기동 줄 — **조립 단일 지점** (prj3#Issue1372_11). `(줄, None)` 또는 `(None, 사유)`.

    fpm-do 봇 기동 줄과 같은 값을 싣는다: 결속 env `FBOT_ID`·`FBOT_TASK`(fbot-checkin F2 가 출근·current_task 를 켠다) +
    `claude <권한 플래그> [--model] -n <봇> '<프롬프트>'`. 권한 플래그는 판정 단일 지점 `fbot-org launch-flags`(launch_permission)
    의 값을 그대로 쓴다(리터럴을 두지 않는다 — 등급 세탁 금지). Orca 창은 사람이 보는 TUI 라 `-p` 를 붙이지 않고
    `FPM_SESSION_ORIGIN=pm-do`(«-p 몸체» 표지)도 싣지 않는다. 줄은 대상 셸이 다시 파싱하므로 값은 전부 shlex 인용,
    봇 이름·모델은 명명 문자 집합만 통과."""
    import shlex
    worker = str((hl or {}).get("worker") or "")
    if not _ORCA_NAME_RE.match(worker):
        return None, f"작업자 이름이 명명 문자 집합 밖: {worker!r}"[:200]
    model = str((hl or {}).get("model") or "")
    if model and not _ORCA_NAME_RE.match(model):
        return None, f"모델 값이 별칭 문자 밖: {model!r}"[:200]
    if not prompt:
        return None, "빈 프롬프트"
    try:
        flags = (_org_mod().launch_permission(worker) or {}).get("flags") or ""
        ftoks = shlex.split(flags)
    except Exception as e:  # noqa: BLE001 — 권한을 모르면 띄우지 않는다(넓히는 쪽으로 실패하지 않는다)
        return None, f"권한 플래그 해소 실패: {type(e).__name__}: {e}"[:200]
    task = " ".join(str((hl or {}).get("fbot_task") or "").split())   # 표시값 — 한 줄
    parts = [f"FBOT_ID={worker}", f"FBOT_TASK={shlex.quote(task)}", ORCA_SPAWN_AGENT]
    parts += [shlex.quote(t) for t in ftoks]
    if model:
        parts += ["--model", model]
    parts += ["-n", worker, shlex.quote(prompt)]
    return " ".join(parts), None


def _spawn_orca(hl) -> dict:
    """Orca 세 걸음 중 앞 둘 — `fpm-contract brief` → 어댑터 `orca_repo_add`·`orca_terminal_launch` (prj3#Issue1372_6·_11).

    둘째 걸음은 `agent launch` 가 아니라 «터미널 생성 + 기동 줄» 이다(prj3#Issue1372_11) — `agent launch` 는 env 를 싣지 못해
    몸체에 결속 신호 `FBOT_ID` 가 없었다. 기동 줄은 `_orca_launch_line` 이 fpm-do 와 같은 값으로 조립한다.
    세 번째(await)는 하지 않는다 — 배분의 완료 수령은 원장(sweep)이 한다(규칙 3: 완료의 정본은 원장 전이와 이슈 ✅ + hash).
    실패는 **자동 전환하지 않는다** — `{ok: False, host: orca, stage, rc, error}` 를 돌려주고 호출자가 원장에 남긴다.
    성공은 `{ok: True, host: orca, handoff_job, terminal, prj_path, bind: "env"}` — 출근은 몸체의 fbot-checkin 이 한다(기다리지 않는다)."""
    import shutil
    base = {"ok": False, "host": "orca"}
    why = _orca_guard()
    if why:
        return dict(base, stage="guard", error=why)
    prj = hl.get("prj")
    try:
        prj_path = _org_mod().prj_path(prj)
    except Exception as e:  # noqa: BLE001
        return dict(base, stage="prj_path", error=f"prj{prj} 경로 해소 실패: {e}"[:200])
    if not prj_path or not os.path.isdir(prj_path):
        return dict(base, stage="prj_path", error=f"prj{prj} 경로 없음: {prj_path}"[:200])
    home = os.path.expanduser("~")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("FBOT_", "CLAUDE_CODE_")) and k not in ("PM_DO_NO_TRANSFORM", "PM_DO_NO_WATCH")}
    env["PATH"] = os.pathsep.join([os.path.join(home, ".bin"), env.get("PATH", "/usr/bin:/bin")]) \
        if os.path.join(home, ".bin") not in env.get("PATH", "").split(os.pathsep) else env["PATH"]
    if hl.get("no_transform"):
        env["PM_DO_NO_TRANSFORM"] = "1"
    if hl.get("no_watch"):
        env["PM_DO_NO_WATCH"] = "1"
    zsh = shutil.which("zsh", path=env["PATH"])
    contract = _fpm_contract_path()
    if not zsh or not os.path.isfile(contract):
        return dict(base, stage="brief", error=f"zsh 또는 fpm-contract 없음: {contract}")
    try:
        b = subprocess.run([zsh, contract, "brief", str(prj), hl.get("task") or ""], capture_output=True, text=True,
                           env=env, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return dict(base, stage="brief", error=f"brief 실행 실패: {e}"[:200])
    if b.returncode != 0:
        return dict(base, stage="brief", rc=b.returncode, error=f"brief rc={b.returncode}: {(b.stderr or b.stdout).strip()[:300]}")
    out, rest = {}, (b.stdout or "")
    head, sep, prompt = rest.partition("\nprompt=")
    if not sep and rest.startswith("prompt="):
        head, prompt = "", rest[len("prompt="):]
    for ln in head.splitlines():
        k, _, v = ln.partition("=")
        out[k.strip()] = v
    prompt = prompt.rstrip("\n")
    if not prompt or not out.get("job"):
        return dict(base, stage="brief", error=f"brief 출력 해석 실패: {rest[:200]!r}")
    line, lerr = _orca_launch_line(hl, prompt)
    if not line:
        return dict(base, stage="launch_line", handoff_job=out["job"], prj_path=prj_path, error=lerr,
                    brief_record="running — 기동 기록을 닫는 계약 명령은 prj3#Issue1372_8")
    script = ('. "$1" || exit 9\n'
              'ra=$(orca_repo_add "$2"); rc=$?\n'
              'if [ "$rc" -ne 0 ]; then printf "stage=repo_add\\n%s\\n" "$ra"; exit "$rc"; fi\n'
              'orca_terminal_launch "path:$2" "$3" "$4"\n')
    try:
        L = subprocess.run(["bash", "-c", script, "_", ORCA_ADAPTER_SH, prj_path, line, str(hl.get("worker") or "")],
                           capture_output=True, text=True, env=env, timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return dict(base, stage="launch", handoff_job=out["job"], error=f"어댑터 실행 실패: {e}"[:200])
    body = (L.stdout or "").strip()
    stage = "repo_add" if body.startswith("stage=repo_add") else "launch"
    if L.returncode != 0:
        return dict(base, stage=stage, rc=L.returncode, handoff_job=out["job"], prj_path=prj_path,
                    error=f"Orca 기동 실패 rc={L.returncode}: {body[:300] or (L.stderr or '').strip()[:300]}",
                    brief_record="running — 기동 기록을 닫는 계약 명령은 prj3#Issue1372_8")
    m = re.search(r'"handle"\s*:\s*"([^"]+)"', body)
    return {"ok": True, "host": "orca", "handoff_job": out["job"], "terminal": m.group(1) if m else None,
            "prj_path": prj_path, "watch": out.get("watch") or "", "bind": "env"}


def _record_host_launch(job_id, spawned) -> None:
    """`_host_launch_record` 를 배분 행 payload 에 적는다 — Orca 경로가 아니면 아무것도 하지 않는다(원장 무접촉)."""
    rec = _host_launch_record(spawned)
    if not rec:
        return
    con = connect()
    try:
        con.execute("UPDATE job SET payload = json_set(payload, '$.host_launch', json(?)) WHERE id = ?",
                    (json.dumps(rec, ensure_ascii=False), job_id))
        con.commit()
    finally:
        con.close()


def _host_launch_record(spawned) -> dict:
    """원장 payload `host_launch` 에 남길 값 — Orca 경로일 때만(fpm-do 경로는 종전 그대로 아무것도 더하지 않는다)."""
    if (spawned or {}).get("host") != "orca":
        return {}
    keep = ("ok", "stage", "rc", "error", "handoff_job", "terminal", "prj_path", "bind")
    return dict({k: spawned[k] for k in keep if k in spawned}, via="orca", at=int(time.time()))


_SPAWN_CTX = {"unattended": False}  # spawn_dispatch 가 무인(tick --pending) 기동 동안만 켠다 — 단일 스레드 CLI


def _spawn_now(next_step, unattended=None) -> dict:
    """`dispatch --spawn` (prj3#Issue779_8) — next_step 이 fpm-do 면 **같은 호출 안에서** 분리 실행한다.

    종전엔 배분자가 next_step 을 별도 도구 호출로 실행했다(4일 57회 — 그 앞 `which fpm-do` 확인까지).
    실행을 잊으면 워커는 출근 0회로 reap 되기도 했다(Issue554). 집행은 인박스 기상과 같은 단일 지점
    `fbot-inbox._run_spawn`(분리 실행·상속 봇 env 차단·로그). Agent 형태는 Claude 의 Agent 도구로만
    띄울 수 있어 그대로 돌려준다.
    """
    if (next_step or {}).get("run") != "fpm_do":
        return {"ok": False, "reason": "Agent 형태 — next_step.agent 를 Agent 도구로 띄울 것"}
    # prj3#Issue1372_6 — 호스트가 Orca 면 Orca 창으로(스위치 켬·운반 못 하는 속성 없음일 때만). 꺼져 있으면 종전과 같은 값을 돌려준다
    if unattended is None:
        unattended = _SPAWN_CTX.get("unattended", False)
    route = _spawn_route(next_step, unattended)
    if route["via"] == "orca":
        return dict(_spawn_orca(next_step["host_launch"]), route=route)
    try:
        wid = (re.match(r"FBOT_ID=([A-Za-z0-9._-]+)\s", next_step["fpm_do"]) or [None, None])[1]
        t0 = int(time.time())

        def _ready():   # 출근 이벤트(CHECKIN_EVENTS)가 기동 시각 이후 원장에 있는가
            con = connect()
            try:
                return _checked_in_since(con, wid, t0)
            finally:
                con.close()
        def _launched():   # prj3#Issue1162 — fpm-do 가 기동 단계까지 갔는가(출근 이벤트가 부하로 누락돼도 남는 증거)
            con = connect()
            try:
                return _launched_since(con, wid, t0)
            finally:
                con.close()
        res = _inbox_mod()._run_spawn(next_step["fpm_do"], probe_secs=SPAWN_PROBE_SECS,
                                      ready=_ready if wid else None, ready_secs=SPAWN_READY_SECS if wid else 0,
                                      launched=_launched if wid else None)
        if route.get("why") != "switch_off":     # prj3#Issue1372_6 — 스위치를 켰을 때만 «왜 fpm-do 인가» 를 싣는다(꺼짐 = 종전 값 그대로)
            res = dict(res, route=route)
        return res
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


SUMMARY_MAX = 100   # prj3#Issue1011 — hub 카드 1줄 상한(글자)
_SUMMARY_TAIL_RE = re.compile(r"\s+—\s+(?:\[Issue399 완료 통지 규약\]|topic 잘림:|잘림 —).*", re.S)
_SUMMARY_SENT_RE = re.compile(r"(?<=[.!?。])\s")


def dispatch_summary(ident: str) -> str:
    """배분 식별자 → hub 카드용 사람 1줄 (prj3#Issue1011). 규약 꼬리·«topic 잘림» 안내·개행 뒤·둘째 문장을 뺀다.

    전문 정본은 payload.issue(`topic <배분id>`) — summary 는 표시용이라 기동 프롬프트에는 쓰지 않는다.
    """
    t = _SUMMARY_TAIL_RE.sub("", (ident or "").strip()).strip()
    t = t.splitlines()[0].strip() if t else ""
    t = _SUMMARY_SENT_RE.split(t, maxsplit=1)[0].strip()
    return t if len(t) <= SUMMARY_MAX else t[:SUMMARY_MAX - 1].rstrip() + "…"


def cmd_topic(args) -> int:
    """배분 식별자 전문 조회 (prj3#Issue786_1) — `fit_prompt` 가 남긴 «topic 잘림» 줄이 가리키는 정본(payload.issue)."""
    con = connect()
    try:
        r = con.execute("SELECT payload FROM job WHERE id = ? AND kind = ?", (args.job_id, JOB_KIND)).fetchone()
    finally:
        con.close()
    if not r:
        raise Reject(1, f"배분 없음: {args.job_id}")
    pl = json.loads(r[0] or "{}")
    emit({"ok": True, "action": "topic", "job_id": args.job_id,
          "ident_kind": pl.get("ident_kind"), "topic": pl.get("issue"),
          "summary": pl.get("summary") or dispatch_summary(pl.get("issue") or "")})
    return 0


def _isolation_dir() -> str:
    return os.environ.get("FBOT_ISOLATION_DIR") or os.path.expanduser("~/.claude/data/fbot/isolation")


def _review_job(con, job_id, pl, status):
    """`fbot-review/1` 의 job 머리 재료 — 원장(배분 행·봇 제목·워커 보고)에서만 읽는다(복제 아님)."""
    def title(bot):
        r = con.execute("SELECT title FROM bot WHERE bot_id = ?", (bot,)).fetchone() if bot else None
        return (r[0] if r and r[0] else bot) or ""
    row = con.execute("SELECT owner, created_at FROM job WHERE id = ? AND kind = ?", (job_id, JOB_KIND)).fetchone()
    src, dst = (row[0] if row and row[0] else ""), pl.get("worker_bot_id") or ""
    reps = worker_reports(con, {"id": job_id, "payload": pl}, 0)
    last = reps[-1] if reps else None
    return {"job_id": job_id, "ident": pl.get("issue") or "", "prj": pl.get("prj"), "status": status, "src": src, "src_title": title(src),
            "dst": dst, "dst_title": title(dst), "dst_role": pl.get("role") or "",
            "dispatched_ts": int(row[1]) if row else None,
            "report": {"text": last["body"].strip().split("\n\n", 1)[0], "ts": last["at"]} if last else None}


def _isolation_purge() -> int:
    """만료된 반려 보관 ref 정리 (prj3#Issue1221 ①) — 격리 배분이 있었던 repo(payload.cwd) 전부를 훑는다. 멱등.

    repo 하나가 실패해도 나머지는 계속하고, 실패는 `errors` 로 알린다(rc 1) — 조용히 건너뛰지 않는다."""
    iso = _isolation()
    con = connect()
    try:
        rows = con.execute("SELECT payload FROM job WHERE kind = ?", (JOB_KIND,)).fetchall()
    finally:
        con.close()
    repos = sorted({pl.get("cwd") for pl in (json.loads(r[0] or "{}") for r in rows) if pl.get("isolate") and pl.get("cwd")})
    purged, errors = [], []
    for repo in repos:
        if not os.path.isdir(repo):
            continue
        try:
            purged += iso.purge_expired(repo)
        except iso.IsolationError as e:
            errors.append({"repo": repo, "error": str(e)})
    emit({"ok": not errors, "action": "isolation.purge", "purged": purged, "repos": repos, "errors": errors})
    return 1 if errors else 0


def cmd_isolation(args) -> int:
    """격리 배분(`dispatch --isolate`) 결과 회수·승인/반려 (prj3#Issue1191 ①②).

    collect = 네이티브 worktree 결과를 **내부 형식**으로 회수해 `FBOT_ISOLATION_DIR/<job_id>.json` 에 남기고(본 워킹트리 무접촉),
    화면 payload `fbot-review/1`(prj1#Issue663_11_3 계약)을 `FBOT_REVIEW_DIR/<job_id>.json`·`.diff.json` 으로 직렬화한다.
    approve = 그 patch 를 본 워킹트리에 반영하고 격리를 정리(기본은 커밋 안 함 · `--commit` 이면 반영 경로만 커밋해 `merge_sha` 반환, prj3#Issue1221 ②)
    reject = 반영 없이 정리하되 결과를 `refs/fbot/rejected/<job>` 에 `--keep-days`(기본 7)일 보관하고 `keep_until` 반환(Issue1221 ①)
    purge = 만료된 보관 ref 정리(전역 — 격리 배분을 한 repo 전부, `--job-id` 불요). 승인/반려 모두 요약 문서의 상태를 갱신한다.
    D-R2: 승인은 장부(Issue.md 등) 편집을 반영하지 않는다 — 결과 문장은 워커 report 에서 가져와 승인 2단계가 issue-tx 로 옮긴다.
    """
    if args.action == "purge":
        return _isolation_purge()
    if not args.job_id:
        raise Reject(2, f"isolation {args.action} 는 --job-id 필수")
    iso = _isolation()
    con = connect()
    try:
        r = con.execute("SELECT payload, status FROM job WHERE id = ? AND kind = ?", (args.job_id, JOB_KIND)).fetchone()
    finally:
        con.close()
    if not r:
        raise Reject(1, f"배분 없음: {args.job_id}")
    pl = json.loads(r[0] or "{}")
    job_status = r[1]
    name, repo = pl.get("isolate"), pl.get("cwd")
    if not name or not repo:
        raise Reject(1, f"격리 배분이 아니다(payload.isolate 없음): {args.job_id} — dispatch --isolate 로 배분한 건만 다룬다")
    # ⓑ — 엔진은 배분 시점에 payload 로 남긴다(구 payload 만 같은 규칙으로 도출). agent 엔진의 worktree 이름은 하네스가 정한
    #   `agent-<agentId>` 라 payload.isolate(`iso-…`)로는 못 찾는다 — 호출자가 Agent 결과(worktreePath)를 `--worktree` 로 넘긴다
    engine = pl.get("isolate_engine") or _isolate_engine(pl.get("prj"))
    wt_arg = (getattr(args, "worktree", None) or "").strip()
    if wt_arg:
        name = os.path.basename(wt_arg.rstrip("/"))
        if not iso.safe_name(name):
            raise Reject(1, f"--worktree 이름 형식 아님: {name!r} — iso-|agent-<영숫자·-> 만 (경로를 주면 마지막 구성요소를 쓴다)")
    d = _isolation_dir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"{args.job_id}.json")

    def _load():
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _save(rec):
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp, path)

    def _brief(rec):
        return {k: v for k, v in rec.items() if k != "patch"} | {"patch_bytes": len(rec.get("patch") or "")}

    if engine == "agent" and not wt_arg and args.action != "show" and _load() is None:
        raise Reject(1, f"engine=agent 격리 배분은 worktree 이름을 하네스가 정한다(agent-<agentId>) — Agent 결과의 worktreePath 를 "
                        f"`--worktree <경로>` 로 넘겨 회수한다: {args.job_id}")
    da = _diff_authority()
    rx = _review_export()

    def _policy():                                # 정책 값 파일(data/aoa/diff-review-authority.yml) — 못 읽으면 (None, 사유) → human 으로 닫는다
        try:
            return da.load_policy(), None
        except da.PolicyError as e:
            return None, str(e)

    def _with_authority(rec):
        pol, perr = _policy()
        try:
            return {**rec, **da.authority_for_record(pol, repo, rec, policy_error=perr)}
        except da.PolicyError as e:               # 닫힌 집합 위반 등 판정 중 불량 — 안전 쪽
            return {**rec, **da.authority_for_record(None, repo, rec, policy_error=str(e))}

    def _write_review(rec):
        """요약+diff 맵 직렬화 — 못 만들면 사유를 돌려준다(내부 회수는 이미 성공했다 · 조용히 건너뛰지 않는다)."""
        try:
            c = connect()
            try:
                job = _review_job(c, args.job_id, pl, job_status)
            finally:
                c.close()
            doc = rx.build_review(repo, rec, {**job, "engine": engine})
            return rx.write_review(doc, rx.build_diffs(rec, doc))
        except rx.ReviewExportError as e:
            return {"error": str(e)}

    def _review_decided(state, decided):
        """결정 뒤 요약 문서의 상태 갱신 — 문서가 없으면(②이전 회수분·직렬화 실패) 건너뛰고 그 사실을 알린다."""
        doc = rx.read_review(args.job_id)
        if doc is None:
            return {"skipped": "요약 문서 없음 — collect 때 직렬화되지 않았다"}
        try:
            return rx.write_review(rx.update_state(doc, state, decided))
        except rx.ReviewExportError as e:
            return {"error": str(e)}
    try:
        if args.action == "collect":
            rec = _with_authority(iso.collect(repo, name, test_cmd=getattr(args, "test_cmd", None)))
            _save(rec)
            emit({"ok": True, "action": "isolation.collect", "job_id": args.job_id, "record": _brief(rec), "file": path,
                  "review": _write_review(rec)})
            return 0
        rec = _load()
        if args.action == "show":
            if not rec:
                raise Reject(1, f"회수 기록 없음: {args.job_id} — 먼저 isolation collect")
            emit({"ok": True, "action": "isolation.show", "job_id": args.job_id, "record": _brief(rec), "file": path})
            return 0
        if rec is None:                           # 회수 전 승인·반려 — 지금 회수한다(원본 worktree 가 아직 있어야 한다)
            rec = _with_authority(iso.collect(repo, name))
        if rec.get("state") in ("approved", "rejected") and args.action == "approve":
            raise Reject(1, f"이미 {rec['state']}: {args.job_id}")
        by = getattr(args, "by", None)
        # approve·reject 는 같은 D-R6 게이트(계약 §9: 재배분·반려도 권한 ≥ authority) — 판정은 fbot-ident·fbot-diff-authority 단일 지점
        # ⓔ — 봇 몸체(FBOT_ID·결속 슬롯)는 --by 가 본인이어야 한다. 생략(= 사람 직접 호출로 오인돼 권한 대조 생략)·사칭(`--by human`)을 막는다
        ierr = _ident_mod().bot_caller_error(by, f"isolation {args.action}")
        if ierr:
            raise Reject(2, f"{ierr} — 봇 몸체는 `--by <본인 봇 id>` 필수(생략·타인 지칭 거부, human 건은 사람 세션만 통과)")
        if by:                                    # 승인자를 밝힌 호출(봇)만 권한 대조 — 호출자 권한 ≥ authority. 미지정 = 사람 세션의 직접 호출
            pol, perr = _policy()
            if pol is None:
                raise Reject(1, f"{args.action} 권한 판정 불가 — 정책 로드 실패({perr}) · 안전 쪽: 사람만")
            need = rec.get("authority") or "human"
            if not da.can_approve(pol, by, need):
                raise Reject(1, f"{by} 는 {need} 건을 {'승인' if args.action == 'approve' else '반려'}할 수 없다 — {rec.get('authority_reason') or ''}")
        by_name = by or _ident_mod().caller_bot() or "human"
        if args.action == "approve":
            msg = None
            if getattr(args, "commit", False):        # Issue1221 ② — 기본은 커밋 안 함. 결과 문장·장부는 승인 2단계(issue-tx) 몫이라 메시지는 출처만 적는다
                msg = f"Merge(isolation): {pl.get('issue') or ''} {args.job_id}".replace("  ", " ") + f"\n\n승인: {by_name}\n"
            res = iso.approve(repo, rec, exclude=rx.ledger_paths(rec.get("files", [])), commit_msg=msg)
        else:
            already = rec.get("state") == "rejected"  # 재반려는 새 보관을 만들지 않는다 — 최초 keep_until 을 유지(만료 뒤 되살리지 않음)
            res = iso.reject(repo, rec, keep_as=None if already else args.job_id, keep_days=getattr(args, "keep_days", iso.KEEP_DAYS))
            if already:
                res = {**res, **{k: rec[k] for k in ("keep_ref", "keep_until") if k in rec}}
    except iso.IsolationError as e:
        raise Reject(1, f"격리 처리 실패: {e}")
    except rx.ReviewExportError as e:             # 정책·계약 모듈 적재 실패 등 — 결정 전이라 아무것도 바꾸지 않았다
        raise Reject(1, f"리뷰 직렬화 불가: {e}")
    rec = {**rec, "state": res["state"], "resolved_at": int(time.time()),
           **{k: res[k] for k in ("keep_ref", "keep_until", "merge_sha") if k in res}}
    _save(rec)
    review = None
    if res["state"] in ("approved", "rejected"):
        review = _review_decided("merged" if res["state"] == "approved" else "rejected",
                                 {"action": "approve" if res["state"] == "approved" else "reject", "by": by_name,
                                  "ts": rec["resolved_at"], "note": None, "merge_sha": res.get("merge_sha")})
    extra = {}
    if args.action == "approve" and res["state"] == "conflict":
        # prj3#Issue1263 ③ — 충돌은 사람이 worktree 에서 rebase 해 푼다. 그 절차를 응답에 싣고 원장에 «해소 대기» 를 남긴다
        extra["resolve"] = _isolation_resolve_hint(args.job_id, rec, repo)
        rec = {**rec, "resolve": extra["resolve"]}
        _save(rec)
        _isolation_ledger_mark(args.job_id, "conflict", by_name, res.get("reason"))
    elif args.action in ("approve", "reject") and res["state"] in ("approved", "rejected"):
        _isolation_ledger_mark(args.job_id, None, by_name)          # 해소 대기 표지 해제(없으면 무변경)
        if args.action == "approve" and res.get("ledger_skipped"):
            # prj3#Issue1263 ④ — 장부(Issue.md)는 본 브랜치에 반영하지 않는다(D-R2·규칙10). 워커의 장부 편집을 승인 2단계가 옮기도록 안내한다
            extra["ledger_followup"] = _isolation_ledger_followup(rec, res["ledger_skipped"], pl.get("issue"), repo)
            rec = {**rec, "ledger_followup": extra["ledger_followup"]}
            _save(rec)
    emit({"ok": res["state"] != "conflict", "action": f"isolation.{args.action}", "job_id": args.job_id,
          "result": res, "record": _brief(rec), "review": review, **extra})
    return 0 if res["state"] != "conflict" else 1


def _isolation_resolve_hint(job_id, rec, repo) -> dict:
    """approve 충돌 해소 안내 (prj3#Issue1263 ③) — worktree 경로·기준 브랜치·명령 3단(rebase → 재 collect → 재 approve)."""
    base = rec.get("base_branch") or "<본 브랜치>"
    me = os.path.abspath(__file__)
    wt = rec.get("path") or "<격리 worktree 경로>"
    return {"worktree": wt, "branch": rec.get("branch"), "base_branch": rec.get("base_branch"),
            "commands": [f"git -C {wt} rebase {base}",
                         f"python3 {me} isolation collect --job-id {job_id}",
                         f"python3 {me} isolation approve --job-id {job_id}"],
            "note": "본 브랜치가 워커와 같은 자리를 먼저 고쳐 patch 가 맞지 않는다 — worktree 는 보존돼 있다. rebase 로 충돌을 풀고 "
                    "재 collect(patch 갱신) 뒤 재 approve. 포기하면 `isolation reject`. 해소 대기 중에는 close 도 거부된다 (prj3#Issue1260)"}


def _isolation_ledger_mark(job_id, state, by, reason=None) -> None:
    """격리 해소 대기 표지(`payload.isolation_state`) 설정/해제 (prj3#Issue1263 ③) — state=None 이면 해제.

    원장 상태(status)는 건드리지 않는다 — 표지는 «이 배분의 격리 결과가 충돌로 멈췄다» 는 사실을 원장에서 읽게 할 뿐이다.
    이벤트로도 남긴다(감사). 표지가 이미 같은 값이거나 없을 때의 해제는 무변경."""
    con = connect()
    try:
        row = con.execute("SELECT payload FROM job WHERE id = ? AND kind = ?", (job_id, JOB_KIND)).fetchone()
        if not row:
            return
        pl = _json_or_empty(row[0])
        if state is None:
            if "isolation_state" not in pl:
                return
            pl.pop("isolation_state", None)
            pl.pop("isolation_conflict_at", None)
        else:
            pl["isolation_state"] = state
            pl["isolation_conflict_at"] = int(time.time())
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE job SET payload = ? WHERE id = ? AND kind = ?", (json.dumps(pl, ensure_ascii=False), job_id, JOB_KIND))
        _ev(con, by or BOT_ID, "isolation-" + (state or "resolved"), f"{job_id}: {(reason or '')}"[:120], job_id)
        con.execute("COMMIT")
    finally:
        con.close()


def _patch_sections(patch, paths) -> str:
    """통합 patch 에서 지정 경로의 `diff --git` 구간만 뽑는다 (prj3#Issue1263 ④)."""
    want = set(paths or ())
    out, cur, keep = [], [], False
    for ln in (patch or "").splitlines(keepends=True):
        if ln.startswith("diff --git "):
            if keep:
                out.extend(cur)
            cur = []
            m = re.match(r"diff --git a/(.+?) b/(.+)$", ln.rstrip("\n"))
            keep = bool(m) and (m.group(2) in want or m.group(1) in want)
        cur.append(ln)
    if keep:
        out.extend(cur)
    return "".join(out)


def _isolation_ledger_followup(rec, skipped, issue, repo) -> dict:
    """approve 가 반영하지 않은 장부 편집의 후속 안내 (prj3#Issue1263 ④).

    결정(권장안): **자동 이동하지 않는다.** 장부(Issue.md)는 공유 파일이라 동시편집 규칙10(issue-tx)을 따라야 하고, 워커의 완료 마커는
    격리 브랜치 기준이라 본 브랜치와 갈려 있다. 그래서 approve 는 ① 워커가 장부에 한 편집(diff) ② 이슈 번호 ③ `issue-tx move` 명령을 돌려
    승인 2단계가 결과 문장·해시를 옮기게 한다. 이슈 번호는 `Issue<N>` 형식일 때만 move 명령을 싣는다."""
    tx = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sh", "issue-tx.py")
    num = issue if isinstance(issue, str) and re.fullmatch(r"Issue\d+(?:_\d+)?", issue) else None
    return {"skipped": list(skipped), "issue": num or issue,
            "ledger_patch": _patch_sections(rec.get("patch"), skipped)[:4000],
            "move": f"cd {repo} && python3 {tx} move {num} --to '✅ 완료'" if num else None,
            "note": "장부는 본 브랜치에 반영하지 않았다(D-R2·규칙10) — ledger_patch 의 결과 문장·해시를 옮기고 move 로 완료 섹션에 둔다 "
                    "(커밋은 issue-tx commit --issues). 반영 전에는 본 브랜치 Issue.md 와 원장이 갈려 있다"}


def cmd_status(args) -> int:
    """이번 달 배분 수·상한·활성 배분 목록 + 취소 집계(Issue446 — 완료와 분리)."""
    emit({"ok": True, "action": "status", **status_payload()})
    return 0


def status_payload() -> dict:
    """status 본문 — `status`·`wake` 공용 단일 지점(prj3#Issue1150). 읽기 전용."""
    pol = load_policy()
    month = month_key()
    con = connect()
    try:
        spent = dispatched_this_month(con, month)
        actives = active_dispatches(con)
        cancels = cancelled_dispatches(con)
        solos = solo_records(con)
        nodel = nodelegate_records(con)
    finally:
        con.close()
    month_solos = [s for s in solos if month_key(s["created_at"]) == month]
    # 취소는 **별도 축**이다 — dispatch.spent(예산 차감분)에서 빼지도, done 에 더하지도
    #   않는다. 예산은 이미 쓴 것이고 성과는 아니다. 그 둘을 동시에 성립시키는 유일한
    #   표현이 "따로 세어 따로 보여주기" 다 (Issue446).
    month_cancels = [c for c in cancels if month_key(c["cancelled_at"]) == month]
    return {
        "month": month,
        "dispatch": {"ns": DISPATCH_NS, "spent": spent,
                     "limit": pol["fbot_dispatch_monthly_limit"],
                     "remaining": max(pol["fbot_dispatch_monthly_limit"] - spent, 0),
                     # prj3#Issue696 — 월 상한은 알림 기준이다. remaining 0 이어도 배분은 된다
                     "blocking": False},
        "concurrent": {"active": len([j for j in actives if j["status"] == "open"]),
                       "limit": pol["fbot_dispatch_concurrent_limit"],
                       "actor_limit": _opt(pol, "fbot_dispatch_actor_limit")},
        "pattern_guards": {k: _opt(pol, k) for k in OPTIONAL_POLICY_DEFAULTS
                           if k != "fbot_dispatch_actor_limit"},
        "active_dispatches": [
            {"job_id": j["id"], "status": j["status"], "attempts": j["attempts"],
             "issue": j["payload"].get("issue"), "role": j["payload"].get("role"),
             "summary": j["payload"].get("summary") or dispatch_summary(j["payload"].get("issue") or ""),   # Issue1011
             "worker_bot_id": j["payload"].get("worker_bot_id"),
             "created_at": j["created_at"], "blocked_since": j["blocked_since"],
             "deferred_reason": j["payload"].get("deferred_reason"),   # Issue686
             "quota": j["payload"].get("quota")}                       # Issue743 — 쿼터 종료 blocked
            for j in actives
        ],
        "cancelled": {
            "total": len(cancels), "month": len(month_cancels),
            # 사유는 `cancel --reason` 이 강제해 원장에 이미 있다 — 여기서 지어내지 않는다.
            "recent": [
                {"job_id": c["id"], "issue": c["payload"].get("issue"),
                 "role": c["payload"].get("role"),
                 "worker_bot_id": c["payload"].get("worker_bot_id"),
                 "verdict": c["result"].get("verdict"), "reason": c["result"].get("reason"),
                 "cancelled_by": c["cancelled_by"], "cancelled_at": c["cancelled_at"]}
                for c in cancels[-5:][::-1]
            ],
        },
        # prj3#Issue612 — 분업 우회 감사축. 배분과 **나란히** 보여야 비율이 읽힌다:
        #   배분 0 · 우회 12 는 조항이 지켜지지 않는다는 신호이고, 그것을 보는 자리가 여기다.
        "solo": {
            "total": len(solos), "month": len(month_solos),
            "by_bot": {b: len([s for s in month_solos if s["owner"] == b])
                       for b in sorted({s["owner"] for s in month_solos})},
            "recent": [
                {"job_id": s["id"], "by": s["owner"],
                 "reason": s["payload"].get("reason"), "scope": s["payload"].get("scope"),
                 "prj": s["payload"].get("prj"), "created_at": s["created_at"]}
                for s in solos[-5:][::-1]
            ],
        },
        # prj3#Issue757 E — «배분 0 보고». solo(우회 사유 기록)가 사라져도 직접 수행은 여기서 드러난다
        "nodelegate": {
            "total": len(nodel["nodelegate"]), "unknown": len(nodel["unknown"]),
            "delegated": nodel["delegated"],
            "by_bot": {b: len([x for x in nodel["nodelegate"] if x["bot"] == b])
                       for b in sorted({x["bot"] for x in nodel["nodelegate"]})},
            "recent": nodel["nodelegate"][-5:][::-1],
        },
    }


# ── CLI ─────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="fbot-lead.py",
        description="fbot 팀장핀봇 판정 코어 (Issue436_3 s3) — 계약 fbot-arch.md §조직·§워크플로우 어댑터",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("pending", help="펜딩 큐 뷰 — issue-map --json 파생(startable/blocked)")
    sp.add_argument("--cwd", default=os.getcwd(), help="대상 프로젝트 루트(기본 현재 디렉토리)")
    sp.set_defaults(func=cmd_pending)

    sp = sub.add_parser("dispatch", help="배분 요청 — 수요측 가드 → HR hire → 배분 기록")
    # Issue526 — 둘 중 하나는 필수(cmd_dispatch 가 검증). required=True 를 풀되
    #   argparse 상호배타 그룹은 쓰지 않는다 — 둘 다 준 경우 --issue 우선이 자연스럽고,
    #   그룹으로 막으면 스크립트가 두 값을 모두 넘기던 기존 호출이 깨진다.
    sp.add_argument("--issue", default=None, help="이슈 ID (ex: Issue12)")
    sp.add_argument("--topic", default=None,
                    help="이슈 없는 배분의 주제 (ex: '크로스 prj 시급도 조사'). --issue 와 둘 중 하나 필수(동시 지정 거부 — Issue874)")
    sp.add_argument("--parent-dispatch", default=None,
                    help="부모 배분 id(이 배분을 낳은 배분) — 생략 시 계보 자동 판정. "
                         "--parent 는 채용의 부모 봇이라 이름을 가른다 (prj3#Issue739 M1-2)")
    sp.add_argument("--hop-reason", default=None, choices=("hierarchy", "guard", "redispatch", "human"),
                    help="하위 배분의 홉 사유(payload.hop_reason) — 생략 시 판정 규칙: 같은 이슈의 취소된 선행 배분이 있으면 redispatch, "
                         "그 밖의 하위 배분은 hierarchy, root 는 필드 없음. guard·human 은 명시로만 (prj3#Issue1235)")
    sp.add_argument("--from-graph", action="store_true",
                    help="issue-map startable 을 입력으로 쓴 배분 — 착수 불가면 거부하고, 통과하면 payload 에 graph_source·graph_preds·"
                         "graph_edges(엣지 id `<선행>-><후행>`) 표지를 남긴다. --issue 전용, --deferred-until 과 불가 (prj3#Issue1236)")
    sp.add_argument("--role", required=True, help="워커 role (카탈로그 등재값 — HR 게이트가 검증)")
    sp.add_argument("--cwd", default=os.getcwd(), help="대상 프로젝트 루트(기본 현재 디렉토리)")
    sp.add_argument("--bot-id", default=None, help="워커 bot_id 지정(생략 시 자리 봇을 깨우거나 fbot-{role}-{issue} 자동). "
                    "그 prj 자리에 같은 직능 재직 봇이 있는데 미등록 id 면 거부 — --new-bot 명시 필요 (Issue1080)")
    sp.add_argument("--new-bot", action="store_true",
                    help="재직 자리 봇이 있어도 --bot-id 새 봇을 채용한다(자리당 재직 봇 하나 계약의 명시 예외 — Issue1080)")
    sp.add_argument("--deferred-until", default=None, metavar="JOB_ID",
                    help="미룬 배분 — 채용·기동 없이 deferred 로 적고, sweep 이 선행 배분 JOB_ID 의 done 을 보고 open 으로 당긴다 (Issue861)")
    sp.add_argument("--loan-key", default=None,
                    help="차용 일 키 — 차용 기록(loan --key)과 이 값으로 대조한다(topic 에 범위 지시를 자유롭게 붙인다). "
                         "생략 시 키가 배분 식별자(topic·issue)의 접두면 통과 (Issue933)")
    sp.add_argument("--breaker-ack", default=None, metavar="JOB_ID",
                    help="연속 실패 서킷브레이커 해제 증적 — 원인 조사가 끝난 done 배분 id. 셈에 든 실패 id 를 issue/topic/"
                         "parent_dispatch_id 로 참조하고 가장 오래된 실패보다 뒤에 만든 것이어야 통과 (prj3#Issue952)")
    sp.add_argument("--dry-run", action="store_true",
                    help="가드 + 배치 판정(자리 개체·직능·차용·채용 사다리)까지만 — 게이트 호출·채용·기록 없음 (Issue933)")
    sp.add_argument("--by", default=None,
                   help="배분자 bot_id (기본: 호출 세션의 결속 신원 — FBOT_ID·결속 슬롯, 신원이 없으면 전역 팀장핀봇). "
                        "봇 세션은 본인 신원만 지정할 수 있다(남의 이름 금지). 서킷브레이커 등 가드의 셈 주체이기도 하다 (Issue1177)")
    sp.add_argument("--requester-session", default=None,
                    help="워커 질문을 받을 사람 세션 id 를 명시 (생략 시 자동 판정 — Issue749 requester_of)")
    sp.add_argument("--request", default=None,
                    help="이 배분이 처리하는 인박스 요청 id(자기 앞 열린 요청) — sweep 이 배분을 닫으면 요청도 닫힌다. "
                         "지시 본문이 아니다 — 본문은 --note (prj3#Issue773·1178)")
    sp.add_argument("--note", default=None, metavar="TEXT",
                    help="워커에 넘길 지시 본문(범위·금지·검증 조항) — topic 은 요지만 두고 본문은 여기. 지시서로 상속돼 "
                         "워커 출근 컨텍스트에 그대로 실린다 (prj3#Issue1178)")
    sp.add_argument("--expect", action="append", default=None, metavar="PATH",
                    help="이 배분의 산출 경로(반복 가능, --cwd 기준) — sweep 은 전부 실재·배분 뒤 갱신일 때만 topic 배분을 "
                         "완료로 닫는다. 없으면 «완료 미확인» (prj3#Issue929)")
    sp.add_argument("--spawn", action="store_true",
                    help="next_step 이 fpm-do 면 이 호출에서 분리 실행까지 한다 — 별도 호출 불요 (prj3#Issue779_8)")
    sp.add_argument("--publish-approved-by", dest="publish_approved_by", default=None,
                    help="사람 세션이 publish-approve 로 남긴 승인 id — 기동 줄이 fpm-do --approve publish 를 싣는다 "
                         "(그 prj·1회·24시간, prj3#Issue1043)")
    sp.add_argument("--model", default=None,
                    help="이번 배분만 몸체 모델을 바꾼다 — 별칭(haiku·sonnet·opus). 생략 시 직능 기본값"
                         "(data/model-tier.yml). fable 은 허용 목록 밖이면 거부 (prj3#Issue849)")
    sp.add_argument("--isolate", action="store_true",
                    help="이 배분을 격리 git worktree 에서 돌린다 — 기동 줄이 네이티브 격리(Agent isolation:'worktree' · "
                         "claude --worktree)를 싣는다. 결과 회수·승인/반려는 `isolation` 서브커맨드 (prj3#Issue1191)")
    sp.set_defaults(func=cmd_dispatch)

    sp = sub.add_parser("spawn", help="open 배분 몸체 기동 — 승격된 미룬 배분(spawn_pending)·몸체 없는 배분 (prj3#Issue904)")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--job-id", default=None, help="배분 job id 한 건 — 배치 판정(dispatch 와 같음)·기동")
    g.add_argument("--pending", action="store_true", help="spawn_pending 표지 행 전부 — tick worker 가 sweep 뒤에 돈다")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", "") or BOT_ID, help="기동 주체 bot_id(이벤트 기록용)")
    sp.add_argument("--dry-run", action="store_true", help="대상 조회까지만 — 채용·기동 없음")
    sp.set_defaults(func=cmd_spawn)

    sp = sub.add_parser("watch", help="진행 감시 — 적체 2종 → 재시도 → 에스컬레이션(mq alert)")
    sp.add_argument("--cwd", default=None, help="지정 시 미배분 startable 적체(A)도 판정")
    sp.add_argument("--wake", action="store_true", help="퇴근·부재 워커의 열린 배분을 다시 띄운다(상한 뒤 mq) — tick 무인 모드 (prj3#Issue1085)")
    sp.add_argument("--no-sweep", action="store_true", help="선행 sweep 생략 — 방금 sweep 을 돌린 호출자(tick)용 (prj3#Issue1085)")
    sp.set_defaults(func=cmd_watch)

    sp = sub.add_parser("session-end", help="워커 마지막 세션의 종료 사유(quota·api_error·interrupted·normal) 조회 — fpm-do 감시용 (Issue743)")
    sp.add_argument("--worker", required=True, help="워커 bot_id")
    sp.add_argument("--since", type=int, default=0, help="이 시각(epoch 초) 이후 세션만")
    sp.set_defaults(func=cmd_session_end)

    sp = sub.add_parser("worker-end", help="격리 배분 워커가 완료 마커 없이 끝났을 때 판정(running·waiting_answer·resuming·unfinished·other) — fpm-do 대기용 (prj3#Issue1279)")
    sp.add_argument("--worker", required=True, help="워커 bot_id")
    sp.add_argument("--since", type=int, default=0, help="이 시각(epoch 초) 이후 세션만")
    sp.add_argument("--job-id", default=None, help="배분 id(격리 이름 iso-<id> 에서 뗀 값) — 열린 요청·재기동 표지를 이 배분으로 좁힌다")
    sp.set_defaults(func=cmd_worker_end)

    sp = sub.add_parser("sweep", help="완료 감지 — 워커 퇴근+세션 done 배분을 done 처리 + 묶음 통지 1회")
    sp.add_argument("--dry-run", action="store_true", help="감지까지만 — 갱신·통지 없음")
    sp.set_defaults(func=cmd_sweep)

    sp = sub.add_parser("close", help="외부 증적으로 확정된 완료를 원장에 반영(prj3#Issue514 — sweep 이 못 닫는 건)")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--job-id", default=None, help="배분 job id 지정")
    g.add_argument("--issue", default=None, help="이슈 ID 로 지정")
    g.add_argument("--worker", default=None, help="워커 bot_id 로 지정")
    sp.add_argument("--evidence", required=True,
                    help="원장 밖 증적(필수) — 커밋 해시·리포트 경로·이슈 번호")
    sp.add_argument("--reason", default="", help="보충 설명(선택) — `--skip-isolation` 과 함께면 필수")
    sp.add_argument("--skip-isolation", action="store_true",
                    help="격리 배분(dispatch --isolate)을 isolation approve|reject 없이 닫는다 — `--reason` 필수. 결과를 이미 다른 경로로 반영한 경우만 (prj3#Issue1260)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", "human"), help="종결 주체(기본 $FBOT_ID)")
    sp.add_argument("--dry-run", action="store_true", help="대상 조회까지만 — 갱신 없음")
    sp.set_defaults(func=cmd_close)

    sp = sub.add_parser("cancel", help="배분 취소 — 무의미해진 배분을 사유와 함께 명시 종결(완료 아님)")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--job-id", default=None, help="배분 job id 지정")
    g.add_argument("--issue", default=None, help="이슈 ID 로 지정 (ex: Issue329 — 동일 이슈 전건)")
    sp.add_argument("--reason", required=True, help="취소 사유(필수) — 근거 없는 원장 정리 금지")
    sp.add_argument("--verdict", default="cancelled_obsolete", choices=CANCEL_VERDICTS,
                    help="판정 라벨(기본 cancelled_obsolete). gate_failed = 정상 게이트 차단 취소 (prj3#Issue952) · "
                         "cancelled_duplicate = 다른 몸체·배분과 겹친 중복 정리 (prj3#Issue997) — 둘 다 서킷브레이커가 세지 않는다")
    sp.add_argument("--reclaim", action="store_true",
                    help="회수 모드 — 이슈 완료면 done·미완료+워커 퇴근이면 blocked(worker_died) (prj3#Issue819, hub 원클릭은 기본)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", "human"), help="취소 주체 bot_id(기본 $FBOT_ID)")
    sp.add_argument("--dry-run", action="store_true", help="대상 조회까지만 — 갱신 없음")
    sp.set_defaults(func=cmd_cancel)

    sp = sub.add_parser("reopen", help="거짓 종결 복구 — done·reaped 로 잘못 닫힌 배분(·몸체 생존 확인된 reap 발 blocked(worker_died))을 open 으로 되돌린다 (Issue644·Issue693_1·prj3#Issue1169)")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--job-id", default=None, help="배분 job id 지정")
    g.add_argument("--issue", default=None, help="이슈 ID 로 지정 (동일 이슈 전건)")
    sp.add_argument("--reason", required=True, help="되살림 사유(필수) — 근거 없는 원장 되돌림 금지")
    sp.add_argument("--evidence", default=None,
                    help="커밋 해시 증적 — 있으면 cancelled 도 되살린다 (prj3#Issue819)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", "human"), help="되살림 주체 bot_id(기본 $FBOT_ID)")
    sp.add_argument("--dry-run", action="store_true", help="대상 조회까지만 — 갱신 없음")
    sp.set_defaults(func=cmd_reopen)

    sp = sub.add_parser("defer", help="명시 보류 — open·blocked(unconfirmed)·선행 대기(deferred_until_job) 배분을 수동 보류 deferred 로(WIP·정체 판정 제외, sweep 완료·자동 재개 아님) (Issue686·953·1055)")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--job-id", default=None, help="배분 job id 지정")
    g.add_argument("--issue", default=None, help="이슈 ID 로 지정 (동일 이슈의 open 배분 전건)")
    sp.add_argument("--reason", required=True, help="보류 사유(필수) — 근거 없는 원장 변경 금지")
    sp.add_argument("--until", type=int, default=None, help="재개 예정 시각(epoch 초, 기록만 — 자동 재개 없음)")
    sp.add_argument("--until-job", default=None,
                    help="선행 재걸기 — 대상의 deferred_until_job 을 이 job 으로 교체(수동 보류로 떨어진 행도 복구). 선행이 없거나 종결·자기 자신·순환이면 거부, 이 선행의 done 에 sweep 이 자동 재개 (prj3#Issue1386)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", "human"), help="보류 주체 bot_id(기본 $FBOT_ID)")
    sp.add_argument("--dry-run", action="store_true", help="대상 조회까지만 — 갱신 없음")
    sp.set_defaults(func=cmd_defer)

    sp = sub.add_parser("resume", help="보류 재개 — deferred 배분을 open 으로 되돌리고 워커 몸체를 다시 세운다(전역 동시 상한 판정) (Issue686·1400)")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--job-id", default=None, help="배분 job id 지정")
    g.add_argument("--issue", default=None, help="이슈 ID 로 지정 (동일 이슈의 deferred 배분 전건)")
    sp.add_argument("--reason", default="", help="재개 사유(선택)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", "human"), help="재개 주체 bot_id(기본 $FBOT_ID)")
    sp.add_argument("--no-spawn", dest="no_spawn", action="store_true",
                    help="원장만 open 으로 — 몸체 기동 생략(기본은 재개 = 재기동, 결과 resumed[].spawned) (prj3#Issue1400)")
    sp.add_argument("--dry-run", action="store_true", help="대상 조회까지만 — 갱신 없음")
    sp.set_defaults(func=cmd_resume)

    sp = sub.add_parser("solo", help="사람 승인 직접 수행 기록 — solo-approve 승인 id 필수 (prj3#Issue757 C)")
    sp.add_argument("--reason", required=True,
                    help="직접 수행 사유(필수·8자 이상) — 감사에서 읽히는 문장으로")
    sp.add_argument("--approved-by", dest="approved_by", default=None,
                    help="사람 세션이 solo-approve 로 남긴 승인 id (필수 — 그 봇 전용·1회·24시간)")
    sp.add_argument("--scope", default="", help="대상 요지(선택 — 어떤 작업을 직접 했는가)")
    sp.add_argument("--cwd", default=os.getcwd(), help="대상 프로젝트 루트(기본 현재 디렉토리)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", "") or BOT_ID,
                    help="우회 주체 bot_id(기본 $FBOT_ID)")
    sp.set_defaults(func=cmd_solo)

    sp = sub.add_parser("loan", help="차용 기록 — 총괄이 다른 팀 개체를 요청 팀장에게 잇는다 (prj3#Issue757 T13)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", ""), help="상비 총괄 bot_id(본인 세션)")
    sp.add_argument("--bot", required=True, help="빌려 줄 개체(다른 prj 의 비관리직)")
    sp.add_argument("--to", required=True, help="빌리는 팀장 bot_id")
    sp.add_argument("--consent", required=True, help="소유 팀장 동의 인박스 요청 id (accepted 응답)")
    sp.add_argument("--reason", required=True)
    sp.add_argument("--key", default="",
                    help="이 일 키에만 유효 — 배분 식별자(topic·issue)가 이 키로 시작하거나 dispatch --loan-key 가 같을 때 "
                         "(Issue933). 생략 시 만료까지 이 팀장의 배분 전부")
    sp.add_argument("--days", type=int, default=LOAN_DAYS_DEFAULT)
    sp.add_argument("--request", default=None, help="인력 요청 id — verdict=loan 으로 닫는다")
    sp.set_defaults(func=cmd_loan)

    sp = sub.add_parser("staff-create", help="생성 — 요청 prj 자리 추가 + HR 게이트 채용(parent=요청 팀장) (prj3#Issue757 T13)")
    sp.add_argument("--by", default=os.environ.get("FBOT_ID", ""))
    sp.add_argument("--prj", type=_prj_arg, required=True)
    sp.add_argument("--role", required=True)
    sp.add_argument("--to", required=True, help="요청 팀장 bot_id(채용 parent)")
    sp.add_argument("--dept", default="dev")
    sp.add_argument("--request", default=None, help="인력 요청 id — verdict=created 로 닫는다")
    sp.set_defaults(func=cmd_staff_create)

    sp = sub.add_parser("solo-approve", help="사람의 직접 수행 승인 기록 — 사람 세션 전용 (prj3#Issue757 C)")
    sp.add_argument("--bot", required=True, help="승인 대상 bot_id (그 봇만 쓸 수 있다)")
    sp.add_argument("--reason", required=True, help="승인 사유(필수·8자 이상)")
    sp.set_defaults(func=cmd_solo_approve)

    sp = sub.add_parser("publish-approve", help="공개 채널 게시 위임 승인 기록 — 사람 세션 전용 (prj3#Issue1043)")
    sp.add_argument("--prj", type=_prj_arg, required=True, help="게시를 맡길 prj 번호 (그 prj 배분만 소진할 수 있다)")
    sp.add_argument("--reason", required=True, help="승인 사유(필수·8자 이상)")
    sp.set_defaults(func=cmd_publish_approve)

    sp = sub.add_parser("publish-approval-verify", help="fpm-do 전용 — publish 승인 id 검증·사용 처리 (prj3#Issue1043)")
    sp.add_argument("approval_id")
    sp.set_defaults(func=cmd_publish_approval_verify)

    sp = sub.add_parser("isolation", help="격리 배분(dispatch --isolate) 결과 회수·승인/반려 — collect|show|approve|reject|purge (prj3#Issue1191·1221)")
    sp.add_argument("action", choices=["collect", "show", "approve", "reject", "purge"])
    sp.add_argument("--job-id", default=None, help="격리 배분 id (purge 외 필수)")
    sp.add_argument("--commit", action="store_true", help="approve — 반영한 경로만 커밋하고 merge_sha 를 돌려준다(기본: 커밋 안 함, Issue1221 ②)")
    sp.add_argument("--keep-days", type=int, default=7, help="reject — 반려 결과를 refs/fbot/rejected/<job> 에 보관할 일수(기본 7, Issue1221 ①)")
    sp.add_argument("--test-cmd", default=None, help="collect 때 격리 worktree 안에서 돌릴 테스트 명령(생략 시 not_run)")
    sp.add_argument("--worktree", default=None, help="격리 worktree 이름 또는 경로 — engine=agent(이름을 하네스가 `agent-<agentId>` 로 정함)는 collect 때 필수 (Issue1191 ⓑ)")
    sp.add_argument("--by", default=None, help="approve·reject 결정자(봇 id 또는 human) — 주면 record.authority 와 대조한다. human 건은 팀장·총괄 봇 불가 (D-R6) · 봇 몸체는 본인 id 필수")
    sp.set_defaults(func=cmd_isolation)

    sp = sub.add_parser("status", help="이번 달 배분 수·상한·활성 배분 목록 + 취소 집계(완료와 분리)")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("topic", help="배분 식별자(topic) 전문 조회 — 워커 프롬프트가 바이트 예산으로 잘렸을 때 (prj3#Issue786_1)")
    sp.add_argument("job_id", help="배분 id (fbotdisp-…)")
    sp.set_defaults(func=cmd_topic)

    sp = sub.add_parser("checkin-brief",
                        help="출근 훅 전용 — 잘린 배분 지시의 topic 전문·질문답 원문 절(없으면 빈 출력) (prj3#Issue931)")
    sp.add_argument("--bot-id", default=None, help="몸체 bot_id (생략 시 FBOT_ID)")
    sp.add_argument("--json", action="store_true", help="판정 결과(job_id·topic_cut·qa)까지 JSON 으로")
    sp.set_defaults(func=cmd_checkin_brief)

    sp = sub.add_parser("wake", help="기상 순찰 1회 호출 — sweep(dry-run)·status·inbox·pending·brief 를 읽기 전용 JSON 한 벌로 (prj3#Issue1150)")
    sp.add_argument("--bot", default=None, help="bot_id (생략 시 FBOT_ID) — inbox·brief 의 기준")
    sp.add_argument("--cwd", default=os.getcwd(), help="pending 대상 프로젝트 루트(기본 현재 디렉토리)")
    sp.set_defaults(func=cmd_wake)

    sp = sub.add_parser("brief", help="봇 기준 한 번에 30줄 — 나·내가 낸 배분·내게 온 배분·인박스·완료 감지 (prj3#Issue779_7)")
    sp.add_argument("--bot", default=None, help="bot_id (생략 시 FBOT_ID, 그것도 없으면 조직 요약)")
    sp.set_defaults(func=cmd_brief)

    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Reject as e:
        print(str(e), file=sys.stderr)
        return 1
    except FbotError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 2
    except sqlite3.Error as e:
        print(f"❌ DB 오류: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
