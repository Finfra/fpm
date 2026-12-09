#!/usr/bin/env python3
# test_mq_decision_form_issue738_4.py — Issue738_4 회귀 테스트 (tdd playlist `mq-decision-form`)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 계약 `_doc_arch/mq-decision-bundle-form.md`
#   «폼 렌더 (hub)»·«회수 경로»·«검증 계약» B1 을 검증한다.
#
#   ① 큐 소유 cwd 공통 해석 `mq.queue_owner_cwd()` — env AOA_MQ_CWD 우선, 없으면 MQ_DIR 세 단계 위.
#      /mq-ack·/mq-ack-batch 가 이 함수를 쓴다(인라인 식 제거)
#   ② `POST /mq-decision-form?dry=1` — 검증(400)·localhost(403)·큐 대조(excluded 사유)·카드·시그니처·
#      권장 미체크·escape·over-cap·같은 anchor 1장
#   ③ 비-dry — a 문서(고정 파일명)·`/ask-register` 대체(늘 1건)·`/answer?sid=aoa-mq` → 레코드 소멸
#   ④ `/answer` 가드 — sid==aoa-mq 면 claude-htm-ask-* answered 표시를 건너뛴다 · (B3) 같은 consume 훅을 태운다
#
#   격리: FPM_TMP_ROOT·AOA_MQ_DIR(픽스처 queue/)·AOA_MQ_CWD·ask.ASK_PENDING·server.INBOX_ROOT·HTM_REGISTRY
#         전부 임시 경로. 실 큐·실 inbox·운영 hub 무접촉. tick 은 스텁(실 tick 을 태우지 않는다).
#
# 실행: python3 plugins/fpm-core/services/hub/test_mq_decision_form_issue738_4.py
"""결정 묶음 폼 렌더러 테스트."""
import io
import json
import os
import re
import sys
import tempfile
from urllib.parse import parse_qs, unquote, urlparse

_TMP = tempfile.mkdtemp(prefix="hub-decform738-")
_OWNER = os.path.join(_TMP, "owner")                       # 큐 소유 cwd (AOA_MQ_CWD)
_MQ = os.path.join(_TMP, "home", "data", "aoa", "mq")       # 세 단계 위 = _TMP/home (≠ _OWNER)
for d in ("queue", "queue_done"):
    os.makedirs(os.path.join(_MQ, d))
os.makedirs(os.path.join(_OWNER, "_doc_work", "htm"))
os.environ.update({"FPM_TMP_ROOT": _TMP, "AOA_MQ_DIR": _MQ, "AOA_MQ_CWD": _OWNER, "HTM_SERVER_PORT": "1"})
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ask  # noqa: E402
import mq  # noqa: E402
import server  # noqa: E402

server.INBOX_ROOT = os.path.join(_TMP, "inbox")
server.HTM_REGISTRY = os.path.join(_TMP, "htm-registry.json")
server.HTM_CLEARED = os.path.join(_TMP, "htm-cleared.json")
ask.ASK_PENDING = os.path.join(_TMP, "ask-pending.json")
for p in (server.HTM_REGISTRY, server.HTM_CLEARED, ask.ASK_PENDING):
    server.save_registry(p, [])

FAIL = []


def check(name, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + name + ("" if cond else "  — " + str(detail)[:300]))
    if not cond:
        FAIL.append(name)


class _H(server.Handler):
    def __init__(self, body=None, ip="127.0.0.1"):
        self.client_address = (ip, 0)
        self.json_responses = []
        payload = b"" if body is None else json.dumps(body).encode("utf-8")
        self.rfile = io.BytesIO(payload)
        self.headers = {"Content-Length": str(len(payload))}

    def _send_json(self, status, body):
        self.json_responses.append((status, body))

    @property
    def resp(self):
        return self.json_responses[0]


def put(mid, **over):
    it = {"id": mid, "type": "scheduled", "kind": "pre", "status": "due", "created_ts": "2026-11-01T09:00:00",
          "message": "본문", "anchor": ""}
    it.update(over)
    with open(os.path.join(_MQ, "queue", mid + ".json"), "w", encoding="utf-8") as fh:
        json.dump(it, fh, ensure_ascii=False)


def dec(mid, anchor, **over):
    d = {"id": mid, "anchor": anchor, "title": "결정 " + mid[-3:], "ask": "어떻게 할까?"}
    d.update(over)
    return d


def post(decisions, dry=True, ip="127.0.0.1", **top):
    body = {"schema": "mq-decision-bundle/1", "source": "human.awake", "decisions": decisions}
    body.update(top)
    h = _H(body, ip=ip)
    h._handle_mq_decision_form(urlparse("/mq-decision-form" + ("?dry=1" if dry else "")))
    return h.resp


print("① queue_owner_cwd")
check("env AOA_MQ_CWD 우선", mq.queue_owner_cwd() == os.path.abspath(_OWNER), mq.queue_owner_cwd())
os.environ.pop("AOA_MQ_CWD")
check("env 없으면 MQ_DIR 세 단계 위", mq.queue_owner_cwd() == os.path.abspath(os.path.join(_TMP, "home")),
      mq.queue_owner_cwd())
os.environ["AOA_MQ_CWD"] = _OWNER
# 실 tick 금지 — mq.AOA_MQ_TICK 를 스텁 스크립트로(호출 횟수만 기록하고 inbox 파일은 소비하지 않는다).
#   함수가 아니라 상수를 패치한다: /mq-ack(server 재노출)·_mq_ack_batch·B3 훅이 모두 같은 mq 함수를 부른다
_TICK_LOG = os.path.join(_TMP, "tick-calls.log")
_STUB_TICK = os.path.join(_TMP, "stub-tick.sh")
with open(_STUB_TICK, "w") as fh:
    fh.write('#!/bin/bash\necho "$@" >> "%s"\nexit 0\n' % _TICK_LOG)
mq.AOA_MQ_TICK = _STUB_TICK


def tick_calls():
    return len(open(_TICK_LOG).read().splitlines()) if os.path.exists(_TICK_LOG) else 0


h = _H({"question": "aoa-mq-ack:20261101-000001-001:ack", "answers": ["ack"]})
h._handle_mq_ack(urlparse("/mq-ack"))
st, rb = h.resp
want_dir = os.path.join(server.INBOX_ROOT, server.cwd_hash(_OWNER), "aoa-mq")
check("/mq-ack inbox = 공통 해석 cwd 기준", st == 200 and os.path.dirname(rb.get("inbox", "")) == want_dir, rb)
h = _H({"items": [{"id": "20261101-000001-002", "action": "ack"}]})
h._handle_mq_ack_batch(urlparse("/mq-ack-batch"))
check("/mq-ack-batch inbox = 공통 해석 cwd 기준",
      h.resp[0] == 200 and any(f.endswith("-20261101-000001-002.json") for f in os.listdir(want_dir)), (h.resp, os.listdir(want_dir)))

print("② /mq-decision-form?dry=1")
put("20261101-000001-001", anchor="prj3#Req80")
put("20261102-000001-001", anchor="prj4#Req12")
put("20261103-000001-001", anchor="prj3#Req81", message="[컨펌] 메시지 제목 — 부연 설명\n상세")
put("20261104-000001-001", anchor="prj3#Req90", status="waiting")
put("20261105-000001-001", anchor="prj5#Req5")
put("20261106-000001-001", anchor="fbotreq-123-abcd")
D = [
    dec("20261101-000001-001", "prj3#Req80", title="fCapture <b>1.1.0</b> & brew", ask="올릴까? \"예\" <i>",
        options=[{"label": "올린다 <x>", "recommended": True}, {"label": "다음 주로"}], age_h=120.5),
    dec("20261102-000001-001", "prj4#Req12", age_h=60),
    {"id": "20261103-000001-001", "anchor": "prj3#Req81", "message": "[컨펌] 메시지 제목 — 부연 설명\n상세", "age_h": 10},
    dec("20261104-000001-001", "prj3#Req90", age_h=5),
    dec("20261105-000001-001", "prj5#Req6", age_h=4),         # 큐 파일 anchor 는 prj5#Req5
    dec("20261106-000001-001", "fbotreq-123-abcd", age_h=3),
]
st, r = post(D)
check("200 · count 3", st == 200 and r.get("ok") and r.get("count") == 3, (st, r))
ex = {e["id"]: e["reason"] for e in r.get("excluded", [])}
check("excluded 3건·사유", ex == {"20261104-000001-001": "not-due", "20261105-000001-001": "anchor-mismatch",
                                 "20261106-000001-001": "anchor-not-req"}, ex)
fh = r.get("form_html", "")
check("시그니처 aoa-mq-decide:<id>:<anchor>",
      'data-question="aoa-mq-decide:20261101-000001-001:prj3#Req80"' in fh
      and 'data-question="aoa-mq-decide:20261102-000001-001:prj4#Req12"' in fh, fh[:400])
check("카드 3장(.q-card)", fh.count('class="q-card"') == 3, fh.count('class="q-card"'))
check("options → done:<label>(escape) · 반려 · 기타",
      'value="done:올린다 &lt;x&gt;"' in fh and 'value="done:다음 주로"' in fh
      and 'value="rejected:반려"' in fh and 'value="__other__"' in fh, fh)
check("options 없으면 done:승인", 'value="done:승인"' in fh)
check("권장 표기는 있되 미체크(input 에 checked 속성 없음)", "(권장)" in fh and not re.search(r"<input[^>]*\schecked", fh))
check("title·ask escape(원문 태그 없음)", "&lt;b&gt;1.1.0&lt;/b&gt;" in fh and "<b>1.1.0</b>" not in fh
      and "<i>" not in fh and "&quot;예&quot;" in fh, fh[:600])
check("title 없으면 message 휴리스틱 제목", "메시지 제목" in fh)
check("ask 없으면 기본 문구", "이 결정을 어떻게 할까?" in fh)
check("age_h 내림차순(120.5 → 60 → 10)",
      fh.index("20261101-000001-001") < fh.index("20261102-000001-001") < fh.index("20261103-000001-001"))
check("전송 버튼·status·폼 JS(collectAnswers)·안내 1줄",
      'id="submit-btn"' in fh and 'id="status"' in fh and "collectAnswers" in fh and "다음 tick" in fh)
check("CSP: 인라인 핸들러 없음 · 속성 없는 <script>", not re.search(r"\son\w+=", fh) and "<script>" in fh, fh[:200])
check("answer URL: sid=aoa-mq · cwd=소유 cwd",
      "sid=aoa-mq" in fh and "/answer?cwd=" in fh and unquote(re.search(r"cwd=([^&']+)", fh).group(1)) == _OWNER)
check("템플릿 placeholder 잔존 없음", not re.search(r"\{(ANSWER_URL|LOOPBACK_BASE|OPEN_PROJECT_URL|PROJECT_CWD_JSON)\}", fh))
check("dry: a 문서·pending·registry 무변경", not os.path.exists(os.path.join(_OWNER, "_doc_work", "htm", "hub_htm_a_mq-decisions.md"))
      and server.load_registry(ask.ASK_PENDING) == [])

# 같은 anchor → 가장 오래된 1건만 · not-found
put("20261107-000001-001", anchor="prj3#Req70")
put("20261107-000002-001", anchor="prj3#Req70")
st, r = post([dec("20261107-000001-001", "prj3#Req70", age_h=50), dec("20261107-000002-001", "prj3#Req70", age_h=20),
              dec("20261199-000001-001", "prj3#Req71", age_h=1)])
ex = {e["id"]: e["reason"] for e in r.get("excluded", [])}
check("같은 anchor 는 오래된 1건만, 나머지 same-anchor · 큐에 없으면 not-found",
      r.get("count") == 1 and ex == {"20261107-000002-001": "same-anchor", "20261199-000001-001": "not-found"}, r)

# over-cap — 31건
ds = []
for i in range(31):
    mid = "20261110-%06d-001" % (i + 1)
    put(mid, anchor="prj3#Req%d" % (200 + i))
    ds.append(dec(mid, "prj3#Req%d" % (200 + i), age_h=100 - i))
st, r = post(ds)
check("31건 → 카드 30 · over-cap 1(가장 젊은 건)", r.get("count") == 30
      and [e["reason"] for e in r["excluded"]] == ["over-cap"] and r["excluded"][0]["id"] == "20261110-000031-001", r)

# 0건 → count 0
st, r = post([dec("20261104-000001-001", "prj3#Req90")])
check("실을 카드 없음 → 200 count 0 · ask_id 없음", st == 200 and r.get("count") == 0 and "ask_id" not in r, r)

print("   400·403")
for name, mut in (
        ("schema 불일치", {"schema": "x/1"}), ("source 없음", {"source": ""}), ("decisions 빈 목록", {"decisions": []}),
        ("decisions 목록 아님", {"decisions": "x"}),
        ("id 형식", {"decisions": [dec("bad", "prj3#Req1")]}),
        ("anchor 없음", {"decisions": [dec("20261101-000001-001", "")]}),
        ("title 65자", {"decisions": [dec("20261101-000001-001", "prj3#Req80", title="가" * 65)]}),
        ("ask 141자", {"decisions": [dec("20261101-000001-001", "prj3#Req80", ask="가" * 141)]}),
        ("options 5개", {"decisions": [dec("20261101-000001-001", "prj3#Req80", options=[{"label": str(i)} for i in range(5)])]}),
        ("recommended 2개", {"decisions": [dec("20261101-000001-001", "prj3#Req80",
                                              options=[{"label": "a", "recommended": True}, {"label": "b", "recommended": True}])]}),
        ("option label 비문자열", {"decisions": [dec("20261101-000001-001", "prj3#Req80", options=[{"label": 3}])]}),
        ("title·message 둘 다 없음", {"decisions": [{"id": "20261101-000001-001", "anchor": "prj3#Req80"}]}),
        ("age_h 비숫자", {"decisions": [dec("20261101-000001-001", "prj3#Req80", age_h="x")]}),
):
    body = {"schema": "mq-decision-bundle/1", "source": "human.awake", "decisions": [dec("20261101-000001-001", "prj3#Req80")]}
    body.update(mut)
    h = _H(body)
    h._handle_mq_decision_form(urlparse("/mq-decision-form?dry=1"))
    check("400: " + name, h.resp[0] == 400 and h.resp[1].get("error"), h.resp)
h = _H({"schema": "mq-decision-bundle/1", "source": "s", "decisions": [dec("20261101-000001-001", "prj3#Req80")]}, ip="203.0.113.9")
h._handle_mq_decision_form(urlparse("/mq-decision-form?dry=1"))
check("403: localhost 아님", h.resp[0] == 403, h.resp)

print("③ 비-dry — a 문서·ask-register 대체·/answer 소멸")
h = _H()
h._handle_register(urlparse("/register?cwd=" + _OWNER))     # 큐 소유 cwd 토큰 등록(tick 이 하는 일)
st, r = post(D[:2] + D[2:3], dry=False)
doc = os.path.join(_OWNER, "_doc_work", "htm", "hub_htm_a_mq-decisions.md")
check("200 · ask_id · url(md-doc, ask=)", st == 200 and r.get("ask_id") and "/md-doc?path=" in r.get("url", "")
      and "ask=" + r["ask_id"] in r["url"], r)
check("a 문서 고정 파일명 · 결정 표·/mq 링크", os.path.exists(doc)
      and "prj3#Req80" in open(doc, encoding="utf-8").read() and "/mq" in open(doc, encoding="utf-8").read())
pend = server.load_registry(ask.ASK_PENDING)
check("ask-pending 1건 · sid=aoa-mq · cwd=소유 cwd", len(pend) == 1 and pend[0].get("sid") == "aoa-mq"
      and pend[0].get("cwd") == os.path.abspath(_OWNER), pend)
st, r2 = post(D[:2], dry=False)
pend2 = server.load_registry(ask.ASK_PENDING)
check("재등록은 대체 — 늘 1건", st == 200 and len(pend2) == 1 and pend2[0]["id"] == r2["ask_id"] != pend[0]["id"], pend2)
reg = server.load_registry(server.HTM_REGISTRY)
check("a 문서 htm registry 등록(1건 · URL 과 같은 realpath)", len([e for e in reg if e.get("path") == os.path.realpath(doc)]) == 1, reg)

m = re.search(r"'(/answer\?[^']+)'", pend2[0]["form_html"]) or re.search(r'"(/answer\?[^"]+)"', pend2[0]["form_html"])
check("폼의 answer URL 추출", bool(m), pend2[0]["form_html"][-400:])
ans_url = m.group(1).replace("&amp;", "&")

print("④ /answer 가드·consume 훅")
server.save_registry(server.HTM_REGISTRY, [
    {"path": os.path.join(_OWNER, "_doc_work", "htm", "claude-htm-ask-1794000000.htm"), "cwd": os.path.abspath(_OWNER)}])
n0 = tick_calls()
body = [{"question": "aoa-mq-decide:20261101-000001-001:prj3#Req80", "answers": ["done:올린다 <x>"]}]
h = _H(body)
h._handle_answer(urlparse(ans_url))
st, rb = h.resp
check("/answer 200 saved", st == 200 and rb.get("status") == "saved", rb)
check("inbox: {INBOX}/{cwd_hash}/aoa-mq/{ts}.json", os.path.dirname(rb["path"]) == want_dir, rb["path"])
check("ask-pending 소멸", server.load_registry(ask.ASK_PENDING) == [])
reg = server.load_registry(server.HTM_REGISTRY)
check("sid=aoa-mq 는 claude-htm-ask-* answered 표시 안 함", not any(e.get("answered") for e in reg), reg)
check("(B3) sid=aoa-mq → tick --consume-only 1회 · 스텁은 소비 안 하므로 consumed False",
      tick_calls() == n0 + 1 and rb.get("consumed") is False and os.path.exists(rb["path"]), (tick_calls(), n0, rb))

# 대조군 — 다른 sid 는 종전대로 answered 표시 · consume 훅 안 탐
n1 = tick_calls()
other = ans_url.replace("sid=aoa-mq", "sid=sess-9")
h = _H([{"question": "q", "answers": ["a"]}])
h._handle_answer(urlparse(other))
reg = server.load_registry(server.HTM_REGISTRY)
check("대조: 일반 sid 는 answered 표시(종전 동작)", any(e.get("answered") for e in reg), reg)
check("대조: 일반 sid 는 consume 안 탐 · consumed 키 없음", tick_calls() == n1 and "consumed" not in h.resp[1], (tick_calls(), n1, h.resp))

print("\n%s" % ("전건 통과" if not FAIL else "실패 %d건: %s" % (len(FAIL), ", ".join(FAIL))))
sys.exit(1 if FAIL else 0)
