#!/bin/bash
# test_os_test_payload_issue688.sh — Issue688 회귀 테스트 (Req8 plan S0-d · B2)
#
# 묻는 것: scripts/os-test-payload.sh 가 zero-base 검증에서
#   ① 단계별 타임스탬프(M4 재료)를 남기는가 — `FPMT stage=<이름> start=<epoch> end=<epoch> elapsed=<초> cmds=<n>`,
#      마지막 `FPMT total … interventions=<n>` (개입 수는 3번째 인자, 기본 0)
#   ② 빈 HOME 등록 hook 스모크(scripts/hook-smoke-empty-home.py)를 검증 항목으로 돌리고 `FPMT hook_smoke=ok|FAIL|ERROR` 로 남기는가
#   ③ 기존 계약(FPMT 형식·install_rc·tdd_rc 등 줄)을 깨지 않고, 실패 판정이 나도 페이로드는 끝까지 간다(rc 0)
#   ④ bash 3.2 문법(/bin/bash -n)과 BSD/GNU date 차이(%N 금지)를 지킨다
#
# 격리: 빈 HOME(`~/.claude` 없음) + stub 명령(페이로드가 PATH 맨 앞에 붙이는 $HOME/.local/bin) + fixture clone
#   (git stub 이 네트워크 대신 fixture 를 복사). 실물 페이로드를 그대로 돈다(재구현 금지).
#   실 pkill·실 claude·실 GitHub 는 호출되지 않는다. hook-smoke 는 실물 스크립트를 fixture 에 복사해 돈다.
# 실행: bash scripts/test_os_test_payload_issue688.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
PAYLOAD="$REPO/scripts/os-test-payload.sh"
SB="$(mktemp -d "${TMPDIR:-/tmp}/payload688.XXXXXX")"
[ -n "${KEEP_SB:-}" ] || trap 'rm -rf "$SB"' EXIT   # KEEP_SB=1 → 실패 원인 확인용으로 격리 폴더를 남긴다
PASS=0; FAIL=0
ok()    { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail()  { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()   { if printf '%s\n' "$2" | grep -qE -- "$3"; then ok "$1"; else fail "$1 (없음: '$3')"; fi; }

echo "[test_os_test_payload_issue688]"

echo "A. 정적 계약"
if [ ! -f "$PAYLOAD" ]; then fail "페이로드 없음: $PAYLOAD"; echo "결과: PASS $PASS / FAIL $FAIL"; exit 1; fi
SRC="$(cat "$PAYLOAD")"
if /bin/bash -n "$PAYLOAD" 2>/dev/null; then ok "A① /bin/bash -n 통과 (bash 3.2 문법)"; else fail "A① /bin/bash -n 실패"; fi
if grep -qF '%N' "$PAYLOAD"; then fail "A② date %N 사용 (BSD date 미지원)"; else ok "A② date %N 미사용"; fi
if grep -nE '\bdate -' "$PAYLOAD" >/dev/null; then fail "A② GNU/BSD 갈리는 date 옵션 사용"; else ok "A② date 옵션 미사용 (+%s 만)"; fi
has "A③ 빈 HOME hook 스모크 편입(hook-smoke-empty-home.py)" "$SRC" 'hook-smoke-empty-home\.py'
has "A③ hook_smoke 결과 키" "$SRC" 'hook_smoke='
has "A④ 단계 타임스탬프 키 stage=" "$SRC" 'stage='
echo "  (실행 bash: $(/bin/bash --version 2>/dev/null | head -1))"

# ── 가짜 환경 ───────────────────────────────────────────────────────────
mkstubs() {   # $1=HOME — PATH 맨 앞 $HOME/.local/bin 에 stub 을 둔다
    local B="$1/.local/bin"; mkdir -p "$B"
    cat > "$B/git" <<'EOF'
#!/bin/bash
# stub: clone 은 fixture 복사(네트워크 없음), rev-parse 는 고정값, 나머지는 성공 no-op
if [ "$1" = clone ]; then
    for dest; do :; done
    mkdir -p "$dest" && cp -R "$FIXTURE/." "$dest/" && exit 0
    exit 1
fi
if [ "$1" = -C ] && [ "$3" = rev-parse ]; then echo abc1234; fi
exit 0
EOF
    cat > "$B/claude" <<'EOF'
#!/bin/bash
case "$1" in
  --version) echo "2.1.0 (Claude Code)" ;;
  auth)      echo '{"loggedIn": true, "email": "stub@example.com"}' ;;
  plugin)    printf 'fpm-core\n  Version: 0.8.4\n' ;;
  mcp)       echo "fpm: connected" ;;
esac
exit 0
EOF
    cat > "$B/curl" <<'EOF'
#!/bin/bash
case " $* " in *" -w "*) printf 200 ;; esac
exit 0
EOF
    local n
    for n in pkill pgrep systemctl launchctl; do printf '#!/bin/bash\nexit 1\n' > "$B/$n"; done
    chmod +x "$B"/*
}

mkfixture() {   # $1=케이스 디렉토리 $2=hook 변형(ok|bad) — bad 는 stderr 에 No such file 을 남기고 rc 0 으로 끝난다
    local F="$1/fixture"
    local hk="$F/plugins/fpm-core/hooks"
    mkdir -p "$F/sh" "$F/scripts" "$F/tdd" "$hk"
    echo "0.8.4" > "$F/VERSION"
    printf '#!/bin/bash\necho "install fixture"\nexit 0\n' > "$F/sh/install.sh"
    printf '#!/bin/bash\necho "check fixture"\nexit 0\n' > "$F/sh/check.sh"
    printf 'fbot_resolve_python() { FBOT_PY_DISPLAY=python3; FBOT_PY_VERSION=3.12; FBOT_PY_BELOW=no; }\n' > "$F/sh/fbot-python.sh"
    printf '#!/bin/bash\necho "FPMR hub_started=ok"\n' > "$F/scripts/fpm-consumer-propagate-payload.sh"
    printf '#!/bin/bash\necho "결과: 1/1 PASS"\n' > "$F/tdd/run-tdd.sh"
    cp "$REPO/scripts/hook-smoke-empty-home.py" "$F/scripts/"
    printf '#!/bin/bash\nexit 0\n' > "$hk/ok.sh"
    printf '#!/bin/bash\ncat /nonexistent-issue688/x\nexit 0\n' > "$hk/bad.sh"
    printf '{"hooks":{"SessionStart":[{"hooks":[{"type":"command","command":"${CLAUDE_PLUGIN_ROOT}/hooks/%s.sh"}]}]}}\n' "$2" > "$hk/hooks.json"
    # 세션 e2e(Issue705 · 9c) 가짜 판정기 — FAKE_E2E=out 이면 판정 줄을 내고, 아니면 판정기를 두지 않는다(prereq ERROR 경로)
    if [ "${FAKE_E2E:-}" = out ]; then
        printf '#!/usr/bin/env python3\nimport sys\nprint("FPMT session_e2e=ok start=2/2 ask=deny stop=3/3 ups=5/5 claude_rc=0 flag=trigger intercept=deny")\nsys.stdin.read()\n' > "$F/scripts/os-test-session-e2e.py"
    fi
    # 설치가 플러그인 캐시를 만든 것으로 흉내(zero-base 가 ~/.claude 를 비우므로 미리 심을 수 없다)
    if [ "${FAKE_CACHE:-}" = 1 ]; then
        printf '#!/bin/bash\necho "install fixture"\nmkdir -p "$HOME/.claude/plugins/cache/m/fpm-core/0.8.4/hooks"\nexit 0\n' > "$F/sh/install.sh"
    fi
    chmod +x "$F"/sh/*.sh "$F"/scripts/*.sh "$F"/tdd/*.sh "$hk"/*.sh
}

# env -i 로 PATH 를 좁히면 Windows(Git Bash)에서는 python 이 /usr/bin 밖(uv·사용자 설치)이라 사라져 hook_smoke=ERROR 가 된다
#   — python3 가 좁힌 PATH 밖에 있을 때만 그 폴더를 뒤에 붙인다(Issue691). macOS·Linux 는 /usr/bin 이라 빈 값
PYDIR=""; _pp="$(command -v python3 2>/dev/null)"
case "$_pp" in ""|/usr/bin/python3|/bin/python3) ;; *) PYDIR=":$(dirname "$_pp")" ;; esac
RC=0; RUN=""; OUTDIR=""
run_case() {   # $1=이름 $2=hook 변형 $3=개입 수(선택, 없으면 페이로드 기본 0)
    local D="$SB/$1" H="$SB/$1/home"
    mkdir -p "$H"; mkstubs "$H"; mkfixture "$D" "$2"
    local args="v0.8.4 stamp688-$1"; [ -n "${3:-}" ] && args="$args $3"
    ( cd "$D" && env -i HOME="$H" PATH="$H/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin$PYDIR" FIXTURE="$D/fixture" \
        /bin/bash "$PAYLOAD" $args ) > "$D/run.txt" 2>&1
    RC=$?
    RUN="$(cat "$D/run.txt")"
    OUTDIR="$H/fpm-os-test/stamp688-$1"
}

echo "B. 정상 hook 1개 · 개입 2"
run_case ok ok 2
check "B① 페이로드 rc 0" "$RC" "0"
has "B① 기존 줄 유지: host" "$RUN" '^FPMT host='
has "B① 기존 줄 유지: install_rc=0" "$RUN" '^FPMT install_rc=0'
has "B① 기존 줄 유지: tdd_rc=0" "$RUN" '^FPMT tdd_rc=0'
has "B② 단계 줄 zero_base" "$RUN" '^FPMT stage=zero_base start=[0-9]+ end=[0-9]+ elapsed=[0-9]+ cmds=[0-9]+$'
has "B② 단계 줄 hook_smoke" "$RUN" '^FPMT stage=hook_smoke start='
has "B② 단계 줄 tdd" "$RUN" '^FPMT stage=tdd start='
NSTAGE="$(printf '%s\n' "$RUN" | grep -c '^FPMT stage=')"
if [ "$NSTAGE" -ge 10 ]; then ok "B② 단계 줄 10개 이상 (실측 $NSTAGE)"; else fail "B② 단계 줄 부족 (실측 $NSTAGE, 기대 ≥10)"; fi
BADFMT="$(printf '%s\n' "$RUN" | grep '^FPMT stage=' | grep -cvE '^FPMT stage=[a-z0-9_]+ start=[0-9]+ end=[0-9]+ elapsed=[0-9]+ cmds=[0-9]+$')"
check "B② 모든 stage 줄이 계약 형식" "$BADFMT" "0"
INCON="$(printf '%s\n' "$RUN" | awk '/^FPMT stage=/{s=e=el=""; for(i=1;i<=NF;i++){split($i,kv,"="); if(kv[1]=="start")s=kv[2]; if(kv[1]=="end")e=kv[2]; if(kv[1]=="elapsed")el=kv[2]} if(e-s!=el || s<1600000000 || e<s) n++} END{print n+0}')"
check "B② elapsed = end-start, epoch 정상" "$INCON" "0"
has "B② total 줄 (interventions 는 인자 2)" "$RUN" '^FPMT total start=[0-9]+ end=[0-9]+ elapsed=[0-9]+ cmds=[0-9]+ interventions=2$'
has "B③ hook_smoke 판정 ok" "$RUN" '^FPMT hook_smoke=ok rc=0 total=1 fail=0 bad=-$'
JN="$(grep -c '"total": 1' "$OUTDIR/hook-smoke.json" 2>/dev/null)"
check "B③ hook-smoke.json 산출(total 1)" "${JN:-0}" "1"

echo "C. 실패 hook — 판정은 FAIL, 페이로드는 끝까지 간다"
run_case bad bad
check "C① 페이로드 rc 0 (실패 판정이 복귀 경계를 깨지 않음)" "$RC" "0"
has "C① hook_smoke=FAIL 판정 + 실패 hook 이름" "$RUN" '^FPMT hook_smoke=FAIL rc=1 total=1 fail=1 bad=SessionStart/bad\.sh$'
has "C② 후속 tdd 단계까지 실행" "$RUN" '^FPMT tdd_rc=0'
has "C② 실패 판정 구간도 단계 줄에 남음" "$RUN" '^FPMT stage=hook_smoke start='

echo "D. 세션 e2e 단계 9c (Issue705) — 설치본으로 claude -p 1회, 판정 줄을 그대로 남긴다. 판정기가 없으면 ERROR 줄, 페이로드는 끝까지 간다"
run_case e2eabsent ok
check "D① 판정기 없음에도 페이로드 rc 0" "$RC" "0"
has "D① 단계 줄 session_e2e" "$RUN" '^FPMT stage=session_e2e start='
has "D① 판정기 없음 → ERROR(prereq)" "$RUN" '^FPMT session_e2e=ERROR start=\? ask=\? stop=\? reason=prereq'
has "D① 후속 ext_probe 단계까지 실행" "$RUN" '^FPMT stage=ext_probe start='
# 판정기는 있으나 설치가 플러그인 캐시를 만들지 않은 경우 — «설치된 것» 을 볼 수 없으니 호출하지 않는다
FAKE_E2E=out run_case e2enocache ok
check "D② 페이로드 rc 0" "$RC" "0"
has "D② 캐시 없음 → prereq ERROR (판정기를 부르지 않는다)" "$RUN" '^FPMT session_e2e=ERROR start=\? ask=\? stop=\? reason=prereq'
FAKE_E2E=out FAKE_CACHE=1 run_case e2eok ok
check "D③ 페이로드 rc 0" "$RC" "0"
has "D③ 판정기 출력 줄을 그대로 중계" "$RUN" '^FPMT session_e2e=ok start=2/2 ask=deny stop=3/3 ups=5/5 claude_rc=0 flag=trigger intercept=deny$'

echo ""
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
