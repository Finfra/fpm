#!/usr/bin/env python3
"""aoa-mq-awake.py — 사람이 돌아오면 쌓인 결정을 한 장의 폼으로 받는다 (prj3#Issue1322_5)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «부재 — human.awake (S5)»
  폼 계약 정본: ~/_git/___pm/_doc_arch/mq-decision-bundle-form.md (prj3 는 읽기만 — prj1#Issue738_3·_4)

왜: 수면·장시간 부재 중 쌓인 `[컨펌]` 결정은 5분 tick 재노출과 Discord 로만 닿았다. 사람이 돌아온 순간(sleep off · 유휴 임계 뒤 첫 프롬프트)을
  이벤트(`human.awake`)로 올리고, 그 구독자가 due 결정 전부를 폼 1장에 묶어 보여 준다. 재노출·Discord 는 그대로 둔다(사용자 결정 4).

사용법
  aoa-mq-awake.py fire --reason <sleep-off|idle|manual> [--json]
      쿨다운(AOA_AWAKE_COOLDOWN 초, 기본 600) 밖이면 `human.awake` 를 1회 발행한다(key = awake:<epoch> · --once).
      발행하면 aoa-topic 이 ① wait_on human.awake 항목을 resume(bind) ② 이 파일의 `form` 을 부른다(grade form, 암묵 구독).
      호출자: hooks/sleep-mode-trigger.sh (백그라운드 — 사용자 프롬프트를 막지 않는다)
  aoa-mq-awake.py form [--json]
      due 결정(Req anchor)을 모아 hub `POST /mq-decision-form` 에 1회 송신하고 응답 url 을 연다(delivered:true 면 열지 않음).
      hub 가 없으면 soft(rc 0) — 결정은 큐에 그대로라 /mq·재노출·Discord 가 받는다.
  aoa-mq-awake.py bundle [--json]
      송신 없이 입력 JSON(`mq-decision-bundle/1`)과 제외 사유만 낸다(진단용).

환경: AOA_MQ_DIR(큐) · HTM_SERVER_PORT(hub 포트, 기본 9876) · AOA_AWAKE_COOLDOWN · AOA_AWAKE_OPEN_CMD(기본 macOS open) · AOA_TOPIC_*(엔진 격리)
exit: 0 성공·soft 건너뜀 · 1 폼 송신 실패(hub 가 거부) · 2 인자 · 그 외 = aoa-topic publish 의 rc
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANCHOR_RE = re.compile(r"^prj[0-9A-Za-z]+#Req\d+$")
TOPIC = "human.awake"
SCHEMA = "mq-decision-bundle/1"
COOLDOWN_DEFAULT = 600
TITLE_MAX, ASK_MAX, MESSAGE_MAX = 64, 140, 300


def mq_dir() -> Path:
    v = os.environ.get("AOA_MQ_DIR")
    return Path(v) if v else Path.home() / ".claude" / "data" / "aoa" / "mq"


def hub_base() -> str:
    return f"http://127.0.0.1:{os.environ.get('HTM_SERVER_PORT') or '9876'}"


def judge_items() -> list:
    """«사람 결정 대기» 판정은 판정 함수 한 곳(06 «판정 함수») — 여기서 다시 세지 않는다."""
    r = subprocess.run([sys.executable, str(HERE / "aoa-mq-judge.py"), "waiting-human", "--json"],
                       capture_output=True, text=True, env=os.environ, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"판정 함수 실패 rc={r.returncode}: {(r.stderr or r.stdout).strip()[-200:]}")
    return json.loads(r.stdout).get("items") or []


def _options(raw) -> list:
    out = []
    if isinstance(raw, list):
        for o in raw[:4]:
            if isinstance(o, dict) and str(o.get("label") or "").strip():
                x = {"label": str(o["label"]).strip()}
                if o.get("recommended") and not any(y.get("recommended") for y in out):
                    x["recommended"] = True
                out.append(x)
    return out


def build_bundle():
    """(입력 JSON, 제외 사유 목록). 폼에 싣는 것은 due 이면서 Req anchor 를 가진 항목뿐 — anchor 가 있어야 decide 가 닫는다.
    `on_response` 가 있는 항목은 «승인 뒤 실행» 이 따라붙는 결정이라 폼에서 뺀다(`needs-launch`) — 결정 기록만 하고 launch 하지 않는
    묶음 폼 경로로 닫으면 실행이 영영 안 일어난다. `/mq` [진행] 경로가 받는다."""
    qdir = mq_dir() / "queue"
    decisions, excluded = [], []
    for j in judge_items():
        if j.get("state") != "due":
            continue
        iid, anchor = j["id"], j.get("anchor")
        if not j.get("kinds"):       # 판정 함수는 사람 결정이 아닌 due 항목(일반 리마인더·알림)도 items 에 싣는다 — 결정 폼에는 «사람 결정 대기» 만
            excluded.append({"id": iid, "reason": "not-human-decision"})
            continue
        if not (isinstance(anchor, str) and ANCHOR_RE.match(anchor)):
            excluded.append({"id": iid, "reason": "anchor-not-req"})
            continue
        try:
            it = json.loads((qdir / f"{iid}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            excluded.append({"id": iid, "reason": "not-found"})
            continue
        if it.get("status") != "due":     # 판정 함수는 예약 시각이 지난 pending 도 due 로 세지만 hub 는 저장 status == due 만 받는다 — 다음 tick 의 승격을 기다린다
            excluded.append({"id": iid, "reason": "not-due"})
            continue
        if it.get("on_response"):
            excluded.append({"id": iid, "reason": "needs-launch"})
            continue
        d = {"id": iid, "anchor": anchor}
        title, ask = str(it.get("title") or "").strip(), str(it.get("ask") or "").strip()
        if title:
            d["title"] = title[:TITLE_MAX]
        else:
            d["message"] = " ".join(str(it.get("message") or j.get("message") or "").split())[:MESSAGE_MAX] or iid
        if ask:
            d["ask"] = ask[:ASK_MAX]
        opts = _options(it.get("options"))
        if opts:
            d["options"] = opts
        if isinstance(j.get("age_h"), (int, float)):
            d["age_h"] = j["age_h"]
        decisions.append(d)
    return {"schema": SCHEMA, "source": TOPIC, "decisions": decisions}, excluded


def _open_url(url: str) -> bool:
    cmd = os.environ.get("AOA_AWAKE_OPEN_CMD") or ("open" if sys.platform == "darwin" else "xdg-open")
    try:
        subprocess.Popen([cmd, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError as e:
        print(f"⚠️ aoa-awake: 폼을 열지 못함({cmd}): {e} — url {url}", file=sys.stderr)
        return False


def emit(a, obj):
    if a.json:
        print(json.dumps(obj, ensure_ascii=False))
    else:
        print(" ".join(f"{k}={v}" for k, v in obj.items() if not isinstance(v, (list, dict))))


def cmd_bundle(a):
    bundle, excluded = build_bundle()
    print(json.dumps({"bundle": bundle, "excluded": excluded}, ensure_ascii=False, indent=None if a.json else 2))
    return 0


def cmd_form(a):
    if os.environ.get("AOA_MQ_DIR") and not os.environ.get("AOA_MQ_CWD"):
        # 큐 소유 cwd 는 tick(`${AOA_MQ_CWD:-$HOME/.claude}`)과 hub(`queue_owner_cwd()` — AOA_MQ_CWD, 없으면 MQ_DIR 세 단계 위)가 각자 풀고,
        # 기본값일 때만 같다. 답 파일이 떨어지는 inbox 폴더가 cwd 로 정해지므로 갈리면 답이 영영 소비되지 않는다 — «AOA_MQ_DIR 단독 변경 미지원»
        print("⚠️ aoa-awake: AOA_MQ_DIR 만 바뀌고 AOA_MQ_CWD 가 없다 — tick 과 hub 의 큐 소유 cwd 가 갈릴 수 있다(미지원)", file=sys.stderr)
    bundle, excluded = build_bundle()
    n = len(bundle["decisions"])
    if n == 0:
        emit(a, {"ok": True, "count": 0, "detail": "폼에 실을 결정 없음", "excluded": len(excluded)})
        return 0
    req = urllib.request.Request(hub_base() + "/mq-decision-form", data=json.dumps(bundle, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            resp = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        emit(a, {"ok": False, "count": n, "detail": f"hub 거부 HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:160]}"})
        return 1
    except (urllib.error.URLError, OSError, ValueError) as e:
        # hub 부재는 soft — 결정은 큐에 그대로라 /mq·재노출·Discord 가 받는다(이 폼은 «더하는» 경로다)
        emit(a, {"ok": True, "count": n, "detail": f"hub 미가용 — 폼 건너뜀 ({str(e)[:80]})"})
        return 0
    url, opened = resp.get("url"), False
    if resp.get("count") and url and not resp.get("delivered"):
        opened = _open_url(hub_base() + url if str(url).startswith("/") else str(url))
    emit(a, {"ok": True, "count": resp.get("count", n), "sent": n, "delivered": bool(resp.get("delivered")), "opened": opened,
             "ask_id": resp.get("ask_id") or "", "excluded_hub": len(resp.get("excluded") or [])})
    return 0


def cmd_fire(a):
    mq = mq_dir()
    stamp = mq / ".last-awake-fired"
    now = int(time.time())
    cooldown = int(os.environ.get("AOA_AWAKE_COOLDOWN") or COOLDOWN_DEFAULT)
    prev = None
    try:
        prev = stamp.read_text().strip()
        if not a.force and now - int(prev) < cooldown:
            emit(a, {"ok": True, "skipped": "cooldown", "since_s": now - int(prev)})
            return 0
    except (OSError, ValueError):
        prev = None
    mq.mkdir(parents=True, exist_ok=True)
    stamp.write_text(str(now))                       # 발행 전에 선점 — 동시에 뜬 두 훅이 둘 다 발행하지 않게
    argv = [sys.executable, str(HERE / "aoa-topic.py"), "publish", TOPIC, "--message", f"human.awake — {a.reason}",
            "--key", f"awake:{now}", "--once", "--source", f"awake:{a.reason}"]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, env=os.environ, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as e:
        r = subprocess.CompletedProcess(argv, 127, "", str(e))
    if r.returncode != 0:                            # rc 5(일부 전달 실패)도 포함 — aoa-topic 이 once 선점을 풀어 재시도를 허용하므로 쿨다운도 푼다
        try:                                         # 발행 실패 — 선점을 되돌려 다음 시도가 막히지 않게 한다
            stamp.write_text(prev) if prev else stamp.unlink()
        except OSError:
            pass
        detail = (r.stderr or r.stdout).strip()[-200:]
        print(f"{time.strftime('%F %T')} fire {a.reason} 실패 rc={r.returncode}: {detail}", file=sys.stderr)   # 훅이 .awake-fire.err 로 받는다
        emit(a, {"ok": False, "rc": r.returncode, "detail": detail})
        return r.returncode
    emit(a, {"ok": True, "fired": a.reason, "key": f"awake:{now}", "rc": r.returncode})
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="aoa-mq-awake.py", description="human.awake — 돌아오면 결정 묶음 폼 1회 (prj3#Issue1322_5)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("fire")
    s.add_argument("--reason", required=True, choices=("sleep-off", "idle", "manual"))
    s.add_argument("--force", action="store_true", help="쿨다운 무시(수동 점검용)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_fire)
    s = sub.add_parser("form")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_form)
    s = sub.add_parser("bundle")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_bundle)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except RuntimeError as e:
        print(f"❌ aoa-awake: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
