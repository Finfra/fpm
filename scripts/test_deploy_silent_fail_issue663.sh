#!/bin/bash
# test_deploy_silent_fail_issue663.sh — Issue663_2 회귀 테스트 (tdd playlist `deploy-silent-fail`)
#
# 출고 경로의 침묵 실패(R3)를 막는다. 실패가 «성공처럼» 지나가던 4곳:
#   A. 소비자 페이로드 plugin 재설치 — `marketplace update || true` 뒤 uninstall 을 무조건 해서, 카탈로그 갱신이
#      실패해도 기존 설치를 지우고 install 실패 시 소비자에 플러그인이 0개로 남았다. 설치 판도 확인하지 않았다.
#   B. deploy 미러 push — branch push 실패는 🚨 로그만 남기고 «✅ 배포 완료» 와 rc 0, 태그 push 는 `|| true` 라
#      GitHub 에 태그가 없는데도 Release 생성까지 진행했다. 실패 뒤에도 prj20 마켓 게시가 이어졌다.
#   C. Windows 원격 로그 필터 `grep -v "fpm.sh: No such"` — 소비자 로그인 셸이 없는 fpm.sh 를 source 하는
#      환경 결함을 로그에서 지웠다(D4: Windows 에서 안 되면 기능 미성립 — 숨기면 발견 경로가 0).
#
# 격리: 임시 디렉토리 · claude/gh stub · 로컬 bare repo(origin). 대상 함수는 실물 fpm-sync.sh 에서 추출(재구현 금지).
# 실행: bash scripts/test_deploy_silent_fail_issue663.sh
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SYNC="$REPO/scripts/fpm-sync.sh"
PAYLOAD="$REPO/scripts/fpm-consumer-propagate-payload.sh"
SB="$(mktemp -d "${TMPDIR:-/tmp}/deploy-silent.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (missing '$3' in: $(printf '%s' "$2" | tr '\n' '|' | cut -c1-300))"; fi; }
hasnt() { if printf '%s\n' "$2" | grep -qF -- "$3"; then fail "$1 (unexpected '$3')"; else ok "$1"; fi; }
export GIT_CONFIG_GLOBAL=/dev/null
# grep 은 바이트 단위로 — Git Bash(ko_KR.UTF-8) grep 은 4바이트 이모지(🚨) 리터럴을 못 찾는다(Issue770 · jpc1 실측 — fg1 UTF-8 grep 과 같은 처방)
grep() { LC_ALL=C command grep "$@"; }

echo "[test_deploy_silent_fail_issue663]"

# ── A. 소비자 페이로드 plugin 재설치 ─────────────────────────────────────────
#   ⚠️ 페이로드는 PATH 앞에 `$HOME/.local/bin` 을 고정한다 — HOME 을 샌드박스로 바꾸지 않으면 stub 대신
#      **실제 claude** 가 불려 이 머신에 플러그인을 설치·제거한다(2026-10-27 초판 실측: jm4 에 fpm-core 설치됨).
#      stub 을 그 자리에 두고, stub 이 안 불렸으면 즉시 중단한다.
FH="$SB/home"; BIN="$FH/.local/bin"; mkdir -p "$BIN"; CALLS="$SB/claude.calls"
cat > "$BIN/claude" <<'EOF'
#!/bin/bash
echo "$*" >> "$CLAUDE_CALLS"
case "$1 $2" in
  "plugin marketplace") exit "${MKT_RC:-0}" ;;
  "plugin uninstall")   exit 0 ;;
  "plugin install")     n=$(grep -c '^plugin install' "$CLAUDE_CALLS"); [ "$n" -gt "${INSTALL_FAILS:-0}" ] || exit 1; exit 0 ;;
  "plugin list")        printf '[{"id": "other@x", "version": "9.9.9"}, {"id": "fpm-core@f-claude-plugins", "version": "%s", "scope": "user"}]\n' "${LIST_VER:-0.8.3}" ;;
esac
EOF
chmod +x "$BIN/claude"
CL="$SB/clone"; mkdir -p "$CL"; echo "0.8.3" > "$CL/VERSION"

payload() {  # 환경을 받아 FPMR 줄만 돌려준다 (hub 재기동·healthz 는 stub · 대기 0)
  : > "$CALLS"
  env HOME="$FH" PATH="$BIN:$PATH" CLAUDE_CALLS="$CALLS" FPM_CLONE="$CL" FPM_PROP_RESTART_CMD=true FPM_PROP_WAIT=0 \
      FPM_PROP_PORT=1 "$@" bash "$PAYLOAD" 2>/dev/null | grep '^FPMR'
}

out="$(payload MKT_RC=1)"
if [ ! -s "$CALLS" ]; then echo "  ABORT stub claude 가 불리지 않았다 — 실제 claude 오호출 위험, 중단"; exit 1; fi
has   "A1 카탈로그 갱신 실패 → plugin_install=FAIL" "$out" "plugin_install=FAIL"
check "A1 카탈로그 갱신 실패 → 기존 설치를 지우지 않는다(uninstall 0회)" "$(grep -c '^plugin uninstall' "$CALLS")" "0"

out="$(payload INSTALL_FAILS=1)"
has   "A2 install 1회 실패 → 재시도로 ok" "$out" "plugin_install=ok"
check "A2 install 은 2회 시도" "$(grep -c '^plugin install' "$CALLS")" "2"

out="$(payload INSTALL_FAILS=5)"
has   "A3 install 2회 실패 → FAIL" "$out" "plugin_install=FAIL"
has   "A3 FAIL 은 «제거된 상태» 와 복구 명령을 말한다" "$out" "claude plugin install fpm-core@f-claude-plugins"

out="$(payload)"
has   "A4 정상 → plugin_install=ok" "$out" "plugin_install=ok"
has   "A4 설치 판 보고" "$out" "plugin_version=0.8.3"

out="$(payload LIST_VER=0.8.2)"
has   "A5 설치 판 ≠ clone VERSION → FAIL" "$out" "plugin_version=FAIL"

# ── B. deploy 미러 push ──────────────────────────────────────────────────
FUNCS="$SB/funcs.sh"
for fn in gh_release_create deploy_push_mirror; do
  awk -v f="$fn" '$0 ~ "^"f"\\(\\) \\{" {p=1} p {print} p && /^}/ {p=0}' "$SYNC" >> "$FUNCS"
done
check "B0 deploy_push_mirror 함수가 있다(push 단계 단일 지점)" "$(grep -c '^deploy_push_mirror() {' "$SYNC")" "1"

G() { git -C "$1" -c user.name=t -c user.email=t@t "${@:2}"; }
cat > "$SB/gh" <<'EOF'
#!/bin/bash
echo "$*" >> "$GH_CALLS"
case "$1 $2" in "release view") exit 1 ;; "release create") exit 0 ;; esac
EOF
chmod +x "$SB/gh"
mkmirror() {  # $1=이름 $2=pre-receive 거부 패턴(빈칸=허용) → 미러 경로 출력
  local d="$SB/$1" bare="$SB/$1.git"
  git init -q --bare "$bare"
  if [ -n "$2" ]; then
    printf '#!/bin/bash\nwhile read o n r; do case "$r" in %s) echo "reject $r" >&2; exit 1 ;; esac; done\n' "$2" > "$bare/hooks/pre-receive"
    chmod +x "$bare/hooks/pre-receive"
  fi
  mkdir -p "$d" && echo m > "$d/README"
  git -C "$d" init -q -b main && G "$d" add -A && G "$d" commit -q -m m0
  #   gh_release_create 는 origin 이 GitHub 여야 저장소를 읽는다 — URL 은 GitHub 로 두고 push 만 로컬 bare 로 돌린다
  git -C "$d" remote add origin git@github.com:Finfra/fpm.git
  git -C "$d" config url."$bare".pushInsteadOf git@github.com:Finfra/fpm.git
  git -C "$d" push -q -u origin main 2>/dev/null
  echo x >> "$d/README" && G "$d" commit -qam m1
  G "$d" tag -f v0.1.0 >/dev/null
  printf '%s' "$d"
}
runpush() {  # $1=미러 → "rc|로그"
  local o rc
  : > "$SB/gh.calls"
  o="$( ( DST="$1"; export GH_CALLS="$SB/gh.calls"; FPM_GH_BIN="$SB/gh"
          log() { printf '%s\n' "$1"; }
          . "$FUNCS"; deploy_push_mirror 0.1.0 ) 2>&1)"; rc=$?
  printf '%s|%s' "$rc" "$o"
}

M="$(mkmirror okm '')"
r="$(runpush "$M")"
check "B1 정상 push → rc 0" "${r%%|*}" "0"
check "B1 정상 push → 원격에 태그" "$(git -C "$SB/okm.git" tag -l v0.1.0)" "v0.1.0"
has   "B1 정상 push → Release 생성" "$(cat "$SB/gh.calls")" "release create v0.1.0"

M="$(mkmirror tagm 'refs/tags/*')"
r="$(runpush "$M")"
check "B2 태그 push 실패 → rc 1" "${r%%|*}" "1"
has   "B2 태그 push 실패를 🚨 로 고지" "${r#*|}" "🚨"
hasnt "B2 태그 없이 Release 를 만들지 않는다" "$(cat "$SB/gh.calls")" "release create"

M="$(mkmirror brm 'refs/heads/*')"
r="$(runpush "$M")"
check "B3 branch push 실패 → rc 1" "${r%%|*}" "1"
check "B3 branch push 실패 → 태그도 올리지 않는다" "$(git -C "$SB/brm.git" tag -l v0.1.0)" ""

#   do_deploy 배선(정적): push 실패면 마켓 게시 앞에서 실패 rc 로 끝나고 «✅ 배포 완료» 를 말하지 않는다
res="$(python3 - "$SYNC" <<'PY'
import re, sys
s = open(sys.argv[1], encoding="utf-8").read()
m = re.search(r"^do_deploy\(\) \{.*?^\}", s, re.S | re.M)
body = m.group(0) if m else ""
def at(p): x = re.search(p, body); return x.start() if x else -1
bad = []
if at(r'deploy_push_mirror "\$NEW" \|\| deploy_fail=1') < 0: bad.append("push-rc-captured")
fail_ret = at(r'if \[ "\$deploy_fail" = 1 \]')
if not (0 <= fail_ret < at(r'if \[ "\$with_mkt" = 1 \]')): bad.append("fail-before-marketplace")
if not (0 <= fail_ret < at(r'log "✅ 배포 완료')): bad.append("fail-before-success-log")
if re.search(r'git -C "\$DST" tag -f "v\$NEW"[^\n]*\|\| true', body): bad.append("mirror-tag-swallowed")
print("ok" if not bad else ",".join(bad))
PY
)"
check "B4 do_deploy: push 실패 rc 전파 · 마켓 게시·완료 로그 앞에서 중단 · 미러 태그 실패 비삼킴" "$res" "ok"
check "B6 prj20 push 실패 → exit 1 («✅ publish 완료» 로 끝나지 않는다)" "$(grep -A2 '🚨 prj20 push 실패' "$SYNC" | grep -c 'exit 1')" "1"
check "B5 deploy 경로에 태그 push 삼킴(|| true) 없음" "$(grep -cE 'push -f origin "v\$NEW"[^#]*\|\| true' "$SYNC")" "0"

# ── C. Windows 원격 로그 필터 ─────────────────────────────────────────────
for f in scripts/fpm-post-release.sh scripts/fpm-ship-verify.sh scripts/fpm-consumer-propagate.sh tdd/run-remote.sh; do
  check "C1 $f 가 'fpm.sh: No such' 를 거르지 않는다" "$(grep -c 'fpm.sh: No such' "$REPO/$f")" "0"
done
LIB="$REPO/scripts/fpm-remote-log.sh"
if [ -f "$LIB" ]; then
  log="$SB/r.log"
  printf 'FPMR host=w\nbash: /c/Users/x/_git/fpm/sh/fpm.sh: No such file or directory\n' > "$log"
  ( . "$LIB"; remote_log_annotate "$log" )
  has "C2 로그인 셸 결함을 FPMR WARN 줄로 승격" "$(cat "$log")" "FPMR login_env=WARN"
  out="$(printf 'a\n** WARNING: connection is not using a post-quantum key exchange\nb\n' | ( . "$LIB"; remote_log_filter ))"
  check "C3 ssh 배너 잡음만 거른다" "$(printf '%s' "$out" | tr '\n' ' ')" "a b"
  for f in scripts/fpm-post-release.sh scripts/fpm-ship-verify.sh scripts/fpm-consumer-propagate.sh tdd/run-remote.sh; do
    check "C4 $f 가 공용 필터를 쓴다" "$(grep -c 'remote_log_annotate' "$REPO/$f")" "1"
  done
else
  fail "C2 scripts/fpm-remote-log.sh (원격 로그 판정 단일 지점) 부재"
fi

echo
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
