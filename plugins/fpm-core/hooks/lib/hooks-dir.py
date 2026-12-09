#!/usr/bin/env python3
"""lib/hooks-dir.py — 훅 안내 문구의 hooks 디렉터리 해석 단일 지점 (prj3#Issue1196, prj3#Issue1192 2차)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

사고 — 훅이 사용자·봇에게 보여 주는 안내(`python3 ~/.claude/hooks/fbot-inbox.py reply …`)를 문구에 박아 두었다. 플러그인 전용
설치(prj3 체크아웃 없음·Windows)에는 그 경로가 없어, 안내대로 실행하면 실패한다(실행 줄은 prj3#Issue1192 1차에서 해소).

해석 순서: ① `$CLAUDE_PLUGIN_ROOT/hooks` 가 디렉터리면 그것 ② 아니면 이 파일 기준(`lib/` 의 부모 = hooks). HOME 아래면 `~` 로 줄여
낸다 — prj3 로컬은 `~/.claude/hooks` 그대로라 기존 문구·테스트가 불변이다. 셸 짝: `hooks-dir.sh`(같은 순서).

소비처는 importlib 로 싣는다(hooks 관행 — 하이픈 파일명):
    spec = importlib.util.spec_from_file_location("hooks_dir", os.path.join(HERE, "lib", "hooks-dir.py"))
    GUIDE = module.guide_dir()                 # 예: "~/.claude/hooks"
CLI: `python3 lib/hooks-dir.py` → guide_dir() 한 줄.
"""
import os

_SELF_HOOKS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hooks_dir(env=None, here=None) -> str:
    """실재하는 hooks 디렉터리 절대 경로 — PLUGIN_ROOT/hooks 우선, 없으면 자기 위치."""
    env = os.environ if env is None else env
    root = (env.get("CLAUDE_PLUGIN_ROOT") or "").strip()
    if root and os.path.isdir(os.path.join(root, "hooks")):
        return os.path.join(root, "hooks")
    return here or _SELF_HOOKS


def shown(path: str, home=None) -> str:
    """HOME 아래 경로를 `~` 표기로 — 안내 문구용(복사해 셸에 붙이면 그대로 펼쳐진다)."""
    home = (home if home is not None else os.path.expanduser("~")).rstrip("/")
    if home and path.startswith(home + "/"):
        return "~" + path[len(home):]
    return path


def guide_dir(env=None, here=None, home=None) -> str:
    return shown(hooks_dir(env, here), home)


if __name__ == "__main__":
    print(guide_dir())
