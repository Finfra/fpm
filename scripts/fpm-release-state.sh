#!/usr/bin/env bash
# fpm-release-state.sh — 출고 라인 상태 판정 단일 지점 (Issue663_4) · source 또는 CLI
#
# 왜: «이 VERSION 은 출고됐나 · 라인은 열려 있나 · 다음 출고 번호는 무엇인가» 를 세 곳이 따로 판정했다 —
#   fpm-sync.sh(version_released·line_reopened·deploy_target_version), prj3 sh/release-line-guard.sh(line_closed),
#   R1·R2 증거(release-test-audit.py). auto 는 «태그 있음 = 라인 끝 → 다음 patch» 로 **라인 종료를 추론**했고,
#   사람이 reopen 을 걸어 두지 않은 머신·저장소에서는 0.8.4 를 계산했다(Issue660 — 2026-10-05·10-16 재발).
# 원칙(D6, 사용자 확정 2026-10-26): **라인 종료는 사람만 정한다.** 이 판정은 종료를 추론하지 않고 사람이 남긴 표식만 읽는다.
#   - 종료 표식 = `git config releaseLine.closed X.Y.Z` 또는 같은 그룹에서 더 높은 번호의 사람 승인 기록(version-guard list)
#     — prj3 release-line-guard.sh line_closed() 와 같은 두 근거(동치는 test_release_state_issue663.sh 가 실물 가드로 대조)
#   - 재개방 `releaseLine.reopen X.Y.Z` 는 종료 표식보다 우선한다(가드와 같은 순서)
#   - 태그 vX.Y.Z 는 «출고된 적 있음» 일 뿐 종료가 아니다(번들 라이브 표지로도 쓰임 — prj1#Issue637 3A)
#
# 라인 상태 (line_state):
#   unreleased  v<VERSION> 태그가 소스·미러 어디에도 없다 — 첫 출고 전
#   open        출고된 적 있고 종료 표식이 없다(또는 reopen) — 같은 번호로 재출고한다
#   closed      사람이 종료 표식을 남겼다 — auto 는 다음 patch (번호 변경은 여전히 version-guard 사람 승인)
#
# 함수 (source 시 — 필요 변수: SRC · DST(선택, 미러) · VERSION_REL(기본 VERSION)):
#   next_patch_version · version_released <V> · line_reopened <V> · line_closed <V>(CLOSED_WHY)
#   line_state <V>(LINE_WHY) · deploy_target_version <auto|patch|minor|major|X.Y.Z> · release_evidence <V> · rs_default_dst
#   prj3_lockstep_gate <CUR> [<PREV>]
#
# CLI:
#   fpm-release-state.sh state [V]          key=value 줄 — version·branch·released·line·why·target_auto·r1_*
#   fpm-release-state.sh target [level]     출고할 버전 (= fpm-sync.sh next-version)
#   fpm-release-state.sh check <V>          rc 0 = V 가 auto 출고 버전과 같고 VERSION 과 정합 · rc 1 = 불일치(사유 stderr)
#   fpm-release-state.sh evidence <V>       R2 재확인(release-test-audit.py recheck) — rc 그대로
#   fpm-release-state.sh lockstep           prj1·prj3 라인 동반(deploy S0 판정) — rc 0 통과 · 1 갈라짐
#   fpm-release-state.sh lockstep-commit    같은 판정을 staged VERSION 으로(pre-commit, VERSION 을 올리는 커밋은 이전 번호도 허용)
#   환경: FPM_SRC(기본 이 저장소) · FPM_DST(기본 releaseLine.tagRepo → ~/_git/__all/fpm) · VERSION_GUARD

RS_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LINE_STATE=""; LINE_WHY=""; CLOSED_WHY=""

_rs_cur() { tr -d ' \r\n' < "$SRC/${VERSION_REL:-VERSION}" 2>/dev/null; }

# next_patch_version : 현재 VERSION 기준 patch +1. patch 가 20 도달 시 minor 롤오버
# (sync 커밋 20개 누적 = +0.1.0, patch=0). VERSION 이 semver 아니면 non-zero.
next_patch_version() {
    local CUR MA MI PA
    CUR="$(_rs_cur)" || return 1
    [[ "$CUR" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || return 1
    IFS='.' read -r MA MI PA <<< "$CUR"
    PA=$((PA+1))
    if [ "$PA" -ge 20 ]; then MI=$((MI+1)); PA=0; fi
    printf '%s.%s.%s' "$MA" "$MI" "$PA"
}

# version_released <X.Y.Z> — v<X.Y.Z> 태그가 소스 또는 미러(DST)에 있으면 출고된 버전 (Issue601)
#   release-line-guard.sh 의 «출고됨» 판정(이 저장소 + releaseLine.tagRepo = 미러)과 같은 두 곳을 본다.
version_released() {
    git -C "$SRC" rev-parse -q --verify "refs/tags/v$1" >/dev/null 2>&1 && return 0
    [ -n "${DST:-}" ] && git -C "$DST" rev-parse -q --verify "refs/tags/v$1" >/dev/null 2>&1
}

# line_reopened <X.Y.Z> — 사람이 `git config releaseLine.reopen X.Y.Z` 로 «이 라인은 계속 진행 중» 이라 선언했나 (Issue660)
line_reopened() {
    git -C "$SRC" config --get-all releaseLine.reopen 2>/dev/null | grep -qxF "$1"
}

# line_closed <X.Y.Z> — 사람이 남긴 종료 표식이 있나. CLOSED_WHY 에 근거 (prj3 release-line-guard.sh line_closed 와 같은 두 근거)
#   ① releaseLine.closed 선언 ② 같은 그룹에서 $1 보다 높은 번호의 사람 승인 기록(만료 포함) — 다음 라인 개시는 사람 승인으로만 가능
#   version-guard 를 못 찾으면 ② 근거만 빠진다(가드와 같은 fail-open — 종료를 «추론» 하는 쪽으로 기울지 않는다)
line_closed() {
    CLOSED_WHY=""
    if git -C "$SRC" config --get-all releaseLine.closed 2>/dev/null | grep -qxF "$1"; then
        CLOSED_WHY="마감 선언(releaseLine.closed=$1)"; return 0
    fi
    local vg grp v top
    vg="${VERSION_GUARD:-$(git -C "$SRC" config --get releaseLine.versionGuard 2>/dev/null)}"
    vg="${vg:-${RS_HERE:-${HERE:-.}}/version-guard.sh}"; vg="${vg/#\~/$HOME}"
    [ -f "$vg" ] || return 1
    grp="$(git -C "$SRC" config --get versionGuard.group 2>/dev/null)"; grp="${grp:-fpm}"
    # list 열: 상태 그룹 버전 일시 사유 — 같은 그룹의 semver 중 $1 보다 높은 최대값
    top="$(bash "$vg" list 2>/dev/null | awk -v g="$grp" '$2 == g && $3 ~ /^[0-9]+\.[0-9]+\.[0-9]+$/ {print $3}' \
        | { while IFS= read -r v; do
                [ "$v" = "$1" ] && continue
                [ "$(printf '%s\n%s\n' "$1" "$v" | sort -V | tail -1)" = "$v" ] && printf '%s\n' "$v"
            done; } | sort -V | tail -1 || true)"
    [ -n "$top" ] || return 1
    CLOSED_WHY="사람이 더 높은 버전 $top 을 승인한 기록이 있다(그룹 $grp) — 후속 라인에 승계됨"
    return 0
}

_rs_log() {   # 호출측(fpm-sync)의 log 가 있으면 그것으로, 없으면 stderr
    if declare -F log >/dev/null 2>&1; then log "$*"; else printf '%s\n' "$*" >&2; fi
}

# prj3_lockstep_gate <CUR> [<PREV>] — prj3(~/.claude)가 prj1 과 같은 릴리스 라인에 있는지 (Issue607 → 단일 지점 Issue663_5)
#   v0.8.4 1차 출고가 prj1 단독으로 나가 prj1 은 release/0.8.5, prj3 는 release/0.8.4 에 남았다(2026-10-05).
#   prj3 는 번들 SCAR 의 원본이라 두 저장소 라인이 갈라지면 출고본이 prj3 어느 시점의 것인지 보증이 안 된다.
#   통과 = (prj3 VERSION, prj3 브랜치) 쌍이 (CUR, release/<CUR> 또는 prj1 현재 브랜치) — VERSION·브랜치를 따로 보지 않는다(Issue663_13: 교차 조합 통과)
#   PREV = 이번 커밋이 VERSION 을 PREV → CUR 로 올린다(pre-commit) — 한쪽이 먼저 올라가야 하므로 (PREV, release/<PREV> 또는 prj1 브랜치) 쌍도 허용
#     (양쪽 hook 교착 방지). 단 CUR 가 PREV 의 **바로 다음 번호**(patch+1 · minor+1.0 · major+1.0.0)일 때만 — 건너뛰기·내림은 올림이 아니다
#   저장소·VERSION 을 읽지 못하면 판정 불가 → fail-closed. 우회는 FPM_SKIP_PRJ3_LOCKSTEP=1 뿐.
#   prj3 git 호출은 hook env(GIT_DIR·GIT_WORK_TREE·GIT_INDEX_FILE)를 걷어낸다 — linked worktree 의 hook 에서 그대로 두면 prj1 을 본다(Issue663_13)
#   ⚠️ 보기만 한다 — prj3 를 고치지 않는다(타 repo 수정은 사람·prj3 세션 몫).
_rs_next_of() {  # $1=PREV $2=CUR → CUR 가 PREV 의 바로 다음 번호면 0
    [[ "$1" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)$ ]] || return 1
    local a="${BASH_REMATCH[1]}" b="${BASH_REMATCH[2]}" c="${BASH_REMATCH[3]}"
    [ "$2" = "$a.$b.$((c + 1))" ] || [ "$2" = "$a.$((b + 1)).0" ] || [ "$2" = "$((a + 1)).0.0" ]
}
prj3_lockstep_gate() {
    local cur="$1" prev="${2:-$1}" p3="${PRJ3_DIR:-$HOME/.claude}" v3 b3 b1
    local -a g3=(env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE -u GIT_PREFIX -u GIT_COMMON_DIR -u GIT_OBJECT_DIRECTORY git -C "$p3")
    if [ "${FPM_SKIP_PRJ3_LOCKSTEP:-0}" = "1" ]; then
        _rs_log "⚠️ prj3 동반 선검사 우회 (FPM_SKIP_PRJ3_LOCKSTEP=1)"; return 0
    fi
    if ! "${g3[@]}" rev-parse --git-dir >/dev/null 2>&1; then
        _rs_log "🚨 prj3 저장소를 찾지 못했다($p3) — 라인 동반 판정 불가, 중단 (Issue607)"; return 1
    fi
    v3="$(tr -d ' \r\n' < "$p3/VERSION" 2>/dev/null || true)"
    b3="$("${g3[@]}" symbolic-ref --short HEAD 2>/dev/null || true)"
    b1="$(git -C "$SRC" symbolic-ref --short HEAD 2>/dev/null || true)"
    if [ "$prev" != "$cur" ] && ! _rs_next_of "$prev" "$cur"; then
        _rs_log "ℹ️ VERSION $prev → $cur 은 바로 다음 번호가 아니다 — 이전 라인 허용 없이 판정 (Issue663_13)"
        prev="$cur"
    fi
    local want ok=0
    for want in "$cur" "$prev"; do
        if [ "$v3" = "$want" ] && { [ "$b3" = "release/$want" ] || [ "$b3" = "$b1" ]; }; then ok=1; break; fi
    done
    if [ "$ok" = 0 ]; then
        if [ "$v3" != "$cur" ] && [ "$v3" != "$prev" ]; then
            _rs_log "🚨 prj3 VERSION($v3) ≠ prj1 VERSION($cur) — 두 저장소 라인이 갈라졌다. prj3 를 맞춘 뒤 재시도 (Issue607)"
        else
            _rs_log "🚨 prj3 (VERSION $v3, 브랜치 '${b3:-detached}') — release/$v3 도 prj1 현재 브랜치('$b1')도 아니다. VERSION 과 브랜치를 같은 라인으로 맞출 것 (Issue607·Issue663_13)"
        fi
        return 1
    fi
    _rs_log "prj3 동반 선검사 OK — $b3 · VERSION $v3"
}

# line_state <X.Y.Z> — unreleased | open | closed (stdout · LINE_STATE) · LINE_WHY 에 근거
#   근거 변수가 필요하면 `line_state V >/dev/null` 로 현재 셸에서 부른다($(...) 는 서브셸이라 변수가 사라진다)
line_state() {
    LINE_WHY=""
    if ! version_released "$1"; then LINE_STATE=unreleased; LINE_WHY="v$1 태그 없음(소스·미러)"
    elif line_reopened "$1"; then LINE_STATE=open; LINE_WHY="재개방 선언(releaseLine.reopen=$1)"
    elif line_closed "$1"; then LINE_STATE=closed; LINE_WHY="$CLOSED_WHY"
    else LINE_STATE=open; LINE_WHY="출고된 적 있음 · 사람 종료 표식 없음 — 라인 진행 중(D6)"
    fi
    echo "$LINE_STATE"
}

# deploy_target_version <auto|patch|minor|major|X.Y.Z> — 출고할 버전 (Issue543)
#   do_deploy(R2 가 찾을 증거 폴더 · bump 대상)와 R1 드라이버(tdd/run-release.sh 의 --version 기본값,
#   `fpm-sync.sh next-version`)·ship(scripts/fpm-ship.sh)이 **같은 계산**을 쓴다 — 판정 단일 지점.
#   Issue601: 미출고 VERSION 은 그대로 출고. 미출고 VERSION 에 patch·minor·major 를 얹으면 거부(0.9.0 사고, 2026-10-05).
#   Issue663_4(D6): 출고된 VERSION 의 auto 는 **라인 상태**로 정한다 — open 이면 같은 번호 재출고, closed(사람 표식)일 때만 다음 patch.
#   종전 «태그 있음 = 다음 patch» 는 라인 종료의 추론이었다.
deploy_target_version() {
    local level="${1:-auto}" CUR MA MI PA st
    CUR="$(_rs_cur)" || return 1
    [[ "$CUR" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || return 1
    if [[ "$level" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then printf '%s' "$level"; return 0; fi
    if ! version_released "$CUR"; then
        case "$level" in
            auto) printf '%s' "$CUR"; return 0 ;;
            patch|minor|major)
                echo "[fpm-sync] 🚨 VERSION $CUR 은 아직 출고되지 않은 라인 버전이다(v$CUR 태그 없음) — '$level' 를 얹으면 라인과 다른 번호가 나간다. 'deploy' (auto) 또는 'deploy $CUR' 로 출고" >&2
                return 1 ;;
        esac
    fi
    IFS='.' read -r MA MI PA <<< "$CUR"
    case "$level" in
        auto)  st="$(line_state "$CUR")"
               if [ "$st" = closed ]; then next_patch_version; else printf '%s' "$CUR"; fi ;;
        major) printf '%s.0.0' "$((MA+1))" ;;
        minor) printf '%s.%s.0' "$MA" "$((MI+1))" ;;
        patch) next_patch_version ;;   # patch 20 도달 시 minor 롤오버 (forward 와 동일 규칙)
        *)     return 1 ;;
    esac
}

# release_evidence <X.Y.Z> — R1 증거(_doc_work/_release/v<V>/release-test_<V>.md) 머리말에서 result·commit·dirty
#   출력: `r1_result=<pass|partial|fail|none> r1_commit=<sha|-> r1_dirty=<yes|no|->` (한 줄). 판정(R2)은 evidence 서브커맨드
release_evidence() {
    local f="$SRC/_doc_work/_release/v$1/release-test_$1.md" r c d
    if [ ! -f "$f" ]; then echo "r1_result=none r1_commit=- r1_dirty=-"; return 0; fi
    r="$(awk '/^---$/{n++; next} n==1 && /^result:/{print $2; exit}' "$f")"
    c="$(awk '/^---$/{n++; next} n==1 && /^commit:/{print $2; exit}' "$f")"
    d="$(awk '/^---$/{n++; next} n==1 && /^dirty:/{print $2; exit}' "$f")"
    echo "r1_result=${r:-?} r1_commit=${c:--} r1_dirty=${d:--}"
}

# rs_default_dst — 공개 미러 경로 단일 해석: FPM_DST → releaseLine.tagRepo → ~/_git/__all/fpm (빈 값은 미설정)
#   fpm-sync·fpm-ship·이 CLI 가 같은 미러를 본다(태그 판정이 서로 다른 저장소를 보지 않게)
rs_default_dst() {
    if [ -n "${FPM_DST:-}" ]; then printf '%s' "$FPM_DST"; return; fi
    local d; d="$(git -C "$SRC" config --get releaseLine.tagRepo 2>/dev/null || true)"; d="${d/#\~/$HOME}"
    printf '%s' "${d:-$HOME/_git/__all/fpm}"
}

# rs_r2_recheck <V> — R2 출고 재확인(release-test-audit.py recheck) 실행 단일 지점 — fpm-sync deploy R2 · CLI evidence 공통
#   인터프리터는 sh/fbot-python.sh 가 고른다(맨 python3 는 Windows 스토어 스텁·3.10 호스트에서 깨진다 — Issue663_5).
#   해석기는 이 도구의 저장소 것을 먼저, 없으면 SRC 의 것 · rc 2 = 도구·인터프리터 없음, 그 외는 audit rc 그대로
rs_r2_recheck() {
    local v="$1" audit="${FPM_RELEASE_AUDIT:-$HOME/.claude/sh/release-test-audit.py}" pyl
    [ -f "$audit" ] || { echo "[release-state] R2 도구 없음: $audit" >&2; return 2; }
    pyl="${RS_HERE:-${HERE:-.}}/../sh/fbot-python.sh"; [ -f "$pyl" ] || pyl="$SRC/sh/fbot-python.sh"
    # shellcheck source=/dev/null
    . "$pyl" 2>/dev/null && fbot_resolve_python || { echo "[release-state] python 해석 실패($pyl): ${FBOT_PY_WARN:-}" >&2; return 2; }
    "${FBOT_PY_ARGV[@]}" "$audit" recheck --repo "$SRC" --version "$v"
}

_rs_main() {
    SRC="${FPM_SRC:-$(cd "$RS_HERE/.." && pwd)}"
    DST="$(rs_default_dst)"
    VERSION_REL="${VERSION_REL:-VERSION}"
    local sub="${1:-state}"; shift 2>/dev/null || true
    case "$sub" in
        lockstep)          # deploy S0 와 같은 판정 — 현재 VERSION 기준
            prj3_lockstep_gate "$(_rs_cur)" ;;
        lockstep-commit)   # pre-commit — staged VERSION 기준, VERSION 을 올리는 커밋은 PREV 도 허용
            local cv pv
            cv="$(git -C "$SRC" show ":${VERSION_REL}" 2>/dev/null | tr -d ' \r\n')"; cv="${cv:-$(_rs_cur)}"
            pv="$(git -C "$SRC" show "HEAD:${VERSION_REL}" 2>/dev/null | tr -d ' \r\n')"; pv="${pv:-$cv}"
            prj3_lockstep_gate "$cv" "$pv" ;;
        state)
            local cur v br rel="" st ta ev
            cur="$(_rs_cur)"; v="${1:-$cur}"
            br="$(git -C "$SRC" symbolic-ref --short -q HEAD 2>/dev/null || echo '(detached)')"
            git -C "$SRC" rev-parse -q --verify "refs/tags/v$v" >/dev/null 2>&1 && rel="src"
            [ -n "${DST:-}" ] && git -C "$DST" rev-parse -q --verify "refs/tags/v$v" >/dev/null 2>&1 && rel="${rel:+$rel,}mirror"
            line_state "$v" >/dev/null; st="$LINE_STATE"
            ta="$(deploy_target_version auto 2>/dev/null || echo '?')"
            ev="$(release_evidence "$v")"
            echo "version=$v"
            echo "version_file=$cur"
            echo "branch=$br"
            echo "released=${rel:-no}"
            echo "line=$st"
            echo "why=$LINE_WHY"
            echo "reopen=$(line_reopened "$v" && echo yes || echo no)"
            echo "target_auto=$ta"
            printf '%s\n' $ev
            ;;
        target)
            deploy_target_version "${1:-auto}" || { echo "[release-state] 출고 버전 계산 실패 (VERSION·level 확인)" >&2; return 1; }
            echo ;;
        check)
            local want="${1:-}" cur ta
            [[ "$want" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "[release-state] check <X.Y.Z>" >&2; return 2; }
            cur="$(_rs_cur)"; ta="$(deploy_target_version auto 2>/dev/null)"
            line_state "$cur" >/dev/null
            if [ "$ta" != "$want" ]; then
                echo "[release-state] 🚨 출고 버전 불일치 — 지정 $want · auto $ta (VERSION $cur · 라인 $LINE_STATE — $LINE_WHY)" >&2
                return 1
            fi
            echo "[release-state] ✅ $want = auto 출고 버전 (VERSION $cur · 라인 $LINE_STATE)" ;;
        evidence)
            rs_r2_recheck "${1:-$(_rs_cur)}" ;;
        -h|--help) sed -n '2,32p' "${BASH_SOURCE[0]}" ;;
        *) echo "[release-state] 알 수 없는 서브커맨드: $sub (state|target|check|evidence)" >&2; return 2 ;;
    esac
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    set -u
    _rs_main "$@"
fi
