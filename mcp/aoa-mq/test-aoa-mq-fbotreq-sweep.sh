#!/usr/bin/env bash
# test-aoa-mq-fbotreq-sweep.sh — tick 7.9 fbotreq anchor 일일 안전망 (prj3#Issue1334)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#   설계 SSOT: _doc_arch/aoa-mq/06-event-lifecycle.md «fbotreq 안전망»
#
# 무엇을 지키나 — `anchor` 가 fbotreq-… 인 항목은 요청이 done 이 되어도 수명 이벤트가 없어 due 로 남았다.
#   tick 이 하루 한 번(`fbotreq_sweep_interval_min`) 원장과 대조해 닫힌 요청의 항목만 dismissed(auto:source-closed)로 닫는다.
#   A 첫 tick — 종료된 요청 anchor 닫힘 · 열린 요청 유지 · 간격 스탬프  B 간격 안 재 tick — 새로 닫힌 요청도 아직 안 건드림
#   C 스탬프 만료 뒤 — 닫음  D 원장 부재 — 아무것도 닫지 않고 tick 은 계속 진행
# 판정 본체의 행렬은 sh/test-mq-anchor-retro.py §D. 격리 큐·임시 원장만 쓴다(실큐·실원장 무접촉).
# 사용법: bash test-aoa-mq-fbotreq-sweep.sh   종료코드 0=전부 통과
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
TICK="$HERE/aoa-mq-tick.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/aoa-mq-fbsweep.XXXXXX"); T=$(cd "$T" && pwd)
trap 'rm -rf "$T"' EXIT
export SELECTION_POLICY="$T/no-selection.yml" AOA_MEMORY_DIR="$T/no-aoa" AOA_MQ_LOCK_WAIT=3
unset FBOT_ID
mkdir -p "$T/home"
printf '#!/bin/bash\nexit 0\n' > "$T/fake-claude"; chmod +x "$T/fake-claude"
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  FAIL %s\n' "$1"; }
chk() { if eval "$2"; then ok "$1"; else bad "$1 — ${3:-}"; fi; }

Q="$T/mq"; mkdir -p "$Q/queue" "$Q/queue_done" "$Q/handoff"
printf 'allow_wip_autostart: false\nexpire: off\n' > "$Q/policy.yml"
REG="$T/registry.db"
python3 - "$REG" <<'PY'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
con.execute("CREATE TABLE job(id TEXT PRIMARY KEY, store TEXT, kind TEXT, status TEXT, payload TEXT, result TEXT, attempts INT, owner TEXT, lease_until INT, blocked_since INT, created_at INT) STRICT")
for rid, st in (("fbotreq-1-aaaaaaaa", "open"), ("fbotreq-2-bbbbbbbb", "done"), ("fbotreq-3-cccccccc", "done")):
    con.execute("INSERT INTO job(id,store,kind,status,payload,attempts,created_at) VALUES (?,?,?,?,?,0,0)", (rid, "fbot", "fbot_request", st, "{}"))
con.commit()
PY
put() { printf '{"id":"%s","type":"scheduled","kind":"pre","status":"pending","message":"[컨펌] [H:배포] %s","source":"t","ask_count":0,"created_ts":"2026-11-01T09:00:00","due_ts":"2099-01-01T09:00:00","anchor":"%s"}\n' "$1" "$1" "$2" > "$Q/queue/$1.json"; }
run_tick() { AOA_MQ_DIR="$Q" AOA_MQ_CWD="$T/home" HTM_SERVER_PORT=1 AOA_MQ_CLAUDE_BIN="$T/fake-claude" AOA_RETRO_REGISTRY="${1:-$REG}" \
    AOA_MQ_PROJECTS_DIR="$T/none" bash "$TICK" --no-ask-wait >/dev/null 2>&1; }
fld() { jq -r "$2" "$Q/$1.json" 2>/dev/null; }

echo "== A 첫 tick =="
put F1 fbotreq-2-bbbbbbbb; put F2 fbotreq-1-aaaaaaaa
run_tick
chk "종료된 요청 anchor → queue_done dismissed (auto:source-closed)" '[ -f "$Q/queue_done/F1.json" ] && [ "$(fld queue_done/F1 .status)" = dismissed ] && [ "$(fld queue_done/F1 .acked_by)" = auto:source-closed ]' "$(ls "$Q/queue" "$Q/queue_done" | tr '\n' ' ')"
chk "열린 요청 anchor 는 그대로" '[ -f "$Q/queue/F2.json" ]'
chk "간격 스탬프 기록" '[ -f "$Q/.fbotreq_sweep_last" ]'

echo "== B 간격 안 재 tick =="
put F3 fbotreq-3-cccccccc
run_tick
chk "간격 안에서는 새로 닫힌 요청도 건드리지 않는다" '[ -f "$Q/queue/F3.json" ]'

echo "== C 스탬프 만료 뒤 =="
rm -f "$Q/.fbotreq_sweep_last"
run_tick
chk "다음 간격에 닫는다" '[ -f "$Q/queue_done/F3.json" ] && [ ! -f "$Q/queue/F3.json" ]'

echo "== D 원장 부재 =="
put F4 fbotreq-2-bbbbbbbb
rm -f "$Q/.fbotreq_sweep_last"
run_tick "$T/no-such.db"
chk "원장 부재 → 아무것도 닫지 않는다(tick 은 계속)" '[ -f "$Q/queue/F4.json" ] && [ -f "$Q/.tick.log" -o -f "$Q/tick.log" ]'
chk "tick.log 에 이상 기록" 'grep -q "fbotreq 안전망 이상" "$Q/tick.log" 2>/dev/null' "$(tail -3 "$Q/tick.log" 2>/dev/null)"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
