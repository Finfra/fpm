#!/usr/bin/env python3
# test_projects_sync_orca_issue762_5.py — Issue762_5 회귀 테스트 (표장 투영: Projects.md → Orca 사이드바)
#
# 검증 대상:
#   A. 대조 계획(순수 함수) — 색·이모지 불일치·미등록·순서
#   B. 확인된 판(1.4.258)에서의 호출 문장 — repo.update {repo:'id:<id>', updates:{badgeColor, repoIcon}} · repo.reorder {orderedIds}
#   C. 미확인 판에서는 쓰지 않고 대조 결과만 보고
#   D. Orca 실패(rc≠0·시간 초과)가 다른 대상의 동기를 막지 않고, 실패가 동기 결과에 적힘
#   E. 대상 선택 — enabled_editors 에 orca 가 없으면 무동작 · --index-only 면 건너뜀 · 앱 부재면 사유 남기고 건너뜀
#   F. 다리(bridge) JS — Orca 내부 RuntimeClient 를 앱 경로 기준으로 싣는다(이식 원본 prj6 orca-sync.js)
#
#   격리: FPM_BASE·Orca 앱 전부 임시 폴더. 가짜 Orca 실행 파일이 다리 규약(stdin JSON → stdout JSON)을 흉내 낸다.
#   실제 Orca·Projects.md·.vscode 무접촉.
#
# 실행: python3 scripts/test_projects_sync_orca_issue762_5.py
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
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.realpath(tempfile.mkdtemp(prefix="projects-sync-orca-"))
os.environ["FPM_BASE"] = TMP

_loader = importlib.machinery.SourceFileLoader("fpm_projects_sync", os.path.join(REPO, "sh", "fpm-projects-sync"))
_spec = importlib.util.spec_from_loader("fpm_projects_sync", _loader)
sync = importlib.util.module_from_spec(_spec)
_loader.exec_module(sync)

PASS = 0
FAIL = 0
SKIP = 0
# 가짜 Orca 실행 파일은 셔뱅 스크립트라 Windows 에서 직접 실행할 수 없다 — 그 절은 명시 SKIP(조용히 빼지 않는다).
#   제품도 지금은 macOS 배치(<Orca.app>/Contents/MacOS/Orca)만 알아 Windows 에서는 «앱 없음 → 건너뜀»(E 절이 검증).
#   Windows 배치 지원은 Issue762_9.
EXE_OK = os.name != "nt"


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


def skip(name):
    global SKIP
    SKIP += 1
    print(f"  SKIP {name} — 가짜 Orca 실행 파일 실행 불가(Windows · Issue762_9)")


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
    res = {"items": st["repos"]} if mode == "norepos" else {"repos": st["repos"]}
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


# 모양이 깨진 repo.list — badgeColor·repoIcon 키가 어느 항목에도 없다(판이 칸 이름을 바꾼 경우를 흉내)
REPOS_BAD = [{"id": r["id"], "path": r["path"], "displayName": r.get("displayName")} for r in REPOS0]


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
APP_NEW = make_app("9.9.9")

print("A. 대조 계획(순수 함수)")
check("fpm_orca_sync 모듈 존재", orca is not None)
if orca:
    p = orca.plan(ROWS, REPOS0, home=HOME)
    ids = {c["repo"]["id"] for c in p["changes"]}
    check("불일치 = 색 다른 r1 · 이모지 다른 r7 (일치 r3 제외)", ids == {"r1", "r7"})
    c1 = next(c for c in p["changes"] if c["repo"]["id"] == "r1")
    check("갱신 값은 소문자 색 + emoji 아이콘", c1["updates"] == {"badgeColor": "#aabbcc",
                                                              "repoIcon": {"type": "emoji", "emoji": "📋"}})
    check("미등록 repo 는 손대지 않고 따로 셈", [r["id"] for r in p["unregistered"]] == ["rx"])
    check("경로 정규화 — ~ 확장 · 끝 / 무시", p["matched"] == 1)
    check("순서 — 등록 repo 를 Projects.md 순, 미등록은 뒤에 원래 순서",
          p["order"] == ["r1", "r3", "r7", "rx"])
    p2 = orca.plan(ROWS, [REPOS0[2], REPOS0[0], REPOS0[3], REPOS0[1]], home=HOME)
    check("이미 그 순서면 순서 변경 없음(None)", p2["order"] is None)
    check("이모지 칸 비면 아이콘은 건드리지 않음",
          orca.plan([{"id": "9", "path": "~/x", "emoji": "", "color": "#010203"}],
                    [{"id": "r9", "path": "/Users/tester/x", "badgeColor": "#010203"}], home=HOME)["changes"] == [])

print("B. 확인된 판 — 호출 문장")
if orca and not EXE_OK:
    skip("B 절")
if orca and EXE_OK:
    st, log = fresh_state()
    res = orca.sync(ROWS, app=APP_OK, home=HOME, known=("1.4.258",))
    cs = calls(log)
    meth = [c["req"]["method"] for c in cs]
    check(f"상태 ok ({res.get('status')})", res.get("status") == "ok")
    check("ELECTRON_RUN_AS_NODE=1 로 앱 실행 파일을 node 로 띄움", all(c["node"] == "1" for c in cs))
    check("첫 인자는 다리 JS · 둘째는 앱 경로",
          all(c["argv"][0].endswith("orca-badge-rpc.js") and c["argv"][1] == APP_OK for c in cs))
    check(f"호출 순서 list → update×2 → reorder ({meth})",
          meth == ["repo.list", "repo.update", "repo.update", "repo.reorder"])
    up = {c["req"]["params"]["repo"]: c["req"]["params"]["updates"] for c in cs if c["req"]["method"] == "repo.update"}
    check("repo.update 문장 — repo:'id:r1' · badgeColor · repoIcon",
          up.get("id:r1") == {"badgeColor": "#aabbcc", "repoIcon": {"type": "emoji", "emoji": "📋"}})
    check("repo.reorder 문장 — orderedIds 전체", cs[-1]["req"]["params"] == {"orderedIds": ["r1", "r3", "r7", "rx"]})
    check("결과 수치 — 변경 2 · 일치 1 · 미등록 1 · 순서 바뀜",
          (res.get("changed"), res.get("matched"), res.get("unregistered"), res.get("reordered")) == (2, 1, 1, True))
    res2 = orca.sync(ROWS, app=APP_OK, home=HOME, known=("1.4.258",))
    check("두 번째 실행은 list 만(멱등)", [c["req"]["method"] for c in calls(log)][len(cs):] == ["repo.list"]
          and res2.get("changed") == 0 and res2.get("reordered") is False)

print("C. 미확인 판 + 모양 불일치 — 쓰지 않고 대조만 (Issue780 ② 모양 프로브)")
if orca and not EXE_OK:
    skip("C 절")
if orca and EXE_OK:
    st, log = fresh_state(REPOS_BAD)
    res = orca.sync(ROWS, app=APP_NEW, home=HOME, known=("1.4.258",))
    check(f"상태 report ({res.get('status')})", res.get("status") == "report")
    check("호출은 repo.list 하나뿐", [c["req"]["method"] for c in calls(log)] == ["repo.list"])
    check("사유에 판 번호 + 실패한 키(badgeColor·repoIcon)",
          "9.9.9" in (res.get("reason") or "") and "badgeColor" in (res.get("reason") or "")
          and "repoIcon" in (res.get("reason") or ""))
    check("프로브 실패 표기", res.get("probe") == "fail" and "badgeColor" in (res.get("probe_missing") or []))
    st, log = fresh_state()
    os.environ["FAKE_ORCA_MODE"] = "norepos"
    res = orca.sync(ROWS, app=APP_NEW, home=HOME, known=("1.4.258",))
    check(f"응답이 {{repos}} 가 아니면 쓰지 않음 ({res.get('status')}: {res.get('reason')})",
          res.get("status") == "report" and [c["req"]["method"] for c in calls(log)] == ["repo.list"]
          and "repos" in (res.get("reason") or ""))
    os.environ["FAKE_ORCA_MODE"] = "ok"
    check("dry-run(apply=False) 도 확인된 판에서 쓰지 않음",
          orca.sync(ROWS, app=APP_OK, home=HOME, known=("1.4.258",), apply=False).get("status") == "report")
    st, log = fresh_state()
    res = orca.sync(ROWS, app=APP_NEW, home=HOME, known=("1.4.258",), apply=False)
    check("미확인 판 + dry-run → 대조만(쓰기 0)", res.get("status") == "report"
          and [c["req"]["method"] for c in calls(log)] == ["repo.list"])

print("C2. 미확인 판 + 정상 모양 → 프로브 통과로 쓰기 허용 (Issue780 ②)")
if orca and not EXE_OK:
    skip("C2 절")
if orca and EXE_OK:
    st, log = fresh_state()
    res = orca.sync(ROWS, app=APP_NEW, home=HOME, known=("1.4.258",))
    meth = [c["req"]["method"] for c in calls(log)]
    check(f"상태 ok ({res.get('status')})", res.get("status") == "ok")
    check(f"호출 순서 list → update×2 → reorder ({meth})",
          meth == ["repo.list", "repo.update", "repo.update", "repo.reorder"])
    check("프로브 통과가 결과에 남음 — 새 판 번호 포함", res.get("probe") == "pass" and "9.9.9" in (res.get("probe_note") or ""))
    check("요약 줄에 «새 판 9.9.9 을 모양 프로브로 통과»",
          any("새 판 9.9.9" in ln and "프로브" in ln for ln in orca.summary_lines(res)))
    res2 = orca.sync(ROWS, app=APP_NEW, home=HOME, known=("1.4.258",))
    check("재실행 멱등 — 변경 0 · 순서 그대로", res2.get("status") == "ok" and res2.get("changed") == 0
          and res2.get("reordered") is False)

print("C3. 1.4.271 은 확인된 판 — 기본 목록으로 프로브 없이 쓴다 (Issue780 ①)")
if orca and not EXE_OK:
    skip("C3 절")
if orca and EXE_OK:
    st, log = fresh_state()
    res = orca.sync(ROWS, app=make_app("1.4.271"), home=HOME)
    check(f"기본 known 으로 ok ({res.get('status')})", res.get("status") == "ok")
    check("확인된 판은 프로브 표기 없음", not res.get("probe") and not res.get("probe_note"))

print("D. 실패 격리")
if orca and not EXE_OK:
    skip("D 절")
if orca and EXE_OK:
    st, log = fresh_state()
    os.environ["FAKE_ORCA_MODE"] = "fail"
    try:
        res = orca.sync(ROWS, app=APP_OK, home=HOME, known=("1.4.258",))
        raised = False
    except Exception:
        res, raised = {}, True
    check("Orca 미실행 실패가 예외로 새지 않음", not raised)
    check(f"상태 error + 사유 기록 ({res.get('status')}: {res.get('reason')})",
          res.get("status") == "error" and "runtime_unavailable" in (res.get("reason") or ""))
    os.environ["FAKE_ORCA_MODE"] = "hang"
    t0 = time.time()
    res = orca.sync(ROWS, app=APP_OK, home=HOME, known=("1.4.258",), timeout=1)
    check(f"시간 초과는 1초 남짓에 끊고 error ({time.time() - t0:.1f}s)",
          time.time() - t0 < 5 and res.get("status") == "error" and "시간 초과" in (res.get("reason") or ""))
    os.environ["FAKE_ORCA_MODE"] = "ok"

# main() 에서의 배선 — 다른 단계 호출을 기록한다
STEPS = []


def run_main(argv, editors, app, mode="ok"):
    del STEPS[:]
    os.environ["FAKE_ORCA_MODE"] = mode
    os.environ["FPM_ORCA_APP"] = app
    with open(sync.PROJECTS_MD, "w", encoding="utf-8") as f:
        f.write("| id | 경로 | 이모지 | color |\n|:-|:-|:-|:-|\n"
                "| 1 | `/Users/tester/_git/___pm` | 📋 | #aabbcc |\n")
    sync.target_editors = lambda: list(editors)
    sync.gen_projects = lambda rows: STEPS.append("gen")
    sync.update_editors = lambda rows: STEPS.append("editors")
    sync.run_iterm = lambda: STEPS.append("iterm")
    sync.run_identity = lambda: STEPS.append("identity")
    sync.run_attr_check = lambda: STEPS.append("attr")
    saved = sys.argv
    sys.argv = ["fpm-projects-sync", "--no-reverse"] + argv
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            sync.main()
    finally:
        sys.argv = saved
    return buf.getvalue()


print("D'. main 배선 — 실패해도 뒤 단계가 돈다")
st, log = fresh_state()
if EXE_OK:
    out = run_main([], ["vscode", "orca"], APP_OK, mode="fail")
    check(f"Orca 실패 뒤에도 iterm·identity·attr 진행 ({STEPS})",
          STEPS[-3:] == ["iterm", "identity", "attr"] and "editors" in STEPS)
    check("동기 결과에 Orca 실패가 적힘", "Orca" in out and "runtime_unavailable" in out)
    check("완료 줄이 남음", "fpm-projects-sync 완료" in out)
else:
    skip("D' 절")

print("E. 대상 선택")
st, log = fresh_state()
out = run_main([], ["vscode", "zed"], APP_OK)
check("enabled_editors 에 orca 없음 → Orca 호출 0", calls(log) == [])
out = run_main(["--index-only"], ["vscode", "orca"], APP_OK)
check("--index-only → Orca 호출 0", calls(log) == [] and STEPS == ["gen"])
out = run_main([], ["orca"], os.path.join(TMP, "none", "Orca.app"))
check("앱 부재 → 호출 없이 사유 남기고 건너뜀", calls(log) == [] and "Orca" in out and "없음" in out)
if EXE_OK:
    out = run_main([], ["vscode", "orca"], APP_OK)
    check("orca 켜짐 + 확인된 판 → list·update 호출",
          [c["req"]["method"] for c in calls(log)][:2] == ["repo.list", "repo.update"])
else:
    skip("E orca 켜짐 + 확인된 판")
check("판 목록은 data/editor.yml orca_versions 로 넓힐 수 있음(기본 1.4.258)",
      "1.4.258" in getattr(orca, "KNOWN_VERSIONS", ()) if orca else False)

print("G. (Issue762_6) worktree 보이기 설정 — 기본은 손대지 않음")
if orca:
    R = [dict(r) for r in REPOS0]
    R[0]["externalWorktreeVisibility"] = "hide"
    R[0]["worktreeVisibilitySourcePreferences"] = {"builtIn": {"gsd": "show"}}
    R[2]["externalWorktreeVisibility"] = "show"
    R[2]["worktreeVisibilitySourcePreferences"] = {"builtIn": {"claude": "show"}}
    p = orca.plan(ROWS, R, home=HOME)
    check("키 없음(None) → worktree 변경 0", p.get("wt_changes") == [])
    p = orca.plan(ROWS, R, home=HOME, wt_vis="show")
    wt = {c["repo"]["id"]: c["updates"] for c in p.get("wt_changes", [])}
    check(f"show → 등록 repo 중 다른 것만(r3·r7, r1 은 이미 show) ({sorted(wt)})", sorted(wt) == ["r3", "r7"])
    check("외부 worktree + Claude Code worktree(builtIn.claude) 둘 다, 다른 선호(gsd)는 보존",
          wt.get("r3") == {"externalWorktreeVisibility": "show",
                           "worktreeVisibilitySourcePreferences": {"builtIn": {"gsd": "show", "claude": "show"}}})
    check("미등록 repo 는 손대지 않음", "rx" not in wt)
    check("알 수 없는 값 → 무시", orca.plan(ROWS, R, home=HOME, wt_vis="maybe").get("wt_changes") == [])
if orca and not EXE_OK:
    skip("G 호출 절")
if orca and EXE_OK:
    st, log = fresh_state(R)
    res = orca.sync(ROWS, app=APP_OK, home=HOME, known=("1.4.258",), wt_vis="show")
    ups = [c["req"]["params"] for c in calls(log) if c["req"]["method"] == "repo.update"]
    check(f"확인된 판 → worktree 갱신 호출 2 · 결과 wt_changed 2 ({res.get('wt_changed')})",
          sum(1 for u in ups if "externalWorktreeVisibility" in u["updates"]) == 2 and res.get("wt_changed") == 2)
    st, log = fresh_state([{"id": r["id"], "path": r["path"]} for r in R])
    res = orca.sync(ROWS, app=APP_NEW, home=HOME, known=("1.4.258",), wt_vis="show")
    check("미확인 판 + 모양 불일치 → worktree 도 쓰지 않음", [c["req"]["method"] for c in calls(log)] == ["repo.list"])
    check("요약 줄에 worktree 보이기 표기", any("worktree" in ln for ln in orca.summary_lines(
        orca.sync(ROWS, app=APP_OK, home=HOME, known=("1.4.258",), wt_vis="show"))))

print("F. 다리 JS")
bridge =os.path.join(REPO, "sh", "orca-badge-rpc.js")
check("sh/orca-badge-rpc.js 존재", os.path.isfile(bridge))
if os.path.isfile(bridge):
    src = open(bridge, encoding="utf-8").read()
    check("앱 경로 기준으로 runtime-client.js 를 싣는다",
          "app.asar.unpacked/out/cli/runtime-client.js" in src and "process.argv[2]" in src)
    check("메서드 허용 목록 — repo.list·repo.update·repo.reorder 만",
          all(m in src for m in ("'repo.list'", "'repo.update'", "'repo.reorder'")))
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", bridge], capture_output=True, text=True)
        check(f"node --check 통과 {r.stderr.strip()[:80]}", r.returncode == 0)

print("H. (Issue772) 다리 JS 신·구 모듈 경로 — Orca 1.4.266 에서 runtime-client.js → runtime/client.js 로 이동")
RPC_STUB = ("class RuntimeClient { async call(m, p) { return { result: { via: %s, method: m } }; } }\n"
            "module.exports = { RuntimeClient };\n")


def make_bundle(tag, rel):
    app = os.path.join(TMP, "bridge-" + tag, "Orca.app")
    d = os.path.join(app, "Contents", "Resources", "app.asar.unpacked", "out", "cli")
    full = os.path.join(d, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(RPC_STUB % json.dumps(rel))
    with open(os.path.join(app, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump({"CFBundleShortVersionString": "x." + tag}, f)
    return app


def bridge_call(app, method="repo.list"):
    r = subprocess.run([shutil.which("node"), bridge, app], input=json.dumps({"method": method, "params": {}}),
                       capture_output=True, text=True, timeout=20)
    try:
        return r.returncode, json.loads((r.stdout.strip().splitlines() or [""])[-1])
    except ValueError:
        return r.returncode, {}


if shutil.which("node") and os.path.isfile(bridge):
    rc, out = bridge_call(make_bundle("new", "runtime/client.js"))
    check(f"새 경로(runtime/client.js)만 있는 번들 → 호출 성공 ({out})",
          rc == 0 and out.get("ok") and out["result"].get("via") == "runtime/client.js")
    rc, out = bridge_call(make_bundle("old", "runtime-client.js"))
    check(f"옛 경로(runtime-client.js)만 있는 번들 → 계속 성공 ({out})",
          rc == 0 and out.get("ok") and out["result"].get("via") == "runtime-client.js")
    appb = make_bundle("both", "runtime/client.js")
    with open(os.path.join(appb, "Contents", "Resources", "app.asar.unpacked", "out", "cli", "runtime-client.js"),
              "w", encoding="utf-8") as f:
        f.write(RPC_STUB % json.dumps("runtime-client.js"))
    rc, out = bridge_call(appb)
    check(f"둘 다 있으면 새 경로 우선 ({out})", rc == 0 and out.get("result", {}).get("via") == "runtime/client.js")
    none = os.path.join(TMP, "bridge-none", "Orca.app")
    os.makedirs(os.path.join(none, "Contents", "Resources", "app.asar.unpacked", "out", "cli"), exist_ok=True)
    with open(os.path.join(none, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump({"CFBundleShortVersionString": "7.7.7"}, f)
    rc, out = bridge_call(none)
    err = out.get("error", "")
    check(f"둘 다 없으면 실패 문구에 시도한 경로 둘 + 판 번호 ({err})",
          rc == 1 and not out.get("ok") and "runtime/client.js" in err and "runtime-client.js" in err and "7.7.7" in err)
else:
    skip_node = "node 없음 또는 다리 JS 없음"
    print(f"  SKIP H 절 — {skip_node}")

print("J. (Issue772) 1.4.266 확인된 판 — repo.list·update·reorder 응답 모양 실측(2026.11.22, 실 Orca 1.4.266)")
check("KNOWN_VERSIONS 에 1.4.266 (list→{repos} · update→{repo} · reorder→{status:applied} 실측)",
      "1.4.266" in getattr(orca, "KNOWN_VERSIONS", ()) if orca else False)
check("KNOWN_VERSIONS 에 1.4.271 (Issue780 · 실 Orca 1.4.271 실측 2026.11.24: list→{repos} · update no-op→{repo} 값 보존 · reorder no-op→{status:applied})",
      "1.4.271" in getattr(orca, "KNOWN_VERSIONS", ()) if orca else False)
check("옛 확인 판 1.4.258 도 유지", "1.4.258" in getattr(orca, "KNOWN_VERSIONS", ()) if orca else False)

print("I. (Issue772) --help / -h 는 부작용 0 으로 usage 만")
for flag in ("--help", "-h"):
    base = os.path.join(TMP, "help-base" + flag.strip("-"))
    os.makedirs(base, exist_ok=True)
    env = dict(os.environ, FPM_BASE=base)
    r = subprocess.run([sys.executable, os.path.join(REPO, "sh", "fpm-projects-sync"), flag],
                       capture_output=True, text=True, env=env, timeout=30, cwd=base)
    check(f"{flag}: rc 0 · usage 출력 ({r.returncode}, {r.stdout[:60].strip()!r}{r.stderr[-80:].strip()!r})",
          r.returncode == 0 and "usage" in r.stdout.lower())
    check(f"{flag}: 동기 단계 출력 없음", not any(t in r.stdout for t in ("[1/4]", "[2/4]", "[orca]", "[3/4]", "[4/4]", "완료")))
    check(f"{flag}: FPM_BASE 아래 아무 것도 만들지 않음", sorted(os.listdir(base)) == [])
out = None
try:
    st, log = fresh_state()
    out = run_main(["--help"], ["vscode", "orca"], APP_OK)
except SystemExit:
    pass
check("in-process --help → 어떤 단계도 호출하지 않음", STEPS == [] and calls(log) == [])
check("알 수 없는 인자는 rc 2 + usage(조용히 동기를 돌지 않음)",
      subprocess.run([sys.executable, os.path.join(REPO, "sh", "fpm-projects-sync"), "--bogus"],
                     capture_output=True, text=True, env=dict(os.environ, FPM_BASE=os.path.join(TMP, "help-basehelp")),
                     timeout=30).returncode == 2)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n결과: {PASS} pass / {FAIL} fail" + (f" / {SKIP} skip" if SKIP else ""))
sys.exit(1 if FAIL else 0)
