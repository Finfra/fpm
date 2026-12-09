#!/usr/bin/env python3
# test_platform_adapter_issue663.py — Issue663_8 PW-4 회귀 (hub 쪽 플랫폼 어댑터)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 1. 임시 루트 단일 지점 — 평면 dash·htm 스캔이 `"/tmp/___pm"` 리터럴이 아니라 TMP_OUT_DIR(_tmp_root)을 본다.
#    Windows python 에서 리터럴 `/tmp/___pm` 은 `C:\tmp\___pm` 이고 MSYS 셸의 `/tmp` 는 `%TEMP%` 라
#    등록(TMP_OUT_DIR 기준)과 스캔(리터럴)이 서로 다른 폴더를 봤다 — 등록은 되는데 카드가 안 뜬다.
# 2. 시그널 어댑터 — board runner 갱신·제거는 SIGUSR1·SIGUSR2 인데 Windows python 에는 그 속성이 없어
#    /control 이 AttributeError(500)로 죽었다. 시그널이 없으면 제어 플래그 파일
#    <TMP_OUT_DIR>/board-ctl/<pid>.<action> 을 남기고 «flagged» 로 답한다(runner 폴링 계약 — prj3 몫).
#
# 실행: python3 services/hub/test_platform_adapter_issue663.py
import os
import sys
import tempfile
import types

ROOT = tempfile.mkdtemp(prefix="pa663-")
os.environ["FPM_TMP_ROOT"] = ROOT        # import 전에 — TMP_OUT_DIR 이 모듈 로드 시 확정된다
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


print("[test_platform_adapter_issue663]")
check("0 FPM_TMP_ROOT 가 TMP_OUT_DIR 로", server.TMP_OUT_DIR == ROOT, server.TMP_OUT_DIR)

# 1 평면 스캔이 TMP_OUT_DIR 을 본다
with open(os.path.join(ROOT, "pa663.dash.json"), "w") as f:
    f.write('{"title": "pa663", "widgets": []}')
h = object.__new__(server.Handler)
names = [os.path.basename(e.get("path", "")) for e in server.Handler._scan_tmp_dashes(h)]
check("1 _scan_tmp_dashes 가 TMP_OUT_DIR 의 dash 를 찾는다", "pa663.dash.json" in names, str(names))

seen = {}


def fake_in(self, d, skip=None, limit=0):
    seen["dir"] = d
    return []


orig_in = server.Handler._scan_htm_docs_in
server.Handler._scan_htm_docs_in = fake_in
try:
    server.Handler._scan_tmp_htm_docs(h)
finally:
    server.Handler._scan_htm_docs_in = orig_in
check("1 _scan_tmp_htm_docs 가 TMP_OUT_DIR 을 넘긴다", seen.get("dir") == ROOT, str(seen))

src = open(server.__file__, encoding="utf-8").read().splitlines()
lit = [i + 1 for i, l in enumerate(src)
       if '"/tmp/___pm"' in l and not l.lstrip().startswith("#")]
check("1 코드에 \"/tmp/___pm\" 리터럴 경로 0건(이행용 _legacy_state_dirs 의 하위 경로만 허용)", lit == [], str(lit))

# 2 시그널 어댑터
check("2 _board_signal 존재", hasattr(server, "_board_signal"))
if hasattr(server, "_board_signal"):
    calls = []
    real_kill, real_signal = server.os.kill, server.signal
    try:
        server.os.kill = lambda pid, sig: calls.append((pid, sig))
        r = server._board_signal(4242, "refresh")
        check("2 시그널 있으면 os.kill(SIGUSR1) → signaled", r == "signaled" and calls == [(4242, real_signal.SIGUSR1)], f"{r} {calls}")
        calls.clear()
        r = server._board_signal(4242, "remove")
        check("2 remove = SIGUSR2", r == "signaled" and calls == [(4242, real_signal.SIGUSR2)], f"{r} {calls}")
        # Windows 모사 — SIGUSR1·SIGUSR2 속성 없는 signal 모듈
        calls.clear()
        server.signal = types.SimpleNamespace(SIGTERM=real_signal.SIGTERM)
        r = server._board_signal(4242, "refresh")
        flag = os.path.join(ROOT, "board-ctl", "4242.refresh")
        check("2 시그널 없으면 플래그 파일 → flagged", r == "flagged" and os.path.isfile(flag), r)
        check("2 시그널 없으면 os.kill 을 부르지 않는다", calls == [], str(calls))
        r = server._board_signal(4242, "remove")
        check("2 remove 플래그", r == "flagged" and os.path.isfile(os.path.join(ROOT, "board-ctl", "4242.remove")), r)
        try:
            server._board_signal(4242, "bogus")
            check("2 모르는 action 은 ValueError", False)
        except ValueError:
            check("2 모르는 action 은 ValueError", True)
    finally:
        server.os.kill, server.signal = real_kill, real_signal
    # 시그널 있는 OS 의 프로세스 부재는 호출자가 처리한다(종전 404·already_dead 응답 보존)
    try:
        server._board_signal(2 ** 22 + 12345, "refresh")
        check("2 죽은 pid → ProcessLookupError 전파", False)
    except ProcessLookupError:
        check("2 죽은 pid → ProcessLookupError 전파", True)

body = "\n".join(src)
check("2 /control 이 SIGUSR1·SIGUSR2 를 직접 보내지 않는다(어댑터 경유)",
      "os.kill(pid, signal.SIGUSR1)" not in body and "os.kill(sup_pid, signal.SIGUSR2)" not in body)

print(f"\n결과: PASS {PASS} / FAIL {FAIL}")
sys.exit(0 if FAIL == 0 else 1)
