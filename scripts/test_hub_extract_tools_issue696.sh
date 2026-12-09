#!/usr/bin/env bash
# test_hub_extract_tools_issue696.sh — Issue696 hub 추출 검증 도구 회귀 테스트
#
# 대상: scripts/hub-route-inventory.py (라우트 인벤토리 스냅샷·diff) ·
#       scripts/hub-patch-check.py (테스트 패치 지점 점검 · 상수 동일성 · 이동 함수 self 잔존)
# 왜: server.py 를 쪼갤 때 «라우트 순서·패턴 불변» 과 «테스트 속성 패치가 이동 뒤에도 효과 있음» 을
#     기계가 잡아야 한다(설계 _doc_arch/hub-server-modules.md 3.3 ①d·e, 3.4). 도구가 틀리면 거짓 green 이므로
#     합성 fixture 로 «잡아야 할 것을 잡는가 / 잡으면 안 되는 것을 안 잡는가» 를 먼저 확인한다.
#
# 사용: bash scripts/test_hub_extract_tools_issue696.sh
#       HUB_TOOLS_DIR=<빈 폴더> bash …   (red 관측용 — 도구가 없으면 전부 실패해야 한다)
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
TOOLS="${HUB_TOOLS_DIR:-$ROOT/scripts}"
# 인터프리터는 해석 단일 지점(sh/fbot-python.sh) — 맨 python3 금지 (재생목록 #105)
# shellcheck source=../sh/fbot-python.sh
. "$ROOT/sh/fbot-python.sh"
fbot_resolve_python || { echo "python 해석 실패" >&2; exit 2; }
PY=("${FBOT_PY_ARGV[@]}")
INV="$TOOLS/hub-route-inventory.py"
PCK="$TOOLS/hub-patch-check.py"

PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); echo "  ok   $1"; }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL $1"; }
# expect <기대 rc> <이름> <명령...>
expect() {
    local want="$1" name="$2"; shift 2
    "$@" >"$TMP/last.out" 2>&1; local rc=$?
    if [ "$rc" = "$want" ]; then ok "$name"; else bad "$name (rc=$rc, 기대 $want)"; sed 's/^/       | /' "$TMP/last.out" | head -6; fi
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
export FPM_TMP_ROOT="$TMP/state"

# ---------------------------------------------------------------- fixture
mk_server() {   # <디렉토리> : 라우트 3개짜리 합성 server.py
    mkdir -p "$1"
    cat >"$1/server.py" <<'EOF'
import threading
FOO = "foo"
BIG = """
""" + "\n".join("line%d" % i for i in range(60)) + "\n"
projects = {}
def _read_foo():
    return FOO
class Handler:
    def do_GET(self):
        if not self._host_gate():
            return
        parsed = self.path
        if parsed.path == "/a":
            self._handle_a(parsed)
            return
        if parsed.path.startswith("/b/"):
            if parsed.path.endswith("/x"):
                self._handle_bx(parsed)
                return
            self._handle_b(parsed)
            return
        if parsed.path == "/c":
            self._handle_c(parsed)
            return
    def do_POST(self):
        parsed = self.path
        if parsed.path == "/p":
            self._handle_p(parsed)
            return
EOF
}

# ======================================================== 1. 라우트 인벤토리
echo "[1] 라우트 인벤토리"
S1="$TMP/s1"; mk_server "$S1"
expect 0 "스냅샷 생성" "${PY[@]}" "$INV" --server "$S1/server.py" --out "$TMP/base.json"
expect 0 "동일 소스 diff 0" "${PY[@]}" "$INV" --server "$S1/server.py" --diff "$TMP/base.json"
if grep -q '"/b/"' "$TMP/base.json" && grep -q '"/x"' "$TMP/base.json" && grep -q '_handle_bx' "$TMP/base.json"; then
    ok "중첩 endswith 분기와 핸들러 이름이 스냅샷에 있다"; else bad "중첩 분기 누락"; fi

# 줄 번호만 바뀌는 이동(주석·빈 줄 삽입)은 차이가 아니다
S2="$TMP/s2"; mk_server "$S2"
"${PY[@]}" - "$S2/server.py" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = "# 맨 위 주석\n\n\n" + s.replace("        if parsed.path == \"/c\":", "        # 중간 주석\n\n        if parsed.path == \"/c\":")
open(p, "w").write(s)
EOF
expect 0 "줄 번호만 바뀌면 diff 0" "${PY[@]}" "$INV" --server "$S2/server.py" --diff "$TMP/base.json"

S3="$TMP/s3"; mk_server "$S3"
"${PY[@]}" - "$S3/server.py" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace("self._handle_c(parsed)", "self._handle_c2(parsed)")
open(p, "w").write(s)
EOF
expect 1 "핸들러 이름 변경은 diff" "${PY[@]}" "$INV" --server "$S3/server.py" --diff "$TMP/base.json"

S4="$TMP/s4"; mk_server "$S4"
"${PY[@]}" - "$S4/server.py" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
a = '        if parsed.path == "/a":\n            self._handle_a(parsed)\n            return\n'
c = '        if parsed.path == "/c":\n            self._handle_c(parsed)\n            return\n'
assert a in s and c in s
s = s.replace(a, "@@A@@").replace(c, a).replace("@@A@@", c)
open(p, "w").write(s)
EOF
expect 1 "분기 순서 교환은 diff" "${PY[@]}" "$INV" --server "$S4/server.py" --diff "$TMP/base.json"

S5="$TMP/s5"; mk_server "$S5"
"${PY[@]}" - "$S5/server.py" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace('        if parsed.path == "/c":', '        if parsed.path == "/new":\n            self._handle_new(parsed)\n            return\n        if parsed.path == "/c":')
open(p, "w").write(s)
EOF
expect 1 "라우트 추가는 diff" "${PY[@]}" "$INV" --server "$S5/server.py" --diff "$TMP/base.json"

S6="$TMP/s6"; mk_server "$S6"
"${PY[@]}" - "$S6/server.py" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace('        if parsed.path == "/p":\n            self._handle_p(parsed)\n            return\n', '')
open(p, "w").write(s)
EOF
expect 1 "POST 라우트 삭제는 diff" "${PY[@]}" "$INV" --server "$S6/server.py" --diff "$TMP/base.json"
expect 2 "없는 server.py 는 입력 오류" "${PY[@]}" "$INV" --server "$TMP/none.py"

# ======================================================== 2. 패치 지점 점검
echo "[2] 패치 지점 점검"
H="$TMP/hub"; mk_server "$H"
cat >"$H/test_ok.py" <<'EOF'
import server
server.FOO = "x"
server.projects.clear()
server.Handler.do_GET = None
EOF
expect 0 "server 안에서 읽는 이름의 재바인딩은 통과" "${PY[@]}" "$PCK" --hub-dir "$H"

# FOO 를 읽는 함수를 다른 모듈로 옮김 -> 재바인딩 패치가 닿지 않는다
cat >"$H/moved.py" <<'EOF'
FOO = "foo"
def read_foo():
    return FOO
EOF
cat >"$H/test_moved.py" <<'EOF'
import server
server.FOO = "patched"
EOF
rm -f "$H/test_ok.py"
cat >>"$H/server.py" <<'EOF'
from moved import read_foo
EOF
expect 1 "읽는 함수가 다른 모듈에 있으면 위반" "${PY[@]}" "$PCK" --hub-dir "$H"
"${PY[@]}" "$PCK" --hub-dir "$H" --out "$TMP/patch-base.json" >/dev/null 2>&1
expect 0 "기준선에 있던 위반은 신규가 아니다" "${PY[@]}" "$PCK" --hub-dir "$H" --baseline "$TMP/patch-base.json"

cat >"$H/test_new.py" <<'EOF'
import server
server.NOT_THERE = 1
EOF
expect 1 "기준선 대비 신규 위반(server 에 없는 이름)은 실패" "${PY[@]}" "$PCK" --hub-dir "$H" --baseline "$TMP/patch-base.json"
rm -f "$H/test_new.py"

# 변경(mutate)은 같은 객체를 공유하면 모듈이 달라도 통과한다
H2="$TMP/hub2"; mk_server "$H2"
cat >"$H2/shared.py" <<'EOF'
projects = {}
def count():
    return len(projects)
EOF
"${PY[@]}" - "$H2/server.py" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace("projects = {}\n", "from shared import projects\n")
open(p, "w").write(s)
EOF
cat >"$H2/test_mut.py" <<'EOF'
import server
server.projects.clear()
EOF
expect 0 "같은 객체를 공유하는 mutate 는 통과" "${PY[@]}" "$PCK" --hub-dir "$H2"
cat >"$H2/test_rebind.py" <<'EOF'
import server
server.projects = {}
EOF
expect 1 "같은 이름의 재바인딩은 다른 모듈의 읽기에 닿지 않아 위반" "${PY[@]}" "$PCK" --hub-dir "$H2"

# Issue767: 다른 모듈의 읽기가 «호출자 패치로 가려지는» 재바인딩은 테스트가 `# hub-patch-ok: <이름> — <사유>` 로 면제를 선언한다
cat >"$H/test_rebind_ok.py" <<'EOF'
import server
# hub-patch-ok: FOO — read_foo 호출자를 같은 테스트가 패치해 moved 의 읽기가 가려진다
server.FOO = "patched"
EOF
rm -f "$H/test_moved.py" "$H/test_new.py"
expect 0 "면제 주석(이름+사유)이 있으면 그 이름의 재바인딩 위반은 통과" "${PY[@]}" "$PCK" --hub-dir "$H"
cat >"$H/test_rebind_ok.py" <<'EOF'
import server
# hub-patch-ok: OTHER — 다른 이름의 면제는 FOO 를 면제하지 않는다
server.FOO = "patched"
EOF
expect 1 "다른 이름의 면제는 무효(이름 단위)" "${PY[@]}" "$PCK" --hub-dir "$H"
cat >"$H/test_rebind_ok.py" <<'EOF'
import server
# hub-patch-ok: FOO
server.FOO = "patched"
EOF
expect 1 "사유 없는 면제는 무효" "${PY[@]}" "$PCK" --hub-dir "$H"
cat >"$H/test_rebind_ok.py" <<'EOF'
import server
# hub-patch-ok: NOT_THERE — 면제는 server 에 없는 이름의 결함까지 덮지 않는다
server.NOT_THERE = 1
EOF
expect 1 "면제는 존재하지 않는 이름을 덮지 못한다" "${PY[@]}" "$PCK" --hub-dir "$H"
rm -f "$H/test_rebind_ok.py"

# 실제 저장소: 현재 패치 지점은 전부 server 안에서 읽힌다(기준선 위반 0)
expect 0 "실제 hub 테스트의 패치 지점 위반 0" "${PY[@]}" "$PCK"

# ======================================================== 3. 상수 동일성
echo "[3] 상수 동일성"
H3="$TMP/hub3"; mk_server "$H3"
expect 0 "상수 스냅샷 생성" "${PY[@]}" "$PCK" --hub-dir "$H3" --const-snapshot "$TMP/const.json"
expect 0 "그대로면 일치" "${PY[@]}" "$PCK" --hub-dir "$H3" --const-check "$TMP/const.json"

# 상수를 새 모듈로 옮기고 server 가 같은 이름을 재노출 -> 일치
"${PY[@]}" - "$H3" <<'EOF'
import sys, os
d = sys.argv[1]
s = open(os.path.join(d, "server.py")).read()
i = s.index("BIG = ")
j = s.index("projects = {}")
open(os.path.join(d, "pages.py"), "w").write(s[i:j])
open(os.path.join(d, "server.py"), "w").write(s[:i] + "from pages import BIG\n" + s[j:])
EOF
expect 0 "새 모듈로 옮기고 재노출하면 일치" "${PY[@]}" "$PCK" --hub-dir "$H3" --const-check "$TMP/const.json"

"${PY[@]}" - "$H3" <<'EOF'
import sys, os
p = os.path.join(sys.argv[1], "pages.py")
s = open(p).read().replace("range(60)", "range(61)")
open(p, "w").write(s)
EOF
expect 1 "한 글자라도 바뀌면 불일치" "${PY[@]}" "$PCK" --hub-dir "$H3" --const-check "$TMP/const.json"

H4="$TMP/hub4"; mk_server "$H4"
"${PY[@]}" - "$H4" <<'EOF'
import sys, os
d = sys.argv[1]
s = open(os.path.join(d, "server.py")).read()
i = s.index("BIG = "); j = s.index("projects = {}")
open(os.path.join(d, "pages.py"), "w").write(s[i:j])
open(os.path.join(d, "server.py"), "w").write(s[:i] + s[j:])   # 재노출 누락
EOF
expect 1 "재노출이 빠지면 사라진 상수로 실패" "${PY[@]}" "$PCK" --hub-dir "$H4" --const-check "$TMP/const.json"

# ======================================================== 4. 이동 함수 self 잔존
echo "[4] 이동 함수 self 잔존"
cat >"$TMP/moved_ok.py" <<'EOF'
def handle_a(h, parsed):
    h._send_json(200, {})
class K:
    def m(self):
        return self.x
EOF
cat >"$TMP/moved_bad.py" <<'EOF'
def handle_a(h, parsed):
    self._send_json(200, {})
EOF
expect 0 "h 로 치환된 함수는 통과(클래스 메서드 self 는 대상 아님)" "${PY[@]}" "$PCK" --check-moved-self "$TMP/moved_ok.py"
expect 1 "self 가 남은 함수는 실패" "${PY[@]}" "$PCK" --check-moved-self "$TMP/moved_bad.py"

# ======================================================== 5. 실제 server.py 인벤토리
echo "[5] 실제 저장소"
REAL="$ROOT/plugins/fpm-core/services/hub/server.py"
expect 0 "실제 server.py 스냅샷" "${PY[@]}" "$INV" --server "$REAL" --out "$TMP/real.json"
n_get=$("${PY[@]}" -c "import json;print(json.load(open('$TMP/real.json'))['counts']['do_GET'])" 2>/dev/null || echo 0)
n_post=$("${PY[@]}" -c "import json;print(json.load(open('$TMP/real.json'))['counts']['do_POST'])" 2>/dev/null || echo 0)
if [ "${n_get:-0}" -ge 40 ] && [ "${n_post:-0}" -ge 40 ]; then ok "do_GET/do_POST 분기 수가 40 이상 (GET $n_get · POST $n_post)"; else bad "분기 수 이상 (GET $n_get · POST $n_post)"; fi
expect 0 "스냅샷 자기 비교 diff 0" "${PY[@]}" "$INV" --server "$REAL" --diff "$TMP/real.json"

echo
echo "결과: ok=$PASS fail=$FAIL"
[ "$FAIL" = 0 ]
