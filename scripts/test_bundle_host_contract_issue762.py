#!/usr/bin/env python3
# test_bundle_host_contract_issue762.py — Issue762_2·_3·_4·_8 번들 편입 회귀 테스트
#
# 검증 대상 (호스트 계약 부품이 번들 사용자에게도 실리는가):
#   A. 매니페스트 hooks[] · bin[] 에 부품 7 + 계약 명령이 선언돼 있다
#   B. 번들에 사본이 실재하고 동기 스크립트가 이름으로 싣는다(closure 밖 부품: .yml · import 대상 · hooks.json 전용 hook)
#   C. 번들 hooks.json 이 표식 hook 을 UserPromptSubmit 에 등록한다(Issue762_8)
#   D. 번들 표식 hook 이 플러그인 배치에서 동작한다 — 표식 있음 → 마커 · 표식 없음 → 무동작 · 본문 중간 표식 → 무동작
#   E. 번들 계약 명령이 형제 fpm-do 를 찾는다(플러그인 배치 — ~/.bin 이 없어도)
#
# 실행: python3 scripts/test_bundle_host_contract_issue762.py
import json
import os
import re
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLE = os.path.join(REPO, "plugins", "fpm-core")
PARTS = ["lib/host-detect.sh", "lib/host-caps.yml", "lib/host-caps.sh", "lib/host-caps.py",
         "lib/orca-adapter.sh", "lib/delegated-body.sh", "fpm-handoff-mark.sh"]

PASS = 0
FAIL = 0
WIN = os.name == "nt"


def _bash():
    """bash 는 번들 단일 지점 bash-resolve.py 로 — Windows 맨 bash 는 WSL 런처 스텁을 잡는다."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("fpm_bash_resolve", os.path.join(BUNDLE, "hooks", "lib", "bash-resolve.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.resolve_bash()


def _posix(path):
    """Windows 면 zsh 가 쓰는 POSIX 표기(/c/…)로 — 실사용도 PATH 의 POSIX 경로로 부른다. 그 외 OS 는 그대로."""
    if not WIN:
        return path
    try:
        r = subprocess.run(["cygpath", "-u", path], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except OSError:
        pass
    return path


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


man = open(os.path.join(REPO, "data", "scar-manifest.yml"), encoding="utf-8").read()
print("A. 매니페스트 선언")
for p in PARTS:
    check(f"hooks[] 에 {p}", re.search(r"^\s+- " + re.escape(p) + r"(\s|$)", man, re.M) is not None)
check("bin[] 에 fpm-contract", re.search(r"^\s+- fpm-contract(\s|$)", man, re.M) is not None)

print("B. 번들 사본 · 동기 스크립트")
for p in PARTS:
    check(f"번들에 {p}", os.path.isfile(os.path.join(BUNDLE, "hooks", p)))
check("번들에 bin/fpm-contract", os.path.isfile(os.path.join(BUNDLE, "bin", "fpm-contract")))
sync = open(os.path.join(REPO, "scripts", "fpm-bundle-sync.sh"), encoding="utf-8").read()
m = re.search(r'^HOST_CONTRACT_HOOKS="([^"]+)"', sync, re.M)
check("동기 스크립트가 부품을 이름으로 싣는다", m is not None and set(m.group(1).split()) == set(PARTS))
check("동기 스크립트가 bin/fpm-contract 를 싣는다", "sync_bin bin/fpm-contract" in sync)
pin = open(os.path.join(REPO, "data", "releases", "bundle-bin-ref"), encoding="utf-8").read()
check("bin 핀에 fpm-contract", re.search(r"^bin/fpm-contract [0-9a-f]{40}$", pin, re.M) is not None)

print("C. hooks.json 등록")
hj = json.load(open(os.path.join(BUNDLE, "hooks", "hooks.json"), encoding="utf-8"))
ups = [h.get("command", "") for blk in hj["hooks"].get("UserPromptSubmit", []) for h in blk.get("hooks", [])]
check("UserPromptSubmit 에 fpm-handoff-mark.sh", any(c.endswith("/hooks/fpm-handoff-mark.sh") for c in ups))

print("D. 번들 표식 hook 동작")
# hooks.json 의 실제 명령 형태 `${CLAUDE_PLUGIN_ROOT}/hooks/<hook>` 를 그대로 — Windows 에서 os.path.join 의 백슬래시만 쓰면
#   hook 의 자기 위치 해석(`*/*`)이 실사용과 달라진다
hook = BUNDLE + "/hooks/fpm-handoff-mark.sh"
BASH = _bash()
check(f"bash 해석(bash-resolve → {BASH})", bool(BASH))
with tempfile.TemporaryDirectory(prefix="hc762.") as td:
    env = dict(os.environ, FPM_HANDOFF_DIR=os.path.join(td, "mk"), HOME=td)

    def run(prompt, sid):
        payload = json.dumps({"session_id": sid, "prompt": prompt, "cwd": td, "hook_event_name": "UserPromptSubmit"})
        return subprocess.run([BASH, hook], input=payload, text=True, capture_output=True, env=env, timeout=20)

    r1 = run("이슈 3 고쳐줘\n[fpm-handoff job=prj1-762-x]", "S-mark")
    files = os.listdir(os.path.join(td, "mk")) if os.path.isdir(os.path.join(td, "mk")) else []
    check(f"표식 있음 → 마커 생성 (rc={r1.returncode}, files={files})", r1.returncode == 0 and any("S-mark" in f for f in files))
    r2 = run("평범한 지시", "S-plain")
    files = os.listdir(os.path.join(td, "mk")) if os.path.isdir(os.path.join(td, "mk")) else []
    check("표식 없음 → 마커 없음", r2.returncode == 0 and not any("S-plain" in f for f in files))
    r3 = run("[fpm-handoff job=x] 를 설명해줘", "S-mid")
    files = os.listdir(os.path.join(td, "mk")) if os.path.isdir(os.path.join(td, "mk")) else []
    check("본문 중간 표식 → 마커 없음(끝 고정)", r3.returncode == 0 and not any("S-mid" in f for f in files))

print("E. 번들 계약 명령의 fpm-do 해석")
fc = os.path.join(BUNDLE, "bin", "fpm-contract")
if os.path.isfile(fc):
    with tempfile.TemporaryDirectory(prefix="hc762b.") as td:
        env = {k: v for k, v in os.environ.items() if k != "FPM_DO_PATH"}
        env["HOME"] = td   # ~/.bin 이 없는 소비자 환경
        r = subprocess.run(["zsh", _posix(fc)], text=True, capture_output=True, env=env, timeout=20)
        check(f"형제 fpm-do 를 찾는다(«찾을 수 없다» 아님, rc={r.returncode})", "찾을 수 없다" not in (r.stderr + r.stdout))
else:
    check("번들 계약 명령 실재", False)

print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
