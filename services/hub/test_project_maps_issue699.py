#!/usr/bin/env python3
# test_project_maps_issue699.py — project_maps 추출 회귀 테스트 (Issue699 U2 · 설계 hub-server-modules.md 2.2 U2/3.4)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. server 재노출 — 이동한 이름이 server 와 project_maps 에서 같은 객체(캐시·락·정규식·함수)
#   B. 방향 규칙 — project_maps 는 server 를 import 하지 않는다(hub_core 와 stdlib 만)
#   C. 판정/탐지 동작 보존 — 그래프 유무·stale·미완료 수·상향 탐색·캐시 무효화·at-or-under
#   D. 패치 지점 — 빌더는 project_maps 소유(패치 대상 이전, A 전략), roots/openable 은 server 소유(그대로)
#   E. 그룹 함수 — server 래퍼가 server.REPO_ROOT 를 호출 시점에 읽는다(패치 유효), 구현은 project_maps
#   F. REPO_ROOT 단일 출처 — hub_core.HUB_REPO_ROOT == server.REPO_ROOT, 빌더 후보가 그 값에서 유도
#
# 이동 **전에** 먼저 써서 모듈 부재로 red 를 기록했다(Issue699 보고).
# 실행: python3 services/hub/test_project_maps_issue699.py   (운영 로그 무접촉: FPM_TMP_ROOT 격리)
import os
import re
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="project-maps-test.")
os.environ["FPM_TMP_ROOT"] = os.path.join(_TMP, "root")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import project_maps  # noqa: E402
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
NAMES = ["ISSUE_MAP_NAME", "PROJECTS_MAP_NAME", "PROJECTS_MAP_BUILDER", "IDENTITY_MAP_NAME", "IDENTITY_BUILDER",
         "_IDENTITY_TTL", "_identity_stale_cache", "_PMG_NAME_RE", "_PMG_ID_RE", "_pm_group_run",
         "_ISSUE_MAP_MAX_UP", "_ISSUE_MAP_TTL", "_issue_map_cache", "_issue_map_lock",
         "_ISSUE_MAP_GRAPH_START", "_ISSUE_MAP_GRAPH_END", "_ISSUE_MAP_HEAD_BYTES", "ISSUE_MAP_EMBED_CSS",
         "_ISSUE_MAP_BUILDER_CANDS", "_issue_map_gen_lock", "_ISSUE_MAP_COUNT_BASE_RE", "_ISSUE_MAP_COUNT_ANY_RE",
         "_issue_map_count_cache", "_issue_map_count_lock",
         "_issue_map_has_graph", "_issue_map_scan", "_issue_map_cache_drop", "_issue_map_within",
         "_issue_map_builder", "_issue_map_generate", "_issue_map_fail_page", "_issue_map_rebuild_shim",
         "_issue_map_path", "_issue_map_visible", "_issue_map_exists", "_issue_map_stale", "_find_issue_md",
         "_issue_map_open_count", "_issue_open_count"]
for nm in NAMES:
    check(f"A {nm}: server 와 project_maps 가 같은 객체", getattr(server, nm) is getattr(project_maps, nm))

# B. 방향 규칙
_src = open(os.path.join(HERE, "project_maps.py"), encoding="utf-8").read()
check("B project_maps 는 server 를 import 하지 않는다", not re.search(r"^\s*(import server|from server import)", _src, re.M))
_mods = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][\w]*)", _src, re.M))
check("B hub 형제 모듈은 hub_core 만 import", {m for m in _mods if os.path.isfile(os.path.join(HERE, m + ".py"))} <= {"hub_core"})

# C. 동작
def _mk_prj(name, with_map=None, issue_md=True, newer_issue=False):
    d = os.path.join(_TMP, name)
    os.makedirs(os.path.join(d, "sub", "deep"), exist_ok=True)
    if issue_md:
        open(os.path.join(d, "Issue.md"), "w").write("# Issue\n")
    if with_map is not None:
        mp = os.path.join(d, project_maps.ISSUE_MAP_NAME)
        open(mp, "w").write(with_map)
        if newer_issue:
            os.utime(mp, (time.time() - 100, time.time() - 100))
            os.utime(os.path.join(d, "Issue.md"), None)
    return os.path.realpath(d)


G_YES = ('<div class="meta"><span class="im-v" data-variant="base">이슈 7건 · 완료 3건</span></div>'
         '<!-- ISSUE-MAP:GRAPH:START --><svg></svg><!-- ISSUE-MAP:GRAPH:END -->')
G_NO = '<!-- ISSUE-MAP:GRAPH:START -->생략했습니다<!-- ISSUE-MAP:GRAPH:END --><svg id="outside"></svg>'
pa = _mk_prj("pa", G_YES)
pb = _mk_prj("pb", None)
pc = _mk_prj("pc", G_NO)
pd = _mk_prj("pd", G_YES, newer_issue=True)
pe = _mk_prj("pe", None, issue_md=False)

project_maps._issue_map_cache.clear()
check("C scan: 맵 있음", project_maps._issue_map_path(pa) == os.path.join(pa, "Issue_map.htm"))
check("C scan: 하위 폴더에서 상향 탐색", project_maps._issue_map_path(os.path.join(pa, "sub", "deep")) == os.path.join(pa, "Issue_map.htm"))
check("C scan: 맵 부재·Issue.md 부재·빈 cwd → None",
      project_maps._issue_map_path(pb) is None and project_maps._issue_map_path(pe) is None and project_maps._issue_map_path("") is None)
check("C visible: 그래프 有 True / 생략 False / 맵 無 False",
      project_maps._issue_map_visible(pa) is True and project_maps._issue_map_visible(pc) is False and project_maps._issue_map_visible(pb) is False)
check("C exists: 그래프 없어도 파일 있으면 True", project_maps._issue_map_exists(pc) is True and project_maps._issue_map_exists(pb) is False)
check("C stale: Issue.md 가 더 새로우면 True, 아니면 False",
      project_maps._issue_map_stale(pd) is True and project_maps._issue_map_stale(pa) is False)
check("C open_count: 이슈 7 − 완료 3 = 4", project_maps._issue_open_count(pa) == 4)
check("C open_count: 집계 문구 없는 맵 → None(거짓 0 금지)", project_maps._issue_open_count(pc) is None)
check("C open_count: 맵 부재 → None", project_maps._issue_open_count(pb) is None)
check("C has_graph: 마커 밖 svg 는 무시", project_maps._issue_map_has_graph(os.path.join(pc, "Issue_map.htm")) is False)
check("C find_issue_md: 상향 탐색", project_maps._find_issue_md(os.path.join(pa, "sub")) == os.path.join(pa, "Issue.md"))
check("C within: at-or-under·형제 접두 구분",
      project_maps._issue_map_within("/a/b", {"/a/b"}) and project_maps._issue_map_within("/a/b/c", {"/a/b"})
      and not project_maps._issue_map_within("/a/bc", {"/a/b"}))
project_maps._issue_map_path(os.path.join(pa, "sub", "deep"))
project_maps._issue_map_cache_drop(pa)
check("C cache_drop: 루트 at-or-under 키 전부 제거", not [k for k in project_maps._issue_map_cache if k.startswith(pa)])
check("C rebuild_shim·fail_page 바이트 산출", isinstance(project_maps._issue_map_rebuild_shim("/x", True), bytes)
      and b"/issue-map/rebuild" in project_maps._issue_map_fail_page("/x", "boom<>"))
check("C fail_page: 사유 이스케이프", b"boom&lt;&gt;" in project_maps._issue_map_fail_page("/x", "boom<>"))

# D. 패치 지점 — 빌더는 project_maps 소유
_fake = os.path.join(_TMP, "fake_builder.py")
open(_fake, "w").write("import os\nopen(os.path.join(os.getcwd(),'Issue_map.htm'),'w').write('<html>ok</html>')\n")
_orig = project_maps._issue_map_builder
try:
    project_maps._issue_map_builder = lambda: _fake
    r = project_maps._issue_map_generate(pb)
    check("D generate: project_maps._issue_map_builder 패치가 유효(맵 생성)", r["ok"] and os.path.isfile(os.path.join(pb, "Issue_map.htm")))
    project_maps._issue_map_builder = lambda: None
    r = project_maps._issue_map_generate(pb)
    check("D generate: 빌더 부재 → 500·사유", (not r["ok"]) and r["status"] == 500 and "생성기 없음" in r["error"])
finally:
    project_maps._issue_map_builder = _orig
check("D server._issue_map_roots 패치 → server._issue_map_openable 에 닿는다(roots/openable 은 server 소유)",
      (lambda o: (setattr(server, "_issue_map_roots", lambda: [pa]), server._issue_map_openable(pa) == pa,
                  setattr(server, "_issue_map_roots", o))[1])(server._issue_map_roots))
check("D server._issue_map_roots 패치가 openable 을 막기도 한다(빈 roots → None)",
      (lambda o: (setattr(server, "_issue_map_roots", lambda: []), server._issue_map_openable(pa) is None,
                  setattr(server, "_issue_map_roots", o))[1])(server._issue_map_roots))

# E. 그룹 — 래퍼는 server.REPO_ROOT 를 호출 시점에 읽는다
_old_root = server.REPO_ROOT
try:
    server.REPO_ROOT = os.path.join(_TMP, "norepo")
    st, body = server.projects_map_groups_read()
    check("E groups_read: server.REPO_ROOT 패치 유효(pm-group 없음 → 500)", st == 500 and "pm-group 없음" in body["error"] and "norepo" in body["error"])
    st, body = server.projects_map_groups_apply(None, {"op": "x", "name": "a"})
    check("E groups_apply: 형태 검증 400", st == 400)
finally:
    server.REPO_ROOT = _old_root
rc, out, err = project_maps._pm_group_run(os.path.join(_TMP, "none"), [])
check("E _pm_group_run: 실행파일 부재 rc=127", rc == 127 and "pm-group 없음" in err)
check("E groups_apply: 이름 규칙 위반 400", project_maps.projects_map_groups_apply(_TMP, {"op": "add", "name": "Bad Name"})[0] == 400)
check("E groups_apply: members 형태 400", project_maps.projects_map_groups_apply(_TMP, {"op": "add", "name": "ok", "members": [1]})[0] == 400)

# F. REPO_ROOT 단일 출처
check("F hub_core.HUB_REPO_ROOT == server.REPO_ROOT(import 시점)", hub_core.HUB_REPO_ROOT == _old_root)
check("F 빌더 후보 첫 항목이 REPO_ROOT 에서 유도", project_maps._ISSUE_MAP_BUILDER_CANDS[0]
      == os.path.join(_old_root, "plugins", "fpm-core", "skills", "fpm-issue-map", "build_issue_map.py"))

print(f"\n결과: ok={PASS} fail={FAIL}")
sys.exit(1 if FAIL else 0)
