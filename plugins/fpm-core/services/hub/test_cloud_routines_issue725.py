#!/usr/bin/env python3
# test_cloud_routines_issue725.py — hub 스케줄 탭 «☁️ Cloud 루틴» 읽기 전용 구획 회귀 (Issue725)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. 스냅샷 有 — 정규화(필요한 키만·계정 uuid/프롬프트 전문 제외)·트리거 종류·비활성 루틴의 다음 실행 숨김·링크
#   B. 스냅샷 無 — state=missing + 사유 + 갱신 방법(조용한 빈 목록 금지)
#   C. 스냅샷 손상 — state=corrupt + 사유(JSON 깨짐·구조 이상)
#   D. 낡음 — captured_at 이 24h 보다 오래되면 state=stale 이되 목록은 그대로 보인다
#   E. ingest — RemoteTrigger list 원본 → 원자적 저장 / 입력이 깨졌으면 기존 스냅샷을 덮지 않는다
#   F. 읽기 전용 — 화면 구획에 버튼·onclick 없음, 발화(/fire·run)·mq 생성 경로 0, server 에 GET /cloud-routines 만
#   G. 재노출·방향 규칙 — server 와 hub_schedule 이 같은 객체 / hub_schedule 은 server 를 import 하지 않는다
#
# 구현 **전에** 먼저 써서 함수 부재로 red 를 기록했다.
# 실행: python3 plugins/fpm-core/services/hub/test_cloud_routines_issue725.py   (운영 상태 무접촉: FPM_TMP_ROOT 격리)
import json
import os
import re
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="cloudrt-test.")
os.environ["FPM_TMP_ROOT"] = os.path.join(_TMP, "root")
os.environ.pop("CLOUD_ROUTINES_SNAPSHOT", None)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hub_schedule as hs  # noqa: E402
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


NOW = 1_793_800_000          # 고정 시계 (2026-11-04 무렵)
SNAP = os.path.join(_TMP, "snap", "cloud-routines.json")
os.environ["CLOUD_ROUTINES_SNAPSHOT"] = SNAP


def raw_list():
    """RemoteTrigger list 실측 형태(2026-11-04) — 계정 uuid·프롬프트 전문이 섞여 있다."""
    return {"data": [
        {"id": "trig_ONCE", "name": "Re-check PR #10", "enabled": False, "cron_expression": "",
         "run_once_at": "2026-11-04T01:28:00Z", "next_run_at": "2026-11-05T01:28:24Z", "ended_reason": "run_once_fired",
         "api_token_hint": "", "created_kind": "reminder", "creator": {"account_uuid": "SECRET-UUID"},
         "derived_state": {"prompt": "SECRET-PROMPT-BODY " * 20},
         "last_fired_at": "2026-11-04T01:28:25Z",
         "last_run": {"status": "ROUTINE_RUN_STATUS_SUCCEEDED", "fired_at": "2026-11-04T01:28:25Z",
                      "finished_at": "2026-11-04T01:28:25Z", "session_id": "cse_AAA", "failure_reason": "ROUTINE_RUN_FAILURE_REASON_UNSPECIFIED"},
         "persistent_session_id": "session_AAA"},
        {"id": "trig_CRON", "name": "Daily digest", "enabled": True, "cron_expression": "0 9 * * *",
         "run_once_at": None, "next_run_at": "2026-11-05T00:00:00Z", "ended_reason": "", "api_token_hint": "",
         "created_kind": "", "creator": {"account_uuid": "SECRET-UUID"}, "derived_state": {"prompt": "p"},
         "last_run": {"status": "ROUTINE_RUN_STATUS_FAILED", "fired_at": "2026-11-04T00:00:00Z", "finished_at": "2026-11-04T00:01:00Z",
                      "session_id": "cse_BBB", "failure_reason": "ROUTINE_RUN_FAILURE_REASON_CLONE"}},
        {"id": "trig_API", "name": "API hook", "enabled": True, "cron_expression": "", "run_once_at": None,
         "api_token_hint": "…abcd", "next_run_at": None, "derived_state": {}},
    ], "has_more": False}


# ── A. 스냅샷 有 ──────────────────────────────────────────────
ok, msg = hs._cloud_routines_ingest(json.dumps(raw_list()), now=NOW)
check("E ingest 성공 + 메시지에 건수", ok is True and "3" in msg)
check("E ingest 가 지정 경로(env)에 원자적으로 저장 — 임시파일 잔존 0",
      os.path.isfile(SNAP) and not [f for f in os.listdir(os.path.dirname(SNAP)) if f != "cloud-routines.json"])
txt = open(SNAP, encoding="utf-8").read()
check("A 스냅샷에 계정 uuid·프롬프트 전문이 없다", "SECRET-UUID" not in txt and "SECRET-PROMPT-BODY" not in txt)

d = hs._cloud_routines_collect(now=NOW + 60)
check("A state=ok · ok=True", d.get("ok") is True and d.get("state") == "ok")
check("A captured_at 시각·age_secs 노출(스냅샷 시각 표시)", d.get("age_secs") == 60 and d.get("captured_at"))
rs = {r["id"]: r for r in d.get("routines", [])}
check("A 3건 전부", set(rs) == {"trig_ONCE", "trig_CRON", "trig_API"})
check("A 트리거 종류 once/schedule/api", rs["trig_ONCE"]["kinds"] == ["once"] and rs["trig_CRON"]["kinds"] == ["schedule"]
      and rs["trig_API"]["kinds"] == ["api"])
check("A enabled 보존", rs["trig_ONCE"]["enabled"] is False and rs["trig_CRON"]["enabled"] is True)
check("A 🔑 비활성(종료된) 루틴은 다음 실행을 보이지 않는다(거짓 예정 금지)", rs["trig_ONCE"]["next_run_at"] is None
      and rs["trig_CRON"]["next_run_at"] == "2026-11-05T00:00:00Z")
check("A 종료 사유 보존", rs["trig_ONCE"]["ended_reason"] == "run_once_fired")
check("A 최근 run 상태 정규화(SUCCEEDED→succeeded, FAILED→failed)", rs["trig_ONCE"]["last_run"]["status"] == "succeeded"
      and rs["trig_CRON"]["last_run"]["status"] == "failed")
check("A 실패 사유 노출(UNSPECIFIED 는 제외)", rs["trig_CRON"]["last_run"]["failure_reason"] == "CLONE"
      and not rs["trig_ONCE"]["last_run"].get("failure_reason"))
check("A run 없는 루틴은 last_run=None", rs["trig_API"]["last_run"] is None)
check("A claude.ai 링크 — 루틴 + 세션", rs["trig_ONCE"]["url"].startswith("https://claude.ai/") and "trig_ONCE" in rs["trig_ONCE"]["url"]
      and rs["trig_ONCE"]["session_url"].startswith("https://claude.ai/") and "session_AAA" in rs["trig_ONCE"]["session_url"])
check("A 영속 세션 없으면 session_url=None", rs["trig_API"]["session_url"] is None)

# ── D. 낡음 ──────────────────────────────────────────────
d = hs._cloud_routines_collect(now=NOW + 3 * 86400)
check("D 24h 초과 → state=stale 이되 목록은 보인다 + 사유", d.get("state") == "stale" and len(d["routines"]) == 3 and d.get("error"))

# ── B. 스냅샷 無 ──────────────────────────────────────────────
os.remove(SNAP)
d = hs._cloud_routines_collect(now=NOW)
check("B state=missing · ok=False · routines 빈 목록", d.get("state") == "missing" and d.get("ok") is False and d.get("routines") == [])
check("B 사유에 갱신 방법(RemoteTrigger list·ingest)을 말한다", "RemoteTrigger" in (d.get("error") or "") and "ingest" in (d.get("error") or ""))

# ── C. 손상 ──────────────────────────────────────────────
os.makedirs(os.path.dirname(SNAP), exist_ok=True)
with open(SNAP, "w") as fh:
    fh.write("{not json")
d = hs._cloud_routines_collect(now=NOW)
check("C JSON 깨짐 → state=corrupt + 사유", d.get("state") == "corrupt" and d.get("ok") is False and "JSON" in d.get("error", ""))
with open(SNAP, "w") as fh:
    json.dump({"routines": "nope"}, fh)
d = hs._cloud_routines_collect(now=NOW)
check("C 구조 이상(routines 가 목록 아님) → corrupt", d.get("state") == "corrupt")
with open(SNAP, "w") as fh:
    json.dump([1, 2], fh)
check("C 최상위가 객체 아님 → corrupt", hs._cloud_routines_collect(now=NOW).get("state") == "corrupt")

# ── E. ingest 실패는 기존 스냅샷을 덮지 않는다 ─────────────────
hs._cloud_routines_ingest(json.dumps(raw_list()), now=NOW)
good = open(SNAP, encoding="utf-8").read()
for bad in ("{broken", json.dumps({"data": "x"}), json.dumps({"nodata": 1}), ""):
    ok, msg = hs._cloud_routines_ingest(bad, now=NOW + 5)
    check(f"E 입력 {bad[:12]!r} → 거부 + 사유", ok is False and msg)
check("E 거부된 ingest 는 기존 스냅샷 무변경", open(SNAP, encoding="utf-8").read() == good)
ok, _ = hs._cloud_routines_ingest(json.dumps({"data": [], "has_more": False}), now=NOW + 5)
check("E 루틴 0건 목록도 유효(빈 계정) — state=ok 빈 목록", ok is True and hs._cloud_routines_collect(now=NOW + 6)["state"] == "ok"
      and hs._cloud_routines_collect(now=NOW + 6)["routines"] == [])

# ── 기본 경로: env 없으면 hub_data_dir() ─────────────────────
os.environ.pop("CLOUD_ROUTINES_SNAPSHOT", None)
check("E 기본 경로 = FPM_TMP_ROOT/hub-data/cloud-routines.json",
      hs._cloud_routines_path() == os.path.join(os.environ["FPM_TMP_ROOT"], "hub-data", "cloud-routines.json"))

# ── 독립 실행 CLI(ingest) — 표준입력·파일 인자 두 경로, 기본 위치는 격리 폴더 ──────────────
import subprocess  # noqa: E402
_f = os.path.join(_TMP, "list.json")
open(_f, "w").write("HTTP 200\n" + json.dumps(raw_list()))     # 도구 출력 머리글이 붙어 있어도 받는다
_env = dict(os.environ, FPM_TMP_ROOT=os.path.join(_TMP, "cli-root"))
_env.pop("CLOUD_ROUTINES_SNAPSHOT", None)
_pr = subprocess.run([sys.executable, os.path.join(HERE, "hub_schedule.py"), "ingest", _f], capture_output=True, text=True, env=_env)
check("E CLI ingest <파일> rc=0 + 격리 폴더에 저장", _pr.returncode == 0 and os.path.isfile(os.path.join(_TMP, "cli-root", "hub-data", "cloud-routines.json")))
_pr = subprocess.run([sys.executable, os.path.join(HERE, "hub_schedule.py"), "ingest"], input="{bad", capture_output=True, text=True, env=_env)
check("E CLI ingest 표준입력 깨진 JSON → rc=1 + stderr 사유", _pr.returncode == 1 and "거부" in _pr.stderr)

# ── F. 읽기 전용 ──────────────────────────────────────────────
page = open(os.path.join(HERE, "hub_page_mq.py"), encoding="utf-8").read()
srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
src = open(os.path.join(HERE, "hub_schedule.py"), encoding="utf-8").read()
m = re.search(r"function renderCloudRoutines\(.*?\n}\n", page, re.S)
check("F 화면에 renderCloudRoutines 가 있다", bool(m))
body = m.group(0) if m else ""
check("F 구획 제목 «☁️ Cloud 루틴»", "☁️ Cloud 루틴" in page)
check("F 구획에 <button·onclick·<form·<input 없음(생성·편집·발화 버튼 금지)", not re.search(r"<button|onclick|<form|<input", body, re.I))
check("F 화면이 /cloud-routines 를 GET 으로만 부른다", 'fetch("/cloud-routines"' in page and not re.search(r'fetch\("/cloud-routines"\s*,\s*\{\s*method', page))
check("F 스냅샷 시각을 화면에 표시", "captured_at" in body or "age_secs" in body)
check("F 수집 실패·없음·낡음 사유를 표시", "state" in body and "error" in body)
cloud_code = "\n".join(re.findall(r"def _cloud_routines\w*\(.*?(?=\n(?:def |class |# )|\Z)", src, re.S))
check("F 수집 코드에 발화(run/fire)·mq·subprocess 경로 0",
      cloud_code and not re.search(r"subprocess|/fire|action.*run|aoa_mq|enqueue|urllib|requests|http\.client", cloud_code))
check("F server 에는 GET /cloud-routines 분기만 — POST 분기 없음", 'parsed.path == "/cloud-routines"' in srv
      and srv.count('"/cloud-routines"') == 1)

# ── G. 재노출·방향 ─────────────────────────────────────────────
for nm in ("_cloud_routines_collect", "_cloud_routines_ingest", "_cloud_routines_path", "_cloud_routines_normalize"):
    check(f"G {nm}: server 와 hub_schedule 이 같은 객체", getattr(server, nm, None) is getattr(hs, nm, 0))
check("G hub_schedule 은 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server import)", src, re.M))

print(f"\nPASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
