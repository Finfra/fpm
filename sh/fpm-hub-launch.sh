#!/usr/bin/env bash
# fpm-hub-launch.sh — hub 서버 기동 진입점 (Issue783 B5 · launchd plist 의 ProgramArguments 용)
#
# 왜 있는가 (jm4 실측 2026-12-07):
#   launchd plist 가 인터프리터를 `/opt/homebrew/bin/python3` 로 박아 두었다. brew 가 python 을 3.15 로
#   올리자(11-14) 그 이름이 PyYAML 없는 인터프리터를 가리키게 됐고, hub 의 📡 구독 탭(/topics-data)이
#   «PyYAML 이 없다» 로 전면 실패했다. nohup 경로(fpm-hub-paths.sh → HUB_PY_ARGV)는 이미 해석 SSOT
#   (sh/fbot-python.sh)를 쓰는데 launchd 경로만 하드코딩이라 판정이 두 곳으로 갈렸다.
#   → plist 는 인터프리터를 고르지 않는다. 이 스크립트를 부르고, 여기서 HUB_PY_ARGV 로 exec 한다.
#
# plist 예:
#   <key>ProgramArguments</key>
#   <array><string>/bin/bash</string><string>~/_git/___pm/sh/fpm-hub-launch.sh</string></array>
#
# 사용: bash sh/fpm-hub-launch.sh [--dry-run] [server.py 인자…]
#   --dry-run  exec 할 argv 를 한 줄로 출력만 한다(테스트·진단)
# exit: 해석 실패 1 (fpm-hub-paths.sh 계약 그대로 — 추측 인터프리터로 띄우지 않는다)

DRY=0
if [ "${1:-}" = "--dry-run" ]; then DRY=1; shift; fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=fpm-hub-paths.sh
. "$HERE/fpm-hub-paths.sh" || exit 1
[ "${#HUB_PY_ARGV[@]}" -gt 0 ] || { echo "[fpm-hub-launch] 인터프리터 해석 실패" >&2; exit 1; }

SERVER="$(_fpm_hub_repo)/services/hub/server.py"
if [ "$DRY" -eq 1 ]; then
    printf "%s\n" "${HUB_PY_ARGV[*]} $SERVER${*:+ $*}"
    exit 0
fi
exec "${HUB_PY_ARGV[@]}" "$SERVER" "$@"
