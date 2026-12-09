#!/usr/bin/env bash
# hook-input.sh — hook stdin JSON 파싱 단일 지점 라이브러리 (source 전용, 배선 없음), Issue305_3/F2-1
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 라이브러리는 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# 발동: 다른 hook 이 `source` 한 뒤 `hook_input_parse "$input"` 을 호출할 때만.
# no-op: 이벤트에 직접 배선되지 않음(미배선 스크립트). 단독 실행 시 아무 것도 하지 않음.
#
# 왜 필요한가 (F2-1 실측, 2026-07-31):
#   UserPromptSubmit 에 걸린 hook 4건이 **같은 stdin JSON 을 각자 python3 로 재파싱**했다.
#   python3 기동 20.4ms × 4 = 82ms 를 매 프롬프트마다 고정 지출. jq 는 같은 일을 3.7ms 에 한다.
#   → ① 파서를 jq 로 교체 ② 디스패처가 1회만 파싱하고 자식은 그 결과를 물려받게 한다.
#
# 계약:
#   hook_input_parse "<raw json>" 호출 후 아래가 채워진다(없으면 빈 문자열).
#     HOOK_CWD · HOOK_PROMPT · HOOK_SESSION_ID · HOOK_PID · HOOK_TRANSCRIPT · HOOK_TOOL · HOOK_FILE · HOOK_CMD
#     HOOK_STOP_ACTIVE (Issue370 — Stop 계열이 무한 루프 방지에 쓴다. 값은 "true"/"" 로 정규화)
#   HOOK_INPUT_PARSED=1 이 이미 환경에 있으면 **재파싱하지 않는다**(디스패처가 미리 파싱한 경우).
#   파싱 실패·jq 부재는 fail-soft — 빈 값으로 두고 rc=0. 호출자가 빈 cwd 를 보고 판단한다.

hook_input_parse() {
  # 디스패처가 이미 파싱해 export 했으면 비용 0
  if [ "${HOOK_INPUT_PARSED:-0}" = "1" ]; then
    HOOK_CWD="${HOOK_CWD-}"; HOOK_PROMPT="${HOOK_PROMPT-}"
    HOOK_SESSION_ID="${HOOK_SESSION_ID-}"; HOOK_PID="${HOOK_PID-}"
    HOOK_TRANSCRIPT="${HOOK_TRANSCRIPT-}"; HOOK_TOOL="${HOOK_TOOL-}"; HOOK_FILE="${HOOK_FILE-}"
    HOOK_CMD="${HOOK_CMD-}"; HOOK_STOP_ACTIVE="${HOOK_STOP_ACTIVE-}"
    return 0
  fi

  local raw="${1-}"
  HOOK_CWD=""; HOOK_PROMPT=""; HOOK_SESSION_ID=""; HOOK_PID=""; HOOK_TRANSCRIPT=""; HOOK_TOOL=""; HOOK_FILE=""; HOOK_CMD=""; HOOK_STOP_ACTIVE=""

  if [ -z "$raw" ]; then
    return 0
  fi

  # jq 우선 — @sh 가 각 값을 작은따옴표로 포장하므로 개행·따옴표·$·백틱이 있어도 eval 안전.
  if command -v jq >/dev/null 2>&1; then
    eval "$(printf '%s' "$raw" | jq -r '
      @sh "HOOK_CWD=\(.cwd // "") HOOK_PROMPT=\(.prompt // "") HOOK_SESSION_ID=\(.session_id // "") HOOK_PID=\(.pid // "") HOOK_TRANSCRIPT=\(.transcript_path // "") HOOK_TOOL=\(.tool_name // "") HOOK_FILE=\(.tool_input.file_path // "") HOOK_CMD=\(.tool_input.command // "") HOOK_STOP_ACTIVE=\(if (.stop_hook_active // false) then "true" else "" end)"
    ' 2>/dev/null)" 2>/dev/null
  fi

  # jq 부재·파싱 실패 시에만 python3 fallback (기동 비용 20ms 를 여기서만 낸다)
  if [ -z "${HOOK_CWD:-}" ] && [ -z "${HOOK_PROMPT:-}" ]; then
    eval "$(printf '%s' "$raw" | python3 -c "
import sys, json, shlex
try:
    d = json.load(sys.stdin)
except Exception:
    d = {}
if not isinstance(d, dict):
    d = {}
ti = d.get('tool_input') or {}
for k, v in (('HOOK_CWD','cwd'), ('HOOK_PROMPT','prompt'), ('HOOK_SESSION_ID','session_id'),
             ('HOOK_PID','pid'), ('HOOK_TRANSCRIPT','transcript_path'), ('HOOK_TOOL','tool_name')):
    print(k + '=' + shlex.quote(str(d.get(v, '') or '')))
print('HOOK_FILE=' + shlex.quote(str(ti.get('file_path','') or '')))
print('HOOK_CMD=' + shlex.quote(str(ti.get('command','') or '')))
print('HOOK_STOP_ACTIVE=' + ('true' if d.get('stop_hook_active') else ''))" 2>/dev/null)" 2>/dev/null
  fi

  HOOK_CWD="${HOOK_CWD-}"; HOOK_PROMPT="${HOOK_PROMPT-}"
  HOOK_SESSION_ID="${HOOK_SESSION_ID-}"; HOOK_PID="${HOOK_PID-}"
  HOOK_TRANSCRIPT="${HOOK_TRANSCRIPT-}"
  HOOK_TOOL="${HOOK_TOOL-}"; HOOK_FILE="${HOOK_FILE-}"; HOOK_CMD="${HOOK_CMD-}"
  HOOK_STOP_ACTIVE="${HOOK_STOP_ACTIVE-}"
  return 0
}

# hook_prompt_unwrap ["<원문>"] — UserPromptSubmit prompt 에서 IDE·시스템 래퍼 블록을 걷어 HOOK_PROMPT_TEXT 에 둔다
#   (prj3#Issue1309 · 래퍼 제거 판정 단일 지점). 인자가 없으면 HOOK_PROMPT 를 쓴다.
#   왜: VSCode 는 사용자 글 앞에 <ide_opened_file>·<ide_selection> 블록을 붙이고, 그 고정 문구
#   «… may or may not be related …» 가 프롬프트 문구로 판정하는 hook 을 오발시켰다(graphify 넛지 — 복원 235 중 226).
#   규칙: `<태그…>` 부터 첫 `</태그>` 까지를 공백 하나로 바꾼다(닫는 태그가 없으면 손대지 않는다).
#   비용: `<` 가 없으면 fork 0. 있으면 awk 1회(LC_ALL=C 바이트 index — 선형, 실측 2KB 4ms · 100KB 16ms).
#     ⚠️ bash 패턴 치환(`${p%%"<태그"*}`·`${p#*"<태그"}`)으로 쓰지 말 것 — 태그가 뒤쪽에 있으면 위치² 이다(실측 100KB 6초).
#   awk 가 없으면 원문 그대로(fail-soft).
#   fpm-hub-session-topic.sh 의 python 경로(Issue127 후속 WRAP)가 이 함수로 옮겨 왔다 — 목록을 고칠 곳은 여기 하나다.
#   두 번째 인자로 걷을 태그 목록을 줄 수 있다(기본 HOOK_PROMPT_WRAPPERS 전체).
#   · HOOK_PROMPT_CONTEXT_WRAPPERS — 사용자 의도를 싣지 않는 «맥락 래퍼»(IDE 문맥·알림·hook·로컬 명령 출력).
#     트리거 토큰을 찾는 hook(fpm-hub-trigger, prj3#Issue1313)은 이것만 걷는다 — 슬래시 커맨드를 실을 수 있는
#     command-* 는 hook 이 받는 형태를 실측하기 전이라 남긴다(걷으면 `^/<커맨드>` 판정이 죽을 수 있다)
#   · HOOK_PROMPT_WRAPPERS — 맥락 + command-* 전체. 문구 의미로 판정·요약하는 hook(graphify 넛지·hub topic)이 쓴다
HOOK_PROMPT_CONTEXT_WRAPPERS="ide_opened_file ide_selection task-notification system-reminder local-command-stdout local-command-stderr user-prompt-submit-hook"
HOOK_PROMPT_WRAPPERS="$HOOK_PROMPT_CONTEXT_WRAPPERS command-message command-name command-args command-contents"
hook_prompt_unwrap() {
  local _p="${1-${HOOK_PROMPT-}}" _tags="${2-$HOOK_PROMPT_WRAPPERS}" _r
  case "$_p" in
    *"<"*) ;;
    *) HOOK_PROMPT_TEXT="$_p"; return 0 ;;
  esac
  command -v awk >/dev/null 2>&1 || { HOOK_PROMPT_TEXT="$_p"; return 0; }
  # RS 를 원문에 없을 \001 로 둬 통째로 한 레코드로 읽는다. 끝 개행은 `printf x` 로 보존한다(awk 성공 때만 붙는다)
  _r=$(printf '%s' "$_p" | LC_ALL=C awk -v tags="$_tags" '
    BEGIN { RS = "\001" }
    { p = (NR > 1 ? p "\001" : "") $0 }
    END {
      n = split(tags, T, " ")
      for (i = 1; i <= n; i++) {
        o = "<" T[i]; c = "</" T[i] ">"
        while ((s = index(p, o)) > 0) {
          r = substr(p, s + length(o)); e = index(r, c)
          if (e == 0) break
          p = substr(p, 1, s - 1) " " substr(r, e + length(c))
        }
      }
      printf "%s", p
    }' 2>/dev/null && printf x)
  case "$_r" in
    *x) HOOK_PROMPT_TEXT="${_r%x}" ;;
    *)  HOOK_PROMPT_TEXT="$_p" ;;       # awk 실패 → 원문 그대로(빈 문자열로 만들지 않는다)
  esac
  return 0
}
