#!/usr/bin/env bash
# fbot-env-scrub.sh — 봇 정체성 env 차단 단일 지점 (Issue679)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 스크립트는 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# ⚠️ 이것은 hook 이 아니다 — settings.json 배선 없음. spawn 지점이 부르는 **라이브러리**다.
#
# 왜 있나 (Issue679 실발생 2026-09-23):
#   FBOT_ID 는 «스폰 시점 결속 신호, 주입 지점은 ~/.bin/fpm-do 1곳» 이라는 계약인데
#   **env 는 상속된다**. 봇 세션의 자식(관측기 루프·큐 tick)이 claude 를 띄우면 주입
#   지점을 거치지 않고 같은 신호가 서서, 출근 훅이 그 봇을 결속해 **인격을 빼앗는다**.
#   실측: fbot-lead-m2slide 가 homunculus 관측기 분석 세션으로 넘어가 오케스트레이션 중단.
#
# ⚠️ **접두 단위로 끊는다** — 목록을 손으로 좇지 않는다(hook-rules 규칙3 — hook-smoke 가 같은
#   결함을 먼저 겪고 접두 차단으로 옮겨 간 선례가 그 규칙에 적혀 있다).
#   FBOT_ 계열은 계속 는다(FBOT_ID·FBOT_ROLE·FBOT_TASK·FBOT_PRJ·FBOT_MANUAL_DIR…).
#   현재 환경을 훑어 해당 접두를 전부 끊으므로 새 변수는 자동으로 걸린다.
#
# ⚠️ 경로·설정 env(AOA_MEMORY_DIR·CLAUDE_PROJECT_DIR)는 **끊지 않는다**. 그것은 정체성이
#   아니라 «어느 DB·어느 프로젝트인가» 이고, 끊으면 자식이 엉뚱한 기본값을 쓴다.
#   여기서 끊는 것은 «나는 누구인가» 를 주장하는 신호뿐이다.
#
# 사용법:
#   . ~/.claude/hooks/fbot-env-scrub.sh            # 현재 셸에서 unset (source)
#   fbot_env_scrub_args                            #   → "-u FBOT_ID -u TMUX_PANE …" (env 용)
#   ~/.claude/hooks/fbot-env-scrub.sh --args       # 서브셸 실행형 (같은 출력)

# 정체성 신호 접두/정확이름. 값이 아니라 **존재 자체**가 결속을 유발하는 것만 넣는다.
FBOT_SCRUB_RE='^(FBOT_|TMUX_PANE$|CLAUDE_CODE_SESSION_ID$)'

# 현재 환경에서 해당하는 변수명을 한 줄에 하나씩 뱉는다.
fbot_env_scrub_names() {
  # `env` 대신 셸 내장 사용 — source 된 셸의 미export 변수까지 잡는다.
  ( set -o posix 2>/dev/null; set ) 2>/dev/null | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' \
    | grep -E "$FBOT_SCRUB_RE" | sort -u
  env 2>/dev/null | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' \
    | grep -E "$FBOT_SCRUB_RE" | sort -u
}

# 위 훑기는 이 파일 자신의 설정 변수까지 집는다 — 정체성이 아니므로 뺀다.
_fbot_scrub_filter() { grep -vxE 'FBOT_SCRUB_RE'; }

# `env` 에 넘길 -u 인자열. 호출측: env $(fbot_env_scrub_args) cmd...
fbot_env_scrub_args() {
  local n
  for n in $(fbot_env_scrub_names | sort -u | _fbot_scrub_filter); do printf -- '-u %s ' "$n"; done
}

# 현재 셸에서 직접 끊는다.
fbot_env_scrub() {
  local n
  for n in $(fbot_env_scrub_names | sort -u | _fbot_scrub_filter); do unset "$n"; done
}

# 실행형 호출(--args)일 때만 출력하고 끝낸다. source 면 함수만 싣는다.
if [ "${BASH_SOURCE[0]:-$0}" = "$0" ]; then
  case "${1:-}" in
    --args) fbot_env_scrub_args; echo ;;
    --names) fbot_env_scrub_names | sort -u | _fbot_scrub_filter ;;
    *) echo "usage: $0 --args|--names   (또는 . $0 후 fbot_env_scrub)" >&2; exit 2 ;;
  esac
fi
