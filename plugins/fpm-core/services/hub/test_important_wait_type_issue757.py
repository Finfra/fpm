#!/usr/bin/env python3
# test_important_wait_type_issue757.py — Issue757 회귀 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). server.py 중요 이벤트 R2(⏳ 응답 정체)가
#   **묻는 것이 있는** 대기에만 발화하는지 검증한다.
#
# 왜 이 테스트가 필요한가 — Claude Code CLI(터미널·Orca)는 턴이 끝나고 60초 입력이 없으면
#   Notification(notification_type=idle_prompt)을 쏜다. 생산 훅(~/.bin/claude_hook_noti.sh)은
#   prj3#Issue365 계약대로 이것을 «준비»(묻는 것 없음)로 다루지만, R2 는 event=="Notification"
#   전부를 «응답 N분 대기, 요청 필요» 로 판정해 칩이 갈렸다(2026-11-14 실측: common 316분·
#   fBoard·fGoogleSheet·fSnippet 101분 — 전부 origin=terminal, ask 없음). VSCode 확장은
#   idle_prompt 를 쏘지 않아 VSCode 세션에선 재현되지 않았다.
#
# 실행: python3 plugins/fpm-core/services/hub/test_important_wait_type_issue757.py
# exit: 0=전부 PASS, 1=하나 이상 FAIL
"""R2 응답 대기 판정 — notification_type 분기(Issue757) 단위 테스트."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}{(' — ' + detail) if detail else ''}")


compute = server.Handler._compute_important_events
CWD = "/tmp/prjW"


def r2(feed_item):
    now = time.time()
    sess = {"cwd": CWD, "sid": "S1", "origin": "terminal", "updated_age": 400,
            "url": "/s/h/S1?token=T", "name": "prjW"}
    item = {"cwd": CWD, "name": "prjW", "ts": now - (server.IMPORTANT_RESPONSE_WAIT_SEC + 120),
            "id": "F1"}
    item.update(feed_item)
    evs = compute(None, [sess], [], [item], [])
    return [e for e in evs if e.get("icon") == "⏳"]


def main():
    print("[1] 묻는 것 없는 Notification 은 R2 미발화")
    check("idle_prompt → 칩 없음", r2({"event": "Notification", "notification_type": "idle_prompt"}) == [])
    check("notification_type 없음(구 피드·Issue365 «준비») → 칩 없음",
          r2({"event": "Notification"}) == [])
    check("auth_success → 칩 없음", r2({"event": "Notification", "notification_type": "auth_success"}) == [])
    check("agent_completed → 칩 없음", r2({"event": "Notification", "notification_type": "agent_completed"}) == [])

    print("[2] 묻는 것이 있는 대기는 R2 발화")
    for t in ("permission_prompt", "elicitation_dialog", "elicitation_url_dialog", "agent_needs_input"):
        check(f"{t} → 칩 1", len(r2({"event": "Notification", "notification_type": t})) == 1)
    check("AskUserQuestion 이벤트 → 칩 1", len(r2({"event": "AskUserQuestion"})) == 1)

    print("[3] 판정 단일 지점 — _feed_is_response_wait")
    f = getattr(server, "_feed_is_response_wait", None)
    check("server._feed_is_response_wait 존재", callable(f))

    print("[4] /hook-event 가 notification_type 을 피드 항목에 보존")
    src = open(server.__file__, encoding="utf-8").read()
    body = src[src.index("def _handle_hook_event"):]
    body = body[:body.index("with feed_lock")]
    check("_handle_hook_event 가 notification_type 저장", '"notification_type"' in body)

    print(f"\n결과: {PASS} PASS / {FAIL} FAIL")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
