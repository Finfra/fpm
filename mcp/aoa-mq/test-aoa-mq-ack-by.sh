#!/usr/bin/env bash
# test-aoa-mq-ack-by.sh — «확정» 이 응답·실행을 구분한다 (prj3#Issue1184 · zarxiv P10 §5.3)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#   설계 SSOT: _doc_arch/aoa-mq/01-overview-storage.md «ACK 주체·실행 역참조»
#
# 왜: 큐의 confirmed 는 «응답이 있었다» 만 뜻했다 — 누가 ACK 했는지(approved_by 는 [진행] 착수에만),
#   그 뒤 실행됐는지(핸드오프 승격 8건이 confirmed 로 남은 채 접수대장 4건 미처리 3주+)를 담지 않았다.
#   A MCP ack → acked_by(세션 sid · FBOT_ID 면 bot:<id>) · dismissed 면 dismissed_by
#   B tick inbox confirm/dismiss → acked_by(hub 클릭 기본 human:/mq · `confirm:<by>` 인자)
#   C handoff done/promote → queue_done 원 항목 execution{state: consumed|promoted, to, ts}
#   D digest «확정-미실행» 절 — H 확정인데 execution 없음·promoted 만 나열, consumed 는 제외 · server list 머리 건수
#
# 사용법: bash test-aoa-mq-ack-by.sh   (격리 큐 — 실 큐·repo 무변경)   종료코드 0=전부 통과
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
TICK="$HERE/aoa-mq-tick.sh"; HO="$HERE/aoa-mq-handoff.sh"; DIG="$HERE/aoa-mq-digest.sh"; SRV="$HERE/server.py"
T=$(mktemp -d "${TMPDIR:-/tmp}/aoa-mq-ackby.XXXXXX"); T=$(cd "$T" && pwd)
trap 'rm -rf "$T"' EXIT
export SELECTION_POLICY="$T/no-selection.yml" AOA_MEMORY_DIR="$T/no-aoa" AOA_MQ_LOCK_WAIT=3
unset FBOT_ID
mkdir -p "$T/home" "$T/_git/___pm" "$T/repoA"
cat > "$T/_git/___pm/Projects.md" <<MD
| id | 이름 | 설명 | 상태 | 경로 |
| :- | :--- | :--- | :--- | :--- |
| 71 | repoA | x | 활성 | \`$T/repoA\` |
MD
printf '# Request Management\n* Req HWM: 0\n\n# 📥 접수\n\n# ✅ 완료\n' > "$T/repoA/Request.md"
git -C "$T/repoA" init -q
printf '#!/bin/bash\nexit 0\n' > "$T/fake-claude"; chmod +x "$T/fake-claude"

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  ✅ %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  ❌ %s\n' "$1"; }
chk() { if eval "$2"; then ok "$1"; else bad "$1 — ${3:-}"; fi; }

newmq() { local d="$T/mq-$1"; rm -rf "$d"; mkdir -p "$d/queue" "$d/queue_done" "$d/handoff"
  printf 'allow_wip_autostart: false\nexec_track_days: 30\n' > "$d/policy.yml"; echo "$d"; }
put() { printf '{ "id": "%s", "type": "scheduled", "kind": "pre", "ask_count": 0, "source": "claude@repoA", "created_ts": "2026-10-01T10:00:00", %s }\n' "$2" "$3" > "$1/queue/$2.json"; }
dfld() { jq -r "$3" "$1/queue_done/$2.json" 2>/dev/null; }
mcp_ack() { # $1=큐 $2..=json args
  local d="$1"; shift
  AOA_MQ_DIR="$d" python3 - "$SRV" "$@" <<'PY'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("srv", sys.argv[1]); m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
print(m.t_ack(json.loads(sys.argv[2])))
PY
}
run_tick() { local d="$1"; shift
  AOA_MQ_DIR="$d" AOA_MQ_CWD="$T/home" HTM_SERVER_PORT=1 AOA_MQ_CLAUDE_BIN="$T/fake-claude" \
    bash "$TICK" --no-ask-wait "$@" >/dev/null 2>&1; }

echo "▶ A MCP ack 주체"
Q=$(newmq a)
put "$Q" A1 '"status":"due","message":"[컨펌] [H:배포] prj71 출고"'
put "$Q" A2 '"status":"due","message":"[컨펌] [H:배포] prj71 기각 건"'
put "$Q" A3 '"status":"due","message":"[컨펌] [H:방침] 봇이 닫는 건"'
mcp_ack "$Q" '{"id":"A1","status":"confirmed","result":"했음"}' >/dev/null
chk "A1 confirmed → acked_by 기록(세션)" '[ -n "$(dfld "$Q" A1 ".acked_by // empty")" ]' "$(dfld "$Q" A1 .)"
chk "A1 acked_by 는 session: 접두" '[[ "$(dfld "$Q" A1 .acked_by)" == session:* ]]' "$(dfld "$Q" A1 .acked_by)"
mcp_ack "$Q" '{"id":"A2","status":"dismissed","note":"중복"}' >/dev/null
chk "A2 dismissed → dismissed_by 기록" '[ -n "$(dfld "$Q" A2 ".dismissed_by // empty")" ]'
chk "A2 dismissed_by == acked_by" '[ "$(dfld "$Q" A2 .dismissed_by)" = "$(dfld "$Q" A2 .acked_by)" ]'
FBOT_ID=fbot-chief-x mcp_ack "$Q" '{"id":"A3","status":"confirmed"}' >/dev/null
chk "A3 봇 세션 ack → acked_by bot:<FBOT_ID>" '[ "$(dfld "$Q" A3 .acked_by)" = "bot:fbot-chief-x" ]' "$(dfld "$Q" A3 .acked_by)"
chk "A3 by 명시 우선" 'out=$(put "$Q" A4 "\"status\":\"due\",\"message\":\"x\""; mcp_ack "$Q" "{\"id\":\"A4\",\"status\":\"confirmed\",\"by\":\"human:chat\"}"); [ "$(dfld "$Q" A4 .acked_by)" = "human:chat" ]' "$(dfld "$Q" A4 .acked_by)"

echo "▶ B tick inbox confirm/dismiss 주체"
Q=$(newmq b); IB="$T/inbox-b"; rm -rf "$IB"; mkdir -p "$IB"
put "$Q" B1 '"status":"due","message":"[컨펌] [H:배포] hub 클릭"'
put "$Q" B2 '"status":"due","message":"[컨펌] [H:배포] discord 기각"'
printf '{"question":"aoa-mq-ack:B1:confirm"}\n' > "$IB/b1.json"
printf '{"question":"aoa-mq-ack:B2:dismiss:human:discord"}\n' > "$IB/b2.json"
AOA_MQ_INBOX_DIR="$IB" run_tick "$Q" --consume-only
chk "B1 hub confirm → acked_by human:/mq" '[ "$(dfld "$Q" B1 .acked_by)" = "human:/mq" ]' "$(dfld "$Q" B1 .acked_by)"
chk "B2 dismiss:<by> → dismissed_by human:discord" '[ "$(dfld "$Q" B2 .dismissed_by)" = "human:discord" ]' "$(dfld "$Q" B2 .dismissed_by)"
chk "B2 status dismissed" '[ "$(dfld "$Q" B2 .status)" = dismissed ]'

echo "▶ C handoff 소비·승격 → execution 역참조"
Q=$(newmq c)
for id in C1 C2; do
  printf '{"id":"%s","type":"scheduled","kind":"pre","source":"claude@repoA","message":"[컨펌] [H:배포] %s","status":"confirmed","acked":true,"ack_ts":"2026-10-20T10:00:00","acked_by":"human:/mq"}\n' "$id" "$id" > "$Q/queue_done/$id.json"
  printf '{"id":"%s","source":"claude@repoA","message":"[컨펌] [H:배포] %s","action":"confirmed","ack_ts":"2026-10-20T10:00:00"}\n' "$id" "$id" > "$Q/handoff/$id.json"
done
HOME="$T" AOA_MQ_DIR="$Q" AOA_MQ_CWD="$T/home" bash "$HO" done C1 --note "세션이 처리" >/dev/null 2>&1
chk "C1 done → execution.state consumed" '[ "$(dfld "$Q" C1 .execution.state)" = consumed ]' "$(dfld "$Q" C1 .execution)"
chk "C1 execution.ts 있음" '[ -n "$(dfld "$Q" C1 ".execution.ts // empty")" ]'
HOME="$T" AOA_MQ_DIR="$Q" AOA_MQ_CWD="$T/home" bash "$HO" promote C2 >/dev/null 2>&1
chk "C2 promote → execution.state promoted" '[ "$(dfld "$Q" C2 .execution.state)" = promoted ]' "$(dfld "$Q" C2 .execution)"
chk "C2 execution.to 에 Req 번호" '[[ "$(dfld "$Q" C2 .execution.to)" == *"Req1"* ]]' "$(dfld "$Q" C2 .execution.to)"

echo "▶ D digest «확정-미실행» 절 · server list 건수"
Q=$(newmq d)
mk_done() { printf '{"id":"%s","type":"scheduled","kind":"pre","source":"claude@repoA","message":"%s","status":"%s","acked":true,"ack_ts":"%s","acked_by":"human:/mq"%s}\n' "$1" "$2" "$3" "$4" "${5:-}" > "$Q/queue_done/$1.json"; }
TS=$(date '+%Y-%m-%dT%H:%M:%S' -d '-5 days' 2>/dev/null || date -v-5d '+%Y-%m-%dT%H:%M:%S')
mk_done D1 "[컨펌] [H:배포] 미실행 건" confirmed "$TS"
mk_done D2 "[컨펌] [H:보안] 승격만 된 건" confirmed "$TS" ',"execution":{"state":"promoted","to":"x/Request.md 📥 접수 Req3","ts":"2026-10-22T00:00:00"}'
mk_done D3 "[컨펌] [H:배포] 소비된 건" confirmed "$TS" ',"execution":{"state":"consumed","ts":"2026-10-22T00:00:00"}'
mk_done D4 "그냥 리마인드" confirmed "$TS"
mk_done D5 "[컨펌] [H:배포] 기각 건" dismissed "$TS"
put "$Q" D9 '"status":"pending","due_ts":"2099-01-01T00:00:00","message":"열린 건"'
AOA_MQ_DIR="$Q" bash "$DIG" >/dev/null 2>&1
L="$Q/Aoa-mq-list.md"
chk "D 절 «확정-미실행» 존재" 'grep -q "확정-미실행" "$L"' "$(head -40 "$L")"
sec=$(awk '/확정-미실행/{s=1} s' "$L")
chk "D1 execution 없는 H 확정 → 나열" 'grep -q "D1" <<<"$sec"' "$sec"
chk "D2 promoted → 나열(승격처 표시)" 'grep -q "D2" <<<"$sec" && grep -q "Req3" <<<"$sec"' "$sec"
chk "D3 consumed → 제외" '! grep -q "D3" <<<"$sec"'
chk "D4 H 태그 없음 → 제외" '! grep -q "D4" <<<"$sec"'
chk "D5 dismissed → 제외" '! grep -q "D5" <<<"$sec"'
chk "D 경과일 표시" 'grep -Eq "[0-9]+일" <<<"$sec"' "$sec"
out=$(AOA_MQ_DIR="$Q" python3 - "$SRV" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("srv", sys.argv[1]); m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m); print(m.t_list({}))
PY
)
chk "D server list 머리에 확정-미실행 2건" 'grep -q "확정-미실행 2건" <<<"$out"' "$(head -3 <<<"$out")"

echo; echo "통과 $PASS · 실패 $FAIL"
[ "$FAIL" -eq 0 ]
