#!/usr/bin/env bash
# lang-anchor.sh — SessionStart: 컨텍스트 압축·재개 직후 응답 언어를 한국어로 재고정 (prj3#Issue747)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선: SessionStart → dispatch-sessionstart.sh CHILDREN · 색인: ~/.claude/_doc_arch/hook-arch.md
#
# 이벤트: SessionStart(디스패처 자식) · 이슈: prj3#Issue747
# 발동: source 가 compact·resume — 압축 요약은 영어로 만들어진다(실측 한글비 30%·2%·1%). 재개 직후
#   가장 큰 최근 컨텍스트가 영어라 출력이 끌려갔다(2026-09-27 영어 비율 5~15% → 약 80%)
# no-op: 그 외 source(startup·clear) — bash 문자열 매칭뿐, 프로세스 기동 0. 자동 세션(observer)도 무출력
set -uo pipefail
_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }   # prj3#Issue1250 — Windows 의 /dev/stdin 열기 실패 대비
hook_read_stdin input
case "$input" in
  *'"source":"compact"'*|*'"source": "compact"'*|*'"source":"resume"'*|*'"source": "resume"'*) ;;
  *) exit 0 ;;
esac
[ "${ECC_HOOK_PROFILE:-}" = "minimal" ] && exit 0
printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"🌐 응답 언어 재고정(prj3#Issue747) — 이 세션은 컨텍스트 압축·재개 직후다. 위 요약이 영어로 쓰였더라도 **답·도구 사이 중간 서술·도구 description 은 전부 한국어**로 쓴다(코드·식별자·경로만 원문). 실측: 압축 직후 영어 응답 비율이 5~15% 에서 약 80% 로 번졌다 — 첫 출력부터 한국어로 시작할 것."}}'
exit 0
