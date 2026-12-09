#!/bin/bash
# test_bootstrap_chief_seed_issue755.sh — Issue755 회귀 테스트 (tdd playlist `bootstrap-chief-seed`)
#
# 재설치하면 ~/.claude/data/aoa/registry.db 가 빈 스키마로 다시 생겨 총괄핀봇이 0명이 된다(2026-11-14 jma·fg1 실측).
# sh/fbot-bootstrap.sh 는 스키마만 만들고 총괄을 등재하지 않았다. 머신→개체명 대응은 사람이 읽는 문서 표에만 있었다.
#
# 무엇을 지키나
#   1. 매핑 파일에 이 머신 행이 있고 원장에 상비 총괄이 없으면 → 그 개체를 등재한다(role=chief·parent NULL·checkout)
#   2. 다시 돌려도 1명 그대로(멱등)
#   3. 원장에 다른 총괄이 이미 있으면 → 손대지 않고 갈림을 경고한다
#   4. 매핑에 이 머신이 없거나 매핑 파일이 없으면 → 등재하지 않고 매핑 경로를 알려 준다. 설치는 rc 0
#   5. 주석·형식이 틀린 행(bot_id 가 fbot-chief- 로 시작하지 않음)은 등재하지 않는다
#
# 격리: 임시 HOME·임시 AOA_MEMORY_DIR·FBOT_MACHINE 고정. 실행: bash scripts/test_bootstrap_chief_seed_issue755.sh
set -u
unset AOA_DECISION_POLICY FBOT_MACHINES_FILE

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bootstrap-chief.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }

# 상비 총괄 목록 — "bot_id|title|state" 를 줄바꿈으로
chiefs() {
    python3 - "$1/registry.db" <<'PY'
import sqlite3, sys
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
rows = c.execute("SELECT bot_id, title, state FROM bot WHERE role='chief' AND parent_bot_id IS NULL ORDER BY bot_id").fetchall()
print(";".join("|".join(map(str, r)) for r in rows))
PY
}

run_boot() {  # run_boot <home> <log> [env...]
    local h="$1" log="$2"; shift 2
    env HOME="$h" AOA_MEMORY_DIR="$h/.claude/data/aoa" FBOT_MACHINE=testhost "$@" \
        bash "$REPO/sh/fbot-bootstrap.sh" >"$log" 2>&1
}

echo "[test_bootstrap_chief_seed_issue755]"

# 1. 매핑 있음 + 빈 원장 → 등재
A="$SB/a"; mkdir -p "$A/.claude" "$A/.config/fpm"
printf '# 머신 개체명\nothermac fbot-chief-zzz 다른\ntesthost fbot-chief-testa 테스트\n' > "$A/.config/fpm/fbot-machines.txt"
run_boot "$A" "$SB/a1.log"; rc=$?
check "매핑 있음 bootstrap rc 0" "$rc" "0"
check "🔑 매핑된 개체를 상비 총괄로 등재" "$(chiefs "$A/.claude/data/aoa")" "fbot-chief-testa|테스트(총괄핀봇)|checkout"

# 2. 멱등
run_boot "$A" "$SB/a2.log"; rc=$?
check "재실행 rc 0" "$rc" "0"
check "🔑 재실행해도 총괄 1명 그대로" "$(chiefs "$A/.claude/data/aoa")" "fbot-chief-testa|테스트(총괄핀봇)|checkout"

# 3. 원장에 다른 총괄 → 무변경 + 갈림 경고
printf 'testhost fbot-chief-other 다른이\n' > "$A/.config/fpm/fbot-machines.txt"
run_boot "$A" "$SB/a3.log"; rc=$?
check "갈림 bootstrap rc 0" "$rc" "0"
check "🔑 다른 총괄이 있으면 원장을 바꾸지 않는다" "$(chiefs "$A/.claude/data/aoa")" "fbot-chief-testa|테스트(총괄핀봇)|checkout"
if grep -q "갈림" "$SB/a3.log"; then ok "갈림을 경고한다"; else fail "갈림을 경고한다"; fi

# 4. 매핑에 이 머신 없음 / 매핑 파일 없음 → 미등재 + 경로 안내
B="$SB/b"; mkdir -p "$B/.claude" "$B/.config/fpm"
printf 'othermac fbot-chief-zzz 다른\n' > "$B/.config/fpm/fbot-machines.txt"
run_boot "$B" "$SB/b.log"; rc=$?
check "미매핑 bootstrap rc 0" "$rc" "0"
check "🔑 미매핑이면 등재하지 않는다" "$(chiefs "$B/.claude/data/aoa")" ""
if grep -q "fbot-machines.txt" "$SB/b.log"; then ok "매핑 파일 경로를 안내한다"; else fail "매핑 파일 경로를 안내한다"; fi

N="$SB/n"; mkdir -p "$N/.claude"
run_boot "$N" "$SB/n.log"; rc=$?
check "매핑 파일 없음 bootstrap rc 0" "$rc" "0"
check "매핑 파일 없으면 등재하지 않는다" "$(chiefs "$N/.claude/data/aoa")" ""
if grep -q "fbot-machines.txt" "$SB/n.log"; then ok "없는 매핑 파일 경로를 안내한다"; else fail "없는 매핑 파일 경로를 안내한다"; fi

# 5. 형식이 틀린 행 — fbot-chief- 접두 아님
W="$SB/w"; mkdir -p "$W/.claude"
printf 'testhost fbot-lead-x 엉뚱\n' > "$SB/w-map.txt"
run_boot "$W" "$SB/w.log" FBOT_MACHINES_FILE="$SB/w-map.txt"; rc=$?
check "형식 오류 bootstrap rc 0" "$rc" "0"
check "🔑 fbot-chief- 가 아닌 id 는 등재하지 않는다" "$(chiefs "$W/.claude/data/aoa")" ""

# 6. FBOT_MACHINES_FILE 로 경로 지정
E="$SB/e"; mkdir -p "$E/.claude"
printf 'testhost fbot-chief-envy 엔비\n' > "$SB/e-map.txt"
run_boot "$E" "$SB/e.log" FBOT_MACHINES_FILE="$SB/e-map.txt"; rc=$?
check "env 경로 bootstrap rc 0" "$rc" "0"
check "FBOT_MACHINES_FILE 매핑으로 등재" "$(chiefs "$E/.claude/data/aoa")" "fbot-chief-envy|엔비(총괄핀봇)|checkout"

echo
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
