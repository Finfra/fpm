#!/bin/bash
# test_version_consistency_issue687.sh — Issue687 회귀 테스트 (VERSION 3종 정합)
#
# 왜: 0.8.4 라인 개시 커밋(c46561f7)이 VERSION 만 올렸고, 커밋 가드 3종(release-line·version-guard·lockstep)은
#   3종(VERSION·plugin.json·marketplace.json)이 같은지를 보지 않아 통과시켰다. deploy tdd 에서야 드러났다.
#
#   A1 승인 유효 · VERSION 만 staged → check-commit 거부 · 안내에 fpm-version.sh set
#   A2 fpm-version.sh set 으로 3종 함께 → 통과
#   A3 워크트리 json 은 고쳤지만 인덱스엔 VERSION 만 → 거부 (판정은 인덱스 기준)
#   A4 HEAD 에 이미 불일치 · 버전 파일의 다른 필드만 staged → 거부 (버전 파일을 건드리는 커밋은 정합 필수)
#   A5 버전 파일 무관 커밋 → 통과 (싼 경로)
#   A6 fpm-version.sh check — 일치 rc0 · 불일치 rc1 + 파일별 값
#   A7 jq 없음 → python3 로 3종 기록 · 다른 필드 보존
#   A8 jq·python3 둘 다 없음 → 중단 · 어떤 파일도 바뀌지 않음 (fail-loud)
#   A9 형식 아닌 버전 → 거부 · 무변경
#   A10 marketplace.json 없는 저장소(2종) → 있는 파일끼리 판정
#   A11 배선(정적): fpm-sync write_version_files 가 fpm-version.sh set 을 부르고 jq 를 직접 쓰지 않는다
#   A12 deploy tdd version-consistency 가 fpm-version.sh check 를 쓴다 (판정 단일 지점)
#
# 격리: HOME·git 전역 설정 격리, 승인 기록은 임시 HOME 에 심는다.
# 실행: bash scripts/test_version_consistency_issue687.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
GUARD="$REPO/scripts/version-guard.sh"
FV="$REPO/scripts/fpm-version.sh"
SYNC="$REPO/scripts/fpm-sync.sh"
DEPLOY_YML="$REPO/tdd/cases/deploy.yml"
SB="$(mktemp -d "${TMPDIR:-/tmp}/version-consistency.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }

echo "[test_version_consistency_issue687]"
export GIT_CONFIG_GLOBAL=/dev/null
export HOME="$SB/home"; mkdir -p "$HOME"
unset CLAUDECODE FPM_VERSION_JQ FPM_VERSION_PY
STORE="$HOME/.local/state/fpm/version-approvals"
NOW="$(date +%s)"
seed() { mkdir -p "$STORE"; printf 'group=fpm\nversion=%s\napproved_at=%s\nexpires_at=%s\nhost=t\nuser=t\ntty=t\nreason=t\n' "$1" "$NOW" $((NOW + 3600)) > "$STORE/fpm-$1.rec"; }

# sedi — GNU/BSD sed 공용 제자리 편집(`sed -i ''` 는 BSD 전용 · Issue776 fg1)
sedi() { local f="${*: -1}"; sed -i.bak "${@:1:$#-1}" "$f" && rm -f "$f.bak"; }
G() { git -C "$1" -c user.name=t -c user.email=t@t "${@:2}"; }
PLG=plugins/fpm-core/.claude-plugin/plugin.json
MKT=.claude-plugin/marketplace.json
newrepo() {   # newrepo <dir> <ver> [nomkt]
    mkdir -p "$1/plugins/fpm-core/.claude-plugin" "$1/.claude-plugin"
    echo "$2" > "$1/VERSION"
    printf '{\n  "name": "fpm-core",\n  "version": "%s",\n  "description": "한글 설명"\n}\n' "$2" > "$1/$PLG"
    if [ "${3:-}" != nomkt ]; then
        printf '{\n  "name": "fpm",\n  "metadata": {\n    "description": "d",\n    "version": "%s"\n  },\n  "plugins": [\n    {\n      "name": "fpm-core",\n      "source": "./plugins/fpm-core",\n      "version": "%s"\n    }\n  ]\n}\n' "$2" "$2" > "$1/$MKT"
    fi
    echo a > "$1/a.txt"
    git -C "$1" init -q -b main && G "$1" add -A && G "$1" commit -q --no-verify -m c0
}
cc() { ( cd "$1" && bash "$GUARD" check-commit >/dev/null 2>"$SB/err" ); echo $?; }
fv() { bash "$FV" "$@" >"$SB/out" 2>&1; echo $?; }
jget() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2"; }

[ -f "$GUARD" ] || { fail "version-guard 없음"; echo "결과: PASS=$PASS FAIL=$FAIL"; exit 1; }
[ -f "$FV" ] || fail "fpm-version.sh 없음: $FV"

# ── A1 ──
R="$SB/a1"; newrepo "$R" 0.1.0; seed 0.1.1
echo 0.1.1 > "$R/VERSION"; git -C "$R" add VERSION
check "A1 승인 유효 · VERSION 만 0.1.1 staged → 거부" "$(cc "$R")" "1"
grep -q "fpm-version.sh set" "$SB/err" && ok "A1 안내에 fpm-version.sh set" || fail "A1 안내 문구 없음: $(cat "$SB/err")"
grep -q "plugin.json" "$SB/err" && ok "A1 안내에 불일치 파일(plugin.json)" || fail "A1 파일별 값 없음"

# ── A2 ──
check "A2 fpm-version.sh set 0.1.1 → rc0" "$(fv set 0.1.1 --root "$R")" "0"
git -C "$R" add -A
check "A2 3종 함께 staged → 통과" "$(cc "$R")" "0"
check "A2 plugin.json = 0.1.1" "$(jget "$R/$PLG" 'd["version"]')" "0.1.1"
check "A2 marketplace metadata = 0.1.1" "$(jget "$R/$MKT" 'd["metadata"]["version"]')" "0.1.1"
check "A2 marketplace fpm-core = 0.1.1" "$(jget "$R/$MKT" '[p["version"] for p in d["plugins"] if p["name"]=="fpm-core"][0]')" "0.1.1"

# ── A3 ──
R="$SB/a3"; newrepo "$R" 0.1.0
bash "$FV" set 0.1.1 --root "$R" >/dev/null 2>&1
git -C "$R" add VERSION
check "A3 워크트리 3종 일치 · 인덱스엔 VERSION 만 → 거부" "$(cc "$R")" "1"

# ── A4 ──
R="$SB/a4"; newrepo "$R" 0.1.0
echo 0.1.1 > "$R/VERSION"; G "$R" commit -q --no-verify -am drift
sedi 's/"한글 설명"/"설명 변경"/' "$R/$PLG"; git -C "$R" add "$PLG"
check "A4 HEAD 불일치 · plugin.json 설명만 staged → 거부" "$(cc "$R")" "1"

# ── A5 ──
echo b > "$R/a.txt"; git -C "$R" reset -q; git -C "$R" add a.txt
check "A5 버전 파일 무관 커밋 → 통과(불일치가 남아 있어도)" "$(cc "$R")" "0"

# ── A6 ──
check "A6 check · 불일치 → rc1" "$(fv check --root "$R")" "1"
grep -q "0.1.0" "$SB/out" && grep -q "0.1.1" "$SB/out" && ok "A6 파일별 값 출력" || fail "A6 출력: $(cat "$SB/out")"
R6="$SB/a6"; newrepo "$R6" 0.2.0
check "A6 check · 일치 → rc0" "$(fv check --root "$R6")" "0"

# ── A7 ──
R="$SB/a7"; newrepo "$R" 0.1.0
check "A7 jq 없음 → python3 로 기록 rc0" "$(FPM_VERSION_JQ=/nonexistent/jq fv set 0.3.0 --root "$R")" "0"
check "A7 plugin.json = 0.3.0" "$(jget "$R/$PLG" 'd["version"]')" "0.3.0"
check "A7 marketplace fpm-core = 0.3.0" "$(jget "$R/$MKT" 'd["plugins"][0]["version"]')" "0.3.0"
check "A7 다른 필드 보존(한글)" "$(jget "$R/$PLG" 'd["description"]')" "한글 설명"
grep -q '"한글 설명"' "$R/$PLG" && ok "A7 비ASCII 이스케이프 없음" || fail "A7 \\u 이스케이프됨"

# ── A8 ──
R="$SB/a8"; newrepo "$R" 0.1.0
before="$(cat "$R/VERSION" "$R/$PLG" "$R/$MKT" | cksum)"
rc="$(FPM_VERSION_JQ=/nonexistent/jq FPM_VERSION_PY=/nonexistent/python3 fv set 0.4.0 --root "$R")"
[ "$rc" != 0 ] && ok "A8 jq·python3 없음 → 중단(rc=$rc)" || fail "A8 rc0 으로 통과"
check "A8 어떤 파일도 바뀌지 않음" "$(cat "$R/VERSION" "$R/$PLG" "$R/$MKT" | cksum)" "$before"

# ── A9 ──
rc="$(fv set 0.8 --root "$R")"
[ "$rc" != 0 ] && ok "A9 형식 아닌 버전 거부(rc=$rc)" || fail "A9 0.8 을 받아들임"
check "A9 무변경" "$(cat "$R/VERSION" "$R/$PLG" "$R/$MKT" | cksum)" "$before"

# ── A10 ──
R="$SB/a10"; newrepo "$R" 0.1.0 nomkt; seed 0.5.0
check "A10 marketplace 없음 · set → rc0" "$(fv set 0.5.0 --root "$R")" "0"
[ ! -e "$R/$MKT" ] && ok "A10 없는 파일을 만들지 않음" || fail "A10 marketplace.json 생성됨"
git -C "$R" add -A
check "A10 2종 일치 → 통과" "$(cc "$R")" "0"

# ── A11 배선(정적) ──
body="$(awk '/^write_version_files\(\) \{/{p=1} p{print} p&&/^}/{exit}' "$SYNC")"
case "$body" in *"fpm-version.sh"*set*) ok "A11 write_version_files → fpm-version.sh set" ;; *) fail "A11 fpm-version.sh 호출 없음" ;; esac
case "$body" in *jq*) fail "A11 write_version_files 가 아직 jq 를 직접 씀" ;; *) ok "A11 jq 직접 사용 없음" ;; esac

# ── A12 deploy tdd 판정 단일 지점 ──
blk="$(awk '/- id: version-consistency/{p=1;next} p&&/- id: /{exit} p{print}' "$DEPLOY_YML")"
case "$blk" in *"fpm-version.sh"*check*) ok "A12 deploy version-consistency → fpm-version.sh check" ;; *) fail "A12 deploy 케이스가 자체 비교" ;; esac

echo "결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
