"""hub HTML/텍스트 순수 유틸 — 문서 serve 시 본문 재작성·헤더 정규화·압축·모달 조각 (Issue698 U1 · 설계 hub-server-modules.md 2.2 U1).

server.py 에서 **원문 그대로** 떼어낸 순수 함수 묶음이다(입력 bytes/str → 출력, 모듈 상태 없음). server 는 같은 이름으로 재노출한다
(`from html_text import …`) — `HUB_HEADER_CSS` 는 prj3 `fpm-hub-doc-register.sh` 주석이 «server.py HUB_HEADER_CSS 와 동기» 라고 참조하므로 이름 유지.
방향 규칙(설계 2.1 2항): 형제 leaf 모듈(md_shell·hub_page_shell)과 stdlib 만 import 한다 — server 를 import 하지 않는다.
"""

import html
import os
import re

import md_shell  # Issue353_1: mermaid CDN·렌더 JS 단일 출처 (MERMAID_RUNTIME 조립)
from hub_page_shell import ASK_MODAL_CSS, ASK_MODAL_JS  # _ask_modal_snippet 이 조립


def _ask_modal_snippet(rec: dict) -> bytes:
    """pending 레코드 → `</body>` 직전에 넣을 모달 조각.

    `form_html` 은 **그대로** 실린다 — b모드 폼 파일 자체와 같은 신뢰 등급(localhost
    생산자, `POST /ask-register`)이다. 회수 JS 도 그 조각이 들고 오는 기존 폼 템플릿
    (`fpm-ask-form-template.js` 의 same-origin `{ANSWER_URL}` POST)을 그대로 쓴다 —
    서버가 새 회수 경로를 만들지 않는다."""
    title = html.escape((rec.get("title") or "").strip() or "질문에 답하기")
    return (
        '<style id="fpm-ask-modal-css">' + ASK_MODAL_CSS + '</style>'
        '<div id="fpm-ask-modal" role="dialog" aria-label="' + title + '">'
        '<div class="fpm-ask-head"><span class="fpm-ask-title">\U0001F4AC ' + title + '</span>'
        '<button type="button" id="fpm-ask-close" title="\uB2EB\uAE30 (Esc)" '
        'aria-label="\uB2EB\uAE30">\u2715</button></div>'
        '<div class="fpm-ask-body">' + (rec.get("form_html") or "") + '</div></div>'
        '<button type="button" id="fpm-ask-reopen" hidden>\U0001F4AC \uB2F5\uBCC0\uD558\uAE30</button>'
        '<script>' + ASK_MODAL_JS + '</script>'
    ).encode("utf-8")


def _inject_before_body_end(body: bytes, snippet: bytes) -> bytes:
    """snippet 을 </body> 직전에 삽입(없으면 끝에 append)."""
    idx = body.lower().rfind(b"</body>")
    return body[:idx] + snippet + body[idx:] if idx >= 0 else body + snippet


# Issue255: /htm-doc·/view 로 serve 되는 문서의 상대 <img src> 는 문서 URL path 가
#   /htm-doc 고정이라 브라우저가 서버 루트 기준으로 해석해 404. serve 시 상대 src 를
#   /htm-res?doc=&rel= 절대 URL 로 재작성한다. data:/http(s):/루트(/) src 는 제외.
# Issue283: `file://` 절대경로 src 는 (a) 브라우저가 http 페이지에서 file: 로드를 차단하고
#   (b) 상대 rel 로 재작성돼도 404 → `/htm-res?doc=&abs=` 로 별도 재작성($HOME jail).
_IMG_SRC_RE = re.compile(rb'(<img\b[^>]*?\bsrc=)(["\'])(.*?)\2', re.IGNORECASE | re.DOTALL)


def _rewrite_relative_imgs(body: bytes, doc_abs: str, extra_query: str = "") -> bytes:
    from urllib.parse import quote as _q, unquote as _unq, urlparse as _up
    doc_q = _q(doc_abs, safe="").encode("ascii")
    extra = ("&" + extra_query).encode("ascii") if extra_query else b""

    def _sub(m):
        src = m.group(3)
        low = src.lower()
        if (low.startswith((b"data:", b"http:", b"https:", b"//", b"/"))
                or not src.strip()):
            return m.group(0)
        # prj3#Issue684: `<script>` 안 JS 템플릿 리터럴(`<img src="${esc(b.icon_uri)}">`)도
        #   이 정규식에 걸린다. 그건 URL 이 아니라 **런타임에 채워질 식**이라 재작성하면
        #   `/htm-res?…&rel=${esc(b0.` 로 식이 잘려 이미지가 깨진다(fbot-map 보드 상세 아이콘 실측).
        #   이 판정은 여기 한 곳에서 한다 — 호출 페이지마다 우회하면 판정이 갈라진다.
        if b"${" in src:
            return m.group(0)
        # Issue283: `file:///abs/path` src (프로젝트 밖 절대경로 — ex 이미지 생성
        #   스킬이 ~/Desktop 에 저장한 파일)는 상대 rel 재작성으로 잡히지 않아
        #   `rel=file%3A%2F%2F%2F…` → 404. abs 모드로 별도 재작성한다.
        if low.startswith(b"file:"):
            p = _up(src.decode("utf-8", "replace"))
            if (p.netloc or "").lower() not in ("", "localhost"):
                return m.group(0)          # 원격 file://host/… 는 미변경
            abs_path = _unq(p.path or "")
            if not abs_path.startswith("/"):
                return m.group(0)
            abs_q = _q(abs_path, safe="").encode("ascii")
            return (m.group(1) + m.group(2)
                    + b"/htm-res?doc=" + doc_q + b"&abs=" + abs_q + extra
                    + m.group(2))
        rel_q = _q(src.decode("utf-8", "replace"), safe="").encode("ascii")
        return (m.group(1) + m.group(2)
                + b"/htm-res?doc=" + doc_q + b"&rel=" + rel_q + extra
                + m.group(2))

    return _IMG_SRC_RE.sub(_sub, body)


# Issue244: hub 문서의 mermaid 다이어그램이 "Syntax error in text (mermaid version
#   11.16.0)" bomb 로 간헐 깨지는 현상. 근본 원인은 문법 오류가 아니라 **런타임 drift**:
#   페이지가 제각각(esm@11 / umd@10 / umd@11 / esm@10)으로 mermaid 를 로드하고, 특히
#   비동기 esm(`mermaid.esm.min.mjs`) + `startOnLoad:true` 조합이 iframe(hub-shell·..ask
#   `<details>` 임베드) reflow 와 경쟁 → 텍스트 미확정 상태로 파싱되어 bomb 발생(standalone
#   에선 재현 안 되고 iframe 임베드 시 간헐 발생). 서버가 이미 모든 htm-doc 에 shim 을
#   주입하므로, mermaid 런타임도 서버가 단일 권위로 강제한다: 페이지가 무엇을 썼든
#   (1) 기존 mermaid <script> 를 제거하고 (2) pinned UMD(동기 로드) + startOnLoad 대신
#   명시적 mermaid.run() 을 주입 → race 제거. 페이지 저작 실수와 무관하게 결정적 렌더.
#   graceful degradation(CDN 실패 시 <pre> 원문 노출)은 그대로 유지.
_MERMAID_SCRIPT_RE = re.compile(
    rb"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL
)
# Issue299: 제거 대상은 mermaid **런타임을 싣거나 초기화하는** 스크립트로 한정한다.
#   종전 판정은 "블록 안에 mermaid 라는 문자열이 있는가"였고, 그 결과 다이어그램과 무관한
#   페이지 스크립트가 주석에 mermaid 를 언급했다는 이유만으로 통째로 사라졌다. 스크립트가
#   조용히 증발하므로 콘솔에도 아무 흔적이 없어 원인 추적이 어렵다(실측: Projects_map 의
#   활성 세션 오버레이가 이 규칙에 먹혀 배지가 하나도 뜨지 않았다).
#   Issue244 가 막으려던 것은 "페이지가 제각각 로드·초기화하는 mermaid 런타임"이므로,
#   로드(src/import)·초기화(initialize/run/render/startOnLoad)·전역 접근(window.mermaid)
#   신호가 있을 때만 지운다.
_MERMAID_LOADER_RE = re.compile(
    rb"<script\b[^>]*\bsrc\s*=\s*[\"'][^\"']*mermaid"
    rb"|mermaid\s*\.\s*(?:initialize|run|render|mermaidAPI)"
    rb"|window\s*\.\s*mermaid"
    rb"|\bimport\b[^;]{0,200}?[\"'][^\"']*mermaid"
    rb"|startOnLoad",
    re.IGNORECASE,
)
# pinned UMD(동기) + hubMermaid.run() — startOnLoad race 없는 결정적 렌더.
# Issue569: CDN URL·렌더 JS 는 md_shell 이 단일 출처다(`CDN_MERMAID`·`MERMAID_JS`). 종전엔
#   여기와 md_shell 이 각자 `mermaid@11` URL·luminance 판정·`mermaid.run()` 을 들고 있어
#   md 셸 쪽만 고쳐도 htm 경로는 옛 계약에 남았다. 파싱 선검사·라벨 보정·원문 폴백은
#   MERMAID_JS 가 책임진다.
MERMAID_RUNTIME = (
    # Issue302: 다이어그램은 `<pre class="mermaid">` 로 저작되므로 페이지의 코드블록 스타일
    #   (`pre { background:#2d2d2d }`)을 그대로 상속한다. mermaid 가 그리는 SVG 는 배경이
    #   투명하므로 검은 코드블록 배경이 그대로 비쳐, theme 이 default(밝음)로 정상 선택돼도
    #   화면에는 밝은 노드 + 검은 캔버스라는 mismatch 가 남았다(Issue245 의 luminance 판정은
    #   `document.body` 만 보므로 `<pre>` 자체 배경은 사정권 밖). 런타임이 컨테이너 배경까지
    #   같은 자리에서 책임져 저작 실수와 무관하게 페이지와 일치시킨다.
    b"<style>pre.mermaid,.mermaid{background:transparent;color:inherit;padding:0;}</style>"
    + b'<script src="' + md_shell.CDN_MERMAID.encode("utf-8") + b'"></script>'
    # Issue245 luminance 테마 판정도 MERMAID_JS 안에 있다(darkBg)
    + b"<script>" + md_shell.MERMAID_JS.encode("utf-8")
    + b"(function(){function go(){window.hubMermaid.run();}"
    b"if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',go);}"
    b"else{go();}})();</script>"
)


# Issue256: a모드 htm 이 mermaid 를 `<div class="mermaid-box"><pre><code>flowchart…`
#   (코드펜스 산출물)로 저작하면 `class="mermaid"` 게이트를 통과 못 해 런타임이 주입되지
#   않고 소스 평문으로 노출됨. Issue244 철학(서버가 단일 권위로 결정적 렌더)을 연장하여,
#   저작 실수와 무관하게 서버가 코드펜스 mermaid 를 `<pre class="mermaid">` 로 재작성한다.
#   첫 유의미 라인이 mermaid 다이어그램 키워드일 때만 변환(non-mermaid 코드블록 false-positive 억제).
_MERMAID_KEYWORDS = (
    "sequenceDiagram", "classDiagram", "stateDiagram-v2", "stateDiagram",
    "erDiagram", "flowchart", "graph", "journey", "gantt", "pie",
    "gitGraph", "mindmap", "timeline", "quadrantChart", "requirementDiagram",
    "C4Context", "sankey-beta", "xychart-beta", "block-beta",
)
_CODEBLOCK_RE = re.compile(
    rb"<pre\b[^>]*>\s*<code\b[^>]*>(.*?)</code>\s*</pre>",
    re.IGNORECASE | re.DOTALL,
)


def _looks_like_mermaid(inner_text: str) -> bool:
    for line in inner_text.splitlines():
        t = line.strip()
        if not t or t.startswith("%%"):  # 공백·directive/comment 스킵
            continue
        first = t.split(None, 1)[0]
        return any(first == k or first.startswith(k) for k in _MERMAID_KEYWORDS)
    return False


def _rewrite_mermaid_codeblocks(body: bytes) -> bytes:
    r"""`<pre><code>` 로 저작된 mermaid 코드펜스를 `<pre class="mermaid">` 로 재작성.
    엔티티(`&gt;`·`&lt;`)는 유지 — 브라우저 textContent 가 `-->`·`<` 로 자동 복원해
    mermaid.run() 이 올바로 파싱함. 단 라벨 줄바꿈 의도의 리터럴 `\n` 은 `&lt;br/&gt;`
    (textContent = `<br/>`)로 치환해 노드 라벨이 줄바꿈되게 한다."""
    import html as _html

    def _sub(m):
        inner = m.group(1)
        text = _html.unescape(inner.decode("utf-8", "replace"))
        if not _looks_like_mermaid(text):
            return m.group(0)
        rewritten = inner.replace(rb"\n", b"&lt;br/&gt;")
        return b'<pre class="mermaid">' + rewritten + b"</pre>"

    return _CODEBLOCK_RE.sub(_sub, body)


def _normalize_mermaid_runtime(body: bytes) -> bytes:
    """페이지 저작 mermaid <script>(esm/umd·버전 제각각)를 제거하고 서버 표준
    pinned UMD 런타임으로 치환. 코드펜스 저작(`<pre><code>`)은 먼저 `class="mermaid"`
    로 재작성(Issue256) 후 처리. `class="mermaid"` 블록이 있을 때만 런타임 주입."""
    body = _rewrite_mermaid_codeblocks(body)
    if b'class="mermaid"' not in body:
        return body

    def _drop(m):
        return b"" if _MERMAID_LOADER_RE.search(m.group(0)) else m.group(0)

    body = _MERMAID_SCRIPT_RE.sub(_drop, body)
    return _inject_before_body_end(body, MERMAID_RUNTIME)


# Issue: a모드(`..show`) htm 은 Claude 가 매 렌더 `<style>` 전체를 손으로 재작성하므로
#   canonical 헤더 CSS(`header { position:sticky; background:hsl(238,45%,80%) … }`)를
#   일관되게 재현하지 못한다(관측: 5개 중 3개가 `header{}` 규칙 누락 → `<header>` 가
#   무스타일 body flow 로 흘러 보라 바·중앙 제목·버튼 chip 이 사라짐). Issue244(mermaid)
#   와 동일 철학으로 서버가 단일 권위로 강제한다: `<header>` 엘리먼트는 있는데 그것을
#   스타일하는 `header{` 규칙이 없으면 canonical 헤더 CSS 를 `<head>` 에 주입한다.
#   (이미 `header{` 규칙이 있으면 저작본을 존중하고 no-op.)
# Issue616_6: 표시 계층 경로 축약 — 사용자 홈 절대경로(`/Users/<이름>/…`)가 화면에 그대로 나가면
#   사용자 이름이 제품 표면에 노출된다. 표시 문자열에서만 `~` 로 줄인다(링크·기능이 쓰는 값은 건드리지 않는다).
def _tilde_home(text):
    """문자열 속 홈 디렉토리 접두를 `~` 로. 형제 접두(`/Users/xx` vs `/Users/xxy`)는 경계로 거른다."""
    if not isinstance(text, str) or not text:
        return text
    home = os.path.expanduser("~").rstrip("/")
    if not home or home == "/":
        return text
    return re.sub(re.escape(home) + r"(?![\w.-])", "~", text)


_HTML_RAW_BLOCK_RE = re.compile(rb"(<script\b.*?</script>|<style\b.*?</style>)", re.IGNORECASE | re.DOTALL)
_HTML_TEXT_NODE_RE = re.compile(rb">([^<>]+)<")


def _tilde_home_html(body: bytes) -> bytes:
    """HTML 의 **보이는 텍스트 노드**만 홈 경로를 `~` 로. 속성(href·title·data-*)과 script·style 은 보존 —
    링크·복사·에디터 열기가 실제 경로를 쓰기 때문이다."""
    home = os.path.expanduser("~").rstrip("/").encode("utf-8")
    if not home or home == b"/" or home not in body:
        return body
    pat = re.compile(re.escape(home) + rb"(?![\w.-])")
    out = []
    for part in _HTML_RAW_BLOCK_RE.split(body):
        if part[:7].lower() == b"<script" or part[:6].lower() == b"<style":
            out.append(part)
        else:
            out.append(_HTML_TEXT_NODE_RE.sub(lambda m: b">" + pat.sub(b"~", m.group(1)) + b"<", part))
    return b"".join(out)


# Issue616_9: 초기 로드 무게 — /hub 228KB·/boards 712KB 는 거의 텍스트라 gzip 으로 1/4~1/5 이다.
#   1KB 미만은 압축 이득이 헤더 비용보다 작아 그대로 둔다. 클라이언트가 gzip 을 받는다고 밝힌 경우만.
_GZIP_MIN_BYTES = 1024


def _maybe_gzip(body: bytes, accept_encoding: str):
    """(본문, Content-Encoding|None). Accept-Encoding 에 gzip 이 있고 본문이 충분히 클 때만 압축."""
    import gzip as _gz
    if len(body) < _GZIP_MIN_BYTES:
        return body, None
    if not re.search(r"(^|[\s,])gzip(\s*;\s*q=(?!0(\.0*)?\b)[0-9.]+)?\s*(,|$)", accept_encoding or "", re.IGNORECASE):
        return body, None
    return _gz.compress(body, compresslevel=5), "gzip"


_HEADER_EL_RE = re.compile(rb"<header\b", re.IGNORECASE)
_HEADER_CSS_RE = re.compile(rb"header\s*\{", re.IGNORECASE)
HUB_HEADER_CSS = (
    b'<style id="hub-header-normalized">'
    b"header { position: sticky; top: 0; z-index: 100; display: flex; align-items: center;"
    b"  justify-content: space-between; gap: 1rem; flex-wrap: wrap; padding: 0.9rem 1.4rem;"
    b"  margin-inline: calc(50% - 50vw); background: hsl(238,45%,80%); color: #1a1a1a; }"
    b"header > .hub-link { flex: 0 0 auto; }"
    b"header h1 { margin: 0; font-size: 1.15rem; flex: 1 1 auto; min-width: 0; text-align: center; }"
    b"header .header-actions { display: flex; align-items: center; gap: 0.5rem; flex: 0 0 auto; }"
    b"header .proj-badge, header .sess-link, header .hub-link, header button {"
    b"  display: inline-flex; align-items: center; line-height: 1; color: #1a1a1a;"
    b"  text-decoration: none; cursor: pointer; white-space: nowrap; background: rgba(0,0,0,0.08);"
    b"  border: 1px solid rgba(0,0,0,0.15); padding: 0.2rem 0.6rem; border-radius: 6px; font-size: 0.85rem; }"
    b"header .hub-nav { display: flex; align-items: center; gap: 0.3rem; flex: 0 0 auto; flex-wrap: wrap; }"
    b"header .hub-nav a { display: inline-flex; align-items: center; line-height: 1; color: #1a1a1a;"
    b"  text-decoration: none; white-space: nowrap; background: rgba(0,0,0,0.05);"
    b"  border: 1px solid rgba(0,0,0,0.12); padding: 0.2rem 0.55rem; border-radius: 6px; font-size: 0.8rem; }"
    b"header .hub-nav a:hover { background: rgba(0,0,0,0.16); text-decoration: underline; }"
    b"header .hub-nav a[aria-current=page] { background: rgba(0,0,0,0.18); font-weight: 600; }"
    b"header .copy-link, header .close-btn { justify-content: center; padding: 0.2rem 0.5rem; }"
    b"header .close-btn { margin-left: 0.6rem; }"
    b"header .close-btn:hover { background: rgba(200,0,0,0.18); }"
    b"header .proj-badge:hover, header .sess-link:hover, header .hub-link:hover, header button:hover {"
    b"  background: rgba(0,0,0,0.16); text-decoration: underline; }"
    b"</style>"
)


# 본문 폭·표 정규화 (Issue: 문서 body max-width 중앙정렬로 헤더(full-bleed)와 폭 불일치 +
#   표 셀 넘침 잘림). 저작본 body{max-width} 를 무시하고 창 전체 폭 사용 + 표/코드/이미지가
#   컨테이너를 넘지 않게 강제. 항상 주입(header CSS 와 달리 저작본 유무 무관), <body> 직전에
#   넣어 <head> 저작 스타일보다 뒤 → 동일 특이도 tie 를 이기고 !important 로 확실히 override.
HUB_BODY_CSS = (
    b'<style id="hub-body-normalized">'
    b"body { max-width: none !important; margin: 0 !important;"
    b"  padding: 0 1.4rem 3rem !important; box-sizing: border-box; }"
    b"table { width: 100% !important; table-layout: auto; }"
    b"th, td { overflow-wrap: anywhere; word-break: break-word; }"
    b"pre, code { max-width: 100%; overflow-x: auto; }"
    b"img { max-width: 100%; height: auto; }"
    b"</style>"
)


def _normalize_hub_body_css(body: bytes) -> bytes:
    """저작 문서의 body max-width 중앙정렬을 무력화하고 창 전체 폭으로 렌더,
    표·코드·이미지가 뷰포트를 넘지 않게 강제(셀 텍스트는 wrap). 항상 주입."""
    return _inject_before_body_end(body, HUB_BODY_CSS)


def _normalize_hub_header_css(body: bytes) -> bytes:
    """`<header>` 엘리먼트가 있는데 그것을 스타일하는 `header{` CSS 규칙이 없으면
    canonical 헤더 CSS 를 `<head>` 에 주입(없으면 <body> 직전, 그것도 없으면 prepend).
    이미 `header{` 규칙이 있으면 저작본 존중 no-op."""
    if not _HEADER_EL_RE.search(body):
        return body
    if _HEADER_CSS_RE.search(body):
        return body
    low = body.lower()
    idx = low.rfind(b"</head>")
    if idx < 0:
        idx = low.find(b"<body")
    if idx < 0:
        return HUB_HEADER_CSS + body
    return body[:idx] + HUB_HEADER_CSS + body[idx:]


# 구 builder 산출 issue-map/projects-map 은 `<header>` 없이 `<h1>` 바만 방출했다(신 builder,
#   prj3 Issue320 부터 canonical <header> 방출). 이미 생성된 stale 맵은 재생성 전까지 헤더
#   아이콘이 없으므로, serve 시점에 첫 `<h1>` 을 canonical <header>(🗂hub-link + 📁proj-badge +
#   ✕close)로 승격한다. 🔗 복사 버튼은 COPY_LINK_SHIM, header CSS 는 _normalize_hub_header_css
#   가 후속으로 채운다. 이미 `<header>` 가 있으면(신 builder·authored) no-op.
_H1_RE = re.compile(rb"<h1\b[^>]*>(.*?)</h1>", re.IGNORECASE | re.DOTALL)


def _synthesize_hub_header(body: bytes, proj_cwd: str, proj_label: str) -> bytes:
    """헤더 없는 builder 맵(issue-map/projects-map)에 canonical <header> 합성 주입.
    첫 <h1> 을 헤더로 승격. proj_cwd 는 📁 proj-badge 의 /open-project 대상."""
    if _HEADER_EL_RE.search(body):
        return body
    m = _H1_RE.search(body)
    if not m:
        return body
    label = html.escape(proj_label)
    cwd_esc = html.escape(proj_cwd)
    onclick = (
        "event.preventDefault();fetch('/open-project',{method:'POST',"
        "headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({cwd:'" + cwd_esc + "'})})"
        ".then(function(r){return r.json();}).then(function(j){if(j&&j.error)"
        "alert('VSCode 열기 실패: '+j.error);})"
        ".catch(function(){alert('hub 서버 미응답 — VSCode 열기 실패');});"
    )
    pre = (
        '<header>\n'
        '  <a class="hub-link" href="/hub" target="fpm-hub" '
        'title="통합 모니터링 Hub">'
        '<img src="/fpm-icon.png" alt="Hub" '
        'style="height:1.2em;vertical-align:-0.25em;"></a>\n'
        '  <h1>'
    ).encode("utf-8")
    post = (
        '</h1>\n'
        '  <nav class="header-actions">\n'
        '    <a class="proj-badge" href="#" '
        'title="클릭 → VSCode 로 ' + label + ' 열기" '
        'onclick="' + onclick + '">\U0001F4C1 ' + label + '</a>\n'
        '    <button type="button" class="close-btn" '
        'title="이 문서 탭 닫기" '
        'onclick="window.close()">✕</button>\n'
        '  </nav>\n'
        '</header>'
    ).encode("utf-8")
    return body[:m.start()] + pre + m.group(1) + post + body[m.end():]
