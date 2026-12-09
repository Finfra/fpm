#!/bin/bash
# host-detect.sh — 호스트 판정기 (source 전용, 실행 파일 아님) — prj3#Issue1372_1
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 헬퍼는 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT(정본):
#   ~/_git/___pm/_doc_arch/host-contract.md «호스트 판정기». 절차: ~/.claude/rules/global-scar-change-rules.md
# 🔒 집행: passive — hook 이 source 해서 쓰는 판정 단일 지점
#
# «이 세션이 어느 호스트(사람이 그 세션을 보는 장소)에서 도는가» 를 **한 곳에서** 정한다.
#   호스트 값: vscode · zed · orca · terminal
#   이 파일이 환경 신호(CLAUDE_CODE_ENTRYPOINT · TMUX · ORCA_* )와 Zed 프로세스 조상·마커를 읽는 **유일한 자리**다.
#   다른 hook 은 신호를 직접 읽지 않고 host_detect / host_is 를 부른다(hub 서버가 꺼져 있어도 돈다 — 서버 조회 없음).
#
# 판정 순서(위에서부터 먼저 맞는 것) — 순서가 곧 «새는 변수» 방어다:
#   ① Claude Code 가 VSCode 확장으로 떴다(ENTRYPOINT=claude-vscode)         → vscode
#   ② 프로세스 조상에 Zed 가 있다 (재개 때는 마커 캐시)                      → zed
#   ③ tmux 안이다 — tmux 창은 어느 터미널에서든 붙을 수 있어 «어디서 보나» 가 등록 시점에 안 정해진다 → terminal
#   ④⁰ Orca 구조화 세션(ORCA_STRUCTURED_SESSION=1 — 채팅 창·오케스트레이션 워커 몸체, prj3#Issue1372_9·_12)
#      → orca (터미널 핸들·작업 폴더 식별자는 빈 값 · 생존 확인 생략). 워커의 structworker_… 핸들은 터미널이 아니라 ④ 보다 먼저
#   ④ Orca 변수가 있고 Orca 가 «살아 있는 내 터미널» 이라 답함(2초 한도)     → orca (+ 터미널 핸들·작업 폴더 식별자)
#   ④' Orca 채팅 창 — 터미널 변수는 없고 ENTRYPOINT=orca (prj3#Issue1372_9)
#      → orca (터미널 핸들·작업 폴더 식별자는 빈 값 · 생존 확인 생략)
#   ⑤ 그 밖                                                                  → terminal
#   Orca 확인 실패(꺼짐·CLI 없음·시간 초과)는 terminal 로 떨어지고 사유를 근거(HOST_REASON)에 적는다.
#
# API (모두 현재 셸에서 부른다 — `$(…)` 서브셸이면 값이 사라진다)
#   host_detect <sid> [claude_pid] [fresh]
#       → HOST · HOST_REASON · HOST_ENTRYPOINT · HOST_ORCA_TERMINAL · HOST_ORCA_WORKTREE · HOST_ORCA_SESSION(Orca 채팅 id 후보, prj3#Issue1382) 를 정한다.
#       세션별 캐시가 있으면 판정·Orca 확인을 다시 하지 않는다(외부 exec 0). `fresh` 는 캐시를 무시하고 다시 판정해 덮어쓴다
#       (SessionStart — resume 이 다른 호스트일 수 있다).
#   host_cached <sid>         → rc 0 = 캐시 적중(HOST* 를 채운다). 외부 exec 0 — 판정 전에 «이미 있나» 만 볼 때
#   host_is <host> <sid>      → rc 0 = 그 세션이 해당 호스트. 외부 exec 0(캐시·옛 Zed 마커 조회만) — 매 질문의 무음 경로용
#
# 주입구(테스트 전용 — 운영에선 설정하지 않는다)
#   HOST_CACHE_DIR       세션 캐시 디렉토리 (기본 ~/.claude/.host-sessions)
#   ZED_MARKER_DIR       Zed 마커 디렉토리 (기본 ~/.claude/.zed-sessions) — Issue289·912 에서 이어받음
#   HOST_ORCA_CHECK_FN   Orca 확인 함수 이름 (기본 host_orca_alive) — `fn <handle> <worktree_id>` → stdout 사유 · rc 0=살아 있음
#   HOST_ZED_PROC_FN     Zed 조상 판정 함수 이름 (기본 zed_detect_by_proc) — `fn <pid>` → rc 0 = Zed
#   HOST_ORCA_TIMEOUT    Orca 확인 한도 초 (기본 2)

HOST_CACHE_DIR="${HOST_CACHE_DIR:-$HOME/.claude/.host-sessions}"
ZED_MARKER_DIR="${ZED_MARKER_DIR:-$HOME/.claude/.zed-sessions}"

# ── Zed 신호 (Issue289 · 313 · 912 — 구 zed-detect.sh 를 판정기 안으로) ─────────────────────────────
# Zed 는 VSCode 확장이 아니라 ACP 브리지(@agentclientprotocol/claude-agent-acp)로 Claude Code 를 붙인다 →
#   ~/.claude/ide/*.lock 미생성 + CLAUDE_CODE_ENTRYPOINT=sdk-ts. 남는 결정적 신호는 **부모 프로세스 체인**:
#   Zed.app → npm exec @agentclientprotocol/claude-agent-acp → node .bin/claude-agent-acp → claude
# 비용 가드: ps 조회는 판정(fresh)할 때만. 결과는 캐시·마커로 남기고 이후엔 파일 존재만 본다.

# zed_detect_by_proc <start_pid> → rc 0 = Zed 세션 — 조상 체인을 최대 12단계 거슬러 올라간다
zed_detect_by_proc() {
  local pid="$1" depth=0 line ppid cmd
  case "$pid" in ''|*[!0-9]*) return 1 ;; esac
  while [ "$depth" -lt 12 ] && [ -n "$pid" ] && [ "$pid" != "0" ] && [ "$pid" != "1" ]; do
    line=$(ps -o ppid=,command= -p "$pid" 2>/dev/null) || return 1
    [ -z "$line" ] && return 1
    ppid=$(printf '%s' "$line" | awk '{print $1}')
    cmd=$(printf '%s' "$line" | cut -d' ' -f2-)
    case "$cmd" in
      *claude-agent-acp*|*Zed.app*|*/zed\ *|*/zed) return 0 ;;
    esac
    pid="$ppid"
    depth=$((depth + 1))
  done
  return 1
}

# zed_marker_path <sid> → 마커 경로 (파일명 안전화)
zed_marker_path() {
  local sid
  sid=$(printf '%s' "$1" | tr -c 'A-Za-z0-9-' '-')
  printf '%s/%s' "$ZED_MARKER_DIR" "$sid"
}

# zed_mark <sid> — Zed 세션 마커 기록 + 7일 초과 마커 prune
zed_mark() {
  [ -n "$1" ] || return 0
  mkdir -p "$ZED_MARKER_DIR" 2>/dev/null || return 0
  : > "$(zed_marker_path "$1")" 2>/dev/null
  find "$ZED_MARKER_DIR" -type f -mtime +7 -delete 2>/dev/null
}

# zed_is_marked <sid> → rc 0 = 캐시된 Zed 세션 (ps 조회 없음) — prj3#Issue912: 외부 exec 0
#   zed_marker_path 의 `tr -c` 와 같은 안전화를 bash 치환으로 한다(서브셸·tr 없음).
zed_is_marked() {
  [ -n "$1" ] || return 1
  [ -f "$ZED_MARKER_DIR/${1//[^A-Za-z0-9-]/-}" ]
}

# ── Orca 확인 ────────────────────────────────────────────────────────────────────────────────
# host_orca_alive <handle> <worktree_id> → stdout 사유 한 줄 · rc 0 = Orca 가 «살아 있는 내 터미널» 이라 답함
#   Orca 가 심는 환경 변수는 tmux 서버나 다른 앱으로 샌다 — 변수만 믿지 않고 한 번 묻는다.
#   Orca CLI 호출 문장은 Orca 어댑터(orca-adapter.sh, prj3#Issue1372_3)에만 있다 — 여기서는 그 orca_alive 를 부를 뿐이다.
#   한도(HOST_ORCA_TIMEOUT, 기본 2초)를 넘기면 어댑터가 끊는다.
# 자기 위치는 bash 치환으로 — `dirname` 외부 exec 를 source 마다 1회 태우면 무음 hook 하한 가드(ask-intercept ≤4)를 넘는다(prj3#Issue1399 — tdd 92)
_HOST_DETECT_HERE="${BASH_SOURCE[0]%/*}"; [ "$_HOST_DETECT_HERE" = "${BASH_SOURCE[0]}" ] && _HOST_DETECT_HERE=.
_HOST_DETECT_HERE="$(cd "$_HOST_DETECT_HERE" 2>/dev/null && pwd)"
# shellcheck source=orca-adapter.sh
. "$_HOST_DETECT_HERE/orca-adapter.sh" 2>/dev/null || true
host_orca_alive() {
  if ! command -v orca_alive >/dev/null 2>&1; then echo "Orca 어댑터 로드 실패"; return 1; fi
  orca_alive "${1:-}" "${2:-}"
}

# ── 세션 캐시 ────────────────────────────────────────────────────────────────────────────────
# 파일 하나 = 세션 하나. 줄마다 `키=값`. 조회는 bash 내장(read)만 쓴다 — 외부 exec 0.
_host_cache_file() { printf '%s/%s' "$HOST_CACHE_DIR" "${1//[^A-Za-z0-9-]/-}"; }

# _host_cache_load <sid> → rc 0 = 적중(HOST* 를 채운다)
_host_cache_load() {
  local f line k v found=0
  [ -n "${1:-}" ] || return 1
  f=$(_host_cache_file "$1")
  [ -f "$f" ] || return 1
  HOST=""; HOST_REASON=""; HOST_ENTRYPOINT=""; HOST_ORCA_TERMINAL=""; HOST_ORCA_WORKTREE=""; HOST_ORCA_SESSION=""
  while IFS= read -r line || [ -n "$line" ]; do
    k="${line%%=*}"; v="${line#*=}"
    case "$k" in
      host) HOST="$v"; found=1 ;;
      reason) HOST_REASON="$v" ;;
      entrypoint) HOST_ENTRYPOINT="$v" ;;
      orca_terminal) HOST_ORCA_TERMINAL="$v" ;;
      orca_worktree) HOST_ORCA_WORKTREE="$v" ;;
      orca_session) HOST_ORCA_SESSION="$v" ;;
    esac
  done < "$f"
  [ "$found" -eq 1 ] && [ -n "$HOST" ]
}

# host_cached <sid> — 공개 래퍼(호출자가 miss 일 때만 pid 를 구해 host_detect 를 부르려고 쓴다)
host_cached() { _host_cache_load "$1"; }

# _host_cache_store <sid> — 현재 HOST* 를 기록(원자적 교체) + 30일 초과 캐시 prune
_host_cache_store() {
  local f tmp
  [ -n "${1:-}" ] || return 0
  mkdir -p "$HOST_CACHE_DIR" 2>/dev/null || return 0
  f=$(_host_cache_file "$1"); tmp="$f.$$"
  {
    printf 'host=%s\n' "$HOST"
    printf 'reason=%s\n' "$HOST_REASON"
    printf 'entrypoint=%s\n' "$HOST_ENTRYPOINT"
    printf 'orca_terminal=%s\n' "$HOST_ORCA_TERMINAL"
    printf 'orca_worktree=%s\n' "$HOST_ORCA_WORKTREE"
    printf 'orca_session=%s\n' "$HOST_ORCA_SESSION"
  } > "$tmp" 2>/dev/null && mv -f "$tmp" "$f" 2>/dev/null
  find "$HOST_CACHE_DIR" -type f -mtime +30 -delete 2>/dev/null
  return 0
}

# ── 판정 ─────────────────────────────────────────────────────────────────────────────────────
# host_detect <sid> [claude_pid] [fresh]
host_detect() {
  local sid="${1:-}" pid="${2:-}" mode="${3:-}"
  local orca_fn="${HOST_ORCA_CHECK_FN:-host_orca_alive}" zed_fn="${HOST_ZED_PROC_FN:-zed_detect_by_proc}"
  local why

  if [ "$mode" != "fresh" ] && _host_cache_load "$sid"; then
    return 0
  fi

  HOST=""; HOST_REASON=""; HOST_ORCA_TERMINAL=""; HOST_ORCA_WORKTREE=""; HOST_ORCA_SESSION=""
  HOST_ENTRYPOINT="${CLAUDE_CODE_ENTRYPOINT:-}"; HOST_ENTRYPOINT="${HOST_ENTRYPOINT//$'\n'/ }"

  if [ "$HOST_ENTRYPOINT" = "claude-vscode" ]; then
    HOST="vscode"; HOST_REASON="VSCode 확장(CLAUDE_CODE_ENTRYPOINT=claude-vscode)"
  elif [ -n "$pid" ] && "$zed_fn" "$pid"; then
    HOST="zed"; HOST_REASON="프로세스 조상에 Zed"
  elif [ -n "$sid" ] && zed_is_marked "$sid"; then
    # Issue313: ps 조상 체인 판정 실패 폴백 — resume·재등록으로 체인이 끊긴 경우 이전에 기록해 둔 마커로 복구
    HOST="zed"; HOST_REASON="Zed 마커 캐시(재개 — 조상 체인 없음)"
  elif [ -n "${TMUX:-}" ]; then
    HOST="terminal"; HOST_REASON="tmux 안(어느 터미널에서든 붙을 수 있어 Orca 로 보지 않음)"
  elif [ "${ORCA_STRUCTURED_SESSION:-}" = "1" ]; then
    # prj3#Issue1372_9·_12: Orca 구조화 세션 — 네이티브 채팅 창과 오케스트레이션 워커 몸체.
    #   워커 몸체는 ORCA_TERMINAL_HANDLE=structworker_… 를 갖지만 그 핸들은 Orca 터미널 목록(어댑터 orca_terminal_list)에 없고 terminal send/read 도
    #   안 된다 → ④ 의 생존 확인보다 **먼저** 본다(④ 로 가면 «목록에 없음» 으로 terminal 오판 — prj3#Issue1372_5 실측).
    #   핸들·작업 폴더는 비운다 — «caps.orca_terminal 빈 값이면 터미널 동작 금지» 계약. 원래 핸들은 사유에만 남긴다(추적용).
    HOST="orca"
    HOST_REASON="Orca 구조화 세션(채팅 창·워커 몸체 — CLAUDE_CODE_ENTRYPOINT=${HOST_ENTRYPOINT:-없음} · ORCA_STRUCTURED_SESSION=1${ORCA_TERMINAL_HANDLE:+ · 구조화 핸들 ${ORCA_TERMINAL_HANDLE} 은 터미널 아님}) — 터미널 핸들 없음·생존 확인 생략"
  elif [ -n "${ORCA_WORKTREE_ID:-}${ORCA_PANE_KEY:-}${ORCA_TERMINAL_HANDLE:-}" ]; then
    why=$("$orca_fn" "${ORCA_TERMINAL_HANDLE:-}" "${ORCA_WORKTREE_ID:-}")
    if [ $? -eq 0 ]; then
      HOST="orca"; HOST_REASON="Orca 변수 + ${why:-Orca 확인}"
      HOST_ORCA_TERMINAL="${ORCA_TERMINAL_HANDLE:-}"; HOST_ORCA_TERMINAL="${HOST_ORCA_TERMINAL//$'\n'/ }"
      HOST_ORCA_WORKTREE="${ORCA_WORKTREE_ID:-}"; HOST_ORCA_WORKTREE="${HOST_ORCA_WORKTREE//$'\n'/ }"
    else
      HOST="terminal"; HOST_REASON="Orca 변수 있으나 확인 실패 — ${why:-사유 없음}"
    fi
  elif [ "$HOST_ENTRYPOINT" = "orca" ]; then
    # prj3#Issue1372_9: Orca 네이티브 채팅 창 — 터미널이 아니라 터미널 핸들·작업 폴더 식별자(ORCA_TERMINAL_HANDLE 등)가 없다.
    #   엔트리포인트(sessions.json entrypoint=orca)와 열기 대상이 같은 Orca 여야 하므로 host=orca. HOST_ORCA_TERMINAL·WORKTREE 는 빈 값.
    #   `terminal list` 생존 확인은 하지 않는다 — 채팅 창은 열린 터미널이 없어도 살아 있어 «터미널 0개» 를 죽음으로 오판한다.
    #   (tmux·Zed·VSCode 는 위에서 먼저 걸러진다 — Orca 변수가 샌 경우 방어는 그 순서가 한다)
    HOST="orca"; HOST_REASON="Orca 채팅 창(CLAUDE_CODE_ENTRYPOINT=orca · ORCA_STRUCTURED_SESSION=없음) — 터미널 핸들 없음·생존 확인 생략"
  else
    HOST="terminal"; HOST_REASON="VSCode·Zed·tmux·Orca 신호 없음"
  fi
  # prj3#Issue1382: Orca 채팅(구조화) 세션은 터미널 핸들이 없다 — «그 세션으로 가기» 가 채팅 id 로 가도록 후보를 싣는다.
  #   ORCA_AGENT_SESSION_ID(Orca 가 채팅 몸체에 넘기는 id — 재개 세션은 Claude sid 와 다르다, 2026-11-22 Orca 1.4.266 실측)
  #   > ORCA_PANE_KEY(`structured-agent-session-<id>:<uuid>`)의 id > Claude sid 에서 유도(`claude_<sid 의 - 를 _>` — Orca 에이전트 목록 실측 형식).
  #   뒤의 둘은 추정일 뿐이다 — 어댑터가 `agent show` 로 검증하고 못 찾으면 작업 폴더 폴백.
  if [ "$HOST" = "orca" ] && [ -z "$HOST_ORCA_TERMINAL" ]; then
    HOST_ORCA_SESSION="${ORCA_AGENT_SESSION_ID:-}"
    local pk="${ORCA_PANE_KEY:-}"
    case "$pk" in
      structured-agent-session-*:*) pk="${pk#structured-agent-session-}"; [ -z "$HOST_ORCA_SESSION" ] && HOST_ORCA_SESSION="${pk%%:*}" ;;
    esac
    if [ -z "$HOST_ORCA_SESSION" ] && [ -n "$sid" ]; then HOST_ORCA_SESSION="claude_${sid//-/_}"; fi
    HOST_ORCA_SESSION="${HOST_ORCA_SESSION//$'\n'/ }"
  fi
  HOST_REASON="${HOST_REASON//$'\n'/ }"

  # Zed 마커 — 재개 때 조상 체인이 끊겨도 복구하는 캐시(Issue313). Zed 가 아니게 되면 낡은 마커를 거둔다.
  if [ "$HOST" = "zed" ]; then
    [ -n "$sid" ] && zed_mark "$sid"
  elif [ -n "$sid" ] && zed_is_marked "$sid"; then
    rm -f "$(zed_marker_path "$sid")" 2>/dev/null
  fi
  _host_cache_store "$sid"
  return 0
}

# host_is <host> <sid> → rc 0 = 그 세션이 해당 호스트 — 외부 exec 0
#   캐시 적중이면 캐시가 이긴다. 캐시가 없고 옛 hook 이 남긴 Zed 마커만 있는 세션(업그레이드 직후 진행 중인 세션)은 zed.
host_is() {
  local want="${1:-}" sid="${2:-}" f line h=""
  [ -n "$want" ] && [ -n "$sid" ] || return 1
  f=$(_host_cache_file "$sid")
  if [ -f "$f" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
      case "$line" in host=*) h="${line#host=}"; break ;; esac
    done < "$f"
  fi
  if [ -z "$h" ] && zed_is_marked "$sid"; then h="zed"; fi
  [ "$h" = "$want" ]
}
