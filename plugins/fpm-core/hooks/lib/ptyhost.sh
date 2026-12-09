#!/usr/bin/env bash
# ptyhost.sh — hub 내장 pty 관리자(ptyhost.py) 호출 단일 지점 (prj3#Issue1190)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 스크립트는 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
# 🔒 집행: passive — 호출 래퍼. 정본(ptyhost.py)은 prj1(___pm) 소유: plugins/fpm-core/services/hub/ptyhost.py
#
# 왜: 핀봇 몸체 기동(fpm-do)·board supervisor·존재 판정(fbot-state)이 모두 ptyhost 를 부른다. 위치 해석을 각자 하면
#   한 곳만 갱신돼 갈라진다(Issue1190 의 원인 구조) → 여기 한 곳에서 풀고 나머지는 이 스크립트만 안다.
#
# 사용: ptyhost.sh <ptyhost.py 인자…>      (spawn·send·key·capture·list·kill·stop·backend — 계약은 ptyhost.py 헤더)
#       ptyhost.sh --where                  해석된 ptyhost.py 경로만 출력
# 해석 순서: ① $FPM_PTYHOST ② $CLAUDE_PLUGIN_ROOT/services/hub/ptyhost.py ③ 이 파일 기준 ../../services/hub (플러그인 배치)
#            ④ ${FPM_BASE:-$HOME/_git/___pm}/plugins/fpm-core/services/hub/ptyhost.py
# rc: ptyhost.py 의 rc 그대로 (0 성공 · 1 거부 · 2 사용법 · 3 호스트 미기동) · 127 = ptyhost.py 를 못 찾음 / python 없음
set -u
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

find_ptyhost() {
  local c
  for c in "${FPM_PTYHOST:-}" \
           "${CLAUDE_PLUGIN_ROOT:+$CLAUDE_PLUGIN_ROOT/services/hub/ptyhost.py}" \
           "$HERE/../../services/hub/ptyhost.py" \
           "${FPM_BASE:-$HOME/_git/___pm}/plugins/fpm-core/services/hub/ptyhost.py"; do
    if [ -n "$c" ] && [ -f "$c" ]; then printf '%s' "$c"; return 0; fi
  done
  return 1
}

PTYHOST_PY=$(find_ptyhost) || {
  echo "⛔ ptyhost.py 를 찾지 못했다 — hub 내장 pty 관리자(prj1#Issue663_7)가 필요하다." >&2
  echo "   FPM_PTYHOST=<경로> 로 지정하거나 ___pm 의 plugins/fpm-core/services/hub/ptyhost.py 를 배치하라." >&2
  exit 127
}
if [ "${1:-}" = "--where" ]; then printf '%s\n' "$PTYHOST_PY"; exit 0; fi

PY=""
if [ -r "$HERE/py-resolve.sh" ]; then
  # shellcheck source=/dev/null
  . "$HERE/py-resolve.sh"
  PY=$(py_resolve --quiet 2>/dev/null) || PY=""
fi
[ -n "$PY" ] || PY=$(command -v python3 || command -v python || true)
[ -n "$PY" ] || { echo "⛔ python 을 찾지 못했다 — ptyhost 를 실행할 수 없다" >&2; exit 127; }
exec "$PY" "$PTYHOST_PY" "$@"
