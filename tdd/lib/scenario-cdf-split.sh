#!/usr/bin/env bash
# scenario-cdf-split.sh — cdf 복수 인덱스 분할의 Linux 네이티브 사용자 시나리오 (Issue663_9 ④)
#
# 묻는 것: «tmux 안에서 _fpm_split_pane 을 부르면 실제 pane 이 하나 더 생기고, 그 pane 이 지정 디렉토리에서 명령을 실행하는가»
#   scripts/test_cdf_ptyhost_issue663.sh 는 tmux·ptyhost 를 스텁으로 바꿔 분기만 본다 — 이쪽은 실물 tmux 로 끝까지 간다.
# 격리: 전용 소켓(-L)·임시 디렉토리. 사용자의 tmux 서버·세션은 건드리지 않는다. macOS 는 iTerm2(osascript) 분기라 대상 아님.
# 출력: 통과하면 마지막 줄이 `ok:scn-cdf-split`, 아니면 사유 1줄 + rc 1
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && cd .. && pwd)"
# Linux 가 아니면 만지지 않는다 — macOS 의 _fpm_split_pane 은 osascript(iTerm2) 분기라 사용자 터미널을 실제로 쪼갠다.
#   macOS 에서 `--only linux` 대리 실행(재생목록 platform-linux)이 이 케이스를 부를 수 있다. 첫 줄 skip = 러너의 «역할 아님» 규약
[ "$(uname -s)" = Linux ] || { echo "skip: Linux 전용 (이 OS 는 iTerm2/ptyhost 분기)"; exit 0; }
command -v tmux >/dev/null 2>&1 || { echo "skip: tmux 없음 (Linux 소비자의 전제)"; exit 1; }
T="$(mktemp -d "${TMPDIR:-/tmp}/scn-cdf.XXXXXX")"; SOCK="scn-cdf-$$"
trap 'tmux -L "$SOCK" kill-server >/dev/null 2>&1; rm -rf "$T"' EXIT
mkdir -p "$T/target"
cat > "$T/inner.sh" <<IN
#!/usr/bin/env bash
. "$HERE/sh/fpm_function.sh"
_fpm_split_pane "$T/target" 'pwd > "$T/marker"; echo done >> "$T/marker"; sleep 8'
echo \$? > "$T/split.rc"
IN
tmux -L "$SOCK" -f /dev/null new-session -d -x 120 -y 30 -s scn "bash '$T/inner.sh'; sleep 12" || { echo "tmux 세션 생성 실패"; exit 1; }
i=0; while [ $i -lt 50 ] && [ ! -f "$T/marker" ]; do sleep 0.2; i=$((i+1)); done
panes=$(tmux -L "$SOCK" list-panes -t scn 2>/dev/null | wc -l | tr -d ' ')
[ "$(cat "$T/split.rc" 2>/dev/null)" = 0 ] || { echo "분할 함수 rc≠0 ($(cat "$T/split.rc" 2>/dev/null))"; exit 1; }
[ "$panes" = 2 ] || { echo "pane 수 $panes (기대 2)"; exit 1; }
[ -f "$T/marker" ] || { echo "새 pane 이 명령을 실행하지 않음"; exit 1; }
[ "$(sed -n 1p "$T/marker")" = "$T/target" ] || { echo "새 pane 의 cwd 가 다름: $(sed -n 1p "$T/marker")"; exit 1; }
echo "ok:scn-cdf-split"
