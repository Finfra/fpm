#!/bin/bash
# fpm-hub-session-register.sh — SessionStart hook: claude 세션을 hub live 카드로 등록
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT:
#   ~/_git/___pm/_doc_arch/hub_htm.md. 절차: ~/.claude/rules/global-scar-change-rules.md
#
# Issue121: hub 📡 활성 세션 카드는 Mode C dashboard 세션만 노출했음. 일반 claude
# 세션(예: tmux pm window 1)을 per-window live 카드로 노출하려면 SessionStart 시점에
# sid + cwd 를 ___pm hub /session/register (content_type=live) 로 등록해야 함.
# hook-feed 는 cwd 단위(sid 없음)라 동일 cwd 다중 window 구분 불가 → sid 등록 필요.
#
# 동작:
#   1. stdin JSON 에서 session_id + cwd + source 추출
#   2. healthz 200 확인 (서버 미기동 → silent exit 0, SessionStart 비블로킹)
#   3. POST /session/register?cwd=<abs> body={sid, content_type:"live", capabilities:{...}}
#   4. fire-and-forget (--max-time 2, 백그라운드) — Claude Code 시작 지연 방지
#
# 서버측 content_type=live liveness 게이트·카드 렌더는 prj1 ___pm#Issue98 소관.
# 본 훅의 POST 는 서버가 live 를 아직 무시해도 무해 (sid entry 등록만 수행).

_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }   # prj3#Issue1250 — Windows 의 /dev/stdin 열기 실패 대비
hook_read_stdin input

# Issue122: pid 추출 — stdin JSON 의 pid 필드(존재 시) 우선, 없으면 $PPID(훅 부모=claude).
# pid 는 서버(Issue99) live 카드 dedup·liveness(사망 즉시 prune) 권위 신호 — content_type=live 필수.
# prj3#Issue921 — python3(≈17ms CPU) → jq 1회. 필드 의미는 종전과 같다(공백 구분 → 0x1f 구분: 공백 든 cwd 도 보존)
#   transcript_path 도 여기서 함께 꺼낸다(종전엔 아래에서 python3 를 한 번 더 띄웠다)
IFS=$'\x1f' read -r SID CWD SRC PID_JSON TRANSCRIPT <<< "$(printf '%s' "$input" | jq -r '
  [(.session_id // ""), (.cwd // ""), (.source // ""), (.pid // "" | tostring), (.transcript_path // "")]
  | map(tostring | gsub("[\u001f\n]"; " ")) | join("\u001f")' 2>/dev/null)"

[ -z "$SID" ] && exit 0

# prj1#Issue341→prj3#Issue428: pid 산출(생존 확인 + 부모 체인 claude 승격)은
#   lib/claude-pid.sh 단일 지점. topic.sh·model.sh 재등록 경로와 판정 공유.
# shellcheck source=lib/claude-pid.sh
# prj3#Issue545 — 번들(플러그인) 설치본은 ~/.claude/hooks/lib 가 없다.
# prj3#Issue1205 — 우선순위는 자기 위치(`_HOOKS_SELF`)다. HOME 쪽을 먼저 보면 두 설치가 공존하는 머신에서 다른 버전의 lib 를 source 한다
_HOOKS_SELF="${BASH_SOURCE[0]:-$0}"; case "$_HOOKS_SELF" in */*) _HOOKS_SELF="${_HOOKS_SELF%/*}" ;; *) _HOOKS_SELF="$PWD" ;; esac
FPM_LIB_DIR="$_HOOKS_SELF/lib"
[ -d "$FPM_LIB_DIR" ] || FPM_LIB_DIR="$HOME/.claude/hooks/lib"
. "$FPM_LIB_DIR/claude-pid.sh"

[ -z "$CWD" ] && exit 0   # Issue179: PWD fallback 제거 — hook 컨텍스트 PWD 는 frontmost 반영 위험(세션 오귀속), doc-register.sh:43 표준 정합
case "$CWD" in /*) ;; *) exit 0 ;; esac   # 절대경로만

SERVER_PORT="${HTM_SERVER_PORT:-9876}"
HEALTH_URL="http://127.0.0.1:${SERVER_PORT}/healthz"

health=$(curl -s -o /dev/null -w "%{http_code}" --max-time 2 "$HEALTH_URL" 2>/dev/null)
[ "$health" = "200" ] || exit 0

# prj3#Issue921 — pid 해소(부모 체인 ps 최대 13회)는 hub 생존이 확인된 뒤에만. 종전엔 healthz 전에 돌아
#   서버 미기동(무발동) 경로가 매 SessionStart 마다 ps 를 훑었다. pid 는 아래 BODY 에서만 쓴다
PID=$(fpm_resolve_claude_pid "$PID_JSON" "$PPID")

# tmux window index (가능 시) — 동일 cwd 다중 window 구분용 (Issue122 T3)
# $TMUX 가 훅 env 로 전파되면 정확. 미전파여도 단일 client 면 display-message 가 fallback 으로 동작.
TMUX_WIN=$(tmux display-message -p '#{window_index}' 2>/dev/null)

CWD_ENC=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1]))" "$CWD")
REG_URL="http://127.0.0.1:${SERVER_PORT}/session/register?cwd=${CWD_ENC}"

# prj3#Issue1372_1: 호스트 판정은 판정기(lib/host-detect.sh) 한 곳이다 — 이 hook 은 환경 신호(CLAUDE_CODE_ENTRYPOINT ·
#   ORCA_* · Zed 조상)를 직접 읽지 않는다. 등록(SessionStart)은 항상 새로 판정해 캐시를 덮어쓴다(resume 이 다른 호스트일 수 있다).
#   종전 Issue177(entrypoint 출처 배지)·Issue289·313(Zed editor 신호·마커 캐시)은 판정기 안으로 옮겼고 caps 값은 그대로다:
#   caps.entrypoint · caps.editor(zed 일 때만) 는 유지하고, 새 칸 caps.host(+근거·Orca 핸들·작업 폴더 식별자)를 더한다.
#   Orca 확인이 최악 2초 걸릴 수 있다 — Orca 변수가 있고 tmux·VSCode·Zed 가 아닐 때뿐.
. "$FPM_LIB_DIR/host-detect.sh" 2>/dev/null || true
HOST="" HOST_REASON="" HOST_ENTRYPOINT="" HOST_ORCA_TERMINAL="" HOST_ORCA_WORKTREE="" HOST_ORCA_SESSION=""
command -v host_detect >/dev/null 2>&1 && host_detect "$SID" "$PID" fresh
ENTRY="$HOST_ENTRYPOINT"
EDITOR_SIG=""
[ "$HOST" = "zed" ] && EDITOR_SIG="zed"

# Issue342(S3): 기동자 신호 — 세션을 띄운 주체가 심는 env FPM_SESSION_ORIGIN.
#   ⚠️ CLAUDE_CODE_ENTRYPOINT(위 ENTRY)와 축이 다르다 — 저쪽은 "어느 에디터",
#   이쪽은 "누가 띄웠나"(pm-do 위임·board runner·사람). 서버는 caps.launched_by 로 받는다.
#   미설정이면 아예 안 보낸다. manual 로 단정하지 않는 이유는 배선 누락과 수동 기동이
#   구분되지 않게 되기 때문이다(서버도 미상을 빈 문자열로 남긴다).
case "${FPM_SESSION_ORIGIN:-}" in
  pm-do|board|manual|ide) LAUNCHED_BY="$FPM_SESSION_ORIGIN" ;;
  *)                      LAUNCHED_BY="" ;;
esac
# prj3#Issue1372_4 — env 기원이 없어도 이전에 handoff 표식을 받은 세션(resume·compact 로 SessionStart 가 다시 도는 경우)은 마커로 잇는다.
#   fork 0 — 마커 디렉토리가 없으면 조회 1회로 끝난다
if [ -z "$LAUNCHED_BY" ]; then
  . "$FPM_LIB_DIR/delegated-body.sh" 2>/dev/null && fpm_delegated_kind "$SID" && LAUNCHED_BY="$FPM_DELEGATED_KIND"
fi

# Issue221(보너스): resume 세션 model 선탐색 — SessionStart(source=resume/compact) 시점엔
#   transcript 에 이미 assistant .message.model 존재 → dot 을 첫 응답 前 즉시 표시.
#   신규(source=startup) 세션은 transcript 비어 MODEL='' → 무해(기존 동작 유지, Stop 훅이 채움).
MODEL=""
if [ -n "$TRANSCRIPT" ] && [ -f "$TRANSCRIPT" ]; then
  MODEL=$(tail -n 400 "$TRANSCRIPT" 2>/dev/null | python3 -c "
import sys, json
last = ''
for line in sys.stdin:
    try:
        m = (json.loads(line).get('message') or {}).get('model')
        if m:
            last = m
    except Exception:
        pass
print(last)
" 2>/dev/null)
fi

BODY=$(python3 -c "
import json, sys
sid, src, win, pid, entry, model, editor, launched_by, host, host_reason, orca_terminal, orca_worktree, orca_session = sys.argv[1:14]
caps = {'tmux_window': win, 'source': src, 'kind': 'live'}
if entry:
    caps['entrypoint'] = entry   # Issue177: 출처 배지용 (claude-vscode|cli|...)
if model:
    caps['model'] = model        # Issue221: resume 세션 모델 신호등 즉시 표시
if editor:
    caps['editor'] = editor      # Issue289: 서버 _origin_from_caps 가 origin=zed 로 소비
if launched_by:
    caps['launched_by'] = launched_by   # Issue342 S3: 기동자(pm-do|board|manual|ide)
if host:
    caps['host'] = host                 # prj3#Issue1372_1: 호스트(vscode|zed|orca|terminal) — 판정기 결과
    if host_reason:
        caps['host_reason'] = host_reason
    if orca_terminal:
        caps['orca_terminal'] = orca_terminal   # Orca 면 터미널 핸들 — «그 세션으로 가기» 가 쓴다
    if orca_worktree:
        caps['orca_worktree'] = orca_worktree   # Orca 작업 폴더 식별자
    if orca_session:
        caps['orca_session_id'] = orca_session  # prj3#Issue1382: Orca 채팅 세션 id 후보(터미널 핸들 없는 채팅) — 어댑터가 agent show 로 검증
body = {'sid': sid, 'content_type': 'live', 'capabilities': caps}
try:
    body['pid'] = int(pid)   # Issue122: 서버 계약 pid(int) 필수
except (ValueError, TypeError):
    pass
print(json.dumps(body))
" "$SID" "$SRC" "$TMUX_WIN" "$PID" "$ENTRY" "$MODEL" "$EDITOR_SIG" "$LAUNCHED_BY" "$HOST" "$HOST_REASON" "$HOST_ORCA_TERMINAL" "$HOST_ORCA_WORKTREE" "$HOST_ORCA_SESSION")

curl -s --max-time 2 \
  -X POST "$REG_URL" \
  -H "Content-Type: application/json" \
  -d "$BODY" \
  >/dev/null 2>&1 &

exit 0
