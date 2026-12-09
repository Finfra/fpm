#!/usr/bin/env bash
# Issue707·Issue708 — fbot-graph-bot-metrics.py 표지 기반 확장 회귀 (S4-c·S4-d)
#   M9a 표지(graph_source) · M9b 후행 해소 사건(24h 관찰) · M10a 스냅샷/집계 · M10c 사유 분해(guard 제외) · M10d P3-b 이후 · 읽기 전용
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1"; else fail=$((fail+1)); echo "FAIL $1: got=$2 want=$3"; fi; }
winpath(){ if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi; }

# 가짜 prj 2개 — prj1(후행들) · prj2(교차 선행)
P1="$T/prj1"; P2="$T/prj2"; mkdir -p "$P1" "$P2" "$T/repo/projects" "$T/repo/scripts"
cp "$HERE/fbot-graph-bot-metrics.py" "$T/repo/scripts/"
winpath "$P1" > "$T/repo/projects/1"; winpath "$P2" > "$T/repo/projects/2"
for P in "$P1" "$P2"; do git -C "$P" init -q; done
GIT_AUTHOR_DATE="1700000000 +0000" GIT_COMMITTER_DATE="1700000000 +0000" git -C "$P1" -c user.name=t -c user.email=t@t commit -q --allow-empty -m c1
GIT_AUTHOR_DATE="1700000100 +0000" GIT_COMMITTER_DATE="1700000100 +0000" git -C "$P2" -c user.name=t -c user.email=t@t commit -q --allow-empty -m c1
H1=$(git -C "$P1" rev-parse --short HEAD); H2=$(git -C "$P2" rev-parse --short HEAD)
I=Issue   # fixture 이슈 번호는 ${I}N 으로 적는다 — 커밋 tagcheck 가 이 repo 의 IssueN 으로 오인하지 않게
cat > "$P1/Issue.md" <<MD
# 🚧 진행중
## ${I}2: 미완료 선행 (등록: 1970-01-01)
## ${I}3: 후행 마커 (등록: 1970-01-01)
* depends: ${I}1
## ${I}4: 후행 차단 (등록: 1970-01-01)
* depends: ${I}2
## ${I}5: 후행 늦은 마커 (등록: 1970-01-01)
* depends: ${I}1
## ${I}6: 교차 후행 (등록: 1970-01-01)
* depends: prj2#${I}1
# ⏸️ 보류
## ${I}7: 보류 후행 (등록: 1970-01-01)
* depends: ${I}1
# ✅ 완료
## ${I}1: 선행 (등록: 1970-01-01, 해결: 1970-01-01, commit: $H1) ✅
MD
cat > "$P2/Issue.md" <<MD
# ✅ 완료
## ${I}1: 교차 선행 (등록: 1970-01-01, 해결: 1970-01-01, commit: $H2) ✅
MD

DB="$T/registry.db"
python3 - "$DB" <<'PY'
import sqlite3, json, sys
c = sqlite3.connect(sys.argv[1])
c.execute("create table bot(bot_id, role, prj, form, state, session_id, tmux_target)")
c.execute("create table job(id, kind, status, payload, result, owner, created_at)")
c.execute("insert into bot values('w1','developer','1',null,'checkout',null,null)")
c.execute("insert into bot values('fbot-chief-narae','chief','0',null,'waiting_input','sidC',null)")
c.execute("insert into bot values('fbot-lead-x','lead','1',null,'working','sidL',null)")
c.execute("insert into bot values('wk','developer','1',null,'working','sidW',null)")      # 워커 — bot 행이 정본
c.execute("insert into bot values('subj','architect','1',null,'working','sidS',null)")    # 측정 주체 — 제외
T0 = 1700000000
def d(i, issue, ts, root=None, extra=None, status='done', owner='fbot-lead-x', prj='1'):
    p = {"issue": issue, "prj": prj, "worker_bot_id": "w1", "root_dispatch_id": root or i}
    p.update(extra or {})
    c.execute("insert into job values(?,?,?,?,?,?,?)", (i, 'fbot_dispatch', status, json.dumps(p), json.dumps({}), owner, ts))
G = {"graph_source": "issue-map", "graph_edges": ["Issue1->Issue3"], "graph_preds": ["Issue1"]}
d('m1', 'Issue3', T0 + 3600, extra=G)                      # Issue3 해소(T0) 1h 뒤 표지 배분 → 인정
d('m2', 'Issue' '5', T0 + 3 * 86400, extra=dict(G, graph_edges=["Issue1->Issue" "5"]))   # (fixture 번호 — tagcheck 회피로 분리 표기) 3일 뒤 → 표지는 있으나 24h 밖
d('m3', 'Issue' '6', T0 + 160)                                # 교차 후행 — 표지 없음
d('m4', 'Issue9', T0 + 5)                                  # 무관
# 트리 A — 루트 + 자식 5 (hierarchy 3 · guard 1 · 미분류 1) = 6홉 → 보정(guard 제외) 5홉
d('tA', 'Issue20', T0 + 10)
for i, hr in enumerate(['hierarchy', 'hierarchy', 'hierarchy', 'guard', None]):
    d('tA%d' % i, 'Issue20', T0 + 11 + i, root='tA', extra={"hop_reason": hr} if hr else None)
c.execute("insert into job values('b1','fbot_body','closed',?,null,'fbot-chief-narae',?)", (json.dumps({"closed_reason": "reaped", "session_id": "x"}), T0 + 20))
c.execute("insert into job values('b2','fbot_body','closed',?,null,'fbot-lead-x',?)", (json.dumps({"closed_reason": "checkout"}), T0 + 20))
# M10a 정본 몸체 — 관리직은 fbot_body open 행, 워커는 bot 행
c.execute("insert into job values('bo1','fbot_body','open',?,null,'fbot-chief-narae',?)", (json.dumps({"session_id": "sidC", "pane": "none:none.0"}), T0 + 30))
c.execute("insert into job values('bo2','fbot_body','open',?,null,'fbot-lead-x',?)", (json.dumps({"session_id": "sidL"}), T0 + 30))
c.execute("insert into job values('fs1','fbot_session','done',?,null,'fbot-chief-narae',?)", (json.dumps({"bot_id": "fbot-chief-narae", "session_id": "sidC", "end_reason": "normal", "checkout_at": T0 + 40}), T0 + 40))
c.commit()
PY
# 실세션 증거 — sidL 만 방금 쓴 transcript, sidW 는 없음
CP="$T/claude-projects"; mkdir -p "$CP/-x"; echo '{}' > "$CP/-x/sidL.jsonl"
# 위임 로그 — fixture 5번에 auto_deps 표지(해소 T0 뒤 10초 → 24h 안)
LOG="$T/deleg.jsonl"
python3 - "$LOG" <<'PY'
import json, sys
rows = [{"id": "j1", "store": "deleg", "kind": "delegate", "status": "done", "payload": "prj2#Issue1", "result": "ok", "attempts": 1,
         "created_at": 1700000010, "auto_deps": {"auto_deps": True, "for_issue": "Issue" "5"}},
        {"id": "j1", "store": "deleg", "kind": "delegate", "status": "running", "payload": "prj2#Issue1", "result": "", "attempts": 1,
         "created_at": 1700000005, "auto_deps": {"auto_deps": True, "for_issue": "Issue" "5"}},
        {"id": "j2", "store": "deleg", "kind": "delegate", "status": "done", "payload": "이슈1 해결", "result": "ok", "attempts": 1, "created_at": 1700000020}]
open(sys.argv[1], "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
PY
SUM0=$(shasum "$DB" | cut -d' ' -f1)
OUT="$T/r.json"; SNAP="$T/snap.jsonl"
P3Z="P3-a=0,P3-b=0,P3-c=0,P3-d=0,P3-e=0"
python3 "$T/repo/scripts/fbot-graph-bot-metrics.py" --db "$DB" --since 0 --until 1800000000 --deleg-log "$LOG" --p3-override "$P3Z" \
  --snapshot-file "$SNAP" --out "$OUT" >/dev/null 2>&1
ok "exit0" "$?" "0"
j(){ python3 -c "import json,sys;d=json.load(open(sys.argv[2]));print(eval(sys.argv[1]))" "$1" "$OUT"; }
# M9a 표지 — 이슈 대상 m1·m2·m3·m4 + 트리 6 = 10 중 표지 2
ok "M9a 표지 분모 10"  "$(j 'd["marker"]["M9a"]["issue_target"]')" "10"
ok "M9a 표지 분자 2"   "$(j 'd["marker"]["M9a"]["M9a_marker"]')" "2"
ok "M9a 표지 20%"      "$(j 'd["marker"]["M9a"]["M9a_marker_pct"]')" "20.0"
ok "auto_deps 위임 job 1 (id 중복 제거)" "$(j 'd["marker"]["M9a"]["auto_deps_jobs"]')" "1"
ok "상한과 이름이 갈림" "$(j '"M9a_upper_with_depends" in d["graph"] and "M9a_upper_with_depends" not in d["marker"]["M9a"]')" "True"
# M9b — 사건: fixture 3·5·6번 (4번 선행 미완·7번 보류 제외)
ok "M9b 사건 3"        "$(j 'd["marker"]["M9b"]["all"]["denominator"]')" "3"
ok "M9b 인정 2 — 3번 배분 · 5번 위임" "$(j 'd["marker"]["M9b"]["all"]["recognized"]')" "2"
ok "M9b 배분만 인정 1" "$(j 'd["marker"]["M9b"]["all"]["recognized_dispatch_only"]')" "1"
ok "M9b 교차 분모 1"   "$(j 'd["marker"]["M9b"]["cross"]["denominator"]')" "1"
ok "M9b 교차 인정 0 — 6번 표지 없음" "$(j 'd["marker"]["M9b"]["cross"]["recognized"]')" "0"
ok "M9b 보류 제외 1"   "$(j 'd["marker"]["M9b"]["excluded_hold"]')" "1"
ok "M9b 선행 미완 1"   "$(j 'd["marker"]["M9b"]["pending_blocker"]')" "1"
ok "M9b 관찰 중 0 (사건 T0 는 until-24h 이전)" "$(j 'd["marker"]["M9b"]["observing"]["denominator"]')" "0"
ok "M9b 착지 전 기준선 키"  "$(j '"pre_landing_baseline" in d["marker"]["M9b"]')" "True"
ok "M9c 표지 배분 ok 2·bad 0" "$(j 'str(d["marker"]["M9c"]["graph_driven"]["ok"])+"·"+str(d["marker"]["M9c"]["graph_driven"]["bad"])')" "2·0"
ok "M9c 전체 이슈 배분 ok 3" "$(j 'd["marker"]["M9c"]["all_issue"]["ok"]')" "3"
ok "M10b 표지 키·초안 판정" "$(j '"verdict_all" in d["marker"]["M10b"]')" "True"
# M10c — 트리 A 6홉 → guard 제외 5홉 (6+ 1 → 0)
ok "M10c 6+ 원값 1"    "$(j 'd["marker"]["M10c"]["all"]["trees_6plus"]')" "1"
ok "M10c 6+ guard 제외 0" "$(j 'd["marker"]["M10c"]["all"]["trees_6plus_excl_guard"]')" "0"
ok "M10c 사유 분포"    "$(j 'd["marker"]["M10c"]["all"]["hop_reason"]')" "{'hierarchy': 3, 'guard': 1, '(미분류)': 1}"
# M10d — P3-b 이후 몸체
ok "M10d 총괄 강제 1"  "$(j 'd["marker"]["M10d"]["chief"]["forced"]')" "1"
ok "M10d 그 외 강제 0" "$(j 'd["marker"]["M10d"]["others"]["forced"]')" "0"
# M10a 스냅샷 — 정본 몸체 3(총괄 open·팀장 open·워커 wk) · 주체 subj 제외
for i in 1 2 3 4 5 6 7 8 9; do
  python3 "$T/repo/scripts/fbot-graph-bot-metrics.py" --db "$DB" --snapshot --snapshot-file "$SNAP" --exclude-bot subj \
    --claude-projects-dir "$CP" --no-ps --no-tmux --live-secs 100000000000 >/dev/null 2>&1
done
ok "스냅샷 9행"        "$(wc -l < "$SNAP" | tr -d ' ')" "9"
s1(){ python3 -c "import json,sys;d=[json.loads(l) for l in open(sys.argv[2])][-1];print(eval(sys.argv[1]))" "$1" "$SNAP"; }
ok "스냅샷 n 3"        "$(s1 'd["n"]')" "3"
ok "스냅샷 제외 1"     "$(s1 'd["excluded"]')" "1"
ok "스냅샷 일치 1(팀장 transcript)" "$(s1 'd["match_strong"]')" "1"
ok "스냅샷 종료 불일치 1(총괄 SessionEnd)" "$(s1 'd["mismatch_ended"]')" "1"
ok "스냅샷 무증거 1(워커)" "$(s1 'd["mismatch_no_evidence"]')" "1"
python3 "$T/repo/scripts/fbot-graph-bot-metrics.py" --db "$DB" --since 0 --until 1800000000 --deleg-log "$LOG" --p3-override "$P3Z" --snapshot-file "$SNAP" --out "$OUT" >/dev/null 2>&1
ok "9행 → 표본 부족"   "$(j 'd["marker"]["M10a"]["sufficient"]')" "False"
python3 "$T/repo/scripts/fbot-graph-bot-metrics.py" --db "$DB" --snapshot --snapshot-file "$SNAP" --exclude-bot subj \
  --claude-projects-dir "$CP" --no-ps --no-tmux --live-secs 100000000000 >/dev/null 2>&1
python3 "$T/repo/scripts/fbot-graph-bot-metrics.py" --db "$DB" --since 0 --until 1800000000 --deleg-log "$LOG" --p3-override "$P3Z" --snapshot-file "$SNAP" --out "$OUT" >/dev/null 2>&1
ok "10행 → 충분"      "$(j 'd["marker"]["M10a"]["sufficient"]')" "True"
ok "일치율 33.3%"      "$(j 'd["marker"]["M10a"]["strict_pct"]')" "33.3"
ok "원장 무변경"       "$(shasum "$DB" | cut -d' ' -f1)" "$SUM0"
echo "graph-bot-metrics-marker: $pass/$((pass+fail)) 통과"
[ "$fail" = 0 ]
