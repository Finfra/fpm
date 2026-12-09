#!/usr/bin/env bash
# fbot-sendmessage-record.sh — PostToolUse hook (matcher: SendMessage), prj3#Issue739 M1-3
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# 왜 (설계 fbot-org §이슈 축 연동 결정 2): `SendMessage` 로 넘긴 지시는 사후 `dispatch-record` 를 잊으면 원장에
#   영구 누락된다 — 캐스케이드·이슈맵·봇 카드가 모두 원장을 읽는데 그 자리가 빈다.
# 발동: 전송 성공(`"success": true`) + 본문에 이슈 식별자(`Issue<N>`) 또는 `[지시]` → `fbot-state.py sendmessage-record`
#   (판정 단일 지점 — 송신·수신·지시형 3조건, 보고 방향 제외, 기록은 dispatch-record 재사용). 판정 불가 지시형은
#   additionalContext 1줄(원장 오염이 공백보다 비싸다 — 적지 않고 알린다)
#   단 송신·수신 양쪽 다 봇이 아니면 알림도 없다(Issue806 — 비봇 세션 간 대화 오탐, 판정은 fbot-state.py 단일 지점)
# 회의(prj3#Issue1290): 배분으로 적히지 않은 성공 전송(비지시형 협의·보고 방향·판정 불가 지시형)은 봇 쪽 원장에
#   `fbot_event type=meeting` 1행 — 판정·귀속은 fbot-state.py 단일 지점. 훅은 «한쪽이 봇일 수 있는가» 만 싸게 본다
# no-op: 전송 실패 · 비지시형이면서 송신·수신 어느 쪽에도 봇 신호 없음(fork 0회 — 문자열·[ -f ]·read) · 상태 헬퍼 부재
#
# sync — 알림(additionalContext)을 소비하므로 async 로 둘 수 없다. 기록 성공은 조용히 끝난다. 실패는 fail-soft.
set -uo pipefail

input=$(cat)
[[ "$input" =~ \"success\"[[:space:]]*:[[:space:]]*true ]] || exit 0

# 가드 — 지시형(종전) 이거나, 한쪽이 봇일 수 있을 때만 python 을 띄운다(prj3#Issue1290 회의 기록). 전부 fork 0(문자열·[ -f ]·read).
#   ① 지시형 문자열  ② 송신: FBOT_ID · 에이전트 마커(agentfg-/agent-<aid>.bot) · 세션 결속 마커(sid-<sid>.id · sid-<sid>.agent-*.id)
#   ③ 수신: `to` 가 대장 bot_id 꼴(fbot-*) · 타 세션 소켓 → sessions/<pid>.json 의 sessionId 결속 마커
#   최종 판정(대장 조회·귀속·양쪽 비봇 무기록)은 fbot-state.py sendmessage-record 단일 지점이다 — 여기는 «python 을 띄울 가치» 만 본다
_go=0
case "$input" in
  *Issue[0-9]*|*'[지시]'*) _go=1 ;;
esac
if [ "$_go" = 0 ]; then
  _HD="${FBOT_HANDOFF_DIR:-$HOME/.claude/.fbot-handoff}"
  _SID=""; _AID=""; _TO=""
  [[ "$input" =~ \"session_id\"[[:space:]]*:[[:space:]]*\"([A-Za-z0-9_.-]+)\" ]] && _SID="${BASH_REMATCH[1]}"
  [[ "$input" =~ \"agent_id\"[[:space:]]*:[[:space:]]*\"([A-Za-z0-9_.-]+)\" ]] && _AID="${BASH_REMATCH[1]}"
  [[ "$input" =~ \"to\"[[:space:]]*:[[:space:]]*\"([^\"]+)\" ]] && _TO="${BASH_REMATCH[1]}"
  _bound_sid() {   # $1 = session id → 결속 마커가 있으면 0
    [ -n "$1" ] || return 1
    [ -f "$_HD/sid-$1.id" ] && return 0
    local f
    for f in "$_HD/sid-$1".agent-*.id; do [ -e "$f" ] && return 0; break; done
    return 1
  }
  if [ -n "$_AID" ]; then
    { [ -f "$_HD/agentfg-$_AID.bot" ] || [ -f "$_HD/agent-$_AID.bot" ]; } && _go=1
  elif [ -n "${FBOT_ID:-}" ] || _bound_sid "$_SID"; then
    _go=1
  fi
  if [ "$_go" = 0 ]; then
    case "$_TO" in
      fbot-*) _go=1 ;;
      uds:*)
        _pid="${_TO##*/}"; _pid="${_pid%%.*}"
        _sf="${FBOT_CC_SESSIONS_DIR:-$HOME/.claude/sessions}/$_pid.json"
        if [ -f "$_sf" ]; then
          _line=""; IFS= read -r -d '' _line < "$_sf" || true
          [[ "$_line" =~ \"sessionId\"[[:space:]]*:[[:space:]]*\"([A-Za-z0-9_.-]+)\" ]] && _bound_sid "${BASH_REMATCH[1]}" && _go=1
        fi ;;
      *) [ -f "$_HD/agentfg-$_TO.bot" ] || [ -f "$_HD/agent-$_TO.bot" ] && _go=1 ;;
    esac
  fi
fi
[ "$_go" = 1 ] || exit 0

STATE_PY="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/fbot-state.py"
[ -f "$STATE_PY" ] || exit 0

out=$(printf '%s' "$input" | python3 "$STATE_PY" sendmessage-record 2>/dev/null) || exit 0
printf '%s' "$out" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
n = d.get("notice")
if n:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": n}}, ensure_ascii=False))
' 2>/dev/null
exit 0
