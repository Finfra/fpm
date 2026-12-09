#!/usr/bin/env node
// Issue663_9 UI 스모크 (plan P2-4) — 격리 hub 가 내려준 주요 화면의 인라인 스크립트를 **그대로** vm 에서 실행해
//   구문 오류·최상위 참조 오류·부트스트랩 예외가 없는지 판정한다.
//
//   왜: 화면별 JS 테스트(521·554·558 …)는 고친 증상 하나씩만 본다. 같은 페이지의 다른 줄이 깨져도
//   (괄호 누락·이름 바뀐 전역·오타) 브라우저에서 화면 전체가 빈 채로 뜨는데 어느 러너도 몰랐다.
//   DOM 은 «무엇을 물어도 함수이자 객체인» Proxy 로 흉내 낸다 — 판정 대상은 렌더 결과가 아니라 «죽지 않음» 이다.
//
//   판정: 화면마다 ① HTTP 200 + HTML ② 인라인 <script> 1개 이상 ③ 각 스크립트 vm 실행 무예외
//         ④ 부트스트랩이 setTimeout/setInterval/이벤트로 미룬 콜백도 1회씩 실행해 무예외(fetch 는 빈 JSON)
//
//   실행: node plugins/fpm-core/services/hub/test_ui_smoke_issue663.js [base]
//         (기본값 없음 — FPM_HUB_BASE 또는 base 인자, 운영 hub 무접촉)
//   종료: 0=전건 통과 · 1=판정 실패 · 2=격리 hub 미지정·취득 실패
'use strict';
const vm = require('vm');
const BASE = (process.argv[2] || process.env.FPM_HUB_BASE || '').replace(/\/$/, '');
if (!BASE) {   // 운영 hub 기본값을 두지 않는다 — 격리 강제(prj1#Issue663_9)
  console.error('FPM_HUB_BASE 미설정 — 격리 hub 가 필요하다(운영 hub 무접촉). bash tdd/run-playlist.sh --only ui-smoke 또는 base 인자');
  process.exit(2);
}
const PAGES = ['/hub-shell', '/hub?_shell=1', '/mq', '/fbot-map'];   // 홈(보드 카드·핀봇)은 /hub 임베드 — /boards·/projects-list 는 JSON API

function get(url){
  const http = url.startsWith('https') ? require('https') : require('http');
  return new Promise((ok, no) => {
    http.get(url, r => { let b=''; r.on('data', c=>b+=c); r.on('end', ()=>ok({code:r.statusCode, type:r.headers['content-type']||'', body:b})); })
      .on('error', no);
  });
}

// 무엇을 물어도 답하는 DOM — 호출 가능·속성 접근 가능·문자열/숫자 변환 가능
function anything(){
  const fn = function(){ return anything(); };
  return new Proxy(fn, {
    get(t, k){
      if (k === Symbol.toPrimitive) return h => (h === 'number' ? 0 : '');
      if (k === Symbol.iterator) return function*(){};
      if (k === 'then') return undefined;            // await 가 thenable 로 오인하지 않게
      if (k === 'length') return 0;
      if (k in t && k !== 'call' && k !== 'apply' && k !== 'bind') return t[k];
      return (t[k] = anything());
    },
    set(t, k, v){ t[k] = v; return true; },
    apply(){ return anything(); },
    construct(){ return anything(); },
    has(){ return true; },
  });
}

function sandbox(path, later){
  const store = {};
  const defer = f => { if (typeof f === 'function') later.push(f); return later.length; };
  const ctx = {
    console: { log(){}, info(){}, warn(){}, error(){}, debug(){} },
    URL, URLSearchParams, Date, Math, JSON, Promise, Map, Set, WeakMap, RegExp, Array, Object, String, Number,
    Boolean, Error, TypeError, Symbol, parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent,
    encodeURI, decodeURI, escape, unescape, structuredClone: x => JSON.parse(JSON.stringify(x)), Intl,
    document: anything(), navigator: anything(), screen: anything(), performance: { now: () => 0 },
    location: { href: BASE + path, origin: BASE, pathname: path.split("?")[0], search: path.includes("?") ? path.slice(path.indexOf("?")) : "", hash: '', host: 'x', reload(){}, assign(){}, replace(){} },
    history: { pushState(){}, replaceState(){}, back(){} },
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    sessionStorage: { getItem: () => null, setItem(){}, removeItem(){} },
    setTimeout: defer, setInterval: defer, clearTimeout(){}, clearInterval(){}, requestAnimationFrame: defer,
    queueMicrotask: defer,
    addEventListener: (ev, f) => defer(f), removeEventListener(){},
    fetch: () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}), text: () => Promise.resolve('') }),
    EventSource: function(){ return anything(); }, WebSocket: function(){ return anything(); },
    MutationObserver: function(){ return anything(); }, ResizeObserver: function(){ return anything(); },
    IntersectionObserver: function(){ return anything(); }, AbortController: function(){ return { signal: anything(), abort(){} }; },
    Blob: function(){}, FormData: function(){ return anything(); }, Image: function(){ return anything(); },
    getComputedStyle: () => anything(), matchMedia: () => anything(), alert(){}, confirm: () => false, prompt: () => null,
    open: () => anything(), close(){}, scrollTo(){}, getSelection: () => anything(), CSS: anything(), mermaid: anything(),
    hljs: anything(), devicePixelRatio: 1, innerWidth: 1280, innerHeight: 800,
  };
  ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx; ctx.top = ctx; ctx.parent = ctx;
  return ctx;
}

let PASS = 0, FAIL = 0;
const ok = m => { PASS++; console.log('  ok   ' + m); };
const bad = m => { FAIL++; console.log('  FAIL ' + m); };

(async () => {
  console.log('[test_ui_smoke_issue663] ' + BASE);
  for (const p of PAGES) {
    let r;
    try { r = await get(BASE + p); }
    catch (e) { console.error(`⛔ 취득 실패 ${p}: ${e.message}`); process.exit(2); }
    // 핀봇 원장(실 레지스트리)이 빈 머신(소비자)에서 /fbot-map 은 «핀봇이 아직 없습니다» 안내 404 가 정상 — 렌더할 화면이 없어 건너뛴다 (Issue776 · fg1 실측)
    if (p === '/fbot-map' && r.code === 404 && r.body.includes('핀봇이 아직 없습니다')) { console.log(`  skip ${p} — 핀봇 원장 비어 안내 404(렌더 대상 없음)`); continue; }
    if (r.code !== 200 || !/html/.test(r.type)) { bad(`${p} HTTP 200 HTML (code=${r.code} type=${r.type})`); continue; }
    const scripts = [...r.body.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type="(?:application\/json|text\/template|module)")[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
    if (!scripts.length) { bad(`${p} 인라인 스크립트 없음`); continue; }
    const later = [];
    const ctx = vm.createContext(sandbox(p, later));
    let err = null;
    scripts.forEach((js, i) => {
      if (err) return;
      try { vm.runInContext(js, ctx, { filename: `${p}#${i}`, timeout: 3000 }); }
      catch (e) { err = `${p}#${i} ${e.name}: ${e.message}`; }
    });
    // 미룬 콜백 1회 — 부트스트랩(load()·DOMContentLoaded)이 여기서 돈다. 콜백이 또 미룬 것은 돌리지 않는다
    for (const f of later.splice(0, 200)) {
      if (err) break;
      try { const v = f(anything()); if (v && typeof v.then === 'function') await v.catch(e => { throw e; }); }
      catch (e) { err = `${p} 지연 콜백 ${e.name}: ${e.message}`; }
    }
    await new Promise(res => setImmediate(res));
    if (err) bad(`${p} 스크립트 ${scripts.length}개 실행 — ${err}`);
    else ok(`${p} 스크립트 ${scripts.length}개 실행 무예외`);
  }
  console.log(`\n결과: PASS ${PASS} / FAIL ${FAIL}`);
  process.exit(FAIL ? 1 : 0);
})();
