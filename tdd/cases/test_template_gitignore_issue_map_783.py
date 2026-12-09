"""template-gitignore-issue-map — 신규 prj 템플릿 .gitignore 가 재생성 산출물 Issue_map.htm 을 무시한다 (Issue783 B8).

  python3 tdd/cases/test_template_gitignore_issue_map_783.py

  배경 (jm4 2026-12-07 · prj104 «111» 생성 실측): hub `/issue-map` 은 맵이 없으면 생성기로 바로 만든다(prj1#Issue769 bootstrap).
    새 prj 는 hub 에서 이슈맵을 한 번만 열어도 작업트리에 `?? Issue_map.htm` 이 생긴다 — prj1 은 이 파일을
    «Issue.md 로부터 재생성되는 산출물» 로 무시하는데(.gitignore · prj1#Issue286) 템플릿에는 그 줄이 없었다.
  ① data/template/gitignore 에 `Issue_map.htm` 줄이 있다
  ② 템플릿으로 만든 git repo 에서 Issue_map.htm 이 실제로 무시된다(git check-ignore)
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TPL = os.path.join(ROOT, 'data', 'template', 'gitignore')
fails = []


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


lines = [l.strip() for l in open(TPL, encoding='utf-8')]
check('Issue_map.htm' in lines, '① 템플릿 gitignore 에 Issue_map.htm 줄')
with tempfile.TemporaryDirectory() as t:
    subprocess.run(['git', 'init', '-q', t], check=True)
    shutil.copy(TPL, os.path.join(t, '.gitignore'))
    open(os.path.join(t, 'Issue_map.htm'), 'w').write('<html></html>')
    r = subprocess.run(['git', '-C', t, 'check-ignore', '-q', 'Issue_map.htm'])
    check(r.returncode == 0, f'② 템플릿 repo 에서 Issue_map.htm 무시 (check-ignore rc {r.returncode})')
print(f'\n{"FAIL " + str(len(fails)) if fails else "PASS"}')
sys.exit(1 if fails else 0)
