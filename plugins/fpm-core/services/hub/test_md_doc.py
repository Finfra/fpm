#!/usr/bin/env python3
# test_md_doc.py — Issue353_1 회귀 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). md-first 셸 렌더(/md-doc) +
#   register-doc `.md` 확장(stem·autoheal·autoregister·self-heal)을 검증한다.
#
# 실행: python3 services/hub/test_md_doc.py
"""server.py /md-doc 라우트 + md_shell 템플릿 (Issue353_1) 단위 테스트."""
import os
import sys
import tempfile
from urllib.parse import urlparse, quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402
import md_shell  # noqa: E402
import open_handlers  # noqa: E402

PASS = 0
FAIL = 0

# Issue770: Windows 의 os.path.expanduser("~") 는 HOME 이 아니라 USERPROFILE 을 읽는다(3.8+) — 가짜 홈을 심는 테스트는
#   둘 다 맞춰야 서버(expanduser)가 같은 홈을 본다. POSIX 는 HOME 만 만진다(무변경)
_ORIG_USERPROFILE = os.environ.get("USERPROFILE")


def _set_home(path):
    os.environ["HOME"] = path
    if os.name == "nt":
        os.environ["USERPROFILE"] = path


def _restore_home(orig):
    os.environ["HOME"] = orig
    if os.name == "nt" and _ORIG_USERPROFILE is not None:
        os.environ["USERPROFILE"] = _ORIG_USERPROFILE


def _pop_home():
    os.environ.pop("HOME", None)
    if os.name == "nt":
        if _ORIG_USERPROFILE is None:
            os.environ.pop("USERPROFILE", None)
        else:
            os.environ["USERPROFILE"] = _ORIG_USERPROFILE



def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


def pcheck_md(name, cond):
    """md 링크 경로 계산(서버 `_md_openable_targets` ↔ 클라 md_shell `localHref`)은 `/` 로 시작하는 POSIX 절대경로 전제다 —
    Windows 드라이브 경로(`C:\\…`)로의 확장은 서버·클라 한 쌍의 설계 변경이라 이 이슈 범위 밖(Issue770 후속). Windows 는 skip 표기"""
    if os.name == "nt":
        print(f"  skip {name} — Windows 드라이브 경로 미지원(서버·클라 한 쌍 · Issue770 후속)")
    else:
        check(name, cond)


# --- 파일명 패턴 게이트 (_htm_output_stem / _HTM_DOC_PATH_RE) ---
check("stem: hub_htm_*.md 인식", server._htm_output_stem("hub_htm_1722800000_x.md") == "hub_htm_1722800000_x")
check("stem: 규약 밖 md 거부", server._htm_output_stem("notes.md") == "")
check("stem: 기존 htm 인식 유지", server._htm_output_stem("hub_htm_1_a.htm") == "hub_htm_1_a")
check("autoheal 정규식: htm 디렉토리 md 매치",
      server._HTM_DOC_PATH_RE.search("x /p/_doc_work/htm/hub_htm_1_a.md y") is not None)
check("autoheal 정규식: legacy html 매치 유지",
      server._HTM_DOC_PATH_RE.search("/p/_doc_work/z_htm/claude-htm-123.html") is not None)
check("autoheal 정규식: 규약 밖 md 비매치",
      server._HTM_DOC_PATH_RE.search("/p/_doc_work/htm/readme.md") is None)

# --- frontmatter 분리 (marked 가 YAML 을 모름 → 떼지 않으면 본문에 노출) ---
meta, body_md = md_shell.split_frontmatter(
    '---\ntitle: "제목: 콜론 포함"\nsid: abc-123\n---\n\n# 본문\n\n내용\n')
check("frontmatter meta 파싱 (인용부호 제거)", meta.get("title") == "제목: 콜론 포함")
check("frontmatter sid 파싱", meta.get("sid") == "abc-123")
check("frontmatter 가 본문에서 분리됨", body_md.lstrip().startswith("# 본문"))
meta2, body2 = md_shell.split_frontmatter("# frontmatter 없는 문서\n")
check("frontmatter 없으면 원문 그대로", meta2 == {} and body2.startswith("# frontmatter"))
meta3, body3 = md_shell.split_frontmatter("본문 시작\n\n---\n\n구분선은 frontmatter 아님\n")
check("본문 중간 --- 은 frontmatter 로 오인하지 않음", meta3 == {} and "구분선" in body3)

# --- md_shell 템플릿 (serve 시점 XSS 불가침) ---
XSS_MD = "# t\n\n</script><script>alert(1)</script>\n\n<img src=x onerror=alert(2)>\n"
nonce = md_shell.make_nonce()
page = md_shell.render_md_shell(XSS_MD, "t", "/p/_doc_work/htm/hub_htm_1.md", nonce)
check("md 원문 <script> 는 JSON \\u003c 이스케이프", b"\\u003cscript>alert(1)" in page)
check("serve 시점 실행 가능한 주입 script 없음", b"<script>alert(1)" not in page)
check("onerror 인라인 핸들러도 태그로 실리지 않음", b"<img src=x onerror" not in page)
check("nonce 가 셸 스크립트에 부여됨", f'nonce="{nonce}"'.encode() in page)
check("CSP: script-src nonce + jsdelivr 한정",
      f"'nonce-{nonce}'" in md_shell.csp_header(nonce)
      and "cdn.jsdelivr.net" in md_shell.csp_header(nonce)
      and "unsafe-inline" not in md_shell.csp_header(nonce).split("style-src")[0])


# --- ALLOWED_URI_REGEXP: vscode 스킴 허용 + 위험 스킴 차단 (M1-후속 회귀) ---
# DOMPurify 는 이 정규식에 **매치되지 않는** href/src 를 제거한다. JS 정규식과 파이썬
# `re` 문법이 호환되는 표현이라 여기서 직접 판정을 재현해 검증한다.
import re as _re  # noqa: E402
_URI_RE = _re.compile(md_shell.ALLOWED_URI_REGEXP, _re.IGNORECASE)
check("vscode://file 링크 허용 (Issue201 회귀 차단)",
      _URI_RE.match("vscode://file$HOME/_git/___pm/Issue.md") is not None)
check("http(s)·mailto 등 기본 스킴 유지",
      all(_URI_RE.match(u) for u in
          ("https://ex.com/a", "http://127.0.0.1:9876/hub", "mailto:a@b.c", "tel:+8210")))
check("상대경로·앵커·프로토콜 상대 URL 유지",
      all(_URI_RE.match(u) for u in ("../capture/x.png", "#sec", "/fpm-icon.png", "//ex.com/a")))
check("javascript: 차단", _URI_RE.match("javascript:alert(1)") is None)
check("data: 차단", _URI_RE.match("data:text/html;base64,PHNjcmlwdD4=") is None)
check("대문자·혼합 표기 우회 차단 (JAVASCRIPT:)",
      _URI_RE.match("JAVASCRIPT:alert(1)") is None
      and _URI_RE.match("JaVaScRiPt:alert(1)") is None)
check("file: 스킴은 비허용 유지 (이미지 경로는 /htm-res 재작성 담당)",
      _URI_RE.match("file:///etc/passwd") is None)
check("RENDER_JS 에 플레이스홀더가 남지 않고 정규식이 주입됨",
      "__ALLOWED_URI_REGEXP__" not in md_shell.RENDER_JS
      and "xmpp|vscode" in md_shell.RENDER_JS
      and "ALLOWED_URI_REGEXP: ALLOWED_URI_REGEXP" in md_shell.RENDER_JS)

# --- /md-doc 라우트 (_FakeHandler) ---
class _FakeWriter:
    def __init__(self, outer):
        self.outer = outer

    def write(self, b):
        self.outer.raw += b


class _FakeHandler(server.Handler):
    def __init__(self):
        self.client_address = ("127.0.0.1", 0)
        self.json_responses = []
        self.raw = b""
        self.raw_headers = {}
        self._status = None

    def _send_json(self, status, body):
        self.json_responses.append((status, body))

    def send_response(self, status):
        self._status = status

    def send_header(self, k, v):
        self.raw_headers[k] = v

    def end_headers(self):
        pass

    @property
    def wfile(self):
        return _FakeWriter(self)


TMP = tempfile.mkdtemp(prefix="md-doc-test-")
HTM_DIR = os.path.join(TMP, "proj", "_doc_work", "htm")
ARCH_DIR = os.path.join(TMP, "proj", "_doc_work", "z_done", "htm")
os.makedirs(HTM_DIR)
os.makedirs(ARCH_DIR)

MD1 = os.path.join(HTM_DIR, "hub_htm_1722800001_alpha.md")
open(MD1, "w").write("---\ntitle: 알파 문서\n---\n\n# 헤딩\n\n본문 요약 대상 문장.\n")
MD_AUTO = os.path.join(HTM_DIR, "hub_htm_1722800002_beta.md")
open(MD_AUTO, "w").write("# beta\n\nauto-register me\n")
MD_OUT = os.path.join(TMP, "proj", "notes.md")  # 규약 밖 (autoregister 불가)
open(MD_OUT, "w").write("# outside\n")
HTM1 = os.path.join(HTM_DIR, "hub_htm_1722800003_gamma.htm")
open(HTM1, "w").write("<html><body>g</body></html>")

server.HTM_REGISTRY = os.path.join(TMP, "htm-registry.json")
server.HTM_CLEARED = os.path.join(TMP, "htm-cleared.json")
server.save_registry(server.HTM_REGISTRY, [{"path": MD1}, {"path": HTM1}])
server.save_registry(server.HTM_CLEARED, [])


def _get_md(url):
    h = _FakeHandler()
    h.path = url
    h._handle_md_doc(urlparse(url))
    return h


def _get_htm(url):
    h = _FakeHandler()
    h.path = url
    h._handle_htm_doc(urlparse(url))
    return h


r = _get_md(f"/md-doc?path={quote(MD1, safe='')}")
check("등록 md → 200 html 셸", r._status == 200
      and r.raw_headers.get("Content-Type", "").startswith("text/html"))
check("CSP 헤더 동봉", "Content-Security-Policy" in r.raw_headers)
check("md 본문이 JSON 으로 실림", b"\\ubcf8\\ubb38" in r.raw or "본문".encode("unicode_escape") in r.raw or b"md-src" in r.raw)
check("shim(닫기 버튼) 주입 + nonce 부여", b"<script>" not in r.raw)  # 전 인라인 script 에 nonce
check("canonical header 마크업 존재", b"<header>" in r.raw
      and b'class="header-actions"' in r.raw and b'class="hub-link"' in r.raw)
check("header CSS 정규화 주입", b'id="hub-header-normalized"' in r.raw)
check("frontmatter 는 본문에 렌더되지 않음", b"title: " not in r.raw)
check("frontmatter title 이 헤더 h1 에 반영", "알파 문서".encode() in r.raw)

r = _get_md(f"/md-doc?path={quote(MD_OUT, safe='')}")
check("규약 밖 미등록 md → 403", r.json_responses and r.json_responses[0][0] == 403)

r = _get_md(f"/md-doc?path={quote(MD_AUTO, safe='')}")
check("canonical 규약 md self-heal autoregister → 200", r._status == 200)
reg_now = {os.path.realpath(e.get("path")) for e in server.load_registry(server.HTM_REGISTRY)}
check("autoregister 가 registry 에 기록", os.path.realpath(MD_AUTO) in reg_now)

r = _get_md(f"/md-doc?path={quote(HTM1, safe='')}")
check("등록돼도 md 외 확장자는 403", r.json_responses and r.json_responses[0][0] == 403)

r = _get_htm(f"/htm-doc?path={quote(MD1, safe='')}")
check("/htm-doc 로 온 md 는 302 → /md-doc",
      r._status == 302 and r.raw_headers.get("Location", "").startswith("/md-doc?path="))

# ENOENT 이동 self-heal (htm/ → z_done/htm/)
moved_to = os.path.join(ARCH_DIR, os.path.basename(MD1))
os.rename(MD1, moved_to)
r = _get_md(f"/md-doc?path={quote(MD1, safe='')}")
check("아카이브 이동 md self-heal → 200", r._status == 200)
reg_now = {os.path.realpath(e.get("path")) for e in server.load_registry(server.HTM_REGISTRY)}
check("self-heal 이 registry 경로 갱신",
      os.path.realpath(moved_to) in reg_now and os.path.realpath(MD1) not in reg_now)

# --- 카드 메타 추출 md 대응 ---
check("title: frontmatter 추출", server.Handler._extract_html_title(moved_to) == "알파 문서")
summary = server.Handler._extract_html_summary(moved_to)
check("summary: frontmatter·헤딩 제외 본문 발췌",
      "본문 요약" in summary and "title" not in summary and "헤딩" not in summary)

# --- Issue634: 헤더 🗺️ 버튼 + 풍선(이슈맵 그림 + 이동 버튼) ---
# md_shell 단위 — 마크업·이스케이프·빈 값·CSP
CWD_X = '/p/a"<b>&c'
ENC_X = "%2Fp%2Fa%22%3Cb%3E%26c"
pop = md_shell.render_issue_map_pop(CWD_X, "프로젝트")
check("pop: 버튼은 이모지만(제목 텍스트 없음)",
      '<button type="button" class="im-pop-btn"' in pop and ">\U0001F5FA\uFE0F</button>" in pop
      and "프로젝트 이슈맵</button>" not in pop)
check("pop: 풍선 iframe 은 열 때 로드(data-src) + embed=1",
      f'data-src="/issue-map?cwd={ENC_X}&amp;embed=1"' in pop and ' src="/issue-map' not in pop)
check("pop: 그림 아래 이슈맵 이동 링크(embed 없음)",
      f'class="im-pop-go" href="/issue-map?cwd={ENC_X}"' in pop
      and pop.index("<iframe") < pop.index('class="im-pop-go"'))
check("pop: cwd HTML 특수문자가 마크업으로 새지 않음", "<b>" not in pop and 'a"<' not in pop)
check("pop: 접기 패널(details) 폐기", "<details" not in pop)
check("pop: 빈 cwd → 빈 문자열", md_shell.render_issue_map_pop("", "x") == "")
check("CSP: frame-src 'self' (와일드카드 없음)",
      "frame-src 'self';" in md_shell.csp_header("n") and "frame-src *" not in md_shell.csp_header("n"))
hdr = md_shell.render_header("t", "/p", "p", issue_map_cwd="/p")
check("header: 🗺️ 버튼이 헤더 header-actions 안", 'class="im-pop"' in hdr
      and hdr.index('class="header-actions"') < hdr.index('class="im-pop"') < hdr.index("</header>"))
check("header: 기본값 → 버튼 없음", "im-pop" not in md_shell.render_header("t", "/p", "p"))
p_on = md_shell.render_md_shell("# t\n", "t", "/p/_doc_work/htm/x.md", "N", "/p", "p",
                                issue_map_cwd="/p")
p_off = md_shell.render_md_shell("# t\n", "t", "/p/_doc_work/htm/x.md", "N", "/p", "p")
check("shell: 버튼은 헤더 안 · 본문 위 패널 없음", b'class="im-pop"' in p_on
      and p_on.index(b'class="im-pop"') < p_on.index(b"</header>") and b"im-panel" not in p_on)
check("shell: 풍선 스크립트에 nonce", b'nonce="N"' in p_on and b"im-pop" in p_on.split(b"</header>")[1])
check("shell: issue_map_cwd 기본값 → 버튼·iframe 없음",
      b'class="im-pop"' not in p_off and b"<iframe" not in p_off)
p_live = md_shell.render_live_shell("t", "/p", "p", "sid", "h", "tok", "N", issue_map_cwd="/p")
check("live shell: 같은 🗺️ 버튼", b'class="im-pop"' in p_live)

# 라우트 — `_issue_map_openable` 이 루트를 내면 패널, 아니면 없음
IM_PROJ = os.path.realpath(os.path.join(TMP, "improj"))
IM_HTM = os.path.join(IM_PROJ, "_doc_work", "htm")
os.makedirs(IM_HTM)
open(os.path.join(IM_PROJ, "Issue.md"), "w").write("# Issue\n")
IM_MD = os.path.join(IM_HTM, "hub_htm_1722800010_im.md")
open(IM_MD, "w").write("# im\n")
NOIM_PROJ = os.path.realpath(os.path.join(TMP, "noim"))  # Issue.md 없음
os.makedirs(os.path.join(NOIM_PROJ, "_doc_work", "htm"))
NOIM_MD = os.path.join(NOIM_PROJ, "_doc_work", "htm", "hub_htm_1722800011_noim.md")
open(NOIM_MD, "w").write("# noim\n")
_orig_roots = server._issue_map_roots
server._issue_map_roots = lambda: [IM_PROJ, NOIM_PROJ]
try:
    r = _get_md(f"/md-doc?path={quote(IM_MD, safe='')}")
    check("route: 맵을 열 수 있는 prj → 200 + 🗺️ 버튼", r._status == 200
          and f'data-src="/issue-map?cwd={quote(IM_PROJ, safe="")}&amp;embed=1"'.encode() in r.raw)
    check("route: CSP 헤더에 frame-src 'self'",
          "frame-src 'self'" in r.raw_headers.get("Content-Security-Policy", ""))
    r = _get_md(f"/md-doc?path={quote(NOIM_MD, safe='')}")
    check("route: Issue.md 없는 prj → 버튼 없음", r._status == 200 and b'class="im-pop"' not in r.raw)
    server._issue_map_roots = lambda: [NOIM_PROJ]
    r = _get_md(f"/md-doc?path={quote(IM_MD, safe='')}")
    check("route: 등록 트리 밖 prj → 버튼 없음", r._status == 200 and b'class="im-pop"' not in r.raw)
    # 모든 md 셸 문서 — /mq-doc·/sched-log 도 _send_md_html 한 벌이라 같은 판정을 탄다
    server._issue_map_roots = lambda: [IM_PROJ]
    h = _FakeHandler()
    h._send_md_html("# mq\n", "t", IM_MD, IM_PROJ, "improj")
    check("route: _send_md_html(mq-doc·sched 경로)도 버튼", h._status == 200 and b'class="im-pop"' in h.raw)
    h = _FakeHandler()
    h._send_md_html("# r\n", "t", IM_MD, "", "schedule")
    check("route: 프로젝트 없는 문서(sched-result) → 버튼 없음", h._status == 200 and b'class="im-pop"' not in h.raw)
finally:
    server._issue_map_roots = _orig_roots

# --- Issue649: 등록 prj 루트의 `_doc_work/**.md` 열람 (registry 무기록) ---
# 허용표: 등록 prj 루트 하위 · `_doc_work` 요소 포함 · 실존 일반 파일 · `.md` · 비민감 · 제외 폴더 아님 ·
#   realpath 후에도 루트 안(symlink 탈출 차단). prj0(= ~)은 홈 직하 `_doc_work` 만.
P649 = os.path.realpath(os.path.join(TMP, "p649"))
PRJ_A = os.path.join(P649, "prjA")             # 등록 prj
PRJ_B = os.path.join(P649, "prjB")             # 미등록
HOME_X = os.path.join(P649, "home")            # prj0(= ~) 대역
OUT_X = os.path.join(P649, "outside")          # 어느 등록 루트 밖
for _d in (os.path.join(PRJ_A, "_doc_work", "report", "_dailyBriefing"),
           os.path.join(PRJ_A, "_doc_work", "z_log", "daily-digest"),
           os.path.join(PRJ_B, "_doc_work", "report"),
           os.path.join(HOME_X, "_doc_work", "report"),
           os.path.join(HOME_X, "other", "_doc_work", "report"),
           OUT_X):
    os.makedirs(_d)
_W = lambda p, t="# t\n\n![i](img.png)\n": open(p, "w").write(t)
A_REP = os.path.join(PRJ_A, "_doc_work", "report", "x_report.md")
A_DAILY = os.path.join(PRJ_A, "_doc_work", "report", "_dailyBriefing", "2026.10.18.md")
A_DIGEST = os.path.join(PRJ_A, "_doc_work", "z_log", "daily-digest", "d.md")
A_ISSUE = os.path.join(PRJ_A, "Issue.md")
A_DOT = os.path.join(PRJ_A, "_doc_work", "report", ".secret.md")
A_HTM = os.path.join(PRJ_A, "_doc_work", "report", "r.htm")
A_LINK = os.path.join(PRJ_A, "_doc_work", "report", "link.md")
A_IMG = os.path.join(PRJ_A, "_doc_work", "report", "img.png")
B_REP = os.path.join(PRJ_B, "_doc_work", "report", "y.md")
H_REP = os.path.join(HOME_X, "_doc_work", "report", "h.md")
H_SUB = os.path.join(HOME_X, "other", "_doc_work", "report", "h2.md")
H_ISSUE = os.path.join(HOME_X, "Issue.md")
OUT_MD = os.path.join(OUT_X, "out.md")
for _p in (A_REP, A_DAILY, A_DIGEST, A_ISSUE, A_DOT, A_HTM, B_REP, H_REP, H_SUB, H_ISSUE, OUT_MD):
    _W(_p)
open(A_IMG, "wb").write(b"\x89PNG\r\n\x1a\n")
os.symlink(OUT_MD, A_LINK)

_orig_dirs, _orig_home = server._registered_project_dirs, os.environ.get("HOME")
server._registered_project_dirs = lambda: [PRJ_A, HOME_X]
_set_home(HOME_X)
try:
    def _reg_snapshot():
        return (open(server.HTM_REGISTRY).read(), open(server.HTM_CLEARED).read())
    before = _reg_snapshot()

    r = _get_md(f"/md-doc?path={quote(A_REP, safe='')}")
    check("649 ⓐ 등록 prj `_doc_work/report/x.md` → 200 md 셸",
          r._status == 200 and r.raw_headers.get("Content-Type", "").startswith("text/html"))
    check("649 ⓐ registry·tombstone 불변(카드·prune 부작용 0)", _reg_snapshot() == before)
    check("649 ⓐ 헤더 프로젝트 배지는 등록 prj 루트로 해소", os.path.basename(PRJ_A).encode() in r.raw)

    for name, path in (("미등록 prj", B_REP), ("등록 루트 밖 /tmp 류", OUT_MD)):
        r = _get_md(f"/md-doc?path={quote(path, safe='')}")
        check(f"649 ⓑ {name} → 403", r.json_responses and r.json_responses[0][0] == 403)
    for name, path in (("_dailyBriefing", A_DAILY), ("z_log 하위", A_DIGEST)):
        r = _get_md(f"/md-doc?path={quote(path, safe='')}")
        check(f"649 ⓒ 제외 폴더({name}) → 403", r.json_responses and r.json_responses[0][0] == 403)
    r = _get_md(f"/md-doc?path={quote(A_ISSUE, safe='')}")
    check("649 ⓓ `_doc_work` 밖 등록 prj md(Issue.md) → 403", r.json_responses and r.json_responses[0][0] == 403)
    r = _get_md(f"/md-doc?path={quote(A_LINK, safe='')}")
    check("649 ⓔ symlink 탈출 → 403", r.json_responses and r.json_responses[0][0] == 403)
    r = _get_md(f"/md-doc?path={quote(A_DOT, safe='')}")
    check("649 ⓕ sensitive(dotfile) → 403", r.json_responses and r.json_responses[0][0] == 403)
    r = _get_md(f"/md-doc?path={quote(A_HTM, safe='')}")
    check("649 ⓖ `.htm` 은 범위 밖 → 종전 403", r.json_responses and r.json_responses[0][0] == 403)
    r = _get_htm(f"/htm-doc?path={quote(A_HTM, safe='')}")
    check("649 ⓖ /htm-doc 로 온 `.htm` 도 종전 403", r.json_responses and r.json_responses[0][0] == 403)

    # ④ prj0(= ~) — 홈 직하 `_doc_work` 만
    r = _get_md(f"/md-doc?path={quote(H_REP, safe='')}")
    check("649 ④ 홈 직하 `_doc_work` md → 200", r._status == 200)
    r = _get_md(f"/md-doc?path={quote(H_SUB, safe='')}")
    check("649 ④ 홈 하위 폴더의 `_doc_work` md(미등록 repo) → 403", r.json_responses and r.json_responses[0][0] == 403)
    r = _get_md(f"/md-doc?path={quote(H_ISSUE, safe='')}")
    check("649 ④ 홈 직하 Issue.md → 403", r.json_responses and r.json_responses[0][0] == 403)

    # ⑥ 같은 판정 함수 — /htm-doc .md 302, /htm-res 상대 이미지
    r = _get_htm(f"/htm-doc?path={quote(A_REP, safe='')}")
    check("649 ⑥ /htm-doc 로 온 등록 prj md → 302 /md-doc",
          r._status == 302 and r.raw_headers.get("Location", "").startswith("/md-doc?path="))
    r = _get_htm(f"/htm-doc?path={quote(B_REP, safe='')}")
    check("649 ⑥ /htm-doc 미등록 prj md → 403", r.json_responses and r.json_responses[0][0] == 403)

    def _get_res(doc, rel):
        h = _FakeHandler()
        h._handle_htm_res(urlparse(f"/htm-res?doc={quote(doc, safe='')}&rel={quote(rel, safe='')}"))
        return h
    r = _get_res(A_REP, "img.png")
    check("649 ⑥ /htm-res 등록 prj md 의 상대 이미지 → 200", r._status == 200 and r.raw.startswith(b"\x89PNG"))
    r = _get_res(A_REP, "../../../outside/out.png")
    check("649 ⑥ /htm-res jail 밖 → 403", r.json_responses and r.json_responses[0][0] == 403)
    r = _get_res(B_REP, "img.png")
    check("649 ⑥ /htm-res 미등록 prj md → 403", r.json_responses and r.json_responses[0][0] == 403)
    check("649 ⑥ /htm-res 도 registry 불변", _reg_snapshot() == before)

    # canonical 규약 md 는 종전대로 autoregister(Issue337) — 신규 분기가 가로채지 않는다
    A_CANON = os.path.join(PRJ_A, "_doc_work", "htm", "hub_htm_1722800649_canon.md")
    os.makedirs(os.path.dirname(A_CANON))
    _W(A_CANON)
    r = _get_md(f"/md-doc?path={quote(A_CANON, safe='')}")
    reg_now = {os.path.realpath(e.get("path")) for e in server.load_registry(server.HTM_REGISTRY)}
    check("649 canonical htm 폴더 md 는 종전 autoregister 유지",
          r._status == 200 and os.path.realpath(A_CANON) in reg_now)
finally:
    server._registered_project_dirs = _orig_dirs
    if _orig_home is None:
        _pop_home()
    else:
        _restore_home(_orig_home)

# --- Issue721: 로컬 링크 정규화의 서버 몫 + 프로젝트 밖 상대 이미지(F) ---
#   클라(RENDER_JS walkTokens)는 test_md_links_issue721.js 가 본다. 여기는 ① 서버가 셸에 싣는
#   재료(home·열 수 있는 .md 목록) ② /htm-res rel 의 $HOME jail(abs 모드와 같은 등급) ③ self IP.
F721 = os.path.realpath(os.path.join(TMP, "f721"))
HOME_F = os.path.join(F721, "home")
PRJ_F = os.path.join(HOME_F, "_git", "__all", "social")
COMMON_F = os.path.join(HOME_F, "_git", "___common", "_rsc")
for _d in (os.path.join(PRJ_F, "_doc_work", "report"), os.path.join(PRJ_F, "_doc_work", "plan"), COMMON_F):
    os.makedirs(_d)
F_DOC = os.path.join(PRJ_F, "_doc_work", "report", "a.md")
F_PLAN = os.path.join(PRJ_F, "_doc_work", "plan", "p.md")
F_ISSUE = os.path.join(PRJ_F, "Issue.md")
F_IMG = os.path.join(COMMON_F, "hermes.png")
F_DOT = os.path.join(COMMON_F, ".secret.png")
F_OUT_IMG = os.path.join(F721, "outside.png")
for _p in (F_DOC, F_PLAN, F_ISSUE):
    open(_p, "w").write("# t\n")
for _p in (F_IMG, F_DOT, F_OUT_IMG):
    open(_p, "wb").write(b"\x89PNG\r\n\x1a\n")
F_MD = ("# t\n\n[plan](../plan/p.md) [plan2](../plan/p.md#x) [iss](../../Issue.md)\n"
        "[img](../../../../___common/_rsc/hermes.png) [ref][r1] [f](file://" + F_PLAN + ")\n"
        "[t](~/_git/__all/social/_doc_work/plan/p.md) [w](https://ex.com/a.md)\n\n[r1]: ../plan/p.md\n")

_orig_dirs, _orig_home = server._registered_project_dirs, os.environ.get("HOME")
server._registered_project_dirs = lambda: [PRJ_F]
_set_home(HOME_F)
try:
    opened = server._md_openable_targets(F_MD, F_DOC)
    pcheck_md("721 ① 상대 .md 중 서버가 여는 경로(_doc_work)만 목록에", F_PLAN in opened)
    check("721 ① Issue.md(_doc_work 밖)는 목록 밖 → 클라가 vscode 로", F_ISSUE not in opened)
    check("721 ① 비 md·http 는 목록 밖", all(p.endswith(".md") and p.startswith("/") for p in opened))
    check("721 ① 중복 없음(같은 대상 여러 표기)", len(opened) == len(set(opened)))

    page = md_shell.render_md_shell(F_MD, "t", F_DOC, "N", home=HOME_F, md_open=opened)
    pcheck_md("721 ① 셸이 md-links cfg(home·mdOpen)를 싣는다",
          b'id="md-links"' in page and HOME_F.encode() in page.split(b'id="md-links"')[1][:2000])
    check("721 ① hubRenderMd 에 cfg 를 넘긴다", b"window.hubRenderMd(document.getElementById('md-root'), md, docAbs, links)" in page)

    r = _get_md(f"/md-doc?path={quote(F_DOC, safe='')}")
    check("721 ① /md-doc 응답 셸에 home 주입", r._status == 200 and b'id="md-links"' in r.raw)
    open(F_DOC, "w").write(F_MD)
    r = _get_md(f"/md-doc?raw=1&path={quote(F_DOC, safe='')}")
    pcheck_md("721 ① raw(라이브 인라인) 응답도 md_open·home 동봉",
          r.json_responses and r.json_responses[0][0] == 200
          and F_PLAN in r.json_responses[0][1].get("md_open", [])
          and r.json_responses[0][1].get("home") == HOME_F)

    def _res(rel, ip="127.0.0.1"):
        h = _FakeHandler()
        h.client_address = (ip, 0)
        h._handle_htm_res(urlparse(f"/htm-res?doc={quote(F_DOC, safe='')}&rel={quote(rel, safe='')}"))
        return h
    r = _res("../../../../___common/_rsc/hermes.png")
    check("721 F 프로젝트 밖·$HOME 안 상대 이미지 → 200", r._status == 200 and r.raw.startswith(b"\x89PNG"))
    r = _res("../../../../___common/_rsc/hermes.png", ip="192.168.0.9")
    check("721 F 같은 요청이라도 self 아닌 클라 → 403(abs 모드와 같은 등급)",
          r.json_responses and r.json_responses[0][0] == 403)
    server.SELF_IPS.add("100.64.0.7")
    try:
        r = _res("../../../../___common/_rsc/hermes.png", ip="100.64.0.7")
        check("721 F 자기 tailscale IP(self) 클라 → 200", r._status == 200)
        h = _FakeHandler()
        h.client_address = ("100.64.0.7", 0)
        h._handle_htm_res(urlparse(f"/htm-res?doc={quote(F_DOC, safe='')}&abs={quote(F_IMG, safe='')}"))
        check("721 F abs 모드도 self IP 허용(hub 는 tailscale 호스트명으로 열린다)", h._status == 200)
    finally:
        server.SELF_IPS.discard("100.64.0.7")
    r = _res("../../../../___common/_rsc/.secret.png")
    check("721 F $HOME jail 이어도 dotfile → 403(민감 경로 게이트 유지)",
          r.json_responses and r.json_responses[0][0] == 403)
    r = _res("../../../../../../outside.png")
    check("721 F $HOME 밖 rel → 403", r.json_responses and r.json_responses[0][0] == 403)
finally:
    server._registered_project_dirs = _orig_dirs
    if _orig_home is None:
        _pop_home()
    else:
        _restore_home(_orig_home)

# --- Issue722: /open-local — 로컬 링크를 소속 프로젝트 VSCode 창에서 연다 ---
#   종전 `vscode://file<폴더>` 는 VSCode 가 항상 새 창을 띄웠다. 서버가 프로젝트 창을 먼저 보장(전면화)한 뒤
#   파일은 그 창에서 열고, 폴더는 그 창만 전면화한다. 응답 204 → 브라우저는 문서 페이지에 머문다.
O722 = os.path.realpath(os.path.join(TMP, "o722"))
HOME_O = os.path.join(O722, "home")
PRJ_O = os.path.join(HOME_O, "_git", "proj")
SUB_O = os.path.join(PRJ_O, "src", "sub")
os.makedirs(SUB_O)
FILE_O = os.path.join(PRJ_O, "src", "a.ts")
LOOSE_DIR = os.path.join(HOME_O, "loose")
os.makedirs(LOOSE_DIR)
LOOSE_FILE = os.path.join(LOOSE_DIR, "b.txt")
OUT_FILE = os.path.join(O722, "outside.txt")
for _p in (FILE_O, LOOSE_FILE, OUT_FILE):
    open(_p, "w").write("x\n")

def _vsuri(p):
    """기대 URI — POSIX 는 `vscode://file<abs>`, Windows 는 `vscode://file/C:/x/a.ts`(서버 함수를 재사용하지 않고 직접 적어 동어반복을 피한다)"""
    return "vscode://file" + (("/" + p.replace("\\", "/")) if os.name == "nt" else p)


_calls = []
_saved = {k: getattr(server, k) for k in ("_open_editor_then_uri", "_open_target", "_resolve_project_root", "_reveal_in_file_manager")}
_saved_editor_file = open_handlers.EDITOR_SETTING_FILE
server._open_editor_then_uri = lambda ws, ed, uri, delay=0.4: _calls.append(("ws+uri", ws, ed, uri))
server._open_target = lambda target, editor=None, what="": _calls.append(("open", target, editor))
server._resolve_project_root = lambda p: {"path": PRJ_O} if (p == PRJ_O or p.startswith(PRJ_O + os.sep)) else {}
# 기본 에디터 고정은 소유 모듈의 설정 경로 패치로 — 부재 파일 = vscode. `server._default_editor` 재바인딩은
# open_handlers 의 읽기(_editor_app_name)에 닿지 않는다(Issue727 · hub-patch-check 패치 지점 위반).
open_handlers.EDITOR_SETTING_FILE = os.path.join(O722, "absent-editor.yml")
server._reveal_in_file_manager = lambda p, delay=0.0, what="": _calls.append(("fm", p, delay > 0))
_orig_home2 = os.environ.get("HOME")
_set_home(HOME_O)


class _Hdr(dict):
    def get(self, k, d=None):
        return dict.get(self, k, d)


def _ol(path=None, line=None, ip="127.0.0.1", site=None, raw_q=None):
    _calls.clear()
    h = _FakeHandler()
    h.client_address = (ip, 0)
    h.headers = _Hdr({"Sec-Fetch-Site": site} if site else {})
    q = raw_q if raw_q is not None else ("path=" + quote(path, safe="") + (f"&line={line}" if line else ""))
    h._handle_open_local(urlparse("/open-local?" + q))
    return h


def _code(h):
    return h._status if h._status is not None else (h.json_responses[0][0] if h.json_responses else None)


try:
    r = _ol(FILE_O)
    check("722 프로젝트 안 파일 → 204 + 프로젝트 창 보장 후 vscode://file 로 그 창에서",
          _code(r) == 204 and _calls == [("ws+uri", PRJ_O, "vscode", _vsuri(FILE_O))])
    r = _ol(FILE_O, line=42)
    check("722 line=42 → vscode://file<abs>:42", _code(r) == 204 and _calls and _calls[0][3] == _vsuri(FILE_O) + ":42")
    r = _ol(SUB_O)
    check("722 프로젝트 안 폴더 → 프로젝트 창 전면화(루트로 정규화) 후 지연을 두고 Finder 로 그 폴더",
          _code(r) == 204 and _calls == [("open", PRJ_O, "vscode"), ("fm", SUB_O, True)])
    r = _ol(PRJ_O + "/")
    check("722 프로젝트 루트 폴더(끝 /) → 같은 창 + Finder", _code(r) == 204 and _calls == [("open", PRJ_O, "vscode"), ("fm", PRJ_O, True)])
    r = _ol(LOOSE_FILE)
    check("722 미등록 위치 파일 → 에디터로 직접(종전 동작)", _code(r) == 204 and _calls == [("open", LOOSE_FILE, "vscode")])
    r = _ol(LOOSE_DIR)
    check("722 미등록 위치 폴더 → Finder 만(에디터 새 창 안 띄움)", _code(r) == 204 and _calls == [("fm", LOOSE_DIR, False)])
    r = _ol(FILE_O, site="same-origin")
    check("722 Sec-Fetch-Site same-origin → 허용", _code(r) == 204)
    r = _ol(FILE_O, site="none")
    check("722 Sec-Fetch-Site none(주소창 직접) → 허용", _code(r) == 204)
    r = _ol(FILE_O, site="cross-site")
    check("722 Sec-Fetch-Site cross-site → 403, 실행 0(타 사이트가 링크로 찌르기 차단)", _code(r) == 403 and not _calls)
    r = _ol(FILE_O, ip="192.168.0.9")
    check("722 같은 머신 아닌 클라 → 403, 실행 0", _code(r) == 403 and not _calls)
    r = _ol(OUT_FILE)
    check("722 $HOME 밖 → 403, 실행 0", _code(r) == 403 and not _calls)
    r = _ol(os.path.join(HOME_O, "_git", "proj", "..", "..", "..", "outside.txt"))
    check("722 .. 로 $HOME 탈출 → 403", _code(r) == 403 and not _calls)
    r = _ol(os.path.join(PRJ_O, "nope.txt"))
    check("722 없는 경로 → 404, 실행 0", _code(r) == 404 and not _calls)
    r = _ol(raw_q="path=relative/x.txt")
    check("722 상대경로 → 400", _code(r) == 400 and not _calls)
    r = _ol(raw_q="")
    check("722 path 없음 → 400", _code(r) == 400 and not _calls)
    r = _ol(FILE_O, raw_q="path=" + quote(FILE_O, safe="") + "&line=4x")
    check("722 line 숫자 아님 → 줄 없이 연다", _code(r) == 204 and _calls and _calls[0][3] == _vsuri(FILE_O))
finally:
    for k, v in _saved.items():
        setattr(server, k, v)
    open_handlers.EDITOR_SETTING_FILE = _saved_editor_file
    if _orig_home2 is None:
        _pop_home()
    else:
        _restore_home(_orig_home2)

# --- Issue722: 파일 관리자 열기 명령 조립 — 번들 폴더(.app 등)는 실행되지 않게 reveal(-R) ---
import platform as _pf
_orig_sys = _pf.system
try:
    _pf.system = lambda: "Darwin"
    check("722 fm macOS 일반 폴더 → open <dir>", server._file_manager_cmd("/u/x/_rsc") == ["open", "/u/x/_rsc"])
    check("722 fm macOS .app 폴더 → open -R(실행 방지)", server._file_manager_cmd("/u/x/A.app") == ["open", "-R", "/u/x/A.app"])
    check("722 fm macOS .xcodeproj → open -R", server._file_manager_cmd("/u/x/P.xcodeproj") == ["open", "-R", "/u/x/P.xcodeproj"])
    _pf.system = lambda: "Linux"
    check("722 fm Linux → xdg-open <dir>", server._file_manager_cmd("/u/x/_rsc") == ["xdg-open", "/u/x/_rsc"])
finally:
    _pf.system = _orig_sys

print()
print(f"PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
