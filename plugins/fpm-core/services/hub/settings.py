"""hub 설정 — hub_setting.yml 경량 로더(mtime 캐시)·설정 모달 스키마·raw 로더·검증·원자적 쓰기 (Issue699 U3 · 설계 hub-server-modules.md 2.2 U3).

server.py 에서 **원문 그대로** 떼어낸 모듈 수준 상수·함수다. server 는 같은 이름으로 재노출한다(`from settings import …`).
방향 규칙(설계 2.1 2항): hub_core 와 stdlib 만 import 한다 — server 를 import 하지 않는다.

패치 지점(R1·R2) — 이 모듈이 값을 소유하는 것(A 전략: 패치 대상 이전):
  * `HUB_SETTING_FILE` — 로더·raw 로더·쓰기가 읽는다. 테스트는 `settings.HUB_SETTING_FILE = path` 로 패치한다
    (종전 `server.HUB_SETTING_FILE = path` 는 이동 뒤 효과가 없다 → 4개 테스트를 같은 변경에서 고쳤다).
    server 쪽 `server.HUB_SETTING_FILE`·`server.HUB_SETTING_ORG_FILE` 은 모듈 `__getattr__` 로 **현재 값 읽기 호환**만 한다 —
    server 본문은 `settings.HUB_SETTING_FILE` 로 호출 시점에 읽는다(맨 이름 읽기 0).
  * `_hub_setting_cache`·`_hub_setting_cache_mtime` — 이 모듈 안에서만 재바인딩된다(`global`).
`_load_hub_setting` 패치(`server._load_hub_setting = …`)는 **server 안 읽기**(피드 버퍼·Handler)에 닿는다 — 이 모듈 안에는 호출자가 없다(B: 읽는 쪽이 server 이름을 호출 시점에 조회).
경로 상수는 import 시점 값 `hub_core.HUB_REPO_ROOT` 에서 유도한다(server.REPO_ROOT 와 같은 출처).
"""

import os
import re
import tempfile

from hub_core import HUB_REPO_ROOT, LOG_LEVELS, log, log_state

# Issue42: hub 활동 피드 — hub_setting.yml 설정 + hook 이벤트 버퍼.
# data/hub_setting.yml 은 사용자 설정(git 추적), data/hub/hook-feed.json 은 런타임 상태(gitignore).
HUB_SETTING_FILE = os.path.join(HUB_REPO_ROOT, "data", "hub_setting.yml")
# 설정 기본값 SSOT 템플릿 — 설정창 연필(✏️ 기본값 대비 변경) 판정의 1차 기준.
# hub_setting.yml 에서 키가 지워졌을 때의 복원 참조본이기도 함.
HUB_SETTING_ORG_FILE = os.path.join(HUB_REPO_ROOT, "data", "hub_setting_org.yml")
HUB_SETTING_DEFAULTS = {"feed_limit": 100, "feed_default_visible": True, "feed_poll_interval": 5,
                        "feed_show_project_emoji": True, "feed_show_project_name": True,
                        "card_limit": 40, "search_limit": 200, "live_session_limit": 6,
                        # Issue141: bind 주소 (문자열). env HTM_SERVER_HOST 미설정 시 사용.
                        "bind_host": "127.0.0.1",
                        # Issue267: 외부 통지 URL host (QR·hook 렌더). 빈 문자열=미설정(소비처 fallback).
                        #   과거 DEFAULTS 누락으로 _load_hub_setting 가 스킵 → _handle_qr 이 advertise_host 를
                        #   못 읽고 LAN IP 로 폴백하던 잠복 버그. 등재하여 정상 파싱. 권장값=MagicDNS hostname.
                        "advertise_host": "",
                        # allow_server_list: source-IP allowlist 게이트 토글 (bind_host 와 분리).
                        #   true(기본)=비루프백 bind 시 Servers.md(check=O)+self allowlist 적재.
                        #   false=bind_host(self)만 허용 → 외부 source IP 전부 차단. 변경 시 restart.
                        "allow_server_list": True,
                        # allow_list: hub_setting.yml inline source-IP allowlist (IP/CIDR 리스트).
                        #   Servers.md 와 additive(병합) — 추가 grant. 호스트명 미지원(IP/CIDR 만, DNS 비의존).
                        #   yml 표기: allow_list: [192.168.0.5, 192.168.0.0/24]. yml 전용(UI 미편집). 변경 시 restart.
                        "allow_list": [],
                        # Issue379: 수신 이름(Host 헤더) 게이트. true(기본)=known 집합 밖 이름은 421.
                        #   known = bind_host + advertise_host + localhost + hostname(+.local) + extra_hosts.
                        #   IP 리터럴 Host 는 항상 통과(잠김 방지). 변경 시 restart.
                        "host_gate": True,
                        # Issue379: 수신 허용 이름 추가분(리버스 프록시 도메인 등). yml 전용. 변경 시 restart.
                        "extra_hosts": [],
                        # Issue159: 활성세션 정렬 — updated(최근갱신순) / created(세션 시작순 고정)
                        #   / project(Projects.md 번호순, 미등록 cwd 는 끝)
                        "live_session_order": "updated",
                        # Issue166: 명령(프롬프트) 전 빈 live 세션 표시 여부.
                        #   false(기본)=전체 숨김 / true=프로젝트당 최신 1개 표시(Issue136 dedup)
                        "live_session_show_empty": False,
                        # Issue277: 활성세션 행 세션 ID 복사 버튼(📋) 표시 여부. true(기본)=표시.
                        "live_session_copy_button": True,
                        # Issue279: 새 피드 도착 시 헤더 토글 아이콘 깜빡임(🙉↔🙈). true(기본)=on.
                        "feed_blink_on_new": True,
                        # Issue169: hub UI 언어 — en(영어, 기본) / ko(한국어). 설계: _doc_arch/localization.md
                        "language": "en",
                        # Issue194: hub 내부 탭 렌더 모드. 설계: _doc_arch/hub_internal_tabs.md
                        #   render_tab_mode: browser-tab(OS 탭) / hub-internal(기본·/hub-shell iframe 탭, Issue201)
                        "render_tab_mode": "hub-internal",
                        "tab_close_shortcut": "alt+w",
                        "hub_single_window": True,
                        "hub_lease_ttl": 30,
                        # Issue673: ..ask 질문을 새 탭 대신 떠 있는 /hub 대시보드 위 iframe 모달로 얹는다.
                        #   기본 false — hook(prj3)이 `delivered` 를 읽기 전에 켜면 모달과 새 탭이 둘 다 뜬다(짝 이슈와 함께 켠다).
                        "ask_inpage_modal": False,
                        # Issue237: 원격 브라우저 → Remote-SSH 연결 VSCode 에디터 열기.
                        #   비루프백 source IP 의 open-project/open-session 요청에 한해 서버 `open` 대신
                        #   vscode-remote://ssh-remote+<alias><path> URI 를 반환 → 브라우저가
                        #   window.location 으로 발사, 클라이언트측(브라우저 머신) VSCode 가 이미 연결된
                        #   Remote-SSH 창을 재사용해 연다. 빈 문자열(기본)=원격 분기 비활성(host-local open 폴백).
                        #   값=클라이언트 ~/.ssh/config 의 이 서버 Host alias (예: gl).
                        "ssh_remote_alias": "",
                        # Issue288: 자동 렌더(hook 경로)의 Simple Browser 전면화 가드.
                        #   gate(기본)=다른 프로젝트 VSCode 창이 전면이면 open skip(포커스 탈취 방지)
                        #   / always=구 동작(항상 전면화) / never=자동 오픈 안 함(등록·채팅 URL 만).
                        #   hub 페이지 클릭 경로(/open-project·/open-session)는 이 설정과 무관.
                        "simple_browser_focus": "gate",
                        # Issue258: 서버 로그 상세도 — VERBOSE/DEBUG/INFO(기본)/WARNING/ERROR/CRITICAL.
                        #   값 미만 레벨 로그 억제. Chrome AX 크래시 직전 이벤트 타임라인 수집 시 VERBOSE 로 상향.
                        "log_level": "INFO",
                        # Issue353_2 M2-e: 라이브 표시 모드 — auto(기본)/live-tab/browser-tab.
                        #   live-tab   = 세션당 라이브 뷰 1탭에 계속 append (기본 UX)
                        #   browser-tab= 턴마다 아카이브 md 문서를 새 탭으로 (구 동작)
                        #   auto       = live-tab 로 시작하되 브라우저가 열화(메모리·DOM 노드·
                        #                렌더 시간)를 보고하면 그 탭을 browser-tab 으로 강등
                        "render_display": "auto",
                        # 강등 임계 — DOM 노드 수 / 렌더 1회 소요(ms) / JS 힙 사용률(%)
                        "live_degrade_nodes": 12000,
                        "live_degrade_render_ms": 400,
                        "live_degrade_heap_pct": 85,
                        # Issue353_3 M3: 적응형 렌더 게이트 — always/short/page(기본)/doc.
                        #   판정 주체는 **서버 규칙 엔진**(메일박스 실측)이다. LLM 자율 판정을
                        #   쓰지 않으므로 지시문 드리프트가 없다. 상세: services/hub/render_gate.py
                        "auto_render": "page"}
_hub_setting_cache: dict = {}
_hub_setting_cache_mtime: float = 0.0


def _parse_yml_list(val: str) -> list:
    """경량 인라인 리스트 파서 — `[a, b, c]` 또는 `a, b, c` → ['a','b','c'].
    각 항목 따옴표·공백 제거, 빈 항목 drop. stdlib-only(외부 yaml 비의존)."""
    s = val.strip()
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1]
    return [x.strip().strip('"').strip("'") for x in s.split(",") if x.strip()]


def _load_hub_setting() -> dict:
    """data/hub_setting.yml 의 flat key:value 설정 로드 (mtime 캐시, _load_projects_colors 패턴).
    `#` 주석·빈 줄 무시. true/false·정수 캐스팅. 파일 부재·파싱 실패 시 코드 내장 기본값 사용 —
    외부 yaml 의존 없는 stdlib-only 경량 파서."""
    global _hub_setting_cache, _hub_setting_cache_mtime
    try:
        st = os.stat(HUB_SETTING_FILE)
    except FileNotFoundError:
        return dict(HUB_SETTING_DEFAULTS)
    if st.st_mtime == _hub_setting_cache_mtime and _hub_setting_cache:
        return _hub_setting_cache
    setting = dict(HUB_SETTING_DEFAULTS)
    try:
        with open(HUB_SETTING_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if not line or ":" not in line:
                    continue
                key, _, val = line.partition(":")
                key, val = key.strip(), val.strip()
                if key not in HUB_SETTING_DEFAULTS:
                    continue
                if isinstance(HUB_SETTING_DEFAULTS[key], bool):
                    setting[key] = (val.lower() == "true")
                elif isinstance(HUB_SETTING_DEFAULTS[key], list):
                    setting[key] = _parse_yml_list(val)  # allow_list 등 리스트 키
                elif isinstance(HUB_SETTING_DEFAULTS[key], str):
                    # bind_host 는 스칼라 또는 `[a, b]` 리스트 허용(멀티 bind).
                    if key == "bind_host" and val.strip().startswith("["):
                        setting[key] = _parse_yml_list(val)
                    else:
                        setting[key] = val  # Issue141: 문자열 키(bind_host 등) 그대로
                else:
                    try:
                        setting[key] = int(val)
                    except ValueError:
                        pass
    except Exception as e:
        log(f"_load_hub_setting failed: {e}")
        return _hub_setting_cache or dict(HUB_SETTING_DEFAULTS)
    _hub_setting_cache = setting
    _hub_setting_cache_mtime = st.st_mtime
    _apply_log_level(setting)  # Issue258: log_level → log_state.threshold 갱신
    return setting


def _apply_log_level(setting: dict) -> None:
    """Issue258: hub_setting.yml log_level → log_state.threshold(홀더) 반영.
    log() 가 _load_hub_setting() 을 직접 호출하면 재귀(로더 실패 시 log() 호출)라
    로더가 임계값을 전역에 push 하는 단방향 구조."""
    log_state.threshold = LOG_LEVELS.get(str(setting.get("log_level", "INFO")).upper(), 2)


# Issue168: 설정 모달 UI 스키마 — ⚙️ 버튼이 여는 인앱 3탭 설정창의 분류·위젯·유효값·적용방식.
#   탭(tab): basic(기본)/session(세션관리)/advanced(고급)
#   위젯(widget): toggle(bool)/select/number/text
#   적용(apply): auto(server.py mtime 재로드) / hook(글로벌 hook grep, 다음 렌더 turn) / restart(서버 재시작 필요)
#   분류 SSOT: _doc_arch/hub_settings_ui.md (본 상수는 그 미러)
HUB_SETTING_SCHEMA = [
    # 탭 1: 기본 — 브라우저·언어 + 탭 동작 (Issue197: render·tab 키 advanced 이동 → Issue268:
    #   browser_tab_reuse 와의 혼동 해소를 위해 render_tab_mode 만 basic 복귀)
    {"key": "default_browser", "tab": "basic", "widget": "select",
     "options": ["firefox", "chrome", "edge", "safari", "ego"], "allow_custom": True,
     "apply": "hook", "comment": "Claude Code(렌더 hook)가 렌더 결과·hub 페이지를 열 때 사용할 브라우저 — firefox/chrome/edge/safari/ego 또는 .app 절대경로 (ego=ego lite, prj3#Issue533. 자동화 엔진과 같은 앱이나 사용자 창과 에이전트 task space 는 분리된다)"},
    # Issue170: 3-way 브라우저 자동 open 동작 (구 browser_focus 대체, off/background/foreground).
    {"key": "browser_open", "tab": "basic", "widget": "select",
     "options": ["off", "background", "foreground"],
     "apply": "hook", "comment": "Claude Code(렌더 hook)가 렌더 후 브라우저를 자동으로 열지 — off=열지 않고 채팅에 URL만 표시 / background=열되 포커스 미탈취(open -g) / foreground=열고 포커스 이동"},
    {"key": "browser_tab_reuse", "tab": "basic", "widget": "toggle",
     "apply": "hook", "comment": "Claude Code(렌더 hook)가 /hub 페이지를 열 때 OS 브라우저의 기존 fpm-hub 명명 탭을 재사용할지 — on=기존 탭 재사용 / off=매번 새 탭. ⚠️ Chrome/Edge/Safari 전용(AppleScript 탭 제어) — Firefox·커스텀 앱은 탭 제어 미지원이라 비활성 (Issue272). OS 브라우저 탭 전용 — hub 내부 탭바('렌더 표시 방식')와 무관. 렌더(..show/..ask) 결과는 값과 무관하게 항상 새 탭"},
    # Issue194: 렌더 표시 방식 — OS 브라우저 탭 vs hub 쉘 내부 iframe 탭 (Issue268: advanced→basic 복귀)
    {"key": "render_tab_mode", "tab": "basic", "widget": "select",
     "options": ["browser-tab", "hub-internal"],
     "apply": "hook", "comment": "Claude Code 렌더 결과를 여는 위치 — browser-tab=OS 브라우저 새 탭/창(기본) / hub-internal=hub 화면(/hub-shell) 상단 내부 탭바에 iframe 으로 열림(OS 새 탭 미생성). 내부 탭을 쓰려면 hub-internal 선택. 세부 옵션(탭 닫기 단축키·단일 창 강제·리스 TTL)은 고급 탭"},
    # Issue169: hub UI 언어 (en/ko). 저장 후 hub 페이지 reload 시 반영. 설계: _doc_arch/localization.md
    {"key": "language", "tab": "basic", "widget": "select",
     "options": ["en", "ko"],
     "apply": "auto", "comment": "hub 서버가 hub UI 를 그릴 때 쓰는 언어 — en(영어, 기본)/ko(한국어). 저장 후 페이지 reload 시 반영"},
    # 탭 2: 세션관리(표시) — 세션·피드·카드 표시 (전부 server.py 소비 → auto). Issue197: 피드 키 일원화
    {"key": "live_session_limit", "tab": "session", "widget": "number", "min": 0,
     "apply": "auto", "comment": "hub 화면 활성 세션 카드 1장에 표시할 최대 행 수 (0=무제한)"},
    {"key": "live_session_order", "tab": "session", "widget": "select",
     "options": ["updated", "created", "project"],
     "apply": "auto", "comment": "hub 화면 활성 세션 카드 정렬 기준 — updated(최근 갱신순)/created(생성순)/project(프로젝트순)"},
    {"key": "live_session_show_empty", "tab": "session", "widget": "toggle",
     "apply": "auto", "comment": "hub 화면에 아직 명령이 없는 빈 live 세션도 표시할지 (false=숨김)"},
    {"key": "card_limit", "tab": "session", "widget": "number", "min": 0,
     "apply": "auto", "comment": "hub 화면에 표시할 htm 렌더 카드 최대 수 (0=무제한)"},
    {"key": "search_limit", "tab": "session", "widget": "number", "min": 0,
     "apply": "auto", "comment": "hub 서버가 디스크 재스캔 시 디렉토리당 읽는 파일 상한 (0=무제한)"},
    # Issue352: htm registry 자동 만료 — 목록 무한 누적 차단 (정책 SSOT htm-lifecycle-design.md)
    {"key": "htm_registry_keep", "tab": "session", "widget": "number", "min": 0,
     "apply": "auto", "comment": "hub 문서 목록에 무조건 남길 최신 문서 수 (mtime 최신순). 이 개수를 넘는 오래된 문서는 '보존 기간'을 지나면 목록에서 자동으로 빠진다 — 파일은 지우지 않으므로 '디스크 재스캔'으로 되살릴 수 있다"},
    {"key": "htm_registry_age_days", "tab": "session", "widget": "number", "min": 0,
     "apply": "auto", "comment": "hub 문서 보존 기간(일). '무조건 남길 수'를 넘는 문서 중 이 기간 안에 만들어진 것만 목록에 남는다. 두 값이 모두 0이면 자동 정리를 하지 않는다(무한 누적)"},
    # 피드 키 묶음 (Issue197: feed_default_visible basic→session, feed_poll_interval advanced→session)
    {"key": "feed_default_visible", "tab": "session", "widget": "toggle",
     "apply": "auto", "comment": "hub 화면 첫 접속 시 피드 사이드바를 펼쳐 보일지"},
    {"key": "feed_limit", "tab": "session", "widget": "number", "min": 1,
     "apply": "auto", "comment": "hub 서버가 피드에 보관·표시하는 최대 항목 수"},
    {"key": "feed_poll_interval", "tab": "session", "widget": "number", "min": 1,
     "apply": "auto", "comment": "브라우저(hub 화면)가 피드를 다시 가져오는 폴링 주기(초, 참고값)"},
    {"key": "feed_show_project_emoji", "tab": "session", "widget": "toggle",
     "apply": "auto", "comment": "hub 화면 피드 항목에 프로젝트 이모지를 표시할지"},
    {"key": "feed_show_project_name", "tab": "session", "widget": "toggle",
     "apply": "auto", "comment": "hub 화면 피드 항목에 프로젝트명을 표시할지"},
    # 탭 3: 고급 — 렌더·탭 + 네트워크 (Issue197: render·tab 키 basic→advanced 이동,
    #   Issue268: render_tab_mode 는 basic 복귀 — 나머지 탭 세부 키는 잔류)
    # 렌더·탭 동작
    # Issue295: 표면(surface) 축 분리 — vscode 값 신설, hub 는 원뜻(hub http URL + 외부 브라우저) 복원
    {"key": "render_target", "tab": "advanced", "widget": "select",
     "options": ["local-open", "hub", "vscode", "both"],
     "apply": "hook", "comment": "Claude Code(렌더 hook)가 ..show 렌더 결과를 표시하는 경로 — local-open=로컬 file:// 를 외부 브라우저로 열기 / hub=hub 서버 http URL 을 외부 브라우저로 열기 / vscode=외부 브라우저 open 금지, VSCode Simple Browser 패널에 렌더(+채팅 URL fallback) / both=local-open + hub URL 병기. ⚠️ URL 형식(file:// vs http)과 표면(외부 브라우저 vs VSCode 패널)은 별개 축 — vscode 만 표면을 바꿈"},
    # Issue288: 자동 렌더의 VSCode 전면화 가드 (클릭 경로 /open-project·/open-session 은 무관)
    {"key": "simple_browser_focus", "tab": "advanced", "widget": "select",
     "options": ["gate", "always", "never"],
     "apply": "auto", "comment": "Claude Code 자동 렌더가 Simple Browser 패널을 열며 VSCode 창을 전면화할지 — gate(기본)=사용자가 다른 프로젝트 VSCode 창에서 작업 중이면 열지 않음(타이핑 중 포커스 탈취 방지) / always=항상 전면화(구 동작) / never=자동 오픈 안 함(문서 등록·채팅 URL 만). hub 페이지 버튼 클릭으로 여는 경로는 이 설정과 무관하게 항상 열림"},
    {"key": "tab_close_shortcut", "tab": "advanced", "widget": "text",
     "apply": "auto", "comment": "hub 화면 내부 탭을 닫는 단축키 ([ctrl+][alt+][shift+][meta+]<key>). ⚠️ ctrl+w/meta+w 는 브라우저가 선점할 수 있음"},
    # Issue194: hub 내부 탭 모드(render_tab_mode=hub-internal) 단일 창 강제
    {"key": "hub_single_window", "tab": "advanced", "widget": "toggle",
     "apply": "auto", "comment": "hub 서버가 호스트(source-IP)당 hub 쉘 창을 1개로 강제할지 — true=2번째 창에 takeover 안내 / false=다중 창 허용"},
    {"key": "hub_lease_ttl", "tab": "advanced", "widget": "number", "min": 5,
     "apply": "auto", "comment": "hub 서버가 hub 쉘 리스를 회수하기까지의 heartbeat 만료(초). 브라우저의 SSE keepalive 가 이 시간 이상 끊기면 회수"},
    # 네트워크
    # Issue426: 이 둘은 **짝**이다 — 외부 기기에서 hub 를 열려면 양쪽 다 필요하다.
    #   종전 설명은 서로를 가리키지 않아, 접속이 안 될 때 어느 쪽 문제인지 알 수 없었다
    #   (실발생: fg1 이 bind_host=127.0.0.1 이라 안 열렸는데 설정창만 봐선 원인 불명).
    #   "tailscale" 이라는 단어도 어디에도 없어 검색으로도 못 찾았다.
    {"key": "bind_host", "tab": "advanced", "widget": "text",
     "apply": "restart", "comment": "hub 서버가 listen 할 네트워크 인터페이스. 127.0.0.1=루프백 전용(이 PC 에서만 열림) / LAN IP=같은 공유기 안 기기 허용 / 0.0.0.0=전 인터페이스 / [a, b]=멀티. ⚠️ 다른 기기(폰·노트북)에서 접속이 안 되면 대개 여기가 127.0.0.1 이다 — 열어도 안 되면 짝인 advertise_host 를 함께 확인. 변경 시 서버 restart 필요"},
    {"key": "advertise_host", "tab": "advanced", "widget": "text", "optional": True,
     "apply": "hook", "comment": "외부 기기에서 이 hub 를 열 주소(호스트명·IP). 채팅 링크와 /healthz 의 advertise_url 에 쓰인다. 비워 두면 링크를 만들지 않는다(=외부 공유 안 함). ⚠️ bind_host=0.0.0.0 이면 생략 금지. 【Tailscale 을 쓴다면】 LAN IP 는 DHCP 로 바뀌므로 MagicDNS 이름 {host}.{tailnet}.ts.net 을 권장 — 설정 https://tailscale.com/kb/1081/magicdns (macOS 는 자기 이름 해석에 /etc/resolver/{tailnet}.ts.net → nameserver 100.100.100.100 필요). Tailscale 은 선택이며 안 쓰면 LAN IP 나 호스트명을 넣으면 된다"},
    {"key": "allow_server_list", "tab": "advanced", "widget": "toggle",
     "apply": "restart", "comment": "hub 서버 접속 허용 게이트 (source-IP 기준) — true=Servers.md 화이트리스트+자기 자신 허용 / false=자기 자신(bind_host)만 허용, 외부 전부 차단. 변경 시 서버 restart 필요"},
    # Issue379: 수신 이름(Host 헤더) 게이트 — 위 source-IP 게이트의 짝
    {"key": "host_gate", "tab": "advanced", "widget": "toggle",
     "apply": "restart", "comment": "hub 서버 접속 허용 게이트 (수신 이름=Host 헤더 기준) — true(기본)=bind_host·advertise_host·localhost·hostname(.local)·extra_hosts 만 허용하고 그 외 이름은 421 거부(DNS rebinding 방어) / false=모든 이름 허용(종전). IP 리터럴 Host 는 항상 통과. 변경 시 서버 restart 필요"},
    {"key": "ssh_remote_alias", "tab": "advanced", "widget": "text", "optional": True,
     "apply": "auto", "comment": "hub 서버가 원격 브라우저의 open-project/open-session 요청에 vscode-remote://ssh-remote+<alias> 링크로 응답할 때 쓰는 SSH alias (클라이언트 ~/.ssh/config 의 Host 이름, ex: gl). 빈 값=비활성"},
    # Issue277: 활성세션 행 세션 ID 복사 버튼(📋) 표시 여부
    {"key": "live_session_copy_button", "tab": "advanced", "widget": "toggle",
     "apply": "auto", "comment": "hub 화면 활성 세션 행 X(닫기) 왼쪽에 세션 ID 복사 버튼(📋)을 표시할지 — true(기본)=표시 / false=숨김. /cc-session id 없이 hub 에서 바로 sid 복사"},
    # Issue279: 새 피드 도착 시 헤더 활동피드 토글 아이콘 깜빡임
    {"key": "feed_blink_on_new", "tab": "advanced", "widget": "toggle",
     "apply": "auto", "comment": "새 활동피드 항목이 도착하면 헤더 토글 아이콘(🙉↔🙈)을 잠깐 깜빡여 알림 — true(기본)=on / false=off"},
    # Issue673: ..ask 인페이지 모달 (기본 off — hook 의 `delivered` 분기가 반영된 뒤에 켠다)
    {"key": "ask_inpage_modal", "tab": "advanced", "widget": "toggle",
     "apply": "auto", "comment": "..ask 질문을 새 탭 대신 떠 있는 hub 대시보드(/hub) 위 중앙 모달로 띄울지 — true=대시보드가 보이는 상태로 열려 있으면 모달(새 탭 없음) / false(기본)=종전대로 새 탭. ⚠️ 켜기 전에 hook 이 /ask-register 응답의 delivered 를 읽도록 갱신돼 있어야 한다(아니면 모달과 새 탭이 둘 다 뜸)"},
]
HUB_SETTING_SCHEMA_BY_KEY = {s["key"]: s for s in HUB_SETTING_SCHEMA}
# advertise_host 는 yml 에서 기본 주석 처리(`# advertise_host: ...`)된 optional 키.
_HOST_RE = re.compile(r"^[A-Za-z0-9._\-]*$")


def _cast_setting_value(schema: dict, val: str):
    """raw 문자열 val 을 schema widget 기준 타입으로 캐스팅."""
    w = schema["widget"]
    if w == "toggle":
        return val.lower() == "true"
    if w == "number":
        try:
            return int(val)
        except ValueError:
            return 0
    return val  # select / text → 문자열 그대로


def _load_hub_setting_raw() -> dict:
    """Issue168: hub_setting.yml 의 **모든** 스키마 키 현재값을 반환 (HUB_SETTING_DEFAULTS
    화이트리스트 제한 없이 — browser_*·render_target·advertise_host 등 hook 소비 키 포함).
    주석 처리된 optional 키(advertise_host)는 미설정(빈 문자열)으로 반환. server.py 의
    _load_hub_setting 캐시와 독립 — 파일 직독."""
    values = {}
    # 스키마 기본값(파일에 라인 없을 때 폴백): toggle→False, number→0, str→""
    for s in HUB_SETTING_SCHEMA:
        if s["widget"] == "toggle":
            values[s["key"]] = bool(HUB_SETTING_DEFAULTS.get(s["key"], False))
        elif s["widget"] == "number":
            values[s["key"]] = int(HUB_SETTING_DEFAULTS.get(s["key"], 0))
        else:
            values[s["key"]] = str(HUB_SETTING_DEFAULTS.get(s["key"], ""))
    try:
        with open(HUB_SETTING_FILE, encoding="utf-8") as f:
            for line in f:
                # 주석 전용 라인은 무시 (optional 키 주석은 미설정 의미 → 폴백 유지)
                stripped = line.lstrip()
                if stripped.startswith("#") or ":" not in stripped:
                    continue
                body = line.split("#", 1)[0].strip()  # inline 주석 제거
                if ":" not in body:
                    continue
                key, _, val = body.partition(":")
                key, val = key.strip(), val.strip()
                if key in HUB_SETTING_SCHEMA_BY_KEY:
                    values[key] = _cast_setting_value(HUB_SETTING_SCHEMA_BY_KEY[key], val)
    except FileNotFoundError:
        pass
    except Exception as e:
        log(f"_load_hub_setting_raw failed: {e}")
    return values


def _load_hub_setting_org() -> dict:
    """data/hub_setting_org.yml(기본값 SSOT 템플릿)의 스키마 키 값을 반환.
    설정창 연필(기본값 대비 변경) 판정의 1차 기준. 파일 부재·파싱 실패 시 빈 dict
    반환 → 호출측이 HUB_SETTING_DEFAULTS/위젯 자연기본으로 fallback."""
    values = {}
    try:
        with open(HUB_SETTING_ORG_FILE, encoding="utf-8") as f:
            for line in f:
                stripped = line.lstrip()
                if stripped.startswith("#") or ":" not in stripped:
                    continue
                body = line.split("#", 1)[0].strip()
                if ":" not in body:
                    continue
                key, _, val = body.partition(":")
                key, val = key.strip(), val.strip()
                if key in HUB_SETTING_SCHEMA_BY_KEY:
                    values[key] = _cast_setting_value(HUB_SETTING_SCHEMA_BY_KEY[key], val)
    except FileNotFoundError:
        log(f"_load_hub_setting_org: {HUB_SETTING_ORG_FILE} 부재 — 내장 기본값 fallback")
    except Exception as e:
        log(f"_load_hub_setting_org failed: {e}")
    return values


def _validate_setting(schema: dict, val) -> str:
    """단일 키 값 검증. 통과 시 None, 실패 시 에러 문자열."""
    w = schema["widget"]
    if w == "toggle":
        if not isinstance(val, bool):
            return f"{schema['key']}: bool required"
    elif w == "number":
        if not isinstance(val, int) or isinstance(val, bool):
            return f"{schema['key']}: integer required"
        if val < schema.get("min", 0):
            return f"{schema['key']}: must be >= {schema.get('min', 0)}"
    elif w == "select":
        if val in schema["options"]:
            return None
        if schema.get("allow_custom") and isinstance(val, str) and val.startswith("/") and val.endswith(".app"):
            return None
        return f"{schema['key']}: must be one of {schema['options']} (or .app path)"
    elif w == "text":
        if not isinstance(val, str):
            return f"{schema['key']}: string required"
        if not schema.get("optional") and not val:
            return f"{schema['key']}: required"
        if not _HOST_RE.match(val):
            return f"{schema['key']}: invalid host chars"
    return None


def _setting_to_yml_value(schema: dict, val) -> str:
    """파이썬 값 → yml 표기 문자열."""
    if schema["widget"] == "toggle":
        return "true" if val else "false"
    return str(val)


def _write_hub_setting(payload: dict, client_mtime: float = None):
    """Issue168: payload(변경 diff)를 hub_setting.yml 에 주석 보존하며 기록.
    라인 in-place 치환(inline 주석 보존) + temp→os.replace 원자적 쓰기.
    반환 (ok, restart_required, status_code, err)."""
    if not isinstance(payload, dict) or not payload:
        return False, [], 400, "empty payload"
    # 1. 키 화이트리스트 + 값 검증
    for key, val in payload.items():
        sc = HUB_SETTING_SCHEMA_BY_KEY.get(key)
        if sc is None:
            return False, [], 400, f"unknown key: {key}"
        err = _validate_setting(sc, val)
        if err:
            return False, [], 400, err
    # 2. 위험 조합 차단: 결과 bind_host=0.0.0.0 + advertise_host 빈값
    cur = _load_hub_setting_raw()
    merged = dict(cur)
    merged.update(payload)
    if merged.get("bind_host") == "0.0.0.0" and not (merged.get("advertise_host") or "").strip():
        return False, [], 400, "bind_host 0.0.0.0 requires advertise_host (URL 좀비 가드)"
    # 3. 동시편집 감지 (선택): client_mtime 제공 시 현재 mtime 과 비교
    try:
        cur_mtime = os.stat(HUB_SETTING_FILE).st_mtime
    except FileNotFoundError:
        return False, [], 500, "hub_setting.yml not found"
    if client_mtime is not None and abs(cur_mtime - float(client_mtime)) > 1e-6:
        return False, [], 409, "file changed externally — reload"
    # 4. 라인 in-place 치환
    try:
        with open(HUB_SETTING_FILE, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError as e:
        return False, [], 500, f"read failed: {e}"

    active_re = re.compile(r"^(\s*)([a-z_]+)(\s*:\s*)(\S+)(\s*#.*)?(\r?\n?)$")
    comment_re = re.compile(r"^(\s*)#\s*([a-z_]+)(\s*:\s*)(\S+)(\s*#.*)?(\r?\n?)$")
    handled = set()
    out = []
    for line in lines:
        m = active_re.match(line)
        if m and m.group(2) in payload:
            key = m.group(2)
            sc = HUB_SETTING_SCHEMA_BY_KEY[key]
            new_val = (payload[key] or "").strip() if sc["widget"] == "text" else payload[key]
            # optional text 키가 빈값 → 라인을 다시 주석 처리
            if sc["widget"] == "text" and sc.get("optional") and not new_val:
                out.append(f"{m.group(1)}# {key}{m.group(3)}{m.group(4)}{m.group(5) or ''}{m.group(6)}")
            else:
                yval = _setting_to_yml_value(sc, new_val)
                out.append(f"{m.group(1)}{key}{m.group(3)}{yval}{m.group(5) or ''}{m.group(6)}")
            handled.add(key)
            continue
        cm = comment_re.match(line)
        if cm and cm.group(2) in payload and cm.group(2) not in handled:
            key = cm.group(2)
            sc = HUB_SETTING_SCHEMA_BY_KEY[key]
            new_val = (payload[key] or "").strip()
            if new_val:
                # 주석 → 활성화
                yval = _setting_to_yml_value(sc, new_val)
                out.append(f"{cm.group(1)}{key}{cm.group(3)}{yval}{cm.group(5) or ''}{cm.group(6)}")
                handled.add(key)
                continue
            # 빈값 → 주석 라인 유지 (미설정)
            handled.add(key)
        out.append(line)
    # 5. payload 에 있으나 파일에 라인 없는 키 → 파일 끝 append
    tail = []
    for key, val in payload.items():
        if key in handled:
            continue
        sc = HUB_SETTING_SCHEMA_BY_KEY[key]
        if sc["widget"] == "text" and sc.get("optional") and not (val or "").strip():
            continue  # 미설정 optional → append 안 함
        tail.append(f"{key}: {_setting_to_yml_value(sc, val)}\n")
    if tail:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.extend(tail)
    # 6. 원자적 쓰기
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(HUB_SETTING_FILE), prefix=".hub_setting_", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.writelines(out)
        os.replace(tmp, HUB_SETTING_FILE)
    except OSError as e:
        return False, [], 500, f"write failed: {e}"
    # 7. restart 필요 키 집계 (값이 실제 변경된 restart 키만)
    restart_required = [k for k in payload
                        if HUB_SETTING_SCHEMA_BY_KEY[k]["apply"] == "restart" and cur.get(k) != payload[k]]
    return True, restart_required, 200, None
