# lib/hook-stdin.sh — hook 입력(stdin JSON) 읽기 단일 지점 (prj3#Issue1250)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#
# 사용:  . "$_dir/lib/hook-stdin.sh"; hook_read_stdin input      # → input 에 stdin 전체(끝 개행 제거)
# 왜: `input=$(< /dev/stdin)`(Issue714·845·921 — cat fork 제거)는 Windows(Git Bash)에서 네이티브 프로세스가
#   연 stdin 파이프를 /dev/stdin 으로 다시 열지 못해 `No such file or directory` 로 실패하고 입력이 빈다.
#   rc 는 0 이라 조용히 hook 이 아무 일도 안 한다(node spawnSync 로도 재현 — 실제 Claude Code 와 같은 경로).
# 선택(실측 2026-11-01, win-pc Git Bash 5.3 · mac bash 5.2/3.2):
#   · `$(< /dev/stdin)` — mac·Linux 에서 fork 0·크기 무관 빠름. Windows 실패
#   · `$(cat)`          — 모든 곳에서 되나 fork 1회
#   · `read -r -d ''`   — 모든 곳에서 되나 바이트 단위라 느림(200KB 115ms·2MB 1.1s — Write 페이로드를 받는 writeguard 에 부적합)
#   → ① `$(< /dev/stdin)` 시도(실패 시 입력은 소비되지 않음) ② 실패한 경우에만 `$(cat)`. mac·Linux 는 종전 비용 그대로,
#   Windows 만 cat fork 1회. bash 3.2 호환. 결과는 `printf -v` 로 담는다(추가 fork 0).
hook_read_stdin() {
  local __hs_buf
  if ! { __hs_buf=$(< /dev/stdin); } 2>/dev/null; then
    __hs_buf=$(cat 2>/dev/null) || __hs_buf=""
  fi
  printf -v "$1" '%s' "$__hs_buf"
}
