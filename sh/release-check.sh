#!/usr/bin/env bash
# release-check.sh — fpm 공개 배포 전 통합 검증 게이트 (Issue211, 영역 A~E 자동분)
#
# 단일 진입점. 3 스테이지를 묶어 자동 검증 영역을 일괄 실행한다:
#   [1] 단위/회귀 (B·C·D): services/hub/test_*.py 전수 (allowlist·control·tombstone·
#       feed·i18n·settings 등) — exit code 집계
#   [2] 공개 게이트 (E):    scripts/test_publish_gates.sh (guard·dir-gate·sanitize·
#       secret-scan 양/음성 + 정책 일관성)
#   [3] 샌드박스 설치 (A):  임시 HOME(mktemp)에서 install→check→uninstall→check.
#       실 ~/.zshrc·~/.info·~/.claude 미오염. SCAR 는 --no-scar(실환경 위험 회피).
#   [4] 공개 미러 (A-4·E-4): scripts/test_mirror_install.sh — forward dry-run 재현
#       (git archive→sanitize→exclude→gates) + 미러 사본 install + org 복원.
#
# 설계 SSOT: _doc_arch/fpm-release-test.md / plan: _doc_work/plan/fpm-release-test_plan.md
#
# 배선 (Issue478_2): 호출은 `bash tdd/run-tdd.sh --only release` 가 표준이다.
#   러너·판정·결과 경로가 이미 표준화돼 있어 새 규약이 생기지 않는다. 전체 PASS 시
#   scripts/fpm-deploy-record.sh --gate release 로 통과 기록(yml 색인)을 남긴다. 출고 근거는
#   이 스위트를 2행으로 품은 R1(tdd/run-release.sh — 격리 worktree)의 md 증거이고 G4 = R2 가 그것을 읽는다(Issue543).
#
# 사용: bash sh/release-check.sh            전체 (1+2+3)
#       bash sh/release-check.sh --no-sandbox  스테이지3 생략 (단위+게이트만)
#       bash sh/release-check.sh --quiet       서브 출력 숨김, 스테이지 요약만
# exit: 0=자동 영역 전부 PASS(WARN/SKIP 허용), 1=하나 이상 FAIL
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"

SANDBOX=1; QUIET=0
for a in "$@"; do
    case "$a" in
        --no-sandbox) SANDBOX=0 ;;
        --quiet|-q)   QUIET=1 ;;
        -h|--help) echo "usage: sh/release-check.sh [--no-sandbox] [--quiet]"; exit 0 ;;
        *) echo "[fpm] 알 수 없는 인자: $a (무시)" >&2 ;;
    esac
done

# 인터프리터는 해석 단일 지점(sh/fbot-python.sh) — 맨 python3 는 Windows 스토어 스텁·3.10 호스트에서 깨진다 (Issue663_5)
# shellcheck source=fbot-python.sh
. "$HERE/fbot-python.sh"
fbot_resolve_python || { echo "[fpm] ❌ python 해석 실패: ${FBOT_PY_WARN:-후보 없음} — FBOT_PYTHON 지정" >&2; exit 1; }
PY=("${FBOT_PY_ARGV[@]}")

STAGE_FAIL=0
hr()  { printf '════════════════════════════════════════\n'; }
run() { if [ "$QUIET" -eq 1 ]; then "$@" >/dev/null 2>&1; else "$@"; fi; }

# ── 스테이지 1: 단위/회귀 (B·C·D) ────────────────────────────────
# 실체 경로로 돈다 (Issue717) — `services/hub` 는 번들 `plugins/fpm-core/services/hub` 를 가리키는 심볼릭 링크라(Issue465)
#   링크 경로로 띄우면 테스트의 저장소 루트(`hub_core.HUB_REPO_ROOT` = abspath 3단계 위)가 번들 루트가 아니라 이 repo 루트가 되어
#   사용자 설정(`data/hub_setting.yml` 의 log_level·ask_inpage_modal)·번들 전용 자산(`data/locales`·`sh/issue-tx.py`)을 엉뚱하게 읽는다
#   (2026-11-02·03 실측 FAIL 3 — 단독 실행은 green). 재생목록 행도 실체 경로를 쓴다. 미러에서 링크가 실디렉토리로 펴진 경우도 실체 경로가 있으면 그쪽
HUB_TEST_DIR="$REPO/plugins/fpm-core/services/hub"
[ -d "$HUB_TEST_DIR" ] || HUB_TEST_DIR="$REPO/services/hub"
hr; echo "[1/3] 단위·회귀 테스트 (${HUB_TEST_DIR#$REPO/}/test_*.py)"; hr
unit_fail=0
# Issue783 O4: 테스트는 server 모듈을 import 한다 — 격리 변수가 없으면 STATE_DIR(pid·tokens·sessions·server.log)·
#   DATA_HUB_DIR(hook-feed)이 **운영** 경로로 잡혀 1회 실행에 운영 server.log 로 204줄이 흘러들었다(jm4 실측).
#   실행마다 새 임시 루트를 주고 끝나면 지운다 — 각 테스트가 따로 FPM_TMP_ROOT 를 주는 경우는 그 값이 이긴다.
UNIT_TMP="$(mktemp -d "${TMPDIR:-/tmp}/release-check-unit.XXXXXX")"
for t in "$HUB_TEST_DIR"/test_*.py; do
    [ -f "$t" ] || continue
    name="$(basename "$t")"
    if run env FPM_TMP_ROOT="$UNIT_TMP" "${PY[@]}" "$t"; then
        [ "$QUIET" -eq 1 ] && printf '  PASS %s\n' "$name"
    else
        printf '  \033[31mFAIL\033[0m %s\n' "$name"; unit_fail=$((unit_fail+1))
    fi
done
rm -rf "$UNIT_TMP"
[ "$unit_fail" -eq 0 ] && echo "→ 스테이지1 PASS" || { echo "→ 스테이지1 FAIL ($unit_fail)"; STAGE_FAIL=$((STAGE_FAIL+1)); }

# ── 스테이지 2: 공개 게이트 (E) ──────────────────────────────────
hr; echo "[2/3] 공개 게이트 (scripts/test_publish_gates.sh)"; hr
if run bash "$REPO/scripts/test_publish_gates.sh"; then
    echo "→ 스테이지2 PASS"
else
    echo "→ 스테이지2 FAIL"; STAGE_FAIL=$((STAGE_FAIL+1))
fi

# ── 스테이지 3: 샌드박스 설치/제거 (A) ───────────────────────────
if [ "$SANDBOX" -eq 1 ]; then
    hr; echo "[3/4] 샌드박스 install→check→uninstall→check (--no-scar)"; hr
    SBX="$(mktemp -d)"
    trap 'rm -rf "$SBX"' EXIT
    sb_fail=0
    # 격리 HOME. install.sh 가 $HOME/.zshrc·$HOME/.info 에만 쓰도록 제한.
    # FPM_BACKUP_DIR 을 함께 격리한다 (Issue483) — HOME 만 옮기면 uninstall.sh 의 백업이
    #   `${FPM_BACKUP_DIR:-<repo>/_doc_work/z_done}` 기본값을 타고 **실 저장소**로 나간다.
    #   격리 HOME 인데 산출물은 밖에 쌓이는 구조라, 게이트를 돌릴 때마다 미추적 폴더가
    #   하나씩 늘었다(2026-09-05 실측 2건). 샌드박스는 흔적을 남기지 않아야 한다.
    sb() { run env HOME="$SBX" FPM_BACKUP_DIR="$SBX/backup" bash "$1" "${@:2}"; }

    MARKER="# >>> fpm functions >>>"

    : > "$SBX/.zshrc"   # install 이 append 할 rc 시드
    if sb "$REPO/sh/install.sh" --no-scar; then echo "  install PASS"; else echo "  install FAIL"; sb_fail=$((sb_fail+1)); fi
    if sb "$REPO/sh/check.sh" --no-scar; then echo "  check(설치후) PASS"; else echo "  check(설치후) FAIL"; sb_fail=$((sb_fail+1)); fi

    # A-1: 멱등 재실행 — 2번째 install 후 rc 마커 정확히 1개
    if sb "$REPO/sh/install.sh" --no-scar; then echo "  install(멱등 2회차) PASS"; else echo "  install(멱등 2회차) FAIL"; sb_fail=$((sb_fail+1)); fi
    mc="$(grep -cF "$MARKER" "$SBX/.zshrc" 2>/dev/null || echo 0)"
    if [ "$mc" -eq 1 ]; then echo "  멱등: rc 마커 1개 유지 PASS"; else echo "  멱등: rc 마커 ${mc}개(기대 1) FAIL"; sb_fail=$((sb_fail+1)); fi

    if sb "$REPO/sh/uninstall.sh"; then echo "  uninstall PASS"; else echo "  uninstall FAIL"; sb_fail=$((sb_fail+1)); fi
    # 제거 후: check 셸 항목은 FAIL 이 정상 → exit 1 기대. 0 이면 흔적 잔존.
    if sb "$REPO/sh/check.sh" --no-scar; then
        echo "  check(제거후) 예상밖 PASS — 흔적 잔존 의심"; sb_fail=$((sb_fail+1))
    else
        echo "  check(제거후) FAIL=정상(흔적 0 수렴)"
    fi

    # A-1: claude CLI 부재 → SCAR graceful skip, exit 0 (셸은 정상 설치).
    #   claude 가 있는 디렉토리만 PATH 에서 제거(나머지 도구 보존). 없으면 케이스 자연 충족.
    claude_bin="$(command -v claude 2>/dev/null || true)"
    SBX2="$(mktemp -d)"; : > "$SBX2/.zshrc"
    if [ -n "$claude_bin" ]; then
        cdir="$(dirname "$claude_bin")"
        noclaude_path="$(printf '%s' "$PATH" | tr ':' '\n' | grep -vxF "$cdir" | paste -sd ':' -)"
    else
        noclaude_path="$PATH"
    fi
    # Issue564: 해석기는 PATH 밖 관례 경로도 훑는다 — «부재» 를 흉내 내려면 PATH 만 보게 한다
    if run env HOME="$SBX2" PATH="$noclaude_path" FPM_CLAUDE_PATH_ONLY=1 bash "$REPO/sh/install.sh"; then
        echo "  claude부재 → SCAR skip + exit0 PASS"
    else
        echo "  claude부재 exit≠0 FAIL"; sb_fail=$((sb_fail+1))
    fi
    rm -rf "$SBX2"

    # A-1: 매니페스트 손상 → fail-loud exit 1. install.sh 복사본 + 매니페스트 부재 temp repo.
    BROKEN="$(mktemp -d)"; mkdir -p "$BROKEN/sh"; cp "$REPO/sh/install.sh" "$BROKEN/sh/"
    rc=0; run env HOME="$SBX" bash "$BROKEN/sh/install.sh" --no-scar || rc=$?
    if [ "$rc" -eq 1 ]; then echo "  매니페스트 손상 → exit1 fail-loud PASS"; else echo "  매니페스트 손상 exit=${rc}(기대 1) FAIL"; sb_fail=$((sb_fail+1)); fi
    rm -rf "$BROKEN"

    [ "$sb_fail" -eq 0 ] && echo "→ 스테이지3 PASS" || { echo "→ 스테이지3 FAIL ($sb_fail)"; STAGE_FAIL=$((STAGE_FAIL+1)); }

    # ── 스테이지 4: 공개 미러 dry-run + 설치 (A-4·E-4) ───────────
    hr; echo "[4/4] 공개 미러 dry-run + install (scripts/test_mirror_install.sh)"; hr
    if run bash "$REPO/scripts/test_mirror_install.sh"; then
        echo "→ 스테이지4 PASS"
    else
        echo "→ 스테이지4 FAIL"; STAGE_FAIL=$((STAGE_FAIL+1))
    fi
else
    hr; echo "[3-4/4] 샌드박스·미러 생략 (--no-sandbox)"; hr
fi

# ── 스테이지 5: fpm-core 버전 SSOT 일치 (Issue236) ───────────────
#   in-repo 불변식: VERSION == plugins/fpm-core/.claude-plugin/plugin.json (불일치 → FAIL)
#   마켓 사본(f-claude-plugins) 존재 시: plugin.json + marketplace.json entry 와 비교
#   (뒤처지면 WARN — 발행은 publish-scar.sh 별도 단계).
hr; echo "[5] fpm-core 버전 SSOT 일치 검사"; hr
ver_fail=0
# shellcheck source=data/install_manifest.sh
[ -f "$REPO/data/install_manifest.sh" ] && source "$REPO/data/install_manifest.sh"
SRC_PJSON="$REPO/${FPM_PLUGIN_SRC_REL_REPO:-plugins/fpm-core}/.claude-plugin/plugin.json"
REPO_VER="$(cat "$REPO/VERSION" 2>/dev/null | tr -d '[:space:]')"
SRC_VER="$("${PY[@]}" -c 'import json,sys;print(json.load(open(sys.argv[1]))["version"])' "$SRC_PJSON" 2>/dev/null)"
echo "  VERSION=$REPO_VER  소스 plugin.json=$SRC_VER"
if [ -n "$REPO_VER" ] && [ -n "$SRC_VER" ] && [ "$REPO_VER" = "$SRC_VER" ]; then
    echo "  in-repo 일치 PASS"
else
    echo "  🚨 in-repo 불일치 (VERSION ↔ 소스 plugin.json) FAIL"; ver_fail=$((ver_fail+1))
fi
MKT=""
for c in "${FPM_MKT_LOCAL:-}" "$REPO/../f-claude-plugins" "$HOME/_git/__all/f-claude-plugins"; do
    [ -n "$c" ] && [ -d "$c/.claude-plugin" ] && { MKT="$c"; break; }
done
if [ -n "$MKT" ]; then
    MKT_PV="$("${PY[@]}" -c 'import json,sys;print(json.load(open(sys.argv[1]))["version"])' "$MKT/${FPM_PLUGIN_NAME:-fpm-core}/.claude-plugin/plugin.json" 2>/dev/null)"
    MKT_EV="$("${PY[@]}" -c 'import json,sys;m=json.load(open(sys.argv[1]));print(next((p["version"] for p in m["plugins"] if p.get("name")==sys.argv[2]),"?"))' "$MKT/.claude-plugin/marketplace.json" "${FPM_PLUGIN_NAME:-fpm-core}" 2>/dev/null)"
    echo "  마켓 plugin.json=$MKT_PV  marketplace.json entry=$MKT_EV"
    if [ "$MKT_PV" = "$SRC_VER" ] && [ "$MKT_EV" = "$SRC_VER" ]; then
        echo "  마켓 일치 PASS"
    else
        echo "  ⚠️ 마켓 뒤처짐 → 발행 필요: bash sh/publish-scar.sh"
    fi
else
    echo "  마켓 사본 미발견 — 마켓 비교 생략(SKIP)"
fi
[ "$ver_fail" -eq 0 ] && echo "→ 스테이지5 PASS" || { echo "→ 스테이지5 FAIL"; STAGE_FAIL=$((STAGE_FAIL+1)); }

# ── 요약 ─────────────────────────────────────────────────────────
hr
if [ "$STAGE_FAIL" -eq 0 ]; then
    echo "✅ release-check: 자동 영역 전부 PASS"
    # ── G3 통과 기록 (Issue478_2) ────────────────────────────────────
    #   왜 여기인가: 통과 여부를 아는 곳이 여기 하나다. G4(do_deploy 진입부)는
    #   "이 코드가 5스테이지를 통과했는가" 를 물어야 하는데, 기록이 없으면
    #   물을 대상 자체가 없어 게이트가 **호출처 0건**으로 돌아간다(결손2 재발).
    #   ⚠️ `--no-sandbox` 는 기록하지 않는다 — 스테이지 3·4(샌드박스 설치·미러
    #      dry-run)를 건너뛴 부분 실행이라 통과 근거가 될 수 없다. 부분 실행을
    #      전체 통과로 기록하면 게이트가 존재만 하고 아무것도 지키지 못한다.
    #   ⚠️ 기록 실패는 실패다 (Issue543 M1-0b) — 종전 `|| true` 는 "검증 PASS + 근거 없음" 을
    #      rc 0 으로 끝냈다. 기록기 부재도 같은 결과라 `-x` 조건으로 조용히 건너뛰지 않는다.
    if [ "$SANDBOX" -eq 1 ]; then
        bash "$REPO/scripts/fpm-deploy-record.sh" --gate release --repo "$REPO" || {
            echo "🚨 G3 통과 기록 실패 — 검증은 통과했으나 근거가 남지 않았다(출고 게이트가 이 실행을 볼 수 없다)"
            STAGE_FAIL=$((STAGE_FAIL+1)); }
    else
        echo "ℹ️ --no-sandbox 실행이라 G3 통과 기록 생략 (출고 게이트 근거가 되지 않는다)"
    fi
else
    echo "🚨 release-check: $STAGE_FAIL 스테이지 FAIL"
fi
[ "$STAGE_FAIL" -eq 0 ]
