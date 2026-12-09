#!/bin/bash
# test_ship_verify_issue613.sh — Issue613 회귀 테스트 (출고 3대 검증 게이트 보강) · Issue663_6 3 OS 출고 판정
#
# fpm-ship-verify.sh 의 판정이 «명세의 FAIL 조건» 을 전부 rc=1 로 잡는지 검증한다. 원격은 부르지 않는다(--judge-only).
#   합성 증거는 3 OS 한 벌(fx-m Darwin · fx-l Linux · fx-w Windows 11) — 변이는 Windows(fx-w)에 건다 (Issue663_6: Windows FAIL = 출고 차단)
#   ① 정상 합성 증거(3 OS) → rc=0
#   ② plugin 버전 불일치 → rc=1 · ③ integrity FAIL → rc=1 · ④ /boards 404(구 hub) → rc=1
#   ⑤ clone_version ≠ 출고 버전 → rc=1 (종전엔 수집만 하고 판정 미반영)
#   ⑥ P1 FAIL → rc=1 · ⑦ P1 로그 없음 → rc=1 · ⑧ Windows symlink-support 단독 FAIL 도 FAIL(OS 예외 제거, Issue663_6)
#   ⑨ 캡처 shots/hub-<host>.png 없음 → rc=1 · ⑩ --skip-p1 / --skip-shots 는 표에 skip 으로 드러나고 출고 판정 미충족 rc=4
#   ⑭ OS 누락(Windows·Linux·macOS 중 하나라도 없음) → rc=4 · ⑮ Windows 10 네이티브는 D4 근거로 인정(사람 결정 2026-10-30) · Cygwin 은 D4 근거 불인정 고지 · ⑯ OS 미상은 커버로 안 친다
#   ⑪ --fixtures: 위 FAIL 경로를 스스로 돌려 전부 rc=1 확인 + 대조군 rc=0, 결과를 evidence/fixture-<ver>.log 로 보존
#   ⑫ 실 0.8.3 증거(사본) 재판정 → rc=0
#   ⑬ --propagate 는 소비자 전파 표준 명령(fpm-consumer-propagate.sh)을 부른다 (정적)
#
# 실행: bash scripts/test_ship_verify_issue613.sh
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
SV="$REPO/scripts/fpm-ship-verify.sh"
SB="$(mktemp -d "${TMPDIR:-/tmp}/shipverify613.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
echo "[test_ship_verify_issue613]"

VER=9.9.9
# mk <case-dir> [<win os 문자열>] — 정상 합성 증거 3 OS 한 벌 (fx-m Darwin · fx-l Linux · fx-w Windows, 기본 Windows 11)
mk() {
    local d="$1" wos="${2:-MINGW64_NT-10.0-22631}" h os
    mkdir -p "$d/evidence/shots"
    for h in "fx-m:Darwin" "fx-l:Linux" "fx-w:$wos"; do
        os="${h#*:}"; h="${h%%:*}"
        printf 'FPMR host=%s os=%s\nFPMR plugin=%s\nFPMR clone=abc1234 clone_version=%s\nFPMR integrity=PASS\nFPMR healthz=200 boards=200\nFPMR ssh_rc=0\n' "$h" "$os" "$VER" "$VER" > "$d/evidence/state-$h.log"
        printf 'FPMR host=%s\nFPMR tdd_rc=0\nFPMR sandbox_fail=0\nFPMR rc=0\n' "$h" > "$d/post-$h.log"
        echo png > "$d/evidence/shots/hub-$h.png"
    done
}
# judge <out> [추가 인자…] — 호스트는 HS(기본 3 OS)
judge() { local d="$1" a=() h; shift; for h in ${HS:-fx-m fx-l fx-w}; do a+=(--host "$h"); done
    bash "$SV" --tag "v$VER" --judge-only "${a[@]}" --out "$d" "$@" >"$d/out.txt" 2>&1; echo $?; }
W="evidence/state-fx-w.log"

d="$SB/good"; mk "$d"
check "① 정상 합성 증거(3 OS) → rc=0" "$(judge "$d")" "0"
grep -q "3 OS 출고 판정 PASS" "$d/out.txt" && ok "①' 출고 판정 PASS 표기" || fail "①' 출고 판정 PASS 미표기"

d="$SB/plug"; mk "$d"; sed -i.bak 's/^FPMR plugin=.*/FPMR plugin=0.0.1/' "$d/$W"
check "② Windows plugin 버전 불일치 → rc=1" "$(judge "$d")" "1"
d="$SB/integ"; mk "$d"; sed -i.bak 's/integrity=PASS/integrity=FAIL/' "$d/$W"
check "③ Windows integrity FAIL → rc=1" "$(judge "$d")" "1"
d="$SB/boards"; mk "$d"; sed -i.bak 's/boards=200/boards=404/' "$d/$W"
check "④ Windows /boards 404 → rc=1" "$(judge "$d")" "1"
d="$SB/clone"; mk "$d"; sed -i.bak 's/clone_version=[0-9.]*/clone_version=0.0.1/' "$d/$W"
check "⑤ Windows clone_version 불일치 → rc=1" "$(judge "$d")" "1"

d="$SB/p1fail"; mk "$d"; printf 'FPMR tdd_rc=1\n  ❌ some-case   무언가\n결과: PASS 3 / FAIL 1\nFPMR sandbox_fail=0\nFPMR rc=1\n' > "$d/post-fx-l.log"
check "⑥ P1 FAIL → rc=1" "$(judge "$d")" "1"
d="$SB/p1none"; mk "$d"; rm "$d/post-fx-w.log"
check "⑦ P1 로그 없음 → rc=1" "$(judge "$d")" "1"
d="$SB/p1sym"; mk "$d"; printf 'FPMR tdd_rc=1\n  ❌ symlink-support          심볼릭 링크를 만들 수 있다\n결과: PASS 35 / FAIL 1 / SKIP 8  (platform=windows)\nFPMR sandbox_fail=0\nFPMR rc=1\n' > "$d/post-fx-w.log"
check "⑧ Windows symlink-support 단독 FAIL → rc=1 (OS 예외 없음)" "$(judge "$d")" "1"
check "⑧' 판정기에 symlink-support 예외 분기가 없다" "$(grep -c 'symlink-support" \]' "$SV")" "0"

d="$SB/noshot"; mk "$d"; rm "$d/evidence/shots/hub-fx-w.png"
check "⑨ Windows 캡처 없음 → rc=1" "$(judge "$d")" "1"
d="$SB/skip"; mk "$d"; rm "$d/post-fx-w.log" "$d/evidence/shots/hub-fx-w.png"
check "⑩ --skip-p1 --skip-shots → 출고 판정 미충족 rc=4" "$(judge "$d" --skip-p1 --skip-shots)" "4"
grep -q "skip" "$d/out.txt" && ok "⑩' 표에 skip 이 드러난다" || fail "⑩' 표에 skip 미표기"
grep -q "skip-p1 (P1 생략)" "$d/out.txt" && ok "⑩'' 미충족 사유에 생략 표기" || fail "⑩'' 생략 사유 미표기"

# ⑭ OS 누락
d="$SB/nowin"; mk "$d"
check "⑭ Windows 머신 없음 → rc=4" "$(HS='fx-m fx-l' judge "$d")" "4"
grep -q "Windows 머신 없음" "$d/out.txt" && ok "⑭' 사유 «Windows 머신 없음»" || fail "⑭' 사유 미표기"
d="$SB/nolinux"; mk "$d"
check "⑭ Linux 머신 없음 → rc=4" "$(HS='fx-m fx-w' judge "$d")" "4"
d="$SB/nomac"; mk "$d"
check "⑭ macOS 머신 없음 → rc=4" "$(HS='fx-l fx-w' judge "$d")" "4"
d="$SB/nowinfail"; mk "$d"; sed -i.bak 's/integrity=PASS/integrity=FAIL/' "$d/evidence/state-fx-l.log"
check "⑭ OS 누락 + FAIL 이면 FAIL 이 우선 → rc=1" "$(HS='fx-m fx-l' judge "$d")" "1"

# ⑮ Windows 10 네이티브 = D4 근거 인정 (사람 결정 2026-10-30, fbotreq-1793340079-cadd1c0f) — «대리 검증·미충족» 고지가 없어야 한다
d="$SB/win10"; mk "$d" MINGW64_NT-10.0-19045
check "⑮ Windows 10 호스트 → rc=0" "$(judge "$d")" "0"
grep -q "Windows 10(build 19045) — D4 근거 인정" "$d/out.txt" && ok "⑮' D4 근거 인정 고지" || fail "⑮' Windows 10 인정 고지 없음"
grep -q "대리 검증\|미충족 (plan Q2)" "$d/out.txt" && fail "⑮'' 구 «대리 검증·미충족» 문구 잔존" || ok "⑮'' 구 문구 없음"
d="$SB/win11"; mk "$d"; judge "$d" >/dev/null
grep -q "D4 근거 인정\|대리 검증" "$d/out.txt" && fail "⑮''' Windows 11 인데 Windows 10 고지" || ok "⑮''' Windows 11 은 고지 없음"
d="$SB/cygwin"; mk "$d" CYGWIN_NT-10.0-19045
check "⑮ Cygwin 도 Windows 계열 → rc=0" "$(judge "$d")" "0"
grep -q "비네이티브" "$d/out.txt" && ok "⑮'''' Cygwin 은 D4 근거 불인정 고지" || fail "⑮'''' Cygwin 고지 없음"
d="$SB/msys"; mk "$d" MSYS_NT-10.0-26100
check "⑮ MSYS 계열도 Windows 로 친다 → rc=0" "$(judge "$d")" "0"

# ⑯ OS 미상은 커버로 안 친다
d="$SB/unk"; mk "$d" SomethingElse
check "⑯ Windows 자리 OS 미상 → rc=4" "$(judge "$d")" "4"

# ⑪ --fixtures
d="$SB/fx"; mkdir -p "$d"
bash "$SV" --tag "v$VER" --fixtures --out "$d" >"$d/out.txt" 2>&1; rc=$?
check "⑪ --fixtures rc=0(모든 FAIL 경로가 rc=1 로 잡힘)" "$rc" "0"
[ -s "$d/evidence/fixture-$VER.log" ] && ok "⑪' evidence/fixture-$VER.log 보존" || fail "⑪' fixture 로그 없음"
n=$(grep -c "rc=1 (기대 1) OK" "$d/evidence/fixture-$VER.log" 2>/dev/null || echo 0)
check "⑪'' FAIL fixture 7종 rc=1" "$n" "7"
n=$(grep -c "rc=4 (기대 4) OK" "$d/evidence/fixture-$VER.log" 2>/dev/null || echo 0)
check "⑪''' 미충족 fixture 2종 rc=4(OS 누락·생략)" "$n" "2"
grep -q "win-symlink" "$d/evidence/fixture-$VER.log" && ok "⑪'''' Windows symlink FAIL fixture 포함" || fail "⑪'''' win-symlink fixture 없음"

# ⑫ 실 0.8.3 증거 사본
REAL="$REPO/_doc_work/_release/v0.8.3"
if [ -d "$REAL/evidence" ]; then
    cp -R "$REAL" "$SB/real"
    # --host 명시 — 호스트 목록을 tdd/remote.local.sh(머신별 ssh 설정)에서 구하면 그 파일이 없는 소비자 머신에서 판정 전에 rc 2 (Issue776 · fg1 실측). 증거에 박힌 3대 이름은 고정
    bash "$SV" --tag v0.8.3 --judge-only --host jma --host fg1 --host jpc1 --out "$SB/real" >"$SB/real-out.txt" 2>&1; rc=$?
    check "⑫ 실 0.8.3 증거(jma·fg1·jpc1) → rc=0" "$rc" "0"
    grep -q "Windows 10(build 19045) — D4 근거 인정" "$SB/real-out.txt" && ok "⑫' jpc1 Windows 10 D4 근거 인정 고지" || fail "⑫' jpc1 고지 없음"
else
    ok "⑫ (0.8.3 증거 없음 — skip)"
fi

# ⑬ 배선(정적)
grep -q "fpm-consumer-propagate.sh" "$SV" && grep -q -- "--propagate" "$SV" && ok "⑬ --propagate → 소비자 전파 표준 명령" || fail "⑬ --propagate 배선 없음"

echo "결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
