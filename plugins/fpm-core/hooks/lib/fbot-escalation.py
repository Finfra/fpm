#!/usr/bin/env python3
"""실패 누적 승급 후보 판정·신호 기록 (prj3#Issue1350_6, shadow).

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

사다리는 칸만 반환하며 몸체 모델·effort 를 직접 바꾸지 않는다(적용은 호출자 — fbot-lead watch·spawn_dispatch). 정책은 호출자가 넘긴다.
signal 진입점은 PostToolUseFailure(Bash) 용 — 배선 hooks/fbot-fail-signal.sh(핀봇 몸체만), 소비 hooks/fbot-lead.py escalation_step()·esc_body().
FBOT_ID 없음·다른 도구·중단·빈 오류는 기록하지 않고, 기록 실패도 hook 을 막지 않는다.
step CLI 만 정책 파일을 읽는다. 나머지 모듈 적재·판정에는 표준 라이브러리만 쓴다.
"""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time

MODELS = ("haiku", "sonnet", "opus", "fable")
DEFAULT_EFFORTS = ("high", "xhigh")
ALLOWED_EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_SIGNALS = ("dispatch_failed", "test_red_repeat", "same_error_repeat")
SIGNAL_NS = "fbot:failsig"
SIGNAL_TTL = 14 * 86400
HERE = Path(__file__).resolve().parent

_TEST_COMMAND = re.compile(
    r"\bpytest\b|\btdd/run\.sh\b|\bnpm\s+(?:run\s+)?test\b|"
    r"\b(?:yarn|pnpm|swift|go|cargo)\s+test\b|"
    r"\bxcodebuild\b[^\n;&|]*\btest\b|"
    r"(?:^|[\s/\"'])(?:test-[^\s/\"';|&]*\.(?:sh|py)|"
    r"test_[^\s/\"';|&]*\.py|[^\s/\"';|&]+_test\.py|"
    r"[^\s/\"';|&]+-smoke\.sh)(?=$|[\s\"';|&])",
    re.IGNORECASE,
)


def _mapping(value):
    """깨진 정책 부분은 빈 매핑으로 취급한다."""
    return value if isinstance(value, dict) else {}


def _options(tier):
    """승급 정책의 항목별 기본값·범위를 정한다."""
    config = _mapping(_mapping(tier).get("escalation"))
    per_step = config.get("per_step", 2)
    if not isinstance(per_step, int) or isinstance(per_step, bool):
        per_step = 2
    efforts = config.get("efforts")
    efforts = ([e for e in efforts if e in ALLOWED_EFFORTS]
               if isinstance(efforts, list) else [])
    mode = config.get("mode", "shadow")
    if mode not in ("shadow", "enforce", "off"):
        mode = "shadow"
    return max(1, per_step), efforts or list(DEFAULT_EFFORTS), mode


def ladder(role, start_model, tier) -> dict:
    """직능 상한까지 모델별 effort 사다리를 만든다. 기존 시작점은 내리지 않는다."""
    policy = _mapping(tier)
    fbot = _mapping(policy.get("fbot"))
    default = fbot.get("default")
    if default not in MODELS:
        default = "sonnet"
    declared = _mapping(fbot.get("roles")).get(role)
    if declared not in MODELS:
        declared = default
    start = start_model if start_model in MODELS else declared
    # prj3#Issue1350_8 — 사다리 상한은 `escalation.ceilings`(직능 > '*') 가 먼저다. `fbot.ceilings` 는 Jev 선택 폭(selection
    #   `_clamp_model`)과 같이 쓰는 값이라 그것을 올리면 Jev 가 처음부터 높은 모델을 고른다 — 시작은 Jev, 오르는 폭은 여기
    esc_ceilings = _mapping(_mapping(policy.get("escalation")).get("ceilings"))
    ceiling = next((c for c in (esc_ceilings.get(role), esc_ceilings.get("*"), _mapping(fbot.get("ceilings")).get(role))
                    if c in MODELS), declared)
    allowed_roles = _mapping(policy.get("fable_allowed")).get("fbot_roles", [])
    allowed = isinstance(allowed_roles, (list, tuple, set)) and role in allowed_roles
    if ceiling == "fable" and not allowed:
        ceiling = "opus"
    # 이미 높은 몸체로 시작했다면 보존한다. 새 Fable 승급만 허용 목록으로 제한한다.
    ceiling = MODELS[max(MODELS.index(start), MODELS.index(ceiling))]
    if ceiling == "fable":
        blocked_by = "top"
    elif ceiling == "opus" and not allowed:
        blocked_by = "fable_allowed"
    else:
        blocked_by = "ceiling"
    _, efforts, _ = _options(policy)
    positions = [(model, effort)
                 for model in MODELS[MODELS.index(start):MODELS.index(ceiling) + 1]
                 for effort in efforts]
    return {"positions": positions, "ceiling": ceiling, "blocked_by": blocked_by}


def step(role, start_model, failures, tier, cost_over=False) -> dict:
    """누적 실패로 후보 한 칸을 고른다. 최상단을 넘으면 보고·정지 후보를 낸다.

    `cost_over` — 일일 비용 가드(fbot-cost-guard)가 발동한 프로젝트면 오르지 않는다(첫 칸 · `capped_by: cost_guard` ·
    본래 칸은 `capped_level`). 비용 가드가 이긴다(prj3#Issue1350_7). 최상단 stop 은 보고라 막지 않는다."""
    per_step, _, mode = _options(tier)
    path = ladder(role, start_model, tier)
    positions = path["positions"]
    level = failures // per_step
    if level >= len(positions):
        action = "stop"
        model, effort = positions[-1]
    else:
        model, effort = positions[level]
        action = ("hold" if level == 0 else
                  "effort_up" if positions[level - 1][0] == model else "model_up")
    result = {"action": action, "model": model, "effort": effort, "level": level,
              "failures": failures, "per_step": per_step, "ceiling": path["ceiling"], "mode": mode}
    if action == "stop":
        result["blocked_by"] = path["blocked_by"]
    elif cost_over and level > 0:
        model, effort = positions[0]
        result.update({"action": "hold", "model": model, "effort": effort, "level": 0,
                       "capped_by": "cost_guard", "capped_level": level})
    return result


def decide_retry(prev_level, same_attempts, retry_limit, step_result) -> dict:
    """재배분 1건을 다시 띄울지 사람에게 올릴지 — 같은 칸 재시도 상한과 사다리 최상단을 가른다 (prj3#Issue1350_7).

    칸이 올랐으면(`level > prev_level`) 설정이 바뀐 재시도라 같은 칸 카운터를 1 로 다시 센다. 같은 칸이면 카운터를 늘리고
    `retry_limit` 를 넘으면 human(`same_setting`) — 공통 실행 제약 2 «같은 설정 2회 연속 실패면 보고». 최상단을 넘은
    실패(`stop`)는 카운터와 무관하게 human(`stop`). retry_limit 이상값은 0(첫 재시도부터 사람)."""
    if not isinstance(retry_limit, int) or isinstance(retry_limit, bool) or retry_limit < 0:
        retry_limit = 0
    prev = prev_level if isinstance(prev_level, int) and not isinstance(prev_level, bool) else 0
    same = same_attempts if isinstance(same_attempts, int) and not isinstance(same_attempts, bool) else 0
    level = step_result.get("level", 0)
    if step_result.get("action") == "stop":
        return {"decision": "human", "why": "stop", "same_attempts": same + 1, "climbed": False}
    climbed = level > prev
    same = 1 if climbed else same + 1
    human = same > retry_limit
    return {"decision": "human" if human else "retry", "why": "same_setting" if human else "",
            "same_attempts": same, "climbed": climbed}


def _signature(text):
    """줄번호·시각·공백 차이를 없앤 200자 본문의 짧은 해시."""
    normalized = re.sub(r"\d+", "#", text.lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()[:200]
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def classify_failure(command, error) -> dict | None:
    """실측 Bash 실패의 exit 헤더와 본문을 분리한다. 빈 본문은 실패로 세지 않는다."""
    lines = error.splitlines()
    exit_code = None
    if lines:
        header = re.fullmatch(r"Exit code (\d+)", lines[0].strip())
        if header:
            exit_code = int(header.group(1))
            lines = lines[1:]
    first = next((line for line in lines if line.strip()), None)
    if first is None:
        return None
    is_test = bool(_TEST_COMMAND.search(command))
    return {"kind": "test_red" if is_test else "error",
            "sig": _signature(command if is_test else first), "exit": exit_code}


def count_failures(dispatch_failed, signals, enabled=None) -> dict:
    """동일 종류·서명의 첫 발생은 무료로 두고 반복만 센다."""
    enabled = set(DEFAULT_SIGNALS) if enabled is None else set(enabled)
    counts = Counter((signal["kind"], signal["sig"]) for signal in signals)
    result = {"dispatch_failed": dispatch_failed if "dispatch_failed" in enabled else 0,
              "test_red_repeat": 0, "same_error_repeat": 0}
    for (kind, _), count in counts.items():
        name = {"test_red": "test_red_repeat", "error": "same_error_repeat"}.get(kind)
        if name in enabled and name in result:
            result[name] += count - 1
    result["total"] = sum(result.values())
    return result


def dispatch_failure_counts(kind) -> bool:
    """모델 승급이 도움이 될 수 있는 작업 미완·몸체 사망만 센다."""
    return kind in ("checkout_unfinished", "lease_expired")


def record_signal(con, bot_id, session_id, sig, now) -> str:
    """충돌 시 접미사를 늘려 기존 기록을 보존한다. 커밋은 커넥션의 계약을 따른다."""
    base = f"{bot_id}:{int(now * 1000)}:{(session_id or '')[:8]}"
    value = json.dumps({"kind": sig["kind"], "sig": sig["sig"], "exit": sig.get("exit"),
                        "at": now, "session": session_id})
    suffix = 0
    while True:
        key = base if suffix == 0 else f"{base}:{suffix}"
        inserted = con.execute(
            "INSERT INTO kv (ns, key, value, expires_at, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(ns, key) DO NOTHING",
            (SIGNAL_NS, key, value, int(now) + SIGNAL_TTL, int(now), bot_id))   # kv 시각 열은 정수 초(원장 관행) — ms 는 key 에만
        if inserted.rowcount == 1:
            return key
        suffix += 1


def signals_since(con, bot_id, since) -> list[dict]:
    """지정 봇의 살아 있는 신호를 시각·키 순서로 읽는다. 접두 비교에 와일드카드는 없다."""
    prefix = bot_id + ":"
    rows = con.execute(
        "SELECT value FROM kv WHERE ns = ? AND substr(key, 1, length(?)) = ? "
        "AND updated_at >= ? AND (expires_at IS NULL OR expires_at >= ?) ORDER BY updated_at, key",
        (SIGNAL_NS, prefix, prefix, since, time.time()))
    result = []
    for (value,) in rows:
        try:
            signal = json.loads(value)
        except (ValueError, TypeError):
            continue
        if isinstance(signal, dict):
            result.append(signal)
    return result


def _load_lib(name):
    """하이픈 이름의 기존 원장 라이브러리를 같은 디렉터리에서 적재한다."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _signal_cli(path):
    """hook 입력이 해당할 때만 원장에 기록한다. 어떤 실패도 hook 밖으로 올리지 않는다."""
    bot_id = os.environ.get("FBOT_ID")
    if not bot_id:
        return 0
    db = None
    con = None
    try:
        payload = json.load(sys.stdin)
        if payload.get("tool_name") != "Bash" or payload.get("is_interrupt"):
            return 0
        signal = classify_failure(payload.get("tool_input", {}).get("command", ""), payload.get("error", ""))
        if signal is None:
            return 0
        db = _load_lib("fbot-db")
        path = path if path is not None else _load_lib("fbot-aoa-dir").resolve_registry_path()
        con = db.connect(path)
        record_signal(con, bot_id, payload.get("session_id"), signal, time.time())
    except Exception as exc:
        try:
            (db or _load_lib("fbot-db")).swallowed("fbot-escalation.signal", exc)
        except Exception:  # swallow-ok: 로그 라이브러리 자체의 장애도 hook 을 막지 않는다.
            pass
    finally:
        if con is not None:
            try:
                con.close()
            except Exception as exc:
                db.swallowed("fbot-escalation.signal", exc)
    return 0


def main():
    """signal 은 무출력으로 기록하고 step 은 판정 JSON 한 줄을 반환한다."""
    parser = argparse.ArgumentParser(description="실패 누적 승급 후보 판정")
    sub = parser.add_subparsers(dest="command", required=True)
    signal_parser = sub.add_parser("signal")
    signal_parser.add_argument("--db")
    step_parser = sub.add_parser("step")
    step_parser.add_argument("--role", required=True)
    step_parser.add_argument("--model", required=True)
    step_parser.add_argument("--failures", required=True, type=int)
    step_parser.add_argument("--tier", default=os.environ.get("FBOT_MODEL_TIER")
                             or os.path.expanduser("~/.claude/data/model-tier.yml"))
    args = parser.parse_args()
    if args.command == "signal":
        return _signal_cli(args.db)
    try:
        import yaml
        with open(args.tier, encoding="utf-8") as fh:
            tier = _mapping(yaml.safe_load(fh))
    except Exception:
        tier = {}
    print(json.dumps(step(args.role, args.model, args.failures, tier)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
