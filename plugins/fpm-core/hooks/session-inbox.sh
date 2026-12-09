#!/usr/bin/env bash
# session-inbox.sh — 세션 간 pull 통신 수신부 (dispatch-userpromptsubmit.sh 의 자식), F3-1
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# 발동: 미수신 메시지가 있거나 aoa-mq 미종결 큐가 있을 때(F3-2 읽기 트리거).
#   메시지는 주입 후 read/ 이동, 큐는 건수만 알리고 조회·처리는 MCP 도구가 한다.
#   큐 안내는 aoa-mq MCP **등록 여부에 따라 분기**한다(Issue366 축B) — 아래 "등록 판정" 절 참조.
#   진행 중 항목은 **대상 prj 세션에만** 본문 주입·claim, 나머지는 1줄(Issue770). ⏳ 대기 항목은 세지 않는다.
# no-op: inbox 부재 · 미수신 0건 · 큐 0건(또는 대기뿐) → 무출력 exit 0
#
# 왜 (감사 v1.0.3 문제 3 · M1):
#   종전 세션 간 통신은 **push**(tmux send-keys)였다. 받는 쪽 TUI 에 키를 쑤셔 넣는 방식이라
#   ① 비tmux·IDE 세션에 닿지 않고 ② 상대가 입력 중이면 깨지고 ③ 전달 여부를 알 수 없다.
#   → **pull** 로 뒤집는다. 발신자는 파일만 놓고, 수신자가 자기 턴에 스스로 확인한다.
#
# ⚠️ 2026-08-15 정정 (Issue399) — **위 ①②③ 은 하네스 `SendMessage` 가 전부 해소했다.**
#   실측: 비tmux 세션에 도달 · enqueue 후 다음 도구 라운드에 드레인(입력 파손 없음) ·
#   `success`+`msg_id` 반환. 즉 *"push 가 안 되니 pull 로"* 라는 **본 hook 의 존재 근거는 소멸**했다.
#   그렇다고 이 hook 이 무용은 아니다 — 역할이 **둘로 갈렸다**:
#     ⑴ **aoa-mq 큐 안내** 🟢 유효 — 큐는 *저장 계층*이라 메시징으로 대체되지 않는다.
#        예약(`--due`)·영속 ACK 는 발신 세션이 죽어도 남아야 하므로 파일이 정답이다.
#     ⑵ **메시지 폴백** 🟡 — 수신자가 메시징에 안 잡히는 경우(세션 목록 밖·죽은 뒤 도착분).
#        ⚠️ 자동 전환은 **없다** — 메시지 유실을 발신자가 감지할 수 없으므로(적대 검토 ②)
#        폴백은 "사람이 선택하는 경로"이지 런타임이 알아서 내려오는 길이 아니다.
#   설계 정본: _doc_arch/session-delegation.md "제3채널" 절
#
# ⚠️ 배선을 새로 만들지 않는다 — 디스패처(F2-1)의 **자식 1줄**로 편입한다.
#   UserPromptSubmit 은 매 프롬프트 차단 경로이고 예산(200ms)이 걸려 있다.
#   그리고 디스패처에 얹히는 순간 **매 프롬프트가 곧 읽기 트리거**가 되어
#   ◆P3 가 지적한 "누가 큐를 확인시키나" 문제가 구조적으로 풀린다.
#
# 원자적 쓰기 규약 (◆P2 — 이게 없으면 pull 이 push 보다 유실률이 높다):
#   발신은 반드시 `.tmp` 에 **완전히 기록한 뒤 mv** 한다(같은 파일시스템 내 rename = 원자적).
#   수신측은 `*.json` 만 읽고 `.tmp` 는 스캔에서 제외하므로 반쯤 쓰인 메시지를 볼 수 없다.
#   발신 도구: hooks/session-send.sh (직접 파일을 만들지 말 것)

set -u

INBOX_ROOT="${SESSION_INBOX_ROOT:-$HOME/.claude/.session-inbox}"
# 주입구는 **테스트 전용**(기본값이 운영 경로) — `SESSION_INBOX_ROOT` 와 같은 취지.
#   큐 넛지가 cwd 무관하게 발동하도록 고친 뒤로는(아래) 스모크의 no-op 픽스처에서도 출력이 난다.
#   조기 exit 로 덮으면 비용 측정이 왜곡되므로, **빈 큐를 물려 실제 코드 경로를 그대로 타게** 한다.
# 경로 계약 (Issue450) — env 가 정식 설정. 미설정 시 제품 중립 기본(prj5 미클론 머신 대응).
MQ_Q="${AOA_MQ_QUEUE:-${AOA_MQ_DIR:-$HOME/.claude/data/aoa/mq}/queue}"

# 무비용 가드 — **두 기능 중 어느 쪽도 해당 없으면** 여기서 끝 (대부분의 턴).
#   ⚠️ 종전엔 `[ -d "$INBOX_ROOT" ]` 하나로 끊었는데, 이 hook 은 **수신함과 큐 넛지 두 가지**를
#   한다. 수신함 쪽 가드가 큐 넛지까지 막아 버리는 구조였다(Issue366 축B 사후 감사 발견).
[ -d "$INBOX_ROOT" ] || [ -d "$MQ_Q" ] || exit 0

# Issue702: 관측기(observer-loop.sh)의 분석용 headless `claude -p` 는 수신자가 아니다.
#   그 세션도 UserPromptSubmit 을 타므로 종전엔 in_progress 항목의 `claimed_by` 를 선착순으로
#   가져갔다 → hub /mq «집은 주체» 가 대화창 없는 세션을 가리켜 클릭하면 빈 채팅이 떴다.
#   메시지를 read/ 로 소비하거나 작업 지시를 받아서도 안 되므로 hook 전체를 건너뛴다.
#   판정 신호는 관측기가 자식에 명시로 세우는 ECC_SKIP_OBSERVE=1 하나다(entrypoint 는 부모
#   IDE 세션 값이 상속돼 headless 판정에 못 쓴다 — 실측 claude-vscode).
[ "${ECC_SKIP_OBSERVE:-}" = "1" ] && exit 0

_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }   # Issue1252 — Windows 의 /dev/stdin 열기 실패 대비(lib 단일 지점 · Issue1250 후속)
hook_read_stdin input
# shellcheck source=/dev/null
. "$_HSD/hook-input.sh"   # Issue1254 — 자기 위치 상대(플러그인 전용 설치에는 $HOME/.claude/hooks 가 없다)
hook_input_parse "$input"

# Issue1076 ② — 이 세션의 prj 는 **기동 cwd** 로 판정한다. hook 입력 `cwd` 는 세션의 «현재 cwd» 라
#   Bash `cd ~/.claude` 뒤엔 그 경로가 온다 → 타 prj 세션이 prj3 항목을 집고(실례 20261010-125210-001 ·
#   claimed_by=session:73e8a7b4 fTyping) 남의 수신함을 소비했다. 기동 cwd 는 하네스가 남기는 세션 파일
#   (`sessions/<pid>.json` — sessionId 일치, 여럿이면 최신)에 있다. 없으면 종전대로 HOOK_CWD.
#   셸 내장만 쓴다(read·[[ =~ ]] — fork 0, UPS 예산 200ms).
_launch_cwd=""
if [ -n "${HOOK_SESSION_ID:-}" ]; then
  _sd="${CLAUDE_SESSIONS_DIR:-$HOME/.claude/sessions}"
  _sbest=""; _sbj=""
  for _sf in "$_sd"/*.json; do
    [ -f "$_sf" ] || continue
    _sj=""; IFS= read -r -d '' _sj < "$_sf"
    [[ $_sj =~ \"sessionId\"[[:space:]]*:[[:space:]]*\"([^\"]*)\" ]] || continue
    [ "${BASH_REMATCH[1]}" = "$HOOK_SESSION_ID" ] || continue
    if [ -z "$_sbest" ] || [ "$_sf" -nt "$_sbest" ]; then _sbest="$_sf"; _sbj="$_sj"; fi
  done
  if [ -n "$_sbest" ] && [[ $_sbj =~ \"cwd\"[[:space:]]*:[[:space:]]*\"([^\"]*)\" ]] && [ -d "${BASH_REMATCH[1]}" ]; then
    _launch_cwd="${BASH_REMATCH[1]}"
  fi
fi
cwd="${_launch_cwd:-${HOOK_CWD:-$PWD}}"
# 수신함 키 = cwd 해시. 프로젝트 경로가 곧 주소다(세션 id 는 매번 바뀌어 주소가 될 수 없다)
key=$(printf '%s' "$cwd" | /sbin/md5 -q 2>/dev/null || printf '%s' "$cwd" | md5sum 2>/dev/null | cut -d' ' -f1)
key="${key:0:8}"
BOX="$INBOX_ROOT/$key"

# ⚠️ 박스 부재가 **hook 전체의 종료 조건이면 안 된다**(사후 감사 실측):
#   박스는 현재 전 시스템에 2개뿐인데, 종전 코드는 `[ -d "$BOX" ] || exit 0` 를 큐 판정보다
#   앞에 둬서 **나머지 모든 프로젝트에서 큐 넛지가 통째로 죽어 있었다**. 미종결 5건이 며칠간
#   방치된 데에는 이것도 한몫한다 — "매 프롬프트가 곧 읽기 트리거"라는 F3-2 설계가
#   `~/.claude` 등 박스 보유 프로젝트에서만 성립하고 있었다.
#   재현: 같은 5건 큐로 `cwd=$HOME/.claude` → 넛지 출력 · `cwd=/tmp` → 출력 0.
msgs=""
if [ -d "$BOX" ]; then
  # `.tmp` 는 제외 — 기록 중인 파일이다
  msgs=$(find "$BOX" -maxdepth 1 -name '*.json' -not -name '*.tmp' 2>/dev/null | sort)
fi

# ── aoa-mq 미종결 큐 넛지 (F3-2 읽기 트리거) ────────────────────────────
# ⚠️ **있을 때만** 발화한다. 큐가 비면 문자열조차 만들지 않는다(무비용 no-op — glob 판정은 셸 내장).
#   폴링(tick 1h 게이트 + 사람이 대시보드를 열어야 함)을 대체하는 것이 목적이므로
#   여기서 개수만 세고, 실제 조회·처리는 Claude 가 MCP 도구로 한다.
# MQ_Q 는 상단에서 이미 정의된다(무비용 가드가 함께 쓴다) — 두 벌로 두면 갈라진다
#
# ── 큐 스캔은 **jq 1회** (Issue770) ─────────────────────────────────
#   종전: find·wc(2 fork) + grep -l(1) + 진행 항목마다 jq 5회 — 항목이 늘수록 UPS 예산(200ms)을 먹었다.
#   지금: awk 로 파일 경계(RS 0x1e)를 찍어 jq 한 번에 넘기고, 파일마다 `try fromjson` 으로 격리한다 —
#   jq 에 파일을 나열하면 **깨진 파일 하나에서 나머지를 전부 버린다**(실측 2026-09-28). 필드 구분은 0x1f —
#   탭은 IFS 공백류라 빈 필드가 접혀 열이 밀린다.
AOA_MQ_HOME="${AOA_MQ_HOME:-$HOME/.claude/mcp/aoa-mq}"   # helper·lib 위치 — 테스트는 사본을 물린다
mq_n=0; mq_resv=0; mq_wait=0; mq_stale=0; mq_olddec=0; mq_rows=""
# 만료 정책 (Issue1256) — policy.yml 의 expire(off 면 분류 끔)·expire_alert_days·expire_stale_days. 셸 내장 read 만
#   쓴다(fork 0). 파일·키가 없으면 기본 1일/7일. 오래됨은 «할 일» 수에서 분리해 따로 센다
_ex_ad=1; _ex_sd=7; _ex_off=0
if [ -r "${MQ_Q%/queue}/policy.yml" ]; then
  while IFS= read -r _pl || [ -n "$_pl" ]; do
    case "$_pl" in
      expire:*)            _pv="${_pl#expire:}"; _pv="${_pv%%#*}"; _pv="${_pv//[[:space:]]/}"; [ "$_pv" = off ] && _ex_off=1 ;;
      expire_alert_days:*) _pv="${_pl#expire_alert_days:}"; _pv="${_pv%%#*}"; _pv="${_pv//[[:space:]]/}"; case "$_pv" in ''|*[!0-9]*) ;; *) _ex_ad="$_pv" ;; esac ;;
      expire_stale_days:*) _pv="${_pl#expire_stale_days:}"; _pv="${_pv%%#*}"; _pv="${_pv//[[:space:]]/}"; case "$_pv" in ''|*[!0-9]*) ;; *) _ex_sd="$_pv" ;; esac ;;
    esac
  done < "${MQ_Q%/queue}/policy.yml"
fi
[ "$_ex_off" = 1 ] && { _ex_ad=0; _ex_sd=0; }
if [ -d "$MQ_Q" ]; then
  set -- "$MQ_Q"/*.json
  if [ -e "$1" ]; then
    mq_rows=$(awk 'FNR==1{printf "%c", 30} {print}' "$@" 2>/dev/null | jq -Rrs --argjson ad "$_ex_ad" --argjson sd "$_ex_sd" '
      # aoa-mq-lib.sh AOA_MQ_JQ_CLASS와 같은 분류 규칙(Issue1046).
      def mq_class($now): if .status=="waiting" then "wait" elif .status=="watching" or (.status=="pending" and ((.due_ts // "") > $now)) then "reserved" else "action" end;
      # aoa-mq-lib.sh AOA_MQ_JQ_EXPIRE 와 같은 정의(Issue1256) — 한쪽만 고치면 test-aoa-mq-expire.sh 가 잡는다.
      def mq_ts: (. // "") | tostring | .[0:19] | (if length==10 then .+"T09:00:00" elif length==16 then .+":00" else . end) | (try (.+"Z" | fromdateiso8601) catch null); def mq_expire($now; $ad; $sd): ($now | mq_ts) as $n | (.message // "") as $m | (($m | contains("[컨펌]")) or ($m | contains("[사람]")) or ((.needs_human // []) | if type=="array" then length > 0 elif type=="string" then length > 0 else false end)) as $dec | ([((.merged // [])[]? | .ts?), .created_ts] | map(mq_ts) | map(select(. != null)) | max) as $touch | (.due_ts | mq_ts) as $due | (.status // "") as $st | (($st == "due") or ($st == "pending" and $due != null and $n != null and $due <= $n)) as $open | if $n == null then "fresh" elif $dec then (if ($open or $st == "done_unacked") and $sd > 0 and (($due // $touch) != null) and ($n - ($due // $touch)) >= ($sd * 86400) then "old_decision" else "fresh" end) elif .type == "alert" and $st == "done_unacked" then (if $ad > 0 and $touch != null and ($n - $touch) >= ($ad * 86400) then "auto_ack" else "fresh" end) elif .type == "scheduled" and $open and $sd > 0 and $due != null and ($n - $due) >= ($sd * 86400) then "stale" else "fresh" end;
      def mq_bucket($now): mq_class($now) as $c | if $c == "action" then (mq_expire($now; $ad; $sd) as $e | if $e == "stale" or $e == "auto_ack" then "stale" elif $e == "old_decision" then "olddec" else "action" end) else $c end;
      (now | strflocaltime("%Y-%m-%dT%H:%M:%S")) as $now
      | split("\u001e")[] | select(length > 0) | (try fromjson catch null) | select(type == "object")
      | [ mq_bucket($now), (.status // ""), (.id // ""), (.target // ""), (.subject_prj // ""), ((.source // "-") | tostring),
          (.claimed_by // ""), (.progress // ""), ((.needs_human // []) | join(" / ")),
          (.approved_ts // ""), ((.message // "") | .[0:400]) ]
      | map(tostring | gsub("[\u001f\t\n\r]"; " ")) | join("\u001f")' 2>/dev/null)
  fi
  set --
fi
# ── 진행 중(in_progress) 항목 — Issue424 ────────────────────────
# hub /mq 의 [진행] 이 세운 표식을 여기서 **작업 지시로** 옮긴다. tick 은 headless 라
# 스스로 실행하지 못하므로(aoa-mq-handoff.sh 주석) 착수는 이 넛지를 거쳐 세션이 집는 것이
# 유일한 경로다(즉시 기동은 helper `launch` — Issue770). 건수만 세지 않고 **본문을 싣는 이유** —
# 세션이 그것을 읽고 바로 시작해야 하며, 건수만 보면 다시 조회하는 왕복이 하나 더 든다.
#
# 🔑 **대상 prj 만 본문을 받는다** (Issue770 원인 ③) — 종전엔 전 세션에 방송하고 먼저 본 세션이
#   claim 을 가져갔다(실례 ⓑ: prj16 [컨펌] 을 prj1 세션이 집고 cwd≠prj16 이라 «결정 대기» 로 교착).
#   판정은 lib 단일 지점 — 대상(aoa_mq_target)·내 prj(aoa_mq_project_of_cwd, 가장 긴 접두).
#   · 대상 == 내 prj → 본문 + claim · 대상이 다른 prj → «다른 prj 진행 중 N건» 1줄
#   · 대상 미상 → **종전대로** 본문 + claim(유실 방지 — 설계 문서 «소비처 정책» 표)
#   · lib 부재(부분 배포) → 전부 종전대로
# ⏳ waiting 은 여기 오지 않는다 — status 가 in_progress 인 것만 본다(실례 ⓐ 의 틀린 «할 일» 주입).
MQ_WIP=""
_wip_rows=""
if [ -n "$mq_rows" ]; then
  while IFS=$'\x1f' read -r _class _st _rest; do
    case "$_class" in
      action) mq_n=$((mq_n+1)) ;;
      olddec) mq_n=$((mq_n+1)); mq_olddec=$((mq_olddec+1)) ;;   # 오래된 결정은 할 일에 남긴다 — 사람 결정이 조용히 사라지면 안 된다
      stale) mq_stale=$((mq_stale+1)) ;;                         # 오래됨은 할 일 수에서 분리(Issue1256)
      reserved) mq_resv=$((mq_resv+1)) ;;
      wait) mq_wait=$((mq_wait+1)) ;;
    esac
    [ "$_st" = in_progress ] && _wip_rows="${_wip_rows}${_rest}"$'\n'
  done <<< "$mq_rows"
fi
# Issue757 K ⓐ — [진행] 은 **사람의 작업 지시**다. *"인간의 지시를 받는 것은 총괄과 팀장 뿐"* —
#   관리직(카탈로그 `nonexec` — 총괄·팀장)이 아닌 봇 몸체(워커·인사·발굴)에는 주입도 claim 도 하지 않는다.
#   판정 원천은 fbot-org.is_nonexec 와 같은 카탈로그 속성이다. 이 hook 은 매 프롬프트 차단 경로(200ms)라
#   python 을 띄우지 않고 원장 role + 카탈로그 줄을 직접 읽는다. 재료가 없으면(대장에 없는 FBOT_ID·DB·
#   카탈로그 부재) 종전대로 둔다 — 가드가 정상 세션의 지시를 막는 피해가 더 크다.
#   판정 단일 지점 — [진행] 주입과 Request 📥 알림(Issue1282)이 함께 쓴다. 결과는 1회만 구한다.
_nx_cache=""
_nx_is_worker() {   # 0 = 워커(비관리직) 봇 몸체 → 사람 지시·착수 신호를 싣지 않는다
  if [ -z "$_nx_cache" ]; then
    _nx_cache=1
    if [ -n "${FBOT_ID:-}" ] && command -v sqlite3 >/dev/null 2>&1; then
      _nx_db="${AOA_MEMORY_DIR:-$HOME/.claude/data/aoa}/registry.db"
      _nx_cat="${FBOT_CATALOG:-$HOME/.claude/data/fbot/icons/catalog.yml}"
      if [ -f "$_nx_db" ] && [ -f "$_nx_cat" ]; then
        _q="'"; _nx_fidq="${FBOT_ID//$_q/$_q$_q}"   # rep 무따옴표(bash 3.2, Issue1265)
        _nx_role=$(sqlite3 "$_nx_db" "SELECT role FROM bot WHERE bot_id='$_nx_fidq'" 2>/dev/null)
        if [ -n "$_nx_role" ] && ! grep -qE "^${_nx_role}:.*[[:space:]]nonexec=true([[:space:]]|$)" "$_nx_cat"; then
          _nx_cache=0
        fi
      fi
    fi
  fi
  [ "$_nx_cache" = 0 ]
}
if [ -n "$_wip_rows" ] && _nx_is_worker; then
  _wip_rows=""
fi
if [ -n "$_wip_rows" ]; then
  _lib_ok=0
  if [ -r "$AOA_MQ_HOME/aoa-mq-lib.sh" ]; then
    # shellcheck source=/dev/null
    . "$AOA_MQ_HOME/aoa-mq-lib.sh" && _lib_ok=1
  fi
  [ "$_lib_ok" = 1 ] && aoa_mq_project_of_cwd "$cwd"

  # 집은 주체 표기 — 봇 결속 세션이면 bot_id, 아니면 세션 sid. 둘 다 없으면 세우지 않는다
  #   (주체 미상을 기록하면 "누가 집었나" 가 답이 아니라 노이즈가 된다).
  me=""
  if [ -n "${FBOT_ID:-}" ]; then me="bot:$FBOT_ID"
  elif [ -n "${HOOK_SESSION_ID:-}" ]; then me="session:$HOOK_SESSION_ID"; fi

  wip_n=0; relay_n=0; other_n=0; other_prj=""; _items=""; _relay_items=""; _wip_src=""
  while IFS=$'\x1f' read -r wid wtgt wsubj wsrc wclaim wprog wneed wappr wmsg; do
    [ -n "$wid" ] || continue
    wlabel="대상 미상"
    if [ "$_lib_ok" = 1 ]; then
      aoa_mq_target "$wtgt" "$wmsg" "$wsrc"
      if [ "$MQ_T_RESOLVED" = 1 ]; then
        if [ "$MQ_T_CWD" != "$MQ_C_CWD" ]; then
          other_n=$((other_n+1))
          case " $other_prj " in *" $MQ_T_PRJ "*) ;; *) other_prj="${other_prj:+$other_prj }$MQ_T_PRJ" ;; esac
          continue
        fi
        wlabel="$MQ_T_PRJ"
      fi
    fi
    # Issue1076 ① — 대상은 이 prj 인데 주제 prj(subject_prj, Issue1060_1)가 다르면 «결정 중계».
    #   총괄 [컨펌] 은 target=prj3 으로 오지만 실행·종결은 주제 prj 몫이다 — 실행 지시를 실으면
    #   prj3 세션 보고의 «남은 일» 에 남의 prj 일이 쌓인다. 대상 판정이 서야(resolved) 가른다.
    _relay=0
    if [ -n "$wsubj" ] && [ "$wlabel" != "대상 미상" ] && [ "${wsubj#prj}" != "${wlabel#prj}" ]; then _relay=1; fi
    if [ "$_relay" = 1 ]; then relay_n=$((relay_n+1)); else wip_n=$((wip_n+1)); fi
    _wip_src="${_wip_src}${wid}|${wlabel}|${wsubj}|${wprog}|${wneed}|${wappr}|${wmsg}"$'\n'   # 지문 재료 — claim 표기는 제외(턴마다 변함)

    # ⚠️ 여기가 `claimed_by` 를 세우는 **유일한 지점**이다(Issue643 기록 단일화). 세우는 자리는
    #   "세션이 이 항목을 실제로 보는 순간" 뿐 — 이제는 **대상 prj 세션이 보는 순간**이다(Issue770).
    if [ -z "$wclaim" ] && [ -n "$me" ]; then
      # 백그라운드 + 짧은 락 대기 — 이 hook 은 **매 프롬프트 차단 경로**(예산 200ms)다.
      #   tick 이 락을 쥔 순간에 동기 호출하면 사용자 입력이 그만큼 멎는다. claim 은 한 턴
      #   늦게 찍혀도 무해하므로(표식이지 잠금이 아니다) 기다리지 않고 던진다.
      AOA_MQ_LOCK_WAIT=3 nohup bash "$AOA_MQ_HOME/aoa-mq-progress.sh" \
        claim "$wid" --by "$me" >/dev/null 2>&1 &
      wclaim="$me (기록 중)"
    fi

    wmeta=""
    [ -n "$wclaim" ] && wmeta="
    · 집은 주체: ${wclaim}"
    [ -n "$wprog" ] && wmeta="${wmeta}
    · 진행: ${wprog}"
    [ -n "$wneed" ] && wmeta="${wmeta}
    · 🙋 사람 몫(needs_human — 사람 차례): ${wneed}"
    if [ "$_lib_ok" = 1 ] && aoa_mq_launch_blocked "$wmsg" "$wappr"; then
      wmeta="${wmeta}
    · ⚠️ [컨펌] 인데 승인 기록 없음(Issue770 이전 착수) — 착수 전 사용자 확인. hub /mq 에서 [진행] 을 다시 누르면 승인이 기록된다"
    fi
    if [ "$_relay" = 1 ]; then
      _relay_items="${_relay_items}
* **${wid}** (${wsrc} · ${wlabel} → 주제 ${wsubj}): ${wmsg}${wmeta}
    · 회신 경로 없을 때 넘기기: \`bash ~/.claude/mcp/aoa-mq/aoa-mq-progress.sh retarget ${wid} --to ${wsubj}\`"
    else
      _items="${_items}
* **${wid}** (${wsrc} · ${wlabel}): ${wmsg}${wmeta}"
    fi
  done <<< "$_wip_rows"

  if [ "$wip_n" -gt 0 ]; then
    MQ_WIP="## 🔨 aoa-mq 진행 중 ${wip_n}건 — 사용자가 착수를 승인한 작업(이 prj 대상)

아래는 사용자가 hub \`/mq\` 에서 **[진행]** 을 눌러 **착수 승인**한 항목이다. 지금 이 세션이 수행할 일로 삼는다.
**사용자가 [진행]으로 착수 승인함 — 세션 가능 단계는 수행, 비가역 단계(게시·제출·배포·타 repo 커밋)는 \`needs_human\` 에 올리고 멈춘다. 되묻지 않는다.**
끝나면 \`aoa_mq_ack\` 로 \`confirmed\` 종결하거나, 사용자가 \`/mq\` 에서 [완료] 를 누른다.
${_items}

진행·결과를 **남겨야 보인다**(Issue643) — 중간 메모는 \`aoa_mq_progress\`(progress), 결과는 종결 시 \`aoa_mq_ack\` 의 \`result\` 로 남긴다.
**사람의 결정·행동이 필요하면 산문으로 적고 턴을 끝내지 않는다** — 대화 중이면 AskUserQuestion, 아니면 \`aoa_mq_progress\` 의 \`needs_human\`(\`decide:…\` 결정 · \`act:…\` 사람 행동)으로 기록한다(Issue770).
외부 조건을 기다려야 하면 진행 중으로 두지 말고 \`aoa_mq_progress\` 의 \`wait_for\`·\`recheck\` 로 ⏳ 대기 전환한다.
(MCP 인자가 없으면 \`bash ~/.claude/mcp/aoa-mq/aoa-mq-progress.sh need <id> --text \"decide:…\"\` · \`… wait <id> --for \"<조건>\" --recheck +1d\`)
집은 주체가 나와 다르면 다른 세션이 보고 있다는 표시일 뿐 착수를 막지 않는다(잠금 아님)."
  fi
  if [ "$relay_n" -gt 0 ]; then
    MQ_WIP="${MQ_WIP:+$MQ_WIP

}## 🙋 aoa-mq 결정 중계 ${relay_n}건 — 대상은 이 prj, 주제는 다른 prj (Issue1076)

이 세션 몫은 **사람 결정을 받아 기록하는 것까지**다. 결정 뒤 실행·주제 prj 문서 종결은 주제 prj 세션 몫이라 이 세션 보고의 «남은 일» 로 잡지 않는다.
* 결정 받기: 대화 중이면 AskUserQuestion, 아니면 \`aoa_mq_progress\` 의 \`needs_human\`(\`decide:…\`)
* 결정 기록: 항목에 \`anchor\`(결정 Req)가 있으면 \`python3 ~/.claude/mcp/aoa-mq/aoa-mq-decide.py decide <anchor> --result \"<사람 결정 원문>\" [--status done|rejected]\` 한 번으로 Req ✅·요청 회신·mq 종결을 한다(\`aoa_mq_ack\` 로 따로 닫으면 Req 가 열려 남는다). anchor 가 없는 항목만 \`aoa_mq_ack\` 의 \`result\` 에 결정 원문 — 실행은 상신 경로(총괄 → 원 요청 prj 회신)로 주제 prj 가 한다
* 상신 회신 경로가 없는 항목(사람·세션이 직접 올린 것)만 항목별 \`retarget\` 명령으로 주제 prj 에 넘긴다 — 그 prj 세션이 실행 본문으로 받는다
* 예외: 사용자가 이 세션에서 실행까지 명시 지시하면 수행하고 \`aoa_mq_ack\` 의 \`result\` 에 남긴다
${_relay_items}"
  fi
  if [ "$other_n" -gt 0 ]; then
    MQ_WIP="${MQ_WIP:+$MQ_WIP

}* 🔀 다른 prj 진행 중 ${other_n}건(${other_prj}) — 그 prj 세션이 집는다. 이 세션 몫 아님(조회: \`aoa_mq_list\`)"
  fi
fi

# ── 진행 중 본문 지문 1회 (Issue979_4) ─────────────────────────
# MQ_WIP 본문(1.5KB+)은 세션 끝까지 모든 호출에서 재독된다. 같은 세션에 같은 항목·상태(본문 지문)면
# 2턴째부터 1줄 유지 표기. 항목·진행·승인 상태가 바뀌면 본문이 달라 전문. compact 직후엔
# nudge-state-reset.sh 가 상태를 지워 전문. 세션 id 가 없으면 종전대로 매번. 셸 내장+cksum 1회뿐
if [ -n "$MQ_WIP" ] && [ -n "${HOOK_SESSION_ID:-}" ]; then
  _wip_seen="${SESSION_NUDGE_STATE:-${TMPDIR:-/tmp}/claude-mq-nudge}/wip/${HOOK_SESSION_ID}"
  _wip_sig=$(printf '%s|%s|%s' "$_wip_src" "${other_n:-0}" "${other_prj:-}" | cksum)
  _wip_prev=""
  [ -f "$_wip_seen" ] && IFS= read -r _wip_prev < "$_wip_seen"
  if [ "$_wip_prev" = "$_wip_sig" ]; then
    _relay_note=""; [ "${relay_n:-0}" -gt 0 ] && _relay_note=" · 결정 중계 ${relay_n}건"
    MQ_WIP="## 🔨 aoa-mq 진행 중 ${wip_n:-0}건${_relay_note} 유지 — 본문은 앞서 주입됨(변동 없음). 조회: \`aoa_mq_list\`"
  else
    [ -d "${_wip_seen%/*}" ] || mkdir -p "${_wip_seen%/*}"
    printf '%s\n' "$_wip_sig" > "$_wip_seen"
  fi
fi

MQ_NUDGE=""
# 예약·대기 항목은 할 일로 세지 않는다 — 날짜·재확인 시각 전엔 별도 표기만 한다(Issue1046).
_mq_wait_note=""
if [ $(( ${mq_resv:-0} + ${mq_wait:-0} )) -gt 0 ]; then
  _mq_wait_note=" (예약 ${mq_resv}건 · ⏳ 대기 ${mq_wait}건 별도 — 날짜·재확인 시각이 오면 tick 이 다시 올린다)"
fi
# 오래됨(Issue1256) — 할 일 수에 넣지 않고 따로 알린다. 오래된 결정은 할 일에 남되 건수만 밝힌다
_mq_old_note=""
[ "${mq_olddec:-0}" -gt 0 ] && _mq_old_note="(그중 오래된 결정 ${mq_olddec}건)"
if [ "${mq_stale:-0}" -gt 0 ]; then
  _mq_wait_note="${_mq_wait_note} · 오래됨 ${mq_stale}건 별도(할 일 아님 — 기한/알림 만료 후 미처리, 일괄 정리 대상)"
fi
# ── 세션당 1회 (Issue779_4) ─────────────────────────────────────
# 같은 세션에 같은 건수를 매 턴 다시 싣지 않는다 — 이 블록(~200토큰)이 매 프롬프트 반복돼 이후 모든
# 호출에서 재독됐다. 건수·대기 수가 바뀌면 다시 알린다. 아래 MCP 등록 판정(jq ~25ms)도 함께 건너뛴다.
# 셸 내장만 쓴다(상태 폴더 최초 생성 1회 제외 fork 0). 세션 id 가 없으면 종전대로 매번.
_mq_show=1
if [ "${mq_n:-0}" -gt 0 ] && [ -n "${HOOK_SESSION_ID:-}" ]; then
  _mq_seen="${SESSION_NUDGE_STATE:-${TMPDIR:-/tmp}/claude-mq-nudge}/${HOOK_SESSION_ID}"
  _mq_sig="${mq_n}|${mq_wait:-0}|${mq_resv:-0}|${mq_stale:-0}"
  _mq_prev=""
  [ -f "$_mq_seen" ] && IFS= read -r _mq_prev < "$_mq_seen"
  if [ "$_mq_prev" = "$_mq_sig" ]; then
    _mq_show=0
  else
    [ -d "${_mq_seen%/*}" ] || mkdir -p "${_mq_seen%/*}"
    printf '%s\n' "$_mq_sig" > "$_mq_seen"
  fi
fi
if [ "${mq_n:-0}" -gt 0 ] && [ "$_mq_show" = 1 ]; then
  # ── aoa-mq MCP 등록 판정 (Issue366 축B) ─────────────────────────────
  # 왜 판정하나: 종전에는 등록 상태와 무관하게 `aoa_mq_list`·`aoa_mq_ack` 를 쓰라고 **단정**했다.
  #   실제로는 서버가 `~/.claude/settings.json` 의 `mcpServers` 에 선언돼 있었는데 Claude Code 는
  #   그 키를 읽지 않아(→ `~/.claude.json` user/local scope · `<프로젝트>/.mcp.json` project scope 만 본다)
  #   도구가 한 번도 붙은 적이 없었다. 그 사이 이 hook 은 **실행 불가능한 지시**를 매 턴 주입했다.
  #   등록이 복구된 지금도 판정을 남긴다 — `~/.claude.json` 이 초기화되면 같은 상태로 조용히 되돌아간다.
  #
  # ⚠️ 판정 대상은 **등록 여부**이지 세션의 도구 목록이 아니다. stdin 에 도구 목록이 없어
  #   가용성 자체는 hook 이 원리적으로 알 수 없다(hook-rules 규칙9). 등록은 가용성의 **필요조건**이라
  #   "미등록 = 확실히 없음" 만 확정하고, 등록됨이면 종전 안내를 낸다(연결 실패까지는 책임지지 않는다).
  #   읽기 실패·jq 부재도 미등록으로 떨어진다 — 틀려도 없는 도구를 시키지 않는 쪽으로 편향시킨 것이다.
  #
  # 비용: jq 1 fork(~25ms, `~/.claude.json` 265KB). **큐가 비면 여기 도달하지 않으므로 no-op 경로는 0**.
  #   문자열 매칭이 아니라 **구조 질의**를 쓰는 이유 — grep 은 등록 여부가 아니라 *"어딘가에 그
  #   문자열이 있는가"* 를 답한다. `~/.claude.json` 은 프롬프트 이력·경로 목록을 함께 담으므로
  #   서버 이름이 등록과 무관한 자리에 얼마든 섞일 수 있고, 그때 grep 은 **미등록을 등록으로 오판**한다.
  #   ⚠️ 재실측 정정(2026-08-09): 종전 주석은 *"history·authoredArtifactPaths 에 실제로 존재
  #   (3건 중 2건 노이즈)"* 라고 적었으나 **지금은 재현되지 않는다** — `"aoa-mq"` 1건 · 무따옴표 3건이며
  #   그 3건은 전부 등록 엔트리 유래(키 1 + args 경로 2), history 는 0건이다. 구조 질의를 쓰는
  #   설계 판단은 그대로 옳지만(오판 위험은 파일 성격에서 나온다), **근거로 든 수치는 그때의 것이다**.
  mq_mcp=0
  if [ -f "$cwd/.mcp.json" ] \
     && jq -e '(.mcpServers // {}) | has("aoa-mq")' "$cwd/.mcp.json" >/dev/null 2>&1; then
    mq_mcp=1
  elif jq -e --arg c "$cwd" \
        '((.mcpServers // {}) + ((.projects[$c].mcpServers) // {})) | has("aoa-mq")' \
        "$HOME/.claude.json" >/dev/null 2>&1; then
    mq_mcp=1
  fi

  if [ "$mq_mcp" = 1 ]; then
    MQ_NUDGE="## 📮 aoa-mq 할 일 ${mq_n}건${_mq_old_note}${_mq_wait_note}

폴링하지 말 것 — MCP 도구로 직접 본다: \`aoa_mq_list\` 로 조회, \`aoa_mq_ack\` 로 종결(confirmed·dismissed·snoozed).
\`[컨펌]\` 항목 중 **[진행] 전**(due)은 사용자 결정 대기이므로 임의 처리하지 말고 확인부터 받는다. [진행]을 누른 항목(in_progress)은 착수 승인이 기록돼 있다(Issue770).
채팅·폼에서 사람 결정을 받았고 항목에 \`anchor\`(결정 Req)가 있으면 \`aoa-mq-decide.py decide <anchor> --result …\` — Req ✅·요청 회신·mq 종결이 한 번에 된다. [진행] 은 착수 승인일 뿐 결정의 종결이 아니다(Issue1322_3)."
  else
    MQ_NUDGE="## 📮 aoa-mq 할 일 ${mq_n}건${_mq_old_note}${_mq_wait_note}

⚠️ aoa-mq MCP 가 **등록돼 있지 않다** — \`aoa_mq_list\`·\`aoa_mq_ack\` 는 이 세션에 없다. 호출하지 말 것.
* 조회: \`${AOA_MQ_CWD:-$HOME/.claude}/Aoa-mq-list.md\` (digest, 읽기 전용)
* 신규 등록: \`bash ~/.claude/mcp/aoa-mq/aoa-mq-enqueue.sh --message <msg> --due <ISO|+Nd>\`
* 종결(ack): CLI 대안이 없다 → 사용자에게 아래 1줄 실행을 요청한다
    \`claude mcp add --scope user aoa-mq -- python3 ~/.claude/mcp/aoa-mq/server.py\`
    (Claude Code 는 \`~/.claude.json\` 만 읽는다. \`~/.claude/settings.json\` 의 \`mcpServers\` 는 무시된다 — Issue366 축B)
\`[컨펌]\` 항목 중 **[진행] 전**(due)은 사용자 결정 대기이므로 임의 처리하지 말고 확인부터 받는다."
  fi
fi

# ── Request.md 📥 접수 알림 (Issue1282 A) ───────────────────────
# 타 prj·봇이 이 prj `Request.md` 에 접수해도 받는 세션은 알 길이 없었다(실측 2026-11-03 prj7 11건 적체 —
#   사람이 «모든 request 해결해줘» 를 쳐야만 처리됐다). 기동 cwd 의 prj 루트(aoa_mq_project_of_cwd 와 같은
#   판정 — 하위 폴더 기동도 루트) `Request.md` 의 `# 📥 접수` 직속 `## Req<N>` 만 센다. ⏸️ 보류·🚧·✅·
#   서브(`###`)·코드 펜스(```·~~~, 길이 대응) 안은 세지 않는다. awk 1 fork(파일이 있을 때만) — 단 lib 적재·
#   prj 맵 로드(셸 내장)는 매 턴 돈다(실측 +6~16ms, 예산 200ms 안 · 리뷰 지적 4). 봇 세션은 _nx_is_worker 의
#   sqlite3·grep 이 1회 더 뜬다.
#   세션당 1회(건수·번호 지문) — 같으면 생략, 바뀌면 다시. compact 직후 nudge-state-reset 이 지워 다시.
#   워커 봇 몸체는 제외(_nx_is_worker — 착수 판단은 사람·팀장 몫). 세션 id 가 없으면 매번.
#   ⚠️ 이 hook 맨 앞 무비용 가드(수신함·큐 폴더 둘 다 부재면 exit)를 탄 머신에선 뜨지 않는다 — 큐 폴더는
#   aoa-mq 설치 시 생기므로 실제로는 상시 통과한다.
REQ_NUDGE=""
if ! _nx_is_worker; then
  if [ "${_lib_ok:-0}" != 1 ] && [ -r "$AOA_MQ_HOME/aoa-mq-lib.sh" ]; then
    # shellcheck source=/dev/null
    . "$AOA_MQ_HOME/aoa-mq-lib.sh" && _lib_ok=1
  fi
  _req_root="$cwd"; _req_prj=""
  if [ "${_lib_ok:-0}" = 1 ]; then
    aoa_mq_project_of_cwd "$cwd"; _req_root="${MQ_C_CWD:-$cwd}"; _req_prj="${MQ_C_PRJ:-}"
  fi
  _req_f="$_req_root/Request.md"
  if [ -f "$_req_f" ]; then
    _req_out=$(awk '
      # 코드 펜스(CommonMark) — 여는 문자·길이를 기억하고 같은 문자·같거나 긴 줄에서만 닫는다.
      #   ``` 뒤 정보 문자열에 백틱이 있으면 펜스가 아니다(줄 안 백틱). ~~~ 도 펜스다
      fc == "" && match($0, /^ ? ? ?(```+|~~~+)/) {
        tok = substr($0, RSTART, RLENGTH); sub(/^ +/, "", tok)
        ch = substr(tok, 1, 1)
        if (!(ch == "`" && index(substr($0, RSTART + RLENGTH), "`"))) { fc = ch; fl = length(tok); next }
      }
      fc != "" {
        if (match($0, /^ ? ? ?(```+|~~~+)[ \t]*$/)) {
          tok = $0; gsub(/[ \t]/, "", tok)
          if (substr(tok, 1, 1) == fc && length(tok) >= fl) fc = ""
        }
        next
      }
      /^# / { inbox = ($0 ~ /📥/); next }
      inbox && /^## Req[0-9]+/ {
        if (match($0, /Req[0-9]+/)) {
          n++; id = substr($0, RSTART, RLENGTH)
          all = all (n > 1 ? "·" : "") id
          if (n <= 6) ids = ids (n > 1 ? "·" : "") id
        }
      }
      # 출력: 건수 \t 표시(앞 6개) \t 전체 번호(지문용 — 7번째 이후 교체도 잡는다)
      END { if (n) { if (n > 6) ids = ids "·…"; printf "%d\t%s\t%s", n, ids, all } }
    ' "$_req_f" 2>/dev/null)
    if [ -n "$_req_out" ]; then
      _req_n="${_req_out%%$'\t'*}"; _req_ids="${_req_out#*$'\t'}"; _req_ids="${_req_ids%%$'\t'*}"
      _req_show=1
      if [ -n "${HOOK_SESSION_ID:-}" ]; then
        _req_seen="${SESSION_NUDGE_STATE:-${TMPDIR:-/tmp}/claude-mq-nudge}/req/${HOOK_SESSION_ID}"
        _req_sig="${_req_f}|${_req_out}"
        _req_prev=""
        [ -f "$_req_seen" ] && IFS= read -r _req_prev < "$_req_seen"
        if [ "$_req_prev" = "$_req_sig" ]; then
          _req_show=0
        else
          [ -d "${_req_seen%/*}" ] || mkdir -p "${_req_seen%/*}"
          printf '%s\n' "$_req_sig" > "$_req_seen"
        fi
      fi
      if [ "$_req_show" = 1 ]; then
        REQ_NUDGE="## 📥 Request 접수 ${_req_n}건(${_req_ids}) — ${_req_prj:+${_req_prj} }\`Request.md\` 에 맡겨진 업무. 사용자에게 알린다 — 착수는 사용자가 «Req<N> 처리» 를 지시할 때 · 규격 미확정이면 \`# ⏸️ 보류\` 로 (규약 request-rules)"
      fi
    fi
  fi
fi

if [ -z "$msgs" ]; then
  # ⚠️ 이 지름길은 아래 조립부(MSG)에 닿지 않는다 — 여기서 빠뜨린 블록은 **다른 메시지가
  #    없는 대다수 턴에서 통째로 사라진다**. 새 블록을 추가할 때 양쪽 모두 손볼 것.
  #    (Issue424 실발생: MQ_WIP 을 아래에만 붙여 넛지에 한 번도 뜨지 않았다)
  MQ_ONLY="$MQ_NUDGE"
  [ -n "$REQ_NUDGE" ] && MQ_ONLY="${MQ_ONLY:+$MQ_ONLY

}$REQ_NUDGE"
  [ -n "$MQ_WIP" ] && MQ_ONLY="${MQ_ONLY:+$MQ_ONLY

}$MQ_WIP"
  [ -n "$MQ_ONLY" ] || exit 0
  MQ_ONLY="$MQ_ONLY" jq -n --arg ev UserPromptSubmit \
    '{hookSpecificOutput: {hookEventName: $ev, additionalContext: env.MQ_ONLY}}' 2>/dev/null \
    || printf '%s\n' "$MQ_ONLY"
  exit 0
fi

MSG=$(BOX="$BOX" python3 <<'PYEOF' 2>/dev/null
import json, os, glob, shutil

box = os.environ["BOX"]
read_dir = os.path.join(box, "read")
os.makedirs(read_dir, exist_ok=True)

items = []
for p in sorted(glob.glob(os.path.join(box, "*.json"))):
    if p.endswith(".tmp"):
        continue
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        continue          # 깨진 메시지는 조용히 남겨 둔다(사람이 보게)
    items.append((p, d))

if not items:
    raise SystemExit(0)

lines = []
for p, d in items:
    frm = d.get("from", "?")
    ts = (d.get("ts") or "")[:19]
    body = (d.get("body") or "").strip()
    lines.append(f"* **{frm}** ({ts})\n\n    {body}")
    # 소비 후 read/ 로 이동 — 같은 메시지를 매 턴 다시 주입하지 않기 위함
    try:
        shutil.move(p, os.path.join(read_dir, os.path.basename(p)))
    except Exception:
        pass

print("## 📬 세션 수신함 — 새 메시지 %d건\n\n%s\n\n"
      "발신자에게 회신하려면 `bash ~/.claude/hooks/session-send.sh <상대 경로> \"<내용>\"`."
      % (len(items), "\n".join(lines)))
PYEOF
)

[ -n "$MSG" ] || MSG=""
[ -n "$MQ_NUDGE" ] && MSG="${MSG:+$MSG

}$MQ_NUDGE"
[ -n "$REQ_NUDGE" ] && MSG="${MSG:+$MSG

}$REQ_NUDGE"
# 진행 중 블록은 **미종결 넛지보다 뒤**에 둔다 — 넛지는 "쌓인 게 있다" 는 알림이고
# 이쪽은 "지금 이걸 하라" 는 지시라, 마지막에 읽히는 편이 행동으로 이어진다.
[ -n "$MQ_WIP" ] && MSG="${MSG:+$MSG

}$MQ_WIP"
[ -n "$MSG" ] || exit 0
MSG="$MSG" jq -n --arg ev UserPromptSubmit \
  '{hookSpecificOutput: {hookEventName: $ev, additionalContext: env.MSG}}' 2>/dev/null \
  || printf '%s\n' "$MSG"
exit 0
