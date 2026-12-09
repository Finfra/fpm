#!/usr/bin/env bash
# session-send.sh — 세션 간 pull 통신 발신부 (hook 아님, 사람·스크립트가 실행), F3-1
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 script 는 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# 발동: 직접 호출할 때만. settings.json 에 배선하지 않는다.
# no-op: 해당 없음.
#
# Usage:
#   bash ~/.claude/hooks/session-send.sh <수신 프로젝트 경로> "<내용>" [발신자명]
#   ex) bash ~/.claude/hooks/session-send.sh ~/_git/fpm "Issue320 검토 부탁"
#
# ⚠️ 큐 파일을 직접 만들지 말 것 — 원자적 쓰기(◆P2)가 깨지면 pull 이 push 보다 유실률이 높아진다.
#   여기서만 만든다: `.tmp` 에 **완전히 기록한 뒤 mv**(같은 파일시스템 rename = 원자적).
#   파일명 = <단조 시각><나노초/PID><발신자>.json — 동시 발신 충돌 방지 + 수신 순서 보장.

set -euo pipefail

TARGET="${1:-}"
BODY="${2:-}"
FROM="${3:-$(basename "$PWD")}"

if [ -z "$TARGET" ] || [ -z "$BODY" ]; then
  sed -n '/^# Usage:/,/^#$/p' "$0" | sed 's/^# \{0,2\}//'
  exit 2
fi

# 수신 주소 = 대상 프로젝트 **경로**의 해시. 세션 id 는 매번 바뀌어 주소가 될 수 없다.
TARGET_ABS=$(cd "${TARGET/#\~/$HOME}" 2>/dev/null && pwd) || {
  printf '❌ 수신 경로를 찾을 수 없다: %s\n' "$TARGET" >&2; exit 1; }

INBOX_ROOT="${SESSION_INBOX_ROOT:-$HOME/.claude/.session-inbox}"
key=$(printf '%s' "$TARGET_ABS" | /sbin/md5 -q 2>/dev/null || printf '%s' "$TARGET_ABS" | md5sum | cut -d' ' -f1)
BOX="$INBOX_ROOT/${key:0:8}"
mkdir -p "$BOX"

# 단조 증가 파일명 — 초 단위로는 동시 발신이 충돌하므로 PID+RANDOM 을 덧붙인다
stamp=$(date -u +%Y%m%dT%H%M%S)
uniq="${stamp}-$$-${RANDOM}"
name="${uniq}-$(printf '%s' "$FROM" | tr -c 'A-Za-z0-9_-' '-').json"
tmp="$BOX/$name.tmp"

# ① .tmp 에 완전 기록
BODY="$BODY" FROM="$FROM" SRC="$PWD" python3 -c '
import json, os, sys, datetime
json.dump({
    "from": os.environ["FROM"],
    "from_path": os.environ["SRC"],
    "ts": datetime.datetime.now().astimezone().isoformat(),
    "body": os.environ["BODY"],
}, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
' "$tmp"

# ② 원자적 이동 — 수신측은 *.json 만 스캔하므로 이 순간 전에는 보이지 않는다
mv "$tmp" "$BOX/$name"

printf '📤 발신 완료 → %s\n   수신함: %s/%s\n' "$TARGET_ABS" "$BOX" "$name"
