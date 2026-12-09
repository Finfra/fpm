#!/usr/bin/env node
// Issue704 회귀 테스트 — /mq 잡 탭의 «받는 곳»(prj3 subscribe 선언) 표시·편집 왕복과 큐 행 펼침의 받는 곳.
//
//   Issue521·549·702 와 같은 방식 — 페이지 인라인 스크립트를 **그대로 실행**하고 고정값을 먹인다.
//   페이지 출처: 인자 없으면 hub_page_mq.py 의 `_MQ_PAGE_HTML` 원문(hub 기동 불요) · URL 을 주면 그 서버가 내려준 것.
//
//   판정 ① 잡 행: status --json 의 `jobs[].subscribe` 를 그대로 읽는다 — declared=false → «🔕 구독 미선언» 배지,
//          none → «🔇 무통지», 선언 → 이벤트별 받는 곳 요약(fail 을 뺀 선언은 «실패 무통지» 를 드러낸다)
//   판정 ② 편집 왕복: 손대지 않은 ✎ 수정 저장은 `subscribe` 를 싣지 않는다(선언을 지우지 않는다) ·
//          무통지 → "none" · 미선언으로 → ""(지움) · 선언 → 이벤트 매핑(fail n 비우면 목록형) ·
//          빈 선언·after 없는 stale 은 보내지 않는다 · 새 잡은 fail → mq-alert 선언을 기본으로 싣는다
//   판정 ③ 큐 행 펼침: 서버가 실어 준 `_subs`(prj3 aoa_mq_subscribers) 를 «받는 곳» 으로 보인다
//
//   실행: node plugins/fpm-core/services/hub/test_job_subscribe_issue704.js [url]
//   종료: 0=전건 통과 · 1=판정 실패 · 2=페이지·스크립트 취득 실패
'use strict';
const vm = require('vm');
const fs = require('fs');
const path = require('path');
const URL_ = process.argv[2] || '';

const EV0 = { fail:{n:3,to:[],source:'declared'}, success:{to:[]}, result:{to:[]}, stale:{after:null,after_s:null,to:[]} };
const ev = o => JSON.parse(JSON.stringify(Object.assign({}, EV0, o)));
const STEPS = [{kind:'sh', run:'true'}];
const JOBS = [
  { name:'j-undecl', source:'user', steps:STEPS,
    subscribe:{declared:false, none:false, events:ev({fail:{n:3,to:['mq-alert'],source:'default'}})} },
  { name:'j-none', source:'user', steps:STEPS, subscribe:{declared:true, none:true, events:ev({})} },
  { name:'j-full', source:'user', steps:STEPS, subscribe:{declared:true, none:false, events:ev({
      fail:{n:1,to:['mq-alert'],source:'declared'}, result:{to:['digest:정보']},
      stale:{after:'8d',after_s:691200,to:['mq-alert']} })} },
  { name:'j-nofail', source:'user', steps:STEPS, subscribe:{declared:true, none:false, events:ev({success:{to:['session:prj3']}})} },
  { name:'j-plain', source:'user', steps:STEPS, subscribe:{declared:true, none:false, events:ev({fail:{n:3,to:['mq-alert'],source:'declared'}})} },
  { name:'j-old', source:'user', steps:STEPS },                                  // prj3 구버전 — subscribe 필드 없음
];
const QITEM = { id:'20261101-090000-009', type:'scheduled', status:'due', source:'claude@x', _bucket:'queue', _class:'action',
                created_ts:'2026-10-30T09:00:00', due_ts:'2026-10-29T09:00:00', message:'점검 — x',
                _subs:['session:prj3','bot:naru','discord'] };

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
  const el = () => ({ textContent:'', innerHTML:'', value:'', checked:false, hidden:false, disabled:false,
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
    DATA = []; ACKED = {}; SNOW = Date.now();
    SDATA = { ok:true, jobs: ${JSON.stringify(JOBS)}, bindings:[], events:[], runs:[] };
    SSYS = true;
    renderJobs();
    globalThis.__OUT = document.getElementById("j-body").innerHTML;
    globalThis.__POSTS = []; globalThis.__MSGS = [];
    sPost = async p => { __POSTS.push(JSON.parse(JSON.stringify(p))); return {ok:true, msg:"ok"}; };
    sReload = async () => {};
    jMsg = (ok, m) => { __MSGS.push([ok, m]); };
    globalThis.__HAS = typeof subSummary === "function" && typeof subPayload === "function";
    globalThis.__DONE = (async () => {
      const ed = async (name, fn) => { await jfOpen(SDATA.jobs.find(j => j.name === name)); globalThis.__FORM = document.getElementById("j-form").innerHTML;
                                       if(fn) fn(JF.sub); await jfSave(); };
      await ed("j-full");                                                         // 0: 손대지 않음
      await ed("j-full", s => { s.mode = "none"; s.dirty = true; });              // 1: 무통지
      await ed("j-full", s => { s.mode = "undeclared"; s.dirty = true; });        // 2: 미선언으로(지움)
      await ed("j-undecl", s => { s.mode = "declared"; s.ev.fail.to = "mq-alert, discord"; s.ev.fail.n = "";
                                  s.ev.success.to = "session:prj3"; s.dirty = true; });  // 3: fail 목록형 + success
      await ed("j-full", s => { s.ev.fail.n = "2"; s.dirty = true; });            // 4: n 변경 — 나머지 보존
      await ed("j-full", s => { s.ev.fail.to = ""; s.ev.result.to = ""; s.ev.stale.to = ""; s.dirty = true; });  // ✗ 빈 선언
      await ed("j-full", s => { s.ev.stale.after = ""; s.dirty = true; });        // ✗ after 없는 stale
      await jfOpen(); JF.name = "new-j"; JF.steps = [{kind:"sh", val:"echo hi", cwd:"", arg:""}]; await jfSave();  // 5: 새 잡
    })();
    DATA = [${JSON.stringify(QITEM)}]; GEXP = {"${QITEM.id}": true};
    renderGroups(); globalThis.__G = document.getElementById("groups").innerHTML;
  `;
  try { vm.runInNewContext(js + probe, ctx, { filename:'mq-inline.js' }); }
  catch(e){ console.error(`⛔ 스크립트 실행 실패: ${e.message}`); process.exit(2); }
  check(ctx.__HAS, 'subSummary · subPayload 가 정의되어 있다');

  // ① 잡 행
  const rows = String(ctx.__OUT || '').split('<tr').slice(1);
  const rowOf = nm => rows.find(r => r.includes(`class="jname">${nm}`)) || '';
  check(/🔕 구독 미선언/.test(rowOf('j-undecl')), '미선언 잡 → «🔕 구독 미선언» 배지');
  check(!/🔕/.test(rowOf('j-full')) && !/🔕/.test(rowOf('j-none')), '선언·무통지 잡엔 미선언 배지 없음');
  check(/🔇 무통지/.test(rowOf('j-none')), 'subscribe: none → «🔇 무통지»');
  const full = rowOf('j-full');
  check(/실패 1회 → mq 알림/.test(full) && /digest «정보»/.test(full) && /8d/.test(full),
        `선언 잡 → 이벤트별 받는 곳 요약 (실제 ${(full.match(/class="jsub"[^]*?<\/div>/)||[''])[0]})`);
  check(/실패 무통지/.test(rowOf('j-nofail')), 'fail 을 뺀 선언 → «실패 무통지» 를 드러낸다');
  check(/prj3 세션/.test(rowOf('j-nofail')), 'session:prj3 → «prj3 세션»');
  check(/실패 → mq 알림/.test(rowOf('j-plain')) && !/3회/.test(rowOf('j-plain')), '기본 n(3)은 요약에 적지 않는다');
  check(rowOf('j-old') && !/jsub/.test(rowOf('j-old')), 'subscribe 필드가 없는 잡(prj3 구버전)은 줄을 세우지 않는다');

  // ② 편집 왕복
  let err = null;
  try { await ctx.__DONE; } catch(e){ err = e; }
  check(!err, `편집 시나리오 실행${err ? ' — ' + err.message : ''}`);
  const P = ctx.__POSTS || [];
  check(P.length === 6, `전송 6건(빈 선언·after 없는 stale 은 보내지 않음) — 실제 ${P.length}건`);
  check(/받는 곳/.test(String(ctx.__FORM || '')), '✎ 수정 폼에 «받는 곳» 편집 줄');
  check(P[0] && !('subscribe' in P[0]), `손대지 않은 저장 → subscribe 키 없음 (실제 ${JSON.stringify(P[0] && P[0].subscribe)})`);
  check(P[1] && P[1].subscribe === 'none', '무통지 → "none"');
  check(P[2] && P[2].subscribe === '', '미선언으로 → ""(선언 지움)');
  check(P[3] && JSON.stringify(P[3].subscribe) === JSON.stringify({fail:['mq-alert','discord'], success:['session:prj3']}),
        `선언 — n 비우면 목록형 · 쉼표 분리 (실제 ${JSON.stringify(P[3] && P[3].subscribe)})`);
  check(P[4] && JSON.stringify(P[4].subscribe) === JSON.stringify({fail:{n:2,to:['mq-alert']}, result:['digest:정보'], stale:{after:'8d',to:['mq-alert']}}),
        `기존 선언 왕복 보존 + n 변경 (실제 ${JSON.stringify(P[4] && P[4].subscribe)})`);
  check(P[5] && P[5].action === 'job-add' && JSON.stringify(P[5].subscribe) === JSON.stringify({fail:['mq-alert']}),
        `새 잡 → fail: [mq-alert] 선언 기본 (실제 ${JSON.stringify(P[5] && P[5].subscribe)})`);
  const bad = (ctx.__MSGS || []).filter(m => !m[0]).map(m => m[1]);
  check(bad.some(m => /이벤트/.test(m)) && bad.some(m => /after/.test(m)), `거부 사유 안내 2건 (실제 ${JSON.stringify(bad)})`);

  // ③ 큐 행 펼침
  check(/받는 곳 prj3 세션 · 봇 naru · Discord/.test(String(ctx.__G || '')), '큐 행 펼침에 «받는 곳» (서버 _subs)');

  console.log(fail ? `\n실패 ${fail}/${n}` : `\n전건 통과 ${n}/${n}`);
  process.exit(fail ? 1 : 0);
})();
