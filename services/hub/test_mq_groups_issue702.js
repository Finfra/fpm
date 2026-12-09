#!/usr/bin/env node
// Issue702 회귀 테스트 — /mq 큐 탭 기본 뷰 = «할 일 묶음»(사람의 행동별) · 행 1줄 · 주 버튼 1개 + ⋯ · 사람말 상태 칩.
//
//   Issue521·565 와 같은 방식 — 페이지 인라인 스크립트를 **그대로 실행**하고 고정값을 먹인다.
//   페이지 출처: 인자 없으면 hub_page_mq.py 의 `_MQ_PAGE_HTML` 원문(hub 기동 불요) · URL 을 주면 그 서버가 내려준 것.
//
//   판정 ① 묶음 분류(mqGroup): 예약·대기는 서버가 실어 준 prj3 분류 `_class` 를 따르고(hub 자체 판정 금지),
//          만료 표지는 prj3 tick 이 적은 `expire_class` 를 따른다(prj3#Issue1256) — 결정·알림·리마인드·진행 중·예약/대기·오래됨·종결
//   판정 ② 접힘 기본값: 결정·알림·리마인드는 펼침, 진행 중·예약/대기·오래됨·종결은 접힘
//   판정 ③ 주 버튼 매핑(mainAct): 결정 → ▶ 진행 · 알림 → 👁 확인 · 리마인드 → ✓ 완료 · 진행 중 → ✓ 완료 · 대기 → ▶ 재개
//   판정 ④ 행 1줄: 제목 = 구조 필드 title > 본문 첫 줄 « — » 앞 > 첫 줄 · 본문이 비면 «⚠️ 제목 없음» · 주 버튼 1개 + ⋯ 1개
//   판정 ⑤ 알림 접기: 같은 source + dedup_key(없으면 첫 줄) alert 는 한 행 ×N
//   판정 ⑥ 상태 칩 사람말: «기한 지남 N일» · «MM-DD 예정» · «알림»
//   판정 ⑦ «질의 N» 제거: 표 보기 머리·행 어디에도 질의 열이 없다
//
//   실행: node plugins/fpm-core/services/hub/test_mq_groups_issue702.js [url]
//   종료: 0=전건 통과 · 1=판정 실패 · 2=페이지·스크립트 취득 실패
'use strict';
const vm = require('vm');
const fs = require('fs');
const path = require('path');
const URL_ = process.argv[2] || '';

// 서버 시각(`/mq-data` 의 ts) — 2026-11-01 12:00 로컬
const NOW = Math.floor(new Date('2026-11-01T12:00:00').getTime() / 1000);
const it = (o) => Object.assign({ type:'scheduled', status:'due', source:'claude@x', _bucket:'queue', _class:'action',
                                  created_ts:'2026-10-30T09:00:00', due_ts:'2026-10-29T09:00:00', message:'본문' }, o);
const F = {
  confirm:   it({ id:'20261030-090000-001', message:'[컨펌] [H:배포] 0.8.4 출고 여부 — 후보 검증 통과' }),
  oldDec:    it({ id:'20261001-090000-001', message:'[컨펌] 오래된 결정 — x', expire_class:'old_decision' }),
  human:     it({ id:'20261030-090000-002', status:'in_progress', needs_human:['키 발급'], message:'키 필요 — 사람 몫' }),
  confWip:   it({ id:'20261030-090000-003', status:'in_progress', message:'[컨펌] 승인 전 — x' }),
  wip:       it({ id:'20261030-090000-004', status:'in_progress', message:'빌드 중 — x', _wip_age_sec:7200 }),
  alertA1:   it({ id:'20261031-090000-001', type:'alert', status:'done_unacked', due_ts:'', source:'claude@prj3', dedup_key:'bundle-drift-prj3', message:'[번들 drift] a — 1' }),
  alertA2:   it({ id:'20261031-100000-001', type:'alert', status:'done_unacked', due_ts:'', source:'claude@prj3', dedup_key:'bundle-drift-prj3', message:'[번들 drift] b — 2' }),
  alertA3:   it({ id:'20261031-110000-001', type:'alert', status:'done_unacked', due_ts:'', source:'claude@prj3', dedup_key:'bundle-drift-prj3', message:'[번들 drift] c — 3' }),
  alertB:    it({ id:'20261031-120000-001', type:'alert', status:'done_unacked', due_ts:'', source:'fbot-cost-guard', message:'[가드] 발동 — 일일' }),
  remind:    it({ id:'20261029-090000-001', message:'주간 점검 — 디스크', title:'디스크 점검' }),
  reserved:  it({ id:'20261101-090000-001', status:'pending', _class:'reserved', due_ts:'2026-11-05T09:00:00', message:'예약 — 나중' }),
  // 기한이 지난 pending 이라도 서버 분류가 reserved 면 예약이다 — hub 가 다시 판정하지 않는다
  trustCls:  it({ id:'20261101-090000-002', status:'pending', _class:'reserved', due_ts:'2026-10-01T09:00:00', message:'서버 분류 — 존중' }),
  waiting:   it({ id:'20261101-090000-003', status:'waiting', _class:'wait', wait_for:'키 발급', recheck_ts:'2026-11-04T09:00:00', message:'대기 — x' }),
  stale:     it({ id:'20261001-090000-002', expire_class:'stale', message:'낡은 리마인드 — x' }),
  done:      it({ id:'20261020-090000-001', status:'confirmed', _bucket:'done', _class:undefined, message:'끝 — x' }),
  noMsg:     it({ id:'20261029-090000-002', message:'' }),
  oneLine:   it({ id:'20261029-090000-003', message:'제목으로 뗄 거리 없는 한 줄' }),
};

function fetchPage(url){
  const http = url.startsWith('https') ? require('https') : require('http');
  return new Promise((ok, no) => {
    http.get(url, r => { let b=''; r.on('data', c=>b+=c); r.on('end', ()=>ok(b)); }).on('error', no);
  });
}
function pageFromSource(){
  const src = ['server.py'].concat(fs.readdirSync(__dirname).filter(f => /^hub_page_.*\.py$/.test(f)).sort())
    .map(f => fs.readFileSync(path.join(__dirname, f), 'utf8')).join('');
  const m = src.match(/_MQ_PAGE_HTML = r"""([\s\S]*?)"""/);
  return m ? m[1] : '';
}
function inlineScript(html){
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  if(!m) return null;
  return m[1].replace(/^\s*load\(\);\s*setInterval\(load,\s*60000\);\s*$/m, '');
}
function sandbox(){
  const els = {};
  const rect = () => ({ left:0, right:100, top:0, bottom:20, width:100, height:20 });
  const el = () => ({ textContent:'', innerHTML:'', value:'', checked:false, hidden:false,
    style:{}, dataset:{}, classList:{add(){},remove(){},toggle(){}}, getBoundingClientRect:rect,
    addEventListener(){}, querySelectorAll:()=>[], querySelector:()=>null, closest:()=>null,
    appendChild(){}, setAttribute(){}, options:[{outerHTML:'<option value="">전체</option>'}] });
  els['f-bucket'] = Object.assign(el(), { value:'queue' });
  const document = { getElementById:id=>els[id]||(els[id]=el()), querySelectorAll:()=>[],
    querySelector:()=>el(), createElement:()=>el(), body:el(), addEventListener(){} };
  const ctx = { document, window:{}, console, URL, URLSearchParams, Date, Math, JSON,
    location:{href:'http://x/mq', search:''}, history:{pushState(){},replaceState(){}},
    addEventListener(){}, setInterval:()=>0, setTimeout:()=>0, clearTimeout(){},
    fetch:()=>Promise.reject(new Error('네트워크 미사용')), EventSource:function(){},
    localStorage:{getItem:()=>null, setItem(){}}, navigator:{},
    prompt:()=>null, confirm:()=>false, alert(){}, innerWidth:1200, innerHeight:800 };
  ctx.globalThis = ctx;
  return ctx;
}

(async () => {
  let html;
  if(URL_){
    try { html = await fetchPage(URL_); }
    catch(e){ console.error(`⛔ 페이지 취득 실패 (${URL_}): ${e.message}`); process.exit(2); }
  } else html = pageFromSource();
  const js = inlineScript(html || '');
  if(!js){ console.error('⛔ 인라인 스크립트 추출 실패 — 페이지 구조가 바뀌었다'); process.exit(2); }

  let fail = 0, n = 0;
  const check = (ok, label) => { n++; if(!ok) fail++; console.log(`${ok?'✅':'❌'} ${label}`); };

  const ctx = sandbox();
  const probe = `
    globalThis.__T = {
      has: typeof mqGroup === "function" && typeof mainAct === "function" && typeof renderGroups === "function",
    };
    if(__T.has){
      __T.group = mqGroup; __T.main = mainAct; __T.groups = GROUPS;
      __T.more = moreActs; __T.title = titleOf; __T.hasMore = typeof mqMoreOpen === "function";
      DATA = ${JSON.stringify(Object.values(F))}; SNOW = ${NOW} * 1000; ACKED = {};
      renderGroups(); __T.gout = document.getElementById("groups").innerHTML;
      render(); __T.tout = document.getElementById("rows").innerHTML;
    }
  `;
  try { vm.runInNewContext(js + probe, ctx, { filename:'mq-inline.js' }); }
  catch(e){ console.error(`⛔ 스크립트 실행 실패: ${e.message}`); process.exit(2); }
  const T = ctx.__T;
  check(T.has, 'mqGroup · mainAct · renderGroups 가 정의되어 있다');
  if(!T.has){ console.log(`\n실패 ${fail}/${n}`); process.exit(1); }

  // ① 묶음 분류
  const want = { confirm:'decide', oldDec:'decide', human:'decide', confWip:'decide', wip:'wip',
                 alertA1:'alert', alertB:'alert', remind:'remind', reserved:'later', trustCls:'later',
                 waiting:'later', stale:'stale', done:'done', noMsg:'remind' };
  for(const [k, g] of Object.entries(want))
    check(T.group(F[k]) === g, `분류 ${k} → ${g} (실제 ${T.group(F[k])})`);

  // ② 접힘 기본값 — 순서도 사람의 우선순위대로
  const order = T.groups.map(g => g.k);
  check(JSON.stringify(order) === JSON.stringify(['decide','alert','remind','wip','later','stale','done']),
        `묶음 순서 결정·알림·리마인드·진행 중·예약/대기·오래됨·종결 (실제 ${JSON.stringify(order)})`);
  const openOf = Object.fromEntries(T.groups.map(g => [g.k, !!g.open]));
  check(openOf.decide && openOf.alert && openOf.remind, '결정·알림·리마인드는 펼침');
  check(!openOf.wip && !openOf.later && !openOf.stale && !openOf.done, '진행 중·예약/대기·오래됨·종결은 접힘');

  // ③ 주 버튼 매핑
  const mainOf = k => { const m = T.main(F[k]); return m ? (m.act || m.op) : null; };
  const wantMain = { confirm:'start', alertB:'ack', remind:'confirm', wip:'confirm', waiting:'resume', confWip:'start', human:'confirm' };
  for(const [k, a] of Object.entries(wantMain))
    check(mainOf(k) === a, `주 버튼 ${k} → ${a} (실제 ${mainOf(k)})`);
  check(T.main(F.done) == null, '종결 항목엔 주 버튼 없음');

  // ④ 행 1줄 — 렌더 결과
  const G = String(T.gout || '');
  const rowOf = id => ((G.match(new RegExp(`<div class="grow[^"]*" data-id="${id}"[\\s\\S]*?<!--/grow-->`)) || [])[0] || '');
  const rConfirm = rowOf(F.confirm.id), rRemind = rowOf(F.remind.id);
  check(!!rConfirm, '결정 행이 .grow(data-id) 로 렌더된다');
  check(/<span class="gtitle"[^>]*>[^<]*0\.8\.4 출고 여부/.test(rConfirm) && !/<span class="gtitle"[^>]*>[^<]*후보 검증 통과/.test(rConfirm),
        '제목 = 본문 첫 줄 « — » 앞(뒤 설명은 펼침으로)');
  check(/<span class="gtitle"[^>]*>디스크 점검/.test(rRemind), '구조 필드 title 이 있으면 그것이 제목');
  check(/<span class="gtitle notitle"[^>]*>⚠️ 제목 없음/.test(rowOf(F.noMsg.id)), '본문이 비면 «⚠️ 제목 없음»');
  check(/<span class="gtitle"[^>]*>제목으로 뗄 거리 없는 한 줄/.test(rowOf(F.oneLine.id)), '뗄 거리 없는 한 줄은 그 줄이 제목');
  const btnCount = (r, cls) => (r.match(new RegExp(`<button[^>]*class="[^"]*\\b${cls}\\b`, 'g')) || []).length;
  check(btnCount(rConfirm, 'gmain') === 1 && btnCount(rConfirm, 'gmore') === 1, '행마다 주 버튼 1개 + ⋯ 1개');
  check(/class="[^"]*gmain[^"]*"[^>]*>▶ 진행</.test(rConfirm), '결정 행 주 버튼 라벨 = ▶ 진행');
  check(!/질의/.test(G), '묶음 보기에 «질의» 없음');
  // 접힌 묶음은 머리만 — 본문 행은 그리지 않는다(접힘 = 화면 길이를 줄이는 것)
  check(G.includes('data-g="wip"') && !rowOf(F.wip.id), '진행 중 묶음은 머리만(접힘)');
  check(/data-g="later"[\s\S]*?<b class="gn">3<\/b>/.test(G), '예약·대기 머리에 건수 3');

  // ⑤ 알림 접기
  const alertRows = (G.match(/<div class="grow[^"]*" data-id="[^"]+" data-g="alert"/g) || []).length;
  check(alertRows === 2, `알림 4건 → 2행(같은 source+dedup_key 3건이 한 행) (실제 ${alertRows})`);
  const rA = rowOf(F.alertA3.id);
  check(/×3/.test(rA), '접힌 알림 행에 ×3 — 대표는 최신 항목');
  check(/gmain[^>]*>👁 모두 확인/.test(rA), '접힌 알림의 주 버튼 = 👁 모두 확인');

  // ⑥ 상태 칩
  check(/class="gst[^"]*"[^>]*>기한 지남 3일</.test(rRemind), `리마인드 칩 «기한 지남 3일» (실제 ${(rRemind.match(/class="gst[^>]*>[^<]*/)||[''])[0]})`);
  check(/class="gst[^"]*"[^>]*>알림</.test(rowOf(F.alertB.id)), '알림 칩 «알림»');

  // ⑧ ⋯ 메뉴 — 주 버튼과 겹치지 않는 나머지 처리
  check(T.hasMore, 'mqMoreOpen(⋯ 메뉴)이 정의되어 있다');
  const mo = k => T.more(F[k]).map(o => o.act || o.op);
  check(!mo('confirm').includes('start') && ['confirm','snooze','dismiss'].every(a => mo('confirm').includes(a)),
        `결정 행 ⋯ = 완료·연기·취소(진행은 주 버튼) — 실제 ${JSON.stringify(mo('confirm'))}`);
  check(!mo('remind').includes('confirm') && mo('remind').includes('start'), `리마인드 행 ⋯ 에 진행 · 완료는 주 버튼 — 실제 ${JSON.stringify(mo('remind'))}`);
  check(mo('wip').includes('wait'), '진행 중 행 ⋯ 에 ⏸ 대기로');
  check(mo('alertB').length === 0, '알림 행 ⋯ 엔 처리 없음(확인 하나 — Issue562)');
  // 제목 태그 정리 — [컨펌]·[사람] 은 묶음 이름이 말하므로 빼고, 같은 태그 반복은 한 번
  const tt = T.title({ message:'[H:법무] [컨펌] [H:법무] prj83 계약 — 상세' }).t;
  check(tt === '[H:법무] prj83 계약', `제목 태그 정리 (실제 ${JSON.stringify(tt)})`);

  // ⑦ 질의 제거 — 표 보기
  check(!/질의/.test(String(T.tout || '')), '표 보기 행에 «질의 N» 없음');
  check(!/data-k="ask_count"/.test(html), '표 머리에 질의 정렬 키 없음');

  console.log(fail ? `\n실패 ${fail}/${n}` : `\n전건 통과 ${n}/${n}`);
  process.exit(fail ? 1 : 0);
})();
