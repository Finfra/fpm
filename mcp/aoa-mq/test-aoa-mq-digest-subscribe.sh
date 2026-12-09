#!/usr/bin/env bash
# test-aoa-mq-digest-subscribe.sh — digest 가 schedule `digest:<절>` 구독을 절별로 싣는지 회귀 (prj3#Issue1266)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#   설계 SSOT: ~/.claude/_doc_arch/schedule-arch/05-subscribe.md "digest 소비자"
#
# 무엇을 지키나
#   · 구독 판정은 `schedule.sh subscribers --all --json` 한 곳 — digest 는 다시 구현하지 않고 그 출력만 읽는다
#   · 절별 항목(fail·success·result·stale)을 Aoa-mq-list.md 의 «구독 digest» 절에 싣는다. 미구독 잡은 싣지 않는다
#   · 등록부에 없는 절은 «알 수 없는 절» 경고(stderr + 목록 1줄) — 침묵 금지. `schedule.sh check` 도 같은 판정으로 경고
#   · digest:<절> 구독이 하나도 없으면 종전과 완전히 같은 출력(절 자체가 없다)
# 격리: SCHEDULE_YML·SCHEDULE_LEDGER·AOA_MQ_DIR·AOA_MQ_CWD 전부 임시 디렉토리. 실 digest 발송·실 스케줄 미접촉
# 실행: bash ~/.claude/mcp/aoa-mq/test-aoa-mq-digest-subscribe.sh   (exit 0 = 전부 PASS)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
DIGEST="$HERE/aoa-mq-digest.sh"
SCHED="$ROOT/hooks/schedule.sh"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; }

MQ="$TMP/mq"; mkdir -p "$MQ/queue" "$MQ/queue_done" "$TMP/home"
RI="$TMP/res-info"; RL="$TMP/res-lec"; mkdir -p "$RI" "$RL"
: > "$RI/2026.10.10.md"; touch -t 202610101200 "$RI/2026.10.10.md"          # 오래된 결과(stale 기준 초과)
: > "$RL/2026.11.01.md"                                                       # 방금 낸 결과
LEDGER="$TMP/ledger.tsv"
printf '2026-11-01T06:00:00\tt-5m\tcol-info\trc=0\t10s\n'   >  "$LEDGER"
printf '2026-11-01T06:10:00\tt-5m\tcol-lec\trc=1\t5s\n'     >> "$LEDGER"
printf '2026-11-01T06:20:00\tt-5m\tcol-gig\trc=0\t7s\n'     >> "$LEDGER"

write_yml() { # $1=파일 $2=등록부 줄(빈 값이면 키 없음)
  cat > "$1" <<YML
$2
events:
  t-5m: { type: timer, every: 5m }
jobs:
  col-info:
    run: "true"
    result: "$RI/*.md"
    subscribe:
      fail:   [mq-alert]
      result: ["digest:정보"]
      stale:  { after: 8d, to: ["digest:정보", mq-alert] }
  col-lec:
    run: "true"
    result: "$RL/*.md"
    subscribe:
      fail:    { n: 1, to: ["digest:강모"] }
      success: ["digest:강모"]
  col-gig:
    run: "true"
    subscribe:
      success: ["digest:정보"]
  col-bad:
    run: "true"
    result: "$RL/*.md"
    subscribe: { result: ["digest:없는절"] }
  plain:
    run: "true"
    subscribe: { fail: [mq-alert] }
bindings:
  - { event: t-5m, job: col-info }
  - { event: t-5m, job: col-lec }
  - { event: t-5m, job: col-gig }
  - { event: t-5m, job: col-bad }
  - { event: t-5m, job: plain }
YML
}
write_yml "$TMP/sched.yml" 'digest_sections: [정보, 강모, 잡모]'
# 구독이 하나도 없는 선언 — 종전 출력 확인용
cat > "$TMP/sched-none.yml" <<YML
digest_sections: [정보, 강모]
events:
  t-5m: { type: timer, every: 5m }
jobs:
  plain: { run: "true", subscribe: { fail: [mq-alert] } }
bindings:
  - { event: t-5m, job: plain }
YML

sched() { SCHEDULE_YML="$1" SCHEDULE_LEDGER="$LEDGER" SCHEDULE_LABEL_PREFIX=kr.finfra.schedtest- bash "$SCHED" "${@:2}"; }
digest() { # $1=선언 yml — stdout/stderr 는 파일로
  AOA_MQ_DIR="$MQ" AOA_MQ_CWD="$TMP/home" SCHEDULE_YML="$1" SCHEDULE_LEDGER="$LEDGER" \
    SCHEDULE_LABEL_PREFIX=kr.finfra.schedtest- bash "$DIGEST" >"$TMP/out.txt" 2>"$TMP/err.txt"; }
LIST="$TMP/home/Aoa-mq-list.md"
section() { # $1=절 이름 → 그 ### 절 본문
  awk -v h="### 📋 $1" '$0==h{f=1;next} /^###? /{f=0} f' "$LIST"; }

echo "== 판정 단일 지점: subscribers --all --json 이 절 등록부를 함께 낸다 (Issue1266) =="
J="$(sched "$TMP/sched.yml" subscribers --all --json 2>&1)"
printf '%s' "$J" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["digest_sections"]==["강모","잡모","정보"] else 1)' 2>/dev/null \
  && ok "J1 digest_sections = 등록부(정렬)" || bad "J1 digest_sections — $J"
printf '%s' "$J" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["digest_unknown"]=={"없는절":["col-bad"]} else 1)' 2>/dev/null \
  && ok "J2 digest_unknown = {없는절:[col-bad]}" || bad "J2 digest_unknown — $J"
J2="$(sched "$TMP/sched-none.yml" subscribers --all --json 2>&1)"
printf '%s' "$J2" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["digest_unknown"]=={} else 1)' 2>/dev/null \
  && ok "J3 모르는 절이 없으면 digest_unknown 은 빈 매핑" || bad "J3 — $J2"
write_yml "$TMP/sched-noreg.yml" ''
J3="$(sched "$TMP/sched-noreg.yml" subscribers --all --json 2>&1)"
printf '%s' "$J3" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["digest_sections"] is None and d["digest_unknown"]=={} else 1)' 2>/dev/null \
  && ok "J4 등록부 키가 없으면 검사하지 않는다(null·빈 매핑)" || bad "J4 — $J3"

echo "== schedule.sh check: 없는 절 이름 경고 =="
C="$(sched "$TMP/sched.yml" check 2>&1 || true)"
printf '%s' "$C" | grep -q '알 수 없는 digest 절' && printf '%s' "$C" | grep 'digest 절' | grep -q '없는절' \
  && ok "C1 check 가 «알 수 없는 digest 절: 없는절» 을 경고" || bad "C1 check 경고 — $C"
printf '%s' "$C" | grep 'digest 절' | grep -q 'col-bad' && ok "C2 경고에 잡 이름이 있다" || bad "C2 — $C"
C2="$(sched "$TMP/sched-none.yml" check 2>&1 || true)"
printf '%s' "$C2" | grep -q '알 수 없는 digest 절' && bad "C3 모르는 절이 없는데 경고 — $C2" || ok "C3 모르는 절이 없으면 경고 없음"

echo "== digest 렌더 =="
digest "$TMP/sched.yml"; rc=$?
[ "$rc" = 0 ] && ok "D0 digest rc=0" || bad "D0 digest rc=$rc — $(cat "$TMP/err.txt")"
grep -q '^## 📋 구독 digest' "$LIST" && ok "D1 «구독 digest» 절 헤더" || bad "D1 헤더 없음"
[ -n "$(section 정보)" ] && [ -n "$(section 강모)" ] && ok "D2 절별 ### 📋 정보 · ### 📋 강모" || bad "D2 절 제목 — $(grep '^###' "$LIST")"
section 정보 | grep -q 'col-info' && ok "D3 정보 절에 col-info" || bad "D3 — $(section 정보)"
section 정보 | grep -q 'col-gig' && ok "D4 정보 절에 col-gig(success 구독)" || bad "D4 — $(section 정보)"
section 정보 | grep -q '2026.10.10.md' && ok "D5 result 구독 → 최신 결과 파일명" || bad "D5 — $(section 정보)"
section 정보 | grep 'col-info' | grep -q '오래됨' && ok "D6 stale(8d) 초과 → 오래됨 표지" || bad "D6 — $(section 정보)"
section 정보 | grep 'col-gig' | grep -q '성공' && ok "D7 success 구독 + 마지막 rc=0 → 성공" || bad "D7 — $(section 정보)"
section 강모 | grep 'col-lec' | grep -q '실패' && ok "D8 fail 구독 + 마지막 rc=1 → 실패" || bad "D8 — $(section 강모)"
section 강모 | grep 'col-lec' | grep -q '성공' && bad "D9 실패한 잡에 성공 표시 — $(section 강모)" || ok "D9 마지막이 실패면 success 항목은 없다"
section 정보 | grep -q 'plain' && bad "D10 미구독 잡이 절에 실림" || ok "D10 digest 미구독 잡(plain)은 싣지 않는다"
section 정보 | grep -q 'col-lec' && bad "D11 다른 절의 잡이 섞임" || ok "D11 절이 섞이지 않는다"
grep -q '알 수 없는 절' "$LIST" && grep '알 수 없는 절' "$LIST" | grep -q '없는절' && grep '알 수 없는 절' "$LIST" | grep -q 'col-bad' \
  && ok "D12 목록에 «알 수 없는 절: 없는절 (col-bad)» 경고 1줄" || bad "D12 — $(grep -n '없는절' "$LIST")"
[ "$(grep -c '알 수 없는 절' "$LIST")" = 1 ] && ok "D13 경고는 정확히 1줄" || bad "D13 경고 줄 수 $(grep -c '알 수 없는 절' "$LIST")"
grep -q '알 수 없는 절' "$TMP/err.txt" && ok "D14 stderr 에도 경고(tick 로그에 남는다)" || bad "D14 stderr — $(cat "$TMP/err.txt")"
grep -q '미종결' "$LIST" && grep -q '확정-미실행' "$LIST" && ok "D15 종전 절(미종결·확정-미실행)은 그대로" || bad "D15 종전 절 손상"

echo "== 구독 없음 = 종전 출력 =="
digest "$TMP/sched-none.yml"
grep -q '구독 digest' "$LIST" && bad "N1 digest 구독이 없는데 절이 생김" || ok "N1 digest 구독이 없으면 절이 없다"
[ ! -s "$TMP/err.txt" ] && ok "N2 stderr 조용" || bad "N2 stderr — $(cat "$TMP/err.txt")"

echo "== 실패는 침묵하지 않는다 =="
printf 'events: [broken\n' > "$TMP/sched-broken.yml"
digest "$TMP/sched-broken.yml"; rc=$?
[ "$rc" = 0 ] && ok "F1 구독 해석 실패여도 큐 digest 는 만든다(rc=0)" || bad "F1 rc=$rc"
grep -q '구독 digest 절을 건너뜀' "$TMP/err.txt" && ok "F2 건너뛴 사실을 stderr 에 1줄" || bad "F2 — $(cat "$TMP/err.txt")"
grep -q '구독 digest 절을 건너뜀' "$LIST" && ok "F3 목록에도 건너뜀 1줄" || bad "F3"
grep -q '미종결' "$LIST" && ok "F4 큐 표는 정상" || bad "F4"

echo "PASS $PASS · FAIL $FAIL"
[ "$FAIL" -eq 0 ]
