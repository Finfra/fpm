#!/bin/bash
# fpm-ask-intercept.sh — PreToolUse hook (matcher: AskUserQuestion)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT:
#   ~/.claude/_doc_arch/hub-mode-arch.md. 절차: ~/.claude/rules/global-scar-change-rules.md
#
# Issue45 (2026-05-19): Mode A paste-back 제거. ___pm htm-server (port 9876) 가
#   상시 운영되는 환경을 전제로 form 자동 회수 단일 경로로 단순화.
#   서버 down 시 fail-loud — paste-back fallback 없음.
#
# 동작:
#   - .hub-active/<hash> 플래그 없음 → 통과 (exit 0) [Issue283]. 플래그는 effective=off 도 이긴다 [Issue1015 ③]
#   - 플래그 있음 + healthz 200 + /register OK → deny + form 자동 회수 지시 주입
#   - 플래그 있음 + 서버 실패                 → deny + 서버 재시작 안내 + 종료 옵션 제시
#   - Mode C(Live Dashboard) 는 본 hook 영향 받지 않음 (별도 dashboard agent)
#
# Issue126 (2026-06-03): b모드 명시 트리거 `..ask` 신설. `..ask` 는 fpm-hub-trigger.sh 에서
#   .hub-active/<hash> 플래그를 touch 하므로, 본 hook 은 트리거 종류(자동 모드 / `..show` / `..ask`)와
#   무관하게 동일 form 자동 회수 경로를 재사용함 (플래그 기반 단일 진입 — 별도 분기 불필요).
#   Issue133 (2026-06-03): a모드 render 트리거 `..hub`→`..show` rename (토글 `..hub stop` 등은 보존).
#
# Issue492 (2026-09-01): 짝 a(`..show` 렌더)가 있으면 b(폼) 문서를 **만들지 않는다**.
#   폼 조각을 `POST /ask-register` 로 등록하고 `a?ask=<id>` 를 열면 서버가 모달로 얹는다
#   (짝 이슈 prj1#Issue452 — 주종 역전). 종전 Issue143 의 55vh iframe 임베드는 폐기.
#   b 경로는 살아 있다 — 짝 a 없는 턴 · 등록 실패 폴백 · `render_target: vscode` 표면.
#
# 이전 이력:
#   - Issue37: ___pm 서버 의존 분리, Mode A paste-back 도입
#   - Issue38: 서버 healthz 기반 Mode B 자동 회수 추가 (옵셔널)
#   - Issue45: Mode A 제거, 서버 가정 단일화

set -u

# prj3#Issue1192 — 형제 hook 은 자기 위치 기준으로 부른다. 플러그인 전용 설치(prj3 체크아웃 없음·Windows)에는
#   `$HOME/.claude/hooks` 가 없다. 개발 머신(prj3)에서는 같은 값이 나온다. fork 0(hot path 비용 불변).
_HOOKS_SELF="${BASH_SOURCE[0]:-$0}"; case "$_HOOKS_SELF" in */*) _HOOKS_SELF="${_HOOKS_SELF%/*}" ;; *) _HOOKS_SELF="$PWD" ;; esac
. "$_HOOKS_SELF/hub-scope.sh"

# prj3#Issue845 ③: `$(cat)` 대신 내장 리다이렉트(외부 exec 0). 폼 lib(ask-common → hub-browser 의 awk 선로드)는
#   게이트 통과 뒤에만 source 한다 — off 분기(음성)에는 쓰이지 않는다.
_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }   # prj3#Issue1250 — Windows 의 /dev/stdin 열기 실패 대비
hook_read_stdin input

# Issue360_4: cwd·session_id 파싱을 판정 단일 지점 hook-input.sh 로 위임(jq 1회, 3.7ms).
#   종전엔 python3 를 cwd·session_id 각각 기동해 no-op 경로에서만 프로세스 2개를 태웠다.
. "$_HOOKS_SELF/hook-input.sh"
hook_input_parse "$input"
cwd="$HOOK_CWD"

# Issue283: cwd 스코프 플래그 + effective 재판정 2중 게이트.
#   (1) 플래그는 `.hub-active/<md5(cwd)[:8]>` — 타 세션(hub on 프로젝트)이 켠 플래그를 주워
#       off 프로젝트에서 form 이 뜨던 누수 차단.
#   (2) 플래그가 stale 하게 남아도 SYSTEM_OFF > .hub-state/<hash> > IS_PROJECT 판정이 off 면 통과.
#
# Issue360_4: 게이트 **양쪽 분기를 한 hook 이 소유**한다. on → 폼 인터셉트(아래 본문),
#   off → "응답 대기" 음성(_ask_say). 종전엔 off 분기가 fpm-ask-say.sh 라는 별도 배선이라
#   같은 판정식이 두 파일에 복제돼 있었고, 그 복제가 갈라진 것이 Issue359 의 원인이었다.
#   합쳐 두면 갈라짐이 구조적으로 불가능하다(hook-rules 규칙5 — 판정은 단일 지점에서).
_ask_say() {
  # project-name.sh·hook-say.sh 의 프로젝트 판정은 둘 다 PWD 기준이다. stdin 으로 받은 cwd 가
  # 있으면 그쪽으로 맞춰 준다 — 이름과 카테고리 오버라이드가 같은 기준으로 해석되게.
  [ -n "$cwd" ] && [ -d "$cwd" ] && cd "$cwd" 2>/dev/null
  # 수면 모드·카테고리 off 게이트는 hook-say.sh 가 자체 처리한다.
  # prj3#Issue845 ③: 프로젝트명은 `{P}` 로 넘겨 hook-say 가 게이트 통과 뒤 1회 해소한다(무음 경로 jq·grep 0).
  "$_HOOKS_SELF/hook-say.sh" waiting_ask "{P}에서 응답 대기"
  exit 0
}

# prj3#Issue912: 폼 경로가 꺼진 채 채팅 UI 로 넘기면 안 되는 클라이언트 — Zed(ACP).
#   브리지(claude-agent-acp)는 AskUserQuestion 을 ACP form elicitation 으로 넘기는데 Zed 1.22.0 이 폼을
#   그리지 않아 «Awaiting Confirmation.» 만 남고 세션이 멈췄다(2026-10-04 실측). 사람이 볼 수 없는 질문이다.
#   클라이언트 판정은 호스트 판정기 단일 지점(lib/host-detect.sh — Issue289 의 Zed 마커를 이어받음, prj3#Issue1372_1)을 쓴다 — 외부 exec 0(Issue845 하한 가드).
#   hub on 분기(외부 브라우저 폼)는 Zed 에서도 보이므로 여기서 다루지 않는다.
_ask_zed_plain() {
  . "$_HOOKS_SELF/lib/host-detect.sh" 2>/dev/null || return 0
  host_is zed "$HOOK_SESSION_ID" || return 0
  printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"## Zed 세션 — AskUserQuestion 폼이 화면에 그려지지 않는다 (prj3#Issue912)\n\n이 세션의 클라이언트(Zed ACP)는 질문 폼을 렌더하지 않아 사용자가 볼 수도 답할 수도 없다. 도구로 다시 부르지 말고 같은 질문을 **채팅 본문에 평문으로** 쓰고 턴을 끝낸다.\n\n- 질문마다 번호(1. 2.)와 보기 번호(1) 2) 3))를 붙이고 권장 보기에 (권장) 표시\n- 끝 줄에 답 형식 예시: `1-1, 2-2` 또는 자유 서술\n- 답을 받기 전에는 그 결정에 걸린 작업을 진행하지 않는다"}}'
  exit 0
}

# prj3#Issue975: 판정 순서 — effective(walk-up) 먼저, 플래그는 조상까지 찾는다(hub_flag_find). 하위 폴더 cwd 에서
#   정확 해시 플래그가 없다는 이유만으로 통과하던 갈라짐 제거. off 면 md5 walk-up 없이 곧장 무음 경로.
# prj3#Issue1015 ③ — 플래그가 effective 보다 앞선다. 트리거(fpm-hub-trigger.sh)는 hub 가 off 인 턴마다 플래그를
#   지우므로, off + 플래그 = 이 턴의 명시 `..ask`(1회성 진입, Issue283) 뿐이다. 명시 요청은 그 턴의 effective off 를 이긴다.
#   종전엔 effective off 를 먼저 보고 빠져 hub off 폴더에서 `..ask` 가 구조적으로 불능이었다(Zed 는 평문 거부까지).
FLAG_MODE=$(hub_flag_find "$cwd")
if [ ! -f "$FLAG_MODE" ]; then
  _ask_zed_plain
  _ask_say
fi

# prj3#Issue1004 ② — 이 세션에서 폼 회수가 한 번 시간 초과(124)했으면 사람이 폼을 보고 있지 않다는 뜻이다.
#   같은 세션의 다음 AskUserQuestion 은 가로채지 않고 통과시켜 네이티브 질문으로 간다(재질문이 또 20분 막히던 실발생).
#   표지는 폴링 명령(아래 §4)이 124 일 때 남긴다 — 파일명은 세션 ID(영숫자·_- 외는 _ 로).
ASK_TIMEOUT_MARK="${HUB_ASK_TIMEOUT_DIR:-$HOME/.claude/.hub-ask-timeout}/${HOOK_SESSION_ID//[^A-Za-z0-9_-]/_}"
[ -n "${HOOK_SESSION_ID:-}" ] && [ -e "$ASK_TIMEOUT_MARK" ] && exit 0

# prj3#Issue545 — 번들(플러그인) 설치본은 ~/.claude/hooks/lib 가 없다. 자기 옆의 lib/ 로 폴백한다
# prj3#Issue1205 ② — 우선순위는 자기 위치(`_HOOKS_SELF`)다. HOME 쪽을 먼저 보면 두 설치가 공존하는 머신에서 다른 버전의 lib 를 source 한다
FPM_LIB_DIR="$_HOOKS_SELF/lib"
[ -d "$FPM_LIB_DIR" ] || FPM_LIB_DIR="$HOME/.claude/hooks/lib"
. "$FPM_LIB_DIR/ask-common.sh"   # Issue424_2: 공용 컨텍스트 5블록 (SID·이름/색·OUT_DIR·서버·브라우저)

# Issue360_4: 위 hook_input_parse 가 이미 뽑아 둔 값을 재사용(python3 재기동 제거).
session_id="$HOOK_SESSION_ID"

ask_ctx_sid "$session_id" "$cwd"

# Issue157: 이름·색 산출 — ask-common.sh (구판 .vscode walk-up. hub-trigger 와의 divergence 는 lib 헤더 참조)
ask_ctx_project_meta "$cwd"

# OUT_DIR (Issue289) — ask-common.sh (활성 htm/ → z_htm/ → 신규 → /tmp)
ask_ctx_out_dir "$cwd"

# 질문 JSON 추출
questions_json=$(printf '%s' "$input" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    qs = d.get('tool_input', {}).get('questions', [])
    print(json.dumps(qs, ensure_ascii=False))
except Exception:
    print('[]')
" 2>/dev/null)

if [ "$questions_json" = "[]" ] || [ -z "$questions_json" ]; then
  exit 0
fi

# Issue45: ___pm htm-server 가용성 판정 — ask-common.sh (실패 시 아래 fail-loud)
ask_ctx_server "$cwd"

# Issue45: 서버 실패 시 fail-loud — paste-back fallback 없음
if [ -z "$SERVER_TOKEN" ] || [ -z "$CWD_HASH" ] || [ -z "$INBOX_DIR" ]; then
  # Issue424_2: 구분자 인용 + env 주입 — 미인용 heredoc 은 백틱이 명령 치환으로 실행되는
  #   취약 패턴이다(marker-detect 에서 실발생 — 이스케이프 누락 시 안내 명령어가 증발).
  #   여기는 이스케이프로 버티고 있었지만 같은 병의 예방 차원에서 패턴 자체를 없앤다.
  HEALTH="$health" python3 <<'PYEOF'
import json, os
health = os.environ.get('HEALTH', '')
reason = (
    "## hub Mode 활성이나 ___pm htm-server 미가용\n\n"
    f"healthz={'200' if health == '200' else health} / register 실패. "
    "Mode A paste-back fallback 은 Issue45(2026-05-19) 에서 제거됨. "
    "form 자동 회수 단일 경로만 지원.\n\n"
    "### 조치 (사용자 선택)\n"
    "1. **서버 시작 후 재시도**: `/fpm-board-server start` 실행 → 본 질문 재호출\n"
    "2. **hub 모드 해제**: `..hub stop` 입력 → AskUserQuestion 채팅 UI 로 정상 복귀\n\n"
    "### 채팅 응답 의무\n"
    "Claude 는 본 deny 를 받으면 사용자에게 위 두 옵션을 명확히 제시하고 입력 대기. "
    "임의로 작업 계속 시도 금지."
)
print(json.dumps({"hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": reason
}}, ensure_ascii=False))
PYEOF
  exit 0
fi

# Issue130/173: 브라우저 open 커맨드 — ask-common.sh
ask_ctx_browser

# Issue172: b모드 폼도 hub 서버 경유(:9876)로 open — file:// 직접 open 폐기.
#   원인(이미지1): file:// 은 register-doc 미경유 → 원격/타기기 단절 + /tmp 경로.
#   폼 Write 시 fpm-hub-doc-register(Issue80) 가 mode b 도 자동 register-doc → /htm-doc?path= 즉시 유효.
#   → 폼을 :9876 /htm-doc URL 로 open (아래 hub_doc_url).
# Issue153/171 정합: 렌더(..show·..ask)는 항상 새 탭 — reuse helper 미사용(렌더 plain open/open -g).
#   browser_tab_reuse 는 hub-link target 분기에만 사용 (true→fpm-hub 명명탭 재사용 / false→_blank 새 탭).
#   (구 Issue172 reuse helper 경로 제거: /hub + 모든 htm-doc 폼을 한 탭에 collapse 했음 — hub-trigger Issue153 와 동일 폐기.)
_reuse=$(grep -E '^[[:space:]]*browser_tab_reuse:' "$HUB_SETTING_FILE" 2>/dev/null | head -1 | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//')
if [ "$_reuse" = "true" ]; then HUB_LINK_TARGET="fpm-hub"; else HUB_LINK_TARGET="_blank"; fi
# render URL host = advertise_host ?? bind_host(≠0.0.0.0) ?? 127.0.0.1 (hub-trigger 와 동일 산출)
_adv=$(grep -E '^[[:space:]]*advertise_host:' "$HUB_SETTING_FILE" 2>/dev/null | head -1 | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//; s/^"//; s/"$//')
_bind=$(grep -E '^[[:space:]]*bind_host:' "$HUB_SETTING_FILE" 2>/dev/null | head -1 | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//; s/^"//; s/"$//')
if [ -n "$_adv" ]; then RENDER_HOST="$_adv"
elif [ -n "$_bind" ] && [ "$_bind" != "0.0.0.0" ]; then RENDER_HOST="$_bind"
else RENDER_HOST="127.0.0.1"; fi

# Issue180: render_target 인지 — 폼(b모드)도 본문(fpm-hub-trigger.sh a모드)과 동일 표면 사용.
#   과거엔 폼이 render_target 무관 항상 외부 `open` 지시 → 본문(Simple Browser 패널)과 표면 불일치(이중 지시).
# prj3#Issue269: 값 매핑을 prj1#Issue295(축 분리) 기준으로 갱신.
#   Issue295 이전엔 `hub` 자체가 "외부 open 금지 + Simple Browser" 를 뜻해 hub→패널이 옳았으나,
#   이후 `render_target` 은 URL 형식 × 표면 2축으로 분리됨 → 패널 표면은 `vscode` 값이 전담.
#   vscode → POST /open-simple-browser (VSCode 패널, 외부 open 금지) / hub|local-open|both → 외부 open.
#   a모드(fpm-hub-trigger.sh)는 이미 RENDER_TARGET_CFG = vscode 로 판정 중 — 본 갱신으로 a/b 표면 재일치.
RENDER_TARGET=$(grep -E '^[[:space:]]*render_target:' "$HUB_SETTING_FILE" 2>/dev/null | head -1 | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//; s/^"//; s/"$//')
[ -z "$RENDER_TARGET" ] && RENDER_TARGET="local-open"

QUESTIONS_JSON="$questions_json" \
  OUT_DIR="$OUT_DIR" \
  SID="$SID" \
  FULL_SESSION_ID="$session_id" \
  HTM_OPEN_CMD="$HTM_OPEN_CMD" \
  PROJECT_NAME="$PROJECT_NAME" \
  PROJECT_COLOR="$PROJECT_COLOR" \
  SERVER_PORT="$SERVER_PORT" \
  SERVER_TOKEN="$SERVER_TOKEN" \
  CWD_HASH="$CWD_HASH" \
  INBOX_DIR="$INBOX_DIR" \
  PROJECT_CWD="$cwd" \
  FPM_FORM_TEMPLATE="$_HOOKS_SELF/fpm-ask-form-template.js" \
  RENDER_HOST="$RENDER_HOST" \
  RENDER_TARGET="$RENDER_TARGET" \
  HUB_LINK_TARGET="$HUB_LINK_TARGET" \
  ASK_TIMEOUT_MARK="$ASK_TIMEOUT_MARK" \
  python3 <<'PYEOF'
import json, os, urllib.parse, shlex

questions_json = os.environ.get('QUESTIONS_JSON', '[]')
_tmp_ns = os.path.join(os.environ.get('FPM_TMP_ROOT') or ('/tmp' if os.name == 'posix' else __import__('tempfile').gettempdir()), '___pm')  # prj3#Issue499 — /tmp 리터럴은 Windows 에서 셸과 갈라진다(W3)
out_dir = os.environ.get('OUT_DIR', _tmp_ns)
sid = os.environ.get('SID', '')
# prj3#Issue1409: SID 는 inbox 폴더 축이라 32자로 잘린다(36자 UUID 와 불일치) — hub 모달의 «질문한 세션» 표기·세션 열기는
#   잘리지 않은 세션 id 로 한다(prj1#Issue782). 형식 밖이면 싣지 않는다(서버가 400 으로 등록을 거부하므로)
full_session_id = os.environ.get('FULL_SESSION_ID', '')
if not __import__('re').fullmatch(r'[A-Za-z0-9_-]{1,128}', full_session_id):
    full_session_id = ''
project_name = os.environ.get('PROJECT_NAME', 'unknown')
project_color = os.environ.get('PROJECT_COLOR', 'hsl(220,30%,90%)')
server_port = os.environ.get('SERVER_PORT', '9876')
server_token = os.environ.get('SERVER_TOKEN', '')
cwd_hash = os.environ.get('CWD_HASH', '')
inbox_dir = os.environ.get('INBOX_DIR', '')
ask_timeout_mark = os.environ.get('ASK_TIMEOUT_MARK', '')   # prj3#Issue1004 ②
cwd = os.environ.get('PROJECT_CWD', '')
open_cmd = os.environ.get('HTM_OPEN_CMD', 'open -g -a Firefox')
cwd_q = urllib.parse.quote(cwd) if cwd else ''
# Issue157: 헤더 버튼(open-project/open-session)용 프로젝트 루트 — cwd 가 _doc_work/* 하위면 보정
project_root = cwd.split('/_doc_work/')[0] if cwd and '/_doc_work/' in cwd else cwd

ask_path = f"{out_dir}/hub_htm_<YYYYMMDD_HHMMSS>_b_<주제>.htm"  # 날짜시간=`date +%Y%m%d_%H%M%S`, 주제=질문 핵심 10자 내외 kebab, mode b=ask 폼
path_note = (f"프로젝트 로컬 (_doc_work/{out_dir.split('_doc_work/')[-1]}/)" if '_doc_work/' in out_dir else f"프로젝트 로컬 ({out_dir})") if not out_dir.startswith(_tmp_ns) else f"{_tmp_ns} fallback → 프로젝트: {project_name} · 생성: cd {cwd} && mkdir -p _doc_work/htm"  # Issue276
# Issue172: 폼 open URL = hub 서버 /htm-doc?path=<절대경로> (:9876 register-doc 경유). file:// 폐기.
render_host = os.environ.get('RENDER_HOST', '127.0.0.1')
hub_doc_url = f"http://{render_host}:{server_port}/htm-doc?path=<절대경로>"
# Issue180: 폼 표면 지시를 render_target 에 맞춰 본문(fpm-hub-trigger.sh)과 통일 (이중 지시 제거).
# prj3#Issue269: 판정값 hub → vscode (prj1#Issue295 축 분리 반영 — 패널 표면은 vscode 전담).
#   vscode → POST /open-simple-browser (VSCode 패널, 외부 open 금지) / hub|local-open|both → 외부 open 유지.
render_target = os.environ.get('RENDER_TARGET', 'local-open')
if render_target == 'vscode':
    open_step_2 = (
        "**2. 저장 + VSCode Simple Browser 표시 (render_target: vscode, Issue170/180/269)** — `file://`·외부 브라우저 open **금지**:\n"
        "   - 먼저 `Write` 로 폼 저장 → `fpm-hub-doc-register` PostToolUse hook 이 자동 `register-doc` (mode b 포함, Issue80) → `/htm-doc?path=` 즉시 유효.\n"
        "   - 그 다음 아래 1줄 실행 (`<절대경로>`=저장한 폼 .htm). 본문 렌더와 동일 단일 표면(VSCode 패널)로 통일 — 외부 브라우저 open 금지 (Issue180 이중 표면 제거):\n"
        "   ```bash\n"
        f"  # path: {ask_path} ({path_note})\n"
        f"   curl -s -X POST http://{render_host}:{server_port}/open-simple-browser -H 'Content-Type: application/json' -d '{{\"path\":\"<절대경로>\"}}'\n"
        "   ```\n"
        f"   - 채팅에 fallback raw URL 병행 명시: `{hub_doc_url}`. ⚠️ `open` 실행 금지 (외부 브라우저 표면 이중 방지).\n\n"
    )
else:
    open_step_2 = (
        "**2. 저장 + hub 서버 경유 open (Issue172 — file:// 폐기 / Issue153 — 렌더 새 탭)**:\n"
        "   - 먼저 `Write` 로 폼 저장 → `fpm-hub-doc-register` PostToolUse hook 이 자동 `register-doc` (mode b 포함, Issue80) → `/htm-doc?path=` 즉시 유효.\n"
        "   - 그 다음 **hub URL** 로 open (file:// 금지 — :9876 register-doc 경유로 원격/타기기 표시 가능). 렌더 폼은 매번 새 탭(Issue153 — 하나씩 닫으며 검토). `/hub` 모니터링만 헤더 hub-link 명명탭(fpm-hub) 재사용:\n"
        "   ```bash\n"
        f"  # path: {ask_path} ({path_note})\n"
        f"   {open_cmd} \"{hub_doc_url}\"\n"
        "   ```\n"
        f"   - `<절대경로>` 를 실제 저장 경로로 치환. 최종 open 대상은 `{hub_doc_url}` (file:// 아님).\n\n"
    )
# Issue153/171: hub-link target — browser_tab_reuse=true → fpm-hub 명명탭 재사용 / false → _blank
hub_link_target = os.environ.get('HUB_LINK_TARGET', '_blank')
# Issue208: same-origin 상대경로 — 외부 기기(tailnet)에서 폼 열어도 POST 가 페이지 host 로 회귀.
# file:// 직접 열람만 폼 JS 의 AB(={LOOPBACK_BASE}) fallback 사용.
answer_url = f"/answer?cwd={cwd_q}&token={server_token}&sid={sid}"
loopback_base = f"http://127.0.0.1:{server_port}"

# Issue90 — inbox 세션 격리. 같은 cwd 두 세션이 같은 inbox 를 공유해 poll 이 다른 세션
# 폼 응답을 회수하던 결함의 수정. 2중 방어:
#   1) sid 서브폴더: /answer URL 에 &sid 전달 → 서버가 inbox/{cwd_hash}/{sid}/ 에 write
#      (서버 갱신 후 기계적 격리). poll 이 자기 sid 서브폴더를 우선 탐색.
#   2) 첫 질문 시그니처(HTM_Q1) grep: 서버 미갱신(flat write) 또는 sid 비고유(session_id
#      부재 → cwd-md5 fallback) 시의 가드. JSON 이스케이프 문자(" \) 전까지 첫 줄 사용.
def _q1_sig(qtext):
    s = (qtext or '').split('\n')[0]
    for ch in ('"', '\\'):
        s = s.split(ch)[0]
    return s.strip()
try:
    _qs0 = json.loads(questions_json)
    q1_sig = _q1_sig(_qs0[0].get('question', '')) if _qs0 else ''
except Exception:
    q1_sig = ''
q1_quoted = shlex.quote(q1_sig) if q1_sig else "''"
sid_quoted = shlex.quote(sid) if sid else "''"

# Issue68: 폼 JS 템플릿 SSOT — hooks/fpm-ask-form-template.js 단일 출처에서 읽어 placeholder 치환
# Issue132: {OPEN_PROJECT_URL} + {PROJECT_CWD_JSON} 치환 (전송 후 해당 세션으로 버튼)
open_project_url = f"http://127.0.0.1:{server_port}/open-project"
form_js = (open(os.environ['FPM_FORM_TEMPLATE'], encoding='utf-8').read()
           .replace('{ANSWER_URL}', answer_url)
           .replace('{LOOPBACK_BASE}', loopback_base)
           .replace('{OPEN_PROJECT_URL}', open_project_url)
           .replace('{PROJECT_CWD_JSON}', json.dumps(cwd)))

# Issue143: 짝 a모드(..show 렌더) 페이지 탐색 → b 폼에 iframe+링크 임베드.
# a(Claude Write, cwd htm 폴더)와 b(hook, OUT_DIR fallback /tmp)가 서로 다른 폴더일 수 있어
# 후보 폴더(OUT_DIR + cwd 활성 htm/ + tmp 네임스페이스) 합집합에서 mtime 최신 1개를 페어로 본다.
# Issue289 는 아카이브(z_done/htm·legacy z_htm)까지 후보에 넣었으나 2026-08-09 되돌린다 —
#   "직전 ..show" 라는 의미상 아카이브는 페어가 아니고, 일괄 이동으로 mtime 이 동률이라
#   max() 결과가 비결정적이었다. 실발생: ___common 폼이 6/26 화석(z_done, 게다가 clear
#   tombstone)을 집어 iframe 이 영구 403 dead link. 아카이브 문서의 링크 유지는 서버
#   self-heal 소관이지 페어 선택 소관이 아니다.
# 같은 사고의 결함 3종을 함께 막는다:
#   1) 확장자 — a모드 산출이 md-first(Issue353_1)로 바뀐 뒤에도 glob 이 .htm 만 봐서 활성
#      페어를 영구히 못 찾고 매번 아카이브로 폴백했다 → .md/.html 포함, 링크는 확장자별 셸.
#   2) 나이 가드 — mtime 이 PAIR_MAX_AGE(기본 3600s) 이내인 것만 "직전"으로 인정.
#   3) 접근성 검증 — 고른 파일이 htm-registry 미등록이거나 htm-cleared tombstone 이면 뺀다.
#      서버는 화이트리스트 모델이라 링크해봐야 403 이다. registry 파일을 못 읽으면 검증 skip(fail-soft).
import glob as _glob, re as _re, json as _json, time as _time
_cand_dirs = []
for _d in [out_dir] + ([os.path.join(cwd, '_doc_work', 'htm')] if cwd else []) + [_tmp_ns]:
    if _d and os.path.isdir(_d) and _d not in _cand_dirs:
        _cand_dirs.append(_d)
try:
    _pair_max_age = float(os.environ.get('PAIR_MAX_AGE', '3600'))
except ValueError:
    _pair_max_age = 3600.0
_now = _time.time()
_a_files = []
for _d in _cand_dirs:
    for _ext in ('htm', 'html', 'md'):
        _a_files += [f for f in _glob.glob(os.path.join(_d, f'hub_htm_*_a_*.{_ext}'))
                     if os.path.isfile(f) and (_now - os.path.getmtime(f)) <= _pair_max_age]
_reg_dir = os.path.expanduser('~/_git/___pm/data/hub')
def _hub_paths(_name, _key):
    """registry/tombstone json → realpath set. 읽기 실패 시 None(=검증 불가)."""
    try:
        with open(os.path.join(_reg_dir, _name), encoding='utf-8') as _fh:
            _rows = _json.load(_fh)
    except Exception:
        return None
    if _key:
        return {os.path.realpath(r.get(_key) or '')
                for r in _rows if isinstance(r, dict) and r.get(_key)}
    return {os.path.realpath(p) for p in _rows if isinstance(p, str)}
_reg_paths = _hub_paths('htm-registry.json', 'path')
_cleared_paths = _hub_paths('htm-cleared.json', None) or set()
def _servable(_f):
    _rp = os.path.realpath(_f)
    if _rp in _cleared_paths:
        return False              # 사용자가 clear → 서버가 self-heal 도 거부(403)
    return True if _reg_paths is None else _rp in _reg_paths
_a_files = [f for f in _a_files if _servable(f)]
a_pair = max(_a_files, key=lambda f: os.path.getmtime(f)) if _a_files else ''
if a_pair:
    _is_md = a_pair.endswith('.md')
    a_title = os.path.basename(a_pair)
    try:
        with open(a_pair, encoding='utf-8') as _fh:
            _head = _fh.read(4000)
        if _is_md:   # md-first 산출엔 <title> 이 없다 — frontmatter title/name → 첫 H1 순
            _m = (_re.search(r'^title:\s*(.+)$', _head, _re.M)
                  or _re.search(r'^name:\s*(.+)$', _head, _re.M)
                  or _re.search(r'^#\s+(.+)$', _head, _re.M))
            _cap = _m.group(1).strip().strip('"\'') if _m else ''
        else:
            _m = _re.search(r'<title>(.*?)</title>', _head, _re.S)
            _cap = _m.group(1).strip() if _m else ''
        if _cap:
            a_title = _cap
            for _pre in (f'{project_name} — ', f'{project_name} - '):
                if a_title.startswith(_pre):
                    a_title = a_title[len(_pre):]
    except Exception:
        pass
    _shell = 'md-doc' if _is_md else 'htm-doc'
    _origin = f'http://{render_host}:{server_port}'
    # 서버가 `/ask-register` 응답 URL 을 만들 때와 같은 규약으로 quote — 공백·한글 경로 대응
    _p = _origin + f'/{_shell}?path=' + urllib.parse.quote(a_pair)
    # Issue492 (2026-09-01): 짝 a 가 있으면 **b(폼) 문서를 만들지 않는다** — 폼 조각을 서버에
    #   등록(`POST /ask-register`)해 a 문서를 열면 서버가 모달로 얹는다(짝 이슈 prj1#Issue452).
    #   종전 Issue143 은 b 를 주 페이지로 띄우고 a 를 55vh iframe 에 가뒀다 — 주종을 뒤집는다.
    #   b 경로는 폐지하지 않는다: 짝 a 없는 ask 턴(아래 else)과 등록 실패 폴백이 그대로 쓴다.
    # ⚠️ render_target: vscode 는 모달을 실을 수 없다 — `POST /open-simple-browser` 는 `path`
    #   만 받아 doc URL 을 서버가 재조립하므로 `?ask=` 가 버려지고, 확장자 게이트도 .htm/.html
    #   만 통과시켜 md 짝은 403 이다(prj1 server.py `_handle_open_simple_browser` 실측).
    #   외부 `open` 으로 우회하면 Issue180 이 없앤 이중 표면이 되살아난다 → 그 표면에서는
    #   b 문서 경로를 유지하고 사유를 남긴다(조용한 실패 금지). 엔드포인트 확장은 prj1 소관.
    try:
        _qt = _json.loads(questions_json)
        ask_title = (_qt[0].get('question') or '').strip().split('\n')[0][:80] if _qt else ''
    except Exception:
        ask_title = ''
    ask_title = ask_title or '질문에 답하기'

# 지시문 분기 3갈래 (위 블록이 _origin·_p·_is_md·ask_title 을 채워 둔다)
if a_pair:
    _frag = os.path.join(_tmp_ns, f"ask-frag-{sid or 'nosid'}.html")
    def _jl(v):   # 지시문에 그대로 실리는 python 리터럴 — 한글이 \uXXXX 로 뭉개지지 않게
        return _json.dumps(v, ensure_ascii=False)
    _dp, _sidj, _cwdj, _fsidj = _jl(a_pair), _jl(sid), _jl(cwd), _jl(full_session_id)
    _ttlj, _regj, _orgj = _jl(ask_title), _jl(_origin + '/ask-register'), _jl(_origin)
    _reg_py = (
        "mkdir -p " + _tmp_ns + "\n"
        "ASK_FRAG=" + _frag + " python3 - <<'PY'\n"
        "import json, os, sys, urllib.request\n"
        "frag = open(os.environ['ASK_FRAG'], encoding='utf-8').read()\n"
        "body = json.dumps({'doc_path': " + _dp + ", 'form_html': frag,\n"
        "                   'sid': " + _sidj + ", 'session_id': " + _fsidj + ", 'cwd': " + _cwdj + ",\n"
        "                   'title': " + _ttlj + "}).encode('utf-8')\n"
        "req = urllib.request.Request(" + _regj + ", data=body, method='POST',\n"
        "                             headers={'Content-Type': 'application/json'})\n"
        "try:\n"
        "    with urllib.request.urlopen(req, timeout=5) as r:\n"
        "        j = json.load(r)\n"
        "except Exception as e:\n"
        "    print('ASK_REGISTER_FAIL ' + repr(e)); sys.exit(1)\n"
        "print('ASK_ID ' + j['id'])\n"
        "# prj3#Issue1255: delivered 가 정확히 True 면 /hub 대시보드가 중앙 모달로 받았다 → ASK_URL 을 내지 않는다(새 탭 금지).\n"
        "# False·키 없음(ask_inpage_modal off 또는 구 서버)은 종전대로 ASK_URL 을 낸다.\n"
        "if j.get('delivered') is True:\n"
        "    print('ASK_DELIVERED true')\n"
        "else:\n"
        "    print('ASK_URL ' + " + _orgj + " + j['url'])\n"
        "PY"
    )
    _log_cmd = (
        "mkdir -p ~/.claude/_doc_work/z_log && printf '%s ask-register 실패 → b 문서 폴백 doc=%s\\n' "
        "\"$(date '+%Y-%m-%d %H:%M:%S')\" " + shlex.quote(a_pair)
        + " >> ~/.claude/_doc_work/z_log/ask-intercept.log"
    )
    show_embed_section = (
        "\n### 🔗 짝 a(..show) 문서 위 모달 — b 폼 문서를 만들지 않는다 (Issue492)\n"
        f"직전 ..show 렌더 **{a_title}** (`{os.path.basename(a_pair)}`) 가 짝으로 잡혔다. "
        "맥락이 주(主), 질문이 종(從)이다 — 폼 본문을 hub 서버에 등록하고 **a 문서를** 열면 "
        "서버가 그 위에 모달로 얹는다(prj1#Issue452).\n"
        "**아래 §2(저장·open)를 건너뛰고 M1~M3 을 대신 수행**한다. §1(카드 마크업)·§3(채팅 안내)·"
        "§4(polling)·§5(흐름 재개)는 그대로다. CANONICAL 헤더 블록은 **폴백 경로 전용**.\n\n"
        "**M1. 폼 *조각* 생성** — §1 의 카드·버튼·`<div id=\"status\">`·`<script>`(폼 JS)를 쓰되 **조각**으로:\n"
        "   - `<html>`/`<head>`/`<body>` 셸과 CANONICAL `<header>` 블록 **생략** — 모달 제목·닫기는 서버가 그린다\n"
        "   - ⚠️ 인라인 이벤트 핸들러(`onclick=`) **금지** — md 셸 CSP 는 nonce 전용이라 즉시 죽는다. "
        "`<button onclick=\"window.close()\">닫기 ✕</button>` 는 넣지 않는다\n"
        "   - `submit-close-btn`·`submit-session-btn` **넣지 않는다** — `window.close()` 가 **맥락 문서 탭**을 "
        "닫으려 든다. 주 액션 `submit-btn` 하나만 둔다(폼 JS 는 두 버튼에 null-safe)\n"
        "   - `<script>` 는 **속성 없는** 태그로 (serve 시 nonce 부여 대상)\n"
        f"   - `Write` 로 `{_frag}` 에 저장 — `_doc_work/htm/` 밖이라 registry 에 등록되지 않는 전송용 임시 조각\n\n"
        "**M2. 등록** (`POST /ask-register`. doc_path·sid·cwd·title 은 이미 채워져 있으니 그대로 실행):\n"
        "```bash\n" + _reg_py + "\n```\n"
        "   - 성공 → `ASK_ID <id>` + (`ASK_URL <열 주소>` **또는** `ASK_DELIVERED true`) 출력 / 실패 → `ASK_REGISTER_FAIL …` + exit 1\n"
        "   - `ASK_DELIVERED true` = 떠 있는 `/hub` 대시보드가 질문을 중앙 모달로 받았다(prj3#Issue1255) — **M3 를 건너뛴다**. "
        "새 탭·`/open-simple-browser` 모두 열지 않는다(열면 모달과 이중 표면). 채팅에 1줄만 고지: '질문을 /hub 대시보드 모달로 보냈습니다'. "
        "§3 채팅 안내의 4번 `저장 경로` 는 생략하고 곧바로 §4(polling)·§5 로 간다 — `/answer` 회수는 그대로\n\n"
        "**M3. a 문서 open** — **`ASK_URL` 이 출력됐을 때만**(`ASK_DELIVERED` 면 건너뜀). §2 와 **같은 표면**, URL 만 바뀐다(Issue180 이중 표면 금지 / Issue153 새 탭):\n"
        # prj3#Issue500: vscode 표면은 /open-simple-browser 가 ask 필드를 받는다(prj1 개정) —
        #   외부 open 우회(이중 표면) 없이 같은 패널에 모달이 얹힌다.
        + ("```bash\n"
           f"curl -s -X POST http://{render_host}:{server_port}/open-simple-browser "
           "-H 'Content-Type: application/json' "
           "-d '{\"path\":\"" + a_pair + "\",\"ask\":\"<M2 가 출력한 ASK_ID 값>\"}'\n```\n"
           if render_target == 'vscode' else
           "```bash\n" + f'{open_cmd} "<M2 가 출력한 ASK_URL 값>"' + "\n```\n")
        # prj3#Issue975: 위 ternary 괄호 뒤 `+` 누락 — 괄호식에 문자열 리터럴이 바로 붙어 SyntaxError.
        #   prj3#Issue500(2026-09-01)부터 폼 생성 python 이 통째로 죽어 hook 이 무출력 통과 → 네이티브 다이얼로그.
        + "   - §3 채팅 안내의 4번 `저장 경로` 는 b 파일이 없으므로 **이 URL** 로 대체한다\n\n"
        "**M-fallback. 서버 미기동·`/ask-register` 실패 시** (조용한 실패 금지 — 셋 다 수행):\n"
        "   1. 아래 §1·§2 의 **b 폼 문서 경로를 그대로 수행**(종전 동작). 맥락 문서는 링크로 병기: "
        f"`{_p}`\n"
        "   2. 채팅에 1줄 고지: '`/ask-register` 실패 → 폼 문서 경로로 폴백'\n"
        "   3. 로그 1줄 남김:\n"
        "   ```bash\n   " + _log_cmd + "\n   ```\n"
    )
else:
    show_embed_section = (
        "\n### 🔗 짝 a(..show) 페이지 없음 — b 폼 문서 경로 (Issue492)\n"
        "직전 ..show(a모드) 페이지 없음 → 모달로 얹을 맥락 문서가 없다. 아래 §1~§5 를 그대로 수행(종전 동작).\n"
    )

# Issue132/157: CANONICAL 헤더 블록 — a(..show)/b(ask)/c(board) 통일. verbatim 복붙.
#   헤더 밖 비클릭 `<div>📁 name</div>` 금지(Issue88/157, "클릭 안되는 문자" 재발 원인).
#   색 = peacock 실색(Issue58/157), 글자 #1a1a1a. 세션=🖥, Hub=🎯 단독.
project_header_guide = (
    "### ⚠️ CANONICAL 헤더 블록 (Issue132/157) — verbatim 복붙. 즉흥 재작성·헤더 밖 div 금지\n"
    "폼 `<body>` 최상단에 아래 `<header>` 그대로 삽입 (`{질문제목}` 만 치환). "
    "배지·세션·Hub·닫기 4개 모두 `<header>` 안 동일 행 — 헤더 밖 비클릭 `<div>` 절대 금지(Issue88/157):\n"
    "```html\n"
    "<header>\n"
    "  <h1>{질문제목}</h1>\n"
    "  <nav class=\"header-actions\">\n"
    "    <a class=\"proj-badge\" href=\"#\" title=\"클릭 → VSCode 로 __PNAME__ 열기\"\n"
    "       onclick=\"event.preventDefault();fetch('http://127.0.0.1:__SPORT__/open-project',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cwd:'__ROOT__'})}).then(function(r){return r.json();}).then(function(j){if(j&&j.error)alert('VSCode 열기 실패: '+j.error);}).catch(function(){alert('hub 서버 미응답 — VSCode 열기 실패');});\">📁 __PNAME__</a>\n"
    "    <a class=\"sess-link\" href=\"#\" title=\"클릭 → 이 문서를 만든 세션 탭으로 포커스\"\n"
    "       onclick=\"event.preventDefault();fetch('http://127.0.0.1:__SPORT__/open-session',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cwd:'__ROOT__',sid:'__SID__'})}).then(function(r){return r.json();}).then(function(j){if(j&&j.error)alert('세션 열기 실패: '+j.error);}).catch(function(){alert('hub 서버 미응답 — 세션 열기 실패');});\">🆚 세션</a>\n"
    "    <a class=\"hub-link\" href=\"http://127.0.0.1:__SPORT__/hub\" onclick=\"if(location.protocol!=='file:'){event.preventDefault();window.open('/hub','_blank');}\" target=\"__HUBTARGET__\" title=\"통합 모니터링 Hub\"><img src=\"http://127.0.0.1:__SPORT__/fpm-icon.png\" alt=\"Hub\" style=\"height:1.2em;vertical-align:-0.25em;\"></a>\n"
    "    <button type=\"button\" onclick=\"window.close()\">닫기 ✕</button>\n"
    "  </nav>\n"
    "</header>\n"
    "```\n"
    "```css\n"
    "header { position: sticky; top: 0; z-index: 100; display: flex; align-items: center;\n"
    "  justify-content: space-between; gap: 1rem; flex-wrap: wrap; padding: 0.9rem 1.4rem;\n"
    "  background: __PCOLOR__; color: #1a1a1a; }\n"
    "header h1 { margin: 0; font-size: 1.15rem; flex: 1 1 auto; min-width: 0; text-align: center; }\n"
    "header .header-actions { display: flex; align-items: center; gap: 0.5rem; flex: 0 0 auto; }\n"
    "header .proj-badge, header .sess-link, header .hub-link, header button { color: #1a1a1a; text-decoration: none;\n"
    "  cursor: pointer; white-space: nowrap; background: rgba(0,0,0,0.08);\n"
    "  border: 1px solid rgba(0,0,0,0.15); padding: 0.2rem 0.6rem; border-radius: 6px; font-size: 0.85rem; }\n"
    "header .proj-badge:hover, header .sess-link:hover, header .hub-link:hover, header button:hover {\n"
    "  background: rgba(0,0,0,0.16); text-decoration: underline; }\n"
    "```\n"
    "- `<title>` 도 `\"__PNAME__ — <질문제목>\"` 형식으로 prefix. 색=peacock 실색(Issue58/157), 글자 #1a1a1a — 흰 글자(#fff) 금지(파스텔 배경 위 invisible).\n"
    "- 불변식: 배지 정적 `<span>` 금지(Issue103) → 순서 `📁`→`🖥`→`🎯`→`닫기 ✕` → 넷 모두 헤더 안 동일 행 → flex+space-between+wrap.\n"
).replace("__PNAME__", project_name).replace("__PCOLOR__", project_color).replace("__ROOT__", project_root).replace("__SID__", sid).replace("__SPORT__", server_port).replace("__HUBTARGET__", hub_link_target)

reason = (
    "## AskUserQuestion 가로채기 — HTML form 자동 회수 (Issue45 단일 경로)\n\n"
    "`.hub-active/<hash>` 플래그 활성(effective=on) + ___pm htm-server 가용. "
    "AskUserQuestion 도구 호출 차단됨. 사용자가 채팅이 아닌 Firefox HTML 폼으로 답변하도록 다음 절차를 따르세요.\n\n"
    "### 질문 데이터 (인라인 JSON)\n```json\n" + questions_json + "\n```\n\n"
    + project_header_guide
    + show_embed_section
    + f"\n### form 자동 회수 (___pm htm-server port {server_port}, cwd_hash `{cwd_hash}`)\n\n"
    "폼 \"전송\" 클릭 → 서버 inbox 로 직접 POST → Claude bash polling 회수. 사용자 paste 액션 불필요.\n\n"
    "**1. HTML form 생성** (:9876 hub URL 로 띄움 — Issue172):\n"
    "   - 각 question 을 `<fieldset class=\"q-card\" data-question=\"...\">` 카드로 표시\n"
    "   - `multiSelect: false` → radio, `multiSelect: true` → checkbox\n"
    "   - **보기 `preview` (prj3#Issue975)**: `multiSelect: false` 질문의 보기 중 하나라도 `preview` 가 있으면 그 카드를 "
    "`<div class=\"q-preview-grid\">` 안에 «보기 목록 | `<pre class=\"q-preview\">`» 2단 grid 로 만든다"
    "(`display:grid;grid-template-columns:1fr 1fr;gap:.8em` · `@media (max-width:640px)` 에서 1단). "
    "각 보기 `<input>` 에 `data-preview=\"<preview 텍스트(HTML 이스케이프)>\"` 를 둔다 — 템플릿 JS 가 focus·change·mouseenter 로 패널을 갱신하고 "
    "초기값은 첫 보기다. `multiSelect: true` 질문과 `preview` 없는 질문은 종전 렌더 그대로(회수 계약 `collectAnswers` 불변)\n"
    "   - '기타 (직접 입력)' `<input type=\"text\" class=\"q-other\">` 추가\n"
    "   - **자유 텍스트 보조 입력 (Issue43)**: 옵션 외 자유 응답 필요 시 동일 카드에 `<textarea class=\"q-textarea\" placeholder=\"...\">` 추가 — collectAnswers 가 textarea 값을 answers 에 합산\n"
    "   - **`<button id=\"submit-btn\">전송</button>`** (주 액션)\n"
    "   - **`<button id=\"submit-close-btn\">전송 후 닫기</button>`** (Issue57 — POST 성공 시 자동 `window.close()`)\n"
    "   - **`<button id=\"submit-session-btn\">전송 후 해당 세션으로</button>`** (Issue132 — POST 성공 시 `/open-project` 로 VSCode 세션 포커스 후 `window.close()`)\n"
    "   - `<button onclick=\"window.close()\">닫기 ✕</button>`\n"
    "   - `<div id=\"status\">` (전송 결과 표시 영역)\n"
    "   - JavaScript (SSOT: `hooks/fpm-ask-form-template.js`, Issue68 — `{ANSWER_URL}` 치환 완료본. 아래 블록을 그대로 `<script>` 에 삽입):\n"
    "```js\n" + form_js + "```\n\n"
    + open_step_2 +
    "**3. 채팅 안내** (Issue40/Issue60 fallback 의무 — 요점 중심이되 다음 모두 포함):\n"
    "   1. 한 줄 헤드라인: '질문 폼 열림. \"전송\" 클릭 → 자동 회수 대기.'\n"
    "   2. 질문 텍스트 (압축 금지)\n"
    "   3. 옵션 라벨 + 1줄 desc (≤4개: 전부 bullet, 5개+: 라벨만 압축)\n"
    f"  4. 저장 경로: `📁 {ask_path}`\n"
    "   5. 답변 방법: '폼 사용. 브라우저 부재 시 채팅에 A/B/번호/자유 텍스트 입력 가능.'\n"
    "   (사유: 브라우저 표시 안 됐을 가능성(Firefox 강제 종료·hidden·미설치·원격 SSH·다른 데스크톱) 항상 가정 — **채팅 fallback 텍스트가 1차 채널**, 폼은 보조. 채팅만 읽어도 질문·옵션 파악 + 답변 가능해야 함. Issue60)\n\n"
    "**4. 답변 polling (Bash `run_in_background: true`, 그 뒤 턴을 끝낸다 — prj3#Issue1004)**:\n"
    "   폴링을 포그라운드로 돌리면 그동안 채팅 입력이 막힌다 — 반드시 백그라운드로 걸고 §3 채팅 안내 직후 **턴을 끝낸다**:\n"
    "   ```bash\n"
    f"  HTM_Q1={q1_quoted} HTM_SID={sid_quoted} timeout 600 sh -c '\n"
    "    while :; do\n"
    "      for d in \"$HTM_SID\" \"\"; do\n"
    f"        for f in {inbox_dir}/$d/*.json; do\n"
    "          [ -e \"$f\" ] || continue\n"
    "          grep -qF \"$HTM_Q1\" \"$f\" 2>/dev/null && { printf \"%s\\n\" \"$f\"; exit 0; }\n"
    "        done\n"
    "      done\n"
    "      sleep 2\n"
    "    done'; rc=$?\n"
    f"  [ $rc -eq 124 ] && {{ mkdir -p {shlex.quote(os.path.dirname(ask_timeout_mark))} && : > {shlex.quote(ask_timeout_mark)}; }}; exit $rc\n"
    "   ```\n"
    f"   - inbox: `{inbox_dir}` — Issue90 sid 격리: `$HTM_SID` 서브폴더 우선 탐색 → flat fallback, 양쪽 첫 질문 시그니처 `HTM_Q1` 매칭\n"
    "   - 위 명령은 본 폼 응답 json **하나만** 출력. 다른 세션 폼 json 은 sid 서브폴더 분리 또는 `HTM_Q1` 미포함으로 skip(미접촉)\n"
    "   - **채팅 답 우선**: 폼 완료 알림이 오기 전에 사용자가 채팅으로 답하면 그것이 정본이다 — 백그라운드 폴링을 TaskStop 으로 끄고 그 답으로 진행\n"
    "   - 폼 완료 알림(stdout=json 경로)이 오면 Read → JSON 파싱 → answers 추출 → `rm` 삭제 → AskUserQuestion answers 형식으로 흐름 재개\n"
    "   - **타임아웃 10분 (Issue61)**: 알림이 exit 124 면 위 명령이 이 세션의 시간 초과 표지를 남겼다 — **이후 같은 세션의 AskUserQuestion 은 가로채지 않고 네이티브 질문으로 통과한다**. 사용자에게 다음 양식으로 채팅 답변 부탁:\n"
    "     ```\n"
    "     ⚠️ 폼 '전송' 버튼은 더 이상 회수 안 됨 (Claude polling 만료). 채팅에 JSON paste 부탁:\n"
    "     [{\"question\":\"Q1 텍스트\",\"answers\":[\"선택값1\"]}, {\"question\":\"Q2 텍스트\",\"answers\":[\"선택값2\"]}]\n"
    "     (간소화 허용: 'Q1: A, Q2: B' 자유 텍스트도 OK)\n"
    "     ```\n\n"
    "**5. 흐름 재개**: 받은 answers 로 원래 작업 계속\n\n"
    "### 해제\n"
    "사용자 `..hub stop`/`..hub off` → 모드 플래그 해제."
)

out = {
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason
    }
}
print(json.dumps(out, ensure_ascii=False))
PYEOF

exit 0
