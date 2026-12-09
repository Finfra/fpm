#!/usr/bin/env python3
# test_mq_issue700.py — mq 모듈 추출 회귀 테스트 (Issue700 U5 · 설계 hub-server-modules.md 2.2 U5/3.4)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. server 재노출 — 이동한 객체가 server 와 mq 에서 같은 객체 / 값 상수는 server.__getattr__ 읽기 호환
#   B. 방향 규칙 — mq 는 server 를 import 하지 않는다(hub_core·html_text 와 stdlib 만)
#   C. 패치 지점 소유 — MQ_DIR·AOA_MQ_TICK·_MQ_CLASS_PATHS 는 mq 소유(A 전략). server 본문에 맨 이름 읽기 0
#   D. 호출 시점 훅(B 전략) — server 에 남은 이름(_registered_project_entries·_load_projects_list·_transcript_cwd·_session_open_mode)을
#      mq 가 server 이름 그대로 호출 시점에 조회한다 → `server.X = …` 패치가 여전히 효과를 낸다(거짓 green 방지)
#   E. 수집·문서 — _mq_collect(MQ_DIR 패치) · _mq_find_item · _mq_item_md · _mq_message_md 보존
#   F. tick — _resolve_aoa_mq_tick 우선순위 · _mq_run_tick_consume 이 실제로 tick 을 1회 태워 접수 파일 소비를 판정 ·
#      락 상태/고아 락 회수 · _mq_progress_cmd 순수 판정
#   G. 단일 정의 — server.py 에 이동한 def 가 남아 있지 않다
#
# 이동 **전에** 먼저 써서 모듈 부재로 red 를 기록했다(Issue700 보고).
# 실행: python3 services/hub/test_mq_issue700.py   (운영 로그 무접촉: FPM_TMP_ROOT 격리)
import json
import os
import re
import stat
import sys
import tempfile
import shutil
import threading
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="mq-test.")
os.environ["FPM_TMP_ROOT"] = os.path.join(_TMP, "root")
os.environ.pop("AOA_MQ_TICK", None)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mq  # noqa: E402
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


# A. 같은 객체 (함수·정규식·락·dict) / 값 상수는 읽기 호환
OBJ_NAMES = [
    "_mq_read_dir", "_mq_policy", "_mq_wip_stale_hours", "_MQ_WIP_FMTS", "_mq_wip_age", "_mq_claimed_session",
    "_claimed_with_view", "_session_view_url", "_MQ_CLASS_MOD", "_MQ_CLASS_LOCK", "_mq_classifier", "_mq_collect",
    "_MQ_DOC_ID_RE", "_MQ_TAGS_RE", "_MQ_ENUM_RE", "_MQ_ENUM_INLINE_RE", "_MQ_SENT_RE", "_MQ_CIRCLED", "_MQ_MD_ESC_RE",
    "_MQ_INLINE_RE", "_MQ_HUB_DOC_RE", "_mq_find_item", "_mq_md_esc", "_mq_md_inline", "_mq_tags", "_mq_chips",
    "_mq_split_inline_enum", "_mq_split_circled", "_mq_message_md", "_mq_ts", "_MQ_BALL", "_mq_ball", "_mq_item_md",
    "_mq_source_cwd", "_mq_enqueue_job", "_resolve_aoa_mq_tick", "_mq_progress_helper", "_MQ_RECHECK_RE", "_MQ_BY_HUMAN",
    "_mq_progress_cmd", "_mq_first_line", "_mq_launch_after_start", "_mq_target", "_mq_tick_alive", "_mq_lock_state",
    "_mq_reap_orphan_lock", "_mq_run_tick_consume",
]
for nm in OBJ_NAMES:
    check(f"A {nm}: server 와 mq 가 같은 객체", getattr(server, nm) is getattr(mq, nm))
VAL_NAMES = ["MQ_DIR", "MQ_DONE_LIMIT", "_MQ_CLASS_PATHS", "AOA_MQ_ENQUEUE", "AOA_MQ_TICK", "_MQ_LOCK"]
for nm in VAL_NAMES:
    check(f"A {nm}: server.__getattr__ 읽기 호환 = mq 현재 값", getattr(server, nm) == getattr(mq, nm))

# B. 방향 규칙
_src = open(os.path.join(HERE, "mq.py"), encoding="utf-8").read()
check("B mq 는 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server import)", _src, re.M))
_mods = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][\w]*)", _src, re.M))
check("B hub 형제 모듈은 hub_core·html_text 만 import",
      {m for m in _mods if os.path.isfile(os.path.join(HERE, m + ".py"))} <= {"hub_core", "html_text"})

# C. 패치 지점 소유 — server 본문에 값 상수 맨 이름 읽기가 남으면 `mq.X = …` 패치가 효과를 잃는다
_srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
_srv_code = re.sub(r"#.*", "", _srv)
for nm in ("MQ_DIR", "MQ_DONE_LIMIT", "AOA_MQ_TICK", "AOA_MQ_ENQUEUE", "_MQ_LOCK"):
    check(f"C server 본문에 {nm} 맨 이름 읽기 0",
          not re.search(r'''(?<![\w."'])%s\b''' % re.escape(nm), _srv_code))
check("C 기본 MQ_DIR 은 env AOA_MQ_DIR 또는 ~/.claude/data/aoa/mq",
      mq.MQ_DIR == (os.environ.get("AOA_MQ_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "data", "aoa", "mq")))
check("C _MQ_LOCK 은 MQ_DIR 아래 .tick.lock", mq._MQ_LOCK == os.path.join(mq.MQ_DIR, ".tick.lock"))

# D. 호출 시점 훅 — server 이름 패치가 mq 함수에 닿는다
check("D 훅 4종이 세워져 있다",
      all(callable(getattr(mq.hooks, k, None)) for k in
          ("registered_project_entries", "load_projects_list", "transcript_cwd", "session_open_mode")))
qdir = tempfile.mkdtemp(prefix="mq-q.")
for sub in ("queue", "queue_done"):
    os.makedirs(os.path.join(qdir, sub))
ITEMS = [
    {"id": "20261101-000001-001", "status": "pending", "type": "scheduled", "message": "[컨펌] prj60 x",
     "source": "bot@.claude", "subject_prj": "prj60", "claimed_by": "session:abcdef12-0000"},
    {"id": "20261101-000002-001", "status": "in_progress", "type": "scheduled", "message": "작업 — ① a ② b",
     "source": "claude@fSnippet", "started_at": "2026-11-01T00:00:00", "needs_human": ["x"]},
]
for it in ITEMS:
    with open(os.path.join(qdir, "queue", it["id"] + ".json"), "w", encoding="utf-8") as fh:
        json.dump(it, fh, ensure_ascii=False)
with open(os.path.join(qdir, "queue_done", "20261031-000009-001.json"), "w", encoding="utf-8") as fh:
    json.dump({"id": "20261031-000009-001", "status": "done", "message": "m"}, fh)
with open(os.path.join(qdir, "queue", "broken.json"), "w") as fh:
    fh.write("{not json")

_old = {k: getattr(server, k) for k in ("_registered_project_entries", "_load_projects_list", "_transcript_cwd", "_session_open_mode")}
_old_dir = mq.MQ_DIR
mq.MQ_DIR = qdir
try:
    server._registered_project_entries = lambda: [("60", "/x/_git/lecture-kit")]
    server._transcript_cwd = lambda sid: "/x/_git/lecture-kit"
    server._session_open_mode = lambda sid: ("vscode", True)
    d = server._mq_collect()
    got = {it["id"]: it for it in d["items"]}
    a = got["20261101-000001-001"]
    check("D 🔑 server._registered_project_entries 패치가 _mq_collect 에 닿는다(_subject_label)",
          a.get("_subject_label") == "prj60 · lecture-kit")
    check("D 🔑 server._transcript_cwd·_session_open_mode 패치가 _mq_claimed_session 에 닿는다",
          (a.get("_claimed_session") or {}).get("cwd") == "/x/_git/lecture-kit" and (a.get("_claimed_session") or {}).get("can_open") is True)
    # E. 수집
    check("E mq.MQ_DIR 패치가 _mq_collect 에 닿는다(open 3 = 2 + 깨진 파일 제외, done 1)",
          d["open_count"] == 2 and d["done_count"] == 1)
    check("E 깨진 JSON 은 error 로 올린다(조용한 0 금지)", d["ok"] is False and "파싱 실패" in (d["error"] or ""))
    check("E in_progress 경과 필드(_wip_age_sec·_wip_basis)", got["20261101-000002-001"].get("_wip_basis") == "started_at"
          and isinstance(got["20261101-000002-001"].get("_wip_age_sec"), int))
    check("E 응답 키 계약(mq_dir·wip_stale_hours·ts·*_count)",
          all(k in d for k in ("mq_dir", "wip_stale_hours", "ts", "action_count", "reserved_count", "wait_count", "items")))
    item, fp = server._mq_find_item("20261101-000002-001")
    check("E _mq_find_item — mq.MQ_DIR 아래 파일·버킷", item and item["_bucket"] == "queue" and fp.startswith(qdir))
    try:
        server._mq_find_item("../etc")
        check("E 경로 탈출 id 는 ValueError", False)
    except ValueError:
        check("E 경로 탈출 id 는 ValueError", True)
    check("E 없는 id 는 (None, None)", server._mq_find_item("20250101-000000-000") == (None, None))
    md = server._mq_item_md(item, target={"target": "prj3", "cwd": "/x", "via": "t"})
    check("E _mq_item_md — 머리·내용 항목·사람 몫·정보 표", md.startswith("---\ntitle: 📮 ") and "## 🙋 사람 몫" in md and "| 대상 prj |" in md
          and "[📮 큐 목록](/mq)" in md)
    title, body = server._mq_message_md("[태그] 제목 — 요약\n1) a\n2) b", "id1")
    check("E _mq_message_md 제목·요약·번호 항목", title == "제목" and "요약" in body and "## 항목 (2)" in body and "1. a\n2. b" in body)
    server._load_projects_list = lambda: [{"path": "/x/_git/lecture-kit"}]
    check("D 🔑 server._load_projects_list 패치가 _mq_source_cwd 에 닿는다",
          server._mq_source_cwd("claude@lecture-kit (역할)") == "/x/_git/lecture-kit" and server._mq_source_cwd("nope") == "")
    # policy
    with open(os.path.join(qdir, "policy.yml"), "w") as fh:
        fh.write("wip_stale_hours: 9 # c\n")
    check("E _mq_policy·_mq_wip_stale_hours 가 mq.MQ_DIR/policy.yml 을 읽는다", mq._mq_policy("wip_stale_hours") == "9"
          and server._mq_wip_stale_hours() == 9)
finally:
    mq.MQ_DIR = _old_dir
    for k, v in _old.items():
        setattr(server, k, v)

# F. tick
with mock.patch.dict(os.environ, {"AOA_MQ_TICK": "/x/tick.sh"}):
    check("F _resolve_aoa_mq_tick — env 우선", mq._resolve_aoa_mq_tick() == "/x/tick.sh")
os.environ.pop("AOA_MQ_TICK", None)
check("F _resolve_aoa_mq_tick — env 없으면 repo 동거본 → 홈 폴백(문자열)", mq._resolve_aoa_mq_tick().endswith("aoa-mq-tick.sh"))
fake = os.path.join(_TMP, "fake-tick.sh")
marker = os.path.join(_TMP, "tick-ran")
with open(fake, "w") as fh:
    # 접수 파일(마지막 인자 아님)은 env 로 받는다 — tick 은 액션을 처리한 뒤에만 inbox 파일을 지운다
    fh.write('#!/bin/bash\necho "$@" >> "%s"\nrm -f "$FAKE_INBOX_FILE"\n' % marker)
os.chmod(fake, stat.S_IRWXU)
inbox = os.path.join(_TMP, "inbox-1.json")
open(inbox, "w").write("[]")
_old_tick = mq.AOA_MQ_TICK
mq.AOA_MQ_TICK = fake
try:
    with mock.patch.dict(os.environ, {"FAKE_INBOX_FILE": inbox}):
        consumed, note, pid = server._mq_run_tick_consume(inbox, timeout=8)
    check("F 🔑 tick 이 실제로 1회 돌았다(--consume-only 인자 기록)", os.path.isfile(marker) and "--consume-only" in open(marker).read())
    check("F _mq_run_tick_consume — 접수 파일이 사라지면 consumed", consumed is True and note == "" and isinstance(pid, int))
    open(inbox, "w").write("[]")
    consumed2, _, _ = server._mq_run_tick_consume(inbox, timeout=8)   # FAKE_INBOX_FILE 없음 → 파일이 안 지워진다 = 소비 아님
    check("F 종료코드 0 이어도 접수 파일이 남으면 consumed False(종료코드 판정 금지)", consumed2 is False)
    check("F _mq_progress_helper — helper 파일 없으면 빈 문자열", mq._mq_progress_helper() == "")
    open(os.path.join(_TMP, "aoa-mq-progress.sh"), "w").write("#!/bin/bash\n")
    check("F _mq_progress_helper — tick 과 같은 자리의 형제 파일", mq._mq_progress_helper() == os.path.join(_TMP, "aoa-mq-progress.sh"))
finally:
    mq.AOA_MQ_TICK = _old_tick
mq.AOA_MQ_TICK = os.path.join(_TMP, "no-such-tick.sh")
try:
    ok, note, pid = server._mq_run_tick_consume(inbox, timeout=2)
    check("F tick 스크립트가 없어도 예외 없이 소비 판정(bash 가 rc≠0 으로 끝남)", ok is False)
finally:
    mq.AOA_MQ_TICK = _old_tick

lockdir = os.path.join(_TMP, ".tick.lock")
_old_lock = mq._MQ_LOCK
mq._MQ_LOCK = lockdir
try:
    check("F 락 없음 → held False", server._mq_lock_state() == {"held": False})
    os.makedirs(lockdir)
    with mock.patch.object(mq, "_mq_tick_alive", return_value=False):
        st = server._mq_lock_state()
        check("F 고아 락 → held·alive False", st["held"] is True and st["alive"] is False and st["age_sec"] >= 0)
        check("F 고아 락 회수(rmdir)", server._mq_reap_orphan_lock().startswith("고아 락 제거됨") and not os.path.isdir(lockdir))
    os.makedirs(lockdir)
    with mock.patch.object(mq, "_mq_tick_alive", return_value=True):
        check("F 살아 있는 tick 이 있으면 락을 두었다", "살아 있어 두었다" in server._mq_reap_orphan_lock() and os.path.isdir(lockdir))
finally:
    mq._MQ_LOCK = _old_lock

cmd, err = server._mq_progress_cmd("H", {"op": "resume", "id": "20261101-000001-001"})
check("F _mq_progress_cmd resume", err is None and cmd[:4] == ["/bin/bash", "H", "resume", "20261101-000001-001"] and "human:/mq" in cmd)
check("F _mq_progress_cmd wait 는 for 필수·recheck 형식 검사",
      server._mq_progress_cmd("H", {"op": "wait", "id": "a1", "for": ""})[1] and server._mq_progress_cmd("H", {"op": "wait", "id": "a1", "for": "w", "recheck": "zz"})[1]
      and server._mq_progress_cmd("H", {"op": "wait", "id": "a1", "for": "w", "recheck": "+2d"})[0][-2:] == ["--recheck", "+2d"])
check("F _mq_progress_cmd 허용 밖 op·id 형식 거부", server._mq_progress_cmd("H", {"op": "rm", "id": "a1"})[1] and server._mq_progress_cmd("H", {"op": "resume", "id": "../x"})[1])
check("F _mq_launch_after_start — 미소비면 launch 미룸", server._mq_launch_after_start("a1", False)["launched"] is False)
check("F _mq_launch_after_start — rc 3 은 거부 사유", server._mq_launch_after_start(
    "a1", True, helper="H", run=lambda *a, **k: mock.Mock(returncode=3, stdout="", stderr="쿨다운\n"))["reason"] == "쿨다운")
ok, msg = server._mq_enqueue_job("x", "+1d")   # AOA_MQ_ENQUEUE 부재/존재 어느 쪽이든 (bool, str) 계약
check("F _mq_enqueue_job 은 (bool, str) 계약", isinstance(ok, bool) and isinstance(msg, str))

# 세션 뷰 URL — hub_core 의 projects 를 읽는다(같은 컨테이너)
h = hub_core.cwd_hash("/x/y")
with hub_core.projects_lock:
    hub_core.projects[h] = {"cwd": "/x/y", "token": "tok"}
try:
    check("F _session_view_url — 등록 프로젝트 토큰", server._session_view_url("/x/y/z", "s1") == f"/s/{h}/s1?token=tok")
    check("F _session_view_url — 미등록은 None", server._session_view_url("/nope", "s1") is None)
finally:
    with hub_core.projects_lock:
        hub_core.projects.pop(h, None)

# G. 단일 정의
for nm in ("_mq_collect", "_mq_read_dir", "_mq_item_md", "_mq_run_tick_consume", "_resolve_aoa_mq_tick", "_session_view_url",
           "_claimed_with_view", "_mq_claimed_session", "_mq_enqueue_job", "_mq_source_cwd"):
    check(f"G server.py 에 def {nm} 없음", not re.search(r"^def %s\(" % re.escape(nm), _srv, re.M))
_core = open(os.path.join(HERE, "..", "..", "..", "..", "tdd", "cases", "core.yml"), encoding="utf-8").read()
check("G tdd core.yml hub-tick-resolvable 은 hub 비-테스트 모듈 전체에서 def 를 찾는다", "def _resolve_aoa_mq_tick" in _core)

shutil.rmtree(qdir, ignore_errors=True)
print(f"\n결과: PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
