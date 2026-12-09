#!/usr/bin/env python3
"""native-sessions.py — Claude Code 네이티브 세션 레지스트리 조인 어댑터 (prj3#Issue1193_2)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

`bot.session_id` → `~/.claude/sessions/<pid>.json` 의 `name`·`status` 를 읽는다. 비-Claude 호출자(tick·hub·훅·fpm-do)도
`ListAgents` 없이 네이티브 busy/idle·주소를 얻는 유일한 경로다. 이 파일이 **레지스트리를 여는 유일한 지점**이다.

⚠️ 하네스 **내부 형식**(문서화 안 됨)이라 버전업에 바뀔 수 있다 — 판정을 이 파일 하나에 걸지 않는다:
  · verdict 3값 — `present`(검증된 살아 있는 세션) · `unknown`(파일은 있으나 못 믿는다) · `none`(해당 파일 없음)
  · 호출자는 `present` 만 확정으로 쓴다. `unknown`·`none` 은 `absent` 가 아니라 **기존 프로브로 폴백**한다
  · `*.json` 만 연다 — 같은 폴더의 `<pid>.<hash>.key` 는 비밀값이라 열지 않는다
  · 동시 쓰기 중 읽으면 JSON 이 깨진다(실측 1/28) → 1회 재읽기, 그래도 실패면 그 파일만 건너뛰고 `unreadable` 로 센다
  · `peerProtocol == 1`·필수 키(pid·sessionId·name·status) 검사, pid 생존 + 시작 시각 대조(pid 재사용 방어)
저장하지 않는다 — 이름은 `/rename`·재기동으로 바뀌므로 호출 시점에 조인한다(판정 단일 지점).
"""
import glob
import json
import os
import subprocess
import time

PEER_PROTOCOL = 1
RETRY_SECS = 0.05          # 깨진 JSON 재읽기 대기 — 쓰는 쪽이 끝낼 틈
START_TOLERANCE_SECS = 5   # startedAt(레지스트리) ↔ 프로세스 실제 시작 시각 허용 오차


def sessions_dir() -> str:
    return os.environ.get("FPM_NATIVE_SESSIONS_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "sessions")


def _read_json(path):
    """파일 → dict. 깨졌으면 RETRY_SECS 뒤 1회 재읽기. 읽을 수 없으면 None (삼키지 않고 호출자가 unreadable 로 센다)."""
    for attempt in (0, 1):
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except FileNotFoundError:      # swallow-ok: 읽는 사이 세션이 끝나 파일이 지워짐 — 정상 경합
            return None
        except (ValueError, OSError):  # swallow-ok: 동시 쓰기 중 깨진 JSON — 아래에서 1회 재시도 후 unreadable 로 센다
            if attempt == 0:
                time.sleep(RETRY_SECS)
    return None


def _proc_start_epoch(pid):
    """프로세스 시작 시각(epoch 초). 로케일 무관한 `ps -o etime=` 로 계산한다. 못 구하면 None."""
    try:
        r = subprocess.run(["/bin/ps", "-o", "etime=", "-p", str(pid)], capture_output=True, text=True, timeout=3,
                           env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return None
    s = r.stdout.strip()
    if r.returncode != 0 or not s:
        return None
    try:
        days = 0
        if "-" in s:
            d, s = s.split("-", 1)
            days = int(d)
        parts = [int(x) for x in s.split(":")]
        while len(parts) < 3:
            parts.insert(0, 0)
        return time.time() - (days * 86400 + parts[0] * 3600 + parts[1] * 60 + parts[2])
    except ValueError:
        return None


def _validate(d):
    """레지스트리 dict → 사유 문자열(못 믿는 이유) 또는 None(믿는다)."""
    if d.get("peerProtocol") != PEER_PROTOCOL:
        return f"peerProtocol={d.get('peerProtocol')!r} (≠{PEER_PROTOCOL})"
    pid = d.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return "pid 형식"
    for k in ("sessionId", "name", "status"):
        if not isinstance(d.get(k), str) or not d.get(k):
            return f"필수 키 {k} 누락"
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return f"pid {pid} 사망(파일만 남음)"
    except PermissionError:   # swallow-ok: 살아 있으나 다른 사용자 — 시작 시각 대조로 이어서 판정
        pass
    started = d.get("startedAt")
    if isinstance(started, (int, float)) and not isinstance(started, bool):
        cur = _proc_start_epoch(pid)
        if cur is not None and abs(cur - started / 1000.0) > START_TOLERANCE_SECS:
            return f"pid {pid} 시작 시각 불일치(재사용)"
    return None


def lookup(session_id, directory=None) -> dict:
    """`session_id` 의 네이티브 세션 조회. 항상 dict — `verdict` 는 present|unknown|none.

    present 일 때만 name·status·pid·entrypoint·updated_at·matches 가 채워진다. 같은 session_id 파일이 둘 이상이면
    (resume 등) 최신 `updatedAt` 을 고르고 `matches` 에 개수를 남긴다 — 존재 판정에는 영향이 없다.
    unknown 은 `why` 에 사유를 남긴다."""
    out = {"verdict": "none", "name": None, "status": None, "pid": None, "unreadable": 0}
    sid = (session_id or "").strip() if isinstance(session_id, str) else ""
    if not sid:
        return out
    good, why = [], []
    for path in glob.glob(os.path.join(directory or sessions_dir(), "*.json")):
        d = _read_json(path)
        if d is None:
            if os.path.exists(path):
                out["unreadable"] += 1
            continue
        if d.get("sessionId") != sid:
            continue
        reason = _validate(d)
        (why if reason else good).append(reason or d)
    if good:
        best = max(good, key=lambda x: x.get("updatedAt") if isinstance(x.get("updatedAt"), (int, float)) else 0)
        out.update(verdict="present", name=best["name"], status=best["status"], pid=best["pid"],
                   entrypoint=best.get("entrypoint"), updated_at=best.get("updatedAt"), matches=len(good))
    elif why:
        out.update(verdict="unknown", why="; ".join(why))
    return out


def native_fields(session_id, form=None, directory=None) -> dict:
    """`whois`·`get` 에 붙이는 조인 필드 — 저장하지 않는다.

    Agent 형태 봇(form='agent')은 부모 세션과 session_id 를 공유하므로 조인 결과가 **부모 주소**다 — 그 봇의 주소로
    내지 않는다(None). 조인이 present 가 아니면(없음·못 믿음) 역시 None."""
    if (form or "") == "agent":
        return {"native_name": None, "native_status": None}
    r = lookup(session_id, directory)
    if r["verdict"] != "present":
        return {"native_name": None, "native_status": None}
    return {"native_name": r["name"], "native_status": r["status"]}
