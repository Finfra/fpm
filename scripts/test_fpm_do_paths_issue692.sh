#!/bin/bash
# test_fpm_do_paths_issue692.sh — Issue692 P1·P8 회귀 테스트 (fpm-do 경로 단일 해석 · Windows HOME)
#
# 왜: fpm-do 는 `$HOME/_git/___pm/projects`·`$HOME/.claude/hooks/*`·`/opt/homebrew/bin/tmux` 를 기본값으로 박아 둬
#   저작 머신(jm4) 밖에서는 «prj N not found» 로 멈춘다. 2026-11-01 jpc1(Windows·fpm 소비자) 실측:
#   FPM_BASE=/c$HOME/_git/fpm 인데 `fpm-do --status 1` → «ERROR: prj 1 not found», MSYS2 zsh 의 HOME 은
#   /home/nowage(USERPROFILE 아님)라 ~/.claude 를 못 찾는다.
#
#   T1 PM_BASE — PM_DO_PM_BASE 없고 FPM_BASE 있으면 $FPM_BASE/projects 에서 prj 를 찾는다
#   T2 hooks — FPM_HOOKS_DIR 를 주면 lib/py-resolve.sh 를 그 폴더에서 읽는다
#   T3 hooks — env 없고 스크립트가 플러그인 번들 안(bin/fpm-do · ../.claude-plugin/plugin.json)이면 ../hooks 를 읽는다
#   T3b hooks — 번들 표지가 없으면 스크립트 옆 ../hooks 가 있어도 쓰지 않는다(~/.bin/../hooks 오인 금지)
#   T4 tmux — FPM_TMUX_BIN 없으면 PATH 의 tmux 를 쓴다(/opt/homebrew 고정 아님)
#   T5 위임 로그 — PM_DO_LOG 없고 ~/_git/___common 이 없으면 로그 폴더를 만들지 않는다(타 prj 경로 생성 금지)
#   T6 정적 — MSYS·Cygwin 에서 HOME 이 USERPROFILE 과 갈리면 맞추는 분기가 있다 (동작은 jpc1 실측)
#   T7 회귀 — 저작 머신 기본(env 없음·HOME 실물)에서 --help rc0
#   T8 정적 — print 모드 몸체 줄은 stdin 을 /dev/null 로 받는다(Windows tmux pane 의 네이티브 claude 3초 대기·입력 삼킴)
#   T9 계약 — 소비자 저장소(Issue.md 없음)에서 Issue 번호가 든 동기 지시는 «판정 불가» rc≠0 으로 fail-loud 한다.
#      jpc1 실측(2026-11-01): 지시문의 `Issue692` 가 감시 대상이 돼 소비자 repo 에서 rc=4. 이것을 우연이 아니라 계약으로 고정한다.
#      T9a 번호 지시 + 원장 없음 → rc≠0 · 「판정 불가」·`Issue.md` 사유 출력 (단, 워커 기동까지는 갔다 — fixture 건전성)
#      T9b 번호 없는 자유 지시 → 이 판정에 걸리지 않는다(감시 번호 없음)
#      T9c 대조군 — 원장이 있으면(대상 번호만 없음) «판정 불가» 가 아니다 → 사유가 원장 부재임을 가른다
#
# 대상: FPM_DO_UNDER_TEST (기본 ~/.bin/fpm-do — Issue690 Q1: 원본은 ~/.bin)
# 실행: bash scripts/test_fpm_do_paths_issue692.sh
set -u

FD="${FPM_DO_UNDER_TEST:-$HOME/.bin/fpm-do}"
ZSH_BIN="${FPM_DO_ZSH:-$(command -v zsh)}"
SB="$(mktemp -d "${TMPDIR:-/tmp}/fpm-do-paths.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }

echo "[test_fpm_do_paths_issue692] 대상: $FD"
[ -f "$FD" ] || { echo "  SKIP fpm-do 없음"; echo "결과: PASS=0 FAIL=0 (skip)"; exit 0; }
[ -n "$ZSH_BIN" ] || { echo "  SKIP zsh 없음"; echo "결과: PASS=0 FAIL=0 (skip)"; exit 0; }

# 공통 fixture — 빈 HOME · FPM_BASE 대장 · 가짜 tmux
EH="$SB/home"; mkdir -p "$EH"
FB="$SB/fpmbase"; mkdir -p "$FB/projects" "$SB/prj7"
echo "$SB/prj7" > "$FB/projects/7"
FAKEBIN="$SB/fakebin"; mkdir -p "$FAKEBIN"
cat > "$FAKEBIN/tmux" <<EOF
#!/bin/sh
echo "\$@" >> "$SB/tmux.calls"
exit 0
EOF
chmod +x "$FAKEBIN/tmux"
mkhooks() {  # mkhooks <dir> <marker> — lib/py-resolve.sh 를 source 하면 marker 를 만든다
    mkdir -p "$1/lib"
    printf 'touch "%s"\npy_resolve() { return 1; }\n' "$2" > "$1/lib/py-resolve.sh"
}
run_fd() {  # run_fd <fd 경로> <args...> — 빈 HOME·좁힌 env
    env -i PATH="$FAKEBIN:/usr/bin:/bin:/usr/sbin:/sbin" HOME="$EH" TERM=dumb FPM_RUNNER=tmux "${EXTRA[@]}" \
        "$ZSH_BIN" "$@" 2>&1
}

# ── T1 ──
EXTRA=(FPM_BASE="$FB")
out="$(run_fd "$FD" --status 7)"
case "$out" in *"not found"*) fail "T1 FPM_BASE/projects 미사용: $(echo "$out" | head -2)" ;; *) ok "T1 \$FPM_BASE/projects 에서 prj 7 해석" ;; esac

# ── T2 ──
mkhooks "$SB/hk2" "$SB/t2.marker"
EXTRA=(FPM_HOOKS_DIR="$SB/hk2")
run_fd "$FD" --help >/dev/null
[ -e "$SB/t2.marker" ] && ok "T2 FPM_HOOKS_DIR/lib/py-resolve.sh 사용" || fail "T2 FPM_HOOKS_DIR 무시"

# ── T3 ──
mkdir -p "$SB/plug/bin"; cp "$FD" "$SB/plug/bin/fpm-do"; mkhooks "$SB/plug/hooks" "$SB/t3.marker"
mkdir -p "$SB/plug/.claude-plugin"; echo '{"name":"fpm-core"}' > "$SB/plug/.claude-plugin/plugin.json"
EXTRA=()
run_fd "$SB/plug/bin/fpm-do" --help >/dev/null
[ -e "$SB/t3.marker" ] && ok "T3 스크립트 옆 ../hooks(번들 레이아웃) 사용" || fail "T3 번들 레이아웃 hooks 무시"
mkdir -p "$SB/loose/bin"; cp "$FD" "$SB/loose/bin/fpm-do"; mkhooks "$SB/loose/hooks" "$SB/t3b.marker"
run_fd "$SB/loose/bin/fpm-do" --help >/dev/null
[ ! -e "$SB/t3b.marker" ] && ok "T3b 번들 표지 없는 ../hooks 무시" || fail "T3b 번들 아닌 ../hooks 를 읽음"

# ── T4 ──
rm -f "$SB/tmux.calls"
EXTRA=(FPM_BASE="$FB")
run_fd "$FD" --status 7 >/dev/null
[ -s "$SB/tmux.calls" ] && ok "T4 PATH 의 tmux 사용" || fail "T4 PATH tmux 미사용(/opt/homebrew 고정?)"

# ── T5 ──
grep -n 'DELEG_LOG=' "$FD" | head -3 > "$SB/t5"
if grep -q '___common' "$SB/t5" && grep -qE -- '-d "?\$HOME/_git/___common' "$FD"; then
    ok "T5 ___common 부재 시 위임 로그 생략 분기"
else
    fail "T5 ___common 존재 확인 없이 mkdir -p (소비자 HOME 에 타 prj 경로 생성)"
fi

# ── T6 ──
if grep -q 'USERPROFILE' "$FD" && grep -qE 'msys|cygwin' "$FD"; then
    ok "T6 MSYS·Cygwin HOME 보정 분기"
else
    fail "T6 Windows HOME 보정 없음 (MSYS2 zsh HOME=/home/<u>)"
fi

# ── T7 ──
out="$("$ZSH_BIN" "$FD" --help 2>&1)"; rc=$?
[ "$rc" = 0 ] && ok "T7 저작 환경 --help rc0" || fail "T7 --help rc=$rc: $(echo "$out" | head -2)"

# ── T8 ──
line="$(awk '/^free_run_line\(\) \{/{p=1} p&&/print -r --/{print; exit}' "$FD")"
case "$line" in *"--output-format json < /dev/null"*) ok "T8 print 모드 stdin </dev/null" ;; *) fail "T8 print 모드 stdin 미차단: $line" ;; esac

# ── T9 — 소비자 저장소 원장 부재 계약 ──
# 동기 모드는 워커를 띄운 뒤 감시하므로 기동 경로 전체(HR 게이트·perm 플래그·tmux)가 fixture 에 필요하다.
#   hooks fixture: 빈 fbot-org.py(perm 플래그 = 빈 값) + py-resolve.sh(테스트 인터프리터 고정 — Windows python3 스토어 스텁 회피)
#   인터프리터 해석은 맨 python3 가 아니라 sh/fbot-python.sh (재생목록 #105 래칫)
T9_PY=""
T9_HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." 2>/dev/null && pwd)"
if [ -f "$T9_HERE/sh/fbot-python.sh" ]; then
    # shellcheck disable=SC1091
    . "$T9_HERE/sh/fbot-python.sh" 2>/dev/null && fbot_resolve_python >/dev/null 2>&1 && T9_PY="${FBOT_PY_PATH:-}"
fi
HK9="$SB/hk9"; mkdir -p "$HK9/lib"
: > "$HK9/fbot-org.py"
printf 'py_resolve() { PY_RESOLVE_PATH="%s"; return 0; }\n' "$T9_PY" > "$HK9/lib/py-resolve.sh"
printf '#!/bin/sh\nshift\nexec "$@"\n' > "$FAKEBIN/timeout"; chmod +x "$FAKEBIN/timeout"
# 가짜 tmux 는 capture-pane 에 프롬프트를 돌려줘야 «창 셸 준비» 대기가 즉시 끝난다
cat > "$FAKEBIN/tmux" <<EOF
#!/bin/sh
echo "\$@" >> "$SB/tmux.calls"
case "\$1" in capture-pane) echo '\$ ';; esac
exit 0
EOF
run_sync() {  # run_sync <지시> — 동기(기본) 모드. 출력은 stdout, rc 는 호출자가 $? 로
    env -i PATH="$FAKEBIN:/usr/bin:/bin:/usr/sbin:/sbin" HOME="$EH" TERM=dumb FPM_RUNNER=tmux \
        FPM_BASE="$FB" FPM_HOOKS_DIR="$HK9" FPM_DO_SHELL_READY_SECS=3 FPM_DO_TIMEOUT_BIN="$FAKEBIN/timeout" \
        PM_DO_FREE_DIR="$SB/free" PM_DO_AUTO_YES=1 PM_DO_TIMEOUT=4 PM_DO_POLL_INTERVAL=1 \
        "$ZSH_BIN" "$FD" 7 "$1" 2>&1
}
if [ -z "$T9_PY" ]; then
    fail "T9 테스트 인터프리터 해석 실패(sh/fbot-python.sh) — fixture 불가"
else
    out="$(run_sync "Issue692 를 해결하라")"; rc=$?
    if [ "$rc" != 0 ] && echo "$out" | grep -q '판정 불가' && echo "$out" | grep -q 'Issue.md' && echo "$out" | grep -q '위임 완료'; then
        ok "T9a 원장 없는 소비자 repo + Issue 번호 지시 → rc=$rc · «판정 불가» + Issue.md 사유"
    else
        fail "T9a rc=$rc (기대 ≠0, 판정 불가·Issue.md·위임 완료 출력): $(echo "$out" | tail -4 | tr '\n' '|')"
    fi

    out="$(run_sync "상태를 점검하라")"; rc=$?
    if echo "$out" | grep -q '감시 번호: prj7#Issue없음' && echo "$out" | grep -q '위임 완료' && ! echo "$out" | grep -q '판정 불가'; then
        ok "T9b Issue 번호 없는 자유 지시는 원장 판정에 걸리지 않음 (rc=$rc)"
    else
        fail "T9b 자유 지시가 원장 판정에 걸리거나 기동 실패 (rc=$rc): $(echo "$out" | tail -4 | tr '\n' '|')"
    fi

    printf '# Issue Management\n\n# 🚧 진행중\n\n# ✅ 완료\n\n## Issue1: 다른 이슈 (commit: abc1234) ✅\n' > "$SB/prj7/Issue.md"
    out="$(run_sync "Issue692 를 해결하라")"; rc=$?
    rm -f "$SB/prj7/Issue.md"
    if echo "$out" | grep -q '위임 완료' && ! echo "$out" | grep -q '판정 불가'; then
        ok "T9c 대조군 — 원장이 있으면 «판정 불가» 가 아니다(사유는 원장 부재, rc=$rc)"
    else
        fail "T9c 원장이 있는데도 판정 불가이거나 기동 실패 (rc=$rc): $(echo "$out" | tail -4 | tr '\n' '|')"
    fi
fi

echo "결과: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
