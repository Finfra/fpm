#!/usr/bin/env python3
# test_topics_ui_issue726.py — hub «📡 구독» 탭·Project Map 구독 오버레이의 서버 쪽 회귀 (Issue726)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 엔진(prj3 aoa-topic.py)은 **실물**을 부르고
#   등록부·프로젝트 목록·원장만 임시 경로로 격리한다(운영 topics.yml·registry.db 무접촉).
# 검증 대상:
#   A. 등록부 有 — 토픽·구독·감사 결과를 엔진 JSON 그대로 싣고 prj 간 엣지를 만든다
#   B. 등록부 無 — ok·empty 로 «비어 있음» 을 알린다(조용한 오류 아님)
#   C. check 오류 — 감사 error 지적 + check_rc 1, 목록은 그대로 보인다
#   D. 엔진 없음 — ok:false + 사유(조용한 빈 목록 금지)
#   E. 엣지 순수 함수 — prj 채널만 선, bot·log·자기 prj·비prj 소유는 «prj 밖» 목록
#   F. 쓰기 — notify 구독 왕복 · act·dispatch 는 400 + 사람이 칠 CLI 명령 · 엔진 거부는 422 사유 그대로 · 형식 오류 400
#   G. 배선 — server 재노출·라우트 2개 · topics 는 server 를 import 하지 않는다 · 등록부 직접 쓰기 0
#
# 구현 **전에** 먼저 써서 모듈 부재로 red 를 기록했다.
# 실행: python3 plugins/fpm-core/services/hub/test_topics_ui_issue726.py
import json
import os
import re
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="topics-ui-test.")
os.environ["FPM_TMP_ROOT"] = os.path.join(_TMP, "root")
PRJ_DIR = os.path.join(_TMP, "projects")
os.makedirs(PRJ_DIR)
for n, p in (("1", "~/_git/___pm"), ("3", "~/.claude"), ("7", "~/_git/__all/cg")):
    with open(os.path.join(PRJ_DIR, n), "w") as f:
        f.write(p + "\n")
os.environ["AOA_MQ_PROJECTS_DIR"] = PRJ_DIR
os.environ["AOA_TOPIC_LEDGER"] = os.path.join(_TMP, "no-ledger.db")     # 원장 부재 — 경고만, 등록부 쓰기는 진행
os.environ["AOA_TOPIC_TODAY"] = "2026.11.05"
for k in ("FBOT_ID", "AOA_TOPIC_PY"):
    os.environ.pop(k, None)
REG = os.path.join(_TMP, "reg", "topics.yml")
os.environ["AOA_TOPIC_REGISTRY"] = REG

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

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


try:
    import topics as tp  # noqa: E402
except ImportError as e:
    print(f"  FAIL topics 모듈 import — {e}")
    print("\n결과: 0 통과 / 1 실패 (red)")
    sys.exit(1)
import server  # noqa: E402

REG_YML = """version: 1
topics:
  issue.closed:
    owner: prj3
    publisher: issue-closer-g
    desc: 이슈 종결
    default_grade: log
    max_grade: notify
    status: active
    implicit: depends
  design.changed:
    owner: prj7
    publisher: cg
    desc: 디자인 변경
    default_grade: notify
    max_grade: dispatch
    status: active
subscriptions:
  - {id: sub-20261105090000-aaaa, topic: design.changed, channel: "session:prj1", grade: notify, owner: prj1,
     created: "2026.11.05", review_by: "2027.02.03"}
  - {id: sub-20261105090000-bbbb, topic: design.changed, channel: "bot:naru", grade: log, owner: "bot:naru",
     created: "2026.11.05", review_by: "2027.02.03"}
"""


def write_reg(text):
    os.makedirs(os.path.dirname(REG), exist_ok=True)
    with open(REG, "w") as f:
        f.write(text)


# ── A. 등록부 有 ───────────────────────────────────────────────────────────
print("A. 등록부 有")
write_reg(REG_YML)
d = tp.topics_collect()
check("A ok·비어 있지 않음", d.get("ok") is True and d.get("empty") is False)
check("A 토픽 2개(엔진 topic-list 그대로)", sorted(t["name"] for t in d.get("topics", [])) == ["design.changed", "issue.closed"])
check("A 구독 2건", len(d.get("subscriptions", [])) == 2)
check("A 감사 지적 0 · check_rc 0", d.get("findings") == [] and d.get("check_rc") == 0)
edges = d.get("prj_edges") or {}
check("A 엣지 prj7 → prj1 1개", [(e["from"], e["to"], e["topic"]) for e in edges.get("edges", [])] == [("7", "1", "design.changed")])
check("A bot 채널은 prj 밖 목록", [o["channel"] for o in edges.get("outside", [])] == ["bot:naru"])

# ── B. 등록부 無 ───────────────────────────────────────────────────────────
print("B. 등록부 無")
os.remove(REG)
d = tp.topics_collect()
check("B ok·empty", d.get("ok") is True and d.get("empty") is True)
check("B 빈 목록 · 지적 0", d.get("topics") == [] and d.get("subscriptions") == [] and d.get("findings") == [])
check("B 엣지 없음", (d.get("prj_edges") or {}).get("edges") == [])

# ── C. check 오류 ─────────────────────────────────────────────────────────
print("C. check 오류")
write_reg(REG_YML + """  - {id: sub-20261105090000-cccc, topic: design.changed, channel: "session:prj99", grade: notify, owner: prj1,
     created: "2026.11.05", review_by: "2027.02.03"}
""")
d = tp.topics_collect()
check("C ok(목록은 보인다)·check_rc 1", d.get("ok") is True and d.get("check_rc") == 1)
errs = [f for f in d.get("findings", []) if f.get("level") == "error"]
check("C error 지적에 미등록 채널 prj", any("prj99" in f.get("msg", "") for f in errs))
check("C 구독 3건 그대로", len(d.get("subscriptions", [])) == 3)
check("C 미등록 prj 채널은 선을 긋지 않고 prj 밖으로", any(o["channel"] == "session:prj99" for o in d["prj_edges"]["outside"])
      and all(e["to"] != "99" for e in d["prj_edges"]["edges"]))

# ── D. 엔진 없음 ──────────────────────────────────────────────────────────
print("D. 엔진 없음")
os.environ["AOA_TOPIC_PY"] = os.path.join(_TMP, "nope", "aoa-topic.py")
d = tp.topics_collect()
check("D ok:false + 사유", d.get("ok") is False and "엔진 없음" in str(d.get("error")))
st, body = tp.topics_write({"action": "unsubscribe", "sub_id": "sub-20261105090000-aaaa"})
check("D 쓰기도 422 + 사유", st == 422 and "엔진 없음" in str(body.get("msg")))
os.environ.pop("AOA_TOPIC_PY")

# ── E. 엣지 순수 함수 ─────────────────────────────────────────────────────
print("E. 엣지 순수 함수")
T = [{"name": "a", "owner": "prj3"}, {"name": "b", "owner": "bot:x"}, {"name": "c", "owner": "prj9t"}]
S = [{"id": "s1", "topic": "a", "channel": "session:prj7", "grade": "notify"},
     {"id": "s2", "topic": "a", "channel": "dispatch:prj1", "grade": "dispatch"},
     {"id": "s3", "topic": "a", "channel": "session:prj3", "grade": "notify"},   # 자기 prj
     {"id": "s4", "topic": "a", "channel": "log", "grade": "log"},
     {"id": "s5", "topic": "b", "channel": "session:prj7", "grade": "notify"},   # 소유가 prj 아님
     {"id": "s6", "topic": "zz", "channel": "session:prj7", "grade": "notify"},  # 토픽 없음
     {"id": "s7", "topic": "c", "channel": "session:prj42a", "grade": "act"}]
r = tp.topic_prj_edges(T, S, known={"1", "3", "7", "9t", "42a"})
check("E 선 3개(3→7 · 3→1 dispatch · 9t→42a)",
      sorted((e["from"], e["to"], e["grade"]) for e in r["edges"]) == [("3", "1", "dispatch"), ("3", "7", "notify"), ("9t", "42a", "act")])
out = {o["sub"]: o["reason"] for o in r["outside"]}
check("E prj 밖 4건(자기 prj·log·비prj 소유·토픽 없음)", sorted(out) == ["s3", "s4", "s5", "s6"])
check("E 사유 문구가 서로 다르다", len(set(out.values())) == 4)
check("E known 미지정이면 형식만 본다", len(tp.topic_prj_edges(T, S)["edges"]) == 3)

# ── F. 쓰기 ───────────────────────────────────────────────────────────────
print("F. 쓰기")
write_reg(REG_YML)
st, body = tp.topics_write({"action": "subscribe", "topic": "design.changed", "channel": "session:prj3",
                            "grade": "notify", "owner": "prj3", "note": "hub 테스트"})
check(f"F notify 구독 200 + sub_id (실제 {st} {body})", st == 200 and body.get("ok") and re.match(r"^sub-\d{14}-[0-9a-f]{4}$", body.get("sub_id", "")))
new_id = body.get("sub_id")
subs = tp.topics_collect()["subscriptions"]
mine = [s for s in subs if s.get("id") == new_id]
check("F 엔진 list 에 반영 · note 보존", len(mine) == 1 and mine[0].get("note") == "hub 테스트" and mine[0].get("channel") == "session:prj3")
st, body = tp.topics_write({"action": "unsubscribe", "sub_id": new_id, "reason": "테스트 정리"})
check("F 해지 200", st == 200 and body.get("ok"))
check("F 해지 후 사라짐", all(s.get("id") != new_id for s in tp.topics_collect()["subscriptions"]))

for g in ("act", "dispatch"):
    st, body = tp.topics_write({"action": "subscribe", "topic": "design.changed", "channel": "dispatch:prj1",
                                "grade": g, "owner": "prj1", "role": "developer", "by": "fbot-lead-pm", "approved_by": "human"})
    cli = body.get("cli", "")
    check(f"F {g} → 400 + 터미널 명령", st == 400 and "aoa-topic.py subscribe" in cli and f"--grade {g}" in cli
          and "design.changed" in cli)
check("F 거부된 등급은 등록부를 바꾸지 않는다", len(tp.topics_collect()["subscriptions"]) == 2)

st, body = tp.topics_write({"action": "subscribe", "topic": "design.changed", "channel": "session:prj99",
                            "grade": "notify", "owner": "prj1"})
check(f"F 엔진 거부(미등록 prj) → 422 사유 그대로 (실제 {st})", st == 422 and "prj99" in str(body.get("msg")))
st, body = tp.topics_write({"action": "subscribe", "topic": "no.such", "channel": "session:prj1", "grade": "notify", "owner": "prj1"})
check("F 없는 토픽 → 422 엔진 사유", st == 422 and "토픽 없음" in str(body.get("msg")))
st, _ = tp.topics_write({"action": "unsubscribe", "sub_id": "sub-20261105090000-ffff"})
check("F 없는 구독 해지 → 422", st == 422)

bad = [({"action": "drop"}, "action"),
       ({"action": "subscribe", "topic": "Bad Topic", "channel": "session:prj1", "grade": "notify", "owner": "prj1"}, "topic"),
       ({"action": "subscribe", "topic": "design.changed", "channel": "session:prj1; rm -rf ~", "grade": "notify", "owner": "prj1"}, "channel"),
       ({"action": "subscribe", "topic": "design.changed", "channel": "session:prj1", "grade": "notify", "owner": "--approved-by"}, "owner"),
       ({"action": "subscribe", "topic": "design.changed", "channel": "session:prj1", "grade": "loud", "owner": "prj1"}, "grade"),
       ({"action": "subscribe", "topic": "design.changed", "channel": "session:prj1", "grade": "notify", "owner": "prj1",
         "review_days": "9999"}, "review_days"),
       ({"action": "unsubscribe", "sub_id": "--help"}, "sub_id")]
for b, what in bad:
    st, body = tp.topics_write(b)
    check(f"F 형식 오류 400 — {what}", st == 400 and body.get("ok") is False)
check("F 형식 오류도 등록부 불변", len(tp.topics_collect()["subscriptions"]) == 2)

# ── G. 배선 ───────────────────────────────────────────────────────────────
print("G. 배선")
check("G server 재노출이 같은 객체", getattr(server, "topics_collect", None) is tp.topics_collect
      and getattr(server, "topics_write", None) is tp.topics_write)
ssrc = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
check("G GET /topics-data · POST /topics-write 라우트", '"/topics-data"' in ssrc and '"/topics-write"' in ssrc)
w = re.search(r"def _handle_topics_write\(self.*?(?=\n    def )", ssrc, re.S)
check("G 쓰기 핸들러가 localhost 게이트를 거친다", bool(w) and "_ip_allowed" in w.group(0))
tsrc = open(os.path.join(HERE, "topics.py"), encoding="utf-8").read()
check("G topics 는 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server)", tsrc, re.M))
check("G 등록부 직접 쓰기 0(yaml dump·open 쓰기 없음)", not re.search(r"yaml\.(safe_)?dump|open\([^)]*['\"]w", tsrc))
check("G 셸 경유 0(shell=True 없음)", "shell=True" not in tsrc)

# ── H. 소비자 배치 — 엔진 해석·큐 폴더 전달 (Issue732) ─────────────────────
# 소비자 머신의 ~/.claude 는 플러그인 설치본이라 mcp/ 가 없다. 미러 clone 의 repo 동거본(mcp/aoa-mq/aoa-topic.py)을
# 찾아야 구독 탭이 «엔진 없음» 에 머물지 않는다(Issue428 tick 처방과 같은 축). 동거본 엔진은 자기 위치 기준으로
# 등록부를 `<repo>/data/aoa/mq/topics.yml`(작업트리 안)에 두므로 hub 큐 폴더를 AOA_MQ_DIR 로 넘겨 한 폴더로 맞춘다.
print("H. 소비자 배치")
_saved = {k: os.environ.get(k) for k in ("AOA_TOPIC_PY", "CLAUDE_DIR", "AOA_MQ_DIR")}
for _k in _saved:
    os.environ.pop(_k, None)
HOME_C = os.path.join(_TMP, "h-claude")      # 소비자 ~/.claude — mcp/ 없음
REPO_C = os.path.join(_TMP, "h-repo")        # 미러 clone — mcp/aoa-mq/ 동거본
co_eng = os.path.join(REPO_C, "mcp", "aoa-mq", "aoa-topic.py")
home_eng = os.path.join(HOME_C, "mcp", "aoa-mq", "aoa-topic.py")
os.makedirs(os.path.dirname(co_eng))
os.makedirs(os.path.dirname(home_eng))
open(co_eng, "w").write("# stub\n")
os.environ["CLAUDE_DIR"] = HOME_C
_root0 = getattr(tp, "ENGINE_REPO_ROOT", None)
tp.ENGINE_REPO_ROOT = REPO_C
check("H 홈 엔진 없음 + repo 동거본 → 동거본", tp.engine_path() == co_eng)
open(home_eng, "w").write("# stub\n")
check("H 둘 다 있으면 정본($CLAUDE_DIR) 먼저", tp.engine_path() == home_eng)
os.remove(home_eng)
os.remove(co_eng)
check("H 둘 다 없으면 정본 경로(«엔진 없음» 사유용)", tp.engine_path() == home_eng)

probe = os.path.join(_TMP, "probe-env.py")
with open(probe, "w") as f:
    f.write("import json, os\nprint(json.dumps(os.environ.get('AOA_MQ_DIR')))\n")
os.environ["AOA_TOPIC_PY"] = probe
import mq  # noqa: E402 — 큐 폴더 판정의 소유 모듈
_mq0 = mq.MQ_DIR
mq.MQ_DIR = os.path.join(_TMP, "hub-mq")
rc, out, _err = tp._cli(["topic-list"])
check("H AOA_MQ_DIR 미설정 → hub 큐 폴더(mq.MQ_DIR)를 엔진에 전달", rc == 0 and out and json.loads(out) == mq.MQ_DIR)
check("H hub 프로세스 env 는 바꾸지 않는다", "AOA_MQ_DIR" not in os.environ)
os.environ["AOA_MQ_DIR"] = os.path.join(_TMP, "explicit-mq")
rc, out, _err = tp._cli(["topic-list"])
check("H AOA_MQ_DIR 명시 → 그대로", rc == 0 and out and json.loads(out) == os.environ["AOA_MQ_DIR"])
os.environ.pop("AOA_MQ_DIR", None)
os.environ.pop("AOA_TOPIC_PY", None)

# 실물 동거본 — 이 repo 의 mcp/aoa-mq/aoa-topic.py(번들 재동기 사본)를 소비자처럼 찾아 목록을 왕복한다
_real_root = None
_d = os.path.realpath(HERE)
for _ in range(5):
    if os.path.isfile(os.path.join(_d, "mcp", "aoa-mq", "aoa-topic.py")):
        _real_root = _d
        break
    _d = os.path.dirname(_d)
check("H 이 repo 에 동거본 엔진이 실재(번들 재동기 반영)", _real_root is not None)
if _real_root:
    tp.ENGINE_REPO_ROOT = _real_root
    write_reg(REG_YML)
    d = tp.topics_collect()
    check("H 동거본 실물 엔진으로 목록 왕복(홈 엔진 없음)", d.get("ok") is True and len(d.get("subscriptions", [])) == 2
          and tp.engine_path() == os.path.join(_real_root, "mcp", "aoa-mq", "aoa-topic.py"))

mq.MQ_DIR = _mq0
if _root0 is None:
    tp.__dict__.pop("ENGINE_REPO_ROOT", None)
else:
    tp.ENGINE_REPO_ROOT = _root0
for _k, _v in _saved.items():
    if _v is None:
        os.environ.pop(_k, None)
    else:
        os.environ[_k] = _v

print(f"\n결과: {PASS} 통과 / {FAIL} 실패")
sys.exit(1 if FAIL else 0)
