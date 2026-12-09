#!/usr/bin/env python3
"""Issue695 — hub 의 조직 해소기 경로(`_ORG_MOD_PATH`)가 `~/.claude/hooks/fbot-org.py` 하드 경로만 보지 않는다.

플러그인 전용 설치(소비자)에는 `~/.claude/hooks` 가 없다 — 그때는 번들 `hooks/fbot-org.py` 로 풀려야 한다.
저작 머신(라이브 prj3 존재)은 종전대로 라이브가 이긴다(번들은 출고 시점 사본이라 뒤처질 수 있음).
실행: python3 test_org_mod_path_issue695.py
"""
import os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ok   {name}")
    else:
        FAIL += 1; print(f"  FAIL {name}")


def main():
    fn = getattr(server, "_org_mod_path_resolve", None)
    check("해석 함수 존재", callable(fn))
    if not callable(fn):
        return
    bundle = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.realpath(server.__file__)))), "hooks", "fbot-org.py")
    with tempfile.TemporaryDirectory() as empty:
        p = fn(home=empty)
        check("빈 HOME → 번들 hooks/fbot-org.py", os.path.realpath(p) == os.path.realpath(bundle) and os.path.isfile(p))
    with tempfile.TemporaryDirectory() as h:
        live = os.path.join(h, ".claude", "hooks", "fbot-org.py")
        os.makedirs(os.path.dirname(live)); open(live, "w").close()
        check("라이브 존재 → 라이브 우선", fn(home=h) == live)
    check("모듈 상수는 해석 결과", server._ORG_MOD_PATH == fn())


if __name__ == "__main__":
    main()
    print(f"결과: PASS={PASS} FAIL={FAIL}")
    sys.exit(1 if FAIL else 0)
