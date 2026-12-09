#!/usr/bin/env node
// Issue663_11_4 렌더 테스트 — assets/fbot-map/fbot-map.js 의 순수 렌더 함수를 «실제 v2 계약 출력» 으로 검증한다.
//   Python 러너(test_fbot_map_ui2_issue663_11_4.py)가 fbot_map_v2.build* 결과를 fixture JSON 으로 넘긴다.
//   브라우저 없이 vm 으로 로드 — DOM 이 없으면 FbotMapUI 만 노출하고 부트하지 않는 구조여야 한다.
//   실행: node test_fbot_map_ui2_issue663_11_4.js <fbot-map.js> <fixtures.json>
//   종료: 0=전건 통과 · 1=실패. 마지막 줄 «결과: PASS n · FAIL m» 을 Python 러너가 합산한다.
'use strict';
const fs = require('fs');
const vm = require('vm');
const [jsPath, fxPath] = process.argv.slice(2);
const FX = JSON.parse(fs.readFileSync(fxPath, 'utf8'));
let PASS = 0, FAIL = 0;
function check(name, cond, detail) {
  if (cond) { PASS++; console.log('  ✓ ' + name); }
  else { FAIL++; console.log('  ✗ ' + name + (detail ? ' ' + String(detail).slice(0, 300) : '')); }
}
const clone = o => JSON.parse(JSON.stringify(o));
const count = (s, re) => (s.match(re) || []).length;
const idx = (s, k) => s.indexOf(k);

const ctx = { console, URLSearchParams, Date, Math, JSON, Promise, Map, Set, RegExp, Array, Object, String, Number, Boolean, Error,
  encodeURIComponent, decodeURIComponent, setTimeout: () => 0, clearTimeout() {} };
ctx.window = ctx; ctx.globalThis = ctx;
vm.createContext(ctx);
try { vm.runInContext(fs.readFileSync(jsPath, 'utf8'), ctx, { filename: 'fbot-map.js' }); }
catch (e) { console.log('  ✗ fbot-map.js 로드 예외: ' + e.message); console.log('\n결과: PASS 0 · FAIL 1'); process.exit(1); }
const U = ctx.FbotMapUI;
check('FbotMapUI 노출(DOM 없이 로드해도 부트하지 않음)', !!U && typeof U.nowHtml === 'function');
if (!U) { console.log('\n결과: PASS ' + PASS + ' · FAIL ' + FAIL); process.exit(1); }

const { v2, bot, flow, flow_list, ledger, org, now } = FX;
const labels = v2.labels;

console.log('[공용 함수]');
check('esc: 5문자 이스케이프', U.esc('<a href="x" t=\'y\'>&') === '&lt;a href=&quot;x&quot; t=&#39;y&#39;&gt;&amp;', U.esc('<a>'));
check('fmtDue: 24시간 이상 → D+N', U.fmtDue(16 * 86400 + 5) === 'D+16', U.fmtDue(16 * 86400));
check('fmtDue: 24시간 미만 → N시간 지남', U.fmtDue(5 * 3600) === '5시간 지남', U.fmtDue(5 * 3600));
check('fmtDue: 기한 내(음수) → 빈 표시가 아닌 «기한 내»', /기한 내/.test(U.fmtDue(-100)));
check('fmtAgo: 6초 전 · 3분 전 · 25시간 전', U.fmtAgo(now - 6, now) === '6초 전' && U.fmtAgo(now - 180, now) === '3분 전' && U.fmtAgo(now - 25 * 3600, now) === '25시간 전',
  [U.fmtAgo(now - 6, now), U.fmtAgo(now - 180, now), U.fmtAgo(now - 25 * 3600, now)]);
let r = U.routeOf('?ui=2&view=flow&job=fbotdisp-1-aa&prj=9t', '#bot=fbot-lead-7');
check('routeOf: view·job·prj·bot', r.view === 'flow' && r.job === 'fbotdisp-1-aa' && r.prj === '9t' && r.bot === 'fbot-lead-7', JSON.stringify(r));
check('routeOf: 기본 view=now', U.routeOf('?ui=2', '').view === 'now');
check('routeOf: 구 tab 별칭(board→now · map→flow · org→org · roster→ledger)',
  U.routeOf('?tab=board', '').view === 'now' && U.routeOf('?tab=map', '').view === 'flow' && U.routeOf('?tab=org', '').view === 'org' && U.routeOf('?tab=roster', '').view === 'ledger');
check('routeOf: 알 수 없는 view → now', U.routeOf('?view=zzz', '').view === 'now');
check('routeOf: job 은 원장 id 형식만', U.routeOf('?job=<script>', '').job === '');

console.log('[레일]');
const rail = U.railHtml('flow', v2.counts);
check('레일: 4뷰 링크(지금·흐름·조직·원장)', count(rail, /data-view="/g) === 4 && ['지금', '흐름', '조직', '원장'].every(k => rail.includes(k)), rail);
check('레일: 현재 뷰만 aria-current', count(rail, /aria-current="page"/g) === 1 && /data-view="flow"[^>]*aria-current="page"|aria-current="page"[^>]*data-view="flow"/.test(rail));
check('레일: 지금 배지=내 차례, 흐름 배지=열린 배분', rail.includes('>' + v2.counts.my_turn + '<') && rail.includes('>' + v2.counts.open_dispatch + '<'));

console.log('[지금 뷰]');
const now1 = U.nowHtml(v2);
check('nowHtml → {main, side}', typeof now1.main === 'string' && typeof now1.side === 'string');
const m = now1.main;
check('구획 순서: 내 차례 → 막힘 → 작업 중', idx(m, 'id="h-my"') >= 0 && idx(m, 'id="h-my"') < idx(m, 'id="h-stuck"') && idx(m, 'id="h-stuck"') < idx(m, 'id="h-work"'));
check('요약 칸은 3개(R2)', count(m, /class="kpi[ "]/g) === 3, count(m, /class="kpi[ "]/g));
check('KPI 가 구획보다 위(결정이 접힘선 아래로 가지 않음)', idx(m, 'class="kpi') < idx(m, 'id="h-my"'));
check('사실 한 줄(퇴근·자리·공석) 존재', /class="facts"/.test(m) && m.includes('퇴근'));
check('R1: 구획마다 질문 부제(.ask)', count(m, /class="ask"/g) >= 3 && count(now1.side, /class="ask"/g) >= 1);
check('내 차례 행: H 칩·기한·답하기 버튼', /class="chip accent h"/.test(m) && /class="due/.test(m) && m.includes('답하기'));
check('상태 3중 표기: 칩 클래스 + 모양 글리프 + 글자(labels.state)', /class="chip working"[^>]*><span class="sh" aria-hidden="true">●<\/span>작업중/.test(m), m.match(/class="chip working.{0,120}/));
check('작업 중 카드는 봇 서랍 링크(#bot=)', m.includes('#bot=fbot-dev-7') || m.includes('data-bot="fbot-dev-7"'));
check('목록 응답 밖 필드 노출 0(session_id·tmux)', !/SESSION-SECRET|pm:7\.1|tmux/.test(m + now1.side));
check('R8: 말줄임 후보 요소(.t·.task)는 전부 title 속성', count(m + now1.side, /class="(?:t|task)"(?! title=)/g) === 0, (m.match(/class="(?:t|task)"(?! title=).{0,60}/) || [])[0]);

// 접힘·묶음·빈 상태 — 합성 변형
const big = clone(v2);
const d0 = big.my_turn.decisions[0];
big.my_turn.decisions = Array.from({ length: 10 }, (_, i) => Object.assign({}, d0, { id: 'd' + i, title: '결정 ' + i }));
big.my_turn.questions = [];                      // 합계 = 결정 10건만
const bm = U.nowHtml(big).main;
check('R3: 내 차례 기본 4건 + «나머지 6건» 접힘 줄(개수·펼치는 길)', count(bm, /data-decision="/g) === 4 && /나머지 <b>6건<\/b>/.test(bm) && /class="fold"/.test(bm), count(bm, /data-decision="/g));
const grp = clone(v2);
const s0 = grp.stuck.find(x => x.kind === 'worker_died');
grp.stuck = [0, 1, 2].map(i => Object.assign({}, s0, { job: 'fbotdisp-9' + i + '-aa', issue: 'Req7' + i }));
const gm = U.nowHtml(grp).main;
check('R7: 같은 원인·같은 받는 쪽은 한 줄 ×3', count(gm, /data-stuck="/g) === 1 && gm.includes('×3') && gm.includes('Req70') && gm.includes('Req72'), gm.match(/data-stuck.{0,200}/));
const emp = clone(v2);
emp.my_turn = { decisions: [], questions: [], escalations: [] }; emp.counts.my_turn = 0;
const em = U.nowHtml(emp).main;
check('빈 상태: 구획을 숨기지 않고 «처리할 것 없음»', em.includes('id="h-my"') && em.includes('처리할 것 없음'));
const fd = U.nowHtml(v2).side;
check('최근 활동: 보이는 것만 최대 12줄 + 숨긴 시스템 이벤트 개수', count(fd, /class="feed-row"/g) <= 12 && /시스템 이벤트[^<]*\d+건[^<]*숨김/.test(fd), count(fd, /class="feed-row"/g));
const dg = clone(v2); dg.degraded = ['stuck']; dg.stale = true;
const dm = U.nowHtml(dg).main;
check('degraded 구획만 오류 카드 — 나머지는 정상', /id="h-stuck"/.test(dm) && /class="degraded"/.test(dm) && dm.includes('id="h-work"') && count(dm, /class="degraded"/g) === 1);
const bn = U.bannerHtml(dg);
check('stale → 상단 띠 «전 데이터»(화면은 지우지 않음)', /전 데이터/.test(bn), bn);
check('정상 응답이면 띠 없음', U.bannerHtml(v2) === '');
const xs = clone(v2); xs.stuck[0].issue = '<script>alert(1)</script>'; xs.my_turn.decisions[0].title = '"><img src=x onerror=alert(1)>';
const xm = U.nowHtml(xs);
check('XSS: 서버 문자열은 전부 이스케이프', !/<script>alert|<img src=x/.test(xm.main + xm.side), (xm.main.match(/.{0,30}<img src=x.{0,30}/) || [])[0]);

console.log('[봇 서랍]');
const dr = U.drawerHtml(bot, labels, 'overview');
check('서랍: role=dialog · 닫기 · 탭 4개', /role="dialog"/.test(dr) && /aria-label="닫기"/.test(dr) && ['개요', '일감', '타임라인', '몸체'].every(k => dr.includes(k)));
check('서랍 개요: 이름·보고 라인(chain)·지금 하는 일', dr.includes(bot.title) && bot.chain.every(c => dr.includes(c.title)) && dr.includes('지금 하는 일'));
check('서랍 개요: 몸체 정보(session·tmux) 비노출 — 몸체 탭 전용', !/SESSION-SECRET|pm:7\.1/.test(dr));
const drb = U.drawerHtml(bot, labels, 'body');
check('서랍 몸체 탭: tmux_target·session 표시', /SESSION-SECRET/.test(drb) && /pm:7\.1/.test(drb));
check('서랍 일감 탭: 맡긴 배분 → 흐름 링크', bot.directing.length > 0 && bot.directing.every(d => U.drawerHtml(bot, labels, 'work').includes('data-job="' + d.job + '"')));
check('서랍 타임라인 탭: 이벤트 행', count(U.drawerHtml(bot, labels, 'timeline'), /class="line"/g) >= 1);
check('서랍: 알 수 없는 탭 → 개요', U.drawerHtml(bot, labels, 'zzz').includes('지금 하는 일'));
check('서랍: 오류 응답이면 오류 카드(조용히 비우지 않음)', /class="degraded"/.test(U.drawerHtml({ error: { code: 'x', message: '없는 봇' } }, labels, 'overview')));

console.log('[흐름 뷰]');
const fl = U.flowHtml(flow_list, flow, labels, flow.selected);
check('흐름: 열린 흐름 목록 행 수 = 응답 행 수', count(fl, /data-flow="/g) === flow_list.rows.length, [count(fl, /data-flow="/g), flow_list.rows.length]);
check('흐름: 선택 행 강조(.sel)', /class="sel"|class="[^"]*\bsel\b/.test(fl));
check('흐름: 체인 노드 = nodes 수(자른 경우 truncated 안내)', count(fl, /data-node="/g) === flow.nodes.length, count(fl, /data-node="/g));
check('흐름: 진행 단계 막대 5칸', /aria-label="진행 단계"/.test(fl) && /<div class="phase"[^>]*>(?:<span[^>]*><\/span>){5}<\/div>/.test(fl));
check('흐름: 노드 서랍 링크(받는 봇)', fl.includes('#bot=fbot-dev-7') || fl.includes('data-bot="fbot-dev-7"'));
const tr = clone(flow); tr.truncated = true; tr.total_nodes = 300;
check('흐름: truncated 면 «300개 중» 안내', /300/.test(U.flowHtml(flow_list, tr, labels, tr.selected)));
check('흐름: 선택 배분 없으면 안내 문구', /배분을 고르면/.test(U.flowHtml(flow_list, null, labels, '')));

console.log('[조직 뷰]');
const og = U.orgHtml(v2.teams, org, labels, '7', 'formed');
const formed = v2.teams.filter(t => t.formed).length;
check('조직: 기본은 편성 팀만 카드로(해산 숨김 — 개수는 남김)', count(og, /data-team="/g) === formed && /해산 \d+|전체 \d+/.test(og), [count(og, /data-team="/g), formed]);
check('조직: 전체 필터면 해산 팀 포함', count(U.orgHtml(v2.teams, org, labels, '7', 'all'), /data-team="/g) === v2.teams.length);
check('조직: 팀 이름은 teams[].title(본사 오표기 아님)', og.includes('cg') && !/prj55[^<]*본사/.test(og));
check('조직: 선택 팀 부서·자리 + 공석 표시', og.includes(org.depts[0].label) && /공석/.test(og));
check('조직: 자리의 봇은 서랍 링크', /#bot=fbot-lead-7|data-bot="fbot-lead-7"/.test(og));
check('조직: 팀 선택 없으면 안내', /팀을 고르면/.test(U.orgHtml(v2.teams, null, labels, '', 'formed')));

console.log('[원장 뷰]');
const lg = U.ledgerHtml(ledger, { kind: 'dispatch', since: 'all' }, labels);
check('원장: 표 행 수 = rows', count(lg, /<tr data-job="/g) === ledger.rows.length);
check('원장: «N건 중 최근 M건» 문구', new RegExp(ledger.total + '건 중[^<]*' + ledger.rows.length + '건').test(lg), lg.match(/건 중.{0,40}/));
check('원장: next_before 있으면 «더 보기»(커서 data-before)', ledger.next_before ? new RegExp('data-before="' + ledger.next_before + '"').test(lg) : true);
const l2 = clone(ledger); l2.next_before = null;
check('원장: 끝이면 더 보기 없음', !/data-before=/.test(U.ledgerHtml(l2, {}, labels)));
check('원장: 필터 줄(종류·상태·기간) 3그룹', count(lg, /class="seg"/g) === 3);
check('원장: 행의 봇 이름은 서랍 링크', /data-bot="fbot-/.test(lg) || /#bot=fbot-/.test(lg));
check('원장: 빈 결과 안내', /조건에 맞는 항목이 없음/.test(U.ledgerHtml({ rows: [], total: 0, next_before: null }, {}, labels)));

console.log('[API — ETag/304·오류]');
(async () => {
  const calls = [];
  const fake = async (url, opt) => {
    calls.push({ url, inm: opt && opt.headers && opt.headers['If-None-Match'] });
    const n = calls.length;
    if (n === 1) return { status: 200, ok: true, headers: { get: k => (k.toLowerCase() === 'etag' ? 'W/"abc"' : null) }, json: async () => ({ schema: 'fbot-map/2', x: 1 }) };
    if (n === 2) return { status: 304, ok: false, headers: { get: () => null }, json: async () => { throw new Error('빈 본문'); } };
    if (n === 3) return { status: 503, ok: false, headers: { get: () => null }, json: async () => ({ error: { code: 'fbot-map-failed', message: '조회 실패' } }) };
    throw new Error('network down');
  };
  const api = U.makeApi(fake);
  const a1 = await api.get('/fbot-map.json?v=2');
  const a2 = await api.get('/fbot-map.json?v=2');
  check('API: 첫 응답 본문 + ETag 보관', a1.body && a1.body.x === 1 && a1.notModified === false);
  check('API: 재요청은 If-None-Match 를 보낸다', calls[1].inm === 'W/"abc"', calls[1]);
  check('API: 304 → 캐시 본문 + notModified', a2.notModified === true && a2.body && a2.body.x === 1);
  const a3 = await api.get('/fbot-map/ledger.json');
  check('API: 5xx 는 error 봉투를 그대로 돌려줌(조용히 비우지 않음)', a3.error && a3.error.code === 'fbot-map-failed', JSON.stringify(a3));
  const a4 = await api.get('/fbot-map/org.json');
  check('API: 네트워크 예외도 error 로', a4.error && /network down/.test(a4.error.message), JSON.stringify(a4));

  console.log('[부트 — 가짜 DOM · 가짜 fetch]');
  const els = {};
  const el = id => els[id] || (els[id] = { id, innerHTML: '', textContent: '', dataset: {}, hidden: false, className: '',
    classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, removeAttribute() {}, addEventListener() {}, focus() {}, querySelector: () => null });
  const meta = { 'fbot-sse-cwd': 'c', 'fbot-sse-token': 't' };
  const doc = { getElementById: el, documentElement: { dataset: {}, lang: 'ko' }, title: '', addEventListener() {},
    querySelector: sel => { const mm = /meta\[name="([^"]+)"\]/.exec(sel); return mm ? { content: meta[mm[1]] } : null; } };
  const served = [];
  const fetchFx = async url => {
    served.push(url);
    const body = /^\/fbot-map\.json/.test(url) ? v2 : /\/fbot-map\/bot\//.test(url) ? bot : /\/flow\//.test(url) ? flow
      : /\/ledger\.json/.test(url) ? (/status=/.test(url) ? flow_list : ledger) : /\/org\.json/.test(url) ? org : { error: { code: 'x', message: url } };
    return { status: 200, ok: true, headers: { get: () => null }, json: async () => body };
  };
  const mk = (search, hash) => ({ document: doc, fetch: fetchFx, EventSource: function () { this.addEventListener = () => {}; this.close = () => {}; },
    location: { search, hash, pathname: '/fbot-map' }, history: { replaceState() {}, pushState() {} }, setTimeout: () => 0, clearTimeout() {}, addEventListener() {},
    now: () => now * 1000 });
  await U.boot(mk('?ui=2', ''));
  check('boot(지금): 뷰에 3구획이 그려짐 + v2 목록만 호출', els.view.innerHTML.includes('id="h-my"') && served.every(u => /^\/fbot-map(\.json\?v=2|\/)/.test(u)), served);
  check('boot: 레일 렌더', els.rail.innerHTML.includes('data-view="now"'));
  await U.boot(mk('?ui=2', '#bot=fbot-lead-7'));
  check('boot(#bot=): 서랍이 열림 + /fbot-map/bot/ 호출', /role="dialog"/.test(els.drawer.innerHTML) && served.some(u => u.includes('/fbot-map/bot/fbot-lead-7.json')));
  await U.boot(mk('?ui=2&view=flow&job=fbotdisp-1-aa', ''));
  check('boot(flow): 목록(원장)+체인 호출 · 렌더', els.view.innerHTML.includes('data-flow=') && served.some(u => u.includes('/flow/fbotdisp-1-aa.json')));
  await U.boot(mk('?ui=2&view=org&prj=7', ''));
  check('boot(org): org.json 호출 · 팀 카드', els.view.innerHTML.includes('data-team=') && served.some(u => u.includes('/org.json?prj=7')));
  await U.boot(mk('?ui=2&view=ledger', ''));
  check('boot(ledger): 표 렌더', els.view.innerHTML.includes('<tr data-job='));
  console.log('\n결과: PASS ' + PASS + ' · FAIL ' + FAIL);
  process.exit(FAIL ? 1 : 0);
})().catch(e => { console.log('  ✗ 비동기 예외: ' + (e && e.stack || e)); console.log('\n결과: PASS ' + PASS + ' · FAIL ' + (FAIL + 1)); process.exit(1); });
