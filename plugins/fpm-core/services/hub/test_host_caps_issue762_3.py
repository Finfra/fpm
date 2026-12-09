#!/usr/bin/env python3
# test_host_caps_issue762_3.py — Issue762_3 회귀 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. 능력표 읽기 함수 하나(`open_handlers._host_cap`) — 번들 hooks/lib/host-caps.py 를 거쳐 읽는다
#   B. 능력표 값과 화면 버튼 유무가 일치 — open_session 이 native 면 [아이콘 열기], 아니면 [아이콘]만
#   C. 능력표가 없을 때 기존 화면과 같다 — 종전 상수(vscode 딥링크 · zed 없음)로 폴백 + 사유 기록
#   D. 에디터별 상수(이름 · 배지)는 «열기 면» 한 곳(`open_handlers.HOST_FACE`)에서 온다 — md_shell 은 그것을 읽는다
#
# 실행: python3 plugins/fpm-core/services/hub/test_host_caps_issue762_3.py
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("HOST_CAPS_FILE", None)
import open_handlers  # noqa: E402
import md_shell  # noqa: E402
import server  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


hc = getattr(open_handlers, "_host_cap", None)
print("A. 능력표 읽기 단일 함수")
check("_host_cap 존재", callable(hc))
if callable(hc):
    check("vscode.open_session → native", hc("vscode", "open_session") == ("native", ""))
    check("zed.open_session → fallback", hc("zed", "open_session") == ("fallback", ""))
    check("orca.open_project → native", hc("orca", "open_project")[0] == "native")
    check("terminal.open_doc → fallback", hc("terminal", "open_doc")[0] == "fallback")
    lib = getattr(open_handlers, "_HOST_CAPS_LIB", "")
    check("읽기 함수는 번들 hooks/lib/host-caps.py 를 쓴다",
          lib.endswith(os.path.join("hooks", "lib", "host-caps.py")) and os.path.isfile(lib))

print("B. 능력표 값 ↔ 화면 버튼 유무")
for ed in ("vscode", "zed"):
    val = hc(ed, "open_session")[0] if callable(hc) else None
    can = server._EDITOR_SESSION_DEEPLINK.get(ed)
    check(f"{ed}: 딥링크 표 = 능력표 native 여부 ({val} ↔ {can})", can == (val == "native"))
    h = md_shell.render_header("t", "/p", "p", "sid-x", editor=ed, can_open=can)
    check(f"{ed}: '열기' 버튼 유무가 능력표와 일치", ("열기</a>" in h) == (val == "native"))

print("C. 능력표 부재 → 기존 화면")
if callable(hc):
    with tempfile.TemporaryDirectory() as td:
        os.environ["HOST_CAPS_FILE"] = os.path.join(td, "none.yml")
        try:
            v, why = hc("vscode", "open_session")
            check("부재 시 vscode.open_session 은 종전 동작(native)", v == "native")
            check("부재 사유가 남는다", bool(why))
            v2, why2 = hc("zed", "open_session")
            check("부재 시 zed.open_session 은 종전 동작(fallback)", v2 == "fallback" and bool(why2))
            dl = open_handlers._session_deeplink_table() if hasattr(open_handlers, "_session_deeplink_table") else None
            check("부재 시 딥링크 표 = 종전 {vscode: True, zed: False}", dl == {"vscode": True, "zed": False})
        finally:
            os.environ.pop("HOST_CAPS_FILE", None)
    saved = open_handlers._HOST_CAPS_LIB
    open_handlers._HOST_CAPS_LIB = "/nonexistent/host-caps.py"
    open_handlers._host_caps_mod_cache.clear()
    try:
        v, why = hc("vscode", "open_session")
        check("읽기 함수 파일 부재 → 종전 동작 + 사유", v == "native" and "부재" in why)
    finally:
        open_handlers._HOST_CAPS_LIB = saved
        open_handlers._host_caps_mod_cache.clear()

print("D. 열기 면 상수 단일 출처")
face = getattr(open_handlers, "HOST_FACE", None)
check("HOST_FACE 존재", isinstance(face, dict))
if isinstance(face, dict):
    check("HOST_FACE 에 vscode·zed·orca·terminal", {"vscode", "zed", "orca", "terminal"} <= set(face))
    check("md_shell._EDITOR_META 가 HOST_FACE 에서 온다",
          all(md_shell._EDITOR_META[e] == (face[e]["name"], face[e]["badge"]) for e in ("vscode", "zed")))
    check("앱 이름 기본값이 HOST_FACE 에서 온다",
          all(open_handlers._EDITOR_APP_DEFAULT[e] == face[e]["app"] for e in ("vscode", "zed")))
    check("헤더 배지 폴백 문자가 종전과 같다(🆚 · 🅩)",
          md_shell._EDITOR_META["vscode"][1] == "\U0001F19A" and md_shell._EDITOR_META["zed"][1] == "\U0001F169")

print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
