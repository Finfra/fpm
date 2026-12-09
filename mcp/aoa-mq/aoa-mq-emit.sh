#!/usr/bin/env bash
# aoa-mq-emit.sh — mq 종결을 토픽 이벤트(`mq.closed`)로 남기는 **단일 발행 지점** (prj3#Issue1322_2)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «이름공간 · 신설 토픽»
#
# 왜: 옛 `wait_for mq:<id>` 는 tick 이 큐를 훑어 선행 종결을 발견했다. 이제 종결 지점이 `mq.closed` 를 발행하고 bind 채널이
#   `wait_on mq.closed:<id>` 를 resume 한다. 종결 경로가 셋(progress close · server.py t_ack · tick finalize)이라 발행을 각자 구현하면
#   key·소스·가드가 갈린다 — 호출은 전부 이 스크립트 하나로 모은다.
#
# 사용법: aoa-mq-emit.sh closed <mq id> <종결 status>
#   best-effort — 어떤 실패도 종결을 막지 않는다(항상 exit 0). 실패는 $AOA_MQ_DIR/topic-publish-fail.log 에 남긴다.
#
# 가드
#   ① 격리 — AOA_MQ_DIR 이 기본 위치가 아닌데 AOA_TOPIC_LEDGER 도 없으면 발행하지 않는다(임시 큐를 쓰는 테스트가 실원장을 더럽히지 않게 — prj3#Issue1305·1316 교훈)
#   ② 깊이 — AOA_MQ_EMIT_DEPTH ≥ 3 이면 멈춘다(종결 → bind close → 종결 …의 고리 차단)
#   ③ 엔진 부재 — aoa-topic.py 가 없는 배치(소비자 번들)는 조용히 건너뛴다

[ "${1:-}" = closed ] || exit 0
ID="${2:-}"; ST="${3:-closed}"
[ -n "$ID" ] || exit 0

MQ_DIR="${AOA_MQ_DIR:-$HOME/.claude/data/aoa/mq}"

# ── fbot 요청 연동 (prj3#Issue1342) — mq 종결을 그 결정을 기다리던 총괄 인박스 요청(accepted)에 돌려준다 ──
#   종결 경로가 셋이라 이 단일 지점에서 부른다. 판정·종결은 fbot-inbox.py close-mq-settled 한 곳(종결된 mq 에 묶인 accepted 요청만 done).
#   토픽 가드(아래 ①②)와 무관하게 먼저 돈다 — 요청 종결은 이벤트 고리(깊이)와 상관없고 멱등이다. 격리 가드: 임시 큐(AOA_MQ_DIR 가 기본 위치가 아님)인데
#   임시 원장(FBOT_REGISTRY_DB·AOA_MEMORY_DIR)도 없으면 실원장을 건드리지 않는다. best-effort — 실패는 fbot-close-fail.log 에만.
#   경로 해소(prj3#Issue1352): AOA_MQ_FBOT_INBOX(테스트 주입) 우선 → lib 의 hooks 해소 단일 지점 aoa_mq_hooks_file(라이브 hooks → fpm 소비자 plugins/fpm-core/hooks
#   → $CLAUDE_PLUGIN_ROOT → ~/.claude). 해소는 이 둘뿐 — lib 부재(부분 배포 = 배포 깨짐)면 상대 경로 폴백 없이 연동을 건너뛰고
#   fbot-close-fail.log 에 1줄 남긴다(침묵 금지, prj3#Issue1353). 하드 경로를 이 자리에서 새로 복제하지 않는다.
_EMIT_DIR=$(cd "$(dirname "$0")" && pwd)
if [ -z "${AOA_MQ_FBOT_INBOX:-}" ] && [ -r "$_EMIT_DIR/aoa-mq-lib.sh" ]; then
  # shellcheck source=/dev/null
  . "$_EMIT_DIR/aoa-mq-lib.sh" 2>/dev/null
fi
if [ -n "${AOA_MQ_FBOT_INBOX:-}" ]; then _FBI="$AOA_MQ_FBOT_INBOX"
elif type aoa_mq_hooks_file >/dev/null 2>&1; then _FBI=$(aoa_mq_hooks_file fbot-inbox.py)
else _FBI=""; fi
_fb_iso_ok=1
if [ -n "${AOA_MQ_DIR:-}" ] && [ "$AOA_MQ_DIR" != "$HOME/.claude/data/aoa/mq" ] && [ -z "${FBOT_REGISTRY_DB:-}" ] && [ -z "${AOA_MEMORY_DIR:-}" ]; then
  _fb_iso_ok=0
fi
if [ "$_fb_iso_ok" = 1 ] && [ -z "$_FBI" ]; then
  case "$ST" in
    confirmed|dismissed|acked_done|post_executed|post_delegated|closed)
      { printf '%s\t%s\t%s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$ID" "skip: fbot-inbox.py 해소 불가(aoa-mq-lib.sh 부재 — 배포 점검)" \
          >> "$MQ_DIR/fbot-close-fail.log"; } 2>/dev/null ;;
  esac
elif [ "$_fb_iso_ok" = 1 ] && [ -f "$_FBI" ]; then
  case "$ST" in
    confirmed|dismissed|acked_done|post_executed|post_delegated|closed)
      _FBO=$(python3 "$_FBI" close-mq-settled --mq "$ID" --apply 2>&1); _FBRC=$?
      if [ "$_FBRC" -ne 0 ]; then
        { printf '%s\t%s\t%s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$ID" "rc=$_FBRC $(printf '%s' "$_FBO" | tr '\n' ' ' | cut -c1-200)" \
            >> "$MQ_DIR/fbot-close-fail.log"; } 2>/dev/null
      fi ;;
  esac
fi

if [ -n "${AOA_MQ_DIR:-}" ] && [ "$AOA_MQ_DIR" != "$HOME/.claude/data/aoa/mq" ] && [ -z "${AOA_TOPIC_LEDGER:-}" ]; then
  exit 0
fi
DEPTH="${AOA_MQ_EMIT_DEPTH:-0}"
case "$DEPTH" in ''|*[!0-9]*) DEPTH=0 ;; esac
[ "$DEPTH" -lt 3 ] || exit 0

HERE="$(cd "$(dirname "$0")" && pwd)"
ENGINE="${AOA_MQ_TOPIC_ENGINE:-$HERE/aoa-topic.py}"
[ -f "$ENGINE" ] || exit 0

OUT=$(AOA_MQ_EMIT_DEPTH=$((DEPTH + 1)) python3 "$ENGINE" publish mq.closed --key "$ID" --once \
        --source aoa-mq --message "mq $ID 종결($ST)" 2>&1)
RC=$?
if [ "$RC" -ne 0 ]; then
  { printf '%s\t%s\t%s\t%s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "mq.closed" "$ID" "rc=$RC $(printf '%s' "$OUT" | tr '\n' ' ' | cut -c1-200)" \
      >> "$MQ_DIR/topic-publish-fail.log"; } 2>/dev/null
fi
exit 0
