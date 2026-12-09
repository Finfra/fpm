#!/usr/bin/env python3
"""질문에 맞는 모델 티어를 선택하는 Jev 어댑터.

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
설계 정본: ~/.claude/_doc_arch/selection-arch.md §Jev 실연동 · 정책: data/selection.yml · 테스트: hooks/test-selection.py

판정 순서: 호출자 override > 기본 설정값 산출 > mode/opt-out/엔드포인트/상태/키/쿨다운/예산 검사 > Jev 호출이다.
Jev 실패·낮은 confidence·무효 티어·shadow 는 기본 설정값으로 돌아간다.
Jev 채택값만 직능 또는 질문 범위로 clamp 하며, 모든 정상 반환은 원장에 최선 노력으로 기록한다.
"""

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, Optional, Tuple

import yaml


MODEL_ALIASES = ("haiku", "sonnet", "opus")
MODEL_ORDER = {name: index for index, name in enumerate(MODEL_ALIASES)}
DEFAULT_POLICY_PATH = "~/.claude/data/selection.yml"
DEFAULT_TIER_PATH = "~/.claude/data/model-tier.yml"
DEFAULT_REGISTRY_PATH = "~/_git/___common/data/aoa/registry.db"
DEFAULT_JEV_MODEL = "jev-latest"
DEFAULT_KEY_ENV = "TYPESAFE_API_KEY"
DEFAULT_TIMEOUT_MS = 8000
DEFAULT_MAX_STATE_CHARS = 4000
DEFAULT_DAILY_BUDGET = 2000000
DEFAULT_COOLDOWN_SEC = 300

_LEAD_MODULE = None
_LEAD_LOAD_ERROR = None

_SECRET_PATTERNS = (
    re.compile(r"(?:ghp_|gho_|github_pat_)[A-Za-z0-9_-]+"),
    re.compile(r"sk-ant-[A-Za-z0-9_-]+"),
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"xox[bp]-[A-Za-z0-9_-]+"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE),
)


def _expanded_env_path(name: str, default: str) -> str:
    """환경변수 우선순위에 따라 호출 시점 경로를 확장한다."""
    return os.path.expanduser(os.environ.get(name) or default)


def _policy_path() -> str:
    """현재 선택 정책 경로를 돌려준다."""
    return _expanded_env_path("SELECTION_POLICY", DEFAULT_POLICY_PATH)


def _tier_path() -> str:
    """현재 모델 티어 정책 경로를 돌려준다."""
    return _expanded_env_path("FBOT_MODEL_TIER", DEFAULT_TIER_PATH)


def _registry_path() -> str:
    """환경 우선순위에 따라 원장 경로를 해소한다."""
    explicit = os.environ.get("FBOT_REGISTRY_DB")
    if explicit:
        return os.path.expanduser(explicit)
    memory_dir = os.environ.get("AOA_MEMORY_DIR")
    if memory_dir:
        return os.path.join(os.path.expanduser(memory_dir), "registry.db")
    return os.path.expanduser(DEFAULT_REGISTRY_PATH)


def _load_yaml(path: str) -> Dict[str, Any]:
    """YAML 매핑을 읽고, 읽기나 형식 오류는 빈 매핑으로 낮춘다."""
    try:
        with open(path, encoding="utf-8") as handle:
            value = yaml.safe_load(handle)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _load_policy() -> Dict[str, Any]:
    """선택 정책을 매 호출마다 새로 읽는다."""
    return _load_yaml(_policy_path())


def _question_policy(policy: Dict[str, Any]) -> Dict[str, Any]:
    """질문 기본 정책을 안전한 매핑으로 돌려준다."""
    question = policy.get("question")
    return question if isinstance(question, dict) else {}


def _kind_policy(policy: Dict[str, Any]) -> Tuple[Dict[str, Any], str, list]:
    """model.weight 정책과 유효 mode·단계 목록을 fail-safe 방식으로 해소한다."""
    kinds = policy.get("kinds")
    kind = kinds.get("model.weight") if isinstance(kinds, dict) else None
    if not isinstance(kind, dict):
        return {}, "off", []
    levels = kind.get("levels")
    if not isinstance(levels, list) or not levels or not all(isinstance(item, dict) for item in levels):
        return kind, "off", []
    mode = kind.get("mode")
    if mode not in ("off", "shadow", "enforce"):
        mode = "off"
    return kind, mode, levels


def _load_lead_module():
    """fbot-lead 모듈을 실제 첫 사용 때 한 번만 적재한다."""
    global _LEAD_MODULE, _LEAD_LOAD_ERROR
    if _LEAD_MODULE is not None:
        return _LEAD_MODULE
    if _LEAD_LOAD_ERROR is not None:
        raise _LEAD_LOAD_ERROR

    here = os.path.dirname(os.path.realpath(__file__))
    path = os.path.join(os.path.dirname(here), "fbot-lead.py")
    try:
        spec = importlib.util.spec_from_file_location("_selection_fbot_lead", path)
        if spec is None or spec.loader is None:
            raise ImportError("fbot-lead.py 모듈 명세를 만들 수 없다")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LEAD_MODULE = module
        return module
    except Exception as exc:
        _LEAD_LOAD_ERROR = exc
        raise


def _model_for(role: Optional[str], override: Optional[str] = None) -> str:
    """정본 model_for를 현재 티어 정책 경로와 함께 호출한다."""
    module = _load_lead_module()
    module.MODEL_TIER_PATH = _tier_path()
    return module.model_for(role, override)


def _question_default(policy: Dict[str, Any]) -> str:
    """직능 없는 질문의 안전한 기본 모델을 구한다."""
    value = _question_policy(policy).get("default")
    if value in MODEL_ALIASES:
        return value
    try:
        value = _model_for(None)
        return value if value in MODEL_ALIASES else "sonnet"
    except Exception:
        return "sonnet"


def _static_model(policy: Dict[str, Any], role: Optional[str]) -> str:
    """직능 선언 또는 질문 정책에서 기본 설정값을 구한다."""
    if role:
        try:
            value = _model_for(role)
            if value in MODEL_ALIASES:
                return value
        except Exception:
            pass
    return _question_default(policy)


def _mask(value: Any, key: Optional[str] = None) -> str:
    """질문이나 직능 문자열에 든 알려진 비밀 형식을 가린다."""
    text = "" if value is None else str(value)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("***", text)
    if key and len(key) >= 8:
        text = text.replace(key, "***")
    return text


def _integer(value: Any, default: int, minimum: Optional[int] = None) -> int:
    """정책 정수를 안전하게 해석한다."""
    try:
        if isinstance(value, bool):
            raise ValueError
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        result = default
    if minimum is not None and result < minimum:
        return default
    return result


def _number(value: Any) -> Optional[float]:
    """유한한 JSON 숫자만 실수로 바꾼다."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _db_has_table(connection: sqlite3.Connection, table: str) -> bool:
    """원장에 요구한 테이블이 있는지 확인한다."""
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _connect_registry() -> Optional[sqlite3.Connection]:
    """기존 원장에만 연결해 빈 데이터베이스 생성을 막는다."""
    path = _registry_path()
    if not os.path.exists(path):
        return None
    try:
        return sqlite3.connect(path, timeout=5)
    except Exception:
        return None


def _today_token_key(now: int) -> str:
    """로컬 날짜 기준 토큰 누계 키를 만든다."""
    return "jev.tokens." + time.strftime("%Y%m%d", time.localtime(now))


def _read_state(now: int) -> Optional[Dict[str, Any]]:
    """쿨다운과 오늘 토큰 누계를 한 번에 읽고, 확인 불가면 None을 돌려준다."""
    connection = _connect_registry()
    if connection is None:
        return None
    try:
        token_key = _today_token_key(now)
        rows = connection.execute(
            "SELECT key, value, expires_at FROM kv "
            "WHERE ns=? AND key IN (?, ?)",
            ("selection", "jev.cooldown", token_key),
        ).fetchall()
        state: Dict[str, Any] = {"cooldown": None, "token_total": 0}
        for row_key, raw_value, expires_at in rows:
            if row_key == token_key:
                total = int(raw_value)
                if total < 0:
                    return None
                state["token_total"] = total
                continue
            if row_key != "jev.cooldown" or _integer(expires_at, 0) <= now:
                continue
            value = json.loads(raw_value)
            if not isinstance(value, dict):
                return None
            until = _integer(value.get("until"), 0)
            failure_class = value.get("class")
            if until > now and isinstance(failure_class, str) and failure_class:
                state["cooldown"] = {
                    "class": failure_class,
                    "until": until,
                    "key_fp": value.get("key_fp") if isinstance(value.get("key_fp"), str) else None,
                }
        return state
    except Exception:
        return None
    finally:
        connection.close()


def _add_tokens(amount: int, now: int) -> None:
    """오늘 입력 토큰을 즉시 트랜잭션으로 읽고 더한다."""
    if _ops_write_blocked():   # prj3#Issue1305 — 테스트 안전망: 운영 원장 무접촉
        return
    connection = _connect_registry()
    if connection is None:
        return
    try:
        if not _db_has_table(connection, "kv"):
            return
        key = _today_token_key(now)
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT value FROM kv WHERE ns=? AND key=?", ("selection", key)
        ).fetchone()
        current = _integer(row[0], 0, 0) if row else 0
        connection.execute(
            "INSERT OR REPLACE INTO kv(ns, key, value, expires_at, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("selection", key, str(current + max(amount, 0)), now + 3 * 86400, now, "selection"),
        )
        connection.commit()
    except Exception:
        try:
            connection.rollback()
        except Exception:
            pass
    finally:
        connection.close()


def _set_cooldown(
    policy: Dict[str, Any], failure_class: str, now: int, key_fp: Optional[str] = None,
    seconds: Optional[int] = None,
) -> None:
    """실패 분류에 맞는 Jev 쿨다운을 원장에 쓴다. seconds(서버 Retry-After)가 있으면 정책값 대신 그것을 쓴다."""
    if _ops_write_blocked():   # prj3#Issue1305 — 테스트 안전망: 운영 원장 무접촉
        return
    jev = policy.get("jev") if isinstance(policy.get("jev"), dict) else {}
    cooldowns = jev.get("cooldown_sec") if isinstance(jev.get("cooldown_sec"), dict) else {}
    if seconds is None:
        seconds = _integer(cooldowns.get(failure_class), DEFAULT_COOLDOWN_SEC, 0)
    until = now + seconds
    connection = _connect_registry()
    if connection is None:
        return
    try:
        if not _db_has_table(connection, "kv"):
            return
        cooldown = {"class": failure_class, "until": until}
        if key_fp:
            cooldown["key_fp"] = key_fp
        value = json.dumps(cooldown, ensure_ascii=False)
        connection.execute(
            "INSERT OR REPLACE INTO kv(ns, key, value, expires_at, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("selection", "jev.cooldown", value, until, now, "selection"),
        )
        connection.commit()
    except Exception:
        pass
    finally:
        connection.close()


def reset_cooldown() -> dict:
    """Jev 쿨다운을 최선 노력으로 삭제한다."""
    connection = _connect_registry()
    if connection is not None:
        try:
            if _db_has_table(connection, "kv"):
                connection.execute(
                    "DELETE FROM kv WHERE ns=? AND key=?", ("selection", "jev.cooldown")
                )
                connection.commit()
        except Exception:
            pass
        finally:
            connection.close()
    return {"ok": True}


def _resolve_key(policy: Dict[str, Any]) -> Optional[str]:
    """환경변수를 우선하고 정책 키 파일을 차선으로 Jev 키를 찾는다."""
    jev = policy.get("jev") if isinstance(policy.get("jev"), dict) else {}
    env_name = jev.get("key_env") if isinstance(jev.get("key_env"), str) else DEFAULT_KEY_ENV
    env_value = (os.environ.get(env_name) or "").strip()
    if env_value:
        return env_value
    key_file = jev.get("key_file")
    if not isinstance(key_file, str) or not key_file:
        return None
    try:
        with open(os.path.expanduser(key_file), encoding="utf-8") as handle:
            file_value = handle.read().strip()
        return file_value or None
    except Exception:
        return None


def _key_fingerprint(key: str) -> str:
    """쿨다운 비교용 키 지문을 만든다."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def _valid_endpoint(policy: Dict[str, Any]) -> Optional[str]:
    """HTTPS와 허용 호스트 조건을 만족하는 Jev 엔드포인트만 돌려준다."""
    jev = policy.get("jev") if isinstance(policy.get("jev"), dict) else {}
    endpoint = jev.get("endpoint") if isinstance(jev.get("endpoint"), str) else ""
    allowed_value = jev.get("allowed_hosts")
    if not (
        isinstance(allowed_value, list)
        and all(isinstance(item, str) and item for item in allowed_value)
    ):
        allowed_value = ["api.typesafe.ai"]
    try:
        parsed = urllib.parse.urlparse(endpoint)
        hostname = (parsed.hostname or "").lower()
    except Exception:
        return None
    allowed_hosts = {item.lower() for item in allowed_value}
    if parsed.scheme.lower() != "https" or not hostname or hostname not in allowed_hosts:
        return None
    if "@" in parsed.netloc:
        return None
    return endpoint


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """인증 헤더 유출을 막기 위해 HTTP 리다이렉트를 거부한다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """리다이렉트 요청을 만들지 않는다."""
        return None


def _default_transport(
    url: str, body: bytes, headers: Dict[str, str], timeout: float
) -> Tuple[int, bytes, Dict[str, str]]:
    """urllib로 Jev POST 요청을 보내고 HTTP 오류도 (상태, 본문, 응답 헤더)로 돌려준다 — 헤더는 Retry-After 용."""
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=timeout) as response:
            return int(response.getcode()), response.read(), dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read(), dict(exc.headers.items()) if exc.headers else {}


RETRY_AFTER_MAX = 86400


def _retry_after(headers: Any, now: int) -> Optional[int]:
    """Retry-After(초 또는 HTTP 날짜) → 초. 없거나 해석 불가면 None. 1초~하루로 자른다."""
    if not isinstance(headers, dict):
        return None
    raw = next((v for k, v in headers.items() if str(k).lower() == "retry-after"), None)
    if raw is None:
        return None
    raw = str(raw).strip()
    seconds: Optional[float]
    if raw.isdigit():
        seconds = float(raw)
    else:
        try:
            import email.utils
            seconds = email.utils.parsedate_to_datetime(raw).timestamp() - now
        except Exception:
            return None
    return int(min(max(seconds, 1), RETRY_AFTER_MAX))


def _exception_class(exc: BaseException) -> str:
    """전송 예외를 쿨다운 분류로 바꾼다."""
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout"
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return "timeout"
        return "network"
    if isinstance(exc, OSError):
        return "network"
    return "network"


def _status_class(status: int, body: bytes) -> Optional[str]:
    """비정상 HTTP 상태를 계약상 실패 분류로 바꾼다."""
    if status == 200:
        return None
    lowered = body.decode("utf-8", errors="replace").lower()
    if status == 402:
        return "quota"
    auth_quota = any(
        word in lowered
        for word in ("credit", "balance", "insufficient", "payment", "billing", "quota")
    )
    rate_quota = any(
        word in lowered for word in ("credit", "balance", "insufficient", "payment", "billing")
    )
    if status in (401, 403) and auth_quota:
        return "quota"
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "quota" if rate_quota else "rate"
    if status == 529 or 500 <= status <= 599:
        return "overload"
    if status == 422 or 400 <= status <= 499:
        return "request"
    return "bad_response"


def _parse_response(body: bytes, levels: list, configured_model: str) -> Optional[Dict[str, Any]]:
    """Jev 성공 본문을 엄격히 검증하고 판정 자료를 만든다."""
    try:
        decoded = json.loads(body.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(decoded, dict):
        return None
    answers = decoded.get("answers")
    weight = answers.get("weight") if isinstance(answers, dict) else None
    if not isinstance(weight, dict):
        return None
    probabilities = weight.get("probabilities")
    expected = {str(index) for index in range(len(levels))}
    if not isinstance(probabilities, dict) or set(probabilities.keys()) != expected:
        return None
    values = []
    for index in range(len(levels)):
        value = _number(probabilities.get(str(index)))
        if value is None or value < 0:
            return None
        values.append(value)
    if abs(sum(values) - 1.0) > 0.05 + 1e-12:
        return None
    confidence = _number(weight.get("confidence"))
    if confidence is None or not 0.0 <= confidence <= 1.0:
        return None
    level = max(range(len(values)), key=lambda index: (values[index], -index))
    ranked = sorted(values, reverse=True)
    tie = len(ranked) > 1 and ranked[0] - ranked[1] <= 1e-9
    usage = decoded.get("usage") if isinstance(decoded.get("usage"), dict) else {}
    input_tokens = _integer(usage.get("input_tokens"), 0, 0)
    response_model = decoded.get("model")
    if not isinstance(response_model, str) or not response_model:
        response_model = configured_model
    return {
        "level": level,
        "label": levels[level].get("label"),
        "p": values[level],
        "confidence": confidence,
        "model": response_model,
        "input_tokens": input_tokens,
        "tie": tie,
    }


def _candidate_min_p(kind: Dict[str, Any]) -> Optional[float]:
    """model.weight `candidate.min_p` — 후보 채택 규칙의 확률 하한(prj3#Issue1344). 미선언·형식 이상이면 None(기록 안 함)."""
    candidate = kind.get("candidate") if isinstance(kind, dict) else None
    if not isinstance(candidate, dict):
        return None
    value = _number(candidate.get("min_p"))
    return value if value is not None and 0.0 < value <= 1.0 else None


def _would_adopt(jev_result: Dict[str, Any], minimum_confidence: float, min_p: float) -> bool:
    """후보 규칙 — «confidence ≥ min_confidence 또는 최댓값 확률 p ≥ min_p» 이고 동률이 아니면 채택(prj3#Issue1344).
    confidence 는 3단계 score 에서 가운데(judge)가 구조적으로 유리한 «분포 집중도» 라 양 끝(execute·blueprint)을 버린다 —
    p 가 충분히 크면 confidence 가 낮아도 한 단계가 뚜렷하다는 뜻이다. 적용 전 shadow 로만 기록한다."""
    if jev_result.get("tie"):
        return False
    return bool(jev_result.get("confidence", 0.0) >= minimum_confidence or jev_result.get("p", 0.0) >= min_p)


def _clamp_model(
    tier: str, static: str, role: Optional[str], policy: Dict[str, Any]
) -> Tuple[str, bool]:
    """Jev 티어를 직능 또는 질문의 허용 범위 안으로 제한한다."""
    if role:
        tier_policy = _load_yaml(_tier_path())
        fbot = tier_policy.get("fbot") if isinstance(tier_policy.get("fbot"), dict) else {}
        floors = fbot.get("floors") if isinstance(fbot.get("floors"), dict) else {}
        ceilings = fbot.get("ceilings") if isinstance(fbot.get("ceilings"), dict) else {}
        floor = floors.get(role) if floors.get(role) in MODEL_ALIASES else "haiku"
        ceiling = ceilings.get(role) if ceilings.get(role) in MODEL_ALIASES else static
    else:
        question = _question_policy(policy)
        floor = question.get("floor") if question.get("floor") in MODEL_ALIASES else "haiku"
        ceiling = question.get("ceiling") if question.get("ceiling") in MODEL_ALIASES else "opus"

    floor_index = MODEL_ORDER[floor]
    ceiling_index = MODEL_ORDER[ceiling]
    selected_index = min(MODEL_ORDER[tier], ceiling_index)
    selected_index = max(floor_index, selected_index)
    if floor_index > ceiling_index:
        selected_index = ceiling_index
    result = MODEL_ALIASES[selected_index]
    return result, result != tier


_DIGEST_SALT: Optional[str] = None
DEFAULT_KEEP_DAYS = 90
PRUNE_EVERY = 200       # 기록 약 200회에 1번 보존 정리 — 스케줄러 없이 스스로 유지된다


def _digest_salt() -> str:
    """ctx_digest 소금 — 원장 kv 에 한 번 만들어 둔다. 짧은 질문을 사전 대입으로 역추적하지 못하게 한다(prj3#Issue863_2)."""
    global _DIGEST_SALT
    if _DIGEST_SALT:
        return _DIGEST_SALT
    salt = None
    connection = _connect_registry()
    if connection is not None:
        try:
            if _db_has_table(connection, "kv"):
                row = connection.execute("SELECT value FROM kv WHERE ns='selection' AND key='digest_salt'").fetchone()
                if row and row[0]:
                    salt = row[0]
                else:
                    salt = uuid.uuid4().hex
                    connection.execute(
                        "INSERT OR IGNORE INTO kv(ns, key, value, expires_at, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?)",
                        ("selection", "digest_salt", salt, None, int(time.time()), "selection"))
                    connection.commit()
                    row = connection.execute("SELECT value FROM kv WHERE ns='selection' AND key='digest_salt'").fetchone()
                    salt = row[0] if row and row[0] else salt
        except Exception:
            salt = None
        finally:
            connection.close()
    _DIGEST_SALT = salt
    return salt or "selection-v1"


def _digest(text: str) -> str:
    """입력 요약 해시 16자 — 같은 입력은 같은 값(비교용), 원문은 남기지 않는다."""
    return hashlib.sha256((_digest_salt() + "\0" + (text or "")).encode("utf-8")).hexdigest()[:16]


def prune(keep_days: Optional[int] = None) -> dict:
    """보존 정리(prj3#Issue863_2) — 보존 기간 밖 sel_event 를 월·kind 별 롤업(kv ns `selection-rollup`)으로 접고 지운다.

    롤업 값 {total, judge, reason, input_tokens} 는 누적 병합이라 재실행해도 합계가 바뀌지 않는다(지운 행만 더한다).
    keep_days 생략 시 정책 `record.keep_days`(기본 90)."""
    if keep_days is None:
        try:
            record = _load_policy().get("record") or {}
            keep_days = _integer(record.get("keep_days"), DEFAULT_KEEP_DAYS, 1)
        except Exception:
            keep_days = DEFAULT_KEEP_DAYS
    cutoff = int(time.time()) - int(keep_days) * 86400
    connection = _connect_registry()
    if connection is None or not _db_has_table(connection, "job") or not _db_has_table(connection, "kv"):
        if connection is not None:
            connection.close()
        return {"deleted": 0, "error": "registry_unavailable"}
    try:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute("SELECT id, payload, created_at FROM job WHERE kind='sel_event' AND created_at < ?",
                                  (cutoff,)).fetchall()
        buckets: Dict[str, Dict[str, Any]] = {}
        for _id, raw, created in rows:
            try:
                p = json.loads(raw)
            except Exception:
                p = {}
            key = "{}:{}".format(time.strftime("%Y-%m", time.localtime(created)), p.get("kind") or "model.weight")
            b = buckets.setdefault(key, {"total": 0, "judge": {}, "reason": {}, "input_tokens": 0})
            b["total"] += 1
            for field, value in (("judge", p.get("judge") or "static"), ("reason", p.get("reason") or "adopted")):
                b[field][value] = b[field].get(value, 0) + 1
            b["input_tokens"] += _integer(p.get("input_tokens"), 0, 0)
        now = int(time.time())
        for key, b in buckets.items():
            row = connection.execute("SELECT value FROM kv WHERE ns='selection-rollup' AND key=?", (key,)).fetchone()
            try:
                cur = json.loads(row[0]) if row else {}
            except Exception:
                cur = {}
            merged = {"total": _integer(cur.get("total"), 0, 0) + b["total"],
                      "input_tokens": _integer(cur.get("input_tokens"), 0, 0) + b["input_tokens"]}
            for field in ("judge", "reason"):
                m = dict(cur.get(field) or {})
                for k, v in b[field].items():
                    m[k] = _integer(m.get(k), 0, 0) + v
                merged[field] = m
            connection.execute(
                "INSERT OR REPLACE INTO kv(ns, key, value, expires_at, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?)",
                ("selection-rollup", key, json.dumps(merged, ensure_ascii=False), None, now, "selection"))
        connection.execute("DELETE FROM job WHERE kind='sel_event' AND created_at < ?", (cutoff,))
        connection.commit()
        return {"deleted": len(rows), "rollup_keys": sorted(buckets), "keep_days": int(keep_days)}
    except Exception as exc:
        try:
            connection.rollback()
        except Exception:
            pass
        return {"deleted": 0, "error": type(exc).__name__}
    finally:
        connection.close()


def _labels_ver(kind_policy: Any) -> Optional[str]:
    """kind 정의 해시(prj3#Issue863_2) — 보기·설명·임계가 바뀌면 바뀐다. 다른 kind 의 변경에는 그대로다."""
    try:
        text = json.dumps(kind_policy, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _record_event(
    result: Dict[str, Any], mode: str, masked_question: str, masked_role: str, prj: Any,
    kind: str = "model.weight", labels_ver: Optional[str] = None, corr: Optional[str] = None,
) -> Optional[str]:
    """선택 결과를 질문 원문 없이 원장 job에 한 행 기록한다. 기록한 행 id 를 돌려준다(실패 None — 판정은 막지 않는다).

    owner 는 NULL 이고 owner_kind 는 fbot-state 유도식이 `none` 으로 채운다(prj3#Issue863_2 — 비봇 기록이 lock 으로 오표기되지 않게).
    봇 경로(배분)는 배분 원장 payload `sel_event` 가 이 id 를 가리킨다 — 기록은 한 벌, 연결은 키로."""
    if _ops_write_blocked():   # prj3#Issue1305 — 테스트 안전망: 운영 원장 무접촉
        return None
    connection = None
    try:
        jev = result.get("jev") if isinstance(result.get("jev"), dict) else {}
        source = result.get("source")
        judge = source if source in ("jev", "override", "caller") else "static"
        payload = {
            "kind": kind,
            "mode": mode,
            "judge": judge,
            "reason": result.get("reason", ""),
            "static": result.get("static"),
            "result": result.get("model"),
            "clamped": bool(result.get("clamped")),
            "jev_level": jev.get("level"),
            "jev_label": jev.get("label"),
            "jev_p": jev.get("p"),
            "jev_conf": jev.get("confidence"),
            "jev_model": jev.get("model"),
            "input_tokens": jev.get("input_tokens", 0),
            "ctx_digest": _digest(masked_question + "\0" + masked_role),
            "role": masked_role or None,
            "prj": prj,
            "labels_ver": labels_ver,
            "corr": corr,
        }
        if "would_adopt" in jev:          # prj3#Issue1344 — candidate 선언 때만 키가 생긴다(미선언 기록 무변화)
            payload["would_adopt"] = bool(jev["would_adopt"])
        connection = _connect_registry()
        if connection is None:
            return None
        if not _db_has_table(connection, "job"):
            return None
        now = int(time.time())
        event_id = "selev-{}-{}".format(now, uuid.uuid4().hex[:8])
        connection.execute(
            "INSERT INTO job(id, store, kind, status, payload, attempts, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                event_id,
                "selection",
                "sel_event",
                "done",
                json.dumps(payload, ensure_ascii=False),
                0,
                now,
            ),
        )
        connection.commit()
        if uuid.uuid4().int % PRUNE_EVERY == 0:      # 보존 정리 — 드물게, 기록 경로 안에서(실패해도 기록은 이미 끝났다)
            connection.close()
            connection = None
            prune()
        return event_id
    except Exception:
        return None
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def _result(model: str, source: str, mode: str, reason: str, static: str,
            clamped: bool = False, jev: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """공개 반환 형식을 한 곳에서 만든다."""
    return {
        "model": model,
        "source": source,
        "mode": mode,
        "reason": reason,
        "static": static,
        "clamped": clamped,
        "jev": jev,
    }


JEV_SWITCH_KEY = "jev.off"


def jev_switch() -> Dict[str, Any]:
    """Jev 전역 끄개 상태(prj3#Issue897) — {off, reason, since, until, by}. 원장 kv `selection`/`jev.off` 가 있으면 꺼진 것.
    원장을 못 읽으면 off=False 다(끄개는 사람이 명시로 켠 것만 — 읽기 실패로 꺼진 척하지 않는다. 원장 불가는 preflight 가 따로 막는다)."""
    connection = _connect_registry()
    if connection is None:
        return {"off": False}
    try:
        if not _db_has_table(connection, "kv"):
            return {"off": False}
        row = connection.execute("SELECT value FROM kv WHERE ns='selection' AND key=?", (JEV_SWITCH_KEY,)).fetchone()
        if not row:
            return {"off": False}
        try:
            value = json.loads(row[0])
        except Exception:
            value = {}
        return dict(value if isinstance(value, dict) else {}, off=True)
    except Exception:
        return {"off": False}
    finally:
        connection.close()


def jev_disable(reason: Optional[str] = None, until: Optional[str] = None, by: Optional[str] = None) -> Dict[str, Any]:
    """Jev 를 이 머신에서 끈다(재시작 없이 모든 경로 — `_jev_preflight` 가 본다). until 은 기록일 뿐 자동 해제가 아니다."""
    value = {"reason": reason or "", "since": int(time.time()), "until": until, "by": by or ""}
    connection = _connect_registry()
    if connection is None:
        raise RuntimeError("원장(registry.db)을 열 수 없다 — 끄개를 기록하지 못했다")
    try:
        connection.execute(
            "INSERT OR REPLACE INTO kv(ns, key, value, expires_at, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?)",
            ("selection", JEV_SWITCH_KEY, json.dumps(value, ensure_ascii=False), None, value["since"], by or "selection"))
        connection.commit()
    finally:
        connection.close()
    return dict(value, off=True)


def jev_enable(by: Optional[str] = None) -> Dict[str, Any]:
    """끄개를 지운다 — 이후 판정은 kind 별 mode·쿨다운·예산대로."""
    connection = _connect_registry()
    if connection is None:
        raise RuntimeError("원장(registry.db)을 열 수 없다 — 끄개를 지우지 못했다")
    try:
        connection.execute("DELETE FROM kv WHERE ns='selection' AND key=?", (JEV_SWITCH_KEY,))
        connection.commit()
    finally:
        connection.close()
    return {"off": False}


def _jev_preflight(policy: Dict[str, Any], prj: Any) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Jev 호출 전 점검 — 판정 단일 지점(prj3#Issue869 공용화). 순서: 전역 끄개(Issue897) → opt-out → 엔드포인트 → 원장 상태 → 키 → 쿨다운 → 예산.
    (실패 사유, None) 또는 (None, {endpoint, key, key_fp, now, jev})"""
    if jev_switch().get("off"):
        return "disabled", None
    optout = policy.get("optout_prj")
    if prj is not None and isinstance(optout, list) and any(str(prj) == str(item) for item in optout):
        return "optout", None
    endpoint = _valid_endpoint(policy)
    if endpoint is None:
        return "endpoint", None
    now = int(time.time())
    state_snapshot = _read_state(now)
    if state_snapshot is None:
        return "state_unavailable", None
    key = _resolve_key(policy)
    if not key:
        return "no_key", None
    key_fp = _key_fingerprint(key)
    cooldown = state_snapshot.get("cooldown")
    if isinstance(cooldown, dict):
        failure_class = cooldown.get("class")
        saved_key_fp = cooldown.get("key_fp")
        key_changed = (failure_class in ("auth", "quota") and isinstance(saved_key_fp, str)
                       and saved_key_fp and saved_key_fp != key_fp)
        if isinstance(failure_class, str) and failure_class and not key_changed:
            return "cooldown:" + failure_class, None
    jev_policy = policy.get("jev") if isinstance(policy.get("jev"), dict) else {}
    budget = _integer(jev_policy.get("daily_input_token_budget"), DEFAULT_DAILY_BUDGET, 0)
    if state_snapshot.get("token_total") >= budget:
        return "budget", None
    return None, {"endpoint": endpoint, "key": key, "key_fp": key_fp, "now": now, "jev": jev_policy}


VERSION_KEY = "jev.version"
VERSION_EVAL_DIR = "~/.claude/_doc_work/report_for_reuse/jev-version-eval"


def jev_version() -> Optional[Dict[str, Any]]:
    """마지막으로 관측한 Jev 응답 버전 — {version, since, prev}. 관측 전·원장 불가면 None (prj3#Issue1145)."""
    connection = _connect_registry()
    if connection is None:
        return None
    try:
        if not _db_has_table(connection, "kv"):
            return None
        row = connection.execute("SELECT value FROM kv WHERE ns=? AND key=?", ("selection", VERSION_KEY)).fetchone()
        value = json.loads(row[0]) if row else None
        return value if isinstance(value, dict) and value.get("version") else None
    except Exception:
        return None
    finally:
        connection.close()


def _isolated_registry() -> bool:
    """격리 원장(테스트·평가)인가 — 해소된 원장 경로가 운영 기본값과 **다를 때만** 참. 외부 부작용·shadow 가드의 단일 판정.

    prj3#Issue1253 — 종전엔 «env 가 있다» 만 봤다. 운영 `~/.zshenv` 가 AOA_MEMORY_DIR 를 기본 원장 폴더로 내보내므로
    그 env 를 받은 세션(tmux·봇 몸체)의 shadow 가 전부 isolation 으로 버려졌다(wake.need·obs.failure 90일 0건 실측).
    env 를 상속하지 않은 VSCode 세션의 같은 kind 만 기록돼 판정이 실행 환경에 따라 갈렸다."""
    if not (os.environ.get("FBOT_REGISTRY_DB") or os.environ.get("AOA_MEMORY_DIR")):
        return False
    try:
        return os.path.realpath(_registry_path()) != os.path.realpath(os.path.expanduser(DEFAULT_REGISTRY_PATH))
    except Exception:
        return True


def _offline() -> bool:
    """테스트 안전망 env `SELECTION_OFFLINE` 이 켜졌는가(prj3#Issue1305). 러너 `tdd/run.sh`·`hooks/hook-smoke.sh` 가 켠다.

    켜지면 ① 실 전송(transport 미주입) Jev 호출은 네트워크·쿨다운 없이 실패 `offline` ② 운영 원장 쓰기는 생략(`_ops_write_blocked`).
    격리 원장·주입 transport 를 쓰는 테스트는 종전 그대로다 — 막는 것은 «운영에 닿는 부작용» 뿐이다."""
    return os.environ.get("SELECTION_OFFLINE", "").strip().lower() in ("1", "on", "true", "yes")


def _ops_write_blocked() -> bool:
    """운영 원장에 쓰면 안 되는가 — 안전망이 켜졌고 원장이 격리가 아닐 때(prj3#Issue1305).
    러너가 `AOA_*`·`FBOT_*` 를 비워 원장이 운영 기본값으로 해소된 채 테스트 판정이 기록돼 14일 2,743행 중 884행을 오염시켰다."""
    return _offline() and not _isolated_registry()


def _version_cmds() -> Tuple[Optional[list], Optional[list]]:
    """(mq 등록 cmd, 재측정 cmd) — 명시 환경변수 > 운영 기본값. 격리 원장이면 명시 없는 쪽은 None."""
    root = os.path.expanduser("~/.claude")
    mq = os.environ.get("SELECTION_VERSION_MQ_CMD")
    ev = os.environ.get("SELECTION_VERSION_EVAL_CMD")
    if not mq and not _isolated_registry():
        mq = os.path.join(root, "mcp", "aoa-mq", "aoa-mq-enqueue.sh")
    if not ev and not _isolated_registry():
        return ([mq] if mq else None), [sys.executable, os.path.join(root, "sh", "selection-eval.py")]
    return ([mq] if mq else None), ([ev] if ev else None)


def _version_alert(prev: str, new: str) -> None:
    """버전이 바뀐 첫 관측 — 옛·새 버전 비교 재측정을 백그라운드로 띄우고 mq 로 알린다. 전부 최선 노력(판정은 막지 않는다)."""
    mq_cmd, eval_cmd = _version_cmds()
    out_path = None
    if eval_cmd:
        try:
            out_dir = os.path.expanduser(os.environ.get("SELECTION_VERSION_EVAL_DIR") or VERSION_EVAL_DIR)
            os.makedirs(out_dir, exist_ok=True)
            out_path = os.path.join(out_dir, "{}_{}_vs_{}.txt".format(time.strftime("%Y.%m.%d"), prev, new))
            sink = open(out_path, "w", encoding="utf-8")
            subprocess.Popen(eval_cmd + ["--compare", "{},{}".format(prev, new)], stdout=sink, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)
            sink.close()
        except Exception:
            out_path = None
    if mq_cmd:
        message = ("Jev 응답 버전이 {} → {} 로 바뀜(별칭 이동) — 판정 분포가 달라질 수 있다. "
                   "재측정: python3 ~/.claude/sh/selection-eval.py --compare {},{}{} · "
                   "나쁘면 data/selection.yml jev.model 을 {} 로 고정해 되돌린다 (prj3#Issue1145)").format(
            prev, new, prev, new, (" · 결과 파일 " + out_path) if out_path else "", prev)
        try:
            subprocess.run(mq_cmd + ["--message", message, "--alert", "--source", "selection", "--target", "prj3"],
                           capture_output=True, text=True, timeout=15)
        except Exception:
            pass


def _observe_version(response_body: bytes, now: int) -> None:
    """응답의 실제 모델 버전을 원장 kv 에 기록하고, 이전과 다르면 알린다. 비교·갱신은 한 트랜잭션이라 동시 호출 중 하나만 알린다."""
    if _ops_write_blocked():   # prj3#Issue1305 — 테스트 안전망: 운영 원장 무접촉
        return
    try:
        decoded = json.loads(response_body.decode("utf-8"))
        version = decoded.get("model") if isinstance(decoded, dict) else None
        if not isinstance(version, str) or not version:
            return
        connection = _connect_registry()
        if connection is None:
            return
        prev = None
        try:
            if not _db_has_table(connection, "kv"):
                return
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT value FROM kv WHERE ns=? AND key=?", ("selection", VERSION_KEY)).fetchone()
            old = json.loads(row[0]) if row else None
            prev = old.get("version") if isinstance(old, dict) else None
            if prev == version:
                connection.rollback()
                return
            value = json.dumps({"version": version, "since": now, "prev": prev}, ensure_ascii=False)
            connection.execute(
                "INSERT OR REPLACE INTO kv(ns, key, value, expires_at, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?)",
                ("selection", VERSION_KEY, value, now + 3650 * 86400, now, "selection"))
            connection.commit()
        except Exception:
            try:
                connection.rollback()
            except Exception:
                pass
            return
        finally:
            connection.close()
        if prev:
            _version_alert(prev, version)
    except Exception:
        return


def _jev_call(policy: Dict[str, Any], ctx: Dict[str, Any], request_data: Dict[str, Any],
              transport=None, extra_headers: Optional[Dict[str, str]] = None,
              no_cooldown: Tuple[str, ...] = ()) -> Tuple[Optional[str], Optional[bytes]]:
    """Jev POST — (실패 분류, None) 또는 (None, 응답 본문). 실패는 분류별 쿨다운을 건다(키 지문 포함).

    no_cooldown — 이 분류는 호출자 입력 문제라 전역 쿨다운을 걸지 않는다(ex) /jev-box 의 잘못된 이미지·모델 400 이 모든 Jev 경로를 멈추면 안 된다 — prj3#Issue1145)"""
    if transport is None and _offline():    # prj3#Issue1305 — 테스트 안전망: 실 전송 없음 · 쿨다운 없음(운영 Jev 를 멈추지 않는다)
        return "offline", None
    body = json.dumps(request_data, ensure_ascii=False).encode("utf-8")
    timeout_ms = _integer(ctx["jev"].get("timeout_ms"), DEFAULT_TIMEOUT_MS, 0)
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + ctx["key"],
               "User-Agent": "claude-selection/1.0", "Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    sender = transport or _default_transport
    try:
        response = sender(ctx["endpoint"], body, headers, timeout_ms / 1000.0)
        if not isinstance(response, tuple) or len(response) not in (2, 3):
            raise ValueError("transport 응답은 (status, body[, headers])여야 한다")
        status, response_body = response[0], response[1]
        response_headers = response[2] if len(response) == 3 else None
        if isinstance(status, bool) or not isinstance(status, int) or not isinstance(response_body, bytes):
            raise ValueError("transport 응답 형식이 잘못됐다")
    except (TimeoutError, socket.timeout, urllib.error.URLError, OSError) as exc:
        failure = _exception_class(exc)
        if failure not in no_cooldown:
            _set_cooldown(policy, failure, ctx["now"], ctx["key_fp"])
        return failure, None
    except Exception:
        if "bad_response" not in no_cooldown:
            _set_cooldown(policy, "bad_response", ctx["now"], ctx["key_fp"])
        return "bad_response", None
    failure = _status_class(status, response_body)
    if failure:
        if failure not in no_cooldown:
            _set_cooldown(policy, failure, ctx["now"], ctx["key_fp"], _retry_after(response_headers, ctx["now"]))
        return failure, None
    # 정책 모델(별칭)로 부른 호출만 관측한다 — Box·A/B 처럼 버전을 직접 지정한 호출은 별칭이 가리키는 버전의 증거가 아니다(가짜 변경 알림 방지)
    policy_model = ctx["jev"].get("model") if isinstance(ctx["jev"].get("model"), str) and ctx["jev"].get("model") else DEFAULT_JEV_MODEL
    if request_data.get("model") == policy_model:
        _observe_version(response_body, ctx["now"])
    return None, response_body


def need_verification(summary, kind=None, prj=None, transport=None) -> dict:
    """선택 검증이 필요한가 — Jev noul(prj3#Issue869). 필수 검증(📕·출고·2원 구조)은 이 판정의 대상이 아니다(호출자 규칙).
    반환 {need, source(jev|static), mode, reason, p, jev_model}. Jev 를 못 쓰면 need=True(보수적 — 검증을 빼지 않는다)"""
    policy = _load_policy()
    kinds = policy.get("kinds") if isinstance(policy.get("kinds"), dict) else {}
    vp = kinds.get("verify.need") if isinstance(kinds.get("verify.need"), dict) else {}
    mode = vp.get("mode") if vp.get("mode") in ("off", "shadow", "enforce") else "off"
    masked = _mask(summary)

    def finish(reason, need=True, p=None, jev_model=None, tokens=0):
        result = {"need": bool(need), "source": "jev" if reason == "" else "static", "mode": mode,
                  "reason": reason, "p": p, "jev_model": jev_model}
        rec = {"source": result["source"], "reason": reason, "static": "need", "model": "need" if need else "skip",
               "clamped": False, "jev": ({"level": None, "p": p, "confidence": None, "model": jev_model, "input_tokens": tokens}
                                         if p is not None else None)}
        result["event_id"] = _record_event(rec, mode, masked, str(kind or ""), prj, kind="verify.need",
                                           labels_ver=_labels_ver(vp))
        return result

    try:
        if mode == "off":
            return finish("mode_off")
        reason, ctx = _jev_preflight(policy, prj)
        if reason:
            return finish(reason)
        masked = _mask(summary, ctx["key"])
        max_chars = _integer(ctx["jev"].get("max_state_chars"), DEFAULT_MAX_STATE_CHARS, 0)
        model = ctx["jev"].get("model") if isinstance(ctx["jev"].get("model"), str) and ctx["jev"].get("model") else DEFAULT_JEV_MODEL
        request_data = {"state": {"summary": masked[:max_chars], "kind": str(kind or "")}, "model": model,
                        "questions": {"need": {"type": "noul", "instructions": vp.get("instructions", "")}}}
        failure, body = _jev_call(policy, ctx, request_data, transport)
        if failure:
            return finish(failure)
        try:
            decoded = json.loads(body.decode("utf-8"))
            p_yes = _number(((decoded.get("answers") or {}).get("need") or {}).get("noul"))
            tokens = _integer((decoded.get("usage") or {}).get("input_tokens"), 0, 0)
            jev_model = decoded.get("model") if isinstance(decoded.get("model"), str) else model
        except Exception:
            p_yes = None
        if p_yes is None or not (0.0 <= p_yes <= 1.0):
            _set_cooldown(policy, "bad_response", ctx["now"], ctx["key_fp"])
            return finish("bad_response")
        _add_tokens(tokens, ctx["now"])
        threshold = _number(vp.get("threshold"))
        threshold = 0.5 if threshold is None else threshold
        if mode == "shadow":
            return finish("shadow", need=True, p=p_yes, jev_model=jev_model, tokens=tokens)
        return finish("", need=p_yes >= threshold, p=p_yes, jev_model=jev_model, tokens=tokens)
    except Exception:
        return finish("internal")


# prj3#Issue1343 S3 — 호출자 힌트. state 에 실리는 것은 «키 이름이 정해진 열거값» 뿐이다(프로젝트 번호·원문 미전송).
#   task_kind 는 agent.situation ctx 의 `task` 와 같은 어휘 — 판단 폭을 가르는 힌트(읽기·검증·구현·기계 편집)
HINT_TASK_KINDS = ("verify", "read", "impl", "edit")


def _clean_hints(hints: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if isinstance(hints, dict) and hints.get("task_kind") in HINT_TASK_KINDS:
        out["task_kind"] = hints["task_kind"]
    return out


def select_model(question, role=None, override=None, prj=None, transport=None, corr=None, timeout_ms=None,
                 hints=None, force_mode=None) -> dict:
    """질문·직능·정책에 따라 안전한 모델 별칭을 선택한다. 반환에 기록 행 id(`event_id`)가 붙는다(prj3#Issue863_2).

    hints(prj3#Issue1343 S3) — 호출자 힌트 `{task_kind}` 를 state 에 싣는다(허용 값 밖은 버림).
    force_mode="shadow" — 정책 mode 가 off 가 아니면 이 호출만 shadow 로 돈다: Jev 는 부르고 기록(jev_conf)은 남기되 결과는 정적 값
    (S1 입력 확장 비교 — 같은 일을 다른 입력으로 판정해 corr 로 묶는 용도)."""
    policy: Dict[str, Any] = {}
    mode = "off"
    static = "sonnet"
    masked_question = ""
    masked_role = ""
    ver: Optional[str] = None

    def record(answer: Dict[str, Any]) -> Dict[str, Any]:
        answer["event_id"] = _record_event(answer, mode, masked_question, masked_role, prj,
                                           labels_ver=ver, corr=corr)
        return answer

    def internal() -> Dict[str, Any]:
        """예기치 못한 내부 오류를 질문 처리 가능한 정적 결과로 낮춘다."""
        fallback = static if static in MODEL_ALIASES else "sonnet"
        answer = _result(fallback, "static", mode, "internal", fallback)
        try:
            record(answer)
        except Exception:
            pass
        return answer

    try:
        masked_question = _mask(question)
        masked_role = _mask(role)
        policy = _load_policy()
        kind, mode, levels = _kind_policy(policy)
        if force_mode == "shadow" and mode != "off":
            mode = "shadow"
        ver = _labels_ver(kind)
    except Exception:
        return internal()

    if override:
        try:
            chosen = _model_for(role, override)
        except ValueError:
            raise
        except Exception:
            return internal()
        try:
            static = _static_model(policy, role)
            return record(_result(chosen, "override", mode, "", static))
        except Exception:
            return internal()

    try:
        static = _static_model(policy, role)

        def finish(reason: str, source: str = "static", model: Optional[str] = None,
                   clamped: bool = False,
                   jev_result: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            """결과를 만든 뒤 원장에 기록하고 돌려준다."""
            selected = model if model in MODEL_ALIASES else static
            return record(_result(selected, source, mode, reason, static, clamped, jev_result))

        if mode == "off":
            return finish("mode_off")

        reason, ctx = _jev_preflight(policy, prj)
        if reason:
            return finish(reason)
        if timeout_ms:      # 호출 자리별 제한 시간(prj3#Issue863_8 — Agent 스폰은 1.5초)
            ctx = dict(ctx, jev=dict(ctx["jev"], timeout_ms=timeout_ms))
        key, key_fp, now, jev_policy, endpoint = ctx["key"], ctx["key_fp"], ctx["now"], ctx["jev"], ctx["endpoint"]

        masked_question = _mask(question, key)
        masked_role = _mask(role, key)
        max_chars = _integer(jev_policy.get("max_state_chars"), DEFAULT_MAX_STATE_CHARS, 0)
        request_state = {"question": masked_question[:max_chars]}
        if role is not None:
            request_state["role"] = masked_role
        request_state.update(_clean_hints(hints))      # prj3#Issue1343 S3 — task_kind (열거값뿐)
        configured_model = jev_policy.get("model")
        if not isinstance(configured_model, str) or not configured_model:
            configured_model = DEFAULT_JEV_MODEL
        request_data = {
            "state": request_state,
            "model": configured_model,
            "questions": {
                "weight": {
                    "type": "score",
                    "instructions": kind.get("instructions", ""),
                    "criteria": [level.get("criteria", "") for level in levels],
                }
            },
        }
        failure, response_body = _jev_call(policy, ctx, request_data, transport)
        if failure:
            return finish(failure)

        jev_result = _parse_response(response_body, levels, configured_model)
        if jev_result is None:
            _set_cooldown(policy, "bad_response", now, key_fp)
            return finish("bad_response")

        _add_tokens(jev_result["input_tokens"], now)
        minimum_confidence = _number(kind.get("min_confidence"))
        if minimum_confidence is None:
            minimum_confidence = 0.5
        candidate_min_p = _candidate_min_p(kind)
        if candidate_min_p is not None:   # prj3#Issue1344 — «채택했을 값» 은 기록만(적용은 아래 min_confidence 그대로)
            jev_result["would_adopt"] = _would_adopt(jev_result, minimum_confidence, candidate_min_p)
        if jev_result.get("tie"):
            return finish("tie", jev_result=jev_result)

        if jev_result["confidence"] < minimum_confidence:
            return finish("low_confidence", jev_result=jev_result)

        level = jev_result["level"]
        tier = levels[level].get("tier")
        if tier not in MODEL_ALIASES:
            return finish("invalid_tier", jev_result=jev_result)

        if mode == "shadow":
            return finish("shadow", jev_result=jev_result)

        chosen, clamped = _clamp_model(tier, static, role, policy)
        return finish("", source="jev", model=chosen, clamped=clamped, jev_result=jev_result)
    except Exception:
        return internal()


# ── 소비자 절 (prj3#Issue864) ────────────────────────────────────────────────────────────────────────────
#   외부 소비자(OpenClaw 플러그인 등)의 정책 값은 `consumers.<name>` 한 곳이다 — mode(기본 off)·channels·timeout_ms·ceiling·floor·prj.
#   소비자는 판정 로직을 복제하지 않고 `model --consumer` 로 이 판정을 부른다. 절이 없거나 못 읽으면 꺼진 것으로 본다(fail-safe).
def _consumer_section(name: str) -> Optional[Dict[str, Any]]:
    """policy `consumers.<name>` 원본 — 없거나 못 읽으면 None."""
    try:
        section = (_load_policy().get("consumers") or {}).get(name)
    except Exception:
        return None
    return section if isinstance(section, dict) else None


def consumer_policy(name: str) -> Dict[str, Any]:
    """소비자 정책 — 부재·형식 이상은 mode off · 채널 없음."""
    section = _consumer_section(name) or {}
    mode = section.get("mode")
    channels = section.get("channels")
    ceiling = section.get("ceiling") if section.get("ceiling") in MODEL_ALIASES else "sonnet"
    floor = section.get("floor") if section.get("floor") in MODEL_ALIASES else "haiku"
    return {
        "name": name,
        "mode": mode if mode in ("shadow", "enforce") else "off",
        "channels": [str(c) for c in channels] if isinstance(channels, list) else [],
        "timeout_ms": _integer(section.get("timeout_ms"), 1500, 1),
        "ceiling": ceiling,
        "floor": floor,
        "prj": section.get("prj") if isinstance(section.get("prj"), int) else None,
    }


def consumer_model(name: str, question: str, prj: Optional[int] = None, transport=None, corr: Optional[str] = None) -> dict:
    """소비자용 모델 판정 — select_model 을 소비자 timeout 으로 부르고 [floor, ceiling] 로 clamp 한다.
    applied = Jev 판정이 실제 채택됐는가(실패·소진·low_confidence·shadow 는 false — 소비자는 override 하지 않는다)."""
    if _consumer_section(name) is None:
        return {"consumer": name, "applied": False, "reason": "no_consumer", "model": None, "clamped": False}
    cp = consumer_policy(name)
    result = select_model(question, prj=prj if prj is not None else cp["prj"], transport=transport,
                          corr=corr, timeout_ms=cp["timeout_ms"])
    applied = result.get("source") == "jev" and not result.get("reason")
    model = result.get("model") if result.get("model") in MODEL_ALIASES else None
    clamped = False
    if applied and model:
        bounded = min(max(MODEL_ORDER[model], MODEL_ORDER[cp["floor"]]), MODEL_ORDER[cp["ceiling"]])
        clamped = bounded != MODEL_ORDER[model]
        model = MODEL_ALIASES[bounded]
    return {"consumer": name, "applied": applied, "reason": result.get("reason") or ("" if applied else result.get("source")),
            "model": model, "clamped": clamped, "judged": result.get("model"), "source": result.get("source"),
            "event_id": result.get("event_id"), "jev": result.get("jev")}


# ── 범용 판정 진입점 (prj3#Issue863_10) · 정적 판정기 (863_1) · 집계 (863_2) ────────────────────────────
#   kind 는 data/selection.yml `kinds.<kind>` 에 선언한다 — primitive(choice·noul·score) · instructions(영어 지시문) ·
#   options(choice 보기 → 설명) · levels(score 단계) · threshold(noul) · min_confidence · default · mode · max_state_chars · timeout_ms.
#   판정은 «Jev 가 되면 Jev, 안 되면 호출자 판정(static) → kind default» 다. 어떤 실패도 호출자를 막지 않는다.
PRIMITIVES = ("choice", "noul", "score")
MODES = ("off", "shadow", "enforce")
_ORG_MODULE = None


def _mode(kdef: Dict[str, Any]) -> str:
    """kind mode — YAML 1.1 은 맨 `off` 를 False 로 읽는다. 그 밖의 무효값도 off(fail-safe)."""
    value = kdef.get("mode")
    if value is False:
        return "off"
    return value if value in MODES else "off"


def _kind_def(policy: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """정책의 kind 정의 — 없거나 primitive 가 무효면 KeyError(호출자 입력 오류 — CLI rc 2)."""
    kinds = policy.get("kinds") if isinstance(policy.get("kinds"), dict) else {}
    kdef = kinds.get(kind)
    if not isinstance(kdef, dict) or kdef.get("primitive") not in PRIMITIVES:
        raise KeyError(kind)
    return kdef


def _yes_no(value: Any) -> Optional[str]:
    """noul 라벨 정규화 — YAML 의 맨 no 는 False 로 읽힌다."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return value if value in ("yes", "no") else None


def _kind_options(kdef: Dict[str, Any], options: Any = None) -> Dict[str, str]:
    """choice 보기 → 설명. 호출자 options(list·dict)가 정책 보기를 대신한다(동적 후보 — 직능·도메인)."""
    src = options if options is not None else kdef.get("options")
    if isinstance(src, dict):
        return {str(k): str(v or k) for k, v in src.items()}
    if isinstance(src, (list, tuple)):
        return {str(k): str(k) for k in src}
    return {}


def _kind_labels(kdef: Dict[str, Any], options: Any = None) -> list:
    primitive = kdef.get("primitive")
    if primitive == "noul":
        return ["yes", "no"]
    if primitive == "score":
        levels = kdef.get("levels") if isinstance(kdef.get("levels"), list) else []
        return [str(level.get("label")) for level in levels if isinstance(level, dict) and level.get("label")]
    return list(_kind_options(kdef, options).keys())


def _kind_default(kdef: Dict[str, Any], labels: list) -> Optional[str]:
    raw = kdef.get("default")
    if kdef.get("primitive") == "noul":
        return _yes_no(raw) or "no"
    if raw is not None and (str(raw) in labels or not labels):
        return str(raw)
    if raw is not None and kdef.get("primitive") == "choice" and kdef.get("options") is None:
        return str(raw)     # 동적 보기 kind — default 는 보기 밖 값(ex) none)일 수 있다
    return labels[0] if labels else None


def _parse_judge(body: bytes, kdef: Dict[str, Any], labels: list) -> Optional[Dict[str, Any]]:
    """Jev 응답 answers.q → {label, p, confidence, tie, model, input_tokens}. 형식 이상은 None."""
    try:
        decoded = json.loads(body.decode("utf-8"))
        answer = decoded["answers"]["q"]
        if not isinstance(answer, dict):
            return None
    except Exception:
        return None
    confidence = answer.get("confidence")
    if confidence is not None:
        confidence = _number(confidence)
        if confidence is None or not 0.0 <= confidence <= 1.0:
            return None
    primitive = kdef.get("primitive")
    tie = False
    if primitive == "noul":
        p = _number(answer.get("noul"))
        if p is None or not 0.0 <= p <= 1.0:
            return None
        threshold = _number(kdef.get("threshold"))
        threshold = 0.5 if threshold is None else threshold
        label = "yes" if p >= threshold else "no"
        if confidence is None:
            confidence = max(p, 1.0 - p)
    else:
        probs = answer.get("probabilities")
        if not isinstance(probs, dict) or not probs:
            return None
        keys = [str(i) for i in range(len(labels))] if primitive == "score" else labels
        values = {}
        for key, raw in probs.items():
            if str(key) not in keys:
                return None
            value = _number(raw)
            if value is None or value < 0:
                return None
            values[str(key)] = value
        if abs(sum(values.values()) - 1.0) > 0.05 + 1e-12:
            return None
        ranked = sorted(values.values(), reverse=True)
        tie = len(ranked) > 1 and ranked[0] - ranked[1] <= 1e-9
        if primitive == "score":
            index = max(range(len(labels)), key=lambda i: (values.get(str(i), 0.0), -i))
            label, p = labels[index], values.get(str(index), 0.0)
        else:
            label = answer.get("choice")
            if label not in labels:
                return None
            p = values.get(label)
        if confidence is None:
            confidence = p
    usage = decoded.get("usage") if isinstance(decoded.get("usage"), dict) else {}
    model = decoded.get("model") if isinstance(decoded.get("model"), str) and decoded.get("model") else None
    return {"label": label, "p": p, "confidence": confidence, "tie": tie, "model": model,
            "input_tokens": _integer(usage.get("input_tokens"), 0, 0)}


def judge(kind, text, context=None, prj=None, static=None, options=None, corr=None, transport=None, image=None) -> dict:
    """범용 판정(prj3#Issue863_10) — kind 선언대로 Jev 에 묻고 라벨을 돌려준다.

    반환 {kind, label, p, confidence, source(jev|static), mode, reason, jev, event_id}. `label` 이 **적용값**이다 —
    enforce 에서 Jev 가 채택되면 Jev 라벨, 그 밖(off·shadow·실패·저신뢰·동률)은 호출자 판정(static) → kind default.
    정의 없는 kind 만 KeyError — 그 밖의 어떤 실패도 예외를 내지 않는다.

    image — kind 가 `image: true` 로 선언된 경우의 이미지 경로(Jev 1.14 이상 · prj3#Issue1145). 전처리는 hooks/lib/jev-image.py 한 곳.
    ⚠️ 이미지는 비밀 패턴을 가릴 수 없다 — 호출자가 보내도 되는 이미지인지 책임진다(비밀 경로는 refuse_reason 이 최소한으로 막는다)."""
    policy = _load_policy()
    kdef = _kind_def(policy, kind)
    mode = _mode(kdef)
    labels = _kind_labels(kdef, options)
    if kdef.get("primitive") == "noul":
        static = _yes_no(static)
    elif static is not None:
        static = str(static) if str(static) in labels else None
    fallback = static if static is not None else _kind_default(kdef, labels)
    ver = _labels_ver(kdef)
    masked = _mask(text)

    def finish(reason, jev=None, adopted=False):
        label = jev["label"] if adopted else fallback
        result = {"kind": kind, "label": label, "p": (jev or {}).get("p") if adopted else None,
                  "confidence": (jev or {}).get("confidence") if adopted else None,
                  "source": "jev" if adopted else "static", "mode": mode, "reason": reason, "jev": jev}
        rec = {"source": result["source"], "reason": reason, "static": static, "model": label, "clamped": False,
               "jev": jev}
        result["event_id"] = _record_event(rec, mode, masked, "", prj, kind=kind, labels_ver=ver, corr=corr)
        return result

    try:
        if mode == "off":
            return finish("mode_off")
        if not str(text or "").strip():
            return finish("no_text")
        if kdef.get("primitive") == "choice" and len(labels) < 2:
            return finish("no_options")
        image_png = None
        if kdef.get("image"):
            if not image:
                return finish("no_image")
            imglib = _image_module()
            denied = imglib.refuse_reason(image)
            if denied:
                return finish(denied)
            try:
                image_png = imglib.prepare(image)[0]
            except (OSError, ValueError, SystemExit):
                return finish("bad_image")
        reason, ctx = _jev_preflight(policy, prj)
        if reason:
            return finish(reason)
        masked = _mask(text, ctx["key"])
        jev_policy = dict(ctx["jev"])
        if kdef.get("timeout_ms") is not None:
            jev_policy["timeout_ms"] = kdef.get("timeout_ms")
        ctx = dict(ctx, jev=jev_policy)
        limit = _integer(kdef.get("max_state_chars"), _integer(jev_policy.get("max_state_chars"), DEFAULT_MAX_STATE_CHARS, 0), 0)
        state = {"text": masked[:limit]}
        if context:
            state["context"] = _mask(context, ctx["key"])[:limit]
        question = {"type": kdef["primitive"], "instructions": str(kdef.get("instructions") or "")}
        if kdef["primitive"] == "choice":
            question["criteria"] = _kind_options(kdef, options)
        elif kdef["primitive"] == "score":
            question["criteria"] = [str(level.get("criteria") or level.get("label")) for level in kdef.get("levels") or []]
        model = jev_policy.get("model") if isinstance(jev_policy.get("model"), str) and jev_policy.get("model") else DEFAULT_JEV_MODEL
        request = {"state": state, "model": model, "questions": {"q": question}}
        extra_headers, no_cooldown = None, ()
        if image_png is not None:
            imglib = _image_module()
            asset_id, assets = imglib.asset_request(image_png)
            state["image"] = asset_id
            request["assets"] = assets
            extra_headers = imglib.IMAGE_HEADER
            # 이미지·요청 형식 문제(400)가 텍스트 판정 전체를 멈추는 전역 쿨다운을 걸면 안 된다(/jev-box 사고와 같은 이유)
            no_cooldown = ("request", "bad_response")
        failure, body = _jev_call(policy, ctx, request, transport, extra_headers=extra_headers, no_cooldown=no_cooldown)
        if failure:
            return finish(failure)
        parsed = _parse_judge(body, kdef, labels)
        if parsed is None:
            if image_png is None:
                _set_cooldown(policy, "bad_response", ctx["now"], ctx["key_fp"])
            return finish("bad_response")
        parsed["model"] = parsed["model"] or model
        _add_tokens(parsed["input_tokens"], ctx["now"])
        if parsed["tie"]:
            return finish("tie", parsed)
        minimum = _number(kdef.get("min_confidence"))
        minimum = 0.5 if minimum is None else minimum
        if parsed["confidence"] < minimum:
            return finish("low_confidence", parsed)
        if mode == "shadow":
            return finish("shadow", parsed)
        return finish("", parsed, adopted=True)
    except Exception:
        return finish("internal")


_IMAGE_MODULE = None


def _image_module():
    """이미지 전처리 공용 모듈(hooks/lib/jev-image.py) — 필요할 때만 읽는다(Pillow 는 이미지 kind 에서만 필요)."""
    global _IMAGE_MODULE
    if _IMAGE_MODULE is None:
        spec = importlib.util.spec_from_file_location("_selection_jev_image", os.path.join(os.path.dirname(os.path.realpath(__file__)), "jev-image.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _IMAGE_MODULE = module
    return _IMAGE_MODULE


def _load_org_module():
    """fbot-org 카탈로그 해석(checker·engine)을 그대로 쓴다 — 카탈로그 판정 단일 지점."""
    global _ORG_MODULE
    if _ORG_MODULE is None:
        here = os.path.dirname(os.path.realpath(__file__))
        spec = importlib.util.spec_from_file_location("_selection_fbot_org", os.path.join(os.path.dirname(here), "fbot-org.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _ORG_MODULE = module
    return _ORG_MODULE


def _rule_matches(when: Dict[str, Any], ctx: Dict[str, Any]) -> bool:
    """static_rules 한 행 — 크기·파일 수는 호출자 코드가 잰 값을 ctx 로 받는다(Jev 가 재지 않는다)."""
    for key, want in (when or {}).items():
        if key == "min_bytes":
            if _integer(ctx.get("bytes"), 0, 0) < _integer(want, 0, 0):
                return False
        elif key == "min_files":
            if _integer(ctx.get("files"), 0, 0) < _integer(want, 0, 0):
                return False
        elif isinstance(want, bool):
            if bool(ctx.get(key)) != want:
                return False
        elif str(ctx.get(key)) != str(want):
            return False
    return True


def _select_checker(kind: str, kdef: Dict[str, Any], ctx: Dict[str, Any], prj, corr, transport) -> dict:
    """agent.checker — checked_by 선언(호출자 명시)이 이긴다. 없으면 카탈로그 checker=true 중 원 자리와 엔진이 겹치지 않는 후보."""
    mode = _mode(kdef)
    ver = _labels_ver(kdef)
    if ctx.get("checked_by"):
        label = str(ctx["checked_by"])
        rec = {"source": "caller", "reason": "", "static": label, "model": label, "clamped": False, "jev": None}
        event = _record_event(rec, mode, "", "", prj, kind=kind, labels_ver=ver, corr=corr)
        return {"kind": kind, "label": label, "source": "caller", "mode": mode, "reason": "", "candidates": [label],
                "jev": None, "event_id": event}
    origin = {str(e) for e in (ctx.get("origin_engines") or ["claude"])}
    try:
        org = _load_org_module()
        attrs = org.catalog_attrs()
        candidates = [role for role, a in attrs.items()
                      if (a.get("checker") or "").lower() == "true" and a.get("status") != "archived"
                      and not (org.role_engines(role) & origin)]
    except Exception:
        candidates = []
    static = candidates[0] if candidates else None
    options = {c: (attrs.get(c, {}).get("label") or c) for c in candidates} if candidates else []
    r = judge(kind, ctx.get("summary") or "", prj=prj, static=static, options=options, corr=corr, transport=transport)
    if not candidates:
        r["label"] = _kind_default(kdef, []) or "none"
    r["candidates"] = candidates
    return r


def select(kind, ctx=None, prj=None, corr=None, transport=None) -> dict:
    """정적 판정기 단일 지점(prj3#Issue863_1) — kind 별 정적 규칙으로 기본값을 내고, mode 가 켜졌고 요약이 있으면 judge 로 넘긴다.

    model.weight = select_model(직능·선언 티어·clamp) · agent.situation = 정책 static_rules(outer-agent §11 상황표) ·
    agent.checker = checked_by → 카탈로그. 반환은 judge 형식 + `route`(agent.situation 의 라벨 → 경로)."""
    ctx = ctx if isinstance(ctx, dict) else {}
    if kind == "model.weight":
        r = dict(select_model(ctx.get("question") or "", role=ctx.get("role"), override=ctx.get("override"),
                              prj=prj, transport=transport, corr=corr))
        r.update(kind=kind, label=r.get("model"))
        return r
    policy = _load_policy()
    kdef = _kind_def(policy, kind)
    if kind == "agent.checker":
        return _select_checker(kind, kdef, ctx, prj, corr, transport)
    static = None
    for row in kdef.get("static_rules") or []:
        if isinstance(row, dict) and _rule_matches(row.get("when") or {}, ctx):
            static = row.get("label")
            break
    r = judge(kind, ctx.get("summary") or "", prj=prj, static=static, corr=corr, transport=transport)
    routes = kdef.get("routes") if isinstance(kdef.get("routes"), dict) else {}
    r["route"] = routes.get(r["label"])
    vr = kdef.get("verify_routes") if isinstance(kdef.get("verify_routes"), dict) else None
    if kind == "agent.situation" and r.get("label") == "verify" and vr:   # Issue1347_5 — 검증 엔진: 읽기 검증 agy 기본 · 실행형 codex · 필수면 읽기 검증에 codex 교차
        engine = str((vr.get("kinds") or {}).get(str(ctx.get("verify_kind") or "")) or vr.get("default") or "")
        r["verify_engine"] = engine
        cross = str(vr.get("cross_check") or "")
        r["cross_check"] = cross if (cross and cross != engine and ctx.get("required") is True) else None
    return r


def check_policy(policy: Optional[Dict[str, Any]] = None) -> list:
    """정책 전 kind 형식 검사 — [(kind, 문제 문자열 또는 '')]. 문제가 하나라도 있으면 CLI check 가 rc 1."""
    policy = _load_policy() if policy is None else policy
    kinds = policy.get("kinds") if isinstance(policy.get("kinds"), dict) else {}
    out = []
    for kind, kdef in kinds.items():
        problems = []
        if not isinstance(kdef, dict):
            out.append((kind, "정의가 매핑이 아니다")); continue
        if kdef.get("mode") is not False and kdef.get("mode") not in MODES:
            problems.append(f"mode {kdef.get('mode')!r} 무효")
        primitive = kdef.get("primitive")
        if primitive not in PRIMITIVES:
            problems.append(f"primitive {primitive!r} 무효")
        if not str(kdef.get("instructions") or "").strip():
            problems.append("instructions 없음")
        labels = _kind_labels(kdef) if primitive in PRIMITIVES else []
        if primitive == "score" and len(labels) < 2:
            problems.append("levels 2개 미만")
        if primitive == "choice" and kdef.get("options") is not None and len(labels) < 2:
            problems.append("options 2개 미만")
        if primitive == "noul":
            threshold = _number(kdef.get("threshold"))
            if kdef.get("threshold") is not None and (threshold is None or not 0.0 <= threshold <= 1.0):
                problems.append("threshold 범위 밖")
            if kdef.get("default") is not None and _yes_no(kdef.get("default")) is None:
                problems.append("default 가 yes/no 가 아니다")
        elif kdef.get("default") is not None and labels and str(kdef.get("default")) not in labels:
            problems.append(f"default {kdef.get('default')!r} 가 보기 밖")
        confidence = kdef.get("min_confidence")
        if confidence is not None and (_number(confidence) is None or not 0.0 <= _number(confidence) <= 1.0):
            problems.append("min_confidence 범위 밖")
        for row in kdef.get("static_rules") or []:
            if not isinstance(row, dict) or (labels and str(row.get("label")) not in labels):
                problems.append(f"static_rules 라벨 {row!r} 가 보기 밖")
        routes = kdef.get("routes")
        if isinstance(routes, dict) and labels and set(map(str, routes)) - set(labels):
            problems.append(f"routes 라벨 {sorted(set(map(str, routes)) - set(labels))} 가 보기 밖")
        out.append((kind, "; ".join(problems)))
    return out


# ── 백그라운드 shadow 판정 (prj3#Issue863_11·863_17) ─────────────────────────────────────────────────
#   hook·Stop·배치 경로는 판정을 기다리지 않는다 — `spawn_shadow` 가 분리 프로세스로 `selection.py shadow` 를 띄우고 바로 돌아온다.
#   `shadow` 는 가드(꺼짐·격리·mode off)·캐시를 통과한 것만 judge 한다. 결과는 원장 기록뿐이다(호출자 동작 불변).
SHADOW_CACHE_TTL = 7 * 86400


def _shadow_guard(kind: str) -> Optional[str]:
    """건너뛸 사유 또는 None. 격리 원장인데 운영 정책이면 건너뛴다 — 원장만 갈아끼운 테스트가 실 Jev 를 부르는 누수 차단."""
    if os.environ.get("SELECTION_SHADOW", "").lower() in ("0", "off", "false", "no"):
        return "disabled"
    if _isolated_registry() and not os.environ.get("SELECTION_POLICY"):
        return "isolation"
    if _ops_write_blocked():            # prj3#Issue1305 — 테스트 안전망: 운영 원장에 남지 않을 shadow 는 부르지도 않는다
        return "offline"
    if jev_switch().get("off"):          # prj3#Issue897 — 끈 동안은 shadow 기록도 남기지 않는다
        return "jev_off"
    try:
        kdef = _kind_def(_load_policy(), kind)
    except KeyError:
        return "no_kind"
    except Exception:
        return "policy_unavailable"
    return "mode_off" if _mode(kdef) == "off" else None


def _cache_hit(key: str) -> bool:
    connection = _connect_registry()
    if connection is None:
        return False
    try:
        if not _db_has_table(connection, "kv"):
            return False
        row = connection.execute("SELECT expires_at FROM kv WHERE ns='selection-cache' AND key=?", (key,)).fetchone()
        return bool(row) and _integer(row[0], 0) > int(time.time())
    except Exception:
        return False
    finally:
        connection.close()


def _cache_put(key: str) -> None:
    if _ops_write_blocked():   # prj3#Issue1305 — 테스트 안전망: 운영 원장 무접촉
        return
    connection = _connect_registry()
    if connection is None:
        return
    try:
        if _db_has_table(connection, "kv"):
            now = int(time.time())
            connection.execute(
                "INSERT OR REPLACE INTO kv(ns, key, value, expires_at, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?)",
                ("selection-cache", key, "1", now + SHADOW_CACHE_TTL, now, "selection"))
            connection.commit()
    except Exception:
        pass
    finally:
        connection.close()


def shadow(kind, text, static=None, context=None, prj=None, cache_key=None, corr=None, transport=None) -> dict:
    """가드·캐시를 통과하면 judge 하고 결과를 돌려준다(기록이 목적). 건너뛰면 {"skipped": 사유}. 예외를 내지 않는다."""
    try:
        reason = _shadow_guard(kind)
        if reason:
            return {"skipped": reason}
        key = "{}:{}".format(kind, cache_key) if cache_key else None
        if key and _cache_hit(key):
            return {"skipped": "cached"}
        result = judge(kind, text, context=context, prj=prj, static=static, corr=corr, transport=transport)
        if key and result.get("reason") not in ("no_key", "state_unavailable", "internal") \
                and not str(result.get("reason") or "").startswith("cooldown"):
            _cache_put(key)
        return result
    except Exception as exc:
        return {"skipped": "internal:" + type(exc).__name__}


def spawn_shadow(kind, text, static=None, context=None, prj=None, cache_key=None, corr=None) -> bool:
    """분리 프로세스로 `selection.py shadow` 를 띄우고 바로 돌아온다(기다리지 않는다). 기동 실패는 False — 호출자를 막지 않는다.
    대역 `SELECTION_SPAWN_CMD`(테스트) — 지정하면 `python3 selection.py` 대신 그 실행 파일을 같은 인자로 부른다."""
    args = ["shadow", "--kind", str(kind), "--text", str(text or "")]
    for flag, value in (("--static", static), ("--context", context), ("--prj", prj),
                        ("--cache-key", cache_key), ("--corr", corr)):
        if value is not None and value != "":
            args += [flag, str(value)]
    custom = os.environ.get("SELECTION_SPAWN_CMD")
    cmd = [custom] + args if custom else [sys.executable, os.path.realpath(__file__)] + args
    try:
        import subprocess
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
        return True
    except Exception:
        return False


SHADOW_BATCH_MAX = 20


def shadow_batch(kind, items, static=None) -> dict:
    """배치 shadow(prj3#Issue863_17) — items [{text, cache_key?, static?}] 를 차례로 shadow 한다(최대 20건). 캐시가 반복을 막는다."""
    done = skipped = 0
    for item in (items or [])[:SHADOW_BATCH_MAX]:
        if not isinstance(item, dict) or not item.get("text"):
            continue
        r = shadow(kind, item["text"], static=item.get("static", static), cache_key=item.get("cache_key"))
        if r.get("skipped"):
            skipped += 1
        else:
            done += 1
    return {"judged": done, "skipped": skipped}


def spawn_shadow_batch(kind, items, static=None) -> bool:
    """배치를 임시 파일로 넘겨 분리 프로세스 1개로 shadow 한다 — 행마다 프로세스를 띄우지 않는다. 비었으면 띄우지 않는다."""
    items = [i for i in (items or []) if isinstance(i, dict) and i.get("text")][:SHADOW_BATCH_MAX]
    if not items:
        return False
    try:
        import tempfile
        fd, path = tempfile.mkstemp(prefix="selection-batch-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False)
    except Exception:
        return False
    args = ["shadow-batch", "--kind", str(kind), "--file", path] + (["--static", str(static)] if static is not None else [])
    custom = os.environ.get("SELECTION_SPAWN_CMD")
    cmd = [custom] + args if custom else [sys.executable, os.path.realpath(__file__)] + args
    try:
        import subprocess
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
        return True
    except Exception:
        return False


DEFAULT_REPEAT_MIN = 10


def quarantine(texts, days: Optional[int] = None, kind: Optional[str] = None, apply: bool = False) -> dict:
    """테스트 오염 행 격리(prj3#Issue1305) — 픽스처 원문과 같은 입력(ctx_digest)의 운영 행을 `store='selection-test'` 로 옮긴다.

    삭제하지 않는다(Issue863_2 선례 — 집계만 뺀다). 기본은 dry-run(`apply=False`). digest 는 원장 소금을 섞으므로 원문을
    이 모듈이 다시 해시해야 한다 — 기록식과 같다: `_digest(_mask(text) + "\0" + _mask(role))`(role 없는 판정은 빈 문자열).
    반환 {apply, total, matched: {원문: {kind: 건수}}} · 원장을 못 열면 error."""
    wanted = {_digest(_mask(t) + "\0"): t for t in texts}
    out: Dict[str, Any] = {"apply": bool(apply), "total": 0, "matched": {t: {} for t in texts}}
    connection = _connect_registry()
    if connection is None or not _db_has_table(connection, "job"):
        if connection is not None:
            connection.close()
        out["error"] = "registry_unavailable"
        return out
    try:
        since = int(time.time()) - int(days) * 86400 if days else 0
        ids = []
        for event_id, raw in connection.execute(
                "SELECT id, payload FROM job WHERE kind='sel_event' AND store='selection' AND created_at >= ?", (since,)):
            try:
                p = json.loads(raw)
            except Exception:
                continue
            text = wanted.get(str(p.get("ctx_digest")))
            k = p.get("kind") or "model.weight"
            if text is None or (kind and k != kind):
                continue
            ids.append(event_id)
            out["matched"][text][k] = out["matched"][text].get(k, 0) + 1
        out["total"] = len(ids)
        if apply and ids:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                connection.execute("UPDATE job SET store='selection-test' WHERE id IN ({})".format(",".join("?" * len(chunk))), chunk)
            connection.commit()
    finally:
        connection.close()
    return out


MODEL_RANK = {"haiku": 0, "sonnet": 1, "opus": 2}     # prj3#Issue1336 K7 — stats 방향 분해용 모델 서열


def _float_or(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _kind_min_confidence(kind: str) -> float:
    """kind 의 min_confidence(없으면 0.5 — 정책 기본) — stats 가 «신뢰도 이상 하향» 을 세는 기준."""
    try:
        kdef = (_load_policy().get("kinds") or {}).get(kind) or {}
        return _float_or(kdef.get("min_confidence"), 0.5)
    except Exception:
        return 0.5


STATS_SQL = ("SELECT id, payload, created_at FROM job WHERE kind='sel_event' AND store='selection' "
             "AND created_at >= :since ORDER BY created_at")


DEFAULT_SWEEP_THRESHOLDS = (0.3, 0.4, 0.5, 0.6)


def sweep(days: int = 30, thresholds=DEFAULT_SWEEP_THRESHOLDS, min_p: Optional[float] = None) -> dict:
    """model.weight 채택 임계 sweep(prj3#Issue1344) — 읽기 전용. 원장에 남은 jev_p·jev_conf·jev_label·static 만으로(질문 원문 없이)
    임계별 «채택 수·하향 수·상향 수·static 불일치» 를 라벨별로 낸다. 하향 = 채택한 tier 가 static 보다 낮음(비용 절감·품질 위험),
    상향 = 높음(품질 확보·비용 증가). `candidate` = 후보 규칙(conf ≥ 현행 min_confidence 또는 p ≥ min_p)의 같은 집계.
    동률 행·Jev 라벨 없는 행·static 없는 행은 뺀다. 실제 정답 라벨은 원장에 없으므로 «옳음» 은 못 잰다 — 방향·규모만 본다."""
    since = int(time.time()) - int(days) * 86400
    out: Dict[str, Any] = {"days": int(days), "since": since, "min_confidence": _kind_min_confidence("model.weight"),
                           "min_p": None, "labels": {}, "sql": STATS_SQL}
    try:
        kind_def, _mode_unused, levels = _kind_policy(_load_policy())
    except Exception:
        kind_def, levels = {}, []
    tiers = {str(level.get("label")): level.get("tier") for level in levels}
    if min_p is None:
        min_p = _candidate_min_p(kind_def)
    out["min_p"] = min_p
    connection = _connect_registry()
    if connection is None or not _db_has_table(connection, "job"):
        out["error"] = "registry_unavailable"
        return out
    ths = [float(t) for t in thresholds]
    try:
        rows = connection.execute(STATS_SQL, {"since": since}).fetchall()
    finally:
        connection.close()

    def tally(bucket: Dict[str, int], tier: Any, static: str) -> None:
        bucket["adopted"] += 1
        if str(tier) != static:
            bucket["disagree"] += 1
        if str(tier) in MODEL_RANK and static in MODEL_RANK:
            delta = MODEL_RANK[str(tier)] - MODEL_RANK[static]
            if delta < 0:
                bucket["down"] += 1
            elif delta > 0:
                bucket["up"] += 1

    for _event_id, raw, _created in rows:
        try:
            p = json.loads(raw)
        except Exception:
            continue
        if (p.get("kind") or "model.weight") != "model.weight" or p.get("reason") == "tie":
            continue
        label, static = p.get("jev_label"), p.get("static")
        if label is None or static is None or str(label) not in tiers:
            continue
        conf, prob = _float_or(p.get("jev_conf"), 0.0), _float_or(p.get("jev_p"), 0.0)
        entry = out["labels"].setdefault(str(label), {
            "n": 0, "tier": tiers[str(label)],
            "thresholds": [{"threshold": t, "adopted": 0, "down": 0, "up": 0, "disagree": 0} for t in ths],
            "candidate": {"adopted": 0, "down": 0, "up": 0, "disagree": 0}})
        entry["n"] += 1
        for bucket in entry["thresholds"]:
            if conf >= bucket["threshold"]:
                tally(bucket, tiers[str(label)], str(static))
        if conf >= out["min_confidence"] or (min_p is not None and prob >= min_p):
            tally(entry["candidate"], tiers[str(label)], str(static))
    return out


def stats(days: int = 14, kind: Optional[str] = None, repeat_min: int = DEFAULT_REPEAT_MIN) -> dict:
    """선택 기록 집계(prj3#Issue863_2) — 읽기 전용. store='selection' 만 센다(테스트 격리 행 `selection-test` 제외).

    kind 별 total·판정기·사유·결과 분포 · static 대 Jev 일치(Jev 라벨이 있는 행) · 입력 토큰 · corr 묶음(같은 corr 재호출) ·
    배분 연결(배분 원장 payload.sel_event → 배분 상태) · 반복 입력 의심(`repeats` — Jev 라벨이 있는 같은 입력 digest 가
    repeat_min 회 이상, prj3#Issue1305: 테스트 픽스처가 운영 원장에 섞이면 이 모양으로 드러난다)."""
    since = int(time.time()) - int(days) * 86400
    out: Dict[str, Any] = {"days": int(days), "since": since, "kinds": {}, "input_tokens": 0,
                           "corr": {"groups": 0, "recalls": 0}, "dispatch": {}, "sql": STATS_SQL, "repeats": []}
    connection = _connect_registry()
    if connection is None or not _db_has_table(connection, "job"):
        out["error"] = "registry_unavailable"
        return out
    try:
        rows = connection.execute(STATS_SQL, {"since": since}).fetchall()
        tiers, tier_by_index = {}, []
        try:
            _, _, levels = _kind_policy(_load_policy())
            tiers = {str(level.get("label")): level.get("tier") for level in levels}
            tier_by_index = [level.get("tier") for level in levels]
        except Exception:
            pass
        corr_counts: Dict[str, int] = {}
        digest_counts: Dict[Tuple[str, str], int] = {}
        static_seen: Dict[str, set] = {}     # prj3#Issue1309 — 비교된 행의 static 값 종류(한 값뿐이면 일치율 = Jev 그 값 비율)
        ids = []
        for event_id, raw, _created in rows:
            try:
                p = json.loads(raw)
            except Exception:
                continue
            k = p.get("kind") or "model.weight"
            if kind and k != kind:
                continue
            ids.append(event_id)
            agg = out["kinds"].setdefault(k, {"total": 0, "judge": {}, "reason": {}, "result": {},
                                              "compared": 0, "agree": 0, "input_tokens": 0})
            agg["total"] += 1
            for field, value in (("judge", p.get("judge") or "static"), ("reason", p.get("reason") or "adopted"),
                                 ("result", str(p.get("result")))):
                agg[field][value] = agg[field].get(value, 0) + 1
            tokens = _integer(p.get("input_tokens"), 0, 0)
            agg["input_tokens"] += tokens
            out["input_tokens"] += tokens
            jev_label = p.get("jev_label")
            level = p.get("jev_level")
            if jev_label is None and k == "model.weight" and isinstance(level, int) and 0 <= level < len(tier_by_index):
                jev_label = tier_by_index[level]       # 863_2 이전 행 — 단계 번호만 남아 있다
            if jev_label is not None and p.get("ctx_digest"):     # prj3#Issue1305 — 반복 입력(픽스처 의심)은 Jev 를 부른 행만 센다
                dk = (k, str(p["ctx_digest"]))
                digest_counts[dk] = digest_counts.get(dk, 0) + 1
            by_model = None
            if p.get("jev_model"):          # 버전별 분할(prj3#Issue1145) — 별칭이 움직이면 같은 kind 의 분포가 버전별로 갈린다
                by_model = agg.setdefault("by_model", {}).setdefault(str(p["jev_model"]), {"total": 0, "compared": 0, "agree": 0})
                by_model["total"] += 1
            if jev_label is not None and p.get("static") is not None:
                jev_value = tiers.get(str(jev_label), jev_label) if k == "model.weight" else jev_label
                agg["compared"] += 1
                agg["agree"] += 1 if str(jev_value) == str(p.get("static")) else 0
                static_seen.setdefault(k, set()).add(str(p.get("static")))
                # prj3#Issue1336 K7 — static × Jev 교차표(기존 키 무변경, 새 키 `cross`·`drift` 추가). static 이 호출자가 잰 값인
                #   kind(session.model_fit: 실제 모델)에서 일치율이 가리는 «방향» 을 보인다 — 하향(static 이 더 큰 모델)·상향·일치
                cross_row = agg.setdefault("cross", {}).setdefault(str(p.get("static")), {})
                cross_row[str(jev_value)] = cross_row.get(str(jev_value), 0) + 1
                rank = MODEL_RANK
                if str(p.get("static")) in rank and str(jev_value) in rank:
                    drift = agg.setdefault("drift", {"down": 0, "down_confident": 0, "up": 0, "same": 0})
                    delta = rank[str(jev_value)] - rank[str(p.get("static"))]
                    if delta < 0:
                        drift["down"] += 1
                        if _float_or(p.get("jev_conf"), 0.0) >= _kind_min_confidence(k):
                            drift["down_confident"] += 1
                    elif delta > 0:
                        drift["up"] += 1
                    else:
                        drift["same"] += 1
                if by_model is not None:
                    by_model["compared"] += 1
                    by_model["agree"] += 1 if str(jev_value) == str(p.get("static")) else 0
            if "would_adopt" in p:      # prj3#Issue1344 — 후보 채택 규칙(shadow 기록) 집계. 추가 채택 = 후보는 채택·지금 규칙은 버린 행
                cand = agg.setdefault("candidate", {"n": 0, "would": 0, "extra": 0, "extra_down": 0, "extra_up": 0})
                cand["n"] += 1
                if p.get("would_adopt"):
                    cand["would"] += 1
                    if p.get("reason"):        # reason 이 비어 있지 않으면 지금 규칙은 적용하지 않은 판정(low_confidence 등)
                        cand["extra"] += 1
                        j_val = tiers.get(str(jev_label), jev_label) if k == "model.weight" else jev_label
                        if str(j_val) in MODEL_RANK and str(p.get("static")) in MODEL_RANK:
                            delta = MODEL_RANK[str(j_val)] - MODEL_RANK[str(p.get("static"))]
                            if delta < 0:
                                cand["extra_down"] += 1
                            elif delta > 0:
                                cand["extra_up"] += 1
            if p.get("corr"):
                corr_counts[p["corr"]] = corr_counts.get(p["corr"], 0) + 1
        for k, seen in static_seen.items():
            if len(seen) == 1:
                out["kinds"][k]["static_const"] = next(iter(seen))
        out["corr"] = {"groups": len(corr_counts), "recalls": sum(n - 1 for n in corr_counts.values())}
        out["repeats"] = [{"kind": dk[0], "digest": dk[1], "n": n}
                          for dk, n in sorted(digest_counts.items(), key=lambda kv: (-kv[1], kv[0]))
                          if n >= max(int(repeat_min), 1)]
        if ids:
            marks = ",".join("?" * len(ids))
            for status, n in connection.execute(
                    "SELECT status, COUNT(*) FROM job WHERE kind LIKE 'fbot%' "
                    f"AND json_extract(payload, '$.sel_event') IN ({marks}) GROUP BY status", ids).fetchall():
                out["dispatch"][status] = n
    finally:
        connection.close()
    if kind is None:   # prj3#Issue1253 — 활용 계측: 선언(off 제외)·기록 kind·무호출 kind·일 예산 대비 사용
        try:
            policy = _load_policy()
            kinds = policy.get("kinds") if isinstance(policy.get("kinds"), dict) else {}
            live = {k: _mode(v) for k, v in kinds.items() if isinstance(v, dict) and _mode(v) != "off"}
            jev = policy.get("jev") if isinstance(policy.get("jev"), dict) else {}
            out["coverage"] = {"declared": len(live), "active": sum(1 for k in live if k in out["kinds"]),
                               "silent": sorted((k, m) for k, m in live.items() if k not in out["kinds"]),
                               "budget_daily": _integer(jev.get("daily_input_token_budget"), 0, 0),
                               "tokens_daily": int(out["input_tokens"] / max(int(days), 1))}
        except Exception:
            pass
    return out


# ── Agent 스폰 모델 (prj3#Issue863_8) ────────────────────────────────────────────────────────────────
#   PreToolUse(Agent) hook `agent-model-jev.sh` 의 판정 본체. `model` 을 안 준 범용 subagent 는 세션 모델을 상속한다 —
#   Agent prompt 로 Jev 가 고르면 `updatedInput.model` 로 바꾼다(2026-10-03 실측: Claude Code 2.1.287 은 permissionDecision 없이
#   updatedInput 만으로 Agent model 을 바꾼다 — sonnet 세션에서 haiku 로 떴고, hook 없는 대조군은 sonnet 상속).
#   정책 `agent_spawn`(mode·subagent_types·max_prompt_chars·timeout_ms). 켜는 것은 사람 결정(H:보안 — Agent prompt 는 코드·로그를 담는다)
AGENT_SPAWN_TYPES = ("general-purpose", "claude")


def _prompt_span(prompt: str, limit: int, span: Any) -> str:
    """질문에 실을 prompt 구간(prj3#Issue1343 S2). head(기본·종전) = 앞 limit 자 · tail = 끝 limit 자.

    Agent prompt 는 역할·배경 설명으로 시작하고 실제 지시는 뒤에 있는 경우가 많다 — tail 은 끝 구간을 싣되 문단 경계(빈 줄)가
    limit/3 이상 남기는 자리에 있으면 거기서부터 시작한다(문단 중간에서 시작하는 조각을 피한다). 상한·마스킹은 head 와 같다."""
    if span != "tail" or len(prompt) <= limit:
        return prompt[:limit]
    tail = prompt[-limit:] if limit > 0 else ""
    cut = tail.find("\n\n")
    if 0 <= cut and len(tail) - (cut + 2) >= limit // 3:
        tail = tail[cut + 2:]
    return tail


def agent_spawn_model(tool_input, transport=None) -> dict:
    """{model: 별칭 또는 None, reason}. None 이면 hook 은 아무것도 내지 않는다(무수정 통과). 예외를 내지 않는다.

    대상: `model` 미지정 · subagent_type(생략 = general-purpose)이 정책 목록 안. 질문 = description + prompt 구간 N자(정책 `prompt_span` head|tail).
    enforce 에서 Jev 가 채택한 별칭만 돌려준다(fable 은 select_model 이 내지 않는다). shadow 는 판정·기록만."""
    try:
        cfg = _load_policy().get("agent_spawn") or {}
        mode = _mode(cfg) if isinstance(cfg, dict) else "off"
        if mode == "off":
            return {"model": None, "reason": "mode_off"}
        ti = tool_input if isinstance(tool_input, dict) else {}
        if ti.get("model"):
            return {"model": None, "reason": "caller"}
        types = cfg.get("subagent_types") if isinstance(cfg.get("subagent_types"), list) else list(AGENT_SPAWN_TYPES)
        if (ti.get("subagent_type") or "general-purpose") not in types:
            return {"model": None, "reason": "not_target"}
        limit = _integer(cfg.get("max_prompt_chars"), 600, 0)
        question = "{}\n\n{}".format(str(ti.get("description") or ""),
                                      _prompt_span(str(ti.get("prompt") or ""), limit, cfg.get("prompt_span"))).strip()
        if not question:
            return {"model": None, "reason": "no_text"}
        r = select_model(question, transport=transport, timeout_ms=_integer(cfg.get("timeout_ms"), 1500, 1))
        if mode == "shadow":
            _amend_event(r.get("event_id"), result="inherit")   # prj3#Issue1306 — 무수정 = 세션 모델 상속
            return {"model": None, "reason": "shadow", "jev": r.get("jev")}
        m = r.get("model")
        if r.get("source") == "jev" and m in MODEL_ALIASES:
            return {"model": m, "reason": ""}
        reason = r.get("reason") or "static"
        # prj3#Issue1306 — Jev 가 답했지만 채택 기준 미달(저신뢰·동률)이면 정책 static 을 명시한다. 무수정이면 세션 모델(대개 opus)을
        #   상속해 «Jev 가 가볍다고 기운 일» 이 가장 비싼 모델로 떴다(11-01~07 low_confidence 14 중 11 이 execute 기울기)
        if reason in ("low_confidence", "tie") and m in MODEL_ALIASES:
            return {"model": m, "reason": reason}
        _amend_event(r.get("event_id"), result="inherit")       # Jev 불가(실패·쿨다운·예산·끄개·키) — 무수정 통과, 기록은 실제 적용값
        return {"model": None, "reason": reason}
    except Exception:
        return {"model": None, "reason": "internal"}


def _amend_event(event_id: Optional[str], **fields: Any) -> None:
    """기록 행 payload 보정(prj3#Issue1306) — 판정 뒤 실제 적용값이 갈린 자리(agent_spawn 무수정 = 세션 모델 상속 → result `inherit`).

    기록은 한 벌이다 — 새 행을 쓰지 않고 `event_id` 행을 고친다. 운영 쓰기 가드(prj3#Issue1305)를 따르고, 어떤 실패도 호출자를 막지 않는다."""
    if not event_id or _ops_write_blocked():
        return
    connection = None
    try:
        connection = _connect_registry()
        if connection is None:
            return
        row = connection.execute("SELECT payload FROM job WHERE id=? AND kind='sel_event'", (event_id,)).fetchone()
        if not row:
            return
        payload = json.loads(row[0])
        payload.update(fields)
        connection.execute("UPDATE job SET payload=? WHERE id=?", (json.dumps(payload, ensure_ascii=False), event_id))
        connection.commit()
    except Exception:
        pass
    finally:
        if connection is not None:
            connection.close()


def _cmd_agent_model() -> int:
    """hook stdin(JSON) → 모델을 바꿀 때만 PreToolUse updatedInput 출력. 어떤 경우에도 rc 0."""
    try:
        event = json.loads(sys.stdin.read() or "{}")
        ti = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
        r = agent_spawn_model(ti)
        if r.get("model"):
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                     "updatedInput": dict(ti, model=r["model"])}}, ensure_ascii=False))
    except Exception:
        pass
    return 0


def pick(question, role=None, override=None, prj=None) -> str:
    """SCAR 공용 — 모델 **별칭**만 돌려준다(prj3#Issue863_7). 판정은 select_model 그대로(clamp·소진 폴백·기록 포함).

    허용 목록 밖 override 는 ValueError(호출자가 입력 오류로 다룬다). 그 밖의 어떤 실패도 직능 기본값 → 'sonnet' 로 끝난다.
    별칭 밖·fable 은 절대 돌려주지 않는다 — 결과가 셸 기동 줄에 그대로 실린다."""
    try:
        answer = select_model(question or "", role=role, override=override, prj=prj)
        m = answer.get("model") if isinstance(answer, dict) else None
    except ValueError:
        raise
    except Exception:
        m = None
    if m in ("haiku", "sonnet", "opus"):
        return m
    try:
        m = _static_model(_load_policy(), role)
    except Exception:
        m = None
    return m if m in ("haiku", "sonnet", "opus") else "sonnet"


def _cmd_pick(args) -> int:
    try:
        print(pick(args.question, role=args.role, override=args.model, prj=args.prj))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


def _cmd_judge(args) -> int:
    options = None
    if args.options:
        try:
            options = json.loads(args.options)
        except ValueError:
            options = [o.strip() for o in args.options.split(",") if o.strip()]
    try:
        r = judge(args.kind, args.text, context=args.context, prj=args.prj, static=args.static,
                  options=options, corr=args.corr, image=args.image)
    except KeyError:
        print(json.dumps({"ok": False, "error": f"정의 없는 kind: {args.kind}"}, ensure_ascii=False))
        return 2
    print(r["label"] if args.label_only else json.dumps(r, ensure_ascii=False))
    return 0


def _cmd_sweep(args) -> int:
    ths = [float(x) for x in args.thresholds.split(",") if x.strip()] if args.thresholds else DEFAULT_SWEEP_THRESHOLDS
    s = sweep(days=args.days, thresholds=ths, min_p=args.min_p)
    if args.json:
        print(json.dumps(s, ensure_ascii=False)); return 0
    if s.get("error"):
        print(f"sweep: {s['error']}", file=sys.stderr); return 1
    print(f"model.weight 채택 임계 sweep — 최근 {s['days']}일 · 현행 min_confidence {s['min_confidence']} · 후보 min_p {s['min_p']}")
    print("  채택 = conf ≥ 임계 · 하향/상향 = 채택 tier 가 static 보다 낮음/높음 · 불일치 = tier ≠ static (정답 라벨은 원장에 없어 방향·규모만)")
    for label, e in sorted(s["labels"].items(), key=lambda kv: ("execute", "judge", "blueprint").index(kv[0]) if kv[0] in ("execute", "judge", "blueprint") else 9):
        print(f"  {label:10s} → {e['tier']:6s} {e['n']:5d}건")
        for b in e["thresholds"]:
            print(f"      conf ≥ {b['threshold']:.2f}  채택 {b['adopted']:5d} · 하향 {b['down']:4d} · 상향 {b['up']:4d} · 불일치 {b['disagree']:4d}")
        c = e["candidate"]
        print(f"      후보(conf ≥ {s['min_confidence']} 또는 p ≥ {s['min_p']})  채택 {c['adopted']:5d} · 하향 {c['down']:4d} · 상향 {c['up']:4d} · 불일치 {c['disagree']:4d}")
    return 0


def _cmd_stats(args) -> int:
    if getattr(args, "sweep", False):
        return _cmd_sweep(args)
    s = stats(days=args.days, kind=args.kind, repeat_min=args.repeat_min)
    if args.json:
        print(json.dumps(s, ensure_ascii=False)); return 0
    print(f"선택 기록 집계 — 최근 {s['days']}일 · 입력 토큰 {s['input_tokens']:,}")
    for kind, a in sorted(s["kinds"].items()):
        agree = f"{a['agree']}/{a['compared']}" if a["compared"] else "-"
        # prj3#Issue1309 — 호출자가 static 을 늘 같은 값으로 넘기면 일치율은 품질이 아니라 «Jev 가 그 값을 낸 비율» 이다
        const = f" (static 상수({a['static_const']}) — 일치율 = Jev {a['static_const']} 비율)" if a.get("static_const") is not None else ""
        print(f"  {kind:28s} {a['total']:4d}건 · 판정기 {a['judge']} · 일치 {agree}{const} · 토큰 {a['input_tokens']:,}")
        print(f"  {'':28s} 사유 {a['reason']} · 결과 {a['result']}")
        if a.get("drift"):      # prj3#Issue1336 K7 — static(실제 모델) 대비 Jev 라벨의 방향 분해
            d = a["drift"]
            print(f"  {'':28s} 방향 — 하향 {d['down']}(신뢰도 이상 {d['down_confident']}) · 상향 {d['up']} · 일치 {d['same']}")
        if a.get("candidate"):      # prj3#Issue1344 — 후보 채택 규칙(shadow) 대비
            c = a["candidate"]
            print(f"  {'':28s} 후보 채택 — 기록 {c['n']}건 중 채택했을 값 {c['would']} · 지금 규칙이 버린 것 중 추가 채택 {c['extra']}(하향 {c['extra_down']} · 상향 {c['extra_up']})")
        for model, m in sorted((a.get("by_model") or {}).items()):
            print(f"  {'':28s} └ {model}: {m['total']}건 · 일치 {m['agree']}/{m['compared'] if m['compared'] else '-'}")
    print(f"  corr 묶음 {s['corr']['groups']} · 재호출 {s['corr']['recalls']} · 배분 연결 {s['dispatch'] or '-'}")
    cov = s.get("coverage")
    if cov:
        b = cov["budget_daily"]
        share = f" · 일 예산 {cov['tokens_daily'] * 100 // b}%" if b else ""
        print(f"  활용 — 선언 kind {cov['declared']}(off 제외) 중 기록 {cov['active']} · 일평균 토큰 {cov['tokens_daily']:,}{share}")
        if cov["silent"]:
            print(f"  무호출 {len(cov['silent'])} — " + " · ".join(f"{k}({m})" for k, m in cov["silent"]))
    if s.get("repeats"):      # prj3#Issue1305 — 테스트 픽스처가 운영 원장에 섞이면 같은 입력이 몇 초 간격으로 반복된다
        print(f"  ⚠️ 반복 입력 의심 {len(s['repeats'])} — " + " · ".join(f"{r['kind']} {r['digest']} {r['n']}회" for r in s["repeats"][:8])
              + " (테스트 픽스처면 selection.py quarantine --text '<원문>' --apply)")
    print(f"  재현: sqlite3 <registry.db> \"{s['sql'].replace(':since', str(s['since']))}\"")
    return 0


def _cmd_quarantine(args) -> int:
    if not args.text:
        print("quarantine: --text 가 하나 이상 필요하다(픽스처 원문)", file=sys.stderr)
        return 2
    r = quarantine(args.text, days=args.days, kind=args.kind, apply=args.apply)
    if r.get("error"):
        print(f"quarantine: {r['error']}", file=sys.stderr)
        return 1
    head = "적용 — store selection-test 로 옮김" if r["apply"] else "dry-run(--apply 로 적용)"
    print(f"quarantine {head} · 일치 {r['total']}행")
    for text, by_kind in r["matched"].items():
        print(f"  «{text[:60]}» {sum(by_kind.values())}행 {by_kind or ''}")
    return 0


def main(argv=None) -> int:
    """명령행 인자를 해석해 모델 판정 또는 쿨다운 초기화를 실행한다."""
    parser = argparse.ArgumentParser(description="Jev 선택기 — 모델 선택·범용 판정·정적 판정기·집계")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # prj3#Issue863_7 — SCAR 공용 진입점. 별칭 한 줄만 내고 어떤 실패에도 rc 0(+기본값)이다 — 셸 SCAR 가 결과를 그대로
    #   `claude --model "$(…pick…)"` 에 끼운다. 예외: 허용 목록 밖 `--model` 지정(fable 등)은 rc 2(입력 오류를 숨기지 않는다)
    pick_parser = subparsers.add_parser("pick", help="SCAR 용 — 모델 별칭 한 줄(실패해도 기본값, rc 0)")
    pick_parser.add_argument("--question", default="")
    pick_parser.add_argument("--role")
    pick_parser.add_argument("--prj", type=int)
    pick_parser.add_argument("--model")
    pick_parser.set_defaults(_pick=True)

    model_parser = subparsers.add_parser("model", help="질문에 맞는 모델을 선택한다")
    model_parser.add_argument("--question", required=True)
    model_parser.add_argument("--role")
    model_parser.add_argument("--prj", type=int)
    model_parser.add_argument("--model")
    model_parser.add_argument("--consumer", help="소비자 정책(consumers.<name>) 적용 — timeout·[floor, ceiling] clamp·applied 표시(prj3#Issue864)")
    model_parser.add_argument("--corr")
    consumer_parser = subparsers.add_parser("consumer", help="소비자 정책 JSON(prj3#Issue864)")
    consumer_parser.add_argument("--name", required=True)

    subparsers.add_parser("reset-cooldown", help="Jev 쿨다운을 초기화한다")
    verify_parser = subparsers.add_parser("verify-need", help="선택 검증이 필요한가(prj3#Issue869) — 필수 검증은 묻지 않는다")
    verify_parser.add_argument("--summary", required=True)
    verify_parser.add_argument("--kind", help="변경 종류 ex) code·plan·doc·design")
    verify_parser.add_argument("--prj", type=int)
    # prj3#Issue863_10 — 범용 판정. JSON 한 줄 · rc 0 고정(실패해도 static → default) · 정의 없는 kind 만 rc 2
    judge_parser = subparsers.add_parser("judge", help="kind 선언형 판정(choice·noul·score) — JSON 한 줄")
    judge_parser.add_argument("--kind", required=True)
    judge_parser.add_argument("--text", default="")
    judge_parser.add_argument("--context")
    judge_parser.add_argument("--static", help="호출자 자체 판정 — 실패·shadow 때 이 값이 적용된다")
    judge_parser.add_argument("--options", help="동적 보기 — 쉼표 목록 또는 JSON 객체(보기 → 설명)")
    judge_parser.add_argument("--image", help="이미지 경로 — kind 가 image: true 일 때만(Jev 1.14+ · 외부 전송 · 마스킹 불가)")
    judge_parser.add_argument("--prj", type=int)
    judge_parser.add_argument("--corr")
    judge_parser.add_argument("--label-only", action="store_true", help="적용 라벨만 한 줄(셸 SCAR 용)")
    # prj3#Issue863_1 — 정적 판정기. ctx 는 JSON(ex) {"task":"read","bytes":12000})
    select_parser = subparsers.add_parser("select", help="정적 판정기(agent.situation·agent.checker·model.weight) — JSON 한 줄")
    select_parser.add_argument("--kind", required=True)
    select_parser.add_argument("--ctx", default="{}")
    select_parser.add_argument("--prj", type=int)
    select_parser.add_argument("--corr")
    # prj3#Issue863_11·863_17 — 백그라운드 shadow. 가드·캐시 통과분만 judge · 출력 없음 · rc 0 고정(hook 경로)
    shadow_parser = subparsers.add_parser("shadow", help="가드·캐시를 거친 shadow 판정(기록만, 출력 없음, rc 0)")
    shadow_parser.add_argument("--kind", required=True)
    shadow_parser.add_argument("--text", default="")
    shadow_parser.add_argument("--context")
    shadow_parser.add_argument("--static")
    shadow_parser.add_argument("--prj", type=int)
    shadow_parser.add_argument("--cache-key")
    shadow_parser.add_argument("--corr")
    batch_parser = subparsers.add_parser("shadow-batch", help="임시 파일의 항목들을 shadow(파일은 처리 뒤 지운다)")
    batch_parser.add_argument("--kind", required=True)
    batch_parser.add_argument("--file", required=True)
    batch_parser.add_argument("--static")
    subparsers.add_parser("agent-model", help="PreToolUse(Agent) hook 본체 — stdin 이벤트 → updatedInput(바꿀 때만)")
    subparsers.add_parser("check", help="정책 전 kind 형식 검사 — 문제가 있으면 rc 1")
    prune_parser = subparsers.add_parser("prune", help="보존 기간 밖 기록을 월별 롤업으로 접고 지운다(prj3#Issue863_2)")
    prune_parser.add_argument("--keep-days", type=int)
    stats_parser = subparsers.add_parser("stats", help="선택 기록 집계(읽기 전용, prj3#Issue863_2)")
    stats_parser.add_argument("--days", type=int, default=14)
    stats_parser.add_argument("--kind")
    stats_parser.add_argument("--json", action="store_true")
    stats_parser.add_argument("--sweep", action="store_true", help="model.weight 채택 임계 sweep(prj3#Issue1344)")
    stats_parser.add_argument("--thresholds", help="--sweep 임계 목록(쉼표, 기본 0.3,0.4,0.5,0.6)")
    stats_parser.add_argument("--min-p", type=float, dest="min_p", help="--sweep 후보 규칙 p 하한(기본: 정책 candidate.min_p)")
    stats_parser.add_argument("--repeat-min", type=int, default=DEFAULT_REPEAT_MIN,
                              help="반복 입력 의심 문턱 — Jev 를 부른 같은 입력 N회 이상(prj3#Issue1305)")
    q_parser = subparsers.add_parser("quarantine", help="테스트 오염 행을 store selection-test 로 격리(기본 dry-run, prj3#Issue1305)")
    q_parser.add_argument("--text", action="append", default=[], help="픽스처 원문(반복 가능) — 기록식과 같은 digest 로 찾는다")
    q_parser.add_argument("--days", type=int, help="최근 N일만(생략 = 전 기간)")
    q_parser.add_argument("--kind")
    q_parser.add_argument("--apply", action="store_true", help="실제로 옮긴다(없으면 보고만)")
    args = parser.parse_args(argv)

    if getattr(args, "_pick", False):   # prj3#Issue863_7
        return _cmd_pick(args)
    if args.command == "judge":
        return _cmd_judge(args)
    if args.command == "select":
        try:
            ctx = json.loads(args.ctx)
        except ValueError:
            print(json.dumps({"ok": False, "error": "--ctx 는 JSON 객체"}, ensure_ascii=False)); return 2
        try:
            print(json.dumps(select(args.kind, ctx, prj=args.prj, corr=args.corr), ensure_ascii=False))
        except KeyError:
            print(json.dumps({"ok": False, "error": f"정의 없는 kind: {args.kind}"}, ensure_ascii=False)); return 2
        return 0
    if args.command == "shadow":
        shadow(args.kind, args.text, static=args.static, context=args.context, prj=args.prj,
               cache_key=args.cache_key, corr=args.corr)
        return 0
    if args.command == "shadow-batch":
        try:
            items = json.load(open(args.file, encoding="utf-8"))
        except Exception:
            items = []
        try:
            shadow_batch(args.kind, items, static=args.static)
        finally:
            try:
                os.remove(args.file)
            except OSError:
                pass
        return 0
    if args.command == "agent-model":
        return _cmd_agent_model()
    if args.command == "check":
        bad = 0
        for kind, problem in check_policy():
            print(("FAIL " if problem else "ok   ") + kind + (": " + problem if problem else ""))
            bad += 1 if problem else 0
        return 1 if bad else 0
    if args.command == "stats":
        return _cmd_stats(args)
    if args.command == "quarantine":
        return _cmd_quarantine(args)
    if args.command == "prune":
        print(json.dumps(prune(args.keep_days), ensure_ascii=False))
        return 0

    if args.command == "verify-need":
        print(json.dumps(need_verification(args.summary, kind=args.kind, prj=args.prj), ensure_ascii=False))
        return 0

    if args.command == "reset-cooldown":
        print(json.dumps(reset_cooldown(), ensure_ascii=False))
        return 0

    if args.command == "consumer":
        print(json.dumps(consumer_policy(args.name), ensure_ascii=False))
        return 0
    if args.command == "model" and args.consumer:
        print(json.dumps(consumer_model(args.consumer, args.question, prj=args.prj, corr=args.corr), ensure_ascii=False))
        return 0

    try:
        answer = select_model(
            args.question,
            role=args.role,
            override=args.model,
            prj=args.prj,
        )
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(answer, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
