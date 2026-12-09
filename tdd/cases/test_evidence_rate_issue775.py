"""evidence-rate — 완료 이슈 증적 첨부율 측정기 (Issue775 Task 1 · G1 수단).

  python3 tdd/cases/test_evidence_rate_issue775.py
  ① classify_block: TDD(종결)·테스트 출력·캡처·실행 결과 → evidence, hash 만 → 없음
  ② 코드펜스·인용 속 증적 패턴은 세지 않는다(규약 설명문 오탐 방지)
  ③ measure: 완료 절(✅·🏁 + 완료)만, 서브 이슈는 별개 표본, --last N 은 절 첫머리(최신)부터
  ④ 완료 0건이면 rate=None · skipped_reason=no-completed (0 나누기 없음)
  ⑤ CLI --json 이 prj 번호 대신 --file 경로로도 동작한다
"""
import importlib.util
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, 'scripts', 'evidence-rate.py')
FIX = os.path.join(ROOT, 'tdd', 'fixtures', 'issue775')
fails = []


def check(ok, msg):
    print(('  ok  ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


if not os.path.isfile(SCRIPT):
    print('  FAIL scripts/evidence-rate.py 없음')
    sys.exit(1)

spec = importlib.util.spec_from_file_location('evidence_rate', SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

# ① classify_block
c = mod.classify_block
r = c('## Issue1: a\n* 결과: 수정\n* commit: abc1234\n')
check(r['evidence'] is False and r['kinds'] == [], '① hash 만 → evidence False')
r = c('## Issue1: a\n* TDD(종결): red→green PASS\n')
check(r['evidence'] and 'tdd' in r['kinds'], '① TDD(종결) 줄 → tdd')
r = c('## Issue1: a\n* 결과: green 25/25\n')
check(r['evidence'] and 'test-output' in r['kinds'], '① green 25/25 → test-output')
r = c('## Issue1: a\n* 결과: PASS 34 / FAIL 1\n')
check(r['evidence'] and 'test-output' in r['kinds'], '① PASS 34 / FAIL 1 → test-output')
r = c('## Issue1: a\n* 결과: 3 passed\n')
check(r['evidence'] and 'test-output' in r['kinds'], '① 3 passed → test-output')
r = c('## Issue1: a\n* 결과: `_doc_work/x/after.png` 확인\n')
check(r['evidence'] and 'capture' in r['kinds'], '① .png → capture')
r = c('## Issue1: a\n* 결과: 캡처 확인함\n')
check(r['evidence'] and 'capture' in r['kinds'], '① 캡처 → capture')
r = c('## Issue1: a\n* 결과: 실측 rc=0\n')
check(r['evidence'] and 'run-output' in r['kinds'], '① rc=0 → run-output')
r = c('## Issue1: a\n* 결과: 실측했다고 보고함\n')
check(r['evidence'] is False, '① 산문 «실측했다» 만 → evidence False(과대집계 방지)')


# ①-b 기준선 오분류 검수(Task 2 Step 3)에서 찾은 미탐지 — 실제 prj 완료 블록의 문구
for txt, kind, label in [
    ('* 검증: jma `bash tdd/run-jma.sh` → `PLAYLIST RESULT: all green (10/10)`', 'test-output', 'all green (10/10)'),
    ('* 시험: Issue55Tests 7건(red → green) · Core 1136 — 실패 0', 'test-output', 'red → green · 실패 0'),
    ('* 검증: pgTAP 18 OP1~OP10(red 확인 뒤 green 24건) · npm test 399', 'test-output', 'npm test 399 · pgTAP'),
    ('* 2026-11-20 ✅ 로컬 — `npm run test:db` 559 · `npm test` 399', 'test-output', 'test:db 559'),
    ('* 실기용 빌드 selftest 36행 ALL PASS × 5', 'test-output', 'ALL PASS'),
    ('* 확인: 스크린샷으로 전체 선택 하이라이트 확인 완료', 'capture', '스크린샷'),
    ('* 검증: `_public/LICENSE` 존재 ✓ · README 링크 ✓ · grep 0건', 'run-output', '검증 … ✓'),
]:
    r = c('## Issue1: a\n' + txt + '\n')
    check(r['evidence'] and kind in r['kinds'], '①-b %s → %s' % (label, kind))
# 오탐 방지 — 명세 문장 속 «시험 red 먼저»·«검증: 다음 업로드 후 확인» 같은 계획 문구는 증적이 아니다
r = c('## Issue1: a\n* 구현 명세:\n    5. 시험 red 먼저(CoreTests~)\n    * 검증: 다음 업로드 후 ASC 처리 결과를 확인한다\n')
check(r['evidence'] is False, '①-b 계획 문구(시험 red 먼저·검증: 확인한다) → False')

# ② 코드펜스·인용
r = c('## Issue1: a\n```\n* TDD(종결): green 3/3\n```\n')
check(r['evidence'] is False, '② 코드펜스 안 TDD(종결) → False')
r = c('## Issue1: a\n> * TDD(종결): 예시\n')
check(r['evidence'] is False, '② 인용 안 TDD(종결) → False')
r = c('## Issue1: a\n* 규약: `* TDD(종결):` 줄 의무\n')
check(r['evidence'] is False, '② 인라인 코드로 언급만 한 TDD(종결) → False')

# ③ measure
m = mod.measure(os.path.join(FIX, 'mixed.md'), 20)
check(m['total'] == 7 and m['with_evidence'] == 4, '③ mixed: total 7 · evidence 4 (got %s/%s)' % (m['with_evidence'], m['total']))
check(abs(m['rate'] - 4 / 7) < 1e-9, '③ mixed: rate 4/7')
check(m['skipped_reason'] is None, '③ mixed: skipped_reason None')
m2 = mod.measure(os.path.join(FIX, 'mixed.md'), 3)
check(m2['total'] == 3, '③ --last 3 표본 3건')
check(m2['with_evidence'] == 2, '③ --last 3: 8번(없음)·7·6 → evidence 2 (got %s)' % m2['with_evidence'])
h = mod.measure(os.path.join(FIX, 'haegyeol.md'), 20)
check(h['total'] == 3 and h['with_evidence'] == 2, '③ 🏁 완료-해결순 절 인식·비표준 헤더 제외: 2/3 (got %s/%s)' % (h['with_evidence'], h['total']))

# ④ 완료 0건
n = mod.measure(os.path.join(FIX, 'none.md'), 20)
check(n['rate'] is None and n['skipped_reason'] == 'no-completed', '④ 완료 0건 → rate None · no-completed')
nf = mod.measure(os.path.join(FIX, 'absent.md'), 20)
check(nf['rate'] is None and nf['skipped_reason'] == 'no-file', '④ 파일 없음 → no-file')

# ⑤ CLI
p = subprocess.run([sys.executable, SCRIPT, '--file', os.path.join(FIX, 'mixed.md'), '--last', '20', '--json'],
                   capture_output=True, text=True)
check(p.returncode == 0, '⑤ CLI rc 0 (rc=%s %s)' % (p.returncode, p.stderr.strip()[:80]))
try:
    j = json.loads(p.stdout)
    check(j[0]['total'] == 7, '⑤ CLI JSON 첫 항목 total 7')
except Exception as e:  # noqa: BLE001
    check(False, '⑤ CLI JSON 파싱 실패: %s' % e)

print('PASS' if not fails else 'FAIL %d' % len(fails))
sys.exit(1 if fails else 0)
