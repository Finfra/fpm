#!/usr/bin/env bash
# scenario-cdf-split-pty.sh — cdf 복수 인덱스 분할의 Windows 네이티브 사용자 시나리오 (Issue663_9 ④)
#
# 묻는 것: «FPM_RUNNER=pty 에서 _fpm_split_pane 을 부르면 ptyhost(conpty) 창이 실제로 생기고, 그 창이 지정 디렉토리에서 명령을 실행하는가»
#   scripts/test_cdf_ptyhost_issue663.sh 는 ptyhost 를 스텁으로 바꿔 분기만 본다 — 이쪽은 실물 conpty 로 끝까지 간다.
#   Windows 는 tmux.exe 가 PATH 에 있어도 쓸 수 없다(prj1#Issue663_7) — FPM_RUNNER=pty 단독으로 성립해야 한다.
# 격리: FPM_PTY_DIR·FPM_TMP_ROOT 를 임시 디렉토리로 — 사용자의 ptyhost 데몬·창은 건드리지 않는다.
# 출력: 통과하면 마지막 줄이 `ok:scn-cdf-split-win`, 아니면 사유 1줄 + rc 1 (Windows 가 아니면 `skip:` + rc 0)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && cd .. && pwd)"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) ;;
  *) echo "skip: Windows 전용 (이 OS 는 tmux/iTerm2 분기)"; exit 0 ;;
esac
PH="$HERE/plugins/fpm-core/hooks/lib/ptyhost.sh"
[ -f "$PH" ] || { echo "ptyhost.sh 부재: $PH"; exit 1; }
T="$(mktemp -d "${TMPDIR:-/tmp}/scn-cdfw.XXXXXX")"
export FPM_PTY_DIR="$T/pty" FPM_TMP_ROOT="$T/tmp" FPM_PTYHOST_SH="$PH" FPM_RUNNER=pty
mkdir -p "$T/target" "$FPM_PTY_DIR" "$FPM_TMP_ROOT"
# 실사용(Git Bash 대화형)은 SHELL 이 POSIX 셸이다. ssh 로그인 셸은 cmd 라 SHELL=cmd.exe 가 상속돼 `$SHELL -c` 가 깨진다 —
#   _fpm_split_pane 이 SHELL 을 그대로 쓰는 것은 별도 이슈(방어), 이 케이스는 실사용 상태로 맞춘다
case "${SHELL:-}" in */bash|*/sh|*/zsh|*/bash.exe|*/sh.exe) ;; *) export SHELL=/usr/bin/bash ;; esac
trap '{ bash "$PH" stop; sleep 1; rm -rf "$T"; } >/dev/null 2>&1' EXIT   # 데몬이 host.log 를 놓을 때까지 — 정리 소음이 마지막 줄(판정)을 가리지 않게
bash "$PH" backend 2>/dev/null | grep -q '"chosen": "conpty"' || { echo "백엔드가 conpty 가 아님: $(bash "$PH" backend 2>&1 | tail -1)"; exit 1; }
( . "$HERE/sh/fpm_function.sh"
  _fpm_split_pane "$T/target" "pwd > '$T/marker'; echo done >> '$T/marker'; sleep 6" >"$T/split.out" 2>&1
  echo $? > "$T/split.rc" )
[ "$(cat "$T/split.rc" 2>/dev/null)" = 0 ] || { echo "분할 함수 rc≠0 ($(cat "$T/split.rc" 2>/dev/null)): $(tail -1 "$T/split.out" 2>/dev/null)"; exit 1; }
i=0; while [ $i -lt 100 ] && [ ! -s "$T/marker" ]; do sleep 0.2; i=$((i+1)); done
[ -s "$T/marker" ] || { echo "새 창이 명령을 실행하지 않음"; exit 1; }
want="$(cd "$T/target" && pwd)"
[ "$(sed -n 1p "$T/marker" | tr -d '\r')" = "$want" ] || { echo "새 창의 cwd 가 다름: $(sed -n 1p "$T/marker")"; exit 1; }
bash "$PH" list 2>/dev/null | grep -q "cdf-target-" || { echo "ptyhost list 에 cdf 창이 없음"; exit 1; }
echo "ok:scn-cdf-split-win"
