#!/bin/bash
# test_bundle_ledger_issue692.sh — Issue692 P3·P4·P6 회귀 테스트 (원장 도구·fpm-do 번들 배송)
#
# 왜: fpm-do(~/.bin 원본)·issue-tx.py·issue-closer-g·session-send/inbox/env-scrub 훅은 fpm-do 의 필수 경로인데
#   번들(plugins/fpm-core) 밖에 있어, 공개 소비자는 «위임은 되는데 완료 알림·정화·완료 이동이 조용히 빠지는»
#   상태를 받았다(설계 _doc_arch/fpm-delivery-ledger-tools.md §1-3). 이 테스트는 배송 계약을 고정한다.
#
#   [A] 격리 fixture — 임시 repo + 임시 HOME + 임시 원본 repo(FPM_DO_ORIGIN 로 실제 ~/.bin 을 건드리지 않는다)
#     A1 bin 동기 — 번들 bin/fpm-do 생성·바이트 동일·실행권한·핀 기록(원본 커밋 해시)
#     A2 멱등 — 재동기 후 --check rc 0
#     A3 원본 파일 dirty — 건너뛰고(번들 불변) 큰소리로 알리고 비0 rc (파일 단위 가드)
#     A4 원본 repo 의 **다른** 파일이 dirty — 막지 않는다 (판정은 repo 단위가 아니라 파일 단위)
#     A5 원본이 새 커밋으로 앞서면 --check 가 표류로 센다, 재동기 후 핀이 새 커밋으로 이동
#     A6 필수 편입 — hooks 3종·commands/issue-closer-g.md·sh/issue-tx.py 가 번들에 실리고, 지우면 --check 가 잡는다
#   [B] 실물(이 repo) — 선언·사본·설치 경로
#     B1 data/scar-manifest.yml 선언(hooks 3종 · commands issue-closer-g · bin fpm-do · sh issue-tx.py)
#     B2 번들 사본 존재·실행권한·핀(원본 repo 에 실재하는 커밋의 그 파일 == 번들 사본)
#     B3 번들 안에서 issue-tx.py 가 hooks/lib/issue-completion.py 를 상대 해석으로 찾는다(빈 HOME)
#     B4 commands/fpm-do.md 가 ${CLAUDE_PLUGIN_ROOT}/bin/fpm-do 를 부른다 (원본은 prj3 — 아래 PENDING 규칙)
#     B5 issue-closer-g 사본에 홈 절대 개발 경로(/Users/·$HOME/_git/___pm) 0건
#   [C] 설치 경로(P4) — install.sh rc 블록 PATH · uninstall 대칭 · check.sh rc 판정과 충돌 없음 (격리 repo 사본 + 임시 HOME)
#
# B4 PENDING 규칙: commands/fpm-do.md 는 prj3 원본의 동기 사본이라 번들에서 직접 못 고친다. prj3 원본이 아직 해당 줄을
#   갖지 않으면 «PENDING(prj3)» 로 표시하고 실패로 세지 않는다. STRICT_PRJ3=1 이면 실패로 센다.
#
# 실행: bash scripts/test_bundle_ledger_issue692.sh
set -u

# R1 하네스(tdd/run-release.sh)가 RELEASE_TEST_R1=1 을 주입하면 fpm-bundle-sync.sh 가 핀 기준 판정으로 바뀌어
#   샌드박스에서 «지금의 원본» 동기를 검사하는 이 테스트가 오판한다 — 개발 재생목록 green·R1 red(Issue783 B10 실측).
#   R1 모드가 필요한 단언은 그 줄에서만 명시적으로 켠다. 선례: test_bundle_sync_head_source_issue591.sh
unset RELEASE_TEST_R1

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# python 해석은 sh/fbot-python.sh 한 곳 — 맨 python3 는 Windows 스토어 스텁·구판을 잡는다 (재생목록 #105)
# shellcheck source=../sh/fbot-python.sh
. "$REPO/sh/fbot-python.sh"
fbot_resolve_python yaml || { echo "python(+pyyaml) 해석 실패 — 판정 불가"; exit 2; }
PY=("${FBOT_PY_ARGV[@]}")

SB="$(mktemp -d "${TMPDIR:-/tmp}/bundle-ledger.XXXXXX")"
SB="$(cd "$SB" && pwd)"   # TMPDIR 끝 슬래시로 생기는 «//» 를 정규화 — 설치 스크립트가 보는 경로와 맞춘다
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0; PENDING=0
ok()    { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail()  { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else fail "$1 (want='$3' got='$2')"; fi; }
has()   { if [ -e "$2" ]; then ok "$1"; else fail "$1 (없음: ${2#$SB/})"; fi; }
says()  { if printf '%s\n' "$2" | grep -qF -- "$3"; then ok "$1"; else fail "$1 (출력에 '$3' 없음)"; fi; }
nosays(){ if printf '%s\n' "$2" | grep -qF -- "$3"; then fail "$1 (출력에 '$3' 있음)"; else ok "$1"; fi; }
same()  { if cmp -s "$2" "$3"; then ok "$1"; else fail "$1 (바이트 불일치: ${2#$SB/})"; fi; }
isx()   { if [ -x "$2" ]; then ok "$1"; else fail "$1 (실행권한 없음: ${2#$SB/})"; fi; }
G() { git -c user.name=t -c user.email=t@t "$@"; }

HOOKS3="session-send.sh session-inbox.sh fbot-env-scrub.sh"

echo "[test_bundle_ledger_issue692]"

# ═══ [A] 격리 fixture ═══════════════════════════════════════════════════════
R="$SB/repo"; H="$SB/home"; L="$H/.claude"; O="$SB/origin"
B="$R/plugins/fpm-core"
mkdir -p "$R/scripts" "$R/sh" "$R/data/releases" "$B/services/hub" "$B/hooks" "$B/data" "$B/commands" \
         "$L/hooks" "$L/commands" "$L/sh" "$O" "$H"
cp "$REPO/scripts/fpm-bundle-sync.sh" "$R/scripts/"
cp "$REPO/sh/fbot-python.sh" "$R/sh/"
cp "$REPO/plugins/fpm-core/services/hub/fbot_review.py" "$B/services/hub/"
echo "# hub" > "$B/services/hub/server.py"
mkdir -p "$R/services"; ln -s ../plugins/fpm-core/services/hub "$R/services/hub"
echo "# old org" > "$B/hooks/fbot-org.py"
G -C "$R" init -q; G -C "$R" add -A; G -C "$R" commit -q -m base

# prj3 라이브(비 git — 작업트리가 원본)
echo "# new org" > "$L/hooks/fbot-org.py"
for n in $HOOKS3; do printf '#!/bin/bash\n# %s v1\nexit 0\n' "$n" > "$L/hooks/$n"; chmod +x "$L/hooks/$n"; done
printf '# issue-closer-g v1\n' > "$L/commands/issue-closer-g.md"
printf '#!/usr/bin/env python3\n# issue-tx v1\nprint("ok")\n' > "$L/sh/issue-tx.py"; chmod +x "$L/sh/issue-tx.py"

# ~/.bin 대역 — 별도 git repo. fpm-do 외에 다른 파일(do2.sh)도 둔다
printf '#!/usr/bin/env zsh\n# fpm-do v1\necho v1\n' > "$O/fpm-do"; chmod +x "$O/fpm-do"
echo "# 개인 셸 자산" > "$O/do2.sh"
G -C "$O" init -q; G -C "$O" add -A; G -C "$O" commit -q -m v1
SHA1="$(G -C "$O" log -1 --format=%H -- fpm-do)"
SYNC() { HOME="$H" FPM_DO_ORIGIN="$O/fpm-do" bash "$R/scripts/fpm-bundle-sync.sh" "$@" 2>&1; }

echo "- A1 bin 동기 — 사본·실행권한·핀"
out="$(SYNC --check)"; rc=$?
check "A1 --check rc 1 (번들 bin 없음 = 표류)" "$rc" "1"
says  "A1 --check 가 bin/fpm-do 지목" "$out" "bin/fpm-do"
out="$(SYNC)"; rc=$?
has   "A1 번들 bin/fpm-do 생성" "$B/bin/fpm-do"
same  "A1 원본과 바이트 동일" "$B/bin/fpm-do" "$O/fpm-do"
isx   "A1 실행권한" "$B/bin/fpm-do"
check "A1 핀 파일에 원본 커밋 해시" "$(grep -c "bin/fpm-do $SHA1" "$R/data/releases/bundle-bin-ref" 2>/dev/null)" "1"
nosays "A1 개인 셸 자산(do2.sh)은 싣지 않음" "$(ls "$B/bin")" "do2.sh"

echo "- A2 멱등"
out="$(SYNC --check)"; rc=$?
check "A2 --check rc 0" "$rc" "0"
says  "A2 판정 완료 표지" "$out" "판정 완료 rc=0"

G -C "$R" add -A; G -C "$R" commit -q -m "sync v1"   # 동기 결과를 커밋 — 미커밋 번들 파일 위로는 덮지 않는 가드(Issue519)와 겹치지 않게

echo "- A3 원본 파일 dirty — 파일 단위 가드"
printf '#!/usr/bin/env zsh\n# fpm-do WIP (미커밋)\necho wip\n' > "$O/fpm-do"
out="$(SYNC)"; rc=$?
check "A3 동기 rc 1 (건너뜀 = fail-loud)" "$rc" "1"
says  "A3 SKIP(dirty) 고지" "$out" "SKIP"
says  "A3 원본 경로 명시" "$out" "fpm-do"
check "A3 번들 사본 불변(WIP 미반출)" "$(grep -c 'WIP' "$B/bin/fpm-do")" "0"
check "A3 핀 불변" "$(grep -c "bin/fpm-do $SHA1" "$R/data/releases/bundle-bin-ref")" "1"
out="$(SYNC --check)"; rc=$?
check "A3 --check 도 비0" "$([ "$rc" -ne 0 ] && echo nonzero || echo zero)" "nonzero"
G -C "$O" checkout -q -- fpm-do   # 되돌림

echo "- A4 원본 repo 의 다른 파일 dirty 는 막지 않는다"
echo "# 미커밋 변경" >> "$O/do2.sh"
printf '#!/usr/bin/env zsh\n# fpm-do v2\necho v2\n' > "$O/fpm-do"; G -C "$O" add fpm-do; G -C "$O" commit -q -m v2
SHA2="$(G -C "$O" log -1 --format=%H -- fpm-do)"
out="$(SYNC --check)"; rc=$?
says  "A5 원본 앞섬 → --check 가 bin/fpm-do 표류 지목" "$out" "bin/fpm-do"
check "A5 --check rc 1" "$rc" "1"
out="$(SYNC)"; rc=$?
check "A4 동기 rc 0 (do2.sh dirty 와 무관)" "$rc" "0"
same  "A4 v2 반입" "$B/bin/fpm-do" "$O/fpm-do"
check "A5 핀이 새 커밋으로 이동" "$(grep -c "bin/fpm-do $SHA2" "$R/data/releases/bundle-bin-ref")" "1"
check "A5 핀에 옛 커밋 잔존 0" "$(grep -c "$SHA1" "$R/data/releases/bundle-bin-ref")" "0"
G -C "$O" checkout -q -- do2.sh

echo "- A6 필수 편입 — hooks 3종 · issue-closer-g · issue-tx.py"
for n in $HOOKS3; do
  has  "A6 hooks/$n" "$B/hooks/$n"
  same "A6 hooks/$n 원본 동일" "$B/hooks/$n" "$L/hooks/$n"
done
has  "A6 commands/issue-closer-g.md" "$B/commands/issue-closer-g.md"
has  "A6 sh/issue-tx.py" "$B/sh/issue-tx.py"
same "A6 sh/issue-tx.py 원본 동일" "$B/sh/issue-tx.py" "$L/sh/issue-tx.py"
isx  "A6 sh/issue-tx.py 실행권한" "$B/sh/issue-tx.py"
out="$(SYNC --check)"; rc=$?
check "A6 --check rc 0" "$rc" "0"
[ "$rc" -eq 0 ] || printf '%s\n' "$out" | sed 's/^/       | /'
G -C "$R" add -A; G -C "$R" commit -q -m "sync v2+seed"
rm -f "$B/hooks/session-send.sh"
out="$(SYNC --check)"; rc=$?
says  "A6 훅 삭제 → --check 가 DRIFT 로 지목" "$out" "hooks/session-send.sh"
check "A6 --check rc 1" "$rc" "1"
G -C "$R" checkout -q -- plugins/fpm-core/hooks/session-send.sh   # 삭제된 추적 파일은 «dirty» 라 동기가 덮지 않는다(Issue519) — 되돌림은 git 으로

echo "- A7 핀 판정 모드 — 원본이 핀보다 앞서도 후보(핀) 판정은 고정된다 (번들 편집 가드·출고 R1)"
G -C "$R" add -A; G -C "$R" commit -q -m "sync final" 2>/dev/null
printf '#!/usr/bin/env zsh\n# fpm-do v3\necho v3\n' > "$O/fpm-do"; G -C "$O" add fpm-do; G -C "$O" commit -q -m v3
out="$(SYNC --check)"; rc=$?
check "A7 기본 판정은 원본 앞섬을 표류로 센다(rc 1)" "$rc" "1"
out="$(FPM_BUNDLE_LIVE_REF=pinned SYNC --check)"; rc=$?
check "A7 FPM_BUNDLE_LIVE_REF 모드는 핀 커밋 원본과 비교(rc 0)" "$rc" "0"
[ "$rc" -eq 0 ] || printf '%s\n' "$out" | sed 's/^/       | /'
nosays "A7 핀 모드에서 bin 표류 없음" "$out" "DRIFT plugins/fpm-core/bin/fpm-do"
out="$(RELEASE_TEST_R1=1 SYNC --check)"; rc=$?
check "A7 RELEASE_TEST_R1 모드도 핀 비교(rc 0)" "$rc" "0"
rm -f "$R/data/releases/bundle-bin-ref"
out="$(FPM_BUNDLE_LIVE_REF=pinned SYNC --check)"; rc=$?
says  "A7 핀 파일이 없으면 대조 생략을 고지(침묵 아님)" "$out" "bin 대조 생략"

# ═══ [B] 실물 ═══════════════════════════════════════════════════════════════
echo "- B1 매니페스트 선언"
decl="$("${PY[@]}" - "$REPO/data/scar-manifest.yml" <<'PY'
import sys, yaml
y = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
p = y["payloads"]["plugin"]; s = p["scar"]
for n in ("session-send.sh", "session-inbox.sh", "fbot-env-scrub.sh"):
    print("hook:" + n, n in (s.get("hooks") or []))
print("cmd:issue-closer-g", "issue-closer-g" in (s.get("commands") or []))
print("bin:fpm-do", "fpm-do" in (s.get("bin") or []))
print("sh:issue-tx.py", "issue-tx.py" in (s.get("sh") or []))
print("bin_origin", p.get("bin_origin_rel_home"))
print("bin_path", p.get("bin_path_rel_repo"))
# fpm-do 커맨드는 이미 선언돼 있어야 한다(회귀)
print("cmd:fpm-do", "fpm-do" in (s.get("commands") or []))
PY
)"
for n in $HOOKS3; do says "B1 scar.hooks 에 $n" "$decl" "hook:$n True"; done
says "B1 scar.commands 에 issue-closer-g" "$decl" "cmd:issue-closer-g True"
says "B1 scar.bin 에 fpm-do" "$decl" "bin:fpm-do True"
says "B1 scar.sh 에 issue-tx.py" "$decl" "sh:issue-tx.py True"
says "B1 bin_origin_rel_home = .bin" "$decl" "bin_origin .bin"
says "B1 bin_path_rel_repo = plugins/fpm-core/bin" "$decl" "bin_path plugins/fpm-core/bin"
says "B1 (회귀) commands 에 fpm-do 유지" "$decl" "cmd:fpm-do True"

echo "- B2 번들 사본·핀"
PB="$REPO/plugins/fpm-core"
has "B2 bin/fpm-do" "$PB/bin/fpm-do"
isx "B2 bin/fpm-do 실행권한" "$PB/bin/fpm-do"
has "B2 sh/issue-tx.py" "$PB/sh/issue-tx.py"
for n in $HOOKS3; do has "B2 hooks/$n" "$PB/hooks/$n"; done
has "B2 commands/issue-closer-g.md" "$PB/commands/issue-closer-g.md"
PINLINE="$(grep '^bin/fpm-do ' "$REPO/data/releases/bundle-bin-ref" 2>/dev/null | head -1)"
PINSHA="${PINLINE#bin/fpm-do }"
check "B2 핀 형식(40 hex)" "$(printf '%s' "$PINSHA" | grep -cE '^[0-9a-f]{40}$')" "1"
if git -C "$HOME/.bin" rev-parse --git-dir >/dev/null 2>&1 && git -C "$HOME/.bin" cat-file -e "${PINSHA}^{commit}" 2>/dev/null; then
  git -C "$HOME/.bin" show "$PINSHA:fpm-do" > "$SB/pinned-fpm-do" 2>/dev/null
  same "B2 번들 사본 == 핀 커밋의 원본 fpm-do" "$PB/bin/fpm-do" "$SB/pinned-fpm-do"
else
  echo "  skip B2 핀 대조 — 이 머신에 ~/.bin 원본 repo 없음(소비자/타 머신)"
fi

echo "- B3 번들 issue-tx.py 가 issue-completion.py 를 상대 해석"
has "B3 hooks/lib/issue-completion.py (sh/ 기준 ../hooks/lib)" "$PB/sh/../hooks/lib/issue-completion.py"
EH="$SB/emptyhome"; mkdir -p "$EH"
out="$(env -i PATH="$PATH" HOME="$EH" "${PY[@]}" "$PB/sh/issue-tx.py" --help 2>&1)"; rc=$?
check "B3 빈 HOME 에서 issue-tx.py --help rc 0" "$rc" "0"
nosays "B3 빈 HOME 에서 No such file 없음" "$out" "No such file"
# 판정 모듈 로드 경로 — COMPLETION_PY 는 번들 hooks/lib 를 가리켜야 한다
cp="$("${PY[@]}" - "$PB/sh/issue-tx.py" <<'PY'
import os, re, sys
src = open(sys.argv[1], encoding="utf-8").read()
m = re.search(r'COMPLETION_PY\s*=\s*os\.path\.join\(os\.path\.dirname\(os\.path\.dirname\(os\.path\.realpath\(__file__\)\)\),\s*"hooks",\s*"lib",\s*"issue-completion\.py"\)', src)
print("relative" if m else "other")
PY
)"
check "B3 COMPLETION_PY 는 __file__ 상대 해석" "$cp" "relative"

echo "- B4 commands/fpm-do.md → \${CLAUDE_PLUGIN_ROOT}/bin/fpm-do"
if grep -qF '${CLAUDE_PLUGIN_ROOT}/bin/fpm-do' "$PB/commands/fpm-do.md" 2>/dev/null; then
  ok "B4 번들 commands/fpm-do.md 가 CLAUDE_PLUGIN_ROOT/bin/fpm-do 호출"
elif ! git -C "$HOME/.claude" show HEAD:commands/fpm-do.md 2>/dev/null | grep -qF '${CLAUDE_PLUGIN_ROOT}/bin/fpm-do'; then
  if [ "${STRICT_PRJ3:-0}" = 1 ]; then fail "B4 prj3 원본 commands/fpm-do.md 에 CLAUDE_PLUGIN_ROOT/bin/fpm-do 줄 없음 (STRICT_PRJ3)"
  else PENDING=$((PENDING + 1)); echo "  PENDING(prj3) B4 — commands/fpm-do.md 는 prj3 원본의 동기 사본. prj3 원본에 해당 줄이 생기면 동기로 따라온다"; fi
else
  fail "B4 prj3 원본엔 있는데 번들 사본에 없음 — 재동기 필요"
fi

echo "- B5 issue-closer-g 사본에 홈 절대 개발 경로 없음"
check "B5 /Users/·\$HOME/_git/___pm 0건 (~/_git/___pm 링크는 공개 sanitize 몫 — 아래 별도 보고)" \
      "$(grep -cE '/Users/[A-Za-z]|\$HOME/_git/___pm' "$PB/commands/issue-closer-g.md" 2>/dev/null || true)" "0"

# ═══ [C] 설치 경로 ══════════════════════════════════════════════════════════
echo "- C install.sh rc 블록 PATH · uninstall 대칭 · check.sh 판정 충돌 없음"
FX="$SB/fx"; mkdir -p "$FX"
( cd "$REPO" && git ls-files -z -- sh data Servers_org.md Projects_org.md projects VERSION .claude/skills/projects-map 2>/dev/null \
    | tar -c --null -T - -f - 2>/dev/null ) | tar -x -C "$FX" 2>/dev/null
CH="$SB/chome"; mkdir -p "$CH"; : > "$CH/.bashrc"
mkdir -p "$FX/plugins/fpm-core/bin"; cp "$PB/bin/fpm-do" "$FX/plugins/fpm-core/bin/fpm-do" 2>/dev/null
iout="$(HOME="$CH" SHELL=/bin/bash FPM_BACKUP_DIR="$SB/bk" bash "$FX/sh/install.sh" --no-scar --no-mcp 2>&1)"; irc=$?
check "C install.sh --no-scar --no-mcp rc 0 (격리 HOME)" "$irc" "0"
BIN_WANT="$FX/plugins/fpm-core/bin"
check "C rc 블록에 번들 bin PATH 줄(\$FPM_BASE 기반)" "$(grep -c 'FPM_BASE/plugins/fpm-core/bin' "$CH/.bashrc")" "1"
# 새 셸에서 fpm-do 가 번들 bin 으로 해석
res="$(env -i HOME="$CH" PATH="/usr/bin:/bin" bash -c '. "$HOME/.bashrc" 2>/dev/null; command -v fpm-do' 2>/dev/null)"
check "C 새 셸에서 fpm-do → 번들 bin" "$res" "$BIN_WANT/fpm-do"
# install 재실행(멱등) — PATH 줄 중복 없음
HOME="$CH" SHELL=/bin/bash bash "$FX/sh/install.sh" --no-scar --no-mcp >/dev/null 2>&1
check "C 재설치 멱등 — PATH 줄 1개" "$(grep -c 'FPM_BASE/plugins/fpm-core/bin' "$CH/.bashrc")" "1"
# 구버전 블록(PATH 줄 없음) 이주 — 블록은 있고 경로 일치 → PATH 줄만 보강
grep -v 'FPM_BASE/plugins/fpm-core/bin' "$CH/.bashrc" > "$CH/.bashrc.old" && mv "$CH/.bashrc.old" "$CH/.bashrc"
HOME="$CH" SHELL=/bin/bash bash "$FX/sh/install.sh" --no-scar --no-mcp >/dev/null 2>&1
check "C 기존 블록 이주 — PATH 줄 보강" "$(grep -c 'FPM_BASE/plugins/fpm-core/bin' "$CH/.bashrc")" "1"
# check.sh 가 쓰는 FPM_BASE 판정 식이 PATH 줄 때문에 오염되지 않는다
rcb="$(grep -F 'export FPM_BASE=' "$CH/.bashrc" 2>/dev/null | tail -1 | sed -E 's/.*export FPM_BASE="?([^"]*)"?.*/\1/')"
check "C check.sh rc FPM_BASE 판정 식이 repo 경로를 얻는다" "$rcb" "$FX"
# uninstall 대칭 — 블록째 제거되어 PATH 줄 잔존 0
HOME="$CH" SHELL=/bin/bash FPM_BACKUP_DIR="$SB/bk" bash "$FX/sh/uninstall.sh" --no-scar >/dev/null 2>&1
check "C uninstall 후 fpm 블록 0" "$(grep -c '>>> fpm functions' "$CH/.bashrc")" "0"
check "C uninstall 후 PATH 줄 잔존 0" "$(grep -c 'plugins/fpm-core/bin' "$CH/.bashrc")" "0"
res="$(env -i HOME="$CH" PATH="/usr/bin:/bin" bash -c '. "$HOME/.bashrc" 2>/dev/null; command -v fpm-do' 2>/dev/null)"
check "C uninstall 후 새 셸에서 fpm-do 없음" "$res" ""

# D — 플러그인 hooks.json 이 session-inbox.sh 를 UserPromptSubmit 에 등록 (prj3 회신 fbotreq-1793545709 판단 요청 답)
#   fpm-do --no-wait 완료 알림(session-send → .session-inbox)은 수신 쪽 UserPromptSubmit 의 session-inbox.sh 가 읽어야 배달된다.
#   저작 머신은 prj3 dispatcher(dispatch-userpromptsubmit.sh)가 부르고 fpm-core 플러그인은 비활성이라 이중 실행이 없다
#   (fbot-inbox-nudge.sh 와 같은 구조 — 이중 등록 주의는 plugins/fpm-core/CLAUDE.md «주의 — 이중 등록»)
HJ="$REPO/plugins/fpm-core/hooks/hooks.json"
got="$(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
cmds = [h.get("command", "") for a in d.get("hooks", {}).get("UserPromptSubmit", []) for h in a.get("hooks", [])]
print(sum(1 for c in cmds if c.endswith("/hooks/session-inbox.sh")))
' "$HJ" 2>/dev/null)"
check "D hooks.json UserPromptSubmit 에 session-inbox.sh 1회 등록" "$got" "1"

echo
echo "PASS=$PASS FAIL=$FAIL PENDING=$PENDING"
[ "$FAIL" -eq 0 ]
