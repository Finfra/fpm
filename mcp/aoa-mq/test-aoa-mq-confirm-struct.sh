#!/usr/bin/env bash
# test-aoa-mq-confirm-struct.sh — mq [컨펌] 상신 구조 필드(title·ask·options) 회귀 (prj3#Issue1211)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#   설계 SSOT: ~/.claude/_doc_arch/aoa-mq.md «[컨펌] 구조 필드»
#
# 무엇을 지키나 — hub 결정 카드가 message 휴리스틱(접두 제거 + 첫 구절)에 의존하지 않도록 상신 항목이
#   title(≤64)·ask(≤140)·options(0~4, recommended ≤1)를 구조 필드로 받는다. message 는 하위 호환으로 유지되고,
#   필드 없는 옛 항목 enqueue 는 거부되지 않는다(소비처 prj1 이 휴리스틱을 계속 쓴다).
# 실행: bash ~/.claude/mcp/aoa-mq/test-aoa-mq-confirm-struct.sh   (exit 0 = 전부 PASS)
set -u
export LC_ALL=C.UTF-8 2>/dev/null || true
HERE="$(cd "$(dirname "$0")" && pwd)"
ENQ="$HERE/aoa-mq-enqueue.sh"
JQ=$(command -v jq || echo /usr/bin/jq)
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/mq/queue" "$TMP/mq/queue_done"
cat > "$TMP/policy.yml" <<'EOF'
h_categories: 배포,스토어,방침
exempt_sources: hub-board
EOF
export AOA_MQ_DIR="$TMP/mq" AOA_DECISION_POLICY="$TMP/policy.yml"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); echo "  ok   $1"; }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL $1"; }
nq()   { ls "$TMP/mq/queue" | grep -c '\.json$'; }
last() { ls -t "$TMP/mq/queue"/*.json 2>/dev/null | head -1; }
rep()  { python3 -c "import sys; print(sys.argv[1]*int(sys.argv[2]))" "$1" "$2"; }   # 한글 N자

# run <기대rc> <이름> <인자…> — rc 일치 + (거부면 큐 0증가 · 수용이면 1증가)
run() {
  local want="$1" name="$2"; shift 2
  local n0; n0=$(nq)
  "$ENQ" "$@" >"$TMP/out" 2>"$TMP/err"; local rc=$?
  local n1; n1=$(nq)
  if [ "$rc" != "$want" ]; then bad "$name — rc=$rc (기대 $want) · $(head -c 200 "$TMP/err")"; return; fi
  if [ "$want" = 0 ] && [ "$n1" -ne $((n0+1)) ]; then bad "$name — rc 0 인데 큐 파일 미생성"; return; fi
  if [ "$want" != 0 ] && [ "$n1" -ne "$n0" ]; then bad "$name — 거부했는데 큐 파일 생성"; return; fi
  # 거부 사유가 «플래그 미지원» 이면 검증이 아니라 미구현이다 — 공허한 통과 방지
  if [ "$want" != 0 ] && grep -q "알 수 없는 인자" "$TMP/err"; then bad "$name — 검증 거부가 아니라 플래그 미지원"; return; fi
  ok "$name"
}

MSG="[컨펌] [H:배포] prj26 Homebrew 반영 — 릴리스 노트 확정 후 배포"
OPTS='[{"label":"지금 배포","recommended":true},{"label":"내일 배포"},{"label":"보류"}]'

echo "== 구조 필드 수용 =="
run 0 "🔑 title+ask+options 수용" --message "$MSG" --due +0d --title "Homebrew 반영 배포" --ask "릴리스 노트 확정 후 지금 배포할까?" --options "$OPTS"
f=$(last)
[ "$("$JQ" -r .title "$f")" = "Homebrew 반영 배포" ] && ok "🔑 title 저장" || bad "🔑 title 저장 — $("$JQ" -c '.title' "$f")"
[ "$("$JQ" -r .ask "$f")" = "릴리스 노트 확정 후 지금 배포할까?" ] && ok "🔑 ask 저장" || bad "🔑 ask 저장 — $("$JQ" -c '.ask' "$f")"
"$JQ" -e '.options|length==3 and .[0].label=="지금 배포" and .[0].recommended==true and (.[1].recommended==false) and (.[2].recommended==false)' "$f" >/dev/null 2>&1 \
  && ok "options 저장 — label·recommended 정규화(미지정=false)" || bad "options 저장 — $("$JQ" -c '.options' "$f")"
[ "$("$JQ" -r .message "$f")" = "$MSG" ] && ok "🔑 message 하위 호환 유지" || bad "🔑 message 유지 — $("$JQ" -r .message "$f")"

run 0 "title+ask 만(옵션 0개) 수용" --message "$MSG" --due +0d --key k-noopt --title "배포 승인" --ask "배포 진행해도 되나?"
f=$(last)
"$JQ" -e '.title=="배포 승인" and (.options|type)=="array" and (.options|length)==0' "$f" >/dev/null 2>&1 \
  && ok "options 생략 시 빈 배열" || bad "options 생략 시 빈 배열 — $("$JQ" -c '[.title,.options]' "$f")"

run 0 "경계값: title 64자·ask 140자·옵션 4개(recommended 1)" --message "$MSG" --due +0d --key k-edge \
  --title "$(rep 가 64)" --ask "$(rep 나 140)" \
  --options '[{"label":"a","recommended":true},{"label":"b"},{"label":"c"},{"label":"d"}]'

echo "== 하위 호환 — 필드 없는 옛 항목 =="
run 0 "🔑 필드 없는 [컨펌] 은 거부되지 않는다" --message "[컨펌] [H:방침] 옛 형식 상신" --due +0d --key k-legacy
f=$(last)
"$JQ" -e 'has("title")|not' "$f" >/dev/null 2>&1 && "$JQ" -e 'has("ask")|not' "$f" >/dev/null 2>&1 && "$JQ" -e 'has("options")|not' "$f" >/dev/null 2>&1 \
  && ok "필드 미지정 시 title·ask·options 키 자체 미기록(null 기록 금지)" || bad "필드 미기록 — $("$JQ" -c 'keys' "$f")"
run 0 "[컨펌] 아닌 일반 항목도 영향 없음" --message "일반 리마인드" --due +1d

echo "== 검증 거부 (큐 파일 0) =="
run 1 "title 65자 거부"        --message "$MSG" --due +0d --key r1 --title "$(rep 가 65)" --ask "질문"
grep -q "title" "$TMP/err" && ok "거부 사유에 title 명시" || bad "거부 사유에 title 명시 — $(cat "$TMP/err")"
run 1 "ask 141자 거부"         --message "$MSG" --due +0d --key r2 --title "제목" --ask "$(rep 나 141)"
grep -q "ask" "$TMP/err" && ok "거부 사유에 ask 명시" || bad "거부 사유에 ask 명시 — $(cat "$TMP/err")"
run 1 "title 만 있고 ask 없음 거부(반쪽 구조)" --message "$MSG" --due +0d --key r3 --title "제목"
run 1 "ask 만 있고 title 없음 거부"           --message "$MSG" --due +0d --key r4 --ask "질문"
run 1 "options 만 있고 title·ask 없음 거부"   --message "$MSG" --due +0d --key r5 --options "$OPTS"
run 1 "options 5개 거부"       --message "$MSG" --due +0d --key r6 --title "t" --ask "a" \
  --options '[{"label":"1"},{"label":"2"},{"label":"3"},{"label":"4"},{"label":"5"}]'
run 1 "recommended 2개 거부"   --message "$MSG" --due +0d --key r7 --title "t" --ask "a" \
  --options '[{"label":"1","recommended":true},{"label":"2","recommended":true}]'
run 1 "빈 label 거부"          --message "$MSG" --due +0d --key r8 --title "t" --ask "a" --options '[{"label":""}]'
run 1 "label 없는 옵션 거부"   --message "$MSG" --due +0d --key r9 --title "t" --ask "a" --options '[{"recommended":true}]'
run 1 "options 가 배열 아님 거부" --message "$MSG" --due +0d --key r10 --title "t" --ask "a" --options '{"label":"x"}'
run 1 "options 가 JSON 아님 거부" --message "$MSG" --due +0d --key r11 --title "t" --ask "a" --options 'not-json'
run 1 "빈 title 거부"          --message "$MSG" --due +0d --key r12 --title "" --ask "a"
# 빈 문자열 인자와 «미지정» 이 구분돼야 한다 — --title "" 는 지정한 것이므로 거부

echo "== 재스케줄과 섞이면 거부 =="
id=$("$JQ" -r .id "$(last)")
run 1 "--reschedule 과 --title 병용 거부" --reschedule "$id" --due +1d --title "x" --ask "y"

echo "== MCP 서버 (aoa_mq_enqueue) =="
SRV="$HERE/server.py"
tools=$(printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 "$SRV" 2>/dev/null)
echo "$tools" | "$JQ" -e '[.result.tools[]|select(.name=="aoa_mq_enqueue")|.inputSchema.properties|has("title") and has("ask") and has("options")][0]' >/dev/null 2>&1 \
  && ok "🔑 inputSchema 에 title·ask·options 노출" || bad "🔑 inputSchema — $(echo "$tools" | head -c 200)"
echo "$tools" | "$JQ" -e '[.result.tools[]|select(.name=="aoa_mq_enqueue")|.inputSchema.properties.options|(.type=="array" and .maxItems==4)][0]' >/dev/null 2>&1 \
  && ok "options 스키마: array · maxItems 4" || bad "options 스키마"
echo "$tools" | "$JQ" -e '[.result.tools[]|select(.name=="aoa_mq_enqueue")|.inputSchema.properties|(.title.maxLength==64 and .ask.maxLength==140)][0]' >/dev/null 2>&1 \
  && ok "title maxLength 64 · ask maxLength 140 선언" || bad "maxLength 선언"
n0=$(nq)
call=$("$JQ" -nc --arg m "$MSG" --argjson o "$OPTS" \
  '{jsonrpc:"2.0",id:2,method:"tools/call",params:{name:"aoa_mq_enqueue",arguments:{message:$m,due:"+0d",key:"k-mcp",title:"MCP 제목",ask:"MCP 질문?",options:$o}}}')
printf '%s\n' "$call" | python3 "$SRV" >"$TMP/mcp.out" 2>/dev/null
n1=$(nq)
[ "$n1" -eq $((n0+1)) ] && ok "🔑 MCP 경유 enqueue 수용(큐 +1)" || bad "🔑 MCP 경유 — $(head -c 300 "$TMP/mcp.out")"
f=$(last)
"$JQ" -e '.title=="MCP 제목" and .ask=="MCP 질문?" and (.options|length)==3 and .options[0].recommended==true' "$f" >/dev/null 2>&1 \
  && ok "MCP 경유 필드가 큐 파일에 저장" || bad "MCP 경유 저장 — $("$JQ" -c '[.title,.ask,.options]' "$f")"
call=$("$JQ" -nc --arg m "$MSG" '{jsonrpc:"2.0",id:3,method:"tools/call",params:{name:"aoa_mq_enqueue",arguments:{message:$m,due:"+0d",key:"k-mcp2"}}}')
n0=$(nq); printf '%s\n' "$call" | python3 "$SRV" >"$TMP/mcp.out" 2>/dev/null
[ "$(nq)" -eq $((n0+1)) ] && ok "MCP 경유 필드 없는 옛 호출도 수용" || bad "MCP 옛 호출 — $(head -c 300 "$TMP/mcp.out")"

echo "== 정책 confirm_struct: auto|require (prj3#Issue1257) =="
# require 면 [컨펌] 은 title·ask 필수 — «수락(총괄) — 사람 결정으로 상신.» 처럼 정보 0 인 결정 카드를 등록 단계에서 막는다.
#   기본 auto = 종전(필드 없는 옛 상신 수용) — 상신 경로가 전부 구조 필드를 싣게 된 뒤 require 로 올린다(confirm_key 와 같은 단계적 전환)
printf 'confirm_struct: require\n' > "$TMP/mq/policy.yml"
run 1 "🔑 require: title·ask 없는 [컨펌] 거부" --message "$MSG" --due +0d --key cs1
grep -q "confirm_struct" "$TMP/err" && ok "거부 사유에 confirm_struct 명시" || bad "거부 사유 — $(cat "$TMP/err")"
grep -q -- "--title" "$TMP/err" && grep -q -- "--ask" "$TMP/err" && ok "거부 사유에 --title·--ask 필요 안내" || bad "거부 사유 안내 — $(cat "$TMP/err")"
run 0 "🔑 require: title·ask·anchor 있으면 통과 (anchor 필수화 — prj3#Issue1322_3)" --message "$MSG" --due +0d --key cs2 --title "Homebrew 배포" --ask "지금 배포할까?" --anchor prj9#Req1
run 1 "🔑 require: title·ask 만 있고 anchor 없으면 거부 (prj3#Issue1322_3)" --message "$MSG" --due +0d --key cs2b --title "Homebrew 배포" --ask "지금 배포할까?"
run 0 "require: [컨펌] 아닌 항목은 영향 없음" --message "일반 리마인드 cs" --due +1d --key cs3
run 0 "require: alert 도 영향 없음" --message "알림 cs" --alert
printf 'confirm_struct: require   # 인라인 주석이 붙어도 값은 require\n' > "$TMP/mq/policy.yml"
run 1 "🔑 인라인 주석이 붙은 require 도 적용(주석을 값에 섞지 않는다)" --message "$MSG" --due +0d --key cs4
printf 'confirm_struct: auto\n' > "$TMP/mq/policy.yml"
run 0 "auto: 필드 없는 옛 [컨펌] 수용(종전 동작)" --message "$MSG" --due +0d --key cs5
printf 'confirm_struct: bogus\n' > "$TMP/mq/policy.yml"
run 0 "알 수 없는 값은 auto 로 처리" --message "$MSG" --due +0d --key cs6
printf 'confirm_key: require   # 인라인 주석\n' > "$TMP/mq/policy.yml"
run 1 "🔑 confirm_key: require + 인라인 주석도 적용(종전엔 주석이 값에 섞여 조용히 auto 로 떨어졌다)" --message "[컨펌] [H:배포] 이슈 토큰 없는 결정" --due +0d
rm -f "$TMP/mq/policy.yml"

echo "== confirm_struct: require (prj3#Issue1267) =="
printf 'confirm_struct: require\n' > "$TMP/mq/policy.yml"
run 1 "🔑 require: title·ask 없는 [컨펌] 거부" --message "$MSG" --due +0d --key rq1
grep -q -- "--title" "$TMP/err" && grep -q -- "--ask" "$TMP/err" \
  && ok "🔑 require 거부 안내가 --title·--ask 를 명시(/mq-send 수동 호출자가 무엇을 넣을지 안다)" \
  || bad "🔑 require 거부 안내 — $(head -c 200 "$TMP/err")"
run 1 "require: ask 없는 반쪽 [컨펌] 거부" --message "$MSG" --due +0d --key rq2 --title "제목"
run 0 "🔑 require: title+ask+anchor 있으면 수용" --message "$MSG" --due +0d --key rq3 --title "제목" --ask "질문?" --anchor prj9#Req2
run 1 "🔑 require: anchor 없는 [컨펌] 거부 (결정은 Req 로 남는다 — prj3#Issue1322_3)" --message "$MSG" --due +0d --key rq3b --title "제목" --ask "질문?"
run 0 "require: 원천이 없으면 --no-anchor 사유로 수용" --message "$MSG" --due +0d --key rq3c --title "제목" --ask "질문?" --no-anchor "방침 결정 — 원천 없음"
run 0 "require: [컨펌] 이 아니면 필드 없이 수용" --message "일반 리마인드 메시지" --due +1d
rm -f "$TMP/mq/policy.yml"

echo
echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
