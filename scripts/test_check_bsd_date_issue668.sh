#!/bin/bash
# test_check_bsd_date_issue668.sh — Issue668 회귀 테스트 (sh/check.sh [15-1] BSD date 검사의 거짓 PASS)
#
# 묻는 것: *"BSD date 만 있고 GNU fallback 이 없는 파일을 [15-1] 이 FAIL 로 잡는가."*
#   결함 — `$(grep -c … || echo 0)` 는 0 매치에서 grep 이 "0" 을 찍고 rc 1 이라 echo 가 또 찍어 "0\n0" 이 된다.
#   `[[ "0\n0" -eq 0 ]]` 는 산술 오류로 거짓이 되어 fail 분기를 건너뛰고, 위반이 «PASS» 로 둔갑한다.
#   ① BSD 만 있는 파일 → FAIL 이 나오고 산술 오류가 없다
#   ② BSD + GNU 둘 다 있는 파일 → PASS, FAIL 없음
#   ③ BSD 사용처가 없으면 → PASS
#   ④ BSD 만 있는 파일 + BSD/GNU 둘 다 있는 파일 혼재 → 위반 파일만 FAIL
#   ⑥ GNU 경로가 있되 형식 인자가 앞서는 형태(`date '+%F' -d '-5 days' || date -v-5d`) → 오탐 FAIL 이 아니라 PASS
#   ⑤ 정적 — check.sh 에 `grep -c … || echo 0` 패턴이 없다 (같은 결함의 다른 자리 방지)
#
# 격리: 임시 repo 사본(sh/check.sh·fpm-claude-bin.sh·data/install_manifest.sh) · HOME 도 임시. 실행: bash scripts/test_check_bsd_date_issue668.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/check-bsd-date.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
has()  { if printf '%s' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (없음: '$3')"; fi; }
hasnt(){ if printf '%s' "$2" | grep -qF -- "$3"; then fail "$1 (있으면 안 됨: '$3')"; else ok "$1"; fi; }

# 임시 repo 를 만들어 [15-1] 출력만 돌려준다 — 다른 항목의 FAIL 은 관심 밖
mkrepo() {
  local d="$SB/$1"
  mkdir -p "$d/sh" "$d/data" "$d/scripts" "$d/mcp" "$d/home"
  cp "$REPO/sh/check.sh" "$REPO/sh/fpm-claude-bin.sh" "$d/sh/"
  cp "$REPO/data/install_manifest.sh" "$d/data/"
  echo "$d"
}
run151() {   # $1=repo dir → [15-1] 검사가 낸 줄(15-2 이전)만
  HOME="$1/home" bash "$1/sh/check.sh" --no-scar 2>&1 | sed -n '/\[15\] 크로스플랫폼/,/\[15-2\]\|실행체 경로 해석\|홈 절대경로/p'
}

echo "① BSD date 만 있는 파일"
d="$(mkrepo a)"
printf '#!/bin/bash\nx=$(date -j -f "%%Y" 2026 +%%s)\n' > "$d/scripts/bsd-only.sh"
out="$(run151 "$d")"
has   "FAIL 로 잡힌다(파일명 포함)" "$out" "GNU fallback 없음: scripts/bsd-only.sh"
hasnt "거짓 PASS 로 둔갑하지 않는다" "$out" "BSD date 사용처 전부 GNU fallback 보유"
hasnt "산술 오류가 없다" "$out" "arithmetic syntax error"

echo "② BSD + GNU fallback"
d="$(mkrepo b)"
printf '#!/bin/bash\nx=$(date -j -f "%%Y" 2026 +%%s 2>/dev/null || date -d 2026 +%%s)\n' > "$d/scripts/both.sh"
out="$(run151 "$d")"
has   "PASS" "$out" "BSD date 사용처 전부 GNU fallback 보유"
hasnt "FAIL 없음" "$out" "GNU fallback 없음"
hasnt "산술 오류가 없다" "$out" "arithmetic syntax error"

echo "③ BSD date 사용처 없음"
d="$(mkrepo c)"
printf '#!/bin/bash\necho hi\n' > "$d/scripts/plain.sh"
out="$(run151 "$d")"
has   "PASS" "$out" "BSD date 사용처 전부 GNU fallback 보유"
hasnt "산술 오류가 없다" "$out" "arithmetic syntax error"

echo "④ 혼재"
d="$(mkrepo d)"
printf '#!/bin/bash\nx=$(date -v+1d +%%s)\n' > "$d/sh/bad.sh"
printf '#!/bin/bash\nx=$("$DATE" -v+1d +%%s || "$DATE" -d tomorrow +%%s)\n' > "$d/sh/good.sh"
out="$(run151 "$d")"
has   "위반 파일 FAIL" "$out" "GNU fallback 없음: sh/bad.sh"
hasnt "정상 파일은 FAIL 아님" "$out" "sh/good.sh"
hasnt "산술 오류가 없다" "$out" "arithmetic syntax error"

echo "⑥ GNU 경로(형식 인자 선행) + BSD fallback"
d="$(mkrepo e)"
printf "#!/bin/bash\nTS=\$(date '+%%Y-%%m-%%dT%%H:%%M:%%S' -d '-5 days' 2>/dev/null || date -v-5d '+%%Y-%%m-%%dT%%H:%%M:%%S')\n" > "$d/mcp/fmt-first.sh"
out="$(run151 "$d")"
has   "PASS (GNU -d 를 알아본다)" "$out" "BSD date 사용처 전부 GNU fallback 보유"
hasnt "오탐 FAIL 없음" "$out" "GNU fallback 없음"

echo "⑤ 정적 — grep -c … || echo 0 (주석 줄 제외)"
bad="$(grep -nE 'grep +-[a-zA-Z]*c[a-zA-Z]* .*\|\| *echo +0' "$REPO/sh/check.sh" | grep -vE '^[0-9]+:[[:space:]]*#')"
if [ -n "$bad" ]; then
  fail "check.sh 에 grep -c … || echo 0 가 남아 있다: $(printf '%s' "$bad" | head -3 | tr '\n' ' ')"
else
  ok "grep -c … || echo 0 패턴 없음"
fi

echo "결과: ok $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
