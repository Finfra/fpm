#!/bin/bash
# test_issue_trigger_tokens_issue732.sh — Issue732 ③ 이 repo Issue.md `* trigger:` 기계 판정 토큰 가드
#
# 왜: `* trigger: [after=…; done=…]` 는 prj3 매일 잡(issue-trigger.py run → issue.unhold-ready 발행, prj3#Issue1292)의
#   입력인데 prj1 쪽에는 형식 가드가 없었다(Issue728 «TDD 해당 없음»). 형식 오류는 prj3 잡에서 fail-closed(미충족 + 오류)로만
#   드러나 prj1 세션은 모르고, **없는 선행**(done= 번호 오타)은 평가기가 오류 없이 ⏳ 로 영원히 둔다 — 보류가 안 풀린다.
#
#   T1 평가기 해석 — env ISSUE_TRIGGER_PY → 정본 ${CLAUDE_DIR:-~/.claude}/mcp/aoa-mq/issue-trigger.py → repo 동거본
#      (mcp/aoa-mq — 그때 CLAUDE_DIR=plugins/fpm-core 라야 hooks/lib/issue-completion.py 를 찾는다)
#   T2 평가기 부재 fail-loud — ISSUE_TRIGGER_PY 가 없는 경로면 정본·동거본으로 넘어가지 않고 rc 1 + 사유
#   T3 픽스처 — 망가진 토큰 4종(없는 날짜·모르는 키·depends 아님·닫히지 않음) → 평가기 rc 1 · 오류 5건(4종 + 없는 선행 — prj3#Issue1303 부터 평가기가 직접 오류) ·
#      완료 섹션 토큰은 평가 밖 · md 링크 `[x](y)` 는 토큰 아님 · 정상 토큰은 충족
#   T4 픽스처 — 없는 번호를 가리킨 done= 은 평가기(1303 이후)도 오류로 두고, 가드도 독립으로 «선행 실재» 로 잡는다(이중 방어)
#   T5 실 Issue.md — 평가기 오류 0 · 선행 전부 실재(활성 대장 또는 _doc_work/Issue_OLD.md)
#   T6 동거본 평가기(소비자 배치)도 실 Issue.md 에 같은 판정
#
# 격리: 평가는 `eval`(판정만 — 발행·상태 기록 0). AOA_MQ_PROJECTS_DIR·AOA_MQ_DIR 는 임시 폴더
# 실행: bash scripts/test_issue_trigger_tokens_issue732.sh
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SELF_PRJ="${SELF_PRJ:-1}"
SB="$(mktemp -d "${TMPDIR:-/tmp}/trig732.XXXXXX")"
trap 'rm -rf "$SB"' EXIT
PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }

HOME_EVAL="${CLAUDE_DIR:-$HOME/.claude}/mcp/aoa-mq/issue-trigger.py"
CO_EVAL="$REPO/mcp/aoa-mq/issue-trigger.py"
CO_CLAUDE_DIR="$REPO/plugins/fpm-core"

# 평가기 해석 — "경로<TAB>CLAUDE_DIR" 1줄. 명시 env 가 없는 경로면 다음 후보로 넘어가지 않는다(fail-loud)
resolve_eval() {
  if [ -n "${ISSUE_TRIGGER_PY:-}" ]; then
    [ -f "$ISSUE_TRIGGER_PY" ] || { echo "평가기 없음: ISSUE_TRIGGER_PY=$ISSUE_TRIGGER_PY" >&2; return 1; }
    printf '%s\t%s\n' "$ISSUE_TRIGGER_PY" "${CLAUDE_DIR:-}"; return 0
  fi
  [ -f "$HOME_EVAL" ] && { printf '%s\t%s\n' "$HOME_EVAL" "${CLAUDE_DIR:-}"; return 0; }
  [ -f "$CO_EVAL" ] && { printf '%s\t%s\n' "$CO_EVAL" "$CO_CLAUDE_DIR"; return 0; }
  echo "평가기 없음: 정본 $HOME_EVAL · 동거본 $CO_EVAL 둘 다 부재" >&2
  return 1
}

# 프로젝트 인덱스 사본 — 이 repo 의 projects/* 를 복사하고 자기 번호는 이 작업트리로 덮는다(worktree 에서도 자기 대장을 본다)
mk_projects() {  # <dir> <self-path>
  mkdir -p "$1"
  [ -d "$REPO/projects" ] && find "$REPO/projects" -maxdepth 1 -type f -name '[0-9]*' -exec cp {} "$1/" \;
  # Issue770: 네이티브 Windows(Git Bash) 의 python 평가기는 `/c/…`(MSYS 표기)를 못 읽는다 — 인덱스에는 C:/… 로 적는다(POSIX 는 무변경)
  local sp="$2"
  command -v cygpath >/dev/null 2>&1 && sp="$(cygpath -m "$sp")"
  echo "$sp" > "$1/$SELF_PRJ"
}

# 가드 — 평가기 eval --json + 선행 실재 검사. 출력 마지막 줄 "SUMMARY tokens=N errors=E missing=M eval_rc=R"
# rc: 0 깨끗 · 1 오류·없는 선행 · 3 평가기 실행 실패(rc ≥2·JSON 아님)
guard() {  # <evaluator> <claude_dir> <projects_dir>
  local ev="$1" cd="$2" pd="$3" out rc
  out="$(env AOA_MQ_PROJECTS_DIR="$pd" AOA_MQ_DIR="$SB/mq" ${cd:+CLAUDE_DIR="$cd"} \
        python3 "$ev" eval --prj "$SELF_PRJ" --json 2>"$SB/eval.err")"; rc=$?
  printf '%s' "$out" > "$SB/eval.json"
  python3 - "$SB/eval.json" "$pd" "$SELF_PRJ" "$rc" <<'PY'
import json, os, re, sys
from pathlib import Path
src, pd, self_prj, rc = sys.argv[1], Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
if rc >= 2:
    print(f"SUMMARY tokens=0 errors=0 missing=0 eval_rc={rc}"); sys.exit(3)
try:
    items = json.loads(Path(src).read_text() or "null")
    assert isinstance(items, list)
except Exception as e:  # noqa: BLE001
    print(f"평가기 출력이 JSON 목록이 아니다: {e}"); print(f"SUMMARY tokens=0 errors=0 missing=0 eval_rc={rc}"); sys.exit(3)
prjs = {f.name: Path(os.path.expanduser(f.read_text().strip())) for f in pd.iterdir() if f.is_file() and f.read_text().strip()}
ARCH = ("_doc_work/Issue_OLD.md", "_doc_work/issue_OLD.md")
def exists(prj, iid):
    """선행 실재 — 대장(Issue.md·Req 는 Request.md) 또는 아카이브에 `## <iid>:` 머리가 있는가. 대장 접근 불가는 None(평가기가 이미 «판정 불가» 오류)."""
    root = prjs.get(prj)
    if root is None:
        return None
    head = re.compile(r"^#{2,}\s+" + re.escape(iid) + r":", re.M)
    files = ["Request.md" if iid.startswith("Req") else "Issue.md", *ARCH]
    seen = False
    for rel in files:
        try:
            if head.search((root / rel).read_text()):
                return True
            seen = True
        except OSError:
            continue
    return False if seen else None
errors = missing = 0
for it in items:
    for e in it.get("errors", []):
        errors += 1
        print(f"오류 prj{it['prj']}#{it['issue']} — {e}")
    for part in it.get("tokens", "").split(";"):
        k, _, v = part.partition("=")
        if k.strip() != "done":
            continue
        for r in [x.strip().replace("`", "") for x in v.split(",") if x.strip()]:
            m = re.fullmatch(r"(?:prj(\w+)#)?((?:Issue|Req)\d+(?:_\d+)*)", r)
            if not m:
                continue  # 형식 오류는 평가기 몫
            if exists(m.group(1) or it["prj"], m.group(2)) is False:
                missing += 1
                print(f"없는 선행 prj{it['prj']}#{it['issue']} — done={r} 이 대장·아카이브 어디에도 없다(영원히 ⏳)")
print(f"SUMMARY tokens={len(items)} errors={errors} missing={missing} eval_rc={rc}")
sys.exit(1 if errors or missing else 0)
PY
}

summary() { grep '^SUMMARY' <<<"$1" | tail -1; }

echo "== T1 평가기 해석 =="
line="$(resolve_eval)" || line=""
EV="${line%%$'\t'*}"; EV_CD="${line#*$'\t'}"
if [ -n "$EV" ] && [ -f "$EV" ]; then ok "평가기: $EV${EV_CD:+ (CLAUDE_DIR=$EV_CD)}"; else fail "평가기를 찾지 못함"; fi
if [ -f "$CO_EVAL" ] && [ -f "$CO_CLAUDE_DIR/hooks/lib/issue-completion.py" ]; then
  ok "repo 동거본 평가기·번들 issue-completion 실재"
else
  fail "repo 동거본 평가기 또는 번들 hooks/lib/issue-completion.py 부재"
fi

echo "== T2 평가기 부재 fail-loud =="
msg="$(ISSUE_TRIGGER_PY="$SB/no/such.py" resolve_eval 2>&1 >/dev/null)"; rc=$?
[ "$rc" -eq 1 ] && ok "명시 env 가 없는 경로 → rc 1" || fail "명시 env 부재가 rc=$rc"
grep -q "평가기 없음" <<<"$msg" && ok "사유 «평가기 없음» 출력" || fail "사유 없음: $msg"
msg="$(bash -c "$(declare -f resolve_eval); unset ISSUE_TRIGGER_PY; HOME_EVAL='$SB/none/x.py'; CO_EVAL='$SB/none/y.py'; resolve_eval" 2>&1 >/dev/null)"; rc=$?
[ "$rc" -eq 1 ] && grep -q "둘 다 부재" <<<"$msg" && ok "정본·동거본 둘 다 없음 → rc 1 + 사유" || fail "둘 다 부재 rc=$rc msg=$msg"

[ -n "$EV" ] && [ -f "$EV" ] || { echo "결과: PASS $PASS · FAIL $((FAIL + 1)) (평가기 없음 — 이후 생략)"; exit 1; }

echo "== T3·T4 픽스처 =="
FX="$SB/fx"; mkdir -p "$FX"
cat > "$FX/Issue.md" <<'MD'
# 🚧 진행중

## Issue10: 없는 날짜
* trigger: [after=2026-13-01] 설명

## Issue11: 모르는 키
* trigger: [when=2026-11-17] 설명

## Issue12: depends 아님
* trigger: [done=#706] 설명

## Issue13: 닫히지 않음
* trigger: [after=2026-11-17; done=Issue1 설명

## Issue14: md 링크는 토큰 아님
* trigger: [계획서](_doc_work/plan/x.md) 가 승인되면

# ⏸️ 보류

## Issue15: 정상 — 지난 날짜·완료 선행
* trigger: [after=2000-01-01; done=Issue1] 설명

## Issue16: 없는 선행
* trigger: [done=Issue__NOPE__] 설명

# ✅ 완료

## Issue1: 선행 (해결: 2026-11-01, commit: abc1234) ✅
* trigger: [bogus=1] 완료 섹션은 평가 밖
MD
# 없는 번호는 실행 때 채운다 — 리터럴 번호는 커밋 태그 검사(Issue325)가 오타로 본다
perl -pi -e "s/__NOPE__/99999/" "$FX/Issue.md"
FXP="$SB/fxp"; mkdir -p "$FXP"; fxn="$FX"; command -v cygpath >/dev/null 2>&1 && fxn="$(cygpath -m "$FX")"; echo "$fxn" > "$FXP/$SELF_PRJ"   # Windows 는 C:/… 표기(Issue770)
out="$(guard "$EV" "$EV_CD" "$FXP")"; grc=$?
s="$(summary "$out")"
grep -q "eval_rc=1" <<<"$s" && ok "망가진 토큰 → 평가기 rc 1" || fail "평가기 rc 기대 1: $s"
grep -q "errors=5 " <<<"$s" && ok "오류 5건(Issue10~13 + 없는 선행 Issue16)" || fail "오류 수 기대 5: $s"$'\n'"$out"
for i in 10 11 12 13; do
  grep -q "^오류 prj$SELF_PRJ#Issue$i " <<<"$out" && ok "Issue$i 오류 지적" || fail "Issue$i 오류 미지적"
done
grep -q "Issue14" <<<"$out" && fail "md 링크를 토큰으로 봄" || ok "md 링크 trigger 는 평가 밖"
grep -q "#Issue1 " <<<"$out" && fail "완료 섹션 토큰을 평가함" || ok "완료 섹션 토큰은 평가 밖"
python3 -c "import json,sys; it={i['issue']:i for i in json.load(open(sys.argv[1]))}; sys.exit(0 if it['Issue15']['ok'] else 1)" "$SB/eval.json" \
  && ok "정상 토큰(Issue15) 충족" || fail "정상 토큰 미충족"
grep -q "^없는 선행 prj$SELF_PRJ#Issue16 " <<<"$out" && ok "없는 선행(픽스처 Issue16 의 done=) 가드가 잡음" || fail "없는 선행 미검출"
grep -q "missing=1 " <<<"$s" && ok "없는 선행 1건만" || fail "missing 기대 1: $s"
[ "$grc" -eq 1 ] && ok "가드 rc 1" || fail "가드 rc=$grc"

echo "== T5 실 Issue.md (해석된 평가기) =="
RP="$SB/rp"; mk_projects "$RP" "$REPO"
out="$(guard "$EV" "$EV_CD" "$RP")"; grc=$?
s="$(summary "$out")"
echo "    $s"
[ "$grc" -eq 0 ] && ok "평가기 오류 0 · 선행 전부 실재" || fail "실 Issue.md 가드 rc=$grc"$'\n'"$out"

echo "== T6 실 Issue.md (repo 동거본 평가기 — 소비자 배치) =="
out2="$(guard "$CO_EVAL" "$CO_CLAUDE_DIR" "$RP")"; grc2=$?
s2="$(summary "$out2")"
[ "$grc2" -eq 0 ] && ok "동거본 평가기도 오류 0" || fail "동거본 가드 rc=$grc2"$'\n'"$out2"
[ "${s#SUMMARY }" = "${s2#SUMMARY }" ] && ok "정본·동거본 판정 일치 ($s2)" || fail "판정 갈림: 해석본 «${s}» · 동거본 «${s2}»"

echo "결과: PASS $PASS · FAIL $FAIL"
[ "$FAIL" -eq 0 ]
