#!/bin/bash
# test_browser_open_orca_issue758.sh — Issue758 회귀 테스트 (tdd playlist `browser-open-orca-tab`)
#
# Orca 세션(ORCA_WORKTREE_ID 존재 + orca CLI)에서 fpm-browser-open.sh 가 외부 브라우저 대신
# 그 프로젝트(worktree)의 Orca 브라우저 칸에 탭으로 여는지 확인한다.
#
# 무엇을 지키나
#   1. Orca 밖이면 orca 를 부르지 않고 종전 open 경로
#   2. 브라우저 탭이 없으면 `tab create --url U --split right` — 칸 신설
#   3. 탭이 있으면 `tab create --url U` (분할 없음) — 같은 칸에 탭 추가
#   4. 같은 URL 탭이 있으면 새로 만들지 않고 `tab switch --page <id>`
#   5. orca 실패면 종전 open 으로 폴백(fail-open)
#   6. FPM_OPEN_NO_ORCA=1 이면 Orca 분기 우회
#   7. -a none 은 Orca 에서도 아무것도 열지 않는다
#
# 격리: PATH 앞에 orca·open·osascript·curl 스텁. 실제 브라우저·Orca 를 건드리지 않는다.
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
HELPER="$REPO/plugins/fpm-core/hooks/fpm-browser-open.sh"
SB="$(mktemp -d "${TMPDIR:-/tmp}/browser-orca.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
has()  { if grep -qF -- "$2" "$3" 2>/dev/null; then ok "$1"; else fail "$1 (want '$2' in $(basename "$3"): $(tr '\n' '|' < "$3" 2>/dev/null))"; fi; }
hasnt() { if grep -qF -- "$2" "$3" 2>/dev/null; then fail "$1 (unwanted '$2' in $(basename "$3"))"; else ok "$1"; fi; }

BIN="$SB/bin"; mkdir -p "$BIN"
# orca 스텁 — 호출 인자를 기록. tab list 는 $ORCA_STUB_TABS(JSON) 를 낸다. ORCA_STUB_FAIL=1 이면 전부 실패
cat > "$BIN/orca" <<'S'
#!/bin/bash
echo "$*" >> "$STUB_LOG/orca.log"
[ "${ORCA_STUB_FAIL:-0}" = "1" ] && { echo '{"ok":false}' ; exit 1; }
if [ "$1 $2" = "tab list" ]; then
  # ${VAR:-{…}} 는 첫 } 에서 끝나 JSON 이 깨지므로 if 로 가른다
  if [ -n "${ORCA_STUB_TABS:-}" ]; then printf '%s\n' "$ORCA_STUB_TABS"
  else echo '{"ok":true,"result":{"tabs":[]}}'; fi
else
  echo '{"ok":true,"result":{}}'
fi
S
printf '#!/bin/bash\necho "$*" >> "$STUB_LOG/open.log"\n' > "$BIN/open"
printf '#!/bin/bash\ncat >/dev/null 2>&1; exit 0\n' > "$BIN/osascript"
printf '#!/bin/bash\nexit 7\n' > "$BIN/curl"
chmod +x "$BIN"/*

U="http://hub.test:9876/md-doc?path=/tmp/a.md"
TABS_OTHER='{"ok":true,"result":{"tabs":[{"browserPageId":"p-other","url":"http://hub.test:9876/md-doc?path=/tmp/z.md","index":0}]}}'
TABS_SAME='{"ok":true,"result":{"tabs":[{"browserPageId":"p-other","url":"http://hub.test:9876/hub","index":0},{"browserPageId":"p-same","url":"'"$U"'","index":1}]}}'

# run <case> [env...] -- [helper args...]
run() {
  local name="$1"; shift
  export STUB_LOG="$SB/$name"; mkdir -p "$STUB_LOG"; : > "$STUB_LOG/orca.log"; : > "$STUB_LOG/open.log"
  local envs=()
  while [ "$1" != "--" ]; do envs+=("$1"); shift; done; shift
  env -u ORCA_WORKTREE_ID -u FPM_OPEN_NO_ORCA -u ORCA_STUB_TABS -u ORCA_STUB_FAIL \
    PATH="$BIN:/usr/bin:/bin" STUB_LOG="$STUB_LOG" "${envs[@]}" \
    bash "$HELPER" "$@" >/dev/null 2>&1
}

echo "[1] Orca 밖 → 종전 open"
run c1 X=1 -- -a firefox -f true -r false "$U"
hasnt "orca 미호출" "tab" "$SB/c1/orca.log"
has   "open 호출" "$U" "$SB/c1/open.log"

echo "[2] Orca · 탭 없음 → split right 신설"
run c2 ORCA_WORKTREE_ID=wt1 -- -a firefox -f false -r false "$U"
has   "tab create --split right" "tab create --url $U --split right" "$SB/c2/orca.log"
hasnt "외부 open 안 함" "$U" "$SB/c2/open.log"

echo "[3] Orca · 다른 탭 있음 → 같은 칸에 탭 추가"
run c3 ORCA_WORKTREE_ID=wt1 "ORCA_STUB_TABS=$TABS_OTHER" -- -a firefox -f false -r false "$U"
has   "tab create (분할 없음)" "tab create --url $U" "$SB/c3/orca.log"
hasnt "split 없음" "--split" "$SB/c3/orca.log"
hasnt "외부 open 안 함" "$U" "$SB/c3/open.log"

echo "[4] Orca · 같은 URL 탭 있음 → switch"
run c4 ORCA_WORKTREE_ID=wt1 "ORCA_STUB_TABS=$TABS_SAME" -- -a firefox -f false -r false "$U"
has   "tab switch --page p-same" "tab switch --page p-same" "$SB/c4/orca.log"
hasnt "새 탭 안 만듦" "tab create" "$SB/c4/orca.log"

echo "[5] Orca 실패 → open 폴백"
run c5 ORCA_WORKTREE_ID=wt1 ORCA_STUB_FAIL=1 -- -a firefox -f true -r false "$U"
has   "open 폴백" "$U" "$SB/c5/open.log"

echo "[6] FPM_OPEN_NO_ORCA=1 → 우회"
run c6 ORCA_WORKTREE_ID=wt1 FPM_OPEN_NO_ORCA=1 -- -a firefox -f true -r false "$U"
hasnt "orca 미호출" "tab" "$SB/c6/orca.log"
has   "open 호출" "$U" "$SB/c6/open.log"

echo "[7] -a none → 아무것도 안 엶"
run c7 ORCA_WORKTREE_ID=wt1 -- -a none -f false -r false "$U"
hasnt "orca 미호출" "tab" "$SB/c7/orca.log"
hasnt "open 미호출" "$U" "$SB/c7/open.log"

echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
