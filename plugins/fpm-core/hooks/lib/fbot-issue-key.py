#!/usr/bin/env python3
"""lib/fbot-issue-key.py — 핀봇 배분 원장의 이슈 키 표기 정규화 단일 지점 (prj3#Issue1204)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

같은 이슈가 `Issue1196`(팀장핀봇 dispatch) 과 `prj3#Issue1196`(fpm-do 사후 기록) 두 표기로 원장에 갈려, 배분 중복 판정·sweep 대조·
`close --issue`·cancel·defer·resume 이 표기별로 따로 놀았다(2026-10-27 실측 2회). 비교·기록 규칙을 **여기 한 곳**에 두고
fbot-state(dispatch-record 중복 판정)·fbot-lead(멱등·cancel·defer·resume·close·revive)가 이것만 부른다 — 호출부 인라인 정규화 금지.

판정 한 줄: **«prj 필드가 정본, 표기 접두(`prj3#`)는 필드 없는 구형 기록의 보조»** — 같은 prj 의 두 표기는 같은 키, 다른 prj 접두는 다른 키.

소비처는 importlib 로 싣는다(hooks 관행 — 하이픈 파일명):
    spec = importlib.util.spec_from_file_location("fbot_issue_key", os.path.join(HERE, "lib/fbot-issue-key.py"))
"""
import importlib.util
import os
import re

_HERE = os.path.dirname(os.path.abspath(__file__))
_sp = importlib.util.spec_from_file_location("fbot_prj", os.path.join(_HERE, "fbot-prj.py"))
_PRJ = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(_PRJ)

_BARE_ISSUE_RE = re.compile(r"^\d+(?:_\d+)*$")      # 맨 숫자 이슈 번호 — `727`·`7_2` (문장 전체가 번호일 때만)
# 이슈 식별자 «전체» 가 한 이슈 표기인 경우 — 접두(선택)·`Issue`/`Req`(선택)·번호. 주제 문장은 여기에 안 걸린다
_ISSUE_ONLY_RE = re.compile(rf"^(?:prj({_PRJ.PRJ_TOKEN})#)?(issue|req)?[_-]?(\d+(?:_\d+)*)$")


def norm_issue(text: str) -> str:
    """이슈 표기 정규화 — 중복 기록 판정에만 쓴다.

    같은 배분을 팀장핀봇은 ``Issue335`` 로, fpm-do 는 ``prj42#Issue335`` 로 부른다.
    문자열을 그대로 비교하면 같은 사건이 원장에 두 줄이 되어 "배분 2회" 라는 거짓말이 된다.
    """
    t = (text or "").strip().lower()
    if _BARE_ISSUE_RE.match(t):
        # prj3#Issue761 — `dispatch --issue 727`(맨 숫자)이 원장에 그대로 남았다. 여기서 `727` 과
        #   fpm-do 의 `prj3#Issue727` 을 다른 일로 보자 같은 일이 두 행(open·logged)이 됐다
        return "issue" + t
    m = re.findall(r"issue[_-]?(\d+(?:_\d+)*)", t)
    return "issue" + m[-1] if m else t


def canon_issue(text: str) -> str:
    """이슈 식별자 **기록 형식** 정규화 (prj3#Issue761) — 맨 숫자 `727` → `Issue` 접두. 나머지는 그대로.

    원장 `payload.issue` 는 조인 키다 — sweep 의 완료 대조(`issue_completed_in` 은 `Issue<N>:` 헤더를 찾는다)·
    이슈맵 오버레이·중복 판정이 모두 `Issue<N>` 형식을 전제한다. 맨 숫자로 적힌 배분은 어느 것에도 안 걸려
    영구 잔류했다. 쓰는 자리(`fbot-lead dispatch`)와 읽는 자리(sweep 대조)가 같은 함수를 쓴다."""
    t = (text or "").strip()
    return "Issue" + t if _BARE_ISSUE_RE.match(t) else t


def issue_prj(issue: str, prj=None):
    """이슈의 prj — **필드가 정본**, 표기 접두(`prj42#`)는 필드 없는 구형 기록의 보조."""
    n = _PRJ.try_prj(prj)
    if n is not None:
        return n
    m = re.findall(rf"prj({_PRJ.PRJ_TOKEN})#", (issue or "").lower())
    return _PRJ.norm_prj(m[-1]) if m else None


def same_issue(a: str, b: str, prj_a=None, prj_b=None) -> bool:
    """두 이슈 표기가 같은 이슈인가 — ``norm_issue`` + **prj 접두 충돌 검사** (prj3#Issue699_6).

    ``Issue335`` ↔ ``prj42#Issue335`` 는 같다(접두 생략 허용). 그러나 ``prj3#Issue335`` ↔
    ``prj42#Issue335`` 는 번호만 같은 **다른 이슈**다 — norm_issue 만 쓰면 이 둘이 합쳐진다.
    fbot-lead 는 prj 를 ``payload.prj`` 필드로 따로 적는다(`issue=Issue5, prj=42`) — 필드를 먼저 본다.
    """
    if norm_issue(a) != norm_issue(b):
        return False
    pa, pb = issue_prj(a, prj_a), issue_prj(b, prj_b)
    return not (pa is not None and pb is not None and pa != pb)


def row_matches(payload: dict, issue: str, prj=None) -> bool:
    """배분 행(payload)이 사용자가 `--issue` 로 지목한 이슈인가 — cancel·defer·resume·close·revive 의 대조 단일 지점.

    종전엔 `payload.issue == args.issue` 문자열 비교라 `close --issue prj3#Issue1196` 이 `Issue1196` 행을 못 잡았다.
    표기 접기는 **양쪽이 이슈 표기일 때만** 한다 — topic 배분(`ident_kind=topic`)·주제 문장의 `issue` 는 `norm_issue` 가 문장 끝
    번호를 이슈로 읽어 엉뚱한 행을 잡으므로, 그쪽은 종전대로 문자열 일치만 본다."""
    if not issue or not isinstance(payload, dict):
        return False
    row_issue = payload.get("issue") or ""
    if row_issue == issue:
        return True
    if payload.get("ident_kind") == "topic" or work_ident(row_issue) is None or work_ident(issue) is None:
        return False
    return same_issue(row_issue, issue, payload.get("prj"), prj)


def work_ident(issue: str, prj=None):
    """«같은 일» 키(fbot-lead `work_key`)용 이슈 식별 — `(유효 prj, 정규 식별자)`, 이슈 표기가 아니면(주제 문장) None.

    `Issue1198` 과 `prj3#Issue1198`(prj 필드 3)이 같은 키가 된다. 접두 prj 가 필드와 **다르면** 접두를 식별자에 남겨 다른 키로 둔다."""
    m = _ISSUE_ONLY_RE.match((issue or "").strip().lower())
    if not m:
        return None
    pfx, kind, num = m.group(1), m.group(2) or "issue", m.group(3)
    field = _PRJ.try_prj(prj)
    pfx_n = _PRJ.try_prj(pfx) if pfx else None
    if field is not None and pfx_n is not None and field != pfx_n:
        return (field, f"prj{pfx_n}#{kind}{num}")
    return (field if field is not None else pfx_n, f"{kind}{num}")
