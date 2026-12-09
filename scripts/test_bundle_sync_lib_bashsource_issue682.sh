#!/bin/bash
# test_bundle_sync_lib_bashsource_issue682.sh — Issue682 회귀 테스트 (tdd playlist `bundle-sync-lib-deps`)
#
# 번들 lib 이 형제 lib 을 `"${BASH_SOURCE[0]%/*}/<x>.sh"` 로 source 하면, lib_refs 의 두 패턴
# (`lib/<x>` · 따옴표 바로 뒤 `"<x>.sh"`) 어느 쪽에도 걸리지 않아 동반되지 않았다.
# 실측(2026-10-31, S0-e 빈 HOME hook 스모크): 번들 lib/ask-common.sh:108 → lib/hub-browser.sh 부재 —
# Stop 훅 fpm-ask-marker-detect.sh 가 rc=0 으로 끝나며 stderr 에만 `No such file` 을 남겼다(조용한 실패).
#
# 무엇을 지키나
#   1. lib 안 `${BASH_SOURCE[0]%/*}/<x>` · `$(dirname "${BASH_SOURCE[0]}")/<x>` 참조를 lib 의존으로 본다
#   2. --check 는 누락을 표류로 이름과 함께 고지하고 exit 1 · 동기는 싣는다
#   3. 라이브에도 없는 이름은 만들지 않는다
#
# 격리: 임시 git repo + 임시 HOME. 검사 대상 스크립트는 실물 복사.
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-libbs.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }

R="$SB/repo"; H="$SB/home"; L="$H/.claude"; B="$R/plugins/fpm-core"
mkdir -p "$R/scripts" "$B/services/hub" "$B/hooks/lib" "$L/hooks/lib" "$R/sh"
cp "$REPO/scripts/fpm-bundle-sync.sh" "$R/scripts/"
cp "$REPO/sh/fbot-python.sh" "$REPO/sh/gen-integrity-manifest.sh" "$R/sh/"
echo "# hub" > "$B/services/hub/server.py"
mkdir -p "$R/services" && ln -s ../plugins/fpm-core/services/hub "$R/services/hub"

# 번들: 훅 ask.sh 가 lib/common.sh 를 부르고, 번들 common.sh 는 이미 있다
cat > "$B/hooks/ask.sh" <<'H'
. "$(dirname "$0")/lib/common.sh"
H
echo '# common' > "$B/hooks/lib/common.sh"
git -C "$R" init -q && git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m base

# 라이브: common.sh 가 형제 lib 을 BASH_SOURCE 접미 제거 꼴로 source 한다
cp "$B/hooks/ask.sh" "$L/hooks/ask.sh"
cat > "$L/hooks/lib/common.sh" <<'H'
. "${BASH_SOURCE[0]%/*}/browser.sh"
. "$(dirname "${BASH_SOURCE[0]}")/picker.sh"
. "${BASH_SOURCE[0]%/*}/ghost.sh" 2>/dev/null || true
H
echo '# browser' > "$L/hooks/lib/browser.sh"
echo '# picker' > "$L/hooks/lib/picker.sh"
cp "$L/hooks/lib/common.sh" "$B/hooks/lib/common.sh"
git -C "$R" add -A && git -C "$R" -c user.name=t -c user.email=t@t commit -q -m live-common

echo "[test_bundle_sync_lib_bashsource_issue682]"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "--check 는 누락 의존이 있으면 exit 1" "$rc" "1"
if printf '%s\n' "$out" | grep -q 'DRIFT plugins/fpm-core/hooks/lib/browser.sh'; then ok '--check 가 ${BASH_SOURCE[0]%/*} 참조를 고지'; else fail '--check 가 ${BASH_SOURCE[0]%/*} 참조를 고지'; fi
if printf '%s\n' "$out" | grep -q 'DRIFT plugins/fpm-core/hooks/lib/picker.sh'; then ok '--check 가 $(dirname BASH_SOURCE) 참조를 고지'; else fail '--check 가 $(dirname BASH_SOURCE) 참조를 고지'; fi

HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" >/dev/null 2>&1; rc=$?
check "동기 rc 0" "$rc" "0"
if cmp -s "$B/hooks/lib/browser.sh" "$L/hooks/lib/browser.sh"; then ok "형제 lib browser.sh 를 싣는다"; else fail "형제 lib browser.sh 를 싣는다"; fi
if cmp -s "$B/hooks/lib/picker.sh" "$L/hooks/lib/picker.sh"; then ok "형제 lib picker.sh 를 싣는다"; else fail "형제 lib picker.sh 를 싣는다"; fi
check "라이브에도 없는 참조는 만들지 않는다" "$([ -e "$B/hooks/lib/ghost.sh" ] && echo made || echo absent)" "absent"

echo "결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
