#!/usr/bin/env python3
# test_schedule_issue700.py — schedule 모듈 추출 회귀 테스트 (Issue700 U6 · 설계 hub-server-modules.md 2.2 U6/3.4)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. server 재노출 — 이동한 객체가 server 와 hub_schedule 에서 같은 객체 / 값 상수는 server.__getattr__ 읽기 호환
#   B. 방향 규칙 — schedule 은 server 를 import 하지 않는다(hub_core 가 아니라 html_text 와 stdlib 만)
#   C. 패치 지점 소유 — SCHEDULE_SH 는 schedule 소유(A 전략). server 본문에 맨 이름 읽기 0
#   D. 호출 시점 훅(B 전략) — _schedule_catalog 가 server._load_projects_list 를 호출 시점에 읽는다(패치 유효)
#   E. schedule.sh 호출 — 가짜 schedule.sh 로 _schedule_collect·_schedule_sh·_schedule_user_cmd·_schedule_dispatch_job·
#      _schedule_catalog·_schedule_suggest 의 인자 조립(리스트 인자·셸 미경유)·실패 경로 보존
#   F. 잡 로그 — _sched_log_label·_sched_log_run_slice·_sched_log_md(회차 경계 자르기)·_fmt_bytes
#   G. 단일 정의 — server.py 에 이동한 def 가 남아 있지 않다
#
# 이동 **전에** 먼저 써서 모듈 부재로 red 를 기록했다(Issue700 보고).
# 실행: python3 services/hub/test_schedule_issue700.py   (운영 로그 무접촉: FPM_TMP_ROOT 격리)
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="schedule-test.")
os.environ["FPM_TMP_ROOT"] = os.path.join(_TMP, "root")
os.environ.pop("SCHEDULE_SH", None)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hub_schedule as schedule  # noqa: E402  # 모듈 파일명은 hub_schedule.py — `schedule` 은 PyPI 패키지명과 겹쳐 import 가 갈릴 수 있다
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


# A. 같은 객체 / 값 상수 읽기 호환
OBJ_NAMES = [
    "_schedule_collect", "_SCHED_NAME_RE", "_schedule_sh", "_SCHED_LOG_NOISE", "_sched_log_label", "_sched_log_default_dir",
    "_sched_log_read", "_SCHED_RUN_START_RE", "_SCHED_RUN_END_RE", "_sched_log_run_slice", "_sched_log_read_scan",
    "_sched_log_find_run", "_fmt_bytes", "_sched_log_fence", "_sched_log_section", "_sched_log_body", "_sched_log_md",
    "_schedule_catalog", "_schedule_suggest", "_schedule_user_cmd", "_schedule_dispatch_job",
]
for nm in OBJ_NAMES:
    check(f"A {nm}: server 와 schedule 이 같은 객체", getattr(server, nm) is getattr(schedule, nm))
VAL_NAMES = ["SCHEDULE_SH", "_SCHED_LOG_TAIL_LINES", "_SCHED_LOG_TAIL_BYTES", "_SCHED_RUN_SCAN_BYTES"]
for nm in VAL_NAMES:
    check(f"A {nm}: server.__getattr__ 읽기 호환 = schedule 현재 값", getattr(server, nm) == getattr(schedule, nm))

# B. 방향 규칙
_src = open(os.path.join(HERE, "hub_schedule.py"), encoding="utf-8").read()
check("B hub_schedule 은 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server import)", _src, re.M))
_mods = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][\w]*)", _src, re.M))
check("B hub 형제 모듈은 html_text 만 import", {m for m in _mods if os.path.isfile(os.path.join(HERE, m + ".py"))} <= {"html_text"})

# C. 패치 지점 소유
_srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
_srv_code = re.sub(r"#.*", "", _srv)
for nm in ("SCHEDULE_SH", "_SCHED_LOG_TAIL_LINES", "_SCHED_LOG_TAIL_BYTES", "_SCHED_RUN_SCAN_BYTES"):
    check(f"C server 본문에 {nm} 맨 이름 읽기 0", not re.search(r'''(?<![\w."'])%s\b''' % re.escape(nm), _srv_code))
check("C 기본 SCHEDULE_SH 는 env SCHEDULE_SH 또는 ~/.claude/hooks/schedule.sh",
      schedule.SCHEDULE_SH == os.path.join(os.path.expanduser("~"), ".claude", "hooks", "schedule.sh"))

# E. 가짜 schedule.sh
sandbox = os.path.join(_TMP, "prj3")
os.makedirs(os.path.join(sandbox, "hooks"))
fake = os.path.join(sandbox, "hooks", "schedule.sh")
argv_log = os.path.join(_TMP, "argv.log")
STATUS = {"ok": True, "ts": 1, "events": [], "bindings": [], "runs": [{"job": "daily", "ts": "2026-11-01T00:00:00", "event": "e", "rc": 0, "detail": "pid=555"}],
          "jobs": [{"name": "daily", "desc": "설명", "steps": [{"kind": "cmd"}], "log": os.path.join(_TMP, "logs")}]}
with open(fake, "w") as fh:
    fh.write('''#!/bin/bash
echo "$@" >> "%s"
case "$1" in
  status) echo '%s' ;;
  catalog) echo '{"cmds":["a"]}' ;;
  dispatch) echo '{"result":"failed","steps":[{"n":2,"result":"failed","tail":["boom"]}]}' ;;
  user) echo "user-ok $2" ;;
  job) echo '{"ok":true,"suggest":"x"}' ;;
  bad) echo "bad" >&2; exit 3 ;;
  *) echo "nope" >&2; exit 2 ;;
esac
''' % (argv_log, json.dumps(STATUS)))
os.chmod(fake, stat.S_IRWXU)
_old_sh = schedule.SCHEDULE_SH
schedule.SCHEDULE_SH = fake
_old_load = server._load_projects_list
try:
    d = server._schedule_collect(runs=7)
    check("E 🔑 schedule.SCHEDULE_SH 패치가 _schedule_collect 에 닿는다(status --json 통과)", d.get("ok") is True and d["jobs"][0]["name"] == "daily")
    check("E status 호출 인자 = status --json --runs 7", "status --json --runs 7" in open(argv_log).read())
    ok, out = server._schedule_sh(["bad"])
    check("E _schedule_sh — rc≠0 이면 stderr 를 사유로(False)", ok is False and out == "bad")
    ok, out = server._schedule_user_cmd(["add", "--name", "x"])
    check("E _schedule_user_cmd — `user` 서브커맨드 + 리스트 인자", ok is True and out == "user-ok add" and "user add --name x" in open(argv_log).read())
    ok, msg = server._schedule_dispatch_job("daily", arg="morning")
    log_txt = open(argv_log).read()
    check("E _schedule_dispatch_job — --force --json --event hub-ui --arg 인자",
          "dispatch --job daily --event hub-ui --force --json --arg morning" in log_txt)
    check("E _schedule_dispatch_job — 실패 스텝 사유를 올린다", ok is False and "daily → failed (스텝 1 · #2 failed)" in msg and "  boom" in msg)
    # D. 훅
    check("D 훅이 세워져 있다", callable(getattr(schedule.hooks, "load_projects_list", None)))
    server._load_projects_list = lambda: [{"id": "3", "name": "claude", "path": "~/x"}, {"id": "4", "name": "nopath"}]
    cat = server._schedule_catalog()
    check("D 🔑 server._load_projects_list 패치가 _schedule_catalog 에 닿는다(projects 드롭다운)",
          cat.get("ok") is True and cat["cmds"] == ["a"] and cat["projects"] == [{"id": "3", "name": "claude", "path": os.path.expanduser("~/x")}])
    check("E _schedule_suggest — job suggest --prompt … --json", server._schedule_suggest("p").get("ok") is True
          and "job suggest --prompt p --json" in open(argv_log).read())
    # 실패 경로
    with mock.patch.object(schedule.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 8)):
        check("E _schedule_collect 타임아웃은 error 로(조용한 성공 금지)", "타임아웃" in (server._schedule_collect().get("error") or ""))
    schedule.SCHEDULE_SH = os.path.join(_TMP, "none.sh")
    miss = server._schedule_collect()
    check("E schedule.sh 부재 → ok False·error·빈 배열 4종", miss["ok"] is False and "schedule.sh 없음" in miss["error"]
          and all(miss[k] == [] for k in ("events", "jobs", "bindings", "runs")))
    check("E _schedule_user_cmd·_schedule_dispatch_job 부재 → (False, 사유)", server._schedule_user_cmd(["x"])[0] is False
          and server._schedule_dispatch_job("x")[0] is False)
    check("F _sched_log_default_dir — SCHEDULE_SH 조부모/data/schedule/log",
          server._sched_log_default_dir() == os.path.join(os.path.dirname(_TMP), "data", "schedule", "log"))
finally:
    schedule.SCHEDULE_SH = _old_sh
    server._load_projects_list = _old_load

# F. 잡 로그
check("F _sched_log_label — 잡/스텝 형식", server._sched_log_label("daily") == ("daily", None) and server._sched_log_label("daily#2") == ("daily", 2)
      and server._sched_log_label("BAD!") is None and server._sched_log_label("a#0") is None)
LINES = ["── 2026-11-01T00:00:00 e daily pid=111 ──", "old out", "── rc=0 3s ──",
         "── 2026-11-01T01:00:00 e daily pid=222 ──", "new out", "── rc=1 5s ──"]
check("F _sched_log_run_slice — pid 구간만(끝 경계 포함)", server._sched_log_run_slice(LINES, 222) == (LINES[3:], True)
      and server._sched_log_run_slice(LINES, 111) == (LINES[0:3], True) and server._sched_log_run_slice(LINES, 999) is None)
check("F _sched_log_fence — 가장 긴 백틱 + 1", server._sched_log_fence(["a ``` b"]) == "````" and server._sched_log_fence(["x"]) == "```")
check("F _fmt_bytes", [server._fmt_bytes(5), server._fmt_bytes(2048), server._fmt_bytes(3 * 1048576)] == ["5B", "2.0K", "3.0M"])
logs = os.path.join(_TMP, "logs")
os.makedirs(logs)
open(os.path.join(logs, "daily.out"), "w").write("\n".join(LINES) + "\n")
md, first = server._sched_log_md("daily", STATUS, run="222")
check("F _sched_log_md — 회차 경계로 자른 안내·이 회차만", "회차의 출력만" in md and "new out" in md and "old out" not in md and first.endswith("daily.out"))
md2, _ = server._sched_log_md("daily", STATUS)
check("F _sched_log_md — run 없으면 누적 끝부분(회차 하나만 보려면 안내)", "old out" in md2 and "new out" in md2 and "run=<pid>" in md2)
check("F _sched_log_md — 선언에 없는 잡·형식 밖 라벨은 None", server._sched_log_md("nope", STATUS) is None and server._sched_log_md("BAD!", STATUS) is None)

# G. 단일 정의
for nm in ("_schedule_collect", "_schedule_sh", "_sched_log_md", "_sched_log_label", "_schedule_catalog", "_schedule_suggest",
           "_schedule_user_cmd", "_schedule_dispatch_job", "_fmt_bytes", "_sched_log_section"):
    check(f"G server.py 에 def {nm} 없음", not re.search(r"^def %s\(" % re.escape(nm), _srv, re.M))

print(f"\n결과: PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
