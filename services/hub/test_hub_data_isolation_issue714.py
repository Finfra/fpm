#!/usr/bin/env python3
# test_hub_data_isolation_issue714.py — Issue714 회귀 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). FPM_TMP_ROOT 로 격리 기동한 hub 가 hub 상태 파일
#   (htm-registry·dash-registry·tombstone·hook-feed·ask-pending)을 **임시 루트 아래**에 쓰는지 검증한다.
#
#   배경: `_tmp_root()` 만 FPM_TMP_ROOT 를 보고 `DATA_HUB_DIR`(server)·`ASK_PENDING`(ask)은
#   실행 위치 기준 `<repo>/data/hub` 로 고정이었다. 번들 경로로 격리 hub 를 띄우면
#   `plugins/fpm-core/data/hub/htm-registry.json` 이 생겨 작업트리를 오염시켰다(2026-11-02 실측).
#
# 실행: python3 services/hub/test_hub_data_isolation_issue714.py
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


PROBE = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
import server, ask, hub_core
print(json.dumps({
    "repo": hub_core.HUB_REPO_ROOT,
    "data_hub": server.DATA_HUB_DIR,
    "htm": server.HTM_REGISTRY,
    "dash": server.DASH_REGISTRY,
    "htm_cleared": server.HTM_CLEARED,
    "dash_cleared": server.DASH_CLEARED,
    "live_dismissed": server.LIVE_DISMISSED,
    "hook_feed": server.HOOK_FEED_FILE,
    "ask_pending": ask.ASK_PENDING,
    "core": hub_core.hub_data_dir() if hasattr(hub_core, "hub_data_dir") else None,
}))
"""


def probe(env_tmp):
    env = dict(os.environ)
    env.pop("FPM_TMP_ROOT", None)
    if env_tmp is not None:
        env["FPM_TMP_ROOT"] = env_tmp
    out = subprocess.run([sys.executable, "-c", PROBE, HERE], env=env,
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        print(out.stderr[-800:])
        return None
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    sandbox = tempfile.mkdtemp(prefix="issue714-")

    # --- 1. 격리: FPM_TMP_ROOT 아래로 ---
    d = probe(sandbox)
    check("격리: probe 실행", d is not None)
    if d:
        keys = ["data_hub", "htm", "dash", "htm_cleared", "dash_cleared", "live_dismissed", "hook_feed", "ask_pending"]
        for k in keys:
            check(f"격리: {k} 가 FPM_TMP_ROOT 아래", d[k].startswith(sandbox + os.sep))
        repo_hub = os.path.join(d["repo"], "data", "hub")
        check("격리: 어떤 경로도 <repo>/data/hub 아래가 아니다",
              not any(d[k].startswith(repo_hub) for k in keys))
        check("격리: 판정 단일 지점 hub_core.hub_data_dir() == server.DATA_HUB_DIR", d["core"] == d["data_hub"])
        check("격리: ask-pending 도 같은 폴더", os.path.dirname(d["ask_pending"]) == d["data_hub"])

    # --- 2. 운영: FPM_TMP_ROOT 없으면 종전 그대로 <repo>/data/hub ---
    p = probe(None)
    check("운영: probe 실행", p is not None)
    if p:
        repo_hub = os.path.join(p["repo"], "data", "hub")
        check("운영: DATA_HUB_DIR == <repo>/data/hub (바이트 동일 경로)", p["data_hub"] == repo_hub)
        check("운영: ask-pending == <repo>/data/hub/ask-pending.json", p["ask_pending"] == os.path.join(repo_hub, "ask-pending.json"))
        check("운영: htm-registry == <repo>/data/hub/htm-registry.json", p["htm"] == os.path.join(repo_hub, "htm-registry.json"))

    print(f"\n{PASS} passed, {FAIL} failed")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
