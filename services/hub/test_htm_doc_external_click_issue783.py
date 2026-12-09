#!/usr/bin/env python3
# test_htm_doc_external_click_issue783.py — Issue783 B9 회귀 테스트 (B-2 1항 «외부 링크 클릭»)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 배경 (jm4 2026-12-07 · 최종 검토 B-2 실기):
#   출고 체크리스트 B-2 1항은 아직 Issue209 동작(«lease 보유 시 tab-open push + 경량 확인 페이지»)을
#   기대했지만 서버는 prj1#Issue221 에서 그 funnel 을 폐지했다 — 외부 클릭은 «클릭한 그 브라우저에
#   standalone serve»(단일 표면). 실기 결과는 현행 계약대로였고, 낡은 것은 체크리스트와
#   호출처 없이 남은 funnel 잔재(HUB_OPENED_HTML·_hub_holder_alive)였다.
#
#   ① lease 가 살아 있어도 non-embed `/htm-doc` 는 문서 본문을 200 으로 serve 한다
#   ② 그때 hub 쉘로 tab-open 을 push 하지 않는다(이중 노출 금지)
#   ③ funnel 잔재(HUB_OPENED_HTML·_hub_holder_alive)가 서버에 남아 있지 않다
#   ④ 출고 체크리스트 B-2 1항이 현행 계약(Issue221 standalone)을 적는다
#
# 실행: python3 plugins/fpm-core/services/hub/test_htm_doc_external_click_issue783.py
import io
import json
import os
import sys
import tempfile
import time
from urllib.parse import urlparse, quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import server  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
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


class _FakeWriter:
    def __init__(self, outer):
        self.outer = outer

    def write(self, b):
        self.outer.raw += b


class _FakeHandler(server.Handler):
    def __init__(self, ip="127.0.0.1"):
        self.client_address = (ip, 0)
        self.json_responses = []
        self.raw = b""
        self.raw_headers = {}
        self._status = None
        self.rfile = io.BytesIO(b"")
        self.headers = {"Content-Length": "0"}

    def _send_json(self, status, body):
        self.json_responses.append((status, body))

    def send_response(self, status):
        self._status = status

    def send_header(self, k, v):
        self.raw_headers[k] = v

    def end_headers(self):
        pass

    @property
    def wfile(self):
        return _FakeWriter(self)


TMP = tempfile.mkdtemp(prefix="htm-ext-click-test-")
PROJ = os.path.join(TMP, "proj")
HTM_DIR = os.path.join(PROJ, "_doc_work", "htm")
os.makedirs(HTM_DIR)
DOC = os.path.join(HTM_DIR, "hub_htm_1756700002_a_ext.htm")
open(DOC, "w").write("<!DOCTYPE html><html><head><title>외부 클릭</title></head>"
                     "<body><p>MARKER-ext-click-783</p></body></html>")

server.HTM_REGISTRY = os.path.join(TMP, "htm-registry.json")
server.HTM_CLEARED = os.path.join(TMP, "htm-cleared.json")
server.save_registry(server.HTM_REGISTRY, [{"path": DOC, "cwd": PROJ}])
server.save_registry(server.HTM_CLEARED, [])

# 내부 탭 모드 + 단일 창 + 살아 있는 lease — 옛 funnel 이 발동하던 조건 그대로
_orig_setting = server._load_hub_setting
server._load_hub_setting = lambda: dict(_orig_setting(), render_tab_mode="hub-internal",
                                        hub_single_window=True, hub_lease_ttl=30)
with server.hub_lease_lock:
    server.hub_lease["127.0.0.1"] = {"client_id": "shell-1", "granted_at": time.time(),
                                     "last_seen": time.time()}
# 쉘 채널에 가짜 구독자를 꽂아 실제로 push 된 SSE 를 받는다 — sse_broadcast 재바인딩은
#   다른 모듈(ask)의 읽기에 닿지 않아 패치 지점 검사(hub-extract-tools)가 위반으로 잡는다.
class _Sink:
    def __init__(self):
        self.buf = b""

    def write(self, b):
        self.buf += b

    def flush(self):
        pass


sink = _Sink()
with server.sse_lock:
    server.sse_subscribers.setdefault((server.HUB_SHELL_HASH, ""), []).append(sink)

h = _FakeHandler()
url = f"/htm-doc?path={quote(DOC, safe='')}"
h.path = url
h._handle_htm_doc(urlparse(url))
body = h.raw.decode("utf-8", "replace")

check(f"① lease 살아 있어도 문서 본문 serve (status {h._status}, json {h.json_responses[:1]})",
      h._status == 200 and "MARKER-ext-click-783" in body)
check("① 경량 확인 페이지(«기존 hub 창에 열림»)가 아니다", "기존 hub 창에 열림" not in body)
check(f"② tab-open push 없음 (수신 {len(sink.buf)}B)", b"event: tab-open" not in sink.buf)

# 대조군 — 가짜 구독자가 실제 push 를 받는 배선인지(② 가 공허한 통과가 아님)
server.sse_broadcast(server.HUB_SHELL_HASH, "tab-open", {"view_url": "/x"})
check("② 대조군: 쉘 채널 push 는 가짜 구독자에 도착한다", b"event: tab-open" in sink.buf)

src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
check("③ HUB_OPENED_HTML 잔재 없음", "HUB_OPENED_HTML" not in code)
check("③ _hub_holder_alive 잔재 없음", "_hub_holder_alive" not in code)

rt = open(os.path.join(ROOT, "_doc_arch", "fpm-release-test.md"), encoding="utf-8").read()
row = next((l for l in rt.splitlines() if l.startswith("| 외부 링크")), "")
check(f"④ B-2 1항이 Issue221 standalone 을 적는다 ({row[:60]!r})",
      "Issue221" in row and "경량 확인 페이지" not in row)

print(f"\nPASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
