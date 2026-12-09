#!/usr/bin/env bash
# fpm-handoff-mark.sh — UserPromptSubmit hook: 위임 지시문 끝의 표식을 읽어 세션별 handoff 마커를 남긴다, prj3#Issue1372_4
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# 발동: 프롬프트 끝에 `[fpm-handoff job=<id>]` 표식이 있을 때(계약 명령 `fpm-contract brief` 가 지시문 끝에 붙인다).
# no-op: 표식 없는 모든 프롬프트 → 문자열 포함 검사 1회(case)로 exit 0 — fork 0, 파일 조회 0.
#
# 하는 일: 마커(`<handoff dir>/sid-<SID>`)를 남긴다. 이후 fpm_delegated_kind(lib/delegated-body.sh)가 이 세션을 handoff 몸체로
#   판정해 안전·질문·유휴 hook 이 위임 몸체로 다룬다. 기동자 칸(hub caps.launched_by) 기록은 topic hook 이 표식을 직접 보고 한다 —
#   디스패처가 자식을 병렬로 돌려 이 hook 의 산출물을 topic 이 읽을 수 없다(규칙8 독립성).
# 안전 문구는 지시문 본문에 이미 실려 있다 — 이 hook 은 권한을 늘리지 않는다.

_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }
hook_read_stdin input
case "$input" in *"[fpm-handoff job="*) ;; *) exit 0 ;; esac      # ← 무비용 게이트
. "$_HSD/hook-input.sh"
hook_input_parse "$input"
[ -n "$HOOK_SESSION_ID" ] || exit 0
. "$_HSD/lib/delegated-body.sh"
_P="$HOOK_PROMPT"
command -v hook_prompt_unwrap >/dev/null 2>&1 && { hook_prompt_unwrap "$HOOK_PROMPT"; _P="${HOOK_PROMPT_TEXT:-$HOOK_PROMPT}"; }
fpm_handoff_in_prompt "$_P" || fpm_handoff_in_prompt "$HOOK_PROMPT" || exit 0
fpm_handoff_mark "$HOOK_SESSION_ID" "$FPM_HANDOFF_JOB"
exit 0
