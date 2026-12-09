# lib/hooks-dir.sh — 훅 안내 문구의 hooks 디렉터리 해석 단일 지점, 셸 판 (prj3#Issue1196, prj3#Issue1192 2차)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#
# 사용:  . "$_HOOKS_SELF/lib/hooks-dir.sh"; hooks_guide_dir GUIDE      # → GUIDE="~/.claude/hooks"
# 해석 순서·근거는 파이썬 짝 lib/hooks-dir.py 와 같다: ① $CLAUDE_PLUGIN_ROOT/hooks ② 이 파일 기준 hooks. HOME 아래면 `~` 표기.
# 결과는 변수에 담는다(`printf -v`) — $( ) 포크 0. 매 프롬프트 hot path 훅(prj3#Issue714)이 부른다. bash 3.2 호환.
hooks_guide_dir() {
  local _s="${BASH_SOURCE[0]:-$0}" _d
  case "$_s" in /*) ;; *) _s="$PWD/$_s" ;; esac
  _d="${_s%/*}"; _d="${_d%/lib}"                 # lib/hooks-dir.sh → hooks
  if [ -n "${CLAUDE_PLUGIN_ROOT:-}" ] && [ -d "$CLAUDE_PLUGIN_ROOT/hooks" ]; then _d="$CLAUDE_PLUGIN_ROOT/hooks"; fi
  case "$_d" in "$HOME"/*) _d="~${_d#"$HOME"}" ;; esac
  printf -v "$1" '%s' "$_d"
}
