#!/bin/bash
# test_bundle_sync_compile_gate_issue663.sh — Issue663_12 회귀 테스트 (tdd playlist `bundle-sync-compile-gate`)
#
# 번들 동기는 «번들 == prj3 HEAD» 만 봤다. 2026-10-27 실측: prj3 HEAD(e654c6a5~)가 구문 오류였는데
# 74ee99d9 «prj3@2bd131c2 재동기» 가 그 판을 그대로 실었고(fbot-state.py 2315행 except 본문 누락 ·
# fbot-chief-report.py 366행 try 본문 누락), --check 는 «표류 없음» 을 냈다 — 같으면 통과라 컴파일을 보지 않았다.
#
# 무엇을 지키나
#   1. 원본(라이브)의 .py 가 ast 로 안 읽히거나 .sh 가 `bash -n` 을 못 넘으면 동기는 그 파일을 싣지 않는다
#      — drift 여부와 무관하게 거부, 이름으로 고지, rc 1. 멀쩡한 파일은 그대로 싣는다
#   2. 깨진 원본을 거부한 실행은 «부분 동기» — 핀(bundle-live-ref)·무결성 매니페스트를 봉인하지 않는다
#   3. --check 는 번들에 이미 실린 깨진 파일을 표류 0 이어도 잡는다(rc 1) — 이번 회귀의 모양
#   4. 디렉토리 유닛(skills·mcp)에 깨진 원본이 있으면 그 유닛을 싣지 않는다
#   5. zsh shebang 스크립트는 `zsh -n` 으로 본다(bash 문법 오탐 금지)
#
# 격리: 임시 git repo + 임시 HOME. 검사 대상 스크립트는 실물 복사.
# 실행: bash scripts/test_bundle_sync_compile_gate_issue663.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-compile.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (missing '$3')"; fi; }
commit_all() { git -C "$R" add -A && git -C "$R" -c user.name=t -c user.email=t@t commit -q -m step >/dev/null 2>&1; }
hasnt() { if printf '%s\n' "$2" | grep -qF -- "$3"; then fail "$1 (unexpected '$3')"; else ok "$1"; fi; }

R="$SB/repo"; H="$SB/home"; L="$H/.claude"; B="$R/plugins/fpm-core"
mkdir -p "$R/scripts" "$R/data" "$B/services/hub" "$B/hooks/lib" "$B/skills/fbot-icon" "$L/hooks/lib" "$L/skills/fbot-icon"
cp "$REPO/scripts/fpm-bundle-sync.sh" "$R/scripts/"
mkdir -p "$R/sh" && cp "$REPO/sh/fbot-python.sh" "$R/sh/"   # Issue663_13 — bundle-sync 의 python 해석 의존
mkdir -p "$R/sh" && cp "$REPO/sh/gen-integrity-manifest.sh" "$R/sh/"
echo "# hub" > "$B/services/hub/server.py"
mkdir -p "$R/services" && ln -s ../plugins/fpm-core/services/hub "$R/services/hub"
cat > "$R/data/scar-manifest.yml" <<'EOF'
payloads:
  plugin:
    scar:
      hooks:
        - good.py
        - bad.py
        - bad.sh
        - z.sh
EOF

# 번들 구판 — 전부 멀쩡
for n in good.py bad.py; do echo 'x = 0' > "$B/hooks/$n"; done
for n in bad.sh z.sh; do echo 'echo old' > "$B/hooks/$n"; done
echo 'x = 0' > "$B/skills/fbot-icon/gen.py"
git -C "$R" init -q && git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m base

# 라이브 신판 — good.py 는 멀쩡, bad.py 는 except 본문 누락, bad.sh 는 if 미종결,
#   z.sh 는 zsh 전용 문법(bash -n 은 실패, zsh -n 은 통과), 스킬 유닛엔 깨진 .py
printf 'x = 1\n' > "$L/hooks/good.py"
printf 'try:\n    x = 1\nexcept Exception:\ndef f():\n    pass\n' > "$L/hooks/bad.py"
printf 'if true; then\n  echo new\n' > "$L/hooks/bad.sh"
printf '#!/bin/zsh\nfor k v in a 1 b 2; do echo $k$v; done\n' > "$L/hooks/z.sh"
printf 'def g(:\n' > "$L/skills/fbot-icon/gen.py"

echo "[test_bundle_sync_compile_gate_issue663]"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "--check 는 깨진 원본이 있으면 exit 1" "$rc" "1"
has "--check 가 깨진 .py 원본을 고지" "$out" "BROKEN(원본) hooks/bad.py"
has "--check 가 깨진 .sh 원본을 고지" "$out" "BROKEN(원본) hooks/bad.sh"
hasnt "zsh 스크립트는 zsh -n 으로 본다(오탐 없음)" "$out" "BROKEN(원본) hooks/z.sh"
has "--check 가 깨진 스킬 유닛을 고지" "$out" "BROKEN(원본) skills/fbot-icon/gen.py"

sync_out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" 2>&1)"; rc=$?
check "깨진 원본을 거부한 동기는 rc 1" "$rc" "1"
check "멀쩡한 파일은 싣는다" "$(cat "$B/hooks/good.py")" "x = 1"
check "zsh 스크립트는 싣는다" "$(cmp -s "$B/hooks/z.sh" "$L/hooks/z.sh" && echo same)" "same"
check "깨진 .py 는 싣지 않는다(번들 구판 유지)" "$(cat "$B/hooks/bad.py")" "x = 0"
check "깨진 .sh 는 싣지 않는다(번들 구판 유지)" "$(cat "$B/hooks/bad.sh")" "echo old"
check "깨진 원본이 든 스킬 유닛은 싣지 않는다" "$(cat "$B/skills/fbot-icon/gen.py")" "x = 0"
has "동기가 거부 사실을 고지" "$sync_out" "BROKEN(원본) hooks/bad.py"
check "부분 동기는 무결성 매니페스트를 만들지 않는다" "$([ -e "$B/.fpm-integrity.json" ] && echo made || echo absent)" "absent"

commit_all

# 3. 번들에 이미 깨진 판이 실려 있고 원본도 같다(표류 0) — 이번 회귀의 모양
printf 'try:\n    x = 1\nexcept Exception:\ndef f():\n    pass\n' > "$B/hooks/bad.py"
printf 'if true; then\n  echo new\n' > "$B/hooks/bad.sh"
printf 'def g(:\n' > "$B/skills/fbot-icon/gen.py"
commit_all  # dirty 가드(SKIP)로 rc 1 이 나면 이 단언이 공허해진다 — 커밋해 깨끗한 상태에서 본다
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "번들 == 원본이어도 깨진 번들이면 --check exit 1" "$rc" "1"
has "--check 가 깨진 번들 파일을 고지" "$out" "BROKEN(번들) plugins/fpm-core/hooks/bad.py"
hasnt "깨진 판끼리 같으면 «표류 없음» 이라 말하지 않는다" "$out" "표류 없음"

# 원본을 고치면 다시 통과
check "깨진 번들은 dirty 가드가 아니라 게이트로 잡혔다" "$(printf '%s\n' "$out" | grep -c 'SKIP(dirty)')" "0"
printf 'x = 2\n' > "$L/hooks/bad.py"; printf 'echo new\n' > "$L/hooks/bad.sh"; printf 'x = 2\n' > "$L/skills/fbot-icon/gen.py"
HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" >/dev/null 2>&1; rc=$?
check "원본 복구 후 동기 rc 0" "$rc" "0"
check "복구된 원본을 싣는다" "$(cat "$B/hooks/bad.py")" "x = 2"

echo
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
