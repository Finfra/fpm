#!/bin/bash
# test_best_effort_gate_issue779.sh — Issue779 회귀 테스트 (출고 재생목록 «best-effort <X.Y.Z» 행 표지)
#
# 묻는 것: *"Windows 는 0.8.4 최대한 지원·비공식, 0.8.5 부터 공식"(decisions.md «Windows 공식 지원 시점») 정책이
#   출고 게이트에 기계로 박혔는가 — 표지 행의 실패가 표지 버전 **미만** 출고만 막지 않고, 결과는 숨기지 않는가."*
#   ① 표지 행 fail + --version 0.8.4 → 러너 rc 0 · 행 결과는 그대로 fail · 비고 머리에 `[best-effort <0.8.5]`
#   ② 같은 행 + --version 0.8.5 → rc 1 (0.8.5 부터 차단) · 비고 머리 표지 없음
#   ③ --version 없이(개발 실행) → rc 1 — 표지는 출고 버전이 있을 때만 뜻이 있다
#   ④ 표지 없는 fail 행은 --version 0.8.4 에서도 rc 1
#   ⑤ 표지 행 partial(rc 3) + 0.8.4 → rc 0
#   ⑥ 기록기: ① 의 행 TSV + --version 0.8.4 → result pass · `waived:` 에 행 id · 행 표에 fail 그대로
#   ⑦ 기록기: 같은 TSV 를 --version 0.8.5 로 기록 → result fail (기록기가 버전을 재확인 — 낡은 표지로 통과 못 함)
#
# 격리: 임시 repo(tdd/release.md·scripts/*.sh 합성) · 기록기는 --dry-run(증거·색인 무접촉). 실행: bash scripts/test_best_effort_gate_issue779.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/best-effort.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check(){ if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (got '$2', want '$3')"; fi; }
col()  { awk -F'\t' -v id="$2" -v c="$3" '$1==id{print $c}' "$1"; }

H="$SB/h"
mkdir -p "$H/tdd" "$H/scripts"
cp "$REPO/tdd/playlist-run.py" "$H/tdd/"
printf '#!/bin/bash\nexit 0\n' > "$H/scripts/ok.sh"
printf '#!/bin/bash\necho "win boom"\nexit 1\n' > "$H/scripts/bad.sh"
printf '#!/bin/bash\necho "skipped some"\nexit 3\n' > "$H/scripts/part.sh"

mk() {  # $1 = 표 행들
    cat > "$H/tdd/release.md" <<EOF
---
title: 합성 배포 재생목록
---
| # | id | 채널 | 목표 | 근거 | 실행 | 상태 |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- |
$1
EOF
}
run() {  # $1 = rows 파일, 나머지 = 러너 인자 → rc 출력
    (cd "$H" && python3 tdd/playlist-run.py tdd/release.md --rows-out "$1" "${@:2}" >/dev/null 2>&1); echo $?
}

R_OK='| 1 | `r-ok` | — | 통과 | x | `bash scripts/ok.sh` | ✅ |'
R_WIN='| 2 | `native-windows` | — | win | x | `bash scripts/bad.sh` · **best-effort <0.8.5** (Issue779) | ✅ |'
R_BAD='| 3 | `r-bad` | — | 표지 없는 실패 | x | `bash scripts/bad.sh` | ✅ |'
R_PART='| 2 | `native-windows` | — | win | x | `bash scripts/part.sh` · **best-effort <0.8.5** | ✅ |'

echo "▶ ① 표지 행 fail · --version 0.8.4"
mk "$R_OK
$R_WIN"
check "① rc 0" "$(run "$SB/r1.tsv" --version 0.8.4)" "0"
check "① 행 결과 fail 그대로" "$(col "$SB/r1.tsv" native-windows 2)" "fail"
case "$(col "$SB/r1.tsv" native-windows 3)" in
    "[best-effort <0.8.5]"*) ok "① 비고 머리 표지" ;;
    *) fail "① 비고 머리 표지 (got '$(col "$SB/r1.tsv" native-windows 3)')" ;;
esac

echo "▶ ② 같은 행 · --version 0.8.5"
check "② rc 1" "$(run "$SB/r2.tsv" --version 0.8.5)" "1"
case "$(col "$SB/r2.tsv" native-windows 3)" in
    "[best-effort"*) fail "② 0.8.5 에 표지가 붙음" ;;
    *) ok "② 비고 표지 없음" ;;
esac

echo "▶ ③ --version 없음"
check "③ rc 1" "$(run "$SB/r3.tsv")" "1"

echo "▶ ④ 표지 없는 fail 행"
mk "$R_OK
$R_WIN
$R_BAD"
check "④ rc 1" "$(run "$SB/r4.tsv" --version 0.8.4)" "1"

echo "▶ ⑤ 표지 행 partial · 0.8.4"
mk "$R_OK
$R_PART"
check "⑤ rc 0" "$(run "$SB/r5.tsv" --version 0.8.4)" "0"

echo "▶ ⑥⑦ 기록기 재확인"
rec() { bash "$REPO/scripts/fpm-deploy-record.sh" --gate release --repo "$REPO" --rows "$SB/r1.tsv" --version "$1" --dry-run 2>&1; }
out6="$(rec 0.8.4)"
check "⑥ result pass" "$(printf '%s\n' "$out6" | sed -n 's/^result: //p' | head -1)" "pass"
check "⑥ waived 행 id" "$(printf '%s\n' "$out6" | sed -n 's/^waived: //p' | head -1)" "native-windows"
case "$out6" in *'`native-windows` | fail |'*) ok "⑥ 행 표 fail 그대로" ;; *) fail "⑥ 행 표 fail 그대로" ;; esac
out7="$(rec 0.8.5)"
check "⑦ result fail" "$(printf '%s\n' "$out7" | sed -n 's/^result: //p' | head -1)" "fail"
case "$out7" in *"waived:"*) fail "⑦ 0.8.5 에 waived 가 붙음" ;; *) ok "⑦ waived 없음" ;; esac

echo "결과: PASS $PASS · FAIL $FAIL"
[ "$FAIL" -eq 0 ]
