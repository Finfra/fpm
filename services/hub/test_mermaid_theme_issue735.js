#!/usr/bin/env node
// Issue735 회귀 테스트 — hub mermaid 밝은 배경 테마는 `default` 다(`neutral` 아님).
//
//   왜 필요한가: `neutral` 은 mermaid 공식 정의상 인쇄용 흑백 테마라 색 미지정 다이어그램(pie 등)이
//   회색 단계로만 그려지고 흰 조각은 범례가 사라진다(2026-11-07 실측). Issue58 흰 배경 정책의 요건은
//   «다크 금지» 이지 «무채색» 이 아니다. 서버가 실제로 싣는 MERMAID_JS 를 그대로 실행해
//   mermaid.initialize 에 넘기는 theme 을 배경 밝기별로 고정한다(Issue245 dark 판정은 유지).
//
//   실행: node plugins/fpm-core/services/hub/test_mermaid_theme_issue735.js
//   종료: 0=전건 통과 · 1=판정 실패 · 2=스크립트 취득 실패
'use strict';
const vm = require('vm');
const { execFileSync } = require('child_process');

let js;
try {
  const out = execFileSync('python3', ['-c',
    'import json, md_shell; print(json.dumps(md_shell.MERMAID_JS))'],
  { cwd: __dirname, encoding: 'utf-8', stdio: ['ignore', 'pipe', 'inherit'] });
  js = JSON.parse(out.trim().split('\n').pop());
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

// 배경색 → mermaid.initialize 에 넘긴 theme (노드 0개라 initialize 까지만 돈다)
async function themeFor(bg) {
  const calls = [];
  const sandbox = {
    console,
    getComputedStyle: () => ({ backgroundColor: bg }),
    document: { body: {}, querySelectorAll: () => [], createElement: () => ({}) },
  };
  sandbox.window = sandbox;
  sandbox.mermaid = { initialize: (c) => calls.push(c), parse: async () => true, run: async () => {} };
  vm.createContext(sandbox);
  vm.runInContext(js, sandbox);
  await sandbox.hubMermaid.run(sandbox.document);
  return calls.length ? calls[0].theme : undefined;
}

(async () => {
  check('MERMAID_JS 가 있다', js.length > 0);
  check('밝은 배경(흰색) → theme default', (await themeFor('rgb(255, 255, 255)')) === 'default',
    await themeFor('rgb(255, 255, 255)'));
  check('밝은 배경(투명 rgba 0) → theme default', (await themeFor('rgba(0, 0, 0, 0)')) === 'default');
  check('어두운 배경 → theme dark (Issue245 유지)', (await themeFor('rgb(30, 30, 30)')) === 'dark');
  check('neutral 테마가 소스에 남아 있지 않다', !/neutral/.test(js));
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
