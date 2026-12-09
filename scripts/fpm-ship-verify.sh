#!/usr/bin/env bash
# fpm-ship-verify.sh — 출고 1건 = 소비자 3대 배포 검증 1회 (Issue609)
#
# 왜 — 출고가 «미러 push» 로 끝나면 소비자 3대(jpc1 Windows·fg1 Linux·jma macOS)의 실제 동작은
#   출고 뒤 사람 눈으로 잡힌다(0.8.3 무결성 FAIL 3/3 · jpc1 hub «Loading…»). 런북 S6(설치·재기동)
#   다음에 이 명령으로 ③ check.sh 무결성 · ④ /healthz·/boards 200 · 설치 버전 = 출고 버전을
#   머신별로 판정하고 증거를 고정한다. ⑤ P1 은 scripts/fpm-post-release.sh · ⑥ 화면은 ego(런북 S7).
#
# 사용: bash scripts/fpm-ship-verify.sh --tag v0.8.3 [--host jma] [--host fg1] [--host jpc1:win] [--out <dir>]
#   --host 생략 시 tdd/machines.yml(소비자·active) × tdd/remote.local.sh 조인(scripts/fpm-consumer-hosts.sh). `:win` = 원격 셸이 cmd 라 Git Bash 를 명시 호출한다
#   --port N          hub 포트(기본 9876)
#   --local-probe URL 원격 대신 URL 하나에 ④ 판정만 돌린다(fixture 검증용 — 구 hub 가 FAIL 로 잡히는지)
#   --propagate       검증 앞에 소비자 전파 표준 명령(scripts/fpm-consumer-propagate.sh — ①재설치·②hub 재기동)을 먼저 돌린다 (Issue613)
#   --judge-only      원격을 부르지 않고 <out>/evidence/state-<host>.log 와 <out>/post-<host>.log 로 판정만 다시 한다
#   --skip-p1 / --skip-shots   ⑤ P1 · ⑥ 캡처 판정을 명시 생략한다(표에 skip 으로 드러남 — 조용히 빠지지 않는다) · 생략이 있으면 출고 판정 아님(rc 4)
#   --fixtures        FAIL 경로(구 hub /boards 404·plugin 불일치·integrity FAIL·clone 불일치·P1 FAIL·캡처 없음)를 스스로 돌려
#                     전부 rc=1 임을 확인하고 <out>/evidence/fixture-<ver>.log 로 보존한다 (판정식이 PASS 하드코딩이 아님을 증명)
#   ⑤ P1 = <out>/post-<host>.log (scripts/fpm-post-release.sh 산출) — FAIL 0 이어야 PASS. OS 별 예외 없음(Issue663_6 — 종전 jpc1 symlink-support 예외 제거)
#   ⑦ 출고 판정(Issue663_6 · plan PW-6) — macOS·Linux·Windows 가 각각 1대 이상 PASS 하고 생략이 0 일 때만 rc 0.
#      Windows FAIL = 출고 차단. D4 = «3 OS(Windows 10/11 네이티브) PASS» — Windows 10(build 19045) 네이티브(MINGW·MSYS)는 D4 근거로 인정한다
#      (사람 결정 2026-10-30, fbotreq-1793340079-cadd1c0f · plan Q2 개정). 비네이티브(Cygwin 등)는 Windows 로 세되 D4 근거 불인정 고지를 남긴다
#   ⑥ 캡처 = <out>/evidence/shots/hub-<host>.png 실재(캡처 자체는 수동 허용 — 런북 S7)
#   증거: <out>/evidence/state-<host>.log + 요약 <out>/evidence/ship-verify_<ver>.md (기본 out = _doc_work/_release/v<ver>)
# exit: 0 출고 판정 PASS(3 OS·생략 0) · 1 하나라도 FAIL · 2 인자 오류 · 4 검사한 머신은 PASS 이나 출고 판정 미충족(OS 누락·생략·--local-probe)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
PAYLOAD="$HERE/fpm-ship-verify-payload.sh"
# shellcheck source=fpm-remote-log.sh
. "$HERE/fpm-remote-log.sh"   # 원격 로그 판정 단일 지점 (Issue663_2)
# shellcheck source=fpm-consumer-hosts.sh
. "$HERE/fpm-consumer-hosts.sh"   # 기본 소비자 목록 = tdd/machines.yml × tdd/remote.local.sh (Issue663_4)
WIN_BASH="$(consumer_win_bash)"   # Git Bash 풀경로 단일 지점 — fpm-consumer-hosts.sh (Issue663_8)

TAG=""; OUT=""; PORT=9876; PROBE=""; HOSTS=(); JUDGE_ONLY=0; SKIP_P1=0; SKIP_SHOTS=0; PROPAGATE=0; FIXTURES=0
need_val() { [ "$2" -ge 2 ] || { echo "❌ $1 에 값이 필요하다" >&2; exit 2; }; }   # 값 없는 옵션이 shift 2 실패로 무한 루프 도는 것 차단
while [ $# -gt 0 ]; do
    case "$1" in
        --tag) need_val "$1" $#; TAG="${2:-}"; shift 2 ;;
        --host) need_val "$1" $#; HOSTS+=("${2:-}"); shift 2 ;;
        --out) need_val "$1" $#; OUT="${2:-}"; shift 2 ;;
        --port) need_val "$1" $#; PORT="${2:-}"; shift 2 ;;
        --local-probe) need_val "$1" $#; PROBE="${2:-}"; shift 2 ;;
        --judge-only) JUDGE_ONLY=1; shift ;;
        --skip-p1) SKIP_P1=1; shift ;;
        --skip-shots) SKIP_SHOTS=1; shift ;;
        --propagate) PROPAGATE=1; shift ;;
        --fixtures) FIXTURES=1; shift ;;
        -h|--help) sed -n '2,27p' "$0"; exit 0 ;;
        *) echo "❌ 알 수 없는 인자: $1" >&2; exit 2 ;;
    esac
done
[ -n "$TAG" ] || { echo "❌ --tag 필수 (ex) --tag v0.8.3)" >&2; exit 2; }
[ "$JUDGE_ONLY" = 1 ] || [ "$FIXTURES" = 1 ] || [ -f "$PAYLOAD" ] || { echo "❌ 페이로드 없음: $PAYLOAD" >&2; exit 2; }
VER="${TAG#v}"
OUT="${OUT:-$REPO/_doc_work/_release/v$VER}"
EV="$OUT/evidence"; mkdir -p "$EV"

# ── --fixtures: FAIL 경로를 스스로 돌린다 (Issue613 a) ─────────────────────────
#   합성 증거를 만들어 이 스크립트의 --judge-only 로 판정시킨다 — 판정식을 재구현하지 않고 **같은 코드 경로**를 탄다.
if [ "$FIXTURES" = 1 ]; then
    FX="$(mktemp -d "${TMPDIR:-/tmp}/ship-verify-fx.XXXXXX")"; trap 'rm -rf "$FX"' EXIT
    FLOG="$EV/fixture-$VER.log"; : > "$FLOG"; bad=0
    # 3 OS 한 벌(fx-m Darwin · fx-l Linux · fx-w Windows 11) — 변이는 Windows(fx-w)에 건다: Windows FAIL = 출고 차단 (Issue663_6)
    mkfx() {   # mkfx <name> — 정상 증거 한 벌
        local d="$FX/$1" h os; mkdir -p "$d/evidence/shots"
        for h in fx-m:Darwin fx-l:Linux fx-w:MINGW64_NT-10.0-22631; do
            os="${h#*:}"; h="${h%%:*}"
            printf 'FPMR host=%s os=%s\nFPMR plugin=%s\nFPMR clone=abc1234 clone_version=%s\nFPMR integrity=PASS\nFPMR healthz=200 boards=200\nFPMR ssh_rc=0\n' "$h" "$os" "$VER" "$VER" > "$d/evidence/state-$h.log"
            printf 'FPMR host=%s\nFPMR tdd_rc=0\nFPMR sandbox_fail=0\nFPMR rc=0\n' "$h" > "$d/post-$h.log"
            echo png > "$d/evidence/shots/hub-$h.png"
        done
    }
    fxrun() {  # fxrun <name> <기대 rc> <설명> <변이 함수|""> [판정 추가 인자…] — 호스트는 FX_HOSTS(기본 3 OS)
        local name="$1" want="$2" desc="$3" mut="$4" d="$FX/$1" rc verdict h hs=()
        shift 4
        mkfx "$name"; [ -n "$mut" ] && "$mut" "$d"
        for h in ${FX_HOSTS:-fx-m fx-l fx-w}; do hs+=(--host "$h"); done
        bash "$0" --tag "$TAG" --judge-only "${hs[@]}" --out "$d" "$@" >"$d/out.txt" 2>&1; rc=$?
        [ "$rc" = "$want" ] && verdict=OK || { verdict=BAD; bad=1; }
        echo "fixture $name — $desc: rc=$rc (기대 $want) $verdict" | tee -a "$FLOG"
    }
    m_old_hub()  { sed -i.bak 's/boards=200/boards=404/' "$1/evidence/state-fx-w.log"; }
    m_plugin()   { sed -i.bak 's/^FPMR plugin=.*/FPMR plugin=0.0.1/' "$1/evidence/state-fx-w.log"; }
    m_integrity(){ sed -i.bak 's/integrity=PASS/integrity=FAIL/' "$1/evidence/state-fx-w.log"; }
    m_clone()    { sed -i.bak 's/clone_version=[0-9.]*/clone_version=0.0.1/' "$1/evidence/state-fx-w.log"; }
    m_p1()       { printf 'FPMR tdd_rc=1\n  ❌ some-case   x\nFPMR sandbox_fail=0\nFPMR rc=1\n' > "$1/post-fx-w.log"; }
    m_symlink()  { printf 'FPMR tdd_rc=1\n  ❌ symlink-support   x\nFPMR sandbox_fail=0\nFPMR rc=1\n' > "$1/post-fx-w.log"; }
    m_shot()     { rm -f "$1/evidence/shots/hub-fx-w.png"; }
    echo "# fixture-$VER — $(date '+%Y-%m-%d %H:%M:%S') · scripts/fpm-ship-verify.sh --fixtures (Issue613·663_6)" | tee -a "$FLOG"
    fxrun control   0 "대조군(3 OS 전부 정상)"                ""
    fxrun old-hub   1 "Windows 구 hub /boards 404"           m_old_hub
    fxrun plugin    1 "Windows plugin 버전 불일치"           m_plugin
    fxrun integrity 1 "Windows integrity FAIL"               m_integrity
    fxrun clone     1 "Windows clone_version 불일치"         m_clone
    fxrun p1-fail   1 "Windows P1 FAIL"                      m_p1
    fxrun win-symlink 1 "Windows symlink-support FAIL(예외 없음)" m_symlink
    fxrun no-shot   1 "Windows hub 홈 캡처 없음"             m_shot
    FX_HOSTS="fx-m fx-l" fxrun no-win 4 "Windows 미검증(OS 누락)" ""
    fxrun skip-p1   4 "P1 생략(우회)"                        "" --skip-p1
    [ "$bad" = 0 ] && echo "✅ fixture 전부 기대대로 — FAIL 경로 7종 rc=1 · 미충족 2종 rc=4 · 대조군 rc=0" | tee -a "$FLOG" || echo "❌ 기대와 다른 fixture 가 있다 — 판정식 결함" | tee -a "$FLOG"
    exit "$bad"
fi

kv() { awk -v k="$2" '$1=="FPMR"{for(i=2;i<=NF;i++) if(index($i,k"=")==1){print substr($i,length(k)+2); exit}}' "$1" 2>/dev/null; }

probe_local() {   # ④ 만 — fixture 용. 원격 페이로드와 같은 판정식
    local base="$1" log="$EV/state-local.log" h b
    h=$(curl -s -o /dev/null -m 8 -w '%{http_code}' "$base/healthz" 2>/dev/null || echo 000)
    b=$(curl -s -o /dev/null -m 8 -w '%{http_code}' "$base/boards" 2>/dev/null || echo 000)
    { echo "FPMR host=local-probe os=$(uname -s)"; echo "FPMR plugin=$VER clone_version=$VER"; echo "FPMR integrity=PASS"; echo "FPMR healthz=$h boards=$b"; } > "$log"
}

run_host() {   # $1 = host[:win]
    local spec="$1" h="${1%%:*}" log="$EV/state-${1%%:*}.log" rc
    if [ "$spec" != "$h" ] && [ "${spec#*:}" = "win" ]; then
        ssh "$h" "$WIN_BASH -l -s -- $PORT" < "$PAYLOAD" 2>&1 | remote_log_filter > "$log"
        rc=${PIPESTATUS[0]}
    else
        ssh -x "$h" "export PATH=\$HOME/.local/bin:/opt/homebrew/bin:\$PATH; bash -s -- $PORT" < "$PAYLOAD" 2>&1 | remote_log_filter > "$log"
        rc=${PIPESTATUS[0]}
    fi
    remote_log_annotate "$log"   # Issue663_2 — 원격 환경 결함을 숨기지 않고 FPMR 줄로
    echo "FPMR ssh_rc=$rc" >> "$log"
}

prop_fail=0
if [ -n "$PROBE" ]; then
    probe_local "$PROBE"; HOSTS=(local); SKIP_P1=1; SKIP_SHOTS=1   # fixture 전용 — ④ 만 본다
else
    if [ ${#HOSTS[@]} -eq 0 ]; then _hl="$(consumer_hosts)" || { echo "❌ 소비자 호스트 해석 실패 — 위 사유 확인 또는 --host 로 지정" >&2; exit 2; }; while IFS= read -r _h; do [ -n "$_h" ] && HOSTS+=("$_h"); done <<< "$_hl"; fi
    if [ "$JUDGE_ONLY" = 1 ]; then
        echo "▶ ship-verify (judge-only) — $TAG · 머신 ${HOSTS[*]} · 증거 $EV"
    else
        if [ "$PROPAGATE" = 1 ]; then   # Issue613 c — ①재설치·②hub 재기동을 표준 명령 호출로 결합
            echo "▶ 전파(표준 명령) — fpm-consumer-propagate.sh"
            ph=(); for s in "${HOSTS[@]}"; do ph+=(--host "$s"); done
            bash "$HERE/fpm-consumer-propagate.sh" --tag "$TAG" --out "$OUT" --port "$PORT" "${ph[@]}" || prop_fail=1
        fi
        echo "▶ ship-verify — $TAG · 머신 ${HOSTS[*]} · 증거 $EV"
        for s in "${HOSTS[@]}"; do run_host "$s" & done
        wait
    fi
fi

# ⑤ P1 판정 — <out>/post-<host>.log. 출력: P1_V(PASS|FAIL|skip) P1_N(FAIL 수 또는 사유)
#   OS 별 예외 없음 (Issue663_6 · D4 «Windows 에서 안 되면 기능 미성립») — 종전 jpc1 symlink-support 예외(Issue609)는
#   케이스가 «추적 심링크 0건이면 ok» 로 고쳐져(tdd/cases/windows.yml symlink-support) 근거가 사라졌다. Windows 의 FAIL 도 그대로 FAIL 이다.
p1_judge() {   # $1 host
    local log="$OUT/post-$1.log" n=0 tdd sf
    P1_V=PASS; P1_N=0
    if [ "$SKIP_P1" = 1 ]; then P1_V=skip; P1_N=-; return; fi
    [ -f "$log" ] || { P1_V=FAIL; P1_N="로그없음"; return; }
    n=$(sed 's/\x1b\[[0-9;]*m//g' "$log" | awk '/^  ❌ /{c++} END{print c+0}')
    tdd=$(kv "$log" tdd_rc); sf=$(kv "$log" sandbox_fail)
    [ -n "$tdd" ] || n=$((n + 1))                                  # TDD 가 끝까지 안 돈 로그
    if [ -n "$sf" ]; then n=$((n + sf)); else n=$((n + 1)); fi    # 샌드박스 단계 미도달
    grep -q "FPMR clone=fail" "$log" && n=$((n + 1))
    if [ -n "$tdd" ] && [ "$tdd" != 0 ] && [ "$n" = 0 ]; then n=1; fi   # 실패인데 항목명을 못 찾음
    P1_N="$n"
    [ "$n" = 0 ] || P1_V=FAIL
}

# ⑦ OS 계열 — uname -s 값을 mac|linux|win|? 로. Windows 는 빌드 번호(MINGW64_NT-10.0-<build>)로 10·11 을 가른다(11 = 22000 이상)
#    D4 판정 단일 지점은 scripts/os-matrix.py win_d4_native(MINGW·MSYS + NT-10.0 + build ≥ 10240) — 여기는 같은 기준의 고지용 사본
os_class() {
    case "$1" in
        Darwin*) echo mac ;; Linux*) echo linux ;;
        MINGW*|MSYS*|CYGWIN*) echo win ;; *) echo "?" ;;
    esac
}
win_build() { local b="${1##*-}"; case "$b" in ''|*[!0-9]*) echo 0 ;; *) echo "$b" ;; esac; }

fail=0; partial=0; WHY=(); NOTE=(); seen_mac=0; seen_linux=0; seen_win=0
SUM="$EV/ship-verify_$VER.md"
{
    echo "---"
    echo "name: ship-verify_$VER"
    echo "description: \"출고 $TAG 소비자 3대 실기동 검증 — 설치 버전·무결성·healthz·boards (scripts/fpm-ship-verify.sh, Issue609)\""
    echo "date: $(date +%Y.%m.%d)"
    echo "---"
    echo
    echo "| 머신 | OS | plugin | clone | 무결성 | healthz | boards | P1(FAIL) | 캡처 | 판정 |"
    echo "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |"
    for s in "${HOSTS[@]}"; do
        h="${s%%:*}"; log="$EV/state-$h.log"
        pl=$(kv "$log" plugin); cv=$(kv "$log" clone_version); ig=$(kv "$log" integrity)
        hz=$(kv "$log" healthz); bd=$(kv "$log" boards); os=$(kv "$log" os)
        v=PASS
        [ "$pl" = "$VER" ] || v=FAIL
        [ "$cv" = "$VER" ] || v=FAIL    # Issue613: clone 이 출고 버전이 아니면 hub 는 구 코드를 서빙한다
        [ "$ig" = PASS ] || v=FAIL
        [ "$hz" = 200 ] && [ "$bd" = 200 ] || v=FAIL
        p1_judge "$h"; [ "$P1_V" = FAIL ] && v=FAIL
        case "$(os_class "$os")" in
            mac) seen_mac=1 ;; linux) seen_linux=1 ;;
            win) seen_win=1; wb=$(win_build "$os")
                 case "$os" in
                     MINGW*|MSYS*)
                         if [ "$wb" -ge 22000 ]; then :
                         elif [ "$wb" -ge 10240 ]; then NOTE+=("$h 은 Windows 10(build $wb) — D4 근거 인정(사람 결정 2026-10-30, plan Q2 개정)")
                         else NOTE+=("$h 은 Windows 10 미만(build $wb) — D4 근거 불인정"); fi ;;
                     *) NOTE+=("$h 은 비네이티브(${os%%_*}) Windows — D4 근거 불인정") ;;
                 esac ;;
        esac
        if [ "$SKIP_SHOTS" = 1 ]; then sh_v=skip
        elif [ -s "$EV/shots/hub-$h.png" ]; then sh_v=있음
        else sh_v=없음; v=FAIL; fi
        [ "$v" = PASS ] || fail=1
        echo "| $h | ${os:-?} | ${pl:-?} | ${cv:-?} | ${ig:-?} | ${hz:-?} | ${bd:-?} | $P1_V($P1_N) | $sh_v | $v |"
    done
    echo
    [ "$prop_fail" = 0 ] || echo "* ⚠️ 소비자 전파(--propagate) 실패 머신이 있다 — evidence/propagate-<host>.log"
    # ⑦ 출고 판정 — 3 OS 각 1대 이상 · 생략 0 (Issue663_6). 검사한 머신이 전부 PASS 여도 이것이 비면 출고 «완료» 가 아니다
    [ "$seen_mac" = 1 ]   || WHY+=("macOS 머신 없음")
    [ "$seen_linux" = 1 ] || WHY+=("Linux 머신 없음")
    [ "$seen_win" = 1 ]   || WHY+=("Windows 머신 없음 — Windows 미검증은 출고 차단")
    [ "$SKIP_P1" = 1 ]    && [ -z "$PROBE" ] && WHY+=("--skip-p1 (P1 생략)")
    [ "$SKIP_SHOTS" = 1 ] && [ -z "$PROBE" ] && WHY+=("--skip-shots (캡처 생략)")
    [ -n "$PROBE" ]       && WHY+=("--local-probe (④ 만 본 fixture 판정)")
    [ ${#WHY[@]} -eq 0 ] || partial=1
    for w in "${WHY[@]+"${WHY[@]}"}"; do echo "* ⛔ 출고 판정 미충족: $w"; done
    for w in "${NOTE[@]+"${NOTE[@]}"}"; do echo "* ⚠️ $w"; done
    if [ "$fail" = 1 ]; then echo "**FAIL 있음 — 출고를 «완료» 로 닫지 않는다 (Issue609)**"
    elif [ "$partial" = 1 ]; then echo "**검사한 머신은 PASS — 출고 판정 미충족(위 ⛔), 출고를 «완료» 로 닫지 않는다 (Issue663_6)**"
    else echo "**전 머신 PASS · 3 OS 출고 판정 PASS**"; fi
} > "$SUM"
cat "$SUM"
[ "$prop_fail" = 0 ] || fail=1
[ "$fail" = 1 ] && exit 1
[ "$partial" = 1 ] && exit 4
exit 0
