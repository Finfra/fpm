#!/usr/bin/env bash
# tdd-registry-check.sh — TDD 등재 정합 검사기 (Issue663_9 · plan P6)
#
# 왜: 재생목록(tdd/playlist.md)이 실제 테스트와 갈라져도 아무도 몰랐다 — 미등재 테스트 3종·hub JS 2종이
#   어떤 러너에서도 돌지 않았고, «케이스 24건» 표기는 실제 32건과 어긋났으며, HTTP JS 9종은 운영 hub(9876)를
#   기본값으로 두드렸다(격리 위반). 표기와 실물을 사람이 맞추면 다시 갈라진다 — 이 스크립트가 red 로 잡는다.
#
# 판정 (추적 파일 기준 — 작업 중인 미추적 파일은 세지 않는다):
#   UNREG   scripts/test_* · tdd/cases/test_*.py · hub test_*.js 가 playlist·release.md·cases/*.yml·sh/release-check.sh 어디에도 없다
#           (hub test_*.py 는 sh/release-check.sh 스테이지 1 이 glob 으로 전수 돌면 등재로 본다)
#   MISSING playlist 실행 열 백틱 명령의 repo 상대 경로(*.sh·*.py·*.js)가 없다 (~·/·$ 시작은 타 repo·변수라 제외)
#   COUNT   목표 열 «케이스 N건» 과 같은 행 `run-tdd.sh --only <x>` 의 tdd/cases/<x>.yml 케이스 수가 다르다
#   HUB9876 hub test_*.js 에 운영 포트 `:9876` 이 있다 (격리 하네스는 FPM_HUB_BASE 로 임시 포트를 준다)
#   HUBMARK FPM_HUB_BASE 를 쓰는 hub JS 의 playlist 행에 «hub 기동 필요» 가 없다 (러너가 격리 hub 를 안 띄운다)
#
# 사용: bash scripts/tdd-registry-check.sh [<repo>]
# rc: 0 위반 없음 · 1 위반 · 2 판정 불가(repo·playlist 없음)
set -uo pipefail   # 파이프 앞단 printf 는 쓰지 않는다 — grep -q 조기 종료가 SIGPIPE 로 rc 141 을 낸다

R="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
PL="$R/tdd/playlist.md"
[ -f "$PL" ] || { echo "🚨 [tdd-registry] $PL 없음 — 판정 불가"; exit 2; }
git -C "$R" rev-parse --git-dir >/dev/null 2>&1 || { echo "🚨 [tdd-registry] $R 가 git 저장소가 아니다 — 판정 불가"; exit 2; }

N=0
v() { N=$((N + 1)); echo "❌ [tdd-registry] $*"; }

CORPUS="$(cat "$PL" "$R/tdd/release.md" "$R"/tdd/cases/*.yml "$R/sh/release-check.sh" 2>/dev/null)"   # release-check 스테이지 2 이후는 명시 경로로 부른다
HUB=plugins/fpm-core/services/hub
STAGE1=0
grep -qF 'services/hub/test_*.py' "$R/sh/release-check.sh" 2>/dev/null && STAGE1=1

# playlist 데이터 행 (셀 안 `\|` 는 구분자가 아니다)
ROWS="$(grep -E '^\| *[0-9]+ *\|' "$PL" | sed 's/\\|/¦/g')"

# ── UNREG ──
while IFS= read -r f; do
    [ -n "$f" ] || continue
    case "$f" in
        "$HUB"/test_*.py) [ "$STAGE1" = 1 ] && continue ;;
    esac
    case "$f" in
        "$HUB"/*) key="services/hub/${f##*/}" ;;
        *)        key="$f" ;;
    esac
    grep -qF -- "$key" <<< "$CORPUS" || v "UNREG $f — 재생목록(tdd/playlist.md) 행이 없다 · 어떤 러너도 돌지 않는다"
done <<< "$(git -C "$R" ls-files -- 'scripts/test_*' 'tdd/cases/test_*.py' "$HUB/test_*.js" "$HUB/test_*.py")"

# ── MISSING · COUNT ──
while IFS= read -r row; do
    [ -n "$row" ] || continue
    goal="$(printf '%s' "$row" | awk -F'|' '{print $4}')"
    exe="$(printf '%s' "$row" | awk -F'|' '{print $6}')"
    for tok in $(printf '%s' "$exe" | grep -oE '`[^`]+`' | tr -d '`' | tr -s ' \t' '\n' | tr -d '"'"'"); do
        case "$tok" in '~'*|/*|'$'*|*'$'*) continue ;; esac
        printf '%s' "$tok" | grep -qE '^[A-Za-z0-9_.][A-Za-z0-9_./-]*/[A-Za-z0-9_.-]+\.(sh|py|js)$' || continue
        [ -e "$R/$tok" ] || v "MISSING $tok — 실행 열 경로가 없다 ($(printf '%s' "$row" | awk -F'|' '{gsub(/ /,"",$3); print $3}'))"
    done
    n="$(printf '%s' "$goal" | grep -oE '케이스 [0-9]+건' | head -1 | grep -oE '[0-9]+')"
    only="$(printf '%s' "$exe" | grep -oE 'run-tdd\.sh --only [a-z0-9_-]+' | head -1 | awk '{print $3}')"
    if [ -n "$n" ] && [ -n "$only" ] && [ -f "$R/tdd/cases/$only.yml" ]; then
        real="$(grep -cE '^  - id:' "$R/tdd/cases/$only.yml")"
        [ "$n" = "$real" ] || v "COUNT $only 표기 $n · 실제 $real — 목표 열 «케이스 N건» 을 tdd/cases/$only.yml 에 맞춘다"
    fi
done <<< "$ROWS"

# ── HUB9876 · HUBMARK ──
while IFS= read -r f; do
    [ -n "$f" ] || continue
    grep -qE ':9876([^0-9]|$)' "$R/$f" && v "HUB9876 $f — 운영 hub 포트 기본값 · FPM_HUB_BASE(격리 hub) 또는 URL 인자만 받는다"
    if grep -qF 'FPM_HUB_BASE' "$R/$f"; then
        rows="$(grep -F -- "services/hub/${f##*/}" <<< "$ROWS")"
        if [ -n "$rows" ] && grep -vqF 'hub 기동 필요' <<< "$rows"; then
            v "HUBMARK $f — 행에 «(hub 기동 필요)» 가 없어 러너가 격리 hub 를 띄우지 않는다"
        fi
    fi
done <<< "$(git -C "$R" ls-files -- "$HUB/test_*.js")"

if [ "$N" -gt 0 ]; then echo "[tdd-registry] 판정 완료 위반 $N"; exit 1; fi
echo "✅ [tdd-registry] 판정 완료 위반 0"
