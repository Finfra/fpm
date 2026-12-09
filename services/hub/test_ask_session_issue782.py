#!/usr/bin/env python3
# test_ask_session_issue782.py — Issue782 hub 질문 모달 머리에 «질문한 세션» 표기·세션 열기
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). TDD red 먼저.
# 계약:
#   * `/ask-register` 는 선택 필드 `session_id`(전체 세션 UUID)를 받아 pending 레코드에 보관한다(형식 위반 400).
#     `sid` 는 inbox 폴더 축이라 생산자(prj3 ask-common.sh)가 32자로 자른다 — 세션 조회에는 못 쓴다(prj3#Issue1409).
#   * ask-open 송출에 `sid`(전체 id)·`cwd`·`session`(세션 제목 — 카드 제목과 같은 판정 `_live_session_title`)을 싣는다.
#   * `session_id` 가 없는 레코드(구 생산자)는 잘린 `sid` 를 같은 cwd 의 live 세션·세션 JSONL 의 **유일한** 접두 일치로 복원한다.
#   * aoa-mq 결정 묶음 폼(sid=aoa-mq)·해석 실패는 세션 표기만 빈 값 — 송출은 막지 않는다.
#
# 실행: python3 services/hub/test_ask_session_issue782.py   (FPM_TMP_ROOT 격리 자동)
import io
import json
import os
import re
import sys
import tempfile
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("FPM_TMP_ROOT", tempfile.mkdtemp(prefix="ask782-root-"))
import ask  # noqa: E402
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
    def __init__(self, body=None, ip="127.0.0.1"):
        self.client_address = (ip, 0)
        self.json_responses = []
        payload = b"" if body is None else json.dumps(body).encode("utf-8")
        self.rfile = io.BytesIO(payload)
        self.headers = {"Content-Length": str(len(payload))}
        self.wfile = io.BytesIO()

    def _send_json(self, status, body):
        self.json_responses.append((status, body))


class _Sub:
    def __init__(self):
        self.buf = b""

    def write(self, b):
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


server._load_hub_setting = lambda: {"ask_inpage_modal": True}
TMP = tempfile.mkdtemp(prefix="ask782-")
ask.ASK_PENDING = os.path.join(TMP, "ask-pending.json")
server.INBOX_ROOT = os.path.join(TMP, "inbox")
server.HTM_REGISTRY = os.path.join(TMP, "htm-registry.json")
server.save_registry(ask.ASK_PENDING, [])
server.save_registry(server.HTM_REGISTRY, [])
server.PROJECTS_BASE = os.path.join(TMP, "projects")          # 세션 JSONL 탐색을 실 ~/.claude/projects 와 격리
PROJ = os.path.join(TMP, "proj")
os.makedirs(os.path.join(PROJ, "_doc_work", "htm"))
DOC = os.path.join(PROJ, "_doc_work", "htm", "hub_htm_1756700001_a_ctx.md")
open(DOC, "w").write("# 맥락\n")
FORM = '<form id="qa-form"><input name="a"></form>'
server.projects[server.cwd_hash(PROJ)] = {"cwd": PROJ, "token": "tok1", "name": "proj"}

FULL = "c126ed5d-7ccd-49d9-a99f-9f535622fffd"   # 36자 세션 UUID
CUT = FULL[:32]                                 # 생산자 ask_ctx_sid 가 자른 값
FULL2 = "d0000000-0000-0000-0000-00000000aaaa"


def register(**kw):
    body = {"doc_path": DOC, "cwd": PROJ, "sid": "s1", "title": "T", "form_html": FORM}
    body.update(kw)
    h = _Fake(body)
    ask.handle_ask_register(h, urlparse("/ask-register"))
    return h.json_responses[0]


def publish(**kw):
    with ask.sse_lock:
        for k in [k for k in ask.sse_subscribers if k[0] == ask.DASH_ASK_HASH]:
            ask.sse_subscribers.pop(k, None)
    sub = _Sub()
    ask.dash_attach("c782", sub, True)
    st, rb = register(**kw)
    ev = [e for e in sub.events() if e[0] == "ask-open"]
    return st, rb, (ev[0][1] if ev else {})


def pending():
    return server.load_registry(ask.ASK_PENDING)


# ── 1. session_id 수신·보관 ─────────────────────────────────────────────
st, rb = register(sid=CUT, session_id=FULL)
check("session_id 동봉 등록 200", st == 200)
rec = [e for e in pending() if e.get("id") == rb.get("id")]
check("pending 레코드에 전체 session_id 보관", rec and rec[0].get("session_id") == FULL)
st, rb = register(sid="s2", session_id="bad id;rm")
check("session_id 형식 위반 → 400", st == 400)
st, rb = register(sid="s3")
rec = [e for e in pending() if e.get("id") == rb.get("id")]
check("session_id 없는 구 생산자도 200(빈 값 보관)", st == 200 and rec and not rec[0].get("session_id"))

# ── 2. ask-open 에 세션 표기 — live 세션(카드와 같은 제목 판정) ─────────
with server.sessions_lock:
    server.sessions[(server.cwd_hash(PROJ), FULL)] = {"live_label": "prj62 강의 및 내일 준비 분석"}
st, rb, ev = publish(sid=CUT, session_id=FULL)
check("ask-open.sid = 전체 세션 id", ev.get("sid") == FULL)
check("ask-open.cwd = 질문한 세션 cwd(/open-session 인자)", ev.get("cwd") == PROJ)
check("ask-open.session = 카드 제목과 같은 세션 제목", ev.get("session") == "prj62 강의 및 내일 준비 분석")

# ── 3. 구 레코드: 잘린 sid → 유일 접두 일치로 복원 ─────────────────────
st, rb, ev = publish(sid=CUT)
check("session_id 없으면 잘린 sid 를 live 세션 접두로 복원", ev.get("sid") == FULL and ev.get("session") == "prj62 강의 및 내일 준비 분석")
with server.sessions_lock:
    server.sessions.pop((server.cwd_hash(PROJ), FULL), None)
enc = re.sub(r"[^a-zA-Z0-9]", "-", PROJ)
os.makedirs(os.path.join(server.PROJECTS_BASE, enc), exist_ok=True)
with open(os.path.join(server.PROJECTS_BASE, enc, FULL + ".jsonl"), "w") as f:
    f.write(json.dumps({"type": "ai-title", "aiTitle": "종료된 세션 제목"}) + "\n")
server._sid_path_cache.clear()
st, rb, ev = publish(sid=CUT)
check("live 에 없으면 세션 JSONL 접두 일치로 복원 + ai-title", ev.get("sid") == FULL and ev.get("session") == "종료된 세션 제목")
with open(os.path.join(server.PROJECTS_BASE, enc, CUT + "9999.jsonl"), "w") as f:
    f.write("")
st, rb, ev = publish(sid=CUT)
check("접두 일치가 여럿이면 추측하지 않음(sid·session 빈 값)", ev.get("sid") == "" and ev.get("session") == "")

# ── 4. 표기 불가 경로는 송출을 막지 않는다 ─────────────────────────────
st, rb, ev = publish(sid=ask.AOA_MQ_SID)
check("aoa-mq 결정 묶음 폼: 세션 표기 빈 값 + 송출·delivered 유지", rb.get("delivered") is True and ev.get("sid") == "" and ev.get("session") == "")
_sm = ask.hooks.session_meta
ask.hooks.session_meta = lambda cwd, sid: (_ for _ in ()).throw(RuntimeError("boom"))
st, rb, ev = publish(sid="s9", session_id=FULL2)
check("session_meta 실패해도 송출 유지(전달받은 session_id 는 그대로)", rb.get("delivered") is True and ev.get("sid") == FULL2 and ev.get("session") == "")
ask.hooks.session_meta = _sm

print(f"\nPASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
