"""scaffold-l1-tokens — fpm-scaffold-fill.py 가 CLAUDE.md L1 토큰 `{{goal_parent}}`·`{{lifetime}}` 을 다룬다 (Issue783 B7).

  python3 tdd/cases/test_scaffold_l1_tokens_issue783.py

  배경 (jm4 2026-12-07 · 최종 검토 중 prj104 «111» 생성 실측):
    pm 스킬은 두 토큰을 «pm-new 가 치환한다» 고 적었는데 집행자(fpm-scaffold-fill.py)의 치환·감사 목록에
    둘이 없었다. 그래서 새 CLAUDE.md 에 리터럴 `goal_parent: {{goal_parent}}` 가 남았고, 감사는
    «✅ 잔존 오염 0» 을 냈다 — L1 집계(Identity.md)가 그 리터럴을 **채워진 값**으로 읽는다(빈 값보다 나쁜 틀린 값).

  ① 값을 주면 그 값으로 치환된다 (--goal-parent · --lifetime)
  ② 값을 안 주면 «빈칸» 으로 치환된다 — 토큰 리터럴을 남기지 않는다(모르면 비워 둔다 · 추측 금지)
  ③ --lifetime 은 finite|perpetual 만 받는다
  ④ 감사(--check)가 남은 `{{goal_parent}}`·`{{lifetime}}` 을 오염으로 잡는다
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILL = os.path.join(ROOT, 'sh', 'fpm-scaffold-fill.py')
TPL = os.path.join(ROOT, 'data', 'template', 'CLAUDE.md')
fails = []


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


def run(*args):
    p = subprocess.run([sys.executable, FILL, *args], capture_output=True, text=True,
                       env=dict(os.environ, FPM_BASE=ROOT))
    return p.returncode, p.stdout + p.stderr


def fm_value(text, key):
    m = re.search(r'^%s:[ \t]*([^#\n]*)' % re.escape(key), text, re.M)
    return m.group(1).strip() if m else None


with tempfile.TemporaryDirectory() as t:
    # ① 값을 준다
    a = os.path.join(t, 'a'); os.makedirs(a); shutil.copy(TPL, os.path.join(a, 'CLAUDE.md'))
    rc, out = run(a, '--name', 'x', '--desc', 'd', '--type', 'general', '--prj', '104',
                  '--goal-parent', '연구', '--lifetime', 'finite')
    s = open(os.path.join(a, 'CLAUDE.md'), encoding='utf-8').read()
    check(rc == 0, f'① rc 0 (실제 {rc}: {out.strip()[-120:]})')
    check(fm_value(s, 'goal_parent') == '연구', f'① goal_parent = 연구 (실제 {fm_value(s, "goal_parent")!r})')
    check(fm_value(s, 'lifetime') == 'finite', f'① lifetime = finite (실제 {fm_value(s, "lifetime")!r})')

    # ② 값을 안 준다 → 빈칸
    b = os.path.join(t, 'b'); os.makedirs(b); shutil.copy(TPL, os.path.join(b, 'CLAUDE.md'))
    rc, out = run(b, '--name', 'x', '--type', 'general', '--prj', '104')
    s = open(os.path.join(b, 'CLAUDE.md'), encoding='utf-8').read()
    check('{{goal_parent}}' not in s and '{{lifetime}}' not in s, '② 값 없으면 토큰 리터럴이 남지 않는다')
    check(fm_value(s, 'goal_parent') == '', f'② goal_parent 빈칸 (실제 {fm_value(s, "goal_parent")!r})')
    check(fm_value(s, 'lifetime') == '', f'② lifetime 빈칸 (실제 {fm_value(s, "lifetime")!r})')

    # ③ lifetime enum
    c = os.path.join(t, 'c'); os.makedirs(c); shutil.copy(TPL, os.path.join(c, 'CLAUDE.md'))
    rc, out = run(c, '--name', 'x', '--type', 'general', '--lifetime', 'forever')
    check(rc != 0, f'③ --lifetime forever 거절 (rc {rc})')

    # ④ 감사가 남은 토큰을 잡는다
    d = os.path.join(t, 'd'); os.makedirs(d); shutil.copy(TPL, os.path.join(d, 'CLAUDE.md'))
    rc, out = run(d, '--check')
    check(rc == 1 and 'goal_parent' in out and 'lifetime' in out,
          f'④ --check 가 {{{{goal_parent}}}}·{{{{lifetime}}}} 를 오염으로 보고 (rc {rc})')

print(f'\n{"FAIL " + str(len(fails)) if fails else "PASS"}')
sys.exit(1 if fails else 0)
