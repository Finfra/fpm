#!/usr/bin/env bash
# selection-shadow.sh — hook 용 Jev shadow 판정 분리 기동 (prj3#Issue863_17)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   설계 SSOT: ~/.claude/_doc_arch/selection-arch.md §범용 판정 진입점 «동기 hook 은 직접 부르지 않는다»
#
# 왜 — UPS·Stop hook 은 지연 예산(200ms) 안에서 끝나야 한다. Jev 왕복(약 200~400ms)을 기다리지 않도록
#   `selection.py shadow` 를 서브셸 백그라운드로 띄우고 바로 돌아온다. 가드(꺼짐·격리 원장·mode off)와 캐시는
#   파이썬 쪽(`shadow`)이 본다 — 여기는 기동만 한다. 결과는 원장 기록뿐이고 hook 출력은 바뀌지 않는다.
#
# 사용: . selection-shadow.sh; sel_shadow <kind> <text> <static> [cache-key] [corr] [prj]
#   corr(prj3#Issue1336) — 같은 일을 묶는 키(ex) sess:<session_id>) · prj — **숫자만**(selection.py --prj 는 int, opt-out 판정용). 둘 다 빈 값이면 생략 — 기존 호출자 무변경
#   대역 SELECTION_SPAWN_CMD(테스트) — 지정하면 `python3 selection.py` 대신 그 실행 파일을 같은 인자로 부른다.

_SEL_PY="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/selection.py"

sel_shadow() {
  local kind="$1" text="$2" static="$3" key="${4:-}" corr="${5:-}" prj="${6:-}"
  [ -n "$kind" ] && [ -n "$text" ] || return 0
  case "$prj" in *[!0-9]*) prj="" ;; esac     # 숫자가 아니면 넘기지 않는다 — argparse int 충돌이 shadow 전체를 죽인다
  if [ -n "${SELECTION_SPAWN_CMD:-}" ]; then
    ( "$SELECTION_SPAWN_CMD" shadow --kind "$kind" --text "$text" --static "$static" ${key:+--cache-key "$key"} \
        ${corr:+--corr "$corr"} ${prj:+--prj "$prj"} </dev/null >/dev/null 2>&1 & )
  else
    ( python3 "$_SEL_PY" shadow --kind "$kind" --text "$text" --static "$static" ${key:+--cache-key "$key"} \
        ${corr:+--corr "$corr"} ${prj:+--prj "$prj"} </dev/null >/dev/null 2>&1 & )
  fi
  return 0
}

# sel_judge <kind> <text> <static> — enforce kind 의 적용 라벨을 **동기**로 받아 stdout 에 낸다 (prj3#Issue1145)
#   동기 hook 은 직접 부르지 않는다는 원칙의 좁은 예외 — 호출자가 «출력을 실제로 낼 때만» 1회 부른다(세션 dedup 통과분).
#   kind 의 timeout_ms 가 지연 상한이고, 어떤 실패(빈 출력·rc≠0·python 없음)도 static 을 낸다. SELECTION_SPAWN_CMD 대역은 shadow 와 같다.
sel_judge() {
  local kind="$1" text="$2" static="$3" out=""
  if [ -n "${SELECTION_SPAWN_CMD:-}" ]; then
    out=$("$SELECTION_SPAWN_CMD" judge --kind "$kind" --text "$text" --static "$static" --label-only </dev/null 2>/dev/null) || out=""
  else
    out=$(python3 "$_SEL_PY" judge --kind "$kind" --text "$text" --static "$static" --label-only </dev/null 2>/dev/null) || out=""
  fi
  out="${out%%$'\n'*}"
  printf '%s' "${out:-$static}"
  return 0
}
