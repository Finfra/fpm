#!/usr/bin/env bash
# aoa-mq-progress.sh — 큐 항목 **진행 3종**(claimed_by·progress·result) 기록 단일 지점, prj3#Issue643
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): 본 script 는 aoa-mq(prj3) 전용 진행 기록 도구.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   설계 SSOT: ~/.claude/_doc_arch/aoa-mq.md "진행 가시성 — claimed_by·progress·result"
#
# 왜 (Issue643 — 사용자 지적 *"진행 상태를 모르겠음. 결과는 더더욱 모르고"*):
#   `/mq` 에서 [진행] 을 눌러도 그 뒤가 보이지 않았다. 큐 스키마에 **누가 집었는지·무엇을
#   하고 있는지·결과가 무엇인지**를 담을 자리가 하나도 없었기 때문이다. 화면(prj1#Issue506)이
#   보여줄 것이 생기려면 담을 곳이 먼저 있어야 한다 — 이 스크립트가 그 담을 곳에 쓰는 유일한 경로다.
#
# 🔑 claimed_by 는 **잠금이 아니라 표식이다**:
#   선점 잠금으로 만들면 Issue633·Issue644 가 겪은 *"잡은 것이 언제 풀리는지 아무도 보지 않는다"*
#   를 하나 더 만든다 — 세션이 죽으면 고아 claim 이 남고, 해제 경로가 없으면 그 항목은 아무도
#   손대지 못한다. 그래서 여기서는 **누가 집었는지 보여줄 뿐 착수를 막지 않는다.**
#   다른 주체가 이미 적혀 있어도 작업은 그대로 진행할 수 있고, 인계는 `--force` 로 명시한다.
#
# 사용법:
#   aoa-mq-progress.sh claim  <id> --by <주체> [--force]   # 집은 주체 기록 (비었을 때만 / --force 는 인계)
#   aoa-mq-progress.sh note   <id> --text "<진행 1줄>"     # 진행 메모 갱신 (진행 불가 사유도 여기에)
#   aoa-mq-progress.sh result <id> --text "<결과 요약>"    # 결과 기록 (종결 전후 모두 가능)
#   aoa-mq-progress.sh release <id>                        # 집은 표식 해제
#   aoa-mq-progress.sh show   <id>                         # 진행 3종 조회 (없으면 "-")
#
#   ── Issue770 — 대기·사람 몫·대상 prj ──
#   aoa-mq-progress.sh wait   <id> --for "<조건|mq:<id>>" [--recheck <+Nd|+Nh|YYYY-MM-DD|ISO>]
#                                                          # ⏳ 대기 진입 (in_progress·due·pending → waiting)
#                                                          #   --on <topic[:key],…> 이벤트 조건(OR) 병기 — 오면 bind 채널이 resume (prj3#Issue1322_2)
#   aoa-mq-progress.sh resume <id> [--via "<사유>"]         # 대기 해제 → **원래 상태**(wait_from)로만 복귀
#   aoa-mq-progress.sh close  <id> [--status dismissed|acked_done] [--by <주체>] [--note "<근거>"]
#                                                          # 종결(queue_done 이동) — bind 채널의 원천 소멸 정리가 쓴다(Issue1322_2). mq.closed 발행
#   aoa-mq-progress.sh anchor <id> --to <ref>               # 수명 주인 기록(정확 키만) — 소급용(Issue1322_2). 이미 다른 값이면 거부
#   aoa-mq-progress.sh anchor <id> --to prj<N>#Req<M> --rebind   # 레거시 fbotreq-… anchor 를 결정 Req 로 재결속(prj3#Issue1341) — 기존 값은 anchor_prev 로 보존.
#                                                          #   현재 anchor 가 fbotreq-… 이고 대상이 Req 일 때만(그 밖의 덮어쓰기는 여전히 거부)
#   aoa-mq-progress.sh card   <id> --title T --ask A [--options '<JSON>']  # 결정 카드 구조 보강(prj3#Issue1341) — 비어 있을 때만 쓰고 덮지 않는다(enqueue 와 같은 검증)
#   aoa-mq-progress.sh need   <id> --text "decide:…|act:…" # 🙋 사람 몫 추가 (중복 무시 · 접두 필수)
#   aoa-mq-progress.sh need-done <id> (--index N|--text "<항목>") [--by <주체>]  # 사람 몫 해소 → 이력
#   aoa-mq-progress.sh target <id> [--json]                # 대상 prj·cwd 판정 (lib 단일 지점 노출 — hub 가 부른다)
#   aoa-mq-progress.sh retarget <id> --to prj<N> [--by <주체>]  # 대상 prj 정정 (Issue925) — 형식·매핑 검증, 이력 target_prev
#   aoa-mq-progress.sh subject <id>                        # 주제 prj 소급 (Issue1060_1) — enqueue 와 같은 lib 판정, 없을 때만 기록
#   aoa-mq-progress.sh launch <id> [--dry-run] [--force]   # 즉시 기동 — hub [진행] 직후 대상 cwd 에서 claude -p
#                                                          #   rc 0 기동(또는 dry-run) · 3 거부(판정·잠금·쿨다운·게이트) · 1 오류
#
# 락 대기 상한: env `AOA_MQ_LOCK_WAIT`(초, 기본 10). **차단 경로에서 부르는 호출자는 짧게 준다** —
#   UserPromptSubmit hook 이 tick 과 겹치면 사용자 입력이 그 시간만큼 멎는다(session-inbox 는 3초 + 백그라운드).
#
# 보장: 큐 JSON 만 읽고 쓴다(이동 없음). 원자적 쓰기(.tmp→mv) + tick 과 같은 락.
#   ⚠️ **in_progress 를 새로 세우지 않는다** — in_progress 진입은 사람의 [진행] 클릭(tick `start`,
#   approved_ts 기록) 하나뿐이라는 전제가 tick 7.8 자동 기동의 근거다(aoa-mq.md).
#   wait/resume 이 status 를 바꾸지만 **waiting ↔ 직전 상태(wait_from)** 왕복뿐이다 — resume 은
#   원래 상태로만 돌리므로 due 였던 항목이 in_progress 가 되는 경로는 없다(Issue770).

set -u

# 경로 계약 (prj3#Issue450) — env 가 정식 설정. 미설정 시 제품 중립 기본.
MQ_DIR="${AOA_MQ_DIR:-$HOME/.claude/data/aoa/mq}"
QUEUE="$MQ_DIR/queue"
QDONE="$MQ_DIR/queue_done"

die() { echo "aoa-mq-progress ERROR: $*" >&2; exit 1; }
JQ=$(command -v jq || echo /usr/bin/jq)
[ -x "$JQ" ] || die "jq 미설치 — brew install jq"
[ -d "$MQ_DIR" ] || die "큐 디렉토리 없음: $MQ_DIR"

# shellcheck source=/dev/null
. "$(dirname "$0")/aoa-mq-lock.sh"
# shellcheck source=/dev/null
. "$(dirname "$0")/aoa-mq-lib.sh"       # 대상 prj 판정 단일 지점 (Issue770)

POLICY="$MQ_DIR/policy.yml"
pol() { # $1=key $2=default — tick 과 같은 flat 파서
  local v
  v=$(grep -E "^[[:space:]]*$1:" "$POLICY" 2>/dev/null | head -1 \
      | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//')
  printf '%s' "${v:-$2}"
}

NOW_ISO=$(/bin/date '+%Y-%m-%dT%H:%M:%S')

resolve() { # $1=id → 큐 파일 경로. queue/ 우선, 없으면 queue_done/
  # 종결분도 대상에 넣는 이유: `result` 는 ACK 뒤에 채워 넣는 일이 있다(세션이 종결권 없이
  # 작업만 한 경우). claim·note 는 호출부에서 queue/ 로 한정한다.
  local id="$1"
  [ -f "$QUEUE/$id.json" ] && { printf '%s' "$QUEUE/$id.json"; return; }
  [ -f "$QDONE/$id.json" ] && { printf '%s' "$QDONE/$id.json"; return; }
  die "큐에 없음: $id (목록: aoa_mq_list 또는 ls $QUEUE)"
}

jupd() { # $1=file $2...=jq args — 원자 교체. 실패는 fail-loud (조용한 유실 금지)
  local f="$1"; shift
  local tmp="$f.tmp.$$"
  "$JQ" "$@" "$f" > "$tmp" 2>/dev/null || { rm -f "$tmp"; die "jq 갱신 실패: $f"; }
  mv "$tmp" "$f"
}

# 1줄 정규화 + **문자 기준** 400자 상한. 개행이 들어오면 digest·hub 표가 깨진다.
#
# ⚠️ `cut -c` 를 쓰지 않는다 (prj3#Issue651 — 실측 2026-09-19):
#   macOS BSD `cut -c` 는 문자가 아니라 **바이트**를 센다. 한글은 3바이트라 134자째 경계
#   중간에서 끊기고, 깨진 UTF-8 이 그대로 ① jq 로 들어가 파일에 U+FFFD 로 굳고
#   ② stdout 으로 흘러 server.py 의 `subprocess.run(text=True)` decode 를 죽인다.
#   호출자는 «실패» 를 보는데 파일에는 **깨진 채로 남는** 최악의 조합이었다.
#
#   jq 문자열 슬라이스는 유니코드 **코드포인트** 단위라 로케일·바이트 경계 문제가 없고
#   (digest.sh 가 같은 이유로 이미 jq 를 쓴다), server.py 의 ack 경로 `str[:400]` 과
#   셈 단위가 같아진다 — **같은 400 이 같은 뜻**이 된다.
#
#   잘랐으면 말하지 않고 자르지 않는다 — 끝에 `…` 를 붙여 호출자가 절단을 안다(총 길이는 400 유지).
oneline() {
  "$JQ" -nr --arg s "$1" '
    ($s | gsub("[\n\r]"; " ")) as $x
    | if ($x | length) > 400 then ($x[0:399] + "\u2026") else $x end'
}

# 시각 명세 → ISO (대기 재확인 시각). 과거 시각도 허용한다 — «지금 바로 다시 보라» 는 뜻이다.
when_iso() { # $1 = +Nd | +Nh | YYYY-MM-DD | YYYY-MM-DDTHH:MM[:SS]
  local w="$1" n out=""
  case "$w" in
    +[0-9]d|+[0-9][0-9]d|+[0-9][0-9][0-9]d)
      n="${w#+}"; n="${n%d}"
      out=$(/bin/date -v "+${n}d" '+%Y-%m-%dT%H:%M:%S' 2>/dev/null) \
        || out=$(date -d "+${n} days" '+%Y-%m-%dT%H:%M:%S' 2>/dev/null) ;;
    +[0-9]h|+[0-9][0-9]h|+[0-9][0-9][0-9]h)
      n="${w#+}"; n="${n%h}"
      out=$(/bin/date -v "+${n}H" '+%Y-%m-%dT%H:%M:%S' 2>/dev/null) \
        || out=$(date -d "+${n} hours" '+%Y-%m-%dT%H:%M:%S' 2>/dev/null) ;;
    [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9])                            out="${w}T09:00:00" ;;
    [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9])      out="${w}:00" ;;
    [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]) out="$w" ;;
  esac
  [ -n "$out" ] || die "--recheck 형식 오류: '$w' (허용: +Nd | +Nh | YYYY-MM-DD | YYYY-MM-DDTHH:MM[:SS])"
  printf '%s' "$out"
}

# 거부(판정 결과) — 오류(1)와 구분한다. hub 는 rc 3 이면 사유를 사람에게 그대로 보여 준다
refuse() { echo "aoa-mq-progress REFUSED: $*" >&2; exit 3; }

iso_epoch() { # ISO → epoch(초). 모르면 0 — tick iso2epoch 와 같은 규칙(BSD·GNU 양쪽)
  /bin/date -j -f '%Y-%m-%dT%H:%M:%S' "$1" +%s 2>/dev/null \
    || /bin/date -j -f '%Y-%m-%dT%H:%M' "$1" +%s 2>/dev/null \
    || date -d "$1" +%s 2>/dev/null || echo 0
}

CMD="${1:-}"; [ -n "$CMD" ] || die "하위명령 필요 (claim|note|result|release|show|wait|resume|close|anchor|card|need|need-done|target|retarget|subject|launch)"
shift
ID="${1:-}"; [ -n "$ID" ] || die "$CMD 은 <id> 필요"
shift || true

BY=""; TEXT=""; FORCE=0; FOR=""; RECHECK=""; VIA=""; IDX=""; JSON=0; DRY=0; TO=""; ON=""; STATUS_ARG=""
REBIND=0; CARD_TITLE=""; CARD_ASK=""; CARD_OPTS=""; CARD_OPTS_SET=""
while [ $# -gt 0 ]; do
  # 값을 받는 옵션이 끝 인자로 값 없이 오면 `shift 2` 가 실패하고 $1 이 그대로라 루프가 멎지 않는다 (Issue925 리뷰)
  case "$1" in
    --by|--to|--text|--for|--recheck|--via|--index|--on|--status|--note|--title|--ask|--options) [ $# -ge 2 ] || die "$CMD: $1 은 값이 필요하다" ;;
  esac
  case "$1" in
    --by)      BY="${2:-}"; shift 2 ;;
    --to)      TO="${2:-}"; shift 2 ;;
    --text)    TEXT="${2:-}"; shift 2 ;;
    --force)   FORCE=1; shift ;;
    --for)     FOR="${2:-}"; shift 2 ;;
    --recheck) RECHECK="${2:-}"; shift 2 ;;
    --via)     VIA="${2:-}"; shift 2 ;;
    --index)   IDX="${2:-}"; shift 2 ;;
    --on)      ON="${2:-}"; shift 2 ;;
    --status)  STATUS_ARG="${2:-}"; shift 2 ;;
    --note)    TEXT="${2:-}"; shift 2 ;;
    --rebind)  REBIND=1; shift ;;
    --title)   CARD_TITLE="${2:-}"; shift 2 ;;
    --ask)     CARD_ASK="${2:-}"; shift 2 ;;
    --options) CARD_OPTS="${2:-}"; CARD_OPTS_SET=1; shift 2 ;;
    --json)    JSON=1; shift ;;
    --dry-run) DRY=1; shift ;;
    *) die "$CMD: 알 수 없는 인자 $1" ;;
  esac
done

F=$(resolve "$ID")

case "$CMD" in
  show)
    # 읽기 전용 — 락 불필요
    "$JQ" -r '"claimed_by: \(.claimed_by // "-")",
              "progress:   \(.progress // "-")\(if .progress_ts then "  (" + .progress_ts + ")" else "" end)",
              "result:     \(.result // "-")\(if .result_ts then "  (" + .result_ts + ")" else "" end)"' "$F"
    ;;

  claim)
    [ -n "$BY" ] || die "claim 은 --by <주체> 필요 (세션 sid 또는 bot_id)"
    case "$F" in "$QDONE"/*) die "종결된 항목은 claim 대상 아님: $ID" ;; esac
    cur=$("$JQ" -r '.claimed_by // ""' "$F")
    if [ -n "$cur" ] && [ "$cur" = "$BY" ]; then
      echo "already-mine: $ID ← $cur"; exit 0      # 매 턴 다시 쓰지 않는다(넛지가 반복 호출한다)
    fi
    if [ -n "$cur" ] && [ "$FORCE" = 0 ]; then
      # ⚠️ 실패가 아니다 — 표식일 뿐이므로 착수를 막지 않는다. 호출자가 인계할지 판단한다.
      echo "already: $ID ← $cur (인계하려면 --force)"; exit 0
    fi
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    if [ -n "$cur" ]; then
      jupd "$F" --arg by "$BY" --arg ts "$NOW_ISO" --arg prev "$cur" \
        '.claimed_by=$by | .claimed_ts=$ts | .claimed_prev=$prev'
      echo "claimed(인계): $ID ← $BY (이전 $cur)"
    else
      jupd "$F" --arg by "$BY" --arg ts "$NOW_ISO" '.claimed_by=$by | .claimed_ts=$ts'
      echo "claimed: $ID ← $BY"
    fi
    ;;

  note)
    [ -n "$TEXT" ] || die "note 는 --text \"<진행 1줄>\" 필요"
    case "$F" in "$QDONE"/*) die "종결된 항목은 note 대상 아님: $ID (결과는 result 로 남긴다)" ;; esac
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg t "$(oneline "$TEXT")" --arg ts "$NOW_ISO" '.progress=$t | .progress_ts=$ts'
    echo "progress: $ID ← $(oneline "$TEXT")"
    ;;

  result)
    [ -n "$TEXT" ] || die "result 는 --text \"<결과 요약>\" 필요"
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg t "$(oneline "$TEXT")" --arg ts "$NOW_ISO" '.result=$t | .result_ts=$ts'
    echo "result: $ID ← $(oneline "$TEXT")"
    ;;

  release)
    case "$F" in "$QDONE"/*) die "종결된 항목은 release 대상 아님: $ID" ;; esac
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" 'del(.claimed_by, .claimed_ts)'
    echo "released: $ID"
    ;;

  target)
    # 읽기 전용 — 락 불필요. 판정은 lib 한 곳(aoa_mq_target)이다 — tick·session-inbox·hub 가 같은 답을 본다
    { IFS= read -r t_tgt; IFS= read -r t_src; IFS= read -r t_msg; } < <("$JQ" -r \
        '(.target // ""), (.source // ""), ((.message // "") | gsub("[\n\r\t]"; " "))' "$F")
    aoa_mq_target "$t_tgt" "$t_msg" "$t_src"
    if [ "$JSON" = 1 ]; then
      "$JQ" -nc --arg id "$ID" --arg p "$MQ_T_PRJ" --arg c "$MQ_T_CWD" --arg v "$MQ_T_VIA" --arg r "$MQ_T_RESOLVED" \
        '{id:$id, target:$p, cwd:$c, via:$v, resolved:($r=="1")}'
    else
      printf '%s\t%s\t%s\t%s\n' "${MQ_T_PRJ:--}" "$MQ_T_CWD" "$MQ_T_VIA" "$MQ_T_RESOLVED"
    fi
    ;;

  retarget)
    # 대상 prj 정정 (Issue925) — 잘못 박힌 target 을 고치는 **유일한 쓰기 경로**(큐 직접 Write 금지의 짝).
    #   실례: 총괄 [컨펌] 이 요청 prj 로 target 돼 [진행] 뒤 넛지가 엉뚱한 prj 세션에만 가 아무도 집지 않았다.
    #   검증은 enqueue `--target` 과 같은 규칙 — 오타를 받아 두면 판정 ①단이 «경로 없음» 으로 영영 멈춘다.
    #   status·승인 기록은 건드리지 않는다. 구 대상 세션의 claim 은 풀어 claimed_prev 로 남긴다 —
    #   그 표식이 남으면 새 대상 세션이 «이미 누가 집음» 으로 읽는다(claim 은 비었을 때만 세운다).
    [ -n "$TO" ] || die "retarget 은 --to prj<N> 필요"
    case "$F" in "$QDONE"/*) die "종결된 항목은 retarget 대상 아님: $ID" ;; esac
    aoa_mq_check_target "$TO" || die "--to $MQ_TV_ERR"
    cur=$("$JQ" -r '.target // ""' "$F")
    if [ "$cur" = "$TO" ]; then
      echo "already: $ID → $TO"; exit 0      # 이력(target_prev)을 같은 값으로 덮지 않는다
    fi
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg to "$TO" --arg ts "$NOW_ISO" --arg by "${BY:-unknown}" '
      .target_prev = (.target // null) | .target = $to | .retargeted_ts = $ts | .retargeted_by = $by
      | if .claimed_by then .claimed_prev = .claimed_by | del(.claimed_by, .claimed_ts) else . end'
    echo "retargeted: $ID ${cur:-미상} → $TO"
    ;;

  subject)
    # 주제 prj 소급 (Issue1060_1) — 필드 도입(f785cfd6) 전에 등록된 미종결 항목용. 판정은 enqueue 와 같은
    #   lib `aoa_mq_subject_prj` 한 곳이고, 이미 있으면 덮지 않는다(no-op). 종결분은 기록 보존 — 거부.
    case "$F" in "$QDONE"/*) die "종결된 항목은 subject 대상 아님: $ID" ;; esac
    cur=$("$JQ" -r '.subject_prj // ""' "$F")
    if [ -n "$cur" ]; then echo "already: $ID → $cur"; exit 0; fi
    aoa_mq_subject_prj "$("$JQ" -r '.message // ""' "$F")"
    if [ -z "$MQ_SUBJ" ]; then echo "none: $ID — 본문 머리에 prjN 없음"; exit 0; fi
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg s "$MQ_SUBJ" '.subject_prj = $s'
    echo "subject: $ID → $MQ_SUBJ"
    ;;

  wait)
    # ⏳ 대기 진입 (Issue770 원인 ①) — «조건이 풀리면 다시» 를 담는 상태.
    #   재확인 시각은 **반드시** 남긴다: 감시 주체 없는 비종결 상태를 만들지 않는다(Issue638 계약).
    #   생략하면 policy wait_default_recheck_days(기본 3일) 뒤로 잡는다.
    [ -n "$FOR" ] || die "wait 은 --for \"<조건 1줄>\" 필요 (선행 mq 항목이면 --for mq:<id>)"
    case "$F" in "$QDONE"/*) die "종결된 항목은 wait 대상 아님: $ID" ;; esac
    st=$("$JQ" -r '.status // ""' "$F")
    case "$st" in
      in_progress|due|pending|waiting) ;;
      *) die "wait 은 in_progress·due·pending 항목만 (현재 status=$st): $ID" ;;
    esac
    case "$FOR" in
      mq:*)
        dep="${FOR#mq:}"
        [ -n "$dep" ] && [ "$dep" != "$ID" ] || die "wait --for mq:<id> — 자기 자신·빈 id 는 선행이 될 수 없다"
        [ -f "$QUEUE/$dep.json" ] || [ -f "$QDONE/$dep.json" ] || die "선행 mq 항목 없음: $dep (오타면 영원히 기다린다 — 거부)" ;;
    esac
    if [ -z "$RECHECK" ]; then
      d=$(pol wait_default_recheck_days 3); case "$d" in ''|*[!0-9]*) d=3 ;; esac
      RECHECK="+${d}d"
    fi
    rts=$(when_iso "$RECHECK") || exit 1
    # 이벤트 조건(--on) — `topic[:key],…` → [{topic,key?}]. 토픽은 등록부에 있어야 한다(오타가 영원히 기다리는 것 방지)
    ON_JSON="[]"
    if [ -n "$ON" ]; then
      IFS=',' read -r -a _on <<< "$ON"
      for _w in "${_on[@]}"; do
        _w="${_w// /}"; [ -n "$_w" ] || continue
        _wt="${_w%%:*}"; _wk=""; case "$_w" in *:*) _wk="${_w#*:}" ;; esac
        case "$_wt" in [a-z]*) ;; *) die "--on 토픽 형식 오류: '$_wt'" ;; esac
        case "$_wt" in *[!a-z0-9._-]*) die "--on 토픽 형식 오류: '$_wt'" ;; esac
        if [ -f "$MQ_DIR/topics.yml" ] && ! grep -q "^  ${_wt//./\\.}:" "$MQ_DIR/topics.yml" 2>/dev/null; then
          die "--on 미등록 토픽: $_wt — aoa-topic.py topic-add 로 먼저 등록한다"
        fi
        ON_JSON=$("$JQ" -c --arg t "$_wt" --arg k "$_wk" '. + [if $k=="" then {topic:$t} else {topic:$t, key:$k} end]' <<< "$ON_JSON") || die "--on JSON 조립 실패"
      done
      [ "$ON_JSON" != "[]" ] || die "--on 값이 비었다: '$ON'"
    fi
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg f "$(oneline "$FOR")" --arg r "$rts" --arg ts "$NOW_ISO" --argjson on "$ON_JSON" '
      .wait_from = (if .status == "waiting" then (.wait_from // "in_progress") else .status end)
      | .status = "waiting" | .wait_for = $f | .recheck_ts = $r | .waited_ts = $ts
      | if ($on|length) > 0 then .wait_on = $on else del(.wait_on) end'
    echo "waiting: $ID ← $(oneline "$FOR") (재확인 $rts · 해제 시 $("$JQ" -r '.wait_from' "$F") 복귀)"
    ;;

  resume)
    # 대기 해제 — **원래 상태로만** 돌린다. in_progress 를 새로 세우는 경로가 아니다(위 «보장»).
    case "$F" in "$QDONE"/*) die "종결된 항목은 resume 대상 아님: $ID" ;; esac
    st=$("$JQ" -r '.status // ""' "$F")
    [ "$st" = waiting ] || die "resume 은 waiting 항목만 (현재 status=$st): $ID"
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    # 락을 쥔 뒤 다시 본다 — 서로 다른 토픽 두 개가 동시에 resume 하면 두 번째가 기본값(in_progress)을 적용해 pending 항목을 바꾼다(prj3#Issue1322_2 리뷰)
    [ -f "$F" ] || die "락 대기 중 종결됨: $ID"
    st=$("$JQ" -r '.status // ""' "$F")
    [ "$st" = waiting ] || die "resume 은 waiting 항목만 (락 대기 중 이미 풀림 · status=$st): $ID"
    jupd "$F" --arg ts "$NOW_ISO" --arg via "${VIA:-manual}" '
      .last_wait = ({for: .wait_for, since: .waited_ts, from: .wait_from, resumed_ts: $ts, via: $via}
                    + (if .wait_on then {on: .wait_on} else {} end))
      | .status = (.wait_from // "in_progress")
      | del(.wait_for, .wait_on, .recheck_ts, .wait_from, .waited_ts)'
    echo "resumed: $ID → $("$JQ" -r '.status' "$F") (${VIA:-manual})"
    ;;

  close)
    # 종결 (prj3#Issue1322_2) — 원천이 사라진 매달린 항목을 bind 채널이 닫는 **유일한 쓰기 경로**. server.py t_ack·tick finalize 와
    #   같은 종결 필드(status·acked·ack_ts·acked_by·dismissed_by·ack_note)를 싣고 queue_done/ 으로 옮긴다. 종결을 이벤트로 남긴다(mq.closed).
    #   dismissed 는 queue_done 에 그대로 남는다 — 오탐이면 거기서 되돌릴 수 있다(사용자 결정 2). 이미 종결이면 거부(되살리지 않는다)
    case "$F" in "$QDONE"/*) die "이미 종결된 항목: $ID" ;; esac
    cst="${STATUS_ARG:-dismissed}"
    case "$cst" in
      dismissed|acked_done) ;;
      # confirmed = 사람의 응답. 자동 정리(auto:*)가 위조하지 못하게 결정 helper(aoa-mq-decide.py — 행위자 decide:*)에만 연다(prj3#Issue1322_3)
      confirmed) case "${BY:-}" in decide:?*) ;; *) die "close --status confirmed 는 --by decide:<행위자> 만 (받음: ${BY:-없음}) — confirmed 는 사람의 응답이라 자동 정리가 닫지 않는다" ;; esac ;;
      *) die "close --status 는 dismissed|acked_done (사람 결정 helper 는 confirmed) 만 (받음: $cst)" ;;
    esac
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    [ -f "$F" ] || die "락 대기 중 종결됨: $ID"
    jupd "$F" --arg st "$cst" --arg ts "$NOW_ISO" --arg by "${BY:-unknown}" --arg note "$(oneline "${TEXT:-}")" '
      .status=$st | .acked=true | .ack_ts=$ts | .acked_by=$by
      | (if $st=="dismissed" then .dismissed_by=$by else . end)
      | (if $note != "" then .ack_note=$note else . end)
      | del(.wait_on, .wait_for, .recheck_ts, .wait_from, .waited_ts)'
    mkdir -p "$QDONE"
    mv "$F" "$QDONE/$ID.json" || die "queue_done 이동 실패: $ID"
    echo "closed: $ID → $cst (${BY:-unknown})"
    # 락을 쥔 채 발행하지 않는다 — 발행이 bind 로 다시 이 helper(락 필요)를 부를 수 있다
    aoa_mq_lock_release 2>/dev/null || true
    bash "$(dirname "$0")/aoa-mq-emit.sh" closed "$ID" "$cst" || true
    ;;

  anchor)
    # 수명 주인 기록 (prj3#Issue1322_2) — 소급(T2-7)·상신 경로가 쓴다. 형식 검증만, 이미 다른 값이면 덮지 않는다.
    [ -n "$TO" ] || die "anchor 는 --to <ref> 필요 (prj<N>#Issue<M> · prj<N>#Req<M> · fbotreq-<…>)"
    case "$TO" in
      prj[0-9A-Za-z]*#Issue[0-9]*|prj[0-9A-Za-z]*#Req[0-9]*|fbotreq-?*) ;;
      *) die "--to 형식 오류: '$TO' (정확 키만)" ;;
    esac
    case "$TO" in *[[:space:]]*) die "--to 에 공백 불가: '$TO'" ;; esac
    case "$F" in "$QDONE"/*) die "종결된 항목은 anchor 대상 아님: $ID" ;; esac
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    # 조회·충돌 검사·기록을 한 락 안에서 한다 — 밖에서 읽으면 동시에 서로 다른 anchor 를 쓴 두 호출이 «덮지 않는다» 를 깬다(prj3#Issue1322_2 리뷰)
    [ -f "$F" ] || die "락 대기 중 종결됨: $ID"
    cur=$("$JQ" -r '.anchor // ""' "$F")
    if [ "$cur" = "$TO" ]; then echo "already: $ID → $TO"; exit 0; fi
    if [ -n "$cur" ] && [ "$REBIND" = 1 ]; then
      # 재결속(prj3#Issue1341) — 레거시 fbotreq-… anchor 를 결정 Req 로만 옮긴다. 원래 값은 anchor_prev 에 남겨 요청 짝(회신·종결 연동)을 잃지 않는다
      case "$cur" in fbotreq-?*) ;; *) die "--rebind 는 fbotreq-… anchor 만 옮긴다: $ID → $cur (덮지 않는다)" ;; esac
      case "$TO" in prj[0-9A-Za-z]*#Req[0-9]*) ;; *) die "--rebind 대상은 prj<N>#Req<M> 만 허용: '$TO'" ;; esac
      jupd "$F" --arg a "$TO" --arg prev "$cur" --arg ts "$NOW_ISO" --arg by "${BY:-unknown}" \
        '.anchor_prev=$prev | .anchor=$a | .anchor_ts=$ts | .anchor_by=$by'
      echo "anchor: $ID → $TO (rebind, prev=$cur)"
      exit 0
    fi
    [ -z "$cur" ] || die "이미 다른 anchor: $ID → $cur (덮지 않는다)"
    jupd "$F" --arg a "$TO" --arg ts "$NOW_ISO" --arg by "${BY:-unknown}" '.anchor=$a | .anchor_ts=$ts | .anchor_by=$by'
    echo "anchor: $ID → $TO"
    ;;

  card)
    # 결정 카드 구조(title·ask·options) 보강 (prj3#Issue1341) — 구조 없이 올라간 레거시 [컨펌] 을 hub 카드·묶음 폼이 그릴 수 있게 한다.
    #   enqueue 와 같은 검증(title 1~64자·ask 1~140자·options 0~4개 {label,recommended?})을 쓰고, **이미 title 이 있으면 덮지 않는다**
    [ -n "$CARD_TITLE" ] && [ -n "$CARD_ASK" ] || die "card 는 --title 과 --ask 가 짝으로 필요하다"
    case "$F" in "$QDONE"/*) die "종결된 항목은 card 대상 아님: $ID" ;; esac
    "$JQ" -en --arg v "$CARD_TITLE" '$v | (gsub("^\\s+|\\s+$"; "") | length) > 0 and length <= 64' >/dev/null 2>&1 \
      || die "--title 은 1~64자여야 한다 (받음: $("$JQ" -en --arg v "$CARD_TITLE" '$v|length')자)"
    "$JQ" -en --arg v "$CARD_ASK" '$v | (gsub("^\\s+|\\s+$"; "") | length) > 0 and length <= 140' >/dev/null 2>&1 \
      || die "--ask 는 1~140자여야 한다 (받음: $("$JQ" -en --arg v "$CARD_ASK" '$v|length')자)"
    OPTS_NORM='[]'
    if [ -n "$CARD_OPTS_SET" ]; then
      OPTS_NORM=$(printf '%s' "$CARD_OPTS" | "$JQ" -ce '
        if type != "array" then error("array") else . end
        | if length > 4 then error("count") else . end
        | map(if type != "object" then error("item")
              elif ((.label // null) | type) != "string" or (.label | gsub("^\\s+|\\s+$"; "") | length) == 0 then error("label")
              elif (has("recommended") and (.recommended | type) != "boolean") then error("rec")
              else {label: .label, recommended: (.recommended // false)} end)
        | if (map(select(.recommended)) | length) > 1 then error("recommended") else . end' 2>&1) \
        || die "--options 는 {label, recommended?} 객체의 JSON 배열(0~4개, label 필수·비어 있지 않음, recommended 최대 1개)이어야 한다 (받음: ${CARD_OPTS:0:80})"
    fi
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    [ -f "$F" ] || die "락 대기 중 종결됨: $ID"
    if [ -n "$("$JQ" -r '.title // ""' "$F")" ]; then echo "already: $ID (title 있음 — 덮지 않는다)"; exit 0; fi
    jupd "$F" --arg t "$CARD_TITLE" --arg a "$CARD_ASK" --argjson o "$OPTS_NORM" '.title=$t | .ask=$a | .options=$o'
    echo "card: $ID ← $CARD_TITLE (options ${#CARD_OPTS}B)"
    ;;

  need)
    # 🙋 사람 몫 (Issue770 원인 ⑥) — 산문에 묻히던 «사람이 해야 할 것» 을 필드로 올린다.
    #   접두로 종류를 가른다: decide: = 결정 · act: = 사람의 물리 행동. 접두가 없으면 거부한다 —
    #   hub 가 결정과 행동을 다른 버튼으로 받기 때문이다.
    [ -n "$TEXT" ] || die "need 는 --text \"decide:<결정>\" 또는 \"act:<행동>\" 필요"
    case "$TEXT" in
      decide:?*|act:?*) ;;
      *) die "need 항목은 decide: 또는 act: 로 시작해야 한다 (받음: '$TEXT')" ;;
    esac
    case "$F" in "$QDONE"/*) die "종결된 항목은 need 대상 아님: $ID" ;; esac
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg t "$(oneline "$TEXT")" --arg ts "$NOW_ISO" '
      .needs_human = ((.needs_human // []) | if any(.[]; . == $t) then . else . + [$t] end)
      | .needs_human_ts = $ts'
    echo "needs_human: $ID ← $(oneline "$TEXT") ($("$JQ" -r '.needs_human | length' "$F")건)"
    ;;

  need-done)
    # 사람 몫 해소 — 목록에서 빼고 이력(needs_human_done)에 남긴다. hub 의 «개별 승인» 클릭이 여기로 온다.
    case "$F" in "$QDONE"/*) die "종결된 항목은 need-done 대상 아님: $ID" ;; esac
    [ -n "$IDX$TEXT" ] || die "need-done 은 --index N(1부터) 또는 --text \"<항목>\" 필요"
    case "$IDX" in ''|*[!0-9]*) [ -z "$IDX" ] || die "--index 는 1 이상의 정수" ;; esac
    item=$("$JQ" -r --arg i "${IDX:-0}" --arg t "$TEXT" '
      (.needs_human // []) as $n
      | if ($i|tonumber) > 0 then ($n[($i|tonumber) - 1] // empty) else ($n | map(select(. == $t)) | .[0] // empty) end' "$F")
    [ -n "$item" ] || die "해당 사람 몫 없음: $ID (${IDX:+index $IDX}${TEXT:+'$TEXT'}) — 목록: $("$JQ" -c '.needs_human // []' "$F")"
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg it "$item" --arg ts "$NOW_ISO" --arg by "${BY:-unknown}" '
      .needs_human = ((.needs_human // []) | map(select(. != $it)))
      | .needs_human_done = ((.needs_human_done // []) + [{item: $it, ts: $ts, by: $by}])
      | if (.needs_human | length) == 0 then del(.needs_human) else . end'
    echo "need-done: $ID ← $item (남은 사람 몫 $("$JQ" -r '(.needs_human // []) | length' "$F")건)"
    ;;

  launch)
    # 즉시 기동 (Issue770 원인 ② — «[진행] 을 눌러도 대상 prj 에서 아무것도 시작되지 않는다»).
    #   hub [진행] 순서 계약: start ACK → aoa-mq-tick.sh --consume-only(승인 기록) → 이 명령.
    #   판정·프롬프트·HR 게이트·spawn 은 tick 7.8 과 **같은 lib 한 벌**이다 — 둘이 갈라지면
    #   «자동으로는 뜨는데 눌러서는 안 뜬다» 가 된다. 7.8 과 다른 것은 셋뿐이다:
    #     ① 경과 임계 없음(대기 0h) ② 게이트 키가 다르다 — 7.8 은 allow_wip_autostart(무인, 기본 닫음),
    #        여기는 allow_start_launch(사람 클릭, 기본 열림) ③ 재클릭 쿨다운(start_launch_cooldown_mins)
    #   wake_count·woken_at 은 **공유**한다 — 사람이 띄운 직후 7.8 이 또 띄우지 않게.
    case "$F" in "$QDONE"/*) refuse "종결된 항목은 launch 대상 아님: $ID" ;; esac
    [ "$(pol allow_start_launch true)" = true ] || refuse "launch 잠금 — policy allow_start_launch=false ($MQ_DIR/policy.yml)"
    { IFS= read -r l_st; IFS= read -r l_msg1; IFS= read -r l_appr; IFS= read -r l_tgt; IFS= read -r l_src
      IFS= read -r l_need; IFS= read -r l_woke; IFS= read -r l_cnt; } < <("$JQ" -r '
        (.status // ""), ((.message // "") | gsub("[\n\r]"; " ")), (.approved_ts // ""), (.target // ""),
        ((.source // "") | gsub("[\n\r]"; " ")), ((.needs_human // []) | join(" / ") | gsub("[\n\r]"; " ")),
        (.woken_at // ""), ((.wake_count // 0) | tostring)' "$F")
    [ "$l_st" = in_progress ] || refuse "launch 는 in_progress 항목만 (현재 status=$l_st) — hub [진행](start) 으로 착수 승인한 뒤 부른다: $ID"
    if aoa_mq_launch_blocked "$l_msg1" "$l_appr"; then
      refuse "[컨펌] 항목인데 승인 기록(approved_ts)이 없다 — hub /mq 에서 [진행] 을 다시 눌러 착수 승인을 기록한 뒤 기동한다: $ID"
    fi
    if [ -n "$l_woke" ] && [ "$FORCE" = 0 ]; then
      cd_min=$(pol start_launch_cooldown_mins 10); case "$cd_min" in ''|*[!0-9]*) cd_min=10 ;; esac
      l_ep=$(iso_epoch "$l_woke"); case "$l_ep" in ''|*[!0-9]*) l_ep=0 ;; esac
      if [ "$l_ep" -gt 0 ] && [ $(( $(/bin/date +%s) - l_ep )) -lt $(( cd_min * 60 )) ]; then
        refuse "방금 기동됨($l_woke, 쿨다운 ${cd_min}분) — 중복 기동 방지. 그래도 띄우려면 --force: $ID"
      fi
    fi
    aoa_mq_target "$l_tgt" "$l_msg1" "$l_src"
    [ -n "$MQ_T_CWD" ] && [ -d "$MQ_T_CWD" ] \
      || refuse "대상 경로 없음(${MQ_T_PRJ:-미상}/${MQ_T_VIA}: ${MQ_T_CWD:-매핑 없음}) — 이 머신에서 기동할 곳이 없다: $ID"
    aoa_mq_claude_bin || die "claude 실행 실패(PATH·설치 확인): $MQ_CLAUDE_BIN"
    l_prompt=$(aoa_mq_prompt start "$ID" "$("$JQ" -r '.message // ""' "$F")" "$l_src" 0 "$l_need")
    if [ "$DRY" = 1 ]; then
      printf 'dry-run: %s → 대상 %s (%s) cwd=%s · bin=%s · wake_count=%s\n' "$ID" "${MQ_T_PRJ:-미상}" "$MQ_T_VIA" "$MQ_T_CWD" "$MQ_CLAUDE_BIN" "$l_cnt"
      printf -- '--- prompt ---\n%s\n' "$l_prompt"
      exit 0
    fi
    # HR 게이트 — fail-closed (부재·거부·오류면 띄우지 않는다). 판정 로직은 게이트에만 있다
    aoa_mq_hr_gate "$MQ_DIR/exec.log"; l_g=$?
    [ "$l_g" -eq 2 ] && refuse "HR 게이트 부재(fail-closed) — 기동 안 함: $ID"
    [ "$l_g" -ne 0 ] && refuse "HR 게이트 거부·오류(fail-closed) — 기동 안 함: $ID ($MQ_DIR/exec.log)"
    aoa_mq_spawn "$MQ_T_CWD" "$ID" "$l_prompt" "$MQ_DIR/exec.log" "$("$JQ" -r '.message // ""' "$F")" || die "spawn 실패(cwd=$MQ_T_CWD): $ID"   # Issue863_7
    aoa_mq_lock_acquire "${AOA_MQ_LOCK_WAIT:-10}"
    jupd "$F" --arg ts "$NOW_ISO" '.woken_at=$ts | .wake_count=((.wake_count // 0) + 1) | .woken_by="launch"'
    # tick.log 에도 남긴다 — 무인 기동(7.8)과 같은 자리에서 «누가 언제 띄웠나» 를 되짚게
    printf '%s %s\n' "$NOW_ISO" "launch(사람 클릭 즉시 기동): $ID → ${MQ_T_PRJ:-미상}/${MQ_T_VIA} cwd=$MQ_T_CWD bin=$MQ_CLAUDE_BIN" >> "$MQ_DIR/tick.log"
    echo "launched: $ID → ${MQ_T_PRJ:-미상} (${MQ_T_VIA}) cwd=$MQ_T_CWD"
    ;;

  *) die "알 수 없는 하위명령: $CMD (claim|note|result|release|show|wait|resume|need|need-done|target|retarget|subject|launch)" ;;
esac
