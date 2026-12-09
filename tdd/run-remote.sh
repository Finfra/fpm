#!/usr/bin/env bash
# run-remote.sh — 네이티브 원격 러너 (Issue543 M3 · 설계 _doc_arch/fpm-release-test.md "F-1")
#
# 묻는 것: *"이 후보가 저작 머신이 아닌 그 OS 에서 실제로 도는가."* macOS 에서 `--only linux`
#   를 돌린 대리 실행은 케이스 스크립트가 macOS 에서 돈다는 뜻일 뿐이다 — 출고 증거는 네이티브뿐.
#
# 5단계:
#   ① 기동 — ssh 무응답이면 로컬 설정의 기동 명령을 돌리고 응답을 기다린다(상한 있음)
#   ② 반송 — 후보 트리를 **이력 없는 단일 커밋** git bundle 로 떠서 scp. push 하지 않는다.
#      이력을 싣지 않는 이유: 과거 커밋에 자격증명이 남아 있다(백업 선행 게이트가 이력 시크릿으로 경고한 그 이력). 검사 대상은
#      후보 트리뿐이므로 소비자 머신 디스크에 이력을 복제할 까닭이 없다
#   ③ 실행 — 원격에서 run-tdd.sh(core + 자기 플랫폼) + 임시 HOME install→check→uninstall
#      + (opt-in) 재생목록 행 — `--only`/`--changed` 로 고른 tdd/playlist.md 행을 원격 run-playlist.sh 로 (Issue764)
#   ④ 회수 — 원격 로그 → tdd/results/remote-<ts>-<id>/ (gitignore · 미러 제외)
#   ⑤ 정리 — 원격 임시 디렉토리 삭제. 실패·중단에도 수행한다
#
# 호스트명은 이 파일·machines.yml 에 쓰지 않는다 — 둘 다 공개 미러로 나간다.
#   머신 id → ssh 대상은 로컬 설정 `tdd/remote.local.sh`(gitignore · 미러 제외)에서 읽고,
#   없으면 **ssh 별칭 = id** 로 본다(plan 열린 질문 2 의 (b) 가 기본, 설정은 덮어쓰기용).
#     FPM_TDD_SSH_<id>=<ssh 대상>        id 의 '-' 는 '_' — ex) FPM_TDD_SSH_gpu_server=myhost
#     FPM_TDD_WAKE_<id>='<기동 명령>'    없으면 FPM_TDD_WAKE_CMD='<명령>' 에 id 를 인자로 붙인다
#   R1 격리 worktree 에는 미추적 설정이 없으므로 FPM_RELEASE_MAIN_REPO(M0-4 주입)의 것을 먼저 본다.
#
# 재생목록 행 (Issue764) — run-tdd.sh 만 돌면 tdd/playlist.md 에만 있는 행(ex) 189 open-host-762_4)이 원격 검증에서
#   빠져 «3 OS 통과» 가 그 테스트를 포함하지 않는다. 플래그가 없으면 종전대로 돌리지 않는다(출고 native 행 계약 불변).
#   --only id,id         고른 행을 원격에서 돈다. 후보의 재생목록에 없는 id 는 머신에 닿기 전에 rc 2
#   --changed            후보 커밋이 base 대비 바꾼 파일이 닿는 행만(playlist-run.py 의 --changed 휴리스틱).
#                        base 기본 = 후보^. 후보는 커밋이라 미커밋 작업트리 변경은 실리지 않는다 — 그래서 작업트리가 아니라
#                        커밋 diff 로 고른다. 행 선택은 로컬에서 끝내고 원격엔 id 로 넘긴다(원격 clone 은 이력이 없다)
#   --changed-base <rev> --changed 의 base 를 바꾼다(--changed 함의) — ex) 이슈 착수 전 커밋
#   --gate               출고 게이트 모드(Issue766) — --changed 인데 base 가 «직전 출고 태그»(후보 부모에서 거슬러 닿는 가장 가까운 v*)다.
#                        tdd/release.md 의 native 행(4~6)이 쓴다: 출고 때 «3 OS 통과» 가 재생목록 행을 빼고 성립하지 않게 직전 출고 이후
#                        바뀐 코드가 닿는 행을 원격에 싣는다. --changed-base 를 같이 주면 그 값이 태그 탐지보다 우선. 태그를 못 찾으면
#                        rc 2(조용히 0행으로 통과하지 않는다) · --only 와 배타. 플래그 없는 일반 호출은 종전대로 재생목록을 돌리지 않는다
#   원격은 run-playlist.sh --only 로 돌고, 고르지 않은 행은 skip 이라 그 rc(3)가 아니라 **고른 행의 결과**로 판정한다:
#   고른 행 fail → FAIL · 결과 누락 → FAIL · skip·partial 남음 → partial · 전부 pass → PASS.
#   회수: playlist.log(러너 출력) · playlist-rows.tsv(id·결과·비고 — run-playlist --rows-out 형식). 판정 줄에 playlist=<pass>/<행수>
#
# 사용: bash tdd/run-remote.sh --machine <id> [--candidate <rev>] [--repo <후보 repo>] [--only id,id | --changed [--changed-base <rev>]]
# exit: 0 PASS · 1 FAIL · 3 partial(머신 불가 — planned·ssh 무응답·중도 끊김 · 고른 재생목록 행 미실행) · 2 입력 오류
set -uo pipefail

SELF_REPO="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
# shellcheck source=../scripts/fpm-candidate-lib.sh
. "$SELF_REPO/scripts/fpm-candidate-lib.sh"   # 후보 단일 커밋 구성 공용 (Issue705)
# shellcheck source=../scripts/fpm-remote-log.sh
. "$SELF_REPO/scripts/fpm-remote-log.sh"   # 원격 로그 판정 단일 지점 — ssh 배너만 거르고 환경 결함은 FPMR 로 (Issue663_2)
REPO="$SELF_REPO"; MACHINE=""; CAND="${FPM_RELEASE_CANDIDATE:-}"
ONLY=""; CHANGED=0; CHANGED_BASE=""; GATE=0
die2() { echo "⛔ $*"; exit 2; }
while [ $# -gt 0 ]; do
  case "$1" in
    --machine|--candidate|--repo|--only|--changed-base)
      [ $# -ge 2 ] || die2 "$1 값 필요"
      case "$1" in
        --machine) MACHINE="$2" ;; --candidate) CAND="$2" ;; --repo) REPO="$2" ;;
        # 공백 제거 · 빈 칸 제거 · 중복 제거(순서 유지) — 중복 id 가 기대 행수를 부풀려 거짓 FAIL 을 내지 않게
        --only) ONLY="$(printf '%s' "$2" | tr -d ' ' | tr ',' '\n' | awk 'NF && !s[$0]++' | paste -sd, -)" ;; --changed-base) CHANGED_BASE="$2"; CHANGED=1 ;;
      esac
      shift 2 ;;
    --changed) CHANGED=1; shift ;;
    --gate) GATE=1; CHANGED=1; shift ;;
    -h|--help) sed -n 's/^# 사용: //p' "$0"; exit 0 ;;
    *) die2 "알 수 없는 인자: $1" ;;
  esac
done
[ -n "$MACHINE" ] || die2 "--machine <id> 필요 (tdd/machines.yml 의 id)"
[ -n "$ONLY" ] && [ "$CHANGED" = 1 ] && die2 "--only 와 --changed(--gate) 는 함께 쓸 수 없다"

# ── 명부 조회 — platform·status 는 machines.yml 이 SSOT ──
MYML="$REPO/tdd/machines.yml"
[ -f "$MYML" ] || die2 "머신 명부 없음: $MYML"
read -r PLATFORM STATUS < <(awk -v id="$MACHINE" '
  /^[[:space:]]*- id:/        { cur = $3; next }
  cur == id && /^[[:space:]]*platform:/ { p = $2 }
  cur == id && /^[[:space:]]*status:/   { s = $2 }
  END { if (p != "") print p, (s == "" ? "active" : s) }' "$MYML")
[ -n "${PLATFORM:-}" ] || die2 "machines.yml 에 없는 id: $MACHINE"

# ── 후보 — 입력 오류는 머신에 닿기 전에 가른다 ──
git -C "$REPO" rev-parse --git-dir >/dev/null 2>&1 || die2 "git repo 아님: $REPO"
SHA="$(git -C "$REPO" rev-parse --verify -q "${CAND:-HEAD}^{commit}")" || die2 "후보 커밋 해석 실패: ${CAND:-HEAD}"
SHA7="${SHA:0:7}"; TREE="$(git -C "$REPO" rev-parse "$SHA^{tree}")"

MAIN="${FPM_RELEASE_MAIN_REPO:-$REPO}"
RES_ROOT="${FPM_TDD_RESULTS_DIR:-$MAIN/tdd/results}"
START="$(date +%s)"
SSH="${FPM_TDD_SSH_BIN:-ssh}"; SCP="${FPM_TDD_SCP_BIN:-scp}"
SO=(-o BatchMode=yes -o ConnectTimeout="${FPM_TDD_CONNECT_TIMEOUT:-8}")
LT=""; RD=""; TARGET=""

cleanup() {
  if [ -n "$RD" ]; then
    # 삭제 대상이 우리가 만든 형식일 때만 지운다 — 빈 값·엉뚱한 경로로 rm -rf 가 나가지 않게
    case "$RD" in
      */fpm-remote.*) rrun "rm -rf '$RD'" >/dev/null 2>&1 \
                        || echo "⚠️ 원격 정리 실패: $MACHINE:$RD — 수동 삭제 필요" ;;
      *) echo "⚠️ 원격 경로가 예상 형식이 아니라 지우지 않음: $RD" ;;
    esac
    RD=""
  fi
  [ -n "$LT" ] && rm -rf "$LT"; LT=""
}
trap cleanup EXIT
# 판정 줄은 **마지막 줄**이어야 한다 — playlist-run.py 가 출력 끝 줄을 증거 비고로 쓴다.
#   그래서 정리를 먼저 끝내고(경고도 그 앞에 찍히게) 판정을 찍는다.
finish() {  # $1 pass|fail|partial  $2 상세  $3 exit
  cleanup; trap - EXIT
  echo "native-$PLATFORM $MACHINE candidate=$SHA7 result=$1${2:+ — $2} ($(( $(date +%s) - START ))s)"
  exit "$3"
}

[ "$STATUS" = active ] || finish partial "machines.yml status=$STATUS — 아직 편입 전 머신" 3

# ── 로컬 설정 → ssh 대상·기동 명령 ──
CONF="${FPM_TDD_REMOTE_CONF:-}"
if [ -z "$CONF" ]; then
  for c in "$MAIN/tdd/remote.local.sh" "$REPO/tdd/remote.local.sh"; do
    [ -f "$c" ] && { CONF="$c"; break; }
  done
fi
if [ -n "$CONF" ]; then
  [ -f "$CONF" ] || die2 "로컬 설정 없음: $CONF"
  # shellcheck disable=SC1090
  . "$CONF"
fi
KEY="$(printf '%s' "$MACHINE" | tr -c 'A-Za-z0-9_' '_')"   # eval 에 들어가므로 식별자 문자만
eval "TARGET=\${FPM_TDD_SSH_$KEY:-}"; TARGET="${TARGET:-$MACHINE}"
eval "WAKE=\${FPM_TDD_WAKE_$KEY:-}"
[ -z "$WAKE" ] && [ -n "${FPM_TDD_WAKE_CMD:-}" ] && WAKE="$FPM_TDD_WAKE_CMD $MACHINE"

# 원격 셸 — Windows 의 ssh 로그인 셸은 cmd 다(`;`·`$VAR`·작은따옴표가 bash 로 해석되지 않고, 인자 bash 는
#   WSL 스텁이 먼저 잡힌다). Git Bash 를 풀경로로 부르고 **스크립트는 stdin 으로** 보낸다 — cmd 인자에 `|`·따옴표를 넣으면 깨진다
#   (scripts/fpm-post-release.sh 의 `:win` 과 같은 방식). 덮어쓰기: FPM_TDD_SHELL_<id>='<원격 셸 명령>'
eval "RSHELL=\${FPM_TDD_SHELL_$KEY:-}"
if [ -z "$RSHELL" ]; then
  # Git Bash 풀경로는 scripts/fpm-consumer-hosts.sh consumer_win_bash 한 곳 (Issue663_8)
  if [ "$PLATFORM" = windows ]; then . "$SELF_REPO/scripts/fpm-consumer-hosts.sh"; RSHELL="$(consumer_win_bash) -l -s"; else RSHELL='bash -s'; fi
fi
rrun() {  # $1 = 원격에서 돌릴 bash 스크립트 문자열 — 로그인 셸 소음이 섞일 수 있어 호출자가 tail 한다
  if [ "$PLATFORM" = windows ]; then
    printf '%s\n' "$1" | "$SSH" "${SO[@]}" "$TARGET" "$RSHELL" 2>&1 | remote_log_filter
    return "${PIPESTATUS[1]}"
  fi
  "$SSH" "${SO[@]}" "$TARGET" "$1"
}

# ── ② 반송(로컬 몫) — 이력 없는 단일 커밋 ──
#   기동보다 먼저 한다: 재생목록 행 선택은 후보 트리를 읽어야 하고, 입력 오류(없는 행 id)는 머신에 닿기 전에 가른다 (Issue764)
LT="$(mktemp -d "${TMPDIR:-/tmp}/fpm-rlocal.XXXXXX")"
mkdir -p "$LT/src"
git -C "$REPO" archive "$SHA" | tar -x -C "$LT/src" || finish fail "후보 트리 추출 실패" 1
# 단일 커밋 구성(add -f · hooksPath=/dev/null · Windows 심링크 실파일화 W2)은 scripts/fpm-candidate-lib.sh 한 곳 (Issue705 — os-test-ctl --candidate 와 공용)
#   Windows 소비자는 심볼릭 링크를 못 받는다 — 미러는 반출 시 services/hub 링크를 실파일로 펴서 내보낸다(fpm-sync.sh · Issue465).
#   소비자 경로와 같게 후보도 편다. 안 펴면 «저작 트리의 링크» 를 Windows 가 못 푸는 것이 후보의 결함으로 잡힌다(2026.10.21 jpc1 실측: hub 하위 케이스 4건 FAIL)
EXPECT_TREE="$TREE"
fpm_cand_commit_tree "$LT/src" "$PLATFORM" "fpm remote candidate $SHA" || finish fail "후보 단일 커밋 구성 실패" 1
if [ "$PLATFORM" = windows ]; then EXPECT_TREE="$(git -C "$LT/src" rev-parse 'HEAD^{tree}')"   # 링크를 편 트리 — 후보와 다른 것이 정상
else [ "$(git -C "$LT/src" rev-parse 'HEAD^{tree}')" = "$TREE" ] || finish fail "재구성 트리 ≠ 후보 트리" 1; fi
git -C "$LT/src" bundle create "$LT/c.bundle" HEAD >/dev/null 2>&1 || finish fail "bundle 생성 실패" 1

# ── 재생목록 행 선택 (Issue764) — 로컬에서 id 로 확정해 원격에 넘긴다 ──
#   PL_SEL: "" = 돌리지 않음 · ALL = 전 행(--changed 가 전건 판정) · id,id   PL_N: 기대 결과 행수
PL_SEL=""; PL_N=0; PL_ZERO=0
if [ -n "$ONLY" ] || [ "$CHANGED" = 1 ]; then
  PLMD="$LT/src/tdd/playlist.md"
  [ -f "$PLMD" ] || die2 "후보 트리에 재생목록 없음: tdd/playlist.md"
  # 인터프리터 해석 단일 지점 — run-playlist.sh 와 같다 (Issue663_5)
  # shellcheck source=../sh/fbot-python.sh
  . "$SELF_REPO/sh/fbot-python.sh"
  fbot_resolve_python || die2 "python 해석 실패: ${FBOT_PY_WARN:-후보 없음} — FBOT_PYTHON 지정"
  plist() { "${FBOT_PY_ARGV[@]}" "$SELF_REPO/tdd/playlist-run.py" "$PLMD" --list "$@"; }
  if [ -n "$ONLY" ]; then
    ALL_IDS="$(plist | cut -f1)" || die2 "재생목록 행 목록 조회 실패"
    IFS=',' read -r -a _ids <<<"$ONLY"
    for _id in "${_ids[@]}"; do
      [ -n "$_id" ] || continue
      printf '%s\n' "$ALL_IDS" | grep -qxF -- "$_id" || die2 "후보 재생목록에 없는 행 id: $_id"
      PL_N=$((PL_N + 1))
    done
    [ "$PL_N" -gt 0 ] || die2 "--only 값이 비었다"
    PL_SEL="$ONLY"
  else
    BREV="${CHANGED_BASE:-}"
    if [ -z "$BREV" ] && [ "$GATE" = 1 ]; then
      # 후보가 태그 자신이어도(재실행) 그 태그 직전을 기준으로 한다 — 후보 부모에서 거슬러 가장 가까운 v*
      BREV="$(git -C "$REPO" describe --tags --abbrev=0 --match 'v[0-9]*' "$SHA^" 2>/dev/null)" \
        || die2 "--gate: 직전 출고 태그(v*)를 후보 이력에서 못 찾음 — --changed-base <rev> 로 기준을 명시"
    fi
    BREV="${BREV:-$SHA^}"
    BSHA="$(git -C "$REPO" rev-parse --verify -q "$BREV^{commit}")" || die2 "--changed 기준 커밋 해석 실패: $BREV"
    _out="$(plist --changed-range "$BSHA..$SHA" --git-root "$REPO")" || die2 "--changed 행 판정 실패"
    _ids="$(printf '%s\n' "$_out" | awk -F'\t' 'NF >= 2 { print $1 }')"
    # 전건 판정은 «전 행 id 목록» 으로 확정한다 — 아래에서 저작 전용 행을 뺄 수 있게(ALL 은 원격이 전 행을 돌아 뺄 길이 없다)
    _all=0; if printf '%s\n' "$_out" | grep -q '전건'; then _all=1; _ids="$(plist | cut -f1)"; fi
    # 저작 머신 전용 행(Issue769) — 소비자에 도구가 없어 원격에서 영구 partial. 게이트가 «3 OS 통과» 로 닿을 수 없는 행이므로 싣지 않는다.
    #   조용히 빼지 않는다: 뺀 id 를 출력에 남긴다(--only 로 명시하면 그대로 돈다 — 고른 것은 정직하게 partial 로 드러난다)
    _auth="$("${FBOT_PY_ARGV[@]}" "$SELF_REPO/tdd/playlist-run.py" "$PLMD" --authoring-only)" || die2 "저작 전용 행 판정 실패"
    _dropped=""
    if [ -n "$_auth" ]; then
      _dropped="$(printf '%s\n' "$_ids" | grep -xF -f <(printf '%s\n' "$_auth") | paste -sd, - || true)"
      _ids="$(printf '%s\n' "$_ids" | grep -vxF -f <(printf '%s\n' "$_auth") || true)"
    fi
    PL_N="$(printf '%s\n' "$_ids" | grep -c . || true)"
    if [ "$PL_N" -gt 0 ]; then PL_SEL="$(printf '%s\n' "$_ids" | paste -sd, -)"
    else PL_ZERO=1; fi
    [ -n "$_dropped" ] && echo "… 저작 머신 전용 행은 원격에 싣지 않는다: $_dropped"
    echo "… $([ "$GATE" = 1 ] && echo --gate || echo --changed) ${BSHA:0:7}..$SHA7 → 재생목록 $([ "$_all" = 1 ] && echo "전건 ${PL_N}행" || echo "${PL_N}행${PL_SEL:+ ($PL_SEL)}")"
  fi
fi

# ── ① 기동 ──
# `true` 는 cmd 에 없다 — `cd .` 는 sh·cmd 양쪽에서 rc 0
reach() { "$SSH" "${SO[@]}" "$TARGET" 'cd .' >/dev/null 2>&1; }
if ! reach; then
  [ -n "$WAKE" ] || finish partial "ssh 무응답 — 기동 명령 미설정(FPM_TDD_WAKE_$KEY)" 3
  echo "… $MACHINE ssh 무응답 — 기동 명령 실행"
  bash -c "$WAKE" || finish partial "ssh 무응답 — 기동 명령 실패(rc $?)" 3
  WAIT="${FPM_TDD_WAKE_TIMEOUT:-240}"; deadline=$(( $(date +%s) + WAIT ))
  until reach; do
    [ "$(date +%s)" -lt "$deadline" ] || finish partial "기동 후 ${WAIT}s 안에 ssh 무응답" 3
    sleep "${FPM_TDD_WAKE_POLL:-10}"
  done
fi

# ── ② 반송(원격 몫) — 번들 전송 ──
# Windows 는 Git Bash 의 /tmp 가 scp(Windows OpenSSH) 에게는 C:/Users/…/Temp 다 — cygpath -m 으로 한 번 더 받는다
if [ "$PLATFORM" = windows ]; then
  _o="$(rrun 'RD=$(mktemp -d "${TMPDIR:-/tmp}/fpm-remote.XXXXXX"); echo "$RD"; cygpath -m "$RD"' 2>/dev/null | tr -d '\r' | tail -2)"
  RD="$(printf '%s\n' "$_o" | sed -n 1p)"; RDX="$(printf '%s\n' "$_o" | sed -n 2p)"
else
  RD="$(rrun 'mktemp -d "${TMPDIR:-/tmp}/fpm-remote.XXXXXX"' 2>/dev/null | tail -1 | tr -d '\r')"; RDX="$RD"
fi
case "$RD" in */fpm-remote.*) ;; *) RD=""; finish partial "원격 임시 디렉토리 생성 실패" 3 ;; esac
"$SCP" -q "${SO[@]}" "$LT/c.bundle" "$TARGET:$RDX/c.bundle" >/dev/null 2>&1 \
  || finish partial "번들 전송 실패" 3

# ── ③ 실행 — 원격 스크립트는 stdin 으로 보낸다(후보 트리에 없어도 돈다) ──
# 결과는 `FPMR k=v` 줄로 돌려받는다. 원격 로그 본문은 ④ 에서 파일로 회수한다.
read -r -d '' PAYLOAD <<'REMOTE'
set -uo pipefail
RD="$1"; export FPM_RELEASE_CANDIDATE="$2"; PL="${3:--}"   # PL: - = 재생목록 안 돎 · ALL · id,id (Issue764)
# 비로그인 ssh 셸은 ~/.profile 의 PATH 추가(~/.local/bin)를 못 읽는다 — 공식 설치본 claude CLI 가 거기 있어
#   release-marketplace-install 이 «claude CLI 없음» rc 3 으로 샜다(Issue776). 뒤에 붙여 시스템 도구를 가리지 않는다
[ -d "$HOME/.local/bin" ] && case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) PATH="$PATH:$HOME/.local/bin"; export PATH ;; esac
# 원격 네이티브 실행 표식 — 이 머신의 ~/.claude 는 저작 라이브 소스가 아니다(케이스 bundle-in-sync 가 본다)
export FPM_TDD_NATIVE_REMOTE=1
cd "$RD" || exit 20
git -c core.autocrlf=input clone -q c.bundle src >"$RD/clone.log" 2>&1 || { echo "FPMR clone=fail"; exit 21; }
cd src
echo "FPMR tree=$(git rev-parse 'HEAD^{tree}') history=$(git rev-list --count HEAD)"
# 자식이 stdin 을 읽으면 이 페이로드(bash -s 가 stdin 에서 읽는 중) 의 뒷부분을 먹어 샌드박스 단계가 «SBX: unbound variable» 로 잘린다(Issue769) — 자식은 stdin 을 끊는다
bash tdd/run-tdd.sh </dev/null >"$RD/tdd.log" 2>&1; t=$?
echo "FPMR tdd_rc=$t"
if [ "$PL" != "-" ]; then
  pa=(); [ "$PL" = ALL ] || pa=(--only "$PL")
  bash tdd/run-playlist.sh "${pa[@]}" </dev/null --rows-out "$RD/playlist-rows.tsv" --log-dir "$RD/pl" >"$RD/playlist.log" 2>&1; p=$?
  # 행 출력은 --log-dir 에만 남는다 — 회수는 *.log 한 번이므로 playlist.log 뒤에 붙여 증거를 한 파일로 가져온다
  for lf in "$RD"/pl/*.log; do [ -f "$lf" ] && { echo "── ${lf##*/}"; cat "$lf"; }; done >>"$RD/playlist.log" 2>/dev/null
  # --only 밖 행은 skip 으로 남아 rc 가 3 이 된다 — 판정은 rc 가 아니라 고른 행의 결과(rows)로 한다
  r="$(awk -F'\t' -v sel="$PL" '
    BEGIN { if (sel != "ALL") { k = split(sel, a, ","); for (i = 1; i <= k; i++) w[a[i]] = 1 } }
    sel == "ALL" || ($1 in w) { n++; if ($2 == "pass") ok++; else if ($2 == "fail") bad++ }
    END { print n + 0, ok + 0, bad + 0 }' "$RD/playlist-rows.tsv" 2>/dev/null)"
  read -r pn pok pbad <<<"${r:-0 0 0}"
  echo "FPMR playlist_rc=$p playlist_rows=$pn playlist_pass=$pok playlist_fail=$pbad"
fi
SBX="$(mktemp -d "$RD/home.XXXXXX")"; f=0
# Issue585: HOME 만 바꾸면 AOA_MEMORY_DIR 이 운영값으로 상속돼 bootstrap 이 운영 aoa 폴더에 쓴다 — 데이터 루트도 샌드박스로
# HOME 을 바꾸면 계정의 전역 git 설정(core.autocrlf)이 가려져 시스템 값(Git for Windows 기본 true)이 새어 들어온다 —
#   설치 사전조건(W1)이 실계정에선 통과하는데 샌드박스에서만 막힌다. 계정이 정한 값을 그대로 옮겨 실상태를 따른다
_ac="$(git config --global --get core.autocrlf 2>/dev/null || true)"
[ -n "$_ac" ] && git config --file "$SBX/.gitconfig" core.autocrlf "$_ac"
sb() { env HOME="$SBX" FPM_BACKUP_DIR="$SBX/backup" AOA_MEMORY_DIR="$SBX/.claude/data/aoa" AOA_MQ_DIR="$SBX/.claude/data/aoa/mq" bash "$@"; }
{
  if sb sh/install.sh --no-scar; then echo "install PASS"; else echo "install FAIL"; f=$((f+1)); fi
  if sb sh/check.sh --no-scar;   then echo "check PASS";   else echo "check FAIL";   f=$((f+1)); fi
  if sb sh/uninstall.sh;         then echo "uninstall PASS"; else echo "uninstall FAIL"; f=$((f+1)); fi
} >"$RD/sandbox.log" 2>&1
echo "FPMR sandbox_fail=$f"
[ "$t" -eq 0 ] && [ "$f" -eq 0 ]
REMOTE
if [ "$PLATFORM" = windows ]; then
  # cmd 는 작은따옴표를 벗기지 않는다 — 경로·SHA 는 공백이 없으니 따옴표 없이 넘긴다
  #   행 id 는 [A-Za-z0-9_.-] 와 쉼표뿐이라 cmd 에서도 한 인자로 간다
  "$SSH" "${SO[@]}" "$TARGET" "$RSHELL -- $RD $SHA ${PL_SEL:--}" <<<"$PAYLOAD" 2>&1 | remote_log_filter >"$LT/remote.out"; prc=${PIPESTATUS[0]}
else
  "$SSH" "${SO[@]}" "$TARGET" "bash -s -- '$RD' '$SHA' '${PL_SEL:--}'" <<<"$PAYLOAD" >"$LT/remote.out" 2>&1; prc=$?
fi

# ── ④ 회수 ──
RES="$RES_ROOT/remote-$(date +%Y%m%d_%H%M%S)-$MACHINE"
remote_log_annotate "$LT/remote.out"
mkdir -p "$RES" && cp "$LT/remote.out" "$RES/remote.out"
"$SCP" -q "${SO[@]}" "$TARGET:$RDX/*.log" "$RES/" >/dev/null 2>&1 \
  || echo "⚠️ 원격 로그 회수 실패 — 판정은 remote.out 기준"
if [ -n "$PL_SEL" ]; then
  "$SCP" -q "${SO[@]}" "$TARGET:$RDX/playlist-rows.tsv" "$RES/" >/dev/null 2>&1 \
    || echo "⚠️ 재생목록 rows 회수 실패 — 판정은 remote.out 기준"
fi

# awk 로 토큰 단위 조회 — BSD sed 는 \b 를 모른다(macOS 에서 조용히 빈 값이 됐다)
kv() { awk -v k="$1" '/^FPMR /{ for (i = 2; i <= NF; i++) if (index($i, k "=") == 1) v = substr($i, length(k) + 2) }
                      END { print v }' "$LT/remote.out"; }
R_TREE="$(kv tree)"; R_HIST="$(kv history)"; R_TDD="$(kv tdd_rc)"; R_SBX="$(kv sandbox_fail)"
# ssh 자체가 끊기면 rc 255 — 머신 문제이지 후보의 실패가 아니다(PASS 로도 FAIL 로도 세지 않는다)
[ "$prc" -eq 255 ] && [ -z "$R_TDD" ] && finish partial "원격 실행 중 ssh 끊김(rc 255)" 3
[ -n "$R_TREE" ] || finish fail "원격 clone 실패 — $RES/clone.log" 1
TREE_OK=ok; [ "$R_TREE" = "$EXPECT_TREE" ] || TREE_OK="불일치"
SUM="tree=$TREE_OK history=${R_HIST:-?} tdd_rc=${R_TDD:-?} sandbox_fail=${R_SBX:-?}"
# 재생목록 (Issue764) — 고른 행의 결과로 판정. 0행은 «돌릴 행이 없었다» 를 판정 줄에 남긴다
R_PLN="$(kv playlist_rows)"; R_PLP="$(kv playlist_pass)"; R_PLF="$(kv playlist_fail)"
if [ -n "$PL_SEL" ]; then SUM="$SUM playlist=${R_PLP:-?}/${R_PLN:-?}"
elif [ "$PL_ZERO" = 1 ]; then SUM="$SUM playlist=0행"; fi
[ "$TREE_OK" = ok ] || finish fail "$SUM — 원격 트리가 후보와 다르다" 1
[ "${R_HIST:-}" = 1 ] || finish fail "$SUM — 이력이 함께 반출됐다" 1
if [ "$prc" -ne 0 ]; then
  [ -f "$RES/tdd.log" ] && grep -E 'FAIL' "$RES/tdd.log" | head -5 | sed 's/^/  /'
  finish fail "$SUM · 로그 $RES" 1
fi
if [ -n "$PL_SEL" ]; then
  [ -n "$R_PLN" ] || finish fail "$SUM — 원격 재생목록 결과 없음 · 로그 $RES" 1
  if [ "${R_PLF:-0}" -gt 0 ]; then
    [ -f "$RES/playlist-rows.tsv" ] && awk -F'\t' '$2 == "fail" { print "  ❌ " $1 " — " $3 }' "$RES/playlist-rows.tsv" | head -5
    finish fail "$SUM — 재생목록 행 실패 · 로그 $RES" 1
  fi
  [ "$R_PLN" -eq "$PL_N" ] || finish fail "$SUM — 고른 ${PL_N}행 중 ${R_PLN}행만 결과가 있다 · 로그 $RES" 1
  [ "${R_PLP:-0}" -eq "$R_PLN" ] || finish partial "$SUM — 고른 행 중 skip·partial 이 남았다(미검증) · 로그 $RES" 3
fi
finish pass "$SUM" 0
