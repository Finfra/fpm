#!/usr/bin/env python3
# test_fbot_map_ui2_issue663_11_4.py — Issue663_11_4 회귀 테스트 (fbot-map 화면 분리: assets + v2 계약만 먹는 4뷰·서랍)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 짝: test_fbot_map_v2_issue663_11.py(목록 계약) · test_fbot_map_sub_issue663_11_2.py(서브 4종)
# 왜: /fbot-map 은 30일간 증상 단위 수정 약 20건을 불렀다 — HTML/JS 가 server.py 에 인라인으로 박혀 있고(8천 줄대) v1 덤프(7.4MB)의
#   필드를 화면이 직접 집어 쓴 결과다. 이 이슈는 화면을 assets/fbot-map/ 으로 떼어 내고 v2 계약만 먹게 한다.
#   지키는 것:
#     ① 라우트 — /fbot-map?ui=2 는 셸만(레지스트리 무접촉), 기본 /fbot-map(v1 4탭)은 종전 그대로, 자산은 화이트리스트
#     ② 정적 — 셸에 인라인 <script>/<style> 0 · server.py 에 화면 로직 0 · 화면 JS 가 v1 필드(cascade·jobs·dispatch·icon_uri …)를 안 읽음
#     ③ 렌더 — 실제 v2 계약 출력(fbot_map_v2.build*)을 node(vm)에서 렌더: 구획 순서·R 규칙 중 기계 판정분·상태 3중 표기·XSS
#   운영 hub(9876)는 건드리지 않는다 — 합성 v1 픽스처 + 임시 포트(127.0.0.1:0) 서버만.
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_map_ui2_issue663_11_4.py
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

from test_fbot_map_sub_issue663_11_2 import make_v1_sub, HTTP_TIMEOUT  # noqa: E402
from test_fbot_map_v2_issue663_11 import NOW  # noqa: E402

ASSETS = os.path.join(HERE, "assets", "fbot-map")
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def fixtures():
    """실제 계약 출력 — 화면이 먹는 것과 같은 모양을 서버 순수 함수에서 얻는다(수제 JSON 금지)."""
    import fbot_map_v2 as m
    v1 = make_v1_sub()
    names = {"7": "cg", "9t": "fTyping", "55": "claude"}
    ledger_open = m.build_ledger(v1, {"status": "open,blocked,deferred", "since": "0", "limit": "50"}, NOW)
    return {
        "now": NOW,
        "v2": m.build(v1, NOW, prj_names=names),
        "bot": m.build_bot(v1, "fbot-lead-7", NOW),
        "flow": m.build_flow(v1, "fbotdisp-1-aa", NOW),
        "flow_list": ledger_open,
        "ledger": m.build_ledger(v1, {"kind": "dispatch", "since": "0", "limit": "2"}, NOW),
        "org": m.build_org(v1, "7", NOW, prj_names=names),
    }


def main():
    print("[자산 파일 — 존재·정적 검사]")
    files = {n: os.path.join(ASSETS, n) for n in ("index.html", "fbot-map.js", "app.css", "tokens.css")}
    for n, p in files.items():
        check(f"assets/fbot-map/{n} 존재", os.path.isfile(p), p)
    shell = open(files["index.html"], encoding="utf-8").read() if os.path.isfile(files["index.html"]) else ""
    js = open(files["fbot-map.js"], encoding="utf-8").read() if os.path.isfile(files["fbot-map.js"]) else ""
    css = open(files["app.css"], encoding="utf-8").read() if os.path.isfile(files["app.css"]) else ""
    src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()

    check("셸: 인라인 <script> 본문 0 (src 만)", not re.search(r"<script(?![^>]*\bsrc=)[^>]*>\s*\S", shell), shell[:200])
    check("셸: <style> 0 · style= 속성 0", "<style" not in shell and " style=" not in shell)
    check("셸: 자산 3개를 /assets/fbot-map/ 으로 참조", all(f"/assets/fbot-map/{n}" in shell for n in ("tokens.css", "app.css", "fbot-map.js")))
    check("셸: 레일 4뷰 마운트점(rail·view·drawer)", all(k in shell for k in ('id="rail"', 'id="view"', 'id="drawer"')))
    check("셸: SSE 토큰은 meta 로 받는다(인라인 스크립트 주입 금지)", 'name="fbot-sse-cwd"' in shell and 'name="fbot-sse-token"' in shell)
    check("tokens.css 는 시안 그대로(--accent 토큰 정의)", "--accent" in open(files["tokens.css"], encoding="utf-8").read() if os.path.isfile(files["tokens.css"]) else False)
    check("app.css: 구획·칩·서랍 규격 포함", all(k in css for k in (".kpi", ".chip", ".drawer", ".sec")))

    check("server.py: 화면 로직 인라인 금지 — FbotMapUI 식별자 0", "FbotMapUI" not in src)
    check("server.py: /assets/fbot-map/ 라우트 + ui=2 분기", "/assets/fbot-map/" in src and "_handle_fbot_map_ui2" in src)

    # v1 필드 비참조 — 화면 JS 는 v2 계약 키만 읽는다
    banned = [r"\.cascade\b", r"\.jobs\b", r"\.dispatch\b", r"\.timeline\b", r"\.legacy\b", r"\.scopes\b", r"\.icon_uri\b",
              r"\.inbox\b", r"\bscopes\[", r"\[\"dispatch\"\]", r"\[\"jobs\"\]", r"\.org_available\b", r"\.org_reason\b",
              r"\.due_ts\s*\.", r"\.decisions\[\w+\]\.message"]
    hits = [b for b in banned if re.search(b, js)]
    check("화면 JS: v1 필드 직접 참조 0", not hits, hits)
    check("화면 JS: 목록 응답 호출은 ?v=2 만", re.search(r"/fbot-map\.json\?v=2", js) is not None and not re.search(r"/fbot-map\.json[\"'`](?!\?)", js))
    check("화면 JS: 서브 엔드포인트 경로 하드코딩 0 — links 템플릿만", "links" in js and not re.search(r"/fbot-map/(?:bot|flow|ledger|org)", js))
    check("화면 JS: 한글 상태명은 labels 조회로만(상태명 리터럴 0)", "lab(labels, 'state'" in js and "lab(labels, 'dispatch_status'" in js
          and not re.search(r"['\"](?:작업중|수신대기|완료대기|출근중)['\"]", js))

    print("[계약 보강 — 화면이 이름을 조회하지 않게(C5) · 상태 한글은 서버 SSOT(R2)]")
    import fbot_map_v2 as m
    fx = fixtures()
    v2 = fx["v2"]
    check("labels.dispatch_status 가 배분 상태 7종을 모두 덮음", all(s in (v2["labels"].get("dispatch_status") or {}) for s in m.DISPATCH_STATUS),
          v2["labels"].get("dispatch_status"))
    check("my_turn.decisions[].owner_title", all(d.get("owner_title") for d in v2["my_turn"]["decisions"]))
    check("my_turn.questions[].owner_title", all(d.get("owner_title") for d in v2["my_turn"]["questions"]))
    check("my_turn.escalations[].owner_title·from_title", all(e.get("owner_title") and e.get("from_title") for e in v2["my_turn"]["escalations"]))
    check("stuck[]·held[] 에 src_title·dst_title", all(s.get("src_title") and s.get("dst_title") for s in v2["stuck"] + v2["held"]) and v2["stuck"] and v2["held"])
    check("보강 키를 넣어도 v2 검증기 통과", m.validate(v2) == [], m.validate(v2))

    print("[HTTP — 임시 포트 서버 · 셸·자산 라우트]")
    import server
    orig_data = server._fbot_org_data
    orig_board = getattr(server, "_fbot_board_data", None)
    server._fbot_org_data = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ui=2 는 레지스트리를 읽으면 안 된다"))
    srv = server.HubHTTPServer(("127.0.0.1", 0), server.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def get(path):
        try:
            with urllib.request.urlopen(base + path, timeout=HTTP_TIMEOUT) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
        except (urllib.error.URLError, ConnectionError, OSError) as e:       # 라우트 부재로 서버가 끊어도 red 로 보고
            return 0, {}, str(e).encode()
    try:
        s, h, b = get("/fbot-map?ui=2")
        body = b.decode("utf-8", "replace")
        check("/fbot-map?ui=2 → 200 text/html", s == 200 and "text/html" in h.get("Content-Type", ""), (s, h.get("Content-Type")))
        check("ui=2 셸이 레지스트리(_fbot_org_data)를 읽지 않는다", s == 200 and 'id="view"' in body)
        check("ui=2 셸: lang 속성 치환 · 미치환 토큰 잔존 0", re.search(r'<html lang="(ko|en)"', body) is not None and "{{" not in body, body[:160])
        check("ui=2 셸: SSE meta 값이 채워짐(빈 content 아님)", re.search(r'name="fbot-sse-cwd" content="[^"]+"', body) is not None)
        check("ui=2 Cache-Control: no-cache", "no-cache" in h.get("Cache-Control", ""), h.get("Cache-Control"))
        for name, ctype in (("fbot-map.js", "javascript"), ("app.css", "text/css"), ("tokens.css", "text/css")):
            s, h, b = get(f"/assets/fbot-map/{name}")
            check(f"/assets/fbot-map/{name} → 200 {ctype}", s == 200 and ctype in h.get("Content-Type", "") and len(b) > 100, (s, h.get("Content-Type")))
        check("자산 화이트리스트 밖 이름 → 404", get("/assets/fbot-map/nope.js")[0] == 404)
        check("자산 경로 이탈 → 404", get("/assets/fbot-map/../server.py")[0] == 404 and get("/assets/fbot-map/..%2fserver.py")[0] == 404)
        check("자산 index.html 직접 서빙 안 함(셸은 라우트로만) → 404", get("/assets/fbot-map/index.html")[0] == 404)

        # 기본 /fbot-map(v1 4탭)은 무영향 — 레지스트리 스텁을 되돌려 종전 경로가 그대로 도는지
        server._fbot_org_data = orig_data
        s, h, b = get("/fbot-map")
        check("ui 없는 /fbot-map 은 종전 v1 화면(셸이 아님)", s in (200, 404, 503) and b'id="rail"' not in b, s)
    finally:
        server._fbot_org_data = orig_data
        srv.shutdown()
        srv.server_close()

    print("[렌더 — node(vm) · 실제 v2 계약 출력]")
    node = shutil.which("node")
    check("node 사용 가능", node is not None)
    jsrunner = os.path.join(HERE, "test_fbot_map_ui2_issue663_11_4.js")
    check("렌더 테스트 러너 존재", os.path.isfile(jsrunner))
    if node and os.path.isfile(jsrunner) and js:
        with tempfile.TemporaryDirectory() as td:
            fx = os.path.join(td, "fx.json")
            with open(fx, "w", encoding="utf-8") as f:
                json.dump(fixtures(), f, ensure_ascii=False)
            r = subprocess.run([node, jsrunner, files["fbot-map.js"], fx], capture_output=True, text=True, timeout=60)
            sys.stdout.write(r.stdout)
            if r.stderr.strip():
                sys.stdout.write(r.stderr[-1500:])
            m_ = re.search(r"결과: PASS (\d+) · FAIL (\d+)", r.stdout)
            check("렌더 러너 완주(rc 0)", r.returncode == 0 and m_ is not None, f"rc={r.returncode}")
            if m_:
                global PASS, FAIL
                PASS += int(m_.group(1))
                FAIL += int(m_.group(2))

    print(f"\n결과: PASS {PASS} · FAIL {FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
