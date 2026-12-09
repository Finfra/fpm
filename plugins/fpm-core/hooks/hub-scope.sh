#!/bin/bash
# hub-scope.sh — hub 모드 cwd 스코프 판정 공통 헬퍼 (sourceable, Issue283)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 script 는 모든 프로젝트가 공유. cwd ≠ ~/.claude
#   면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT:
#   ~/.claude/_doc_arch/hub-mode-arch.md. 절차: ~/.claude/rules/global-scar-change-rules.md
#
# 배경 (Issue283): `.hub-mode-active` 가 cwd 스코프 없는 단일 전역 파일이라 hub on 프로젝트
#   세션이 touch 한 플래그를 off 프로젝트 세션의 hook 이 주워 b모드 form 이 누수됨. 또한
#   fpm-ask-intercept.sh 가 플래그 존재만 검사하고 effective 재판정을 하지 않았음.
#   본 헬퍼가 판정식 단일 구현(중복 방지)을 제공.
#
# 사용:
#   . "$HOME/.claude/hooks/hub-scope.sh"
#   FLAG_MODE=$(hub_flag_file "$cwd")
#   [ "$(hub_effective "$cwd")" = "off" ] && exit 0

# md5(cwd)[:8] — 빈 cwd 는 'none'
#
# 비용 (Issue322/F4-7⑤): md5(1) 을 우선 쓰고 python3 는 fallback 이다. 실측 회당
#   **python3 20.4ms vs md5 -q -s 1.8ms (11배)**. 해시는 cwd **원문**(rstrip 없음)이라
#   fpm-hub-trigger.sh 와 1바이트도 달라지면 안 된다 — 파일명이 곧 상태다.
# 캐시: 호출자가 이미 해시를 갖고 있으면 `HUB_CWD_HASH`(값) + `HUB_CWD_HASH_FOR`(그 해시가
#   어느 cwd 의 것인지)를 **쌍으로** 넣는다. 인자와 `HUB_CWD_HASH_FOR` 가 일치할 때만 캐시를 쓴다.
#   ⚠️ 쌍 검증이 없으면 다른 cwd 의 해시가 남아 **판정이 조용히 뒤집힌다** — 개발 중 실제로
#   `off` 여야 할 프로젝트가 `on` 으로 나왔다(state 파일을 못 찾아 IS_PROJECT fallback 으로 샘).
hub_cwd_hash() {
  local c h b
  c="${1:-}"
  [ -z "$c" ] && { printf 'none'; return 0; }
  if [ -n "${HUB_CWD_HASH:-}" ] && [ "${HUB_CWD_HASH_FOR:-}" = "$c" ]; then
    printf '%s' "$HUB_CWD_HASH"; return 0
  fi
  b=$(command -v md5 2>/dev/null || command -v md5sum 2>/dev/null)
  if [ -n "$b" ]; then
    if [ "${b##*/}" = "md5" ]; then
      h=$("$b" -q -s "$c" 2>/dev/null)
    else
      h=$(printf '%s' "$c" | "$b" 2>/dev/null | cut -d' ' -f1)
    fi
    [ -n "$h" ] && {
      # Issue362: 계산 결과를 캐시에 **저장**한다. 종전엔 위 캐시 분기가 읽기만 하고
      #   채우질 않아, 한 hook 안에서 flag_file→state_file→effective 가 각각
      #   md5 를 다시 돌렸다(실측 23ms×3). 셸 변수라 프로세스 로컬 — 세션 간 오염 없음.
      HUB_CWD_HASH="${h:0:8}"; HUB_CWD_HASH_FOR="$c"
      printf '%s' "$HUB_CWD_HASH"; return 0
    }
  fi
  CWD_VAL="$c" python3 -c "
import hashlib, os
c = os.environ.get('CWD_VAL', '')
print(hashlib.md5(c.encode('utf-8')).hexdigest()[:8] if c else 'none')" 2>/dev/null
}

# cwd 스코프 hub 모드 플래그 경로 — `~/.claude/.hub-active/<hash>`
#
# 위치 (2026-09-05): 종전 `~/.claude/.hub-mode-active-<hash>` 는 **루트에 파일 N개를 흩뿌렸다**.
#   Issue283 에서 전역 단일 파일을 cwd 스코프로 쪼갤 때 접미사만 붙이고 위치를 안 옮긴
#   잔재다 — 파일 1개일 땐 루트가 자연스러웠으나 N개가 되며 그릇이 필요해졌다.
#   형제 상태 자산(.hub-state/ · .sleep-state/ · .session-inbox/)은 모두 디렉토리이고
#   이것만 예외였다. 호환 잔존 없이 이전 — 판정이 두 갈래가 되면 Issue283 버그 재발.
# ⚠️ 쓰기 측은 touch 전에 디렉토리를 보장해야 한다(hub_flag_dir 참조). 읽기 측은 test -f 뿐.
hub_flag_dir() {
  printf '%s/.claude/.hub-active' "$HOME"
}

hub_flag_file() {
  printf '%s/.claude/.hub-active/%s' "$HOME" "$(hub_cwd_hash "${1:-}")"
}

# 플래그 쓰기 — 내용에 cwd 원문을 남긴다 (prj3#Issue1029). 트리거(fpm-hub-trigger.sh)가 touch 대신 이 함수를 쓴다.
#   조상 탐색(hub_flag_find)이 md5 없이 «플래그가 가리키는 cwd 가 내 조상인가» 를 문자열로 판정하게 하는 표지다.
hub_flag_write() {
  printf '%s' "${2:-}" > "$1"
}

# 플래그 탐색 — cwd 정확 해시 → 조상 cwd 순 (prj3#Issue975 · Issue1029)
#   플래그는 트리거가 돈 cwd 의 해시로 만들어지는데, 세션 중 Bash `cd` 로 hook 입력 cwd 가 하위 폴더로
#   옮겨 가면 정확 해시로는 못 찾는다(`플래그=없음 · hub_effective=on` — effective 는 프로젝트 루트 walk-up).
#   그 갈라짐이 intercept 를 통과(exit 0)시켜 hub 폼 대신 네이티브 다이얼로그를 띄웠다.
#   정확 해시 플래그가 없으면 플래그 디렉토리를 훑어 **내용(hub_flag_write 가 남긴 cwd)** 이 내 조상인 것을 찾는다 —
#   종전 조상별 md5 walk-up(깊이만큼 exec, Issue1015 ③ 이후 무음 경로 상한 4 초과)을 셸 내장 read 로 대체. 외부 exec 0.
#   내용이 빈 플래그(구판 touch)는 조상 후보에서 제외 — 플래그는 턴마다 재생성되는 일회성이라 자연 소멸한다.
#   없으면 정확 해시 경로를 돌려준다(호출부는 `-f` 판정만).
hub_flag_find() {
  local c f g p
  c="${1:-}"
  f=$(hub_flag_file "$c")
  if [ ! -f "$f" ] && [ -n "$c" ]; then
    for g in "$HOME/.claude/.hub-active/"*; do
      [ -f "$g" ] || continue
      p=""; read -r p < "$g" 2>/dev/null
      [ -n "$p" ] || continue
      [ "$p" = "/" ] && continue
      case "$c" in "$p"/*) printf '%s' "$g"; return 0 ;; esac
    done
  fi
  printf '%s' "$f"
}

# per-cwd state 파일 경로 (`<hash>__<label>`, legacy `<hash>` fallback). 없으면 빈 문자열
hub_state_file() {
  local h d f
  h=$(hub_cwd_hash "${1:-}")
  d="$HOME/.claude/.hub-state"
  for f in "$d/${h}__"*; do
    [ -f "$f" ] && { printf '%s' "$f"; return 0; }
  done
  [ -f "$d/$h" ] && { printf '%s' "$d/$h"; return 0; }
  printf ''
}

# ── ___pm 등록 프로젝트 판정 (home=prj0 은 exact-only, 그 외 at-or-under) ──────────
#
# 비용 (Issue366/축A 실측 2026-08-08):
#   종전엔 질의마다 python3 를 띄웠다 — 회당 **22ms**. 그런데 그중 **19ms 가 인터프리터
#   기동**이고 레지스트리 45파일 스캔은 1~3ms 다(python3 -c pass 19.2ms vs 본체 22.1ms,
#   각 5회 측정). 즉 없애야 할 것은 "전수 읽기"가 아니라 **python3 프로세스**다.
#   → 해석 결과를 디스크에 캐시하고, 조회는 bash 내장만으로 한다(fork 1회, ~2ms).
#
# 신선도 판정 — **캐시가 레지스트리 디렉토리·그 안의 모든 파일보다 엄격히 새로울 때만** 유효.
#   ⚠️ 디렉토리 mtime 단독은 안 된다. 파일 생성·삭제만 dir mtime 을 바꾸므로,
#     기존 `projects/<N>` 를 **제자리 재작성**하면 dir mtime 이 그대로라 낡은 답이 남는다.
#   ⚠️ `[ a -nt b ]` 는 bash **내장**이라 fork 0 이지만, hook 이 도는 `/bin/bash` 3.2 는
#     **초 단위 해상도**다(bash 5.2 는 서브초 — 실측으로 갈림 확인). 그래서 "같은 초"를
#     신선으로 보지 않고 **stale 로 편향**시킨다: 레지스트리 변경 직후 1초 남짓 재생성을
#     반복할 뿐이고, 낡은 답은 한 번도 내주지 않는다.
#
# 캐시 재생성은 **python3 원본 그대로** 한다(아래 _hub_projects_cache_build).
#   realpath·expanduser 시맨틱을 bash 로 재현하면 반드시 갈라진다 — BSD realpath 는
#   비존재 경로에서 rc=1 인데 python 은 best-effort 로 원문을 돌려준다. 판정 단일 지점
#   (규칙5)을 지키려면 **해석은 한 구현**이어야 하고, bash 는 그 결과를 읽기만 한다.
#
# 주입구 `HUB_PROJECTS_DIR`/`HUB_PROJECTS_CACHE` 는 **테스트 전용**이다(기본값이 운영 경로).
#   prj1(`~/_git/___pm`)은 타 repo 라 무효화 테스트를 실물로 못 한다 — 픽스처 레지스트리를
#   물려 검증하기 위한 구멍이며, 운영에서는 아무도 설정하지 않는다.

# 캐시 포맷 v1: 1행 = `<flag><해석된 절대경로>`
#   `=` exact-only (p == HOME · prj0) / `:` exact 또는 at-or-under
#   첫 줄 `#hubcache1` 는 버전 겸 **빈 레지스트리에서도 파일이 비지 않게 하는 sentinel**
#   (0바이트면 "생성 실패"와 구분이 안 돼 매 호출 재생성으로 샌다).
_hub_projects_cache_build() {
  local pdir cache tmp
  pdir="$1"; cache="$2"
  tmp="$cache.$$.tmp"
  PDIR_VAL="$pdir" python3 -c "
import os, sys
pdir = os.environ.get('PDIR_VAL', '')
home = os.path.realpath(os.path.expanduser('~'))
out = ['#hubcache1']
try:
    for fn in os.listdir(pdir):
        if not fn.isdigit():
            continue
        try:
            with open(os.path.join(pdir, fn)) as f:
                p = f.read().strip()
        except Exception:
            continue
        if not p:
            continue
        p = os.path.realpath(os.path.expanduser(p))
        out.append(('=' if p == home else ':') + p)
except Exception:
    pass
sys.stdout.write('\n'.join(out) + '\n')" > "$tmp" 2>/dev/null
  # fail-soft: python3 부재·예외로 빈 파일이 나오면 기존 캐시를 지우지 않는다
  if [ -s "$tmp" ]; then
    mv -f "$tmp" "$cache" 2>/dev/null || rm -f "$tmp" 2>/dev/null
  else
    rm -f "$tmp" 2>/dev/null
  fi
}

# 질의 경로 심링크 해석 — python `os.path.realpath` 등가물.
#   `cd -P` 는 **내장**이라 PATH 무관하다. bare `realpath` 를 쓰면 대화형 PATH 의 Homebrew
#   GNU 판과 `/bin/realpath`(BSD) 가 갈리고, BSD 는 비존재 경로에서 rc=1 로 실패한다.
#   ⚠️ `cd -P` 도 **경로 전체가 존재해야** 성공한다 — python 은 존재하는 조상까지만 풀고
#   없는 꼬리는 그대로 붙인다(교차대조에서 `<proj>/deep/x` 가 1 vs 0 으로 실제 갈렸다).
#   그래서 실패 시 조상을 거슬러 올라가 같은 결과를 만든다. 없는 꼬리엔 심링크가 있을 수 없다.
#   `CDPATH=` 는 상대경로 유입 시 cd 가 엉뚱한 곳으로 가는 것을 막는 가드.
_hub_resolve() {
  local q h t r
  q="$1"
  # 후행 슬래시 제거(루트 제외) — python realpath 와 동일 정규화
  while [ "${q%/}" != "$q" ] && [ "$q" != "/" ]; do q="${q%/}"; done
  r=$(CDPATH= cd -P "$q" 2>/dev/null && pwd -P)
  [ -n "$r" ] && { printf '%s' "$r"; return 0; }
  h="$q"; t=""
  while [ -n "$h" ] && [ "$h" != "/" ]; do
    t="/${h##*/}$t"
    h="${h%/*}"
    [ -z "$h" ] && h="/"
    r=$(CDPATH= cd -P "$h" 2>/dev/null && pwd -P)
    [ -n "$r" ] && break
  done
  if [ -n "$r" ]; then
    [ "$r" = "/" ] && printf '%s' "$t" || printf '%s%s' "$r" "$t"
  else
    printf '%s' "$q"
  fi
}

# 해석된 경로 1개를 캐시와 대조. fork 0 (while read + 문자열 연산만)
_hub_cache_match() {
  local q cache line p
  q="$1"; cache="$2"
  while IFS= read -r line; do
    case "$line" in
      '#'*|'') continue ;;
    esac
    p="${line#?}"
    [ "$q" = "$p" ] && return 0
    # at-or-under 는 `:` 항목만. `${q#"$p"/}` 는 인용 덕에 glob 이 아니라 리터럴 비교
    case "$line" in
      :*) [ "${q#"$p"/}" != "$q" ] && return 0 ;;
    esac
  done < "$cache"
  return 1
}

hub_is_project() {
  local q pdir cache f stale rp hdr
  q="${1:-}"
  # 1단: 프로세스 내 캐시. ⚠️ Issue362 는 이 분기를 넣고 "40ms 절약"이라 적었지만
  #   실제로는 **한 번도 적중하지 않았다** — 호출부가 `IS_PROJECT=$(hub_is_project ...)`
  #   처럼 전부 명령 치환 `$(...)` 서브셸이라, 함수가 채운 변수가 부모로 돌아오지 못한다.
  #   적중시키려면 호출부가 결과를 **export** 해야 한다(fpm-hub-trigger.sh:391 참조).
  if [ -n "${HUB_IS_PROJ:-}" ] && [ "${HUB_IS_PROJ_FOR:-}" = "$q" ]; then
    printf '%s' "$HUB_IS_PROJ"; return 0
  fi
  HUB_IS_PROJ_FOR="$q"
  HUB_IS_PROJ=0
  [ -z "$q" ] && { printf '0'; return 0; }

  pdir="${HUB_PROJECTS_DIR:-$HOME/_git/___pm/projects}"
  cache="${HUB_PROJECTS_CACHE:-$HOME/.claude/.hub-projects-cache}"
  # 레지스트리가 없으면 등록 프로젝트도 없다. glob 이 리터럴로 남아 매번 재생성하는 것도 차단
  [ -d "$pdir" ] || { printf '0'; return 0; }

  stale=0
  [ -s "$cache" ] || stale=1
  # sentinel 검증 (Issue366 축A 사후 감사) — 종전엔 **mtime 만** 봤다. 그래서 캐시 내용이
  #   손상됐는데 레지스트리보다 새롭기만 하면 그대로 신뢰해, 등록 프로젝트를 `0`(비프로젝트)로
  #   오판했다(감사 실측 14케이스 중 유일한 실패). `_hub_cache_match` 는 `#` 줄을 **건너뛰기만
  #   하고 검증하지 않으므로** 여기서 잡는다. 포맷 v2 를 도입할 때도 이 한 줄이 구버전 캐시를 거른다.
  #   비용은 첫 줄 read 1회.
  if [ "$stale" = 0 ]; then
    IFS= read -r hdr < "$cache" 2>/dev/null || hdr=""
    [ "$hdr" = "#hubcache1" ] || stale=1
  fi
  [ "$stale" = 0 ] && { [ "$cache" -nt "$pdir" ] || stale=1; }
  if [ "$stale" = 0 ]; then
    for f in "$pdir"/*; do
      [ -e "$f" ] || continue
      [ "$cache" -nt "$f" ] || { stale=1; break; }
    done
  fi
  [ "$stale" = 1 ] && _hub_projects_cache_build "$pdir" "$cache"
  [ -s "$cache" ] || { printf '0'; return 0; }

  # 질의 cwd 는 매번 해석해야 한다(캐시 대상 아님 — 호출마다 달라진다).
  #   macOS 는 `/tmp`·`/var` 가 심링크라 이 단계를 빠뜨리면 스모크 픽스처부터 판정이 달라진다.
  rp=$(_hub_resolve "$q")
  _hub_cache_match "$rp" "$cache" && HUB_IS_PROJ=1
  printf '%s' "$HUB_IS_PROJ"
}

# effective 판정: SYSTEM_OFF > state file > IS_PROJECT (fpm-hub-trigger.sh 와 동일 우선순위)
hub_effective() {
  local cwd sf v
  cwd="${1:-}"
  [ -f "$HOME/.claude/.hub-system-off" ] && { printf 'off'; return 0; }
  sf=$(hub_state_file "$cwd")
  if [ -n "$sf" ]; then
    v=$(tr -d '[:space:]' < "$sf" 2>/dev/null)
    [ "$v" = "on" ] && printf 'on' || printf 'off'
    return 0
  fi
  [ "$(hub_is_project "$cwd")" = "1" ] && printf 'on' || printf 'off'
}
