#!/usr/bin/env python3
"""fbot-tick 단계 연속 실패 감시 — 같은 단계가 N tick 연속 rc≠0 이면 mq alert 1회 (prj3#Issue1392).

⚠️ 글로벌 SCAR 변경 가드 (Issue46): 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후 처리).

왜: tick 은 fail-soft 라 단계 실패가 로그에만 남는다. 2026-11-14 brew python 3.15 승격(PyYAML 없음) 뒤
  reap·sweep·watch --wake 가 10일간 rc=2 였는데 아무도 몰랐다(«watch --wake 실패» 415회). schedule-failwatch 는
  schedule 잡 원장만 보므로 launchd tick 은 감시 밖이었다.

계약:
  * stdlib 전용 — 필수 모듈이 깨진 인터프리터에서도 돌아야 한다(감시 대상이 바로 그 상태다). 3.10 문법 호환
  * 단계별 연속 길이를 상태 파일에 센다. rc 0 이면 그 단계 리셋(회복). 연속이 N 에 닿은 단계들은 **한 tick 에 묶음 1통**
  * 같은 연속 안에서는 재경보하지 않는다 — 회복 뒤 새 연속이 N 에 닿으면 다시 올린다
  * 경보 등록이 실패하면 표지를 남기지 않는다 → 다음 tick 이 다시 시도한다(fbot-registry-health 와 같은 규약)
  * 감시 자체의 실패는 tick 을 막지 않는다 — 호출부가 `|| true`

사용: fbot-tick-failwatch.py note --unit worker --results "enqueue=0 reap=2 …" [--state PATH] [--n N] [--detail TEXT]
  env  FBOT_TICK_FAIL_N(기본 3) · FBOT_TICK_FAILWATCH_STATE · FBOT_MQ_ENQUEUE(기본 aoa-mq-enqueue.sh)
"""
import argparse
import json
import os
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
DEFAULT_STATE = os.path.join(HOME, ".claude", "data", "fbot", ".tick-failstreak.json")
DEFAULT_ENQUEUE = os.path.join(HOME, ".claude", "mcp", "aoa-mq", "aoa-mq-enqueue.sh")


def parse_results(text):
    """`step=rc …` → {step: rc}. 형식이 어긋난 토큰은 버린다(감시가 tick 을 깨지 않는다)."""
    out = {}
    for tok in (text or "").split():
        k, sep, v = tok.partition("=")
        if sep and k:
            try:
                out[k] = int(v)
            except ValueError:
                continue
    return out


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def note(unit, results, state, n, detail=""):
    """상태 갱신 + 필요하면 경보. 반환: (경보한 단계 목록, 메시지 또는 None)."""
    now = int(time.time())
    data = load(state)
    streaks = data.setdefault(unit, {})
    due = []
    for step, rc in results.items():
        if rc == 0:
            streaks.pop(step, None)
            continue
        cur = streaks.get(step) or {"count": 0, "since": now, "alerted": False}
        cur["count"] = int(cur.get("count", 0)) + 1
        cur["last_rc"] = rc
        cur["last_at"] = now
        streaks[step] = cur
        if cur["count"] >= n and not cur.get("alerted"):
            due.append(step)
    msg = None
    if due:
        parts = ["%s rc=%s ×%d" % (s, streaks[s]["last_rc"], streaks[s]["count"]) for s in sorted(due)]
        msg = ("[fbot tick 연속 실패] %s tick 단계가 %d회 이상 연속 실패 — %s. fail-soft 라 tick 은 돌지만 "
               "배분 reap·sweep·재기상이 멈춘다. 로그 ~/Library/Logs/fbot/aoa-%s.out.log · 흔한 원인: plist 의 "
               "FBOT_PYTHON 인터프리터에 PyYAML 없음 → `bash ~/.claude/hooks/fbot-worker-plist.sh write all` 재생성 뒤 "
               "launchctl bootout/bootstrap (prj3#Issue1392)" % (unit, n, ", ".join(parts), unit))
        if detail:
            msg += " · " + detail
        helper = os.environ.get("FBOT_MQ_ENQUEUE") or DEFAULT_ENQUEUE
        try:
            r = subprocess.run([helper, "--message", msg, "--alert", "--source", "fbot-tick-failwatch"],
                               capture_output=True, text=True, timeout=30)
            sent = r.returncode == 0
            why = (r.stderr or r.stdout or "").strip()
        except (OSError, subprocess.SubprocessError) as exc:
            sent, why = False, str(exc)
        if sent:
            for s in due:
                streaks[s]["alerted"] = True
        else:
            print("⚠️ 연속 실패 경보 등록 실패 — 다음 tick 재시도: %s" % why[:200], file=sys.stderr)
            due = []
    if not streaks:
        data.pop(unit, None)
    save(state, data)
    return due, msg


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("note", help="이번 tick 의 단계별 rc 기록 · N 연속이면 mq alert 1회")
    p.add_argument("--unit", required=True)
    p.add_argument("--results", required=True, help='공백 구분 "step=rc"')
    p.add_argument("--state", default=os.environ.get("FBOT_TICK_FAILWATCH_STATE") or DEFAULT_STATE)
    p.add_argument("--n", type=int, default=int(os.environ.get("FBOT_TICK_FAIL_N") or 3))
    p.add_argument("--detail", default="")
    a = ap.parse_args(argv)
    due, _ = note(a.unit, parse_results(a.results), a.state, max(1, a.n), a.detail)
    open_ = load(a.state).get(a.unit, {})
    print("failwatch — 연속 실패 %s%s" % (
        ", ".join("%s×%d" % (k, v.get("count", 0)) for k, v in sorted(open_.items())) or "없음",
        " · 📣 경보 %s" % ",".join(due) if due else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
