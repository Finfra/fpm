#!/usr/bin/env bash
# run-playlist.sh — 개발 재생목록 tdd/playlist.md 전 행 실행 (Issue543 M1-2 · release.md 1행 dev-playlist-green)
#
# 표의 실행 열을 위에서 아래로 돈다(tdd/playlist-run.py). «hub 기동 필요» 행은 러너가 후보의 hub 를
#   임시 포트·격리 상태로 띄워 그 hub 에 대해 돈다(Issue662 — 운영 hub 무접촉, 기동 실패는 fail).
#   외부 대기 행(«외부 대기» 등)은 돌리지 않고 skip — 그런 행이 남아 있으면 이 러너는 rc 3(partial)이고,
#   배포 재생목록 1행도 partial 이 된다(release.md 목표 문구 그대로).
#
# 사용: bash tdd/run-playlist.sh [--list] [--only id,id] [--timeout 초]
# exit: 0 전 행 pass · 3 skip 존재 · 1 fail 존재 · 2 입력 오류
set -uo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
# 인터프리터는 해석 단일 지점(sh/fbot-python.sh)이 고른다 — 맨 python3 는 Windows 스토어 스텁·3.10 호스트에서 깨진다 (Issue663_5)
# shellcheck source=../sh/fbot-python.sh
. "$REPO_DIR/sh/fbot-python.sh"
fbot_resolve_python || { echo "❌ python 해석 실패: ${FBOT_PY_WARN:-후보 없음} — FBOT_PYTHON 지정" >&2; exit 2; }
exec "${FBOT_PY_ARGV[@]}" "$REPO_DIR/tdd/playlist-run.py" "$REPO_DIR/tdd/playlist.md" "$@"
