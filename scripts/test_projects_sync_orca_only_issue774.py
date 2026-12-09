#!/usr/bin/env python3
# test_projects_sync_orca_only_issue774.py — Issue774 회귀 테스트 (fpm-projects-sync --orca-only [--check])
#
# 검증 대상:
#   A. --orca-only → Orca 단계만(apply=True) — gen_projects·update_editors·iterm·identity·attr·역방향 동기 미호출, Projects.md 무변경
#   B. --orca-only --check → 대조만(쓰기 호출 0) — 불일치(색·이모지·순서)가 있으면 rc 2, 없으면 rc 0
#   C. enabled_editors 에 orca 가 없으면 사유 1줄 + rc 0, Orca 호출 0
#   D. --check 단독은 모르는 인자 rc 2(동기 미실행) · USAGE 에 플래그 기재 · --help 부작용 0 회귀
#   E. 출력은 기존 `[orca] …` 요약 줄 — 불일치·미등록 건수가 읽힌다
#
#   격리: FPM_BASE·Orca 앱 전부 임시 폴더, 가짜 Orca 실행 파일. 실제 Orca·Projects.md 무접촉.
# 실행: python3 scripts/test_projects_sync_orca_only_issue774.py
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.realpath(tempfile.mkdtemp(prefix="projects-sync-orca-only-"))
os.environ["FPM_BASE"] = TMP

_loader = importlib.machinery.SourceFileLoader("fpm_projects_sync", os.path.join(REPO, "sh", "fpm-projects-sync"))
_spec = importlib.util.spec_from_loader("fpm_projects_sync", _loader)
sync = importlib.util.module_from_spec(_spec)
_loader.exec_module(sync)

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


orca = None
try:
    sys.path.insert(0, os.path.join(REPO, "sh"))
    import fpm_orca_sync as orca  # noqa: E402
except Exception as e:  # red 단계 — 모듈 부재
    print(f"  (fpm_orca_sync import 실패: {e})")

# ── 가짜 Orca 앱 ───────────────────────────────────────────────────────────
FAKE_EXE = r'''#!/usr/bin/env python3
import json, os, sys, time
st_path, log_path, mode = os.environ["FAKE_ORCA_STATE"], os.environ["FAKE_ORCA_LOG"], os.environ.get("FAKE_ORCA_MODE", "ok")
req = json.loads(sys.stdin.read() or "{}")
with open(log_path, "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "node": os.environ.get("ELECTRON_RUN_AS_NODE"), "req": req}) + "\n")
if mode == "fail":
    print(json.dumps({"ok": False, "error": "runtime_unavailable: Orca is not running"})); sys.exit(1)
if mode == "hang":
    time.sleep(30)
st = json.load(open(st_path))
m, p = req.get("method"), req.get("params") or {}
if m == "repo.list":
    res = {"repos": st["repos"]}
elif m == "repo.update":
    rid = p["repo"].split(":", 1)[1]
    r = next(x for x in st["repos"] if x["id"] == rid)
    r.update(p["updates"]); res = {"repo": r}
elif m == "repo.reorder":
    by = {x["id"]: x for x in st["repos"]}
    st["repos"] = [by[i] for i in p["orderedIds"]]; res = {}
else:
    print(json.dumps({"ok": False, "error": "unknown method " + str(m)})); sys.exit(1)
json.dump(st, open(st_path, "w"))
print(json.dumps({"ok": True, "result": res}))
'''


def make_app(version, name="Orca.app"):
    app = os.path.join(TMP, version, name)
    os.makedirs(os.path.join(app, "Contents", "MacOS"), exist_ok=True)
    with open(os.path.join(app, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump({"CFBundleShortVersionString": version}, f)
    exe = os.path.join(app, "Contents", "MacOS", "Orca")
    with open(exe, "w") as f:
        f.write(FAKE_EXE)
    os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR)
    return app


HOME = "/Users/tester"
ROWS = [
    {"id": "1", "path": "~/_git/___pm", "emoji": "📋", "color": "#AABBCC"},
    {"id": "3", "path": "~/.claude", "emoji": "🤖", "color": "#112233"},
    {"id": "7", "path": "~/_git/cg/", "emoji": "🎨", "color": "#445566"},
]
REPOS0 = [
    # 순서가 Projects.md 와 다르다(3 → 미등록 → 1 → 7)
    {"id": "r3", "path": "/Users/tester/.claude", "displayName": "claude", "badgeColor": "#112233",
     "repoIcon": {"type": "emoji", "emoji": "🤖"}},
    {"id": "rx", "path": "/Users/tester/tmp/scratch", "displayName": "scratch", "badgeColor": None},
    {"id": "r1", "path": "/Users/tester/_git/___pm/", "displayName": "___pm", "badgeColor": "#000000"},
    {"id": "r7", "path": "/Users/tester/_git/cg", "displayName": "cg", "badgeColor": "#445566",
     "repoIcon": {"type": "emoji", "emoji": "🖌"}},
]


def fresh_state(repos=None):
    st = os.path.join(TMP, "state.json")
    log = os.path.join(TMP, "calls.log")
    with open(st, "w") as f:
        json.dump({"repos": json.loads(json.dumps(repos or REPOS0))}, f)
    open(log, "w").close()
    os.environ["FAKE_ORCA_STATE"], os.environ["FAKE_ORCA_LOG"] = st, log
    os.environ["FAKE_ORCA_MODE"] = "ok"
    return st, log


def calls(log):
    with open(log) as f:
        return [json.loads(x) for x in f if x.strip()]


APP_OK = make_app("1.4.258")
# 모든 repo 가 Projects.md(행 id=1) 와 일치하는 상태 / 불일치 상태
REPOS_MATCH = [
    {"id": "r1", "path": "/Users/tester/_git/___pm", "displayName": "___pm", "badgeColor": "#aabbcc",
     "repoIcon": {"type": "emoji", "emoji": "📋"}},
    {"id": "rx", "path": "/Users/tester/tmp/scratch", "displayName": "scratch", "badgeColor": None},
]
REPOS_DRIFT = [
    {"id": "r1", "path": "/Users/tester/_git/___pm", "displayName": "___pm", "badgeColor": "#000000",
     "repoIcon": {"type": "emoji", "emoji": "📋"}},
]
STEPS = []


def run_main(argv, editors, app, repos):
    """main() 을 in-process 로 돌려 (stdout, rc, 쓰기 호출 수, Projects.md 바이트) 를 돌려준다."""
    del STEPS[:]
    fresh_state(repos)
    os.environ["FPM_ORCA_APP"] = app
    body = ("| id | 경로 | 이모지 | color |\n|:-|:-|:-|:-|\n"
            "| 1 | `/Users/tester/_git/___pm` | 📋 | #aabbcc |\n")
    with open(sync.PROJECTS_MD, "w", encoding="utf-8") as f:
        f.write(body)
    sync.target_editors = lambda: list(editors)
    sync.gen_projects = lambda rows: STEPS.append("gen")
    sync.update_editors = lambda rows: STEPS.append("editors")
    sync.run_iterm = lambda: STEPS.append("iterm")
    sync.run_identity = lambda: STEPS.append("identity")
    sync.run_attr_check = lambda: STEPS.append("attr")
    sync.reconcile_from_editors = lambda rows, content: (STEPS.append("reverse") or (content, []))
    saved, rc = sys.argv, 0
    sys.argv = ["fpm-projects-sync"] + argv
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            sync.main()
    except SystemExit as e:
        rc = e.code or 0
    finally:
        sys.argv = saved
    log = os.environ["FAKE_ORCA_LOG"]
    writes = [c for c in calls(log) if c["req"]["method"] in ("repo.update", "repo.reorder")]
    with open(sync.PROJECTS_MD, encoding="utf-8") as f:
        unchanged = f.read() == body
    return buf.getvalue(), rc, writes, unchanged


print("A. --orca-only — Orca 단계만 쓴다")
out, rc, writes, unchanged = run_main(["--orca-only"], ["vscode", "orca"], APP_OK, REPOS_DRIFT)
check(f"다른 단계 호출 0 ({STEPS})", STEPS == [])
check("rc 0", rc == 0)
check("repo.update 로 실제 쓰기", any(c["req"]["method"] == "repo.update" for c in writes))
check("Projects.md 무변경", unchanged)
check("출력에 [orca] 요약 줄", "[orca] Orca 사이드바" in out and "변경 1" in out)
check("완료 줄(전체 동기)은 안 찍음", "fpm-projects-sync 완료" not in out and "[1/4]" not in out)

print("B. --orca-only --check — 대조만")
out, rc, writes, unchanged = run_main(["--orca-only", "--check"], ["vscode", "orca"], APP_OK, REPOS_DRIFT)
check(f"불일치 있음 → rc 2 ({rc})", rc == 2)
check("쓰기 호출 0", writes == [])
check(f"다른 단계 호출 0 ({STEPS})", STEPS == [])
check("출력에 불일치 건수", "[orca] Orca 대조만" in out and "불일치 1" in out)
out, rc, writes, unchanged = run_main(["--orca-only", "--check"], ["vscode", "orca"], APP_OK, REPOS_MATCH)
check(f"불일치 없음 → rc 0 ({rc})", rc == 0)
check("쓰기 호출 0", writes == [])
check("미등록(Projects.md 에 없는 Orca repo)은 건수만 — rc 에 안 섞임", "미등록 1" in out)
out, rc, writes, unchanged = run_main(["--check", "--orca-only"], ["orca"], APP_OK, REPOS_DRIFT)
check("플래그 순서 무관", rc == 2 and writes == [])
out, rc, writes, unchanged = run_main(["--orca-only", "--check"], ["orca"], APP_OK, REPOS_DRIFT)
check("확인된 판이어도 --check 는 쓰지 않음(dry-run)", writes == [] and rc == 2)
APP_NEW = make_app("9.9.9")
REPOS_BAD = [{"id": r["id"], "path": r["path"]} for r in REPOS_DRIFT]  # 모양 불일치(Issue780 ② — 프로브 실패)
out, rc, writes, unchanged = run_main(["--orca-only"], ["orca"], APP_NEW, REPOS_BAD)
check(f"미확인 판 + 모양 불일치 → 쓰지 않고 어긋남 남으면 rc 2 ({rc})", writes == [] and rc == 2 and "미확인 판" in out)
out, rc, writes, unchanged = run_main(["--orca-only"], ["orca"], APP_NEW, REPOS_DRIFT)
check(f"미확인 판 + 정상 모양 → 프로브 통과로 쓰고 rc 0 ({rc})", writes != [] and rc == 0 and "프로브" in out)

print("C. orca 비활성 / 앱 없음 / 실패")
out, rc, writes, unchanged = run_main(["--orca-only"], ["vscode", "zed"], APP_OK, REPOS_DRIFT)
check("enabled_editors 에 orca 없음 → rc 0 · Orca 호출 0", rc == 0 and calls(os.environ["FAKE_ORCA_LOG"]) == [])
check("사유 1줄이 [orca] 로 출력", [ln for ln in out.splitlines() if ln.startswith("[orca]") and "enabled_editors" in ln])
out, rc, writes, unchanged = run_main(["--orca-only", "--check"], ["vscode", "zed"], APP_OK, REPOS_DRIFT)
check("--check 도 orca 비활성이면 rc 0", rc == 0 and STEPS == [])
out, rc, writes, unchanged = run_main(["--orca-only", "--check"], ["orca"], os.path.join(TMP, "none", "Orca.app"), REPOS_DRIFT)
check("앱 없음 → 사유 줄 + rc 0(대조할 대상이 없다)", rc == 0 and "[orca] skip" in out)
os.environ["FAKE_ORCA_MODE"] = "fail"
del STEPS[:]
fresh_state(REPOS_DRIFT)
os.environ["FAKE_ORCA_MODE"] = "fail"
os.environ["FPM_ORCA_APP"] = APP_OK
sync.target_editors = lambda: ["orca"]
saved = sys.argv
sys.argv = ["fpm-projects-sync", "--orca-only", "--check"]
buf = io.StringIO()
rc = 0
try:
    with contextlib.redirect_stdout(buf):
        sync.main()
except SystemExit as e:
    rc = e.code or 0
finally:
    sys.argv = saved
check(f"Orca 호출 실패 → rc 1 (불일치 rc 2 와 구분) ({rc})", rc == 1 and "실패" in buf.getvalue())
os.environ["FAKE_ORCA_MODE"] = "ok"

print("D. 인자 규약 · USAGE · --help 회귀")
env = dict(os.environ, FPM_BASE=os.path.join(TMP, "emptybase"))
os.makedirs(env["FPM_BASE"], exist_ok=True)
bin_ = os.path.join(REPO, "sh", "fpm-projects-sync")
r = subprocess.run([sys.executable, bin_, "--check"], capture_output=True, text=True, env=env, timeout=30)
check(f"--check 단독 → rc 2 + 모르는 인자 ({r.returncode})", r.returncode == 2 and "알 수 없는 인자" in r.stderr)
check("--check 단독은 어떤 단계도 안 돈다", "[orca]" not in r.stdout and sorted(os.listdir(env["FPM_BASE"])) == [])
r = subprocess.run([sys.executable, bin_, "--help"], capture_output=True, text=True, env=env, timeout=30)
check("--help rc 0 · USAGE 에 --orca-only · --check 기재",
      r.returncode == 0 and "--orca-only" in r.stdout and "--check" in r.stdout and "rc" in r.stdout)
check("--help 부작용 0", not any(t in r.stdout for t in ("[1/4]", "[2/4]", "[orca] Orca", "[orca] skip", "완료")) and sorted(os.listdir(env["FPM_BASE"])) == [])

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
