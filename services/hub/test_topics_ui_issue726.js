#!/usr/bin/env node
// Issue726 회귀 테스트 — /mq «📡 구독» 탭 렌더·쓰기 왕복 (서버 쪽은 test_topics_ui_issue726.py)
//
//   Issue704 와 같은 방식 — 페이지 인라인 스크립트를 **그대로 실행**하고 /topics-data 고정값을 먹인다.
//   판정 ① 3경우 띠: 엔진 실패(ok:false) → 사유 · 비어 있음(empty) → «등록부 없음 또는 비어 있음» · check 오류 → 지적 목록
//   판정 ② 표: 토픽(등급 범위·암묵/파생) · 구독(해지 버튼) · prj 밖 구독 사유
//   판정 ③ 쓰기: 추가 폼 → /topics-write 에 subscribe 페이로드 · act·dispatch 는 서버가 준 터미널 명령을 그대로 보인다 ·
//          해지는 확인 후 unsubscribe · 탭 주소 ?tab=topics
//
//   실행: node plugins/fpm-core/services/hub/test_topics_ui_issue726.js [url]
//   종료: 0=전건 통과 · 1=판정 실패 · 2=페이지·스크립트 취득 실패
'use strict';
const vm = require('vm');
const fs = require('fs');
const path = require('path');
const URL_ = process.argv[2] || '';

const TOPICS = [
  { name:'issue.closed', owner:'prj3', publisher:'issue-closer-g', desc:'이슈 종결', default_grade:'log', max_grade:'notify', status:'active', implicit:'depends' },
  { name:'design.changed', owner:'prj7', publisher:'cg', desc:'디자인 <변경>', default_grade:'notify', max_grade:'dispatch', status:'active' },
];
const SUBS = [
  { id:'sub-20261105090000-aaaa', topic:'design.changed', channel:'session:prj1', grade:'notify', owner:'prj1', review_by:'2027.02.03', note:'메모', registered_by:'human' },
  { id:'sub-20261105090000-bbbb', topic:'design.changed', channel:'bot:naru', grade:'log', owner:'bot:naru', review_by:'2027.02.03' },
];
const OK = { ok:true, empty:false, engine:'~/.claude/mcp/aoa-mq/aoa-topic.py', write_grades:['log','notify'],
  topics:TOPICS, subscriptions:SUBS, findings:[], check_rc:0,
  prj_edges:{ edges:[{from:'7',to:'1',topic:'design.changed',grade:'notify',sub:SUBS[0].id}],
              outside:[{sub:SUBS[1].id,topic:'design.changed',channel:'bot:naru',grade:'log',reason:'prj 밖 채널(bot·log)'}] } };
const BAD = Object.assign({}, OK, { check_rc:1, findings:[
  { kind:'owner-missing', level:'error', target:'sub:sub-x', msg:'채널 prj 미등록·형식 오류: session:prj99' },
  { kind:'expired', level:'warn', target:'sub:sub-y', msg:'review_by 지남' } ] });
const EMPTY = { ok:true, empty:true, engine:'~/e', write_grades:['log','notify'], topics:[], subscriptions:[], findings:[], check_rc:0,
  prj_edges:{edges:[],outside:[]} };
const DOWN = { ok:false, error:'aoa-topic 엔진 없음: ~/nope', topics:[], subscriptions:[], findings:[], prj_edges:{edges:[],outside:[]} };

function fetchPage(url){
  const http = url.startsWith('https') ? require('https') : require('http');
  return new Promise((ok, no) => {
    http.get(url, r => { let b=''; r.on('data', c=>b+=c); r.on('end', ()=>ok(b)); }).on('error', no);
  });
}
function pageFromSource(){
  const src = fs.readdirSync(__dirname).filter(f => /^hub_page_mq\.py$/.test(f))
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
  const el = () => ({ textContent:'', innerHTML:'', value:'', checked:false, hidden:false, disabled:false,
    style:{}, dataset:{}, classList:{add(){},remove(){},toggle(){}}, getBoundingClientRect:()=>({left:0,right:100,top:0,bottom:20,width:100,height:20}),
    addEventListener(){}, querySelectorAll:()=>[], querySelector:()=>null, closest:()=>null,
    appendChild(){}, setAttribute(){}, options:[{outerHTML:'<option value="">전체</option>'}] });
  els['f-bucket'] = Object.assign(el(), { value:'queue' });
  const document = { getElementById:id=>els[id]||(els[id]=el()), querySelectorAll:()=>[],
    querySelector:()=>el(), createElement:()=>el(), body:el(), addEventListener(){} };
  const ctx = { document, window:{}, console, URL, URLSearchParams, Date, Math, JSON,
    location:{href:'http://x/mq?tab=topics', search:'?tab=topics'}, history:{pushState(){},replaceState(){}},
    addEventListener(){}, setInterval:()=>0, setTimeout:()=>0, clearTimeout(){},
    fetch:()=>Promise.reject(new Error('네트워크 미사용')), EventSource:function(){},
    localStorage:{getItem:()=>null, setItem(){}}, navigator:{},
    prompt:()=>null, confirm:()=>true, alert(){}, innerWidth:1200, innerHeight:800 };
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
  check(/id="tab-t"/.test(html) && /id="pane-t"/.test(html), '탭 버튼 tab-t · 구획 pane-t 가 있다');

  const ctx = sandbox();
  const probe = `
    globalThis.__HAS = typeof renderTopics === "function" && typeof tAdd === "function" && typeof tUnsub === "function";
    globalThis.__TAB = tabFromUrl();
    const R = d => { TDATA = d; renderTopics(); return document.getElementById("t-sub").innerHTML + "\\n" + document.getElementById("t-body").innerHTML; };
    globalThis.__OK = R(${JSON.stringify(OK)});
    globalThis.__BAD = R(${JSON.stringify(BAD)});
    globalThis.__EMPTY = R(${JSON.stringify(EMPTY)});
    globalThis.__DOWN = R(${JSON.stringify(DOWN)});
    TDATA = ${JSON.stringify(OK)}; renderTopics();
    globalThis.__POSTS = [];
    let REPLY = {ok:true, msg:"구독 추가"};
    tPost = async p => { __POSTS.push(JSON.parse(JSON.stringify(p))); return REPLY; };
    tReload = async () => {};
    globalThis.__DONE = (async () => {
      const v = (id, x) => { document.getElementById(id).value = x; };
      v("t-f-topic","design.changed"); v("t-f-channel","session:prj3"); v("t-f-owner","prj3"); v("t-f-grade","notify"); v("t-f-note","메모 1");
      await tAdd();
      globalThis.__MSG1 = document.getElementById("t-msg").innerHTML;
      REPLY = {ok:false, msg:"dispatch 등급은 hub 에서 쓰지 않는다", cli:"python3 ~/e subscribe design.changed --channel 'dispatch:prj1' --grade dispatch"};
      v("t-f-grade","dispatch"); v("t-f-channel","dispatch:prj1");
      await tAdd();
      globalThis.__MSG2 = document.getElementById("t-msg").innerHTML;
      REPLY = {ok:true, msg:"해지"};
      await tUnsub("${SUBS[0].id}");
    })();
  `;
  try { vm.runInNewContext(js + probe, ctx, { filename:'mq-inline.js' }); }
  catch(e){ console.error(`⛔ 스크립트 실행 실패: ${e.message}`); process.exit(2); }
  check(ctx.__HAS, 'renderTopics · tAdd · tUnsub 가 정의되어 있다');
  check(ctx.__TAB === 't', `?tab=topics → 구독 탭 (실제 ${ctx.__TAB})`);

  // ① 3경우 띠
  const D = String(ctx.__DOWN || ''), E = String(ctx.__EMPTY || ''), B = String(ctx.__BAD || ''), O = String(ctx.__OK || '');
  check(/banner bad/.test(D) && /엔진 없음/.test(D), '엔진 실패 → bad 띠 + 사유');
  check(/등록부 없음 또는 비어 있음/.test(E), '빈 등록부 → «등록부 없음 또는 비어 있음»');
  check(/banner bad/.test(B) && /session:prj99/.test(B) && /owner-missing/.test(B), 'check 오류 → bad 띠 + 지적(종류·사유)');
  check(/review_by 지남/.test(B), 'warn 지적도 보인다');
  check(/이상 없음/.test(O) && !/banner bad/.test(O), '지적 0 → «이상 없음»');

  // ② 표
  check(/issue\.closed/.test(O) && /design\.changed/.test(O), '토픽 이름 2개');
  check(/log → notify/.test(O) && /notify → dispatch/.test(O), '토픽 등급 범위 default → max');
  check(/depends/.test(O), '암묵 구독(depends) 표기');
  check(/디자인 &lt;변경&gt;/.test(O) && !/디자인 <변경>/.test(O), '설명은 escape 된다');
  check(/sub-20261105090000-aaaa/.test(O) && /session:prj1/.test(O) && /2027\.02\.03/.test(O), '구독 행(id·채널·재확인일)');
  check(/tUnsub\('sub-20261105090000-aaaa'\)/.test(O), '구독 행에 해지 버튼');
  check(/prj 밖 채널\(bot·log\)/.test(O), 'prj 밖 구독 사유가 보인다');
  check(/prj7 → prj1/.test(O), 'prj 간 엣지 요약');
  check(/<option value="act"[^>]*>[^<]*터미널/.test(O) && /<option value="dispatch"[^>]*>[^<]*터미널/.test(O),
        '추가 폼 등급 선택에 act·dispatch 는 «터미널» 표시');

  // ③ 쓰기
  let err = null;
  try { await ctx.__DONE; } catch(e){ err = e; }
  check(!err, `쓰기 시나리오 실행${err ? ' — ' + err.message : ''}`);
  const P = ctx.__POSTS || [];
  check(P.length === 3, `전송 3건 — 실제 ${P.length}`);
  const p0 = P[0] || {};
  check(p0.action === 'subscribe' && p0.topic === 'design.changed' && p0.channel === 'session:prj3' && p0.owner === 'prj3'
        && p0.grade === 'notify' && p0.note === '메모 1', `subscribe 페이로드 (실제 ${JSON.stringify(p0)})`);
  check(/구독 추가/.test(String(ctx.__MSG1)), '성공 메시지');
  check(/--grade dispatch/.test(String(ctx.__MSG2)) && /<code/.test(String(ctx.__MSG2)), 'dispatch 거부 → 서버가 준 터미널 명령을 code 로');
  const p2 = P[2] || {};
  check(p2.action === 'unsubscribe' && p2.sub_id === 'sub-20261105090000-aaaa', `unsubscribe 페이로드 (실제 ${JSON.stringify(p2)})`);

  console.log(`\n${n - fail}/${n} 통과`);
  process.exit(fail ? 1 : 0);
})();
