#!/bin/bash
# test_run_remote.sh — Issue543 M3 회귀 테스트 (tdd playlist #43 release-run-remote)
#
# 출고 재생목록 4·5행(native-*)의 실행 수단 tdd/run-remote.sh 가 «머신 불가» 를 PASS 로
#   흘리지 않고, 원격을 더럽히지 않으며, 후보 트리만(이력 없이) 보내는지 검증한다.
#   ① 정상 → rc 0 · result=pass · 원격 임시 디렉토리 잔존 0 · 로그 회수
#   ② ssh 무응답 + 기동 명령 없음 → rc 3 partial (PASS 로 새지 않음)
#   ③ ssh 무응답 + 기동 명령 실패 → rc 3 partial
#   ④ ssh 무응답 → 기동 명령 → 응답 → rc 0 (기동 경로)
#   ⑤ 원격 실행 중 연결 끊김 → rc 3 partial + 원격 정리 수행
#   ⑥ 원격 테스트 실패 → rc 1 · 원격 정리 ⑦ 샌드박스 install 실패 → rc 1
#   ⑧ 입력 오류(--machine 없음·명부에 없는 id) → rc 2 ⑨ planned 머신 → rc 3
#   ⑩ 원격 clone 은 이력 1커밋·트리 = 후보 트리 ⑪ 로컬 설정의 ssh 대상 사용 + 출력에 대상 이름 없음
#   ⑫ --candidate 로 과거 커밋을 고르면 그 트리를 보낸다
#   ⑬ 원격 실행은 FPM_TDD_NATIVE_REMOTE=1 을 내보낸다 ⑭ 케이스 bundle-in-sync 는 그 표식에서 skip
#      (원격 머신의 ~/.claude 는 저작 라이브 소스가 아니다 — jma 는 9/1 부분 사본이라 DRIFT 로 FAIL 했다)
#   ⑮ 케이스 bundle-in-sync 는 미러(scripts/fpm-sync.sh 부재)에서 skip — 저작 트리 표류는 가리지 않음 (Issue724)
#   ⑯~㉓ 재생목록 행 원격 실행 (Issue764) — --only 로 고른 재생목록 전용 행이 원격 결과(playlist-rows.tsv·playlist.log)에
#      잡히고 고르지 않은 행은 안 돈다 · 없는 id 는 머신 접촉 전 rc 2 · 행 실패 rc 1 · --changed 는 후보 커밋 diff(기본 base 후보^,
#      --changed-base 덮어쓰기)로 닿는 행만, 0행이면 미실행 · 플래그 없으면 종전대로 미실행 · --only+--changed rc 2
#   ㉕~㉘ 출고 게이트 모드 --gate (Issue766) — 직전 출고 태그(v*)..후보 로 닿는 행을 원격에 싣는다. tdd/release.md 4~6행이 쓴다
#      (태그 이후 바뀐 행 포함 · 태그 없으면 rc 2 · --only 와 배타 · 출고 행이 --gate 를 부르는지 release.md 대조)
#
# 격리: 가짜 ssh·scp(원격 = 로컬 임시 디렉토리) + 스텁 스크립트를 담은 fixture repo.
#   실 ssh·실 머신 무접촉. 실행: bash scripts/test_run_remote.sh   (수 초)
set -u

# R1 하네스(sh/release-candidate-run.sh)가 FPM_RELEASE_CANDIDATE=<본 저장소 SHA> 를 주입한다 — run-remote.sh 가
#   그 값을 후보로 읽어 fixture repo 에 없는 SHA 를 해석하다 rc 2 로 20건이 죽었다(Issue598). 케이스는 상속 문맥 없이 돈다.
unset FPM_RELEASE_CANDIDATE FPM_RELEASE_MAIN_REPO FPM_RELEASE_GATE_STATE FPM_RELEASE_EVIDENCE_DIR

REPO="$(cd "$(dirname "$0")/.." && pwd)"
S="$REPO/tdd/run-remote.sh"
SB="$(mktemp -d "${TMPDIR:-/tmp}/run-remote-test.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()   { case "$2" in *"$3"*) ok "$1" ;; *) fail "$1 (출력에 '$3' 없음)"; printf '%s\n' "$2" | tail -6 | sed 's/^/       /' ;; esac; }
hasnt() { case "$2" in *"$3"*) fail "$1 (출력에 '$3' 있음)" ;; *) ok "$1" ;; esac; }

echo "[test_run_remote]"
[ -f "$S" ] || { fail "대상 존재: tdd/run-remote.sh"; echo "── PASS $PASS / FAIL $FAIL"; exit 1; }
ok "대상 존재: tdd/run-remote.sh"

# ── fixture repo: 명부 + 스텁(run-tdd·install·check·uninstall) ──
FX="$SB/fx"; mkdir -p "$FX/tdd" "$FX/sh"
cat >"$FX/tdd/machines.yml" <<'EOF'
machines:
  - id: laptop
    platform: macos
    status: active
  - id: gpu-server
    platform: linux
    status: active
  - id: win11
    platform: windows
    status: planned
EOF
# 스텁은 repo 안 표식 파일로 실패를 흉내 낸다 — 원격(=clone) 쪽에서 읽혀야 하므로 커밋 대상이다
cat >"$FX/tdd/run-tdd.sh" <<'EOF'
#!/bin/bash
echo "stub run-tdd native=${FPM_TDD_NATIVE_REMOTE:-}"; [ -f "$(dirname "$0")/.fail" ] && { echo "FAIL stub-case"; exit 1; }; exit 0
EOF
cat >"$FX/sh/install.sh" <<'EOF'
#!/bin/bash
[ -f "$(dirname "$0")/.fail-install" ] && exit 1; echo "# fpm" >> "$HOME/.zshrc"
EOF
printf '#!/bin/bash\ngrep -q "# fpm" "$HOME/.zshrc"\n' >"$FX/sh/check.sh"
printf '#!/bin/bash\n: > "$HOME/.zshrc"\n' >"$FX/sh/uninstall.sh"
# 재생목록(Issue764) — 실 러너(run-playlist.sh·playlist-run.py·fbot-python.sh)를 그대로 싣고,
#   행은 run-tdd.sh 에 없는 «재생목록 전용» 스텁 2개다. 행 스텁은 표식 파일로 실패를 흉내 낸다
cp "$REPO/tdd/run-playlist.sh" "$REPO/tdd/playlist-run.py" "$FX/tdd/"
cp "$REPO/sh/fbot-python.sh" "$FX/sh/"
# bash 해석 모듈 — playlist-run.py 가 자기 트리의 hooks/lib/bash-resolve.py 로 bash 를 고른다. fixture 에 없으면 맨 "bash" 라
#   Windows 네이티브 python 에서 System32 의 WSL 스텁이 잡혀 «https://aka.ms/wslstore» rc 1 로 전 행이 실패한다(Issue770)
mkdir -p "$FX/plugins/fpm-core/hooks/lib"
cp "$REPO/plugins/fpm-core/hooks/lib/bash-resolve.py" "$FX/plugins/fpm-core/hooks/lib/"
cat >"$FX/tdd/playlist.md" <<'EOF'
# 재생목록

| #   | id         | 목표          | 실행                   | 상태 |
| :-- | :--------- | :------------ | :--------------------- | :--- |
| 1   | `pl-only`  | 재생목록 전용 | `bash tdd/pl_only.sh`  | ✅   |
| 2   | `pl-other` | 다른 행       | `bash tdd/pl_other.sh` | ✅   |
| 3   | `pl-auth`  | 저작 전용     | `bash tdd/pl_auth.sh` — 저작 머신 전용(소비자에 도구 없음) | ✅   |
EOF
cat >"$FX/tdd/pl_only.sh" <<'EOF'
#!/bin/bash
echo "PL_ONLY_RAN native=${FPM_TDD_NATIVE_REMOTE:-}"; [ -f "$(dirname "$0")/.fail-pl" ] && { echo "FAIL pl-only"; exit 1; }; exit 0
EOF
printf '#!/bin/bash\necho PL_OTHER_RAN\n' >"$FX/tdd/pl_other.sh"
printf '#!/bin/bash\necho PL_AUTH_RAN\nexit 3\n' >"$FX/tdd/pl_auth.sh"   # 소비자엔 도구가 없어 rc 3(partial) 이 되는 행
chmod +x "$FX"/tdd/*.sh "$FX"/sh/*.sh
printf 'results/\n' >"$FX/tdd/.gitignore"
g() { git -C "$FX" -c core.hooksPath=/dev/null -c user.name=t -c user.email=t@t -c commit.gpgsign=false "$@"; }
g init -q && g add -A && g commit -qm base
OLD_SHA="$(g rev-parse HEAD)"; OLD_TREE="$(g rev-parse HEAD^{tree})"
echo "v2" >"$FX/tdd/v2.txt"; g add -A && g commit -qm v2
HEAD_TREE="$(g rev-parse HEAD^{tree})"

# ── 가짜 ssh·scp: 옵션을 건너뛰고 원격 명령을 로컬에서 돌린다 ──
BIN="$SB/bin"; mkdir -p "$BIN"
cat >"$BIN/ssh" <<'EOF'
#!/bin/bash
while [ $# -gt 0 ]; do case "$1" in -o) shift 2 ;; -*) shift ;; *) break ;; esac; done
target="$1"; shift; cmd="$*"
echo "ssh $target :: $cmd" >>"$FAKE_LOG"
case "${FAKE_SSH_MODE:-up}" in
  down) exit 255 ;;
  wake) [ -f "$FAKE_WAKE_FLAG" ] || exit 255 ;;
  drop) case "$cmd" in *"bash -s"*) exit 255 ;; esac ;;
esac
[ -n "$cmd" ] || exit 0
exec bash -c "$cmd"
EOF
cat >"$BIN/scp" <<'EOF'
#!/bin/bash
while [ $# -gt 0 ]; do case "$1" in -o) shift 2 ;; -*) shift ;; *) break ;; esac; done
echo "scp $*" >>"$FAKE_LOG"
[ "${FAKE_SSH_MODE:-up}" = down ] && exit 1
src="${1#*:}"; dst="${2#*:}"
bash -c "cp $src \"$dst\""
EOF
chmod +x "$BIN/ssh" "$BIN/scp"

RT="$SB/remote-tmp"; mkdir -p "$RT"
CONF="$SB/remote.local.sh"
printf 'FPM_TDD_SSH_laptop=secret-host-xyz\n' >"$CONF"
run() {  # 인자 = run-remote.sh 인자. 결과: OUT·RC
    : >"$SB/fake.log"
    OUT="$(env TMPDIR="$RT" FAKE_LOG="$SB/fake.log" FAKE_WAKE_FLAG="$SB/woke" \
        FPM_TDD_SSH_BIN="$BIN/ssh" FPM_TDD_SCP_BIN="$BIN/scp" \
        FPM_TDD_REMOTE_CONF="$CONF" FPM_TDD_RESULTS_DIR="$SB/results" \
        FPM_TDD_WAKE_POLL=1 FPM_TDD_WAKE_TIMEOUT=4 \
        bash "$S" --repo "$FX" "$@" 2>&1)"; RC=$?
}
leftover() { ls -d "$RT"/fpm-remote.* 2>/dev/null | wc -l | tr -d ' '; }

# ① 정상
FAKE_SSH_MODE=up run --machine laptop
check "① 정상 → rc 0" "$RC" "0"
has "① result=pass" "$OUT" "result=pass"
check "① 원격 임시 디렉토리 잔존 0" "$(leftover)" "0"
check "① 로그 회수(tdd.log)" "$(ls "$SB"/results/*/tdd.log 2>/dev/null | wc -l | tr -d ' ')" "1"
# ⑬ 원격 실행 표식
grep -q "native=1" "$SB"/results/*/tdd.log 2>/dev/null && ok "⑬ 원격 실행이 FPM_TDD_NATIVE_REMOTE=1 을 내보냄" || fail "⑬ FPM_TDD_NATIVE_REMOTE 미전달"
# ⑩ 이력 없음 · 트리 일치
has "⑩ 원격 이력 1커밋" "$OUT" "history=1"
has "⑩ 원격 트리 = 후보 트리" "$OUT" "tree=ok"
# ⑪ 로컬 설정 대상 · 출력 비노출
case "$(cat "$SB/fake.log")" in *"ssh secret-host-xyz"*) ok "⑪ 로컬 설정의 ssh 대상 사용" ;; *) fail "⑪ 로컬 설정의 ssh 대상 사용" ;; esac
hasnt "⑪ 출력에 ssh 대상 이름 없음" "$OUT" "secret-host-xyz"

# ② 무응답 · 기동 명령 없음
FAKE_SSH_MODE=down run --machine laptop
check "② 무응답·기동 없음 → rc 3" "$RC" "3"
has "② result=partial" "$OUT" "result=partial"
hasnt "② PASS 로 새지 않음" "$OUT" "result=pass"

# ③ 기동 명령 실패
printf 'FPM_TDD_SSH_laptop=secret-host-xyz\nFPM_TDD_WAKE_laptop="false"\n' >"$CONF"
FAKE_SSH_MODE=down run --machine laptop
check "③ 기동 명령 실패 → rc 3" "$RC" "3"
has "③ result=partial" "$OUT" "result=partial"

# ④ 기동 → 응답
rm -f "$SB/woke"
printf 'FPM_TDD_SSH_laptop=secret-host-xyz\nFPM_TDD_WAKE_laptop="touch %s"\n' "$SB/woke" >"$CONF"
FAKE_SSH_MODE=wake run --machine laptop
check "④ 기동 후 응답 → rc 0" "$RC" "0"
printf 'FPM_TDD_SSH_laptop=secret-host-xyz\n' >"$CONF"

# ⑤ 중도 끊김
FAKE_SSH_MODE=drop run --machine laptop
check "⑤ 원격 실행 중 끊김 → rc 3" "$RC" "3"
has "⑤ result=partial" "$OUT" "result=partial"
check "⑤ 원격 정리 수행(잔존 0)" "$(leftover)" "0"

# ⑥ 원격 테스트 실패
touch "$FX/tdd/.fail"; g add -A && g commit -qm fail-tdd
FAKE_SSH_MODE=up run --machine laptop
check "⑥ 원격 테스트 실패 → rc 1" "$RC" "1"
has "⑥ result=fail" "$OUT" "result=fail"
check "⑥ 원격 정리(잔존 0)" "$(leftover)" "0"
g rm -q tdd/.fail && g commit -qm unfail

# ⑦ 샌드박스 install 실패
touch "$FX/sh/.fail-install"; g add -A && g commit -qm fail-install
FAKE_SSH_MODE=up run --machine laptop
check "⑦ 샌드박스 install 실패 → rc 1" "$RC" "1"
has "⑦ sandbox_fail 보고" "$OUT" "sandbox_fail="
g rm -q sh/.fail-install && g commit -qm unfail2

# ⑧ 입력 오류
FAKE_SSH_MODE=up run
check "⑧ --machine 없음 → rc 2" "$RC" "2"
FAKE_SSH_MODE=up run --machine nosuch
check "⑧ 명부에 없는 id → rc 2" "$RC" "2"

# ⑨ planned
FAKE_SSH_MODE=up run --machine win11
check "⑨ planned 머신 → rc 3" "$RC" "3"
has "⑨ 사유에 status=planned" "$OUT" "planned"

# ⑫ --candidate 과거 커밋
FAKE_SSH_MODE=up run --machine gpu-server --candidate "$OLD_SHA"
check "⑫ --candidate 과거 커밋 → rc 0" "$RC" "0"
has "⑫ 후보 식별자 = 과거 커밋" "$OUT" "candidate=${OLD_SHA:0:7}"
has "⑫ 과거 트리 전송(tree=ok)" "$OUT" "tree=ok"
[ "$OLD_TREE" != "$HEAD_TREE" ] && ok "⑫ fixture 전제: 과거·HEAD 트리 상이" || fail "⑫ fixture 전제"

# ⑭ 케이스 bundle-in-sync — 원격 표식에서 skip (실 repo 의 케이스를 그대로 돌린다)
run="$(python3 -c '
import sys, yaml
for c in yaml.safe_load(open(sys.argv[1]))["cases"]:
    if c["id"] == "bundle-in-sync": print(c["run"])' "$REPO/tdd/cases/deploy.yml" 2>/dev/null)"
if [ -z "$run" ]; then fail "⑭ 케이스 추출 실패"; else
    out="$(env REPO_DIR="$REPO" FPM_TDD_NATIVE_REMOTE=1 bash -c "$run" 2>/dev/null)"
    case "$out" in skip*) ok "⑭ bundle-in-sync 가 원격 표식에서 skip" ;; *) fail "⑭ bundle-in-sync → '$out' (skip 기대)" ;; esac
fi

# ⑮ 케이스 bundle-in-sync — 미러(저작 트리 판별자 scripts/fpm-sync.sh 부재)에서 skip (Issue724)
#   미러에도 fpm-bundle-sync.sh 는 반출되지만 --check 가 «심링크 아님» 으로 중단돼 상시 DRIFT 였다.
#   대조군: 저작 트리(fpm-sync.sh 있음)에서 번들이 진짜 표류하면 skip 으로 가려지지 않고 DRIFT 여야 한다.
if [ -n "$run" ]; then
    MR="$SB/mirror"; AU="$SB/author"; mkdir -p "$MR/scripts" "$AU/scripts"
    printf '#!/bin/sh\necho "services/hub 가 심볼릭 링크 아님 — hub 2원화 부활"; exit 1\n' >"$MR/scripts/fpm-bundle-sync.sh"
    cp "$MR/scripts/fpm-bundle-sync.sh" "$AU/scripts/fpm-bundle-sync.sh"; : >"$AU/scripts/fpm-sync.sh"
    chmod +x "$MR/scripts/fpm-bundle-sync.sh" "$AU/scripts/fpm-bundle-sync.sh"
    out="$(env -u FPM_TDD_NATIVE_REMOTE REPO_DIR="$MR" bash -c "$run" 2>/dev/null)"
    case "$out" in skip*) ok "⑮ 미러(fpm-sync.sh 없음)에서 bundle-in-sync skip" ;; *) fail "⑮ 미러 → '$out' (skip 기대)" ;; esac
    out="$(env -u FPM_TDD_NATIVE_REMOTE REPO_DIR="$AU" bash -c "$run" 2>/dev/null)"
    check "⑮ 저작 트리 표류는 skip 으로 가려지지 않음(DRIFT)" "$out" "DRIFT"
fi

# ── 재생목록 행 원격 실행 (Issue764) ──
#   run-tdd.sh 만 돌면 재생목록에만 있는 행(ex) 189 open-host-762_4)이 «3 OS 통과» 에서 빠진다.
lastres() { ls -dt "$SB"/results/remote-* 2>/dev/null | head -1; }
# 결과 폴더 이름은 초 단위라 연달아 돈 실행이 같은 폴더를 공유한다 — 케이스마다 비워 앞 케이스의 로그를 읽지 않게
prun() { rm -rf "$SB/results"; run "$@"; }
plrow() { awk -F'\t' -v k="$2" '$1 == k { print $2 }' "$1/playlist-rows.tsv" 2>/dev/null; }

# ⑯ --only 로 고른 재생목록 전용 행이 원격 결과에 잡힌다
FAKE_SSH_MODE=up prun --machine laptop --only pl-only
check "⑯ --only pl-only → rc 0" "$RC" "0"
has "⑯ result=pass" "$OUT" "result=pass"
has "⑯ 판정 줄에 재생목록 요약" "$OUT" "playlist=1/1"
R="$(lastres)"
check "⑯ 원격 결과 rows 에 pl-only=pass" "$(plrow "$R" pl-only)" "pass"
grep -q "PL_ONLY_RAN native=1" "$R/playlist.log" 2>/dev/null && ok "⑯ 원격 playlist.log 에 행 실행 흔적(native=1)" || fail "⑯ playlist.log 에 PL_ONLY_RAN 없음"
grep -q "PL_OTHER_RAN" "$R/playlist.log" 2>/dev/null && fail "⑯ 고르지 않은 행(pl-other)까지 돌았다" || ok "⑯ 고르지 않은 행은 안 돈다"
check "⑯ 원격 정리(잔존 0)" "$(leftover)" "0"

# ⑰ 명부에 없는 행 id → rc 2, 머신에 닿기 전에
FAKE_SSH_MODE=up prun --machine laptop --only nosuch
check "⑰ 없는 행 id → rc 2" "$RC" "2"
check "⑰ 머신 무접촉(ssh 호출 0)" "$(grep -c '^ssh ' "$SB/fake.log")" "0"

# ⑱ 원격 재생목록 행 실패 → rc 1
touch "$FX/tdd/.fail-pl"; g add -A && g commit -qm fail-pl
FAKE_SSH_MODE=up prun --machine laptop --only pl-only
check "⑱ 재생목록 행 실패 → rc 1" "$RC" "1"
has "⑱ result=fail" "$OUT" "result=fail"
check "⑱ rows 에 pl-only=fail" "$(plrow "$(lastres)" pl-only)" "fail"
g rm -q tdd/.fail-pl && g commit -qm unfail-pl

# ⑲ --changed — 후보 커밋(기본 base = 후보^)이 바꾼 파일이 닿는 행만
printf '#!/bin/bash\necho "PL_ONLY_RAN v2 native=${FPM_TDD_NATIVE_REMOTE:-}"\n' >"$FX/tdd/pl_only.sh"; g add -A && g commit -qm touch-pl-only
FAKE_SSH_MODE=up prun --machine laptop --changed
check "⑲ --changed → rc 0" "$RC" "0"
has "⑲ 판정 줄에 재생목록 요약" "$OUT" "playlist=1/1"
R="$(lastres)"
check "⑲ 닿는 행 pl-only=pass" "$(plrow "$R" pl-only)" "pass"
grep -q "PL_OTHER_RAN" "$R/playlist.log" 2>/dev/null && fail "⑲ 닿지 않는 행(pl-other)까지 돌았다" || ok "⑲ 닿지 않는 행은 안 돈다"

# ⑳ --changed — 후보 커밋이 어느 행에도 닿지 않으면 재생목록은 0행(돌리지 않음), 나머지는 그대로
echo v3 >"$FX/tdd/v2.txt"; g add -A && g commit -qm unrelated
FAKE_SSH_MODE=up prun --machine laptop --changed
check "⑳ 닿는 행 0 → rc 0" "$RC" "0"
has "⑳ 판정 줄에 playlist=0행" "$OUT" "playlist=0행"
[ -f "$(lastres)/playlist.log" ] && fail "⑳ 0행인데 원격 재생목록이 돌았다" || ok "⑳ 0행이면 원격 재생목록 미실행"

# ㉑ --changed-base 로 기준을 덮어쓰면 그 사이 변경이 닿는 행
FAKE_SSH_MODE=up prun --machine laptop --changed-base HEAD~2
has "㉑ --changed-base HEAD~2 → pl-only 포함" "$OUT" "playlist=1/1"

# ㉒ 플래그 없으면 종전대로 재생목록을 돌리지 않는다(출고 native 행 계약 불변)
FAKE_SSH_MODE=up prun --machine laptop
check "㉒ 플래그 없음 → rc 0" "$RC" "0"
hasnt "㉒ 판정 줄에 playlist 없음" "$OUT" "playlist="
[ -f "$(lastres)/playlist.log" ] && fail "㉒ 플래그 없이 재생목록이 돌았다" || ok "㉒ 플래그 없으면 재생목록 미실행"

# ㉓ --only 와 --changed 는 함께 쓸 수 없다
FAKE_SSH_MODE=up prun --machine laptop --only pl-only --changed
check "㉓ --only + --changed → rc 2" "$RC" "2"

# ㉕ --gate — 출고 게이트 모드(Issue766): 직전 출고 태그..후보 사이 변경이 닿는 행을 원격에 싣는다
#   fixture 이력: base → v2 → touch-pl-only(pl_only.sh) → unrelated.  태그 v0.1.0 을 base 에 달면
#   태그..HEAD 에 pl_only.sh 변경이 들어 있다(HEAD^ 기준 --changed 로는 안 닿는다 = ⑳)
g tag v0.1.0 "$OLD_SHA"
FAKE_SSH_MODE=up prun --machine laptop --gate
check "㉕ --gate → rc 0" "$RC" "0"
has "㉕ 판정 줄에 재생목록 요약(playlist=1/1)" "$OUT" "playlist=1/1"
has "㉕ 기준이 직전 출고 태그 커밋" "$OUT" "${OLD_SHA:0:7}.."
R="$(lastres)"
check "㉕ 태그 이후 변경이 닿는 행 pl-only=pass" "$(plrow "$R" pl-only)" "pass"
grep -q "PL_OTHER_RAN" "$R/playlist.log" 2>/dev/null && fail "㉕ 닿지 않는 행까지 돌았다" || ok "㉕ 닿지 않는 행은 안 돈다"

# ㉖ --gate + --changed-base — 기준 명시가 태그 탐지보다 우선
FAKE_SSH_MODE=up prun --machine laptop --gate --changed-base HEAD
has "㉖ 기준 HEAD → 0행(명시가 우선)" "$OUT" "playlist=0행"

# ㉗ --gate 인데 직전 출고 태그가 없으면 rc 2 — 조용히 0행으로 통과하지 않는다
g tag -d v0.1.0 >/dev/null
FAKE_SSH_MODE=up prun --machine laptop --gate
check "㉗ 태그 없음 → rc 2" "$RC" "2"
has "㉗ 사유에 직전 출고 태그" "$OUT" "직전 출고 태그"
check "㉗ 머신 무접촉(ssh 호출 0)" "$(grep -c '^ssh ' "$SB/fake.log")" "0"

# ㉘ --gate 와 --only 는 함께 쓸 수 없다
g tag v0.1.0 "$OLD_SHA"
FAKE_SSH_MODE=up prun --machine laptop --gate --only pl-only
check "㉘ --gate + --only → rc 2" "$RC" "2"

# ㉙ 출고 재생목록(tdd/release.md)의 native 행 3개(4·5·6)가 --gate 를 부른다 — 배선이 빠지면 «3 OS 통과» 가 재생목록을 뺀다
for m in laptop gpu-server win-pc; do
  grep -E '^\| [0-9]+ +\| `native-' "$REPO/tdd/release.md" | grep -q "run-remote.sh --machine $m --gate" \
    && ok "㉙ release.md native 행($m)이 --gate 를 부른다" || fail "㉙ release.md native 행($m)에 --gate 없음"
done

# ㉚ 저작 머신 전용 행(Issue769) — 실행 열에 `저작 머신 전용` 을 적은 행은 소비자(원격)에 도구가 없어 영구 partial 이 된다.
#   게이트(--changed·--gate)는 그 행을 싣지 않는다 — «3 OS 통과» 가 영원히 못 닿는 행 때문에 partial 로 깨지지 않게.
#   (이 행은 저작 머신의 `bash tdd/run-playlist.sh` 에서는 그대로 돈다 — 제외는 원격 선택에서만)
printf '#!/bin/bash\necho "PL_ONLY_RAN v4"\n' >"$FX/tdd/pl_only.sh"
printf '#!/bin/bash\necho PL_AUTH_RAN v4\nexit 3\n' >"$FX/tdd/pl_auth.sh"; g add -A && g commit -qm touch-both
FAKE_SSH_MODE=up prun --machine laptop --changed
check "㉚ --changed: 저작 전용 행은 싣지 않아 rc 0" "$RC" "0"
has "㉚ 판정 줄 playlist=1/1(pl-auth 제외)" "$OUT" "playlist=1/1"
has "㉚ 제외 사실을 출력에 남긴다(조용히 빼지 않는다)" "$OUT" "저작 머신 전용"
grep -q "PL_AUTH_RAN" "$(lastres)/playlist.log" 2>/dev/null && fail "㉚ 저작 전용 행이 원격에서 돌았다" || ok "㉚ 저작 전용 행은 원격에서 안 돈다"
FAKE_SSH_MODE=up prun --machine laptop --gate --changed-base "$OLD_SHA"
check "㉚ --gate: 저작 전용 행 제외 rc 0" "$RC" "0"

# ㉛ --only 로 명시하면 제외하지 않는다 — 고른 것은 정직하게 돈다(partial 이 그대로 드러난다)
FAKE_SSH_MODE=up prun --machine laptop --only pl-auth
check "㉛ --only pl-auth → partial rc 3 (제외 안 함)" "$RC" "3"

# ㉜ 전건 판정(러너 파일 변경)에서도 저작 전용 행은 빠진다 — 전건이 «전 행 id 목록 − 저작 전용» 으로 확정된다
echo "# touch" >>"$FX/tdd/playlist-run.py"; g add -A && g commit -qm touch-runner
FAKE_SSH_MODE=up prun --machine laptop --changed
check "㉜ 전건 판정도 저작 전용 제외 → rc 0" "$RC" "0"
has "㉜ playlist=2/2 (pl-only·pl-other)" "$OUT" "playlist=2/2"

# ㉝ stdin 을 읽는 행이 있어도 원격 페이로드(bash -s 가 stdin 에서 읽는다)가 잘리지 않는다(Issue769)
#   — 자식이 stdin 을 먹으면 뒤쪽 샌드박스 단계가 «SBX: unbound variable» 로 사라져 sandbox_fail 이 없고 result=fail 이 된다
printf '#!/bin/bash\necho PL_OTHER_RAN\ncat >/dev/null 2>&1\nexit 0\n' >"$FX/tdd/pl_other.sh"; chmod +x "$FX/tdd/pl_other.sh"
g add -A && g commit -qm stdin-reader
FAKE_SSH_MODE=up prun --machine laptop --only pl-other
check "㉝ stdin 읽는 행 → rc 0" "$RC" "0"
has "㉝ 샌드박스 단계가 살아 있다(sandbox_fail=0)" "$OUT" "sandbox_fail=0"

# ㉞ 원격 비로그인 셸 PATH 에 ~/.local/bin 이 실린다(Issue776) — `ssh host 'bash -s'` 는 로그인 셸이 아니라 ~/.profile 의
#   PATH 추가가 안 먹는다. 공식 설치본 claude 가 ~/.local/bin 에 있어 `release-marketplace-install` 이 «claude CLI 없음» rc 3 으로 새고 있었다
mkdir -p "$SB/lbhome/.local/bin"; printf '#!/bin/bash\necho probe\n' >"$SB/lbhome/.local/bin/fpm-localbin-probe"; chmod +x "$SB/lbhome/.local/bin/fpm-localbin-probe"
printf '#!/bin/bash\ncommand -v fpm-localbin-probe >/dev/null 2>&1 && echo LOCALBIN_OK || { echo LOCALBIN_MISSING; exit 1; }\n' >"$FX/tdd/pl_other.sh"
g add -A && g commit -qm localbin-probe
HOME_BAK="$HOME"; HOME="$SB/lbhome" FAKE_SSH_MODE=up prun --machine laptop --only pl-other; HOME="$HOME_BAK"
check "㉞ ~/.local/bin 의 도구가 원격 행에서 보인다 → rc 0" "$RC" "0"
grep -q LOCALBIN_OK "$(lastres)/playlist.log" 2>/dev/null && ok "㉞ playlist.log 에 LOCALBIN_OK" || fail "㉞ ~/.local/bin 이 PATH 에 없다"

# ㉔ 재생목록 러너의 bash 해석 — Windows 네이티브 python 의 맨 "bash" 는 System32 WSL 스텁이다
#   (2026.11.16 jpc1 실측: 189 행이 «https://aka.ms/wslstore» rc 1). 번들 단일 지점 bash-resolve.py 로 Git Bash 를 고른다
got="$(python3 - "$REPO/tdd/playlist-run.py" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("plrun", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
git = r"C:\Program Files\Git\bin\bash.exe"
print(m.bash_bin(env={"ProgramFiles": r"C:\Program Files"}, is_windows=True, exists=lambda p: p == git))
print(m.bash_bin(env={}, is_windows=True, exists=lambda p: False))
PY
)"
check "㉔ Windows → Git Bash 절대경로(WSL 스텁 아님)" "$(printf '%s\n' "$got" | sed -n 1p)" 'C:\Program Files\Git\bin\bash.exe'
check "㉔ Windows·Git Bash 없음 → 판정 불능(None), 맨 bash 로 폴백 안 함" "$(printf '%s\n' "$got" | sed -n 2p)" "None"

echo "── PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
