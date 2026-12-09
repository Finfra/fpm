#!/bin/bash
# test_bundle_sync_body_settings_issue685.sh — Issue685 회귀 테스트
#
# prj3 `fbot-org.py launch_permission` 이 봇 몸체에 `--settings data/fbot/body-settings/{floor,bypass,bypass-wf}.json`
# 을 붙인다(prj3#Issue1242 C4·C5, 파일 부재 시 생략 = fail-open). 번들 사본이 이 값 파일을 못 받으면
# 소비처에서 floor 수신·Workflow 정책이 **조용히** 꺼진다 — diff 일치만으로는 안 잡힌다.
# 번들 동기는 번들에 아직 없는 신규 값 파일도 라이브(prj3) 기준으로 싣고, --check 는 누락을 표류로 센다.
#
# 격리: 임시 git repo + 임시 HOME. 값 파일은 **prj3 실물을 복사**한다.
#
# 실행: bash scripts/test_bundle_sync_body_settings_issue685.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LIVE_REAL="${FPM_TEST_LIVE_REAL:-$HOME/.claude}"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-bodysettings.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()   { if [ -e "$2" ]; then ok "$1"; else fail "$1 (없음: ${2#$SB/})"; fi; }
says()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (출력에 '$3' 없음)"; fi; }

NAMES="floor.json bypass.json bypass-wf.json"
for n in $NAMES; do
  [ -f "$LIVE_REAL/data/fbot/body-settings/$n" ] || { echo "SKIP: prj3 실물 없음 ($n)"; exit 0; }
done

R="$SB/repo"; H="$SB/home"; L="$H/.claude"
B="$R/plugins/fpm-core"
mkdir -p "$R/scripts" "$R/sh" "$B/services/hub" "$B/hooks" "$B/data" \
         "$L/hooks" "$L/data/fbot/body-settings" "$L/commands"
cp "$REPO/scripts/fpm-bundle-sync.sh" "$R/scripts/"
cp "$REPO/sh/fbot-python.sh" "$R/sh/"
cp "$REPO/plugins/fpm-core/services/hub/fbot_review.py" "$B/services/hub/"
echo "# hub" > "$B/services/hub/server.py"
mkdir -p "$R/services"; ln -s ../plugins/fpm-core/services/hub "$R/services/hub"
echo "# old org" > "$B/hooks/fbot-org.py"          # 번들 기준선 — body-settings 없음
git -C "$R" init -q
git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m base

echo "# new org" > "$L/hooks/fbot-org.py"
for n in $NAMES; do cp "$LIVE_REAL/data/fbot/body-settings/$n" "$L/data/fbot/body-settings/"; done
echo '{"x":1}' > "$L/data/fbot/body-settings/notes.txt"   # json 아닌 파일은 싣지 않는다

echo "[test_bundle_sync_body_settings_issue685]"
echo "- --check — 누락 값 파일을 이름으로 표류 고지"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "--check rc 1 (표류)" "$rc" "1"
for n in $NAMES; do says "--check 가 $n 지목" "$out" "data/fbot/body-settings/$n"; done

echo "- 동기"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" 2>&1)"; rc=$?
for n in $NAMES; do
  has   "반입 — data/fbot/body-settings/$n" "$B/data/fbot/body-settings/$n"
  check "$n 원본과 바이트 동일" \
        "$(cmp -s "$B/data/fbot/body-settings/$n" "$L/data/fbot/body-settings/$n" && echo same)" "same"
done
check "json 아닌 파일은 싣지 않음" "$([ -e "$B/data/fbot/body-settings/notes.txt" ] && echo yes || echo no)" "no"

echo "- 재동기 후 --check 일치 (멱등)"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "--check rc 0" "$rc" "0"

echo "- 라이브에 디렉토리 없음 = no-op"
rm -rf "$L/data/fbot/body-settings" "$B/data/fbot/body-settings"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"
check "body-settings 미지목" "$(printf '%s\n' "$out" | grep -c 'body-settings')" "0"

echo
echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
