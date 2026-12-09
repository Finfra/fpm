#!/usr/bin/env python3
# test_live_links_issue736.py — Issue736 회귀 테스트
#
# 왜 — 2026-11-07 사용자가 prj6 oracle 세션 라이브 뷰(`/s/23867d2d/<sid>/live?token=…`)에서
#   세션 응답의 `[Request.md](Request.md)` 를 눌렀더니 `401 {"error": "invalid token"}` 이 떴다.
#   라이브 텍스트 블록은 `hubRenderMd(holder, text, '')` 로 기준 없이 렌더돼 상대 href 가 원형으로 남고,
#   브라우저가 그것을 `/s/{h}/{sid}/Request.md`(token 탈락)로 풀었다. 세션 라우트는 하위 경로를
#   가리기 전에 토큰부터 검사해 «토큰 오류» 로 위장했다.
#
# 검증 대상:
#   A. `localHref` 가 `opts.base`(디렉토리)로 상대 링크를 정규화 — docAbs 가 있으면 docAbs 우선,
#      둘 다 없으면 종전대로 원형 유지(추측 금지)
#   B. 라이브 셸 cfg 에 `base`(프로젝트 cwd)·`home` 이 실린다
#   C. 신고 진입점 — LIVE_JS 가 메일박스 text 블록을 실 RENDER_JS 로 렌더할 때 sanitize 에 들어가는
#      href 가 `/open-local?path=<cwd>/Request.md` 다(marked·DOMPurify 는 대역, node 실행)
#   D. `/s/{h}/{sid}/<모르는 하위 경로>` 는 토큰 유무 무관 404 · 알려진 `/data` 의 잘못된 토큰은 401 유지
#
# 실행: python3 plugins/fpm-core/services/hub/test_live_links_issue736.py
import json
import os
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlparse as _up

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import md_shell  # noqa: E402
import server  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}{(' — ' + str(detail)) if detail != '' else ''}")


TMP = tempfile.mkdtemp(prefix="___pm-issue736-")
CWD = "/Users/u/_git/___oracle"
HOME = "/Users/u"


def OL(abs_path, line=""):
    return "/open-local?path=" + quote(abs_path, safe="~()*!.'") + (f"&line={line}" if line else "")


def run_node(script, *args):
    p = os.path.join(TMP, f"h{abs(hash(script)) % 10**8}.js")
    with open(p, "w", encoding="utf-8") as f:
        f.write(script)
    out = subprocess.run(["node", p, *args], capture_output=True, text=True, timeout=30)
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except Exception:
        print(out.stdout[-800:], out.stderr[-800:])
        return {}


HAS_NODE = bool(shutil.which("node"))
render_js_path = os.path.join(TMP, "render.js")
live_js_path = os.path.join(TMP, "live.js")
with open(render_js_path, "w", encoding="utf-8") as f:
    f.write(md_shell.RENDER_JS)
with open(live_js_path, "w", encoding="utf-8") as f:
    f.write(md_shell.LIVE_JS)

# --- A. localHref opts.base ---------------------------------------------------------------
NODE_HREF = r"""
const fs = require('fs'), vm = require('vm');
const win = {};
const ctx = {window: win, console, document: {createElement: () => ({})},
             URL, encodeURIComponent, decodeURIComponent};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const H = win.hubLinks.href, base = process.argv[3], home = process.argv[4];
const o = {home: home, base: base};
console.log(JSON.stringify({
  req: H('Request.md', '', o),
  sub: H('_doc_work/htm/x.md', '', o),
  line: H('src/a.ts#L42', '', o),
  up: H('../___common/r.png', '', o),
  docWins: H('b.txt', '/Users/u/_git/other/doc/a.md', o),
  noBase: H('Request.md', '', {home: home}),
  abs: H('/hub', '', o),
  http: H('https://ex.com/a', '', o),
  tilde: H('~/x.md', '', o),
}));
"""
if HAS_NODE:
    r = run_node(NODE_HREF, render_js_path, CWD, HOME)
    check("A1 base 기준 상대 링크 → /open-local<cwd>/Request.md",
          r.get("req") == OL(CWD + "/Request.md"), r.get("req"))
    check("A2 하위 폴더 경로", r.get("sub") == OL(CWD + "/_doc_work/htm/x.md"), r.get("sub"))
    check("A3 #L42 → line=42", r.get("line") == OL(CWD + "/src/a.ts", "42"), r.get("line"))
    check("A4 ../ 정규화", r.get("up") == OL("/Users/u/_git/___common/r.png"), r.get("up"))
    check("A5 docAbs 가 있으면 docAbs 기준이 이긴다",
          r.get("docWins") == OL("/Users/u/_git/other/doc/b.txt"), r.get("docWins"))
    check("A6 base 도 없으면 원형 유지(추측 금지 — 종전 계약)", r.get("noBase") == "Request.md", r.get("noBase"))
    check("A7 루트(/)·http 는 원형 유지", r.get("abs") == "/hub" and r.get("http") == "https://ex.com/a",
          (r.get("abs"), r.get("http")))
    check("A8 ~/ 는 home 확장(종전)", r.get("tilde") == OL(HOME + "/x.md"), r.get("tilde"))
else:
    print("  skip A (node 없음)")

# --- B. 라이브 셸 cfg ------------------------------------------------------------------------
def live_cfg_of(body):
    try:
        s = body.decode("utf-8")
        i = s.index('id="live-cfg">') + len('id="live-cfg">')
        return json.loads(s[i:s.index("</script>", i)])
    except Exception as e:
        print("  cfg 파싱 실패:", e)
        return {}


cfg = live_cfg_of(md_shell.render_live_shell("t", CWD, "oracle", "sid736", "h736", "tok736",
                                             md_shell.make_nonce(), home=HOME))
check("B1 라이브 cfg.base = 프로젝트 cwd", cfg.get("base") == CWD, cfg.get("base"))
check("B2 라이브 cfg.home = 주입된 홈", cfg.get("home") == HOME, cfg.get("home"))

# --- C. 신고 진입점 — 메일박스 text 블록 → 실 RENDER_JS → sanitize 입력 href -----------------------
NODE_LIVE = r"""
const fs = require('fs');
const renderJs = fs.readFileSync(process.argv[2], 'utf8');
const liveJs = fs.readFileSync(process.argv[3], 'utf8');
const cfg = JSON.parse(process.argv[4]);
function el() { return {className: '', textContent: '', innerHTML: '', children: [], style: {},
  classList: {add(){}, remove(){}, toggle(){}},
  appendChild(c) { this.children.push(c); return c; }, insertBefore(c) { this.children.unshift(c); return c; },
  addEventListener() {}, querySelectorAll() { return []; }, setAttribute() {}, getAttribute() { return ''; } }; }
const nodes = {'live-cfg': Object.assign(el(), {textContent: JSON.stringify(cfg)}), 'live-root': el(),
               'live-dot': el(), 'live-text': el(), 'form-slot': el()};
global.document = {getElementById: id => nodes[id] || el(), createElement: el, addEventListener() {},
                   hidden: false, getElementsByTagName: () => [], documentElement: {scrollTop: 0, scrollHeight: 0, clientHeight: 0}};
const sanitized = [];
global.window = {addEventListener() {}, performance: null, scrollTo() {},
  marked: {parse(md, opt) {
    const tok = {type: 'link', href: 'Request.md', tokens: []};
    if (opt && typeof opt.walkTokens === 'function') opt.walkTokens(tok);
    return '<a href="' + tok.href + '">Request.md</a>';
  }},
  DOMPurify: {sanitize(raw) { sanitized.push(raw); return raw; }}};
global.navigator = {sendBeacon() {}};
let served = false;
global.fetch = (url) => {
  if (url.startsWith('/mail') && !served) {
    served = true;
    return Promise.resolve({ok: true, status: 200, json: () => Promise.resolve({epoch: 'e', max_seq: 2, min_seq: 1,
      blocks: [{seq: 1, kind: 'turn', text: 'q', ts: ''},
               {seq: 2, kind: 'text', text: '[Request.md](Request.md)', ts: ''}]})});
  }
  return new Promise(() => {});
};
global.setTimeout = (fn) => { Promise.resolve().then(fn); return 1; };
global.clearTimeout = () => {};
eval(renderJs);
eval(liveJs);
let n = 0;
(function wait() {
  if (sanitized.length || n++ > 300) return console.log(JSON.stringify({sanitized}));
  setImmediate(wait);
})();
"""
if HAS_NODE:
    live_cfg = {"mail": "/mail?token=t", "docRaw": "/raw?path=", "bye": "/bye", "degradeReport": "/deg",
                "display": "live", "degrade": {"nodes": 1e9, "renderMs": 1e9, "heapPct": 100},
                "base": cfg.get("base", ""), "home": cfg.get("home", "")}
    r = run_node(NODE_LIVE, render_js_path, live_js_path, json.dumps(live_cfg))
    got = (r.get("sanitized") or [""])[0]
    want = 'href="' + OL(CWD + "/Request.md") + '"'
    check("C1 라이브 text 블록의 [Request.md](Request.md) → /open-local<cwd>/Request.md (sanitize 전 변환)",
          want in got, got)
    check("C2 브라우저가 /s/{h}/{sid}/ 기준으로 풀 상대 href 가 남지 않음", 'href="Request.md"' not in got, got)
else:
    print("  skip C (node 없음)")


# --- D. 세션 라우트 하위 경로 ------------------------------------------------------------------
class _FakeHandler(server.Handler):
    def __init__(self):
        self.client_address = ("127.0.0.1", 0)
        self.responses = []
        self.status = None

        self.body = b""
        outer = self

        class _W:
            def write(self_inner, b):
                outer.body += b
        self.wfile = _W()

    def _send_json(self, status, body):
        self.responses.append((status, body))

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, *a, **k):
        pass

    def end_headers(self):
        pass


server.SESSIONS_FILE = os.path.join(TMP, "sessions.json")
D_CWD = os.path.join(TMP, "oracle")
os.makedirs(D_CWD, exist_ok=True)
H = server.cwd_hash(D_CWD)
TOKEN = "tok736"
SID = "236d41d7-1dd0-4cc6-b1b5-998edcbc83d0"
server.projects.clear()
server.projects[H] = {"cwd": D_CWD, "token": TOKEN, "name": "oracle"}


def _get(path):
    fh = _FakeHandler()
    fh._handle_session_get(_up(path))
    return fh


fh = _get(f"/s/{H}/{SID}/Request.md")
check("D1 모르는 하위 경로(토큰 없음) → 404 (invalid token 위장 금지)",
      fh.responses and fh.responses[0][0] == 404, fh.responses)
fh = _get(f"/s/{H}/{SID}/Request.md?token={TOKEN}")
check("D2 모르는 하위 경로(토큰 있음) → 404 (세션 SPA 셸을 내지 않음)",
      fh.responses and fh.responses[0][0] == 404 and fh.status is None, (fh.responses, fh.status))
fh = _get(f"/s/{H}/{SID}/data?token=wrong")
check("D3 알려진 /data 의 잘못된 토큰은 401 유지", fh.responses and fh.responses[0][0] == 401, fh.responses)
fh = _get(f"/s/{H}/{SID}?token={TOKEN}")
check("D4 하위 경로 없음(SPA 셸)은 종전대로 200", fh.status == 200 and not fh.responses, (fh.status, fh.responses))
fh = _get(f"/s/{H}/{SID}/live?token={TOKEN}")
lc = live_cfg_of(fh.body)
check("D5 서버 /live 가 cfg 에 base=프로젝트 cwd·home=서버 홈을 싣는다",
      fh.status == 200 and lc.get("base") == D_CWD and lc.get("home") == os.path.expanduser("~"),
      (fh.status, lc.get("base"), lc.get("home")))

shutil.rmtree(TMP, ignore_errors=True)
print(f"\nPASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
