"""context-load-user-only-scar — 사용자 전용 fApp 커맨드는 모델 목록에서 빠진다 (Issue773_2).

  python3 tdd/cases/test_context_load_issue773.py
  ① fapp-*(11)·cdf-fapp*(2) 13개 커맨드 frontmatter 가 `disable-model-invocation: true`
  ② 모델이 부를 수 있는 커맨드(issue-*·peacock-sync·vscode-projects-update·pm-* 등)는 켜지 않는다 — 과적용 방지
  ③ 측정기 기준 노출 SCAR 수 ≤ 19 (반영 전 32) · 목록 바이트가 반영 전(3,663 B) 보다 줄었다

  근거: `disable-model-invocation: true` 는 설명이 모델의 스킬 목록에서 빠진다. 사용자의 `/명령` 호출은 그대로 된다(pstack).
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import measure_context_load_issue773 as m  # noqa: E402

BASELINE_EXPOSED = 32
BASELINE_BYTES = 3663
fails = []


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


def flag(path):
    t = open(path, encoding='utf-8').read()
    fm = re.match(r'---\n(.*?)\n---', t, re.S)
    mm = re.search(r'^disable-model-invocation:\s*(\S+)', fm.group(1) if fm else '', re.M)
    return bool(mm) and mm.group(1).strip('"\'').lower() == 'true'


cmds = os.path.join(ROOT, '.claude', 'commands')
targets = sorted(glob.glob(os.path.join(cmds, 'fapp-*.md')) + glob.glob(os.path.join(cmds, 'cdf-fapp*.md')))
check(len(targets) == 13, f'대상 커맨드 13개(fapp-* 11 + cdf-fapp* 2) 발견 — 실제 {len(targets)}')
for p in targets:
    check(flag(p), f'{os.path.basename(p)} 가 disable-model-invocation: true')

for p in sorted(glob.glob(os.path.join(cmds, '*.md'))):
    n = os.path.basename(p)
    if p in targets:
        continue
    if n.startswith(('issue-', 'peacock-sync', 'vscode-projects-update')):
        check(not flag(p), f'{n} 는 모델 호출 가능성이 있어 켜지 않는다')

r = m.measure(ROOT)['scar_listing']
check(len(r['exposed']) <= BASELINE_EXPOSED - 13, f"노출 SCAR {len(r['exposed'])} ≤ {BASELINE_EXPOSED - 13}")
check(r['bytes'] < BASELINE_BYTES, f"SCAR 목록 {r['bytes']} B < 반영 전 {BASELINE_BYTES} B")

print('결과:', 'FAIL %d' % len(fails) if fails else 'PASS')
sys.exit(1 if fails else 0)
