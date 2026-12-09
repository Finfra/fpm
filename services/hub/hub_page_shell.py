"""hub_page_shell.py — 세션 SPA 셸·hub 탭 셸·`..ask` 모달(CSS/JS) 정적 자산

Issue696 U0-a (설계 _doc_arch/hub-server-modules.md 2.2): server.py 에서 **줄 그대로** 옮긴 정적 상수 모듈.
로직 0. server.py 는 `from hub_page_shell import …` 로 같은 이름을 재노출한다 — 테스트·참조처는 `server.<이름>` 그대로.
"""
from spa_form import FORM_JS
from spa_widgets import WIDGET_JS
from spa_board import DASHBOARD_JS


# Issue194: hub 내부 탭 쉘 페이지. __SHORTCUT__(JSON 문자열)·__SINGLE__(true/false) 치환.
#   home 탭(=/hub 멀티프로젝트 대시보드) 은 content_type "home" → 닫기 단축키 no-op(R3).
HUB_SHELL_HTML = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/fpm-icon.png">
<title>fPm Hub — {T:shell.title}</title>
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  html, body { margin: 0; height: 100%; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  body { display: flex; flex-direction: column; }
  #tabbar { display: flex; align-items: stretch; gap: 2px; background: hsl(60,30%,88%);
    padding: 4px 6px 0; overflow-x: auto; flex: 0 0 auto; }
  .tab { display: flex; align-items: center; gap: 6px; max-width: 240px; padding: 6px 10px;
    background: rgba(0,0,0,0.06); border: 1px solid rgba(0,0,0,0.12); border-bottom: none;
    border-radius: 8px 8px 0 0; cursor: pointer; white-space: nowrap; font-size: 0.85rem; color: #1a1a1a; }
  .tab.active { background: #fff; font-weight: 600; }
  .tab .ttl { overflow: hidden; text-overflow: ellipsis; }
  .tab .x { border: none; background: transparent; cursor: pointer; font-size: 0.9rem; padding: 0 2px; color: #555; }
  .tab .x:hover { color: #c00; }
  #hint { margin-left: auto; align-self: center; font-size: 0.72rem; color: #555; padding: 0 8px; white-space: nowrap; }
  #closeall { align-self: center; margin: 0 4px; border: 1px solid rgba(0,0,0,0.18); background: rgba(0,0,0,0.04);
    border-radius: 6px; cursor: pointer; font-size: 0.75rem; color: #333; padding: 4px 8px; white-space: nowrap; }
  #closeall:hover { background: #f7d6d6; color: #c00; border-color: #c00; }
  #view { flex: 1 1 auto; border: none; width: 100%; }
  #overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.78); color: #fff; z-index: 999;
    display: none; flex-direction: column; align-items: center; justify-content: center; gap: 1rem; text-align: center; padding: 2rem; }
  #overlay.show { display: flex; }
  #overlay button { font-size: 1rem; padding: 0.6rem 1.4rem; border-radius: 8px; border: none; cursor: pointer;
    background: hsl(60,72%,70%); color: #1a1a1a; font-weight: 600; }
  @media (prefers-color-scheme: dark) {
    #tabbar { background: #26261f; }
    .tab { background: rgba(255,255,255,0.06); border-color: #444; color: #ddd; }
    .tab.active { background: #1a1a1a; }
    #hint { color: #aaa; }
    #closeall { background: rgba(255,255,255,0.06); border-color: #555; color: #ccc; }
    #closeall:hover { background: #5a1f1f; color: #fbb; border-color: #c00; }
  }
</style>
</head>
<body>
<div id="tabbar"></div>
<iframe id="view" src="/hub?_shell=1"></iframe>
<div id="overlay">
  <div id="ovmsg"></div>
  <button id="ovbtn" type="button">{T:shell.takeover}</button>
</div>
<script>
(function(){
  // Issue783 B4: 쉘 문구 사전 — 서버가 language 에 맞춰 shell.* 키를 주입한다
  var I18N = __I18N__;
  function T(k, v){ var s = I18N[k] || k; if (v) for (var n in v) s = s.split("{" + n + "}").join(v[n]); return s; }
  // Issue203: 중첩 쉘 차단. /hub-shell 이 iframe 안에서 로드되면(절대 URL 탭 등으로
  //   _shell 마커 누락 → /htm-doc 가 top-level 로 오인 → 302 /hub-shell 재진입) 탭바가
  //   2중으로 렌더되는 "탭 세로 적층" 버그가 생긴다. 자신이 top 프레임이 아니면 쉘로
  //   동작하지 않고(탭바·iframe 미초기화) 빈 본문으로 대체하여 재귀를 끊는다.
  if (window.self !== window.top) {
    document.documentElement.innerHTML = "<head><meta charset='utf-8'></head><body style='margin:0'></body>";
    return;
  }
  var SHORTCUT = __SHORTCUT__;          // ex) "alt+w"
  var SINGLE = __SINGLE__;              // 단일 창 강제 여부
  var RENDER_CT = {response:1, form:1, dashboard:1};  // R3: 단축키 노출 대상 content_type

  // client_id: sessionStorage 유지(새로고침 생존), 없으면 난수
  var cid = sessionStorage.getItem("hubShellCid");
  if(!cid){ cid = "c" + Math.random().toString(36).slice(2) + Date.now().toString(36); sessionStorage.setItem("hubShellCid", cid); }

  // Issue199: 탭 상태 sessionStorage 영속 — 페이지 reload·서버 재시작에도 열린 탭 보존.
  var TABKEY = "hubShellState";
  var _saved = (function(){ try{ return JSON.parse(sessionStorage.getItem(TABKEY)||"null"); }catch(_){ return null; } })();
  var tabs = (_saved && _saved.tabs && _saved.tabs.length) ? _saved.tabs
             : [{id:"home", view_url:"/hub", title:"🗂 Hub", sid:"", content_type:"home"}];
  var activeId = (_saved && _saved.activeId && tabs.some(function(t){return t.id===_saved.activeId;})) ? _saved.activeId : "home";
  function saveTabs(){ try{ sessionStorage.setItem(TABKEY, JSON.stringify({tabs:tabs, activeId:activeId})); }catch(_){} }
  var bar = document.getElementById("tabbar");
  var view = document.getElementById("view");
  var hint = null;

  function render(){
    bar.innerHTML = "";
    tabs.forEach(function(t){
      var el = document.createElement("div");
      el.className = "tab" + (t.id===activeId ? " active" : "");
      el.onclick = function(){ activate(t.id); };
      var ttl = document.createElement("span"); ttl.className = "ttl"; ttl.textContent = t.title || T("shell.untitled");
      el.appendChild(ttl);
      if(t.id !== "home"){
        var x = document.createElement("button"); x.className = "x"; x.textContent = "✕";
        x.onclick = function(ev){ ev.stopPropagation(); closeTab(t.id); };
        el.appendChild(x);
      }
      bar.appendChild(el);
    });
    // 탭 1개(home만) 이하 → 탭바 자동 숨김. 2개 이상일 때만 노출.
    bar.style.display = tabs.length > 1 ? "flex" : "none";
    hint = document.createElement("span"); hint.id = "hint"; bar.appendChild(hint);
    if(tabs.length > 1){
      var ca = document.createElement("button"); ca.id = "closeall"; ca.type = "button";
      ca.textContent = "🗑️ " + T("shell.closeAll");
      ca.onclick = function(ev){ ev.stopPropagation(); closeAllTabs(); };
      bar.appendChild(ca);
    }
    updateHint();
    saveTabs();
  }
  function active(){ return tabs.filter(function(t){return t.id===activeId;})[0]; }
  function updateHint(){
    var a = active();
    var parts = [];
    if(a && RENDER_CT[a.content_type]) parts.push(T("shell.hintClose", {key: SHORTCUT}));
    if(tabs.length > 1) parts.push(T("shell.hintSwitch"));
    parts.push("Hub: alt+h");   // fpm 로고 버튼 단축키 (홈 탭 = 통합 Hub)
    hint.textContent = parts.join("  ·  ");
  }
  // Issue202: iframe 로드는 _shell=1 마커를 붙여 결정적으로 "쉘 임베드"임을 표시.
  //   서버 _handle_htm_doc 는 _shell 마커 없는 /htm-doc(=최상위 직접 열람)만 /hub-shell 로 302.
  //   Sec-Fetch-Dest 헤더 의존 제거(일부 네비에서 헤더 누락 → standalone 누출 차단).
  function embedUrl(u){
    if(!u) return u;
    // Issue203: 상대 경로(/...) + 동일 origin 절대 URL 모두 _shell 마커 부여. 절대 URL 에
    //   마커 누락 시 /htm-doc 가 top-level 로 오인 → 302 /hub-shell 중첩(탭 세로 적층).
    var isRel = u.charAt(0) === "/";
    var isSameOrigin = u.indexOf(location.origin + "/") === 0;
    if(!isRel && !isSameOrigin) return u;  // 외부 URL 은 그대로
    return u + (u.indexOf("?")>=0 ? "&" : "?") + "_shell=1";
  }
  // Issue223: iframe 재네비 디바운스 — 탭을 빠르게 연속으로 닫으면 closeTab→activate 가
  //   매번 view.src 를 재할당해 iframe 을 버스트 재네비게이트했다. 각 문서가 자기 SSE
  //   EventSource 를 생성/고아화 → Chrome 호스트당 연결 6개 상한 포화 → 렌더러 크래시.
  //   navTo 는 60ms 윈도로 버스트를 코얼레싱(최종 목표 1회만 네비) + 현재 로드 URL 과
  //   동일하면 skip(멱등 가드). 탭바 하이라이트(render)는 동기 유지 — 시각 지연 없음.
  var _navTimer = null, _navTarget = null, _curSrc = null;
  // Issue258(재수정): iframe `src` 재할당 대신 노드 자체를 교체(swap)한다.
  //   [이전 오판] commit 4022897 은 "내부 탭 여러 개 → SSE 호스트당 6연결 상한 포화 →
  //     크래시" 로 진단했으나, hub-shell 은 iframe 1개를 공유(내부 탭 전환/닫기 = 그 iframe
  //     하나만 재네비) → doc SSE 항상 ≤1 → hub-shell(1)+doc(1)=최대 2연결. 6상한 도달 불가.
  //     크래시 덤프(EXC_BREAKPOINT, Google Chrome Framework)는 연결 블록이 아니라 렌더러
  //     불변식 abort 였다. SSE 게이팅은 존재하지 않는 문제를 겨냥 → 재발.
  //   [실제 원인] alt+w 반복 닫기 → `view.src` 반복 재할당이 구 document 를 같은 frame
  //     슬롯에서 재사용. doc 페이지에 unload 정리가 없어 detached document·SSE 가 누적 →
  //     Chrome 렌더러 CHECK/PartitionAlloc abort. Issue223 60ms 디바운스는 동기 재진입만
  //     코얼레싱 → 느린 반복 닫기의 full 재네비 누수는 미커버였다.
  //   [수정] 매 네비마다 iframe 노드를 폐기·신규 생성 → 구 document/SSE 완전 teardown,
  //     detached 누수 사슬 절단 + frame 재사용 CHECK 클래스 제거.
  function onViewLoad(){
    try {
      var d = view.contentDocument;
      if(d){ d.removeEventListener("keydown", onKeydown); d.addEventListener("keydown", onKeydown); }
    } catch(_){ /* cross-origin 문서: 접근 불가 → 무시 */ }
  }
  function swapView(u){
    var fresh = document.createElement("iframe");
    fresh.id = "view";
    fresh.addEventListener("load", onViewLoad);
    var old = view;
    view = fresh;                          // 전역 참조 갱신(이후 navTo·onViewLoad 가 신규 노드 사용)
    old.replaceWith(fresh);               // 구 iframe DOM 제거 → 구 document 렌더러 frame 폐기
    fresh.src = u;
    _curSrc = u;
  }
  function navTo(url){
    _navTarget = url;
    if(_navTimer) return;                 // 이미 예약됨 → 최종 _navTarget 만 반영
    _navTimer = setTimeout(function(){
      _navTimer = null;
      var u = _navTarget; _navTarget = null;
      if(u == null) return;
      try{
        var abs = new URL(u, location.href).href;
        var cur = _curSrc ? new URL(_curSrc, location.href).href : null;
        if(abs === cur) return;           // 멱등 가드: 같은 문서 재로딩 차단(불필요 swap 방지)
      }catch(_){}
      swapView(u);
    }, 60);
  }
  function activate(id){
    var t = tabs.filter(function(x){return x.id===id;})[0]; if(!t) return;
    activeId = id; navTo(embedUrl(t.view_url)); render();
  }
  function closeTab(id){
    if(id === "home") return;
    var idx = tabs.findIndex(function(t){return t.id===id;}); if(idx<0) return;
    tabs.splice(idx,1);
    if(activeId === id){ activate(tabs[Math.max(0,idx-1)].id); } else { render(); }
  }
  // home 제외 전체 닫기 → home 활성화
  function closeAllTabs(){
    tabs = tabs.filter(function(t){return t.id==="home";});
    activate("home");
  }
  // focus=true → 명시적 열기(카드 ↗ 클릭·신규 렌더 SSE). 이미 열린 탭이면 그 탭으로
  //   포커스 전환. focus=false → 백그라운드 폴 폴백(조용히 메타만 갱신, 사용자 시야 방해 금지).
  function addTab(d, focus){
    if(!d || !d.view_url) return;
    // dedup: 문서 식별자(view_url=path 내포) 기준. 폴링 재발견·SSE 중복은 같은 view_url →
    //   기존 탭 재사용, 서로 다른 문서는 다른 view_url → 새 탭 추가. (이전: sid 기준 →
    //   같은 세션의 별개 문서가 한 탭으로 replace 되던 버그. 세션당 1탭 정책 폐기.)
    var ex = tabs.filter(function(t){return t.view_url===d.view_url;})[0];
    if(ex){
      // 같은 문서 재발견 — 메타 갱신. 명시적 열기(focus)이고 비활성 탭이면 그 탭으로 전환
      //   (Issue: 이미 열린 탭 카드 재클릭 시 포커스 미이동 버그 수정). 폴 폴백(focus=false)
      //   이나 이미 활성 탭이면 reload 없이 render 만(폴 루프 iframe reload 폭주 방지).
      ex.title = d.title || ex.title; ex.content_type = d.content_type; ex.sid = d.sid || ex.sid;
      if(focus && ex.id !== activeId){ activate(ex.id); } else { render(); }
      return;
    }
    var id = "t" + Math.random().toString(36).slice(2);
    tabs.push({id:id, view_url:d.view_url, title:d.title, sid:d.sid, content_type:d.content_type});
    activate(id);
  }

  // 탭 닫기 단축키 (R2/R3) — 렌더 탭(content_type response/form/dashboard) 활성 시에만
  // macOS: Option+letter 는 e.key 가 특수문자(∑ 등)로 바뀜 → 물리 키 e.code 로 비교(레이아웃·Option 무관)
  function codeOf(key){
    if(key.length===1 && key>="a" && key<="z") return "Key" + key.toUpperCase();
    if(key.length===1 && key>="0" && key<="9") return "Digit" + key;
    if(key==="tab") return "Tab";
    return "";
  }
  function matchShortcut(e){
    var parts = String(SHORTCUT).toLowerCase().split("+");
    var key = parts[parts.length-1];
    var need = {ctrl: parts.indexOf("ctrl")>=0, alt: parts.indexOf("alt")>=0,
                shift: parts.indexOf("shift")>=0, meta: parts.indexOf("meta")>=0 || parts.indexOf("cmd")>=0};
    if(!(e.ctrlKey===need.ctrl && e.altKey===need.alt && e.shiftKey===need.shift && e.metaKey===need.meta)) return false;
    var code = codeOf(key);
    return code ? e.code===code : e.key.toLowerCase()===key;
  }
  // alt+Tab(다음) / alt+shift+Tab(이전) — 모든 탭 순환(content_type 무관).
  // macOS: option+Tab 은 OS 미점유 → 정상 동작. ⚠️ Windows: Alt+Tab 은 OS 앱 전환기가
  // 전역 선점 → keydown 이 페이지에 도달 못 함 → 무동작(에러 아님). mac 전용 수용(결정 2026-06-23).
  function cycleTab(dir){
    if(tabs.length < 2) return;
    var i = tabs.findIndex(function(t){return t.id===activeId;}); if(i<0) i=0;
    activate(tabs[(i + dir + tabs.length) % tabs.length].id);
  }
  function onKeydown(e){
    // Hub(홈 탭)로 이동 — alt+h. fpm 로고(.hub-link) 버튼 단축키.
    // macOS Option+h 는 e.key 가 특수문자(˙)로 바뀜 → 물리 키 e.code 로 비교.
    if(e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.code==="KeyH"){
      e.preventDefault(); activate("home"); return;
    }
    // 탭 순환 (e.code==="Tab" — Option 무관 물리 키)
    if(e.altKey && !e.ctrlKey && !e.metaKey && e.code==="Tab"){
      e.preventDefault(); cycleTab(e.shiftKey ? -1 : 1); return;
    }
    // 탭 닫기
    if(matchShortcut(e)){
      var a = active();
      if(a && RENDER_CT[a.content_type]){ e.preventDefault(); closeTab(a.id); }
    }
  }
  window.addEventListener("keydown", onKeydown);
  // iframe(same-origin) 내부 포커스 시 단축키 수신 — onViewLoad 가 매 swap 마다 재바인딩
  //   (Issue258: 노드 교체로 이전됨. 정적 초기 iframe 은 첫 activate 의 swapView 로 교체되며
  //    그때 onViewLoad 가 부착된다).

  // 단일 창 리스 오버레이
  var overlay = document.getElementById("overlay");
  var ovmsg = document.getElementById("ovmsg");
  var ovbtn = document.getElementById("ovbtn");
  function showOverlay(msg, showBtn){
    ovmsg.textContent = msg; ovbtn.style.display = showBtn ? "" : "none"; overlay.classList.add("show");
  }
  function hideOverlay(){ overlay.classList.remove("show"); }
  ovbtn.onclick = function(){
    fetch("/hub-claim", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({cid:cid})})
      .then(function(r){return r.json();}).then(function(){ hideOverlay(); connect(); })
      .catch(function(){ ovmsg.textContent = T("shell.claimFailed"); });
  };

  // SSE 연결
  var es = null;
  function connect(){
    if(es){ try{es.close();}catch(_){}}
    es = new EventSource("/hub-events?cid=" + encodeURIComponent(cid));
    es.addEventListener("granted", function(){ hideOverlay(); });
    es.addEventListener("denied", function(ev){
      var d = {}; try{ d = JSON.parse(ev.data||"{}"); }catch(_){}
      try{es.close();}catch(_){}
      showOverlay(T("shell.denied", {age: d.age||0}), true);
    });
    es.addEventListener("evicted", function(){
      try{es.close();}catch(_){}
      showOverlay(T("shell.evicted"), false);
    });
    es.addEventListener("tab-open", function(ev){
      try{ addTab(JSON.parse(ev.data), true); }catch(_){}   // 신규 렌더 → 포커스
    });
    // Issue378: 서버가 "이 쉘은 더 이상 유효 표면이 아니다" 를 통지 → 현재 모드의 URI 로 자기이동.
    //   Issue377 의 302 는 새 요청에만 걸려 떠 있는 탭을 교정하지 못했다(수동 새로고침 요구).
    //   replace 로 이동해 무효 표면을 히스토리에 남기지 않는다(뒤로가기 복귀 차단).
    es.addEventListener("mode-change", function(ev){
      var d = {}; try{ d = JSON.parse(ev.data||"{}"); }catch(_){}
      try{es.close();}catch(_){}
      location.replace(d.dest || "/hub");
    });
  }

  // Issue194: iframe(/hub 홈 탭 등) 카드 열기(↗) → 내부 탭. 동일 origin postMessage.
  window.addEventListener("message", function(ev){
    var d = ev.data;
    if(d && d.type === "fpm-open-tab" && d.view_url){
      addTab({view_url:d.view_url, title:d.title, sid:d.sid, content_type:d.content_type}, true);  // 카드 ↗ 클릭 → 포커스
    }
    // Issue216: 문서 헤더의 닫기 버튼(window.close())은 iframe 안에선 no-op →
    //   serve 시 주입된 close 쉼(CLOSE_SHIM)이 이 메시지를 부모 쉘로 보낸다.
    //   활성 탭(=메시지를 보낸 iframe)을 닫는다. home 탭은 닫지 않음.
    if(d && d.type === "fpm-close-tab"){
      var a = active();
      if(a && a.id !== "home"){ closeTab(a.id); }
    }
    // Issue220: 문서 헤더 🗂 Hub 링크 클릭(HUB_LINK_SHIM) → home 탭 전환 (iframe in-place 네비 대신).
    if(d && d.type === "fpm-goto-home"){ activate("home"); }
  });

  // Issue199: 폴링 fallback — SSE 끊김(서버 재시작) 구간에 누락된 신규 렌더 문서를
  //   레지스트리(/boards)에서 수거. 탭 목록 SOT 를 SSE 단독 → 레지스트리로 보강.
  //   첫 폴은 baseline(현재 최신 mtime_ts)만 잡고 기존 문서 폭주 방지 → 이후 baseline 초과분만 추가.
  var pollBaseline = 0, pollInit = false;
  function ctOf(u){ u = u || ""; return /_b_/.test(u) ? "form" : (/_c_/.test(u) ? "dashboard" : "response"); }
  function pollDocs(){
    fetch("/boards?_=" + Date.now(), {cache:"no-store"}).then(function(r){return r.json();}).then(function(j){
      // Issue378: SSE mode-change 폴백. SSE 가 끊긴 구간(서버 재시작·프록시 타임아웃)에는
      //   서버 통지가 도달하지 않으므로 폴링에서도 같은 판정을 한다(이중 안전망).
      if(j && j.render_tab_mode && j.render_tab_mode !== "hub-internal"){ location.replace("/hub"); return; }
      var docs = (j && j.htm_docs) || [];
      if(!pollInit){
        docs.forEach(function(d){ if(d.mtime_ts > pollBaseline) pollBaseline = d.mtime_ts; });
        pollInit = true; return;
      }
      docs.filter(function(d){ return d.view_url && !d.missing && d.mtime_ts > pollBaseline; })
          .sort(function(a,b){ return a.mtime_ts - b.mtime_ts; })
          .forEach(function(d){
            pollBaseline = Math.max(pollBaseline, d.mtime_ts);
            addTab({view_url:d.view_url, title:d.title, sid:d.sid || "", content_type:ctOf(d.path || d.view_url)}, false);  // 백그라운드 폴 → 포커스 미탈취
          });
    }).catch(function(){});
  }

  activate(activeId);            // 복원된 활성 탭 iframe 로드(+render)
  connect();
  pollDocs(); setInterval(pollDocs, 30000);
})();
</script>
</body>
</html>
"""


# Issue452: `..ask` 를 a(맥락) 문서 **위 모달**로 얹는 shim. CLOSE_SHIM 계열과 같은 자리
#   (`_inject_before_body_end`)·같은 방식이고, md 셸에서는 뒤이은 nonce 부여를 그대로 탄다
#   — 그래서 인라인 이벤트 핸들러 대신 addEventListener 만 쓴다(CSP script-src 는 nonce 전용).
#   ⚠️ backdrop 을 두지 않는다. 배경 문서는 계속 스크롤·클릭돼야 한다 — 그것이 본 이슈의
#   요지(맥락이 주, 질문이 종)다. `<dialog>.showModal()` 은 문서를 inert 로 만들어 정반대다.
ASK_MODAL_CSS = """
#fpm-ask-modal{position:fixed;right:1.1rem;bottom:1.1rem;z-index:2147483000;
 width:min(560px,calc(100vw - 2.2rem));max-height:min(78vh,860px);
 display:flex;flex-direction:column;background:#fff;color:#24292f;
 border:1px solid #c9b8e0;border-radius:12px;overflow:hidden;
 box-shadow:0 12px 40px rgba(40,20,70,.28);
 font:15px/1.6 -apple-system,system-ui,'Apple SD Gothic Neo',sans-serif;}
#fpm-ask-modal[hidden]{display:none !important;}
#fpm-ask-modal .fpm-ask-head{display:flex;align-items:center;gap:.5rem;
 padding:.55rem .5rem .55rem .85rem;background:hsl(273,30%,92%);color:#4a2d6b;
 font-weight:600;border-bottom:1px solid #c9b8e0;}
#fpm-ask-modal .fpm-ask-title{flex:1;min-width:0;overflow:hidden;
 text-overflow:ellipsis;white-space:nowrap;}
#fpm-ask-close{border:0;background:transparent;color:#4a2d6b;cursor:pointer;
 font-size:1rem;line-height:1;padding:.25rem .45rem;border-radius:6px;}
#fpm-ask-close:hover{background:rgba(74,45,107,.12);}
#fpm-ask-modal .fpm-ask-body{padding:.85rem;overflow:auto;overscroll-behavior:contain;}
/* Issue781: fieldset 기본값 `min-inline-size:min-content` 는 줄바꿈 없는 내용(답 요약 .fpm-q-pick·
   긴 URL)만큼 카드를 넓혀 모달 오른쪽 밖으로 밀어낸다. 0 으로 풀어 카드가 모달 폭을 따르게 한다. */
.fpm-ask-body fieldset{border:1px solid #d8d0e4;border-radius:8px;margin:0 0 .8rem;padding:.5rem .8rem;min-width:0;}
.fpm-ask-body legend{font-weight:600;padding:0 .3rem;}
/* Issue731: 여러 줄 legend 는 브라우저가 위 테두리에 걸쳐 그려 테두리가 글자를 가른다.
   float 로 «rendered legend» 에서 빼 상자 안 첫 줄로 둔다(fieldset 은 BFC 라 float 가 갇힌다). */
.fpm-ask-body fieldset > legend{float:left;width:100%;box-sizing:border-box;padding:.1rem .3rem .35rem;}
.fpm-ask-body fieldset > legend + *{clear:both;}
.fpm-ask-body label{display:block;padding:.15rem 0;cursor:pointer;}
.fpm-ask-body input[type=text],.fpm-ask-body textarea{width:100%;box-sizing:border-box;}
.fpm-ask-body button{font:inherit;padding:.4rem .9rem;margin:.2rem .3rem .2rem 0;
 border:1px solid #b9a7d4;border-radius:6px;background:hsl(273,45%,55%);color:#fff;cursor:pointer;}
#fpm-ask-reopen{position:fixed;right:1.1rem;bottom:1.1rem;z-index:2147483000;
 border:1px solid #c9b8e0;border-radius:999px;background:hsl(273,45%,55%);color:#fff;
 font:600 14px/1 -apple-system,system-ui,'Apple SD Gothic Neo',sans-serif;
 padding:.7rem 1.1rem;cursor:pointer;box-shadow:0 6px 20px rgba(40,20,70,.3);}
#fpm-ask-reopen[hidden]{display:none !important;}
/* Issue455: 질문 접기. 카드 하나가 이미 한 화면에 가까워, 답한 질문이 펼쳐진 채로
   남으면 다음 질문이 화면 밖으로 밀린다. 접힌 카드는 legend 만 남기고 **고른 답을
   그 자리에 요약**한다 — 접혀 있어도 무엇을 골랐는지 보여야 한다. */
/* Issue781: 요약은 제목이 쓰고 남은 자리만 쓴다(flex-basis 8em 에서 늘어남) — 자리가 모자라면
   제목을 꺾는 대신 요약이 다음 줄로 내려간다(flex-wrap). */
.fpm-ask-body legend.fpm-q-tog{cursor:pointer;user-select:none;display:flex;flex-wrap:wrap;
 align-items:baseline;gap:0 .35rem;max-width:100%;border-radius:6px;padding:.1rem .3rem;}
.fpm-ask-body legend.fpm-q-tog:hover{background:rgba(74,45,107,.1);}
.fpm-q-caret{font-size:.7em;opacity:.6;transition:transform .15s ease;flex:none;}
fieldset.fpm-q-done .fpm-q-caret{transform:rotate(-90deg);}
.fpm-q-pick{font-weight:400;font-size:.88em;color:hsl(273,40%,42%);
 overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;flex:1 1 8em;}
.fpm-q-pick:not(:empty)::before{content:"— ";opacity:.55;}
fieldset.fpm-q-done > *:not(legend){display:none !important;}
fieldset.fpm-q-done{padding-bottom:.25rem;}
@media (prefers-color-scheme:dark){
 #fpm-ask-modal{background:#1c1f26;color:#e6e6e6;border-color:#5a4a70;}
 #fpm-ask-modal .fpm-ask-head{background:#33294a;color:#dcc9f5;border-bottom-color:#5a4a70;}
 #fpm-ask-close{color:#dcc9f5;}
 .fpm-ask-body fieldset{border-color:#4a4258;}
 .fpm-ask-body legend.fpm-q-tog:hover{background:rgba(220,201,245,.14);}
 .fpm-q-pick{color:#c9aef0;}
}
"""


# ⚠️ raw string — 본문에 JS 정규식(`\s`)·유니코드 이스케이프(`\u25be`)가 들어 있다.
#   일반 문자열이면 python 이 먼저 해석해 SyntaxWarning 을 내고, 나중에 오류가 된다.
ASK_MODAL_JS = r"""
(function(){
 var m=document.getElementById('fpm-ask-modal');
 var r=document.getElementById('fpm-ask-reopen');
 var c=document.getElementById('fpm-ask-close');
 if(!m||!r||!c)return;
 function show(){m.hidden=false;r.hidden=true;}
 function hide(){m.hidden=true;r.hidden=false;}
 c.addEventListener('click',hide);
 r.addEventListener('click',show);
 document.addEventListener('keydown',function(e){
  if(e.key==='Escape'&&!m.hidden){e.preventDefault();hide();}
 });

 // Issue455: 질문 접기. 폼 HTML 은 Claude 생성이라 class 가 어긋날 수 있어
 //   **legend 를 가진 fieldset** 이면 붙인다(q-card 에 기대지 않는다).
 var sets=[].slice.call(m.querySelectorAll('.fpm-ask-body fieldset')).filter(
   function(fs){return !!fs.querySelector('legend');});
 var many=sets.length>1;   // 카드가 하나뿐이면 접을 이유가 없다 (자동 접기 안 함)

 function optLabel(inp){
  var lb=inp.closest?inp.closest('label'):null;
  if(!lb&&inp.id)lb=m.querySelector('label[for="'+inp.id+'"]');
  if(!lb)return '';
  var em=lb.querySelector('strong,b');           // 라벨+설명 구조면 라벨만
  var t=((em?em.textContent:lb.textContent)||'').replace(/\s+/g,' ').trim();
  return t.length>48?t.slice(0,47)+'\u2026':t;
 }
 function freeform(inp){                          // '기타(직접 입력)' 계열 판정
  var lb=inp.closest?inp.closest('label'):null;
  if(lb&&lb.querySelector('input[type=text],textarea'))return true;
  return /^\s*(기타|other)/i.test(optLabel(inp));
 }
 function summarize(fs,pick){
  var parts=[].slice.call(fs.querySelectorAll(
    'input[type=radio]:checked,input[type=checkbox]:checked')).map(optLabel);
  [].slice.call(fs.querySelectorAll('input[type=text],textarea')).forEach(function(e){
   var v=(e.value||'').replace(/\s+/g,' ').trim();
   if(v)parts.push(v.length>48?v.slice(0,47)+'\u2026':v);
  });
  pick.textContent=parts.filter(Boolean).join(' \u00b7 ');
 }

 sets.forEach(function(fs,idx){
  var lg=fs.querySelector('legend');
  var caret=document.createElement('span');
  caret.className='fpm-q-caret'; caret.textContent='\u25be';
  var pick=document.createElement('span'); pick.className='fpm-q-pick';
  lg.classList.add('fpm-q-tog');
  lg.insertBefore(caret,lg.firstChild);
  lg.appendChild(pick);
  lg.addEventListener('click',function(){fs.classList.toggle('fpm-q-done');});

  fs.addEventListener('change',function(e){
   var t=e.target; if(!t||!t.type)return;
   summarize(fs,pick);
   // 자동 접기는 radio 에서만 — checkbox 는 아직 고르는 중이고,
   // 자유입력을 고른 경우엔 입력이 남아 있다.
   if(t.type!=='radio'||!many||freeform(t))return;
   fs.classList.add('fpm-q-done');
   for(var i=idx+1;i<sets.length;i++){
    if(!sets[i].classList.contains('fpm-q-done')){
     if(sets[i].scrollIntoView)sets[i].scrollIntoView({block:'nearest'});
     break;
    }
   }
  });
  fs.addEventListener('input',function(){summarize(fs,pick);});
 });
})();
"""


# Issue17 Phase 1: SPA shell — Mode A (response) 컴포넌트만. Mode B/C는 Phase 2~3 확장
SESSION_SHELL_HTML = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<link rel="icon" href="/fpm-icon.png">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{TITLE}</title>
<style>
/* Issue28: 흰색 배경 고정. @media prefers-color-scheme dark override 제거 (다중 탭 일관성). */
:root { --fg:#111; --bg:#fff; --muted:#666; --border:#ddd; --code-bg:#f5f5f5; --card:#fafafa; --accent:#2a8; --danger:#c33; }
* { box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif;
  background: var(--bg); color: var(--fg); margin: 0; padding: 0; line-height: 1.7; }
/* Issue28: peacock.color (파스텔) → 어두운 글자 기본. 진한 헤더가 필요한 프로젝트는 Projects.md 컬러 조정으로 처리 */
header.sess { background: {COLOR}; color: #1a1a1a; padding: 0.8rem 1.5rem; display: flex; justify-content: space-between; align-items: center; }
header.sess h1 { margin: 0; font-size: 1rem; }
header.sess h1 code { color: var(--fg); background: rgba(255,255,255,0.92); padding: 0.05rem 0.35rem; border-radius: 3px; }
header.sess .meta { font-size: 0.8em; opacity: 0.9; }
/* Issue280: 세션 GC 버튼 (헤더+푸터 공용) */
.gc-btn { background: #c33; color: #fff; border: 1px solid #a22; border-radius: 6px; padding: 0.25rem 0.7rem; cursor: pointer; font-size: 0.85rem; white-space: nowrap; }
.gc-btn:hover { background: #a22; }
.gc-btn:disabled { opacity: 0.5; cursor: not-allowed; }
header.sess .hdr-right { display: flex; align-items: center; gap: 0.6rem; }
footer.sess-foot { padding: 0.8rem 1.5rem 1.4rem; display: flex; justify-content: flex-end; }
.status { padding: 0.3rem 1.5rem; font-size: 0.8em; color: var(--muted); border-bottom: 1px solid var(--border); }
.status.connected { color: var(--accent); }
.status.polling { color: #d80; }
.status.error { color: var(--danger); }
main#content { padding: 1.5rem; max-width: 980px; margin: 0 auto; }
main#content pre { background: var(--code-bg); padding: 1rem; border-radius: 4px; overflow-x: auto; }
main#content code { background: var(--code-bg); padding: 0.1rem 0.3rem; border-radius: 3px; }
main#content table { border-collapse: collapse; width: 100%; }
main#content th, main#content td { border: 1px solid var(--border); padding: 0.4rem 0.6rem; }
main#content th { background: var(--code-bg); }
/* prj3#Issue737: 종료 세션 배너 */
.session-ended-banner { background: #fdecea; color: #7a1f1a; border: 1px solid #e8a9a3; border-radius: 8px; padding: 0.7rem 1rem; margin: 0 0 1rem; font-size: 0.92rem; }
/* Issue219: 터미널 세션 JSONL transcript */
.transcript .ts-note { color: var(--muted); font-size: 0.85rem; font-style: italic; margin: 0 0 1rem; }
.ts-turn { margin: 0 0 1rem; padding: 0.6rem 0.9rem; border-radius: 8px; border: 1px solid var(--border); }
.ts-turn.ts-user { background: rgba(120,120,180,0.08); }
.ts-turn.ts-asst { background: rgba(120,180,120,0.06); }
.ts-role { font-weight: 600; font-size: 0.85rem; margin-bottom: 0.4rem; opacity: 0.8; }
.ts-text { white-space: pre-wrap; word-break: break-word; background: transparent !important; padding: 0 !important; margin: 0.3rem 0; font-family: inherit; }
.ts-think { margin: 0.3rem 0; font-size: 0.85rem; color: var(--muted); }
.ts-think summary { cursor: pointer; }
.ts-think pre { white-space: pre-wrap; word-break: break-word; }
.ts-tool { font-family: ui-monospace, monospace; font-size: 0.82rem; color: var(--muted); margin: 0.15rem 0; }
/* Issue18 Phase 2: form */
.q-card { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 1rem 1.2rem; margin-bottom: 1rem; }
.q-card .q-head { display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.6rem; }
.q-card .q-header { font-size: 0.75em; padding: 0.15rem 0.5rem; border-radius: 12px; background: var(--code-bg); color: var(--muted); }
.q-card .q-title { font-weight: 600; font-size: 1rem; }
.q-opt { display: flex; align-items: flex-start; gap: 0.6rem; padding: 0.6rem 0.7rem; border: 1px solid var(--border); border-radius: 6px; margin-bottom: 0.4rem; cursor: pointer; transition: background 0.1s; }
.q-opt:hover { background: var(--code-bg); }
.q-opt input { margin-top: 0.25rem; transform: scale(1.2); cursor: pointer; }
.q-opt-body .q-opt-label { font-weight: 500; }
.q-opt-body .q-opt-desc { font-size: 0.85em; color: var(--muted); margin-top: 0.15rem; }
.form-actions { display: flex; gap: 0.6rem; align-items: center; margin-top: 1rem; }
.btn-submit { background: var(--accent); color: white; border: none; padding: 0.6rem 1.4rem; border-radius: 6px; font-size: 0.95rem; cursor: pointer; }
.btn-submit:hover { filter: brightness(1.1); }
.btn-submit:disabled { background: var(--muted); cursor: not-allowed; }
.form-msg { font-size: 0.85em; color: var(--muted); }
.form-msg.ok { color: var(--accent); }
.form-msg.err { color: var(--danger); }
/* Issue26: answer paste-back placeholder */
.answer-placeholder { border: 1px solid var(--border); border-radius: 8px; padding: 1rem 1.2rem; background: var(--card); }
.answer-placeholder p { margin: 0.3rem 0; }
.answer-actions { display: flex; gap: 0.6rem; align-items: center; margin: 0.7rem 0; }
.copy-btn { background: var(--accent); color: white; border: none; padding: 0.45rem 0.9rem; border-radius: 5px; font-size: 0.9rem; cursor: pointer; }
.copy-btn:hover { filter: brightness(1.1); }
.copy-btn:disabled { background: var(--muted); cursor: not-allowed; }
.copy-msg { font-size: 0.85em; color: var(--muted); }
.copy-msg.ok { color: var(--accent); }
.copy-msg.err { color: var(--danger); }
.answer-json { background: var(--code-bg); padding: 0.7rem 1rem; border-radius: 6px; font-size: 0.85em; max-height: 320px; overflow: auto; white-space: pre-wrap; word-break: break-all; }
/* Issue: field type 확장 (text/textarea/number/slider/date) */
.q-field { display: flex; flex-direction: column; gap: 0.35rem; }
.q-field input[type=text], .q-field input[type=number], .q-field input[type=date], .q-field textarea {
  width: 100%; padding: 0.55rem 0.7rem; border: 1px solid var(--border); border-radius: 6px;
  background: var(--bg); color: var(--fg); font-size: 0.95rem; font-family: inherit;
}
.q-field textarea { min-height: 5rem; resize: vertical; }
.q-field input[type=range] { width: 100%; }
.q-field .q-slider-row { display: flex; align-items: center; gap: 0.7rem; }
.q-field .q-slider-val { min-width: 3rem; text-align: right; font-variant-numeric: tabular-nums; color: var(--accent); font-weight: 600; }
.q-field .q-hint { font-size: 0.8em; color: var(--muted); }
.q-required-mark { color: var(--danger); margin-left: 0.2rem; }
/* Issue19 Phase 3: dashboard widgets */
.dash-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 1rem; grid-auto-flow: row dense; align-items: start; }
/* Issue77 (글로벌 .claude#Issue91 짝): width:full 위젯 — 그리드 전폭 1컬럼 행 점유 */
.dash-grid > .w-full { grid-column: 1 / -1; }
.widget { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 1rem 1.2rem; }
.widget .w-title { font-weight: 600; font-size: 0.95rem; margin-bottom: 0.6rem; }
.widget.progress .bar { background: var(--border); height: 8px; border-radius: 4px; overflow: hidden; margin: 0.4rem 0; }
.widget.progress .bar-fill { background: var(--accent); height: 100%; transition: width 0.3s; }
.widget.progress .pct { font-size: 0.85em; color: var(--muted); }
.widget.table table { border-collapse: collapse; width: 100%; font-size: 0.9em; }
.widget.table th, .widget.table td { border: 1px solid var(--border); padding: 0.35rem 0.55rem; text-align: left; }
.widget.table th { background: var(--code-bg); }
.widget.checklist ul { list-style: none; padding: 0; margin: 0; }
.widget.checklist li { padding: 0.25rem 0; }
.widget.checklist li.done { color: var(--muted); text-decoration: line-through; }
.widget.text pre { background: var(--code-bg); padding: 0.6rem; border-radius: 4px; overflow-x: auto; margin: 0; }
.widget.unknown { color: var(--danger); font-style: italic; }
/* Issue24 Phase 1: chart/log/diff/timer/badge widgets */
.widget.chart svg { width: 100%; height: 60px; display: block; }
.widget.chart .chart-bar { fill: var(--accent); }
.widget.chart .chart-line { fill: none; stroke: var(--accent); stroke-width: 2; }
.widget.chart .chart-dot { fill: var(--accent); }
.widget.chart .chart-label { font-size: 0.85em; color: var(--muted); margin-top: 0.3rem; }
.widget.log .log-box { background: var(--code-bg); padding: 0.5rem; border-radius: 4px; font-family: monospace; font-size: 0.85em; max-height: 200px; overflow-y: auto; white-space: pre-wrap; }
.widget.log .log-line { padding: 0.1rem 0; border-bottom: 1px solid var(--border); }
.widget.log .log-line:last-child { border-bottom: none; }
.widget.diff .diff-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.6rem; }
.widget.diff .diff-col { background: var(--code-bg); padding: 0.5rem; border-radius: 4px; font-family: monospace; font-size: 0.85em; white-space: pre-wrap; overflow-x: auto; }
.widget.diff .diff-col.before { border-left: 3px solid #c33; }
.widget.diff .diff-col.after { border-left: 3px solid #2a2; }
.widget.diff .diff-label { font-size: 0.75em; color: var(--muted); margin-bottom: 0.3rem; }
.widget.timer .timer-value { font-size: 1.8em; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--accent); }
.widget.timer .timer-mode { font-size: 0.8em; color: var(--muted); }
.widget.badge { display: flex; align-items: center; gap: 0.6rem; }
.widget.badge .badge-dot { width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0; background: var(--muted); }
.widget.badge .badge-icon { width: 18px; height: 18px; border-radius: 50%; flex-shrink: 0; }  /* prj3#Issue438: icon 필드 렌더 */
.widget.badge .badge-label { font-weight: 500; }
.widget.badge.ok .badge-dot { background: #2a2; }
.widget.badge.warn .badge-dot { background: #d80; }
.widget.badge.err .badge-dot { background: #c33; }
.widget.badge.info .badge-dot { background: #29c; }
/* Issue24 Phase 3: actionable widget wrapper */
.widget-actionable { cursor: pointer; position: relative; transition: transform 0.1s, box-shadow 0.1s; }
.widget-actionable:hover { transform: translateY(-2px); box-shadow: 0 4px 8px rgba(0,0,0,0.2); }
.widget-actionable:hover::after { content: '↗'; position: absolute; top: 0.4rem; right: 0.6rem; color: var(--accent); font-size: 0.9em; opacity: 0.7; }
.widget-actionable.action-ok > .widget { outline: 2px solid #2a2; }
.widget-actionable.action-err > .widget { outline: 2px solid #c33; }
/* Issue50: dashboard 종료 컨트롤 버튼 */
.dash-controls { display: flex; gap: 0.6rem; margin: 0.5rem 0 1rem; flex-wrap: wrap; }
.dash-ctrl { padding: 0.4rem 0.8rem; border-radius: 4px; cursor: pointer; font-size: 0.85em; border: 1px solid; }
.dash-ctrl.stop { background: #c33; color: white; border-color: #c33; }
.dash-ctrl.stop:hover { background: #a22; }
.dash-ctrl.kill { background: #555; color: white; border-color: #555; }
.dash-ctrl.kill:hover { background: #333; }
.dash-ctrl.refresh { background: #2a6; color: white; border-color: #2a6; }
.dash-ctrl.refresh:hover { background: #185; }
.dash-ctrl:disabled { opacity: 0.5; cursor: not-allowed; }
/* Issue63: dashboard status 배지 + 메타 칩 — runner 생존 가시화 */
.dash-head { display: flex; align-items: center; gap: 0.8rem; flex-wrap: wrap; margin: 0 0 0.5rem; }
.dash-head h2 { margin: 0; }
.dash-status { font-size: 0.82em; font-weight: 600; padding: 0.25rem 0.75rem; border-radius: 999px; border: 1px solid; white-space: nowrap; }
.dash-status.st-running { background: rgba(42,138,42,0.13); color: #2a8a2a; border-color: #2a8a2a; }
.dash-status.st-stopped { background: rgba(204,51,51,0.13); color: #cc3333; border-color: #cc3333; }
.dash-status.st-done    { background: rgba(41,108,221,0.13); color: #296cdd; border-color: #296cdd; }
.dash-status.st-unknown { background: var(--code-bg); color: var(--muted); border-color: var(--border); }
.dash-status .st-deadnote { margin-left: 0.45rem; font-weight: 700; }
.dash-meta { display: flex; gap: 0.4rem; flex-wrap: wrap; margin: 0 0 0.95rem; }
.dash-meta .chip { font-size: 0.74em; color: var(--muted); background: var(--code-bg); border: 1px solid var(--border); border-radius: 4px; padding: 0.16rem 0.5rem; font-family: monospace; }
</style>
</head>
<body>
<header class="sess"><h1>📁 {NAME} — session <code>{SID}</code></h1><span class="hdr-right"><span class="meta">mode <span id="mode-tag">?</span></span><button class="gc-btn" data-gc title="세션 GC — 세션·터미널 pane 강제 종료">🗑 세션 GC</button></span></header>
<div class="status" id="status">초기 로드 중...</div>
<main id="content"><em>대기 중...</em></main>
<footer class="sess-foot"><button class="gc-btn" data-gc title="세션 GC — 세션·터미널 pane 강제 종료">🗑 세션 GC</button></footer>
<script>
const CWD_HASH = "{CWD_HASH}";
const SID = "{SID}";
const TOKEN = "{TOKEN}";
const CWD_Q = "{CWD_Q}";
const NAME_LABEL = (document.querySelector('header.sess h1') || {}).textContent || 'session';
// Issue29 Phase 6: PREVIEW mode (ephemeral, no SSE, no broadcast)
const PREVIEW = "{PREVIEW}" === "1";
// Issue28 fix: string concat (Python .replace 가 ${CWD_HASH} 의 {CWD_HASH} 도 치환하여 $ea6aeb24 되는 버그 회피)
const ROOT_PREFIX = PREVIEW ? '/preview/' : '/s/';
const DATA_URL = ROOT_PREFIX + CWD_HASH + '/' + SID + '/data?token=' + encodeURIComponent(TOKEN);
const ANSWER_URL = '/s/' + CWD_HASH + '/' + SID + '/answer?token=' + encodeURIComponent(TOKEN);
const ACTION_URL = '/s/' + CWD_HASH + '/' + SID + '/action?token=' + encodeURIComponent(TOKEN);
const SSE_URL = '/events?cwd=' + CWD_Q + '&token=' + encodeURIComponent(TOKEN) + '&sid=' + encodeURIComponent(SID);
const statusEl = document.getElementById('status');
const contentEl = document.getElementById('content');
const modeEl = document.getElementById('mode-tag');

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function parseJSON(s) {
  if (typeof s !== 'string') return s;
  try { return JSON.parse(s); } catch (e) { return null; }
}

""" + FORM_JS + WIDGET_JS + DASHBOARD_JS + r"""

let lastSig = null;
// ___pm Issue82: reload() 가 status 를 갱신할 때 SSE 연결 상태를 존중.
// 종전엔 reload() 성공 시 무조건 'status connected' 로 덮어써, polling fallback 이
// 3초마다 reload() 를 돌리면 SSE 끊김 배지(🟡/🔴)가 즉시 사라졌다.
let connState = 'sse';  // 'sse' | 'polling' | 'error' — setStatus() 가 동기 갱신
// prj3#Issue737: /data 가 ended=true 를 내면(종료 세션 transcript 폴백) 상태줄을 고정한다 —
//   SSE 배지·갱신 시각이 «세션 종료됨» 을 덮어쓰면 사용자는 다시 응답을 기다리게 된다.
let sessionEnded = false;
let sessionEndedAt = '';
function showRefreshed(prefix) {
  const t = new Date().toLocaleTimeString();
  if (sessionEnded) {
    statusEl.textContent = '☠️ 세션 종료됨 · transcript 보기' + (sessionEndedAt ? ' · 마지막 기록 ' + sessionEndedAt : '');
    statusEl.className = 'status error';
    return;
  }
  if (connState === 'polling') {
    statusEl.textContent = '🟡 SSE 끊김 · polling · ' + prefix + ' ' + t;
    statusEl.className = 'status polling';
  } else if (connState === 'error') {
    statusEl.textContent = '🔴 SSE 끊김 · ' + prefix + ' ' + t;
    statusEl.className = 'status error';
  } else {
    statusEl.textContent = '🟢 ' + prefix + ' ' + t;
    statusEl.className = 'status connected';
  }
}
async function reload(force) {
  try {
    const r = await fetch(DATA_URL + '&_=' + Date.now(), {cache: 'no-store'});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const d = await r.json();
    const sig = (d.mode || '?') + '|' + (d.content || '');
    if (!force && sig === lastSig) {
      showRefreshed('확인');
      return;
    }
    lastSig = sig;
    // prj3#Issue737: 종료 세션(transcript 폴백) — 상태 문구를 고정하고 GC 를 끈다
    sessionEnded = !!d.ended;
    if (sessionEnded && d.ended_at) sessionEndedAt = new Date(d.ended_at * 1000).toLocaleString();
    // Issue280: GC 대상 정보(live_pid/gc_meta) 없는 구세션은 버튼 비활성
    if (typeof d.can_gc !== 'undefined') setGcEnabled(!!d.can_gc);
    modeEl.textContent = d.mode || '?';
    if (d.mode === 'A') {
      contentEl.innerHTML = d.content || '<em>(빈 응답)</em>';
    } else if (d.mode === 'B') {
      contentEl.innerHTML = renderForm(d.content);
      const btn = document.getElementById('qa-submit');
      if (btn) btn.addEventListener('click', submitForm);
    } else if (d.mode === 'C') {
      contentEl.innerHTML = renderDashboard(d.content);
      // Issue29 Phase 6: progress 임계치 알림 (hysteresis)
      try { maybeNotifyProgress(parseJSON(d.content)); } catch (e) {}
      // 디스크 전용 대시보드(runner 가 파일만 갱신, sessions 미push)는 SSE reload 이벤트가
      // 발생하지 않아 SSE 정상 시 동결된다. dash interval 주기로 /data 를 자체 폴링해 라이브 유지.
      try { ensureDashPoll((parseJSON(d.content) || {}).interval); } catch (e) {}
    } else {
      contentEl.innerHTML = `<em>unknown mode: ${esc(d.mode)}</em>`;
    }
    showRefreshed('갱신');
  } catch (e) {
    statusEl.textContent = '❌ ' + e.message;
    statusEl.className = 'status error';
  }
}

reload();
// Issue24 Phase 4: SSE-only + es.onerror polling fallback (status 표시 🟢🟡🔴)
let pollingId = null;
// 디스크 전용 대시보드 전용 주기 폴링 — SSE 연결 여부와 무관하게 dash interval 마다
// /data 재fetch. reload() 의 sig 디듑으로 변화 없으면 재렌더 생략(저비용).
let dashPollId = null;
function ensureDashPoll(sec) {
  if (PREVIEW || dashPollId) return;
  const ms = Math.max(5, Number(sec) || 10) * 1000;
  dashPollId = setInterval(() => reload(), ms);
}
function setStatus(state, text) {
  statusEl.classList.remove('connected', 'polling', 'error');
  let icon = '🔴';
  if (state === 'connected') { icon = '🟢'; statusEl.classList.add('connected'); connState = 'sse'; }
  else if (state === 'polling') { icon = '🟡'; statusEl.classList.add('polling'); connState = 'polling'; }
  else { icon = '🔴'; statusEl.classList.add('error'); connState = 'error'; }
  statusEl.textContent = icon + ' ' + text;
}
function startPolling() {
  if (pollingId) return;
  setStatus('polling', 'SSE 끊김 — polling 3s fallback');
  pollingId = setInterval(() => reload(), 3000);
}
function stopPolling() {
  if (pollingId) { clearInterval(pollingId); pollingId = null; }
}
// Issue258: Page Visibility 게이팅 — 백그라운드 탭은 SSE 연결을 반납한다.
//   Chrome HTTP/1.1 호스트당 6연결 상한 → hub 탭 여러 개면 SSE 포화 → 렌더러 크래시.
//   hidden = 연결 close(반납), visible 복귀 = 재연결 + reload(백그라운드 누락분 수거).
//   "여러 탭" 대부분은 hidden → 활성 SSE ≈ hub-shell(1)+가시 doc(≈1) → 상한 도달 불가.
let es = null;
function openSSE() {
  if (PREVIEW || es) return;
  try {
    es = new EventSource(SSE_URL);
    es.addEventListener('reload', () => reload(true));
    es.addEventListener('session_update', () => reload(true));
    // Issue280: 다른 탭/hub 에서 이 세션이 GC 되면 즉시 terminated 표시
    es.addEventListener('session_terminated', ev => {
      let m = '';
      try { m = (JSON.parse(ev.data) || {}).method || ''; } catch (e) {}
      markTerminated(m);
    });
    es.onopen = () => { setStatus('connected', 'SSE 연결됨'); stopPolling(); };
    es.onerror = () => { setStatus('error', 'SSE error — reconnect 대기'); startPolling(); };
  } catch (e) {
    console.warn('SSE failed, polling only:', e);
    startPolling();
  }
}
function closeSSE() {
  if (es) { try { es.close(); } catch (_) {} es = null; }
}
if (PREVIEW) {
  setStatus('connected', 'PREVIEW (정적 · TTL ' + 60 + 's)');
} else {
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') { closeSSE(); stopPolling(); }
    else { openSSE(); reload(true); }
  });
  // Issue258(재수정): iframe 재네비/탭 닫기로 이 doc 이 폐기되기 직전 SSE·polling 을 명시적
  //   반납. 노드 swap 과 함께 detached document 누수를 확정 차단(렌더러 CHECK abort 방지).
  window.addEventListener('pagehide', () => { closeSSE(); stopPolling(); });
  if (document.visibilityState !== 'hidden') { openSSE(); }
}
// Issue29 Phase 6: Notification API — progress widget 임계치(50/80/100%) hysteresis 알림
const NOTIFY_THRESHOLDS = [50, 80, 100];
let progressNotified = {};  // widget_index -> highest threshold already notified
if (!PREVIEW && typeof Notification !== 'undefined' && Notification.permission === 'default') {
  try { Notification.requestPermission().catch(() => {}); } catch (e) {}
}
function maybeNotifyProgress(data) {
  if (PREVIEW) return;
  if (!data || !Array.isArray(data.widgets)) return;
  if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return;
  data.widgets.forEach((w, i) => {
    if (!w || w.type !== 'progress') return;
    const v = typeof w.value === 'number' ? w.value : 0;
    const key = String(i);
    const lastTh = progressNotified[key] || 0;
    for (const th of NOTIFY_THRESHOLDS) {
      if (v >= th && lastTh < th) {
        progressNotified[key] = th;
        const title = (data.title || NAME_LABEL) + ' — ' + th + '%';
        const body = (w.title || ('widget#' + i)) + ': ' + Math.round(v) + '%';
        try { new Notification(title, {body: body, tag: CWD_HASH + ':' + SID + ':' + key + ':' + th}); }
        catch (e) {}
      }
    }
  });
}
// Issue24 Phase 1: timer 위젯 live tick
function tickTimers() {
  const now = Date.now() / 1000;
  document.querySelectorAll('.widget.timer').forEach(el => {
    const startTs = parseFloat(el.dataset.startTs) || 0;
    const mode = el.dataset.mode || 'up';
    const target = parseFloat(el.dataset.target) || 0;
    let sec;
    if (mode === 'down' && target) sec = Math.max(0, target - now);
    else sec = now - startTs;
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = Math.floor(sec % 60);
    const valEl = el.querySelector('.timer-value');
    if (valEl) valEl.textContent = (h > 0 ? h + ':' : '') + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
  });
}
setInterval(tickTimers, 1000);
// Issue280: 세션 GC 버튼 — action_type=terminate POST. GC 주목적(가비지 세션·pane 정리),
//   memo 는 실전달 없이 서버 레코드(session-gc.jsonl·inbox)로만 저장(향후 분석용).
let gcDone = false;
function setGcEnabled(on) {
  if (gcDone) return;
  document.querySelectorAll('[data-gc]').forEach(b => {
    b.disabled = !on;
    b.title = on ? '세션 GC — 세션·터미널 pane 강제 종료'
                 : 'GC 대상 정보 없음 (live_pid/gc_meta 미등록 구세션)';
  });
}
function resetGcButtons() {
  document.querySelectorAll('[data-gc]').forEach(b => { b.disabled = false; b.textContent = '🗑 세션 GC'; });
}
function markTerminated(method) {
  gcDone = true;
  document.querySelectorAll('[data-gc]').forEach(b => { b.disabled = true; b.textContent = '☠️ terminated'; });
  setStatus('error', '☠️ 세션 종료됨' + (method ? ' (' + method + ')' : ''));
  closeSSE(); stopPolling();
}
function gcSession() {
  if (gcDone) return;
  if (!window.confirm('이 세션과 터미널 pane 을 강제 종료(GC)할까요?\n' + NAME_LABEL)) return;
  const memo = window.prompt('종료 메모 (선택 — 분석용 기록)', '') || '';
  document.querySelectorAll('[data-gc]').forEach(b => { b.disabled = true; b.textContent = '⏳ GC 중...'; });
  fetch(ACTION_URL, {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({action_type: 'terminate', message: memo})
  }).then(r => r.json().then(j => ({httpOk: r.ok, j})))
    .then(({httpOk, j}) => {
      if (httpOk && j.ok) { markTerminated(j.method); }
      else { alert('GC 실패: ' + (j.error || JSON.stringify(j))); resetGcButtons(); }
    })
    .catch(e => { alert('GC 요청 실패: ' + e); resetGcButtons(); });
}
if (PREVIEW) {
  document.querySelectorAll('[data-gc]').forEach(b => { b.style.display = 'none'; });
} else {
  document.querySelectorAll('[data-gc]').forEach(b => b.addEventListener('click', gcSession));
}
</script>
</body>
</html>
"""
