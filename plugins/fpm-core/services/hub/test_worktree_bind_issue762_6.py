#!/usr/bin/env python3
# test_worktree_bind_issue762_6.py — Issue762_6 회귀 테스트 (worktree 경계: worktree 폴더의 세션을 본 프로젝트로 묶기)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. 등록 프로젝트의 git worktree(등록 경로 **밖**에 만든 것 — Orca·Claude Code 구분 없음) 세션이 본 프로젝트 이름·색·이모지로 묶인다
#   B. worktree 가 아닌 미등록 폴더는 지금처럼 미등록 · 미등록 repo 의 worktree 도 미등록
#   C. git 이 없는 폴더·없는 경로에서 오류 없이 넘어간다
#   D. 여는 자리(`_resolve_project_root`)는 그대로 — worktree 세션의 열기가 본 repo 로 새지 않는다(작업 폴더를 연다)
#   E. 판정 결과 캐시 — 같은 폴더를 두 번 물어도 git 은 한 번
#
# 실행: python3 plugins/fpm-core/services/hub/test_worktree_bind_issue762_6.py
import os
import shutil
import subprocess
import sys
import tempfile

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


TD = os.path.realpath(tempfile.mkdtemp(prefix="wt-bind-762-6-"))


def git(*a, cwd=None):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                            GIT_COMMITTER_EMAIL="t@t"))


MAIN = os.path.join(TD, "proj-main")
OTHER = os.path.join(TD, "proj-unreg")
for d in (MAIN, OTHER):
    os.makedirs(d)
    git("init", "-q", "-b", "main", cwd=d)
    git("commit", "-q", "--allow-empty", "-m", "init", cwd=d)
WT = os.path.join(TD, "orca-workspaces", "proj-main", "feature-x")        # Orca 식 — 등록 경로 밖
os.makedirs(os.path.dirname(WT))
git("worktree", "add", "-q", "-b", "feature-x", WT, cwd=MAIN)
WT_SUB = os.path.join(WT, "sub", "dir")
os.makedirs(WT_SUB)
WT_OTHER = os.path.join(TD, "wt-of-unreg")
git("worktree", "add", "-q", "-b", "y", WT_OTHER, cwd=OTHER)
PLAIN = os.path.join(TD, "plain-folder")                                   # git 없음
os.makedirs(PLAIN)

ROWS = [{"id": "77", "name": "MainProj", "path": MAIN, "emoji": "🧪", "color": "#123456"}]
server._load_projects_list = lambda: ROWS

calls = []
_real_run = server.subprocess.run


def counting_run(cmd, *a, **k):
    if isinstance(cmd, list) and cmd[:1] == ["git"] and "worktree" in cmd:
        calls.append(cmd)
    return _real_run(cmd, *a, **k)


server.subprocess.run = counting_run

print("A. 등록 프로젝트의 worktree 세션 → 본 프로젝트로 묶임")
m = server.project_meta(WT)
check(f"worktree 폴더 이름 = 본 프로젝트 ({m.get('name')})", m.get("name") == "MainProj")
check("색 = 본 프로젝트 색", m.get("color") == "#123456")
check("이모지 = 본 프로젝트 이모지", m.get("emoji") == "🧪")
check("묶인 근거가 남는다(worktree_of = 본 작업트리)", m.get("worktree_of") == MAIN)
check("worktree 하위 폴더도 묶임", server.project_meta(WT_SUB).get("name") == "MainProj")
check("_project_emoji 도 같은 판정", server._project_emoji(WT) == "🧪")
check("본 프로젝트 자신은 종전대로(worktree_of 없음)",
      server.project_meta(MAIN).get("name") == "MainProj" and "worktree_of" not in server.project_meta(MAIN))

print("B. 묶지 않을 것은 묶지 않는다")
check("미등록 repo 의 worktree → 미등록(폴더 이름)", server.project_meta(WT_OTHER).get("name") == "wt-of-unreg")
check("미등록 repo 본체 → 미등록", server.project_meta(OTHER).get("name") == "proj-unreg")
check("미등록 repo 는 이모지 없음", server._project_emoji(WT_OTHER) == "")

print("C. git 없음·없는 경로 → 오류 없이 넘어감")
try:
    m = server.project_meta(PLAIN)
    check("git 없는 폴더 → 폴더 이름 · worktree_of 없음", m.get("name") == "plain-folder" and "worktree_of" not in m)
    m = server.project_meta(os.path.join(TD, "nope"))
    check("없는 경로 → 폴더 이름", m.get("name") == "nope")
except Exception as e:
    check(f"예외 없음 ({type(e).__name__}: {e})", False)
saved_path = os.environ.get("PATH", "")
os.environ["PATH"] = "/nonexistent"
server._worktree_main_cache.clear() if hasattr(server, "_worktree_main_cache") else None
try:
    check("git 실행 파일이 없어도 오류 없음", server.project_meta(WT).get("name") in ("feature-x", "MainProj"))
except Exception as e:
    check(f"git 부재 예외 없음 ({type(e).__name__}: {e})", False)
finally:
    os.environ["PATH"] = saved_path
    server._worktree_main_cache.clear() if hasattr(server, "_worktree_main_cache") else None

print("D. 여는 자리는 작업 폴더 그대로")
check("_resolve_project_root(worktree) 는 빈 값 — 열기는 본 repo 로 새지 않음", server._resolve_project_root(WT) == {})

print("E. 캐시")
del calls[:]
server.project_meta(WT_OTHER)
server.project_meta(WT_OTHER)
check(f"같은 폴더 두 번 → git worktree 호출 1번 ({len(calls)})", len(calls) == 1)

print("F. Windows 경로 표기 — git 은 C:/… 슬래시 표기, 세션 cwd 는 백슬래시")
import ntpath  # noqa: E402
import posixpath  # noqa: E402
PORC_WIN = ("worktree C:/Users/t/Main\nHEAD 0123\nbranch refs/heads/main\n\n"
            "worktree C:/Users/t/wt\nHEAD 4567\nbranch refs/heads/x\n")
try:
    f = server._worktree_main_from_porcelain
    check("F1 연결 worktree → 본 작업트리(백슬래시 정규화)",
          f(PORC_WIN, r"C:\Users\t\wt", ntpath) == r"C:\Users\t\Main")
    check("F2 본 작업트리 하위 폴더는 worktree 아님", f(PORC_WIN, r"C:\Users\t\Main\sub", ntpath) == "")
    check("F3 대소문자만 다른 본 작업트리 자신도 worktree 아님", f(PORC_WIN, r"c:\users\t\main", ntpath) == "")
    check("F4 이름이 겹치는 형제 폴더(Main2)는 하위가 아님",
          f(PORC_WIN, r"C:\Users\t\Main2", ntpath) == r"C:\Users\t\Main")
    PORC_POSIX = "worktree /u/t/Main/\nHEAD 0\n\nworktree /u/t/wt\n"
    check("F5 POSIX 종전 동작 유지(끝 슬래시 제거)", f(PORC_POSIX, "/u/t/wt", posixpath) == "/u/t/Main")
    check("F6 bare 는 묶지 않는다", f("worktree /u/t/b.git\nbare\n\nworktree /u/t/wt\n", "/u/t/wt", posixpath) == "")
except Exception as e:
    check(f"F 순수 판정 함수({type(e).__name__}: {e})", False)

server.subprocess.run = _real_run
shutil.rmtree(TD, ignore_errors=True)
print(f"\n결과: {PASS} pass / {FAIL} fail")
sys.exit(1 if FAIL else 0)
