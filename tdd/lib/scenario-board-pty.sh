#!/usr/bin/env bash
# scenario-board-pty.sh — board supervisor + 큐의 Windows 네이티브 사용자 시나리오 (Issue663_9 ④)
#
# 묻는 것: «FPM_RUNNER=pty 만으로(BOARD_PANE_MODE 우회 없이) supervisor 가 ptyhost(conpty) 에 worker 창을 띄우고
#   합성 worker 의 sentinel 로 큐 항목을 완주(state: done)시키는가» — tmux.exe 가 PATH 에 있어도 tmux 로 가면 안 된다(prj3#Issue1215).
#   worker 는 합성(fake-worker.sh)이다 — 실 claude TUI 판정은 이 케이스 밖.
# 격리: hub 스텁·FPM_TMP_ROOT·FPM_PTY_DIR·PROJECTS_DIR 전부 임시 루트 — board-harness.sh 의 헬퍼를 쓰되 tmux 서버는 만들지 않는다.
# 출력: 통과하면 마지막 줄이 `ok:scn-board-win`, 아니면 사유 + rc 1 (Windows 가 아니면 `skip:` + rc 0)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && cd .. && pwd)"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) ;;
  *) echo "skip: Windows 전용 (이 OS 는 tmux 소켓 시나리오 scn-board-*)"; exit 0 ;;
esac
export REPO_DIR="$HERE"
. "$HERE/tdd/lib/board-harness.sh"
python3 -c 'import yaml' >/dev/null 2>&1 || { echo "skip: python3 pyyaml 없음 — board 스크립트 전제"; exit 0; }
PH="$HERE/plugins/fpm-core/hooks/lib/ptyhost.sh"
BH_CASE=scn-board-win
BH_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/scn-boardw.XXXXXX")"; BH_ROOT="$(cd "$BH_ROOT" && pwd -P)"
pty_down() { { bash "$PH" stop; sleep 1; bh_teardown; } >/dev/null 2>&1; }   # 정리 소음이 마지막 줄(판정)을 가리지 않게
trap pty_down EXIT
export FPM_TMP_ROOT="$BH_ROOT/tmp" FPM_PTY_DIR="$BH_ROOT/pty" PROJECTS_DIR="$BH_ROOT/projects" \
       BOARD_POLICY="$BH_ROOT/absent.policy.yml" FAKE_TRACE="$BH_ROOT/trace.log" FPM_BASE="$BH_ROOT" FPM_RUNNER=pty
unset BOARD_PANE_MODE FPM_PTY_BACKEND TMUX TMUX_PANE
mkdir -p "$FPM_TMP_ROOT" "$FPM_PTY_DIR" "$PROJECTS_DIR"; : > "$FAKE_TRACE"
bh_hub_stub || { echo "hub 스텁 기동 실패"; exit 1; }
case "${BOARD_HUB_URL:-}" in ''|http://127.0.0.1:9876*|http://localhost:9876*) echo "ABORT(격리 위반) hub URL"; exit 3 ;; esac
bh_prj 1
bash "$PH" backend 2>/dev/null | grep -q '"chosen": "conpty"' || { echo "백엔드가 conpty 가 아님: $(bash "$PH" backend 2>&1 | tail -1)"; exit 1; }
qf="$BH_ROOT/scn.queue.yaml"
cat > "$qf" <<Q
title: scn-board-win
state: running
on_fail: halt
concurrency: 1
items:
- {id: w1, prj: 1, issue: 0, depends: [], status: ready, attempts: 0, prompt: 'FAKE: mode=ok result=win-ok'}
Q
QUEUE_FILE="$qf" TOPIC=scn SESSION=tdd WINDOW=dash-scn \
  WORKER_CMD="$BASH $BH_FIX/fake-worker.sh" INTERVAL_ACTIVE=0.5 INTERVAL_IDLE=0.5 \
  "$BASH" "$BH_AGENTS/fpm-board-supervisor.sh" > "$BH_ROOT/scn.sup.out" 2>&1 &
bh_track $!
bh_wait 60 bh_qdone scn || { echo "큐가 done 이 되지 않음(state=$(bh_qstate scn)): $(tail -2 "$BH_ROOT/scn.sup.out" | tr '\n' '|')"; exit 1; }
bh_check "항목 w1 status=done" done "$(bh_item scn w1 status)"
bh_check "항목 w1 attempts=1" 1 "$(bh_item scn w1 attempts)"
grep -q 'worker pane 생성 실패' "$BH_ROOT/scn.sup.out" 2>/dev/null && bh_ng "supervisor 가 tmux 경로로 가서 pane 생성에 실패했다"
bh_true "worker 가 실제로 돌았다(trace start→end)" test "$(bh_trace_py started)" = w1
[ "$BH_FAILS" -eq 0 ] || { echo "FAIL:scn-board-win (${BH_FAILS}건)"; exit 1; }
echo "ok:scn-board-win"
