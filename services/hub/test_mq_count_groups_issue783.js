#!/usr/bin/env node
// Issue783 B6 회귀 — /mq 기본 «묶음» 보기에서 키워드·범위 필터를 바꾸면 «N / M 건» 이 보이는 건수로 갱신된다.
//   실측(jm4 2026-12-07 ego-browser): 키워드 «fTyping» 으로 목록은 줄었는데 «11 / 51 건» 그대로 — 건수는
//   표 보기 render() 만 고치고 묶음 보기 renderGroups() 는 안 고쳤다. 범위 «전체(종결 포함)» 도 같다.
//   하네스는 test_mq_groups_issue702.js 와 같다(인라인 스크립트를 그대로 실행 · hub 기동 불요).
//   실행: node plugins/fpm-core/services/hub/test_mq_count_groups_issue783.js
'use strict';
const vm = require('vm');
const fs = require('fs');
const path = require('path');
const NOW = Math.floor(new Date('2026-11-01T12:00:00').getTime() / 1000);
const it = (o) => Object.assign({ type:'scheduled', status:'due', source:'claude@x', _bucket:'queue', _class:'action',
                                  created_ts:'2026-10-30T09:00:00', due_ts:'2026-10-29T09:00:00', message:'본문' }, o);
const DATA = [
  it({ id:'20261030-090000-001', message:'[컨펌] fTyping 결정 — a' }),
  it({ id:'20261030-090000-002', message:'[컨펌] zarxiv 결정 — b' }),
  it({ id:'20261029-090000-001', message:'주간 점검 — 디스크' }),
  it({ id:'20261020-090000-001', status:'confirmed', _bucket:'done', _class:undefined, message:'끝 fTyping — x' }),
];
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


let fail = 0, n = 0;
const check = (ok, label) => { n++; if(!ok) fail++; console.log(`${ok?'✅':'❌'} ${label}`); };
const js = inlineScript(pageFromSource() || '');
if(!js){ console.error('⛔ 인라인 스크립트 추출 실패'); process.exit(2); }
const ctx = sandbox();
const probe = `
  DATA = ${JSON.stringify(DATA)}; SNOW = ${NOW} * 1000; ACKED = {};
  const $c = () => document.getElementById("cnt").textContent;
  globalThis.__R = {};
  VIEW = "g";
  render(); renderGroups(); __R.init = $c();
  document.getElementById("kw").value = "fTyping"; renderAll(); __R.kw = $c();
  document.getElementById("kw").value = ""; renderAll(); __R.clear = $c();
  document.getElementById("f-bucket").value = ""; renderAll(); __R.all = $c();
`;
try { vm.runInNewContext(js + probe, ctx, { filename:'mq-inline.js' }); }
catch(e){ console.error(`⛔ 스크립트 실행 실패: ${e.message}`); process.exit(2); }
const R = ctx.__R;
check(R.init === '3 / 4 건', `초기(미종결) 3 / 4 건 (실제 ${R.init})`);
check(R.kw === '1 / 4 건', `묶음 보기 키워드 fTyping → 1 / 4 건 (실제 ${R.kw})`);
check(R.clear === '3 / 4 건', `키워드 지우면 3 / 4 건 (실제 ${R.clear})`);
check(R.all === '4 / 4 건', `범위 전체(종결 포함) → 4 / 4 건 (실제 ${R.all})`);
console.log(`\n${fail ? '실패' : '통과'} ${n - fail}/${n}`);
process.exit(fail ? 1 : 0);
