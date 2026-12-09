#!/usr/bin/env node
// Issue721 회귀 테스트 — hub `/md-doc` 가 md 의 로컬 파일 링크를 VSCode 프리뷰와 같은 대상으로 연다.
//
//   왜 필요한가: 같은 md 가 VSCode 프리뷰에서는 열리는데 hub 에서는 깨졌다(prj4 실측 2026-11-03).
//     A 상대 링크 → `/md-doc` URL 기준으로 해석돼 엉뚱한 곳 · C `vscode://file/~/` → `~` 미확장 ·
//     D `file:///` → DOMPurify 가 href 를 지워 «거짓 링크» 만 남음. D 때문에 변환은 sanitize **전**
//     (marked walkTokens)에 해야 한다 — 그래서 순서 계약도 여기서 고정한다.
//
//   서버가 실제로 싣는 RENDER_JS 원문을 vm 으로 실행한다(marked·DOMPurify·DOM 은 대역).
//
//   실행: node plugins/fpm-core/services/hub/test_md_links_issue721.js
//   종료: 0=전건 통과 · 1=판정 실패 · 2=스크립트 취득 실패
'use strict';
const vm = require('vm');
const { execFileSync } = require('child_process');

let RENDER_JS;
try {
  const out = execFileSync('python3', ['-c',
    'import json, md_shell; print(json.dumps(md_shell.RENDER_JS))'],
  { cwd: __dirname, encoding: 'utf-8', stdio: ['ignore', 'pipe', 'inherit'] });
  RENDER_JS = JSON.parse(out.trim().split('\n').pop());
} catch (e) {
  console.error('스크립트 취득 실패:', e.message);
  process.exit(2);
}

let pass = 0, fail = 0;
function check(name, cond, detail) {
  if (cond) { pass++; console.log('  ok   ' + name); return; }
  fail++;
  console.log('  FAIL ' + name + (detail === undefined ? '' : '\n       ' + JSON.stringify(detail)));
}

// --- 최소 DOM 대역: hubRenderMd 가 부르는 것만 ---
function fakeEl() {
  return {
    children: [], innerHTML: '', className: '', textContent: '',
    appendChild(c) { this.children.push(c); return c; },
    querySelectorAll() { return []; },
    setAttribute() {}, getAttribute() { return ''; },
  };
}
function makeCtx(markedImpl, sanitized) {
  const win = {};
  const ctx = {
    window: win, console,
    document: { createElement: () => fakeEl() },
    URL, encodeURIComponent, decodeURIComponent, encodeURI,
  };
  win.document = ctx.document;
  if (markedImpl) {
    win.marked = markedImpl;
    win.DOMPurify = { sanitize(raw) { sanitized.push(raw); return raw; } };
  }
  vm.createContext(ctx);
  vm.runInContext(RENDER_JS, ctx);
  return win;
}

const sanitized = [];
const win = makeCtx(null, sanitized);
const L = win.hubLinks;
check('window.hubLinks.href 노출', L && typeof L.href === 'function');
if (!L || typeof L.href !== 'function') {
  console.log(`\nPASS=${pass} FAIL=${fail}`);
  process.exit(1);
}

const DOC = '/Users/u/_git/__all/social/_doc_work/report/a.md';
const OPTS = {
  home: '/Users/u',
  mdOpen: ['/Users/u/_git/__all/social/_doc_work/plan/p.md'],
};
const H = (href, doc, opts) => L.href(href, doc === undefined ? DOC : doc, opts || OPTS);
// Issue722: 로컬 대상은 vscode://file 이 아니라 서버 브리지 /open-local — 소속 프로젝트 창에서 연다
const OL = (abs, line) => '/open-local?path=' + encodeURIComponent(abs) + (line ? '&line=' + line : '');

// A — 상대 링크
check('A 상대 링크(비 md) → /open-local<문서 기준 절대경로>',
  H('../../../___common/_rsc/hermes.png') === OL('/Users/u/_git/__all/___common/_rsc/hermes.png'),
  H('../../../___common/_rsc/hermes.png'));
check('A 상대 링크 ./ · 같은 폴더',
  H('./b.txt') === OL('/Users/u/_git/__all/social/_doc_work/report/b.txt'), H('./b.txt'));
check('A 상대 .md 이고 서버가 열 수 있다고 한 경로 → /md-doc?path=',
  H('../plan/p.md') === '/md-doc?path=' + encodeURIComponent('/Users/u/_git/__all/social/_doc_work/plan/p.md'),
  H('../plan/p.md'));
check('A 상대 .md 지만 열 수 없는 경로(Issue.md 등) → /open-local',
  H('../../Issue.md') === OL('/Users/u/_git/__all/social/Issue.md'), H('../../Issue.md'));
check('A #L42 → vscode :42 (VSCode 프리뷰 라인 링크 대칭)',
  H('../../src/x.ts#L42') === OL('/Users/u/_git/__all/social/src/x.ts', 42), H('../../src/x.ts#L42'));
check('A 퍼센트 인코딩 디코드 후 재인코딩(한글·공백)',
  H('../a%20b/한글.png') === OL('/Users/u/_git/__all/social/_doc_work/a b/한글.png'),
  H('../a%20b/한글.png'));
check('A 문서 경로 모르면(라이브 텍스트 블록) 상대 링크 원형 유지',
  H('../x.png', '') === '../x.png', H('../x.png', ''));

// C — vscode 틸드 · bare 틸드
check('C vscode://file/~/… → 홈 확장',
  H('vscode://file/~/_git/x.md') === OL('/Users/u/_git/x.md'), H('vscode://file/~/_git/x.md'));
check('C ~/… → 홈 기준 /open-local',
  H('~/_git/y.png') === OL('/Users/u/_git/y.png'), H('~/_git/y.png'));
check('C 홈 미주입이면 원형 유지(추측 금지)',
  H('vscode://file/~/a', DOC, { home: '' }) === 'vscode://file/~/a', H('vscode://file/~/a', DOC, { home: '' }));

// D — file:///
check('D file:///abs → /open-local',
  H('file:///Users/u/_git/z.png') === OL('/Users/u/_git/z.png'), H('file:///Users/u/_git/z.png'));
check('D file://localhost/abs → /open-local',
  H('file://localhost/Users/u/z.png') === OL('/Users/u/z.png'), H('file://localhost/Users/u/z.png'));
check('D file:///~/… → 홈 확장 (prj4 후속 2026-11-03)',
  H('file:///~/_git/z.png') === OL('/Users/u/_git/z.png'), H('file:///~/_git/z.png'));
check('D file://~/… (호스트 자리 ~) → 홈 확장',
  H('file://~/_git/z.png') === OL('/Users/u/_git/z.png'), H('file://~/_git/z.png'));
check('D file:///~/ 홈 미주입이면 원형 유지(추측 금지)',
  H('file:///~/a', DOC, { home: '' }) === 'file:///~/a', H('file:///~/a', DOC, { home: '' }));
check('D 원격 file://host/… 는 원형 유지',
  H('file://other/Users/u/z.png') === 'file://other/Users/u/z.png', H('file://other/Users/u/z.png'));

// Issue722 — 명시 vscode://file 절대경로도 브리지로(같은 창 규칙을 한 곳에서). :줄 은 line 으로
check('722 vscode://file/abs → /open-local',
  H('vscode://file/Users/u/a.md') === OL('/Users/u/a.md'), H('vscode://file/Users/u/a.md'));
check('722 vscode://file/abs:42 → line=42',
  H('vscode://file/Users/u/x.ts:42') === OL('/Users/u/x.ts', 42), H('vscode://file/Users/u/x.ts:42'));
check('722 vscode://file/abs:42:7 → line=42 (열은 버림)',
  H('vscode://file/Users/u/x.ts:42:7') === OL('/Users/u/x.ts', 42), H('vscode://file/Users/u/x.ts:42:7'));
check('722 폴더 링크(끝 /) → 같은 브리지, 슬래시 정규화',
  H('../../../___common/_rsc/') === OL('/Users/u/_git/__all/___common/_rsc'), H('../../../___common/_rsc/'));
check('722 vscode://file 퍼센트 인코딩 경로 디코드',
  H('vscode://file/Users/u/a%20b/c.png') === OL('/Users/u/a b/c.png'), H('vscode://file/Users/u/a%20b/c.png'));
check('722 /md-doc 로 열리는 .md 는 그대로 /md-doc (브리지 아님)',
  H('../plan/p.md').indexOf('/md-doc?path=') === 0, H('../plan/p.md'));

// 회귀 가드 — 손대지 않는 것
for (const keep of ['https://ex.com/a', 'mailto:a@b.c', '#sec',
  '/hub', '//ex.com/x', 'javascript:alert(1)', 'data:text/html,x']) {
  check('원형 유지: ' + keep, H(keep) === keep, H(keep));
}

// 순서 계약 — 변환은 sanitize 전(walkTokens). sanitize 뒤에는 file: href 가 이미 지워져 있다.
const seenOpts = [];
const markedStub = {
  parse(md, opt) {
    seenOpts.push(opt);
    const tok = { type: 'link', href: 'file:///Users/u/q.png', tokens: [] };
    const img = { type: 'image', href: 'rel.png' };
    if (opt && typeof opt.walkTokens === 'function') { opt.walkTokens(tok); opt.walkTokens(img); }
    return '<a href="' + tok.href + '">q</a><img src="' + img.href + '">';
  },
};
const sani2 = [];
const win2 = makeCtx(markedStub, sani2);
win2.hubRenderMd(fakeEl(), '[q](file:///Users/u/q.png)', DOC, OPTS);
check('hubRenderMd 가 marked 에 walkTokens 를 넘긴다', seenOpts[0] && typeof seenOpts[0].walkTokens === 'function');
check('sanitize 입력에 이미 변환된 href(/open-local) — sanitize 전 변환',
  sani2[0] && sani2[0].indexOf('href="' + OL('/Users/u/q.png') + '"') >= 0, sani2[0]);
check('이미지 토큰은 건드리지 않음(/htm-res 재작성 담당)',
  sani2[0] && sani2[0].indexOf('src="rel.png"') >= 0, sani2[0]);

console.log(`\nPASS=${pass} FAIL=${fail}`);
process.exit(fail ? 1 : 0);
