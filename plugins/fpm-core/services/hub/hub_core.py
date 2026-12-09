"""hub 코어 — 상태 컨테이너·락·로그·SSE 발행·요청 헬퍼·피드 홀더 (Issue698 C0 · 설계 hub-server-modules.md 2.2 U12-선행 hub_core).

server.py 에서 떼어낸 «모든 군집이 의존하는 바닥» 이다. 방향 규칙(설계 2.1 2항): 이 모듈은 server·다른 hub 모듈을 import 하지 않는다
(stdlib 만) — 하위가 상위를 import 하면 순환이다. server 는 이 모듈의 이름을 **같은 이름으로 재노출**한다(`from hub_core import …`).

불변 조건(R1·R2):
  * 변경 가능 컨테이너(projects·sessions·pids·sse_subscribers + 각 락)는 객체가 하나다. server.projects 와 hub_core.projects 는 같은 dict —
    테스트의 `server.projects.clear()`·`server.projects[k] = v` 가 그대로 유효하다. **재바인딩(`server.projects = {}`)은 효과가 없다** — 하지 말 것.
  * 재바인딩되던 전역 2종은 홀더 객체로 바꿨다 — `_LOG_THRESHOLD` → `log_state.threshold`, `feed_buffer` → `feed_state.buffer`.
    server 쪽 `server._LOG_THRESHOLD`·`server.feed_buffer` 는 모듈 `__getattr__` 로 홀더의 **현재 값**을 읽어 준다(읽기 전용 호환).
  * 로그 파일 경로(`log_state.file`)는 server 가 `LOG_FILE` 을 정하는 자리에서 한 번 세운다 — 종전 `LOG_FILE` 도 import 시 1회 계산이었다.
"""

import hashlib
import hmac
import json
import os
import sys
import threading
import time
from collections import deque
from urllib.parse import parse_qs, unquote

# ── 저장소 루트 단일 출처 (Issue699) ────────────────────────────────────────────────────────────
# hub 디렉토리(services/hub) 기준 3단계 위 — server.REPO_ROOT 가 이 값으로 정의되고, 분리된 모듈이 import 시점에 만드는 경로 상수
# (hub_setting.yml·editor.yml·이슈맵 생성기 후보)도 같은 값에서 유도한다. **import 시점 값**이다 — 테스트가 바꾸는 `server.REPO_ROOT`
# 패치는 server 안 읽기에만 닿고, 분리 모듈의 함수는 이 상수를 호출 시점에 읽지 않는다(호출 시점에 필요하면 인자로 받는다).
HUB_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ── hub 상태 파일 폴더 단일 판정 (Issue714) ─────────────────────────────────────────────────────
# htm-registry·dash-registry·tombstone·hook-feed·ask-pending 이 사는 곳. 운영은 `<repo>/data/hub`(종전과 같은 값).
# FPM_TMP_ROOT 로 격리 기동하면 그 아래 `hub-data/` — 종전엔 `_tmp_root()` 만 override 되고 이 폴더는 실행 위치 기준이라
# 번들 경로로 띄운 격리 hub 가 `plugins/fpm-core/data/hub/htm-registry.json` 을 만들어 작업트리를 오염시켰다.
# server.DATA_HUB_DIR·ask.ASK_PENDING 이 이 함수 하나에서 유도한다(각자 계산하면 다시 갈라진다).
def hub_data_dir() -> str:
    override = os.environ.get("FPM_TMP_ROOT", "").strip()
    if override:
        return os.path.join(override, "hub-data")
    return os.path.join(HUB_REPO_ROOT, "data", "hub")

# ── 상태 컨테이너 + 락 (원문: server.py「메모리 상태」·pids·sessions 블록) ──────────────
projects_lock = threading.Lock()
projects = {}  # cwd_hash -> {"cwd": str, "token": str, "name": str, "color": str, "registered_at": float}

sse_lock = threading.Lock()
# Issue17 Phase 1: 채널 모델 확장 — key = (cwd_hash, sid)
# sid="" 는 기존 /events?cwd=&token= 호출자 (backward-compat 채널)
sse_subscribers = {}  # (cwd_hash, sid) -> [wfile, wfile, ...]

pids_lock = threading.Lock()
pids = {}  # cwd_hash -> set[int]  (Issue16: stop 제어 대상으로 등록된 runner PIDs)

# Issue17 Phase 1: 세션 상태 모델
sessions_lock = threading.Lock()
sessions = {}  # (cwd_hash, sid) -> {mode, content_type, content, capabilities, created, updated}

# ── 활동 피드 락 + 홀더 ─────────────────────────────────────────────────────────────
# Issue42: hook 이벤트 활동 피드 — in-memory deque(newest-first). feed_limit 변경 시 deque 를 **재생성**해야 해서(maxlen 은 읽기 전용)
#   종전엔 모듈 전역 `feed_buffer` 를 재바인딩했다. 모듈 경계를 넘으면 `from m import feed_buffer` 복사본이 낡으므로 홀더 속성으로 바꾼다.
feed_lock = threading.Lock()


class FeedState:
    """feed_buffer(deque) 홀더 — `.buffer` 를 재할당해도 읽는 쪽이 항상 현재 deque 를 본다."""

    def __init__(self):
        self.buffer: deque = deque()


feed_state = FeedState()


# Issue258: 레벨 로깅 (prj15 fSnippet Logger 모델). hub_setting.yml `log_level` 이 임계값 결정.
#   config 값 미만 레벨은 파일·stderr 양쪽 억제. 기본 INFO — VERBOSE/DEBUG 는 필요 시 config 로 개방.
#   Chrome AX 크래시(Issue237/258)처럼 hub 코드로 못 잡는 크래시의 "직전 이벤트 타임라인"을
#   서버측에서 상관 분석하기 위한 진단 인프라. crank log_level→VERBOSE 하면 렌더·SSE·탭 브레드크럼 노출.
LOG_LEVELS = {"VERBOSE": 0, "DEBUG": 1, "INFO": 2, "WARNING": 3, "ERROR": 4, "CRITICAL": 5}
LOG_EMOJI = {"VERBOSE": "💬", "DEBUG": "🐛", "INFO": "ℹ️", "WARNING": "⚠️", "ERROR": "❌", "CRITICAL": "🚨"}


class LogState:
    """로그 임계값·파일 홀더 — `_apply_log_level` 이 threshold 를 바꾼다(종전 모듈 전역 `_LOG_THRESHOLD` 재바인딩)."""

    def __init__(self):
        self.threshold = 2   # INFO 기본. _load_hub_setting() 이 log_level 파싱 시 갱신(_apply_log_level).
        self.file = None     # server 가 STATE_DIR 확정 뒤 LOG_FILE 로 세운다. None 이면 파일 쓰기만 건너뛴다(open 실패는 아래 except 가 삼킨다).


log_state = LogState()




def log(msg: str, level: str = "INFO") -> None:
    lv = LOG_LEVELS.get(level.upper(), 2)
    if lv < log_state.threshold:
        return
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {LOG_EMOJI.get(level.upper(), '')} [{level.upper()}] {msg}\n"
    sys.stderr.write(line)
    try:
        with open(log_state.file, "a") as f:
            f.write(line)
    except Exception:
        pass



def cwd_hash(cwd: str) -> str:
    return hashlib.md5(cwd.encode("utf-8")).hexdigest()[:8]


# ── 요청 헬퍼 (원문: server.py validate·get_*_param) ────────────────────────────────────
def validate(cwd: str, token: str) -> bool:
    if not cwd or not token:
        return False
    h = cwd_hash(cwd)
    with projects_lock:
        p = projects.get(h)
    if not p:
        return False
    return hmac.compare_digest(p.get("token", ""), token)


def get_cwd_param(parsed) -> str:
    qs = parse_qs(parsed.query)
    raw = (qs.get("cwd") or [""])[0]
    return unquote(raw) if raw else ""


def get_token_param(parsed) -> str:
    qs = parse_qs(parsed.query)
    return (qs.get("token") or [""])[0]


# ── 민감 경로 판정 (원문: server.py「Issue393」블록 — 순수 함수) ──────────────────────────
# Issue393: /data·/view 가 cwd 하위 자격증명을 내주던 구멍.
#   확장자 allowlist(.json/.yaml/.yml)만으로는 부족했다 — cwd 가 `~/.claude` 인 등록에서
#   `~/.claude/.credentials.json`(Claude OAuth)이 "cwd 하위 + .json" 이라는 이유로 통과해
#   정상 토큰에 200 을 반환했다(2026-08-16 실측). 파일권한 0600 이 HTTP 로 우회된 것이다.
#   토큰은 cwd 단위 장수명 고정값(Issue392 판정)이라, 토큰 1건 유출이 곧 상위 자격증명
#   열람으로 사다리를 놓는다.
_SENSITIVE_BASENAMES = frozenset({"credentials.json", "id_rsa", "id_ed25519"})
_SENSITIVE_SUFFIXES = (".key", ".pem", ".p12", ".pfx")


def path_is_sensitive(abs_path: str) -> bool:
    """렌더·데이터 serve 가 읽으면 안 되는 파일인가.

    **dotfile 을 통째로 막는다** — 렌더가 dotfile 을 읽을 정당한 사유가 없고,
    자격증명 파일명을 일일이 열거하는 블랙리스트는 새 파일이 생길 때마다 뒤처진다.
    dotfile 차단이 1차이고 아래 이름·확장자 목록은 보조다.

    ⚠️ 판정 기준은 **basename** 이다. `<name>.dash.json`(dashboard 인라인 렌더)처럼
    이름 *안에* 점이 있는 것은 dotfile 이 아니므로 그대로 통과한다 — 실제 산출물이
    전부 이 형태라 기존 렌더는 영향받지 않는다.
    """
    base = os.path.basename(abs_path)
    if base.startswith("."):
        return True
    if base in _SENSITIVE_BASENAMES:
        return True
    return base.endswith(_SENSITIVE_SUFFIXES)


# ── 레지스트리 프리미티브 (원문: server.py registry_lock·load_registry·save_registry — Issue701 U7) ──
# data/hub/*.json 레지스트리(문서·ask-pending·세션 등)의 쓰기 락과 원자적 로드/저장. 락 객체는 하나 — server 가 같은 객체로 재노출한다.
registry_lock = threading.Lock()


def load_registry(path: str) -> list:
    """data/hub/*.json 레지스트리 로드. 파일 부재·JSON 파손 시 빈 리스트 반환."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_registry(path: str, entries: list) -> None:
    """레지스트리 원자적 저장 (tmp 파일 → os.replace). data/hub/ 부재 시 생성."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ── SSE 발행 (원문: server.py sse_broadcast) ────────────────────────────────────────────
def sse_broadcast(cwd_h: str, event: str, data: dict, sid=None) -> int:
    """SSE push.
    Issue17 Phase 1: sid 인자 추가.
      - sid=None: 해당 cwd의 모든 채널(모든 sid + backward-compat 빈 sid) push
      - sid=<str>: (cwd_h, sid) 정확 채널만 push
    """
    msg = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")
    sent = 0
    dead = []
    with sse_lock:
        if sid is None:
            targets = [(k, v) for k, v in sse_subscribers.items() if k[0] == cwd_h]
        else:
            targets = [((cwd_h, sid), sse_subscribers.get((cwd_h, sid), []))]
        for key, subs in targets:
            for wfile in subs:
                try:
                    wfile.write(msg)
                    wfile.flush()
                    sent += 1
                except Exception:
                    dead.append((key, wfile))
        for key, w in dead:
            subs = sse_subscribers.get(key, [])
            if w in subs:
                subs.remove(w)
    return sent
