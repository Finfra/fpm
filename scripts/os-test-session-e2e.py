#!/usr/bin/env python3
"""os-test-session-e2e.py — 설치 직후 세션 e2e 판정 (Issue705 · plan S2-c · 페이로드 단계 9c)

묻는 것: *"깔고 나서 실제 세션이 hook 을 돌리는가 — 세션 시작 · 질문 · Stop."* 9b(hook_smoke)가 «hook 을 따로 돌려 rc 를 본다» 면
이 단계는 «진짜 claude 세션 한 번이 hook 을 발화시키는가» 를 본다. 빈 임시 프로젝트 폴더에서 `claude -p`(haiku, 한 줄)를 1회 돈다.

판정 재료(관측 가능한 부작용만):
  start  SessionStart hook 이 hooks.json 에 등록된 수만큼 exit 0 으로 발화 — stream-json `hook_response` 이벤트(--include-hook-events)
  stop   Stop hook 도 같다
  ups    UserPromptSubmit 발화 수 (보조 지표 — 판정에 쓰지 않는다)
  ask    질문 가로채기. `-p` 모드에는 AskUserQuestion 도구가 없어 모델이 질문을 못 한다(2026-11-01 실측) — 그래서 두 고리를 따로 본다:
           ① 프롬프트의 `..ask` 를 UserPromptSubmit 트리거(fpm-hub-trigger)가 읽어 플래그(~/.claude/.hub-active/<md5(cwd)[:8]>)를 남겼는가
           ② 등록된 PreToolUse(AskUserQuestion) hook 에 합성 입력을 넣었을 때 폼 회수 deny 가 나오는가(실 hub 호출 포함)
         ①이 비면 플래그를 합성해 ②를 마저 본다 — 어느 고리가 끊겼는지 `flag=trigger|synth` · `intercept=…` 로 같이 남긴다.
출력: `FPMT session_e2e=ok|FAIL|ERROR start=<ok>/<등록> ask=deny|FAIL(<사유>) stop=<ok>/<등록> ups=<ok>/<등록> claude_rc=<n> flag=… intercept=…`
exit: 0 ok · 1 FAIL(후보 결함) · 2 ERROR(판정 불가 — claude 가 못 돌았다·API 오류(인증 만료 등)로 턴이 죽었다·hooks.json 없음. 후보의 FAIL 로 세지 않는다)

사용: os-test-session-e2e.py --plugin-root <설치된 fpm-core 루트> [--claude claude] [--proj DIR] [--out DIR] [--timeout 120] [--isolate]
  --isolate: `--setting-sources project --plugin-dir <root>` 로 사용자 설정을 배제(로컬 점검용 — 원격 단계는 «설치된 것» 을 보려고 쓰지 않는다)
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPT = ("..ask fpm-session-e2e. This is an automated install check; AskUserQuestion is unavailable here, "
          "so do not call any tool. Reply with the single word ok.")  # ASCII 만 — 비 UTF-8 로케일의 hook 정규식 대비


def _smoke():
    """hook-smoke-empty-home.py 의 find_bash·event_input·load_entries 를 재사용(재구현 금지)."""
    spec = importlib.util.spec_from_file_location("hook_smoke_empty_home", os.path.join(HERE, "hook-smoke-empty-home.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def emit(verdict, start, ask, stop, extra, rc):
    print("FPMT session_e2e=%s start=%s ask=%s stop=%s%s" % (verdict, start, ask, stop, (" " + extra) if extra else ""))
    sys.stdout.flush()
    return rc


def error(reason, claude_rc="-"):
    return emit("ERROR", "?", "?", "?", "claude_rc=%s reason=%s" % (claude_rc, reason), 2)


def run_claude(argv, cwd, out_stream, out_err, timeout):
    """claude 를 파일로 받아 돈다(파이프면 시간 초과 뒤 손자 프로세스가 파이프를 쥐어 멈춘다). → (rc, timed_out)"""
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x00000200  # CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    with open(out_stream, "wb") as fo, open(out_err, "wb") as fe:
        p = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, **kw)
        try:
            return p.wait(timeout=timeout), False
        except subprocess.TimeoutExpired:
            try:
                if os.name == "nt":
                    p.kill()
                else:
                    os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                p.kill()
            p.wait()
            return 124, True


def parse_stream(path):
    events = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.strip()
            if not ln.startswith("{"):
                continue
            try:
                events.append(json.loads(ln))
            except ValueError:
                pass
    return events


def hook_ok(e):
    ec = e.get("exit_code")
    return (ec == 0) if ec is not None else (e.get("outcome") == "success")


def flag_paths(cwds):
    base = os.path.join(os.environ.get("HOME") or os.path.expanduser("~"), ".claude", ".hub-active")
    seen, out = set(), []
    for c in cwds:
        if not c:
            continue
        p = os.path.join(base, hashlib.md5(c.encode("utf-8")).hexdigest()[:8])
        if p not in seen:
            seen.add(p)
            out.append((p, c))
    return out


def classify_intercept(rc, stdout):
    if rc == 124:
        return "timeout"
    if rc != 0:
        return "error(rc=%s)" % rc
    s = stdout.strip()
    if not s:
        return "no_intercept"
    try:
        d = json.loads(s.splitlines()[-1] if not s.startswith("{") or "\n" not in s else s)
    except ValueError:
        try:
            d = json.loads(s)
        except ValueError:
            return "other"
    h = d.get("hookSpecificOutput", {}) if isinstance(d, dict) else {}
    if h.get("permissionDecision") != "deny":
        return "other"
    return "hub_down" if "미가용" in (h.get("permissionDecisionReason") or "") else "deny"


def run_intercept(smoke, root, entry, sid, cwd, transcript):
    event, matcher, command = entry
    env = {k: v for k, v in os.environ.items() if k not in smoke.STRIP_ENV}
    env.update(CLAUDE_PLUGIN_ROOT=root, HOOK_SAY_SILENT="1", CLAUDE_CODE_SESSION_ID=sid)
    cmd = command.replace("${CLAUDE_PLUGIN_ROOT}", root.replace("\\", "/") if os.name == "nt" else root)
    payload = json.dumps(smoke.event_input(event, matcher, sid, cwd, transcript))
    try:
        p = subprocess.run([smoke.find_bash(), "-c", cmd], input=payload, capture_output=True, text=True,
                           env=env, cwd=cwd, timeout=60)
        return classify_intercept(p.returncode, p.stdout), p.stdout
    except subprocess.TimeoutExpired:
        return "timeout", ""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plugin-root", required=True)
    ap.add_argument("--claude", default="claude")
    ap.add_argument("--proj", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--isolate", action="store_true")
    a = ap.parse_args()

    root = os.path.abspath(a.plugin_root)
    smoke = _smoke()
    try:
        entries = smoke.load_entries(root)
    except (OSError, ValueError):
        return error("no_hooks_json")
    want = {}
    for ev, _m, _c in entries:
        want[ev] = want.get(ev, 0) + 1
    if not want.get("SessionStart") or not want.get("Stop"):
        return error("hooks_json_lacks_SessionStart_or_Stop")
    ask_entries = [e for e in entries if e[0] == "PreToolUse" and "AskUserQuestion" in (e[1] or "")]

    own_proj = not a.proj
    proj = a.proj or tempfile.mkdtemp(prefix="fpm-session-e2e-")
    os.makedirs(proj, exist_ok=True)
    out = a.out or proj
    os.makedirs(out, exist_ok=True)
    stream, errf = os.path.join(out, "session-e2e.jsonl"), os.path.join(out, "session-e2e.err")
    flags_made = []
    try:
        exe = shutil.which(a.claude) or a.claude
        argv = [exe, "-p", PROMPT, "--model", "haiku", "--output-format", "stream-json", "--verbose",
                "--include-hook-events", "--no-session-persistence", "--max-budget-usd", "0.5"]
        if a.isolate:
            argv += ["--setting-sources", "project", "--plugin-dir", root]
        t0 = time.time()
        try:
            crc, timed_out = run_claude(argv, proj, stream, errf, a.timeout)
        except OSError as e:
            return error("claude_exec_failed(%s)" % e.__class__.__name__)
        events = parse_stream(stream)
        init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
        resp = [e for e in events if e.get("type") == "system" and e.get("subtype") == "hook_response"]
        if timed_out:
            return error("timeout(%ss)" % a.timeout, "timeout")
        if init is None and not resp:
            return error("claude_no_events", crc)  # 옵션 미지원·미로그인 등 — 후보의 결함이 아니라 판정 불가
        # 턴이 API 오류(인증 만료 등)로 죽으면 Stop 이 안 돈다 — 후보 결함이 아니라 판정 불가(S705a2 jma 실측:
        # «OAuth session expired», terminal_reason=api_error, error=authentication_failed)
        res = next((e for e in reversed(events) if e.get("type") == "result"), None)
        api_err = next((e.get("error") for e in events if isinstance(e.get("error"), str) and e.get("error")), None)
        if res is not None and res.get("is_error") and (res.get("terminal_reason") == "api_error" or api_err):
            return error("api_error(%s)" % (api_err or res.get("terminal_reason") or "unknown"), crc)

        def count(ev):
            return sum(1 for e in resp if (e.get("hook_event") or e.get("hook_name")) == ev and hook_ok(e))

        n_start, n_stop, n_ups = count("SessionStart"), count("Stop"), count("UserPromptSubmit")
        w_start, w_stop, w_ups = want.get("SessionStart", 0), want.get("Stop", 0), want.get("UserPromptSubmit", 0)
        sid = (init or {}).get("session_id") or "e2e-session"
        cwd = (init or {}).get("cwd") or os.path.realpath(proj)

        # ── ask: ① 트리거가 남긴 플래그 ② PreToolUse 인터셉트 합성 실행 ──
        cands = flag_paths([cwd, os.path.realpath(proj), os.path.abspath(proj)])
        have = [(p, c) for p, c in cands if os.path.isfile(p)]
        flag_src = "trigger" if have else "synth"
        if not have:
            p, c = cands[0]
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(c)
            flags_made.append(p)
        else:
            flags_made.extend(p for p, _ in have)
        if ask_entries:
            transcript = os.path.join(out, "session-e2e-transcript.jsonl")
            open(transcript, "w").close()
            icept, raw = run_intercept(smoke, root, ask_entries[0], sid, cwd, transcript)
        else:
            icept, raw = "no_entry", ""
        if icept != "deny":
            ask = "FAIL(%s)" % icept
        elif flag_src != "trigger":
            ask = "FAIL(no_flag)"  # ..ask 트리거(UserPromptSubmit)가 플래그를 남기지 않았다 — 인터셉트는 위에서 따로 판정됨
        else:
            ask = "deny"

        ok = n_start >= w_start and n_stop >= w_stop and ask == "deny"
        summary = {"start": [n_start, w_start], "stop": [n_stop, w_stop], "ups": [n_ups, w_ups], "ask": ask,
                   "flag": flag_src, "intercept": icept, "claude_rc": crc, "elapsed": round(time.time() - t0, 1),
                   "cwd": cwd, "session_id": sid}
        with open(os.path.join(out, "session-e2e.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
        extra = "ups=%d/%d claude_rc=%s flag=%s intercept=%s" % (n_ups, w_ups, crc, flag_src, icept)
        return emit("ok" if ok else "FAIL", "%d/%d" % (n_start, w_start), ask.replace(" ", "_"),
                    "%d/%d" % (n_stop, w_stop), extra, 0 if ok else 1)
    finally:
        for p in flags_made:  # 임시 프로젝트의 플래그가 남으면 그 폴더의 이후 AskUserQuestion 을 가로챈다
            try:
                os.remove(p)
            except OSError:
                pass
        if own_proj:
            shutil.rmtree(proj, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
