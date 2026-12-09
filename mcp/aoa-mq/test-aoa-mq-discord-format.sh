#!/usr/bin/env bash
# test-aoa-mq-discord-format.sh — aoa-mq Discord 통지 과다·과밀 해소 (prj3#Issue1319)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 이슈 등록 후 처리.
#
# 무엇을 지키나 (clawM4 DM 최근 100통 중 aoa-mq 발 67통 실측):
#   ① 사람 ACK(acked_by human:*)의 «응답 접수» 는 어느 모드에서도 무발송(본인 행동의 메아리). 기본 notify_on_response=off,
#      batch 는 tick 당 1통(🟢 종결 N건 + 제목 최대 5줄 + 외 M건 → /mq). spawn 거부·취소만 예외 1줄.
#   ② 확인 요청 = 항목당 1줄 — title 우선, 없으면 message 첫 구절. `➕ 병합`·URL·fbotreq-·fbot-inbox.py 는 싣지 않는다.
#   ③ 형식 — 헤더 1줄 / 빈 줄 / 항목(항목 사이 빈 줄) / 빈 줄 / 링크. 2000자·줄 상한 안, 넘치면 `외 N건`.
#   ④ 형식 함수 aoa_mq_oc_format 은 lib 한 곳 — handoff·wip 통지도 같은 형식(헤더 1줄 + 링크).
# 실 Discord·실 큐 무접촉 — AOA_MQ_DIR 샌드박스 · 가짜 openclaw(PATH, 발송문 스냅샷) · 가짜 hub(로컬 포트).
# 실행: bash ~/.claude/mcp/aoa-mq/test-aoa-mq-discord-format.sh   (exit 0 = 전부 PASS)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
TICK="$HERE/aoa-mq-tick.sh"
LIB="$HERE/aoa-mq-lib.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/aoa-mq-dcfmt.XXXXXX"); T=$(cd "$T" && pwd)
HUBPID=""
trap '[ -n "$HUBPID" ] && kill "$HUBPID" 2>/dev/null; [ -n "${KEEP:-}" ] && echo "KEEP: $T" || rm -rf "$T"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  ✅ %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  ❌ %s\n' "$1"; }
chk() { if eval "$2"; then ok "$1"; else bad "$1 — ${3:-}"; fi; }

mkdir -p "$T/bin" "$T/home"
cat > "$T/bin/openclaw" <<'SH'
#!/bin/bash
[ "${1:-}" = "--version" ] && { echo "fake 0.0"; exit 0; }
# 발송문 스냅샷 — `--message` 다음 인자 전체를 발송 1건 = 파일 1개로 남긴다(줄·빈 줄 보존)
n=$(ls "$FAKE_OC_DIR" 2>/dev/null | wc -l | tr -d ' ')
msg=""; while [ $# -gt 0 ]; do [ "$1" = "--message" ] && { msg="$2"; break; }; shift; done
printf '%s' "$msg" > "$FAKE_OC_DIR/$(printf '%03d' $((n+1))).txt"
exit 0
SH
chmod +x "$T/bin/openclaw"
export FAKE_OC_DIR="$T/oc"; mkdir -p "$FAKE_OC_DIR"

cat > "$T/hub.py" <<'PY'
import http.server, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def _r(self):
        p = self.path.split("?")[0]
        body = {"advertise_url": "http://hub.test"} if p == "/healthz" else \
               {"token": "tok", "cwd_hash": "h"} if p == "/register" else {}
        b = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    do_GET = do_POST = _r
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
open(sys.argv[1], "w").write(str(s.server_address[1]))
s.serve_forever()
PY
python3 "$T/hub.py" "$T/port" &
HUBPID=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -s "$T/port" ] && break; sleep 0.5; done
PORT=$(cat "$T/port" 2>/dev/null)
[ -n "$PORT" ] || { echo "❌ 가짜 hub 기동 실패"; exit 1; }

Q="$T/mq"
reset_q() { rm -rf "$Q" "$FAKE_OC_DIR"; mkdir -p "$Q/queue" "$Q/queue_done" "$Q/handoff" "$FAKE_OC_DIR"; }
policy() { # $@ = 덮어쓸 정책 줄 — pol() 은 첫 줄이 이기므로 덮어쓰기 줄을 먼저 쓴다
  { printf '%s\n' "$@"; printf '%s\n' "discord_account: acct-test" "discord_target: tgt-test" "allow_wip_autostart: false" \
      "notify_on_wip_stale: false" "notify_on_handoff_stale: false" "notify_on_ask: false"; } > "$Q/policy.yml"
}
put() { # $1=id $2=message $3=추가 json(쉼표 없이, 비면 생략)
  jq -n --arg id "$1" --arg m "$2" '{id:$id,type:"scheduled",kind:"pre",status:"due",ask_count:1,source:"t",message:$m}' > "$Q/queue/$1.json"
  [ -n "${3:-}" ] && { jq ". + {$3}" "$Q/queue/$1.json" > "$Q/q.tmp" && mv "$Q/q.tmp" "$Q/queue/$1.json"; }
  return 0
}
run_tick() {
  PATH="$T/bin:$PATH" AOA_MQ_DIR="$Q" AOA_MQ_CWD="$T/home" HTM_SERVER_PORT="$PORT" \
    bash "$TICK" --force-render --no-ask-wait >/dev/null 2>&1
}
sent() { ls "$FAKE_OC_DIR" 2>/dev/null | wc -l | tr -d ' '; }
msg1() { cat "$FAKE_OC_DIR/001.txt" 2>/dev/null; }
inbox_ack() { # $1=id $2=confirm|dismiss $3=by — hub 폼 클릭 대신 inbox 응답(테스트 주입구)
  mkdir -p "$T/ib"; printf '{"question":"aoa-mq-ack:%s:%s:%s"}\n' "$1" "$2" "$3" > "$T/ib/$1.json"
}
run_tick_ack() { # inbox 소비 경로를 태운다 (AOA_MQ_INBOX_DIR 주입구)
  PATH="$T/bin:$PATH" AOA_MQ_DIR="$Q" AOA_MQ_CWD="$T/home" HTM_SERVER_PORT="$PORT" AOA_MQ_INBOX_DIR="$T/ib" \
    bash "$TICK" --force-render --no-ask-wait >/dev/null 2>&1
}

# ════════════════════════════════════════════════════════════════
echo "▶ A. 형식 함수 aoa_mq_oc_format — lib 한 곳 (③·④)"
# shellcheck source=/dev/null
. "$LIB"
chk "aoa_mq_oc_format 함수가 lib 에 있다" 'declare -F aoa_mq_oc_format >/dev/null' "함수 부재"
if declare -F aoa_mq_oc_format >/dev/null; then
  # 출력은 전역 OC_TEXT·OC_SHOWN (stdout 아님 — 서브셸에서 OC_SHOWN 이 사라지지 않게). 입력은 파일 리다이렉트로 준다
  printf '%s\n' "• 첫째 항목" "🆕 둘째 항목" > "$T/in"
  aoa_mq_oc_format "📬 확인 요청 2건" "http://hub.test/mq" 17 2000 처리 < "$T/in"; out=$OC_TEXT
  exp=$'📬 확인 요청 2건\n\n• 첫째 항목\n\n🆕 둘째 항목\n\n처리 → http://hub.test/mq'
  chk "헤더/빈 줄/항목(사이 빈 줄)/빈 줄/링크" '[ "$out" = "$exp" ]' "$out"
  # 항목 20개 — 17줄 상한 안, 잘린 만큼 외 N건
  for i in $(seq 1 20); do echo "• 항목 $i"; done > "$T/in"
  aoa_mq_oc_format "📬 확인 요청 20건" "http://hub.test/mq" 17 2000 처리 < "$T/in"; out=$OC_TEXT; shown_g=$OC_SHOWN
  lines=$(printf '%s\n' "$out" | wc -l | tr -d ' ')
  chk "줄 상한 17 안" '[ "$lines" -le 17 ]' "lines=$lines"
  chk "넘친 항목은 마지막 줄에 외 N건 → 링크" 'printf "%s\n" "$out" | tail -1 | grep -Eq "^외 [0-9]+건 → http://hub.test/mq$"' "$(printf '%s\n' "$out" | tail -1)"
  shown=$(printf '%s\n' "$out" | grep -c '^• 항목')
  more=$(printf '%s\n' "$out" | tail -1 | sed -E 's/^외 ([0-9]+)건.*/\1/')
  chk "보인 항목 + 외 N건 = 20" '[ $((shown+more)) -eq 20 ]' "shown=$shown more=$more"
  chk "OC_SHOWN 에 보인 항목 수" '[ "$shown_g" -eq "$shown" ]' "OC_SHOWN=$shown_g shown=$shown"
  # 항목 상한(6번째 인자) — batch 는 5줄
  aoa_mq_oc_format "H" "http://hub.test/mq" 17 2000 확인 5 < "$T/in"; out=$OC_TEXT
  chk "항목 상한 5 → 5줄 + 외 15건" '[ "$(printf "%s\n" "$out" | grep -c "^• 항목")" = 5 ] && printf "%s\n" "$out" | tail -1 | grep -q "^외 15건 → "' "$out"
  # 글자 상한 — 항목이 길면 항목 수를 줄여 상한 안
  for i in $(seq 1 7); do printf '• %0100d\n' 0 | tr '0' 'ㄱ'; done > "$T/in"
  aoa_mq_oc_format "H" "http://hub.test/mq" 17 300 처리 < "$T/in"; out=$OC_TEXT
  len=$(printf '%s' "$out" | jq -Rs length)
  chk "글자 상한(300) 안" '[ "$len" -le 300 ]' "len=$len"
  # 항목 0개 — handoff·wip 형식(헤더 1줄 + 링크)
  aoa_mq_oc_format "📥 미소비 handoff 3건" "http://hub.test/mq" 17 2000 처리 < /dev/null; out=$OC_TEXT
  chk "항목 0개: 헤더 / 빈 줄 / 링크" '[ "$out" = "$(printf "📥 미소비 handoff 3건\n\n처리 → http://hub.test/mq")" ]' "$out"
  # 링크 없음 — 죽은 링크를 만들지 않고 사실을 남긴다
  aoa_mq_oc_format "H" "" 17 2000 처리 < /dev/null; out=$OC_TEXT
  chk "링크 없음 → 링크 줄 대신 사유 1줄" 'printf "%s\n" "$out" | tail -1 | grep -q "링크 없음"' "$out"
fi

echo "▶ B. 제목 줄 aoa_mq_oc_title — 병합·URL·기계 토큰 제거 (②)"
chk "aoa_mq_oc_title 함수가 lib 에 있다" 'declare -F aoa_mq_oc_title >/dev/null' "함수 부재"
if declare -F aoa_mq_oc_title >/dev/null; then
  mk() { jq -n --arg m "$1" --arg t "${2:-}" '{message:$m} + (if $t=="" then {} else {title:$t} end)' > "$T/t.json"; }
  mk "[컨펌] [H:배포] 스토어 제출 — 심사 대기 중. ➕ 병합 [컨펌] [H:배포] 다른 건 — 상세" ; r=$(aoa_mq_oc_title "$T/t.json")
  chk "첫 ' — ' 앞까지, ➕ 병합 이하 제거" '[ "$r" = "[컨펌] [H:배포] 스토어 제출" ]' "$r"
  mk "[컨펌] [H:비용] https://appstoreconnect.apple.com/apps/123/xyz 결제 승인 필요" ; r=$(aoa_mq_oc_title "$T/t.json")
  chk "URL 원문 제거" '! printf "%s" "$r" | grep -q "http"' "$r"
  mk "[컨펌] [H:방침] 총괄이 요청 fbotreq-1794052723-47001175 를 수락 — 결정 뒤 \`fbot-inbox.py reply --id fbotreq-1794052723-47001175 --status done|rejected\` 로 닫는다" ; r=$(aoa_mq_oc_title "$T/t.json")
  chk "fbotreq-·fbot-inbox.py 제거" '! printf "%s" "$r" | grep -Eq "fbotreq-|fbot-inbox"' "$r"
  mk "$(printf '[컨펌] [H:보안] %0200d' 0 | tr '0' 'ㄱ')" ; r=$(aoa_mq_oc_title "$T/t.json")
  chk "60자 안팎으로 자르고 …" '[ "${#r}" -le 62 ] && printf "%s" "$r" | grep -q "…$"' "len=${#r} $r"
  mk "[컨펌] [H:보안] 긴 본문 — 상세 설명" "키 교체 승인" ; r=$(aoa_mq_oc_title "$T/t.json")
  chk "title 이 있으면 title 우선" '[ "$r" = "키 교체 승인" ]' "$r"
  mk "첫 문장입니다. 둘째 문장은 싣지 않는다" ; r=$(aoa_mq_oc_title "$T/t.json")
  chk "구분자 ' — ' 없으면 첫 문장 앞까지" '[ "$r" = "첫 문장입니다" ]' "$r"
fi

# ════════════════════════════════════════════════════════════════
echo "▶ C. 응답 접수 — 기본 off · 사람 ACK 무발송 · batch 1통 (①)"
reset_q; policy                                   # notify_on_response 미지정 = 기본 off
put H1 "[컨펌] [H:배포] 사람이 눌렀다" ; inbox_ack H1 confirm "human:/mq"
run_tick_ack
chk "기본(off): 종결은 일어났다" '[ -f "$Q/queue_done/H1.json" ]' "queue_done 에 없음"
chk "기본(off): Discord 0통" '[ "$(sent)" = 0 ]' "sent=$(sent)"

reset_q; policy "notify_on_response: batch"
put H2 "[컨펌] [H:배포] 사람이 눌렀다" ; inbox_ack H2 confirm "human:/mq"
run_tick_ack
chk "batch: 사람 ACK(human:/mq) 무발송" '[ "$(sent)" = 0 ]' "sent=$(sent)"

reset_q; policy "notify_on_response: batch"
for i in 1 2 3 4 5 6 7; do
  put "S$i" "세션 종결 항목 $i — 상세 설명 fbotreq-111-$i https://x.test/$i" ; inbox_ack "S$i" confirm "session:mcp"
done
put "H3" "사람이 누른 건" ; inbox_ack H3 confirm "human:/mq"
# 인박스 파일 1개에 응답 1건이라 위 inbox_ack 가 덮어쓴다 → 항목별 파일로 분리
rm -rf "$T/ib"; mkdir -p "$T/ib"
for i in 1 2 3 4 5 6 7; do printf '{"question":"aoa-mq-ack:S%s:confirm:session:mcp"}\n' "$i" > "$T/ib/s$i.json"; done
printf '{"question":"aoa-mq-ack:H3:confirm:human:/mq"}\n' > "$T/ib/h3.json"
run_tick_ack
chk "batch: 세션 종결 7 + 사람 1 → 1통" '[ "$(sent)" = 1 ]' "sent=$(sent)"
m=$(msg1)
chk "batch 헤더 🟢 종결 7건 (사람 ACK 제외)" 'printf "%s\n" "$m" | head -1 | grep -q "^🟢 종결 7건"' "$(printf '%s\n' "$m" | head -1)"
chk "batch 제목 최대 5줄" '[ "$(printf "%s\n" "$m" | grep -c "^• ")" = 5 ]' "$m"
chk "batch 끝줄 외 2건 → /mq" 'printf "%s\n" "$m" | tail -1 | grep -q "^외 2건 → http://hub.test/mq$"' "$(printf '%s\n' "$m" | tail -1)"
chk "batch 본문에 fbotreq-·URL 없음" '! printf "%s" "$m" | grep -Eq "fbotreq-|https://x.test"' "$m"
chk "batch 본문에 사람이 누른 건 없음" '! printf "%s" "$m" | grep -q "사람이 누른 건"' "$m"

echo "▶ C2. 사람이 볼 결과(spawn 거부·취소) — 사람 ACK 여도 1줄 발송"
reset_q; policy "notify_on_response: off" "allow_on_confirm_exec: true" "exec_whitelist: only-this.sh"
put X1 "[컨펌] [H:배포] 실행 요청" 'on_response:{confirm:{kind:"spawn",cmd:"/bin/echo hi"}}' ; inbox_ack X1 confirm "human:/mq"
run_tick_ack
chk "spawn 거부(whitelist): 발송 1통" '[ "$(sent)" = 1 ]' "sent=$(sent)"
m=$(msg1)
chk "발송문이 1줄이고 거부 사유를 담는다" '[ "$(printf "%s\n" "$m" | grep -c .)" -le 3 ] && printf "%s" "$m" | grep -q "spawn 거부(whitelist)"' "$m"

# ════════════════════════════════════════════════════════════════
echo "▶ D. 확인 요청 — 항목당 1줄 · 빈 줄 구분 · 링크 1개 (②③)"
reset_q; policy "notify_on_ask: true" "ask_nag_backoff_days: 0,1,3,7"
put Q1 "[컨펌] [H:배포] 스토어 제출 — 심사 대기. ➕ 병합 [컨펌] [H:배포] 다른 건 — 상세 https://appstoreconnect.apple.com/x"
put Q2 "[컨펌] [H:방침] 총괄 수락 fbotreq-1794052723-47001175 — 결정 뒤 \`fbot-inbox.py reply --id fbotreq-1794052723-47001175 --status done|rejected\` 로 닫는다"
put Q3 "본문은 길다 — 상세" 'title:"카드 제목 우선"'
run_tick
chk "확인 요청 발송 1통" '[ "$(sent)" = 1 ]' "sent=$(sent)"
m=$(msg1)
chk "헤더 1줄 📬 확인 요청 3건" 'printf "%s\n" "$m" | head -1 | grep -q "^📬 확인 요청 3건"' "$(printf '%s\n' "$m" | head -1)"
chk "헤더 다음 줄은 빈 줄" '[ -z "$(printf "%s\n" "$m" | sed -n 2p)" ]' "$m"
chk "항목 3줄(제목 1줄씩)" '[ "$(printf "%s\n" "$m" | grep -Ec "^(•|🆕) ")" = 3 ]' "$m"
chk "항목 사이 빈 줄" '[ "$(printf "%s\n" "$m" | grep -c "^$")" -ge 4 ]' "빈 줄 수=$(printf '%s\n' "$m" | grep -c '^$')"
chk "title 우선 반영" 'printf "%s" "$m" | grep -q "카드 제목 우선"' "$m"
chk "➕ 병합·URL·fbotreq-·fbot-inbox.py 없음" '! printf "%s" "$m" | grep -Eq "➕|https?://appstore|fbotreq-|fbot-inbox"' "$m"
chk "링크는 끝에 1개 (처리 → /mq)" '[ "$(printf "%s" "$m" | grep -c "hub.test")" = 1 ] && printf "%s\n" "$m" | tail -1 | grep -q "^처리 → http://hub.test/mq$"' "$m"
chk "2000자 안" '[ "${#m}" -le 2000 ]' "len=${#m}"
chk "표지(discord_notified_ts) 기록" '[ -n "$(jq -r .discord_notified_ts "$Q/queue/Q1.json")" ]'

echo "▶ D2. 항목이 많아도 1통 · 17줄 안 · 보인 항목만 표지"
reset_q; policy "notify_on_ask: true" "ask_nag_backoff_days: 0,1,3,7"
for i in $(seq 1 12); do put "M$i" "[컨펌] [H:방침] 결정 항목 번호 $i — 상세"; done
run_tick
chk "12건이어도 1통" '[ "$(sent)" = 1 ]' "sent=$(sent)"
m=$(msg1); lines=$(printf '%s\n' "$m" | wc -l | tr -d ' ')
chk "줄 상한 17 안" '[ "$lines" -le 17 ]' "lines=$lines"
chk "끝줄이 외 N건 → /mq" 'printf "%s\n" "$m" | tail -1 | grep -Eq "^외 [0-9]+건 → http://hub.test/mq$"' "$(printf '%s\n' "$m" | tail -1)"
marked=$(jq -r 'select(.discord_notified_ts) | .id' "$Q"/queue/M*.json | wc -l | tr -d ' ')
shown=$(printf '%s\n' "$m" | grep -Ec '^(•|🆕) ')
chk "표지는 보인 항목 수와 같다(넘친 건 다음 tick 이 잇는다)" '[ "$marked" = "$shown" ]' "marked=$marked shown=$shown"

# ════════════════════════════════════════════════════════════════
echo "▶ E. handoff 적체 통지 — 헤더 1줄 + 링크 (④)"
reset_q; policy "notify_on_handoff_stale: true" "handoff_stale_action: none" "handoff_nag_backoff_days: 1,3,7"
printf '{"id":"HO1","action":"confirmed","message":"x","ack_ts":"2026-01-01T00:00:00"}\n' > "$Q/handoff/HO1.json"
run_tick
chk "handoff 통지 1통" '[ "$(sent)" = 1 ]' "sent=$(sent)"
m=$(msg1)
chk "형식: 헤더 / 빈 줄 / 처리 → 링크" '[ "$(printf "%s\n" "$m" | wc -l | tr -d " ")" = 3 ] && printf "%s\n" "$m" | head -1 | grep -q "^📥 " && printf "%s\n" "$m" | tail -1 | grep -q "^처리 → http://hub.test/mq$"' "$m"

echo; echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
