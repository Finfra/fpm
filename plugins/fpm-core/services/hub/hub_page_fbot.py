"""hub_page_fbot.py — fbot 보드 탭의 CSS·JS 정적 자산

Issue696 U0-a (설계 _doc_arch/hub-server-modules.md 2.2): server.py 에서 **줄 그대로** 옮긴 정적 상수 모듈.
로직 0. server.py 는 `from hub_page_fbot import …` 로 같은 이름을 재노출한다 — 테스트·참조처는 `server.<이름>` 그대로.
"""


_FBOT_BOARD_CSS = """
.fb{display:grid;grid-template-columns:minmax(12rem,19rem) minmax(0,1fr);gap:.7rem;margin:.6rem 0;font-size:.9em}
/* prj3#Issue602 — 3-pane 유지 하한을 내린다. 종전 900px 은 아이패드 세로(768~834)·좁은 창에서
   그대로 1열로 접혀 **행 3개**가 됐다(사용자 실측 2026-09-09). 3-pane 은 이 화면의 뼈대라
   폭이 줄었다고 먼저 버릴 것이 아니라, 좌우를 좁혀서라도 유지한다.
   중간 구간(≤1000px)에서 좌우 최소폭·글자를 줄이고, 진짜 못 담는 폭(≤700px)에서만 1열.
   ⚠️ 중간 구간은 중앙에 **최소폭(15rem)** 을 준다 — minmax(0,1fr) 이면 좌우가 max 를 먼저
      채우고 중앙만 0 까지 짜부라져, 720px 에서 중앙 29px 라는 못 쓰는 3열이 나온다(실측). */
@media(max-width:1000px){.fb{grid-template-columns:minmax(9rem,13rem) minmax(15rem,1fr);gap:.5rem;font-size:.86em}}
@media(max-width:700px){.fb{grid-template-columns:1fr;font-size:.9em}}
/* prj3#Issue684 — 컬럼 너비 조정(Issue523 에서 2열이 되어 1열 폭만). 1열 폭은 사용자가 끈 값(--fb-w1, px)이 있을 때만
   고정하고, 없으면 위 반응형 기본값을 그대로 쓴다(.fb.sized 가 붙어야만 발동).
   분할선(.fb-split)은 grid 트랙이 아니라 pane 경계 위에 절대배치 — 트랙 수를 바꾸면
   위 3개 media 규칙이 전부 다시 써야 해 기본값 판정이 둘로 갈라진다. */
.fb{position:relative}
.fb.sized{grid-template-columns:var(--fb-w1) minmax(10rem,1fr)}
.fb-split{position:absolute;top:0;bottom:0;width:.7rem;margin-left:-.35rem;cursor:col-resize;z-index:2;touch-action:none}
.fb-split::after{content:"";position:absolute;left:50%;top:.6rem;bottom:.6rem;width:2px;margin-left:-1px;border-radius:2px;background:transparent;transition:background .15s}
.fb-split:hover::after,.fb-split.drag::after{background:var(--accent,#3b6fd4)}
.fb.resizing{user-select:none;cursor:col-resize}
@media(max-width:700px){.fb.sized{grid-template-columns:1fr}.fb-split{display:none}}
.fb-pane{border:1px solid var(--line,#e3e3e3);border-radius:10px;background:var(--card,#fafafa);padding:.5rem .6rem;min-height:14rem;max-height:78vh;overflow:auto}
.fb-pane h2{font-size:.95em;margin:.2rem 0 .5rem;color:var(--dim,#666)}
.fb-bar{display:flex;flex-wrap:wrap;gap:.45rem;align-items:center;margin:.3rem 0 .6rem}
.fb-badge{display:inline-block;padding:.12rem .5rem;border-radius:99px;border:1px solid var(--line,#e3e3e3);font-size:.82em;background:var(--card,#fafafa)}
.fb-badge.warn{border-color:#d9822b;color:#a85a10}
/* Issue575 — 관리직 몸체(prj3#Issue757 T15): 카드의 몸체 줄 · 타임라인 몸체 표지 */
.fb-bodies{margin:.3rem 0;font-size:.85em}
.fb-body{display:inline-block;padding:0 .35rem;border-radius:4px;border:1px solid var(--line,#e3e3e3);font-family:ui-monospace,monospace;font-size:.8em;color:var(--dim,#666)}
.fb-badge.bad{border-color:#c0392b;color:#c0392b;font-weight:600}
button.fb-go{cursor:pointer;font:inherit;font-size:.82em}button.fb-go:hover,button.fb-go.on{background:#fff3e0}
.fb-chipbox{margin:.4rem 0;padding:.5rem .7rem;border:1px solid var(--line,#e3e3e3);border-radius:8px;max-height:45vh;overflow:auto}
.fb-chip-h{display:flex;gap:.4rem;align-items:center;position:sticky;top:-.5rem;background:var(--card,#fff);padding:.1rem 0}
.fb-chip-h small{color:var(--dim,#666)}
.fb-chip-h .fb-chip-x{margin-left:auto;padding:0 .45rem}
.fb-chipbox .fb-dot{display:inline-block;vertical-align:middle}
.fm-warn.fb-flash{outline:3px solid #d9822b;transition:outline .3s}
.fb-btn{cursor:pointer;padding:.15rem .55rem;border-radius:99px;border:1px solid var(--line,#e3e3e3);background:transparent;color:inherit;font-size:.82em}
.fb-btn.on{background:var(--accent,#3b6fd4);color:#fff;border-color:var(--accent,#3b6fd4)}
.fb-tree details{margin:.15rem 0 .15rem .2rem}
.fb-tree summary{cursor:pointer;font-weight:600;padding:.15rem .2rem;list-style:none}
.fb-tree summary::before{content:"▸ ";color:var(--dim,#666)}
.fb-tree details[open]>summary::before{content:"▾ "}
.fb-tree summary small{font-weight:400;color:var(--dim,#666);margin-left:.3rem}
.fb-seat{display:flex;align-items:center;gap:.4rem;padding:.2rem .35rem .2rem 1.2rem;border-radius:6px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fb-seat:hover{background:rgba(59,111,212,.08)}
.fb-seat.sel{background:rgba(59,111,212,.16);outline:1px solid var(--accent,#3b6fd4)}
.fb-seat.hidden{display:none}
.fb-dot{width:.62rem;height:.62rem;border-radius:50%;flex:0 0 auto;border:1px solid rgba(0,0,0,.25)}
.fb-dot.working{background:#2ecc71}.fb-dot.waiting_input{background:#f1c40f}.fb-dot.waiting_child{background:#3498db}
.fb-dot.checkin{background:#f39c12}.fb-dot.checkout{background:#bbb}.fb-dot.vacant{background:transparent;border-style:dashed}
.fb-seat .who{font-weight:600}.fb-seat .role{color:var(--dim,#666);font-size:.85em}.fb-seat .ago{margin-left:auto;color:var(--dim,#666);font-size:.8em}
.fb-seat .pill{font-size:.72em;border-radius:99px;padding:0 .35rem;background:#c0392b;color:#fff}
.fb-detail dl{display:grid;grid-template-columns:7rem 1fr;gap:.2rem .6rem;margin:.4rem 0}
.fb-detail dt{color:var(--dim,#666)}.fb-detail dd{margin:0;word-break:break-all}
.fb-detail h3{margin:.3rem 0 .2rem;font-size:1.05em}
.fb-detail .task{padding:.4rem .55rem;border-left:3px solid var(--accent,#3b6fd4);background:rgba(59,111,212,.06);border-radius:4px;margin:.3rem 0}
.fb-list{list-style:none;padding:0;margin:.2rem 0}
.fb-list li{padding:.2rem .3rem;border-bottom:1px dashed var(--line,#e3e3e3);cursor:pointer}
.fb-list li:hover{background:rgba(59,111,212,.08)}
.fb-list li.sel{background:rgba(59,111,212,.16)}
.fb-list li.problem .sign{color:#c0392b;font-weight:700}
.fb-list li .meta{color:var(--dim,#666);font-size:.82em;margin-left:.3rem}
.fb-list li.child{padding-left:1.4rem}
.fb-empty{color:var(--dim,#666);padding:.6rem .3rem}
.fb-foot{color:var(--dim,#666);font-size:.8em;margin:.3rem 0}

.fb-modes{display:flex;gap:.3rem;margin-bottom:.4rem}
.fb-mode{cursor:pointer;padding:.15rem .6rem;border-radius:99px;border:1px solid var(--line,#e3e3e3);background:transparent;color:inherit;font-size:.82em}
.fb-mode.on{background:var(--accent,#3b6fd4);color:#fff;border-color:var(--accent,#3b6fd4)}
.fb-seat .unread{width:.5rem;height:.5rem;border-radius:50%;background:#e74c3c;flex:0 0 auto;margin-left:.2rem}
.fb-tl{list-style:none;padding:0;margin:.3rem 0}
.fb-tl li{padding:.18rem .3rem;border-bottom:1px dashed var(--line,#e3e3e3);display:flex;gap:.4rem;align-items:baseline}
.fb-tl li .k{flex:0 0 auto}.fb-tl li .t{color:var(--dim,#666);font-size:.8em;margin-left:auto;flex:0 0 auto}
.fb-gloss{margin:.3rem 0;font-size:.85em}.fb-gloss summary{cursor:pointer;color:var(--accent,#3b6fd4)}
.fb-gloss dl{margin:.4rem 0 0;display:grid;grid-template-columns:max-content 1fr;gap:.2rem .8rem}
.fb-gloss dt{font-weight:600}.fb-gloss dd{margin:0}
.fb-more{margin:.2rem 0 .4rem}
.fb-stream{max-height:12rem;overflow:auto;margin:.3rem 0;border:1px solid var(--line,#e3e3e3);border-radius:8px;padding:.3rem .5rem;background:var(--card,#fafafa)}
.fb-stream summary{cursor:pointer;font-weight:600;font-size:.85em}
.fb-stream li{list-style:none;padding:.15rem .2rem;border-bottom:1px dashed var(--line,#e3e3e3);cursor:pointer;font-size:.85em}
.fb-stream li.unseen{font-weight:600}
.fb-act{margin:.5rem 0;padding:.4rem;border:1px dashed var(--line,#e3e3e3);border-radius:8px}
.fb-act textarea{width:100%;box-sizing:border-box;font:inherit;min-height:2.4rem}
.fb-act button{margin-top:.3rem}
/* Issue570 — 사람 결정 대기: 있으면 눈에 띄게(답할 자리), 없으면 한 줄로 조용히 */
.fb-decide.on{border:1.5px solid #c0392b;border-style:solid;background:rgba(192,57,43,.05)}
.fb-dlist{list-style:none;margin:.3rem 0 0;padding:0}
.fb-drow{padding:.35rem 0;border-top:1px solid var(--line,#e3e3e3)}
.fb-drow:first-child{border-top:0}
.fb-ask{border:1.5px solid #d68910;border-style:solid;background:rgba(214,137,16,.06)}
.fb-qlist{list-style:none;margin:.3rem 0 0;padding:0}
.fb-qrow{padding:.35rem 0;border-top:1px solid var(--line,#e3e3e3)}
.fb-qrow:first-child{border-top:0}
.fb-qbody{white-space:pre-wrap;word-break:break-word}
.fb-qacts textarea{width:100%;box-sizing:border-box;font:inherit;min-height:2.2rem;margin-top:.3rem}
.fb-dmsg{white-space:pre-wrap;word-break:break-word;max-height:9rem;overflow:auto}
.fb-dtitle{font-weight:600;word-break:break-word;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.fb-dbody,.fb-more{margin:.15rem 0;font-size:.92em}.fb-dbody>summary,.fb-more>summary{cursor:pointer;color:var(--mut,#777)}
.fb-dacts{margin-top:.2rem}
.fb-dec.danger:hover{border-color:#c0392b;color:#c0392b}

.fb-tree details details>summary{padding-left:1.4rem}   /* prj3#Issue583 #3 — 부서는 조직 아래 들여쓰기 */
.fb-tree details details details>summary{padding-left:2.4rem}
/* prj3#Issue604 — 보드 트리 활성/대기 그룹. 조직 탭(.fm-grp)과 같은 신호를 쓰되 트리 밀도에 맞춰 축소 */
.fb-grp{margin:.15rem 0 .5rem}
.fb-grp>h4{font-size:.82em;margin:.2rem 0 .25rem;padding:.1rem .35rem;border-radius:5px;display:inline-block;font-weight:600}
.fb-grp.act>h4{color:#1b6b3a;background:hsl(140,45%,93%)}
.fb-grp.idle>h4{color:#666;background:hsl(0,0%,94%)}
.fb-grp.dormant>h4{color:#888;background:hsl(0,0%,96%);cursor:pointer}   /* prj3#Issue689 — 휴면 팀 접힘 */
.fb-dormant-row{font-size:.85em;color:#777;padding:.12rem .4rem .12rem 1rem;cursor:pointer}
.fb-dormant-row small{opacity:.7;margin-left:.3rem}
.fb-disband{margin-left:.4rem;font-size:.72em;padding:0 .4rem;border:1px solid #d9b3b3;border-radius:6px;background:#fff;color:#a04040;cursor:pointer;opacity:.55}
.fb-disband:hover{opacity:1;background:#fbeaea}
.fb-disband[data-undo]{border-color:#b3c7d9;color:#3a6a9a}
.fb-grp>h4 span{opacity:.6;font-weight:400}
.fb-scope.act>summary{border-left:3px solid hsl(140,50%,45%);padding-left:.35rem}
.fb-scope.idle{opacity:.75}
.fb-scope.idle:hover{opacity:1}
.fb-memgrp{margin:.5rem 0 .15rem;font-weight:600;color:var(--dim,#666);font-size:.85em;border-bottom:1px solid var(--line,#e3e3e3)}
.fb-mem{border-bottom:1px dashed var(--line,#e3e3e3)}
.fb-mem>summary{cursor:pointer;padding:.22rem .3rem;list-style:none}
.fb-mem>summary::before{content:"▸ ";color:var(--dim,#666)}
.fb-mem[open]>summary::before{content:"▾ "}
.fb-mem>summary:hover{background:rgba(59,111,212,.08)}
.fb-mem-body{padding:.2rem .3rem .5rem 1.3rem}
/* Issue523 — 오른쪽 통합 영역: 위 업무 배당 조직도(프로젝트 스윔레인) + 아래 작업 상세 */
.fb-right{display:flex;flex-direction:column;gap:.6rem;min-width:0}
.fb-org-pane{box-sizing:border-box;height:26rem;min-height:8rem;max-height:none}   /* Issue524 — 저장·복원 값(offsetHeight)과 style.height 가 같은 박스를 가리키게 */
.fb-work{max-height:none;min-height:10rem}
/* Issue524 — 조직도 ↔ 작업 상세 경계 = 가로 분할 바. 폭(.fb-split)과 같은 드래그 방식으로 통일(구 CSS 모서리 resize 손잡이 폐기).
   gap(.6rem) 을 바가 대신 차지한다 — 경계선 자체를 잡는다. */
.fb-right{gap:0}
.fb-hsplit{position:relative;flex:0 0 .6rem;cursor:row-resize;touch-action:none}
.fb-hsplit::after{content:"";position:absolute;top:50%;left:.6rem;right:.6rem;height:2px;margin-top:-1px;border-radius:2px;background:transparent;transition:background .15s}
.fb-hsplit:hover::after,.fb-hsplit.drag::after{background:var(--accent,#3b6fd4)}
.fb.vresizing{user-select:none;cursor:row-resize}
.fb-orghead{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin-bottom:.35rem}
.fb-orghead h2{margin:0}
.fb-period{display:inline-flex;gap:.2rem}
.fb-top{display:flex;flex-wrap:wrap;gap:.45rem;align-items:flex-start;padding:.2rem .1rem .45rem;border-bottom:2px solid var(--line,#e3e3e3);margin-bottom:.5rem}
.fb-top-h{flex:0 0 100%;font-weight:600;cursor:pointer}
.fb-top-h small,.fb-lane-h small,.fb-dept-h small{font-weight:400;color:var(--dim,#666)}
.fb-top .fb-card{flex:0 0 15rem;margin:0}
.fb-top.folded{padding:.1rem .1rem .3rem;margin-bottom:.4rem}   /* Issue525 — 프로젝트 선택 시 본사 = 한 줄 요약 바 */
/* Issue527 — 블록 공통 접기 토글(본사·레인·부서·임시 워커). 접으면 제목 한 줄 + 요약만 */
.fb-fold{display:inline-block;width:1em;text-align:center;cursor:pointer;color:var(--dim,#666);user-select:none}
.fb-fold:hover{color:var(--accent,#3b6fd4)}
.fb-lane.folded .fb-lane-h{margin-bottom:0}
.fb-top-h .fb-dot{margin:0 .15rem 0 .1rem}
.fb-lanes{display:flex;gap:.6rem;overflow-x:auto;align-items:flex-start;padding-bottom:.3rem}
.fb-lane{flex:0 0 15rem;min-width:0;border:1px solid var(--line,#e3e3e3);border-radius:10px;padding:.35rem .4rem;background:rgba(127,127,127,.04)}  /* min-width:0 — 없으면 nowrap 과업 문구의 min-content 가 레인을 늘린다(실측) */
.fb-lane.act{border-top:3px solid hsl(140,50%,45%)}
.fb-lane.wide{flex:1 1 auto}
.fb-lane.wide .fb-depts{display:flex;gap:.5rem;align-items:flex-start;overflow-x:auto}
.fb-lane.wide .fb-dept{flex:0 0 14rem}
.fb-lane-h{font-weight:600;cursor:pointer;margin-bottom:.25rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fb-dept{margin:.35rem 0 0 .5rem;padding-left:.4rem;border-left:1px dashed var(--line,#e3e3e3)}
.fb-dept.hi{background:rgba(59,111,212,.08);border-left:2px solid var(--accent,#3b6fd4);border-radius:0 6px 6px 0}
.fb-dept.temp{border-left-style:dotted}
.fb-dept-h{font-size:.8em;color:var(--dim,#666);cursor:pointer;margin:.15rem 0}
.fb-card{border:1px solid var(--line,#e3e3e3);border-left:4px solid var(--line,#e3e3e3);border-radius:8px;background:var(--card,#fff);padding:.28rem .45rem;margin:.25rem 0;cursor:pointer;min-width:0;transition:opacity .15s}
.fb-card:hover{background:rgba(59,111,212,.06)}
.fb-card .l1{display:flex;gap:.35rem;align-items:center;white-space:nowrap;overflow:hidden}
.fb-card .l1 img{flex:0 0 auto}
.fb-card .who{font-weight:600;overflow:hidden;text-overflow:ellipsis}
.fb-card .role{color:var(--dim,#666);font-size:.8em}
.fb-card .l2{font-size:.8em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:.1rem}
.fb-card .l2.dim{color:var(--dim,#666);opacity:.75}
.fb-card .l3{margin-top:.15rem}
.fb-chip{font-size:.72em;border:1px solid var(--line,#e3e3e3);border-radius:99px;padding:0 .4rem;color:var(--dim,#666);white-space:nowrap}
.fb-card .live{margin-left:auto;font-size:.64em;font-weight:700;color:#fff;background:#27ae60;border-radius:4px;padding:0 .3rem;animation:fbpulse 1.6s ease-in-out infinite}
@keyframes fbpulse{0%,100%{opacity:1}50%{opacity:.35}}
.fb-card.vacant{border-style:dashed;background:transparent;color:var(--dim,#666)}
.fb-card.temp{border-style:dotted;border-left-style:solid}
.fb-card.focus{outline:2px solid var(--accent,#3b6fd4);outline-offset:1px}
.fb-card.dimmed{opacity:.3}
.fb-card.ln-open{border-left-color:#2ecc71}
.fb-card.ln-gate{border-left-color:#e67e22}
.fb-card.ln-done{border-left-color:#bbb}
.fb-card.ln-bad{border-left:4px dashed #c0392b}
.fb-card.ln-ext{border-left:4px dashed #8e44ad}
.fb-whead{display:flex;flex-wrap:wrap;gap:.45rem;align-items:center;margin:.1rem 0 .35rem}
.fb-whead b{font-size:1.05em}
.fb-drawer{margin:.2rem 0 .5rem;border:1px solid var(--line,#e3e3e3);border-radius:8px;padding:.2rem .5rem}
.fb-drawer>summary{cursor:pointer;font-size:.85em;color:var(--dim,#666)}
.fb-cols{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.5rem}
@media(max-width:1000px){.fb-cols{grid-template-columns:1fr}}
.fb-col{border:1px solid var(--line,#e3e3e3);border-radius:8px;padding:.3rem .4rem;min-width:0}
.fb-col h4{margin:.1rem 0 .3rem;font-size:.88em}
.fb-col h4 small{color:var(--dim,#666);font-weight:400}
.fb-cur{padding:.3rem .4rem;border-left:3px solid var(--accent,#3b6fd4);background:rgba(59,111,212,.06);border-radius:4px;font-size:.85em;margin-bottom:.3rem}
.fb-jobbox{border:1px solid var(--accent,#3b6fd4);border-radius:8px;padding:.4rem .6rem;margin-bottom:.6rem}
@media(max-width:700px){.fb-org-pane{height:auto !important;max-height:70vh}.fb-right{gap:.6rem}.fb-hsplit{display:none}}
"""


_FBOT_BOARD_JS = r"""
(function(){
  const Q = window.__fbQuery || "";
  const el = id => document.getElementById(id);
  const esc = s => String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const ACTIVE = new Set(["working","waiting_input","waiting_child","checkin"]);
  const STATE_KEYS = ["working","waiting_input","waiting_child","checkin","checkout"];   // Issue571 — 상태 배지·목록이 같은 키·같은 순서
  const state = { data:null, mode:"org", sel:null, selMember:null, selJob:null, pendBot:null, focus:null, period:"3d", drawer:false, activeOnly:true, problemOnly:false, open:{}, fold:{}, _selKey:undefined, hManual:false, seenTs:+(localStorage.getItem("fb-seen-ts")||0) };
  // Issue529 — 접힘 상태 영속(다른 hub 페이지 Issue160 과 같은 localStorage 원리). 새로고침·재진입 뒤에도 유지.
  //   대상: 트리 details(open) · 상세 drawer · 알림 스트림 · 휴면 보기. state.fold(Issue527)는 「현재 선택 동안만」이라 제외.
  const FOLD_KEY="fb-fold-state";
  try{ const v=JSON.parse(localStorage.getItem(FOLD_KEY)||"{}"); if(v.open&&typeof v.open==="object") state.open=v.open;
    state.drawer=!!v.drawer; state.showDormant=!!v.dormant; state.streamOpen=v.stream!==false;
    state._storedActive=(typeof v.activeOnly==="boolean")?v.activeOnly:null; }catch(e){ state.streamOpen=true; }
  function saveFold(){ try{ localStorage.setItem(FOLD_KEY, JSON.stringify({open:state.open, drawer:state.drawer, dormant:!!state.showDormant, stream:state.streamOpen!==false, activeOnly:state._storedActive})); }catch(e){} }
  // 「활성만|전체」 초기값 — 해시 all= 이 있으면 그것(공유 링크), 없으면 이 브라우저의 이전 선택, 둘 다 없으면 활성만. 순수 함수(테스트 대상)
  function initActiveOnly(hashAll, stored){ if(hashAll!=null) return hashAll!=="1"; return stored==null?true:!!stored; }
  function readHash(){ const h=new URLSearchParams(location.hash.replace(/^#/,""));
    state.mode = h.get("mode")==="task"?"task":"org";
    state.activeOnly = initActiveOnly(h.get("all"), state._storedActive); state.problemOnly = h.get("problem")==="1";
    state.sel = h.get("sel")||null; state.selMember = h.get("mem")||null; state.selJob = h.get("job")||null;
    // prj1#Issue505 — hub 봇 카드는 자리 주소(addr)를 모른다(카드 payload 에 없다). 봇 id 로
    //   들어오게 두고 해석은 명부를 쥔 이쪽에서 한다 → resolvePendingBot().
    state.pendBot = h.get("bot")||null;
    // Issue523 — 조직도 포커스 봇·기간(open|3d|all). `#bot=` 딥링크는 focus 로도 해석한다(resolvePendingBot)
    state.focus = h.get("focus")||null; const p=h.get("period"); state.period = (p==="open"||p==="all")?p:"3d"; }
  function writeHash(){ const h=new URLSearchParams();
    if(state.mode==="task") h.set("mode","task");
    if(!state.activeOnly) h.set("all","1"); if(state.problemOnly) h.set("problem","1");
    if(state.sel) h.set("sel",state.sel); if(state.selMember) h.set("mem",state.selMember); if(state.selJob) h.set("job",state.selJob);
    if(state.focus) h.set("focus",state.focus); if(state.period!=="3d") h.set("period",state.period);
    const v="#"+h.toString(); if(location.hash!==v) history.replaceState(null,"",v||location.pathname+location.search); }
  function ago(ts){ if(!ts) return ""; const d=Math.max(0,Math.floor(Date.now()/1000-ts));
    if(d<60) return d+"초 전"; if(d<3600) return Math.floor(d/60)+"분 전"; if(d<86400) return Math.floor(d/3600)+"시간 전"; return Math.floor(d/86400)+"일 전"; }
  // Issue571 — 요약 바 HTML. 배지는 **전부** 목록으로 이어진다(숫자만 보이는 배지 금지 — 인박스·미종결만 되던 것을 일반화).
  //   미종결 → 상단 배너로 스크롤(prj1#Issue557), 나머지 → 공용 패널(chipRows). 순수 함수(테스트 대상)
  function summaryHtml(s, L, chip){ const E=(L.emoji||{}), N=(L.state||{});
    const go=(k,txt,cls,tip)=>`<button class="fb-badge fb-go${cls||""}${chip===k?" on":""}" data-go="${k}" title="${esc(tip)}">${txt}</button>`;
    const parts=STATE_KEYS.map(k=>go(k,`${esc(E[k]||"")} ${esc(N[k]||k)} ${s[k]||0}`,"",`${N[k]||k} 봇 목록 펼치기`));
    parts.push(go("open_dispatch",`열린 배분 ${s.open_dispatch||0}`,"","미종결 배분 목록 펼치기 (오래 기다린 순)"));
    if(s.spawning) parts.push(go("spawning",`🚀 스폰 대기 ${s.spawning}`,"","배분 직후 워커 기동 대기 목록"));
    if(s.waiting_child_dispatch) parts.push(go("waiting_child_dispatch",`🔵 하위 진행 중 ${s.waiting_child_dispatch}`,"","하위 진행 중 = 팀장이 맡긴 일을 하위 봇이 하는 동안 기다리는 배분 — 정상, 종결 대상 아님"));
    if(s.unsettled) parts.push(go("unsettled",`미종결 ${s.unsettled}`," warn","미종결 원장 목록으로 이동"));
    parts.push(go("inbox",`인박스 ${s.inbox_open||0}`,(s.inbox_open||0)?" warn":"","사람·다른 봇이 매니저에게 보낸 요청 중 아직 처리 안 된 것 — 눌러서 목록 보기"));
    parts.push(go("deadlocks",`교착 ${s.deadlocks||0}`,(s.deadlocks||0)?" bad":"","교착 = 스스로 풀리지 않는 막힘(받을 봇이 명부에 없음 · 서로 기다리는 순환) — 눌러서 목록 보기"));
    parts.push(go("seats",`자리 ${s.seats||0}·공석 ${s.vacant||0}`,"","자리 = 조직도의 정해진 직책 · 공석 = 맡은 봇이 없는 자리 — 눌러서 목록 보기"));
    return parts.join(" "); }
  function summary(){ const s=state.data.summary||{};
    // 같은 내용이면 버튼을 교체하지 않는다 — 폴링·SSE 마다 갈아 끼우면 누르는 순간 요소가 바뀐다(prj1#Issue557 실측 5초 1회)
    const html=summaryHtml(s, state.data.labels||{}, state.chip); if(state._sumHtml!==html){ el("fb-summary").innerHTML=html; state._sumHtml=html; }
    chipPanel();
    el("fb-seg-all").querySelectorAll("button").forEach(x=>x.classList.toggle("on", (x.dataset.all==="0")===state.activeOnly));
    el("fb-toggle-problem").className="fb-btn"+(state.problemOnly?" on":"");
    el("fb-mode-org").className="fb-mode"+(state.mode==="org"?" on":""); el("fb-mode-task").className="fb-mode"+(state.mode==="task"?" on":""); }
  // Issue571 — 배지 → 목록 행. **행 수 = 배지 수**: 서버 summary 가 세는 필드를 같은 기준으로 거른다(재판정 없음).
  //   상태 5종 = bots[*].state · 열린 배분 = dispatch[open] · 교착 = ⛔ hard(명부에 없음 + 순환, prj3#Issue502)
  //   · 스폰 대기 = deadlocks.spawning · 자리 = 공석 · 인박스 = payload.inbox(prj1#Issue557 — 수와 같은 쿼리의 행).
  //   행 = {kind, sign, bot, job, addr, label, sub, meta, ts, grp, bad} — bot 은 명부에 있는 봇만(클릭 착지 대상). 순수 함수(테스트 대상)
  function chipRows(d, key){ const bots=d.bots||{}, T=b=>(bots[b]||{}).title||b||"?";
    const seats=(d.scopes||[]).flatMap(sc=>(sc.depts||[]).flatMap(dp=>(dp.seats||[]).map(st=>Object.assign({scope:sc.prj==null?"본사":"prj"+sc.prj+" · "+sc.title, dept:dp.label}, st))));
    const addrOf=b=>{ const st=b&&seats.find(x=>x.bot_id===b); return st?st.addr:""; };
    // 배분 행의 착지 = 받은 봇. 받은 봇이 명부에 없으면(⛔ 고아) 배분한 봇으로 — 없는 봇에 포커스하면 조직도가 빈다
    const edge=(e,sign,why)=>{ const b=bots[e.dst]?e.dst:(bots[e.src]?e.src:"");
      return {kind:"dispatch", sign, bot:b, job:e.job_id||"", addr:addrOf(b), label:T(e.src)+" → "+T(e.dst), sub:e.issue||"", meta:why||e.role||"", ts:+e.ts||0}; };
    if(STATE_KEYS.includes(key)) return Object.values(bots).filter(b=>b.state===key)
      .sort((a,b)=>(b.last_active_at||0)-(a.last_active_at||0)||String(a.title).localeCompare(String(b.title)))
      .map(b=>({kind:"bot", sign:"", st:b.state, bot:b.bot_id, job:"", addr:addrOf(b.bot_id), label:b.title||b.bot_id,
                sub:b.current_task||b.last_task||"", meta:[b.role, b.prj!=null&&b.prj!==""?"prj"+b.prj:""].filter(Boolean).join(" · "), ts:b.last_active_at||0}));
    if(key==="open_dispatch") return (d.dispatch||[]).filter(e=>e.status==="open").sort((a,b)=>a.ts-b.ts).map(e=>edge(e,"⏳"));
    const dl=d.deadlocks||{};
    if(key==="deadlocks") return (dl.orphaned||[]).filter(e=>e.why==="명부에 없음").map(e=>Object.assign(edge(e,"⛔","명부에 없음"),{bad:true}))
      .concat((dl.cycles||[]).map(c=>{ const b=c.find(x=>bots[x])||"";
        return {kind:"cycle", sign:"⟳", bot:b, job:"", addr:addrOf(b), label:c.map(T).join(" → "), sub:"", meta:"순환 대기", ts:0, bad:true}; }));
    if(key==="spawning") return (dl.spawning||[]).map(e=>Object.assign(edge(e,"🚀","스폰 대기"),{ts:+(e.since||e.ts)||0}));
    if(key==="waiting_child_dispatch") return (dl.waiting_child||[]).map(e=>edge(e,"🔵","하위 진행 중"));
    if(key==="seats") return seats.filter(st=>st.vacant).map(st=>({kind:"seat", sign:"▢", bot:"", job:"", addr:st.addr, label:st.addr,
                sub:"", meta:[st.role, st.dept].filter(Boolean).join(" · "), ts:0, grp:st.scope}));
    if(key==="inbox") return (d.inbox||[]).map(x=>({kind:"request", sign:"✉", bot:bots[x.owner]?x.owner:"", job:x.id||"", addr:addrOf(x.owner),
                label:String(x.from||"?").slice(0,24), sub:x.body||"", meta:x.escalated?"에스컬":"", ts:x.ts||0, grp:x.owner_title||x.owner, bad:!!x.escalated}));
    return []; }
  const CHIP_TITLE={open_dispatch:"⏳ 열린 배분", deadlocks:"⛔ 교착", spawning:"🚀 스폰 대기", waiting_child_dispatch:"🔵 하위 진행 중", seats:"▢ 공석 자리", inbox:"✉ 인박스 — 매니저별 미처리 요청"};
  const CHIP_NOTE={
    inbox:'처리: 매니저가 결속돼 있으면 다음 턴에 뜨고, 퇴근이면 요청 도착 시 자동 기상한다(prj3#Issue734). 수동 조회 <code>fbot-inbox.py pending --bot-id &lt;봇&gt;</code>',
    deadlocks:'⛔ = 스스로 안 풀리는 것(명부에 없는 대상 · 순환 대기). 대상 퇴근·정체는 「미종결」 로 따로 센다(prj3#Issue502).',
    spawning:'배분 직후 워커가 뜨는 중 — 유예가 지나도 퇴근이면 「미종결」 로 옮겨 간다(prj3#Issue573).'};
  // 공용 목록 패널 — 한 번에 한 배지만 펼친다(배지마다 패널을 두면 여러 개가 쌓여 바가 밀린다). 항목 클릭 = 조직도 착지
  const FB_LIST_CAP=15;   // Issue616_5
  function chipPanel(){ const box=el("fb-chip-panel"); if(!box) return; const k=state.chip;
    box.hidden=!k; if(!k){ box._html=""; return; }
    const L=state.data.labels||{}, rows=chipRows(state.data,k);
    const title=STATE_KEYS.includes(k)?((L.emoji||{})[k]||"")+" "+((L.state||{})[k]||k):(CHIP_TITLE[k]||k);
    let h=`<div class="fb-chip-h"><b>${esc(title)}</b> <small>${rows.length}건</small><button class="fb-btn fb-chip-x" title="접기">✕</button></div>`;
    if(!rows.length) h+='<div class="fb-empty">해당 없음</div>';
    else { const by=new Map(); rows.forEach(r=>{ const g=r.grp||""; if(!by.has(g)) by.set(g,[]); by.get(g).push(r); });
      // Issue616_5: 긴 목록이 페이지를 7,700px 로 늘렸다 — 그룹당 FB_LIST_CAP 건만 먼저 보이고 «더 보기» 로 연다
      for(const [g,xsAll] of by){ if(g) h+=`<div class="fb-memgrp">${esc(g)} <small>${xsAll.length}건</small></div>`;
        const xs=state.chipMore?xsAll:xsAll.slice(0,FB_LIST_CAP);
        h+='<ul class="fb-list">'+xs.map(r=>`<li class="${r.bad?"problem":""}${r.bot&&r.bot===state.focus?" sel":""}" data-kind="${esc(r.kind)}" data-bot="${esc(r.bot)}" data-job="${esc(r.job)}" data-addr="${esc(r.addr)}" title="${esc(r.sub||r.label)}">`
          +(r.kind==="bot"?`<span class="fb-dot ${esc(r.st)}"></span>`:`<span class="sign">${r.sign}</span>`)+` ${esc(r.label)}`
          +(r.meta?` <span class="meta">${esc(r.meta)}</span>`:"")+(r.ts?` <span class="meta">${esc(ago(r.ts))}</span>`:"")
          +(r.sub?`<span class="meta">${esc(String(r.sub).slice(0,90))}</span>`:"")+`</li>`).join("")+'</ul>'
          +(xsAll.length>xs.length?`<button class="fb-btn fb-more" title="나머지 ${xsAll.length-xs.length}건 펼치기">더 보기 (${xsAll.length-xs.length})</button>`:""); } }
    if(CHIP_NOTE[k]) h+=`<div class="fb-empty">${CHIP_NOTE[k]}</div>`;
    if(box._html!==h){ box.innerHTML=h; box._html=h; } }
  function botUnread(b){ const tl=(state.data.timeline||{})[b]||[]; return tl.some(j=>{const e=state.data.jobs[j]; return e && e.kind==="event" && e.ts>state.seenTs;}); }
  function seatRow(st){ const b=st.bot_id?state.data.bots[st.bot_id]:null; const stt=b?b.state:"vacant";
    const hide=!vis(st);
    const pill=b&&(b.inbox_open||b.escalated)?`<span class="pill">${b.inbox_open}</span>`:"";
    const ur=b&&botUnread(st.bot_id)?`<span class="unread"></span>`:"";
    return `<div class="fb-seat${hide?" hidden":""}${state.sel===st.addr?" sel":""}" data-addr="${esc(st.addr)}" data-bot="${esc(st.bot_id||"")}" title="${esc(st.addr)}${st.reports_to?" · 보고 "+esc(st.reports_to):""}"><span class="fb-dot ${stt}"></span><span class="who">${esc(b?b.title:"▢ 공석")}</span><span class="role">${esc(st.role)}</span>${pill}${ur}<span class="ago">${b?esc(ago(b.last_active_at)):""}</span></div>`; }
  function orgTree(){ const d=state.data; if(!d.org_available){el("fb-tree").innerHTML=`<div class="fb-empty">조직 선언이 없습니다 — ${esc(d.org_reason||"")}</div>`;return;}
    const act=ss=>ss.filter(st=>{const b=st.bot_id?d.bots[st.bot_id]:null; return b&&ACTIVE.has(b.state);}).length;
    // prj3#Issue604 — 보드 트리도 **활성/대기 두 그룹**으로 가른다. 조직 탭(Issue597)에만 넣었더니
    //   정작 상시 보는 보드에서는 "지금 일하는 프로젝트" 가 20개 목록에 묻혔다(사용자 실측 2026-09-09).
    //   판정·정렬 규칙은 조직 탭과 동일 — 같은 조직을 화면마다 다르게 말하지 않는다.
    const grp={act:[],idle:[]};
    // prj3#Issue689 — 그래프 탭처럼 **구성 중인 팀만** 그린다. 구성 = 재직 팀장 ∧ 최근 3일 활동 ∧ 해산 후 배분
    //   (판정은 prj3 fbot-org.py team_formed). 나머지는 맨 아래 「휴면」 한 줄로 접는다 — 숨기되 세어는 둔다
    const dormant=d.scopes.filter(sc=>sc.prj!=null&&sc.formed===false);
    const ts=treeScopes(d.scopes.filter(sc=>sc.prj==null||sc.formed!==false), state.activeOnly, sc=>laneModel(sc).active, selScopeKey());
    for(const sc of ts.shown){ const key="s:"+(sc.prj==null?"hq":sc.prj); let inner=""; const allSeats=sc.depts.flatMap(x=>x.seats);
      const nAct=act(allSeats); const isAct=nAct>0;
      const open=state.open[key]??(sc.prj==null||isAct);   // 활성 스코프는 펼친다(올려도 접혀 있으면 의미가 반감)
      for(const dp of sc.depts){ if(state.activeOnly && !dp.seats.some(vis)) continue; const dkey=key+"/"+dp.id; const dopen=state.open[dkey]??true; const av=act(dp.seats);
        inner+=`<details data-k="${esc(dkey)}"${dopen?" open":""}><summary data-sel="dept:${esc(sc.prj==null?"hq":sc.prj)}/${esc(dp.id)}">${esc(dp.label)}<small>${state.activeOnly?"활성 "+av+"·":""}${dp.seats.length}석</small></summary>${dp.seats.map(seatRow).join("")||'<div class="fb-empty" style="padding-left:1.2rem">활성 자리 없음 — 부서명을 눌러 전체 보기</div>'}</details>`; }
      grp[isAct?"act":"idle"].push(`<details class="fb-scope ${isAct?"act":"idle"}" data-k="${esc(key)}"${open?" open":""}><summary data-sel="scope:${esc(sc.prj==null?"hq":sc.prj)}">${esc(sc.prj==null?"본사":"prj"+sc.prj+" · "+sc.title)}<small>${state.activeOnly?"활성 "+nAct+"·":""}${sc.seats}석</small>${sc.prj!=null?`<button class="fb-disband" data-prj="${esc(sc.prj)}" title="팀 해산 — 팀장·자리는 그대로, 이 prj 로 배분이 오면 다시 구성된다">해산</button>`:""}</summary>${inner}</details>`); }
    let h="";
    if(grp.act.length) h+=`<div class="fb-grp act"><h4>● 활성 <span>${grp.act.length}</span></h4>${grp.act.join("")}</div>`;
    if(grp.idle.length) h+=`<div class="fb-grp idle"><h4>○ 구성 중 <span>${grp.idle.length}</span></h4>${grp.idle.join("")}</div>`;
    if(ts.hidden) h+=`<div class="fb-foot">대기 팀 ${ts.hidden}개 숨김 — 위 「전체」로 모두 보기</div>`;
    if(dormant.length){ const op=!!state.showDormant;
      h+=`<div class="fb-grp dormant"><h4 class="fb-dormant-t" data-toggle-dormant title="최근 3일 활동 없음 · 해산됨 · 재직 팀장 없음 — 이 prj 로 배분이 오면 다시 구성된다">◌ 휴면 <span>${dormant.length}</span> <small>${op?"접기":"보기"}</small></h4>`
        +(op?dormant.map(sc=>`<div class="fb-dormant-row" data-sel="scope:${esc(sc.prj)}" title="${esc(sc.formed_reason||"")}">prj${esc(sc.prj)} · ${esc(sc.title)} <small>${esc(sc.formed_reason||"")}</small>${sc.disbanded_at?`<button class="fb-disband" data-prj="${esc(sc.prj)}" data-undo="1" title="해산 취소 — 3일 조건으로 다시 판정">복원</button>`:""}</div>`).join(""):"")+`</div>`; }
    el("fb-tree").innerHTML=h; bindTree();
    el("fb-tree").querySelectorAll(".fb-disband").forEach(b=>b.addEventListener("click",ev=>{ ev.preventDefault(); ev.stopPropagation(); disbandTeam(b.dataset.prj, !!b.dataset.undo); }));
    const dt=el("fb-tree").querySelector("[data-toggle-dormant]"); if(dt) dt.addEventListener("click",()=>{ state.showDormant=!state.showDormant; saveFold(); orgTree(); }); }
  // prj3#Issue689 — 사용자 해산 버튼. hub 는 판정·기록을 하지 않고 fbot-org.py disband 를 부르기만 한다(서버)
  async function disbandTeam(prj, undo){
    const msg=undo?`prj${prj} 해산을 취소합니까?\n최근 3일 활동 기준으로 다시 판정합니다.`
                  :`prj${prj} 팀을 해산합니까?\n팀장·자리는 그대로 두고 보드에서만 내립니다.\n이 prj 로 배분이 오면 다시 구성됩니다.`;
    if(!confirm(msg)) return;
    try{ const r=await fetch("/fbot-org-disband",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({prj:+prj,undo:!!undo})});
      const j=await r.json().catch(()=>({})); if(!r.ok||!j.ok){ alert("해산 실패: "+(j.error||r.status)); return; } await load(); }
    catch(e){ alert("해산 실패: "+e); } }
  function taskTree(){ const d=state.data; const edges=Object.values(d.jobs).filter(e=>e.kind==="dispatch"&&(e.status==="open"||e.recent));
    if(!edges.length){el("fb-tree").innerHTML='<div class="fb-empty">최근 배분이 없습니다</div>';return;}
    const ids=new Set(edges.map(e=>e.id)); const byPrj={};
    for(const e of edges){ const dst=d.bots[e.dst]||{}; const prj=dst.prj!=null?("prj"+dst.prj):"전역"; (byPrj[prj]=byPrj[prj]||[]).push(e); }
    const kids=id=>edges.filter(e=>e.parent===id).sort((a,b)=>a.ts-b.ts);
    const nm=b=>esc((d.bots[b]||{}).title||b);
    const row=(e,c)=>`<div class="fb-seat${c?" child":""}${state.selJob===e.id?" sel":""}" data-job="${esc(e.id)}" title="${esc(e.issue)}"><span class="fb-dot ${(d.bots[e.dst]||{}).state||"checkout"}"></span><span class="who">${e.problem?"⚠ ":""}${esc(e.sign)} ${esc((e.issue||"").slice(0,32))}</span><span class="role">→ ${nm(e.dst)}</span><span class="ago">${esc(ago(e.ts))}</span></div>`;
    let h=""; for(const prj of Object.keys(byPrj).sort()){ const roots=byPrj[prj].filter(e=>!e.parent||!ids.has(e.parent)).sort((a,b)=>b.ts-a.ts); const key="t:"+prj;
      let inner=""; for(const r of roots){ inner+=row(r,false); for(const k of kids(r.id)) inner+=row(k,true); }
      h+=`<details data-k="${esc(key)}"${(state.open[key]??true)?" open":""}><summary>${esc(prj)}<small>${byPrj[prj].length}배분</small></summary>${inner}</details>`; }
    el("fb-tree").innerHTML=h; bindTree(); }
  function bindTree(){ el("fb-tree").querySelectorAll("details").forEach(x=>x.addEventListener("toggle",()=>{state.open[x.dataset.k]=x.open; saveFold();}));
    el("fb-tree").querySelectorAll("summary[data-sel]").forEach(x=>x.addEventListener("click",()=>{ state.sel=x.dataset.sel; state.selJob=null; state.focus=null; writeHash(); org(); work(); }));
    el("fb-tree").querySelectorAll(".fb-seat").forEach(x=>x.addEventListener("click",()=>{ if(x.dataset.job){state.selJob=x.dataset.job;state.sel=null;}else{state.sel=x.dataset.addr;state.selJob=null;state.focus=null;} writeHash(); render(); }));
    const selEl=state.sel?el("fb-tree").querySelector('.fb-seat[data-addr="'+CSS.escape(state.sel)+'"]'):null;
    if(selEl){let p=selEl.parentElement;while(p&&p.id!=="fb-tree"){if(p.tagName==="DETAILS"){p.open=true;}p=p.parentElement;}selEl.scrollIntoView({block:"nearest"});} }
  function tree(){ state.mode==="task"?taskTree():orgTree(); }
  const EVICON={checkin:"⏻",checkout:"⏾",dispatch:"→",assigned:"←",done:"✓",request:"✉",escalate:"⚠",evict:"⇄"};
  function timelineHtml(b){ const d=state.data; const tl=(d.timeline||{})[b]||[];
    if(!tl.length) return '<div class="fb-empty">기록 없음</div>';
    return `<ul class="fb-tl">`+tl.slice(0,20).map(j=>{const e=d.jobs[j]; if(!e) return ""; const ic=e.kind==="event"?(EVICON[(e.payload||{}).type]||e.payload&&(e.payload.type||"").split(":")[0]&&"•"||"•"):(e.sign||"·");
      // Issue575 — 관리직은 몸체가 여럿일 수 있다(prj3#Issue757 T15) — 어느 몸체가 한 일인지 세션 앞 8자 표지
      const bs=(d.bots[b]||{}).nonexec&&(e.payload||{}).by_session?`<span class="fb-body" title="몸체 ${esc((e.payload||{}).by_flow||"")}">${esc(e.payload.by_session.slice(0,8))}</span> `:"";
      return `<li><span class="k">${esc(ic)}</span><span>${bs}${esc((e.issue||e.kind).slice(0,54))}</span><span class="t">${esc(ago(e.ts))}</span></li>`;}).join("")+`</ul>`; }
  // Issue570 — 사람 결정 대기: 이 봇이 올려 두고 답을 기다리는 mq [컨펌](source=<bot_id>@). 드로어 밖에 둔다 —
  //   접힌 곳에 두면 「멈춰 있다」 는 사실만 보이고 답할 자리는 안 보인다. 버튼·문구는 /mq 행과 같게(같은 일을 다르게 부르지 않는다),
  //   처리는 /mq 와 같은 /mq-ack 계약이다 — 여기서 큐를 고치지 않는다(전이 소유는 tick 하나).
  const mqDocUrl=id=>"/mq-doc?id="+encodeURIComponent(id);
  const DECIDE=[["start","▶ 진행","지금 착수 — 세션 넛지에 작업 지시로 올린다(종결 아님)"],
                ["confirm","✓ 종결만(완료)","결정 Req 없는 레거시 항목 — 결정이 아니라 큐에서 닫기만 한다(confirmed)"],
                ["dismiss","✕ 종결만(취소)","결정 Req 없는 레거시 항목 — 결정이 아니라 큐에서 닫기만 한다(dismissed)"]];
  // Issue738_2 — 결정 Req(anchor prj<N>#Req<M>)가 걸린 [컨펌]은 [진행]이 아니라 결정 버튼(/mq 와 같은 POST /mq-decide).
  //   anchor 없는 레거시 [컨펌]은 종전 버튼 그대로.
  const isReqDec=x=>/^prj[0-9A-Za-z]+#Req\d+$/.test(String(x.anchor||""))&&["due","pending","in_progress"].includes(x.status||"");
  const decBtns=x=>{ const n=(x.options||[]).length;
    return (n?`<button class="fb-btn fb-decx" data-mq="${esc(x.id)}" data-dec="pick" title="선택지 중 하나로 결정 — Req ✅ 기록·요청자에게 회신(실행은 하지 않는다)">🙋 결정</button>`
      :`<button class="fb-btn fb-decx" data-mq="${esc(x.id)}" data-dec="approve" title="승인 — 결정 Req ✅ 기록 뒤 대상 prj 에서 실행한다(기록 → 착수 → 기동 순서)">✓ 승인</button>`)
      +` <button class="fb-btn fb-decx danger" data-mq="${esc(x.id)}" data-dec="reject" title="거부 — 결정 Req 🚫 반려 · 무실행">✕ 거부</button>`; };
  // Issue749 — 카드는 제목 우선 + 본문 접기(기본 접힘) + 표시 상한(200자 초과분은 «더보기»). 서버가 title·body 를 가른다
  //   (title 필드가 없으면 message 첫 줄). 전문은 📄 문서. 구서버(title 없음)면 message 첫 줄로 폴백.
  const DBODY_MAX=200;
  // 구서버·title 빈 값 폴백: 첫 줄에서 [컨펌]·[H:..] 꼬리표를 뗀 것이 제목(서버 _fbot_decision_head 와 같은 규칙)
  const stripTags=t=>String(t||"").replace(/^(\s*\[(?:컨펌|H:[^\]]*)\])+/,"").trim();
  const dmsgHtml=x=>{ const m=String(x.message||""); const lines=m.split("\n");
    const t=x.title?x.title:(stripTags(lines[0])||lines[0].trim());
    const b=x.body!==undefined&&x.body!==null?String(x.body):(x.title?m:lines.slice(1).join("\n").trim());
    if(!b) return `<div class="fb-dtitle">${esc(t)}</div>`;
    const more=b.slice(DBODY_MAX);
    return `<div class="fb-dtitle">${esc(t)}</div><details class="fb-dbody"><summary>본문 ${b.length}자</summary><div class="fb-dmsg">${esc(b.slice(0,DBODY_MAX))}`
      +(more?`<details class="fb-more"><summary>더보기 (+${more.length}자)</summary>${esc(more)}</details>`:"")+`</div></details>`; };
  // 결정 카드 한 행 — Req 걸린 항목은 결정 버튼, 레거시(anchor 없음·fbotreq-…)는 «종결만»
  function decRowHtml(x){ return isReqDec(x)?`<li class="fb-drow">${dmsgHtml(x)}<div class="fb-dacts">${decBtns(x)}`
      +(x.anchor?` <span class="fb-badge">⚓ ${esc(x.anchor)}</span>`:"")
      +` <a href="${mqDocUrl(x.id)}" target="_blank" rel="noopener">📄 문서</a> <span class="fb-dec-r fb-foot"></span></div></li>`
      :`<li class="fb-drow">${dmsgHtml(x)}<div class="fb-dacts"><span class="fb-foot" title="anchor 가 결정 Req(prj&lt;N&gt;#Req&lt;M&gt;)가 아닌 레거시 항목">결정 Req 없음 — 종결만 가능</span> `
      +DECIDE.filter(([a])=>!(a==="start"&&(x.status==="in_progress"||x.has_result)))   // /mq 와 같은 조건(Issue521)
        .map(([a,l,t])=>`<button class="fb-btn fb-dec${a==="dismiss"?" danger":""}" data-mq="${esc(x.id)}" data-act="${a}" title="${esc(t)}">${l}</button>`).join(" ")
      +` <a href="${mqDocUrl(x.id)}" target="_blank" rel="noopener">📄 문서</a>`
      +` <span class="fb-dec-r fb-foot">${x.status==="in_progress"?"진행 중 — 끝나면 ✓ 완료":""}</span></div></li>`; }
  function decideHtml(b){ const xs=b.decisions||[];
    const row=decRowHtml;
    // Issue738_1 — 사람 차례가 아닌 [컨펌](waiting). 판정은 prj3 aoa-mq-judge 가 한 값 그대로(wait_kind·wait_on) —
    //   «결정 N» 에 섞지 않고 무엇을 기다리는지만 보인다. 누를 버튼은 없다(이벤트·시각이 오면 다시 사람 차례가 된다).
    const ws=b.waits||[];
    const wrow=x=>{ const on=(x.wait_on||[]).map(o=>o&&o.topic?o.topic+(o.key?":"+o.key:""):"").filter(Boolean).join(", ");
      const rc=String(x.recheck_ts||"").replace("T"," ").slice(5,16);
      const why=x.wait_kind==="event"?`⏳ 이벤트 대기${on?": "+esc(on):""}`:`⏳ 시간 대기${rc?" · 재확인 "+esc(rc):""}`;
      return `<li class="fb-drow">${dmsgHtml(x)}<div class="fb-dacts"><span class="fb-foot">${why}</span>`
        +(x.anchor?` <span class="fb-badge">⚓ ${esc(x.anchor)}</span>`:"")+` <a href="${mqDocUrl(x.id)}" target="_blank" rel="noopener">📄 문서</a></div></li>`; };
    return `<div class="fb-act fb-decide${xs.length?" on":""}"><b>사람 결정 대기</b> <small>(이 봇이 올린 mq [컨펌] — 여기서 바로 답한다)</small>`
      +(xs.length?`<ul class="fb-dlist">${xs.map(row).join("")}</ul>`:`<div class="fb-foot">이 봇이 기다리는 사람 결정 없음</div>`)
      +((state.data&&state.data.summary&&state.data.summary.decision_basis==="legacy")?`<div class="fb-foot">⚠ 판정 함수(prj3 aoa-mq-judge)를 읽지 못해 종전 집계(큐의 [컨펌] 전체) — waiting 도 섞여 있을 수 있다</div>`:"")
      +(ws.length?`<div class="fb-foot" style="margin-top:.5rem"><b>기다리는 중</b> (사람 차례 아님 ${ws.length}건)</div><ul class="fb-dlist">${ws.map(wrow).join("")}</ul>`:"")+`</div>`; }
  // Issue561 — 질문 상향 중계(prj3#Issue749). 묻는 봇 카드 = «❓ 질문 대기» + 받는 쪽 안내, 받는 봇 카드 = 답변 폼.
  //   받는 봇이 보드에 없으면(answer_here — 의뢰 세션에 결속된 봇 없음·공용 확대) 묻는 봇 카드에서 답한다.
  //   답은 /fbot-inbox-reply → prj3 `fbot-inbox.py reply` 가 배분 재개·워커 재기동까지 한다(여기서 판정하지 않는다).
  function questionRow(q, answerable){
    const head=`<div class="fb-qbody">${esc(q.body)}</div><div class="fb-foot">${esc(q.asker_title)} → ${esc(q.to_title)}${q.task?" · "+esc(q.task):""}</div>`;
    if(!answerable) return `<li class="fb-qrow">${head}</li>`;
    return `<li class="fb-qrow">${head}<div class="fb-qacts">`
      +(q.options||[]).map(o=>`<button class="fb-btn fb-qopt" data-q="${esc(q.id)}" data-opt="${esc(o)}">${esc(o)}</button>`).join(" ")
      +`<textarea class="fb-qmsg" placeholder="직접 답하기"></textarea><button class="fb-btn fb-qsend" data-q="${esc(q.id)}">답하기</button> <span class="fb-q-r fb-foot"></span></div></li>`; }
  // Issue545 M4 — 봇 카드 «지시 중»: 이 봇이 낸 열린 배분. ⤷ 흐름 = 그 배분의 하위 체인(지도 탭 지시 선택) ·
  //   🗺 이슈맵 = 그 이슈 노드(`#issue=` 딥링크, prj3#Issue740) — 서버가 «열 수 있음»(issue_map, prj3#Issue818) 이라 한 배분만
  function directingHtml(b){ const xs=b.directing||[]; if(!xs.length) return "";
    return `<div class="fb-act fb-dir"><b>지시 중</b> <small>(이 봇이 낸 열린 배분 ${xs.length}건)</small><ul class="fb-qlist">`
      +xs.map(x=>{ const m=/(Issue\d+(?:_\d+)?)/.exec(x.issue||"");
        const im=(m&&x.issue_map)?` · <a href="/issue-map?cwd=${encodeURIComponent(x.cwd)}#issue=${encodeURIComponent(m[1])}" target="_blank" rel="noopener">🗺 이슈맵</a>`:"";
        return `<li class="fb-qrow">→ <b>${esc(x.to_title)}</b> · ${esc(x.issue||"(이슈 없음)")} <span class="fb-foot">${esc(ago(x.ts))}</span>`
          +` · <a href="/fbot-map?tab=map&job=${encodeURIComponent(x.job)}" target="_blank" rel="noopener">⤷ 흐름</a>${im}</li>`; }).join("")+`</ul></div>`; }
  function questionsHtml(b){ const out=b.asking||[], inn=b.questions||[]; let h="";
    if(out.length) h+=`<div class="fb-act fb-ask"><b>❓ 질문 대기</b> <small>(이 봇이 답을 기다린다 — 그 배분은 멈춰 있다)</small><ul class="fb-qlist">${out.map(q=>questionRow(q,!!q.answer_here)).join("")}</ul></div>`;
    if(inn.length) h+=`<div class="fb-act fb-ask"><b>받은 질문</b> <small>(답하면 묻던 봇이 이어서 한다)</small><ul class="fb-qlist">${inn.map(q=>questionRow(q,true)).join("")}</ul></div>`;
    return h; }
  // prj3#Issue583 — 자리/봇 카드 본문(클래스 기반, id 없음: 아코디언 다중 렌더 대비). 인라인·단독 공용.
  function seatCardInner(st){ const d=state.data; const b=st.bot_id?d.bots[st.bot_id]:null;
    if(!b) return `<dl><dt>role</dt><dd>${esc(st.role)}</dd><dt>보고</dt><dd>${esc(st.reports_to||"—")}</dd><dt>채우는 법</dt><dd><code>fbot-lead.py dispatch --role ${esc(st.role)} --cwd &lt;prj&gt;</code></dd></dl>`;
    // Issue572 — 사람의 지시는 총괄·팀장만 받는다(prj3#Issue757). 판정은 서버가 실은 `nonexec` 하나 — 역할 목록을 여기 두지 않는다
    const head=!!b.nonexec;
    return (b.current_task?`<div class="task">${esc(b.current_task)}</div>`:"")
      +`<dl><dt>자리</dt><dd>${esc(st.addr)}</dd><dt>등급·재직</dt><dd>${esc(b.grade||b.career)} · ${esc(b.employment||"—")}</dd><dt>세션</dt><dd>${b.session_id?esc(b.session_id.slice(0,8))+"…":"—"}</dd><dt>마지막 활동</dt><dd>${esc(ago(b.last_active_at))||"—"}</dd><dt>인박스</dt><dd>open ${b.inbox_open}${b.escalated?` · <span class="fb-badge warn">에스컬 ${b.escalated}</span>`:""}</dd></dl>`
      // Issue575 — 몸체 2개 이상이면 흐름·상태를 펼친다(1개는 «세션» 칸이 곧 그 몸체 — 종전 카드)
      +((b.bodies||[]).length>1?`<div class="fb-bodies"><b>몸체 ${b.bodies.length}</b> `+b.bodies.map(x=>`<span class="fb-body" title="세션 ${esc(x.session)}">${esc(x.flow||x.session)} · ${esc(x.state==="waiting_input"?"대기":"작업중")}</span>`).join(" ")+`</div>`:"")
      +questionsHtml(b)   // Issue561 — 멈춘 이유(질문)와 답할 자리를 카드 첫 화면에
      +directingHtml(b)   // Issue545 M4 — 이 봇이 누구에게 무엇을 시키고 있나
      +(head?`<div class="fb-act"><b>요청 보내기</b> <small>(인박스 · 결속 무관)</small><textarea class="fb-msg" placeholder="${esc(b.title)} 에게 보낼 요청"></textarea><button class="fb-btn fb-send" data-to="${esc(b.bot_id)}">보내기</button> <span class="fb-send-r fb-foot"></span></div>`
             :`<div class="fb-act"><b>요청은 팀장에게</b> <small>(사람의 지시는 총괄·팀장만 받는다)</small><div class="fb-foot">이 봇에게 시킬 일은 보고선 <code>${esc(st.reports_to||"—")}</code> 의 팀장 카드에서 요청한다 — 팀장이 배분한다</div></div>`)
      // Issue570 — 옛 이름 「승인 필요 액션」 은 *사람이 답할 목록* 으로 읽혔다. 이 칸은 사람이 **올리는** 요청이다
      +`<div class="fb-act"><b>관리 요청 올리기</b> <small>(→ mq [컨펌] · 사람 ACK 후 집행)</small><div>`
      +(head&&b.state==="checkout"?`<button class="fb-btn fb-mq" data-action="wake" data-bot="${esc(b.bot_id)}">재기동 요청(wake)</button> `:"")
      // Issue491 — 상비봇은 조직 골격이라 해고 대상이 아니다. CSS 로 숨기면 개발자도구로 눌리므로
      //   버튼을 **아예 만들지 않는다**. 대신 왜 없는지 1줄 — 없기만 하면 렌더 실패로 읽힌다.
      +(b.core?`<span class="fb-foot">상비 — 조직 골격이라 해고 대상이 아닙니다</span>`
              :`<button class="fb-btn fb-mq" data-action="terminate" data-bot="${esc(b.bot_id)}">해고 검토 요청</button>`)
      +` <span class="fb-mq-r fb-foot"></span></div></div>`
      +`<h4 style="margin:.5rem 0 .2rem">타임라인</h4>`+timelineHtml(b.bot_id); }
  // ── Issue523 — 2·3열 병합: 위 = 업무 배당 조직도(프로젝트 레인), 아래 = 포커스 봇의 작업 상세 ──
  //   분류(받은·하는·미룬·지시한)는 서버 `work` 한 곳에서 온다 — 카드 칩과 상세가 같은 목록을 읽는다.
  //   여기는 **보기(기간·범위)만** 정한다. 판정을 새로 만들지 않는다.
  const MGR = new Set(["chief","lead","hr"]);
  const LIVE = new Set(["open","blocked","logged","deferred"]);
  const WHY = {gate:["⏸","선행대기"], stale:["⌛","정체"], unaccepted:["📥","미수락"], deferred:["⏸","보류"], unconfirmed:["⛔","완료 미확인"]};
  const skOf = sc => sc.prj==null ? "hq" : String(sc.prj);
  function allSeats(){ return state.data.scopes.flatMap(s=>s.depts).flatMap(x=>x.seats); }
  function seatOf(bid){ return bid ? allSeats().find(x=>x.bot_id===bid) : null; }
  // 기간 — 열린만 = 미종결 · 최근 3일 = 서버 목록 그대로(미종결 + 최근 창) · 전체 = 원장 전수로 보충
  function inPeriod(j){ if(!j) return false; if(j.kind==="request") return j.status==="open";
    if(state.period==="open") return LIVE.has(j.status); if(state.period==="all") return true; return LIVE.has(j.status)||j.recent; }
  function wl(bid, key){ const d=state.data, b=d.bots[bid]; if(!b||!b.work) return [];
    const ids = key==="deferred" ? b.work.deferred.map(x=>x.id) : b.work[key].slice();
    if(state.period==="all" && (key==="received"||key==="directed")){ const have=new Set(ids);
      Object.values(d.jobs).filter(j=>j.kind==="dispatch" && !have.has(j.id) && (key==="received"?j.dst===bid:j.owner===bid))
        .sort((a,b)=>b.ts-a.ts).forEach(j=>ids.push(j.id)); }
    return ids.filter(id=>inPeriod(d.jobs[id])); }
  // 가지 = 자기 + 보고선 하위 자리의 봇 + 그들이 배분한 임시 워커(자리 없는 봇)
  function branchOf(bid){ const d=state.data, seats=allSeats(), out=new Set([bid]);
    const seated=new Set(seats.map(s=>s.bot_id).filter(Boolean)); const st=seatOf(bid); const q=st?[st.addr]:[];
    while(q.length){ const a=q.shift(); for(const s of seats) if(s.reports_to===a){ q.push(s.addr); if(s.bot_id) out.add(s.bot_id); } }
    for(const b of [...out]) for(const id of wl(b,"directed")){ const j=d.jobs[id]; if(j && !seated.has(j.dst) && d.bots[j.dst]) out.add(j.dst); }
    return out; }
  function chips(bid){ const d=state.data; let o=0,p=0,ok=0,x=0;
    for(const b of branchOf(bid)){ const bb=d.bots[b]; if(!bb||!bb.work) continue; o+=bb.work.doing.length; p+=bb.work.deferred.length;
      for(const id of wl(b,"received")){ const j=d.jobs[id]; if(!j||j.kind!=="dispatch") continue;
        if(j.status==="done") ok++; else if(j.status==="reaped"||j.status==="cancelled") x++; } }
    return `<span class="fb-chip" title="자기+하위가 받은 일 — 진행 · 미룸 · 완료 · 실패/회수 (기간 토글 반영)">⏳${o} · ⏸${p} · ✓${ok} · ✗${x}</span>`; }
  function lnClass(bid){ const d=state.data; let j=null;
    for(const e of Object.values(d.jobs)) if(e.kind==="dispatch" && e.dst===bid && (!j||e.ts>j.ts)) j=e;
    if(!j) return ""; if((d.bots[bid]||{}).role==="contractor") return " ln-ext";
    return {open:" ln-open",blocked:" ln-gate",deferred:" ln-gate",done:" ln-done",logged:" ln-done",reaped:" ln-bad",cancelled:" ln-bad"}[j.status]||""; }
  function focusBot(){ const d=state.data;
    if(state.focus && d.bots[state.focus]) return state.focus;
    if(state.sel && (state.sel.startsWith("scope:")||state.sel.startsWith("dept:"))){ const sk=state.sel.split(":")[1].split("/")[0];
      const sc=d.scopes.find(s=>skOf(s)===sk); if(sc){ const r=laneModel(sc).roots.find(s=>s.bot_id); if(r) return r.bot_id; } }
    if(state.sel){ const st=allSeats().find(x=>x.addr===state.sel); if(st) return st.bot_id||null; }
    const bs=Object.values(d.bots); const c=bs.find(b=>b.role==="chief"&&ACTIVE.has(b.state))||bs.find(b=>b.role==="chief");
    return c ? c.bot_id : null; }
  function laneModel(sc){ const d=state.data; const seats=sc.depts.flatMap(x=>x.seats); const addrs=new Set(seats.map(s=>s.addr));
    const roots=seats.filter(s=>!s.reports_to||!addrs.has(s.reports_to));
    const depth=s=>{ let n=0,c=s,g=0; while(c&&c.reports_to&&addrs.has(c.reports_to)&&g++<20){ n++; c=seats.find(x=>x.addr===c.reports_to); } return n; };
    const bots=seats.map(s=>s.bot_id).filter(Boolean); const seated=new Set(allSeats().map(s=>s.bot_id).filter(Boolean)); const temps=[];
    for(const b of bots) for(const id of wl(b,"directed")){ const j=d.jobs[id]; if(j && j.dst && !seated.has(j.dst) && d.bots[j.dst] && !temps.includes(j.dst)) temps.push(j.dst); }
    const active=bots.some(b=>ACTIVE.has((d.bots[b]||{}).state)) || temps.length>0 || bots.some(b=>wl(b,"received").length||wl(b,"directed").length);
    return {seats, roots, depth, bots, temps, active}; }
  // 보드 「활성만」 — 자리 카드 표시 판정 **단일 지점**(트리 seatRow·조직도 카드 공용). 순수 함수(테스트 대상).
  //   남기는 것 = 활성 봇 + 기간 안 일(받은·지시한)이 있는 봇 + keep(포커스 봇 — 딥링크로 온 퇴근 봇도 서야 한다).
  //   공석은 활성만에서 숨긴다(그래프 탭 _fbot_filter_active 와 같은 취지 — 끝난 것들의 무덤이 되지 않게).
  function seatVisible(st, bots, work, activeOnly, keep, selAddr){ if(!activeOnly) return true;
    if(selAddr && st && st.addr===selAddr) return true;   // 선택한 자리는 퇴근·공석이어도 선다(딥링크·새로고침 착지)
    const bid=st&&st.bot_id, b=bid?bots[bid]:null; if(!b) return false;
    return bid===keep || ACTIVE.has(b.state) || work(bid)>0; }
  // 트리 스코프(팀) 표시 판정 — 오른쪽 레인과 같은 활성 판정(laneModel.active)을 받는다. 본사·선택 팀은 항상 남긴다. 순수 함수(테스트 대상)
  function treeScopes(scopes, activeOnly, isActive, selSk){
    const shown=scopes.filter(s=>!activeOnly || s.prj==null || isActive(s) || String(s.prj)===selSk);
    return {shown, hidden:scopes.length-shown.length}; }
  // Issue538 — 조직도 레인 한정 **단일 지점**. 선택 팀 레인 + 협업 레인(기간 안 배분의 양 끝이 선택 팀과 그 팀에 걸침).
  //   본사(hq)는 레인이 아니라 협업 다리가 되지 않는다 — 나래가 두 팀에 각각 배분했다고 두 팀이 협업한 것은 아니다.
  //   selSk 가 없거나 hq 면 null(한정 없음). laneOf(bot)→레인 키 Set. 순수 함수(테스트 대상)
  function lanePick(lanes, selSk, laneOf, jobs){ if(!selSk||selSk==="hq") return null;
    const keep=new Set([selSk]);
    for(const j of jobs){ const a=laneOf(j.owner), b=laneOf(j.dst); if(!a||!b) continue;
      if(a.has(selSk)) b.forEach(k=>keep.add(k)); if(b.has(selSk)) a.forEach(k=>keep.add(k)); }
    return lanes.filter(s=>keep.has(String(s.prj))); }
  // 선택(scope·dept·자리 주소·봇 focus)이 가리키는 팀 키 — 선택 종류별로 갈라지지 않게 한 곳에서 수렴
  function laneKeyOf(){ const d=state.data, s=state.sel, bid=state.focus&&d.bots[state.focus]?state.focus:null;
    if(s && (s.startsWith("scope:")||s.startsWith("dept:"))) return s.split(":")[1].split("/")[0];
    const st=bid?seatOf(bid):null; if(st) return st.addr.split("/")[0];
    if(bid){ const sc=d.scopes.find(x=>laneModel(x).temps.includes(bid)); if(sc) return skOf(sc); }   // 자리 없는 임시 워커 → 배분한 팀
    return s ? s.split("/")[0] : null; }
  function laneOfMap(scopes){ const m={};
    for(const sc of scopes){ const lm=laneModel(sc), k=skOf(sc);
      for(const b of lm.bots.concat(lm.temps)) (m[b]=m[b]||new Set()).add(k); }
    return b=>m[b]||null; }
  function selScopeKey(){ if(state.sel) return state.sel.replace(/^(scope|dept):/,"").split("/")[0];
    const st=state.focus?seatOf(state.focus):null; return st?st.addr.split("/")[0]:null; }
  function vis(st){ return seatVisible(st, state.data.bots, b=>wl(b,"received").length+wl(b,"directed").length, state.activeOnly, state._focus||state.focus, state.sel); }
  function card(st, bid, extra){ const d=state.data; bid=bid||(st&&st.bot_id)||""; const b=bid?d.bots[bid]:null;
    if(!b) return `<div class="fb-card vacant${extra||""}" data-addr="${esc(st.addr)}" title="${esc(st.addr)} — 공석 · 채우는 법은 카드를 눌러 확인"><div class="l1"><span class="fb-dot vacant"></span><span class="who">▢ 공석</span><span class="role">${esc(st.role)}</span></div></div>`;
    const dim=state._branch && !state._branch.has(bid);
    const task=b.current_task?`<div class="l2" title="${esc(b.current_task)}">${esc(b.current_task)}</div>`:(b.last_task?`<div class="l2 dim" title="마지막: ${esc(b.last_task)}">${esc(b.last_task)}</div>`:"");
    return `<div class="fb-card${lnClass(bid)}${state._focus===bid?" focus":""}${dim?" dimmed":""}${extra||""}" data-focus="${esc(bid)}" title="${esc(st?st.addr:"임시 워커 — 자리 없이 배분받음")}">`
      +`<div class="l1"><span class="fb-dot ${esc(b.state)}"></span>${b.icon_uri?`<img src="${esc(b.icon_uri)}" width="16" height="16" alt="">`:""}<span class="who">${esc(b.title)}</span><span class="role">${esc(b.role)}</span>${b.state==="working"?'<span class="live">LIVE</span>':""}</div>`
      +task+`<div class="l3">${chips(bid)}</div></div>`; }
  // Issue527 — 블록 접기 공통. 수동 값(state.fold)은 현재 선택 동안만 유효, 없으면 자동 규칙(auto)
  function isOpen(k, auto){ return (k in state.fold) ? state.fold[k] : auto; }
  function foldBtn(k, open){ return `<span class="fb-fold" data-fold="${esc(k)}" data-open="${open?1:0}" title="${open?"접기":"펼치기"}">${open?"▾":"▸"}</span>`; }
  function foldSum(bots){ const d=state.data; let o=0,p=0,x=0;
    for(const b of bots){ const bb=d.bots[b]; if(!bb||!bb.work) continue; o+=bb.work.doing.length; p+=bb.work.deferred.length;
      for(const id of wl(b,"received")){ const j=d.jobs[id]; if(j&&j.kind==="dispatch"&&(j.status==="reaped"||j.status==="cancelled")) x++; } }
    return `<small title="봇 수 · 진행 · 미룸 · 실패/회수">· ${bots.length}명 · ⏳${o}/⏸${p}/✗${x}</small>`; }
  function laneHtml(sc, wide){ const m=laneModel(sc), sk=skOf(sc), lk="lane:"+sk, lo=isOpen(lk,true);
    const hiDept=state.sel&&state.sel.startsWith("dept:")?state.sel.split("/").slice(1).join("/"):null;
    const rootSet=new Set(m.roots.map(s=>s.addr));
    const nHid=m.seats.filter(s=>!vis(s)).length;
    let h=`<div class="fb-lane${wide?" wide":""}${m.active?" act":""}${lo?"":" folded"}"><div class="fb-lane-h" data-sel="scope:${esc(sk)}" title="${wide?"다시 누르면 전 레인":"이 레인만 넓게"}">${foldBtn(lk,lo)}${esc(sc.prj==null?"본사":"prj"+sc.prj+" · "+sc.title)} <small>${sc.seats}석${nHid?` · 숨김 ${nHid}`:""}</small>${lo?"":" "+foldSum(m.bots.concat(m.temps))}</div>`;
    if(!lo) return h+`</div>`;
    h+=m.roots.filter(vis).map(s=>card(s)).join("");
    let g=""; for(const dp of sc.depts){ const ss=dp.seats.filter(s=>!rootSet.has(s.addr)&&vis(s)); if(!ss.length) continue;
      const dk="dept:"+sk+"/"+dp.id, dO=isOpen(dk,true);
      g+=`<div class="fb-dept${hiDept===dp.id?" hi":""}"><div class="fb-dept-h" data-sel="dept:${esc(sk)}/${esc(dp.id)}">${foldBtn(dk,dO)}${esc(dp.label)} <small>${ss.length}</small>${dO?"":" "+foldSum(ss.map(s=>s.bot_id).filter(Boolean))}</div>`
        +(dO?ss.map(s=>`<div style="margin-left:${Math.max(0,m.depth(s)-1)*.8}rem">${card(s)}</div>`).join(""):"")+`</div>`; }
    if(g) h+=`<div class="fb-depts">${g}</div>`;
    if(m.temps.length){ const tk="temp:"+sk, tO=isOpen(tk,true);
      h+=`<div class="fb-dept temp"><div class="fb-dept-h">${foldBtn(tk,tO)}임시 워커 <small>${m.temps.length}</small>${tO?"":" "+foldSum(m.temps)}</div>${tO?m.temps.map(t=>card(null,t," temp")).join(""):""}</div>`; }
    return h+`</div>`; }
  // Issue525 — 본사 맥락 = 선택 없음 · scope:hq · dept:hq/… · hq/ 자리 · 본사 봇(자리 hq/…) focus
  function hqContext(){ const s=state.sel;
    if(state.focus && state.data.bots[state.focus]){ const st=seatOf(state.focus); if(st) return st.addr.startsWith("hq/");
      return state.data.scopes.filter(x=>x.prj==null).some(x=>laneModel(x).temps.includes(state.focus)); }   // 자리 없는 본사발 임시 워커
    if(!s) return true; return s==="scope:hq" || s.startsWith("dept:hq/") || s.startsWith("hq/"); }
  function org(){ const d=state.data, box=el("fb-org"); if(!box) return;
    el("fb-period").querySelectorAll("button").forEach(x=>x.classList.toggle("on", x.dataset.p===state.period));
    if(!d.org_available){ box.innerHTML=`<div class="fb-empty">조직 선언이 없습니다 — ${esc(d.org_reason||"")}</div>`; return; }
    state._focus=focusBot(); state._branch=(state.focus&&state._focus)?branchOf(state._focus):null;
    let laneSel=null; if(state.sel && (state.sel.startsWith("scope:")||state.sel.startsWith("dept:"))){ const sk=state.sel.split(":")[1].split("/")[0]; if(sk!=="hq") laneSel=sk; }
    // Issue525 → Issue527 — 자동 규칙: 본사 맥락이면 본사 펼침, 프로젝트 선택이면 본사 접힘(레인·부서는 펼침).
    //   선택(sel·focus)이 바뀌면 수동 접기/펼치기와 드래그 높이는 버리고 자동 규칙 + 높이 자동 맞춤으로 복귀
    const hqAuto=hqContext(), selKey=(state.sel||"")+"|"+(state.focus||"");
    if(state._selKey!==selKey){ const first=state._selKey===undefined; state._selKey=selKey; state.fold={}; state.hManual=false;
      if(!first){ const op=el("fb-org-pane"); if(op) op.scrollTop=0; } }
    let h=""; for(const sc of d.scopes.filter(s=>s.prj==null)){ const m=laneModel(sc), hk="hq:"+skOf(sc), ho=isOpen(hk,hqAuto);
      const nOpen=m.bots.reduce((a,b)=>a+wl(b,"directed").filter(id=>(d.jobs[id]||{}).status==="open").length,0);
      const lbl=`<span data-sel="scope:hq" title="본사 선택">★ 본사</span>`;
      if(!ho){ const ch=m.roots.map(s=>d.bots[s.bot_id]).find(b=>b&&b.role==="chief")||m.bots.map(b=>d.bots[b]).find(b=>b&&b.role==="chief");
        h+=`<div class="fb-top folded"><div class="fb-top-h">${foldBtn(hk,ho)}${lbl} `
          +(ch?`· ${esc(ch.title)} <span class="fb-dot ${esc(ch.state)}"></span>`:"")
          +` <small>· 총괄발 열린 배분 ${nOpen}</small> ${foldSum(m.bots.concat(m.temps))}</div></div>`; continue; }
      const cards=m.roots.filter(vis).map(s=>card(s)).concat(m.seats.filter(s=>!m.roots.includes(s)&&vis(s)).map(s=>card(s))).concat(m.temps.map(t=>card(null,t," temp")));
      const nHid=m.seats.filter(s=>!vis(s)).length;
      h+=`<div class="fb-top"><div class="fb-top-h">${foldBtn(hk,ho)}${lbl} <small>총괄발 열린 배분 ${nOpen}${nHid?` · 숨김 ${nHid}`:""}</small></div>${cards.join("")}</div>`; }
    const lanesAll=d.scopes.filter(s=>s.prj!=null), lanes=lanesAll.filter(s=>s.formed!==false); let shown, hidden=0;   // prj3#Issue689 — 구성 중 팀만
    // Issue538 — 자리·봇 선택도 scope 선택과 같은 한정을 받는다(종전: scope:/dept: 만 한정 → 팀장 클릭 시 전 레인)
    const pick=lanePick(lanesAll, laneKeyOf(), laneOfMap(lanesAll),
      Object.values(d.jobs).filter(j=>j.kind==="dispatch"&&inPeriod(j)));
    if(pick){ shown=pick; }
    else { shown=state.activeOnly?lanes.filter(s=>laneModel(s).active):lanes; hidden=lanes.length-shown.length; }
    h+=`<div class="fb-lanes">`+(shown.map(sc=>laneHtml(sc,!!pick&&shown.length===1)).join("")||'<div class="fb-empty">활성·배분 있는 프로젝트 레인이 없습니다 — 「전체」를 눌러 모두 보기</div>')+`</div>`;
    if(hidden) h+=`<div class="fb-foot">대기 레인 ${hidden}개 숨김 — 위 「전체」로 모두 보기</div>`;
    if(laneSel){ const sc=shown[0]; if(sc){ const ss=sc.depts.flatMap(x=>x.seats), occ=ss.filter(s=>s.bot_id).length;
      h+=`<div class="fb-foot">자리 ${ss.length} (점유 ${occ} · 공석 ${ss.length-occ}) · 레인 제목을 다시 누르면 전 레인</div>`; } }
    else if(pick){ const nc=shown.length-1;
      h+=`<div class="fb-foot">선택 팀만 표시${nc>0?` · 배분 왕래한 협업 레인 ${nc}`:""} · 왼쪽 「본사」를 누르면 전 레인</div>`; }
    box.innerHTML=h; if(!state.hManual) fitOrg(); }
  // Issue527 — 조직도 높이 = 내용 높이. 하한 8rem · 상한 = 뷰포트에서 작업 상세 10rem 확보(드래그 상한과 같은 계산 한 곳)
  function remPx(){ return parseFloat(getComputedStyle(document.documentElement).fontSize)||16; }
  //   top 은 문서 기준(rect.top+scrollY) — 뷰포트 기준이면 스크롤 위치에 따라 상한이 달라진다(실측: 스크롤 후 더블클릭 981px).
  //   drag=true(손으로 끌 때)는 조직도를 화면 맨 위로 올렸다고 보고 top 을 빼지 않는다 — 900px 뷰포트에서 자동 상한(207px)에 막혀 못 늘리는 것 방지(실측)
  function orgHmax(op, drag){ const hs=el("fb-hsplit"), r=remPx(), top=drag?0:op.getBoundingClientRect().top+window.scrollY;
    return Math.max(8*r, window.innerHeight-top-(hs?hs.offsetHeight:0)-10*r); }
  function fitOrg(){ const op=el("fb-org-pane"); if(!op||!op.offsetParent) return;
    op.style.height="auto"; const want=op.offsetHeight;
    op.style.height=Math.max(8*remPx(), Math.min(orgHmax(op), want))+"px"; }
  function jobRow(id, opt){ const d=state.data, j=d.jobs[id]; if(!j) return ""; opt=opt||{};
    const nm=b=>esc((d.bots[b]||{}).title||b||"?"); const why=opt.why?WHY[opt.why]:null;
    const who=j.kind==="request"?`${nm(j.dst)} → ${nm(j.owner)}`:`${nm(j.owner)} → ${nm(j.dst)}`;
    return `<li data-job="${esc(id)}" class="${opt.child?"child ":""}${j.problem?"problem ":""}${state.selJob===id?"sel":""}" title="${esc(j.note?j.issue+" — "+j.note:j.issue)}"><span class="sign">${esc(why?why[0]:(j.sign||"·"))}</span> ${who}${why?` <span class="fb-badge">${esc(why[1])}</span>`:""}<span class="meta">${esc((j.issue||"").slice(0,48))} · ${esc(ago(j.ts))}</span></li>`; }
  function jobBox(){ const d=state.data; const e=d.jobs[state.selJob]||d.dispatch.find(x=>x.job_id===state.selJob);
    const x='<a href="#" class="fb-jobx fb-foot" style="float:right">✕ 닫기</a>';
    if(!e) return `<div class="fb-jobbox">${x}<div class="fb-empty">배분을 찾을 수 없습니다</div></div>`;
    const req=e.kind==="request"; const sid=req?e.dst:(e.owner||e.src), did=req?e.owner:e.dst;
    const src=d.bots[sid]||{title:sid}, dst=d.bots[did]||{title:did};
    return `<div class="fb-jobbox">${x}<h3>${esc(e.sign||"")} ${req?"요청":"배분"} <code>${esc(e.id||e.job_id)}</code></h3><dl><dt>${req?"보낸 이":"배분자"}</dt><dd>${esc(src.title)}</dd><dt>${req?"받는 이":"대상"}</dt><dd>${esc(dst.title)} <small>${esc(dst.state_label||"")}</small></dd><dt>요지</dt><dd>${esc(e.issue)}</dd><dt>status</dt><dd>${esc(e.status)}${e.problem?' <span class="fb-badge bad">문제</span>':""}</dd>${e.note?`<dt>사유</dt><dd>${esc(e.note)}</dd>`:""}<dt>시각</dt><dd>${esc(ago(e.ts))}</dd><dt>상위</dt><dd>${e.parent?`<a href="#" data-job="${esc(e.parent)}">${esc(e.parent)}</a>`:"—"}</dd></dl>`
      +(!req&&["open","blocked","logged","deferred"].includes(e.status)?`<form method="post" action="/fbot-dispatch-close" onsubmit="return confirm('이 배분을 닫습니까?')"><input type="hidden" name="job_id" value="${esc(e.id||e.job_id)}"><button class="fb-btn">배분 닫기</button></form>`:"")+`</div>`; }
  function work(){ const d=state.data, box=el("fb-work"); if(!box) return; let h=state.selJob?jobBox():"";
    const bid=focusBot(), b=bid?d.bots[bid]:null;
    if(!b){ const st=state.sel?allSeats().find(x=>x.addr===state.sel):null;
      box.innerHTML=h+(st?`<h3>▢ 공석 — ${esc(st.addr)}</h3>`+seatCardInner(st):'<div class="fb-empty">조직도에서 카드를, 왼쪽에서 조직·자리를 고르세요.</div>'); return; }
    if(state.focus||(state.sel&&!state.sel.includes(":"))) localStorage.setItem("fb-seen-ts", state.seenTs=Math.floor(Date.now()/1000));
    const st=seatOf(bid)||{addr:"",role:b.role,reports_to:"",bot_id:bid};
    h+=`<div class="fb-whead">${b.icon_uri?`<img src="${esc(b.icon_uri)}" width="18" height="18" alt="">`:""}<b>${esc(b.title)}</b><small>${esc(b.role)} · ${esc(b.state_label)}</small>`
      +`<span class="fb-foot">자리 ${esc(st.addr||"없음(임시 워커)")} · ${esc(b.grade||b.career||"—")} · 마지막 활동 ${esc(ago(b.last_active_at)||"—")}</span>`
      +(b.inbox_open?`<span class="fb-badge warn">인박스 ${b.inbox_open}</span>`:"")+(b.escalated?`<span class="fb-badge bad">에스컬 ${b.escalated}</span>`:"")
      +((b.decisions||[]).length?`<span class="fb-badge bad">결정 ${(b.decisions||[]).length}</span>`:"")
      +((b.waits||[]).length?`<span class="fb-badge" title="사람 차례가 아닌 [컨펌] — 이벤트·시각을 기다리는 중">대기 ${(b.waits||[]).length}</span>`:"")+`</div>`;
    h+=decideHtml(b);
    h+=`<details class="fb-drawer"${state.drawer?" open":""}><summary>상세 ▾ <small>자리·등급·요청 보내기·관리 요청·타임라인</small></summary>${seatCardInner(st)}</details>`;
    const rec=wl(bid,"received"), doing=wl(bid,"doing"), dfr=b.work?b.work.deferred:[];
    const ul=a=>a.length?'<ul class="fb-list">'+a.join("")+'</ul>':"";
    const col=(t,n,body)=>`<div class="fb-col"><h4>${t} <small>${n}</small></h4>${body||'<div class="fb-empty">없음</div>'}</div>`;
    h+=`<div class="fb-cols">`+col("받은 일",rec.length,ul(rec.map(id=>jobRow(id))))
      +col("하는 일",doing.length,(b.current_task?`<div class="fb-cur">▶ ${esc(b.current_task)}</div>`:"")+ul(doing.map(id=>jobRow(id))))
      +col("미룬 일",dfr.length,ul(dfr.map(x=>jobRow(x.id,{why:x.why}))))+`</div>`;
    let dir=wl(bid,"directed"); if(state.problemOnly) dir=dir.filter(id=>(d.jobs[id]||{}).problem);
    if(MGR.has(b.role)||dir.length){ let rows="";
      for(const id of dir){ rows+=jobRow(id);
        for(const k of Object.values(d.jobs).filter(x=>x.kind==="dispatch"&&x.parent===id&&inPeriod(x)).sort((a,c)=>a.ts-c.ts)) rows+=jobRow(k.id,{child:true}); }
      h+=`<div class="fb-memgrp">지시한 일 <small>${dir.length}</small></div>`+(rows?`<ul class="fb-list">${rows}</ul>`:`<div class="fb-empty">${state.problemOnly?"문제 배분이 없습니다":"기간 안 지시한 일이 없습니다"}</div>`); }
    box.innerHTML=h;
    const dr=box.querySelector(".fb-drawer"); if(dr) dr.addEventListener("toggle",()=>{state.drawer=dr.open; saveFold();}); }
  function stream(){ const d=state.data; const box=el("fb-stream-body"); const evs=(d.events||[]);
    if(!evs.length){box.innerHTML='<div class="fb-empty">최근 이벤트 없음</div>';return;}
    box.innerHTML=`<ul style="list-style:none;padding:0;margin:0">`+evs.slice(0,60).map(e=>`<li class="${e.ts>state.seenTs?"unseen":""}" data-bot="${esc(e.bot)}"><span>${esc(EVICON[(e.type||"").split(":")[0]]||"•")}</span> ${esc((d.bots[e.bot]||{}).title||e.bot)} <span class="fb-foot">${esc(e.detail.slice(0,50))} · ${esc(ago(e.ts))}</span></li>`).join("")+`</ul>`;
    box.querySelectorAll("li[data-bot]").forEach(li=>li.addEventListener("click",()=>{ const bid=li.dataset.bot; if(!d.bots[bid]) return; const seat=seatOf(bid);
      if(seat) state.sel=seat.addr; state.focus=bid; state.selJob=null; state.mode="org"; writeHash(); render(); })); }
  // prj3#Issue598 — 조직 탭에서 넘어온 딥링크(#sel=<addr>) 착지 보정.
  //   보드 기본은 「활성만」이라 퇴근·공석 자리는 트리에서 숨는다 — 링크를 타고 왔는데
  //   정작 그 자리가 안 보이면 이동이 실패로 읽힌다. **딥링크 1회만** 전체 보기로 연다
  //   (사용자가 이후 「활성만」을 다시 누르면 그 선택을 존중한다).
  //   ⚠️ 플래그는 **sel 값별**이다 — 전역 1회로 두면 같은 페이지에서 해시만 바꿔 다른 자리로
  //      이동했을 때(리로드 없음) 보정이 소진돼 안 먹는다(실측).
  // prj1#Issue505 — `#bot=<bot_id>` → 자리 주소로 승격. 데이터가 와야 풀 수 있으므로
  //   render 마다 시도하고, 자리 없는 봇(미배치·고아)은 **조용히 넘어간다** — 보드 자체는
  //   떠야 한다(빈 화면보다 낫다). 성공하면 `sel=` 로 정규화해 이후 공유·새로고침이 같게 산다.
  function resolvePendingBot(){
    if(!state.pendBot || !state.data) return;
    const seat=(state.data.scopes||[]).flatMap(s=>s.depts||[]).flatMap(x=>x.seats||[])
                 .find(x=>x.bot_id===state.pendBot);
    // Issue523 — 자리 없는 봇(임시 워커)도 조직도 포커스로는 착지할 수 있다
    if(!seat && !(state.data.bots||{})[state.pendBot]) return;
    if(seat) state.sel=seat.addr;
    state.focus=state.pendBot; state.selJob=null; state.selMember=null; state.mode="org";
    state.pendBot=null; writeHash();
  }
  let _selShownFor = null;
  function ensureSelVisible(){
    if(!state.data || !state.sel || _selShownFor === state.sel) return;
    if(state.sel.startsWith("scope:") || state.sel.startsWith("dept:")) return;
    const st = state.data.scopes.flatMap(s=>s.depts).flatMap(x=>x.seats).find(x=>x.addr===state.sel);
    if(!st){ return; }                       // 아직 데이터 전이거나 없는 주소 — 다음 렌더에서 재시도
    // 선택 자리는 seatVisible(selAddr)이 보장한다 — 여기서 보기를 「전체」로 바꾸지 않는다.
    //   바꾸면 #sel= 을 단 새로고침마다 사용자가 고른 「활성만」이 풀린다(2026-09-27 사용자 관측).
    _selShownFor = state.sel;
  }
  function render(){ if(!state.data) return; resolvePendingBot(); ensureSelVisible(); summary(); tree(); org(); work(); stream();
    if(!state.hManual) fitOrg();   // Issue527 — 위쪽 알림 스트림까지 그려진 뒤 다시 맞춘다(org() 시점엔 조직도 top 이 아직 낮다)
    el("fb-foot").textContent="갱신 "+new Date((state.data.generated||0)*1000).toLocaleTimeString()+" · SSE+30초 · /fbot-map.json"+(Q?"?"+Q:""); }
  async function load(){ const ctl=new AbortController(); const tm=setTimeout(()=>ctl.abort(),20000); try{ const r=await fetch("/fbot-map.json"+(Q?"?"+Q:""),{cache:"no-store",signal:ctl.signal}); state.data=await r.json(); render(); }catch(e){ const slow=e&&e.name==="AbortError"; el("fb-foot").textContent=slow?"서버 응답 지연(20초 초과) — 10초 후 재시도":"로드 실패: "+e; if(slow) setTimeout(load,10000); }finally{ clearTimeout(tm); } }   // Issue551 — 서버가 느릴 때 무한 스피너 대신 알리고 재시도
  el("fb-seg-all").querySelectorAll("button").forEach(x=>x.addEventListener("click",()=>{state.activeOnly=x.dataset.all==="0";state._storedActive=state.activeOnly;saveFold();writeHash();render();}));   // 저장은 사용자가 직접 고른 값만(공유 링크의 all= 은 저장하지 않는다)
  el("fb-toggle-problem").addEventListener("click",()=>{state.problemOnly=!state.problemOnly;writeHash();render();});
  // prj1#Issue557 — 배지는 매 폴링 다시 그려지므로 위임으로 한 번만 건다
  el("fb-summary").addEventListener("click",ev=>{ const b=ev.target.closest("[data-go]"); if(!b) return; const k=b.dataset.go;
    if(k==="unsettled"){ const w=document.querySelector(".fm-warn.fm-open"); if(w){ w.scrollIntoView({block:"start"}); w.classList.add("fb-flash"); setTimeout(()=>w.classList.remove("fb-flash"),1600);} return; }
    state.chip=state.chip===k?null:k; state.chipMore=false; summary(); });   // Issue571 — 나머지 배지는 공용 패널(같은 배지 재클릭 = 접기)
  // Issue571 — 패널 항목 착지(인박스 행 prj1#Issue557 과 같은 규칙): 봇 → 자리 선택 + 포커스 · 배분·요청 → 그 일 선택 · 공석 → 그 자리
  el("fb-chip-panel").addEventListener("click",ev=>{ if(ev.target.closest(".fb-chip-x")){ state.chip=null; state.chipMore=false; summary(); return; }
    if(ev.target.closest("button.fb-more")){ state.chipMore=true; summary(); return; }
    const li=ev.target.closest("li[data-kind]"); if(!li) return; const x=li.dataset;
    if(x.addr) state.sel=x.addr; state.focus=x.bot||null; state.selJob=x.job||null; state.selMember=null; state.mode="org"; writeHash(); render(); });
  el("fb-mode-org").addEventListener("click",()=>{state.mode="org";writeHash();render();});
  el("fb-mode-task").addEventListener("click",()=>{state.mode="task";writeHash();render();});
  el("fb-refresh").addEventListener("click",load);
  el("fb-period").querySelectorAll("button").forEach(x=>x.addEventListener("click",()=>{state.period=x.dataset.p;writeHash();render();}));
  window.addEventListener("hashchange",()=>{readHash();render();});
  // prj3#Issue575 — SSE: 봇 이벤트가 오면 즉시 당긴다. cwd 채널 인증이 필요없는 fbot 채널은 hub 가 열어둔다.
  // prj3#Issue591 S10 — EventSource 는 4xx/비스트림 응답이면 **영구 CLOSED**(자동 재연결 없음). hub 재기동 창에서 그런 응답을
  //   받으면 리로드 전까지 SSE 가 죽는다 → CLOSED 면 5초 뒤 새로 연다. 진단용 window.__fbES().
  let es=null; function openES(){ try{ es=new EventSource("/events?cwd="+encodeURIComponent(window.__fbCwd||"")+"&token="+encodeURIComponent(window.__fbToken||""));
      es.addEventListener("fbot",()=>load()); es.onerror=()=>{ if(es && es.readyState===2){ setTimeout(openES,5000); } }; }catch(e){ setTimeout(openES,5000); } }
  openES(); window.__fbES=()=>es;
  // prj3#Issue583 — #fb-detail 위임(아코디언 다중 렌더에도 1벌). 멤버 toggle 시 지연 채움.
  function bindPane(id){ const pane=el(id); if(!pane) return;
    pane.addEventListener("click", async ev=>{
      // Issue523 — 조직도 카드: 봇 카드 = 포커스(다시 누르면 해제) · 공석 카드 = 그 자리 선택
      const cd=ev.target.closest(".fb-card"); if(cd){ if(cd.dataset.focus){ state.focus=state.focus===cd.dataset.focus?null:cd.dataset.focus; }
        else if(cd.dataset.addr){ state.sel=cd.dataset.addr; state.focus=null; } state.selJob=null; writeHash(); render(); return; }
      const fd=ev.target.closest("[data-fold]"); if(fd){ state.fold[fd.dataset.fold]=fd.dataset.open!=="1"; org(); return; }   // Issue527 — 선택 불변
      const hs=ev.target.closest("[data-sel]"); if(hs){ state.sel=state.sel===hs.dataset.sel?null:hs.dataset.sel; state.focus=null; state.selJob=null; writeHash(); render(); return; }
      const jx=ev.target.closest(".fb-jobx"); if(jx){ev.preventDefault();state.selJob=null;writeHash();render();return;}
      const jl=ev.target.closest("a[data-job]")||ev.target.closest("li[data-job]"); if(jl){ev.preventDefault&&ev.preventDefault();state.selJob=jl.dataset.job;writeHash();render();return;}
      const send=ev.target.closest(".fb-send"); if(send){ const act=send.closest(".fb-act"); const ta=act&&act.querySelector(".fb-msg"); const t=ta?ta.value.trim():""; if(!t)return; const rr=act.querySelector(".fb-send-r"); send.disabled=true;
        try{ const r=await fetch("/fbot-inbox-send",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({to:send.dataset.to,body:t})}); const j=await r.json();
          if(rr)rr.textContent=j.ok?("보냄 "+(j.id||"")):("실패: "+(j.error||r.status)); if(j.ok){ta.value="";setTimeout(load,400);} }
        catch(e){if(rr)rr.textContent="오류 "+e;} finally{send.disabled=false;} return; }
      // Issue561 — 질문 답하기(선택지 버튼 또는 자유 입력). 재개·재기동 판정은 prj3 reply 가 한다
      const qa=ev.target.closest(".fb-qopt")||ev.target.closest(".fb-qsend"); if(qa){ const li=qa.closest(".fb-qrow");
        const ta=li&&li.querySelector(".fb-qmsg"); const ans=qa.classList.contains("fb-qopt")?qa.dataset.opt:(ta?ta.value.trim():"");
        if(!ans)return; const rr=li&&li.querySelector(".fb-q-r"), bs=li?li.querySelectorAll(".fb-qopt,.fb-qsend"):[];
        bs.forEach(x=>x.disabled=true);
        try{ const r=await fetch("/fbot-inbox-reply",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:qa.dataset.q,body:ans})});
          const j=await r.json().catch(()=>({})); if(!r.ok||!j.ok) throw new Error(j.error||r.status);
          if(rr)rr.textContent="답함 — 묻던 봇이 이어서 한다"; setTimeout(load,400); }
        catch(e){ if(rr)rr.textContent="실패: "+e.message; bs.forEach(x=>x.disabled=false); } return; }
      // Issue570 — 결정 대기 처리. /mq 페이지 act() 와 같은 시그니처로 접수 → tick 의 consume 이 전이한다
      const dec=ev.target.closest(".fb-dec"); if(dec){ const a=dec.dataset.act;
        if(a==="dismiss"&&!confirm("취소(드롭)하면 큐에서 제거됩니다. 진행할까요?"))return;
        const li=dec.closest(".fb-drow"), rr=li&&li.querySelector(".fb-dec-r"), bs=li?li.querySelectorAll(".fb-dec"):[];
        bs.forEach(x=>x.disabled=true);
        try{ const r=await fetch("/mq-ack",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:"aoa-mq-ack:"+dec.dataset.mq+":"+a})});
          const j=await r.json(); if(!j.ok) throw new Error(j.error||r.status);
          if(rr)rr.textContent=j.consumed?"처리됨":"접수됨 — 다음 tick 이 반영"; setTimeout(load,400); }
        catch(e){ if(rr)rr.textContent="실패: "+e.message; bs.forEach(x=>x.disabled=false); } return; }
      // Issue738_2 — 결정 버튼(승인·선택지·거부). 서버(POST /mq-decide)가 decide helper 로 기록한다 — 여기서 큐·Req 를 고치지 않는다
      const dx=ev.target.closest(".fb-decx"); if(dx){ const kind=dx.dataset.dec, id=dx.dataset.mq;
        const all=[].concat(...Object.values(state.data.bots||{}).map(b=>b.decisions||[]));
        const x=all.find(r=>r.id===id)||{};
        let status="done", result="승인", launch=kind==="approve";
        if(kind==="reject"){ const why=prompt("거부 사유 (Req 결과·요청자 회신에 남습니다)","거부"); if(why===null||!why.trim())return; status="rejected"; result=why.trim(); launch=false; }
        else if(kind==="pick"){ const os=x.options||[], rec=os.findIndex(o=>o.recommended);
          const v=prompt("결정을 고르세요 — 번호, 또는 직접 입력\n"+os.map((o,i)=>(i+1)+". "+o.label+(o.recommended?" (권장)":"")).join("\n"), rec>=0?String(rec+1):"");
          if(v===null||!v.trim())return; const n=Number(v.trim()); result=(Number.isInteger(n)&&n>=1&&n<=os.length)?os[n-1].label:v.trim(); }
        const li=dx.closest(".fb-drow"), rr=li&&li.querySelector(".fb-dec-r"), bs=li?li.querySelectorAll(".fb-decx"):[];
        bs.forEach(b=>b.disabled=true);
        try{ const r=await fetch("/mq-decide",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id,status,result,launch,anchor:x.anchor})});
          const j=await r.json().catch(()=>({})); if(!r.ok||!j.ok) throw new Error(j.error||r.status);
          const L=j.launch; if(rr)rr.textContent=(status==="done"?"결정 기록":"거부 기록")+(L?(L.launched?" · 대상 prj 기동":" · 기동 안 됨 — "+(L.reason||"사유 미상")):"");
          setTimeout(load,400); }
        catch(e){ if(rr)rr.textContent="실패: "+e.message; bs.forEach(b=>b.disabled=false); } return; }
      const mq=ev.target.closest(".fb-mq"); if(mq){ const label=mq.textContent.trim(); if(!confirm(label+" 를 mq [컨펌] 으로 올립니까? (집행은 사람 ACK 후)"))return; const rr=mq.closest(".fb-act").querySelector(".fb-mq-r"); mq.disabled=true;
        try{ const r=await fetch("/fbot-mq-confirm",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:mq.dataset.action,bot:mq.dataset.bot})}); const j=await r.json();
          if(rr)rr.textContent=j.ok?"mq 등록됨 — /mq 에서 ACK":("실패: "+(j.error||j.detail||r.status)); }
        catch(e){if(rr)rr.textContent="오류 "+e;} finally{mq.disabled=false;} return; } }); }
  bindPane("fb-org"); bindPane("fb-work");
  { const fs=document.querySelector(".fb-stream"); if(fs){ fs.open=state.streamOpen!==false;   // Issue529
      fs.addEventListener("toggle",()=>{ state.streamOpen=fs.open; saveFold(); }); } }
  // prj3#Issue684 → Issue523 — 2열이 되어 분할선은 1열 경계 하나. 오른쪽은 나머지(1fr).
  //   조직도 높이는 Issue524 가로 분할 바(.fb-hsplit) — 끈 값만 저장한다. localStorage 실패해도 기본 레이아웃으로 렌더한다.
  (function splitter(){ const fb=document.querySelector(".fb"); if(!fb) return;
    const L=el("fb-tree-pane"), R=el("fb-right"), s=fb.querySelector(".fb-split"), KEY="fb-colw1", MIN=140, ROOM=320;
    const place=()=>{ const one=getComputedStyle(fb).gridTemplateColumns.split(" ").length<2; s.style.display=one?"none":"";
      s.style.left=((L.offsetLeft+L.offsetWidth+R.offsetLeft)/2)+"px"; };
    const apply=w1=>{ fb.style.setProperty("--fb-w1",w1+"px"); fb.classList.add("sized"); place(); };
    try{ const v=+(localStorage.getItem(KEY)||0); if(v>0) apply(v); }catch(e){}
    s.addEventListener("pointerdown",ev=>{ ev.preventDefault(); s.setPointerCapture(ev.pointerId);
      const x0=ev.clientX, w1=L.offsetWidth; s.classList.add("drag"); fb.classList.add("resizing");
      const mv=e=>apply(Math.max(MIN,Math.min(fb.clientWidth-ROOM,w1+e.clientX-x0)));
      const up=()=>{ s.removeEventListener("pointermove",mv); s.removeEventListener("pointerup",up); s.removeEventListener("pointercancel",up);
        s.classList.remove("drag"); fb.classList.remove("resizing"); try{ localStorage.setItem(KEY,String(L.offsetWidth)); }catch(e){} };
      s.addEventListener("pointermove",mv); s.addEventListener("pointerup",up); s.addEventListener("pointercancel",up); });
    s.addEventListener("dblclick",()=>{ fb.classList.remove("sized"); fb.style.removeProperty("--fb-w1"); try{ localStorage.removeItem(KEY); }catch(e){} place(); });
    // Issue524 → Issue527 — 높이도 폭과 같은 pointer capture 드래그. 끈 높이는 현재 선택 동안만 유지(localStorage 고정 복원 폐기),
    //   선택이 바뀌면 org() 가 다시 자동 맞춤. 상한은 fitOrg 와 같은 orgHmax — 단 시작 높이보다 낮게 잡지 않아 아래로 끌어 줄어드는 역방향 스냅이 없다.
    const op=el("fb-org-pane"), hs=el("fb-hsplit"), r8=()=>8*remPx();
    try{ localStorage.removeItem("fb-orgh"); }catch(e){}
    hs.addEventListener("pointerdown",ev=>{ ev.preventDefault(); hs.setPointerCapture(ev.pointerId);
      const y0=ev.clientY, h0=op.offsetHeight, top=Math.max(orgHmax(op,true),h0); let moved=false; hs.classList.add("drag"); fb.classList.add("vresizing");
      const mv=e=>{ if(e.clientY!==y0) moved=true; op.style.height=Math.max(r8(),Math.min(top,h0+e.clientY-y0))+"px"; };
      const up=()=>{ hs.removeEventListener("pointermove",mv); hs.removeEventListener("pointerup",up); hs.removeEventListener("pointercancel",up);
        hs.classList.remove("drag"); fb.classList.remove("vresizing"); if(moved) state.hManual=true; };
      hs.addEventListener("pointermove",mv); hs.addEventListener("pointerup",up); hs.addEventListener("pointercancel",up); });
    hs.addEventListener("dblclick",()=>{ state.hManual=false; fitOrg(); });
    window.addEventListener("resize",()=>{ if(!state.hManual) fitOrg(); });
    if(window.ResizeObserver){ const ro=new ResizeObserver(place); [fb,L].forEach(n=>ro.observe(n)); } else window.addEventListener("resize",place);
    place(); })();
  readHash(); load(); setInterval(load, 30000);
})();
"""
