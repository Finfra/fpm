#!/usr/bin/env bash
# test_mirror_path_allow_issue759.sh — 공개 정책 하위 경로 허용(mirror_path_allow) 회귀 (Issue759)
#
# 배경: exclude 는 rsync --exclude 로만 전달되고 mirror_dir_allow(dir-gate)는 최상위 디렉토리 단위라
#   `_doc_base/` 를 통째로 빼면서 `_doc_base/howto/` 만 여는 방법이 없었다(prj6 howTo 통일 Q11).
#   `mirror_path_allow[]` = 제외된 디렉토리 안의 하위 경로만 여는 가산 키. 나머지 형제는 계속 제외된다.
# 검증: ① read_policy 의 EXCLUDES 로 rsync 한 결과 ② fpm-dir-gate.sh 의 rc — 둘 다 결정적(출력 파싱 없음).
# 실행: bash scripts/test_mirror_path_allow_issue759.sh   exit: 0=전부 PASS, 1=FAIL 있음
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
DIRGATE="$HERE/fpm-dir-gate.sh"
PASS=0; FAIL=0
ok()  { printf '  \033[32mPASS\033[0m %s\n' "$1"; PASS=$((PASS+1)); }
bad() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; FAIL=$((FAIL+1)); }
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT

mkpol() { # mkpol <file> <path_allow 줄들(없으면 생략)>
    local f="$1"; shift
    {
        printf 'exclude:\n  - .DS_Store\n  - _doc_base/\n  - _doc_arch/\n'
        printf 'personal_guard:\n  - "NOPE_NEVER"\n'
        printf 'mirror_dir_allow:\n  - data\n'
        if [ "$#" -gt 0 ]; then printf 'mirror_path_allow:\n'; for p in "$@"; do printf '  - %s\n' "$p"; done; fi
    } > "$f"
}
mksrc() { # mksrc <dir>
    local s="$1"
    mkdir -p "$s/_doc_base/howto/inst/img" "$s/_doc_base/howto/inst/other" "$s/_doc_base/analysis" "$s/_doc_base/_work" "$s/data" "$s/_doc_arch"
    echo png > "$s/_doc_base/howto/inst/img/a.png"; echo x > "$s/_doc_base/howto/.DS_Store"
    echo md > "$s/_doc_base/howto/README.md"
    echo s > "$s/_doc_base/secret.md"; echo y > "$s/_doc_base/analysis/y.md"; echo w > "$s/_doc_base/_work/w.png"
    echo d > "$s/data/x"; echo a > "$s/_doc_arch/a.md"
    echo o > "$s/_doc_base/howto/inst/other/o.md"
}
# mirror <policy> <src> <dst> — read_policy 의 EXCLUDES 로 실제 rsync (fpm-sync 와 같은 호출 형태)
mirror() {
    ( export FPM_POLICY="$1" FPM_SRC="$REPO"; . "$HERE/fpm-policy-lib.sh"; read_policy || exit 9
      mkdir -p "$3"; rsync -a "${EXCLUDES[@]}" "$2"/ "$3"/ )
}
has()  { [ -e "$1" ] && ok "$2" || bad "$2 (없음: $1)"; }
hasnt(){ [ ! -e "$1" ] && ok "$2" || bad "$2 (남아 있음: $1)"; }
rc_is(){ local exp="$1" label="$2"; shift 2; local rc=0; "$@" >/dev/null 2>&1 || rc=$?
         [ "$rc" -eq "$exp" ] && ok "$label (rc=$rc)" || bad "$label (기대 $exp, 실제 $rc)"; }

SRC="$WORK/src"; mksrc "$SRC"

echo "═══ Issue759 mirror_path_allow ═══"
echo "[A] 하위 경로 허용 — _doc_base/howto 만 열림"
P1="$WORK/p1.yml"; mkpol "$P1" _doc_base/howto; D1="$WORK/d1"; mirror "$P1" "$SRC" "$D1"
has   "$D1/_doc_base/howto/inst/img/a.png" "허용 경로 안 파일 반영"
has   "$D1/_doc_base/howto/README.md"      "허용 경로 직하 파일 반영"
hasnt "$D1/_doc_base/howto/.DS_Store"      "허용 경로 안에서도 일반 exclude(.DS_Store)는 적용"
hasnt "$D1/_doc_base/secret.md"            "형제 파일 계속 제외"
hasnt "$D1/_doc_base/analysis"             "형제 디렉토리 계속 제외"
hasnt "$D1/_doc_base/_work"                "형제 _work 계속 제외"
hasnt "$D1/_doc_arch"                      "다른 exclude 디렉토리 무영향"
has   "$D1/data/x"                         "일반 디렉토리 무영향"

echo "[B] 하위 호환 — mirror_path_allow 없으면 종전과 동일"
P0="$WORK/p0.yml"; mkpol "$P0"; D0="$WORK/d0"; mirror "$P0" "$SRC" "$D0"
hasnt "$D0/_doc_base" "path_allow 없으면 _doc_base 통째 제외"

echo "[C] 깊은 경로 — 허용 경로의 형제는 열리지 않는다"
P2="$WORK/p2.yml"; mkpol "$P2" _doc_base/howto/inst/img; D2="$WORK/d2"; mirror "$P2" "$SRC" "$D2"
has   "$D2/_doc_base/howto/inst/img/a.png" "3단 허용 경로 반영"
hasnt "$D2/_doc_base/howto/inst/other"     "3단 허용 시 허용 경로 형제 디렉토리 제외"
hasnt "$D2/_doc_base/howto/README.md"      "3단 허용 시 상위 직하 파일 제외"
hasnt "$D2/_doc_base/secret.md"            "3단 허용 시 최상위 형제 제외"
rc_is 0 "3단 허용: dir-gate 통과"           env FPM_POLICY="$P2" bash "$DIRGATE" "$D2"
P3="$WORK/p3.yml"; mkpol "$P3" _doc_base/howto/inst _doc_base/howto/extra; D3="$WORK/d3"; mirror "$P3" "$SRC" "$D3"
has   "$D3/_doc_base/howto/inst/other/o.md" "허용 경로 여러 개 — inst 하위 전부 반영"
hasnt "$D3/_doc_base/howto/README.md"       "허용 경로 여러 개 — howto 직하 파일은 제외"

echo "[D] dir-gate — 부분 허용 최상위 디렉토리"
rc_is 0 "허용 경로만 든 _doc_base 통과"         env FPM_POLICY="$P1" bash "$DIRGATE" "$D1"
rc_is 1 "path_allow 없이 _doc_base 존재 → 차단(종전 동작)" env FPM_POLICY="$P0" bash "$DIRGATE" "$D1"
LEAK="$WORK/leak"; cp -R "$D1" "$LEAK"; mkdir -p "$LEAK/_doc_base/analysis"; echo y > "$LEAK/_doc_base/analysis/y.md"
rc_is 1 "허용 밖 형제 디렉토리가 섞이면 차단"     env FPM_POLICY="$P1" bash "$DIRGATE" "$LEAK"
LEAKF="$WORK/leakf"; cp -R "$D1" "$LEAKF"; mkdir -p "$LEAKF/_doc_base"; echo s > "$LEAKF/_doc_base/secret.md"
rc_is 1 "허용 밖 형제 파일이 섞이면 차단"         env FPM_POLICY="$P1" bash "$DIRGATE" "$LEAKF"
rc_is 0 "path_allow 가 있어도 무관한 일반 트리 통과" env FPM_POLICY="$P1" bash "$DIRGATE" "$D0"

echo "[E] 실 정책 — 이관 후 상태(구 _howTo 허용 제거 · _doc_base 제외 유지 · howto 만 열림)"
RP="$REPO/data/publishable-policy.yml"
grep -qx '  - _howTo.*' "$RP" && bad "구 mirror_dir_allow _howTo 항목이 남아 있다(이관 커밋에서 제거돼야 한다)" || ok "구 mirror_dir_allow _howTo 항목 제거됨(_doc_base/howto 로 대체)"
grep -qx '  - _doc_base/howto' "$RP" && ok "mirror_path_allow _doc_base/howto 등재" || bad "mirror_path_allow _doc_base/howto 가 없다"
[ -d "$REPO/_howTo" ] && [ -n "$(ls -A "$REPO/_howTo" 2>/dev/null)" ] && bad "최상위 _howTo/ 에 내용이 남아 있다" || ok "최상위 _howTo/ 에 내용 없음"
grep -qx '  - _doc_base/ .*' "$RP" && ok "exclude _doc_base/ 유지" || bad "exclude _doc_base/ 가 사라졌다"
DR="$WORK/dr"; mirror "$RP" "$SRC" "$DR"
has   "$DR/_doc_base/howto/inst/img/a.png" "실 정책: _doc_base/howto 공개"
hasnt "$DR/_doc_base/secret.md"            "실 정책: _doc_base 직하 파일 비공개"
hasnt "$DR/_doc_base/analysis"             "실 정책: _doc_base 나머지 디렉토리 비공개"
hasnt "$DR/_doc_base/_work"                "실 정책: _doc_base/_work 비공개"
rc_is 0 "실 정책: dir-gate 통과(허용 경로만)"   env FPM_POLICY="$RP" bash "$DIRGATE" "$DR"
LR="$WORK/lr"; cp -R "$DR" "$LR"; mkdir -p "$LR/_doc_base/analysis"
rc_is 1 "실 정책: 내부 분석자료 혼입 시 dir-gate 차단" env FPM_POLICY="$RP" bash "$DIRGATE" "$LR"

echo
echo "결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
