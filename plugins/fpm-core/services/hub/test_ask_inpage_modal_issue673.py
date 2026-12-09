#!/usr/bin/env python3
# test_ask_inpage_modal_issue673.py — Issue673 대시보드 인페이지 질문 모달(서버측) 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). TDD red 먼저 — ASK_INPAGE_JS(hub_page_dash)·ask 의 dash_* 가 없으면 import 단계에서 실패한다.
# 계약: ask_inpage_modal off(기본) 면 종전과 **바이트 동일**(응답에 delivered 없음·SSE 0·신규 라우트 404·/hub 에 JS 주입 없음).
#       on 이면 /ask-register 직후 ask-open 을 대시보드 SSE 구독자에게 송출하고 delivered 는 «보이는 대시보드가 받았다» 일 때만 true.
#
# 실행: python3 services/hub/test_ask_inpage_modal_issue673.py   (FPM_TMP_ROOT 격리 자동)
"""ask.py Issue673 블록 — 설정 게이트·구독/가시성·ask-open/closed·delivered·/ask-form 페이지."""
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import types
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("FPM_TMP_ROOT", tempfile.mkdtemp(prefix="ask673-root-"))
import hub_page_dash  # noqa: E402
import ask  # noqa: E402
import settings  # noqa: E402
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


class _Fake(server.Handler):
    """_send_json·send_response·send_header·end_headers·wfile 만 가로채는 페이크(실제 소켓 없음)."""

    def __init__(self, body=None, ip="127.0.0.1", raw=None):
        self.client_address = (ip, 0)
        self.json_responses = []
        payload = raw if raw is not None else (b"" if body is None else json.dumps(body).encode("utf-8"))
        self.rfile = io.BytesIO(payload)
        self.headers = {"Content-Length": str(len(payload))}
        self.status = None
        self.sent_headers = []
        self.wfile = io.BytesIO()

    def _send_json(self, status, body):
        self.json_responses.append((status, body))

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, k, v):
        self.sent_headers.append((k, v))

    def end_headers(self):
        pass

    def _acao(self):
        return "*"


class _Sub:
    """SSE 구독자 wfile 대역 — 쓰인 바이트를 모은다. dead=True 면 쓰기가 실패한다."""

    def __init__(self, dead=False):
        self.buf = b""
        self.dead = dead

    def write(self, b):
        if self.dead:
            raise BrokenPipeError("dead")
        self.buf += b

    def flush(self):
        pass

    def events(self):
        out = []
        for blk in self.buf.decode("utf-8").split("\n\n"):
            m = re.match(r"event: (\S+)\ndata: (.*)$", blk, re.S)
            if m:
                out.append((m.group(1), json.loads(m.group(2))))
        return out


SETTING = {"ask_inpage_modal": False}
server._load_hub_setting = lambda: dict(SETTING)       # 호출 시점 훅 — ask.hooks.load_setting 이 이 이름을 읽는다

TMP = tempfile.mkdtemp(prefix="ask673-")
ask.ASK_PENDING = os.path.join(TMP, "ask-pending.json")
server.INBOX_ROOT = os.path.join(TMP, "inbox")
server.HTM_REGISTRY = os.path.join(TMP, "htm-registry.json")
server.save_registry(ask.ASK_PENDING, [])
server.save_registry(server.HTM_REGISTRY, [])
PROJ = os.path.join(TMP, "proj")
os.makedirs(os.path.join(PROJ, "_doc_work", "htm"))
DOC = os.path.join(PROJ, "_doc_work", "htm", "hub_htm_1756700001_a_ctx.md")
DOC2 = os.path.join(PROJ, "_doc_work", "htm", "hub_htm_1756700002_a_ctx.md")
for d in (DOC, DOC2):
    open(d, "w").write("# 맥락\n")
FORM = '<form id="qa-form"><input name="a"></form><script>1;</script>'
server.projects[server.cwd_hash(PROJ)] = {"cwd": PROJ, "token": "tok1", "name": "proj"}


def register(doc=DOC, sid="s1", title="T"):
    h = _Fake({"doc_path": doc, "cwd": PROJ, "sid": sid, "title": title, "form_html": FORM})
    ask.handle_ask_register(h, urlparse("/ask-register"))
    return h.json_responses[0]


def reset_subs():
    with ask.sse_lock:
        for k in [k for k in ask.sse_subscribers if k[0] == ask.DASH_ASK_HASH]:
            ask.sse_subscribers.pop(k, None)
    with ask._dash_vis_lock:
        ask._dash_vis.clear()


# ── 0. 설정·템플릿 배선 ─────────────────────────────────────────────────
check("HUB_SETTING_DEFAULTS.ask_inpage_modal 기본 False", settings.HUB_SETTING_DEFAULTS.get("ask_inpage_modal", None) is False)
sch = [s for s in settings.HUB_SETTING_SCHEMA if s["key"] == "ask_inpage_modal"]
check("스키마: toggle 위젯 1건", len(sch) == 1 and sch[0]["widget"] == "toggle")
check("HUB_HTML 에 {ASK_INPAGE} 토큰 정확히 1회", hub_page_dash.HUB_HTML.count("{ASK_INPAGE}") == 1)
check("토큰은 setInterval(reload, 5000); 바로 뒤", "setInterval(reload, 5000);{ASK_INPAGE}\n</script>" in hub_page_dash.HUB_HTML)
js = hub_page_dash.ASK_INPAGE_JS
check("ASK_INPAGE_JS 에 {T: / {I18N_ 치환 패턴 없음", "{T:" not in js and "{I18N_" not in js)
check("ASK_INPAGE_JS 는 innerHTML 을 쓰지 않음(<script> 폼은 iframe)", "innerHTML" not in js)
check("ASK_INPAGE_JS 는 /ask-dash-events·/ask-dash-visible 사용", "/ask-dash-events" in js and "/ask-dash-visible" in js)
for label, base in (("plugins/fpm-core/data/locales", os.path.join(HERE, "..", "..", "data", "locales")),
                    ("data/locales", os.path.join(HERE, "..", "..", "..", "..", "data", "locales"))):
    for lg in ("ko", "en"):
        p = os.path.normpath(os.path.join(base, lg + ".json"))
        check(f"{label}/{lg}.json 존재", os.path.isfile(p))
        if os.path.isfile(p):
            d = json.load(open(p, encoding="utf-8"))
            check(f"{label}/{lg}.json: ask.inpage.* 6키 + settings.field.ask_inpage_modal",
                  all(k in d for k in ("ask.inpage.title", "ask.inpage.close", "ask.inpage.sent", "ask.inpage.reopen",
                                       "ask.inpage.goSession", "ask.inpage.goSessionTip",   # Issue782 세션 열기 버튼
                                       "settings.field.ask_inpage_modal")))

# ── 1. off(기본): 종전과 동일 ───────────────────────────────────────────
reset_subs()
sub = _Sub()
ask.dash_attach("c1", sub, True)
st, rb = register()
check("off: 응답 키는 id/url 뿐(delivered 없음)", st == 200 and set(rb) == {"id", "url"})
check("off: SSE 송출 0", sub.buf == b"")
h = _Fake()
ask.handle_dash_events(h, urlparse("/ask-dash-events?cid=c9"))
check("off: /ask-dash-events 404", h.json_responses and h.json_responses[0][0] == 404)
h = _Fake({"cid": "c1", "visible": False})
ask.handle_dash_visible(h, urlparse("/ask-dash-visible"))
check("off: /ask-dash-visible 404", h.json_responses[0][0] == 404)
h = _Fake()
ask.handle_ask_form(h, urlparse("/ask-form?id=" + rb["id"]))
check("off: /ask-form 404", h.json_responses[0][0] == 404)
check("off: 신규 3라우트 404 본문은 미등록 라우트와 동일({error: not found})", h.json_responses[0][1] == {"error": "not found"})
h = _Fake([{"question": "q", "answers": ["a"]}])
ask.handle_answer(h, urlparse("/answer?cwd=" + PROJ + "&token=tok1&sid=s1"))
check("off: /answer 시 ask-closed 송출 0", h.json_responses[0][0] == 200 and sub.buf == b"")

# ── 2. on + 보이는 대시보드 ─────────────────────────────────────────────
SETTING["ask_inpage_modal"] = True
reset_subs()
v = _Sub()
ask.dash_attach("cv", v, True)
st, rb = register(title="질문 제목")
AID = rb["id"]
check("on+visible: delivered true", st == 200 and rb.get("delivered") is True and rb["id"] and rb["url"])
ev = v.events()
check("on+visible: ask-open 1건(id/title/url)", len(ev) == 1 and ev[0][0] == "ask-open"
      and ev[0][1] == {"id": AID, "title": "질문 제목", "project": "proj", "emoji": "",
                       "sid": "", "cwd": "", "session": "", "url": "/ask-form?id=" + AID})   # Issue782 세션 키 — 세션 없는 sid 는 빈 값
check("on+visible: ask-open 에 프로젝트명(cwd 기준 — 카드 헤더와 같은 판정)", ev[0][1].get("project") == "proj")
_pm = ask.hooks.project_meta
ask.hooks.project_meta = lambda cwd: {"name": "pm", "emoji": "🎯"}
reset_subs(); _pv = _Sub(); ask.dash_attach("cp", _pv, True); register(sid="sp")
_pe = _pv.events()
check("등록 프로젝트: project/emoji 송출", _pe and _pe[0][1].get("project") == "pm" and _pe[0][1].get("emoji") == "🎯")
ask.hooks.project_meta = lambda cwd: (_ for _ in ()).throw(RuntimeError("boom"))
reset_subs(); _pv = _Sub(); ask.dash_attach("cp", _pv, True); st_, rb_ = register(sid="sq")
check("project_meta 실패해도 송출·delivered 유지(표기만 빈 값)", rb_.get("delivered") is True and _pv.events()[0][1].get("project") == "")
ask.hooks.project_meta = _pm
reset_subs(); v = _Sub(); ask.dash_attach("cv", v, True); st, rb = register(sid="s1b", title="질문 제목")

# ── 3. on + 숨은 대시보드 / 구독 없음 / 죽은 구독 ───────────────────────
reset_subs()
hid = _Sub()
ask.dash_attach("ch", hid, False)
st, rb = register(sid="s2")
check("on+hidden: delivered false", rb.get("delivered") is False)
check("on+hidden: 그래도 ask-open 은 송출(제목 깜빡임용)", [e[0] for e in hid.events()] == ["ask-open"])
reset_subs()
st, rb = register(sid="s3")
check("on+구독 없음: delivered false", rb.get("delivered") is False)
reset_subs()
dead = _Sub(dead=True)
ask.dash_attach("cd", dead, True)
st, rb = register(sid="s4")
check("on+죽은 구독자(쓰기 실패): delivered false + 구독 정리", rb.get("delivered") is False
      and not ask.sse_subscribers.get((ask.DASH_ASK_HASH, "cd")))

# ── 4. 다중 구독자 ──────────────────────────────────────────────────────
reset_subs()
a, b, c = _Sub(), _Sub(), _Sub()
ask.dash_attach("ca", a, True)
ask.dash_attach("cb", b, False)
ask.dash_attach("cc", c, True)
st, rb = register(sid="s5")
check("다중: 숨은 것 + 보이는 것 섞여도 delivered true", rb.get("delivered") is True)
check("다중: 3개 구독자 모두 ask-open 수신", all([e[0] for e in s.events()] == ["ask-open"] for s in (a, b, c)))
check("가시성 카운트 = 2", ask.dash_visible_count() == 2)

# ── 5. 가시성 보고(POST /ask-dash-visible) ──────────────────────────────
h = _Fake({"cid": "ca", "visible": False})
ask.handle_dash_visible(h, urlparse("/ask-dash-visible"))
st, rb = h.json_responses[0]
check("visible 보고: 200 + connected", st == 200 and rb["ok"] is True and rb["connected"] is True and rb["visible"] is False)
check("visible 보고 반영(카운트 1)", ask.dash_visible_count() == 1)
h = _Fake({"cid": "zz", "visible": True})
ask.handle_dash_visible(h, urlparse("/ask-dash-visible"))
check("미연결 cid 보고: connected false, 카운트 불변", h.json_responses[0][1]["connected"] is False and ask.dash_visible_count() == 1)
h = _Fake({"cid": "bad cid!", "visible": True})
ask.handle_dash_visible(h, urlparse("/ask-dash-visible"))
check("cid 형식 위반 → 400", h.json_responses[0][0] == 400)
h = _Fake({"cid": "ca", "visible": True}, ip="203.0.113.9")
ask.handle_dash_visible(h, urlparse("/ask-dash-visible"))
check("비-loopback → 403", h.json_responses[0][0] == 403)
h = _Fake(raw=b"not json")
ask.handle_dash_visible(h, urlparse("/ask-dash-visible"))
check("깨진 JSON → 400", h.json_responses[0][0] == 400)

# ── 6. 응답 → ask-closed / 대체 → ask-closed ────────────────────────────
reset_subs()
a, b = _Sub(), _Sub()
ask.dash_attach("c1", a, True)
ask.dash_attach("c2", b, True)
st, rb = register(doc=DOC, sid="s6")
first = rb["id"]
st, rb = register(doc=DOC, sid="s6", title="대체")
second = rb["id"]
evs = [e for e in a.events() if e[0] == "ask-closed"]
check("같은 doc+sid 재등록: 앞선 질문 ask-closed", [e[1]["id"] for e in evs] == [first])
check("재등록: 새 질문 ask-open", [e[1]["id"] for e in a.events() if e[0] == "ask-open"] == [first, second])
a.buf = b""
b.buf = b""
h = _Fake([{"question": "q", "answers": ["a"]}])
ask.handle_answer(h, urlparse("/answer?cwd=" + PROJ + "&token=tok1&sid=s6"))
check("on: /answer → 모든 구독자에게 ask-closed(소멸한 id)", h.json_responses[0][0] == 200
      and [e for e in a.events()] == [("ask-closed", {"id": second})] and [e for e in b.events()] == [("ask-closed", {"id": second})])

# ── 7. /ask-form 페이지 ─────────────────────────────────────────────────
reset_subs()
st, rb = register(doc=DOC2, sid="s7", title="폼 제목")
h = _Fake()
ask.handle_ask_form(h, urlparse("/ask-form?id=" + rb["id"]))
page = h.wfile.getvalue().decode("utf-8")
check("/ask-form 200 text/html", h.status == 200 and ("Content-Type", "text/html; charset=utf-8") in h.sent_headers)
check("/ask-form: 폼 조각 포함", 'id="qa-form"' in page)
check("/ask-form: /answer 성공을 부모에 postMessage(fpmAskAnswered)", "fpmAskAnswered" in page and "parent.postMessage" in page)
check("/ask-form: 정적 상자 CSS(우하단 고정 해제)", "position:static" in page)
check("/ask-form: 제목 escape 반영", "<title>폼 제목</title>" in page)


# Issue731: 정적화 덮어쓰기(head)가 뒤에 오는 폼 조각의 ASK_MODAL_CSS 와 특이도가 같으면 순서에 져서
#   max-height(78vh)·overflow:hidden·.fpm-ask-body overflow:auto 가 살아남는다 → iframe 안에 상자가 또 그려지고
#   내부 스크롤로 질문 상단이 잘린다. 덮어쓰기 선언은 «!important» 이거나 «더 높은 특이도» 여야 한다.
def _spec(sel):
    sel = re.sub(r"\[[^\]]*\]", " [a] ", sel)
    ids = sel.count("#")
    cls = len(re.findall(r"\.[\w-]+", sel)) + sel.count("[a]")
    typ = len(re.findall(r"(?:^|[\s>+~])([a-zA-Z][\w-]*)", sel))
    return (ids, cls, typ)


def _rules(css):
    css = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
    out = []
    for sels, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        decls = {}
        for d in body.split(";"):
            if ":" in d:
                k, v = d.split(":", 1)
                decls[k.strip()] = v.strip()
        for s in sels.split(","):
            out.append((s.strip(), decls))
    return out


import hub_page_shell  # noqa: E402
_base = _rules(hub_page_shell.ASK_MODAL_CSS)
_ovr = _rules(ask._ASK_FORM_PAGE_CSS)
_lost = []
for osel, odecl in _ovr:
    for bsel, bdecl in _base:
        if bsel.replace("[hidden]", "") != osel.replace("html body ", "").replace("[hidden]", ""):
            continue
        for k, v in odecl.items():
            if k in bdecl and "!important" not in v and _spec(osel) <= _spec(bsel):
                _lost.append(f"{osel} {{{k}}}")
check("Issue731 /ask-form: 정적화 덮어쓰기가 폼 조각 CSS 에 지지 않음 " + (",".join(_lost) or ""), not _lost and len(_ovr) >= 3)
for q, want, label in (("id=zzzz", 400, "형식 위반"), ("id=" + "0" * 16, 404, "없는 id"), ("", 400, "id 없음")):
    h = _Fake()
    ask.handle_ask_form(h, urlparse("/ask-form?" + q))
    check(f"/ask-form {label} → {want}", h.json_responses[0][0] == want)

# ── 8. /ask-dash-events ─────────────────────────────────────────────────
h = _Fake()
ask.handle_dash_events(h, urlparse("/ask-dash-events"))
check("events: cid 없음 → 400", h.json_responses[0][0] == 400)


class _OneShot:
    """첫 쓰기(: connected)는 통과, keepalive 쓰기에서 끊긴다 — 핸들러 루프를 즉시 끝낸다."""

    def __init__(self):
        self.n = 0
        self.buf = b""

    def write(self, b):
        self.n += 1
        if self.n >= 2:
            raise BrokenPipeError("closed")
        self.buf += b

    def flush(self):
        pass


reset_subs()
seen = {}
_orig_attach = ask.dash_attach


def _spy_attach(cid, w, vis):
    _orig_attach(cid, w, vis)
    seen["subs"] = list(ask.sse_subscribers.get((ask.DASH_ASK_HASH, cid), []))
    seen["vis"] = ask.dash_visible_count()


ask.dash_attach = _spy_attach
_orig_time = ask.time
ask.time = types.SimpleNamespace(sleep=lambda s: None, time=time.time)
h = _Fake()
h.wfile = _OneShot()
try:
    ask.handle_dash_events(h, urlparse("/ask-dash-events?cid=cx&visible=1"))
finally:
    ask.dash_attach = _orig_attach
    ask.time = _orig_time
check("events: text/event-stream 200 + connected", h.status == 200
      and ("Content-Type", "text/event-stream; charset=utf-8") in h.sent_headers and h.wfile.buf == b": connected\n\n")
check("events: 연결 중 구독자 1 + 가시성 1", len(seen.get("subs", [])) == 1 and seen.get("vis") == 1)
check("events: 끊김 → 구독·가시성 해제", not ask.sse_subscribers.get((ask.DASH_ASK_HASH, "cx")) and ask.dash_visible_count() == 0)

# ── 9. /hub 렌더 — off 는 JS 주입 없음, on 은 주입 ──────────────────────
class _HubFake(_Fake):
    def __init__(self):
        super().__init__()
        self.headers = {"Accept-Encoding": ""}


def render_hub():
    h = _HubFake()
    h._handle_hub(urlparse("/hub?_shell=1"))
    return h.wfile.getvalue().decode("utf-8")


SETTING["ask_inpage_modal"] = False
off_html = render_hub()
SETTING["ask_inpage_modal"] = True
on_html = render_hub()
check("/hub off: JS 미주입, 토큰 잔존 없음", "__fpmAskInpage" not in off_html and "{ASK_INPAGE}" not in off_html and len(off_html) > 1000)
check("/hub on: JS 주입", "__fpmAskInpage" in on_html and "{ASK_INPAGE}" not in on_html)
check("/hub off 본문 = on 본문에서 주입분만 뺀 것", on_html.replace(hub_page_dash.ASK_INPAGE_JS, "") == off_html)

print()
print(f"PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
