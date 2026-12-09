"""cdf-lazy-sync-shell-parity — _pm_manager 의 lazy sync 판정이 zsh·bash 에서 같다 (Issue740).

  python3 tdd/cases/test_cdf_lazy_sync_issue740.py
  임시 FPM_BASE(Projects.md·projects/·가짜 sh/fpm-projects-sync)를 만들고 셸마다 `_pm_manager list` 를 부른다.
  ① stamp 없음 + Projects.md 가 projects/0 보다 새로움(사용자가 고친 뒤 첫 실행) — 동기화 1회, .sync-stamp 생성  (zsh 는 -nt 가 «거짓» 이라 안 돌았다 — Issue740)
  ⓪ stamp 없음 + projects/0 이 Projects.md 보다 새로움(설치 직후 첫 실행) — 동기화 안 함, .sync-stamp 만 생성  (예제 항목이 첫 cdf 목록에 끼지 않게 — Issue742)
  ② 이어 한 번 더 — Projects.md 가 그대로면 동기화가 다시 돌지 않는다
  ③ Projects.md 를 고치면 — 다음 호출에서 다시 돈다

  근거: `[[ A -nt B ]]` 는 B 가 없을 때 bash 는 참, zsh 는 거짓이다(jm4 실측). 판정은 `[[ ! -e stamp || A -nt stamp ]]` 처럼 셸 무관하게 쓴다.
  없는 셸(zsh·bash 중 하나)은 SKIP 으로 드러낸다 — 조용히 통과시키지 않는다.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FUNC = os.path.join(ROOT, 'sh', 'fpm_function.sh')
fails = []
ran = []


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


STUB = '#!/bin/bash\necho run >> "$FPM_BASE/sync-calls.log"\nexit 0\n'


def call(shell, base):
    """셸 하나로 fpm_function.sh 를 읽고 _pm_manager list 를 1회 부른다."""
    env = dict(os.environ, FPM_BASE=base, HOME=base)
    env.pop('ZDOTDIR', None)
    r = subprocess.run([shell, '-c', 'source "%s" >/dev/null 2>&1; _pm_manager list >/dev/null 2>&1; echo rc=$?' % FUNC],
                       env=env, capture_output=True, text=True, timeout=60)
    return r.stdout.strip()


def calls(base):
    p = os.path.join(base, 'sync-calls.log')
    return len(open(p).read().split()) if os.path.exists(p) else 0


for shell in ('zsh', 'bash'):
    exe = shutil.which(shell)
    if not exe:
        print('  SKIP %s — 실행 파일 없음(이 셸의 판정은 검증하지 못했다)' % shell)
        continue
    ran.append(shell)
    print('[%s]' % shell)
    base = tempfile.mkdtemp(prefix='fpm740-')
    try:
        os.makedirs(os.path.join(base, 'projects'))
        os.makedirs(os.path.join(base, 'sh'))
        open(os.path.join(base, 'projects', '0'), 'w').write('~\n')
        open(os.path.join(base, 'Projects.md'), 'w').write('| id | path |\n')
        stub = os.path.join(base, 'sh', 'fpm-projects-sync')
        open(stub, 'w').write(STUB)
        os.chmod(stub, 0o755)
        stamp = os.path.join(base, 'projects', '.sync-stamp')
        ssot = os.path.join(base, 'Projects.md')
        idx0 = os.path.join(base, 'projects', '0')

        # ⓪ 설치 직후: install.sh 가 projects/0 을 Projects.md 뒤에 만든다
        os.utime(ssot, (time.time() - 100, time.time() - 100))
        os.utime(idx0, None)
        call(exe, base)
        check(calls(base) == 0, '⓪ 설치 직후 첫 호출 — 동기화 안 함 (실제 %d회)' % calls(base))
        check(os.path.exists(stamp), '⓪ .sync-stamp 은 만든다')
        os.remove(stamp)

        # ① 사용자가 Projects.md 를 고친 뒤 첫 실행
        os.utime(ssot, None)
        os.utime(idx0, (time.time() - 100, time.time() - 100))
        call(exe, base)
        check(calls(base) == 1, '① stamp 없음 + Projects.md 가 새것 — 동기화 1회 (실제 %d회)' % calls(base))
        check(os.path.exists(stamp), '① .sync-stamp 생성')

        call(exe, base)
        check(calls(base) == 1, '② Projects.md 불변 — 재호출에 동기화 안 함 (실제 %d회)' % calls(base))

        time.sleep(1.1)
        os.utime(os.path.join(base, 'Projects.md'), None)
        call(exe, base)
        check(calls(base) == 2, '③ Projects.md 수정 — 다시 동기화 (실제 %d회)' % calls(base))
    finally:
        shutil.rmtree(base, ignore_errors=True)

if not ran:
    print('FAIL — zsh·bash 모두 없어 아무것도 검증하지 못했다')
    sys.exit(2)
print('\n셸 %s — %s' % ('+'.join(ran), 'FAIL %d' % len(fails) if fails else 'PASS'))
sys.exit(1 if fails else 0)
