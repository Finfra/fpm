#!/usr/bin/env bash
# fbot-bootstrap.sh — aoa 데이터 루트 최초 생성 (prj3#Issue451 ②·멱등)
#
# 왜 필요한가 (2026-08-26 fg1 실측):
#   fbot 진입점(fbot-state.py·fbot-lead.py·fbot-hr-gate.py)은 registry.db·policy.yml 이
#   없으면 fail-loud 로 죽는다. 그 자체는 옳은 설계지만 — **아무도 그 둘을 만들지 않았다.**
#   개발 머신에는 prj5 작업 산출물로 우연히 존재했을 뿐이라, 소비자는 설치를 끝내고도
#   진입점 전부가 rc!=0 인 상태를 받는다. "설치는 됐는데 안 된다" 는 무신호 실패다.
#
# 무엇을 만드는가
#   1. $AOA_DIR                      (기본 ~/.claude/data/aoa)
#   2. registry.db · learn.db        mcp/aoa-memory/store.py 의 DDL 로 생성 — DDL 복제 금지
#   3. policy.yml                    data/template/aoa-policy.default.yml 기준. **비파괴**:
#                                      부재 → 통째 복사 / 존재 → 없는 키만 덧붙임
#   4. ~/.claude/data/decision-authority.yml  data/template/decision-authority.yml 기준. 부재일 때만
#                                      복사(Issue566 — mq [컨펌] 게이트가 읽는 정책)
#
# 사용: bash sh/fbot-bootstrap.sh [--dry-run]
#   env: AOA_MEMORY_DIR (데이터 루트) · FBOT_PYTHON (python3 절대경로)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"

info() { printf '\033[36m[fbot-bootstrap]\033[0m %s\n' "$1"; }
warn() { printf '\033[33m[fbot-bootstrap]\033[0m %s\n' "$1"; }
err()  { printf '\033[31m[fbot-bootstrap]\033[0m %s\n' "$1" >&2; }

DRY=0
[[ "${1:-}" == "--dry-run" ]] && DRY=1

# ── python3 해석 (prj3#Issue451 ① 과 동일 계약 — 절대경로 하드코딩 금지) ──
#   Issue436: 후보 목록이 /opt/homebrew/… 등 **Unix 경로뿐**이라 Windows 에는 대안이 없었고,
#   `command -v` 는 MS Store 스텁을 실물로 통과시켰다. 해석은 sh/fbot-python.sh 가 SSOT 다.
# shellcheck source=sh/fbot-python.sh
source "$REPO_DIR/sh/fbot-python.sh"
# store.py 가 sqlite3 를 요구한다 — "실행되는 python" 이 아니라 "이 일을 할 수 있는 python" 을 고른다.
if ! fbot_resolve_python sqlite3; then
    if [[ -n "${FBOT_PY_WARN:-}" ]]; then
        # FBOT_PY_ENFORCE=1 에서 기준(3.14) 미달 (Issue642)
        err "🚨 python 기준 미달 — $FBOT_PY_WARN"
    else
        err "🚨 쓸 수 있는 python 없음 — 후보 전멸: ${FBOT_PY_REJECT:-없음}"
        err "   조치: python 을 PATH 에 두거나 FBOT_PYTHON 으로 절대경로를 지정하라"
    fi
    exit 1
fi
# Issue642: 기준(3.14) 미달이지만 채택됨(기본은 경고만). 정지하려면 FBOT_PY_ENFORCE=1
if [[ -n "${FBOT_PY_WARN:-}" ]]; then warn "python 기준 미달 — $FBOT_PY_WARN"; fi
PY=("${FBOT_PY_ARGV[@]}")
# 채택 근거를 남긴다 (Issue436 ⓑ) — 스텁을 걸러낸 사실이 출력에 보이지 않으면 진단이 불가능하다.
# ⚠️ `[[ ]] && cmd` 형태로 쓰면 set -e 하에서 조건 거짓일 때 rc=1 로 스크립트가 죽는다.
if [[ -n "$FBOT_PY_REJECT" ]]; then info "python 후보 탈락: $FBOT_PY_REJECT"; fi

AOA_DIR="${AOA_MEMORY_DIR:-$HOME/.claude/data/aoa}"
STORE_PY="$REPO_DIR/mcp/aoa-memory/store.py"
# Issue449: 템플릿은 **런타임 데이터 디렉토리 밖**에 둔다. 종전 위치(data/aoa/)는 gitignore·
#   publishable 양쪽 규칙이 디렉토리 단위로 도는 곳이라, 한쪽을 만족시키면 다른 쪽이 깨졌다
#   (gitignore 축 = Issue447, 미러 배포 축 = Issue449). 배치를 고치는 것이 뿌리 제거다.
POLICY_SRC="$REPO_DIR/data/template/aoa-policy.default.yml"
# 이행 폴백(읽기 전용) — 구버전 클론에는 옛 경로만 있다. 새 경로가 있으면 그쪽이 항상 이긴다.
[[ -f "$POLICY_SRC" ]] || POLICY_SRC="$REPO_DIR/data/aoa/policy.default.yml"
POLICY_DST="$AOA_DIR/policy.yml"

[[ -f "$STORE_PY"   ]] || { err "🚨 store.py 부재: $STORE_PY (저장소 손상?)"; exit 1; }
# ⚠️ 정책 템플릿 가드는 여기 두지 않는다 (Issue447 ⓓ) — 템플릿 부재는 스토어 생성과 무관한데
#   앞에 두는 바람에 registry.db·learn.db 생성까지 함께 막았다. 3단계 직전으로 내렸다.

info "python3   : ${PY[*]}"
info "데이터 루트: $AOA_DIR"
if [[ "$DRY" -eq 1 ]]; then info "--dry-run — 아무것도 만들지 않고 종료"; exit 0; fi

# ── 1·2. 스토어 생성 (멱등 — store.py 가 CREATE TABLE IF NOT EXISTS 로 보장) ──
mkdir -p "$AOA_DIR"
if AOA_MEMORY_DIR="$AOA_DIR" "${PY[@]}" "$STORE_PY"; then
    info "스토어 준비 완료 (registry.db · learn.db)"
else
    # Issue436 ⓓ: FTS5 를 **실제로 검사한 뒤에만** 그 원인을 말한다.
    #   종전엔 실패하면 무조건 "FTS5 미탑재면 sqlite3 빌드 교체" 를 띄웠다. jpc1 실측에서
    #   FTS5 는 멀쩡했고(가상테이블 생성 통과) 진짜 원인은 인터프리터였다 — 오진을 유도했다.
    if "${PY[@]}" -c "
import sqlite3, sys
c = sqlite3.connect(':memory:')
n = c.execute(\"SELECT count(*) FROM pragma_compile_options WHERE compile_options LIKE 'ENABLE_FTS5%'\").fetchone()[0]
sys.exit(0 if n else 1)
" 2>/dev/null; then
        err "🚨 스토어 생성 실패 — 위 오류 참조 (FTS5 는 정상이다. 다른 원인을 볼 것)"
    else
        err "🚨 스토어 생성 실패 — FTS5 미탑재 확인됨: ${PY[*]} 의 sqlite3 빌드를 FTS5 포함본으로 교체할 것"
    fi
    exit 1
fi

# ── 3. policy.yml — 비파괴 병합 ──
# Issue576 — prj3 정본이 있는 머신(개발 머신)에서는 운영 aoa 폴더에 사본을 만들지 않는다.
#   fbot 로더는 «aoa 폴더 → ~/.claude/data/aoa/policy.yml(prj3 정본) → policy_org» 순이라, aoa 폴더가
#   정본 폴더와 다른데 사본을 두면 그 사본이 정본을 **가린다**(2026-09-27 18:41 실측 — prj3 정책 개정이 운영에
#   안 닿았다, prj3#Issue755·757). 소비자는 aoa 폴더 기본값이 곧 정본 자리라 아래 종전 경로를 탄다.
#   이미 있는 사본은 건드리지 않는다(값을 되돌리면 안 된다) — 경고만 하고 제거는 사람 몫이다.
POLICY_CANON="$HOME/.claude/data/aoa/policy.yml"
_canon_dir="$(cd "$(dirname "$POLICY_CANON")" 2>/dev/null && pwd -P || true)"
_aoa_real="$(cd "$AOA_DIR" 2>/dev/null && pwd -P || true)"
SKIP_POLICY=0
if [[ -f "$POLICY_CANON" && -n "$_canon_dir" && "$_canon_dir" != "$_aoa_real" ]]; then
    SKIP_POLICY=1
    info "policy.yml: prj3 정본 사용 — $POLICY_CANON (aoa 폴더에 사본을 만들지 않는다, Issue576)"
    if [[ -f "$POLICY_DST" ]]; then
        warn "⚠️ 그림자 사본 존재: $POLICY_DST — 로더가 정본 대신 이것을 읽는다. 제거 권장(값은 정본에서 관리)"
    fi
fi
# Issue585 — HOME 만 바꾼 샌드박스가 상속한 AOA_MEMORY_DIR(운영 aoa 폴더)에 쓰는 경로.
#   임시 HOME 에는 정본이 없어 위 판정이 «소비자» 로 떨어지고, 사본이 운영 폴더에 생겨 prj3 정본을 다시 가렸다
#   (2026-09-28 22:41 실측 — 테스트의 install.sh → 여기). 판정: HOME 이 계정 홈과 다르고(= 누가 HOME 을 바꿨다)
#   데이터 루트가 그 HOME 밖이면 «HOME 과 데이터 루트가 다른 머신 문맥» — policy 를 쓰지 않는다.
#   계정 홈 그대로 HOME 밖 데이터 루트를 쓰는 사용자는 종전대로 만든다. 샌드박스에서 일부러 원하면 옵트인.
_acct_home="$(eval echo "~$(id -un)" 2>/dev/null || true)"
_acct_real="$(cd "$_acct_home" 2>/dev/null && pwd -P || true)"
_home_real="$(cd "$HOME" 2>/dev/null && pwd -P || true)"
if [[ "$SKIP_POLICY" -eq 0 && "${FBOT_BOOTSTRAP_EXTERNAL_POLICY:-0}" != 1 \
      && -n "$_home_real" && -n "$_aoa_real" && "$_home_real" != "$_acct_real" \
      && "$_aoa_real" != "$_home_real" && "$_aoa_real" != "$_home_real"/* ]]; then
    SKIP_POLICY=1
    warn "policy.yml: 건너뜀 — HOME($HOME)이 계정 홈과 다른데 데이터 루트($AOA_DIR)가 그 밖이다 (Issue585)"
    warn "   샌드박스가 운영 폴더를 상속한 문맥으로 본다. 의도한 것이면 FBOT_BOOTSTRAP_EXTERNAL_POLICY=1 로 재실행"
fi
# 여기서야 템플릿이 필요하다. 부재는 여전히 실패지만 **스토어는 이미 만들어진 뒤**라,
# 소비자는 "전부 실패" 가 아니라 "policy 만 남았다" 는 정확한 상태를 받는다.
if [[ "$SKIP_POLICY" -eq 1 ]]; then
    :
elif [[ ! -f "$POLICY_SRC" ]]; then
    err "🚨 정책 템플릿 부재: $POLICY_SRC"
    err "   스토어(registry.db · learn.db)는 생성됐다 — 남은 것은 policy.yml 뿐이다"
    err "   조치: 저장소를 최신으로 갱신하라(git pull). 그래도 없으면 배포 누락이다"
    exit 1
elif [[ ! -f "$POLICY_DST" ]]; then
    cp "$POLICY_SRC" "$POLICY_DST"
    info "policy.yml 생성: $POLICY_DST (템플릿 복사 — 값은 자유롭게 편집)"
else
    # 기존 파일의 키 집합을 뽑아, 템플릿에만 있는 키를 말미에 덧붙인다.
    # 기존 줄은 한 줄도 건드리지 않는다 — 운영자가 조정한 값을 되돌리면 안 된다.
    missing="$(AOA_POLICY_SRC="$POLICY_SRC" AOA_POLICY_DST="$POLICY_DST" "${PY[@]}" - <<'PYEOF'
import os, re
src, dst = os.environ["AOA_POLICY_SRC"], os.environ["AOA_POLICY_DST"]
key = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):")
have = set()
for line in open(dst, encoding="utf-8"):
    m = key.match(line)
    if m:
        have.add(m.group(1))
out = []
for line in open(src, encoding="utf-8"):
    m = key.match(line)
    if m and m.group(1) not in have:
        out.append(line.rstrip("\n"))
print("\n".join(out))
PYEOF
)"
    if [[ -n "$missing" ]]; then
        {
            printf '\n# ── 아래는 sh/fbot-bootstrap.sh 가 덧붙인 기본값 (%s) ──\n' "$(date '+%Y.%m.%d')"
            printf '%s\n' "$missing"
        } >> "$POLICY_DST"
        info "policy.yml 에 누락 키 추가 ($(printf '%s\n' "$missing" | grep -c . )건) — 기존 값 보존"
    else
        info "policy.yml 이미 완비 — 변경 없음"
    fi
fi

# ── 4. decision-authority.yml — 결정 권한 정책 (Issue566, prj3#Issue756) ──
# mq 등록 helper(mcp/aoa-mq/aoa-mq-enqueue.sh)가 `[컨펌]` 마다 읽는다. 부재면 helper 가 fail-loud
# 로 거부해 소비자의 `[컨펌]` 이 전건 막힌다 — helper 는 배송하고 정책은 아무도 놓지 않던 자리다.
# 위치 해석은 helper 와 **같은 식**이어야 한다(AOA_DECISION_POLICY > ~/.claude/data/…).
# policy.yml 과 달리 키 병합은 하지 않는다: 이 파일은 평탄 키 2개뿐이고, 값(H 분류 목록) 자체가
# 운영자의 방침이라 템플릿 값을 덧붙이면 그 방침을 몰래 넓히게 된다. 부재일 때만 놓는다.
DECISION_SRC="$REPO_DIR/data/template/decision-authority.yml"
DECISION_DST="${AOA_DECISION_POLICY:-$HOME/.claude/data/decision-authority.yml}"
if [[ -f "$DECISION_DST" ]]; then
    info "decision-authority.yml 이미 있음 — 변경 없음 ($DECISION_DST)"
elif [[ ! -f "$DECISION_SRC" ]]; then
    err "🚨 결정 권한 정책 템플릿 부재: $DECISION_SRC"
    err "   이대로면 mq [컨펌] 등록이 전부 거부된다 — 저장소를 최신으로 갱신하라(git pull)"
    exit 1
else
    mkdir -p "$(dirname "$DECISION_DST")"
    cp "$DECISION_SRC" "$DECISION_DST"
    info "decision-authority.yml 생성: $DECISION_DST (mq [컨펌] 등급 게이트용)"
fi

# ── 5. 총괄 개체 seed — 머신 매핑 기반 멱등 등재 (Issue755) ──
# 재설치하면 원장이 빈 스키마로 다시 생겨 총괄핀봇이 0명이 된다(2026-11-14 jma·fg1 실측). 총괄 조회
# (fbot-chief-report resolve_bot_id)는 0건 fail-loud 라 보고·결정 경로가 전부 멈춘다.
# 개체명은 머신마다 다르게 둔다(prj3 fbot-arch §명명된 개체). 그 대응에 호스트명이 들어가므로 공개 미러로
# 나가는 이 저장소에는 둘 수 없다(tdd/machines.yml 선례) → **사용자 로컬 매핑 파일**을 읽는다.
# 기본 위치는 ~/.claude 밖 — ~/.claude 를 지우고 재설치해도 남는 자리여야 의미가 있다.
#   형식: `<host> <bot_id> <호칭>` 한 줄씩 · `#` 주석 · host 는 FBOT_MACHINE 또는 hostname 첫 마디(fbot-outbox this_machine 과 같은 판정)
# 판정: 상비 총괄(role=chief·parent NULL) 0명 + 매핑 있음 → 등재 · 같은 id 있음 → no-op ·
#       다른 id 있음 → 경고만(갈림 — 어느 쪽이 맞는지 코드가 못 정한다) · 매핑 없음 → 경고(설치 rc 0 유지)
MACHINES_FILE="${FBOT_MACHINES_FILE:-$HOME/.config/fpm/fbot-machines.txt}"
STATE_PY="$REPO_DIR/plugins/fpm-core/hooks/fbot-state.py"
seed_plan="$("${PY[@]}" - "$AOA_DIR/registry.db" "$MACHINES_FILE" <<'PYEOF'
import os, socket, sqlite3, sys
db, mapf = sys.argv[1], sys.argv[2]
host = (os.environ.get("FBOT_MACHINE") or socket.gethostname().split(".")[0]).strip()
want = None
if os.path.isfile(mapf):
    for line in open(mapf, encoding="utf-8"):
        parts = line.split("#", 1)[0].split()
        if len(parts) >= 3 and parts[0].lower() == host.lower():
            want = (parts[1], " ".join(parts[2:]))
            break
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
have = [r[0] for r in con.execute(
    "SELECT bot_id FROM bot WHERE role='chief' AND parent_bot_id IS NULL ORDER BY bot_id")]
if want is None:
    print("\t".join(["nomap", host, ",".join(have)]))
elif not want[0].startswith("fbot-chief-"):
    print("\t".join(["badid", host, want[0]]))
elif want[0] in have:
    print("\t".join(["same", host, want[0]]))
elif have:
    print("\t".join(["diverge", host, want[0], ",".join(have)]))
else:
    print("\t".join(["register", host, want[0], want[1]]))
PYEOF
)" || seed_plan="error"
IFS=$'\t' read -r seed_act seed_host seed_a seed_b <<<"$seed_plan"
case "$seed_act" in
    register)
        if [[ ! -f "$STATE_PY" ]]; then
            warn "총괄 미등재 — fbot-state.py 부재: $STATE_PY"
        elif AOA_MEMORY_DIR="$AOA_DIR" "${PY[@]}" "$STATE_PY" register --bot-id "$seed_a" --role chief \
                --title "${seed_b}(총괄핀봇)" --state checkout >/dev/null; then
            info "총괄 등재: $seed_a (${seed_b}) — 머신 $seed_host · 매핑 $MACHINES_FILE"
        else
            warn "총괄 등재 실패: $seed_a — 위 오류 참조"
        fi ;;
    same)    info "총괄 이미 등재됨: $seed_a — 변경 없음" ;;
    diverge) warn "총괄 갈림 — 매핑($MACHINES_FILE)은 $seed_a, 원장은 $seed_b. 원장을 바꾸지 않는다 — 어느 쪽이 맞는지 사람이 정한다" ;;
    badid)   warn "총괄 미등재 — 매핑의 $seed_host 행 id '$seed_a' 가 fbot-chief- 로 시작하지 않는다 ($MACHINES_FILE)" ;;
    nomap)
        if [[ -n "$seed_a" ]]; then
            info "총괄 등재돼 있음: $seed_a (매핑 $MACHINES_FILE 에 $seed_host 행 없음 — 변경 없음)"
        else
            warn "총괄 미등재 — 매핑 $MACHINES_FILE 에 '$seed_host <bot_id> <호칭>' 행이 없다. 추가한 뒤 bootstrap 을 다시 돌릴 것"
            warn "   (총괄이 0명이면 보고·결정 경로가 fail-loud 로 멈춘다 — ex) '$seed_host fbot-chief-<이름> <호칭>')"
        fi ;;
    *)       warn "총괄 seed 판정 실패 — 원장·매핑을 확인할 것 ($AOA_DIR/registry.db · $MACHINES_FILE)" ;;
esac

printf '\n✅ fbot 데이터 루트 준비 완료: %s\n' "$AOA_DIR"
printf '   확인: AOA_MEMORY_DIR=%s %s <plugin>/hooks/fbot-state.py list\n' "$AOA_DIR" "${PY[*]}"
