#!/usr/bin/env bash
# hook-say.sh — say 음성 알림 단일 게이트 (Issue271)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   설계 SSOT: ~/.claude/_doc_arch/say-notify-arch.md
#     (구 경로 _doc_work/plan/hook-say-setting_plan.md 는 **z_done 으로 아카이브 이동**됐는데
#      포인터를 안 고쳐 끊겨 있었다 — 커밋 f6e5634, rename-reference-rules 위반. 실물은
#      _doc_work/z_done/plan/ 에 살아 있고 5행 문구 표를 위 SSOT 가 승계했다)
#   절차: ~/.claude/rules/global-scar-change-rules.md
#
# 목적:
#   기존 음성 알림 스위치는 ~/.zshenv 의 claude_hook_noti_on 전건 on/off 하나뿐이라
#   "응답 대기" 만 끄고 "완료"/"커밋 완료" 는 남기는 선택적 제어가 불가능했다.
#   모든 say 호출을 본 스크립트로 경유시켜 data/hook-say-setting.yml 의
#   카테고리(+프로젝트 오버라이드) 설정으로 개별 토글한다.
#
# 사용법:
#   hook-say.sh <category> <text...>   # 게이트 통과 시에만 say 실행
#   hook-say.sh --status               # 현재 해석된 설정 출력
#
# 카테고리: waiting | waiting_hub | waiting_ask | done | commit | session_ready
#
# 출력 장치 (Issue602): yml 최상위 `device:` 에 **장치 이름**을 적으면 그 장치로 발화한다.
#   비우면 시스템 기본. ID 는 적지 않는다 — 가변이라 발화 직전에 역조회한다(_say_device_id).
#
# 판정 우선순위:
#   claude_hook_noti_on=0 (전건 킬스위치)
#     > enabled: false (마스터)
#       > projects.{프로젝트}.{카테고리}
#         > categories.{카테고리}
#           > 기본값 true
#
# 설정 파일이 없으면 fail-open — 종전과 동일하게 발화한다(알림 무단 소실 방지).

set -u

# ---- 합성 이벤트 게이트 (Issue365) — 최상위. 검증 도구가 스피커를 울리지 않게 ----
#   실측 2026-08-09: `hook-smoke.sh` 1회 실행 = 합성 AskUserQuestion 3발 →
#   `fpm-ask-intercept.sh` → 여기로 `waiting_ask` 3회. 수면 모드가 꺼져 있으면 그대로 소리가 났고,
#   문구는 smoke 가 만든 `mktemp -d` 경로라 **"tmp.8CeuIiMaNO에서 응답 대기"** 처럼 읽혔다.
#   2026-08-08 에 사용자가 지적한 *"맥락 없이 반복되는 응답 대기 + 영어 파편"* 의 실체가 이것이다
#   (그 워크플로가 검증하느라 smoke 를 반복 실행하고 있었다).
#   ⚠️ 카테고리를 끄는 것으로 덮지 않는다 — 진짜 AskUserQuestion 알림까지 죽는다.
#   합성이라는 **사실 자체**를 호출자가 신고하게 하고, 그 신고만 무음 처리한다.
if [ "${HOOK_SAY_SILENT:-0}" = "1" ] && [ "${1:-}" != "--status" ]; then
  _sl="$HOME/.claude/_doc_work/z_log/hook-say.log"
  [ -d "${_sl%/*}" ] && printf '%s\t%s\t%s\t%s\n' \
    "$(date '+%Y-%m-%d %H:%M:%S')" "${1:-?}" "mute:synthetic" "${2:-}" >> "$_sl" 2>/dev/null
  exit 0
fi

# ---- 수면 모드 게이트 (Issue278 / Issue281) — 킬스위치보다 상위, 전 카테고리 무음 ----
#   자리비움 중 음성 알림 차단. --status 는 예외(상태 표에 sleep 표기).
#   Issue281: 판정을 hooks/sleep-state.sh 로 단일화(전역 OR per-cwd) + config `rules.silence_say` 존중.
#   라이브러리 부재 시 fail-open(종전처럼 전역 플래그만 검사) — 알림 무단 소실 방지.
# prj3#Issue1192 — 형제 hook 은 자기 위치 기준으로 부른다. 플러그인 전용 설치(prj3 체크아웃 없음·Windows)에는
#   `$HOME/.claude/hooks` 가 없다. 개발 머신(prj3)에서는 같은 값이 나온다. fork 0(hot path 비용 불변).
_HOOKS_SELF="${BASH_SOURCE[0]:-$0}"; case "$_HOOKS_SELF" in */*) _HOOKS_SELF="${_HOOKS_SELF%/*}" ;; *) _HOOKS_SELF="$PWD" ;; esac
SLEEP_LIB="$_HOOKS_SELF/sleep-state.sh"
SLEEP_ACTIVE=0
if [ -f "$SLEEP_LIB" ]; then
  # shellcheck source=/dev/null
  . "$SLEEP_LIB"
  if sleep_is_active "$PWD" && sleep_rule_on silence_say; then
    SLEEP_ACTIVE=1
  fi
elif [ -f "$HOME/.claude/.sleep-mode-active" ]; then
  SLEEP_ACTIVE=1
fi
if [ "$SLEEP_ACTIVE" = "1" ] && [ "${1:-}" != "--status" ]; then
  # Issue365: 무음도 **사유를 남긴다**. 이 게이트가 로깅 정의보다 앞이라 종전엔 수면 중
  #   무음이 흔적 없이 사라졌는데, "왜 안 울렸나" 는 로그가 답해야 할 절반의 질문이다.
  #   여기서는 아직 _say_log 가 정의되기 전이므로 최소 형태로 직접 기록한다.
  _sl="$HOME/.claude/_doc_work/z_log/hook-say.log"
  [ -d "${_sl%/*}" ] && printf '%s\t%s\t%s\t%s\n' \
    "$(date '+%Y-%m-%d %H:%M:%S')" "${1:-?}" "mute:sleep" "${2:-}" >> "$_sl" 2>/dev/null
  exit 0
fi

# Issue365: 경로를 오버라이드 가능하게 — 종전엔 하드코딩이라 **설정 변형을 시험할 방법이 없었다**
#   (fail-open·section 순서 같은 경로를 검증하려면 실파일을 옮겨야 했고, 그 사이 실제 발화가 샜다).
#   기본값은 동일하므로 운영 동작은 불변.
CFG="${HOOK_SAY_CFG:-$HOME/.claude/data/hook-say-setting.yml}"

# 실파일 부재 시 **배포 기본값(_org)** 으로 폴백 — 새 머신·설치 직후에 설정이 없다고
#   fail-open(전건 발화)으로 새지 않게 한다. 사용자가 실파일을 만들면 그쪽이 이긴다.
#   ⚠️ HOOK_SAY_CFG 를 명시했으면 폴백하지 않는다 — fail-open 경로 자체를 시험할 수단을 남긴다(Issue365).
if [ -z "${HOOK_SAY_CFG:-}" ] && [ ! -f "$CFG" ]; then
  _CFG_ORG="$HOME/.claude/data/hook-say-setting_org.yml"
  [ -f "$_CFG_ORG" ] && CFG="$_CFG_ORG"
fi

# 정형 카테고리 **단일 지점** (Issue365) — `--status` 표와 fail-open 판정이 이 목록 하나를 본다.
#   두 군데에 각자 적으면 카테고리를 추가할 때 한쪽만 고쳐 갈라진다(이 이슈가 잡는 결함 유형).
#   계약 정본: _doc_arch/say-notify-arch.md
SAY_CATEGORIES="waiting waiting_hub waiting_ask done commit session_ready"

# ---- 전건 킬스위치 (~/.zshenv, /noti 커맨드가 조작) ----
if [ -f "$HOME/.zshenv" ]; then
  eval "$(grep -E '^[[:space:]]*export[[:space:]]+claude_hook_noti_' "$HOME/.zshenv" 2>/dev/null)"
fi
: "${claude_hook_noti_on:=1}"

current_project() {
  if [ -x "$HOME/.bin/project-name.sh" ]; then
    "$HOME/.bin/project-name.sh" 2>/dev/null
  else
    basename "$PWD"
  fi
}

# prj3#Issue845 ③: 프로젝트명 1회 해소 메모 — 문구의 `{P}` 와 설정 조회(projects.{프로젝트})가 공유한다.
#   호출자가 이름을 미리 계산해 넘기면 수면·합성 무음 경로에서도 jq·grep 을 태운다(fpm-ask-intercept 8 exec 중 2).
_PROJ=""; _PROJ_SET=0
_proj() { [ "$_PROJ_SET" = 1 ] || { _PROJ="$(current_project)"; _PROJ_SET=1; }; }

# 설정 파일을 읽어 쉘 변수 대입문(SAY_*)을 표준출력으로 내보낸다.
# 파서 제약: 최상위는 들여쓰기 0, 그 아래는 `key: value` 평문. (Issue365 ④ 로 들여쓰기 폭 의존 제거)
parse_cfg() {
  local cat="$1" proj="$2"
  awk -v want_cat="$cat" -v want_proj="$proj" -v known="$SAY_CATEGORIES" '
    function trim(s) {
      sub(/[ \t]*#.*$/, "", s)
      sub(/^[ \t]+/, "", s)
      sub(/[ \t]+$/, "", s)
      return s
    }
    # Issue365 ④: 값의 감싼 따옴표 제거.
    #   종전엔 `waiting: "true"` 가 문자열 `"true"` 그대로 들어가 `= "true"` 비교에 실패했다.
    #   즉 **on 으로 쓴 설정이 조용히 off 로 동작**했다 — 증상이 "무음"이라 발견이 늦는다.
    function unquote(s,   f, l) {
      if (length(s) < 2) return s
      f = substr(s, 1, 1); l = substr(s, length(s), 1)
      if ((f == "\"" && l == "\"") || (f == sq && l == sq)) return substr(s, 2, length(s) - 2)
      return s
    }
    function q(s) { gsub(/'\''/, "", s); return "'\''" s "'\''" }
    BEGIN { enabled="true"; voice="Yuna"; rate=""; devname=""; catval=""; projval=""; section=""; curproj=""
            sq = sprintf("%c", 39) }
    {
      line = $0
      sub(/[ \t]*#.*$/, "", line)
      if (trim(line) == "") next

      # 들여쓰기 폭 측정
      indent = match(line, /[^ ]/) - 1

      key = line; val = ""
      if (match(key, /:/)) {
        val = substr(key, RSTART + 1)
        key = substr(key, 1, RSTART - 1)
      }
      key = trim(key); val = unquote(trim(val))

      if (indent == 0) {
        section = ""
        if (key == "enabled")      { enabled = val; next }
        if (key == "voice")        { if (val != "") voice = val; next }
        if (key == "rate")         { rate = val; next }
        if (key == "device")       { devname = val; next }   # Issue602 — 출력 장치 이름
        if (key == "categories")   { section = "categories"; next }
        if (key == "projects")     { section = "projects"; next }
        next
      }

      # Issue365 ④: 들여쓰기 **폭**에 의존하지 않는다.
      #   종전엔 indent==2/4 고정이라 3칸으로 쓰면 카테고리가 통째로 무시되고
      #   기본 true(발화)로 떨어졌다 — 끈 줄 알았던 알림이 되살아난다.
      #   구조상 구분은 폭이 아니라 **값의 유무**다: `cat: val` 은 값이 있고
      #   `프로젝트명:` 은 값이 없다. 그것으로 판정한다.
      if (section == "categories") {
        if (key == want_cat) catval = val
        next
      }

      if (section == "projects") {
        if (val == "") { curproj = key; next }
        if (curproj == want_proj && key == want_cat) { projval = val; next }
      }
    }
    END {
      on = "true"
      if (catval  != "") on = catval
      if (projval != "") on = projval
      # Issue365 ④: yml 이 **있는데도** 기재가 없는 카테고리는 무음.
      #   종전엔 무조건 true 라, 오타 카테고리("dnoe")나 계약 밖 신규 발화가
      #   설정을 통과해 그대로 울렸다(fail-open 이 아니라 그냥 구멍).
      #   정형 6종은 기재 누락 시에도 발화를 유지한다 — 알림이 조용히 사라지지 않게.
      if (catval == "" && projval == "")
        on = (index(" " known " ", " " want_cat " ") > 0) ? "true" : "false"
      print "SAY_ENABLED=" q(enabled)
      print "SAY_VOICE="   q(voice)
      print "SAY_RATE="    q(rate)
      print "SAY_DEVICE="  q(devname)
      print "SAY_ON="      q(on)
    }
  ' "$CFG"
}

# ---- 출력 장치 이름 → ID 해석 (Issue602) ----
#   `say -a` 는 **숫자 ID 만** 받는다. 이름 문자열을 주면 크래시한다 —
#     `say -a "Mac mini Speakers"` → NSInvalidArgumentException(Range {0,17} out of bounds), rc=134.
#   반대로 ID 는 CoreAudio 열거 순서라 재부팅·장치 연결 변화로 **바뀐다**
#     (2026-09-09 같은 날 실측: Mac mini Speakers 가 133 → 103).
#   그래서 설정에는 **이름**을 적고, 발화 직전에 `say -a '?'` 목록으로 역조회한다.
#   성공하면 ID 를 stdout 으로, 실패하면 rc≠0 (호출부가 -a 를 생략해 기본 장치로 폴백).
_say_device_id() {
  [ -n "${SAY_DEVICE:-}" ] || return 1
  say -a '?' 2>/dev/null | awk -v n="$SAY_DEVICE" '
    { id = $1; $1 = ""; sub(/^[ \t]+/, ""); sub(/[ \t]+$/, "")
      if ($0 == n) { print id; found = 1; exit } }
    END { exit(found ? 0 : 1) }
  '
}

# ---- --status: 해석 결과 표 출력 ----
if [ "${1:-}" = "--status" ]; then
  proj="$(current_project)"
  if [ -f "$SLEEP_LIB" ] && sleep_is_active "$PWD"; then
    sleep_scope="$(sleep_active_scope "$PWD")"
    if sleep_rule_on silence_say; then
      echo "수면 모드  : 😴 ON ($sleep_scope) → 전 카테고리 무음 (sleep off 로 해제)"
    else
      echo "수면 모드  : 😴 ON ($sleep_scope) — 단 rules.silence_say=false → 발화 유지"
    fi
  fi
  echo "설정 파일 : $CFG"
  if [ ! -f "$CFG" ]; then
    echo "상태      : 파일 없음 → fail-open (전건 발화)"
  fi
  echo "프로젝트  : $proj"
  if [ "$claude_hook_noti_on" != "1" ]; then
    echo "킬스위치  : claude_hook_noti_on=$claude_hook_noti_on → 전건 무음"
  else
    echo "킬스위치  : claude_hook_noti_on=1 (통과)"
  fi
  for c in $SAY_CATEGORIES; do
    if [ -f "$CFG" ]; then
      eval "$(parse_cfg "$c" "$proj")"
    else
      SAY_ENABLED=true; SAY_ON=true; SAY_VOICE=Yuna; SAY_RATE=""
    fi
    if [ "$claude_hook_noti_on" != "1" ] || [ "${SAY_ENABLED}" != "true" ] || [ "${SAY_ON}" != "true" ]; then
      state="OFF"
    else
      state="ON "
    fi
    printf '  %-12s %s\n' "$c" "$state"
  done
  if [ -f "$CFG" ]; then
    echo "음성      : ${SAY_VOICE:-Yuna}${SAY_RATE:+ (rate ${SAY_RATE})}"
    # Issue602 — 설정된 장치명과 **해석된 ID** 를 함께 보여준다. 이름만 보여주면
    #   "적어 뒀는데 왜 그리로 안 나오나" 를 여기서 답하지 못한다.
    if [ -n "${SAY_DEVICE:-}" ]; then
      _sid="$(_say_device_id)" || _sid=""
      if [ -n "$_sid" ]; then
        echo "출력 장치 : ${SAY_DEVICE} (ID ${_sid})"
      else
        echo "출력 장치 : ${SAY_DEVICE} → ⚠️ 해석 실패 (say -a '?' 목록에 없음) → 시스템 기본으로 폴백"
      fi
    else
      echo "출력 장치 : (미설정) → 시스템 기본"
    fi
    echo "마스터    : enabled=${SAY_ENABLED}"
  fi
  exit 0
fi

CAT="${1:-}"
[ -n "$CAT" ] || exit 0
shift
TEXT="$*"
[ -n "$TEXT" ] || exit 0

# 전건 킬스위치
[ "$claude_hook_noti_on" = "1" ] || exit 0

# prj3#Issue845 ③: `{P}` = 프로젝트명 — 무음 게이트를 다 지난 여기서 해소한다(중복 판정·발화·로그가 해소된 문구를 본다).
#   위 수면·합성 무음 로그에는 `{P}` 가 그대로 남는다.
case "$TEXT" in *'{P}'*) _proj; TEXT="${TEXT//'{P}'/$_PROJ}" ;; esac

# ── 발화 로그 (Issue365 ①-b) ────────────────────────────────────────────────
#   계약을 세워도 **위반을 관측할 수단이 없으면** 같은 자리에서 재발한다. 2026-08-08 에
#   `waiting_ask` 반복 발동의 원인을 끝내 확정 못 한 것이 로그 부재 때문이었다.
#   발화뿐 아니라 **무음 사유도** 남긴다 — "왜 안 울렸나" 가 절반의 질문이다.
SAY_LOG="$HOME/.claude/_doc_work/z_log/hook-say.log"
_say_log() {   # $1=결과(spoke|mute:사유)
  [ -d "${SAY_LOG%/*}" ] || mkdir -p "${SAY_LOG%/*}" 2>/dev/null || return 0
  printf '%s\t%s\t%s\t%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$CAT" "$1" "$TEXT" >> "$SAY_LOG"
  # 회전 — stat 1회(저렴). 100KB 초과 시 뒤쪽 500줄만 남긴다
  if [ "$(stat -f%z "$SAY_LOG" 2>/dev/null || echo 0)" -gt 102400 ]; then
    tail -500 "$SAY_LOG" > "$SAY_LOG.tmp" 2>/dev/null && mv "$SAY_LOG.tmp" "$SAY_LOG"
  fi
}

# ── 중복 발화 억제 (Issue365) ───────────────────────────────────────────────
#   ⚠️ 종전엔 `say ... &` 를 그대로 띄워서, 여러 hook 이 동시에 호출하면 **say 프로세스가
#   병렬로 여러 개** 떠 소리가 겹쳐 울렸다. 음절이 뭉개져 "알파벳을 읽는 것처럼" 들린
#   증상의 한 축이다(사용자 지적 2026-08-08). 서브에이전트·워크플로는 에이전트 수만큼
#   Stop 이 발생하므로 이 겹침이 특히 심하다.
#   대책 둘: ① 진행 중인 **우리 발화만** 선점 종료 ② 짧은 창 안의 중복·연쇄를 무시
SAY_PID="$HOME/.claude/.say-pid"
SAY_LAST="$HOME/.claude/.say-last"
SAY_WINDOW="${SAY_DEBOUNCE:-5}"      # 초. 이 창 안에서만 억제 판정

_NOW=$(date +%s)
if [ -f "$SAY_LAST" ]; then
  IFS="$(printf '\t')" read -r _LTS _LCAT _LTEXT < "$SAY_LAST" 2>/dev/null
  case "${_LTS:-}" in ''|*[!0-9]*) _LTS=0 ;; esac
  if [ $((_NOW - _LTS)) -lt "$SAY_WINDOW" ]; then
    # 같은 문구 연타 — 이벤트가 두 경로로 들어온 것이므로 하나만 읽는다
    if [ "$TEXT" = "${_LTEXT:-}" ]; then _say_log "mute:dup"; exit 0; fi
    # 완료 직후 준비 — 사용자 계약(연달아 울림 억제). "완료" 뒤 "준비"는 정보가 겹친다
    if [ "${_LCAT:-}" = "done" ] && [ "$CAT" = "waiting" ]; then _say_log "mute:after-done"; exit 0; fi
  fi
fi

_say_now() {   # 선점 후 발화. $1=문구
  # 진행 중인 **우리** say 만 죽인다 — pkill -x say 는 사용자가 따로 띄운 것까지 끊는다
  if [ -f "$SAY_PID" ]; then
    _p=$(cat "$SAY_PID" 2>/dev/null)
    case "${_p:-}" in ''|*[!0-9]*) ;; *) kill "$_p" 2>/dev/null ;; esac
  fi
  # Issue602 — 출력 장치 지정. 해석 실패 시 -a 를 **생략**해 기본 장치로 폴백한다
  #   (장치를 뽑았다고 알림이 통째로 사라지는 것이 더 나쁜 실패다). 사유는 로그로 남긴다.
  _sayargs=(-v "${SAY_VOICE:-Yuna}")
  [ -n "${SAY_RATE:-}" ] && _sayargs+=(-r "$SAY_RATE")
  if [ -n "${SAY_DEVICE:-}" ]; then
    if _devid="$(_say_device_id)"; then
      _sayargs+=(-a "$_devid")
    else
      _say_log "dev:unresolved:${SAY_DEVICE}"
    fi
  fi
  say "${_sayargs[@]}" "$1" &
  echo $! > "$SAY_PID"
  printf '%s\t%s\t%s\n' "$_NOW" "$CAT" "$1" > "$SAY_LAST"
}

# 설정 파일 부재 → fail-open 축소 (Issue365 ③)
#   취지는 "설정이 없다고 알림이 조용히 사라지지 않게" 다 — 그건 유지한다.
#   다만 종전엔 **카테고리를 묻지 않고 뭐든 읽었다**. 편집 중 yml 이 잠시 없기만 해도
#   꺼 둔 카테고리까지 전부 되살아났다(부활 경로 ②). 정형 카테고리로 한정하고
#   미상 카테고리는 무음 — 계약에 없는 문구가 fail-open 을 타고 새는 것을 막는다.
if [ ! -f "$CFG" ]; then
  case " $SAY_CATEGORIES " in
    *" $CAT "*) _say_now "$TEXT"; _say_log "spoke:fail-open" ;;
    *)          _say_log "mute:fail-open-unknown-cat" ;;
  esac
  exit 0
fi

_proj
eval "$(parse_cfg "$CAT" "$_PROJ")"

[ "${SAY_ENABLED:-true}" = "true" ] || { _say_log "mute:master-off"; exit 0; }
if [ "${SAY_ON:-true}" != "true" ]; then
  # Issue365: 무음 사유를 구분해 남긴다 — "꺼 둬서" 와 "계약에 없어서" 는 대응이 다르다.
  #   후자는 설정 오타이거나 계약 밖에서 태어난 발화이므로 SSOT 부터 고쳐야 한다.
  case " $SAY_CATEGORIES " in
    *" $CAT "*) _say_log "mute:cat-off" ;;
    *)          _say_log "mute:unknown-cat" ;;
  esac
  exit 0
fi

_say_now "$TEXT"
_say_log "spoke"
exit 0
