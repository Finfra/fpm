#!/usr/bin/env python3
"""fpm-scaffold-fill — pm-new 스캐폴드의 «내용 채움» 집행자 (Issue499).

왜 있나
------
`data/template/` 은 **양식**만 준다. 종전에는 그 양식을 프로젝트 값으로 바꾸는 일이
`pm/SKILL.md` 산문에만 적혀 있었고, 집행자(세션)가 기억해서 손으로 하거나 하지 않았다. 그 결과 2026-09-19 전수 실측에서
미치환 플레이스홀더가 **12개 prj**, prj1 것이 그대로 박힌 `Project Mananger` 가 **6개 prj**
에 남아 있었다.

⇒ *"문서가 «한다» 고 적었으면 집행자를 밝힌다"* 는 원칙에 따라, 그 집행을 여기로 옮긴다.

무엇을 하나
----------
1. **토큰 치환** — `{{프로젝트명}}`·`{{설명}}`·`{{날짜}}`·`{{prj}}` 를 실제 값으로.
   L1 `{{goal_parent}}`·`{{lifetime}}` 은 값이 없으면 빈칸으로(Issue783 B7 — 모르면 비워 둔다).
   대상은 docs 전체다(`Issue.md`·`CLAUDE.md`·`noteForHuman.md`).
   ⚠️ 종전 스킬은 `CLAUDE.md`·`PROMPTS.md`·`vscode.json`·`zed.json` 만 치환하고
      `Issue.md` 는 `cp` 였다 — 오염이 정확히 거기서 나왔다.
2. **검증(`--check`)** — 미치환 플레이스홀더·prj1 값 누출을 보고. 쓰지 않는다.

`Harness.md` 는 신규 프로젝트에 만들지 않는다(사용자 지시 2026-10-27, Issue670) —
치환·채움·감사 어느 쪽도 다루지 않는다.

사용
----
    sh/fpm-scaffold-fill.py <repo> --name <프로젝트명> --type general|web|mac \
                            [--desc <설명>] [--prj <번호>] [--goal-parent <그룹>] [--lifetime finite|perpetual]
    sh/fpm-scaffold-fill.py <repo> --check      # 감사(읽기 전용)
    sh/fpm-scaffold-fill.py --check-all         # 등록 프로젝트 전수 감사(읽기 전용)

exit: 0=정상/오염 없음 · 1=오염 발견(--check) · 2=인자 오류
"""
import argparse
import datetime
import os
import re
import subprocess
import sys
from pathlib import Path

DOC_FILES = ['Issue.md', 'CLAUDE.md', 'noteForHuman.md']

# 오염 탐지 패턴 — 「치환됐어야 하는데 남은 것」만 본다.
#   ⚠️ `{주제}`·`{N}` 같은 **양식 안내**는 오염이 아니다(사람이 쓸 때 채우는 자리).
#   그래서 토큰명을 열거로 고정한다 — 정규식 `\{[^}]+\}` 로 뭉뚱그리면 견본이 전부 걸린다.
TOKENS = ['프로젝트명', '설명', '날짜', 'prj', 'domain_suffix', 'goal_parent', 'lifetime']
# L1 아이덴티티 토큰(Issue783 B7) — «모르면 비워 둔다» 가 규약이라 값이 없으면 **빈칸으로** 치환한다.
#   나머지 토큰은 빈 값이면 건드리지 않는다(토큰을 지워 오염을 숨기지 않게). 이 둘은 반대다 — 리터럴이 남으면
#   L1 집계(Identity.md)가 `{{goal_parent}}` 를 «채워진 값» 으로 읽는다(빈 값보다 나쁜 틀린 값).
BLANK_OK = ('{{goal_parent}}', '{{lifetime}}')
LIFETIMES = ('finite', 'perpetual')
STALE_RE = re.compile(r'\{\{(' + '|'.join(TOKENS) + r')\}\}')
# prj1 고유값이 템플릿을 타고 번진 흔적. **오타 철자 하나만** 본다 —
#   올바른 "Project Manager" 는 prj1 자신의 정당한 제목이라 구분이 안 되고,
#   오타 `Mananger` 는 «prj1 템플릿을 복사했다» 는 명확한 지문이다.
LEAK_RE = re.compile(r'Project Mananger')

# 산문 속 «언급» 을 오염으로 세지 않는다 — 코드펜스·백틱 안의 토큰은 설명이다.
#   (prj1 Issue.md 가 `{{날짜}}`·`{{prj}}` 를 이슈 본문에서 인용한다)
FENCE_RE = re.compile(r'```.*?```', re.S)
CODESPAN_RE = re.compile(r'`[^`\n]*`')


def strip_code(text):
    return CODESPAN_RE.sub('', FENCE_RE.sub('', text))

# 구 템플릿(2026-03~09)의 단일 중괄호 플레이스홀더 — 신규 토큰 규약 이전 세대다.
#   이것들이 남아 있으면 그 repo 는 «구 템플릿을 복사한 뒤 아무도 채우지 않은» 상태다.
LEGACY_PATTERNS = [
    (re.compile(r'\{git-hash\}'), '{git-hash}'),
    (re.compile(r'^\s*-\s*\{git-hash\}\s+\{date\}', re.M), '{git-hash} {date}'),
    (re.compile(r'\{결론 한 줄'), '{결론 한 줄 …}'),
    (re.compile(r'^\|\s*\{결론', re.M), '결정사항 예시 행'),
]
# 가짜 «완료» 이슈 — 형식이 올바라서 눈에 안 띄고, 사람도 도구도 실적으로 읽는다.
#   `Issue HWM: 0` 과 어긋나 첫 이슈 등록에서 번호까지 충돌한다.
#   ⚠️ 견본의 **원문 그대로**만 잡는다. `^## Issue1:.*✅` 같은 느슨한 식은 실제 이슈
#      (진짜 Issue1 을 완료한 프로젝트)를 오탐한다 — 견본 문구는 아무도 안 고치므로
#      리터럴 대조가 오히려 정확하다.
FAKE_DONE_RE = re.compile(
    r'^##\s+Issue\{#\}:\s*\{제목\}|^##\s+Issue1:\s*기능 설명.*abc1234', re.M)

def substitute(repo, name, desc, date, prj, goal_parent='', lifetime=''):
    """토큰 치환. 치환한 파일 수를 돌려준다."""
    mapping = {
        '{{프로젝트명}}': name,
        '{{설명}}': desc,
        '{{날짜}}': date,
        '{{prj}}': str(prj) if prj is not None else '',
        '{{goal_parent}}': goal_parent or '',
        '{{lifetime}}': lifetime or '',
    }
    n = 0
    for fname in DOC_FILES:
        p = Path(repo) / fname
        if not p.exists():
            continue
        s = orig = p.read_text()
        for k, v in mapping.items():
            if v or k in BLANK_OK:     # 빈 값으로 덮어써서 토큰을 «지워» 버리지 않는다(L1 두 토큰만 예외 — 빈칸이 정답)
                s = s.replace(k, v)
        if s != orig:
            p.write_text(s)
            n += 1
    return n


def create_exec_yml(repo, pm_base, prj):
    """mac 타입 data/exec.yml 초기 생성 (Issue614). 이미 있으면 건드리지 않는다(멱등).

    공개 repo(origin 이 있는 git repo)면 .git/info/exclude 에 등재해 커밋에서 뺀다.
    반환: 'created' | 'exists' | 'skipped'(템플릿 없음·prj 미지정)
    """
    tpl = Path(pm_base) / 'data' / 'template' / 'exec.yml'
    dst = Path(repo) / 'data' / 'exec.yml'
    if dst.exists():
        return 'exists'
    if not tpl.exists() or prj is None:
        return 'skipped'
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(tpl.read_text().replace('{{prj}}', str(prj)))
    git = Path(repo) / '.git'
    if git.is_dir():
        has_origin = subprocess.run(['git', '-C', str(repo), 'remote', 'get-url', 'origin'],
                                    capture_output=True).returncode == 0
        if has_origin:
            ex = git / 'info' / 'exclude'
            ex.parent.mkdir(exist_ok=True)
            cur = ex.read_text() if ex.exists() else ''
            if 'data/exec.yml' not in cur:
                ex.write_text(cur + ('' if cur.endswith('\n') or not cur else '\n') + 'data/exec.yml\n')
    return 'created'


def audit(repo, label):
    """오염 감사 — 미치환 토큰·prj1 값 누출·구 템플릿 잔재. (읽기 전용)"""
    findings = []
    for fname in DOC_FILES:
        p = Path(repo) / fname
        if not p.exists():
            continue
        s = strip_code(p.read_text())
        stale = sorted(set(STALE_RE.findall(s)))
        if stale:
            shown = ' · '.join('{{%s}}' % t for t in stale)
            findings.append(f'{fname}: 미치환 토큰 {shown}')
        if LEAK_RE.search(s):
            findings.append(f'{fname}: prj1 값 누출 "Project Mananger"')
        for rx, tag in LEGACY_PATTERNS:   # ⚠️ 변수명 label 금지 — 인자 label 을 가린다
            if rx.search(s):
                findings.append(f'{fname}: 구 템플릿 플레이스홀더 {tag}')
                break
        if fname == 'Issue.md' and FAKE_DONE_RE.search(s):
            findings.append('Issue.md: 가짜 완료 이슈(견본이 ✅ 로 남아 실적처럼 읽힌다)')
    if findings:
        print(f'  🚨 {label}')
        for f in findings:
            print(f'       - {f}')
    return len(findings)


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument('repo', nargs='?')
    ap.add_argument('--name')
    ap.add_argument('--desc', default='')
    ap.add_argument('--type', dest='ptype', choices=['general', 'web', 'mac'])
    ap.add_argument('--prj')
    ap.add_argument('--date')
    ap.add_argument('--goal-parent', default='', help='L1 목적 축 그룹 노드명 — 모르면 생략(빈칸)')
    ap.add_argument('--lifetime', default='', choices=('',) + LIFETIMES, help='finite|perpetual — 모르면 생략(빈칸)')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--check-all', action='store_true')
    ap.add_argument('--force', action='store_true', help='(무효 — 구 호출 호환용)')
    a = ap.parse_args()

    self_dir = Path(__file__).resolve().parent
    pm_base = os.environ.get('FPM_BASE') or str(self_dir.parent)

    if a.check_all:
        print('[scaffold] 등록 프로젝트 전수 감사 (읽기 전용)')
        bad = 0
        pdir = Path(pm_base) / 'projects'
        for f in sorted(pdir.iterdir(), key=lambda x: (len(x.name), x.name)) if pdir.is_dir() else []:
            try:
                path = f.read_text().strip()
            except Exception:
                continue
            path = os.path.expanduser(path)
            if not path or not os.path.isdir(path):
                continue
            if audit(path, f'{f.name} {path.replace(os.path.expanduser("~"), "~")}'):
                bad += 1
        print(f'[scaffold] 오염 {bad} 개 프로젝트')
        return 1 if bad else 0

    if not a.repo:
        ap.error('repo 경로가 필요하다 (또는 --check-all)')
    repo = os.path.expanduser(a.repo)
    if not os.path.isdir(repo):
        print(f'[scaffold] 경로 없음: {repo}', file=sys.stderr)
        return 2

    if a.check:
        print(f'[scaffold] {repo}')
        n = audit(repo, repo)
        if not n:
            print('  ✅ 미치환 토큰·값 누출·빈 global layer 없음')
        return 1 if n else 0

    if not a.name or not a.ptype:
        ap.error('--name 과 --type 이 필요하다 (치환 모드)')
    date = a.date or datetime.date.today().strftime('%Y.%m.%d')
    subbed = substitute(repo, a.name, a.desc, date, a.prj, a.goal_parent, a.lifetime)
    print(f'[scaffold] 치환 {subbed} 파일')
    if a.ptype == 'mac':
        print(f'[scaffold] data/exec.yml: {create_exec_yml(repo, pm_base, a.prj)}')
    n = audit(repo, repo)
    if n:
        print('[scaffold] ⚠️ 잔존 오염이 있다 — 위 항목을 손으로 채울 것')
        return 1
    print('[scaffold] ✅ 잔존 오염 0')
    return 0


if __name__ == '__main__':
    sys.exit(main())
