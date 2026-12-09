#!/usr/bin/env bash
# scenario-fbot-body-pty.sh — 핀봇 몸체 생사 판정의 Windows 네이티브 사용자 시나리오 (Issue663_9 ④)
#
# 묻는 것: «ptyhost(conpty) 창으로 뜬 몸체를 fbot-state.pty_presence 가 살아 있으면 present, 닫으면 absent 로 읽는가»
#   prj3#Issue1219 — Windows 는 shebang 을 해석하지 않아 ptyhost.sh 직접 exec 가 OSError → 창이 살아 있어도 unknown 으로 고정됐다.
#   수정은 bash 인터프리터를 명시(hooks/lib/bash-resolve.py). 이 시나리오는 그 판정을 실물 conpty 창으로 끝까지 본다.
# 격리: FPM_PTY_DIR·FPM_TMP_ROOT 를 임시 디렉토리로 — 사용자의 ptyhost 데몬·창은 건드리지 않는다.
# 출력: 통과하면 마지막 줄이 `ok:scn-fbot-body-win`, 아니면 사유 1줄 + rc 1 (Windows 가 아니면 `skip:` + rc 0)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && cd .. && pwd)"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) ;;
  *) echo "skip: Windows 전용 (이 OS 의 몸체 판정은 tmux/posix 경로)"; exit 0 ;;
esac
HOOKS="$HERE/plugins/fpm-core/hooks"
PH="$HOOKS/lib/ptyhost.sh"
[ -f "$PH" ] && [ -f "$HOOKS/fbot-state.py" ] || { echo "번들 부재: $PH"; exit 1; }
# 인터프리터는 해석 단일 지점(sh/fbot-python.sh)이 고른다 — 맨 python3 는 Windows 스토어 스텁에서 깨진다 (Issue663_9)
. "$HERE/sh/fbot-python.sh"
fbot_resolve_python || { echo "python 해석 실패: ${FBOT_PY_WARN:-후보 없음}"; exit 1; }
T="$(mktemp -d "${TMPDIR:-/tmp}/scn-fbody.XXXXXX")"
export FPM_PTY_DIR="$T/pty" FPM_TMP_ROOT="$T/tmp" FPM_PTYHOST_SH="$PH" FPM_RUNNER=pty
mkdir -p "$FPM_PTY_DIR" "$FPM_TMP_ROOT"
trap '{ bash "$PH" stop; sleep 1; rm -rf "$T"; } >/dev/null 2>&1' EXIT
bash "$PH" backend 2>/dev/null | grep -q '"chosen": "conpty"' || { echo "백엔드가 conpty 가 아님: $(bash "$PH" backend 2>&1 | tail -1)"; exit 1; }
presence() {   # $1 = run_ref → present|absent|unknown
  "${FBOT_PY_ARGV[@]}" -c '
import importlib.util, sys
s = importlib.util.spec_from_file_location("fbot_state", sys.argv[1])
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
print(m.pty_presence(sys.argv[2]))' "$HOOKS/fbot-state.py" "$1" 2>&1 | tail -1 | tr -d '\r'
}
REF="fbot-body-probe"
bash "$PH" spawn --name "$REF" --cwd "$T" --interactive -- sh -c 'sleep 60' >"$T/spawn.out" 2>&1 \
  || { echo "몸체 창 생성 실패: $(tail -1 "$T/spawn.out")"; exit 1; }
got="$(presence "$REF")"
[ "$got" = "present" ] || { echo "살아 있는 창이 present 가 아님: $got"; exit 1; }
got="$(presence "no-such-body")"
[ "$got" = "absent" ] || { echo "없는 창이 absent 가 아님: $got"; exit 1; }
got="$(presence "bad ref!")"
[ "$got" = "unknown" ] || { echo "형식 위반 참조가 unknown 이 아님: $got"; exit 1; }
bash "$PH" kill --name "$REF" >/dev/null 2>&1
i=0; got=""; while [ $i -lt 25 ]; do got="$(presence "$REF")"; [ "$got" = "absent" ] && break; sleep 0.4; i=$((i+1)); done
[ "$got" = "absent" ] || { echo "닫은 창이 absent 로 안 바뀜: $got"; exit 1; }
echo "ok:scn-fbot-body-win"
