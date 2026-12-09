#!/usr/bin/env bash
# aoa-mq-handoff.sh — aoa-mq handoff(응답 스냅샷) 소비자 CLI (prj5 prj3#Issue25)
#
# ⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): 본 script 는 aoa-mq(prj3) 전용 handoff 소비 도구.
#   글로벌 SCAR — 실행체 소유는 prj3(~/.claude). cwd ≠ ~/.claude 면 즉시 수정 금지 →
#   ~/.claude/Issue.md 이슈 등록 후 처리 (rules/global-scar-change-rules.md).
#   설계 SSOT: ~/.claude/_doc_arch/aoa-mq.md "응답 액션 모델 — handoff". 규약: mcp/aoa-mq/aoa-mq.md
#
# 배경: tick 은 headless 라 "확인(confirm)" ACK 후 실제 작업을 실행하지 못하고
#   handoff/<id>.json 에 응답 스냅샷만 남긴다. 소비자가 없어 14건이 무기한 적체(2026-07-05~).
#   본 스크립트가 그 소비 규약(열람 → 처리 → 소비 / 보류 .hold)을 실행 가능한 형태로 제공한다.
#
# 사용법:
#   aoa-mq-handoff.sh                      # = list — 미소비 handoff 목록 (기본)
#   aoa-mq-handoff.sh list [--json]        # 목록 (--json = 원본 배열 출력)
#   aoa-mq-handoff.sh show <id>            # 단건 상세 JSON
#   aoa-mq-handoff.sh done <id> [--note "..."]   # 처리 완료 → z_consumed/ 이관(목록에서 제거)
#   aoa-mq-handoff.sh hold <id> [--note "..."]   # 보류 → <id>.json.hold rename (목록에서 제외)
#   aoa-mq-handoff.sh unhold <id>          # 보류 해제 (.hold → .json)
#   aoa-mq-handoff.sh count                # 미소비 건수만 출력 (hook·tick 용, 숫자 1줄)
#   aoa-mq-handoff.sh promote <id> [--note "..."] [--dry-run]   # 승격 → 대상 prj Request.md 📥 접수 Req<N> — 없으면 fallback (prj3#Issue26 · Issue1096 · Issue1261)
#   aoa-mq-handoff.sh promote-stale [--days N] [--dry-run]      # stale 초과분 일괄 승격 (tick 용, prj3#Issue26)
#   aoa-mq-handoff.sh audit [--restore]    # 승격분이 대상 장부(Request.md · 옛 Issue.md)에 아직 있는지 감사 (유실분 재등록)
#   aoa-mq-handoff.sh audit --dismiss <id> --note "..."         # 유실분 무효 판정 종결 (감사 대상 제외, prj3#Issue504)
#
# 보장: 큐 queue/ 는 건드리지 않음 — handoff/ 하위 읽기·이동 + queue_done/<id>.json 에 실행 역참조
#   `execution{state: consumed|promoted, ts, to}` 만 되적는다(prj3#Issue1184 — «확정» 이 응답인지 실행인지 가르는 유일한 표식).
#   삭제 대신 z_consumed/ 이관(감사 추적 보존). silent 실패 금지 — 오류는 stderr + exit≠0.
#
# 승격(promote) 규약 (prj3#Issue26 — F1 "고립 우편함" 해소):
#   handoff/ 는 어떤 워크플로우에도 편입되지 않은 우편함이라 아무도 열지 않는다. 승격은 그 항목을
#   사람이 매일 보는 곳(대상 prj 업무 접수대장 Request.md)으로 옮겨 유실을 막는다.
#   · handoff 는 시스템 변경이 아니라 남이 맡긴 업무다 — Issue.md 가 아니라 Request.md 로 간다 (prj3#Issue1096)
#   · 대상 해석: source(`claude@<basename>`) → ~/_git/___pm/Projects.md 경로 basename 매칭.
#     못 찾으면 AOA_MQ_CWD(미설정 시 ~/.claude) 의 Request.md 로 fallback (유실 금지 — 조용한 drop 없음)
#   · 삽입 위치: `# 📥 접수` 섹션 말미에 `## Req<N>:` 블록. 번호는 `issue-tx --file Request.md alloc`
#     원자 발급 — 종전(🌱 이슈후보, 번호 없음)의 «headless 채번 충돌» 우려는 alloc 락이 해소한다
#   · Request.md 가 없으면 만들지 않는다 — fallback Request.md 에 «원 대상» 을 적어 접수, fallback 도 없으면 실패(미소비) (prj3#Issue1261)
#   · Request.md 는 제품 repo git 이력 밖이다(2026-10-15 사용자 결정) — 접수할 때 대상 repo `.gitignore` 에
#     `Request.md`·`_doc_work/request_OLD.md` 가 없으면 덧붙인다. 커밋하지 않는다
#   · 승격 후 handoff 는 z_consumed/ 이관 (promoted_to = `<경로> 📥 접수 Req<N>` · consumed_note 기록)
#   · audit 는 옛 형식(`<경로> 🌱 이슈후보 <n>`) 레코드도 계속 읽는다

set -u

# 경로 계약 (prj3#Issue450) — env 가 정식 설정. 미설정 시 제품 중립 기본.
MQ_DIR="${AOA_MQ_DIR:-$HOME/.claude/data/aoa/mq}"
HANDOFF="$MQ_DIR/handoff"
CONSUMED="$HANDOFF/z_consumed"
QDONE="$MQ_DIR/queue_done"

die() { echo "aoa-mq-handoff ERROR: $*" >&2; exit 1; }
JQ=$(command -v jq || echo /usr/bin/jq)
# BSD 고정 (tick.sh 와 동일 규약) — brew coreutils 가 PATH 앞에 오면 -f 포맷 의미가 달라짐
DATE=/bin/date
STAT=/usr/bin/stat
[ -x "$JQ" ] || die "jq 미설치 — brew install jq"
[ -d "$HANDOFF" ] || die "handoff 디렉토리 없음: $HANDOFF"

NOW_ISO=$("$DATE" '+%Y-%m-%dT%H:%M:%S')
NOW_EPOCH=$("$DATE" +%s)

# ── 승격 대상 action 판정 (prj3#Issue674) ─────────────────────────────
# handoff 는 **모든 종결에 기록**된다 — "소비 안 되면 정보성 로그로 남음"
# (_doc_arch/aoa-mq.md §handoff). 그런데 promote-stale 은 action 을 보지 않고
# 3일 지난 파일을 전부 승격해, 후속 행동이 없는 종결까지 이슈후보를 채웠다.
# 실측 3건 모두 그랬다: post_executed 2(셸이 이미 spawn 됨) · dismissed 1(사용자가 드롭).
#
# ⚠️ 승격 자체를 없애지 않는다 — 승격은 Issue26 의 F1 "고립 우편함" 해소책이고,
#    잡아야 할 것은 **미소비 confirmed**(확인했는데 아무도 안 이어받은 건)다.
#    가르는 기준은 「오래됐는가」가 아니라 **「누가 이어받아야 하는가」**.
# ⚠️ 미지 action 의 기본은 **승격(fail-open)** 이다. 이 경로의 목적이 유실 방지이므로
#    모르는 것을 조용히 버리는 방향은 취지에 반한다. 종결 상태는 늘어나 왔다
#    (post_delegated·post_executed 가 Issue20 에서 추가됐다) — 다음에 또 늘면
#    **기본이 어느 쪽인가**가 결함을 가른다.
POLICY="$MQ_DIR/policy.yml"
pol() { # $1=key $2=default — tick.sh 와 동일 규약(값 단일 지점을 복제하지 않기 위해 형태 일치)
  local v
  v=$(grep -E "^[[:space:]]*$1:" "$POLICY" 2>/dev/null | head -1 \
      | sed -E 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//')
  printf '%s' "${v:-$2}"
}

# 후속 행동이 없는 종결 — 승격하지 않고 "승격 대상 아님"으로 조용히 이관한다.
# 유실이 아니므로 레코드는 z_consumed 에 남기고 사유를 적는다.
NO_FOLLOWUP_ACTIONS="$(pol handoff_no_followup_actions 'post_executed,dismissed')"

needs_followup() { # $1=파일 → 0=승격 대상 / 1=대상 아님
  local a; a=$("$JQ" -r '.action // ""' "$1" 2>/dev/null)
  [ -n "$a" ] || return 0                     # action 부재 = 미지 → fail-open(승격)
  case ",$NO_FOLLOWUP_ACTIONS," in
    *",$a,"*) return 1 ;;
    *)        return 0 ;;                     # 미지 action 도 여기로 → fail-open(승격)
  esac
}

# 승격 없이 z_consumed 로 이관 (사유 기록). audit --restore 가 되살리지 않도록
# promoted_to 를 비워 두고 consumed_note 에 판정 근거를 남긴다.
consume_no_promote() { # $1=파일 $2=dry(1|0) → stdout 요약 1줄
  local f="$1" dry="${2:-0}" id a base tmp
  id=$("$JQ" -r '.id' "$f"); a=$("$JQ" -r '.action // "-"' "$f")
  if [ "$dry" = "1" ]; then
    echo "DRY-SKIP $id (action=$a · 후속 행동 없음 → 승격 대상 아님)"
    return 0
  fi
  mkdir -p "$CONSUMED"
  base=$(basename "$f"); tmp="$f.tmp.$$"
  if "$JQ" --arg ts "$NOW_ISO" --arg a "$a" \
      '. + {consumed_ts:$ts, promoted_to:null,
            consumed_note:("승격 대상 아님 — action=" + $a + " 은 후속 행동이 없다 (prj3#Issue674)")}' \
      "$f" > "$tmp" 2>/dev/null; then
    mv "$tmp" "$CONSUMED/$base"; rm -f "$f"
  else
    rm -f "$tmp"; die "jq 갱신 실패 — 이관 중단: $base"
  fi
  echo "이관 $id (action=$a · 승격 대상 아님)"
}

# 미소비 파일 목록 (오래된 순). .hold / z_consumed 는 제외
pending_files() {
  find "$HANDOFF" -maxdepth 1 -type f -name '*.json' 2>/dev/null | sort
}

age_days() { # $1=file → 경과 일수
  local m; m=$("$STAT" -f %m "$1" 2>/dev/null || echo "$NOW_EPOCH")
  echo $(( (NOW_EPOCH - m) / 86400 ))
}

mark_execution() { # $1=id $2=state(consumed|promoted) [$3=to] — queue_done/<id>.json 에 실행 역참조 (prj3#Issue1184)
  # 왜: 큐의 confirmed 는 «응답이 있었다» 까지만이다. 세션이 소비했는지·접수대장으로 승격만 됐는지가
  #   큐 쪽에 없어서, 승격 8건이 confirmed 로 남은 채 접수대장 4건이 3주 넘게 미처리였다(zarxiv P10 §5.3).
  #   원 항목이 없으면(옛 종결·수동 정리) 경고만 — handoff 소비 자체를 막을 이유는 아니다.
  local id="$1" st="$2" to="${3:-}" f="$QDONE/$1.json" tmp
  [ -f "$f" ] || { echo "⚠️ queue_done 원 항목 없음 — execution 미기록: $id" >&2; return 0; }
  tmp="$f.tmp.$$"
  if "$JQ" --arg st "$st" --arg ts "$NOW_ISO" --arg to "$to" \
      '.execution = ({state:$st, ts:$ts} + (if $to=="" then {} else {to:$to} end))' "$f" > "$tmp" 2>/dev/null; then
    mv "$tmp" "$f"
  else
    rm -f "$tmp"; echo "⚠️ execution 기록 실패(jq): $id" >&2
  fi
}

resolve() { # $1=id → 파일 경로 (없으면 die)
  local id="$1" f="$HANDOFF/$1.json"
  [ -f "$f" ] || f="$HANDOFF/$1"
  [ -f "$f" ] || die "handoff 없음: $id (목록은 'aoa-mq-handoff.sh list')"
  printf '%s' "$f"
}

# ── 승격 (promote) 지원 (prj3#Issue26) ──────────────────────────────────
PROJECTS_MD="$HOME/_git/___pm/Projects.md"
# 해석 실패 시 최후 착지점 — 유실 금지가 목적이므로 반드시 실재하는 곳이어야 한다.
#   대상 repo 에 Request.md 가 없을 때도 여기로 온다 — 접수대장은 사용자 허락 없이 만들지 않는다 (prj3#Issue1261)
FALLBACK_REQ="${AOA_MQ_CWD:-$HOME/.claude}/Request.md"
# 채번 도구 — 이 스크립트가 사는 SCAR 트리 기준(HOME 을 바꿔도 같은 도구를 쓴다)
SCAR_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ISSUE_TX="$SCAR_ROOT/sh/issue-tx.py"

target_request_md() { # $1=source → 대상 Request.md 경로 (해석 실패 시 fallback) — «의도한» 경로라 파일이 없을 수 있다. 실제 접수 경로는 resolve_request_md 가 정한다(Issue1261)
  local src="$1" cand path
  cand="${src#claude@}"                       # claude@social → social
  [ -n "$cand" ] || { printf '%s' "$FALLBACK_REQ"; return; }
  if [ -f "$PROJECTS_MD" ]; then
    case "$cand" in
      prj[0-9]*)
        # 사람이 지정한 source (ex: prj1-issue258-hold) → 앞머리 prj<N> 을 id 칸으로 해석
        pn=$(printf '%s' "$cand" | sed -E 's/^prj([0-9]+).*/\1/')
        path=$(awk -F'|' -v n="$pn" '
          /^\|/ { i = $2; gsub(/ /, "", i)
                  if (i == n) { p = $6; gsub(/[` ]/, "", p); if (p != "") { print p; exit } } }' "$PROJECTS_MD")
        ;;
    esac
    # Projects.md 표의 경로 칸(백틱 래핑)에서 basename 이 cand 와 일치하는 행을 찾는다
    [ -n "${path:-}" ] || path=$(awk -F'|' -v c="$cand" '
      /^\|/ {
        p = $6; gsub(/[` ]/, "", p)
        if (p == "") next
        n = split(p, a, "/")
        if (a[n] == c) { print p; exit }
      }' "$PROJECTS_MD")
  fi
  if [ -n "${path:-}" ]; then
    path="${path/#\~/$HOME}"
    [ -d "$path" ] && { printf '%s' "$path/Request.md"; return; }
  fi
  printf '%s' "$FALLBACK_REQ"
}

# 접수대장은 사용자 허락 없이 만들지 않는다 (prj3#Issue1261 — 구 ensure_request_md 의 양식 생성 제거).
#   대상 repo 에 Request.md 가 없으면 fallback 으로 받고, 원 대상은 헤더 `요청:` 에 남긴다(조용한 drop 금지)
resolve_request_md() { # $1=의도한 Request.md → stdout 실제 접수 경로
  if [ -f "$1" ]; then printf '%s' "$1"; else printf '%s' "$FALLBACK_REQ"; fi
}
request_src_note() { # $1=요청 출처 $2=의도 경로 $3=실제 경로 → stdout 헤더 `요청:` 값
  if [ "$2" = "$3" ]; then printf '%s' "$1"
  else printf '%s · 원 대상 %s (Request.md 없음 — 사용자 허락 시 이관)' "$1" "$(dirname "$2")"; fi
}
require_request_md() { # $1=Request.md 경로 — 없으면 실패(만들지 않는다)
  [ -f "$1" ] && return 0
  echo "Request.md 없음: $1 — 접수대장은 사용자 허락 없이 만들지 않는다 (prj3#Issue1261)" >&2
  return 1
}

# 대상 repo 가 Request.md·request_OLD.md 를 무시하게 한다 — 제품 이력에 운영 접수가 섞이지 않게 (Issue1096 결정)
#   git repo 가 아니면 할 일 없음. 이미 무시되면(전역 excludes·상위 패턴 포함) 건드리지 않는다
ensure_request_ignored() { # $1=Request.md 경로
  local d pat
  d=$(dirname "$1")
  git -C "$d" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0
  for pat in Request.md _doc_work/request_OLD.md; do
    git -C "$d" check-ignore -q "$pat" 2>/dev/null && continue
    [ -s "$d/.gitignore" ] && [ -n "$(tail -c1 "$d/.gitignore")" ] && echo >> "$d/.gitignore"
    printf '%s\n' "/$pat" >> "$d/.gitignore"
  done
}

# `# 📥 접수` 섹션 말미에 `## Req<N>:` 블록 — 번호는 issue-tx alloc (prj3#Issue1096).
# 섹션이 없으면 실패 — 임의 섹션 신설 금지(대상 파일 구조를 헤집지 않음). 채번 전에 섹션부터 확인한다.
append_request() { # $1=Request.md $2=제목 1줄 $3=요청 출처 $4=handoff id → stdout 번호
  local p="$1" n
  require_request_md "$p" || return 1
  ensure_request_ignored "$p"
  grep -q '^# 📥 접수' "$p" || { echo "📥 접수 섹션 없음: $p" >&2; return 3; }
  n=$(python3 "$ISSUE_TX" --file "$p" alloc) || return 1
  REQ_MD="$p" REQ_N="$n" REQ_TITLE="$2" REQ_SRC="$3" REQ_ID="$4" REQ_DAY="$("$DATE" +%Y.%m.%d)" python3 - <<'PY' || return 1
import os, sys
e = os.environ
p = e["REQ_MD"]
lines = open(p, encoding="utf-8").read().split("\n")
start = next((i for i, l in enumerate(lines) if l.strip().startswith("# 📥 접수")), None)
if start is None:
    sys.stderr.write("📥 접수 섹션 없음: %s\n" % p); sys.exit(3)
end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("# ")), len(lines))
ins = end
while ins > start + 1 and lines[ins - 1].strip() == "":
    ins -= 1
block = ["", "## Req%s: %s (접수: %s, 요청: %s · handoff %s)" % (e["REQ_N"], e["REQ_TITLE"], e["REQ_DAY"], e["REQ_SRC"], e["REQ_ID"]),
         "* 요청: aoa-mq handoff 승격 — 전문은 `~/.claude/data/aoa/mq/handoff/z_consumed/%s.json`" % e["REQ_ID"]]
if ins < len(lines) and lines[ins].strip() != "":
    block.append("")
lines[ins:ins] = block
open(p, "w", encoding="utf-8").write("\n".join(lines))
PY
  printf '%s' "$n"
}

# 접수 제목 1줄 — promote_one 과 audit --restore 가 같은 문구를 쓴다
request_title() { # $1=파일 → `[mq] <요지>`
  local msg
  msg=$("$JQ" -r '.message | gsub("\n"; " ") | if length > 150 then .[0:150] + "…" else . end' "$1")
  printf '[mq] %s' "$msg"
}

promote_one() { # $1=파일 $2=note $3=dry(1|0) → stdout 요약 1줄
  local f="$1" note="${2:-}" dry="${3:-0}" id src intended target line num base
  id=$("$JQ" -r '.id' "$f"); src=$("$JQ" -r '.source // "-"' "$f")
  intended=$(target_request_md "$src")
  target=$(resolve_request_md "$intended")
  if [ "$dry" = "1" ]; then
    echo "DRY $id → $target$([ "$target" != "$intended" ] && printf ' (원 대상 %s — Request.md 없음)' "$intended")"
    return 0
  fi
  num=$(append_request "$target" "$(request_title "$f")" "$(request_src_note "$src" "$intended" "$target")" "$id") \
    || die "Request.md 접수 실패: $id → $target"
  # 도착 검증 (prj3#Issue26 후속): append 성공 보고를 믿지 않고 대상 파일에서 marker 를 되읽는다.
  # 실패 시 handoff 를 소비하지 않고 중단 — 도착 못 한 항목을 z_consumed 로 치우면 조용한 유실이 된다
  grep -Fq "handoff $id" "$target" \
    || die "승격 도착 검증 실패: $id → $target (marker 부재) — handoff 미소비 유지"
  mkdir -p "$CONSUMED"
  base=$(basename "$f")
  tmp="$f.tmp.$$"
  if "$JQ" --arg ts "$NOW_ISO" --arg to "$target" --arg n "$num" --arg note "$note" \
      '. + {consumed_ts:$ts, promoted_to:($to + " 📥 접수 Req" + $n),
            consumed_note:(if $note=="" then "prj3#Issue26 승격" else $note end)}' \
      "$f" > "$tmp" 2>/dev/null; then
    mv "$tmp" "$CONSUMED/$base"; rm -f "$f"
  else
    rm -f "$tmp"; die "jq 갱신 실패 — 승격 기록 중단: $base"
  fi
  mark_execution "$id" promoted "$target 📥 접수 Req$num"
  echo "승격 $id → $target (📥 접수 Req$num)"
}

CMD="${1:-list}"; [ $# -gt 0 ] && shift

case "$CMD" in
  count)
    pending_files | wc -l | tr -d ' '
    ;;

  list)
    if [ "${1:-}" = "--json" ]; then
      printf '['
      first=1
      while IFS= read -r f; do
        [ -n "$f" ] || continue
        [ "$first" = 1 ] || printf ','
        first=0
        "$JQ" -c '.' "$f"
      done < <(pending_files)
      printf ']\n'
      exit 0
    fi
    n=$(pending_files | wc -l | tr -d ' ')
    if [ "$n" = 0 ]; then
      echo "미소비 handoff 없음 — 전건 처리 완료"
      hold_n=$(find "$HANDOFF" -maxdepth 1 -type f -name '*.hold' 2>/dev/null | wc -l | tr -d ' ')
      [ "$hold_n" != 0 ] && echo "(보류 ${hold_n}건 — 'aoa-mq-handoff.sh unhold <id>' 로 복귀)"
      exit 0
    fi
    echo "미소비 handoff ${n}건 (오래된 순):"
    echo
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      d=$(age_days "$f")
      # 진행 3종(Issue643)은 **있는 항목만** 덧붙인다 — 소비자가 "이미 무엇을 했는지" 를 보고
      # 같은 일을 다시 하지 않게 하는 것이 스냅샷에 실은 이유다. 없는 항목은 종전 4줄 그대로.
      "$JQ" -r --arg d "$d" '
        "── \(.id)  [\(.action)]  \($d)일 경과",
        "   메시지: \(.message)",
        "   출처: \(.source // "-")   ACK: \(.ack_ts // "-")",
        (if .claimed_by then "   집은 주체: \(.claimed_by)" else empty end),
        (if .progress   then "   진행: \(.progress)"       else empty end),
        (if .result     then "   결과: \(.result)"         else empty end),
        (if .on_response then "   on_response: \(.on_response | tostring)" else empty end),
        ""' "$f"
    done < <(pending_files)
    hold_n=$(find "$HANDOFF" -maxdepth 1 -type f -name '*.hold' 2>/dev/null | wc -l | tr -d ' ')
    [ "$hold_n" != 0 ] && echo "보류(.hold) ${hold_n}건 별도 존재"
    echo "처리 완료: aoa-mq-handoff.sh done <id> [--note \"...\"]"
    ;;

  show)
    id="${1:-}"; [ -n "$id" ] || die "show 는 <id> 필요"
    "$JQ" '.' "$(resolve "$id")"
    ;;

  done)
    id="${1:-}"; [ -n "$id" ] || die "done 은 <id> 필요"; shift
    note=""
    [ "${1:-}" = "--note" ] && { note="${2:-}"; shift 2; }
    f=$(resolve "$id")
    mkdir -p "$CONSUMED"
    base=$(basename "$f")
    tmp="$f.tmp.$$"
    if "$JQ" --arg ts "$NOW_ISO" --arg note "$note" \
        '. + {consumed_ts:$ts, consumed_note:(if $note=="" then null else $note end)}' \
        "$f" > "$tmp" 2>/dev/null; then
      mv "$tmp" "$CONSUMED/$base"
      rm -f "$f"
    else
      rm -f "$tmp"; die "jq 갱신 실패 — 이관 중단: $base"
    fi
    mark_execution "${base%.json}" consumed
    echo "소비 완료 → $CONSUMED/$base"
    echo "잔여 미소비: $(pending_files | wc -l | tr -d ' ')건"
    ;;

  hold)
    id="${1:-}"; [ -n "$id" ] || die "hold 는 <id> 필요"; shift
    note=""
    [ "${1:-}" = "--note" ] && { note="${2:-}"; shift 2; }
    f=$(resolve "$id")
    tmp="$f.tmp.$$"
    if "$JQ" --arg ts "$NOW_ISO" --arg note "$note" \
        '. + {hold_ts:$ts, hold_note:(if $note=="" then null else $note end)}' \
        "$f" > "$tmp" 2>/dev/null; then
      mv "$tmp" "$f.hold"
      rm -f "$f"
    else
      rm -f "$tmp"; die "jq 갱신 실패 — hold 중단: $(basename "$f")"
    fi
    echo "보류 → $f.hold (복귀: aoa-mq-handoff.sh unhold $id)"
    ;;

  unhold)
    id="${1:-}"; [ -n "$id" ] || die "unhold 는 <id> 필요"
    h="$HANDOFF/$id.json.hold"
    [ -f "$h" ] || die "보류 파일 없음: $h"
    mv "$h" "$HANDOFF/$id.json"
    echo "보류 해제 → $HANDOFF/$id.json"
    ;;

  promote)
    id="${1:-}"; [ -n "$id" ] || die "promote 는 <id> 필요"; shift
    note=""; dry=0
    while [ $# -gt 0 ]; do
      case "$1" in
        --note)    note="${2:-}"; shift 2 ;;
        --dry-run) dry=1; shift ;;
        *) die "promote: 알 수 없는 인자 $1" ;;
      esac
    done
    promote_one "$(resolve "$id")" "$note" "$dry"
    [ "$dry" = 1 ] || echo "잔여 미소비: $(pending_files | wc -l | tr -d ' ')건"
    ;;

  promote-stale)
    days=3; dry=0
    while [ $# -gt 0 ]; do
      case "$1" in
        --days)    days="${2:-3}"; shift 2 ;;
        --dry-run) dry=1; shift ;;
        *) die "promote-stale: 알 수 없는 인자 $1" ;;
      esac
    done
    n=0; skipped=0
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      # action 으로 먼저 거른다 (prj3#Issue674) — 후속 행동이 없는 종결은 이슈후보를
      # 채우지 않고 사유와 함께 이관한다
      if needs_followup "$f"; then
        promote_one "$f" "stale ${days}일 초과 자동 승격 (prj3#Issue26)" "$dry" || true
        n=$((n+1))
      else
        consume_no_promote "$f" "$dry" || true
        skipped=$((skipped+1))
      fi
    done < <(find "$HANDOFF" -maxdepth 1 -type f -name '*.json' -mtime +"$days" 2>/dev/null | sort)
    if [ "$n" = 0 ] && [ "$skipped" = 0 ]; then
      echo "stale(${days}일 초과) handoff 없음 — 승격 대상 0건"
    else
      echo "승격 ${n}건 · 이관 ${skipped}건(후속 행동 없음) 완료 (stale ${days}일 초과). 잔여 미소비: $(pending_files | wc -l | tr -d ' ')건"
    fi
    ;;

  audit)
    # 승격 사후 감사 (prj3#Issue26 후속 · 판정 2단화 prj3#Issue504).
    # 승격분은 타 repo 의 uncommitted 작업본이라, 다른 세션이 stale 사본으로 덮어쓰면 조용히 사라진다
    # (2026-07-20 social 3건 실제 소실).
    #
    # ⚠️ 마커 부재 ≠ 유실 (prj3#Issue504) — 이슈후보 줄은 정식 이슈로 승격되거나 불필요 판정되면
    #   지워지는 것이 정상이다(issue-g 규칙4). 1단계(마커 grep)만으로는 그 정상 경로와
    #   덮어쓰기 유실이 구분되지 않아 2026-09-01 실측에서 16건 중 10건이 오탐이었다.
    #   2단계 판별: 대상 repo git 이력에 그 마커가 **한 번이라도 커밋된 적 있으면 소비된 것**이다.
    #   덮어쓰기 유실은 append 가 커밋 전에 사라지므로 이력에 흔적이 남지 않는다.
    # --restore 는 유실(lost)분만 대상 디렉터리 Request.md 로 재접수한다 — 소비분을 되살리면 장부가 오염된다.
    #   옛 Issue.md 승격분도 Issue.md 로 되돌리지 않는다(Issue1098).
    restore=0; dismiss_id=""; dismiss_note=""
    while [ $# -gt 0 ]; do
      case "$1" in
        --restore) restore=1; shift ;;
        --dismiss) dismiss_id="${2:-}"; [ -n "$dismiss_id" ] || die "audit --dismiss: id 누락"; shift 2 ;;
        --note)    dismiss_note="${2:-}"; shift 2 ;;
        *) die "audit: 알 수 없는 인자 $1" ;;
      esac
    done
    # 무효 판정 종결 (prj3#Issue504) — 유실은 사실이나 대상 이슈가 취소·완료됐거나 요구 기능이
    # 이미 구현되어 재등록이 무의미한 건을 닫는다. 없으면 같은 경고가 매 tick 영구 반복된다.
    if [ -n "$dismiss_id" ]; then
      dcf="$CONSUMED/$dismiss_id.json"
      [ -f "$dcf" ] || die "audit --dismiss: 레코드 없음 — $dcf"
      [ -n "$dismiss_note" ] || die "audit --dismiss: --note 필수 (무효 판정 근거를 남긴다)"
      tmpf="$dcf.tmp.$$"
      "$JQ" --arg n "$dismiss_note" --arg t "$(date +%Y-%m-%dT%H:%M:%S)" \
        '.audit_dismissed = {note:$n, ts:$t}' "$dcf" > "$tmpf" \
        || { rm -f "$tmpf"; die "audit --dismiss: jq 실패 — $dismiss_id"; }
      mv "$tmpf" "$dcf"
      echo "⊘ $dismiss_id  무효 판정 종결 — $dismiss_note"
      exit 0
    fi
    [ -d "$CONSUMED" ] || die "z_consumed 디렉토리 없음: $CONSUMED"
    okc=0      # 정상 잔존 — 대상 장부(Request.md · 옛 Issue.md)에 마커 그대로
    used=0     # 소비 완료 — 마커는 없으나 request_OLD.md 보관 · (옛 Issue.md) git 이력에 존재
    lost=0     # 유실 — 마커도 이력도 없음 (덮어쓰기 의심)
    undet=0    # 판정 불가 — 대상이 git repo 가 아니거나 파일 부재
    dism=0     # 무효 판정 종결 — 유실이나 재등록 무의미 (--dismiss 로 닫음)
    fixed=0
    while IFS= read -r cf; do
      [ -n "$cf" ] || continue
      pt=$("$JQ" -r '.promoted_to // empty' "$cf")
      [ -n "$pt" ] || continue                       # 일반 소비(done)분은 감사 대상 아님
      if [ "$("$JQ" -r '.audit_dismissed.note // empty' "$cf")" != "" ]; then
        dism=$((dism+1)); continue                   # 무효 판정 종결분 (prj3#Issue504)
      fi
      id=$("$JQ" -r '.id' "$cf")
      case "$pt" in                                  # 경로만 — 새 "…/Request.md 📥 접수 Req3" · 옛 "…/Issue.md 🌱 이슈후보 3"
        *" 📥 접수 "*) tgt="${pt% 📥 접수 *}" ;;
        *)             tgt="${pt% 🌱 이슈후보 *}" ;;
      esac
      if [ ! -f "$tgt" ]; then
        echo "⚠ $id  판정 불가 — 대상 파일 없음: $tgt"; undet=$((undet+1)); continue
      fi
      if grep -Fq "handoff $id" "$tgt"; then
        okc=$((okc+1)); continue
      fi
      # 2단계(Request.md) — git 이력 밖이라 보관 파일로 판별한다 (Issue1096 결정).
      #   Req 블록은 지워지지 않고 완료·반려 섹션 → `_doc_work/request_OLD.md` 로만 옮겨 간다
      if [ "$(basename "$tgt")" = "Request.md" ]; then
        if grep -Fq "handoff $id" "$(dirname "$tgt")/_doc_work/request_OLD.md" 2>/dev/null; then
          used=$((used+1)); continue                 # 보관됨 → 정상 소비
        fi
      else
      # 2단계(옛 Issue.md 승격분) — git 이력 판별
      repo=$(dirname "$tgt")
      if ! git -C "$repo" rev-parse --git-dir >/dev/null 2>&1; then
        echo "⚠ $id  판정 불가 — 마커 부재이나 대상이 git repo 아님: $tgt"; undet=$((undet+1)); continue
      fi
      hits=$(git -C "$repo" log -S "handoff $id" --oneline -- "$(basename "$tgt")" 2>/dev/null | wc -l | tr -d ' ')
      if [ "${hits:-0}" -gt 0 ]; then
        used=$((used+1)); continue                   # 커밋된 적 있음 → 정상 소비
      fi
      fi
      lost=$((lost+1))
      if [ "$restore" = 1 ]; then
        # 재접수는 언제나 Request.md — 옛 `Issue.md 🌱 이슈후보` 승격분도 같은 디렉터리 Request.md 로 간다
        #   (Issue1098 · 업무는 Issue.md 에 두지 않는다 — Issue1096 경계). 옛 위치는 migrated_from 에 남긴다
        #   그 디렉터리에 Request.md 가 없으면 만들지 않고 fallback 으로 (prj3#Issue1261)
        rq0="$(dirname "$tgt")/Request.md"; rq=$(resolve_request_md "$rq0")
        n=$(append_request "$rq" "$(request_title "$cf")" "$(request_src_note "$("$JQ" -r '.source // "-"' "$cf")" "$rq0" "$rq")" "$id") \
          || { echo "✗ $id  재등록 실패: $rq" >&2; continue; }
        grep -Fq "handoff $id" "$rq" \
          || { echo "✗ $id  재등록 후에도 marker 부재: $rq" >&2; continue; }
        tmpf="$cf.tmp.$$"
        "$JQ" --arg pt "$rq 📥 접수 Req$n" --arg old "$pt" --arg t "$(date +%Y-%m-%dT%H:%M:%S)" \
          '(if $old != $pt and (.migrated_from // "") == "" and ($old | test(" 🌱 이슈후보 ")) then .migrated_from = $old else . end)
           | .promoted_to = $pt | .audit_restored = $t' "$cf" > "$tmpf" \
          || { rm -f "$tmpf"; echo "✗ $id  레코드 갱신 실패: $cf" >&2; continue; }
        mv "$tmpf" "$cf"
        echo "↺ $id  재접수 → $rq (📥 접수 Req$n)"; fixed=$((fixed+1))
      else
        echo "✗ $id  유실 (마커·보관(request_OLD)/git 이력 모두 부재): $tgt"
      fi
    done < <(find "$CONSUMED" -maxdepth 1 -type f -name '*.json' 2>/dev/null | sort)
    summary="승격 감사: 잔존 ${okc}건 · 소비 ${used}건 · 유실 ${lost}건 · 무효종결 ${dism}건 · 판정불가 ${undet}건"
    if [ "$restore" = 1 ]; then
      echo "$summary → 재등록 ${fixed}건"
      [ "$fixed" = "$lost" ] || exit 1
    elif [ "$lost" = 0 ]; then
      echo "$summary — 유실 없음"
    else
      echo "$summary (복구: audit --restore — 유실분만 재등록 / 무의미분: audit --dismiss <id> --note \"...\")"
      exit 1
    fi
    ;;

  *)
    die "알 수 없는 하위명령: $CMD (list|show|done|hold|unhold|count|promote|promote-stale|audit)"
    ;;
esac
