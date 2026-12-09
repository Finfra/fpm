#!/usr/bin/env bash
# nudge-state-reset.sh — SessionStart: 컨텍스트 압축·재개 직후 «세션당 1회 주입» 상태 초기화 (prj3#Issue979_4)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선: SessionStart → dispatch-sessionstart.sh CHILDREN · 색인: ~/.claude/_doc_arch/hook-arch.md
#
# 이벤트: SessionStart(디스패처 자식) · 이슈: prj3#Issue979_4
# 왜: hub 자동 모드 지시문·session-inbox 진행 중 본문은 지문이 같으면 2턴째부터 1줄만 싣는다. 압축(compact)은
#   앞서 주입한 전문을 컨텍스트에서 지우므로 상태를 지워 다음 턴에 전문을 다시 싣게 한다. resume 도 같다
# no-op: 그 외 source(startup·clear) — 문자열 매칭뿐. 출력 없음
set -uo pipefail
_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }   # prj3#Issue1250 — Windows 의 /dev/stdin 열기 실패 대비
hook_read_stdin input
case "$input" in
  *'"source":"compact"'*|*'"source": "compact"'*|*'"source":"resume"'*|*'"source": "resume"'*) ;;
  *) exit 0 ;;
esac
sid=$(printf '%s' "$input" | jq -r '.session_id // ""' 2>/dev/null)
[ -n "$sid" ] || exit 0
root="${SESSION_NUDGE_STATE:-${TMPDIR:-/tmp}/claude-mq-nudge}"
rm -f "$root/hub/$sid" "$root/wip/$sid" "$root/req/$sid" 2>/dev/null   # req — prj3#Issue1282 Request 📥 알림
exit 0
