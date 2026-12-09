"""hook-exit-contract — 등록 훅은 «차단 의도 exit 1» 을 쓰지 않는다 (Issue773_3).

  python3 tdd/cases/test_hook_exit_contract_issue773.py
  Claude Code 훅은 exit 2 만 차단이다. exit 1 은 «비차단 오류» 로 읽혀 통과된다 — 침묵 실패.
  ① plugins/fpm-core/hooks/hooks.json 에 등록된 훅 스크립트에 문장 수준 `exit 1`·`sys.exit(1)` 이 0건
  ② 검출기가 주입된 위반(단독·`|| exit 1`·`{ …; exit 1; }`·`sys.exit(1)`)을 100% 잡는다 — 변이 주입
  ③ 오탐 없음: 따옴표 문자열·주석 안의 «exit 1» 은 위반이 아니다

  근거: BestPractices ⑤(층위 2 정적 분석으로 계약 고정). 등록 훅 외(`fbot-worker-*`·`schedule.sh` 등 CLI·러너)의
  `exit 1` 은 훅 계약 대상이 아니라 범위 밖이다.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS = os.environ.get('FPM_HOOKS_DIR') or os.path.join(ROOT, 'plugins', 'fpm-core', 'hooks')  # 변이 시험용 재지정
fails = []

SH_EXIT = re.compile(r'(?:^|[;&|{(]|\bthen\b|\bdo\b|\belse\b)\s*exit\s+1\b')
PY_EXIT = re.compile(r'\bsys\.exit\(\s*1\s*\)|\braise\s+SystemExit\(\s*1\s*\)')


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


def _strip(line):
    """따옴표 문자열·주석을 비워 문장 수준 토큰만 남긴다(한 줄 단위 근사)."""
    out, q, i = [], None, 0
    while i < len(line):
        c = line[i]
        if q:
            if c == '\\' and q == '"':
                i += 2
                continue
            if c == q:
                q = None
            i += 1
            continue
        if c in '"\'':
            q = c
        elif c == '#' and (i == 0 or line[i - 1] in ' \t;'):
            break
        else:
            out.append(c)
        i += 1
    return ''.join(out)


def violations(path, text):
    py = path.endswith('.py')
    rx = PY_EXIT if py else SH_EXIT
    hits = []
    in_doc = False
    for n, raw in enumerate(text.splitlines(), 1):
        if py and raw.count('"""') % 2:
            in_doc = not in_doc
            continue
        if in_doc:
            continue
        if rx.search(_strip(raw)):
            hits.append((n, raw.strip()))
    return hits


def registered():
    j = json.load(open(os.path.join(HOOKS, 'hooks.json'), encoding='utf-8'))
    cmds = []

    def walk(o):
        if isinstance(o, dict):
            if 'command' in o:
                cmds.append(o['command'])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(j)
    names = sorted({os.path.basename(c.split()[0]) for c in cmds})
    return [os.path.join(HOOKS, n) for n in names]


files = registered()
check(len(files) >= 12, f'등록 훅 스크립트 {len(files)}개 발견(≥12)')
for p in files:
    if not os.path.exists(p):
        check(False, f'{os.path.basename(p)} 파일 없음')
        continue
    v = violations(p, open(p, encoding='utf-8').read())
    check(not v, f'{os.path.basename(p)} 위반 0' + (f' — {v[:2]}' if v else ''))

# ② 변이 주입 — 검출 100%
mut = {
    'bare': '#!/bin/bash\ninput=$(cat)\nexit 1\n',
    'or-exit': '#!/bin/bash\n[ -n "$X" ] || exit 1\n',
    'brace': '#!/bin/bash\ntest -f f || { echo bad >&2; exit 1; }\n',
    'if-then': '#!/bin/bash\nif [ -z "$X" ]; then exit 1; fi\n',
}
for k, s in mut.items():
    check(bool(violations('m.sh', s)), f'변이 검출(sh:{k})')
check(bool(violations('m.py', 'import sys\nif bad:\n    sys.exit(1)\n')), '변이 검출(py:sys.exit(1))')
check(bool(violations('m.py', 'import sys\nsys.exit( 1 )\n')), '변이 검출(py:공백 변형)')

# ③ 오탐 없음
ok_sh = {
    'echo 문자열': '#!/bin/bash\necho "exit 1 은 통과로 읽힌다"\n',
    '지시문 문자열': "#!/bin/bash\nprintf '%s' 'do not exit 1 here'\n",
    '주석': '#!/bin/bash\n# exit 1 금지\nexit 2\n',
    'exit 2': '#!/bin/bash\nexit 2\n',
    'exit 0': '#!/bin/bash\n[ -z "$X" ] && exit 0\n',
}
for k, s in ok_sh.items():
    check(not violations('o.sh', s), f'오탐 없음(sh:{k})')
check(not violations('o.py', '"""\nsys.exit(1) 설명\n"""\nimport sys\nsys.exit(2)\n'), '오탐 없음(py:docstring)')

print('결과:', 'FAIL %d' % len(fails) if fails else 'PASS')
sys.exit(1 if fails else 0)
