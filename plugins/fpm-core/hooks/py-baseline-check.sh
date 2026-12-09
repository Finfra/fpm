#!/usr/bin/env bash
# py-baseline-check.sh — SessionStart: 맨 `python3` 가 기준(3.14) 미만이면 1줄 경고 (prj3#Issue1117)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선: SessionStart → dispatch-sessionstart.sh CHILDREN · 색인: ~/.claude/_doc_arch/hook-arch.md · 해석 로직: hooks/lib/py-resolve.sh
#
# 이벤트: SessionStart(디스패처 자식) · 이슈: prj3#Issue1117 (prj55#Issue23 R1 «사용 지점 검출»)
# 왜: hook 361곳이 맨 `python3` 를 부른다. OpenClaw 처럼 PATH 앞에 /usr/bin 이 끼면 Apple CLT 3.9.6 을 잡고 PEP 604 `def`
#   주석(6파일)에서 TypeError — 조용히 죽는다(Issue1109). 세션 시작 때 한 번 알려 PATH 누락 원인을 가리지 않는다
# 동작: 비차단 — 경고 1줄을 additionalContext 로 덧붙일 뿐 세션을 막지 않는다. fg1(3.10)·macOS 3.9.6 경로가 남아 있어 hard fail 금지
# no-op: source 가 startup 아님(resume·clear·compact) — 문자열 매칭뿐 · python3 없음 · python3 >= 3.14 → 무출력
#   비용: python3 기동 0회 — 심링크 추적(readlink)뿐. 해당 없는 세션(startup 아님)은 문자열 매칭에서 끝난다
set -uo pipefail
_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/hook-stdin.sh" 2>/dev/null || hook_read_stdin() { printf -v "$1" '%s' "$(cat)"; }   # prj3#Issue1250 — Windows 의 /dev/stdin 열기 실패 대비
hook_read_stdin input
case "$input" in
  *'"source":"startup"'*|*'"source": "startup"'*) ;;
  *) exit 0 ;;
esac
# ⚠️ python3 를 **실행하지 않는다** — SessionStart no-op 경로의 python3 는 0회여야 한다(prj3#Issue921, test-dispatch-noop-cost ⑥).
#   버전은 심링크 대상 경로에서 읽는다(uv `cpython-3.14-…/python3.14` · brew `Cellar/python@3.14/3.14.6` · `python3.N`).
#   심링크가 아닌 /usr/bin/python3 는 Darwin 에서 Apple CLT 3.9 로 추정(Issue1109 실측), 그 밖은 모르므로 침묵한다 — 경고 누락 < 오경고.
self="${BASH_SOURCE[0]}"
lib="${self%/*}/lib/py-resolve.sh"
[ -r "$lib" ] || exit 0
# shellcheck source=lib/py-resolve.sh
. "$lib"
py="$(command -v python3 2>/dev/null || true)"
case "$py" in /*) ;; *) exit 0 ;; esac
tgt="$py"; hops=0
while [ -L "$tgt" ] && [ "$hops" -lt 4 ]; do
  nx="$(readlink "$tgt" 2>/dev/null)" || break
  case "$nx" in /*) tgt="$nx" ;; *) tgt="${tgt%/*}/$nx" ;; esac
  hops=$((hops+1))
done
minor=""
case "$tgt" in
  *cpython-3.*|*python@3.*|*python3.*)
    rest="${tgt##*[a-z@-]3.}"          # ex) .../cpython-3.14-macos…/bin/python3.14 → 마지막 «3.» 뒤
    minor="${rest%%[!0-9]*}" ;;
esac
verlabel=""
if [ -n "$minor" ]; then
  verlabel="3.${minor}"
  [ "$minor" -ge "$_PYR_BASE_MIN" ] && exit 0
elif [ "$py" = "/usr/bin/python3" ] && [ "$(uname -s 2>/dev/null)" = "Darwin" ]; then
  verlabel="3.9(Apple CLT 추정)"
else
  exit 0
fi
ver="$verlabel"
msg="🐍 python3 = ${py} ${ver} — 기준 ${_PYR_BASE_MAJ}.${_PYR_BASE_MIN} 미만(비차단, prj3#Issue1117). hook 의 맨 python3 호출이 이 인터프리터를 쓴다 — PATH 앞쪽을 확인하거나 ~/.local/bin/python3.14 를 먼저 두라. fg1(3.10) 등 미전환 호스트에서는 정상이다."
if command -v jq >/dev/null 2>&1; then
  CTX="$msg" jq -cn '{hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: env.CTX}}' 2>/dev/null && exit 0
fi
msg="${msg//\\/}"; msg="${msg//\"/}"
printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$msg"
exit 0
