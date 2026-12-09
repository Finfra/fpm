#!/bin/bash
# test_os_test_session_e2e_issue705.sh — Issue705 회귀 테스트 (plan S2-c · 세션 e2e 단계 9c)
#
# 묻는 것: scripts/os-test-session-e2e.py 가 «세션 시작 · 질문 · Stop» 을 관측 가능한 부작용으로 판정하는가.
#   ① 정상 — SessionStart/Stop hook 이 hooks.json 에 등록된 수만큼 exit 0 으로 발화, `..ask` 트리거가 플래그를 남기고
#      AskUserQuestion PreToolUse hook 이 deny(폼 회수 지시)로 가로챔 → `FPMT session_e2e=ok start=2/2 ask=deny stop=3/3`
#   ② Stop hook 누락·hook 비정상 종료 → FAIL (rc 1)
#   ③ 트리거가 플래그를 안 남김(bash 3.2 에서 hub-trigger 정규식이 깨지는 실결함 모양) → FAIL(no_flag) — 인터셉트 쪽은 따로 판정해 같이 보인다
#   ④ hub 미가용 deny → FAIL(hub_down) · 인터셉트 무출력 → FAIL(no_intercept)
#   ⑤ claude 가 못 돌면(옵션 미지원·시간 초과) ERROR (rc 2) — 후보의 FAIL 로 세지 않는다
#   ⑥ claude 호출 계약 — ASCII 프롬프트(`..ask` 포함, 비 UTF-8 로케일 hook 환경 대비)·stream-json+include-hook-events·stdin 비소비
# 격리: 가짜 claude·가짜 플러그인 루트·샌드박스 HOME. 실 claude·실 hub 무접촉.
# 실행: bash scripts/test_os_test_session_e2e_issue705.sh
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
E2E="$REPO/scripts/os-test-session-e2e.py"
SB="$(mktemp -d "${TMPDIR:-/tmp}/e2e705.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()  { case "$2" in *"$3"*) ok "$1" ;; *) fail "$1 (없음: '$3')"; printf '%s\n' "$2" | tail -5 | sed 's/^/       /' ;; esac; }
hasnt(){ case "$2" in *"$3"*) fail "$1 (있으면 안 됨: '$3')" ;; *) ok "$1" ;; esac; }

echo "[test_os_test_session_e2e_issue705]"
[ -f "$E2E" ] && ok "판정기 존재" || { fail "판정기 없음 — scripts/os-test-session-e2e.py"; echo "── PASS $PASS / FAIL $FAIL"; exit 1; }
PY=python3

# ── 가짜 플러그인 루트: SessionStart 2 · UserPromptSubmit 1 · Stop 3 · PreToolUse(AskUserQuestion) 1 ──
PR="$SB/plugin"; mkdir -p "$PR/hooks"
cat > "$PR/hooks/hooks.json" <<'EOF'
{"hooks":{
 "SessionStart":[{"hooks":[{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/a.sh"},{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/b.sh"}]}],
 "UserPromptSubmit":[{"hooks":[{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/c.sh"}]}],
 "Stop":[{"matcher":"","hooks":[{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/d.sh"},{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/e.sh"},{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/f.sh"}]}],
 "PreToolUse":[{"matcher":"AskUserQuestion","hooks":[{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/ask.sh"}]},
               {"matcher":"Agent","hooks":[{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/other.sh"}]}]
}}
EOF
# 가짜 인터셉트 — FAKE_ASK: deny(폼 지시) | down(서버 미가용 deny) | silent(무출력)
cat > "$PR/hooks/ask.sh" <<'EOF'
#!/bin/bash
cat > /dev/null
case "${FAKE_ASK:-deny}" in
  deny)   printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"## 짝 a 페이지 없음 — b 폼 문서 경로"}}' ;;
  down)   printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"## hub Mode 활성이나 ___pm htm-server 미가용"}}' ;;
  silent) : ;;
esac
EOF
printf '#!/bin/bash\nexit 0\n' > "$PR/hooks/other.sh"
chmod +x "$PR"/hooks/*.sh

# ── 가짜 claude: 호출 인자를 기록하고 FAKE_MODE 별 stream-json 을 낸다 ──
BIN="$SB/bin"; mkdir -p "$BIN"
cat > "$BIN/claude" <<'EOF'
#!/bin/bash
echo "$*" >> "$FAKE_LOG"
if [ -t 0 ]; then echo "stdin=tty" >> "$FAKE_LOG"; else cat > "$FAKE_STDIN_SINK" 2>/dev/null; fi
[ "${FAKE_MODE:-ok}" = nooption ] && { echo "error: unknown option '--include-hook-events'" >&2; exit 1; }
[ "${FAKE_MODE:-ok}" = hang ] && { sleep 30; exit 0; }
CWD="$(pwd -P)"
SID="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"  # 소문자 hex — gitleaks macos-hardware-uuid(대문자·숫자 UUID) 오탐 회피
ev() { printf '{"type":"system","subtype":"hook_response","hook_name":"%s","hook_event":"%s","output":"","stdout":"","stderr":"","exit_code":%s,"outcome":"%s","session_id":"%s"}\n' "$1" "$1" "$2" "$3" "$SID"; }
ev SessionStart 0 success; ev SessionStart 0 success
ev UserPromptSubmit 0 success
printf '{"type":"system","subtype":"init","cwd":"%s","session_id":"%s","tools":["Bash"]}\n' "$CWD" "$SID"
# 트리거 흉내 — FAKE_FLAG=1 이면 hub_flag_write 처럼 cwd 해시 파일에 cwd 를 남긴다
if [ "${FAKE_FLAG:-1}" = 1 ]; then
  h="$(python3 -c 'import hashlib,sys;print(hashlib.md5(sys.argv[1].encode()).hexdigest()[:8])' "$CWD")"
  mkdir -p "$HOME/.claude/.hub-active" && printf '%s' "$CWD" > "$HOME/.claude/.hub-active/$h"
fi
# 인증 만료 흉내(S705a2 jma 실측) — 턴이 API 오류로 죽어 Stop 이 안 돈다. 후보 결함이 아니라 판정 불가여야 한다
if [ "${FAKE_MODE:-ok}" = authfail ]; then
  printf '{"type":"assistant","message":{"content":[{"type":"text","text":"Failed to authenticate"}]},"error":"authentication_failed","session_id":"%s"}\n' "$SID"
  printf '{"type":"result","subtype":"success","is_error":true,"result":"Failed to authenticate: OAuth session expired","terminal_reason":"api_error","session_id":"%s"}\n' "$SID"
  exit 1
fi
printf '{"type":"assistant","message":{"content":[{"type":"text","text":"ok"}]},"session_id":"%s"}\n' "$SID"
case "${FAKE_MODE:-ok}" in
  nostop)  ev Stop 0 success ;;
  stopbad) ev Stop 0 success; ev Stop 2 error; ev Stop 0 success ;;
  *)       ev Stop 0 success; ev Stop 0 success; ev Stop 0 success ;;
esac
printf '{"type":"result","subtype":"success","is_error":false,"session_id":"%s","total_cost_usd":0.0031}\n' "$SID"
exit "${FAKE_RC:-0}"
EOF
chmod +x "$BIN/claude"

run() {   # 환경은 호출 앞에 VAR=… 로. 결과: OUT·RC·$SB/h/… (HOME)
    local H="$SB/h"; rm -rf "$H" "$SB/out"; mkdir -p "$H" "$SB/out" "$SB/proj"; : > "$SB/fake.log"
    OUT="$(env HOME="$H" FAKE_LOG="$SB/fake.log" FAKE_STDIN_SINK="$SB/stdin.sink" "$@" \
        $PY "$E2E" --claude "$BIN/claude" --proj "$SB/proj" --out "$SB/out" --plugin-root "$PR" --timeout "${TMO:-20}" 2>"$SB/err.txt")"
    RC=$?
}

echo "A. 정상"
run FAKE_MODE=ok FAKE_ASK=deny
check "A① rc 0" "$RC" "0"
has "A① 판정 줄" "$OUT" "FPMT session_e2e=ok start=2/2 ask=deny stop=3/3"
has "A① 보조 지표 ups·claude_rc" "$OUT" "ups=1/1"
has "A① claude_rc=0" "$OUT" "claude_rc=0"
has "A② 플래그 출처 = 트리거" "$OUT" "flag=trigger"
LOGC="$(cat "$SB/fake.log")"
has "A③ -p 모드" "$LOGC" "-p "
has "A③ 모델 haiku" "$LOGC" "--model haiku"
has "A③ stream-json + hook 이벤트" "$LOGC" "--output-format stream-json"
has "A③ include-hook-events" "$LOGC" "--include-hook-events"
has "A③ verbose(stream-json 필수)" "$LOGC" "--verbose"
has "A③ 프롬프트에 ..ask" "$LOGC" "..ask"
# grep -c 는 0건일 때 rc 1 이라 «|| 대안» 이 한 번 더 찍혀 "0\n0" 이 된다(GNU grep -P 가 되는 Linux 실측) — 바이트 수로 센다
NONASCII="$(printf '%s' "$LOGC" | LC_ALL=C tr -d '\000-\177' | wc -c | tr -d ' ')"
check "A③ 프롬프트가 ASCII 뿐(비 UTF-8 로케일 hook 의 정규식 대비)" "${NONASCII:-0}" "0"
check "A④ stdin 은 tty 가 아니라 닫힌 입력(페이로드 stdin 을 먹지 않는다)" "$(grep -c 'stdin=tty' "$SB/fake.log")" "0"
check "A④ 닫힌 stdin 으로 읽은 바이트 0" "$(wc -c < "$SB/stdin.sink" 2>/dev/null | tr -d ' ')" "0"
[ -s "$SB/out/session-e2e.jsonl" ] && ok "A⑤ 원시 stream 보존(session-e2e.jsonl)" || fail "A⑤ 원시 stream 없음"
[ -s "$SB/out/session-e2e.json" ] && ok "A⑤ 요약 json 보존" || fail "A⑤ 요약 json 없음"
check "A⑥ 판정 뒤 플래그 정리" "$(ls "$SB/h/.claude/.hub-active" 2>/dev/null | wc -l | tr -d ' ')" "0"

echo "B. 실패 판정"
run FAKE_MODE=nostop FAKE_ASK=deny
check "B① Stop 1/3 → rc 1" "$RC" "1"
has "B① session_e2e=FAIL + stop=1/3" "$OUT" "session_e2e=FAIL"
has "B① stop=1/3" "$OUT" "stop=1/3"
run FAKE_MODE=stopbad FAKE_ASK=deny
check "B② Stop hook 비정상 종료 → rc 1" "$RC" "1"
has "B② stop=2/3 (exit 0 인 것만 센다)" "$OUT" "stop=2/3"
run FAKE_MODE=ok FAKE_FLAG=0 FAKE_ASK=deny
check "B③ 트리거가 플래그를 안 남김 → rc 1" "$RC" "1"
has "B③ ask=FAIL(no_flag…)" "$OUT" "ask=FAIL(no_flag"
has "B③ 인터셉트 쪽은 따로 판정해 같이 보인다" "$OUT" "intercept=deny"
has "B③ 플래그 출처 = 합성" "$OUT" "flag=synth"
run FAKE_MODE=ok FAKE_ASK=down
has "B④ hub 미가용 → ask=FAIL(hub_down)" "$OUT" "ask=FAIL(hub_down)"
check "B④ rc 1" "$RC" "1"
run FAKE_MODE=ok FAKE_ASK=silent
has "B⑤ 인터셉트 무출력 → ask=FAIL(no_intercept)" "$OUT" "ask=FAIL(no_intercept)"

echo "C. claude 가 못 돔 → ERROR (후보 결함으로 세지 않는다)"
run FAKE_MODE=nooption
check "C① 옵션 미지원 → rc 2" "$RC" "2"
has "C① session_e2e=ERROR" "$OUT" "session_e2e=ERROR"
has "C① 사유에 claude_rc=1" "$OUT" "claude_rc=1"
has "C① start/ask/stop 은 ? (판정 불가)" "$OUT" "start=? ask=? stop=?"
run FAKE_MODE=authfail
check "C③ 인증 실패(API 오류로 턴 사망) → rc 2" "$RC" "2"
has "C③ session_e2e=ERROR" "$OUT" "session_e2e=ERROR"
has "C③ 사유 authentication_failed" "$OUT" "authentication_failed"
run FAKE_MODE=hang TMO=2
check "C② 시간 초과 → rc 2" "$RC" "2"
has "C② reason=timeout" "$OUT" "timeout"

echo "D. 입력 오류"
OUT="$($PY "$E2E" --claude "$BIN/claude" --proj "$SB/proj" --out "$SB/out" --plugin-root "$SB/nonexistent" 2>&1)"; RC=$?
check "D① 플러그인 루트에 hooks.json 없음 → rc 2" "$RC" "2"
has "D① session_e2e=ERROR" "$OUT" "session_e2e=ERROR"

echo ""
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
