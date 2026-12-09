#!/bin/bash
# test_playlist_changed_issue715.sh — Issue715 회귀 테스트 (재생목록 러너 --changed · 영향 행만)
#
# 왜: 핀봇 배분 지시서 기본 완료 조항은 «영향받는 기존 회귀 행» 실행을 요구하는데(prj3 fbot-lead.py
#   BRIEF_DEFAULT_CLAUSE), prj1 러너(tdd/playlist-run.py)에는 «영향 행만» 고르는 수단이 없어 워커가
#   전건(수십 분)을 돌리거나 건너뛰었다. prj3 tdd/run.sh --changed 휴리스틱을 prj1 러너에 옮긴다.
#
#   T1 변경 없음 → 0행 실행 · rc 0
#   T2 a.sh 수정 → A 행만 (B·C 미실행)
#   T3 미추적 새 파일 b-helper.sh 를 b.sh 가 언급 → 명령이 부르는 파일 본문 1단계로 B 행
#   T4 playlist.md 에 새 행 D 추가 → D 행(새로 쓰거나 고친 행은 무조건)
#   T5 러너 자체(tdd/playlist-run.py) 변경 → 전건
#   T6 --changed --list 는 대상 행만 나열
#   T7 frontmatter 계약 — 실 tdd/playlist.md 가 regress_changed 를 선언하고, 그 명령이 이 러너의 --changed 다
#
# 대상: 이 저장소의 tdd/playlist-run.py (fixture 에 복사해 그 사본을 돈다 — 러너 위치가 repo 루트 판정 기준)
# 실행: bash scripts/test_playlist_changed_issue715.sh
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNNER_SRC="$REPO/tdd/playlist-run.py"
SB="$(mktemp -d "${TMPDIR:-/tmp}/pl-changed.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }

# fixture repo — 행 3개(A→a.sh · B→b.sh · C→c.sh). 각 스크립트는 실행 표지 파일을 남긴다
mk_fixture() {
  local d="$1"
  rm -rf "$d"; mkdir -p "$d/tdd" "$d/scripts"
  cp "$RUNNER_SRC" "$d/tdd/playlist-run.py"
  for x in a b c; do
    printf '#!/bin/bash\ntouch "%s/ran-%s"\n' "$d" "$x" > "$d/scripts/$x.sh"
  done
  cat > "$d/tdd/playlist.md" <<'MD'
---
title: fixture
---

| #   | id  | 목표 | 실행                   | 상태 |
| :-- | :-- | :--- | :--------------------- | :--- |
| 1   | `A` | a    | `bash scripts/a.sh`    | ✅   |
| 2   | `B` | b    | `bash scripts/b.sh`    | ✅   |
| 3   | `C` | c    | `bash scripts/c.sh`    | ✅   |
MD
  git -C "$d" init -q
  git -C "$d" -c user.name=t -c user.email=t@t add -A
  git -C "$d" -c user.name=t -c user.email=t@t commit -qm init
}
ran() { ls "$1"/ran-* 2>/dev/null | sed 's#.*/ran-##' | sort | tr '\n' ' ' | sed 's/ $//'; }
run_changed() { python3 "$1/tdd/playlist-run.py" "$1/tdd/playlist.md" --changed "${@:2}"; }

echo "── T1 변경 없음 → 0행"
F="$SB/t1"; mk_fixture "$F"
out=$(run_changed "$F" 2>&1); rc=$?
[ "$rc" -eq 0 ] && ok "T1 rc 0" || fail "T1 rc 0 (got $rc: $(echo "$out" | tail -2))"
[ -z "$(ran "$F")" ] && ok "T1 실행 행 없음" || fail "T1 실행 행 없음 (ran: $(ran "$F"))"

echo "── T2 a.sh 수정 → A 만"
F="$SB/t2"; mk_fixture "$F"
echo "# edit" >> "$F/scripts/a.sh"
out=$(run_changed "$F" 2>&1); rc=$?
[ "$rc" -eq 0 ] && ok "T2 rc 0" || fail "T2 rc 0 (got $rc: $(echo "$out" | tail -2))"
[ "$(ran "$F")" = "a" ] && ok "T2 A 만 실행" || fail "T2 A 만 실행 (ran: '$(ran "$F")')"

echo "── T3 b.sh 가 부르는 새 파일(미추적) → B"
F="$SB/t3"; mk_fixture "$F"
printf '#!/bin/bash\ntouch "%s/ran-b"\nbash scripts/b-helper.sh\n' "$F" > "$F/scripts/b.sh"
git -C "$F" -c user.name=t -c user.email=t@t commit -qam "b calls helper"
printf '#!/bin/bash\ntrue\n' > "$F/scripts/b-helper.sh"
out=$(run_changed "$F" 2>&1); rc=$?
[ "$(ran "$F")" = "b" ] && ok "T3 B 만 실행" || fail "T3 B 만 실행 (ran: '$(ran "$F")' rc=$rc)"

echo "── T4 playlist.md 새 행 D → D"
F="$SB/t4"; mk_fixture "$F"
printf '#!/bin/bash\ntouch "%s/ran-d"\n' "$F" > "$F/scripts/d.sh"
git -C "$F" -c user.name=t -c user.email=t@t add -A
git -C "$F" -c user.name=t -c user.email=t@t commit -qm "d.sh"
printf '| 4   | `D` | d    | `bash scripts/d.sh`    | ✅   |\n' >> "$F/tdd/playlist.md"
out=$(run_changed "$F" 2>&1); rc=$?
[ "$(ran "$F")" = "d" ] && ok "T4 D 만 실행" || fail "T4 D 만 실행 (ran: '$(ran "$F")' rc=$rc)"

echo "── T5 러너 변경 → 전건"
F="$SB/t5"; mk_fixture "$F"
echo "# runner edit" >> "$F/tdd/playlist-run.py"
out=$(run_changed "$F" 2>&1); rc=$?
[ "$(ran "$F")" = "a b c" ] && ok "T5 전건 실행" || fail "T5 전건 실행 (ran: '$(ran "$F")' rc=$rc)"

echo "── T6 --changed --list → 대상 행만"
F="$SB/t6"; mk_fixture "$F"
echo "# edit" >> "$F/scripts/c.sh"
out=$(run_changed "$F" --list 2>&1); rc=$?
ids=$(echo "$out" | awk -F'\t' 'NF>=3{print $1}' | tr '\n' ' ' | sed 's/ $//')
[ "$ids" = "C" ] && ok "T6 목록 = C" || fail "T6 목록 = C (got '$ids' rc=$rc)"
[ -z "$(ran "$F")" ] && ok "T6 --list 는 실행 안 함" || fail "T6 --list 는 실행 안 함"

echo "── T7 실 재생목록 frontmatter 계약"
fm=$(awk 'NR==1&&/^---$/{f=1;next} f&&/^---$/{exit} f' "$REPO/tdd/playlist.md")
val=$(echo "$fm" | sed -n 's/^regress_changed:[[:space:]]*//p')
[ "$val" = "bash tdd/run-playlist.sh --changed" ] && ok "T7 regress_changed 선언" || fail "T7 regress_changed 선언 (got '$val')"

echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
