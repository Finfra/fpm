#!/bin/bash
# test_cdf_ptyhost_issue663.sh — Issue663_7 ④ prj1 몫 회귀 (tdd playlist `cdf-ptyhost`)
#
# 무엇을 지키나
#   A. hooks/lib/ptyhost.sh(prj3 신설 — ptyhost.py 호출 단일 지점)가 scar-manifest hooks[] 에 선언되고 번들에 실려 있으며
#      원본과 같다. 번들 배치(플러그인 전용 설치)에서 env 없이도 번들의 ptyhost.py 를 찾는다.
#   B. cdf 다중 분할(_fpm_split_pane) — tmux 실행 파일이 없으면 ptyhost 로 창을 띄운다(spawn --interactive, cwd·명령 전달).
#      ptyhost 가 거부(rc≠0 — pipe 백엔드 등)하거나 못 찾으면 1 반환(거짓 성공 금지, 호출측이 경로만 출력).
#   C. tmux 가 있으면 기존 동작 그대로 — tmux 세션 안이면 split-window, 밖이면 1(cdft 안내). ptyhost 는 부르지 않는다.
#   D. macOS 는 osascript 경로 그대로 — ptyhost 를 부르지 않는다.
#   E. FPM_RUNNER=pty 면 tmux 가 설치돼 있어도 ptyhost 로 간다 — Windows 호스트(jpc1)에는 tmux 포트가 있어
#      «tmux 없음» 판정만으로는 pty 에 닿지 못한다(Issue663_7 jpc1 실측). 러너 판정 계약은 FPM_RUNNER 하나.
#   F. SHELL 이 비POSIX 셸(cmd.exe 등 — Windows ssh 로그인 셸이 Git Bash 로 상속, Issue667)이면 pty 창 명령 인터프리터를 sh 로 대체한다.
#      POSIX 셸(bash|sh|zsh|dash|ash, .exe 허용)이면 SHELL 을 그대로 쓴다.
#
# 격리: 임시 디렉토리. tmux·osascript·ptyhost 는 인자를 기록하는 스텁(실물 호출 없음). 분할 함수는 실물 sh/fpm_function.sh.
# 실행: bash scripts/test_cdf_ptyhost_issue663.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/cdf-ptyhost.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (missing '$3')"; fi; }
hasnt(){ if printf '%s\n' "$2" | grep -qF -- "$3"; then fail "$1 (unexpected '$3')"; else ok "$1"; fi; }

echo "== A. 번들 등재"
MAN="$REPO/data/scar-manifest.yml"
if grep -qE '^[[:space:]]*-[[:space:]]+lib/ptyhost\.sh([[:space:]]|$)' "$MAN"; then ok "manifest hooks[] 에 lib/ptyhost.sh 선언"; else fail "manifest hooks[] 에 lib/ptyhost.sh 선언"; fi
BSH="$REPO/plugins/fpm-core/hooks/lib/ptyhost.sh"
if [ -f "$BSH" ]; then ok "번들에 lib/ptyhost.sh 실림"; else fail "번들에 lib/ptyhost.sh 실림"; fi
SRC="$HOME/.claude/hooks/lib/ptyhost.sh"
if [ -f "$BSH" ] && [ -f "$SRC" ]; then
  if [ -n "$(git -C "$HOME/.claude" status --porcelain -- hooks/lib/ptyhost.sh 2>/dev/null)" ]; then
    ok "원본 미커밋 — 동일성 판정 생략(번들은 HEAD 판 기준)"
  else
    if git -C "$HOME/.claude" show HEAD:hooks/lib/ptyhost.sh | cmp -s - "$BSH"; then ok "번들 == prj3 HEAD 판"; else fail "번들 == prj3 HEAD 판"; fi
  fi
fi
if [ -f "$BSH" ]; then
  W=$(env -u FPM_PTYHOST -u CLAUDE_PLUGIN_ROOT FPM_BASE="$SB/none" bash "$BSH" --where 2>&1)
  check "번들 배치에서 env 없이 번들 ptyhost.py 해석" "$W" "$REPO/plugins/fpm-core/hooks/lib/../../services/hub/ptyhost.py"
fi

echo "== B~D. _fpm_split_pane"
BIN="$SB/bin"; mkdir -p "$BIN"
LOG="$SB/calls.log"
mkstub() { # <경로> <이름> <rc>
  printf '#!/bin/bash\n{ echo "[%s]"; for a in "$@"; do printf "%%s\\n" "$a"; done; } >> "%s"\nexit %s\n' "$2" "$LOG" "$3" > "$1"; chmod +x "$1"
}
mkstub "$BIN/pty-ok"   pty 0
mkstub "$BIN/pty-deny" pty 1
mkstub "$BIN/tmux"     tmux 0
mkstub "$BIN/osascript" osascript 0

# 분할 함수만 실물에서 로드. OS·tmux 탐색은 케이스별로 덮어쓴다.
run_split() { # <os> <tmux:yes|no> <in_tmux:yes|no> <ptyhost 스텁 경로|none> <dir> [cmd]
  : > "$LOG"
  (
    unset TMUX FPM_PTYHOST_SH
    # shellcheck source=/dev/null
    . "$REPO/sh/fpm_function.sh" >/dev/null 2>&1
    FPM_BASE="$SB/nobase"; HOME="$SB/nohome"; SHELL="${SPLIT_SHELL-/bin/sh}"
    export FPM_BASE HOME SHELL
    PATH="$BIN:$PATH"
    _o="$1"; _fpm_os() { echo "$_o"; }
    if [ "$2" = yes ]; then _fpm_tmux_bin() { printf '%s' "$BIN/tmux"; }; else _fpm_tmux_bin() { return 1; }; fi
    [ "$3" = yes ] && export TMUX=/tmp/fake,1,0
    [ "$4" != none ] && export FPM_PTYHOST_SH="$4"
    _fpm_split_pane "$5" "${6:-}"
  ) >"$SB/out.txt" 2>&1
  echo $?
}
D1="$SB/projA"; mkdir -p "$D1"

rc=$(run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "B1 tmux 없음 + ptyhost 정상 → 0" "$rc" 0
L=$(cat "$LOG")
has  "B1 ptyhost spawn 호출" "$L" "spawn"
has  "B1 --interactive 전달(대화형 창)" "$L" "--interactive"
has  "B1 cwd 전달" "$L" "$D1"
has  "B1 명령 전달" "$L" "echo hi"

rc=$(run_split Linux no no "$BIN/pty-ok" "$D1")
check "B2 명령 없이도 0 (대화형 셸 창)" "$rc" 0
has  "B2 spawn 호출" "$(cat "$LOG")" "spawn"

rc=$(run_split Linux no no "$BIN/pty-deny" "$D1" "echo hi")
check "B3 ptyhost 거부(pipe 등) → 1 (거짓 성공 금지)" "$rc" 1

rc=$(run_split Linux no no none "$D1" "echo hi")
check "B4 ptyhost 없음 → 1" "$rc" 1

rc=$(run_split Linux yes yes "$BIN/pty-ok" "$D1" "echo hi")
check "C1 tmux 세션 안 → 0" "$rc" 0
L=$(cat "$LOG")
has  "C1 tmux split-window 호출" "$L" "split-window"
hasnt "C1 ptyhost 미호출" "$L" "[pty]"

rc=$(run_split Linux yes no "$BIN/pty-ok" "$D1" "echo hi")
check "C2 tmux 있으나 세션 밖 → 1 (기존 동작: cdft 안내)" "$rc" 1
hasnt "C2 ptyhost 미호출" "$(cat "$LOG")" "[pty]"

rc=$(run_split Darwin no no "$BIN/pty-ok" "$D1" "echo hi")
check "D1 macOS → 0 (osascript)" "$rc" 0
L=$(cat "$LOG")
has  "D1 osascript 호출" "$L" "[osascript]"
hasnt "D1 ptyhost 미호출" "$L" "[pty]"

rc=$(FPM_RUNNER=pty run_split Linux yes no "$BIN/pty-ok" "$D1" "echo hi")
check "E1 FPM_RUNNER=pty + tmux 설치(세션 밖) → 0 (ptyhost)" "$rc" 0
L=$(cat "$LOG")
has  "E1 ptyhost spawn 호출" "$L" "spawn"
hasnt "E1 tmux 미호출" "$L" "[tmux]"

rc=$(FPM_RUNNER=pty run_split Linux yes yes "$BIN/pty-ok" "$D1" "echo hi")
check "E2 FPM_RUNNER=pty + tmux 세션 안 → 0 (ptyhost 우선)" "$rc" 0
L=$(cat "$LOG")
has  "E2 ptyhost spawn 호출" "$L" "spawn"
hasnt "E2 split-window 미호출" "$L" "split-window"

rc=$(FPM_RUNNER=pty run_split Linux yes no "$BIN/pty-deny" "$D1" "echo hi")
check "E3 FPM_RUNNER=pty + ptyhost 거부 → 1 (tmux 로 조용히 대체 금지)" "$rc" 1
hasnt "E3 tmux 미호출" "$(cat "$LOG")" "[tmux]"

rc=$(FPM_RUNNER=pty run_split Darwin no no "$BIN/pty-ok" "$D1" "echo hi")
check "E4 macOS 는 FPM_RUNNER=pty 여도 osascript 그대로" "$rc" 0
hasnt "E4 ptyhost 미호출" "$(cat "$LOG")" "[pty]"

# F. SHELL 방어(Issue667) — 스텁 ptyhost 가 받은 인터프리터(-- 다음 인자)를 본다
interp() { sed -n '/^--$/{n;p;q;}' "$LOG"; }

rc=$(SPLIT_SHELL='/c/windows/system32/cmd.exe' run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "F1 SHELL=cmd.exe + 명령 → 0" "$rc" 0
check "F1 인터프리터가 cmd 가 아니라 sh" "$(interp)" "sh"
hasnt "F1 cmd.exe 미전달" "$(cat "$LOG")" "cmd.exe"

rc=$(SPLIT_SHELL='/c/windows/system32/cmd.exe' run_split Linux no no "$BIN/pty-ok" "$D1")
check "F2 SHELL=cmd.exe + 명령 없음 → 0" "$rc" 0
check "F2 대화형 인터프리터도 sh" "$(interp)" "sh"

rc=$(SPLIT_SHELL='C:\\Windows\\System32\\cmd.exe' run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "F3 SHELL 이 백슬래시 경로 cmd.exe → sh" "$(interp)" "sh"

rc=$(SPLIT_SHELL='/usr/bin/bash' run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "F4 SHELL=bash 는 그대로" "$(interp)" "/usr/bin/bash"

rc=$(SPLIT_SHELL='/usr/bin/zsh' run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "F5 SHELL=zsh 는 그대로" "$(interp)" "/usr/bin/zsh"

rc=$(SPLIT_SHELL='/c/Program Files/Git/usr/bin/bash.exe' run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "F6 SHELL=bash.exe(.exe 허용) 는 그대로" "$(interp)" "/c/Program Files/Git/usr/bin/bash.exe"

rc=$(SPLIT_SHELL='/usr/bin/fish' run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "F7 SHELL=fish(비POSIX) → sh" "$(interp)" "sh"

rc=$(SPLIT_SHELL='' run_split Linux no no "$BIN/pty-ok" "$D1" "echo hi")
check "F8 SHELL 빈 값 → sh" "$(interp)" "sh"

echo "== 결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
