#!/usr/bin/env bash
# fpm-precheck.sh — 설치 사전조건 검사기 (Issue663_8 · plan PW-5) · source 또는 CLI
#
# 왜: Windows 설치 실패는 «설치는 성공, 기능은 죽음» 으로 나타났다 — CRLF 로 shebang 파손(W1), MS Store `python3`
#   스텁(W4), 3.14 미달 인터프리터의 침묵 TypeError. 설치가 끝난 뒤가 아니라 **설치 전에** 멈추고 해결 명령 1줄을 낸다.
#
# 검사 (OS 가 아니라 도구 가용성으로 판정 — windows-port 원칙 3-1)
#   shell     Windows 계열이면 Git Bash(MINGW·MSYS)여야 한다 — Cygwin 은 경로·권한 의미가 달라 ⛔
#   autocrlf  Windows 계열에서 core.autocrlf=true 면 ⛔(다음 clone 이 CRLF) · 저장소의 sh/*.sh 에 CR 이 있으면 ⛔(이미 파손)
#   python    sh/fbot-python.sh 해석 — 후보 전멸 ⛔ · 3.14 미달은 기본 ⚠️(FBOT_PY_ENFORCE=1 이면 ⛔ — 소비자 호스트에 3.14 를 깐 뒤 켠다)
#   bash      macOS 한정 — PATH 의 bash 가 3.x 면 ⚠️(board supervisor 는 bash 4+ 전제 · 설치는 막지 않는다, Issue665)
#   stub      PATH 의 `python3` 가 실행되지 않는 스텁이면 ⚠️(해석기가 건너뛰지만 맨 python3 를 부르는 사용자 명령은 죽는다)
#
# 사용: bash sh/fpm-precheck.sh [<repo>]     (sh/install.sh 가 맨 앞에서 부른다)
#   source 후 fpm_precheck [<repo>] — 출력: 항목별 ✅/⚠️/⛔ 1줄 + ⛔ 마다 «해결: <명령>» 1줄
# rc: 0 통과(경고 포함) · 1 정지(⛔ 1건 이상)

_PC_HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"

fpm_precheck() {
    local repo="${1:-$(cd "$_PC_HERE/.." && pwd)}" os stop=0 win=0 ac f crf=""
    os="$(uname -s 2>/dev/null || echo unknown)"
    _pc_ok()   { printf '  ✅ %-9s %s\n' "$1" "$2"; }
    _pc_warn() { printf '  ⚠️  %-9s %s\n' "$1" "$2"; [ -n "${3:-}" ] && printf '     해결: %s\n' "$3"; return 0; }
    _pc_stop() { printf '  ⛔ %-9s %s\n     해결: %s\n' "$1" "$2" "$3"; stop=1; }
    echo "[fpm] 설치 사전조건 — $os"

    case "$os" in
        MINGW*|MSYS*) win=1; _pc_ok shell "Git Bash ($os)" ;;
        CYGWIN*)      win=1; _pc_stop shell "Cygwin 은 지원하지 않는다 ($os)" "Git for Windows 설치 후 Git Bash 에서 실행: winget install Git.Git" ;;
        *)            _pc_ok shell "$os" ;;
    esac

    if [ "$win" = 1 ]; then
        ac="$(git -C "$repo" config --get core.autocrlf 2>/dev/null || true)"
        if [ "$ac" = true ]; then
            _pc_stop autocrlf "core.autocrlf=true — 체크아웃이 .sh 를 CRLF 로 바꿔 shebang 이 깨진다(W1)" \
                "git config --global core.autocrlf input  (그 뒤 저장소를 다시 clone)"
        else
            _pc_ok autocrlf "core.autocrlf=${ac:-미설정}"
        fi
    fi
    for f in "$repo"/sh/*.sh; do
        [ -f "$f" ] || continue
        if LC_ALL=C grep -q $'\r' "$f" 2>/dev/null; then crf="${f#"$repo"/}"; break; fi
    done
    if [ -n "$crf" ]; then
        _pc_stop lf "$crf 에 CR(CRLF) 이 있다 — 이 체크아웃은 이미 파손됐다(W1)" \
            "git config --global core.autocrlf input && 저장소를 지우고 다시 clone"
    else
        _pc_ok lf "sh/*.sh 줄바꿈 LF"
    fi

    # shellcheck source=fbot-python.sh
    . "$_PC_HERE/fbot-python.sh"
    local fix_py
    case "$os" in
        Darwin*) fix_py="brew install python@3.14" ;;
        MINGW*|MSYS*|CYGWIN*) fix_py="winget install Python.Python.3.14  (또는 FBOT_PYTHON=<python.exe 경로>)" ;;
        *) fix_py="uv python install 3.14  (또는 배포판 패키지 python3.14 · FBOT_PYTHON=<경로>)" ;;
    esac
    fbot_resolve_python; local prc=$?
    if [ "$prc" = 1 ]; then
        _pc_stop python "실행되는 python 후보가 없다${FBOT_PY_REJECT:+ — 탈락: $FBOT_PY_REJECT}" "$fix_py"
    elif [ "$prc" = 2 ]; then
        _pc_stop python "${FBOT_PY_WARN:-python 기준 미달} (FBOT_PY_ENFORCE=1)" "$fix_py"
    elif [ "${FBOT_PY_BELOW:-0}" = 1 ]; then
        _pc_warn python "${FBOT_PY_WARN:-기준 미달} — 지금은 경고, 3.14 설치 후 FBOT_PY_ENFORCE=1 로 정지 전환" "$fix_py"
    else
        _pc_ok python "${FBOT_PY_DISPLAY:-${FBOT_PY_ARGV[*]}}"
    fi

    if [ "$os" = Darwin ]; then
        local bv
        bv="$(bash -c 'echo "${BASH_VERSINFO[0]}"' 2>/dev/null || true)"
        case "$bv" in
            ''|*[!0-9]*) ;;
            [0-3]) _pc_warn bash "PATH 의 bash 가 ${bv}.x(macOS 기본 3.2) — board(supervisor)는 bash 4+ 가 필요해 사용할 수 없다(설치는 계속)" \
                "brew install bash  (그 뒤 PATH 앞에 /opt/homebrew/bin)" ;;
            *) _pc_ok bash "bash ${bv}.x (board 사용 가능)" ;;
        esac
    fi

    local p3
    p3="$(command -v python3 2>/dev/null || true)"
    if [ -n "$p3" ] && ! python3 -c 'import sys' >/dev/null 2>&1; then
        _pc_warn stub "PATH 의 python3($p3)가 실행되지 않는다(MS Store 스텁 등) — fpm 은 건너뛰지만 맨 python3 명령은 죽는다" \
            "설정 > 앱 > 고급 앱 설정 > 앱 실행 별칭 에서 python3 끄기"
    fi

    if [ "$stop" = 1 ]; then echo "[fpm] ⛔ 사전조건 미충족 — 설치를 시작하지 않는다 (위 «해결» 을 실행한 뒤 다시)"; return 1; fi
    return 0
}

if [ "${BASH_SOURCE[0]:-$0}" = "$0" ]; then fpm_precheck "$@"; exit $?; fi
