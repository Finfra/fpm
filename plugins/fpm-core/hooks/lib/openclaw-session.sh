# openclaw-session.sh — OpenClaw(Discord) 인바운드 세션 판정 단일 지점 (source 전용, 실행 파일 아님) — prj3#Issue1113_1
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 파일은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   설계 정본: ~/.claude/_doc_arch/openclaw-inbound.md · 색인: ~/.claude/_doc_arch/hook-arch.md
#
# openclaw_session [cwd]  → rc 0 = OpenClaw 인바운드 세션(stdout 에 신호 env|tmpdir) · rc 1 = 아님
#
# 판정 = cwd 가 OpenClaw workspace 안 **그리고** OpenClaw 서비스 env 흔적 하나 이상.
#   · cwd 만으로는 사람이 터미널에서 ~/clawd 를 연 것과 못 가른다
#   · env 만으로는 OpenClaw 세션이 띄운 tmux(fpm-do 위임) 세션이 서버 env 를 물려받아 오판한다 — 위임 세션은 자기 prj 로 cwd 를 옮긴다
#   신호: OPENCLAW_SERVICE_MARKER=openclaw(gateway env, 자식 상속 실측) · TMPDIR 이 ~/.openclaw/ 아래(gateway 가 지정 — 세션 hook
#   상태 파일이 ~/.openclaw/tmp/___pm 에 쌓인 것으로 실측, 2026-10-16)
# 비용: 문자열 비교뿐 — 프로세스 기동 0회
# OPENCLAW_WORKSPACE_DIR: workspace 경로 덮어쓰기(기본 ~/clawd — ~/.openclaw/openclaw.json agents.defaults.workspace)
openclaw_session() {
  local cwd="${1:-$PWD}" ws="${OPENCLAW_WORKSPACE_DIR:-$HOME/clawd}"
  ws="${ws%/}"
  case "${cwd%/}/" in
    "$ws"/*) ;;
    *) return 1 ;;
  esac
  if [ "${OPENCLAW_SERVICE_MARKER:-}" = "openclaw" ]; then
    printf 'env\n'; return 0
  fi
  case "${TMPDIR:-}" in
    "$HOME/.openclaw/"*) printf 'tmpdir\n'; return 0 ;;
  esac
  return 1
}
