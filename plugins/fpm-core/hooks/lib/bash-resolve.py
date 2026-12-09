#!/usr/bin/env python3
"""bash-resolve.py — `.sh` 를 파이썬에서 돌릴 때 쓸 bash 인터프리터 해석의 **단일 지점** (prj3#Issue1219).

⚠️ 글로벌 SCAR — 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후).
소비처: hooks/fbot-state.py `pty_presence` (`[bash, ptyhost.sh, "list"]`) · hooks/fbot-chief-report.py·fbot-inbox.py·lib/fbot-cost-guard.py (`argv_for`, prj3#Issue1225)

왜 한 곳인가 — Windows 는 shebang 을 해석하지 않아 `subprocess.run([x.sh, …])` 직접 exec 가 OSError 가 된다.
인터프리터를 명시하되, Windows 의 PATH 첫 `bash` 는 **WSL 런처**(`System32\\bash.exe`)일 수 있어 `shutil.which` 로 고르지 않는다.
Git Bash 절대경로를 한 곳에서 해석한다(prj1 `consumer_win_bash` 는 원격 cmd 인자용 문자열이라 파이썬이 못 쓴다 — 후보 목록만 맞췄다).

해석 순서
  1. `FPM_BASH` — 파일이 실제로 있을 때만(없으면 무시하고 다음으로: 낡은 설정이 조용히 이기지 않게)
  2. Windows — `%ProgramFiles%`·`%ProgramFiles(x86)%`·`%LOCALAPPDATA%\\Programs` 의 `Git\\bin\\bash.exe`, 그다음 고정 기본 위치. WSL 런처는 후보가 아니다
  3. POSIX — `/bin/bash` 가 있으면 그것, 없으면 `bash`(PATH)
못 찾으면 None — 호출자는 «판정 불능» 으로 다룬다(WSL 로 폴백하지 않는다).

`argv_for(script, *args)` — `subprocess.run` 에 넘길 argv 의 단일 지점(prj3#Issue1225). `FBOT_*` env 로 주입되는 테스트 스텁은
shebang 이 bash 가 아닐 수 있으므로 **확장자가 `.sh` 일 때만** bash 로 감싼다. bash 를 못 찾으면 `[script, *args]` 그대로 돌려줘
호출자의 기존 실패 경로(OSError)가 받는다 — 여기서 조용히 삼키지 않는다.
"""
import os
import sys


def _win_join(root, *parts):
    return root.rstrip("\\/") + "\\" + "\\".join(parts)


def resolve_bash(env=None, is_windows=None, exists=None):
    env = os.environ if env is None else env
    win = (os.name == "nt") if is_windows is None else is_windows
    exists = exists or os.path.isfile
    cand = (env.get("FPM_BASH") or "").strip()
    if cand and exists(cand):
        return cand
    if win:
        roots = [env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("ProgramW6432")]
        paths = [_win_join(r, "Git", "bin", "bash.exe") for r in roots if r]
        if env.get("LOCALAPPDATA"):
            paths.append(_win_join(env["LOCALAPPDATA"], "Programs", "Git", "bin", "bash.exe"))
        paths += [r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe"]
        for p in paths:
            if exists(p):
                return p
        return None
    return "/bin/bash" if exists("/bin/bash") else "bash"


def argv_for(script, *args, env=None, is_windows=None, exists=None):
    if str(script).lower().endswith(".sh"):
        bash = resolve_bash(env=env, is_windows=is_windows, exists=exists)
        if bash:
            return [bash, script, *args]
    return [script, *args]


if __name__ == "__main__":
    b = resolve_bash()
    print(b or "")
    sys.exit(0 if b else 1)
