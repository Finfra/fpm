#!/usr/bin/env node
// Issue703 회귀 테스트 — /mq 묶음 뷰의 일괄 처리(체크박스·묶음 «전체 선택»·일괄 확인/연기/취소)와 «오래됨» 필터 칩.
//
//   Issue702 와 같은 방식 — 페이지 인라인 스크립트를 **그대로 실행**하고 고정값을 먹인다(fetch 는 가짜).
//   페이지 출처: 인자 없으면 hub_page_mq.py 의 `_MQ_PAGE_HTML` 원문(hub 기동 불요) · URL 을 주면 그 서버가 내려준 것.
//
//   판정 ① 체크박스: 미종결 행마다 1개 · 종결 행엔 없음 · 묶음 머리(종결 제외)에 «전체 선택»
//   판정 ② 선택: 접힌 알림(×N) 행을 고르면 구성원 전부 · 묶음 전체 선택은 접힌 묶음이어도 그 묶음 전부
//   판정 ③ 일괄 요청: POST /mq-ack-batch 1회 — 확인은 알림 → ack · 그 밖 → confirm · 연기는 snooze 7일 · 취소는 dismiss
//          ([컨펌]·[사람] 이 섞인 취소·확인은 확인 대화상자 1회, 거절하면 보내지 않음) · 성공하면 선택이 비워진다
//   판정 ④ «오래됨» 칩: prj3 `expire_class`(stale·old_decision·auto_ack) 건수 · 누르면 그 항목만 남기고 묶음을 편다
//
//   실행: node plugins/fpm-core/services/hub/test_mq_batch_issue703.js [url]
//   종료: 0=전건 통과 · 1=판정 실패 · 2=페이지·스크립트 취득 실패
'use strict';
const vm = require('vm');
const fs = require('fs');
const path = require('path');
const URL_ = process.argv[2] || '';

const NOW = Math.floor(new Date('2026-11-01T12:00:00').getTime() / 1000);
const it = (o) => Object.assign({ type:'scheduled', status:'due', source:'claude@x', _bucket:'queue', _class:'action',
                                  created_ts:'2026-10-30T09:00:00', due_ts:'2026-10-29T09:00:00', message:'본문 — x' }, o);
const F = {
  stale1:  it({ id:'20261001-090000-001', expire_class:'stale', message:'낡은 리마인드 1 — x' }),
  stale2:  it({ id:'20261001-090000-002', expire_class:'stale', message:'낡은 리마인드 2 — x' }),
  oldDec:  it({ id:'20261001-090000-003', expire_class:'old_decision', message:'[컨펌] 오래된 결정 — x' }),
  alertA1: it({ id:'20261031-090000-001', type:'alert', status:'done_unacked', due_ts:'', source:'p3', dedup_key:'k', message:'[drift] a — 1' }),
  alertA2: it({ id:'20261031-100000-001', type:'alert', status:'done_unacked', due_ts:'', source:'p3', dedup_key:'k', message:'[drift] b — 2' }),
  alertB:  it({ id:'20261031-120000-001', type:'alert', status:'done_unacked', due_ts:'', source:'guard', message:'[가드] 발동 — x' }),
  remind:  it({ id:'20261029-090000-001', message:'주간 점검 — 디스크' }),
  done:    it({ id:'20261020-090000-001', status:'confirmed', _bucket:'done', _class:undefined, message:'끝 — x' }),
};

function pageFromSource(){
  const src = ['server.py'].concat(fs.readdirSync(__dirname).filter(f => /^hub_page_.*\.py$/.test(f)).sort())
    .map(f => fs.readFileSync(path.join(__dirname, f), 'utf8')).join('');
  const m = src.match(/_MQ_PAGE_HTML = r"""([\s\S]*?)"""/);
  return m ? m[1] : '';
}
function fetchPage(url){
  const http = url.startsWith('https') ? require('https') : require('http');
  return new Promise((ok, no) => { http.get(url, r => { let b=''; r.on('data', c=>b+=c); r.on('end', ()=>ok(b)); }).on('error', no); });
}
function inlineScript(html){
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  if(!m) return null;
  return m[1].replace(/^\s*load\(\);\s*setInterval\(load,\s*60000\);\s*$/m, '');
}
function sandbox(){
  const els = {};
  const rect = () => ({ left:0, right:100, top:0, bottom:20, width:100, height:20 });
  const el = () => ({ textContent:'', innerHTML:'', value:'', checked:false, hidden:false, disabled:false,
    style:{}, dataset:{}, classList:{add(){},remove(){},toggle(){}}, getBoundingClientRect:rect,
    addEventListener(){}, querySelectorAll:()=>[], querySelector:()=>null, closest:()=>null,
    appendChild(){}, setAttribute(){}, options:[{outerHTML:'<option value="">전체</option>'}] });
  els['f-bucket'] = Object.assign(el(), { value:'' });
  const document = { getElementById:id=>els[id]||(els[id]=el()), querySelectorAll:()=>[],
    querySelector:()=>el(), createElement:()=>el(), body:el(), addEventListener(){} };
  const ctx = { document, window:{}, console, URL, URLSearchParams, Date, Math, JSON, Set, Map, Promise,
    location:{href:'http://x/mq', search:''}, history:{pushState(){},replaceState(){}},
    addEventListener(){}, setInterval:()=>0, setTimeout:()=>0, clearTimeout(){},
    EventSource:function(){}, localStorage:{getItem:()=>null, setItem(){}}, navigator:{},
    prompt:()=>null, confirm:()=>true, alert(){}, innerWidth:1200, innerHeight:800 };
  ctx.__REQ = [];
  ctx.fetch = async (url, opt) => { ctx.__REQ.push({url, body: opt && opt.body ? JSON.parse(opt.body) : null});
    return { ok:true, json: async () => ({ ok:true, consumed:true, written:(opt&&opt.body?JSON.parse(opt.body).items.length:0), pending:[] }) }; };
  ctx.globalThis = ctx;
  return ctx;
}

(async () => {
  let html;
  if(URL_){
    try { html = await fetchPage(URL_); } catch(e){ console.error(`⛔ 페이지 취득 실패 (${URL_}): ${e.message}`); process.exit(2); }
  } else html = pageFromSource();
  const js = inlineScript(html || '');
  if(!js){ console.error('⛔ 인라인 스크립트 추출 실패 — 페이지 구조가 바뀌었다'); process.exit(2); }

  let fail = 0, n = 0;
  const check = (ok, label) => { n++; if(!ok) fail++; console.log(`${ok?'✅':'❌'} ${label}`); };
  const ctx = sandbox();
  const probe = `
    globalThis.__T = { has: typeof gSel === "function" && typeof gSelAll === "function" && typeof batchAct === "function"
                            && typeof toggleStale === "function" };
    if(__T.has){
      DATA = ${JSON.stringify(Object.values(F))}; SNOW = ${NOW} * 1000; ACKED = {};
      load = async () => {}; toast = () => {}; schedAckFollowUp = () => {};
      GOPEN = { done:true, stale:true };          // 종결·오래됨 묶음도 펼쳐 체크박스 유무를 본다
      renderGroups(); __T.g0 = document.getElementById("groups").innerHTML;
      __T.sel = () => [...SEL].sort();
      __T.render = () => { renderGroups(); return document.getElementById("groups").innerHTML; };
    }
  `;
  try { vm.runInNewContext(js + probe, ctx, { filename:'mq-inline.js' }); }
  catch(e){ console.error(`⛔ 스크립트 실행 실패: ${e.message}`); process.exit(2); }
  const T = ctx.__T;
  check(T.has, 'gSel · gSelAll · batchAct · toggleStale 가 정의되어 있다');
  if(!T.has){ console.log(`\n실패 ${fail}/${n}`); process.exit(1); }
  const run = s => vm.runInContext(s, ctx);

  // ① 체크박스
  const rows = String(T.g0).split('<div class="grow').slice(1);
  const rowOf = id => rows.find(r => r.includes(`data-id="${id}"`)) || '';
  check(rows.length >= 7, `묶음 행 렌더 (${rows.length}행)`);
  check(['stale1','stale2','oldDec','alertA2','alertB','remind'].every(k => /class="gsel"/.test(rowOf(F[k].id))), '미종결 행마다 체크박스(접힌 알림은 대표 행 1개)');
  check(rowOf(F.done.id) && !/class="gsel"/.test(rowOf(F.done.id)), '종결 행엔 체크박스 없음');
  const heads = String(T.g0).split('<section class="grp"').slice(1);
  const headOf = k => heads.find(h => h.startsWith(` data-g="${k}"`)) || '';
  check(/class="gall"/.test(headOf('alert')) && /class="gall"/.test(headOf('stale')), '묶음 머리에 «전체 선택»');
  check(headOf('done') && !/class="gall"/.test(headOf('done')), '종결 묶음 머리엔 «전체 선택» 없음');

  // ② 선택
  run(`gSel("${F.alertA1.id}", true)`);    // 접힌 ×2 의 대표(최신 id 가 대표 — alertA2) 는 아니지만 구성원 id 로도 같은 묶음
  run(`SEL.clear(); gSel("${F.alertA2.id}", true)`);
  check(JSON.stringify(T.sel()) === JSON.stringify([F.alertA1.id, F.alertA2.id].sort()), `접힌 알림 행 선택 → 구성원 2건 (실제 ${JSON.stringify(T.sel())})`);
  check(/id="gbatch"/.test(T.render()) && /2건 선택/.test(T.render()), '선택이 있으면 일괄 바 «2건 선택»');
  run(`SEL.clear(); gSelAll("stale", true)`);   // 묶음 전체 선택은 접혀 있어도 그 묶음 전부
  check(JSON.stringify(T.sel()) === JSON.stringify([F.stale1.id, F.stale2.id].sort()), `접힌 «오래됨» 묶음 전체 선택 → 2건 (실제 ${JSON.stringify(T.sel())})`);
  run(`gSelAll("stale", false)`);
  check(T.sel().length === 0, '전체 선택 해제');

  // ③ 일괄 요청
  ctx.__REQ.length = 0;
  run(`SEL.clear(); gSelAll("alert", true); gSel("${F.remind.id}", true)`);
  await run(`batchAct("ok")`);
  const r1 = ctx.__REQ.filter(r => r.url === '/mq-ack-batch');
  check(r1.length === 1, `일괄 확인 → /mq-ack-batch 1회 (실제 ${ctx.__REQ.map(r=>r.url).join(',')})`);
  const acts = r1[0] ? Object.fromEntries(r1[0].body.items.map(x => [x.id, x.action])) : {};
  check(acts[F.alertA1.id] === 'ack' && acts[F.alertA2.id] === 'ack' && acts[F.alertB.id] === 'ack' && acts[F.remind.id] === 'confirm',
        `확인: 알림 → ack · 리마인드 → confirm (실제 ${JSON.stringify(acts)})`);
  check(T.sel().length === 0, '성공하면 선택이 비워진다');

  ctx.__REQ.length = 0;
  run(`gSel("${F.stale1.id}", true)`);
  await run(`batchAct("snooze")`);
  const r2 = ctx.__REQ[0];
  check(r2 && r2.body.items.length === 1 && r2.body.items[0].action === 'snooze' && r2.body.items[0].days === 7,
        `연기 +7d → snooze days 7 (실제 ${JSON.stringify(r2 && r2.body)})`);

  ctx.__REQ.length = 0; let asked = 0;
  ctx.confirm = () => { asked++; return false; };
  run(`gSel("${F.oldDec.id}", true); gSel("${F.stale2.id}", true)`);
  await run(`batchAct("dismiss")`);
  check(asked === 1 && ctx.__REQ.length === 0, `[컨펌] 섞인 취소 → 확인 대화상자 1회 · 거절하면 안 보냄 (물음 ${asked} · 요청 ${ctx.__REQ.length})`);
  ctx.confirm = () => { asked++; return true; }; asked = 0;
  await run(`batchAct("dismiss")`);
  const r3 = ctx.__REQ[0];
  check(asked === 1 && r3 && r3.body.items.every(x => x.action === 'dismiss') && r3.body.items.length === 2,
        `수락하면 dismiss 2건 1회 전송 (물음 ${asked} · ${JSON.stringify(r3 && r3.body)})`);

  // ④ «오래됨» 칩
  const g1 = T.render();
  check(/id="f-stale"[^>]*>[^<]*🗄 오래됨 3/.test(g1), `«🗄 오래됨 3» 칩 (stale 2 + old_decision 1) — 실제 ${(g1.match(/id="f-stale"[^>]*>[^<]*/)||[''])[0]}`);
  run(`toggleStale()`);
  const g2 = T.render();
  const ids2 = (g2.match(/class="grow[^"]*" data-id="[^"]+"/g) || []).map(s => s.match(/data-id="([^"]+)"/)[1]).sort();
  check(JSON.stringify(ids2) === JSON.stringify([F.stale1.id, F.stale2.id, F.oldDec.id].sort()),
        `칩을 누르면 오래된 항목만 · 접힌 묶음도 펼침 (실제 ${JSON.stringify(ids2)})`);
  run(`toggleStale()`);
  check((T.render().match(/class="grow/g) || []).length === rows.length, '다시 누르면 필터 해제');

  console.log(fail ? `\n실패 ${fail}/${n}` : `\n전건 통과 ${n}/${n}`);
  process.exit(fail ? 1 : 0);
})();
