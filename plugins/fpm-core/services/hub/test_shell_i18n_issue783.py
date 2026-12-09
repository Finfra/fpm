#!/usr/bin/env python3
# Issue783 B4 — hub 내부 탭 쉘(/hub-shell, render_tab_mode: hub-internal)의 문구가 언어 설정을 따른다.
#   실측(2026-12-07 ego-browser): 쉘은 i18n 이 없어 en 사용자에게도 «여기서 인계»·«모든 탭 닫기»·리스 안내가 한국어.
#   쉘 정적 문구는 `{T:key}`(HTML) · `T('key')`(JS, 서버 주입 사전 __I18N__) 로만 쓴다.
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import server  # noqa: E402
import hub_page_shell  # noqa: E402

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {extra}")


# 1) 정적 소스: 주석 밖 한국어 리터럴 0 (HUB_SHELL_HTML 만)
src = hub_page_shell.HUB_SHELL_HTML
code = re.sub(r"(?s)/\*.*?\*/", "", src)
code = "\n".join(ln.split("//", 1)[0] if not re.search(r"https?://", ln) else ln for ln in code.splitlines())
code = re.sub(r"(?s)<!--.*?-->", "", code)
ko = sorted(set(re.findall(r"[^\s\"'<>]*[가-힣]+[^\s\"'<>]*", code)))
check("HUB_SHELL_HTML 주석 밖 한국어 리터럴 없음", not ko, str(ko[:8]))


# 2) 핸들러 출력: en/ko 각각 치환 완료 · 사전 주입
class _H(server.Handler):
    def __init__(self):
        self.wfile = io.BytesIO()
        self.client_address = ("127.0.0.1", 0)
        self._hdr = []

    def send_response(self, code, msg=None):
        self.code = code

    def send_header(self, k, v):
        self._hdr.append((k, v))

    def end_headers(self):
        pass


for lang, must in (("en", "Take over here"), ("ko", "여기서 인계")):
    orig = server._load_hub_setting
    server._load_hub_setting = lambda lang=lang: {"render_tab_mode": "hub-internal", "language": lang,
                                                  "tab_close_shortcut": "alt+w", "hub_single_window": True}
    try:
        h = _H()
        h._handle_hub_shell(None)
        out = h.wfile.getvalue().decode("utf-8")
    finally:
        server._load_hub_setting = orig
    check(f"{lang}: 200 · {{T:}} 자리 남지 않음", getattr(h, "code", 0) == 200 and "{T:" not in out and "__I18N__" not in out)
    check(f"{lang}: 인계 버튼 문구 = {must}", must in out)
    m = re.search(r"var I18N = (\{.*?\});", out)
    d = json.loads(m.group(1)) if m else {}
    check(f"{lang}: JS 사전에 shell.* 키 주입", m is not None and "shell.closeAll" in d and "shell.evicted" in d)
    if lang == "en":
        check("en: JS 사전 값에 한글 없음", not any(re.search(r"[가-힣]", v) for v in d.values()), str(d)[:120])

print(f"\nPASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
