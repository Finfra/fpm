#!/usr/bin/env bash
# fpm-board-runner.test.sh — board-runner-pid-guard 회귀 픽스처 (Issue727 · Issue142)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 테스트는 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT:
#   ~/.claude/_doc_arch/board.md. 절차: ~/.claude/rules/global-scar-change-rules.md
#
# 회귀 차단 — (0) 제어 플래그 폴링(Issue1199): 시그널 없는 OS(Windows python)에서 hub _board_signal()
#   이 남기는 <TMP_ROOT>/board-ctl/<pid>.refresh 를 runner 가 iter 마다(대기 중 포함) 확인해 즉시 갱신하고
#   처리 후 지운다 — USR1 시그널 경로는 공존. (1) worker 없는 보드(infinite heartbeat)는 worker_pid 가 키 부재·null·'None'
#   문자열 어느 쪽이어도 첫 iter 후 status=done 으로 가지 않는다 (Issue142: 과거 'None'
#   으로 읽혀 heartbeat 가 즉시 파괴됨). 대조군 — 살아 있는 worker 는 running 유지, 죽으면 done.
#   (2) 기동 시 register-doc 은 BOARD_HUB_URL 로 간다 — 운영 hub(9876) 무접촉 (Issue727 격리).
# 실행: bash ~/.claude/agents/fpm-board-runner.test.sh
#   BOARD_RUNNER=<경로> 로 대상 스크립트를 바꿀 수 있다 (red 확인용 변형본)

set -uo pipefail
SELFDIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SUT="${BOARD_RUNNER:-$SELFDIR/fpm-board-runner.sh}"
# shellcheck source=/dev/null
source "$SELFDIR/fpm-board-test-lib.sh"

export BOARD_POLICY="$TL_TMP/none.policy.yml"   # 부재 → 스크립트 기본값 (운영 정책 무접촉)
hub_stub_start "$TL_TMP/hub.log" || exit 1
export BOARD_HUB_URL="$HUB_STUB_URL"
unset INTERVAL
# 플래그 폴링 격리 (Issue1199) — hub _tmp_root() 규칙: FPM_TMP_ROOT 가 있으면 그 자체가 루트(___pm 미부가)
export FPM_TMP_ROOT="$TL_TMP/tmproot"
CTL="$FPM_TMP_ROOT/board-ctl"

# start_runner <name> <worker_pid 줄(빈 문자열이면 키 부재)> — RUNNER_PID·DF 설정
start_runner() {
  local name="$1" wline="$2"
  DF="$TL_TMP/$name.dash.yaml"
  {
    echo "title: $name"
    echo "status: init"
    [ -n "$wline" ] && echo "$wline"
    echo "widgets:"
    echo "- id: tick"
    echo "  type: text"
    # dynamic_eval 은 python subprocess(shell=True) 로 돈다 — Windows 에서는 cmd.exe 라 «/tmp/…» 경로와 «;» 가 안 통한다(Issue770).
    #   양쪽 셸이 같게 읽는 단일 리다이렉트 + 네이티브 경로(C:/…)로 쓴다
    echo "  dynamic_eval: \"echo x >> $(npath "$TL_TMP")/$name.iter\""
  } > "$DF"
  DATA_FILE="$DF" TOPIC="$name" WIN_NAME="_$name" INTERVAL="${RUN_INTERVAL:-0.2}" \
    bash "$SUT" > "$TL_TMP/$name.log" 2>&1 &
  RUNNER_PID=$!
  tl_track "$RUNNER_PID"
}
iters() { [ -f "$TL_TMP/$1.iter" ] && wc -l < "$TL_TMP/$1.iter" | tr -d ' ' || echo 0; }
iters_ge() { [ "$(iters "$1")" -ge "$2" ]; }
# running_now — runner 생존 + status=running. 러너 write_data 는 truncate 후 쓰므로 iter 직후
#   단발 읽기는 빈 파일을 볼 수 있다(Issue804 플래키) → 판정은 wait_until 로 폴링한다
running_now() { alive "$RUNNER_PID" && [ "$(yget "$DF" "d.get('status')")" = "running" ]; }

# ── (1) worker 없는 보드 3표본 — 3 iter 이상 돌고도 running 이어야 한다 ──
echo "[pid-guard] worker 없는 보드는 heartbeat 를 유지한다"
for sample in "absent|" "null|worker_pid: null" "None|worker_pid: None"; do
  name="hb-${sample%%|*}"
  start_runner "$name" "${sample#*|}"
  wait_until 10 iters_ge "$name" 3
  if wait_until 3 running_now; then
    ok "$name → iter $(iters "$name") 후에도 running"
  else
    ng "$name → heartbeat 파괴 (iter $(iters "$name"), status=$(yget "$DF" "d.get('status')"))"
  fi
  kill -TERM "$RUNNER_PID" 2>/dev/null
  wait_until 5 dead "$RUNNER_PID"
  check "$name → TERM 후 stopped" "stopped" "$(yget "$DF" "d.get('status')")"
done

# ── 대조군 — worker_pid 가 실제 PID 면 생존 감시가 동작해야 한다 ──
echo "[pid-guard] 대조군 — 실 worker 생존 감시"
sleep 30 & WORKER=$!
tl_track "$WORKER"
start_runner "live" "worker_pid: $WORKER"
wait_until 10 iters_ge live 2
if wait_until 3 running_now; then
  ok "live worker → running"
else
  ng "live worker → running (status=$(yget "$DF" "d.get('status')"))"
fi
kill -KILL "$WORKER" 2>/dev/null; wait "$WORKER" 2>/dev/null
if wait_until 5 dead "$RUNNER_PID"; then
  check "worker 사망 → done" "done" "$(yget "$DF" "d.get('status')")"
else
  ng "worker 사망 후에도 runner 가 종료하지 않음"
fi

# ── (2) register-doc 은 BOARD_HUB_URL 로 간다 ──
echo "[isolation] hub 등록 경로"
if grep -q "^/register-doc .*hb-absent.dash.yaml" "$TL_TMP/hub.log"; then
  ok "register-doc → 주입한 BOARD_HUB_URL 스텁 수신"
else
  ng "register-doc 이 BOARD_HUB_URL 로 오지 않음 (운영 hub 로 샜을 수 있음)"
fi

# ── (3) 제어 플래그 폴링 (Issue1199 · prj1#Issue663_8) ──
#   INTERVAL=30 — 폴링 없이는 30초 뒤에야 다음 iter. 플래그 후 iter 가 늘어야 한다.
echo "[ctl-flag] board-ctl/<pid>.refresh 폴링"
RUN_INTERVAL=30 start_runner "ctl" ""
wait_until 10 iters_ge ctl 1
base=$(iters ctl)
mkdir -p "$CTL"
touch "$CTL/$RUNNER_PID.refresh"
if wait_until 4 iters_ge ctl $((base + 1)); then
  ok "refresh 플래그 → 즉시 1 iter (대기 30초 무시)"
else
  ng "refresh 플래그 무반응 (iter $(iters ctl), base $base)"
fi
if wait_until 3 test ! -e "$CTL/$RUNNER_PID.refresh"; then
  ok "처리 후 플래그 삭제"
else
  ng "처리한 refresh 플래그가 남음"
fi
# 대조 1 — 타 pid 플래그는 건드리지 않고 반응하지 않는다
base=$(iters ctl)
touch "$CTL/999999.refresh"
sleep 2.5
check "타 pid 플래그 → 무반응" "$base" "$(iters ctl)"
if [ -e "$CTL/999999.refresh" ]; then ok "타 pid 플래그 보존"; else ng "타 pid 플래그를 지움"; fi
# 대조 2 — remove 는 supervisor 몫: runner 는 살아 있고 status=running 유지 (hub 는 remove 를 supervisor pid 로만 보낸다)
touch "$CTL/$RUNNER_PID.remove"
sleep 2.5
if running_now; then ok "remove 플래그는 runner 를 종료시키지 않음"; else ng "remove 플래그로 runner 종료/상태 변화"; fi
# 대조 3 — 시그널 경로 공존: USR1 도 여전히 즉시 갱신
base=$(iters ctl)
kill -USR1 "$RUNNER_PID"
if wait_until 4 iters_ge ctl $((base + 1)); then
  ok "SIGUSR1 경로 회귀 — 즉시 갱신"
else
  ng "SIGUSR1 경로 무반응 (iter $(iters ctl), base $base)"
fi
kill -TERM "$RUNNER_PID" 2>/dev/null
wait_until 5 dead "$RUNNER_PID"

# 경로 계약 — hub _tmp_root() 와 같은 해석(override 무가공 · 미설정 시 /tmp/___pm)
echo "[ctl-flag] 임시 루트 해석 = hub _tmp_root()"
resolve() { # resolve [FPM_TMP_ROOT 값] — runner 가 쓰는 board-ctl 경로 (SELFTEST 로 source)
  ( if [ "$#" -gt 0 ]; then export FPM_TMP_ROOT="$1"; else unset FPM_TMP_ROOT; fi
    export MSYS2_ENV_CONV_EXCL=FPM_TMP_ROOT   # Git Bash 가 «/x/y» 를 «X:/y» 로 바꿔 넘기는 것을 막는다 — override 무가공 계약(Issue770)
    RUNNER_SELFTEST=1 DATA_FILE=/dev/null TOPIC=t WIN_NAME=w BOARD_POLICY=/dev/null
    export RUNNER_SELFTEST DATA_FILE TOPIC WIN_NAME BOARD_POLICY
    source "$SUT" >/dev/null 2>&1; printf '%s' "${BOARD_CTL_DIR:-}" )
}
check "override → <root>/board-ctl (___pm 미부가)" "/x/y/board-ctl" "$(resolve /x/y)"
pcheck "미설정 → /tmp/___pm/board-ctl (POSIX · Windows 는 임시 디렉토리)" "/tmp/___pm/board-ctl" "$(resolve)"
HUB_SERVER="${HUB_SERVER:-$HOME/_git/___pm/plugins/fpm-core/services/hub/server.py}"
if [ -f "$HUB_SERVER" ]; then
  hub_root=$(MSYS2_ENV_CONV_EXCL=FPM_TMP_ROOT FPM_TMP_ROOT=/x/y python3 "$HUB_SERVER" --print-tmp-root 2>/dev/null)
  check "hub --print-tmp-root(override) 와 일치" "$hub_root/board-ctl" "$(resolve /x/y)"
  hub_root=$(env -u FPM_TMP_ROOT python3 "$HUB_SERVER" --print-tmp-root 2>/dev/null)
  check "hub --print-tmp-root(기본) 와 일치" "$hub_root/board-ctl" "$(resolve)"
fi

echo
echo "결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ] || exit 1
