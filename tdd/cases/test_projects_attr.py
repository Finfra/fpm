"""projects-attr — 운영 속성 장부 Projects.csv 해석기 계약 (Issue753).

  python3 tdd/cases/test_projects_attr.py

  ① fmt — 폭 정렬·멱등, fmt --check 는 정렬 안 된 장부를 rc 1 로 알린다
  ② set — 스키마 enum 밖 값·모르는 열·모르는 id 거부(장부 무변경), H·사람 열은 --approved 없이 거부
  ③ add → rm 왕복 — kind 기본값·실태 스캔(tdd/·Request.md·graphify-out/·원격)·Projects.md 순서 · 미등록 id·중복 거부
  ④ check — 깨끗한 픽스처 FAIL 0·WARN 0 rc 0, 선언↔실태 불일치마다 해당 FAIL/WARN 1줄과 rc 1
  ⑤ get · list --where
  ⑥ init — 장부 없는 설치본은 자기 Projects.md 에서 파생
  ⑦ mv — 번호 변경·교환은 Projects.md 를 따라 id·parent 참조·name 을 함께 옮긴다
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'sh', 'projects-attr')
SCHEMA = os.path.join(ROOT, 'data', 'projects-attr-schema.yml')
fails = []


def check(ok, msg, detail=''):
    print(('  ok  ' if ok else '  FAIL ') + msg + ('' if ok or not detail else f'\n        {detail}'))
    if not ok:
        fails.append(msg)


def run(base, *args):
    env = dict(os.environ, FPM_BASE=base)
    p = subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, env=env)
    return p.returncode, p.stdout, p.stderr


def git(path, *args):
    subprocess.run(['git', '-C', path, *args], check=True, capture_output=True)


# 픽스처 — 5 개 등록 prj. 1 은 git+원격+tdd/+graphify-out/+Request.md, 1a 는 1 의 하위(접미·경로 증거),
#           2 는 git 원격 없음, 3 은 git 아님, 4 는 Projects.md 에만 있고 장부에 없다(add 대상)
def build(base):
    w = os.path.join(base, 'w')
    p1, p1a, p2, p3, p4 = (os.path.join(w, n) for n in ('one', 'one/sub', 'two', 'three', 'four'))
    for d in (p1, p1a, p2, p3, p4):
        os.makedirs(d)
    for d in (p1, p1a, p2, p4):
        git(d, 'init', '-q')
    git(p1, 'remote', 'add', 'origin', 'https://example.invalid/one.git')
    os.makedirs(os.path.join(p1, 'tdd'))
    os.makedirs(os.path.join(p1, 'graphify-out'))
    open(os.path.join(p1, 'Request.md'), 'w').close()
    os.makedirs(os.path.join(base, 'data'))
    shutil.copy(SCHEMA, os.path.join(base, 'data', 'projects-attr-schema.yml'))
    rows = [('1', 'one', p1), ('1a', 'oneSub', p1a), ('2', 'two', p2), ('3', 'three', p3), ('4', 'four', p4)]
    md = ['# Info', '', '### 📋 프로젝트', '',
          '| id | 프로젝트명 | 한국어명칭 | Dmn | 경로 | 설명 | 이모지 | color |',
          '| --- | :--- | --- | :--- | :--- | :--- | :--- | :--- |']
    md += [f'| {i} | {n} | 이름 | g | `{p}` | 설명 | 😸 | #ffffff |' for i, n, p in rows]
    with open(os.path.join(base, 'Projects.md'), 'w') as f:
        f.write('\n'.join(md) + '\n')
    csv = ['id,name,kind,life,request,tdd,index,remote,release,license,parent',
           '1,one,code,active,Y,have,graphify,priv,github,C,-',
           '1a,oneSub,content,active,N,na,none,-,-,-,1',
           '2,two,ops,active,N,na,none,-,-,-,-',
           '3,three,data,active,N,na,none,-,-,-,-']
    with open(os.path.join(base, 'Projects.csv'), 'w') as f:
        f.write('\n'.join(csv) + '\n')
    return {'1': p1, '1a': p1a, '2': p2, '3': p3, '4': p4}


def read(base):
    with open(os.path.join(base, 'Projects.csv')) as f:
        return f.read()


def has(out, kind, pid, col):
    return re.search(rf'^{kind}\s+{re.escape(pid)}\s+{col}\b', out, re.M) is not None


def fresh():
    base = tempfile.mkdtemp(prefix='pattr-')
    return base, build(base)


if not os.path.isfile(TOOL):
    print(f'  FAIL 해석기 없음: {TOOL}')
    sys.exit(1)

# ① fmt
print('① fmt')
base, paths = fresh()
rc, out, err = run(base, 'fmt', '--check')
check(rc == 1, 'fmt --check: 정렬 안 된 장부는 rc 1', f'rc={rc} {err}')
rc, out, err = run(base, 'fmt')
check(rc == 0, 'fmt rc 0', err)
first = read(base)
lines = first.splitlines()
commas = {tuple(m.start() for m in re.finditer(',', ln)) for ln in lines}
check(len(commas) == 1, '모든 행의 쉼표 위치가 같다(폭 정렬)', repr(lines[:3]))
check(all(ln == ln.rstrip() for ln in lines), '행 끝 공백 없음')
run(base, 'fmt')
check(read(base) == first, 'fmt 멱등 — 두 번 돌려도 바이트 동일')
rc, out, err = run(base, 'fmt', '--check')
check(rc == 0, 'fmt --check: 정렬된 장부는 rc 0', err)

# ② set
print('② set')
before = read(base)
rc, out, err = run(base, 'set', '2', 'tdd=bogus')
check(rc != 0 and read(base) == before, 'enum 밖 값 거부 · 장부 무변경', f'rc={rc}')
check('bogus' in err, '거부 사유를 stderr 에', err)
rc, *_ = run(base, 'set', '2', 'nocol=x')
check(rc != 0 and read(base) == before, '모르는 열 거부')
rc, *_ = run(base, 'set', '99', 'tdd=na')
check(rc != 0 and read(base) == before, '모르는 id 거부')
rc, *_ = run(base, 'set', '2', 'parent=77')
check(rc != 0 and read(base) == before, 'parent 는 등록 id 또는 - 만')
rc, out, err = run(base, 'set', '2', 'tdd=hold', 'kind=sandbox')
check(rc == 0, 'C 등급 열 여러 개 set rc 0', err)
rc, out, _ = run(base, 'get', '2', 'tdd')
check(out.strip() == 'hold', 'get 이 바뀐 값을 돌려준다', out)
for col, val in (('license', 'C'), ('release', 'github'), ('request', 'Y'), ('life', 'archived'), ('remote', 'pub')):
    snap = read(base)
    rc, out, err = run(base, 'set', '2', f'{col}={val}')
    check(rc != 0 and read(base) == snap, f'{col}={val} 는 --approved 없이 거부', f'rc={rc}')
rc, out, err = run(base, 'set', '2', 'license=C', '--approved', '사용자 2026-11-12 테스트')
check(rc == 0, '--approved 근거가 있으면 H 열 set 허용', err)
rc, out, err = run(base, 'set', '2', 'life=dormant')
check(rc == 0, 'life active→dormant 는 C 등급(승인 불요)', err)
rc, out, err = run(base, 'fmt', '--check')
check(rc == 0, 'set 뒤에도 정렬 유지', err)

# ③ add → rm
print('③ add → rm')
base, paths = fresh()
run(base, 'fmt')
before = read(base)
rc, out, err = run(base, 'add', '4', 'kind=sandbox')
check(rc == 0, 'add 4 rc 0', err)
rc, out, _ = run(base, 'get', '4')
got = dict(kv.split('=', 1) for kv in out.split())
check(got.get('name') == 'four', 'name 은 Projects.md 에서', out)
check(got.get('tdd') == 'hold', 'kind=sandbox 기본값 tdd=hold', out)
check(got.get('request') == 'N' and got.get('index') == 'none' and got.get('remote') == '-',
      '실태 스캔: Request.md·graphify-out/·원격 없음 → N·none·-', out)
check(got.get('license') == '-' and got.get('release') == '-' and got.get('life') == 'active', '스키마 기본값', out)
ids = [ln.split(',')[0].strip() for ln in read(base).splitlines()[1:]]
check(ids == ['1', '1a', '2', '3', '4'], '행 순서는 Projects.md 순서', ids)
rc, *_ = run(base, 'add', '4')
check(rc != 0, '이미 있는 id 의 add 거부')
rc, *_ = run(base, 'add', '77')
check(rc != 0, 'Projects.md 에 없는 id 의 add 거부')
rc, out, err = run(base, 'rm', '4')
check(rc == 0 and read(base) == before, 'rm 4 → add 전과 바이트 동일(왕복)', err)
rc, *_ = run(base, 'rm', '4')
check(rc != 0, '없는 행 rm 거부')
# 실태 스캔 — tdd/·Request.md·graphify-out/·원격이 있으면 그 값
os.makedirs(os.path.join(paths['4'], 'tdd'))
os.makedirs(os.path.join(paths['4'], 'graphify-out'))
open(os.path.join(paths['4'], 'Request.md'), 'w').close()
git(paths['4'], 'remote', 'add', 'origin', 'https://example.invalid/four.git')
rc, out, err = run(base, 'add', '4', 'kind=code')
got = dict(kv.split('=', 1) for kv in run(base, 'get', '4')[1].split())
check(rc == 0 and got.get('tdd') == 'have' and got.get('request') == 'Y' and got.get('index') == 'graphify',
      '실태 스캔: tdd/·Request.md·graphify-out/ → have·Y·graphify (스캔 값은 승인 대상 아님)', f'{got} {err}')
check(got.get('remote') == '?', '원격이 있으면 공개 여부를 모르니 ?', got)

# ④ check
print('④ check')
base, paths = fresh()
rc, out, err = run(base, 'check')
check(rc == 1 and has(out, 'FAIL', '4', 'id') and 'FAIL=1' in out,
      'Projects.md 의 4 가 장부에 없으면 그 1건만 FAIL · rc 1', out + err)
run(base, 'add', '4', 'kind=ops')
rc, out, err = run(base, 'check')
check(rc == 0 and 'FAIL=0' in out and 'WARN=0' in out, '깨끗한 픽스처 FAIL 0 · WARN 0 · rc 0', out + err)


def case(desc, mutate, kind, pid, col):
    b, p = fresh()
    run(b, 'add', '4', 'kind=ops')
    mutate(b, p)
    rc, out, err = run(b, 'check')
    check(has(out, kind, pid, col) and (rc == 1) == (kind == 'FAIL'), desc, f'rc={rc}\n{out}{err}')


def edit_csv(b, pid, col, val):
    lines = read(b).splitlines()
    hdr = [c.strip() for c in lines[0].split(',')]
    for i, ln in enumerate(lines[1:], 1):
        cells = [c.strip() for c in ln.split(',')]
        if cells[0] == pid:
            cells[hdr.index(col)] = val
            lines[i] = ','.join(cells)
    with open(os.path.join(b, 'Projects.csv'), 'w') as f:
        f.write('\n'.join(lines) + '\n')


case('tdd=have 인데 tdd/ 없음 → FAIL', lambda b, p: shutil.rmtree(os.path.join(p['1'], 'tdd')), 'FAIL', '1', 'tdd')
case('tdd=na 인데 tdd/ 있음 → WARN', lambda b, p: os.makedirs(os.path.join(p['2'], 'tdd')), 'WARN', '2', 'tdd')
case('tdd=new 인데 tdd/ 있음 → WARN',
     lambda b, p: (edit_csv(b, '2', 'tdd', 'new'), os.makedirs(os.path.join(p['2'], 'tdd'))), 'WARN', '2', 'tdd')
case('request=Y 인데 Request.md 없음 → FAIL', lambda b, p: os.remove(os.path.join(p['1'], 'Request.md')), 'FAIL', '1', 'request')
case('request=N 인데 Request.md 있음 → FAIL', lambda b, p: open(os.path.join(p['2'], 'Request.md'), 'w').close(), 'FAIL', '2', 'request')
case('index=graphify 인데 graphify-out/ 없음 → FAIL',
     lambda b, p: shutil.rmtree(os.path.join(p['1'], 'graphify-out')), 'FAIL', '1', 'index')
case('index=none 인데 graphify-out/ 있음 → WARN',
     lambda b, p: os.makedirs(os.path.join(p['2'], 'graphify-out')), 'WARN', '2', 'index')
case('remote=- 인데 원격 있음 → FAIL',
     lambda b, p: git(p['2'], 'remote', 'add', 'origin', 'https://example.invalid/two.git'), 'FAIL', '2', 'remote')
case('remote=priv 인데 git 아님 → FAIL', lambda b, p: edit_csv(b, '3', 'remote', 'priv'), 'FAIL', '3', 'remote')
case('remote: 원격 둘·upstream 없음 → push 대상을 못 가림 WARN',
     lambda b, p: git(p['1'], 'remote', 'add', 'mirror', 'https://example.invalid/m.git'), 'WARN', '1', 'remote')

def two_remotes_main_upstream(b, p):
    git(p['1'], 'remote', 'add', 'mirror', 'https://example.invalid/m.git')
    git(p['1'], 'symbolic-ref', 'HEAD', 'refs/heads/release/9')      # upstream 없는 출고 브랜치
    git(p['1'], 'config', 'branch.main.remote', 'mirror')


b2, p2 = fresh()
run(b2, 'add', '4', 'kind=ops')
two_remotes_main_upstream(b2, p2)
rc, out, err = run(b2, 'check')
check(rc == 0 and not has(out, 'WARN', '1', 'remote'),
      'remote: 현재 브랜치 upstream 이 없어도 main 의 remote 로 push 대상을 가린다(이름 origin 무관)', out + err)
case('parent 증거(접미 id·경로 포함)가 있는데 - → FAIL', lambda b, p: edit_csv(b, '1a', 'parent', '-'), 'FAIL', '1a', 'parent')
case('parent 가 증거 후보 밖 → WARN', lambda b, p: edit_csv(b, '1a', 'parent', '2'), 'WARN', '1a', 'parent')
case('parent 미등록 id → FAIL', lambda b, p: edit_csv(b, '2', 'parent', '88'), 'FAIL', '2', 'parent')
case('enum 밖 값(직접 편집) → FAIL', lambda b, p: edit_csv(b, '2', 'kind', 'weird'), 'FAIL', '2', 'kind')
case('? 잔존 → WARN', lambda b, p: edit_csv(b, '2', 'release', '?'), 'WARN', '2', 'release')
case('name 이 Projects.md 와 다름 → FAIL', lambda b, p: edit_csv(b, '2', 'name', 'twoX'), 'FAIL', '2', 'name')


def orphan(b, p):
    with open(os.path.join(b, 'Projects.csv'), 'a') as f:
        f.write('9,ghost,ops,active,N,na,none,-,-,-,-\n')


case('Projects.md 에 없는 고아 행 → FAIL', orphan, 'FAIL', '9', 'id')
case('Projects.md 행이 장부에 없음 → FAIL',
     lambda b, p: run(b, 'rm', '4'), 'FAIL', '4', 'id')


def l1_status(b, p):
    with open(os.path.join(p['2'], 'CLAUDE.md'), 'w') as f:
        f.write('---\nstatus: dormant\n---\n')


case('life 가 L1 status 와 다름 → WARN', l1_status, 'WARN', '2', 'life')

# ⑥ init — 장부 없는 설치본은 자기 Projects.md 에서 파생(예제 복사 아님)
print('⑥ init')
b3, p3 = fresh()
os.remove(os.path.join(b3, 'Projects.csv'))
rc, out, err = run(b3, 'check')
check(rc != 0 and 'init' in err, '장부가 없으면 check 는 init 을 안내하며 실패', err)
rc, out, err = run(b3, 'init')
ids = [ln.split(',')[0].strip() for ln in read(b3).splitlines()[1:]]
check(rc == 0 and ids == ['1', '1a', '2', '3', '4'], 'init — Projects.md 행 전부', f'{ids} {err}')
got = dict(kv.split('=', 1) for kv in run(b3, 'get', '1')[1].split())
check(got.get('tdd') == 'have' and got.get('request') == 'Y' and got.get('kind') == '?', 'init 은 스캔 값 + 판단 칸 ?', got)
got = dict(kv.split('=', 1) for kv in run(b3, 'get', '1a')[1].split())
check(got.get('parent') == '1', 'init 은 parent 를 증거(가장 가까운 포함 prj)로', got)
rc, out, err = run(b3, 'check')
check(rc == 0 and 'FAIL=0' in out, 'init 직후 check FAIL 0 (? 는 WARN)', out + err)
rc, *_ = run(b3, 'init')
check(rc != 0, '장부가 있으면 init 거부')
b4, p4 = fresh()
os.remove(os.path.join(b4, 'Projects.csv'))
rc, out, err = run(b4, 'add', '4', 'kind=ops')
ids = [ln.split(',')[0].strip() for ln in read(b4).splitlines()[1:]] if os.path.isfile(os.path.join(b4, 'Projects.csv')) else []
check(rc == 0 and ids == ['1', '1a', '2', '3', '4'], '장부 없이 add 하면 init 후 그 행을 더한다(pm-new 첫 실행)', f'{ids} {err}')

# ⑤ list
print('⑤ list')
rc, out, err = run(base, 'list', '--where', 'tdd=na', '--ids')
check(rc == 0 and out.split() == ['1a', '2', '3', '4'], 'list --where tdd=na --ids', out + err)
rc, out, err = run(base, 'list', '--where', 'kind=ops', '--where', 'request=N', '--ids')
check(rc == 0 and out.split() == ['2', '4'], 'list --where 여러 개는 AND', out + err)
rc, out, err = run(base, 'list', '--where', 'nocol=1')
check(rc != 0, 'list --where 모르는 열 거부')

# ⑦ mv — Projects.md 를 먼저 고친 뒤 장부를 따라오게 한다
print('⑦ mv')


def md_ids(base, ren):
    f = os.path.join(base, 'Projects.md')
    t = open(f).read()
    t = re.sub(r'^\| (\w+) \|', lambda m: f'| {ren.get(m.group(1), m.group(1))} |', t, flags=re.M)
    open(f, 'w').write(t)


b5, _ = fresh()
rc, out, err = run(b5, 'mv', '1', '5')
check(rc != 0 and '먼저' in err, 'Projects.md 에 없는 새 id 로의 mv 거부(명부 먼저)', err)
md_ids(b5, {'1': '5'})
rc, out, err = run(b5, 'mv', '1', '5')
g5 = dict(kv.split('=', 1) for kv in run(b5, 'get', '5')[1].split())
g1a = dict(kv.split('=', 1) for kv in run(b5, 'get', '1a')[1].split())
check(rc == 0 and g5.get('kind') == 'code' and g1a.get('parent') == '5', 'mv 1 5 — 행 이동 + 자식 parent 참조 갱신', f'{g5} {g1a} {err}')
out = run(b5, 'check')[1]
fl = [ln for ln in out.splitlines() if ln.startswith('FAIL')]
check(len(fl) == 1 and has(out, 'FAIL', '4', 'id'), 'mv 뒤 check — 픽스처 고유의 4 누락 외 FAIL 없음', out)
b6, _ = fresh()
md_ids(b6, {'1': '2', '2': '1'})
rc, out, err = run(b6, 'mv', '1', '2')
g1 = dict(kv.split('=', 1) for kv in run(b6, 'get', '1')[1].split())
g2 = dict(kv.split('=', 1) for kv in run(b6, 'get', '2')[1].split())
g1a = dict(kv.split('=', 1) for kv in run(b6, 'get', '1a')[1].split())
check(rc == 0 and g2.get('kind') == 'code' and g1.get('kind') == 'ops' and g1a.get('parent') == '2',
      'mv 1 2 — 두 행이 다 있으면 교환(parent 참조도)', f'{g1} {g2} {g1a} {err}')
check(g2.get('name') == 'one' and g1.get('name') == 'two', '교환 뒤 name 은 Projects.md 를 따른다', f'{g1} {g2}')
b7, _ = fresh()
f7 = os.path.join(b7, 'Projects.md')
t7 = open(f7).read().replace('| two |', '| twoRenamed |')
open(f7, 'w').write(t7)
check(has(run(b7, 'check')[1], 'FAIL', '2', 'name'), 'rename 뒤 check 는 name 불일치 FAIL')
rc, *_ = run(b7, 'fmt')
check(rc == 0 and 'twoRenamed' in read(b7) and not has(run(b7, 'check')[1], 'FAIL', '2', 'name'),
      'fmt 가 name 사본을 명부 값으로 갱신(pm-update rename)')

print()
if fails:
    print(f'FAIL {len(fails)}건')
    sys.exit(1)
print('PASS')
