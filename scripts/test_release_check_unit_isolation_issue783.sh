#!/usr/bin/env bash
# Issue783 O4 — release-check 스테이지 1(hub test_*.py 전수)이 운영 hub 상태 폴더를 오염시키지 않는다.
#   실측 (jm4 2026-12-07): `bash sh/release-check.sh` 1회에 운영 /tmp/___pm/claude-htm-server/server.log 로
#   테스트 로그 204줄이 흘러들었다. 테스트가 server 모듈을 import 하면 STATE_DIR(pid·tokens·sessions·log)과
#   DATA_HUB_DIR(hook-feed)이 운영 경로로 잡힌다 — 격리 변수 FPM_TMP_ROOT 없이 돌았기 때문.
#   기대: 스테이지 1 은 실행마다 새 임시 FPM_TMP_ROOT 아래에서 테스트를 돌리고 끝나면 지운다.
# 판정: A 정적 — 스테이지 1 루프가 FPM_TMP_ROOT 를 준다 · B 동적 — 그 변수로 대표 테스트를 돌리면 운영 log 가 자라지 않는다
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RC="$REPO/sh/release-check.sh"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); echo "  ok   $*"; }
fail() { FAIL=$((FAIL+1)); echo "  FAIL $*"; }

# ── A 정적: 스테이지 1 블록(“스테이지 1” ~ “스테이지 2” 사이)에 격리 변수 ──
blk="$(awk '/스테이지 1:/{f=1} /스테이지 2:/{f=0} f' "$RC")"
if printf '%s' "$blk" | grep -q 'FPM_TMP_ROOT='; then ok "A① 스테이지 1 이 FPM_TMP_ROOT 를 준다"; else fail "A① 스테이지 1 에 FPM_TMP_ROOT 없음 — 운영 상태 폴더로 돈다"; fi
if printf '%s' "$blk" | grep -qE 'mktemp'; then ok "A② 격리 폴더는 실행마다 새로 만든다(mktemp)"; else fail "A② mktemp 없음 — 고정 경로 격리는 실행 간 잔재를 공유한다"; fi
if printf '%s' "$blk" | grep -qE 'rm -rf "\$UNIT_TMP"'; then ok "A③ 끝나면 격리 폴더를 지운다"; else fail "A③ 격리 폴더 정리 없음"; fi

# ── B 동적: 격리 변수로 대표 테스트를 돌리면 운영 log 가 자라지 않는다 ──
. "$REPO/sh/fbot-python.sh"
fbot_resolve_python || { fail "B python 해석 실패"; echo "PASS=$PASS FAIL=$FAIL"; exit 1; }
PROD_LOG="$(env -u FPM_TMP_ROOT "${FBOT_PY_ARGV[@]}" -c 'import sys; sys.path.insert(0, sys.argv[1]); import server; print(server.STATE_DIR + "/server.log")' "$REPO/plugins/fpm-core/services/hub" 2>/dev/null | tail -1)"
before=$(wc -c < "$PROD_LOG" 2>/dev/null || echo 0)
T="$(mktemp -d)"
( cd "$REPO" && FPM_TMP_ROOT="$T" "${FBOT_PY_ARGV[@]}" plugins/fpm-core/services/hub/test_ask_pending_issue452.py >/dev/null 2>&1 ); trc=$?
after=$(wc -c < "$PROD_LOG" 2>/dev/null || echo 0)
[ "$trc" -eq 0 ] && ok "B① 격리 변수 아래에서도 대표 테스트 PASS" || fail "B① 대표 테스트 rc=$trc (격리가 테스트를 깨뜨림)"
[ "$after" -eq "$before" ] && ok "B② 운영 server.log 무변화 ($PROD_LOG)" || fail "B② 운영 server.log 가 $((after-before))B 자람"
ls "$T"/*/server.log >/dev/null 2>&1 && ok "B③ 테스트 로그는 격리 폴더로 간다" || fail "B③ 격리 폴더에 server.log 없음"
rm -rf "$T"

echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
