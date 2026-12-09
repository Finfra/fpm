#!/usr/bin/env bash
# Issue783 B5 — launchd 가 hub 를 띄울 때도 인터프리터는 해석 SSOT(sh/fbot-python.sh)를 거친다.
#   실측(2026-12-07): plist 가 /opt/homebrew/bin/python3 를 박아 두었는데 brew 가 3.15 로 올라가며(11-14)
#   PyYAML 이 없는 인터프리터가 hub 가 됐다 → hub 📡 구독 탭(/topics-data) «PyYAML 이 없다» 로 전면 실패.
#   nohup 경로(fpm-hub-paths.sh HUB_PY_ARGV)는 해석기를 쓰는데 launchd 경로만 하드코딩 — 판정이 두 곳으로 갈렸다.
#   계약: sh/fpm-hub-launch.sh 가 HUB_PY_ARGV 로 server.py 를 exec 한다(--dry-run 은 argv 만 출력).
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
L="$REPO/sh/fpm-hub-launch.sh"
pass=0; fail=0
ok(){ echo "  ok   $1"; pass=$((pass+1)); }
ng(){ echo "  FAIL $1"; fail=$((fail+1)); }

[ -f "$L" ] && ok "sh/fpm-hub-launch.sh 존재" || ng "sh/fpm-hub-launch.sh 존재"
# FBOT_PYTHON(사용자 고정값)을 그대로 따르는지 — 기본 후보와 다른 이름의 실행 가능한 인터프리터로 본다
alt="$(. "$REPO/sh/fbot-python.sh"; fbot_resolve_python 2>/dev/null && "${FBOT_PY_ARGV[@]}" -c 'import sys;print(sys.executable)')"
out="$(FBOT_PYTHON="$alt" bash "$L" --dry-run 2>/dev/null)"
case "$out" in "$alt "*"/services/hub/server.py") ok "FBOT_PYTHON 지정 → 그 인터프리터로 server.py";; *) ng "FBOT_PYTHON 지정 → argv='$out' 기대 '$alt …'";; esac
exp="$(. "$REPO/sh/fbot-python.sh"; fbot_resolve_python 2>/dev/null && printf '%s' "${FBOT_PY_ARGV[*]}")"
out2="$(bash "$L" --dry-run 2>/dev/null)"
case "$out2" in "$exp "*"/services/hub/server.py") ok "기본 → 해석기 결과($exp)";; *) ng "기본 → argv='$out2' 기대 '$exp …'";; esac
grep -q 'exec "\${HUB_PY_ARGV\[@\]}"' "$L" && ok "exec 로 교체(launchd KeepAlive 가 python 을 직접 감시)" || ng "exec 사용"
echo; echo "PASS=$pass FAIL=$fail"; [ "$fail" -eq 0 ]
