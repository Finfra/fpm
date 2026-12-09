#!/usr/bin/env bash
# test-aoa-mq-subscribers.sh — aoa_mq_subscribers «받는 곳» 계산 회귀 (prj3#Issue1258)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#   설계 SSOT: ~/.claude/_doc_arch/schedule-arch/05-subscribe.md "mq 항목 쪽"
#
# 무엇을 지키나 — mq 항목에 subscribers 필드를 저장하지 않고, target·to_bot·Discord policy 를 합쳐
#   «받는 곳» 만 계산하는 판정 함수 1개. 출력 MQ_SUBS = 공백 구분 토큰(session:prjN|session:default|bot:<id>|discord).
# 실행: bash ~/.claude/mcp/aoa-mq/test-aoa-mq-subscribers.sh   (exit 0 = 전부 PASS)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/projects" "$TMP/mq" "$TMP/p5" "$TMP/p7"
echo "$TMP/p5" >"$TMP/projects/5"
echo "$TMP/p7" >"$TMP/projects/7"
export AOA_MQ_PROJECTS_DIR="$TMP/projects" AOA_MQ_DIR="$TMP/mq" AOA_MQ_CWD="$TMP/home"
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; }
# shellcheck disable=SC1091
. "$HERE/aoa-mq-lib.sh"

pol() { printf '%s\n' "$@" > "$TMP/mq/policy.yml"; }
chk() { # $1=설명 $2=기대 MQ_SUBS — 호출은 호출부가 먼저
  if [ "${MQ_SUBS-<unset>}" = "$2" ]; then ok "$1"; else bad "$1 — 기대 '$2' 실제 '${MQ_SUBS-<unset>}'"; fi
}

echo "== aoa_mq_subscribers (Issue1258) =="
declare -F aoa_mq_subscribers >/dev/null && ok "함수가 정의돼 있다" || { bad "aoa_mq_subscribers 미정의"; echo "PASS $PASS · FAIL $FAIL"; exit 1; }

pol 'notify_channel: discord' 'notify_on_ask: true'
aoa_mq_subscribers prj5 "" "아무 문구" ""
chk "명시 target → session:prj5 + Discord policy" "session:prj5 discord"

aoa_mq_subscribers "" "" "prj7 이슈 점검" ""
chk "target 없음 + 본문 첫 prjN → session:prj7" "session:prj7 discord"

aoa_mq_subscribers "" "" "그냥 알림" ""
chk "아무 단서 없음 → session:default" "session:default discord"

aoa_mq_subscribers prj5 fbot-x "본문" ""
chk "to_bot 이 있으면 bot:<id> 가 session 뒤에 붙는다" "session:prj5 bot:fbot-x discord"

pol 'notify_channel: discord' 'notify_on_ask: false'
aoa_mq_subscribers prj5 "" "본문" ""
chk "notify_on_ask=false → discord 없음" "session:prj5"

pol 'notify_channel: slack' 'notify_on_ask: true'
aoa_mq_subscribers prj5 "" "본문" ""
chk "notify_channel 이 discord 가 아니면 discord 없음" "session:prj5"

pol 'notify_channel: discord   # 주석' 'notify_on_ask: true   # 주석'
aoa_mq_subscribers prj5 "" "본문" ""
chk "정책 값 뒤 주석은 무시한다" "session:prj5 discord"

rm -f "$TMP/mq/policy.yml"
aoa_mq_subscribers prj5 "" "본문" ""
chk "policy 파일 부재 → discord 없음(fail-closed)" "session:prj5"

aoa_mq_subscribers prj99 "" "본문" ""
chk "매핑 없는 명시 target 도 그대로 보고(폴백 금지)" "session:prj99"

echo "PASS $PASS · FAIL $FAIL"
[ "$FAIL" -eq 0 ]
