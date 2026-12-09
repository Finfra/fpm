#!/bin/bash
# host-caps.sh — 호스트 능력표 읽기 함수 (source 전용, 실행 파일 아님) — prj3#Issue1372_2
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후 처리).
#   설계 SSOT(정본): ~/_git/___pm/_doc_arch/host-contract.md «호스트 능력표 파일». 표 자체: hooks/lib/host-caps.yml
# 🔒 집행: passive — hook 이 source 해서 쓰는 읽기 단일 지점(파이썬 판 host-caps.py 와 같은 값 — tdd/test-host-caps.sh 가 고정)
#
# API
#   host_cap <host> <cell>   → stdout 에 값(native|fallback|none). rc 0 = 정상 · rc 1 = 폴백(사유는 HOST_CAP_REASON)
#       파일 부재·칸 부재·무효 값이면 «지금 동작» 기본값을 돌려주고 사유를 남긴다 — HOST_CAP_REASON 변수 + HOST_CAPS_LOG 파일에 한 줄 추가.
#       `$(host_cap …)` 서브셸에서는 변수가 사라지고 rc 도 안 보이므로, 사유가 필요하면 현재 셸에서 부르거나 로그를 본다.
# 주입구: HOST_CAPS_FILE(표 위치, 기본 이 파일 옆 host-caps.yml) · HOST_CAPS_LOG(폴백 사유 로그, 기본 ~/.claude/logs/host-caps-fallback.log)
# bash 3.2 호환 — 연관 배열·mapfile 미사용. 파일 읽기는 한 번에 한 칸 grep/sed 만 한다(외부 exec 2).

_HOST_CAPS_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"

# 칸별 «지금 동작» 기본값 — 파이썬 판 DEFAULTS 와 같아야 한다
_host_cap_default() {
  case "$1" in
    transport_supervise|signal) echo none ;;
    mark) echo native ;;
    *) echo fallback ;;
  esac
}

host_cap() {
  local host="$1" cell="$2" file raw val def
  file="${HOST_CAPS_FILE:-$_HOST_CAPS_HERE/host-caps.yml}"
  def=$(_host_cap_default "$cell")
  HOST_CAP_REASON=""
  if [ ! -r "$file" ]; then
    HOST_CAP_REASON="능력표 파일 부재·읽기 실패($file) → 지금 동작 $def"
  else
    # `<host>.<cell>:` 로 시작하는 첫 줄 — 정규식 메타(.)는 이스케이프한다. 끝 주석·CR·공백 제거
    raw=$(grep -m1 -F -e "$host.$cell:" "$file" 2>/dev/null | grep -E "^[[:space:]]*$(printf '%s' "$host.$cell" | sed 's/[.]/\\./g'):" | head -1)
    if [ -z "$raw" ]; then
      HOST_CAP_REASON="칸 부재($host.$cell) → 지금 동작 $def"
    else
      val=${raw#*:}; val=${val%%#*}; val=$(printf '%s' "$val" | tr -d '\r' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
      case "$val" in
        native|fallback|none) printf '%s\n' "$val"; return 0 ;;
        *) HOST_CAP_REASON="값 무효($host.$cell='$val') → 지금 동작 $def" ;;
      esac
    fi
  fi
  printf '%s\n' "$def"
  local log="${HOST_CAPS_LOG:-$HOME/.claude/logs/host-caps-fallback.log}"
  { mkdir -p "$(dirname "$log")" && printf '%s host_cap %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$HOST_CAP_REASON" >> "$log"; } 2>/dev/null
  return 1
}
