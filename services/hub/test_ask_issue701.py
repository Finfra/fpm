#!/usr/bin/env python3
# test_ask_issue701.py — Issue701 U7 ask 군집(ask.py) 추출 보존 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 동작 불변 추출이 지켜야 할 계약을 이동 «전에» 못 박는다 —
#   모듈 부재라 처음엔 red(import 실패), 추출 뒤 green. 기존 test_ask_pending_issue452.py 는 server.X 패치 지점
#   (ASK_PENDING)만 ask 로 옮겨 그대로 통과해야 한다(패치 대상 이전 A).
#
# 실행: python3 services/hub/test_ask_issue701.py
"""ask.py — ask-pending 저장소·`/ask-register`·`/answer`·`/s/*/answer`·미응답 폼 판정 단위 테스트."""
import ast
import io
import json
import os
import sys
import tempfile
import time
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("FPM_TMP_ROOT", tempfile.mkdtemp(prefix="ask701-root-"))
import ask  # noqa: E402   # 추출 전에는 여기서 ModuleNotFoundError — 이것이 red
import hub_core  # noqa: E402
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
    """test_ask_pending_issue452.py 와 동형 페이크 — _send_json 만 가로챈다(실제 소켓 없음)."""

    def __init__(self, body=None, ip="127.0.0.1", raw=None):
        self.client_address = (ip, 0)
        self.json_responses = []
        payload = raw if raw is not None else (b"" if body is None else json.dumps(body).encode("utf-8"))
        self.rfile = io.BytesIO(payload)
        self.headers = {"Content-Length": str(len(payload))}

    def _send_json(self, status, body):
        self.json_responses.append((status, body))


TMP = tempfile.mkdtemp(prefix="ask701-")
PROJ = os.path.join(TMP, "proj")
os.makedirs(os.path.join(PROJ, "_doc_work", "htm"))
DOC = os.path.join(PROJ, "_doc_work", "htm", "hub_htm_1756700001_a_ctx.md")
open(DOC, "w").write("# 맥락\n")

# ── 1. 모듈 소유·재노출 ──────────────────────────────────────────────────
for nm in ("ASK_PENDING", "ASK_PENDING_TTL", "ASK_PENDING_MAX", "ASK_FORM_HTML_MAX",
           "_ask_pending_gc", "_ask_pending_find", "_ask_pending_drop",
           "pending_ask_form", "handle_ask_register", "handle_answer", "handle_session_answer", "hooks"):
    check(f"ask.{nm} 존재", hasattr(ask, nm))
for nm in ("_ask_pending_gc", "_ask_pending_find", "_ask_pending_drop"):
    check(f"server.{nm} 는 ask 와 같은 객체(재노출)", getattr(server, nm, None) is getattr(ask, nm, 0))
check("server.ASK_PENDING 읽기 호환(__getattr__)", server.ASK_PENDING == ask.ASK_PENDING)
check("server.ASK_FORM_HTML_MAX 읽기 호환", server.ASK_FORM_HTML_MAX == ask.ASK_FORM_HTML_MAX == 512 * 1024)
check("레지스트리 프리미티브는 hub_core 소유·server 가 같은 객체로 재노출",
      server.registry_lock is hub_core.registry_lock
      and server.load_registry is hub_core.load_registry
      and server.save_registry is hub_core.save_registry)
# Issue714: 이 테스트는 FPM_TMP_ROOT 격리로 돈다 — 상태 폴더는 hub_core.hub_data_dir() 단일 판정(격리면 임시 루트 아래).
#   운영(<repo>/data/hub) 경로 보존은 test_hub_data_isolation_issue714.py 가 FPM_TMP_ROOT 없는 하위 프로세스로 본다
check("ASK_PENDING 은 server.DATA_HUB_DIR/ask-pending.json (같은 폴더 판정)",
      ask.ASK_PENDING == os.path.join(server.DATA_HUB_DIR, "ask-pending.json"))

# 방향 규칙: ask 는 server 를 import 하지 않는다
src = open(os.path.join(HERE, "ask.py"), encoding="utf-8").read() if os.path.exists(os.path.join(HERE, "ask.py")) else ""
imported = set()
for n in ast.walk(ast.parse(src or "x=1")):
    if isinstance(n, ast.Import):
        imported |= {a.name.split(".")[0] for a in n.names}
    elif isinstance(n, ast.ImportFrom) and n.module:
        imported.add(n.module.split(".")[0])
check("ask.py 는 server 를 import 하지 않음(방향 규칙)", "server" not in imported)
check("ask.py 에 self. 잔존 0", "self." not in src)

# Handler 메서드는 얇은 위임만 — 라우트 인벤토리(호출 이름) 불변
for meth, tgt in (("_handle_ask_register", "ask.handle_ask_register"),
                  ("_handle_answer", "ask.handle_answer"),
                  ("_handle_session_answer", "ask.handle_session_answer"),
                  ("_pending_ask_form", "ask.pending_ask_form")):
    fn = getattr(server.Handler, meth, None)
    body = ast.get_source_segment(open(os.path.join(HERE, "server.py"), encoding="utf-8").read(),
                                  next(n for c in ast.parse(open(os.path.join(HERE, "server.py"), encoding="utf-8").read()).body
                                       if isinstance(c, ast.ClassDef) and c.name == "Handler"
                                       for n in c.body if isinstance(n, ast.FunctionDef) and n.name == meth))
    check(f"Handler.{meth} 는 {tgt} 로 위임", fn is not None and tgt in body and body.count("\n") <= 3)

# ── 2. 저장소 (A: 패치 지점은 ask.ASK_PENDING) ───────────────────────────
ask.ASK_PENDING = os.path.join(TMP, "ask-pending.json")
server.save_registry(ask.ASK_PENDING, [])
now = time.time()
aged = [{"id": "old", "created": now - ask.ASK_PENDING_TTL - 10}, {"id": "new", "created": now}, "x", {"created": now}]
check("gc: TTL 초과·파손 제거", [e["id"] for e in ask._ask_pending_gc(aged)] == ["new"])
many = [{"id": f"i{i}", "created": now + i} for i in range(ask.ASK_PENDING_MAX + 3)]
check("gc: 상한 절삭(오래된 것부터)", len(ask._ask_pending_gc(many)) == ask.ASK_PENDING_MAX
      and ask._ask_pending_gc(many)[0]["id"] == "i3")

# ── 3. /ask-register 본체(모듈 함수) — 훅으로 server 이름을 호출 시점에 읽는다 ──
FORM = '<form id="qa-form"></form><script>1;</script>'
h = _Fake({"doc_path": DOC, "cwd": PROJ, "sid": "s1", "title": "T", "form_html": FORM})
ask.handle_ask_register(h, urlparse("/ask-register"))
st, rb = h.json_responses[0]
check("handle_ask_register 200 + id/url", st == 200 and rb.get("id") and rb["url"].startswith("/md-doc?path=")
      and rb["url"].endswith("&ask=" + rb["id"]))
AID = rb["id"]
check("저장소에 1건 기록", [e["id"] for e in server.load_registry(ask.ASK_PENDING)] == [AID])

h = _Fake({"doc_path": DOC, "cwd": PROJ, "sid": "s1", "title": "T2", "form_html": FORM})
ask.handle_ask_register(h, urlparse("/ask-register"))
check("같은 doc+sid 재등록은 대체", len(server.load_registry(ask.ASK_PENDING)) == 1)

for label, body, want in (("form_html 없음", {"doc_path": DOC, "form_html": ""}, 400),
                          ("doc_path 없음", {"doc_path": "", "form_html": FORM}, 400),
                          ("크기 초과", {"doc_path": DOC, "form_html": "x" * (ask.ASK_FORM_HTML_MAX + 1)}, 400),
                          ("sid 위반", {"doc_path": DOC, "form_html": FORM, "sid": "a b"}, 400)):
    h = _Fake(body)
    ask.handle_ask_register(h, urlparse("/ask-register"))
    check(f"handle_ask_register {label} → {want}", h.json_responses[0][0] == want)
h = _Fake(raw=b"not json")
ask.handle_ask_register(h, urlparse("/ask-register"))
check("깨진 JSON → 400", h.json_responses[0][0] == 400)
h = _Fake({"doc_path": DOC, "form_html": FORM}, ip="203.0.113.9")
ask.handle_ask_register(h, urlparse("/ask-register"))
check("비-localhost → 403 (server._ip_allowed 훅)", h.json_responses[0][0] == 403)

# 훅은 호출 시점에 server 의 현재 이름을 읽는다 — 테스트 패치가 그대로 유효(B)
_orig = server._ip_allowed
server._ip_allowed = lambda ip: True
try:
    h = _Fake({"doc_path": DOC, "form_html": FORM}, ip="203.0.113.9")
    ask.handle_ask_register(h, urlparse("/ask-register"))
    check("server._ip_allowed 패치가 ask 에 닿음(호출 시점 훅)", h.json_responses[0][0] == 200)
finally:
    server._ip_allowed = _orig

# ── 4. /answer 본체 — server.INBOX_ROOT·HTM_REGISTRY 패치가 닿는다 ─────────
server.INBOX_ROOT = os.path.join(TMP, "inbox")
server.HTM_REGISTRY = os.path.join(TMP, "htm-registry.json")
server.save_registry(server.HTM_REGISTRY, [])
server.projects[server.cwd_hash(PROJ)] = {"cwd": PROJ, "token": "tok1", "name": "proj"}
q = "/answer?cwd=" + PROJ + "&token=tok1&sid=s1"
h = _Fake([{"question": "q", "answers": ["a"]}])
ask.handle_answer(h, urlparse(q))
st, rb = h.json_responses[0]
check("handle_answer 200 + inbox 저장(server.INBOX_ROOT)", st == 200 and rb["path"].startswith(server.INBOX_ROOT)
      and os.path.isfile(rb["path"]))
check("응답한 세션(cwd+sid)의 pending 소멸, 다른 cwd 것은 보존",
      AID not in {e["id"] for e in server.load_registry(ask.ASK_PENDING)}
      and all(e.get("cwd") != PROJ for e in server.load_registry(ask.ASK_PENDING)))
h = _Fake([1])
ask.handle_answer(h, urlparse("/answer?cwd=" + PROJ + "&token=bad"))
check("토큰 불일치 → 401", h.json_responses[0][0] == 401)
h = _Fake([1])
ask.handle_answer(h, urlparse(q + "x y"))
check("sid 형식 위반 → 400", h.json_responses[0][0] == 400)
h = _Fake(raw=b"nope")
ask.handle_answer(h, urlparse(q))
check("깨진 JSON → 400", h.json_responses[0][0] == 400)
h = _Fake(raw=b"")
ask.handle_answer(h, urlparse(q))
check("본문 길이 0 → 400", h.json_responses[0][0] == 400)

# answered 마킹(claude-htm-ask-<ts> htm 엔트리)
ENTRY = os.path.join(PROJ, "_doc_work", "htm", "claude-htm-ask-1756700009.htm")
open(ENTRY, "w").write("<html></html>")
server.save_registry(server.HTM_REGISTRY, [{"path": ENTRY, "cwd": PROJ}])
h = _Fake([{"question": "q", "answers": ["a"]}])
ask.handle_answer(h, urlparse(q))
ent = server.load_registry(server.HTM_REGISTRY)[0]
check("answered 마킹(server.HTM_REGISTRY)", ent.get("answered") is True and ent.get("answered_at"))
check("pending_ask_form: 응답 뒤 None", ask.pending_ask_form(PROJ) is None)
server.save_registry(server.HTM_REGISTRY, [{"path": ENTRY, "cwd": PROJ}])
pf = ask.pending_ask_form(PROJ)
check("pending_ask_form: 미응답 최신 1건", pf and pf["form_ts"] == "1756700009"
      and pf["url"].endswith("&_shell=1") and "/htm-doc?path=" in pf["url"])
check("Handler._pending_ask_form 위임 결과 동일", _Fake()._pending_ask_form(PROJ) == pf)

# ── 5. /s/*/answer 본체 ─────────────────────────────────────────────────
H = server.cwd_hash(PROJ)
server.sessions[(H, "sx")] = {"mode": "B", "content_type": "form", "content": "x", "created": now, "updated": now}
sa = {"answers": [{"question": "q", "value": "v"}]}
h = _Fake(sa)
ask.handle_session_answer(h, urlparse(f"/s/{H}/sx/answer?token=tok1"))
st, rb = h.json_responses[0]
check("handle_session_answer 200 + record", st == 200 and rb["ok"] is True and rb["record"]["sid"] == "sx"
      and rb["path"].startswith(os.path.join(server.INBOX_ROOT, H, "sx")))
check("세션 entry 가 response 로 갱신", server.sessions[(H, "sx")]["content_type"] == "response")
for label, path, body, want in (("토큰 불일치", f"/s/{H}/sx/answer?token=bad", sa, 401),
                                ("미등록 해시", "/s/deadbeef/sx/answer?token=tok1", sa, 404),
                                ("answers 없음", f"/s/{H}/sx/answer?token=tok1", {"x": 1}, 400),
                                ("경로 형식 위반", f"/s/{H}/answer?token=tok1", sa, 404),
                                ("sid 위반", f"/s/{H}/s%20x/answer?token=tok1", sa, 400)):
    h = _Fake(body)
    ask.handle_session_answer(h, urlparse(path))
    check(f"handle_session_answer {label} → {want}", h.json_responses[0][0] == want)

print()
print(f"PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
