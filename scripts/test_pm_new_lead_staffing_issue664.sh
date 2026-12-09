#!/usr/bin/env bash
# test_pm_new_lead_staffing_issue664.sh — Issue664 회귀 (tdd playlist `pm-new-lead-staffing`)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 왜: 등록 prj 전부 팀장 보유는 불변식이다(prj3#Issue1167, `fbot-org.py check-pm --registered`). 그런데 pm-new 의
#   «G-C» 절이 *"PM 개체를 자동으로 앉히지 않는다 — 일이 생길 때 채용"* 이라 새 prj 가 팀장 없이 태어났다(등록 53곳 중 14곳 공석).
#   지키는 것:
#     ① 원본 `.claude/skills/pm/SKILL.md` G-C 절이 충원 절차(staff-local dry-run → --apply)·확인(check-pm --registered)·
#        검증(lead --prj → route inbox)을 담고, 옛 «자동 채용 금지»·«공석으로 둔다» 문구가 없다
#     ② `gate_org skip`(조직 기능 미도입 환경)은 여전히 그냥 넘어간다
#     ③ 번들 사본(plugins/fpm-core/skills/fpm-pm)의 G-C 절이 원본과 같다(직접 편집 금지 — 원본에서 고치고 재동기)
#     ④ 안내하는 CLI 가 실재한다 — `staff-local` dry-run 은 읽기 전용(실 prj 에 --apply 하지 않는다)·`check-pm --registered` rc 0
#
# 실행: bash scripts/test_pm_new_lead_staffing_issue664.sh   (rc 0 = 전부 PASS)
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$REPO/.claude/skills/pm/SKILL.md"
BND="$REPO/plugins/fpm-core/skills/fpm-pm/SKILL.md"
ORG="$HOME/.claude/hooks/fbot-org.py"
PASS=0; FAIL=0; SKIP=0
ok()   { PASS=$((PASS+1)); echo "  ok   $1"; }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL $1"; [ -n "${2:-}" ] && printf '%s\n' "$2" | sed 's/^/       | /'; }
skip() { SKIP=$((SKIP+1)); echo "  skip $1"; }

# G-C 절 = «## G-C» 부터 다음 «# » 헤더 직전까지(하위 «###» 포함). 코드펜스 안의 «# 주석» 은 헤더가 아니다
gc_section() { awk '/^## G-C /{f=1} f&&/^```/{c=!c} f&&!c&&/^# /{exit} f' "$1"; }

echo "[test_pm_new_lead_staffing_issue664]"
[ -f "$SRC" ] || { bad "0 원본 SKILL 존재"; echo; echo "결과: PASS $PASS / FAIL $FAIL"; exit 1; }
GC="$(gc_section "$SRC")"
if [ -n "$GC" ]; then ok "0 G-C 절을 찾았다"; else bad "0 G-C 절을 찾았다"; fi

has()  { if printf '%s' "$GC" | grep -qF -- "$2"; then ok "$1"; else bad "$1 (누락: $2)"; fi; }
hasnt(){ if printf '%s' "$GC" | grep -qF -- "$2"; then bad "$1 (잔존: $2)"; else ok "$1"; fi; }

echo "[A] 원본 G-C 절 — 충원 절차·확인·검증"
has   "1 불변식 문구"                          "불변식"
has   "2 staff-local dry-run 단계"             "fbot-org.py staff-local --prj {번호}"
has   "3 staff-local --apply 단계"             "staff-local --prj {번호} --apply"
has   "4 확인 단계 check-pm --registered"      "check-pm --registered"
has   "5 검증 lead --prj → route inbox"        "route: inbox"
has   "6 gate_org skip 은 그냥 넘어간다(유지)" "GATE org skip"
hasnt "7 옛 «자동으로 앉히지 않는다» 제거"     "자동으로 앉히지 않는다"
hasnt "8 옛 «공석으로 두고» 제거"              "공석으로 두고"

echo "[B] 번들 사본 — 원본과 같은 G-C 절"
if [ -f "$BND" ]; then
    if [ "$GC" = "$(gc_section "$BND")" ]; then ok "9 번들 G-C 절 = 원본(fpm-bundle-sync.sh 재동기)"
    else bad "9 번들 G-C 절 ≠ 원본 — 번들을 직접 고치지 말고 원본에서 고친 뒤 bash scripts/fpm-bundle-sync.sh"; fi
else
    bad "9 번들 SKILL 존재"
fi

echo "[C] 안내 CLI 실재 — 읽기 전용만 실행"
if [ ! -f "$ORG" ]; then
    skip "10~12 fbot-org.py 부재 — 조직 기능 미도입 환경"
else
    out="$(python3 "$ORG" check-pm --registered 2>&1)"; rc=$?
    if [ "$rc" = 0 ]; then ok "10 check-pm --registered rc 0 (등록 prj 전부 팀장)"; else bad "10 check-pm --registered rc=$rc" "$out"; fi
    out="$(python3 "$ORG" staff-local --prj 1 2>&1)"; rc=$?
    if [ "$rc" = 0 ] && printf '%s' "$out" | grep -q '"mode": "dry-run"'; then ok "11 staff-local(--apply 없음) = dry-run rc 0"
    else bad "11 staff-local dry-run rc=$rc" "$out"; fi
    out="$(python3 "$ORG" lead --prj 1 2>&1)"; rc=$?
    if [ "$rc" = 0 ] && printf '%s' "$out" | grep -q '"route": "inbox"'; then ok "12 lead --prj 1 → route inbox"
    else bad "12 lead --prj 1 rc=$rc" "$out"; fi
fi

echo
echo "결과: PASS $PASS / FAIL $FAIL / SKIP $SKIP"
[ "$FAIL" = 0 ]
