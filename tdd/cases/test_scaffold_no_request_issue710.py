"""scaffold-no-request — pm-new 신규 prj 초기화가 Request.md 를 기본 생성하지 않는다 (Issue710 · prj3#Issue1276).

  python3 tdd/cases/test_scaffold_no_request_issue710.py [대상 fpm-pm-new.md]
  ① 번들 commands/fpm-pm-new.md 1-4a 행 — «미존재 시만 생성» 이 없고 «허락» 조건이 있다
  ② scaffold-fill 치환 모드 — 템플릿 docs 를 복사한 general 신규 repo 에 Request.md 를 만들지 않는다
  ③ pm 스킬(.claude/skills/pm) — Request.md 를 생성 대상으로 안내하지 않는다

  근거: «Request.md 가 없는 repo 에는 사용자 허락 없이 Request.md·Req 를 만들지 않는다»(prj3#Issue1261 · 2026-11-01 사용자 결정).
  1-4a 의 원본 마스터는 prj3 `~/.claude/commands/fpm-pm-new.md` — 번들은 그 사본이라 이 테스트는 재동기 결과를 본다.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CMD = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'plugins', 'fpm-core', 'commands', 'fpm-pm-new.md')
FILL = os.path.join(ROOT, 'sh', 'fpm-scaffold-fill.py')
fails = []


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


txt = open(CMD, encoding='utf-8').read()
row = next((ln for ln in txt.splitlines() if re.match(r'^\|\s*1-4a\s*\|', ln)), '')
check(bool(row), '① 1-4a 행 존재')
check('Request.md' in row, '① 1-4a 행이 Request.md 를 다룬다')
check('미존재 시만 생성' not in row, '① 1-4a: «미존재 시만 생성»(기본 생성) 문구 없음')
check('허락' in row, '① 1-4a: 사용자 허락 조건 명시')

with tempfile.TemporaryDirectory() as t:
    # 템플릿 docs 복사 → 타입별 치환 모드 (test_scaffold_no_harness 와 같은 재현)
    base = os.path.join(t, 'new')
    os.makedirs(base)
    tpl = os.path.join(ROOT, 'data', 'template')
    for f in ('Issue.md', 'CLAUDE.md', 'noteForHuman.md'):
        if os.path.exists(os.path.join(tpl, f)):
            shutil.copy(os.path.join(tpl, f), base)
    for ty in ('general', 'web', 'mac'):
        r = os.path.join(t, ty)
        shutil.copytree(base, r)
        p = subprocess.run([sys.executable, FILL, r, '--name', 'fTest', '--desc', 'd', '--type', ty, '--prj', '99'],
                           capture_output=True, text=True, env=dict(os.environ, FPM_BASE=ROOT))
        check(p.returncode == 0, f'② {ty}: scaffold-fill rc 0 (rc={p.returncode}) {(p.stdout + p.stderr).strip()[-120:]}')
        check(not os.path.exists(os.path.join(r, 'Request.md')), f'② {ty}: Request.md 미생성')

skill = open(os.path.join(ROOT, '.claude', 'skills', 'pm', 'SKILL.md'), encoding='utf-8').read()
check(not re.search(r'Request\.md[^\n]*(생성|복사)', skill), '③ pm 스킬: Request.md 생성·복사 안내 없음')

print('FAIL %d' % len(fails) if fails else 'PASS')
sys.exit(1 if fails else 0)
