"""hub ask — `..ask` 미응답 폼 저장소(ask-pending)·`POST /ask-register`·`POST /answer`·`POST /s/*/answer`·미응답 b모드 폼 판정 (Issue701 U7 · 설계 hub-server-modules.md 2.2 U7).

server.py 에서 **원문 그대로** 떼어낸 상수·함수다(핸들러 4개는 `self` → `handler` 치환과 아래 «훅» 치환뿐). server 는 같은 이름으로 재노출하고,
Handler 메서드(`_handle_ask_register`·`_handle_answer`·`_handle_session_answer`·`_pending_ask_form`)는 이 모듈 함수로 위임하는 3줄만 남긴다 — 라우트 디스패치·테스트의 `Handler._handle_*` 직접 호출이 그대로 유효하다.
방향 규칙(설계 2.1 2항): hub_core 와 stdlib 만 import 한다 — server 를 import 하지 않는다.

옮기지 않은 것 — `_ask_modal_snippet`·`ASK_MODAL_CSS/JS` 는 이미 U0-a·U1 에서 html_text·hub_page_shell 로 이동했다. a 문서에 모달을 얹는 `?ask=` 주입(`_handle_md_doc`·`_handle_htm_doc`)은 docs 군집(U8)이다.

패치 지점(R1·R2):
  * 값 상수 — `ASK_PENDING`·`ASK_PENDING_TTL`·`ASK_PENDING_MAX`·`ASK_FORM_HTML_MAX` 는 이 모듈이 소유한다(A 전략: 패치 대상 이전). 테스트는 `ask.ASK_PENDING = path` 로 패치한다.
    server 쪽 `server.ASK_PENDING` 등은 모듈 `__getattr__` 로 **현재 값 읽기 호환**만 한다. 경로는 import 시점에 `hub_core.hub_data_dir()` 에서 유도(server `DATA_HUB_DIR` 와 같은 값 — Issue714).
  * 훅(B 전략: 호출 시점 조회) — server 에 남은 이름 4개(`_ip_allowed`·`HTM_REGISTRY`·`INBOX_ROOT`·`persist_sessions`)는 `hooks.<이름>()` 으로 부른다.
    server 가 import 직후 `lambda` 로 세우므로 **호출 시점에 server 의 현재 값**을 읽는다 — 테스트의 `server.HTM_REGISTRY = …`·`server.INBOX_ROOT = …` 패치가 그대로 유효하다.
    훅이 안 세워진 채 부르면 TypeError(조용한 폴백 없음).
  * Issue673(대시보드 인페이지 질문 모달) — 이 모듈 안에서만 구현한다. `ask_inpage_modal` 설정(기본 false)이 꺼져 있으면 아래 추가분 전부가 **존재하지 않는 것처럼** 동작한다
    (`/ask-register` 응답에 `delivered` 키 없음 · SSE 송출 없음 · 신규 3개 라우트 404). 계약은 `_doc_arch/hub_htm.md` «POST /ask-register» 절의 «인페이지 모달» 소절.
  * 레지스트리 프리미티브 — `registry_lock`·`load_registry`·`save_registry` 는 모든 군집(문서·세션·ask)이 쓰는 코어라 hub_core 로 옮겼다(server 가 같은 객체로 재노출, 락 객체 하나).
"""

import hmac
import html
import json
import os
import re
import threading
import time
import uuid
from urllib.parse import parse_qs, quote

from hub_core import (
    HUB_REPO_ROOT, hub_data_dir, cwd_hash, get_cwd_param, get_token_param, load_registry, log, projects, projects_lock,
    registry_lock, save_registry, sessions, sessions_lock, sse_broadcast, sse_lock, sse_subscribers, validate,
)
from html_text import _ask_modal_snippet


class AskHooks:
    """server 에 남은 이름의 호출 시점 조회 훅 — server 가 import 직후 세운다(수정 금지: 테스트 패치가 이 경로로 닿는다)."""
    ip_allowed = None           # (ip) -> bool            server._ip_allowed
    htm_registry = None         # () -> path             server.HTM_REGISTRY (테스트가 server.HTM_REGISTRY 를 바꾼다)
    inbox_root = None           # () -> path             server.INBOX_ROOT
    persist_sessions = None     # () -> None             server.persist_sessions
    load_setting = None         # () -> dict             server._load_hub_setting (Issue673 — 테스트가 server._load_hub_setting 을 패치한다)
    project_meta = None         # (cwd) -> {name, emoji}  server.project_meta (인페이지 모달 머리의 프로젝트 표기 — 카드 헤더와 같은 판정)
    session_meta = None         # (cwd, sid) -> {sid, title}  server.ask_session_meta (Issue782 — 모달 머리의 «질문한 세션» 표기·세션 열기 인자)
    consume_inbox = None        # (inbox_file) -> bool    server 가 세운다(Issue738_4 B3 — sid==aoa-mq 일 때 tick --consume-only). None 이면 건너뜀(옵션 훅)


hooks = AskHooks()

AOA_MQ_SID = "aoa-mq"            # Issue738_4 — tick inbox 하위 폴더(`{INBOX}/{cwd_hash}/aoa-mq/`) = 결정 묶음 폼의 회수 sid

# Issue452: `..ask` 미응답 폼 조각 저장소. 종전 b모드는 폼을 주 페이지로 띄우고 짝 a
#   (`..show` 맥락 문서)를 55vh iframe 에 가뒀다(prj3#Issue143) — 정작 읽어야 할 본문이
#   반쪽 창에 갇히고 탭·URL 이 둘로 갈렸다. 주종을 뒤집어, 폼 조각을 여기 보관해 두고
#   a 문서를 serve 할 때 `?ask=<id>` 로 조회해 **모달로 얹는다**.
#   ⚠️ a 문서 파일은 재작성하지 않는다 — registry·mtime·아카이브(htm-lifecycle-design)
#   가 흔들린다. 주입은 serve 시점 한정.
ASK_PENDING = os.path.join(hub_data_dir(), "ask-pending.json")  # Issue714 — 폴더 판정은 hub_core 단일 지점
ASK_PENDING_TTL = 86400.0        # 24h — 저장소 위생용(표시 판정 아님)
ASK_PENDING_MAX = 50             # 레코드 상한 (form_html 을 통째로 안는다)
ASK_FORM_HTML_MAX = 512 * 1024   # 조각 1건 크기 상한


# ── Issue452: ask-pending 저장소 접근 (load/save_registry 재사용 — 같은 data/hub json) ──

def _ask_pending_gc(entries: list) -> list:
    """TTL·상한 초과 레코드 제거. **저장소 위생만** 하고 표시 여부는 판정하지 않는다.

    표시 TTL 을 두지 않는 이유: b모드 폼 파일은 10분 polling 이 끝나도 열려 있고
    JSON paste-back 으로 회수된다(`fpm-ask-form-template.js`). 모달만 먼저 사라지면
    같은 질문의 회수 수단이 표면마다 갈린다."""
    now = time.time()
    alive = [e for e in entries
             if isinstance(e, dict) and e.get("id")
             and now - float(e.get("created") or 0) <= ASK_PENDING_TTL]
    alive.sort(key=lambda e: float(e.get("created") or 0))
    return alive[-ASK_PENDING_MAX:]


def _ask_pending_find(ask_id: str, abs_path: str):
    """`?ask=<id>` → pending 레코드. **문서가 맞을 때만** 반환(없으면 None → 평범한 serve).

    id 를 다른 문서 URL 에 붙여도 맥락이 어긋난 모달이 뜨지 않도록 doc_path 를 대조한다.
    아카이브 이동 self-heal(Issue289)로 경로가 갈릴 수 있어 basename 을 2차 기준에 둔다."""
    if not ask_id:
        return None
    with registry_lock:
        entries = _ask_pending_gc(load_registry(ASK_PENDING))
    want = os.path.realpath(abs_path)
    for e in entries:
        if e.get("id") != ask_id:
            continue
        doc = os.path.realpath(e.get("doc_path") or "")
        if doc == want or os.path.basename(doc) == os.path.basename(want):
            return e
        return None
    return None


def _ask_pending_pop(cwd: str, sid: str = "") -> list:
    """`_ask_pending_drop` 의 본체 — 지운 레코드 **목록**을 돌려준다(Issue673: `ask-closed` 를 레코드 id 로 송출하려면 지운 id 가 필요하다)."""
    with registry_lock:
        raw = load_registry(ASK_PENDING)
        entries = _ask_pending_gc(raw)
        kept, removed = [], []
        for e in entries:
            esid = e.get("sid") or ""
            if (e.get("cwd") or "") == cwd and (not esid or not sid or esid == sid):
                removed.append(e)
                continue
            kept.append(e)
        if removed or len(entries) != len(raw):
            save_registry(ASK_PENDING, kept)
    return removed


def _ask_pending_drop(cwd: str, sid: str = "") -> int:
    """응답 회수 성공분 소멸. `POST /answer` 가 유일 호출자 — 새 회수 경로를 만들지 않는다.

    매칭 축은 `_handle_answer` 의 answered 마킹과 같다(cwd). 양쪽에 sid 가 다 있으면
    sid 까지 일치해야 지운다 — 다른 세션의 질문을 대신 소멸시키지 않도록."""
    return len(_ask_pending_pop(cwd, sid))


# Issue782: 전체 세션 id(Claude 세션 UUID 등). `sid` 는 inbox 폴더 축이라 생산자가 32자로 자른다 — 세션 조회는 이 값으로 한다.
_SESSION_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")


def register_pending(doc_path, cwd, sid, title, form_html, session_id=""):
    """폼 조각을 pending 저장소에 등록하고 응답 dict(`{id, url[, delivered]}`)를 돌려준다 — `/ask-register` 와
    `/mq-decision-form`(Issue738_4)의 공통 본체. 검증(필수값·크기·sid 형식)은 호출자 몫이고 doc_path 는 realpath 로 넘긴다."""
    cwd = (cwd or "").strip()
    cwd = os.path.abspath(os.path.expanduser(cwd)) if cwd else ""
    rec = {
        "id": uuid.uuid4().hex[:16],
        "doc_path": doc_path,
        "cwd": cwd,
        "sid": sid,
        "session_id": session_id or "",
        "title": (title or "").strip(),
        "form_html": form_html,
        "created": time.time(),
    }
    replaced = []
    with registry_lock:
        entries = _ask_pending_gc(load_registry(ASK_PENDING))
        # 같은 문서·같은 세션의 앞선 질문은 대체한다 — 모달이 겹쳐 쌓이지 않도록.
        replaced = [e for e in entries
                    if os.path.realpath(e.get("doc_path") or "") == doc_path
                    and (e.get("sid") or "") == sid]
        entries = [e for e in entries
                   if not (os.path.realpath(e.get("doc_path") or "") == doc_path
                           and (e.get("sid") or "") == sid)]
        entries.append(rec)
        save_registry(ASK_PENDING, entries)
    shell = "md-doc" if doc_path.endswith(".md") else "htm-doc"
    url = f"/{shell}?path={quote(doc_path)}&ask={rec['id']}"
    log(f"POST /ask-register — id={rec['id']} doc={doc_path} (pending={len(entries)})")
    resp = {"id": rec["id"], "url": url}
    if inpage_enabled():
        # Issue673: 대체된 앞선 질문의 모달은 닫고, 새 질문을 대시보드 구독자에게 송출한다.
        #   `delivered` 는 «보이는 대시보드가 받았다» 일 때만 true — 생산자(hook)는 true 면 새 탭을 열지 않는다.
        for old in replaced:
            dash_publish_closed(old.get("id"))
        resp["delivered"] = dash_publish_open(rec)
    return resp


def handle_ask_register(handler, parsed):
    """Issue452: `..ask` 폼 조각을 pending 저장소에 등록하고 `id`·열 URL 을 돌려준다.

    body: `{doc_path:"<abs a문서>", cwd, sid, title, form_html:"<fragment>"[, session_id]}`
    — `session_id`(Issue782, 선택)는 잘리지 않은 세션 id. 대시보드 모달 머리의 세션 표기·세션 열기에 쓴다.
    → `{id, url}`. 생산자(prj3 hook — 짝 이슈 prj3#Issue492)는 받은 `url` 로 **a 문서를**
    열면 된다. b(폼)를 주 페이지로 띄우던 종전 흐름의 반대다.
    127.0.0.1 trust → 토큰 미요구 (`/register-doc` 와 같은 등급 — 같은 hook 이 부른다).

    조각 계약 (md 셸 CSP 통과 조건):
      * 인라인 이벤트 핸들러(`onclick=`) 금지 — `script-src` 는 nonce 전용이다.
        스크립트는 **속성 없는** `<script>` 로 감싼다(serve 시 nonce 부여 대상).
      * 회수는 기존 폼 템플릿의 same-origin `{ANSWER_URL}` POST 를 그대로 쓴다.
        서버는 새 회수 경로를 만들지 않는다 — 소멸도 `POST /answer` 1지점이다.
    `form_html` 은 escape 없이 실린다: b모드 폼 파일 자체와 같은 신뢰 등급이다."""
    client_ip = handler.client_address[0] if handler.client_address else ""
    if not hooks.ip_allowed(client_ip):
        handler._send_json(403, {"error": "localhost only"})
        return
    body, err = handler._read_json_body(max_bytes=ASK_FORM_HTML_MAX + 64 * 1024)
    if err:
        handler._send_json(400, {"error": err})
        return
    doc_path = (body.get("doc_path") or "").strip()
    form_html = body.get("form_html") or ""
    if not doc_path or not form_html.strip():
        handler._send_json(400, {"error": "doc_path and form_html required"})
        return
    if len(form_html) > ASK_FORM_HTML_MAX:
        handler._send_json(400, {"error": "form_html too large"})
        return
    doc_path = os.path.realpath(os.path.expanduser(doc_path))
    sid = (body.get("sid") or "").strip()
    if sid and not re.fullmatch(r"[a-zA-Z0-9_-]+", sid):
        handler._send_json(400, {"error": "sid must be alphanumeric with - or _ only"})
        return
    session_id = body.get("session_id") or ""
    session_id = session_id.strip() if isinstance(session_id, str) else ""
    if session_id and not _SESSION_ID_RE.fullmatch(session_id):
        handler._send_json(400, {"error": "session_id must be alphanumeric with - or _ only (max 128)"})
        return
    resp = register_pending(doc_path, body.get("cwd") or "", sid, body.get("title") or "", form_html, session_id)
    handler._send_json(200, resp)


def _mark_latest_ask_answered(cwd):
    """카드는 파일명 unixtime(claude-htm-ask-<ts>) 으로 최신 폼을 식별한다 — 그 cwd 의 최신 미응답 항목 1건을 answered 로."""
    with registry_lock:
        htm_registry = hooks.htm_registry()
        entries = load_registry(htm_registry)
        cand, cand_ts = None, -1
        for ent in entries:
            if ent.get("cwd", "") != cwd or ent.get("answered"):
                continue
            m = re.search(r"claude-htm-ask-(\d+)",
                          os.path.basename(ent.get("path", "")))
            if not m:
                continue
            if int(m.group(1)) > cand_ts:
                cand, cand_ts = ent, int(m.group(1))
        if cand is not None:
            cand["answered"] = True
            cand["answered_at"] = int(time.time())
            save_registry(htm_registry, entries)
            log(f"POST /answer — marked answered: {cand.get('path')}")


def handle_answer(handler, parsed):
    cwd = get_cwd_param(parsed)
    token = get_token_param(parsed)
    if not validate(cwd, token):
        log(f"POST /answer — auth fail (cwd={cwd[:60]}...)")
        handler._send_json(401, {"error": "invalid cwd or token"})
        return
    # Issue66: sid param — sid 지정 시 {INBOX_ROOT}/{cwd_hash}/{sid}/ 에 격리 저장.
    # sid 미지정 시 기존 경로({INBOX_ROOT}/{cwd_hash}/) — backward-compat 필수.
    qs = parse_qs(parsed.query or "")
    sid_vals = qs.get("sid", [])
    sid = sid_vals[0].strip() if sid_vals else ""
    if sid and not re.fullmatch(r"[a-zA-Z0-9_-]+", sid):
        handler._send_json(400, {"error": "sid must be alphanumeric with - or _ only"})
        return
    length = int(handler.headers.get("Content-Length", "0") or "0")
    if length <= 0 or length > 1024 * 1024:
        handler._send_json(400, {"error": "invalid content length"})
        return
    raw = handler.rfile.read(length)
    try:
        body = json.loads(raw.decode("utf-8"))
    except Exception as e:
        handler._send_json(400, {"error": f"invalid JSON: {e}"})
        return
    h = cwd_hash(cwd)
    # sid 지정 시 하위 폴더 격리, 미지정 시 기존 경로 (backward-compat)
    inbox_root = hooks.inbox_root()
    inbox = f"{inbox_root}/{h}/{sid}" if sid else f"{inbox_root}/{h}"
    os.makedirs(inbox, exist_ok=True)
    ts = int(time.time() * 1000)
    out_path = f"{inbox}/{ts}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=2)
    log(f"POST /answer — saved {out_path}")
    # B모드 응답 성공 표시 — 해당 cwd 의 최신 미응답 ask htm 엔트리를 answered 로 마킹.
    # Issue738_4: sid==aoa-mq(결정 묶음 폼·tick inbox)는 건너뛴다 — 큐 소유 cwd(~/.claude) 세션이 띄운
    #   다른 `..ask` 폼이 «응답됨» 으로 잘못 표시되는 부수효과를 막는다(계약 «회수 경로»).
    if sid != AOA_MQ_SID:
        try:
            _mark_latest_ask_answered(cwd)
        except Exception as ex:
            log(f"POST /answer — answered-mark failed: {ex}")
    # Issue452: 같은 질문을 a 문서 위에 얹던 pending 모달도 함께 소멸시킨다 —
    #   회수 경로가 `/answer` 하나이므로 소멸 판정도 여기 1지점이다(재방문 시 모달 없음).
    try:
        removed = _ask_pending_pop(cwd, sid)
        dropped = len(removed)
        if dropped:
            log(f"POST /answer — ask-pending dropped: {dropped}")
            if inpage_enabled():
                # Issue673: 한쪽 창에서 응답되면 다른 창·기기의 같은 모달을 닫는다.
                for rec in removed:
                    dash_publish_closed(rec.get("id"))
    except Exception as ex:
        log(f"POST /answer — ask-pending drop failed: {ex}")
    resp = {"status": "saved", "path": out_path}
    # Issue738_4 (B3): sid==aoa-mq 면 `/mq-ack` 처럼 접수 직후 tick `--consume-only` 를 동기로 태운다 — 소비 주체는
    #   여전히 tick 하나다(여기서 큐·Req 를 고치지 않는다). 훅이 없거나 실패해도 접수는 끝났으니 200 을 유지하고 소비는 다음 tick 에.
    if sid == AOA_MQ_SID and hooks.consume_inbox is not None:
        try:
            resp["consumed"] = bool(hooks.consume_inbox(out_path))
        except Exception as ex:
            resp["consumed"] = False
            log(f"POST /answer — aoa-mq consume failed: {ex}")
    handler._send_json(200, resp)


def handle_session_answer(handler, parsed):
    """Issue18 Phase 2: POST /s/{cwd_hash}/{sid}/answer?token=
    body: {answers:[{question, value}, ...]} → inbox JSON 저장 (Mode B Claude polling 호환)."""
    parts = parsed.path.strip("/").split("/")
    # ["s", cwd_hash, sid, "answer"]
    if len(parts) != 4 or parts[0] != "s" or parts[3] != "answer":
        handler._send_json(404, {"error": "not found"})
        return
    cwd_h = parts[1]
    sid_raw = parts[2]
    sid = "".join(c for c in sid_raw if c.isalnum() or c in "-_")
    if not sid or sid != sid_raw:
        handler._send_json(400, {"error": "invalid sid"})
        return
    with projects_lock:
        p = projects.get(cwd_h)
    if not p:
        handler._send_json(404, {"error": "unknown cwd_hash"})
        return
    token = get_token_param(parsed)
    expected = p.get("token", "")
    if not token or not hmac.compare_digest(expected, token):
        handler._send_json(401, {"error": "invalid token"})
        return
    body, err = handler._read_json_body(max_bytes=1024 * 1024)
    if err:
        handler._send_json(400, {"error": err})
        return
    if "answers" not in body or not isinstance(body["answers"], list):
        handler._send_json(400, {"error": "missing or invalid 'answers' array"})
        return
    # Mode B Claude polling 호환 inbox JSON
    # ___pm Issue20 / .claude Issue31: sid 서브폴더로 격리하여
    # 동일 cwd 내 다중 세션 cross-sid 답변 오염 방지.
    inbox = f"{hooks.inbox_root()}/{cwd_h}/{sid}"
    os.makedirs(inbox, exist_ok=True)
    ts = int(time.time() * 1000)
    record = {
        "sid": sid,
        "ts": ts,
        "answers": body["answers"],
        "source": "session_answer",
    }
    out_path = f"{inbox}/{ts}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    # Issue26: 답변 JSON + 복사 버튼 placeholder (paste-back fallback)
    # Claude polling 누락·timeout·세션 교체 시 사용자가 JSON 복사하여 채팅에 paste 가능
    record_json_str = json.dumps(record, ensure_ascii=False, indent=2)
    record_json_attr = html.escape(record_json_str, quote=True)
    record_json_text = html.escape(record_json_str, quote=False)
    placeholder_html = (
        '<div class="answer-placeholder">'
        '<p><strong>✓ 답변 전송됨</strong> — Claude 처리 대기 중...</p>'
        '<p style="color:var(--muted);font-size:0.9em">'
        'polling 누락·timeout·세션 교체로 회수 실패 시 아래 JSON 을 채팅에 paste 하면 회수 가능.'
        '</p>'
        '<div class="answer-actions">'
        f'<button type="button" class="copy-btn" data-json="{record_json_attr}" '
        'onclick="copyAnswersJSON(this)">📋 JSON 복사</button>'
        '<span class="copy-msg" id="copy-msg"></span>'
        '</div>'
        f'<pre class="answer-json">{record_json_text}</pre>'
        '</div>'
    )
    now = time.time()
    with sessions_lock:
        entry = sessions.get((cwd_h, sid))
        if entry:
            entry["mode"] = "A"
            entry["content_type"] = "response"
            entry["content"] = placeholder_html
            entry["updated"] = now
    hooks.persist_sessions()
    sse_broadcast(cwd_h, "session_update", {"sid": sid, "mode": "A", "content_type": "response"}, sid=sid)
    log(f"POST /s/{cwd_h}/{sid}/answer — saved {out_path}")
    handler._send_json(200, {"ok": True, "path": out_path, "ts": ts, "record": record})


def pending_ask_form(cwd: str):
    """Issue353_2 M2-d: 이 프로젝트의 **미응답 b모드 폼** 최신 1건.

    멱등은 이 함수가 만들지 않는다 — 기존 `/answer` 경로가 registry 엔트리에
    `answered` 를 마킹하는 **1회 소비**가 유일한 중재자다(Issue45). 라이브 뷰는
    표시 표면을 하나 더 얹을 뿐이므로, 터미널·다른 탭에서 먼저 응답하면 다음
    poll 에서 이 값이 `None` 이 되어 카드가 사라진다(first-submit-wins 자동 성립).
    """
    import urllib.parse as _u
    try:
        with registry_lock:
            entries = load_registry(hooks.htm_registry())
    except Exception:
        return None
    cand, cand_ts = None, -1
    for e in entries:
        if e.get("cwd", "") != cwd or e.get("answered"):
            continue
        base = os.path.basename(e.get("path", ""))
        if not (base.startswith("claude-htm-ask-") or "_b_" in base):
            continue
        m = re.search(r"(\d{9,})", base)
        ts = int(m.group(1)) if m else 0
        if ts > cand_ts:
            cand, cand_ts = e, ts
    if cand is None:
        return None
    path = cand.get("path", "")
    if not path or not os.path.isfile(path):
        return None
    # 10분(Claude polling timeout) 넘긴 폼은 이미 죽은 질문 — 카드로 띄우지 않는다
    try:
        if time.time() - os.path.getmtime(path) > 600:
            return None
    except OSError:
        return None
    return {
        "form_ts": str(cand_ts),
        "title": cand.get("title") or os.path.basename(path),
        # iframe 임베드라 `_shell=1` 를 붙여 top-level 오인 302 를 피한다
        "url": "/htm-doc?path=" + _u.quote(path) + "&_shell=1",
    }


# ═══ Issue673: 대시보드 인페이지 질문 모달 (서버측) ══════════════════════════════════════════
# ..ask 질문을 새 탭 대신 떠 있는 `/hub` 대시보드 위 iframe 모달로 얹는다. 서버가 하는 일은 다섯 가지다.
#   ① `ask_inpage_modal` 설정 판정 ② 대시보드 SSE 구독 보관(`/ask-dash-events`) ③ 가시성 보관(`/ask-dash-visible`)
#   ④ `/ask-register` 직후 `ask-open` 송출 + `delivered` 판정 ⑤ 모달 iframe 이 여는 폼 페이지(`/ask-form`)
# 설계 원칙(Issue452 «맥락이 주, 질문이 종»): 중앙 dim 모달은 **대시보드 위에서만**. a 문서 위는 종전 우하단 모달 그대로다.

DASH_ASK_HASH = "__hub_ask_dash__"      # sse_subscribers 예약 채널 — key = (DASH_ASK_HASH, cid). hub 쉘 채널(`__hub_shell__`)과 같은 방식
_dash_vis = {}                          # cid -> bool (대시보드 JS 가 보고한 «탭이 보이는가»)
_dash_vis_lock = threading.Lock()
_DASH_CID_RE = re.compile(r"[a-zA-Z0-9_-]{1,64}")
_ASK_ID_RE = re.compile(r"[0-9a-f]{16}")
_DASH_KEEPALIVE_SEC = 5                 # 끊긴 구독자 감지 주기 — 탭이 pagehide 보고 없이 사라진 경우(크래시·절전) delivered 오판 창을 줄인다


def inpage_enabled() -> bool:
    """`ask_inpage_modal` 설정(기본 false). 설정 로더 실패는 «꺼짐» — 새 기능이 종전 경로를 깨지 않는다."""
    try:
        return bool(hooks.load_setting().get("ask_inpage_modal", False))
    except Exception:
        return False


def _dash_set_visible(cid: str, visible: bool) -> None:
    with _dash_vis_lock:
        _dash_vis[cid] = bool(visible)


def dash_attach(cid: str, wfile, visible: bool) -> None:
    """구독 등록 — SSE 핸들러와 테스트가 같이 쓴다."""
    with sse_lock:
        sse_subscribers.setdefault((DASH_ASK_HASH, cid), []).append(wfile)
    _dash_set_visible(cid, visible)


def dash_detach(cid: str, wfile) -> None:
    """구독 해제 — 같은 cid 의 다른 연결(재연결 직전의 이전 연결)이 남아 있으면 가시성은 유지한다."""
    with sse_lock:
        subs = sse_subscribers.get((DASH_ASK_HASH, cid), [])
        if wfile in subs:
            subs.remove(wfile)
        remaining = len(subs)
        if not remaining:
            sse_subscribers.pop((DASH_ASK_HASH, cid), None)
    if not remaining:
        with _dash_vis_lock:
            _dash_vis.pop(cid, None)


def dash_visible_count() -> int:
    """«보이는 상태» 로 연결된 대시보드 수 — 연결(구독자 있음) ∧ 가시성 true. 연결이 끊긴 cid 의 낡은 가시성은 세지 않는다."""
    with sse_lock:
        live = [k[1] for k, v in sse_subscribers.items() if k[0] == DASH_ASK_HASH and v]
    with _dash_vis_lock:
        return sum(1 for cid in live if _dash_vis.get(cid))


def _rec_project(rec: dict) -> tuple:
    """pending 레코드의 cwd → (프로젝트명, 이모지). 모달 머리에 «어느 프로젝트의 질문인가» 를 보이는 데 쓴다.

    대시보드 카드 헤더와 같은 판정(`project_meta` — Projects.md 이름·이모지, 서브폴더는 등록 부모로 귀속)을 쓴다.
    cwd 가 없거나 조회가 실패하면 빈 값 — 표기만 빠지고 질문 송출은 막지 않는다."""
    cwd = (rec.get("cwd") or "").strip()
    if not cwd or hooks.project_meta is None:
        return "", ""
    try:
        meta = hooks.project_meta(cwd) or {}
    except Exception:
        return "", ""
    return str(meta.get("name") or ""), str(meta.get("emoji") or "")


def _rec_session(rec: dict) -> tuple:
    """pending 레코드 → (전체 세션 id, 세션 제목). 모달 머리에 «어느 세션의 질문인가» 를 보이고 세션 열기 인자로 쓴다(Issue782).

    프로젝트 칩만으로는 같은 프로젝트의 세션이 여럿일 때 구별이 안 된다. 제목 판정은 server 가 카드 제목과
    같은 함수(`_live_session_title`)로 한다. aoa-mq 결정 묶음 폼은 세션이 아니다 — 빈 값.
    조회가 실패하면 받은 session_id 만 싣고 제목은 빈 값 — 표기만 빠지고 질문 송출은 막지 않는다."""
    sid = (rec.get("sid") or "").strip()
    given = (rec.get("session_id") or "").strip()
    if sid == AOA_MQ_SID and not given:
        return "", ""
    key = given or sid
    if not key or hooks.session_meta is None:
        return given, ""
    try:
        meta = hooks.session_meta((rec.get("cwd") or "").strip(), key) or {}
    except Exception:
        return given, ""
    return str(meta.get("sid") or given or ""), str(meta.get("title") or "")


def dash_publish_open(rec: dict) -> bool:
    """`ask-open` 을 모든 대시보드 구독자에게 보낸다(보이는 탭은 모달, 숨은 탭은 제목 깜빡임). 반환 = delivered.

    delivered 는 «보이는 대시보드가 1개 이상 실제로 받았다» 이다 — 보낸 뒤 센다(쓰기 실패로 걸러진 죽은 구독자는 제외)."""
    ask_id = rec.get("id") or ""
    prj_name, prj_emoji = _rec_project(rec)
    ses_id, ses_title = _rec_session(rec)
    sent = sse_broadcast(DASH_ASK_HASH, "ask-open", {
        "id": ask_id,
        "title": (rec.get("title") or "").strip(),
        "project": prj_name,
        "emoji": prj_emoji,
        "sid": ses_id,                                  # Issue782 — 세션 열기(/open-session) 인자. 빈 값이면 버튼 숨김
        "cwd": (rec.get("cwd") or "").strip() if ses_id else "",
        "session": ses_title,                           # Issue782 — 카드 제목과 같은 판정
        "url": "/ask-form?id=" + ask_id,
    })
    return bool(sent) and dash_visible_count() > 0


def dash_publish_closed(ask_id) -> int:
    """`ask-closed` — 응답됐거나 대체된 질문의 모달을 모든 대시보드에서 닫는다."""
    if not ask_id:
        return 0
    return sse_broadcast(DASH_ASK_HASH, "ask-closed", {"id": ask_id})


def handle_dash_events(handler, parsed):
    """`GET /ask-dash-events?cid=<id>&visible=0|1` — 대시보드 전용 SSE(게이트 통과 후, 토큰 없음 — `/hub-events` 와 같은 등급).

    연결 = 구독, 끊김 = 해제. 가시성은 쿼리의 초깃값이고 이후 변화는 `POST /ask-dash-visible` 로 갱신된다."""
    if not inpage_enabled():
        handler._send_json(404, {"error": "not found"})   # off 면 라우트가 없는 것과 같은 본문(바이트 동일)
        return
    qs = parse_qs(parsed.query)
    cid = (qs.get("cid") or [""])[0].strip()
    if not _DASH_CID_RE.fullmatch(cid):
        handler._send_json(400, {"error": "missing/invalid cid"})
        return
    visible = (qs.get("visible") or ["1"])[0] != "0"
    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("Connection", "keep-alive")
        handler.send_header("X-Accel-Buffering", "no")
        handler.send_header("Access-Control-Allow-Origin", handler._acao())
        handler.end_headers()
        handler.wfile.write(b": connected\n\n")
        handler.wfile.flush()
    except Exception:
        return
    dash_attach(cid, handler.wfile, visible)
    log(f"ask-dash SSE connect — cid={cid} visible={visible}")
    try:
        while True:
            time.sleep(_DASH_KEEPALIVE_SEC)
            handler.wfile.write(b": keepalive\n\n")
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    finally:
        dash_detach(cid, handler.wfile)
        log(f"ask-dash SSE disconnect — cid={cid}")


def handle_dash_visible(handler, parsed):
    """`POST /ask-dash-visible` body `{cid, visible}` — 대시보드 JS 가 `visibilitychange` 때 알린다. 루프백 게이트(`/hub-claim` 과 같은 등급)."""
    client_ip = handler.client_address[0] if handler.client_address else ""
    if not hooks.ip_allowed(client_ip):
        handler._send_json(403, {"error": "localhost only"})
        return
    if not inpage_enabled():
        handler._send_json(404, {"error": "not found"})   # off 면 라우트가 없는 것과 같은 본문(바이트 동일)
        return
    body, err = handler._read_json_body()
    if err:
        handler._send_json(400, {"error": err})
        return
    cid = (body.get("cid") or "").strip() if isinstance(body.get("cid"), str) else ""
    if not _DASH_CID_RE.fullmatch(cid):
        handler._send_json(400, {"error": "missing/invalid cid"})
        return
    visible = bool(body.get("visible"))
    with sse_lock:
        connected = bool(sse_subscribers.get((DASH_ASK_HASH, cid)))
    if connected:
        _dash_set_visible(cid, visible)
    handler._send_json(200, {"ok": True, "cid": cid, "visible": visible, "connected": connected})


# 모달 iframe 이 여는 폼 페이지 — 폼 조각은 a 문서 위 모달과 **같은 조각**(`_ask_modal_snippet`)을 써서 접기(Issue455)·회수 JS 를 그대로 얻는다.
# 달라지는 것: 우하단 고정 상자 → iframe 을 채우는 정적 상자(머리·닫기·재호출 버튼은 대시보드 모달 쪽 chrome 이 대신한다).
# ⚠️ Issue731: 이 CSS 는 head 에, 폼 조각의 ASK_MODAL_CSS 는 body 끝에 온다 — 특이도가 같으면 **순서에 져서**
#   max-height(78vh)·overflow:hidden·body overflow:auto 가 살아남아 iframe 안에 상자가 또 생기고 상단이 잘린다.
#   그래서 선택자에 `html body` 를 붙여 특이도로 이긴다(순서 무관).
_ASK_FORM_PAGE_CSS = (
    "html,body{margin:0;background:#fff}"
    "html body #fpm-ask-modal,html body #fpm-ask-modal[hidden]{position:static !important;display:block !important;width:auto;max-height:none;"
    "border:0;border-radius:0;box-shadow:none;overflow:visible}"
    "#fpm-ask-modal .fpm-ask-head,#fpm-ask-reopen{display:none !important}"
    "html body #fpm-ask-modal .fpm-ask-body{overflow:visible}"
    "@media (prefers-color-scheme:dark){html,body{background:#1c1f26}}"
)


def _ask_form_page(rec: dict) -> bytes:
    """pending 레코드 → 독립 HTML. `fetch` 를 감싸 `/answer` POST 성공을 부모(대시보드)에 `postMessage` 로 알린다(폼 조각의 회수 JS 는 손대지 않는다)."""
    ask_id = rec.get("id") or ""
    title = html.escape((rec.get("title") or "").strip() or "질문에 답하기")
    hook = (
        "(function(){var f=window.fetch;if(!f)return;var ID=" + json.dumps(ask_id) + ";"
        "window.fetch=function(u,o){var p=f.apply(this,arguments);"
        "try{if(String(u).indexOf('/answer')>=0&&o&&String(o.method||'').toUpperCase()==='POST'){"
        "p.then(function(r){if(r&&r.ok)parent.postMessage({fpmAskAnswered:ID},location.origin);},function(){});}}catch(e){}"
        "return p;};})();"
    )
    head = ('<!doctype html><html><head><meta charset="utf-8"><title>' + title + '</title>'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<style>' + _ASK_FORM_PAGE_CSS + '</style><script>' + hook + '</script></head><body>')
    return head.encode("utf-8") + _ask_modal_snippet(rec) + b"</body></html>"


def handle_ask_form(handler, parsed):
    """`GET /ask-form?id=<id>` — 대시보드 모달 iframe 이 여는 폼 페이지. 없는 id·소멸한 질문은 404, 기능이 꺼져 있어도 404."""
    if not inpage_enabled():
        handler._send_json(404, {"error": "not found"})   # off 면 라우트가 없는 것과 같은 본문(바이트 동일)
        return
    ask_id = (parse_qs(parsed.query).get("id") or [""])[0].strip()
    if not _ASK_ID_RE.fullmatch(ask_id):
        handler._send_json(400, {"error": "missing/invalid id"})
        return
    with registry_lock:
        entries = _ask_pending_gc(load_registry(ASK_PENDING))
    rec = next((e for e in entries if e.get("id") == ask_id), None)
    if rec is None:
        handler._send_json(404, {"error": "ask not found (answered or expired)"})
        return
    body = _ask_form_page(rec)
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)
