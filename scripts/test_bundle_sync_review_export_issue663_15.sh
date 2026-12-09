#!/bin/bash
# test_bundle_sync_review_export_issue663_15.sh — Issue663_15 회귀 테스트
#
# 번들 훅 fbot-lead.py 가 isolation collect 시 지연 적재하는 lib(`lib/fbot-review-export.py`, prj3#Issue1191 ②)는
#   · 분류 값 `data/aoa/diff-review-classify.yml` 을 lib 옆(`<번들>/hooks/lib/../../data`)에서 읽고
#   · prj1 계약 모듈 `fbot_review` 를 import 한다(없으면 fail-loud).
# 번들 배치에서 둘 다 해석돼야 한다 — Issue663_14 와 같은 축(PLACEMENT 런타임).
#
# 격리: 임시 git repo + 임시 HOME. lib·값 파일은 **prj3 실물을 복사**한다(재구현은 회귀를 못 잡는다).
#
# 실행: bash scripts/test_bundle_sync_review_export_issue663_15.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LIVE_REAL="${FPM_TEST_LIVE_REAL:-$HOME/.claude}"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-reviewexport.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()   { if [ -e "$2" ]; then ok "$1"; else fail "$1 (없음: ${2#$SB/})"; fi; }
says()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (출력에 '$3' 없음)"; fi; }

for f in hooks/lib/fbot-review-export.py data/aoa/diff-review-classify.yml; do
  [ -f "$LIVE_REAL/$f" ] || { echo "SKIP: prj3 실물 없음 ($LIVE_REAL/$f)"; exit 0; }
done

R="$SB/repo"; H="$SB/home"; L="$H/.claude"
B="$R/plugins/fpm-core"
mkdir -p "$R/scripts" "$R/sh" "$R/services" "$B/services/hub" "$B/hooks/lib" "$B/data" \
         "$L/hooks/lib" "$L/data/aoa" "$L/commands"
cp "$REPO/scripts/fpm-bundle-sync.sh" "$R/scripts/"
cp "$REPO/sh/fbot-python.sh" "$R/sh/"
cp "$REPO/plugins/fpm-core/services/hub/fbot_review.py" "$B/services/hub/"
echo "# hub" > "$B/services/hub/server.py"
ln -s ../plugins/fpm-core/services/hub "$R/services/hub"

# 번들 기준선 — 구판 lead·lib (분류 값 파일 없음)
echo "# old lead" > "$B/hooks/fbot-lead.py"
echo "# old export" > "$B/hooks/lib/fbot-review-export.py"
git -C "$R" init -q
git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m base

# 라이브(원본) — prj3 실물
echo "# new lead" > "$L/hooks/fbot-lead.py"
cp "$LIVE_REAL/hooks/lib/fbot-review-export.py" "$L/hooks/lib/"
cp "$LIVE_REAL/data/aoa/diff-review-classify.yml" "$L/data/aoa/"

echo "[test_bundle_sync_review_export_issue663_15]"
echo "- 동기"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" 2>&1)"; rc=$?
has   "lib 반입 — hooks/lib/fbot-review-export.py"             "$B/hooks/lib/fbot-review-export.py"
has   "분류 값 파일 반입 — data/aoa/diff-review-classify.yml"  "$B/data/aoa/diff-review-classify.yml"
check "분류 값 파일은 원본과 바이트 동일(복제·변형 없음)" \
      "$(cmp -s "$B/data/aoa/diff-review-classify.yml" "$L/data/aoa/diff-review-classify.yml" && echo same)" "same"

echo "- 번들 배치에서 동작 (PLACEMENT 런타임 축)"
EMPTY="$SB/empty-home"; mkdir -p "$EMPTY"
probe_lib() {  # $1=lib 경로 — HOME·env 오버라이드를 비운 번들 배치에서 분류 해석 + 계약 모듈 적재
  HOME="$EMPTY" FBOT_DIFF_CLASSIFY_POLICY= FBOT_REVIEW_CONTRACT= python3 -I - "$1" <<'PYEOF' 2>&1
import importlib.util, sys
sp = importlib.util.spec_from_file_location("fbot_review_export", sys.argv[1])
m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
print("CLASSIFY", m.classify("Issue.md")["kind"])
m.contract()
print("CONTRACT OK")
PYEOF
}
probe="$(probe_lib "$B/hooks/lib/fbot-review-export.py")"; prc=$?
says  "분류 값 해석 — Issue.md 는 ledger" "$probe" "CLASSIFY ledger"

# 계약 모듈 경로가 홈 절대(`~/_git/___pm/…`)뿐이면 번들 배치(HOME 비움)에서 닿지 않는다 — 원본(prj3) 후보 탐색 수정 전의 실상.
# 그 상태를 «통과»로 두지 않는다: 적재 실패면 --check 가 PLACEMENT(런타임) 로 rc 1 이어야 한다(출고 차단)
git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m sync
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
if [ "$prc" -ne 0 ]; then
  echo "  (원본 lib 은 계약 모듈을 홈 절대로만 찾는다 — prj3 후보 탐색 수정 대기 상태)"
  check "배치 불성립이면 --check exit 1(출고 차단)" "$rc" "1"
  says  "PLACEMENT(런타임) 고지" "$out" "PLACEMENT(런타임) plugins/fpm-core/hooks/lib/fbot-review-export.py"
else
  check "배치 성립이면 --check exit 0" "$rc" "0"
fi

echo "- 원본이 번들 상대 후보 탐색을 갖추면 게이트가 면제하고 적재가 성립한다 (prj3 수정 시뮬레이션)"
# 실물 lib 의 CONTRACT_PATH 정의 앞에 `<lib>/../../services/hub/fbot_review.py` 후보를 얹은 사본 — 판정 로직은 건드리지 않는다
python3 - "$L/hooks/lib/fbot-review-export.py" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
old = 'CONTRACT_PATH = os.environ.get("FBOT_REVIEW_CONTRACT") or os.path.expanduser('
assert old in s, "CONTRACT_PATH 정의가 바뀌었다 — 시뮬레이션 갱신 필요"
new = ('_BUNDLED = os.path.join(os.path.dirname(os.path.dirname(_HERE)), "services", "hub", "fbot_review.py")\n'
       'CONTRACT_PATH = os.environ.get("FBOT_REVIEW_CONTRACT") or (_BUNDLED if os.path.exists(_BUNDLED) else os.path.expanduser(')
s = s.replace(old, new, 1)
s = s.replace('"~/_git/___pm/plugins/fpm-core/services/hub/fbot_review.py")', '"~/_git/___pm/plugins/fpm-core/services/hub/fbot_review.py"))', 1)
open(p, "w", encoding="utf-8").write(s)
PYEOF
HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" >/dev/null 2>&1
git -C "$R" add -A
git -C "$R" -c user.name=t -c user.email=t@t commit -q -m sync2
probe="$(probe_lib "$B/hooks/lib/fbot-review-export.py")"; prc=$?
check "후보 탐색 판: 번들 배치에서 계약 모듈 적재 rc 0 (HOME·env 비움)" "$prc" "0"
says  "후보 탐색 판: 계약 모듈 적재 확인" "$probe" "CONTRACT OK"
out="$(HOME="$H" bash "$R/scripts/fpm-bundle-sync.sh" --check 2>&1)"; rc=$?
check "후보 탐색 판: --check exit 0 (PLACEMENT 면제)" "$rc" "0"

echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
