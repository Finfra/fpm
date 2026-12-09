#!/usr/bin/env node
// Issue673 — 대시보드 인페이지 질문 모달(JS) 최소 회귀 테스트.
//   hub_page_dash.ASK_INPAGE_JS 상수를 python 으로 꺼내(서버·hub 기동 불필요) node vm 안에서 스텁 DOM 으로 실행한다.
//   검증: 연결 파라미터 · ask-open 모달 · 큐(한 번에 하나) · 응답 확인 애니메이션 뒤 다음 질문 · ask-closed 동기 닫기 ·
//        Esc 닫기/재호출 · 숨은 탭 제목 깜빡임(큐만) · 가시성 보고 · 외부 origin/비정상 입력 무시.
//   실행: node plugins/fpm-core/services/hub/test_ask_inpage_modal_issue673.js
'use strict';
const vm = require('vm');
const path = require('path');
const { spawnSync } = require('child_process');

const r = spawnSync('python3', ['-I', '-c',
  'import sys; sys.path.insert(0, sys.argv[1]); import hub_page_dash; sys.stdout.write(hub_page_dash.ASK_INPAGE_JS)', __dirname],
  { encoding: 'utf8' });
if (r.status !== 0 || !r.stdout) {
  console.error('⛔ ASK_INPAGE_JS 추출 실패: ' + (r.stderr || '').trim().split('\n').slice(-1)[0]);
  process.exit(2);
}
const SRC = r.stdout;

// ── 스텁 DOM ────────────────────────────────────────────────────────────
function mkEl(tag) {
  const el = {
    tagName: String(tag).toUpperCase(), children: [], parent: null, style: {}, attrs: {}, _l: {}, _cls: new Set(),
    hidden: false, textContent: '', src: '', className: '',
    classList: null,
    appendChild(c) { c.parent = el; el.children.push(c); return c; },
    remove() { if (el.parent) el.parent.children = el.parent.children.filter(x => x !== el); el.parent = null; },
    setAttribute(k, v) { el.attrs[k] = String(v); if (k === 'src') el.src = String(v); },
    getAttribute(k) { return el.attrs[k]; },
    addEventListener(t, f) { (el._l[t] = el._l[t] || []).push(f); },
    focus() {},
    contains(x) { while (x) { if (x === el) return true; x = x.parent; } return false; },
    fire(t, ev) { (el._l[t] || []).forEach(f => f(ev || {})); },
  };
  el.classList = {
    add: (...c) => c.forEach(x => el._cls.add(x)), remove: (...c) => c.forEach(x => el._cls.delete(x)),
    contains: c => el._cls.has(c), toggle: (c, f) => { const on = f === undefined ? !el._cls.has(c) : !!f; on ? el._cls.add(c) : el._cls.delete(c); return on; },
  };
  return el;
}
function walk(el, fn) { fn(el); el.children.forEach(c => walk(c, fn)); }

function sandbox() {
  const timers = []; let tid = 0;
  const fetches = [];
  const sources = [];
  const docL = {}, winL = {};
  const document = {
    title: 'fPm Hub', visibilityState: 'visible', head: mkEl('head'), body: mkEl('body'), documentElement: mkEl('html'),
    createElement: mkEl,
    addEventListener(t, f) { (docL[t] = docL[t] || []).push(f); },
  };
  function ES(url) { this.url = url; this.l = {}; sources.push(this); }
  ES.prototype.addEventListener = function (t, f) { (this.l[t] = this.l[t] || []).push(f); };
  ES.prototype.close = function () { this.closed = true; };
  const ctx = {
    document, console, JSON, Math, Date, URL, encodeURIComponent, decodeURIComponent, String, Array, Object, RegExp, Number,
    location: { origin: 'http://hub.test', href: 'http://hub.test/hub', host: 'hub.test' },
    EventSource: ES,
    fetch: (u, o) => { fetches.push({ url: u, opts: o || {} }); return Promise.resolve({ ok: true, json: () => Promise.resolve({}) }); },
    setTimeout: (f, ms) => { timers.push({ id: ++tid, f, ms, iv: false }); return tid; },
    setInterval: (f, ms) => { timers.push({ id: ++tid, f, ms, iv: true }); return tid; },
    clearTimeout: id => { const i = timers.findIndex(t => t.id === id); if (i >= 0) timers.splice(i, 1); },
    clearInterval: id => { const i = timers.findIndex(t => t.id === id); if (i >= 0) timers.splice(i, 1); },
    addEventListener(t, f) { (winL[t] = winL[t] || []).push(f); },
    __hubTitleLock: 'fPm Hub',
  };
  ctx.window = ctx; ctx.globalThis = ctx;
  return { ctx, document, timers, fetches, sources, docL, winL };
}

let fail = 0;
const check = (name, cond) => { if (!cond) fail++; console.log(`${cond ? '✅' : '❌'} ${name}`); };

const A = 'a'.repeat(16), B = 'b'.repeat(16), C = 'c'.repeat(16);
const openEv = (id, title) => ({ data: JSON.stringify({ id, title: title || ('질문 ' + id[0]), url: '/ask-form?id=' + id }) });
const closeEv = id => ({ data: JSON.stringify({ id }) });

function boot(visible) {
  const S = sandbox();
  if (visible === false) S.document.visibilityState = 'hidden';
  vm.runInNewContext(SRC, S.ctx, { filename: 'ask-inpage.js' });
  S.api = S.ctx.__fpmAskInpage;
  S.es = S.sources[0];
  S.emit = (type, ev) => ((S.es && S.es.l[type]) || []).forEach(f => f(ev));
  S.iframes = () => { const o = []; walk(S.document.body, e => { if (e.tagName === 'IFRAME') o.push(e); }); return o; };
  S.runTimers = () => { const t = S.timers.filter(x => !x.iv); t.forEach(x => { S.timers.splice(S.timers.indexOf(x), 1); x.f(); }); };
  S.winFire = (type, ev) => (S.winL[type] || []).forEach(f => f(ev));
  S.docFire = (type, ev) => (S.docL[type] || []).forEach(f => f(ev || {}));
  return S;
}

// ── 1. 부팅·연결 ────────────────────────────────────────────────────────
let S = boot(true);
check('테스트 API(window.__fpmAskInpage) 노출', !!S.api && typeof S.api.state === 'function' && /^[A-Za-z0-9_-]{1,64}$/.test(S.api.cid));
check('EventSource /ask-dash-events?cid=…&visible=1 로 연결', S.es && S.es.url === '/ask-dash-events?cid=' + S.api.cid + '&visible=1');
check('초기 상태: 모달 없음', S.api.state().current === null && S.api.state().queue.length === 0 && S.iframes().length === 0);

// ── 2. ask-open → 모달 ─────────────────────────────────────────────────
S.emit('ask-open', openEv(A, '첫 질문'));
let st = S.api.state();
check('ask-open: 현재 질문 = A, 모달 열림', st.current === A && st.open === true);
check('iframe 은 /ask-form?id=A (innerHTML 아님)', S.iframes().length === 1 && S.iframes()[0].src === '/ask-form?id=' + A);
let hasTitle = false; walk(S.document.body, e => { if (e.textContent === '첫 질문') hasTitle = true; });
check('질문 제목이 머리에 textContent 로 표시', hasTitle);
check('배경 dim 오버레이가 body 에 붙음', S.document.body.children.some(c => c.tagName === 'DIV'));

// ── 2b. 프로젝트 표기: 제목만으로는 어느 프로젝트의 질문인지 알 수 없다 ────────
let prjEl = null; walk(S.document.body, e => { if (e.className === 'fpm-aq-prj') prjEl = e; });
check('프로젝트 정보가 없으면 배지 숨김', prjEl && prjEl.hidden === true);
S.emit('ask-closed', closeEv(A));
S.emit('ask-open', { data: JSON.stringify({ id: A, title: '첫 질문', project: 'pm', emoji: '🎯', url: '/ask-form?id=' + A }) });
check('프로젝트명·이모지가 머리 배지에 textContent 로 표시', prjEl.hidden === false && prjEl.textContent === '🎯 pm');
S.emit('ask-closed', closeEv(A));

// ── 2c. Issue782 세션 표기·세션 열기: 같은 프로젝트의 세션이 여럿이면 프로젝트 칩만으로는 구별이 안 된다 ──
const FULL = 'c126ed5d-7ccd-49d9-a99f-9f535622fffd';
const byCls = c => { let o = null; walk(S.document.body, e => { if (e.className === c) o = e; }); return o; };
S.emit('ask-open', openEv(A, '첫 질문'));
let sesEl = byCls('fpm-aq-ses'), goEl = byCls('fpm-aq-go');
check('[782] 세션 정보가 없으면 세션 칩·세션 열기 버튼 숨김', sesEl && sesEl.hidden === true && goEl && goEl.hidden === true);
S.emit('ask-closed', closeEv(A));
S.emit('ask-open', { data: JSON.stringify({ id: A, title: '첫 질문', project: 'oracle', emoji: '🔮', sid: FULL, cwd: '/p/oracle',
  session: 'prj62 강의 및 내일 준비 분석', url: '/ask-form?id=' + A }) });
check('[782] 세션 제목이 머리 칩에 textContent 로 표시', sesEl.hidden === false && sesEl.textContent === 'prj62 강의 및 내일 준비 분석');
check('[782] 세션 칩 툴팁에 전체 세션 id', (sesEl.getAttribute('title') || '').indexOf(FULL) >= 0);
check('[782] 세션 열기 버튼 표시', goEl.hidden === false);
goEl.fire('click', {});
const os_ = S.fetches.filter(x => x.url === '/open-session');
check('[782] 세션 열기 클릭 → POST /open-session {cwd, sid}', os_.length === 1 && os_[0].opts.method === 'POST'
  && JSON.stringify(JSON.parse(os_[0].opts.body)) === JSON.stringify({ cwd: '/p/oracle', sid: FULL }));
check('[782] 세션 열기는 모달을 닫지 않음(답은 여기서 한다)', S.api.state().open === true && S.api.state().current === A);
S.docFire('keydown', { key: 'Escape' });
const pillEl = byCls('fpm-aq-pill');
check('[782] 재호출 버튼에도 세션 제목', pillEl.textContent.indexOf('prj62 강의 및 내일 준비 분석') >= 0);
S.api.reopen();
S.emit('ask-closed', closeEv(A));
S.emit('ask-open', { data: JSON.stringify({ id: A, title: '첫 질문', project: 'oracle', sid: FULL, cwd: '/p/oracle', session: '', url: '/ask-form?id=' + A }) });
check('[782] 제목을 못 구한 세션은 id 앞 8자로 표시', sesEl.hidden === false && sesEl.textContent === FULL.slice(0, 8));
S.emit('ask-closed', closeEv(A));
S.emit('ask-open', { data: JSON.stringify({ id: A, title: '첫 질문', sid: 'bad sid;', cwd: '/p', session: 'x', url: '/ask-form?id=' + A }) });
check('[782] 형식 위반 sid 는 무시(버튼 숨김)', goEl.hidden === true);
S.emit('ask-closed', closeEv(A));
S.emit('ask-open', openEv(A, '첫 질문'));

// ── 3. 큐: 동시 질문은 한 번에 하나 ────────────────────────────────────
S.emit('ask-open', openEv(B));
S.emit('ask-open', openEv(B));          // 중복 무시
st = S.api.state();
check('두 번째 질문은 큐에 대기(중복 제외), iframe 은 여전히 1개', st.current === A && st.queue.join() === B && S.iframes().length === 1);

// ── 4. 응답 → 확인 애니메이션 → 다음 질문 ──────────────────────────────
S.winFire('message', { origin: 'http://evil.test', data: { fpmAskAnswered: A } });
check('외부 origin 메시지 무시', S.api.state().current === A && S.api.state().checking === false);
S.winFire('message', { origin: 'http://hub.test', data: { fpmAskAnswered: B } });
check('현재가 아닌 id 의 응답 메시지 무시', S.api.state().current === A && S.api.state().checking === false);
S.winFire('message', { origin: 'http://hub.test', data: { fpmAskAnswered: A } });
check('응답 메시지: 체크 애니메이션 표시(아직 닫히지 않음)', S.api.state().checking === true && S.api.state().current === A);
S.emit('ask-closed', closeEv(A));       // 서버가 곧바로 보내는 ask-closed 가 애니메이션을 끊으면 안 된다
check('애니메이션 중 ask-closed 는 애니메이션을 끊지 않음', S.api.state().checking === true && S.api.state().current === A);
S.runTimers();
st = S.api.state();
check('애니메이션 뒤 닫히고 큐의 B 가 다음으로', st.current === B && st.checking === false && st.queue.length === 0);
check('iframe 은 B 로 교체(1개 유지)', S.iframes().length === 1 && S.iframes()[0].src === '/ask-form?id=' + B);

// ── 5. 다른 창에서 응답 → ask-closed 로 닫힘 ───────────────────────────
S.emit('ask-closed', closeEv(B));
st = S.api.state();
check('ask-closed(타 창 응답): 현재 질문 닫힘 + 모달 숨김', st.current === null && st.open === false && S.iframes().length === 0);
S.emit('ask-open', openEv(C));
S.emit('ask-open', openEv(A));
S.emit('ask-closed', closeEv(A));
check('큐에 있던 질문의 ask-closed: 큐에서 제거', S.api.state().current === C && S.api.state().queue.length === 0);

// ── 6. Esc 닫기 → 재호출 ───────────────────────────────────────────────
S.docFire('keydown', { key: 'Escape' });
st = S.api.state();
check('Esc: 모달 숨김(질문은 유지) + 재호출 버튼', st.open === false && st.current === C && st.dismissed === true && st.reopen === true);
S.api.reopen();
st = S.api.state();
check('재호출: 같은 질문 모달 다시 열림', st.open === true && st.current === C && st.dismissed === false);
S.emit('ask-closed', closeEv(C));

// ── 7. 비정상 입력 무시 ────────────────────────────────────────────────
S.emit('ask-open', { data: 'not json' });
S.emit('ask-open', { data: JSON.stringify({ id: 'xyz', title: 't', url: '/ask-form?id=xyz' }) });
S.emit('ask-open', { data: JSON.stringify({ id: A, title: 't', url: 'https://evil.test/x' }) });
check('깨진 JSON·형식 위반 id·외부 url 은 무시', S.api.state().current === null && S.api.state().queue.length === 0);

// ── 8. 가시성 보고·숨은 탭 ─────────────────────────────────────────────
S = boot(true);
S.es.onopen && S.es.onopen();
const lastVis = () => { const f = S.fetches.filter(x => x.url === '/ask-dash-visible'); return f.length ? JSON.parse(f[f.length - 1].opts.body) : null; };
check('SSE 연결(onopen) 때 현재 가시성 동기 POST', lastVis() && lastVis().cid === S.api.cid && lastVis().visible === true);
S.document.visibilityState = 'hidden'; S.docFire('visibilitychange');
check('탭 숨김 → POST /ask-dash-visible visible=false (keepalive)', lastVis().visible === false
  && S.fetches[S.fetches.length - 1].opts.method === 'POST' && S.fetches[S.fetches.length - 1].opts.keepalive === true);
S.document.visibilityState = 'visible'; S.winFire('pagehide', {});
check('pagehide(탭 닫기·이동): 보이는 상태여도 visible=false 를 먼저 보고', lastVis().visible === false);
S.winFire('pageshow', {persisted: true});
check('pageshow(bfcache 복귀): 현재 가시성 재보고', lastVis().visible === true);
S.document.visibilityState = 'hidden';
S.emit('ask-open', openEv(A, '숨은 질문'));
check('숨은 탭: 모달 안 띄움(큐 보관)', S.api.state().current === null && S.api.state().queue.join() === A && S.iframes().length === 0);
const iv = S.timers.filter(x => x.iv);
check('숨은 탭: 제목 깜빡임 타이머 시작', iv.length === 1);
iv[0].f();
check('깜빡임 1틱: __hubTitleLock 이 질문 표시로 바뀜(제목 포함)', S.ctx.__hubTitleLock !== 'fPm Hub' && S.ctx.__hubTitleLock.indexOf('숨은 질문') >= 0);
S.document.visibilityState = 'visible'; S.docFire('visibilitychange');
st = S.api.state();
check('탭 복귀: 보류 질문 모달로 + 제목 복원 + 타이머 정지', st.current === A && st.open === true
  && S.ctx.__hubTitleLock === 'fPm Hub' && S.timers.filter(x => x.iv).length === 0 && lastVis().visible === true);
S.emit('ask-closed', closeEv(A));

// ── 9. 숨은 탭에서 질문이 다른 창에서 응답되면 큐·깜빡임 정리 ──────────
S = boot(false);
check('숨은 채 부팅: visible=0 로 연결', S.es.url.endsWith('&visible=0'));
S.emit('ask-open', openEv(A));
S.emit('ask-closed', closeEv(A));
check('숨은 탭에서 ask-closed: 큐 비고 깜빡임 정지', S.api.state().queue.length === 0 && S.timers.filter(x => x.iv).length === 0 && S.ctx.__hubTitleLock === 'fPm Hub');

console.log(fail ? `\nFAIL=${fail}` : '\nALL PASS');
process.exit(fail ? 1 : 0);
