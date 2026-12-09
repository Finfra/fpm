#!/usr/bin/env python3
# test_settings_issue699.py — settings 추출 회귀 테스트 (Issue699 U3 · 설계 hub-server-modules.md 2.2 U3/3.4)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. server 재노출 — 이동한 객체가 server 와 settings 에서 같은 객체
#   B. 방향 규칙 — settings 는 server 를 import 하지 않는다(hub_core 와 stdlib 만)
#   C. 경로 상수 — HUB_SETTING_FILE 은 settings 소유(패치 대상 이전, A 전략). server.HUB_SETTING_FILE 은 읽기 호환(__getattr__)이고
#      server 본문에는 맨 이름 읽기가 남아 있지 않다(남으면 settings 패치가 닿지 않는 거짓 green)
#   D. 로더 동작 — flat yml 파싱·형 변환·mtime 캐시·부재 시 기본값·log_level 반영(log_state.threshold)
#   E. 패치 지점 — `server._load_hub_setting` 패치는 server 안 읽기(_feed_buffer_synced)에 닿는다(B: 호출 시점 조회)
#   F. 쓰기 — _write_hub_setting 이 settings.HUB_SETTING_FILE 로 쓰고 restart 키를 집계한다
#   G. REPO_ROOT 단일 출처 — 기본 경로가 hub_core.HUB_REPO_ROOT 에서 유도
#
# 이동 **전에** 먼저 써서 모듈 부재로 red 를 기록했다(Issue699 보고).
# 실행: python3 services/hub/test_settings_issue699.py   (운영 로그 무접촉: FPM_TMP_ROOT 격리)
import os
import re
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="settings-test.")
os.environ["FPM_TMP_ROOT"] = os.path.join(_TMP, "root")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import settings  # noqa: E402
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


# A. 같은 객체
NAMES = ["HUB_SETTING_DEFAULTS", "HUB_SETTING_SCHEMA", "HUB_SETTING_SCHEMA_BY_KEY", "_HOST_RE", "_parse_yml_list",
         "_load_hub_setting", "_apply_log_level", "_cast_setting_value", "_load_hub_setting_raw",
         "_load_hub_setting_org", "_validate_setting", "_setting_to_yml_value", "_write_hub_setting"]
for nm in NAMES:
    check(f"A {nm}: server 와 settings 가 같은 객체", getattr(server, nm) is getattr(settings, nm))

# B. 방향 규칙
_src = open(os.path.join(HERE, "settings.py"), encoding="utf-8").read()
check("B settings 는 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server import)", _src, re.M))
_mods = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][\w]*)", _src, re.M))
check("B hub 형제 모듈은 hub_core 만 import", {m for m in _mods if os.path.isfile(os.path.join(HERE, m + ".py"))} <= {"hub_core"})

# C. 경로 상수 소유
_srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
check("C server 본문에 HUB_SETTING_FILE/ORG_FILE 맨 이름 읽기 0 (settings.X 로만)",
      not re.search(r'''(?<![\w."'])HUB_SETTING(_ORG)?_FILE\b''', re.sub(r"#.*", "", _srv)))
check("C server.HUB_SETTING_FILE 읽기 호환 = settings 현재 값", server.HUB_SETTING_FILE == settings.HUB_SETTING_FILE
      and server.HUB_SETTING_ORG_FILE == settings.HUB_SETTING_ORG_FILE)

# G. 단일 출처
check("G 기본 경로가 hub_core.HUB_REPO_ROOT 에서 유도",
      settings.HUB_SETTING_FILE == os.path.join(hub_core.HUB_REPO_ROOT, "data", "hub_setting.yml")
      and settings.HUB_SETTING_ORG_FILE == os.path.join(hub_core.HUB_REPO_ROOT, "data", "hub_setting_org.yml"))
check("G server.REPO_ROOT == hub_core.HUB_REPO_ROOT", server.REPO_ROOT == hub_core.HUB_REPO_ROOT)

# D. 로더 동작 (settings.HUB_SETTING_FILE 패치)
_orig_file = settings.HUB_SETTING_FILE
_yml = os.path.join(_TMP, "hub_setting.yml")
open(_yml, "w", encoding="utf-8").write(
    "# 주석\nfeed_limit: 42   # 인라인\nfeed_default_visible: false\nbind_host: [127.0.0.1, ::1]\nlog_level: DEBUG\nnope_key: 1\n"
    "ssh_remote_alias: gl\n")
try:
    settings.HUB_SETTING_FILE = _yml
    settings._hub_setting_cache.clear()
    settings._hub_setting_cache_mtime = 0.0
    v = server._load_hub_setting()
    check("D int·bool·list·str 파싱", v["feed_limit"] == 42 and v["feed_default_visible"] is False
          and v["bind_host"] == ["127.0.0.1", "::1"] and v["ssh_remote_alias"] == "gl")
    check("D 미지 키 무시·기본값 보존", "nope_key" not in v and v["card_limit"] == settings.HUB_SETTING_DEFAULTS["card_limit"])
    check("D log_level → log_state.threshold(DEBUG=1)", hub_core.log_state.threshold == hub_core.LOG_LEVELS["DEBUG"])
    check("D mtime 캐시 — 같은 dict 객체 반환", server._load_hub_setting() is v)
    check("D server._LOG_THRESHOLD 읽기 호환 유지", server._LOG_THRESHOLD == hub_core.LOG_LEVELS["DEBUG"])
    settings.HUB_SETTING_FILE = os.path.join(_TMP, "absent.yml")
    check("D 파일 부재 → 내장 기본값", server._load_hub_setting() == settings.HUB_SETTING_DEFAULTS)
    check("D server.HUB_SETTING_FILE 도 패치 값을 따라간다(__getattr__)", server.HUB_SETTING_FILE == os.path.join(_TMP, "absent.yml"))
    settings.HUB_SETTING_FILE = _yml
    raw = server._load_hub_setting_raw()
    check("D raw: 스키마 전 키 반환·형 캐스팅", raw["feed_limit"] == 42 and raw["feed_default_visible"] is False and len(raw) == len(settings.HUB_SETTING_SCHEMA))
    # F. 쓰기
    ok, restart, status, err = server._write_hub_setting({"feed_limit": 77}, None)
    check("F 쓰기 성공 200·settings.HUB_SETTING_FILE 에 반영", ok and status == 200 and "feed_limit: 77" in open(_yml, encoding="utf-8").read())
    ok, restart, status, err = server._write_hub_setting({"feed_limit": "x"}, None)
    check("F 유효하지 않은 값 → 거부(파일 불변)", (not ok) and status == 400 and "feed_limit: 77" in open(_yml, encoding="utf-8").read())
    ok, restart, status, err = server._write_hub_setting({"feed_limit": 5}, 1.0)
    check("F 오래된 client_mtime → 409 충돌", (not ok) and status == 409)
finally:
    settings.HUB_SETTING_FILE = _orig_file
    settings._hub_setting_cache.clear()
    settings._hub_setting_cache_mtime = 0.0

# E. 패치 지점 — server._load_hub_setting 을 읽는 server 안 함수에 닿는다
_orig_load = server._load_hub_setting
try:
    server._load_hub_setting = lambda: {"feed_limit": 7}
    with server.feed_lock:
        buf = server._feed_buffer_synced()
    check("E server._load_hub_setting 패치 → _feed_buffer_synced 에 닿는다(maxlen 7)", buf.maxlen == 7)
finally:
    server._load_hub_setting = _orig_load
    with server.feed_lock:
        server._feed_buffer_synced()

print(f"\n결과: ok={PASS} fail={FAIL}")
sys.exit(1 if FAIL else 0)
