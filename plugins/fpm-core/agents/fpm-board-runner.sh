#!/usr/bin/env bash
# fpm-board-runner.sh — tmux 기반 dashboard data 갱신 daemon
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 runner는 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT:
#   ~/.claude/_doc_arch/board.md, ~/_git/___pm/_doc_arch/hub_board_tmux_design.md
#   절차: ~/.claude/rules/global-scar-change-rules.md
#
# tmux pane에서 실행됨. data 파일을 주기 갱신 (HTTP 없음, 파일 기반).
#
# 환경변수 (필수):
#   DATA_FILE      data 파일 절대경로 (.dash.yaml)
#   INTERVAL       loop 주기 초 (기본 5)
#   TOPIC          dashboard 주제 식별자
#   WIN_NAME       tmux window name (e.g. _scenario1)
#
# 환경변수 (선택 — 격리, Issue727):
#   BOARD_POLICY   정책 파일 경로 (기본: $FPM_BASE/data/board_policy.yml)
#   BOARD_HUB_URL  register-doc 대상 hub (기본: http://127.0.0.1:9876, 빈 문자열이면 등록 생략)
#   BOARD_CTL_POLL 제어 플래그 확인 주기 초 (기본 1) — 대기(INTERVAL)를 이 단위로 쪼개 폴링 (Issue1199)
#   FPM_TMP_ROOT   임시 루트 — hub _tmp_root() 와 같은 해석(아래 BOARD_CTL_DIR)
#
# 동작:
#   1) data 파일에 pid 기록 + status='running'
#   2) trap TERM/INT/HUP → status='stopped' 마킹 후 cleanup (worker_pid 종료) + exit
#   3) SIGUSR1 처리 → sleep 중단 (즉시 갱신)
#      · 제어 플래그 <TMP_ROOT>/board-ctl/<MY_PID>.refresh 도 같은 효과 (Issue1199) — SIGUSR 없는 OS
#        (Windows python)의 hub _board_signal() 이 남긴다. 대기 중 BOARD_CTL_POLL 초마다 확인 →
#        갱신 지연 상한 ≈ BOARD_CTL_POLL(1초) · 처리 후 플래그 삭제 · 시그널 트랩은 그대로(공존)
#        .remove 는 supervisor 몫(hub 가 supervisor pid 로만 보낸다) — runner 는 무시
#   4) loop: data read → dynamic_eval 스크립트 실행 → 결과 위젯 갱신 → write → sleep INTERVAL
#   5) worker_pid 감시 → 사망 시 status='done' → exit
#   6) 부모 프로세스 감시 → orphan 시 exit
#
# 종료:
#   - SIGTERM/INT/HUP (cleanup trap) → graceful
#   - worker_pid 사망 감지 → status='done' → exit
#   - 부모 프로세스 사망 → orphan check → exit (status 유지)

set -uo pipefail

# board_policy.yml 로더 (Issue152) — 운영 상수 SSOT. 우선순위: env VAR > board_policy.yml > 인자 기본값.
BOARD_POLICY="${BOARD_POLICY:-${FPM_BASE:-$HOME/_git/___pm}/data/board_policy.yml}"
_bp() {  # _bp <key> <default>
  local v
  v=$(grep -E "^$1:[[:space:]]" "$BOARD_POLICY" 2>/dev/null | head -1 \
      | sed -E "s/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//") || true
  printf '%s' "${v:-$2}"
}

INTERVAL="${INTERVAL:-$(_bp interval_default 5)}"
BOARD_HUB_URL="${BOARD_HUB_URL-http://127.0.0.1:9876}"
: "${DATA_FILE:?DATA_FILE required}"
: "${TOPIC:?TOPIC required}"
: "${WIN_NAME:?WIN_NAME required}"

MY_PID=$$
ORIG_PPID=$PPID

# 제어 플래그 디렉토리 (Issue1199) — hub server.py _tmp_root()/board-ctl 과 **같은 해석**이어야 한다:
#   FPM_TMP_ROOT 가 있으면 그 값 자체가 루트(___pm 미부가 — supervisor 의 TMPNS_DEFAULT 와 다르다),
#   없으면 POSIX /tmp/___pm · Windows gettempdir()/___pm. POSIX 에서 gettempdir() 금지(macOS TMPDIR 세션별 상이).
#   백슬래시는 슬래시로 정규화(MSYS 셸이 이스케이프로 먹는 것 방지 — hub --print-tmp-root 와 동일).
#   계약·검증: fpm-board-runner.test.sh «임시 루트 해석» (hub --print-tmp-root 와 대조)
BOARD_CTL_DIR=$(python3 -c 'import os,tempfile
o=(os.environ.get("FPM_TMP_ROOT") or "").strip()
r=o or os.path.join("/tmp" if os.name=="posix" else tempfile.gettempdir(),"___pm")
print(os.path.join(r,"board-ctl").replace(chr(92),"/"))' 2>/dev/null) || BOARD_CTL_DIR=
BOARD_CTL_POLL="${BOARD_CTL_POLL:-1}"

# YAML 파일 판정
is_yaml() {
  case "$DATA_FILE" in *.yaml|*.yml) return 0 ;; *) return 1 ;; esac
}

# YAML/JSON read → JSON 문자열
read_data() {
  if is_yaml; then
    python3 -c "import yaml,sys,json; print(json.dumps(yaml.safe_load(open(sys.argv[1])) or {}))" "$DATA_FILE"
  else
    cat "$DATA_FILE"
  fi
}

# JSON 문자열 → YAML/JSON write
write_data() {
  local json="$1"
  if is_yaml; then
    echo "$json" | python3 -c "import yaml,json,sys; print(yaml.dump(json.load(sys.stdin), allow_unicode=True, sort_keys=False))" > "$DATA_FILE"
  else
    echo "$json" > "$DATA_FILE"
  fi
}

# status 필드 갱신
mark_status() {
  local status="$1"
  local data
  data=$(read_data)
  data=$(echo "$data" | python3 -c "import json,sys; d=json.load(sys.stdin); d['status']='$status'; print(json.dumps(d))")
  write_data "$data"
}

# worker_pid 정규화 (Issue142·Issue727) — 양의 정수만 worker 로 본다. 키 부재·null·'None'
#   문자열·빈값·비정수는 전부 "worker 없음"(infinite heartbeat). 비정수를 kill -0 에 넘기면
#   실패 = 사망으로 오판해 첫 iter 후 status=done 으로 heartbeat 를 파괴한다.
#   stdin: data JSON → stdout: PID 또는 빈 문자열
worker_pid_of() {
  python3 -c "import json,sys
v = json.load(sys.stdin).get('worker_pid')
s = '' if v is None or isinstance(v, bool) else str(v).strip()
print(s if s.isdigit() and int(s) > 0 else '')" 2>/dev/null || true
}

# worker_pid 종료
kill_worker() {
  local wpid
  wpid=$(read_data | worker_pid_of)
  if [[ -n "$wpid" ]] && kill -0 "$wpid" 2>/dev/null; then
    kill -TERM "$wpid" 2>/dev/null || true
    sleep 0.5
    kill -KILL "$wpid" 2>/dev/null || true
  fi
}

# cleanup trap handler
cleanup() {
  kill_worker
  mark_status stopped
  exit 0
}

# SIGUSR1 handler (sleep 중단) — REFRESH_REQ 로 «대기 쪼개기 사이» 도착분도 놓치지 않는다
REFRESH_REQ=0
refresh_signal() {
  REFRESH_REQ=1
  [[ -n "$SLEEP_PID" ]] && kill "$SLEEP_PID" 2>/dev/null || true
}

# 제어 플래그 확인 (Issue1199) — <BOARD_CTL_DIR>/<MY_PID>.refresh 가 있으면 지우고 REFRESH_REQ=1.
#   지운 뒤 갱신하므로 처리 중 새로 온 플래그는 다음 확인에서 잡힌다. 디렉토리 부재·계산 실패는 무해(no-op).
ctl_poll() {
  [[ -n "$BOARD_CTL_DIR" && -e "$BOARD_CTL_DIR/$MY_PID.refresh" ]] || return 0
  rm -f "$BOARD_CTL_DIR/$MY_PID.refresh" 2>/dev/null || true
  REFRESH_REQ=1
}

# 대기 (Issue1199) — INTERVAL 을 BOARD_CTL_POLL 단위 조각으로 쪼개 조각마다 플래그·USR1 을 확인한다.
#   refresh 요청이 서면 남은 대기를 버리고 즉시 반환(= 다음 iter 즉시 갱신).
wait_interval() {
  local n slice i
  read -r n slice < <(awk -v i="$INTERVAL" -v p="$BOARD_CTL_POLL" 'BEGIN{
    if (p <= 0) p = 1; n = int(i / p); if (n * p < i) n++; if (n < 1) n = 1; printf "%d %.3f\n", n, i / n }')
  i=0
  while [[ "$i" -lt "${n:-1}" ]]; do
    ctl_poll
    [[ "$REFRESH_REQ" = 1 ]] && break
    sleep "${slice:-$INTERVAL}" &
    SLEEP_PID=$!
    wait "$SLEEP_PID" 2>/dev/null || true
    SLEEP_PID=
    i=$((i + 1))
  done
  ctl_poll
  REFRESH_REQ=0
}

# dash hub 등록 (Issue197): 기동 시 1회 register-doc POST — dash-registry 미등록 시
# dashboard 가 hub 목록에 영구 미노출되는 사각 차단. 명시 등록은 DASH_CLEARED tombstone
# 해제(recover) 의미 포함 (prj1#Issue254 서버측 /notify auto-register 와 병행 이중 방어).
# 서버 down 시 무시 (fail-soft) — dashboard 본연 동작은 서버와 무관.
register_dash() {
  local payload
  [[ -n "$BOARD_HUB_URL" ]] || return 0
  payload=$(python3 -c "import json,sys; print(json.dumps({'type':'dash','path':sys.argv[1],'cwd':sys.argv[2],'title':sys.argv[3]}))" \
    "$DATA_FILE" "$PWD" "$TOPIC" 2>/dev/null) || return 0
  curl -s --max-time 3 -X POST "$BOARD_HUB_URL/register-doc" \
    -H 'Content-Type: application/json' -d "$payload" >/dev/null 2>&1 || true
}

trap cleanup TERM INT HUP
trap refresh_signal USR1

# 회귀 픽스처 훅 (Issue1199) — RUNNER_SELFTEST=1 로 source 하면 함수·상수 정의까지만 로드하고 반환
#   (main loop·PID 기록 미진입). fpm-board-runner.test.sh «임시 루트 해석» 이 BOARD_CTL_DIR 를 검증한다.
if [ "${RUNNER_SELFTEST:-0}" = "1" ]; then
  return 0 2>/dev/null || exit 0
fi

# Startup: PID 기록
echo "[runner] PID=$MY_PID start at $(date -Iseconds) interval=$INTERVAL"
{
  data=$(read_data)
  data=$(echo "$data" | python3 -c "import json,sys; d=json.load(sys.stdin); d['pid']=$MY_PID; d['status']='running'; print(json.dumps(d))")
  write_data "$data"
}

# Startup: dash hub 등록 (Issue197, fail-soft)
register_dash

SLEEP_PID=

# Main loop
while true; do
  # Orphan check: 부모 프로세스 생존 확인
  if ! kill -0 "$ORIG_PPID" 2>/dev/null; then
    echo "[runner] parent dead, exit"
    mark_status stopped
    exit 0
  fi

  # Read data
  data=$(read_data)

  # Process dynamic_eval widgets + merge back (Issue119)
  #   data 를 argv 로 전달 — `echo|python3 <<heredoc` 는 heredoc 이 pipe stdin 을 덮어
  #   sys.stdin 이 빈 채로 json.load 가 실패하던 근본 결함을 제거. eval→치환→전체 dump 단일 블록.
  #   dynamic_eval 셸 — POSIX 는 종전대로 shell=True(/bin/sh). 네이티브 Windows 는 shell=True 가 cmd.exe 라
  #   `/tmp` 경로·`;` 가 안 통한다(Issue1385) → 이 runner 를 돌리는 bash($BASH)로 명시 실행한다.
  merged=$(RUNNER_BASH="${BASH:-bash}" python3 - "$data" << 'PYTHON' 2>/dev/null
import json, os, sys, subprocess
try:
  d = json.loads(sys.argv[1])
  widgets = d.get('widgets', [])
  for w in widgets:
    if isinstance(w, dict) and 'dynamic_eval' in w and w['dynamic_eval']:
      try:
        if os.name == 'nt':
          result = subprocess.run([os.environ.get('RUNNER_BASH') or 'bash', '-c', w['dynamic_eval']], capture_output=True, text=True, timeout=10)
        else:
          result = subprocess.run(w['dynamic_eval'], shell=True, capture_output=True, text=True, timeout=10)
        w['value'] = result.stdout.strip() if result.returncode == 0 else f"Error: {result.stderr}"
      except Exception as e:
        w['value'] = str(e)
  d['widgets'] = widgets
  print(json.dumps(d))
except:
  pass
PYTHON
)
  # merge 성공 시에만 data 갱신 (실패 시 직전 data 보존)
  if [[ -n "$merged" ]]; then
    data="$merged"
  fi

  # Write updated data
  write_data "$data"

  # Check worker completion
  wpid=$(echo "$data" | worker_pid_of)
  if [[ -n "$wpid" ]] && ! kill -0 "$wpid" 2>/dev/null; then
    mark_status done
    exit 0
  fi

  # Sleep with interruptible wait (USR1 · 제어 플래그 — Issue1199)
  wait_interval
done
