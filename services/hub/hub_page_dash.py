"""hub_page_dash.py — hub 홈 대시보드(`/hub`) HTML 템플릿

Issue696 U0-a (설계 _doc_arch/hub-server-modules.md 2.2): server.py 에서 **줄 그대로** 옮긴 정적 상수 모듈.
로직 0. server.py 는 `from hub_page_dash import …` 로 같은 이름을 재노출한다 — 테스트·참조처는 `server.<이름>` 그대로.
"""


HUB_HTML = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<link rel="icon" href="/fpm-icon.png">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>fPm Hub</title>
<script>
/* Issue616_2: 탭 제목 고정 — 외부 스크립트·확장이 <title> 을 마지막 이벤트 문구로 덮어도 되돌린다. */
window.__hubTitleLock = "fPm Hub";
(function(){
  var el = document.querySelector("title");
  if (!el) return;
  new MutationObserver(function(){
    if (document.title !== window.__hubTitleLock) document.title = window.__hubTitleLock;
  }).observe(el, {childList:true, characterData:true, subtree:true});
})();
</script>
<style>
.hub-purpose { margin:6px 0 2px; font-size:.88em; color:var(--muted); }
/* Issue28: 흰색 배경 고정. @media prefers-color-scheme dark override 제거 (다중 탭 일관성). */
:root { --fg:#111; --bg:#fff; --muted:#666; --border:#ddd; --card:#fafafa; --code-bg:#f0f0f0; }
* { box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif;
  background: var(--bg); color: var(--fg); margin: 0; padding: 0; line-height: 1.5; }
header { background: {HUB_HEADER_GRAD}; color: white; padding: 1rem 1.5rem;
  display: flex; justify-content: space-between; align-items: center; gap: 1rem; }
header .hub-logo { height: 3em; flex: 0 0 auto; }
/* Issue242: 서버 이모지 로고 — fPm 아이콘(img) 대체. img 3em 높이에 맞춤. */
header .hub-logo.hub-emoji { height: auto; font-size: 2.5rem; line-height: 1; display: flex; align-items: center;
  filter: drop-shadow(0 1px 2px rgba(0,0,0,0.3)); }
header .header-text { display: flex; flex-direction: column; flex: 1 1 auto; min-width: 0; }
header h1 { margin: 0; font-size: 1.3rem; }
header h1 #hub-headline { font-weight: 400; opacity: 0.92; font-size: 0.92em; }
header .sub { font-size: 0.85em; opacity: 0.9; margin-top: 0.3rem; }
/* Issue87: 중요 이벤트 칩 — 중요도 결정 모듈 산출(important_events) 렌더 */
.imp-chip { display: inline-block; margin: 0.15rem 0.35rem 0.15rem 0; padding: 0.14rem 0.55rem;
  border-radius: 11px; font-size: 0.95em; line-height: 1.45; text-decoration: none; white-space: nowrap;
  max-width: 100%; overflow: hidden; text-overflow: ellipsis; vertical-align: middle; }
.imp-chip.imp-critical { background: #d33; color: #fff; }
.imp-chip.imp-warning { background: #e8a020; color: #fff; }
.imp-chip.imp-info { background: rgba(255,255,255,0.2); color: #fff; border: 1px solid rgba(255,255,255,0.45); }
a.imp-chip:hover { filter: brightness(1.12); }
span.imp-chip { cursor: pointer; }
span.imp-chip:hover { filter: brightness(1.12); }
.imp-chip-wrap { display: inline-flex; align-items: center; margin: 0.15rem 0.35rem 0.15rem 0; }
.imp-chip-wrap .imp-chip { margin: 0; }
.imp-dismiss { background: none; border: none; color: inherit; cursor: pointer; padding: 0 0.1rem 0 0.2rem; opacity: 0.65; font-size: 0.88em; line-height: 1; }
.imp-dismiss:hover { opacity: 1; }
.imp-none { opacity: 0.82; }
.btn-project-list { flex: none; background: rgba(255,255,255,0.18); border: 1px solid rgba(255,255,255,0.55);
  color: white; padding: 0.5rem 0.95rem; border-radius: 6px; font-size: 0.85em; cursor: pointer; white-space: nowrap; }
.btn-project-list:hover { background: rgba(255,255,255,0.34); }
/* Issue293: 🌳 Tree 는 <a>(fpmOpenInShell 경유) — <button> 과 높이·정렬을 맞춘다. */
a.btn-project-list { text-decoration: none; display: inline-flex; align-items: center; line-height: 1.2; }
.header-actions { display: flex; align-items: center; gap: 0.4rem; flex-shrink: 0; }
.btn-settings { flex: none; background: transparent; border: none;
  color: white; padding: 0.4rem 0.5rem; border-radius: 6px; font-size: 1.1em; cursor: pointer; line-height: 1; }
.btn-settings:hover { background: rgba(255,255,255,0.2); }
/* 설정 모달 헤더 KO/EN 뷰 토글 (다국어 보기 — 저장값 미변경, 기본=서버 language) */
.set-lang { display: inline-flex; border: 1px solid rgba(255,255,255,0.55); border-radius: 6px; overflow: hidden; margin-right: 0.6rem; }
.set-lang button { background: transparent; border: none; color: #fff; padding: 0.12rem 0.55rem; font-size: 0.72em; font-weight: 700; cursor: pointer; line-height: 1.7; }
.set-lang button.active { background: rgba(255,255,255,0.92); color: #333; }
/* Issue168: 설정 모달 (3탭) */
/* Issue205/207: 탭바를 modal-body 밖(head 직후 비스크롤 형제)에 배치 → 자연 고정. 음수마진 sticky 폐기 */
.set-tabs { display: flex; gap: 0.3rem; border-bottom: 1px solid var(--border);
  background: var(--bg); padding: 0 1.1rem; flex: 0 0 auto; }
.set-tab { background: transparent; border: none; border-bottom: 2px solid transparent; color: var(--muted);
  padding: 0.5rem 0.9rem; font-size: 0.95em; cursor: pointer; }
.set-tab:hover { color: var(--fg); }
.set-tab.active { color: var(--fg); border-bottom-color: hsl(220,80%,55%); font-weight: 600; }
/* Issue: 탭 전환 시 모달 높이 점프 제거 — 3 pane 을 같은 grid cell 에 적층하여
   숨은 pane 도 높이를 점유 → modal-body 높이 = 가장 높은 탭 기준으로 고정 */
.set-pane { grid-area: 1 / 1; visibility: hidden; }
.set-pane.active { visibility: visible; }
/* 키 라벨 좌측정렬 + 컨트롤 42% 컬럼 이후 배치 · 행 높이 균일 (Issue261) */
.set-row { display: flex; flex-wrap: wrap; align-items: center; gap: 0.25rem 0.7rem; padding: 0.6rem 0; border-bottom: 1px dashed var(--border); min-height: 2.6em; }
.set-row:last-child { border-bottom: none; }
.set-row label.set-key { flex: 0 0 42%; text-align: left; font-family: ui-monospace, monospace; font-size: 0.9em; }
/* Issue208: 키의 `_` 를 배경색과 동색으로 숨김(비가시). 문자 유지 → 복붙 시 실제 키명 보존 */
.set-row label.set-key .set-us { color: var(--bg); }
/* 기본값에서 변경된 항목 연필 마커 (라벨 우측 = 중심선 옆) */
.set-row label.set-key .set-pencil { color: #c60; margin-left: 0.35em; font-size: 0.92em; cursor: help; }
.set-row .set-input { flex: 0 0 auto; min-height: 1.9em; display: inline-flex; align-items: center; gap: 0.3rem; }
.set-row .set-input input[type=number] { width: 7em; }
.set-row .set-input input[type=text] { width: 22em; max-width: 100%; }
.set-row .set-input select, .set-row .set-input input { padding: 0.25rem 0.4rem; border: 1px solid var(--border);
  border-radius: 5px; background: var(--bg); color: var(--fg); font-size: 0.9em; }
/* Issue196: 설명을 컨트롤 아래 전체폭(2행)으로 — 단어당 줄바꿈 깨짐 해소 */
.set-row .set-desc { flex: 0 0 auto; display: inline-flex; align-items: center; justify-content: center;
  width: 1.35em; height: 1.35em; font-size: 0.78em; font-weight: 700; color: var(--muted);
  border: 1px solid var(--border); border-radius: 50%; cursor: help; user-select: none; }
.set-row .set-badge { flex: 0 0 auto; margin-left: auto; font-size: 0.72em; padding: 0.05rem 0.4rem; border-radius: 9px; white-space: nowrap; }
.set-badge.b-auto { background: #d3f0d3; color: #1a5d1a; }
.set-badge.b-hook { background: #d0e4f7; color: #134a78; }
.set-badge.b-restart { background: #fbe3c5; color: #8a4b08; }
.set-badge { cursor: help; }
/* Issue168: 배지 hover 즉시 풍선 도움말 (position:fixed → modal-body overflow 비절단, 배지 위쪽 표시) */
#set-tip { position: fixed; z-index: 3000; max-width: 270px; background: #222; color: #fff;
  padding: 0.5rem 0.7rem; border-radius: 7px; font-size: 0.8rem; line-height: 1.55; text-align: left;
  box-shadow: 0 6px 20px rgba(0,0,0,0.35); pointer-events: none; white-space: normal; }
#set-tip[hidden] { display: none; }
#set-tip::after { content: ''; position: absolute; top: 100%; border: 7px solid transparent;
  border-top-color: #222; left: var(--tip-arrow, 50%); transform: translateX(-50%); }
/* 토글 스위치 */
.set-sw { width: 2.4em; height: 1.3em; border-radius: 999px; border: none; padding: 0; cursor: pointer;
  position: relative; background: rgba(128,128,128,0.45); transition: background 0.15s; }
.set-sw.on { background: #2ca02c; }
.set-sw .set-sw-knob { width: 1em; height: 1em; border-radius: 50%; background: #fff; position: absolute;
  top: 50%; transform: translateY(-50%); left: 0.15em; transition: left 0.15s; box-shadow: 0 1px 2px rgba(0,0,0,0.3); }
.set-sw.on .set-sw-knob { left: calc(100% - 1.15em); }
.set-warn { background: rgba(250,180,80,0.15); border: 1px solid rgba(200,120,20,0.4); border-radius: 6px;
  padding: 0.5rem 0.7rem; font-size: 0.8em; margin-bottom: 0.8rem; line-height: 1.5; }
.set-ok-btn { flex: none; background: #2ca02c; color: #fff; border: 1px solid #1a7a1a; border-radius: 5px;
  padding: 0.4rem 1.1rem; font-size: 0.95em; cursor: pointer; }
.set-ok-btn:hover { background: #1a7a1a; }
.set-ok-btn:disabled { opacity: 0.5; cursor: default; }
@media (prefers-color-scheme: dark) {
  .set-badge.b-auto { background: #1e3a1e; color: #8fd98f; }
  .set-badge.b-hook { background: #16314a; color: #8ec6f0; }
  .set-badge.b-restart { background: #4a3410; color: #e0a860; }
}
/* Project List 팝업 모달 */
.modal-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,0.5); z-index: 2000;
  display: flex; align-items: center; justify-content: center; }
.modal-backdrop[hidden] { display: none; }
.modal { background: var(--bg); border-radius: 10px; width: min(940px, 92vw); max-height: 86vh;
  display: flex; flex-direction: column; overflow: hidden; box-shadow: 0 10px 40px rgba(0,0,0,0.45); }
.modal-head { display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1.1rem;
  background: linear-gradient(90deg, hsl(220,60%,45%), hsl(280,60%,45%)); color: white; }
.modal-title { font-weight: 700; font-size: 1.05em; }
.modal-close { background: rgba(255,255,255,0.2); border: 1px solid rgba(255,255,255,0.45); color: white;
  width: 1.9em; height: 1.9em; border-radius: 50%; cursor: pointer; font-size: 0.9em; line-height: 1; }
.modal-close:hover { background: #c33; border-color: #c33; }
.modal-body { padding: 0.9rem 1.1rem; overflow-y: auto; }
/* 설정 모달 body: pane 적층(grid) → 탭 전환해도 높이 불변(가장 높은 탭 기준) */
#set-modal .modal-body { display: grid; align-items: start; }
.modal-foot { padding: 0.5rem 1.1rem; font-size: 0.78em; color: var(--muted); border-top: 1px solid var(--border);
  display: flex; justify-content: space-between; align-items: center; gap: 0.8rem; }
.pl-edit-btn { flex: none; background: #36c; color: white; border: 1px solid #258; border-radius: 4px;
  padding: 0.35rem 0.8rem; font-size: 1rem; cursor: pointer; }
.pl-edit-btn:hover { background: #258; }
/* Issue658 — Project List «요청 보내기»(선택한 prj 의 팀장 인박스) */
.pl-send { padding: 0.5rem 1.1rem; border-top: 1px solid var(--border); font-size: 0.85em;
  display: flex; flex-wrap: wrap; gap: 0.4rem 0.6rem; align-items: center; }
.pl-send-head { flex: 1 1 100%; color: var(--muted); }
.pl-send textarea { flex: 1 1 20rem; min-height: 2.6em; font: inherit; padding: 0.3rem 0.45rem;
  border: 1px solid var(--border); border-radius: 4px; background: var(--bg); color: var(--fg); }
.pl-send.off textarea, .pl-send.off button { opacity: 0.5; cursor: not-allowed; }
.pl-send-r { color: var(--muted); }
.cf-btn { flex: none; border-radius: 5px; padding: 0.4rem 1rem; font-size: 0.92em; cursor: pointer; }
.cf-cancel { background: var(--bg); color: var(--fg); border: 1px solid var(--border); }
.cf-cancel:hover { background: var(--code-bg); }
.cf-ok { background: #c33; color: #fff; border: 1px solid #a22; }
.cf-ok:hover { background: #a22; }
/* Issue590: Project List 는 넓게(1200px) + table-layout:fixed — 경로 code 가 줄바꿈되지 않아
   표가 모달보다 넓어지면 설명이 잘리고 Map 열이 밖으로 밀렸다. 열 폭은 colgroup 한 곳. */
#pl-modal .modal { width: min(1200px, 96vw); }
.pl-table { border-collapse: collapse; width: 100%; font-size: 0.86em; table-layout: fixed; }
.pl-table col.c-tgl { width: 3em; }
.pl-table col.c-id { width: 3.6em; }
.pl-table col.c-name { width: 15%; }
.pl-table col.c-dom { width: 2.4em; }
.pl-table col.c-path { width: 28%; }
.pl-table col.c-map { width: 3.4em; }
.pl-table td { overflow-wrap: anywhere; }
.pl-table th.pl-dom, .pl-table td.pl-dom { text-align: center; padding-left: 0.2rem; padding-right: 0.2rem; }
.pl-table td.pl-path code { overflow-wrap: anywhere; word-break: break-all; }
.pl-table td.pl-desc { white-space: normal; }
/* 정렬 헤더: 클릭 가능 표시 + 방향 화살표 */
.pl-table th.pl-sortable { cursor: pointer; user-select: none; white-space: nowrap; }
.pl-table th.pl-sortable:hover { background: color-mix(in srgb, var(--code-bg) 70%, #36c 30%); }
.pl-table th.pl-sort-asc::after { content: ' ▲'; font-size: 0.75em; opacity: 0.8; }
.pl-table th.pl-sort-desc::after { content: ' ▼'; font-size: 0.75em; opacity: 0.8; }
.pl-table th, .pl-table td { border: 1px solid var(--border); padding: 0.35rem 0.55rem; text-align: left; vertical-align: top; }
.pl-table th { background: var(--code-bg); position: sticky; top: 0; }
.pl-table tbody tr { cursor: pointer; }
/* Issue370: hover 행 전체를 그 프로젝트 색으로. Issue368 로 색이 Map 셀 배경이 된 뒤,
   기존 파란 hover 는 한 행을 두 색으로 쪼개 보이게 했다. 색은 `<tr>` 의 `--pl-color` 한 곳에
   싣고 셀은 그것을 읽기만 한다 — 셀마다 인라인을 반복하면 같은 값이 7군데로 흩어진다.
   색 미지정 프로젝트는 fallback 으로 종전 파란 hover 를 그대로 쓴다. */
.pl-table tbody tr:hover td { background: var(--pl-color, #e8eef9); }
.pl-table tbody tr.pl-sel td { background: #d4e2fb; box-shadow: inset 3px 0 0 hsl(220,80%,50%); }
/* 선택 행도 hover 는 프로젝트 색 — 선택 표식은 배경이 아니라 좌측 box-shadow 바가 담당한다 */
.pl-table tbody tr.pl-sel:hover td { background: var(--pl-color, #c7d8f7); }
.pl-table td.pl-id { font-weight: 700; font-size: 1.15em; text-align: center;
  font-variant-numeric: tabular-nums; background: var(--card); white-space: nowrap; }
/* htm 자동 모드 off 프로젝트: 번호 셀 회색 배경(gray 10%) */
.pl-table tr.htm-off td.pl-id { background: rgba(128,128,128,0.10); color: var(--muted); }
/* htm on/off 토글 버튼 (번호 왼쪽 좁은 컬럼) */
.pl-table th.pl-toggle, .pl-table td.pl-toggle { width: 2.4em; text-align: center; padding: 0.25rem 0.3rem; }
.pl-table th.pl-toggle { font-size: 0.82em; font-weight: 600; opacity: 0.75; }
.htm-tgl { width: 1.85em; height: 1.05em; border-radius: 999px; border: none; padding: 0; cursor: pointer;
  position: relative; display: inline-flex; align-items: center; transition: background 0.15s; vertical-align: middle; }
.htm-tgl.on { background: #2ca02c; }
.htm-tgl.off { background: rgba(128,128,128,0.45); }
.htm-tgl.mixed { background: linear-gradient(90deg, #2ca02c 50%, rgba(128,128,128,0.45) 50%); }
.htm-tgl.mixed .htm-tgl-knob { left: 50%; transform: translate(-50%, -50%); }
.pl-table th.pl-toggle .pl-toggle-lbl { font-size: 0.82em; font-weight: 600; opacity: 0.75; margin-top: 0.15em; line-height: 1; }
.htm-tgl .htm-tgl-knob { width: 0.8em; height: 0.8em; border-radius: 50%; background: #fff; position: absolute;
  top: 50%; transform: translateY(-50%); transition: left 0.15s; box-shadow: 0 1px 2px rgba(0,0,0,0.3); }
.htm-tgl.on .htm-tgl-knob { left: calc(100% - 0.95em); }
.htm-tgl.off .htm-tgl-knob { left: 0.15em; }
.htm-tgl:focus-visible { outline: 2px solid #36c; outline-offset: 1px; }
.pl-table td.pl-path code { font-size: 0.92em; background: var(--code-bg); padding: 0.05rem 0.3rem; border-radius: 3px; }
/* Issue368: Project List 마지막 컬럼 = `Map`. 색은 스와치를 없애고 셀 배경으로 내렸다
   (인라인 style 이라 행 hover/선택 배경보다 우선 — 색이 계속 보인다).
   아이콘 3단 가시성: 보유 0.85(카드 .issue-map 과 동일) / 미보유 0.22 무채색 / hover 1.0 확대. */
.pl-table td.pl-map { text-align: center; width: 3em; padding: 0.2rem 0.3rem; }
.pl-map-ico { display: inline-block; font-size: 1.15em; line-height: 1.4; text-decoration: none;
  opacity: 0.85; transition: opacity 0.12s, transform 0.12s; }
.pl-map-ico.none { opacity: 0.22; filter: grayscale(1); cursor: default; }
/* stale 은 카드(0.5/grayscale .6)보다 덜 흐리게 둔다 — 카드는 한 장을 볼 때의 표식이지만
   표에서는 바로 아래 행의 '맵 없음'(0.22) 과 나란히 놓이므로, 카드 값 그대로면 두 상태가
   같은 회색 덩어리로 읽힌다. 판정 자체는 카드와 동일 필드를 쓴다(표현만 다름). */
.pl-map-ico.stale { filter: grayscale(0.4); opacity: 0.62; }
.pl-table td.pl-map:hover .pl-map-ico, .pl-map-ico:hover { opacity: 1; filter: none; transform: scale(1.25); }
.pl-map-ico:focus-visible { outline: 2px solid #36c; outline-offset: 1px; }
/* Issue42: hub 2-컬럼 — .hub-main(2fr) + .hub-feed(1fr) */
main { padding: 1.5rem; max-width: 1600px; margin: 0 auto; display: flex; gap: 1rem; align-items: flex-start; }
.hub-main { flex: 2; min-width: 0; }
.status-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem; font-size: 0.9em; color: var(--muted); }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 1.4rem; }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 8px; overflow: hidden; transition: transform 0.15s; }
.card:hover { transform: translateY(-2px); }
/* Issue28: peacock.color (파스텔) → 어두운 글자 기본 */
.card-head { padding: 0.6rem 0.9rem; color: #1a1a1a; display: flex; justify-content: space-between; align-items: center; }
.card-head .name { font-weight: 600; font-size: 0.95em; }
.card-head .name code { color: var(--fg); background: rgba(255,255,255,0.7); padding: 0.05rem 0.35rem; border-radius: 3px; font-size: 0.85em; }
.card-head .badge { background: rgba(0,0,0,0.12); color: #1a1a1a; padding: 0.15rem 0.5rem; border-radius: 12px; font-size: 0.75em; }
.card-head .head-right { display: flex; align-items: center; gap: 0.35rem; }
.card-head .card-close { width: 1.6em; height: 1.6em; padding: 0; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; border: 1px solid rgba(0,0,0,0.18); background: rgba(255,255,255,0.55); color: #1a1a1a; cursor: pointer; font-size: 0.85em; line-height: 1; }
.card-head .card-close:hover { background: #c33; color: white; border-color: #c33; }
.card-head .card-close:disabled { opacity: 0.5; cursor: not-allowed; }
.card-head .qa-icon { font-size: 0.95em; font-weight: 700; line-height: 1; }
.card-head .qa-icon.ok { color: #1a7f1a; }
.card-head .qa-icon.err { color: #c00; }
.card-head .qa-icon.pending { color: #1a1a1a; opacity: 0.65; }
.card-body { padding: 0.8rem 0.9rem; }
.dash-title { font-weight: 500; margin-bottom: 0.4rem; }
/* Issue69: htm-doc 카드 헤드 우측 날짜 */
.card-head .card-date { font-size: 0.72em; opacity: 0.85; white-space: nowrap; }
/* Issue70: htm-doc 카드 본문 2줄 요약 */
.card-summary { font-size: 0.82em; color: var(--muted); margin-bottom: 0.5rem;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; line-height: 1.4; }
.card.htm-doc.expanded .card-summary { -webkit-line-clamp: unset; display: block; overflow: visible; }
.card.htm-doc.expanded { box-shadow: 0 0 0 2px hsl(273,60%,55%); }
.progress-wrap { background: var(--border); height: 6px; border-radius: 3px; overflow: hidden; margin: 0.5rem 0; }
.progress-bar { height: 100%; background: hsl(140,60%,45%); transition: width 0.3s; }
.meta { font-size: 0.8em; color: var(--muted); display: flex; justify-content: space-between; }
/* Issue69: htm-doc 카드 actions 행 파일명 (열기 버튼 옆) */
.actions .doc-fname { font-size: 0.76em; color: var(--muted); align-self: center;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.actions { margin-top: 0.6rem; display: flex; gap: 0.4rem; }
.actions a, .actions button { font-size: 0.8em; padding: 0.3rem 0.6rem; border-radius: 4px; border: 1px solid var(--border); background: var(--bg); color: var(--fg); cursor: pointer; text-decoration: none; white-space: nowrap; flex-shrink: 0; }
.actions a:hover { background: var(--card); }
/* Issue169: 열기(↗) 이모지 버튼 + 🆚 세션 버튼 */
.actions .doc-open { font-size: 1em; line-height: 1; }
.actions .doc-sess { font-weight: 600; }
.actions .stop { background: #c33; color: white; border-color: #c33; }
.actions .stop:hover { background: #a22; }
.actions .approve-btn { background: #e8a020; color: white; border-color: #c8861a; font-weight: 600; }
.actions .approve-btn:hover { background: #c8861a; }
.actions .approve-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.actions .card-close { margin-left: auto; color: var(--muted); width: 1.7em; height: 1.7em; padding: 0; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; line-height: 1; }
.actions .card-close:hover { background: #c33; color: white; border-color: #c33; }
.actions .card-close:disabled { opacity: 0.5; cursor: not-allowed; }
.empty { color: var(--muted); padding: 2rem; text-align: center; font-style: italic; }
.no-dash { color: var(--muted); font-style: italic; font-size: 0.9em; }
.error-bar { background: #fee; color: #800; padding: 0.5rem 0.9rem; border-radius: 4px; margin-bottom: 1rem; display: none; }
.hub-controls { display: flex; gap: 0.8rem; align-items: center; }
.hub-controls .btn-rescan { background: #36c; color: white; border: 1px solid #258; border-radius: 4px; padding: 0.3rem 0.7rem; font-size: 0.85em; cursor: pointer; }
.hub-controls .btn-rescan:hover { background: #258; }
.hub-controls .btn-rescan:disabled { background: var(--muted); border-color: var(--muted); cursor: not-allowed; }
.section-title .btn-zombie { margin-left: 0.6rem; background: #8a4; color: #fff; border: 1px solid #693; border-radius: 4px; padding: 0.2rem 0.6rem; font-size: 0.82em; cursor: pointer; font-weight: 600; }
.section-title .btn-zombie:hover { background: #693; }
.section-title .btn-zombie:disabled { background: var(--muted); border-color: var(--muted); cursor: not-allowed; }
.dash-section-bar { display: flex; align-items: center; justify-content: space-between; margin: 0.5rem 0 0.4rem; }
.dash-section-bar .section-title { margin: 0; }
.dash-controls { display: flex; gap: 0.8rem; align-items: center; }
.dash-controls label { font-size: 0.85em; color: var(--muted); }
.dash-controls select { background: var(--card); color: var(--fg); border: 1px solid var(--border); border-radius: 4px; padding: 0.2rem 0.4rem; font-size: 0.85em; }
.dash-controls .btn-clear { background: #d80; color: white; border: 1px solid #b60; border-radius: 4px; padding: 0.3rem 0.7rem; font-size: 0.85em; cursor: pointer; }
.dash-controls .btn-clear:hover { background: #b60; }
.dash-controls .btn-clear:disabled { background: var(--muted); border-color: var(--muted); cursor: not-allowed; }
.toast { position: fixed; bottom: 1.5rem; right: 1.5rem; background: #333; color: white; padding: 0.7rem 1rem; border-radius: 6px; font-size: 0.9em; opacity: 0; transition: opacity 0.2s; z-index: 1000; max-width: 360px; }
.toast.show { opacity: 0.95; }
.toast.err { background: #c33; }
.toast.ok { background: #2a8; }
.card.diff-recent { box-shadow: 0 0 0 2px var(--accent, hsl(220,60%,55%)); }
.sparkline { width: 100%; height: 24px; display: block; margin: 0.3rem 0; }
/* Issue32/Issue39: 가상 프로젝트 (system/___pm-tmp) 카드 — 점선 테두리 + view/stop 비활성 표시 */
.card.virtual { border-style: dashed; }
/* Issue56: htm-doc 가상 카드는 /htm-doc 으로 열람 가능(Issue50) → 링크 차단 제외.
   dashboard 가상 카드(token 미발급, /view 불가)만 링크 비활성. */
.card.virtual:not(.htm-doc) .actions a { pointer-events: none; opacity: 0.4; }
/* Issue33: live-session 별도 섹션 + 카드 좌측 그린 바 */
.section-title { margin: 2rem 0 0.9rem; font-size: 1.05em; color: var(--muted); display: flex; align-items: center; gap: 0.5rem; }
/* Issue63: 첫 섹션만 상단 margin 제거. 각 h2 가 section 의 first-child 라
   :first-child 를 쓰면 모든 섹션 제목이 margin-top:0 → 섹션 간 간격 소실.
   prj3#Issue438 후속: id 하드코딩(#live-sessions-section)이던 것을 구조 선택자로 교체.
   그 위에 핀봇 섹션이 새로 들어오자 live 가 더는 첫 섹션이 아닌데 규칙만 남아
   앞 섹션과 갭 0 으로 붙었다 — "첫 섹션"을 CSS 가 스스로 판정하게 한다. */
.hub-main > section:first-of-type > .section-title { margin-top: 0; }
.count-badge { background: var(--card); padding: 0.1rem 0.5rem; border-radius: 10px; font-size: 0.8em; border: 1px solid var(--border); }
.card.live { border-left: 3px solid hsl(140,60%,45%); }
/* Issue101: 활성 세션 카드 클릭 → VSCode 열기 (cdfv 효과). hover 로 클릭 가능 시각화 */
.card.live[data-cwd] { transition: box-shadow .12s, transform .12s; }
.card.live[data-cwd]:hover { box-shadow: 0 2px 10px rgba(0,0,0,.18); transform: translateY(-1px); }
/* Issue101: 프로젝트별 그룹 카드 — head 에 세션 수 배지, body 는 세션 topic 리스트 */
/* Issue284: live-badge 를 .name 밖 .head-right 로 이동(🗺️ 와 함께 우측 정렬) — 셀렉터에서 .name 제거 */
.card-head .live-badge { background: rgba(0,0,0,0.16); color: #1a1a1a; padding: 0.02rem 0.42rem; border-radius: 10px; font-size: 0.78em; font-weight: 600; }
.card-head .live-badge.stale { opacity: 0.5; }  /* Issue623: 맵 없음·맵 낡음 */
/* Issue284: 이슈맵(Issue_map.htm) 바로가기 — 숫자 배지 왼쪽 */
.card-head .issue-map { text-decoration: none; font-size: 0.95em; line-height: 1; opacity: 0.85; }
.card-head .issue-map:hover { opacity: 1; transform: scale(1.15); }
/* Issue363: 맵이 Issue.md 보다 오래됨 — 열리기는 하되 '낡음' 을 시각적으로 고지 */
.card-head .issue-map.stale { filter: grayscale(0.6); opacity: 0.5; }
.card-head .issue-map.stale:hover { opacity: 0.85; }
.live-list { list-style: none; margin: 0; padding: 0; }
.live-item { display: flex; align-items: center; gap: 0.5rem; padding: 0.3rem 0; border-top: 1px solid var(--border); }
.live-item:first-child { border-top: none; }
.live-item .live-topic { flex: 1; min-width: 0; color: var(--fg); font-size: 0.9em; line-height: 1.35; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.live-item.live-more .live-topic { color: var(--muted); font-style: italic; }
/* Issue104: "외 N개 더" 클릭 → 카드 확장. 초과 행은 기본 숨김, expanded 시 노출. more 행은 클릭 가능. */
.live-item.live-hidden { display: none; }
.card.live.expanded .live-item.live-hidden { display: flex; }
.live-item.live-more { cursor: pointer; border-radius: 5px; margin: 0 -0.25rem; padding-left: 0.25rem; padding-right: 0.25rem; transition: background .1s; }
.live-item.live-more:hover { background: rgba(127,127,127,.12); }
/* Issue131: 세션 행 클릭 → VSCode 세션 탭 포커스. 클릭 가능 시각화 */
.live-item[data-sid] { cursor: pointer; border-radius: 5px; margin: 0 -0.25rem; padding-left: 0.25rem; padding-right: 0.25rem; transition: background .1s; }
.live-item[data-sid]:hover { background: rgba(127,127,127,.12); }
/* Issue177: 세션 출처 배지 (🆚 VSCode / ⌨️ 터미널) — topic 앞 작은 아이콘 */
.live-origin { flex-shrink: 0; font-size: 0.82em; line-height: 1; opacity: 0.85; cursor: help; position: relative; }
/* Issue327: 에디터 로고 배지 — emoji 와 같은 광학 크기로 고정(배지 줄 높이 변화 0) */
.live-origin-ico { width: 1em; height: 1em; display: inline-block; vertical-align: -0.12em; border-radius: 2px; }
/* Issue273: 메인 세션 모델 신호등 배지 (🟣 opus / 🔵 sonnet / 🟢 haiku / 🟠 fable) — origin 배지 옆 */
.live-model { flex-shrink: 0; font-size: 0.78em; line-height: 1; cursor: help; margin-left: -0.25rem; position: relative; }
/* Issue762_8: 기동자 배지 — 위임받은 몸체(pm-do · handoff)만 표시. 사람이 띄운 세션은 무표시 */
.live-launcher { flex-shrink: 0; font-size: 0.74em; line-height: 1; cursor: help; margin-left: -0.25rem; position: relative; }
/* Issue221: 네이티브 title 툴팁은 브라우저가 지연(~1.5~2.5s) 소유·조정 불가 → data-tip 커스텀 툴팁으로 즉시 표시(지연 0)
   Issue281: CSS ::after(position:absolute)는 조상 .card{overflow:hidden}에 잘림 → #live-tip(position:fixed, body 직속)로 전환
   Issue369: nowrap 폐기 — 툴팁이 행 설명·sid 까지 싣게 되어 max-width 를 nowrap 이 무력화하면 화면을 넘는다.
   pre-line 으로 줄바꿈을 살리고, overflow-wrap:anywhere 로 공백 없는 sid(UUID)도 끊어 접는다 */
#live-tip { position: fixed; z-index: 3000; max-width: 340px; background: #222; color: #fff;
  padding: 4px 8px; border-radius: 5px; font-size: 11px; line-height: 1.35;
  white-space: pre-line; overflow-wrap: anywhere; text-align: left;
  box-shadow: 0 2px 8px rgba(0,0,0,.35); pointer-events: none; font-weight: 400; }
/* Issue369: 세션 ID 줄 — 본문과 구분되게 모노스페이스·디밍 */
#live-tip .tip-sid { display: block; margin-top: 2px; opacity: .75; font-size: 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
#live-tip[hidden] { display: none; }
/* Issue383: 📋 클릭 메뉴 — "복사할지 내용을 볼지" 를 명시적 2지선다로.
   종전 Issue300 은 같은 선택을 "녹색 상태에서 재클릭" 이라는 숨은 모드로 제공했는데,
   툴팁이 복사만 안내해 발견이 불가능했고 3초 타이머로 원복되면 그 모드도 사라졌다. */
#sid-menu { position: fixed; z-index: 3100; min-width: 168px; padding: 4px;
  background: var(--bg); color: var(--fg); border: 1px solid var(--border);
  border-radius: 7px; box-shadow: 0 4px 16px rgba(0,0,0,.28); font-size: 12px; }
#sid-menu[hidden] { display: none; }
#sid-menu button { display: flex; align-items: center; gap: 0.45rem; width: 100%;
  padding: 0.34rem 0.5rem; background: none; border: 0; border-radius: 5px;
  color: inherit; font: inherit; text-align: left; cursor: pointer; }
#sid-menu button:hover:not(:disabled) { background: rgba(127,127,127,.16); }
#sid-menu button:disabled { opacity: .38; cursor: default; }
/* 메뉴 머리 — 어느 세션에 대한 메뉴인지. 잘못된 행에 대고 누르는 사고 방지 */
#sid-menu .sid-menu-head { padding: 0.2rem 0.5rem 0.3rem; margin-bottom: 2px;
  border-bottom: 1px solid var(--border); opacity: .7; font-size: 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.live-item[data-origin="terminal"], .live-item[data-origin="orca"] { cursor: pointer; }
.live-item[data-origin="terminal"]:hover, .live-item[data-origin="orca"]:hover { background: rgba(127,127,127,.12); }
.live-acts { display: flex; align-items: center; gap: 0.3rem; flex-shrink: 0; }
.live-acts .approve-btn { background: #e8a020; color: #fff; border: 1px solid #c8861a; font-weight: 600; font-size: 0.76em; padding: 0.12rem 0.45rem; border-radius: 4px; cursor: pointer; }
.live-acts .approve-btn:hover { background: #c8861a; }
.live-acts .card-close { width: 1.5em; height: 1.5em; padding: 0; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; border: 1px solid var(--border); background: var(--bg); color: var(--muted); cursor: pointer; font-size: 0.78em; line-height: 1; }
.live-acts .card-close:hover { background: #c33; color: #fff; border-color: #c33; }
/* Issue276: 세션 ID 복사 버튼 — X 왼쪽, 초록 hover/복사완료 피드백 */
.live-acts .copy-sid { width: 1.5em; height: 1.5em; padding: 0; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; border: 1px solid var(--border); background: var(--bg); color: var(--muted); cursor: pointer; font-size: 0.72em; line-height: 1; }
.live-acts .copy-sid:hover { background: #2a9d5c; color: #fff; border-color: #2a9d5c; }
.live-acts .copy-sid.copied { background: #2a9d5c; color: #fff; border-color: #2a9d5c; }
.live-meta { font-size: 0.8em; color: var(--muted); margin: 0.2rem 0; }
.live-meta code { background: var(--code-bg); padding: 0.05rem 0.3rem; border-radius: 3px; font-size: 0.9em; }
/* Issue40: htm 스킬 단발 출력 카드 — 보라색 좌측 바 */
.card.htm-doc { border-left: 3px solid hsl(280,60%,55%); }
/* htm 문서 섹션 정리 버튼 */
.htm-btn { background: #c33; color: white; border: 1px solid #a22; border-radius: 4px;
  padding: 0.25rem 0.6rem; font-size: 0.78em; cursor: pointer; font-weight: normal; }
.htm-btn.keep { background: #d80; border-color: #b60; }
.htm-btn:hover { filter: brightness(0.9); }
.htm-btn:disabled { background: var(--muted); border-color: var(--muted); cursor: not-allowed; }
.htm-section-bar { margin: 2rem 0 0.9rem; display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; flex-wrap: wrap; }
.htm-bar-left { display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; flex: 1; min-width: 0; }
.htm-bar-right { display: flex; align-items: center; gap: 0.4rem; flex-shrink: 0; }
.htm-bar-title { font-size: 1.05em; color: var(--muted); font-weight: normal; margin: 0; }
.htm-filter-chips { display: flex; flex-wrap: wrap; gap: 0.3rem; align-items: center; }
.htm-chip { display: inline-flex; align-items: center; gap: 0.2rem; background: hsl(220,55%,88%); color: hsl(220,55%,28%); border: 1px solid hsl(220,55%,72%); border-radius: 12px; padding: 0.1rem 0.45rem 0.1rem 0.6rem; font-size: 0.78em; white-space: nowrap; }
.htm-chip-rm { background: none; border: none; color: inherit; cursor: pointer; padding: 0; line-height: 1; opacity: 0.65; font-size: 0.85em; margin-left: 0.1rem; }
.htm-chip-rm:hover { opacity: 1; }
.htm-filter-sel { font-size: 0.78em; padding: 0.22rem 0.45rem; border: 1px solid var(--border); border-radius: 4px; background: var(--bg); color: var(--fg); cursor: pointer; }
.htm-prj-selected { outline: 2.5px solid hsl(220,80%,50%); outline-offset: -1px; }
/* Issue160: 섹션 접기/펼치기 토글 — 접힘 시 헤더(제목·카운트)만 남기고 본문·컨트롤 숨김 */
/* prj3#Issue438 ③: 핀봇 현황 카드 — 활성 봇만, 아이콘(종류별 동형 SVG)+색(개체별) */
.bot-card { background: var(--card); border: 1px solid var(--border); border-left: 4px solid var(--muted); border-radius: 8px; padding: 0.7rem 0.85rem; display: flex; gap: 0.7rem; align-items: flex-start; }
.bot-icon { width: 30px; height: 30px; flex-shrink: 0; border-radius: 50%; }
.bot-dot { width: 30px; height: 30px; flex-shrink: 0; border-radius: 50%; background: var(--muted); }
.bot-body { min-width: 0; flex: 1; }
.bot-name { font-weight: 600; font-size: 0.95em; display: flex; align-items: center; gap: 0.4rem; flex-wrap: wrap; }
.bot-role { font-size: 0.78em; color: var(--muted); border: 1px solid var(--border); border-radius: 3px; padding: 0 0.3rem; }
.bot-state { font-size: 0.82em; color: var(--muted); }
.bot-task { font-size: 0.85em; margin-top: 0.25rem; overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.bot-task.none { color: var(--muted); font-style: italic; }
/* Issue445: 지시자·세션 칩 줄. 상태와 현재 작업 사이라 카드 높이는 1줄만 는다 */
.bot-meta { display: flex; flex-wrap: wrap; gap: 0.3rem; margin-top: 0.2rem; }
.bot-meta-chip { font-size: 0.74em; color: var(--muted); border: 1px solid var(--border);
  border-radius: 10px; padding: 0 0.4rem; white-space: nowrap; max-width: 100%;
  overflow: hidden; text-overflow: ellipsis; }
.bot-stale { color: #c62828; font-size: 0.78em; font-weight: 600; }
.bot-card.bot-err { border-left-color: #c62828; color: #c62828; font-size: 0.88em; display: block; }
/* Issue400: 활성 0 일 때의 유휴 요약 1줄. 카드와 같은 틀을 쓰되 한 줄로 눕는다 —
   섹션이 사라지면 "기능 사망" 과 "봇 유휴" 가 구분되지 않는다 */
.bot-card.bot-idle { border-left-color: var(--muted); color: var(--muted); font-size: 0.88em; display: block; grid-column: 1 / -1; }
.bot-card.bot-idle .bot-idle-sep { opacity: 0.5; margin: 0 0.45rem; }
/* Issue401(prj3#Issue444): 카드 클릭 → 세부 펼침. 활동 피드의 .feed-item.open 과
   동형 어휘를 쓴다 — hub 안에서 "클릭=펼침" 규칙이 갈리지 않게. */
.bot-card[data-bot] { cursor: pointer; }
.bot-card[data-bot]:focus-visible { outline: 2px solid #36c; outline-offset: 1px; }
.bot-detail { display: none; margin-top: 0.4rem; padding-top: 0.4rem;
  border-top: 1px dashed var(--border); font-size: 0.8em; color: var(--muted);
  white-space: pre-wrap; word-break: break-word; }
.bot-card.open .bot-detail { display: block; }
/* 펼치면 잘린 작업 전문이 복구된다 — 이것이 펼침의 주된 목적이다 */
.bot-card.open .bot-task { -webkit-line-clamp: unset; display: block; }
/* Issue402 ⓑⓒ: 루트 봇 단위 그룹. 그룹 자체가 .grid 의 한 칸이 되어 조직이 열로 선다.
   🗺 링크는 **그룹 헤더에만** 둔다 — 카드 본체 클릭은 Issue401 아코디언 소유다. */
.bot-group { display: flex; flex-direction: column; gap: 0.5rem; min-width: 0; }
/* Issue560: 그룹 폭 = 활성 카드 수(열 수로 클램프, fitBotGroups). 그룹이 한 칸이면 활성 10 조직만
   세로로 10장이 내려가고 옆 열은 카드 1장 아래가 통째로 빈다. auto-fill 은 그룹이 1개일 때도
   카드가 전폭으로 늘어나지 않게 하고, dense 는 큰 그룹이 남긴 칸을 작은 그룹이 메우게 한다. */
#bots-grid { grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); grid-auto-flow: row dense; }
/* 내부 열 간격을 바깥 .grid 와 같게 둬야 카드 열이 그룹 경계를 넘어 한 줄로 선다 */
.bot-group-cards { display: grid; grid-template-columns: repeat(var(--bot-cols, 1), minmax(0, 1fr));
  column-gap: 1.4rem; row-gap: 0.5rem; }
.bot-group-head { display: flex; align-items: center; gap: 0.45rem; padding: 0.1rem 0.1rem 0.35rem; border-bottom: 1px solid var(--border); }
.bot-group-icon { width: 22px; height: 22px; }
.bot-group-name { font-weight: 700; font-size: 0.92em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bot-group-count { font-size: 0.76em; color: var(--muted); white-space: nowrap; }
.bot-name-link { color: inherit; text-decoration: none; border-bottom: 1px dashed var(--muted); }
.bot-name-link:hover, .bot-name-link:focus-visible { border-bottom-style: solid; color: #1e88e5; }
.bot-map-link { margin-left: auto; text-decoration: none; font-size: 0.95em; opacity: 0.65; padding: 0 0.28rem; border-radius: 4px; line-height: 1.4; }
.bot-map-link:hover, .bot-map-link:focus-visible { opacity: 1; background: rgba(127,127,127,.16); }
#bots-map-all { margin-left: 0.15rem; }
/* 퇴근 봇 — 조직 구성원이라 지우지 않되, 카드로 세우면 홈이 명부가 된다 */
.bot-group-rest { display: flex; flex-wrap: wrap; gap: 0.28rem; }
.bot-rest-more { font-size: 0.76em; color: var(--muted); border: 1px dashed var(--border); border-radius: 10px; padding: 0.02rem 0.5rem; white-space: nowrap; text-decoration: none; }
.bot-rest-more:hover { color: var(--fg); border-color: var(--accent, hsl(220,60%,55%)); }
/* Issue546: 퇴근 칩 한 줄 토글 + 기본 접힘. [hidden] 은 .bot-group-rest 의 flex 를 이겨야 한다. */
.bot-rest-toggle { font-size: 0.76em; color: var(--muted); background: none; border: 1px dashed var(--border); border-radius: 10px; padding: 0.02rem 0.5rem; white-space: nowrap; cursor: pointer; font-family: inherit; }
.bot-rest-toggle:hover, .bot-rest-toggle:focus-visible { color: var(--fg); border-color: var(--accent, hsl(220,60%,55%)); }
.bot-rest-toggle + .bot-group-rest { margin-top: 0.3rem; }
.bot-group-rest[hidden] { display: none; }
.bot-chip { font-size: 0.76em; color: var(--muted); border: 1px solid var(--border); border-radius: 10px; padding: 0.02rem 0.45rem; white-space: nowrap; }
/* Issue405: 24h 이내 퇴근 — 테두리·본문색만 올린다. 배지를 새로 만들면 활성 카드와
   경쟁해 "지금 도는 봇" 이 묻힌다. 최신성만 보이면 충분하다. */
.bot-chip-recent { color: var(--fg); border-color: var(--accent, hsl(220,60%,55%)); }
.bot-chip-age { opacity: 0.72; }
.sec-toggle { background: none; border: 1px solid var(--border); border-radius: 4px; color: var(--muted); cursor: pointer; font-size: 0.8em; line-height: 1; padding: 0.15rem 0.4rem; flex-shrink: 0; }
.sec-toggle:hover { background: rgba(127,127,127,.12); color: var(--fg); }
section.sec-collapsed > .grid { display: none; }
section.sec-collapsed .btn-zombie,
section.sec-collapsed .dash-controls,
section.sec-collapsed .htm-filter-sel,
section.sec-collapsed .htm-filter-chips,
section.sec-collapsed .htm-bar-right { display: none; }
/* Issue42: 활동 피드 패널 (우측 1/3 aside) */
.hub-feed { flex: 1; min-width: 280px; max-width: 420px; align-self: stretch;
  position: sticky; top: 0; max-height: 100vh; overflow-y: auto;
  border: 1px solid var(--border); border-radius: 8px; background: var(--card); }
.hub-feed.hidden { display: none; }
.feed-head { display: flex; justify-content: space-between; align-items: center;
  gap: 0.3rem; padding: 0.6rem 0.5rem; border-bottom: 1px solid var(--border);
  position: sticky; top: 0; background: var(--card); z-index: 1; }
.feed-title-label { font-weight: 600; font-size: 0.95em; white-space: nowrap;
  min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.feed-actions { display: flex; gap: 0.2rem; align-items: center; flex-shrink: 0; }
#feed-toggle, #feed-collapse-all, #feed-keep, #feed-clear { background: var(--bg); border: 1px solid var(--border); border-radius: 4px;
  cursor: pointer; padding: 0.2rem 0.4rem; font-size: 0.8em; color: var(--fg); white-space: nowrap; }
#feed-toggle:hover, #feed-collapse-all:hover, #feed-keep:hover { background: var(--code-bg); }
#feed-clear:hover { background: #fee2e2; border-color: #fca5a5; }
.feed-list { padding: 0.5rem; display: flex; flex-direction: column; gap: 0.4rem; }
.feed-x { flex: 0 0 auto; font-size: 0.75em; padding: 0 0.35em; border-radius: 99px; background: var(--border); color: var(--muted); }
#feed-noise { font-size: 0.75em; }
.feed-empty { color: var(--muted); font-style: italic; text-align: center; padding: 1.5rem 0.5rem; font-size: 0.9em; }
.feed-item { border: 1px solid var(--border); border-left: 4px solid var(--muted);
  border-radius: 6px; background: var(--bg); overflow: hidden; }
.feed-item-head { display: flex; align-items: baseline; gap: 0.4rem; padding: 0.45rem 0.6rem; cursor: pointer; }
.feed-proj-emoji { flex: none; cursor: pointer; }
.feed-proj-emoji:hover { filter: brightness(1.4); }
.feed-title { font-weight: 600; color: var(--fg); cursor: pointer; text-decoration: none; flex: none; }
.feed-title:hover { text-decoration: underline; }
.feed-summary { color: var(--muted); flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.feed-age { flex: none; font-size: 0.78em; color: var(--muted); }
.feed-open { flex: none; color: #36c; text-decoration: none; font-size: 0.9em; padding: 0 0.1rem; }
.feed-open:hover { color: #1a4ea8; }
.feed-detail { display: none; padding: 0.45rem 0.65rem 0.6rem; border-top: 1px dashed var(--border);
  font-size: 0.82em; color: var(--muted); white-space: pre-wrap; word-break: break-word; }
.feed-item.open .feed-detail { display: block; }
.hub-controls .btn-feed-vis { background: var(--bg); border: 1px solid var(--border);
  border-radius: 4px; cursor: pointer; padding: 0.25rem 0.5rem; font-size: 0.95em; line-height: 1;
  transition: background 80ms, transform 80ms; }
.hub-controls .btn-feed-vis:hover { background: var(--code-bg); }
/* Issue279: 새 피드 도착 깜빡 프레임 — 배경 녹색 + 이모지 15% 확대 */
.hub-controls .btn-feed-vis.blinking { background: #22c55e; border-color: #16a34a; transform: scale(1.15); }
/* Issue616_3: 375px 가로 넘침 — 헤더·버튼군·상태줄 줄바꿈, 피드 최소 폭 해제 */
@media (max-width: 600px) {
  header { flex-wrap: wrap; padding: 0.8rem 0.9rem; }
  .header-actions { flex-wrap: wrap; flex-shrink: 1; }
  .status-bar { flex-wrap: wrap; gap: 0.4rem; }
  main { padding: 0.8rem; }
  .hub-feed { min-width: 0; }
}
@media (max-width: 900px) {
  main { flex-direction: column; }
  .hub-main, .hub-feed { flex: none; width: 100%; }
  .hub-feed { max-width: none; position: static; max-height: 60vh; }
}
</style>
</head>
<body>
<header>
  {HUB_LOGO}
  <div class="header-text">
    <h1>fPm Hub<span id="hub-headline"></span></h1>
    <div class="sub" id="hub-important">{T:common.loading}</div>
  </div>
  <div class="header-actions">
    <!-- Issue420: aoa-mq 전용 페이지. 헤더 **맨 왼쪽** 배치(사용자 지정).
         Issue602: 형제 👥 fBot·🗺️ Map 과 같은 fpmOpenInShell 라우팅 — hub-internal(셸 임베드)이면
         내부 탭, 비임베드 /hub 면 종전 새 탭. 종전엔 target=_blank 고정이라 셸에서도 OS 탭으로 샜다. -->
    <a class="btn-project-list" id="btn-mq" href="/mq" target="_blank" rel="noopener"
       data-title="📮 aoa-mq" onclick="return fpmOpenInShell(event,this)"
       title="{T:hub.mqLinkTitle}">📮 Aoa-mq</a>
    <!-- prj1#Issue448: 핀봇 조직도 헤더 진입점. 이모지는 프로젝트 Map(🗺️)과 분리 —
         조직도는 👥(구성원 은유, 2026-09-01 사용자 선택). fbot-map 계열 전부 👥 통일 -->
    <a class="btn-project-list" id="btn-fbot-map" href="/fbot-map" target="_blank"
       data-title="{T:hub.fbotTabTitle}" onclick="return fpmOpenInShell(event,this)"
       title="{T:hub.fbotLinkTitle}">👥 fBot</a>
    <button class="btn-project-list" id="btn-project-list" title="{T:projectList.openTitle}">📋 Projects</button>
    <a class="btn-project-list" id="btn-projects-map" href="/projects-map" target="_blank"
       data-title="Project Map" onclick="return fpmOpenInShell(event,this)"
       title="{T:projectsMap.openTitle}">🗺️ Map</a>
    <button class="btn-settings" id="btn-settings" title="{T:settings.openBtnTitle}">⚙️</button>
  </div>
</header>
<main>
<div class="hub-main">
<p class="hub-purpose" id="hub-purpose">{T:hub.purpose}</p>
<div class="status-bar">
  <span id="hub-stats" title="{T:hub.statsTitle}">—</span>
  <span class="hub-controls">
    <span id="updated" style="font-size:0.85em;color:var(--muted)">—</span>
    <button class="btn-rescan" id="btn-rescan" title="{T:statusbar.rescanTitle}">{T:statusbar.rescan}</button>
    <button class="btn-feed-vis" id="feed-vis-toggle" title="{T:feed.visToggleTitle}">🙉</button>
  </span>
</div>
<div class="error-bar" id="error-bar"></div>
<section id="bots-section" style="display:none">
  <h2 class="section-title"><button class="sec-toggle" data-sec="bots-section" title="{T:common.collapseSection}">▾</button>{T:bots.title} <span id="bots-count" class="count-badge"></span><span id="bots-scope" class="bot-scope" style="margin-left:6px;font-size:.72em;font-weight:400;opacity:.6"></span> <a class="bot-map-link" id="bots-map-all" href="/fbot-map" target="_blank" rel="noopener" title="{T:bots.mapAllTitle}">👥</a></h2>
  <div class="grid" id="bots-grid"></div>
</section>
<section id="live-sessions-section" style="display:none">
  <h2 class="section-title"><button class="sec-toggle" data-sec="live-sessions-section" title="{T:common.collapseSection}">▾</button>{T:liveSessions.title} <span id="live-count" class="count-badge"></span><button class="btn-zombie" id="btn-zombie" title="{T:liveSessions.zombieTitle}">{T:liveSessions.zombie}</button></h2>
  <div class="grid" id="live-grid"></div>
</section>
<section id="dashboard-section" style="display:none">
  <div class="dash-section-bar">
    <h2 class="section-title"><button class="sec-toggle" data-sec="dashboard-section" title="{T:common.collapseSection}">▾</button>📊 dashboard</h2>
    <span class="dash-controls">
      <label>filter: <select id="filter-status">
        <option value="all" selected>{T:dashboard.filter.all}</option>
        <option value="running">{T:dashboard.filter.running}</option>
        <option value="done">done</option>
        <option value="stopped">stopped</option>
      </select></label>
      <label>sort: <select id="sort-by">
        <option value="recent">{T:dashboard.sort.recent}</option>
        <option value="name">{T:dashboard.sort.name}</option>
        <option value="progress">{T:dashboard.sort.progress}</option>
      </select></label>
      <button class="btn-clear" id="btn-clear-done" title="{T:dashboard.clearTitle}">{T:dashboard.clear}</button>
    </span>
  </div>
  <div class="grid" id="grid"><div class="empty">{T:common.loading}</div></div>
</section>
<section id="htm-docs-section" style="display:none">
  <div class="htm-section-bar">
    <div class="htm-bar-left">
      <button class="sec-toggle" data-sec="htm-docs-section" title="{T:common.collapseSection}">▾</button>
      <span class="htm-bar-title">{T:htmDocs.title} <span id="htm-count" class="count-badge"></span></span>
      <select id="htm-prj-filter" class="htm-filter-sel" title="{T:htmDocs.filterTitle}"><option value="">{T:htmDocs.filterAdd}</option></select>
      <div class="htm-filter-chips" id="htm-filter-chips"></div>
    </div>
    <div class="htm-bar-right">
      <button class="htm-btn keep" id="btn-htm-keep" title="{T:htmDocs.keepTitle}">{T:htmDocs.keep}</button>
      <button class="htm-btn" id="btn-htm-clear" title="{T:htmDocs.clearTitle}">{T:htmDocs.clear}</button>
    </div>
  </div>
  <div class="grid" id="htm-grid"></div>
</section>
</div>
<aside class="hub-feed" id="hub-feed">
  <div class="feed-head">
    <span class="feed-title-label">{T:feed.title} <span id="feed-count" class="count-badge"></span></span>
    <span class="feed-actions">
      <button id="feed-noise" title="{T:feed.noiseTitle}"></button>
      <button id="feed-collapse-all" title="{T:feed.collapseAllTitle}">⊟</button>
      <button id="feed-keep" title="{T:feed.keepTitle}">{T:feed.keep}</button>
      <button id="feed-clear" title="{T:feed.clearTitle}">{T:feed.clear}</button>
    </span>
  </div>
  <div class="feed-list" id="feed-list"><div class="feed-empty">{T:common.loading}</div></div>
</aside>
</main>
<div class="toast" id="toast"></div>
<div class="modal-backdrop" id="pl-modal" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-label="Project List">
    <div class="modal-head">
      <span class="modal-title">📋 Project List</span>
      <button class="modal-close" id="pl-close" title="{T:settings.close}" aria-label="{T:common.close}">✕</button>
    </div>
    <div class="modal-body" id="pl-body"><div class="empty">{T:common.loading}</div></div>
    <div class="pl-send off" id="pl-send" hidden>
      <div class="pl-send-head" id="pl-send-head"></div>
      <textarea id="pl-send-msg" placeholder="{T:projectList.sendPlaceholder}" disabled></textarea>
      <button type="button" class="pl-edit-btn" id="pl-send-btn" disabled>{T:projectList.sendButton}</button>
      <span class="pl-send-r" id="pl-send-r"></span>
    </div>
    <div class="modal-foot">
      <span id="pl-foot-status">{T:projectList.footStatus}</span>
      <button class="pl-edit-btn" id="pl-edit" title="{T:projectList.openSelectedTitle}">{T:projectList.openVscode}</button>
    </div>
  </div>
</div>
<div class="modal-backdrop" id="cf-modal" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-label="{T:common.confirm}" style="width:min(440px,92vw)">
    <div class="modal-head">
      <span class="modal-title">{T:common.confirmTitle}</span>
      <button class="modal-close" id="cf-x" title="{T:common.cancelEsc}" aria-label="{T:common.cancel}">✕</button>
    </div>
    <div class="modal-body"><p id="cf-msg" style="white-space:pre-line;line-height:1.65;margin:0"></p></div>
    <div class="modal-foot" style="justify-content:flex-end;gap:0.5rem">
      <button class="cf-btn cf-cancel" id="cf-cancel">{T:common.cancel}</button>
      <button class="cf-btn cf-ok" id="cf-ok">{T:common.proceed}</button>
    </div>
  </div>
</div>
<div class="modal-backdrop" id="set-modal" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-label="{T:settings.title}" style="width:min(960px,92vw)">
    <div class="modal-head">
      <span class="modal-title" data-i18n="settings.title">{T:settings.title}</span>
      <span style="display:inline-flex;align-items:center">
        <span class="set-lang" id="set-lang">
          <button type="button" data-lang="ko">KO</button>
          <button type="button" data-lang="en">EN</button>
        </span>
        <button class="modal-close" id="set-close" title="{T:settings.close}" aria-label="{T:settings.close}">✕</button>
      </span>
    </div>
    <div class="set-tabs" id="set-tabs">
      <button class="set-tab active" data-tab="basic" data-i18n="settings.tab.basic">{T:settings.tab.basic}</button>
      <button class="set-tab" data-tab="session" data-i18n="settings.tab.session">{T:settings.tab.session}</button>
      <button class="set-tab" data-tab="advanced" data-i18n="settings.tab.advanced">{T:settings.tab.advanced}</button>
    </div>
    <div class="modal-body">
      <div class="set-pane active" data-pane="basic" id="set-pane-basic"></div>
      <div class="set-pane" data-pane="session" id="set-pane-session"></div>
      <div class="set-pane" data-pane="advanced" id="set-pane-advanced">
        <div class="set-warn" data-i18n="settings.advancedWarn">{T:settings.advancedWarn}</div>
      </div>
    </div>
    <div class="modal-foot" style="gap:0.5rem">
      <button class="pl-edit-btn" id="set-open-file" title="{T:settings.openFileTitle}" style="background:#555;border-color:#444" data-i18n="settings.openFile">{T:settings.openFile}</button>
      <span style="flex:1 1 auto"></span>
      <button class="cf-btn cf-cancel" id="set-cancel" data-i18n="settings.cancel">{T:settings.cancel}</button>
      <button class="set-ok-btn" id="set-save" data-i18n="settings.save">{T:settings.save}</button>
    </div>
  </div>
</div>
<div id="set-tip" hidden></div>
<div id="live-tip" hidden></div>
<div id="sid-menu" hidden></div>
<script>
// Issue169 Stage8: 클라이언트 i18n — 서버가 주입한 사전(window.__i18n)·언어(window.__lang).
//   t(key, vars): 사전 조회 후 {var} 보간. 누락 키 → key 자체(가시화). vars 값은 그대로 삽입(호출부에서 escape).
window.__lang = "{I18N_LANG}";
window.__i18n = {I18N_JSON};
window.__i18n_all = {I18N_ALL_JSON};   // {ko:{...}, en:{...}} — 모달 KO/EN 뷰 토글 라이브 재번역용
function t(key, vars) {
  let s = (window.__i18n && window.__i18n[key]) || key;
  if (vars) for (const k in vars) s = s.split('{' + k + '}').join(vars[k]);
  return s;
}
const grid = document.getElementById('grid');
const updated = document.getElementById('updated');
const hubStats = document.getElementById('hub-stats');
const errorBar = document.getElementById('error-bar');
// Issue24 Phase 5: hub UX — filter/sort/diff highlight/sparkline 상태
const filterSel = document.getElementById('filter-status');
const sortSel = document.getElementById('sort-by');
let lastSnap = {};        // {key: {progress, mtime}} — diff highlight 용 직전 snapshot
let progressHist = {};    // {key: [n1, n2, ...]} — sparkline 용 진행률 히스토리 (max 20)
let allHtmDocs = [];                   // htm 전체 목록 (프로젝트 필터용)
let htmSelectedProjects = new Set();  // 선택된 프로젝트 복수 필터
const htmPrjFilter = document.getElementById('htm-prj-filter');

function escapeHtml(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }

function dashKey(p, d) { return p.cwd_hash + ':' + d.path; }

function sparkSvg(series) {
  if (!series || series.length < 2) return '';
  const W = 200, H = 24, pad = 1;
  const min = Math.min(...series, 0), max = Math.max(...series, 100);
  const range = max - min || 1;
  const stepX = (W - pad * 2) / (series.length - 1);
  const pts = series.map((v, i) => `${pad + i * stepX},${H - pad - ((v - min) / range) * (H - pad * 2)}`).join(' ');
  return `<svg class="sparkline" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><polyline points="${pts}" fill="none" stroke="hsl(140,60%,45%)" stroke-width="1.5"/></svg>`;
}

async function reload() {
  try {
    const r = await fetch('/boards?_=' + Date.now(), {cache: 'no-store'});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const data = await r.json();
    // Issue378: 표면 자기교정. 모드가 hub-internal 로 바뀌면 이 standalone /hub 는 무효
    //   표면이 되므로 쉘로 자기이동한다(Issue377 302 는 새 요청에만 걸려 떠 있는 탭 미교정).
    //   ⚠️ embed 가드 필수 — /hub 는 쉘의 home 탭 iframe(/hub?_shell=1)으로도 로드된다.
    //   거기서 이동시키면 iframe 안에 쉘이 다시 뜨는 중첩 재귀(Issue203)가 재발한다.
    if (window.top === window.self && data.render_tab_mode === 'hub-internal') {
      location.replace('/hub-shell');
      return;
    }
    errorBar.style.display = 'none';
    renderProjects(data.projects || []);
    BOTS_ERROR = data.bots_error || '';
    renderBots(data.bots || [], data.bots_total || 0, data.bots_today || {},
               data.bots_roster || []);
    // prj3#Issue461 — 관측 범위 표기. 값이 없으면 아무것도 쓰지 않는다(거짓 한정 금지)
    const scopeEl = document.getElementById('bots-scope');
    if (scopeEl) scopeEl.textContent = data.bots_scope ? ('· ' + data.bots_scope) : '';
    renderLiveSessions(data.live_sessions || [], data.live_session_limit, data.live_session_copy_button);
    renderHtmDocs(data.htm_docs || []);
    FEED_BLINK_ON_NEW = data.feed_blink_on_new !== false;  // Issue279: 기본 on
    renderFeed(data.hook_feed || []);
    renderHeadline(data.hook_feed || []);
    renderImportant(data.important_events || []);
    const dashCount = (data.projects || []).reduce((s,p)=>s+p.dashes.length,0);
    // dashboard 0건이면 섹션(헤더 포함) 숨김
    document.getElementById('dashboard-section').style.display = dashCount > 0 ? '' : 'none';
    const liveCount = (data.live_sessions || []).length;
    const htmCount = (data.htm_docs || []).length;
    // Issue352: hub OFF 배지. off 는 "새 렌더 중단"이지 "과거 문서 숨김"이 아니므로
    //   목록은 그대로 두고 상태만 표시한다 (빈 페이지로 덮지 않음).
    const offCount = data.hub_off_count || 0, offTotal = data.hub_off_total || 0;
    const offTxt = data.hub_system_off ? t('hub.statsOffSystem')
                 : (offCount ? t('hub.statsOff', {off: offCount, total: offTotal}) : '');
    if (hubStats) hubStats.textContent = t('hub.stats', {p: (data.projects||[]).length, d: dashCount, l: liveCount, h: htmCount}) + offTxt;
    updated.textContent = t('statusbar.updated', {time: new Date().toLocaleTimeString()});
  } catch (e) {
    errorBar.textContent = '❌ ' + e.message;
    errorBar.style.display = 'block';
  }
}

// Issue104: "외 N개 더" 로 확장된 카드의 cwd 집합. 5초 reload() 재렌더에도 확장 상태 유지.
const expandedCards = new Set();
// Issue33: SSE alive + 최근 갱신 session 노출 (별도 섹션)
function renderLiveSessions(list, limit, showCopy) {
  // Issue277: showCopy 미정의(구 payload)면 기본 표시(true). false 일 때만 복사 버튼 숨김.
  showCopy = (showCopy !== false);
  const sec = document.getElementById('live-sessions-section');
  const lg = document.getElementById('live-grid');
  const lc = document.getElementById('live-count');
  if (!list || !list.length) { sec.style.display = 'none'; lg.innerHTML = ''; return; }
  sec.style.display = '';
  lc.textContent = list.length;
  // Issue129: 카드(프로젝트 그룹)당 세션 행 상한. 0/누락 시 무제한. 초과분은 "외 N개 더" 요약 행.
  const lim = (typeof limit === 'number' && limit > 0) ? limit : Infinity;
  // Issue101: 프로젝트(cwd)별로 세션을 묶어 1카드 = 1프로젝트. 카드 body 는 세션 topic 리스트.
  //   같은 프로젝트가 여러 카드로 흩어지던 문제 해결 — 눈으로 찾을 필요 없음.
  const groups = new Map();
  for (const s of list) {
    const key = s.cwd || s.name;
    if (!groups.has(key)) groups.set(key, {cwd: s.cwd, name: s.name, color: s.color, emoji: s.emoji, issueMap: false, issueMapStale: false, openIssueCount: null, items: []});
    const g = groups.get(key);
    g.items.push(s);
    // Issue284: 그룹 내 한 세션이라도 이슈맵 보유면 카드에 🗺️ 노출
    if (s.issue_map) g.issueMap = true;
    // Issue363: 같은 cwd 라 값은 동일 — 맵이 Issue.md 보다 낡았으면 아이콘을 흐리게
    if (s.issue_map_stale) g.issueMapStale = true;
    // Issue316: 같은 cwd 세션은 동일 값 — 그대로 그룹에 복사(마지막 세션 값으로 덮여도 동일).
    // Issue623: 이슈맵 집계 — 맵이 없으면 null(배지 `–`). 0 과 «모름» 을 섞지 않는다
    g.openIssueCount = (s.open_issue_count === null || s.open_issue_count === undefined) ? null : s.open_issue_count;
  }
  const rowHtml = (s, extraCls) => {
    // Issue66: 큐 dashboard(supervisor_pid 존재)는 graceful remove, 일반은 stop
    // Issue369: 행 툴팁이 커스텀(#live-tip)으로 바뀐 이상 자식 버튼에 네이티브 title 을 남기면 둘이 겹쳐 뜬다 → 전부 data-tip 통일
    const killBtn = s.pid
      ? (s.supervisor_pid
          ? `<button class="card-close" onclick="removeQueueDash('${escapeHtml(s.cwd)}','${escapeHtml(s.token)}',${s.supervisor_pid},'${escapeHtml(s.sid)}',this)" data-tip="${escapeHtml(t('liveSessions.removeQueueTitle', {pid: s.supervisor_pid}))}" aria-label="remove">✕</button>`
          : `<button class="card-close" onclick="stopRunner('${escapeHtml(s.cwd)}','${escapeHtml(s.token)}',${s.pid},this)" data-tip="${escapeHtml(t('liveSessions.killRunnerTitle', {pid: s.pid}))}" aria-label="kill">✕</button>`)
      // Issue132: pid 없는 live(claude) 세션 — dismiss 버튼(프로세스 kill 아님, 카드만 제거)
      : `<button class="card-close" onclick="dismissSession('${escapeHtml(s.cwd)}','${escapeHtml(s.token)}','${escapeHtml(s.sid)}',this)" data-tip="${escapeHtml(t('liveSessions.dismissTitle'))}" aria-label="dismiss">✕</button>`;
    // Issue276: 세션 ID 복사 버튼 (X 왼쪽). /cc-session id 없이 hub 에서 바로 sid 확보.
    //   sid 없는 행(가상/집계)은 미표시. 클릭 위임은 closest('button,a') 로 제외되어 행-클릭 미발동.
    const copyBtn = (s.sid && showCopy)
      // Issue383: 클릭 → 즉시 복사가 아니라 2지선다 메뉴(복사 / 내용 보기).
      // Issue384: hover 툴팁을 걷어낸다. 툴팁이 "복사 / 내용 보기" 라는 선택지를 미리 보여 주는 바람에
      //   이미 열린 메뉴로 읽혔는데, 정작 pointer-events:none 이라 고르려고 마우스를 가져가면
      //   버튼을 벗어나 사라졌다. 같은 자리에 진짜 메뉴를 띄우는 쪽이 맞다(sid 는 메뉴 머리에 있다).
      ? `<button class="copy-sid" onclick="sidMenuOpen(this)" aria-haspopup="menu" aria-label="${escapeHtml(t('liveSessions.sidMenuTitle'))}">📋</button>`
      : '';
    // Issue66 Phase 7: 큐 dashboard 에 waiting_approval 항목이 있으면 승인 버튼
    const approveBtn = (s.supervisor_pid && s.waiting_approval_item)
      ? `<button class="approve-btn" onclick="approveQueueItem('${escapeHtml(s.cwd)}','${escapeHtml(s.token)}','${escapeHtml(s.sid)}','${escapeHtml(s.waiting_approval_item)}',this)" data-tip="${escapeHtml(t('liveSessions.approveTitle', {item: s.waiting_approval_item}))}">▶ ${escapeHtml(s.waiting_approval_item)}</button>`
      : '';
    // Issue129: 명령(프롬프트) 전 세션은 title 없음 → "-" 표기 (기존 content_type/'response' fallback 폐기)
    const topic = s.title || '-';
    // Issue177: 세션 출처 배지 — VSCode(🆚) vs 터미널(⌨️). origin 은 서버가 capabilities.entrypoint 로 판정.
    //   터미널 세션은 클릭해도 VSCode 재오픈 안 함(아래 위임 핸들러 분기). data-origin 으로 핸들러에 전달.
    // Issue327: 3값 — vscode|zed 는 실제 앱 로고 이미지, terminal 은 emoji(앱이 아니므로 로고 없음).
    //   아이콘 404(에디터 미설치 등)면 onerror 로 emoji 폴백 → 배지가 비지 않는다.
    // Issue762_2: 4값 — 서버가 세션 기록의 host 칸(판정기 결과)을 그대로 실어 준다. orca 는 앱 로고, 없으면 🐋
    const origin = (s.origin === 'vscode' || s.origin === 'zed' || s.origin === 'orca') ? s.origin : 'terminal';
    // Issue221: title→data-tip (커스텀 CSS 툴팁, 지연 0). CSS .live-origin[data-tip]:hover::after
    const ORIGIN_META = {
      // Issue783 B3: 툴팁은 카탈로그(t) — en 뷰에 한국어가 새던 자리
      vscode: {tip: t('liveSessions.originVscodeTip'), fallback: '🆚'},
      zed:    {tip: t('liveSessions.originZedTip'), fallback: '🅩'},
      orca:   {tip: t('liveSessions.originOrcaTip'), fallback: '🐋'},
    };
    const originBadge = ORIGIN_META[origin]
      ? `<span class="live-origin ${origin}" data-tip="${escapeHtml(ORIGIN_META[origin].tip)}">`
        + `<img class="live-origin-ico" src="/editor-icon/${origin}.png" alt="${origin}"`
        + ` onerror="this.replaceWith(document.createTextNode('${ORIGIN_META[origin].fallback}'))"></span>`
      : `<span class="live-origin term" data-tip="${escapeHtml(t('liveSessions.originTermTip'))}">⌨️</span>`;
    // Issue273: 메인 세션 모델 신호등 배지 — 🟣 opus / 🔵 sonnet / 🟢 haiku / 🟠 fable. 미상→무표시.
    const modelDot = {opus:'🟣', sonnet:'🔵', haiku:'🟢', fable:'🟠'}[s.model_tier] || '';
    // Issue762_8: 기동자 — 위임받은 몸체만 표시(pm-do 위임 · handoff = 호스트 창으로 맡긴 일)
    const LAUNCHER_META = {
      'pm-do':  {icon: '📨', tip: t('liveSessions.launcherPmDoTip')},
      'handoff': {icon: '🤝', tip: t('liveSessions.launcherHandoffTip')},
    };
    const lm = LAUNCHER_META[s.launched_by];
    const launcherBadge = lm ? `<span class="live-launcher" data-launcher="${escapeHtml(s.launched_by)}" data-tip="${escapeHtml(lm.tip)}">${lm.icon}</span>` : '';
    const modelBadge = modelDot
      ? `<span class="live-model" data-tip="${escapeHtml(t('liveSessions.modelTip', {model: s.model_id || s.model_tier}))}">${modelDot}</span>`
      : '';
    // Issue131: 행 클릭 → 해당 Claude Code 세션 탭 포커스 (data-sid·data-cwd). 툴팁으로 전체 표시(ellipsis 보완).
    // Issue104: extraCls 로 초과 행에 live-hidden 부여 (접힘 상태 기본 숨김).
    // Issue369: 행도 네이티브 title → data-tip. 네이티브를 남겨 두면 자식(📋) 위에서도 조상 title 이 커서 옆에 떠
    //   커스텀 툴팁과 이중으로 겹친다.
    // Issue373: 행 툴팁에는 sid 를 붙이지 않는다 — sid 병기는 📋(.copy-sid) 의 역할이다.
    //   제목 hover 는 "무슨 세션인가"(topic)만 알면 되고, 36자 uuid 는 읽히지 않는 소음이다.
    const cls = 'live-item' + (extraCls ? ' ' + extraCls : '');
    return `<li class="${cls}" data-sid="${escapeHtml(s.sid)}" data-cwd="${escapeHtml(s.cwd)}" data-origin="${origin}" data-url="${escapeHtml(s.url || '')}" data-tip="${escapeHtml(t('liveSessions.topicTitle', {topic: topic}))}">${originBadge}${launcherBadge}${modelBadge}<span class="live-topic">${escapeHtml(topic)}</span><span class="live-acts">${approveBtn}${copyBtn}${killBtn}</span></li>`;
  };
  const cards = [...groups.values()].map(g => {
    // Issue129/Issue104: limit 초과 시 첫 (lim-1)개는 표시, 초과분은 live-hidden 으로 렌더(잘라내지 않음)
    //   + "외 N개 더" 토글 행. 클릭 시 expanded 토글로 초과 행을 펼침. 이하면 전체 표시.
    let rows;
    if (g.items.length > lim) {
      const visible = g.items.slice(0, lim - 1).map(s => rowHtml(s)).join('');
      const hidden = g.items.slice(lim - 1).map(s => rowHtml(s, 'live-hidden')).join('');
      const more = g.items.length - (lim - 1);
      const expanded = expandedCards.has(g.cwd);
      const label = expanded ? t('liveSessions.collapse') : t('liveSessions.moreCount', {n: more});
      const moreRow = `<li class="live-item live-more" data-action="toggle-more" data-more="${more}"><span class="live-topic">${label}</span></li>`;
      rows = visible + hidden + moreRow;
    } else {
      rows = g.items.map(s => rowHtml(s)).join('');
    }
    // Issue104: expandedCards 에 cwd 가 있으면 expanded 클래스로 초과 행 노출 (5초 reload 재렌더 시 상태 유지).
    const expCls = expandedCards.has(g.cwd) ? ' expanded' : '';
    // Issue101: 카드 클릭 → VSCode 열기(cdfv). 리스트 항목 버튼은 위임 핸들러가 closest('button,a') 로 제외.
    // Issue284: 이슈맵 보유 프로젝트만 🗺️ 렌더(미보유는 아이콘 자체 없음 — 빈 아이콘·404 금지).
    //   서버가 cwd 로 경로를 재계산하므로 링크는 cwd 만 전달. 카드 클릭(VSCode 열기)은
    //   위임 핸들러가 closest('button,a') 로 제외하므로 <a> 만으로 충돌 없음.
    // Issue363: stale(맵이 Issue.md 보다 오래됨) 이면 흐린 아이콘 + 전용 툴팁. 링크는 그대로 —
    //   낡은 맵도 여는 것이 못 여는 것보다 낫고, 재생성 방법은 툴팁이 안내한다.
    //   ⚠️ t() 인자는 **리터럴로** 둔다 — test_i18n_parity.py 의 참조 키 스캔이
    //   `t('네임스페이스.키')` 정규식이라, 삼항을 t() 안에 넣으면 두 키 모두 검사에서 샌다.
    const mapTitle = g.issueMapStale ? t('liveSessions.issueMapStaleTitle')
                                     : t('liveSessions.issueMapTitle');
    const mapLink = g.issueMap
      ? `<a class="issue-map${g.issueMapStale ? ' stale' : ''}" href="/issue-map?cwd=${encodeURIComponent(g.cwd)}" target="_blank" data-title="${escapeHtml(g.name)} — Issue Map" onclick="return fpmOpenInShell(event,this)" title="${escapeHtml(mapTitle)}">🗺️</a>`
      : '';
    // Issue623: 배지 = 이슈맵의 미완료 수. 맵이 Issue.md 보다 오래되면 흐림(🗺️ 와 같은 stale 신호)
    const nIssue = g.openIssueCount;
    const issueTip = (nIssue === null)
      ? t('liveSessions.issueBadgeNoMap', {s: g.items.length})
      : t('liveSessions.issueBadgeTip', {n: nIssue, s: g.items.length}) + (g.issueMapStale ? t('liveSessions.issueBadgeStale') : '');
    const issueBadge = `<span class="live-badge${(nIssue === null || g.issueMapStale) ? ' stale' : ''}" data-tip="${escapeHtml(issueTip)}">${nIssue === null ? '–' : nIssue}</span>`;
    return `<div class="card live${expCls}" data-cwd="${escapeHtml(g.cwd)}" title="{T:common.openVscodeTitle}">
      <div class="card-head" style="background:${escapeHtml(g.color)}">
        <span class="name">${escapeHtml(g.emoji || '📁')} ${escapeHtml(g.name)}</span>
        <span class="head-right">${mapLink}${issueBadge}</span>
      </div>
      <!-- Issue384: title="" 로 카드의 네이티브 title 상속을 끊는다. 카드에 붙은 title(위 .card.live)은
           세션 행 위에서도 커서 옆에 떠, 행·버튼의 커스텀 툴팁·메뉴와 이중으로 겹쳤다(Issue369 가
           자식에서 없앤 겹침이 조상 레벨로 남아 있었다). 행별 안내는 .live-item[data-tip] 이 더 정확하다. -->
      <div class="card-body"><ul class="live-list" title="">${rows}</ul></div>
    </div>`;
  });
  lg.innerHTML = cards.join('');
}

// Issue276: 세션 ID 클립보드 복사. isSecureContext 가드 + execCommand fallback + prompt 최종 폴백.
//   HTTP 비-localhost(host-1.local 등 insecure context)에선 navigator.clipboard 미정의 → execCommand 경유.
// Issue300(숨은 기능): 복사 직후 ✓ 녹색(.copied) 상태에서 한 번 더 클릭하면 그 세션의
//   VSCode 세션 탭으로 이동한다(POST /open-session — Projects_map 활성 세션 🟢 아이콘과 동일 동작).
//   버튼을 늘리지 않고 세션 이동을 얹기 위한 2단 클릭. 녹색 유지 시간은 두 번째 클릭 여유를
//   위해 1.2s → 3s. 문서: noteForHuman.md "숨은 기능".
//   ⚠️ origin=terminal 세션은 VSCode 로 포커스 불가(Issue177) → JSONL transcript 뷰어로 폴백.
// Issue383: 📋 클릭 2지선다 메뉴. Issue300 의 "녹색 재클릭 = 세션 이동" 숨은 모드를 대체한다
//   (기능 제거가 아니라 같은 선택을 발견 가능한 형태로 승격 — 그쪽은 툴팁이 복사만 안내해
//    아무도 찾을 수 없었고, 3초 타이머로 원복되면 선택지 자체가 사라졌다).
const sidMenu = document.getElementById('sid-menu');
function sidMenuClose() { sidMenu.hidden = true; sidMenu.innerHTML = ''; sidMenu.dataset.sid = ''; }
function sidMenuOpen(btn) {
  const row = btn.closest('.live-item[data-sid]');
  if (!row) return;
  const sid = row.dataset.sid || '';
  // Issue384: 같은 세션 메뉴가 이미 열려 있으면 아무것도 하지 않는다(멱등).
  //   ① hover 로 열리게 된 이상 "재호출 = 토글" 은 성립하지 않는다 — 5초 reload 가 행을 다시 그리면
  //      커서 아래에서 mouseover 가 재발화하는데, 그때 토글로 닫으면 마우스를 올려둔 채 메뉴가 저 혼자 깜빡인다.
  //   ② 다른 세션 버튼으로 옮겨 간 경우는 아래로 흘러 그 세션 메뉴로 교체된다.
  if (!sidMenu.hidden && sidMenu.dataset.sid === sid) return;
  liveTipHide();                                      // 툴팁과 겹쳐 뜨지 않게
  const url = row.dataset.url || '';
  const topicEl = row.querySelector('.live-topic');
  const topic = topicEl ? topicEl.textContent : '세션';
  // url 이 빈 세션(transcript 미해석)은 항목을 비활성 — 눌러도 아무 일 없는 항목을
  // 살아 있는 것처럼 두지 않는다. 이유는 title 로 노출한다.
  const viewDisabled = url ? '' : ' disabled title="' + escapeHtml(t('liveSessions.sidMenuViewNoUrl')) + '"';
  sidMenu.innerHTML =
      `<div class="sid-menu-head">${escapeHtml(sid)}</div>`
    + `<button type="button" data-act="copy">📋 <span>${escapeHtml(t('liveSessions.sidMenuCopy'))}</span></button>`
    + `<button type="button" data-act="view"${viewDisabled}>👁 <span>${escapeHtml(t('liveSessions.sidMenuView'))}</span></button>`;
  sidMenu.hidden = false;
  sidMenu.dataset.sid = sid;   // Issue384: 어느 세션 메뉴인지 — 리렌더 후 멱등 판정의 기준
  // 위치: 버튼 아래 정렬. 화면 밖으로 나가면 안쪽으로 당기고, 아래 공간이 없으면 위로.
  const br = btn.getBoundingClientRect(), mr = sidMenu.getBoundingClientRect(), gap = 6;
  let left = Math.min(br.left, window.innerWidth - mr.width - 8);
  let top = br.bottom + gap;
  if (top + mr.height > window.innerHeight - 8) top = Math.max(8, br.top - mr.height - gap);
  sidMenu.style.left = Math.max(8, left) + 'px';
  sidMenu.style.top = top + 'px';
  sidMenu.onclick = e => {
    const b = e.target.closest('button[data-act]');
    if (!b || b.disabled) return;
    const act = b.dataset.act;
    sidMenuClose();
    if (act === 'copy') copySid(sid, btn);
    // Issue383 핵심: origin 무관하게 뷰어. 종전에는 terminal 만 뷰어이고 vscode·zed 는
    //   에디터 탭 포커스로 빠져 브라우저에서 대화 내용을 볼 경로가 아예 없었다.
    else if (act === 'view') openSessionViewer(url, topic);
  };
}
// 바깥 클릭·ESC·스크롤로 닫기 (capture 로 먼저 받아 행-클릭 위임보다 앞서 처리)
document.addEventListener('mousedown', e => {
  if (sidMenu.hidden) return;
  if (e.target.closest('#sid-menu') || e.target.closest('.copy-sid')) return;
  sidMenuClose();
}, true);
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !sidMenu.hidden) sidMenuClose(); });
window.addEventListener('scroll', () => { if (!sidMenu.hidden) sidMenuClose(); }, true);
// Issue384: hover 로 연다. 클릭 전용이던 종전(Issue383)에는 같은 자리 툴팁이 선택지를 미리 보여 줘
//   "떠 있는 메뉴" 로 읽혔고, 그리로 마우스를 가져가면 버튼을 벗어나 사라져 고를 수가 없었다.
//   클릭 경로는 그대로 살려 둔다 — 터치·키보드(포커스+Enter)에는 hover 가 없다.
const SID_HOVER_IN = 220;    // hover intent — 지나가다 스친 것만으로 열리지 않게 하는 지연
const SID_HOVER_OUT = 260;   // 버튼 → 메뉴 사이 간격(gap 6px)을 건너는 동안의 유예
let sidOpenTimer = null, sidCloseTimer = null;
document.addEventListener('mouseover', e => {
  const btn = e.target.closest('.copy-sid');
  if (btn) {
    clearTimeout(sidOpenTimer); clearTimeout(sidCloseTimer);
    sidOpenTimer = setTimeout(() => sidMenuOpen(btn), SID_HOVER_IN);
  } else if (e.target.closest('#sid-menu')) {
    clearTimeout(sidCloseTimer);   // 메뉴 위에 있는 동안은 닫지 않는다
  }
});
document.addEventListener('mouseout', e => {
  if (!e.target.closest('.copy-sid, #sid-menu')) return;
  // 버튼 ↔ 메뉴 사이의 이동은 이탈이 아니다. 이 브리지가 빠지면 고르러 가는 도중에 닫혀
  //   Issue384 가 고치려던 바로 그 증상(가져가면 사라짐)이 메뉴 쪽에서 재발한다.
  const rt = e.relatedTarget;
  if (rt && rt.closest && rt.closest('.copy-sid, #sid-menu')) return;
  clearTimeout(sidOpenTimer); clearTimeout(sidCloseTimer);
  sidCloseTimer = setTimeout(sidMenuClose, SID_HOVER_OUT);
});

function copySid(sid, btn) {
  function ok() {
    if (!btn) return;
    const orig = btn.textContent;
    btn.textContent = '✓';
    btn.classList.add('copied');
    if (btn._sidTimer) clearTimeout(btn._sidTimer);
    btn._sidTimer = setTimeout(() => {
      btn.textContent = orig; btn.classList.remove('copied'); btn._sidTimer = null;
    }, 3000);
  }
  function fb() {
    try {
      const ta = document.createElement('textarea');
      ta.value = sid; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.focus(); ta.select();
      const r = document.execCommand('copy');
      document.body.removeChild(ta);
      if (r) { ok(); return; }
    } catch (_) {}
    window.prompt(t('liveSessions.copySidTitle'), sid);
  }
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(sid).then(ok).catch(fb);
  } else { fb(); }
}

// Issue194: hub-shell(/hub-shell) iframe 안에서 열렸으면 카드 열기(↗) 클릭을
//   부모 쉘 내부 탭으로 라우팅(새 OS 탭 미생성). 비임베드(직접 /hub)면 기존 새 탭.
function fpmOpenInShell(ev, a) {
  if (window.top === window.self) return true;   // 비임베드 → 기존 target=_blank 동작
  ev.preventDefault();
  var url = a.getAttribute('href') || '';
  var t = a.getAttribute('data-title') || '';
  var sid = a.getAttribute('data-sid') || '';
  var ct = /_b_/.test(url) ? 'form' : (/_c_/.test(url) ? 'dashboard' : 'response');
  try { window.parent.postMessage({type:'fpm-open-tab', view_url:url, title:t, sid:sid, content_type:ct}, '*'); }
  catch (e) { return true; }
  return false;
}

// Issue40: htm 스킬 단발 출력 문서 노출 (별도 섹션)
function _htmCardHtml(d) {
  // Issue69: htm 폴더 기본 경로는 생략, 파일명만 열기 버튼 옆에 표시
  const fname = (d.path || '').split('/').pop();
  // Issue169: '열기' 텍스트 → 열기 이모지(↗)만. title 로 의미 보강.
  // Issue194: 임베드(/hub-shell) 시 onclick 으로 부모 쉘 내부 탭 라우팅.
  const openLink = d.view_url
    ? `<a class="doc-open" href="${escapeHtml(d.view_url)}" target="_blank" data-title="${escapeHtml(d.title || fname)}" data-sid="${escapeHtml(d.sid || '')}" onclick="return fpmOpenInShell(event,this)" title="{T:htmDocs.openDocShort}">↗</a>`
    : `<span class="no-dash" title="{T:htmDocs.missing}">📂 ${escapeHtml(fname)}</span>`;
  // Issue169: 🆚 세션 — 이 문서를 만든 세션 탭으로 VSCode 포커스 (/open-session).
  //   sid 는 서버가 HTML 본문에서 추출. 없으면 버튼 미표시.
  const sessLink = d.sid
    ? `<a class="doc-sess" href="#" title="{T:htmDocs.focusSessionTitle}"`
      + ` onclick="event.preventDefault();event.stopPropagation();openSession('${escapeHtml(d.cwd)}','${escapeHtml(d.sid)}')">🆚</a>`
    : '';
  // B모드(ask 폼)만 API 응답 성공/실패 아이콘 표시. 비-B모드는 아이콘 없음.
  const qaIcon = d.is_ask
    ? (d.answered
        ? `<span class="qa-icon ok" title="{T:msg.qaOk}">✓</span>`
        : d.qa_failed
          ? `<span class="qa-icon err" title="{T:msg.qaErr}">✗</span>`
          : `<span class="qa-icon pending" title="{T:msg.qaPending}">⋯</span>`)
    : '';
  // Issue68: 본문 문서제목에서 중복 프로젝트명 접두사 제거 (헤드에 이미 표시)
  let cleanTitle = d.title || '';
  if (d.name && cleanTitle.toLowerCase().startsWith(d.name.toLowerCase())) {
    const rest = cleanTitle.slice(d.name.length).replace(/^[\\s—:-]+/, '');
    if (rest) cleanTitle = rest;
  }
  // Issue89: 선택된 프로젝트 카드 하이라이트 + 카드 전체 클릭 제거
  const selected = htmSelectedProjects.has(d.name);
  const cardCls = `card htm-doc${d.virtual ? ' virtual' : ''}${selected ? ' htm-prj-selected' : ''}`;
  return `<div class="${cardCls}" style="cursor:pointer" data-htmpath="${escapeHtml(d.path)}">
    <div class="card-head" style="background:${escapeHtml(d.color)}">
      <span class="name">${escapeHtml(d.emoji || '📁')} ${escapeHtml(d.name)}</span>
      <span class="head-right">${d.mtime ? `<span class="card-date">${escapeHtml(d.mtime)}</span>` : ''}${qaIcon}<button class="card-close" onclick="closeCard('htm','${escapeHtml(d.path)}',this)" title="{T:htmDocs.removeFromListTitle}" aria-label="{T:common.close}">✕</button></span>
    </div>
    <div class="card-body">
      <div class="dash-title">${escapeHtml(cleanTitle)}</div>
      ${d.summary ? `<div class="card-summary">${escapeHtml(d.summary)}</div>` : ''}
      <div class="actions">${openLink}${sessLink}<span class="doc-fname" title="${escapeHtml(d.path_display)}">${escapeHtml(fname)}</span></div>
    </div>
  </div>`;
}

function _htmFilterOptions() {
  const names = [...new Set(allHtmDocs.map(d => d.name).filter(Boolean))].sort();
  htmPrjFilter.innerHTML = '<option value="">{T:htmDocs.filterAdd}</option>' +
    names.filter(n => !htmSelectedProjects.has(n))
         .map(n => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('');
}

function _htmRenderChips() {
  const chips = document.getElementById('htm-filter-chips');
  if (!chips) return;
  chips.innerHTML = [...htmSelectedProjects].map(n =>
    `<span class="htm-chip">${escapeHtml(n)}<button class="htm-chip-rm" data-prjname="${escapeHtml(n)}" onclick="htmRemoveChip(this.dataset.prjname)" title="{T:htmDocs.filterRemove}" aria-label="{T:htmDocs.filterRemove}">✕</button></span>`
  ).join('');
}

const _HTM_FILTER_LS = 'htmPrjFilter';
function _htmSaveFilter() {
  try { localStorage.setItem(_HTM_FILTER_LS, JSON.stringify([...htmSelectedProjects])); } catch(e) {}
}
function _htmLoadFilter() {
  try {
    const v = localStorage.getItem(_HTM_FILTER_LS);
    if (v) { const a = JSON.parse(v); if (Array.isArray(a)) htmSelectedProjects = new Set(a); }
  } catch(e) {}
}

function htmRemoveChip(name) {
  htmSelectedProjects.delete(name);
  _htmSaveFilter();
  _htmFilterOptions();
  _htmRenderChips();
  applyHtmFilter();
}

async function closeHtmCard(event, cardEl) {
  // 링크·card-close ✕ 버튼은 각자 핸들러로 처리
  if (event.target.closest('a')) return;
  if (event.target.closest('.card-close')) return;
  const path = cardEl.dataset.htmpath;
  if (!path) return;
  cardEl.style.opacity = '0.35';
  cardEl.style.pointerEvents = 'none';
  try {
    const r = await fetch('/unregister-doc?type=htm&path=' + encodeURIComponent(path), {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    setTimeout(reload, 120);
  } catch (e) {
    toast('❌ ' + e.message, 'err');
    cardEl.style.opacity = '';
    cardEl.style.pointerEvents = '';
  }
}

function htmToggleProjectFilter(event, name) {
  // card-close 버튼·링크 클릭 버블링 차단
  if (event.target.closest('.card-close')) return;
  if (event.target.closest('a')) return;
  if (htmSelectedProjects.has(name)) {
    htmSelectedProjects.delete(name);
  } else {
    htmSelectedProjects.add(name);
  }
  _htmSaveFilter();
  _htmFilterOptions();
  _htmRenderChips();
  applyHtmFilter();
}

function applyHtmFilter() {
  const sec = document.getElementById('htm-docs-section');
  const hg = document.getElementById('htm-grid');
  const hc = document.getElementById('htm-count');
  if (!allHtmDocs.length) { sec.style.display = 'none'; hg.innerHTML = ''; return; }
  const list = htmSelectedProjects.size === 0
    ? allHtmDocs
    : allHtmDocs.filter(d => htmSelectedProjects.has(d.name));
  sec.style.display = '';
  hc.textContent = list.length < allHtmDocs.length
    ? `${list.length}/${allHtmDocs.length}` : String(allHtmDocs.length);
  hg.innerHTML = list.map(_htmCardHtml).join('');
}

let _htmFilterLoaded = false;
function renderHtmDocs(list) {
  allHtmDocs = list || [];
  if (!_htmFilterLoaded) { _htmLoadFilter(); _htmFilterLoaded = true; }
  _htmFilterOptions();
  _htmRenderChips();
  applyHtmFilter();
}

// Issue42: hook 활동 피드 — newest-first 스트림
const feedList = document.getElementById('feed-list');
const feedCount = document.getElementById('feed-count');
const hubFeed = document.getElementById('hub-feed');
const feedVisToggle = document.getElementById('feed-vis-toggle');
const feedCollapseAll = document.getElementById('feed-collapse-all');
const feedKeep = document.getElementById('feed-keep');
const feedClear = document.getElementById('feed-clear');
const FEED_KEEP_N = 20;  // "20개만" 버튼이 보존하는 최신 항목 수

// Issue279: 새 피드 도착 시 헤더 토글 아이콘 깜빡임 (기본 on, 고급옵션 feed_blink_on_new 으로 off)
let FEED_BLINK_ON_NEW = true;
let feedTopId = null;      // 직전 렌더의 최신(top) 항목 id — 변하면 신규 도착
let feedBlinkTimer = null;
function feedStateEmoji() { return hubFeed.classList.contains('hidden') ? '🙈' : '🙉'; }
function blinkFeedToggle() {
  if (!feedVisToggle) return;
  if (feedBlinkTimer) { clearInterval(feedBlinkTimer); feedBlinkTimer = null; }
  const alt = hubFeed.classList.contains('hidden') ? '🙉' : '🙈';  // 현재 상태의 반대
  let n = 0;
  feedBlinkTimer = setInterval(() => {
    const on = (n % 2 === 0);  // 켜진 프레임 = alt 이모지 + 녹색 배경 + 15% 확대
    feedVisToggle.textContent = on ? alt : feedStateEmoji();
    feedVisToggle.classList.toggle('blinking', on);
    if (++n >= 6) {  // 3회 깜빡(6스텝×120ms≈720ms)
      clearInterval(feedBlinkTimer); feedBlinkTimer = null;
      feedVisToggle.classList.remove('blinking');
      feedVisToggle.textContent = feedStateEmoji();  // 상태 아이콘 복원
    }
  }, 120);
}

// 펼친 detail 항목 일괄 접기
feedCollapseAll.addEventListener('click', () => {
  openFeedItems.clear();
  feedList.querySelectorAll('.feed-item.open').forEach(el => el.classList.remove('open'));
});

// 최신 N개만 남기고 나머지 제거 (hook-feed 버퍼 + hook-feed.json)
feedKeep.addEventListener('click', async () => {
  if (!await confirmModal(`활동 피드에서 최신 ${FEED_KEEP_N}개만 남기고 나머지를 제거합니다. 진행할까요?`)) return;
  feedKeep.disabled = true;
  try {
    const r = await fetch('/feed-clear?keep=' + FEED_KEEP_N, {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    openFeedItems.clear();
    await reload();
    toast(`✅ 활동 피드 ${j.removed_count}개 항목 제거 (최신 ${j.keep}개 보존)`, 'ok');
  } catch (e) {
    toast('❌ ' + e.message, 'err');
  } finally {
    feedKeep.disabled = false;
  }
});

// 활동 피드 전체 비우기 (hook-feed 버퍼 + hook-feed.json)
// confirmModal 사용 — 네이티브 confirm() 은 Firefox '추가 대화상자 차단' 시 무조건
// false 를 반환해 버튼이 조용히 죽는다 (Issue79 대칭 수정).
feedClear.addEventListener('click', async () => {
  if (!await confirmModal(t('feed.clearConfirm'))) return;
  feedClear.disabled = true;
  try {
    const r = await fetch('/feed-clear', {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    openFeedItems.clear();
    renderFeed([]);
    toast(`✅ 활동 피드 ${j.removed_count}개 항목 제거`, 'ok');
  } catch (e) {
    toast('❌ ' + e.message, 'err');
  } finally {
    feedClear.disabled = false;
  }
});
const FEED_ICONS = { Stop: '✅', Notification: '🔔', AskUserQuestion: '❓' };
const openFeedItems = new Set();  // 열린 detail 항목 id (reload 후에도 펼침 상태 유지)

function relTime(ts) {
  const sec = Math.max(0, Math.floor(Date.now() / 1000 - (Number(ts) || 0)));
  if (sec < 60) return sec + 's';
  if (sec < 3600) return Math.floor(sec / 60) + 'm';
  if (sec < 86400) return Math.floor(sec / 3600) + 'h';
  return Math.floor(sec / 86400) + 'd';
}

// Issue87: 헤더 H1 동적 부분 — 마지막 활동 피드(newest-first 첫 항목) 반영.
//   형식: " - {프로젝트 이모지} {프로젝트명} - {활동 요약}"
let BOTS_ERROR = '';   // 레지스트리 접근 실패 메시지 (빈 문자열이면 정상)
// Issue401: 펼쳐둔 카드의 bot_id. 주기 갱신이 grid.innerHTML 로 카드를 통째
//   재생성하므로, 이걸 두지 않으면 열어둔 상세가 갱신마다 닫힌다.
const openBotCards = new Set();
// prj3#Issue438 ③: 핀봇 현황 카드 — 활성(퇴근 아님) 봇은 카드로 렌더.
//   Issue400: 활성 0 이어도 섹션은 남기고 **유휴 요약 1줄**을 그린다. 전원 퇴근을 숨기면
//   "묻지 않아도 안다" 가 정작 필요한 순간(유휴가 정상인지 이상인지 판단할 때)에 무너진다.
//   숨기는 것은 fbot 미설치(total 0) 한 경우뿐.
function renderBotsIdle(total, today) {
  const parts = [escapeHtml(t('bots.idle', { n: total }))];
  // 원장을 못 읽었으면(빈 dict) 실적 절은 통째로 생략한다 — 0 으로 채우면 "오늘 아무 일도
  //   없었다" 는 **없는 사실**을 단언하게 된다.
  if (today && today.dispatched !== undefined) {
    let line = t('bots.todayLine', { d: today.dispatched, c: today.done });
    if (today.cancelled) line += ' · ' + t('bots.todayCancelled', { n: today.cancelled });
    parts.push(`<span title="${escapeHtml(t('bots.todayTitle'))}">${escapeHtml(line)}</span>`);
    parts.push(escapeHtml(today.last_ts
      ? t('bots.lastActivity', { t: relTime(today.last_ts) })
      : t('bots.lastNone')));
  }
  return `<div class="bot-card bot-idle">`
    + parts.join('<span class="bot-idle-sep">|</span>') + `</div>`;
}

function renderBots(bots, total, today, roster) {
  const sec = document.getElementById('bots-section');
  const grid = document.getElementById('bots-grid');
  const cnt = document.getElementById('bots-count');
  if (!sec || !grid) return;
  if (BOTS_ERROR) {
    // 레지스트리를 못 읽은 것과 "봇이 전원 퇴근" 은 다르다 — 전자는 오류로 세운다.
    sec.style.display = '';
    cnt.textContent = '!';
    grid.innerHTML = `<div class="bot-card bot-err">⚠ ${escapeHtml(t('bots.error'))}: ${escapeHtml(BOTS_ERROR)}</div>`;
    return;
  }
  // Issue400: 섹션을 통째로 숨기는 것은 **fbot 미설치**(total 0) 한 경우뿐이다.
  //   봇은 있는데 전원 퇴근인 상태를 숨기면, 사용자는 기능이 죽은 건지 봇이 노는
  //   건지 화면만 봐선 알 수 없어 결국 세션에 되묻는다 — prj3#Issue438 이 없애려던 상황.
  if (!total) { sec.style.display = 'none'; grid.innerHTML = ''; return; }
  sec.style.display = '';
  cnt.textContent = `${(bots || []).length}/${total}`;
  // Issue402 ⓑ: 개체 나열이 아니라 **조직 구조**로 보여준다. 진입 단위는 루트 봇(= 나와
  //   소통하는 핀봇)이다. roster(전원 명부)가 없으면 구버전 payload 이므로 평면 렌더로
  //   폴백한다 — 조직도 때문에 봇 카드가 통째로 사라지는 일은 없어야 한다.
  const idle = (!bots || !bots.length) ? renderBotsIdle(total, today || {}) : '';
  if (roster && roster.length) {
    grid.innerHTML = idle + renderBotGroups(bots || [], roster);
    // Issue560: 같은 틱에 폭을 맞춰야 한 칸짜리 그룹이 한 프레임 비치지 않는다
    fitBotGroups(grid);
    return;
  }
  if (idle) { grid.innerHTML = idle; return; }
  grid.innerHTML = (bots || []).map(botCard).join('');
}

// Issue402 ⓑ: 루트 봇 단위 그룹. 활성 봇은 기존 카드 그대로 쓰고(Issue401 아코디언
//   무회귀), 퇴근 봇은 한 줄 칩으로 남긴다 — 조직 구성원이므로 지우지 않되, 카드로
//   세우면 홈이 명부가 되어 "지금 무슨 일이 도는가" 가 묻힌다.
// Issue405: 퇴근 칩. 마지막 실행이 24h 이내면 상대시각을 덧붙여 "방금 퇴근" 과 "오래 전
//   퇴근" 을 화면에서 가른다 — 이 구분이 없어 사용자가 "나래 지금 도는가" 를 세션에
//   되물어야 했다. 24h 초과분은 칩을 그대로 두되 **툴팁에 절대시각**을 남긴다:
//   정보를 버리지 않으면서 홈이 명부로 번지는 것도 막는 절충이다.
const BOT_RECENT_SEC = 86400;
// Issue546: 퇴근 칩은 **기본 접힘 + 개수 상한**. Issue450 의 24h 창은 시간 기준뿐이라 웨이브 날
//   (24h 내 31 퇴근)엔 무력했다 — 그룹 아래 칩 30개. 펼쳐도 최신순 BOT_CHIP_MAX 까지만 칩이고
//   나머지는 조직도(?all=1) 링크다. Issue405 강조(24h·상대시각·툴팁)는 접힘 안에서 그대로 산다.
const BOT_CHIP_MAX = 6;
// Issue546: 펼친 그룹(root id) 집합 — 5초 재렌더에도 펼침 유지(Issue104 expandedCards 와 같은 패턴).
const openBotRest = new Set();
function botChip(m) {
  const label = `${m.state_emoji} ${m.title}`;
  const ts = Number(m.last_seen) || 0;
  // 기록이 아예 없는 봇(한 번도 일한 적 없음)은 없는 시각을 지어내지 않는다.
  if (!ts) return `<span class="bot-chip">${escapeHtml(label)}</span>`;
  const tip = t('bots.chipLastSeen', { t: new Date(ts * 1000).toLocaleString() });
  const fresh = (Date.now() / 1000 - ts) < BOT_RECENT_SEC;
  if (!fresh) return `<span class="bot-chip" title="${escapeHtml(tip)}">${escapeHtml(label)}</span>`;
  return `<span class="bot-chip bot-chip-recent" title="${escapeHtml(tip)}">${escapeHtml(label)}`
    + ` <span class="bot-chip-age">${escapeHtml(t('bots.chipCheckout', { t: relTime(ts) }))}</span></span>`;
}

// Issue547: 그룹 → 조직도 주소. prj 그룹은 org 탭의 그 prj, 본사는 org 탭 전체, 구 payload
//   (루트 봇 그룹)는 종전 `?root=`. `?root=` 에 prj 키를 넘기면 unknown_root 경고가 뜬다(Issue505).
function botGroupMapHref(g) {
  const m = g.head || g.members[0] || {};
  if (m.group) {
    return m.prj === null || m.prj === undefined
      ? '/fbot-map?tab=org'
      : `/fbot-map?tab=org&prj=${encodeURIComponent(m.prj)}`;
  }
  return `/fbot-map?root=${encodeURIComponent(g.root)}`;
}

function renderBotGroups(bots, roster) {
  const active = new Map(bots.map(b => [b.bot_id, b]));
  const order = [];
  const byRoot = new Map();
  // Issue547: 그룹 키는 prj 조직(group) — 구 payload(group 없음)는 루트 봇(root)으로 폴백한다.
  roster.forEach(m => {
    const gk = m.group || m.root;
    if (!byRoot.has(gk)) { byRoot.set(gk, { root: gk, head: null, members: [] }); order.push(gk); }
    const g = byRoot.get(gk);
    g.members.push(m);
    if ((m.group ? m.group_head : m.is_root)) g.head = m;
  });
  return order.map(rid => {
    const g = byRoot.get(rid);
    // 루트가 명부에서 사라진(끊긴 사슬) 경우에도 그룹은 남긴다 — 소속 봇이 통째로
    //   화면에서 증발하는 것보다 id 만 뜨는 편이 낫다.
    const head = g.head || { title: rid, role: '', color: '', icon_uri: '', state_emoji: '⚪' };
    // 활성 수는 **실제로 카드가 선 수**로 센다 — roster 의 active 플래그로 세면
    //   "활성 2" 라 써놓고 카드가 1장인 상태가 원리적으로 가능해진다(같은 스냅샷이라
    //   현실에선 안 갈리지만, 머리말이 본문과 어긋나는 종류의 거짓말은 구조로 막는다).
    const act = g.members.filter(m => active.has(m.bot_id)).length;
    // prj3#Issue611(사용자 지시 2026-09-10): **활성 0 인 조직은 그리지 않는다.** 팀장핀봇은
    //   프로젝트마다 한 명씩 상주해 20명을 넘고, 전원 퇴근이 정상 상태라 그대로 그리면
    //   홈이 조직 명부가 되어 "지금 무슨 일이 도는가" 가 묻힌다.
    //   ⚠️ Issue400 의 "전원 퇴근을 숨기지 않는다" 는 폐기가 아니라 **유휴 요약 1줄**
    //   (renderBotsIdle — 전원 퇴근 · N봇 · 오늘 실적)로 승계됐다. 그 줄이 남아 있는 한
    //   기능 사망(bots_total 0 → 섹션 자체 미표시)과 봇 유휴는 화면에서 계속 갈린다.
    //   전체 조직은 조직도(/fbot-map)가 담당한다.
    if (!act) return '';
    const badge = head.icon_uri
      ? `<img class="bot-icon bot-group-icon" src="${escapeHtml(head.icon_uri)}" alt="${escapeHtml(head.role || '')}">`
      : `<span class="bot-dot bot-group-icon"${head.color ? ` style="background:${escapeHtml(head.color)}"` : ''}></span>`;
    const cards = g.members.filter(m => active.has(m.bot_id))
                           .map(m => botCard(active.get(m.bot_id))).join('');
    const rest = g.members.filter(m => !active.has(m.bot_id));
    // prj1#Issue449: 퇴근 워커는 이슈마다 늘어나 칩 나열이 무한 성장한다(실측 11칩).
    //   **24h 이내 퇴근(방금까지 일한 봇)만 칩으로 남기고** 나머지는 활성 세션의
    //   "외 N개" 관례로 접는다 — 전체는 조직도(?all=1)가 담당한다.
    //   Issue400 의 "조용한 0 방지"는 요약 바(전원 퇴근·N봇)와 그룹 헤더(활성 0/N)가
    //   이미 지키고, 최근 퇴근 강조 사양(bot-chip-recent·상대시각·툴팁)은 그대로 생존한다.
    const recent = rest.filter(m => m.last_seen && (Date.now() / 1000 - m.last_seen) < BOT_RECENT_SEC);
    // Issue546: 최신순으로 BOT_CHIP_MAX 까지만 — 24h 창 안에 31 이 들어와도 칩은 6개다. 나머지는
    //   (24h 밖 + 상한 밖) 모두 "외 N개" 링크 하나로 간다. 기본은 접힘이고 토글 버튼 한 줄만 선다.
    recent.sort((a, b) => b.last_seen - a.last_seen);
    const shown = recent.slice(0, BOT_CHIP_MAX);
    const older = rest.length - shown.length;
    const isOpen = openBotRest.has(rid);
    const chips = rest.length
      ? `<button type="button" class="bot-rest-toggle" data-rest="${escapeHtml(rid)}" `
        + `aria-expanded="${isOpen}" title="${escapeHtml(t('bots.restTitle'))}">`
        + `${escapeHtml(t('bots.restToggle', { r: recent.length, n: rest.length }))} ${isOpen ? '▾' : '▸'}</button>`
        + `<div class="bot-group-rest"${isOpen ? '' : ' hidden'}>`
        + shown.map(botChip).join('')
        + (older > 0
           ? `<a class="bot-rest-more" href="${botGroupMapHref(g)}&all=1" `
             + `target="_blank" rel="noopener" title="${escapeHtml(t('bots.restTitle'))}">`
             + `${escapeHtml(t('bots.restMore', { n: older }))}</a>`
           : '')
        + `</div>`
      : '';
    // ⚠️ 조직도 링크는 **그룹 헤더**에만 둔다. 카드 본체 클릭은 Issue401 아코디언이
    //   이미 점유했고, 그것을 빼앗으면 상세 펼침이 통째로 죽는다(Issue401 25항 회귀).
    // Issue560: data-cards = 이 그룹이 차지할 열 수의 상한. 실제 폭은 fitBotGroups 가 정한다.
    return `<div class="bot-group" data-group="${escapeHtml(rid)}" data-cards="${act}">`
      + `<div class="bot-group-head">${badge}`
      + `<span class="bot-group-name">${escapeHtml(head.title)}</span>`
      + `<span class="bot-group-count">${escapeHtml(t('bots.groupCount', { a: act, n: g.members.length }))}</span>`
      + `<a class="bot-map-link" href="${botGroupMapHref(g)}" target="_blank"`
      + ` rel="noopener" title="${escapeHtml(t('bots.mapTitle'))}">👥</a>`
      + `</div><div class="bot-group-cards">${cards}</div>${chips}</div>`;
  }).join('');
}

// Issue560: 바깥 grid 의 **해석된** 열 수. CSS(auto-fill 320px)가 정한 값을 그대로 읽는다 —
//   폭·간격을 JS 에 복제하면 CSS 만 고쳤을 때 둘이 갈린다. 접힌 섹션(display:none)은 선언값
//   `repeat(...)`, 미표시는 `none` 을 돌려주므로 px 트랙만으로 된 값이 아니면 0(모름)이다.
function botGridCols(grid) {
  const tpl = String(getComputedStyle(grid).gridTemplateColumns || '').trim();
  return /^[\\d.]+px( [\\d.]+px)*$/.test(tpl) ? tpl.split(' ').length : 0;
}

// Issue560: 그룹 폭 = min(활성 카드 수, 열 수). 열 수를 넘겨 span 하면 암시 열이 생겨 가로로
//   넘친다. 모르면(0) 손대지 않는다 — 다음 ResizeObserver 통지가 다시 맞춘다.
function fitBotGroups(grid) {
  const cols = botGridCols(grid);
  if (!cols) return;
  grid.querySelectorAll('.bot-group').forEach(g => {
    const span = Math.max(1, Math.min(Number(g.dataset.cards) || 1, cols));
    g.style.gridColumn = `span ${span}`;
    g.style.setProperty('--bot-cols', span);
  });
}

// Issue560: 창 폭·활동 피드 토글·섹션 펼침으로 열 수가 바뀌면 다시 맞춘다. 콜백 안에서 바로
//   고치면 grid 높이가 같은 프레임에 또 변해 "ResizeObserver loop" 경고가 난다 → rAF 로 미룬다.
(function bindBotLayout() {
  const grid = document.getElementById('bots-grid');
  if (!grid || typeof ResizeObserver !== 'function') return;
  new ResizeObserver(() => requestAnimationFrame(() => fitBotGroups(grid))).observe(grid);
})();

// Issue505: 봇 **이름 자체**가 조직도 진입점이다(사용자 지시 2026-09-19 — "아이콘을 만들
//   것이 아님"). 카드 본체 클릭은 Issue401 아코디언이 계속 점유하므로 앵커를 이름에만 얹고,
//   토글 핸들러가 a 를 만나면 비켜선다(bindBotToggle 가드).
//   ⚠️ `?root=` 에 개체 봇 id 를 넘기면 안 된다 — root_filter 는 **루트 봇**과만 대조돼
//   (unknown_root) "알 수 없는 루트" 경고가 뜬다. 개체 지목은 board 탭의 해시가 담당한다.
function botNameLink(b) {
  const label = escapeHtml(b.title);
  if (!b.bot_id) return label;
  return `<a class="bot-name-link" href="/fbot-map?tab=board#bot=${encodeURIComponent(b.bot_id)}"`
    + ` target="_blank" rel="noopener" title="${escapeHtml(t('bots.openBoardTitle'))}">${label}</a>`;
}

function botCard(b) {
    // 아이콘 부재(파일 없음·상한 초과)는 개체 색 dot 으로 폴백 — 카드가 깨지지 않는다.
    const color = b.color || '';
    const badge = b.icon_uri
      ? `<img class="bot-icon" src="${escapeHtml(b.icon_uri)}" alt="${escapeHtml(b.role)}">`
      : `<span class="bot-dot"${color ? ` style="background:${escapeHtml(color)}"` : ''}></span>`;
    const stateTxt = (window.__i18n && window.__i18n['bots.state.' + b.state]) || b.state_label || b.state;
    const task = b.current_task
      ? `<div class="bot-task">${escapeHtml(b.current_task)}</div>`
      : `<div class="bot-task none">${t('bots.noTask')}</div>`;
    const stale = b.lease_stale ? ` <span class="bot-stale" title="${t('bots.staleTitle')}">${t('bots.stale')}</span>` : '';
    const prj = (b.prj !== null && b.prj !== undefined) ? `<span class="bot-role">prj${escapeHtml(b.prj)}</span>` : '';
    // Issue445 — 지시자·세션은 **표면**에 둔다. 펼쳐야 보이던 종전 배치는 "누가 시켰나" 를
    //   묻는 사람에게 답이 안 됐고(카드 15장을 하나씩 열어야 한다), 세션은 아예 없었다.
    //   ⚠️ 지시자는 **호칭**이다 — parent_title 이 비면(부모가 명부에서 사라짐) ID 로 폴백.
    const parentName = b.parent_title || b.parent_bot_id || '';
    const parentChip = parentName
      ? `<span class="bot-meta-chip" title="${escapeHtml(t('bots.parentTitle', { p: parentName }))}">`
        + `↳ ${escapeHtml(t('bots.parentBy', { p: parentName }))}</span>`
      : '';
    // 세션 UUID 는 앞 8자만 칩에 싣는다 — 카드 폭이 36자를 감당 못 한다. 전문은 툴팁과
    //   펼침 상세에 있고, 원문 대조가 필요하면 조직도 명부(/fbot-map)가 전문을 싣는다.
    const sidTip = [b.session_id, b.tmux_target].filter(Boolean).join(' · ');
    const sidChip = b.session_id
      ? `<span class="bot-meta-chip" title="${escapeHtml(t('bots.sessionTitle', { s: sidTip }))}">`
        + `⧉ ${escapeHtml(b.session_id.slice(0, 8))}</span>`
      : '';
    const meta = (parentChip || sidChip) ? `<div class="bot-meta">${parentChip}${sidChip}</div>` : '';
    const style = color ? ` style="border-left-color:${escapeHtml(color)}"` : '';
    const isOpen = openBotCards.has(b.bot_id);
    return `<div class="bot-card${isOpen ? ' open' : ''}"${style} data-bot="${escapeHtml(b.bot_id)}"`
      + ` role="button" tabindex="0" aria-expanded="${isOpen}" title="${escapeHtml(t('bots.toggleTitle'))}">`
      + `${badge}<div class="bot-body">`
      + `<div class="bot-name">${botNameLink(b)}<span class="bot-role">${escapeHtml(b.role)}</span>${prj}</div>`
      + `<div class="bot-state">${escapeHtml(b.state_emoji)} ${escapeHtml(stateTxt)}${stale}</div>${meta}${task}`
      + botDetail(b)
      + `</div></div>`;
}

// Issue401(prj3#Issue444): 펼침 상세 — payload 가 이미 들고 있는 값만 쓴다(서버 왕복 없음).
function botDetail(b) {
  const CAREER = { probation: 'career.probation', active: 'career.active',
                   leave: 'career.leave', terminated: 'career.terminated' };
  const rows = [[t('bots.d.id'), b.bot_id]];
  if (b.career) rows.push([t('bots.d.career'), t(CAREER[b.career] ? 'bots.' + CAREER[b.career] : b.career)]);
  // Issue445 — 종전엔 `fbot-lead` 같은 **ID 원문**만 떴다. 사람이 조직을 읽는 단위는
  //   호칭이므로 이름을 앞세우고 ID 는 괄호로 병기한다(대조는 여전히 ID 로 한다).
  if (b.parent_bot_id) {
    rows.push([t('bots.d.parent'), b.parent_title
      ? `${b.parent_title} (${b.parent_bot_id})` : b.parent_bot_id]);
  }
  // 봇 ↔ Claude 세션. 값이 없으면 행 자체를 만들지 않는다 — NULL 은 "미등록" 이 아니라
  //   pane/세션 기반 판정 불가이고(fbot-arch §결속 컬럼), 빈 칸으로 두는 편이 정확하다.
  if (b.session_id) rows.push([t('bots.d.session'), b.session_id]);
  if (b.tmux_target) rows.push([t('bots.d.pane'), b.tmux_target]);
  // lease 는 "얼마나 남았나 / 얼마나 지났나" 가 알고 싶은 것이지 epoch 이 아니다.
  if (b.lease_expires) {
    const d = Math.round((b.lease_expires * 1000 - Date.now()) / 60000);
    // Issue531: 수신대기 유예 구간은 크래시가 아니라 유휴다 — lease_idle 이 판정을 들고 온다.
    rows.push([t('bots.d.lease'), d >= 0 ? t('bots.leaseLeft', { m: d })
                                         : t(b.lease_idle ? 'bots.leaseIdle' : 'bots.leaseGone', { m: -d })]);
  }
  // 헤드의 .bot-task 는 2줄 clamp 다. 펼침에서 clamp 가 풀리므로 전문을 여기 다시
  //   싣지 않는다 — 같은 문자열을 두 번 보여주면 상세가 아니라 중복이다.
  return `<div class="bot-detail">` + rows.map(([k, v]) =>
    `${escapeHtml(k)}: ${escapeHtml(v)}`).join('\\n') + `</div>`;
}

// 카드 클릭·키보드 → 펼침 토글. 이벤트 위임이라 재렌더된 카드에도 그대로 붙는다.
//   유휴 요약 줄(.bot-idle)·오류 줄(.bot-err)에는 data-bot 이 없어 자동으로 제외된다.
(function bindBotToggle() {
  const grid = document.getElementById('bots-grid');
  if (!grid) return;
  const toggle = (card) => {
    const id = card.dataset.bot;
    if (openBotCards.has(id)) { openBotCards.delete(id); card.classList.remove('open'); }
    else { openBotCards.add(id); card.classList.add('open'); }
    card.setAttribute('aria-expanded', String(openBotCards.has(id)));
  };
  // Issue546: 퇴근 칩 한 줄 토글 — 카드 아코디언(Issue401)·이름 링크(Issue505)보다 먼저 가로챈다.
  //   <button> 이라 Enter/Space 는 브라우저가 click 으로 바꿔 준다(keydown 분기 불필요). 재렌더는
  //   openBotRest 를 읽으므로 DOM 직접 토글과 다음 폴링 결과가 갈리지 않는다.
  const toggleRest = (btn) => {
    const rid = btn.dataset.rest;
    const open = !openBotRest.has(rid);
    if (open) openBotRest.add(rid); else openBotRest.delete(rid);
    btn.setAttribute('aria-expanded', String(open));
    btn.textContent = btn.textContent.replace(/[▸▾]\\s*$/, open ? '▾' : '▸');
    const rest = btn.nextElementSibling;
    if (rest && rest.classList.contains('bot-group-rest')) rest.hidden = !open;
  };
  grid.addEventListener('click', (e) => {
    const rt = e.target.closest('.bot-rest-toggle[data-rest]');
    if (rt) { toggleRest(rt); return; }
    // Issue505: 이름 링크(조직도 이동)가 카드 안에 산다 — 앵커 클릭까지 토글로 삼으면
    //   새 탭이 열리는 동시에 카드가 접혔다 펴져 "무엇을 눌렀는지" 가 흐려진다.
    if (e.target.closest('a')) return;
    const card = e.target.closest('.bot-card[data-bot]');
    if (card) toggle(card);
  });
  grid.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    if (e.target.closest('a')) return;          // Issue505 — Enter 는 링크가 먼저 가져간다
    const card = e.target.closest('.bot-card[data-bot]');
    if (!card) return;
    e.preventDefault();   // Space 로 페이지가 스크롤되지 않게
    toggle(card);
  });
})();

function renderHeadline(feed) {
  const el = document.getElementById('hub-headline');
  if (!feed || !feed.length) { el.textContent = ''; return; }
  const it = feed[0];
  const name = it.name || '?';
  let title = it.summary || it.htm_title || it.event || '';
  // 요약이 프로젝트명으로 시작하면 중복 접두사 제거 (htm_title 폴백 대비)
  if (title.toLowerCase().startsWith(name.toLowerCase())) {
    title = title.slice(name.length).replace(/^[\\s—:\\-]+/, '') || title;
  }
  const emoji = it.emoji || '📁';
  el.textContent = ` - ${emoji} ${name}${title ? ' - ' + title : ''}`;
}

// Issue87: 중요 이벤트 칩 스트립 — 서버 중요도 결정 모듈(important_events) 렌더
const IMP_SNOOZE_MS = 30 * 60 * 1000;
function _impSnoozeKey(text) {
  try { return 'imp_sn_' + btoa(encodeURIComponent(text || '')).slice(0, 32); }
  catch { return 'imp_sn_' + (text || '').slice(0, 32); }
}
function _impIsSnoozed(text) {
  try { return parseInt(localStorage.getItem(_impSnoozeKey(text)) || '0', 10) > Date.now(); }
  catch { return false; }
}
function impDismiss(text) {
  try { localStorage.setItem(_impSnoozeKey(text), String(Date.now() + IMP_SNOOZE_MS)); } catch {}
  document.querySelectorAll('.imp-chip-wrap[data-imptext]').forEach(w => {
    if (w.dataset.imptext === text) w.remove();
  });
  const el = document.getElementById('hub-important');
  if (el && !el.querySelector('.imp-chip-wrap'))
    el.innerHTML = '<span class="imp-none">{T:msg.noImportant}</span>';
}
// Issue486: 세션 ID 클립보드 복사 (중요 칩 전용). insecure context(host-1.local 등)에서는
//   navigator.clipboard 가 없으므로 execCommand → prompt 3단 폴백 (Issue276 과 같은 규약).
//   ⚠️ await 뒤에 호출되면 사용자 제스처가 만료돼 clipboard/execCommand 가 거부될 수 있다.
//     그때도 prompt 가 sid 를 눈앞에 띄우므로 "복사할 방법이 없다" 로 끝나지는 않는다.
function impCopySid(sid, msgKey) {
  if (!sid) { toast(t('msg.itemNotFound'), 'err'); return; }
  const done = () => toast(t(msgKey || 'msg.sidCopied', {sid: sid}), 'ok');
  const fb = () => {
    try {
      const ta = document.createElement('textarea');
      ta.value = sid; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.focus(); ta.select();
      const r = document.execCommand('copy');
      document.body.removeChild(ta);
      if (r) { done(); return; }
    } catch (_) {}
    window.prompt(t('liveSessions.copySidTitle'), sid);
  };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(sid).then(done).catch(fb);
  } else { fb(); }
}

// Issue486: 중요 칩(응답 대기) 클릭 → 그 세션으로 이동. 이동이 불가능하면 세션 ID 를 복사한다.
//   - vscode/zed: /open-session 으로 에디터 탭 포커스. 실패(세션 소실·에디터 미기동)하면 sid 복사
//   - terminal(CLI): 에디터 포커스가 원천 불가(Issue177) → 곧바로 sid 복사. 사용자는 이 값으로
//     tmux 창을 찾거나 `claude --resume <sid>` 로 복귀한다
//   - sid 미해석(live 세션 매칭 실패): 종전 동작인 활동 피드 항목 포커스로 폴백
async function impGotoSession(el) {
  const sid = el.dataset.sid || '';
  const cwd = el.dataset.cwd || '';
  const origin = el.dataset.origin || '';
  const feedId = el.dataset.feed || '';
  if (!sid) { if (feedId) impFocusFeed(feedId); else toast(t('msg.itemNotFound'), 'err'); return; }
  if (origin !== 'vscode' && origin !== 'zed') { impCopySid(sid, 'msg.sidCopiedTerminal'); return; }
  try { await openSessionRaw(cwd, sid); }
  catch (e) { impCopySid(sid, 'msg.sidCopiedFallback'); }
}

// Issue87 후속: chip 본문 click → 활동 피드 해당 항목으로 스크롤 + 펼침
function impFocusFeed(feedId) {
  if (!feedId) return;
  const item = document.querySelector(`.feed-item[data-id="${CSS.escape(feedId)}"]`);
  if (!item) { toast(t('msg.itemNotFound'), 'err'); return; }
  openFeedItems.add(feedId);
  item.classList.add('open');
  item.scrollIntoView({ behavior: 'smooth', block: 'center' });
  item.style.transition = 'background 0.4s';
  const orig = item.style.background;
  item.style.background = 'color-mix(in srgb, var(--accent, #6cf) 30%, var(--bg))';
  setTimeout(() => { item.style.background = orig; }, 1200);
}
function renderImportant(list) {
  const el = document.getElementById('hub-important');
  const visible = (list || []).filter(ev => !_impIsSnoozed(ev.text || ''));
  if (!visible.length) {
    el.innerHTML = '<span class="imp-none">{T:msg.noImportant}</span>';
    return;
  }
  el.innerHTML = visible.map(ev => {
    const lvl = ['critical','warning','info'].includes(ev.level) ? ev.level : 'info';
    const inner = `${escapeHtml(ev.icon || '▪')} ${escapeHtml(ev.text || '')}`;
    const textAttr = escapeHtml(ev.text || '');
    let chip;
    if (ev.link) {
      chip = `<a class="imp-chip imp-${lvl}" href="${escapeHtml(ev.link)}" target="_blank" title="${escapeHtml(ev.text || '')}">${inner} ↗</a>`;
    } else if (ev.sid) {
      // Issue486: 세션이 특정된 칩 — 클릭 시 그 세션으로 이동(불가하면 sid 복사).
      //   값은 data-* 로 넘긴다(인라인 인자 문자열 이스케이프 지옥 회피).
      const tip = (ev.origin === 'vscode' || ev.origin === 'zed')
        ? t('msg.chipGotoSession') : t('msg.chipCopySid');
      chip = `<span class="imp-chip imp-${lvl}" title="${escapeHtml(tip)}"`
        + ` data-sid="${escapeHtml(String(ev.sid))}" data-cwd="${escapeHtml(String(ev.cwd || ''))}"`
        + ` data-origin="${escapeHtml(String(ev.origin || ''))}" data-feed="${escapeHtml(String(ev.feed_id || ''))}"`
        + ` onclick="impGotoSession(this)">${inner}</span>`;
    } else if (ev.feed_id) {
      const fid = escapeHtml(String(ev.feed_id));
      chip = `<span class="imp-chip imp-${lvl}" title="{T:msg.viewDetail}" onclick="impFocusFeed('${fid}')">${inner}</span>`;
    } else {
      chip = `<span class="imp-chip imp-${lvl}" title="${escapeHtml(ev.text || '')}">${inner}</span>`;
    }
    return `<span class="imp-chip-wrap" data-imptext="${textAttr}">${chip}<button class="imp-dismiss" onclick="impDismiss(this.closest('[data-imptext]').dataset.imptext)" title="{T:msg.hide30min}" aria-label="{T:common.hideLabel}">✕</button></span>`;
  }).join('');
}

// Issue47: 활동 피드 프로젝트 이모지·이름 표시 토글 (hub_setting.yml)
const FEED_SHOW_EMOJI = {FEED_SHOW_PROJECT_EMOJI};
const FEED_SHOW_NAME = {FEED_SHOW_PROJECT_NAME};
// Issue616_8: 활동 피드 노이즈 — «세션 종료 (other)» 가 피드의 절반이라 신호가 묻혔다.
//   ① 세션 종료는 기본 숨김(토글 · localStorage 기억) ② 연속된 동종 이벤트(종류+제목 동일)는 ×N 으로 묶는다.
//   순수 함수 — 입력 배열을 바꾸지 않는다(테스트 대상).
function isNoiseFeed(it) { return !!it && it.event === 'session_end'; }
function groupFeedRuns(list, showNoise) {
  const out = [];
  for (const it of list) {
    if (!showNoise && isNoiseFeed(it)) continue;
    const prev = out[out.length - 1];
    const key = (it.htm_title || it.summary || '');
    if (prev && prev.event === it.event && prev._key === key) { prev.count++; continue; }
    out.push(Object.assign({}, it, { count: 1, _key: key }));
  }
  return out;
}
let feedShowNoise = false;
try { feedShowNoise = localStorage.getItem('hubFeedShowNoise') === '1'; } catch (_) {}
let feedLastList = [];
const feedNoiseBtn = document.getElementById('feed-noise');
feedNoiseBtn.addEventListener('click', () => {
  feedShowNoise = !feedShowNoise;
  try { localStorage.setItem('hubFeedShowNoise', feedShowNoise ? '1' : '0'); } catch (_) {}
  renderFeed(feedLastList);
});
function renderFeed(rawList) {
  feedLastList = rawList;
  const hiddenNoise = feedShowNoise ? 0 : rawList.filter(isNoiseFeed).length;
  const anyNoise = rawList.some(isNoiseFeed);
  feedNoiseBtn.hidden = !anyNoise;
  feedNoiseBtn.textContent = feedShowNoise ? t('feed.noiseHide') : t('feed.noiseShow', {n: hiddenNoise});
  const list = groupFeedRuns(rawList, feedShowNoise);
  feedCount.textContent = rawList.length;
  // Issue279: 최신 항목 id 변화 = 신규 도착 → 헤더 토글 깜빡 (첫 렌더는 skip)
  const newTop = rawList.length ? rawList[0].id : null;
  if (FEED_BLINK_ON_NEW && feedTopId !== null && newTop && newTop !== feedTopId) blinkFeedToggle();
  feedTopId = newTop;
  if (!list.length) {
    feedList.innerHTML = '<div class="feed-empty">{T:feed.empty}</div>';
    return;
  }
  feedList.innerHTML = list.map(it => {
    const isOpen = openFeedItems.has(it.id);
    // Issue42_1: htm 문서 연결 시 카드 제목(htm_title)을 피드 제목으로 사용
    const summaryText = it.htm_title || it.summary || it.event;
    // Issue65: detail 에 제목 포함 — 한 줄 클램프로 잘린 전체 제목 복구 경로
    const detail = ['event: ' + (it.event || ''), 'cwd: ' + (it.cwd || ''),
                    t('feed.titlePrefix') + (summaryText || ''),
                    (it.detail || t('feed.noDetail'))].map(escapeHtml).join('\\n');
    // Issue42_2: htm view_url 있으면 열기 아이콘
    const openIcon = it.htm_view_url
      ? `<a class="feed-open" href="${escapeHtml(it.htm_view_url)}" target="_blank" title="{T:htmDocs.openDoc}">↗</a>`
      : '';
    // Issue67: 항목 배경에 프로젝트색 좌→우 그래디언트 (좌측만 옅게, 우측은 카드 배경 수렴)
    const feedStyle = `border-left-color:${escapeHtml(it.color)};background:linear-gradient(to right, color-mix(in srgb, ${escapeHtml(it.color)} 22%, var(--bg)), var(--bg))`;
    return `<div class="feed-item${isOpen ? ' open' : ''}" data-id="${escapeHtml(it.id)}" style="${feedStyle}">
      <div class="feed-item-head">
        ${(FEED_SHOW_EMOJI && it.emoji) ? `<span class="feed-proj-emoji" data-cwd="${escapeHtml(it.cwd)}" title="{T:common.openVscodeTitle}">${escapeHtml(it.emoji)}</span>` : ''}
        ${FEED_SHOW_NAME ? `<a class="feed-title" data-cwd="${escapeHtml(it.cwd)}" title="{T:common.openVscodeTitle}">${escapeHtml(it.name)}</a>` : ''}
        <span class="feed-summary" title="${escapeHtml(summaryText)}">${escapeHtml(summaryText)}</span>
        ${it.count > 1 ? `<span class="feed-x" title="${escapeHtml(t('feed.groupTitle', {n: it.count}))}">×${it.count}</span>` : ''}
        ${openIcon}
        <span class="feed-age">${relTime(it.ts)}</span>
      </div>
      <div class="feed-detail">${detail}</div>
    </div>`;
  }).join('');
}

// 제목 클릭 → VSCode 열기 / 본문 클릭 → detail 토글 (이벤트 위임 + 버블링 분리)
feedList.addEventListener('click', (e) => {
  // 아이콘·프로젝트 이모지·프로젝트명 어느 것을 눌러도 VSCode 로 연다
  const openEl = e.target.closest('.feed-title, .feed-proj-emoji');
  if (openEl) {
    e.stopPropagation();
    openProject(openEl.dataset.cwd);
    return;
  }
  // Issue42_2: 열기 아이콘 클릭 — anchor 기본 동작(새 탭)만, detail 토글 차단
  if (e.target.closest('.feed-open')) { e.stopPropagation(); return; }
  const item = e.target.closest('.feed-item');
  if (!item) return;
  const id = item.dataset.id;
  if (openFeedItems.has(id)) { openFeedItems.delete(id); item.classList.remove('open'); }
  else { openFeedItems.add(id); item.classList.add('open'); }
});

async function openProject(cwd) {
  if (!cwd) { toast(t('msg.noCwd'), 'err'); return; }
  try {
    const r = await fetch('/open-project', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({cwd})
    });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    // Issue237: 원격 응답이면 클라이언트측 vscode-remote:// URI 를 브라우저가 발사.
    if (j.uri) { window.location.href = j.uri; return; }
    toast(t('msg.vscodeOpened', {cwd: cwd}), 'ok');
  } catch (e) {
    toast('❌ ' + e.message, 'err');
  }
}

// Issue131: 활성 세션 행 클릭 → 해당 Claude Code 세션 탭으로 포커스
//   (vscode://anthropic.claude-code/open?session=<sid>). 워크스페이스(cwd)가 열려 있어야 포커스됨.
// Issue486: 실패를 삼키지 않는 원형. 호출부가 "실패하면 sid 복사" 같은 폴백을 걸 수 있어야 하는데,
//   종전 openSession 은 catch 안에서 toast 로 끝내 실패 사실이 밖으로 나오지 않았다.
async function openSessionRaw(cwd, sid) {
  if (!cwd || !sid) throw new Error(t('msg.noCwdSid'));
  const r = await fetch('/open-session', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({cwd, sid})
  });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
  // Issue237: 원격 응답이면 folder_uri 로 Remote-SSH 창 보장 후 세션 URI 로 탭 포커스.
  if (j.uri) {
    if (j.folder_uri) { try { window.open(j.folder_uri); } catch (e2) {} }
    window.location.href = j.uri; return;
  }
  toast(t('msg.sessionTabOpened'), 'ok');
}
async function openSession(cwd, sid) {
  try { await openSessionRaw(cwd, sid); }
  catch (e) { toast('❌ ' + e.message, 'err'); }
}

// Issue762_4: 호스트 세션(Orca) 클릭 → /open-session 이 그 호스트 창으로 옮긴다. viewer 응답이면 대화 기록 뷰어.
async function openSessionOnHost(cwd, sid, viewUrl, title) {
  try {
    const r = await fetch('/open-session', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({cwd, sid})
    });
    const j = await r.json();
    if (r.ok && j.status === 'opened-host') { toast(t('msg.sessionTabOpened'), 'ok'); return; }
    openSessionViewer((j && j.view_url) || viewUrl, title);
  } catch (e) { openSessionViewer(viewUrl, title); }
}

// Issue219: 터미널(CLI) 세션 클릭 → JSONL transcript 뷰어(/s/{h}/{sid}?token=) 열기.
//   VSCode 포커스 불가 세션도 대화 내용 확인 가능. 임베드(hub-shell) 시 부모 쉘 내부 탭으로,
//   비임베드(직접 /hub)면 새 탭. 뷰어 SPA 는 origin 무관하게 jsonl 을 읽어 렌더한다.
function openSessionViewer(url, title) {
  if (!url) { toast(t('liveSessions.sidMenuViewNoUrl'), 'err'); return; }
  if (window.top !== window.self) {
    try {
      window.parent.postMessage({type:'fpm-open-tab', view_url:url, title:(title||'세션'), content_type:'response'}, '*');
      return;
    } catch (e) { /* fall through to new tab */ }
  }
  window.open(url, '_blank');
}

// 사이드바 숨김/보기 — localStorage 우선, 없으면 hub_setting.yml 기본값
function applyFeedVisible(visible) {
  hubFeed.classList.toggle('hidden', !visible);
  // 헤더 토글 아이콘: 현재 상태 표현 — 보임=🙉(눈 뜸) / 숨김=🙈(눈 가림)
  if (feedVisToggle) feedVisToggle.textContent = visible ? '🙉' : '🙈';
}
function setFeedVisible(visible) {
  applyFeedVisible(visible);
  localStorage.setItem('hubFeedVisible', visible ? '1' : '0');
}
feedVisToggle.addEventListener('click', () => setFeedVisible(hubFeed.classList.contains('hidden')));
(function initFeedVisible() {
  const stored = localStorage.getItem('hubFeedVisible');
  const def = {FEED_DEFAULT_VISIBLE};
  applyFeedVisible(stored == null ? def : stored === '1');
})();

function renderProjects(projects) {
  if (!projects.length) { grid.innerHTML = ''; return; }  // Issue43: dashboard 없으면 비워둠
  const filterVal = filterSel.value;
  const sortVal = sortSel.value;
  // 모든 dash 를 평탄화 + project 메타 동행
  const items = [];
  for (const p of projects) {
    if (!p.dashes.length) {
      items.push({proj: p, dash: null});
      continue;
    }
    for (const d of p.dashes) items.push({proj: p, dash: d});
  }
  // filter
  const filtered = items.filter(it => {
    if (!it.dash) return filterVal === 'all';
    if (filterVal === 'all') return true;
    return (it.dash.status || '').toLowerCase() === filterVal;
  });
  // Issue38: sort. dashed 카드 우선, dashless 끼리는 name 으로 stable.
  // 진행률순은 null progress 를 뒤로 보내고 동률은 mtime desc tiebreaker 적용.
  const mtimeDesc = (a, b) => (b.dash.mtime || '').localeCompare(a.dash.mtime || '');
  filtered.sort((a, b) => {
    if (!a.dash && !b.dash) return (a.proj.name || '').localeCompare(b.proj.name || '');
    if (!a.dash) return 1;
    if (!b.dash) return -1;
    if (sortVal === 'name') {
      const byName = (a.proj.name || '').localeCompare(b.proj.name || '');
      return byName !== 0 ? byName : mtimeDesc(a, b);
    }
    if (sortVal === 'progress') {
      const pa = a.dash.progress, pb = b.dash.progress;
      const naN = (pa == null), nbN = (pb == null);
      if (naN && nbN) return mtimeDesc(a, b);
      if (naN) return 1;
      if (nbN) return -1;
      const diff = pb - pa;
      return diff !== 0 ? diff : mtimeDesc(a, b);
    }
    // recent (mtime desc)
    return mtimeDesc(a, b);
  });
  const cards = [];
  const newSnap = {};
  for (const it of filtered) {
    const p = it.proj, d = it.dash;
    if (!d) {
      cards.push(`<div class="card"><div class="card-head" style="background:${escapeHtml(p.color)}"><span class="name">${escapeHtml(p.emoji || '📁')} ${escapeHtml(p.name)}</span></div><div class="card-body"><div class="no-dash">{T:dashboard.empty}</div></div></div>`);
      continue;
    }
    const pct = (typeof d.progress === 'number') ? Math.max(0, Math.min(100, d.progress)) : null;
    const isVirtual = !!p.virtual;
    // Issue138: stop 버튼은 runner 생존 + non-terminal 일 때만. done/stopped/stale/missing
    //   또는 runner pid 사망(서버 runner_alive=false) 후에는 "stop" 이 의미 없고 오히려
    //   "아직 살아있음"으로 오인된다 → 숨김. 카드 제거는 ✕(card-close)/하단 정리 버튼.
    const stTerm = (d.status || '').toLowerCase();
    const isTerminal = /(^|[^a-z])(done|stopped|stop|stale|missing)([^a-z]|$)/.test(stTerm);
    // Issue32/Issue39: 가상 프로젝트 (system/___pm-tmp) 는 token 없음 → stop/open 비활성
    const stopBtn = (d.pid && p.token && !isVirtual && d.runner_alive && !isTerminal) ? `<button class="stop" onclick="stopRunner('${escapeHtml(p.cwd)}','${escapeHtml(p.token)}',${d.pid},this)">⏹ stop pid=${d.pid}</button>` : '';
    const openLink = (d.view_url && p.token && !isVirtual)
      ? `<a href="${escapeHtml(d.view_url)}" target="_blank">{T:common.open}</a>`
      : `<span class="no-dash" title="{T:dashboard.externalNoView}">📂 ${escapeHtml(d.path_display || d.path)}</span>`;
    const key = dashKey(p, d);
    newSnap[key] = {progress: pct, mtime: d.mtime};
    const prev = lastSnap[key];
    const changed = prev && (prev.progress !== pct || prev.mtime !== d.mtime);
    // sparkline history accumulation
    if (pct != null) {
      progressHist[key] = (progressHist[key] || []).slice(-19);
      const hist = progressHist[key];
      if (!hist.length || hist[hist.length - 1] !== pct) hist.push(pct);
    }
    const spark = sparkSvg(progressHist[key] || []);
    cards.push(`<div class="card${changed ? ' diff-recent' : ''}${isVirtual ? ' virtual' : ''}">
      <div class="card-head" style="background:${escapeHtml(p.color)}">
        <span class="name">${escapeHtml(p.emoji || '📁')} ${escapeHtml(p.name)}</span>
        <span class="head-right">${d.status ? `<span class="badge">${escapeHtml(d.status)}</span>` : ''}<button class="card-close" onclick="closeCard('dash','${escapeHtml(d.path)}',this)" title="{T:htmDocs.removeFromListTitle}" aria-label="{T:common.close}">✕</button></span>
      </div>
      <div class="card-body">
        <div class="dash-title">${escapeHtml(d.title || d.path.split('/').pop())}</div>
        ${pct != null ? `<div class="progress-wrap"><div class="progress-bar" style="width:${pct}%"></div></div>${spark}<div class="meta"><span>${pct}%</span><span>${escapeHtml(d.mtime || '')}</span></div>` : `<div class="meta"><span>—</span><span>${escapeHtml(d.mtime || '')}</span></div>`}
        <div class="actions">
          ${openLink}
          ${stopBtn}
        </div>
      </div>
    </div>`);
  }
  grid.innerHTML = cards.join('') || '<div class="empty">{T:dashboard.filterEmpty}</div>';
  lastSnap = newSnap;
}

filterSel.addEventListener('change', reload);
sortSel.addEventListener('change', reload);

// Issue137: 빈(프롬프트 전) 좀비 claude 세션 일괄 종료 + 새로고침.
//   서버가 titled/dashboard 는 제외하고 빈 live 세션의 live_pid 만 SIGTERM.
async function killEmptyLive(btn) {
  if (!confirm(t('liveSessions.zombieConfirm'))) return;
  if (btn) btn.disabled = true;
  try {
    const r = await fetch('/kill-empty-live', {method: 'POST', headers: {'Content-Type': 'application/json'}});
    const j = await r.json();
    if (r.ok) {
      toast(`🧟 좀비 ${j.killed_count}개 종료 (카드 ${j.pruned}개 정리)`, 'ok');
      setTimeout(reload, 400);
    } else {
      toast(`❌ ${j.error || 'fail'}`, 'err');
      if (btn) btn.disabled = false;
    }
  } catch (e) {
    toast('❌ ' + e.message, 'err');
    if (btn) btn.disabled = false;
  }
}

async function stopRunner(cwd, token, pid, btn) {
  if (!confirm(`PID ${pid} runner 중단?`)) return;
  // Issue64: 결과/에러는 toast 로만 표시. 종전엔 btn.textContent 에 긴 에러문
  //   ('pid not registered for this cwd')을 주입해 1.6em 아이콘 버튼(✕)의
  //   레이아웃이 깨졌다. 실패 시 원래 버튼 내용을 복원한다.
  const orig = btn.innerHTML;
  btn.disabled = true;
  try {
    const cwd_enc = encodeURIComponent(cwd);
    const tok_enc = encodeURIComponent(token);
    const r = await fetch(`/control?cwd=${cwd_enc}&token=${tok_enc}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action: 'stop', pid: pid})
    });
    const j = await r.json();
    if (r.ok) {
      toast(`✅ runner ${j.status} (pid ${pid})`, 'ok');
      setTimeout(reload, 500);
    } else {
      toast(`❌ ${j.error || 'fail'}`, 'err');
      btn.disabled = false;
      btn.innerHTML = orig;
    }
  } catch (e) {
    toast('❌ ' + e.message, 'err');
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

// Issue66: 큐 dashboard graceful 제거 — supervisor 에 SIGUSR2 (action=remove)
async function removeQueueDash(cwd, token, supervisorPid, sid, btn) {
  if (!confirm(`큐 dashboard (supervisor PID ${supervisorPid}) 를 graceful 회수합니다. 진행 중인 작업은 sentinel 출력 후 종료됩니다. 계속할까요?`)) return;
  const orig = btn.innerHTML;
  btn.disabled = true;
  try {
    const cwd_enc = encodeURIComponent(cwd);
    const tok_enc = encodeURIComponent(token);
    const r = await fetch(`/control?cwd=${cwd_enc}&token=${tok_enc}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action: 'remove', supervisor_pid: supervisorPid, sid: sid})
    });
    const j = await r.json();
    if (r.ok) {
      const statusMsg = j.status === 'already_dead' ? t('liveSessions.alreadyDead', {pid: supervisorPid}) : t('liveSessions.removing', {pid: supervisorPid});
      toast(`✅ ${statusMsg}`, 'ok');
      setTimeout(reload, 800);
    } else {
      toast(`❌ ${j.error || 'fail'}`, 'err');
      btn.disabled = false;
      btn.innerHTML = orig;
    }
  } catch (e) {
    toast('❌ ' + e.message, 'err');
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

// Issue132: live(claude) 세션 카드 수동 dismiss — 프로세스 kill 아님, 카드(sessions entry)만 제거.
//   VSCode 가 세션 종료 후에도 claude 프로세스를 살려둬 빈 카드가 잔존할 때 수동 정리용.
async function dismissSession(cwd, token, sid, btn) {
  if (!confirm(t('liveSessions.dismissConfirm'))) return;
  const orig = btn.innerHTML;
  btn.disabled = true;
  try {
    const cwd_enc = encodeURIComponent(cwd);
    const tok_enc = encodeURIComponent(token);
    const sid_enc = encodeURIComponent(sid);
    const r = await fetch(`/session/dismiss?cwd=${cwd_enc}&token=${tok_enc}&sid=${sid_enc}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'}
    });
    const j = await r.json();
    if (r.ok) {
      toast(j.pruned ? t('msg.cardHidden') : t('msg.alreadyRemoved'), 'ok');
      setTimeout(reload, 400);
    } else {
      toast(`❌ ${j.error || 'fail'}`, 'err');
      btn.disabled = false;
      btn.innerHTML = orig;
    }
  } catch (e) {
    toast('❌ ' + e.message, 'err');
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

// Issue66 Phase 7: 큐 dashboard 승인 게이트 — waiting_approval 항목 진행 승인
async function approveQueueItem(cwd, token, sid, item, btn) {
  if (!confirm(t('liveSessions.approveConfirm', {item: item}))) return;
  const orig = btn.innerHTML;
  btn.disabled = true;
  try {
    const cwd_enc = encodeURIComponent(cwd);
    const tok_enc = encodeURIComponent(token);
    const r = await fetch(`/control?cwd=${cwd_enc}&token=${tok_enc}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action: 'approve', item: item, sid: sid})
    });
    const j = await r.json();
    if (r.ok) {
      toast(t('msg.approved', {item: item}), 'ok');
      setTimeout(reload, 800);
    } else {
      toast(`❌ ${j.error || 'fail'}`, 'err');
      btn.disabled = false;
      btn.innerHTML = orig;
    }
  } catch (e) {
    toast('❌ ' + e.message, 'err');
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

const toastEl = document.getElementById('toast');
let toastTimer = null;
function toast(msg, kind) {
  toastEl.textContent = msg;
  toastEl.className = 'toast show ' + (kind || '');
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.className = 'toast'; }, 4000);
}

// 인페이지 확인 모달 — 브라우저 네이티브 confirm() 은 Firefox '추가 대화상자
// 차단' 체크 시 무조건 false 를 반환해 버튼이 조용히 죽는다. 모달은 차단 불가.
function confirmModal(msg) {
  return new Promise(resolve => {
    const m = document.getElementById('cf-modal');
    document.getElementById('cf-msg').textContent = msg;
    let done = false;
    const ok = document.getElementById('cf-ok');
    const cancel = document.getElementById('cf-cancel');
    const x = document.getElementById('cf-x');
    const finish = (v) => {
      if (done) return;
      done = true;
      m.hidden = true;
      ok.removeEventListener('click', onOk);
      cancel.removeEventListener('click', onCancel);
      x.removeEventListener('click', onCancel);
      m.removeEventListener('click', onBackdrop);
      document.removeEventListener('keydown', onKey);
      resolve(v);
    };
    const onOk = () => finish(true);
    const onCancel = () => finish(false);
    const onBackdrop = (e) => { if (e.target === m) finish(false); };
    const onKey = (e) => { if (e.key === 'Escape') finish(false); };
    ok.addEventListener('click', onOk);
    cancel.addEventListener('click', onCancel);
    x.addEventListener('click', onCancel);
    m.addEventListener('click', onBackdrop);
    document.addEventListener('keydown', onKey);
    m.hidden = false;
    ok.focus();
  });
}

// Issue41: clear 는 registry 항목만 제거 — 실제 파일은 보존
const clearBtn = document.getElementById('btn-clear-done');
clearBtn.addEventListener('click', async () => {
  if (!await confirmModal(t('dashboard.clearConfirm'))) return;
  clearBtn.disabled = true;
  const origLabel = clearBtn.textContent;
  clearBtn.textContent = t('common.cleaning');
  try {
    const r = await fetch('/clear-done', {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    if (j.removed_count === 0) {
      toast(t('dashboard.noClearTarget'), 'ok');
    } else {
      toast(`✅ ${j.removed_count}개 목록에서 제거 (파일 보존)`, 'ok');
    }
    setTimeout(reload, 300);
  } catch (e) {
    toast('❌ ' + e.message, 'err');
  } finally {
    clearBtn.disabled = false;
    clearBtn.textContent = origLabel;
  }
});

// Issue137: 좀비 킬러 버튼 바인딩 (활성 세션 섹션 헤더)
const zombieBtn = document.getElementById('btn-zombie');
if (zombieBtn) zombieBtn.addEventListener('click', () => killEmptyLive(zombieBtn));

// Issue41: 디스크 재스캔 — 등록 누락분 registry 수거 (수동 부트스트랩)
const rescanBtn = document.getElementById('btn-rescan');
rescanBtn.addEventListener('click', async () => {
  rescanBtn.disabled = true;
  const origLabel = rescanBtn.textContent;
  rescanBtn.textContent = t('statusbar.scanning');
  try {
    const r = await fetch('/hub-rescan', {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    const a = j.added || {};
    const total = (a.htm || 0) + (a.dash || 0);
    if (total === 0) {
      toast(t('statusbar.noRescan'), 'ok');
    } else {
      toast(`✅ registry 수거 — hub ${a.htm || 0} / dash ${a.dash || 0}`, 'ok');
    }
    setTimeout(reload, 300);
  } catch (e) {
    toast('❌ ' + e.message, 'err');
  } finally {
    rescanBtn.disabled = false;
    rescanBtn.textContent = origLabel;
  }
});

// htm 문서 목록 정리 — keep=0 전체 제거 / keep=12 최신 12개 보존 (registry 만, 파일 보존)
async function clearHtmDocs(keep, btn) {
  const allBtns = [document.getElementById('btn-htm-keep'),
                   document.getElementById('btn-htm-clear')];
  const labels = allBtns.map(b => b.textContent);
  allBtns.forEach(b => b.disabled = true);
  btn.textContent = t('common.cleaning');
  try {
    const r = await fetch('/clear-htm-docs?keep=' + keep, {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    if (j.removed_count === 0) {
      toast(t('htmDocs.noClearTarget'), 'ok');
    } else {
      toast(`✅ hub 문서 ${j.removed_count}개 목록에서 제거 (${j.total}개 중, 파일 보존)`, 'ok');
    }
    setTimeout(reload, 300);
  } catch (e) {
    toast('❌ ' + e.message, 'err');
  } finally {
    allBtns.forEach((b, i) => { b.disabled = false; b.textContent = labels[i]; });
  }
}
htmPrjFilter.addEventListener('change', () => {
  const v = htmPrjFilter.value;
  if (!v) return;
  htmSelectedProjects.add(v);
  htmPrjFilter.value = '';
  _htmSaveFilter();
  _htmFilterOptions();
  _htmRenderChips();
  applyHtmFilter();
});
document.getElementById('htm-grid').addEventListener('click', e => {
  if (e.target.closest('.card-close')) return;
  if (e.target.closest('a')) return;
  const card = e.target.closest('[data-htmpath]');
  if (!card) return;
  card.classList.toggle('expanded');
});
document.getElementById('btn-htm-keep').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  if (!await confirmModal(t('htmDocs.keepConfirm'))) return;
  clearHtmDocs(12, btn);
});
document.getElementById('btn-htm-clear').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  if (!await confirmModal(t('htmDocs.clearConfirm'))) return;
  clearHtmDocs(0, btn);
});

// Issue49: 카드 '닫기' — 단일 registry 항목 제거 (hub 목록에서만, 실제 파일 보존)
async function closeCard(type, path, btn) {
  btn.disabled = true;
  const orig = btn.textContent;
  btn.textContent = '⋯';
  try {
    const r = await fetch('/unregister-doc?type=' + encodeURIComponent(type)
      + '&path=' + encodeURIComponent(path), {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    toast(j.removed ? t('htmDocs.removed') : t('htmDocs.alreadyRemoved'), 'ok');
    setTimeout(reload, 200);
  } catch (e) {
    toast('❌ ' + e.message, 'err');
    btn.disabled = false;
    btn.textContent = orig;
  }
}

// Project List 팝업 — Projects.md 목록 표시 (읽기 전용, 수정 기능 추후 구현)
const plModal = document.getElementById('pl-modal');
const plBody = document.getElementById('pl-body');

// Issue590: 헤더 클릭 정렬 — 상태는 localStorage `plSort` 영속(Issue160·529 와 같은 원리).
//   순환: 다른 키 → asc, 같은 키 asc → desc → 해제(Projects.md 원 순서). 동률은 원 순서 유지.
const PL_SORT_LS = 'plSort';
const PL_SORT_KEYS = ['hub', 'id', 'name', 'domain', 'path', 'desc', 'map'];
function plLoadSort() {
  try {
    const v = JSON.parse(localStorage.getItem(PL_SORT_LS) || 'null');
    if (v && PL_SORT_KEYS.includes(v.key)) return {key: v.key, dir: v.dir === 'desc' ? 'desc' : 'asc'};
  } catch (e) {}
  return null;
}
function plSaveSort(sort) {
  try { localStorage.setItem(PL_SORT_LS, JSON.stringify(sort || null)); } catch (e) {}
}
function plNextSort(cur, key) {
  if (!cur || cur.key !== key) return {key: key, dir: 'asc'};
  return cur.dir === 'asc' ? {key: key, dir: 'desc'} : null;
}
function plSortList(list, sort) {
  if (!sort || !sort.key) return list.slice();
  // 번호는 `9a` 같은 접미 id 가 있어 numeric collator 로 자연 정렬 (0 < 9 < 9a < 10)
  const coll = new Intl.Collator('ko', {numeric: true, sensitivity: 'base'});
  const val = p => sort.key === 'hub' ? (p.htm_off ? 1 : 0)
    : sort.key === 'map' ? (p.issue_map ? 0 : 1)
    : String(p[sort.key] == null ? '' : p[sort.key]);
  const sign = sort.dir === 'desc' ? -1 : 1;
  return list.map((p, i) => [p, i]).sort((a, b) => {
    const va = val(a[0]), vb = val(b[0]);
    const c = typeof va === 'number' ? va - vb : coll.compare(va, vb);
    return c ? c * sign : a[1] - b[1];
  }).map(x => x[0]);
}
let plSort = plLoadSort();
let plLastList = [];

function renderProjectList(list) {
  plLastList = list;
  if (!list.length) { plBody.innerHTML = '<div class="empty">{T:projectList.empty}</div>'; return; }
  const sorted = plSortList(list, plSort);
  const sortAttr = k => ` data-sort="${k}" class="pl-sortable${plSort && plSort.key === k ? ' pl-sort-' + plSort.dir : ''}"`;
  // Issue368: `Map` 셀 — 판정·툴팁·링크 규약을 카드 🗺️ 와 공유한다(같은 서버 필드, 같은 URL).
  //   미보유도 아이콘 자리를 비우지 않는다 — 카드는 목록이 아니라 "볼 것이 있을 때만" 뜨는
  //   자리지만, 표에서는 빈 칸이 "맵 없음"인지 "판정 실패"인지 구분되지 않기 때문이다.
  //   ⚠️ t() 인자는 리터럴 고정 — test_i18n_parity.py 의 참조 키 스캔이 정규식이다.
  const mapTitleOk = t('liveSessions.issueMapTitle');
  const mapTitleStale = t('liveSessions.issueMapStaleTitle');
  const mapTitleNone = t('projectList.mapNone');
  const rows = sorted.map(p => {
    const off = !!p.htm_off;
    const reason = off ? (p.htm_reason || 'hub off') : t('projectList.reasonOn');
    const mapCell = p.issue_map
      ? `<a class="pl-map-ico${p.issue_map_stale ? ' stale' : ''}" href="/issue-map?cwd=${encodeURIComponent(p.path)}" target="_blank" data-title="${escapeHtml(p.name)} — Issue Map" onclick="return fpmOpenInShell(event,this)" title="${escapeHtml(p.issue_map_stale ? mapTitleStale : mapTitleOk)}">🗺️</a>`
      : `<span class="pl-map-ico none" title="${escapeHtml(mapTitleNone)}" aria-hidden="true">🗺️</span>`;
    return `<tr data-path="${escapeHtml(p.path)}" data-prj="${escapeHtml(p.id)}"${off ? ' class="htm-off"' : ''}${p.color ? ` style="--pl-color:${escapeHtml(p.color)}"` : ''} data-htm-reason="${escapeHtml(reason)}" title="${escapeHtml(t('projectList.rowTitle', {name: p.name}))}">
    <td class="pl-toggle"><button type="button" class="htm-tgl ${off ? 'off' : 'on'}" data-path="${escapeHtml(p.path)}" role="switch" aria-checked="${off ? 'false' : 'true'}" aria-label="${escapeHtml(t('projectList.toggleAria', {state: off ? 'off' : 'on', name: p.name}))}" title="${escapeHtml(t('projectList.toggleTitle', {reason: reason}))}"><span class="htm-tgl-knob"></span></button></td>
    <td class="pl-id">${escapeHtml(p.id)}</td>
    <td class="pl-name">${escapeHtml(p.emoji || '')} ${escapeHtml(p.name)}</td>
    <td class="pl-dom">${escapeHtml(p.domain)}</td>
    <td class="pl-path"><code>${escapeHtml(p.path)}</code></td>
    <td class="pl-desc">${escapeHtml(p.desc)}</td>
    <td class="pl-map"${p.color ? ` style="background:${escapeHtml(p.color)}"` : ''}>${mapCell}</td>
  </tr>`;
  }).join('');
  // 마스터 상태: 전부 on→on, 전부 off→off, 섞임→mixed
  const offCnt = list.filter(p => !!p.htm_off).length;
  const masterCls = offCnt === 0 ? 'on' : (offCnt === list.length ? 'off' : 'mixed');
  // mixed/off → 클릭 시 전체 on, on → 전체 off
  const masterTarget = masterCls === 'on' ? 'off' : 'on';
  const masterTitle = masterCls === 'mixed' ? t('projectList.masterMixed', {off: offCnt, total: list.length, target: masterTarget})
    : (masterCls === 'on' ? t('projectList.masterAllOn') : t('projectList.masterAllOff'));
  // Issue590: 열 폭은 colgroup 한 곳 — table-layout:fixed 라 설명 열이 남는 폭을 전부 받는다
  plBody.innerHTML = `<table class="pl-table"><colgroup><col class="c-tgl"><col class="c-id"><col class="c-name"><col class="c-dom"><col class="c-path"><col class="c-desc"><col class="c-map"></colgroup><thead><tr>
    <th data-sort="hub" class="pl-toggle pl-sortable${plSort && plSort.key === 'hub' ? ' pl-sort-' + plSort.dir : ''}" title="{T:projectList.toggleColTitle}"><button type="button" id="htm-tgl-all" class="htm-tgl ${masterCls}" data-target="${masterTarget}" role="switch" aria-checked="${masterCls === 'on' ? 'true' : 'false'}" aria-label="{T:projectList.masterAria}" title="${escapeHtml(masterTitle)}"><span class="htm-tgl-knob"></span></button><div class="pl-toggle-lbl">hub</div></th><th${sortAttr('id')}>{T:projectList.col.id}</th><th${sortAttr('name')}>{T:projectList.col.name}</th><th data-sort="domain" class="pl-dom pl-sortable${plSort && plSort.key === 'domain' ? ' pl-sort-' + plSort.dir : ''}" title="Domain">D</th><th${sortAttr('path')}>{T:projectList.col.path}</th><th${sortAttr('desc')}>{T:projectList.col.desc}</th><th data-sort="map" class="pl-map pl-sortable${plSort && plSort.key === 'map' ? ' pl-sort-' + plSort.dir : ''}">{T:projectList.col.map}</th>
  </tr></thead><tbody>${rows}</tbody></table>`;
}

async function openProjectList() {
  plModal.hidden = false;
  plBody.innerHTML = '<div class="empty">{T:common.loading}</div>';
  try {
    const r = await fetch('/projects-list?_=' + Date.now(), {cache: 'no-store'});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const data = await r.json();
    renderProjectList(data.projects || []);
  } catch (e) {
    plBody.innerHTML = '<div class="empty">❌ ' + escapeHtml(e.message) + '</div>';
  }
}
function closeProjectList() { plModal.hidden = true; }

document.getElementById('btn-project-list').addEventListener('click', openProjectList);
document.getElementById('pl-close').addEventListener('click', closeProjectList);
plModal.addEventListener('click', (e) => { if (e.target === plModal) closeProjectList(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !plModal.hidden) closeProjectList(); });

const plFootStatus = document.getElementById('pl-foot-status');
const plFootDefault = plFootStatus.textContent;
let plSelectedPath = null;  // 행 single-click 으로 선택된 프로젝트 경로

// 토글 버튼 → htm on/off 플립 (행 클릭=VSCode 열기와 분리)
plBody.addEventListener('click', async (e) => {
  const allTgl = e.target.closest('#htm-tgl-all');
  if (allTgl) {
    e.stopPropagation();
    allTgl.disabled = true;
    const target = allTgl.dataset.target || 'on';
    try {
      const r = await fetch('/htm-toggle-all', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({state: target})});
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
      // 응답으로 모든 행 토글 + 헤더 마스터 재계산. 가장 간단·정확: 재조회 후 재렌더
      const lr = await fetch('/projects-list?_=' + Date.now(), {cache: 'no-store'});
      renderProjectList((await lr.json()).projects || []);
      plFootStatus.textContent = t('projectList.masterResult', {icon: (target === 'off' ? '🚫' : '✅'), target: target, count: j.count});
    } catch (err) {
      plFootStatus.textContent = t('projectList.toggleAllFail', {err: err.message});
      allTgl.disabled = false;
    }
    return;
  }
  // Issue590: 헤더 클릭 → 정렬 순환 + 영속. 재조회 없이 마지막 목록으로 재렌더
  const sortTh = e.target.closest('th[data-sort]');
  if (sortTh) {
    plSort = plNextSort(plSort, sortTh.dataset.sort);
    plSaveSort(plSort);
    renderProjectList(plLastList);
    if (plSelectedPath) {
      const sel = [...plBody.querySelectorAll('tr[data-path]')].find(r => r.dataset.path === plSelectedPath);
      if (sel) sel.classList.add('pl-sel');
    }
    return;
  }
  const tgl = e.target.closest('.htm-tgl');
  if (tgl) {
    e.stopPropagation();
    tgl.disabled = true;
    try {
      const r = await fetch('/htm-toggle', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({path: tgl.dataset.path})});
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
      const off = !!j.htm_off, reason = off ? (j.htm_reason || 'hub off') : t('projectList.reasonOn');
      tgl.classList.toggle('on', !off); tgl.classList.toggle('off', off);
      tgl.setAttribute('aria-checked', off ? 'false' : 'true');
      tgl.title = t('projectList.toggleTitle', {reason: reason});
      const tr = tgl.closest('tr');
      tr.classList.toggle('htm-off', off);
      tr.dataset.htmReason = reason;
      plFootStatus.textContent = (off ? '🚫 ' : '✅ ') + reason + ' (state=' + j.state + ')';
    } catch (err) {
      plFootStatus.textContent = t('projectList.toggleFail', {err: err.message});
    } finally { tgl.disabled = false; }
    return;
  }
  // Issue368: `Map` 아이콘 링크 클릭은 행 선택으로 새지 않게 한다 — 맵을 여는 동작과
  //   행 선택은 별개이고, 선택 상태가 바뀌면 footer 안내가 엉뚱하게 갱신된다.
  if (e.target.closest('a')) return;
  // 행 single-click → 선택만 (하이라이트). VSCode 열기는 더블클릭/버튼.
  const tr = e.target.closest('tr[data-path]');
  if (tr) {
    plBody.querySelectorAll('tr.pl-sel').forEach(r => r.classList.remove('pl-sel'));
    tr.classList.add('pl-sel');
    plSelectedPath = tr.dataset.path;
    plFootStatus.textContent = t('projectList.selected', {path: plSelectedPath});
    plLoadLead(tr.dataset.prj);
  }
});

// Issue658 — 선택한 prj 의 팀장 인박스로 «요청 보내기». 팀장 판정은 서버(/fbot-prj-lead → prj3 lead_info),
//   전송은 봇 카드와 같은 /fbot-inbox-send. 화면은 응답의 sendable·reason 만 본다(판정 복제 금지).
const plSend = document.getElementById('pl-send');
const plSendHead = document.getElementById('pl-send-head');
const plSendMsg = document.getElementById('pl-send-msg');
const plSendBtn = document.getElementById('pl-send-btn');
const plSendR = document.getElementById('pl-send-r');
let plLead = null;      // 마지막 해소 결과 — 전송 대상
function plLeadView(j) {
  if (!j) return {enabled: false, label: t('projectList.sendNoLead', {prj: '', reason: '—'})};
  if (j.sendable && j.lead) return {enabled: true, label: t('projectList.sendTo', {prj: j.prj, title: j.title || j.lead, lead: j.lead})};
  if (j.vacant) return {enabled: false, label: t('projectList.sendVacant', {prj: j.prj == null ? '' : j.prj, fix: j.fix || j.reason || '—'})};   // Issue664 ③ — 불변식 위반 표시
  return {enabled: false, label: t('projectList.sendNoLead', {prj: j.prj == null ? '' : j.prj, reason: j.reason || '—'})};
}
function plApplyLead(j) {
  plLead = j && j.sendable ? j : null;
  const v = plLeadView(j);
  plSend.hidden = false;
  plSend.classList.toggle('off', !v.enabled);
  plSendHead.textContent = v.label;   // 봇 title 은 원장 값 — HTML 로 넣지 않는다
  plSendMsg.disabled = !v.enabled;
  plSendBtn.disabled = !v.enabled;
  plSendR.textContent = '';
}
async function plLoadLead(prj) {
  plLead = null;
  plSendHead.textContent = t('projectList.sendResolving');
  plSend.hidden = false; plSendBtn.disabled = true; plSendMsg.disabled = true;
  const want = prj;
  try {
    const r = await fetch('/fbot-prj-lead?prj=' + encodeURIComponent(prj || ''), {cache: 'no-store'});
    const j = await r.json();
    if (plSelectedPrj() !== want) return;      // 응답 전에 다른 행을 골랐다
    plApplyLead(j);
  } catch (err) {
    plApplyLead({prj: prj, sendable: false, reason: err.message});
  }
}
function plSelectedPrj() {
  const sel = plBody.querySelector('tr.pl-sel');
  return sel ? sel.dataset.prj : null;
}
async function plSendRequest() {
  const text = plSendMsg.value.trim();
  if (!plLead || !text) { plSendR.textContent = t('projectList.sendEmpty'); return; }
  plSendBtn.disabled = true;
  try {
    const r = await fetch('/fbot-inbox-send', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({to: plLead.lead, body: text, prj: plLead.prj})});
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error(j.error || j.reason || ('HTTP ' + r.status));
    plSendMsg.value = '';
    plSendR.textContent = t('projectList.sendDone', {title: plLead.title || plLead.lead});
  } catch (err) {
    plSendR.textContent = t('projectList.sendFail', {err: err.message});
  } finally { plSendBtn.disabled = !plLead; }
}
plSendBtn.addEventListener('click', plSendRequest);

// Issue101/Issue131: 활성 세션 카드 클릭 동작.
//   - 세션 행(.live-item[data-sid]) 클릭 → 해당 Claude Code 세션 탭 포커스 (우선)
//   - 그 외 카드 영역(헤드 등) 클릭 → 해당 프로젝트 VSCode 폴더 열기 (기존 cdfv 효과)
//   버튼/링크·"외 N개 더"(data-sid 없음)는 제외.
document.getElementById('live-grid').addEventListener('click', (e) => {
  if (e.target.closest('button, a')) return;
  // Issue104: "외 N개 더"(또는 "접기") 클릭 → 해당 카드 확장/축소 토글. session/openProject 분기보다 우선.
  const moreRow = e.target.closest('.live-item.live-more');
  if (moreRow) {
    const card = moreRow.closest('.card.live[data-cwd]');
    if (card && card.dataset.cwd) {
      const cwd = card.dataset.cwd;
      const expanded = card.classList.toggle('expanded');
      if (expanded) expandedCards.add(cwd); else expandedCards.delete(cwd);
      const topic = moreRow.querySelector('.live-topic');
      if (topic) topic.textContent = expanded ? t('liveSessions.collapse') : t('liveSessions.moreCount', {n: (moreRow.dataset.more || '')});
    }
    return;
  }
  const row = e.target.closest('.live-item[data-sid]');
  if (row && row.dataset.sid) {
    // Issue177: 터미널(CLI) 세션은 VSCode 로 포커스 불가 → openSession(vscode URI) 호출 안 함.
    //   기존엔 출처 무관하게 openSession 을 호출해 iTerm 세션도 VSCode 가 잘못 열렸음.
    // Issue219: 터미널 세션은 포커스 대신 JSONL transcript 뷰어(/s/{h}/{sid})로 대화 내용 표시.
    // Issue762_2: Orca 세션도 에디터 탭이 없다 — VSCode openSession 으로 보내지 않는다
    // Issue762_4: Orca 세션은 서버에 먼저 묻는다 — 그 Orca 터미널로 가면 끝, 못 가면(핸들 없음·실패·원격) 대화 기록 뷰어
    if (row.dataset.origin === 'orca') {
      const topicEl = row.querySelector('.live-topic');
      openSessionOnHost(row.dataset.cwd, row.dataset.sid, row.dataset.url, topicEl ? topicEl.textContent : '세션');
      return;
    }
    if (row.dataset.origin === 'terminal') {
      const topicEl = row.querySelector('.live-topic');
      openSessionViewer(row.dataset.url, topicEl ? topicEl.textContent : '세션');
      return;
    }
    openSession(row.dataset.cwd, row.dataset.sid);
    return;
  }
  const card = e.target.closest('.card.live[data-cwd]');
  if (card && card.dataset.cwd) openProject(card.dataset.cwd);
});

// 행 더블클릭 → cdfv 효과: 해당 프로젝트를 VSCode 로 열기
plBody.addEventListener('dblclick', (e) => {
  if (e.target.closest('.htm-tgl, #htm-tgl-all')) return;
  const tr = e.target.closest('tr[data-path]');
  if (tr) openProject(tr.dataset.path);
});

// 행/토글 hover·focus → 푸터 status bar 에 htm 상태 사유 표시
function plShowReason(el) {
  const tr = el.closest('tr[data-path]'); if (!tr) return;
  const off = tr.classList.contains('htm-off');
  plFootStatus.textContent = (off ? '🚫 ' : '✅ ') + (tr.dataset.htmReason || '');
}
plBody.addEventListener('mouseover', (e) => plShowReason(e.target));
plBody.addEventListener('mouseout', (e) => { if (e.target.closest('tr[data-path]')) plFootStatus.textContent = plFootDefault; });
plBody.addEventListener('focusin', (e) => plShowReason(e.target));
plBody.addEventListener('focusout', () => { plFootStatus.textContent = plFootDefault; });

// 'VSCode로 열기' — 선택된 프로젝트를 VSCode 로 열기 (더블클릭과 동일)
document.getElementById('pl-edit').addEventListener('click', () => {
  if (!plSelectedPath) { toast(t('projectList.selectFirst'), 'err'); return; }
  openProject(plSelectedPath);
});

// Issue168: 설정 모달 (3탭) — ⚙️ 클릭 시 GET /api/settings → 폼 렌더 → 변경 diff 저장
const setModal = document.getElementById('set-modal');
let setSchema = [], setInitial = {}, setValues = {}, setDefaults = {}, setMtime = 0;
// 모달 뷰 언어 (기본=서버 language). 저장값 미변경 — 다국어 "보기" 전용.
let setLang = (window.__lang === 'ko' || window.__lang === 'en') ? window.__lang : 'en';
// 모달 텍스트 번역: 주입된 양쪽 카탈로그(window.__i18n_all)에서 setLang 조회, fb 폴백.
function ttf(key, fb) {
  const c = (window.__i18n_all && window.__i18n_all[setLang]) || window.__i18n || {};
  return (c[key] != null) ? c[key] : (fb != null ? fb : key);
}

function setEsc(html) {
  return String(html).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function setBadge(apply) {
  const m = {auto: ['b-auto', ttf('settings.applyBadge.auto')], hook: ['b-hook', ttf('settings.applyBadge.hook')], restart: ['b-restart', ttf('settings.applyBadge.restart')]}[apply] || ['',''];
  const tipMap = {auto: 'settings.apply.auto', hook: 'settings.apply.hook', restart: 'settings.apply.restart'};
  const tip = (apply && tipMap[apply]) ? ttf(tipMap[apply]) : '';
  return `<span class="set-badge ${m[0]}" data-tip="${setEsc(tip)}">${m[1]}</span>`;
}
function setReadKey(key) {
  const s = setSchema.find(x => x.key === key); if (!s) return undefined;
  const el = document.getElementById('setf-' + key); if (!el) return undefined;
  if (s.widget === 'toggle') return el.classList.contains('on');
  if (s.widget === 'number') return parseInt(el.value, 10) || 0;
  if (s.widget === 'select') {
    if (el.value === '__custom__') { const c = document.getElementById('setf-' + key + '-c'); return c ? c.value.trim() : ''; }
    return el.value;
  }
  return el.value.trim();
}
// 연필(✏️ 기본값 대비 변경) 라이브 갱신
function setRefreshPencil(key) {
  const el = document.getElementById('setf-' + key); if (!el) return;
  const row = el.closest('.set-row'); if (!row) return;
  const lab = row.querySelector('.set-key'); if (!lab) return;
  const changed = JSON.stringify(setReadKey(key)) !== JSON.stringify(setDefaults[key]);
  const p = lab.querySelector('.set-pencil');
  if (changed && !p) lab.insertAdjacentHTML('beforeend', ` <span class="set-pencil" title="${setEsc(ttf('settings.changedFromDefault', setLang === 'ko' ? '기본값에서 변경됨' : 'Changed from default'))}">✏️</span>`);
  else if (!changed && p) p.remove();
}
function setRenderField(s, val) {
  const id = 'setf-' + s.key;
  if (s.widget === 'toggle') {
    const on = val === true;
    return `<button type="button" class="set-sw ${on?'on':''}" id="${id}" data-key="${s.key}" data-type="toggle" role="switch" aria-checked="${on}"><span class="set-sw-knob"></span></button>`;
  }
  if (s.widget === 'select') {
    const opts = s.options.slice();
    const isCustom = s.allow_custom && val && !opts.includes(val);
    let html = `<select id="${id}" data-key="${s.key}" data-type="select">`;
    for (const o of opts) html += `<option value="${setEsc(o)}" ${o===val?'selected':''}>${setEsc(o)}</option>`;
    if (s.allow_custom) html += `<option value="__custom__" ${isCustom?'selected':''}>${ttf('settings.customApp')}</option>`;
    html += '</select>';
    if (s.allow_custom) html += ` <input type="text" id="${id}-c" data-key="${s.key}" data-type="custom" value="${isCustom?setEsc(val):''}" placeholder="/Applications/X.app" style="${isCustom?'':'display:none'};width:13em">`;
    return html;
  }
  if (s.widget === 'number') {
    return `<input type="number" id="${id}" data-key="${s.key}" data-type="number" min="${s.min||0}" value="${setEsc(val)}">`;
  }
  return `<input type="text" id="${id}" data-key="${s.key}" data-type="text" value="${setEsc(val)}" placeholder="${s.optional?ttf('settings.optional'):''}">`;
}
function setRenderForm() {
  for (const tab of ['basic','session','advanced']) {
    const pane = document.getElementById('set-pane-' + tab);
    // advanced 탭은 경고 배너 보존 → 배너 이후만 재구성
    const warn = pane.querySelector('.set-warn');
    pane.innerHTML = '';
    if (warn) pane.appendChild(warn);
    for (const s of setSchema.filter(x => x.tab === tab)) {
      const row = document.createElement('div');
      row.className = 'set-row' + (s.deprecated ? ' set-deprecated' : '');
      if (s.deprecated) row.style.opacity = '0.55';
      const changed = JSON.stringify(setValues[s.key]) !== JSON.stringify(setDefaults[s.key]);
      const pencil = changed ? ` <span class="set-pencil" title="${setEsc(ttf('settings.changedFromDefault', setLang === 'ko' ? '기본값에서 변경됨' : 'Changed from default'))}">✏️</span>` : '';
      // 라벨: ko 카탈로그에 settings.label.<key> 있으면 한국어 표시, 없으면(=en 뷰·미번역) 원본 키
      //   (원본 키는 `_` 숨김 + 복붙 시 실제 키 보존 — Issue208)
      const koLbl = ttf('settings.label.' + s.key, '');
      const keyHtml = koLbl ? setEsc(koLbl) : setEsc(s.key).replaceAll('_','<span class="set-us">_</span>');
      row.innerHTML = `<label class="set-key" for="setf-${s.key}" title="${setEsc(s.key + ' — ' + (s.comment||''))}">${keyHtml}${pencil}${s.deprecated?' <span style="font-size:0.75em;color:#c60">(deprecated)</span>':''}</label>`
        + `<span class="set-input">${setRenderField(s, setValues[s.key])}</span>`
        + `<span class="set-desc" data-tip="${setEsc(s.comment||'')}">?</span>`
        + setBadge(s.apply);
      pane.appendChild(row);
    }
  }
  // 토글 스위치 클릭
  setModal.querySelectorAll('.set-sw').forEach(b => b.addEventListener('click', () => {
    // Issue272: browser_tab_reuse 는 Chrome/Edge/Safari 전용 — 미지원 브라우저면 토글 차단 + 팝업 안내
    if (b.dataset.key === 'browser_tab_reuse' && !setTabReuseSupported()) {
      toast(setTabReuseGateMsg(), 'err');
      return;
    }
    const on = !b.classList.contains('on');
    b.classList.toggle('on', on); b.setAttribute('aria-checked', on);
    setRefreshPencil(b.dataset.key);
  }));
  // 사용자 지정 select → 텍스트 토글
  setModal.querySelectorAll('select[data-type="select"]').forEach(sel => sel.addEventListener('change', () => {
    const c = document.getElementById('setf-' + sel.dataset.key + '-c');
    if (c) c.style.display = sel.value === '__custom__' ? '' : 'none';
  }));
  // 연필(기본값 대비) 라이브 갱신 — 토글 외 입력/선택/커스텀
  setModal.querySelectorAll('#set-modal [data-key]').forEach(el => {
    const k = el.dataset.key;
    el.addEventListener('input', () => setRefreshPencil(k));
    el.addEventListener('change', () => setRefreshPencil(k));
    // Issue272: default_browser 변경 시 browser_tab_reuse 게이트 라이브 재판정
    if (k === 'default_browser') {
      el.addEventListener('input', setGateTabReuse);
      el.addEventListener('change', setGateTabReuse);
    }
  });
  setGateTabReuse();
  // Issue153: advanced 경고 배너는 위험 조합일 때만 표시 (정적 상시노출 → 조건부)
  ['bind_host', 'advertise_host'].forEach(k => {
    const el = document.getElementById('setf-' + k);
    if (el) el.addEventListener('input', setUpdateWarn);
  });
  setUpdateWarn();
}
// Issue272: browser_tab_reuse 게이팅 — AppleScript 탭 제어는 Chrome/Edge/Safari 만 지원
//   (Firefox·커스텀 .app 은 탭 제어 사전 부재 → helper 가 open 폴백 = 재사용 무의미).
//   미지원 브라우저 선택 시 토글을 시각적 비활성(dim) + 클릭 시 toast 팝업 안내.
function setTabReuseSupported() {
  const v = String(setReadKey('default_browser') || '').toLowerCase();
  return v === 'chrome' || v === 'edge' || v === 'safari';
}
function setTabReuseGateMsg() {
  return ttf('settings.tabReuseGate', setLang === 'ko'
    ? 'browser_tab_reuse 는 Chrome/Edge/Safari 에서만 활성화됩니다 — 현재 브라우저는 탭 제어(AppleScript) 미지원'
    : 'browser_tab_reuse is only available for Chrome/Edge/Safari — current browser has no tab-control scripting');
}
function setGateTabReuse() {
  const sw = document.getElementById('setf-browser_tab_reuse');
  if (!sw) return;
  const ok = setTabReuseSupported();
  sw.style.opacity = ok ? '' : '0.35';
  sw.style.cursor = ok ? '' : 'not-allowed';
  sw.title = ok ? '' : setTabReuseGateMsg();
}
// Issue153: bind_host 에 0.0.0.0 포함 + advertise_host 빈값일 때만 경고 표시.
function setUpdateWarn() {
  const warn = document.querySelector('#set-pane-advanced .set-warn');
  if (!warn) return;
  const bh = (document.getElementById('setf-bind_host') || {}).value || '';
  const ah = ((document.getElementById('setf-advertise_host') || {}).value || '').trim();
  // bind_host 는 "0.0.0.0" 또는 "[127.0.0.1, 0.0.0.0]" 형태 — 구분자 정규화 후 토큰 일치
  const bhNorm = ' ' + bh.split('[').join(' ').split(']').join(' ').split(',').join(' ') + ' ';
  const hasAny = bhNorm.indexOf(' 0.0.0.0 ') >= 0;
  warn.style.display = (hasAny && !ah) ? '' : 'none';
}
function setReadForm() {
  // 현재 폼 값 수집 → {key: value}
  const cur = {};
  for (const s of setSchema) {
    const el = document.getElementById('setf-' + s.key);
    if (!el) continue;
    if (s.widget === 'toggle') cur[s.key] = el.classList.contains('on');
    else if (s.widget === 'number') cur[s.key] = parseInt(el.value, 10) || 0;
    else if (s.widget === 'select') {
      if (el.value === '__custom__') { const c = document.getElementById('setf-' + s.key + '-c'); cur[s.key] = c ? c.value.trim() : ''; }
      else cur[s.key] = el.value;
    } else cur[s.key] = el.value.trim();
  }
  return cur;
}
function setApplyLangButtons() {
  document.querySelectorAll('#set-lang button').forEach(b => b.classList.toggle('active', b.dataset.lang === setLang));
}
async function openSettings() {
  try {
    const r = await fetch('/api/settings?lang=' + encodeURIComponent(setLang));
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    setSchema = j.schema; setInitial = j.values; setValues = Object.assign({}, j.values);
    setDefaults = j.defaults || {}; setMtime = j.mtime;
    setApplyLangButtons();
    setRenderForm();
    setModal.hidden = false;
  } catch (e) { toast(t('settings.loadFail', {err: e.message}), 'err'); }
}
// KO/EN 뷰 토글 — 저장값 미변경. 현재 편집값 보존한 채 언어별 comment 재-fetch + 정적 chrome 재번역.
async function switchLang(l) {
  if (l === setLang || (l !== 'ko' && l !== 'en')) return;
  const cur = setModal.hidden ? {} : setReadForm();
  setLang = l; setApplyLangButtons();
  setModal.querySelectorAll('[data-i18n]').forEach(el => { const k = el.getAttribute('data-i18n'); const v = ttf(k); if (v != null) el.textContent = v; });
  try {
    const r = await fetch('/api/settings?lang=' + encodeURIComponent(l));
    const j = await r.json();
    if (r.ok) { setSchema = j.schema; setDefaults = j.defaults || setDefaults; setValues = Object.assign({}, j.values, cur); setRenderForm(); }
  } catch (e) { /* 폼 재-fetch 실패 시 정적 chrome 번역만 반영 */ }
}
function closeSettings() { setModal.hidden = true; }
async function saveSettings() {
  const cur = setReadForm();
  const diff = {};
  for (const k in cur) if (JSON.stringify(cur[k]) !== JSON.stringify(setInitial[k])) diff[k] = cur[k];
  if (Object.keys(diff).length === 0) { toast(t('settings.noChange'), 'ok'); closeSettings(); return; }
  try {
    const r = await fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({values: diff, mtime: setMtime})});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    toast(t('settings.saved'), 'ok');
    if (j.restart_required && j.restart_required.length)
      toast(t('settings.restartNeeded', {keys: j.restart_required.join(', ')}), 'err');
    closeSettings();
  } catch (e) { toast(t('settings.saveFail', {err: e.message}), 'err'); }
}
// Issue168: 배지 hover → 즉시 풍선 도움말 (배지 위쪽, modal-body overflow 비절단)
const setTip = document.getElementById('set-tip');
function setTipShow(badge) {
  const tip = badge.getAttribute('data-tip'); if (!tip) return;
  setTip.textContent = tip; setTip.hidden = false;
  const br = badge.getBoundingClientRect();
  const tw = setTip.offsetWidth, th = setTip.offsetHeight, gap = 9;
  let left = br.left + br.width/2 - tw/2;
  left = Math.max(8, Math.min(left, window.innerWidth - tw - 8));
  let top = br.top - th - gap;            // 기본: 배지 위쪽
  if (top < 8) top = br.bottom + gap;     // 위 공간 부족 시에만 아래로
  setTip.style.left = left + 'px';
  setTip.style.top = top + 'px';
  setTip.style.setProperty('--tip-arrow', (br.left + br.width/2 - left) + 'px');
}
function setTipHide() { setTip.hidden = true; }
setModal.addEventListener('mouseover', e => { const b = e.target.closest('.set-badge, .set-desc'); if (b) setTipShow(b); });
setModal.addEventListener('mouseout', e => { if (e.target.closest('.set-badge, .set-desc')) setTipHide(); });
// Issue281: 활성 세션 카드의 🆚/모델 배지 툴팁 — .card{overflow:hidden}에 안 잘리게 body 직속 #live-tip 사용
const liveTip = document.getElementById('live-tip');
function liveTipShow(badge) {
  // Issue384: 세션 작업 메뉴가 열려 있는 동안은 툴팁을 띄우지 않는다. 5초 reload 가 행을 다시 그리면
  //   커서 아래 요소가 교체돼 mouseover 가 재발화하고, sidMenuOpen 이 꺼 둔 툴팁이 메뉴 위로 되살아난다(실측).
  if (!sidMenu.hidden) return;
  const tip = badge.getAttribute('data-tip'); if (!tip) return;
  liveTip.textContent = tip;
  // Issue369: data-tip-sid 가 있으면 세션 ID 를 둘째 줄에 붙인다(모노스페이스·디밍).
  //   textContent + DOM 조립만 사용 — innerHTML 금지(topic 은 임의 문자열이다).
  const sid = badge.getAttribute('data-tip-sid');
  if (sid) { const el = document.createElement('span'); el.className = 'tip-sid'; el.textContent = sid; liveTip.appendChild(el); }
  liveTip.hidden = false;
  const br = badge.getBoundingClientRect();
  const tw = liveTip.offsetWidth, th = liveTip.offsetHeight, gap = 7;
  let left = br.left + br.width/2 - tw/2;
  left = Math.max(8, Math.min(left, window.innerWidth - tw - 8));
  let top = br.top - th - gap;            // 기본: 배지 위쪽
  if (top < 8) top = br.bottom + gap;     // 위 공간 부족 시에만 아래로
  liveTip.style.left = left + 'px';
  liveTip.style.top = top + 'px';
}
function liveTipHide() { liveTip.hidden = true; }
// Issue369: .live-item 편입 — 행 네이티브 title 이 남아 있으면 버튼 위에서도 커서 옆에 떠 가림이 재발한다
// Issue384: .copy-sid 는 목록에서 뺐다 — 그 버튼은 이제 툴팁이 아니라 hover 메뉴를 띄운다(둘은 같은 자리를 다툰다)
const LIVE_TIP_SEL = '.live-origin[data-tip], .live-launcher[data-tip], .live-model[data-tip], .live-badge[data-tip], '
  + '.card-close[data-tip], .approve-btn[data-tip], .live-item[data-tip]';
document.addEventListener('mouseover', e => { const b = e.target.closest(LIVE_TIP_SEL); if (b) liveTipShow(b); });
document.addEventListener('mouseout', e => { if (e.target.closest(LIVE_TIP_SEL)) liveTipHide(); });
document.getElementById('btn-settings').addEventListener('click', openSettings);
document.getElementById('set-lang').addEventListener('click', e => {
  const b = e.target.closest('button[data-lang]'); if (b) switchLang(b.dataset.lang);
});
document.getElementById('set-close').addEventListener('click', () => { setTipHide(); closeSettings(); });
document.getElementById('set-cancel').addEventListener('click', closeSettings);
document.getElementById('set-save').addEventListener('click', saveSettings);
setModal.addEventListener('click', e => { if (e.target === setModal) closeSettings(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !setModal.hidden) closeSettings(); });
document.getElementById('set-tabs').addEventListener('click', e => {
  const t = e.target.closest('.set-tab'); if (!t) return;
  setModal.querySelectorAll('.set-tab').forEach(x => x.classList.toggle('active', x === t));
  setModal.querySelectorAll('.set-pane').forEach(p => p.classList.toggle('active', p.dataset.pane === t.dataset.tab));
});
document.getElementById('set-open-file').addEventListener('click', async () => {
  try {
    const r = await fetch('/open-settings-yml', {method: 'POST'});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
    toast(t('settings.fileOpened'), 'ok');
    closeSettings();
  } catch (e) { toast('❌ ' + e.message, 'err'); }
});

// Issue115: dashboard 데이터 파일 자동 리프레쉬 폴링
(async () => {
  let lastMtimes = {};
  const params = new URLSearchParams(window.location.search);
  const cwd = params.get('cwd') || '';
  if (!cwd) return; // dashboard 진입 시 cwd가 필요함

  setInterval(async () => {
    try {
      const r = await fetch(`/api/file-stat?cwd=${encodeURIComponent(cwd)}`);
      if (!r.ok) return;
      const data = await r.json();
      let changed = false;

      for (const [fname, fstat] of Object.entries(data.files || {})) {
        if (lastMtimes[fname] !== undefined && lastMtimes[fname] !== fstat.mtime_ts) {
          changed = true;
          break;
        }
        lastMtimes[fname] = fstat.mtime_ts;
      }

      if (changed) {
        location.reload();
      }
    } catch (e) {
      // 폴링 실패 무시
    }
  }, 5000);
})();

// Issue160: 섹션 접기/펼치기 — 활성 세션/dashboard/hub 문서 3개 섹션을 헤더만 남기고 접음.
// 상태는 localStorage 영속. reload() 재렌더는 grid innerHTML 만 교체하므로
// <section> 의 sec-collapsed 클래스는 유지됨 (Issue104 expandedCards 와 동일 원리).
const SEC_COLLAPSE_KEY = 'hubSecCollapsed';
function secCollapseState() {
  try { return JSON.parse(localStorage.getItem(SEC_COLLAPSE_KEY) || '{}'); } catch (e) { return {}; }
}
function applySecCollapse() {
  const st = secCollapseState();
  document.querySelectorAll('.sec-toggle').forEach(btn => {
    const sec = document.getElementById(btn.dataset.sec);
    if (!sec) return;
    const on = !!st[btn.dataset.sec];
    sec.classList.toggle('sec-collapsed', on);
    btn.textContent = on ? '▸' : '▾';
    btn.title = on ? t('common.expandSection') : t('common.collapseSection');
  });
}
document.querySelectorAll('.sec-toggle').forEach(btn => {
  btn.addEventListener('click', e => {
    e.stopPropagation();
    const st = secCollapseState();
    st[btn.dataset.sec] = !st[btn.dataset.sec];
    try { localStorage.setItem(SEC_COLLAPSE_KEY, JSON.stringify(st)); } catch (e2) {}
    applySecCollapse();
  });
});
applySecCollapse();

reload();
setInterval(reload, 5000);{ASK_INPAGE}
</script>
</body>
</html>
"""


# Issue673: ask_inpage_modal=true 일 때만 HUB_HTML 의 {ASK_INPAGE} 자리에 주입되는 질문 모달 JS(off 면 빈 문자열 → 종전과 바이트 동일).
# raw 문자열 — JS 의 \u 이스케이프를 파이썬이 해석하지 않는다. `{T:`·`{I18N_` 패턴 금지(주입 뒤 i18n 치환이 건드린다).
ASK_INPAGE_JS = r"""
// ── Issue673: ..ask 질문 인페이지 모달 (설정 ask_inpage_modal=true 일 때만 주입) ──────────────
// 서버 /ask-dash-events SSE 로 ask-open/ask-closed 를 받아 대시보드 위 중앙 dim 모달(iframe=/ask-form)로 띄운다.
//  - 한 번에 하나(큐) · 응답 성공(iframe postMessage fpmAskAnswered) → 체크 애니메이션 → 닫고 다음 · ask-closed 로 타 창 동기 닫기
//  - 숨은 탭은 모달 대신 제목 깜빡임만(큐 보관) · 탭 가시성은 /ask-dash-visible 로 서버에 보고(서버가 delivered 판정)
(function(){
  if (window.__fpmAskInpage) return;
  var ID_RE = /^[0-9a-f]{16}$/;
  var SID_RE = /^[A-Za-z0-9_-]{1,128}$/;   // Issue782 — 세션 열기 인자(서버 /open-session 과 같은 형식)
  var cid = 'd' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
  var queue = [], cur = null, dismissed = false, checking = false, es = null, ui = null, frameIn = false;
  var blinkIv = null, blinkOn = false, baseTitle = window.__hubTitleLock || 'fPm Hub';
  function tt(k, fb) {
    try { if (typeof t === 'function') { var v = t(k); if (v && v !== k) return v; } } catch (e) {}
    return fb;
  }
  function prjLabel(q) { return q && q.project ? (q.emoji ? q.emoji + ' ' : '') + q.project : ''; }
  // Issue782: 질문한 세션 — 제목(카드와 같은 판정)이 없으면 세션 id 앞 8자. 프로젝트 칩만으로는 같은 프로젝트의 세션을 구별 못 한다
  function sesLabel(q) { return q && q.sid ? (q.session || q.sid.slice(0, 8)) : ''; }
  function vis() { return document.visibilityState !== 'hidden'; }
  function sendVis(forceHidden) {
    try {
      fetch('/ask-dash-visible', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({cid: cid, visible: forceHidden === true ? false : vis()}), keepalive: true}).catch(function(){});
    } catch (e) {}
  }
  function css() {
    var s = document.createElement('style');
    s.textContent =
      '.fpm-aq-ov{position:fixed;left:0;top:0;right:0;bottom:0;z-index:2147483000;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center}' +
      '.fpm-aq-box{position:relative;width:min(720px,92vw);height:min(80vh,760px);background:#fff;border-radius:12px;box-shadow:0 12px 48px rgba(0,0,0,.4);display:flex;flex-direction:column;overflow:hidden}' +
      '.fpm-aq-head{display:flex;align-items:center;gap:8px;padding:10px 14px;border-bottom:1px solid #ddd;background:#fafafa;font:600 14px system-ui,sans-serif;color:#111}' +
      '.fpm-aq-prj{flex:none;max-width:40%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:2px 9px;border-radius:999px;background:#ece4f7;color:#4a2d6b;font:600 12px system-ui,sans-serif}' +
      '.fpm-aq-ses{flex:none;max-width:32%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:2px 9px;border-radius:999px;background:#e3eefc;color:#1d4a85;font:600 12px system-ui,sans-serif}' +
      '.fpm-aq-title{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '.fpm-aq-go{flex:none;border:1px solid #c9d6ea;border-radius:6px;background:#fff;color:#1d4a85;font:600 12px system-ui,sans-serif;padding:3px 8px;cursor:pointer}' +
      '.fpm-aq-x{border:0;background:transparent;font-size:18px;line-height:1;cursor:pointer;color:#555;padding:2px 6px}' +
      '.fpm-aq-frame{flex:1;border:0;width:100%;background:#fff}' +
      '.fpm-aq-check{position:absolute;left:0;top:0;right:0;bottom:0;display:none;align-items:center;justify-content:center;flex-direction:column;gap:10px;background:rgba(255,255,255,.94);font:600 15px system-ui,sans-serif;color:#1a7f37}' +
      '.fpm-aq-check.on{display:flex}' +
      '.fpm-aq-check b{display:block;width:72px;height:72px;line-height:72px;text-align:center;border-radius:50%;background:#1a7f37;color:#fff;font-size:42px;animation:fpmAqPop .45s ease-out}' +
      '@keyframes fpmAqPop{0%{transform:scale(.2);opacity:0}70%{transform:scale(1.15);opacity:1}100%{transform:scale(1)}}' +
      '.fpm-aq-pill{position:fixed;right:18px;bottom:18px;z-index:2147483000;border:0;border-radius:999px;padding:10px 16px;background:#2563eb;color:#fff;font:600 14px system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.3);cursor:pointer}' +
      '@media (prefers-color-scheme:dark){.fpm-aq-prj{background:#33294a;color:#dcc9f5}.fpm-aq-ses{background:#1e3350;color:#b9d3f5}.fpm-aq-go{background:#242832;border-color:#3a4a63;color:#b9d3f5}.fpm-aq-box{background:#1c1f26}.fpm-aq-head{background:#242832;border-color:#333;color:#eee}.fpm-aq-x{color:#bbb}.fpm-aq-frame{background:#1c1f26}.fpm-aq-check{background:rgba(28,31,38,.94)}}';
    document.head.appendChild(s);
  }
  function build() {
    if (ui) return ui;
    css();
    var ov = document.createElement('div'); ov.className = 'fpm-aq-ov'; ov.hidden = true; ov.style.display = 'none';
    var box = document.createElement('div'); box.className = 'fpm-aq-box';
    box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true');
    var head = document.createElement('div'); head.className = 'fpm-aq-head';
    var prj = document.createElement('span'); prj.className = 'fpm-aq-prj'; prj.hidden = true;
    var ses = document.createElement('span'); ses.className = 'fpm-aq-ses'; ses.hidden = true;
    var title = document.createElement('span'); title.className = 'fpm-aq-title';
    var go = document.createElement('button'); go.className = 'fpm-aq-go'; go.hidden = true; go.style.display = 'none';
    go.setAttribute('type', 'button'); go.textContent = '↗ ' + tt('ask.inpage.goSession', 'Session');
    go.setAttribute('title', tt('ask.inpage.goSessionTip', 'Go to the session that asked'));
    var x = document.createElement('button'); x.className = 'fpm-aq-x'; x.textContent = '✕';
    x.setAttribute('type', 'button'); x.setAttribute('aria-label', tt('ask.inpage.close', 'Close (Esc)'));
    x.setAttribute('title', tt('ask.inpage.close', 'Close (Esc)'));
    head.appendChild(prj); head.appendChild(ses); head.appendChild(title); head.appendChild(go); head.appendChild(x);
    var frame = document.createElement('iframe'); frame.className = 'fpm-aq-frame';
    frame.setAttribute('title', tt('ask.inpage.title', 'Question from Claude'));
    var chk = document.createElement('div'); chk.className = 'fpm-aq-check';
    var mark = document.createElement('b'); mark.textContent = '✓';
    var msg = document.createElement('span'); msg.textContent = tt('ask.inpage.sent', 'Answer sent');
    chk.appendChild(mark); chk.appendChild(msg);
    box.appendChild(head); box.appendChild(chk);
    ov.appendChild(box);
    var pill = document.createElement('button'); pill.className = 'fpm-aq-pill'; pill.hidden = true; pill.style.display = 'none';
    pill.setAttribute('type', 'button');
    document.body.appendChild(ov); document.body.appendChild(pill);
    x.addEventListener('click', dismiss);
    go.addEventListener('click', goSession);
    pill.addEventListener('click', reopen);
    ui = {ov: ov, box: box, prj: prj, ses: ses, title: title, go: go, frame: frame, chk: chk, pill: pill};
    return ui;
  }
  function setOpen(on) { var u = build(); u.ov.hidden = !on; u.ov.style.display = on ? 'flex' : 'none'; }
  function setPill(on) {
    var u = build(); u.pill.hidden = !on; u.pill.style.display = on ? 'block' : 'none';
    if (on) u.pill.textContent = '❓ ' + tt('ask.inpage.reopen', 'Answer') + (cur && cur.project ? ' · ' + cur.project : '')
      + (cur && cur.sid ? ' · ' + sesLabel(cur) : '') + (cur && cur.title ? ' · ' + cur.title : '');
  }
  function show(item) {
    var u = build();
    cur = item; dismissed = false; checking = false;
    u.title.textContent = item.title || tt('ask.inpage.title', 'Question from Claude');
    u.prj.textContent = prjLabel(item); u.prj.hidden = !item.project;   // 어느 프로젝트의 질문인지 — 제목만으로는 알 수 없다
    u.ses.textContent = sesLabel(item); u.ses.hidden = !item.sid;       // Issue782: 어느 세션의 질문인지 — 프로젝트만으로는 알 수 없다
    u.ses.setAttribute('title', item.sid ? (item.session ? item.session + ' — ' : '') + item.sid : '');
    var canGo = !!(item.sid && item.cwd);
    u.go.hidden = !canGo; u.go.style.display = canGo ? '' : 'none';
    u.chk.classList.remove('on');
    if (!frameIn) { u.box.appendChild(u.frame); frameIn = true; }
    u.frame.setAttribute('src', item.url);
    setPill(false); setOpen(true);
  }
  function hideAll() {
    if (!ui) return;
    if (frameIn) { ui.frame.remove(); frameIn = false; }     // iframe 제거 = 폼 로딩·타이머 중지
    ui.chk.classList.remove('on');
    setOpen(false); setPill(false);
  }
  function next() {
    cur = null; dismissed = false; checking = false;
    if (!queue.length || !vis()) { hideAll(); syncBlink(); return; }
    show(queue.shift()); syncBlink();
  }
  function syncBlink() {
    var want = !vis() && (queue.length > 0 || cur !== null);
    if (want && !blinkIv) {
      blinkOn = false;
      blinkIv = setInterval(function(){
        blinkOn = !blinkOn;
        var q = cur || queue[0];
        window.__hubTitleLock = blinkOn ? ('❓ ' + (q && q.project ? q.project + ' · ' : '') + (q && q.sid ? sesLabel(q) + ' · ' : '') + ((q && q.title) || tt('ask.inpage.title', 'Question from Claude'))) : baseTitle;
        document.title = window.__hubTitleLock;
      }, 1000);
    } else if (!want && blinkIv) {
      clearInterval(blinkIv); blinkIv = null;
      window.__hubTitleLock = baseTitle; document.title = baseTitle;
    }
  }
  // Issue782: 질문한 세션으로 이동 — 대시보드 카드와 같은 /open-session(VSCode 탭·Orca 터미널·뷰어). 모달은 닫지 않는다(답은 여기서 한다).
  //   대시보드 본체의 openSessionRaw 가 있으면 그것을 쓴다(원격 uri·토스트 처리 공유). 실패하면 세션 id 를 보여 tmux·resume 으로 찾게 한다.
  function goSession() {
    if (!cur || !cur.sid || !cur.cwd) return;
    var sid = cur.sid, cwdv = cur.cwd;
    function fail() { try { if (typeof impCopySid === 'function') { impCopySid(sid); return; } } catch (e) {} try { window.prompt('session id', sid); } catch (e2) {} }
    try {
      if (typeof openSessionRaw === 'function') { openSessionRaw(cwdv, sid).catch(fail); return; }
    } catch (e) {}
    try {
      fetch('/open-session', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({cwd: cwdv, sid: sid})})
        .then(function(r){ return r.json().then(function(j){
          if (!r.ok) return fail();
          if (j && j.uri) { window.location.href = j.uri; return; }
          if (j && j.view_url && j.status !== 'opened-host') { try { window.open(j.view_url, '_blank'); } catch (e3) {} }
        }); }).catch(fail);
    } catch (e) { fail(); }
  }
  function dismiss() {
    if (!cur || checking) return;
    dismissed = true; setOpen(false); setPill(true);
  }
  function reopen() {
    if (!cur) return;
    dismissed = false; setPill(false); setOpen(true);
  }
  function answered(id) {
    if (!cur || cur.id !== id || checking) return;
    checking = true;
    build().chk.classList.add('on');
    setTimeout(function(){ if (cur && cur.id === id) next(); }, 900);
  }
  function onOpen(d) {
    if (!d || typeof d.id !== 'string' || !ID_RE.test(d.id)) return;
    if (d.url !== '/ask-form?id=' + d.id) return;
    if ((cur && cur.id === d.id) || queue.some(function(q){ return q.id === d.id; })) return;
    var sidOk = typeof d.sid === 'string' && SID_RE.test(d.sid);
    var item = {id: d.id, title: typeof d.title === 'string' ? d.title : '', project: typeof d.project === 'string' ? d.project : '',
                emoji: typeof d.emoji === 'string' ? d.emoji : '', url: d.url,
                sid: sidOk ? d.sid : '', cwd: sidOk && typeof d.cwd === 'string' ? d.cwd : '',
                session: sidOk && typeof d.session === 'string' ? d.session : ''};
    if (!cur && vis()) show(item); else queue.push(item);
    syncBlink();
  }
  function onClosed(d) {
    if (!d || typeof d.id !== 'string') return;
    queue = queue.filter(function(q){ return q.id !== d.id; });
    if (cur && cur.id === d.id) { if (!checking) next(); return; }   // 이 창에서 응답한 직후의 ask-closed 는 체크 애니메이션을 끊지 않는다
    syncBlink();
  }
  function parse(ev, fn) { var d; try { d = JSON.parse(ev.data); } catch (e) { return; } fn(d); }
  function connect() {
    try { es = new EventSource('/ask-dash-events?cid=' + cid + '&visible=' + (vis() ? 1 : 0)); } catch (e) { return; }
    es.addEventListener('ask-open', function(ev){ parse(ev, onOpen); });
    es.addEventListener('ask-closed', function(ev){ parse(ev, onClosed); });
    es.onopen = sendVis;
  }
  window.addEventListener('message', function(ev){
    if (ev.origin !== location.origin) return;
    var id = ev.data && ev.data.fpmAskAnswered;
    if (typeof id === 'string') answered(id);
  });
  document.addEventListener('keydown', function(ev){ if (ev.key === 'Escape' && cur && !dismissed) dismiss(); });
  document.addEventListener('visibilitychange', function(){
    sendVis();
    if (vis() && !cur && queue.length) next(); else syncBlink();
  });
  // 탭을 닫거나 떠날 때 «안 보임» 을 먼저 알린다 — SSE 끊김 감지(서버 keepalive 15초)보다 빨라 그 사이의 질문이 사라진 탭으로 가지 않는다
  window.addEventListener('pagehide', function(){ sendVis(true); });
  window.addEventListener('pageshow', function(ev){ if (ev && ev.persisted) sendVis(); });
  window.__fpmAskInpage = {
    cid: cid,
    reopen: reopen,
    state: function(){
      return {current: cur ? cur.id : null, queue: queue.map(function(q){ return q.id; }), dismissed: dismissed,
              checking: checking, open: !!(ui && !ui.ov.hidden), reopen: !!(ui && !ui.pill.hidden)};
    }
  };
  connect();
})();
"""
