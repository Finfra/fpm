#!/usr/bin/env bash
# test-aoa-mq-decision-count.sh — [컨펌] 결정 묶음의 결정 수 decision_count (prj3#Issue1186 · zarxiv P10 §5.2)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
# 왜: 총괄이 H 결정을 하루 한 «결정 묶음» 으로 올리므로 큐 항목 1건 ≠ 결정 1건. 묶음 안 결정 수가 없으면
#   건수 추이를 비교할 수 없다. 기본(미지정)은 필드 부재 = 1건으로 읽는다(마이그레이션 없음).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ENQ="$HERE/aoa-mq-enqueue.sh"; DIG="$HERE/aoa-mq-digest.sh"; SRV="$HERE/server.py"
JQ=$(command -v jq || echo /usr/bin/jq)
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/mq/queue" "$TMP/mq/queue_done" "$TMP/home/.claude"
export AOA_MQ_DIR="$TMP/mq"
cd "$TMP/home/.claude" || exit 1
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; }
enq() { "$ENQ" --json --due +0d "$@" >"$TMP/out" 2>"$TMP/err"; }
field() { local p; p=$("$JQ" -r .path "$TMP/out" 2>/dev/null); "$JQ" -r "$1" "$p" 2>/dev/null; }

echo "== decision_count (Issue1186) =="
enq --message "[컨펌] [H:배포] 묶음 상신 — prj7 출고·prj9 공개·prj3 가입" --decision-count 3
[ "$(field '.decision_count // ""')" = 3 ] && ok "🔑 --decision-count 3 → decision_count=3(숫자)" \
  || bad "decision_count — '$(field '.decision_count')' $(head -c 200 "$TMP/err")"
P3=$("$JQ" -r .path "$TMP/out")
enq --message "[컨펌] [H:방침] 결정 1건"
[ "$(field 'has("decision_count")')" = false ] && ok "미지정 → 필드 부재(= 1건, 마이그레이션 없음)" || bad "미지정 — $(field '.decision_count')"
enq --message "[컨펌] [H:방침] 잘못된 값" --decision-count 0; rc=$?
[ "$rc" != 0 ] && ok "0 은 거부(rc=$rc)" || bad "0 수용됨"
enq --message "[컨펌] [H:방침] 잘못된 값" --decision-count abc; rc=$?
[ "$rc" != 0 ] && ok "비숫자 거부(rc=$rc)" || bad "비숫자 수용됨"

echo "== digest 표시 =="
AOA_MQ_DIR="$TMP/mq" bash "$DIG" >/dev/null 2>&1
L="$TMP/mq/Aoa-mq-list.md"
grep -q "결정 묶음: 3건" "$L" && ok "digest 상세에 «결정 묶음: 3건»" || bad "digest 표시 없음: $(grep -c . "$L")줄"
n=$(grep -c "결정 묶음" "$L")
[ "$n" = 1 ] && ok "부재 항목엔 표시하지 않는다(1건만)" || bad "표시 수 $n"

echo "== MCP enqueue 통과 =="
out=$(AOA_MQ_DIR="$TMP/mq" python3 - "$SRV" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("srv", sys.argv[1]); m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
print(m.t_enqueue({"message": "[컨펌] [H:배포] mcp 묶음", "due": "+0d", "decision_count": 2}))
PY
)
f=$(ls -t "$TMP/mq/queue"/*.json | head -1)
[ "$("$JQ" -r '.decision_count // ""' "$f")" = 2 ] && ok "aoa_mq_enqueue decision_count → helper 전달" || bad "MCP 전달 — $("$JQ" -c . "$f" | head -c 200) · $out"
grep -q '"decision_count"' "$SRV" && ok "스키마에 decision_count" || bad "스키마 없음"

echo; echo "pass=$PASS fail=$FAIL"
[ "$FAIL" -eq 0 ]
