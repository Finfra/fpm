#!/usr/bin/env bash
# openclaw-inbound-context.sh — SessionStart: OpenClaw(Discord) 인바운드 세션이면 «접수 창구 계약» 주입 (prj3#Issue1113_1)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선: SessionStart → dispatch-sessionstart.sh CHILDREN · 색인: ~/.claude/_doc_arch/hook-arch.md
#   설계 정본: ~/.claude/_doc_arch/openclaw-inbound.md · 판정: hooks/lib/openclaw-session.sh
#
# 왜: OpenClaw 세션은 cwd ~/clawd(CLAUDE.md 없음)라 prj 번호 SSOT·/route·핀봇 원장을 모른 채 사용자 지시를 받는다.
#   2026-10-16 세션 0d50c66c 가 prj 조회·팀장 전달·Issue 등록·위임을 각자 즉흥으로 돌려 연쇄 실패했다(Issue1113).
#   전 세션 상시 로드가 아니라 OpenClaw 세션만 비용을 낸다(Issue1108 대체)
# 동작: 비차단 — 계약 1KB 이내를 additionalContext 로 덧붙인다
# no-op: source 가 resume(대화가 이어져 앞 주입이 남아 있다) · OpenClaw 세션 아님 → 무출력. 문자열 비교뿐(프로세스 기동 0회)
set -uo pipefail
_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }   # prj3#Issue1250 — Windows 의 /dev/stdin 열기 실패 대비
hook_read_stdin input
case "$input" in
  *'"source":"resume"'*|*'"source": "resume"'*) exit 0 ;;
esac
cwd="$PWD"
re='"cwd": ?"([^"]*)"'
[[ $input =~ $re ]] && cwd="${BASH_REMATCH[1]}"
self="${BASH_SOURCE[0]}"
lib="${self%/*}/lib/openclaw-session.sh"
[ -r "$lib" ] || exit 0
# shellcheck source=lib/openclaw-session.sh
. "$lib"
openclaw_session "$cwd" >/dev/null || exit 0
# prj3#Issue1196 — 안내 문구 속 hooks 경로: 해석 단일 지점(lib/hooks-dir.sh). OpenClaw 세션만 도달(문자열 비교 게이트 뒤)
HG="${self%/*}"; [ -r "${self%/*}/lib/hooks-dir.sh" ] && . "${self%/*}/lib/hooks-dir.sh" && hooks_guide_dir HG

msg='📮 OpenClaw 접수 창구 계약 (prj3#Issue1113) — 이 세션은 Discord 인바운드 창구다
① 역할: 접수→담당 판정→전달→회신. 직접 실행은 조회·사용자가 명시한 단발 작업만
② prj 찾기: /route (이름은 ~/_git/___pm/Projects.md) · 못 정하면 prj6 에 묻는다(③ 경로, --prj 6)
③ 타 prj 전달: `python3 @HG@/fbot-org.py lead --prj N` 의 deliver 명령. 세션 이름 추측 SendMessage 금지
④ 질문: 평문 번호 목록(AskUserQuestion 등 대화형 도구 금지)
⑤ Issue 등록: 파일에 블록을 쓴 뒤 `issue-tx commit --issues N`
⑥ 위임: 계획을 평문으로 보이고 «진행» 을 받은 뒤 `PM_DO_AUTO_YES=1 fpm-do` 1회(& 금지, 확인 `fpm-do --status N`)
정본: ~/.claude/_doc_arch/openclaw-inbound.md'
msg="${msg//@HG@/$HG}"
if command -v jq >/dev/null 2>&1; then
  CTX="$msg" jq -cn '{hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: env.CTX}}' 2>/dev/null && exit 0
fi
msg="${msg//\\/}"; msg="${msg//\"/}"; msg="${msg//$'\n'/\\n}"
printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$msg"
exit 0
