#!/usr/bin/env python3
# fbot-diff-authority.py — diff 리뷰 승인 권한(`authority`) 판정 (prj3#Issue1191 ②-선행 D-R6)
#
# ⚠️ 글로벌 SCAR — 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후).
# 🔒 집행: passive — fbot-lead.py `isolation` 서브커맨드가 부르는 라이브러리
# 📚 분류: 예방적 — 위험 대상(main·release/*·태그·deploy-*·H 분류)의 승인이 봇 전결로 새는 것을 막는다
#
# 값은 코드가 아니라 `data/aoa/diff-review-authority.yml` 에서만 읽는다 — 위험 대상 목록을 여기에 두지 않는다.
#   H 분류 목록은 `data/decision-authority.yml` 이 SSOT 라 복제하지 않고 읽는다.
#   파일 부재·키 부재·수치 불량은 fail-loud(PolicyError) — 기본값 폴백 금지. 단 호출 쪽(authority_for_record)은
#   정책을 못 읽으면 안전 쪽(human)으로 닫는다.
"""diff 리뷰 authority 정책 로드·판정."""
import fnmatch
import os
import re
import subprocess

import yaml

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA = os.path.join(os.path.dirname(os.path.dirname(_HERE)), "data")
POLICY_PATH = os.environ.get("FBOT_DIFF_AUTHORITY_POLICY") or os.path.join(_DATA, "aoa", "diff-review-authority.yml")
H_CATEGORIES_PATH = os.path.join(_DATA, "decision-authority.yml")
RANK = {"lead": 1, "chief": 2, "human": 3}
REASON_MAX = 100


class PolicyError(Exception):
    pass


def _need(d, key, typ, where):
    if not isinstance(d, dict) or key not in d:
        raise PolicyError(f"authority 정책 키 부재: {where}{key}")
    if not isinstance(d[key], typ) or isinstance(d[key], bool) != (typ is bool):
        raise PolicyError(f"authority 정책 형식 불량: {where}{key} ({typ.__name__} 필요)")
    return d[key]


def load_policy(path=None) -> dict:
    """정책 로드 + 검증. 부재·불량은 PolicyError(기본값 폴백 금지)."""
    path = path or POLICY_PATH
    try:
        with open(path, encoding="utf-8") as f:
            pol = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as e:
        raise PolicyError(f"authority 정책 로드 실패: {path}: {e}")
    h = _need(pol, "human", dict, "")
    for k in ("target_branches", "path_components"):
        v = _need(h, k, list, "human.")
        if not all(isinstance(x, str) and x for x in v):
            raise PolicyError(f"authority 정책 형식 불량: human.{k} 는 비지 않은 문자열 목록")
    _need(h, "tag", bool, "human.")
    _need(h, "h_class", bool, "human.")
    for k in ("chief_repos_over", "chief_returns_over"):
        if _need(pol, k, int, "") < 0:
            raise PolicyError(f"authority 정책 수치 불량(음수): {k}")
    a = _need(pol, "actors", dict, "")
    for k in ("human", "chief_prefix", "lead_prefix"):
        if not _need(a, k, str, "actors."):
            raise PolicyError(f"authority 정책 형식 불량: actors.{k} 가 비었다")
    return pol


def h_categories(path=None) -> list:
    """H 분류 목록 — data/decision-authority.yml `h_categories`(평탄 1줄 쉼표) 단일 지점."""
    path = path or H_CATEGORIES_PATH
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^h_categories:\s*(.+?)\s*$", line)
                if m:
                    return [x.strip() for x in m.group(1).split(",") if x.strip()]
    except OSError as e:
        raise PolicyError(f"H 분류 목록 로드 실패: {path}: {e}")
    raise PolicyError(f"H 분류 목록 키 부재: {path} h_categories")


def _reason(cause: str, result: str) -> str:
    s = f"{cause} → {result}"
    return s if len(s) <= REASON_MAX else s[:REASON_MAX - 1] + "…"


def judge(pol: dict, target_branch=None, paths=(), tag=False, h_classes=(), repos=1, returns=0) -> dict:
    """authority 판정 — human(위험 대상) > chief(여러 repo·반려 초과) > lead. 값은 pol 에서만 읽는다."""
    hp = pol["human"]
    classes = [c for c in (h_classes or ()) if c]
    if classes:
        unknown = [c for c in classes if c not in h_categories()]
        if unknown:
            raise PolicyError(f"정의되지 않은 H 분류: {', '.join(unknown)} (닫힌 집합 — decision-authority.yml)")
        if hp["h_class"]:
            return {"authority": "human", "h_class": classes[0],
                    "authority_reason": _reason(f"H 분류 {classes[0]} 포함", "사람 승인")}
    if target_branch and any(fnmatch.fnmatchcase(target_branch, g) for g in hp["target_branches"]):
        return {"authority": "human", "h_class": None,
                "authority_reason": _reason(f"병합 대상 {target_branch}", "사람 승인")}
    if tag and hp["tag"]:
        return {"authority": "human", "h_class": None, "authority_reason": _reason("태그 생성 포함", "사람 승인")}
    for p in paths or ():
        parts = [x for x in str(p).replace("\\", "/").split("/") if x]
        hit = next((c for c in parts for g in hp["path_components"] if fnmatch.fnmatchcase(c, g)), None)
        if hit:
            return {"authority": "human", "h_class": None,
                    "authority_reason": _reason(f"배포 경로 {hit} 변경", "사람 승인")}
    if repos > pol["chief_repos_over"]:
        return {"authority": "chief", "h_class": None, "authority_reason": _reason(f"{repos}개 repo 에 걸침", "총괄 전결")}
    if returns > pol["chief_returns_over"]:
        return {"authority": "chief", "h_class": None, "authority_reason": _reason(f"반려·재배분 {returns}회 초과", "총괄 전결")}
    return {"authority": "lead", "h_class": None, "authority_reason": _reason("위험 대상 없음 · H 분류 없음", "팀장 전결")}


def actor_rank(pol: dict, actor) -> int:
    """actor → 등급(human=3·chief=2·lead=1). 표에 없으면 0 — 어느 건도 승인 불가."""
    a = pol["actors"]
    actor = actor or ""
    if actor == a["human"]:
        return RANK["human"]
    if actor.startswith(a["chief_prefix"]):
        return RANK["chief"]
    if actor.startswith(a["lead_prefix"]):
        return RANK["lead"]
    return 0


def can_approve(pol: dict, actor, authority: str) -> bool:
    """호출자 권한 ≥ review.authority (계약 §3-11). human 건은 human 만."""
    return actor_rank(pol, actor) >= RANK[authority]


def _branch(repo: str):
    r = subprocess.run(["git", "-C", repo, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True)
    b = r.stdout.strip() if r.returncode == 0 else ""
    return None if b in ("", "HEAD") else b


def authority_for_record(pol, repo: str, record: dict, policy_error=None, **extra) -> dict:
    """격리 회수 record(+본 트리 브랜치)로 판정. 정책을 못 읽었으면(pol=None) 안전 쪽(human)으로 닫는다."""
    if pol is None:
        return {"authority": "human", "h_class": None,
                "authority_reason": _reason(f"정책 로드 실패({str(policy_error)[:40]})", "안전 쪽 사람 승인")}
    paths = [f["path"] for f in record.get("files", []) if isinstance(f, dict) and f.get("path")]
    return judge(pol, target_branch=_branch(repo), paths=paths, **extra)
