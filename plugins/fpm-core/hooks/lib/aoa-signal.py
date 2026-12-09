#!/usr/bin/env python3
"""aoa-signal.py — 봇 신호를 mq 직접 적재 대신 토픽으로 내는 단일 발행구 (prj3#Issue1322_4)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): 모든 프로젝트가 공유. cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «신호 토픽 이행»

왜: 사람이 할 일이 없는 봇 신호(매니저 미응답·비용·drift·배분 적체·LLM 게이트)를 `aoa-mq-enqueue.sh --alert` 로 사람 큐에 직접 넣으면
  큐가 신호 하수구가 된다(최근 2주 alert 105건 중 약 85건). 받는 곳·등급은 호출자가 아니라 **토픽 등록부**가 정한다 —
  호출자는 `publish(토픽, 본문)` 만 하고, log 면 원장 기록(digest 가 읽는다)·notify 면 구독한 세션에 다음 턴 1회 주입으로 간다.

호출:
  sig = importlib 로 이 파일을 불러 `sig.publish("fbot.inbox.stale", 본문, key=…, source=…)`  → 발행 id(예: pub-…)
  CLI: aoa-signal.py <토픽> --message M [--key K] [--source S] [--grade G]

계약:
  · 실패는 `SignalError` — 침묵하지 않는다(원장 없음 rc 4·거부 rc 3·인자 rc 2 …). 호출자가 «알림은 부가 기능» 이라 삼킬지 정한다
  · rc 5(일부 전달 실패)는 이벤트 자체는 원장에 기록된 것이라 실패가 아니다 — stderr 로 경고만
  · `--once` 를 항상 붙인다 — 같은 (토픽, key) 는 1회. key 를 안 주면 «본문 해시 + 시(時) 단위 버킷» — 같은 본문도 한 시간이 지나면
    새 이벤트다(날짜·id 가 없는 본문 — ex) 쿼터 소진 — 이 30일간 침묵으로 사라지지 않게). 재발할 수 있는 신호는 호출처가 key 에 식별자를 준다
  · 이미 발행된 (토픽, key) 는 성공이다 — 반환값은 발행 id 가 아니라 `dup-event`(호출자가 id 로 저장해도 토픽명이 새지 않게)
env(테스트 주입구): AOA_SIGNAL_CMD — 발행 명령 전체를 대체하는 실행 파일 1개(기본 mcp/aoa-mq/aoa-topic.py). 인자는 `publish <토픽> …` 그대로
"""
import hashlib
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _engine():
    """발행 엔진 경로 — 라이브 배치(…/hooks/lib → 3단 위) 먼저, 번들 배치(…/plugins/fpm-core/hooks/lib → mcp 는 5단 위 repo 루트)는 폴백.
    CLAUDE_DIR 이 있으면 그 아래만 쓴다(폴백 없음). 둘 다 없으면 라이브 경로를 돌려 «없음» 오류가 종전과 같다."""
    if os.environ.get("CLAUDE_DIR"):      # 명시된 루트는 폴백하지 않는다 — 격리 픽스처가 실엔진으로 새지 않게(재리뷰)
        return os.path.join(os.environ["CLAUDE_DIR"], "mcp", "aoa-mq", "aoa-topic.py")
    roots = []
    roots.append(os.path.dirname(os.path.dirname(HERE)))
    roots.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE)))))
    for r in roots:
        cand = os.path.join(r, "mcp", "aoa-mq", "aoa-topic.py")
        if os.path.exists(cand):
            return cand
    return os.path.join(roots[0], "mcp", "aoa-mq", "aoa-topic.py")


ENGINE = _engine()
DEFAULT_TIMEOUT = 30


class SignalError(RuntimeError):
    pass


def _argv(cmd=None):
    stub = cmd or os.environ.get("AOA_SIGNAL_CMD")
    if stub:
        return [stub]
    return [sys.executable, ENGINE]


def default_key(message: str, now: float = None) -> str:
    """본문 해시 + 시 단위 버킷 — 같은 본문은 한 시간 안에서만 같은 이벤트다."""
    hour = time.strftime("%Y%m%d%H", time.localtime(now if now is not None else time.time()))
    return "msg:" + hashlib.sha1(message.encode("utf-8", "replace")).hexdigest()[:16] + "@" + hour


def publish(topic: str, message: str, key: str = None, source: str = None, grade: str = None, prj: str = None,
            timeout: int = DEFAULT_TIMEOUT, cmd: str = None) -> str:
    """토픽 발행 → 발행 id. 실패는 SignalError. cmd = 이 호출만 발행 명령을 대체(기존 호출자의 스텁 주입구 호환용 — 테스트 전용)."""
    argv = _argv(cmd) + ["publish", topic, "--message", message, "--key", key or default_key(message), "--once"]
    if source:
        argv += ["--source", source]
    if grade:
        argv += ["--grade", grade]
    if prj:
        argv += ["--prj", prj]
    try:
        # 새 세션으로 띄워 시간 초과 시 자식까지 끊는다(호출자 — tick·hook — 이 멈추지 않게)
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, 9)
            except OSError:
                p.kill()
            p.communicate()
            raise SignalError(f"신호 발행 시간 초과({timeout}초): {topic}")
    except OSError as e:
        raise SignalError(f"신호 발행 실행 실패: {topic}: {e}")
    if p.returncode not in (0, 5):
        raise SignalError(f"신호 발행 실패 {topic} rc={p.returncode}: {(err or out).strip()[-200:]}")
    if p.returncode == 5:
        print(f"⚠️ aoa-signal: {topic} 일부 전달 실패(이벤트는 기록됨): {(err or '').strip()[-160:]}", file=sys.stderr)
    first = (out or "").strip().split()
    if not first:
        return ""
    # 이미 발행된 (토픽, key) 는 «<토픽> <key> — 이미 발행됨» 이라 첫 토큰이 id 가 아니라 토픽명이다 — id 로 오인하지 않게 구분한다
    if "이미 발행됨" in (out or "") and not first[0].startswith("pub-"):
        return "dup-event"
    return first[0]


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="봇 신호를 토픽으로 발행(prj3#Issue1322_4)")
    ap.add_argument("topic")
    ap.add_argument("--message", required=True)
    ap.add_argument("--key")
    ap.add_argument("--source")
    ap.add_argument("--grade")
    a = ap.parse_args(argv)
    try:
        print(publish(a.topic, a.message, key=a.key, source=a.source, grade=a.grade))
    except SignalError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
