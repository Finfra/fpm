#!/usr/bin/env bash
# test_tdd_registry_issue663.sh — TDD 등재 정합 검사기 회귀 (Issue663_9 · plan P6)
#
# 검사 대상: scripts/tdd-registry-check.sh (실물 복사 — 재구현을 검사하면 회귀를 못 잡는다)
#   격리: 매 케이스 임시 git repo(최소 playlist·cases·release-check·테스트 파일). 실 저장소는 마지막 1케이스만 읽기 전용으로 판정
#
# 실행: bash scripts/test_tdd_registry_issue663.sh   (rc 0 = 전부 PASS)
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CK="$REPO/scripts/tdd-registry-check.sh"
T="$(mktemp -d "${TMPDIR:-/tmp}/reg663.XXXXXX")"
trap 'rm -rf "$T"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; [ -n "${2:-}" ] && printf '%s\n' "$2" | sed 's/^/       | /'; }

# 기준 sandbox — 전부 등재·경로 실재·수치 일치
mk() { # <이름> → R
    R="$T/$1"; local H="$R/plugins/fpm-core/services/hub"
    mkdir -p "$R/scripts" "$R/tdd/cases" "$R/sh" "$H"
    cp "$CK" "$R/scripts/"
    printf 'cases:\n  - id: a\n  - id: b\n' > "$R/tdd/cases/core.yml"
    printf 'for t in "$REPO"/services/hub/test_*.py; do python3 "$t"; done\n' > "$R/sh/release-check.sh"
    echo 'echo ok' > "$R/scripts/test_one.sh"
    echo "const B = process.env.FPM_HUB_BASE;" > "$H/test_net_issue1.js"
    echo "const vm = require('vm');" > "$H/test_vm_issue2.js"
    echo "print(1)" > "$H/test_unit_issue3.py"
    cat > "$R/tdd/playlist.md" <<'EOF'
| #   | id     | 목표                | 근거 | 실행                                                                 | 상태 |
| :-- | :----- | :------------------ | :--- | :------------------------------------------------------------------- | :--- |
| 1   | `core` | 공통 케이스 2건이 PASS | x    | `bash tdd/run-tdd.sh --only core` — `bash ~/_git/___pm/tdd/run-tdd.sh` | ✅   |
| 2   | `one`  | 하나                | x    | `bash scripts/test_one.sh`                                           | ✅   |
| 3   | `net`  | 네트워크            | x    | `node plugins/fpm-core/services/hub/test_net_issue1.js` (hub 기동 필요) | ✅   |
| 4   | `vm`   | vm                  | x    | `node plugins/fpm-core/services/hub/test_vm_issue2.js`               | ✅   |
EOF
    : > "$R/tdd/run-tdd.sh"
    git -C "$R" init -q && git -C "$R" add -A && git -C "$R" -c user.name=t -c user.email=t@t commit -q -m base
}
run() { OUT="$(bash "$R/scripts/tdd-registry-check.sh" "$R" 2>&1)"; RC=$?; }
expect() { # <라벨> <기대 rc> [포함 문자열...]
    local label="$1" want="$2" s miss=""; shift 2
    for s in "$@"; do printf '%s' "$OUT" | grep -qF -- "$s" || miss+=" «${s}»"; done
    if [ "$RC" = "$want" ] && [ -z "$miss" ]; then ok "$label"
    else bad "$label (rc=$RC 기대 $want${miss:+ · 누락${miss}})" "$OUT"; fi
}
track() { git -C "$R" add -A && git -C "$R" -c user.name=t -c user.email=t@t commit -q -m c; }

echo "[test_tdd_registry_issue663]"
[ -f "$CK" ] || { bad "0 scripts/tdd-registry-check.sh 존재"; echo; echo "결과: PASS $PASS / FAIL $FAIL"; exit 1; }

mk base; run
expect "1 전부 등재·실재·수치 일치 → rc 0" 0 "판정 완료 위반 0"

mk unreg; echo 'echo' > "$R/scripts/test_new.sh"; track; run
expect "2 미등재 scripts 테스트 → rc 1 · UNREG 경로" 1 "UNREG scripts/test_new.sh"

mk untracked; echo 'echo' > "$R/scripts/test_wip.sh"; run
expect "3 미추적(작업 중) 테스트는 세지 않는다 → rc 0" 0

mk hubjs; echo "x" > "$R/plugins/fpm-core/services/hub/test_new_issue9.js"; track; run
expect "4 미등재 hub JS → rc 1" 1 "UNREG plugins/fpm-core/services/hub/test_new_issue9.js"

mk stage1; sed -i.bak 's/test_\*\.py/test_x.py/' "$R/sh/release-check.sh"; rm -f "$R/sh/release-check.sh.bak"; track; run
expect "5 release-check 스테이지 1 glob 이 없으면 hub test_*.py 도 등재 필요 → rc 1" 1 "UNREG plugins/fpm-core/services/hub/test_unit_issue3.py"

mk missing; printf '| 5   | `gone` | 없음 | x | `bash scripts/test_gone.sh` | ✅ |\n' >> "$R/tdd/playlist.md"; track; run
expect "6 실행 열 경로 부재 → rc 1 · MISSING" 1 "MISSING scripts/test_gone.sh"
absent_tilde="$(printf '%s' "$OUT" | grep -c 'MISSING ~' || true)"
[ "$absent_tilde" = 0 ] && ok "6 ~ 경로(타 repo 표기)는 실재 검사 대상 아님" || bad "6 ~ 경로 오검출" "$OUT"

mk count; printf '  - id: c\n' >> "$R/tdd/cases/core.yml"; track; run
expect "7 «케이스 N건» 과 cases yml 개수 불일치 → rc 1 · COUNT" 1 "COUNT core 표기 2 · 실제 3"

mk port; echo "const U = 'http://127.0.0.1:9876/mq';" >> "$R/plugins/fpm-core/services/hub/test_vm_issue2.js"; track; run
expect "8 hub JS 에 운영 포트 :9876 → rc 1 · HUB9876" 1 "HUB9876 plugins/fpm-core/services/hub/test_vm_issue2.js"

mk mark; sed -i.bak 's/ (hub 기동 필요)//' "$R/tdd/playlist.md"; rm -f "$R/tdd/playlist.md.bak"; track; run
expect "9 FPM_HUB_BASE 를 쓰는 JS 행에 «hub 기동 필요» 없음 → rc 1 · HUBMARK" 1 "HUBMARK plugins/fpm-core/services/hub/test_net_issue1.js"

mk alias; sed -i.bak 's#plugins/fpm-core/services/hub/test_vm_issue2.js#services/hub/test_vm_issue2.js#' "$R/tdd/playlist.md"
rm -f "$R/tdd/playlist.md.bak"; mkdir -p "$R/services"; ln -s ../plugins/fpm-core/services/hub "$R/services/hub"; track; run
expect "10 services/hub 별칭 표기도 등재로 인정 → rc 0" 0

R="$REPO"; run
expect "11 실 저장소 등재 정합 → rc 0" 0 "판정 완료 위반 0"

echo
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" = 0 ]
