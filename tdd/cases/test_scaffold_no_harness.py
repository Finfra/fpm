"""scaffold-no-harness — pm-new 스캐폴드가 Harness.md 를 만들지·채우지 않는다 (Issue670, Req5).

  python3 tdd/cases/test_scaffold_no_harness.py
  ① 신규 생성 원천 부재 — data/template/Harness.md · data/harness-defaults.yml
  ② scaffold-fill 치환 모드 — Harness.md 를 생성하지 않고, 있어도 토큰 치환·global layer 채움을 하지 않는다
  ③ --check — Harness.md 부재·빈 골격 어느 쪽도 오염으로 세지 않는다(rc 0)
  ④ pm 스킬 — Harness.md 를 템플릿 복사·치환·채움 대상으로 안내하지 않는다
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILL = os.path.join(ROOT, 'sh', 'fpm-scaffold-fill.py')
fails = []


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


def run(*args):
    p = subprocess.run([sys.executable, FILL, *args], capture_output=True, text=True,
                       env=dict(os.environ, FPM_BASE=ROOT))
    return p.returncode, p.stdout + p.stderr


check(not os.path.exists(os.path.join(ROOT, 'data', 'template', 'Harness.md')),
      '① data/template/Harness.md 부재')
check(not os.path.exists(os.path.join(ROOT, 'data', 'harness-defaults.yml')),
      '① data/harness-defaults.yml 부재')

with tempfile.TemporaryDirectory() as t:
    # 템플릿 docs 를 복사한 신규 프로젝트 — 스킬의 «data/template/* 복사» 단계 재현
    new = os.path.join(t, 'new')
    os.makedirs(new)
    tpl = os.path.join(ROOT, 'data', 'template')
    for f in ('Issue.md', 'CLAUDE.md', 'noteForHuman.md'):
        if os.path.exists(os.path.join(tpl, f)):
            shutil.copy(os.path.join(tpl, f), new)
    for ty in ('general', 'web', 'mac'):
        r = os.path.join(t, ty)
        shutil.copytree(new, r)
        rc, out = run(r, '--name', 'fTest', '--desc', 'd', '--type', ty, '--prj', '99')
        check(not os.path.exists(os.path.join(r, 'Harness.md')), f'② {ty}: Harness.md 미생성')
        check('Harness' not in out, f'② {ty}: 출력에 Harness 언급 없음')

    # 기존 Harness.md 가 있는 repo(prj1·prj3·prj3a 등) — 건드리지 않는다
    old = os.path.join(t, 'old')
    shutil.copytree(new, old)
    body = '# {{프로젝트명}}\n\n# global Layer\n\n## Skills\n\n## Commands\n'
    open(os.path.join(old, 'Harness.md'), 'w').write(body)
    rc, out = run(old, '--name', 'fTest', '--desc', 'd', '--type', 'general', '--prj', '99')
    check(open(os.path.join(old, 'Harness.md')).read() == body,
          '② 기존 Harness.md 무접촉(치환·채움 없음)')
    rc, out = run(old, '--check')
    check('Harness' not in out, f'③ --check: 빈 골격·미치환 Harness.md 를 보고하지 않음')
    rc, out = run(os.path.join(t, 'general'), '--check')
    check(rc == 0, f'③ --check: Harness.md 부재 repo rc 0 (rc={rc}) {out.strip()[-120:]}')

skill = open(os.path.join(ROOT, '.claude', 'skills', 'pm', 'SKILL.md')).read()
check('data/template/Harness.md' not in skill and 'harness-defaults' not in skill,
      '④ pm 스킬: Harness 템플릿·defaults 안내 없음')
check(not re.search(r'^# .*Harness\.md', skill, re.M), '④ pm 스킬: Harness.md 절 헤더 없음')
check(not re.search(r'^\|\s*`Harness\.md`', skill, re.M), '④ pm 스킬: 보존표 Harness.md 행 없음')

print('FAIL %d' % len(fails) if fails else 'PASS')
sys.exit(1 if fails else 0)
