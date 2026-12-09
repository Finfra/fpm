#!/usr/bin/env python3
"""evidence-rate — 완료 이슈 블록의 «증적 첨부율» 측정기 (Issue775 · G1 기준선 수단).

  python3 scripts/evidence-rate.py --prj 1,3 --last 20 [--json]
  python3 scripts/evidence-rate.py --file <Issue.md> --last 20 --json

증적(명세 1) = 테스트 출력·캡처·hash **외** 실행 결과. 커밋 hash 만 있는 완료는 «증적 없음».
  kinds: tdd(`* TDD(종결):` 줄) · test-output(green N/N·PASS N·N passed·all green·red→green·실패 0·npm test N) · capture(.png·캡처·스크린샷) · run-output(rc=N·exit N·검증 … ✓)
코드펜스·인용(`>`) 안의 패턴은 규약 설명문이라 세지 않는다. 인라인 코드는 세지 않으면 `rc=0` 같은
실제 증적이 사라지므로 **남기되**, `TDD(종결)` 는 줄 첫머리 불릿일 때만 인정한다.
표본 = ✅/🏁 + «완료» 절의 `## Issue<N>` 블록(서브 이슈 별개) 중 절 첫머리(최신)부터 N건. archive(issue_OLD.md) 제외.
prj 번호 → 경로는 `projects/<번호>` 파일(첫 줄) — 읽기만 한다. 설치 위치는 `$FPM_BASE` 또는 자기 위치로 자기 해석.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FPM_BASE = os.environ.get('FPM_BASE') or os.path.dirname(HERE)

FENCE_RE = re.compile(r'^(```|~~~).*?^\1[^\n]*$', re.S | re.M)
QUOTE_RE = re.compile(r'^\s*>.*$', re.M)
TOP_RE = re.compile(r'^# (.*)$', re.M)
BLOCK_RE = re.compile(r'^#{2,4}\s+Issue\d+(?:_\d+)*\b', re.M)
TDD_RE = re.compile(r'^\s*[*-]\s*TDD\(종결\)\s*:', re.M)
TEST_OUT_RES = [
    re.compile(r'\bgreen\s*\d+\s*/\s*\d+', re.I),
    re.compile(r'\b(?:PASS|FAIL)\s*\d+', re.I),
    re.compile(r'\b\d+\s*/\s*\d+\s*(?:PASS|통과)', re.I),
    re.compile(r'\b\d+\s+(?:passed|failed)\b', re.I),
    re.compile(r'\ball\s+(?:green|pass(?:ed)?)\b', re.I),
    re.compile(r'\bred\s*(?:→|->)\s*green\b', re.I),
    re.compile(r'실패\s*0\b'),
    re.compile(r'(?:npm\s+(?:run\s+)?test\S*|test:\w+|pytest|pgTAP|selftest|typecheck|Tests?)\s*\d+', re.I),
    re.compile(r'\b\d+\s*(?:건|개)?\s*(?:green|PASS|통과)\b', re.I),
]
CAPTURE_RES = [re.compile(r'\.(?:png|jpe?g|gif|webp)\b', re.I), re.compile(r'캡처|스크린샷')]
RUN_RES = [re.compile(r'\brc\s*[=:]?\s*\d+'), re.compile(r'검증[^\n]*✓'), re.compile(r'\bexit\s*(?:code\s*)?[=:]?\s*\d+', re.I)]


def strip_noise(text):
    return QUOTE_RE.sub('', FENCE_RE.sub('', text))


def classify_block(text):
    t = strip_noise(text)
    kinds = []
    if TDD_RE.search(t):
        kinds.append('tdd')
    if any(r.search(t) for r in TEST_OUT_RES):
        kinds.append('test-output')
    if any(r.search(t) for r in CAPTURE_RES):
        kinds.append('capture')
    if any(r.search(t) for r in RUN_RES):
        kinds.append('run-output')
    return {'evidence': bool(kinds), 'kinds': kinds}


def completed_blocks(text):
    """완료 절(✅·🏁 + 완료)의 이슈 블록 목록 — 절 안 문서 순서."""
    tops = list(TOP_RE.finditer(text))
    blocks = []
    for i, m in enumerate(tops):
        title = m.group(1)
        if '완료' not in title or not re.match(r'\s*(?:✅|🏁)', title):
            continue
        end = tops[i + 1].start() if i + 1 < len(tops) else len(text)
        sect = text[m.end():end]
        heads = list(BLOCK_RE.finditer(sect))
        for j, h in enumerate(heads):
            b_end = heads[j + 1].start() if j + 1 < len(heads) else len(sect)
            blocks.append(sect[h.start():b_end])
    return blocks


def measure(issue_md, last):
    out = {'file': str(issue_md), 'total': 0, 'with_evidence': 0, 'rate': None,
           'skipped_reason': None, 'kinds': {}, 'no_evidence_issues': []}
    try:
        with open(issue_md, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        out['skipped_reason'] = 'no-file'
        return out
    blocks = completed_blocks(text)[:max(last, 0)]
    if not blocks:
        out['skipped_reason'] = 'no-completed'
        return out
    for b in blocks:
        r = classify_block(b)
        out['total'] += 1
        if r['evidence']:
            out['with_evidence'] += 1
            for k in r['kinds']:
                out['kinds'][k] = out['kinds'].get(k, 0) + 1
        else:
            out['no_evidence_issues'].append(b.splitlines()[0].lstrip('# ').strip()[:80])
    out['rate'] = out['with_evidence'] / out['total']
    return out


def prj_issue_path(prj):
    pf = os.path.join(FPM_BASE, 'projects', str(prj))
    try:
        with open(pf, encoding='utf-8') as f:
            root = f.readline().strip()
    except OSError:
        return None
    return os.path.join(os.path.expanduser(root), 'Issue.md')


def main(argv=None):
    ap = argparse.ArgumentParser(description='완료 이슈 증적 첨부율 측정 (Issue775)')
    ap.add_argument('--prj', help='prj 번호(쉼표 나열) — projects/<번호> 로 경로 해석')
    ap.add_argument('--file', action='append', help='Issue.md 경로(반복 가능)')
    ap.add_argument('--last', type=int, default=20)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    targets = []
    for p in (a.prj.split(',') if a.prj else []):
        p = p.strip()
        targets.append((p, prj_issue_path(p)))
    for f in a.file or []:
        targets.append((os.path.basename(os.path.dirname(os.path.abspath(f))) or f, f))
    if not targets:
        ap.error('--prj 또는 --file 필요')
    res = []
    for name, path in targets:
        m = measure(path, a.last) if path else {'file': None, 'total': 0, 'with_evidence': 0, 'rate': None,
                                                'skipped_reason': 'no-prj', 'kinds': {}, 'no_evidence_issues': []}
        m['prj'] = name
        res.append(m)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for m in res:
            rate = '-' if m['rate'] is None else '%.0f%%' % (m['rate'] * 100)
            print('prj%s\t%s/%s\t%s\t%s' % (m['prj'], m['with_evidence'], m['total'], rate, m['skipped_reason'] or ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
