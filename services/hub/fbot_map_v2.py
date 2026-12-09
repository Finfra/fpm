"""fbot-map 화면 계약 v2 — v1(`/fbot-map.json`, 원장 덤프)에서 «뷰가 그리는 구획만» 파생한다.

prj1#Issue663_11_1. 정본 계약은 `_doc_work/design/fbot-map/data-contract.md`(prj7 Req21) — 이 모듈이 그 계약의
**코드 쪽 단일 지점**이다(변환 `build` + 검증 `validate`). IO 가 없어 테스트가 임시 hub 없이 돈다.

경계(D7): 목록 응답은 **세션 밖·영속 조직 관측만** 싣는다. 세션 내부(`session_id`·`tmux_target`·몸체)와 무거운
장식(`icon_uri`·`color`)은 서랍 서브 엔드포인트(663_11_2) 소관이라 여기서 뺀다. 세션 내 서브에이전트는 하네스 Agent map.

판정은 서버가 한다(C7) — 화면은 상태를 추론하지 않는다: h_class 파싱·stuck.kind/actions·activity.visible·teams.title.
"""
import datetime
import hashlib
import json
import re

SCHEMA = "fbot-map/2"

# ── 닫힌 집합(C3) ────────────────────────────────────────────────────────────
STATES = ("checkin", "working", "waiting_input", "waiting_child", "checkout")
H_CLASSES = ("공개", "방침", "법무", "파괴", "스토어", "브랜드", "비용", "배포", "계정", "보안")
_H_RISK = ("파괴", "법무", "보안", "비용")           # 위험순 정렬 — 이 4종이 먼저
DECISION_STATUS = ("due", "in_progress")
STUCK_KINDS = ("worker_died", "unconfirmed", "blocked")
STUCK_ACTIONS = ("reassign", "open", "cancel")
DISPATCH_STATUS = ("open", "blocked", "deferred", "done", "cancelled", "reaped", "logged")
EVENT_TYPES = ("request", "defer", "reply:done", "reply:accepted", "state:working", "state:checkout", "state:checkin",
               "assigned", "done", "dispatch", "decision", "escalate", "close", "resume", "spawn", "blocked", "cancel",
               "launch-perm", "body-open", "body-close", "wake", "wake-debounced",
               "meeting", "isolation-resolved", "isolation-conflict")   # prj1 Issue729 — 회의(prj3#Issue1290)·격리 결말
MEETING_FORMS = ("meeting", "report", "directive-unrecorded")          # fbot_event meeting payload.form (prj3#Issue1290)
_SYSTEM_EVENTS = ("launch-perm", "body-open", "body-close", "wake", "wake-debounced")
DEGRADED_KEYS = ("my_turn", "stuck", "bots_active", "teams", "activity")
FORBIDDEN_KEYS = ("session_id", "tmux_target", "icon_uri", "color", "sessions", "bodies", "lease_expires",
                  "cascade", "jobs", "timeline", "legacy")          # D7·§7 — 목록 응답 무노출

# ── 길이 상한(C4) ────────────────────────────────────────────────────────────
LIM = {"title": 64, "ask": 140, "task": 100, "detail": 90, "summary": 120, "stuck_issue": 70, "stuck_note": 80,
       "held_why": 40, "direct_issue": 60, "held_issue": 70, "option": 40}
ACTIVITY_MAX = 30
OPTIONS_MAX = 4

# 서브 엔드포인트(663_11_2) — data-contract §4
PHASES = ("dispatched", "received", "working", "reported", "closed")          # 진행 단계 5(닫힌 집합)
_PHASE_OF_EVENT = {"dispatch": 0, "assigned": 1, "state:working": 2, "defer": 3, "done": 3, "close": 4}
_CLOSED_STATUS = ("done", "cancelled", "reaped", "logged")
VIA = ("ledger", "inferred")
LEDGER_KINDS = ("dispatch", "request", "event")
ORG_SOURCES = ("central", "inherited", "override")
FLOW_NODES_MAX = 120          # §2 flow ≤ 50KB — 노드당 약 400B
LEDGER_LIMIT_DEFAULT, LEDGER_LIMIT_MAX = 50, 100
LEDGER_SINCE_DEFAULT_S = 3 * 86400
BOT_EVENTS_MAX, BOT_RECENT_MAX = 30, 10
SUB_LIM = {"issue": 120, "note": 80, "current_task": 600, "directing_issue": 120}

_STATE_ORDER = {s: i for i, s in enumerate(("working", "waiting_input", "waiting_child", "checkin", "checkout"))}   # 작업 중 카드 정렬 순

LABELS_EXTRA = {
    "role": {"chief": "총괄", "lead": "팀장", "developer": "개발", "qa": "검증", "architect": "설계",
             "release": "출고", "advisor": "자문"},
    "h_class": {h: h for h in H_CLASSES},
    "stuck_kind": {"worker_died": "워커 사망", "unconfirmed": "미확인", "blocked": "막힘"},
    # 배분 상태 한글 표기 SSOT — 화면에 상태명 상수를 두지 않는다(663_11_4, R2). 모양 글리프는 화면 몫(색·모양·글자 3중)
    "dispatch_status": {"open": "진행", "blocked": "막힘", "deferred": "보류", "done": "완료", "cancelled": "취소",
                        "reaped": "회수", "logged": "기록"},
    # 리뷰 상태·권한 한글 SSOT (663_11_3 ⓑ, R2) — fbot_review.STATES·AUTHORITIES 와 같은 집합
    "review_state": {"running": "작업 중", "ready": "검토 대기", "merging": "병합 중", "merged": "병합됨", "partial": "일부 실패",
                     "rejected": "반려됨", "reassigned": "재배분됨", "expired": "만료"},
    "authority": {"lead": "팀장", "chief": "총괄", "human": "사람"},
    "event_type": {"request": "요청", "defer": "보류", "reply:done": "답변 완료", "reply:accepted": "답변 수락",
                   "state:working": "작업 시작", "state:checkout": "퇴근", "state:checkin": "출근", "assigned": "배정",
                   "done": "완료", "dispatch": "배분", "decision": "결정", "escalate": "상신", "close": "종결",
                   "resume": "재개", "spawn": "스폰", "blocked": "막힘", "cancel": "취소", "launch-perm": "권한 기동",
                   "body-open": "몸체 열림", "body-close": "몸체 닫힘", "wake": "깨움", "wake-debounced": "깨움(합침)",
                   "meeting": "회의", "isolation-resolved": "격리 해소", "isolation-conflict": "격리 충돌"},
    # 회의 형태 한글 SSOT (prj1 Issue729) — 화면은 form 상수를 두지 않고 여기서만 읽는다(R2)
    "meeting_form": {"meeting": "협의", "report": "보고", "directive-unrecorded": "지시(미기록)"},
}
LINKS = {"bot": "/fbot-map/bot/{bot_id}.json", "flow": "/fbot-map/flow/{job_id}.json",
         "ledger": "/fbot-map/ledger.json?before={ts}&limit=50", "org": "/fbot-map/org.json?prj={prj}",
         # 격리 결과 리뷰(663_11_3 ⓑ) — 화면은 경로를 하드코딩하지 않고 이 템플릿만 쓴다
         "review": "/fbot-map/review/{job_id}.json", "review_diff": "/fbot-map/review/{job_id}/diff.json?path={path}&ctx=3",
         "reviews": "/fbot-map/reviews.json", "review_decision": "/fbot-map/review/{job_id}/decision",
         "review_session": "/fbot-map/review-session.json"}


# ── 작은 변환 함수 ───────────────────────────────────────────────────────────
def clip(s, n):
    """공백 정리 후 n자(… 포함)로 자른다."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _prj(v):
    """C8 — prj 는 항상 문자열 또는 None."""
    return None if v is None or v == "" else str(v)


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _epoch(v):
    """C2 — 시각은 epoch 초(int). ISO 문자열(v1 mq due_ts)도 받는다. 해석 실패는 0."""
    if isinstance(v, bool):
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v or "").strip()
    if not s:
        return 0
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return int(float(s))
    try:
        return int(datetime.datetime.fromisoformat(s).timestamp())     # naive = 로컬 시각
    except ValueError:
        return 0


def h_class_of(msg):
    """message 안 `[H:…]` → 닫힌 집합 10종. 중복 표기(`[H:법무] [H:법무]`)는 첫 값. 집합 밖은 None."""
    m = re.search(r"\[H:([^\]]+)\]", str(msg or ""))
    v = m.group(1).strip() if m else None
    return v if v in H_CLASSES else None


def _strip_tags(msg):
    return re.sub(r"\[컨펌\]|\[H:[^\]]+\]", "", str(msg or "")).strip()


def title_of(msg):
    """결정 건 제목 휴리스틱 — 상신 계약이 title 을 구조 필드로 주기 전까지(data-contract §5-1)."""
    s = _strip_tags(msg)
    s = re.sub(r"^\s*(수락\(총괄\)|수락|수령 확인)\s*[—:.\-]*\s*", "", s)
    s = re.sub(r"^\s*(사람 결정으로 상신\.?)\s*", "", s).strip(" —:.")
    return clip(s.split(" — ")[0], LIM["title"])


def _natural(prj):
    """None(본사) 먼저 → 숫자 → 접미 id(`9t`)."""
    if prj is None:
        return (0, 0, "")
    m = re.match(r"(\d+)(.*)", str(prj))
    return (1, int(m.group(1)), m.group(2)) if m else (2, 0, str(prj))


# ── 구획별 파생 ──────────────────────────────────────────────────────────────
def _decision_row(item, owner, now):
    msg = item.get("message") or ""
    due = _epoch(item.get("due_ts"))
    return {"id": str(item.get("id") or ""), "owner": owner, "h_class": h_class_of(msg),
            "title": title_of(msg), "ask": clip(_strip_tags(msg), LIM["ask"]), "title_source": "heuristic",
            "options": [], "status": item.get("status") if item.get("status") in DECISION_STATUS else "due",
            "due_ts": due, "overdue_s": (now - due) if due else 0, "has_result": bool(item.get("has_result"))}


def _question_row(q, now):
    body = str(q.get("body") or "")
    ts = _int(q.get("ts"))
    return {"id": str(q.get("id") or ""), "owner": q.get("asker") or "", "to_bot": q.get("to_bot") or "",
            "h_class": None, "title": clip(body.split("\n")[0], LIM["title"]), "ask": clip(body, LIM["ask"]),
            "title_source": "heuristic",
            "options": [{"label": clip(o, LIM["option"]), "recommended": False} for o in (q.get("options") or [])][:OPTIONS_MAX],
            "status": "due", "due_ts": ts, "overdue_s": max(0, now - ts) if ts else 0, "has_result": False}


def _my_turn(v1, now):
    bots = v1.get("bots") or {}
    decisions, questions, seen = [], [], set()
    for bid, b in bots.items():
        for it in b.get("decisions") or []:
            decisions.append(dict(_decision_row(it, bid, now), owner_title=_title_of_bot(bots, bid)))
        for q in (b.get("asking") or []) + (b.get("questions") or []):
            if q.get("id") not in seen:
                seen.add(q.get("id"))
                row = _question_row(q, now)
                row["owner_title"] = _title_of_bot(bots, row["owner"])
                questions.append(row)
    risk = {h: i for i, h in enumerate(_H_RISK)}
    decisions.sort(key=lambda d: (-d["overdue_s"], risk.get(d["h_class"], len(risk)), d["id"]))
    questions.sort(key=lambda d: (-d["overdue_s"], d["id"]))
    esc = [{"id": i.get("id") or "", "owner": i.get("owner") or "", "from": i.get("from") or "",
            "owner_title": _title_of_bot(bots, i.get("owner")), "from_title": _title_of_bot(bots, i.get("from")),
            "ts": _int(i.get("ts")), "summary": clip(str(i.get("body") or "").split("\n")[0], LIM["summary"])}
           for i in v1.get("inbox") or [] if i.get("escalated")]
    esc.sort(key=lambda e: -e["ts"])
    return {"decisions": decisions, "questions": questions, "escalations": esc}


def _stuck(v1):
    bots = v1.get("bots") or {}
    out = []
    for e in v1.get("dispatch") or []:
        if e.get("status") != "blocked":
            continue
        kind = e.get("blocked_by") if e.get("blocked_by") in ("worker_died", "unconfirmed") else "blocked"
        acts = ["reassign", "open", "cancel"] if kind == "worker_died" else ["open", "cancel"]
        out.append({"job": e.get("job_id") or "", "kind": kind, "src": e.get("src") or "", "dst": e.get("dst") or "",
                    "src_title": _title_of_bot(bots, e.get("src")), "dst_title": _title_of_bot(bots, e.get("dst")),
                    "issue": clip(e.get("issue"), LIM["stuck_issue"]), "note": clip(e.get("note"), LIM["stuck_note"]),
                    "ts": _int(e.get("ts")), "actions": acts})
    out.sort(key=lambda s: -s["ts"])
    return out


def _held(v1):
    bots = v1.get("bots") or {}
    return [{"job": c.get("job_id") or "", "src": c.get("src") or "", "dst": c.get("dst") or "",
             "src_title": _title_of_bot(bots, c.get("src")), "dst_title": _title_of_bot(bots, c.get("dst")),
             "issue": clip(c.get("issue"), LIM["held_issue"]), "why": clip(c.get("why"), LIM["held_why"]),
             "ts": _int(c.get("ts"))} for c in (v1.get("deadlocks") or {}).get("child_held") or []]


def _bots_active(v1):
    rows = []
    for bid, b in (v1.get("bots") or {}).items():
        if b.get("state") == "checkout":
            continue
        rows.append({"bot_id": bid, "title": b.get("title") or bid, "role": b.get("role") or "",
                     "state": b.get("state") or "", "prj": _prj(b.get("prj")), "parent": b.get("parent") or "",
                     "task": clip(b.get("current_task"), LIM["task"]), "last_active_at": _int(b.get("last_active_at")),
                     "inbox_open": _int(b.get("inbox_open")), "escalated": _int(b.get("escalated")),
                     "directing": [{"job": z.get("job") or "", "to": z.get("to") or "",
                                    "issue": clip(z.get("issue"), LIM["direct_issue"]), "ts": _int(z.get("ts"))}
                                   for z in b.get("directing") or []]})
    rows.sort(key=lambda r: (_STATE_ORDER.get(r["state"], len(STATES)), -r["last_active_at"], r["bot_id"]))
    return rows


def _team_title(scope, prj, prj_names):
    """5-3 — 프로젝트 레지스트리 이름이 우선(v1 `scopes[].title` 은 prj55·58·62 가 «본사» 로 틀림)."""
    name = (prj_names or {}).get(prj) if prj is not None else None
    return name or scope.get("title") or ("본사" if prj is None else f"prj{prj}")


def _teams(v1, prj_names):
    bots = v1.get("bots") or {}
    out = []
    for s in v1.get("scopes") or []:
        seats = [st for dp in s.get("depts") or [] for st in dp.get("seats") or []]
        prj = _prj(s.get("prj"))
        active = sum(1 for st in seats if st.get("bot_id") and (bots.get(st["bot_id"]) or {}).get("state") not in (None, "checkout"))
        out.append({"prj": prj, "title": _team_title(s, prj, prj_names),
                    "formed": bool(s.get("formed", True)), "seats": len(seats),
                    "vacant": sum(1 for st in seats if st.get("vacant")), "active": active,
                    "idle_days": s.get("idle_days"), "disbanded_at": s.get("disbanded_at")})
    out.sort(key=lambda t: (not t["formed"], -t["active"], _natural(t["prj"])))
    return out


def _activity_rows(events, bots, limit):
    """활동 행 변환 단일 지점 — 목록(`activity`)과 봇 서랍(`events`)이 같은 형태를 쓴다."""
    by_len = sorted(bots, key=len, reverse=True)

    def clean(detail):
        d = re.sub(r"fbot(?:req|disp)-[\w-]+", "", str(detail or ""))      # 내부 id 제거
        for bid in by_len:
            if bid in d:
                d = d.replace(bid, (bots[bid].get("title") or bid))
        return clip(d, LIM["detail"])

    evs = sorted(events, key=lambda e: -_int(e.get("ts")))[:limit]
    return [{"id": e.get("id") or "", "ts": _int(e.get("ts")), "bot": e.get("bot") or "",
             "bot_title": (bots.get(e.get("bot")) or {}).get("title") or e.get("bot") or "",
             "type": e.get("type") or "", "visible": (e.get("type") or "") not in _SYSTEM_EVENTS,
             "detail": clean(e.get("detail")), "ref": e.get("ref") or None,
             # prj1 Issue729 — 회의 형태(협의·보고·지시(미기록)). 회의 아닌 행은 None
             "form": (e.get("form") or "meeting") if e.get("type") == "meeting" else None} for e in evs]


def _activity(v1):
    return _activity_rows(v1.get("events") or [], v1.get("bots") or {}, ACTIVITY_MAX)


def _seq(v1):
    """원장 변경 번호(§5-7) — 이벤트·배분·인박스·질문 ts 의 최댓값. 깨진 행은 건너뛴다(구획 실패가 seq 를 막지 않게)."""
    ts = [0]
    for key in ("events", "dispatch", "inbox"):
        ts += [_int(e.get("ts")) for e in v1.get(key) or [] if isinstance(e, dict)]
    for b in (v1.get("bots") or {}).values():
        if isinstance(b, dict):
            ts += [_int(q.get("ts")) for q in (b.get("asking") or []) if isinstance(q, dict)]
    return max(ts)


def build(v1, now=None, scope=None, prj_names=None, on_error=None):
    """v1 페이로드 → v2 (순수 함수). `prj_names` = {"55": "claude"} 프로젝트 레지스트리 이름(teams.title 정정).

    부분 실패(§7): 구획(my_turn·stuck·bots_active·teams·activity) 하나가 예외여도 나머지는 그대로 주고
    그 키를 `degraded` 에 싣는다. 실패는 `on_error(key, exc)` 로 드러난다 — 삼키지 않는다."""
    v1 = v1 or {}
    now = _int(now or v1.get("generated"))
    sm = v1.get("summary") or {}
    failed = set() if v1.get("org_available", True) else {"teams"}

    def section(key, fn, empty):
        try:
            return fn()
        except Exception as e:                      # 구획 단위 격리 — 아래 degraded 로 알린다
            failed.add(key)
            if on_error:
                on_error(key, e)
            return empty

    my_turn = section("my_turn", lambda: _my_turn(v1, now), {"decisions": [], "questions": [], "escalations": []})
    stuck = section("stuck", lambda: _stuck(v1), [])
    held = section("stuck", lambda: _held(v1), [])             # held 는 stuck 구획에 흡수(§3-4)
    active = section("bots_active", lambda: _bots_active(v1), [])
    teams = section("teams", lambda: _teams(v1, prj_names), [])
    activity = section("activity", lambda: _activity(v1), [])
    events = [e for e in v1.get("events") or [] if isinstance(e, dict)]
    err = v1.get("error")
    counts = {"my_turn": len(my_turn["decisions"]) + len(my_turn["questions"]), "decisions": len(my_turn["decisions"]),
              "questions": len(my_turn["questions"]), "escalations": len(my_turn["escalations"]), "stuck": len(stuck),
              "active": len(active), "working": _int(sm.get("working")), "waiting_input": _int(sm.get("waiting_input")),
              "waiting_child": _int(sm.get("waiting_child")), "open_dispatch": _int(sm.get("open_dispatch")),
              "bots_total": len(v1.get("bots") or {}), "checked_out": _int(sm.get("checkout")),
              "seats": _int(sm.get("seats")), "vacant": _int(sm.get("vacant")), "events_24h": _int(sm.get("events_24h")),
              "events_24h_capped": len(events) >= 200}           # v1 events 상한(200) — 실제 24h 수가 아닐 수 있음
    lb = dict((v1.get("labels") or {}))
    for k, v in LABELS_EXTRA.items():
        lb[k] = dict(v)
    sc = scope or {}
    return {"schema": SCHEMA, "generated": now, "seq": _seq(v1),
            "scope": {"prj": _prj(sc.get("prj")), "root": sc.get("root") or None},
            "stale": False, "degraded": [k for k in DEGRADED_KEYS if k in failed],
            "error": ({"code": "fbot-map-failed", "message": str(err)} if err else None),
            "counts": counts, "my_turn": my_turn, "stuck": stuck, "held": held, "bots_active": active,
            "teams": teams, "activity": activity, "links": dict(LINKS), "labels": lb}


# ── 서브 엔드포인트(663_11_2) — data-contract §4. 목록에서 뺀 이력을 «요청 시» 돌려준다 ──────────────
FLOW_BYTES = 46 * 1024        # §2 flow ≤ 50KB — 봉투·root 여유를 남기고 노드를 바이트로도 자른다
LEDGER_BYTES = 54 * 1024      # §2 ledger ≤ 60KB/쪽
BOT_DIRECTING_MAX = 30        # 서랍 «맡긴 배분» — 초과분은 directing_total 로 알린다(예산 ≤ 30KB)


def _envelope(kind, v1, now):
    return {"schema": SCHEMA, "kind": kind, "generated": now, "seq": _seq(v1), "stale": False}


def _size(o):
    return len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode())


def _title_of_bot(bots, bid):
    return (bots.get(bid) or {}).get("title") or bid or ""


def _job_lookup(v1):
    """id → {ts, issue, status} — 배분(dispatch) + request·event 잡. 배분이 우선."""
    out = {}
    for j in (v1.get("jobs") or {}).values():
        if isinstance(j, dict) and j.get("id"):
            out[j["id"]] = j
    for e in v1.get("dispatch") or []:
        if isinstance(e, dict) and e.get("job_id"):
            out[e["job_id"]] = e
    return out


def _events_by_ref(v1):
    out = {}
    for e in v1.get("events") or []:
        if isinstance(e, dict) and e.get("ref"):
            out.setdefault(e["ref"], []).append((e.get("type") or "", _int(e.get("ts"))))
    return out


def _dispatch_row(e, bots, evs=()):
    """배분 행 공통 형태(§4-2) — flow 노드·ledger 행이 같이 쓴다. done_ts 는 종결 이벤트 시각(없으면 0)."""
    closed = [ts for t, ts in evs if t in ("close", "done")]
    return {"job_id": e.get("job_id") or "", "src": e.get("src") or "", "src_title": _title_of_bot(bots, e.get("src")),
            "dst": e.get("dst") or "", "dst_title": _title_of_bot(bots, e.get("dst")),
            "issue": clip(e.get("issue"), SUB_LIM["issue"]), "status": e.get("status") or "", "ts": _int(e.get("ts")),
            "done_ts": max(closed) if closed and e.get("status") in _CLOSED_STATUS else 0,
            "blocked_by": e.get("blocked_by") or "", "note": clip(e.get("note"), SUB_LIM["note"]), "role": e.get("role") or ""}


def _phase(status, evs):
    """5-6 — 진행 단계. 종결 상태는 status 가 정본, 그 밖에는 원장 이벤트의 최대 단계(상태 하한 보정), 이벤트가 없으면 status 로 축소."""
    if status in _CLOSED_STATUS:
        return "closed", "status"
    floor = 3 if status == "deferred" else 0
    ranks = [_PHASE_OF_EVENT[t] for t, _ in evs if t in _PHASE_OF_EVENT]
    if not ranks:
        return PHASES[floor], "status"
    return PHASES[max(max(ranks), floor)], "events"


def build_bot(v1, bot_id, now=None):
    """§4-1 서랍 — 정체·지금·보고 라인·몸체·맡긴 배분·받은 요청·이벤트. 없는 봇은 None(404).
    `body` 의 session_id·tmux_target 은 몸체 탭 전용이라 목록(`build`)에는 싣지 않고 여기서만 연다(D7)."""
    v1 = v1 or {}
    now = _int(now or v1.get("generated"))
    bots = v1.get("bots") or {}
    b = bots.get(bot_id)
    if not isinstance(b, dict):
        return None
    chain, seen, cur = [], set(), bot_id
    while cur and cur in bots and cur not in seen:                    # 순환 방어
        seen.add(cur)
        chain.append({"bot_id": cur, "title": _title_of_bot(bots, cur), "role": bots[cur].get("role") or ""})
        cur = bots[cur].get("parent") or ""
    chain.reverse()
    lookup = _job_lookup(v1)
    w = b.get("work") or {}
    recent = [lookup[i] for i in (w.get("received") or []) if i in lookup]
    recent.sort(key=lambda j: -_int(j.get("ts")))
    direct = b.get("directing") or []
    out = _envelope("bot", v1, now)
    out.update({
        "bot_id": bot_id, "title": b.get("title") or bot_id, "role": b.get("role") or "", "state": b.get("state") or "",
        "prj": _prj(b.get("prj")), "seat": b.get("seat") or "", "parent": b.get("parent") or "",
        "career": b.get("career") or "", "employment": b.get("employment") or "", "sessions": _int(b.get("sessions")),
        "current_task": clip(b.get("current_task"), SUB_LIM["current_task"]), "last_task": clip(b.get("last_task"), SUB_LIM["current_task"]),
        "last_active_at": _int(b.get("last_active_at")), "chain": chain,
        "body": {"session_id": b.get("session_id") or "", "tmux_target": b.get("tmux_target") or "",
                 "lease_expires": _int(b.get("lease_expires")),
                 "bodies": [{"session": x.get("session") or "", "flow": x.get("flow") or "", "state": x.get("state") or "",
                             "started_at": _int(x.get("started_at"))} for x in b.get("bodies") or [] if isinstance(x, dict)]},
        "directing": [{"job": z.get("job") or "", "to": z.get("to") or "", "to_title": z.get("to_title") or _title_of_bot(bots, z.get("to")),
                       "issue": clip(z.get("issue"), SUB_LIM["directing_issue"]), "ts": _int(z.get("ts")),
                       "status": (lookup.get(z.get("job")) or {}).get("status") or "open"} for z in direct[:BOT_DIRECTING_MAX]],
        "directing_total": len(direct),
        "work": {"received": len(w.get("received") or []), "doing": len(w.get("doing") or []),
                 "deferred": len(w.get("deferred") or []), "directed": len(w.get("directed") or []),
                 "recent": [{"id": j.get("job_id") or j.get("id") or "", "ts": _int(j.get("ts")),
                             "issue": clip(j.get("issue"), SUB_LIM["issue"]), "status": j.get("status") or ""}
                            for j in recent[:BOT_RECENT_MAX]]},
        "events": _activity_rows([e for e in v1.get("events") or [] if isinstance(e, dict) and e.get("bot") == bot_id], bots, BOT_EVENTS_MAX),
    })
    return out


def build_flow(v1, job_id, now=None, prj_names=None):
    """§4-2 흐름 체인 — 선택한 배분의 조상(뿌리까지)·자손 전부(형제 가지 제외). 없는 배분은 None(404).
    노드는 상한(개수·바이트)을 넘으면 선택 노드·가까운 조상·가까운 자손 순으로 남기고 `truncated`·`total_nodes` 로 알린다."""
    v1 = v1 or {}
    now = _int(now or v1.get("generated"))
    bots = v1.get("bots") or {}
    by = {e["job_id"]: e for e in v1.get("dispatch") or [] if isinstance(e, dict) and e.get("job_id")}
    if job_id not in by:
        return None

    def parent_of(j):
        p = by[j].get("parent")
        return p if p in by else None
    ancestors, seen, cur = [], {job_id}, parent_of(job_id)
    while cur and cur not in seen:
        ancestors.append(cur)
        seen.add(cur)
        cur = parent_of(cur)
    ancestors.reverse()                                   # 뿌리 → 선택 직전
    kids = {}
    for j in sorted(by, key=lambda j: (_int(by[j].get("ts")), j)):
        if parent_of(j):
            kids.setdefault(parent_of(j), []).append(j)
    depth = {a: i for i, a in enumerate(ancestors)}
    depth[job_id] = len(ancestors)
    desc, queue = [], [job_id]
    while queue:
        j = queue.pop(0)
        for k in kids.get(j, []):
            if k not in seen:
                seen.add(k)
                depth[k] = depth[j] + 1
                desc.append(k)
                queue.append(k)
    ordered = ancestors + [job_id] + desc
    evs = _events_by_ref(v1)

    def node(j):
        e = by[j]
        row = _dispatch_row(e, bots, evs.get(j, ()))
        phase, src = _phase(e.get("status"), evs.get(j, ()))
        par = parent_of(j)
        via = e.get("parent_via") if e.get("parent_via") in VIA else "inferred"
        row.update({"parent": par, "via": via if par else None, "phase": phase, "phase_source": src, "depth": depth[j]})
        return row
    rows = {j: node(j) for j in ordered}
    prio = [job_id] + list(reversed(ancestors))[: FLOW_NODES_MAX // 2] + desc          # 선택 → 가까운 조상 → 자손(BFS)
    keep, used = set(), 0
    for j in prio:
        sz = _size(rows[j])
        if len(keep) >= FLOW_NODES_MAX or (keep and used + sz > FLOW_BYTES):
            break
        keep.add(j)
        used += sz
    nodes = [rows[j] for j in ordered if j in keep]
    root = ancestors[0] if ancestors else job_id
    out = _envelope("flow", v1, now)
    out.update({"selected": job_id, "root": _dispatch_row(by[root], bots, evs.get(root, ())), "nodes": nodes,
                "total_nodes": len(ordered), "truncated": len(nodes) < len(ordered), "origin": None})
    return out


def _int_param(params, key, default=None, lo=None, hi=None):
    raw = params.get(key)
    if raw is None or raw == "":
        return default
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{key} 는 정수여야 함: {raw!r}")
    if lo is not None and v < lo:
        raise ValueError(f"{key} 는 {lo} 이상: {v}")
    return min(v, hi) if hi is not None else v


def build_ledger(v1, params, now=None):
    """§4-3 원장(커서 방식) — kind·status·since·before·q·limit. 잘못된 파라미터는 ValueError(400).
    쪽은 limit·바이트 예산 중 먼저 닿는 곳에서 끊되, 같은 ts 묶음은 쪼개지 않는다(`before` 가 epoch 라 쪼개면 행이 사라진다)."""
    v1 = v1 or {}
    params = params or {}
    now = _int(now or v1.get("generated"))
    bots = v1.get("bots") or {}
    kind = str(params.get("kind") or "dispatch")
    if kind not in LEDGER_KINDS:
        raise ValueError(f"kind 는 {'|'.join(LEDGER_KINDS)} 중 하나: {kind!r}")
    limit = _int_param(params, "limit", LEDGER_LIMIT_DEFAULT, lo=1, hi=LEDGER_LIMIT_MAX)
    since = _int_param(params, "since", now - LEDGER_SINCE_DEFAULT_S)
    before = _int_param(params, "before")
    status = {x.strip() for x in str(params.get("status") or "").split(",") if x.strip()}
    q = str(params.get("q") or "").strip().lower()
    evs = _events_by_ref(v1) if kind == "dispatch" else {}
    rows = []
    if kind == "dispatch":
        for e in v1.get("dispatch") or []:
            if isinstance(e, dict):
                r = _dispatch_row(e, bots, evs.get(e.get("job_id"), ()))
                r["kind"] = "dispatch"
                rows.append(r)
    else:
        for j in (v1.get("jobs") or {}).values():
            if not isinstance(j, dict) or j.get("kind") != kind:
                continue
            r = _dispatch_row({"job_id": j.get("id"), "src": j.get("owner"), "dst": j.get("dst"), "issue": j.get("issue"),
                               "status": j.get("status"), "ts": j.get("ts"), "role": j.get("role")}, bots)
            r["kind"] = kind
            r["done_ts"] = _int(j.get("done_ts"))
            if kind == "event":
                r["type"] = (j.get("payload") or {}).get("type") or ""
            rows.append(r)
    rows = [r for r in rows if r["ts"] >= since and (not status or r["status"] in status)
            and (not q or q in " ".join((r["issue"], r["src_title"], r["dst_title"], r["src"], r["dst"])).lower())]
    rows.sort(key=lambda r: (-r["ts"], r["job_id"]))
    total = len(rows)
    if before is not None:
        rows = [r for r in rows if r["ts"] < before]
    page, used = [], 0
    for r in rows:
        sz = _size(r)
        if len(page) >= limit or (page and used + sz > LEDGER_BYTES):
            break
        page.append(r)
        used += sz
    while len(page) < len(rows) and rows[len(page)]["ts"] == page[-1]["ts"]:      # 같은 ts 묶음은 한 쪽에
        page.append(rows[len(page)])
    out = _envelope("ledger", v1, now)
    out.update({"ledger_kind": kind, "rows": page, "next_before": page[-1]["ts"] if page and len(page) < len(rows) else None,
                "total": total})
    return out


def build_org(v1, prj, now=None, prj_names=None):
    """§4-4 조직 뷰 한 팀의 부서·자리. `prj` None = 본사. 없는 팀은 None(404)."""
    v1 = v1 or {}
    now = _int(now or v1.get("generated"))
    bots = v1.get("bots") or {}
    target = _prj(prj)
    sc = next((s for s in v1.get("scopes") or [] if isinstance(s, dict) and _prj(s.get("prj")) == target), None)
    if sc is None:
        return None
    out = _envelope("org", v1, now)
    out.update({"prj": target, "title": _team_title(sc, target, prj_names), "formed": bool(sc.get("formed", True)),
                "depts": [{"id": d.get("id") or "", "label": d.get("label") or "",
                           "seats": [{"addr": st.get("addr") or "", "role": st.get("role") or "", "vacant": bool(st.get("vacant")),
                                      "bot_id": st.get("bot_id") or "",
                                      "bot_title": _title_of_bot(bots, st["bot_id"]) if st.get("bot_id") else "",
                                      "state": (bots.get(st.get("bot_id")) or {}).get("state") or "",
                                      "source": st.get("source") or ""} for st in d.get("seats") or []]}
                          for d in sc.get("depts") or []]})
    return out


# ── ETag(§7) — seq 만으로는 mq 결정 추가가 304 에 가려진다 → 내용 해시, 휘발 필드는 분 단위로 굳힌다 ─────────
_VOLATILE = ("generated", "overdue_s")


def _stable(o):
    if isinstance(o, dict):
        return {k: _stable(v) for k, v in o.items() if k not in _VOLATILE}
    if isinstance(o, list):
        return [_stable(v) for v in o]
    return o


def etag_of(obj):
    """약한 ETag. `generated`·`overdue_s` 는 매 초 변해 304 를 막으므로 빼고, 분 단위(`generated // 60`)만 해시에 넣는다 —
    기한 지남 표시가 최대 1분 안에 갱신된다."""
    minute = _int(obj.get("generated")) // 60 if isinstance(obj, dict) else 0
    blob = json.dumps([minute, _stable(obj)], sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return 'W/"%s"' % hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def etag_matches(if_none_match, etag):
    """`If-None-Match`(목록·`W/`·`*`)와 ETag 가 맞는가 — 약한 비교."""
    if not if_none_match or not etag:
        return False
    inm = str(if_none_match).strip()
    if inm == "*":
        return True

    def norm(t):
        t = t.strip()
        return t[2:] if t.startswith("W/") else t
    return norm(etag) in {norm(t) for t in inm.split(",")}


# ── 검증기(계약 테스트가 부른다) ─────────────────────────────────────────────
_REQUIRED = ("schema", "generated", "seq", "scope", "stale", "degraded", "counts", "my_turn", "stuck", "held",
             "bots_active", "teams", "activity", "links", "labels")


def _walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield f"{path}.{k}", k
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _walk(v, f"{path}[{i}]")


def validate(v2):
    """계약 위반 목록(빈 리스트 = 통과). 모르는 닫힌 집합 값·길이 초과·타입 위반·금지 키를 잡는다(C2·C3·C4·C8·D7)."""
    errs = []
    if not isinstance(v2, dict):
        return ["v2 가 객체가 아님"]
    for k in _REQUIRED:
        if k not in v2:
            errs.append(f"필수 키 누락: {k}")
    if errs:
        return errs
    if v2["schema"] != SCHEMA:
        errs.append(f"schema {v2['schema']!r} != {SCHEMA!r}")
    for p, k in _walk(v2):
        if k in FORBIDDEN_KEYS:
            errs.append(f"금지 키(D7): {p}")

    def need_int(path, v):
        if isinstance(v, bool) or not isinstance(v, int):
            errs.append(f"시간/정수가 int 아님(C2): {path}={v!r}")

    def need_prj(path, v):
        if v is not None and not isinstance(v, str):
            errs.append(f"prj 가 문자열/null 아님(C8): {path}={v!r}")

    def cap(path, v, n):
        if isinstance(v, str) and len(v) > n:
            errs.append(f"길이 초과(C4) {path}: {len(v)}>{n}")

    def one_of(path, v, allowed):
        if v not in allowed:
            errs.append(f"닫힌 집합 밖(C3) {path}={v!r}")

    need_int("generated", v2["generated"])
    need_int("seq", v2["seq"])
    need_prj("scope.prj", (v2["scope"] or {}).get("prj"))
    for d in v2["degraded"]:
        one_of("degraded", d, DEGRADED_KEYS)
    err = v2.get("error")
    if err is not None and not (isinstance(err, dict) and err.get("code") and "message" in err):
        errs.append("error 형태 {code,message} 아님")

    mt = v2["my_turn"]
    for sec in ("decisions", "questions"):
        for i, d in enumerate(mt.get(sec) or []):
            p = f"my_turn.{sec}[{i}]"
            for k in ("id", "owner", "title", "ask", "options", "status", "due_ts", "overdue_s", "has_result", "h_class"):
                if k not in d:
                    errs.append(f"필수 키 누락 {p}.{k}")
            if d.get("h_class") is not None:
                one_of(p + ".h_class", d["h_class"], H_CLASSES)
            one_of(p + ".status", d.get("status"), DECISION_STATUS)
            need_int(p + ".due_ts", d.get("due_ts"))
            need_int(p + ".overdue_s", d.get("overdue_s"))
            cap(p + ".title", d.get("title"), LIM["title"])
            cap(p + ".ask", d.get("ask"), LIM["ask"])
            opts = d.get("options") or []
            if len(opts) > OPTIONS_MAX:
                errs.append(f"options {len(opts)}개 > {OPTIONS_MAX}: {p}")
            if sum(1 for o in opts if o.get("recommended")) > 1:
                errs.append(f"recommended 2개 이상: {p}")
    for i, e in enumerate(mt.get("escalations") or []):
        need_int(f"my_turn.escalations[{i}].ts", e.get("ts"))
        cap(f"my_turn.escalations[{i}].summary", e.get("summary"), LIM["summary"])

    for i, s in enumerate(v2["stuck"]):
        p = f"stuck[{i}]"
        one_of(p + ".kind", s.get("kind"), STUCK_KINDS)
        need_int(p + ".ts", s.get("ts"))
        cap(p + ".issue", s.get("issue"), LIM["stuck_issue"])
        cap(p + ".note", s.get("note"), LIM["stuck_note"])
        for a in s.get("actions") or []:
            one_of(p + ".actions", a, STUCK_ACTIONS)
    for i, h in enumerate(v2["held"]):
        need_int(f"held[{i}].ts", h.get("ts"))
        cap(f"held[{i}].why", h.get("why"), LIM["held_why"])
    for i, b in enumerate(v2["bots_active"]):
        p = f"bots_active[{i}]"
        one_of(p + ".state", b.get("state"), STATES)
        need_prj(p + ".prj", b.get("prj"))
        need_int(p + ".last_active_at", b.get("last_active_at"))
        cap(p + ".task", b.get("task"), LIM["task"])
        for z in b.get("directing") or []:
            cap(p + ".directing.issue", z.get("issue"), LIM["direct_issue"])
    for i, t in enumerate(v2["teams"]):
        need_prj(f"teams[{i}].prj", t.get("prj"))
    if len(v2["activity"]) > ACTIVITY_MAX:
        errs.append(f"activity {len(v2['activity'])}건 > {ACTIVITY_MAX}")
    for i, a in enumerate(v2["activity"]):
        p = f"activity[{i}]"
        one_of(p + ".type", a.get("type"), EVENT_TYPES)
        if a.get("form") is not None:
            one_of(p + ".form", a.get("form"), MEETING_FORMS)
        need_int(p + ".ts", a.get("ts"))
        cap(p + ".detail", a.get("detail"), LIM["detail"])
        if not isinstance(a.get("visible"), bool):
            errs.append(f"visible 이 bool 아님: {p}")
    return errs


# ── 서브 응답 검증기 ─────────────────────────────────────────────────────────
_SUB_REQUIRED = {
    "bot": ("bot_id", "title", "role", "state", "prj", "seat", "parent", "career", "employment", "sessions", "current_task",
            "last_task", "last_active_at", "chain", "body", "directing", "work", "events"),
    "flow": ("selected", "root", "nodes", "total_nodes", "truncated", "origin"),
    "ledger": ("ledger_kind", "rows", "next_before", "total"),
    "org": ("prj", "title", "formed", "depts"),
}


def validate_sub(kind, obj):
    """서브 응답 계약 위반 목록(빈 리스트 = 통과). 금지 키 검사는 없다 — 서랍 `body` 는 session_id 를 싣는 곳이다."""
    errs = []
    if kind not in _SUB_REQUIRED:
        return [f"모르는 서브 종류: {kind!r}"]
    if not isinstance(obj, dict):
        return ["응답이 객체가 아님"]
    for k in ("schema", "kind", "generated", "seq", "stale") + _SUB_REQUIRED[kind]:
        if k not in obj:
            errs.append(f"필수 키 누락: {k}")
    if errs:
        return errs
    if obj["schema"] != SCHEMA:
        errs.append(f"schema {obj['schema']!r} != {SCHEMA!r}")
    if obj["kind"] != kind:
        errs.append(f"kind {obj['kind']!r} != {kind!r}")

    def int_(path, v):
        if isinstance(v, bool) or not isinstance(v, int):
            errs.append(f"시간/정수가 int 아님(C2): {path}={v!r}")

    def prj_(path, v):
        if v is not None and not isinstance(v, str):
            errs.append(f"prj 가 문자열/null 아님(C8): {path}={v!r}")

    def cap(path, v, n):
        if isinstance(v, str) and len(v) > n:
            errs.append(f"길이 초과(C4) {path}: {len(v)}>{n}")

    def one(path, v, allowed):
        if v not in allowed:
            errs.append(f"닫힌 집합 밖(C3) {path}={v!r}")
    int_("generated", obj["generated"])
    int_("seq", obj["seq"])
    if kind == "bot":
        one("state", obj["state"], STATES)
        prj_("prj", obj["prj"])
        cap("current_task", obj["current_task"], SUB_LIM["current_task"])
        int_("last_active_at", obj["last_active_at"])
        if len(obj["events"]) > BOT_EVENTS_MAX:
            errs.append(f"events {len(obj['events'])}건 > {BOT_EVENTS_MAX}")
        for i, e in enumerate(obj["events"]):
            one(f"events[{i}].type", e.get("type"), EVENT_TYPES)
            if e.get("form") is not None:
                one(f"events[{i}].form", e.get("form"), MEETING_FORMS)
            int_(f"events[{i}].ts", e.get("ts"))
            cap(f"events[{i}].detail", e.get("detail"), LIM["detail"])
        if len(obj["work"].get("recent") or []) > BOT_RECENT_MAX:
            errs.append(f"work.recent > {BOT_RECENT_MAX}")
        for i, z in enumerate(obj["directing"]):
            cap(f"directing[{i}].issue", z.get("issue"), SUB_LIM["directing_issue"])
    elif kind == "flow":
        if len(obj["nodes"]) > FLOW_NODES_MAX:
            errs.append(f"nodes {len(obj['nodes'])}개 > {FLOW_NODES_MAX}")
        for i, n in enumerate(obj["nodes"]):
            p = f"nodes[{i}]"
            one(p + ".status", n.get("status"), DISPATCH_STATUS)
            one(p + ".phase", n.get("phase"), PHASES)
            one(p + ".via", n.get("via"), VIA + (None,))
            int_(p + ".ts", n.get("ts"))
            int_(p + ".depth", n.get("depth"))
            cap(p + ".issue", n.get("issue"), SUB_LIM["issue"])
            cap(p + ".note", n.get("note"), SUB_LIM["note"])
    elif kind == "ledger":
        one("ledger_kind", obj["ledger_kind"], LEDGER_KINDS)
        if obj["next_before"] is not None:
            int_("next_before", obj["next_before"])
        for i, r in enumerate(obj["rows"]):
            p = f"rows[{i}]"
            one(p + ".kind", r.get("kind"), LEDGER_KINDS)
            if r.get("kind") == "dispatch":
                one(p + ".status", r.get("status"), DISPATCH_STATUS)
            int_(p + ".ts", r.get("ts"))
            cap(p + ".issue", r.get("issue"), SUB_LIM["issue"])
            cap(p + ".note", r.get("note"), SUB_LIM["note"])
    else:
        prj_("prj", obj["prj"])
        for di, d in enumerate(obj["depts"]):
            for si, st in enumerate(d.get("seats") or []):
                p = f"depts[{di}].seats[{si}]"
                one(p + ".source", st.get("source"), ORG_SOURCES)
                one(p + ".state", st.get("state"), STATES + ("",))
                if not isinstance(st.get("vacant"), bool):
                    errs.append(f"vacant 가 bool 아님: {p}")
    return errs
