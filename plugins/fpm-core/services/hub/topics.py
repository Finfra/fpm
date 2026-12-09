"""topics.py — hub «📡 구독» 탭·Project Map 구독 오버레이의 데이터 층 (Issue726)

aoa-mq 토픽 발행·구독 층(prj3#Issue1287)을 hub 에서 보고 고친다. **판정은 전부 엔진 소관**이다 —
등록부 검증·감사(check)·허가 일치·후행 해석은 `aoa-topic.py` 한 곳에 있고, 여기서 다시 만들면 두 벌이 된다.
이 모듈이 하는 일은 셋뿐이다:

  ① 엔진 CLI 를 리스트 인자로 부른다(셸 미경유) — `topic-list`·`list`·`check` 의 `--json` 을 그대로 싣는다
  ② 구독 → prj 간 엣지(토픽 소유 prj → 채널 prj)를 계산한다 — Project Map 오버레이용 순수 함수
  ③ 쓰기는 `subscribe`·`unsubscribe` 를 엔진에 넘긴다 — 등록부(topics.yml)를 직접 쓰지 않는다

hub 쓰기는 **log·notify 등급만** 연다. 엔진의 자기 승인 방어(prj3#Issue1297 ③)는 subscribe 를 부른 프로세스의
신원 env 로 `registered_by` 를 적는데, hub 엔드포인트는 localhost 누구나(AI 세션의 curl 포함) 부를 수 있다.
act·dispatch 를 열면 hub 를 거쳐 «사람 승인» 이 세탁된다 — 그래서 그 둘은 사람이 터미널에서 칠 명령만 돌려준다.
해지는 권한을 줄이는 쪽이라 연다.

방향 규칙: server 를 import 하지 않는다(server 가 이 모듈을 재노출한다).
env: `AOA_TOPIC_PY`(엔진 경로 — 기본 `$CLAUDE_DIR/mcp/aoa-mq/aoa-topic.py`, 없으면 repo 동거본 — Issue732). 등록부·프로젝트 목록
env 는 엔진이 읽는다 — 단 `AOA_MQ_DIR` 가 없으면 hub 큐 폴더를 실어 보낸다(등록부 = 큐 폴더/topics.yml).
"""
import json
import os
import re
import shlex
import subprocess
import sys

from hub_core import HUB_REPO_ROOT

# 엔진 동거본 후보의 repo 루트 (Issue732) — 단일 출처 hub_core.HUB_REPO_ROOT. 테스트는 `topics.ENGINE_REPO_ROOT` 를 바꾼다
ENGINE_REPO_ROOT = HUB_REPO_ROOT

WRITE_GRADES = ("log", "notify")            # hub 에서 쓸 수 있는 등급
GRADES = ("log", "notify", "act", "dispatch")
_PRJ = r"\d+[a-z]?"                         # 엔진 PRJ_ID 와 같은 값(9t·42a)
_TOPIC_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_BOT = r"bot:[A-Za-z0-9][A-Za-z0-9_.-]{0,40}"
_CHANNEL_RE = re.compile(rf"^(?:log|session:prj{_PRJ}|{_BOT})$")
_OWNER_RE = re.compile(rf"^(?:human|prj{_PRJ}|{_BOT})$")
_SUB_ID_RE = re.compile(r"^sub-\d{14}-[0-9a-f]{4}$")
_CHAN_PRJ_RE = re.compile(rf"^(?:session|dispatch):prj({_PRJ})$")
_OWNER_PRJ_RE = re.compile(rf"^prj({_PRJ})$")
_TEXT_MAX = 200

OUT_SELF = "같은 prj 안 구독"
OUT_CHANNEL = "prj 밖 채널(bot·log)"
OUT_OWNER = "토픽 소유가 prj 아님"
OUT_TOPIC = "토픽 없음"
OUT_UNKNOWN = "미등록 prj"
OUT_INVALID = "감사 오류 구독"


def engine_path():
    """엔진 경로 — env → 정본(`$CLAUDE_DIR`) → repo 동거본 → 정본 경로(부재 사유용) (Issue732).

    소비자 머신의 `~/.claude` 는 플러그인 설치본이라 `mcp/` 가 없다 — 정본 하나만 보면 구독 탭이 늘 «엔진 없음» 이다
    (Issue428 tick 과 같은 함정). 미러 clone 의 동거본(`<repo>/mcp/aoa-mq/aoa-topic.py`, 번들 재동기 사본)을 다음 후보로 본다.
    tick(`mq._resolve_aoa_mq_tick`)과 달리 **정본이 먼저**다 — 저작 머신의 동거본은 번들 스냅샷이라 prj3 보다 늦을 수 있고,
    자기 위치(repo) 기준으로 원장 훅을 찾아 정본과 다른 결과를 낸다.
    """
    v = os.environ.get("AOA_TOPIC_PY")
    if v:
        return os.path.expanduser(v)
    base = os.environ.get("CLAUDE_DIR") or os.path.expanduser("~/.claude")
    home = os.path.join(base, "mcp", "aoa-mq", "aoa-topic.py")
    if os.path.isfile(home):
        return home
    co = os.path.join(ENGINE_REPO_ROOT, "mcp", "aoa-mq", "aoa-topic.py")
    if os.path.isfile(co):
        return co
    # repo 루트 mcp 유닛 — ENGINE_REPO_ROOT(=plugins/fpm-core) 두 단계 위. 소비자 clone 에서만 닿는 마지막 후보(Issue776)
    top = os.path.normpath(os.path.join(ENGINE_REPO_ROOT, "..", "..", "mcp", "aoa-mq", "aoa-topic.py"))
    return top if os.path.isfile(top) else home


def _engine_env():
    """엔진 env — `AOA_MQ_DIR` 가 없으면 hub 큐 폴더(`mq.MQ_DIR`)를 싣는다 (Issue732).

    엔진은 `AOA_MQ_DIR` 가 없으면 등록부를 자기 위치 기준(`<엔진 repo>/data/aoa/mq/topics.yml`)에 둔다. 동거본을 부르면 그곳이
    미러 작업트리 안이라 hub 가 보여 주는 큐 폴더와 갈린다. 정본 배치에서는 두 값이 같아 동작이 바뀌지 않는다.
    hub 프로세스 env 는 건드리지 않는다(사본에만 싣는다).
    """
    env = dict(os.environ)
    if not env.get("AOA_MQ_DIR"):
        try:
            import mq  # 큐 폴더 판정의 소유 모듈 — 호출 시점에 읽어 테스트 패치(mq.MQ_DIR)가 닿는다
            env["AOA_MQ_DIR"] = mq.MQ_DIR
        except Exception:  # noqa: BLE001 — mq 를 못 싣으면 엔진 기본값(종전 동작)으로 둔다
            pass
    return env


def _tilde(p):
    h = os.path.expanduser("~")
    return "~" + p[len(h):] if p.startswith(h + os.sep) else p


def _cli(args, timeout=20):
    """엔진을 리스트 인자로 부른다 → (rc, stdout, stderr). 엔진 부재·타임아웃은 rc None + 사유."""
    eng = engine_path()
    if not os.path.isfile(eng):
        return None, "", "aoa-topic 엔진 없음: %s (AOA_TOPIC_PY 로 지정 가능)" % _tilde(eng)
    try:
        pr = subprocess.run([sys.executable, eng] + list(args), capture_output=True, text=True, timeout=timeout,
                            env=_engine_env())
    except subprocess.TimeoutExpired:
        return None, "", "aoa-topic %s 타임아웃(%d초)" % (args[0], timeout)
    except Exception as e:  # noqa: BLE001 — 호출 실패는 사유 1줄로 올린다
        return None, "", "aoa-topic 호출 실패: %s" % e
    return pr.returncode, (pr.stdout or "").strip(), (pr.stderr or "").strip()


def _json_cmd(args, ok_rcs=(0,)):
    """(값, rc, 오류) — rc 가 ok_rcs 밖이거나 JSON 이 깨지면 값 None + 사유."""
    rc, out, err = _cli(args)
    if rc is None:
        return None, rc, err
    if rc not in ok_rcs:
        return None, rc, "aoa-topic %s rc=%s: %s" % (args[0], rc, err or out or "(출력 없음)")
    try:
        return json.loads(out or "[]"), rc, ""
    except ValueError as e:
        return None, rc, "aoa-topic %s JSON 깨짐: %s" % (args[0], e)


def _chan_prj(ch):
    m = _CHAN_PRJ_RE.match(str(ch or ""))
    return m.group(1) if m else None


def topic_prj_edges(topics, subs, known=None, invalid=()):
    """구독 → prj 간 엣지. 순수 함수.

    명시 구독 1건 = 토픽 소유 prj(발행) → 채널 prj(수신) 선 1개. 선을 그을 수 없는 구독은 `outside` 에 사유와 함께 둔다
    (bot·log 채널 · 같은 prj · 소유가 prj 아님 · 토픽 없음 · 미등록 prj · 감사 오류). `known` 은 등록 prj 번호 집합(None 이면
    형식만 본다), `invalid` 는 감사 error 가 걸린 구독 id — 엔진이 이미 틀렸다고 한 것을 선으로 그리지 않는다.
    """
    owner = {t.get("name"): t.get("owner") for t in (topics or []) if isinstance(t, dict)}
    invalid = set(invalid or ())
    edges, outside = [], []
    for s in subs or []:
        if not isinstance(s, dict):
            continue
        base = {"sub": s.get("id"), "topic": s.get("topic"), "channel": s.get("channel"), "grade": s.get("grade")}

        def away(reason):
            outside.append(dict(base, reason=reason))

        if s.get("topic") not in owner:
            away(OUT_TOPIC); continue
        if s.get("id") in invalid:
            away(OUT_INVALID); continue
        to = _chan_prj(s.get("channel"))
        if to is None:
            away(OUT_CHANNEL); continue
        m = _OWNER_PRJ_RE.match(str(owner[s["topic"]] or ""))
        if not m:
            away(OUT_OWNER); continue
        frm = m.group(1)
        if known is not None and (frm not in known or to not in known):
            away(OUT_UNKNOWN); continue
        if frm == to:
            away(OUT_SELF); continue
        edges.append(dict(base, **{"from": frm, "to": to}))
    return {"edges": edges, "outside": outside}


def topics_collect():
    """`GET /topics-data` — 토픽·구독·감사 결과 + prj 엣지. 실패는 ok:false + 사유(조용한 빈 목록 금지)."""
    res = {"ok": False, "error": "", "empty": True, "engine": _tilde(engine_path()), "write_grades": list(WRITE_GRADES),
           "topics": [], "subscriptions": [], "findings": [], "check_rc": None, "prj_edges": {"edges": [], "outside": []}}
    topics, _, err = _json_cmd(["topic-list", "--json"])
    if topics is None:
        res["error"] = err; return res
    subs, _, err = _json_cmd(["list", "--json"])
    if subs is None:
        res["error"] = err; return res
    fs, crc, err = _json_cmd(["check", "--json"], ok_rcs=(0, 1))       # rc 1 = 감사 error 있음(정상 응답)
    if fs is None:
        res["error"] = err; return res
    bad = {str(f.get("target", ""))[4:] for f in fs if f.get("level") == "error" and str(f.get("target", "")).startswith("sub:")}
    res.update(ok=True, empty=not topics and not subs, topics=topics, subscriptions=subs, findings=fs, check_rc=crc,
               prj_edges=topic_prj_edges(topics, subs, invalid=bad))
    return res


def _text(v):
    s = str(v or "").strip()
    return s if len(s) <= _TEXT_MAX and "\n" not in s and "\r" not in s else None


def cli_hint(body):
    """act·dispatch 구독을 사람이 터미널에서 칠 명령 1줄(값은 shlex.quote)."""
    q = shlex.quote
    parts = ["python3", _tilde(engine_path()), "subscribe", q(str(body.get("topic") or "<토픽>")),
             "--channel", q(str(body.get("channel") or "<채널>")), "--owner", q(str(body.get("owner") or "<소유>")),
             "--grade", q(str(body.get("grade"))), "--approved-by", q(str(body.get("approved_by") or "human"))]
    for k in ("role", "by", "note"):
        if body.get(k):
            parts += ["--" + k, q(str(body[k]))]
    return " ".join(parts)


def _bad(msg):
    return 400, {"ok": False, "msg": msg}


def _run_write(args):
    rc, out, err = _cli(args)
    if rc is None:
        return 422, {"ok": False, "msg": err}
    if rc != 0:
        # 사유는 엔진이 사람이 읽을 문장으로 준다 — 가공하지 않고 그대로 올린다
        return 422, {"ok": False, "msg": err or out or "rc=%s (출력 없음)" % rc}
    warn = "\n".join(x for x in err.splitlines() if x.strip()) if err else ""
    return 200, {"ok": True, "out": out, "warn": warn}


def topics_write(body):
    """`POST /topics-write` → (HTTP 상태, 응답). 형식만 본다 — 의미 검증(토픽 실재·채널 prj 등록·상한)은 엔진."""
    body = body if isinstance(body, dict) else {}
    action = str(body.get("action") or "").strip()
    if action == "unsubscribe":
        sid = str(body.get("sub_id") or "").strip()
        if not _SUB_ID_RE.match(sid):
            return _bad("sub_id 형식은 sub-YYYYmmddHHMMSS-xxxx 이다: %r" % sid)
        reason = _text(body.get("reason"))
        if reason is None:
            return _bad("reason 은 한 줄 %d자 이내" % _TEXT_MAX)
        st, r = _run_write(["unsubscribe", sid] + (["--reason=" + reason] if reason else []))
        if st == 200:
            r["msg"] = "해지: %s" % sid
        return st, r
    if action != "subscribe":
        return _bad("action 은 subscribe|unsubscribe 이다")

    grade = str(body.get("grade") or "").strip()
    if grade not in GRADES:
        return _bad("grade 는 %s 중 하나: %r" % ("·".join(GRADES), grade))
    if grade not in WRITE_GRADES:
        return 400, {"ok": False, "cli": cli_hint(dict(body, grade=grade)),
                     "msg": "%s 등급은 승인 기록이 필요해 hub 에서 쓰지 않는다 — 터미널에서 사람이 아래 명령을 실행한다" % grade}
    topic = str(body.get("topic") or "").strip()
    if not _TOPIC_RE.match(topic):
        return _bad("topic 은 소문자·숫자·.-_ 만(80자 이내): %r" % topic)
    channel = str(body.get("channel") or "").strip()
    if not _CHANNEL_RE.match(channel):
        return _bad("channel 은 session:prj<N> · bot:<id> · log 이다: %r" % channel)
    owner = str(body.get("owner") or "").strip()
    if not _OWNER_RE.match(owner):
        return _bad("owner 는 prj<N> · bot:<id> · human 이다: %r" % owner)
    note = _text(body.get("note"))
    if note is None:
        return _bad("note 는 한 줄 %d자 이내" % _TEXT_MAX)
    args = ["subscribe", topic, "--channel=" + channel, "--owner=" + owner, "--grade=" + grade]
    rd = body.get("review_days")
    if rd not in (None, ""):
        try:
            rd = int(rd)
        except (TypeError, ValueError):
            return _bad("review_days 는 정수: %r" % rd)
        if not 1 <= rd <= 365:
            return _bad("review_days 는 1~365: %d" % rd)
        args.append("--review-days=%d" % rd)
    if note:
        args.append("--note=" + note)
    st, r = _run_write(args)
    if st == 200:
        r["sub_id"] = (r.get("out") or "").splitlines()[-1].strip() if r.get("out") else ""
        r["msg"] = "구독 추가: %s → %s [%s] (%s)" % (topic, channel, grade, r["sub_id"])
    return st, r
