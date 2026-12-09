#!/usr/bin/env python3
# test_fbot_review_ui_issue663_11_3.py — Issue663_11_3 ⓑ 회귀 테스트 (격리 배분 diff 리뷰 화면 — fixture 로 green)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 짝: test_fbot_review_issue663_11_3.py(ⓐ 계약·검증기) · test_fbot_map_ui2_issue663_11_4.py(화면 분리)
# 왜: 승인 가능 판정이 서버·화면 두 곳에 있으면 침묵 승인이 난다(R1). 화면은 fbot-review/1 의 actions·verdict 를 그대로 그리고,
#   경로는 v2 links 템플릿으로만 얻고, 쓰기 실행기·인증이 없는 동안(D-R1) 결정 버튼은 사유와 함께 비활성이다.
#   지키는 것:
#     ① 정적 — review.css 자산(화이트리스트·셸 링크) · 화면 JS 에 리뷰 경로 하드코딩 0 · v2 links/labels 에 리뷰 키
#     ② 렌더 — fixture 2종(ready·blocked)을 node(vm)에서 렌더: 구획 순서·판정 3칸(서버 값)·테스트/파일/diff·결정 패널·쓰기 요청/응답·목록
#     ③ HTTP — 임시 포트 서버로 review.css 서빙, ?ui=2&view=review 가 셸만 내보냄(레지스트리 무접촉)
#   운영 hub(9876)는 건드리지 않는다.
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_review_ui_issue663_11_3.py
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_fbot_map_sub_issue663_11_2 import make_v1_sub  # noqa: E402
from test_fbot_map_v2_issue663_11 import NOW  # noqa: E402

ASSETS = os.path.join(HERE, "assets", "fbot-map")
FIX = os.path.join(HERE, "fixtures", "fbot-review")
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def main():
    import fbot_map_v2 as m
    print("[정적 — 자산·링크·라벨]")
    css_p = os.path.join(ASSETS, "review.css")
    check("assets/fbot-map/review.css 존재", os.path.isfile(css_p))
    css = open(css_p, encoding="utf-8").read() if os.path.isfile(css_p) else ""
    check("review.css: 리뷰 전용 규격(판정 3칸·테스트표·diff표·결정 패널)", all(k in css for k in (".verdict", ".vc", ".ttab", ".dtab", ".dp")))
    check("review.css: 새 색 0 — 토큰(var(--…))만, 16진 색 리터럴 없음", not re.search(r"#[0-9a-fA-F]{3,8}\b", css), re.findall(r"#[0-9a-fA-F]{3,8}\b", css)[:5])
    shell = open(os.path.join(ASSETS, "index.html"), encoding="utf-8").read()
    check("셸: review.css 를 /assets/fbot-map/ 으로 참조", "/assets/fbot-map/review.css" in shell)
    js = open(os.path.join(ASSETS, "fbot-map.js"), encoding="utf-8").read()
    check("화면 JS: 리뷰 경로 하드코딩 0 — links 템플릿만", not re.search(r"/fbot-map/review", js) and "links.review" in js.replace(" ", ""), "")
    check("화면 JS: 쓰기 허용은 서버 세션 한 곳(links.review_session) — 상수 고정 없음(D-R1, ⓒ)", "DECISION_WRITE" not in js.replace("DECISION_WRITE 한 곳", "") and "review_session" in js and "X-FBot-CSRF" in js)
    src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
    check("server.py: review.css 화이트리스트", '"review.css"' in src)
    check("server.py: 화면 로직 인라인 0 (reviewHtml 식별자 없음)", "reviewHtml" not in src)

    v1 = make_v1_sub()
    v2 = m.build(v1, NOW, prj_names={"7": "cg", "9t": "fTyping", "55": "claude"})
    lk = v2["links"]
    check("v2.links: 기존 4종 + 리뷰 4종(review·review_diff·reviews·review_decision)",
          {"bot", "flow", "ledger", "org", "review", "review_diff", "reviews", "review_decision", "review_session"} <= set(lk), sorted(lk))
    check("links.review 템플릿 {job_id} · review_diff 는 {job_id}+{path}", "{job_id}" in lk.get("review", "") and "{job_id}" in lk.get("review_diff", "") and "{path}" in lk.get("review_diff", ""))
    check("links 의 리뷰 경로는 서버 라우트 정규식과 맞음", lk.get("reviews") == "/fbot-map/reviews.json" and lk.get("review", "").startswith("/fbot-map/review/"))
    lb = v2["labels"]
    import fbot_review as fr
    check("labels.review_state 가 상태 8종을 모두 덮음", all(s in (lb.get("review_state") or {}) for s in fr.STATES), lb.get("review_state"))
    check("labels.authority 가 3등급을 덮음", all(a in (lb.get("authority") or {}) for a in fr.AUTHORITIES), lb.get("authority"))
    check("v2 검증기 통과(links·labels 확장 후)", m.validate(v2) == [], m.validate(v2))

    print("[HTTP — 임시 포트 서버]")
    import server
    orig = server._fbot_org_data
    server._fbot_org_data = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ui=2 는 레지스트리를 읽으면 안 된다"))
    srv = server.HubHTTPServer(("127.0.0.1", 0), server.Handler)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def get(path):
        try:
            with urllib.request.urlopen(base + path, timeout=5) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            return 0, {}, str(e).encode()
    try:
        s, h, b = get("/assets/fbot-map/review.css")
        check("/assets/fbot-map/review.css → 200 text/css", s == 200 and "text/css" in h.get("Content-Type", "") and len(b) > 500, (s, h.get("Content-Type")))
        s, h, b = get("/fbot-map?ui=2&view=review&job=fbotdisp-1793273000-a1c9e2d4")
        check("?ui=2&view=review&job= → 셸 200 (레지스트리 무접촉)", s == 200 and b'id="view"' in b, s)
    finally:
        server._fbot_org_data = orig
        srv.shutdown()
        srv.server_close()

    print("[렌더 — node(vm) · fixture fbot-review/1]")
    node = shutil.which("node")
    check("node 사용 가능", node is not None)
    jsrunner = os.path.join(HERE, "test_fbot_review_ui_issue663_11_3.js")
    check("렌더 테스트 러너 존재", os.path.isfile(jsrunner))
    ready = load("fbotdisp-1793273000-a1c9e2d4.json")
    blocked = load("fbotdisp-1793273000-b7e03f19.json")
    diffs = load("fbotdisp-1793273000-a1c9e2d4.diff.json")
    if node and os.path.isfile(jsrunner):
        diffs_all = dict(diffs)
        for f in blocked["files"]:                       # blocked 는 diff fixture 가 없다 — ready 의 첫 diff 를 경로만 바꿔 재사용
            diffs_all.setdefault(f["path"], dict(next(iter(diffs.values())), path=f["path"], head_sha=blocked["isolation"]["head_sha"]))
        with tempfile.TemporaryDirectory() as td:
            fx = os.path.join(td, "fx.json")
            with open(fx, "w", encoding="utf-8") as f:
                json.dump({"ready": ready, "blocked": blocked, "diffs": diffs_all, "list": load("_golden.reviews.list.json"), "v2": v2},
                          f, ensure_ascii=False)
            r = subprocess.run([node, jsrunner, os.path.join(ASSETS, "fbot-map.js"), fx], capture_output=True, text=True, timeout=60)
            sys.stdout.write(r.stdout)
            if r.stderr.strip():
                sys.stdout.write(r.stderr[-1500:])
            mm = re.search(r"결과: PASS (\d+) · FAIL (\d+)", r.stdout)
            check("렌더 러너 완주(rc 0)", r.returncode == 0 and mm is not None, f"rc={r.returncode}")
            if mm:
                global PASS, FAIL
                PASS += int(mm.group(1))
                FAIL += int(mm.group(2))

    print(f"\n결과: PASS {PASS} · FAIL {FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
