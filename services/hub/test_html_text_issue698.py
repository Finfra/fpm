#!/usr/bin/env python3
# test_html_text_issue698.py — html_text 추출 회귀 테스트 (Issue698 U1 · 설계 hub-server-modules.md 2.2 U1)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. server 재노출 — 이동한 26개 이름이 server 와 html_text 에서 같은 객체 (HUB_HEADER_CSS 는 prj3 주석이 참조)
#   B. 방향 규칙 — html_text 가 server 를 import 하지 않는다(순환 차단)
#   C. 순수 유틸 동작 보존 — gzip·홈 경로 축약·본문 삽입·헤더 CSS 정규화·mermaid 코드펜스·모달 조각·이미지 재작성
#
# 실행: python3 services/hub/test_html_text_issue698.py   (운영 로그 무접촉: FPM_TMP_ROOT 격리)
import gzip
import os
import re
import sys
import tempfile

os.environ["FPM_TMP_ROOT"] = tempfile.mkdtemp(prefix="html-text-test.")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import html_text  # noqa: E402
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


NAMES = ["HUB_BODY_CSS", "HUB_HEADER_CSS", "MERMAID_RUNTIME", "_CODEBLOCK_RE", "_GZIP_MIN_BYTES", "_H1_RE", "_HEADER_CSS_RE",
         "_HEADER_EL_RE", "_HTML_RAW_BLOCK_RE", "_HTML_TEXT_NODE_RE", "_IMG_SRC_RE", "_MERMAID_KEYWORDS", "_MERMAID_LOADER_RE",
         "_MERMAID_SCRIPT_RE", "_ask_modal_snippet", "_inject_before_body_end", "_looks_like_mermaid", "_maybe_gzip",
         "_normalize_hub_body_css", "_normalize_hub_header_css", "_normalize_mermaid_runtime", "_rewrite_mermaid_codeblocks",
         "_rewrite_relative_imgs", "_synthesize_hub_header", "_tilde_home", "_tilde_home_html"]
for nm in NAMES:
    check(f"A {nm}: server 와 html_text 가 같은 객체", getattr(server, nm) is getattr(html_text, nm))

# B. 방향 규칙
_src = open(os.path.join(HERE, "html_text.py"), encoding="utf-8").read()
check("B html_text 는 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server import)", _src, re.M))

# C. 동작
_big = b"x" * 2000
_z, _enc = server._maybe_gzip(_big, "gzip, deflate")
check("C gzip: 큰 본문 + Accept-Encoding gzip → 압축", _enc == "gzip" and gzip.decompress(_z) == _big)
check("C gzip: gzip 미수락/작은 본문은 그대로", server._maybe_gzip(_big, "br") == (_big, None) and server._maybe_gzip(b"s", "gzip") == (b"s", None))
check("C gzip: q=0 은 미수락", server._maybe_gzip(_big, "gzip;q=0")[1] is None)

_home = os.path.expanduser("~").rstrip("/")
check("C _tilde_home: 홈 접두 → ~, 형제 접두는 보존", server._tilde_home(_home + "/a/b") == "~/a/b" and server._tilde_home(_home + "xy/a") == _home + "xy/a")
_h = ("<p>%s/x</p><a href='%s/x'>l</a><script>var p='%s/x'</script>" % (_home, _home, _home)).encode()
_o = server._tilde_home_html(_h)
check("C _tilde_home_html: 텍스트 노드만 축약, href·script 보존",
      b"<p>~/x</p>" in _o and ("href='%s/x'" % _home).encode() in _o and ("p='%s/x'" % _home).encode() in _o)

check("C _inject_before_body_end: </body> 직전 삽입 / 없으면 append",
      server._inject_before_body_end(b"<body>a</BODY>", b"S") == b"<body>aS</BODY>" and server._inject_before_body_end(b"a", b"S") == b"aS")

_doc = b"<html><head></head><body><header><h1>T</h1></header></body></html>"
_n = server._normalize_hub_header_css(_doc)
check("C 헤더 CSS: header{} 규칙 없으면 canonical 주입", b'id="hub-header-normalized"' in _n and _n.count(b"hub-header-normalized") == 1)
check("C 헤더 CSS: 이미 header{} 규칙이 있으면 no-op", server._normalize_hub_header_css(b"<style>header{color:red}</style><header></header>") == b"<style>header{color:red}</style><header></header>")

_mm = b'<pre><code>graph TD\n  A--&gt;B</code></pre>'
check("C mermaid 코드펜스 → pre.mermaid", b'<pre class="mermaid">' in server._rewrite_mermaid_codeblocks(_mm))
check("C mermaid 아닌 코드펜스는 보존", server._rewrite_mermaid_codeblocks(b"<pre><code>print(1)</code></pre>") == b"<pre><code>print(1)</code></pre>")
_nr = server._normalize_mermaid_runtime(_mm + b"</body>")
check("C mermaid 런타임 주입(</body> 앞)", server.MERMAID_RUNTIME in _nr and _nr.index(server.MERMAID_RUNTIME) < _nr.index(b"</body>"))

_snip = server._ask_modal_snippet({"title": "<질문>", "form_html": "<form id=f></form>"})
check("C 모달 조각: 제목 escape · 폼 그대로 · JS 포함",
      b"&lt;\xec\xa7\x88\xeb\xac\xb8&gt;" in _snip and b"<form id=f></form>" in _snip and b"fpm-ask-modal" in _snip and b"<script>" in _snip)

_im = server._rewrite_relative_imgs(b'<img src="a/b.png"><img src="https://x/y.png"><img src="/abs.png">', "/tmp/doc.htm")
check("C 이미지 재작성: 상대 src 만 /htm-res 로, http·루트는 보존",
      b"/htm-res?doc=%2Ftmp%2Fdoc.htm" in _im and b'src="https://x/y.png"' in _im and b'src="/abs.png"' in _im)

_syn = server._synthesize_hub_header("<html><body><h1>제목</h1><p>x</p></body></html>".encode("utf-8"), "/p/x", "라벨")
check("C 헤더 합성: <header> 생성", b"<header" in _syn)

print(f"\n결과: ok={PASS} fail={FAIL}")
sys.exit(1 if FAIL else 0)
