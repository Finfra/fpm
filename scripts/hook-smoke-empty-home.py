#!/usr/bin/env python3
"""빈 HOME 등록 hook 스모크 (Issue682 · Req8 plan S0-e · B1).

fpm-core 플러그인의 hooks.json 에 등록된 진입점 전부를, 이벤트별 최소 입력 JSON 으로
`HOME=<빈 폴더>` 에서 실행한다. 첫 설치 사용자(~/.claude 가 비어 있음)의 첫 세션을 흉내 낸다.

판정 — rc 만 보지 않는다(rc=0 거짓 PASS 방지):
  * rc != 0                                  → fail
  * stderr 에 `No such file`·`command not found`·`unbound variable`·`Traceback` → fail
    (hook 은 실패를 삼키고 rc=0 으로 끝나는 경우가 많다 — 형제 자산 누락이 여기서만 보인다)

fpm-do 진입점 (Issue692 P5): hooks.json 에 없는 번들 실행체 `bin/fpm-do` 도 별도 진입점으로 돈다.
  `HOME=<빈 폴더>` 에서 `fpm-do --help` rc=0 + 같은 stderr 판정. 대상이 «fpm-core 번들»(.claude-plugin/plugin.json
  name=fpm-core)인데 bin/fpm-do 가 없으면 skip 이 아니라 **FAIL(누락)** 이다 — 침묵 통과 금지.
  번들이 아닌 루트(테스트 fixture 등)는 대상이 아니라 건너뛰고 그 사실을 한 줄 남긴다.

부작용 차단:
  * HOME·TMPDIR 를 임시 폴더로 — 사용자 상태(~/.claude·aoa-memory DB)를 건드리지 않는다
  * HTM_SERVER_PORT 를 닫힌 포트로 — 운영 hub(:9876)에 가짜 세션을 등록하지 않는다
  * HOOK_SAY_SILENT=1 — 음성 알림 억제
  * AOA_MEMORY_DIR·FBOT_* 등 결속 env 제거

사용:
  python3 scripts/hook-smoke-empty-home.py                       # 정본 번들(plugins/fpm-core)
  python3 scripts/hook-smoke-empty-home.py --root <플러그인 루트>  # 미러 사본 등
  python3 scripts/hook-smoke-empty-home.py --json
종료 코드: 0 = 전건 통과 · 1 = 하나 이상 실패 · 2 = 사용법·입력 오류
python3 표준 라이브러리만 쓴다(3 OS).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.normpath(os.path.join(HERE, "..", "plugins", "fpm-core"))
STDERR_FAIL = re.compile(r"No such file|command not found|unbound variable|Traceback \(most recent call last\)")
CLOSED_PORT = "59"  # 예약 포트 — 리스너가 없어 hub 호출은 즉시 실패한다
TIMEOUT = 20
STRIP_ENV = ("AOA_MEMORY_DIR", "FBOT_ID", "FBOT_FLOW", "FBOT_TASK", "FPM_BASE",
             "CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR")


def find_bash():
    """hook 을 돌릴 bash 경로 — Windows 네이티브 python 에서 subprocess 의 "bash" 는 CreateProcess 규칙상
    System32 의 WSL 스텁(bash.exe)을 먼저 잡아 전 hook 이 rc=1 로 죽는다(Issue691). shutil.which 는 PATH 순서를 따르므로
    Git Bash 를 먼저 찾고, WSL 스텁(System32)은 건너뛴다."""
    if os.name != "nt":
        return "bash"
    cands = []
    for d in os.environ.get("PATH", "").split(os.pathsep):
        c = os.path.join(d, "bash.exe")
        if d and os.path.isfile(c) and "system32" not in d.lower():
            cands.append(c)
    for pf in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432")):
        if pf:
            cands.append(os.path.join(pf, "Git", "bin", "bash.exe"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return "bash"


def event_input(event, matcher, sid, cwd, transcript):
    base = {"session_id": sid, "transcript_path": transcript, "cwd": cwd,
            "hook_event_name": event, "permission_mode": "default"}
    tool = (matcher or "").split("|")[0]
    if tool in ("", "*"):
        tool = "Bash"
    tool_inputs = {
        "AskUserQuestion": {"questions": [{"question": "smoke?", "header": "smoke", "multiSelect": False,
                                            "options": [{"label": "a", "description": "a"},
                                                        {"label": "b", "description": "b"}]}]},
        "Agent": {"description": "smoke", "prompt": "smoke", "subagent_type": "general-purpose"},
        "Edit": {"file_path": os.path.join(cwd, "smoke.md"), "old_string": "a", "new_string": "b"},
        "SendMessage": {"to": "smoke", "message": "smoke"},
        "Bash": {"command": "true", "description": "smoke"},
    }
    if event == "PreToolUse":
        base.update(tool_name=tool, tool_input=tool_inputs.get(tool, {}))
    elif event == "PostToolUse":
        base.update(tool_name=tool, tool_input=tool_inputs.get(tool, {}), tool_response={"success": True})
    elif event == "Stop":
        base.update(stop_hook_active=False)
    elif event == "SessionStart":
        base.update(source="startup")
    elif event == "SessionEnd":
        base.update(reason="other")
    elif event == "UserPromptSubmit":
        base.update(prompt="smoke")
    elif event in ("SubagentStart", "SubagentStop"):
        base.update(agent_id="smoke-agent", agent_type="general-purpose")
        if event == "SubagentStop":
            base.update(stop_hook_active=False)
    return base


def load_entries(root):
    path = os.path.join(root, "hooks", "hooks.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for event, groups in data.get("hooks", {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                if h.get("type", "command") == "command":
                    out.append((event, g.get("matcher", ""), h["command"]))
    return out


def run_one(root, event, matcher, command):
    home = tempfile.mkdtemp(prefix="fpm-smoke-home-")
    try:
        cwd = os.path.join(home, "proj")
        os.makedirs(cwd)
        transcript = os.path.join(home, "transcript.jsonl")
        open(transcript, "w").close()
        sid = "smoke-" + uuid.uuid4().hex[:12]
        env = {k: v for k, v in os.environ.items() if k not in STRIP_ENV}
        env.update(HOME=home, TMPDIR=os.path.join(home, "tmp"), CLAUDE_PLUGIN_ROOT=root,
                   HTM_SERVER_PORT=CLOSED_PORT, HOOK_SAY_SILENT="1", CLAUDE_CODE_SESSION_ID=sid)
        os.makedirs(env["TMPDIR"])
        # bash -c 는 역슬래시를 이스케이프로 먹는다 — Windows 경로는 C:/… 로 넘긴다(Git Bash 가 그대로 해석)
        cmd = command.replace("${CLAUDE_PLUGIN_ROOT}", root.replace("\\", "/") if os.name == "nt" else root)
        payload = json.dumps(event_input(event, matcher, sid, cwd, transcript))
        try:
            p = subprocess.run([find_bash(), "-c", cmd], input=payload, capture_output=True, text=True,
                               env=env, cwd=cwd, timeout=TIMEOUT)
            rc, err = p.returncode, p.stderr
        except subprocess.TimeoutExpired:
            rc, err = 124, "timeout %ss" % TIMEOUT
        hits = sorted(set(m.group(0) for m in STDERR_FAIL.finditer(err)))
        ok = rc == 0 and not hits
        first = next((ln for ln in err.splitlines() if STDERR_FAIL.search(ln)), err.strip().splitlines()[0] if err.strip() else "")
        return {"event": event, "matcher": matcher, "hook": os.path.basename(cmd.split()[0]),
                "rc": rc, "stderr_hits": hits, "ok": ok, "detail": first.replace(home, "$HOME")[:240]}
    finally:
        shutil.rmtree(home, ignore_errors=True)


def is_bundle(root):
    """루트가 fpm-core 번들인가 — fpm-do 진입점은 번들에만 요구한다(fixture 루트는 대상 아님)."""
    try:
        with open(os.path.join(root, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            return json.load(f).get("name") == "fpm-core"
    except (OSError, ValueError):
        return False


def find_zsh():
    """fpm-do 는 zsh 스크립트다. Windows 네이티브 python 은 shebang 을 못 쓰므로 zsh 를 명시한다(Git for Windows 루트에 설치)."""
    return shutil.which("zsh")


def run_fpm_do(root):
    """번들 bin/fpm-do --help 를 빈 HOME 에서. 누락은 FAIL(rc=None) — skip 으로 새지 않는다."""
    base = {"event": "bin", "matcher": "-", "hook": "fpm-do"}
    path = os.path.join(root, "bin", "fpm-do")
    if not os.path.isfile(path):
        return dict(base, rc=None, stderr_hits=["MISSING"], ok=False,
                    detail="번들에 bin/fpm-do 없음 (누락 — Issue692 P3 번들 편입 필요)")
    argv = [path, "--help"]
    if os.name == "nt":
        zsh = find_zsh()
        if not zsh:
            return dict(base, rc=None, stderr_hits=["NO-ZSH"], ok=False,
                        detail="zsh 없음 — Windows 는 Git for Windows 루트에 zsh 설치 필요(fpm-do 요구)")
        argv = [zsh, path.replace("\\", "/"), "--help"]
    home = tempfile.mkdtemp(prefix="fpm-smoke-home-")
    try:
        cwd = os.path.join(home, "proj")
        os.makedirs(cwd)
        env = {k: v for k, v in os.environ.items() if k not in STRIP_ENV}
        env.update(HOME=home, USERPROFILE=home, TMPDIR=os.path.join(home, "tmp"), CLAUDE_PLUGIN_ROOT=root,
                   HTM_SERVER_PORT=CLOSED_PORT, HOOK_SAY_SILENT="1")
        os.makedirs(env["TMPDIR"])
        try:
            p = subprocess.run(argv, input="", capture_output=True, text=True, env=env, cwd=cwd, timeout=TIMEOUT)
            rc, err = p.returncode, p.stderr
        except (subprocess.TimeoutExpired, OSError) as e:
            rc, err = 124, "%s: %s" % (type(e).__name__, e)
        hits = sorted(set(m.group(0) for m in STDERR_FAIL.finditer(err)))
        ok = rc == 0 and not hits
        first = next((ln for ln in err.splitlines() if STDERR_FAIL.search(ln)), err.strip().splitlines()[0] if err.strip() else "")
        return dict(base, rc=rc, stderr_hits=hits, ok=ok, detail=first.replace(home, "$HOME")[:240])
    finally:
        shutil.rmtree(home, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=DEFAULT_ROOT, help="플러그인 루트(hooks/hooks.json 을 가진 폴더)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    if not os.path.isfile(os.path.join(root, "hooks", "hooks.json")):
        print("hooks/hooks.json 없음: %s" % root, file=sys.stderr)
        return 2
    results = [run_one(root, *e) for e in load_entries(root)]
    if is_bundle(root):
        results.append(run_fpm_do(root))
    elif not a.json:
        print("(bin/fpm-do 진입점: fpm-core 번들이 아닌 루트 — 대상 아님)")
    fails = [r for r in results if not r["ok"]]
    if a.json:
        print(json.dumps({"root": root, "total": len(results), "fail": len(fails), "results": results},
                         ensure_ascii=False, indent=2))
    else:
        for r in results:
            mark = "PASS" if r["ok"] else "FAIL"
            tail = "" if r["ok"] else "  rc=%s %s %s" % (r["rc"], ",".join(r["stderr_hits"]), r["detail"])
            print("%s %-16s %-28s %s%s" % (mark, r["event"], r["matcher"] or "-", r["hook"], tail))
        print("hook-smoke-empty-home: %d/%d 통과 (root=%s)" % (len(results) - len(fails), len(results), root))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
