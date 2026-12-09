#!/bin/bash
# test_bundle_only_decl_issue661.sh — Issue661 회귀 테스트 (tdd playlist #97 bundle-only-decl)
#
# 번들 전용(prj3 원본이 없는) commands·skills 가 scar-manifest.yml 에 **기계 판독 선언**으로 있고,
# sh/scar-hooks-check.sh 가 선언 ↔ 디스크 ↔ prj3 ↔ fpm-bundle-sync.sh 를 대조하는지 검증한다.
#   종전엔 hooks 만 `hooks_bundle_only[]` 가 있었고, commands·skills 의 번들 전용 5건은 prj3
#   `data/scar-ownership.yml` `known.fpm_core_only` 에만 손으로 적혀 있었다(목록 정본이 두 곳으로 갈림 — D12).
#   fpm-bundle-sync.sh 의 `sync_skill <번들명> <원본>` 매핑도 매니페스트와 무관한 하드코딩이라 갈릴 수 있었다.
#
# 격리: 임시 repo + 임시 HOME. 검사 대상 스크립트는 **실물을 복사**한다(재구현 검사 금지). 실 저장소 무접촉.
#   매니페스트 실물 선언 검증(①)만 실 repo 의 data/scar-manifest.yml 을 읽는다.
#
# 실행: bash scripts/test_bundle_only_decl_issue661.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-onlydecl.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
says()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (출력에 '$3' 없음)"; fi; }

echo "[test_bundle_only_decl_issue661]"

# ── ① 실 매니페스트 선언 ─────────────────────────────────────
echo "- 실 매니페스트 선언"
decl="$(python3 - "$REPO/data/scar-manifest.yml" <<'PY'
import sys, yaml
pl = yaml.safe_load(open(sys.argv[1], encoding='utf-8'))['payloads']['plugin']
print('C=' + ','.join(sorted(pl.get('commands_bundle_only') or [])))
print('S=' + ','.join(sorted((pl.get('skills_bundle_only') or {}).keys())))
print('H=' + ','.join(sorted(pl.get('hooks_bundle_only') or [])))
PY
)"
check "commands_bundle_only = fpm-cdf, fpm-hub-server" "$(printf '%s\n' "$decl" | sed -n 's/^C=//p')" "fpm-cdf,fpm-hub-server"
check "skills_bundle_only = fpm-cdf, fpm-issue-map, fpm-pm" "$(printf '%s\n' "$decl" | sed -n 's/^S=//p')" "fpm-cdf,fpm-issue-map,fpm-pm"
check "hooks_bundle_only 불변" "$(printf '%s\n' "$decl" | sed -n 's/^H=//p')" "fpm-browser-open.sh,hooks.json"
rc=0; bash "$REPO/sh/gen-install-manifest.sh" --check >/dev/null 2>&1 || rc=$?
check "파생물 install_manifest.sh 와 불일치 없음(--check rc 0)" "$rc" "0"

# ── ② 검사기 동작 (샌드박스) ─────────────────────────────────
R="$SB/repo"; H="$SB/home"; L="$H/.claude"; B="$R/plugins/fpm-core"
mkdir -p "$R/sh" "$R/data" "$R/scripts" "$B/hooks" "$B/commands" "$B/skills/fpm-pm" "$B/skills/fpm-pm-do" \
         "$R/.claude/skills/pm" "$L/hooks" "$L/commands" "$L/skills/fpm-pm-do"
cp "$REPO/sh/scar-hooks-check.sh" "$R/sh/"
echo "h" > "$B/hooks/a.sh"; echo "h" > "$L/hooks/a.sh"
echo "# same"  > "$B/commands/shared.md"; echo "# same" > "$L/commands/shared.md"
echo "# local" > "$B/commands/own.md"
echo "# pm"    > "$B/skills/fpm-pm/SKILL.md"; echo "# pm" > "$R/.claude/skills/pm/SKILL.md"
echo "# do"    > "$B/skills/fpm-pm-do/SKILL.md"; echo "# do" > "$L/skills/fpm-pm-do/SKILL.md"
cat > "$R/scripts/fpm-bundle-sync.sh" <<'EOF'
sync_skill fpm-pm-do "$GLOBAL/skills/fpm-pm-do"
sync_skill fpm-pm    "$REPO/.claude/skills/pm"
EOF
mk_yml() {  # $1=commands_bundle_only 블록 $2=skills_bundle_only 블록
  cat > "$R/data/scar-manifest.yml" <<EOF
payloads:
  plugin:
    enabled: true
    src_rel_repo: plugins/fpm-core
    scar:
      commands:
        - shared
        - own
      skills:
        - fpm-pm
        - fpm-pm-do
      hooks:
        - a.sh
        - hooks.json-x
    hooks_origin_rel_home: ".claude/hooks"
    hooks_bundle_only:
$1
$2
  flat_file:
    enabled: true
EOF
}
run() { HOME="$H" bash "$R/sh/scar-hooks-check.sh" --quiet 2>&1; }
GOOD_C='    commands_bundle_only:
      - own'
GOOD_S='    skills_bundle_only:
      fpm-pm: "repo:.claude/skills/pm"'

echo "- 정상 선언"
mk_yml "      - hooks.json-x" "$GOOD_C
$GOOD_S"
echo "x" > "$B/hooks/hooks.json-x"
out="$(run)"; rc=$?
check "정상: rc 0" "$rc" "0"

echo "- 번들 전용인데 미선언(commands)"
mk_yml "      - hooks.json-x" "    commands_bundle_only: []
$GOOD_S"
out="$(run)"; rc=$?
check "미선언 command: rc 1" "$rc" "1"
says  "미선언 command 지목" "$out" "own"

echo "- 번들 전용 선언인데 prj3 원본이 있다(commands)"
mk_yml "      - hooks.json-x" "    commands_bundle_only:
      - own
      - shared
$GOOD_S"
out="$(run)"; rc=$?
check "원본 있는 command 선언: rc 1" "$rc" "1"
says  "원본 있는 command 지목" "$out" "shared"

echo "- 선언했으나 번들에 없음(commands)"
mk_yml "      - hooks.json-x" "    commands_bundle_only:
      - own
      - ghost
$GOOD_S"
out="$(run)"; rc=$?
check "번들 부재 command 선언: rc 1" "$rc" "1"
says  "번들 부재 command 지목" "$out" "ghost"

echo "- 번들 전용 skill 미선언"
mk_yml "      - hooks.json-x" "$GOOD_C
    skills_bundle_only: {}"
out="$(run)"; rc=$?
check "미선언 skill: rc 1" "$rc" "1"
says  "미선언 skill 지목" "$out" "fpm-pm"

echo "- skill 원본 매핑이 fpm-bundle-sync.sh 하드코딩과 갈림"
mk_yml "      - hooks.json-x" "$GOOD_C
    skills_bundle_only:
      fpm-pm: \"repo:.claude/skills/other\""
mkdir -p "$R/.claude/skills/other"
out="$(run)"; rc=$?
check "매핑 불일치: rc 1" "$rc" "1"
says  "매핑 불일치 지목" "$out" "sync_skill"

echo "- 선언했으나 원본 디렉토리 없음(repo:)"
mk_yml "      - hooks.json-x" "$GOOD_C
    skills_bundle_only:
      fpm-pm: \"repo:.claude/skills/pm\""
rm -rf "$R/.claude/skills/pm"
out="$(run)"; rc=$?
check "원본 부재: rc 1" "$rc" "1"
says  "원본 부재 지목" "$out" ".claude/skills/pm"

echo
echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
