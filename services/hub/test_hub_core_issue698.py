#!/usr/bin/env python3
# test_hub_core_issue698.py — hub_core 추출 회귀 테스트 (Issue698 C0 · 설계 hub-server-modules.md 2.2/3.4)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. server 재노출 — 컨테이너·락은 hub_core 와 **같은 객체**(변경 패치 유효)
#   B. 로그 임계값 홀더 — _apply_log_level 이 log_state.threshold 를 바꾸고 log() 가 그 값을 읽는다 (server._LOG_THRESHOLD 읽기 호환)
#   C. 피드 홀더 — _feed_buffer_synced 가 deque 를 재생성해도 server.feed_buffer 가 현재 deque (낡은 복사본 아님)
#   D. sse_broadcast — hub_core 의 컨테이너를 server.sse_subscribers 로 접근해도 발행된다
#   E. 요청 헬퍼 — validate/get_*_param/path_is_sensitive 동작 보존
#
# 실행: python3 services/hub/test_hub_core_issue698.py   (운영 로그 무접촉: FPM_TMP_ROOT 격리)
import io
import os
import sys
import tempfile
from urllib.parse import urlparse

_TMP = tempfile.mkdtemp(prefix="hub-core-test.")
os.environ["FPM_TMP_ROOT"] = _TMP
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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
for nm in ("projects", "projects_lock", "sessions", "sessions_lock", "pids", "pids_lock",
           "sse_subscribers", "sse_lock", "feed_lock", "feed_state", "log_state"):
    check(f"A {nm}: server 와 hub_core 가 같은 객체", getattr(server, nm) is getattr(hub_core, nm))
for nm in ("log", "cwd_hash", "sse_broadcast", "validate", "get_cwd_param", "get_token_param", "path_is_sensitive"):
    check(f"A {nm}: 같은 함수", getattr(server, nm) is getattr(hub_core, nm))
server.projects.clear()
server.projects["h1"] = {"cwd": "/x", "token": "t"}
check("A server.projects 변경이 hub_core.projects 에 보인다", hub_core.projects.get("h1", {}).get("token") == "t")
server.projects.clear()
check("A 로그 파일이 격리 루트 안", str(server.log_state.file).startswith(_TMP))

# B. 로그 임계값
check("B 기본 임계값 INFO(2) — server._LOG_THRESHOLD 읽기 호환", server._LOG_THRESHOLD == 2 == server.log_state.threshold)
server._apply_log_level({"log_level": "ERROR"})
check("B _apply_log_level(ERROR) → 홀더 4", server.log_state.threshold == 4 and server._LOG_THRESHOLD == 4)
_old = sys.stderr
sys.stderr = io.StringIO()
server.log("hidden-info", "INFO")
server.log("shown-error", "ERROR")
_out = sys.stderr.getvalue()
sys.stderr = _old
check("B 임계값 미만(INFO)은 억제, 이상(ERROR)은 출력", "hidden-info" not in _out and "shown-error" in _out)
server._apply_log_level({"log_level": "verbose"})
check("B VERBOSE → 0", server.log_state.threshold == 0)
server._apply_log_level({})
check("B 미지정 → INFO(2) 복귀", server.log_state.threshold == 2)
try:
    server.nonexistent_attr_xyz
    check("B 없는 속성은 AttributeError", False)
except AttributeError:
    check("B 없는 속성은 AttributeError", True)

# C. 피드 홀더
_before = server.feed_buffer
server.feed_state.buffer.appendleft({"k": 1})
_lim = server._load_hub_setting()["feed_limit"]
with server.feed_lock:
    server.feed_state.buffer = type(_before)(server.feed_state.buffer, maxlen=_lim + 7)  # 재바인딩 흉내
    _cur = server._feed_buffer_synced()      # feed_limit 로 되돌리며 deque 재생성
check("C 재생성 뒤 server.feed_buffer 가 현재 deque", server.feed_buffer is server.feed_state.buffer and server.feed_buffer is _cur)
check("C 재생성 deque 는 feed_limit maxlen · 항목 보존", _cur.maxlen == _lim and list(_cur)[:1] == [{"k": 1}])
server.feed_state.buffer.clear()

# D. SSE 발행
class _W:
    def __init__(self, fail=False):
        self.buf = b""
        self.fail = fail

    def write(self, b):
        if self.fail:
            raise OSError("closed")
        self.buf += b

    def flush(self):
        pass


_w, _dead = _W(), _W(fail=True)
with server.sse_lock:
    server.sse_subscribers[("c1", "s1")] = [_w, _dead]
    server.sse_subscribers[("c1", "s2")] = []
n = server.sse_broadcast("c1", "ping", {"a": "가"})
check("D 발행 1건(죽은 구독자 제외)", n == 1 and b"event: ping" in _w.buf and "가".encode() in _w.buf)
check("D 죽은 구독자는 락 안에서 제거", _dead not in server.sse_subscribers[("c1", "s1")])
check("D sid 지정 발행은 그 채널만", server.sse_broadcast("c1", "x", {}, sid="s2") == 0)
server.sse_subscribers.clear()

# E. 요청 헬퍼
server.projects["abcd1234"] = {"cwd": "/p", "token": "secret"}
_h = server.cwd_hash("/p")
server.projects[_h] = {"cwd": "/p", "token": "secret"}
check("E validate 정토큰", server.validate("/p", "secret") is True)
check("E validate 오토큰·빈값", server.validate("/p", "nope") is False and server.validate("", "secret") is False)
server.projects.clear()
_u = urlparse("/data?cwd=%2Ftmp%2Fa%20b&token=zz")
check("E get_cwd_param/get_token_param", server.get_cwd_param(_u) == "/tmp/a b" and server.get_token_param(_u) == "zz")
check("E path_is_sensitive dotfile·이름·확장자", server.path_is_sensitive("/a/.env") and server.path_is_sensitive("/a/id_rsa")
      and server.path_is_sensitive("/a/x.pem") and not server.path_is_sensitive("/a/x.dash.json"))

print(f"\n결과: ok={PASS} fail={FAIL}")
sys.exit(1 if FAIL else 0)
