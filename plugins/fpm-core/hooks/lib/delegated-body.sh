#!/usr/bin/env bash
# delegated-body.sh — «위임받은 몸체» 판정 단일 지점 (source 전용 라이브러리), prj3#Issue1372_4
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 라이브러리는 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# 발동: 다른 hook 이 source 한 뒤 함수를 부를 때만. 이벤트에 직접 배선되지 않는다. 단독 실행 시 아무 것도 하지 않는다.
#
# 왜 (조사 2026-11-16): 「이 몸체는 누가 일을 맡겨 띄운 세션인가」 판정이 hook 마다 `FPM_SESSION_ORIGIN = pm-do` 리터럴로 흩어져 있었다.
#   호스트(Orca 등)가 띄운 몸체는 env 를 심을 수 없어(기동 줄을 호스트가 만든다) 같은 위임 몸체인데도 전부 비껴갔다 —
#   «판정·계약이 한쪽만 갱신되어 갈라진» 전형. 판정을 이 파일 한 곳으로 모은다.
#
# 종류(fpm_delegated_kind 의 출력 변수 FPM_DELEGATED_KIND):
#   pm-do    — fpm-do 가 `claude -p` 로 띄운 몸체. env FPM_SESSION_ORIGIN=pm-do (기동 줄이 심는다)
#   handoff  — 계약 명령(`fpm-contract brief`)의 지시문을 받은 몸체. 첫 지시 끝의 표식(`[fpm-handoff job=<id>]`)을
#              fpm-handoff-mark.sh 가 읽어 세션별 마커 파일로 남긴다. 호스트 종류에 무관하다(호스트를 판정하지 않는다)
#   (빈 값)  — 사람이 띄운 일반 세션
# `-p` 전용 동작(BG 규약 문단·fbot-idle stop-verdict)은 pm-do 에만 둔다 — handoff 몸체는 `-p` 일 보장이 없다.
#
# 비용: fork 0 — 파라미터 확장과 `[ -f ]` 뿐. 마커 디렉토리가 없으면 파일 조회도 1회로 끝난다.
# 안전 방향: 표식은 **가드를 더하는 방향으로만** 작용한다(사용자 본문이 표식을 흉내 내도 안전 문구가 주입될 뿐 권한이 늘지 않는다).

# 마커 디렉토리 — 테스트 주입구 FPM_HANDOFF_DIR. 핀봇 결속 마커(.fbot-handoff)와 **별개**다(그쪽은 봇 결속 판정이 읽는다)
fpm_handoff_dir() {
  FPM_HANDOFF_DIR_OUT="${FPM_HANDOFF_DIR:-$HOME/.claude/.fpm-handoff}"
}

# 표식 정규식 — 지시문 **끝** 고정(머리면 `/issue-fix …` 슬래시 호출·카드 제목을 깬다). 끝 고정이라 본문 중간의 언급은 오탐하지 않는다
FPM_HANDOFF_RE='\[fpm-handoff job=([A-Za-z0-9._:-]+)\][[:space:]]*$'

# fpm_handoff_in_prompt "<프롬프트>" — 끝에 표식이 있으면 rc 0 + FPM_HANDOFF_JOB 에 위임 번호
fpm_handoff_in_prompt() {
  FPM_HANDOFF_JOB=""
  case "${1-}" in *"[fpm-handoff job="*) ;; *) return 1 ;; esac    # 무비용 게이트 — 표식 문자열이 없으면 정규식도 안 돈다
  if [[ "${1-}" =~ $FPM_HANDOFF_RE ]]; then FPM_HANDOFF_JOB="${BASH_REMATCH[1]}"; return 0; fi
  return 1
}

# fpm_handoff_mark <sid> <job> — 세션별 마커를 남긴다(mkdir 1회는 표식이 있을 때만 — 일반 세션 비용 0)
fpm_handoff_mark() {
  local sid="${1-}" job="${2-}"
  [ -n "$sid" ] && [ -n "$job" ] || return 1
  case "$sid" in */*|*..*) return 1 ;; esac                      # 경로 이탈 차단
  fpm_handoff_dir
  [ -d "$FPM_HANDOFF_DIR_OUT" ] || mkdir -p "$FPM_HANDOFF_DIR_OUT" 2>/dev/null || return 1
  [ -f "$FPM_HANDOFF_DIR_OUT/sid-$sid" ] && return 0              # 첫 표식이 정본 — 덮어쓰지 않는다
  printf 'job=%s\n' "$job" > "$FPM_HANDOFF_DIR_OUT/sid-$sid" 2>/dev/null
}

# fpm_delegated_kind [sid] — FPM_DELEGATED_KIND 에 pm-do | handoff | 빈 값. rc 0=위임 몸체 1=아님
#   sid 가 없으면 CLAUDE_CODE_SESSION_ID → HOOK_SESSION_ID 순으로 쓴다
fpm_delegated_kind() {
  FPM_DELEGATED_KIND=""
  if [ "${FPM_SESSION_ORIGIN:-}" = "pm-do" ]; then FPM_DELEGATED_KIND="pm-do"; return 0; fi
  local sid="${1:-${CLAUDE_CODE_SESSION_ID:-${HOOK_SESSION_ID:-}}}"
  [ -n "$sid" ] || return 1
  fpm_handoff_dir
  if [ -f "$FPM_HANDOFF_DIR_OUT/sid-$sid" ]; then FPM_DELEGATED_KIND="handoff"; return 0; fi
  return 1
}
