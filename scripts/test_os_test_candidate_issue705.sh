#!/bin/bash
# test_os_test_candidate_issue705.sh — Issue705 회귀 테스트 (plan S2-c · 후보 번들 설치 모드)
#
# 묻는 것: *«공개·push 없이 이 repo 의 한 커밋을 다른 머신에 zero-base 설치할 수 있는가.»*
#   A. scripts/fpm-candidate-lib.sh — 공개 반출 트리 전개(exclude → sanitize) · 이력 없는 단일 커밋 · Windows 심링크 실파일화 · 로컬 마켓
#   B. scripts/os-test-ctl.sh clear <host> --candidate — 로컬에서 번들 구성 → 접속 후 scp → 페이로드에 `@candidate` 전달 → 항상 복귀
#        --tag 와 배타 · 번들 구성 실패는 접속 전에 rc 2 · scp 실패는 페이로드를 보내지 않고 rc 3 · 기존 --tag 모드는 그대로
#   C. scripts/os-test-payload.sh `@candidate` — 태그 clone 대신 번들 clone(autocrlf=input), 설치는 `install.sh --local <마켓>`,
#        설치된 플러그인 버전이 후보와 같은지(cand_plugin) 판정. 태그 모드는 그대로(install.sh 인자 없음)
#
# 격리: fixture repo(최소 정책·매니페스트·플러그인) · 가짜 ssh/scp/tailscale · stub git/claude. 실 원격·실 GitHub 무접촉.
# 실행: bash scripts/test_os_test_candidate_issue705.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LIB="$REPO/scripts/fpm-candidate-lib.sh"
CTL="$REPO/scripts/os-test-ctl.sh"
PAYLOAD="$REPO/scripts/os-test-payload.sh"
SB="$(mktemp -d "${TMPDIR:-/tmp}/cand705.XXXXXX")"
[ -n "${KEEP_SB:-}" ] || trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()    { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail()  { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()   { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (없음: '$3')"; fi; }
hasnt() { if printf '%s\n' "$2" | grep -qF -- "$3"; then fail "$1 (있으면 안 됨: '$3')"; else ok "$1"; fi; }

echo "[test_os_test_candidate_issue705]"
[ -f "$LIB" ] && ok "공용 lib 존재" || { fail "공용 lib 없음 — scripts/fpm-candidate-lib.sh"; echo "결과: PASS $PASS / FAIL $FAIL"; exit 1; }

# ── fixture repo — 정책(exclude·guard·sanitize) · 매니페스트 · 플러그인 · 심링크 · 제외 대상 · 치환 대상 ──
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@localhost GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@localhost
FX="$SB/fx"; mkdir -p "$FX/data" "$FX/plugins/fpm-core/.claude-plugin" "$FX/plugins/fpm-core/hooks" "$FX/services/real" "$FX/private" "$FX/sh"
cat > "$FX/data/publishable-policy.yml" <<'EOF'
exclude:
  - data/publishable-policy.yml
  - private/
  - .git/
personal_guard:
  - SECRETWORD705
sanitize:
  - from: internal-host-705
    to: example-host
EOF
cat > "$FX/data/install_manifest.sh" <<'EOF'
FPM_MKT_NAME="f-claude-plugins"
FPM_PLUGIN_NAME="fpm-core"
EOF
printf '{\n  "name": "fpm-core",\n  "version": "9.8.7"\n}\n' > "$FX/plugins/fpm-core/.claude-plugin/plugin.json"
printf '#!/bin/bash\necho hook\n' > "$FX/plugins/fpm-core/hooks/h.sh"; chmod +x "$FX/plugins/fpm-core/hooks/h.sh"
echo "real file" > "$FX/services/real/app.py"
# services/hub 는 정본에서 plugins/fpm-core 로의 심볼릭 링크다(Issue465) — 미러(fpm-sync forward)는 이를 실파일로 펴서 내보낸다
mkdir -p "$FX/plugins/fpm-core/services/hub" "$FX/docs"
echo "hub server host=internal-host-705" > "$FX/plugins/fpm-core/services/hub/server.py"
ln -s ../plugins/fpm-core/services/hub "$FX/services/hub"
# 일반 링크 — 반출 단계에서는 보존되고, windows 대상일 때 단일 커밋 구성이 편다(W2)
ln -s ../services/real "$FX/docs/lnk"
# Windows(Git Bash) 는 개발자 모드·MSYS=winsymlinks 없이 `ln -s` 가 복사가 된다(jpc1 run-remote 실측) —
#   fixture 에 링크가 없으면 «링크 보존» 단언은 검사 대상 자체가 없으므로 skip 으로 센다(거짓 FAIL·거짓 PASS 둘 다 막음)
FX_LINKS=1; [ -L "$FX/docs/lnk" ] || FX_LINKS=0
lskip() { echo "  skip $1 (이 셸은 심링크를 만들 수 없음 — fixture 링크 부재)"; }
echo "host=internal-host-705" > "$FX/sh/conf.txt"
echo "personal" > "$FX/private/notes.md"
echo "9.8.7" > "$FX/VERSION"
echo "ignored-but-tracked" > "$FX/keep.log"; echo "*.log" > "$FX/.gitignore"
( cd "$FX" && git init -q && git add -A -f . && git -c core.hooksPath=/dev/null -c commit.gpgsign=false commit -q -m "fixture" )
# 정본 무결성 매니페스트 — 정본(치환 전) 바이트로 만든다. 반출 트리는 sanitize 뒤라 그대로 실으면 치환 파일이 불일치(S705 3대 check 실측)
GEN="$REPO/sh/gen-integrity-manifest.sh"
bash "$GEN" --bundle "$FX/plugins/fpm-core" --repo "$FX" >/dev/null 2>&1 \
  && ( cd "$FX" && git add -f plugins/fpm-core/.fpm-integrity.json && git -c core.hooksPath=/dev/null -c commit.gpgsign=false commit -q -m "fixture manifest" )
FXSHA="$(git -C "$FX" rev-parse HEAD)"
# 미커밋 변경 — 후보는 HEAD 커밋이어야 하므로 반영되면 안 된다
echo "uncommitted" > "$FX/sh/conf.txt.new"; echo "dirty" >> "$FX/VERSION"

echo "A. 공용 lib"
# shellcheck disable=SC1090
. "$LIB"
EXP="$SB/export"; mkdir -p "$EXP"
GOT="$(fpm_cand_export "$FX" HEAD "$EXP")"; rc=$?
check "A① export rc 0" "$rc" "0"
check "A① 후보 sha 를 돌려준다" "$GOT" "$FXSHA"
[ -f "$FX/plugins/fpm-core/.fpm-integrity.json" ] && ok "A①m fixture 정본 매니페스트 존재" || fail "A①m fixture 매니페스트 생성 실패"
bash "$GEN" --check --bundle "$EXP/plugins/fpm-core" --repo "$FX" >/dev/null 2>&1
check "A①m 반출 트리 무결성 매니페스트가 sanitize 뒤 바이트와 일치(소비자 check 무결성 FAIL 방지)" "$?" "0"
[ ! -e "$EXP/private/notes.md" ] && ok "A② 정책 exclude 대상 제외" || fail "A② private/ 가 반출됨"
[ ! -e "$EXP/data/publishable-policy.yml" ] && ok "A② 정책 파일 자체 제외(self-exclude)" || fail "A② 정책 파일이 반출됨"
has "A③ sanitize 치환 적용" "$(cat "$EXP/sh/conf.txt")" "host=example-host"
hasnt "A③ 원문 호스트명 잔존 없음" "$(grep -r internal-host-705 "$EXP" 2>/dev/null)" "internal-host-705"
[ ! -e "$EXP/sh/conf.txt.new" ] && ok "A④ 미커밋 파일은 후보가 아니다(HEAD 커밋 기준)" || fail "A④ 미커밋 파일이 반출됨"
check "A④ 미커밋 수정 미반영(VERSION)" "$(cat "$EXP/VERSION")" "9.8.7"
[ ! -L "$EXP/services/hub" ] && [ -f "$EXP/services/hub/server.py" ] && ok "A⑤ services/hub 는 실파일로 폄(미러 forward 와 같다 — Issue465)" || fail "A⑤ services/hub 가 링크로 남음"
hasnt "A⑤ 펴진 실파일도 sanitize 대상(sanitize 가 펴기 뒤)" "$(cat "$EXP/services/hub/server.py")" "internal-host-705"
if [ "$FX_LINKS" = 0 ]; then lskip "A⑤ docs/lnk 보존"; else [ -L "$EXP/docs/lnk" ] && ok "A⑤ 그 밖의 링크는 export 단계에서 보존(펴기는 windows commit_tree 의 몫)" || fail "A⑤ docs/lnk 링크가 사라짐"; fi
[ -f "$EXP/keep.log" ] && ok "A⑥ .gitignore 에 걸리는 추적 파일도 반출" || fail "A⑥ keep.log 누락"
OUT="$(fpm_cand_export "$FX" no-such-rev "$EXP" 2>&1)"; rc=$?
check "A⑦ 없는 rev → rc 2" "$rc" "2"
has "A⑦ 사유 출력" "$OUT" "후보 커밋 해석 실패"

# 단일 커밋 + 심링크 처리 — macOS/Linux 는 보존, windows 는 실파일화
mkdir -p "$SB/ct-mac" "$SB/ct-win"; cp -R "$EXP/." "$SB/ct-mac/"; cp -R "$EXP/." "$SB/ct-win/"
fpm_cand_commit_tree "$SB/ct-mac" macos "cand mac"; check "A⑧ commit_tree(macos) rc 0" "$?" "0"
fpm_cand_commit_tree "$SB/ct-win" windows "cand win"; check "A⑧ commit_tree(windows) rc 0" "$?" "0"
check "A⑧ 이력 없는 단일 커밋" "$(git -C "$SB/ct-mac" rev-list --count HEAD)" "1"
if [ "$FX_LINKS" = 0 ]; then lskip "A⑨ macos 심링크 보존"; else [ -L "$SB/ct-mac/docs/lnk" ] && ok "A⑨ macos: 심링크 보존" || fail "A⑨ macos 심링크가 펴짐"; fi
[ -L "$SB/ct-win/docs/lnk" ] && fail "A⑨ windows: 심링크가 남음" || ok "A⑨ windows: 심링크 해제"
[ -f "$SB/ct-win/docs/lnk/app.py" ] && ok "A⑨ windows: 링크 대상 내용이 실파일로 펴짐" || fail "A⑨ windows: 펴진 내용 없음"
check "A⑩ 추적 대상에 .gitignore 걸린 파일 포함(add -f)" "$(git -C "$SB/ct-mac" ls-files keep.log)" "keep.log"
check "A⑩ 작성자는 중립 표식(개인 식별 없음)" "$(git -C "$SB/ct-mac" log -1 --format=%an)" "fpm-remote"
git -C "$SB/ct-mac" bundle create "$SB/c.bundle" HEAD >/dev/null 2>&1
OUT="$(git -c core.autocrlf=input clone -q "$SB/c.bundle" "$SB/cl" 2>&1)"; check "A⑪ 번들 clone(autocrlf=input) rc 0" "$?" "0"
check "A⑪ clone 의 VERSION" "$(cat "$SB/cl/VERSION")" "9.8.7"
fpm_cand_commit_tree "$SB/nonexistent" macos m >/dev/null 2>&1; check "A⑫ 없는 트리 → rc 2" "$?" "2"

MK="$SB/market"; fpm_cand_market "$EXP" "$MK"; check "A⑬ market rc 0" "$?" "0"
MJ="$MK/.claude-plugin/marketplace.json"
[ -f "$MJ" ] && ok "A⑬ marketplace.json 생성" || fail "A⑬ marketplace.json 없음"
JV="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); p=d["plugins"][0]; print(d["name"], p["name"], p["source"], p["version"])' "$MJ" 2>&1)"
check "A⑭ 마켓·플러그인 이름은 반출 트리 매니페스트가 SSOT" "$JV" "f-claude-plugins fpm-core ./plugins/fpm-core 9.8.7"
[ -f "$MK/plugins/fpm-core/hooks/h.sh" ] && ok "A⑮ 플러그인 본체 포함" || fail "A⑮ 플러그인 본체 누락"
[ -x "$MK/plugins/fpm-core/hooks/h.sh" ] && ok "A⑮ 실행 비트 보존" || fail "A⑮ 실행 비트 소실"
fpm_cand_market "$SB/empty" "$SB/m2" >/dev/null 2>&1; check "A⑯ 매니페스트 없는 트리 → rc 2" "$?" "2"

check "A⑰ 플랫폼 조회(win-pc)" "$(fpm_cand_platform win-pc "$REPO/tdd/machines.yml")" "windows"
check "A⑰ 플랫폼 조회(없는 id → 빈 값)" "$(fpm_cand_platform no-such-id "$REPO/tdd/machines.yml")" ""

echo "B. 구동기 clear --candidate"
BIN="$SB/bin"; mkdir -p "$BIN"
cat > "$BIN/ssh" <<'EOF'
#!/bin/bash
while [ "${1:-}" = "-o" ]; do shift 2; done
target="$1"; shift; cmd="$*"
echo "ssh $target :: $cmd" >> "$FAKE_LOG"
[ "$cmd" = true ] && exit 0
body="$(cat)"
name="$(printf '%s\n' "$body" | sed -n '2p' | grep -oE 'os-test-[a-z-]+\.sh' | head -1)"
echo "payload=$name args=${cmd#*-- }" >> "$FAKE_LOG"
case "$name" in
  os-test-payload.sh)         echo "FPMT fake_payload"; exit "${FAKE_RC_PAYLOAD:-0}" ;;
  os-test-restore-payload.sh) echo "FPMT fake_restore"; exit "${FAKE_RC_RESTORE:-0}" ;;
  *) echo "FPMT unknown_payload"; exit 99 ;;
esac
EOF
cat > "$BIN/scp" <<'EOF'
#!/bin/bash
while [ $# -gt 0 ]; do case "$1" in -q) shift ;; -o) shift 2 ;; *) break ;; esac; done
src="$1"; dest="$2"
echo "scp $dest" >> "$FAKE_LOG"
[ -n "${FAKE_SCP_FAIL:-}" ] && exit 1
mkdir -p "$FAKE_DIR/got"; cp "$src" "$FAKE_DIR/got/${dest#*:}"
EOF
cat > "$BIN/tailscale" <<'EOF'
#!/bin/bash
exit 1
EOF
chmod +x "$BIN"/*
LOGD="$SB/logs"
ctl() {   # ctl <env...> -- <args...> — 출력 + 마지막 줄 rc=
    local out rc envs=()
    while [ $# -gt 0 ] && [ "$1" != "--" ]; do envs+=("$1"); shift; done; shift
    out="$(cd "$SB" && env PATH="$BIN:$PATH" FAKE_LOG="$SB/calls.log" FAKE_DIR="$SB" OSTEST_LOG_DIR="$LOGD" FPM_TDD_REMOTE_CONF=/dev/null \
        FPM_TDD_SSH_BIN="$BIN/ssh" FPM_TDD_SCP_BIN="$BIN/scp" OSTEST_TS_BIN="$BIN/tailscale" ${envs[@]+"${envs[@]}"} bash "$CTL" "$@" 2>&1)"; rc=$?
    printf '%s\nrc=%s\n' "$out" "$rc"
}
calls() { cat "$SB/calls.log" 2>/dev/null; }
reset() { rm -rf "$SB/calls.log" "$SB/got"; : > "$SB/calls.log"; }

reset
OUT="$(ctl -- clear lab --candidate --repo "$FX" --stamp S705)"
has "B① rc 0" "$OUT" "rc=0"
has "B① 후보 요약 줄(sha)" "$OUT" "candidate"
has "B① 후보 sha 표시" "$OUT" "${FXSHA:0:12}"
C="$(calls)"
has "B② 페이로드 인자 = @candidate STAMP" "$C" "payload=os-test-payload.sh args=@candidate S705"
has "B② 복귀 페이로드가 뒤따른다" "$C" "payload=os-test-restore-payload.sh args=--stamp S705"
has "B② scp 대상 = 홈의 후보 tgz" "$C" "scp lab:fpm-os-cand-S705.tgz"
has "B②w 비 windows 호스트 원격 셸 = bash -s" "$C" ":: bash -s --"
SCPL="$(grep -n '^scp ' "$SB/calls.log" | head -1 | cut -d: -f1)"; PAYL="$(grep -n 'payload=os-test-payload.sh' "$SB/calls.log" | head -1 | cut -d: -f1)"
if [ -n "$SCPL" ] && [ -n "$PAYL" ] && [ "$SCPL" -lt "$PAYL" ]; then ok "B③ scp 가 페이로드보다 먼저"; else fail "B③ 순서 오류(scp=$SCPL payload=$PAYL)"; fi
TG="$SB/got/fpm-os-cand-S705.tgz"
[ -s "$TG" ] && ok "B④ tgz 도착" || fail "B④ tgz 없음"
LST="$(tar -tzf "$TG" 2>/dev/null)"
has "B④ tgz 에 c.bundle" "$LST" "c.bundle"
has "B④ tgz 에 마켓 매니페스트" "$LST" "market/.claude-plugin/marketplace.json"
has "B④ tgz 에 마켓 플러그인" "$LST" "market/plugins/fpm-core/.claude-plugin/plugin.json"
mkdir -p "$SB/untar" && tar -xzf "$TG" -C "$SB/untar" 2>/dev/null
git bundle verify "$SB/untar/c.bundle" >/dev/null 2>&1; check "B⑤ 번들 검증(git bundle verify)" "$?" "0"
git -c core.autocrlf=input clone -q "$SB/untar/c.bundle" "$SB/untar/cl" 2>/dev/null
check "B⑤ 번들은 이력 없는 단일 커밋" "$(git -C "$SB/untar/cl" rev-list --count HEAD 2>/dev/null)" "1"
[ ! -e "$SB/untar/cl/private/notes.md" ] && ok "B⑤ 번들에 exclude 대상 없음" || fail "B⑤ 번들에 private/ 있음"
check "B⑤ 번들에 sanitize 적용" "$(cat "$SB/untar/cl/sh/conf.txt" 2>/dev/null)" "host=example-host"
if [ "$FX_LINKS" = 0 ]; then lskip "B⑥ 일반 심링크 보존"; else [ -L "$SB/untar/cl/docs/lnk" ] && ok "B⑥ 비 windows 호스트: 일반 심링크 보존" || fail "B⑥ 심링크 소실"; fi
[ ! -L "$SB/untar/cl/services/hub" ] && [ -f "$SB/untar/cl/services/hub/server.py" ] && ok "B⑥ services/hub 는 모든 플랫폼에서 실파일(미러와 동일)" || fail "B⑥ services/hub 링크가 번들에 실림"
check "B⑥ 마켓 매니페스트 이름" "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["name"])' "$SB/untar/market/.claude-plugin/marketplace.json" 2>&1)" "f-claude-plugins"
hasnt "B⑦ 개인 문자열이 번들에 없음" "$(git -C "$SB/untar/cl" grep -l 'internal-host-705' 2>/dev/null)" "conf"

reset
OUT="$(ctl -- clear win-pc --candidate --repo "$FX" --stamp S705w --keep)"
has "B⑧ --keep rc 0" "$OUT" "rc=0"
hasnt "B⑧ --keep 이면 복귀 페이로드 없음" "$(calls)" "os-test-restore-payload.sh"
has "B⑧ --keep 복귀 안내" "$OUT" "restore win-pc --stamp S705w"
# S705c jpc1 실측 — 맨 `bash` 는 Windows OpenSSH 에서 WSL 스텁(System32\bash.exe)으로 잡혀 «배포 없음» 으로 끝난다
has "B⑧w windows 호스트 원격 셸 = Git Bash 풀경로" "$(calls)" 'Git\bin\bash.exe" -l -s --'
hasnt "B⑧w windows 호스트에 맨 bash -s 없음" "$(calls | grep -v 'Git\\bin')" ':: bash -s'
rm -rf "$SB/untar"; mkdir -p "$SB/untar"; tar -xzf "$SB/got/fpm-os-cand-S705w.tgz" -C "$SB/untar" 2>/dev/null
git -c core.autocrlf=input clone -q "$SB/untar/c.bundle" "$SB/untar/cl" 2>/dev/null
[ ! -L "$SB/untar/cl/docs/lnk" ] && [ -f "$SB/untar/cl/docs/lnk/app.py" ] && ok "B⑨ machines.yml 이 windows 인 호스트: 심링크를 실파일로 폄" || fail "B⑨ windows 심링크 처리 안 됨"

reset
OUT="$(ctl -- clear lab --candidate --repo "$FX" --platform windows --stamp S705p --keep)"
rm -rf "$SB/untar"; mkdir -p "$SB/untar"; tar -xzf "$SB/got/fpm-os-cand-S705p.tgz" -C "$SB/untar" 2>/dev/null
git -c core.autocrlf=input clone -q "$SB/untar/c.bundle" "$SB/untar/cl" 2>/dev/null
[ ! -L "$SB/untar/cl/docs/lnk" ] && ok "B⑩ --platform windows 명시도 같다" || fail "B⑩ --platform 무시됨"

reset
OUT="$(ctl -- clear lab --candidate --tag v0.8.4 --repo "$FX")"
has "B⑪ --tag 와 --candidate 배타 → rc 2" "$OUT" "rc=2"
check "B⑪ 접속 시도 없음" "$(calls | wc -l | tr -d ' ')" "0"

reset
OUT="$(ctl -- clear lab --candidate --repo "$SB/no-such-repo")"
has "B⑫ 번들 구성 실패 → rc 2" "$OUT" "rc=2"
check "B⑫ 접속·전송 시도 없음(서버 무변경)" "$(calls | wc -l | tr -d ' ')" "0"

reset
OUT="$(ctl -- clear lab --candidate --repo "$FX" --rev no-such-rev)"
has "B⑬ 없는 rev → rc 2" "$OUT" "rc=2"

reset
OUT="$(ctl FAKE_SCP_FAIL=1 -- clear lab --candidate --repo "$FX" --stamp S705f)"
has "B⑭ scp 실패 → rc 3" "$OUT" "rc=3"
hasnt "B⑭ 페이로드를 보내지 않았다(서버 무변경)" "$(calls)" "payload="

reset
OUT="$(ctl FAKE_RC_PAYLOAD=11 -- clear lab --candidate --repo "$FX" --stamp S705x)"
has "B⑮ 페이로드 실패(11)해도 복귀한다" "$(calls)" "payload=os-test-restore-payload.sh args=--stamp S705x"
has "B⑮ 결과 fail → rc 1" "$OUT" "rc=1"

reset
OUT="$(ctl -- clear lab --tag v0.8.4 --stamp S705t)"
has "B⑯ 기존 --tag 모드 그대로(rc 0)" "$OUT" "rc=0"
has "B⑯ 페이로드 인자 = 태그" "$(calls)" "payload=os-test-payload.sh args=v0.8.4 S705t"
hasnt "B⑯ 태그 모드는 scp 없음" "$(calls)" "scp "

reset
OUT="$(ctl -- clear lab --candidate --repo "$FX" --stamp 'a;b')"
has "B⑰ 스탬프 주입 문자 거부 → rc 2" "$OUT" "rc=2"

echo "C. 페이로드 @candidate"
mkstubs() {   # $1=HOME
    local B="$1/.local/bin"; mkdir -p "$B"
    cat > "$B/git" <<'EOF'
#!/bin/bash
# stub: clone 은 fixture 복사(네트워크·번들 없음) — 인자를 기록한다. -c k=v 는 건너뛴다
echo "git $*" >> "$GITLOG"
while [ "${1:-}" = "-c" ]; do shift 2; done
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
  plugin)    printf 'fpm-core\n  Version: %s\n' "${FAKE_PLUGIN_VER:-9.8.7}" ;;
  mcp)       echo "fpm: connected" ;;
esac
exit 0
EOF
    printf '#!/bin/bash\ncase " $* " in *" -w "*) printf 200 ;; esac\nexit 0\n' > "$B/curl"
    local n; for n in pkill pgrep systemctl launchctl; do printf '#!/bin/bash\nexit 1\n' > "$B/$n"; done
    chmod +x "$B"/*
}
mkfixture() {
    local F="$1/fixture"
    mkdir -p "$F/sh" "$F/scripts" "$F/tdd"
    echo "9.8.7" > "$F/VERSION"
    printf '#!/bin/bash\necho "install args=[$*]"\necho "$*" > "$INSTALL_ARGS"\nexit 0\n' > "$F/sh/install.sh"
    printf '#!/bin/bash\nexit 0\n' > "$F/sh/check.sh"
    printf 'fbot_resolve_python() { FBOT_PY_DISPLAY=python3; FBOT_PY_VERSION=3.12; FBOT_PY_BELOW=no; }\n' > "$F/sh/fbot-python.sh"
    printf '#!/bin/bash\necho "FPMR hub_started=ok"\n' > "$F/scripts/fpm-consumer-propagate-payload.sh"
    printf '#!/bin/bash\necho "결과: 1/1 PASS"\n' > "$F/tdd/run-tdd.sh"
    chmod +x "$F"/sh/*.sh "$F"/scripts/*.sh "$F"/tdd/*.sh
}
mkcand() {   # $1=HOME $2=스탬프 — ctl 이 scp 로 올려 둔 후보 tgz 흉내
    local W="$SB/candw.$2"; rm -rf "$W"; mkdir -p "$W/market/.claude-plugin" "$W/market/plugins/fpm-core/.claude-plugin"
    echo dummy > "$W/c.bundle"
    echo '{"name":"f-claude-plugins","plugins":[]}' > "$W/market/.claude-plugin/marketplace.json"
    printf '{"name":"fpm-core","version":"9.8.7"}\n' > "$W/market/plugins/fpm-core/.claude-plugin/plugin.json"
    tar -czf "$1/fpm-os-cand-$2.tgz" -C "$W" c.bundle market
}
PYDIR=""; _pp="$(command -v python3 2>/dev/null)"
case "$_pp" in ""|/usr/bin/python3|/bin/python3) ;; *) PYDIR=":$(dirname "$_pp")" ;; esac
RC=0; RUN=""
prun() {   # $1=이름 $2=첫 인자(태그|@candidate) [환경 VAR=…]
    local D="$SB/p.$1" H="$SB/p.$1/home" first="$2"; shift 2
    rm -rf "$D"; mkdir -p "$H"; mkstubs "$H"; mkfixture "$D"
    ST="s705$(basename "$D")"
    [ "$first" = "@candidate" ] && mkcand "$H" "$ST"
    : > "$D/git.log"
    ( cd "$D" && env -i HOME="$H" PATH="$H/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin$PYDIR" FIXTURE="$D/fixture" GITLOG="$D/git.log" INSTALL_ARGS="$D/install.args" "$@" \
        /bin/bash "$PAYLOAD" "$first" "$ST" ) > "$D/run.txt" 2>&1
    RC=$?; RUN="$(cat "$D/run.txt")"
}

prun cand @candidate
check "C① 후보 모드 rc 0" "$RC" "0"
has "C① clone=ok (번들에서)" "$RUN" "FPMT clone=ok"
has "C① 모드 표지" "$RUN" "mode=candidate"
GL="$(cat "$SB/p.cand/git.log")"
has "C② 번들 clone — autocrlf=input" "$GL" "-c core.autocrlf=input clone"
hasnt "C② GitHub 을 부르지 않는다" "$GL" "github.com"
has "C② 번들 경로로 clone" "$GL" "c.bundle"
IA="$(cat "$SB/p.cand/install.args" 2>/dev/null)"
case "$IA" in --local*/market*) ok "C③ install.sh --local <마켓> ($IA)" ;; *) fail "C③ install 인자 (got='$IA')" ;; esac
has "C④ cand_plugin 일치 판정" "$RUN" "FPMT cand_plugin=ok"
[ ! -e "$SB/p.cand/home/fpm-os-cand-s705p.cand.tgz" ] && ok "C⑤ 업로드 tgz 정리" || fail "C⑤ tgz 가 남음"
ls "$SB/p.cand/home/fpm-os-test/"*/cand/c.bundle >/dev/null 2>&1 && ok "C⑤ 풀어 둔 후보는 로그 폴더에 보존" || fail "C⑤ 풀린 후보 없음"

prun candbad @candidate FAKE_PLUGIN_VER=0.0.1
check "C⑥ 버전 불일치여도 페이로드 rc 0(판정만)" "$RC" "0"
has "C⑥ cand_plugin=FAIL + 두 버전" "$RUN" "FPMT cand_plugin=FAIL"

prun candmiss @candidate
rm -f "$SB/p.candmiss/home/fpm-os-cand-"*.tgz
( cd "$SB/p.candmiss" && env -i HOME="$SB/p.candmiss/home" PATH="$SB/p.candmiss/home/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin$PYDIR" FIXTURE="$SB/p.candmiss/fixture" GITLOG="$SB/p.candmiss/git.log" INSTALL_ARGS="$SB/p.candmiss/install.args" /bin/bash "$PAYLOAD" @candidate s705nope ) > "$SB/p.candmiss/run2.txt" 2>&1
RC=$?
check "C⑦ 후보 tgz 없음 → rc 10(비우기 전 중단 — ctl 이 복귀 생략)" "$RC" "10"
[ ! -d "$SB/p.candmiss/home/_git/fpm.bak-s705nope" ] && ok "C⑦ 아무것도 옮기지 않았다" || fail "C⑦ 기존 clone 을 옮김"
has "C⑦ clone=FAIL(후보 없음)" "$(cat "$SB/p.candmiss/run2.txt")" "FPMT clone=FAIL"

prun tag v0.8.4
check "C⑧ 태그 모드 rc 0" "$RC" "0"
has "C⑧ 태그 clone 그대로" "$(cat "$SB/p.tag/git.log")" "--branch v0.8.4 https://github.com/Finfra/fpm.git"
check "C⑧ 태그 모드 install.sh 인자 없음" "$(cat "$SB/p.tag/install.args" 2>/dev/null)" ""
hasnt "C⑧ 태그 모드는 cand_plugin 없음" "$RUN" "cand_plugin="

if /bin/bash -n "$PAYLOAD" 2>/dev/null; then ok "C⑨ /bin/bash -n 통과 (bash 3.2 문법)"; else fail "C⑨ /bin/bash -n 실패"; fi
if /bin/bash -n "$CTL" 2>/dev/null; then ok "C⑨ ctl /bin/bash -n 통과"; else fail "C⑨ ctl /bin/bash -n 실패"; fi

echo ""
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
