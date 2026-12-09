#!/usr/bin/env node
// Issue754 회귀 테스트 — /mq «할 일 묶음» 보기: 묶음 안 항목 행이 묶음 머리보다 한 단계 안으로 들여써진다.
//
//   증상(2026-11-14 캡처): 행 체크박스(.grow .gline 좌측 패딩 .7rem)가 머리 펼침 기호(▾)와 같은 열에 붙어
//   머리·항목이 같은 깊이로 보였다 — 박스 그루핑은 되었지만 위계가 안 읽힘.
//
//   판정 ① .grow 에 좌측 들여쓰기(margin-left)가 있다 — 행 구분선도 들여쓴 자리에서 시작해 위계가 보인다
//   판정 ② 행 체크박스 x(= .grow margin-left + .gline padding-left) 가 머리 체크박스 x(= h3 padding-left + .tw 폭 + gap)보다 오른쪽
//   판정 ③ 좁은 창(max-width:600px)에서는 들여쓰기를 줄인다 — 제목 열 폭을 지킨다
//
//   실행: node plugins/fpm-core/services/hub/test_mq_group_indent_issue754.js
//   종료: 0=전건 통과 · 1=판정 실패 · 2=페이지 취득 실패
'use strict';
const fs = require('fs');
const path = require('path');

let src;
try { src = fs.readFileSync(path.join(__dirname, 'hub_page_mq.py'), 'utf8'); }
catch (e) { console.error('페이지 취득 실패:', e.message); process.exit(2); }
const css = (src.match(/<style>([\s\S]*?)<\/style>/) || [])[1];
if (!css) { console.error('<style> 블록 없음'); process.exit(2); }

let fail = 0;
const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fail++; };
const rem = (v) => { const m = String(v || '').match(/^(-?[\d.]+)rem$/); return m ? +m[1] : NaN; };
// 미디어쿼리 밖(최상위) 규칙만 — 중괄호 깊이 0 에서 끝나는 선택자
function topRules(text) {
  const out = []; let depth = 0, sel = '', body = '', inMedia = false;
  for (const ch of text) {
    if (ch === '{') { depth++; if (depth === 1 && /@media/.test(sel)) inMedia = true; if (depth === 1) body = ''; else body += ch; continue; }
    if (ch === '}') { depth--; if (depth === 0) { if (!inMedia) out.push([sel.trim(), body]); inMedia = false; sel = ''; } else body += ch; continue; }
    if (depth === 0) sel += ch; else body += ch;
  }
  return out;
}
const decl = (rules, selector, prop) => {
  let v; for (const [s, b] of rules) if (s.split(',').map(x => x.trim()).includes(selector)) {
    for (const d of b.split(';')) { const [k, ...r] = d.split(':'); if (k && k.trim() === prop) v = r.join(':').trim(); }
  }
  return v;
};
// padding 축약형의 좌측 값 — 4값 l · 2·3값 h · 1값 그대로
const padLeft = (v) => { const p = String(v || '').trim().split(/\s+/); return p[3] ?? p[1] ?? p[0]; };

const R = topRules(css.replace(/\/\*[\s\S]*?\*\//g, ''));   // 주석은 다음 선택자 앞에 붙어 매칭을 깨므로 먼저 제거
const gMargin = rem(decl(R, '.grow', 'margin-left'));
ok(gMargin > 0, `① .grow margin-left > 0 (실측 ${decl(R, '.grow', 'margin-left')})`);

const linePadL = rem(padLeft(decl(R, '.grow .gline', 'padding')));
const h3PadL = rem(padLeft(decl(R, '.grp>h3', 'padding')));
const twW = rem(decl(R, '.grp>h3 .tw', 'width'));
const h3Gap = rem(decl(R, '.grp>h3', 'gap'));
const rowX = (gMargin || 0) + linePadL, headX = h3PadL + twW + h3Gap;
ok(rowX > headX, `② 행 체크박스 x ${rowX.toFixed(2)}rem > 머리 체크박스 x ${headX.toFixed(2)}rem`);

// 600px 블록이 여럿일 수 있다 — 기본 .grow 규칙보다 **뒤에** 있어야 덮어쓴다(같은 명시도는 나중 규칙이 이김)
const baseAt = css.search(/\n\.grow\{/);
const m600 = [...css.matchAll(/@media\(max-width:600px\)\{([\s\S]*?)\n\}/g)].filter(m => m.index > baseAt).map(m => m[1]).join('\n');
const mm = m600.match(/\.grow\{[^}]*margin-left:([\d.]+rem)/);
ok(!!mm && rem(mm[1]) < gMargin, `③ 600px 이하 .grow margin-left 축소 (실측 ${mm ? mm[1] : '없음'})`);

console.log(fail ? `\n${fail}건 실패` : '\n전건 통과');
process.exit(fail ? 1 : 0);
