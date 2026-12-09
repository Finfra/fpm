#!/usr/bin/env bash
# Issue683 — fbot-graph-bot-metrics.py 회귀: 엄격 분류 · M10b · 트리 · 강제 퇴근 · M9c 판정 · 읽기 전용
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1"; else fail=$((fail+1)); echo "FAIL $1: got=$2 want=$3"; fi; }

# 가짜 prj 저장소 — 선행 1번(완료·커밋 1.7e9)·2번(미완료) · 후행 3번(dep 1)·4번(dep 2)·5번(dep 1, 배분이 커밋 전)
P="$T/prj"; mkdir -p "$P" "$T/repo/projects" "$T/repo/scripts"
cp "$HERE/fbot-graph-bot-metrics.py" "$T/repo/scripts/"
# projects/1 은 파이썬이 읽는 파일이라 Git Bash 인자 변환을 못 받는다 — Windows 네이티브 python/git 이 풀 수 있게 C:/… 로 적는다(Issue691)
if command -v cygpath >/dev/null 2>&1; then cygpath -m "$P" > "$T/repo/projects/1"; else echo "$P" > "$T/repo/projects/1"; fi
git -C "$P" init -q
GIT_AUTHOR_DATE="1700000000 +0000" GIT_COMMITTER_DATE="1700000000 +0000" git -C "$P" -c user.name=t -c user.email=t@t commit -q --allow-empty -m c1
H=$(git -C "$P" rev-parse --short HEAD)
cat > "$P/Issue.md" <<MD
# ✅ 완료
## Issue1: 선행 (등록: 1970-01-01, 해결: 1970-01-01, commit: $H) ✅
## Issue2: 미완료 선행 (등록: 1970-01-01)
## Issue3: 후행 (등록: 1970-01-01)
* depends: Issue1
## Issue4: 후행2 (등록: 1970-01-01)
* depends: Issue2
## Issue5: 후행3 (등록: 1970-01-01)
* depends: Issue1
MD
DB="$T/registry.db"
python3 - "$DB" <<'PY'
import sqlite3, json, sys
c = sqlite3.connect(sys.argv[1])
c.execute("create table bot(bot_id, role, prj, form)")
c.execute("create table job(id, kind, status, payload, result, owner, created_at)")
c.execute("insert into bot values('w1','developer','1',null)")
def d(i, issue, ts, status='done', res=None, root=None, owner='fbot-lead-x'):
    c.execute("insert into job values(?,?,?,?,?,?,?)", (i, 'fbot_dispatch', status,
      json.dumps({"issue": issue, "prj": "1", "worker_bot_id": "w1", "root_dispatch_id": root or i}),
      json.dumps(res) if res is not None else None, owner, ts))
d('d3', 'Issue3', 1800000000, res={"session_job_id": "s", "evidence": "abc"})
d('d4', 'Issue4', 1800000000, res={"evidence": "x", "closed_at": 1})
d('d5', 'Issue5', 1600000000, res={})
d('d6', 'prj1#Issue3', 2000, root='d3')
d('d7', 'Req1', 2000, status='open', root='d3')
c.execute("insert into job values('b1','fbot_body','closed',?,null,'fbot-lead-x',2000)", (json.dumps({"closed_reason": "reaped"}),))
c.execute("insert into job values('b2','fbot_body','closed',?,null,'fbot-lead-x',2000)", (json.dumps({"closed_reason": "normal"}),))
c.commit()
PY
SUM0=$(shasum "$DB" | cut -d' ' -f1)
OUT="$T/r.json"
python3 "$T/repo/scripts/fbot-graph-bot-metrics.py" --db "$DB" --since 0 --until 2000000000 --deleg-log /nonexistent --out "$OUT" >/dev/null 2>&1
ok "exit0" "$?" "0"
# $OUT 은 인자로 넘긴다 — 코드 문자열 안의 /tmp/… 는 Windows 네이티브 python 이 못 풀지만 argv 는 Git Bash 가 변환한다(Issue691)
j(){ python3 -c "import json,sys;d=json.load(open(sys.argv[2]));print(eval(sys.argv[1]))" "$1" "$OUT"; }
ok "배분 5"            "$(j 'd["strata"]["all"]["dispatch"]["dispatch"]')" "5"
ok "엄격 이슈 3 — prj 접두 제외" "$(j 'd["strata"]["all"]["dispatch"]["target_issue"]')" "3"
ok "업무 1"            "$(j 'd["strata"]["all"]["dispatch"]["target_req"]')" "1"
ok "M10b 1"            "$(j 'd["strata"]["all"]["dispatch"]["M10b_body_and_evidence"]')" "1"
ok "사후 확인 1"       "$(j 'd["strata"]["all"]["dispatch"]["completed_external"]')" "1"
ok "트리 3·최대 3"     "$(j 'str(d["strata"]["all"]["dispatch"]["trees"])+"·"+str(d["strata"]["all"]["dispatch"]["tree_max"])')" "3·3"
ok "hop 미분류 2"      "$(j 'd["strata"]["all"]["dispatch"]["hop_reason"].get("(미분류)")')" "2"
ok "강제 퇴근 1/2"     "$(j 'd["strata"]["all"]["body"]["forced"]')" "1"
ok "M9c ok 1 — 후행 3번"  "$(j 'd["graph"]["M9c_order_ok"]')" "1"
ok "M9c bad 2 — 4번 미완 선행·5번 커밋 전 배분" "$(j 'd["graph"]["M9c_order_bad"]')" "2"
ok "M9a 상한 3"        "$(j 'd["graph"]["M9a_upper_with_depends"]')" "3"
ok "원장 무변경"       "$(shasum "$DB" | cut -d' ' -f1)" "$SUM0"
echo "graph-bot-metrics: $pass/$((pass+fail)) 통과"
[ "$fail" = 0 ]
