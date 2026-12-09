#!/usr/bin/env python3
# test_host_origin_issue762.py — Issue762_2 · Issue762_8 회귀 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. 세션 출처는 등록 때 판정기가 정한 caps.host 를 조회만 한다(Issue762_2) — host 칸 있는/없는/섞인 세션
#   B. 세션 기록 읽기 단일 함수 `_session_caps(sid)`
#   C. Orca 세션은 대시보드에서 orca 배지로 보이고 VSCode 로 열리지 않는다
#   D. 기동자 handoff (Issue762_8) — 표식 hook 이 실은 값만 인정, 칸 없는 옛 세션은 오류 없이 빈 값
#   E. 회귀 가드 — 서버 코드는 Orca 환경 변수를 직접 읽지 않는다(판정기·어댑터 둘만 읽는다)
#
# 실행: python3 plugins/fpm-core/services/hub/test_host_origin_issue762.py
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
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


H = "h762"
SESS = {
    # 새 hook 세션 — host 칸이 판정 결과
    "sid-host-orca":   {"entrypoint": "cli", "host": "orca", "host_reason": "orca-env", "orca_terminal": "t1"},
    "sid-host-vscode": {"entrypoint": "claude-vscode", "host": "vscode"},
    "sid-host-zed":    {"entrypoint": "sdk-ts", "editor": "zed", "host": "zed"},
    "sid-host-term":   {"entrypoint": "cli", "host": "terminal"},
    # 옛 hook 세션 — host 칸 없음 → entrypoint · editor 로 읽는다
    "sid-old-vscode":  {"entrypoint": "claude-vscode"},
    "sid-old-zed":     {"entrypoint": "sdk-ts", "editor": "zed"},
    "sid-old-term":    {"entrypoint": "cli"},
    # 알 수 없는 host 값 → 옛 방식으로 떨어진다(추측하지 않음)
    "sid-host-bogus":  {"entrypoint": "claude-vscode", "host": "emacs"},
}
for sid, caps in SESS.items():
    server.sessions[(H, sid)] = {"capabilities": dict(caps)}

print("A. 출처 판정 — host 칸 우선, 없으면 옛 방식")
o = server._origin_from_caps
check("host=orca → orca", o(SESS["sid-host-orca"]) == "orca")
check("host=vscode → vscode", o(SESS["sid-host-vscode"]) == "vscode")
check("host=zed → zed", o(SESS["sid-host-zed"]) == "zed")
check("host=terminal → terminal", o(SESS["sid-host-term"]) == "terminal")
check("옛 vscode(entrypoint) → vscode", o(SESS["sid-old-vscode"]) == "vscode")
check("옛 zed(editor) → zed", o(SESS["sid-old-zed"]) == "zed")
check("옛 terminal → terminal", o(SESS["sid-old-term"]) == "terminal")
check("모르는 host 값 → 옛 방식(vscode)", o(SESS["sid-host-bogus"]) == "vscode")
check("host 가 대문자·공백이어도 정규화", o({"host": " Orca "}) == "orca")
check("빈 caps → terminal", o({}) == "terminal")
# 섞인 목록 — 한 번에 갈린다
mixed = [o(SESS[s]) for s in ("sid-host-orca", "sid-old-vscode", "sid-old-zed", "sid-host-term")]
check("섞인 목록이 각자 맞게 갈림", mixed == ["orca", "vscode", "zed", "terminal"])

print("B. 세션 기록 읽기 단일 함수")
check("_session_caps 존재", callable(getattr(server, "_session_caps", None)))
if callable(getattr(server, "_session_caps", None)):
    check("_session_caps(sid) → caps", server._session_caps("sid-host-orca").get("host") == "orca")
    check("_session_caps(미등록) → 빈 dict", server._session_caps("sid-none") == {})
    check("_session_host(sid) → 판정값", getattr(server, "_session_host", lambda s: None)("sid-host-orca") == "orca")
    check("_session_host(미등록) → 빈 문자열", getattr(server, "_session_host", lambda s: None)("sid-none") == "")

print("C. Orca 세션은 VSCode 로 열리지 않는다")
ed, can = server._session_open_mode("sid-host-orca")
check("orca 세션 → 에디터 세션 딥링크 불가(VSCode 로 안 감)", can is False)
check("옛 vscode 세션 → 기존대로 열기 가능", server._session_open_mode("sid-old-vscode") == ("vscode", True))
dash = open(os.path.join(HERE, "hub_page_dash.py"), encoding="utf-8").read()
check("대시보드 출처 3값 고정 해제 — orca 를 그대로 받는다",
      re.search(r"s\.origin === 'orca'", dash) is not None or "ORIGIN_SET" in dash)
check("대시보드 ORIGIN_META 에 orca 배지", re.search(r"orca:\s*\{tip:", dash) is not None)
# Issue762_4: orca 행은 openSessionOnHost(서버가 Orca 터미널로 · 못 가면 뷰어)로 — VSCode openSession 이 아니다
_m = re.search(r"if \(row\.dataset\.origin === 'orca'\) \{(.*?)return;", dash, re.S)
check("orca 행 클릭은 VSCode openSession 으로 가지 않는다",
      _m is not None and "openSessionOnHost(" in _m.group(1) and "openSession(" not in _m.group(1).replace("openSessionOnHost(", ""))

print("D. 기동자 handoff (Issue762_8)")
lb = server._launched_by_from_caps
check("handoff 가 정식 기동자", "handoff" in server._CANONICAL_LAUNCHERS)
check("표식 있는 세션 → handoff", lb({"launched_by": "handoff"}) == "handoff")
check("표식 없는 세션 → 지금 값(pm-do) 그대로", lb({"launched_by": "pm-do"}) == "pm-do")
check("옛 세션(기동자 칸 없음) → 빈 값·오류 없음", lb({}) == "")
check("모르는 값 → 빈 값", lb({"launched_by": "orca-orchestrator"}) == "")
check("대시보드가 handoff 기동자를 표시", "handoff" in dash)

print("E. 회귀 가드 — 서버 코드가 Orca 환경 변수를 직접 읽지 않는다")
offenders = []
for fn in sorted(os.listdir(HERE)):
    if not fn.endswith(".py") or fn.startswith("test_"):
        continue
    src = open(os.path.join(HERE, fn), encoding="utf-8").read()
    if re.search(r"environ[^\n]{0,40}ORCA_|getenv\(\s*['\"]ORCA_", src):
        offenders.append(fn)
check(f"ORCA_* 환경 변수 직접 읽기 0 (발견: {offenders})", not offenders)

for sid in SESS:
    server.sessions.pop((H, sid), None)
print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
