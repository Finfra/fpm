#!/usr/bin/env bash
# r1-env-isolation — 샌드박스 테스트가 R1 하네스 환경 변수에 오염되지 않는다 (Issue783 B10).
#
#   bash tdd/cases/test_r1_env_isolation_783.sh
#
# 배경 (jm4 2026-12-07 · 0.8.4 최종 검토 R1):
#   tdd/run-release.sh 는 RELEASE_TEST_R1=1 과 FPM_PLAYLIST_MEMO(같은 실행 안 명령 재사용)를 export 한다.
#   샌드박스를 꾸려 fpm-bundle-sync.sh·playlist-run.py 를 돌리는 테스트 3종이 이 변수를 그대로 물려받아
#   개발 재생목록에선 green, R1(dev-playlist-green 행)에선 red 였다 — 핀 기준 판정·메모 재사용으로 오판.
#   여기서는 R1 과 같은 변수를 준 채 세 테스트를 돌려 모두 통과하는지 본다.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
M="$(mktemp -d "${TMPDIR:-/tmp}/r1-env-memo.XXXXXX")"
trap 'rm -rf "$M"' EXIT
fails=0
for t in test_bundle_edit_guard_issue663.sh test_bundle_ledger_issue692.sh test_playlist_run_evidence_issue671.sh; do
  if (cd "$REPO" && RELEASE_TEST_R1=1 FPM_PLAYLIST_MEMO="$M" bash "scripts/$t" >/dev/null 2>&1); then
    echo "  ok   $t (R1 변수 아래 통과)"
  else
    echo "  FAIL $t (R1 변수 아래 실패 — 샌드박스가 RELEASE_TEST_R1·FPM_PLAYLIST_MEMO 를 물려받음)"
    fails=$((fails+1))
  fi
done
[ "$fails" -eq 0 ] && echo "PASS" || echo "FAIL $fails"
[ "$fails" -eq 0 ]
