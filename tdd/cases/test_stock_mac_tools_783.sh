#!/usr/bin/env bash
# stock-mac-tools — 기본 맥 도구(bash 3.2 · BSD cut/date)에서도 테스트·드라이버가 성립한다 (Issue783 B10).
#
#   bash tdd/cases/test_stock_mac_tools_783.sh
#
# 배경 (2026-12-07 · 0.8.4 R1 4행 native-macos-laptop):
#   jma(laptop)는 brew bash·coreutils 가 없는 기본 맥이다. 저작 머신(jm4)은 PATH 앞에 GNU 도구가 있어
#   가려져 있던 결함 3종이 원격 전건 재생목록에서 드러났다.
#     · tdd/run-release.sh — 빈 배열 "${ARGS[@]}" + set -u → bash 3.2 unbound variable (드라이버 자체가 죽음)
#     · test_install_heredoc_backtick.sh — $( ) 안 heredoc 의 백틱을 bash 3.2 가 명령 치환으로 파싱
#     · test_os_matrix_issue663.sh — `cut -c1-3` 가 GNU 는 바이트, BSD(UTF-8)는 문자로 잘라 이모지 칸이 깨짐
#   여기서는 PATH 앞을 /bin:/usr/bin 으로 바꿔(BSD 도구) /bin/bash(3.2)로 세 테스트를 돌린다.
#   /bin/bash 가 4 이상인 머신(Linux 등)에서는 같은 조건을 만들 수 없어 skip 한다.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
v="$(/bin/bash -c 'echo ${BASH_VERSINFO[0]}' 2>/dev/null || echo 0)"
if [ "$(uname -s)" != Darwin ] || [ "$v" -ge 4 ]; then
  echo "skip(기본 맥 bash 3.2 조건 없음 — $(uname -s) /bin/bash $v)"; exit 0
fi
fails=0
for t in test_os_matrix_issue663.sh test_install_heredoc_backtick.sh test_release_driver.sh; do
  if (cd "$REPO" && PATH="/bin:/usr/bin:$PATH" /bin/bash "scripts/$t" >/dev/null 2>&1); then
    echo "  ok   $t (/bin/bash 3.2 · BSD 도구)"
  else
    echo "  FAIL $t (/bin/bash 3.2 · BSD 도구에서 실패)"; fails=$((fails+1))
  fi
done
[ "$fails" -eq 0 ] && echo "PASS" || echo "FAIL $fails"
[ "$fails" -eq 0 ]
