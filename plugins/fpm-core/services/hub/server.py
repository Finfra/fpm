#!/usr/bin/env python3
"""
htm-server — ___pm 소유 단일 공유 daemon
- 기본 127.0.0.1 바인딩 (외부 차단). HTM_SERVER_HOST 로 옵트인 개방 (Issue141)
  → 개방 시 Servers.md(check=O) 호스트 IP allowlist 로 source-IP 게이트
- 다중 프로젝트 격리: cwd query param + md5(cwd)[:8] hash
- 프로젝트별 token + inbox + SSE subscriber 분리, 포트·프로세스는 단일

설계 SSOT: ~/_git/___pm/_doc_arch/hub_htm.md
"""

import base64  # prj3#Issue438: 봇 아이콘 SVG 를 data URI 로 인라인
import glob
import hashlib
import hmac
import html
import json
import os
import platform
import sys
import time
import uuid
import signal
import subprocess
import shutil
import re
import mimetypes
import tempfile
import socket
import sqlite3  # Issue360: Zed 로컬 db(sidebar_threads.archived) 조회 — 스레드 닫힘 판정
import ipaddress
import threading
from collections import deque
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote, quote

# Issue30: SPA JS 모듈 분리 (SESSION_SHELL_HTML 조립용 string export)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validators import validate_dashboard, DASH_WIDGET_TYPES  # noqa: E402
from spa_form import FORM_JS  # noqa: E402
from spa_widgets import WIDGET_JS  # noqa: E402
from spa_board import DASHBOARD_JS  # noqa: E402
import i18n  # noqa: E402  # Issue169: hub UI 다국어 catalog + t(key, lang)
import md_shell  # noqa: E402  # Issue353_1: md-first 셸 렌더 단일 템플릿 (M2 라이브 셸과 공유)
import mailbox  # noqa: E402  # Issue353_2: transcript tail → 세션 메일박스 (pull 스트리밍)
import render_gate  # noqa: E402  # Issue353_3: 적응형 렌더 게이트 (서버 기계 판정)
import fbot_map_v2  # noqa: E402  # prj1#Issue663_11_1: /fbot-map.json?v=2 화면 계약 (순수 변환·검증)
import fbot_review  # noqa: E402  # prj1#Issue663_11_3: 격리 배분 diff 리뷰 payload 계약 fbot-review/1 (판정·검증·쓰기 전 검사)
import fbot_review_exec  # noqa: E402  # prj1#Issue663_11_3 ⓒ: 결정 쓰기 실행기 + D-R1 쓰기 인증 + D-R6 권한(prj3 정책)
# Issue696 U0-a: 6천 줄 정적 문자열 상수는 hub_page_*.py 로 이동 — server 네임스페이스에 같은 이름으로 재노출(테스트 패치·참조 불변)
from hub_page_dash import HUB_HTML, ASK_INPAGE_JS  # noqa: E402  # Issue673: ASK_INPAGE_JS — ask_inpage_modal on 일 때만 /hub 에 주입(off 면 바이트 동일)
from hub_page_mq import _MQ_PAGE_HTML  # noqa: E402
from hub_page_shell import HUB_SHELL_HTML, ASK_MODAL_CSS, ASK_MODAL_JS, SESSION_SHELL_HTML  # noqa: E402
from hub_page_fbot import _FBOT_BOARD_CSS, _FBOT_BOARD_JS  # noqa: E402
# Issue698 U1: 순수 HTML/텍스트 유틸은 html_text.py 로 이동 — server 네임스페이스에 같은 이름으로 재노출(HUB_HEADER_CSS 는 prj3 주석이 참조)
from html_text import (  # noqa: E402,F401
    HUB_BODY_CSS, HUB_HEADER_CSS, MERMAID_RUNTIME, _CODEBLOCK_RE, _GZIP_MIN_BYTES, _H1_RE, _HEADER_CSS_RE,
    _HEADER_EL_RE, _HTML_RAW_BLOCK_RE, _HTML_TEXT_NODE_RE, _IMG_SRC_RE, _MERMAID_KEYWORDS, _MERMAID_LOADER_RE,
    _MERMAID_SCRIPT_RE, _ask_modal_snippet, _inject_before_body_end, _looks_like_mermaid, _maybe_gzip,
    _normalize_hub_body_css, _normalize_hub_header_css, _normalize_mermaid_runtime, _rewrite_mermaid_codeblocks,
    _rewrite_relative_imgs, _synthesize_hub_header, _tilde_home, _tilde_home_html,
)
# Issue698 C0: 상태 컨테이너·로그·SSE 발행·요청 헬퍼·피드 홀더는 hub_core.py 로 이동 — server 네임스페이스에 같은 이름으로 재노출
#   (테스트의 server.projects.clear()·server.cwd_hash 등 유지. 컨테이너는 같은 객체라 변경 패치가 그대로 유효)
from hub_core import (  # noqa: E402,F401
    projects_lock, projects, sse_lock, sse_subscribers, pids_lock, pids, sessions_lock, sessions,
    feed_lock, feed_state, LOG_LEVELS, LOG_EMOJI, log_state, log, cwd_hash, sse_broadcast,
    validate, get_cwd_param, get_token_param, registry_lock, load_registry, save_registry,
    _SENSITIVE_BASENAMES, _SENSITIVE_SUFFIXES, path_is_sensitive, HUB_REPO_ROOT, hub_data_dir,
)
# Issue699 U3: hub_setting.yml 로더·스키마·쓰기는 settings.py 로 이동 — 같은 이름으로 재노출. 경로 상수 HUB_SETTING_FILE/ORG_FILE 은 settings 소유(아래 `__getattr__` 가 읽기 호환)
import settings  # noqa: E402
from settings import (  # noqa: E402,F401
    HUB_SETTING_DEFAULTS, _hub_setting_cache, _parse_yml_list, _load_hub_setting, _apply_log_level,
    HUB_SETTING_SCHEMA, HUB_SETTING_SCHEMA_BY_KEY, _HOST_RE, _cast_setting_value, _load_hub_setting_raw,
    _load_hub_setting_org, _validate_setting, _setting_to_yml_value, _write_hub_setting,
)
# Issue699 U4: 열기·에디터 어댑터·포커스 게이트·SSH 원격 URI 는 open_handlers.py 로 이동 — 같은 이름으로 재노출. 경로 상수 EDITOR_SETTING_FILE/EDITOR_ICON_DIR 은 open_handlers 소유(아래 `__getattr__` 가 읽기 호환)
import open_handlers  # noqa: E402
from open_handlers import (  # noqa: E402,F401
    _platform_key, _open_cmd, _open_target, _open_editor_then_uri, _frontmost_app_window, _simple_browser_focus_skip,
    _FM_BUNDLE_EXTS, _file_manager_cmd, _reveal_in_file_manager,
    _EDITOR_APP_DEFAULT, _EDITOR_APP_CANDIDATES, _EDITOR_EXE, _EDITOR_EXE_CANDIDATES, _editor_cfg, _default_editor,
    _editor_app_name, _editor_bin, _EDITOR_SESSION_DEEPLINK, _focus_editor_cmd, _editor_icon_file, _ssh_remote_uri,
    _host_cap, _open_on_host,
)
# Issue699 U2: 이슈맵·프로젝트 맵·아이덴티티 맵·pm-group 군집은 project_maps.py 로 이동 — server 네임스페이스에 같은 이름으로 재노출
#   (캐시·락·정규식은 같은 객체라 `server._issue_map_cache.clear()` 변경 패치 유효. 빌더 패치는 `project_maps._issue_map_builder` 로)
import project_maps  # noqa: E402
from project_maps import (  # noqa: E402,F401
    ISSUE_MAP_NAME, PROJECTS_MAP_NAME, PROJECTS_MAP_BUILDER, IDENTITY_MAP_NAME, IDENTITY_BUILDER, _IDENTITY_TTL,
    _identity_stale_cache, _PMG_NAME_RE, _PMG_ID_RE, _pm_group_run, _ISSUE_MAP_MAX_UP, _ISSUE_MAP_TTL,
    _issue_map_cache, _issue_map_lock, _ISSUE_MAP_GRAPH_START, _ISSUE_MAP_GRAPH_END, _ISSUE_MAP_HEAD_BYTES,
    ISSUE_MAP_EMBED_CSS, _ISSUE_MAP_BUILDER_CANDS, _issue_map_gen_lock, _ISSUE_MAP_COUNT_BASE_RE,
    _ISSUE_MAP_COUNT_ANY_RE, _issue_map_count_cache, _issue_map_count_lock,
    _issue_map_has_graph, _issue_map_scan, _issue_map_cache_drop, _issue_map_within, _issue_map_builder,
    _issue_map_generate, _issue_map_fail_page, _issue_map_rebuild_shim, _issue_map_path, _issue_map_visible,
    _issue_map_exists, _issue_map_stale, _find_issue_md, _issue_map_open_count, _issue_open_count,
)
# Issue700 U5: aoa-mq 군집(수집·문서 조립·tick 락/소비·progress 래퍼·큐 예약)은 mq.py 로 이동 — 같은 이름으로 재노출. 값 상수(MQ_DIR·AOA_MQ_TICK·_MQ_CLASS_PATHS·_MQ_LOCK·AOA_MQ_ENQUEUE·MQ_DONE_LIMIT)는 mq 소유(아래 `__getattr__` 가 읽기 호환)
import mq  # noqa: E402
from mq import (  # noqa: E402,F401
    _mq_read_dir, _mq_policy, _mq_wip_stale_hours, _MQ_WIP_FMTS, _mq_wip_age, _mq_claimed_session, _claimed_with_view,
    _session_view_url, _MQ_CLASS_MOD, _MQ_CLASS_LOCK, _mq_classifier, _mq_collect, _MQ_DOC_ID_RE, _MQ_TAGS_RE, _MQ_ENUM_RE,
    _MQ_ENUM_INLINE_RE, _MQ_SENT_RE, _MQ_CIRCLED, _MQ_MD_ESC_RE, _MQ_INLINE_RE, _MQ_HUB_DOC_RE, _mq_find_item, _mq_md_esc,
    _mq_md_inline, _mq_tags, _mq_chips, _mq_split_inline_enum, _mq_split_circled, _mq_message_md, _mq_ts, _MQ_BALL, _mq_ball,
    _mq_item_md, _mq_source_cwd, _mq_enqueue_job, _resolve_aoa_mq_tick, _mq_progress_helper, _MQ_RECHECK_RE, _MQ_BY_HUMAN,
    _mq_progress_cmd, _mq_first_line, _mq_launch_after_start, _mq_target, _mq_tick_alive, _mq_lock_state,
    _mq_reap_orphan_lock, _mq_run_tick_consume,
)
# mq 훅 — server 에 남은 이름을 **호출 시점에** 읽는다(lambda 안의 이름은 호출 때 server 전역에서 해석 → `server.X = …` 패치 유효)
mq.hooks.registered_project_entries = lambda *a, **k: _registered_project_entries(*a, **k)
mq.hooks.load_projects_list = lambda *a, **k: _load_projects_list(*a, **k)
mq.hooks.transcript_cwd = lambda *a, **k: _transcript_cwd(*a, **k)
mq.hooks.session_open_mode = lambda *a, **k: _session_open_mode(*a, **k)
# Issue700 U6: schedule.sh 호출 래퍼·잡 로그 뷰는 hub_schedule.py 로 이동 — 같은 이름으로 재노출. 값 상수(SCHEDULE_SH·_SCHED_LOG_TAIL_*·_SCHED_RUN_SCAN_BYTES)는 hub_schedule 소유(아래 `__getattr__` 가 읽기 호환)
import hub_schedule  # noqa: E402
from hub_schedule import (  # noqa: E402,F401
    _schedule_collect, _SCHED_NAME_RE, _schedule_sh, _SCHED_LOG_NOISE, _sched_log_label, _sched_log_default_dir,
    _sched_log_read, _SCHED_RUN_START_RE, _SCHED_RUN_END_RE, _sched_log_run_slice, _sched_log_read_scan,
    _sched_log_find_run, _fmt_bytes, _sched_log_fence, _sched_log_section, _sched_log_body, _sched_log_md,
    _schedule_catalog, _schedule_suggest, _schedule_user_cmd, _schedule_dispatch_job, _job_subscribe_args,
    _cloud_routines_path, _cloud_routines_normalize, _cloud_routines_ingest, _cloud_routines_collect,   # Issue725 — ☁️ Cloud 루틴 스냅샷(읽기 전용)
)
hub_schedule.hooks.load_projects_list = lambda *a, **k: _load_projects_list(*a, **k)
hub_schedule.hooks.data_dir = lambda: DATA_HUB_DIR   # Issue725 — 스냅샷은 hub 상태 폴더(Issue714 단일 판정)에 둔다
# Issue726: 토픽 구독(prj3#Issue1287) 화면 데이터 층 — 엔진 CLI 호출·prj 엣지는 topics.py 소유(재노출)
import topics  # noqa: E402
from topics import topics_collect, topics_write, topic_prj_edges  # noqa: E402,F401
# Issue701 U7: ask-pending 저장소·`/ask-register`·`/answer`·`/s/*/answer` 본체·미응답 b모드 폼 판정은 ask.py 로 이동 — 같은 이름으로 재노출. 값 상수(ASK_PENDING·ASK_PENDING_TTL·ASK_PENDING_MAX·ASK_FORM_HTML_MAX)는 ask 소유(아래 `__getattr__` 가 읽기 호환)
import ask  # noqa: E402
from ask import _ask_pending_gc, _ask_pending_find, _ask_pending_drop  # noqa: E402,F401
# ask 훅 — server 에 남은 이름을 **호출 시점에** 읽는다(lambda 안의 이름은 호출 때 server 전역에서 해석 → `server.HTM_REGISTRY = …` 패치 유효)
ask.hooks.ip_allowed = lambda *a, **k: _ip_allowed(*a, **k)
ask.hooks.htm_registry = lambda: HTM_REGISTRY
ask.hooks.inbox_root = lambda: INBOX_ROOT
ask.hooks.persist_sessions = lambda: persist_sessions()
ask.hooks.project_meta = lambda *a, **k: project_meta(*a, **k)   # 인페이지 모달 머리의 프로젝트 표기 — 카드 헤더와 같은 판정
ask.hooks.session_meta = lambda *a, **k: ask_session_meta(*a, **k)   # Issue782 — 모달 머리의 «질문한 세션» 제목·세션 열기 인자
ask.hooks.consume_inbox = lambda f: mq._mq_run_tick_consume(f, timeout=8)[0]   # Issue738_4 B3 — sid==aoa-mq /answer 접수 직후 tick --consume-only (호출 시점에 mq 를 읽어 테스트 스텁 유효)
ask.hooks.load_setting = lambda: _load_hub_setting()   # Issue673: ask_inpage_modal 판정 — `server._load_hub_setting = …` 패치 유효


def __getattr__(name):
    """Issue698 C0: 재바인딩 전역이던 이름의 읽기 호환 — 홀더의 **현재 값**을 돌려준다(PEP 562).
    `server.feed_buffer`·`server._LOG_THRESHOLD` 읽기만 지원한다. 쓰기(`server._LOG_THRESHOLD = 0`)는 아무 코드도 읽지 않는 모듈 속성을
    만들 뿐이라 효과가 없다 — 패치는 `server.feed_state.buffer`·`server.log_state.threshold` 로 한다."""
    if name == "feed_buffer":
        return feed_state.buffer
    if name == "_LOG_THRESHOLD":
        return log_state.threshold
    if name in ("HUB_SETTING_FILE", "HUB_SETTING_ORG_FILE", "_hub_setting_cache_mtime"):   # Issue699 U3: 경로·캐시 mtime 은 settings 소유 — 읽기 호환(쓰기 패치는 settings 로)
        return getattr(settings, name)
    if name in ("EDITOR_SETTING_FILE", "EDITOR_ICON_DIR"):   # Issue699 U4: 에디터 경로 상수는 open_handlers 소유 — 읽기 호환(쓰기 패치는 open_handlers 로)
        return getattr(open_handlers, name)
    if name in ("MQ_DIR", "MQ_DONE_LIMIT", "_MQ_CLASS_PATHS", "AOA_MQ_ENQUEUE", "AOA_MQ_TICK", "_MQ_LOCK"):   # Issue700 U5: aoa-mq 값 상수는 mq 소유 — 읽기 호환(쓰기 패치는 mq 로)
        return getattr(mq, name)
    if name in ("SCHEDULE_SH", "_SCHED_LOG_TAIL_LINES", "_SCHED_LOG_TAIL_BYTES", "_SCHED_RUN_SCAN_BYTES"):   # Issue700 U6: schedule.sh 경로·로그 읽기 한도는 hub_schedule 소유 — 읽기 호환(쓰기 패치는 hub_schedule 로)
        return getattr(hub_schedule, name)
    if name in ("ASK_PENDING", "ASK_PENDING_TTL", "ASK_PENDING_MAX", "ASK_FORM_HTML_MAX"):   # Issue701 U7: ask-pending 경로·한도는 ask 소유 — 읽기 호환(쓰기 패치는 ask 로)
        return getattr(ask, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


# Issue141: 기본 127.0.0.1(루프백 전용=외부 차단). 옵트인 개방 우선순위:
#   env HTM_SERVER_HOST > hub_setting.yml bind_host > 기본 "127.0.0.1".
#   env 미설정 시 yml 값을 main() 에서 적용(설정 로더가 정의된 뒤). 예: bind_host: 0.0.0.0
_HOST_ENV = os.environ.get("HTM_SERVER_HOST")  # 미설정이면 None
HOST = _HOST_ENV or "127.0.0.1"  # 잠정값 — main() 에서 yml override
BIND_HOSTS = [HOST]  # 실제 bind 주소 리스트 — main() 에서 yml(스칼라|리스트) override
# Issue522: BIND_HOSTS 는 **설정값**이다. 실제 LISTEN 중인 주소는 BOUND_HOSTS, 아직 못 연
#   주소는 BIND_FAILED(host → 마지막 오류). 부팅 경쟁(tailscale utun 주소 미할당)으로
#   일부만 열린 상태를 배너·/healthz 가 설정값으로 가리던 것을 막는다.
BOUND_HOSTS = []
BIND_FAILED = {}
BIND_STATE_LOCK = threading.Lock()
BIND_DONE = threading.Event()  # 첫 bind 시도 종료 — 개방 모드 배너가 결과를 기다린다
PORT = int(os.environ.get("HTM_SERVER_PORT", "9876"))

# Issue141: source-IP allowlist. LOOPBACK 은 무조건 허용. HOST 가 루프백이 아닐 때
# (옵트인 개방) startup 에서 Servers.md(check=O) 호스트를 resolve 하여 채운다.
LOOPBACK_IPS = frozenset(("127.0.0.1", "::1"))
ALLOWED_IPS = set()  # startup 에서 populate (개방 모드일 때만). 평소엔 빈 set.
ALLOWED_NETS = []    # Issue175: CIDR 서브넷 allowlist (ip_network 리스트). 평소엔 빈 리스트.
# Issue721: 이 머신 자신의 비루프백 주소(bind IP·인터페이스 IP — tailscale 포함). startup 의
#   allowlist 적재가 채운다. hub 는 advertise_host(tailscale MagicDNS)로 열리므로 같은 머신의 브라우저도
#   source IP 가 127.0.0.1 이 아니라 자기 tailscale IP 다 — «loopback 전용» 게이트가 이를 남으로 오판했다.
SELF_IPS = set()


def _client_is_self(ip: str) -> bool:
    """같은 머신에서 온 요청인가 — 루프백 또는 자기 인터페이스 IP. 자기 IP 를 출발지로 한 TCP 는
    응답이 로컬로 라우팅돼 외부가 핸드셰이크를 완성할 수 없으므로 루프백과 같은 등급이다."""
    return ip in LOOPBACK_IPS or ip in SELF_IPS
# Issue332: allowlist 백그라운드 적재 완료 플래그. False 인 동안의 비허용 판정은
# "차단" 이 아니라 "준비 중" → 403 대신 503 + Retry-After 로 응답한다.
ALLOWLIST_READY = True  # 개방 모드 진입 시 main() 에서 False 로 내렸다가 적재 완료 시 True
# allow_server_list 분리: bind_host 와 source-IP 게이트 디커플링.
# bind 가 비루프백이고 allow_server_list=false 면 ALLOWED_IPS=self 만 적재 → bind_host(self)
# 전용(외부 source IP 전부 차단). true 면 Servers.md(check=O)+self 적재.
# ALLOW_ALL 은 더 이상 토글되지 않음(항상 False) — _ip_allowed 호환용 잔존.
ALLOW_ALL = False

# Issue379: 수신 이름(Host 헤더) 게이트 — source-IP 게이트(_ip_allowed)의 짝.
#   _ip_allowed 는 "어디서 왔는가"만 보고 "어느 이름으로 불렸는가"를 안 본다. 그래서
#   브라우저를 경유하는 DNS rebinding(외부 도메인을 127.0.0.1 로 rebind)은 src 가 루프백이라
#   그대로 통과했다. 수신 이름을 known 집합으로 제한해 그 표면을 닫는다.
#   KNOWN_HOSTS 는 main() 에서 1회 산출(순수 문자열 조립, DNS 불요) — 변경 시 restart.
KNOWN_HOSTS = frozenset()  # 공집합이면 게이트 비활성(fail-open) — 설정 사고가 hub 를 죽이지 않게
HOST_GATE = True           # yml host_gate. false 면 종전 동작(전 이름 허용)

# Issue446: `/tmp` 를 소스에 문자열로 박으면 셸과 python 이 **다른 폴더**를 가리킨다.
#   jpc1 실측 — 같은 문자열 `/tmp/___pm/claude-htm-server/pid` 인데 MSYS 셸의 `/tmp` 는
#   `C:\Users\…\AppData\Local\Temp`, Windows python 은 현재 드라이브 루트 상대인
#   `C:\tmp\…` 로 읽었다. MSYS 가 변환해 주는 것은 **argv 로 넘어가는 인자뿐**이라,
#   소스 안의 리터럴은 아무도 변환해 주지 않는다. hub 는 A 폴더에 쓰고, 그것을 청소·진단하는
#   셸 도구는 B 폴더를 봤다 — `/hub reset` 이 "초기화했다" 고 보고하며 엉뚱한 곳을 지웠다.
#
#   해석은 **여기 한 곳**이다. 셸은 스스로 계산하지 않고 `--print-state-dir` 로 물어본다
#   (양쪽이 각자 계산하면 형태만 바뀐 채 다시 갈라진다).
#
#   ⚠️ POSIX 에서 `tempfile.gettempdir()` 을 쓰지 않는 이유: macOS 는 `TMPDIR` 이
#   세션마다 다른 `/var/folders/…` 라 launchd 로 뜬 hub 와 사용자 셸이 **서로 다른 값**을
#   얻는다 — 고치려던 갈라짐을 새 형태로 되살리게 된다. POSIX 는 `/tmp` 고정이 정답이다.
#   Windows 는 `gettempdir()`(=`%TEMP%`)가 MSYS 의 `/tmp` 와 같은 폴더를 가리킨다(실측).
def _tmp_root() -> str:
    """`___pm` 임시 네임스페이스 루트. FPM_TMP_ROOT 로 덮어쓸 수 있다(테스트·격리용)."""
    override = os.environ.get("FPM_TMP_ROOT", "").strip()
    if override:
        return override
    base = "/tmp" if os.name == "posix" else tempfile.gettempdir()
    return os.path.join(base, "___pm")


TMP_OUT_DIR = _tmp_root()  # dashboard agent OUT_DIR fallback (htm 폴더 부재 시)
STATE_DIR = os.path.join(TMP_OUT_DIR, "claude-htm-server")
INBOX_ROOT = os.path.join(TMP_OUT_DIR, "claude-htm-inbox")
BOARD_CTL_DIR = os.path.join(TMP_OUT_DIR, "board-ctl")

# board runner 제어 — refresh=SIGUSR1(sleep 인터럽트) · remove=SIGUSR2(supervisor graceful 회수) (Issue663_8 · plan PW-4)
#   Windows python 의 signal 모듈에는 SIGUSR1·SIGUSR2 가 없다 — 종전엔 /control 이 AttributeError(500)로 죽었다.
#   시그널이 없으면 제어 플래그 파일 <BOARD_CTL_DIR>/<pid>.<action> 을 남긴다. runner 는 iter 마다 자기 pid 의 플래그를
#   보고 지운 뒤 같은 동작을 한다(폴링 계약 — runner 는 prj3 원본). OS 가 아니라 **시그널 가용성**으로 가른다(windows-port 원칙 3-1).
_BOARD_SIGNALS = {"refresh": "SIGUSR1", "remove": "SIGUSR2"}


def _board_signal(pid: int, action: str) -> str:
    """runner/supervisor 에 제어를 보낸다. 반환 signaled|flagged. 시그널 경로의 ProcessLookupError·PermissionError 는 호출자 몫."""
    name = _BOARD_SIGNALS.get(action)
    if not name:
        raise ValueError(f"unknown board action: {action}")
    sig = getattr(signal, name, None)
    if sig is not None:
        os.kill(pid, sig)
        return "signaled"
    os.makedirs(BOARD_CTL_DIR, exist_ok=True)
    with open(os.path.join(BOARD_CTL_DIR, f"{int(pid)}.{action}"), "w", encoding="utf-8") as f:
        f.write(f"{time.time():.0f}\n")
    return "flagged"


def _legacy_state_dirs() -> list:
    """Issue446 이행 — 종전 리터럴 해석이 만들어 둔 폴더들(현행과 다를 때만)."""
    out = []
    for cand in ("/tmp/___pm/claude-htm-server",
                 os.path.join(os.path.splitdrive(os.getcwd())[0] or "", "\\tmp", "___pm",
                              "claude-htm-server") if os.name == "nt" else ""):
        if cand and os.path.normcase(os.path.abspath(cand)) != os.path.normcase(os.path.abspath(STATE_DIR)):
            out.append(cand)
    return out


def _migrate_legacy_state() -> None:
    """구 경로에 남은 상태 파일을 현행 STATE_DIR 로 1회 이관한다(비파괴 — 이미 있으면 보존).

    그냥 새 경로만 쓰면 **구동 중인 hub 가 자기 pid 파일을 잃는다**. 옮겨야 `/hub stop` 이
    실제로 그 프로세스를 멈춘다.

    ⚠️ Issue518 — `FPM_TMP_ROOT` 가 명시돼 있으면 **이관하지 않는다**. 그 변수는 `_tmp_root()`
    주석대로 «테스트·격리» 용이고, 그때 `STATE_DIR` 이 구 경로와 달라지는 것은 **의도된 분리**다.
    그런데 «달라졌다» 는 사실만 보면 아래 조건이 곧바로 성립해, 구동 중인 **운영 hub 의 pid·
    tokens.json·server.log 를 샌드박스로 move** 해 버린다(Issue506 작업 중 실발생 — 즉시 복구).
    move 라 되돌릴 것도 남지 않는다. 이관이 겨냥한 것은 «구 리터럴 경로 → 현행 경로 1회 이행»
    이지 «격리» 가 아니므로, 격리가 명시된 실행에서는 건너뛴다.
    """
    if os.environ.get("FPM_TMP_ROOT", "").strip():
        return
    for legacy in _legacy_state_dirs():
        if not os.path.isdir(legacy):
            continue
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            for name in os.listdir(legacy):
                src, dst = os.path.join(legacy, name), os.path.join(STATE_DIR, name)
                if os.path.exists(dst) or not os.path.isfile(src):
                    continue
                shutil.move(src, dst)
                print(f"[hub] Issue446 이관: {src} → {dst}", file=sys.stderr)
        except OSError as e:
            # 이관 실패가 기동을 막을 이유는 없다 — 다만 조용히 넘기지 않는다.
            print(f"[hub] Issue446 상태 이관 실패({legacy}): {e}", file=sys.stderr)

# Issue289: htm 산출물 수명주기 — 쓰기는 활성 폴더 1곳, 읽기는 아래 목록 전체.
#   활성 `_doc_work/htm/` → 아카이브 `_doc_work/z_done/htm/` → legacy `_doc_work/z_htm/`.
#   legacy `_doc_work/z_htm/` 읽기 경로는 P4 에서 제거했다(Issue463) — 2026-09-01 실측으로
#   등록 49개 프로젝트 중 z_htm 보유 1곳·파일 0개, 활성 htm-registry 38건 중 z_htm 0건이라
#   유지 근거였던 "제거 시 즉시 403" 의 피해 대상이 0 이었다.
#   설계 SSOT: _doc_arch/htm-lifecycle-design.md
HTM_ACTIVE_DIR = "htm"
HTM_DIRS = ["htm", "z_done/htm"]


def _htm_dirs_for(cwd: str) -> list:
    """Issue289: 프로젝트 cwd 하위 htm 읽기 경로 목록(우선순위 순, 존재 여부 무관)."""
    return [os.path.join(cwd, "_doc_work", *d.split("/")) for d in HTM_DIRS]


def _htm_output_stem(name: str) -> str:
    """Issue311: htm 단발 출력 파일명에서 확장자를 뗀 stem. 구 `claude-htm-*.html` /
    현행 `hub_htm_*.htm` / md-first `hub_htm_*.md`(Issue353_1) 인식 — 매치 안 되면
    빈 문자열(호출측이 skip). 스캔·clear 전수·autoregister 가 공유하는 단일 패턴 게이트."""
    if name.startswith("claude-htm-") and name.endswith(".html"):
        return name[:-len(".html")]
    if name.startswith("hub_htm_") and name.endswith(".htm"):
        return name[:-len(".htm")]
    if name.startswith("hub_htm_") and name.endswith(".md"):
        return name[:-len(".md")]
    return ""
TOKENS_FILE = f"{STATE_DIR}/tokens.json"
SESSIONS_FILE = f"{STATE_DIR}/sessions.json"  # Issue17 Phase 1
PIDS_FILE = f"{STATE_DIR}/pids.json"  # Issue63: runner PID 등록분 영속화
PID_FILE = f"{STATE_DIR}/pid"
LOG_FILE = f"{STATE_DIR}/server.log"
log_state.file = LOG_FILE  # Issue698 C0: log() 는 hub_core 에 있다 — 파일 경로를 홀더에 한 번 세운다(종전 LOG_FILE 도 import 시 1회 계산)

# dashboard liveness heartbeat 신선도 한계(초). runner 가 매 iter data POST 로
# session.updated 를 갱신하므로, pid 가 살아있어도 이 시간 이상 갱신이 끊기면
# 좀비(죽은 runner 의 orphan sleep/PID 재사용)로 보고 terminal 처리한다.
# pid 생존만으로 force_live 하면 dismiss/age/subs 게이트를 전부 우회해
# '지운 카드가 부활'하는 버그가 생긴다 — 이 게이트가 그 회귀를 막는다.
# 가장 느린 dashboard(jm1 모니터: 600s 주기)도 여유로 통과하도록 1800s.
DASH_HEARTBEAT_STALE = 1800.0

# Issue98: content_type="live" (일반 claude 세션) liveness. pid 없는 등록의
# heartbeat TTL — register/heartbeat 후 이 시간 내면 live, 초과 시 terminal.
# pid 가 주어지면 _pid_alive 가 권위적 신호이고 본 TTL 은 fallback.
LIVE_TTL = 300.0

# Issue374: live 세션 heartbeat 신선도 상한(초). DASH_HEARTBEAT_STALE 의 live 판.
# pid 생존만으로 판정하면 **세션보다 오래 사는 호스트 프로세스**(Claude Desktop 이
# 예약작업 종료 후에도 회수하지 않는 claude-code 호스트 등)가 끝난 세션을 영구
# live 카드로 남긴다 — 실측 74.9시간(sid e208f4c1, 2026-08-09 예약작업 jobstart).
# live 는 dashboard runner 와 달리 hook 이 발동할 때만 heartbeat 가 오르고 장시간
# 유휴가 정상이므로 창을 훨씬 넓게 잡는다(실측 정상 세션 최대 유휴 15.4시간).
# 초과분은 prune 되나 다음 hook 발동에 재등록되므로 손실은 유휴 구간의 카드뿐.
LIVE_HEARTBEAT_STALE = 172800.0  # 48h

# 메모리 상태 — Issue698 C0: projects·sse_subscribers(+락)는 hub_core 로 이동, 상단 `from hub_core import …` 로 같은 이름 재노출

# Issue194: hub 내부 탭 모드. hub 쉘(/hub-shell)은 cross-project·host 단위라
# cwd+token 채널을 못 쓴다 → 예약 hash 의 sse_subscribers 채널을 재사용한다.
#   key = (HUB_SHELL_HASH, client_id). sse_broadcast(HUB_SHELL_HASH, ...) 로 전 shell push.
HUB_SHELL_HASH = "__hub_shell__"
hub_lease_lock = threading.Lock()
# host(source-IP) 단위 단일 창 리스. {ip: {"client_id":str, "granted_at":float, "last_seen":float}}
hub_lease = {}

# HUB_SHELL_HTML → hub_page_shell.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)

# Issue209 의 경량 확인 페이지(HUB_OPENED_HTML)·lease 생존 판정(_hub_holder_alive)은 Issue221 funnel 폐지 뒤
#   호출처 없이 남아 있어 제거했다(Issue783 B9) — 외부 클릭은 클릭한 브라우저에 standalone serve.

# Issue216: hub-shell iframe 안에서 문서 헤더의 닫기 버튼은 window.close() 를 호출하나,
#   iframe 은 자신이 속한 탭(부모 쉘이 관리)을 닫을 수 없어 no-op 였다(Issue214 ✕ 닫기·
#   canonical 렌더 헤더 닫기 공통 결함). serve 시 window.close 를 override 하는 쉼을 주입해
#   임베드(_shell)면 부모 쉘로 fpm-close-tab postMessage(쉘이 활성 탭 닫음), 최상위
#   standalone 이면 네이티브 close 를 시도한다. 헤더 템플릿(prj3 자산) 수정 불요.
# Issue257: standalone(top-level 직접 열람 — 외부 브라우저 새 탭·주소창 입력)에서 native
#   window.close() 는 브라우저 보안상 script(window.open)로 연 창만 닫히므로 no-op(침묵 실패).
#   유저가 직접 연 탭·hub 가 `open -a` 로 연 탭은 안 닫힌다("닫기 안 됨"의 원인). native close
#   시도 후 80ms 뒤에도 창이 살아 있으면(=차단됨) /hub 로 funnel — 죽은 버튼 대신 쉘로 착지.
CLOSE_SHIM = (
    b"<script>(function(){var _c=window.close;window.close=function(){"
    b"if(window.parent&&window.parent!==window){"
    b"try{window.parent.postMessage({type:'fpm-close-tab'},'*');}catch(e){}"
    b"}else{try{_c.call(window);}catch(e){}"
    b"setTimeout(function(){try{location.href='/hub';}catch(e){}},80);}"
    b"};})();</script>"
)

# Issue214(재해결): canonical pink 헤더(prj3 자산, hook 템플릿)에는 🔗 "문서 링크 복사"
#   버튼이 없어 hub-shell iframe 안에서 주소창이 /hub-shell 만 보일 때 문서 URL 직접 복사가
#   불가했다(Issue214 의 핵심 목적이 dash 헤더에만 적용되고 메인 렌더 경로엔 누락). dash 헤더
#   _serve_dash_inline 와 동일한 복사 로직을 serve 시점에 주입해 prj3 템플릿 수정 없이 해소.
#   주입 스크립트는 nav.header-actions 의 닫기 버튼 직전에 🔗 버튼을 삽입.
# Issue(2026-07-03 링크 복사 오동작): 생성된 .htm 파일에는 hook 템플릿이 박은 구버전
#   onclick(무가드 navigator.clipboard.writeText)이 존재 — HTTP 비-localhost(host-1.local 등
#   insecure context)에선 navigator.clipboard 가 undefined 라 동기 TypeError 로 침묵 실패.
#   기존 버튼 발견 시 스킵하지 않고 **재바인딩**(onclick 교체)하여 과거 산출물도 서빙
#   시점에 교정. 복사 로직은 isSecureContext 가드 + execCommand fallback + prompt 최종 폴백.
COPY_LINK_SHIM = (
    b"<script>(function(){"
    b"function doCopy(b){var u=location.href.replace(/[?&]_shell=1$/,'');"
    b"function ok(){var o=b.textContent;b.textContent='\xe2\x9c\x93';setTimeout(function(){b.textContent=o;},1200);}"
    b"function fb(){try{var ta=document.createElement('textarea');ta.value=u;"
    b"ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);"
    b"ta.focus();ta.select();var r=document.execCommand('copy');document.body.removeChild(ta);"
    b"if(r){ok();}else{window.prompt('\xeb\xac\xb8\xec\x84\x9c \xeb\xa7\x81\xed\x81\xac \xeb\xb3\xb5\xec\x82\xac',u);}}"
    b"catch(e){window.prompt('\xeb\xac\xb8\xec\x84\x9c \xeb\xa7\x81\xed\x81\xac \xeb\xb3\xb5\xec\x82\xac',u);}}"
    b"if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(u).then(ok).catch(fb);}else{fb();}}"
    b"function ins(){"
    b"var nav=document.querySelector('header .header-actions');"
    b"if(!nav)return;"
    b"var b=nav.querySelector('.copy-link');"
    b"if(b){b.removeAttribute('onclick');b.onclick=function(){doCopy(b);};return;}"
    b"b=document.createElement('button');b.type='button';"
    b"b.className='copy-link';b.title='\xec\x9d\xb4 \xeb\xac\xb8\xec\x84\x9c \xeb\xa7\x81\xed\x81\xac \xeb\xb3\xb5\xec\x82\xac';"
    b"b.textContent='\xf0\x9f\x94\x97';"
    b"b.onclick=function(){doCopy(b);};"
    b"var c=nav.querySelector('button[onclick*=\"window.close\"]')||nav.querySelector('button:last-of-type');"
    b"if(c){nav.insertBefore(b,c);}else{nav.appendChild(b);}}"
    b"if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',ins);}else{ins();}"
    b"})();</script>"
)

# Issue278: 문서 헤더(.header-actions)에 📋 "세션 ID 복사" 버튼을 serve 시점에 주입.
#   Issue276/277 은 hub 메인 패널의 활성세션 목록 행에만 복사 버튼을 달았다. 문서를 만든
#   세션 sid 는 이미 헤더의 🆚 세션 버튼(.sess-link)이 onclick 에 `sid:'<UUID>'` 로 물고
#   있으므로, prj3 템플릿 수정 없이 그 sid 를 읽어 📋 버튼(🆚 뒤·🔗 앞)을 삽입한다.
#   COPY_LINK_SHIM 과 동형(isSecureContext 가드 + execCommand fallback + prompt 최종 폴백).
#   ⚠️ 반드시 COPY_LINK_SHIM **뒤에** 주입할 것 — COPY_LINK_SHIM 이 `.copy-link` 를
#   querySelector 로 잡아 rebind 하므로, 본 버튼은 `.copy-link` 클래스를 재사용하지 않는다.
#   표시 여부는 live_session_copy_button 옵션(Issue277)을 공유 — false 면 서버가 미주입.
#   (serve-time 주입 → 이미 열린 탭은 새로고침해야 반영, COPY_LINK_SHIM 과 동일.)
SID_COPY_SHIM = (
    "<script>(function(){"
    "function ins(){"
    "var nav=document.querySelector('header .header-actions');if(!nav)return;"
    "if(nav.querySelector('.copy-sid'))return;"
    "var sl=nav.querySelector('.sess-link');if(!sl)return;"
    "var sid=sl.dataset.sid||'';"
    "if(!sid){var oc=sl.getAttribute('onclick')||'';var m=oc.match(/sid:'([^']+)'/);sid=m&&m[1]?m[1]:'';}"
    "if(!sid)return;"
    "function ok(b){var o=b.textContent;b.textContent='✓';setTimeout(function(){b.textContent=o;},1200);}"
    "function doCopy(b){function good(){ok(b);}"
    "function fb(){try{var ta=document.createElement('textarea');ta.value=sid;"
    "ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);"
    "ta.focus();ta.select();var r=document.execCommand('copy');document.body.removeChild(ta);"
    "if(r){good();}else{window.prompt('세션 ID 복사',sid);}}"
    "catch(e){window.prompt('세션 ID 복사',sid);}}"
    "if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(sid).then(good).catch(fb);}else{fb();}}"
    "var b=document.createElement('button');b.type='button';b.className='copy-sid';"
    "b.title='이 세션 ID 복사';b.setAttribute('aria-label','copy session id');"
    "b.style.justifyContent='center';b.style.padding='0.2rem 0.5rem';"
    "b.textContent='\U0001F4CB';"
    "b.onclick=function(){doCopy(b);};"
    "var c=nav.querySelector('.copy-link')||nav.querySelector('button[onclick*=\"window.close\"]')||nav.querySelector('.close-btn');"
    "if(c){nav.insertBefore(b,c);}else{nav.appendChild(b);}}"
    "if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',ins);}else{ins();}"
    "})();</script>"
).encode("utf-8")

# Issue220: 문서 헤더의 🗂 Hub 링크(.hub-link, href="/hub")는 hub-shell iframe 안에서
#   클릭 시 iframe 을 in-place 로 /hub 로 네비게이트 → 현재 문서 탭이 /hub 로 바뀌어
#   "새로고침"처럼 보이고, 정작 쉘의 기존 home(🗂 Hub) 탭으로는 전환되지 않았다(alt+h 와
#   동작 불일치). serve 시 .hub-link 클릭을 가로채는 쉼을 주입해 임베드(_shell)면 부모
#   쉘로 fpm-goto-home postMessage(쉘이 home 탭 활성화), 최상위 standalone 이면 native
#   href 동작을 유지한다. 헤더 템플릿(prj3 자산) 수정 불요 — CLOSE_SHIM 패턴과 동형.
HUB_LINK_SHIM = (
    b"<script>(function(){"
    b"if(!(window.parent&&window.parent!==window))return;"
    b"document.addEventListener('click',function(e){"
    b"var a=e.target&&e.target.closest&&e.target.closest('a.hub-link');"
    b"if(!a)return;e.preventDefault();"
    b"try{window.parent.postMessage({type:'fpm-goto-home'},'*');}catch(_){}"
    b"},true);})();</script>"
)


# ASK_MODAL_CSS → hub_page_shell.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)

# ASK_MODAL_JS → hub_page_shell.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)


# Issue698 U1: _ask_modal_snippet~_maybe_gzip(모달 조각·본문 재작성·mermaid 런타임·홈 경로 축약·gzip)는 html_text.py 로 이동(상단 재노출)


# Issue616_5: 핀봇 카드 본문 — 사람용 한 줄. prj3#Issue1011 이 배분 payload 에 `summary` 를 기록하면 그것을 우선,
#   없으면(옛 배분·옛 hooks) topic 에서 위임 규약 꼬리와 «topic 잘림» 안내를 걷어 폴백한다.
_FBOT_TOPIC_NOISE_RE = re.compile(r"\s*(?:—\s*)?topic 잘림:.*$|\s*\[Issue\d+ [^\]]*규약\].*$", re.DOTALL)


def _fbot_task_line(text, summary=None) -> str:
    s = str(summary or "").strip()
    if s:
        return s
    t = _FBOT_TOPIC_NOISE_RE.sub("", str(text or "")).strip()
    return t


# Issue698 U1: _HEADER_*_RE·HUB_HEADER_CSS·HUB_BODY_CSS·_normalize_hub_*_css·_H1_RE·_synthesize_hub_header 는 html_text.py 로 이동(상단 재노출)


# pids·sessions(+락) — Issue698 C0: hub_core 로 이동(상단 재노출). Issue16 pids: cwd_hash -> set[int] / Issue17 sessions: (cwd_hash, sid) -> {...}

# Issue29 Phase 6: ephemeral preview entries (sessions table 미반영, SSE 미전파)
preview_lock = threading.Lock()
previews = {}  # pid -> {cwd_hash, content_type, content, mode, created}
PREVIEW_TTL = 60  # seconds

start_ts = time.time()

# Issue41: hub registry — 등록 기반 hub 목록 (스캔 제거).
# 다른 프로젝트 디렉토리를 주기적으로 스캔하지 않고, 생산자(htm 스킬·dashboard runner)가
# /register-doc 로 등록한 파일 목록(data/hub/*.json)만 hub 에 노출한다.
# REPO_ROOT = server.py(.../services/hub/) → ___pm 루트 (dirname 3회)
REPO_ROOT = HUB_REPO_ROOT  # Issue699: 단일 출처 hub_core.HUB_REPO_ROOT(같은 식 — hub 디렉토리 3단계 위). 분리 모듈의 import 시점 경로 상수도 같은 값에서 유도


def _registered_project_entries() -> list:
    """등록 프로젝트 SSOT(`projects/{번호}`) 전수 → [(pid, 경로)] — `projects/` 읽기 단일 지점.
    ⚠️ 폴더에는 번호 파일 외 항목이 섞인다 — Finder 의 바이너리 `.DS_Store`(0x80 포함),
       텍스트 `.frecency`. 파일명을 `_PID_RE` 로 거르고 디코딩 실패도 건너뛴다.
       종전에는 호출처마다 따로 읽어 `/hub-rescan` 만 `except OSError` 로 남아
       `UnicodeDecodeError` 에 핸들러가 죽었다(빈 응답 → 브라우저 «Failed to fetch»)."""
    base = os.path.join(REPO_ROOT, "projects")
    out = []
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for name in names:
        if not _PID_RE.match(name):
            continue
        idx = os.path.join(base, name)
        if not os.path.isfile(idx):
            continue
        try:
            with open(idx, encoding="utf-8") as f:
                target = os.path.expanduser(f.read().strip()).rstrip("/")
        except (OSError, UnicodeDecodeError):
            continue
        if target:
            out.append((name, target))
    return out


def _registered_project_dirs() -> list:
    """Issue444: 등록 프로젝트 SSOT(`projects/{번호}`) 전수를 읽어 cwd 목록을 반환.
    `_prune_htm_registry` 는 세션 유무와 무관하게 도는데 `/hub-rescan` 은 런타임
    `projects`(활성 세션만)를 스캔해 대칭이 깨졌다 — 세션이 끊긴 프로젝트의 htm 은
    목록에서 빠지면 되살릴 길이 없었다. 여기서 registry 등록 유무와 무관한
    전체 후보를 만들어 rescan 스캔 범위에 합류시킨다."""
    return [t for _, t in _registered_project_entries() if os.path.isdir(t)]


# Issue649: `/md-doc` 열람 범위 — 등록 prj 루트의 `_doc_work/` 하위 `.md` (registry 무기록).
#   `_doc_work` 아래에서 이 이름의 폴더 안은 개인 기록·로그·백업이라 열지 않는다(종전대로 registry 등록분만).
#   실측(2026-10-18, 등록 prj 50곳): `report/_dailyBriefing`(일일 브리핑) · `z_log/**`(잡 로그·`daily-digest`)
#   · `backup`/`z_backup`(스냅샷·tar) · `settings-bak`. 목록은 여기 1곳 — 문서 `hub_htm.md` «GET /md-doc» 가 인용한다.
PROJECT_DOC_EXCLUDE_DIRS = frozenset({
    "_dailyBriefing", "z_log", "daily-digest", "backup", "z_backup", "settings-bak",
})


def _project_doc_root(abs_path: str) -> str:
    """Issue649: 이 경로가 «등록 prj 루트 하위 `_doc_work/**.md`» 면 그 prj 루트(realpath), 아니면 "".

    `/md-doc`·`/htm-doc`(.md → 302)·`/htm-res`(상대 이미지) 가 **이 함수 하나**로 판정한다 — 셋이 갈리면
    보고서는 열리는데 안의 이미지가 403 으로 깨진다. registry·tombstone 에는 쓰지 않는다
    (`/sched-result` 와 같은 등급 — 카드 목록·prune·탭 push 부작용 0).

    조건(전부): `.md` · 실존 일반 파일 · `path_is_sensitive` 아님 · **realpath 가** 등록 prj 루트 하위
    (symlink 가 루트 밖으로 새면 여기서 탈락) · 루트 아래 폴더 요소에 `_doc_work` 포함 ·
    `_doc_work` 뒤에 제외 폴더 없음. prj0(= `~`)는 정확 일치만 등록으로 본다 — 홈 직하 `_doc_work` 만,
    홈 아래 미등록 repo 의 `_doc_work` 는 열지 않는다. 루트가 겹치면(중첩 prj) 가장 깊은 루트."""
    real = os.path.realpath(abs_path)
    if not real.lower().endswith(".md") or not os.path.isfile(real) or path_is_sensitive(real):
        return ""
    home = os.path.realpath(os.path.expanduser("~"))
    best = ""
    for root in _registered_project_dirs():
        root_r = os.path.realpath(root)
        pref = root_r.rstrip(os.sep) + os.sep
        if not real.startswith(pref) or len(root_r) <= len(best):
            continue
        dirs = real[len(pref):].split(os.sep)[:-1]
        if "_doc_work" not in dirs or (root_r == home and dirs[0] != "_doc_work"):
            continue
        if PROJECT_DOC_EXCLUDE_DIRS.intersection(dirs[dirs.index("_doc_work") + 1:]):
            continue
        best = root_r
    return best


# Issue721: md 링크 대상 추출 — 인라인 `](dest)`·`](<dest>)` 와 참조 정의 `[id]: dest`.
#   놓쳐도 안전하다(그 링크는 클라에서 vscode://file 로 떨어질 뿐) — 정밀 파서가 아니라 후보 수집기.
_MD_LINK_DEST_RE = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^)\s]+))|^[ ]{0,3}\[[^\]\n]+\]:[ \t]*<?([^\s>]+)", re.M)
_MD_OPEN_MAX = 200


def _vscode_file_uri(target: str, line: str = "") -> str:
    """Issue770: `vscode://file<abs>[:줄]` — POSIX 절대경로는 이미 `/` 로 시작해 그대로 붙는다.
    Windows 네이티브 경로(`C:\\x\\a.ts`)는 `vscode://file/C:/x/a.ts` 형태여야 한다(`/` 구분 + 앞 슬래시)."""
    p = target.replace("\\", "/") if os.sep == "\\" else target
    if not p.startswith("/"):
        p = "/" + p
    return "vscode://file" + p + (":" + line if line else "")


def _md_openable_targets(md_text: str, doc_abs: str) -> list:
    """Issue721: md 의 로컬 `.md` 링크 중 `/md-doc` 가 **실제로 열어 주는** 절대경로 목록.

    클라(md_shell `localHref`)는 서버 판정을 모른다 — 링크마다 `/md-doc` 로 보냈다가 403 이 나면 안 되고,
    `_project_doc_root` 판정을 JS 로 복제하면 갈린다. 그래서 판정은 여기(서버 한 곳)서 하고 결과만 싣는다.
    경로 계산은 클라와 같은 규칙(상대 → 문서 폴더 기준 · `~/` → 홈 · `file://[localhost]/` → 절대,
    `?`·`#` 제거, 퍼센트 디코드, `..` 정규화 — realpath 아님)이라 클라가 만든 문자열과 그대로 맞는다."""
    home = os.path.expanduser("~").rstrip(os.sep)
    with registry_lock:
        reg = load_registry(HTM_REGISTRY)
    reg_paths = {os.path.realpath(e.get("path")) for e in reg if e.get("path")}
    out, seen = [], set()
    doc_dir = os.path.dirname(doc_abs) if doc_abs else ""
    for m in _MD_LINK_DEST_RE.finditer(md_text or ""):
        href = m.group(1) or m.group(2) or m.group(3) or ""
        path = re.split(r"[?#]", href, maxsplit=1)[0]
        low = path.lower()
        fm = re.match(r"file://(?:localhost)?(/.*)$", path, re.I)
        if fm:
            cand = unquote(fm.group(1))
        elif path.startswith("~/"):
            cand = home + unquote(path[1:])
        elif not path or re.match(r"[a-z][a-z0-9+.\-]*:", low) or path[0] in "/#?" or not doc_dir:
            continue
        else:
            cand = doc_dir + "/" + unquote(path)
        parts = []
        for seg in cand.split("/"):
            if not seg or seg == ".":
                continue
            if seg == "..":
                if parts:
                    parts.pop()
                continue
            parts.append(seg)
        cand = "/" + "/".join(parts)
        if not cand.lower().endswith(".md") or cand in seen:
            continue
        seen.add(cand)
        if os.path.realpath(cand) in reg_paths or _project_doc_root(cand):
            out.append(cand)
        if len(seen) >= _MD_OPEN_MAX:
            break
    return out


# Issue699 U4: 플랫폼별 열기 명령(`_platform_key`·`_open_cmd`·`_open_target`·`_open_editor_then_uri`)은 open_handlers.py 로 이동(상단 `from open_handlers import …` 재노출).


DATA_HUB_DIR = hub_data_dir()  # Issue714 — 격리(FPM_TMP_ROOT)면 그 아래, 운영은 <repo>/data/hub
# Issue255: /htm-res 로 serve 허용하는 이미지 확장자 화이트리스트
_HTM_RES_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}

HTM_REGISTRY = os.path.join(DATA_HUB_DIR, "htm-registry.json")
DASH_REGISTRY = os.path.join(DATA_HUB_DIR, "dash-registry.json")
# Issue53: clear 버튼으로 명시 제거된 htm path tombstone. autoheal 이 feed 버퍼에서
# 부활시키지 못하게 차단 (list[str], load_registry/save_registry 재사용).
HTM_CLEARED = os.path.join(DATA_HUB_DIR, "htm-cleared.json")
# Issue54: 명시 제거된 dash path tombstone (HTM_CLEARED 대칭). dash 는 autoheal 이
# 없고 /hub-rescan 이 유일한 재등록 경로 → rescan 이 이 tombstone path 를 skip 한다
# (htm 과 달리 rescan recover 안 함). 해제는 생산자의 명시 /register-doc 으로만.
DASH_CLEARED = os.path.join(DATA_HUB_DIR, "dash-cleared.json")
# Issue135: 수동 dismiss 된 live(claude) 세션 tombstone. dismiss 는 sessions.pop
#   만으론 부족 — VSCode 확장이 세션 UI 종료 후에도 claude native 프로세스를 살려두면
#   collect 의 live 게이트(_pid_alive(live_pid))가 영구 통과해, 다음 hook
#   register/heartbeat 가 sessions 를 재생성하며 카드가 부활한다(Issue132 후속 결함).
#   dismiss 시 (cwd_hash|sid)→ts 를 기록하고 collect 단계에서 TTL 내 항목을 표시
#   제외하여 부활을 차단한다. TTL 만료 후엔 자동 해제(살아있는 세션의 정상 재노출 허용).
#   dict[str, float] = {"{h}|{sid}": dismissed_at}. HTM_CLEARED/DASH_CLEARED 와 대칭.
LIVE_DISMISSED = os.path.join(DATA_HUB_DIR, "live-dismissed.json")
LIVE_DISMISS_TTL = 120.0
# Issue452: `..ask` 미응답 폼 조각 저장소. 종전 b모드는 폼을 주 페이지로 띄우고 짝 a
#   (`..show` 맥락 문서)를 55vh iframe 에 가뒀다(prj3#Issue143) — 정작 읽어야 할 본문이
#   반쪽 창에 갇히고 탭·URL 이 둘로 갈렸다. 주종을 뒤집어, 폼 조각을 여기 보관해 두고
#   a 문서를 serve 할 때 `?ask=<id>` 로 조회해 **모달로 얹는다**.
#   ⚠️ a 문서 파일은 재작성하지 않는다 — registry·mtime·아카이브(htm-lifecycle-design)
#   가 흔들린다. 주입은 serve 시점 한정.
# ASK_PENDING·ASK_PENDING_TTL·ASK_PENDING_MAX·ASK_FORM_HTML_MAX → ask.py (Issue701 U7 — 값 상수는 ask 소유, 아래 `__getattr__` 가 읽기 호환)
# registry_lock·load_registry·save_registry → hub_core.py (Issue701 U7 — 코어 레지스트리 API, 상단 import 로 재노출)


# ── Issue452: ask-pending 저장소 접근 (load/save_registry 재사용 — 같은 data/hub json) ──

# Issue701 U7: ask-pending 저장소 접근(`_ask_pending_gc`·`_ask_pending_find`·`_ask_pending_drop`)은 ask.py 로 이동(상단 `from ask import …` 재노출).
#   ASK_PENDING 등 값 상수는 ask 소유 — server 에서는 `__getattr__` 가 읽기 호환(패치는 `ask.ASK_PENDING`).


def _htm_entry_mtime(e: dict) -> float:
    """htm registry 항목의 신선도 기준 시각 (판정 단일 지점 — prune·clear 공용).
    파일 mtime 우선, stat 실패(이동·삭제) 시 registered_at fallback."""
    try:
        return os.path.getmtime(e.get("path", ""))
    except OSError:
        return e.get("registered_at", 0) or 0


# Issue352: htm-registry 자동 만료. 만료 정책이 없어 hub 문서 목록이 무한 누적됐고
#   (실측 jm4 168건·fg1 17건), 정리 수단이 UI 버튼 수동 호출뿐이라 `..hub off` 를 해도
#   목록이 그대로 남아 "꺼도 옛날 게 보인다"로 관측됐다. 만료를 서버가 스스로 수행한다.
#
#   판정: mtime 최신순 상위 keep 개 보존 → 나머지는 age_days 이내만 보존 → 그 외 제거.
#   ⚠️ tombstone(HTM_CLEARED)을 남기지 않는다 — clear-htm-docs 는 사용자의 명시적 삭제
#      의도라 부활을 차단하지만, 자동 만료는 사용자 의도가 아니므로 /hub-rescan 으로
#      복구 가능해야 한다. tombstone 을 남기면 무한 성장 + 영구 복구 불가가 된다.
#   파일은 삭제하지 않는다 (hub 연결만 끊음 — clear-htm-docs 와 동일 원칙).
_HTM_PRUNE_TTL = 60.0        # 실제 prune 최소 간격(초). hub 는 5초 polling 이라 가드 필수
_htm_prune_next = 0.0
_htm_prune_lock = threading.Lock()


def _prune_htm_registry(force: bool = False) -> int:
    """만료 기준 초과 htm registry 항목 제거. 반환: 제거 건수 (0=미수행·해당 없음).
    정책값 SSOT: _doc_arch/htm-lifecycle-design.md (age 7일 + keep-N 20)."""
    global _htm_prune_next
    now = time.time()
    with _htm_prune_lock:
        if not force and now < _htm_prune_next:
            return 0
        _htm_prune_next = now + _HTM_PRUNE_TTL
    setting = _load_hub_setting()
    try:
        keep = int(setting.get("htm_registry_keep", 20))
    except (TypeError, ValueError):
        keep = 20
    try:
        age_days = float(setting.get("htm_registry_age_days", 7))
    except (TypeError, ValueError):
        age_days = 7.0
    keep = max(keep, 0)
    age_days = max(age_days, 0.0)
    if keep <= 0 and age_days <= 0:
        return 0                       # 양쪽 0 = 만료 비활성 (기존 card_limit 패턴 승계)
    cutoff = (now - age_days * 86400.0) if age_days > 0 else None
    with registry_lock:
        entries = load_registry(HTM_REGISTRY)
        total = len(entries)
        if not total:
            return 0
        ordered = sorted(entries, key=_htm_entry_mtime, reverse=True)
        kept = ordered[:keep]
        if cutoff is not None:
            kept += [e for e in ordered[keep:] if _htm_entry_mtime(e) >= cutoff]
        if len(kept) >= total:
            return 0                   # 제거 대상 없음 — 쓰기 생략
        removed = total - len(kept)
        save_registry(HTM_REGISTRY, kept)
    log(f"htm-registry prune — removed={removed} kept={len(kept)} total={total} "
        f"(keep={keep}, age={age_days}d, tombstone 미기록 — rescan 복구 가능)")
    return removed


def _save_live_dismissed(d: dict) -> None:
    """live-dismissed tombstone 원자적 저장 (Issue135)."""
    os.makedirs(os.path.dirname(LIVE_DISMISSED), exist_ok=True)
    tmp = LIVE_DISMISSED + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, LIVE_DISMISSED)


def _load_live_dismissed() -> dict:
    """live-dismissed tombstone 로드 + TTL 만료분 lazy purge (Issue135).
    {"{h}|{sid}": dismissed_at} 반환. 파일 부재·파손 시 빈 dict.
    만료분이 생기면 즉시 flush 하여 파일 비대를 막는다 (sid 는 일회성이라
    죽은 세션 tombstone 은 TTL 후 영구 무용 → 청소)."""
    try:
        with open(LIVE_DISMISSED, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
    except (OSError, ValueError):
        return {}
    now = time.time()
    fresh = {k: v for k, v in data.items()
             if isinstance(v, (int, float)) and now - v < LIVE_DISMISS_TTL}
    if len(fresh) != len(data):
        try:
            _save_live_dismissed(fresh)
        except OSError:
            pass
    return fresh


def _live_dismiss_add(h: str, sid: str) -> None:
    """(h, sid) dismiss 시각 기록 → TTL 시작 (Issue135). registry_lock 으로 직렬화."""
    with registry_lock:
        d = _load_live_dismissed()
        d[f"{h}|{sid}"] = time.time()
        _save_live_dismissed(d)


# Issue51: feed detail 에 등장한 htm html 경로를 htm-registry 에 자가 등록.
# /register-doc 는 글로벌 SCAR(htm 스킬)가 책임지나 서버 다운·호출 누락 시 영구 미등록 됨.
# hook 이벤트는 항상 수신되므로 detail 의 htm 경로를 디스크 확인 후 보강한다.
# Issue289: 단일 z_htm 고정에서 HTM_DIRS 전체 alternation 으로 확장.
# Issue463: **읽기 경로와 인식 패턴은 다른 관심사다.** HTM_DIRS 에서 legacy `z_htm` 을 뺐지만
#   과거 feed·대화 기록에는 그 경로 문자열이 그대로 남아 있어, 인식까지 끊으면 self-heal 이
#   조용히 실패한다(서빙 중단 ≠ 문자열 소멸). 따라서 autoheal 은 legacy 를 계속 인식한다.
_HTM_DOC_SCAN_DIRS = HTM_DIRS + ["z_htm"]
_HTM_DOC_PATH_RE = re.compile(
    r"/[^\s`\"'<>]+/_doc_work/(?:"
    + "|".join(re.escape(d) for d in _HTM_DOC_SCAN_DIRS)
    # Issue353_1: 현행 hub_htm_*.{htm,md} 도 feed autoheal 대상 (md-first 산출 포함)
    + r")/(?:claude-htm-[^\s`\"'<>]+\.html|hub_htm_[^\s`\"'<>]+\.(?:htm|md))")


def _autoheal_htm_registry(feed_items: list) -> None:
    """feed 항목 detail 에서 htm html 절대경로를 추출, 디스크에 존재하나
    htm-registry 미등록인 항목을 자동 등록한다 (___pm 서버 단독 읽기 경로 보강).
    cwd 는 경로의 `/_doc_work/{HTM_DIRS 항목}/` 앞부분으로 유추 — feed cwd 비신뢰.
    Issue53: HTM_CLEARED tombstone 에 든 path 는 부활시키지 않는다."""
    found = {}
    for it in feed_items:
        detail = it.get("detail") or ""
        if "_doc_work/" not in detail:  # 저비용 prefilter (정밀 판정은 정규식)
            continue
        for raw in _HTM_DOC_PATH_RE.findall(detail):
            # 슬래시 중복 등 비정상 prefix 정규화 (cwd_hash 분기 차단)
            m = os.path.normpath(raw)
            if m not in found and os.path.isfile(m):
                cwd = ""
                for d in HTM_DIRS:
                    idx = m.find(f"/_doc_work/{d}/")
                    if idx > 0:
                        cwd = m[:idx]
                        break
                found[m] = cwd
    if not found:
        return
    with registry_lock:
        entries = load_registry(HTM_REGISTRY)
        known = {e.get("path") for e in entries}
        # Issue53: clear 로 명시 제거된 path 는 부활 금지 — clear 무효화 방지.
        cleared = set(load_registry(HTM_CLEARED))
        now = int(time.time())
        added = 0
        for path, cwd in found.items():
            if path in known or path in cleared:
                continue
            entries.append({"path": path, "cwd": cwd, "title": "",
                            "registered_at": now})
            added += 1
        if added:
            save_registry(HTM_REGISTRY, entries)
            log(f"autoheal htm-registry — +{added} from feed detail")


# Issue62: 피드 항목 ↔ htm 문서 ↗ 링크 매칭.
# 종래(Issue42_1)는 detail 에 htm 문서 절대경로가 그대로 들어있어야만 연결됐다.
# B모드(claude-htm-ask-*) 폼은 대화 도중 생성돼 완료 메시지에 경로가 없어
# 영구 미연결(↗ 미표시)이었다. 절대경로 → basename → 턴 근접 3단계로 보강.
_HTM_TS_RE = re.compile(r"claude-htm-(?:ask-|auto-)?(\d+)\.html$")
_HTM_TURN_MAX = 6 * 3600   # 첫 피드 항목 대상 최대 소급 윈도우(초)


def _htm_doc_ts(path: str) -> int:
    """htm 문서 파일명에 박힌 생성 timestamp(초) 추출. 실패 시 0."""
    m = _HTM_TS_RE.search(path or "")
    return int(m.group(1)) if m else 0


def _cwd_related(a: str, b: str) -> bool:
    """두 cwd 가 동일하거나 한쪽이 다른쪽의 하위 디렉토리이면 True.
    feed cwd 가 상위(_public), htm 문서 cwd 가 하위(_public/cli)인 사례 대응."""
    if not a or not b:
        return False
    if a == b:
        return True
    return a.startswith(b + os.sep) or b.startswith(a + os.sep)


def _link_feed_htm_docs(hook_feed: list, htm_docs: list) -> None:
    """피드 항목에 htm 문서 카드 제목(htm_title)·열기 URL(htm_view_url)을 연결.
    3단계 매칭 — 앞 단계가 성공하면 해당 항목은 다음 단계 대상에서 제외:
      1) detail 에 htm 문서 절대경로가 그대로 등장 (정확)
      2) detail 에 htm 문서 basename 이 등장 (상대경로·백틱 표기 대응)
      3) 턴 근접 — htm 문서 생성 ts 가 같은 프로젝트의 '직전 Stop ~ 해당 Stop'
         턴 구간에 들면 그 완료 피드 항목에 연결 (B모드 폼 — detail 에 경로
         언급이 전혀 없는 경우 대응)
    feed_buffer 원본 변경 없음 (호출부가 dict 복사본 전달)."""
    docs = [d for d in htm_docs
            if d.get("path") and d.get("view_url") and not d.get("missing")]
    if not docs:
        return
    # --- tier 1 + 2: 텍스트 매칭 ---
    for it in hook_feed:
        if it.get("htm_view_url"):
            continue
        detail = it.get("detail") or ""
        if not detail:
            continue
        for d in docs:
            p = d["path"]
            if p in detail or os.path.basename(p) in detail:
                it["htm_title"] = d.get("title") or ""
                it["htm_view_url"] = d.get("view_url") or ""
                break
    # --- tier 3: 턴 근접 매칭 (텍스트 미연결 항목만) ---
    indexed = sorted(
        ((it.get("ts") or 0, it) for it in hook_feed), key=lambda x: x[0])
    for d in docs:
        dts = _htm_doc_ts(d["path"]) or int(d.get("mtime_ts") or 0)
        if not dts:
            continue
        dcwd = d.get("cwd") or ""
        prev_ts = 0
        target = None
        for fts, it in indexed:
            if not _cwd_related(it.get("cwd") or "", dcwd):
                continue
            # htm 문서는 턴 종료(Stop) 전에 생성되므로 dts <= fts (동일 머신,
            # 시계 오차 무시 가능). 유예를 두면 다음 턴 문서가 직전 완료 피드로
            # 새어 들어가 오연결됨 — 유예 0.
            lower = prev_ts if prev_ts else (fts - _HTM_TURN_MAX)
            if lower < dts <= fts:
                target = it
                break
            prev_ts = fts
        if target is None or target.get("htm_view_url"):
            continue
        # 한 턴에 문서 여러 개면 가장 늦게 생성된 문서를 우선 연결
        if dts >= target.get("_htm_link_ts", 0):
            target["_htm_link_ts"] = dts
            target["htm_title"] = d.get("title") or ""
            target["htm_view_url"] = d.get("view_url") or ""
    for it in hook_feed:
        it.pop("_htm_link_ts", None)


# Issue45: hub registry 항목 파싱 결과 캐시 — (path, mtime) 불변이면 파일 재read·재parse 생략.
# hub 폴링(feed_poll_interval, 다중 브라우저)마다 등록 문서 전수 재파싱하던 오버헤드 제거.
# 추가·변경된 항목만 실제 IO. _load_projects_colors mtime 캐시와 동일 철학.
_DOC_CACHE_CAP = 256
_doc_parse_cache: dict = {}            # abs_path -> {"mtime_ts": float, "data": <any>}
_doc_parse_cache_lock = threading.Lock()


def doc_cache_get(path: str, mtime_ts: float):
    """캐시 hit(동일 mtime) 시 저장 data 반환, miss 시 None."""
    with _doc_parse_cache_lock:
        c = _doc_parse_cache.get(path)
        if c is not None and c["mtime_ts"] == mtime_ts:
            return c["data"]
    return None


def doc_cache_put(path: str, mtime_ts: float, data) -> None:
    """파싱 결과 캐시 적재. 항목 수 상한 초과 시 전체 비움 (registry clear·rename 누수 방지)."""
    with _doc_parse_cache_lock:
        if len(_doc_parse_cache) >= _DOC_CACHE_CAP and path not in _doc_parse_cache:
            _doc_parse_cache.clear()
        _doc_parse_cache[path] = {"mtime_ts": mtime_ts, "data": data}


# Issue258: 레벨 로깅 — Issue698 C0: LOG_LEVELS·LOG_EMOJI·log()·cwd_hash 는 hub_core 로 이동(상단 재노출).
#   임계값은 모듈 전역 `_LOG_THRESHOLD` 재바인딩이 아니라 홀더 `log_state.threshold` (hub_setting.yml log_level → _apply_log_level).


# Issue127 후속: hub 활성 세션 카드 제목을 VSCode 탭 제목(ai-title)과 일치시키기.
#   세션 JSONL 의 {"type":"ai-title","aiTitle":...} 가 VSCode 가 표시하는 제목의 SSOT.
#   live_label(프롬프트 요약)보다 ai-title 을 우선해 카드와 VSCode 가 동일 제목을 보이게 함.
PROJECTS_BASE = os.path.expanduser("~/.claude/projects")
_sid_path_cache: dict = {}             # sid -> 해석된 jsonl 절대경로 (수명 동안 불변 → 1회 해석)
_sid_path_cache_lock = threading.Lock()


def _resolve_session_jsonl(cwd: str, sid: str):
    """세션 JSONL(<sid>.jsonl) 절대경로 해석. (1) cwd 인코딩 직접 경로 (2) glob fallback.
    sid→경로는 세션 수명 동안 불변 → 발견 시 캐시하여 재탐색 회피."""
    if not sid:
        return None
    with _sid_path_cache_lock:
        hit = _sid_path_cache.get(sid)
    if hit:
        return hit
    path = None
    if cwd:
        enc = re.sub(r"[^a-zA-Z0-9]", "-", cwd)   # Claude Code projects dir 인코딩 규칙
        cand = os.path.join(PROJECTS_BASE, enc, f"{sid}.jsonl")
        if os.path.exists(cand):
            path = cand
    if path is None:   # cwd 가 subdir 로 바뀐 세션 등 — 전역 glob 으로 보강
        hits = glob.glob(os.path.join(PROJECTS_BASE, "*", f"{sid}.jsonl"))
        if hits:
            path = hits[0]
    if path:
        with _sid_path_cache_lock:
            if len(_sid_path_cache) >= 512:   # rename·세션 폭증 누수 방지
                _sid_path_cache.clear()
            _sid_path_cache[sid] = path
    return path


def _session_ai_title(cwd: str, sid: str):
    """세션 JSONL 의 최신 ai-title(aiTitle) 반환 — VSCode 탭 제목과 동일. 없으면 None.
    mtime 캐시(doc_cache)로 파일 무변경 시 재파싱 차단. 최신 ai-title 은 보통 EOF 근처라
    뒤에서부터 청크를 확장하며 reverse-scan (대형 세션 파일 전수 읽기 회피)."""
    path = _resolve_session_jsonl(cwd, sid)
    if not path:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    ck = f"aititle:{path}"
    cached = doc_cache_get(ck, st.st_mtime)
    if cached is not None:
        return cached or None    # "" = title 없음 (재스캔 방지용 캐시값)
    # Issue533: 사용자 rename(custom-title)이 ai-title 보다 우선. Claude Code 는 rename 뒤에도
    #   매 턴 custom-title 직후 ai-title 을 재append 하므로, 처음 만난 ai-title 에서 멈추면
    #   rename 이 영원히 가려진다 → ai-title 은 후보로만 두고 같은 window 에서 custom-title 을 계속 찾는다.
    title = None
    size = st.st_size
    try:
        for win in (262144, 1048576, 8388608):
            read = min(size, win)
            with open(path, "rb") as f:
                f.seek(size - read)
                chunk = f.read(read)
            lines = chunk.decode("utf-8", "ignore").splitlines()
            if read < size and lines:
                lines = lines[1:]   # window 경계로 잘린 첫 줄 폐기
            ai = None
            for ln in reversed(lines):
                if '"custom-title"' not in ln and (ai is not None or '"ai-title"' not in ln):
                    continue
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                typ = d.get("type")
                t = d.get("customTitle") if typ == "custom-title" else d.get("aiTitle") if typ == "ai-title" else None
                if not (isinstance(t, str) and t.strip()):
                    continue
                if typ == "custom-title":
                    title = t.strip()
                    break
                ai = t.strip()
            if title is None:
                title = ai
            if title is not None or read >= size:
                break
    except OSError:
        pass
    doc_cache_put(ck, st.st_mtime, title or "")
    return title


def _clean_prompt_excerpt(body: str) -> str:
    """Issue328: 첫 user 프롬프트 원문 → 카드 제목용 1줄 정제.

    slash 커맨드 세션의 첫 user 레코드는 `<command-message>…</command-message>
    <command-name>/dev</command-name><command-args>…` 래퍼라 원문 그대로 쓰면
    카드가 태그로 도배된다. command-name 이 있으면 `/dev 인자` 형태로 축약하고,
    없으면 XML 유사 태그만 제거한다."""
    name = re.search(r"<command-name>\s*(.*?)\s*</command-name>", body, re.S)
    if name:
        cmd = name.group(1).strip()
        args = re.search(r"<command-args>\s*(.*?)\s*</command-args>", body, re.S)
        arg = (args.group(1).strip() if args else "")
        body = f"{cmd} {arg}".strip()
    else:
        body = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", body).strip()


def _session_first_prompt(cwd: str, sid: str, limit: int = 60):
    """Issue328: 세션 JSONL 의 첫 user 프롬프트 1줄 발췌. 없으면 None.

    `ai-title` 은 VSCode 확장만 기록한다 — Zed(ACP/sdk-ts)·터미널 세션 JSONL 엔
    영구히 없다. 그 결과 title 이 항상 비어 Issue166 의 빈 세션 숨김 필터에 걸려
    살아있는 세션이 hub 에서 조용히 사라졌다. 프롬프트 발췌를 최종 폴백으로 둔다.

    head 방향 스캔(첫 user 는 파일 앞쪽) + mtime 캐시 — `_session_ai_title` 동일 패턴.
    첫 user 레코드는 불변이므로 캐시 적중률이 사실상 100%."""
    path = _resolve_session_jsonl(cwd, sid)
    if not path:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    ck = f"firstprompt:{path}"
    cached = doc_cache_get(ck, st.st_mtime)
    if cached is not None:
        return cached or None    # "" = 발췌 불가 (재스캔 방지용 캐시값)
    text = None
    try:
        with open(path, "rb") as f:
            # 첫 user 는 통상 수 KB 이내. 상한을 둬 거대 파일 전수 읽기를 막는다.
            chunk = f.read(1048576)
        for ln in chunk.decode("utf-8", "ignore").splitlines():
            if '"user"' not in ln:
                continue
            try:
                d = json.loads(ln)
            except ValueError:
                continue   # window 경계로 잘린 마지막 줄 등
            if d.get("type") != "user":
                continue
            content = (d.get("message") or {}).get("content")
            texts, _tools, _thinks = _transcript_block_text(content)
            body = " ".join(t for t in texts if t).strip()
            if not body:
                continue   # tool_result 만 있는 user 레코드 → 다음 후보
            body = _clean_prompt_excerpt(body)
            if not body:
                continue
            text = body[:limit].strip()
            break
    except OSError:
        pass
    doc_cache_put(ck, st.st_mtime, text or "")
    return text


def _live_session_title(cwd: str, sid: str, entry: dict):
    """live 세션의 카드 제목 — **판정 단일 지점** (Issue359).

    3단 폴백: ai-title(VSCode SSOT) → live_label(등록 시 전달) → 첫 프롬프트 발췌.
    셋 다 없으면 None = **아직 프롬프트를 받지 않은 세션**이다.

    ⚠️ 이 함수가 단일 지점인 이유 (2026-08-07 실측 사고):
    좀비 킬러(`/kill-empty-live`)는 "빈 세션"을 `live_label` 하나로만 판정했다.
    그런데 제목 소스는 Issue127(ai-title)·Issue328(first-prompt)로 늘어났고 그
    판정만 낡은 채 남았다. 결과로 **Zed·터미널 세션은 화면에 제목이 멀쩡히 떠
    있어도 구조적으로 항상 '빈 세션'** 이었다 — 그 둘은 ai-title 이 없고
    (VSCode 확장 전용) label 도 안 실려 오므로 3단계로만 제목을 얻기 때문이다.
    VSCode 세션도 SessionStart 훅이 label 을 생략하면(Issue121) 똑같이 걸렸다.
    실제로 버튼 1회 클릭에 작업 중이던 7개 세션이 전부 SIGTERM(code 143) 됐다.

    따라서 카드 렌더와 좀비 판정은 **반드시 이 함수 하나를 공유한다**. 제목 소스가
    또 늘어나도 여기만 고치면 양쪽이 함께 따라온다."""
    ai_title = _session_ai_title(cwd, sid)
    if ai_title:
        return ai_title
    lbl = (entry or {}).get("live_label")
    if isinstance(lbl, str) and lbl.strip():
        return lbl.strip()
    return _session_first_prompt(cwd, sid)


def _md_inline_plain(line: str) -> str:
    """md 한 줄 → 카드 요약용 평문 (Issue783 B1).

    종전엔 `[*`_[]()]` 문자를 통째로 지워 링크 URL 이 본문에 이어 붙고(`task.mdvscode://…`)
    식별자 안 밑줄이 사라졌다(`mg-layers_task.md` → `mg-layerstask.md`). 표지만 벗기고 내용은 남긴다:
    이미지 → alt · 링크 → 표시 텍스트 · 인라인 코드 → 내용 · `**`/`__`/단어 경계의 `*`·`_` 강조 표지 제거 · 목록 표지 제거."""
    t = re.sub(r"^(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?", "", line.strip())
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", t)
    t = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"\1", t)
    return t.strip()


_SHELL_I18N_KEYS = ("shell.untitled", "shell.closeAll", "shell.hintClose", "shell.hintSwitch",
                    "shell.claimFailed", "shell.denied", "shell.evicted")   # Issue783 B4 — /hub-shell JS 사전


_ASK_SID_PREFIX_MIN = 8  # Issue782 — 접두 복원은 이보다 짧은 sid(ex) cwd md5 대체값이 아닌 임의 짧은 값)에 쓰지 않는다


def ask_session_meta(cwd: str, sid: str) -> dict:
    """`..ask` 질문 레코드의 세션 축 → `{sid: 전체 세션 id, title: 카드 제목}` (Issue782). 못 찾으면 `{}`.

    생산자(prj3 ask-common.sh `ask_ctx_sid`)는 inbox 폴더용 sid 를 32자로 자른다 — 36자 UUID 와 일치하지 않는다.
    새 생산자는 `session_id` 를 따로 싣지만 구 레코드는 잘린 값뿐이라 다음 순서로 복원한다:
      1) live 세션 정확 일치 → 2) 세션 JSONL 정확 일치 → 3) live 세션 **유일** 접두 일치 → 4) 세션 JSONL **유일** 접두 일치.
    접두 일치가 둘 이상이면 추측하지 않는다(엉뚱한 세션으로 이동시키는 것보다 표기를 비우는 편이 낫다).
    제목은 카드와 같은 판정 단일 지점 `_live_session_title` 을 쓴다 — 모달과 카드의 세션 이름이 갈리지 않게."""
    sid = (sid or "").strip()
    if not sid or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", sid):
        return {}
    cwd = os.path.abspath(os.path.expanduser(cwd)) if cwd else ""
    full, entry = "", None
    with sessions_lock:
        exact = [(k, v) for k, v in sessions.items() if k[1] == sid]
        pref = [(k, v) for k, v in sessions.items() if k[1] != sid and k[1].startswith(sid)] if not exact else []
    if exact:
        full, entry = sid, exact[0][1]
    elif _resolve_session_jsonl(cwd, sid):
        full = sid
    elif len(sid) >= _ASK_SID_PREFIX_MIN:
        live_ids = {k[1] for k, _ in pref}
        if len(live_ids) == 1:
            full, entry = pref[0][0][1], pref[0][1]
        elif not live_ids:
            names = {os.path.basename(p)[:-len(".jsonl")]
                     for p in glob.glob(os.path.join(PROJECTS_BASE, "*", glob.escape(sid) + "*.jsonl"))}
            if len(names) == 1:
                full = names.pop()
    if not full:
        return {}
    try:
        title = _live_session_title(cwd, full, entry) or ""
    except Exception:
        title = ""
    return {"sid": full, "title": title}


def _html_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;"))


def _transcript_block_text(content):
    """JSONL message.content (str|list[block]) → 표시용 (텍스트, [도구라벨]) 추출.
    thinking 블록은 접어두기 위해 별도 수집, tool_use/tool_result 는 한 줄 요약."""
    texts, tools, thinks = [], [], []
    if isinstance(content, str):
        if content.strip():
            texts.append(content.strip())
        return texts, tools, thinks
    if isinstance(content, list):
        for b in content:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text":
                t = b.get("text", "")
                if t and t.strip():
                    texts.append(t.strip())
            elif bt == "thinking":
                t = b.get("thinking", "")
                if t and t.strip():
                    thinks.append(t.strip())
            elif bt == "tool_use":
                tools.append("🔧 " + str(b.get("name", "tool")))
            elif bt == "tool_result":
                # 결과는 길어 한 줄 요약(앞 120자)만
                c = b.get("content", "")
                if isinstance(c, list):
                    c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                c = (str(c) or "").strip().replace("\n", " ")
                tools.append("↩ 결과: " + (c[:120] + ("…" if len(c) > 120 else "")))
    return texts, tools, thinks


_TRANSCRIPT_TURN_LIMIT = 60       # 최근 N개 user/assistant 턴만 렌더
_TRANSCRIPT_TEXT_CHARS = 4000     # 텍스트 블록 1개 최대 길이


def _session_transcript_html(cwd, sid):
    """세션 JSONL → 대화 transcript HTML. content(푸시된 렌더)가 비어 있는
    터미널(CLI) 세션 등에서 '대화 내용 보기' 용도. 최근 N턴만, 긴 텍스트는 절단."""
    path = _resolve_session_jsonl(cwd, sid)
    if not path:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    ck = f"transcript:{path}"
    cached = doc_cache_get(ck, st.st_mtime)
    if cached is not None:
        return cached or None
    turns = []
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for ln in f:
                ln = ln.strip()
                if not ln or '"message"' not in ln:
                    continue
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                t = d.get("type")
                if t not in ("user", "assistant"):
                    continue
                msg = d.get("message")
                if not isinstance(msg, dict):
                    continue
                texts, tools, thinks = _transcript_block_text(msg.get("content"))
                if not texts and not tools and not thinks:
                    continue
                turns.append((t, texts, tools, thinks))
    except OSError:
        return None
    if not turns:
        doc_cache_put(ck, st.st_mtime, "")
        return None
    turns = turns[-_TRANSCRIPT_TURN_LIMIT:]
    parts = ['<div class="transcript">']
    parts.append('<p class="ts-note">⌨️ 터미널(CLI) 세션 — JSONL 대화 transcript '
                 f'(최근 {len(turns)}턴). 실시간 렌더가 아닌 기록 보기.</p>')
    for role, texts, tools, thinks in turns:
        label = "🧑 User" if role == "user" else "🤖 Assistant"
        cls = "ts-user" if role == "user" else "ts-asst"
        parts.append(f'<div class="ts-turn {cls}"><div class="ts-role">{label}</div>')
        for tx in texts:
            tx = tx[:_TRANSCRIPT_TEXT_CHARS] + ("…" if len(tx) > _TRANSCRIPT_TEXT_CHARS else "")
            parts.append(f'<pre class="ts-text">{_html_escape(tx)}</pre>')
        if thinks:
            joined = _html_escape("\n\n".join(th[:_TRANSCRIPT_TEXT_CHARS] for th in thinks))
            parts.append(f'<details class="ts-think"><summary>💭 thinking</summary>'
                         f'<pre>{joined}</pre></details>')
        for tl in tools:
            parts.append(f'<div class="ts-tool">{_html_escape(tl)}</div>')
        parts.append('</div>')
    parts.append('</div>')
    html = "".join(parts)
    doc_cache_put(ck, st.st_mtime, html)
    return html


def _session_ended_payload(cwd, sid):
    """prj3#Issue737: sessions 에 없는 sid 의 /data 폴백 — transcript 가 디스크에 있으면
    «세션 종료» 배너 + transcript 를 SPA mode A 로 낸다. 없으면 None(호출측이 404).
    `ended_at` 은 JSONL mtime — 마지막 기록 시각이 곧 세션이 멈춘 시각이다(별도 종료 기록 없음)."""
    tr = _session_transcript_html(cwd, sid)
    if not tr:
        return None
    ended_at = 0
    path = _resolve_session_jsonl(cwd, sid)
    if path:
        try:
            ended_at = int(os.stat(path).st_mtime)
        except OSError:
            ended_at = 0
    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ended_at)) if ended_at else "시각 미상"
    banner = ('<div class="session-ended-banner">☠️ <b>세션 종료됨</b> — 마지막 기록 '
              f'{_html_escape(when)}. 이 세션은 hub 라이브 목록에서 빠졌고(SessionEnd) 더 이상 응답을 받지 못한다. '
              '아래는 디스크에 남은 대화 transcript 다. 봇 세션이었다면 미응답 사항은 배분자 인박스로 인계된다'
              '(prj3#Issue736 응답 defer).</div>')
    return {
        "content_type": "response",
        "content": banner + tr,
        "mode": "A",
        "updated": ended_at,
        "capabilities": {},
        "can_gc": False,
        "ended": True,
        "ended_at": ended_at,
    }


# Issue28: Projects.md peacock.color 매핑 (cwd 경로 → hex 컬러). mtime 기반 캐시.
# 설치 위치 무관 ($FPM_BASE 기반). env 우선, 없으면 self-detect:
#   server.py = <FPM_BASE>/services/hub/server.py → 3단계 상위가 FPM_BASE.
# (구: ~/_git/___pm 하드코딩 → fg1 등 fpm 설치 머신에서 Projects.md 미발견 → 빈 목록 버그)
FPM_BASE = os.environ.get("FPM_BASE") or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
PROJECTS_MD = os.path.join(FPM_BASE, "Projects.md")
_projects_color_cache: dict = {}
_projects_color_cache_mtime: float = 0.0

# Issue303: 프로젝트 id 정본 패턴 — 정수 | 정수+소문자 | 정수+소문자+정수 (9 / 9a / 9a1).
#   접미는 "9 의 하위 프로젝트" 소속을 나타냄. 하이픈은 cdf 범위 문법(11-16)에 예약,
#   점은 정규식 메타문자라 둘 다 구분자에서 배제됨.
#   ⚠️ id 를 int 로 캐스팅하지 말 것 — 접미 id 는 int 로 담기지 않으며, 그 행이 조용히
#      스킵되면 등록은 됐는데 hub 목록에 안 보이는 상태가 된다.
#   설계 SSOT: <FPM_BASE>/_doc_arch/project-id-scheme.md
_PID_RE = re.compile(r"^([0-9]+)(?:([a-z])([0-9]*))?$")


def _pid_sort_key(pid: str):
    """id 정렬키 — (정수부, 문자부, 하위정수부). 부모 정수 → 그 자식들 → 다음 정수 순."""
    m = _PID_RE.match(str(pid))
    if not m:
        return (float("inf"), "", 0)
    return (int(m.group(1)), m.group(2) or "", int(m.group(3) or 0))

# Issue141: Servers.md — 원격 접근 allowlist 소스. check=O 행만 신뢰 대상.
# FPM_SERVERS_MD env 로 경로 override (플러그인 설치 위치 적응 — FPM_PROJECTS_MD 대칭).
SERVERS_MD = os.environ.get("FPM_SERVERS_MD", os.path.join(REPO_ROOT, "Servers.md"))
# 사설망(RFC1918) prefix — 공개 호스트 경고 판정용.
_PRIVATE_PREFIXES = ("10.", "192.168.", "127.", "169.254.") + tuple(
    f"172.{i}." for i in range(16, 32))


def _parse_servers_md(path: str) -> list:
    """Servers.md 의 Favorite Servers 테이블 파싱 → [{name, host, check, emoji}] 리스트.
    `| id | Name | ssh alias | Host | Port | User | Description | check | Emoji |` 형식.
    Emoji 는 Issue242 로 추가된 optional 마지막 컬럼(맨 끝 배치 → 기존 cells[:8] 파싱 무손상)."""
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.lstrip().startswith("|"):
                    continue
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) < 8:
                    continue
                _id, name, _alias, host, _port, _user, _desc, check = cells[:8]
                # 헤더·구분선 skip (id 가 숫자가 아닌 행).
                if not _id.isdigit():
                    continue
                emoji = cells[8] if len(cells) > 8 else ""
                rows.append({"name": name, "host": host, "check": check, "emoji": emoji})
    except (FileNotFoundError, OSError) as e:
        log(f"[allowlist] Servers.md 읽기 실패: {e}")
    return rows


# Issue242: 이모지 → 헤더 그라디언트 hue 큐레이션 맵. 미등록 이모지는 codepoint 해시 fallback.
#   L(명도)은 렌더 시 42~50% 고정 → 흰 텍스트 대비(명도차) 보장.
_EMOJI_HUE = {
    "🐧": 25, "🐳": 200, "🐋": 200, "🎮": 275, "🖥": 210, "🖥️": 210, "💻": 210,
    "🍎": 355, "🍏": 110, "🐍": 140, "⚡": 48, "🔥": 14, "🌊": 195, "🦾": 285,
    "🚀": 268, "🧠": 305, "🛰": 255, "☁": 205, "☁️": 205, "🪟": 205, "🌐": 190,
    "🟢": 130, "🔵": 215, "🟣": 285, "🟠": 30, "🔴": 358, "🟡": 50,
}


def _emoji_hue(emoji: str) -> int:
    """이모지 → 헤더 hue(0~359). 큐레이션 우선, 없으면 첫 codepoint 해시."""
    if not emoji:
        return 220
    if emoji in _EMOJI_HUE:
        return _EMOJI_HUE[emoji]
    return ord(emoji[0]) % 360


def _self_server_badge() -> tuple:
    """이 hub 서버(hostname)가 Servers.md 에 이모지와 함께 등록돼 있으면 (emoji, hue, name) 반환.
    미등록·이모지 공란이면 (None, None, None). hostname 은 short(첫 `.` 앞) 소문자로 Name 매치."""
    try:
        host = socket.gethostname().split(".")[0].strip().lower()
    except Exception:
        return None, None, None
    if not host:
        return None, None, None
    for row in _parse_servers_md(SERVERS_MD):
        if row.get("name", "").strip().lower() == host and row.get("emoji"):
            emoji = row["emoji"]
            return emoji, _emoji_hue(emoji), row.get("name", host)
    return None, None, None


def _load_server_allowlist() -> tuple:
    """Servers.md 의 check=O 호스트를 allowlist 로 적재 → (exact_ips set, networks list) 반환.
    Host 값에 `/` 가 있으면 CIDR(ip_network)로 해석(Issue175), 아니면 IP 로 resolve.
    resolve/파싱 실패 호스트는 skip+log. 공개 호스트(사설망 외)는 경고 log 로 가시화.
    HOST 가 루프백이 아닐 때(옵트인 개방)만 startup 에서 호출된다."""
    allowed = set()
    nets = []
    for row in _parse_servers_md(SERVERS_MD):
        if row["check"].upper() != "O":
            continue
        host = row["host"]
        # Issue175: CIDR 표기(`host/prefix`) → 서브넷 단위 허용.
        if "/" in host:
            try:
                net = ipaddress.ip_network(host, strict=False)
            except ValueError as e:
                log(f"[allowlist] CIDR 파싱 실패 skip — {row['name']}({host}): {e}")
                continue
            nets.append(net)
            public = not net.is_private
            warn = "  ⚠️ 공개 서브넷 — 노출 위험" if public else ""
            log(f"[allowlist] 허용(CIDR) — {row['name']} → {net}{warn}")
            continue
        try:
            ip = socket.gethostbyname(host)
        except (socket.gaierror, OSError) as e:
            log(f"[allowlist] resolve 실패 skip — {row['name']}({host}): {e}")
            continue
        allowed.add(ip)
        public = not any(ip.startswith(p) for p in _PRIVATE_PREFIXES)
        warn = "  ⚠️ 공개 IP — 노출 위험" if public else ""
        log(f"[allowlist] 허용 — {row['name']}({host}) → {ip}{warn}")
    return allowed, nets


def _ip_allowed(client_ip: str) -> bool:
    """source IP 가 접근 허용 대상인지. ALLOW_ALL(전체 개방 모드)이면 무조건 허용.
    아니면 루프백은 무조건 허용, 그 외는 ALLOWED_IPS(정확 일치) 또는
    ALLOWED_NETS(CIDR 서브넷 멤버십, Issue175)."""
    if ALLOW_ALL:
        return True
    if client_ip in LOOPBACK_IPS or client_ip in ALLOWED_IPS:
        return True
    if ALLOWED_NETS:
        try:
            addr = ipaddress.ip_address(client_ip)
        except ValueError:
            log(f"[allowlist] DENY(parse) — src={client_ip!r}")
            return False
        if any(addr in net for net in ALLOWED_NETS):
            return True
    log(f"[allowlist] DENY — src={client_ip!r} IPs={sorted(ALLOWED_IPS)} NETS={[str(n) for n in ALLOWED_NETS]}")
    return False


def _normalize_host(raw: str) -> str:
    """Host 헤더·설정값 → 비교용 정규형. `:port` 분리 · IPv6 `[...]` 해제 ·
    소문자화 · trailing dot(FQDN 절대표기) 제거. 빈 입력·파손 입력은 빈 문자열."""
    h = (raw or "").strip()
    if not h:
        return ""
    if h.startswith("["):          # IPv6 리터럴 — `[::1]:9876`
        end = h.find("]")
        if end == -1:
            return ""
        h = h[1:end]
    elif h.count(":") == 1:
        # 콜론 1개 + 뒤가 전부 숫자 → 포트. 콜론이 2개 이상이면 대괄호 없는 bare IPv6
        # (`::1`)이므로 건드리지 않는다 — 마지막 `:` 뒤를 포트로 보면 `::1` → `:` 로 뭉개진다.
        head, _, tail = h.partition(":")
        if tail.isdigit():
            h = head
    return h.rstrip(".").lower()


def _is_ip_literal(host: str) -> bool:
    """정규화된 host 가 IP 리터럴인가 (rebinding 판정용)."""
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _build_known_hosts() -> frozenset:
    """수신 허용 이름 집합 산출 — bind_host + advertise_host + localhost +
    hostname(+short+`.local`) + yml extra_hosts. 순수 문자열 조립이라 DNS 불요(bind 지연 0).

    IP 리터럴은 _host_allowed 가 무조건 통과시키므로 판정상 불필요하나,
    거부 로그에 "무엇이 허용 중인지" 를 그대로 보이기 위해 집합에 남긴다."""
    names = set()
    for h in BIND_HOSTS:
        n = _normalize_host(h)
        if n and n != "0.0.0.0":  # 와일드카드 bind 는 이름이 아니다
            names.add(n)
    setting = _load_hub_setting()
    adv = _normalize_host(str(setting.get("advertise_host") or ""))
    if adv:
        names.add(adv)
    for extra in (setting.get("extra_hosts") or []):
        n = _normalize_host(str(extra))
        if n:
            names.add(n)
    names.add("localhost")
    try:
        hn = _normalize_host(socket.gethostname())
    except OSError:
        hn = ""
    if hn:
        names.add(hn)
        short = hn.split(".")[0]
        if short:
            names.add(short)
            names.add(short + ".local")  # mDNS
    return frozenset(n for n in names if n)


def _host_allowed(raw_host: str, client_ip: str) -> bool:
    """Issue379: 수신 이름 게이트. 요청이 도달한 소켓이 아니라 **어느 이름으로 불렸는지**를 본다.

    통과 조건:
      1. 게이트 비활성(host_gate=false) 또는 known 집합 공집합 → fail-open(종전 동작)
      2. Host 가 IP 리터럴 → 항상 통과. rebinding 은 반드시 도메인 이름을 Host 로 보내므로
         방어를 약화시키지 않는다. 반대로 게이트 오설정 시 `http://127.0.0.1:9876` 으로
         항상 복구 가능하게 하여 자물쇠에 갇히는 사고를 구조적으로 막는다
      3. Host 부재(HTTP/1.0) → 루프백 소스에 한해 통과 (로컬 스크립트·curl)
      4. known 집합 멤버십"""
    if not HOST_GATE or not KNOWN_HOSTS:
        return True
    host = _normalize_host(raw_host)
    if not host:
        if client_ip in LOOPBACK_IPS:
            return True
        log(f"[hostgate] DENY(absent) — src={client_ip!r}")
        return False
    if _is_ip_literal(host):
        return True
    if host in KNOWN_HOSTS:
        return True
    log(f"[hostgate] DENY — host={host!r} src={client_ip!r} KNOWN={sorted(KNOWN_HOSTS)}")
    return False


# Issue530: Projects.md 표 컬럼 해석 단일 지점 — 헤더 명칭으로 위치를 찾는다.
#   위치 인덱스(cells[6]=emoji·cells[7]=color)로 읽으면 `tdd` 같은 컬럼이 중간에 끼는 순간
#   한 칸씩 밀려 color 가 비고(→ 진한 hsl fallback) 이모지 자리에 엉뚱한 값이 뜬다.
#   헤더를 못 알아보면 구 8컬럼 배치로 fallback (구 표·테스트 픽스처 호환).
_PROJECTS_COL_ALIASES = {
    "name": ("프로젝트명", "name"),
    "domain": ("dmn", "domain"),
    "path": ("경로", "path"),
    "desc": ("설명", "desc"),
    "emoji": ("이모지", "emoji"),
    "color": ("color",),
}
_PROJECTS_COL_LEGACY = {"name": 1, "domain": 3, "path": 4, "desc": 5, "emoji": 6, "color": 7}


def _projects_header_index(cells: list) -> dict:
    """헤더 행이면 {논리명: 위치}, 아니면 빈 dict. color·경로 둘 다 있어야 헤더로 본다."""
    low = [c.strip().lower() for c in cells]
    idx = {}
    for key, names in _PROJECTS_COL_ALIASES.items():
        for i, c in enumerate(low):
            if c in names:
                idx[key] = i
                break
    return idx if "color" in idx and "path" in idx else {}


def _projects_table_rows() -> list:
    """Projects.md 📋 표의 행을 {id,name,domain,path,desc,emoji,color} dict 로 (파일 순서).
    color 는 hex 가 아니면 빈 문자열. 예외는 호출자가 처리한다."""
    rows: list = []
    col = dict(_PROJECTS_COL_LEGACY)
    with open(PROJECTS_MD, "r", encoding="utf-8") as f:
        for line in f:
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            hdr = _projects_header_index(cells)
            if hdr:
                col = dict(_PROJECTS_COL_LEGACY, **hdr)
                continue
            if len(cells) < 8:
                continue
            # Issue303: 접미 id(9a) 포함 — 문자열로 보존(int 캐스팅 금지). 구분선 skip.
            pid = cells[0]
            if not _PID_RE.match(pid):
                continue

            def cell(key):
                i = col[key]
                return cells[i] if i < len(cells) else ""

            color = cell("color").strip()
            if not re.fullmatch(r"#[0-9a-fA-F]{3,8}", color):
                color = ""
            rows.append({
                "id": pid,
                "name": cell("name"),
                "domain": cell("domain"),
                "path": cell("path").strip("`").strip(),
                "desc": cell("desc"),
                "emoji": cell("emoji").strip(),
                "color": color,
            })
    return rows


def _load_projects_colors() -> dict:
    """Projects.md 의 📋 프로젝트 테이블에서 cwd 경로 → peacock.color 매핑 추출."""
    global _projects_color_cache, _projects_color_cache_mtime
    try:
        st = os.stat(PROJECTS_MD)
    except FileNotFoundError:
        return {}
    if st.st_mtime == _projects_color_cache_mtime and _projects_color_cache:
        return _projects_color_cache
    mapping: dict = {}
    try:
        for r in _projects_table_rows():
            if r["path"] and r["color"]:
                mapping[os.path.expanduser(r["path"]).rstrip("/")] = r["color"]
    except Exception as e:
        log(f"_load_projects_colors failed: {e}")
        return _projects_color_cache or {}
    _projects_color_cache = mapping
    _projects_color_cache_mtime = st.st_mtime
    return mapping


# Issue46: Projects.md 이모지 컬럼 매핑 (cwd 경로 → 이모지). mtime 기반 캐시.
_projects_emoji_cache: dict = {}
_projects_emoji_cache_mtime: float = 0.0


def _load_projects_emojis() -> dict:
    """Projects.md 의 📋 프로젝트 테이블에서 cwd 경로 → 이모지 매핑 추출."""
    global _projects_emoji_cache, _projects_emoji_cache_mtime
    try:
        st = os.stat(PROJECTS_MD)
    except FileNotFoundError:
        return {}
    if st.st_mtime == _projects_emoji_cache_mtime and _projects_emoji_cache:
        return _projects_emoji_cache
    mapping: dict = {}
    try:
        for r in _projects_table_rows():
            if r["path"] and r["emoji"]:
                mapping[os.path.expanduser(r["path"]).rstrip("/")] = r["emoji"]
    except Exception as e:
        log(f"_load_projects_emojis failed: {e}")
        return _projects_emoji_cache or {}
    _projects_emoji_cache = mapping
    _projects_emoji_cache_mtime = st.st_mtime
    return mapping


def _project_emoji(cwd: str) -> str:
    """cwd 경로에 매핑된 Projects.md 이모지. 미등록 시 빈 문자열.
    Issue282: exact 실패 시 _resolve_project_root prefix fallback —
    서브폴더 cwd 카드도 name(prefix 매칭)과 동일 기준으로 이모지 유지."""
    if not cwd:
        return ""
    abs_cwd = os.path.expanduser(cwd).rstrip("/")
    exact = _load_projects_emojis().get(abs_cwd, "")
    if exact:
        return exact
    return _resolve_project_identity(abs_cwd).get("emoji", "")


def _classify_model_tier(model_id: str) -> str:
    """Issue273: model_id → tier 문자열 (hub 활성세션 카드 신호등 이모지용).
    소문자 substring 매칭 → 버전 접미·`[1m]` 등 무관하게 안정. 미상 → "" (카드 무표시).
    tier↔이모지 매핑은 client(HUB_HTML): 🟣 opus / 🔵 sonnet / 🟢 haiku / 🟠 fable."""
    m = (model_id or "").lower()
    for tier in ("opus", "sonnet", "haiku", "fable"):
        if tier in m:
            return tier
    return ""


# Issue: Project List 팝업용 — Projects.md 📋 프로젝트 테이블 전체 행 추출. mtime 기반 캐시.
_projects_list_cache: list = []
_projects_list_cache_mtime: float = 0.0


def _load_projects_list() -> list:
    """Projects.md 📋 프로젝트 테이블에서 전체 프로젝트 메타 추출 (id/name/domain/path/desc/emoji/color)."""
    global _projects_list_cache, _projects_list_cache_mtime
    try:
        st = os.stat(PROJECTS_MD)
    except FileNotFoundError:
        return []
    if st.st_mtime == _projects_list_cache_mtime and _projects_list_cache:
        return _projects_list_cache
    try:
        rows: list = _projects_table_rows()
    except Exception as e:
        log(f"_load_projects_list failed: {e}")
        return _projects_list_cache or []
    rows.sort(key=lambda r: _pid_sort_key(r["id"]))
    _projects_list_cache = rows
    _projects_list_cache_mtime = st.st_mtime
    return rows


# Issue699 U2: 이슈맵 탐지·캐시·생성·배지 집계·프로젝트 트리/아이덴티티 맵 상수·pm-group 실행은 project_maps.py 로 이동(상단 `from project_maps import …` 재노출).
#   server 에 남긴 것: 아래 `_issue_map_roots`·`_issue_map_cwd_for`·`_issue_map_openable`(server 의 패치 가능 이름·`_load_projects_list` 에 의존)과
#   그룹 래퍼 2개(REPO_ROOT 를 호출 시점에 읽는다). `_issue_map_builder` 패치는 `project_maps._issue_map_builder` 로 한다.
def _issue_map_roots() -> set:
    """Issue503: 이슈맵 게이트의 cwd 화이트리스트 — 활성 hub 프로젝트 ∪ `Projects.md` 등록 트리.
    GET `/issue-map` 과 POST `/issue-map/rebuild` 가 **같은 함수**를 쓴다. 읽기와 쓰기의
    허용 범위가 갈리면, 보이는 맵을 못 고치거나 못 보는 맵을 고치는 쪽으로 어긋난다."""
    roots = set()
    with projects_lock:
        for p in projects.values():
            c = p.get("cwd") or ""
            if c:
                roots.add(os.path.realpath(os.path.expanduser(c)))
    for r in _load_projects_list():
        p = (r.get("path") or "").strip()
        if p:
            roots.add(os.path.realpath(os.path.expanduser(p)))
    return roots


def _issue_map_cwd_for(proj_cwd: str) -> str:
    """Issue634: md 셸 헤더 🗺️ 버튼 재료 — 모든 md 셸 문서(`/md-doc`·`/mq-doc`·`/sched-*`·라이브 뷰)가 이 하나를 탄다.

    판정은 `_issue_map_openable`(봇 카드 🗺·`/issue-map` 과 같은 단일 지점) — `Issue_map.htm` 존재가 아니다."""
    return (_issue_map_openable(proj_cwd) or "") if proj_cwd else ""


def _issue_map_openable(cwd: str, roots=None) -> str | None:
    """prj3#Issue818: «이 cwd 로 이슈맵을 열 수 있는가» 의 **판정 단일 지점** — 열 수 있으면 프로젝트 루트.

    = 등록 트리 안의 cwd 이고, 상향 탐색한 `Issue.md` 의 루트도 등록 트리 안(게이트 2·3).
    `Issue_map.htm` 존재는 재료가 아니다 — 그것은 gitignore 산출물(캐시)이고 등록·종결 절차는
    «존재 시만» 재생성하므로, 한 번도 수동 생성하지 않은 prj 는 영원히 없다. 파일 존재로 판정하면
    봇 카드 🗺 이슈맵이 404 막다른 길이 된다(2026-09-29 실측). serve(`/issue-map`)와 봇 카드
    «지시 중» 링크가 이 함수 하나를 공유한다 — 클라이언트는 재판정하지 않고 신호만 읽는다.
    """
    if not cwd:
        return None
    if roots is None:
        roots = _issue_map_roots()
    cwd_real = os.path.realpath(os.path.expanduser(cwd))
    if not _issue_map_within(cwd_real, roots):
        return None
    issue_md = _find_issue_md(cwd_real)
    if not issue_md:
        return None
    root = os.path.dirname(issue_md)
    return root if _issue_map_within(root, roots) else None


def projects_map_groups_read(base: str = None) -> tuple:
    """GET /projects-map/groups — Issue699 U2: 구현은 project_maps. base 기본값 REPO_ROOT 는 **호출 시점**에 여기서 읽는다(테스트 패치 유효)."""
    return project_maps.projects_map_groups_read(base or REPO_ROOT)


def projects_map_groups_apply(base: str, body: dict) -> tuple:
    """POST /projects-map/groups — Issue699 U2: 구현은 project_maps. base 기본값 REPO_ROOT 는 호출 시점에 읽는다."""
    return project_maps.projects_map_groups_apply(base or REPO_ROOT, body)


# Issue352: .hub-state 디렉토리 스캔 결과 단기 캐시. collect(5초 polling)가 프로젝트 수만큼
#   _htm_state() 를 호출하면 listdir 이 그 횟수만큼 반복된다 — 1회 스캔 결과를 공유한다.
#   판정 로직 자체는 _htm_state() 단일 지점 유지 (규칙5).
_HTM_STATE_TTL = 2.0
_htm_state_cache = (0.0, {})
_htm_state_cache_lock = threading.Lock()


def _htm_state_entries() -> dict:
    """{hash_prefix: content} — .hub-state 디렉토리 1회 스캔 결과 (TTL 2초)."""
    global _htm_state_cache
    now = time.time()
    with _htm_state_cache_lock:
        exp, data = _htm_state_cache
        if now < exp:
            return data
    state_dir = os.path.join(os.path.expanduser("~"), ".claude", ".hub-state")
    out = {}
    try:
        for fn in os.listdir(state_dir):
            try:
                with open(os.path.join(state_dir, fn), encoding="utf-8") as f:
                    out[fn.split("__", 1)[0]] = f.read().strip()
            except OSError:
                continue
    except (FileNotFoundError, OSError):
        pass
    with _htm_state_cache_lock:
        _htm_state_cache = (now + _HTM_STATE_TTL, out)
    return out


def _htm_state_cache_clear() -> None:
    """토글 직후 캐시 무효화 — 쓴 값을 같은 요청에서 바로 되읽어야 하므로 TTL 을 못 기다린다."""
    global _htm_state_cache
    with _htm_state_cache_lock:
        _htm_state_cache = (0.0, {})


def _htm_state(path: str) -> tuple:
    """프로젝트 경로의 htm 자동 모드 effective off 여부 + 사유 계산.
    htm-trigger.sh 판정 우선순위 복제: SYSTEM_OFF_FLAG > per-cwd STATE_FILE > 프로젝트 default(on).
    Project List 행은 모두 등록 프로젝트이므로 default 는 on. 반환: (off: bool, reason: str)."""
    home = os.path.expanduser("~")
    if os.path.exists(os.path.join(home, ".claude", ".hub-system-off")):
        return True, "시스템 OFF (..hub off)"
    abs_cwd = os.path.expanduser(path).rstrip("/")
    h = hashlib.md5(abs_cwd.encode("utf-8")).hexdigest()[:8]
    if _htm_state_entries().get(h) == "off":
        return True, "프로젝트 stop (..hub stop)"
    return False, ""


def _htm_label(path: str) -> str:
    """htm-trigger.sh 라벨 규칙 복제: 마지막 path segment. basename 이 '_'로 시작하면
    parent-base 결합 (ex: _public → fSnippet-_public). 비안전 문자 → '_', 최대 48자."""
    cwd = os.path.expanduser(path).rstrip("/")
    if not cwd:
        return "unknown"
    parts = cwd.split("/")
    base = parts[-1] if parts else "unknown"
    parent = parts[-2] if len(parts) >= 2 else ""
    label = f"{parent}-{base}" if base.startswith("_") and parent else base
    return re.sub(r"[^A-Za-z0-9._-]", "_", label)[:48] or "unknown"


def _htm_state_file(path: str) -> tuple:
    """(state_dir, state_file_path) 반환. 기존 라벨 파일이 있으면 그 경로, 없으면 신규 라벨 경로."""
    home = os.path.expanduser("~")
    state_dir = os.path.join(home, ".claude", ".hub-state")
    abs_cwd = os.path.expanduser(path).rstrip("/")
    h = hashlib.md5(abs_cwd.encode("utf-8")).hexdigest()[:8]
    try:
        for fn in os.listdir(state_dir):
            if fn == h or fn.startswith(h + "__"):
                return state_dir, os.path.join(state_dir, fn)
    except (FileNotFoundError, OSError):
        pass
    return state_dir, os.path.join(state_dir, f"{h}__{_htm_label(path)}")


# Issue700 U5: aoa-mq 큐 수집(`_mq_read_dir`·`_mq_policy`·in_progress 경과·`_mq_claimed_session`·`_claimed_with_view`·`_session_view_url`)은 mq.py 로 이동(상단 `from mq import …` 재노출).
#   MQ_DIR·MQ_DONE_LIMIT 는 mq 소유 — server 에서는 `__getattr__` 가 읽기 호환(본문은 `mq.MQ_DIR`).


# Issue595: VSCode 확장(anthropic.claude-code `extension.js` 의 목록 필터)이 세션 목록에서 빼는
#   세션 꼴. 여기 속하면 `open?session=<sid>` 가 그 세션을 못 찾고 **빈 새 세션**을 연다 —
#   mq [진행]·`fpm-do -p`·봇 몸체(`claude -p`)가 전부 `sdk-cli` 다. 확장이 바뀌면 여기만 고친다.
_HEADLESS_ENTRYPOINTS = ("sdk-cli", "sdk-ts", "sdk-py")
_HEADLESS_SESSION_KINDS = ("daemon", "daemon-worker")

_TRANSCRIPT_HEAD_CACHE = {}     # sid → {cwd, entrypoint, session_kind}. 머리 기록은 바뀌지 않는다


def _transcript_head(sid):
    """트랜스크립트 첫 200줄에서 cwd·entrypoint·sessionKind 를 읽는다(기록된 값 — 추측 아님).
    트랜스크립트가 없으면 None. 하나라도 읽혔을 때만 캐시한다."""
    if sid in _TRANSCRIPT_HEAD_CACHE:
        return _TRANSCRIPT_HEAD_CACHE[sid]
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", sid or ""):
        return None
    path = _resolve_session_jsonl("", sid)
    if not path:
        return None
    head = {"cwd": None, "entrypoint": None, "session_kind": None}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i > 200:
                    break
                if '"cwd"' not in line and '"entrypoint"' not in line and '"sessionKind"' not in line:
                    continue
                try:
                    d = json.loads(line) or {}
                except ValueError:
                    continue
                c = d.get("cwd")
                if not head["cwd"] and c and os.path.isdir(c):
                    head["cwd"] = c
                if not head["entrypoint"] and d.get("entrypoint"):
                    head["entrypoint"] = str(d["entrypoint"])
                if not head["session_kind"] and d.get("sessionKind"):
                    head["session_kind"] = str(d["sessionKind"])
                if head["cwd"] and head["entrypoint"] and head["session_kind"]:
                    break
    except OSError:
        return None
    if any(head.values()):
        _TRANSCRIPT_HEAD_CACHE[sid] = head
    return head


def _transcript_cwd(sid):
    return (_transcript_head(sid) or {}).get("cwd")


def _transcript_headless(sid):
    """Issue595: 트랜스크립트가 VSCode 가 열 수 없는 headless 세션을 가리키는가."""
    head = _transcript_head(sid) or {}
    return (head.get("entrypoint") in _HEADLESS_ENTRYPOINTS
            or head.get("session_kind") in _HEADLESS_SESSION_KINDS)


# Issue700 U5: 분류 로더(`_mq_classifier`)·`_mq_collect`·/mq-doc 문서 조립(`_mq_find_item`·`_mq_message_md`·`_mq_item_md` 등)·`_mq_source_cwd` 는 mq.py 로 이동(상단 재노출).


# Issue700 U6: schedule.sh 호출 래퍼(`_schedule_collect`·`_schedule_sh`·`_schedule_catalog`·`_schedule_suggest`)와 잡 로그 뷰(`_sched_log_*`·`_fmt_bytes`)는 hub_schedule.py 로 이동(상단 `from hub_schedule import …` 재노출).
#   SCHEDULE_SH 등 값 상수는 hub_schedule 소유 — server 에서는 `__getattr__` 가 읽기 호환(본문은 `hub_schedule.SCHEDULE_SH`).


# Issue700 U5: 잡 탭 「⏰ 큐 예약」(`AOA_MQ_ENQUEUE`·`_mq_enqueue_job`)은 mq.py 로 이동(상단 재노출).


# Issue700 U6: `_schedule_user_cmd`·`_schedule_dispatch_job`(schedule.sh user/dispatch 호출)은 hub_schedule.py 로 이동(상단 재노출).


# _MQ_PAGE_HTML → hub_page_mq.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)


def _projects_list_with_htm() -> list:
    """_load_projects_list() 결과에 htm off 상태 주입. htm 상태는 Projects.md mtime 과
    무관하게 변하므로 캐시 밖에서 매 요청 계산 (state 파일은 소수 → IO 경량).

    Issue368: Project List 의 `Map` 컬럼용으로 이슈맵 보유 여부도 함께 싣는다. 판정은
    카드 🗺️ 와 **같은 함수**(`_issue_map_visible`/`_issue_map_stale`)를 쓴다 — 두 화면이
    같은 프로젝트를 다르게 말하지 않게 하는 것이 목적이라, 여기서 따로 판정하지 않는다.
    스캔은 TTL 30s 캐시를 공유하고 팝업 열 때만 호출되므로 폴링 비용에 영향이 없다."""
    rows = _load_projects_list()
    out = []
    for r in rows:
        path = r.get("path", "")
        off, reason = _htm_state(path)
        out.append({
            **r,
            "htm_off": off,
            "htm_reason": reason,
            "issue_map": _issue_map_visible(path),
            # Issue372: 그래프 유무와 별개로 "맵 문서가 있는가" — 소비처(Projects_map 팝업)가
            #   ①없음 ②문서만 ③문서+그래프 3단으로 갈라 표현한다. 같은 TTL 캐시를 쓴다.
            "issue_map_file": _issue_map_exists(path),
            "issue_map_stale": _issue_map_stale(path),
        })
    return out


def _hub_off_stats() -> dict:
    """Issue352: hub OFF 배지용 집계 — 등록 프로젝트(Projects.md) 중 effective off 개수 +
    시스템 전역 OFF 여부. state 스캔은 _htm_state_entries() 캐시(TTL 2초)라 5초 polling 무해."""
    sys_off = os.path.exists(
        os.path.join(os.path.expanduser("~"), ".claude", ".hub-system-off"))
    rows = _projects_list_with_htm()
    return {
        "hub_system_off": sys_off,
        "hub_off_count": sum(1 for r in rows if r.get("htm_off")),
        "hub_off_total": len(rows),
    }


# ── 핀봇(fbot) 현황 — prj3#Issue438 ③ (hub 상시 표시) ────────────────────────
# 왜 hub 가 registry.db 를 직접 읽는가: 봇 상태의 SSOT 는 레지스트리 단일 레코드이고,
#   hub 렌더와 HR 게이트가 그 레코드를 **공용**한다(prj3 fbot-arch §F1 "판정 단일 지점").
#   중간 캐시·사영 파일을 새로 만들면 그 순간 판정이 둘로 갈라진다.
# 범용 배포: fbot 미설치 환경에서는 DB·아이콘이 통째로 없다 → 조용히 빈 결과(섹션 자체 미표시).
#   경로는 env 우선 + $HOME 상대. 개인 경로 하드코딩 금지(fbot-arch §범용 배포 요건).
# 기본값은 제품 중립 `~/.claude/data/aoa` (prj3#Issue450) — 위 주석의 "개인 경로 하드코딩
#   금지" 를 정작 이 줄이 어기고 있었다. 설치 환경은 AOA_MEMORY_DIR 로 실경로를 준다.
FBOT_AOA_DIR = os.environ.get("AOA_MEMORY_DIR") or os.path.join(
    os.path.expanduser("~"), ".claude", "data", "aoa")
# icon 컬럼은 `data/fbot/icons/<id>.svg` 처럼 **fbot 루트 기준 상대경로**로 저장된다.
FBOT_ROOT = os.environ.get("FBOT_ROOT") or os.path.join(os.path.expanduser("~"), ".claude")


def _fbot_idle_ttl_secs() -> int:
    """수신대기(waiting_input) 봇의 lease 만료 유예 — Issue531.

    reap(prj3 `hooks/fbot-state.py` `idle_ttl_secs`, prj3#Issue554)과 **같은 수치**를 봐야
    한다. 갈리면 reap 은 살려두는 유휴 세션을 화면만 "크래시 의심" 으로 부른다(나래 실측).
    그래서 숫자를 복제하지 않고 같은 policy.yml 을 **같은 순서**로 읽는다:
    ⓐ `FBOT_AOA_DIR/policy.yml` ⓑ `FBOT_ROOT/data/aoa/policy.yml` ⓒ `policy_org.yml`,
    전부 없거나 키가 없으면 reap 의 폴백과 같은 7200.
    """
    for path in (os.path.join(FBOT_AOA_DIR, "policy.yml"),
                 os.path.join(FBOT_ROOT, "data", "aoa", "policy.yml"),
                 os.path.join(FBOT_ROOT, "data", "aoa", "policy_org.yml")):
        if not os.path.exists(path):
            continue
        # reap 은 **처음 존재하는 파일**만 본다 — 키가 없다고 다음 파일로 넘어가지 않는다.
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    m = re.match(r"^idle_ttl_secs:\s*(\d+)", line)
                    if m:
                        return int(m.group(1))
        except OSError:
            pass
        return 7200
    return 7200
# 활성 = 퇴근(checkout) 이 아닌 모든 상태. 이슈 ③ 의 표시 조건 그대로.
# prj3#Issue610 — **표시 전용 별칭 해소.** 이름 개편(2026-09-10) 이전 원장의 `payload` 는
#   *그때의 기록* 이라 소급 치환하지 않기로 했다(사용자 지시). 그러나 화면에 옛 id 가 그대로
#   뜨면 사람은 "안 바뀐 것" 으로 읽는다 — **저장은 원본, 표시는 현재 이름**으로 가른다.
#   매핑 정본: prj3 `_doc_arch/fbot-naming.md` §구 이름 매핑.
_FBOT_ID_ALIAS = (
    ("fbot-taskmgr-", "fbot-lead-"),
    ("fbot-exec-narae", "fbot-chief-narae"),
    ("fbot-taskmgr", "fbot-lead"),
    ("fbot-recruit", "fbot-scout"),
)


# role 값은 id 와 달리 **단어 그대로**라 위 접두 규칙에 걸리지 않는다. 별도 표로 정확 일치 해소한다.
_FBOT_ROLE_ALIAS = {
    "taskmgr": "lead", "exec": "chief", "recruit": "scout",
    "igmaker": "graphic", "consultant": "consult",
}


def _fbot_role_alias(role: str) -> str:
    """보존된 원장 payload 의 옛 role 을 현재 role 로 — **표시 계층에서만** 쓴다."""
    return _FBOT_ROLE_ALIAS.get(role or "", role)


def _fbot_alias(text: str) -> str:
    """옛 bot_id 문자열을 현재 이름으로 — **표시 계층에서만** 쓴다."""
    if not text:
        return text
    for old, new in _FBOT_ID_ALIAS:
        if old in text:
            text = text.replace(old, new)
    return text


FBOT_ACTIVE_STATES = ("checkin", "working", "waiting_input", "waiting_child")
# prj3 hooks/fbot-state.py STATE_LABEL 과 동일 매핑 (표기 SSOT 는 prj3, 여기는 표시용 사본).
FBOT_STATE_LABEL = {
    "checkin": "출근중", "working": "작업중", "waiting_input": "수신대기",
    "waiting_child": "완료대기", "checkout": "퇴근",
}
FBOT_STATE_EMOJI = {
    "checkin": "🟡", "working": "🟢", "waiting_input": "⏳",
    "waiting_child": "🔵", "checkout": "⬜",
}
_FBOT_ICON_MAX = 16 * 1024  # data URI 인라인 상한. 초과분은 아이콘 없이 색 dot 폴백.


def _fbot_icon_data_uri(icon_rel: str) -> str:
    """봇 아이콘 SVG 를 data URI 로 인라인. 실패는 전부 빈 문자열(색 dot 폴백).

    새 정적 라우트를 만들지 않는 이유 — 아이콘은 166~340B 라 payload 인라인이 더 싸고,
    파일 경로를 URL 로 노출하지 않아 경로 탈출 대응면이 아예 생기지 않는다.
    """
    if not icon_rel or not isinstance(icon_rel, str):
        return ""
    base = os.path.realpath(os.path.join(FBOT_ROOT, "data", "fbot", "icons"))
    path = os.path.realpath(os.path.join(FBOT_ROOT, icon_rel))
    # 경로 탈출 차단 — DB 값이 오염돼도 아이콘 디렉터리 밖은 읽지 않는다.
    if not (path == base or path.startswith(base + os.sep)):
        return ""
    try:
        if os.path.getsize(path) > _FBOT_ICON_MAX:
            return ""
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return ""
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")


def _fbot_today_counts(con) -> dict:
    """열려 있는 registry 커넥션으로 **오늘(로컬 자정 이후)** fbot job 원장을 집계 (Issue400).

    반환 {"dispatched": n, "done": m, "cancelled": k, "last_ts": epoch|None}.
    job 테이블 부재·읽기 실패는 빈 dict — 유휴 요약 줄에서 그 항목만 생략한다
    (여기서 예외를 올리면 봇 카드 전체가 날아가므로 fail-soft).

    ⚠️ 판정 두 가지가 실측으로 정해졌다:
      * `store` 로 거르지 않는다 — 원장의 store 가 `'fbot'` 과 `''` 로 갈려 있어
        `store='fbot'` 필터는 세션 완료분을 통째로 놓친다. `kind LIKE 'fbot_%'` 가 정답
      * `job` 에 완료 시각 컬럼이 없다 — 집계 기준은 **created_at** 이다. i18n 문구·
        툴팁이 "오늘 생성분" 임을 밝힌다. 추정치를 확정치로 보이게 하지 않는다
    """
    midnight = int(time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1)))
    try:
        row = con.execute(
            "SELECT"
            " SUM(kind='fbot_dispatch') AS dispatched,"
            " SUM(status='done' AND kind IN ('fbot_dispatch','fbot_session')) AS done,"
            " SUM(status='cancelled' AND kind='fbot_dispatch') AS cancelled"
            " FROM job WHERE kind LIKE 'fbot_%' AND created_at >= ?",
            (midnight,)).fetchone()
        last = con.execute(
            "SELECT MAX(created_at) FROM job WHERE kind LIKE 'fbot_%'").fetchone()
    except sqlite3.Error as e:
        log(f"_fbot_today_counts skipped: {e}", "WARNING")
        return {}
    return {
        "dispatched": int(row[0] or 0),
        "done": int(row[1] or 0),
        "cancelled": int(row[2] or 0),
        "last_ts": int(last[0]) if last and last[0] else None,
    }


def _fbot_root_map(parents: dict) -> dict:
    """Issue402: bot_id → 소속 **루트 봇** id. 조직도 그룹핑의 단일 판정원이다.

    루트 = 부모가 없거나, 부모가 레지스트리에 **없는** 봇. 끊긴 채용 사슬(부모가 해고·
    삭제된 경우)을 버리면 그 봇이 조직에서 통째로 사라지므로 자기 자신을 루트로 세운다.
    순환(데이터 오염)은 방문 집합으로 끊는다 — 여기서 무한 루프가 나면 hub 홈 payload
    수집 스레드가 통째로 멈춘다.

    prj3#Issue611 — 부모 id 는 **별칭 해소 후** 조회한다. 이름 개편(Issue610) 이전에 채용된
    봇의 `parent_bot_id` 는 `fbot-taskmgr` 같은 옛 id 로 원장에 남아 있고(저장은 원본이 원칙),
    명부의 실제 id 는 `fbot-lead` 다. 원문 그대로 찾으면 **전원이 "부모 없음"** 으로 떨어져
    25개 봇이 25개 루트가 되고 조직이 화면에서 통째로 소실됐다(실측 2026-09-10).
    해소를 여기 두는 이유는 루트 판정이 단일 지점이기 때문이다 — 호출부마다 풀면 한 곳이
    빠진 순간 같은 증상이 그 화면에서만 되살아난다.
    """
    out = {}
    for bid in parents:
        seen = {bid}
        cur = bid
        while True:
            p = _fbot_alias(parents.get(cur) or "")
            if not p or p not in parents:
                break
            if p in seen:
                # 순환(오염 데이터) — 이 사슬엔 진짜 루트가 없다. 자기 자신을 루트로
                #   세워 어느 그룹에도 못 들어가 사라지는 일을 막는다.
                cur = bid
                break
            seen.add(p)
            cur = p
        out[bid] = cur
    return out


def _fbot_bind_cols(con) -> list:
    """`bot` 테이블에 실재하는 **결속 컬럼**(prj3#Issue448 `session_id`·`tmux_target`)만 반환.

    Issue445: 두 컬럼은 `ALTER TABLE ADD COLUMN` 으로 뒤늦게 들어왔다 — 마이그레이션 전
    DB 를 만나면 명시 SELECT 가 `no such column` 으로 죽고, 그 예외는 "no such table"
    분기에도 안 걸려 **핀봇 섹션이 통째로 오류**가 된다. 있으면 싣고 없으면 조용히 뺀다
    (봇 표시는 결속 정보 없이도 성립하므로 여기서는 fail-soft 가 옳다).
    """
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(bot)")}
    except sqlite3.Error as e:
        log(f"_fbot_bind_cols skipped: {e}", "WARNING")
        return []
    return [c for c in ("session_id", "tmux_target") if c in cols]


def _rowval(row, key, default=None):
    """`sqlite3.Row` 선택적 컬럼 접근 — SELECT 에 없으면 KeyError 대신 기본값."""
    try:
        return row[key] if key in row.keys() else default
    except (IndexError, KeyError):
        return default


def _fbot_session_counts(con) -> dict:
    """열린 registry 커넥션으로 봇별 `fbot_session` 건수 집계 → 노드 배지용.

    세션 원장은 **엣지가 아니다** — "그 봇이 몇 번 일했나" 라서 위임 관계로 그리면
    자기 자신을 가리키는 헛 화살표가 된다(Issue402 상세). 실패는 빈 dict (fail-soft).
    """
    try:
        rows = con.execute(
            "SELECT owner, COUNT(*) FROM job WHERE kind='fbot_session'"
            " AND owner IS NOT NULL AND owner<>'' GROUP BY owner").fetchall()
    except sqlite3.Error as e:
        log(f"_fbot_session_counts skipped: {e}", "WARNING")
        return {}
    return {r[0]: int(r[1]) for r in rows}


def _fbot_last_seen(con) -> dict:
    """열린 registry 커넥션으로 봇별 **마지막 job 시각**(epoch) 집계 (Issue405).

    퇴근 칩의 최신성 판정원이다. `_fbot_today_counts` 의 `last_ts` 는 조직 전체 1건이라
    "어느 봇이 방금까지 일했나" 에 답하지 못한다 — 5분 전 퇴근과 두 달 전 퇴근이 같은
    칩으로 그려지던 원인이 이 결손이었다.

    `kind LIKE 'fbot_%'` 인 이유는 `_fbot_today_counts` 와 같다 — 원장의 store 가
    `'fbot'` 과 `''` 로 갈려 있어 store 필터는 세션 완료분을 통째로 놓친다.
    실패는 빈 dict (fail-soft) — 여기서 예외를 올리면 봇 카드 전체가 날아간다.
    """
    try:
        rows = con.execute(
            "SELECT owner, MAX(created_at) FROM job WHERE kind LIKE 'fbot_%'"
            " AND owner IS NOT NULL AND owner<>'' GROUP BY owner").fetchall()
    except sqlite3.Error as e:
        log(f"_fbot_last_seen skipped: {e}", "WARNING")
        return {}
    return {r[0]: int(r[1]) for r in rows if r[1]}


def _fbot_block_reason(pl: dict) -> str:
    """배분 payload 에서 막힘 사유 원문 — 사유 dict 는 `payload[blocked_by]` 에 산다(Issue620)."""
    d = pl.get(pl.get("blocked_by") or "")
    return str(d.get("reason") or "") if isinstance(d, dict) else ""


# Issue620 — 막힘 종류 문구. 판정은 원장(prj3 sweep·reap·spawn)이 이미 했다 — 여기는 이름만 붙인다
_FBOT_BLOCK_LABEL = {
    "unconfirmed": "완료 미확인",      # prj3#Issue929·968 — 워커 퇴근, 산출 증적 없음. 매니저가 close·cancel·defer 로 확정
    "question": "질문 답 대기",        # Issue561
    "worker_died": "워커 강제 퇴근",   # lease 만료 reap
    "spawn_refused": "스폰 거부",
}


def _fbot_block_note(e: dict) -> str:
    """blocked 배분의 사유 문구 단일 지점(Issue620) — 보드 jobs·작업 상세·그래프 툴팁이 같은 문구를 읽는다.

    blocked 가 아니면 빈 문자열. 종류를 모르는 blocked 는 원문 키를 그대로 보인다(침묵하지 않는다)."""
    if (e.get("status") or "") != "blocked":
        return ""
    by = e.get("blocked_by") or ""
    lab = _FBOT_BLOCK_LABEL.get(by) or by or "막힘"
    why = e.get("block_reason") or ""
    return f"{lab}: {why}" if why else lab


def _fbot_dispatch_edges(con) -> list:
    """배분 원장(`job.kind='fbot_dispatch'`) → (owner, worker, issue, status, ts) 엣지.

    payload 는 JSON 문자열이고 `worker_bot_id` 가 대상이다. 파싱 실패·대상 부재 건은
    **엣지를 만들지 않는다** — 출발지만 있는 반쪽 화살표는 조직도에서 거짓말이 된다.
    """
    try:
        rows = con.execute(
            "SELECT id, owner, payload, status, created_at, attempts FROM job"
            " WHERE kind='fbot_dispatch' ORDER BY created_at").fetchall()
    except sqlite3.Error as e:
        log(f"_fbot_dispatch_edges skipped: {e}", "WARNING")
        return []
    out = []
    for jid, owner, payload, status, ts, attempts in rows:
        if not owner:
            continue
        try:
            pl = json.loads(payload or "{}")
        except (ValueError, TypeError):
            continue
        worker = (pl or {}).get("worker_bot_id") or ""
        if not worker:
            continue
        # prj3#Issue610 — 개편 전 원장은 구 bot_id 를 갖는다(payload 보존 정책). 그대로 두면
        #   `fbot-taskmgr-obsidian` 이 **고아 노드**로 새로 생겨 조직도에 유령이 뜬다.
        #   저장은 원본, **조회는 현재 이름**으로 정규화해 기존 봇 노드에 합류시킨다.
        owner = _fbot_alias(owner); worker = _fbot_alias(worker)
        out.append({"src": owner, "dst": worker,
                    "issue": (pl or {}).get("issue") or "",
                    "role": _fbot_role_alias((pl or {}).get("role") or ""),
                    "status": status or "", "ts": int(ts or 0),
                    # prj1#Issue630 — tick 무인 재기상 시도 횟수(prj3#Issue1085 `watch --wake` 가 +1). 자동 경로 안/밖 판정 재료
                    "attempts": int(attempts or 0),
                    # prj3#Issue573 — 스폰 집행자 잠금(Issue555)의 흔적. 방금 스폰된 배분을 "대상 퇴근" 으로 오판하지 않기 위해
                    "spawned_at": int((pl or {}).get("spawned_at") or 0),
                    "spawned_by": (pl or {}).get("spawned_by") or "",
                    # 잠금 해제(퇴근) 시 spawned_at 은 claim_history 로 옮겨진다 — 마지막 해제 시각. 있으면 몸체는 이미 떴다 갔다
                    "released_at": max([int(h.get("released_at") or 0) for h in ((pl or {}).get("claim_history") or []) if isinstance(h, dict)] or [0]),
                    # prj3#Issue992 — 재개(sweep promote_deferred) 뒤 몸체 기동 대기 표지·재개 시각. 몸체는 다음 tick 이 세운다
                    "spawn_pending": bool((pl or {}).get("spawn_pending")),
                    "resumed_at": max([int(h.get("resumed_at") or 0) for h in ((pl or {}).get("defer_history") or []) if isinstance(h, dict)] or [0]),
                    # Issue620 — 원장이 정한 막힘 종류·사유(prj3#Issue968: `blocked_by='unconfirmed'` + `payload.unconfirmed.reason`).
                    #   사유 dict 는 `payload[blocked_by]` 에 산다(worker_died·spawn_refused 도 같은 꼴). 문구는 `_fbot_block_note`
                    "blocked_by": str((pl or {}).get("blocked_by") or ""),
                    "block_reason": _fbot_block_reason(pl or {}),
                    # prj3#Issue502 ⓑ: 원클릭 종결이 taskmgr cancel --job-id 로 가리킬 대상.
                    "job_id": str(jid or ""),
                    # Issue545 — prj3#Issue739 배분 계보. `lineage` = 계보 필드를 가진 기록인가(옛 기록은 False —
                    #   그때만 시간순 추정으로 부모를 잇는다). 값이 null 이면 원장이 «루트» 라고 말한 것이다
                    "lineage": "parent_dispatch_id" in (pl or {}),
                    "parent_dispatch_id": (pl or {}).get("parent_dispatch_id") or None,
                    "root_dispatch_id": (pl or {}).get("root_dispatch_id") or None,
                    "task_ref": (pl or {}).get("task_ref") or "",
                    "cwd": (pl or {}).get("cwd") or ""})      # Issue545 M4-2 — 이슈맵 링크(`/issue-map?cwd=`) 재료
    return out


def _fbot_edge_parents(edges: list) -> dict:
    """배분 부모 판정 단일 지점(Issue545) → {job_id: (부모 job_id|None, "ledger"|"inferred")}.

    계보 필드가 있는 기록(prj3#Issue739 이후)은 **원장이 정한다** — 값이 없으면 루트다. 옛 기록만 종전 추정
    («이 배분의 배분자를 대상으로 가진, 이보다 앞선 배분 중 가장 최근»)을 쓴다. 추정은 같은 봇이 두 지시를
    병행하면 뒤 지시의 하위를 앞 지시에 붙인다(plan 결정 2). 보이는 집합 밖의 부모는 None(이 화면의 루트)."""
    seq = sorted(edges, key=lambda e: int(e.get("ts") or 0))
    ids = {e.get("job_id") for e in seq if e.get("job_id")}
    out = {}
    for e in seq:
        j = e.get("job_id")
        if not j:
            continue
        if e.get("lineage"):
            p = e.get("parent_dispatch_id")
            out[j] = (p if p in ids else None, "ledger")
            continue
        parent = None
        for q in reversed(seq):
            if q is e:
                continue
            if q.get("dst") == e.get("src") and int(q.get("ts") or 0) <= int(e.get("ts") or 0):
                parent = q.get("job_id") or None
                break
        out[j] = (parent, "inferred")
    return out


def _fbot_cascade(edges: list) -> dict:
    """Issue545 M3 — 루트별 지시 트리(순수 함수). edges = 부모가 정해진 보드 배분(`parent`).
    → {"roots": [...], "nodes": {job: {parent, root, level, descendants, cut, via}}}.
    회수·취소된 가지도 트리에서 빼지 않는다 — 그 밑에서 이미 돈 하위가 끊겨 보이면 흐름이 거짓말이 된다(M3-3)."""
    by = {e["job_id"]: e for e in edges if e.get("job_id")}
    kids = {}
    for j, e in by.items():
        if e.get("parent") in by:
            kids.setdefault(e["parent"], []).append(j)
    nodes, roots = {}, []
    for r in sorted((j for j, e in by.items() if e.get("parent") not in by), key=lambda j: int(by[j].get("ts") or 0)):
        stack, seen, order = [(r, 0)], set(), []
        while stack:                                   # 반복 순회 — 원장이 순환을 담아도 멈춘다
            j, lv = stack.pop()
            if j in seen:
                continue
            seen.add(j); order.append((j, lv))
            stack += [(k, lv + 1) for k in sorted(kids.get(j, []), key=lambda k: -int(by[k].get("ts") or 0))]
        desc = {}
        for j, lv in reversed(order):
            desc[j] = sum(1 + desc.get(k, 0) for k in kids.get(j, []) if k in seen)
        for j, lv in order:
            e = by[j]
            nodes[j] = {"parent": e.get("parent") if j != r else None, "root": r, "level": lv,
                        "descendants": desc.get(j, 0), "cut": e.get("status") in ("reaped", "cancelled"),
                        "via": e.get("parent_via") or ""}
        sub = [by[j] for j, _ in order]
        roots.append({"job": r, "src": by[r]["src"], "dst": by[r]["dst"], "issue": by[r].get("issue") or "",
                      "status": by[r].get("status") or "", "ts": int(by[r].get("ts") or 0),
                      "descendants": desc.get(r, 0), "depth": max(lv for _, lv in order),
                      "open": sum(1 for x in sub if x.get("status") == "open"),
                      "problem": any(x.get("problem") for x in sub),
                      "last_ts": max(int(x.get("ts") or 0) for x in sub)})
    roots.sort(key=lambda x: -x["last_ts"])
    return {"roots": roots, "nodes": nodes}


def _fbot_missing_db(db: str) -> dict:
    """레지스트리 파일이 없을 때의 분기 (Issue404 ⓒ).

    ⚠️ **"미설치" 와 "설치됐는데 못 찾는다" 는 화면에서 갈라져야 한다.** 전자는 섹션을
    조용히 감추는 것이 옳지만, 후자까지 같이 감추면 조용한 실패가 된다 — 실제로
    launchd 로 뜬 hub 가 `AOA_MEMORY_DIR` 없이 기본 경로를 보다가 핀봇 섹션을 통째로
    잃었고, `bots_error` 도 로그도 남지 않아 "봇이 한 명도 없다" 와 구분되지 않았다.
    Issue400 이 없애려던 상황을 환경 변수 하나가 되살린 셈이다.

    판정은 **설치 흔적**으로 한다 — `FBOT_ROOT/data/fbot/` 이 있으면 이 머신에 fbot 이
    깔려 있다는 뜻이고, 그런데 DB 가 없으면 경로를 잘못 보고 있는 것이다. 개인 경로
    폴백으로 "찾아주는" 짓은 하지 않는다(prj3#Issue450 이 없앤 것을 되살리게 된다) —
    여기서 하는 일은 **어긋났다는 사실을 드러내는 것**뿐이다.
    """
    empty = {"bots": [], "bots_active": 0, "bots_total": 0}
    if not os.path.isdir(os.path.join(FBOT_ROOT, "data", "fbot")):
        return empty          # 진짜 미설치 — 섹션 자체를 띄우지 않는다(범용 배포 요건)
    env_set = bool(os.environ.get("AOA_MEMORY_DIR"))
    hint = "" if env_set else " (AOA_MEMORY_DIR 미설정 — 이 프로세스는 기본 경로만 봅니다)"
    log(f"_collect_bots: fbot 설치 흔적은 있으나 registry.db 부재 — {db}"
        f" (AOA_MEMORY_DIR={'set' if env_set else 'unset'})", "WARNING")
    empty["bots_error"] = f"레지스트리를 찾지 못함: {db}{hint}"
    return empty


def _collect_bots() -> dict:
    """registry.db `bot` 테이블 → 홈 봇 카드 payload.

    반환: {"bots": [활성 봇 …], "bots_active": n, "bots_total": m, "bots_today": {…}}
    활성 0 이어도 bots 만 빈 리스트일 뿐 섹션은 남는다 — 클라이언트가 `bots_total`·
    `bots_today` 로 **유휴 요약 1줄**을 그린다(Issue400). 섹션을 통째로 숨기는 것은
    `bots_total == 0`(fbot 미설치) 한 경우뿐이다. "전원 퇴근" 을 감추면 기능 사망과
    봇 유휴가 화면상 구분되지 않아 사용자가 다시 세션에 되묻게 된다.
    """
    db = os.path.join(FBOT_AOA_DIR, "registry.db")
    if not os.path.exists(db):
        return _fbot_missing_db(db)
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.0)
        try:
            con.row_factory = sqlite3.Row
            # Issue445: 결속 컬럼(session_id·tmux_target)은 **있을 때만** 싣는다 —
            #   구 스키마에서 SELECT 가 통째로 죽지 않게 하는 것이 목적이다.
            bind = _fbot_bind_cols(con)
            # prj3#Issue538: 조직 결속 컬럼도 실재할 때만 (같은 fail-soft — 구 스키마에서
            #   컬럼이 없다고 조직도가 통째로 죽으면 안 된다)
            _has_seat_id = "seat_id" in {r[1] for r in con.execute("PRAGMA table_info(bot)")}
            rows = con.execute(
                "SELECT bot_id, title, role, state, career, icon, color, prj,"
                " current_task, parent_bot_id, lease_expires"
                + ("".join(", " + c for c in bind)) + " FROM bot").fetchall()
            # 같은 커넥션으로 원장까지 읽는다 — 봇 상태와 오늘 실적이 서로 다른 스냅샷을
            #   보면 "전원 퇴근인데 지금 작업중" 같은 자기모순 요약이 나온다 (Issue400)
            today = _fbot_today_counts(con)
            # Issue405: 봇 상태와 **같은 스냅샷**에서 읽는다 — 커넥션을 새로 열면
            #   "퇴근인데 마지막 실행이 미래" 같은 자기모순이 원리적으로 가능해진다.
            last_seen = _fbot_last_seen(con)
        finally:
            con.close()
    except sqlite3.Error as e:
        msg = str(e)
        if "no such table" in msg:
            # 스키마가 아직 없는 환경(마이그레이션 전)은 "봇이 없다" 와 같다 — 섹션 미표시.
            return {"bots": [], "bots_active": 0, "bots_total": 0}
        # 그 외(WAL -shm 생성 불가·락·손상)는 "봇 0" 과 구분되어야 한다. 조용한 0 은
        #   봇이 놀고 있는 것처럼 보여 이 섹션의 목적을 정면으로 배반한다.
        return {"bots": [], "bots_active": 0, "bots_total": 0, "bots_error": msg}
    # Issue552: 퇴역(휴직·해고)은 홈 명부·총계에서 뺀다 — 조직도와 같은 판정. 지시자 호칭 맵은
    #   아래에서 **원장 전원**(all_rows)으로 만든다: 부모가 해고돼도 "누가 시켰나" 는 이름으로 남아야 한다.
    all_rows = rows
    rows = [r for r in rows if not _fbot_retired(r["career"])]
    now = int(time.time())
    # Issue445: 지시자(부모)를 **호칭**으로 보이려면 전체 rows 가 필요하다 — 활성 봇만으로
    #   맵을 만들면 부모가 퇴근한 순간 카드가 다시 `fbot-lead` 같은 ID 원문으로 되돌아간다.
    title_of = {r["bot_id"]: (r["title"] or r["bot_id"]) for r in all_rows}
    idle_grace = _fbot_idle_ttl_secs()
    out = []
    for r in rows:
        state = r["state"] or ""
        if state not in FBOT_ACTIVE_STATES:
            continue
        lease = r["lease_expires"]
        expired = bool(lease and now > int(lease))
        idle = bool(expired and state == "waiting_input" and now < int(lease) + idle_grace)
        # prj3#Issue611: 부모 id 도 **표시 계층에서 해소**한다 — 루트 판정(_fbot_root_map)만
        #   고치면 그룹은 붙는데 카드의 "↳ 누가 시켰나" 칩만 옛 id 로 남아 서로 다른 이름이
        #   같은 화면에 공존한다. 원장 값은 그대로다(저장은 원본).
        parent = _fbot_alias(r["parent_bot_id"] or "")
        out.append({
            "bot_id": r["bot_id"],
            "title": r["title"] or r["bot_id"],
            "role": r["role"] or "",
            "state": state,
            "state_label": FBOT_STATE_LABEL.get(state, state),
            "state_emoji": FBOT_STATE_EMOJI.get(state, "⚪"),
            "career": r["career"] or "",
            "color": r["color"] or "",
            # 개체 아이콘이 없으면 **종류(role) 아이콘**으로 폴백한다. 계약의 기본 단위가
            #   "종류별 동형 도형" 이므로 개체 파일 부재가 무아이콘을 뜻하지는 않는다.
            "icon_uri": (_fbot_icon_data_uri(r["icon"] or "")
                         or _fbot_icon_data_uri(f"data/fbot/icons/{r['role']}.svg"
                                                if r["role"] else "")),
            "prj": r["prj"],
            "current_task": _fbot_task_line(r["current_task"]),   # Issue616_5 — 규약 꼬리 제거
            "parent_bot_id": parent,
            # Issue445: 카드 **표면**이 쓸 지시자 호칭. 부모가 레지스트리에서 사라졌으면
            #   빈 값 — 없는 이름을 지어내지 않고 소비처가 ID 로 폴백한다.
            "parent_title": title_of.get(parent, ""),
            # Issue445: 봇 ↔ Claude 세션 연결. 사용자가 세션 UUID 를 들고 와 "이게 어느
            #   봇이냐" 를 되물어야 했던 것(2026-08-31)이 이 두 값이 화면에 없었기 때문이다.
            #   ⚠️ NULL 은 "미등록" 이 아니라 **pane/세션 기반 판정 불가**다(Agent 형태 봇은
            #   pane 이 원래 없다 — fbot-arch §결속 컬럼). 소비처가 둘을 뭉개면 안 된다.
            "session_id": _rowval(r, "session_id") or "",
            "tmux_target": _rowval(r, "tmux_target") or "",
            # lease 만료분은 크래시 의심 — 강제 퇴근(reap) 전까지 카드에서 경고로 보인다.
            #   Issue531: 단 수신대기는 idle 유예 안이면 유휴다(reap 과 같은 규칙).
            "lease_stale": expired and not idle,
            "lease_idle": idle,
            # Issue401: 원본 epoch 도 함께 — 펼침 상세가 잔여/경과 분을 직접 계산한다.
            #   이미 조회한 값이라 쿼리 추가는 없다(그동안 lease_stale 계산에만 쓰고 버렸다).
            "lease_expires": int(lease) if lease else None,
        })
    # 활동 상태 우선(작업중 → 출근중 → 대기), 그 다음 호칭.
    order = {s: i for i, s in enumerate(("working", "checkin", "waiting_input", "waiting_child"))}
    out.sort(key=lambda b: (order.get(b["state"], 9), b["title"]))
    return {"bots": out, "bots_active": len(out), "bots_total": len(rows),
            "bots_today": today, "bots_roster": _fbot_roster(rows, last_seen),
            # prj3#Issue461 — 봇은 **머신에 귀속**된다(2026-08-29 사용자 판정: fg1·jm4 는
            #   다른 하드웨어고 일도 다르며 봇을 공유하지 않는다). 이 섹션이 보여주는 것은
            #   전조직이 아니라 **이 머신**뿐인데 화면에는 그 한정이 없어 전조직으로 읽혔다.
            #   원격 봇이 일하는 중에도 여기 0 이 뜨는 것은 버그가 아니라 범위다 — 그걸 적는다.
            #   Issue606: os.uname 은 Windows Python 에 없다 — /boards 가 매번 죽어 홈이 Loading 에 멈췄다
            "bots_scope": (platform.node() or socket.gethostname()).split(".")[0]}


def _fbot_roster(rows, last_seen=None) -> list:
    """Issue402 ⓑ: 홈 섹션 그룹핑용 **전원 명부**(퇴근 포함).

    활성만 보내면 "어느 핀봇 밑에 누가 있나" 가 활성 봇만의 파편이 되어 조직이 안 보인다.
    Issue400 이 "전원 퇴근을 숨기지 않는다" 를 세운 것과 같은 이유를 그룹 단위로 승계한다.

    ⚠️ 아이콘은 **루트 봇만** 싣는다 — 소비처가 그룹 헤더 하나뿐이고, 활성 봇 카드는
    `bots` 가 이미 자기 아이콘을 들고 있다. 전원분 base64 를 매 폴링마다 실으면
    payload 만 몇 배가 되고 얻는 것이 없다.
    """
    root_of = _fbot_root_map({r["bot_id"]: (r["parent_bot_id"] or "") for r in rows})
    title_of = {r["bot_id"]: (r["title"] or r["bot_id"]) for r in rows}
    roster = []
    for r in rows:
        bid = r["bot_id"]
        st = r["state"] or ""
        is_root = root_of.get(bid) == bid
        roster.append({
            "bot_id": bid,
            "title": title_of[bid],
            "role": r["role"] or "",
            "state": st,
            "state_label": FBOT_STATE_LABEL.get(st, st),
            "state_emoji": FBOT_STATE_EMOJI.get(st, "⚪"),
            "color": r["color"] or "",
            "root": root_of.get(bid, bid),
            "is_root": is_root,
            # Issue547: 홈 카드 그룹 축 = **prj 조직**(본사는 hq). `root` 는 조직도의 관계 축
            #   ("누가 누구를 부렸나")이라 그대로 두고 홈만 이 키로 묶는다 — 원장 parent 는
            #   55/60 이 `fbot-lead`(본사 자리)라 루트 축으로는 한 덩어리가 된다(2026-09-27 실측).
            "prj": r["prj"],
            "group": "hq" if r["prj"] is None else f"prj{r['prj']}",
            "active": st in FBOT_ACTIVE_STATES,
            "_icon": r["icon"] or "",
        })
    # Issue547: 그룹 머리 — 본사는 chief, prj 는 그 prj 의 팀장(lead). 팀장이 둘이면(Issue692 이전
    #   이슈명 채용 잔재) `… 팀장핀봇` 호칭이 우선, 그다음 활성·호칭순. 해당 role 이 없으면 첫 구성원.
    head_role = lambda g: "chief" if g == "hq" else "lead"
    heads = {}
    for m in sorted(roster, key=lambda m: (m["role"] != head_role(m["group"]),
                                           not m["title"].endswith("팀장핀봇"),
                                           not m["active"], m["title"])):
        heads.setdefault(m["group"], m["bot_id"])
    for m in roster:
        m["group_head"] = heads.get(m["group"]) == m["bot_id"]
        icon = m.pop("_icon")
        # 아이콘은 그룹 헤더(루트·그룹 머리)에만 싣는다 — 전원분 base64 는 payload 만 키운다
        m["icon_uri"] = ((_fbot_icon_data_uri(icon)
                          or _fbot_icon_data_uri(f"data/fbot/icons/{m['role']}.svg"
                                                 if m["role"] else ""))
                         if (m["is_root"] or m["group_head"]) else "")
    # Issue405: **퇴근 봇에만** 마지막 실행 시각을 싣는다. 활성 봇은 카드가 이미 상태와
    #   현재 작업을 들고 있어 소비처가 없고, 전원분을 매 폴링 실으면 payload 만 는다
    #   (아이콘을 루트 봇에만 싣는 것과 같은 판정).
    for m in roster:
        if not m["active"]:
            ts = (last_seen or {}).get(m["bot_id"])
            if ts:
                m["last_seen"] = int(ts)
    # 그룹 정렬 — 활성이 있는 조직이 위로, 그 다음 루트 호칭순. 그룹 안에서는 루트가
    #   먼저 오고(그룹 헤더가 쓴다) 나머지는 활동 상태 → 호칭순.
    # Issue547: 정렬도 group 축 — 활성이 있는 조직이 위로, 그다음 본사 → prj 자연 정렬
    #   (`_org_scope_key` = hub 활성 세션·조직도와 같은 순서). 그룹 안에서는 머리가 먼저.
    active_by_group = {}
    for m in roster:
        active_by_group[m["group"]] = active_by_group.get(m["group"], 0) + (1 if m["active"] else 0)
    order = {s: i for i, s in enumerate(FBOT_ACTIVE_STATES)}
    roster.sort(key=lambda m: (-active_by_group.get(m["group"], 0),
                               _org_scope_key(None if m["prj"] is None else str(m["prj"])),
                               not m["group_head"],
                               order.get(m["state"], 9), m["title"]))
    return roster


def _org_scope_key(prj):
    """조직(스코프) 정렬키 — 본사(None) 최상단, 그 뒤 prj 번호 **자연 정렬**.

    🔴 hub 활성 세션의 `project` 정렬과 **같은 `_pid_sort_key`** 를 쓴다(사용자 지시
    2026-09-06). 조직 원천인 prj3 `_org_files()` 는 `sorted(os.listdir())` 파일명 정렬로
    주므로 그대로 그리면 prj1·10·13·15·16·2·20 순이 되어, 같은 프로젝트 집합을 hub 와
    조직도가 서로 다른 순서로 말한다 — 그러면 사용자가 두 화면을 볼 때마다 눈으로
    재정렬해야 한다. 정렬은 **렌더 측 hub 가 소유**한다(원천 수정 아님 — prj3 소관).
    """
    return (0, (0, "", 0)) if prj is None else (1, _pid_sort_key(prj))


def _org_all_scopes(mod, **kw) -> list:
    """칩용 — 선언된 **살아 있는** 조직 전체 `[(prj, title)]`. 한 prj 를 골라도 다른
    prj 로 넘어갈 수 있어야 한다(고르면 갇히는 필터는 필터가 아니다)."""
    out = []
    for p in mod._org_files():
        g = mod.resolve(p, **kw)                 # prj1#Issue553 — con 관통(prj3#Issue732)
        if g.get("ok") and not g.get("archived") and g.get("alive", True):
            out.append((p, g.get("title") or f"prj{p}"))
    return out


def _org_dept_boxes(seats, board_href=None) -> str:
    """자리 목록 → 부서 박스 HTML. 공석은 점선으로 남는다(prj3#Issue538).

    prj3#Issue598 — `board_href(addr)` 를 주면 각 자리를 **보드 딥링크**로 감싼다.
    조직도는 "무엇이 있나" 를 보여주고, 그 다음 질문("이 자리는 지금 뭘 하나")은 보드가 답한다 —
    둘을 잇지 않으면 사용자가 주소창을 직접 고쳐야 한다(사용자 지시 2026-09-09).
    """
    by = {}
    for st in seats:
        by.setdefault((st.get("dept") or "-",
                       st.get("dept_label") or st.get("dept") or "-"), []).append(st)
    out = []
    for (did, dlabel), ss in by.items():
        cards = []
        for st in sorted(ss, key=lambda x: x.get("id") or ""):
            vac = st.get("vacant")
            _inner = ('<div class="fm-seat-role">%s</div>'
                      '<div class="fm-seat-who">%s</div><div class="fm-seat-st">%s</div>'
                      '<div class="fm-seat-src">%s</div>'
                      % (html.escape(st.get("role") or "-"),
                         html.escape("Vacant" if vac else (st.get("occupant") or "-")),
                         html.escape(st.get("state_label") or ""),
                         html.escape(st.get("source") or "")))
            _addr = st.get("addr") or ""
            if board_href and _addr:
                cards.append('<a class="fm-seat%s" href="%s" title="보드에서 이 자리 보기">%s</a>'
                             % (" vacant" if vac else "",
                                html.escape(board_href(_addr)), _inner))
                continue
            cards.append('<div class="fm-seat%s">%s</div>'
                         % (" vacant" if vac else "", _inner))
        out.append('<div class="fm-dept"><h3>%s <span>%d석</span></h3>'
                   '<div class="fm-seats">%s</div></div>'
                   % (html.escape(dlabel), len(ss), "".join(cards)))
    return '<div class="fm-org">' + "".join(out) + "</div>"


_ORG_FORMED_CACHE = {}          # prj → (ts, info) — prj3#Issue689
_ORG_FORMED_TTL = 60


def _org_formed_cached(mod, prj, **kw) -> dict:
    """prj3#Issue689 — 팀 **구성 중** 판정. 판정은 prj3 `fbot-org.py team_formed` 가 소유한다
    (여기 복제하지 않는다 — `_fbot_org_seats` 와 같은 원칙).

    활동 시각에 git 조회가 들어가 전 조직 1회에 ≈0.4s 라 60s 캐시한다. 해산 버튼은
    `_org_formed_invalidate` 로 즉시 비운다. 해소기가 구버전(`team_formed` 없음)이면
    **구성 중으로 간주**한다 — 판정이 없다고 팀을 숨기면 조용한 소실이 된다(Issue689 원 증상).
    """
    fn = getattr(mod, "team_formed", None)
    if fn is None:
        return {"formed": True, "reason": "판정기 없음(구버전 해소기)", "idle_days": None, "disbanded_at": None}
    now = time.time()
    hit = _ORG_FORMED_CACHE.get(prj)
    if hit and now - hit[0] < _ORG_FORMED_TTL:
        return hit[1]
    try:
        info = fn(prj, **kw)                     # prj1#Issue553 — con 관통(prj3#Issue732)
    except Exception as e:                       # 판정 실패도 숨김 사유가 아니다
        info = {"formed": True, "reason": f"판정 실패: {e}", "idle_days": None, "disbanded_at": None}
    _ORG_FORMED_CACHE[prj] = (now, info)
    return info


def _org_formed_invalidate(prj=None):
    if prj is None:
        _ORG_FORMED_CACHE.clear()
    else:
        _ORG_FORMED_CACHE.pop(prj, None)
    # prj1#Issue551 — 전체 뷰(None 키) 스냅샷에도 그 prj 의 구성 판정이 실려 있으므로 전부 비운다
    _org_seats_invalidate()


def _org_mod_path_resolve(home=None):
    """조직 해소기 경로 해석 단일 지점 (Issue695 — S2-a 미배송 의존 제거).
    라이브 prj3(`~/.claude/hooks`)가 있으면 그것(저작 머신 — 번들은 출고 시점 사본이라 뒤처질 수 있다),
    없으면 번들 `hooks/fbot-org.py`(플러그인 전용 설치). 둘 다 없으면 라이브 경로(= 미도입, `_org_mod` 가 None)."""
    home = home or os.path.expanduser("~")
    live = os.path.join(home, ".claude", "hooks", "fbot-org.py")
    here = os.path.dirname(os.path.realpath(__file__))           # <bundle>/services/hub
    cands = (live,
             os.path.join(os.path.dirname(os.path.dirname(here)), "hooks", "fbot-org.py"),
             os.path.join(REPO_ROOT, "plugins", "fpm-core", "hooks", "fbot-org.py"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return live


_ORG_MOD_PATH = _org_mod_path_resolve()
_ORG_MOD = None              # prj1#Issue551 — 요청마다 exec_module 하던 것을 mtime 이 바뀔 때만
_ORG_MOD_MTIME = None
_ORG_MOD_LOCK = threading.Lock()


def _org_mod():
    """prj3 조직 해소기 모듈. 파일 mtime 이 같으면 같은 객체를 돌려주고, 바뀌면 다시 로드한다.
    없으면 None(= fbot 조직 기능 미도입 — 오류 아님)."""
    global _ORG_MOD, _ORG_MOD_MTIME
    path = _ORG_MOD_PATH
    try:
        mt = os.stat(path).st_mtime
    except OSError:
        return None
    with _ORG_MOD_LOCK:
        if _ORG_MOD is not None and _ORG_MOD_MTIME == mt:
            return _ORG_MOD
        import importlib.util
        spec = importlib.util.spec_from_file_location("fbot_org", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _ORG_MOD, _ORG_MOD_MTIME = mod, mt
        return mod


_FBOT_PRJ_RE = re.compile(r"^\d+(?:[a-z][a-z0-9]*)?$")   # 해소기 부재 폴백 — prj3 `hooks/lib/fbot-prj.py` PRJ_TOKEN 과 같은 형식


def _fbot_prj(raw):
    """핀봇 prj id 파싱 단일 지점 (prj3#Issue1061·1062) — 숫자 → int · 접미 id(`9t`) → 소문자 str · 형식 밖 None.
    판정은 해소기(`fbot-org.py`)의 `try_prj` 를 빌린다(prj3 와 hub 가 갈라지지 않게). 해소기가 없으면 같은 형식 폴백.
    종전 `int(x) if x.isdigit()` 은 `9t` 를 «prj 없음» 으로 떨어뜨려 필터가 전체 뷰가 됐다."""
    mod = _org_mod()
    if mod is not None and hasattr(mod, "try_prj"):
        return mod.try_prj(raw)
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    s = str(raw).strip().lower()
    if s.startswith("prj"):
        s = s[3:]
    if not _FBOT_PRJ_RE.match(s):
        return None
    return int(s) if s.isdigit() else s


def _fbot_org_seats_compute(prj=None) -> dict:
    """prj3 조직 해소기(`~/.claude/hooks/fbot-org.py`)를 로드해 자리 목록을 얻는다 — **계산 본체**.
    요청은 이 함수를 직접 부르지 않고 `_fbot_org_seats`(스냅샷 캐시, prj1#Issue551)를 거친다.

    🔴 **해소 로직을 여기에 복제하지 않는다.** 3단 병합(template→중앙→repo override)·
    seat 단위 교체·`drop` 규칙이 두 벌이 되면 반드시 갈라지고, 그때 조직도와 감사기가
    서로 다른 조직을 말하게 된다. prj3 감사기(`check_org`)가 같은 방식으로 로드한다.

    해소기가 없으면(=fbot 조직 기능 미도입) 빈 목록을 돌려준다 — 오류가 아니다.
    설계 SSOT: prj3 `_doc_arch/fbot-org.md`
    """
    mod = _org_mod()
    if mod is None:
        return {"seats": [], "available": False, "reason": "해소기 부재"}
    # prj1#Issue553 — 해소기가 connection 관통(prj3#Issue732 `_ro_con`)을 지원하면 1개를 열어
    #   resolve·team_formed 전부에 넘긴다(요청당 177회 → 1회). 구버전 해소기면 종전대로 인자 없이.
    _con = mod._ro_con() if hasattr(mod, "_ro_con") else None
    _kw = {"con": _con} if _con is not None else {}
    try:
        if prj is not None:
            got = mod.resolve(prj, **_kw)
            if not got.get("ok"):
                return {"seats": [], "available": False,
                        "reason": got.get("error", "해소 실패")}
            _seats1 = [dict(st, scope_prj=prj, scope_title=got.get("title") or f"prj{prj}")
                       for st in got.get("seats") or []]
            _all = _org_all_scopes(mod, **_kw)
            return {"seats": _seats1, "available": True, "scopes": 1,
                    "title": got.get("title"), "archived_count": 0,
                    # prj3#Issue689 — 칩도 구성 중 팀만 보이도록 전 조직 판정을 싣는다(60s 캐시)
                    "scope_info": {_p: _org_formed_cached(mod, _p, **_kw) for _p, _t in _all},
                    "all_scopes": _all,
                    "stale_drops": got.get("stale_drops") or []}
        # 전체 뷰 — 본사 + **활성** 조직 전부. 아카이브된 팀은 계수만 하고 그리지
        #   않는다: 휴면 조직까지 펼치면 조직도가 공석 배경이 되어 결원 신호가 죽는다.
        seats, stale, scopes, arch = [], [], 0, 0
        scope_info = {}
        for _p in [None] + list(mod._org_files()):
            g = mod.resolve(_p, **_kw)
            if not g.get("ok"):
                continue
            # 🔴 팀의 생사는 **팀장핀봇의 career** 가 답한다(prj3#Issue538). `state` 를 보지
            #   않는다 — checkout 은 cold 이고, 퇴근을 죽음으로 읽으면 매일 밤 전 조직이
            #   사라진다. PM 이 없거나 휴직·해고면 그것은 팀이 아니라 정원표다.
            if g.get("archived") or not g.get("alive", True):
                arch += 1
                continue
            for st in g.get("seats") or []:
                seats.append(dict(st, scope_prj=_p, scope_title=g.get("title") or "본사"))
            stale += g.get("stale_drops") or []
            scopes += 1
            scope_info[_p] = _org_formed_cached(mod, _p, **_kw)
        return {"seats": seats, "available": True, "scopes": scopes,
                "archived_count": arch, "title": None, "scope_info": scope_info,
                "all_scopes": _org_all_scopes(mod, **_kw), "stale_drops": stale}
    except Exception as e:                       # PyYAML 부재 등 — 조용히 죽지 않는다
        log(f"_fbot_org_seats({prj}) failed: {e}", "WARNING")
        return {"seats": [], "available": False, "reason": str(e)}
    finally:
        if _con is not None:
            try:
                _con.close()
            except Exception:
                pass


# prj1#Issue551 — `_fbot_org_seats` 스냅샷 캐시.
#   계산 1회 = prj 마다 resolve(yaml+stat+sqlite) + team_formed(sqlite×4 + git subprocess) → 요청당
#   sqlite connect 177 · git 22 (실측). 평시 0.4s 지만 파일시스템 메타데이터가 정체되면 그대로
#   ×100 이 되어 2026-09-27 20:42 `/fbot-map` 이 30~80s 걸렸다(무한 로딩으로 보임). 기존
#   `_ORG_FORMED_CACHE`(60s TTL) 는 콜드 계산이 60s 를 넘으면 앞 항목이 먼저 만료되고 동시 요청을
#   병합하지 않아 정체에서 무력했다. 그래서 결과 전체를 스냅샷으로 두고:
#     · single-flight — 같은 키의 동시 요청은 한 계산을 기다려 공유한다(stampede 차단)
#     · stale-while-revalidate — 만료 항목은 즉시 돌려주고 배경 스레드 1개가 갱신한다
#     · 서명 — 조직 yml 의 (이름, mtime) 이 바뀌면 만료로 본다(편집이 60s 안에 보이게)
#   해산 버튼은 `_org_formed_invalidate` 를 거쳐 여기도 비운다. 진단: prj1 debug_TECH 2026-09-27.
_ORG_SEATS_CACHE = {}            # prj → (ts, value, sig)
_ORG_SEATS_TTL = 60
_ORG_SEATS_LOCK = threading.Lock()
_ORG_SEATS_INFLIGHT = {}         # prj → threading.Event  (동기 계산 리더가 잡는다)
_ORG_SEATS_REFRESHING = set()    # 배경 갱신 중인 키


def _org_seats_sig() -> str:
    """조직 선언 변경 감지 서명 — ORG_DIR 의 *.yml (이름:mtime). listdir 1 + stat ~25 로 싸다."""
    try:
        mod = _org_mod()
        d = getattr(mod, "ORG_DIR", None) if mod else None
        if not d or not os.path.isdir(d):
            return ""
        return "|".join(f"{f}:{int(os.stat(os.path.join(d, f)).st_mtime)}"
                        for f in sorted(os.listdir(d)) if f.endswith(".yml"))
    except OSError:
        return ""


def _org_seats_invalidate(prj=None):
    with _ORG_SEATS_LOCK:
        if prj is None:
            _ORG_SEATS_CACHE.clear()
        else:
            _ORG_SEATS_CACHE.pop(prj, None)


def _org_seats_refresh(prj, sig):
    """배경 갱신 — 실패하면 이전 스냅샷을 그대로 둔다(정체 중 빈 조직도로 갈아끼우지 않는다)."""
    try:
        val = _fbot_org_seats_compute(prj)
    except Exception as e:
        log(f"_org_seats_refresh({prj}) failed: {e}", "WARNING")
        with _ORG_SEATS_LOCK:
            _ORG_SEATS_REFRESHING.discard(prj)
        return
    with _ORG_SEATS_LOCK:
        _ORG_SEATS_CACHE[prj] = (time.time(), val, sig)
        _ORG_SEATS_REFRESHING.discard(prj)


def _fbot_org_seats(prj=None) -> dict:
    """자리 목록 — 스냅샷 캐시 경유(prj1#Issue551). 계산 본체는 `_fbot_org_seats_compute`."""
    sig = _org_seats_sig()
    now = time.time()
    with _ORG_SEATS_LOCK:
        hit = _ORG_SEATS_CACHE.get(prj)
        if hit:
            ts, val, hsig = hit
            if now - ts < _ORG_SEATS_TTL and hsig == sig:
                return val
            if prj not in _ORG_SEATS_REFRESHING:          # stale → 즉시 반환 + 배경 갱신 1개
                _ORG_SEATS_REFRESHING.add(prj)
                threading.Thread(target=_org_seats_refresh, args=(prj, sig),
                                 name=f"org-seats-refresh-{prj}", daemon=True).start()
            return val
        ev = _ORG_SEATS_INFLIGHT.get(prj)
        leader = ev is None
        if leader:
            ev = threading.Event()
            _ORG_SEATS_INFLIGHT[prj] = ev
    if not leader:                                        # 리더의 계산을 기다려 공유
        ev.wait()
        with _ORG_SEATS_LOCK:
            hit = _ORG_SEATS_CACHE.get(prj)
        if hit:
            return hit[1]
        return {"seats": [], "available": False, "reason": "조직 계산 실패(리더)"}
    try:
        val = _fbot_org_seats_compute(prj)
    except Exception as e:                                # compute 는 자체 fail-soft — 방어선
        log(f"_fbot_org_seats({prj}) compute failed: {e}", "WARNING")
        val = {"seats": [], "available": False, "reason": str(e)}
    with _ORG_SEATS_LOCK:
        _ORG_SEATS_CACHE[prj] = (time.time(), val, sig)
        _ORG_SEATS_INFLIGHT.pop(prj, None)
    ev.set()
    return val


FBOT_CORE_ROLES = ("chief", "scout", "hr", "lead")   # prj3 `hooks/fbot-state.py` CORE_ROLES 전사


def _fbot_is_core_bot(role: str, prj, seat_id: str, parent_bot_id: str) -> bool:
    """상비봇(조직 골격) 판정 — Issue491.

    ⚠️ **판정 정본은 prj3 `hooks/fbot-state.py` `is_core_bot()`** 이다. 여기 있는 것은 그
    규칙을 **옮긴 것**이지 새로 쓴 것이 아니다 — 조건을 바꿔야 하면 prj3 를 먼저 고치고
    이쪽을 맞춘다(판정 단일 지점 유지).

    * `lead`(팀장핀봇)만 예외: **자리에 앉아 있고** ⓐ prj 소속이거나 ⓑ 채용된 적 없으면 상비다.
      PM 은 채용으로 생기므로 `parent_bot_id` 가 있는 것이 정상이라 parent 조건만 쓰면 상비 밖으로
      떨어지고, prj 조건만 쓰면 **본사 전역 `fbot-lead`(hq/hq-lead-1)** 가 떨어진다 — 그 봇은
      `fbot-lead.py` 의 기본 배분자라 해고되면 배분 기본값이 사라진다(prj3#Issue614 실측).
    * 나머지 상비 role 은 *"상비 role + parent 없음"*. role 만 보면 `fbot-chief-issue331`
      같은 **이슈 워커**까지 보호되어 정작 정리 대상이 상비 행세를 한다.

    🔴 `parent_bot_id` 는 **원장 원본**을 넘겨야 한다. 노드의 `parent` 필드는 선언 보고선
    (`seat.reports_to`) 폴백이 섞여 있어(prj3#Issue550) 상비봇도 부모가 채워져 보인다.
    """
    role = role or ""
    if role == "lead":
        if not seat_id:
            return False                      # 자리 없는 lead = 이슈 워커. 사칭 경로를 닫는다
        return prj is not None or not parent_bot_id
    return role in FBOT_CORE_ROLES and not parent_bot_id


def _fbot_is_nonexec(role: str) -> bool:
    """관리직(총괄·팀장) 판정 — Issue572, prj3#Issue757 «사람의 지시를 받는 것은 총괄과 팀장뿐».

    ⚠️ **판정 정본은 prj3 `hooks/fbot-org.py` `is_nonexec()`**(카탈로그 `nonexec=true`)다. 여기서 새로 판정하지
    않는다 — 모듈이 없을 때(fbot 조직 미도입 머신)만 표준 두 역할로 폴백한다. `manager` 속성은 인사핀봇까지 포함하는
    명령 수신 판정이라 이 용도가 아니다(prj3 `fbot-inbox.py send` 는 사람 → 인사핀봇을 거부한다)."""
    try:
        mod = _org_mod()
        if mod is not None and hasattr(mod, "is_nonexec"):
            return bool(mod.is_nonexec(role or ""))
    except Exception as e:                      # 해소기 적재 실패 — fail-soft
        log(f"_fbot_is_nonexec fallback: {e}", "WARNING")
    return (role or "") in ("chief", "lead")


def _fbot_core_bot_ids() -> set:
    """상비봇 `bot_id` 집합 — 서버측 방어(`/fbot-mq-confirm`)용. 원장 직독, 실패는 빈 집합.

    ⚠️ 빈 집합은 *"상비봇이 없다"* 와 *"판정 불가"* 를 구분하지 못한다. 호출측은 이 값만으로
    허용을 결정하지 말고 판정 가능 여부(`ok`)를 따로 받는다 — `_fbot_core_guard()` 참조.
    """
    return _fbot_core_guard()[1]


def _fbot_core_guard():
    """`(판정가능, 상비 bot_id 집합)`. 원장을 못 읽으면 `(False, set())` — fail-open 금지용."""
    db = os.path.join(FBOT_AOA_DIR, "registry.db")
    if not os.path.exists(db):
        return False, set()
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.0)
        try:
            cols = {r[1] for r in con.execute("PRAGMA table_info(bot)")}
            sel = ("SELECT bot_id, role, prj, parent_bot_id"
                   + (", seat_id" if "seat_id" in cols else ", '' AS seat_id") + " FROM bot")
            return True, {r[0] for r in con.execute(sel).fetchall()
                          if _fbot_is_core_bot(r[1], r[2], r[4], r[3])}
        finally:
            con.close()
    except sqlite3.Error as e:
        log(f"_fbot_core_guard failed: {e}", "WARNING")
        return False, set()


def _fbot_org_data(root_filter: str = "", org_prj=None) -> dict:
    """Issue402 ⓐ: `registry.db` 를 `mode=ro` 직독해 조직도 데이터를 **매 요청 실시간**
    생성한다. `Issue_map.htm`·`Projects_map.htm` 처럼 중간 산출 파일을 만들지 않는다 —
    prj3#Issue438 ③ 계약 "중간 사영 파일 금지 · 판정 단일 지점" 과 정면 충돌하기 때문.

    🔴 **엣지는 2원천 합성이 필수**다. 배분 원장(`job.kind='fbot_dispatch'`)만으로 그리면
    조직이 가장 많이 쓰는 경로(`fpm-do` 직접 위임)가 원장을 거치지 않아(prj3#Issue438 ④)
    사용자가 가장 보고 싶어 하는 봇 밑이 **텅 빈다** — 실측(2026-08-27) 배분 엣지 9건이
    전부 팀장핀봇 소유였고 총괄핀봇의 배분 엣지는 0건이었다. 채용(`bot.parent_bot_id`)과
    반드시 합친다. 한쪽만 쓰는 구현은 계약 미달이다.

    고아 노드: 배분 원장에만 있고 `bot` 테이블에 없는 대상(`fbot-research-issue4363`).
    무시하면 엣지가 조용히 사라지고, 그냥 그리면 정보 없는 노드가 뜬다 → `orphan: True`
    로 **구분해 표기**한다.

    반환 `{"error": msg|"", "nodes": [...], "hires": [...], "dispatch": [...],
           "roots": [...], "root_filter": str, "unknown_root": bool}`.
    `error` 가 비지 않으면 나머지는 비어 있다 — 호출측이 **조용히 빈 맵을 그리지 말고**
    오류를 세워야 한다(Issue400 이 `bots_error` 를 분리한 것과 같은 이유).
    """
    db = os.path.join(FBOT_AOA_DIR, "registry.db")
    empty = {"error": "", "nodes": [], "hires": [], "dispatch": [], "roots": [], "leads": [],
             "lead_tree": {}, "whole": None,
             "org": {"seats": [], "available": False, "reason": "레지스트리 없음"},
             "root_filter": root_filter, "unknown_root": False}
    if not os.path.exists(db):
        # fbot 미설치 — 오류가 아니다. 호출측이 "설치되지 않았다" 로 안내한다.
        return empty
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.0)
        try:
            con.row_factory = sqlite3.Row
            # Issue445: 결속 컬럼은 실재할 때만 (구 스키마 fail-soft — _collect_bots 동일 판정)
            bind = _fbot_bind_cols(con)
            # prj3#Issue538: 조직 결속 컬럼도 실재할 때만 — 같은 fail-soft 취지다.
            #   컬럼이 없다고(구 스키마) 조직도가 통째로 죽으면 안 된다.
            _bot_cols = {r[1] for r in con.execute("PRAGMA table_info(bot)")}
            _has_seat_id = "seat_id" in _bot_cols
            rows = con.execute(
                "SELECT bot_id, title, role, state, career, icon, color, prj,"
                " current_task, parent_bot_id"
                + (", seat_id" if _has_seat_id else ", '' AS seat_id")
                + (", last_active_at" if "last_active_at" in _bot_cols else "")
                + ("".join(", " + c for c in bind)) + " FROM bot").fetchall()
            # 같은 커넥션에서 원장까지 읽는다 — 봇 상태와 위임 이력이 서로 다른 스냅샷을
            #   보면 "없는 봇에게 방금 배분" 같은 자기모순 그림이 나온다(Issue400 동일 원칙).
            sessions = _fbot_session_counts(con)
            dispatch = _fbot_dispatch_edges(con)
        finally:
            con.close()
    except sqlite3.Error as e:
        msg = str(e)
        if "no such table" in msg:
            return empty            # 마이그레이션 전 = 봇 없음
        empty = dict(empty)
        empty["error"] = msg
        return empty

    # prj3#Issue550 — 계약 1 의 **3번째 엣지 원천**: 선언 보고선(`seat.reports_to`).
    #   2026-09-06 실측에서 `그룹 4 · 봇 1 · 채용 엣지 0 · 배분 엣지 0` 이었다. 상비
    #   4종이 전부 루트라 총괄과 팀장핀봇이 형제였고, 배분 원장도 비어 있어 어느
    #   탭에서도 "총괄 → 팀장핀봇 → 작업봇" 이 그려지지 않았다.
    #   🔴 선언은 **자리 간** 선이므로 `bot.seat_id` 로 개체에 사영한다. 그래야 봇이
    #   전부 퇴근해도 골격이 선다(Issue538 전환 취지).
    #   🔴 채용선이 있으면 그쪽이 이긴다 — 선언은 **비어 있는 자리를 받치는 바닥**이지
    #   실제로 맺어진 관계를 덮어쓰는 것이 아니다.
    declared = {}
    try:
        _seat_holder = {}
        for r in rows:
            _sid = (r["seat_id"] or "") if "seat_id" in r.keys() else ""
            if _sid and _sid not in _seat_holder:
                _seat_holder[_sid] = r["bot_id"]
        _rep = {st.get("addr"): (st.get("reports_to_addr") or "")
                for st in (_fbot_org_seats().get("seats") or [])}
        for r in rows:
            _sid = (r["seat_id"] or "") if "seat_id" in r.keys() else ""
            _up = _rep.get(_sid) if _sid else ""
            _holder = _seat_holder.get(_up) if _up else ""
            if _holder and _holder != r["bot_id"]:
                declared[r["bot_id"]] = _holder
    except Exception as e:                      # 해소기 부재·구 스키마 — fail-soft
        log(f"_fbot_org_data declared-edges skipped: {e}", "WARNING")

    # prj3#Issue611: 부모 id 를 **여기서** 해소한다 — `parent` 필드가 "명부에 있을 때만"
    #   실리므로(아래 nodes), 옛 id 로 두면 채용 엣지가 조용히 0건이 되어 조직도에서
    #   계층이 사라진다. 별칭 해소는 멱등이라 _fbot_root_map 의 재해소와 충돌하지 않는다.
    parents = {r["bot_id"]: _fbot_alias(r["parent_bot_id"] or declared.get(r["bot_id"], ""))
               for r in rows}
    root_of = _fbot_root_map(parents)
    nodes = {}
    for r in rows:
        bid = r["bot_id"]
        st = r["state"] or ""
        nodes[bid] = {
            "bot_id": bid,
            "title": r["title"] or bid,
            "role": r["role"] or "",
            "state": st,
            "state_label": FBOT_STATE_LABEL.get(st, st),
            "state_emoji": FBOT_STATE_EMOJI.get(st, "⚪"),
            "career": r["career"] or "",
            "color": r["color"] or "",
            "prj": r["prj"],
            "current_task": _fbot_task_line(r["current_task"]),   # Issue616_5 — 규약 꼬리 제거
            "seat_id": (r["seat_id"] if _has_seat_id else "") or "",
            "parent": parents[bid] if parents[bid] in parents else "",
            # Issue491 — 상비봇 표지. 🔴 판정 재료는 **원장 원본** `r["parent_bot_id"]` 다.
            #   위의 `parent` 는 선언 보고선 폴백이 섞여 있어 상비봇도 부모가 채워진다.
            "core": _fbot_is_core_bot(r["role"] or "", r["prj"],
                                      (r["seat_id"] if _has_seat_id else "") or "",
                                      r["parent_bot_id"] or ""),
            # Issue572 — 관리직 표지. 카드의 «요청 보내기»·«재기동 요청» 이 이 값만 본다(prj3#Issue757)
            "nonexec": _fbot_is_nonexec(r["role"] or ""),
            "root": root_of.get(bid, bid),
            "sessions": int(sessions.get(bid, 0)),
            "orphan": False,
            # 스폰 대기 판정(`_fbot_deadlocks._spawn_ref`)의 «몸체 도착» 재료 — 구 스키마면 0(종전 판정)
            "last_active_at": int(_rowval(r, "last_active_at") or 0),
            # Issue445: 명부에서 봇 ↔ Claude 세션을 잇는다. mermaid 라벨에는 싣지 않는다 —
            #   UUID 는 노드 폭만 키우고, 대조는 표에서 하는 편이 검색까지 된다.
            "session_id": _rowval(r, "session_id") or "",
            "tmux_target": _rowval(r, "tmux_target") or "",
            # 개체 아이콘 → 없으면 종류(role) 아이콘 폴백. _collect_bots 와 같은 규칙 —
            #   같은 봇이 홈 카드와 조직도에서 다른 그림으로 보이면 안 된다.
            "icon_uri": (_fbot_icon_data_uri(r["icon"] or "")
                         or _fbot_icon_data_uri(f"data/fbot/icons/{r['role']}.svg"
                                                if r["role"] else "")),
        }
    # 채용 엣지 — 부모가 레지스트리에 실재할 때만. 끊긴 부모는 노드를 루트로 승격시킨
    #   _fbot_root_map 판정과 어긋나면 안 되므로 여기서도 같은 조건을 쓴다.
    hires = [{"src": parents[b], "dst": b} for b in parents
             if parents[b] and parents[b] in parents]

    # 고아 role — 그 bid 를 dst 로 갖는 배분 엣지의 role. dispatch 는 created_at 오름차순
    #   (쿼리 ORDER BY) 이므로 순서대로 덮어쓰면 마지막에 남는 값이 가장 최근 배분이다.
    orphan_role = {}
    for e in dispatch:
        if e["role"]:
            orphan_role[e["dst"]] = e["role"]

    # 고아 — 배분 대상인데 bot 테이블에 없다. 배분한 봇의 그룹에 얹어 엣지를 살린다.
    for e in dispatch:
        for side in ("src", "dst"):
            bid = e[side]
            if bid in nodes:
                continue
            owner_root = root_of.get(e["src"], e["src"])
            nodes[bid] = {
                "bot_id": bid, "title": bid, "role": orphan_role.get(bid, ""),
                "state": "", "state_label": "",
                "state_emoji": "❓", "career": "", "color": "", "prj": None,
                "current_task": "", "seat_id": "", "parent": "", "root": owner_root,
                "sessions": int(sessions.get(bid, 0)), "orphan": True,
                # 고아는 명부에 없다 = 조직 자리도 없다 → 상비일 수 없다 (Issue491)
                "core": False,
                "nonexec": False,   # Issue572 — 명부에 없는 봇은 사람의 지시를 받는 창구가 아니다
                # 고아는 명부에 없으니 결속을 알 수 없다 — 키는 두되 빈 값(소비처가 키
                #   유무로 갈라지면 표가 깨진다). Issue445
                "session_id": "", "tmux_target": "",
                "icon_uri": "",
            }

    roots = []
    for bid, n in nodes.items():
        if n["root"] == bid and not n["orphan"]:
            roots.append(bid)
    roots.sort(key=lambda b: nodes[b]["title"])
    # Issue615 — 팀장 칩. 루트가 총괄 하나뿐이라 칩이 `전체·나래` 둘이면 프로젝트별로 볼
    #   길이 없다(사용자 지적 2026-10-08). prj 소속·비퇴역 팀장핀봇을 칩 후보로 싣는다 —
    #   «구성 중» 판정(Issue689)은 렌더가 org.scope_info 로 거른다(판정을 여기 복제하지 않는다).
    leads = sorted((b for b, n in nodes.items()
                    if n["role"] == "lead" and n["prj"] is not None and not n["orphan"]
                    and not _fbot_retired(n["career"])),
                   key=lambda b: (_org_scope_key(nodes[b]["prj"]), nodes[b]["title"]))

    # 칩 표지(호칭·prj)는 **필터 전**에 떠 둔다 — 필터 뒤 노드에서 찾으면 잘려나간 루트·팀장
    #   칩이 id·prjNone 으로 떨어진다(실측: 팀장 보기에서 다른 칩 전부)
    chip_meta = {b: {"title": nodes[b]["title"], "prj": nodes[b]["prj"]} for b in roots + leads}
    unknown_root = bool(root_filter) and root_filter not in roots and root_filter not in leads
    _seat_src = dict(nodes)          # 필터 전 스냅샷 (자리 점유 조인용)
    # 팀장 하위 트리 = 채용 자손 + 배분 대상(고아 포함). 배분을 따라가지 않으면 명부에
    #   없는 대상에게 건 일이 팀장 보기에서 사라진다(Issue402 2원천 합성과 같은 이유).
    #   칩 활성 판정(«이 보기에서 그릴 봇이 있나»)도 같은 트리를 쓰므로 필터 전에 전원 계산한다.
    _down = {}
    for e in hires + dispatch:
        _down.setdefault(e["src"], set()).add(e["dst"])

    def _subtree(top):
        acc, todo = {top}, [top]
        while todo:
            for c in _down.get(todo.pop(), ()):
                if c not in acc:
                    acc.add(c)
                    todo.append(c)
        return acc
    lead_tree = {b: sorted(_subtree(b)) for b in leads}
    # 필터 전 전수 — 다른 팀장을 보는 중에도 칩 판정은 원장 전체 기준이어야 한다
    whole = {"nodes": list(nodes.values()), "hires": list(hires), "dispatch": list(dispatch)}
    if root_filter and not unknown_root and root_filter in leads:
        keep = set(lead_tree[root_filter])
        # 그룹 머리도 팀장으로 — 루트(총괄)는 잘려나가 그룹 라벨이 id 로 떨어진다(실측)
        nodes = {b: dict(n, root=root_filter) for b, n in nodes.items() if b in keep}
        hires = [e for e in hires if e["src"] in nodes and e["dst"] in nodes]
        dispatch = [e for e in dispatch if e["src"] in nodes and e["dst"] in nodes]
    elif root_filter and not unknown_root:
        keep = {b for b, n in nodes.items() if n["root"] == root_filter}
        nodes = {b: n for b, n in nodes.items() if b in keep}
        hires = [e for e in hires if e["src"] in nodes and e["dst"] in nodes]
        dispatch = [e for e in dispatch if e["src"] in nodes and e["dst"] in nodes]
    else:
        dispatch = [e for e in dispatch if e["src"] in nodes and e["dst"] in nodes]

    order = {s: i for i, s in enumerate(FBOT_ACTIVE_STATES)}
    # 자리 조인 전용 — root 필터가 적용되기 **전** 목록. 아래 org 합류가 쓴다.
    _all_nodes_for_seat = list(_seat_src.values())
    node_list = sorted(nodes.values(),
                       key=lambda n: (nodes_root_title(nodes, n), n["root"] != n["bot_id"],
                                      n["orphan"], order.get(n["state"], 9), n["title"]))
    # prj3#Issue538: 선언된 조직(자리) + 상태 오버레이. 자리는 개체와 독립이므로
    #   봇이 전부 퇴근해도 목록이 선다 — 그것이 이 합류의 목적이다.
    org = _fbot_org_seats(org_prj)
    seat_owner = {}
    # 🔴 **필터 전 전체 대장**으로 조인한다(prj3#Issue538). `root` 는 관계 그래프의
    #   필터이지 자리 점유의 필터가 아니다 — 필터된 목록으로 조인하면 실제로 앉아
    #   있는 봇이 공석으로 그려진다(실측: root=fbot-hr 에서 본사 4석 중 3석이 거짓
    #   공석). 원장은 멀쩡한데 화면이 거짓말을 하는 종류의 버그다.
    for n in _all_nodes_for_seat:
        sid = n.get("seat_id") or ""
        if sid:
            seat_owner.setdefault(sid, n)
    for st in org.get("seats") or []:
        # 주소(scope/seat_id)로 조인한다 — id 로 하면 템플릿을 공유하는 다른 조직의
        #   봇이 이 자리에 앉은 것처럼 보인다(prj3#Issue538 실측).
        occ = seat_owner.get(st.get("addr") or st.get("id"))
        # prj3#Issue610 — 표시 별칭: 원장 payload 기반 노드는 개편 전 id 를 그대로 갖는다(이력 보존).
        #   자리 카드에 옛 id 가 뜨면 "안 바뀐 것" 으로 읽히므로 **표시만** 현재 이름으로 바꾼다.
        st["occupant"] = _fbot_alias(occ["bot_id"]) if occ else ""
        st["state"] = occ["state"] if occ else ""
        st["state_label"] = occ["state_label"] if occ else "공석"
        st["vacant"] = occ is None
    org["unseated"] = [n["bot_id"] for n in node_list if not (n.get("seat_id") or "")]
    return {"error": "", "nodes": node_list, "hires": hires, "dispatch": dispatch,
            "roots": roots, "leads": leads, "chip_meta": chip_meta, "lead_tree": lead_tree,
            "whole": whole, "root_filter": root_filter,
            "unknown_root": unknown_root, "org": org}


def nodes_root_title(nodes, n) -> str:
    """정렬 키 보조 — 그룹(루트) 호칭. 루트가 필터로 잘려나갔으면 id 로 대신한다."""
    r = nodes.get(n["root"])
    return (r or {}).get("title", n["root"])


# ── Issue402: 핀봇 조직도 mermaid 렌더 ────────────────────────────────────
# mermaid 라벨 안전화 표는 projects-map 빌더(mmd_label)와 같은 어휘를 쓴다 — hub 안에서
#   같은 문법을 두 가지로 다루면 한쪽에서만 노드가 사라지는 종류의 버그가 난다.
_FBOT_MMD_UNSAFE = str.maketrans({'"': "'", "`": "'", "[": "(", "]": ")",
                                  "{": "(", "}": ")", "|": "/", "\n": " ",
                                  "<": "(", ">": ")"})


def _fbot_text_on(color: str) -> str:
    """배경색 위 글자색 — 개체색이 어두우면 흰 글자. 새 색 체계를 만들지 않고
    `bot.color`(prj3#Issue438 ③ 채용 시 생성분)를 그대로 쓰기 위한 대비 보정일 뿐이다."""
    c = (color or "").lstrip("#")
    if len(c) != 6:
        return "#111111"
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except ValueError:
        return "#111111"
    return "#111111" if (0.299 * r + 0.587 * g + 0.114 * b) >= 150 else "#ffffff"


# ── prj3#Issue488: 활성 필터 · 교착 검출 · 배분 흐름 그래프 ────────────────
FBOT_STALE_HOURS = 6.0          # `open` 이 이 시간을 넘기면 정체로 본다


FBOT_REQ_RECENT_SECS = 14 * 86400   # Issue749 — «받은 일» 의 수락된 요청이 머무는 창. 미수락(인박스)은 창과 무관
FBOT_RECENT_SECS = 3 * 86400   # prj3#Issue556 — 기본 뷰가 유지하는 종결 배분의 창(조직 생명주기 3일과 동일)


def _fbot_edge_recent(e: dict, now: float = None) -> bool:
    """종결(done·cancelled·reaped·logged) 배분이라도 **최근 창 안**이면 기본 뷰에 남긴다."""
    ts = int(e.get("ts") or 0)
    return ts > 0 and ((now or time.time()) - ts) <= FBOT_RECENT_SECS


def _fbot_filter_active(data: dict, hist: bool = False) -> dict:
    """표시용 활성 필터 (prj3#Issue488 ⓐ). **데이터는 지우지 않는다** — 화면에서만 거른다.

    조직도가 끝난 것들의 무덤이 되면 지금 무슨 일이 벌어지는지 읽을 수 없다(실측
    2026-08-31: 명부 16봇 중 **14가 퇴근**, 배분 12건 중 **9건이 종료**인데 전부 같은
    비중으로 그려졌다).

    남기는 것은 활성 상태 봇 + **열린 배분의 양끝**이다. 열린 배분은 아직 끝나지 않은
    일이라 받은 쪽이 퇴근했어도 지우면 안 된다 — 그게 바로 ⓒ① 이 잡아내는 교착이고,
    노드를 지우면 **경고할 대상 자체가 사라진다.** 루트는 그룹 라벨을 위해 함께 남긴다.
    `roots`(칩 목록)는 거르지 않는다 — 줄이면 다른 그룹으로 건너갈 길이 막힌다.
    """
    keep = {n["bot_id"] for n in data["nodes"] if n["state"] in FBOT_ACTIVE_STATES}
    # prj3#Issue556 — **최근(3일) 종결 배분의 양끝도 남긴다.** 종전엔 열린 배분만 남겨,
    #   체인이 완료되고 전원 퇴근하면 기본 뷰에서 흐름이 통째로 사라졌다(2026-09-06 실측 —
    #   `fbotdisp-…e4c21bc9` done 직후 mermaid 0개). Issue538 이 완료 사인 6종을 만든 이유가
    #   "중역에게 시킨 일이 어떻게 전파됐나" 인데, 사인이 붙는 순간 그림에서 빠지면 의미가
    #   없다. 3일은 조직 생명주기(fbot-org IDLE_DAYS)와 같은 창이다. 오래된 종결은 hist=1.
    # prj1#Issue536 — hist=1 이면 **모든** 배분의 양끝을 남긴다. 여기서 먼저 떨구면 뒤의
    #   hist 분기(_render_fbot_map)에 넘어올 엣지가 없어 «기록 포함» 이 라벨만 바뀌었다.
    shown = [e for e in data["dispatch"]
             if hist or e["status"] == "open" or _fbot_edge_recent(e)]
    for e in shown:
        keep.add(e["src"])
        keep.add(e["dst"])
    by_id = {n["bot_id"]: n for n in data["nodes"]}
    for bid in list(keep):
        r = (by_id.get(bid) or {}).get("root") or ""
        if r:
            keep.add(r)
    out = dict(data)
    out["nodes"] = [n for n in data["nodes"] if n["bot_id"] in keep]
    out["hires"] = [e for e in data["hires"]
                    if e["src"] in keep and e["dst"] in keep]
    out["dispatch"] = [e for e in shown if e["src"] in keep and e["dst"] in keep]
    return out



def _fbot_view_filter(data: dict, show_all: bool, show_hist: bool) -> dict:
    """그래프 표시 필터 **단일 지점** — 조직도 그림과 팀장 칩 활성 판정(Issue615)이 같이 쓴다.
    둘이 다른 식을 쓰면 «칩은 살아 있는데 눌러 보니 빈 그림» 이 된다(사용자 지적 2026-10-08)."""
    # prj1#Issue451: show_all 도 퇴역(휴직·해고)은 그래프에서 뺀다 — 전수는 명부 표가 담당.
    out = (_fbot_filter_career(data, show_hist) if show_all
           else _fbot_filter_active(data, show_hist))
    # prj1#Issue454: 기본 그래프는 **열린 배분만** 그린다 — done·cancelled 엣지와
    #   원장에만 남은 고아 노드는 hist=1 에서만. 열린 배분의 고아 끝점은 남긴다
    #   (교착 경고의 대상 — 지우면 경고가 가리킬 노드가 사라진다). 표 2종(명부·원장)은
    #   전수 그대로라 기록이 사라지는 것이 아니라 **그림에서 물러나는 것**이다.
    if not show_hist:
        # prj3#Issue556 — 열린 배분 + **최근 3일 종결 배분**. 종결은 사인(✓·✕·⌇)이
        #   말한다 — 기본 뷰에서 사라지면 사인을 만든 이유가 없다.
        _open_ends = set()
        for _e in out["dispatch"]:
            if _e["status"] == "open" or _fbot_edge_recent(_e):
                _open_ends.add(_e["src"]); _open_ends.add(_e["dst"])
        out = {**out,
               "dispatch": [e for e in out["dispatch"]
                            if e["status"] == "open" or _fbot_edge_recent(e)],
               "nodes": [n for n in out["nodes"]
                         if not n["orphan"] or n["bot_id"] in _open_ends]}
    return out


def _fbot_retired(career) -> bool:
    """퇴역(경력 축 비활성 — 휴직·해고) 판정 **단일 지점** (Issue552).

    조직도 필터(`_fbot_filter_career`)와 홈 명부(`_collect_bots`)가 같이 쓴다. 두 곳에 따로
    적혀 있던 시절엔 홈만 해고자를 구성원으로 세어, prj60 의 해고된 중복 팀장이 홈에서만
    살아 있었다(2026-09-27). 원장 행은 지우지 않는다 — 해고 기록은 영속이다.
    """
    return career in ("leave", "terminated")


def _fbot_filter_career(data: dict, hist: bool = False) -> dict:
    """퇴역(경력 축 비활성 — 휴직·해고) 그래프 제외 필터 (prj1#Issue451).

    `?all=1` 은 **하루 축**(출근/퇴근)의 전체 복원이지, 경력 축 퇴역까지 같은 비중으로
    그리라는 뜻이 아니다 — 실측(2026-09-01): taskmgr 그룹 11봇 중 5봇이 휴직인데 전부
    그려져 "퇴근한 것들이 너무 많다"(사용자). 휴직·해고의 **전수 보존은 명부 표**가
    담당한다(career 열 보유). 열린 배분의 양끝은 career 무관 남긴다 — 휴직자에게 걸린
    유실 배분이 교착 경고의 대상 그 자체이기 때문이다(_fbot_filter_active 와 같은 논리).
    """
    keep = {n["bot_id"] for n in data["nodes"]
            if not _fbot_retired(n.get("career"))}
    # prj1#Issue536 — hist=1 이면 종결 배분의 퇴역 끝점도 남긴다(기록을 보겠다는 뜻이다).
    for e in data["dispatch"]:
        if hist or e["status"] == "open":
            keep.add(e["src"])
            keep.add(e["dst"])
    by_id = {n["bot_id"]: n for n in data["nodes"]}
    for bid in list(keep):
        r = (by_id.get(bid) or {}).get("root") or ""
        if r:
            keep.add(r)
    # 엣지도 **같은 keep 으로** 거른다 — 노드만 거르면 퇴역 봇을 가리키는 채용·배분 엣지가
    #   남아 Cytoscape 가 `nonexistant target` 예외로 그래프 전체를 그리지 않는다(2026-09-26
    #   실측: ?all=1 빈 화면). _fbot_filter_active 와 같은 계약.
    return {**data, "nodes": [n for n in data["nodes"] if n["bot_id"] in keep],
            "hires": [e for e in data["hires"] if e["src"] in keep and e["dst"] in keep],
            "dispatch": [e for e in data["dispatch"] if e["src"] in keep and e["dst"] in keep]}

def _fbot_cycles(edges: list) -> list:
    """방향 그래프의 사이클 목록. 각 원소는 순환 경로(봇 id 리스트, 시작 == 끝).

    3색 DFS. 자기 자신에게 건 배분(A→A)도 길이 1 사이클로 잡는다 — 위임이 자기에게
    돌아오는 것 자체가 교착이다. 같은 노드 집합의 순환은 한 번만 담는다(경로 회전으로
    같은 고리가 여러 번 잡히는 것을 막는다).
    """
    adj = {}
    for e in edges:
        adj.setdefault(e["src"], []).append(e["dst"])
    WHITE, GRAY, BLACK = 0, 1, 2
    color, stack, cycles, seen = {}, [], [], set()

    def walk(u):
        color[u] = GRAY
        stack.append(u)
        for v in adj.get(u, []):
            c = color.get(v, WHITE)
            if c == GRAY:
                cyc = stack[stack.index(v):] + [v]
                key = frozenset(cyc)
                if key not in seen:
                    seen.add(key)
                    cycles.append(cyc)
            elif c == WHITE:
                walk(v)
        stack.pop()
        color[u] = BLACK

    for n in list(adj):
        if color.get(n, WHITE) == WHITE:
            walk(n)
    return cycles


FBOT_SSE_CHANNEL = "fbot"     # prj3#Issue575 — 보드가 구독하는 SSE 채널 키(cwd 해시 자리에 고정 문자열)
FBOT_MAP_ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fbot-map")   # prj1#Issue663_11_4 — 새 화면 정적 자산
# prj1#Issue663_11_3 — 격리 배분 리뷰 요약의 원천 디렉터리. prj3#Issue1191 의 review manifest 가 생기기 전에는 fixture 가 원천이다
#   (`{job_id}.json` 요약 · `{job_id}.diff.json` 경로→diff 맵). 읽기 전용 — 이 디렉터리에 쓰지 않는다.
FBOT_REVIEW_DIR = os.environ.get("FBOT_REVIEW_DIR") or os.path.join(
    os.environ.get("AOA_MEMORY_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "aoa-memory"), "fbot-review")


def _fbot_sse_token_load() -> str:
    """prj3#Issue591 S10 — 토큰을 **프로세스 밖**에 둔다. 프로세스마다 uuid 를 새로 만들면 hub 재기동 뒤 열려 있던
    보드의 EventSource 가 옛 토큰으로 재연결해 401 을 영원히 받는다(실측: 재기동 후 전이해도 스트림 불변).
    STATE_DIR(프로젝트 토큰과 같은 수명)에 1회 저장하고 재사용한다. projects 에는 여전히 넣지 않는다."""
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        fp = os.path.join(STATE_DIR, "fbot_sse.token")
        if os.path.exists(fp):
            t = open(fp, encoding="utf-8").read().strip()
            if len(t) >= 16:
                return t
        t = uuid.uuid4().hex
        with open(fp, "w", encoding="utf-8") as f:
            f.write(t)
        return t
    except Exception:
        return uuid.uuid4().hex   # 저장 실패 시 종전 동작(프로세스 수명)


_FBOT_SSE_TOKEN = _fbot_sse_token_load()   # prj3#Issue575·591 — 보드 SSE 채널 토큰(재기동 간 유지). projects 에 넣지 않는다


def _fbot_sse_token() -> str:
    return _FBOT_SSE_TOKEN
FBOT_SPAWN_PENDING_SECS = 2700   # prj3#Issue992 — 재개 뒤 `spawn_pending` 배분의 기동 유예 = tick 주기(30분)+여유(15분). 넘기면 tick 정지·기동 실패 = 진짜 정체
FBOT_AUTO_WAKE_LIMIT = 2   # prj1#Issue630 — prj3 `fbot-lead.py` RETRY_LIMIT 와 같은 값(tick 재기상 상한, 초과 시 mq alert + blocked). 어긋나면 이쪽을 맞춘다
FBOT_AUTO_WAKE_FIRST_SECS = 3600   # 퇴근 뒤 첫 tick(30분 주기)을 기다리는 유예 — attempts 0 이라도 이 안이면 자동 경로 안으로 본다
FBOT_SPAWN_GRACE_SECS = 600   # prj3#Issue573 — 배분 뒤 워커 출근까지의 유예(스폰·기동·출근 훅). 넘기면 "대상이 퇴근함"


def _fbot_deadlocks(data: dict, stale_hours: float = FBOT_STALE_HOURS,
                    now: float = None) -> dict:
    """배분 원장의 교착 3종 (prj3#Issue488 ⓒ).

    ① **유실 배분** — `open` 인데 받은 봇이 퇴근했거나 명부에 없다. 실측 근거가 이것이다
       (2026-08-31: `fbot-igmaker-issue334` 가 `open` 1.9시간인데 대상은 이미 `checkout`).
       일을 시킨 기록만 남고 **수행할 주체가 없어 영원히 열려 있다.**
    ② **순환 대기** — 서로를 기다리는 고리. 지금은 배분자가 사실상 팀장핀봇 하나라 0건
       이지만, prj1#Issue445 가 `fpm-do` 직접 위임을 원장에 싣기 시작했으므로 다단계
       위임이 쌓이면 실제로 생긴다 — **그때 잡으려면 지금 있어야 한다.**
    ③ **정체(stale)** — `open` 이 임계를 넘겼다. 죽었다고 단정할 수 없어 ①과 등급을 나눈다.

    판정 대상은 `open` 엣지뿐이다 — `done`·`cancelled`·`logged` 는 이미 끝난 기록이라
    기다리는 주체가 없다. ①에 걸린 건은 ③으로 **중복 계상하지 않는다**(같은 사실을 두 번
    세면 건수가 부풀어 심각도를 오독한다).
    """
    nodes = {n["bot_id"]: n for n in data["nodes"]}
    now = time.time() if now is None else now
    open_edges = [e for e in data["dispatch"] if e["status"] == "open"]
    orphaned, stale, spawning, waiting_child, child_held, auto_wake = [], [], [], [], [], []
    # prj3#Issue991 — 하위 배분 계보(`parent_dispatch_id`). 팀장은 워커에 배분만 하고 턴을 끝내 `checkout` 이다(prj3#Issue734 —
    #   워커 보고가 인박스로 오면 기상). 그 사이를 "대상이 퇴근함 → 원장 종결" 로 안내하면 사람이 진행 중인 일을 닫는다.
    kids = {}
    for _e in data["dispatch"]:
        _pid = _e.get("parent_dispatch_id")
        if _pid and _e.get("job_id") and _pid != _e["job_id"]:
            kids.setdefault(_pid, []).append(_e)

    def _spawn_ref(e):
        """스폰 유예 기준 시각 — 판정 단일 지점. 0 이면 유예 대상 아님.
        잠금 해제 기록(`released_at`)이 있고 재스폰(`spawned_at`)이 없으면 몸체가 이미 떴다 퇴근한 것이다 — 출근 대기가 아니다
        (2026-10-09 실측: 팀장 3회 출근·완료 보고 뒤 배분 ts 로 떨어져 «스폰 대기 413초»)."""
        _sa = int(e.get("spawned_at") or 0)
        if not _sa and int(e.get("released_at") or 0) >= int(e.get("ts") or 0) > 0:
            return 0
        _r = _sa or int(e.get("ts") or 0)
        # 잠금 해제 기록이 없어도(`dispatch --spawn` 은 spawned_by 를 남기지 않아 퇴근 해제가 안 된다) 대상 봇이 기준 시각 뒤에
        #   상태 전이를 했으면(last_active_at — 출근·퇴근마다 갱신) 몸체는 이미 왔다 갔다(2026-10-09 실측: 44초 출근·보고 뒤 10분 «스폰 대기»)
        _d = nodes.get(e.get("dst")) or {}
        if _r and int(_d.get("last_active_at") or 0) > _r:
            return 0
        return _r

    _om = _org_mod()
    _cclass = getattr(_om, "child_class", None) or (lambda st: {"open": "live", "blocked": "held", "deferred": "held"}.get(st or "", ""))

    def _child_state(c):
        """하위 상태 3분류 — 분류 본체는 prj3 `fbot-org.child_class` 단일 지점(sweep `child_is_live` 와 같은 표, prj3#Issue1023).
        live: 미종결(open) 이고 받은 봇이 일하고 있거나(state != checkout) 스폰 유예 안이다 — 이 보드만 대상 가동 여부를 덧본다.
        held: 명시 보류·정체(deferred·blocked) — sweep 은 부모를 보류하지만 보드는 «하위 보류» 로 따로 보인다. 그 밖(종결·사후 기록)은 ''."""
        k = _cclass(c.get("status"))
        if k == "held":
            return "held"
        if k != "live":
            return ""
        d = nodes.get(c["dst"])
        if d is None or d.get("orphan"):
            return ""
        if d.get("state") != "checkout":
            return "live"
        _r = _spawn_ref(c)
        return "live" if (_r and (now - _r) < FBOT_SPAWN_GRACE_SECS) else ""

    def _descendant_state(e):
        """후손(손자 포함) 중 가장 강한 분류: 하나라도 live 면 "live", 아니고 held 가 있으면 "held", 아니면 ''."""
        stack, seen, held = list(kids.get(e.get("job_id"), [])), set(), False
        while stack:                                   # 손자 포함 — 반복 순회라 원장이 순환을 담아도 멈춘다
            c = stack.pop()
            if c.get("job_id") in seen:
                continue
            seen.add(c.get("job_id"))
            st = _child_state(c)
            if st == "live":
                return "live"
            held = held or st == "held"
            stack.extend(kids.get(c.get("job_id"), []))
        return "held" if held else ""

    def _pending_wait(e):
        """prj3#Issue992 — 재개 뒤 기동 대기(`spawn_pending`) 배분이 tick 기동 유예 안이면 그 기준 시각, 아니면 0.
        몸체는 다음 tick(`spawn --pending`)이 세우므로 그 전까지 대상이 명부에 없거나 퇴근인 것이 설계상 정상이다.
        기준 시각 = 마지막 재개 시각(없으면 배분 시각). 이미 기동된 행(`spawned_at`)은 표지가 걷혀 대상이 아니다."""
        if not e.get("spawn_pending") or e.get("spawned_at"):
            return 0
        _r = int(e.get("resumed_at") or 0) or int(e.get("ts") or 0)
        return _r if _r and (now - _r) < FBOT_SPAWN_PENDING_SECS else 0

    for e in open_edges:
        dst = nodes.get(e["dst"])
        _pw = _pending_wait(e)
        if _pw:
            spawning.append(dict(e, why="스폰 대기", since=_pw))
            continue
        if dst is None or dst.get("orphan"):
            orphaned.append(dict(e, why="명부에 없음"))
            continue
        if dst.get("state") == "checkout":
            # prj3#Issue573 — **스폰 대기 유예**. 배분 직후 워커는 아직 퇴근(cold)이다: fpm-do 가 창을 만들고
            #   claude 가 뜨고 출근 훅이 도는 데 수십 초~수 분이 걸린다. 그 사이를 "대상이 퇴근함 → 원장 종결"
            #   로 안내하면 사람이 멀쩡한 배분을 닫는다(2026-09-07 실측: 배분 15초 뒤 미종결 배너·교착 1).
            #   판정 재료는 원장 자신 — `spawned_at`(잠금 시각) 또는 배분 시각이 유예 안이면 "스폰 대기".
            _ref = _spawn_ref(e)
            if _ref and (now - _ref) < FBOT_SPAWN_GRACE_SECS:
                spawning.append(dict(e, why="스폰 대기", since=_ref))
                continue
            _ds = _descendant_state(e)
            if _ds == "live":
                waiting_child.append(dict(e, why="하위 진행 중"))
                continue
            if _ds == "held":
                # prj3#Issue1023 — 하위가 보류뿐: 유실도 진행 중도 아니다. 미종결 수에는 남기되 종결 버튼은 내지 않는다(하위가 풀리면 보고로 기상)
                child_held.append(dict(e, why="하위 보류"))
                continue
            # prj1#Issue630 — tick 이 곧(또는 이미) 깨우는 건은 사람이 닫을 일이 아니다. 근거 = attempts>=1(tick 이 만졌다)
            #   또는 퇴근 후 첫 tick 전. 상한(attempts>=LIMIT: mq 로 올라감)·근거 없이 오래된 attempts 0(자동 경로 미작동)은 사람 몫
            _att = int(e.get("attempts") or 0)
            _off = int(dst.get("last_active_at") or 0) or int(e.get("released_at") or 0) or int(e.get("ts") or 0)
            if _att < FBOT_AUTO_WAKE_LIMIT and (_att >= 1 or (_off and (now - _off) < FBOT_AUTO_WAKE_FIRST_SECS)):
                auto_wake.append(dict(e, why="자동 재기상 대기"))
                continue
            orphaned.append(dict(e, why="대상이 퇴근함"))
            continue
        if e["ts"] and (now - e["ts"]) > stale_hours * 3600:
            stale.append(dict(e, hours=(now - e["ts"]) / 3600.0))
    cycles = _fbot_cycles(open_edges)
    # prj3#Issue502 ⓐ: 등급 2분 — 판정 3종의 심각도가 다르다. ②순환 + ①중 "명부에 없음"
    #   (수행 주체가 존재하지 않아 스스로 안 풀림)은 **hard(⛔ 교착, 개입 대상)**,
    #   ①중 "대상이 퇴근함"(대개 작업은 끝났고 원장만 안 닫힘 — prj3#Issue495 실측 3건 전부
    #   이 경우였다) + ③정체(아직 모름)는 **soft(⏳ 미종결 원장, 회수·관망 대상)** 다.
    #   기존 키(orphaned·cycles·stale·count)는 소비처 호환을 위해 그대로 둔다.
    hard_orphans = [e for e in orphaned if e["why"] == "명부에 없음"]
    soft_orphans = [e for e in orphaned if e["why"] != "명부에 없음"]
    return {"orphaned": orphaned, "cycles": cycles, "stale": stale, "spawning": spawning,
            "waiting_child": waiting_child, "child_held": child_held, "auto_wake": auto_wake,
            "stale_hours": stale_hours,
            "count": len(orphaned) + len(cycles) + len(stale) + len(child_held),
            "hard_orphans": hard_orphans, "soft_orphans": soft_orphans,
            "hard_count": len(cycles) + len(hard_orphans),
            "soft_count": len(soft_orphans) + len(stale) + len(child_held)}


# prj3#Issue538 s4: 배분 상태 기호 — 완료와 취소·회수는 **다른 사건**이라 같은 기호를
#   쓰지 않는다. 빨강은 오류 전용으로 아껴야 경보로 기능한다(New Relic trace 관행).
_FBOT_FLOW_SIGN = {
    "done": "✓", "open": "⏳", "blocked": "⛔",
    "reaped": "⌇",        # 완료 여부 **미상** — lease 만료 강제 퇴근. 완료가 아니다
    "cancelled": "✕",     # 무의미해져 접은 것 — 성과로 집계하지 않는다
    "logged": "▪",        # 사후 기록 — 미종결이나 WIP 미점유
    "deferred": "⏸",      # Issue523 — 명시 보류(prj3 `defer` 신설 예정). 문제가 아니다
}

# Issue523 — 「아직 안 끝난」 배분 상태. 받은 일·지시한 일 목록이 기간과 무관하게 싣는다
_FBOT_LIVE_STATUS = ("open", "blocked", "logged", "deferred")


def _fbot_rel_time(ts: int, now: float = None) -> str:
    """배분 시각의 상대 표기. 캐스케이드에 시간이 없으면 **정체를 읽을 수 없다** —
    3분 전 배분과 26시간 전 배분이 같은 화살표로 그려지던 것이 s4 의 결손이었다."""
    if not ts:
        return ""
    d = int((now if now is not None else time.time()) - ts)
    if d < 0:
        return ""
    if d < 60:
        return "방금"
    if d < 3600:
        return f"{d // 60}분 전"
    if d < 86400:
        return f"{d // 3600}시간 전"
    return f"{d // 86400}일 전"




# _FBOT_BOARD_CSS → hub_page_fbot.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)

# _FBOT_BOARD_JS → hub_page_fbot.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)


def _fbot_board_html(root: str = "", org_prj=None) -> str:
    """`tab=board` — 보드 셸 (prj3#Issue569 3-pane → Issue523 2열: 트리 | 조직도+작업 상세). 데이터는 `/fbot-map.json` 을 클라이언트가 fetch 한다.
    의존성 0(vanilla JS) · 다크 모드는 hub `:root` 변수 · 보기 상태는 URL 해시."""
    q = []
    if root:
        q.append("root=" + quote(root))
    if org_prj is not None:
        q.append("prj=" + quote(str(org_prj)))
    qs = "&".join(q)
    return (
        "<style>" + _FBOT_BOARD_CSS + "</style>"
        '<div class="fb-bar"><span id="fb-summary"></span>'
        # 「활성만 | 전체」 세그먼트 — 단독 토글은 현재 상태인지 누를 동작인지 안 읽힌다(그래프 탭 ea0e737 과 같은 문제)
        '<span class="fb-period" id="fb-seg-all" title="전체 = 퇴근 봇·공석 자리까지 표시">'
        '<button class="fb-btn" data-all="0" title="활성 봇 + 기간 안 일이 있는 봇만">활성만</button>'
        '<button class="fb-btn" data-all="1" title="퇴근 봇·공석 자리까지 전부">전체</button></span>'
        '<button class="fb-btn" id="fb-toggle-problem" title="교착·정체·미상·취소만">문제만</button>'
        '<button class="fb-btn" id="fb-refresh" title="지금 갱신">↻</button></div>'
        '<div id="fb-chip-panel" class="fb-chipbox" hidden></div>'
        # Issue616_5: 고유어 도움말 — 처음 보는 사람은 «교착·공석·결속» 이 무엇인지 알 길이 없었다
        '<details class="fb-gloss" id="fb-glossary"><summary>용어 도움말 — 이 화면의 말</summary><dl>'
        '<dt>핀봇</dt><dd>이름과 역할을 가진 영속 AI 일꾼. 세션이 끝나도 기록과 책임이 이 이름에 남는다.</dd>'
        '<dt>배분</dt><dd>한 봇이 다른 봇에게 일을 맡기는 것. 「열린 배분」은 아직 끝나지 않은 것.</dd>'
        '<dt>교착</dt><dd>스스로 풀리지 않는 막힘 — 일을 받을 봇이 명부에 없거나, 서로 상대를 기다리는 순환.</dd>'
        '<dt>하위 진행 중</dt><dd>팀장이 맡긴 일을 하위 봇이 처리하는 동안 기다리는 상태. 정상이다.</dd>'
        '<dt>자리 · 공석</dt><dd>자리는 조직도에 정해진 직책, 공석은 그 자리를 맡은 봇이 없는 것.</dd>'
        '<dt>인박스</dt><dd>봇에게 온 요청함. 숫자는 아직 처리되지 않은 요청 수.</dd>'
        '<dt>결속</dt><dd>이미 떠 있는 세션을 특정 봇에 묶어 그 봇의 몸체로 쓰는 것.</dd>'
        '</dl></details>'
        '<details class="fb-stream" open><summary>알림 스트림 (이벤트 역순)</summary><div id="fb-stream-body"></div></details>'
        '<div class="fb-modes"><button class="fb-mode on" id="fb-mode-org">조직</button>'
        '<button class="fb-mode" id="fb-mode-task">작업</button></div>'
        '<div class="fb">'
        '<div class="fb-pane fb-tree" id="fb-tree-pane"><div id="fb-tree"></div></div>'
        # Issue523 — 2·3열 병합: 오른쪽 = 위 업무 배당 조직도 + 아래 포커스 봇 작업 상세
        '<div class="fb-right" id="fb-right">'
        '<div class="fb-pane fb-org-pane" id="fb-org-pane">'
        '<div class="fb-orghead"><h2>업무 배당 조직도</h2>'
        '<span class="fb-period" id="fb-period">'
        '<button class="fb-btn" data-p="open" title="미종결 배분만">열린만</button>'
        '<button class="fb-btn on" data-p="3d" title="미종결 + 최근 3일 종결">최근 3일</button>'
        '<button class="fb-btn" data-p="all" title="원장 전수">전체</button></span></div>'
        '<div id="fb-org"><div class="fb-empty">불러오는 중…</div></div></div>'
        '<div class="fb-hsplit" id="fb-hsplit" title="끌어서 높이 조정(이 선택 동안 유지) · 더블클릭 = 내용에 맞춤"></div>'   # Issue524·527
        '<div class="fb-pane fb-detail fb-work" id="fb-work"></div>'
        '</div>'
        '<div class="fb-split" data-i="1" title="끌어서 너비 조정 · 더블클릭 = 기본값"></div>'
        "</div>"
        '<div class="fb-foot" id="fb-foot"></div>'
        "<script>window.__fbQuery=" + json.dumps(qs) + ";"
        "window.__fbCwd=" + json.dumps(FBOT_SSE_CHANNEL) + ";window.__fbToken=" + json.dumps(_fbot_sse_token()) + ";</script>"
        "<script>" + _FBOT_BOARD_JS + "</script>"
    )


def _fbot_req_received(j: dict) -> bool:
    """Issue749 — 요청 job 이 «받은 일» 에 드는가. **판정 단일 지점**(Issue738 원칙 — 재구현 금지).

    인박스(`_FBOT_REQ_UNANSWERED` ∧ NOT 질문 — prj3 `fbot-inbox.py pending`)와 같은 술어에 «최근 창» 만 더한다:
    open 이고 질문이 아니며, 미수락이면 항상(오래 방치된 요청일수록 보여야 한다), 수락됐으면 최근 14일 안만.
    수락된 요청이 accepted→done 으로 닫히기 전(prj3#Issue1342)에 적체로 쌓여 46건이 되던 것을 창으로 줄인다."""
    if j.get("kind") != "request" or j.get("status") != "open" or j.get("question"):
        return False
    return (not j.get("answered")) or bool(j.get("req_recent"))


def _fbot_board_work(bots: dict, jobs: dict, slow: set) -> None:
    """Issue523 — 봇마다 `work={received,doing,deferred:[{id,why}],directed}` 를 싣는다(제자리 갱신).

    **판정 단일 지점**이다 — 조직도 카드의 칩과 아래 작업 상세가 같은 목록을 읽는다. 목록과 상세가
    서로 다른 판정을 쓰면 같은 일이 한쪽에선 진행, 다른 쪽에선 멈춤으로 보인다(시안 §2 반면교사).

    * received : 나에게 온 배분(미종결 또는 최근 창) + 요청(`_fbot_req_received` — 인박스와 같은 술어 + 수락분 14일 창, Issue749)
    * doing    : 받은 `open` 배분 중 정체 아님
    * deferred : why = gate(blocked) · stale(정체 판정 `slow`) · deferred(명시 보류) · unaccepted(에스컬된 요청)
    * directed : 내가 배분자인 배분(미종결 또는 최근 창) — problem 먼저, 그다음 최신
    """
    for b in bots.values():
        b["work"] = {"received": [], "doing": [], "deferred": [], "directed": []}
    order = sorted(jobs.values(), key=lambda j: -int(j.get("ts") or 0))
    for j in order:
        if j["kind"] == "dispatch":
            if not (j["status"] in _FBOT_LIVE_STATUS or j["recent"]):
                continue
            src, dst = bots.get(j["owner"]), bots.get(j["dst"])
            if src is not None:
                src["work"]["directed"].append(j["id"])
            if dst is None:
                continue
            w = dst["work"]
            w["received"].append(j["id"])
            st = j["status"]
            if st == "blocked":
                # Issue620 — 완료 미확인은 선행대기가 아니다(매니저 확정 대기). 그 밖의 blocked 는 종전 gate
                w["deferred"].append({"id": j["id"],
                                      "why": "unconfirmed" if j.get("blocked_by") == "unconfirmed" else "gate"})
            elif st == "deferred":
                w["deferred"].append({"id": j["id"], "why": "deferred"})
            elif st == "open":
                if (j["owner"], j["dst"], j["issue"]) in slow:
                    w["deferred"].append({"id": j["id"], "why": "stale"})
                else:
                    w["doing"].append(j["id"])
        elif _fbot_req_received(j):
            me = bots.get(j["owner"])   # 요청 job 의 owner = 받는 봇(인박스 주인)
            if me is None:
                continue
            me["work"]["received"].append(j["id"])
            if j["problem"]:            # escalated_at — 기한 안에 수락되지 않았다
                me["work"]["deferred"].append({"id": j["id"], "why": "unaccepted"})
    for b in bots.values():
        b["work"]["directed"].sort(key=lambda i: (not jobs[i]["problem"], -int(jobs[i]["ts"] or 0)))


# Issue570 — 요청의 «미처리» 판정 단일 지점. 정본은 prj3 `hooks/fbot-inbox.py` pending()·escalate():
#   미처리 = open ∧ result IS NULL. 매니저의 `reply --status accepted` 가 곧 ACK 라 수락 뒤에는
#   escalated_at 이 남아 있어도 에스컬이 아니다. 종전엔 인박스 수만 이 기준을 따르고 에스컬 수·요청
#   problem 은 따르지 않아, 전부 수락된 요청 8건이 「에스컬 8」 로 빨갛게 떴다(2026-09-28 실측).
_FBOT_REQ_UNANSWERED = "kind='fbot_request' AND status='open' AND result IS NULL"
# Issue561 — 질문(`payload.kind=question`, prj3#Issue749)은 인박스가 아니다. 정본 계약: owner = **묻는 봇**이고
#   인박스·기상·에스컬 집계에서 제외한다. 빼지 않으면 묻는 봇 카드에 자기 질문이 «인박스 open» 으로 셈해진다.
_FBOT_REQ_IS_QUESTION = "COALESCE(json_extract(payload,'$.kind'),'')='question'"


def _fbot_prj_lead(prj_raw) -> dict:
    """Issue658 — Project List 행 «요청 보내기» 의 prj → 팀장 해소. **판정은 prj3 `fbot-org.py` `lead_info`**
    (= `fbot-org.py lead --prj <N>` CLI 본체) 단일 지점이다 — 여기서 팀장을 새로 고르지 않는다.
    hub 가 더하는 것은 «보낼 수 있나» 표시뿐: 팀장 공석·`route≠inbox`·해소기 부재·해소 실패면 비활성 + 사유.
    공석 채용 요청 자동 생성은 하지 않는다(사용자 미결). 전송은 기존 `POST /fbot-inbox-send` 가 한다."""
    prj = _fbot_prj(prj_raw)
    if prj is None:
        return {"ok": False, "prj": None, "sendable": False, "reason": f"prj 형식 밖: {str(prj_raw)[:40]}"}
    mod = _org_mod()
    if mod is None or not hasattr(mod, "lead_info"):
        return {"ok": True, "prj": prj, "lead": None, "sendable": False,
                "reason": "핀봇 조직 해소기 없음(fbot-org.py lead_info) — 팀장 인박스로 보낼 수 없다"}
    try:
        info = mod.lead_info(prj) or {}
    except Exception as e:  # 침묵 금지 — 사유를 화면까지 올린다
        return {"ok": False, "prj": prj, "lead": None, "sendable": False, "reason": f"팀장 해소 실패: {e}"}
    lead, route = info.get("lead"), info.get("route")
    fix = ""
    if not lead:
        # Issue664 ③ — 공석은 «정상 대기» 가 아니라 불변식 위반(등록 prj 전부 팀장, prj3#Issue1167)이다.
        #   분기를 없애지 않고 «충원 단계가 빠졌다» 는 경보로 말한다. 임시 경로(Request.md 접수 등)는 대안으로 남긴다.
        alt = re.sub(r"^팀장 없음\s*—\s*", "", info.get("deliver") or "") or "Request.md 접수 또는 fpm-do"
        fix = f"충원: fbot-org.py staff-local --prj {prj} --apply · 임시 경로: {alt}"
        reason = f"prj{prj} 팀장 공석 — 불변식 위반(등록 prj 는 전부 팀장). {fix}"
    elif route != "inbox":
        reason = f"prj{prj} 전달 경로가 인박스가 아니다(route={route})"
    else:
        reason = ""
    return {"ok": True, "prj": prj, "lead": lead, "title": info.get("title"), "state": info.get("state"),
            "route": route, "sendable": bool(lead) and route == "inbox", "vacant": not lead, "fix": fix,
            "reason": reason}


def _fbot_inbox_script() -> str:
    """`fbot-inbox.py` 경로 — 라이브(FBOT_ROOT) 우선, 없으면 번들 사본. 요청 보내기·답하기가 같은 해석을 쓴다."""
    inbox = os.path.join(FBOT_ROOT, "hooks", "fbot-inbox.py")
    if not os.path.exists(inbox):
        alt = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "hooks", "fbot-inbox.py"))
        inbox = alt if os.path.exists(alt) else inbox
    return inbox


_FBOT_REQ_ID_RE = re.compile(r"^fbotreq-\d+-[0-9a-f]{8}$")
_FBOT_REPLY_MAX = 4000


def _fbot_inbox_reply_cmd(inbox: str, body: dict):
    """Issue561 — 답하기 명령 조립 (순수 함수). → (cmd, None) | (None, 오류문).
    id 는 원장 형식만 받는다 — `--status` 같은 값이 인자로 들어가 CLI 의미를 바꾸지 못하게."""
    if not isinstance(body, dict):   # JSON 이지만 객체가 아니면(`["x"]`·`5`) .get 에서 죽는다 — 사유를 돌려준다
        return None, "본문은 JSON 객체여야 한다"
    rid = str(body.get("id") or "").strip()
    text = str(body.get("body") or "").strip()
    if not _FBOT_REQ_ID_RE.match(rid):
        return None, "id 형식 오류(fbotreq-<ts>-<hex8>)"
    if not text:
        return None, "답(body) 필요"
    if len(text) > _FBOT_REPLY_MAX:
        return None, f"답이 너무 길다({len(text)}자 > {_FBOT_REPLY_MAX})"
    return [sys.executable, inbox, "reply", "--id", rid, "--status", "done", "--body", text, "--by", "hub:board"], None


def _fbot_req_escalated(pl: dict, result) -> bool:
    return bool((pl or {}).get("escalated_at")) and (result is None or str(result).strip() == "")


def _fbot_inbox_counts(con) -> dict:
    """봇별 인박스 수·에스컬 수·목록 행을 **같은 WHERE** 로 낸다. 셋이 갈리면 배지·목록이 서로 다른 말을 한다.
    미답 질문(Issue561)은 인박스에서 빼고 `questions` 로 따로 낸다 — 같은 «미처리» 기준, 종류만 가른다."""
    inbox, escal, items, questions = {}, {}, [], []
    req = _FBOT_REQ_UNANSWERED + " AND NOT " + _FBOT_REQ_IS_QUESTION
    for r in con.execute("SELECT owner, COUNT(*), SUM(json_extract(payload,'$.escalated_at') IS NOT NULL)"
                         " FROM job WHERE " + req + " GROUP BY owner").fetchall():
        inbox[r[0]] = r[1]
        if r[2]:
            escal[r[0]] = r[2]
    # prj1#Issue557 — 위 수와 같은 기준의 행(목록). 기간 상한 없음 — 오래 방치된 요청일수록 보여야 한다
    for r in con.execute("SELECT id, owner, payload, created_at FROM job WHERE " + req
                         + " ORDER BY created_at LIMIT 200").fetchall():
        items.append({"id": r[0], "owner": r[1], "payload": r[2], "created_at": r[3]})
    for r in con.execute("SELECT id, owner, payload, created_at FROM job WHERE " + _FBOT_REQ_UNANSWERED
                         + " AND " + _FBOT_REQ_IS_QUESTION + " ORDER BY created_at LIMIT 100").fetchall():
        questions.append({"id": r[0], "owner": r[1], "payload": r[2], "created_at": r[3]})
    return {"inbox": inbox, "escal": escal, "items": items, "questions": questions}


def _fbot_bodies(con, now: float) -> dict:
    """관리직 몸체 원장(prj3#Issue757 T15) → {bot_id: [{session, flow, state, started_at}]} — 최근 순. Issue575.

    판정은 prj3 `fbot-state.py` `open_bodies` 와 같은 조건(status open · lease_until 이 지나지 않음)을 **읽기만** 한다.
    몸체 원장 스위치가 꺼져 있으면 행이 없어 빈 dict — 카드는 종전 그대로다."""
    out = {}
    try:
        rows = con.execute("SELECT owner, payload, lease_until FROM job WHERE kind='fbot_body' AND status='open'"
                           " AND (lease_until IS NULL OR lease_until > ?)", (int(now),)).fetchall()
    except sqlite3.Error:
        return {}
    for owner, raw, _lu in rows:
        try:
            pl = json.loads(raw or "{}")
        except (ValueError, TypeError):
            pl = {}
        out.setdefault(owner, []).append({"session": str(pl.get("session_id") or "")[:8], "flow": pl.get("flow") or "",
                                          "state": pl.get("state") or "working",
                                          "started_at": int(pl.get("started_at") or 0)})
    for v in out.values():
        v.sort(key=lambda b: -b["started_at"])
    return out


def _fbot_extra_jobs(con, now: float) -> list:
    """요청·세션·이벤트 원장 → jobs/timeline/events 재료 (prj3#Issue578 — 최근 7일, 400건 상한).

    Issue570 — **열린 요청은 창·상한과 무관하게 따로 싣는다.** 상한은 이벤트 물량을 막으려는 것인데
    이벤트가 7일 1,780건이라 400건이 3.5시간치로 줄었고, 그 밖의 열린 요청 18건이 「받은 일 0」 으로
    사라졌다(2026-09-28 실측). 기다리는 일이 안 보이면 멈춘 이유도 안 보인다."""
    cols = "id, kind, status, owner, payload, created_at, result"
    out, seen = [], set()

    def _add(rows):
        for r in rows:
            if r[0] in seen:
                continue
            seen.add(r[0])
            out.append({"id": r[0], "kind": r[1], "status": r[2], "owner": r[3], "payload": r[4],
                        "created_at": r[5], "result": r[6]})
    _add(con.execute("SELECT " + cols + " FROM job WHERE kind IN ('fbot_request','fbot_session','fbot_event')"
                     " AND created_at >= ? ORDER BY created_at DESC LIMIT 400", (int(now) - 7 * 86400,)).fetchall())
    _add(con.execute("SELECT " + cols + " FROM job WHERE kind='fbot_request' AND status='open'"
                     " ORDER BY created_at DESC LIMIT 200").fetchall())
    return out


def _fbot_decision_head(title, message: str):
    """Issue749 — 결정 카드의 (제목, 본문). title 필드가 있으면 그것이 제목이고 본문은 message 전문,
    없으면 message 첫 줄이 제목이고 본문은 그 뒤. 한 줄짜리는 본문이 빈 문자열 — 카드가 길어지지 않는다."""
    t = str(title or "").strip()
    if t:
        return t[:120], message
    head, _, rest = message.partition("\n")
    head = _FBOT_TAG_RE.sub("", head).strip() or head.strip()   # `[컨펌]`·`[H:..]` 꼬리표는 제목이 아니다
    return head[:120], rest.strip()


def _fbot_mq_decision_owner(it: dict) -> str:
    """mq 항목이 봇이 올린 사람 결정([컨펌])이면 그 bot_id, 아니면 "". source 형식 `<bot_id>@<cwd 이름>`.

    접두 비교가 아니라 `@` 앞 전체 일치다 — `narae-x@…` 가 `narae` 에 붙으면 남의 결정을 누르게 된다."""
    if not str(it.get("message") or "").lstrip().startswith("[컨펌]"):
        return ""
    src = str(it.get("source") or "")
    return src.split("@", 1)[0] if "@" in src else ""


_FBOT_TAG_RE = re.compile(r"^\s*(\[(?:컨펌|H:[^\]]*)\]\s*)+")


def _fbot_board_payload(full: dict, org: dict, extras: dict = None, inbox: dict = None,
                        escal: dict = None, dl: dict = None, now: float = None,
                        extra_jobs: list = None, inbox_items: list = None, mq_items: list = None,
                        question_items: list = None, bodies: dict = None, mq_judge: dict = None) -> dict:
    """`/fbot-map.json` 본문 — **순수 함수**(IO 없음, 테스트 대상). prj3#Issue569.

    판정(활성·최근·문제·교착)은 서버 함수 결과를 그대로 싣고 화면은 보기만 정한다.
    `bots` 는 전수(퇴근 포함) — 폴링 한 번으로 모든 보기를 그릴 수 있어야 싸다.
    """
    now = now or time.time()
    extras = extras or {}; inbox = inbox or {}; escal = escal or {}
    dl = dl or {"orphaned": [], "cycles": [], "stale": []}
    bodies = bodies or {}
    bad = {(e["src"], e["dst"], e["issue"]) for e in dl.get("orphaned") or []}
    slow = {(e["src"], e["dst"], e["issue"]) for e in dl.get("stale") or []}
    cyc = set()
    for c in dl.get("cycles") or []:
        for a, b in zip(c, c[1:]):
            cyc.add((a, b))
    bots = {}
    for n in full.get("nodes") or []:
        if n.get("orphan"):
            continue
        bid = n["bot_id"]; ex = extras.get(bid) or {}
        bots[bid] = {
            "bot_id": bid, "title": n.get("title") or bid, "role": n.get("role") or "",
            "state": n.get("state") or "", "state_label": n.get("state_label") or "",
            "career": n.get("career") or "", "grade": ex.get("grade") or "",
            "employment": ex.get("employment") or "", "prj": n.get("prj"),
            "seat": n.get("seat_id") or "", "parent": n.get("parent") or "",
            "root": n.get("root") or bid, "session_id": n.get("session_id") or "",
            "tmux_target": n.get("tmux_target") or "", "sessions": int(n.get("sessions") or 0),
            "current_task": _fbot_task_line(n.get("current_task")), "last_task": _fbot_task_line(ex.get("last_task")),
            "lease_expires": int(ex.get("lease_expires") or 0),
            "last_active_at": int(ex.get("last_active_at") or 0),
            "inbox_open": int(inbox.get(bid) or 0), "escalated": int(escal.get(bid) or 0),
            "color": n.get("color") or "", "icon_uri": n.get("icon_uri") or "",
            # Issue491 — 상비 표지가 없으면 클라이언트가 「해고 검토 요청」을 감출 근거를 못 갖는다.
            "core": bool(n.get("core")),
            # Issue572 — 관리직(총괄·팀장)만 사람의 요청·재기동 창구다. 판정은 서버(prj3 fbot-org)가 한다
            "nonexec": bool(n.get("nonexec")),
            "decisions": [],   # Issue570 — 이 봇이 올려 두고 사람 답을 기다리는 mq [컨펌] (Issue738_1: 판정이 있으면 due 만)
            "waits": [],       # Issue738_1 — 사람 차례가 아닌 [컨펌](waiting:event·time) — 무엇을 기다리는지 보인다
            "asking": [],      # Issue561 — 이 봇이 묻고 답을 기다리는 질문(배분은 blocked(question))
            "questions": [],   # Issue561 — 이 봇 앞으로 온 질문(팀원 → 팀장 · 관리직 → 의뢰 세션에 결속된 봇)
            "bodies": list(bodies.get(bid) or []),   # Issue575 — 관리직 몸체(prj3#Issue757 T15) · 최근 순
        }
    # Issue738_1 — 판정이 있으면(prj3 aoa-mq-judge `waiting-human --json`) 집계는 그 state 를 따른다: due 인 [컨펌] 만 «결정»,
    #   waiting(event·time)은 «대기» 로 따로. 🔴 due·waiting 을 여기서 다시 가르지 않는다(재구현 = 숫자 갈림의 원인).
    #   판정을 못 읽었으면(mq_judge=None) 종전 집계(큐의 [컨펌] 전체)로 폴백하고 summary.decision_basis=legacy 로 알린다.
    jmap = None
    if isinstance(mq_judge, dict) and isinstance(mq_judge.get("items"), list):
        jmap = {i.get("id"): i for i in mq_judge["items"] if isinstance(i, dict)}
    for it in mq_items or []:
        bid = _fbot_mq_decision_owner(it)
        if bid not in bots:
            continue
        msg = str(it.get("message") or "")[:600]
        title, body = _fbot_decision_head(it.get("title"), msg)
        row = {
            "id": it.get("id") or "", "message": msg, "title": title, "body": body,   # Issue749 — 카드는 제목 우선·본문 접기
            "status": it.get("status") or "", "due_ts": it.get("due_ts"),
            "anchor": it.get("anchor") or "",
            # Issue738_2 — 결정 버튼(승인·선택지·거부)이 쓴다. 선택지는 label·recommended 만 싣는다
            "options": [{"label": str(o.get("label"))[:80], "recommended": bool(o.get("recommended"))}
                        for o in (it.get("options") if isinstance(it.get("options"), list) else [])
                        if isinstance(o, dict) and str(o.get("label") or "").strip()][:4],
            # /mq 와 같은 판정(Issue521) — 결과가 적힌 항목에 [진행] 을 내면 없는 일을 다시 시킨다
            "has_result": it.get("result") is not None and str(it.get("result")).strip() != ""}
        if jmap is None:
            bots[bid]["decisions"].append(row)
            continue
        ji = jmap.get(row["id"])
        if not ji:
            continue
        if ji.get("state") == "due" and "confirm" in (ji.get("kinds") or []):
            bots[bid]["decisions"].append(row)
        elif ji.get("state") == "waiting":
            row.update({"wait_kind": ji.get("wait_kind") or "", "wait_on": ji.get("wait_on") or [],
                        "recheck_ts": it.get("recheck_ts") or "", "wait_for": str(it.get("wait_for") or "")[:300]})
            bots[bid]["waits"].append(row)
    # Issue561 — 미답 질문(prj3#Issue749). 묻는 봇 카드에는 «❓ 질문 대기», 받는 봇 카드에는 답변 폼.
    #   받는 봇이 보드에 없으면(의뢰 세션에 결속된 봇 없음·공용 확대) 묻는 봇 카드에서 답한다 — 답할 자리가
    #   한 곳도 없으면 워커는 의뢰 세션이 다음 턴을 받을 때까지 멈춘다. 판정·재개는 prj3 `reply` 몫이다.
    for r in question_items or []:
        try:
            pl = json.loads(r.get("payload") or "{}") if isinstance(r.get("payload"), str) else (r.get("payload") or {})
        except (ValueError, TypeError):
            pl = {}
        asker = r.get("owner") or ""
        to_bot = pl.get("to_bot") or pl.get("to_lead") or ""
        here = to_bot not in bots
        to_title = ((bots.get(to_bot) or {}).get("title") or to_bot) if to_bot else \
            (f"의뢰 세션 {str(pl.get('to_session'))[:8]}" if pl.get("to_session") else "공용(아무 사람 세션)")
        q = {"id": r.get("id") or "", "asker": asker, "asker_title": (bots.get(asker) or {}).get("title") or asker,
             "to_bot": to_bot, "to_title": to_title, "answer_here": here,
             "body": _fbot_alias(str(pl.get("body") or "")[:1200]),
             "options": [str(o)[:200] for o in (pl.get("options") or [])][:12],
             "task": pl.get("task") or "", "dispatch": pl.get("dispatch") or "",
             "ts": int(r.get("created_at") or 0)}
        if asker in bots:
            bots[asker]["asking"].append(q)
        if to_bot in bots:
            bots[to_bot]["questions"].append(q)
    edges = sorted(full.get("dispatch") or [], key=lambda e: int(e.get("ts") or 0))
    parents = _fbot_edge_parents(edges)          # Issue545 — 원장 계보 > 시간순 추정(옛 기록만)
    out_edges = []
    for e in edges:
        key = (e["src"], e["dst"], e["issue"])
        problem = (e.get("status") in ("blocked", "reaped", "cancelled")
                   or key in bad or key in slow or (e["src"], e["dst"]) in cyc)
        parent, parent_via = parents.get(e.get("job_id") or "", (None, ""))
        out_edges.append({
            "job_id": e.get("job_id") or "", "src": e["src"], "dst": e["dst"],
            "issue": e.get("issue") or "", "role": e.get("role") or "",
            "status": e.get("status") or "", "sign": _FBOT_FLOW_SIGN.get(e.get("status") or "", ""),
            "ts": int(e.get("ts") or 0), "recent": bool(_fbot_edge_recent(e, now)),
            "problem": bool(problem), "parent": parent, "parent_via": parent_via,
            "task_ref": e.get("task_ref") or "", "cwd": e.get("cwd") or "",
            "blocked_by": e.get("blocked_by") or "", "note": _fbot_block_note(e),   # Issue620
        })
    # Issue545 M4-1 — 봇 카드 «지시 중»: 그 봇이 낸 **열린** 배분(대상·이슈·시각). 끝난·회수된 것은 기록이지 지시가 아니다
    #   prj3#Issue818 — `issue_map` = 🗺 이슈맵 링크를 그릴지. serve 와 같은 판정(`_issue_map_openable`)을 여기서 한 번 —
    #   클라이언트가 cwd 유무로 재판정하면 Issue.md 없는 cwd 에서 404 막다른 길이 남는다
    _im_roots = None
    _im_seen = {}
    for e in out_edges:
        if e["status"] == "open" and e["src"] in bots:
            _cwd = e.get("cwd") or ""
            if _cwd and _cwd not in _im_seen:
                if _im_roots is None:
                    _im_roots = _issue_map_roots()
                _im_seen[_cwd] = bool(_issue_map_openable(_cwd, _im_roots))
            bots[e["src"]].setdefault("directing", []).append({
                "job": e["job_id"], "to": e["dst"], "to_title": (bots.get(e["dst"]) or {}).get("title") or e["dst"],
                "issue": e["issue"], "ts": e["ts"], "cwd": _cwd, "issue_map": _im_seen.get(_cwd, False)})
    for b in bots.values():
        b.setdefault("directing", [])
    # 조직 — scope → dept → seat
    scopes = []
    by_scope = {}
    for st in (org or {}).get("seats") or []:
        k = (st.get("scope_prj"), st.get("scope_title") or ("본사" if st.get("scope_prj") is None else f"prj{st.get('scope_prj')}"))
        by_scope.setdefault(k, {}).setdefault((st.get("dept") or "-", st.get("dept_label") or st.get("dept") or "-"), []).append(st)
    for (sp, stitle), depts in sorted(by_scope.items(), key=lambda kv: _org_scope_key(kv[0][0])):
        dl_ = []
        for (did, dlabel), ss in depts.items():
            dl_.append({"id": did, "label": dlabel, "seats": [{
                "addr": st.get("addr") or "", "id": st.get("id") or "", "role": st.get("role") or "",
                "reports_to": st.get("reports_to_addr") or "", "source": st.get("source") or "",
                "vacant": bool(st.get("vacant")), "bot_id": ("" if st.get("vacant") else (st.get("occupant") or "")),
            } for st in sorted(ss, key=lambda x: x.get("id") or "")]})
        # prj3#Issue689 — 구성 판정(표시 기준)을 스코프에 싣는다. 보드는 구성 중 팀만 그린다
        _fi = ((org or {}).get("scope_info") or {}).get(sp) or {}
        scopes.append({"prj": sp, "title": stitle, "depts": dl_,
                       "seats": sum(len(d["seats"]) for d in dl_),
                       "formed": bool(_fi.get("formed", True)),
                       "formed_reason": _fi.get("reason") or "",
                       "idle_days": _fi.get("idle_days"),
                       "disbanded_at": _fi.get("disbanded_at")})
    cnt = {k: 0 for k in ("working", "waiting_input", "waiting_child", "checkin", "checkout")}
    for b in bots.values():
        if b["state"] in cnt:
            cnt[b["state"]] += 1
    summary = dict(cnt)
    summary["open_dispatch"] = sum(1 for e in out_edges if e["status"] == "open")
    summary["problem_dispatch"] = sum(1 for e in out_edges if e["problem"] and (e["recent"] or e["status"] == "open"))
    # prj3#Issue573 — 뱃지의 "교착" 은 ⛔(hard) 만. 소프트(대상 퇴근)는 "미종결", 배분 직후는 "스폰 대기"
    summary["deadlocks"] = int(dl.get("hard_count") if dl.get("hard_count") is not None
                               else len([e for e in dl.get("orphaned") or [] if e.get("why") == "명부에 없음"]) + len(dl.get("cycles") or []))
    summary["unsettled"] = len([e for e in dl.get("orphaned") or [] if e.get("why") != "명부에 없음"]) + len(dl.get("stale") or []) + len(dl.get("child_held") or [])
    summary["spawning"] = len(dl.get("spawning") or [])
    summary["waiting_child_dispatch"] = len(dl.get("waiting_child") or [])   # prj3#Issue991 — 하위 진행 중인 팀장 배분(미종결 아님)
    summary["inbox_open"] = sum(b["inbox_open"] for b in bots.values())
    summary["decisions"] = sum(len(b["decisions"]) for b in bots.values())   # Issue570
    summary["waits"] = sum(len(b["waits"]) for b in bots.values())           # Issue738_1 — 사람 차례가 아닌 대기
    summary["decision_basis"] = "judge" if jmap is not None else "legacy"
    # Issue561 — 미답 질문 수 = **보드에 보이는** 질문(묻는 봇·받는 봇 중 한 카드라도 있는 것). 배지 = 화면
    summary["questions"] = len({q["id"] for b in bots.values() for q in b["asking"] + b["questions"]})
    summary["seats"] = sum(sc["seats"] for sc in scopes)
    summary["vacant"] = sum(1 for sc in scopes for d in sc["depts"] for st in d["seats"] if st["vacant"])
    # ── v2 정규화 (prj3#Issue578) — kind 무관 통합 jobs · 봇별 timeline · 이벤트 스트림 ──
    jobs, timeline, events = {}, {}, []
    def _tl(b, jid):
        if b: timeline.setdefault(b, []).append(jid)
    for e in out_edges:
        jid = e["job_id"] or f"disp:{e['src']}>{e['dst']}:{e['ts']}"
        jobs[jid] = {"id": jid, "kind": "dispatch", "status": e["status"], "owner": e["src"], "dst": e["dst"],
                     "issue": e["issue"], "role": e["role"], "ts": e["ts"], "done_ts": 0, "parent": e["parent"],
                     "sign": e["sign"], "recent": e["recent"], "problem": e["problem"], "payload": {},
                     "blocked_by": e["blocked_by"], "note": e["note"]}                    # Issue620
        _tl(e["src"], jid); _tl(e["dst"], jid)
    for r in extra_jobs or []:
        try:
            pl = json.loads(r.get("payload") or "{}") if isinstance(r.get("payload"), str) else (r.get("payload") or {})
        except (ValueError, TypeError):
            pl = {}
        k = (r.get("kind") or "").replace("fbot_", "")
        jid = r.get("id") or ""
        ts = int(r.get("created_at") or 0)
        ent = {"id": jid, "kind": k, "status": r.get("status") or "", "owner": r.get("owner") or "",
               "dst": "", "issue": "", "role": "", "ts": ts, "done_ts": 0, "parent": None, "sign": "",
               "recent": (now - ts) <= FBOT_RECENT_SECS if ts else False, "problem": False, "payload": pl}
        if k == "request":
            ent["issue"] = _fbot_alias((pl.get("body") or "")[:120]); ent["dst"] = pl.get("from") or pl.get("from_session") or ""
            # Issue570 — 에스컬은 *미수락* 인 동안만 문제다. 수락(result)이 곧 ACK 라 escalated_at 이 남아도 풀린다
            ent["problem"] = _fbot_req_escalated(pl, r.get("result")); ent["sign"] = "✉" if r.get("status") == "open" else "✓"
            ent["parent"] = pl.get("corr_id") if pl.get("corr_id") != jid else None
            # Issue749 — «받은 일» 판정 재료(`_fbot_req_received`): 인박스와 같은 술어(미수락·질문 아님) + 14일 창
            ent["answered"] = r.get("result") is not None and str(r.get("result")).strip() != ""
            ent["question"] = (pl.get("kind") or "") == "question"
            ent["req_recent"] = bool(ts) and (now - ts) <= FBOT_REQ_RECENT_SECS
        elif k == "session":
            ent["issue"] = _fbot_alias(_fbot_task_line(pl.get("current_task") or pl.get("last_task") or "", pl.get("summary"))[:120])   # Issue616_5 — summary(prj3#Issue1011) 우선
            ent["sign"] = "⏻"; ent["payload"] = {"cwd": pl.get("cwd"), "session_id": pl.get("session_id")}
        elif k == "event":
            ent["issue"] = _fbot_alias((pl.get("detail") or "")[:160]); ent["sign"] = "•"
            # Issue575 — 몸체 도장(prj3#Issue757 T15 ⑥): 어느 몸체가 한 일인가
            ent["payload"] = {"type": pl.get("type"), "ref": pl.get("ref"),
                              "by_session": pl.get("by_session") or "", "by_flow": pl.get("by_flow") or ""}
            events.append({"ts": ts, "bot": ent["owner"], "type": pl.get("type") or "", "detail": ent["issue"],
                           "ref": pl.get("ref") or "", "id": jid, "by_session": pl.get("by_session") or "",
                           "form": pl.get("form") or ""})    # prj1 Issue729 — 회의 형태(prj3#Issue1290)
        jobs[jid] = ent
        _tl(ent["owner"], jid)
        if k == "request" and ent["dst"] in bots: _tl(ent["dst"], jid)
    for b in timeline:
        timeline[b] = sorted(set(timeline[b]), key=lambda j: -int(jobs.get(j, {}).get("ts") or 0))[:40]
    events.sort(key=lambda x: -x["ts"]); events = events[:200]
    summary["events_24h"] = sum(1 for x in events if now - x["ts"] <= 86400)
    _fbot_board_work(bots, jobs, slow)
    # prj1#Issue557 — 인박스 목록. 수(`summary.inbox_open`)와 **같은 쿼리의 행**이다(open + result IS NULL).
    #   jobs 는 7일·400건 상한이고 result 가 없어 수락 여부를 못 가르므로 목록 원천이 될 수 없다.
    inbox_list = []
    for r in sorted(inbox_items or [], key=lambda x: int(x.get("created_at") or 0)):
        try:
            pl = json.loads(r.get("payload") or "{}")
        except (ValueError, TypeError):
            pl = {}
        ow = r.get("owner") or ""
        inbox_list.append({"id": r.get("id") or "", "owner": ow,
                           "owner_title": (bots.get(ow) or {}).get("title") or ow,
                           "from": pl.get("from") or pl.get("from_session") or "",
                           "body": _fbot_alias((pl.get("body") or "")[:160]),
                           "ts": int(r.get("created_at") or 0), "escalated": bool(pl.get("escalated_at"))})
    return {"generated": int(now), "summary": summary, "scopes": scopes, "bots": bots, "inbox": inbox_list,
            "dispatch": out_edges, "jobs": jobs, "timeline": timeline, "events": events,
            "cascade": _fbot_cascade(out_edges),                                   # Issue545 M3
            "deadlocks": {"orphaned": dl.get("orphaned") or [], "stale": dl.get("stale") or [],
                          "cycles": dl.get("cycles") or [], "spawning": dl.get("spawning") or [],
                          "waiting_child": dl.get("waiting_child") or [], "child_held": dl.get("child_held") or []},
            "org_available": bool((org or {}).get("available")),
            "org_reason": (org or {}).get("reason") or "",
            "legacy": {"hires": full.get("hires") or [], "roots": full.get("roots") or [],
                       "root_filter": full.get("root_filter") or ""},
            "labels": {"state": FBOT_STATE_LABEL, "emoji": FBOT_STATE_EMOJI, "sign": _FBOT_FLOW_SIGN}}


FBOT_MAP_BUDGET_S = 3.0           # data-contract §7 — 원장 조회 서버 상한. 넘으면 마지막 캐시본 + stale
_FBOT_V1_LOCK = threading.Lock()
_FBOT_V1_CACHE = {}               # (root, prj) → {"body": 마지막 성공 v1 | None, "run": 진행 중/마지막 조회}


def _fbot_v1_worker(key, root, org_prj, run):
    try:
        body = _fbot_board_data(root, org_prj)
        with _FBOT_V1_LOCK:
            _FBOT_V1_CACHE.setdefault(key, {"body": None, "run": None})["body"] = body
        run["body"] = body
    except Exception as e:
        run["err"] = e
    finally:
        run["done"].set()


def _fbot_v1_bounded(root: str, org_prj, budget=None):
    """v1 원장 본문을 서버 상한(기본 3초) 안에 받는다 → (body, stale). prj1#Issue663_11_2.

    * 조회는 키(root·prj)당 1개만 돈다(single-flight) — 느린 조회 위에 새 조회를 쌓지 않는다
    * 상한 초과: 마지막 성공본이 있으면 (그 본문, True), 없으면 TimeoutError — 빈 화면을 «정상» 으로 내보내지 않는다
    * 조회 예외는 stale 로 가리지 않고 그대로 올린다(호출부가 error 봉투로 낸다)"""
    budget = FBOT_MAP_BUDGET_S if budget is None else budget
    key = (root or "", "" if org_prj is None else str(org_prj))
    with _FBOT_V1_LOCK:
        ent = _FBOT_V1_CACHE.setdefault(key, {"body": None, "run": None})
        run = ent["run"]
        if run is None or run["done"].is_set():
            run = {"done": threading.Event(), "body": None, "err": None}
            ent["run"] = run
            threading.Thread(target=_fbot_v1_worker, args=(key, root, org_prj, run), daemon=True, name="fbot-map-v1").start()
    if run["done"].wait(budget):
        if run["err"] is not None:
            raise run["err"]
        return run["body"], False
    cached = ent["body"]
    if cached is None:
        raise TimeoutError(f"원장 조회 {budget:g}초 초과")
    return cached, True


def _fbot_prj_names() -> dict:
    try:
        return {r["id"]: r["name"] for r in _projects_table_rows() if r.get("name")}
    except Exception:                       # Projects.md 부재·파싱 실패 — 이름 정정만 포기하고 계속
        return {}


def _fbot_map_json_payload(root: str, org_prj, version: str = "") -> dict:
    """`/fbot-map.json` 본문 단일 지점 (prj1#Issue663_11_1). `version=="2"` → 화면 계약 v2, 그 외 v1.
    관제 API 는 죽지 않는다 — 원장 조회 예외는 v1 은 빈 페이로드+사유, v2 는 `error` 봉투(구획은 비어 있음).
    v2 는 서버 상한(3초)을 두고 초과하면 마지막 캐시본 + `stale:true`, 구획 실패는 `degraded` (663_11_2)."""
    if version != "2":
        try:
            return _fbot_board_data(root, org_prj)
        except Exception as e:
            log(f"_fbot_map_json_payload failed: {e}", "WARNING")
            return {"generated": int(time.time()), "error": str(e), "summary": {}, "scopes": [],
                    "bots": {}, "dispatch": []}
    stale = False
    try:
        body, stale = _fbot_v1_bounded(root, org_prj)
    except Exception as e:
        log(f"_fbot_map_json_payload failed: {e}", "WARNING")
        body = {"generated": int(time.time()), "error": str(e), "summary": {}, "scopes": [],
                "bots": {}, "dispatch": []}
    v2 = fbot_map_v2.build(body, now=body.get("generated"), prj_names=_fbot_prj_names(),
                           scope={"prj": org_prj, "root": root or None},
                           on_error=lambda k, e: log(f"fbot-map v2 구획 실패 {k}: {e!r}", "WARNING"))
    v2["stale"] = bool(stale)
    return v2


def _fbot_map_sub_payload(kind: str, key: str, query: dict, root: str, org_prj):
    """`/fbot-map/{bot|flow|ledger|org}` 본문 단일 지점 (prj1#Issue663_11_2) → (HTTP 상태, 본문, stale).
    bot·flow·ledger 는 범위 필터 없이 전체 원장에서, org 는 그 팀 범위에서 파생한다."""
    try:
        v1, stale = _fbot_v1_bounded(root, org_prj)
    except Exception as e:
        log(f"_fbot_map_sub_payload({kind}) failed: {e}", "WARNING")
        return 503, {"schema": fbot_map_v2.SCHEMA, "kind": kind, "error": {"code": "fbot-map-failed", "message": str(e)}}, False
    now = v1.get("generated")
    try:
        if kind == "bot":
            out = fbot_map_v2.build_bot(v1, key, now)
        elif kind == "flow":
            out = fbot_map_v2.build_flow(v1, key, now)
        elif kind == "ledger":
            out = fbot_map_v2.build_ledger(v1, query, now)
        elif kind == "org":
            out = fbot_map_v2.build_org(v1, (query or {}).get("prj") or None, now, prj_names=_fbot_prj_names())
        else:
            out = None
    except ValueError as e:
        return 400, {"schema": fbot_map_v2.SCHEMA, "kind": kind, "error": {"code": "bad-param", "message": str(e)}}, stale
    if out is None:
        return 404, {"schema": fbot_map_v2.SCHEMA, "kind": kind,
                     "error": {"code": "not-found", "message": f"{kind} {key or (query or {}).get('prj') or '본사'} 없음"}}, stale
    out["stale"] = bool(stale)
    return 200, out, bool(stale)


def _fbot_board_data(root_filter: str = "", org_prj=None) -> dict:
    """IO 계층 — 원장 직독 + 판정 함수 호출 → `_fbot_board_payload`. 실패는 빈 페이로드(fail-soft)."""
    full = _fbot_org_data(root_filter, org_prj)
    org = full.get("org") or {}
    dl = _fbot_deadlocks(full) if full.get("nodes") else {"orphaned": [], "cycles": [], "stale": []}
    extras, inbox, escal, extra_jobs, inbox_items, question_items, bodies = {}, {}, {}, [], [], [], {}
    db = os.path.join(FBOT_AOA_DIR, "registry.db")
    if os.path.exists(db):
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.0)
            try:
                cols = {r[1] for r in con.execute("PRAGMA table_info(bot)")}
                want = [c for c in ("grade", "employment", "last_active_at", "lease_expires", "last_task") if c in cols]
                if want:
                    for r in con.execute("SELECT bot_id, " + ", ".join(want) + " FROM bot").fetchall():
                        extras[r[0]] = dict(zip(want, r[1:]))
                _c = _fbot_inbox_counts(con)
                inbox, escal, inbox_items, question_items = _c["inbox"], _c["escal"], _c["items"], _c["questions"]
                extra_jobs = _fbot_extra_jobs(con, time.time())
                bodies = _fbot_bodies(con, time.time())   # Issue575
            finally:
                con.close()
        except sqlite3.Error as e:
            log(f"_fbot_board_data extras skipped: {e}", "WARNING")
    # Issue570 — 봇이 올린 mq [컨펌]. 미종결 큐만 읽는다(종결분은 사람이 이미 답했다)
    mq_items, _ = _mq_read_dir(os.path.join(mq.MQ_DIR, "queue"))
    # Issue738_1 — 결정 집계는 prj3 판정 함수 한 곳(없거나 실패면 None → 종전 집계로 폴백·basis=legacy)
    return _fbot_board_payload(full, org, extras, inbox, escal, dl, extra_jobs=extra_jobs, inbox_items=inbox_items,
                               mq_items=mq_items, question_items=question_items, bodies=bodies,
                               mq_judge=mq.mq_judge_waiting())


def _fbot_state_summary(nodes: list, dispatch: list) -> str:
    """상단 상태 요약 1줄 (prj3#Issue561 — 설계 W2). *"작업중 1기가 어디 있는지"* 를 스크롤 없이
    답한다. 전수(`full`) 기준 — 필터가 걸러낸 봇도 센다(요약은 화면이 아니라 조직의 상태다)."""
    order = ("working", "waiting_input", "waiting_child", "checkin", "checkout")
    cnt = {k: 0 for k in order}
    for n in nodes:
        if n.get("orphan"):
            continue
        st = n.get("state") or ""
        if st in cnt:
            cnt[st] += 1
    parts = [f'{FBOT_STATE_EMOJI.get(k, "")} {FBOT_STATE_LABEL.get(k, k)} {cnt[k]}' for k in order]
    opened = sum(1 for e in dispatch if e.get("status") == "open")
    parts.append(f"열린 배분 {opened}")
    return " · ".join(parts)


def _fbot_flow_filter(edges: list, dl: dict = None, job: str = "", problem: bool = False) -> list:
    """배분 흐름 필터 (prj3#Issue562 — 설계 W3 「지시 선택」·「지연·오류만」).

    * `job`     : 그 배분 1건 + 그 배분의 **하위 체인**(dst 에서 출발하는 배분을 재귀로 잇는다).
    * `problem` : 교착·정체·미상·취소만 — status ∈ {blocked, reaped, cancelled} 또는 dl 의 orphaned·stale·cycles.
    둘 다 주면 교집합. 필터는 **그림만** 좁힌다 — 표(원장)는 전수 그대로다."""
    out = list(edges)
    if job:
        if not any(e.get("job_id") == job for e in out):
            return []
        # Issue545 — 하위 = 부모 판정 단일 지점(`_fbot_edge_parents`)의 자손. 종전 «대상 봇에서 출발한 배분» 연결은
        #   같은 봇의 병행 지시를 섞었다(job=d5 에 d1 의 하위가 끼었다)
        kids = {}
        for j, (p, _via) in _fbot_edge_parents(out).items():
            if p:
                kids.setdefault(p, []).append(j)
        seen, stack = set(), [job]
        while stack:
            j = stack.pop()
            if j in seen:
                continue
            seen.add(j); stack += kids.get(j, [])
        out = [e for e in out if e.get("job_id") in seen]
    if problem:
        dl = dl or {"orphaned": [], "cycles": [], "stale": []}
        bad = {(e["src"], e["dst"], e["issue"]) for e in dl.get("orphaned") or []}
        slow = {(e["src"], e["dst"], e["issue"]) for e in dl.get("stale") or []}
        cyc = set()
        for c in dl.get("cycles") or []:
            for a, b in zip(c, c[1:]):
                cyc.add((a, b))
        out = [e for e in out
               if e.get("status") in ("blocked", "reaped", "cancelled")
               or (e["src"], e["dst"], e["issue"]) in bad
               or (e["src"], e["dst"], e["issue"]) in slow
               or (e["src"], e["dst"]) in cyc]
    return out


# ── prj3#Issue595: 그래프 3세대 — Cytoscape elements ────────────────────────
# mermaid 는 렌더러였고 여기서 갈아 끼운다. 설계 §그래프 3세대 참조.
#   판정(orphan·교착·취소·정체)은 **서버가 계속 소유**하고(설계 §원칙 "판정은 서버가")
#   클라이언트는 elements 를 받아 그리기만 한다. mermaid 시절 계약 2개는 유지된다 —
#   ① 채용 실선 / 배분 화살표 / 취소 점선의 3분 구분(Issue402 ⓓ)
#   ② 노드 접두 분리(조직 B_ / 흐름 F_) → 같은 페이지 두 그래프가 안 섞임
_FBOT_LABEL_MAX = 20          # 엣지 라벨 말줄임 상한. 전문은 툴팁·상세가 받는다
# Issue615 — 노드 라벨 말줄임 상한. 워커 호칭은 작업문 전문이라 그대로 그리면 노드가 문단이 된다
_FBOT_NODE_LABEL_MAX = 28


def _fbot_ledger_details(chip: str, src: str, dst: str, body: str, age: str, job_id: str,
                         note: str, close_btn: str = "") -> str:
    """Issue629 — 미종결 원장 한 건을 <details> 로 그린다. 접힌 제목은 한 줄(상태 칩·발신→수신·본문 첫 줄 80자·경과)
    뿐이고, 본문 전문·안내·«원장 종결» 버튼은 펼친 안쪽에 둔다(버튼을 summary 에 두면 클릭이 펼침 토글과 겹친다).
    src·dst 는 호출자가 이스케이프한 HTML, 나머지는 원문. data-job 은 폴링 갱신(reload) 뒤 열림 상태 복원 키."""
    esc = html.escape
    first = ((body or "").strip().split("\n", 1)[0] if (body or "").strip() else "이슈 미상").strip()
    first = first if len(first) <= 80 else first[:79] + "\u2026"
    return ('<details class="fm-led"%s><summary><b>%s</b> \u2014 %s \u2192 %s : %s'
            '<span class="fm-mute">%s</span></summary>'
            '<div class="fm-led-body"><div class="fm-led-text" style="white-space:pre-wrap">%s</div>'
            '%s%s</div></details>'
            % ((' data-job="%s"' % esc(job_id)) if job_id else "", esc(chip), src, dst, esc(first), esc(age or ""),
               esc((body or "").strip() or "이슈 미상"),
               ('<div class="fm-mute">%s</div>' % note) if note else "", close_btn))


def _fbot_ellipsis(text: str, limit: int = _FBOT_LABEL_MAX) -> str:
    """라벨 말줄임. mermaid 는 이걸 할 수단이 없어 배분 요지 **전문**이 엣지 라벨로
    들어갔고 그림을 덮었다(사용자 실측 2026-09-08, G1)."""
    t = (text or "").strip().replace("\n", " ")
    return t if len(t) <= limit else t[:limit - 1] + "\u2026"


def _fbot_graph_elements(data: dict, dl: dict = None, kind: str = "org") -> dict:
    """Cytoscape `elements` — 구 `_fbot_map_mermaid`/`_fbot_flow_mermaid`(Issue595 에서 제거)의 대체.

    kind="org"  조직도: 그룹(compound) + 채용 실선 뼈대 + 배분 화살표
    kind="flow" 배분 흐름: 배분 엣지만, 교착·정체 강조

    반환 노드/엣지의 `data` 는 그대로 Cytoscape 에 들어가고, 스타일은 클라이언트
    stylesheet 가 `kind`·`state`·`orphan` 으로 고른다 — 색을 문자열로 굽던
    mermaid `linkStyle` **인덱스** 방식과 달리 선언으로 갈린다(G3).
    """
    nodes_by_id = {n["bot_id"]: n for n in data["nodes"]}
    els_n, els_e = [], []
    dl = dl or {"orphaned": [], "cycles": [], "stale": []}

    def node_el(b, prefix):
        n = nodes_by_id.get(b) or {}
        orphan = bool(n.get("orphan")) or not n
        title = n.get("title") or b
        prj_lab = "" if orphan else (
            "prj%s" % n["prj"] if n.get("prj") is not None else "전역")
        if orphan:
            sub = (f'{n.get("role")} · 명부에 없음' if n.get("role")
                   else "명부에 없음(배분 원장만)")
        else:
            sub = " · ".join([x for x in (n.get("role"), n.get("state_label"),
                                          prj_lab) if x])
        # Issue615 — 그래프는 **제목만**. 상태·세션·전문은 옆 패널과 툴팁이 받는다(사용자 지적
        #   2026-10-08: 상세 페이지가 있는데 노드에 상세를 실을 필요가 없다).
        d = {"id": prefix + b, "bot": b, "title": title,
             "label": _fbot_ellipsis(title, _FBOT_NODE_LABEL_MAX), "sub": sub,
             "role": n.get("role") or "", "state": n.get("state") or "",
             "orphan": "1" if orphan else "0",
             "sessions": int(n.get("sessions") or 0),
             "color": n.get("color") or "", "icon": n.get("icon_uri") or ""}
        if n.get("color"):
            d["textColor"] = _fbot_text_on(n["color"])
        return {"data": d}

    if kind == "org":
        # 그룹 = 루트 봇 단위. mermaid subgraph 자리를 Cytoscape compound 가 받는다.
        groups = {}
        for n in data["nodes"]:
            groups.setdefault(n["root"], []).append(n)
        for root_id, members in groups.items():
            root = nodes_by_id.get(root_id)
            active = sum(1 for m in members if m["state"] in FBOT_ACTIVE_STATES)
            els_n.append({"data": {
                "id": "G_" + root_id, "isGroup": "1",
                "label": "%s \u00b7 %d\uba85(\ud65c\uc131 %d)" % (
                    (root or {}).get("title") or root_id, len(members), active)}})
            for m in members:
                el = node_el(m["bot_id"], "B_")
                el["data"]["parent"] = "G_" + root_id
                els_n.append(el)
        for i, e in enumerate(data["hires"]):
            els_e.append({"data": {
                "id": "h%d" % i, "source": "B_" + e["src"],
                "target": "B_" + e["dst"], "kind": "hire", "label": ""}})
        for i, e in enumerate(data["dispatch"]):
            full = " \u00b7 ".join([x for x in (e.get("issue"), e.get("status"), _fbot_block_note(e)) if x]) or "\ubc30\ubd84"
            els_e.append({"data": {
                "id": "d%d" % i, "source": "B_" + e["src"], "target": "B_" + e["dst"],
                "kind": "cancelled" if e["status"] == "cancelled" else "dispatch",
                "label": _fbot_ellipsis(e.get("issue") or "\ubc30\ubd84"), "full": full,
                "job": e.get("job_id") or ""}})
        return {"nodes": els_n, "edges": els_e}

    # kind == "flow"
    bad = {(e["src"], e["dst"], e["issue"]) for e in dl["orphaned"]}
    slow = {(e["src"], e["dst"], e["issue"]) for e in dl["stale"]}
    incyc = set()
    for cyc in dl["cycles"]:
        for i in range(len(cyc) - 1):
            incyc.add((cyc[i], cyc[i + 1]))
    seen = set()
    for e in data["dispatch"]:
        for b in (e["src"], e["dst"]):
            if b not in seen:
                seen.add(b)
                els_n.append(node_el(b, "F_"))
    _now = time.time()
    # Issue545 M3-4 — 굵기 = 하위 파생 수. 부모는 판정 단일 지점(원장 계보 > 옛 기록 추정)
    _par = _fbot_edge_parents(data["dispatch"])
    _cs = _fbot_cascade([dict(e, parent=_par.get(e.get("job_id") or "", (None, ""))[0]) for e in data["dispatch"]])["nodes"]
    for i, e in enumerate(data["dispatch"]):
        key = (e["src"], e["dst"], e["issue"])
        if key in bad or (e["src"], e["dst"]) in incyc:
            k = "dead"
        elif key in slow:
            k = "slow"
        elif e["status"] == "open":
            k = "open"
        elif e["status"] == "reaped":
            # \uc644\ub8cc \ubbf8\uc0c1 — done \uacfc \uac19\uc740 \ud68c\uc0c9\uc73c\ub85c \ubb36\uc73c\uba74 \uc6d0\uc7a5\uc774 \uac70\uc9d3\ub9d0\ud55c\ub2e4
            k = "unknown"
        else:
            k = "closed"
        sign = _FBOT_FLOW_SIGN.get(e["status"], "")
        when = _fbot_rel_time(e.get("ts") or 0, _now)
        _sub = (_cs.get(e.get("job_id") or "") or {}).get("descendants", 0)
        full = " \u00b7 ".join([x for x in (sign, e.get("issue"), e.get("role"), when,
                                             ("하위 %d" % _sub) if _sub else "", _fbot_block_note(e)) if x]) or "\ubc30\ubd84"
        els_e.append({"data": {
            "id": "f%d" % i, "source": "F_" + e["src"], "target": "F_" + e["dst"],
            "kind": k, "sign": sign, "when": when, "w": 1 + _sub,
            "label": ((sign + " ") if sign else "") + _fbot_ellipsis(e.get("issue") or "\ubc30\ubd84"),
            "full": full, "job": e.get("job_id") or ""}})
    return {"nodes": els_n, "edges": els_e}


def _resolve_project_root(abs_cwd: str) -> dict:
    """Projects.md 등록 경로 중 abs_cwd 와 exact 또는 prefix(at-or-under) 매칭되는
    가장 긴 경로의 행을 반환 (없으면 빈 dict). 서브폴더 cwd(ex: videoStudio/_doc_base/contents)를
    등록된 부모 프로젝트(videoStudio)로 귀속시켜 fpm-hub-trigger.sh 의 prefix 매칭과 정합시킴."""
    best: dict = {}
    best_len = -1
    for row in _load_projects_list():
        path_cell = row.get("path", "")
        if not path_cell:
            continue
        ph = os.path.expanduser(path_cell).rstrip("/")
        if not ph:
            continue
        if (abs_cwd == ph or abs_cwd.startswith(ph + "/")) and len(ph) > best_len:
            best = row
            best_len = len(ph)
    return best


# Issue699 U4: macOS 최전면 창 조회·Simple Browser 포커스 게이트 판정(`_frontmost_app_window`·`_simple_browser_focus_skip`)은 open_handlers.py 로 이동(상단 재노출).


# Issue762_6: worktree 경계 — 등록 경로 밖의 git worktree(Orca·Claude Code 가 만든 것 구분 없음)를 본 프로젝트로 묶는다.
#   소속(이름·색·이모지)만 묶는다. 여는 자리는 `_resolve_project_root`(경로 prefix)를 그대로 써서
#   worktree 세션의 열기가 본 repo 로 새지 않게 한다(작업 폴더를 연다).
_worktree_main_cache: dict = {}
_WORKTREE_CACHE_TTL = 300.0


def _worktree_main_from_porcelain(porcelain: str, abs_cwd: str, pathmod=os.path) -> str:
    """`git worktree list --porcelain` 출력 → abs_cwd 가 연결된 worktree 면 본 작업트리 경로(정규화), 아니면 "".

    Windows git 은 `C:/Users/…` 슬래시 표기를 내고 세션 cwd 는 백슬래시라 normpath 로 맞추고,
    비교는 normcase(대소문자·구분자)로 한다. 하위 판정 접두는 OS 구분자(형제 폴더 Main2 를 하위로 오인하지 않게)."""
    block = (porcelain or "").split("\n\n", 1)[0].splitlines()
    first = block[0] if block else ""
    if not first.startswith("worktree ") or "bare" in block:
        return ""
    raw = first[len("worktree "):].strip()
    if not raw:
        return ""
    cand = pathmod.normpath(raw)
    key = lambda x: pathmod.normcase(pathmod.realpath(x))  # noqa: E731
    real_cwd, real_main = key(abs_cwd), key(cand)
    sep = pathmod.sep
    # 본 작업트리 자신(또는 그 하위)은 worktree 가 아니다 — prefix 판정 몫
    if real_cwd == real_main or real_cwd.startswith(real_main.rstrip(sep) + sep):
        return ""
    return cand


def _git_main_worktree(abs_cwd: str) -> str:
    """abs_cwd 가 **연결된** worktree(또는 그 하위)면 본 작업트리 경로, 아니면 "".

    `git worktree list --porcelain` 의 첫 항목이 본 작업트리다(bare 면 묶지 않는다).
    git 없음·repo 아님·시간 초과는 전부 "" — 세션 목록을 그리는 길이라 예외를 내지 않는다. 결과는 5분 캐시."""
    now = time.time()
    hit = _worktree_main_cache.get(abs_cwd)
    if hit and now - hit[0] < _WORKTREE_CACHE_TTL:
        return hit[1]
    main = ""
    if os.path.isdir(abs_cwd):
        try:
            p = subprocess.run(["git", "-C", abs_cwd, "worktree", "list", "--porcelain"],
                               capture_output=True, text=True, timeout=2)
            if p.returncode == 0:
                main = _worktree_main_from_porcelain(p.stdout, abs_cwd)
        except (OSError, subprocess.SubprocessError):
            main = ""
    _worktree_main_cache[abs_cwd] = (now, main)
    return main


def _resolve_project_identity(abs_cwd: str) -> dict:
    """소속 판정 — 경로 prefix(`_resolve_project_root`) 우선, 없으면 git worktree 의 본 작업트리로 한 번 더(Issue762_6).
    worktree 로 묶였으면 행 사본에 `worktree_of`(본 작업트리 경로)를 싣는다."""
    row = _resolve_project_root(abs_cwd)
    if row:
        return row
    main = _git_main_worktree(abs_cwd)
    if not main:
        return {}
    row = _resolve_project_root(main)
    return dict(row, worktree_of=main) if row else {}


def project_meta(cwd: str) -> dict:
    h = cwd_hash(cwd)
    # Issue28: Projects.md peacock.color 우선, 없으면 hsl fallback
    abs_cwd = os.path.expanduser(cwd).rstrip("/")
    hsl_fallback = f"hsl({int(h[:4], 16) % 360}, 60%, 45%)"
    matched = _resolve_project_identity(abs_cwd)
    if matched:
        name = matched.get("name") or os.path.basename(matched.get("path", "")) or abs_cwd
        color = matched.get("color") or hsl_fallback
        emoji = matched.get("emoji") or ""
    else:
        name = os.path.basename(abs_cwd) or cwd
        color = hsl_fallback
        emoji = ""
    name = (name or cwd).replace(" ", "_")
    meta = {"cwd_hash": h, "name": name, "color": color, "emoji": emoji}
    if matched.get("worktree_of"):
        meta["worktree_of"] = matched["worktree_of"]
    return meta


# Issue699 U3: hub_setting.yml 로더·기본값·`_apply_log_level` 은 settings.py 로 이동(상단 `from settings import …` 재노출).
#   Issue42: data/hub_setting.yml 은 사용자 설정(git 추적), data/hub/hook-feed.json 은 런타임 상태(gitignore).


# Issue699 U4: 에디터 어댑터(Issue327·466 — editor.yml 조회·앱 이름·실행 파일 해석)는 open_handlers.py 로 이동(상단 재노출).
#   EDITOR_SETTING_FILE·EDITOR_ICON_DIR 은 open_handlers 소유 — server 에서는 `__getattr__` 가 읽기 호환.


# Issue542: 에디터별 세션 딥링크 능력표 `_EDITOR_SESSION_DEEPLINK` 는 open_handlers.py 로 이동(상단 재노출) — `_session_open_mode` 가 읽는다.


def _session_open_mode(sid: str) -> tuple:
    """Issue542: 세션 버튼 판정 단일 지점 → (에디터, 세션 열기 가능 여부).

    - 레지스트리에 있으면 origin 기준. terminal 세션은 에디터 탭이 없으므로 열기 불가
      (에디터는 앱 포커스 대상인 기본 에디터)
    - 레지스트리 밖(종료·미등록)이면 기본 에디터의 능력을 따른다 — VSCode 는 종료된
      **interactive** 세션도 URI 로 resume 된다. 단 트랜스크립트가 headless(`sdk-*`·`daemon*`)
      면 열기 불가 — 확장이 목록에서 빼서 빈 새 세션이 열린다(Issue595)
    헤더 렌더(md_shell)와 /open-session 이 이 함수 하나로 판정해 표시·동작이 갈리지 않는다.
    """
    origin = _session_host(sid)
    if origin in _EDITOR_SESSION_DEEPLINK:
        return origin, _EDITOR_SESSION_DEEPLINK[origin]
    ed = _default_editor()
    # Issue762_2: Orca 세션도 에디터 탭이 없다 — 기본 에디터(VSCode)로 열면 «Orca 에서 누른 것이 VSCode 로 열림» 이 된다
    if origin in ("terminal", "orca"):
        return ed, False
    if not origin and _transcript_headless(sid):
        return ed, False
    return ed, _EDITOR_SESSION_DEEPLINK.get(ed, False)


def _session_face(sid: str) -> tuple:
    """Issue771: 헤더 세션 버튼 «표시» 판정 단일 지점 → (표시 호스트, 열기 가능 여부).

    `_session_open_mode`(에디터 앱 대상 판정)를 그대로 두고, Orca 세션만 Orca 얼굴로 덮는다 —
    열기 가능 여부는 능력표 `orca.open_session` 칸(native 면 /open-session 이 어댑터로 간다).
    terminal 세션은 세션 버튼 얼굴이 없어 종전대로 기본 에디터 얼굴·앱 포커스다.
    """
    if _session_host(sid) == "orca":
        return "orca", _host_cap("orca", "open_session")[0] == "native"
    return _session_open_mode(sid)


# Issue699 U4: `_focus_editor_cmd`(Issue542 에디터 앱 포커스 명령)는 open_handlers.py 로 이동(상단 재노출).


_SESSION_HOSTS = ("vscode", "zed", "orca", "terminal")


def _session_caps(sid: str) -> dict:
    """Issue762_2: 세션 기록(capabilities) 읽기 단일 지점 — 미등록·오류면 빈 dict."""
    try:
        with sessions_lock:
            for (_h, _sid), entry in sessions.items():
                if _sid == sid:
                    return dict(entry.get("capabilities") or {})
    except Exception:
        pass
    return {}


def _session_host(sid: str) -> str:
    """Issue762_2: 세션 호스트 조회 — 미등록이면 빈 문자열(서버는 판정하지 않는다).

    Issue778: 레지스트리에서 빠진(종료·GC·hub 재기동) Orca 세션은 트랜스크립트 머리에 기록된
    entrypoint(`orca`)로 orca 를 돌려준다 — 기록된 값이라 추측 아님. 이것이 없으면 Orca 채팅 세션
    문서가 세션 종료 뒤 VSCode 얼굴로 떨어진다. 그 외 entrypoint 는 종전대로 빈 문자열.
    """
    caps = _session_caps(sid)
    if caps:
        return _origin_from_caps(caps)
    if ((_transcript_head(sid) or {}).get("entrypoint") or "") == "orca":
        return "orca"
    return ""


def _origin_from_caps(caps: dict) -> str:
    """세션 capabilities → origin (vscode|zed|orca|terminal). Issue327 로 3값화 · Issue762_2 로 4값.

    - Issue762_2: 등록 hook 이 판정기(prj3 lib/host-detect.sh) 결과를 caps.host 로 싣는다 —
      서버는 **조회만** 한다. 칸이 없거나 모르는 값이면(옛 hook 판) 아래 옛 방식으로 읽는다
    - VSCode 확장: CLAUDE_CODE_ENTRYPOINT=claude-vscode
    - Zed: ACP 브리지라 entrypoint 가 sdk-ts 로만 보인다 → 판정 hook(prj3)이 caps.editor="zed"
      를 실어 보내야 구분 가능. 서버는 그 신호를 신뢰하고, 없으면 terminal 로 둔다.
    """
    host = str(caps.get("host", "")).strip().lower()
    if host in _SESSION_HOSTS:
        return host
    ep = str(caps.get("entrypoint", "")).strip()
    if ep == "claude-vscode":
        return "vscode"
    ed = str(caps.get("editor", "")).strip().lower()
    if ed in _EDITOR_APP_DEFAULT:
        return ed
    return "terminal"


_SID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _request_host(sid) -> str:
    """Issue762_4: 요청에 실린 sid(문서·헤더·대시보드) → 그 세션의 호스트. 없음·형식 위반·미등록이면 ""."""
    sid = str(sid or "").strip()
    if not sid or not _SID_RE.fullmatch(sid):
        return ""
    return _session_host(sid)


# Issue762_8: handoff — 호스트(Orca 창 등)로 맡긴 위임 몸체. 지시문 끝 표식을 topic hook 이 보고 싣는다(prj3#Issue1372_4)
_CANONICAL_LAUNCHERS = ("pm-do", "board", "manual", "ide", "handoff")


def _launched_by_from_caps(caps: dict) -> str:
    """세션 capabilities → 기동자(launcher). Issue342 S3.

    ⚠️ `origin` 과 혼동 금지 — `origin`(_origin_from_caps)은 **어느 에디터에서 떴나**
    (vscode|zed|terminal)이고 카드 클릭 동작을 좌우한다. 여기서 판정하는 것은
    **누가 띄웠나**(pm-do 위임인가·board runner 인가·사람이 직접인가)로 축이 다르다.
    Issue342 원문은 이 필드도 `origin` 으로 부르나, 그 이름은 Issue177 이 선점했고
    load-bearing 이라 재사용하면 에디터 판정이 깨진다. 그래서 `launched_by` 로 뗀다.

    값의 출처는 기동자가 심는 env `FPM_SESSION_ORIGIN` 이며 SessionStart 훅(prj3)이
    capabilities 에 실어 보낸다. 미상은 빈 문자열 — **추측하지 않는다**(env 가 없다는
    사실 자체가 정보다. manual 로 단정하면 배선 누락과 수동 기동이 구분되지 않는다).
    """
    v = str(caps.get("launched_by", "")).strip().lower()
    return v if v in _CANONICAL_LAUNCHERS else ""


# Issue699 U4: `_editor_icon_file`·`_ssh_remote_uri`(Issue237)는 open_handlers.py 로 이동(상단 재노출).


# Issue699 U3: 설정 모달 스키마(Issue168)·raw 로더·검증·쓰기(`_write_hub_setting`)도 settings.py 로 이동(상단 재노출).
#   분류 SSOT: _doc_arch/hub_settings_ui.md. 경로 상수 HUB_SETTING_FILE 은 settings 소유 — 본문은 `settings.HUB_SETTING_FILE` 로 읽는다.


# Issue87: 중요 이벤트 판정 모듈 임계값 — _compute_important_events 가 참조.
#   상수로 분리하여 판정 기준을 한곳에서 조정 가능하게 한다.
IMPORTANT_RESPONSE_WAIT_SEC = 300    # 응답 정체 판정 하한 (5분)
IMPORTANT_RESPONSE_CRIT_SEC = 1800   # 응답 정체 critical 승격 (30분)
IMPORTANT_RESPONSE_ABANDON_SEC = 21600  # Issue100: 6h+ 미해소 wait 는 방치(abandoned)로 간주, R2 배제
IMPORTANT_STALE_CARD_MIN = 5         # dashboard 카드 정리 권고 임계
IMPORTANT_HTM_DOC_MIN = 200          # htm 문서 정리 권고 임계
DASH_STATUS_NONE_GRACE_SEC = 120     # status 필드 없는(첫 write 전) dash 파일을 stale 로 강등하는 유예시간
# Issue403: status='running' 인데 pid 검증이 **불가능한**(pid·worker_pid 둘 다 비정수)
#   dash 를 mtime 정체로 강등하기까지 허용할 갱신 주기 수. 고정 초 상수를 쓰면 10초 보드와
#   5분 보드 중 한쪽이 반드시 틀린다 — 살아 있는 runner 는 interval 마다 파일을 다시 쓰므로
#   "연속 N주기 write 실종" 이 곧 죽음의 증거다. 배수는 오강등 여유를 위해 넉넉히 잡는다.
DASH_RUNNING_STALE_INTERVALS = 10
# R2 응답 정체 판정 대상 이벤트 — 사용자 입력을 기다리는 hook 이벤트
IMPORTANT_WAIT_EVENTS = ("AskUserQuestion", "Notification")
# Issue757: Notification 은 notification_type 으로 갈린다. Claude Code CLI(터미널·Orca)는 턴 종료
#   60초 뒤 idle_prompt 를 쏘는데, 이것은 묻는 것 없는 유휴 대기(prj3#Issue365 «준비»)라 R2 대상이
#   아니다. 아래 타입만 «사용자가 답해야 끝나는» 대기다. 타입이 없는 구 피드는 Issue365 계약대로 유휴.
IMPORTANT_WAIT_NOTIFICATION_TYPES = ("permission_prompt", "elicitation_dialog",
                                     "elicitation_url_dialog", "agent_needs_input")


def _feed_is_response_wait(it) -> bool:
    """Issue757: 피드 항목이 «응답이 필요한 대기» 인가 — R2 판정 단일 지점."""
    ev = (it or {}).get("event")
    if ev not in IMPORTANT_WAIT_EVENTS:
        return False
    if ev == "Notification":
        return (it.get("notification_type") or "") in IMPORTANT_WAIT_NOTIFICATION_TYPES
    return True

# Issue42: hook 이벤트 활동 피드 — in-memory deque(newest-first) + 디스크 영속
HOOK_FEED_FILE = os.path.join(DATA_HUB_DIR, "hook-feed.json")
# feed_lock·feed_state — Issue698 C0: hub_core 로 이동(상단 재노출). feed_buffer 는 재바인딩 전역이라 홀더 `feed_state.buffer` 로 바꿨다.
feed_state.buffer = deque(maxlen=_load_hub_setting()["feed_limit"])


def _feed_buffer_synced() -> deque:
    """hub_setting.yml 의 feed_limit 에 deque maxlen 을 동기화. 변경 시 재생성
    (축소 시 오래된 항목부터 절단). 호출자가 feed_lock 보유 상태여야 함."""
    limit = _load_hub_setting()["feed_limit"]
    if feed_state.buffer.maxlen != limit:
        feed_state.buffer = deque(feed_state.buffer, maxlen=limit)
    return feed_state.buffer


def persist_feed() -> None:
    """feed_buffer 를 hook-feed.json 에 원자적 flush (tmp → os.replace).

    ThreadingHTTPServer 다중 요청 스레드가 persist_feed 를 동시 호출하면,
    종전엔 공유 `.tmp` 경로(HOOK_FEED_FILE + ".tmp") 에 두 스레드가 동시 쓰기 →
    내용 혼입(JSON "Extra data") + os.replace race(tmp 소실) 로 hook-feed.json 이
    손상되었다. 손상 파일은 재시작 시 load_feed json.load 예외 → feed 전체 손실
    (사용자 관찰: "활동 피드 갑자기 사라짐"). 두 축으로 차단:
      1) tmp 경로를 pid·tid 로 유니크화 — 스레드간 tmp 충돌 제거
      2) 파일 I/O 전체를 feed_lock 으로 직렬화 — snap·write·replace 원자화"""
    try:
        os.makedirs(DATA_HUB_DIR, exist_ok=True)
        with feed_lock:
            snap = list(feed_state.buffer)
            tmp = f"{HOOK_FEED_FILE}.{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False, indent=2)
            os.replace(tmp, HOOK_FEED_FILE)
    except Exception as e:
        log(f"persist_feed failed: {e}")


def load_feed() -> None:
    """재시작 시 hook-feed.json 복원 (newest-first 순서 유지). Issue95: DASH_CLEARED tombstone 필터."""
    if not os.path.exists(HOOK_FEED_FILE):
        return
    # 손상 파싱은 별도 가드: persist race 등으로 JSON 이 깨지면("Extra data")
    #   여기서 feed 전체가 사라진다. 손상본을 .corrupt 로 보존(사후 분석) 후 빈 상태로
    #   진행 — 추가 손실 없이 재축적되게 한다.
    try:
        with open(HOOK_FEED_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        log(f"load_feed: hook-feed.json corrupt ({e}) — backing up to .corrupt")
        try:
            os.replace(HOOK_FEED_FILE, HOOK_FEED_FILE + ".corrupt")
        except Exception as e2:
            log(f"load_feed: .corrupt backup failed: {e2}")
        return
    try:
        if not isinstance(data, list):
            return
        # Issue95: DASH_CLEARED tombstone 검증 — feed 복구 시 cleared dashboard 항목 제외
        cleared = set(load_registry(DASH_CLEARED))
        if cleared:
            before = len(data)
            data = [it for it in data
                    if not any(p in it.get("detail", "") for p in cleared if p)]
            if len(data) < before:
                log(f"load_feed: {before - len(data)} items filtered (DASH_CLEARED tombstone)")
        with feed_lock:
            buf = _feed_buffer_synced()
            buf.clear()
            buf.extend(data)
        log(f"restored {len(data)} hook-feed items from {HOOK_FEED_FILE}")
    except Exception as e:
        log(f"load_feed failed: {e}")


def _dash_cleared_norm() -> set:
    """DASH_CLEARED tombstone 의 path 를 realpath 정규화한 집합.
    clear-done(os.path.join)·control-remove(realpath)·_all_disk_dash_paths 가
    서로 다른 정규화로 path 를 기록 → 비교 시 양측 realpath 로 통일한다."""
    out = set()
    for p in load_registry(DASH_CLEARED):
        if not p:
            continue
        try:
            out.add(os.path.realpath(os.path.expanduser(p)))
        except Exception:
            out.add(p)
    return out


def _dash_session_candidate_paths(cwd: str, entry: dict) -> set:
    """Issue95: dashboard 세션 entry 가 가리키는 dash 파일 절대경로(realpath) 집합.
    DASH_CLEARED tombstone 매칭용. content 의 dash_path 만 권위적 신호로 사용한다 —
    title-slug 추정은 (1) 실제 파일명이 title 과 분기하면 매칭 실패하고 (2) 신규 동명
    dashboard 가 등록 전 윈도우에서 오인 차단될 위험이 있어 채택하지 않는다. dash_path
    미기록 세션은 clear-done/control-remove 의 sid 기반 제거로 source 에서 정리된다.

    cwd 인자는 향후 확장(프로젝트별 경로 보정)을 위한 자리표시 — 현재 미사용."""
    if entry.get("content_type") != "dashboard":
        return set()
    try:
        d = json.loads(entry.get("content") or "")
    except Exception:
        return set()
    if not isinstance(d, dict):
        return set()
    dp = d.get("dash_path")
    if not isinstance(dp, str) or not dp.strip():
        return set()
    try:
        return {os.path.realpath(os.path.expanduser(dp.strip()))}
    except Exception:
        return {dp.strip()}


# Issue394: 서버가 디스크로 내보내는 텍스트에서 hub 토큰을 지운다.
#
# 배경 — `const TOKEN`(SESSION_SHELL_HTML) 은 `Cache-Control: no-store` 로 **HTTP 응답에만**
# 실리고 서버가 파일로 쓰지 않는다. 그런데도 `_doc_work/htm/` 에 토큰이 박힌 파일이 쌓였다.
# 실측한 유입 경로 3종 중 둘(파일 기반 `..ask` 폼 · queue-runner shim)은 SPA 이관·코드 제거로
# 이미 소멸했고, **살아 있는 마지막 경로가 턴 아카이브**다 — Claude 응답 본문에 라이브 뷰
# URL(`/s/{h}/{sid}?token=…`)이 들어가면 `_write_turn_archive()` 가 그대로 파일로 굳힌다.
#
# 토큰을 안 만들 수는 없으니 **파일로 나가는 길목에서 지운다**. 마스킹은 비가역이고
# 아카이브는 읽기 전용 기록물이라 기능 손실이 없다(링크를 다시 쓰려면 어차피 재등록한다).
_TOKEN_CTX_RE = re.compile(r"(?i)\b(token)(\s*[=:]\s*[\"']?)([0-9a-f]{32})")
TOKEN_REDACTED = "<redacted:hub-token>"


def redact_tokens(text: str) -> str:
    """텍스트에서 hub 토큰을 마스킹한다. 2중 그물 — 문맥 + 실제 값 대조.

    * 문맥 규칙 `token=<32hex>` — 아직 발급된 적 없는 값·과거 세대까지 걸러낸다
    * 값 대조 — `projects` 에 실재하는 토큰은 문맥이 없어도(맨 hex 로 적혀도) 지운다

    문맥 규칙만 쓰면 값만 덩그러니 적힌 경우를 놓치고, 값 대조만 쓰면 이미 만료된
    과거 토큰이 그대로 파일에 남는다. 둘 다 필요하다."""
    if not text:
        return text
    out = _TOKEN_CTX_RE.sub(lambda m: m.group(1) + m.group(2) + TOKEN_REDACTED, text)
    try:
        with projects_lock:
            live = {p.get("token") for p in projects.values() if isinstance(p, dict)}
    except Exception:
        live = set()
    for tok in live:
        if isinstance(tok, str) and len(tok) == 32 and tok in out:
            out = out.replace(tok, TOKEN_REDACTED)
    return out


def _registry_put_doc(kind: str, path: str, cwd: str, title: str, sid: str = "") -> int:
    """산출 문서를 htm/dash registry 에 등록(동일 path 갱신·tombstone 해제) → registry 건수. `POST /register-doc` 본체이자
    `/mq-decision-form`(Issue738_4)이 a 문서를 등록하는 단일 경로다."""
    reg_path = HTM_REGISTRY if kind == "htm" else DASH_REGISTRY
    tomb_path = HTM_CLEARED if kind == "htm" else DASH_CLEARED
    with registry_lock:
        entries = [e for e in load_registry(reg_path) if e.get("path") != path]
        entry = {
            "path": path, "cwd": cwd, "title": title,
            "registered_at": time.time(),
        }
        if sid:
            entry["sid"] = sid  # Issue75: SPA 세션 라우트 식별자
        entries.append(entry)
        save_registry(reg_path, entries)
        count = len(entries)
        # Issue54: 생산자(htm 스킬·dashboard runner)의 명시 재등록은 recover 의미
        #   — tombstone 에서 해제해 정상 노출 복귀.
        cleared = set(load_registry(tomb_path))
        if path in cleared:
            cleared.discard(path)
            save_registry(tomb_path, sorted(cleared))
    return count


def _register_project(cwd: str):
    """cwd 를 프로젝트 토큰 저장소에 등록(이미 있으면 기존 토큰) → (cwd_hash, token, new, meta). `POST /register` 와
    `/mq-decision-form`(Issue738_4 — 큐 소유 cwd 의 토큰이 필요)의 공통 본체. inbox 폴더도 만든다."""
    h = cwd_hash(cwd)
    meta = project_meta(cwd)
    os.makedirs(f"{INBOX_ROOT}/{h}", exist_ok=True)
    with projects_lock:
        existing = projects.get(h)
        if existing and existing.get("cwd") == cwd:
            token = existing["token"]
            new = False
        else:
            token = uuid.uuid4().hex
            projects[h] = {
                "cwd": cwd,
                "token": token,
                "name": meta["name"],
                "color": meta["color"],
                "registered_at": time.time(),
            }
            new = True
    if new:
        persist_tokens()
        log(f"POST /register — new project '{meta['name']}' (hash={h}, cwd={cwd})")
    return h, token, new, meta


def persist_tokens() -> None:
    """projects dict를 tokens.json에 flush."""
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with projects_lock:
            snap = {h: p for h, p in projects.items()}
        with open(TOKENS_FILE, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=2)
        os.chmod(TOKENS_FILE, 0o600)
    except Exception as e:
        log(f"persist_tokens failed: {e}")


def load_tokens() -> None:
    """재시작 시 tokens.json 복원."""
    if not os.path.exists(TOKENS_FILE):
        return
    try:
        with open(TOKENS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        # Issue28: 저장된 color 는 polluted (옛 hsl). project_meta() 재호출로 Projects.md peacock.color 반영
        for h, p in data.items():
            cwd = p.get("cwd")
            if cwd:
                meta = project_meta(cwd)
                p["color"] = meta["color"]
                p["name"] = meta.get("name", p.get("name"))
        with projects_lock:
            projects.update(data)
        log(f"restored {len(data)} project tokens from {TOKENS_FILE}")
    except Exception as e:
        log(f"load_tokens failed: {e}")


def persist_sessions() -> None:
    """Issue17 Phase 1: sessions dict 를 sessions.json 에 atomic flush."""
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with sessions_lock:
            snap = {f"{h}|{sid}": v for (h, sid), v in sessions.items()}
        tmp = SESSIONS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, SESSIONS_FILE)
    except Exception as e:
        log(f"persist_sessions failed: {e}")


def load_sessions() -> None:
    """Issue17 Phase 1: 재시작 시 sessions.json 복원."""
    if not os.path.exists(SESSIONS_FILE):
        return
    try:
        with open(SESSIONS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        # Issue95: DASH_CLEARED tombstone 검증 — cleared dashboard 세션은 복원 제외
        #   (live-session 부활 채널 차단. load_feed 의 tombstone 필터와 대칭).
        cleared = _dash_cleared_norm()
        restored = filtered = 0
        with projects_lock:
            cwd_by_h = {h: p.get("cwd", "") for h, p in projects.items()}
        with sessions_lock:
            for key, val in data.items():
                if "|" not in key:
                    continue
                h, sid = key.split("|", 1)
                if cleared and val.get("content_type") == "dashboard":
                    cwd = cwd_by_h.get(h, "")
                    if _dash_session_candidate_paths(cwd, val) & cleared:
                        filtered += 1
                        continue
                # Issue99: pid 없는 live 세션은 레거시(구 계약)·식별 불가 → 복원 제외.
                #   재시작 후 pid 죽은 live 세션도 _pid_alive 로 어차피 terminal 이지만,
                #   no-pid 는 복원 단계에서 차단해 좀비 카드 잔존을 원천 제거.
                # Issue397: 단 gc_meta.shell_pid(등록 pid 의 부모)가 살아있는 claude
                #   세션 프로세스면 오염 pid 소실분(prj3#428)이다 — pid 를 승격해
                #   복원한다. 식별 가능해지므로 좀비 카드 위험 없음(_pid_alive 게이트 유효).
                if val.get("content_type") == "live" and val.get("live_pid") is None:
                    gm = val.get("gc_meta") if isinstance(val.get("gc_meta"), dict) else {}
                    sp = gm.get("shell_pid")
                    try:
                        sp = int(sp) if sp is not None else None
                    except (TypeError, ValueError):
                        sp = None
                    if sp and _pid_alive(sp) and _claude_proc_like(sp):
                        val["live_pid"] = sp
                        gm["for_pid"] = sp
                        log(f"load_sessions: live_pid promoted via gc_meta.shell_pid — "
                            f"sid={sid} pid={sp} (Issue397)")
                    else:
                        filtered += 1
                        continue
                sessions[(h, sid)] = val
                restored += 1
        if filtered:
            log(f"load_sessions: {filtered} dashboard sessions filtered (DASH_CLEARED tombstone)")
        log(f"restored {restored} sessions from {SESSIONS_FILE}")
    except Exception as e:
        log(f"load_sessions failed: {e}")


def _pid_alive(pid: int) -> bool:
    """Issue37: PID 가 살아있는지 확인. 죽은 PID 는 zombie 판정 시 무시.

    ⚠️ Windows 에서는 `os.kill(pid, 0)` 을 쓸 수 없다 (Issue437 · jpc1 실측 2026-08-31).
       0 은 Windows 에서 유효한 signal 이 아니라 TerminateProcess 경로로 넘어가고,
       **살아 있든 죽었든** `OSError: [WinError 87] 매개 변수가 틀립니다` 를 낸다.
       종전 코드는 그 예외를 `except Exception` 으로 삼켜 **전 프로세스를 "죽었다" 로
       판정**했고(조용히 틀린 답), `already_running()` 은 삼키지도 않아 stale pid 파일
       하나로 **hub 기동 자체가 불가능**했다 — 실제로 그 상태로 발견됐다.
       Windows 는 OpenProcess 로 핸들을 열어 판정한다(ctypes 는 표준 라이브러리라 추가 의존 없음)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False  # 부재 또는 접근 불가 — 어느 쪽이든 우리가 다룰 수 없다(POSIX 의 PermissionError 와 같은 취급)
        try:
            code = ctypes.c_ulong()
            if k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return code.value == STILL_ACTIVE
            return True
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False
    except Exception:
        return False


def _pid_kill(pid: int, force: bool = False) -> bool:
    """PID 종료. force=True 면 강제 종료. 성공 여부 반환 (Issue437 — 종료도 1지점).

    ⚠️ Windows 에는 `SIGKILL` 이 없다 — `signal.SIGKILL` 자체가 AttributeError 이므로
       그 줄에 닿는 순간 죽는다. 강제 종료는 `taskkill /F` 가 담당한다.
    ⚠️ 여기의 `/PID` 는 셸 헬퍼(`_fpm_pkill_pid`)의 `//PID` 와 다르다 — 이중 슬래시는
       **MSYS 셸의 경로 변환을 피하려는 것**이고, python `subprocess` 는 셸을 거치지
       않으므로 변환 자체가 없다. 여기서 `//PID` 를 쓰면 taskkill 이 거부한다."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        cmd = ["taskkill", "/PID", str(pid)] + (["/F"] if force else [])
        try:
            return subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=5).returncode == 0
        except Exception:
            return False
    try:
        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
        return True
    except OSError:
        return False


def _claude_proc_like(pid) -> bool:
    """Issue397: pid 가 claude 세션 프로세스인지 ps 로 판정 — live_pid 승격 안전 게이트.
    훅 lib/claude-pid.sh 의 _fpm_is_claude_proc 와 동일 기준: comm basename 이 claude
    계열이거나 args 가 claude 배포본(cli.js·native-binary)일 때만 True.
    VSCode extension host(Code Helper) 등 세션보다 오래 사는 호스트로의 오승격을 막는다
    (오승격되면 끝난 세션이 영구 live 로 남는다 — Issue374 와 같은 계열 위험)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    try:
        comm = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)],
                              capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:
        return False
    if comm.rsplit("/", 1)[-1] in ("claude", "claude-code"):
        return True
    try:
        args = subprocess.run(["ps", "-o", "args=", "-p", str(pid)],
                              capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return False
    return (("claude" in args and "cli.js" in args) or "claude-code" in args
            or "native-binary/claude" in args)


def _try_promote_live_pid(h, sid, entry):
    """Issue397: 죽은·소실 live_pid 를 gc_meta.shell_pid(등록 pid 의 부모)로 승격 시도.

    배경: 훅이 단명 wrapper pid 를 등록하면(prj3#428) 등록 직후 pid 가 죽어
    live_pid 가 pop 되고, 세션이 LIVE_TTL(300s) 경로로 강등돼 idle 5분 후 카드에서
    사라진다(prj9a 실측 — 생존 4세션 중 2개만 표시). _capture_gc_meta 가 등록 pid 의
    부모를 shell_pid 로 캡처해 두므로, 그 부모가 살아있는 claude 세션 프로세스면
    pid 권위를 복구할 수 있다(실측: 등록 pid 46775 사망 → shell_pid 45312 = 실세션).

    성공 시 sessions·entry 양쪽 live_pid 갱신 후 새 pid 반환, 실패 시 None.
    시도는 세션당 1회(gc_meta.promote_tried) — terminal 후보는 매 폴링(5s) 재판정되므로
    가드 없으면 죽은 세션마다 ps 가 TERMINAL_TTL(1h) 동안 반복된다."""
    gm = entry.get("gc_meta")
    if not isinstance(gm, dict) or gm.get("promote_tried"):
        return None
    with sessions_lock:
        cur = sessions.get((h, sid))
        if cur is not None and isinstance(cur.get("gc_meta"), dict):
            cur["gc_meta"]["promote_tried"] = True
    gm["promote_tried"] = True
    sp = gm.get("shell_pid")
    try:
        sp = int(sp) if sp is not None else None
    except (TypeError, ValueError):
        return None
    if not sp or not _pid_alive(sp) or not _claude_proc_like(sp):
        return None
    with sessions_lock:
        cur = sessions.get((h, sid))
        if cur is not None:
            cur["live_pid"] = sp
            if isinstance(cur.get("gc_meta"), dict):
                cur["gc_meta"]["for_pid"] = sp
    entry["live_pid"] = sp
    gm["for_pid"] = sp
    log(f"_collect_live_sessions: live_pid promoted via gc_meta.shell_pid — "
        f"sid={sid} pid={sp} (Issue397)")
    return sp


# --- Issue280: 세션 GC (세션·터미널 pane 강제 종료) ---------------------------
# 가비지 세션(VSCode 터미널·tmux·iTerm 에 잔존)의 수동 GC. 핵심 설계:
#   - register(live) 시점에 컨테이너 메타(gc_meta)를 캡처 — claude 사후에도
#     shell/tmux pane 정리 가능 (죽은 뒤엔 ppid·pane 역추적 불가).
#   - kill 대상은 sessions entry 의 live_pid·gc_meta 만 (body pid 수신 금지, Issue86 패턴).
#   - kill 직전 comm 대조로 pid 재사용 오살 차단 (_gc_guard).

def _ps_ppid(pid: int):
    """pid 의 부모 pid. 실패 시 None."""
    try:
        r = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)],
                           capture_output=True, text=True, timeout=3)
        v = r.stdout.strip()
        return int(v) if v else None
    except Exception:
        return None


def _ps_comm(pid: int):
    """pid 의 실행 커맨드명(comm). 실패 시 None."""
    try:
        r = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)],
                           capture_output=True, text=True, timeout=3)
        v = r.stdout.strip()
        return v or None
    except Exception:
        return None


def _tmux_pane_for_pids(pids_set: set):
    """후보 pid 집합이 tmux pane 루트 프로세스(pane_pid)와 일치하면 pane_id 반환.
    tmux 미설치·서버 미가동·비매칭 → None."""
    try:
        r = subprocess.run(["tmux", "list-panes", "-a", "-F", "#{pane_pid} #{pane_id}"],
                           capture_output=True, text=True, timeout=3)
        if r.returncode != 0:
            return None
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) in pids_set:
                return parts[1]
    except Exception:
        pass
    return None


def _capture_gc_meta(pid: int) -> dict:
    """register(live) 수신 시점(프로세스 생존 중) 컨테이너 메타 캡처.
    shell_cmd 는 kill 시점 pid 재사용 대조용 스냅샷."""
    meta = {"for_pid": pid, "captured": time.time(),
            "shell_pid": None, "shell_cmd": None, "tmux_pane": None}
    sp = _ps_ppid(pid)
    if sp and sp > 1:
        meta["shell_pid"] = sp
        meta["shell_cmd"] = _ps_comm(sp)
    cand = {pid}
    if meta["shell_pid"]:
        cand.add(meta["shell_pid"])
    meta["tmux_pane"] = _tmux_pane_for_pids(cand)
    return meta


def _gc_plan(entry: dict) -> list:
    """GC escalation 단계 계획 (순수 — 실행 없음). 순서 고정:
    ① tmux pane kill(pane 통째 GC) ② claude pid ③ 부모 shell.
    ①이 성공하면 ②③은 실행 단계에서 already-dead 로 수렴."""
    steps = []
    meta = entry.get("gc_meta") or {}
    live_pid = entry.get("live_pid")
    if meta.get("tmux_pane"):
        steps.append({"kind": "tmux-kill-pane", "target": meta["tmux_pane"]})
    if live_pid:
        steps.append({"kind": "kill-claude", "pid": int(live_pid)})
    if meta.get("shell_pid"):
        steps.append({"kind": "kill-shell", "pid": int(meta["shell_pid"]),
                      "expect_cmd": meta.get("shell_cmd")})
    return steps


def _gc_guard(kind: str, pid: int, expect_cmd, comm, server_pid: int):
    """kill 직전 가드 판정 (순수). 통과 None, 차단 시 사유 문자열.
    - pid ≤ 1·hub 자신 방어
    - kill-claude: comm 에 claude 포함 또는 node/bun (pid 재사용 차단)
    - kill-shell: 캡처 시점 shell_cmd 와 현재 comm 일치 요구"""
    if not pid or pid <= 1 or pid == server_pid:
        return "invalid/self pid"
    if kind == "kill-claude":
        c = (comm or "").lower()
        if "claude" not in c and os.path.basename(c) not in ("node", "bun"):
            return f"comm mismatch: {comm!r}"
    elif kind == "kill-shell":
        if expect_cmd and comm != expect_cmd:
            return f"comm mismatch: {comm!r} != {expect_cmd!r}"
    return None


def _gc_execute(steps: list) -> list:
    """GC plan 실행. 단계별 결과 리스트 반환 (분석 레코드에 그대로 저장).
    signal 단계: SIGTERM → 2s poll → SIGKILL → 1s poll."""
    stages = []
    server_pid = os.getpid()
    for st in steps:
        kind = st["kind"]
        if kind == "tmux-kill-pane":
            try:
                r = subprocess.run(["tmux", "kill-pane", "-t", st["target"]],
                                   capture_output=True, text=True, timeout=5)
                ok = r.returncode == 0
                err = (r.stderr or "").strip() or None
            except Exception as ex:
                ok, err = False, str(ex)
            stages.append({"step": kind, "target": st["target"], "ok": ok, "err": err})
            if ok:
                time.sleep(0.3)  # pane 하위 프로세스 사망 대기 → 후속 단계 already-dead 수렴
            continue
        pid = int(st.get("pid") or 0)
        if pid > 1 and not _pid_alive(pid):
            stages.append({"step": kind, "pid": pid, "ok": True, "note": "already dead"})
            continue
        reason = _gc_guard(kind, pid, st.get("expect_cmd"), _ps_comm(pid), server_pid)
        if reason:
            stages.append({"step": kind, "pid": pid, "ok": False, "note": "guard skip: " + reason})
            continue
        # 종료는 `_pid_kill` 1지점 (Issue437) — Windows 에는 SIGKILL 이 아예 없어
        # `signal.SIGKILL` 을 직접 참조하면 그 줄에서 AttributeError 로 죽는다.
        if not _pid_kill(pid):
            stages.append({"step": kind, "pid": pid, "ok": False, "note": "terminate failed"})
            continue
        deadline = time.time() + 2.0
        while time.time() < deadline and _pid_alive(pid):
            time.sleep(0.2)
        sig_used = "SIGTERM"
        if _pid_alive(pid):
            if _pid_kill(pid, force=True):
                sig_used = "SIGKILL"
            deadline = time.time() + 1.0
            while time.time() < deadline and _pid_alive(pid):
                time.sleep(0.1)
        stages.append({"step": kind, "pid": pid, "ok": not _pid_alive(pid), "signal": sig_used})
    return stages


# --- Issue331: Zed orphan live 세션 리퍼 (하이브리드) -------------------------
# Zed 는 스레드마다 claude 를 띄우지만 스레드를 닫아도 그 프로세스를 죽이지 않아
# live 세션 카드·프로세스가 무한 누적된다. 실측(2026-07-27):
#   - 전 스레드의 부모가 단일 ACP 브리지(node claude-agent-acp) 하나였다.
#     → "부모 사망 → orphan" 판정은 Zed 앱을 종료했을 때만 발동하고,
#       스레드 닫힘은 구분하지 못한다.
#   - 프로세스 상태·CPU·fd 구성도 활성/비활성이 동일했다.
#   - 유일하게 갈라지는 신호가 heartbeat 신선도(= transcript mtime)였다.
# 따라서 하이브리드로 갔다: 브리지 사망은 즉시 리핑(부모 판정의 유효 부분),
# 그 외는 idle TTL. 대상은 origin=="zed" 세션으로 한정한다 — VSCode 확장은
# 자체 세션 관리가 있고, 터미널 세션은 사용자가 직접 띄운 것이라 오살 위험이 크다.
#
# ⚠️ idle-ttl 철회 (2026-08-05, prj5 실측) ------------------------------------
# heartbeat 신선도는 "닫힌 스레드"와 "열려 있지만 유휴인 스레드"를 구분하지 못한다.
# 그 결과 사용자가 30분 자리를 비우면 살아있는 스레드가 SIGTERM 되고, claude 는
# 핸들러에서 exit(143), ACP 브리지가 세션을 evict → 사용자가 입력하는 순간
# "Session not found" 로 스레드가 통째로 못 쓰게 됐다(Zed 0.64.2 는 session/load
# 를 부르지 않아 복구 불가). 2026-08-03~05 실측 22건 전부 reasons=['idle-ttl'].
# 리핑 이득(프로세스 누적 억제)보다 손실(작업 중 스레드 소실)이 커서 제거한다.
#
# ⚠️ 위 문단의 "스레드마다 브리지를 따로 띄운다" 는 오판이었다 (Issue360, 2026-08-07)
# 실측: 등록된 zed live 세션 27개의 부모가 전부 동일 브리지 PID 하나였고, 실제
# 브리지는 3개(창 단위)뿐이었다. 2026-07-27 의 "단일 브리지" 관측이 여전히 맞다.
# 그래서 bridge-dead 는 Zed 앱을 통째로 끄기 전에는 참이 될 수 없고, 리퍼는 기동
# 이후 단 1건도 잡지 못했다(로그에 started 만, reaped 0건). idle-ttl 을 철회한
# 자리를 메울 신호가 없어 누적이 그대로 진행됐다.
#
# --- Issue360: 스레드 닫힘의 "직접 신호" 도입 -------------------------------
# ACP 프로토콜에는 스레드 닫힘 알림이 없다 — 메서드 전수 12종(session/{new,load,
# prompt,cancel,fork,list,resume,update,set_mode,set_model,set_config_option,
# request_permission})에 close 가 없고, 브리지의 cancel() 은 cancelled 플래그만
# 세우고 세션을 delete 하지 않는다. 즉 브리지조차 닫힘을 모르므로 그 경유로는
# 원리적으로 불가능하다.
# 대신 Zed 가 자기 로컬 db 에 사실을 기록한다:
#   ~/Library/Application Support/Zed/db/<채널>/db.sqlite
#     테이블 sidebar_threads(session_id, agent_id, archived, ...)
#   agent_id='claude-acp' + archived=1 → 그 스레드는 닫혔다
# hub 의 sid 와 Zed 의 session_id 는 같은 값이다(실측 교집합 37건).
#
# idle-ttl 과의 결정적 차이: idle-ttl 은 열림/닫힘을 heartbeat 로 *추측*했으나
# archived 는 Zed 가 닫는 순간 *기록한 사실*이다. archived=0 은 절대 건드리지
# 않으므로 "유휴한 열린 스레드" 를 죽이는 Issue357 의 사고 경로가 구조적으로 없다.
# 되살아난 스레드도 안전하다 — 아카이브된 스레드를 다시 열면 Zed 가 session/load
# 로 새 프로세스를 띄우므로 "Session not found" 로 못 쓰게 되지 않는다.


ZED_DB_GLOB = os.path.expanduser("~/Library/Application Support/Zed/db/*/db.sqlite")


def _zed_archived_sids() -> frozenset:
    """Issue360: Zed 가 '닫힘'으로 기록한 ACP 스레드의 session_id 집합.

    실행 중인 db 를 읽기 전용(mode=ro)으로 붙는다 — WAL 최신 상태가 반영되고
    실측 2ms 다. 릴리즈 채널마다 db 가 갈리므로 glob 로 전부 훑어 합집합을 만든다
    (session_id 는 UUID 라 채널 간 충돌이 없다).

    fail-soft: db 부재·테이블 없음(0-global 등)·lock·권한 실패는 조용히 건너뛴다.
    빈 집합을 돌려주면 호출부가 thread-archived 판정을 하지 않을 뿐이고, 기존
    bridge-dead 판정은 그대로 산다. 여기서 loud 하게 굴면 Zed 를 안 쓰는 사용자의
    리퍼까지 매 주기 시끄러워진다."""
    sids = set()
    for path in glob.glob(ZED_DB_GLOB):
        con = None
        try:
            uri = "file:" + path.replace("?", "%3f").replace("#", "%23") + "?mode=ro"
            con = sqlite3.connect(uri, uri=True, timeout=1.0)
            con.execute("PRAGMA busy_timeout=800")
            rows = con.execute(
                "SELECT session_id FROM sidebar_threads "
                "WHERE agent_id='claude-acp' AND archived=1 AND session_id IS NOT NULL"
            ).fetchall()
            sids.update(r[0] for r in rows if r and r[0])
        except sqlite3.Error:
            continue  # 테이블 없음·lock·손상 — 이 db 만 건너뛴다
        except Exception:
            continue
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
    return frozenset(sids)


def _zed_orphan_reason(entry: dict, now: float, sid: str = "",
                       archived_sids: frozenset = frozenset()):
    """origin=zed live 세션의 orphan 사유 판정 (순수 — kill 없음).
    반환: 사유 문자열 또는 None(보존).
      - thread-archived : Zed 가 그 스레드를 닫음(sidebar_threads.archived=1) — Issue360
      - bridge-dead     : 등록 시 캡처한 부모(ACP 브리지)가 죽었거나 reparent 됨
    `now` 는 idle-ttl 철회 후 미사용 — 호출부 시그니처 유지를 위해 남겨 둔다.
    `archived_sids` 는 호출부가 1회 조회해 넘긴다(세션마다 db 를 열지 않기 위함).
    """
    if entry.get("content_type") != "live":
        return None
    if _origin_from_caps(entry.get("capabilities") or {}) != "zed":
        return None
    pid = entry.get("live_pid")
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if pid <= 1 or not _pid_alive(pid):
        return None  # 이미 죽음 — 카드 정리는 기존 게이트가 처리
    # Issue360: 스레드 닫힘의 직접 신호. archived=1 로 *명시된* sid 만 잡는다 —
    #   db 에 아직 안 올라온 신규 세션·조회 실패는 여기서 보존된다(블랙리스트).
    if sid and sid in archived_sids:
        return "thread-archived"
    meta = entry.get("gc_meta") or {}
    captured_parent = meta.get("shell_pid")
    cur_ppid = _ps_ppid(pid)
    if captured_parent:
        if cur_ppid is None or cur_ppid <= 1 or cur_ppid != int(captured_parent):
            return "bridge-dead"
        if not _pid_alive(int(captured_parent)):
            return "bridge-dead"
    elif cur_ppid is not None and cur_ppid <= 1:
        return "bridge-dead"
    return None


def _reap_zed_orphans() -> dict:
    """orphan 판정된 zed live 세션을 종료·정리. 반환 요약 dict.
    kill 은 _gc_execute 의 kill-claude 단계를 재사용한다(comm 대조 가드 포함 —
    pid 재사용 오살 차단). 종료 후 sessions prune + dismiss tombstone 으로
    마지막 heartbeat 재등록을 막는다."""
    now = time.time()
    with sessions_lock:
        snap = list(sessions.items())
    # Issue360: db 조회는 세션당이 아니라 1회. 실패 시 빈 집합 → bridge-dead 만 산다.
    archived_sids = _zed_archived_sids()
    victims = []  # (h, sid, pid, reason)
    zed_seen = 0
    for (h, sid), entry in snap:
        if not isinstance(entry, dict):
            continue
        if (entry.get("content_type") == "live"
                and _origin_from_caps(entry.get("capabilities") or {}) == "zed"):
            zed_seen += 1
        reason = _zed_orphan_reason(entry, now, sid, archived_sids)
        if reason:
            victims.append((h, sid, int(entry.get("live_pid")), reason))
    # Issue360: 0건일 때도 판정 재료를 돌려준다. Issue331 리퍼가 반년 가까이
    #   헛돌았는데 아무도 몰랐던 이유가 "0건 잡음"과 "고장나서 0건"을 구분할
    #   수단이 없었기 때문이다. zed_seen>0 인데 archived_known=0 이면 db 조회
    #   실패를, 둘 다 0 이면 그냥 대상이 없음을 뜻한다.
    if not victims:
        return {"reaped": 0, "victims": [], "zed_seen": zed_seen,
                "archived_known": len(archived_sids)}
    results = []
    for h, sid, pid, reason in victims:
        stages = _gc_execute([{"kind": "kill-claude", "pid": pid}])
        ok = bool(stages and stages[0].get("ok"))
        _live_dismiss_add(h, sid)
        results.append({"sid": sid, "pid": pid, "reason": reason, "killed": ok,
                        "note": stages[0].get("note") if stages else None})
    pruned = 0
    with sessions_lock:
        for h, sid, _, _ in victims:
            if sessions.pop((h, sid), None) is not None:
                pruned += 1
    if pruned:
        persist_sessions()
    log(f"[reaper] zed orphans reaped={len(results)} pruned={pruned} "
        f"archived_known={len(archived_sids)} reasons={[r['reason'] for r in results]}")
    return {"reaped": len(results), "pruned": pruned, "zed_seen": zed_seen,
            "archived_known": len(archived_sids), "victims": results}


def _orphan_reaper_loop(interval: float = 120.0) -> None:
    """주기 리퍼. 대상 세션이 없으면 판정 비용도 0 에 수렴(딕셔너리 스캔뿐)."""
    log(f"[reaper] started — interval={interval}s "
        f"policy=thread-archived+bridge-dead (zed only)")
    while True:
        try:
            time.sleep(interval)
            _reap_zed_orphans()
        except Exception as e:
            log(f"[reaper] loop error: {e}")


# Issue700 U5: tick 경로 해석(`_resolve_aoa_mq_tick`)·progress 래퍼·tick 락/소비(`_mq_run_tick_consume` 등)는 mq.py 로 이동(상단 재노출).
#   AOA_MQ_TICK·_MQ_LOCK 은 mq 소유 — server 에서는 `__getattr__` 가 읽기 호환. 주기 구동은 prj3#Issue537 로 schedule.yml 에 이관됐다(hooks/schedule.sh).
def persist_pids() -> None:
    """Issue63: pids dict(runner PID 등록분)를 pids.json 에 atomic flush.
    종전 sessions 만 영속되고 pids 가 휘발 → 서버 재시작 시 복원 세션의 /control 이
    전부 'pid not registered' 403. pids 도 영속하여 종료 신호 처리를 복원한다."""
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with pids_lock:
            snap = {h: sorted(s) for h, s in pids.items() if s}
        tmp = PIDS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, PIDS_FILE)
    except Exception as e:
        log(f"persist_pids failed: {e}")


def load_pids() -> None:
    """Issue63: 재시작 시 pids.json 복원. 죽은 PID 는 로드 시점에 필터(zombie 차단)."""
    if not os.path.exists(PIDS_FILE):
        return
    try:
        with open(PIDS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        restored = dropped = 0
        with pids_lock:
            for h, plist in (data or {}).items():
                alive = set()
                for p in plist:
                    try:
                        p = int(p)
                    except (TypeError, ValueError):
                        continue
                    if _pid_alive(p):
                        alive.add(p)
                    else:
                        dropped += 1
                if alive:
                    pids[h] = alive
                    restored += len(alive)
        log(f"restored {restored} pids from {PIDS_FILE} (dropped {dropped} dead)")
    except Exception as e:
        log(f"load_pids failed: {e}")


def _dash_runner_state(entry: dict):
    """Issue63: dashboard 세션 content(JSON 문자열)에서 runner pid 와 status 추출.
    반환 (pid|None, status|None). content_type != dashboard 또는 파싱 실패 시 (None, None).
    세션 liveness 를 runner 실제 생존에 종속시키기 위한 단일 파서."""
    if entry.get("content_type") != "dashboard":
        return None, None
    content = entry.get("content")
    if not isinstance(content, str) or not content:
        return None, None
    try:
        d = json.loads(content)
    except Exception:
        return None, None
    if not isinstance(d, dict):
        return None, None
    pid = d.get("pid")
    try:
        pid = int(pid) if pid is not None else None
    except (TypeError, ValueError):
        pid = None
    status = d.get("status")
    return pid, (status if isinstance(status, str) else None)


def _session_runner_pids(h: str) -> set:
    """Issue64: cwd_hash h 의 dashboard 세션 data content 에 기록된 runner pid 집합.
    runner 는 매 iter 자기 pid 를 data content 에 써넣으므로, /register-pid(1회성 +
    pids.json 휘발 가능)보다 신뢰도 높은 authoritative 신호다. /control 의 등록
    게이트 fallback 으로 사용 — 레지스트리 누락 시에도 종료 신호 전달 보장."""
    found = set()
    with sessions_lock:
        snap = list(sessions.items())
    for (sh, _sid), entry in snap:
        if sh != h:
            continue
        d_pid, _ = _dash_runner_state(entry)
        if d_pid is not None:
            found.add(d_pid)
    return found


def determine_mode(content_type: str) -> str:
    """Issue17 Phase 1: 모드 판정 단일 진입점. Phase 1 은 'A' 만 실제 렌더."""
    if content_type == "form":
        return "B"
    if content_type == "dashboard":
        return "C"
    return "A"


# Issue30: validate_dashboard + DASH_WIDGET_TYPES → validators.py


# validate·get_cwd_param·get_token_param — Issue698 C0: hub_core 로 이동(상단 재노출)


def path_within_serve_roots(abs_path: str, cwd_real: str) -> bool:
    """/view·/data confinement: cwd 하위 또는 서버 소유 TMP_OUT_DIR flat 파일 허용.

    dashboard agent 가 htm 폴더 부재 시 dash/html 산출물을 TMP_OUT_DIR(/tmp/___pm)
    평면에 떨굼(Issue39). dash-registry 의 cwd 는 프로젝트 cwd 라 cwd-confinement
    만으로는 'path outside cwd' 403 발생. TMP_OUT_DIR flat 파일은 서버 소유
    namespace 이므로 예외 허용. subdir(claude-htm-server/inbox) 은 제외."""
    if abs_path == cwd_real or abs_path.startswith(cwd_real + os.sep):
        return True
    tmp_real = os.path.realpath(TMP_OUT_DIR)
    return os.path.dirname(abs_path) == tmp_real


# Issue393 path_is_sensitive·_SENSITIVE_* — Issue698 C0: hub_core 로 이동(상단 재노출)


# sse_broadcast — Issue698 C0: hub_core 로 이동(상단 재노출)


def _mq_ack_submit(q, mid, action):
    """`/mq-ack` 의 접수 본체 → (inbox 파일, consumed, lock, lock_note). inbox 기록 실패는 OSError.
    Issue738_2: `/mq-decide` 의 start 접수도 같은 경로를 쓴다 — 접수·소비·고아 락 회수가 두 벌로 갈라지지 않게 한 곳에 둔다.
    ⚠️ 큐 파일을 직접 고치지 않는다 — 상태 전이는 tick 의 finalize() 단일 지점이 소유한다."""
    # 큐 소유 cwd — 공통 해석 mq.queue_owner_cwd() (env AOA_MQ_CWD → MQ_DIR 세 단계 위). tick 이 register 하는 cwd 와 같다.
    owner = mq.queue_owner_cwd()
    inbox = os.path.join(INBOX_ROOT, cwd_hash(owner), "aoa-mq")
    os.makedirs(inbox, exist_ok=True)
    fp = os.path.join(inbox, "%d-%s.json" % (int(time.time() * 1000), mid))
    with open(fp, "w", encoding="utf-8") as fh:
        json.dump([{"question": q, "answers": [action]}], fh, ensure_ascii=False)
    # Issue423: 접수 직후 consume 단계만 동기로 태운다.
    #   종전엔 정규 tick(5분 주기 · 1회 약 3분)이 소비할 때까지 목록이 그대로여서
    #   "눌렀는데 아무 일도 안 일어난다" 로 보였다. `--consume-only` 는 상태 전이
    #   로직을 복제하지 않고 **같은 consume_inbox() 를 태우므로** 소유는 tick 하나다.
    #   실측 1.6s — HTTP 요청 안에서 기다릴 수 있는 범위다. 실패해도 접수는 이미
    #   끝났으므로 200 을 유지하고 `consumed:false` 로만 알린다(정규 tick 이 뒤에 소비).
    #   timeout 8s 인 이유: 정규 tick(약 3분)이 돌고 있으면 mkdir 락에서 대기하는데,
    #   그 경우 더 기다려도 어차피 못 잡는다. 빨리 포기하고 "접수됨" 으로 답하는 편이
    #   낫다 — 실제로 정규 tick 중 클릭하니 버튼이 멈춘 채로 남았다(2026-08-30 실측).
    # Issue502: kill 방식과 고아 락 회수는 _mq_run_tick_consume() 이 소유한다.
    consumed, lock_note, tick_pid = _mq_run_tick_consume(fp, timeout=8)
    # Issue502: 소비하지 못했으면 **왜 못 했는지**를 함께 돌려준다. 종전엔 무조건
    #   "다음 tick 이 소비한다" 고 단정했는데, 락이 고아면 그 약속은 30분간 지켜지지
    #   않는다. 지키지 못할 말을 UI 가 하지 않도록 사실(락 상태)을 실어 보낸다.
    lock = {} if consumed else _mq_lock_state(tick_pid)
    # Issue502: 고아를 **감지만 하고 두면** 이 클릭도 다음 클릭도 똑같이 막힌다 —
    #   사용자는 원인도 모른 채 30분을 기다리게 된다. 그 자리에서 걷고 한 번만 더
    #   태운다. 재시도가 1회인 것은, 걷은 뒤에도 안 되면 원인이 락이 아니기 때문이다.
    if (not consumed) and lock.get("held") and lock.get("alive") is False:
        lock_note = _mq_reap_orphan_lock(tick_pid)
        if lock_note.startswith("고아 락 제거됨"):
            consumed, note2, tick_pid = _mq_run_tick_consume(fp, timeout=8)
            lock = {} if consumed else _mq_lock_state(tick_pid)
            if note2:
                lock_note += " · " + note2
    return fp, consumed, lock, lock_note


class Handler(BaseHTTPRequestHandler):
    server_version = "PmHTMServer/1.0"

    def log_message(self, fmt, *args):
        pass

    def _acao(self) -> str:
        # 요청 Origin 을 반향: file://(Origin: null)·host-1.local·127.0.0.1 모두 매칭.
        # 과거 "null" 하드코딩은 host-1.local:9876 로 페이지를 열면 origin 불일치 →
        # 브라우저 CORS 차단("Failed to fetch") 유발 (Simple Browser/htm-doc 경로).
        return self.headers.get("Origin") or "null"

    # Issue616_1 — 주소창으로 들어온 사람에게 raw JSON 대신 안내 화면을 준다.
    #   판정은 Accept 에 text/html 이 있는지 — 브라우저 내비게이션은 text/html 을 보내고,
    #   fetch()/curl 은 */* 라 기존 JSON 소비처는 영향이 없다.
    _API_GUIDE_PATHS = {"/boards": "boards", "/projects-list": "projects", "/job-catalog": "catalog"}
    _HUMAN_ERR_PREFIXES = ("/md-doc", "/htm-doc")

    def _wants_html(self) -> bool:
        hdrs = getattr(self, "headers", None)
        try:
            accept = (hdrs.get("Accept") or "") if hdrs is not None else ""
        except Exception:
            return False
        return "text/html" in accept.lower()

    def _human_page(self, status: int, title: str, lines, back_label: str):
        """안내·오류 공용 사람용 페이지 (hub 복귀 링크 포함, 라이트/다크 자동)."""
        body_html = "".join("<p>%s</p>" % html.escape(ln) for ln in lines)
        page = (
            "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<link rel=\"icon\" href=\"/fpm-icon.png\"><title>%s</title><style>"
            "body{font-family:system-ui,sans-serif;max-width:640px;margin:3rem auto;padding:0 1rem;"
            "line-height:1.6;color:#222;background:#fff}"
            "@media(prefers-color-scheme:dark){body{color:#ddd;background:#1b1b1f}a{color:#8ab4f8}}"
            "h1{font-size:1.25rem}code{background:rgba(127,127,127,.2);padding:.1em .35em;border-radius:4px}"
            "</style></head><body><h1>%s</h1>%s<p><a href=\"/hub\">%s</a></p></body></html>"
            % (html.escape(title), html.escape(title), body_html, html.escape(back_label))
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(page)

    def _ui_lang(self) -> str:
        try:
            return i18n.norm_lang(_load_hub_setting().get("language"))
        except Exception:
            return i18n.DEFAULT_LANG

    def _serve_api_guide(self, path: str) -> bool:
        """Issue616_1: 사람용이 아닌 JSON 엔드포인트를 브라우저로 열면 안내 페이지. 서빙했으면 True."""
        key = self._API_GUIDE_PATHS.get(path)
        if not key or not self._wants_html():
            return False
        lang = self._ui_lang()
        self._human_page(200, i18n.t("apiGuide.title", lang),
                         [i18n.t("apiGuide.%s" % key, lang), i18n.t("apiGuide.common", lang)],
                         i18n.t("apiGuide.back", lang))
        return True

    def _send_json(self, status: int, body: dict, extra_headers: dict = None):
        # Issue616_1: 문서 라우트 오류를 브라우저가 열었으면 사람용 오류 화면
        _p = getattr(self, "path", "") or ""
        if (status >= 400 and _p.startswith(self._HUMAN_ERR_PREFIXES) and self._wants_html()):
            lang = self._ui_lang()
            self._human_page(status, i18n.t("docError.title", lang),
                             [str((body or {}).get("error") or ""), i18n.t("docError.hint", lang)],
                             i18n.t("docError.back", lang))
            return
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        payload, _enc = _maybe_gzip(payload, self.headers.get("Accept-Encoding", ""))   # Issue616_9
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if _enc:
            self.send_header("Content-Encoding", _enc)
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", self._acao())
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        for _k, _v in (extra_headers or {}).items():
            self.send_header(_k, _v)
        self.end_headers()
        self.wfile.write(payload)

    def _send_json_etag(self, status: int, body: dict):
        """ETag/304 단일 지점 (prj1#Issue663_11_2, data-contract §7) — fbot-map v2 계열 응답 전용.
        같으면 304(빈 본문)이라 30초 폴링 대부분이 빈 응답이 된다. 서버는 매번 파생하므로 줄이는 것은 전송량이다."""
        etag = fbot_map_v2.etag_of(body)
        hdrs = {"ETag": etag, "Cache-Control": "no-cache"}
        if status == 200 and fbot_map_v2.etag_matches(self.headers.get("If-None-Match", ""), etag):
            self.send_response(304)
            for k, v in hdrs.items():
                self.send_header(k, v)
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Access-Control-Allow-Origin", self._acao())
            self.end_headers()
            return
        self._send_json(status, body, extra_headers=hdrs)

    def _deny_ip(self):
        """source-IP 게이트 거부 응답. Issue332: allowlist 적재 미완이면 '차단'이 아니라
        '준비 중' 이므로 403 대신 503 + Retry-After 로 응답 — 오진(차단당했다) 차단."""
        if not ALLOWLIST_READY:
            payload = json.dumps({"error": "allowlist not ready", "retry_after": 2},
                                 ensure_ascii=False).encode("utf-8")
            self.send_response(503)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Retry-After", "2")
            self.send_header("Access-Control-Allow-Origin", self._acao())
            self.end_headers()
            self.wfile.write(payload)
            return
        self._send_json(403, {"error": "ip not allowed"})

    def _host_gate(self) -> bool:
        """Issue379: 수신 이름 게이트. 통과=True, 거부 시 421 응답까지 마치고 False.
        421 Misdirected Request = "이 서버는 그 이름에 대한 권한이 없다"(RFC 7540 9.1.2)."""
        ip = self.client_address[0] if self.client_address else ""
        if _host_allowed(self.headers.get("Host", ""), ip):
            return True
        self._send_json(421, {"error": "host not allowed"})
        return False

    def do_OPTIONS(self):
        # Issue379: preflight 도 게이트 대상 — 여기서 막으면 브라우저가 본 요청을 아예 안 보낸다.
        if not self._host_gate():
            return
        self._send_json(204, {})

    # Issue698 U0-b: do_GET 인라인 라우트 4종을 메서드로 뺐다 — 본문·응답·헤더는 그대로, do_GET 분기 순서 보존.
    def _handle_root(self, parsed):
        # Issue213: hub-internal 모드면 쉘(/hub-shell)로, 아니면 종전 /hub 로.
        #   standalone /hub 진입은 _handle_hub guard 가 어차피 쉘로 302 하지만,
        #   루트는 여기서 직접 분기해 불필요한 더블 302 를 줄인다.
        dest = "/hub-shell" if _load_hub_setting().get("render_tab_mode") == "hub-internal" else "/hub"
        self.send_response(302)
        self.send_header("Location", dest)
        self.end_headers()

    def _handle_editor_icon(self, parsed):
        name = os.path.basename(parsed.path)[:-4] if parsed.path.endswith(".png") else ""
        icon = _editor_icon_file(name)
        if not icon:
            self._send_json(404, {"error": "icon unavailable"})
            return
        try:
            data = open(icon, "rb").read()
        except OSError:
            self._send_json(404, {"error": "icon unreadable"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    def _handle_fpm_icon(self, parsed):
        _emoji, _hue, _sname = _self_server_badge()
        if _emoji:
            svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                   '<text x="50" y="54" font-size="82" text-anchor="middle"'
                   ' dominant-baseline="central">%s</text></svg>' % _emoji)
            data = svg.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(data)
            return
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fpm-icon.png")
        try:
            with open(icon_path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            self._send_json(404, {"error": "icon not found"})

    def _handle_healthz(self, parsed):
        with projects_lock:
            pc = len(projects)
        with pids_lock:
            rp = sum(len(s) for s in pids.values())
        # Issue425: `advertise_url` — 이 hub 를 **외부 기기에서 열 수 있는 주소**.
        #   소비자(daily-digest 등)가 링크를 만들 때 호스트를 하드코딩하지 않게 한다.
        #   hub 가 자기 공개 주소를 아는 유일한 주체다 — 설정 파일 경로는 머신마다
        #   다르고(jm4 `___pm/data/`, fg1 `fpm/data/`), 소비자가 그걸 찾아 헤매면
        #   머신마다 다른 코드가 생긴다.
        #   ⚠️ `advertise_host` 미설정이면 **null 이다** — 빈 문자열이나 localhost 로
        #   때우지 않는다. fg1 이 실제로 미설정 + `bind_host: 127.0.0.1`(루프백 전용)
        #   이라, 여기서 그럴듯한 값을 지어내면 **열리지 않는 링크를 폰으로 보낸다**.
        #   null 을 받은 소비자는 링크 대신 로컬 안내로 폴백해야 한다.
        _adv = str((_load_hub_setting() or {}).get("advertise_host") or "").strip()
        # Issue522: 부분 bind 실패를 외부 감시가 잡을 수 있게 실측 목록을 노출한다.
        #   status 는 "ok" 유지(루프백은 살아 있다) — 판정은 bind_failed 로 한다.
        with BIND_STATE_LOCK:
            _bound_now = list(BOUND_HOSTS)
            _failed_now = sorted(BIND_FAILED)
        self._send_json(200, {
            "bound_hosts": _bound_now,
            "bind_failed": _failed_now,
            "status": "ok",
            "pid": os.getpid(),
            "port": PORT,
            "uptime": int(time.time() - start_ts),
            "projects": pc,
            "registered_pids": rp,
            "advertise_host": _adv or None,
            "advertise_url": ("http://%s:%d" % (_adv, PORT)) if _adv else None,
        })

    def do_GET(self):
        # Issue141: 전역 source-IP 게이트. 기본(127.0.0.1 bind)에선 루프백만 도달 →
        # 항상 통과. 개방 모드(HTM_SERVER_HOST)에선 비-allowlist IP 를 여기서 차단
        # → 토큰 노출 GET(/boards, /hub)·SSE 까지 일괄 보호.
        if not _ip_allowed(self.client_address[0] if self.client_address else ""):
            self._deny_ip()
            return
        # Issue379: 수신 이름 게이트(위 게이트의 짝). src 가 루프백인 DNS rebinding 은
        # _ip_allowed 를 통과하므로 여기서 이름으로 막는다.
        if not self._host_gate():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._handle_root(parsed)
            return
        # Issue182: fPm 프로젝트 아이콘 서빙 (favicon + 헤더 브랜딩 공용)
        # Issue253: 배지 서버(Servers.md 이모지 등록)는 이모지 SVG 서빙 — favicon·문서
        #   헤더 hub-link 가 전부 이 경로를 참조하므로 단일 지점에서 서버 아이콘으로 전환.
        #   브라우저는 확장자가 아닌 Content-Type 으로 렌더하므로 .png 경로에 SVG 허용.
        # Issue327: 에디터 아이콘 — /editor-icon/<vscode|zed>.png.
        #   앱 번들 .icns 에서 런타임 추출·캐시(타사 로고 repo 미커밋). 없으면 404 → JS 가 emoji 폴백.
        if parsed.path.startswith("/editor-icon/"):
            self._handle_editor_icon(parsed)
            return
        if parsed.path == "/fpm-icon.png":
            self._handle_fpm_icon(parsed)
            return
        # prj1#Issue663_11_4: fbot-map 화면 자산(CSS·JS) — 화이트리스트 3개만. 셸(index.html)은 /fbot-map?ui=2 라우트로만 나간다.
        if parsed.path.startswith("/assets/fbot-map/"):
            self._handle_fbot_map_asset(parsed.path)
            return
        # Issue228: vendored QR 라이브러리 서빙 (오프라인 — 런타임 외부 의존 0)
        if parsed.path == "/assets/qrcode.min.js":
            js_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "qrcode.min.js")
            try:
                with open(js_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                self._send_json(404, {"error": "asset not found"})
            return
        # Issue228: 모바일 접속 QR 페이지 (반응형). LAN 접속 URL 의 QR 을 vendored JS 로 렌더.
        if parsed.path == "/qr":
            self._handle_qr(parsed)
            return
        if parsed.path == "/healthz":
            self._handle_healthz(parsed)
            return
        if parsed.path == "/ob":
            self._handle_ob_open(parsed)
            return
        if parsed.path == "/events":
            self._handle_sse(parsed)
            return
        if parsed.path == "/data":
            self._handle_data(parsed)
            return
        if parsed.path == "/view":
            self._handle_view(parsed)
            return
        if parsed.path == "/htm-doc":
            self._handle_htm_doc(parsed)
            return
        if parsed.path == "/md-doc":
            self._handle_md_doc(parsed)
            return
        # Issue356_1: 훅이 라이브 뷰 URL 을 조립하기 위한 조회 진입점
        if parsed.path == "/live-url":
            self._handle_live_url(parsed)
            return
        # Issue532: opener(fpm-browser-open.sh)가 md-doc 탭을 열기 전에 묻는 단일 판정 지점
        if parsed.path == "/live-route":
            client_ip = self.client_address[0] if self.client_address else ""
            if not _ip_allowed(client_ip):
                self._send_json(403, {"error": "localhost only"})
                return
            url = (parse_qs(parsed.query).get("url") or [""])[0]
            self._send_json(200, Handler._live_route(url))
            return
        # Issue255: htm 문서 상대 리소스(이미지) serve
        if parsed.path == "/htm-res":
            self._handle_htm_res(parsed)
            return
        # Issue284: 프로젝트 이슈맵(Issue_map.htm) serve — cwd 로 서버측 경로 재계산
        if parsed.path == "/issue-map":
            self._handle_issue_map(parsed)
            return
        # Issue293: 프로젝트 트리 맵(Projects_map.htm) serve — 경로는 REPO_ROOT 고정
        if parsed.path == "/projects-map":
            self._handle_projects_map(parsed)
            return
        if parsed.path == "/projects-map/groups":          # Issue631
            st, payload = projects_map_groups_read()
            self._send_json(st, payload)
            return
        # Issue472: 아이덴티티 카드뷰(Identity_map.htm) serve — 경로는 REPO_ROOT 고정
        if parsed.path == "/identity":
            self._handle_identity(parsed)
            return
        # Issue402: 핀봇 조직도 — 파일 산출물 없이 registry.db 직독 실시간 생성
        if parsed.path == "/fbot-map.json":          # prj3#Issue569 — 보드 데이터 API
            self._handle_fbot_map_json(parsed)
            return
        if (self._FBOT_REVIEW_ROUTE.match(parsed.path) or parsed.path in ("/fbot-map/reviews.json", "/fbot-map/review-session.json")):   # prj1#Issue663_11_3
            self._handle_fbot_review(parsed, "GET")
            return
        if parsed.path.startswith("/fbot-map/"):      # prj1#Issue663_11_2 — v2 서브 엔드포인트
            self._handle_fbot_map_sub(parsed)
            return
        if parsed.path == "/fbot-map":
            self._handle_fbot_map(parsed)
            return
        # Issue294: 맵 노드 클릭 → VSCode 열기 브리지 (GET, prj 번호만 받음)
        if parsed.path == "/open-prj":
            self._handle_open_prj(parsed)
            return
        # Issue722: md-doc 로컬 링크 → 소속 프로젝트 에디터 창에서 열기 (GET 브리지 · 204)
        if parsed.path == "/open-local":
            self._handle_open_local(parsed)
            return
        if parsed.path == "/boards":
            if self._serve_api_guide(parsed.path):
                return
            self._handle_dashboards(parsed)
            return
        if parsed.path == "/api/file-stat":
            self._handle_file_stat(parsed)
            return
        if parsed.path == "/api/settings":
            self._handle_get_settings(parsed)
            return
        if parsed.path == "/api/i18n":
            # Issue169 Stage8: 클라이언트 JS i18n 사전 (lang= 쿼리, en merge)
            qs = parse_qs(parsed.query or "")
            lang = i18n.norm_lang((qs.get("lang") or [""])[0])
            self._send_json(200, {"lang": lang, "dict": i18n.merged(lang)})
            return
        if parsed.path == "/hub":
            self._handle_hub(parsed)
            return
        # Issue194: hub 내부 탭 쉘 + 전용 SSE 채널
        if parsed.path == "/hub-shell":
            self._handle_hub_shell(parsed)
            return
        if parsed.path == "/hub-events":
            self._handle_hub_events(parsed)
            return
        # Issue673: 대시보드 인페이지 질문 모달 — SSE 구독·모달 iframe 폼 페이지(ask_inpage_modal off 면 404)
        if parsed.path == "/ask-dash-events":
            self._handle_ask_dash_events(parsed)
            return
        if parsed.path == "/ask-form":
            self._handle_ask_form(parsed)
            return
        if parsed.path == "/fbot-prj-lead":              # Issue658 — 프로젝트 행 «요청 보내기» 수신 팀장 조회
            self._handle_fbot_prj_lead(parsed)
            return
        if parsed.path == "/projects-list":
            if self._serve_api_guide(parsed.path):
                return
            self._send_json(200, {"projects": _projects_list_with_htm()})
            return
        # Issue420: aoa-mq 전용 관리 페이지 + 데이터
        if parsed.path == "/mq":
            self._handle_mq_page(parsed)
            return
        if parsed.path == "/mq-data":
            self._send_json(200, _mq_collect())
            return
        if parsed.path == "/mq-doc":                 # Issue565 — mq 1건 문서 뷰(md-doc 셸)
            self._handle_mq_doc(parsed)
            return
        if parsed.path == "/schedule-data":          # prj3#Issue570
            self._send_json(200, _schedule_collect())
            return
        if parsed.path == "/topics-data":            # Issue726 — 📡 토픽 구독 등록부(엔진 JSON 그대로 + prj 엣지)
            self._send_json(200, topics_collect())
            return
        if parsed.path == "/cloud-routines":         # Issue725 — ☁️ Cloud 루틴 스냅샷(읽기 전용 GET)
            self._send_json(200, _cloud_routines_collect())
            return
        if parsed.path == "/sched-log":              # Issue580 — 잡 실행 결과(로그) 뷰
            self._handle_sched_log(parsed)
            return
        if parsed.path == "/sched-result":           # Issue593 — 잡 최신 결과 문서 뷰
            self._handle_sched_result(parsed)
            return
        if parsed.path == "/job-catalog":            # prj3#Issue691 — 스텝 자동완성·cwd 드롭다운
            if self._serve_api_guide(parsed.path):
                return
            self._send_json(200, _schedule_catalog())
            return
        # Issue66: GET /issue?prj=N&id=M — Issue.md 섹션 html 반환
        if parsed.path == "/issue":
            self._handle_issue(parsed)
            return
        # Issue17 Phase 1: /s/{cwd_hash}/{sid}[/data]
        if parsed.path.startswith("/s/"):
            self._handle_session_get(parsed)
            return
        # Issue29 Phase 6: /preview/{cwd_hash}/{pid}[/data]
        if parsed.path.startswith("/preview/"):
            self._handle_preview_get(parsed)
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        # Issue141: 전역 source-IP 게이트 (do_GET 대칭).
        if not _ip_allowed(self.client_address[0] if self.client_address else ""):
            self._deny_ip()
            return
        # Issue379: 수신 이름 게이트 (do_GET 대칭). 쓰기 API 가 rebinding 의 실제 표적이다.
        if not self._host_gate():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/register":
            self._handle_register(parsed)
            return
        if parsed.path == "/register-pid":
            self._handle_register_pid(parsed)
            return
        if parsed.path == "/control":
            self._handle_control(parsed)
            return
        if parsed.path == "/answer":
            self._handle_answer(parsed)
            return
        # Issue420: aoa-mq 처리 접수 (inbox 계약 재사용 — tick 이 소비)
        if parsed.path == "/mq-progress":                # Issue568 — 대기·재개·사람 몫 승인
            self._handle_mq_progress(parsed)
            return
        if parsed.path == "/mq-ack":
            self._handle_mq_ack(parsed)
            return
        if parsed.path == "/mq-ack-batch":               # Issue703 — 일괄 처리(항목별 inbox · consume 1회)
            self._handle_mq_ack_batch(parsed)
            return
        if parsed.path == "/mq-decide":                  # Issue738_2 — [컨펌] 결정 버튼(localhost only · decide helper 호출)
            self._handle_mq_decide(parsed)
            return
        if parsed.path == "/mq-decision-form":           # Issue738_4 — 결정 묶음 폼 렌더러(localhost only)
            self._handle_mq_decision_form(parsed)
            return
        if parsed.path == "/notify":
            self._handle_notify(parsed)
            return
        if parsed.path == "/clear-done":
            self._handle_clear_done(parsed)
            return
        # Issue394: 프로젝트 토큰 회전 (유출 의심 시 즉시 무효화)
        if parsed.path == "/token-rotate":
            self._handle_token_rotate(parsed)
            return
        if parsed.path == "/kill-empty-live":
            self._handle_kill_empty_live(parsed)
            return
        # Issue331: zed orphan 리퍼 수동 트리거 (주기 스레드와 동일 판정)
        if parsed.path == "/reap-orphan-live":
            self._handle_reap_orphan_live(parsed)
            return
        if parsed.path == "/clear-htm-docs":
            self._handle_clear_htm_docs(parsed)
            return
        if parsed.path == "/unregister-doc":
            self._handle_unregister_doc(parsed)
            return
        # Issue41: hub registry — 생산자 등록 / 수동 디스크 재스캔
        if parsed.path == "/register-doc":
            self._handle_register_doc(parsed)
            return
        # Issue452: `..ask` 폼 조각 등록 — a(맥락) 문서 serve 시 모달로 얹는다
        if parsed.path == "/ask-register":
            self._handle_ask_register(parsed)
            return
        # Issue673: 대시보드 탭 가시성 보고(ask_inpage_modal off 면 404)
        if parsed.path == "/ask-dash-visible":
            self._handle_ask_dash_visible(parsed)
            return
        # Issue194: hub 쉘 단일 창 리스 인계
        if parsed.path == "/hub-claim":
            self._handle_hub_claim(parsed)
            return
        if parsed.path == "/hub-rescan":
            self._handle_hub_rescan(parsed)
            return
        # Issue42: hub 활동 피드 — hook 이벤트 수신 / 프로젝트 VSCode 열기
        if parsed.path == "/hook-event":
            self._handle_hook_event(parsed)
            return
        if parsed.path == "/feed-clear":
            self._handle_feed_clear(parsed)
            return
        if parsed.path == "/open-project":
            self._handle_open_project(parsed)
            return
        if parsed.path == "/open-session":
            self._handle_open_session(parsed)
            return
        if parsed.path == "/open-simple-browser":
            self._handle_open_simple_browser(parsed)
            return
        if self._FBOT_REVIEW_ROUTE.match(parsed.path):    # prj1#Issue663_11_3 — 승인·반려·재배분 쓰기 전 검사
            self._handle_fbot_review(parsed, "POST")
            return
        if parsed.path == "/fbot-dispatch-close":
            self._handle_fbot_dispatch_close(parsed)
            return
        if parsed.path == "/fbot-org-disband":         # prj3#Issue689 — 보드 팀 해산·복원 버튼
            self._handle_fbot_org_disband(parsed)
            return
        if parsed.path == "/fbot-event":                 # prj3#Issue575 — 봇 이벤트 → SSE
            self._handle_fbot_event(parsed)
            return
        if parsed.path == "/fbot-inbox-send":            # prj3#Issue576 — 카드에서 매니저에게 요청
            self._handle_fbot_inbox_send(parsed)
            return
        if parsed.path == "/fbot-inbox-reply":           # Issue561 — 카드에서 봇 질문에 답한다(prj3#Issue749)
            self._handle_fbot_inbox_reply(parsed)
            return
        if parsed.path == "/fbot-mq-confirm":            # prj3#Issue580 — 승인 필요 액션을 mq [컨펌] 으로
            self._handle_fbot_mq_confirm(parsed)
            return
        if parsed.path == "/topics-write":                # Issue726 — 구독 추가(log·notify)·해지 → 엔진 CLI
            self._handle_topics_write(parsed)
            return
        if parsed.path == "/schedule-write":              # prj3#Issue579 — 스케줄 잡 등록·삭제·즉시실행
            self._handle_schedule_write(parsed)
            return
        if parsed.path == "/job-suggest":                 # prj3#Issue691 — 프롬프트 → 잡 후보(제안만)
            client_ip = self.client_address[0] if self.client_address else ""
            if not _ip_allowed(client_ip):
                self._send_json(403, {"error": "localhost only"}); return
            body, err = self._read_json_body()
            prompt = str((body or {}).get("prompt") or "").strip()
            if err or not prompt:
                self._send_json(400, {"error": err or "prompt 가 비었다"}); return
            self._send_json(200, _schedule_suggest(prompt[:2000]))
            return
        if parsed.path == "/htm-toggle":
            self._handle_htm_toggle(parsed)
            return
        if parsed.path == "/htm-toggle-all":
            self._handle_htm_toggle_all(parsed)
            return
        if parsed.path == "/open-projects-md":
            self._handle_open_projects_md(parsed)
            return
        # Issue503: 이슈맵 헤더 🔄 버튼 — 보고 있는 그 자리에서 재생성
        if parsed.path == "/issue-map/rebuild":
            self._handle_issue_map_rebuild(parsed)
            return
        # Issue398: projects-map note 박스 인라인 편집 저장
        if parsed.path == "/projects-map/note":
            self._handle_projects_map_note(parsed)
            return
        if parsed.path == "/projects-map/groups":          # Issue631
            self._handle_projects_map_groups(parsed)
            return
        if parsed.path == "/open-settings-yml":
            self._handle_open_settings_yml(parsed)
            return
        if parsed.path == "/api/settings":
            self._handle_post_settings(parsed)
            return
        # Issue17 Phase 1
        if parsed.path == "/session/register":
            self._handle_session_register(parsed)
            return
        if parsed.path == "/session/update":
            self._handle_session_update(parsed)
            return
        # Issue29 Phase 6: preview endpoint (validate-only, no persist/broadcast)
        if parsed.path == "/session/preview":
            self._handle_session_preview(parsed)
            return
        # Issue132: live 카드 수동 dismiss (프로세스 kill 아님 — sessions entry 만 제거)
        if parsed.path == "/session/dismiss":
            self._handle_session_dismiss(parsed)
            return
        # Issue18 Phase 2: /s/{cwd_hash}/{sid}/answer
        if parsed.path.startswith("/s/") and parsed.path.endswith("/answer"):
            self._handle_session_answer(parsed)
            return
        # Issue24 Phase 3: /s/{cwd_hash}/{sid}/action (widget notify action inbox)
        if parsed.path.startswith("/s/") and parsed.path.endswith("/action"):
            self._handle_session_action(parsed)
            return
        # Issue356_1: /s/{cwd_hash}/{sid}/degrade — 라이브 탭 열화 강등 통보
        # Issue532: /s/{cwd_hash}/{sid}/bye — 라이브 탭 닫힘(pagehide beacon). 인가는 degrade 와 동일
        if parsed.path.startswith("/s/") and (parsed.path.endswith("/degrade")
                                               or parsed.path.endswith("/bye")):
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 4:
                cwd_h, sid_raw = parts[1], parts[2]
                sid = "".join(c for c in sid_raw if c.isalnum() or c in "-_")
                with projects_lock:
                    p = projects.get(cwd_h)
                token = get_token_param(parsed)
                if (p and sid == sid_raw and token
                        and hmac.compare_digest(p.get("token", ""), token)):
                    if parsed.path.endswith("/bye"):
                        mailbox.mark_closed(cwd_h, sid)
                        log(f"POST /s/{cwd_h}/{sid}/bye — 라이브 탭 닫힘")
                        self._send_json(200, {"status": "ok"})
                    else:
                        self._handle_session_degrade(parsed, cwd_h, sid)
                    return
            self._send_json(401, {"error": "invalid session or token"})
            return
        self._send_json(404, {"error": "not found"})

    def _handle_register(self, parsed):
        cwd = get_cwd_param(parsed)
        if not cwd or not os.path.isabs(cwd):
            self._send_json(400, {"error": "missing or non-absolute cwd"})
            return
        h, token, new, meta = _register_project(cwd)
        inbox = f"{INBOX_ROOT}/{h}"
        return self._send_json(200, {
            "cwd_hash": h,
            "token": token,
            "inbox": inbox,
            "name": meta["name"],
            "color": meta["color"],
            "port": PORT,
            "new": new,
        })

    def _handle_token_rotate(self, parsed):
        """Issue394: 프로젝트 토큰 회전. `?cwd=<abs>` 1건, `?all=1` 전량.

        토큰은 `cwd` 단위 장수명 고정값이라(Issue392 판정) **무효화 수단이 없었다** —
        유일한 방법이 `/hub reset`(전량 wipe + 재기동)이었고, 그건 SSE·dashboard 를
        전부 끊는다. 회전 하나 하자고 서버를 내리게 만들면 아무도 회전하지 않는다.

        여기서는 메모리 엔트리만 지우고 flush 한다 — 다음 `POST /register` 가 새 uuid 를
        민팅하므로 **재기동이 필요 없다**. 비용은 그 프로젝트의 열린 탭이 401 이 되는 것뿐이고,
        다시 렌더하면 복구된다.

        127.0.0.1 trust — 구 토큰을 인증에 요구하지 않는다. 요구하면 *"토큰을 잃어버렸다·
        유출됐다"* 는 정작 필요한 상황에서 못 쓴다(자물쇠를 여는 데 잃어버린 열쇠를 요구하는 꼴).
        `/clear-done`·`/feed-clear` 와 같은 등급이다."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        qs = parse_qs(parsed.query)
        rotate_all = (qs.get("all", ["0"])[0] or "0").lower() in ("1", "true", "yes")
        cwd = get_cwd_param(parsed)
        if not rotate_all and (not cwd or not os.path.isabs(cwd)):
            self._send_json(400, {"error": "missing or non-absolute cwd (or pass all=1)"})
            return
        with projects_lock:
            if rotate_all:
                targets = list(projects.keys())
            else:
                h = cwd_hash(cwd)
                p = projects.get(h)
                targets = [h] if p and p.get("cwd") == cwd else []
            rotated = [{"cwd_hash": t, "cwd": projects[t].get("cwd"),
                        "name": projects[t].get("name")} for t in targets]
            for t in targets:
                del projects[t]
        persist_tokens()
        log(f"POST /token-rotate — invalidated {len(rotated)} project token(s) "
            f"(all={rotate_all}); next /register mints fresh")
        self._send_json(200, {
            "status": "ok",
            "rotated_count": len(rotated),
            "rotated": rotated,
            "note": "다음 /register 가 새 토큰을 발급한다. 열려 있던 탭은 401 — 다시 렌더하면 복구.",
        })

    def _handle_ask_dash_events(self, parsed):
        """GET /ask-dash-events — 대시보드 ask SSE. 본체는 ask.py (Issue673)."""
        ask.handle_dash_events(self, parsed)

    def _handle_ask_dash_visible(self, parsed):
        """POST /ask-dash-visible — 대시보드 탭 가시성 보고. 본체는 ask.py (Issue673)."""
        ask.handle_dash_visible(self, parsed)

    def _handle_ask_form(self, parsed):
        """GET /ask-form?id= — 대시보드 모달 iframe 이 여는 폼 페이지. 본체는 ask.py (Issue673)."""
        ask.handle_ask_form(self, parsed)

    def _handle_answer(self, parsed):
        """POST /answer — 본체는 ask.py (Issue701 U7)."""
        ask.handle_answer(self, parsed)

    def _handle_notify(self, parsed):
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length > 64 * 1024:
            self._send_json(400, {"error": "payload too large"})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except Exception:
            body = {}
        h = cwd_hash(cwd)
        sent = sse_broadcast(h, "reload", body)
        log(f"POST /notify — broadcast (hash={h}, file={body.get('file', body.get('path', '?'))}, clients={sent})")
        # Issue254: dash 산출물 auto-register — 생산자(runner)가 /register-doc 를 호출하지
        #   않는 사각(dash 는 htm 과 달리 자동 등록 경로 전무) 보강. notify 는 data 갱신마다
        #   발화하므로 이미 등록된 path 는 skip(매회 registry 재기록 금지).
        nfile = (body.get("file") or body.get("path") or "").strip()
        if nfile.endswith((".dash.yaml", ".dash.yml", ".dash.json")):
            self._auto_register_dash(cwd, nfile)
        self._send_json(200, {"status": "broadcast", "clients": sent})

    def _auto_register_dash(self, cwd: str, file_path: str):
        """Issue254: /notify 경유 dash 파일을 dash-registry 에 자동 등록.

        - 이미 등록된 path → no-op (notify heartbeat 마다 registry 재기록 방지)
        - DASH_CLEARED tombstone path → no-op (Issue54 의미 보존 — 자동 경로는 clear 를
          부활시키지 않는다. 해제는 생산자의 명시 /register-doc 전용)
        - serve-root confinement 는 /register-doc dash 분기와 동일 기준 (밖이면 skip —
          notify 본 기능(broadcast)은 이미 수행됐으므로 fail-soft)"""
        if not file_path.startswith("/"):
            file_path = os.path.join(cwd, file_path)
        path_real = os.path.realpath(os.path.expanduser(file_path))
        if not os.path.isfile(path_real):
            return
        if not path_within_serve_roots(path_real, os.path.realpath(cwd)):
            log(f"notify dash auto-register skip — outside serve-root: {path_real}")
            return
        with registry_lock:
            entries = load_registry(DASH_REGISTRY)
            if any(e.get("path") == path_real for e in entries):
                return
            if path_real in set(load_registry(DASH_CLEARED)):
                return
            meta = self._read_dash_file(path_real) or {}
            entries.append({
                "path": path_real, "cwd": cwd,
                "title": meta.get("title") or "",
                "registered_at": time.time(),
            })
            save_registry(DASH_REGISTRY, entries)
        log(f"notify dash auto-register — path={path_real} (registry={len(entries)})")

    def _read_dash_file(self, abs_path: str):
        """Issue41: 등록된 단일 dash 파일을 읽어 메타(mtime/title/status/progress/pid) 추출.
        파일 부재·접근 불가 시 None. 디렉토리 스캔 없이 등록 경로 1건만 접근.
        Issue45: mtime 불변 시 캐시된 파싱 결과 복사본 반환 (재read·재parse 생략)."""
        try:
            st = os.stat(abs_path)
        except OSError:
            return None
        cached = doc_cache_get(abs_path, st.st_mtime)
        if cached is not None:
            return dict(cached)  # 호출측이 path_display/view_url 등 mutate → 복사본 반환
        entry = {
            "path": abs_path,
            "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
            "mtime_ts": st.st_mtime,
            "title": None, "status": None, "progress": None, "pid": None, "worker_pid": None,
            # Issue403: runner 갱신 주기(초). 부재면 None → 기존 grace 상수 준용.
            "interval": None,
        }
        try:
            with open(abs_path, encoding="utf-8") as f:
                raw = f.read()
            if abs_path.endswith(".dash.json"):
                self._fill_dash_entry_from_dict(entry, json.loads(raw))
            else:
                parsed = self._parse_dash_yaml(raw)
                for k in ("title", "status", "pid", "worker_pid", "progress", "interval"):
                    if parsed.get(k) is not None:
                        entry[k] = parsed[k]
        except Exception as e:
            log(f"read_dash_file parse fail {abs_path}: {e}")
        doc_cache_put(abs_path, st.st_mtime, dict(entry))
        return entry

    def _scan_dashes(self, cwd: str) -> list:
        """Issue16_7 / Issue31: cwd 하위 htm 폴더에서 *.dash.{json,yaml,yml} 스캔.
        Issue41: 자동 hub 갱신 경로에서 제거됨 — /hub-rescan(수동 부트스트랩) 전용.
        Issue289: 단일 경로 대신 HTM_DIRS 전체를 훑는다(활성→아카이브). legacy 제거는 Issue463.
        yaml 은 stdlib 미지원이므로 dashboard.md 양식 한정 경량 파서 사용 (Issue31 (a))."""
        results = []
        pairs = []
        for htm_dir in _htm_dirs_for(cwd):
            if not os.path.isdir(htm_dir):
                continue
            try:
                names = sorted(os.listdir(htm_dir))
            except OSError:
                continue
            pairs.extend((htm_dir, n) for n in names)
        seen_names = set()
        for htm_dir, name in pairs:
            if not (name.endswith(".dash.json") or name.endswith(".dash.yaml") or name.endswith(".dash.yml")):
                continue
            if name in seen_names:  # 같은 파일명이 여러 경로에 있으면 우선순위 앞선 것만
                continue
            seen_names.add(name)
            abs_path = os.path.join(htm_dir, name)
            try:
                st = os.stat(abs_path)
            except OSError:
                continue
            mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
            entry = {"path": abs_path, "mtime": mtime, "title": None, "status": None, "progress": None, "pid": None, "worker_pid": None, "interval": None}
            try:
                with open(abs_path, encoding="utf-8") as f:
                    raw = f.read()
                if name.endswith(".dash.json"):
                    parsed = json.loads(raw)
                    self._fill_dash_entry_from_dict(entry, parsed)
                else:
                    parsed = self._parse_dash_yaml(raw)
                    # _parse_dash_yaml 은 이미 entry 와 동일 키 dict 반환
                    for k in ("title", "status", "pid", "worker_pid", "progress", "interval"):
                        if parsed.get(k) is not None:
                            entry[k] = parsed[k]
            except Exception as e:
                log(f"scan_dashes parse fail {abs_path}: {e}")
            results.append(entry)
        return results

    def _scan_tmp_dashes(self) -> list:
        """Issue39: `/tmp/___pm/*.dash.{json,yaml,yml}` 평면 스캔 (dashboard agent OUT_DIR=/tmp/___pm fallback 케이스).

        cwd 매핑 정보 없음 → 가상 프로젝트 카드로 hub 에 노출. view_url/stop 비활성 (token 없음)."""
        results = []
        tmp_dir = TMP_OUT_DIR   # Issue663_8: /tmp 리터럴은 Windows python 에서 C:\\tmp 라 등록(TMP_OUT_DIR)과 갈린다
        if not os.path.isdir(tmp_dir):
            return results
        try:
            entries = sorted(os.listdir(tmp_dir))
        except OSError:
            return results
        for name in entries:
            if not (name.endswith(".dash.json") or name.endswith(".dash.yaml") or name.endswith(".dash.yml")):
                continue
            abs_path = os.path.join(tmp_dir, name)
            if not os.path.isfile(abs_path):
                continue
            try:
                st = os.stat(abs_path)
            except OSError:
                continue
            mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
            entry = {"path": abs_path, "mtime": mtime, "title": None, "status": None, "progress": None, "pid": None, "worker_pid": None, "interval": None}
            try:
                with open(abs_path, encoding="utf-8") as f:
                    raw = f.read()
                if name.endswith(".dash.json"):
                    self._fill_dash_entry_from_dict(entry, json.loads(raw))
                else:
                    parsed = self._parse_dash_yaml(raw)
                    for k in ("title", "status", "pid", "worker_pid", "progress", "interval"):
                        if parsed.get(k) is not None:
                            entry[k] = parsed[k]
            except Exception as e:
                log(f"scan_tmp_dashes parse fail {abs_path}: {e}")
            results.append(entry)
        return results

    @staticmethod
    def _extract_html_title(abs_path: str) -> str:
        """Issue40: HTML head(앞 8KB)에서 <title> 텍스트 추출. 실패 시 빈 문자열.
        Issue353_1: `.md` 는 frontmatter `title:`/`name:` → 첫 헤딩 순으로 추출."""
        try:
            with open(abs_path, encoding="utf-8", errors="replace") as f:
                head = f.read(8192)
        except OSError:
            return ""
        if abs_path.endswith(".md"):
            m = re.match(r"(?s)\A---\n(.*?)\n---", head)
            if m:
                fm = re.search(r'(?m)^(?:title|name):\s*["\']?([^"\'\n]+)', m.group(1))
                if fm:
                    return fm.group(1).strip()
            h = re.search(r"(?m)^#{1,6}\s+(.+)$", head)
            return h.group(1).strip() if h else ""
        low = head.lower()
        i = low.find("<title>")
        if i < 0:
            return ""
        j = low.find("</title>", i)
        if j < 0:
            return ""
        return head[i + len("<title>"):j].strip()

    @staticmethod
    def _extract_html_summary(abs_path: str) -> str:
        """Issue70: HTML <body> 앞부분에서 script/style/태그를 제거한 첫 텍스트 발췌.
        htm-doc 카드 본문 2줄 요약용. 실패 시 빈 문자열.
        Issue353_1: `.md` 는 frontmatter·헤딩·코드펜스 라인을 제외한 첫 본문 발췌."""
        try:
            with open(abs_path, encoding="utf-8", errors="replace") as f:
                data = f.read(16384)
        except OSError:
            return ""
        if abs_path.endswith(".md"):
            body = re.sub(r"(?s)\A---\n.*?\n---\n?", "", data)
            lines = []
            for ln in body.splitlines():
                t = ln.strip()
                if not t or t.startswith(("#", "```", "---", "|", ">")):
                    continue
                lines.append(_md_inline_plain(t))
                if sum(len(x) for x in lines) > 200:
                    break
            return " ".join(lines)[:200]
        low = data.lower()
        bi = low.find("<body")
        if bi >= 0:
            gt = data.find(">", bi)
            body = data[gt + 1:] if gt >= 0 else data[bi:]
        else:
            body = data
        # script/style/head/header 블록 통째 제거 후 잔여 태그 제거
        body = re.sub(r"(?is)<(script|style|head|header)\b[^>]*>.*?</\1>", " ", body)
        text = re.sub(r"(?s)<[^>]+>", " ", body)
        for ent, ch in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"),
                        ("&gt;", ">"), ("&#39;", "'"), ("&quot;", '"')):
            text = text.replace(ent, ch)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:200]

    @staticmethod
    def _extract_html_sid(abs_path: str) -> str:
        """Issue169: htm 문서를 만든 세션 sid 추출. canonical 헤더의 세션 링크
        onclick(`sid:'<sid>'`) 또는 vscode URI(`open?session=<sid>`)에서 발췌.
        hub 카드 '🆚 세션' 버튼이 /open-session 으로 그 세션 탭을 포커스하게 함.
        전역 hook(register-doc) 의존 없이 파일 자체에서 회수. 실패 시 빈 문자열.
        Issue353_1: `.md` 는 frontmatter `sid:` 에서 회수(md 셸이 헤더 🆚 버튼 생성)."""
        try:
            with open(abs_path, encoding="utf-8", errors="replace") as f:
                data = f.read(65536)
        except OSError:
            return ""
        if abs_path.endswith(".md"):
            fm = re.match(r"(?s)\A---\n(.*?)\n---", data)
            if fm:
                ms = re.search(r'(?m)^sid:\s*["\']?([A-Za-z0-9_-]{1,128})',
                               fm.group(1))
                if ms:
                    return ms.group(1)
            return ""
        m = re.search(r"sid:'([A-Za-z0-9_-]{1,128})'", data)
        if not m:
            m = re.search(r"open\?session=([A-Za-z0-9_-]{1,128})", data)
        return m.group(1) if m else ""

    def _scan_htm_docs_in(self, directory: str, skip: set = None,
                          limit: int = 0) -> list:
        """Issue40: directory 에서 htm 스킬 단발 출력(구 claude-htm-*.html / 현행
        hub_htm_*.htm, Issue311) 스캔. 동반 .dash.{json,yaml,yml} 형제가 있는 파일은
        dashboard 산출물 → 제외.
        Issue55: skip set 의 path 는 후보에서 제외 — title 추출(파일 열람) 비용 회피.
        limit>0 이면 파일명 내 unixtime 최신순 N개만 stat+title 추출 (search_limit)."""
        results = []
        if not os.path.isdir(directory):
            return results
        try:
            entries = sorted(os.listdir(directory))
        except OSError:
            return results
        entry_set = set(entries)
        skip = skip or set()
        candidates = []
        for name in entries:
            stem = _htm_output_stem(name)
            if not stem:
                continue
            if any(f"{stem}.dash.{ext}" in entry_set for ext in ("json", "yaml", "yml")):
                continue
            abs_path = os.path.join(directory, name)
            if abs_path in skip:  # Issue55: tombstone — 재등록·title 추출 모두 skip
                continue
            candidates.append((name, abs_path))
        # Issue55: search_limit — 파일명 unixtime 최신 N개만 처리.
        # htm 누적 시 전수 stat + _extract_html_title(파일 열람) 폭주를 차단.
        if limit > 0 and len(candidates) > limit:
            def _name_ts(fname):
                m = re.search(r"(\d+)\.html$", fname)
                return int(m.group(1)) if m else 0
            candidates.sort(key=lambda c: _name_ts(c[0]), reverse=True)
            candidates = candidates[:limit]
        for name, abs_path in candidates:
            if not os.path.isfile(abs_path):
                continue
            try:
                st = os.stat(abs_path)
            except OSError:
                continue
            results.append({
                "path": abs_path,
                "name": name,
                "title": self._extract_html_title(abs_path) or name,
                "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                "mtime_ts": st.st_mtime,
            })
        return results

    def _scan_htm_docs(self, cwd: str, skip: set = None, limit: int = 0) -> list:
        """Issue40: 프로젝트 cwd 하위 htm 폴더의 htm 단발 출력 스캔.
        Issue289: HTM_DIRS 전체(활성→아카이브→legacy)를 훑고 파일명 기준 dedup —
        같은 문서가 이동 중 두 곳에 보여도 우선순위 앞선 경로 하나만 노출한다."""
        results, seen = [], set()
        for htm_dir in _htm_dirs_for(cwd):
            for item in self._scan_htm_docs_in(htm_dir, skip, limit):
                if item["name"] in seen:
                    continue
                seen.add(item["name"])
                results.append(item)
        return results

    def _scan_tmp_htm_docs(self, skip: set = None, limit: int = 0) -> list:
        """Issue40: /tmp/___pm 평면 htm 출력 스캔 (htm 폴더 부재 시 fallback 경로)."""
        return self._scan_htm_docs_in(TMP_OUT_DIR, skip, limit)   # Issue663_8: 등록과 같은 임시 루트

    def _all_disk_htm_paths(self) -> set:
        """Issue92: clear tombstone 용 — 등록 프로젝트 htm 폴더(Issue289: HTM_DIRS 전체) + /tmp/___pm 의
        htm 단발 출력(구 claude-htm-*.html / 현행 hub_htm_*.htm, Issue311) 절대경로
        전수(set). title 추출 없이 path 만 수집
        (dash 동반 .html 제외). _scan_htm_docs_in 과 동일 후보 규칙이나
        파일 열람·limit 없이 경로만 — clear 가 디스크에 권위적이도록.
        registry 미등록 orphan(register-doc 실패분·구버전 파일)도 포함되어
        clear 후 rescan/autoheal 부활을 원천 차단한다."""
        dirs = []
        with projects_lock:
            for p in projects.values():
                cwd = p.get("cwd", "")
                if cwd:
                    dirs.extend(_htm_dirs_for(cwd))
        dirs.append(TMP_OUT_DIR)
        out = set()
        for d in dirs:
            if not os.path.isdir(d):
                continue
            try:
                names = set(os.listdir(d))
            except OSError:
                continue
            for name in names:
                stem = _htm_output_stem(name)
                if not stem:
                    continue
                if any(f"{stem}.dash.{ext}" in names
                       for ext in ("json", "yaml", "yml")):
                    continue
                out.add(os.path.join(d, name))
        return out

    def _all_disk_dash_paths(self) -> set:
        """Issue95: clear tombstone용 — 등록 프로젝트 htm 폴더(Issue289: HTM_DIRS 전체) + /tmp/___pm의
        *.dash.{json,yaml,yml} 절대경로 전수(set). path만 수집(파일 열람 없음) —
        clear가 디스크에 권위적이도록. registry 미등록 orphan도 포함하여
        clear 후 rescan 부활을 원천 차단한다."""
        dirs = []
        with projects_lock:
            for p in projects.values():
                cwd = p.get("cwd", "")
                if cwd:
                    dirs.extend(_htm_dirs_for(cwd))
        dirs.append(TMP_OUT_DIR)
        out = set()
        for d in dirs:
            if not os.path.isdir(d):
                continue
            try:
                names = os.listdir(d)
            except OSError:
                continue
            for name in names:
                if (name.endswith(".dash.json") or
                        name.endswith(".dash.yaml") or
                        name.endswith(".dash.yml")):
                    out.add(os.path.join(d, name))
        return out

    def _collect_htm_docs(self) -> list:
        """Issue40 / Issue41: htm-registry.json 에 등록된 htm 단발 문서 평탄 목록.
        디렉토리 스캔 없음 — 등록 경로 1건씩 stat. 파일 부재 시 missing=True 로 노출
        (clear 로 목록 정리 가능). cwd 로 프로젝트 메타(name/color/token) 매핑."""
        import urllib.parse as _u
        # Issue352: registry 무한 누적 차단. TTL 가드가 있어 5초 polling 에도 실제 수행은
        #   최대 60초당 1회. registry_lock 은 내부에서 잡으므로 여기서는 미보유 상태여야 함.
        _prune_htm_registry()
        with projects_lock:
            proj_snap = {h: dict(p) for h, p in projects.items()}
        with registry_lock:
            htm_entries = load_registry(HTM_REGISTRY)
        results = []
        for e in htm_entries:
            path = e.get("path", "")
            if not path:
                continue
            cwd = e.get("cwd", "") or ""
            # cwd 정규화 — 슬래시 중복 등 비정상 prefix 로 cwd_hash 가 갈려
            # 동일 프로젝트가 virtual fallback 색으로 빠지는 사례 차단.
            if cwd:
                cwd = os.path.normpath(cwd)
            title = e.get("title") or os.path.basename(path)
            missing = not os.path.isfile(path)
            mtime, mtime_ts = "", 0
            summary = ""  # Issue70: htm-doc 카드 본문 2줄 요약
            doc_sid = ""  # Issue169: 문서 생성 세션 sid (🆚 세션 버튼용)
            if not missing:
                try:
                    st = os.stat(path)
                    mtime_ts = st.st_mtime
                    mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime_ts))
                    # Issue45: mtime 불변 시 재추출 생략. Issue70: {title,summary} dict 캐시
                    doc_c = doc_cache_get(path, mtime_ts)
                    if doc_c is None or not isinstance(doc_c, dict) or "sid" not in doc_c:
                        doc_c = {"title": self._extract_html_title(path),
                                 "summary": self._extract_html_summary(path),
                                 "sid": self._extract_html_sid(path)}
                        doc_cache_put(path, mtime_ts, doc_c)
                    if doc_c.get("title"):
                        title = doc_c["title"]
                    summary = doc_c.get("summary", "")
                    doc_sid = doc_c.get("sid", "")
                except OSError:
                    missing = True
            h = cwd_hash(cwd) if cwd else "__tmp__"
            p = proj_snap.get(h)
            if p:
                name = p.get("name", "")
                color = p.get("color", "hsl(220,60%,45%)")
                token = p.get("token", "")
            elif cwd:
                meta = project_meta(cwd)
                name, color, token = meta["name"], meta["color"], ""
            else:
                name, color, token = "system/___pm-tmp", "hsl(0,0%,75%)", ""
            view_url = ""
            if not missing:
                if path.endswith(".md"):
                    # Issue353_1: md 산출은 토큰 유무 무관 md 셸 라우트 (registry 게이트)
                    view_url = f"/md-doc?path={_u.quote(path)}"
                elif token:
                    view_url = (f"/view?cwd={_u.quote(cwd)}&token={token}"
                                f"&path={_u.quote(path)}")
                else:
                    # Issue50: 토큰 없는 프로젝트도 registry 등록 htm 은 열람 가능
                    view_url = f"/htm-doc?path={_u.quote(path)}"
            try:
                if cwd and path.startswith(cwd + os.sep):
                    path_display = os.path.relpath(path, cwd)
                else:
                    path_display = path
            except Exception:
                path_display = path
            # B모드(AskUserQuestion intercept) htm 폼 = claude-htm-ask-*.html.
            # answered: /answer 수신 시 registry 엔트리에 마킹됨.
            # qa_failed: ask 폼인데 10분(Claude polling timeout) 경과까지 미응답.
            is_ask = os.path.basename(path).startswith("claude-htm-ask-")
            answered = bool(e.get("answered"))
            qa_failed = (is_ask and not answered and not missing
                         and (time.time() - mtime_ts > 600))
            results.append({
                "cwd": cwd, "cwd_hash": h, "name": name, "color": color,
                "emoji": _project_emoji(cwd),
                "title": title, "summary": summary,
                "mtime": mtime, "mtime_ts": mtime_ts,
                "path": path, "path_display": path_display,
                "view_url": view_url, "virtual": not bool(p), "missing": missing,
                "is_ask": is_ask, "answered": answered, "qa_failed": qa_failed,
                "sid": doc_sid,  # Issue169: 🆚 세션 포커스용
            })
        results.sort(key=lambda x: x["mtime_ts"], reverse=True)
        # Issue52: card_limit — mtime 최신 N개만 hub 카드로 노출 (registry 는 미변경)
        card_limit = _load_hub_setting()["card_limit"]
        if card_limit > 0:
            results = results[:card_limit]
        return results

    @staticmethod
    def _coerce_num(v):
        """Issue193: progress value 를 숫자로 강제. runner/monitor 가 문자열 '100' 으로
        기록하는 케이스 호환(소비자 방어적 coercion). bool 은 제외(int 서브클래스)."""
        if isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            return v
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return None
            try:
                return float(s) if ("." in s or "e" in s or "E" in s) else int(s)
            except ValueError:
                return None
        return None

    def _fill_dash_entry_from_dict(self, entry: dict, d) -> None:
        """dash.json 파싱 결과(dict) 를 entry 에 반영. widgets[].id=progress 도 fallback 추출."""
        if not isinstance(d, dict):
            return
        entry["title"] = d.get("title")
        entry["status"] = d.get("status")
        entry["pid"] = d.get("pid") if isinstance(d.get("pid"), int) else None
        entry["worker_pid"] = d.get("worker_pid") if isinstance(d.get("worker_pid"), int) else None
        # Issue403: mtime 정체 강등 임계를 보드 고유 주기로 산출하기 위해 필요.
        iv = self._coerce_num(d.get("interval"))
        if iv is not None:
            entry["interval"] = iv
        prog = self._coerce_num(d.get("progress"))
        if prog is not None:
            entry["progress"] = prog
        else:
            widgets = d.get("widgets") if isinstance(d.get("widgets"), list) else []
            for w in widgets:
                if isinstance(w, dict) and w.get("type") == "progress":
                    wv = self._coerce_num(w.get("value"))
                    if wv is not None:
                        entry["progress"] = wv
                        break

    @staticmethod
    def _yaml_scalar(v: str):
        """dashboard.md yaml scalar — null/true/false/quoted/int/float/str."""
        s = v.strip()
        if s in ("", "null", "~"):
            return None
        if s == "true":
            return True
        if s == "false":
            return False
        if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
            return s[1:-1]
        try:
            if "." in s or "e" in s or "E" in s:
                return float(s)
            return int(s)
        except ValueError:
            return s

    @classmethod
    def _parse_dash_yaml(cls, text: str) -> dict:
        """경량 yaml 파서 — dashboard.md 양식 한정. PyYAML 없이 stdlib 만 사용 (Issue31 (a)).

        지원: top-level scalar (title/status/pid/...), widgets list 의 progress.value 추출.
        미지원: 임의 nested dict/list, multi-line scalar, anchor, flow style 등.
        """
        out = {"title": None, "status": None, "pid": None, "worker_pid": None,
               "progress": None, "interval": None}
        in_widgets = False
        current_widget = None

        def _flush_widget():
            if not current_widget:
                return
            if current_widget.get("id") == "progress":
                val = cls._coerce_num(current_widget.get("value"))
                if val is not None:
                    out["progress"] = val

        for raw in text.splitlines():
            line = raw.rstrip()
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = len(line) - len(stripped)
            if indent == 0:
                # top-level key 진입 — widgets 누적 종료
                if in_widgets:
                    _flush_widget()
                    current_widget = None
                    in_widgets = False
                if ":" not in stripped:
                    continue
                k, _, v = stripped.partition(":")
                k = k.strip()
                v_stripped = v.strip()
                # widgets: (list opener — value 없거나 빈 값)
                if k == "widgets" and v_stripped in ("", "[]"):
                    in_widgets = True
                    continue
                val = cls._yaml_scalar(v_stripped) if v_stripped else None
                if k == "title" and isinstance(val, str):
                    out["title"] = val
                elif k == "status" and isinstance(val, str):
                    out["status"] = val
                elif k == "pid" and isinstance(val, int):
                    out["pid"] = val
                elif k == "worker_pid" and isinstance(val, int):
                    out["worker_pid"] = val
                elif k == "progress":
                    pv = cls._coerce_num(val)
                    if pv is not None:
                        out["progress"] = pv
                elif k == "interval":
                    # Issue403: runner 갱신 주기(초). mtime 정체 강등 임계의 기준값.
                    ivv = cls._coerce_num(val)
                    if ivv is not None:
                        out["interval"] = ivv
            elif in_widgets:
                # widget list item 또는 widget 내부 key
                if stripped.startswith("- "):
                    _flush_widget()
                    current_widget = {}
                    inner = stripped[2:].strip()
                    if ":" in inner:
                        ik, _, iv = inner.partition(":")
                        current_widget[ik.strip()] = cls._yaml_scalar(iv)
                elif current_widget is not None and ":" in stripped:
                    ik, _, iv = stripped.partition(":")
                    current_widget[ik.strip()] = cls._yaml_scalar(iv)
        # EOF flush
        if in_widgets:
            _flush_widget()
        return out

    def _handle_dashboards(self, parsed):
        """Issue16_7 / Issue41: hub 목록 반환. 디렉토리 스캔 제거 — dash-registry.json 에
        등록된 dash 파일만 1건씩 읽어 메타 구성, cwd 별 프로젝트 카드로 그룹화.
        127.0.0.1 bind localhost trust — token 인증 없음 (응답에 token 포함되나 동일 user 가정)."""
        import urllib.parse as _u
        with projects_lock:
            proj_snap = {h: dict(p) for h, p in projects.items()}
        with registry_lock:
            dash_entries = load_registry(DASH_REGISTRY)
        # cwd -> [dash dict ...] 그룹화 (등록 경로 1건씩만 read, 디렉토리 스캔 없음)
        by_cwd = {}
        for e in dash_entries:
            path = e.get("path", "")
            if not path:
                continue
            cwd = e.get("cwd", "") or ""
            # cwd 정규화 — 슬래시 중복 등 비정상 prefix 로 cwd_hash 가 갈려
            # 동일 프로젝트가 virtual fallback 색으로 빠지는 사례 차단.
            if cwd:
                cwd = os.path.normpath(cwd)
            d = self._read_dash_file(path)
            if d is None:
                # 등록 경로의 파일이 사라짐 → stale. clear-done 으로 정리 가능하게 노출.
                d = {"path": path, "mtime": "", "mtime_ts": 0,
                     "title": e.get("title") or os.path.basename(path),
                     "status": "missing", "progress": None, "pid": None, "missing": True}
            d["sid"] = e.get("sid", "")  # Issue75: SPA 세션 라우트용 (등록 엔트리에서 전달)
            by_cwd.setdefault(cwd, []).append(d)
        out_projects = []
        for cwd, dashes in by_cwd.items():
            h = cwd_hash(cwd) if cwd else "__tmp__"
            p = proj_snap.get(h)
            if p:
                name = p.get("name", "")
                color = p.get("color", "hsl(220,60%,45%)")
                token = p.get("token", "")
                virtual = False
            elif cwd:
                meta = project_meta(cwd)
                name, color, token, virtual = meta["name"], meta["color"], "", True
            else:
                name, color, token, virtual = "system/___pm-tmp", "hsl(0,0%,75%)", "", True
            cwd_q = _u.quote(cwd) if cwd else ""
            for d in dashes:
                # Issue58: status=running 이지만 runner pid 가 죽었으면 stale 강등.
                # _read_dash_file 은 mtime 불변 시 캐시를 반환하므로 죽은 status 가 박제됨
                # → 캐시 외부(매 /boards 요청)에서 _pid_alive 검증. pid None 이면
                # 검증 불가 → running 유지. _read_dash_file 이 dict 복사본을 주므로
                # d 를 mutate 해도 doc_cache 는 오염되지 않음.
                # Issue83: 렌더·정리 단일 판정원 _effective_dash_status 사용.
                d["status"] = self._effective_dash_status(d)
                # Issue138: hub 메인 dashboard 카드 stop 버튼은 클라이언트가 pid 존재만
                #   검사해 done/runner-dead 후에도 "⏹ stop pid=N" 이 잔존했다(상세 인라인
                #   페이지만 보정된 비대칭). 서버가 runner 생존을 판정해 플래그로 전달 —
                #   클라는 runner_alive && !terminal 일 때만 stop 버튼 노출.
                #   pid 정수면 pid, 아니면 worker_pid(큐/모니터) fallback (effective_dash_status 동일 규칙).
                _lpid = d.get("pid")
                if not isinstance(_lpid, int):
                    _lpid = d.get("worker_pid")
                d["runner_alive"] = bool(isinstance(_lpid, int) and _pid_alive(_lpid))
                # Issue36: 프로젝트 cwd 하위 dash 는 상대 경로 표시
                try:
                    if cwd and (d["path"].startswith(cwd + os.sep) or d["path"] == cwd):
                        d["path_display"] = os.path.relpath(d["path"], cwd)
                    else:
                        d["path_display"] = d["path"]
                except Exception:
                    d["path_display"] = d["path"]
                d["view_url"] = ""
                if token and not d.get("missing"):
                    # Issue75: sid 보유 dash 는 SPA 세션 라우트(/s/{h}/{sid})로 "열기" —
                    #   파일 라우트(/view?path=)의 serve-root confinement 를 우회한다.
                    #   sid 부재 엔트리는 종전 파일 라우트 fallback (하위호환).
                    sid = d.get("sid", "")
                    if sid:
                        d["view_url"] = f"/s/{h}/{sid}?token={token}"
                    else:
                        try:
                            html_candidate = d["path"]
                            for suffix in (".dash.json", ".dash.yaml", ".dash.yml"):
                                if html_candidate.endswith(suffix):
                                    html_candidate = html_candidate[:-len(suffix)] + ".html"
                                    break
                            # Issue35: .html 우선, 없으면 dash 파일 자체 (서버 인라인 렌더)
                            target = html_candidate if os.path.exists(html_candidate) else d["path"]
                            d["view_url"] = f"/view?cwd={cwd_q}&token={token}&path={_u.quote(target)}"
                        except Exception:
                            d["view_url"] = ""
            out_projects.append({
                "cwd": cwd, "cwd_hash": h, "name": name, "color": color,
                "token": token, "dashes": dashes, "virtual": virtual,
                "emoji": _project_emoji(cwd),
            })
        # Issue44: dash-registry 미등록 프로젝트는 dashboard 섹션에 노출하지 않음.
        # htm 스킬이 /view token 위해 /register 한 프로젝트가 dashboard 빈 카드로
        # 새던 문제 차단 — dashboard 섹션은 dash-registry.json 등록 항목만.
        out_projects.sort(key=lambda x: x["name"].lower())
        # Issue33: SSE alive + 최근 갱신 session 노출 (파일 dash 없는 live-only session 케이스)
        live_sessions = self._collect_live_sessions()
        # Issue42: hook 활동 피드 (newest-first). 신규 GET endpoint 없이 기존 폴링에 편승
        with feed_lock:
            hook_feed = [dict(it) for it in feed_state.buffer]
        # Issue51: feed detail 의 미등록 htm html 을 registry 에 자가 등록 (htm_docs 수집 전)
        _autoheal_htm_registry(hook_feed)
        htm_docs = self._collect_htm_docs()  # Issue40 / Issue41 registry 기반
        # Issue46: 이모지 재계산 — 기존(이모지 없는) 항목·Projects.md 라이브 편집 반영
        for it in hook_feed:
            it["emoji"] = _project_emoji(it.get("cwd") or "")
        # Issue42_1/42_2 → Issue62: 피드 항목을 htm-registry 문서와 연결.
        # 절대경로 → basename → 턴 근접 3단계 매칭 (B모드 폼 ↗ 미표시 보강).
        _link_feed_htm_docs(hook_feed, htm_docs)
        # Issue87: 중요도 결정 모듈 — hub 상태에서 주의 항목을 점수화하여 헤더에 노출
        important_events = self._compute_important_events(
            live_sessions, htm_docs, hook_feed, out_projects)
        self._send_json(200, {
            "projects": out_projects,
            "live_sessions": live_sessions,
            "htm_docs": htm_docs,
            "hook_feed": hook_feed,
            "important_events": important_events,
            # Issue378: 떠 있는 탭의 표면 자기교정용. Issue377 의 302 는 새 요청에만 걸리므로
            #   이미 열린 탭은 모드 변경을 모른 채 무효 표면에 남는다. 양 표면이 이미 /boards 를
            #   폴링하므로 여기에 실어 보내 신규 폴링·엔드포인트 추가 0 으로 해결한다.
            "render_tab_mode": _load_hub_setting().get("render_tab_mode"),
            "live_session_limit": _load_hub_setting()["live_session_limit"],  # Issue129: 카드당 세션 행 상한
            "live_session_copy_button": _load_hub_setting()["live_session_copy_button"],  # Issue277: 세션 ID 복사 버튼 표시
            "feed_blink_on_new": _load_hub_setting()["feed_blink_on_new"],  # Issue279: 새 피드 깜빡임
            # Issue352: hub OFF 배지 소스. ⚠️ 위 out_projects 는 dash-registry 기반이라
            #   dashboard 보유 프로젝트만 담긴다(실측 0건) — 배지 소스로 못 쓴다.
            #   등록 프로젝트 전체(Projects.md)를 세는 _projects_list_with_htm() 을 쓴다.
            #   시스템 전역 OFF 는 별도 플래그로 준다 — htm_reason 문자열 매칭에 기대지 않기 위함.
            **_hub_off_stats(),
            # prj3#Issue438 ③: 핀봇 현황 상시 표시. 활성(퇴근 아님) 봇이 0 이면
            #   bots 가 빈 리스트로 와서 클라이언트가 섹션을 통째로 숨긴다.
            **_collect_bots(),
            "ts": int(time.time()),
        })

    def _compute_important_events(self, live_sessions, htm_docs, hook_feed,
                                  projects) -> list:
        """Issue87: 중요 이벤트 판정 모듈.

        hub 의 현재 상태에서 *사용자 주의가 필요한* 항목만 추려 점수화한다.
        반환: [{level, icon, text, link, score}], score 내림차순.
        level — critical(즉시 대응) / warning(확인 권장) / info(정리 권고).

        판정 규칙:
          R1 워크플로우 판단 요청 — live_session 의 waiting_approval_item 보유 (critical)
          R2 응답 정체 — 프로젝트(cwd)별 최근 활동이 AskUserQuestion/Notification 이고
             IMPORTANT_RESPONSE_WAIT_SEC(5분) 이상 미경신 (warning,
             IMPORTANT_RESPONSE_CRIT_SEC(30분)+ 면 critical)
          R3 dashboard 카드 정리 — done/stopped/stale/missing dash 누적 ≥ 임계 (info)
          R4 htm 문서 정리 — htm 문서 수 ≥ 임계 (info)
        """
        now = time.time()
        events = []
        # R1: 워크플로우 판단 요청 (가장 높은 우선순위)
        for s in live_sessions or []:
            item = s.get("waiting_approval_item")
            if item:
                events.append({
                    "level": "critical", "icon": "▶", "score": 1000,
                    "text": f"{s.get('name', '?')} — 워크플로우 판단 요청: {item}",
                    "link": s.get("url", ""),
                })
        # R2: 응답 정체 — newest-first 순회, 프로젝트(cwd)별 최근 1건만 평가 (중복 억제)
        # Issue100: orphan/abandoned wait 배제. R2 가 죽은 세션의 Notification/
        #   AskUserQuestion 을 영구 critical 칩으로 남기는 부활 버그 차단.
        #   - cwd 에 live session 없음 → 응답 받을 세션 사망 → orphan wait (Stop 훅 없이
        #     세션 종료 시 Notification 이 영구 최신 피드로 잔존). 칩 노출 무의미.
        #   - age ≥ ABANDON_SEC(6h) → 명백 방치 (genuine 질문은 수 분 내 해소).
        #   둘 중 하나라도 해당하면 R2 미발화 (hub liveness 모델 Issue63/95/99 와 일관).
        # Issue486: cwd → live 세션 후보. 종전엔 존재 여부만 보는 set 이라 칩이 "어느 세션"인지
        #   특정하지 못했고(피드 항목에 sid 가 없다 — 생산 훅이 event/cwd/summary 만 POST),
        #   그 결과 칩 클릭이 피드 스크롤 말고는 할 수 있는 일이 없었다.
        live_by_cwd = {}
        for _s in (live_sessions or []):
            live_by_cwd.setdefault(_s.get("cwd"), []).append(_s)
        live_cwds = set(live_by_cwd)
        seen_cwd = set()
        for it in hook_feed or []:
            cwd = it.get("cwd", "")
            if cwd in seen_cwd:
                continue
            seen_cwd.add(cwd)
            if not _feed_is_response_wait(it):  # Issue757: idle_prompt 등 묻는 것 없는 대기 배제
                continue
            age = now - (it.get("ts") or now)
            if age < IMPORTANT_RESPONSE_WAIT_SEC:
                continue
            # Issue100: orphan(세션 사망)·방치(6h+) wait 배제
            if cwd not in live_cwds or age >= IMPORTANT_RESPONSE_ABANDON_SEC:
                continue
            mins = int(age // 60)
            crit = age >= IMPORTANT_RESPONSE_CRIT_SEC
            # Issue486: 칩이 가리킬 세션을 서버가 특정한다. 한 프로젝트에 세션이 여러 개일 때
            #   "가장 최근 1개" 는 오래 놀던 세션을 집는 오답이 난다(실측: fWarrange/_public 에
            #   vscode 37808s / terminal 1948s 두 세션 공존, 대기 주체는 후자).
            #   알림 시각(it.ts)과 세션 갱신 시각의 거리가 최소인 후보를 고른다.
            cands = live_by_cwd.get(cwd) or []
            sess = min(cands, key=lambda c: abs((now - (c.get("updated_age") or 0)) - (it.get("ts") or now))) if cands else None
            events.append({
                "level": "critical" if crit else "warning", "icon": "⏳",
                "score": (500 if crit else 300) + min(mins, 120),
                "text": f"{it.get('name', '?')} — 응답 {mins}분 대기, 요청 필요",
                "link": it.get("htm_view_url", ""),
                "feed_id": it.get("id", ""),
                # Issue486: 칩 → 세션 이동(또는 이동 불가 시 sid 복사)용 식별자
                "sid": (sess or {}).get("sid", ""),
                "cwd": cwd,
                "session_url": (sess or {}).get("url", ""),
                "origin": (sess or {}).get("origin", ""),
            })
        # R3: dashboard 카드 정리
        stale = sum(1 for p in projects or [] for d in p.get("dashes", [])
                    if d.get("status") in ("done", "stopped", "stale", "missing"))
        if stale >= IMPORTANT_STALE_CARD_MIN:
            events.append({
                "level": "info", "icon": "🧹", "score": 100 + stale,
                "text": f"dashboard 카드 {stale}개 정리 필요 (done/stopped/stale)",
                "link": "",
            })
        # R4: htm 문서 정리
        n_htm = len(htm_docs or [])
        if n_htm >= IMPORTANT_HTM_DOC_MIN:
            events.append({
                "level": "info", "icon": "📄", "score": 90 + n_htm,
                "text": f"hub 문서 {n_htm}개 누적 — 정리 권고",
                "link": "",
            })
        events.sort(key=lambda e: -e["score"])
        return events

    def _collect_live_sessions(self, alive_window: float = 5.0) -> list:
        """Issue33: SSE subscriber>0 또는 최근 update_at < alive_window 초 인 session 만 노출.
        Issue37: subs=0 + registered_pids=0 (정상 runner 없음) → zombie 의심으로 노출 제외.
        runner 가 /register-pid 호출 했다면 정상, 아니면 깜빡임 차단."""
        now = time.time()
        with sessions_lock:
            sess_snap = list(sessions.items())
        with sse_lock:
            sub_snap = {k: len(v) for k, v in sse_subscribers.items()}
        with projects_lock:
            proj_snap = dict(projects)
        with pids_lock:
            pid_snap = {k: {pid for pid in v if _pid_alive(pid)} for k, v in pids.items()}
        # Issue95: DASH_CLEARED tombstone — 명시 정리된 dashboard 는 live session 으로도
        #   부활시키지 않는다. clear-done/control-remove 가 sessions 를 즉시 제거하나,
        #   재시작 전 잔존분·dash_path 미기록 구버전 세션의 부활을 렌더 경로에서 재차단.
        cleared_norm = _dash_cleared_norm()
        live_dismissed_snap = _load_live_dismissed()  # Issue135: dismiss tombstone 1회 스냅샷
        results = []
        terminal_keys = []  # Issue63: TTL prune 대상 (terminal dashboard 세션)
        cleared_keys = []   # Issue95: tombstone 매칭 → 즉시 제거 대상
        # Issue99: live 세션 dedup — 동일 live_pid 는 freshest 1개만 노출.
        #   훅 중복 fire(동일 프로세스 다중 sid)로 인한 중복 카드 차단. 비-freshest 는
        #   skip set 에 담아 루프에서 제외(+ terminal prune).
        # Issue282: dedup 키를 (cwd_hash, live_pid) → live_pid 전역으로 확장.
        #   세션 중 cd 로 cwd 가 드리프트하면 동일 세션이 다른 hash 아래 재등록돼
        #   프로젝트 카드 2장으로 중복 노출됐다(hash 가 갈리면 종전 키로는 무력).
        #   한 OS 프로세스 = 한 세션이므로 pid 전역 dedup 이 안전하다.
        live_best = {}   # live_pid -> (updated, h, sid)
        for (h, sid), entry in sess_snap:
            if entry.get("content_type") != "live":
                continue
            lp = entry.get("live_pid")
            if lp is None:
                continue
            u = entry.get("updated", 0) or 0
            prev = live_best.get(lp)
            if prev is None or u > prev[0]:
                live_best[lp] = (u, h, sid)
        live_dup_skip = set()
        for (h, sid), entry in sess_snap:
            if entry.get("content_type") != "live":
                continue
            lp = entry.get("live_pid")
            if lp is None:
                continue
            if live_best.get(lp, (None, None, None))[1:] != (h, sid):
                live_dup_skip.add((h, sid))
        for (h, sid), entry in sess_snap:
            if (h, sid) in live_dup_skip:  # Issue99: 중복 live 세션 (비-freshest) 제외
                terminal_keys.append((h, sid))
                continue
            subs = sub_snap.get((h, sid), 0)
            updated = entry.get("updated", 0) or 0
            age = now - updated
            # Issue95: tombstone 된 dashboard 세션은 pid 생존·heartbeat 신선이어도 제외.
            if (cleared_norm and entry.get("content_type") == "dashboard" and
                    _dash_session_candidate_paths(
                        proj_snap.get(h, {}).get("cwd", ""), entry) & cleared_norm):
                cleared_keys.append((h, sid))
                continue
            # Issue63: dashboard(mode C) 세션 liveness 는 runner 의 실제 생존으로 판정.
            #   data content 의 pid·status 가 authoritative 신호 — runner 가 매 iter
            #   자기 pid·status 를 써넣으므로 가장 신뢰도 높다.
            #   - status terminal(done/stopped) → 제외 (TTL prune 대상)
            #   - pid 사망 → zombie 제외 (브라우저 탭이 열려 subs>0 이어도)
            #   - pid 생존 → 무조건 live (subs/registered-pid Issue37 게이트 우회).
            #     종전엔 서버 재시작 후 registered_pids=0 + 탭 닫힘(subs=0)이면 살아있는
            #     dashboard 도 숨겨졌다 → pid 생존이면 강제 노출.
            force_live = False
            runner_pid = None   # hub live 카드 kill 버튼용 (dashboard runner pid)
            supervisor_pid = None  # Issue66: 큐 dashboard supervisor pid
            waiting_approval_item = None  # Issue66 Phase 7: 첫 waiting_approval node id
            dash_title = None   # Issue80: dashboard topic (content JSON 의 title) — 카드 제목용
            if entry.get("content_type") == "dashboard":
                d_pid, d_status = _dash_runner_state(entry)
                if d_status in ("done", "stopped"):
                    terminal_keys.append((h, sid))
                    continue
                if d_pid is not None:
                    if not _pid_alive(d_pid):
                        terminal_keys.append((h, sid))
                        continue
                    # pid 생존만으론 부족 — runner 가 죽어도 orphan sleep/PID 재사용으로
                    #   pid 가 살아있으면 좀비 카드가 dismiss/age/subs 를 모두 우회해
                    #   부활한다(force_live 가 게이트 전부 무시). heartbeat 신선도(age)를
                    #   추가 게이트로 — runner 가 매 iter data POST 로 updated 를 갱신하므로
                    #   죽으면 age 가 누적돼 STALE 초과 → terminal.
                    if age > DASH_HEARTBEAT_STALE:
                        terminal_keys.append((h, sid))
                        continue
                    force_live = True  # runner 생존 + heartbeat 신선 확정
                    runner_pid = d_pid
                # Issue66: supervisor_pid 추출 (큐 dashboard 판별용)
                #   + Issue66 Phase 7: graph 위젯 node 중 첫 waiting_approval 항목 추출
                try:
                    dc = json.loads(entry.get("content") or "")
                    # Issue80: dashboard topic 추출 — 활성 세션 카드 제목용.
                    #   content_type 은 항상 "dashboard" 라 카드 구분 불가 → title 사용.
                    dt = dc.get("title")
                    if isinstance(dt, str) and dt.strip():
                        dash_title = dt.strip()
                    spid = dc.get("supervisor_pid")
                    if spid is not None:
                        supervisor_pid = int(spid)
                    for w in (dc.get("widgets") or []):
                        if not isinstance(w, dict) or w.get("type") != "graph":
                            continue
                        for node in (w.get("nodes") or []):
                            if isinstance(node, dict) and node.get("status") == "waiting_approval":
                                waiting_approval_item = node.get("id")
                                break
                        if waiting_approval_item is not None:
                            break
                except Exception:
                    pass
            # Issue98: content_type="live" (일반 claude 세션) liveness 판정.
            #   pid 주어지면 _pid_alive 가 권위적 — 죽으면 terminal, 살면 force_live.
            #   pid 없으면 heartbeat TTL(LIVE_TTL) fallback. dashboard 와 달리 runner_pid
            #   는 None 으로 둬 카드에 kill 버튼 미노출 (claude 세션 오살 방지).
            #   Issue374: 단 pid 생존은 **필요조건일 뿐** — heartbeat 가
            #   LIVE_HEARTBEAT_STALE 을 넘으면 pid 가 살아 있어도 terminal 이다.
            elif entry.get("content_type") == "live":
                # Issue135: 수동 dismiss tombstone — TTL 내면 live_pid 생존(force_live)
                #   이어도 표시 제외. sessions 는 유지(pop 안 함) → TTL 만료 후 자동 복귀.
                #   살아있는 세션의 재등록 heartbeat 부활을 렌더 단계에서 차단.
                if f"{h}|{sid}" in live_dismissed_snap:
                    continue
                # Issue374: pid 생존만으론 부족 — 세션보다 오래 사는 호스트 프로세스가
                #   있으면(Claude Desktop 예약작업 호스트 등) 끝난 세션이 영구 live 로
                #   남는다. dashboard 와 동일하게 heartbeat 신선도를 함께 요구한다.
                #   pid 유무 양쪽 경로에 걸리도록 live_pid 판정 앞에 둔다.
                if age > LIVE_HEARTBEAT_STALE:
                    terminal_keys.append((h, sid))
                    continue
                lp = entry.get("live_pid")
                if lp is not None:
                    if not _pid_alive(int(lp)):
                        # Issue341: 등록 pid 가 단기 wrapper 였던 세션 self-heal.
                        #   훅이 잘못된 pid(등록 직후 사망)를 넣으면 살아있는 세션이
                        #   전부 terminal 로 분류돼 📡 활성 세션이 통째로 비었다.
                        #   heartbeat 가 신선하면 pid 를 신뢰하지 않고 TTL 로 판정하고,
                        #   죽은 live_pid 는 제거해 이후 dedup 오염을 막는다.
                        # Issue397: pop 전에 gc_meta.shell_pid(등록 pid 의 부모) 승격을
                        #   1회 시도 — 부모가 살아있는 claude 세션이면 pid 권위를 복구해
                        #   idle 5분 후 소실(LIVE_TTL 강등)을 원천 차단한다.
                        if _try_promote_live_pid(h, sid, entry) is not None:
                            force_live = True
                        elif age <= LIVE_TTL:
                            with sessions_lock:
                                cur = sessions.get((h, sid))
                                if cur is not None and cur.get("live_pid") == lp:
                                    cur.pop("live_pid", None)
                            entry.pop("live_pid", None)
                            force_live = True
                        else:
                            terminal_keys.append((h, sid))
                            continue
                    else:
                        force_live = True
                else:
                    # Issue397: live_pid 소실분(과거 pop 잔재)도 승격 1회 시도 후 TTL 판정.
                    if _try_promote_live_pid(h, sid, entry) is not None:
                        force_live = True
                    elif age > LIVE_TTL:
                        terminal_keys.append((h, sid))
                        continue
                    else:
                        force_live = True
                # 카드 제목 (Issue127 후속): VSCode 탭 제목(ai-title) 최우선 — 세션 JSONL 의
                #   aiTitle 이 VSCode 가 표시하는 제목의 SSOT. hub 카드를 VSCode 와 일치시킴.
                #   ai-title 미생성(세션 극초기)이면 live_label(프롬프트 요약), 그다음 win fallback.
                #   Issue121 SessionStart 훅이 label 미전송·capabilities 만 보낼 때 win 대비.
                #   Issue328: 최종 폴백 — JSONL 첫 user 프롬프트 발췌(Zed·터미널용).
                #   Issue359: 3단 판정을 _live_session_title 로 추출 — 좀비 킬러가
                #     같은 함수를 쓰게 해 "제목 있음"의 정의가 갈라지지 않게 한다.
                dash_title = _live_session_title(
                    proj_snap.get(h, {}).get("cwd", ""), sid, entry)
                # else (Issue129): 명령(프롬프트) 전 세션 → dash_title None 유지 → 클라가 "-" 표기.
                #   기존 "claude · win N" fallback 제거 — VSCode 세션엔 무의미(전부 win 1).
            if not force_live:
                if subs <= 0 and age >= alive_window:
                    continue
                # Issue37: SSE subscriber 0 + alive registered PID 도 없으면 zombie 제외
                if subs <= 0 and not pid_snap.get(h):
                    continue
            p = proj_snap.get(h)
            if not p:
                continue
            token = p.get("token", "")
            # Issue177: 세션 출처 — capabilities.entrypoint(SessionStart 훅 전송)로
            #   VSCode 확장(claude-vscode)과 터미널 CLI(cli 등)를 구분.
            #   claude-vscode → "vscode"(카드 클릭 시 VSCode 탭 포커스),
            #   그 외/미상 → "terminal"(클릭 시 VSCode 재오픈 안 함).
            _entry_caps = entry.get("capabilities") or {}
            _ep = str(_entry_caps.get("entrypoint", "")).strip()
            # Issue327: 3값화 — Zed(ACP 브리지)는 entrypoint 가 sdk-ts 로만 보여
            #   판정 hook(prj3)이 caps.editor="zed" 를 실어 보낸다. _origin_from_caps 가 단일 판정점.
            origin = _origin_from_caps(_entry_caps)
            # Issue342 S3: 기동자(누가 띄웠나). origin(어느 에디터인가)과 축이 다르다.
            launched_by = _launched_by_from_caps(_entry_caps)
            # Issue273: 메인 세션 모델 — producer hook 이 caps.model 로 transcript 최신 model 전송.
            _model_id = str(_entry_caps.get("model", "")).strip()
            _model_tier = _classify_model_tier(_model_id)
            results.append({
                "cwd": p.get("cwd", ""),
                "cwd_hash": h,
                "sid": sid,
                "name": p.get("name", ""),
                "color": p.get("color", "hsl(220,60%,45%)"),
                "emoji": _project_emoji(p.get("cwd", "")),
                # Issue284: 카드 헤더 🗺️ 아이콘 조건부 렌더용. Issue284_1 — 맵 파일 존재만으론
                #   부족하고 `Issue.md` 에 `* depends:` 간선이 있어야 노출(관계도 가치 有).
                #   경로는 노출하지 않는다(/issue-map 이 cwd 로 서버측 재계산 — 경로 조작 차단).
                "issue_map": _issue_map_visible(p.get("cwd", "")),
                # Issue363: 맵 파일이 Issue.md 보다 오래됨 → 아이콘에 흐림 표식(노출 여부는 불변)
                "issue_map_stale": _issue_map_stale(p.get("cwd", "")),
                "open_issue_count": _issue_open_count(p.get("cwd", "")),  # Issue316·623: 카드 배지 — 이슈맵 미완료 수(맵 없으면 None)
                "mode": entry.get("mode"),
                "content_type": entry.get("content_type"),
                "origin": origin,         # Issue177: "vscode" | "terminal" (카드 배지·클릭 분기)
                # Issue342 S3: "pm-do"|"board"|"manual"|"ide"|"" (미상). origin 과 별개 축.
                "launched_by": launched_by,
                "model_tier": _model_tier,  # Issue273: opus|sonnet|haiku|fable|"" (신호등 이모지)
                "model_id": _model_id,      # Issue273: 이모지 hover 툴팁 원문
                "title": dash_title,      # Issue80: dashboard topic (없으면 None → JS fallback)
                "updated_age": round(age, 1),
                "subscribers": subs,
                "url": f"/s/{h}/{sid}?token={token}",
                "token": token,           # hub live 카드 kill 버튼용
                "pid": runner_pid,        # dashboard runner pid (없으면 None)
                "supervisor_pid": supervisor_pid,  # Issue66: 큐 dashboard supervisor pid (없으면 None)
                "waiting_approval_item": waiting_approval_item,  # Issue66 P7: 첫 승인 대기 항목 id (없으면 None)
                "created": entry.get("created", 0) or 0,  # Issue159: created 정렬 키
            })
        results.sort(key=lambda x: x["updated_age"])
        # Issue136: title 없는 빈 live 세션은 프로젝트(cwd_hash)당 1개만 표시.
        #   VSCode 가 세션 종료 후에도 claude 프로세스를 살려두면(live_pid alive)
        #   프롬프트 전 빈 세션이 force_live 로 계속 노출돼 카드가 "-" 행으로 도배된다.
        #   dismiss(tombstone LIVE_DISMISS_TTL=120s)는 살아있는 프로세스의 재등록을
        #   막지 못해 부활 → 근본 차단 불가(프로세스 kill 은 정당 세션 오살 위험).
        #   빈 세션은 정보가 없으므로 가장 최근(updated_age 최소) 1개만 남기고 collect
        #   단계에서 숨긴다. title 있는 live·dashboard 세션은 전부 유지(중요 정보).
        #   results 는 updated_age 오름차순 정렬 상태 → 순회 시 첫 빈 세션이 최신.
        # Issue166: live_session_show_empty=false(기본) 면 빈 live 세션 전체 숨김.
        #   true 면 종전 Issue136 동작(프로젝트당 최신 1개)으로 노출.
        _show_empty = _load_hub_setting().get("live_session_show_empty", False)
        _empty_live_seen = set()
        _deduped = []
        for r in results:
            t = r.get("title")
            is_empty_live = (r.get("content_type") == "live"
                             and not (isinstance(t, str) and t.strip()))
            if not is_empty_live:
                _deduped.append(r)
                continue
            if not _show_empty:
                continue  # Issue166: 명령 전 빈 세션 전체 숨김 (기본값)
            h2 = r.get("cwd_hash")
            if h2 in _empty_live_seen:
                continue  # 이 프로젝트의 빈 live 세션 이미 1개 표시함 → 숨김
            _empty_live_seen.add(h2)
            _deduped.append(r)
        results = _deduped
        # Issue159: 활성세션 정렬 옵션 — created=세션 시작 시각 오름차순 고정,
        #   project=Projects.md 번호 오름차순(미등록 cwd 는 끝, 2차 키 created).
        #   둘 다 행·카드 점프 방지. Issue136 dedup 은 updated_age 오름차순을
        #   전제하므로 재정렬은 반드시 dedup 이후에 적용한다. 기본 updated 는 현행 유지.
        _order = _load_hub_setting().get("live_session_order", "updated")
        if _order == "created":
            results.sort(key=lambda x: x.get("created") or 0)
        elif _order == "project":
            _prj_id = {os.path.expanduser(r["path"]).rstrip("/"): r["id"]
                       for r in _load_projects_list()}
            # Issue303 이후 prj id 는 문자열("9a") → int 기본값과 혼합 비교 시 TypeError.
            #   _pid_sort_key 로 튜플 정규화하여 미등록 cwd 는 (inf,"",0) 로 밀어냄.
            results.sort(key=lambda x: (_pid_sort_key(_prj_id.get((x.get("cwd") or "").rstrip("/"), "")),
                                        x.get("created") or 0))
        # Issue63: terminal(done/stopped) dashboard 세션 TTL prune — 1h 경과분은
        #   sessions 테이블에서 완전 제거하여 sessions.json 무한 성장 차단.
        #   detail page 회람을 위해 1h 동안은 entry 유지 (활성 목록엔 이미 미노출).
        TERMINAL_TTL = 3600
        stale = [(h, sid) for (h, sid) in terminal_keys
                 if now - (dict(sess_snap).get((h, sid), {}).get("updated", 0) or 0) > TERMINAL_TTL]
        if stale:
            with sessions_lock:
                for k in stale:
                    sessions.pop(k, None)
            persist_sessions()
            log(f"_collect_live_sessions: pruned {len(stale)} terminal sessions (TTL {TERMINAL_TTL}s)")
        # Issue95: tombstone 매칭 dashboard 세션은 TTL 없이 즉시 제거 (부활 잔존분 청소).
        if cleared_keys:
            with sessions_lock:
                for k in cleared_keys:
                    sessions.pop(k, None)
            persist_sessions()
            log(f"_collect_live_sessions: removed {len(cleared_keys)} tombstoned dashboard sessions")
        return results

    def _handle_file_stat(self, parsed):
        """Issue115: dashboard 데이터 파일 폴링 — htm 폴더의 *.dash.yaml mtime 반환.
        Issue289: HTM_DIRS 전체를 우선순위 순으로 훑되 같은 파일명은 앞선 경로가 이긴다."""
        qs = parse_qs(parsed.query)
        cwd = unquote(qs.get("cwd", [""])[0]) or ""

        files = {}
        if cwd:
            for htm_dir in _htm_dirs_for(cwd):
                if not os.path.isdir(htm_dir):
                    continue
                for f in os.listdir(htm_dir):
                    if f.endswith(".dash.yaml") and f not in files:
                        path = os.path.join(htm_dir, f)
                        try:
                            stat = os.stat(path)
                            files[f] = {"mtime_ts": stat.st_mtime}
                        except Exception:
                            pass

        self._send_json(200, {"files": files})

    def _handle_qr(self, parsed):
        # Issue228: 모바일 접속 QR. advertise_host 우선, 없으면 LAN IP 자동탐지.
        setting = _load_hub_setting()
        host = (setting.get("advertise_host") or "").strip()
        if not host:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))  # 실제 송신 없음 — 로컬 라우팅 소스 IP 획득
                host = s.getsockname()[0]
                s.close()
            except OSError:
                host = socket.gethostname() or "127.0.0.1"
        bind = setting.get("bind_host", "127.0.0.1")
        if isinstance(bind, list):
            bind = bind[0] if bind else "127.0.0.1"
        lan_active = str(bind) not in ("127.0.0.1", "localhost", "::1")
        url = "http://%s:%d/hub" % (host, PORT)
        # url 을 JS 문자열 리터럴로 안전 임베드
        url_js = json.dumps(url)
        warn_html = "" if lan_active else (
            '<p class="warn">⚠️ 현재 bind_host 가 로컬 전용(<code>%s</code>)이라 다른 기기에서 '
            '접속되지 않습니다. LAN 접속하려면 설정에서 <code>bind_host: 0.0.0.0</code> + '
            '<code>advertise_host</code> 지정 후 hub 재시작하세요.</p>' % bind)
        html = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/fpm-icon.png"><title>fPm — 모바일 접속 QR</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    margin: 0; padding: 1.5rem 1rem 3rem; line-height: 1.6; text-align: center;
    color: #1a1a1a; background: #fff; }
  h1 { font-size: 1.3rem; margin: 0.4rem 0 1rem; }
  #qr { display: inline-block; padding: 1rem; background: #fff; border-radius: 12px;
    box-shadow: 0 2px 12px rgba(0,0,0,0.12); margin: 0.5rem auto 1.2rem; }
  #qr svg, #qr img { width: min(72vw, 320px); height: auto; }
  .url { font-family: ui-monospace, monospace; font-size: 1.05rem; word-break: break-all;
    background: rgba(0,0,0,0.06); padding: 0.5rem 0.8rem; border-radius: 8px;
    display: inline-block; margin-bottom: 1rem; }
  .hint { color: #555; font-size: 0.95rem; max-width: 30rem; margin: 0.5rem auto; }
  .warn { color: #9a3a00; background: hsl(40,80%,92%); border-radius: 8px;
    padding: 0.7rem 1rem; max-width: 32rem; margin: 1rem auto; text-align: left; }
  code { background: rgba(0,0,0,0.08); padding: 0.05rem 0.3rem; border-radius: 4px; }
  @media (prefers-color-scheme: dark) {
    body { color: #e0e0e0; background: #161616; }
    .url { background: rgba(255,255,255,0.1); } .hint { color: #aaa; }
    .warn { color: #ffca8a; background: hsl(40,40%,18%); }
    code { background: rgba(255,255,255,0.12); }
  }
</style></head><body>
<h1>📱 fPm hub 모바일 접속</h1>
<div id="qr">QR 생성 중…</div>
<div class="url">__URL__</div>
<p class="hint">같은 Wi-Fi 에서 휴대폰 카메라로 QR 을 스캔하면 이 hub 에 접속됩니다.</p>
__WARN__
<script src="/assets/qrcode.min.js"></script>
<script>
  (function(){
    var url = __URL_JS__;
    try {
      var qr = qrcode(0, 'M');
      qr.addData(url);
      qr.make();
      document.getElementById('qr').innerHTML = qr.createSvgTag({cellSize:6, margin:2});
    } catch (e) {
      document.getElementById('qr').textContent = 'QR 생성 실패: ' + e.message;
    }
  })();
</script>
</body></html>"""
        html = html.replace("__URL_JS__", url_js).replace("__URL__", url).replace("__WARN__", warn_html)
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_hub(self, parsed):
        # Issue42/47: hub_setting.yml 값으로 HUB_HTML placeholder 치환
        setting = _load_hub_setting()
        # Issue213: hub-internal 모드에서 standalone /hub(=탭바 없는 hub 홈)를 top-level 로
        #   직접 열면 /hub-shell(쉘) 과 두 창이 공존한다. /hub 는 이미 쉘의 home 탭(iframe
        #   src=/hub?_shell=1)이므로, 최상위 직접 열람은 /hub-shell 로 302 → 단일 쉘로 funnel.
        #   임베드(_shell=1 마커 1순위 / Sec-Fetch-Dest 보조)는 raw serve 유지(redirect loop 방지).
        #   htm-doc(_handle_htm_doc) 와 동일 패턴.
        qs = parse_qs(parsed.query)
        _is_embed = ((qs.get("_shell") or [""])[0] == "1"
                     or self.headers.get("Sec-Fetch-Dest") in ("iframe", "embed"))
        if not _is_embed and setting.get("render_tab_mode") == "hub-internal":
            self.send_response(302)
            self.send_header("Location", "/hub-shell")
            self.end_headers()
            return
        # Issue242: 이 서버가 Servers.md 에 이모지 등록돼 있으면 헤더 로고=이모지 + 그라디언트=대응색.
        #   미등록(jm4 등)이면 fPm 아이콘 + 기본 파랑-보라 그라디언트(canonical).
        _emoji, _hue, _sname = _self_server_badge()
        if _emoji:
            _logo = ('<span class="hub-logo hub-emoji" title="%s">%s</span>'
                     % (html.escape(_sname or ""), html.escape(_emoji)))
            _grad = ("linear-gradient(90deg, hsl(%d,60%%,42%%), hsl(%d,62%%,50%%))"
                     % (_hue, (_hue + 40) % 360))
        else:
            _logo = '<img class="hub-logo" src="/fpm-icon.png" alt="fPm">'
            _grad = "linear-gradient(90deg, hsl(220,60%,45%), hsl(280,60%,45%))"
        html_str = (HUB_HTML
            .replace("{HUB_LOGO}", _logo)
            .replace("{HUB_HEADER_GRAD}", _grad)
            .replace("{ASK_INPAGE}", ASK_INPAGE_JS if setting.get("ask_inpage_modal", False) else "")   # Issue673: off 면 빈 문자열 → 종전과 바이트 동일
            .replace("{FEED_DEFAULT_VISIBLE}",
                     "true" if setting.get("feed_default_visible", True) else "false")
            .replace("{FEED_SHOW_PROJECT_EMOJI}",
                     "true" if setting.get("feed_show_project_emoji", True) else "false")
            .replace("{FEED_SHOW_PROJECT_NAME}",
                     "true" if setting.get("feed_show_project_name", True) else "false"))
        # Issue169: i18n — {T:key} placeholder 를 현재 language 로 1패스 치환(서버 정적).
        #   차후 마이그레이션은 HUB_HTML 에 {T:key} 추가 + locale 항목 추가만으로 동작(핸들러 무변경).
        lang = i18n.norm_lang(setting.get("language"))
        # Stage8: JS 런타임 합성용 사전·lang 을 인라인 주입 (window.__i18n / window.__lang)
        html_str = (html_str
            .replace("{I18N_LANG}", lang)
            .replace("{I18N_ALL_JSON}", json.dumps(
                {lg: i18n.merged(lg) for lg in i18n.SUPPORTED}, ensure_ascii=False))
            .replace("{I18N_JSON}", json.dumps(i18n.merged(lang), ensure_ascii=False)))
        html_str = re.sub(r"\{T:([\w.]+)\}", lambda m: i18n.t(m.group(1), lang), html_str)
        body = html_str.encode("utf-8")
        body, _enc = _maybe_gzip(body, self.headers.get("Accept-Encoding", ""))   # Issue616_9 — 228KB → 1/4
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if _enc:
            self.send_header("Content-Encoding", _enc)
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self, max_bytes: int = 64 * 1024):
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > max_bytes:
            return None, "invalid content length"
        try:
            return json.loads(self.rfile.read(length).decode("utf-8")), None
        except Exception as e:
            return None, f"invalid JSON: {e}"

    def _handle_topics_write(self, parsed):
        """Issue726 — /mq «📡 구독» 탭의 구독 추가·해지. 형식 검사·엔진 호출은 topics.topics_write 가 한다."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"}); return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"ok": False, "msg": err}); return
        st, res = topics_write(body)
        self._send_json(st, res)

    def _handle_schedule_write(self, parsed):
        """prj3#Issue579 — /mq 스케줄 탭의 등록·삭제·즉시실행.

        검증은 **전부 prj3 소관**이다. 여기서 하는 것은 ① 형태가 말이 되는지(이름 문자
        집합·필수 필드) ② 셸을 경유하지 않는 인자 전달뿐이다. 이름 충돌·고아·시각 범위
        같은 **의미 판정을 여기에 복제하면** CLI 와 갈려 두 벌이 된다.
        """
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"}); return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err}); return
        action = str(body.get("action") or "").strip()
        name = str(body.get("name") or "").strip()

        ACTIONS = ("add", "remove", "run", "update",
                   # prj3#Issue691 — 잡(무엇을)·스케줄(언제)·멈춤·큐 예약을 따로 다룬다
                   "job-add", "job-edit", "bind", "unbind", "pause", "resume", "enqueue",
                   "note")   # 스케줄 1건 설명
        if action not in ACTIONS:
            self._send_json(400, {"error": "action 은 %s 이다" % "|".join(ACTIONS)}); return
        if not _SCHED_NAME_RE.match(name):
            self._send_json(400, {"error": "이름은 소문자·숫자·하이픈만 쓴다(40자 이내): %r" % name}); return

        def reply(ok, msg):
            self._send_json(200 if ok else 422, {"ok": ok, "msg": msg})

        if action == "run":
            ok, msg = _schedule_dispatch_job(name, arg=str(body.get("arg") or "").strip())
            reply(ok, msg); return

        event = str(body.get("event") or "").strip()
        if event and not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,40}$", event):
            self._send_json(400, {"error": "event 형식 오류: %r" % event}); return

        if action in ("pause", "resume"):
            args = [action, "--name", name] + (["--event", event] if event else [])
            reply(*_schedule_user_cmd(args)); return

        if action == "note":
            # 스케줄 1건 설명 — 검증(길이·존재)은 prj3 가 한다. 여기선 형식만 넘긴다
            if not event:
                self._send_json(400, {"error": "note 에는 event 가 필요하다"}); return
            desc = str(body.get("desc") or "").strip()
            reply(*_schedule_user_cmd(["note", "--job", name, "--event", event, "--desc", desc])); return

        if action == "unbind":
            if not event:
                self._send_json(400, {"error": "unbind 에는 event 가 필요하다"}); return
            reply(*_schedule_user_cmd(["unbind", "--job", name, "--event", event])); return

        if action == "enqueue":
            due = str(body.get("due") or "").strip()
            if not re.match(r"^(\+\d{1,3}d|\d{4}-\d\d-\d\d(T\d\d:\d\d(:\d\d)?)?)$", due):
                self._send_json(400, {"error": "due 는 +Nd · YYYY-MM-DD · YYYY-MM-DDTHH:MM 이다: %r" % due}); return
            reply(*_mq_enqueue_job(name, due, str(body.get("arg") or "").strip())); return

        if action == "bind":
            rows = body.get("schedules")
            if not isinstance(rows, list) or not rows:
                self._send_json(400, {"error": "시각 행이 없다"}); return
            args = ["bind", "--job", name]
            for r in rows:
                w = str((r or {}).get("when") or "").strip()
                sp = str((r or {}).get("spec") or "").strip()
                ag = str((r or {}).get("arg") or "").strip()
                if w not in ("every", "at") or not sp or "=" in sp:
                    self._send_json(400, {"error": "각 행은 when(every|at)·spec 이 필요하다(= 금지)"}); return
                args += ["--" + w, sp + ("=" + ag if ag else "")]
            reply(*_schedule_user_cmd(args)); return

        if action in ("job-add", "job-edit"):
            args = [action, "--name", name]
            steps = body.get("steps")
            run = str(body.get("run") or "").strip()
            if isinstance(steps, list) and steps:
                args += ["--steps-json", json.dumps(steps, ensure_ascii=False)]
            elif run:
                args += ["--run", run]
            elif action == "job-add":
                self._send_json(400, {"error": "스텝 또는 명령(run)이 필요하다"}); return
            for key, flag in (("desc", "--desc"), ("cwd", "--cwd"), ("timeout", "--timeout"),
                              ("lock", "--lock"), ("on_error", "--on-error")):
                if key in body and body.get(key) is not None:
                    v = str(body.get(key)).strip()
                    if v or action == "job-edit":      # 수정에서 빈 값 = 지운다
                        args += [flag, v]
            sub, err = _job_subscribe_args(action, body)   # Issue704 — 받는 곳(prj3 subscribe 선언)
            if err:
                self._send_json(400, {"error": err}); return
            reply(*_schedule_user_cmd(args + sub)); return

        if action == "remove":
            ok, msg = _schedule_user_cmd(["remove", "--name", name])
            self._send_json(200 if ok else 422, {"ok": ok, "msg": msg}); return

        # add / update — update 는 remove 후 add 다(이름 변경까지 한 경로로 다룬다)
        run = str(body.get("run") or "").strip()
        if not run:
            self._send_json(400, {"error": "명령(run)이 비었다"}); return
        args = ["add", "--name", name, "--run", run]
        # prj3#Issue587: 한 잡이 여러 시각에 걸리는 것이 정상이다(daily-digest 아침·취침).
        #   각 행의 arg 는 `07:03=morning` 처럼 시각에 붙여 넘긴다 — 순서 의존을 만들지 않는다.
        rows = body.get("schedules")
        if body.get("when") == "manual" or (isinstance(rows, list) and not rows
                                            and body.get("manual")):
            args += ["--manual"]
        elif isinstance(rows, list) and rows:
            for r in rows:
                if not isinstance(r, dict):
                    self._send_json(400, {"error": "schedules 항목이 객체가 아니다"}); return
                w = str(r.get("when") or "").strip()
                sp = str(r.get("spec") or "").strip()
                ag = str(r.get("arg") or "").strip()
                if w not in ("every", "at") or not sp:
                    self._send_json(400, {"error": "각 행은 when(every|at)·spec 이 필요하다"}); return
                if "=" in sp:
                    self._send_json(400, {"error": "시각에 = 를 넣지 않는다 — 인자는 별도 칸이다"}); return
                args += ["--" + w, sp + ("=" + ag if ag else "")]
        else:
            self._send_json(400, {"error": "실행시각이 없다 — 행을 하나 넣거나 수동을 고른다"}); return
        for key, flag in (("cwd", "--cwd"), ("timeout", "--timeout"),
                          ("lock", "--lock"), ("log", "--log")):
            v = str(body.get(key) or "").strip()
            if v:
                args += [flag, v]

        if action == "update":
            old = str(body.get("old_name") or name).strip()
            if not _SCHED_NAME_RE.match(old):
                self._send_json(400, {"error": "old_name 형식 오류: %r" % old}); return
            # prj3#Issue701 — remove 는 스케줄·mq 예약이 걸려 있으면 거부한다. 수정은 폼이 스케줄을
            #   새로 쓰므로 --cascade, 이름이 그대로면 mq 예약이 계속 유효하므로 --replacing 을 준다.
            #   이름을 바꾸는데 예약이 있으면 거부가 맞다(예약이 옛 이름을 지목한 채 남는다).
            rm_args = ["remove", "--name", old, "--cascade"] + (["--replacing"] if old == name else [])
            ok, msg = _schedule_user_cmd(rm_args)
            if not ok:
                self._send_json(422, {"ok": False, "msg": "기존 잡 제거 실패 — %s" % msg}); return
            ok, msg2 = _schedule_user_cmd(args)
            if not ok:
                # 되돌리기는 하지 않는다 — 원래 값을 hub 가 갖고 있지 않다.
                # 무엇이 사라졌는지 **분명히 말하는** 편이 조용한 부분 성공보다 낫다.
                self._send_json(422, {"ok": False, "msg":
                    "기존 잡 `%s` 는 제거됐으나 새 값 저장에 실패했다 — %s" % (old, msg2)}); return
            self._send_json(200, {"ok": True, "msg": msg2}); return

        ok, msg = _schedule_user_cmd(args)
        self._send_json(200 if ok else 422, {"ok": ok, "msg": msg}); return

    def _handle_clear_done(self, parsed):
        """Issue41: dash-registry.json 에서 status 가 done/stopped/stale 인(또는 파일이 사라진)
        항목을 hub 목록에서 제거. 실제 .dash.* / .html 파일은 삭제하지 않음 — hub 가
        추적하던 '연결'만 끊는다. 127.0.0.1 trust → 토큰 미요구."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        # Issue95: 디스크 권위적 tombstone — registry 미등록 orphan(.dash.*) 도 함께
        #   tombstone 하여 clear 후 rescan 부활을 원천 차단. registry_lock
        #   진입 전에 수집(내부적으로 projects_lock 사용 — lock 순서 projects→registry).
        disk_dash_paths = self._all_disk_dash_paths()
        removed = []
        removed_entries = []   # Issue95: 제거 entry 원본 (sid/cwd → live session 동반 제거)
        with registry_lock:
            entries = load_registry(DASH_REGISTRY)
            kept = []
            for e in entries:
                path = e.get("path", "")
                d = self._read_dash_file(path) if path else None
                if d is None or self._is_clearable_status(self._effective_dash_status(d)):
                    removed.append(path)
                    removed_entries.append(e)
                else:
                    kept.append(e)
            if len(kept) != len(entries):
                save_registry(DASH_REGISTRY, kept)
                # Issue54: 제거된 dash path 를 tombstone 에 추가 — rescan 부활 차단.
                #   kept path 는 해제, 디스크 부재 path 는 prune (무한 성장 차단).
                cleared = set(load_registry(DASH_CLEARED))
                cleared |= {p for p in removed if p}
                cleared |= {p for p in disk_dash_paths if p}            # Issue95: orphan 포함 전 디스크
                cleared -= {e.get("path", "") for e in kept}
                cleared = {p for p in cleared if p and os.path.isfile(p)}
                save_registry(DASH_CLEARED, sorted(cleared))
        # Issue95: feed_buffer 에서 cleared dashboard 경로 언급 항목 제거
        if removed_set := {p for p in removed if p}:
            with feed_lock:
                buf = _feed_buffer_synced()
                before = len(buf)
                cleaned = [it for it in buf
                           if not any(p in it.get("detail", "") for p in removed_set)]
                buf.clear()
                buf.extend(cleaned)
            if len(cleaned) < before:
                persist_feed()
                log(f"POST /clear-done — feed {before - len(cleaned)} items cleaned")
        # Issue95: 제거 registry entry 의 sid 로 대응 live session 동반 제거 —
        #   registry/feed 만 정리하고 sessions 를 남기면 runner pid 생존 시 force_live 로,
        #   서버 재시작 시 load_sessions 로 카드가 부활하던 핵심 누락 채널 차단.
        sess_drop = []
        for e in removed_entries:
            sid = e.get("sid", "")
            cwd = e.get("cwd", "") or ""
            if sid:
                sess_drop.append((cwd_hash(cwd) if cwd else "__tmp__", sid))
        if sess_drop:
            dropped = 0
            with sessions_lock:
                for k in sess_drop:
                    if sessions.pop(k, None) is not None:
                        dropped += 1
            if dropped:
                persist_sessions()
                log(f"POST /clear-done — {dropped} live session(s) removed (sid match)")
        log(f"POST /clear-done — removed={len(removed)} (registry 항목 제거, 파일 보존)")
        self._send_json(200, {
            "status": "ok",
            "removed_count": len(removed),
            "removed": removed,
            "errors": [],
            "note": "registry 항목만 제거 — 실제 파일은 보존됨",
        })

    def _handle_kill_empty_live(self, parsed):
        """Issue137: 빈(title 없는) live 세션의 좀비 claude 프로세스를 일괄 종료.
        VSCode 확장이 세션 종료 후에도 살려둔 native claude(--output-format
        stream-json)가 프롬프트 전 빈 카드로 잔존한다 → live_pid 에
        SIGTERM(graceful) + sessions prune + dismiss tombstone(LIVE_DISMISS_TTL
        내 재등록 차단). titled live·dashboard 세션은 절대 건드리지 않는다(오살 방지).

        ⚠️ Issue359 (2026-08-07): "title 없음" 판정이 `live_label` 단독이라
        Zed·터미널 세션을 **구조적으로 전부** 빈 세션으로 오판했다(그 둘은 ai-title
        이 없고 label 도 안 실려 와 첫 프롬프트 발췌로만 제목을 얻는다). 클릭 1회에
        작업 중 세션 7개가 전멸했다. 이제 카드 렌더와 같은 `_live_session_title` 을
        공유한다 — 제목 소스가 늘어나도 판정이 갈라지지 않는다.
        Issue136 dedup 이 cwd 당 1개로 줄이나, 본 버튼은 살아있는 좀비 자체를 제거해
        부활을 원천 차단한다. 127.0.0.1 trust → 토큰 미요구."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        # 빈 live 세션 스냅샷 수집 — 제목 판정은 카드와 동일한 단일 지점을 쓴다
        #   (Issue359). ai-title·live_label·첫 프롬프트 중 **하나라도** 있으면
        #   프롬프트를 받은 작업 세션이므로 보존한다.
        targets = []  # (h, sid, pid)
        kept = []     # 보존 내역 — 무엇을 왜 안 죽였는지 응답으로 돌려준다
        with sessions_lock:
            snap = list(sessions.items())
        with projects_lock:
            proj_snap = dict(projects)
        for (h, sid), entry in snap:
            if not isinstance(entry, dict) or entry.get("content_type") != "live":
                continue
            cwd = (proj_snap.get(h) or {}).get("cwd", "")
            title = _live_session_title(cwd, sid, entry)
            if title and title.strip():
                kept.append({"sid": sid, "title": title.strip()[:60],
                             "origin": _origin_from_caps(entry.get("capabilities") or {})})
                continue  # titled = 작업 중 세션 → 보존
            targets.append((h, sid, entry.get("live_pid")))
        killed, already_dead = [], []
        for h, sid, pid in targets:
            if pid and _pid_alive(int(pid)):
                try:
                    os.kill(int(pid), signal.SIGTERM)  # graceful — claude 자가 정리 후 종료
                    killed.append(pid)
                except (ProcessLookupError, PermissionError):
                    already_dead.append(pid)
            else:
                already_dead.append(pid)
            _live_dismiss_add(h, sid)  # SIGTERM 직후 마지막 heartbeat 재등록 차단
        pruned = 0
        with sessions_lock:
            for h, sid, _ in targets:
                if sessions.pop((h, sid), None) is not None:
                    pruned += 1
        if pruned:
            persist_sessions()
        log(f"POST /kill-empty-live — killed={len(killed)} already_dead="
            f"{len(already_dead)} pruned={pruned} kept={len(kept)}")
        self._send_json(200, {
            "status": "ok",
            "killed": killed,
            "killed_count": len(killed),
            "already_dead_count": len(already_dead),
            "pruned": pruned,
            # Issue359: 보존 내역을 함께 돌려준다. 0 이면 "판정이 또 낡았다" 는
            #   신호이므로 조용히 전멸하는 대신 즉시 드러난다.
            "kept_count": len(kept),
            "kept": kept,
        })

    def _handle_reap_orphan_live(self, parsed):
        """Issue331: origin=zed live 세션 중 orphan 을 종료·정리한다.
        판정 2축 — Zed 가 닫은 스레드(thread-archived, Issue360) + 브리지 사망.
        주기 리퍼(_orphan_reaper_loop)와 동일한 판정을 즉시 1회 수행.
        idle-ttl 판정은 2026-08-05 철회됨(살아있는 스레드 오살 — 상단 주석 참조).
        VSCode·터미널 세션은 판정 대상이 아니다(오살 방지). 127.0.0.1 trust."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        summary = _reap_zed_orphans()
        summary["status"] = "ok"
        summary["policy"] = "thread-archived+bridge-dead"
        self._send_json(200, summary)

    def _handle_clear_htm_docs(self, parsed):
        """Issue41: htm-registry.json 에서 항목 제거. ?keep=N → 파일 mtime 최신 N개 보존,
        나머지 hub 목록에서 제거. keep 미지정/0 → 전체 제거. 실제 .html 파일은
        삭제하지 않음 — hub 연결만 끊는다. 127.0.0.1 trust → 토큰 미요구.
        Issue53: 제거된 path 를 HTM_CLEARED tombstone 에 기록 — autoheal 이 feed
        버퍼에서 부활시키지 못하게 차단 (clear 무효화 방지)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        qs = parse_qs(parsed.query)
        try:
            keep = int(qs.get("keep", ["0"])[0])
        except (TypeError, ValueError):
            keep = 0
        if keep < 0:
            keep = 0
        # Issue92: 디스크 권위적 tombstone — registry 미등록 orphan(.html) 도 함께
        #   tombstone 하여 clear 후 rescan/autoheal 부활을 원천 차단. registry_lock
        #   진입 전에 수집(내부적으로 projects_lock 사용 — lock 순서 projects→registry).
        disk_paths = self._all_disk_htm_paths()
        with registry_lock:
            entries = load_registry(HTM_REGISTRY)
            total = len(entries)
            # Issue352: 정렬 기준은 _htm_entry_mtime 단일 지점 (자동 prune 과 공용)
            entries.sort(key=_htm_entry_mtime, reverse=True)
            kept = entries[:keep] if keep > 0 else []
            removed = [e.get("path", "") for e in (entries[keep:] if keep > 0 else entries)]
            save_registry(HTM_REGISTRY, kept)
            # Issue53/92: 제거된 path + kept 제외 전 디스크 .html 을 tombstone 에 추가.
            #   kept path 는 해제, 디스크 부재 path 는 prune (무한 성장 차단).
            kept_paths = {e.get("path", "") for e in kept}
            cleared = set(load_registry(HTM_CLEARED))
            cleared |= {p for p in removed if p}            # registry-removed
            cleared |= {p for p in disk_paths if p}          # Issue92: orphan 포함 전 디스크
            cleared -= kept_paths
            cleared = {p for p in cleared if p and os.path.isfile(p)}
            save_registry(HTM_CLEARED, sorted(cleared))
        log(f"POST /clear-htm-docs — keep={keep} removed={len(removed)} "
            f"total={total} (registry 항목 제거, 파일 보존)")
        self._send_json(200, {
            "status": "ok",
            "keep": keep,
            "total": total,
            "removed_count": len(removed),
            "removed": removed,
            "errors": [],
            "note": "registry 항목만 제거 — 실제 파일은 보존됨",
        })

    def _handle_unregister_doc(self, parsed):
        """Issue49: hub 카드 '닫기' — 단일 registry 항목을 path 매칭으로 제거.
        clear-* 의 일괄 제거와 달리 카드 1건만 hub 목록에서 제거. 실제 파일은 보존.
        query: type=htm|dash, path=<abs>. 127.0.0.1 trust."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        qs = parse_qs(parsed.query)
        kind = (qs.get("type", [""])[0] or "").strip()
        path = (qs.get("path", [""])[0] or "").strip()
        if kind not in ("htm", "dash") or not path:
            self._send_json(400, {"error": "type must be htm|dash and path required"})
            return
        path = os.path.abspath(os.path.expanduser(path))
        reg_path = HTM_REGISTRY if kind == "htm" else DASH_REGISTRY
        tomb_path = HTM_CLEARED if kind == "htm" else DASH_CLEARED
        with registry_lock:
            entries = load_registry(reg_path)
            kept = [e for e in entries if e.get("path") != path]
            removed = len(entries) - len(kept)
            if removed:
                save_registry(reg_path, kept)
                # Issue54: 카드 닫기도 명시 제거 — tombstone 에 기록해 부활 차단.
                #   htm: autoheal 재등록 차단 / dash: rescan 재등록 차단.
                cleared = set(load_registry(tomb_path))
                if path not in cleared:
                    cleared.add(path)
                    save_registry(tomb_path, sorted(cleared))
        log(f"POST /unregister-doc — type={kind} path={path} removed={removed} "
            f"(registry 항목 제거, 파일 보존)")
        self._send_json(200, {
            "status": "ok", "type": kind, "path": path,
            "removed": removed,
            "note": "registry 항목만 제거 — 실제 파일은 보존됨",
        })

    @staticmethod
    def _dash_stale_limit(interval) -> float:
        """Issue403: running dash 의 mtime 정체 허용 상한(초).

        보드마다 갱신 주기가 다르므로 **고정 초 상수를 쓰지 않는다** — `interval` 의
        배수로 산출한다. `interval` 이 없거나 비정상(0·음수·비수치)이면 판정 기준이
        없으므로 기존 `DASH_STATUS_NONE_GRACE_SEC`(status 부재 경로와 같은 유예)을
        준용한다.

        ⚠️ 하한 클램프의 이유(오강등 방지) — interval 이 1~2초인 보드는 배수만 쓰면
        10~20초 정체로 강등된다. 스케줄 지연·mtime 초 해상도만으로도 넘는 값이라
        살아 있는 보드가 죽은 것으로 뒤집힌다. 여유는 **관대한 쪽으로만** 준다.
        """
        try:
            iv = float(interval)
        except (TypeError, ValueError):
            return float(DASH_STATUS_NONE_GRACE_SEC)
        if iv <= 0:
            return float(DASH_STATUS_NONE_GRACE_SEC)
        return max(iv * DASH_RUNNING_STALE_INTERVALS,
                   float(DASH_STATUS_NONE_GRACE_SEC))

    @staticmethod
    def _effective_dash_status(d) -> str:
        """dash dict 의 실효 status. Issue58: status='running' 이나 runner pid 가 죽었으면
        'stale' 로 강등. pid 가 정수가 아니면 검증 불가 → Issue403 이 mtime 정체로 판정.
        Issue83: _handle_dashboards(렌더)·_handle_clear_done(정리) 가 동일 판정을 쓰도록
        단일화 — 렌더 경로만 stale 강등하고 clear 경로는 디스크 raw status('running')를
        보던 비대칭 제거. 비대칭이 곧 Issue60 불완전 수정(stale 정리 버튼 무반응)의 원인."""
        status = d.get("status")
        if status == "running":
            # liveness pid: runner 는 pid 또는 worker_pid(큐/모니터 dashboard) 에 기록.
            #   한쪽만 검사하면 다른 필드에 기록한 runner 의 죽음을 놓쳐 'running' 이
            #   디스크에 박제된다 → 카드가 clear-done·dismiss 를 우회해 부활(2차 회귀
            #   경로). pid 가 정수면 pid, 아니면 worker_pid 로 fallback 검증.
            pid = d.get("pid")
            if not isinstance(pid, int):
                pid = d.get("worker_pid")
            if isinstance(pid, int):
                if not _pid_alive(pid):
                    return "stale"
                return status
            # Issue403: **pid 검증 불가** 경로. 종전엔 여기서 무조건 running 을 유지해
            #   한 번도 가동된 적 없는 템플릿(prj3 fbot-board-init.sh 는 runner 없이
            #   status='running' · pid=None 을 쓴다)이 며칠씩 "돌고 있다" 로 박제됐고,
            #   running 은 _is_clearable_status 가 False 라 정리 버튼도 안 먹었다.
            #   조합이 우연이 아니다 — prj3 board.md 계약(prj3#Issue142)이 순수 모니터링 모드에
            #   worker_pid 생략을 요구하므로 그 계약을 지킨 보드는 전부 이 경로로 온다.
            #   판정 근거는 mtime: 살아 있는 runner 는 interval 마다 데이터 파일을 다시
            #   쓰므로 mtime 이 전진한다(fpm-board-runner.sh 는 나아가 자기 pid 까지
            #   기록하므로 실가동 보드는 애초에 위 pid 분기에서 끝난다) → 여기까지 온
            #   보드의 mtime 정체는 runner 부재의 증거다. 강등 결과 'stale' 은
            #   _is_clearable_status 가 이미 포함하므로 "정리" 버튼이 그대로 먹는다
            #   (Issue83 이 없앤 렌더·정리 비대칭을 되살리지 않기 위해 분기 추가 없음).
            mtime_ts = d.get("mtime_ts")
            if isinstance(mtime_ts, (int, float)) and mtime_ts > 0 and \
                    (time.time() - mtime_ts) > \
                    Handler._dash_stale_limit(d.get("interval")):
                return "stale"
        elif status is None:
            # runner 가 첫 write 전에 죽으면(crash-loop) status 필드 자체가 없어
            # 'running'도 'done류'도 아니라 clear-done 이 영구 무시함(정리 버튼 무반응).
            # grace 경과 시 stale 로 강등해 정리 대상에 포함시킴.
            mtime_ts = d.get("mtime_ts")
            if isinstance(mtime_ts, (int, float)) and \
                    (time.time() - mtime_ts) > DASH_STATUS_NONE_GRACE_SEC:
                return "stale"
        return status

    @staticmethod
    def _is_clearable_status(status) -> bool:
        """clear 대상 판정. status 가 'done' 변형(ALL-DONE, all_done, done(...) 등) 또는
        'stopped'/'stop'/'stale' 인 경우 True. 'done' 토큰 경계 확인하여 'undone' false positive 차단.
        'stale' 은 Issue58 의 죽은-runner 강등 상태 — '정리' 버튼이 좀비 카드를 쓸어내도록 포함."""
        if not status:
            return False
        s = str(status).lower().strip()
        if s in ("done", "stopped", "stop", "stale"):
            return True
        import re as _re
        return bool(_re.search(r'(^|[^a-z])done([^a-z]|$)', s))

    def _handle_register_doc(self, parsed):
        """Issue41: 생산자(htm 스킬·dashboard runner)가 산출 파일을 hub registry 에 등록.
        body: {type:"htm"|"dash", path:"<abs>", cwd:"<abs>", title:"..."}.
        디렉토리 스캔을 대체하는 단일 등록 경로. 동일 path 재등록 시 갱신(dedup).
        127.0.0.1 trust → 토큰 미요구."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        kind = (body.get("type") or "").strip()
        path = (body.get("path") or "").strip()
        if kind not in ("htm", "dash") or not path:
            self._send_json(400, {"error": "type must be htm|dash and path required"})
            return
        path = os.path.abspath(os.path.expanduser(path))
        cwd = (body.get("cwd") or "").strip()
        cwd = os.path.abspath(os.path.expanduser(cwd)) if cwd else ""
        title = (body.get("title") or "").strip()
        # Issue75: dashboard SPA 세션 라우트(/s/{h}/{sid})용 sid. 영숫자·-·_ 만 허용.
        #   sid 보유 dash 카드는 파일 라우트 대신 세션 라우트로 "열기" 링크를 만들어
        #   /view confinement 와 무관하게 동작한다. 부재 시 종전 파일 라우트 fallback.
        sid = (body.get("sid") or "").strip()
        if sid and not re.fullmatch(r"[a-zA-Z0-9_-]+", sid):
            self._send_json(400, {"error": "sid must be alphanumeric with - or _ only"})
            return
        # Issue75: dash 파일 경로는 serve-root(cwd 하위 또는 /tmp/___pm 직속) 안이어야
        #   /view 파일 라우트로 serve 가능. 밖이면 hub 카드 "열기" 가 403 좀비가 됨 →
        #   등록 시점에 거부해 좀비 카드를 원천 차단. htm 등록은 별도 confinement → 제외.
        if kind == "dash":
            path_real = os.path.realpath(path)
            if cwd:
                in_scope = path_within_serve_roots(path_real, os.path.realpath(cwd))
            else:
                # cwd 미상(tmp dash) — TMP_OUT_DIR 직속 flat 파일만 허용
                in_scope = os.path.dirname(path_real) == os.path.realpath(TMP_OUT_DIR)
            if not in_scope:
                log(f"POST /register-doc REJECT — dash path outside serve-root: "
                    f"{path} (cwd={cwd or '(none)'})")
                self._send_json(400, {
                    "error": "dash path outside serve-root (cwd subtree or /tmp/___pm)",
                    "path": path})
                return
            # Issue309: dash stored path 를 realpath 로 통일. _auto_register_dash(/notify)
            #   가 realpath 저장이라, abspath 로 저장하면 macOS /tmp↔/private/tmp symlink
            #   에서 표기가 갈려 dedup 이 실패 → 같은 파일이 카드 2장으로 뜬다.
            path = path_real
        count = _registry_put_doc(kind, path, cwd, title, sid)
        log(f"POST /register-doc — type={kind} path={path} (registry={count})")
        # Issue194: hub-internal 모드면 hub 쉘에 tab-open push (OS 새 탭 대신 내부 iframe 탭).
        #   render_tab_mode 는 서버가 yml 직독(설계 FIXME 채택 — hook 변경 불요로 MVP 성립).
        if kind == "htm" and _load_hub_setting().get("render_tab_mode") == "hub-internal":
            base = os.path.basename(path)
            # 파일명 mode 토큰(_a_/_b_/_c_)으로 content_type 도출 (R3 단축키 노출 판정용)
            ctype = "response"
            if "_b_" in base:
                ctype = "form"
            elif "_c_" in base:
                ctype = "dashboard"
            import urllib.parse as _u
            # Issue248 잔여: hub-shell 탭 dedup 은 view_url 문자열 완전일치 기준(프론트 addTab).
            #   여기서 항상 "/htm-doc?path=..." 로 broadcast 했으나, /boards 폴링 fallback
            #   (_collect_htm_docs, Issue199)은 프로젝트에 token 이 있으면 "/view?cwd=&token=&path="
            #   형식을 쓴다 — 같은 문서인데 두 view_url 이 달라 dedup 이 깨져 탭이 2개로 중복됐다.
            #   /boards 와 동일한 token 유무 분기로 view_url 을 맞춘다.
            cwd_q = cwd
            token = ""
            if cwd_q:
                h = cwd_hash(cwd_q)
                with projects_lock:
                    p = projects.get(h)
                token = (p or {}).get("token", "")
            if path.endswith(".md"):
                # Issue353_1: md 산출은 md 셸 라우트로 broadcast (/view·/htm-doc 는 302 우회 발생)
                view_url = "/md-doc?path=" + _u.quote(path)
            elif token:
                view_url = (f"/view?cwd={_u.quote(cwd_q)}&token={token}"
                            f"&path={_u.quote(path)}")
            else:
                view_url = "/htm-doc?path=" + _u.quote(path)
            sse_broadcast(HUB_SHELL_HASH, "tab-open", {
                "view_url": view_url,
                "title": title or base,
                "sid": sid,
                "content_type": ctype,
            })
        self._send_json(200, {"status": "ok", "type": kind, "path": path, "count": count})

    def _handle_ask_register(self, parsed):
        """Issue452: `..ask` 폼 조각 등록 — 본체는 ask.py (Issue701 U7). 계약(body/응답/CSP 조각)은 ask.handle_ask_register 독스트링."""
        ask.handle_ask_register(self, parsed)

    # ── Issue194: hub 내부 탭 쉘 ─────────────────────────────────────────
    def _hub_lease_acquire(self, ip, cid, single, ttl):
        """host(ip) 단일 창 리스 획득 시도. single=False 면 항상 grant.
        리스 없음·본인 보유·TTL 만료 → grant. 타인 활성 보유 → 거부(False)."""
        if not single:
            return True
        now = time.time()
        with hub_lease_lock:
            cur = hub_lease.get(ip)
            if (cur is None or cur.get("client_id") == cid
                    or (now - cur.get("last_seen", 0)) > ttl):
                hub_lease[ip] = {"client_id": cid, "granted_at": now, "last_seen": now}
                return True
            return False

    def _handle_hub_events(self, parsed):
        """Issue194: hub 쉘 전용 SSE. cwd+token 없는 host-trusted 채널(전역 IP 게이트로 보호).
        lease 판정 → granted/denied → tab-open relay + keepalive heartbeat(last_seen 갱신).
        타 client 인계(/hub-claim) 시 heartbeat 가 evicted 감지하여 스트림 종료."""
        ip = self.client_address[0] if self.client_address else ""
        qs = parse_qs(parsed.query)
        cid = (qs.get("cid") or [""])[0].strip()
        if not cid or not re.fullmatch(r"[a-zA-Z0-9_-]+", cid):
            self._send_json(400, {"error": "missing/invalid cid"})
            return
        setting = _load_hub_setting()
        single = bool(setting.get("hub_single_window", True))
        ttl = int(setting.get("hub_lease_ttl", 30))
        granted = self._hub_lease_acquire(ip, cid, single, ttl)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Access-Control-Allow-Origin", self._acao())
            self.end_headers()
            info = {}
            if not granted:
                with hub_lease_lock:
                    cur = dict(hub_lease.get(ip, {}))
                info = {"holder": cur.get("client_id", ""),
                        "age": round(time.time() - cur.get("granted_at", time.time()))}
            ev = "granted" if granted else "denied"
            self.wfile.write(f"event: {ev}\ndata: {json.dumps(info)}\n\n".encode("utf-8"))
            self.wfile.flush()
        except Exception:
            return
        if not granted:
            return  # 거부: shell 이 denied 수신 후 takeover UI 표시 → 스트림 불요
        key = (HUB_SHELL_HASH, cid)
        with sse_lock:
            sse_subscribers.setdefault(key, []).append(self.wfile)
        log(f"hub-shell SSE connect — ip={ip} cid={cid}")
        try:
            while True:
                time.sleep(15)
                if single:
                    with hub_lease_lock:
                        cur = hub_lease.get(ip)
                        if not cur or cur.get("client_id") != cid:
                            break  # 인계됨(evicted) → 스트림 종료
                        cur["last_seen"] = time.time()
                # Issue378: 모드 자기교정(서버 주도). 쉘이 살아 있는 동안 render_tab_mode 가
                #   hub-internal 을 벗어나면 이 쉘은 그 순간부터 무효 표면이다 — Issue377 의
                #   302 는 새 요청에만 걸리므로 여기서 능동 통지하지 않으면 사용자가 수동
                #   새로고침할 때까지 무효 표면이 살아 tab-open 을 계속 받는다(중복 표면 재발).
                #   keepalive 편승이라 추가 연결·주기 0, 반응은 최대 15초.
                if _load_hub_setting().get("render_tab_mode") != "hub-internal":
                    self.wfile.write(b'event: mode-change\ndata: {"dest": "/hub"}\n\n')
                    self.wfile.flush()
                    break   # 클라가 이동한다 → 스트림 유지 불요
                self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with sse_lock:
                subs = sse_subscribers.get(key, [])
                if self.wfile in subs:
                    subs.remove(self.wfile)
            with hub_lease_lock:
                cur = hub_lease.get(ip)
                if cur and cur.get("client_id") == cid:
                    del hub_lease[ip]
            log(f"hub-shell SSE disconnect — ip={ip} cid={cid}")

    def _handle_hub_claim(self, parsed):
        """Issue194: 단일 창 강제 시 2번째 창의 명시 인계. 기존 보유자 lease 회수 +
        evicted push(기존 창 안내 전환) → 신규 client 에 grant."""
        ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        cid = (body.get("cid") or "").strip()
        if not cid or not re.fullmatch(r"[a-zA-Z0-9_-]+", cid):
            self._send_json(400, {"error": "missing/invalid cid"})
            return
        now = time.time()
        with hub_lease_lock:
            old = hub_lease.get(ip)
            old_cid = old.get("client_id") if old else None
            hub_lease[ip] = {"client_id": cid, "granted_at": now, "last_seen": now}
        if old_cid and old_cid != cid:
            sse_broadcast(HUB_SHELL_HASH, "evicted", {}, sid=old_cid)
        log(f"hub-shell claim — ip={ip} new_cid={cid} old_cid={old_cid}")
        self._send_json(200, {"status": "claimed"})

    def _handle_mq_ack(self, parsed):
        """Issue420: /mq 페이지의 처리 액션을 **tick 이 읽는 inbox 계약 그대로** 접수한다.

        경로·형식이 기존 폼(`hub_htm_*_b_aoa-mq-ask.htm` → POST /answer?sid=aoa-mq)과 같다:
          `{INBOX_ROOT}/{cwd_hash(큐 소유 cwd)}/aoa-mq/{ts}.json`
          `[{"question":"aoa-mq-ack:<id>:<action>[:<arg>]","answers":[<action>]}]`
        tick 의 consume_inbox() 가 이 시그니처만 소비하므로 별도 종결 경로가 생기지 않는다.

        ⚠️ **여기서 큐 파일을 직접 고치지 않는다.** 상태 전이는 tick 의 finalize() 단일
        지점이 소유한다 — 두 곳이 쓰면 ack_count·status 가 조용히 갈라진다.
        """
        try:
            ln = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(ln).decode("utf-8")) if ln else {}
        except Exception as e:
            self._send_json(400, {"ok": False, "error": "본문 파싱 실패: %s" % e})
            return
        q = (payload or {}).get("question", "")
        if not isinstance(q, str) or not q.startswith("aoa-mq-ack:"):
            self._send_json(400, {"ok": False, "error": "시그니처 불일치(aoa-mq-ack: 필요)"})
            return
        parts = q.split(":")
        if len(parts) < 3 or not parts[1] or parts[2] not in (
                "start", "confirm", "dismiss", "ack", "defer", "snooze"):
            self._send_json(400, {"ok": False, "error": "action 이 유효하지 않음: %s" % q})
            return
        try:
            fp, consumed, lock, lock_note = _mq_ack_submit(q, parts[1], parts[2])
        except OSError as e:
            self._send_json(500, {"ok": False, "error": "inbox 기록 실패: %s" % e})
            return
        # Issue568 — [진행] 은 착수 승인이자 즉시 기동 지시다. 소비됐을 때만 대상 prj 에서 띄운다
        launch = _mq_launch_after_start(parts[1], consumed) if parts[2] == "start" else None
        self._send_json(200, {"ok": True, "queued": q, "inbox": fp, "consumed": consumed,
                              "launch": launch, "lock": lock, "lock_note": lock_note,
                              "note": ("상태 전이 완료" if consumed
                                       else "접수됨 — 다음 tick 이 소비한다")})

    def _handle_mq_decide(self, parsed):
        """Issue738_2: POST /mq-decide {id, status: done|rejected, result, launch?, anchor?} — /mq [컨펌] 의 결정 버튼.

        검증·순서(결정 기록 → start 승인 → launch)·helper 호출은 `mq.mq_decide_apply` 한 곳이 소유한다.
        여기는 localhost 게이트와 start 접수(`_mq_ack_submit` — /mq-ack 와 같은 inbox·consume 경로)만 맡는다.
        Req·fbotreq·mq 파일을 직접 고치지 않는다. 결정은 되돌릴 수 없으니 `/mq-decision-form` 과 같은 등급으로 막는다."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"ok": False, "error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return
        body = body if isinstance(body, dict) else {}

        def ack_start(mid):
            try:
                return _mq_ack_submit("aoa-mq-ack:%s:start" % mid, mid, "start")[1]
            except OSError:
                return False
        code, res = mq.mq_decide_apply(body.get("id"), body.get("status"), body.get("result"), bool(body.get("launch")),
                                       ack_start, anchor=body.get("anchor") or None)
        self._send_json(code, res)

    def _handle_mq_decision_form(self, parsed):
        """Issue738_4: POST /mq-decision-form — 결정 묶음 폼 렌더러(계약 `_doc_arch/mq-decision-bundle-form.md` «폼 렌더 (hub)»).

        body = 입력 JSON(`mq-decision-bundle/1`) · `?dry=1` 이면 등록·파일 쓰기 없이 `form_html` 만 돌려준다(테스트용).
        검증·큐 대조·카드 렌더는 `mq` 모듈 한 곳, a 문서 → `/register-doc` 경로 → `/ask-register` 본체(ask.register_pending)
        순으로 **기존 경로를 재사용만** 한다. localhost only(`/ask-register` 와 같은 등급)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        decisions, err = mq._mq_decision_validate(body)
        if err:
            self._send_json(400, {"error": err})
            return
        cards, excluded = mq._mq_decision_plan(decisions)
        if not cards:
            self._send_json(200, {"ok": True, "count": 0, "excluded": excluded})
            return
        dry = (parse_qs(parsed.query or "").get("dry") or [""])[0] in ("1", "true")
        owner = mq.queue_owner_cwd()
        if dry:
            with projects_lock:   # dry 는 부작용 0 — 토큰을 새로 민팅하지 않는다(미등록이면 자리표시)
                token = (projects.get(cwd_hash(owner)) or {}).get("token", "")
        else:
            _, token, _, _ = _register_project(owner)
        answer_url = "/answer?cwd=%s&token=%s&sid=%s" % (quote(owner, safe=""), token, mq.MQ_DECISION_SID)
        try:
            form_html = mq._mq_decision_form_html(cards, answer_url, owner)
        except RuntimeError as e:
            self._send_json(500, {"error": str(e)})
            return
        doc_md = mq._mq_decision_doc_md(cards, excluded, (body or {}).get("source", ""))
        if dry:
            self._send_json(200, {"ok": True, "count": len(cards), "excluded": excluded,
                                  "form_html": form_html, "doc_md": doc_md})
            return
        # a 문서 — tick HTM_DIR 판정(htm 우선, 구 z_htm 폴백)과 같은 폴더의 고정 파일명. 회차마다 새 파일을 내지 않는다
        htm_dir = os.path.join(owner, "_doc_work", "htm")
        if not os.path.isdir(htm_dir) and os.path.isdir(os.path.join(owner, "_doc_work", "z_htm")):
            htm_dir = os.path.join(owner, "_doc_work", "z_htm")
        doc_path = os.path.join(htm_dir, mq.MQ_DECISION_DOC_NAME)
        try:
            os.makedirs(htm_dir, exist_ok=True)
            with open(doc_path, "w", encoding="utf-8") as fh:
                fh.write(doc_md)
        except OSError as e:
            self._send_json(500, {"error": "a 문서 기록 실패: %s" % e})
            return
        doc_path = os.path.realpath(doc_path)
        title = "결정 대기 %d건" % len(cards)
        _registry_put_doc("htm", doc_path, owner, title)
        resp = ask.register_pending(doc_path, owner, mq.MQ_DECISION_SID, title, form_html)
        out = {"ok": True, "count": len(cards), "ask_id": resp["id"], "url": resp["url"], "excluded": excluded}
        if "delivered" in resp:
            out["delivered"] = resp["delivered"]
        self._send_json(200, out)

    def _handle_mq_ack_batch(self, parsed):
        """Issue703: POST /mq-ack-batch {items:[{id, action, days?}]} — /mq 체크박스 일괄 처리.

        단건 /mq-ack 와 **같은 inbox·같은 파일 형식**(tick 계약 변경 0)으로 항목마다 1파일을 쓰고 consume 을
        한 번만 태운다. 본체는 `mq._mq_ack_batch` — 검증·기록·소비 판정이 거기 한 곳이다."""
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return
        owner = mq.queue_owner_cwd()   # /mq-ack 와 같은 큐 소유 cwd
        res = mq._mq_ack_batch((body or {}).get("items"), os.path.join(INBOX_ROOT, cwd_hash(owner), "aoa-mq"))
        self._send_json(200 if res.get("ok") else 400, res)

    def _handle_mq_progress(self, parsed):
        """Issue568 — /mq 의 ⏳[▶ 재개]·🔨[⏸ 대기로]·🙋[승인]. prj3 helper 얇은 래퍼(전이·판정 복제 금지)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"ok": False, "error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return
        helper = _mq_progress_helper()
        if not helper:
            self._send_json(503, {"ok": False, "error": "aoa-mq-progress.sh helper 없음"})
            return
        cmd, err = _mq_progress_cmd(helper, body)
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except Exception as e:
            self._send_json(500, {"ok": False, "error": str(e)})
            return
        ok = r.returncode == 0
        self._send_json(200 if ok else 422, {"ok": ok, "rc": r.returncode, "out": _mq_first_line(r.stdout),
                                             "error": "" if ok else (_mq_first_line(r.stderr) or _mq_first_line(r.stdout))})

    def _handle_mq_page(self, parsed):
        """Issue420: aoa-mq 전용 관리 페이지. 목록만 있던 종전 mq_list_*.htm 과 달리
        필터(속성·키워드)·정렬·처리 액션을 갖춘다.

        🔑 ack 는 **기존 `/answer?sid=aoa-mq` 를 재사용**한다. tick 의 consume_inbox() 가
        `aoa-mq-ack:<id>:<action>[:<arg>]` 시그니처를 소비하므로, 여기서 별도 종결 API 를
        만들면 배관이 둘로 갈라져 어느 쪽이 정본인지 알 수 없게 된다.
        ⚠️ 액션은 **즉시 종결이 아니다** — inbox 에 접수되고 다음 tick 이 소비한다.
        화면이 "접수됨"과 "종결됨"을 구분해 보여야 사용자가 눌렀는데 안 변한다고 오해하지 않는다.
        """
        body = _MQ_PAGE_HTML
        enc = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(enc)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(enc)

    def _handle_mq_doc(self, parsed):
        """Issue565: GET /mq-doc?id=<id> — mq 1건을 `..show` 와 같은 md-doc 셸로 serve.

        md 는 `_mq_item_md` 가 큐 JSON 에서 즉석 조립한다(파일 미생성). 셸·shim·CSP 는
        `/md-doc` 과 같은 `_send_md_html` 한 벌 — 헤더·다크모드·링크 복사·닫기가 갈리지 않는다.
        registry 화이트리스트 대신 id 형식 검증이 문을 지킨다(`_mq_find_item`)."""
        mid = (parse_qs(parsed.query).get("id") or [""])[0].strip()
        try:
            item, fp = _mq_find_item(mid)
        except ValueError:
            self._send_json(400, {"error": "invalid mq id"})
            return
        except RuntimeError as e:
            self._send_json(500, {"error": str(e)})
            return
        if item is None:
            self._send_json(404, {"error": "mq %s 없음 — queue·queue_done 어디에도 없다" % mid})
            return
        subs = mq._mq_subscribers_batch([item]).get(mid)       # Issue704 — 받는 곳(prj3 lib 판정 그대로)
        md_text = _mq_item_md(item, target=_mq_target(mid), subs=subs)   # Issue568 — 대상 prj 는 helper 판정 그대로
        title = md_shell.split_frontmatter(md_text)[0].get("title") or ("mq " + mid)
        cwd = _mq_source_cwd(item.get("source"))
        label = project_meta(cwd)["name"] if cwd else "aoa-mq"
        self._send_md_html(md_text, title, fp, cwd, label)

    def _handle_sched_log(self, parsed):
        """Issue580: GET /sched-log?job=<잡>[#N][&run=<pid>] — 잡 로그를 md-doc 셸로 serve.

        md 는 `_sched_log_md` 가 로그 끝부분에서 즉석 조립한다(파일 미생성). 문은 라벨 형식
        검증 + 선언 대조가 지킨다 — 경로는 서버가 선언의 `log` 필드로 조립한다."""
        q = parse_qs(parsed.query)
        label = (q.get("job") or [""])[0].strip()
        run = (q.get("run") or [""])[0].strip()
        if not _sched_log_label(label):
            self._send_json(400, {"error": "invalid job"})
            return
        if run and not re.fullmatch(r"[0-9]{1,10}", run):
            self._send_json(400, {"error": "invalid run (pid 숫자)"})
            return
        data = _schedule_collect(runs=200)
        if not data.get("ok") and not data.get("jobs"):
            self._send_json(502, {"error": data.get("error") or "schedule status 수집 실패"})
            return
        res = _sched_log_md(label, data, run or None)
        if res is None:
            self._send_json(404, {"error": "잡 %s 없음 — schedule.yml 선언에 없다" % label})
            return
        md_text, fp = res
        root = os.path.dirname(os.path.dirname(hub_schedule.SCHEDULE_SH))
        self._send_md_html(md_text, "잡 로그 — " + label, fp, root, "schedule")

    def _handle_sched_result(self, parsed):
        """Issue593: GET /sched-result?job=<잡> — 잡의 «최신 결과 문서» 를 md-doc 셸로 serve.

        경로는 prj3#Issue893 `status --json` 의 `result_latest.path` 에서만 꺼낸다(glob 을 다시 풀지 않는다).
        선언을 신뢰하지 않고 재검증한다 — `$HOME` 하위·실존 일반 파일·민감 파일 아님·`.md`.
        registry·tombstone 에 쓰지 않는다(카드 목록·prune·탭 push 부작용 0)."""
        label = (parse_qs(parsed.query).get("job") or [""])[0].strip()
        parsed_label = _sched_log_label(label)
        if not parsed_label or parsed_label[1] is not None:
            self._send_json(400, {"error": "invalid job"})
            return
        data = _schedule_collect(runs=1)
        if not data.get("ok") and not data.get("jobs"):
            self._send_json(502, {"error": data.get("error") or "schedule status 수집 실패"})
            return
        job = next((j for j in (data.get("jobs") or []) if j.get("name") == label), None)
        if job is None:
            self._send_json(404, {"error": "잡 %s 없음 — schedule.yml 선언에 없다" % label})
            return
        latest = job.get("result_latest") or {}
        raw = latest.get("path") if isinstance(latest, dict) else None
        if not raw:
            self._send_json(404, {"error": "잡 %s 에 최신 결과 없음 (result 미선언 또는 일치 0건)" % label})
            return
        fp = os.path.realpath(os.path.expanduser(str(raw)))
        home = os.path.realpath(os.path.expanduser("~"))
        if (not fp.startswith(home + os.sep) or not os.path.isfile(fp)
                or path_is_sensitive(fp) or not fp.lower().endswith(".md")):
            self._send_json(403, {"error": "결과 문서 열람 불가 (홈 밖·없음·민감·.md 아님)"})
            return
        try:
            with open(fp, encoding="utf-8", errors="replace") as fh:
                md_text = fh.read()
        except OSError as e:
            self._send_json(403, {"error": "읽기 실패: %s" % e})
            return
        self._send_md_html(md_text, "잡 결과 — " + label, fp, "", "schedule")

    def _handle_hub_shell(self, parsed):
        """Issue194: hub 내부 탭 쉘 페이지. 탭 바 + iframe viewport. /hub-events SSE 로
        tab-open 수신 → iframe 탭 생성. tab_close_shortcut 으로 렌더 탭만 닫기(R3)."""
        setting = _load_hub_setting()
        # Issue377: 역방향 funnel. render_tab_mode 가 표면을 결정한다는 계약은 **양방향**이어야
        #   하는데 지금까지 `hub-internal → /hub → /hub-shell`(Issue213, _handle_hub) 한쪽만
        #   있었다. browser-tab 에서 /hub-shell 을 열면 "쓰지 않기로 한 쉘"이 200 으로 뜨고,
        #   그 쉘이 /hub-events 의 tab-open 을 받아 내부 탭을 만드는 동안 hook 은 같은 모드라
        #   OS 새 탭도 연다 → 같은 문서가 두 표면에 중복(사용자 혼란 보고).
        #   → browser-tab 이면 쉘 진입 자체를 /hub 로 되돌려 유효 표면을 1개로 유지한다.
        #   루프 불가: 두 가드의 조건이 배타(`== hub-internal` vs `!= hub-internal`).
        #   쿼리는 전달하지 않는다 — `_shell=1` 이 넘어가면 /hub 가 embed 로 오인해 정방향
        #   가드를 건너뛴다(자기 iframe 용 마커를 top-level 진입에 재사용하게 됨).
        if setting.get("render_tab_mode") != "hub-internal":
            self.send_response(302)
            self.send_header("Location", "/hub")
            self.end_headers()
            return
        shortcut = str(setting.get("tab_close_shortcut", "alt+w"))
        single = "true" if setting.get("hub_single_window", True) else "false"
        # Issue783 B4: 쉘 문구 i18n — HTML 은 {T:key}, JS 는 주입 사전(shell.* 키)
        lang = i18n.norm_lang(setting.get("language"))
        shell_dict = {k: i18n.t(k, lang) for k in _SHELL_I18N_KEYS}
        html = HUB_SHELL_HTML.replace("__SHORTCUT__", json.dumps(shortcut)) \
                             .replace("__SINGLE__", single) \
                             .replace("__I18N__", json.dumps(shell_dict, ensure_ascii=False).replace("</", "<\\/"))
        html = re.sub(r"\{T:([\w.]+)\}", lambda m: _html_escape(i18n.t(m.group(1), lang)), html)
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_hub_rescan(self, parsed):
        """Issue41: 수동 부트스트랩. 등록 프로젝트의 htm 폴더(Issue289: HTM_DIRS 전체) + /tmp/___pm 를 1회 스캔하여
        registry 에 누락된 htm/dash 산출물을 수거(merge, dedup). 자동 호출 없음 —
        hub 의 명시적 버튼 클릭으로만 트리거되는 사용자 액션. 127.0.0.1 trust.
        Issue55: htm 스캔은 HTM_CLEARED tombstone 을 skip(부활 차단, dash 측 Issue54 대칭),
        search_limit 으로 디렉토리당 처리 파일 수를 상한.
        Issue444: 스캔 대상 cwd 를 런타임 `projects`(활성 세션)로만 한정하면 세션이
        끊긴 프로젝트의 htm 은 영구히 되살릴 수 없다(prune 은 세션 무관하게 도는데
        복구만 세션 의존이라 비대칭). 활성 세션 cwd 와 등록 프로젝트 SSOT(`projects/`)
        전체를 합쳐서 스캔한다."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        with projects_lock:
            snap = list(projects.items())
        now = time.time()
        # Issue55: 전체 제거한 htm 은 재스캔으로 부활시키지 않음. tombstone skip set
        #   으로 _scan_htm_docs_in 후보에서 제외 — 해제는 register-doc(생산자) 전용.
        with registry_lock:
            htm_skip = set(load_registry(HTM_CLEARED))
        search_limit = _load_hub_setting()["search_limit"]
        dash_found, htm_found = [], []
        cwds = {p.get("cwd", "") for _, p in snap if p.get("cwd")}
        cwds.update(_registered_project_dirs())
        for cwd in cwds:
            if not (cwd and os.path.isdir(cwd)):
                continue
            for d in self._scan_dashes(cwd):
                dash_found.append({"path": d["path"], "cwd": cwd,
                                   "title": d.get("title") or "", "registered_at": now})
            for doc in self._scan_htm_docs(cwd, htm_skip, search_limit):
                htm_found.append({"path": doc["path"], "cwd": cwd,
                                  "title": doc.get("title") or "", "registered_at": now})
        for d in self._scan_tmp_dashes():
            dash_found.append({"path": d["path"], "cwd": "",
                               "title": d.get("title") or "", "registered_at": now})
        for doc in self._scan_tmp_htm_docs(htm_skip, search_limit):
            htm_found.append({"path": doc["path"], "cwd": "",
                              "title": doc.get("title") or "", "registered_at": now})
        added = {}
        with registry_lock:
            dash_tomb = set(load_registry(DASH_CLEARED))
            for kind, reg_path, found in (("dash", DASH_REGISTRY, dash_found),
                                          ("htm", HTM_REGISTRY, htm_found)):
                entries = load_registry(reg_path)
                existing = {e.get("path") for e in entries}
                n = 0
                for f in found:
                    # Issue54: 명시 닫힌 dash 는 rescan 으로 부활시키지 않는다
                    #   (htm 과 달리 recover 안 함 — 해제는 생산자 register-doc 전용).
                    if kind == "dash" and f["path"] in dash_tomb:
                        continue
                    if f["path"] not in existing:
                        entries.append(f)
                        existing.add(f["path"])
                        n += 1
                if n:
                    save_registry(reg_path, entries)
                added[kind] = n
        log(f"POST /hub-rescan — added htm={added['htm']} dash={added['dash']}")
        self._send_json(200, {"status": "ok", "added": added})

    def _handle_hook_event(self, parsed):
        """Issue42: Claude Code hook 이벤트 수신 → 활동 피드 버퍼에 newest-first 적재.
        body: {event, cwd, summary, detail, ts}. project_meta(cwd) 로 name·color 보강.
        127.0.0.1 trust → 토큰 미요구. body 64KiB 상한 (_read_json_body 기본)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        event = (body.get("event") or "").strip()
        cwd = (body.get("cwd") or "").strip()
        if not event:
            self._send_json(400, {"error": "event required"})
            return
        if not cwd:
            self._send_json(400, {"error": "cwd required"})
            return
        cwd = os.path.abspath(os.path.expanduser(cwd))
        meta = project_meta(cwd)
        now = time.time()
        item = {
            "event": event,
            "cwd": cwd,
            "cwd_hash": meta["cwd_hash"],
            "name": meta["name"],
            "color": meta["color"],
            "emoji": meta["emoji"],
            "summary": (body.get("summary") or "").strip()[:300],
            "detail": (body.get("detail") or "").strip()[:8000],
            "ts": int(body.get("ts") or now),
            "id": str(int(now * 1000)),
        }
        # Issue757: Notification 의 종류(idle_prompt·permission_prompt …) — R2 가 묻는 것 있는 대기만 고른다
        ntype = str(body.get("notification_type") or "").strip()[:40]
        if ntype:
            item["notification_type"] = ntype
        with feed_lock:
            buf = _feed_buffer_synced()
            buf.appendleft(item)
            count = len(buf)
        persist_feed()
        # Issue132: session_end → 해당 live 세션 즉시 prune. 종전엔 SessionEnd 훅이
        #   event=session_end + sid 를 보내도 본 핸들러가 피드에만 적재하고 sessions
        #   테이블은 건드리지 않아, VSCode 가 세션 종료 후에도 claude 프로세스를 살려두면
        #   (_pid_alive True) live 카드가 영구 잔존했다. sid 단위로 entry 를 제거해
        #   SessionEnd 훅을 실효화한다 (pid kill 아님 — 등록 해제만).
        if event == "session_end":
            sid = str(body.get("sid", "")).strip()
            if sid:
                h = cwd_hash(cwd)
                with sessions_lock:
                    pruned = sessions.pop((h, sid), None) is not None
                if pruned:
                    persist_sessions()
                    log(f"POST /hook-event — session_end pruned live session hash={h} sid={sid}")
        # Issue353_3 M3: Stop(턴 종료) 시점에 서버가 **메일박스를 실측해** 이번 턴이
        #   아카이브 임계를 넘는지 판정하고, 넘으면 최종본 md 를 자동 생성한다.
        #   판정 주체가 LLM 이 아니라 규칙 엔진이므로 지시문 드리프트가 없다.
        gate = None
        if event in ("stop", "session_stop", "turn_end"):
            sid = str(body.get("sid", "")).strip()
            if sid:
                # `..show`/`..text` 턴 단발 오버라이드 — 훅이 실어 보내면 설정보다 우선.
                # 사용자 의사가 임계 판정을 이긴다(arch G안 오버라이드 규약).
                override = str(body.get("render_override", "")).strip().lower()
                if override not in ("show", "text"):
                    override = ""
                gate = self._archive_turn_if_over_threshold(cwd, sid, override)
        log(f"POST /hook-event — event={event} cwd={cwd} (feed={count})")
        out = {"status": "ok", "count": count}
        if gate:
            out["gate"] = gate
        self._send_json(200, out)

    def _archive_turn_if_over_threshold(self, cwd: str, sid: str, override: str = ""):
        """Issue353_3 M3: 턴 종료 시 게이트 판정 + 임계 초과 시 아카이브 md 생성.

        게이트 재료는 **메일박스 실측**이다(M2 전제). 이번 턴 범위는 마지막 `turn`
        블록 이후의 블록들이며, 그 안의 assistant 텍스트만 분량·리치 요소 판정에 쓴다.

        표시 모드별 효과(arch 1.2):
        * `live-tab`  — 라이브 뷰는 이미 상시 표시 중이므로 게이트는 **아카이브 생성
          여부**만 정한다.
        * `browser-tab` — 임계를 넘은 **이 시점에** 문서를 만들고 그 URL 을 돌려준다
          (턴 시작 일괄 오픈 없음 → 선오픈·후생략 모순이 생기지 않는다).

        실패는 전부 fail-soft 다 — 아카이브가 없다고 사용자의 턴이 막히면 안 된다.
        """
        try:
            path = _resolve_session_jsonl(cwd, sid)
            if not path:
                return None
            box = mailbox.get_box(cwd_hash(cwd), sid, path)
            if box.changed():
                box.sync()
            blocks = list(box.blocks)
            # 이번 턴 = 마지막 turn 마커 이후
            last_turn_idx = -1
            for i in range(len(blocks) - 1, -1, -1):
                if blocks[i].get("kind") == "turn":
                    last_turn_idx = i
                    break
            turn_blocks = blocks[last_turn_idx + 1:] if last_turn_idx >= 0 else blocks
            question = blocks[last_turn_idx]["text"] if last_turn_idx >= 0 else ""
            setting = _load_hub_setting()
            level = setting.get("auto_render", "page")
            decision = render_gate.decide(turn_blocks, level,
                                          created_docs=self._turn_doc_count(cwd),
                                          override=override)
            result = {"render": decision["render"], "reason": decision["reason"],
                      "level": decision["level"], "lines": decision["metrics"]["lines"]}
            if not decision["render"]:
                log(f"POST /hook-event — gate skip ({decision['reason']}) cwd={cwd}")
                return result
            out = self._write_turn_archive(cwd, sid, question, turn_blocks)
            if out:
                result["archive"] = out
                log(f"POST /hook-event — gate archive ({decision['reason']}): {out}")
            return result
        except Exception as e:                     # fail-soft — 턴을 막지 않는다
            log(f"POST /hook-event — gate failed (무시): {e}", "WARNING")
            return None

    def _turn_doc_count(self, cwd: str) -> int:
        """`doc` 단계 재료 — 이번 턴에 생성·갱신된 문서 산출물 수(최근 5분 내 registry).

        registry 는 생산자가 `register-doc` 로 등록한 것만 담으므로, 여기서 세는 것은
        **hub 에 노출된 산출물**이다. 임의 파일 생성을 훑지 않는다(권한·성능 양쪽 이유).
        """
        try:
            now = time.time()
            with registry_lock:
                entries = load_registry(HTM_REGISTRY)
            n = 0
            for e in entries:
                if e.get("cwd") != cwd:
                    continue
                p = e.get("path") or ""
                try:
                    if p and os.path.isfile(p) and now - os.path.getmtime(p) < 300:
                        n += 1
                except OSError:
                    continue
            return n
        except Exception:
            return 0

    def _write_turn_archive(self, cwd: str, sid: str, question: str, blocks) -> str:
        """턴 최종본을 md 아카이브로 저장하고 `/register-doc` 와 같은 경로로 등록.

        경로·파일명은 htm 수명주기 규약을 그대로 따른다(`_doc_work/htm/hub_htm_*`) —
        `doc-work-archive` 스킬의 age·keep-N 정리 대상에 자동으로 포함되기 위해서다.
        별도 수명주기를 만들면 정리되지 않는 파일 더미가 생긴다.
        """
        # Issue394: 파일로 굳기 **전에** 토큰을 지운다. 라이브 뷰 URL(`?token=…`)이
        # 응답 본문에 섞이면 아카이브가 곧 자격증명 파일이 된다 — 실측 2건 발생.
        texts = [redact_tokens(b.get("text", "")) for b in blocks if b.get("kind") == "text"]
        if not texts:
            return ""
        out_dir = os.path.join(cwd, "_doc_work", "htm")
        if not os.path.isdir(out_dir):
            return ""      # htm 폴더가 없는 프로젝트 — 생성하지 않는다(pm-check 소관)
        # 파일명 유일성 — 초 단위 timestamp 만으로는 같은 초에 끝난 두 턴이 같은 이름을
        # 얻어 앞의 것이 덮인다. seq 는 **세션별** 카운터라 세션이 다르면 또 겹치므로
        # (실측: 두 픽스처 세션이 나란히 seq=2) sid 조각까지 넣어야 유일해진다.
        ts = time.strftime("%Y%m%d_%H%M%S")
        last_seq = blocks[-1].get("seq", 0) if blocks else 0
        sid_frag = re.sub(r"[^A-Za-z0-9]", "", sid)[:8] or "sess"
        name = f"hub_htm_{ts}_a_turn-{sid_frag}-{last_seq}.md"
        path = os.path.join(out_dir, name)
        # title 도 사용자 입력 유래라 같은 그물을 통과시킨다 (frontmatter 로도 파일에 남는다)
        title = redact_tokens((question or "세션 턴 기록").strip().replace("\n", " "))[:80]
        head = (f"---\ntitle: {title}\nsid: {sid}\n---\n\n"
                f"> 이 문서는 hub 서버가 턴 종료 시 자동 생성한 아카이브입니다"
                f" (Issue353_3 렌더 게이트).\n\n")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(head + "\n\n".join(texts) + "\n")
        except OSError as e:
            log(f"gate archive write failed: {e}", "WARNING")
            return ""
        with registry_lock:
            entries = [e for e in load_registry(HTM_REGISTRY) if e.get("path") != path]
            entries.append({"path": path, "cwd": cwd, "title": title,
                            "registered_at": time.time(), "sid": sid})
            save_registry(HTM_REGISTRY, entries)
        return path

    def _handle_feed_clear(self, parsed):
        """활동 피드 비우기 — feed_buffer deque + hook-feed.json 디스크 영속 모두 반영.
        ?keep=N 지정 시 newest-first 기준 최신 N개를 보존하고 나머지만 제거,
        keep 미지정/0 → 전체 비움. 127.0.0.1 trust → 토큰 미요구."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        qs = parse_qs(parsed.query)
        try:
            keep = int(qs.get("keep", ["0"])[0])
        except (TypeError, ValueError):
            keep = 0
        if keep < 0:
            keep = 0
        with feed_lock:
            buf = _feed_buffer_synced()
            total = len(buf)
            if keep > 0:
                # deque 는 newest-first → 앞쪽 keep 개가 최신.
                kept = list(buf)[:keep]
                removed = total - len(kept)
                buf.clear()
                buf.extend(kept)
            else:
                removed = total
                buf.clear()
        persist_feed()
        log(f"POST /feed-clear — keep={keep} removed={removed} total={total} "
            f"(feed 버퍼 + hook-feed.json 반영)")
        self._send_json(200, {
            "status": "ok", "keep": keep, "total": total, "removed_count": removed,
        })

    def _handle_ob_open(self, parsed):
        """Issue266: 채팅 http 링크 → Obsidian 점프 브리지 (prj3 ob-* SCAR 보고 링크용).
        VSCode 채팅 webview 는 obsidian:// 커스텀 스킴 앵커를 차단하므로
        http://localhost:9876/ob?path=<절대경로> 를 대신 노출하고, 서버가
        host-local `open "obsidian://open?path=..."` 를 실행해 Obsidian 을 연다.
        (Simple Browser 가 obsidian:// redirect 를 막을 수 있어 302 대신 직접 open.)
        보안: loopback only + $HOME 하위 실존 파일만 허용 (임의 경로 open 차단)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if client_ip not in LOOPBACK_IPS:
            self._send_json(403, {"error": "loopback only"})
            return
        qs = parse_qs(parsed.query or "")
        raw = (qs.get("path", [""])[0] or "").strip()
        if not raw:
            self._send_json(400, {"error": "path required"})
            return
        target = os.path.abspath(os.path.expanduser(raw))
        home = os.path.expanduser("~")
        if not target.startswith(home + os.sep):
            self._send_json(403, {"error": "path outside home"})
            return
        if not os.path.isfile(target):
            self._send_json(404, {"error": "file not found"})
            return
        uri = "obsidian://open?path=" + quote(target)
        try:
            subprocess.Popen(_open_cmd(uri),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log(f"GET /ob — {target}")
        page = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<title>Obsidian으로 이동</title></head>"
            '<body style="font:14px/1.6 -apple-system,sans-serif;padding:2em">'
            f"<p>Obsidian으로 열었음: <code>{html.escape(target)}</code></p>"
            "<p style='color:#888'>이 탭은 닫아도 됨.</p>"
            "<script>setTimeout(function(){window.close()},1500)</script>"
            "</body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def _handle_open_project(self, parsed):
        """Issue42: 피드 항목 제목 클릭 → 해당 프로젝트를 VSCode 로 연다 (cdfv 효과 재현).
        cwd 는 Projects.md 등록 경로 또는 서버 projects 레지스트리 경로일 때만 허용 —
        localhost trust 라도 임의 경로 open 차단. 127.0.0.1 trust → 토큰 미요구."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        cwd = (body.get("cwd") or "").strip()
        if not cwd:
            self._send_json(400, {"error": "cwd required"})
            return
        cwd = os.path.abspath(os.path.expanduser(cwd)).rstrip("/")
        # 화이트리스트: Projects.md 등록 경로 ∪ 서버 projects 레지스트리 경로
        allowed = set(_load_projects_colors().keys())
        with projects_lock:
            allowed.update((p.get("cwd", "") or "").rstrip("/") for p in projects.values())
        if cwd not in allowed:
            self._send_json(403, {"error": "cwd not in registered projects"})
            return
        if not os.path.isdir(cwd):
            self._send_json(404, {"error": "cwd not a directory"})
            return
        # 서브폴더 cwd(ex: unity_base/Examples) 는 등록 프로젝트 루트로 정규화 후 오픈.
        #   원본 cwd 그대로 `open -a VSCode`에 넘기면 이미 열린 루트 워크스페이스 창을
        #   "이미 열림"으로 인식 못 하고 별도 새 창을 띄운다 — 다른 프로젝트가 열린 것처럼 보이는
        #   원인(hub 카드는 _resolve_project_root 로 루트 이름·색을 표시하는데 open 은 원본 cwd 사용).
        matched_root = _resolve_project_root(cwd)
        open_cwd = os.path.expanduser(matched_root.get("path", "")).rstrip("/") if matched_root else ""
        if not open_cwd or not os.path.isdir(open_cwd):
            open_cwd = cwd
        # Issue237: 비루프백 클라이언트 + alias 설정 시 서버 host-local `open` 대신
        #   vscode-remote:// URI 반환 → 브라우저(같은 머신의 VSCode)가 Remote-SSH 창 재사용해 연다.
        if client_ip not in LOOPBACK_IPS:
            alias = (_load_hub_setting().get("ssh_remote_alias") or "").strip()
            if alias:
                uri = _ssh_remote_uri(open_cwd, alias)
                log(f"POST /open-project — remote client={client_ip} → {uri}")
                self._send_json(200, {"status": "remote", "uri": uri, "cwd": open_cwd})
                return
        # Issue762_4: 헤더 배지 등이 sid 를 실으면 그 세션의 호스트로 — Orca 세션이면 Orca 작업 폴더로(실패 → 종전 에디터)
        host = _request_host(body.get("sid"))
        try:
            _open_on_host(host, "open_project", [open_cwd],
                          lambda: subprocess.Popen(_open_cmd(open_cwd, _default_editor()),  # Issue327/466
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                          "POST /open-project")
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log(f"POST /open-project — cwd={cwd} open_cwd={open_cwd} host={host or '-'}")
        self._send_json(200, {"status": "opened", "cwd": open_cwd})

    def _handle_open_prj(self, parsed):
        """Issue294: 프로젝트 맵 노드 클릭 → VSCode 로 그 프로젝트 열기 (GET 브리지).

        왜 POST `/open-project` 를 쓰지 않고 GET 을 새로 두는가 — 맵은 mermaid 가
        렌더하는 SVG 이고, 노드 링크는 `<a href>` 하나로만 표현된다(폼·JS 훅 없음).
        게다가 mermaid 는 `securityLevel: strict` 라 `vscode://` 같은 커스텀 스킴을
        sanitize 하므로 http 앵커여야 한다 — `/ob` 브리지와 같은 해법.

        입력면: **prj 번호 하나뿐**. 경로는 서버가 `projects/<id>` 인덱스에서 조회하므로
        클라이언트가 경로를 넘길 방법이 없다(traversal 불가).

        Issue317(Issue284_2 재발): 애초 `/ob`·`/open-session` 과 같은 loopback 전용
        등급으로 묶었으나, `/open-project`(Issue42/237)는 동일하게 host-local `open`
        을 실행하면서도 `_ip_allowed()`(bind self·allowlist 포함) + 비루프백일 때
        `ssh_remote_alias` 원격 URI 폴백을 쓴다. bind_host 를 비루프백(예: host-1.local
        LAN IP)으로 연 사용자가 `/projects-map` 페이지 자체는 `_ip_allowed()` 로 열람
        가능한데, 정작 노드 클릭(`/open-prj`)만 strict loopback 이라 403 — 페이지는
        뜨고 클릭만 죽는 오작동. `/open-project` 와 동일한 게이트+폴백으로 통일한다.
        """
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        qs = parse_qs(parsed.query or "")
        raw = (qs.get("id", [""])[0] or "").strip()
        # Issue303: 정수 id + 접미 id(9a / 9a1). 패턴이 곧 traversal 방어 —
        # `/`·`.` 이 문법에 없으므로 통과한 값은 경로 조각으로 안전하다.
        if not _PID_RE.match(raw):
            self._send_json(400, {"error": "id must match <int>[<letter>[<int>]] (e.g. 15 or 9a)"})
            return
        idx = os.path.join(REPO_ROOT, "projects", raw)
        if not os.path.isfile(idx):
            self._send_json(404, {"error": f"prj{raw} not registered"})
            return
        try:
            with open(idx, encoding="utf-8") as f:
                target = os.path.expanduser(f.read().strip()).rstrip("/")
        except OSError as e:
            self._send_json(500, {"error": f"index read failed: {e}"})
            return
        if not target or not os.path.isdir(target):
            self._send_json(404, {"error": f"path not found: {target}"})
            return
        # Issue317: /open-project(Issue237) 와 동일 — 비루프백(LAN self bind 등) +
        #   alias 설정 시 host-local open 대신 vscode-remote:// URI 로 응답.
        if client_ip not in LOOPBACK_IPS:
            alias = (_load_hub_setting().get("ssh_remote_alias") or "").strip()
            if alias:
                uri = _ssh_remote_uri(target, alias)
                log(f"GET /open-prj — remote client={client_ip} id={raw} → {uri}")
                self.send_response(302)
                self.send_header("Location", uri)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        host = _request_host(qs.get("sid", [""])[0])   # Issue762_4: sid 가 실리면 그 세션의 호스트로
        try:
            _open_on_host(host, "open_project", [target],
                          lambda: subprocess.Popen(_open_cmd(target, _default_editor()),  # Issue327/466
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                          "GET /open-prj")
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log(f"GET /open-prj — id={raw} → {target} host={host or '-'}")
        # 새 탭이 열린 채 남지 않도록 본문 없이 204 — 맵 페이지는 그대로 유지된다.
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle_open_local(self, parsed):
        """Issue722: md-doc 로컬 링크 → **소속 프로젝트 에디터 창**에서 연다 (GET 브리지 · 204).

        왜 — Issue721 이 로컬 링크를 `vscode://file<abs>` 로 바꿨는데 대상이 폴더면 VSCode 가
        **항상 새 창**을 띄운다. URL 로는 «이미 열린 그 프로젝트 창» 을 지정할 수 없고 브라우저는
        Finder·에디터를 직접 못 부르므로 서버가 대신 연다.
          · 파일 + 등록 프로젝트 안 → 프로젝트 창 보장·전면화 후 그 창에서 파일(`_open_editor_then_uri`,
            `/open-session`·`/open-simple-browser` 와 같은 2단계)
          · 폴더 + 등록 프로젝트 안 → 프로젝트 루트 창 전면화(서브폴더를 그대로 넘기면 새 창 — `/open-project` 주석)
            후 0.5초 뒤 Finder 로 그 폴더(`_reveal_in_file_manager` — 번들 폴더는 `open -R`)
          · 폴더 + 등록 프로젝트 밖 → Finder 만
          · 파일 + 등록 프로젝트 밖 → 종전처럼 에디터로 직접
        게이트 — 같은 머신(`_client_is_self`: 원격에서 누르면 jm4 화면에 뜰 뿐) · `Sec-Fetch-Site`
        cross-site 거부(링크 클릭만으로 실행되는 GET 이라 타 사이트의 `<img src>` 찌르기 차단) ·
        realpath 가 `$HOME` 안·실재. 에디터에 여는 것이지 내용을 내주지 않으므로 dotfile 게이트는 걸지 않는다.
        응답 204 — 링크 이동이 취소돼 문서 페이지가 그대로 남는다(`/open-prj` 와 같은 관례).
        """
        client_ip = self.client_address[0] if self.client_address else ""
        if not _client_is_self(client_ip):
            self._send_json(403, {"error": "same machine only"})
            return
        hdrs = getattr(self, "headers", None)
        site = ((hdrs.get("Sec-Fetch-Site") if hdrs is not None else "") or "").strip().lower()
        if site and site not in ("same-origin", "none"):
            log(f"GET /open-local — Sec-Fetch-Site={site} 거부")
            self._send_json(403, {"error": "cross-site request"})
            return
        qs = parse_qs(parsed.query or "")
        raw = (qs.get("path", [""])[0] or "").strip()
        if not raw or not os.path.isabs(raw):
            self._send_json(400, {"error": "absolute path required"})
            return
        target = os.path.realpath(raw)
        home = os.path.realpath(os.path.expanduser("~"))
        if not target.startswith(home + os.sep):
            self._send_json(403, {"error": "path outside home"})
            return
        if not os.path.exists(target):
            self._send_json(404, {"error": "path not found"})
            return
        line = (qs.get("line", [""])[0] or "").strip()
        line = line if line.isdigit() else ""
        editor = _default_editor()
        root_row = _resolve_project_root(target)
        root = os.path.expanduser(root_row.get("path", "")).rstrip("/") if root_row else ""
        if root and not os.path.isdir(root):
            root = ""
        # Issue762_4: 문서가 실은 sid 의 세션이 Orca 면 Orca 로 연다(파일 = file open · 폴더 = 그 프로젝트 작업 폴더 + Finder).
        #   sid 없음·형식 위반·미등록·다른 호스트·Orca 실패는 아래 종전 경로 그대로.
        host = _request_host(qs.get("sid", [""])[0])

        def _open_file_default():
            if root and editor == "vscode":
                _open_editor_then_uri(root, editor, _vscode_file_uri(target, line))
            elif root:
                _open_target(root, editor, "open-local root")
                _open_target(target, editor, "open-local file")
            else:
                _open_target(target, editor, "open-local file")

        try:
            if os.path.isdir(target):
                # 폴더는 VSCode 탐색기에서 펼칠 외부 수단이 없다(CLI·URL 에 reveal 없음) → 파일 관리자로 보인다.
                # 프로젝트 안이면 그 창을 먼저 전면화하고 0.5초 뒤 Finder 를 띄워 Finder 가 맨 앞에 오게 한다.
                # 프로젝트 밖이면 Finder 만 — 에디터에 폴더를 넘기면 새 창이 뜬다(Issue722 사람 확인 4번).
                if root:
                    _open_on_host(host, "open_project", [root],
                                  lambda: _open_target(root, editor, "open-local dir root"), "GET /open-local dir")
                    _reveal_in_file_manager(target, delay=0.5, what="open-local dir")
                else:
                    _reveal_in_file_manager(target, what="open-local dir")
            else:
                _open_on_host(host, "open_file", [target] + ([line] if line else []),
                              _open_file_default, "GET /open-local file")
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log(f"GET /open-local — {target}{':' + line if line else ''} root={root or '-'} editor={editor} host={host or '-'}")
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle_open_session(self, parsed):
        """Issue131: 활성 세션 카드 행 클릭 → VSCode 의 해당 Claude Code 세션 탭으로 포커스.
        메커니즘: extension URI `vscode://anthropic.claude-code/open?session=<sid>` — 세션이
        현재 열린 워크스페이스(cwd)에 속하고 탭이 열려 있으면 그 탭을 포커스(공식 문서).
        먼저 폴더를 열어 워크스페이스 창을 보장·전면화한 뒤 세션 URI 를 호출한다.
        보안: localhost only + cwd 화이트리스트(open-project 동일) + sid 형식 엄격 검증
        (셸·URI 주입 차단)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        cwd = (body.get("cwd") or "").strip()
        sid = (body.get("sid") or "").strip()
        if not cwd or not sid:
            self._send_json(400, {"error": "cwd and sid required"})
            return
        # sid 엄격 검증 — UUID/영숫자·-·_ 만 (셸·URI 주입 차단)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", sid):
            self._send_json(400, {"error": "invalid sid format"})
            return
        cwd = os.path.abspath(os.path.expanduser(cwd)).rstrip("/")
        allowed = set(_load_projects_colors().keys())
        with projects_lock:
            allowed.update((p.get("cwd", "") or "").rstrip("/") for p in projects.values())
        if cwd not in allowed:
            self._send_json(403, {"error": "cwd not in registered projects"})
            return
        if not os.path.isdir(cwd):
            self._send_json(404, {"error": "cwd not a directory"})
            return
        # 서브폴더 cwd 는 등록 프로젝트 루트로 정규화 후 워크스페이스를 연다 — 세션 URI(uri)는
        # sid 로 탭을 찾으므로 cwd 무관하지만, 앞단 `open -a VSCode` 는 원본(서브폴더) cwd 를
        # 쓰면 이미 열린 루트 창을 "이미 열림"으로 인식 못 해 별개 새 창을 띄운다(다른 프로젝트가
        # 열린 것처럼 보이는 원인 — hub 카드는 _resolve_project_root 로 루트 이름을 표시하는데
        # open 은 원본 cwd 를 써서 실제로는 다른 폴더가 열림).
        matched_root = _resolve_project_root(cwd)
        open_cwd = os.path.expanduser(matched_root.get("path", "")).rstrip("/") if matched_root else ""
        if not open_cwd or not os.path.isdir(open_cwd):
            open_cwd = cwd
        # Issue762_4: Orca 세션 → 그 Orca 터미널로(어댑터 terminal switch). 터미널 핸들 없음·Orca 실패·원격 클라이언트
        #   (원격에서 누르면 jm4 화면의 Orca 가 움직일 뿐이다 — plan Q8)는 대화 기록 뷰어(terminal 열의 대체 경로)로.
        #   종전(Issue762_2)엔 기본 에디터 앱 포커스였다 — «Orca 에서 누른 것이 VSCode 로 열림» 의 마지막 자리.
        #   Issue777: 채팅(native chat) 세션은 터미널 핸들이 없다 — caps.orca_session_id 가 있으면 어댑터에
        #   [핸들(빈 값), 채팅 id, 작업 폴더] 를 넘겨 agent show → worktree activate 로 그 작업 폴더를 앞으로 가져온다
        #   (채팅 탭 포커스 공개 명령은 Orca 에 없음 — prj3#Issue1382). 둘 다 없을 때만 뷰어.
        if _session_host(sid) == "orca":
            _caps = _session_caps(sid)
            handle = str(_caps.get("orca_terminal", "")).strip()
            chat_id = str(_caps.get("orca_session_id", "")).strip()
            if client_ip not in LOOPBACK_IPS:
                why = "원격 클라이언트 — 이 머신의 Orca 를 움직이지 않는다"
            elif not handle and not chat_id:
                why = "세션 기록에 Orca 터미널 핸들·채팅 id 없음"
            else:
                mode, why = _open_on_host("orca", "open_session", [handle, chat_id, open_cwd], None, "POST /open-session")
                if mode == "native":
                    log(f"POST /open-session — Orca {'터미널 ' + handle if handle else '채팅 ' + chat_id} sid={sid}"
                        + (f" · {why}" if why else ""))
                    self._send_json(200, {"status": "opened-host", "host": "orca", "sid": sid,
                                          **({"reason": why} if why else {})})
                    return
            with sessions_lock:
                hs = [h for (h, s) in sessions.keys() if s == sid]
            view = _session_view_url(cwd, sid, hs)
            log(f"POST /open-session — Orca 세션 대화 기록 뷰어로: {why} sid={sid}")
            self._send_json(200, {"status": "viewer", "host": "orca", "sid": sid, "view_url": view, "reason": why})
            return
        uri = f"vscode://anthropic.claude-code/open?session={sid}"
        # Issue542: 세션 딥링크가 없는 에디터(zed)·terminal 세션은 앱 포커스만 한다.
        #   판정은 헤더 버튼 표시와 같은 _session_open_mode — 표시("열기" 없음)와 동작이 갈리지 않게.
        #   (Issue327 의 zed 워크스페이스 열기 분기를 대체. 원격 분기보다 앞 — 종전엔 원격 zed 세션에
        #    vscode:// URI 가 반환됐다.)
        sess_editor, can_open = _session_open_mode(sid)
        if not can_open:
            try:
                subprocess.Popen(_focus_editor_cmd(sess_editor, open_cwd),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:
                self._send_json(500, {"error": f"spawn failed: {e}"})
                return
            log(f"POST /open-session — {sess_editor} app focus only (세션 딥링크 없음) sid={sid}")
            self._send_json(200, {"status": "focused-app", "editor": sess_editor, "sid": sid})
            return
        # Issue237: 원격 클라이언트 + alias 설정 시 클라이언트측 URI 반환.
        #   세션 포커스 URI(uri)는 이미 연결된 워크스페이스 창에서 탭을 포커스한다.
        #   워크스페이스가 안 열려 있을 때를 대비해 folder_uri(vscode-remote)를 함께 반환 —
        #   브라우저 JS 가 folder_uri 로 창을 보장한 뒤 세션 URI 로 포커스한다.
        if client_ip not in LOOPBACK_IPS:
            alias = (_load_hub_setting().get("ssh_remote_alias") or "").strip()
            if alias:
                folder_uri = _ssh_remote_uri(open_cwd, alias)
                log(f"POST /open-session — remote client={client_ip} sid={sid}")
                self._send_json(200, {"status": "remote", "uri": uri,
                                      "folder_uri": folder_uri, "sid": sid})
                return
        try:
            # 워크스페이스 창 보장·전면화 후(0.4s) 세션 URI 로 탭 포커스.
            #   Issue466: 종전 `bash -c 'open -a …; sleep; open …'` 은 `open`·`bash` 를
            #   둘 다 전제해 macOS 전용이었다 → _open_editor_then_uri 로 3축화.
            _open_editor_then_uri(open_cwd, sess_editor, uri)
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log(f"POST /open-session — cwd={cwd} open_cwd={open_cwd} sid={sid}")
        self._send_json(200, {"status": "opened", "sid": sid})

    def _handle_open_simple_browser(self, parsed):
        """Issue216: hub 렌더 문서(htm)를 VSCode Simple Browser 패널에 띄운다.
        VSCode 내장 `simpleBrowser.show` 는 외부 vscode:// URI·CLI 로 직접 호출 불가 →
        전용 확장 finfra.fpm-simple-browser 가 등록한 URI 핸들러를 경유한다:
          open "vscode://finfra.fpm-simple-browser/open?url=<htm-doc URL>"
        보안: localhost only + register-doc 화이트리스트 exact-match(htm-doc 동일 보안 모델).
        임의 경로/외부 URL open 차단. 확장 측에서도 host 화이트리스트 재검증."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        path = (body.get("path") or "").strip()
        if not path:
            self._send_json(400, {"error": "path required"})
            return
        # prj3#Issue500 선택 필드 — a3c5faee 가 `if ask_id:` 만 넣고 읽기를 빠뜨려 브라우저 탭 모드에서 NameError(Issue762_4 에서 발견)
        ask_id = str(body.get("ask") or "").strip()
        # prj3#Issue187 잔여(Issue180 각주) + Issue250:
        #   render_tab_mode:hub-internal 의 유일 표면은 hub-shell — register-doc 이 tab-open
        #   SSE 로 즉시 표시하고, SSE 부재(서버 재시작·탭 freeze) 구간도 폴링 fallback(Issue199)
        #   + 재연결이 복귀 시 수거한다. 종전에는 `_any_hub_shell_alive()` 일 때만 skip 했으나,
        #   Chrome 이 백그라운드 hub-shell 탭을 freeze 하면 lease(ttl 30s)가 즉시 죽어
        #   "shell 없음"으로 오판 → 매 렌더마다 VSCode 강제 전면화(포커스 탈취) + Simple
        #   Browser 중복 표시가 재발했다(Issue250). hub-internal 이면 alive 여부 무관 항상 skip.
        #   Simple Browser 를 표면으로 쓰려면 render_tab_mode: browser-tab + render_target: hub.
        if _load_hub_setting().get("render_tab_mode") == "hub-internal":
            log(f"POST /open-simple-browser SKIP — render_tab_mode=hub-internal "
                f"(hub-shell 이 유일 표면, Issue250) path={path}")
            self._send_json(200, {"status": "skipped-hub-internal", "path": path})
            return
        abs_path = os.path.realpath(os.path.expanduser(path))
        # register-doc 화이트리스트 검증 (htm-doc 동일 패턴)
        with registry_lock:
            reg = load_registry(HTM_REGISTRY)
        reg_paths = set()
        owner_cwd = ""   # Issue232: 매칭 엔트리의 owner 프로젝트 cwd
        owner_sid = ""   # Issue762_4: 매칭 엔트리의 세션 — 호스트 분기
        for e in reg:
            p = e.get("path") or ""
            if p:
                rp = os.path.realpath(p)
                reg_paths.add(p)
                reg_paths.add(rp)
                if abs_path in (p, rp) or path in (p, rp):
                    owner_cwd = (e.get("cwd") or "").rstrip("/")
                    owner_sid = str(e.get("sid") or "")
        if abs_path not in reg_paths and path not in reg_paths:
            log(f"POST /open-simple-browser REJECT — unregistered path: {abs_path}")
            self._send_json(403, {"error": "not a registered htm doc"})
            return
        # prj3#Issue500: md 짝(a모드 산출은 md-first)도 통과 — 조립은 /md-doc 으로.
        #   판정은 /ask-register 와 같은 확장자 축(md ↔ htm/html)이다.
        if not abs_path.endswith((".html", ".htm", ".md")):
            self._send_json(403, {"error": "extension not allowed"})
            return
        if not os.path.isfile(abs_path):
            self._send_json(404, {"error": "file not found"})
            return
        # Simple Browser 에는 raw 문서를 띄운다 — _shell=1 로 hub-shell 302 우회.
        import urllib.parse as _u
        _doc_route = "md-doc" if abs_path.endswith(".md") else "htm-doc"
        doc_url = f"http://127.0.0.1:{PORT}/{_doc_route}?path={_u.quote(abs_path)}&_shell=1"
        if ask_id:
            # 값 검증은 /md-doc·/htm-doc 의 기존 _ask_pending 규약(문서 대조)이 담당 —
            #   여기서 재판정하면 판정이 두 곳으로 갈라진다.
            doc_url += "&ask=" + _u.quote(ask_id)
        # Issue762_4: Orca 세션의 문서는 VSCode Simple Browser(VSCode 전용 표면)로 보내지 않는다 — 그 프로젝트의
        #   Orca 브라우저 칸 탭으로(어댑터 orca_open_doc). 실패하면 바깥 브라우저(open_doc 의 대체 경로).
        if _request_host(owner_sid) == "orca":
            orca_url = doc_url.replace("&_shell=1", "")
            mode, why = _open_on_host("orca", "open_doc", [orca_url],
                                      lambda: subprocess.Popen(_open_cmd(orca_url),
                                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                                      "POST /open-simple-browser")
            log(f"POST /open-simple-browser — Orca 세션 문서 → {mode} path={abs_path}")
            self._send_json(200, {"status": "opened-host" if mode == "native" else "opened-browser",
                                  "host": "orca", "path": abs_path, "reason": why})
            return
        uri = f"vscode://finfra.fpm-simple-browser/open?url={_u.quote(doc_url, safe='')}"
        # Issue232: `open <uri>` 는 macOS 가 frontmost VSCode 창으로 라우팅 →
        #   직전 포커스한 다른 프로젝트 창에 패널이 열리는 문제. owner cwd 가
        #   등록 프로젝트면 그 폴더를 먼저 전면화 후 URI 호출(open-session 동일 패턴).
        # Issue287: owner_cwd 가 프로젝트 루트의 하위 폴더(ex: m2slide/Projects/aTest)일 때
        #   과거엔 `allowed` 정확 일치만 검사해 실패 → target_cwd="" → else 분기로 빠져
        #   frontmost 창(이미 열린 루트 창과 다른 폴더)에 URI 가 라우팅 → 새 창 발생.
        #   open-project/open-session 과 동일하게 _resolve_project_root() 로 등록 루트 정규화.
        target_cwd = ""
        if owner_cwd and os.path.isdir(owner_cwd):
            matched_root = _resolve_project_root(owner_cwd)
            resolved_cwd = (os.path.expanduser(matched_root.get("path", "")).rstrip("/")
                            if matched_root else "")
            allowed = set(_load_projects_colors().keys())
            with projects_lock:
                allowed.update((p.get("cwd", "") or "").rstrip("/") for p in projects.values())
            if resolved_cwd and os.path.isdir(resolved_cwd):
                target_cwd = resolved_cwd
            elif owner_cwd in allowed:
                target_cwd = owner_cwd
        # Issue288: 포커스 탈취 가드. 본 엔드포인트는 클라이언트 JS 호출자가 0건 —
        #   전량 hook 자동 렌더 경로(사용자 제스처 없음)인데 클릭 경로(/open-session)의
        #   전면화 패턴을 그대로 이식해, 백그라운드 세션의 렌더가 사용자가 타이핑 중인
        #   다른 프로젝트 VSCode 창에서 포커스를 빼앗았다. hub 페이지 버튼(/open-project·
        #   /open-session)은 별도 엔드포인트라 이 가드와 무관(전면화 유지가 맞음).
        #   skip 해도 register-doc 등록은 이미 끝나 hub-shell 탭·폴링(Issue199)·채팅
        #   fallback URL 로 수거 가능 → 정보 유실 0.
        focus_mode = (_load_hub_setting().get("simple_browser_focus") or "gate").strip()
        front_proc, front_win = ("", "")
        if focus_mode == "gate":
            front_proc, front_win = _frontmost_app_window()
        skip = _simple_browser_focus_skip(focus_mode, front_proc, front_win, target_cwd)
        if skip:
            log(f"POST /open-simple-browser SKIP — {skip} "
                f"(mode={focus_mode} front='{front_proc}|{front_win}' "
                f"owner='{os.path.basename(target_cwd) if target_cwd else '-'}') path={abs_path}")
            self._send_json(200, {"status": f"skipped-{skip}", "front": front_win,
                                  "owner": os.path.basename(target_cwd) if target_cwd else "",
                                  "path": abs_path})
            return
        try:
            if target_cwd:
                # Simple Browser 는 VSCode 전용 표면 → 에디터 고정 (Issue327: 능력 매트릭스 inline_browser)
                # Issue466: 셸 문자열(`open`·`bash` 전제) → _open_editor_then_uri 로 3축화.
                _open_editor_then_uri(target_cwd, "vscode", uri)
            else:
                subprocess.Popen(_open_cmd(uri),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log(f"POST /open-simple-browser — path={abs_path} owner_cwd={target_cwd or '-'}")
        self._send_json(200, {"status": "opened", "path": abs_path})

    def _handle_open_settings_yml(self, parsed):
        """⚙️ 설정 버튼 — data/hub_setting.yml 을 VSCode 로 연다."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        if not os.path.isfile(settings.HUB_SETTING_FILE):
            self._send_json(404, {"error": "hub_setting.yml not found"})
            return
        try:
            subprocess.Popen(_open_cmd(settings.HUB_SETTING_FILE, _default_editor()),  # Issue327/466
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log("POST /open-settings-yml — hub_setting.yml")
        self._send_json(200, {"status": "opened", "path": settings.HUB_SETTING_FILE})

    def _handle_get_settings(self, parsed):
        """Issue168: GET /api/settings — 현재 yml 값 + schema 반환 (설정 모달 폼 렌더용)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        try:
            mtime = os.stat(settings.HUB_SETTING_FILE).st_mtime
        except FileNotFoundError:
            mtime = 0.0
        # Issue169 Stage2: 필드 설명(comment)을 현재 language 로 번역(settings.field.<key>).
        #   키 부재 시 schema 내장 comment(ko) fallback.
        #   lang 쿼리 파라미터(?lang=ko|en)로 override — 모달 헤더 KO/EN 뷰 토글이 재-fetch 시 사용.
        qs = parse_qs(parsed.query or "")
        lang_q = (qs.get("lang", [None])[0])
        lang = i18n.norm_lang(lang_q if lang_q else _load_hub_setting().get("language"))
        schema = []
        for s in HUB_SETTING_SCHEMA:
            item = dict(s)
            tk = "settings.field." + s["key"]
            tr = i18n.t(tk, lang)
            item["comment"] = s["comment"] if tr == tk else tr
            schema.append(item)
        # 기본값 대비 변경분(연필 ✏️) 판정용 defaults.
        #   1차: hub_setting_org.yml(기본값 SSOT 템플릿) → 2차: HUB_SETTING_DEFAULTS
        #   → 3차: 위젯별 자연기본 추정(select 첫 옵션, toggle→False, number→0, 그 외 "").
        #   org.yml 이 곧 시스템 기본이므로 템플릿 그대로 쓰면 연필 미표시.
        org_defaults = _load_hub_setting_org()
        defaults = {}
        for s in HUB_SETTING_SCHEMA:
            k = s["key"]
            if k in org_defaults:
                defaults[k] = org_defaults[k]
            elif k in HUB_SETTING_DEFAULTS:
                dv = HUB_SETTING_DEFAULTS[k]
                if s["widget"] == "toggle":
                    defaults[k] = bool(dv)
                elif s["widget"] == "number":
                    defaults[k] = int(dv)
                else:
                    defaults[k] = str(dv)
            elif s["widget"] == "toggle":
                defaults[k] = False
            elif s["widget"] == "number":
                defaults[k] = 0
            elif s["widget"] == "select" and s.get("options"):
                defaults[k] = str(s["options"][0])
            else:
                defaults[k] = ""
        self._send_json(200, {
            "values": _load_hub_setting_raw(),
            "schema": schema,
            "defaults": defaults,
            "mtime": mtime,
        })

    def _handle_post_settings(self, parsed):
        """Issue168: POST /api/settings — 변경 diff 를 yml 에 주석 보존 기록."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        payload = body.get("values") if isinstance(body, dict) else None
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "values object required"})
            return
        client_mtime = body.get("mtime") if isinstance(body, dict) else None
        ok, restart_required, code, werr = _write_hub_setting(payload, client_mtime)
        if not ok:
            self._send_json(code, {"error": werr})
            return
        log(f"POST /api/settings — keys={list(payload.keys())} restart={restart_required}")
        self._send_json(200, {"status": "saved", "restart_required": restart_required})

    def _handle_htm_toggle(self, parsed):
        """Project List 토글 버튼 — 프로젝트의 per-cwd htm 상태 파일을 on↔off 플립.
        `..htm start/stop` 과 동일 효과 (STATE_FILE 기록). 시스템 OFF 플래그가 있으면
        effective off 는 유지되나 per-cwd 의도는 기록됨. 등록 프로젝트만 허용."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        path = (body.get("path") or "").strip()
        if not path:
            self._send_json(400, {"error": "path required"})
            return
        abs_cwd = os.path.expanduser(path).rstrip("/")
        # 화이트리스트: Projects.md 등록 경로만 (임의 경로로 state 파일 생성 차단)
        allowed = {os.path.expanduser(r["path"]).rstrip("/") for r in _load_projects_list()}
        if abs_cwd not in allowed:
            self._send_json(403, {"error": "path not in registered projects"})
            return
        state_dir, state_file = _htm_state_file(path)
        # 현재 per-cwd 상태 읽기 (파일 없으면 default on)
        cur = "on"
        try:
            with open(state_file, encoding="utf-8") as f:
                c = f.read().strip()
                if c in ("on", "off"):
                    cur = c
        except (FileNotFoundError, OSError):
            pass
        new = "off" if cur == "on" else "on"
        try:
            os.makedirs(state_dir, exist_ok=True)
            with open(state_file, "w", encoding="utf-8") as f:
                f.write(new)
        except OSError as e:
            self._send_json(500, {"error": f"write failed: {e}"})
            return
        _htm_state_cache_clear()   # Issue352: 방금 쓴 값을 같은 요청에서 되읽어야 함
        off, reason = _htm_state(path)
        log(f"POST /htm-toggle — {abs_cwd} → {new} (effective_off={off})")
        self._send_json(200, {"path": abs_cwd, "state": new, "htm_off": off, "htm_reason": reason})

    def _handle_htm_toggle_all(self, parsed):
        """Project List 헤더 전체 토글 — 등록 프로젝트 전부를 target state(on/off)로 일괄 SET.
        flip 이 아닌 명시적 set 이라 mixed 상태도 일관되게 정렬됨. 등록 프로젝트만 허용."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        target = (body.get("state") or "").strip()
        if target not in ("on", "off"):
            self._send_json(400, {"error": "state must be 'on' or 'off'"})
            return
        # Issue215: 마스터 토글 = 진짜 hub 마스터(`..hub on/off` 동치). per-cwd 만
        #   기록하면 dominant 플래그 `.hub-system-off` 가 모두 마스킹 → 토글 무력.
        #   target=on → 시스템 OFF 플래그 해제, target=off → 시스템 OFF 플래그 생성.
        sys_off_flag = os.path.join(os.path.expanduser("~"), ".claude", ".hub-system-off")
        try:
            if target == "on":
                if os.path.exists(sys_off_flag):
                    os.remove(sys_off_flag)
            else:
                os.makedirs(os.path.dirname(sys_off_flag), exist_ok=True)
                with open(sys_off_flag, "w", encoding="utf-8") as f:
                    f.write("")
        except OSError as e:
            log(f"POST /htm-toggle-all — system flag {target} failed: {e}")
            self._send_json(500, {"error": f"system flag update failed: {e}"})
            return
        results = []
        for r in _load_projects_list():
            path = r["path"]
            state_dir, state_file = _htm_state_file(path)
            try:
                os.makedirs(state_dir, exist_ok=True)
                with open(state_file, "w", encoding="utf-8") as f:
                    f.write(target)
            except OSError as e:
                log(f"POST /htm-toggle-all — write failed {path}: {e}")
                continue
            _htm_state_cache_clear()   # Issue352: 방금 쓴 값 기준으로 재판정
            off, reason = _htm_state(path)
            results.append({"path": os.path.expanduser(path).rstrip("/"),
                            "htm_off": off, "htm_reason": reason})
        log(f"POST /htm-toggle-all — {len(results)} projects → {target}")
        self._send_json(200, {"state": target, "count": len(results), "projects": results})

    def _handle_open_projects_md(self, parsed):
        """Project List 팝업의 'VSCode로 수정' — Projects.md 를 VSCode 로 연다 (고정 경로)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        if not os.path.isfile(PROJECTS_MD):
            self._send_json(404, {"error": "Projects.md not found"})
            return
        try:
            subprocess.Popen(_open_cmd(PROJECTS_MD, _default_editor()),  # Issue327/466
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self._send_json(500, {"error": f"spawn failed: {e}"})
            return
        log("POST /open-projects-md — Projects.md")
        self._send_json(200, {"status": "opened", "path": PROJECTS_MD})

    def _handle_issue(self, parsed):
        """Issue66: GET /issue?prj=N&id=M — ___pm projects/{N} 경로 해석 후
        해당 프로젝트 Issue.md 에서 ## Issue{M}: 섹션 추출 → HTML 반환.
        prj 는 숫자만 허용 (path traversal 방어). id 는 숫자[_숫자]* 형식."""
        qs = parse_qs(parsed.query or "")
        prj_vals = qs.get("prj", [])
        id_vals = qs.get("id", [])
        if not prj_vals or not id_vals:
            self._send_json(400, {"error": "prj and id are required"})
            return
        prj = prj_vals[0].strip()
        issue_id = id_vals[0].strip()
        # path traversal 방어 — prj 는 정수 id 또는 접미 id(9a / 9a1, Issue303).
        # 문법에 `/`·`.` 이 없으므로 통과한 값은 경로 조각으로 안전하다.
        if not _PID_RE.match(prj):
            self._send_json(400, {"error": "prj must match <int>[<letter>[<int>]] (e.g. 15 or 9a)"})
            return
        # id 검증 — 숫자 또는 숫자_숫자(서브이슈) 형식만
        if not re.fullmatch(r"\d+(?:_\d+)*", issue_id):
            self._send_json(400, {"error": "id must be numeric (e.g. 84 or 84_2)"})
            return
        # projects/{N} 파일에서 경로 읽기
        proj_file = os.path.join(REPO_ROOT, "projects", prj)
        if not os.path.isfile(proj_file):
            self._send_json(404, {"error": f"project {prj} not found"})
            return
        try:
            with open(proj_file, encoding="utf-8") as f:
                proj_path = f.read().strip()
        except Exception as e:
            self._send_json(500, {"error": f"read project file failed: {e}"})
            return
        # projects/{N} 파일 값은 ~/... 형식이 흔함 → expanduser 필수
        proj_path = os.path.expanduser(proj_path)
        if not proj_path or not os.path.isabs(proj_path):
            self._send_json(404, {"error": "invalid project path"})
            return
        # Issue.md 경로
        issue_md = os.path.join(proj_path, "Issue.md")
        if not os.path.isfile(issue_md):
            self._send_json(404, {"error": "Issue.md not found"})
            return
        # ## Issue{M}: 헤더 섹션 추출
        try:
            with open(issue_md, encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            self._send_json(500, {"error": f"read Issue.md failed: {e}"})
            return
        # 헤더 패턴: ## Issue{id}: 또는 ## Issue{id} (공백 포함)
        header_pattern = re.compile(
            r'^(## Issue' + re.escape(issue_id) + r'[:\s].*)', re.MULTILINE)
        m = header_pattern.search(content)
        if not m:
            self._send_json(404, {"error": f"Issue{issue_id} not found in Issue.md"})
            return
        start = m.start()
        # 다음 ## 또는 # 섹션까지 추출
        end_pattern = re.compile(r'^#{1,2} ', re.MULTILINE)
        end_m = end_pattern.search(content, start + 1)
        section = content[start:end_m.start()].rstrip() if end_m else content[start:].rstrip()
        # 간단한 HTML 렌더
        section_html = html.escape(section)
        body_html = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<link rel="icon" href="/fpm-icon.png">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Issue{html.escape(issue_id)} — prj {html.escape(prj)}</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", sans-serif;
  background: #fff; color: #111; margin: 0; padding: 1.5rem; line-height: 1.7; }}
pre {{ background: #f5f5f5; padding: 1rem; border-radius: 4px; overflow-x: auto;
  white-space: pre-wrap; word-break: break-word; }}
</style>
</head>
<body>
<pre>{section_html}</pre>
</body>
</html>"""
        body_bytes = body_html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body_bytes)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body_bytes)
        log(f"GET /issue — prj={prj} id={issue_id} len={len(section)}")

    def _handle_register_pid(self, parsed):
        """Issue16: runner가 자신의 PID를 cwd_hash에 등록 (stop 권한 대상이 됨)."""
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        try:
            pid = int(body.get("pid"))
        except (TypeError, ValueError):
            self._send_json(400, {"error": "missing or invalid pid"})
            return
        if pid <= 0:
            self._send_json(400, {"error": "pid must be positive"})
            return
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            self._send_json(404, {"error": "pid not running"})
            return
        except PermissionError:
            self._send_json(403, {"error": "pid owned by other user"})
            return
        h = cwd_hash(cwd)
        with pids_lock:
            pids.setdefault(h, set()).add(pid)
        persist_pids()  # Issue63: 재시작 후 /control 복구
        log(f"POST /register-pid — hash={h} pid={pid}")
        self._send_json(200, {"status": "registered", "pid": pid, "cwd_hash": h})

    def _handle_control(self, parsed):
        """Issue16: 등록된 runner PID 정지 (TERM → 2s → KILL)."""
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        action = body.get("action")
        if action not in ("stop", "kill_pane", "refresh", "remove", "approve"):
            self._send_json(400, {"error": f"unknown action: {action}"})
            return
        h = cwd_hash(cwd)
        # Issue66: remove action — supervisor PID 에 SIGUSR2 + tombstone.
        # pid 필드 불필요 (supervisor pid 는 content-authoritative 추출). 이 분기로 조기 반환.
        if action == "remove":
            self._handle_control_remove(body, cwd, h)
            return
        # Issue66 Phase 7: approve action — 큐 dashboard 승인 게이트 마커 파일 생성.
        # pid 불필요 (마커 파일 경유로 supervisor 가 진행 판단). 이 분기로 조기 반환.
        if action == "approve":
            self._handle_control_approve(body, cwd, h)
            return
        try:
            pid = int(body.get("pid"))
        except (TypeError, ValueError):
            self._send_json(400, {"error": "missing or invalid pid"})
            return
        # Issue138: kill_pane 은 window_name(tmux window) 대상 — runner pid liveness 무관.
        #   registration 게이트 앞에서 처리해야 done(runner pid dead) 후에도 잔존 window 종료 가능.
        #   기존엔 dead pid → 게이트의 already_dead 조기반환에 막혀 window 가 살아남던 버그.
        #   cwd+token 인증은 함수 상단에서 이미 통과 → window kill 권한 충분.
        if action == "kill_pane":
            window_name = (body.get("window_name") or "").strip()
            # Issue183: 한글/유니코드 window명도 허용. 기존 ASCII-only 화이트리스트
            #   (`^[a-zA-Z0-9_.:-]+$`)는 `_테스트` 등 한글 window 를 tmux 도달 전 400 으로
            #   거부했다. subprocess 는 list 인자(shell=False)라 셸 인젝션은 없으나, tmux
            #   `-t pm:<name>` 타깃 파싱 보호용으로 제어문자·공백·셸 메타문자만 블랙리스트로
            #   거부하고 그 외(한글 포함)는 통과시킨다.
            if (not window_name or len(window_name) > 200
                    or re.search(r'''[\x00-\x1f\x7f\s;$`'"()&|<>\\]''', window_name)):
                self._send_json(400, {"error": "invalid window_name"})
                return
            try:
                result = subprocess.run(
                    ["tmux", "kill-window", "-t", f"pm:{window_name}"],
                    capture_output=True, timeout=5, text=True
                )
            except (subprocess.TimeoutExpired, FileNotFoundError) as e:
                self._send_json(500, {"error": f"tmux exec failed: {e}"})
                return
            if result.returncode != 0:
                # window 가 이미 없으면(완료 후 정리됨) graceful 200 — 사용자 입장 목적 달성.
                stderr = result.stderr.strip()
                if "can't find window" in stderr or "no such window" in stderr.lower():
                    with pids_lock:
                        pids.get(h, set()).discard(pid)
                    persist_pids()
                    self._send_json(200, {"status": "already_gone", "window": window_name})
                    return
                self._send_json(500, {"error": f"tmux kill-window failed: {stderr}"})
                return
            with pids_lock:
                pids.get(h, set()).discard(pid)
            persist_pids()  # Issue63
            log(f"POST /control — killed pane window={window_name} hash={h} pid={pid}")
            self._send_json(200, {"status": "killed_pane", "window": window_name, "pid": pid})
            return
        with pids_lock:
            registered = pid in pids.get(h, set())
        # Issue64: pids 레지스트리는 /register-pid 1회성 + pids.json 휘발(빈 {}로
        #   재시작)로 live runner 가 누락될 수 있다. dashboard 세션 data content 의
        #   runner pid 는 매 iter 갱신되는 authoritative 신호 → 등록 게이트 fallback
        #   으로 인정하고 레지스트리에 self-heal. 활성 세션 카드 ✕ 버튼이 403 으로
        #   실패하던 문제 해소.
        if not registered and pid in _session_runner_pids(h):
            registered = True
            with pids_lock:
                pids.setdefault(h, set()).add(pid)
            persist_pids()
            log(f"POST /control — pid={pid} self-healed into registry "
                f"(authoritative dash runner) hash={h}")
        if not registered:
            # Issue63: 미등록 pid — 죽은 runner 면 graceful 200(already_dead), 살아있으면 403.
            #   pids 영속화(Issue63 Fix A)로 정상 케이스 대부분 복원되나, runner 가
            #   /register-pid 전 죽었거나 외부 종료된 경우 미등록 상태가 남는다.
            #   죽은 runner 에 stop 버튼을 눌렀을 때 에러 대신 '이미 종료됨' 으로 응답.
            if not _pid_alive(pid):
                log(f"POST /control — pid={pid} not registered & dead → already_dead hash={h}")
                self._send_json(200, {"status": "already_dead", "pid": pid})
                return
            log(f"POST /control — pid={pid} not registered for hash={h}")
            self._send_json(403, {"error": "pid not registered for this cwd"})
            return
        # Issue27: refresh 분기 — runner SIGUSR1 (sleep 인터럽트 → 즉시 1 iter). 비파괴
        if action == "refresh":
            try:
                how = _board_signal(pid, "refresh")
            except ProcessLookupError:
                with pids_lock:
                    pids.get(h, set()).discard(pid)
                persist_pids()  # Issue63
                self._send_json(404, {"error": "pid dead", "pid": pid})
                return
            except PermissionError:
                self._send_json(403, {"error": "signal permission denied"})
                return
            log(f"POST /control — refresh ({how}) hash={h} pid={pid}")
            self._send_json(200, {"status": "refreshed", "pid": pid, "via": how})
            return
        # Issue138: kill_pane 분기는 registration 게이트 앞으로 이동됨 (위 참조)
        sig_used = None
        try:
            os.kill(pid, signal.SIGTERM)
            sig_used = "TERM"
        except ProcessLookupError:
            with pids_lock:
                pids.get(h, set()).discard(pid)
            persist_pids()  # Issue63
            self._send_json(200, {"status": "already_dead", "pid": pid})
            return
        except PermissionError:
            self._send_json(403, {"error": "kill permission denied"})
            return
        for _ in range(20):
            time.sleep(0.1)
            if not _pid_alive(pid):
                break
        else:
            # 강제 종료도 `_pid_kill` 1지점 (Issue437) — Windows 에 SIGKILL 부재
            if _pid_kill(pid, force=True):
                sig_used = "KILL"
            elif _pid_alive(pid):
                # 종전 `except PermissionError` 자리. 실패 원인을 signal 종류로 좁히지 않고
                # **"여전히 살아 있다" 는 사실**로 보고한다 — 플랫폼마다 실패 예외가 다르다.
                self._send_json(500, {"error": "force kill failed", "pid": pid})
                return
        with pids_lock:
            pids.get(h, set()).discard(pid)
        persist_pids()  # Issue63
        log(f"POST /control — stopped pid={pid} hash={h} signal={sig_used}")
        self._send_json(200, {"status": "stopped", "pid": pid, "signal": sig_used})

    @staticmethod
    def _session_supervisor_pid(h: str, sid: str = ""):
        """Issue66: cwd_hash h 의 dashboard 세션 content 에 기록된 supervisor_pid 추출.
        sid 지정 시 해당 세션 한정. content-authoritative pid 의 단일 파서.
        Issue86: sid 부재 + cwd_hash 내 supervisor_pid 보유 dashboard 가 2개 이상이면
        ambiguous → None 반환 (첫 dashboard 임의 선택 금지 — stale/오대상 SIGUSR2 차단).
        정확히 1개면 그 값. sid 지정 시 세션 키 (h,sid) 가 유일하므로 첫 매치 반환.
        반환 int|None."""
        with sessions_lock:
            snap = list(sessions.items())
        found = []
        for (sh, ssid), entry in snap:
            if sh != h:
                continue
            if sid and ssid != sid:
                continue
            if entry.get("content_type") != "dashboard":
                continue
            try:
                d = json.loads(entry.get("content") or "")
                pid_val = d.get("supervisor_pid")
                if pid_val is not None:
                    found.append(int(pid_val))
            except Exception:
                continue
        if sid:
            return found[0] if found else None
        # sid 부재 — ambiguous(2개 이상)면 임의 선택 금지, content-authoritative 포기
        if len(found) == 1:
            return found[0]
        return None

    def _handle_control_remove(self, body: dict, cwd: str, h: str):
        """Issue66: /control action=remove — 큐 dashboard graceful 제거.
        supervisor pid 는 content-authoritative(queue.yaml 최상위 supervisor_pid 필드)
        — pids 레지스트리·body 값 단독 신뢰 금지 (Issue63·64 반영).
        dead supervisor → 200 {status:already_dead} + tombstone 만 처리 (Issue63 Fix C 패턴)."""
        # dash id/path — tombstone 기록용. body 에 dash_path 또는 sid 로 식별.
        # _handle_unregister_doc 와 동일하게 realpath 정규화하여 tombstone path 일관성 확보.
        dash_path = (body.get("dash_path") or "").strip()
        if dash_path:
            dash_path = os.path.realpath(os.path.expanduser(dash_path))
        sid = (body.get("sid") or "").strip()
        # supervisor_pid 결정 — content 가 권위. body 값은 content 와 일치할 때만 사용.
        #   content 부재 시에만 body fallback. 불일치 시 content 값 채택(임의 pid SIGUSR2 차단).
        content_pid = self._session_supervisor_pid(h, sid)
        body_pid = body.get("supervisor_pid")
        if body_pid is not None:
            try:
                body_pid = int(body_pid)
            except (TypeError, ValueError):
                body_pid = None
        if content_pid is not None:
            sup_pid = content_pid
            if body_pid is not None and body_pid != content_pid:
                log(f"POST /control remove — body supervisor_pid={body_pid} ≠ "
                    f"content {content_pid}; content 권위 채택 hash={h}")
        else:
            # content 에 supervisor_pid 없음 → body fallback (큐 dashboard 미등록 가능)
            sup_pid = body_pid
            if sup_pid is not None:
                log(f"POST /control remove — content supervisor_pid 부재, "
                    f"body 값 fallback pid={sup_pid} hash={h}")
        # tombstone 기록 (supervisor 죽어있어도 항상 처리)
        if dash_path or sid:
            try:
                with registry_lock:
                    cleared = load_registry(DASH_CLEARED)
                    if dash_path and dash_path not in cleared:
                        cleared.append(dash_path)
                        save_registry(DASH_CLEARED, cleared)
                        log(f"POST /control remove — tombstone dash_path={dash_path}")
                    # dash-registry 에서도 제거
                    if dash_path:
                        entries = load_registry(DASH_REGISTRY)
                        before = len(entries)
                        entries = [e for e in entries
                                   if os.path.realpath(os.path.expanduser(
                                       e.get("path", ""))) != dash_path]
                        if len(entries) < before:
                            save_registry(DASH_REGISTRY, entries)
                            log(f"POST /control remove — removed from dash-registry path={dash_path}")
            except Exception as ex:
                log(f"POST /control remove — tombstone failed: {ex}")
        # Issue95: 대응 live session 동반 제거 — supervisor 생사와 무관하게 즉시.
        #   sid 지정 시 정확 제거, 미지정 시 dash_path 매칭으로 후보 세션 제거.
        if sid:
            with sessions_lock:
                if sessions.pop((h, sid), None) is not None:
                    log(f"POST /control remove — live session removed hash={h} sid={sid}")
                    _drop = True
                else:
                    _drop = False
            if _drop:
                persist_sessions()
        elif dash_path:
            with projects_lock:
                _cwd = (projects.get(h) or {}).get("cwd", "")
            with sessions_lock:
                match = [(sh, ssid) for (sh, ssid), ent in sessions.items()
                         if sh == h and dash_path in _dash_session_candidate_paths(_cwd, ent)]
                for k in match:
                    sessions.pop(k, None)
            if match:
                persist_sessions()
                log(f"POST /control remove — {len(match)} live session(s) removed (dash_path match)")
        if sup_pid is None:
            log(f"POST /control remove — supervisor_pid not found hash={h} sid={sid}")
            self._send_json(200, {"status": "already_dead", "reason": "supervisor_pid_not_found"})
            return
        # supervisor pid 생사 확인 (Issue63 Fix C 패턴)
        if not _pid_alive(sup_pid):
            log(f"POST /control remove — supervisor pid={sup_pid} already dead hash={h}")
            self._send_json(200, {"status": "already_dead", "pid": sup_pid})
            return
        # SIGUSR2 로 graceful 회수 트리거
        try:
            how = _board_signal(sup_pid, "remove")
        except ProcessLookupError:
            log(f"POST /control remove — pid={sup_pid} died before SIGUSR2 hash={h}")
            self._send_json(200, {"status": "already_dead", "pid": sup_pid})
            return
        except PermissionError:
            self._send_json(403, {"error": "SIGUSR2 permission denied", "pid": sup_pid})
            return
        log(f"POST /control remove — {how} (SIGUSR2·플래그) supervisor pid={sup_pid} hash={h}")
        self._send_json(200, {"status": "removing", "pid": sup_pid, "via": how})

    # Issue66 Phase 7: 승인 게이트 마커 파일명 안전 문자 — 영숫자·`-`·`_` 만.
    _APPROVAL_SAFE_RE = re.compile(r"^[A-Za-z0-9_-]+$")

    def _queue_dash_meta(self, h: str, sid: str = ""):
        """Issue66: cwd_hash h 의 큐 dashboard 세션에서 (out_dir, topic) 추출.
        OUT_DIR 우선순위:
          1) 세션 content 의 `out_dir` 필드 (supervisor 가 직접 기록 — 권위)
          2) 세션 content 의 `dash_path` 필드 dirname
          3) dash-registry 에서 동일 cwd 의 dash 파일 path dirname (title 매칭 우선)
        topic 은 content 의 `title`. sid 지정 시 해당 세션 한정.
        반환 (out_dir|None, topic|None)."""
        with sessions_lock:
            snap = list(sessions.items())
        sess_cwd = None
        with projects_lock:
            p = projects.get(h)
            if p:
                sess_cwd = p.get("cwd")
        for (sh, ssid), entry in snap:
            if sh != h:
                continue
            if sid and ssid != sid:
                continue
            if entry.get("content_type") != "dashboard":
                continue
            try:
                d = json.loads(entry.get("content") or "")
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            topic = d.get("title")
            topic = topic if isinstance(topic, str) else None
            # 1) content out_dir 직접 기록
            out_dir = d.get("out_dir")
            if isinstance(out_dir, str) and out_dir.strip():
                return os.path.realpath(os.path.expanduser(out_dir.strip())), topic
            # 2) content dash_path dirname
            dash_path = d.get("dash_path")
            if isinstance(dash_path, str) and dash_path.strip():
                dp = os.path.realpath(os.path.expanduser(dash_path.strip()))
                return os.path.dirname(dp), topic
            # 3) dash-registry 에서 동일 cwd dash 파일 dirname (title 매칭 우선)
            with registry_lock:
                entries = load_registry(DASH_REGISTRY)
            cand = None
            for e in entries:
                e_path = e.get("path", "")
                if not e_path:
                    continue
                e_cwd = e.get("cwd", "") or ""
                if sess_cwd and e_cwd and e_cwd != sess_cwd:
                    continue
                if topic and e.get("title") == topic:
                    cand = e_path
                    break
                if cand is None:
                    cand = e_path
            if cand:
                dp = os.path.realpath(os.path.expanduser(cand))
                return os.path.dirname(dp), topic
            return None, topic
        return None, None

    def _handle_control_approve(self, body: dict, cwd: str, h: str):
        """Issue66 Phase 7: /control action=approve — 큐 dashboard 승인 게이트.
        body {item: <itemid>, sid?: <sid>}. 동작 — 큐 dashboard 세션의 OUT_DIR 을
        구해 `<OUT_DIR>/.dash-approvals/<topic>__<itemid>` 빈 마커 파일을 write.
        supervisor 가 이 마커 존재를 보고 waiting_approval 항목을 진행한다.
        itemid·topic 은 영숫자·`-`·`_` 만 허용 (경로 traversal 방어)."""
        item = (body.get("item") or "").strip()
        sid = (body.get("sid") or "").strip()
        if not item:
            self._send_json(400, {"error": "missing item"})
            return
        # itemid traversal 방어 — 영숫자·-·_ 만
        if not self._APPROVAL_SAFE_RE.match(item):
            self._send_json(400, {"error": "item must be alphanumeric with - or _ only"})
            return
        out_dir, topic = self._queue_dash_meta(h, sid)
        if not out_dir:
            log(f"POST /control approve — out_dir not found hash={h} sid={sid} item={item}")
            self._send_json(404, {"error": "queue dashboard OUT_DIR not found"})
            return
        # topic 도 마커 파일명에 들어가므로 안전화. 부재·불량 시 'queue' 로 대체.
        if not topic or not self._APPROVAL_SAFE_RE.match(topic):
            safe_topic = "queue"
        else:
            safe_topic = topic
        approvals_dir = os.path.join(out_dir, ".dash-approvals")
        marker = os.path.join(approvals_dir, f"{safe_topic}__{item}")
        # marker 가 approvals_dir 밖으로 새지 않는지 최종 확인 (이중 방어)
        if os.path.dirname(os.path.realpath(marker)) != os.path.realpath(approvals_dir):
            self._send_json(400, {"error": "invalid marker path"})
            return
        try:
            os.makedirs(approvals_dir, exist_ok=True)
            with open(marker, "w", encoding="utf-8") as f:
                f.write("")  # 빈 마커 — 존재 자체가 승인 신호
        except OSError as e:
            log(f"POST /control approve — marker write failed: {e}")
            self._send_json(500, {"error": f"marker write failed: {e}"})
            return
        log(f"POST /control approve — marker created {marker} hash={h}")
        self._send_json(200, {"status": "approved", "item": item, "marker": marker})

    def _handle_sse(self, parsed):
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if cwd == FBOT_SSE_CHANNEL:     # prj3#Issue575 — 보드 fbot 채널: projects 밖, 전용 토큰으로만
            if not hmac.compare_digest(token or "", _FBOT_SSE_TOKEN):
                self._send_json(401, {"error": "invalid fbot token"}); return
        elif not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        qs = parse_qs(parsed.query)
        sid = (qs.get("sid") or [""])[0]  # Issue17 Phase 1: sid 채널 분리 (미존재 시 빈 sid = backward-compat)
        h = cwd_hash(cwd)
        key = (h, sid)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Access-Control-Allow-Origin", self._acao())
            self.end_headers()
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
        except Exception:
            return
        with sse_lock:
            sse_subscribers.setdefault(key, []).append(self.wfile)
            count = len(sse_subscribers[key])
        log(f"SSE connect — hash={h} sid={sid!r} ({count} active)")
        try:
            while True:
                time.sleep(15)
                self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with sse_lock:
                subs = sse_subscribers.get(key, [])
                if self.wfile in subs:
                    subs.remove(self.wfile)
                count = len(subs)
            log(f"SSE disconnect — hash={h} sid={sid!r} ({count} active)")

    def _handle_data(self, parsed):
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        qs = parse_qs(parsed.query)
        rel = (qs.get("path") or [""])[0]
        if not rel:
            self._send_json(400, {"error": "missing path"})
            return
        abs_path = rel if os.path.isabs(rel) else os.path.join(cwd, rel)
        abs_path = os.path.realpath(abs_path)
        cwd_real = os.path.realpath(cwd)
        if not path_within_serve_roots(abs_path, cwd_real):
            log(f"GET /data — path outside cwd rejected: {abs_path}")
            self._send_json(403, {"error": "path outside cwd"})
            return
        # Issue393: confinement 를 통과해도 dotfile·자격증명은 거부 (cwd 하위여도 마찬가지)
        if path_is_sensitive(abs_path):
            log(f"GET /data — sensitive path rejected: {os.path.basename(abs_path)}")
            self._send_json(403, {"error": "path not allowed"})
            return
        if not abs_path.endswith((".json", ".yaml", ".yml")):
            self._send_json(403, {"error": "extension not allowed"})
            return
        try:
            with open(abs_path, "rb") as f:
                body = f.read()
        except FileNotFoundError:
            self._send_json(404, {"error": "file not found"})
            return
        ct = "application/json" if abs_path.endswith(".json") else "application/yaml"
        self.send_response(200)
        self.send_header("Content-Type", ct + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", self._acao())
        self.end_headers()
        self.wfile.write(body)

    def _handle_htm_res(self, parsed):
        """Issue255: htm 문서의 상대 리소스(이미지) serve.
        인증 2모드 — (1) cwd+token(=/view 대칭, cwd-jail) (2) htm-registry
        exact-match(토큰리스, /htm-doc 대칭). registry 모드의 jail 은 doc 의
        `_doc_work/` 상위=프로젝트 루트(없으면 doc 디렉토리) — 프로젝트 임의 파일 노출 차단."""
        qs = parse_qs(parsed.query)
        doc = (qs.get("doc") or [""])[0]
        rel = (qs.get("rel") or [""])[0]
        # Issue283: abs= 는 file:// 절대경로 모드 (프로젝트 jail 밖 이미지)
        abs_p = (qs.get("abs") or [""])[0]
        if not doc or (not rel and not abs_p):
            self._send_json(400, {"error": "missing doc or rel/abs"})
            return
        doc_real = os.path.realpath(doc)
        jail = None
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if cwd and token and validate(cwd, token):
            cwd_real = os.path.realpath(cwd)
            if path_within_serve_roots(doc_real, cwd_real):
                jail = cwd_real
        if jail is None:
            with registry_lock:
                reg = load_registry(HTM_REGISTRY)
            reg_paths = set()
            for e in reg:
                p = e.get("path") or ""
                if p:
                    reg_paths.add(p)
                    reg_paths.add(os.path.realpath(p))
            # Issue649: `/md-doc` 가 연 등록 prj 산출물의 상대 이미지도 같은 판정 함수로 인가한다.
            if doc_real not in reg_paths and doc not in reg_paths and not _project_doc_root(doc_real):
                log(f"GET /htm-res — unauthorized doc rejected: {doc_real}")
                self._send_json(403, {"error": "doc not authorized"})
                return
            # prj1#Issue617: jail 은 `_doc_work` 의 **상위(프로젝트 루트)** — 독스트링 계약대로.
            #   `_doc_work` 자체로 잡으면 report 가 참조하는 `tdd/*/evidence/*.png` 같은
            #   프로젝트 안 이미지가 전부 `rel outside jail` 403. abs= 는 file:// src 전용이라
            #   이 경로에 안 닿는다. 판정은 여기 한 곳 — 프로젝트 밖·dotfile 은 계속 거부.
            marker = os.sep + "_doc_work" + os.sep
            i = doc_real.find(marker)
            jail = doc_real[:i] if i > 0 else os.path.dirname(doc_real)
        if abs_p:
            # Issue283: file:// 절대경로 모드. jail 이 $HOME 으로 완화되므로
            # loopback 전용 + (위에서 통과한) doc 등록 인증을 함께 요구한다.
            # /ob 브리지(Issue266)와 동일한 보안 등급.
            #   Issue721: «loopback» 은 같은 머신(self IP 포함)으로 판정 — `_client_is_self` 한 곳.
            client_ip = self.client_address[0] if self.client_address else ""
            if not _client_is_self(client_ip):
                self._send_json(403, {"error": "loopback only"})
                return
            res = os.path.realpath(os.path.abspath(os.path.expanduser(abs_p)))
            home = os.path.realpath(os.path.expanduser("~"))
            if not res.startswith(home + os.sep):
                log(f"GET /htm-res — abs outside home rejected: {res}")
                self._send_json(403, {"error": "abs outside home"})
                return
        else:
            res = os.path.realpath(os.path.join(os.path.dirname(doc_real), rel))
            if res != jail and not res.startswith(jail + os.sep):
                # Issue721 F: 프로젝트 밖 상대 이미지(`../../___common/_rsc/x.png`)는 abs 모드와 **같은 등급**
                #   ($HOME jail + 같은 머신 전용)으로 연다 — 같은 파일이 file:// 로 쓰면 보이고 상대경로로
                #   쓰면 403 이던 범위 불일치. 민감 경로·확장자 게이트는 아래에서 그대로 건다.
                client_ip = self.client_address[0] if self.client_address else ""
                home = os.path.realpath(os.path.expanduser("~"))
                if not _client_is_self(client_ip) or not res.startswith(home + os.sep):
                    log(f"GET /htm-res — rel escapes jail rejected: {res}")
                    self._send_json(403, {"error": "rel outside jail"})
                    return
        # Issue393 대칭: jail 이 넓어진 만큼 dotfile·자격증명 게이트를 같은 자리에서 건다
        if path_is_sensitive(res):
            log(f"GET /htm-res — sensitive path rejected: {os.path.basename(res)}")
            self._send_json(403, {"error": "path not allowed"})
            return
        ext = os.path.splitext(res)[1].lower()
        if ext not in _HTM_RES_EXTS:
            self._send_json(403, {"error": "extension not allowed"})
            return
        try:
            with open(res, "rb") as f:
                data = f.read()
        except OSError:
            self._send_json(404, {"error": "file not found"})
            return
        ctype = mimetypes.guess_type(res)[0] or "application/octet-stream"
        if ext == ".svg":
            ctype = "image/svg+xml"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_htm_doc_tmp_hint(self, abs_path: str):
        """/tmp fallback 문서가 미등록 403 일 때, raw JSON 대신 원인·해결 안내 HTML serve.
        원인: 프로젝트에 활성 htm 폴더 부재 → 트리거가 /tmp/___pm 로 fallback → register 훅
        (htm 경로만 매칭)이 등록 스킵 → whitelist 403. 해결: 프로젝트에 htm 폴더 생성 후 재렌더.
        Issue289: 안내 폴더를 legacy 경로에서 활성 `_doc_work/htm/` 으로 교체(legacy 는 Issue463 에서 제거)."""
        base = os.path.basename(abs_path)
        port = self.server.server_address[1]
        reg_cmd = (
            "curl -s -X POST http://127.0.0.1:%d/register-doc "
            "-H 'Content-Type: application/json' "
            "-d '{\"type\":\"htm\",\"path\":\"%s\",\"title\":\"%s\"}'"
            % (port, abs_path, base)
        )
        html = (
            "<!doctype html><html lang=ko><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>미등록 htm — htm 폴더 필요</title><style>"
            "body{font:15px/1.6 -apple-system,system-ui,sans-serif;max-width:760px;"
            "margin:3rem auto;padding:0 1.2rem;color:#222}"
            "h1{font-size:1.3rem}code{background:#f2f2f5;padding:.15em .4em;border-radius:4px}"
            "pre{background:#1e1e24;color:#e8e8ee;padding:1rem;border-radius:8px;overflow-x:auto}"
            ".box{background:#fff7e6;border:1px solid #f0c36d;border-radius:8px;padding:1rem 1.2rem;margin:1.2rem 0}"
            "@media(prefers-color-scheme:dark){body{background:#16161a;color:#ddd}"
            "code{background:#2a2a33}.box{background:#2b2410;border-color:#7a5c1e}}"
            "</style></head><body>"
            "<h1>⚠️ 미등록 htm 문서 — 프로젝트에 <code>_doc_work/htm/</code> 필요</h1>"
            "<p>이 문서는 <code>/tmp/___pm/</code> fallback 경로에 저장됐습니다. "
            "프로젝트 루트에 <code>_doc_work/htm/</code> 폴더가 <b>없어서</b> hub 렌더가 "
            "/tmp 로 회피했고, 등록 훅이 /tmp 경로를 매칭하지 못해 hub registry 에 "
            "등록되지 않았습니다 → <code>/htm-doc</code> 화이트리스트 403.</p>"
            "<div class=box><b>영구 해결</b> — 프로젝트 루트에서 htm 폴더 생성 후 다시 렌더:"
            "<pre>mkdir -p _doc_work/htm</pre>"
            "이후 hub 렌더는 프로젝트 <code>_doc_work/htm/</code> 에 저장되어 자동 등록됩니다. "
            "(legacy <code>_doc_work/z_htm/</code> 읽기 지원은 종료 — Issue463)</div>"
            "<p><b>이 문서만 즉시 복구</b> (수동 등록):</p>"
            "<pre>" + reg_cmd + "</pre>"
            "<p style=color:#888>파일: <code>" + abs_path + "</code></p>"
            "</body></html>"
        )
        body = html.encode("utf-8")
        self.send_response(403)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _htm_resolve_moved(self, abs_path: str, cleared: set) -> str:
        """Issue289 (축 2 — ENOENT self-heal): 등록 경로가 디스크에 없을 때
        **같은 프로젝트 루트 하위 HTM_DIRS** 에서 basename 으로 재탐색한다.
        아카이브 이동(`htm/` → `z_done/htm/`)으로 죽은 URL·북마크를 흡수하는 경로.

        보안 불변식:
        * 요청/registry 경로에서 취하는 것은 `basename` 뿐이다 — 경로 성분은 전부 폐기하므로
          `../` 류 traversal 로 화이트리스트 밖 파일에 도달할 수 없다.
        * 후보가 symlink 등으로 프로젝트 루트 밖을 가리키면 거부한다.
        * HTM_CLEARED tombstone 에 든 경로는 되살리지 않는다 — clear 무효화 금지.

        찾지 못하면 빈 문자열."""
        marker = "/_doc_work/"
        idx = abs_path.replace(os.sep, "/").find(marker)   # Issue770: Windows 네이티브 경로(`\\`)도 같은 마커로 찾는다 — 치환은 1:1 이라 idx 가 그대로 유효
        if idx <= 0:
            return ""
        root = abs_path[:idx]
        base = os.path.basename(abs_path)
        if not base or base in (".", ".."):
            return ""
        for d in HTM_DIRS:
            cand = os.path.realpath(
                os.path.join(root, "_doc_work", *d.split("/"), base))
            if not cand.startswith(root + os.sep):
                continue  # 프로젝트 밖으로 새는 후보 거부
            if cand == abs_path or not os.path.isfile(cand):
                continue
            if cand in cleared:
                continue  # clear 된 문서가 fallback 으로 부활하지 않도록
            return cand
        return ""

    def _htm_registry_rewrite(self, old_paths: set, new_path: str) -> None:
        """Issue289: self-heal 성공 시 registry 의 옛 경로를 새 위치로 갱신(1회성 자가 치유).
        이후 조회는 registry 가 새 경로를 직접 가리키므로 fallback 비용이 없다."""
        with registry_lock:
            entries = load_registry(HTM_REGISTRY)
            changed = False
            for e in entries:
                if (e.get("path") or "") in old_paths:
                    e["path"] = new_path
                    changed = True
            if changed:
                save_registry(HTM_REGISTRY, entries)
                log(f"htm-doc self-heal — registry rewrite -> {new_path}")

    def _htm_doc_autoregister(self, abs_path: str) -> bool:
        """Issue337: 미등록 htm 요청의 self-heal 등록. 생산자 훅(PostToolUse matcher: Write)이
        Bash heredoc·스크립트 생성 경로에서 발동하지 않아 생기는 영구 403 을 서버가 흡수한다.

        허용 조건(전부 충족해야 등록 — 화이트리스트 보안 모델 유지):
          1. 실존 일반 파일 + 확장자 .htm/.html/.md (Issue353_1: md-first 산출 포함)
          2. 부모 폴더가 canonical htm 출력 폴더 (`_doc_work/{htm,z_done/htm}`) 또는 TMP_OUT_DIR
          3. 파일명이 htm 출력 규약(`hub_htm_*` / legacy `claude-htm-*`) 준수
          4. HTM_CLEARED tombstone 에 없음 — 사용자가 명시 제거한 문서는 부활시키지 않음
        임의 경로 노출은 2·3 이 막고, 사용자 의사(clear)는 4 가 존중한다."""
        if not os.path.isfile(abs_path) or not abs_path.endswith((".htm", ".html", ".md")):
            return False
        if not _htm_output_stem(os.path.basename(abs_path)):
            return False
        parent = os.path.dirname(abs_path)
        ok_dir = os.path.realpath(parent) == os.path.realpath(TMP_OUT_DIR)
        if not ok_dir:
            norm = parent.replace(os.sep, "/")
            ok_dir = any(norm.endswith("/_doc_work/" + d) for d in HTM_DIRS)
        if not ok_dir:
            return False
        with registry_lock:
            if abs_path in set(load_registry(HTM_CLEARED)):
                return False
            entries = load_registry(HTM_REGISTRY)
            if any(os.path.realpath(e.get("path") or "") == abs_path for e in entries if e.get("path")):
                return True
            # cwd 추정: `_doc_work/...` 상위가 프로젝트 루트 (tmp fallback 은 빈 문자열)
            cwd = ""
            marker = "/_doc_work/"
            norm_abs = abs_path.replace(os.sep, "/")
            if marker in norm_abs:
                cwd = norm_abs[:norm_abs.index(marker)]
            entries.insert(0, {
                "path": abs_path,
                "cwd": cwd,
                "title": self._extract_html_title(abs_path) or os.path.basename(abs_path),
                "registered_at": time.time(),
            })
            save_registry(HTM_REGISTRY, entries)
        log(f"GET /htm-doc — self-heal autoregister (Issue337): {abs_path}")
        return True

    def _handle_htm_doc(self, parsed):
        """Issue50: htm-registry 등록 htm html 을 토큰 없이 serve. registry 는
        localhost 전용 endpoint(/register-doc·/hub-rescan·autoheal)로만 기록되는
        서버 관리 화이트리스트 → 등록 경로 exact-match 만 허용, cwd-jail·토큰 불요.
        토큰 없는 프로젝트(/register 미수행)의 htm 문서 열람 경로."""
        qs = parse_qs(parsed.query)
        rel = (qs.get("path") or [""])[0]
        if not rel:
            self._send_json(400, {"error": "missing path"})
            return
        abs_path = os.path.realpath(rel)
        with registry_lock:
            reg = load_registry(HTM_REGISTRY)
        reg_paths = set()
        for e in reg:
            p = e.get("path") or ""
            if p:
                reg_paths.add(p)
                reg_paths.add(os.path.realpath(p))
        if abs_path not in reg_paths and rel not in reg_paths:
            # Issue337: 생산자가 Write 툴이 아닌 경로(Bash heredoc·스크립트)로 htm 을 쓰면
            #   PostToolUse(matcher: Write) 훅 `fpm-hub-doc-register` 가 아예 발동하지 않아
            #   영구 403 dead link 가 된다(2026-07-28 <private-project-5> 실측 — 훅 정상, 트리거 부재).
            #   서버가 canonical 경로/파일명 규약을 만족하는 실존 파일을 self-heal 등록한다.
            if self._htm_doc_autoregister(abs_path):
                with registry_lock:
                    reg = load_registry(HTM_REGISTRY)
            else:
                log(f"GET /htm-doc — unregistered path rejected: {abs_path}")
                # Issue: /tmp fallback 경로(=프로젝트에 htm 폴더 부재로 트리거가 /tmp 로 회피)
                #   는 register 훅(fpm-hub-doc-register, htm 경로만 매칭)이 등록을 스킵 → 영구 403.
                #   이 경우 raw JSON 대신 "htm 폴더 만들라" 안내 HTML 을 serve (원인·해결 즉시 인지).
                if os.path.dirname(abs_path) == os.path.realpath(TMP_OUT_DIR):
                    self._send_htm_doc_tmp_hint(abs_path)
                    return
                # Issue649: `.md` 링크 호환 302 도 `/md-doc` 와 **같은 판정 함수** — 둘이 갈리면 302 뒤에 403.
                if _project_doc_root(abs_path):
                    self.send_response(302)
                    self.send_header("Location", "/md-doc?path=" + quote(abs_path))
                    self.end_headers()
                    return
                self._send_json(403, {"error": "not a registered htm doc"})
                return
        # Issue102: htm 스킬(Issue123)이 .htm 확장자로 문서를 씀 → .html/.htm 모두 허용
        if not abs_path.endswith((".html", ".htm")):
            # Issue353_1: md 산출이 /htm-doc URL 로 들어오면 md 셸 경로로 안내(링크 호환)
            if abs_path.endswith(".md"):
                self.send_response(302)
                self.send_header("Location", "/md-doc?path=" + quote(abs_path))
                self.end_headers()
                return
            self._send_json(403, {"error": "extension not allowed"})
            return
        # Issue201/Issue202: hub-internal 모드에서 최상위 직접 열람(주소창/링크/새 탭)은 raw 문서
        #   대신 hub 쉘로 302 → 표준 htm-doc URL 을 어디서 열어도 OS 새 탭이 아니라 /hub-shell
        #   내부 iframe 탭으로 착지(쉘 onload pollDocs 가 등록분을 탭으로 수거).
        #   임베드 판정은 결정적 마커 _shell=1(쉘 JS embedUrl 부여)을 1순위로 사용 — Sec-Fetch-Dest
        #   헤더는 보조(일부 네비에서 헤더 누락 시 standalone 누출하던 Issue201 한계 보완).
        #   iframe src(_shell=1 또는 Sec-Fetch-Dest: iframe/embed)·메타데이터는 그대로 serve(redirect loop 방지).
        # Issue221: 외부 브라우저에서 채팅 fallback URL(/htm-doc?path=, non-embed) 클릭 시
        #   funnel(Issue209/213) 이 살아있는 hub-shell(=VSCode 패널, Issue170)에 tab-open SSE 를
        #   push + 클릭한 브라우저엔 "기존 hub 창에 열림" 확인 페이지를 serve → 같은 문서가
        #   VSCode 패널·외부 브라우저 양쪽에 이중 노출됐다(funnel 은 모든 표면이 같은 브라우저라는
        #   Issue209 시절 전제. Issue170 으로 render_target 이 VSCode 패널로 분리되며 그 전제 붕괴).
        #   해결: non-embed 외부 클릭은 funnel 하지 않고 "클릭한 그 브라우저에 standalone serve"
        #   (아래로 fall-through). 단일 표면. VSCode 패널 경로는 /open-simple-browser →
        #   /htm-doc?...&_shell=1(_is_embed=True) 라 이 블록 자체를 타지 않아 무영향.
        #   (구 funnel: _hub_holder_alive → tab-open SSE + HUB_OPENED_HTML / else 302 /hub-shell)
        try:
            with open(abs_path, "rb") as f:
                body = f.read()
        except FileNotFoundError:
            # Issue289: 아카이브 이동 등으로 등록 경로가 비었을 때 basename 재탐색(자가 치유).
            #   whitelist 는 이미 위에서 통과했고(=등록된 문서), tombstone 은 아래에서 재적용한다.
            with registry_lock:
                cleared = set(load_registry(HTM_CLEARED))
            moved = self._htm_resolve_moved(abs_path, cleared)
            if not moved:
                self._send_json(404, {"error": "file not found"})
                return
            try:
                with open(moved, "rb") as f:
                    body = f.read()
            except OSError:
                self._send_json(404, {"error": "file not found"})
                return
            log(f"GET /htm-doc — self-heal {abs_path} -> {moved}")
            self._htm_registry_rewrite({abs_path, rel}, moved)
            abs_path = moved
        # Issue452: `?ask=` 조회는 registry 화이트리스트 판정 **뒤**에 온다 — 미등록 경로
        #   403 규칙을 우회시키지 않는다. id 가 없거나 소멸했으면 None → 평범한 문서로 serve.
        self._send_htm_html(body, abs_path,
                            ask=_ask_pending_find((qs.get("ask") or [""])[0], abs_path))

    def _send_htm_html(self, body: bytes, abs_path: str, ask: dict | None = None):
        """htm 문서 공통 serve 파이프라인 (정규화 + 쉘 shim 주입 + 200 응답).
        Issue284: /htm-doc 와 /issue-map 이 동일 표현을 갖도록 추출 — 렌더 규약이 한 곳."""
        # Issue255: 상대 <img src> → /htm-res 재작성 (registry 모드)
        #   주의: /htm-res 는 registry 등록 doc 만 인증하므로, 미등록 문서(/issue-map 경로)의
        #   상대 이미지는 403 이 된다. 이슈맵은 자립형(SVG 인라인) 규약이라 해당 없음.
        body = _rewrite_relative_imgs(body, abs_path)
        # Issue244: mermaid 런타임을 서버 표준(pinned UMD + run())으로 정규화 — esm race bomb 제거.
        body = _normalize_mermaid_runtime(body)
        # a모드 htm 의 header CSS 누락 정규화 — `<header>` 있으나 `header{}` 없으면 canonical 주입.
        body = _normalize_hub_header_css(body)
        # 본문 폭·표 정규화 — body max-width 중앙정렬 무력화(전체 폭) + 표/코드/이미지 넘침 차단.
        body = _normalize_hub_body_css(body)
        # Issue216: 닫기 버튼이 쉘 탭을 닫도록 window.close override 쉼 주입.
        body = _inject_before_body_end(body, CLOSE_SHIM)
        # Issue214(재해결): canonical 헤더에 🔗 문서 링크 복사 버튼 주입.
        body = _inject_before_body_end(body, COPY_LINK_SHIM)
        # Issue278: 헤더에 📋 세션 ID 복사 버튼 주입 (COPY_LINK_SHIM 뒤·옵션 공유).
        if _load_hub_setting()["live_session_copy_button"]:
            body = _inject_before_body_end(body, SID_COPY_SHIM)
        # Issue220: 🗂 Hub 링크 클릭 → 쉘 home 탭 전환(in-place 네비 차단).
        body = _inject_before_body_end(body, HUB_LINK_SHIM)
        # Issue452: 미응답 `..ask` 를 이 문서 위 모달로 얹는다 (a 파일 재작성 없음).
        if ask:
            body = _inject_before_body_end(body, _ask_modal_snippet(ask))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_md_doc(self, parsed):
        """Issue353_1 (arch A안 md-first): registry 등록 `.md` 를 서버 고정 셸로 렌더 serve.

        보안 모델은 `/htm-doc` 와 동일 등급 — registry exact-match 화이트리스트
        (+ canonical 규약 self-heal autoregister) + tombstone + ENOENT moved self-heal.
        차이는 표장뿐: md 원문을 `md_shell` 템플릿(JSON 임베드 + DOMPurify sanitize +
        CSP nonce)에 실어 반환한다. LLM 이 HTML 을 쓰지 않으므로 헤더·CSS 드리프트
        실패 클래스가 구조적으로 소멸한다."""
        qs = parse_qs(parsed.query)
        rel = (qs.get("path") or [""])[0]
        if not rel:
            self._send_json(400, {"error": "missing path"})
            return
        abs_path = os.path.realpath(rel)
        with registry_lock:
            reg = load_registry(HTM_REGISTRY)
        reg_paths = set()
        for e in reg:
            p = e.get("path") or ""
            if p:
                reg_paths.add(p)
                reg_paths.add(os.path.realpath(p))
        project_root = ""
        if abs_path not in reg_paths and rel not in reg_paths:
            # Issue649: canonical 규약(`hub_htm_*`)은 종전대로 autoregister(Issue337), 그 밖의 산출물
            #   (report·plan·task·scrap …)은 «등록 prj 루트의 `_doc_work/**.md`» 면 registry 무기록으로 연다.
            if not self._htm_doc_autoregister(abs_path):
                project_root = _project_doc_root(abs_path)
                if not project_root:
                    log(f"GET /md-doc — unregistered path rejected: {abs_path}")
                    self._send_json(403, {"error": "not a registered md doc"})
                    return
        if not abs_path.endswith(".md"):
            self._send_json(403, {"error": "extension not allowed"})
            return
        try:
            with open(abs_path, encoding="utf-8", errors="replace") as f:
                md_text = f.read()
        except FileNotFoundError:
            with registry_lock:
                cleared = set(load_registry(HTM_CLEARED))
            moved = self._htm_resolve_moved(abs_path, cleared)
            if not moved:
                self._send_json(404, {"error": "file not found"})
                return
            try:
                with open(moved, encoding="utf-8", errors="replace") as f:
                    md_text = f.read()
            except OSError:
                self._send_json(404, {"error": "file not found"})
                return
            log(f"GET /md-doc — self-heal {abs_path} -> {moved}")
            self._htm_registry_rewrite({abs_path, rel}, moved)
            abs_path = moved
        # Issue532: 라이브 뷰 인라인 렌더용 원문 — 화이트리스트 판정을 **통과한 뒤에만** 준다.
        #   셸 없이 md 원문만 돌려주므로 라이브 셸이 자기 렌더 파이프라인(hubRenderMd)으로 그린다.
        if (qs.get("raw") or [""])[0] == "1":
            # Issue721: 라이브 인라인 렌더도 아카이브 셸과 같은 링크 재료(홈·열 수 있는 .md)를 받는다
            self._send_json(200, {"md": md_text, "path": abs_path,
                                  "home": os.path.expanduser("~"),
                                  "md_open": _md_openable_targets(md_text, abs_path)})
            return
        title = self._extract_html_title(abs_path) or os.path.basename(abs_path)
        # 헤더 📁 배지용 프로젝트 — registry cwd 우선, 없으면 `_doc_work/` 앞부분에서 유추
        proj_cwd = project_root          # Issue649: 신규 분기는 판정이 낸 prj 루트가 정답(중첩 `_doc_work` 오추정 방지)
        for e in reg:
            if proj_cwd:
                break
            if os.path.realpath(e.get("path") or "") == abs_path:
                proj_cwd = e.get("cwd") or ""
                break
        if not proj_cwd:
            norm = abs_path.replace(os.sep, "/")
            if "/_doc_work/" in norm:
                proj_cwd = norm[:norm.index("/_doc_work/")]
        label = project_meta(proj_cwd)["name"] if proj_cwd else "system/___pm-tmp"
        # Issue452: `/htm-doc` 와 동일 — 화이트리스트 판정 뒤의 `?ask=` 조회.
        self._send_md_html(md_text, title, abs_path, proj_cwd, label,
                           ask=_ask_pending_find((qs.get("ask") or [""])[0], abs_path))

    def _send_md_html(self, md_text: str, title: str, abs_path: str,
                      proj_cwd: str = "", proj_label: str = "",
                      ask: dict | None = None):
        """md 문서 serve 파이프라인 — 셸 생성 + `/htm-doc` 공통 shim 주입 + CSP.

        shim(닫기·링크 복사 등)은 `_send_htm_html` 와 같은 세트를 재사용하되, CSP 가
        nonce 없는 인라인 스크립트를 차단하므로 마지막에 서버 유래 인라인 `<script>`
        전부에 nonce 를 부여한다. 이 시점의 모든 `<script>` 는 서버 템플릿·shim 산출이다
        — md 저작 내용은 JSON 문자열로만 실려 serve 시점 태그가 될 수 없다(md_shell 참조).
        mermaid 는 셸이 클라이언트 렌더 시점에 처리하므로 `_normalize_mermaid_runtime`
        는 태우지 않는다(코드펜스가 HTML 에 없어 no-op 이기도 함)."""
        nonce = md_shell.make_nonce()
        # Issue542: 세션 버튼 표시(아이콘만 / 아이콘+열기)는 /open-session 과 같은 판정으로
        _sid = md_shell.split_frontmatter(md_text)[0].get("sid", "")
        _ed, _can = _session_face(_sid) if _sid else (_default_editor(), False)
        body = md_shell.render_md_shell(md_text, title, abs_path, nonce,
                                        proj_cwd, proj_label, editor=_ed, can_open=_can,
                                        issue_map_cwd=_issue_map_cwd_for(proj_cwd),
                                        home=os.path.expanduser("~"),            # Issue721
                                        md_open=_md_openable_targets(md_text, abs_path))
        # 셸이 canonical <header> 를 직접 갖고 CSS 는 htm 과 같은 정규화기가 붙인다
        # (헤더 표현이 두 경로에서 갈리지 않도록 — 셸 1벌 원칙의 CSS 판).
        body = _normalize_hub_header_css(body)
        body = _normalize_hub_body_css(body)
        body = _inject_before_body_end(body, CLOSE_SHIM)
        body = _inject_before_body_end(body, COPY_LINK_SHIM)
        if _load_hub_setting()["live_session_copy_button"]:
            body = _inject_before_body_end(body, SID_COPY_SHIM)
        body = _inject_before_body_end(body, HUB_LINK_SHIM)
        # Issue452: ask 모달은 nonce 부여 **앞**에 주입 — 조각의 인라인 `<script>` 가
        #   같은 replace 를 타야 CSP(script-src 'nonce-…')를 통과한다.
        if ask:
            body = _inject_before_body_end(body, _ask_modal_snippet(ask))
        body = body.replace(b"<script>", b'<script nonce="' + nonce.encode("ascii") + b'">')
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", md_shell.csp_header(nonce))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_issue_map(self, parsed):
        """Issue284: 프로젝트 이슈맵(`Issue_map.htm`) serve.

        보안 모델 — registry 화이트리스트를 쓸 수 없어(프로젝트 루트 파일은 등록 대상이
        아님) 다음 게이트를 조합한다:
          1. source-IP — 전역 `_ip_allowed()` (Servers.md allowlist / bind self). 모든
             요청 진입점에서 이미 적용되므로 본 핸들러에 추가 게이트를 두지 않는다.
             Issue284_2: 종전의 loopback 전용 게이트는 **오분류**였다. loopback 전용은
             호스트에서 부수효과를 실행하는 엔드포인트(`/ob`·`/open-session` 의 `open`)와
             $HOME 전역 jail(`/htm-res` abs) 의 등급이고, 이슈맵은 문서를 읽어 돌려주는
             `/htm-doc` 등급이다. LAN(`bind_host` 비루프백) 접속에서 403 이 나 기능이
             통째로 죽었다.
          2. cwd 화이트리스트 — hub 등록 프로젝트(projects) ∪ Projects.md 목록의 트리
             안쪽만. 세션 cwd 가 하위 폴더로 드리프트해도(Issue282) 카드 링크가 살아있어야
             하므로 exact 가 아닌 at-or-under 매치.
          3. 해석 결과 재검증 — 상향 탐색이 등록 트리 **밖의** 조상 `Issue.md` 로 빠져나가
             무관한 프로젝트의 맵을 serve 하지 않도록, 찾아낸 맵의 디렉토리에도 2 와 같은
             at-or-under 판정을 다시 적용한다.
          4. 파일명 서버 고정 — 클라이언트는 cwd 만 넘기고 실제 경로는 서버가 재계산
             (`_issue_map_path`) → path traversal 입력면 자체가 없음
        """
        cwd = get_cwd_param(parsed)
        if not cwd:
            self._send_json(400, {"error": "missing cwd"})
            return
        cwd_real = os.path.realpath(os.path.expanduser(cwd))
        # Issue503: 게이트 2·3 의 화이트리스트는 rebuild 와 **같은 함수**를 쓴다.
        allowed = _issue_map_roots()
        if not _issue_map_within(cwd_real, allowed):
            log(f"GET /issue-map — unknown cwd rejected: {cwd_real}")
            self._send_json(403, {"error": "cwd not a registered project"})
            return
        path, _has_graph, stale = _issue_map_scan(cwd_real)
        if not path:
            # prj3#Issue818: 맵 부재는 캐시 미스다 — «열 수 있는가» 는 `_issue_map_openable` 이 정한다.
            #   Issue.md 가 등록 트리 안에 있으면 그 자리에서 만들고 serve, 실패는 사유+재시도 HTML.
            root = _issue_map_openable(cwd_real, allowed)
            if not root:
                self._send_json(404, {"error": f"{ISSUE_MAP_NAME} not found"})
                return
            g = _issue_map_generate(root)
            if g["ok"]:
                path, _has_graph, stale = _issue_map_scan(root)
            if not g["ok"] or not path:
                body = _issue_map_fail_page(root, g["error"] or f"생성기는 성공했으나 {ISSUE_MAP_NAME} 이 없음")
                self.send_response(g["status"] if not g["ok"] else 500)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        # 게이트 3 — 상향 탐색이 등록 트리 밖으로 빠져나간 경우 차단.
        if not _issue_map_within(os.path.dirname(path), allowed):
            log(f"GET /issue-map — resolved map outside registered tree: {path}")
            self._send_json(403, {"error": "map outside registered project"})
            return
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self._send_json(404, {"error": "file not found"})
            return
        # 구 builder stale 맵 헤더 합성 (신 builder 산출은 no-op). proj_cwd = 맵의 프로젝트 루트.
        proj_root = os.path.dirname(path)
        body = _synthesize_hub_header(body, proj_root, os.path.basename(proj_root))
        # Issue503: 🔄 재생성 버튼 주입. 헤더 합성 **뒤** — 구 builder 맵은 이 시점에야
        #   `.header-actions` 가 생긴다. cwd 는 요청값이 아니라 **맵의 프로젝트 루트**를
        #   싣는다(하위 폴더 드리프트가 rebuild 대상까지 흔들지 않도록).
        body = _inject_before_body_end(body, _issue_map_rebuild_shim(proj_root, stale))
        # Issue634: `?embed=1` — md 셸 헤더 🗺️ 풍선(md_shell.render_issue_map_pop) iframe 용. «그림만» —
        #   첫 그래프(전체 의존 관계)의 SVG 만 남긴다. 생성기 산출물은 건드리지 않는다.
        if (parse_qs(parsed.query).get("embed") or [""])[0] == "1":
            body = _inject_before_body_end(body, ISSUE_MAP_EMBED_CSS)
        body = _tilde_home_html(body)   # Issue616_6 — 보이는 텍스트의 홈 경로만 `~` (속성·script 보존)
        self._send_htm_html(body, path)

    def _handle_issue_map_rebuild(self, parsed):
        """Issue503: `POST /issue-map/rebuild {cwd}` — 이슈맵을 그 자리에서 재생성.

        게이트는 GET `/issue-map` 과 동일 등급 + 동일 함수(`_issue_map_roots`)다:
          1. source-IP — do_POST 공통 `_ip_allowed()` + `_host_gate()`
          2. cwd 화이트리스트 — 등록 프로젝트 at-or-under
          3. 해석 결과 재검증 — 찾아낸 `Issue.md` 의 디렉토리에도 2 를 다시 적용
          4. 실행 대상 서버 고정 — 클라이언트는 cwd 만 넘기고 생성기 경로·인자는 서버가
             정한다. 인자 주입면이 없으므로 임의 명령 실행으로 번지지 않는다
        loopback 전용으로 좁히지 않는 이유는 Issue284_2 와 같다 — 이 버튼의 사용처가
        폰·원격 브라우저이고, 부수효과의 범위가 "그 프로젝트의 생성 산출물 1개" 다.
        """
        body_json, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        cwd = (body_json or {}).get("cwd") or ""
        if not isinstance(cwd, str) or not cwd.strip():
            self._send_json(400, {"error": "cwd (string) is required"})
            return
        cwd_real = os.path.realpath(os.path.expanduser(cwd.strip()))
        allowed = _issue_map_roots()
        if not _issue_map_within(cwd_real, allowed):
            log(f"POST /issue-map/rebuild — unknown cwd rejected: {cwd_real}")
            self._send_json(403, {"error": "cwd not a registered project"})
            return
        issue_md = _find_issue_md(cwd_real)
        if not issue_md:
            self._send_json(404, {"error": "Issue.md not found"})
            return
        root = os.path.dirname(issue_md)
        if not _issue_map_within(root, allowed):
            log(f"POST /issue-map/rebuild — resolved root outside registered tree: {root}")
            self._send_json(403, {"error": "Issue.md outside registered project"})
            return
        # prj3#Issue818: 생성 본체는 GET 부트스트랩과 공유 — 실패 사유를 삼키지 않는다(Issue503).
        g = _issue_map_generate(root)
        if not g["ok"]:
            self._send_json(g["status"], {"error": g["error"]})
            return
        self._send_json(200, {"status": "rebuilt", "bytes": g["bytes"], "elapsed": g["elapsed"]})

    def _handle_fbot_map_json(self, parsed):
        """`/fbot-map.json` — 보드·외부 소비자용 데이터 (prj3#Issue569). 쿼리는 HTML 과 동일(root·prj).
        `v=2` 만 화면 계약 v2(prj1#Issue663_11_1) — 기본은 v1 유지(기존 4탭 무영향)."""
        _q = parse_qs(parsed.query or "")
        root = (_q.get("root") or [""])[0].strip()
        _prj_raw = (_q.get("prj") or [""])[0].strip()
        org_prj = _fbot_prj(_prj_raw)          # prj3#Issue1062 — 영숫자 id(9t)
        version = (_q.get("v") or [""])[0].strip()
        payload = _fbot_map_json_payload(root, org_prj, version)
        if version == "2":
            self._send_json_etag(200, payload)
        else:
            self._send_json(200, payload)

    _FBOT_REVIEW_ROUTE = re.compile(r"^/fbot-map/review/([A-Za-z0-9_.:\-]{1,160})(\.json|/diff\.json|/decision)$")
    _FBOT_WRITE_GUARD = fbot_review_exec.WriteGuard(loopback=LOOPBACK_IPS)

    def _fbot_review_err(self, status, code, message):
        body = {"schema": fbot_review.SCHEMA, "generated": int(time.time()), "seq": 0, "stale": False, "degraded": [],
                "error": {"code": code, "message": message}}
        self._send_json(status, body)

    def _fbot_review_prj_dir(self, prj):
        """재배분용 대상 프로젝트 경로 — `projects/<id>` 인덱스에서만 얻는다(요청이 경로를 넘길 방법이 없다). 못 풀면 None."""
        if not isinstance(prj, str) or not _PID_RE.match(prj):
            return None
        try:
            with open(os.path.join(REPO_ROOT, "projects", prj), encoding="utf-8") as f:
                d = os.path.expanduser(f.read().strip()).rstrip("/")
        except OSError:
            return None
        return d if d and os.path.isdir(d) else None

    def _handle_fbot_review_session(self):
        """`GET /fbot-map/review-session.json` — 화면이 쓰기 가능 여부(D-R1)와 CSRF 토큰을 얻는다. 토큰은 같은 origin 의 루프백
        요청에만 준다. 응답에 `Access-Control-Allow-Origin` 을 붙이지 않는다(`_send_json` 은 요청 Origin 을 반향하므로 쓰지 않음)."""
        client_ip = self.client_address[0] if self.client_address else ""
        body = {"schema": fbot_review.SCHEMA, **self._FBOT_WRITE_GUARD.session(client_ip, self.headers)}
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _handle_fbot_review(self, parsed, method):
        """`/fbot-map/review/{job}.json`·`…/diff.json?path=&ctx=`·`/fbot-map/reviews.json`(GET, ETag/304)와
        `…/decision`(POST — 승인·반려·재배분 실행) (prj1#Issue663_11_3, data-contract diff-review). 판정은 전부 fbot_review 모듈 한 곳,
        쓰기 인증(D-R1)·권한(D-R6)·실행은 fbot_review_exec — 병합은 prj3 CLI 호출뿐이다."""
        if parsed.path == "/fbot-map/review-session.json":
            self._handle_fbot_review_session()
            return
        store = fbot_review.ReviewStore(FBOT_REVIEW_DIR)
        flat = {k: v[0] for k, v in parse_qs(parsed.query or "").items() if v}
        if parsed.path == "/fbot-map/reviews.json":
            try:
                body = store.list(flat, int(time.time()))
            except ValueError as e:
                self._fbot_review_err(400, "bad_request", str(e))
                return
            self._send_json_etag(200, body)
            return
        m = self._FBOT_REVIEW_ROUTE.match(parsed.path)
        job, tail = m.group(1), m.group(2)
        if (tail == "/decision") != (method == "POST"):
            self._fbot_review_err(404 if method == "GET" else 405, "bad_request", f"{method} {tail or ''} 지원 안 함")
            return
        if tail == "/decision":
            client_ip = self.client_address[0] if self.client_address else ""
            denied = self._FBOT_WRITE_GUARD.check_write(client_ip, self.headers)
            if denied:                                   # D-R1 — 본문을 읽기도 전에 닫는다
                log(f"POST /fbot-map/review/{job}/decision DENY({denied[0]}) src={client_ip!r}", "WARNING")
                self._fbot_review_err(403, "write_forbidden", f"{denied[0]}: {denied[1]}")
                return
            req, err = self._read_json_body(4 * 1024)
            if err:
                self._fbot_review_err(400, "bad_request", err)
                return
            try:
                auth = fbot_review_exec.load_authority()
            except fbot_review_exec.ExecError as e:      # 정책을 못 읽으면 기본값으로 가지 않고 사람만 허용한다
                log(f"authority 정책 로드 실패 — 사람 승인만 허용: {e}", "WARNING")
                auth = fbot_review_exec.HumanOnly()
            runner = fbot_review_exec.CliRunner(fbot_review_exec.lead_cli_path(), FBOT_REVIEW_DIR, aoa_dir=FBOT_AOA_DIR)
            rv0 = store.get(job)
            prj_dir = self._fbot_review_prj_dir(rv0["job"]["prj"]) if rv0 else None
            status, body = fbot_review_exec.Executor(store, runner, auth).execute(job, req if isinstance(req, dict) else {}, prj_dir=prj_dir)
            self._send_json(status, body)
            return
        rv = store.get(job)
        if rv is None:
            self._fbot_review_err(404, "job_unknown", f"리뷰 대상 {job} 없음")
            return
        if tail == ".json":
            self._send_json_etag(200, rv)
        else:
            path = flat.get("path") or ""
            ctx = flat.get("ctx", "3")
            if not path or not ctx.isdigit() or not 0 <= int(ctx) <= 10:
                self._fbot_review_err(400, "bad_request", "path 필수 · ctx 는 0~10")
                return
            if path not in {f["path"] for f in rv["files"]}:
                self._fbot_review_err(404, "path_unknown", "요약 files 에 없는 경로")
                return
            body = store.diff(job, path)
            if body is None:
                self._fbot_review_err(404, "diff_unavailable", "이 경로의 diff 원천이 없음")
                return
            self._send_json_etag(200, body)

    _FBOT_SUB_ROUTE = re.compile(r"^/fbot-map/(bot|flow)/([A-Za-z0-9_.:\-]{1,160})\.json$")

    def _handle_fbot_map_sub(self, parsed):
        """`/fbot-map/bot/{id}.json`·`/flow/{id}.json`·`/ledger.json`·`/org.json` — 화면 계약 v2 서브 엔드포인트
        (prj1#Issue663_11_2, data-contract §2·§4). 전부 ETag/304."""
        path = parsed.path
        flat = {k: v[0] for k, v in parse_qs(parsed.query or "").items() if v}
        m = self._FBOT_SUB_ROUTE.match(path)
        root, prj = "", None
        if m:
            kind, key = m.group(1), m.group(2)
        elif path == "/fbot-map/ledger.json":
            kind, key = "ledger", ""
        elif path == "/fbot-map/org.json":
            kind, key = "org", ""
            raw = (flat.get("prj") or "").strip()
            prj = _fbot_prj(raw)
            if raw and prj is None:
                self._send_json(400, {"schema": fbot_map_v2.SCHEMA, "kind": "org",
                                      "error": {"code": "bad-param", "message": f"prj 형식 오류: {raw!r}"}})
                return
            flat["prj"] = "" if prj is None else str(prj)
        else:
            self._send_json(404, {"error": {"code": "not-found", "message": f"{path} 없음"}})
            return
        status, body, _stale = _fbot_map_sub_payload(kind, key, flat, root, prj)
        if status == 200:
            self._send_json_etag(200, body)
        else:
            self._send_json(status, body)

    _FBOT_MAP_ASSETS = {"fbot-map.js": "application/javascript; charset=utf-8", "app.css": "text/css; charset=utf-8",
                        "tokens.css": "text/css; charset=utf-8", "review.css": "text/css; charset=utf-8"}

    def _handle_fbot_map_asset(self, path: str):
        """`/assets/fbot-map/{fbot-map.js,app.css,tokens.css,review.css}` — 화이트리스트 밖 이름·경로 이탈은 404 (prj1#Issue663_11_4)."""
        name = path[len("/assets/fbot-map/"):]
        ctype = self._FBOT_MAP_ASSETS.get(name)
        if not ctype:
            self._send_json(404, {"error": "asset not found"})
            return
        try:
            with open(os.path.join(FBOT_MAP_ASSET_DIR, name), "rb") as f:
                data = f.read()
        except OSError:
            self._send_json(404, {"error": "asset not found"})
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")          # 화면 코드가 계약과 같이 움직인다 — 매번 재검증
        self.end_headers()
        self.wfile.write(data)

    def _handle_fbot_map_ui2(self):
        """`/fbot-map?ui=2` — 정적 셸 서빙 + 치환 3종(언어·SSE 채널·SSE 토큰)만. 화면 로직은 assets/fbot-map/ (server.py 인라인 금지)."""
        try:
            with open(os.path.join(FBOT_MAP_ASSET_DIR, "index.html"), encoding="utf-8") as f:
                shell = f.read()
        except OSError as e:
            log(f"GET /fbot-map?ui=2 — shell missing: {e}", "WARNING")
            self._send_fbot_map_notice(503, "핀봇 화면 자산을 찾지 못했습니다",
                                       f"<p>assets/fbot-map/index.html 을 읽지 못했습니다.</p><pre>{html.escape(str(e))}</pre>")
            return
        lang = i18n.norm_lang(_load_hub_setting().get("language"))
        for k, v in (("{{LANG}}", lang), ("{{SSE_CWD}}", FBOT_SSE_CHANNEL), ("{{SSE_TOKEN}}", _fbot_sse_token())):
            shell = shell.replace(k, html.escape(str(v), quote=True))
        data = shell.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _handle_fbot_map(self, parsed):
        """Issue402 ⓐ: 핀봇 조직도(`/fbot-map`) — `registry.db` 직독 **실시간 생성**.

        게이트는 `/projects-map` 과 같은 등급(데이터를 읽어 돌려줌)이라 진입점 공통
        `_ip_allowed()` 만 적용한다. 경로 입력면이 없고(DB 경로는 서버 고정) 쿼리는
        `root` 하나뿐이며 그 값도 레지스트리 루트 목록과 **대조**해서만 쓰므로
        traversal·주입 면이 생기지 않는다.

        파일 산출물을 만들지 않는 이유 — prj3#Issue438 ③ "중간 사영 파일 금지 · 판정
        단일 지점". `Issue_map.htm`·`Projects_map.htm` 패턴을 여기에 복제하면 조직 상태의
        판정원이 DB 와 파일 둘로 갈라진다.
        """
        import urllib.parse as _u
        _q = _u.parse_qs(parsed.query)
        root = (_q.get("root") or [""])[0].strip()
        # prj3#Issue488 ⓐ: 기본은 활성만. `?all=1` 이면 퇴근·종료까지 전부.
        show_all = (_q.get("all") or [""])[0].strip() in ("1", "true", "yes")
        # prj1#Issue454: 기록(완료·취소 배분, 원장에만 남은 고아)은 옵션이다 — 조직도의
        #   목적은 "지금 누가 누구에게 일을 시키는가" 이고 잔재는 그 목적이 아니다(사용자).
        show_hist = (_q.get("hist") or [""])[0].strip() in ("1", "true", "yes")
        # prj3#Issue494: 탭 2개, 같은 라우트 — map(관계 구조, 기본) · roster(명부·배분 원장).
        #   별도 라우트(/fbot-roster)를 두지 않는다: 계약 §hub 주입 "신규 UI 채널 금지" 취지
        #   + root/all/hist 필터가 두 탭에 공통이라 쿼리 조합이 한 라우트에서 자연스럽다.
        # prj3#Issue538: 탭 3개로. org = 선언된 조직(부서·자리) + 상태 오버레이.
        #   map 이 "누가 누구를 부렸나"(관계)라면 org 는 "누가 있어야 하나"(구조)다 —
        #   공석은 관계가 없으므로 map 에는 원리적으로 나타날 수 없다.
        # prj1#Issue663_11_4: 새 화면(v2 계약만 먹는 4뷰+서랍)은 ?ui=2 로 병행 — 기존 4탭(v1)은 기본 유지.
        #   셸은 정적 자산이라 레지스트리(_fbot_org_data)를 읽지 않는다 — 데이터는 화면이 /fbot-map.json?v=2 로 당긴다.
        if (_q.get("ui") or [""])[0].strip() == "2":
            self._handle_fbot_map_ui2()
            return
        _tab = (_q.get("tab") or [""])[0].strip()
        # prj3#Issue588: 기본 탭 = board. 설계 §이행 u4 — 보드(3-pane, 클라이언트
        #   렌더)가 상시 관제 진입점이고 mermaid 그래프는 `?tab=map` 으로 명시해야
        #   나오는 부차 뷰다. Issue576·580 결과 절이 "기본 탭 board" 라 적었으나
        #   이 줄은 그때 바뀌지 않았다(오기록) — 탭 없는 주소가 계속 mermaid 였다.
        tab = _tab if _tab in ("roster", "org", "map") else "board"
        _prj_raw = (_q.get("prj") or [""])[0].strip()
        org_prj = _fbot_prj(_prj_raw)          # prj3#Issue1062 — 영숫자 id(9t)
        # prj3#Issue562 — 흐름 필터. job 은 원장 id 형식만 통과(입력을 그대로 그림에 싣지 않는다)
        _job = (_q.get("job") or [""])[0].strip()
        flow_job = _job if re.fullmatch(r"fbotdisp-[0-9]+-[0-9a-f]{8}", _job) else ""
        flow_problem = (_q.get("flow") or [""])[0].strip() == "problem"
        data = _fbot_org_data(root, org_prj)
        if data["error"]:
            # 조용히 빈 맵을 그리면 "봇이 없다" 로 읽힌다 — Issue400 이 bots_error 를
            #   분리한 것과 같은 이유로 오류는 세운다.
            log(f"GET /fbot-map — registry error: {data['error']}", "WARNING")
            self._send_fbot_map_notice(
                503, "핀봇 레지스트리를 읽지 못했습니다",
                f"<p>조직도는 <code>registry.db</code> 를 직접 읽어 그립니다. "
                f"읽기가 실패해 <b>조직이 없는 것인지 못 읽은 것인지</b> 구분할 수 없어 "
                f"빈 그림 대신 이 오류를 표시합니다.</p>"
                f"<pre>{html.escape(data['error'])}</pre>")
            return
        # prj3#Issue538: 봇이 0이어도 **선언된 자리가 있으면** 그린다. 조직도가 봇의
        #   파생물이던 시절의 판정이라 그대로 두면 공석 모델이 화면에 닿지 못한다.
        if not data["nodes"] and not (data.get("org") or {}).get("seats"):
            self._send_fbot_map_notice(
                404, "핀봇이 아직 없습니다",
                "<p>레지스트리에 등록된 핀봇이 없습니다. fbot 미설치이거나 "
                "채용(스폰)이 아직 한 건도 없는 상태입니다.</p>"
                "<p>설계·절차: <code>~/.claude/_doc_arch/fbot-arch.md</code></p>")
            return
        self._send_htm_html(self._render_fbot_map(data, show_all, show_hist, tab, org_prj,
                                                  flow_job=flow_job, flow_problem=flow_problem),
                            os.path.join(REPO_ROOT, "fbot-map.htm"))

    def _handle_fbot_event(self, parsed):
        """prj3#Issue575 — 봇 훅이 원장 커밋 뒤 best-effort 로 알리는 이벤트. 저장하지 않는다(원장이 정본) —
        SSE 채널 `fbot` 에 broadcast 만. 보드는 이것을 받아 /fbot-map.json 을 다시 당긴다."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        data = {"bot": str(body.get("bot") or ""), "type": str(body.get("type") or ""),
                "ref": str(body.get("ref") or ""), "ts": int(time.time())}
        n = sse_broadcast(cwd_hash(FBOT_SSE_CHANNEL), "fbot", data)
        self._send_json(200, {"ok": True, "sent": n})

    def _handle_fbot_mq_confirm(self, parsed):
        """prj3#Issue580 — 승인 필요 액션(wake·해고 검토·스폰)을 aoa-mq [컨펌] 으로 올린다. hub 는 큐에 넣기만 하고
        집행하지 않는다 — 사람이 /mq 에서 ACK 한 뒤 세션이 수행한다(사람 승인 게이트를 UI 가 우회하지 않는다)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"}); return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err}); return
        action = str(body.get("action") or "").strip(); bot = str(body.get("bot") or "").strip()
        ALLOWED = {"wake": "재기동(wake)", "terminate": "해고 검토", "spawn": "신규 스폰"}
        if action not in ALLOWED or not bot:
            self._send_json(400, {"error": "action(wake|terminate|spawn)·bot required"}); return
        # Issue491 — 버튼을 지우는 것은 UI 이고 엔드포인트는 직접 호출될 수 있다. 상비봇 해고는
        #   여기서도 거부한다. 판정 불가(원장 못 읽음)면 **막는다** — 해고는 되돌릴 수 없어
        #   fail-open 이 곧 사고다. wake·spawn 은 골격을 해치지 않으므로 그대로 통과시킨다.
        if action == "terminate":
            ok_guard, core_ids = _fbot_core_guard()
            if not ok_guard:
                self._send_json(503, {"error": "상비봇 판정 불가(registry.db 읽기 실패) — 해고 검토 요청을 보류합니다"}); return
            if bot in core_ids:
                self._send_json(409, {"error": f"{bot} 은 상비 핀봇입니다 — 조직 골격이라 해고 대상이 아닙니다 (Issue491)"}); return
        note = str(body.get("note") or "").strip()
        msg = f"[컨펌] 핀봇 {ALLOWED[action]} 요청 — {bot}" + (f" · {note}" if note else "") + " (hub 보드에서 요청, prj3#Issue580)"
        enq = os.path.join(FBOT_ROOT, "mcp", "aoa-mq", "aoa-mq-enqueue.sh")
        if not os.path.exists(enq):
            self._send_json(503, {"error": f"aoa-mq-enqueue.sh 없음: {enq}"}); return
        try:
            r = subprocess.run([enq, "--message", msg, "--alert", "--source", "hub-board"],
                               capture_output=True, text=True, timeout=15)
            ok = r.returncode == 0
            self._send_json(200 if ok else 422, {"ok": ok, "msg": msg,
                            "detail": (r.stdout or r.stderr).strip()[:300]})
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _handle_fbot_prj_lead(self, parsed):
        """Issue658 — `?prj=<N>` → 그 prj 팀장·전송 가능 여부. 조회만 한다(원장 쓰기 없음) — 전송은 `/fbot-inbox-send`."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        q = parse_qs(parsed.query or "")
        out = _fbot_prj_lead((q.get("prj") or [""])[0])
        self._send_json(200 if out.get("ok") else 400, out)

    def _handle_fbot_inbox_send(self, parsed):
        """prj3#Issue576 — 보드 카드의 「요청 보내기」. 판정(매니저 여부·적재)은 `fbot-inbox.py send` 가 한다 —
        hub 는 얇은 래퍼다. 해고 등 승인이 필요한 액션은 여기 없다. 수신 매니저가 퇴근이면 `send` 가 HR 게이트
        `wake` 판정을 거쳐 스스로 깨운다(prj3#Issue734) — hub 가 판정·스폰을 따로 하지 않는다."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        to = str(body.get("to") or "").strip(); text = str(body.get("body") or "").strip()
        if not to or not text:
            self._send_json(400, {"error": "to·body required"})
            return
        inbox = _fbot_inbox_script()
        if not os.path.exists(inbox):
            self._send_json(503, {"error": f"fbot-inbox.py 없음: {inbox}"})
            return
        cmd = [sys.executable, inbox, "send", "--to", to, "--body", text, "--from-session", "hub-board",
               "--kind", str(body.get("kind") or "ask")]
        _iprj = _fbot_prj(body.get("prj"))      # prj3#Issue1062 — 영숫자 id(9t)
        if _iprj is not None:
            cmd += ["--prj", str(_iprj)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            try:
                out = json.loads(r.stdout or "{}")
            except ValueError:
                out = {"ok": False, "error": (r.stdout or r.stderr).strip()[:400]}
            self._send_json(200 if out.get("ok") else 422, out)
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _handle_fbot_inbox_reply(self, parsed):
        """Issue561 — 보드 카드의 질문 답하기(prj3#Issue749). `fbot-inbox.py reply --status done` 얇은 래퍼 —
        질문 판정·배분 `blocked → open` 복귀·묻던 봇 재기동은 전부 prj3 `reply` 가 한다(여기 복제하지 않는다)."""
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        inbox = _fbot_inbox_script()
        if not os.path.exists(inbox):
            self._send_json(503, {"error": f"fbot-inbox.py 없음: {inbox}"})
            return
        cmd, err = _fbot_inbox_reply_cmd(inbox, body)
        if err:
            self._send_json(400, {"error": err})
            return
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            try:
                out = json.loads(r.stdout or "{}")
            except ValueError:
                out = {"ok": False, "error": (r.stdout or r.stderr).strip()[:400]}
            self._send_json(200 if out.get("ok") else 422, out)
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _handle_fbot_org_disband(self, parsed):
        """prj3#Issue689: 보드 「해산」·「복원」 버튼.

        hub 는 판정·기록을 하지 않는다 — `fbot-org.py disband` 가 kv 에 해산 시각을 남기고
        (career·자리 불변), 구성 판정은 `team_formed` 가 한다. 여기는 CLI 호출과 캐시 무효화만.
        """
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        prj = _fbot_prj(body.get("prj"))         # prj3#Issue1062 — 영숫자 id(9t)
        if prj is None:
            self._send_json(400, {"error": "prj 필요(숫자 또는 숫자+영소문자 접미 — ex) 42·9t)"})
            return
        org = os.path.join(FBOT_ROOT, "hooks", "fbot-org.py")
        if not os.path.exists(org):
            self._send_json(503, {"error": f"fbot-org.py 없음: {org}"})
            return
        cmd = [sys.executable, org, "disband", "--prj", str(prj), "--apply", "--by", "hub-fbot-board"]
        if body.get("undo"):
            cmd.append("--undo")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            self._send_json(504, {"error": "fbot-org disband 응답 없음(20s)"})
            return
        try:
            out = json.loads(r.stdout or "{}")
        except ValueError:
            out = {"ok": False, "error": (r.stderr or r.stdout or "")[:300]}
        _org_formed_invalidate(prj)
        if r.returncode != 0 or not out.get("ok"):
            log(f"POST /fbot-org-disband FAIL prj={prj}: {out.get('error') or r.stderr[:200]}", "WARNING")
            self._send_json(409, {"ok": False, "error": out.get("error") or "해산 실패"})
            return
        log(f"POST /fbot-org-disband prj={prj} {'undo' if body.get('undo') else 'disband'}")
        self._send_json(200, out)

    def _handle_fbot_dispatch_close(self, parsed):
        """prj3#Issue502 ⓑ: ⏳ 미종결 원장 원클릭 종결.

        hub 는 원장을 **직접 UPDATE 하지 않는다** — 계약 §배분 status "원장 직접 UPDATE
        금지". 판정(미종결 open/blocked 한정)·집행·기록(사유·주체·race 방어)은 전부
        `fbot-lead.py cancel` 판정 단일 지점에 맡기고, hub 는 그 CLI 를 호출만 한다.
        사유는 필수 계약이므로 서버가 출처("fbot-map 원클릭")를 박아 생성한다.
        """
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        job_id = str(body.get("job_id") or "").strip()
        if not job_id:
            self._send_json(400, {"error": "job_id required"})
            return
        why = str(body.get("why") or "").strip()
        # taskmgr 해석 — 배포 정본(~/.claude/hooks) 우선, 번들 배치(services/hub 기준
        #   ../../hooks — plugins/fpm-core 레이아웃)는 폴백. 아이콘의 FBOT_ROOT 와 같은 축.
        mgr = os.path.join(FBOT_ROOT, "hooks", "fbot-lead.py")
        if not os.path.exists(mgr):
            alt = os.path.normpath(os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "..", "..",
                "hooks", "fbot-lead.py"))
            if os.path.exists(alt):
                mgr = alt
        if not os.path.exists(mgr):
            self._send_json(503, {"error": f"fbot-lead.py 없음: {mgr}"})
            return
        reason = ("fbot-map ⏳ 원클릭 회수" + (f" — {why}" if why else "")
                  + " (prj3#Issue502)")
        try:
            r = subprocess.run(
                [sys.executable, mgr, "cancel", "--job-id", job_id,
                 "--reason", reason, "--by", "hub-fbot-map"],
                capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            self._send_json(504, {"error": "fbot-lead cancel 응답 없음(20s)"})
            return
        if r.returncode != 0:
            # 실패를 삼키지 않는다 — 대상 부재(이미 종결)·검증 거부가 그대로 사용자에게 간다.
            log(f"POST /fbot-dispatch-close FAIL job={job_id}: "
                f"{(r.stderr or r.stdout).strip()[:400]}", "WARNING")
            self._send_json(409, {"error": (r.stderr or r.stdout).strip()[:800]})
            return
        log(f"POST /fbot-dispatch-close job={job_id} — taskmgr cancel OK")
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            out = {"raw": r.stdout.strip()[:800]}
        self._send_json(200, {"ok": True, "result": out})

    def _send_fbot_map_notice(self, code: int, title: str, body_html: str):
        """조직도 비정상 경로(레지스트리 오류·봇 0)의 안내 HTML. raw JSON 을 돌려주면
        새 탭에 문자열만 뜨므로 사람이 읽는 페이지로 내보낸다 (`/projects-map` 선례)."""
        page = (
            "<!doctype html><html lang=ko><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)}</title><style>"
            "body{font:15px/1.6 -apple-system,system-ui,sans-serif;max-width:760px;"
            "margin:3rem auto;padding:0 1.2rem;color:#222}"
            "h1{font-size:1.25rem}code{background:#f2f2f5;padding:.15em .4em;border-radius:4px}"
            "pre{background:#1e1e24;color:#e8e8ee;padding:1rem;border-radius:8px;overflow-x:auto}"
            "@media(prefers-color-scheme:dark){body{background:#16161a;color:#ddd}"
            "code{background:#2a2a33}}"
            "</style></head><body>"
            f"<h1>🤖 {html.escape(title)}</h1>{body_html}"
            "</body></html>").encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    @staticmethod
    def _render_fbot_map(data: dict, show_all: bool = False,
                         show_hist: bool = False, tab: str = "map",
                         org_prj=None, flow_job: str = "", flow_problem: bool = False) -> bytes:
        """조직도 페이지 HTML. mermaid 는 서버 표준 런타임(`_normalize_mermaid_runtime`)이
        `_send_htm_html` 에서 주입하므로 여기서 `<script>` 를 저작하지 않는다.

        명부·원장 표를 **함께** 싣는 이유 — 다이어그램이 못 뜨는 환경(런타임 차단·구
        브라우저)에서도 같은 사실을 읽을 수 있어야 한다. 조직 관측이 렌더 성공 여부에
        걸리면 "묻지 않아도 안다"(prj3#Issue438) 가 그 순간 무너진다.

        prj3#Issue488: 기본 화면은 **활성만** 그리고 `show_all` 로 전체를 복원한다. 교착
        판정은 필터 **전 원본** 기준이다 — 걸러낸 뒤에 세면 퇴근한 대상에게 걸린 유실
        배분이 그림에서도 경고에서도 **함께 사라진다.** 그것이 정확히 잡아야 할 대상이다.
        """
        import urllib.parse as _u
        full = data
        dl = _fbot_deadlocks(full)
        data = _fbot_view_filter(full, show_all, show_hist)
        nodes = {n["bot_id"]: n for n in data["nodes"]}
        # 걸러진 뒤에도 경고문에는 원본 호칭이 필요하다(잘려나간 봇을 가리켜야 하므로).
        all_nodes = {n["bot_id"]: n for n in full["nodes"]}
        root = data["root_filter"]
        esc = html.escape

        # 루트 필터 칩 — ⓓ `?root=` 로 해당 루트 하위 트리만 본다.
        #   ⚠️ 칩 이동으로 표시 옵션이 풀리면 안 되므로 all·hist 를 링크에 실어 나른다(Issue454).
        def _href(root_id=None, all_on=None, hist_on=None, tab_to=None, prj_to=None):
            a = show_all if all_on is None else all_on
            h = show_hist if hist_on is None else hist_on
            r = root if root_id is None else root_id
            # prj3#Issue494: 탭도 함께 실어 나른다 — 칩·토글 이동으로 탭이 풀리면 안 된다.
            #   prj3#Issue588: 생략 대상이 map → **board** 로 바뀌었다(기본 탭 전환).
            #   그래프는 `?tab=map` 을 명시해 실어야 링크가 안 풀린다.
            t = tab if tab_to is None else tab_to
            # prj3#Issue538: 탭 이름을 하드코딩하지 않는다 — `roster` 만 싣던 종전 식은
            #   탭이 3개가 되자 org 링크에서 쿼리가 통째로 빠져 **클릭해도 이동하지
            #   않았다**(테스트가 잡았다). 기본값 하나만 생략한다(현재 board).
            pj = org_prj if prj_to is None else prj_to
            parts = (([("tab", t)] if t and t != "board" else []) +
                     ([("prj", str(pj))] if pj else []) +
                     ([("root", r)] if r else []) +
                     ([("all", "1")] if a else []) + ([("hist", "1")] if h else []))
            q = "&amp;".join(f"{k}={_u.quote(v)}" for k, v in parts)
            return "/fbot-map" + ("?" + q if q else "")

        if tab == "org":
            # 🔴 조직 탭의 축은 **프로젝트**다. 루트(= 관계 그래프의 그룹 단위)를 여기
            #   두면 칩을 눌러도 화면이 그대로여서 "탭마다 차이가 없다" 로 읽힌다
            #   (사용자 관측 2026-09-06). 축이 다르면 필터도 달라야 한다.
            _scopes = sorted((data.get("org") or {}).get("all_scopes") or [],
                             key=lambda x: _org_scope_key(x[0]))
            chips = ['<a class="fm-chip%s" href="%s">전체</a>'
                     % ("" if org_prj else " on", _href(prj_to=""))]
            # prj3#Issue689 — 칩도 **구성 중 팀만**. 고른 prj 는 휴면이어도 남긴다(고르면 갇히지 않게)
            _si_c = (data.get("org") or {}).get("scope_info") or {}
            _n_dorm = 0
            for _sp, _stitle in _scopes:
                if (_si_c.get(_sp) or {}).get("formed", True) is False and org_prj != _sp:
                    _n_dorm += 1
                    continue
                chips.append('<a class="fm-chip%s" href="%s">prj%s · %s</a>'
                             % (" on" if org_prj == _sp else "", _href(prj_to=_sp),
                                _sp, esc(_stitle)))
            if _n_dorm:
                chips.append('<span class="fm-chip dormant" title="최근 3일 활동 없음·해산 — 보드 「휴면」 에서 볼 수 있다">휴면 %d</span>' % _n_dorm)
        else:
            chips = ['<a class="fm-chip%s" href="%s">전체</a>'
                     % ("" if root else " on", _href(root_id=""))]
            _cm = full.get("chip_meta") or {}
            for rid in full["roots"]:
                t = (_cm.get(rid) or all_nodes.get(rid) or {}).get("title") or rid
                chips.append('<a class="fm-chip%s" href="%s">%s</a>'
                             % (" on" if rid == root else "", _href(root_id=rid), esc(t)))
            # Issue615 — 루트 칩(다중 서버 대비) 뒤에 **구성 중 팀**의 팀장 칩. 구성 판정은
            #   조직 탭 칩과 같은 Issue689 scope_info — 판정기가 없으면(빈 표) 전부 보인다.
            _si_m = (full.get("org") or {}).get("scope_info") or {}
            # 그릴 봇이 없는 팀장 칩은 비활성(사용자 지적 2026-10-08) — 판정은 그림과 같은
            #   _fbot_view_filter 를 **필터 전 전수**에 걸어 본다(지금 보는 팀장과 무관하게)
            _vis = {n["bot_id"] for n in
                    _fbot_view_filter(full.get("whole") or full, show_all, show_hist)["nodes"]}
            _lt = full.get("lead_tree") or {}
            for lid in full.get("leads") or []:
                ln = _cm.get(lid) or all_nodes.get(lid) or {}
                _fi = _si_m.get(ln.get("prj"), _si_m.get(str(ln.get("prj"))))
                if _si_m and lid != root and not (_fi or {}).get("formed", False):
                    continue
                # «전체» 뒤로는 활성만 — 흐린 칩으로도 남기지 않는다(사용자 지시 2026-10-08).
                #   지금 보는 팀장(root)은 예외: 칩이 사라지면 어디를 보는지 잃는다
                if lid != root and not any(b in _vis for b in _lt.get(lid, [lid])):
                    continue
                chips.append('<a class="fm-chip lead%s" href="%s">prj%s · %s</a>'
                             % (" on" if lid == root else "", _href(root_id=lid),
                                esc(str(ln.get("prj"))), esc(ln.get("title") or lid)))

        # ⓐ 표시 옵션 토글 2종(Issue454) — 루트 선택은 유지한 채 축만 바꾼다.
        #   [퇴근 포함] = 하루 축 복원(all) · [기록 포함] = 완료·취소 배분과 원장 고아(hist).
        #   «현재 상태 라벨 + 반대 방향 버튼» 을 나란히 두면 반대로 읽힌다(사용자 관측
        #   2026-09-26: "표시 전체 · ← 활성만 보기"). 세그먼트로 그려 현재 칸만 on·비링크로 둔다.
        def _seg(cur_on, off_label, on_label, href_other, tip):
            def _cell(lbl, is_cur):
                if is_cur:
                    return '<span class="fm-seg-on">%s</span>' % esc(lbl)
                return '<a href="%s">%s</a>' % (href_other, esc(lbl))
            return ('<span class="fm-seg" title="%s">%s%s</span>'
                    % (esc(tip), _cell(off_label, not cur_on), _cell(on_label, cur_on)))
        _seg_show = _seg(show_all, "활성만", "전체", _href(all_on=not show_all),
                         "전체 = 퇴근·종료한 봇·배분까지 그린다")
        _seg_hist = _seg(show_hist, "숨김", "포함", _href(hist_on=not show_hist),
                         "포함 = 완료·취소된 배분과 원장 고아까지 그린다")
        _hidden = len(full["nodes"]) - len(data["nodes"])
        _hidden_d = len(full["dispatch"]) - len(data["dispatch"])

        warn = ""

        def _nm(b):
            return esc((all_nodes.get(b) or {}).get("title") or b)

        # ⓒ 경고 — 페이지 맨 위(탭 밖 공통)에 세운다. 비어 있다는 것 자체가 "지금 막힌
        #   일은 없다" 는 정보다. prj3#Issue502 ⓐ: 성격이 다른 판정을 한 등급으로 내지
        #   않는다 — ⛔ 교착(순환 + 명부 부재: 스스로 안 풀림, 개입 대상)과 ⏳ 미종결
        #   원장(대상 퇴근 + 정체: 대개 원장만 안 닫힌 것, 회수·관망 대상)을 가른다.
        #   한 등급이면 전부 "고장" 으로 읽히고, 반복 노출이 경보를 배경 소음으로 만들어
        #   진짜 ②(순환)가 떴을 때도 안 보이게 된다.
        def _age(e):
            return (" · %.1f시간 경과" % ((time.time() - e["ts"]) / 3600.0)
                    ) if e.get("ts") else ""

        def _close_btn(e, why):
            # ⓑ 원클릭 종결 — 집행은 hub 직접 UPDATE 가 아니라 taskmgr cancel 경유
            #   (POST /fbot-dispatch-close). job_id 가 없는 엣지(구 데이터)는 버튼 생략.
            jid = e.get("job_id") or ""
            if not jid:
                return ""
            return (' <button class="fm-close-btn" data-job="%s" data-why="%s">'
                    '원장 종결</button>' % (esc(jid), esc(why)))

        if dl["hard_count"]:
            items = []
            for cyc in dl["cycles"]:
                items.append(
                    '<li><b>순환 대기</b> — %s<br>'
                    '<span class="fm-mute">서로를 기다려 스스로는 풀리지 않습니다.</span></li>'
                    % esc(" → ".join((all_nodes.get(b) or {}).get("title") or b
                                     for b in cyc)))
            for e in dl["hard_orphans"]:
                items.append(
                    '<li><b>유실 배분</b> — %s → %s (%s) : %s%s<br>'
                    '<span class="fm-mute">받은 쪽이 명부에 존재하지 않아 아무도 수행하지 '
                    '않는데 원장은 열려 있습니다.</span></li>'
                    % (_nm(e["src"]), _nm(e["dst"]), esc(e["issue"] or "이슈 미상"),
                       esc(e["why"]), _age(e)))
            warn += ('<div class="fm-dead"><b>⛔ 교착 %d건</b><ul class="fm-dl">%s</ul>'
                     '</div>' % (dl["hard_count"], "".join(items)))
        if dl.get("spawning"):
            # prj3#Issue573 — 스폰 대기는 경고가 아니라 진행 중 안내다. 종결 버튼을 두지 않는다
            _sp = "".join('<li><b>스폰 대기</b> — %s → %s (%s) : 출근 대기 %d초</li>'
                          % (esc(all_nodes.get(e["src"], {}).get("title") or e["src"]),
                             esc(all_nodes.get(e["dst"], {}).get("title") or e["dst"]),
                             esc((e.get("issue") or "")[:60]), int(time.time() - int(e.get("since") or 0)))
                          for e in dl["spawning"])
            warn += ('<div class="fm-warn fm-open"><b>🚀 스폰 대기 %d건</b> <span class="fm-mute">— 배분 직후 워커가 뜨는 중입니다(유예 %d분). '
                     '이 창이 지나도 퇴근이면 미종결로 바뀝니다.</span><ul class="fm-dl">%s</ul></div>'
                     % (len(dl["spawning"]), FBOT_SPAWN_GRACE_SECS // 60, _sp))
        if dl.get("waiting_child"):
            # prj3#Issue991 — 하위가 일하는 중인 팀장 배분은 유실이 아니라 완료 대기다. 종결 버튼을 두지 않는다
            _wc = "".join('<li><b>완료대기</b> — %s → %s (%s) : 하위 진행 중</li>'
                          % (esc(all_nodes.get(e["src"], {}).get("title") or e["src"]),
                             esc(all_nodes.get(e["dst"], {}).get("title") or e["dst"]),
                             esc((e.get("issue") or "")[:60]))
                          for e in dl["waiting_child"])
            warn += ('<div class="fm-warn fm-open"><b>🔵 완료대기 %d건</b> <span class="fm-mute">— 팀장이 워커 보고를 기다리는 중입니다. '
                     '하위 배분이 끝나면 보고로 기상합니다(원장 종결 대상 아님).</span><ul class="fm-dl">%s</ul></div>'
                     % (len(dl["waiting_child"]), _wc))
        if dl.get("auto_wake"):
            # prj1#Issue630 — tick(30분)이 깨우는 중인 건: 미종결 수에 넣지 않고 종결 버튼도 내지 않는다(상한 뒤 mq 로 올라감)
            _aw = "".join("<li>%s</li>" % _fbot_ledger_details(
                "자동 재기상", _nm(e["src"]), _nm(e["dst"]), e["issue"],
                "시도 %d/%d%s" % (e.get("attempts") or 0, FBOT_AUTO_WAKE_LIMIT, _age(e)),
                e.get("job_id") or "",
                "봇은 초 단위로 재출근할 수 있어 교착이 아닙니다 — tick 이 약 30분마다 깨우고, "
                "%d회 뒤에도 안 되면 mq 로 올라갑니다." % FBOT_AUTO_WAKE_LIMIT)
                for e in dl["auto_wake"])
            warn += ('<details class="fm-warn"><summary><b>🔁 자동 재기상 대기 %d건</b> '
                     '<span class="fm-mute">(시도 %s/%d · 약 30분마다)</span></summary>'
                     '<ul class="fm-dl">%s</ul></details>'
                     % (len(dl["auto_wake"]), "·".join(str(e.get("attempts") or 0) for e in dl["auto_wake"]),
                        FBOT_AUTO_WAKE_LIMIT, _aw))
        if dl["soft_count"]:
            items = []
            for e in dl["soft_orphans"]:
                _gaveup = int(e.get("attempts") or 0) >= FBOT_AUTO_WAKE_LIMIT
                items.append("<li>%s</li>" % _fbot_ledger_details(
                    "미종결", _nm(e["src"]), _nm(e["dst"]), e["issue"], "%s : %s" % (e["why"], _age(e).strip(" ·")),
                    e.get("job_id") or "",
                    ("사람 개입 — mq 로 올라감: 자동 재기상 %d회로도 깨우지 못했습니다. 작업이 이미 끝났다면 원장을 종결(회수)하십시오."
                     % FBOT_AUTO_WAKE_LIMIT) if _gaveup else
                    ("자동 재기상 경로 밖입니다(tick 이 만지지 않은 오래된 배분). 작업이 이미 끝났다면 원장을 종결(회수)하십시오."
                     if not e.get("attempts") else
                     "작업이 이미 끝났다면 원장을 종결(회수)하십시오."),
                    _close_btn(e, e["why"])))
            for e in dl.get("child_held") or []:
                # prj3#Issue1023 — 하위 보류: 종결 버튼 없음(하위가 풀리면 보고로 기상 — 닫으면 보류 중인 일의 부모만 사라진다)
                items.append("<li>%s</li>" % _fbot_ledger_details(
                    "하위 보류", _nm(e["src"]), _nm(e["dst"]), e["issue"], _age(e).strip(" ·"),
                    e.get("job_id") or "",
                    "하위 배분이 보류(deferred·blocked)뿐입니다. 하위 보류가 풀리면 보고로 기상합니다 — 종결 대상이 아닙니다."))
            for e in dl["stale"]:
                items.append("<li>%s</li>" % _fbot_ledger_details(
                    "정체", _nm(e["src"]), _nm(e["dst"]), e["issue"], "open %.1f시간" % e["hours"],
                    e.get("job_id") or "",
                    "임계 %g시간을 넘겼습니다 — 죽었다고 단정할 수 없어 관망 대상입니다. "
                    "무의미해진 배분이면 종결하십시오." % dl["stale_hours"],
                    _close_btn(e, "정체(stale)")))
            # ⓒ 계수 분리 — ⛔ 건수를 함께 적어 "진짜 교착은 N건" 이 바로 읽히게 한다.
            warn += ('<div class="fm-warn fm-open"><b>⏳ 미종결 원장 %d건</b> '
                     '<span class="fm-mute">— 진짜 교착(⛔)은 %d건입니다. 종결은 '
                     '<code>fbot-lead.py cancel</code> 경유(원장 직접 UPDATE 금지)'
                     '.</span><ul class="fm-dl">%s</ul></div>'
                     % (dl["soft_count"], dl["hard_count"], "".join(items)))

        if data["unknown_root"]:
            warn += ('<div class="fm-warn">⚠ <code>root=%s</code> 는 루트 핀봇이 아닙니다 '
                     '— 전체 조직도를 표시합니다.</div>' % esc(root))
        orphans = [n for n in data["nodes"] if n["orphan"]]
        if orphans and show_hist:
            # role 이 있으면 "무엇을 했는지" 를 배너에서도 바로 읽을 수 있게 붙인다
            #   (prj3#Issue483) — 없으면 기존처럼 bot_id 만.
            orph_labels = [(f'{n["bot_id"]} · {n["role"]}' if n["role"] else n["bot_id"])
                          for n in orphans]
            warn += ('<div class="fm-warn">⚠ 배분 원장에만 있고 명부(<code>bot</code> 테이블)에 '
                     '없는 대상 %d건: %s — 노드를 지우면 엣지가 조용히 사라지므로 '
                     '점선으로 구분해 남겨둡니다.</div>'
                     % (len(orphans), esc(", ".join(orph_labels))))

        # 아이콘·개체색은 채용 시 생성된 것(prj3#Issue438 ③)을 재사용한다 —
        #   조직도용 새 색 체계를 만들지 않는다(Issue402 ⓔ).
        def _icon_cell(n):
            if n["orphan"]:
                return '<span class="fm-dot fm-dot-orphan">?</span>'
            uri = n.get("icon_uri") or ""
            if uri:
                return '<img class="fm-icon" src="%s" alt="%s">' % (esc(uri), esc(n["role"]))
            c = n["color"] or "#999"
            return '<span class="fm-dot" style="background:%s"></span>' % esc(c)

        tbody = []
        # prj1#Issue451: 명부는 **항상 전수**다 — 그래프에서 걸러진 퇴역(휴직·해고)의
        #   보존처가 이 표다(career 열이 구분을 담당). 그룹 호칭 조회도 전수 기준.
        for n in full["nodes"]:
            group = all_nodes.get(n["root"], {}).get("title") or n["root"]
            task = n["current_task"] or ""
            # Issue445 — 소속(그룹=루트)만으로는 "누가 시켰나" 를 답할 수 없다. 루트는
            #   조직의 꼭대기고 **직속 지시자**는 그 사이에 있다. 부모가 명부에서 사라졌으면
            #   id 를 그대로 둔다(있지도 않은 호칭을 지어내지 않는다).
            par = n.get("parent") or ""
            par_cell = (esc(nodes.get(par, {}).get("title") or par) if par
                        else '<span class="fm-mute">—</span>')
            # 세션 UUID 는 **전문을 싣는다** — 사용자가 손에 든 UUID 를 Ctrl+F 로 찾는 것이
            #   이 열의 용도다. 앞 8자만 줄여 놓으면 그 검색이 그대로 실패한다.
            sid = n.get("session_id") or ""
            pane = n.get("tmux_target") or ""
            # prj1#Issue621 — 열 폭. 워커 호칭은 작업 지시 전문일 수 있다(prj3#Issue1033). 자동 레이아웃이
            #   그 열에 폭을 몰아주면 짧은 열이 `le/a/d` 처럼 글자 단위로 쪼개진다 → 짧은 열은 `fm-nw`,
            #   긴 열(호칭·현재 작업)은 `fm-clip`(폭 상한 + 3줄 말줄임)이고 전문은 title 툴팁에 남긴다.
            #   소속·지시자도 호칭이라 길 수 있어 `fm-clip fm-s`(좁은 상한)로 둔다.
            par_title = (nodes.get(par, {}).get("title") or par) if par else ""
            tbody.append(
                "<tr%s><td>%s</td><td><div class=\"fm-clip\" title=\"%s\">%s%s</div></td>"
                "<td><code>%s</code></td><td class=\"fm-nw\">%s</td>"
                "<td class=\"fm-nw\">%s %s</td><td class=\"fm-nw\">%s</td><td class=\"fm-nw\">%s</td>"
                "<td><div class=\"fm-clip fm-s\" title=\"%s\">%s</div></td>"
                "<td><div class=\"fm-clip fm-s\" title=\"%s\">%s</div></td>"
                "<td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    ' class="fm-orphan"' if n["orphan"] else "",
                    _icon_cell(n),
                    esc(n["title"]), esc(n["title"]),
                    ' <span class="fm-badge">루트</span>' if n["root"] == n["bot_id"] and not n["orphan"] else "",
                    esc(n["bot_id"]), esc(n["role"]),
                    esc(n["state_emoji"]), esc(n["state_label"] or "—"),
                    esc(n["career"] or "—"),
                    ("prj%s" % esc(str(n["prj"]))) if n["prj"] is not None else "—",
                    esc(group), esc(group),
                    esc(par_title), par_cell,
                    ('<code class="fm-sid">%s</code>' % esc(sid)) if sid
                    else '<span class="fm-mute">—</span>',
                    ('<code>%s</code>' % esc(pane)) if pane
                    else '<span class="fm-mute">—</span>',
                    ('<div class="fm-clip" title="%s">%s</div>' % (esc(task), esc(task))) if task
                    else '<span class="fm-mute">—</span>'))

        dbody = []
        # prj1#Issue454: 원장 표도 명부처럼 **항상 전수** — 그래프에서 물러난 기록의 보존처.
        for e in sorted(full["dispatch"], key=lambda x: -x["ts"]):
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(e["ts"])) if e["ts"] else "—"
            dbody.append(
                "<tr%s><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    ' class="fm-cancel"' if e["status"] == "cancelled" else "",
                    esc(when),
                    esc(nodes.get(e["src"], {}).get("title") or e["src"]),
                    esc(nodes.get(e["dst"], {}).get("title") or e["dst"]),
                    esc(e["issue"] or "—"), esc(e["status"] or "—")))
        if not dbody:
            dbody.append('<tr><td colspan="5" class="fm-mute">배분 원장에 이 범위의 '
                         '기록이 없습니다 — 채용 관계만으로 그려진 그룹입니다.</td></tr>')

        # prj3#Issue595: mermaid 소스 대신 Cytoscape elements 를 심는다(설계 §그래프 3세대).
        #   빈 그래프일 때 컨테이너를 만들지 않는 규칙은 그대로 유지한다 — 종전엔 빈 mermaid
        #   블록이 "Syntax Error" 폭탄 그림을 띄웠고(실측 2026-09-01, prj3#Issue488 회귀),
        #   지금은 폭탄 대신 **빈 캔버스**가 남을 뿐이지만 "왜 비었는지" 를 적는 편이 낫다.
        _org_els = _fbot_graph_elements(data, dl, "org")
        if _org_els["nodes"]:
            org_section = ('<div class="fb-g-tools">'
                           '<button class="fb-g-btn" data-cy="org" data-act="fit">⤢ 맞춤</button>'
                           '<button class="fb-g-btn" data-cy="org" data-act="zin">＋</button>'
                           '<button class="fb-g-btn" data-cy="org" data-act="zout">－</button>'
                           '<span class="fb-g-hint">휠 줌 · 드래그 이동 · 노드/엣지 클릭 시 상세</span>'
                           '</div>'
                           '<div class="fb-g-wrap"><div id="fb-cy-org" class="fb-cy"></div>'
                           '<div class="fb-g-side" id="fb-side-org">'
                           '<div class="fb-g-empty">노드나 엣지를 클릭하면 상세가 여기 뜹니다.</div>'
                           '</div></div>')
        elif show_all:
            org_section = ('<div class="fm-warn">이 범위에 그릴 핀봇이 없습니다.</div>')
        else:
            org_section = ('<div class="fm-warn">지금 <b>활성인 핀봇이 없습니다</b> — 이 그룹의 '
                           '봇이 모두 퇴근했습니다. '
                           '<a class="fm-toggle" href="%s">퇴근·종료까지 전체 보기</a> 로 '
                           # prj3#Issue588 ⓑ: _href() 반환값은 이미 이스케이프됨
                           '조직도를 볼 수 있습니다.</div>' % _href(all_on=True))
        # ⓑ 배분 흐름 — 조직도는 채용 실선이 뼈대라 지시 흐름이 묻힌다. 별도 그래프로 세운다.
        # prj3#Issue562 — 「지시 선택」(job)·「지연·오류만」(flow=problem) 은 그림만 좁힌다.
        _flow_edges = _fbot_flow_filter(data["dispatch"], dl, flow_job, flow_problem)
        _flow_els = (_fbot_graph_elements({**data, "dispatch": _flow_edges}, dl, "flow")
                     if _flow_edges else {"nodes": [], "edges": []})
        _recent = sorted(data["dispatch"], key=lambda e: -int(e.get("ts") or 0))[:20]
        _e = lambda v: esc(str(v if v is not None else ""))   # 원장 값은 타입을 믿지 않는다(int issue 등)
        _base_q = "tab=%s%s%s%s" % (esc(tab), "&root=" + esc(root) if root else "",
                                     "&all=1" if show_all else "", "&hist=1" if show_hist else "")
        _opts = "".join(
            '<option value="%s"%s>%s · %s → %s</option>' % (
                _e(e.get("job_id") or ""), " selected" if e.get("job_id") == flow_job else "",
                _e(_FBOT_FLOW_SIGN.get(e["status"], "")),
                _e((nodes.get(e["src"], {}).get("title") or e["src"])[:14]),
                _e((e["issue"] or "")[:36]))
            for e in _recent)
        _flow_ctl = (
            '<div class="fm-legend">지시 선택: <select onchange="location.href=\'/fbot-map?%s\'+(this.value?\'&job=\'+this.value:\'\')%s">'
            '<option value="">전체</option>%s</select> · '
            '<a class="fm-toggle" href="/fbot-map?%s%s%s">%s</a></div>'
            % (_base_q, "+'&flow=problem'" if flow_problem else "", _opts,
               _base_q, "&job=" + _e(flow_job) if flow_job else "",
               "" if flow_problem else "&flow=problem",
               "전체 보기" if flow_problem else "지연·오류만"))
        if _flow_els["nodes"]:
            flow_section = (
                "<h2>배분 흐름</h2>" + _flow_ctl +
                '<div class="fm-legend">채용 관계를 걷어내고 <b>"누가 누구에게 시켰나"</b> 만 '
                "남긴 그래프입니다. <b>초록</b>은 진행 중(<code>open</code>), "
                "<b>굵은 빨강</b>은 교착(유실·순환), <b>주황 점선</b>은 정체, "
                "<b>회색</b>은 이미 끝난 배분입니다.</div>"
                '<div class="fb-g-tools">'
                '<button class="fb-g-btn" data-cy="flow" data-act="fit">⤢ 맞춤</button>'
                '<button class="fb-g-btn" data-cy="flow" data-act="zin">＋</button>'
                '<button class="fb-g-btn" data-cy="flow" data-act="zout">－</button>'
                '<span class="fb-g-hint">엣지에 커서를 올리면 배분 전문이 뜹니다</span></div>'
                '<div class="fb-g-wrap"><div id="fb-cy-flow" class="fb-cy"></div>'
                '<div class="fb-g-side" id="fb-side-flow">'
                '<div class="fb-g-empty">배분 엣지를 클릭하면 상세가 여기 뜹니다.</div>'
                '</div></div>')
        else:
            flow_section = ('<h2>배분 흐름</h2>' + _flow_ctl + '<div class="fm-legend">이 범위에는 배분 '
                            + ("기록이 없습니다 — 필터(지시 선택·지연·오류만)에 걸리는 배분이 없습니다.</div>"
                               if (flow_job or flow_problem) else
                               "기록이 없습니다 — 채용 관계만으로 이뤄진 그룹입니다.</div>"))
        css = (
            "body{font:15px/1.65 -apple-system,system-ui,sans-serif;color:#222;background:#fff}"
            ".fm-meta{color:#555;font-size:.88em;margin:.2rem 0 1rem;""background:hsl(238,40%,96%);border:1px solid hsl(238,35%,86%);""border-radius:10px;padding:.55rem .8rem;line-height:2}"
            ".fm-chips{display:flex;flex-wrap:wrap;gap:.4rem;margin:.6rem 0 1rem}"
            # prj3#Issue595 — 그래프 3세대(Cytoscape). 캔버스는 고정 높이를 가져야 한다:
            #   Cytoscape 는 컨테이너 크기를 읽어 그리므로 height:auto 면 0px 로 그린다.
            ".fb-g-tools{display:flex;align-items:center;gap:.4rem;margin:.6rem 0 .35rem}"
            ".fb-g-btn{font:inherit;font-size:.85em;padding:.2rem .6rem;cursor:pointer;"
            "border:1px solid #c5cae9;border-radius:7px;background:#f5f6fb;color:#3949ab}"
            ".fb-g-btn:hover{background:#e8eaf6}"
            ".fb-g-hint{color:#888;font-size:.82em;margin-left:.3rem}"
            # 1fr 은 minmax(auto,1fr) 라 Cytoscape 캔버스의 px 폭 밑으로 줄지 않는다 →
            #   우측 상세 패널이 뷰포트 밖으로 밀려난다. minmax(0,…) + min-width:0 으로 수축 허용
            ".fb-g-wrap{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:.6rem;"
            "align-items:stretch;max-width:100%}"
            ".fb-cy{min-width:0;height:560px;border:1px solid #e0e0e0;border-radius:10px;background:#fcfcfd}"
            ".fb-g-side{min-width:0;border:1px solid #e0e0e0;border-radius:10px;padding:.7rem .8rem;"
            "background:#fafafa;overflow:auto;font-size:.88em}"
            ".fb-g-side h3{margin:.1rem 0 .5rem;font-size:1em}"
            ".fb-g-side dl{margin:.3rem 0;display:grid;grid-template-columns:auto minmax(0,1fr);"
            "gap:.15rem .5rem}"
            ".fb-g-side dt{color:#888;font-size:.9em}.fb-g-side dd{margin:0;min-width:0;word-break:break-all}"
            ".fb-g-side code{white-space:normal;word-break:break-all}"
            ".fb-g-empty{color:#999}"
            ".fb-g-full{white-space:pre-wrap;line-height:1.5}"
            ".fb-g-link{display:inline-block;margin-top:.5rem;color:#1e88e5}"
            ".fb-g-tip{position:fixed;z-index:9999;display:none;max-width:420px;"
            "background:#263238;color:#eceff1;font-size:.82rem;line-height:1.45;"
            "padding:.4rem .6rem;border-radius:7px;pointer-events:none;"
            "box-shadow:0 3px 12px #0003}"
            "@media (max-width:900px){.fb-g-wrap{grid-template-columns:1fr}"
            ".fb-cy{height:420px}}"
            ".fm-chip{display:inline-block;padding:.18rem .6rem;border:1px solid #ccd;"
            "border-radius:12px;font-size:.85em;text-decoration:none;color:#334}"
            ".fm-chip.on{background:hsl(238,45%,88%);border-color:hsl(238,45%,62%);font-weight:600}"
            # Issue615 — 팀장 칩은 루트 칩과 축이 다르다(루트 = 서버·총괄, 팀장 = 프로젝트)
            ".fm-chip.lead{border-style:dashed}.fm-chip.lead.on{border-style:solid}"
            # prj3#Issue494: 탭 2분할 — 관계 구조(map)와 명부·원장(roster)
            ".fm-tabs{display:flex;gap:.25rem;margin:.7rem 0 .2rem;border-bottom:2px solid hsl(238,35%,86%)}"
            ".fm-tab{display:inline-block;padding:.28rem .95rem;text-decoration:none;color:#556;border:1px solid transparent;border-radius:9px 9px 0 0;font-size:.92em}"
            # prj3#Issue538 조직 구조 탭 — 부서 박스 + 자리 카드.
            #   공석은 **점선**으로 존재를 남긴다(Organimi 관행: 전용 색 + Vacant 라벨).
            ".fm-org{display:flex;flex-wrap:wrap;gap:.8rem;margin:.8rem 0}"
            ".fm-org-wrap{margin:.6rem 0}"
            ".fm-scope{border:1px solid hsl(238,30%,85%);border-radius:9px;margin:.4rem 0;padding:.15rem .5rem}"
            # prj3#Issue597 — 활성/대기 두 그룹. 색이 곧 신선도다: 활성은 초록 왼쪽 띠로 눈에 먼저 들어오고,
            #   대기는 채도를 뺀 회색으로 물러난다(순서만 갈라 놓으면 스크롤 중에 경계를 놓친다).
            ".fm-grp{margin:.5rem 0}"
            ".fm-grp>h3{font-size:.9em;margin:.2rem 0 .3rem;padding:.15rem .4rem;border-radius:6px;display:inline-block}"
            ".fm-grp.act>h3{color:#1b6b3a;background:hsl(140,45%,93%)}"
            ".fm-grp.idle>h3{color:#666;background:hsl(0,0%,94%)}"
            # prj3#Issue689 — 휴면 팀 접힘·칩
            ".fm-grp.dormant>summary{cursor:pointer;font-size:.9em;color:#888;padding:.2rem .5rem;"
            "background:hsl(0,0%,96%);border-radius:6px;display:inline-block}"
            ".fm-grp.dormant .fm-meta small{opacity:.7}"
            ".fm-chip.dormant{color:#999;border-style:dashed;cursor:default}"
            ".fm-grp>h3 span{opacity:.6;font-weight:400}"
            ".fm-scope.act{border-left:4px solid hsl(140,50%,45%);background:hsl(140,40%,98%)}"
            ".fm-scope.idle{border-left:4px solid hsl(0,0%,80%);opacity:.72}"
            ".fm-scope.idle:hover{opacity:1}"
            ".fm-scope.act>summary b{color:#1b6b3a}"
            ".fm-scope>summary{cursor:pointer;padding:.3rem .1rem;font-weight:600;font-size:.92em}"
            ".fm-scope>summary span{font-weight:400;color:#778;font-size:.85em}"
            ".fm-dept{border:2px solid hsl(238,35%,80%);border-radius:10px;padding:.5rem .7rem;min-width:16rem}"
            ".fm-dept>h3{margin:.1rem 0 .5rem;font-size:.95em}"
            ".fm-dept>h3 span{font-weight:400;color:#778;font-size:.85em}"
            ".fm-dept.unseated{border-color:hsl(0,45%,72%)}"
            ".fm-seats{display:flex;flex-wrap:wrap;gap:.45rem}"
            ".fm-seat{border:1px solid hsl(238,30%,78%);border-radius:8px;padding:.35rem .5rem;min-width:7.5rem;font-size:.85em;background:hsl(238,40%,98%)}"
            # prj3#Issue598 — 자리 카드가 <a>(보드 딥링크)가 됐다. 링크 기본 스타일(파란색·밑줄)이
            #   새지 않게 상속으로 고정하고, 눌리는 것임을 hover 로 알린다.
            "a.fm-seat{display:block;color:inherit;text-decoration:none;cursor:pointer;transition:box-shadow .12s,border-color .12s}"
            "a.fm-seat:hover{border-color:hsl(238,55%,60%);box-shadow:0 1px 6px hsla(238,50%,50%,.22)}"
            "a.fm-seat:active{transform:translateY(1px)}"
            ".fm-seat.vacant{border-style:dashed;color:#889;background:transparent}"
            ".fm-seat.orphan{border-color:hsl(0,50%,70%)}"
            ".fm-seat-role{font-size:.8em;color:#667}"
            ".fm-seat-who{font-weight:600;word-break:break-all}"
            ".fm-seat-st{font-size:.8em;color:#778}"
            ".fm-seat-src{font-size:.72em;color:#99a}"
            ".fm-tab.on{background:hsl(238,45%,88%);border-color:hsl(238,35%,80%);border-bottom-color:transparent;font-weight:600;color:#223}"
            ".fm-warn{background:#fff7e6;border:1px solid #f0c36d;border-radius:8px;"
            "padding:.6rem .9rem;margin:.5rem 0;font-size:.9em}"
            # 교착은 경고(주황)보다 한 등급 위다 — 색으로 등급을 갈라 눈이 먼저 가게 한다.
            ".fm-dead{background:#fdecea;border:1px solid #e0796f;border-left:4px solid #c62828;"
            "border-radius:8px;padding:.6rem .9rem;margin:.5rem 0;font-size:.9em}"
            # prj3#Issue502: ⏳ 미종결 원장은 경보(빨강)가 아니라 회수 안내 톤 — fm-warn
            #   계열 재사용 + 주황 좌측 보더로 등급을 시각 분리.
            ".fm-open{border-left:4px solid #ef6c00}"
            ".fm-close-btn{margin-left:.5rem;font-size:.85em;padding:.1rem .55rem;"
            "border:1px solid #ef6c00;background:#fff;color:#b45309;border-radius:6px;"
            "cursor:pointer}"
            ".fm-close-btn:hover{background:#fff3e6}"
            ".fm-close-btn:disabled{opacity:.5;cursor:default}"
            ".fm-dl{margin:.45rem 0 0;padding-left:1.15rem}"
            ".fm-dl li{margin:.3rem 0}"
            ".fm-led>summary{cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}"
            ".fm-led[open]>summary{white-space:normal}"
            ".fm-led-body{margin:.35rem 0 .2rem 1rem}"
            ".fm-led-text{font-size:.92em;margin-bottom:.3rem}"
            ".fm-toggle{display:inline-block;text-decoration:none;color:#3949ab;""font-weight:600;background:#fff;border:1px solid hsl(238,45%,70%);""border-radius:8px;padding:.14rem .6rem;margin:0 .1rem;line-height:1.5}"".fm-toggle:hover{background:hsl(238,45%,92%)}"
            ".fm-seg{display:inline-flex;border:1px solid hsl(238,45%,70%);border-radius:8px;"
            "overflow:hidden;vertical-align:middle;line-height:1.5}"
            ".fm-seg>*{padding:.1rem .6rem;text-decoration:none}"
            ".fm-seg>a{color:#3949ab;background:#fff}.fm-seg>a:hover{background:hsl(238,45%,92%)}"
            ".fm-seg-on{background:hsl(238,45%,62%);color:#fff;font-weight:600}"
            ".fm-legend{font-size:.85em;color:#555;margin:.6rem 0 1.2rem}"
            ".fm-legend b{color:#222}"
            # prj3#Issue595: mermaid 우회 CSS 3종(useMaxWidth 축소 되돌리기·SVG 폭 강제·
            #   라벨 <img> 의 인라인 flex 를 !important 로 이기기 — Issue473)을 **삭제**했다.
            #   전부 "선언 문법이 만든 결과를 CSS 로 되돌리는" 코드였고, 렌더러를 바꾸니
            #   되돌릴 것 자체가 없다. 크기·아이콘 배치는 이제 Cytoscape stylesheet 소관.
            "table{border-collapse:collapse;width:100%;font-size:.88em;margin-bottom:1.6rem}"
            "th,td{border:1px solid #e2e2e8;padding:.35rem .55rem;text-align:left;vertical-align:top}"
            "th{background:#f4f4f8}"
            # prj1#Issue621 — 명부 열 폭: 짧은 열 줄바꿈 금지 · 긴 열 폭 상한 + 3줄 말줄임(전문은 title).
            #   표가 화면보다 넓어지면 페이지가 아니라 표 래퍼만 가로로 스크롤한다
            ".fm-nw{white-space:nowrap}"
            ".fm-clip{max-width:24em;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;"
            "overflow:hidden;word-break:keep-all;overflow-wrap:anywhere}"
            ".fm-clip.fm-s{max-width:11em}"
            ".fm-scroll{overflow-x:auto;max-width:100%}"
            ".fm-icon{width:22px;height:22px;border-radius:50%;display:block}"
            ".fm-dot{width:18px;height:18px;border-radius:50%;display:inline-block}"
            ".fm-dot-orphan{background:#f5f5f5;border:1.5px dashed #c62828;color:#c62828;"
            "text-align:center;line-height:15px;font-size:.75em;font-weight:700}"
            ".fm-orphan{background:#fff5f5}"
            ".fm-cancel{opacity:.5}"
            ".fm-badge{font-size:.72em;background:hsl(238,45%,88%);border-radius:3px;padding:0 .3rem}"
            ".fm-mute{color:#999}"
            ".fm-sid{font-size:.82em;word-break:break-all}"
            "code{background:#f2f2f5;padding:.1em .35em;border-radius:4px;font-size:.92em}"
            "@media(prefers-color-scheme:dark){body{background:#16161a;color:#ddd}"
            "th{background:#24242c}th,td{border-color:#33333c}.fm-chip{color:#ccd;border-color:#44445a}"
            ".fm-tabs{border-bottom-color:#44445a}.fm-tab{color:#aab}"
            ".fm-dept{border-color:#44445a}.fm-seat{border-color:#44445a;background:#23233a}"
            ".fm-scope{border-color:#3a3a4a}"
            ".fm-grp.act>h3{color:#7fd6a0;background:hsl(140,25%,18%)}"
            ".fb-grp.act>h4{color:#7fd6a0;background:hsl(140,25%,18%)}"      # prj3#Issue604 보드 트리 그룹 다크
            ".fb-grp.idle>h4{color:#9a9aa8;background:hsl(0,0%,18%)}"
            ".fb-scope.act>summary{border-left-color:hsl(140,45%,50%)}"      # prj3#Issue597 다크 대응
            ".fm-grp.idle>h3{color:#9a9aa8;background:hsl(0,0%,18%)}"
            ".fm-scope.act{border-left-color:hsl(140,45%,50%);background:hsl(140,20%,14%)}"
            ".fm-scope.idle{border-left-color:#4a4a58}"
            ".fm-scope.act>summary b{color:#7fd6a0}"
            ".fm-seat.vacant{background:transparent;color:#889}"
            ".fm-tab.on{background:#2c2c3a;border-color:#44445a;color:#dde}"
            ".fm-orphan{background:#2b1a1a}.fm-warn{background:#2b2410;border-color:#7a5c1e}"
            ".fm-dead{background:#33191a;border-color:#8c3b34;border-left-color:#e05a4d}"
            ".fm-open{border-left-color:#ef6c00}"
            ".fm-close-btn{background:#2a2a33;color:#f0a860;border-color:#a65e14}"
            ".fm-toggle{color:#9fa8da}"
            ".fm-seg>a{background:#2a2a33;color:#9fa8da}"
            ".fb-cy{background:#1b1b21;border-color:#33333f}"
            ".fb-g-side{background:#1e1e26;border-color:#33333f}"
            ".fb-g-side dt{color:#999}.fb-g-empty{color:#777}"
            ".fb-g-btn{background:#2a2a33;color:#9fa8da;border-color:#3f4a8a}"
            ".fb-g-btn:hover{background:#33333f}.fb-g-hint{color:#888}"
            "code{background:#2a2a33}.fm-legend{color:#aaa}.fm-legend b{color:#eee}}"
        )
        total = len(data["nodes"])
        active = sum(1 for n in data["nodes"] if n["state"] in FBOT_ACTIVE_STATES)
        # prj3#Issue494 ⓒ: 교착 배너(warn)와 루트 칩은 **탭 밖 공통**이다 — 탭 안에 넣으면
        #   다른 탭을 보는 동안 경고가 안 보인다. 탭은 본문(그래프 vs 표)만 가른다.
        tabs_nav = (
            '<div class="fm-tabs">'
            '<a class="fm-tab%s" href="%s" title="관계 그래프(Cytoscape) — 팬·줌·클릭 · 상시 관제는 보드 탭">그래프</a>'
            '<a class="fm-tab%s" href="%s" title="prj3#Issue569 — 3-pane 보드(조직 트리·상세·작업 체인)">보드</a>'
            '<a class="fm-tab%s" href="%s">조직 구조</a>'
            '<a class="fm-tab%s" href="%s">명부 · 배분 원장</a></div>'
            % (" on" if tab == "map" else "", _href(tab_to="map"),
               " on" if tab == "board" else "", _href(tab_to="board"),
               " on" if tab == "org" else "", _href(tab_to="org"),
               " on" if tab == "roster" else "", _href(tab_to="roster")))
        meta_html = (
            '<div class="fm-meta">'
            # prj3#Issue588 ⓑ: _href() 는 이미 `&amp;` 로 조립해 돌려준다 — 여기서
            #   esc() 를 또 걸면 `&amp;amp;` 이중 이스케이프가 되어 브라우저 디코드 후
            #   쿼리 키가 `amp;all` 이 된다(토글 무반응 실측). 라벨만 이스케이프한다.
            + "표시 " + _seg_show + " · 완료·취소 기록 " + _seg_hist
            + (" · 이 화면에서 숨긴 봇 %d·배분 %d" % (_hidden, _hidden_d)
               if (_hidden or _hidden_d) else "")
            + "<br>"
            + "그룹 %d · 봇 %d(활성 %d) · 채용 엣지 %d · 배분 엣지 %d"
              % (len(data["roots"]), total, active,
                 len(data["hires"]), len(data["dispatch"]))
            + "<br>" + esc(_fbot_state_summary(full["nodes"], full["dispatch"]))   # prj3#Issue561
            + " · <code>registry.db</code> 직독(요청 시각 기준 실시간)</div>")
        legend_html = (
            '<div class="fm-legend">'
            "<b>엣지 2원천</b> — <b>실선</b>은 채용(<code>bot.parent_bot_id</code>), "
            "<b>화살표</b>는 배분(<code>job.kind=fbot_dispatch</code>)입니다. "
            "배분 원장만으로 그리면 <code>fpm-do</code> 직접 위임이 원장을 거치지 않아 "
            "(prj3#Issue438 ④) 총괄핀봇 밑이 비어 보입니다 — 두 원천을 합성해야 조직이 보입니다. "
            "취소된 배분은 흐리게, 명부에 없는 대상은 점선으로 남깁니다. "
            "status <code>logged</code> 는 <code>fpm-do</code> 직접 위임의 <b>사후 기록</b>"
            "입니다 — 집행이 이미 끝난 건이라 팀장핀봇의 동시 배분 슬롯(<code>open</code>)을 "
            "점유하지 않습니다(Issue445). "
            "<code>⚙ 세션 N</code> 은 엣지가 아니라 그 봇의 활동 횟수입니다.</div>")
        # mermaid 런타임(`_normalize_mermaid_runtime`)의 useMaxWidth 가 SVG 를 컨테이너
        #   폭으로 **축소**한다. 조직도는 팬아웃이 넓어(실측 viewBox 2222px) 축소율이
        #   0.52 까지 떨어져 노드 글자가 8px 로 뭉개졌다. CSS 만으로는 못 이긴다 —
        #   svg 의 width="100%" 속성 때문에 max-width:none·width:auto 를 줘도 여전히
        #   컨테이너를 채운다(실측). 렌더 후 viewBox 의 원래 픽셀 폭을 되돌리고, 넘치는
        #   만큼은 <pre> 가 가로 스크롤한다. 공용 런타임은 건드리지 않는다(다른 맵 영향 0).
        #   ⚠️ 런타임이 렌더 완료를 알려주지 않으므로 폴링한다 — projects-map 의
        #   오버레이 스크립트와 같은 방식이다.
        #   ⚠️ prj3#Issue488 로 다이어그램이 **둘**(조직도·배분 흐름)이 됐다. 첫 것만
        #   보정하면 나머지가 축소된 채 남으므로 전부 훑고, 전부 끝났을 때만 폴링을 멈춘다.
        # prj3#Issue595: mermaid viewBox 되돌리기 스크립트가 하던 일(정적 SVG 를 원래 폭으로
        #   되살려 <pre> 가로 스크롤로 넘기기)은 **팬·줌이 대신한다**(G2). pinned CDN 1개.
        cy_js = (
            '<script src="https://cdn.jsdelivr.net/npm/cytoscape@3.30.2/dist/cytoscape.min.js"></script>'
            "<script>(function(){"
            "var DATA={org:" + json.dumps(_org_els, ensure_ascii=False)
            + ",flow:" + json.dumps(_flow_els, ensure_ascii=False) + "};"
            "var CY={};"
            # 다크 모드는 mermaid 테마가 아니라 우리 stylesheet 가 판정한다(G3).
            "function dark(){try{return matchMedia('(prefers-color-scheme:dark)').matches;}"
            "catch(e){return false;}}"
            "function style(){var d=dark();return ["
            "{selector:'node',style:{"
            "'shape':'round-rectangle','width':'label','height':'label',"
            "'padding':'9px','text-wrap':'wrap','text-max-width':'170px',"
            "'text-valign':'center','text-halign':'center','font-size':'13px',"
            "'line-height':1.35,'border-width':1,"
            "'border-color':d?'#ffffff26':'#33333340',"
            "'background-color':d?'#3a3a44':'#eceff1',"
            "'color':d?'#eee':'#222',"
            "'label':'data(label)'}},"
            # 개체색은 원장 값이다 — 있으면 그대로 쓰고 대비색은 서버가 계산해 보냈다.
            # [?키] = 값이 참일 때만. [키] 는 빈 문자열에도 매칭돼 data(icon)='' 가 Cytoscape
            #   파싱 예외(null.value)를 던지고 그래프 생성 자체가 멈췄다(Issue615 후속 실측)
            "{selector:'node[?color]',style:{'background-color':'data(color)',"
            "'color':'data(textColor)'}},"
            # Issue615 — 아이콘이 제목 첫 글자를 덮었다(실측). 아이콘 칸만큼 왼쪽을 비운다
            "{selector:'node[?icon]',style:{'background-image':'data(icon)',"
            "'padding':'14px','text-margin-x':'10px',"
            "'background-fit':'none','background-width':'16px','background-height':'16px',"
            "'background-position-x':'6px','background-position-y':'50%',"
            "'background-clip':'node','background-image-opacity':1}},"
            # 명부에 없는 봇 — 원장에만 있다는 사실을 테두리로 말한다(mermaid 시절과 동일 의미)
            "{selector:'node[orphan=\"1\"]',style:{'background-color':d?'#2b2b2b':'#f5f5f5',"
            "'color':d?'#bbb':'#666','border-color':'#c62828','border-width':1.5,"
            "'border-style':'dashed'}},"
            "{selector:'node[isGroup]',style:{'background-opacity':d?0.12:0.5,"
            "'background-color':d?'#8ab4f8':'#e8eaf6','border-color':d?'#8ab4f866':'#c5cae9',"
            "'text-valign':'top','text-halign':'center','font-size':'12px','font-weight':'bold',"
            "'padding':'16px','color':d?'#cfd8ff':'#3949ab',"
            "'label':function(e){return e.data('label')||'';}}},"
            "{selector:':selected',style:{'border-width':3,'border-color':'#1e88e5',"
            "'border-style':'solid'}},"
            "{selector:'edge',style:{'curve-style':'bezier','width':1.6,"
            "'target-arrow-shape':'triangle','arrow-scale':0.9,"
            "'font-size':'10px','text-margin-y':-4,"
            "'color':d?'#bbb':'#555','text-background-color':d?'#1e1e24':'#fff',"
            "'text-background-opacity':0.85,'text-background-padding':'2px',"
            "'label':'data(label)','line-color':'#9e9e9e','target-arrow-color':'#9e9e9e'}},"
            # ① 채용 실선(화살표 없음) / 배분 화살표 / 취소 점선 — Issue402 ⓓ 계약 유지
            "{selector:'edge[kind=\"hire\"]',style:{'target-arrow-shape':'none',"
            "'line-color':'#8a8a8a','width':1.6,'label':''}},"
            "{selector:'edge[kind=\"dispatch\"]',style:{'line-color':'#2e7d32',"
            # 조직도에서 배분 라벨은 **숨긴다**(prj3#Issue595) — 채용 뼈대가 주인공이고,
            #   라벨을 얹으면 엣지가 몰리는 노드 주변이 다시 글자로 덮인다(G1 재발).
            #   요지는 hover 툴팁과 클릭 상세가 받는다. 흐름 탭에서는 라벨을 보인다.
            "'target-arrow-color':'#2e7d32','width':2,'label':''}},"
            "{selector:'edge[kind=\"cancelled\"]',style:{'line-color':'#bdbdbd',"
            # dispatch 와 같은 이유로 라벨을 숨긴다 — 조직도는 취소분도 "선"으로만 말한다
            "'target-arrow-color':'#bdbdbd','width':1.4,'line-style':'dashed',"
            "'opacity':0.45,'label':''}},"
            "{selector:'edge[kind=\"open\"]',style:{'line-color':'#2e7d32',"
            "'target-arrow-color':'#2e7d32','width':2}},"
            "{selector:'edge[kind=\"dead\"]',style:{'line-color':'#c62828',"
            "'target-arrow-color':'#c62828','width':3}},"
            "{selector:'edge[kind=\"slow\"]',style:{'line-color':'#ef6c00',"
            "'target-arrow-color':'#ef6c00','width':2.4,'line-style':'dashed'}},"
            "{selector:'edge[kind=\"unknown\"]',style:{'line-color':'#8d6e63',"
            "'target-arrow-color':'#8d6e63','width':1.8,'line-style':'dotted','opacity':0.7}},"
            "{selector:'edge[kind=\"closed\"]',style:{'line-color':'#bdbdbd',"
            "'target-arrow-color':'#bdbdbd','width':1.4,'opacity':0.45}},"
            # Issue545 M3-4 — 흐름 엣지 굵기 = 하위 파생 수(w = 1 + 하위). 종류별 굵기 위에 덮는다
            "{selector:'edge[w>1]',style:{'width':'mapData(w,1,12,2.2,7)'}}];}"
            "function esc(t){var d=document.createElement('div');d.textContent=t==null?'':t;"
            "return d.innerHTML;}"
            # G4 — 클릭하면 옆 패널이 답한다. mermaid 시절엔 훅 자체가 없었다.
            "function detail(which,ele){var box=document.getElementById('fb-side-'+which);"
            "if(!box)return;var d=ele.data(),h='';"
            "if(ele.isNode()){if(d.isGroup){h='<h3>'+esc(d.label)+'</h3>"
            "<div class=fb-g-empty>\\uadf8\\ub8f9\\uc785\\ub2c8\\ub2e4.</div>';}"
            "else{h='<h3>'+esc(d.title||d.label)+'</h3><dl>'"
            "+'<dt>bot_id</dt><dd><code>'+esc(d.bot)+'</code></dd>'"
            "+(d.sub?'<dt>\\uc0c1\\ud0dc</dt><dd>'+esc(d.sub)+'</dd>':'')"
            "+(d.sessions?'<dt>\\uc138\\uc158</dt><dd>'+d.sessions+'\\ud68c</dd>':'')"
            "+'</dl>'"
            # prj1#Issue535: 개체 지목은 해시(#bot=)다 — `root=` 는 루트 봇 전용이라 개체 id 를
            #   실으면 unknown_root 경고가 뜨고 탭·토글(_href)이 그 root 를 끌고 다닌다.
            #   홈 botNameLink 와 같은 계약.
            "+'<a class=fb-g-link href=\"/fbot-map?tab=board#bot='+encodeURIComponent(d.bot)"
            "+'\">\\ubcf4\\ub4dc\\uc5d0\\uc11c \\uc774 \\ubd07 \\ubcf4\\uae30 \\u2192</a>';}}"
            "else{h='<h3>\\ubc30\\ubd84</h3><div class=fb-g-full>'+esc(d.full||d.label||'')+'</div>'"
            "+(d.job?'<dl><dt>job_id</dt><dd><code>'+esc(d.job)+'</code></dd></dl>'"
            "+'<a class=fb-g-link href=\"/fbot-map?tab=map&job='+encodeURIComponent(d.job)"
            "+'\">\\uc774 \\uc9c0\\uc2dc\\ub9cc \\ubcf4\\uae30 \\u2192</a>':'');}"
            "box.innerHTML=h;}"
            # G1 — 잘린 라벨의 전문은 툴팁이 받는다.
            "var tip=null;function showTip(t,ev){if(!t)return;"
            "if(!tip){tip=document.createElement('div');tip.className='fb-g-tip';"
            "document.body.appendChild(tip);}tip.textContent=t;tip.style.display='block';"
            "var p=(ev&&ev.originalEvent)||{};"
            "tip.style.left=((p.clientX||0)+14)+'px';tip.style.top=((p.clientY||0)+14)+'px';}"
            "function hideTip(){if(tip)tip.style.display='none';}"
            # Issue615 — 좌→우 tidy-tree. breadthfirst 는 상→하 고정이고 transform 으로 돌리면 형제
            #   간격이 max(폭,높이) 정사각 칸이라 세로가 6배로 벌어진다. 플러그인 CDN 을 더 싣지 않고
            #   순수 함수로 둔다(테스트가 node 로 직접 돌린다). 부모 = 채용선 우선, 없으면 배분선.
            #   깊이 = x(열 폭은 그 깊이의 최대 노드 폭), 잎 = y 로 차례로 쌓고 부모는 자식 구간 가운데.
            "function lrPos(N,E){var par={},kids={},W={},H=0,dep={},Y={},seen={},row=0,mw=[],X=[0],out={};"
            "N.forEach(function(n){W[n.id]=n.w;H=Math.max(H,n.h);});"
            "[1,0].forEach(function(h){E.forEach(function(e){if(!!e.hire!==!!h||e.s===e.t)return;"
            "if(W[e.s]===undefined||W[e.t]===undefined||par[e.t]!==undefined)return;par[e.t]=e.s;});});"
            "N.forEach(function(n){var p=par[n.id];if(p!==undefined)(kids[p]=kids[p]||[]).push(n.id);});"
            "var RH=H+12;"
            "function dfs(id,d){seen[id]=1;dep[id]=d;mw[d]=Math.max(mw[d]||0,W[id]);var ys=[];"
            "(kids[id]||[]).forEach(function(k){if(!seen[k])ys.push(dfs(k,d+1));});"
            "var y=ys.length?(ys[0]+ys[ys.length-1])/2:(row++)*RH;Y[id]=y;return y;}"
            "N.forEach(function(n){if(par[n.id]===undefined&&!seen[n.id]){dfs(n.id,0);row+=0.5;}});"
            "N.forEach(function(n){if(!seen[n.id]){dfs(n.id,0);row+=0.5;}});"
            "for(var i=1;i<mw.length;i++)X[i]=X[i-1]+mw[i-1]/2+80+mw[i]/2;"
            "N.forEach(function(n){out[n.id]={x:X[dep[n.id]],y:Y[n.id]};});return out;}"
            "function lrApply(cy){var ns=cy.nodes().filter(function(n){return !n.data('isGroup');});"
            "var N=ns.map(function(n){return {id:n.id(),w:n.outerWidth(),h:n.outerHeight()};});"
            "var E=cy.edges().map(function(e){return {s:e.source().id(),t:e.target().id(),"
            "hire:e.data('kind')==='hire'};});var p=lrPos(N,E);"
            "cy.batch(function(){ns.forEach(function(n){n.position(p[n.id()]);});});}"
            "function boot(which,els,lay){var el=document.getElementById('fb-cy-'+which);"
            "if(!el||!window.cytoscape||!els||!els.nodes.length)return;"
            "var cy=cytoscape({container:el,elements:els,style:style(),"
            "layout:{name:'preset'},wheelSensitivity:0.2,minZoom:0.15,maxZoom:3});"
            "CY[which]=cy;window.__fbCy=CY;"
            "cy.on('tap','node,edge',function(e){detail(which,e.target);});"
            "cy.on('mouseover','edge',function(e){showTip(e.target.data('full'),e);});"
            "cy.on('mousemove','edge',function(e){showTip(e.target.data('full'),e);});"
            "cy.on('mouseout','edge',hideTip);cy.on('pan zoom',hideTip);"
            # 말줄임된 노드 제목의 전문은 툴팁이 받는다(Issue615)
            "cy.on('mouseover','node',function(e){var d=e.target.data();"
            "if(d.title&&d.title!==d.label)showTip(d.title,e);});"
            "cy.on('mouseout','node',hideTip);"
            # 좌→우 트리는 세로로 길다 — 컨테이너 높이를 그림에 맞춰 늘리고(상한 1400px),
            #   노드가 적으면 과확대되지 않게 1.4 배에서 멈춘다(실측: 4노드가 3배로 부풀었다)
            "cy.ready(function(){lrApply(cy);var bb=cy.elements().boundingBox();"
            "var h=Math.min(1400,Math.max(420,Math.round(bb.h*Math.min(1,(el.clientWidth-60)/Math.max(bb.w,1))+60)));"
            "el.style.height=h+'px';cy.resize();fitCap(cy);});}"
            "function fitCap(cy){cy.fit(undefined,30);if(cy.zoom()>1.4){cy.zoom(1.4);cy.center();}}"
            # 조직도·흐름 모두 좌→우 lrPos(Issue615) — 좌표는 boot 의 ready 가 놓는다.
            "boot('org',DATA.org);"
            "boot('flow',DATA.flow);"
            "document.addEventListener('click',function(ev){"
            "var b=ev.target.closest&&ev.target.closest('.fb-g-btn');if(!b)return;"
            "var cy=CY[b.dataset.cy];if(!cy)return;var a=b.dataset.act;"
            "if(a==='fit')fitCap(cy);"
            "else if(a==='zin')cy.zoom({level:cy.zoom()*1.3,renderedPosition:{x:cy.width()/2,y:cy.height()/2}});"
            "else if(a==='zout')cy.zoom({level:cy.zoom()/1.3,renderedPosition:{x:cy.width()/2,y:cy.height()/2}});});"
            "})();</script>")
        # Issue545 M3-5 — 새 배분·완료가 생기면 새로고침 없이 반영. 보드와 같은 `/events` fbot 채널이지만
        #   **배분 생애 이벤트에만** 반응한다(하트비트·상태 이벤트마다 다시 그리면 화면이 떤다) · 4초 모아 1회
        map_sse = ("<script>window.__fbCwd=" + json.dumps(FBOT_SSE_CHANNEL) + ";window.__fbToken="
                   + json.dumps(_fbot_sse_token()) + ";(function(){var FB_MAP_EV=/^(dispatch|assigned|done|cancel|reap)/,t=null;"
                   "function open(){try{var es=new EventSource('/events?cwd='+encodeURIComponent(window.__fbCwd)+'&token='+encodeURIComponent(window.__fbToken));"
                   "window.__fbMapES=es;es.addEventListener('fbot',function(ev){var d={};try{d=JSON.parse(ev.data||'{}');}catch(e){}"
                   "if(!FB_MAP_EV.test(d.type||''))return;clearTimeout(t);t=setTimeout(function(){location.reload();},4000);});"
                   "es.onerror=function(){if(es.readyState===2)setTimeout(open,5000);};}catch(e){setTimeout(open,5000);}}open();})();</script>")
        map_html = meta_html + legend_html + org_section + flow_section + cy_js + map_sse
        # roster 탭 — 명부·배분 원장. 표 2종은 그래프 필터와 무관한 **항상 전수**다
        #   (prj1#Issue451·454 — 휴직·해고 봇과 완료·취소 배분의 보존처).
        roster_html = (
            '<div class="fm-legend">명부·배분 원장은 그래프 필터(활성·기록)와 무관한 '
            "<b>항상 전수</b>입니다 — 휴직·해고 봇과 완료·취소 배분의 보존처가 이 표입니다. "
            "명부의 <b>지시자</b>는 직속 부모(<code>bot.parent_bot_id</code>)이고, "
            "<b>세션</b>·<b>pane</b> 은 그 봇이 결속된 Claude 세션입니다 — "
            "<b>—</b> 는 미등록이 아니라 <b>pane/세션 기반 판정 불가</b>(Agent 형태 봇은 "
            "pane 이 원래 없습니다)를 뜻합니다. "
            "status <code>logged</code> 는 <code>fpm-do</code> 직접 위임의 사후 기록입니다.</div>"
            "<h2>명부</h2><div class=\"fm-scroll\"><table><thead><tr><th></th><th>호칭</th><th>bot_id</th>"
            "<th>role</th><th>상태</th><th>career</th><th>prj</th><th>소속</th>"
            "<th>지시자</th><th>세션</th><th>pane</th>"
            "<th>현재 작업</th></tr></thead><tbody>" + "".join(tbody) + "</tbody></table></div>"
            "<h2>배분 원장</h2><table><thead><tr><th>생성</th><th>배분자</th>"
            "<th>대상</th><th>이슈</th><th>status</th></tr></thead><tbody>"
            + "".join(dbody) + "</tbody></table>")
        # ── prj3#Issue538: 조직 구조 탭 ──────────────────────────────────
        #   자리(선언)를 전량 그리고 개체(대장)를 오버레이한다. 공석은 사라지지 않는다 —
        #   "무엇이 없는가" 가 보여야 조직도가 결원 신호로 기능한다.
        _org = data.get("org") or {}
        if not _org.get("available"):
            org_html = ('<div class="fm-meta">조직 선언이 없습니다 — '
                        + html.escape(str(_org.get("reason") or "")) + "</div>")
        else:
            # 조직(스코프)별로 먼저 가른 뒤 부서로 묶는다. 전체 뷰에서 20개 조직 97자리를
            #   평면으로 늘어놓으면 "어느 프로젝트의 개발부서인가" 를 읽을 수 없다.
            _by_scope = {}
            for st in _org.get("seats") or []:
                _k = (st.get("scope_prj"), st.get("scope_title") or _org.get("title") or "본사")
                _by_scope.setdefault(_k, []).append(st)
            # prj3#Issue597 — **활성/비활성 두 그룹**으로 가른다(사용자 지시 2026-09-09).
            #   프로젝트 20개를 한 줄기로 늘어놓으면 "지금 누가 일하는 프로젝트인가" 가 안 보인다.
            #   판정은 `FBOT_ACTIVE_STATES` 재사용 — 보드·명부와 같은 활성 정의를 쓴다(정의가 갈리면
            #   같은 조직을 화면마다 다르게 말한다). **그룹 안 정렬은 종전 그대로**(_org_scope_key).
            def _scope_active(seats):
                return any((st.get("state") or "") in FBOT_ACTIVE_STATES for st in seats)

            # prj3#Issue598 — 자리 → 보드 딥링크. `root` 는 유지하고 `sel` 은 해시로 싣는다
            #   (보드가 해시를 상태로 읽는다 — Issue569). 보드 쪽에서 상위 자동 펼침·
            #   숨은 자리 자동 노출까지 처리하므로 여기서는 주소만 정확히 만들면 된다.
            def _seat_board_href(addr):
                return _href(tab_to="board") + "#sel=" + _u.quote(addr, safe="")

            _ordered = sorted(_by_scope.items(), key=lambda kv: _org_scope_key(kv[0][0]))
            if len(_by_scope) == 1:
                _boxes_html = _org_dept_boxes(next(iter(_by_scope.values())), _seat_board_href)
            else:
                _grp = {True: [], False: []}
                # prj3#Issue689 — 보드와 같은 판정(fbot-org.py team_formed)으로 **구성 중 팀만** 그린다
                _si = _org.get("scope_info") or {}
                _dormant = []
                for (_sp, _stitle), _sseats in _ordered:
                    _fi = _si.get(_sp) or {}
                    if _sp is not None and _fi.get("formed", True) is False:
                        _dormant.append((_sp, _stitle, _fi.get("reason") or ""))
                        continue
                    _act = _scope_active(_sseats)
                    _n_act = sum(1 for st in _sseats
                                 if (st.get("state") or "") in FBOT_ACTIVE_STATES)
                    # 활성 그룹은 **펼친다** — 위로 올려도 접혀 있으면 올린 의미가 반감된다.
                    #   비활성은 접어 둔다(종전 "본사만 펼침" 은 본사가 활성이면 그대로 충족).
                    _grp[_act].append(
                        '<details class="fm-scope %s"%s><summary>%s <span>%d석%s</span></summary>%s</details>'
                        % ("act" if _act else "idle",
                           " open" if _act else "",
                           html.escape(("본사" if _sp is None else f"prj{_sp} · {_stitle}")),
                           len(_sseats),
                           (' · <b>활성 %d</b>' % _n_act) if _act else "",
                           _org_dept_boxes(_sseats, _seat_board_href)))
                _boxes_html = ""
                if _grp[True]:
                    _boxes_html += ('<div class="fm-grp act"><h3>● 활성 — 지금 일하는 프로젝트 '
                                    '<span>%d</span></h3>%s</div>'
                                    % (len(_grp[True]), "".join(_grp[True])))
                if _grp[False]:
                    _boxes_html += ('<div class="fm-grp idle"><h3>○ 구성 중 — 활성 세션 없음 '
                                    '<span>%d</span></h3>%s</div>'
                                    % (len(_grp[False]), "".join(_grp[False])))
                if _dormant:
                    _boxes_html += ('<details class="fm-grp dormant"><summary>◌ 휴면 — 최근 3일 활동 없음·해산 '
                                    '<span>%d</span></summary><div class="fm-meta">%s<br>'
                                    '이 prj 로 배분이 오면 다시 구성된다 · 해산·복원은 보드 탭</div></details>'
                                    % (len(_dormant), " · ".join(
                                        "prj%s %s <small>(%s)</small>" % (html.escape(str(_sp)), html.escape(_t or ""),
                                                                          html.escape(_r))
                                        for _sp, _t, _r in _dormant)))
            _by_dept = {}
            for st in []:
                _cards = []
                for st in sorted(_seats, key=lambda x: x.get("id") or ""):
                    _vac = st.get("vacant")
                    _src = st.get("source") or ""
                    _cards.append(
                        '<div class="fm-seat%s">'
                        '<div class="fm-seat-role">%s</div>'
                        '<div class="fm-seat-who">%s</div>'
                        '<div class="fm-seat-st">%s</div>'
                        '<div class="fm-seat-src">%s</div></div>'
                        % (" vacant" if _vac else "",
                           html.escape(st.get("role") or "-"),
                           html.escape("Vacant" if _vac else (st.get("occupant") or "-")),
                           html.escape(st.get("state_label") or ""),
                           html.escape(_src)))
                _boxes.append("")
            _unseated = _org.get("unseated") or []
            _un_html = ""
            if _unseated:
                # 계약 4 — 게이트를 안 탄 스폰이 조직도에서 사라지면 안 된다.
                _un_html = ('<div class="fm-dept unseated"><h3>미배치 <span>%d</span></h3>'
                            '<div class="fm-meta">자리에 결속되지 않은 개체 — 게이트 미경유 '
                            '스폰이거나 배분으로만 생긴 워커다</div><div class="fm-seats">%s</div></div>'
                            % (len(_unseated),
                               "".join('<div class="fm-seat orphan"><div class="fm-seat-who">%s</div></div>'
                                       % html.escape(b) for b in _unseated)))
            _stale = _org.get("stale_drops") or []
            _st_html = ('<div class="fm-warn">낡은 override %d건 — 상위에 없는 자리를 '
                        'drop 하려 한다: %s</div>' % (len(_stale), html.escape(", ".join(_stale)))
                        ) if _stale else ""
            _hint = ('<div class="fm-meta">조직 %d · 자리 %d%s<br>%s</div>'
                     % (_org.get("scopes") or 0, len(_org.get("seats") or []),
                        (" · 팀장 부재 %d팀(PM 없음·휴직 — 배분이 오면 깨어난다)"
                         % _org["archived_count"]) if _org.get("archived_count") else "",
                        esc(_fbot_state_summary(full["nodes"], full["dispatch"]))))   # prj3#Issue561
            org_html = ('<div class="fm-org-wrap">' + _hint + _st_html
                        + _boxes_html + _un_html + "</div>")

        page = (
            "<!doctype html><html lang=ko><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>핀봇 조직도</title><style>" + css + "</style></head><body>"
            "<h1>🤖 핀봇 조직도</h1>"
            + warn + tabs_nav
            + '<div class="fm-chips">' + "".join(chips) + "</div>"
            + (roster_html if tab == "roster" else org_html if tab == "org"
               else _fbot_board_html(root, org_prj) if tab == "board" else map_html)
            # prj3#Issue502 ⓑ: ⏳ 원클릭 종결 — 배너가 탭 밖 공통이라 스크립트도 공통부.
            #   집행은 POST /fbot-dispatch-close → fbot-lead.py cancel (hub 직접
            #   UPDATE 금지). 성공 시 새로고침으로 배너 계수까지 즉시 재판정된다.
            + ("<script>(function(){var K='fmOpenLedgers',s=sessionStorage;"
               "function g(){try{return JSON.parse(s.getItem(K)||'{}');}catch(e){return {};}}"
               "var o=g();document.querySelectorAll('details.fm-led').forEach(function(d){"
               "var j=d.dataset.job;if(j&&o[j])d.open=true;"
               "d.addEventListener('toggle',function(){var m=g();if(d.open)m[j]=1;else delete m[j];"
               "s.setItem(K,JSON.stringify(m));});});})();</script>")
            + ("<script>document.addEventListener('click',function(ev){"
               "var b=ev.target&&ev.target.closest?ev.target.closest('.fm-close-btn'):null;"
               "if(!b)return;"
               "if(!confirm('이 배분 원장을 종결(cancel)할까요?\\n'+b.dataset.job))return;"
               "b.disabled=true;b.textContent='종결 중…';"
               "fetch('/fbot-dispatch-close',{method:'POST',"
               "headers:{'Content-Type':'application/json'},"
               "body:JSON.stringify({job_id:b.dataset.job,why:b.dataset.why||''})})"
               ".then(function(r){return r.json();}).then(function(j){"
               "if(j.ok){b.textContent='종결됨';location.reload();}"
               "else{b.disabled=false;b.textContent='원장 종결';"
               "alert('종결 실패: '+(j.error||JSON.stringify(j)));}})"
               ".catch(function(e){b.disabled=false;b.textContent='원장 종결';"
               "alert('종결 실패: '+e);});});</script>")
            + "</body></html>")
        return _synthesize_hub_header(page.encode("utf-8"), REPO_ROOT,
                                      os.path.basename(REPO_ROOT))

    def _handle_identity(self, parsed):
        """Issue472: 아이덴티티 카드뷰(`Identity_map.htm`) serve.

        `/projects-map` 과 같은 등급(문서를 읽어 돌려줌)이라 게이트도 같다 — 진입점 공통
        `_ip_allowed()` 만 적용한다. ___pm 루트에 1개뿐이고 경로가 `REPO_ROOT` 고정이라
        클라이언트 입력면이 0 이며 traversal 게이트가 성립하지 않는다.

        ⚠️ **알림을 보내지 않는다** — 미기재·시한 경과는 페이지 안에서만 보인다
        (prj6 `oracle-identity.md` 조항 6: *"트리거를 만들지 않는다. 상태를 노출한다"*).
        """
        path = os.path.join(REPO_ROOT, IDENTITY_MAP_NAME)
        self._rebuild_identity_if_stale(path)
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            log(f"GET /identity — not built yet: {path}")
            self._send_json(404, {
                "error": "Identity_map.htm not built",
                "hint": f"cd {REPO_ROOT} && python3 {IDENTITY_BUILDER}",
            })
            return
        self._send_htm_html(body, path)

    def _rebuild_identity_if_stale(self, out_path: str):
        """등록 프로젝트 `CLAUDE.md` 중 하나라도 산출물보다 최신이면 수집기 재실행.

        아이덴티티 값은 50개 파일에 흩어져 있어 소스가 하나가 아니다 — 전부 stat 하되
        결과를 `_IDENTITY_TTL` 동안 캐시해 `/hub` 폴링에 stat 폭풍이 되지 않게 한다.
        판정·실행 모두 best-effort: 부재·실패·타임아웃은 조용히 무시하고 기존 산출물을
        serve 한다(집계 표시가 소스 편집에 막히지 않게).
        """
        now = time.time()
        cached = _identity_stale_cache
        if cached.get("expire", 0.0) > now:
            src_mtime = cached["src"]
        else:
            src_mtime = 0.0
            for _, d in _registered_project_entries():
                try:
                    src_mtime = max(src_mtime, os.path.getmtime(os.path.join(d, "CLAUDE.md")))
                except OSError:
                    continue
            try:
                src_mtime = max(src_mtime, os.path.getmtime(os.path.join(REPO_ROOT, "Projects.md")))
            except OSError:
                pass
            _identity_stale_cache.update({"expire": now + _IDENTITY_TTL, "src": src_mtime})

        try:
            out_mtime = os.path.getmtime(out_path)
        except OSError:
            out_mtime = 0.0
        if src_mtime <= out_mtime:
            return
        builder = os.path.join(REPO_ROOT, IDENTITY_BUILDER)
        if not os.path.isfile(builder):
            return
        try:
            subprocess.run(["python3", builder], cwd=REPO_ROOT, capture_output=True, timeout=20)
            log(f"GET /identity — rebuilt (CLAUDE.md stale): {out_path}")
        except Exception as e:
            log(f"GET /identity — rebuild skipped: {e}")

    def _handle_projects_map(self, parsed):
        """Issue293: 프로젝트 트리 맵(`Projects_map.htm`) serve.

        `/issue-map` 과 같은 등급(문서를 읽어 돌려줌)이라 게이트도 같다 — 진입점 공통
        `_ip_allowed()` 만 적용한다. 다만 이 맵은 ___pm 루트에 1개뿐이라 cwd 를 받지 않고
        경로를 `REPO_ROOT` 로 고정하므로, 이슈맵이 필요로 했던 cwd 화이트리스트·상향 탐색
        재검증·traversal 방어가 **입력면 부재로 불필요**하다.

        파일은 `Projects.md` 로부터 재생성되는 gitignore 산출물이라 부재가 정상일 수 있다.
        그 경우 raw 404 JSON 대신 재생성 커맨드를 담은 안내 HTML 을 돌려준다.

        Issue321: 새로고침 시 `Projects.md` 가 산출물보다 최신이면(mtime 비교) serve
        직전에 빌더를 자동 실행해 stale 맵을 재생성한다. 빌더 실패·부재는 조용히
        무시하고 기존 파일을 그대로 돌려준다(fail-safe).
        """
        path = os.path.join(REPO_ROOT, PROJECTS_MAP_NAME)
        self._rebuild_projects_map_if_stale(path)
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            log(f"GET /projects-map — not built yet: {path}")
            self._send_projects_map_hint(path)
            return
        # 구 builder stale 맵 헤더 합성 (신 builder 산출·authored 는 no-op).
        body = _synthesize_hub_header(body, REPO_ROOT, os.path.basename(REPO_ROOT))
        body = _tilde_home_html(body)   # Issue616_6
        self._send_htm_html(body, path)

    def _send_projects_map_hint(self, path: str):
        """Issue293: 트리 맵 미생성 시 원인·재생성 커맨드 안내 HTML (raw JSON 404 대체)."""
        cmd = f"cd {REPO_ROOT} && python3 {PROJECTS_MAP_BUILDER}"
        html = (
            "<!doctype html><html lang=ko><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>프로젝트 트리 맵 미생성</title><style>"
            "body{font:15px/1.6 -apple-system,system-ui,sans-serif;max-width:760px;"
            "margin:3rem auto;padding:0 1.2rem;color:#222}"
            "h1{font-size:1.3rem}code{background:#f2f2f5;padding:.15em .4em;border-radius:4px}"
            "pre{background:#1e1e24;color:#e8e8ee;padding:1rem;border-radius:8px;overflow-x:auto}"
            ".box{background:#fff7e6;border:1px solid #f0c36d;border-radius:8px;padding:1rem 1.2rem;margin:1.2rem 0}"
            "@media(prefers-color-scheme:dark){body{background:#16161a;color:#ddd}"
            "code{background:#2a2a33}.box{background:#2b2410;border-color:#7a5c1e}}"
            "</style></head><body>"
            f"<h1>🌳 <code>{PROJECTS_MAP_NAME}</code> 가 아직 생성되지 않았습니다</h1>"
            "<p>이 맵은 <code>Projects.md</code> 의 <code># Project Tree</code> 섹션으로부터 "
            "생성되는 산출물이며 git 추적 대상이 아닙니다(재생성물). 클론 직후이거나 "
            "정리된 뒤에는 없는 것이 정상입니다.</p>"
            "<div class=box><b>재생성</b>"
            f"<pre>{cmd}</pre>"
            "생성 후 이 페이지를 새로고침하면 트리가 표시됩니다.</div>"
            f"<p style=color:#888>기대 경로: <code>{path}</code></p>"
            "</body></html>"
        )
        body = html.encode("utf-8")
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _rebuild_projects_map_if_stale(self, out_path: str):
        """Issue321: `Projects.md` mtime > `Projects_map.htm` mtime 이면 빌더 재실행.

        새로고침만으로 최신 트리를 보게 하는 목적. 판정·실행 모두 best-effort —
        소스 부재·빌더 부재·빌더 실패·타임아웃은 모두 조용히 무시하고 기존 산출물을
        그대로 serve 한다(맵 표시가 소스 편집에 막히지 않게).
        """
        src = os.path.join(REPO_ROOT, "Projects.md")
        builder = os.path.join(REPO_ROOT, PROJECTS_MAP_BUILDER)
        try:
            src_mtime = os.path.getmtime(src)
        except OSError:
            return  # 소스 없음 → 재빌드 불가
        # Issue398: note 인라인 편집은 `_note.md` 만 갱신한다 — 소스 2개 중 최신을 기준으로
        # 삼아야 새로고침이 방금 저장한 메모를 되돌려 보여준다. 부재는 무시(선택 파일).
        try:
            src_mtime = max(src_mtime,
                            os.path.getmtime(os.path.join(REPO_ROOT, "_note.md")))
        except OSError:
            pass
        # Issue631: 빌더 자체가 바뀌어도(패널 마크업 등) 산출물은 낡은 것 — 빌더 mtime 도 소스로 본다
        try:
            src_mtime = max(src_mtime, os.path.getmtime(builder))
        except OSError:
            pass
        try:
            out_mtime = os.path.getmtime(out_path)
        except OSError:
            out_mtime = 0.0  # 산출물 없음 → 재빌드 시도(빌더가 있으면)
        if src_mtime <= out_mtime:
            return  # 최신 — no-op
        if not os.path.isfile(builder):
            return  # 빌더 부재 → 안내 HTML 경로에 위임
        try:
            subprocess.run(
                ["python3", builder],
                cwd=REPO_ROOT,
                capture_output=True,
                timeout=20,
            )
            log(f"GET /projects-map — rebuilt (Projects.md stale): {out_path}")
        except Exception as e:
            log(f"GET /projects-map — rebuild skipped: {e}")

    def _handle_projects_map_groups(self, parsed):
        """Issue631: 그룹 추가·수정·삭제 — `/projects-map/note` 와 같은 등급 게이트(do_POST 공통)."""
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 16 * 1024:
            self._send_json(400, {"error": "invalid content length (1..16384)"})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": f"invalid JSON: {e}"})
            return
        st, payload = projects_map_groups_apply(REPO_ROOT, body)
        log(f"POST /projects-map/groups — {body.get('op') if isinstance(body, dict) else '?'} "
            f"{body.get('name') if isinstance(body, dict) else ''} → {st}")
        self._send_json(st, payload)

    def _handle_projects_map_note(self, parsed):
        """Issue398: note 박스 인라인 편집 저장 — `{REPO_ROOT}/_note.md` 고정 경로 기록.

        `/projects-map` GET 과 같은 등급의 게이트(do_POST 공통 `_ip_allowed` + host gate)만
        적용한다 — 대상 경로가 REPO_ROOT 고정이라 traversal 입력면이 없고, 평문 md 로만
        기록한다. 쓰기는 tmp → `os.replace` 원자 교체 — 초단위 자동 저장과 새로고침
        재빌드(`_rebuild_projects_map_if_stale`)가 겹쳐도 절반 파일을 읽지 않게.
        """
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 64 * 1024:
            self._send_json(400, {"error": "invalid content length (1..65536)"})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": f"invalid JSON: {e}"})
            return
        md = body.get("md")
        if not isinstance(md, str):
            self._send_json(400, {"error": "md (string) is required"})
            return
        md = md.replace("\r\n", "\n").strip()
        path = os.path.join(REPO_ROOT, "_note.md")
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(md + ("\n" if md else ""))
            os.replace(tmp, path)
        except OSError as e:
            self._send_json(500, {"error": f"write failed: {e}"})
            return
        log(f"POST /projects-map/note — saved {len(md.encode('utf-8'))}B")
        self._send_json(200, {"status": "saved"})

    def _handle_view(self, parsed):
        """Issue16_2: dashboard·form HTML을 동일 origin(http://127.0.0.1)으로 serve.
        Chrome/Safari가 file://+http 조합 fetch를 CORS로 거부하는 문제 해결."""
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        qs = parse_qs(parsed.query)
        rel = (qs.get("path") or [""])[0]
        if not rel:
            self._send_json(400, {"error": "missing path"})
            return
        abs_path = rel if os.path.isabs(rel) else os.path.join(cwd, rel)
        abs_path = os.path.realpath(abs_path)
        cwd_real = os.path.realpath(cwd)
        if not path_within_serve_roots(abs_path, cwd_real):
            log(f"GET /view — path outside cwd rejected: {abs_path}")
            self._send_json(403, {"error": "path outside cwd"})
            return
        # Issue393: /data 와 동일 게이트. dash 인라인 렌더보다 **앞**에 둔다 —
        #   뒤에 두면 `.dash.json` 분기가 먼저 먹어 dotfile 이 렌더 경로로 빠져나간다.
        if path_is_sensitive(abs_path):
            log(f"GET /view — sensitive path rejected: {os.path.basename(abs_path)}")
            self._send_json(403, {"error": "path not allowed"})
            return
        # Issue35: .dash.{json,yaml,yml} 동적 렌더 (인라인 dashboard HTML wrapper)
        # Issue138: cwd/token 전달 — 컨트롤바(stop/kill/refresh) /control 호출 wiring
        if abs_path.endswith((".dash.json", ".dash.yaml", ".dash.yml")):
            self._serve_dash_inline(abs_path, cwd, token)
            return
        # Issue102: htm 스킬(Issue123)이 .htm 확장자로 문서를 씀 → .html/.htm 모두 허용
        if not abs_path.endswith((".html", ".htm")):
            # Issue353_1: 토큰 라우트로 md 가 오면 md 셸로 위임 (registry 게이트는 저쪽이 재검)
            if abs_path.endswith(".md"):
                self.send_response(302)
                self.send_header("Location", "/md-doc?path=" + quote(abs_path))
                self.end_headers()
                return
            self._send_json(403, {"error": "extension not allowed"})
            return
        try:
            with open(abs_path, "rb") as f:
                body = f.read()
        except FileNotFoundError:
            self._send_json(404, {"error": "file not found"})
            return
        # Issue26: 세션 고정 페이지(claude-htm-session-*.html)에 SSE auto-reload 스크립트 주입
        # 동일 파일 broadcast(reload) 수신 시 location.reload()
        basename = os.path.basename(abs_path)
        if basename.startswith("claude-htm-session-") and basename.endswith(".html"):
            inject = (
                b"<script>(function(){"
                b"try{"
                b"var p=new URLSearchParams(window.location.search);"
                b"var cwd=p.get('cwd'),tok=p.get('token'),tgt=p.get('path');"
                b"if(!cwd||!tok)return;"
                b"var url='/events?cwd='+encodeURIComponent(cwd)+'&token='+encodeURIComponent(tok);"
                # Issue258: Page Visibility 게이팅 — 백그라운드 탭 SSE 연결 반납, 가시 복귀
                #   시 재연결. (재수정: 크래시 근본은 iframe 재네비 detached-doc 누수 →
                #   navTo 노드 swap + pagehide 반납이 담당. 게이팅은 보조.)
                b"var es=null;"
                b"function openSSE(){if(es)return;es=new EventSource(url);"
                b"es.addEventListener('reload',function(ev){"
                b"try{var b=JSON.parse(ev.data||'{}');var f=b.file||'';"
                b"var tn=tgt?tgt.split('/').pop():'';"
                b"if(!tn||f.endsWith(tn)){location.reload();}"
                b"}catch(e){location.reload();}"
                b"});"
                b"es.addEventListener('error',function(){});}"
                b"function closeSSE(){if(es){try{es.close();}catch(e){}es=null;}}"
                b"document.addEventListener('visibilitychange',function(){"
                b"if(document.visibilityState==='hidden'){closeSSE();}else{openSSE();}"
                b"});"
                # Issue258(재수정): doc 폐기 직전 SSE 반납 — detached document 누수 차단.
                b"window.addEventListener('pagehide',function(){closeSSE();});"
                b"if(document.visibilityState!=='hidden'){openSSE();}"
                b"}catch(e){}"
                b"})();</script>"
            )
            lower = body.lower()
            idx = lower.rfind(b"</body>")
            if idx >= 0:
                body = body[:idx] + inject + body[idx:]
            else:
                body = body + inject
        # Issue214(재해결): /view 로 serve 되는 문서(form `_b_`·response 등)도 hub-shell
        #   iframe 안에서 열리므로 닫기 버튼의 window.close() 가 no-op 였다(간헐적 닫기 실패의
        #   원인 — 탭이 /htm-doc 경로로 열리면 닫히고 /view 경로면 안 닫힘). _handle_htm_doc 와
        #   동일하게 CLOSE_SHIM(닫기 정상화) + COPY_LINK_SHIM(🔗 링크 복사) 주입.
        # Issue255: 상대 <img src> → /htm-res 재작성 (cwd+token 모드)
        from urllib.parse import quote as _q255
        body = _rewrite_relative_imgs(
            body, abs_path,
            extra_query=f"cwd={_q255(cwd, safe='')}&token={_q255(token, safe='')}")
        # Issue244: mermaid 런타임 정규화(esm race bomb 제거) — htm-doc 경로와 동일.
        body = _normalize_mermaid_runtime(body)
        # header CSS 누락 정규화 — htm-doc 경로와 동일.
        body = _normalize_hub_header_css(body)
        # 본문 폭·표 정규화 — htm-doc 경로와 동일.
        body = _normalize_hub_body_css(body)
        body = _inject_before_body_end(body, CLOSE_SHIM)
        body = _inject_before_body_end(body, COPY_LINK_SHIM)
        # Issue278: 헤더에 📋 세션 ID 복사 버튼 주입 (COPY_LINK_SHIM 뒤·옵션 공유).
        if _load_hub_setting()["live_session_copy_button"]:
            body = _inject_before_body_end(body, SID_COPY_SHIM)
        body = _inject_before_body_end(body, HUB_LINK_SHIM)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    @classmethod
    def _render_chart_svg(cls, value) -> str:
        """chart/sparkline 위젯 value → inline SVG 라인+area 차트 문자열.
        허용 형태:
          - list[number]                          → y 시계열, x=index
          - "1,2,3" / "1 2 3"                      → 파싱
          - {points:[...], ymax?, ymin?, unit?, label?}
          - '{"points":[...]}' / '[1,2,3]'         → JSON 문자열 자동 역직렬화
        파싱 실패·포인트<2 → "" 반환(호출부가 일반 value 렌더로 fallback)."""
        # dict/배열 JSON 문자열 → 객체 (dynamic_eval 견고성, _coerce 일관 적용)
        value = cls._coerce_widget_value(value)
        ymax = ymin = None
        unit = ""
        label = ""
        pts_raw = value
        if isinstance(value, dict):
            pts_raw = value.get("points") or value.get("series") or value.get("data")
            ymax = value.get("ymax")
            ymin = value.get("ymin")
            unit = str(value.get("unit") or "")
            label = str(value.get("label") or "")
        nums = []
        if isinstance(pts_raw, str):
            for tok in pts_raw.replace(",", " ").split():
                try:
                    nums.append(float(tok))
                except ValueError:
                    pass
        elif isinstance(pts_raw, (list, tuple)):
            for v in pts_raw:
                try:
                    nums.append(float(v))
                except (TypeError, ValueError):
                    pass
        if len(nums) < 2:
            return ""
        # 시계열은 0 기준 시작이 기본 — ymin 미지정 시 min(nums) 가 아니라 0.0 사용
        #   (작은 변화 과장 방지, 절대 스케일 표시). 음수 데이터면 실제 최소로 하강.
        if isinstance(ymin, (int, float)) and not isinstance(ymin, bool):
            lo = float(ymin)
        else:
            lo = min(0.0, min(nums))
        hi = float(ymax) if isinstance(ymax, (int, float)) and not isinstance(ymax, bool) else max(nums)
        if hi <= lo:
            hi = lo + 1.0
        W, H = 320.0, 90.0
        PADL, PADR, PADT, PADB = 6.0, 6.0, 8.0, 8.0
        pw, ph = W - PADL - PADR, H - PADT - PADB
        n = len(nums)
        def X(idx):
            return PADL + (idx / (n - 1)) * pw
        def Y(v):
            return PADT + (1 - (v - lo) / (hi - lo)) * ph
        line = " ".join(
            ("M" if i == 0 else "L") + f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(nums)
        )
        area = (
            f"M{X(0):.1f},{PADT + ph:.1f} "
            + " ".join("L" + f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(nums))
            + f" L{X(n - 1):.1f},{PADT + ph:.1f} Z"
        )
        cur = nums[-1]
        cur_txt = f"{cur:.1f}{unit}" if (cur != int(cur)) else f"{int(cur)}{unit}"
        cx, cy = X(n - 1), Y(cur)
        cap = html.escape(label) if label else ""
        cap_html = f'<div class="chart-cap">{cap}</div>' if cap else ""
        return (
            f'<svg class="w-chart" viewBox="0 0 {W:.0f} {H:.0f}" preserveAspectRatio="none">'
            f'<path d="{area}" fill="hsla(273,60%,55%,0.18)"/>'
            f'<path d="{line}" fill="none" stroke="hsl(273,70%,55%)" stroke-width="2"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.5" fill="hsl(273,70%,55%)"/>'
            f'</svg>'
            f'<div class="chart-cur">{html.escape(cur_txt)}'
            f'<span class="chart-range"> (min {lo:g} · max {hi:g} · n={n})</span></div>'
            f'{cap_html}'
        )

    @staticmethod
    def _coerce_widget_value(v):
        """dynamic_eval 결과는 value 에 JSON 문자열로 실림 → list/dict 로 역직렬화.
        '[' 또는 '{' 로 시작하는 문자열만 파싱 시도, 실패·비대상은 원본 반환."""
        if isinstance(v, str):
            s = v.strip()
            if s and s[0] in "[{":
                try:
                    return json.loads(s)
                except (ValueError, TypeError):
                    return v
        return v

    @classmethod
    def _render_checklist(cls, value, items_field) -> str:
        """checklist → ✅/⬜ 리스트. value(문자열 JSON) 우선, 없으면 items 필드."""
        data = cls._coerce_widget_value(value)
        if not isinstance(data, list):
            data = items_field if isinstance(items_field, list) else None
        if not isinstance(data, list) or not data:
            return ""
        lis = []
        for it in data:
            if isinstance(it, dict):
                done = bool(it.get("done"))
                label = str(it.get("label", ""))
            else:
                done = False
                label = str(it)
            mark = "✅" if done else "⬜"
            ccls = "done" if done else "todo"
            lis.append(f'<li class="ck-{ccls}">{mark} {html.escape(label)}</li>')
        return f'<ul class="w-checklist">{"".join(lis)}</ul>'

    @classmethod
    def _render_table_widget(cls, value, columns, rows_field) -> str:
        """table → HTML table. value(문자열 JSON rows) 우선, 없으면 rows 필드."""
        data = cls._coerce_widget_value(value)
        if not isinstance(data, list):
            data = rows_field if isinstance(rows_field, list) else None
        if not isinstance(data, list):
            return ""
        thead = ""
        if isinstance(columns, list) and columns:
            thead = "<thead><tr>" + "".join(
                f"<th>{html.escape(str(c))}</th>" for c in columns
            ) + "</tr></thead>"
        trs = []
        for row in data:
            if isinstance(row, (list, tuple)):
                tds = "".join(f"<td>{html.escape(str(c))}</td>" for c in row)
            else:
                tds = f"<td>{html.escape(str(row))}</td>"
            trs.append(f"<tr>{tds}</tr>")
        if not trs and not thead:
            return ""
        return f'<table class="w-table">{thead}<tbody>{"".join(trs)}</tbody></table>'

    @classmethod
    def _render_pie_svg(cls, value) -> str:
        """pie/donut/gauge → 진행률 도넛 SVG (0 기준 고정). value 허용:
          - number 0~100 (퍼센트)
          - {value, max?, label?, unit?} → max 지정 시 value/max*100, center 텍스트=label/퍼센트
          - '{"value":7,"max":8}'  → JSON 문자열 자동 역직렬화
        파싱 실패 → 빈 문자열(일반 value 렌더 fallback)."""
        value = cls._coerce_widget_value(value)
        mx = None
        label = None
        unit = ""
        raw = value
        if isinstance(value, dict):
            raw = value.get("value")
            mx = value.get("max")
            label = value.get("label")
            unit = str(value.get("unit") or "")
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return ""
        if isinstance(mx, (int, float)) and not isinstance(mx, bool) and mx:
            pct = val / float(mx) * 100.0
            center = label or f"{val:g}/{mx:g}"
        else:
            pct = val
            center = label or (f"{val:g}{unit}" if unit else f"{val:.0f}%")
        pct = max(0.0, min(100.0, pct))
        r = 52.0
        cx = cy = 64.0
        import math
        C = 2 * math.pi * r
        dash = pct / 100.0 * C
        return (
            f'<svg class="w-pie" viewBox="0 0 128 128">'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#e8e8ee" stroke-width="16"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="hsl(273,70%,55%)" '
            f'stroke-width="16" stroke-linecap="round" '
            f'stroke-dasharray="{dash:.2f} {C - dash:.2f}" transform="rotate(-90 {cx} {cy})"/>'
            f'<text x="{cx}" y="{cy + 7:.0f}" text-anchor="middle" class="pie-pct">{pct:.0f}%</text>'
            f'</svg>'
            f'<div class="pie-cap">{html.escape(str(center))}</div>'
        )

    @staticmethod
    def _render_progress_widget(value, mx, label) -> str:
        """progress → bar. max 지정 시 value/max*100 정규화."""
        try:
            val = float(value)
        except (TypeError, ValueError):
            return ""
        if isinstance(mx, (int, float)) and not isinstance(mx, bool) and mx:
            pct = val / float(mx) * 100.0
        else:
            pct = val
        pct = max(0.0, min(100.0, pct))
        lab = html.escape(str(label)) if label else f"{pct:.0f}%"
        return (
            f'<div class="w-pbar"><div class="w-pbar-fill" style="width:{pct:.1f}%"></div>'
            f'<span class="w-pbar-lab">{lab}</span></div>'
        )

    @staticmethod
    def _render_badge_widget(value, label, state) -> str:
        """badge → state 아이콘 + 라벨."""
        st = state if state is not None else value
        lab = label if label is not None else (value if value is not None else st)
        st_s = str(st or "").lower()
        icon = {"alive": "🟢", "done": "✅", "dead": "🔴", "pending": "⏳",
                "error": "❌", "running": "🟢", "ok": "🟢", "warn": "⚠️"}.get(st_s, "")
        return f'<div class="w-badge w-badge-{html.escape(st_s)}">{icon} {html.escape(str(lab))}</div>'

    @staticmethod
    def _render_log_widget(value) -> str:
        """log → monospace <pre> (다행 보존, pre-wrap). 비문자열은 그대로 str()."""
        if value is None:
            return ""
        return f'<pre class="w-log">{html.escape(str(value))}</pre>'

    @staticmethod
    def _render_diff_widget(value) -> str:
        """diff → 라인별 +/- 컬러 monospace. 비문자열은 str()."""
        if value is None:
            return ""
        out = []
        for ln in str(value).split("\n"):
            if ln.startswith("+") and not ln.startswith("+++"):
                cls = "diff-add"
            elif ln.startswith("-") and not ln.startswith("---"):
                cls = "diff-del"
            elif ln.startswith("@@"):
                cls = "diff-hunk"
            else:
                cls = "diff-ctx"
            out.append(f'<span class="{cls}">{html.escape(ln)}</span>')
        return f'<pre class="w-diff">{chr(10).join(out)}</pre>'

    @classmethod
    def _render_nodegraph_svg(cls, nodes, edges, value=None) -> str:
        """graph/dag/tree → 레이어드 DAG SVG (이슈 트리 강화판). chart(시계열)와 별개.
        입력: nodes=[{id,label,status,progress?,sub?,current?}|str], edges=[{from,to}|[a,b]].
          top-level 미존재 시 value dict({nodes,edges}) 또는 JSON 문자열 fallback.
        노드: 상태 아이콘(✅🔴🟢⏳🚫⬜) + 상태색 테두리 + 연한 tint 배경 + 라벨 +
          (sub 보조줄) + (이슈별 progress 바). current=true → 굵은 강조 + 외곽 글로우.
          progress/sub 유무에 따라 노드 높이 동적(전 노드 균일). 토폴로지 레벨로 행 배치.
        빈 그래프 → 빈 문자열."""
        if not nodes and value is not None:
            v = cls._coerce_widget_value(value)
            if isinstance(v, dict):
                nodes = v.get("nodes")
                edges = edges or v.get("edges")
        if not isinstance(nodes, list) or not nodes:
            return ""

        def _norm_prog(p):
            """progress 필드 → (pct 0~100, 라벨). 파싱 실패 → None."""
            if p is None:
                return None
            mx = None
            lab = None
            raw = p
            if isinstance(p, dict):
                raw = p.get("value")
                mx = p.get("max")
                lab = p.get("label")
            try:
                val = float(raw)
            except (TypeError, ValueError):
                return None
            if isinstance(mx, (int, float)) and not isinstance(mx, bool) and mx:
                pct = val / float(mx) * 100.0
                lab = lab or f"{val:g}/{mx:g}"
            else:
                pct = val
                lab = lab or f"{pct:.0f}%"
            return (max(0.0, min(100.0, pct)), str(lab))

        # 노드 정규화 (강화 필드: progress/sub/current)
        norm = []
        ids = []
        for nd in nodes:
            if isinstance(nd, dict):
                nid = str(nd.get("id", nd.get("label", "")))
                label = str(nd.get("label", nid))
                st = str(nd.get("status", "") or "").lower()
                prog = _norm_prog(nd.get("progress"))
                sub = nd.get("sub") or nd.get("note") or ""
                sub = str(sub)
                cur = bool(nd.get("current"))
            else:
                nid = label = str(nd)
                st = ""
                prog = None
                sub = ""
                cur = False
            norm.append({"id": nid, "label": label, "status": st,
                         "prog": prog, "sub": sub, "current": cur})
            ids.append(nid)
        idset = set(ids)
        # 엣지 정규화 (from,to)
        E = []
        for e in (edges or []):
            if isinstance(e, dict):
                a, b = str(e.get("from", "")), str(e.get("to", ""))
            elif isinstance(e, (list, tuple)) and len(e) >= 2:
                a, b = str(e[0]), str(e[1])
            else:
                continue
            if a in idset and b in idset:
                E.append((a, b))
        # 레벨 산출 (parent level+1, 사이클 방어로 노드수 cap)
        level = {nid: 0 for nid in ids}
        for _ in range(len(ids)):
            changed = False
            for a, b in E:
                if level[b] < level[a] + 1:
                    level[b] = level[a] + 1
                    changed = True
            if not changed:
                break
        # 레벨별 그룹
        from collections import defaultdict
        rows = defaultdict(list)
        for nid in ids:
            rows[level[nid]].append(nid)
        maxlvl = max(level.values()) if level else 0
        maxw = max((len(r) for r in rows.values()), default=1)
        # 노드 높이 — sub/progress 유무로 동적 결정(전 노드 균일 배치)
        has_sub = any(n["sub"] for n in norm)
        has_prog = any(n["prog"] for n in norm)
        NW, GX, GY = 198.0, 26.0, 34.0
        PAD = 9.0
        LABEL_H = 19.0
        SUB_H = 15.0 if has_sub else 0.0
        PROG_H = 18.0 if has_prog else 0.0
        NH = PAD * 2 + LABEL_H + SUB_H + PROG_H
        W = max(1.0, maxw) * (NW + GX) + GX
        H = (maxlvl + 1) * (NH + GY) + GY
        pos = {}
        for lvl in range(maxlvl + 1):
            row = rows.get(lvl, [])
            roww = len(row) * (NW + GX) - GX
            x0 = (W - roww) / 2.0
            y = GY + lvl * (NH + GY)
            for i, nid in enumerate(row):
                pos[nid] = (x0 + i * (NW + GX), y)
        # 상태 → (아이콘, 테두리색, 배경 tint, 텍스트색)
        st_map = {
            "done":       ("✅", "hsl(140,55%,42%)", "hsl(140,55%,96%)", "hsl(140,45%,30%)"),
            "running":    ("🟢", "hsl(210,72%,52%)", "hsl(210,72%,96%)", "hsl(210,58%,38%)"),
            "active":     ("🟢", "hsl(210,72%,52%)", "hsl(210,72%,96%)", "hsl(210,58%,38%)"),
            "error":      ("🔴", "hsl(0,72%,55%)",   "hsl(0,72%,97%)",   "hsl(0,58%,44%)"),
            "unresolved": ("🔴", "hsl(0,72%,55%)",   "hsl(0,72%,97%)",   "hsl(0,58%,44%)"),
            "open":       ("🔴", "hsl(0,72%,55%)",   "hsl(0,72%,97%)",   "hsl(0,58%,44%)"),
            "waiting":    ("⏳", "hsl(40,85%,48%)",  "hsl(42,90%,95%)",  "hsl(38,70%,36%)"),
            "blocked":    ("🚫", "hsl(0,0%,55%)",    "hsl(0,0%,95%)",    "hsl(0,0%,38%)"),
            "pending":    ("⬜", "hsl(0,0%,62%)",    "hsl(0,0%,97%)",    "hsl(0,0%,42%)"),
        }
        DEF = ("•", "hsl(273,40%,55%)", "hsl(273,40%,97%)", "hsl(273,30%,40%)")
        parts = [f'<svg class="w-graph" viewBox="0 0 {W:.0f} {H:.0f}" preserveAspectRatio="xMidYMid meet">']
        # 엣지 (부모 박스 하단 중앙 → 자식 상단 중앙)
        for a, b in E:
            ax, ay = pos[a]
            bx, by = pos[b]
            parts.append(
                f'<line x1="{ax + NW / 2:.1f}" y1="{ay + NH:.1f}" x2="{bx + NW / 2:.1f}" y2="{by:.1f}" '
                f'stroke="#c4c4cc" stroke-width="1.6"/>')
        # 노드
        for nd in norm:
            nid = nd["id"]
            if nid not in pos:
                continue
            x, y = pos[nid]
            icon, bcol, fill, tcol = st_map.get(nd["status"], DEF)
            sw = 3.0 if nd["current"] else 1.8
            if nd["current"]:  # 현재 노드 외곽 글로우
                parts.append(
                    f'<rect x="{x - 4:.1f}" y="{y - 4:.1f}" width="{NW + 8:.0f}" height="{NH + 8:.0f}" '
                    f'rx="10" fill="none" stroke="{bcol}" stroke-width="1.2" opacity="0.35"/>')
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{NW:.0f}" height="{NH:.0f}" rx="7" '
                f'fill="{fill}" stroke="{bcol}" stroke-width="{sw}"/>')
            tx = x + PAD
            lab_y = y + PAD + LABEL_H - 5
            lab = nd["label"]
            if len(lab) > 22:
                lab = lab[:21] + "…"
            parts.append(
                f'<text x="{tx:.1f}" y="{lab_y:.1f}" class="graph-lbl" fill="{tcol}">'
                f'{html.escape(icon)} {html.escape(lab)}</text>')
            if has_sub and nd["sub"]:
                sub = nd["sub"]
                if len(sub) > 30:
                    sub = sub[:29] + "…"
                parts.append(
                    f'<text x="{tx:.1f}" y="{lab_y + SUB_H:.1f}" class="graph-sub" '
                    f'fill="#8a8a93">{html.escape(sub)}</text>')
            if has_prog:
                pby = y + NH - PAD - 11.0
                lab_w = 40.0 if nd["prog"] else 0.0
                bar_x = x + PAD
                bar_w = NW - PAD * 2 - lab_w
                parts.append(
                    f'<rect x="{bar_x:.1f}" y="{pby:.1f}" width="{bar_w:.1f}" height="9" '
                    f'rx="4.5" fill="#e6e6ee"/>')
                if nd["prog"]:
                    pct, plab = nd["prog"]
                    parts.append(
                        f'<rect x="{bar_x:.1f}" y="{pby:.1f}" width="{bar_w * pct / 100.0:.1f}" '
                        f'height="9" rx="4.5" fill="{bcol}"/>')
                    parts.append(
                        f'<text x="{x + NW - PAD:.1f}" y="{pby + 8:.1f}" text-anchor="end" '
                        f'class="graph-prog-lab" fill="{tcol}">{html.escape(plab)}</text>')
        parts.append("</svg>")
        return "".join(parts)

    def _serve_dash_inline(self, abs_path: str, cwd: str = "", token: str = "") -> None:
        """Issue35: .dash.{json,yaml,yml} 파일을 simple HTML wrapper로 렌더.
        파싱: json은 stdlib, yaml은 PyYAML 우선 + _parse_dash_yaml fallback (제한적).
        화면: title + meta(status/pid/progress) + widgets 카드 리스트 + raw text pre.
        Issue138: cwd/token 수신 시 canonical hub 헤더 + 컨트롤바(stop/kill/refresh) +
        runner pid dead 감지(status 보정) + status≠terminal 자동 reload 추가."""
        try:
            with open(abs_path, "r", encoding="utf-8") as f:
                raw = f.read()
        except FileNotFoundError:
            self._send_json(404, {"error": "file not found"})
            return
        except OSError as e:
            self._send_json(500, {"error": f"read failed: {e}"})
            return

        data = None
        parse_err = None
        if abs_path.endswith(".dash.json"):
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as e:
                parse_err = f"JSON parse error: {e}"
        else:
            # yaml — PyYAML 우선, 없으면 minimal fallback
            try:
                import yaml  # type: ignore
                data = yaml.safe_load(raw)
            except ImportError:
                data = self._parse_dash_yaml(raw)
            except Exception as e:
                parse_err = f"YAML parse error: {e}"

        if not isinstance(data, dict):
            data = {}

        title = data.get("title") or os.path.basename(abs_path)
        status = data.get("status") or "—"
        pid = data.get("pid")
        progress = data.get("progress")
        widgets = data.get("widgets") if isinstance(data.get("widgets"), list) else []

        esc = html.escape

        # Issue138: runner pid 생존 감지 + status 보정. 완료/종료 후 runner self-terminate
        #   하지만 마지막 위젯 값("🟢 alive")은 yaml 에 박혀 stale → 서버가 실제 생존을 판정해 보정.
        win_name = (str(data.get("window_name") or "").strip())
        status_l = str(status).lower()
        terminal = status_l in ("done", "stopped", "stale", "halted")
        runner_alive = bool(pid) and _pid_alive(int(pid)) if str(pid).lstrip("-").isdigit() else False
        runner_dead = bool(pid) and not runner_alive
        # 표시 status: terminal 아니어도 runner dead 면 'stopped' 로 보정 표기
        eff_status = status
        if runner_dead and not terminal:
            eff_status = "stopped (runner dead)"
            terminal = True
        widget_html_parts = []
        for i, w in enumerate(widgets):
            if not isinstance(w, dict):
                widget_html_parts.append(
                    f'<div class="w"><div class="w-meta">#{i}</div><pre>{esc(str(w))}</pre></div>'
                )
                continue
            wtype = w.get("type", "?")
            wtitle = w.get("title") or w.get("label") or w.get("id") or ""
            value = w.get("value")
            # text/log/timer 등은 핵심 필드가 content — value 비면 content 로 보강 (SSOT ### type).
            if value is None:
                value = w.get("content")
            value_html = ""
            # type별 전용 렌더 — dynamic_eval 결과(value 에 실린 JSON 문자열)를 사람이 보기 좋은
            #   HTML 로 변환. 실패 시 아래 일반 value 처리(JSON pre)로 자연 fallback.
            wtype_l = str(wtype).lower()
            if wtype_l in ("chart", "sparkline", "line"):
                # 숫자 시계열 → inline SVG 라인+area. value: [n,...] | "n,n,n" | {points,ymax,ymin,unit,label}
                value_html = self._render_chart_svg(value) or ""
            elif wtype_l in ("graph", "dag", "tree"):
                # 노드 그래프(DAG) — chart 와 별개. nodes/edges (top-level 또는 value dict).
                value_html = self._render_nodegraph_svg(
                    w.get("nodes"), w.get("edges"), value) or ""
            elif wtype_l in ("pie", "donut", "gauge"):
                # 진행률 도넛 (0 기준 고정). value: number 0~100 | {value, max?, label?, unit?}
                value_html = self._render_pie_svg(value) or ""
            elif wtype_l == "checklist":
                value_html = self._render_checklist(value, w.get("items"))
            elif wtype_l == "table":
                value_html = self._render_table_widget(value, w.get("columns"), w.get("rows"))
            elif wtype_l == "progress":
                value_html = self._render_progress_widget(value, w.get("max"), w.get("label"))
            elif wtype_l == "badge":
                value_html = self._render_badge_widget(value, w.get("label"), w.get("state"))
            elif wtype_l == "log":
                value_html = self._render_log_widget(value)
            elif wtype_l == "diff":
                value_html = self._render_diff_widget(value)
            if not value_html:
                if isinstance(value, (str, int, float, bool)):
                    value_html = f'<div class="w-value">{esc(str(value))}</div>'
                elif value is not None:
                    try:
                        value_html = f'<pre class="w-json">{esc(json.dumps(value, ensure_ascii=False, indent=2))}</pre>'
                    except (TypeError, ValueError):
                        value_html = f'<pre class="w-json">{esc(str(value))}</pre>'
            # width 힌트 → grid-column span. "full"=전폭, 정수 N=N셀 span, 기본=1셀.
            span_style = ""
            wwidth = w.get("width")
            if isinstance(wwidth, str) and wwidth.lower() == "full":
                span_style = ' style="grid-column: 1 / -1"'
            elif isinstance(wwidth, (int, float)) and not isinstance(wwidth, bool) and int(wwidth) > 1:
                span_style = f' style="grid-column: span {int(wwidth)}"'
            elif isinstance(wwidth, str) and wwidth.strip().isdigit() and int(wwidth) > 1:
                span_style = f' style="grid-column: span {int(wwidth)}"'
            widget_html_parts.append(
                f'<div class="w"{span_style}><div class="w-meta"><span class="w-type">{esc(wtype)}</span>'
                f' <span class="w-title">{esc(str(wtitle))}</span></div>{value_html}</div>'
            )
        widgets_html = "\n".join(widget_html_parts) or '<em>(no widgets)</em>'

        pid_cell = (esc(str(pid)) if pid is not None else "—")
        if runner_dead:
            pid_cell += ' <span class="rdead">⚠ 종료됨</span>'
        elif runner_alive:
            pid_cell += ' <span class="ralive">🟢 alive</span>'
        meta_rows = [
            f'<tr><th>status</th><td>{esc(str(eff_status))}</td></tr>',
            f'<tr><th>pid</th><td>{pid_cell}</td></tr>',
            f'<tr><th>progress</th><td>{esc(str(progress)) if progress is not None else "—"}</td></tr>',
            f'<tr><th>path</th><td><code>{esc(abs_path)}</code></td></tr>',
        ]
        try:
            mt = os.path.getmtime(abs_path)
            mt_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mt))
            meta_rows.append(f'<tr><th>mtime</th><td>{esc(mt_str)}</td></tr>')
        except OSError:
            pass

        progress_bar = ""
        if isinstance(progress, (int, float)):
            pct = max(0, min(100, int(progress)))
            progress_bar = (
                f'<div class="pbar"><div class="pbar-fill" style="width:{pct}%"></div>'
                f'<span class="pbar-label">{pct}%</span></div>'
            )

        err_banner = f'<div class="err">⚠ {esc(parse_err)}</div>' if parse_err else ""

        # ─── Issue138: canonical hub 헤더 + 컨트롤바 + JS ───
        proj_label = esc(os.path.basename(cwd.rstrip("/")) or "프로젝트") if cwd else "프로젝트"
        cwd_js = json.dumps(cwd or "")
        token_js = json.dumps(token or "")
        win_js = json.dumps(win_name or "")
        pid_js = json.dumps(int(pid)) if str(pid).lstrip("-").isdigit() else "null"

        onclick_open = (
            'event.preventDefault();'
            'fetch("/open-project",{method:"POST",headers:{"Content-Type":"application/json"},'
            'body:JSON.stringify({cwd:' + cwd_js + '})})'
            '.then(function(r){return r.json();})'
            '.then(function(j){if(j&&j.uri){window.location.href=j.uri;}else if(j&&j.error)alert("VSCode 열기 실패: "+j.error);})'
            '.catch(function(){alert("hub 서버 미응답 — VSCode 열기 실패");});'
        )
        # Issue214: 헤더 액션 개편 — (1) 🔗 문서 링크 복사 버튼 추가(쉘 iframe 내에선
        #   주소창이 /hub-shell 만 보여 문서 URL 직접 복사 불가) (2) 닫기를 ✕ 아이콘화 +
        #   맨 오른쪽 끝 분리(margin) (3) 전 액션 title 툴팁 부착.
        #   Issue213: hub-link target="_blank" 제거 — 새 OS 창(중복) 차단, 쉘 iframe 안 in-place 합류.
        copy_onclick = (
            "(function(b){var u=location.href.replace(/[?&]_shell=1$/,'');"
            "function ok(){var o=b.textContent;b.textContent='✓';setTimeout(function(){b.textContent=o;},1200);}"
            "function fb(){try{var ta=document.createElement('textarea');ta.value=u;"
            "ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);"
            "ta.focus();ta.select();var r=document.execCommand('copy');document.body.removeChild(ta);"
            "if(r){ok();}else{window.prompt('문서 링크 복사',u);}}"
            "catch(e){window.prompt('문서 링크 복사',u);}}"
            "if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(u).then(ok).catch(fb);}else{fb();}})(this)"
        )
        header_html = (
            '<header class="dash-hdr"><h1>' + esc(title) + '</h1>'
            '<nav class="hdr-actions">'
            '<a class="proj-badge" href="#" title="' + _editor_app_name() + ' 로 ' + proj_label + ' 프로젝트 열기" onclick=\'' + onclick_open + '\'>📁 ' + proj_label + '</a>'  # Issue327
            '<a class="sess-link" href="/hub" title="활성 세션 목록 보기 (hub)">🛰 활성 세션</a>'
            '<button type="button" class="copy-link" title="이 문서 링크 복사" onclick="' + copy_onclick + '">🔗</button>'
            '<a class="hub-link" href="/hub" title="통합 Hub 대시보드로 이동">🗂 Hub</a>'
            '<button type="button" class="close-btn" title="이 문서 탭 닫기" onclick="window.close()">✕</button>'
            '</nav></header>'
        )

        ctrl_html = ""
        dash_script = ""
        if cwd and token and str(pid).lstrip("-").isdigit():
            btns = []
            if runner_alive:
                btns.append('<button class="dctl refresh" onclick="dashRefresh(this)">🔄 새로고침</button>')
            if runner_alive and not terminal:
                btns.append('<button class="dctl stop" onclick="dashStop(this)">⏹ 정지 (stop)</button>')
            if win_name:
                if terminal or runner_dead:
                    btns.append('<button class="dctl kill done" onclick="dashKill(this)">✕ 종료 (window 정리)</button>')
                else:
                    btns.append('<button class="dctl kill" onclick="dashKill(this)">✕ 강제 종료</button>')
            note = '<span class="ctl-note">⚠ runner 종료됨 — 잔존 window 정리만 가능</span>' if runner_dead else ''
            if btns or note:
                ctrl_html = '<div class="dctl-bar">' + ''.join(btns) + note + '</div>'

            iv = data.get("interval")
            try:
                iv = max(2, min(60, int(iv)))
            except (TypeError, ValueError):
                iv = 5
            auto_reload = "" if terminal else ("setTimeout(function(){location.reload();}," + str(iv) + "000);")
            dash_script = (
                "<script>\n"
                "var DCWD=" + cwd_js + ",DTOKEN=" + token_js + ",DPID=" + pid_js + ",DWIN=" + win_js + ";\n"
                "function _ctl(body,btn,okmsg){var o=btn.textContent;btn.disabled=true;btn.textContent='...';"
                "return fetch('/control?cwd='+encodeURIComponent(DCWD)+'&token='+encodeURIComponent(DTOKEN),"
                "{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})"
                ".then(function(r){return r.json().then(function(j){return {ok:r.ok,j:j};});})"
                ".then(function(res){if(res.ok){btn.textContent='✅ '+(okmsg||res.j.status||'ok');"
                "setTimeout(function(){location.reload();},700);}else{btn.disabled=false;btn.textContent='❌ '+(res.j.error||'err');}})"
                ".catch(function(e){btn.disabled=false;btn.textContent='❌ '+e.message;});}\n"
                "function dashStop(b){if(!confirm('runner pid='+DPID+' 정지? (graceful SIGTERM)'))return;_ctl({action:'stop',pid:DPID},b,'정지됨');}\n"
                "function dashRefresh(b){_ctl({action:'refresh',pid:DPID},b,'갱신');}\n"
                "function dashKill(b){if(!confirm('tmux window pm:'+DWIN+' 종료? (runner+worker+pane 동반)'))return;_ctl({action:'kill_pane',pid:DPID,window_name:DWIN},b,'종료됨');}\n"
                + auto_reload +
                "\n</script>"
            )

        page = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<link rel="icon" href="/fpm-icon.png">
<title>{esc(title)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; max-width: 1100px; margin: 1rem auto; padding: 0 1rem; color: #222; }}
  h1 {{ margin: 0 0 0.5rem; font-size: 1.4rem; }}
  .banner {{ color: #888; font-size: 0.85rem; margin-bottom: 1rem; }}
  table.meta {{ border-collapse: collapse; margin-bottom: 1rem; font-size: 0.9rem; }}
  table.meta th, table.meta td {{ border: 1px solid #ddd; padding: 4px 10px; text-align: left; }}
  table.meta th {{ background: #f5f5f5; min-width: 80px; }}
  .pbar {{ position: relative; background: #eee; border-radius: 4px; height: 22px; margin-bottom: 1rem; overflow: hidden; }}
  .pbar-fill {{ background: linear-gradient(90deg, #4a9eff, #2a6); height: 100%; transition: width 0.3s; }}
  .pbar-label {{ position: absolute; top: 0; left: 50%; transform: translateX(-50%); line-height: 22px; font-size: 0.85rem; font-weight: 600; color: #222; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 0.8rem; margin-bottom: 1.5rem; }}
  .w {{ border: 1px solid #ddd; border-radius: 6px; padding: 0.7rem; background: #fafafa; }}
  .w-meta {{ font-size: 0.8rem; color: #666; margin-bottom: 0.3rem; }}
  .w-type {{ background: #2a6; color: white; padding: 1px 6px; border-radius: 3px; font-weight: 600; }}
  .w-title {{ font-weight: 600; color: #222; margin-left: 0.4rem; }}
  .w-value {{ font-size: 1.1rem; font-weight: 600; }}
  .w-json {{ background: #fff; padding: 0.4rem; border-radius: 3px; font-size: 0.8rem; max-height: 200px; overflow: auto; }}
  .w-chart {{ width: 100%; height: 90px; display: block; background: #fff; border-radius: 4px; }}
  .chart-cur {{ font-size: 1.05rem; font-weight: 700; color: hsl(273,60%,45%); margin-top: 0.2rem; }}
  .chart-range {{ font-size: 0.75rem; font-weight: 400; color: #999; }}
  .chart-cap {{ font-size: 0.78rem; color: #777; }}
  .w-pie {{ width: 100%; max-width: 150px; height: 120px; display: block; margin: 0.2rem auto 0; }}
  .pie-pct {{ font-size: 26px; font-weight: 700; fill: hsl(273,60%,45%); }}
  .pie-cap {{ text-align: center; font-size: 0.82rem; color: #777; }}
  @media (prefers-color-scheme: dark) {{ .pie-pct {{ fill: hsl(273,70%,68%); }} }}
  .w-checklist {{ list-style: none; padding: 0; margin: 0.2rem 0 0; }}
  .w-checklist li {{ padding: 0.2rem 0; font-size: 0.95rem; }}
  .w-checklist .ck-done {{ color: #2a7; }}
  .w-checklist .ck-todo {{ color: #999; }}
  .w-table {{ border-collapse: collapse; width: 100%; font-size: 0.85rem; margin-top: 0.2rem; }}
  .w-table th, .w-table td {{ border: 1px solid #e0e0e0; padding: 3px 8px; text-align: left; }}
  .w-table th {{ background: #f0f0f0; font-weight: 600; }}
  .w-table tr:nth-child(even) td {{ background: #fafafa; }}
  .w-pbar {{ position: relative; background: #eee; border-radius: 4px; height: 22px; overflow: hidden; margin-top: 0.2rem; }}
  .w-pbar-fill {{ background: linear-gradient(90deg, hsl(273,70%,60%), hsl(273,60%,45%)); height: 100%; transition: width 0.3s; }}
  .w-pbar-lab {{ position: absolute; top: 0; left: 50%; transform: translateX(-50%); line-height: 22px; font-size: 0.82rem; font-weight: 600; color: #222; }}
  .w-badge {{ display: inline-block; padding: 0.2rem 0.7rem; border-radius: 12px; font-weight: 600; font-size: 0.95rem; background: #eee; margin-top: 0.2rem; }}
  .w-badge-alive, .w-badge-running, .w-badge-ok {{ background: #e3f7ea; color: #1a7; }}
  .w-badge-done {{ background: #e3eefe; color: #36c; }}
  .w-badge-dead, .w-badge-error {{ background: #fde3e3; color: #c33; }}
  .w-badge-pending {{ background: #fff4e0; color: #b80; }}
  .w-badge-warn {{ background: #fff4e0; color: #b80; }}
  .w-graph {{ width: 100%; max-height: 560px; display: block; margin-top: 0.2rem; }}
  .graph-lbl {{ font-size: 12.5px; font-weight: 700; }}
  .graph-sub {{ font-size: 10.5px; font-weight: 400; }}
  .graph-prog-lab {{ font-size: 10px; font-weight: 700; }}
  .w-log {{ background: #1e1e22; color: #d6d6d6; padding: 0.5rem 0.7rem; border-radius: 4px; font-family: ui-monospace, Menlo, monospace; font-size: 0.78rem; line-height: 1.45; white-space: pre-wrap; word-break: break-word; max-height: 260px; overflow: auto; margin: 0.2rem 0 0; }}
  .w-diff {{ background: #1e1e22; padding: 0.5rem 0.7rem; border-radius: 4px; font-family: ui-monospace, Menlo, monospace; font-size: 0.78rem; line-height: 1.45; white-space: pre-wrap; max-height: 260px; overflow: auto; margin: 0.2rem 0 0; }}
  .w-diff span {{ display: block; }}
  .w-diff .diff-add {{ color: #6ad46a; }}
  .w-diff .diff-del {{ color: #f08a8a; }}
  .w-diff .diff-hunk {{ color: #6ab0f0; }}
  .w-diff .diff-ctx {{ color: #b0b0b0; }}
  details {{ margin-top: 1rem; }}
  details > summary {{ cursor: pointer; color: #555; font-size: 0.9rem; }}
  pre.raw {{ background: #f5f5f5; padding: 0.8rem; border-radius: 4px; overflow: auto; max-height: 400px; font-size: 0.8rem; }}
  .err {{ background: #fee; border: 1px solid #c33; color: #a22; padding: 0.5rem 0.8rem; border-radius: 4px; margin-bottom: 1rem; }}
  /* Issue138: canonical hub 헤더 — /view·/hub 와 디자인 통일 */
  body {{ padding-top: 0 !important; }}
  .dash-hdr {{ position: sticky; top: 0; z-index: 100; display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap; padding: 0.8rem 1.2rem; margin: 0 -1rem 1rem; background: hsl(273,60%,45%); color: #fff; }}
  .dash-hdr h1 {{ margin: 0; font-size: 1.15rem; flex: 1 1 auto; min-width: 0; color: #fff; }}
  .hdr-actions {{ display: flex; align-items: center; gap: 0.5rem; flex: 0 0 auto; }}
  .hdr-actions .proj-badge, .hdr-actions .sess-link, .hdr-actions .hub-link, .hdr-actions button {{ display: inline-flex; align-items: center; line-height: 1; color: #fff; text-decoration: none; cursor: pointer; white-space: nowrap; background: rgba(255,255,255,0.15); border: 1px solid rgba(255,255,255,0.35); padding: 0.2rem 0.6rem; border-radius: 6px; font-size: 0.85rem; }}
  .hdr-actions .proj-badge:hover, .hdr-actions .sess-link:hover, .hdr-actions .hub-link:hover, .hdr-actions button:hover {{ background: rgba(255,255,255,0.28); text-decoration: underline; }}
  /* Issue214: 🔗 복사·✕ 닫기 아이콘 버튼 — 정사각 정렬 + 닫기는 맨 오른쪽 분리 */
  .hdr-actions .copy-link, .hdr-actions .close-btn {{ justify-content: center; padding: 0.2rem 0.5rem; }}
  .hdr-actions .close-btn {{ margin-left: 0.6rem; }}
  .hdr-actions .close-btn:hover {{ background: rgba(255,90,90,0.45); border-color: #fff; text-decoration: none; }}
  /* Issue138: 컨트롤바 */
  .dctl-bar {{ display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; margin-bottom: 1rem; padding: 0.6rem 0.8rem; background: #f5f3fa; border: 1px solid #e0d8f0; border-radius: 8px; }}
  .dctl {{ font-size: 0.88rem; padding: 0.35rem 0.8rem; border-radius: 6px; cursor: pointer; border: 1px solid #ccc; background: #fff; font-weight: 600; }}
  .dctl.refresh {{ border-color: #6ab0f0; color: #2a6; }}
  .dctl.stop {{ border-color: #e0a000; color: #b80; }}
  .dctl.kill {{ border-color: #e08080; color: #c33; }}
  .dctl.kill.done {{ background: hsl(273,60%,45%); color: #fff; border-color: hsl(273,60%,40%); }}
  .dctl:hover {{ filter: brightness(0.96); }}
  .ctl-note {{ color: #b80; font-size: 0.85rem; }}
  .rdead {{ color: #c33; font-weight: 600; font-size: 0.85rem; }}
  .ralive {{ color: #1a7; font-weight: 600; font-size: 0.85rem; }}
</style>
</head>
<body>
{header_html}
{err_banner}
{ctrl_html}
{progress_bar}
<table class="meta">{''.join(meta_rows)}</table>
<div class="grid">{widgets_html}</div>
<details><summary>Raw source ({esc(os.path.basename(abs_path))})</summary>
<pre class="raw">{esc(raw)}</pre>
</details>
{dash_script}
</body>
</html>"""
        body = page.encode("utf-8")
        # Issue216: dash 헤더 닫기(✕)도 쉘 탭을 닫도록 window.close override 쉼 주입.
        body = _inject_before_body_end(body, CLOSE_SHIM)
        # Issue220: dash 헤더 🗂 Hub 링크 클릭 → 쉘 home 탭 전환.
        body = _inject_before_body_end(body, HUB_LINK_SHIM)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # ─────────────── Issue17 Phase 1: 세션 중심 endpoint ───────────────

    def _handle_session_register(self, parsed):
        """POST /session/register?cwd=<abs> body={sid, capabilities?} → {url, token, cwd_hash}.
        기존 /register token 재사용 (해당 cwd 미등록 시 자동 등록)."""
        cwd = get_cwd_param(parsed)
        if not cwd or not os.path.isabs(cwd):
            self._send_json(400, {"error": "missing or non-absolute cwd"})
            return
        body, err = self._read_json_body()
        if err:
            self._send_json(400, {"error": err})
            return
        sid = str(body.get("sid", "")).strip()
        if not sid:
            self._send_json(400, {"error": "missing sid"})
            return
        # sid 안전화: 영문/숫자/하이픈/언더스코어만
        safe = "".join(c for c in sid if c.isalnum() or c in "-_")
        if not safe or safe != sid:
            self._send_json(400, {"error": "invalid sid (alphanumeric/-/_ only)"})
            return
        caps = body.get("capabilities") if isinstance(body.get("capabilities"), dict) else {}
        # Issue98: content_type="live" 일반 claude 세션 등록 지원.
        #   - 기본 "response" → 기존 htm Mode B/C 부트스트랩 동작 불변.
        #   - "live" → 활성 세션 카드 노출. pid 생존(_pid_alive) 또는 heartbeat
        #     TTL(LIVE_TTL) 로 liveness 판정 (_collect_live_sessions live 분기).
        reg_ctype = str(body.get("content_type", "response")).strip() or "response"
        if reg_ctype not in ("response", "live"):
            self._send_json(400, {"error": f"unsupported content_type for register: {reg_ctype}"})
            return
        live_pid = body.get("pid")
        try:
            live_pid = int(live_pid) if live_pid is not None else None
        except (TypeError, ValueError):
            live_pid = None
        # Issue99: live 등록은 pid 필수 — pid 가 세션 식별(dedup)·liveness 권위 신호.
        #   pid 없으면 식별 불가 중복 카드·좀비 잔존이 발생 → 거부.
        if reg_ctype == "live" and live_pid is None:
            self._send_json(400, {"error": "live registration requires integer pid"})
            return
        live_label = str(body.get("label", "")).strip() or None  # tmux window/topic 등 카드 제목
        # Issue282: sid-sticky — 세션 중 cd 로 cwd 가 드리프트해도 최초 등록 프로젝트에
        #   고정. hook 이 세션 현재 cwd 를 보내므로 cd 후 heartbeat 가 다른 cwd_hash 로
        #   재등록돼 카드가 2장으로 갈라졌다. 동일 sid 가 이미 다른 hash 아래 존재하면
        #   그 프로젝트의 cwd 로 치환해 기존 (h, sid) key 를 재사용한다
        #   (sid 는 uuid4 — 프로젝트 간 우연 충돌 없음. projects[h] 덮어쓰기도 방지).
        if reg_ctype == "live":
            h_new = cwd_hash(cwd)
            h_prev = None
            with sessions_lock:
                for (h_old, s_old) in sessions.keys():
                    if s_old == sid and h_old != h_new:
                        h_prev = h_old
                        break
            if h_prev:
                with projects_lock:
                    p_old = projects.get(h_prev)
                prev_cwd = (p_old or {}).get("cwd", "")
                if prev_cwd:
                    log(f"POST /session/register — sid-sticky remap (Issue282): "
                        f"sid={sid} cwd {cwd} → {prev_cwd}")
                    cwd = prev_cwd
        h = cwd_hash(cwd)
        meta = project_meta(cwd)
        # 프로젝트 자동 등록 (기존 /register 동일 로직)
        inbox = f"{INBOX_ROOT}/{h}"
        os.makedirs(inbox, exist_ok=True)
        new_proj = False
        with projects_lock:
            existing = projects.get(h)
            if existing and existing.get("cwd") == cwd:
                token = existing["token"]
            else:
                token = uuid.uuid4().hex
                projects[h] = {
                    "cwd": cwd,
                    "token": token,
                    "name": meta["name"],
                    "color": meta["color"],
                    "registered_at": time.time(),
                }
                new_proj = True
        if new_proj:
            persist_tokens()
        # 세션 entry 보장
        now = time.time()
        with sessions_lock:
            entry = sessions.get((h, sid))
            if not entry:
                entry = {
                    "mode": "A",
                    "content_type": reg_ctype,
                    "content": "",
                    "capabilities": caps,
                    "created": now,
                    "updated": now,
                }
                sessions[(h, sid)] = entry
            else:
                # Issue336: 교체가 아니라 **병합**. 통째 교체하면 SessionStart 훅이 1회만
                #   싣는 신호(capabilities.editor="zed")가 이후 heartbeat(topic·model 훅,
                #   editor 미포함)에서 지워져 origin 이 terminal 로 강등된다.
                #   매 등록에서 재전송되는 source·kind·model·entrypoint 는 병합해도 최신값이 이긴다.
                merged = dict(entry.get("capabilities") or {})
                merged.update(caps or {})
                entry["capabilities"] = merged
                entry["updated"] = now  # heartbeat (live TTL 갱신)
                # Issue98: 명시 "live" 재등록만 content_type 승격 — dashboard 등 기존
                #   세션 타입은 보존 (response 기본값이 덮어쓰지 않도록).
                if reg_ctype == "live":
                    entry["content_type"] = "live"
            # Issue98: live 메타 기록 (pid·label) — register/heartbeat 마다 갱신.
            need_gc_meta = False
            if reg_ctype == "live":
                entry["live_pid"] = live_pid
                entry["live_label"] = live_label
                # Issue280: 컨테이너 메타는 pid 당 1회 캡처 (heartbeat 마다 ps/tmux 재실행 방지)
                gm = entry.get("gc_meta")
                need_gc_meta = not gm or gm.get("for_pid") != live_pid
        if need_gc_meta:
            # Issue280: subprocess 호출은 sessions_lock 밖에서 — 캡처 후 재획득 저장
            gm = _capture_gc_meta(live_pid)
            with sessions_lock:
                e2 = sessions.get((h, sid))
                if e2 is not None:
                    e2["gc_meta"] = gm
        persist_sessions()
        url = f"http://{HOST}:{PORT}/s/{h}/{sid}?token={token}"
        # Issue21: SSE subscriber 수 회신 → 클라이언트 hook 이 first_open 정확 판정
        # (marker 파일만으로는 탭이 사용자에 의해 닫힌 경우를 못 잡음)
        with sse_lock:
            subscribers = len(sse_subscribers.get((h, sid), []))
        log(f"POST /session/register — hash={h} sid={sid} subs={subscribers}")
        self._send_json(200, {
            "url": url,
            "token": token,
            "cwd_hash": h,
            "sid": sid,
            "mode": entry["mode"],
            "subscribers": subscribers,
        })

    def _handle_session_update(self, parsed):
        """POST /session/update?cwd=&sid=&token= body={content_type, content}.
        mode 판정 → sessions table 갱신 → 해당 (cwd_hash, sid) 채널 sse_broadcast."""
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        qs = parse_qs(parsed.query)
        sid = (qs.get("sid") or [""])[0]
        if not sid:
            self._send_json(400, {"error": "missing sid"})
            return
        body, err = self._read_json_body(max_bytes=4 * 1024 * 1024)  # 4 MiB
        if err:
            self._send_json(400, {"error": err})
            return
        ctype = body.get("content_type", "response")
        if ctype not in ("response", "form", "dashboard"):
            self._send_json(400, {"error": f"unknown content_type: {ctype}"})
            return
        content = body.get("content", "")
        if not isinstance(content, str):
            try:
                content = json.dumps(content, ensure_ascii=False)
            except Exception:
                self._send_json(400, {"error": "content not serializable"})
                return
        # Issue24 Phase 2: dashboard schema 검증 (?lenient=1 로 우회)
        if ctype == "dashboard":
            lenient = (qs.get("lenient") or ["0"])[0] in ("1", "true", "yes")
            if not lenient:
                verr = validate_dashboard(content)
                if verr:
                    self._send_json(400, {"error": verr})
                    return
        mode = determine_mode(ctype)
        h = cwd_hash(cwd)
        now = time.time()
        with sessions_lock:
            entry = sessions.get((h, sid))
            if not entry:
                entry = {
                    "mode": mode,
                    "content_type": ctype,
                    "content": content,
                    "capabilities": {},
                    "created": now,
                    "updated": now,
                }
                sessions[(h, sid)] = entry
            else:
                entry["mode"] = mode
                entry["content_type"] = ctype
                entry["content"] = content
                entry["updated"] = now
        persist_sessions()
        clients = sse_broadcast(h, "session_update", {"sid": sid, "mode": mode, "content_type": ctype}, sid=sid)
        log(f"POST /session/update — hash={h} sid={sid} mode={mode} ctype={ctype} clients={clients}")
        self._send_json(200, {"ok": True, "mode": mode, "clients": clients})

    def _dash_entry_for_sid(self, cwd_h, cwd, sid):
        """Issue229: DASH_REGISTRY 에 등록된 dash 중 (cwd_h, sid) 매칭 파일을 풀 파싱해
        sessions 엔트리 형태로 합성 반환. dashboard runner 는 dash.yaml 파일만 갱신하고
        /session/register 로 sessions dict 에 push 하지 않으므로(파일 기반·HTTP 없음),
        /s/{sid}/data 가 sessions 에서 못 찾는다. registry(디스크)에서 직접 읽어 메운다.
        반환: sessions entry 호환 dict(content_type=dashboard, content=full dash JSON) 또는 None."""
        if not sid:
            return None
        try:
            with registry_lock:
                dash_entries = load_registry(DASH_REGISTRY)
        except Exception:
            return None
        for e in dash_entries:
            if e.get("sid", "") != sid:
                continue
            ecwd = os.path.normpath(e.get("cwd", "") or "")
            if ecwd and cwd_hash(ecwd) != cwd_h:
                continue
            path = e.get("path", "")
            if not path:
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    raw = f.read()
                if path.endswith(".dash.json"):
                    data = json.loads(raw)
                else:
                    try:
                        import yaml  # type: ignore
                        data = yaml.safe_load(raw)
                    except ImportError:
                        data = self._parse_dash_yaml(raw)
                if not isinstance(data, dict):
                    return None
                st = os.stat(path)
                return {
                    "content_type": "dashboard",
                    # SPA reload() 는 mode 로 렌더 분기 — dashboard 는 "C"(renderDashboard).
                    #   "A" 면 raw content 를 그대로 innerHTML 덤프(JSON 문자열 노출). (Issue229)
                    "content": json.dumps(data, ensure_ascii=False),
                    "mode": "C",
                    "updated": st.st_mtime,
                    "capabilities": {},
                }
            except Exception as ex:
                log(f"_dash_entry_for_sid fail {path}: {ex}")
                return None
        return None

    def _handle_session_get(self, parsed):
        """GET /s/{cwd_hash}/{sid}?token=  → SPA shell HTML
        GET /s/{cwd_hash}/{sid}/data?token= → session JSON
        """
        path = parsed.path
        # path 패턴 파싱
        parts = path.strip("/").split("/")
        # ["s", cwd_hash, sid] 또는 ["s", cwd_hash, sid, "data"]
        if len(parts) < 3 or parts[0] != "s":
            self._send_json(404, {"error": "not found"})
            return
        cwd_h = parts[1]
        sid_raw = parts[2]
        # sid 안전화
        sid = "".join(c for c in sid_raw if c.isalnum() or c in "-_")
        if not sid or sid != sid_raw:
            self._send_json(400, {"error": "invalid sid"})
            return
        is_data = len(parts) >= 4 and parts[3] == "data"
        # Issue353_2 M2-b: /s/{h}/{sid}/mail?since= — 메일박스 pull
        is_mail = len(parts) >= 4 and parts[3] == "mail"
        # Issue353_2 M2-c: /s/{h}/{sid}/live — 라이브 셸(md-first 셸 재사용)
        is_live = len(parts) >= 4 and parts[3] == "live"
        # Issue736: 모르는 하위 경로는 토큰 검사 **전에** 404 — 종전엔 토큰 없으면 «invalid token»,
        #   있으면 세션 SPA 셸을 내서 원인(브라우저가 상대 링크를 `/s/{h}/{sid}/` 기준으로 푼 것)을 가렸다.
        if len(parts) >= 4 and parts[3] not in ("data", "mail", "live"):
            self._send_json(404, {"error": "unknown session subpath", "subpath": "/".join(parts[3:])[:200]})
            return
        # cwd_hash 로 cwd 회수
        with projects_lock:
            p = projects.get(cwd_h)
        if not p:
            self._send_json(404, {"error": "unknown cwd_hash"})
            return
        cwd = p.get("cwd", "")
        expected = p.get("token", "")
        token = get_token_param(parsed)
        if not token or not hmac.compare_digest(expected, token):
            self._send_json(401, {"error": "invalid token"})
            return
        if is_mail:
            self._handle_session_mail(parsed, cwd_h, sid, cwd)
            return
        if is_live:
            self._handle_session_live(parsed, cwd_h, sid, cwd, token, p)
            return
        if is_data:
            with sessions_lock:
                entry = sessions.get((cwd_h, sid))
            if not entry:
                # Issue229: 디스크 dashboard(runner 가 파일만 갱신, sessions 미push)는
                #   registry 에서 sid 매칭 dash 파일을 직접 읽어 serve (SPA "대기 중" 해소).
                entry = self._dash_entry_for_sid(cwd_h, cwd, sid)
            if not entry:
                # prj3#Issue737: 종료된 세션으로의 **직접 링크** — session_end 훅이 sessions 에서
                #   prune 한 뒤에도 fbot 보드(bot.session_id)·중요 칩·먼저 열어 둔 탭은 이 sid 를
                #   가리킨다. 종전 404 는 SPA 가 '❌ HTTP 404' 만 띄워 세션이 **끝났다는 사실**도
                #   디스크의 transcript 도 보이지 않았다(2026-09-27 21:18 prj13 fGoogleSheet 실측 —
                #   pm-do `-p` 몸체는 수 분 만에 끝나 봇 세션 링크는 거의 항상 이 상태로 열린다).
                #   transcript 가 남아 있으면 «세션 종료» 배너 + 기록으로 답한다. 없을 때만 404.
                ended = _session_ended_payload(cwd, sid)
                if ended:
                    self._send_json(200, ended)
                    return
                self._send_json(404, {"error": "session not registered"})
                return
            content_out = entry.get("content", "")
            # Issue63: dashboard detail — runner pid 가 죽었는데 status 가 terminal 이 아니면
            #   마지막 stale 데이터(running)를 그대로 렌더. served status 를 stopped 로 보정.
            if entry.get("content_type") == "dashboard":
                d_pid, d_status = _dash_runner_state(entry)
                if d_pid is not None and not _pid_alive(d_pid) \
                        and d_status not in ("done", "stopped"):
                    try:
                        d = json.loads(content_out)
                        d["status"] = "stopped"
                        d["_runner_dead"] = True
                        content_out = json.dumps(d, ensure_ascii=False)
                    except Exception:
                        pass
            ctype_out = entry.get("content_type", "response")
            mode_out = entry.get("mode", "A")
            # Issue219: 푸시된 렌더 content 가 비어 있으면(터미널 CLI 세션 등 — content_type
            #   "live") JSONL 대화 transcript 로 fallback. '대화 내용 보기' 충족.
            if not content_out:
                tr = _session_transcript_html(cwd, sid)
                if tr:
                    content_out = tr
                    ctype_out = "response"
                    mode_out = "A"
            gm = entry.get("gc_meta") or {}
            self._send_json(200, {
                "content_type": ctype_out,
                "content": content_out,
                "mode": mode_out,
                "updated": entry.get("updated", 0),
                "capabilities": entry.get("capabilities", {}),
                # Issue280: GC 버튼 활성 판정 — kill 대상 정보 보유 여부
                "can_gc": bool(entry.get("live_pid") or gm.get("shell_pid")
                               or gm.get("tmux_pane")),
            })
            return
        # SPA shell HTML serve
        try:
            import urllib.parse as _u
            cwd_q = _u.quote(cwd)
        except Exception:
            cwd_q = ""
        name = p.get("name", "session")
        color = p.get("color", "hsl(220,60%,45%)")
        title = f"{name} — session {sid}"
        html = (SESSION_SHELL_HTML
                .replace("{TITLE}", title)
                .replace("{NAME}", name)
                .replace("{COLOR}", color)
                .replace("{CWD_HASH}", cwd_h)
                .replace("{SID}", sid)
                .replace("{TOKEN}", token)
                .replace("{CWD_Q}", cwd_q)
                .replace("{PREVIEW}", "0"))
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _handle_live_url(self, parsed):
        """Issue356_1: `GET /live-url?cwd=&sid=` → 라이브 뷰 URL + 표시 모드.

        훅(prj3#Issue341)이 턴 시작에 라이브 뷰를 열려면 `cwd_hash`·token 이 필요한데,
        그것을 **훅이 `tokens.json` 을 직접 파싱해 얻게 하면 상태 파일 포맷에 결합**된다.
        포맷이 바뀌는 순간 훅이 조용히 깨지므로, 서버가 조립해 돌려준다.

        localhost trust(다른 로컬 endpoint 와 동일 등급) — 반환하는 token 은 그 프로젝트가
        이미 `/register` 로 발급받은 값이고, 이 응답이 새 권한을 만들지 않는다.

        응답: `{url, display, ready}` — `ready` 는 transcript 가 실제로 존재하는가다.
        훅은 `ready:false` 면 열지 않고 조용히 기존 경로로 간다(빈 뷰를 띄우지 않는다).
        """
        client_ip = self.client_address[0] if self.client_address else ""
        if not _ip_allowed(client_ip):
            self._send_json(403, {"error": "localhost only"})
            return
        qs = parse_qs(parsed.query)
        cwd = (qs.get("cwd") or [""])[0]
        sid = (qs.get("sid") or [""])[0]
        if not cwd or not sid:
            self._send_json(400, {"error": "cwd and sid required"})
            return
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", sid):
            self._send_json(400, {"error": "invalid sid"})
            return
        cwd = os.path.abspath(os.path.expanduser(cwd))
        h = cwd_hash(cwd)
        with projects_lock:
            p = projects.get(h)
        if not p:
            self._send_json(404, {"error": "project not registered"})
            return
        token = p.get("token", "")
        if not token:
            self._send_json(404, {"error": "project has no token"})
            return
        setting = _load_hub_setting()
        display, warn = render_gate.normalize_display(setting.get("render_display", "auto"))
        if warn:
            log(f"GET /live-url — {warn}", "WARNING")
        # 강등이 보고된 세션은 훅에게 archive 를 돌려준다(다음 턴부터 문서 경로)
        if display != "archive" and self._live_degraded(h, sid):
            display = "archive"
        ready = bool(_resolve_session_jsonl(cwd, sid))
        self._send_json(200, {
            "url": f"http://{HOST}:{PORT}/s/{h}/{sid}/live?token={token}",
            "display": display,
            "ready": ready,
        })

    @staticmethod
    def _live_route(url: str) -> dict:
        """Issue532: md-doc URL 을 열기 전에 «이 세션의 창»을 판정한다 — 세션당 창 하나.

        반환 `{action, url}`:
        * `skip` — 이 세션의 라이브 뷰가 폴링 중이다. 문서는 거기에 인라인으로 나타나므로
          새 탭을 열지 않는다
        * `open` + 라이브 URL — 라이브 표시 모드인데 창이 없다. 문서 탭 대신 세션 창을 연다
          (그 창이 문서를 인라인으로 보여준다)
        * `open` + 원래 URL — archive·강등·판정 불가. 현행 동작 그대로(fail-open)

        판정은 여기 한 곳이다. 훅 선오픈·LLM 지시문은 이 결과를 뒤집지 않는다.
        """
        keep = {"action": "open", "url": url}
        try:
            pu = urlparse(url)
            if pu.path != "/md-doc":
                return keep
            doc = (parse_qs(pu.query).get("path") or [""])[0]
            if not mailbox._HUB_DOC_RE.search(doc.replace(os.sep, "/")) or not os.path.isfile(doc):
                return keep
            with open(doc, encoding="utf-8", errors="replace") as f:
                meta, _ = md_shell.split_frontmatter(f.read(4096))
            sid = str(meta.get("sid") or "").strip()
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", sid):
                return keep
            display, _w = render_gate.normalize_display(
                _load_hub_setting().get("render_display", "auto"))
            if display == "archive":
                return keep
            # 세션 창의 주소는 세션이 등록된 프로젝트 기준이다. 메일박스가 있으면 그 키가
            #   정답이고, 없으면 문서의 nPTiR 루트(`_doc_work/` 앞)로 추정한다.
            h = next((k[0] for k in list(mailbox._boxes) if k[1] == sid), "")
            if not h:
                norm = doc.replace(os.sep, "/")
                h = cwd_hash(norm[:norm.index("/_doc_work/")])
            with Handler._live_degraded_lock:
                if (h, sid) in Handler._live_degraded_set:
                    return keep
            if mailbox.live_alive(sid):
                return {"action": "skip", "url": url}
            with projects_lock:
                p = dict(projects.get(h) or {})
            token = p.get("token", "")
            if not token or not _resolve_session_jsonl(p.get("cwd", ""), sid):
                return keep
            return {"action": "open", "url": f"http://{HOST}:{PORT}/s/{h}/{sid}/live?token={token}"}
        except Exception as e:
            log(f"_live_route fail-open: {e}", "WARNING")
            return keep

    # Issue356_1: 브라우저가 보고한 열화 강등 세션 (프로세스 메모리 — 재기동 시 초기화)
    _live_degraded_set = set()
    _live_degraded_lock = threading.Lock()

    def _live_degraded(self, cwd_h: str, sid: str) -> bool:
        with Handler._live_degraded_lock:
            return (cwd_h, sid) in Handler._live_degraded_set

    def _handle_session_degrade(self, parsed, cwd_h: str, sid: str):
        """Issue356_1: `POST /s/{h}/{sid}/degrade` — 브라우저의 열화 강등 통보.

        라이브 탭이 스스로 물러났다는 사실을 서버가 알아야 **다음 턴에 훅이 또
        라이브 뷰를 열지 않는다**. 모르면 매 턴 같은 열화를 반복한다.
        상태는 메모리에만 둔다 — 새로고침으로 회복 가능한 일시 상태이고, 서버가
        재기동되면 다시 시도해 보는 편이 맞다.
        """
        body, err = self._read_json_body()
        reason = (body or {}).get("reason", "") if not err else ""
        with Handler._live_degraded_lock:
            Handler._live_degraded_set.add((cwd_h, sid))
        log(f"POST /s/{cwd_h}/{sid}/degrade — 라이브 강등 보고: {reason}")
        self._send_json(200, {"status": "ok"})

    def _handle_session_mail(self, parsed, cwd_h: str, sid: str, cwd: str):
        """Issue353_2 M2-b: `GET /s/{h}/{sid}/mail?since=<seq>&epoch=<gen>&token=`.

        메일박스 pull 엔드포인트. 인가는 상위 라우트가 이미 마쳤다(세션 token 32hex
        + source-IP allowlist) — 라이브 뷰는 **새 인가 체계를 만들지 않는다**.

        응답 규약:
        * `304` — 신규 블록 없음. 무변경 poll 은 stat 1회 + 정수 비교로 끝나고
          파일을 읽지 않는다(폴링 비용 상한).
        * `205` — 세대 불일치·보유 범위 밖 커서. 클라가 DOM 을 비우고 재동기화한다.
        * `200` — `{epoch, max_seq, min_seq, turn_active, blocks:[…]}`
        """
        path = _resolve_session_jsonl(cwd, sid)
        if not path:
            self._send_json(404, {"error": "transcript not found"})
            return
        qs = parse_qs(parsed.query)
        try:
            since = int((qs.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        epoch = (qs.get("epoch") or [""])[0]
        # Issue357: TTL 지난 메일박스 정리 — 간격 내 호출은 비교 1회(전수 스캔 없음).
        #   별도 타이머를 두지 않는 이유는 메일박스가 **라이브 뷰를 볼 때만** 생기기 때문이다.
        mailbox.maybe_gc()
        box = mailbox.get_box(cwd_h, sid, path)
        # 변경이 있을 때만 파일을 읽는다 — 무변경 poll 은 여기서 stat 1회로 끝난다
        if box.changed():
            box.sync()
        status, payload = box.read_since(since, epoch)
        # Issue353_2 M2-d: 미응답 폼은 블록과 별개 축이다(응답되면 사라지는 상태) →
        #   증분이 아니라 **매 응답에 현재 상태**로 싣는다. 304 일 때도 폼 상태만 바뀔 수
        #   있으므로, 폼이 있으면 304 대신 200 으로 승격해 클라가 카드를 띄우게 한다.
        pending = self._pending_ask_form(cwd)
        if status == 304:
            if pending and pending.get("form_ts") != (qs.get("form") or [""])[0]:
                status = 200
                payload = {"epoch": box.epoch, "max_seq": box.max_seq,
                           "min_seq": box.min_seq, "turn_active": box.turn_active,
                           "blocks": []}
            else:
                self.send_response(304)
                self.send_header("X-Mail-Epoch", payload.get("epoch", ""))
                self.send_header("X-Mail-Max-Seq", str(payload.get("max_seq", 0)))
                self.end_headers()
                return
        if status == 200:
            payload["pending_form"] = pending
        self._send_json(status, payload)

    def _pending_ask_form(self, cwd: str):
        """Issue353_2 M2-d: 이 프로젝트의 미응답 b모드 폼 최신 1건 — 본체는 ask.py (Issue701 U7)."""
        return ask.pending_ask_form(cwd)

    def _handle_session_live(self, parsed, cwd_h: str, sid: str, cwd: str,
                             token: str, proj: dict):
        """Issue353_2 M2-c: `GET /s/{h}/{sid}/live?token=` — 라이브 뷰 셸.

        md-first 셸(`md_shell`)의 **같은 CSS·렌더 파이프라인**을 재사용한다 —
        셸이 2벌이면 스타일 드리프트가 서버 안에서 재발하기 때문이다(arch 셸 1벌 원칙).
        차이는 본문을 정적 md 로 채우는 대신 폴러가 메일박스에서 블록을 받아
        **완결 블록만 append** 한다는 점이다.
        """
        label = proj.get("name") or project_meta(cwd)["name"]
        title = _session_ai_title(cwd, sid) or f"라이브 세션 — {label}"
        nonce = md_shell.make_nonce()
        setting = _load_hub_setting()
        display, warn = render_gate.normalize_display(
            setting.get("render_display", "auto"))
        if warn:
            log(f"GET /s/{cwd_h}/{sid}/live — {warn}", "WARNING")
        _ed, _can = _session_face(sid)  # Issue542·771: 세션 버튼 표시 판정
        body = md_shell.render_live_shell(
            title, cwd, label, sid, cwd_h, token, nonce,
            editor=_ed, can_open=_can, issue_map_cwd=_issue_map_cwd_for(cwd),
            home=os.path.expanduser("~"),            # Issue736 — 텍스트 블록 링크 `~` 확장
            display=display,
            degrade={"nodes": setting.get("live_degrade_nodes", 12000),
                     "render_ms": setting.get("live_degrade_render_ms", 400),
                     "heap_pct": setting.get("live_degrade_heap_pct", 85)})
        body = _normalize_hub_header_css(body)
        body = _normalize_hub_body_css(body)
        body = _inject_before_body_end(body, CLOSE_SHIM)
        body = _inject_before_body_end(body, COPY_LINK_SHIM)
        body = _inject_before_body_end(body, HUB_LINK_SHIM)
        body = body.replace(b"<script>", b'<script nonce="' + nonce.encode("ascii") + b'">')
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", md_shell.csp_header(nonce))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_session_answer(self, parsed):
        """Issue18 Phase 2: POST /s/{cwd_hash}/{sid}/answer?token= — 본체는 ask.py (Issue701 U7)."""
        ask.handle_session_answer(self, parsed)

    def _handle_session_dismiss(self, parsed):
        """Issue132: POST /session/dismiss?cwd=&sid=&token= → live 카드 수동 제거.
        VSCode 가 세션 종료 후에도 claude 프로세스를 살려두면 _pid_alive 게이트가
        영원히 통과해 빈 live 카드가 잔존한다. 본 엔드포인트는 sessions entry 만
        제거(prune)하고 프로세스는 건드리지 않는다 (claude 오살 방지). dashboard
        runner 종료는 별도 /control(action=stop) 경로 — 여기선 등록 해제만."""
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        qs = parse_qs(parsed.query)
        sid_raw = (qs.get("sid") or [""])[0]
        sid = "".join(c for c in sid_raw if c.isalnum() or c in "-_")
        if not sid or sid != sid_raw:
            self._send_json(400, {"error": "missing or invalid sid"})
            return
        h = cwd_hash(cwd)
        with sessions_lock:
            pruned = sessions.pop((h, sid), None) is not None
        # Issue135: pop 만으론 살아있는 claude native 프로세스의 재등록(register/
        #   heartbeat)을 못 막아 카드가 부활한다 → tombstone 기록(TTL 내 collect 제외).
        #   pop 여부와 무관히 기록(이미 재등록된 직후일 수 있음).
        _live_dismiss_add(h, sid)
        if pruned:
            persist_sessions()
            log(f"POST /session/dismiss — pruned live session hash={h} sid={sid}")
        self._send_json(200, {"status": "ok" if pruned else "not_found",
                              "pruned": pruned, "cwd_hash": h, "sid": sid})

    def _handle_session_action(self, parsed):
        """Issue24 Phase 3: POST /s/{cwd_hash}/{sid}/action?token=
        body: {widget_index, widget_type, action_type, payload?, label?} → inbox action-{ts}.json.
        Claude polling 이 'action-' prefix 필터로 회수 가능. answer 파일과 분리."""
        parts = parsed.path.strip("/").split("/")
        if len(parts) != 4 or parts[0] != "s" or parts[3] != "action":
            self._send_json(404, {"error": "not found"})
            return
        cwd_h = parts[1]
        sid_raw = parts[2]
        sid = "".join(c for c in sid_raw if c.isalnum() or c in "-_")
        if not sid or sid != sid_raw:
            self._send_json(400, {"error": "invalid sid"})
            return
        with projects_lock:
            p = projects.get(cwd_h)
        if not p:
            self._send_json(404, {"error": "unknown cwd_hash"})
            return
        token = get_token_param(parsed)
        expected = p.get("token", "")
        if not token or not hmac.compare_digest(expected, token):
            self._send_json(401, {"error": "invalid token"})
            return
        body, err = self._read_json_body(max_bytes=256 * 1024)
        if err:
            self._send_json(400, {"error": err})
            return
        action_type = body.get("action_type")
        if action_type not in ("notify", "link", "control", "terminate"):
            self._send_json(400, {"error": f"invalid action_type: {action_type!r}"})
            return
        # Issue280: terminate = 세션 GC — 서버가 직접 kill 체인 실행
        if action_type == "terminate":
            self._handle_session_terminate(cwd_h, sid, body, p)
            return
        # link/control 은 클라이언트 측에서 처리, server 는 notify 인 경우에만 inbox 저장
        if action_type != "notify":
            self._send_json(200, {"ok": True, "note": "non-notify actions handled client-side"})
            return
        inbox = f"{INBOX_ROOT}/{cwd_h}/{sid}"
        os.makedirs(inbox, exist_ok=True)
        ts = int(time.time() * 1000)
        record = {
            "sid": sid,
            "ts": ts,
            "source": "session_action",
            "action_type": action_type,
            "widget_index": body.get("widget_index"),
            "widget_type": body.get("widget_type"),
            "label": body.get("label"),
            "payload": body.get("payload"),
        }
        out_path = f"{inbox}/action-{ts}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        log(f"POST /s/{cwd_h}/{sid}/action — saved {out_path}")
        self._send_json(200, {"ok": True, "path": out_path, "ts": ts})

    def _handle_session_terminate(self, cwd_h: str, sid: str, body: dict, proj: dict):
        """Issue280: 세션 GC — /s/{h}/{sid}/action action_type=terminate.
        kill 대상은 sessions entry 의 live_pid·gc_meta 만 (body pid 수신 금지).
        message 는 실전달 없이 레코드로만 저장 (향후 분석용).
        절차: plan → execute → 분석 로그(JSONL)+inbox 레코드 → tombstone·prune → SSE."""
        with sessions_lock:
            entry = sessions.get((cwd_h, sid))
            snap = dict(entry) if entry else None
        if not snap:
            self._send_json(404, {"error": "session not registered"})
            return
        steps = _gc_plan(snap)
        if not steps:
            self._send_json(409, {"error": "no GC target — live_pid/gc_meta 미등록 세션"})
            return
        message = str(body.get("message", "") or "")[:2000]
        stages = _gc_execute(steps)
        ok_any = any(s.get("ok") for s in stages)
        method = ("tmux-pane" if any(s["step"] == "tmux-kill-pane" and s.get("ok")
                                     for s in stages) else "signal")
        ts = int(time.time() * 1000)
        record = {
            "ts": ts, "cwd_hash": cwd_h, "sid": sid, "cwd": proj.get("cwd", ""),
            "live_pid": snap.get("live_pid"), "gc_meta": snap.get("gc_meta"),
            "method": method, "ok": ok_any, "stages": stages, "message": message,
            "client": self.client_address[0] if self.client_address else None,
        }
        # 분석용 GC 로그 (JSONL append — server.log 와 동일 STATE_DIR)
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(f"{STATE_DIR}/session-gc.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as ex:
            log(f"session-gc.jsonl append 실패: {ex}", "WARNING")
        # inbox terminate 레코드 — 세션이 아직 폴링 중이면 회수 가능 + 분석 원천
        try:
            inbox = f"{INBOX_ROOT}/{cwd_h}/{sid}"
            os.makedirs(inbox, exist_ok=True)
            with open(f"{inbox}/action-{ts}.json", "w", encoding="utf-8") as f:
                json.dump({"sid": sid, "ts": ts, "source": "session_action",
                           "action_type": "terminate", "message": message,
                           "method": method, "stages": stages},
                          f, ensure_ascii=False, indent=2)
        except Exception as ex:
            log(f"terminate inbox 레코드 실패: {ex}", "WARNING")
        # tombstone + prune — 활성 카드 즉시 소멸·heartbeat 재등록 부활 차단 (Issue135 재사용)
        with sessions_lock:
            pruned = sessions.pop((cwd_h, sid), None) is not None
        _live_dismiss_add(cwd_h, sid)
        if pruned:
            persist_sessions()
        sse_broadcast(cwd_h, "session_terminated", {"sid": sid, "method": method}, sid=sid)
        log(f"POST /s/{cwd_h}/{sid}/action terminate — ok={ok_any} method={method} "
            f"stages={len(stages)}")
        self._send_json(200, {"ok": ok_any, "method": method, "stages": stages, "ts": ts})

    def _handle_session_preview(self, parsed):
        """Issue29 Phase 6: POST /session/preview?cwd=&token= body={content_type, content}.
        sessions table 미반영, SSE 미전파. 응답: {ok, preview_url, ttl}.
        publish 전 dashboard/form/response 렌더 검증 채널."""
        cwd = get_cwd_param(parsed)
        token = get_token_param(parsed)
        if not validate(cwd, token):
            self._send_json(401, {"error": "invalid cwd or token"})
            return
        body, err = self._read_json_body(max_bytes=4 * 1024 * 1024)
        if err:
            self._send_json(400, {"error": err})
            return
        ctype = body.get("content_type", "response")
        if ctype not in ("response", "form", "dashboard"):
            self._send_json(400, {"error": f"unknown content_type: {ctype}"})
            return
        content = body.get("content", "")
        if not isinstance(content, str):
            try:
                content = json.dumps(content, ensure_ascii=False)
            except Exception:
                self._send_json(400, {"error": "content not serializable"})
                return
        if ctype == "dashboard":
            qs = parse_qs(parsed.query)
            lenient = (qs.get("lenient") or ["0"])[0] in ("1", "true", "yes")
            if not lenient:
                verr = validate_dashboard(content)
                if verr:
                    self._send_json(400, {"error": verr})
                    return
        mode = determine_mode(ctype)
        h = cwd_hash(cwd)
        # ephemeral preview id (URL-safe, non-guessable)
        pid = uuid.uuid4().hex[:16]
        now = time.time()
        with preview_lock:
            # GC expired entries
            for k in list(previews.keys()):
                if now - previews[k]["created"] > PREVIEW_TTL:
                    del previews[k]
            previews[pid] = {
                "cwd_hash": h,
                "content_type": ctype,
                "content": content,
                "mode": mode,
                "created": now,
            }
        log(f"POST /session/preview — hash={h} pid={pid} ctype={ctype} ttl={PREVIEW_TTL}")
        self._send_json(200, {
            "ok": True,
            "mode": mode,
            "preview_url": f"/preview/{h}/{pid}?token={token}",
            "ttl": PREVIEW_TTL,
        })

    def _handle_preview_get(self, parsed):
        """Issue29 Phase 6: GET /preview/{cwd_hash}/{pid}?token= → SPA shell HTML (PREVIEW=1).
        GET /preview/{cwd_hash}/{pid}/data?token= → preview JSON."""
        parts = parsed.path.strip("/").split("/")
        if len(parts) < 3 or parts[0] != "preview":
            self._send_json(404, {"error": "not found"})
            return
        cwd_h = parts[1]
        pid_raw = parts[2]
        pid = "".join(c for c in pid_raw if c.isalnum())
        if not pid or pid != pid_raw:
            self._send_json(400, {"error": "invalid preview id"})
            return
        is_data = len(parts) >= 4 and parts[3] == "data"
        with projects_lock:
            p = projects.get(cwd_h)
        if not p:
            self._send_json(404, {"error": "unknown cwd_hash"})
            return
        cwd = p.get("cwd", "")
        expected = p.get("token", "")
        token = get_token_param(parsed)
        if not token or not hmac.compare_digest(expected, token):
            self._send_json(401, {"error": "invalid token"})
            return
        now = time.time()
        with preview_lock:
            entry = previews.get(pid)
            if entry and now - entry["created"] > PREVIEW_TTL:
                del previews[pid]
                entry = None
        if not entry:
            self._send_json(404, {"error": "preview expired or not found"})
            return
        if entry.get("cwd_hash") != cwd_h:
            self._send_json(404, {"error": "preview cwd mismatch"})
            return
        if is_data:
            self._send_json(200, {
                "content_type": entry["content_type"],
                "content": entry["content"],
                "mode": entry["mode"],
                "updated": entry["created"],
                "capabilities": {},
                "preview": True,
            })
            return
        # PREVIEW SPA shell HTML
        try:
            import urllib.parse as _u
            cwd_q = _u.quote(cwd)
        except Exception:
            cwd_q = ""
        name = p.get("name", "session")
        color = p.get("color", "hsl(280,60%,45%)")
        title = f"PREVIEW — {name} ({pid})"
        html = (SESSION_SHELL_HTML
                .replace("{TITLE}", title)
                .replace("{NAME}", "🔍 PREVIEW: " + name)
                .replace("{COLOR}", color)
                .replace("{CWD_HASH}", cwd_h)
                .replace("{SID}", pid)
                .replace("{TOKEN}", token)
                .replace("{CWD_Q}", cwd_q)
                .replace("{PREVIEW}", "1"))
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


# HUB_HTML → hub_page_dash.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)


# SESSION_SHELL_HTML → hub_page_shell.py (Issue696 U0-a — 상수 모듈로 이동, 아래 import 로 재노출)


def cleanup(*_):
    log("SIGTERM/SIGINT — flushing tokens, removing pid")
    persist_tokens()
    persist_sessions()
    # Issue59: PID_FILE 내용이 자기 pid 일 때만 제거 — 살아있는 다른 서버의 pid 파일 파괴 방지
    try:
        with open(PID_FILE) as f:
            if int(f.read().strip()) == os.getpid():
                os.remove(PID_FILE)
    except Exception:
        pass
    sys.exit(0)


def already_running() -> int:
    """기존 PID 살아있으면 그 pid 반환, 아니면 0.

    ⚠️ 생존 판정은 `_pid_alive` 1지점에 맡긴다 (Issue437). 종전에는 여기서 `os.kill(pid, 0)`
       을 직접 불렀고, Windows 가 그것을 `OSError: [WinError 87]` 로 거절하는데 그 예외는
       아래 `except` 3종 어디에도 걸리지 않아 **main() 밖으로 전파돼 기동이 통째로 실패**했다.
       stale pid 파일이 있으면 hub 를 영영 못 띄우는 상태였고, 정리(os.remove)조차 못 했다."""
    if not os.path.exists(PID_FILE):
        return 0
    try:
        with open(PID_FILE) as f:
            old_pid = int(f.read().strip())
        if _pid_alive(old_pid):
            return old_pid
        raise ProcessLookupError(old_pid)  # 아래 정리 경로로 합류
    except (ValueError, ProcessLookupError, PermissionError, OSError):
        try:
            os.remove(PID_FILE)
        except Exception:
            pass
        return 0


class HubHTTPServer(ThreadingHTTPServer):
    """Issue513: listen backlog 를 커널 상한까지 올린 hub 전용 서버.

    `socketserver` 의 기본 `request_queue_size` 는 **5** 다. Firefox 는 호스트당 6 병렬
    연결을 열므로 탭 2개·주기 폴링만 겹쳐도 **정상 사용에서 5를 넘는다**. 넘는 순간
    커널이 SYN 을 드롭하고 브라우저는 TCP SYN 재전송 간격(1.06s·3.00s)만큼 멈춘 듯
    보인다 — 「/mq 에서 브라우저가 죽는다」로 보고된 증상의 실체다
    (실측: `SYN_RCVD` 가 정확히 5에서 정체 · `SYN_SENT` 6개가 밖에서 대기).

    ⚠️ **클래스 속성이어야 한다.** `socketserver` 는 생성자가 부르는
    `server_activate()` 에서 `self.socket.listen(self.request_queue_size)` 를 실행하므로,
    인스턴스를 만든 뒤 대입하면 listen 이 이미 끝나 반영되지 않는다.
    128 은 macOS `kern.ipc.somaxconn` 상한과 같다 — 더 올려도 커널이 깎는다.
    """

    request_queue_size = 128
    daemon_threads = True


def _bind_result_txt():
    """Issue522: 배너는 설정값(BIND_HOSTS)이 아니라 실제 성공 목록을 찍는다 — 부분 실패를
    숨기면 "3개 다 열렸다" 로 읽힌다. 배너 스레드는 bind 전에 뜨므로 결과를 기다린다."""
    BIND_DONE.wait(10)
    with BIND_STATE_LOCK:
        _b, _f = list(BOUND_HOSTS), sorted(BIND_FAILED)
    return f"{_b}:{PORT}" + (f" failed={_f}" if _f else "")


def _bind_all(hosts, port, handler, factory=None):
    """BIND_HOSTS 각 주소에 서버 1개씩 bind — 성공 [(host, server)] 반환 (Issue522).

    실패 주소는 BIND_FAILED 에, 성공 목록은 BOUND_HOSTS 에 싣고 BIND_DONE 을 세운다.
    main() 에서 추출한 것은 tdd playlist #10 이 실제 소켓으로 부분 실패를 재현하기 위해서다.
    """
    factory = factory or HubHTTPServer
    servers = []
    for _h in hosts:
        try:
            # Issue513: backlog·daemon_threads 는 HubHTTPServer 클래스 속성이 소유한다
            #           (생성 후 대입은 listen() 이 이미 끝나 늦다)
            _s = factory((_h, port), handler)
            servers.append((_h, _s))
        except OSError as e:
            sys.stderr.write(f"[hub] bind failed on {_h}:{port}: {e}\n")
            log(f"[hub] bind failed on {_h}:{port}: {e}")
            with BIND_STATE_LOCK:
                BIND_FAILED[_h] = str(e)
    with BIND_STATE_LOCK:
        BOUND_HOSTS[:] = [h for h, _ in servers]
    BIND_DONE.set()
    return servers


def _bind_retry_loop(port, handler, interval=10, max_tries=30, factory=None, sleep=time.sleep):
    """Issue522: 실패 주소 재시도 self-heal. 부팅 직후 tailscale utun 주소가 아직 할당 전이라
    EADDRNOTAVAIL(49) 로 빠지던 것을 기동 순서와 무관하게 복구한다(IP 재할당에도 동일).
    전부 실패 시 main() 의 sys.exit(2) 경로는 그대로 — 재시도는 «일부라도 열린» 서버에서만 돈다."""
    factory = factory or HubHTTPServer
    for _n in range(1, max_tries + 1):
        sleep(interval)
        with BIND_STATE_LOCK:
            _pending = list(BIND_FAILED)
        if not _pending:
            return
        for _h in _pending:
            try:
                _s = factory((_h, port), handler)
            except OSError as e:
                with BIND_STATE_LOCK:
                    BIND_FAILED[_h] = str(e)
                continue
            with BIND_STATE_LOCK:
                BIND_FAILED.pop(_h, None)
                BOUND_HOSTS.append(_h)
            threading.Thread(target=_s.serve_forever, name=f"serve-{_h}",
                             daemon=True).start()
            log(f"[hub] bind recovered on {_h}:{port} (retry {_n}/{max_tries})")
            sys.stderr.write(f"[hub] bind recovered on {_h}:{port} (retry {_n})\n")
    with BIND_STATE_LOCK:
        _left = dict(BIND_FAILED)
    if _left:
        log(f"[hub] bind retry 포기 — {max_tries}회 소진, 미복구 {_left}")
        sys.stderr.write(f"[hub] bind retry gave up — still failed: {sorted(_left)}\n")


def main():
    # Issue446: 셸이 상태 경로를 **물어보는** 창구. 셸이 스스로 계산하면 다시 갈라진다.
    #   서버 기동보다 앞이라 hub 가 떠 있지 않아도 답한다. 출력은 슬래시 정규화 —
    #   MSYS 셸이 백슬래시 경로를 이스케이프로 먹는 것을 피한다.
    if "--print-state-dir" in sys.argv:
        print(STATE_DIR.replace("\\", "/"))
        return
    if "--print-tmp-root" in sys.argv:
        print(TMP_OUT_DIR.replace("\\", "/"))
        return

    _migrate_legacy_state()  # Issue446 ⓒ — 구 경로 상태 파일을 잃지 않는다
    os.makedirs(STATE_DIR, exist_ok=True)
    os.makedirs(INBOX_ROOT, exist_ok=True)

    pid = already_running()
    if pid:
        sys.stderr.write(f"[hub] already running (pid={pid}, port={PORT}). Use stop first.\n")
        sys.exit(1)

    load_tokens()
    load_sessions()  # Issue17 Phase 1
    load_pids()      # Issue63: runner PID 등록분 복원 (재시작 후 /control 복구)
    load_feed()      # Issue42: hook 활동 피드 복원

    # Issue141: env 미설정 시 hub_setting.yml bind_host 적용 (env > yml > 기본).
    # bind_host 는 스칼라 또는 리스트 — 리스트면 각 주소에 개별 bind(멀티소켓).
    global HOST, ALLOW_ALL, BIND_HOSTS, ALLOWLIST_READY
    if _HOST_ENV is not None:
        BIND_HOSTS = [_HOST_ENV.strip()]
    else:
        _bh = _load_hub_setting().get("bind_host")
        if isinstance(_bh, list):
            BIND_HOSTS = [h.strip() for h in _bh if h and h.strip()] or ["127.0.0.1"]
        else:
            BIND_HOSTS = [(_bh or "127.0.0.1").strip() or "127.0.0.1"]
    # 순서 보존 dedup
    _seen = set()
    BIND_HOSTS = [h for h in BIND_HOSTS if not (h in _seen or _seen.add(h))]
    HOST = BIND_HOSTS[0]  # primary — self-ip·pid·로그·advertise fallback 기준
    # 개방 모드 = bind 주소 중 하나라도 비루프백 (멀티 bind 일반화).
    _open_mode = any(h not in LOOPBACK_IPS for h in BIND_HOSTS)

    # Issue379: 수신 이름 게이트 산출. 순수 문자열 조립(DNS 불요)이라 bind 이전에 동기 실행해도
    # 다운타임 증가 0 — allowlist(Issue200/332) 처럼 백그라운드로 미룰 이유가 없다.
    global KNOWN_HOSTS, HOST_GATE
    HOST_GATE = bool(_load_hub_setting().get("host_gate", True))
    KNOWN_HOSTS = _build_known_hosts()
    if HOST_GATE and KNOWN_HOSTS:
        log(f"[hostgate] 활성 — KNOWN={sorted(KNOWN_HOSTS)} (IP 리터럴 Host 는 항상 통과)")
    else:
        _why = "host_gate=false" if not HOST_GATE else "known 집합 공집합"
        log(f"[hostgate] 비활성({_why}) — 모든 Host 헤더 허용(종전 동작)")

    # allow_server_list 분리: source-IP 게이트는 bind_host 와 독립 토글.
    # 기본 True = Servers.md(check=O) 화이트리스트 + self 허용.
    # False = bind_host(self) 만 허용 — 외부 source IP 전부 차단(가장 보수적).
    _allow_server_list = bool(_load_hub_setting().get("allow_server_list", True))

    def _resolve_self_ips() -> set:
        """bind IP + 로컬 인터페이스 IP 집합 (루프백 제외). self 항상 허용용.
        Servers.md 의 자기 호스트가 공개 도메인으로 resolve 되면 LAN self IP 와
        불일치하여 로컬 브라우저·hook 이 403 당하던 문제도 함께 차단.
        BIND_HOSTS 전체를 seed 해 모든 bind 인터페이스(예: tailscale IP)를 self 로 인식 —
        advertise_host(tailscale MagicDNS)로 열린 로컬 iframe 이 자기 tailscale IP 로
        도달할 때 allowlist 미포함으로 403 당하던 문제 차단(자기 자신은 항상 self)."""
        _ips = set(BIND_HOSTS)
        try:
            _ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
        except (socket.gaierror, OSError):
            pass
        try:
            _probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            _probe.connect(("192.168.255.255", 1))  # 라우팅만, 패킷 미전송
            _ips.add(_probe.getsockname()[0])
            _probe.close()
        except OSError:
            pass
        return {ip for ip in _ips if ip and ip not in LOOPBACK_IPS}

    # Issue200: allowlist 적재(DNS resolve 포함)를 bind 와 분리하여 백그라운드 데몬
    # 스레드로 지연 실행. 개방 모드의 Servers.md gethostbyname / self gethostbyname_ex 는
    # 호스트당 DNS 타임아웃(~5s) 까지 동기 블로킹 가능 → 그동안 bind 가 지연되어 재시작
    # 다운타임을 유발했다. bind 는 BIND_HOSTS(스칼라 IP/호스트, DNS 불요)만 쓰므로 allowlist
    # 적재를 미뤄도 bind 시각에 영향 없음.
    #
    # Issue332: 위 주석의 "루프백은 항상 허용 → 로컬 무영향" 전제는 tailnet 호스트명
    # (advertise_host MagicDNS)으로 자기 자신을 열 때 깨진다 — 소스 IP 가 루프백이 아니라
    # 자기 tailscale IP 라 적재 완료 전 창에서 403 당한다. 따라서 DNS resolve 가 필요 없는
    # 항목(BIND_HOSTS self IP + hub_setting.yml inline allow_list IP/CIDR)은 bind 이전에
    # 동기 적재한다(다운타임 증가 0). resolve 가 필요한 Servers.md·로컬 인터페이스 조회만
    # 백그라운드에 남긴다. 그래도 남는 창은 ALLOWLIST_READY 플래그로 503 처리.
    def _populate_allowlist_sync():
        """DNS 불요 항목만 즉시 적재 — bind 전 호출. 실패 없음(순수 파싱)."""
        if not _open_mode:
            return
        # bind 주소 자체는 항상 self → 리터럴 IP 만 즉시 허용(호스트명은 백그라운드 resolve).
        _bind_ips = set()
        for _h in BIND_HOSTS:
            if _h in LOOPBACK_IPS:
                continue
            try:
                ipaddress.ip_address(_h)
            except ValueError:
                continue  # 호스트명 — resolve 필요, 백그라운드에서 처리
            _bind_ips.add(_h)
        ALLOWED_IPS.update(_bind_ips)
        SELF_IPS.update(_bind_ips)  # Issue721
        # inline allow_list (IP/CIDR) — yml 파싱만, resolve 불요.
        _inline = _load_hub_setting().get("allow_list") or []
        _added_ips, _added_nets = [], []
        for item in _inline:
            if "/" in item:
                try:
                    ALLOWED_NETS.append(ipaddress.ip_network(item, strict=False))
                    _added_nets.append(item)
                except ValueError as e:
                    log(f"[allowlist] inline allow_list CIDR 파싱 실패 skip — {item}: {e}")
            else:
                try:
                    ipaddress.ip_address(item)  # IP 검증(호스트명 미지원)
                    ALLOWED_IPS.add(item)
                    _added_ips.append(item)
                except ValueError:
                    log(f"[allowlist] inline allow_list 항목 무시(IP/CIDR 아님) — {item}")
        log(f"[allowlist] 동기 선적재(Issue332) — bind self IP {sorted(_bind_ips)}, "
            f"inline IP {_added_ips}, inline CIDR {_added_nets}")

    def _populate_allowlist():
        # 비루프백 bind + allow_server_list=false → bind_host(self) 만 허용.
        # Servers.md 미적재. 외부 source IP 는 _ip_allowed 게이트에서 전부 403.
        if _open_mode and not _allow_server_list:
            _self_ips = _resolve_self_ips()
            ALLOWED_IPS.update(_self_ips)
            SELF_IPS.update(_self_ips)  # Issue721
            log(f"[allowlist] bind_host 전용 — bind={BIND_HOSTS}, allow_server_list=false → "
                f"self 허용 {sorted(_self_ips)} (+루프백), 외부 source IP 전부 차단")
            sys.stderr.write(
                f"[hub] bind_host 전용 모드 — bind={_bind_result_txt()}, "
                f"allow_server_list=false → self+루프백만 허용\n")

        # 개방 모드(비루프백 bind + allow_server_list=true)에서만 Servers.md allowlist 적재.
        # 기본 127.0.0.1 이면 빈 set 유지 → 루프백만 통과(기존 동작 그대로).
        if _open_mode and _allow_server_list:
            _ips, _nets = _load_server_allowlist()
            ALLOWED_IPS.update(_ips)
            ALLOWED_NETS.extend(_nets)
            # 자기 자신은 항상 허용 — bind IP + 로컬 인터페이스 IP 자동 추가.
            _self_ips = _resolve_self_ips()
            ALLOWED_IPS.update(_self_ips)
            SELF_IPS.update(_self_ips)  # Issue721
            log(f"[allowlist] self 자동 허용 — {sorted(_self_ips)}")
            log(f"[allowlist] 개방 모드 — bind={BIND_HOSTS}, 허용 IP {len(ALLOWED_IPS)}개: "
                f"{sorted(ALLOWED_IPS)}, CIDR {len(ALLOWED_NETS)}개: "
                f"{[str(n) for n in ALLOWED_NETS]} (+루프백)")
            sys.stderr.write(
                f"[hub] ⚠️ 외부 개방 모드 — bind={_bind_result_txt()}, "
                f"allowlist {len(ALLOWED_IPS)} hosts + {len(ALLOWED_NETS)} CIDR (+loopback)\n")

        # Issue332: inline allow_list 는 _populate_allowlist_sync() 로 이관(bind 전 동기 적재).

    # 개방 모드에서만 백그라운드 적재 스레드 가동(루프백 전용 기본 모드는 적재 불요 → no-op).
    if _open_mode:
        _populate_allowlist_sync()  # DNS 불요 항목 — bind 전 동기 (Issue332)
        ALLOWLIST_READY = False     # resolve 항목 적재 완료 전까지 비허용 판정 = 503

        def _populate_allowlist_bg():
            global ALLOWLIST_READY
            try:
                _populate_allowlist()
            finally:
                ALLOWLIST_READY = True
                log("[allowlist] 적재 완료 — ALLOWLIST_READY=True (Issue332)")

        threading.Thread(target=_populate_allowlist_bg, name="allowlist-populate",
                         daemon=True).start()

    # Issue331: zed orphan live 세션 주기 리퍼 (브리지 사망 즉시 + idle TTL)
    # prj1#Issue551 — 조직 스냅샷 예열: 첫 요청이 콜드 계산(정체 시 수십 초)을 떠안지 않게 배경 1회
    threading.Thread(target=lambda: _fbot_org_seats(None), name="org-seats-warm", daemon=True).start()
    threading.Thread(target=_orphan_reaper_loop, name="orphan-reaper",
                     daemon=True).start()

    # Issue59: bind 를 PID_FILE 기록보다 먼저 수행 — bind 실패 시 PID_FILE 미생성·미삭제.
    #          (실패 경로의 cleanup 이 살아있는 다른 서버의 pid 파일을 지우던 버그 차단)
    # 멀티 bind: BIND_HOSTS 의 각 주소에 ThreadingHTTPServer 1개. 첫 성공 전 전부 실패 시 종료.
    servers = _bind_all(BIND_HOSTS, PORT, Handler)
    if not servers:
        sys.stderr.write(f"[hub] all binds failed on port {PORT} — exiting\n")
        sys.exit(2)

    # Issue522: 실패 주소 재시도 self-heal. 부팅 직후 tailscale utun 주소가 아직 할당 전이라
    #   EADDRNOTAVAIL(49) 로 빠지던 것을 기동 순서와 무관하게 복구한다(IP 재할당에도 동일).
    #   전부 실패 시 위 sys.exit(2) 경로는 그대로 — 재시도는 «일부라도 열린» 서버에서만 돈다.
    if BIND_FAILED:
        threading.Thread(target=_bind_retry_loop, args=(PORT, Handler), name="bind-retry",
                         daemon=True).start()

    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    signal.signal(signal.SIGTERM, cleanup)
    signal.signal(signal.SIGINT, cleanup)

    _bound = [h for h, _ in servers]
    log(f"started on http://{_bound}:{PORT} (pid={os.getpid()}, projects_restored={len(projects)})")

    # 2번째 이후 bind 는 데몬 스레드에서 serve, 첫 번째는 메인 스레드에서 blocking.
    for _h, _s in servers[1:]:
        threading.Thread(target=_s.serve_forever, name=f"serve-{_h}", daemon=True).start()
    try:
        servers[0][1].serve_forever()
    except KeyboardInterrupt:
        cleanup()


if __name__ == "__main__":
    main()
