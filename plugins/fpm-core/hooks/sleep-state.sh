#!/bin/bash
# sleep-state.sh — 수면 모드 상태·config 공통 라이브러리 (Issue281)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 라이브러리는 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT:
#   ~/.claude/_doc_arch/sleep-mode-arch.md. 절차: ~/.claude/rules/global-scar-change-rules.md
#
# 목적: 수면 모드 판정식이 hook 3종(sleep-mode-trigger / hook-say / fpm-hub-trigger)에
#   복제되어 불일치(Issue279 류 매처 드리프트)가 재발하는 것을 막는 단일 지점.
#
# 사용: source "$HOME/.claude/hooks/sleep-state.sh"
#   sleep_state_file "<cwd>"   → per-cwd 플래그 경로 출력
#   sleep_is_active "<cwd>"    → 활성이면 0, 아니면 1 (전역 OR per-cwd)
#   sleep_active_scope "<cwd>" → system | project | none
#   sleep_cfg_get <key> <기본값> → config 값 출력 (부재 시 기본값)
#   sleep_cfg_into <변수> <key> <기본값> · sleep_state_file_into <변수> "<cwd>"
#     → 위 둘의 **서브셸 없는** 판(Issue714). `$(…)` 로 부르면 캐시(awk 평탄화·md5 메모)가
#       서브셸에 갇혀 매 호출 재계산된다 — 한 hook 에서 여러 번 부르면 이쪽을 쓴다.
#       sleep_is_active·sleep_rule_on 은 원래 `$(…)` 없이 부르므로 그대로 캐시가 산다.
#
# 스코프 (Issue281):
#   `sleep on`     → per-cwd  ~/.claude/.sleep-state/<md5(cwd)[:8]>__<label>
#   `sleep on all` → 전역     ~/.claude/.sleep-mode-active   (Issue278 경로 그대로 = 하위호환)
#   판정 우선순위: 전역 > per-cwd > 비활성
#
# config 3단 fallback (사람이 직접 편집하는 원천은 prj1):
#   1. ~/_git/___pm/data/sleep_mode.yml   (prj1 마스터)
#   2. ~/.claude/data/sleep_mode.yml      (prj3 로컬 오버라이드)
#   3. 하드코딩 기본값                     (= Issue278 현행 동작, 무비용 원칙)

# SLEEP_STATE_ROOT — 플래그 2종의 위치만 옮기는 격리 통로(테스트 전용, 기본 ~/.claude). config 는
#   그대로 실제 HOME 을 읽는다. 없으면 사용자의 `sleep on all` 이 no-op 회귀 테스트를 깨뜨렸다
#   (prj5#Issue108 전 prj TDD 풀 — test-ups-noop-cost ②). mq·hub 의 AOA_MQ_QUEUE·HTM_SERVER_PORT 와 같은 자리
SLEEP_GLOBAL_FLAG="${SLEEP_STATE_ROOT:-$HOME/.claude}/.sleep-mode-active"
SLEEP_STATE_DIR="${SLEEP_STATE_ROOT:-$HOME/.claude}/.sleep-state"
SLEEP_CFG_PRJ1="$HOME/_git/___pm/data/sleep_mode.yml"
SLEEP_CFG_PRJ3="$HOME/.claude/data/sleep_mode.yml"

# per-cwd 플래그 경로. hash·label 규칙은 hub(.hub-state, Issue105)와 동일하게 맞춘다.
#
# Issue305_3 성능: 본 함수는 한 hook 실행에서 5회 이상 호출되는데 python3 기동이
#   회당 ~20ms 라 그것만으로 100ms 를 먹었다. 두 단계로 줄인다.
#   ① 프로세스 내 메모이즈 — 같은 cwd 재질의는 spawn 0
#   ② ASCII 경로 고속 경로 — bash + md5(1~2ms). 비-ASCII 는 문자 단위 치환
#      의미가 바이트 단위 tr 과 달라지므로(한글 1자 → `_` 1개 vs 3개) python3 유지.
#   출력은 두 경로 모두 기존과 바이트 동일해야 한다(플래그 파일명이 곧 상태).
#
# Issue714: 메모이즈는 **현재 셸에서 채워야** 산다. `$(sleep_state_file …)` 는 서브셸이라
#   거기서 채운 _SLEEP_SF_* 가 부모로 올라오지 못해 캐시가 한 번도 적중하지 않았다
#   (hub-context.sh `hub_cfg` 주석이 이미 짚은 함정과 같다 — 실측 sleep-mode-trigger 1회에 md5 2회).
#   계산은 `_sleep_sf_resolve`(서브셸 없음)가 하고, 공개 함수는 그 결과를 출력만 한다.
#   라이브러리 내부 판정(sleep_active_scope·sleep_is_active)은 resolve 를 직접 불러 fork 0 이다.
_SLEEP_SF_KEY=""
_SLEEP_SF_VAL=""
sleep_state_file() {
  _sleep_sf_resolve "${1:-$PWD}"
  printf '%s\n' "$_SLEEP_SF_VAL"
}

# sleep_state_file_into <변수명> [cwd] — 서브셸 없이 대입(메모가 호출자에 남는다, Issue714)
sleep_state_file_into() {
  _sleep_sf_resolve "${2:-$PWD}"
  printf -v "$1" '%s' "$_SLEEP_SF_VAL"
}

_sleep_sf_resolve() {   # 결과는 _SLEEP_SF_VAL — 출력하지 않는다
  local cwd="${1:-$PWD}"
  if [ -n "$_SLEEP_SF_VAL" ] && [ "$cwd" = "$_SLEEP_SF_KEY" ]; then
    return 0
  fi
  local out=""
  local c="${cwd%/}"
  case "$c" in
    *[!A-Za-z0-9._/-]*|"") ;;   # 비-ASCII·빈 값 → 아래 python3 경로
    *)
      local md5bin
      md5bin=$(command -v md5 2>/dev/null || command -v md5sum 2>/dev/null)
      if [ -n "$md5bin" ]; then
        local h
        if [ "${md5bin##*/}" = "md5" ]; then
          h=$("$md5bin" -q -s "$c" 2>/dev/null)
        else
          h=$(printf '%s' "$c" | "$md5bin" 2>/dev/null | cut -d' ' -f1)
        fi
        if [ -n "$h" ]; then
          # prj3#Issue921 — 같은 프로세스의 hub-context.sh 가 같은 cwd 를 다시 md5 하지 않게 남긴다(키 = 해시한 원문)
          _CWD_MD5_FOR="$c"; _CWD_MD5="$h"
          local base="${c##*/}" rest="${c%/*}" parent label
          parent="${rest##*/}"
          case "$base" in
            _*) [ -n "$parent" ] && label="$parent-$base" || label="$base" ;;
            *)  label="$base" ;;
          esac
          # ASCII 확정 구간이라 바이트=문자. 허용 외 문자를 `_` 로 (python re.sub 동일)
          local i ch san=""
          for ((i = 0; i < ${#label}; i++)); do
            ch="${label:i:1}"
            case "$ch" in
              [A-Za-z0-9._-]) san="$san$ch" ;;
              *) san="${san}_" ;;
            esac
          done
          san="${san:0:48}"
          [ -z "$san" ] && san="unknown"
          out="$SLEEP_STATE_DIR/${h:0:8}__${san}"
        fi
      fi
      ;;
  esac
  if [ -z "$out" ]; then
    out=$(CWD_VAL="$cwd" SF_DIR="$SLEEP_STATE_DIR" python3 -c "
import hashlib, os, re
cwd = os.environ.get('CWD_VAL', '').rstrip('/')
sdir = os.environ['SF_DIR']
if not cwd:
    print(os.path.join(sdir, 'none__unknown'))
else:
    h = hashlib.md5(cwd.encode('utf-8')).hexdigest()[:8]
    parts = cwd.split('/')
    base = parts[-1] if parts else 'unknown'
    parent = parts[-2] if len(parts) >= 2 else ''
    label = f'{parent}-{base}' if base.startswith('_') and parent else base
    label = re.sub(r'[^A-Za-z0-9._-]', '_', label)[:48] or 'unknown'
    print(os.path.join(sdir, f'{h}__{label}'))
" 2>/dev/null)
  fi
  _SLEEP_SF_KEY="$cwd"
  _SLEEP_SF_VAL="$out"
}

# system | project | none — 판정은 _sleep_scope_resolve(서브셸 없음, 결과 _SLEEP_SCOPE) 한 곳
_sleep_scope_resolve() {
  if [ -f "$SLEEP_GLOBAL_FLAG" ]; then
    _SLEEP_SCOPE=system
    return 0
  fi
  _sleep_sf_resolve "${1:-$PWD}"
  if [ -n "$_SLEEP_SF_VAL" ] && [ -f "$_SLEEP_SF_VAL" ]; then
    _SLEEP_SCOPE=project
  else
    _SLEEP_SCOPE=none
  fi
}

sleep_active_scope() {
  _sleep_scope_resolve "${1:-$PWD}"
  printf '%s\n' "$_SLEEP_SCOPE"
}

# 활성이면 exit 0 — Issue714: 종전 `scope=$(sleep_active_scope)` 는 서브셸 2겹이라
#   md5 메모이즈가 매번 버려졌다. 현재 셸에서 판정해 캐시가 호출자에게 남는다.
sleep_is_active() {
  _sleep_scope_resolve "${1:-$PWD}"
  [ "$_SLEEP_SCOPE" != "none" ]
}

# config 조회. key 는 점 표기(ex: rules.silence_say). 값 없으면 기본값 출력.
# 파서 제약: 들여쓰기 0/2칸, `key: value` 평문만 인식 (hook-say.sh 관례와 동일 수준, PyYAML 비의존)
#
# Issue305_3 성능: 호출마다 python3(~20ms)를 띄웠고 한 hook 이 4~6키를 읽어
#   그것만으로 100ms 였다. 첫 호출에서 **awk 1회(~3ms)로 전체 파일을 평탄화**해
#   프로세스 내 캐시에 담고, 이후 조회는 spawn 0 으로 처리한다.
#   파싱 의미(들여쓰기 0/2칸·주석 절단·따옴표 제거)는 기존 python3 판정과 동일하게 맞춘다.
_SLEEP_CFG_DUMP=""
_SLEEP_CFG_LOADED=""
_sleep_cfg_load() {
  [ -n "$_SLEEP_CFG_LOADED" ] && return 0
  _SLEEP_CFG_LOADED=1
  local cfg=""
  if [ -f "$SLEEP_CFG_PRJ1" ]; then
    cfg="$SLEEP_CFG_PRJ1"
  elif [ -f "$SLEEP_CFG_PRJ3" ]; then
    cfg="$SLEEP_CFG_PRJ3"
  fi
  [ -z "$cfg" ] && return 0
  # ⚠️ macOS 기본 awk 는 BSD awk — gawk 전용 `match($0, re, arr)` 3인자를 쓰면
  #   전 라인이 조용히 탈락해 폴백만 돈다(실측). match()+substr 로만 작성한다.
  _SLEEP_CFG_DUMP=$(awk '
    {
      sub(/#.*/, ""); sub(/\r$/, "")
      if ($0 !~ /[^ \t]/) next
      n = match($0, /[^ \t]/)
      indent = n - 1
      rest = substr($0, n)
      ci = index(rest, ":")
      if (ci == 0) next
      name = substr(rest, 1, ci - 1)
      if (name !~ /^[A-Za-z0-9_.-]+$/) next
      val = substr(rest, ci + 1)
      sub(/^[ \t]+/, "", val); sub(/[ \t]+$/, "", val)
      sub(/^"/, "", val); sub(/"$/, "", val)
      sub(/^'"'"'/, "", val); sub(/'"'"'$/, "", val)
      if (indent == 0) { section = name; if (val != "") print name "\t" val }
      else if (section != "") print section "." name "\t" val
    }
  ' "$cfg" 2>/dev/null)
  # 파싱 결과가 비면(형식 이상·awk 부재) python3 경로로 되돌아간다 — fail-soft
  [ -z "$_SLEEP_CFG_DUMP" ] && _SLEEP_CFG_LOADED="fallback"
  return 0
}

# Issue714: 조회도 **현재 셸에서** 한다. `v=$(sleep_cfg_get …)` 는 서브셸이라 그 안에서 채운
#   _SLEEP_CFG_DUMP 가 버려지고 다음 호출이 awk 를 다시 띄웠다 — sleep-mode-trigger 1회에
#   awk 6회(키 2 + rule_on 4)였다(실측). `_sleep_cfg_lookup` 은 결과를 _SLEEP_CFG_RET 에 담고
#   fork 하지 않는다. 호출자가 값을 변수로 받으려면 `sleep_cfg_into <변수> <키> <기본값>`.
#   반환 1 = config 는 있는데 평탄화 실패(fallback) — 호출자는 sleep_cfg_get(python3 경로)으로 내려간다.
#   config 파일 부재는 실패가 아니다 — 종전 sleep_cfg_get 과 같이 기본값을 돌려준다.
_sleep_cfg_lookup() {
  local key="$1" default="${2:-}" line
  _sleep_cfg_load
  if [ -z "$_SLEEP_CFG_DUMP" ]; then
    [ "$_SLEEP_CFG_LOADED" = "fallback" ] && return 1
    _SLEEP_CFG_RET="$default"
    return 0
  fi
  # 조회는 쉘 내장만 사용 — awk 조차 회당 3ms 라 키 4~6개면 무시 못 한다
  while IFS= read -r line; do
    if [ "${line%%	*}" = "$key" ]; then
      _SLEEP_CFG_RET="${line#*	}"
      return 0
    fi
  done <<< "$_SLEEP_CFG_DUMP"
  _SLEEP_CFG_RET="$default"
  return 0
}

# sleep_cfg_into <변수명> <key> <기본값> — 서브셸 없이 변수에 대입(캐시가 호출자에 남는다)
sleep_cfg_into() {
  if _sleep_cfg_lookup "$2" "${3:-}"; then
    printf -v "$1" '%s' "$_SLEEP_CFG_RET"
  else
    printf -v "$1" '%s' "$(sleep_cfg_get "$2" "${3:-}")"
  fi
}

sleep_cfg_get() {
  local key="$1" default="${2:-}"
  if _sleep_cfg_lookup "$key" "$default"; then
    printf '%s\n' "$_SLEEP_CFG_RET"
    return 0
  fi
  local cfg=""
  if [ -f "$SLEEP_CFG_PRJ1" ]; then
    cfg="$SLEEP_CFG_PRJ1"
  elif [ -f "$SLEEP_CFG_PRJ3" ]; then
    cfg="$SLEEP_CFG_PRJ3"
  fi
  if [ -z "$cfg" ]; then
    printf '%s\n' "$default"
    return 0
  fi
  KEY="$key" DEFAULT="$default" CFG="$cfg" python3 -c "
import os, re, sys
key = os.environ.get('KEY', '')
default = os.environ.get('DEFAULT', '')
path = os.environ.get('CFG', '')
want = key.split('.')
section = None
found = None
try:
    with open(path, 'r', encoding='utf-8') as f:
        for raw in f:
            line = raw.split('#', 1)[0].rstrip()
            if not line.strip():
                continue
            m = re.match(r'^(\s*)([A-Za-z0-9_.-]+):\s*(.*)$', line)
            if not m:
                continue
            indent, name, val = len(m.group(1)), m.group(2), m.group(3).strip()
            if indent == 0:
                section = name
                if len(want) == 1 and name == want[0] and val:
                    found = val
                    break
            elif len(want) == 2 and section == want[0] and name == want[1]:
                found = val
                break
except OSError:
    found = None
val = found if found is not None else default
print(val.strip('\"').strip(\"'\"))
" 2>/dev/null || printf '%s\n' "$default"
}

# rules.<name> 이 true 인지 (기본 true — config 부재 시 현행 동작 유지)
#   Issue714: 서브셸·tr 을 띄우지 않는다 — 조회는 현재 셸(_sleep_cfg_lookup), 대소문자는
#   패턴으로 흡수한다(`tr '[:upper:]' '[:lower:]'` 와 같은 집합: false·no·0·off 의 모든 대소문자 조합).
#   bash 3.2(/bin/bash)에도 있는 문법만 쓴다 — `${v,,}` 는 bash 4+ 라 쓰지 않는다.
sleep_rule_on() {
  local v
  if _sleep_cfg_lookup "rules.$1" "true"; then
    v="$_SLEEP_CFG_RET"
  else
    v=$(sleep_cfg_get "rules.$1" "true")
  fi
  case "$v" in
    [Ff][Aa][Ll][Ss][Ee]|[Nn][Oo]|0|[Oo][Ff][Ff]) return 1 ;;
    *) return 0 ;;
  esac
}
