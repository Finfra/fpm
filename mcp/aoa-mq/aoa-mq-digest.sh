#!/usr/bin/env bash
# aoa-mq-digest.sh — aoa-mq 큐 → 읽기용 digest(루트 Aoa-mq-list.md) 재생성 + 월단위 archive append (prj5 prj3#Issue20)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): 본 script 는 모든 프로젝트가 공유(prj3 소유 — prj3#Issue436_3 이관).
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   절차: ~/.claude/rules/global-scar-change-rules.md
#   설계 SSOT: ~/.claude/_doc_arch/aoa-mq.md "읽기용 digest·archive". 규약: ~/.claude/mcp/aoa-mq/aoa-mq.md
#
# 사용법:
#   aoa-mq-digest.sh                          # queue/*.json → Aoa-mq-list.md 재생성 (상단 최신 archive 링크 + 미종결 표)
#   aoa-mq-digest.sh --archive <done_json>    # 종결 항목 1건을 ack_ts 월 기준 z_done/Aoa-mq-list-old-YYYY.MM.md 에 append 후 목록 재생성
#
# 구독 digest 절 (prj3#Issue1266): 잡 `subscribe:` 의 `digest:<절>` 선언을 `schedule.sh subscribers --all --json`
#   (구독 판정 단일 지점)으로 모아 절별로 싣는다. 판정은 다시 구현하지 않는다 — 여기는 렌더만. 등록부에 없는 절은 경고 1줄
#   설계 SSOT: ~/.claude/_doc_arch/schedule-arch/05-subscribe.md "digest 소비자"
#
# 보장: temp 쓰기 → mv 원자 교체. jq 미설치·큐 디렉토리 부재 시 stderr + exit≠0 (silent 실패 금지)
# 참조 무해: 읽기(queue/·queue_done/) + 쓰기(Aoa-mq-list.md·z_done/) 만. 큐 JSON 은 건드리지 않음.

set -u

# 경로 계약 (prj3#Issue450) — env 가 정식 설정. 미설정 시 제품 중립 기본.
MQ_DIR="${AOA_MQ_DIR:-$HOME/.claude/data/aoa/mq}"
QUEUE="$MQ_DIR/queue"
QDONE="$MQ_DIR/queue_done"
ZDONE="$MQ_DIR/z_done"
# «확정-미실행» 추적 창(일) — policy.yml flat key, 기본 30 (prj3#Issue1184)
EXEC_TRACK_DAYS=$(grep -E '^[[:space:]]*exec_track_days:' "$MQ_DIR/policy.yml" 2>/dev/null \
  | head -1 | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//' | tr -d ' "')
case "$EXEC_TRACK_DAYS" in ''|*[!0-9]*) EXEC_TRACK_DAYS=30 ;; esac

# 읽기용 digest 출력 위치 — 운영은 **프로젝트 루트에 직접 생성**한다.
#   구: data/aoa/mq/MQ_LIST.md 를 루트 Aoa-mq-list.md 심링크로 노출 → 에디터가 심링크
#   타깃 변경을 늦게 감지해 "고쳤는데 화면은 옛 내용" 마찰이 반복됐다(2026-08-03).
#   샌드박스(AOA_MQ_DIR 지정)는 격리 유지 위해 그 디렉토리 안에 쓴다.
# ARCH_REL: LIST 파일 위치 기준 z_done 상대경로 (상단 archive 링크용)
#   판정축 (prj3#Issue458, 2026-08-29) — **MQ_DIR 이 정본 기본값인가**.
#   prj3#Issue450 은 판정축을 AOA_MQ_CWD 로 옮겼었다. 그때는 운영이 AOA_MQ_DIR 을 항상 설정해
#   "설정 여부" 로는 운영과 샌드박스를 못 갈랐기 때문이다. prj3#Issue458 로 그 전제가 사라졌다 —
#   정본이 기본값과 같아져 운영은 env 를 아예 두지 않는다. 그래서 원래 의도(운영=프로젝트
#   루트 / 샌드박스=격리)를 기본값 대조로 되살린다. AOA_MQ_CWD 명시 지정은 계속 최우선.
MQ_DEFAULT="$HOME/.claude/data/aoa/mq"
CWD="${AOA_MQ_CWD:-$HOME/.claude}"   # tick.sh 와 동일 기본값
if [ -n "${AOA_MQ_CWD:-}" ] || [ "$MQ_DIR" = "$MQ_DEFAULT" ]; then
  LIST="$CWD/Aoa-mq-list.md"
  case "$MQ_DIR/" in
    "$CWD"/*) ARCH_REL="${MQ_DIR#$CWD/}/z_done" ;;
    *)        ARCH_REL="$MQ_DIR/z_done" ;;
  esac
else
  # 샌드박스: AOA_MQ_DIR 로 정본 아닌 곳을 가리켰고 렌더 대상도 미지정 → 그 안에 격리
  LIST="$MQ_DIR/Aoa-mq-list.md"; ARCH_REL="z_done"
fi

die() { echo "aoa-mq-digest ERROR: $*" >&2; exit 1; }
JQ=$(command -v jq || echo /usr/bin/jq)
[ -x "$JQ" ] || die "jq 미설치 — brew install jq"
[ -d "$QUEUE" ] || die "큐 디렉토리 없음: $QUEUE"
mkdir -p "$ZDONE"

NOW_ISO=$(date '+%Y-%m-%dT%H:%M:%S')
TODAY=$(date '+%Y-%m-%d')
NOW_EPOCH=$(date +%s)

# 만료 분류 (prj3#Issue1256) — lib 한 곳의 판정(aoa_mq_expire_class)을 쓴다. 모드 off/lib 부재면 분류하지 않는다.
#   policy 는 tick 과 같은 키: expire · expire_alert_days(기본 1) · expire_stale_days(기본 7). 오래됨은 «할 일» 수에서 뺀다
EX_ON=0; EX_AD=1; EX_SD=7
if [ -r "$(dirname "$0")/aoa-mq-lib.sh" ]; then
  # shellcheck source=/dev/null
  . "$(dirname "$0")/aoa-mq-lib.sh" && EX_ON=1
  JQ="${JQ:-$(command -v jq || echo /usr/bin/jq)}"
  _pol() { grep -E "^[[:space:]]*$1:" "$MQ_DIR/policy.yml" 2>/dev/null | head -1 | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//'; }
  [ "$(_pol expire)" = off ] && EX_ON=0
  _v=$(_pol expire_alert_days); case "$_v" in ''|*[!0-9]*) ;; *) EX_AD="$_v" ;; esac
  _v=$(_pol expire_stale_days); case "$_v" in ''|*[!0-9]*) ;; *) EX_SD="$_v" ;; esac
fi
# ISO(앞 19자) → epoch. BSD date 우선, GNU 폴백. 실패 시 빈 값
iso_epoch() { local t="${1:0:19}"
  /bin/date -j -f '%Y-%m-%dT%H:%M:%S' "$t" +%s 2>/dev/null || date -d "$t" +%s 2>/dev/null || true; }

# 셀 값 안전화: 파이프·개행 이스케이프 (markdown 표 깨짐 방지)
cell() { printf '%s' "$1" | tr '\n' ' ' | sed 's/|/\\|/g'; }

# kind → 사전/사후 (필드 부재 = 사전 기본)
kind_ko() { case "$1" in post) echo "사후" ;; *) echo "사전" ;; esac; }

# message → 표용 한 줄 요약. 첫 문장(". ") 또는 80자 중 먼저 오는 지점에서 자른다.
# jq 문자열 슬라이스는 유니코드 문자 단위라 로케일·바이트 경계 문제가 없다 (cut -c 회피).
# ⚠️ index(". ") 를 쓰지 않는다 — jq 의 문자열 index 는 UTF-8 **바이트** 오프셋이라
#   문자 단위인 .[a:b] 와 혼용하면 한글에서 어긋난다(첫 문장이 있는데도 80자 컷으로 샘).
#   split 결과의 length 는 문자 수이므로 두 축이 일치한다.
SUMM_JQ='def summ: (. // "") | gsub("[\n\r\t]"; " ") | gsub(" +"; " ") | . as $m
  | ($m | split(". ")[0]) as $f
  | (if ($f | length) < ($m | length) and ($f | length) <= 80 then ($f + ".")
     elif ($m | length) > 80 then ($m[0:80] + "…")
     else $m end);
'

# ── --archive: 종결 1건을 월 archive 에 append ────────────────────────
if [ "${1:-}" = "--archive" ]; then
  SRC="${2:-}"
  [ -n "$SRC" ] && [ -f "$SRC" ] || die "--archive 대상 파일 없음: ${SRC:-<빈값>}"
  ack=$("$JQ" -r '.ack_ts // empty' "$SRC" 2>/dev/null)
  # 월 산출: ack_ts(YYYY-MM-...) 앞 7자 → YYYY.MM, 부재 시 오늘
  if [ -n "$ack" ]; then ym="${ack:0:4}.${ack:5:2}"; else ym=$(date '+%Y.%m'); fi
  ARCH="$ZDONE/Aoa-mq-list-old-$ym.md"
  if [ ! -f "$ARCH" ]; then
    cat > "$ARCH" <<HEAD
---
name: Aoa-mq-list-old-$ym
description: aoa-mq $ym 종결 큐 이력 (자동 append — 직접 편집 금지)
date: $TODAY
---

| ack | id | 구분 | type | 종결 | message | source |
| :-- | :- | :--- | :--- | :--- | :------ | :----- |
HEAD
  fi
  # source 칸: 봇 귀속(from_bot/to_bot) 있으면 함께 표시 — 있는 항목만 (prj3#Issue436_3 s4)
  row=$("$JQ" -r '[.ack_ts // "-", .id, .kind // "pre", .type, .status, .message,
    ((.source // "-") + (if (.from_bot // .to_bot) then " [bot " + (.from_bot // "-") + "→" + (.to_bot // "-") + "]" else "" end))] | @tsv' "$SRC" 2>/dev/null)
  if [ -n "$row" ]; then
    IFS=$'\t' read -r a_ack a_id a_kind a_type a_st a_msg a_src <<<"$row"
    printf '| %s | %s | %s | %s | %s | %s | %s |\n' \
      "$(cell "$a_ack")" "$(cell "$a_id")" "$(kind_ko "$a_kind")" "$(cell "$a_type")" \
      "$(cell "$a_st")" "$(cell "$a_msg")" "$(cell "$a_src")" >> "$ARCH"
  fi
fi

# ── Aoa-mq-list.md 재생성 (미종결 표 + 상단 최신 archive 링크) ─────────────
# 최신(가장 최근 수정) archive 파일 → 상단 링크
latest_arch=$(ls -t "$ZDONE"/Aoa-mq-list-old-*.md 2>/dev/null | head -1)
if [ -n "$latest_arch" ]; then
  arch_link="📁 최근 종결 이력: [$(basename "$latest_arch")]($ARCH_REL/$(basename "$latest_arch"))"
else
  arch_link="📁 최근 종결 이력: (아직 없음)"
fi

# ── inbox 미소비 응답 수집 (prj3#Issue28) ──────────────────────────────────
# 폼 클릭 → inbox 파일 생성 → 다음 tick 의 consume_inbox 가 소비. 그 사이 구간이
# 사람 눈에 안 보이던 사각지대라 digest 가 대기분을 함께 표시한다.
# 읽기 전용 — 소비(삭제·상태전이)는 tick 고유 책임 (이중 소비 금지).
# cwd 해시를 모르므로 sid 폴더(aoa-mq)로 glob — 서버 없이도 동작.
INBOX_GLOB="${AOA_MQ_INBOX_GLOB:-/tmp/___pm/claude-htm-inbox/*/aoa-mq}"
pending_count=0
pending_map=""   # "<id>=<action[:arg]>" 줄 모음
for d in $INBOX_GLOB; do
  [ -d "$d" ] || continue
  for pf in "$d"/*.json; do
    [ -f "$pf" ] || continue
    pq=$("$JQ" -r 'if type=="array" then .[0].question else (.question // empty) end' "$pf" 2>/dev/null)
    case "$pq" in aoa-mq-ack:*) ;; *) continue ;; esac   # 자기 시그니처만
    pid=$(printf '%s' "$pq" | cut -d: -f2)
    pact=$(printf '%s' "$pq" | cut -d: -f3-)
    pending_count=$((pending_count+1))
    pending_map="$pending_map$pid=$pact"$'\n'
  done
done

pending_note=""
[ "$pending_count" -gt 0 ] && pending_note=" · 미소비 응답 ${pending_count}건(다음 tick 반영)"

# id → 대기 액션 (없으면 빈 문자열)
pending_for() {
  [ -n "$pending_map" ] || return 0
  printf '%s' "$pending_map" | grep -m1 "^$1=" 2>/dev/null | cut -d= -f2-
}

# 미종결 항목 수집 (created_ts 오름차순 = 파일명 정렬)
# 표에는 요약만 넣고 전문은 아래 "상세 내용" 섹션에 개행 그대로 둔다 — 표 셀에 수백 자가
# 들어가면 사람이 훑을 수 없다(prj3#Issue38). 별도 파일로 쪼개지 않는 이유: 지금 갱신은
# temp→mv 원자 교체 1회로 끝나고 종결 시 항목이 자동 소멸한다. 파일을 나누면 고아 정리
# 책임이 새로 생긴다.
count=0
rows=""
details=""
stale_n=0; olddec_n=0; olddec_rows=""
for f in $(ls "$QUEUE"/*.json 2>/dev/null | sort); do
  [ -f "$f" ] || continue
  count=$((count+1))
  EXPIRE_MARK=""; MQ_EXPIRE=fresh
  [ "$EX_ON" = 1 ] && aoa_mq_expire_class "$f" "$NOW_ISO" "$EX_AD" "$EX_SD"
  # source 칸: 봇 귀속(from_bot/to_bot) 있으면 함께 표시 — 있는 항목만 (prj3#Issue436_3 s4)
  r=$("$JQ" -r "$SUMM_JQ"'[.id, .kind // "pre", .type, .status, (.due_ts // "-"), .ask_count, (.message | summ),
    ((.source // "-") + (if (.from_bot // .to_bot) then " [bot " + (.from_bot // "-") + "→" + (.to_bot // "-") + "]" else "" end))] | @tsv' "$f" 2>/dev/null) || continue
  IFS=$'\t' read -r id kind type st due asks summ src <<<"$r"
  # 전문은 @tsv 를 거치지 않고 따로 읽는다 (@tsv 가 개행을 리터럴 \n 으로 이스케이프함)
  msg_full=$("$JQ" -r '.message // ""' "$f" 2>/dev/null)
  pend=$(pending_for "$id")

  # 상태·시각 칸: 평시엔 due 만 짧게, 이상 상태만 눈에 띄게
  case "$due" in
    ????-??-??T*) when="${due:5:5} ${due:11:5}" ;;   # 2026-08-03T19:00 → 08-03 19:00
    -)            when="$type" ;;                    # due 없는 타입(watch 등)
    *)            when="$due" ;;
  esac
  [ "$st" != "pending" ] && when="$when ⚠️$st"
  [ -n "$pend" ] && when="$when ⏳$pend"
  case "$MQ_EXPIRE" in
    stale|auto_ack) stale_n=$((stale_n+1)); when="$when 🕰️오래됨" ;;
    old_decision)   olddec_n=$((olddec_n+1)); when="$when ⏳오래된 결정"
                    olddec_rows="$olddec_rows| $(cell "$id") | $(cell "$when") | $(cell "$summ") | $(cell "${src#claude@}") |"$'\n' ;;
  esac

  rows="$rows| $(cell "$when") | $(cell "$summ") | $(cell "${src#claude@}") | $(cell "$id") |"$'\n'

  meta="$(kind_ko "$kind") · $type · $st"
  [ "$due" != "-" ] && meta="$meta · ⏰ $due"
  meta="$meta · asks $asks · $src"
  [ -n "$pend" ] && meta="$meta · ⏳ 미소비 응답: $pend"
  # 진행 3종 (prj3#Issue643) — **상세 절에만** 싣는다. 표 칸에 넣으면 폭이 무너지고,
  #   사람이 "그래서 뭘 하고 있나" 를 궁금해하는 시점은 이미 그 항목을 펼친 뒤다.
  #   있는 항목만 붙는다(부재가 정상 — 마이그레이션 없음).
  wclaim=$("$JQ" -r '.claimed_by // ""' "$f" 2>/dev/null)
  wprog=$("$JQ" -r '.progress // ""' "$f" 2>/dev/null)
  wres=$("$JQ" -r '.result // ""' "$f" 2>/dev/null)
  [ -n "$wclaim" ] && meta="$meta"$'\n'"* 집은 주체: $wclaim"
  [ -n "$wprog" ]  && meta="$meta"$'\n'"* 진행: $wprog"
  [ -n "$wres" ]   && meta="$meta"$'\n'"* 결과: $wres"
  # 대상·승인·대기·사람 몫 (prj3#Issue770) — 있는 항목만, jq 1회로 줄 단위로 받는다
  wx=$("$JQ" -r '
    (if .target then "* 대상: \(.target)" else empty end),
    (if .decision_count then "* 결정 묶음: \(.decision_count)건" else empty end),
    (if .approved_ts then "* 착수 승인: \(.approved_by // "-") \(.approved_ts)" else empty end),
    (if .wait_for then "* ⏳ 대기: \(.wait_for) (재확인 \(.recheck_ts // "-"))" else empty end),
    (if ((.needs_human // []) | length) > 0 then "* 🙋 사람 몫: \(.needs_human | join(" / "))" else empty end)' "$f" 2>/dev/null)
  [ -n "$wx" ] && meta="$meta"$'\n'"$wx"
  details="$details### $id"$'\n'"$meta"$'\n\n'"$msg_full"$'\n\n'
done

# ── «확정-미실행» (prj3#Issue1184) ──────────────────────────────────────────
# «confirmed» 는 응답이지 실행이 아니다. 사람이 [컨펌] 한 H 결정 중 세션이 소비(handoff done →
#   execution.state=consumed)하지 않은 것을 queue_done 에서 모아 보인다. 승격만 된 것(promoted)도
#   미실행이다 — 접수대장에 옮겨졌을 뿐이다. 창은 EXEC_TRACK_DAYS 안의 ack_ts 만.
unexec_n=0; unexec_rows=""
cutoff_epoch=$((NOW_EPOCH - EXEC_TRACK_DAYS * 86400))
for f in $(ls "$QDONE"/*.json 2>/dev/null | sort); do
  [ -f "$f" ] || continue
  r=$("$JQ" -r "$SUMM_JQ"'select(.status=="confirmed"
        and ((.message // "") | contains("[컨펌]")) and ((.message // "") | contains("[H:"))
        and ((.execution.state // "") != "consumed"))
      | [.id, (.ack_ts // "-"), (.execution.state // "none"), (.execution.to // "-"), (.acked_by // "-"), (.message | summ)] | @tsv' "$f" 2>/dev/null)
  [ -n "$r" ] || continue
  IFS=$'\t' read -r uid uack ustate uto uby usumm <<<"$r"
  ue=$(iso_epoch "$uack")
  if [ -n "$ue" ]; then
    [ "$ue" -ge "$cutoff_epoch" ] || continue
    uage="$(( (NOW_EPOCH - ue) / 86400 ))일"
  else
    uage="?"
  fi
  case "$ustate" in
    promoted) uexec="승격만 → $(cell "$uto")" ;;
    *)        uexec="미실행" ;;
  esac
  unexec_n=$((unexec_n+1))
  unexec_rows="$unexec_rows| $(cell "$uid") | $(cell "${uack:0:16}") | $uage | $uexec | $(cell "$uby") | $(cell "$usumm") |"$'\n'
done
unexec_note=""
[ "$unexec_n" -gt 0 ] && unexec_note=" · 확정-미실행 ${unexec_n}건"
# 오래됨(prj3#Issue1256) — 할 일 수에서 분리해 따로 센다. 오래된 결정은 할 일에 남되 상단 고정 절로 한 번 더 보인다
expire_note=""
[ "$stale_n" -gt 0 ] && expire_note=" · 오래됨 ${stale_n}건(할 일 제외)"
[ "$olddec_n" -gt 0 ] && expire_note="$expire_note · 오래된 결정 ${olddec_n}건"

# ── 구독 digest 절 (prj3#Issue1266) ─────────────────────────────────────────
# 잡 `subscribe:` 에서 `digest:<절>` 로 선언된 이벤트(fail·success·result·stale)를 절별로 싣는다.
#   · 구독 판정은 schedule.sh subscribers --all --json 한 곳 — 여기서 다시 구현하지 않는다(절 등록부·모르는 절도 그 출력)
#   · 실행 실적(마지막 rc·최신 결과 파일)은 schedule.sh status --json 의 jobs[].last·result_latest
#   · schedule.sh 가 없는 설치(번들 소비자)는 조용히 건너뛴다 — 기능이 없는 것이지 실패가 아니다
#   · 있는데 못 읽으면 «건너뜀» 을 stderr 와 목록에 1줄 남긴다(침묵 금지). 큐 digest 자체는 계속 만든다
#   탐색은 lib 단일 지점(aoa_mq_hooks_file — 라이브 ../../hooks → fpm 소비자 plugins/fpm-core/hooks → $CLAUDE_PLUGIN_ROOT → ~/.claude, prj3#Issue1275)
if type aoa_mq_hooks_file >/dev/null 2>&1; then SCHED_SH="${AOA_MQ_SCHEDULE_SH:-$(aoa_mq_hooks_file schedule.sh)}"; else SCHED_SH="${AOA_MQ_SCHEDULE_SH:-}"; fi
sub_md=""
if [ -f "$SCHED_SH" ]; then
  _subs_tmp="$LIST.subs.$$"; _st_tmp="$LIST.st.$$"
  sub_skip=""
  bash "$SCHED_SH" subscribers --all --json >"$_subs_tmp" 2>"$_subs_tmp.err"; _src=$?
  if [ "$_src" -ne 0 ] || ! "$JQ" -e '.jobs' "$_subs_tmp" >/dev/null 2>&1; then
    sub_skip="schedule.sh subscribers 실패 — $(grep -v '^[[:space:]]*$' "$_subs_tmp.err" "$_subs_tmp" 2>/dev/null | tail -1 | cut -c1-160)"
  elif [ "$("$JQ" '[.jobs[].events[] | .to[]? | select(startswith("digest:"))] | length' "$_subs_tmp")" -gt 0 ]; then
    bash "$SCHED_SH" status --json >"$_st_tmp" 2>/dev/null
    if ! "$JQ" -e '.ok == true' "$_st_tmp" >/dev/null 2>&1; then
      sub_skip="schedule.sh status 실패 — 실행 실적을 읽지 못했다"
    else
      sub_md=$("$JQ" -r --argjson now "$NOW_EPOCH" --slurpfile st "$_st_tmp" '
        def mmddhhmm: .[5:16] | sub("T"; " ");
        def hhmm: strflocaltime("%m-%d %H:%M");
        . as $S | $st[0] as $T
        | ($T.jobs | map({(.name): .}) | add // {}) as $J
        | ($S.digest_unknown // {}) as $U
        | [ $S.jobs | to_entries[] | .key as $jn | .value.events | to_entries[] | .key as $ev
            | .value.to[]? | select(startswith("digest:")) | {sec: .[7:], job: $jn, ev: $ev} ] as $subsc
        | def line($jn; $evs):
            ($J[$jn] // {}) as $ji | ($ji.last) as $last | ($ji.result_latest) as $rl
            | ($S.jobs[$jn].events) as $E
            | ( [ (if (($evs | index("fail")) or ($evs | index("success"))) and $last == null
                   then "(실행 기록 없음)" else empty end),
                  (if ($evs | index("fail")) and $last != null and $last.rc != "0" and $last.rc != "skip"
                   then "✗ 실패 rc=\($last.rc) \($last.ts | mmddhhmm)" else empty end),
                  (if ($evs | index("success")) and $last != null and $last.rc == "0"
                   then "✓ 성공 \($last.ts | mmddhhmm)" else empty end),
                  (if ($evs | index("result"))
                   then (if $rl == null then "📄 결과 없음"
                         else "📄 \($rl.path | split("/") | last) (\($rl.mtime | hhmm))" end)
                   else empty end),
                  (if ($evs | index("stale")) and $rl != null and ($E.stale.after_s != null)
                      and (($now - $rl.mtime) > $E.stale.after_s)
                   then "⏰ 오래됨 — 결과가 \((($now - $rl.mtime) / 86400) | floor)일째 갱신 없음 (기준 \($E.stale.after))"
                   else empty end)
                ] ) as $parts
            | "* `\($jn)` — " + (if ($parts | length) == 0 then "이상 없음" else ($parts | join(" · ")) end);
          ( $subsc | map(select(.sec as $x | $U | has($x) | not)) | group_by(.sec)[]
            | .[0].sec as $sec
            | "### 📋 \($sec)", "",
              ( group_by(.job)[] | line(.[0].job; [.[].ev]) ), "" ),
          ( $U | to_entries[]
            | "* ⚠️ 알 수 없는 절: \(.key) (\(.value | join(", "))) — 등록부 `digest_sections` 에 없어 싣지 않는다" )
      ' "$_subs_tmp" 2>/dev/null) || sub_skip="구독 digest 렌더 실패(jq)"
      # 모르는 절 경고는 stderr 에도 — tick 로그에 남는다
      "$JQ" -r '(.digest_unknown // {}) | to_entries[] | "aoa-mq-digest WARN: 알 수 없는 절: \(.key) (\(.value | join(", "))) — digest_sections 에 없다"' \
        "$_subs_tmp" >&2 2>/dev/null
    fi
  fi
  if [ -n "$sub_skip" ]; then
    echo "aoa-mq-digest WARN: 구독 digest 절을 건너뜀 — $sub_skip" >&2
    sub_md="> ⚠️ 구독 digest 절을 건너뜀 — $sub_skip"
  fi
  rm -f "$_subs_tmp" "$_subs_tmp.err" "$_st_tmp"
fi

TMP="$LIST.tmp.$$"
{
  cat <<HEAD
---
name: Aoa-mq-list
description: aoa-mq 미종결 큐 현황 (자동 생성 — 직접 편집 금지, enqueue·tick 이 갱신)
date: $TODAY
ssot: data/aoa/mq/queue/*.json
generator: mcp/aoa-mq/aoa-mq-digest.sh
---

> ⚠️ **본 파일은 미러다.** 실제 상태(due_ts·status)는 SSOT \`data/aoa/mq/queue/*.json\` 에 있고 tick 은 그쪽만 본다.
> 여기를 고쳐도 동작은 안 바뀌며 다음 재생성 때 덮어써진다. 재스케줄은 **\`aoa-mq-enqueue.sh --reschedule <id> --due <+Nd|YYYY-MM-DD|ISO8601>\`** 1급 경로를 쓴다(prj3#Issue63 — JSON 갱신·digest 재생성·tick 상호배제가 한 묶음). 손으로 JSON 을 고치지 말 것.

$arch_link

_갱신: $NOW_ISO · 미종결 ${count}건${expire_note}${pending_note}${unexec_note}. 등록 \`/mq-send\` · 조회 \`/mq-list\` · 응답은 tick 폼/Discord._

HEAD
  # «오래된 결정» 상단 고정 (prj3#Issue1256) — [컨펌]·[사람]·needs_human 이 기한 후 ${EX_SD}일+. 자동 종결은 없고 사람만 닫는다
  if [ "$olddec_n" -gt 0 ]; then
    printf '\n## ⏳ 오래된 결정 (%s건 · 기한 후 %s일+ · 자동 종결 없음)\n\n' "$olddec_n" "$EX_SD"
    echo "> H 결정은 사람만 닫는다. 아래는 표에도 그대로 있다 — 먼저 정리할 목록."
    echo
    echo "| id | 상태·시각 | 내용 | source |"
    echo "| :- | :-------- | :--- | :----- |"
    printf '%s' "$olddec_rows"
    echo
  fi
  cat <<HEAD2

| 상태·시각 | 내용 | source | id |
| :-------- | :--- | :----- | :- |
HEAD2
  if [ "$count" -gt 0 ]; then
    printf '%s' "$rows"
    printf '\n## 상세 내용\n\n'
    printf '%s' "$details"
  else
    echo "| _(미종결 없음)_ |  |  |  |"
  fi
  # «사람 결정 대기» 단일 판정 + «자동 정리» (prj3#Issue1322_2) — 숫자 정의는 aoa-mq-judge.py 한 곳이다(due 인 [컨펌]·[사람]·needs_human 만).
  #   세션 주입·hub 가 각자 세던 숫자가 갈린 것이 이 이슈의 출발이라, digest 도 판정 함수의 출력을 그대로 옮긴다
  _JUDGE="$(dirname "$0")/aoa-mq-judge.py"
  if [ -f "$_JUDGE" ] && command -v python3 >/dev/null 2>&1; then
    _jh=$(python3 "$_JUDGE" waiting-human 2>/dev/null) || _jh=""
    [ -n "$_jh" ] && printf '\n## 사람 결정 대기\n\n> %s — 정의: due 인 `[컨펌]`·`[사람]`·needs_human. 대기(waiting)·미래 예약은 세지 않는다.\n' "$_jh"
    _ja=$(python3 "$_JUDGE" auto-closed --json --days 7 2>/dev/null) || _ja=""
    _jn=$(printf '%s' "$_ja" | "$JQ" -r '.count // 0' 2>/dev/null) || _jn=0
    printf '\n## 자동 정리 (%s건 · 최근 7일)\n\n' "${_jn:-0}"
    echo "> 원천(anchor 이슈·Req)이 종결·취소·삭제돼 bind 채널이 닫은 항목. \`queue_done\` 에 \`dismissed\` 로 남아 있다 — 오탐이면 거기서 되돌린다."
    echo
    echo "| id | anchor | 근거 | 내용 |"
    echo "| :- | :----- | :--- | :--- |"
    if [ "${_jn:-0}" -gt 0 ]; then
      printf '%s' "$_ja" | "$JQ" -r '.items[] | "| \(.id) | \(.anchor // "-") | \((.note // "-") | gsub("\\|"; "/")) | \((.message // "") | gsub("\\|"; "/")) |"' 2>/dev/null
    else
      echo "| _(없음)_ |  |  |  |"
    fi
  fi
  # «총괄 미상신» (prj3#Issue1342) — 총괄이 accepted 로 받았는데 mq 짝이 없는(또는 흔적 없는) decision 요청이 14일 넘게 열려 있는 것.
  #   자동 종결하지 않는다 — 상신이 실제로 빠졌는지 사람이 봐야 한다. 원천은 tick 7.9 가 쓰는 .fbotreq_orphans.json (id 배열)
  _ORPH="${AOA_MQ_DIR:-$HOME/.claude/data/aoa/mq}/.fbotreq_orphans.json"
  if [ -f "$_ORPH" ]; then
    _on=$("$JQ" -r 'length' "$_ORPH" 2>/dev/null) || _on=0
    if [ "${_on:-0}" -gt 0 ]; then
      printf '\n## 총괄 미상신 (%s건)\n\n' "$_on"
      echo "> 총괄이 수락했지만 mq 짝이 없거나 흔적이 없는 decision 요청 — 14일 넘게 열려 있다. 자동 종결하지 않는다. \`fbot-inbox.py inbox --bot-id <총괄>\` 로 확인."
      echo
      "$JQ" -r '.[] | "* `\(.)`"' "$_ORPH" 2>/dev/null
    fi
  fi
  # «봇 신호» (prj3#Issue1322_4) — log 등급 신호 토픽의 받는 곳. 사람이 할 일이 없는 신호는 큐가 아니라 토픽 원장에 쌓이고 여기서 읽는다.
  #   원천은 `aoa-topic.py events`(원장 kv). 읽기 실패는 «없음» 으로 위장하지 않고 실패를 적는다
  _TOPIC="$(dirname "$0")/aoa-topic.py"
  if [ -f "$_TOPIC" ] && command -v python3 >/dev/null 2>&1; then
    if _se=$(python3 "$_TOPIC" events --topics fbot.inbox.stale,fbot.cost.guard,llm.gate.changed --since-hours 24 --json 2>&1); then
      if ! _sn=$(printf '%s' "$_se" | "$JQ" -r '.count // 0' 2>/dev/null); then _sn=0; _sbad="신호 응답을 해석하지 못했다"; fi
      _sc=$(printf '%s' "$_se" | "$JQ" -r '.corrupt // 0' 2>/dev/null) || _sc=0
      printf '\n## 봇 신호 (%s건 · 최근 24시간)\n\n' "${_sn:-0}"
      [ -n "${_sbad:-}" ] && echo "> ⚠️ ${_sbad} — «없음» 이 아니라 읽기 실패다."
      [ "${_sc:-0}" -gt 0 ] && echo "> ⚠️ 손상된 이벤트 행 ${_sc}건 — 아래 목록에서 빠졌다(\`aoa-topic.py events\` 로 확인)."
      echo "> 사람이 할 일이 없는 봇 신호 — 매니저 미응답(\`fbot.inbox.stale\`)·비용 가드(\`fbot.cost.guard\`)·LLM 게이트 전이(\`llm.gate.changed\`). 큐에 넣지 않고 토픽 원장에 기록한다(prj3#Issue1322_4)."
      echo
      echo "| 시각 | 토픽 | 내용 |"
      echo "| :--- | :--- | :--- |"
      if [ "${_sn:-0}" -gt 0 ]; then
        printf '%s' "$_se" | "$JQ" -r '.items[] | "| \(.at | strftime("%m-%d %H:%M")) | \(.topic) | \((.message // "") | gsub("\n"; " ") | gsub("\\|"; "/") | .[0:100]) |"' 2>/dev/null
      else
        echo "| _(없음)_ |  |  |"
      fi
    else
      printf '\n## 봇 신호 (읽기 실패)\n\n> 토픽 원장을 읽지 못했다 — %s\n' "$(printf '%s' "$_se" | tail -1 | cut -c1-160)"
    fi
  else
    printf '\n## 봇 신호 (읽기 실패)\n\n> 신호 읽기 도구(aoa-topic.py)나 python3 가 없다 — «신호 없음» 이 아니다.\n'
  fi
  # «확정-미실행» — 항상 싣는다(0건도 «없음» 으로). 응답과 실행을 가르는 유일한 화면 (prj3#Issue1184)
  printf '\n## 확정-미실행 (H 결정 · 최근 %s일 · %s건)\n\n' "$EXEC_TRACK_DAYS" "$unexec_n"
  echo "> «확정» 은 응답이지 실행이 아니다. 사람이 [컨펌] 했는데 세션이 소비(\`aoa-mq-handoff.sh done <id>\`)하지 않은 항목. «승격만» 은 접수대장(Request.md)에 옮겨졌을 뿐 처리된 것이 아니다 — 그쪽 Req 상태를 본다."
  echo
  echo "| id | ACK | 경과 | 실행 | 주체 | 내용 |"
  echo "| :- | :-- | :--- | :--- | :--- | :--- |"
  if [ "$unexec_n" -gt 0 ]; then printf '%s' "$unexec_rows"; else echo "| _(없음)_ |  |  |  |  |  |"; fi
  # 구독 digest 절 (prj3#Issue1266) — digest:<절> 구독이 있을 때만(없으면 종전 출력 그대로)
  if [ -n "$sub_md" ]; then
    printf '\n## 📋 구독 digest (schedule `digest:<절>`)\n\n'
    echo "> 잡 \`subscribe:\` 의 \`digest:<절>\` 선언을 \`schedule.sh subscribers --all --json\` 으로 모아 절별로 싣는다. 구독 판정 정본은 schedule-core, 여기는 렌더만 — 직접 편집 금지."
    echo
    printf '%s\n' "$sub_md"
  fi
} > "$TMP" && mv "$TMP" "$LIST" || { rm -f "$TMP"; die "Aoa-mq-list.md 쓰기 실패"; }

echo "digest 갱신: $LIST (미종결 ${count}건)"
