#!/usr/bin/env python3
# test_session_face_issue778.py — Issue778 회귀 테스트: 레지스트리에서 빠진 Orca 세션 문서도 헤더 세션 버튼 = Orca
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. 미등록 + 트랜스크립트 머리 entrypoint=orca → _session_host = orca · _session_face = orca
#   B. 미등록 + 다른 entrypoint(claude-vscode·sdk-cli·없음) → 종전값(빈 문자열 · 기본 에디터 얼굴)
#   C. 레지스트리 caps 가 트랜스크립트보다 우선
#
# 실행: python3 plugins/fpm-core/services/hub/test_session_face_issue778.py
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("HOST_CAPS_FILE", None)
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


# 트랜스크립트 머리 기록을 가짜로 — 파일 탐색 없이 판정만 본다
HEADS = {
    "aaaaaaaa-0000-0000-0000-000000000001": {"cwd": None, "entrypoint": "orca", "session_kind": None},
    "aaaaaaaa-0000-0000-0000-000000000002": {"cwd": None, "entrypoint": "claude-vscode", "session_kind": None},
    "aaaaaaaa-0000-0000-0000-000000000003": {"cwd": None, "entrypoint": "sdk-cli", "session_kind": None},
    "aaaaaaaa-0000-0000-0000-000000000005": {"cwd": None, "entrypoint": "orca", "session_kind": None},
}
server._transcript_head = lambda sid: HEADS.get(sid)
S_ORCA, S_VS, S_SDK, S_NONE, S_REG = (
    "aaaaaaaa-0000-0000-0000-000000000001", "aaaaaaaa-0000-0000-0000-000000000002",
    "aaaaaaaa-0000-0000-0000-000000000003", "aaaaaaaa-0000-0000-0000-000000000004",
    "aaaaaaaa-0000-0000-0000-000000000005")
# 등록 세션 — caps 는 vscode 인데 트랜스크립트는 orca: 레지스트리가 이긴다
server.sessions[("h778", S_REG)] = {"capabilities": {"entrypoint": "claude-vscode"}}
default_ed = server._default_editor()

print("A. 미등록 Orca 세션 — 트랜스크립트 entrypoint 로 Orca")
check("_session_host = orca", server._session_host(S_ORCA) == "orca")
f = server._session_face(S_ORCA)
check("_session_face 표시 호스트 = orca", f[0] == "orca")
check("열기 가능 = 능력표 orca.open_session native 여부",
      f[1] == (server._host_cap("orca", "open_session")[0] == "native"))

print("B. 미등록 다른 세션 — 종전값")
check("claude-vscode → _session_host 빈 문자열(종전)", server._session_host(S_VS) == "")
check("sdk-cli → 빈 문자열", server._session_host(S_SDK) == "")
check("트랜스크립트 없음 → 빈 문자열", server._session_host(S_NONE) == "")
check("sdk-cli 얼굴 = 기본 에디터 · 열기 불가(Issue595 불변)", server._session_face(S_SDK) == (default_ed, False))

print("C. 레지스트리 우선")
check("등록 caps(vscode) 가 트랜스크립트(orca)보다 우선", server._session_host(S_REG) == "vscode")

print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
