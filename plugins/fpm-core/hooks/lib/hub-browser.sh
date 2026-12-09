#!/usr/bin/env bash
# hub-browser.sh — hub_setting.yml 조회(hub_cfg) + 브라우저 open 판정 단일 지점 (prj3#Issue877 #42)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 모든 프로젝트 공유. cwd ≠ ~/.claude 면 즉시 수정 금지
#   → ~/.claude/Issue.md 이슈 등록 후 처리. 절차: ~/.claude/rules/global-scar-change-rules.md
#
# 왜 분리했나 — `browser_open`(off|background|foreground) 3-way 판정이 hub-context.sh(본문 렌더)에만 있고
#   ask-common.sh(b모드 폼 open)는 구 키 `browser_focus` 만 봐서, `browser_open: off` 에서도 폼이 열렸다.
#   같은 판정이 두 곳에 있으면 갈라지므로 여기 한 곳에 두고 양쪽이 호출만 한다.
#
# ⚠️ source 전용 — 값(HUB_SETTING_FILE·_app·_focus·HTM_OPEN_CMD·BROWSER_OPEN_OFF)을 호출자 전역에 남긴다.
HUB_SETTING_FILE="${HUB_SETTING_FILE:-$HOME/_git/___pm/data/hub_setting.yml}"

# ── hub_setting.yml 조회 단일 지점 (F2-3 후속, 2026.07.31) ──────────────
# 종전에는 **키마다** `grep | head | sed` 3프로세스를 띄웠고 이 hook 이 8키를 읽어
# no-op 경로에서만 20+ 프로세스를 지출했다(실측 138ms — 규칙3 50ms 의 2.7배,
# UserPromptSubmit 예산 193/200ms 의 주범). sleep-state.sh 가 Issue305_3 에서
# 같은 패턴을 고친 방식을 그대로 적용한다: **awk 1회로 전체를 평탄화**해 캐시하고
# 조회는 쉘 내장만 쓴다.
#   ⚠️ 파싱 의미는 종전 sed 체인과 동일하게 맞춘다 — 값 뒤 `#` 주석 절단, 앞뒤 공백 제거,
#      감싼 큰따옴표 제거, 같은 키가 여럿이면 첫 줄 우선(head -1 과 동일).
_HUB_CFG_DUMP=""
_HUB_CFG_LOADED=0
_hub_cfg_load() {
  [ "$_HUB_CFG_LOADED" = 1 ] && return 0
  _HUB_CFG_LOADED=1
  [ -f "$HUB_SETTING_FILE" ] || return 0
  _HUB_CFG_DUMP=$(awk '
    /^[[:space:]]*#/ { next }
    match($0, /^[[:space:]]*[A-Za-z0-9_.-]+[[:space:]]*:/) {
      key = substr($0, 1, RLENGTH); sub(/[[:space:]]*:$/, "", key); gsub(/^[[:space:]]+/, "", key)
      val = substr($0, RLENGTH + 1)
      sub(/[[:space:]]*#.*$/, "", val); gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      sub(/^"/, "", val); sub(/"$/, "", val)
      if (!(key in seen)) { seen[key] = 1; printf "%s\t%s\n", key, val }
    }
  ' "$HUB_SETTING_FILE" 2>/dev/null)
  return 0
}

# hub_cfg <키> [기본값] — 값을 stdout 으로.
# ⚠️ 호출은 대개 `$(hub_cfg x)` = **커맨드 치환 = 서브셸**이라, 캐시를 서브셸 안에서 채우면
#   부모로 전파되지 않아 매 호출 awk 가 다시 뜬다(실측: 치환 전후 시간 동일, awk 8회).
#   그래서 아래 정의 직후 **부모 셸에서 _hub_cfg_load 를 1회 직접 호출**해 둔다.
# prj3#Issue921 — 줄 단위 while 루프(1턴 hub_cfg ~24회 × 덤프 8줄 = 해석 200줄) → 파라미터 확장 한 번.
#   덤프는 키당 첫 줄만 담으므로(awk seen) «첫 일치 줄의 값, 비었으면 기본값» 판정이 종전과 같다. bash 3.2 호환
hub_cfg() {
  local key="$1" default="${2:-}" nl tab v all
  _hub_cfg_load
  nl=$'\n'; tab=$'\t'; all="$nl$_HUB_CFG_DUMP"
  case "$all" in
    *"$nl$key$tab"*)
      v="${all#*"$nl$key$tab"}"; v="${v%%"$nl"*}"
      [ -n "$v" ] && { printf '%s\n' "$v"; return 0; } ;;
  esac
  printf '%s\n' "$default"
}

# 부모 셸에서 1회 선로드 — 이후 서브셸 호출은 상속된 _HUB_CFG_DUMP 를 그대로 쓴다(awk 0회)
_hub_cfg_load

hub_browser_resolve() {
# default_browser: firefox(기본)/chrome/edge/safari/ego, 미지원 값은 .app 절대 경로로 해석 (ego=ego lite, Issue533)
_db=$(hub_cfg default_browser)
case "$_db" in
  ""|firefox|Firefox) _app="Firefox" ;;
  chrome|Chrome)      _app="Google Chrome" ;;
  edge|Edge)          _app="Microsoft Edge" ;;
  safari|Safari)      _app="Safari" ;;
  ego|Ego|"ego lite") _app="ego lite" ;;   # Issue533: 자동화 엔진 ego-browser 와 같은 앱. AppleScript 탭 제어 없음 → firefox 와 동일 open 폴백
  *)                  _app="$_db" ;;
esac
# Issue152: browser_open 키 — off/background/foreground 3-way 자동 open 판정.
#   browser_focus(open 포커스 여부) + render_target:hub(open-skip) 두 신호를 단일 키로 통합.
#   SSOT 설계: ~/_git/___pm/_doc_arch/hub_setting.md "browser_open (Issue170)".
#   off=자동 open 생략(채팅 URL 만) / background=open -g(포커스 미탈취) / foreground=open(포커스 탈취).
_bopen=$(hub_cfg browser_open)
# fallback(키 미설정/빈값): render_target:vscode→off, browser_focus(true→foreground/false→background) 역산 — 하위호환.
#   Issue263: 표면 축 분리 — open-skip 을 함의하는 값은 이제 `vscode`(VSCode 패널). `hub` 는 외부 브라우저 open 이므로 여기서 제외.
if [ -z "$_bopen" ]; then
  _rt_raw=$(hub_cfg render_target)
  if [ "$_rt_raw" = "vscode" ]; then
    _bopen="off"
  elif [ "$(hub_cfg browser_focus)" = "true" ]; then
    _bopen="foreground"
  else
    _bopen="background"
  fi
fi
# browser_open → _focus(helper 윈도우 raise 게이팅용) + HTM_OPEN_CMD(open 커맨드) 도출.
#   off → 실제 open 생략(아래 render_target 강제 hub 로 open-skip + URL emit).
BROWSER_OPEN_OFF=0
case "$_bopen" in
  # prj1#Issue532: foreground 도 helper 경유(-f true) — 탭 판정(`/live-route`)이 helper 한 곳에 있어
  #   직접 `open -a` 로 가면 세션당 창 하나가 foreground 설정에서만 깨진다
  foreground) _focus="true";  HTM_OPEN_CMD="bash \"$HOME/_git/___pm/plugins/fpm-core/hooks/fpm-browser-open.sh\" -a \"$_app\" -f true -r false" ;;
  off)        _focus="false"; HTM_OPEN_CMD="open -g -a \"$_app\""; BROWSER_OPEN_OFF=1 ;;
  *)          _focus="false"; HTM_OPEN_CMD="bash \"$HOME/_git/___pm/plugins/fpm-core/hooks/fpm-browser-open.sh\" -a \"$_app\" -f false -r false" ;;  # background(기본) — Issue173: helper 경유(focus 복원). Chrome 은 open -g 무시 self-activate → helper 가 직전 frontmost 재활성. -r false=렌더 새 탭(Issue153 정합)
esac
}
