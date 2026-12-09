#!/bin/bash
# test_bundle_sync_policy_data_issue663_14.sh — Issue663_14 회귀 테스트 (tdd playlist #86 bundle-sync-policy-data)
#
# 번들 훅이 지연 적재하는 lib(`lib/fbot-diff-authority.py`, prj3#Issue1191 D-R6)가 **번들 배치에서** 동작하려면
# 그 lib 이 읽는 정책 값 파일 2종(`data/aoa/diff-review-authority.yml`·`data/decision-authority.yml`)이
# lib 옆(= `<번들>/hooks/lib/../../data`)에 함께 있어야 한다. 한쪽만 넘어가면 소비자에서 diff 리뷰 authority 판정이
# FileNotFoundError(PolicyError)로 죽는다 — PLACEMENT(런타임) 게이트와 같은 축(런타임 코드의 원본 전용 배치 의존).
#
# 격리: 임시 git repo + 임시 HOME(라이브 = $HOME/.claude, git repo 아님 → 작업트리 원본). 실 저장소 무접촉.
#   lib·정책 파일은 **prj3 실물을 복사**해 쓴다 — 재구현을 검사하면 회귀를 못 잡는다.
#
# 실행: bash scripts/test_bundle_sync_policy_data_issue663_14.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LIVE_REAL="${FPM_TEST_LIVE_REAL:-$HOME/.claude}"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-policydata.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()   { if [ -e "$2" ]; then ok "$1"; else fail "$1 (없음: ${2#$SB/})"; fi; }
says()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (출력에 '$3' 없음)"; fi; }

for f in hooks/lib/fbot-diff-authority.py data/aoa/diff-review-authority.yml data/decision-authority.yml; do
  [ -f "$LIVE_REAL/$f" ] || { echo "SKIP: prj3 실물 없음 ($LIVE_REAL/$f)"; exit 0; }
done

R="$SB/repo"; H="$SB/home"; L="$H/.claude"
B="$R/plugins/fpm-core"
mkdir -p "$R/scripts" "$R/sh" "$R/services" "$B/services/hub" "$B/hooks/lib" "$B/data" \
         "$L/hooks/lib" "$L/data/aoa" "$L/commands"
cp "$REPO/scripts/fpm-bundle-sync.sh" "$R/scripts/"
cp "$REPO/sh/fbot-python.sh" "$R/sh/"
echo "# hub" > "$B/services/hub/server.py"
ln -s ../plugins/fpm-core/services/hub "$R/services/hub"

# 번들 기준선 — fbot-lead.py 구판(diff authority 의존 없음). lib·정책 파일은 아직 없다
echo "# old lead" > "$B/hooks/fbot-lead.py"
git -C "$R" init -q
git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m base

# 라이브(원본) — 신판 fbot-lead.py 는 lib 을 지연 적재한다(prj3 실물과 같은 형태: 경로 조각 + docstring 의 lib/ 표기)
cat > "$L/hooks/fbot-lead.py" <<'EOF'
import importlib.util, os
def _diff_authority():
    """diff 리뷰 authority 판정 lib(`lib/fbot-diff-authority.py`) — 한 번만 적재한다."""
    spec = importlib.util.spec_from_file_location(
        "fbot_diff_authority", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "fbot-diff-authority.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m
EOF
cp "$LIVE_REAL/hooks/lib/fbot-diff-authority.py" "$L/hooks/lib/"
cp "$LIVE_REAL/data/aoa/diff-review-authority.yml" "$L/data/aoa/"
cp "$LIVE_REAL/data/decision-authority.yml" "$L/data/"

echo "[test_bundle_sync_policy_data_issue663_14]"
echo "- 동기"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" 2>&1)"; rc=$?
check "동기 exit 0" "$rc" "0"
has   "lib 반입 — hooks/lib/fbot-diff-authority.py"            "$B/hooks/lib/fbot-diff-authority.py"
has   "정책 값 파일 반입 — data/aoa/diff-review-authority.yml" "$B/data/aoa/diff-review-authority.yml"
has   "H 분류 목록 반입 — data/decision-authority.yml"         "$B/data/decision-authority.yml"
check "정책 파일은 원본과 바이트 동일(복제·변형 없음)" \
      "$(cmp -s "$B/data/aoa/diff-review-authority.yml" "$L/data/aoa/diff-review-authority.yml" && echo same)" "same"

echo "- 번들 배치에서 동작 (PLACEMENT 런타임 축)"
# HOME 을 빈 디렉토리로 — ~/.claude 폴백으로 통과하는 거짓 green 차단. 정책 경로 env 오버라이드도 비운다
EMPTY="$SB/empty-home"; mkdir -p "$EMPTY"
probe="$(HOME="$EMPTY" FBOT_DIFF_AUTHORITY_POLICY= python3 -I - "$B/hooks/fbot-lead.py" <<'PYEOF' 2>&1
import importlib.util, os, sys
lead = sys.argv[1]
src = open(lead, encoding="utf-8").read()
ns = {"__file__": lead}
exec(compile(src, lead, "exec"), ns)
da = ns["_diff_authority"]()
pol = da.load_policy()
cats = da.h_categories()
print("LOADED", bool(pol), len(cats))
PYEOF
)"; prc=$?
check "번들 배치에서 lib 적재 + 정책·H 분류 해석 rc 0" "$prc" "0"
says  "정책 dict·H 분류 목록 비어 있지 않음" "$probe" "LOADED True"

echo "- 커밋 후 --check"
git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m sync
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "동기 직후 --check exit 0" "$rc" "0"
echo "- 원본 정책 파일이 바뀌면 표류로 센다"
echo "# changed" >> "$L/data/aoa/diff-review-authority.yml"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "정책 파일 표류 --check exit 1" "$rc" "1"
says  "표류 파일 이름 고지" "$out" "data/aoa/diff-review-authority.yml"

echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
