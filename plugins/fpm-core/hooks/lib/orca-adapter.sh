#!/bin/bash
# orca-adapter.sh — Orca 공개 CLI 호출을 한 파일에 모은 어댑터 (source 전용, 실행 파일 아님) — prj3#Issue1372_3
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 헬퍼는 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT(정본):
#   ~/_git/___pm/_doc_arch/host-contract.md «Orca 어댑터». 절차: ~/.claude/rules/global-scar-change-rules.md
# 🔒 집행: passive — hook·서버·위임 진입이 source 해서 쓰는 호출 단일 지점 (테스트: tdd/test-orca-adapter.sh)
#
# Orca CLI 를 부르는 문장은 **이 파일에만** 둔다 — Orca 판이 올라 명령이 바뀌어도 고칠 곳이 한 곳이다.
# 어댑터는 «호스트가 Orca 인가» 를 판정하지 않는다(판정 단일 지점은 host-detect.sh) — 호스트가 Orca 일 때만 불리는 것은 호출자 몫이다.
# 수명 관리는 하지 않는다 — 창 닫기·껍데기 거두기·환경 정리는 Orca 와 사람의 몫(close·rm 류 명령은 여기 두지 않는다).
# 표장(색·이모지)은 공개 CLI 가 없어 여기 넣지 않는다(prj1#Issue762_5 의 판 가드를 건 별도 모듈).
#
# 능력표(host-caps.yml) 의 orca native 칸 ↔ 이 파일의 구현(tdd/test-host-caps 가 칸 이름을 찾는다):
#   open_project     → orca_open_project   (worktree activate)
#   open_file        → orca_open_file      (file open)
#   open_doc         → orca_open_doc       (tab list · switch · create)
#   open_session     → orca_open_session   (terminal switch · 채팅은 agent show + worktree activate — Issue1382)
#   transport_launch → orca_repo_add · orca_agent_launch · orca_terminal_launch · orca_terminal_read · orca_terminal_send · orca_terminal_wait
#                      (repo add · agent launch --surface terminal · terminal create --command(env 싣는 기동, Issue1372_11) · terminal read · send · wait)
#                      · 살아 있는지: orca_alive (terminal list)
#
# 실패하면(설계 표대로)
#   열기 계열(open_project·open_file·open_doc) → 대체 경로. ORCA_FALLBACK_FN 이 함수 이름이면 같은 인자로 그 함수를 부르고 그 rc 를 돌려준다
#       (프로젝트·파일 = 기본 에디터, 문서 주소 = 바깥 브라우저 — 호출자가 주입). 주입이 없으면 rc 10 «대체 경로로 가라» + ORCA_ADAPTER_REASON
#   세션 이동(open_session) → rc 1 + stdout «창을 찾지 못함»
#   위임 계열(repo_add·agent_launch·terminal_*) → orca 의 오류 본문을 stdout 그대로 · orca 의 rc(시간 초과는 124). **자동 전환 없음**
#   살아 있는지(orca_alive) → rc 1 + stdout 사유 = «모름»
#
# 한도 — 열기 계열·세션 이동·살아 있는지는 2초(ORCA_ADAPTER_TIMEOUT · 살아 있는지는 HOST_ORCA_TIMEOUT 도 인정). 위임 계열은 ORCA_ADAPTER_DELEGATE_TIMEOUT(기본 30초),
#   wait 는 --timeout-ms + 5초. 넘기면 끊고 실패로 취급한다.
# 우회: FPM_OPEN_NO_ORCA=1 — 열기 계열이 orca 를 부르지 않고 바로 대체 경로로 간다(Issue758 에서 이어받음).
# 호출 결과: 현재 셸에서 부르면 ORCA_OUT(orca 표준 출력+오류)·ORCA_RC·ORCA_ADAPTER_REASON 이 남는다(`$(…)` 서브셸이면 사라진다).
# bash 3.2 호환 — 연관 배열·mapfile 미사용.

# ── 저수준: 한도 안에서 orca 한 번 부르기 ─────────────────────────────────────────────────────────
# _orca_call <초> <orca 인자…> → ORCA_OUT · ORCA_RC 를 채운다. rc 0 = orca 성공 · 124 = 시간 초과 · 127 = CLI 없음 · 그 밖 = orca 의 rc
#   `--json` 은 항상 붙인다(응답을 기계가 읽는다).
_orca_call() {
  local tmo="$1" tmp p w rc; shift
  ORCA_OUT=""; ORCA_RC=0
  if ! command -v orca >/dev/null 2>&1; then ORCA_RC=127; ORCA_ADAPTER_REASON="orca CLI 없음"; return 127; fi
  tmp=$(mktemp "${TMPDIR:-/tmp}/orcaad.XXXXXX" 2>/dev/null) || { ORCA_RC=1; ORCA_ADAPTER_REASON="임시 파일 생성 실패"; return 1; }
  orca "$@" --json >"$tmp" 2>&1 </dev/null & p=$!
  ( sleep "$tmo"; : > "$tmp.timeout"; kill "$p" 2>/dev/null ) >/dev/null 2>&1 & w=$!
  wait "$p" 2>/dev/null; rc=$?
  kill "$w" 2>/dev/null; wait "$w" 2>/dev/null
  if [ -e "$tmp.timeout" ]; then
    ORCA_OUT=$(cat "$tmp" 2>/dev/null); rm -f "$tmp" "$tmp.timeout"
    ORCA_RC=124; ORCA_ADAPTER_REASON="orca 응답 시간 초과(${tmo}s)"; return 124
  fi
  ORCA_OUT=$(cat "$tmp" 2>/dev/null); rm -f "$tmp" "$tmp.timeout"
  ORCA_RC=$rc
  if [ "$rc" -ne 0 ]; then ORCA_ADAPTER_REASON="orca 호출 실패(rc=$rc)"; return "$rc"; fi
  # 종료 코드 0 이어도 본문이 ok:false 면 실패로 본다(공개 CLI 는 오류를 본문에 싣는다)
  if printf '%s' "$ORCA_OUT" | grep -Eq '"ok": *false'; then
    ORCA_RC=1; ORCA_ADAPTER_REASON="orca 가 오류로 답함($(_orca_err_code))"; return 1
  fi
  ORCA_ADAPTER_REASON=""
  return 0
}

# 응답 본문에서 error.code 한 줄 — 없으면 «사유 불명»
_orca_err_code() {
  local c
  c=$(printf '%s' "$ORCA_OUT" | sed -n 's/.*"code": *"\([^"]*\)".*/\1/p' | head -n 1)
  printf '%s' "${c:-사유 불명}"
}

_orca_tmo() { printf '%s' "${ORCA_ADAPTER_TIMEOUT:-2}"; }
_orca_delegate_tmo() { printf '%s' "${ORCA_ADAPTER_DELEGATE_TIMEOUT:-30}"; }

# 열기 계열 실패 처리 — 대체 경로(주입 함수)로 가거나 rc 10
_orca_open_fail() {
  if [ -n "${ORCA_FALLBACK_FN:-}" ] && command -v "$ORCA_FALLBACK_FN" >/dev/null 2>&1; then
    "$ORCA_FALLBACK_FN" "$@"; return $?
  fi
  return 10
}

# ── 경로 판정 — 절대 경로면 path: 선택자 (prj3#Issue1372_7) ─────────────────────────────────────
# 절대 경로 판정의 단일 지점. POSIX `/…` 와 Windows 드라이브 경로 `C:\…` · `C:/…`(대소문자 무관)를 절대로 본다.
#   hub 서버(Windows python)는 `C:\…` 를 넘긴다 — `/*` 만 보면 path: 접두가 빠져 Orca 가 선택자로 못 읽는다(jpc1 실측).
#   드라이브 상대(`C:rel`)·UNC·선택자(`branch:…`·`path:…`)는 절대 경로가 아니다.
# Orca 가 Windows 에서 `path:C:\…` 와 `path:C:/…` 중 무엇을 받는지는 미실측 — 받은 표기를 바꾸지 않고 접두만 붙인다.
_orca_is_abs_path() {
  case "${1:-}" in
    /*) return 0 ;;
    [A-Za-z]:[\\/]*) return 0 ;;
  esac
  return 1
}

# _orca_wt_selector <경로 | 선택자> → stdout: 절대 경로면 `path:<경로>`, 아니면 그대로(이미 선택자)
_orca_wt_selector() {
  if _orca_is_abs_path "${1:-}"; then printf 'path:%s' "$1"; else printf '%s' "${1:-}"; fi
}

# ── 열기 계열 ────────────────────────────────────────────────────────────────────────────────

# orca_open_project <경로 | 선택자> — 프로젝트(작업 폴더) 열기. 절대 경로는 path: 선택자로 보낸다
orca_open_project() {
  local sel="$1"
  [ "${FPM_OPEN_NO_ORCA:-0}" = "1" ] && { ORCA_ADAPTER_REASON="FPM_OPEN_NO_ORCA=1 우회"; _orca_open_fail "$@"; return $?; }
  sel=$(_orca_wt_selector "$sel")
  if _orca_call "$(_orca_tmo)" worktree activate --worktree "$sel"; then return 0; fi
  _orca_open_fail "$@"
}

# orca_open_file <경로> [줄] — 파일 열기(줄 번호 선택)
orca_open_file() {
  local file="$1" line="${2:-}"
  [ "${FPM_OPEN_NO_ORCA:-0}" = "1" ] && { ORCA_ADAPTER_REASON="FPM_OPEN_NO_ORCA=1 우회"; _orca_open_fail "$@"; return $?; }
  if [ -n "$line" ]; then
    _orca_call "$(_orca_tmo)" file open "$file" --line "$line" && return 0
  else
    _orca_call "$(_orca_tmo)" file open "$file" && return 0
  fi
  _orca_open_fail "$@"
}

# orca_open_doc <url> — 문서 주소를 그 프로젝트(worktree)의 Orca 브라우저 칸에 탭으로 연다 (prj1#Issue758 에서 옮김, 동작 같음)
#   같은 URL 탭 있음 → tab switch(새 탭 안 만듦) · 브라우저 탭 있음 → tab create(그 칸에 탭 추가) · 없음 → tab create --split right(칸 신설)
#   python3 부재·응답 해석 실패는 실패로 취급(대체 경로)
orca_open_doc() {
  local url="$1" plan
  [ "${FPM_OPEN_NO_ORCA:-0}" = "1" ] && { ORCA_ADAPTER_REASON="FPM_OPEN_NO_ORCA=1 우회"; _orca_open_fail "$@"; return $?; }
  command -v python3 >/dev/null 2>&1 || { ORCA_ADAPTER_REASON="python3 없음"; _orca_open_fail "$@"; return $?; }
  _orca_call "$(_orca_tmo)" tab list || { _orca_open_fail "$@"; return $?; }
  plan=$(printf '%s' "$ORCA_OUT" | python3 -I -c '
import json, sys
url = sys.argv[1]
try:
    tabs = json.load(sys.stdin)["result"]["tabs"]
except Exception:
    sys.exit(1)
for t in tabs:
    if t.get("url") == url and t.get("browserPageId"):
        print("switch " + t["browserPageId"]); sys.exit(0)
print("add" if tabs else "split")
' "$url" 2>/dev/null) || { ORCA_ADAPTER_REASON="탭 목록 응답 해석 실패"; _orca_open_fail "$@"; return $?; }
  case "$plan" in
    "switch "*) _orca_call "$(_orca_tmo)" tab switch --page "${plan#switch }" && return 0 ;;
    add)        _orca_call "$(_orca_tmo)" tab create --url "$url" && return 0 ;;
    split)      _orca_call "$(_orca_tmo)" tab create --url "$url" --split right && return 0 ;;
    *)          ORCA_ADAPTER_REASON="탭 계획 불명($plan)" ;;
  esac
  _orca_open_fail "$@"
}

# orca_open_session <터미널 핸들> [<채팅 세션 id> [<작업 폴더 경로 | 선택자>]] — 그 세션으로 가기. 실패 = «창을 찾지 못함»
#   핸들이 있으면(터미널 세션) `terminal switch --terminal <핸들>` — 종전 그대로.
#   핸들이 없으면(채팅 세션, prj3#Issue1382) 채팅 탭을 지목하는 공개 명령이 없다 — Orca 1.4.266 실측: `terminal switch` 는
#     terminal_unsupported_for_agent_session 으로 거절 · `tab switch` 는 브라우저 탭 전용 · orca:// URL 스킴은 pair·skills·bots 뿐.
#     → 채팅 id 로 `agent show` 해 그 세션의 작업 폴더(worktreeId)를 얻고 `worktree activate --worktree id:<worktreeId>` 로 작업 폴더까지만 앞으로.
#     id 를 못 찾으면(추정 id 가 틀림) 넘겨받은 작업 폴더로. 둘 다 없으면 «창을 찾지 못함». 탭 포커스가 안 되는 사유는 ORCA_ADAPTER_REASON 과
#     로그(ORCA_ADAPTER_LOG, 기본 ~/.claude/logs/orca-adapter.log)에 남기고 rc 0 — Orca 쪽 채팅 포커스 명령이 생기면 이 분기만 바꾼다.
orca_open_session() {
  local handle="${1:-}" chat="${2:-}" wt="${3:-}" wid="" sel=""
  if [ -n "$handle" ]; then
    if _orca_call "$(_orca_tmo)" terminal switch --terminal "$handle"; then return 0; fi
    printf '창을 찾지 못함(%s)\n' "${ORCA_ADAPTER_REASON:-사유 불명}"
    return 1
  fi
  if [ -n "$chat" ] && _orca_call "$(_orca_tmo)" agent show "orca_session_id:$chat"; then
    wid=$(printf '%s' "$ORCA_OUT" | python3 -I -c '
import json, sys
try:
    for p in json.load(sys.stdin)["result"]["places"]:
        if p.get("worktreeId"):
            print(p["worktreeId"]); break
except Exception:
    pass
' 2>/dev/null)
  fi
  if [ -n "$wid" ]; then sel="id:$wid"; elif [ -n "$wt" ]; then sel=$(_orca_wt_selector "$wt"); fi
  if [ -z "$sel" ]; then
    printf '창을 찾지 못함(터미널 핸들 없음 · 채팅 세션 %s)\n' "${chat:+$chat 의 작업 폴더를 알 수 없음}${chat:-id 없음}"
    return 1
  fi
  if _orca_call "$(_orca_tmo)" worktree activate --worktree "$sel"; then
    ORCA_ADAPTER_REASON="채팅 탭 포커스 공개 명령 없음 — 작업 폴더까지만 앞으로 가져옴(${sel})"
    _orca_session_log "$ORCA_ADAPTER_REASON · 채팅 id=${chat:-없음}"
    return 0
  fi
  printf '창을 찾지 못함(%s)\n' "${ORCA_ADAPTER_REASON:-사유 불명}"
  return 1
}

# 사유 로그 — 한 줄 append(best-effort, 실패해도 무시)
_orca_session_log() {
  local f="${ORCA_ADAPTER_LOG:-${HOME:-/tmp}/.claude/logs/orca-adapter.log}"
  mkdir -p "$(dirname "$f")" 2>/dev/null || return 0
  printf '%s open_session %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >> "$f" 2>/dev/null || true
}

# ── 위임 계열 — 실패하면 오류를 그대로 돌려준다(자동 전환 없음) ─────────────────────────────────────

# 위임 계열 공통 끝처리 — 본문(성공·실패 모두)을 stdout 으로, rc 는 호출 결과 그대로
_orca_passthru() { printf '%s\n' "$ORCA_OUT"; return "$ORCA_RC"; }

# orca_repo_add <경로> — 프로젝트 등록. 이미 등록돼 있으면 부르지 않는다. --path 는 선택자가 아니라 날 경로라 접두를 붙이지 않는다
orca_repo_add() {
  local path="$1"
  _orca_call "$(_orca_tmo)" repo list || { _orca_passthru; return $?; }
  # repo list 는 JSON 이라 Windows 경로의 백슬래시가 \\ 로 이스케이프돼 온다 — 날 것·이스케이프 두 표기로 찾는다
  local jpath
  jpath=$(printf '%s' "$path" | sed 's/\\/\\\\/g')
  if printf '%s' "$ORCA_OUT" | grep -qF -e "\"$path\"" -e "\"$jpath\""; then
    ORCA_ADAPTER_REASON="이미 등록됨"; return 0
  fi
  _orca_call "$(_orca_delegate_tmo)" repo add --path "$path"
  _orca_passthru
}

# orca_agent_launch <에이전트> <작업 폴더 선택자 | 절대 경로> <프롬프트> [모델] — 위임 몸체를 터미널 표면으로 띄운다
#   절대 경로(POSIX·Windows)가 오면 path: 선택자로 바꾼다(_orca_wt_selector).
#   표면은 사용자의 Chat | CLI 설정이 기본이라 터미널 핸들로 읽으려면 --surface terminal 을 명시한다. 환경 변수를 싣는 옵션은 없다.
orca_agent_launch() {
  local agent="$1" wt prompt="$3" model="${4:-}"
  wt=$(_orca_wt_selector "$2")
  if [ -n "$model" ]; then
    _orca_call "$(_orca_delegate_tmo)" agent launch --agent "$agent" --worktree "$wt" --prompt "$prompt" --model "$model" --surface terminal
  else
    _orca_call "$(_orca_delegate_tmo)" agent launch --agent "$agent" --worktree "$wt" --prompt "$prompt" --surface terminal
  fi
  _orca_passthru
}

# orca_terminal_launch <작업 폴더 선택자 | 절대 경로> <기동 줄> [제목] — 새 터미널을 만들고 그 셸이 기동 줄을 실행하게 한다 (prj3#Issue1372_11)
#   `agent launch` 는 환경 변수를 싣지 못한다 — 핀봇 몸체의 결속 신호(FBOT_ID)처럼 env 가 필요한 기동은 이 길로 간다.
#   기동 줄은 **파일로 넘기고** 터미널에는 `. '<파일>'` 만 보낸다(fpm-do send_launch_line·prj3#Issue1047 과 같은 이유 —
#   셸이 줄 편집기 밖일 때 들어온 입력은 macOS MAX_CANON 1024B 를 넘는 부분이 버려진다). 파일 첫 줄이 자기 자신을 지운다 —
#   셸은 열린 fd 로 끝까지 읽는다. mktemp 라 0600. 자리는 ORCA_LAUNCH_DIR(기본 TMPDIR → /tmp).
#   기동 줄의 인용은 호출자 몫이다(대상 셸이 다시 파싱한다) — 어댑터는 줄을 바꾸지 않는다.
#   빈 기동 줄 = rc 2(orca 를 부르지 않음) · 실패 = orca 오류 본문 그대로 + 기동 파일 삭제(아무도 source 하지 않는다) · 자동 전환 없음
orca_terminal_launch() {
  local wt line="${2:-}" title="${3:-}" dir f
  [ -n "$line" ] || { ORCA_RC=2; ORCA_ADAPTER_REASON="빈 기동 줄"; printf '빈 기동 줄\n'; return 2; }
  wt=$(_orca_wt_selector "$1")
  dir="${ORCA_LAUNCH_DIR:-${TMPDIR:-/tmp}}"; dir="${dir%/}"
  mkdir -p "$dir" 2>/dev/null
  f=$(mktemp "$dir/orca-launch.XXXXXX" 2>/dev/null) || { ORCA_RC=1; ORCA_ADAPTER_REASON="기동 파일 생성 실패($dir)"; printf '기동 파일 생성 실패(%s)\n' "$dir"; return 1; }
  case "$f" in *"'"*) rm -f -- "$f"; ORCA_RC=1; ORCA_ADAPTER_REASON="기동 파일 경로에 작은따옴표"; printf '기동 파일 경로에 작은따옴표(%s)\n' "$f"; return 1 ;; esac
  if ! { printf "rm -f -- '%s'\n" "$f" && printf '%s\n' "$line"; } > "$f"; then
    rm -f -- "$f"; ORCA_RC=1; ORCA_ADAPTER_REASON="기동 파일 쓰기 실패"; printf '기동 파일 쓰기 실패(%s)\n' "$f"; return 1
  fi
  if [ -n "$title" ]; then
    _orca_call "$(_orca_delegate_tmo)" terminal create --worktree "$wt" --command ". '$f'" --title "$title"
  else
    _orca_call "$(_orca_delegate_tmo)" terminal create --worktree "$wt" --command ". '$f'"
  fi
  [ "$ORCA_RC" -ne 0 ] && rm -f -- "$f"
  _orca_passthru
}

# orca_terminal_read <핸들> [커서] — 몸체 읽기
orca_terminal_read() {
  local handle="$1" cursor="${2:-}"
  if [ -n "$cursor" ]; then
    _orca_call "$(_orca_delegate_tmo)" terminal read --terminal "$handle" --cursor "$cursor"
  else
    _orca_call "$(_orca_delegate_tmo)" terminal read --terminal "$handle"
  fi
  _orca_passthru
}

# orca_terminal_send <핸들> <문장> — 몸체에 보내기(엔터 포함)
orca_terminal_send() {
  _orca_call "$(_orca_delegate_tmo)" terminal send --terminal "$1" --text "$2" --enter
  _orca_passthru
}

# orca_terminal_wait <핸들> <exit|tui-idle> [타임아웃 ms] — 조건을 기다린다(기본 60000ms). 어댑터 한도는 그보다 5초 길다
orca_terminal_wait() {
  local handle="$1" cond="$2" ms="${3:-60000}" secs
  secs=$(( ms / 1000 + 5 ))
  _orca_call "$secs" terminal wait --terminal "$handle" --for "$cond" --timeout-ms "$ms"
  _orca_passthru
}

# ── 살아 있는지 ─────────────────────────────────────────────────────────────────────────────────

# orca_alive <핸들> [작업 폴더 식별자] → stdout 사유 한 줄 · rc 0 = Orca 가 «살아 있는 내 터미널» 이라 답함 · rc 1 = «모름»(아니라고 답함·꺼짐·CLI 없음·시간 초과)
#   Orca 가 심는 환경 변수는 tmux 서버나 다른 앱으로 샌다 — 변수만 믿지 않고 `terminal list` 로 한 번 묻는다.
#   핸들이 목록에 있고 connected 면 참(핸들이 없으면 연결된 터미널이 하나라도 있으면 참). 한도 HOST_ORCA_TIMEOUT(기본 ORCA_ADAPTER_TIMEOUT, 2초).
orca_alive() {
  local handle="${1:-}" tmo="${HOST_ORCA_TIMEOUT:-$(_orca_tmo)}" verdict code
  _orca_call "$tmo" terminal list
  case "$ORCA_RC" in
    127) echo "orca CLI 없음"; return 1 ;;
    124) echo "orca 확인 시간 초과(${tmo}s)"; return 1 ;;
  esac
  if [ "$ORCA_RC" -ne 0 ]; then
    code=$(_orca_err_code)
    if [ "$code" != "사유 불명" ]; then echo "orca 가 이 터미널을 아니라고 답함($code)"; else echo "orca 호출 실패(rc=$ORCA_RC)"; fi
    return 1
  fi
  if command -v python3 >/dev/null 2>&1; then
    verdict=$(printf '%s' "$ORCA_OUT" | python3 -I -c '
import json, sys
h = sys.argv[1]
try:
    ts = json.load(sys.stdin)["result"]["terminals"]
except Exception:
    print("parse"); sys.exit(0)
for t in ts:
    if (not h) or t.get("handle") == h:
        if t.get("connected"):
            print("alive"); sys.exit(0)
        if h:
            print("disconnected"); sys.exit(0)
print("absent" if h else "none")
' "$handle" 2>/dev/null)
  else
    # python3 없는 환경 — 핸들 줄 근처의 connected 를 거칠게 본다
    if printf '%s' "$ORCA_OUT" | grep -Eq '"connected": *true'; then verdict=alive; else verdict=disconnected; fi
  fi
  case "$verdict" in
    alive) echo "orca 가 살아 있는 터미널이라 답함"; return 0 ;;
    disconnected|none) echo "orca 터미널이 연결되어 있지 않음"; return 1 ;;
    absent) echo "orca 터미널 목록에 이 핸들이 없음"; return 1 ;;
    *) echo "orca 응답 해석 실패"; return 1 ;;
  esac
}
