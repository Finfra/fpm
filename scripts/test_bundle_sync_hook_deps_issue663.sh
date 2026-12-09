#!/bin/bash
# test_bundle_sync_hook_deps_issue663.sh — Issue663_1 회귀 테스트 (tdd playlist `bundle-sync-hook-deps`)
#
# 번들 훅이 **형제 훅**을 부르는데 그 형제가 번들에 없으면 소비자 머신에서 조용히 빠진다.
# 2026-10-27 실측: 번들 fbot-tick.sh → fbot-registry-health.py 부재(prj3#Issue1175 원장 손상 방어가
# 배포본에서 `[ -f … ] || return 0` 로 무음 skip) · dispatch-sessionstart.sh → lang-anchor.sh·
# py-baseline-check.sh 등 5종 부재. Issue561 이 lib 의존만 동반 반입하고 형제 훅은 «수동 편입» 으로
# 남겨 둔 것이 원인이다 — 편입된 훅의 의존은 새 편입 결정이 아니다(Issue561 과 같은 논리).
#
# 무엇을 지키나
#   1. 번들 훅(라이브 판)이 `$HOOKS_DIR/x`·`$(dirname "$0")/x`·`$HOME/.claude/hooks/x` 로 부르는
#      형제 훅이 번들에 없으면 --check 가 이름으로 고지하고 exit 1
#   2. 동기는 그 형제를 싣고, 형제의 형제도 전이로 싣는다
#   3. 동기는 실은 형제를 scar-manifest.yml hooks[] 에 선언한다(선언 ↔ 디스크 일치 유지)
#   4. 주석 속 이름(경로 접두 없음)·라이브에도 없는 참조·번들에 없는 훅의 의존은 만들지 않는다
#   5. `$HOME/.claude/hooks/` 참조는 플러그인 전용 설치에서 깨지므로 HOME-REF 로 고지한다
#
# 격리: 임시 git repo + 임시 HOME. 검사 대상 스크립트는 실물 복사.
# 실행: bash scripts/test_bundle_sync_hook_deps_issue663.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-hookdeps.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (missing '$3')"; fi; }

R="$SB/repo"; H="$SB/home"; L="$H/.claude"; B="$R/plugins/fpm-core"
mkdir -p "$R/scripts" "$R/data" "$B/services/hub" "$B/hooks/lib" "$L/hooks/lib"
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
        - tick.sh
        - start.sh
        - lib/old.sh
    hooks_origin_rel_home: ".claude/hooks"
EOF

# 번들: tick.sh·start.sh(구판), lib/old.sh
echo 'echo old' > "$B/hooks/tick.sh"
echo 'echo old' > "$B/hooks/start.sh"
echo '# old' > "$B/hooks/lib/old.sh"
git -C "$R" init -q && git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m base

# 라이브: tick.sh 가 $HOOKS_DIR/health.py 를, start.sh 가 dirname 기준 anchor.sh 와 $HOME 경로 say.sh 를 부른다.
#   health.py 는 다시 $HOOKS_DIR/deep.sh 를 부른다(전이). 주석의 note.sh·라이브에 없는 ghost.sh 는 만들지 않는다.
#   unbundled.sh(번들에 없는 훅)가 부르는 only.sh 는 싣지 않는다.
cat > "$L/hooks/tick.sh" <<'EOF'
HOOKS_DIR="$(cd "$(dirname "$0")" && pwd)"
# 판정은 hooks/note.sh 단일 지점 (주석 — 경로 접두 없음)
#   예전엔 "$HOOKS_DIR/note.sh" 를 불렀다 (주석 줄 — 경로 접두가 있어도 참조 아님)
[ -f "$HOOKS_DIR/health.py" ] || exit 0
python3 "$HOOKS_DIR/health.py" check
"$HOOKS_DIR/ghost.sh" || true
EOF
cat > "$L/hooks/start.sh" <<'EOF'
bash "$(dirname "$0")/anchor.sh"
. "$HOME/.claude/hooks/say.sh"
EOF
printf 'import subprocess\nDEEP = "$HOOKS_DIR/deep.sh"\n' > "$L/hooks/health.py"
echo 'echo deep' > "$L/hooks/deep.sh"
echo 'echo anchor' > "$L/hooks/anchor.sh"
echo 'echo say' > "$L/hooks/say.sh"
echo 'echo note' > "$L/hooks/note.sh"
echo '"$HOOKS_DIR/only.sh"' > "$L/hooks/unbundled.sh"
echo 'echo only' > "$L/hooks/only.sh"
echo '# old' > "$L/hooks/lib/old.sh"

echo "[test_bundle_sync_hook_deps_issue663]"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "--check 는 누락 형제가 있으면 exit 1" "$rc" "1"
has "--check 가 \$HOOKS_DIR 형제를 고지" "$out" "DRIFT plugins/fpm-core/hooks/health.py"
has "--check 가 dirname 형제를 고지" "$out" "DRIFT plugins/fpm-core/hooks/anchor.sh"
has "--check 가 전이 형제를 고지" "$out" "DRIFT plugins/fpm-core/hooks/deep.sh"
has "--check 가 \$HOME/.claude 참조 형제를 고지" "$out" "DRIFT plugins/fpm-core/hooks/say.sh"
has "\$HOME/.claude/hooks 참조를 HOME-REF 로 고지" "$out" "HOME-REF plugins/fpm-core/hooks/start.sh → say.sh"
check "--check 는 아무것도 만들지 않는다" "$(ls "$B/hooks" | tr '\n' ' ')" "lib start.sh tick.sh "

sync_out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" 2>&1)"; rc=$?
check "동기 rc 0" "$rc" "0"
for n in health.py anchor.sh deep.sh say.sh; do
  if cmp -s "$B/hooks/$n" "$L/hooks/$n"; then ok "형제 $n 을 싣는다"; else fail "형제 $n 을 싣는다"; fi
done
for n in note.sh ghost.sh only.sh unbundled.sh; do
  check "$n 은 싣지 않는다" "$([ -e "$B/hooks/$n" ] && echo made || echo absent)" "absent"
done
MAN="$(cat "$R/data/scar-manifest.yml")"
for n in health.py anchor.sh deep.sh say.sh; do
  has "manifest hooks[] 에 $n 선언" "$MAN" "        - $n"
done
check "manifest 에 실지 않은 것은 선언하지 않는다" "$(grep -c -e '- note.sh' -e '- only.sh' "$R/data/scar-manifest.yml")" "0"
has "새 파일을 커밋 대상으로 고지" "$sync_out" "+ plugins/fpm-core/hooks/health.py"

git -C "$R" add -A && git -C "$R" -c user.name=t -c user.email=t@t commit -q -m synced >/dev/null 2>&1
HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check >/dev/null 2>&1; rc=$?
check "동기 후 --check exit 0 (HOME-REF 는 고지만, 표류 아님)" "$rc" "0"
HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" >/dev/null 2>&1
check "재동기는 manifest 를 중복 선언하지 않는다" "$(grep -c -- '- health.py' "$R/data/scar-manifest.yml")" "1"

echo
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
