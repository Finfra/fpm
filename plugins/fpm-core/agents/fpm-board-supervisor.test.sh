#!/usr/bin/env bash
# fpm-board-supervisor.test.sh — worker_busy / worker_ready / detect_sentinel 회귀 픽스처
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 테스트는 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT:
#   ~/.claude/_doc_arch/board.md. 절차: ~/.claude/rules/global-scar-change-rules.md
#
# 회귀 차단 — (1) busy-detection: idle 샘플('✻ Cogitated for Ns')이 busy 로 판정되거나,
#   장기 Bash 대기('Waiting…'·'shell still running')가 idle 로 판정되면 실패.
#   ⏵⏵(Issue93)→✻(Issue98 D4)→장기Bash(Issue101 D6) busy 판정 회귀 패턴 차단.
#   (2) detect_sentinel: Issue100 파일 sentinel + Issue102 WAITING 질문 파싱 —
#   .done/.waiting/.withdrawn 폴링·.done 우선순위·.waiting 의 'WAITING\t<질문>' 파싱.
#   (3) 제어 플래그 폴링(Issue1199): 시그널 없는 OS(Windows python)의 hub _board_signal() 이 남기는
#   <TMP_ROOT>/board-ctl/<pid>.remove 를 대기 중 폴링해 SIGUSR2 와 같은 graceful_remove 경로로 보낸다
#   (이중 진입 가드 Issue88 H4 유지 · 처리 전 플래그 삭제 · 시그널 트랩 공존).
# 실행: bash ~/.claude/agents/fpm-board-supervisor.test.sh

set -uo pipefail
SELFDIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

# supervisor.sh 를 SELFTEST 모드로 source — 함수만 로드, main loop 미진입.
export SUPERVISOR_SELFTEST=1
export OUT_DIR="/tmp/sv-selftest"
export QUEUE_FILE="$OUT_DIR/queue.yaml"
export TOPIC="selftest"
mkdir -p "$OUT_DIR"
: > "$QUEUE_FILE"
# 제어 플래그 격리 (Issue1199) — hub _tmp_root() 규칙: FPM_TMP_ROOT 가 있으면 그 자체가 루트(___pm 미부가)
export FPM_TMP_ROOT="/tmp/sv-selftest-ctl.$$"
trap 'rm -rf "$FPM_TMP_ROOT"' EXIT
# shellcheck source=/dev/null
source "$SELFDIR/fpm-board-supervisor.sh"

PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
ng() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; }

# ── worker_busy: idle 코퍼스 — 전부 idle 판정 의무 (Issue98 D4 핵심) ──
echo "[worker_busy] idle 코퍼스 (busy 오판 시 no-sentinel escalation 영구 차단)"
IDLE_COGITATED='✻ Cogitated for 17s
╭──────────────────╮
│ ❯                │
╰──────────────────╯
  ⏵⏵ bypass permissions on (shift+tab to cycle)'
IDLE_COMPACTING='✻ Compacting conversation…
╭──────────────────╮
│ ❯                │
╰──────────────────╯'
IDLE_PLAIN='╭──────────────────╮
│ ❯ 무엇을 도와드릴까요?  │
╰──────────────────╯
  ⏵⏵ bypass permissions on (shift+tab to cycle)'
for name in IDLE_COGITATED IDLE_COMPACTING IDLE_PLAIN; do
  if worker_busy "${!name}"; then ng "$name → busy 오판 (idle 이어야 함)"; else ok "$name → idle"; fi
done

# ── worker_busy: busy 코퍼스 — 전부 busy 판정 의무 ──
echo "[worker_busy] busy 코퍼스"
BUSY_ESC='✻ Working… (esc to interrupt)
  ↓ 2.1k tokens'
BUSY_KR='작업 중… (esc 로 중단)'
BUSY_RUN='Running… tokens·1.2k'
# Issue101 D6: 장기 Bash 대기 — 입력창 박스가 보여도 busy 여야 한다. sleep 150 류 정상
#   장기 작업을 idle 로 오판해 조기 no-sentinel 실패하던 버그. ✻ 글리프는 단독 매칭
#   금지(D4 회귀) — 'Waiting…'·'shell still running' 동반 토큰으로만 busy 판정.
BUSY_WAITING='⏺ Bash(mkdir -p /tmp/dash-test7 && sleep 150)
  ⎿ Waiting…
╭──────────────────╮
│ ❯                │
╰──────────────────╯
  ✻ Crunched for 15s · 1 shell still running
  ⏵⏵ bypass permissions on (shift+tab to cycle)'
BUSY_SHELL='✻ Crunching…
╭──────────────────╮
│ ❯                │
╰──────────────────╯
  2 shells still running
  ⏵⏵ bypass permissions on (shift+tab to cycle)'
# Issue1203 ①: 현 TUI 작업 중 줄 '· Boondoggling… (10s · ↓ N tokens)' — 'esc to interrupt'
#   가 사라져 BUSY_RE 가 못 잡던 형태. 입력창 박스가 함께 보이므로 idle 오판 → 중복 주입.
BUSY_SPINNER='· Boondoggling… (10s · ↓ 1.2k tokens)
╭──────────────────╮
│ ❯                │
╰──────────────────╯
  ⏵⏵ bypass permissions on (shift+tab to cycle)'
BUSY_SPINNER_MIN='✻ Crunching… (1m 5s · ↑ 842 tokens)
╭──────────────────╮
│ ❯                │
╰──────────────────╯'
for name in BUSY_ESC BUSY_KR BUSY_RUN BUSY_WAITING BUSY_SHELL BUSY_SPINNER BUSY_SPINNER_MIN; do
  if worker_busy "${!name}"; then ok "$name → busy"; else ng "$name → idle 오판 (busy 이어야 함)"; fi
done

# Issue1203 ②: 선택 대화상자(trust 등)의 ❯ 는 입력창 프롬프트가 아니다 — idle/ready 로 보면
#   디스패치 Enter 가 기본값 «No, exit» 를 확정한다. 대화상자는 busy(=디스패치 보류).
DIALOG_TRUST='╭──────────────────────────────────────────╮
│ Do you trust the files in this folder?   │
│                                          │
│ ❯ 1. Yes, proceed                        │
│   2. No, exit                            │
╰──────────────────────────────────────────╯'
DIALOG_PLAIN='Do you trust the files in this folder?

 ❯ 1. Yes, proceed
   2. No, exit'
for name in DIALOG_TRUST DIALOG_PLAIN; do
  if worker_busy "${!name}"; then ok "$name → busy(디스패치 보류)"; else ng "$name → idle 오판 (대화상자는 idle 아님)"; fi
done

# ── worker_ready (Issue96 D1) ──
echo "[worker_ready] claude TUI 부팅 레이스"
BOOT_WELCOME='   Welcome to Claude Code
   Loading workspace…'
if worker_ready "$IDLE_PLAIN"; then ok "ready TUI → ready"; else ng "ready TUI → 미감지 (디스패치 영구 보류)"; fi
if worker_ready "$BOOT_WELCOME"; then ng "부팅 화면 → ready 오판 (Enter 유실 위험)"; else ok "부팅 화면 → 아직"; fi
for name in DIALOG_TRUST DIALOG_PLAIN; do
  if worker_ready "${!name}"; then ng "$name → ready 오판 (Enter 가 «No, exit» 확정)"; else ok "$name → not-ready"; fi
done
# 회귀: 코퍼스 idle 전부 ready 유지
for name in IDLE_COGITATED IDLE_COMPACTING IDLE_PLAIN; do
  if worker_ready "${!name}"; then ok "$name → ready"; else ng "$name → ready 미감지"; fi
done

# ── detect_sentinel: 파일 기반 sentinel (Issue100 D5) ──
echo "[detect_sentinel] 파일 기반 sentinel"
TAB=$'\t'
check() { # check <desc> <expected> <actual>
  if [ "$2" = "$3" ]; then ok "$1"; else ng "$1 (기대 [$2] 실제 [$3])"; fi
}
# 경로 비교 — fpm-board-test-lib.sh 의 pnorm/pcheck 와 같은 계약(이 파일은 lib 을 source 하지 않아 복제, Issue770):
#   네이티브 Windows 에서 python 이 돌려주는 C:/…/Temp(역슬래시 혼용) 와 bash 의 /tmp 를 같은 표기로 맞춰 비교한다
pnorm() {
  local p="$1"
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
      p="${p//\\//}"
      case "$p" in /tmp|/tmp/*) p="$(cygpath -m /tmp)${p#/tmp}" ;; esac ;;
  esac
  printf '%s' "$p"
}
pcheck() { check "$1" "$(pnorm "$2")" "$(pnorm "$3")"; }
sd="$SENTINEL_DIR"
mkdir -p "$sd"
rm -f "$sd"/* 2>/dev/null
printf 'DONE\t0\tmarkerA committed\n' > "$sd/$TOPIC.a.done"
check "DONE rc=0 + result" "DONE 0${TAB}markerA committed" "$(detect_sentinel a)"
printf 'DONE\t2\t실패 사유\n'         > "$sd/$TOPIC.b.done"
check "DONE rc=2"          "DONE 2${TAB}실패 사유"          "$(detect_sentinel b)"
printf 'DONE\t0\t\n'                 > "$sd/$TOPIC.c.done"
check "result 없음"        "DONE 0${TAB}"                   "$(detect_sentinel c)"
check "sentinel 없음"      ""                               "$(detect_sentinel z)"
: > "$sd/$TOPIC.d.done"
check "빈 .done → 미완료"  ""                               "$(detect_sentinel d)"
: > "$sd/$TOPIC.w.waiting"
check "WAITING 질문 없음"   "WAITING${TAB}"                  "$(detect_sentinel w)"
printf 'WAITING\t색상을 무엇으로 할까요?\n' > "$sd/$TOPIC.q.waiting"
check "WAITING 질문 파싱"   "WAITING${TAB}색상을 무엇으로 할까요?" "$(detect_sentinel q)"
: > "$sd/$TOPIC.x.withdrawn"
check "WITHDRAWN 파일"     "WITHDRAWN"                      "$(detect_sentinel x)"
printf 'DONE\t0\tresumed\n' > "$sd/$TOPIC.w.done"
check "done > waiting 우선" "DONE 0${TAB}resumed"           "$(detect_sentinel w)"
rm -f "$sd"/* 2>/dev/null

# ── 제어 플래그 폴링 (Issue1199 · prj1#Issue663_8) ──
echo "[ctl-flag] board-ctl/<pid>.remove 폴링"
CTL="$FPM_TMP_ROOT/board-ctl"
mkdir -p "$CTL"
pcheck "BOARD_CTL_DIR = <FPM_TMP_ROOT>/board-ctl (___pm 미부가)" "$CTL" "${BOARD_CTL_DIR:-}"
HUB_SERVER="${HUB_SERVER:-$HOME/_git/___pm/plugins/fpm-core/services/hub/server.py}"
if [ -f "$HUB_SERVER" ]; then
  pcheck "hub --print-tmp-root 와 일치" "$(python3 "$HUB_SERVER" --print-tmp-root 2>/dev/null)/board-ctl" "${BOARD_CTL_DIR:-}"
fi
# 미설정 시 기본 — 부작용 없이 계산만 (서브셸 재-source)
dflt=$( unset FPM_TMP_ROOT; source "$SELFDIR/fpm-board-supervisor.sh" >/dev/null 2>&1; printf '%s' "${BOARD_CTL_DIR:-}" )
pcheck "미설정 → /tmp/___pm/board-ctl (POSIX · Windows 는 임시 디렉토리)" "/tmp/___pm/board-ctl" "$dflt"

# ctl_flag_take — 있으면 지우고 0, 없으면 1
declare -F ctl_flag_take >/dev/null || ctl_flag_take() { return 99; }
touch "$CTL/$MY_PID.remove"
ctl_flag_take remove; rc=$?
check "ctl_flag_take remove: 있으면 rc 0" "0" "$rc"
if [ -e "$CTL/$MY_PID.remove" ]; then ng "처리 후 플래그 삭제"; else ok "처리 후 플래그 삭제"; fi
ctl_flag_take remove; rc=$?
check "ctl_flag_take remove: 없으면 rc 1" "1" "$rc"
touch "$CTL/999999.remove"
ctl_flag_take remove; rc=$?
check "타 pid 플래그 → rc 1" "1" "$rc"
if [ -e "$CTL/999999.remove" ]; then ok "타 pid 플래그 보존"; else ng "타 pid 플래그를 지움"; fi
rm -f "$CTL"/*

# ctl_sleep — 플래그가 있으면 남은 대기를 버리고 graceful_remove 로 간다 (graceful_remove 는 스텁으로 대체)
declare -F ctl_sleep >/dev/null || ctl_sleep() { sleep "$1"; }
CALLS="$OUT_DIR/ctl-calls"
: > "$CALLS"
_real_graceful_remove=$(declare -f graceful_remove)
graceful_remove() { echo called >> "$CALLS"; return 0; }
touch "$CTL/$MY_PID.remove"
t0=$(date +%s)
ctl_sleep 20
el=$(( $(date +%s) - t0 ))
if [ "$el" -le 3 ]; then ok "remove 플래그 → 20초 대기를 ${el}초에 중단"; else ng "대기를 못 끊음 (${el}초)"; fi
check "graceful_remove 1회 진입" "1" "$(wc -l < "$CALLS" | tr -d ' ')"
if [ -e "$CTL/$MY_PID.remove" ]; then ng "처리 후 플래그 삭제(ctl_sleep)"; else ok "처리 후 플래그 삭제(ctl_sleep)"; fi
# 플래그 없으면 정상 경과 후 반환 · graceful_remove 미호출
: > "$CALLS"
t0=$(date +%s); ctl_sleep 2; el=$(( $(date +%s) - t0 ))
if [ "$el" -ge 2 ] && [ "$el" -le 4 ]; then ok "플래그 없음 → 정상 대기(${el}초)"; else ng "대기 시간 이상 (${el}초)"; fi
check "플래그 없음 → graceful_remove 미호출" "0" "$(wc -l < "$CALLS" | tr -d ' ')"
# 대기 도중 도착한 플래그도 폴링으로 잡는다 (지연 상한 ≈ 1초)
( sleep 1; touch "$CTL/$MY_PID.remove" ) &
t0=$(date +%s); ctl_sleep 20; el=$(( $(date +%s) - t0 ))
wait
if [ "$el" -le 4 ]; then ok "대기 중 도착한 플래그 → ${el}초 내 반응"; else ng "대기 중 플래그 지연 (${el}초)"; fi
check "대기 중 플래그 → graceful_remove 1회" "1" "$(wc -l < "$CALLS" | tr -d ' ')"
rm -f "$CTL"/*
eval "$_real_graceful_remove"

# 이중 진입 가드 (Issue88 H4) — 이미 제거 중이면 trap·폴링이 겹쳐도 재진입하지 않는다
: > "$LOG_FILE"
( _REMOVING=1; graceful_remove; echo survived ) > "$OUT_DIR/guard.out" 2>&1
check "_REMOVING=1 → graceful_remove 즉시 반환" "survived" "$(cat "$OUT_DIR/guard.out")"
if grep -q "graceful 제거 프로토콜 시작" "$LOG_FILE" 2>/dev/null; then ng "가드가 재진입을 막지 못함"; else ok "가드 — 프로토콜 미시작"; fi

echo
echo "결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ] || exit 1
