#!/bin/bash
# test_run_tdd_stdin_issue776.sh — Issue776 회귀 (tdd playlist `run-tdd-stdin`)
#
# tdd/run-tdd.sh 는 파싱 결과를 `while read … <<< "$parsed"` 로 돌며 케이스 `run` 을 `bash -c` 로 부른다. 그 자식이
# stdin 을 읽으면(ex) ssh·tmux·python 이 표준입력을 먹는다) 루프의 남은 케이스가 잘려 다음 케이스의 base64 가 깨진다 —
# fg1 실측: `base64: invalid input` + 깨진 id. macOS 에선 같은 자식이 stdin 을 안 먹어 드러나지 않았다(Issue769 의
# run-remote 페이로드가 같은 계열 · f088dc41).
#
# 무엇을 지키나: stdin 을 읽는 케이스 뒤의 케이스가 온전한 id·판정으로 돈다.
# 실행: bash scripts/test_run_tdd_stdin_issue776.sh
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/run-tdd-stdin.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
has()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (missing '$3')"; fi; }

echo "[test_run_tdd_stdin_issue776]"
# 러너는 자기 위치로 REPO_DIR 을 잡는다 — 임시 트리에 러너 사본 + 합성 케이스만 둔다(실 케이스 무접촉)
mkdir -p "$SB/tdd/cases"
cp "$REPO/tdd/run-tdd.sh" "$SB/tdd/run-tdd.sh"
cat > "$SB/tdd/cases/probe.yml" <<'YML'
cases:
  - id: eats-stdin
    desc: stdin 을 끝까지 읽는 케이스
    expect: contains:ok
    run: cat >/dev/null; echo ok
  - id: after-reader
    desc: 읽는 케이스 뒤의 케이스
    expect: contains:ok
    run: echo ok
  - id: after-reader-2
    desc: 두 번째 뒤 케이스
    expect: contains:ok
    run: echo ok
YML
out="$(bash "$SB/tdd/run-tdd.sh" --only probe 2>&1)"; rc=$?
has "읽는 케이스 자신이 통과" "$out" "eats-stdin"
has "뒤 케이스 1 이 온전한 id 로 통과" "$out" "after-reader "
has "뒤 케이스 2 가 온전한 id 로 통과" "$out" "after-reader-2"
has "전부 통과 집계" "$out" "PASS 3"
if printf '%s\n' "$out" | grep -q 'invalid input'; then fail "base64 디코드 오류 없음"; else ok "base64 디코드 오류 없음"; fi
[ "$rc" = 0 ] && ok "rc 0" || fail "rc $rc"
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" = 0 ]
