#!/bin/bash
# test_playlist_run_evidence_issue671.sh — Issue671 회귀 테스트 (tdd 러너 --rows-out 의 행별 ms·red 먼저 관측 증적)
#
# 묻는 것: *"러너가 prj3 격리 diff 리뷰(`fbot-review/1` tests 블록)에 줄 원천 3종 — 행별 ms · «구현 전 rc≠0 첫 실행» 기록 ·
#   증적 경로 — 를 남기되, 기존 소비자가 읽던 3열 TSV 는 그대로인가."*
#   ① 확장 없는 실행 → 종전과 같은 3열(id·결과·비고) — 기존 소비자(prj3 fbot-isolation `_read_rows`·fpm-deploy-record) 무영향
#   ② --rows-ext (또는 env FPM_ROWS_EXT=1) → 앞 3열 불변 + 4열 ms · 5열 red · 6열 log
#   ③ 4열 ms = 실제로 돈 행의 실행 시간, 안 돈 행(skip)은 0
#   ④ red 장부(tdd/results/red-first.tsv) — 행 id 별 «첫 실행» 이 rc≠0 이면 observed, 첫 실행이 통과면 green_first,
#      기록 없으면 none. 이후 실행이 통과해도 observed 는 유지되고, green_first 는 이후 실패해도 observed 로 오르지 않는다(R3)
#   ⑤ 장부는 gitignore 폴더(tdd/results)에 쓴다 — 작업 diff 를 오염시키지 않는다
#   ⑥ 6열 log = --log-dir 의 행 로그 경로(없으면 빈칸)
#
# 격리: 임시 repo(tdd/playlist.md·scripts/*.sh 합성) · 운영 repo 무접촉. 실행: bash scripts/test_playlist_run_evidence_issue671.sh
set -u

# R1 하네스(tdd/run-release.sh)가 FPM_PLAYLIST_MEMO(같은 실행 안 명령 재사용)를 export 한다 — 그대로 새면
#   샌드박스 playlist-run 이 행을 실제로 돌리지 않고 메모를 돌려줘 ms·장부·red 상태 단언이 전부 깨진다
#   (개발 재생목록 green·R1 red — Issue783 B10 실측). 샌드박스는 바깥 실행과 상태를 공유하지 않는다.
unset FPM_PLAYLIST_MEMO RELEASE_TEST_R1

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/playlist-evidence.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check(){ if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (got '$2', want '$3')"; fi; }
col()  { awk -F'\t' -v id="$2" -v c="$3" '$1==id{print $c}' "$1"; }
maxnf(){ awk -F'\t' '{ if (NF>m) m=NF } END{print m+0}' "$1"; }
minnf(){ awk -F'\t' 'NR==1{m=NF} { if (NF<m) m=NF } END{print m+0}' "$1"; }

H="$SB/h"
mkdir -p "$H/tdd" "$H/scripts"
cp "$REPO/tdd/playlist-run.py" "$H/tdd/"
cat > "$H/scripts/ok.sh" <<'EOF'
#!/bin/bash
sleep 0.4
echo "all fine"
EOF
cat > "$H/scripts/flip.sh" <<'EOF'
#!/bin/bash
# flag 파일이 없으면 red(rc 1), 있으면 green
if [ -f "$REPO_DIR/flag" ]; then echo "now green"; exit 0; fi
echo "boom: feature missing"
exit 1
EOF
cat > "$H/scripts/toggle.sh" <<'EOF'
#!/bin/bash
# 첫 실행은 통과, flag 가 생기면 실패 — «첫 실행이 통과면 이후 실패해도 observed 가 아니다» 용
if [ -f "$REPO_DIR/break" ]; then echo "broke later"; exit 1; fi
exit 0
EOF
cat > "$H/tdd/playlist.md" <<'EOF'
---
title: 합성 재생목록
---
| # | id | 채널 | 목표 | 근거 | 실행 | 상태 |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| 1 | `r-ok` | — | 통과 행 | x | `bash scripts/ok.sh` | ⬜ |
| 2 | `r-red` | — | red 후 green 행 | x | `bash scripts/flip.sh` | ⬜ |
| 3 | `r-late` | — | 첫 실행 통과 행 | x | `bash scripts/toggle.sh` | ⬜ |
| 4 | `r-skip` | — | 실행 수단 없음 | x | — | ⬜ |
EOF
run() { (cd "$H" && python3 tdd/playlist-run.py tdd/playlist.md "$@" >/dev/null 2>&1); }
LEDGER="$H/tdd/results/red-first.tsv"

echo "① 확장 없는 실행 = 종전 3열"
run --rows-out "$SB/plain.tsv"
check "행 4개" "$(wc -l < "$SB/plain.tsv" | tr -d ' ')" "4"
check "모든 줄이 정확히 3열" "$(minnf "$SB/plain.tsv")/$(maxnf "$SB/plain.tsv")" "3/3"
check "r-ok = pass" "$(col "$SB/plain.tsv" r-ok 2)" "pass"
check "r-red = fail (red 먼저)" "$(col "$SB/plain.tsv" r-red 2)" "fail"
check "r-skip = skip" "$(col "$SB/plain.tsv" r-skip 2)" "skip"
rm -rf "$H/tdd/results"

echo "② --rows-ext = 앞 3열 불변 + ms·red·log"
run --rows-out "$SB/ext.tsv" --rows-ext
check "모든 줄이 정확히 6열" "$(minnf "$SB/ext.tsv")/$(maxnf "$SB/ext.tsv")" "6/6"
check "앞 3열(id·결과) 불변: r-ok" "$(col "$SB/ext.tsv" r-ok 2)" "$(col "$SB/plain.tsv" r-ok 2)"
check "앞 3열(id·결과) 불변: r-red" "$(col "$SB/ext.tsv" r-red 2)" "$(col "$SB/plain.tsv" r-red 2)"
check "앞 3열(id·결과) 불변: r-skip" "$(col "$SB/ext.tsv" r-skip 2)" "$(col "$SB/plain.tsv" r-skip 2)"
check "비고(3열) 불변: r-skip" "$(col "$SB/ext.tsv" r-skip 3)" "$(col "$SB/plain.tsv" r-skip 3)"
rm -rf "$H/tdd/results"
(cd "$H" && FPM_ROWS_EXT=1 python3 tdd/playlist-run.py tdd/playlist.md --rows-out "$SB/envext.tsv" >/dev/null 2>&1)
check "env FPM_ROWS_EXT=1 도 6열" "$(minnf "$SB/envext.tsv")/$(maxnf "$SB/envext.tsv")" "6/6"
rm -rf "$H/tdd/results"

echo "③ ms 열"
ms_ok="$(col "$SB/ext.tsv" r-ok 4)"
case "$ms_ok" in ''|*[!0-9]*) fail "r-ok ms 가 정수가 아님 ('$ms_ok')" ;; *)
    if [ "$ms_ok" -ge 350 ] && [ "$ms_ok" -lt 5000 ]; then ok "r-ok ms = 실제 실행 시간 (${ms_ok}ms ≥ 350)"; else fail "r-ok ms 범위 밖 (${ms_ok}ms, sleep 0.4)"; fi ;; esac
check "안 돈 행(skip) ms = 0" "$(col "$SB/ext.tsv" r-skip 4)" "0"

echo "④ red 장부 — 첫 실행 기준"
run --rows-out "$SB/run1.tsv" --rows-ext          # 1회차: r-red 실패(red), r-ok·r-late 통과
check "1회차 r-red = observed" "$(col "$SB/run1.tsv" r-red 5)" "observed"
check "1회차 r-ok = green_first" "$(col "$SB/run1.tsv" r-ok 5)" "green_first"
check "1회차 r-late = green_first" "$(col "$SB/run1.tsv" r-late 5)" "green_first"
check "1회차 r-skip = none (돈 적 없음)" "$(col "$SB/run1.tsv" r-skip 5)" "none"
check "장부 파일 생성" "$([ -f "$LEDGER" ] && echo yes || echo no)" "yes"
check "장부에 r-red 1줄" "$(grep -c '^r-red	' "$LEDGER")" "1"
check "장부 r-red rc = 1" "$(awk -F'\t' '$1=="r-red"{print $3}' "$LEDGER")" "1"
if awk -F'\t' '$1=="r-red"{print $5}' "$LEDGER" | grep -q 'boom: feature missing'; then ok "장부 r-red 발췌 = 실패 출력"; else fail "장부 r-red 발췌 없음 ($(grep '^r-red' "$LEDGER"))"; fi
case "$(awk -F'\t' '$1=="r-red"{print $2}' "$LEDGER")" in ''|*[!0-9]*) fail "장부 r-red 시각이 epoch 아님" ;; *) ok "장부 r-red 시각 = epoch" ;; esac

touch "$H/flag"                                     # r-red 구현 완료(green)
touch "$H/break"                                    # r-late 는 이후 깨짐
run --rows-out "$SB/run2.tsv" --rows-ext
check "2회차 r-red 는 통과" "$(col "$SB/run2.tsv" r-red 2)" "pass"
check "2회차 r-red = observed 유지 (첫 실행 기준)" "$(col "$SB/run2.tsv" r-red 5)" "observed"
check "2회차 r-late 는 실패" "$(col "$SB/run2.tsv" r-late 2)" "fail"
check "2회차 r-late = green_first 유지 (이후 실패로 observed 가 되지 않음)" "$(col "$SB/run2.tsv" r-late 5)" "green_first"
check "장부 r-red 여전히 1줄 (첫 실행만 기록)" "$(grep -c '^r-red	' "$LEDGER")" "1"
check "장부 r-late 1줄" "$(grep -c '^r-late	' "$LEDGER")" "1"

echo "⑤ 장부 위치 = gitignore 폴더"
check "tdd/results/.gitignore 존재" "$([ -f "$H/tdd/results/.gitignore" ] && echo yes || echo no)" "yes"
check "tdd/results/.gitignore = '*'" "$(grep -cx '\*' "$H/tdd/results/.gitignore")" "1"

echo "⑥ log 열"
rm -rf "$H/tdd/results"; rm -f "$H/flag" "$H/break"
run --rows-out "$SB/nolog.tsv" --rows-ext
check "--log-dir 없음 → 6열 빈칸" "$(col "$SB/nolog.tsv" r-ok 6)" ""
rm -rf "$H/tdd/results"
run --rows-out "$SB/log.tsv" --rows-ext --log-dir "$SB/logs"
lp="$(col "$SB/log.tsv" r-red 6)"
if [ -n "$lp" ] && [ -f "$lp" ] && grep -q 'boom: feature missing' "$lp"; then ok "6열 = 행 로그 경로 (실패 출력 포함)"; else fail "6열 log 경로 이상 ('$lp')"; fi
check "skip 행 log = 빈칸" "$(col "$SB/log.tsv" r-skip 6)" ""

echo "⑦ 명시 장부 경로 --red-ledger"
rm -rf "$H/tdd/results"
run --rows-out "$SB/led.tsv" --rows-ext --red-ledger "$SB/custom-ledger.tsv"
check "지정 경로에 장부 생성" "$([ -f "$SB/custom-ledger.tsv" ] && echo yes || echo no)" "yes"
check "기본 위치엔 장부 없음" "$([ -f "$LEDGER" ] && echo yes || echo no)" "no"
check "지정 장부로 observed" "$(col "$SB/led.tsv" r-red 5)" "observed"

echo "⑧ 기존 소비자 무영향 — prj3 fbot-isolation._read_rows"
ISO="$HOME/.claude/hooks/lib/fbot-isolation.py"
if [ -f "$ISO" ]; then
  got="$(python3 - "$ISO" "$SB/plain.tsv" <<'PYEOF'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("iso", sys.argv[1]); m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
rows = m._read_rows(sys.argv[2])
print(";".join(f"{r['id']}={r['result']}" for r in rows))
print(any("\t" in r["note"] for r in rows))
PYEOF
)"
  check "3열 TSV → 기존 파서가 4행·note 에 탭 없음" "$(printf '%s' "$got" | tail -1)" "False"
  check "3열 TSV → 기존 파서 행 id=결과" "$(printf '%s' "$got" | head -1)" "r-ok=pass;r-red=fail;r-late=pass;r-skip=skip"
else
  ok "prj3 fbot-isolation 없음 — 건너뜀 (소비자 머신)"
fi

echo
echo "결과: pass $PASS · fail $FAIL"
[ "$FAIL" -eq 0 ]
