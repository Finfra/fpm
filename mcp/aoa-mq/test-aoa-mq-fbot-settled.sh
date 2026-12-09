#!/usr/bin/env bash
# test-aoa-mq-fbot-settled.sh — mq 종결 → 총괄 인박스 accepted 요청 done 연동 배선 (prj3#Issue1342)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
#   설계 SSOT: _doc_arch/aoa-mq/06-event-lifecycle.md «mq 종결 → 요청 종결»
#
# 무엇을 지키나 — 판정 본체(close_mq_settled)의 행렬은 hooks/test-fbot-inbox-mq-settled.py. 여기는 **배선**이다:
#   A 종결 훅 — aoa-mq-emit.sh closed 가 종결된 mq 에 묶인 accepted 요청을 done 으로(단건)
#   B 격리 가드 — 임시 큐(AOA_MQ_DIR)인데 임시 원장도 없으면 fbot-inbox 를 부르지 않는다(실원장 보호)
#   C 종결 경로 — aoa-mq-progress.sh close 한 번이 훅까지 도달(mq 종결 → 요청 done)
#   D tick 7.9 — 훅이 놓친(스탬프 만료 뒤 전수) 요청도 닫고, 짝 없는 오래된 decision 은 닫지 않고 .fbotreq_orphans.json 에
# 격리 큐·임시 원장만 쓴다(실큐·실원장 무접촉). 사용법: bash test-aoa-mq-fbot-settled.sh   종료코드 0=전부 통과
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
CLAUDE=$(cd "$HERE/../.." && pwd)
T=$(mktemp -d "${TMPDIR:-/tmp}/aoa-mq-fbsettled.XXXXXX"); T=$(cd "$T" && pwd)
trap 'rm -rf "$T"' EXIT
export SELECTION_POLICY="$T/no-selection.yml" AOA_MQ_LOCK_WAIT=3
unset FBOT_ID CLAUDE_CODE_SESSION_ID FBOT_FLOW
mkdir -p "$T/home" "$T/aoa" "$T/org" "$T/projects" "$T/handoff"
printf 'fbot_manager_multibody: true\n' > "$T/aoa/policy.yml"
printf 'chief: shape=star manager=true nonexec=true\nlead: shape=hexagon manager=true nonexec=true\n' > "$T/catalog.yml"
printf '#!/bin/bash\nexit 0\n' > "$T/fake-claude"; chmod +x "$T/fake-claude"
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  FAIL %s\n' "$1"; }
chk() { if eval "$2"; then ok "$1"; else bad "$1 — ${3:-}"; fi; }

Q="$T/mq"; mkdir -p "$Q/queue" "$Q/queue_done" "$Q/handoff"
printf 'allow_wip_autostart: false\nexpire: off\n' > "$Q/policy.yml"
DB="$T/aoa/registry.db"
python3 - "$DB" <<'PY'
import sqlite3, sys, time, json
con = sqlite3.connect(sys.argv[1])
con.executescript("""
CREATE TABLE bot(bot_id TEXT PRIMARY KEY, title TEXT, role TEXT NOT NULL, state TEXT NOT NULL, career TEXT NOT NULL,
  icon TEXT, color TEXT, prj INT, current_task TEXT, parent_bot_id TEXT, lease_expires INT, created_at INT NOT NULL,
  tmux_target TEXT, session_id TEXT, last_task TEXT, form TEXT, seat_id TEXT, grade TEXT, employment TEXT, last_active_at INT);
CREATE TABLE job(id TEXT PRIMARY KEY, store TEXT, kind TEXT, status TEXT, payload TEXT, result TEXT, attempts INT,
  owner TEXT, lease_until INT, blocked_since INT, created_at INT NOT NULL, owner_kind TEXT, owner_id TEXT);
CREATE TABLE kv(ns TEXT, key TEXT, value TEXT, expires_at INT, updated_at INT, updated_by TEXT, PRIMARY KEY(ns, key));
""")
now = int(time.time())
con.execute("INSERT INTO bot(bot_id,title,role,state,career,prj,created_at,employment) VALUES ('C','총괄','chief','working','active',3,?,'employed')", (now,))
def req(rid, mq, kind="decision", age=20):
    at = now - age * 86400
    res = {"status": "accepted", "body": "수령", "by": "C", "at": at}
    if mq: res["needs_human"] = {"grade": "H", "category": "배포", "mq": mq, "at": at}
    con.execute("INSERT INTO job(id,store,kind,status,payload,result,attempts,owner,created_at) VALUES (?,'fbot','fbot_request','open',?,?,0,'C',?)",
                (rid, json.dumps({"from": "L", "kind": kind, "body": "상신"}), json.dumps(res, ensure_ascii=False), at - 60))
req("r-emit", "20261101-000001-001")
req("r-guard", "20261101-000002-001")
req("r-prog", "20261101-000003-001")
req("r-tick", "20261101-000004-001")
req("r-orph", None)
con.commit()
PY
status() { sqlite3 "$DB" "SELECT status FROM job WHERE id='$1'" 2>/dev/null || python3 -c "import sqlite3;print(sqlite3.connect('$DB').execute(\"SELECT status FROM job WHERE id='$1'\").fetchone()[0])"; }
done_mq() { printf '{"id":"%s","type":"scheduled","status":"%s","message":"[컨펌] [H:배포] t","acked_by":"human:chat","ack_note":"승인함"}\n' "$1" "$2" > "$Q/queue_done/$1.json"; }
export FBOT_REGISTRY_DB="$DB" AOA_MEMORY_DIR="$T/aoa" FBOT_CATALOG="$T/catalog.yml" FBOT_ORG_DIR="$T/org" FBOT_PM_PROJECTS="$T/projects" \
       FBOT_HUB_EVENT_URL=off FBOT_HANDOFF_DIR="$T/handoff"

echo "== A 종결 훅 — emit.sh =="
done_mq 20261101-000001-001 confirmed
AOA_MQ_DIR="$Q" bash "$HERE/aoa-mq-emit.sh" closed 20261101-000001-001 confirmed; _rc=$?
chk "emit 은 항상 exit 0" '[ "$_rc" = 0 ]'
chk "🔑 종결된 mq 에 묶인 accepted 요청 → done" '[ "$(status r-emit)" = done ]' "$(status r-emit)"
chk "다른 mq 의 요청은 무접촉" '[ "$(status r-guard)" = open ] && [ "$(status r-prog)" = open ]'
chk "본문에 사람 메모·mq 상태" 'python3 -c "import sqlite3,json,sys;r=json.loads(sqlite3.connect(\"$DB\").execute(\"SELECT result FROM job WHERE id=\x27r-emit\x27\").fetchone()[0]);sys.exit(0 if \"승인함\" in r[\"body\"] and \"confirmed\" in r[\"body\"] else 1)"'

echo "== B 격리 가드 =="
done_mq 20261101-000002-001 confirmed
printf '#!/bin/bash\necho called >> "%s/fbi-called"\nexit 0\n' "$T" > "$T/fake-inbox.sh"; chmod +x "$T/fake-inbox.sh"
cat > "$T/fake-inbox.py" <<PY
import sys
open("$T/fbi-called", "a").write(" ".join(sys.argv[1:]) + "\n")
PY
( unset FBOT_REGISTRY_DB AOA_MEMORY_DIR; AOA_MQ_DIR="$Q" AOA_MQ_FBOT_INBOX="$T/fake-inbox.py" bash "$HERE/aoa-mq-emit.sh" closed 20261101-000002-001 confirmed )
chk "🔑 임시 큐 + 임시 원장 없음 → fbot-inbox 를 부르지 않는다" '[ ! -f "$T/fbi-called" ]' "$(cat "$T/fbi-called" 2>/dev/null)"
AOA_MQ_DIR="$Q" AOA_MQ_FBOT_INBOX="$T/fake-inbox.py" bash "$HERE/aoa-mq-emit.sh" closed 20261101-000002-001 confirmed
chk "임시 원장 지정 시에는 부른다(인자 close-mq-settled --mq <id> --apply)" 'grep -q "close-mq-settled --mq 20261101-000002-001 --apply" "$T/fbi-called"' "$(cat "$T/fbi-called" 2>/dev/null)"
chk "미종결 상태(예: pending) 로는 부르지 않는다" 'AOA_MQ_DIR="$Q" AOA_MQ_FBOT_INBOX="$T/fake-inbox.py" bash "$HERE/aoa-mq-emit.sh" closed X pending; [ "$(wc -l < "$T/fbi-called")" = 1 ]'

echo "== C 종결 경로 — progress close =="
printf '{"id":"20261101-000003-001","type":"scheduled","kind":"pre","status":"due","message":"[컨펌] [H:배포] p","source":"t","ask_count":0,"created_ts":"2026-11-01T09:00:00","due_ts":"2026-11-01T09:00:00"}\n' > "$Q/queue/20261101-000003-001.json"
AOA_MQ_DIR="$Q" AOA_MQ_CWD="$T/home" bash "$HERE/aoa-mq-progress.sh" close 20261101-000003-001 --status dismissed --by auto:source-closed --note "원천 종결" >/dev/null 2>&1
chk "🔑 progress close(dismissed) 한 번 → mq queue_done · 요청 done" '[ -f "$Q/queue_done/20261101-000003-001.json" ] && [ "$(status r-prog)" = done ]' "$(status r-prog) $(ls "$Q/queue_done" | tr '\n' ' ')"

echo "== D tick 7.9 — 전수 안전망 =="
done_mq 20261101-000004-001 dismissed
rm -f "$Q/.fbotreq_sweep_last"
AOA_MQ_DIR="$Q" AOA_MQ_CWD="$T/home" HTM_SERVER_PORT=1 AOA_MQ_CLAUDE_BIN="$T/fake-claude" AOA_RETRO_REGISTRY="$DB" \
  AOA_MQ_PROJECTS_DIR="$T/none" bash "$HERE/aoa-mq-tick.sh" --no-ask-wait >/dev/null 2>&1
chk "🔑 훅이 놓친 종결 mq 의 요청을 tick 이 done" '[ "$(status r-tick)" = done ]' "$(status r-tick) / $(tail -3 "$Q/tick.log" 2>/dev/null)"
chk "짝 없는 오래된 decision 은 닫지 않고 orphans 에" '[ "$(status r-orph)" = open ] && grep -q r-orph "$Q/.fbotreq_orphans.json"' "$(cat "$Q/.fbotreq_orphans.json" 2>/dev/null)"
chk "tick.log 에 연동 기록" 'grep -q "mq 종결→요청 연동" "$Q/tick.log" 2>/dev/null' "$(tail -3 "$Q/tick.log" 2>/dev/null)"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
