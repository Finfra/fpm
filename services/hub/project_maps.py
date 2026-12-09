"""hub 프로젝트 맵 군집 — 이슈맵 탐지·생성·배지 집계, 프로젝트 트리 맵·아이덴티티 맵 상수, 프로젝트 그룹(pm-group) 실행 (Issue699 U2 · 설계 hub-server-modules.md 2.2 U2).

server.py 에서 **원문 그대로** 떼어낸 모듈 수준 함수·상수·캐시·락이다. server 는 같은 이름으로 재노출한다(`from project_maps import …`) —
캐시·락·정규식은 같은 객체라 테스트의 `server._issue_map_cache.clear()` 같은 변경 패치가 그대로 유효하다.
방향 규칙(설계 2.1 2항): hub_core 와 stdlib 만 import 한다 — server 를 import 하지 않는다.

패치 지점(R1·R2) — 이 모듈이 값을 소유하는 것(A 전략: 패치 대상 이전):
  * `_issue_map_builder` — `_issue_map_generate` 가 읽는다. 테스트는 `project_maps._issue_map_builder = …` 로 패치한다
    (종전 `server._issue_map_builder` 패치는 이동 뒤 효과가 없다 → 테스트 test_issue_map.py 를 같은 변경에서 고쳤다)
server 에 **남긴 것**(server 의 패치 가능 이름을 읽거나 server 전용 함수에 의존):
  * `_issue_map_roots`(`_load_projects_list`·등록 트리) · `_issue_map_openable`(roots 판정) · `_issue_map_cwd_for`(openable 패치 대상)
  * `projects_map_groups_read/apply` 래퍼 — `REPO_ROOT` 기본값을 **호출 시점에** server 에서 읽어 넘긴다(REPO_ROOT 는 테스트 패치 대상)
  * Handler 메서드(`_handle_issue_map*`·`_handle_projects_map*`·`_handle_identity`·`_rebuild_*_if_stale`) — `self`·`REPO_ROOT`·`_registered_project_entries` 의존
"""

import html
import json
import os
import re
import subprocess
import sys
import threading
import time

from hub_core import HUB_REPO_ROOT, log

# Issue284: 이슈맵 문서(`Issue_map.htm`) 탐지 — issue-map 스킬(prj3 Issue246) 산출물.
#   위치 규약: `Issue.md` 와 같은 폴더(= nPTiR 루트). 세션 cwd 가 하위 폴더로 드리프트해도
#   찾도록 상위로 최대 _ISSUE_MAP_MAX_UP 단계 거슬러 올라가며 Issue.md 보유 디렉토리를 찾는다.
#   파일명은 `Issue_map.htm` 고정 (prj1#Issue286 / prj3#Issue246 합의 — 후보 목록 없음).
ISSUE_MAP_NAME = "Issue_map.htm"
# Issue293: 프로젝트 트리 맵(`Projects_map.htm`) — `Projects.md` 의 `# Project Tree` 섹션을
#   projects-map 생성기(.claude/skills/projects-map/build_projects_map.py)가 렌더한 산출물.
#   이슈맵과 달리 **___pm 루트에 1개만** 존재하므로 cwd 파라미터가 없고 경로는 서버 고정 —
#   클라이언트 입력면이 0 이라 traversal 게이트 자체가 성립하지 않는다(진입점 `_ip_allowed()` 만 적용).
#   gitignore 대상(재생성물)이라 부재가 정상 상태일 수 있어 404 는 재생성 안내로 응답한다.
PROJECTS_MAP_NAME = "Projects_map.htm"
PROJECTS_MAP_BUILDER = ".claude/skills/projects-map/build_projects_map.py"


# Issue631: projects-map «프로젝트 그룹» 패널 — 정본은 `data/groups.yml` 하나, 읽기·쓰기 모두 `sh/pm-group`
#   (스키마 검증·원자 교체)을 경유한다. 서버가 groups.yml 을 직접 쓰지 않는다 — 검증이 갈라지지 않게.
_PMG_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_PMG_ID_RE = re.compile(r"^[0-9]+[a-z]?[0-9]*$")


def _pm_group_run(base: str, args: list) -> tuple:
    """pm-group 1회 실행 → (rc, stdout, stderr 사유). 타임아웃·실행 실패는 rc 124/127."""
    exe = os.path.join(base, "sh", "pm-group")
    if not os.path.isfile(exe):
        return 127, "", f"pm-group 없음: {exe}"
    try:
        r = subprocess.run([sys.executable, exe, *args], capture_output=True, text=True,
                           timeout=10, env=dict(os.environ, FPM_BASE=base))
    except subprocess.TimeoutExpired:
        return 124, "", "pm-group 타임아웃(10s)"
    except OSError as e:
        return 127, "", f"pm-group 실행 실패: {e}"
    err = (r.stderr or "").strip().replace("❌ pm-group: ", "")
    return r.returncode, r.stdout, err




# Issue472: 아이덴티티 카드뷰(`Identity_map.htm`) — 각 프로젝트 CLAUDE.md frontmatter 의
#   L1 필드를 `sh/fpm-identity-collect` 가 렌더한 산출물. projects-map 과 같은 등급
#   (___pm 루트 1개 고정·클라이언트 입력면 0)이라 게이트도 같다.
#   ⚠️ 이 페이지는 알림을 보내지 않는다 — 상태를 노출할 뿐이다(prj6 oracle-identity 조항 6).
IDENTITY_MAP_NAME = "Identity_map.htm"
IDENTITY_BUILDER = "sh/fpm-identity-collect"
_IDENTITY_TTL = 30.0             # CLAUDE.md 50개 stat 결과 캐시 수명(초)
_identity_stale_cache: dict = {}  # {"expire": ts, "src": mtime}
_ISSUE_MAP_MAX_UP = 6
_ISSUE_MAP_TTL = 30.0            # 탐지 결과 캐시 수명(초) — /hub 폴링 5s 대비 stat 6배 절감
_issue_map_cache: dict = {}      # cwd(str) -> (expire_ts, path|None, has_graph: bool, stale: bool)
_issue_map_lock = threading.Lock()
# Issue623: 서버가 `Issue.md` 를 직접 세던 섹션·헤더 미러(Issue284_3·290·361)는 제거했다 —
#   완료 판정은 생성기(`build_issue_map.py`) 한 곳이다. 배지는 맵 집계를 읽는다(`_issue_open_count`).

# ── Issue363: 판정 소스를 **서빙될 맵 파일 자신**으로 둔다 ──────────────────────────
#   카드 🗺️ 는 "누르면 관계도가 보인다"는 약속이다. 그러니 판정이 답해야 할 질문은
#   *"지금 Issue.md 를 다시 빌드하면 그래프가 나오는가"* 가 아니라
#   *"지금 서빙될 파일 안에 그래프가 있는가"* 다. 후자를 보면 아이콘과 서빙 결과는
#   **정의상** 일치한다 — 두 축의 갱신 주기가 달라도 어긋날 수 없다.
#
#   ⚠️ 이 설계 이전 두 번의 시도가 모두 같은 이유로 실패했다:
#     * `Issue.md` 정규식 미러 — 빌더 규칙(`DEP_NULL_TOKENS`·`settled`·고립 노드)을
#       따라가지 못해 세 번 갈라졌다(Issue290 → Issue361 → Issue363).
#     * 빌더 in-process import — 미러는 없앴지만 판정축이 여전히 "재빌드하면 나올 결과"라
#       스냅샷과 어긋났다. prj1 실측에서 **실제 그래프(노드 6개)가 있는 맵의 아이콘이
#       사라지는** 회귀를 냈다. 축을 바꾼 것이지 없앤 것이 아니었다.
#
#   계약: 생성기 `build_issue_map.py` 는 그래프 유무와 무관하게 `ISSUE-MAP:GRAPH:START/END`
#   블록을 쓰고, 그 안에 그래프면 렌더된 `<svg>`, 아니면 "생략했습니다" 안내를 넣는다
#   (생성기 L760~778). 따라서 **블록 안의 `<svg` 유무**가 판정이다.
#   ⚠️ 생성기는 prj3(글로벌 SCAR) 자산이다 — 이 마커 규약을 바꾸려면 양쪽을 함께 고쳐야 한다.
_ISSUE_MAP_GRAPH_START = "ISSUE-MAP:GRAPH:START"
_ISSUE_MAP_GRAPH_END = "ISSUE-MAP:GRAPH:END"
_ISSUE_MAP_HEAD_BYTES = 262144   # 마커 블록은 문서 앞부분(실측 ~100행) — 전량 로드 회피


def _issue_map_has_graph(map_path: str) -> bool:
    """맵 파일이 실제 관계도를 담고 있는가 — `ISSUE-MAP:GRAPH` 블록 안의 `<svg` 유무.

    간선이 0 이면 생성기가 블록 안에 "생략했습니다" 안내만 넣으므로 열 가치가 없다
    (Issue284_1 의 원래 의도 — 아이콘은 "볼 것이 있을 때만"). 판정 대상이 서빙될
    파일 자신이라 아이콘과 서빙 결과가 어긋날 수 없다.

    마커가 없는 구버전 맵은 문서 전체의 `<svg` 로 폴백한다 — 마커 도입 전 산출물에서
    아이콘이 통째로 사라지지 않게 하기 위함이다. 읽기 실패는 False(아이콘 숨김).
    """
    try:
        with open(map_path, encoding="utf-8", errors="replace") as f:
            head = f.read(_ISSUE_MAP_HEAD_BYTES)
    except OSError:
        return False
    i = head.find(_ISSUE_MAP_GRAPH_START)
    if i < 0:
        return "<svg" in head
    j = head.find(_ISSUE_MAP_GRAPH_END, i)
    return "<svg" in (head[i:] if j < 0 else head[i:j])


def _issue_map_scan(cwd: str) -> tuple:
    """cwd 기준 (맵 절대경로|None, 맵이 그래프 보유, 맵 stale 여부) 반환. TTL 캐시."""
    if not cwd:
        return None, False, False
    now = time.time()
    with _issue_map_lock:
        hit = _issue_map_cache.get(cwd)
        if hit and hit[0] > now:
            return hit[1], hit[2], hit[3]
    found, has_graph, stale = None, False, False
    try:
        d = os.path.realpath(os.path.expanduser(cwd))
        home = os.path.realpath(os.path.expanduser("~"))
        for _ in range(_ISSUE_MAP_MAX_UP):
            issue_md = os.path.join(d, "Issue.md")
            if os.path.isfile(issue_md):
                cand = os.path.join(d, ISSUE_MAP_NAME)
                if os.path.isfile(cand):
                    found = cand
                    # Issue363: 판정 대상은 서빙될 파일 자신 — `Issue.md` 를 보지 않는다.
                    has_graph = _issue_map_has_graph(cand)
                    # Issue363(①): 맵은 생성 시점 스냅샷이라 `Issue.md` 가 더 새로우면
                    #   내용이 낡았다. 아이콘 노출 여부는 바꾸지 않고 흐림 표식으로만
                    #   고지한다 — 재생성은 `/fpm-issue-map` 수동.
                    try:
                        stale = os.path.getmtime(issue_md) > os.path.getmtime(cand)
                    except OSError:
                        stale = False
                break
            parent = os.path.dirname(d)
            # 루트·홈 도달 시 중단 ($HOME 자체가 nPTiR 루트인 prj0 은 위 분기에서 이미 처리)
            if parent == d or d == home:
                break
            d = parent
    except OSError:
        found, has_graph, stale = None, False, False
    with _issue_map_lock:
        _issue_map_cache[cwd] = (now + _ISSUE_MAP_TTL, found, has_graph, stale)
    return found, has_graph, stale


def _issue_map_cache_drop(root: str) -> None:
    """Issue503: 재생성 직후 stale·그래프 판정을 즉시 다시 계산하게 만든다.
    TTL(`_ISSUE_MAP_TTL`)을 기다리면 방금 누른 🔄 가 아무 일도 안 한 것처럼 보인다.
    캐시 키는 **요청 cwd**(맵 루트의 하위 폴더일 수 있음 — Issue282 드리프트)라
    루트 at-or-under 키를 전부 버린다."""
    root = os.path.realpath(os.path.expanduser(root or ""))
    if not root:
        return
    pref = root.rstrip(os.sep) + os.sep
    with _issue_map_lock:
        for k in list(_issue_map_cache):
            kr = os.path.realpath(os.path.expanduser(k))
            if kr == root or kr.startswith(pref):
                _issue_map_cache.pop(k, None)




def _issue_map_within(target: str, roots) -> bool:
    """at-or-under 판정 — 세션 cwd 가 하위 폴더로 드리프트해도(Issue282) 링크가 살아야 한다."""
    # Issue770: Windows 는 `/` 와 `\\` 가 같은 구분자다 — 한쪽으로 맞춘 뒤 비교한다(POSIX 는 altsep 없음 → 무변경)
    def _n(p: str) -> str:
        return p.replace(os.altsep, os.sep) if os.altsep else p
    target = _n(target)
    return any(target == _n(root) or target.startswith(_n(root).rstrip(os.sep) + os.sep)
               for root in roots)


# Issue634: 이슈맵 embed 판 — «그림만»: `.im-v`(변형 본문) 밖 전부·첫 figure 밖 전부·확대 툴바·캡션을 숨긴다.
#   `:has` 가드 — `.im-v` 가 없는 구 builder 맵을 통째로 빈 화면으로 만들지 않는다.
ISSUE_MAP_EMBED_CSS = (
    '<style id="im-embed">'
    # `html > body` — 뒤에 붙는 HUB_BODY_CSS(`body{padding:0 1.4rem 3rem !important}`)를 특이도로 이긴다
    "html, html > body { margin: 0 !important; padding: 0 !important; }"
    "body:has(> .im-v) > *:not(.im-v) { display: none !important; }"
    ".im-v > *:not(figure:first-of-type) { display: none !important; }"
    ".im-v figure { margin: 0 !important; }"
    ".im-v .zoom-bar, .im-v figcaption { display: none !important; }"
    # 맵의 `.zoom-vp{max-height:75vh}` 는 iframe 안에서 vh = iframe 높이 → 풍선이 iframe 을 그림에 맞춰 줄이면
    #   그림도 같이 잘리는 순환. embed 판은 높이 제한을 풀고 스크롤은 풍선(iframe)이 맡는다.
    ".im-v .zoom-vp { max-height: none !important; overflow: visible !important; }"
    "</style>"
).encode("utf-8")






# Issue503: 생성기 경로는 `commands/fpm-issue-map.md` 의 2단계 resolver(플러그인 번들 →
#   글로벌 SCAR)를 미러한다. 하드코딩은 플러그인 전용 설치 환경에서 영구 실패한다(Issue316).
_ISSUE_MAP_BUILDER_CANDS = (
    os.path.join(HUB_REPO_ROOT, "plugins", "fpm-core", "skills", "fpm-issue-map",
                 "build_issue_map.py"),
    # Issue769: 플러그인 설치 루트 배치 — HUB_REPO_ROOT 가 플러그인 루트(plugins/fpm-core)일 때 생성기는 <root>/skills/ 아래다.
    #   위 후보는 «저작 repo 루트» 배치 전용이라 소비자(~/.claude 글로벌 SCAR 없음)에서 «생성기 없음» 으로 이슈맵·배지가 영구 실패했다
    os.path.join(HUB_REPO_ROOT, "skills", "fpm-issue-map", "build_issue_map.py"),
    os.path.expanduser("~/.claude/skills/issue-map/build_issue_map.py"),
)


def _issue_map_builder() -> str | None:
    for c in _ISSUE_MAP_BUILDER_CANDS:
        if os.path.isfile(c):
            return c
    return None


# prj3#Issue818: 생성 본체 — POST `/issue-map/rebuild`(Issue503)와 GET `/issue-map` 부트스트랩이 **같은 함수**를
#   쓴다(«읽기와 쓰기가 같은 함수» 계약). 동시 요청이 같은 산출물을 겹쳐 쓰지 않게 직렬화한다.
_issue_map_gen_lock = threading.Lock()


def _issue_map_generate(root: str) -> dict:
    """`root`(= Issue.md 디렉토리)에서 생성기를 돌려 `Issue_map.htm` 을 만든다.

    반환: `{"ok": bool, "status": int, "error": str, "bytes": int, "elapsed": float}` — 실패는 사유를 싣는다
    (조용히 200 을 삼키면 버튼·링크가 «눌렀는데 그대로» 로 보인다). 게이트는 호출자 몫이다."""
    builder = _issue_map_builder()
    if not builder:
        return {"ok": False, "status": 500, "error": "issue-map 생성기 없음 (플러그인·글로벌 양쪽 부재)"}
    t0 = time.time()
    with _issue_map_gen_lock:
        try:
            pr = subprocess.run([sys.executable, builder], cwd=root,
                                capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            log(f"issue-map generate — timeout: {root}", "WARNING")
            return {"ok": False, "status": 504, "error": "생성기 180초 초과 — 중단"}
        except OSError as e:
            return {"ok": False, "status": 500, "error": f"생성기 실행 실패: {e}"}
    if pr.returncode != 0:
        tail = (pr.stderr or pr.stdout or "").strip().splitlines()[-6:]
        log(f"issue-map generate — builder rc={pr.returncode}: {root}", "WARNING")
        return {"ok": False, "status": 500, "error": f"생성기 rc={pr.returncode}\n" + "\n".join(tail)}
    # 캐시를 버려야 방금 만든 결과가 곧바로 보인다 — 안 버리면 TTL 동안 stale 표식·부재 판정 유지.
    _issue_map_cache_drop(root)
    out = os.path.join(root, ISSUE_MAP_NAME)
    size = os.path.getsize(out) if os.path.isfile(out) else 0
    elapsed = round(time.time() - t0, 2)
    log(f"issue-map generate — ok {os.path.basename(root)} {size}B {elapsed}s")
    return {"ok": True, "status": 200, "error": "", "bytes": size, "elapsed": elapsed}


def _issue_map_fail_page(root: str, error: str) -> bytes:
    """prj3#Issue818: 부트스트랩 실패 화면 — JSON 404 막다른 길 대신 사유 + 재시도 버튼(POST rebuild)."""
    cwd_js = json.dumps(root)
    return (
        "<!doctype html><html lang=\"ko\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>이슈맵 생성 실패</title></head><body style=\"font-family:system-ui,sans-serif;padding:1.5rem\">"
        f"<h1>🗺 이슈맵을 만들지 못했습니다</h1><p>프로젝트: <code>{html.escape(root)}</code></p>"
        f"<pre style=\"white-space:pre-wrap;background:rgba(127,127,127,0.12);padding:0.8rem\">{html.escape(error)}</pre>"
        "<button type=\"button\" id=\"map-retry\">🔄 다시 생성</button> <span id=\"map-retry-r\"></span>"
        "<script>(function(){var b=document.getElementById('map-retry'),r=document.getElementById('map-retry-r');"
        "b.onclick=function(){b.disabled=true;r.textContent='⏳';"
        "fetch('/issue-map/rebuild',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({cwd:" + cwd_js + "})})"
        ".then(function(x){return x.json().catch(function(){return {error:'HTTP '+x.status};})"
        ".then(function(j){if(x.ok&&!j.error){location.reload();}else{b.disabled=false;r.textContent=j.error||'실패';}});})"
        ".catch(function(){b.disabled=false;r.textContent='hub 서버 미응답';});};})();</script>"
        "</body></html>"
    ).encode("utf-8")


# Issue503: 🔄 "관계도 재생성" 버튼을 **serve 시점에 주입**한다 (`COPY_LINK_SHIM` 동형).
#   생성기가 버튼을 심지 않는 이유 둘 — ① 이미 만들어진 맵에는 버튼이 없어 *재생성해야
#   재생성 버튼이 생기는* 닭·달걀이 된다 ② `file://` 로 연 맵에는 눌러도 아무 일이 없는
#   거짓 버튼이 남는다(fetch 상대경로가 서버에 닿지 않는다). 서버 주입은 둘 다 없다.
def _issue_map_rebuild_shim(cwd: str, stale: bool) -> bytes:
    cwd_js = json.dumps(cwd)
    title = ("Issue.md 가 더 최신입니다 — 클릭하면 관계도를 재생성합니다"
             if stale else "Issue.md 기준으로 관계도 재생성")
    label = "\U0001F504 갱신" if stale else "\U0001F504"
    js = (
        "<script>(function(){"
        "function ins(){"
        "var nav=document.querySelector('header .header-actions');if(!nav)return;"
        "if(nav.querySelector('.map-rebuild'))return;"
        "var b=document.createElement('button');b.type='button';b.className='map-rebuild';"
        "b.title=" + json.dumps(title) + ";b.textContent=" + json.dumps(label) + ";"
        "b.style.justifyContent='center';b.style.padding='0.2rem 0.5rem';"
        + ("b.style.background='rgba(255,170,0,0.28)';" if stale else "")
        + "b.onclick=function(){"
        "if(b.disabled)return;var o=b.textContent;b.disabled=true;b.textContent='\u23F3';"
        "fetch('/issue-map/rebuild',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({cwd:" + cwd_js + "})})"
        ".then(function(r){return r.json().catch(function(){return {error:'HTTP '+r.status};})"
        ".then(function(j){return {ok:r.ok,j:j};});})"
        ".then(function(x){if(x.ok&&x.j&&!x.j.error){b.textContent='\u2713';"
        "setTimeout(function(){location.reload();},400);}"
        "else{b.disabled=false;b.textContent=o;"
        "alert('\uc774\uc288\ub9f5 \uc7ac\uc0dd\uc131 \uc2e4\ud328 \u2014 '"
        "+((x.j&&x.j.error)||'\uc54c \uc218 \uc5c6\ub294 \uc624\ub958'));}})"
        ".catch(function(){b.disabled=false;b.textContent=o;"
        "alert('hub \uc11c\ubc84 \ubbf8\uc751\ub2f5 \u2014 "
        "\uc774\uc288\ub9f5 \uc7ac\uc0dd\uc131 \uc2e4\ud328');});};"
        "var c=nav.querySelector('.copy-sid')||nav.querySelector('.copy-link')"
        "||nav.querySelector('button[onclick*=\"window.close\"]')"
        "||nav.querySelector('.close-btn');"
        "if(c){nav.insertBefore(b,c);}else{nav.appendChild(b);}}"
        "if(document.readyState==='loading')"
        "{document.addEventListener('DOMContentLoaded',ins);}else{ins();}"
        "})();</script>"
    )
    return js.encode("utf-8")


def _issue_map_path(cwd: str):
    """cwd 기준 이슈맵 문서 절대경로 반환. 없으면 None. (serve 용 — 그래프 유무 무관)"""
    return _issue_map_scan(cwd)[0]


def _issue_map_visible(cwd: str) -> bool:
    """카드에 🗺️ 를 렌더할지 여부 — 맵 파일 존재 **AND 그 파일이 그래프를 담고 있음**.

    판정 대상이 서빙될 파일 자신이라 아이콘과 서빙 결과는 정의상 일치한다(Issue363).
    serve(`/issue-map`)는 `_issue_map_path` 기준이라, 아이콘이 사라져도 기존 URL 은 살아있다.

    ⚠️ 남는 한계: 맵에 그래프가 없는데 `Issue.md` 에 새 depends 가 생긴 경우 아이콘은 뜨지
    않는다 — 지금 서빙할 것이 없으니 옳은 동작이나, 재생성하면 그래프가 생긴다는 사실은
    카드에 드러나지 않는다. 맵 자동 갱신은 별개 문제다(생성기가 prj3 소관)."""
    path, has_graph, _stale = _issue_map_scan(cwd)
    return bool(path) and has_graph


def _issue_map_exists(cwd: str) -> bool:
    """맵 **파일** 자체가 있는가 — 그래프 유무는 묻지 않는다 (Issue372).

    `_issue_map_visible` 과 갈라 두는 이유: 그래프가 비었다고 문서가 빈 것은 아니다.
    간선이 0 이어도 이슈 목록·완료 이력은 그대로 실려 있고 `/issue-map` 은 그것을
    정상 serve 한다(serve 판정은 `_issue_map_path` — 그래프를 보지 않는다).
    "열 가치가 있는가"(문서 존재)와 "관계도가 있는가"(그래프)는 다른 질문이며,
    소비처가 둘을 3단으로 표현할 수 있도록 신호를 분리한다."""
    return bool(_issue_map_scan(cwd)[0])


def _issue_map_stale(cwd: str) -> bool:
    """맵 파일이 `Issue.md` 보다 오래됐는지 (Issue363 ①). 아이콘 표식 전용 부속 신호로,
    아이콘 노출 여부 자체(`_issue_map_visible`)에는 영향을 주지 않는다 —
    '낡았다'와 '그릴 것이 없다'는 다른 사실이다."""
    path, _has_graph, stale = _issue_map_scan(cwd)
    return bool(path) and stale


# Issue316: 카드 배지 — "활성 세션 수" 대신 "미완료 이슈 수"를 보여준다(세션 수는 카드 바디의
#   live-list 에 이미 목록으로 표시되어 정보 손실 없음).
# Issue623: 그 수는 **프로젝트 이슈맵(`Issue_map.htm`)이 보여 주는 집계**다 — 서버가 `Issue.md` 를
#   따로 세지 않는다. 종전 자체 순회는 완료 섹션을 `{"✅ 완료"}` 하나로만 알아봐, 완료 섹션명이
#   `🏁 완료-해결순` 인 fSnippet 이 미완료 0건인데 배지 20 을 냈다(2026-10-09 실측). 생성기는
#   정규화 접두 일치(Issue390)로 같은 Issue.md 를 맞게 셌다 — 판정이 두 벌로 갈라진 것이었다.
#   계약: 생성기가 맵 머리 `<div class="meta">` 에 쓰는 기본 변형 집계
#   `<span class="im-v" data-variant="base">이슈 N건 · 완료 M건</span>` → 미완료 = N − M.
#   변형 span 이 없는 구버전 맵(Issue974 이전)은 첫 집계 문구로 폴백한다.
#   ⚠️ 생성기는 prj3(글로벌 SCAR) 자산 — 문구를 바꾸면 `test_issue_badge_map_issue623.py` 가 깨진다.
_ISSUE_MAP_COUNT_BASE_RE = re.compile(
    r'data-variant="base"[^>]*>\s*이슈\s*(\d+)건\s*·\s*완료\s*(\d+)건')
_ISSUE_MAP_COUNT_ANY_RE = re.compile(r"이슈\s*(\d+)건\s*·\s*완료\s*(\d+)건")
_issue_map_count_cache: dict = {}  # map_path -> (mtime, open_count|None)
_issue_map_count_lock = threading.Lock()


def _find_issue_md(cwd: str) -> str | None:
    """cwd 기준 상위로 최대 _ISSUE_MAP_MAX_UP 단계 거슬러 올라가며 Issue.md 경로를 찾는다.
    `_issue_map_scan` 과 동일한 탐색 규약이나, Issue_map.htm 존재 여부와 무관하게
    Issue.md 자체 경로를 반환한다."""
    if not cwd:
        return None
    try:
        d = os.path.realpath(os.path.expanduser(cwd))
        home = os.path.realpath(os.path.expanduser("~"))
        for _ in range(_ISSUE_MAP_MAX_UP):
            issue_md = os.path.join(d, "Issue.md")
            if os.path.isfile(issue_md):
                return issue_md
            parent = os.path.dirname(d)
            if parent == d or d == home:
                break
            d = parent
    except OSError:
        return None
    return None


def _issue_map_open_count(map_path: str):
    """맵 파일 머리의 집계 문구 → 미완료 수. 문구가 없거나 읽기 실패면 None(거짓 0 금지).
    맵 mtime 을 키로 캐시한다 — 재생성되면 즉시 새 값."""
    try:
        mtime = os.path.getmtime(map_path)
    except OSError:
        return None
    with _issue_map_count_lock:
        hit = _issue_map_count_cache.get(map_path)
        if hit and hit[0] == mtime:
            return hit[1]
    count = None
    try:
        with open(map_path, encoding="utf-8", errors="replace") as f:
            head = f.read(_ISSUE_MAP_HEAD_BYTES)
        m = _ISSUE_MAP_COUNT_BASE_RE.search(head) or _ISSUE_MAP_COUNT_ANY_RE.search(head)
        if m:
            count = max(int(m.group(1)) - int(m.group(2)), 0)
    except OSError:
        count = None
    with _issue_map_count_lock:
        _issue_map_count_cache[map_path] = (mtime, count)
    return count


def _issue_open_count(cwd: str):
    """cwd 기준 미완료 이슈 수 — 이슈맵 집계(Issue623). 맵이 없으면 None(카드 배지 `–`).
    맵 탐색·30초 TTL 은 `_issue_map_scan` 을 공유한다(아이콘·stale 과 같은 파일을 본다)."""
    path = _issue_map_scan(cwd)[0]
    return _issue_map_open_count(path) if path else None


# ── 프로젝트 그룹(pm-group) — server 래퍼가 base(REPO_ROOT 기본값)를 호출 시점에 읽어 넘긴다 ─────────────
def projects_map_groups_read(base: str) -> tuple:
    """GET /projects-map/groups → (status, {groups:{name:{desc,members}}, projects:{id:name}})."""
    rc, out, err = _pm_group_run(base, ["--json"])
    if rc != 0:
        return 500, {"error": err or "pm-group --json 실패"}
    try:
        return 200, json.loads(out)
    except ValueError as e:
        return 500, {"error": f"pm-group 출력 해석 실패: {e}"}


def projects_map_groups_apply(base: str, body: dict) -> tuple:
    """POST /projects-map/groups — op=add|set|rm. 입력은 pm-group 인자로 가기 전에 형태만 거르고,
    성립 기준(이름 규칙·구성원 2개 이상·레지스트리 존재)은 pm-group 이 판정한다."""
    op = body.get("op") if isinstance(body, dict) else None
    name = body.get("name") if isinstance(body, dict) else None
    if op not in ("add", "set", "rm"):
        return 400, {"error": "op 는 add|set|rm 중 하나"}
    if not isinstance(name, str) or not _PMG_NAME_RE.match(name):
        return 400, {"error": "그룹 이름 규칙 위반 — 소문자로 시작하는 [a-z0-9-] (kebab)"}
    if op == "rm":
        args = ["rm", name]
    else:
        members = body.get("members")
        desc = body.get("desc")
        if not isinstance(members, list) or not all(isinstance(m, str) and _PMG_ID_RE.match(m) for m in members):
            return 400, {"error": "members 는 프로젝트 번호 문자열 목록"}
        if desc is not None and (not isinstance(desc, str) or len(desc) > 300 or "\n" in desc):
            return 400, {"error": "desc 는 300자 이하 한 줄"}
        args = [op, name, *members]
        if desc is not None:
            args += ["--desc", desc]
    rc, _out, err = _pm_group_run(base, args)
    if rc != 0:
        return 400, {"error": err or f"pm-group rc={rc}"}
    return 200, {"status": "ok"}
