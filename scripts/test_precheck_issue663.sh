#!/usr/bin/env bash
# test_precheck_issue663.sh — 설치 사전조건 검사기 회귀 (Issue663_8 · plan PW-5)
#
# 검사 대상: sh/fpm-precheck.sh (판정) + sh/install.sh (배선)
#   격리: 매 케이스 임시 repo(sh/ 사본) + 스텁 PATH(uname·git·python 계열만 가짜, 나머지는 실물 링크) + 빈 HOME
#   — 실 호스트의 python3.14·autocrlf 설정이 판정에 새지 않는다.
#
# 실행: bash scripts/test_precheck_issue663.sh   (rc 0 = 전부 PASS)
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PC="$REPO/sh/fpm-precheck.sh"
REALBASH="$(command -v bash)"
T="$(mktemp -d "${TMPDIR:-/tmp}/pc663.XXXXXX")"
trap 'rm -rf "$T"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; [ -n "${2:-}" ] && printf '%s\n' "$2" | sed 's/^/       | /'; }

# python 스텁 — `-c <code>` 만 해석. PYV 빈 값 = 실행 불가(MS Store 스텁, rc 49)
mkpy() { # <경로> <버전|"">
    cat > "$1" <<EOF
#!/bin/bash
[ -z "$2" ] && exit 49
while [ \$# -gt 0 ] && [ "\$1" != "-c" ]; do shift; done
case "\${2:-}" in *version_info*) echo "$2" ;; esac
exit 0
EOF
    chmod +x "$1"
}

# 케이스 실행: run <이름> <OS> <autocrlf|""> <py 사양> [CR] — 결과는 OUT·RC
#   py 사양: "python3=3.14" "python3=3.11" "python3=stub" "python3=stub py=3.14" "none"
run() {
    local name="$1" os="$2" ac="$3" pyspec="$4" cr="${5:-}" d="$T/$1" spec k v t
    mkdir -p "$d/repo/sh" "$d/bin" "$d/home"
    cp "$REPO/sh/fpm-precheck.sh" "$REPO/sh/fbot-python.sh" "$d/repo/sh/"
    printf '#!/bin/sh\necho ok\n' > "$d/repo/sh/sample.sh"
    [ "$cr" = CR ] && printf '#!/bin/sh\r\necho ok\r\n' > "$d/repo/sh/sample.sh"
    for t in bash dirname grep sed cat mkdir; do ln -sf "$(command -v "$t")" "$d/bin/$t"; done
    printf '#!/bin/bash\necho "%s"\n' "$os" > "$d/bin/uname"
    if [ -n "$ac" ]; then printf '#!/bin/bash\necho "%s"\n' "$ac" > "$d/bin/git"
    else printf '#!/bin/bash\nexit 1\n' > "$d/bin/git"; fi
    chmod +x "$d/bin/uname" "$d/bin/git"
    if [ -n "${BASHV:-}" ]; then  # PATH 의 bash 를 «메이저 BASHV» 로 답하는 스텁으로 교체 — 실행은 REALBASH 로 (Issue665)
        rm -f "$d/bin/bash"; printf '#!/bin/sh\necho %s\n' "$BASHV" > "$d/bin/bash"; chmod +x "$d/bin/bash"
    fi
    for spec in $pyspec; do
        [ "$spec" = none ] && continue
        k="${spec%%=*}"; v="${spec#*=}"; [ "$v" = stub ] && v=""
        mkpy "$d/bin/$k" "$v"
    done
    OUT="$(env -i HOME="$d/home" PATH="$d/bin" ${ENFORCE:+FBOT_PY_ENFORCE=1} \
        "$REALBASH" "$d/repo/sh/fpm-precheck.sh" "$d/repo" 2>&1)"; RC=$?
}
expect() { # <라벨> <기대 rc> <포함 문자열...>
    local label="$1" want="$2" s miss=""; shift 2
    for s in "$@"; do printf '%s' "$OUT" | grep -qF -- "$s" || miss+=" «${s}»"; done
    if [ "$RC" = "$want" ] && [ -z "$miss" ]; then ok "$label"
    else bad "$label (rc=$RC 기대 $want${miss:+ · 누락${miss}})" "$OUT"; fi
}
absent() { # <라벨> <없어야 할 문자열>
    if printf '%s' "$OUT" | grep -qF -- "$2"; then bad "$1" "$OUT"; else ok "$1"; fi
}

echo "[test_precheck_issue663]"
[ -f "$PC" ] || { bad "0 sh/fpm-precheck.sh 존재"; echo "결과: PASS $PASS / FAIL $FAIL"; exit 1; }

run mac-ok Darwin "" "python3=3.14"
expect "1 mac 3.14 → rc 0 · ✅ python" 0 "✅ python" "✅ lf"
absent "1 mac 은 autocrlf 를 묻지 않는다" "autocrlf"

run cyg CYGWIN_NT-10.0 "" "python3=3.14"
expect "2 Cygwin → ⛔ shell · Git Bash 안내 · rc 1" 1 "⛔ shell" "winget install Git.Git" "설치를 시작하지 않는다"

run ac-true MINGW64_NT-10.0-22631 true "python3=3.14"
expect "3 Windows autocrlf=true → ⛔ · input 안내 · rc 1" 1 "⛔ autocrlf" "git config --global core.autocrlf input"

run ac-input MINGW64_NT-10.0-22631 input "python3=3.14"
expect "4 Windows autocrlf=input → ✅ · rc 0" 0 "✅ autocrlf" "core.autocrlf=input" "Git Bash"

run crlf MSYS_NT-10.0 input "python3=3.14" CR
expect "5 sh/*.sh 에 CR → ⛔ lf · 재clone 안내 · rc 1" 1 "⛔ lf" "sh/sample.sh" "다시 clone"

run crlf-mac Darwin "" "python3=3.14" CR
expect "5 CR 파손은 OS 무관 ⛔(mac 도)" 1 "⛔ lf"

run nopy-win MINGW64_NT-10.0-22631 input "python3=stub"
expect "6 Windows python 전멸(스토어 스텁뿐) → ⛔ · winget Python 3.14 · rc 1" 1 \
    "⛔ python" "winget install Python.Python.3.14" "python3(실행 불가)"
expect "6 스텁 python3 → ⚠️ stub · 앱 실행 별칭 안내" 1 "⚠️  stub" "앱 실행 별칭"

run nopy-linux Linux "" "none"
expect "6 Linux python 없음 → ⛔ · uv python install 3.14" 1 "⛔ python" "uv python install 3.14"

run nopy-mac Darwin "" "none"
expect "6 mac python 없음 → ⛔ · brew install python@3.14" 1 "⛔ python" "brew install python@3.14"

run old Linux "" "python3=3.11"
expect "7 3.11 미달 → 기본 ⚠️ · rc 0(설치 계속)" 0 "⚠️  python" "3.11" "FBOT_PY_ENFORCE=1"
absent "7 미달 경고만이면 정지 문구 없음" "설치를 시작하지 않는다"

ENFORCE=1 run old-enf Linux "" "python3=3.11"
expect "7 3.11 + FBOT_PY_ENFORCE=1 → ⛔ · rc 1" 1 "⛔ python" "uv python install 3.14"

run stub-py MINGW64_NT-10.0-22631 input "python3=stub py=3.14"
expect "8 스텁 python3 + py -3 3.14 → rc 0 · ✅ python(py -3) · ⚠️ stub" 0 "✅ python" "py -3" "⚠️  stub"

# 10 macOS bash 3.2 — board supervisor 는 bash 4+ 전제 (Issue665). 경고만, 설치는 막지 않는다(rc 불변)
BASHV=3 run mac-bash3 Darwin "" "python3=3.14"
expect "10 mac PATH bash 3 → rc 0 · ⚠️ bash · board 불가 · brew install bash" 0 "⚠️  bash" "board" "brew install bash"
absent "10 bash 3 경고만이면 정지 문구 없음" "설치를 시작하지 않는다"

BASHV=5 run mac-bash5 Darwin "" "python3=3.14"
expect "10 mac PATH bash 5 → rc 0 · ✅ bash" 0 "✅ bash"
absent "10 bash 4+ 면 경고 없음" "brew install bash"

BASHV=3 run linux-bash3 Linux "" "python3=3.14"
absent "10 bash 안내는 macOS 한정(Linux 는 묻지 않는다)" "bash"

BASHV=3 run mac-bash3-cr Darwin "" "python3=3.14" CR
expect "10 bash 경고는 다른 ⛔ 판정을 바꾸지 않는다(CR → rc 1)" 1 "⛔ lf" "⚠️  bash"

# 9 배선 — install.sh 가 매니페스트 로드 전에 부르고, 실패면 멈춘다. 우회 변수 없음
INST="$REPO/sh/install.sh"
call_ln="$(grep -n '^fpm_precheck "\$REPO_DIR" || exit 1$' "$INST" | head -1 | cut -d: -f1)"
mani_ln="$(grep -n '^source "\$MANIFEST"' "$INST" | head -1 | cut -d: -f1)"
if [ -n "$call_ln" ] && [ -n "$mani_ln" ] && [ "$call_ln" -lt "$mani_ln" ]; then ok "9 install.sh: fpm_precheck || exit 1 이 매니페스트 로드보다 먼저"
else bad "9 install.sh 배선 (call=$call_ln manifest=$mani_ln)"; fi
if grep -nE 'PRECHECK_(SKIP|OFF|BYPASS)|--no-precheck' "$INST" "$PC" >/dev/null; then bad "9 우회 변수·플래그 없음"
else ok "9 우회 변수·플래그 없음"; fi

echo
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" = 0 ]
