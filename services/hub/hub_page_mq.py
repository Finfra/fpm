"""hub_page_mq.py — `/mq` 페이지 HTML 템플릿 + import 시점 내비 치환(Issue616_4)

Issue696 U0-a (설계 _doc_arch/hub-server-modules.md 2.2): server.py 에서 **줄 그대로** 옮긴 정적 상수 모듈.
로직 0. server.py 는 `from hub_page_mq import …` 로 같은 이름을 재노출한다 — 테스트·참조처는 `server.<이름>` 그대로.
"""
import md_shell


# Issue420: /mq 페이지 template. hub 와 같은 "서버 내장" 방식 — 별도 정적 파일을 두면
#   배포 경로가 하나 늘고 hub 셸의 CSS·다크모드와 갈린다.
_MQ_PAGE_HTML = r"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>aoa-mq — 예약 큐 관리</title>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--dim:#666;--line:#e3e3e3;--card:#fafafa;--accent:#3b6fd4}
@media(prefers-color-scheme:dark){:root{--bg:#1b1b1d;--fg:#e8e8e8;--dim:#9a9a9a;--line:#333;--card:#232326;--accent:#7aa2f7}}
*{box-sizing:border-box}
body{margin:0;padding:1rem 1.2rem;background:var(--bg);color:var(--fg);
 font:14px/1.55 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif}
h1{font-size:1.15rem;margin:0 0 .2rem}
/* Issue616_4: 공통 내비 — md 셸 헤더와 같은 마크업(md_shell.hub_nav) */
.hub-nav{display:flex;flex-wrap:wrap;gap:.35rem;margin:0 0 .6rem}
.hub-nav a{padding:.18rem .6rem;border:1px solid var(--line);border-radius:6px;font-size:.8rem;
 color:var(--fg);text-decoration:none;background:var(--card)}
.hub-nav a:hover{border-color:var(--accent);color:var(--accent)}
.hub-nav a[aria-current=page]{border-color:var(--accent);color:var(--accent);font-weight:600}
.sub{color:var(--dim);font-size:.82rem;margin-bottom:.9rem}
.bar{display:flex;flex-wrap:wrap;gap:.45rem;align-items:center;margin-bottom:.8rem;
 padding:.6rem;background:var(--card);border:1px solid var(--line);border-radius:8px}
.bar input,.bar select{padding:.32rem .5rem;border:1px solid var(--line);border-radius:5px;
 background:var(--bg);color:var(--fg);font-size:.85rem}
.bar input[type=search]{min-width:210px;flex:1}
.chip{padding:.2rem .5rem;border-radius:99px;font-size:.74rem;border:1px solid var(--line);color:var(--dim)}
table{width:100%;border-collapse:collapse;font-size:.85rem}
th,td{padding:.5rem .55rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:.76rem;color:var(--dim);cursor:pointer;user-select:none;white-space:nowrap}
th:hover{color:var(--accent)}
/* Issue501: 종전 `max-width:min(46vw,640px)` 은 **상한**이라 다른 열이 좁아져도 본문이
   넓어지지 않았다. auto table layout 에서 `width:100%` 를 준 셀이 잉여 폭을 가져간다 —
   나머지 열은 모두 nowrap 이라 각자의 최소 폭은 그대로 보장된다 */
td.msg{width:100%;min-width:24rem;overflow-wrap:anywhere}   /* Issue656: 최소 폭 확보 + 안쪽 줄바꿈 — 긴 id·경로·decide 줄이 min-content 를 키워 표가 넘치던 것을 막는다 */
td.msg ul.need li>span{min-width:0}
/* Issue656_2: 자동 레이아웃은 내용(nowrap 칩·긴 출처·승인 줄)의 최소 폭 합이 창보다 크면 표가 넘쳐 sticky 처리 열이 내용 열을 덮었다.
   고정 레이아웃 — 메타 열은 폭을 못 박고 내용 열이 나머지를 전부 먹는다. 열 안쪽은 줄바꿈으로 흡수하므로 표는 창 폭을 넘지 않는다 */
table.mqq{table-layout:fixed;min-width:60rem}   /* Issue657: 표 최소 폭 — 창이 더 좁으면 아래 래퍼가 가로 스크롤(내용 열을 행 아래로 내리지 않는다) */
.mqwrap{overflow-x:auto;max-width:100%}
table.mqq th{white-space:normal}
table.mqq th:nth-child(1){width:6.2rem}
table.mqq th:nth-child(2){width:9.5rem}
table.mqq th:nth-child(3){width:6.4rem}
table.mqq th:nth-child(4){width:11rem}
table.mqq th:nth-child(6){width:12.5rem}
table.mqq td{overflow-wrap:anywhere}
/* 처리 열은 창이 좁아도 화면 밖으로 밀리지 않게 붙여 둔다 — 밀리면 버튼을 아예 못 찾는다 */
th:last-child,td:last-child{position:sticky;right:0;background:var(--bg);white-space:nowrap;box-shadow:-6px 0 6px -6px rgba(0,0,0,.25)}
.id{font-family:ui-monospace,Menlo,monospace;font-size:.74rem;color:var(--dim);white-space:nowrap}
/* Issue498: ID 는 `YYYYMMDD-HHMMSS-SEQ` 라 한 줄이면 19자 폭을 고정으로 먹는다. 날짜에서
   끊어 2줄로 접으면 폭이 절반이고, 같은 날 항목끼리는 시각-순번만 보면 돼 오히려 읽기 쉽다 */
td.id2{font-family:ui-monospace,Menlo,monospace;font-size:.74rem;white-space:nowrap;line-height:1.35}
/* Issue500: 강조 반전 — 식별에 실제로 쓰는 것은 뒤의 시각-순번이고, 앞 8자리는 날짜다.
   위(i)=시각-순번 흐림 · 아래(b)=날짜 진함 */
td.id2 i{display:block;font-style:normal;font-size:.7rem;color:var(--dim);opacity:.75}
td.id2 b{display:block;font-weight:400;color:var(--fg)}
/* Issue500: 마감은 날짜·시각이 늘 함께 오는 한 값이라 접힌다 — 날짜 진함 위 · 시각 흐림 아래 */
td.due2{font-family:ui-monospace,Menlo,monospace;font-size:.74rem;white-space:nowrap;line-height:1.35}
td.due2 b{display:block;font-weight:400;color:var(--fg)}
td.due2 i{display:block;font-style:normal;font-size:.7rem;color:var(--dim);opacity:.75}
/* Issue500: 질의는 값이 거의 늘 0 이라 단독 열일 값어치가 없다 — 출처 아래로 내린다 */
/* Issue501: `nowrap` 은 유지한다 — 줄바꿈은 srcCell() 이 넣은 <br> 로만 일어나야 하고,
   조각 **안쪽**(`fbot-lead-sremsa`)이 임의 위치에서 깨지면 오히려 읽기 어렵다 */
/* Issue656: nowrap 을 풀어 폭이 모자랄 때 접히게 한다(공백·`@` 에서만 — overflow-wrap:normal).
   종전 nowrap 은 내용 열을 최소 폭으로 눌러 표가 가로로 넘치는 직접 원인이었다 */
td.srcq{max-width:13rem;overflow-wrap:normal}
td.srcq .from{font-size:.72rem;color:var(--dim)}
td.srcq .q{display:block;margin-top:.22rem;font-size:.72rem;color:var(--dim)}
/* Issue498: 상태·유형은 늘 같이 읽히고 값이 짧다 — 열을 합쳐 2줄로 쌓는다 */
td.stty{overflow-wrap:normal}   /* Issue656: 칩(.st·.ball·.wip)은 각자 nowrap — 칩 사이에서만 접힌다 */
td.stty .ty{display:block;margin-top:.22rem;font-size:.72rem;color:var(--dim)}
th .k2{color:var(--dim);font-weight:400}
th .k2:hover{color:var(--accent)}
/* 정렬 방향 표시 — 헤더 클릭 정렬은 전부터 있었으나 표시가 없어 기능이 안 보였다 */
th .si{font-style:normal;font-size:.68rem;margin-left:.15rem;color:var(--accent)}
th.nosort{cursor:default}
th.nosort:hover{color:var(--dim)}
th [data-k].on,th[data-k].on{color:var(--accent);font-weight:600}
.st{padding:.12rem .42rem;border-radius:4px;font-size:.72rem;white-space:nowrap}
.st-due{background:#c0392b22;color:#c0392b}
.st-pending{background:#8e44ad22;color:#8e44ad}
.st-done_unacked{background:#27ae6022;color:#27ae60}
.st-done,.st-confirmed,.st-dismissed{background:#7f8c8d22;color:#7f8c8d}
/* Issue501: 본문이 잉여 폭을 가져가면서 처리 열이 버튼 1개 폭으로 수렴해 버튼이 세로로
   쌓였다(4버튼 행이 4줄). 2열 그리드로 고정하면 폭은 버튼 2개분에 머물고 2개·3개·4개
   어느 경우든 최대 2줄이다 */
.acts{display:grid;grid-template-columns:repeat(2,auto);gap:.25rem;justify-content:end}
button.a.go{border-color:var(--accent);color:var(--accent);font-weight:600}
.st-in_progress{background:#e8912233;color:#b3701a}
/* Issue568 — «공은 누구에게 있나». 🔨 작업 중(주황) · 🙋 내 차례(빨강) · ⏳ 대기(회색) */
.ball{display:inline-block;padding:.05rem .45rem;border-radius:4px;font-size:.78rem;white-space:nowrap}
.ball-wip{background:#e8912233;color:#b3701a}
.ball-human{background:#c0392b22;color:#c0392b;font-weight:600}
.ball-wait{background:#8882;color:var(--dim)}
.wfor{font-size:.72rem;color:var(--dim);white-space:normal;margin-top:.15rem}
.anc{display:inline-block;margin-left:.3rem;padding:.02rem .35rem;border-radius:4px;font-size:.7rem;background:#8882;color:var(--dim);white-space:nowrap}   /* Issue738_1 — 수명 주인(anchor) */
.auto-cl{display:inline-block;padding:.05rem .45rem;border-radius:4px;font-size:.78rem;background:#2a8a5a22;color:#2a8a5a;white-space:nowrap}   /* Issue738_1 — 원천 소멸로 자동 정리됨 */
ul.need{list-style:none;margin:.3rem 0 0;padding:0}
ul.need li{display:flex;gap:.4rem;align-items:center;padding:.12rem 0}
/* Issue504: 경과 배지. 평시는 상태 배지를 덮지 않게 흐리게 두고, 임계(prj3 policy
   wip_stale_hours) 초과·미상만 경고색으로 튀어나오게 한다 — 모두가 빨가면 아무것도 안 보인다 */
.wip{margin-left:.28rem;padding:.1rem .34rem;border-radius:4px;font-size:.68rem;white-space:nowrap;
 background:var(--card);color:var(--dim);border:1px solid var(--line)}
/* Issue624: 병합 배지 — 본문 위 한 줄, 경과 배지처럼 흐리게 */
.mrg{display:inline-block;margin-bottom:.15rem;padding:.05rem .34rem;border-radius:4px;font-size:.68rem;
 background:var(--card);color:var(--dim);border:1px solid var(--line);cursor:help}
.wip.stale,.wip.warn{background:#c0392b22;color:#c0392b;border-color:transparent;font-weight:600}
/* Issue506: 진행 3종(claimed_by·progress·result — prj3#Issue643 스키마)은 **내용 열 아래로**
   쌓는다. 열을 새로 늘리지 않는 이유는 Issue501 에서 본문에 잉여 폭을 몰아준 결정이 그대로
   유효하기 때문이다 — 열이 늘면 모바일에서 다시 갈린다. 본문보다 한 단계 작고 흐리게 둬야
   «사용자가 요청한 것» 과 «그 뒤에 일어난 일» 이 한 덩어리로 읽히지 않는다 */
td.msg .prog{margin-top:.26rem;font-size:.76rem;color:var(--dim);line-height:1.45}
td.msg .prog .pl{display:inline-block;margin-right:.34rem;padding:.02rem .32rem;border-radius:3px;
 font-size:.68rem;background:var(--card);border:1px solid var(--line);white-space:nowrap}
td.msg .prog .pl.who{color:#8e44ad}
/* Issue526: 집은 주체(세션) → 세션 탭 이동 버튼. 글자처럼 보이되 눌린다는 것은 드러낸다 */
td.msg .prog .who-go{font:inherit;color:var(--accent,#3b6fd4);background:none;border:0;padding:0;
 cursor:pointer;text-decoration:underline dotted;text-underline-offset:2px}
td.msg .prog .who-go:hover{text-decoration-style:solid}
td.msg .prog .who-go.off{color:var(--dim)}
td.msg .prog .pl.now{color:#b3701a}
td.msg .prog .pl.res{color:#1e8449}
td.msg .prog code{font-family:ui-monospace,Menlo,monospace;font-size:.72rem;
 background:var(--card);padding:.02rem .26rem;border-radius:3px}
td.msg .prog a{color:var(--accent)}
/* Issue565: 내용 본문 = 문서 뷰(/mq-doc) 진입점. 누른다는 것이 보이되 표 전체가 링크처럼 번쩍이지 않게 hover 만 */
td.msg .mbody{cursor:pointer;border-radius:4px;margin:-.1rem -.25rem;padding:.1rem .25rem}
/* Issue616_7: 긴 본문은 3줄까지 — 전문은 클릭(문서 보기). Issue657: 제목(.mtitle)은 본문과 한 문단 — 굵게만 구분하고 줄은 나누지 않으며,
   클램프는 문단 전체(.mbody 단일 자식 .mtxt)에 건다 */
td.msg .mbody{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;line-clamp:3;overflow:hidden}
td.msg .mrest{white-space:pre-line}
td.msg .mtitle{font-weight:600}
td.msg .mbody:hover{background:var(--card);box-shadow:inset 0 0 0 1px var(--line)}
/* Issue565: 큐 행 📋 는 액션 묶음 왼쪽 — .acts 는 grid 블록이라 flex 로 한 줄에 세운다(Issue558 잡 행과 같은 자리) */
.qacts{display:flex;gap:.3rem;align-items:flex-start;justify-content:flex-end}
.qacts .mini.sid-copy{margin-left:0;padding:.22rem .45rem}
button.a{padding:.22rem .45rem;font-size:.74rem;border:1px solid var(--line);border-radius:5px;
 background:var(--bg);color:var(--fg);cursor:pointer;white-space:nowrap}
button.a:hover{border-color:var(--accent);color:var(--accent)}
button.a[disabled]{opacity:.45;cursor:default}
/* Issue565: 처리 버튼도 스케줄·잡 탭(.mini.danger)처럼 — 파괴적 액션(✕ 취소)만 붉은 hover */
button.a.danger:hover{border-color:#c0392b;color:#c0392b}
.note{margin:0 0 .8rem;padding:.6rem .7rem;background:var(--card);border-left:3px solid var(--accent);
 border-radius:0 6px 6px 0;font-size:.8rem;color:var(--dim)}
.err{background:#c0392b18;border-left-color:#c0392b;color:#c0392b}
tr.acked{opacity:.5}
.cnt{color:var(--dim);font-size:.8rem;margin-left:auto}
/* prj3#Issue570: 큐 ↔ 스케줄 탭. 액션 대상(큐)과 실행 이력(잡)은 성격이 달라 표를 섞지 않는다 */
.tabs{display:flex;gap:.3rem;margin:.1rem 0 .9rem;border-bottom:1px solid var(--line)}
.tab{padding:.4rem .8rem;font-size:.85rem;border:1px solid transparent;border-bottom:none;
 border-radius:6px 6px 0 0;background:none;color:var(--dim);cursor:pointer}
.tab:hover{color:var(--fg)}
.tab.on{background:var(--card);border-color:var(--line);color:var(--accent);font-weight:600;margin-bottom:-1px}
.sec{margin:0 0 1.1rem}
.sec h2{font-size:.9rem;margin:0 0 .35rem;color:var(--fg)}
.sec .hint{color:var(--dim);font-size:.76rem;margin:0 0 .4rem}
.badge{padding:.1rem .38rem;border-radius:4px;font-size:.7rem;white-space:nowrap;border:1px solid var(--line);color:var(--dim)}
.badge.q{background:#8e44ad22;color:#8e44ad;border-color:transparent}
/* prj3#Issue579 — 쓰기 UI. 시스템/사용자 구분과 폼·배너 */
.badge.u{background:#3b6fd422;color:var(--accent);border-color:transparent}
td.acts{white-space:nowrap;text-align:right}
.mini{font:inherit;font-size:.72rem;padding:.12rem .45rem;margin-left:.25rem;cursor:pointer;
 border:1px solid var(--line);border-radius:4px;background:var(--card);color:var(--fg)}
.mini:hover{border-color:var(--accent);color:var(--accent)}
.mini.add{border-color:var(--accent);color:var(--accent)}
.mini.danger:hover{border-color:#c0392b;color:#c0392b}
.banner{padding:.4rem .6rem;border-radius:5px;font-size:.8rem;margin:.4rem 0}
.banner.good{background:#27ae6022;color:#1e8449}
.banner.bad{background:#c0392b22;color:#c0392b;white-space:pre-wrap}
.banner.warn{background:#e8912233;color:#b3701a}
.form{border:1px solid var(--line);border-radius:6px;padding:.6rem .7rem;margin:.4rem 0;background:var(--card)}
.form .frow{display:flex;align-items:center;gap:.5rem;margin-bottom:.35rem}
.form label{width:5.2rem;flex:none;color:var(--dim);font-size:.78rem}
.form input[type=text],.form input:not([type]){flex:1}
.form input{font:inherit;font-size:.8rem;padding:.2rem .4rem;border:1px solid var(--line);
 border-radius:4px;background:var(--bg);color:var(--fg)}
.form .rd{color:var(--fg);width:auto;font-size:.78rem;margin-right:.5rem}
.form .rd input{margin-right:.15rem}
/* prj3#Issue587 디자인 — 잡 표는 큐 표의 sticky 처리 열·flex 액션을 물려받지 않는다 */
#pane-s th:last-child,#pane-s td:last-child{position:static;box-shadow:none;background:transparent}
#pane-t th:last-child,#pane-t td:last-child{position:static;box-shadow:none;background:transparent}
#pane-t table{width:100%;border-collapse:collapse;font-size:.8rem;margin:.3rem 0 .9rem}
#pane-t th,#pane-t td{text-align:left;padding:.3rem .45rem;border-bottom:1px solid var(--line);vertical-align:top}
#pane-t .mono{font-family:ui-monospace,Menlo,monospace;font-size:.76rem}
#pane-t ul.tf{margin:.2rem 0 .8rem;padding-left:1.2rem;font-size:.8rem}
#pane-t .form select,#pane-t .form input{font:inherit;font-size:.8rem}
#pane-s .sub{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap}
#pane-s .subr{margin-left:auto;font-family:ui-monospace,Menlo,monospace;font-size:.72rem;color:var(--dim);opacity:.8}
.sech{display:flex;align-items:center;gap:.6rem;margin-bottom:.4rem}
.sech h2{margin:0}
table.jobs td{vertical-align:middle;padding:.6rem .55rem}
table.jobs tr.jrow:hover td{background:var(--card)}
.jname{font-weight:600;font-size:.9rem;margin-bottom:.15rem}
/* 너비 맞춤 — 전 열 nowrap + 명령 고정 상한(38vw)이면 창이 좁을 때 표가 오른쪽으로 넘친다.
   잡 열이 **남는 폭만** 쓰게(width:100%+max-width:0 → 명령은 그 폭에서 말줄임) 하고,
   언제 칩은 칩 단위로 줄바꿈한다 */
table.jobs td:first-child{width:100%;max-width:0;min-width:11rem}
.jcmd{display:block;font-family:ui-monospace,Menlo,monospace;font-size:.74rem;color:var(--dim);
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;background:none;padding:0}
.jmeta{font-size:.7rem;color:var(--dim);opacity:.75;margin-top:.15rem;font-family:ui-monospace,Menlo,monospace;
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
td.jwhen{white-space:normal;min-width:9rem}
/* 스케줄 탭 — 첫 열이 «언제» 라 위 100% 규칙이 언제 열을 키우고 잡 이름을 한 글자씩 꺾었다.
   잡 이름은 줄바꿈 없이 제 폭을 갖고, 남는 폭은 언제 열(설명 자리)이 쓴다 */
table.jobs.sched td.jjob{white-space:nowrap;min-width:10rem}
table.jobs.sched td.jjob .jdesc{white-space:normal;max-width:22rem}
.bdesc{font-size:.8rem;color:var(--fg,inherit);margin:0 .4rem 0 .15rem;vertical-align:middle}
.mini.bnote{padding:.05rem .4rem;font-size:.7rem;opacity:.45;vertical-align:middle}
tr.jrow:hover .mini.bnote,.mini.bnote:focus{opacity:1}
/* Issue540: 스케줄 ID 메뉴 — hub #sid-menu 와 같은 꼴 */
td.sacts .mini.sid-copy{margin-left:0}
#sch-menu{position:fixed;z-index:60;min-width:13rem;padding:4px;border:1px solid var(--line);border-radius:8px;
 background:var(--bg,#fff);box-shadow:0 6px 20px #0002;font-size:.82rem}
#sch-menu[hidden]{display:none}
#sch-menu .sch-menu-head{padding:.2rem .5rem .3rem;margin-bottom:2px;border-bottom:1px solid var(--line);
 font-family:ui-monospace,Menlo,monospace;font-size:.74rem;color:var(--dim);user-select:all}
#sch-menu button{display:flex;gap:.45rem;align-items:center;width:100%;text-align:left;border:0;background:none;
 padding:.35rem .5rem;border-radius:5px;cursor:pointer;color:inherit;font:inherit}
#sch-menu button:hover:not([disabled]){background:var(--card)}
#sch-menu button[disabled]{opacity:.4;cursor:not-allowed}
td.jwhen .chip{white-space:nowrap}
td.jlast{white-space:nowrap}
td.jnext{white-space:nowrap}
td.sacts{white-space:nowrap;text-align:right;width:1%}
td.sacts .mini{margin-left:.3rem;padding:.2rem .5rem}
/* Issue554: 잡 탭 — 1열(잡 · 스텝)에 몰린 정보를 나눈다.
   액션 6버튼은 3열 grid 로 접어 2행(실행·수정·멈춤 / 예약·🗓＋·삭제) — 가로 폭을 1열에 돌려준다 */
td.sacts .agrid{display:inline-grid;grid-template-columns:repeat(3,auto);gap:.3rem}
td.sacts .agrid .mini{margin-left:0}
/* Issue558: 잡 행 📋 는 grid 왼쪽 — 첫 행(실행·수정·멈춤)과 같은 높이 */
td.sacts .sid-copy+.agrid{margin-left:.3rem}
/* 설명은 스케줄 탭(.bdesc + ✎)처럼 이름 옆 — 굵은 이름을 물려받지 않게 보통 굵기 */
.jname .bdesc{font-weight:400;margin:0 .15rem 0 .5rem}
.jname .mini.bnote{font-weight:400;margin-left:.35rem}
/* 최근 열 둘째 줄 = 상태 표시(🔒·⏸) + 걸린 곳(🗓·⏰) */
td.jlast .jref{margin-top:.25rem}
td.jlast .jref .pill,td.jlast .jref .badge{margin-right:.35rem}
/* Issue555: 스텝 열 — 내용 폭을 따르되 22rem 상한(칩은 .stp 15rem 상한 유지). 긴 cwd 메타는 그 폭에서 말줄임 */
td.jsteps .jsteps-in{width:max-content;max-width:22rem}
.chip{display:inline-flex;align-items:center;gap:.3rem;padding:.14rem .5rem;margin:.1rem .25rem .1rem 0;
 border-radius:99px;font-size:.74rem;background:#3b6fd414;color:var(--accent);border:1px solid #3b6fd433}
.chip i{font-style:normal;font-family:ui-monospace,Menlo,monospace;font-size:.68rem;opacity:.85;
 background:#3b6fd41f;padding:0 .3rem;border-radius:99px}
.chip u{text-decoration:none;font-size:.66rem;opacity:.8}
.chip.manual{background:#8e44ad14;color:#8e44ad;border-color:#8e44ad33}
.chip.sig{background:#e8912214;color:#b3701a;border-color:#e8912233}
.chip.off{background:#c0392b14;color:#c0392b;border-color:#c0392b33}
.pill{display:inline-block;padding:.1rem .45rem;border-radius:99px;font-size:.72rem;white-space:nowrap;font-weight:600}
a.loglk{text-decoration:none;font-size:.8rem;margin-left:.15rem;opacity:.75}a.loglk:hover{opacity:1}.reslk{font-size:.78rem}.reslk.none{opacity:.55}a.reslk{text-decoration:none}
.pill.ok{background:#27ae6022;color:#1e8449}
.pill.bad{background:#c0392b22;color:#c0392b}
.pill.warn{background:#e8912233;color:#b3701a}
.pill.dim{background:#7f8c8d22;color:#7f8c8d;font-weight:500}
/* Issue704 — 받는 곳(prj3 subscribe 선언) */
.pill.nosub{background:#e8912233;color:#b3701a}
td.jlast .jsub{margin-top:.2rem;font-size:.72rem;color:var(--dim)}
.subr{display:flex;gap:.4rem;align-items:center;margin-top:.25rem;flex-wrap:wrap}
.subr .subk{width:2.6rem;color:var(--dim);font-size:.8rem}
/* Issue578 — 스케줄 부제의 발화 누락 요약 */
.miss-sum{margin-left:.6rem;font-size:.8rem;color:var(--dim)}
.miss-sum b.bad{color:#c0392b}
details.detail{margin:0 0 1.1rem;border:1px solid var(--line);border-radius:6px;padding:.35rem .7rem;background:var(--card)}
details.detail summary{cursor:pointer;font-size:.84rem;font-weight:600;color:var(--fg);user-select:none}
details.detail summary .cnt{margin-left:.4rem}
details.detail summary .hint{font-weight:400}
details.detail[open] summary{margin-bottom:.2rem}
table.runs td{padding:.35rem .55rem}
.ftitle{font-size:.86rem;font-weight:600;margin:0 0 .5rem}
.form .frow.top{align-items:flex-start}
.form .frow.top label{padding-top:.3rem}
.form .fopts{display:flex;gap:.4rem;flex:1}
.form .fopts input:first-child{flex:1}
.form input.mono{font-family:ui-monospace,Menlo,monospace}
.form .fact{margin-top:.3rem;margin-bottom:0}
.srow{display:flex;gap:.3rem;align-items:center;margin-bottom:.25rem}
.srow{flex-wrap:wrap}
.wdset{display:inline-flex;gap:2px}
.mini.wd{min-width:1.9rem;padding:.15rem .3rem}
.mini.wd.on{background:#5b4fd6;color:#fff;border-color:#5b4fd6}
#s-newjob .form{margin:.3rem 0 .6rem;border-style:dashed}
/* 시각·인자 칸은 폼의 flex:1 을 물려받지 않는다 — `.form input:not([type])` 가 (0,2,1) 이라 같은 특이도로 뒤에서 이긴다 */
.form .srow input{flex:none}
.form .fact .mini.add{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:600;padding:.25rem .7rem}
.form .fact .mini.add:hover{opacity:.9}
.srow select{font:inherit;font-size:.78rem;padding:.15rem .3rem;border:1px solid var(--line);
 border-radius:4px;background:var(--bg);color:var(--fg)}
label.sys{cursor:pointer;user-select:none}
label.sys input{vertical-align:-1px;margin-right:.2rem}
.empty{border:1px dashed var(--line);border-radius:6px;padding:1rem 1.1rem;color:var(--dim)}
.empty p{margin:.2rem 0 .5rem}
.empty b{color:var(--fg)}
.badge.on{background:#27ae6022;color:#27ae60;border-color:transparent}
.badge.off{background:#c0392b22;color:#c0392b;border-color:transparent}
.rc0{color:#27ae60}.rcx{color:#c0392b;font-weight:600}
code.run{font-family:ui-monospace,Menlo,monospace;font-size:.73rem;color:var(--dim);
 word-break:break-all;display:inline-block;max-width:min(52vw,700px)}
/* prj3#Issue691 — 잡 탭(카탈로그). 스텝 요약·후보 카드·스텝 편집기 */
#pane-j th:last-child,#pane-j td:last-child{position:static;box-shadow:none;background:transparent}
#pane-j .sub{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap}
.stp{display:inline-block;margin:.08rem .2rem .08rem 0;padding:.08rem .4rem;border-radius:4px;font-size:.72rem;
 background:var(--card);border:1px solid var(--line);white-space:nowrap;max-width:15rem;overflow:hidden;text-overflow:ellipsis;vertical-align:middle}
.stp.k-job{color:#8e44ad}.stp.k-scar{color:var(--accent)}.stp.k-script{color:#1e8449}.stp.k-sh{color:var(--dim)}.stp.k-prompt{color:#b9770e}
.jdesc{font-size:.76rem;color:var(--dim);margin-top:.1rem}
a.jl{color:var(--accent);text-decoration:none}a.jl:hover{text-decoration:underline}
tr.paused td{opacity:.62}
.pill.pz{background:#e8912233;color:#b3701a}
.form textarea{flex:1;font:inherit;font-size:.82rem;min-height:3.2rem;padding:.3rem .45rem;border:1px solid var(--line);
 border-radius:4px;background:var(--bg);color:var(--fg);resize:vertical}
.cands{display:grid;gap:.4rem;margin:.3rem 0 .5rem}
.cand{border:1px solid var(--line);border-radius:6px;padding:.4rem .55rem;background:var(--bg);cursor:pointer}
.cand.sel{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.cand.inv{border-color:#c0392b66}
.cand .cn{font-weight:600;font-size:.84rem}.cand .cd{font-size:.76rem;color:var(--dim)}
.cand .ci{font-size:.74rem;color:#c0392b;margin-top:.2rem}
.hintchip{display:inline-block;margin:.1rem .25rem .1rem 0}
.stepr{display:flex;gap:.3rem;align-items:center;margin-bottom:.25rem;flex-wrap:wrap}
.stepr select,.stepr input{font:inherit;font-size:.78rem;padding:.15rem .3rem;border:1px solid var(--line);
 border-radius:4px;background:var(--bg);color:var(--fg)}
.form .stepr input{flex:none}
.stepr .sn{width:1.4rem;color:var(--dim);font-size:.72rem;text-align:right}
/* Issue616_3: 375px 가로 넘침 — 표는 자체 가로 스크롤, 검색창 최소 폭 해제 */
/* Issue657: 좁은 창은 카드가 아니라 메타 열을 줄인다 — 내용 열이 남는 폭을 받고 표 형태·열 순서는 그대로.
   표가 래퍼 안에서 가로 스크롤되는 구간(≈1000px 이하)에서는 처리 열 sticky 를 푼다 — 붙여 두면 내용 열 끝을 덮는다 */
@media(max-width:1200px){
table.mqq th:nth-child(2){width:8.2rem}
table.mqq th:nth-child(3){width:5.8rem}
table.mqq th:nth-child(4){width:8.5rem}
table.mqq th:nth-child(6){width:11rem}
}
@media(max-width:1010px){
table.mqq th:last-child,table.mqq td:last-child{position:static;box-shadow:none;background:none}
}
@media(max-width:600px){
body{padding:.6rem .7rem}
.bar input[type=search]{min-width:0;width:100%}
table{display:block;max-width:100%;overflow-x:auto}
table.mqq{display:table}   /* Issue657: 큐 표는 래퍼(.mqwrap)가 스크롤 — 표 자체는 표 형태 유지 */
table.mqq .acts{grid-template-columns:repeat(2,auto)}
}
/* Issue702: 묶음 보기 — 사람의 행동별(결정·알림·리마인드·진행 중·예약/대기·오래됨). 행 1줄 · 주 버튼 1 + ⋯ */
.vsw{display:inline-flex;border:1px solid var(--line);border-radius:6px;overflow:hidden}
.vsw button{font:inherit;font-size:.8rem;padding:.28rem .7rem;border:0;background:var(--bg);color:var(--dim);cursor:pointer}
.vsw button.on{background:var(--accent);color:#fff}
.grp{margin:0 0 .7rem;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.grp>h3{margin:0;padding:.45rem .7rem;font-size:.9rem;background:var(--card);cursor:pointer;user-select:none;display:flex;gap:.5rem;align-items:baseline}
.grp>h3 .gn{font-weight:700;color:var(--accent)}
.grp>h3 small{font-weight:400;color:var(--dim);font-size:.74rem}
.grp>h3 .tw{display:inline-block;width:.9rem;color:var(--dim)}
.grow{border-top:1px solid var(--line);margin-left:2.7rem}   /* Issue754: 항목 행은 머리보다 한 단계 안 — 행 체크박스가 머리 아이콘 열(≈3.4rem)에 선다 */
.grow .gline{display:flex;gap:.5rem;align-items:center;padding:.38rem .7rem;min-width:0}
.grow .gline .gtw{cursor:pointer;color:var(--dim);width:.9rem;flex:none}
.grow .gtitle{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;cursor:pointer}
.grow .gtitle.notitle{color:#c0392b}
.gst{flex:none;font-size:.72rem;padding:.08rem .45rem;border-radius:99px;border:1px solid var(--line);color:var(--dim);white-space:nowrap}
.gst.late{border-color:#e0a050;color:#b0701a}
.gst.old{border-color:#c0392b;color:#c0392b}
.gprj{flex:none;font-size:.72rem;padding:.08rem .45rem;border-radius:4px;background:var(--card);border:1px solid var(--line);white-space:nowrap}
.gx{flex:none;font-size:.72rem;font-weight:700;color:var(--accent)}
.grow .gbtn{flex:none;display:flex;gap:.25rem}
.grow .gdet{padding:.2rem .7rem .6rem 2.1rem;font-size:.82rem;overflow-wrap:anywhere}
.grow .gmeta{color:var(--dim);font-size:.74rem;margin-top:.3rem}
.grow .gmeta code{font-size:.72rem}
.grow ul.fold{margin:.3rem 0 0;padding-left:1.1rem}
.grow.acked{opacity:.55}
@media(max-width:600px){
.grow{margin-left:1.4rem}   /* Issue754: 좁은 창은 들여쓰기를 줄여 제목 폭을 지킨다 */
}
.gempty{color:var(--dim);padding:1rem}
/* Issue703 — 일괄 처리(체크박스·묶음 전체 선택·일괄 바)·«오래됨» 필터 칩 */
.gtool{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap;margin:0 0 .5rem;position:sticky;top:0;z-index:5}
.gtool:empty{display:none}
.gtool .fchip.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.gbatch{display:flex;gap:.4rem;align-items:center;padding:.3rem .6rem;border:1px solid var(--accent);border-radius:8px;background:var(--card)}
.grp>h3 .gall,.grow .gsel{margin:0;cursor:pointer;flex:none}
details.note>summary{cursor:pointer;color:var(--dim)}
#sch-menu button.danger:hover{color:#c0392b}
</style></head><body>
<!--HUB_NAV-->
<h1>📮 aoa-mq — 예약 큐</h1>
<div class="sub" id="sub">불러오는 중…</div>

<div class="tabs">
  <button class="tab on" id="tab-q" onclick="showTab('q')">📮 큐</button>
  <button class="tab"    id="tab-s" onclick="showTab('s')">🗓 스케줄</button>
  <button class="tab"    id="tab-j" onclick="showTab('j')">🧰 잡</button>
  <button class="tab"    id="tab-t" onclick="showTab('t')" title="aoa-mq 토픽 발행·구독 등록부 (prj3#Issue1287)">📡 구독</button>
  <!-- prj3#Issue584: 초기 활성 탭은 JS 가 주소(?tab=)를 보고 정한다 — 여기 `on` 은 기본값일 뿐 -->
</div>

<div id="pane-q">
<div class="bar">
  <input type="search" id="kw" placeholder="키워드 (본문·id·출처 전문 검색)">
  <select id="f-status"><option value="">상태 전체</option></select>
  <select id="f-type"><option value="">유형 전체</option></select>
  <select id="f-source"><option value="">출처 전체</option></select>
  <span class="vsw" title="묶음 = 사람이 할 일별 · 표 = 전 필드 표(종전 화면)"><button type="button" id="v-g" class="on" onclick="setView('g')">묶음</button><button type="button" id="v-t" onclick="setView('t')">표</button></span>
  <select id="f-bucket">
    <option value="queue">미종결만</option>
    <option value="">전체(종결 포함)</option>
    <option value="done">종결만</option>
  </select>
  <span class="cnt" id="cnt"></span>
</div>

<details class="note" id="note"><summary>버튼 설명</summary>
  <b>진행</b>=지금 착수(in_progress) — <b>종결이 아니다.</b> 세션 넛지에 작업 지시로 올라가고 큐에 남는다 ·
  <b>완료</b>=다 했음(confirmed) · <b>확인</b>=통지를 봤음 — 후속 없이 닫음(acked_done) · <b>연기</b>=마감만 미룸(큐 유지) ·
  <b>취소</b>=하지 않음(dismissed). 진행 외에는 누르면 목록에서 빠진다. ⋯ 메뉴에 나머지 처리(연기·취소·대기로)와 ID·문서 보기가 있다.
</details>

<div id="groups"></div>
<div id="tview" hidden>

<div class="mqwrap"><table class="mqq"><thead><tr>
  <th data-k="id" title="클릭 → 정렬 (다시 누르면 방향 반전)">ID<i class="si"></i></th>
  <th data-k="status" title="클릭 → 정렬 (다시 누르면 방향 반전)">상태<i class="si"></i> <span class="k2" data-k="type">/ 유형<i class="si"></i></span></th>
  <th data-k="due_ts" title="클릭 → 정렬 (다시 누르면 방향 반전)">마감<i class="si"></i></th>
  <th data-k="source" title="클릭 → 정렬 (다시 누르면 방향 반전)">프로젝트 / 보낸 곳<i class="si"></i></th>
  <th data-k="message" title="클릭 → 정렬 (다시 누르면 방향 반전)">내용<i class="si"></i></th>
  <th class="nosort">처리</th>
</tr></thead><tbody id="rows"></tbody></table></div>
</div><!-- /tview -->


</div><!-- /pane-q -->

<div id="pane-s" hidden>
  <div class="sub" id="s-sub">불러오는 중…</div>
  <div id="s-body"></div>
</div>

<!-- prj3#Issue691: 잡 탭 = `jobs:` 카탈로그. 큐·스케줄은 여기 있는 잡을 이름으로 지목한다 -->
<div id="pane-j" hidden>
  <div class="sub" id="j-sub">불러오는 중…</div>
  <div id="j-body"></div>
</div>

<!-- Issue726: 구독 탭 = aoa-mq 토픽 등록부(topics.yml). 판정은 엔진(aoa-topic.py) 소관 — 여기는 보이고 엔진에 넘긴다 -->
<div id="pane-t" hidden>
  <div class="sub" id="t-sub">불러오는 중…</div>
  <div id="t-msg"></div>
  <div id="t-body"></div>
</div>

<script>
let DATA=[], SORT={k:"id",asc:false}, ACKED={};   // prj3#Issue553: id=등록시각이라 최신순이 기본. 종전 due_ts asc 는 마감 없는
//   alert 를 맨 앞에 몰아 최근 항목을 화면 밖으로 밀어냈다(2026.09.06 실측)
// Issue509: ACKED 는 **낙관적 표시**다 — 접수는 끝났지만 tick 이 아직 소비하지 않은
//   항목을 「처리 중…」으로 그린다. 값은 액션 이름이 아니라 레코드다:
//     {a:액션, at:누른 시각, st:누를 때 status, due:누를 때 due_ts, bk:누를 때 버킷}
//   누를 때의 상태를 함께 적어 두지 않으면 «반영됐는가» 를 판정할 근거가 없다.
//   종전엔 값이 액션 문자열뿐이었고 지우는 곳도 `j.consumed===true` 한 곳뿐이라,
//   tick 이 락에 걸려 consumed:false 로 돌아오면 이 표시가 **영원히** 남았다. 60초 주기
//   재조회가 돌아도 render() 가 ACKED 를 보고 계속 칩을 그려 액션 버튼이 복구되지
//   않았고, F5 로 ACKED 가 초기화될 때만 정상으로 보였다 — 사용자 증언 "새로고침하면
//   반영돼 있다" 가 이것이다(2026-09-20 실측).
const ACK_TTL_MS=25000;                       // 이만큼 지나도 반영이 안 보이면 버튼을 되살린다
// 접수 직후 후속 재조회 — tick 소비를 곧바로 따라간다. 마지막 한 번이 TTL 을 **넘겨야**
//   만료 판정도 여기서 난다. 20초에서 끊으면 TTL(25초) 만료를 집을 수 있는 다음 기회가
//   60초 주기 재조회뿐이라, 버튼 복구가 최대 40초 더 늦어진다(2026-09-20 브라우저 실측).
const ACK_FOLLOW_MS=[2000,5000,10000,20000,ACK_TTL_MS+1500];
let ACK_FOLLOW_T=[];
// Issue504: 적체 임계(시간). **서버가 prj3 policy 에서 읽어 준 값**이고 여기서 정하지 않는다.
//   못 받았으면 null 로 두고 강조를 끈다 — 임의의 기본값을 세우면 화면만 tick 과 갈린다.
let STALE_H=null;
const $=id=>document.getElementById(id);
const esc=t=>String(t==null?"":t).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
// Issue498: `20260919-112251-001` → 2줄. **첫 하이픈에서만** 끊는다 — 뒤 하이픈까지
//   끊으면 순번 `001` 이 홀로 떨어져 3줄이 되고 행 높이만 늘어난다.
// Issue500: 위아래·강조를 뒤집었다. 사람이 항목을 짚을 때 쓰는 것은 **시각-순번**이고
//   날짜는 같은 날 안에서 아무것도 구분하지 못한다 — 그래서 날짜를 아래로 내렸다.
function idCell(id){
  const t=String(id==null?"-":id), i=t.indexOf("-");
  if(i<0) return `<b>${esc(t)}</b>`;
  return `<i>${esc(t.slice(i+1))}</i><b>${esc(t.slice(0,i))}</b>`;
}
// Issue501: 출처는 `claude@sreMsa (fbot-lead-sremsa)` 꼴 — `계정@프로젝트 (역할)` 3조각이다.
//   분절점이 이미 `@` 뒤와 ` (` 앞에 있으므로 거기서만 접는다. 그러면 열 폭이 30자에서
//   최장 조각 하나로 수렴하고, 남은 폭은 auto layout 이 본문 열로 넘긴다.
//   ⚠️ 표시 계층에서만 끊는다 — 필터·검색은 원본 `x.source` 를 그대로 쓴다.
function srcCell(v,subj){
  const t=String(v==null||v===""?"-":v);
  if(t==="-") return "-";
  // Issue616_7: `계정@프로젝트 (역할)` 을 «프로젝트 / 보낸 곳» 두 줄로 — 계정·역할은 둘 다 «누가 보냈나» 이다.
  //   프로젝트가 비면(봇이 홈에서 보낸 것) 대시. 원문은 title 로 남긴다.
  const m=t.match(/^([^@]*)@([^ (]*)(?:\s*\(([^)]*)\))?\s*$/);
  if(!m) return `<span title="${esc(t)}">${esc(t)}</span>`;
  const acct=m[1].trim(), proj=m[2].trim(), role=(m[3]||"").trim();
  const from=[acct,role].filter(Boolean).join(" · ")||"-";
  // prj3#Issue1060_1: 주제 prj 가 있으면 그것이 «프로젝트» 다 — source 의 프로젝트는 «보낸 곳» 쪽 정보로 내린다.
  if(subj) return `<span title="${esc(t)}"><b>${esc(subj)}</b><br><span class="from">보낸 곳 ${esc(from)}${proj?" @"+esc(proj):""}</span></span>`;
  return `<span title="${esc(t)}"><b>${esc(proj||"–")}</b><br><span class="from">보낸 곳 ${esc(from)}</span></span>`;
}
// Issue500: `2026-09-19 09:00:00` → 날짜(진함) / 시각(흐림) 2줄. 마감 없는 alert 는
//   빈 문자열이 아니라 `–` 한 줄로 — 빈 칸은 "값이 안 실렸다" 로도 읽힌다.
function dueCell(v){
  const t=String(v==null?"":v).replace("T"," ").trim();
  if(!t||t==="-") return `<b>–</b>`;
  const i=t.indexOf(" ");
  if(i<0) return `<b>${esc(t)}</b>`;
  return `<b>${esc(t.slice(0,i))}</b><i>${esc(t.slice(i+1))}</i>`;
}

// Issue504: 경과는 **읽는 단위**로 자른다 — `19800초` 는 사람이 임계와 비교하지 못한다.
function fmtAge(s){
  if(s<60) return "방금";
  if(s<3600) return Math.floor(s/60)+"분";
  if(s<86400) return Math.floor(s/3600)+"시간";
  const d=Math.floor(s/86400), h=Math.floor((s%86400)/3600);
  return h?`${d}일 ${h}시간`:`${d}일`;
}
// Issue504: in_progress 는 질의 선별(due·done_unacked)에도 stale 정리(handoff)에도 안 잡힌다
//   — 이 표가 **유일한 재발견 경로**다(prj3#Issue638_1 진단). 상태 배지 옆에 경과를 세우고
//   임계 초과분만 색·아이콘으로 가른다. 임계 비교는 tick 과 같은 규칙(시간 단위 내림 후 >=).
//   ⚠️ 경과 미상을 **숨기지 않는다** — 숨기면 기준 시각 없는 항목이 화면에서만 면제된다.
function wipCell(x){
  if((x.status||"")!=="in_progress") return "";
  const s=x._wip_age_sec;
  if(s==null) return `<span class="wip warn" title="경과 판정 불가 — started_at 도 큐 파일 mtime 도 못 읽었다(면제가 아니라 미상)">경과 ?</span>`;
  const stale=(STALE_H!=null && Math.floor(s/3600)>=STALE_H);
  const basis=x._wip_basis==="mtime"?" · 기준: 큐 파일 mtime(started_at 없음)":"";
  const thr=(STALE_H!=null)?` · 적체 임계 ${STALE_H}시간(prj3 policy wip_stale_hours)`:"";
  return `<span class="wip${stale?" stale":""}" title="착수 후 ${fmtAge(s)} 경과${basis}${thr}">${stale?"⚠ ":""}${fmtAge(s)}</span>`;
}

// ── Issue568: «공은 누구에게 있나» (prj3#Issue770 aoa-mq.md) ──────────────────
//   🙋 내 차례 = in_progress + 남은 needs_human · ⏳ 대기 = waiting · 🔨 작업 중 = 그 밖의 in_progress.
//   서버 `_mq_ball()`(/mq-doc)과 같은 규칙이다 — 둘을 함께 고친다.
function ballOf(x){
  const st=x.status||"";
  if(st==="waiting") return "wait";
  if(st==="in_progress") return (x.needs_human||[]).length?"human":"wip";
  return "";
}
// Issue738_1 — 무엇을 기다리나. 값은 prj3 판정 함수(`_judge`)가 준 것 그대로 — wait_kind(event·time)·wait_on([{topic,key}]).
//   판정을 못 읽었으면 `_judge` 가 없다 → 종전 표시(wait_for 문구)만. 여기서 상태를 다시 가르지 않는다.
function waitOnText(x){
  const w=(x._judge&&x._judge.wait_on)||x.wait_on||[];
  return w.map(o=>o&&o.topic?(o.topic+(o.key?":"+o.key:"")):"").filter(Boolean).join(", ");
}
function ancChip(x){
  return x.anchor?`<span class="anc" title="수명 주인(anchor) — 원천이 끝나면 이 항목도 자동으로 닫힌다">⚓ ${esc(x.anchor)}</span>`:"";
}
function ballCell(x){
  const b=ballOf(x);
  if(b==="wait"){
    const rc=String(x.recheck_ts||"").replace("T"," ").slice(5,16);
    const wk=x._judge&&x._judge.wait_kind, on=waitOnText(x);
    const lbl=wk==="event"?"⏳ 이벤트 대기":wk==="time"?"⏳ 시간 대기":"⏳ 대기";
    return `<span class="ball ball-wait" title="status=waiting — 기다리는 조건이 풀리면 [▶ 재개]${wk?" · 판정(prj3 aoa-mq-judge): "+wk:""}">${lbl}</span>${ancChip(x)}`
      +(on?`<div class="wfor">기다리는 이벤트: ${esc(on)}</div>`:"")
      +`<div class="wfor">${esc(x.wait_for||"조건 미기재")}${rc?` · 재확인 ${esc(rc)}`:""}</div>`;
  }
  if(b==="human") return `<span class="ball ball-human" title="사람 몫이 남아 있다 — 아래 항목마다 [승인]">🙋 내 차례</span>${ancChip(x)}${wipCell(x)}`;
  if(b==="wip") return `<span class="ball ball-wip" title="status=in_progress">🔨 작업 중</span>${ancChip(x)}${wipCell(x)}`;
  return "";
}
// 🙋 사람 몫 — 항목마다 [승인]. 승인은 helper need-done 이 이력(needs_human_done)으로 옮긴다
function needList(x){
  const n=x.needs_human||[];
  if(!n.length) return "";
  return `<ul class="need">`+n.map((t,i)=>`<li><button class="a go" onclick="mqOp('${x.id}','need-done',this,${i})" title="이 항목을 사람이 결정·수행했음 → 해소">✓ 승인</button><span>${esc(t)}</span></li>`).join("")+`</ul>`;
}
// [컨펌] 항목 판정 — 머리(앞 장식 포함 16자 안)에 [컨펌]. 승인 기록(approved_ts) 없는 in_progress [컨펌]은
//   [진행] 을 다시 낸다 — 착수 승인이 없으면 무인 기동(7.8)도 launch 도 하지 않는다(prj3#Issue770)
function isConfirm(x){ return String(x.message||"").trimStart().slice(0,16).includes("[컨펌]"); }

// ── Issue506: 진행 3종 표시 ───────────────────────────────────────────────
// 스키마 쪽 절반은 prj3#Issue643 이 세웠고(`claimed_by`·`progress`·`result` + 짝 시각),
// 여기는 **그것을 사람이 보는 자리**다. 종전 화면은 `in_progress` + 경과 배지까지만이라
// *"누가 집었나·뭘 하나·결과가 뭔가"* 에 답하지 못했다.
//   ⚠️ 필드가 없으면 **아무것도 렌더하지 않는다** — 빈 칸이나 `-` 를 세우면 "기록이 없다"
//      와 "기록했는데 비었다" 가 한 모양이 된다. 기존 항목은 종전과 똑같이 한 줄이다.
//   ⚠️ 종결분에도 똑같이 세운다 — 되짚기가 Issue643 이 노린 절반이다(`queue_done` 의
//      `result` 가 handoff 를 만들지 않는 ack 경로의 유일한 답이다).

// 집은 주체는 `session:<uuid>` / `bot:<bot_id>` 두 꼴뿐이다(prj3 session-inbox.sh 가
// 세우는 유일한 지점). uuid 36자를 그대로 두면 이 줄이 본문 폭을 먹는다 — 세션은 앞 8자,
// 봇은 bot_id 그대로 낸다.
//   🔴 봇 **한글 호칭**으로 바꾸지 않는다: 그러려면 이 표가 fbot registry.db 를 읽어야 하고,
//      그 순간 큐 밖 상태에 의존하게 된다(명세 "서버가 해석하지 않는다"). bot_id 는 원장·
//      배분·넛지가 이미 쓰는 이름이라 표기를 그쪽에 맞추는 편이 갈라지지 않는다.
//   원문은 title 로 남긴다 — 줄인 것이지 그것이 전부가 아님을 알 수 있어야 한다.
//   ⚠️ 세션의 **앞 8자는 uuid 일 때만** 뜻이 있다. `session:sreMsa-prj61` 처럼 손으로
//      적은 짧은 식별자(실큐에 실재)를 8자로 자르면 `sreMsa-p` 가 되어 읽을 수 없는
//      글자가 된다 — 줄이는 목적은 폭이지 절단이 아니다. uuid 꼴일 때만 자른다.
const UUIDISH=/^[0-9a-f]{8}-[0-9a-f]{4}-/i;
function actorShort(v){
  const t=String(v==null?"":v).trim();
  const body = t.startsWith("session:") ? t.slice(8)
             : t.startsWith("bot:")     ? t.slice(4) : t;
  if(!body) return t;
  if(UUIDISH.test(body)) return body.slice(0,8);
  return body.length>24 ? body.slice(0,24)+"…" : body;   // 병리적 장문만 마지막 안전판
}
// 결과에 섞인 경로 중 **hub 가 열 수 있다고 보증하는 것**만 링크로 세운다.
//   보증 범위는 `_htm_doc_autoregister()` 가 받아 주는 조건과 **같다** — 절대경로 ·
//   부모 폴더 `_doc_work/{htm,z_done/htm}` · 파일명 `hub_htm_*.md`. 조건을 여기서
//   새로 발명하면 화면과 라우트가 갈라져, 링크처럼 보이는데 403 이 떨어진다.
//   벗어나는 것(상대경로 · `~/`(realpath 가 `~` 를 풀지 않는다) · 비 md · 미등록 md)은
//   링크 대신 `<code>` 로 **드러내기만** 한다 — 죽은 링크를 만드느니 경로를 경로로
//   보여 주는 쪽이 낫다(Issue469 결과의 "죽은 링크 금지"와 같은 규칙).
//   ⚠️ 규약 밖이지만 registry 에 등록된 md 는 **놓친다**. 등록 여부는 클라이언트가 알 수
//      없고, 놓치는 링크보다 틀린 링크가 나쁘다는 쪽을 골랐다.
const HUB_DOC_RE=/^\/.+\/_doc_work\/(?:htm|z_done\/htm)\/hub_htm_[^\/]+\.md$/;
//   표시는 파일명만, 전체 경로는 title — 이 표가 폭을 다루는 방식(Issue500·501)과 같다.
//   ⚠️ 경로의 **시작은 토큰 경계**여야 한다. 종전 후보(선두 경계 없음)는 상대경로
//      `mcp/aoa-mq/tick.sh` 의 가운데 `/aoa-mq/tick.sh` 를 경로로 집었다 — 존재하지
//      않는 절대경로를 만들어 낸다. 놓치는 링크보다 틀린 링크가 나쁘므로 보수적으로 잡는다.
//      뒤돌아보기(lookbehind)를 쓰지 않는 것은 브라우저 편차를 만들지 않기 위함이다.
const PATH_RE=/(^|[\s(\[])((?:~|\/)[^\s"'<>()\[\]]*\/[^\s"'<>()\[\]]+)/g;
function resultHtml(s){
  const t=String(s==null?"":s);
  let out="", last=0, m;
  PATH_RE.lastIndex=0;
  while((m=PATH_RE.exec(t))!==null){
    const at=m.index+m[1].length, raw=m[2];
    out+=esc(t.slice(last,at));
    const p=raw.replace(/[.,;:!?)\]]+$/,"");      // 문장부호가 경로 꼬리에 붙어 온다
    const base=p.split("/").pop()||p;
    out += HUB_DOC_RE.test(p)
      ? `<a href="/md-doc?path=${encodeURIComponent(p)}" target="_blank" title="${esc(p)}">${esc(base)}</a>`
      : `<code title="${esc(p)}">${esc(base)}</code>`;
    out+=esc(raw.slice(p.length));
    last=at+raw.length;
  }
  return out+esc(t.slice(last));
}
// 한 줄 = 라벨 칩 + 값. `text` 가 비면 줄 자체가 없다(위 ⚠️).
function progLine(cls,label,text,ts,inner){
  if(text==null||String(text).trim()==="") return "";
  const tip = ts ? `${label} · 기록 ${String(ts).replace("T"," ")}` : label;
  return `<div class="prog"><span class="pl ${cls}" title="${esc(tip)}">${esc(label)}</span>`+
         `${inner==null?esc(text):inner}</div>`;
}
// Issue526: 집은 주체가 **세션**이면 값을 버튼으로 세운다 — 누르면 hub 세션 카드와 같은
//   `/open-session` 경로로 그 Claude Code 세션 탭에 포커스한다. cwd 는 서버가
//   `_claimed_session` 으로 실어 준다(클라이언트가 레지스트리를 추측하지 않는다).
//   cwd 가 없으면(종료·미등록 세션) 열 곳이 없으므로 sid 복사로 폴백 — Issue486 규약.
//   봇 꼴은 현행 글자 그대로.
function whoHtml(x){
  const raw=x.claimed_by||"", sc=x._claimed_session;
  if(!sc||!sc.sid) return `<span title="${esc(raw)}">${esc(actorShort(raw))}</span>`;
  // Issue595: headless(`claude -p` 등 sdk-*) 세션은 VSCode 가 열 수 없다 — 딥링크를 쏘면 빈 새
  //   세션이 뜬다. 서버 판정(can_open)을 따라 «📜 기록» 으로 세우고 hub 트랜스크립트 뷰를 연다.
  //   대체 URL 이 없으면(미등록 cwd) 종전대로 sid 복사.
  if(sc.can_open===false){
    const tipH=`${raw}\nheadless 세션 — VSCode 에서 열 수 없음, 대화 기록 보기`;
    return `<button class="who-go${sc.view_url?"":" off"}" data-sid="${esc(sc.sid)}" data-cwd=""`+
           ` data-view="${esc(sc.view_url||"")}" onclick="openClaimed(this)" title="${esc(tipH)}">`+
           `${esc(actorShort(raw))} 📜 기록</button>`;
  }
  //   live=false + cwd 있음 = 종료된 세션을 트랜스크립트 cwd 로 resume 한다(⏻ 표시).
  const tip = !sc.cwd ? `${raw}\nhub 에 등록되지 않은 세션(종료·미등록) — 클릭하면 sid 복사`
            : sc.live===false ? `${raw}\n종료된 세션 — 클릭하면 재개 (${sc.cwd})`
            : `${raw}\n클릭 → 이 세션 탭으로 이동 (${sc.cwd})`;
  const mark = !sc.cwd ? "" : sc.live===false ? " ⏻" : " ↗";
  return `<button class="who-go${sc.cwd?"":" off"}" data-sid="${esc(sc.sid)}" data-cwd="${esc(sc.cwd||"")}"`+
         ` onclick="openClaimed(this)" title="${esc(tip)}">${esc(actorShort(raw))}${mark}</button>`;
}
async function copySid(sid,why){
  try{ await navigator.clipboard.writeText(sid); toast(`${why} — sid 복사됨`); }
  catch(e){ prompt(`${why} — sid 를 복사하세요`, sid); }
}
async function openClaimed(btn){
  const sid=btn.dataset.sid, cwd=btn.dataset.cwd, view=btn.dataset.view;
  if(view){ openView(view,"세션 트랜스크립트"); return; }   // Issue595: headless → 트랜스크립트 뷰 (Issue602: 셸 탭)
  if(!cwd) return copySid(sid,"hub 에 등록되지 않은 세션");
  try{
    const r=await fetch("/open-session",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({cwd,sid})});
    const j=await r.json();
    if(!r.ok) throw new Error(j.error||("HTTP "+r.status));
    // Issue237 과 같은 원격 응답 처리 — 창 보장(folder_uri) 후 세션 URI
    if(j.uri){ if(j.folder_uri){ try{ window.open(j.folder_uri); }catch(e2){} } window.location.href=j.uri; return; }
    toast(j.status==="opened-workspace" ? "워크스페이스 열림 (Zed 는 세션 딥링크 미지원)" : "세션 탭으로 이동");
  }catch(e){ copySid(sid,"세션 열기 실패: "+e.message); }
}
// Issue565: 본문은 표에서 개행까지 뭉개진 산문이다 — 누르면 같은 항목을 `..show` 와 같은 md-doc 셸
//   (`/mq-doc`)로 구조화해 연다. 진행 3종 줄은 감싸지 않는다(그 안의 세션 버튼·링크가 따로 눌려야 한다).
function mqDocUrl(id){ return "/mq-doc?id="+encodeURIComponent(id); }
// Issue602: 이 페이지가 hub 셸(/hub-shell, render_tab_mode: hub-internal)에 실려 있으면 새 화면은
//   부모 셸의 내부 탭으로 연다 — 셸의 fpm-open-tab 계약(hub 홈 fpmOpenInShell 과 같은 메시지).
//   단독 열람(최상위)이면 종전처럼 새 탭. ⚠️ `window.open(…,"_blank")` 를 직접 부르지 말고 이걸 거친다.
function openView(url,title){
  if(window.top!==window.self){
    try{ window.parent.postMessage({type:"fpm-open-tab",view_url:url,title:title||"aoa-mq",content_type:"response"},"*"); return; }
    catch(e){ /* 셸 미응답 → 새 탭 */ }
  }
  window.open(url,"_blank");
}
//   ⚠️ 텍스트를 끌어 선택하던 중이면 넘어가지 않는다 — 본문 일부를 복사하려던 손을 가로채지 않는다.
function mqDocClick(ev,el){
  if(ev&&ev.target&&ev.target.closest&&ev.target.closest("a,button")) return;
  const sel=window.getSelection?String(window.getSelection()):"";
  if(sel.trim()) return;
  openView(mqDocUrl(el.dataset.id),"📮 "+el.dataset.id);   // Issue602: 셸 임베드면 내부 탭
}
// Issue624: 등록 시점 병합(prj3#Issue1046 `merged[]`·`group`)을 드러낸다 — 한 행이 여러 건을 품었다는 표시.
function mergedBadge(x){
  const m=Array.isArray(x.merged)?x.merged:[];
  if(!m.length) return "";
  const tip=(x.group?`묶음 ${x.group}\n`:"")+m.map(e=>`${e.ts||""} ${e.source||""}`).join("\n");
  return `<span class="mrg" title="${esc(tip)}">➕ 병합 ${m.length}</span>`;
}
// Issue656_2: 제목이 먼저 보여야 한다 — 본문 첫 줄의 ` — ` 앞(90자 이내, 선두 [태그] 포함)을 굵게 하고
//   나머지는 같은 문단에 이어 3줄까지(Issue657: 줄 분리 철회). 서버 `_mq_message_md`(문서 뷰)의 제목 판정과 같은 기준이다.
//   제목으로 뗄 거리가 없는 한 줄 짧은 본문은 종전처럼 본문뿐이다(래퍼 안은 원문 그대로).
function msgSplit(msg){
  const text=String(msg==null?"":msg).replace(/\r\n/g,"\n").trim();
  const nl=text.indexOf("\n");
  const head=(nl<0?text:text.slice(0,nl)).trim(), more=nl<0?"":text.slice(nl+1).trim();
  const i=head.indexOf(" — ");
  if(i>0&&i<=90) return {title:head.slice(0,i).trim(), rest:[head.slice(i+3).trim(),more].filter(Boolean).join("\n")};
  if(more&&head.length<=90) return {title:head, rest:more};
  return {title:"", rest:text};
}
function msgInner(msg){
  const p=msgSplit(msg);
  return p.title?`<span class="mtxt"><b class="mtitle">${esc(p.title)}</b> <span class="mrest">${esc(p.rest)}</span></span>`:esc(p.rest);
}
function msgCell(x){
  return mergedBadge(x)+`<div class="mbody" data-id="${esc(x.id)}" onclick="mqDocClick(event,this)" title="클릭 → 문서로 보기">${msgInner(x.message)}</div>`
    + progLine("who","집은 주체",x.claimed_by,x.claimed_ts,whoHtml(x))
    + progLine("now","진행",x.progress,x.progress_ts,null)
    + progLine("res","결과",x.result,x.result_ts,resultHtml(x.result))
    + needList(x);   // Issue568
}

// 액션 → 사람이 읽는 이름. 버튼 라벨과 통지 문구를 한 곳에서 맞춘다.
const LBL={start:"진행",confirm:"완료",ack:"확인",snooze:"연기",dismiss:"취소",defer:"닫기"};
// hub 셸의 toast() 는 이 페이지에 없다(별도 문서) — 최소 구현을 둔다.
function toast(msg){
  let el=document.getElementById("toast");
  if(!el){ el=document.createElement("div"); el.id="toast";
    el.style.cssText="position:fixed;left:50%;bottom:1.5rem;transform:translateX(-50%);"+
      "background:#111;color:#fff;padding:.55rem 1rem;border-radius:6px;font-size:.9rem;"+
      "opacity:0;transition:opacity .2s;z-index:99";
    document.body.appendChild(el); }
  el.textContent=msg; el.style.opacity="1";
  clearTimeout(el._t); el._t=setTimeout(()=>{el.style.opacity="0";},2600);
}
// Issue509: 낙관적 표시를 **서버 사실과 맞추는 단일 지점**. 판정을 호출 경로마다
//   흩어 두면 consumed 분기처럼 한쪽만 고쳐져 다시 갈라진다.
//   반영의 증거는 셋 중 하나다 — ① 미종결 목록에서 사라졌다(종결) ② status 가
//   달라졌다(start→in_progress, confirm→confirmed …) ③ due_ts 가 밀렸다(snooze).
//   셋 다 아닌 채로 TTL 을 넘기면 반영이 늦은 것이지 화면이 잠길 이유는 아니므로
//   표시를 걷고 버튼을 되살린다 — 다시 누를 수 있어야 사용자가 막히지 않는다.
function reconcileAcked(){
  const byId={}; DATA.forEach(x=>byId[x.id]=x);
  const applied=[]; let expired=0;
  for(const id of Object.keys(ACKED)){
    const rec=ACKED[id], cur=byId[id];
    if(!cur){ delete ACKED[id]; applied.push(rec.a); continue; }
    // Issue568 — 승인 기록 없는 [컨펌] in_progress 의 [진행] 은 status 가 그대로다. approved_ts 가 생긴 것이 반영 증거
    if(cur.status!==rec.st || (cur.due_ts||"")!==(rec.due||"") || cur._bucket!==rec.bk || (cur.approved_ts||"")!==(rec.ap||"")){
      delete ACKED[id]; applied.push(rec.a); continue; }
    if(Date.now()-rec.at>ACK_TTL_MS){ delete ACKED[id]; expired++; }
  }
  return {applied,expired};
}
// Issue509: 접수 직후 몇 초간 촘촘히 되읽는다. 정규 tick 은 5분 주기라 그때까지
//   기다리면 화면이 멈춘 것과 구분되지 않는다. 남은 낙관적 표시가 없으면 조기 중단한다.
function schedAckFollowUp(){
  ACK_FOLLOW_T.forEach(clearTimeout); ACK_FOLLOW_T=[];
  ACK_FOLLOW_MS.forEach(ms=>ACK_FOLLOW_T.push(setTimeout(()=>{
    if(!Object.keys(ACKED).length) return;
    load();
  },ms)));
}
async function load(){
  const r=await fetch("/mq-data",{cache:"no-store"});
  const d=await r.json();
  DATA=d.items||[];
  STALE_H=(typeof d.wip_stale_hours==="number")?d.wip_stale_hours:null;   // Issue504
  // Issue624: 셋 분리 숫자는 서버가 prj3 분류로 센 것을 그대로 쓴다(여기서 다시 세지 않는다).
  //   null 이면 분류 함수를 못 찾은 것 — 종전 한 숫자로 두고 사유는 아래 note 가 띄운다.
  $("sub").textContent=(d.action_count==null?`미종결 ${d.open_count}`
    :`할 일 ${d.action_count} · 예약 ${d.reserved_count} · 대기 ${d.wait_count}`)
    +(typeof d.human_waiting==="number"?` · 🙋 사람 결정 대기 ${d.human_waiting}`:"")      // Issue738_1 — prj3 판정 함수 값 그대로(due 만)
    +(typeof d.auto_closed_count==="number"?` · 🧹 자동 정리 ${d.auto_closed_count}(7일)`:"")
    +` · 종결(최근) ${d.done_count} · ${d.mq_dir}`;
  if(!d.ok){ const n=$("note"); n.className="note err"; n.textContent="⚠️ "+(d.error||"수집 실패"); n.open=true; }
  else if(d.judge_error){ const n=$("note"); n.className="note err"; n.textContent="⚠️ 판정 불가 — 대기 사유·자동 정리 표시를 못 한다: "+d.judge_error; n.open=true; }   // Issue738_1 — 조용한 빈 표시 금지
  if(typeof d.ts==="number") SNOW=d.ts*1000;   // Issue702: 경과 칩은 서버 시각 기준(브라우저 시계와 갈리지 않게)
  fillOpts("f-status","status"); fillOpts("f-type","type"); fillOpts("f-source","source");
  // Issue509: 그리기 **전에** 맞춘다. 순서가 뒤집히면 이미 반영된 항목이 한 프레임 동안
  //   「처리 중…」으로 남아, 눈으로는 여전히 안 바뀐 것으로 읽힌다.
  const rc=reconcileAcked();
  render(); renderGroups();
  if(rc.expired) toast("아직 반영되지 않았다 — 버튼을 되살렸다. 다시 눌러도 된다");
  else if(rc.applied.length===1) toast(`${LBL[rc.applied[0]]||rc.applied[0]} — 반영됨`);
  else if(rc.applied.length) toast(`${rc.applied.length}건 반영됨`);
}
function fillOpts(el,key){
  const sel=$(el), cur=sel.value;
  const vals=[...new Set(DATA.map(x=>x[key]).filter(Boolean))].sort();
  sel.innerHTML=sel.options[0].outerHTML+vals.map(v=>`<option>${esc(v)}</option>`).join("");
  sel.value=cur;
}
function pass(x){
  const kw=$("kw").value.trim().toLowerCase();
  // Issue506: 화면에 뜨는 진행 3종도 haystack 에 넣는다 — 보이는 글자로 검색했는데
  //   0건이 나오면 사용자는 필터가 아니라 **데이터가 없다**고 읽는다.
  if(kw){ const hay=[x.id,x.message,x.source,x.status,x.type,
                     x.claimed_by,x.progress,x.result,x.wait_for,(x.needs_human||[]).join(" ")].join(" ").toLowerCase();
          if(!hay.includes(kw)) return false; }
  for(const [el,key] of [["f-status","status"],["f-type","type"],["f-source","source"]]){
    const v=$(el).value; if(v && x[key]!==v) return false;
  }
  const b=$("f-bucket").value; if(b && x._bucket!==b) return false;
  return true;
}
function render(){
  const rows=DATA.filter(pass).sort((a,b)=>{
    let A=a[SORT.k], B=b[SORT.k];
    {
      // 빈 값(alert 의 due_ts 등)은 방향과 무관하게 **뒤로** 보낸다. String(A||"") 로
      //   뭉개면 "" 가 최소값이라 asc 에서 맨 앞을 점령한다 — 18건이 상단을 덮어
      //   당일 등록분이 41/42번째로 밀렸다(2026.09.06 실측).
      const ae=(A==null||A===""), be=(B==null||B==="");
      if(ae!==be) return ae?1:-1;
      A=String(A||"");B=String(B||"");
    }
    return (A<B?-1:A>B?1:0)*(SORT.asc?1:-1);
  });
  // Issue568 — 🙋 내 차례는 정렬과 무관하게 맨 위. 사람이 답해야 멈춘 일이 풀린다
  rows.sort((a,b)=>(ballOf(b)==="human")-(ballOf(a)==="human"));
  // 현재 정렬 키에 ▲(오름)/▼(내림)를 단다. 키 요소 **직속** .si 만 고친다 — 상태 th 안에
  //   유형 키가 들어 있어, 하위 전체를 잡으면 두 키의 표시가 같이 켜진다.
  document.querySelectorAll("th[data-k],th [data-k]").forEach(el=>{
    const on=el.dataset.k===SORT.k, si=el.querySelector(":scope > .si");
    el.classList.toggle("on",on); if(si) si.textContent=on?(SORT.asc?"▲":"▼"):"";
  });
  $("cnt").textContent=`${rows.length} / ${DATA.length} 건`;
  $("rows").innerHTML=rows.map(x=>{
    const done=x._bucket==="done", ak=ACKED[x.id];
    // Issue423: 상태에 따라 **의미 있는 액션만** 낸다.
    //   종전엔 4개를 늘 보여줬는데, confirm 과 ack 은 tick 계약상 둘 다 종결이라
    //   (confirmed / acked_done) 사용자에겐 같은 버튼이 둘로 보였다.
    //   · done_unacked = 봇이 끝냈다는 **통지** → 사람이 할 일은 "봤다" 뿐
    //   · due·pending  = 예약된 **작업**     → 했다·미룬다·버린다
    const st0=(x.status||"");
    // Issue424: 아직 **할 일**(scheduled 계열)과 이미 **끝난 통지**(done_unacked)는
    // 사람이 취할 행동이 다르다. 전자엔 "완료" 보다 "진행" 이 먼저 오고, 후자엔
    // "완료" 가 아니라 "확인" 이 맞다.
    const notice = st0==="done_unacked";
    const wip = st0==="in_progress";
    const waiting = st0==="waiting";                                   // Issue568
    const needStart = wip && isConfirm(x) && !x.approved_ts;           // Issue568 — 승인 기록 없는 [컨펌]
    // Issue521: **결과가 이미 기록된 항목에 [진행] 을 내지 않는다.** 종전 렌더 조건은
    //   `wip` 하나뿐이라, 일이 끝나고 사람 ACK 만 남은 항목에도 [진행] 이 떴다. 누르면
    //   다시 in_progress 로 세우고 세션 넛지에 올라가 **없는 일을 다시 시킨다**
    //   (실례 `20260920-021216-001` — `진행`·`결과` 가 다 찼고 담당 PM 이 "재위임으로는
    //   풀리지 않는다" 고 명시 보고했는데도 활성이었다).
    //   남기는 것은 `완료`·`연기`·`취소` — 결과가 있는 항목에 사람이 할 일은 종결 판정뿐이다.
    //   빈 값 판정은 msgCell 의 progLine 과 같은 식이다 — 화면에 「결과」 줄이 보이는
    //   것과 이 버튼이 사라지는 것이 **같은 조건**이어야 사용자가 둘을 연결해 읽는다.
    const hasResult = x.result!=null && String(x.result).trim()!=="";
    const acts=done?'<span class="chip">종결됨</span>':
      (ak?`<span class="chip">처리 중…</span>`:
      // Issue562: 통지는 [확인] 하나. 종전 [확인](acked_done)·[버림](dismissed)은 사람에겐 같은
      //   «읽고 닫기» 였고, prj3 handoff 도 둘 다 «후속 없음» 으로 닫는다
      //   (policy `handoff_no_followup_actions` — prj3#Issue681 에서 acked_done 편입).
      //   의미가 맞는 ack 하나만 남긴다. 후속이 필요한 통지는 [진행]·/mq-handoff 경로가 따로 있다.
      (notice
        ? `<div class="acts">
        <button class="a" onclick="act('${x.id}','ack',this)" title="통지를 봤음 → acked_done (후속 없이 닫음)">👁 확인</button>
      </div>`
        : isReqDecision(x)
        ? `<div class="acts">${decBtnHtml(x)}
        <button class="a" onclick="act('${x.id}','snooze',this)" title="마감을 N일 뒤로 — 큐에 남는다">⏳ 연기</button>
        <button class="a danger" onclick="decAct('${x.id}','reject',this)" title="거부 — 결정 Req 🚫 반려 · 무실행">✕ 거부</button>
      </div>`
        : `<div class="acts">
        ${waiting?`<button class="a go" onclick="mqOp('${x.id}','resume',this)" title="기다리던 조건이 풀렸다 → 원래 상태로(wait_from)">▶ 재개</button>`:''}
        ${((wip&&!needStart)||waiting||hasResult)?'':`<button class="a go" onclick="act('${x.id}','start',this)" title="착수 승인 — 대상 prj 에서 즉시 기동한다(종결 아님)">▶ 진행</button>`}
        ${wip?`<button class="a" onclick="mqOp('${x.id}','wait',this)" title="외부 조건을 기다려야 한다 → ⏳ 대기(적체·무인 기동·넛지에서 빠진다)">⏸ 대기로</button>`:''}
        <button class="a" onclick="act('${x.id}','confirm',this)" title="다 했음 → confirmed 로 종결">✓ 완료</button>
        <button class="a" onclick="act('${x.id}','snooze',this)" title="마감을 N일 뒤로 — 큐에 남는다">⏳ 연기</button>
        <button class="a danger" onclick="act('${x.id}','dismiss',this)" title="하지 않기로 함 → dismissed">✕ 취소</button>
      </div>`));
    // Issue565: mq ID 메뉴 — 스케줄(Issue540)·잡(Issue558) 탭 📋 와 같은 꼴. 종결·처리 중 행에도 단다(복사는 상태와 무관)
    const mqIdBtn=`<button class="mini sid-copy" data-kind="mq" data-id="${esc(x.id)}" onclick="mqMenuOpen(this)" aria-haspopup="menu" aria-label="mq ID 메뉴">📋</button>`;
    return `<tr class="${ak?'acked':''}">
      <td class="id2" title="${esc(x.id)} — 위: 등록 시각-순번 · 아래: 등록 날짜">${idCell(x.id)}</td>
      <td class="stty">${ballCell(x)||`<span class="st st-${esc(x.status||'')}">${esc(x.status||'-')}</span>${ancChip(x)}${wipCell(x)}`}${x._auto_closed?`<div><span class="auto-cl" title="${esc(x._auto_closed)}">🧹 자동 정리 — 원천 소멸</span></div><div class="wfor">${esc(x._auto_closed)}</div>`:""}
        <span class="ty">${esc(x.type||'-')}</span></td>
      <td class="due2">${dueCell(x.due_ts)}</td>
      <td class="srcq">${srcCell(x.source,x._subject_label)}</td>
      <td class="msg">${msgCell(x)}</td>
      <td><div class="qacts">${mqIdBtn}${acts}</div></td></tr>`;
  }).join("")||'<tr><td colspan="6" style="color:var(--dim);padding:1rem">조건에 맞는 항목이 없습니다.</td></tr>';
}
// Issue568 — ⏳[▶ 재개] · 🔨[⏸ 대기로] · 🙋[✓ 승인]. 전이는 prj3 helper 가 한다(/mq-progress 얇은 래퍼)
async function mqOp(id,op,btn,idx){
  const body={op,id};
  if(op==="wait"){
    const why=prompt("무엇을 기다리나요? (대기 조건 한 줄)",""); if(!why||!why.trim()) return;
    const d=prompt("며칠 뒤 다시 확인할까요?","3"); if(d===null) return;
    body.for=why.trim(); if(String(d).trim()) body.recheck="+"+String(d).trim()+"d";
  }
  if(op==="need-done"){   // 번호가 아니라 항목 문자열로 보낸다(서버 _mq_progress_cmd 주석)
    const it=(DATA.find(x=>x.id===id)||{}).needs_human||[]; body.text=it[idx]; if(!body.text) return; }
  const box=btn.closest(".acts,.gbtn")||btn.closest("ul.need")||btn.parentElement;
  const bs=box?box.querySelectorAll("button"):[btn]; bs.forEach(b=>b.disabled=true);
  try{
    const r=await fetch("/mq-progress",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const j=await r.json().catch(()=>({}));
    if(!r.ok||!j.ok) throw new Error(j.error||("HTTP "+r.status));
    toast({resume:"재개됨",wait:"⏳ 대기로 옮김","need-done":"승인됨"}[op]+(j.out?" — "+j.out:""));
    await load();
  }catch(e){ toast("실패: "+e.message); bs.forEach(b=>b.disabled=false); }
}
// Issue738_2 — 결정 버튼. POST /mq-decide → 서버가 decide helper 로 결정을 기록한다(Req·fbotreq·mq 를 여기서 직접 고치지 않는다).
//   승인=기록 뒤 실행(launch) · 선택지=기록만 · 거부=기록 뒤 무실행. 순서·검증은 서버(mq.mq_decide_apply)가 소유한다.
async function decide(id,status,result,launch,btn){
  const x=DATA.find(r=>r.id===id)||{};
  const lockBox=btn.closest(".acts,.gbtn"), lockBtns=lockBox?[...lockBox.querySelectorAll("button")]:[btn];
  lockBtns.forEach(b=>b.disabled=true);
  try{
    const r=await fetch("/mq-decide",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({id,status,result,launch,anchor:x.anchor})});
    const j=await r.json().catch(()=>({}));
    if(!r.ok||!j.ok) throw new Error(j.error||("HTTP "+r.status));
    const w=(j.warnings||[]).length?` · ⚠️ 경고 ${j.warnings.length}건(${j.warnings[0]})`:"";
    toast(`${status==="done"?"결정 기록":"거부 기록"} — ${x.anchor}${j.launch?launchNote(j.launch):""}${w}`);
    await load();
  }catch(e){
    alert("결정 실패: "+e.message);
    lockBtns.forEach(b=>b.disabled=false);
  }
}
function decAct(id,kind,btn){
  const x=DATA.find(r=>r.id===id)||{};
  if(kind==="approve"){ decide(id,"done","승인",true,btn); return; }
  if(kind==="reject"){
    const why=prompt("거부 사유 (Req 결과·요청자 회신에 남습니다)","거부"); if(why===null||!why.trim()) return;
    decide(id,"rejected",why.trim(),false,btn); return;
  }
  const os=decOpts(x), rec=os.findIndex(o=>o.recommended);
  const menu=os.map((o,i)=>`${i+1}. ${o.label}${o.recommended?" (권장)":""}`).join("\n");
  const v=prompt("결정을 고르세요 — 번호, 또는 직접 입력\n"+menu, rec>=0?String(rec+1):""); if(v===null||!v.trim()) return;
  const n=Number(v.trim()), label=(Number.isInteger(n)&&n>=1&&n<=os.length)?os[n-1].label:v.trim();
  decide(id,"done",label,false,btn);
}
// Issue568 — [진행] 응답의 즉시 기동 결과(서버가 launch 를 부른 경우)를 사람이 읽는 1줄로
function launchNote(L){
  if(!L) return "";
  return L.launched?` · 대상 prj 기동 — ${L.detail||"ok"}`:` · 기동 안 됨 — ${L.reason||"사유 미상"}`;
}
async function act(id,action,btn){
  let arg="";
  if(action==="snooze"){
    const d=prompt("며칠 연기할까요?","1"); if(!d) return; arg=":"+d;
  }
  if(action==="dismiss" && !confirm("취소(드롭)하면 큐에서 제거됩니다. 진행할까요?")) return;
  const lockBox=btn.closest(".acts,.gbtn");   // Issue702: 묶음 행은 .gbtn
  const lockBtns=lockBox?[...lockBox.querySelectorAll("button")]:[btn];
  lockBtns.forEach(b=>b.disabled=true);
  const q="aoa-mq-ack:"+id+":"+action+arg;
  try{
    const r=await fetch("/mq-ack",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({question:q})});
    const j=await r.json();
    if(!j.ok) throw new Error(j.error||"실패");
    // Issue509: 누를 때의 상태를 함께 적는다 — reconcileAcked() 의 판정 근거다.
    const row=DATA.find(x=>x.id===id)||{};
    ACKED[id]={a:action,at:Date.now(),st:row.status,due:row.due_ts,bk:row._bucket,ap:row.approved_ts};
    render();
    // 서버가 consume 까지 마쳤으면(consumed) 데이터를 다시 읽는다 — 종결된 항목은
    // 미종결 목록에서 **실제로 사라진다**. 종전엔 화면 문구만 바뀌어 "안 지워진다" 로 보였다.
    if(j.consumed){ delete ACKED[id]; await load(); toast(`${LBL[action]||action} — 처리됨${launchNote(j.launch)}`); }
    else {
      // Issue502: 종전엔 무조건 "다음 tick(≤5분)이 반영" 이라고 단정했다. tick 락이
      //   고아면 그 약속은 30분(LOCK_STALE_MINS)간 지켜지지 않는다 — 사용자는 눌러도
      //   아무 일이 없는 화면을 보면서 곧 반영된다는 말만 듣게 된다.
      const L=j.lock||{}, m=Math.round((L.age_sec||0)/60);
      if(L.held && L.alive===false)
        toast(`${LBL[action]||action} 접수 — ⚠️ tick 이 멈춰 있다(고아 락 ${m}분). ${j.lock_note||"반영 지연"}`);
      else if(L.held)
        toast(`${LBL[action]||action} 접수 — tick 이 도는 중(${m}분째). 끝나면 반영`);
      else
        toast(`${LBL[action]||action} 접수 — 다음 tick(≤5분)이 반영`);
      // Issue509: 소비하지 못했어도 **접수는 이미 끝났다**. 종전엔 여기서 재조회를
      //   하지 않아 60초 주기 tick 까지 화면이 멈춘 것처럼 보였다. 한 번 즉시 읽고,
      //   뒤이어 tick 이 소비하는 순간을 후속 폴링이 따라잡는다.
      await load();
      schedAckFollowUp();
    }
  }catch(e){
    alert("접수 실패: "+e.message);
    lockBtns.forEach(b=>b.disabled=false);
  }
}
// ── Issue702: 묶음 보기(기본) ─────────────────────────────────────────────
// 종전 표는 내부 상태(due·pending·done_unacked)를 그대로 나열해 62행 × 버튼 319개였다(2026-11-01 실측).
//   «지금 내가 뭘 해야 하나» 로 묶는다. 🔴 예약·대기 판정은 서버가 실어 준 prj3 `_class`(Issue624) 를,
//   만료 판정은 prj3 tick 이 큐 파일에 적은 `expire_class`(prj3#Issue1256) 를 그대로 쓴다 — hub 가 다시 판정하지 않는다.
//   여기서 가르는 것은 할 일(action) 안의 «사람이 취할 행동» 뿐이다(결정·알림·리마인드·진행 중).
const GROUPS=[
  {k:"decide", icon:"🙋", label:"결정",     open:true,  tip:"[컨펌]·[사람]·사람 몫(needs_human) — 내가 정해야 일이 풀린다"},
  {k:"alert",  icon:"🔔", label:"알림",     open:true,  tip:"봤으면 닫는 통지 — 같은 출처·같은 키는 한 줄(×N)"},
  {k:"remind", icon:"⏰", label:"리마인드", open:true,  tip:"기한이 온 예약 작업"},
  {k:"wip",    icon:"🔨", label:"진행 중",  open:false, tip:"누군가 집어 하고 있다 — 결과를 기다린다"},
  {k:"later",  icon:"📅", label:"예약·대기", open:false, tip:"기한 전 예약 · 조건을 기다리는 대기(prj3 분류)"},
  {k:"stale",  icon:"🗄", label:"오래됨",   open:false, tip:"기한 뒤 오래 방치된 리마인드·만료된 알림(prj3 만료 정책) — 할 일 수에서 빠진다"},
  {k:"done",   icon:"✅", label:"종결(최근)", open:false, tip:"이미 닫힌 항목"},
];
let SNOW=Date.now(), GOPEN={}, GEXP={}, VIEW="g";
// Issue703: 일괄 처리 선택(항목 id) · 접힌 행의 구성원(대표 id → id 목록) · «오래됨» 필터
let SEL=new Set(), GMEM={}, STALEF=false;
// «오래됨» = prj3 tick 이 적은 만료 표지(prj3#Issue1256 `expire_class`) — hub 가 경과 일수를 다시 재지 않는다
const isOld=x=>x.expire_class==="stale"||x.expire_class==="old_decision"||x.expire_class==="auto_ack";
// 결정 판정 — prj3 `_mq_expire` 의 dec 와 같은 기준(본문 어디든 [컨펌]·[사람] 또는 needs_human 이 남음)
function isDecision(x){
  const m=String(x.message||"");
  return m.includes("[컨펌]")||m.includes("[사람]")||(x.needs_human||[]).length>0;
}
function hasResultOf(x){ return x.result!=null && String(x.result).trim()!==""; }
function mqGroup(x){
  if(x._bucket==="done") return "done";
  const st=x.status||"", c=x._class;
  if(c==="wait"||c==="reserved"||(!c&&(st==="waiting"||st==="watching"))) return "later";
  if(x.expire_class==="stale"||x.expire_class==="auto_ack") return "stale";
  if(st==="in_progress") return (ballOf(x)==="human"||(isConfirm(x)&&!x.approved_ts&&!hasResultOf(x)))?"decide":"wip";
  if(isDecision(x)) return "decide";
  if(x.type==="alert"||st==="done_unacked") return "alert";
  return "remind";
}
// 행의 주 버튼 1개 — 종전 표의 버튼 규칙(Issue423·424·521·562·568)을 «가장 흔한 다음 행동» 하나로 줄인 것
// Issue738_2 — [컨펌]+결정 Req(anchor prj<N>#Req<M>) 카드는 [진행](착수 기록)이 아니라 결정 버튼이다.
//   결정은 서버가 prj3 decide helper 한 번으로 Req ✅|🚫·fbotreq 회신·mq close 를 잇는다(/mq-decide). anchor 없는 레거시 [컨펌]은 종전 버튼.
function isReqDecision(x){
  return x._bucket!=="done"&&isConfirm(x)&&/^prj[0-9A-Za-z]+#Req\d+$/.test(String(x.anchor||""))
    &&["due","pending","in_progress"].includes(x.status||"")&&x._class!=="reserved"&&x._class!=="wait";
}
function decOpts(x){ return (Array.isArray(x.options)?x.options:[]).filter(o=>o&&String(o.label||"").trim()); }
function decBtnHtml(x){
  return decOpts(x).length
    ?`<button class="a go" onclick="decAct('${x.id}','pick',this)" title="선택지 중 하나로 결정 — Req ✅ 기록·요청자에게 회신(실행은 하지 않는다)">🙋 결정</button>`
    :`<button class="a go" onclick="decAct('${x.id}','approve',this)" title="승인 — 결정 Req ✅ 기록 뒤 대상 prj 에서 실행한다(기록 → 착수 → 기동 순서)">✓ 승인</button>`;
}
function mainAct(x){
  if(x._bucket==="done") return null;
  const st=x.status||"";
  if(isReqDecision(x)) return decOpts(x).length
    ?{dec:"pick",label:"🙋 결정",tip:"선택지 중 하나로 결정 — Req ✅ 기록·요청자에게 회신(실행은 하지 않는다)"}
    :{dec:"approve",label:"✓ 승인",tip:"승인 — 결정 Req ✅ 기록 뒤 대상 prj 에서 실행한다(기록 → 착수 → 기동 순서)"};
  if(st==="waiting") return {op:"resume", label:"▶ 재개", tip:"대기 항목을 다시 진행 대기열로 되돌림"};
  if(st==="done_unacked") return {act:"ack", label:"👁 확인", tip:"완료 알림을 확인(acked_done)"};
  if(st==="in_progress") return (isConfirm(x)&&!x.approved_ts&&!hasResultOf(x))?{act:"start",label:"▶ 진행",tip:"결정을 승인하고 착수 기록(approved)"}:{act:"confirm",label:"✓ 완료",tip:"처리 완료로 종결(confirmed)"};
  if(hasResultOf(x)) return {act:"confirm", label:"✓ 완료", tip:"처리 완료로 종결(confirmed)"};
  if(isDecision(x)) return {act:"start", label:"▶ 진행", tip:"결정을 승인하고 착수 기록(approved)"};
  return {act:"confirm", label:"✓ 완료", tip:"처리 완료로 종결(confirmed)"};
}
// ⋯ 메뉴의 나머지 처리 — 주 버튼과 겹치지 않게
function moreActs(x){
  if(x._bucket==="done") return [];
  if(isReqDecision(x)) return [{act:"snooze",label:"⏳ 연기"},{dec:"reject",label:"✕ 거부",danger:true}];   // Issue738_2 — 결정 없이 mq 만 닫는 [완료]·[취소]·[진행] 은 내지 않는다
  const st=x.status||"", m=mainAct(x)||{}, key=m.act||m.op, out=[];
  if(st==="done_unacked") return [];
  const wip=st==="in_progress", waiting=st==="waiting", needStart=wip&&isConfirm(x)&&!x.approved_ts;
  if(!((wip&&!needStart)||waiting||hasResultOf(x)) && key!=="start") out.push({act:"start",label:"▶ 진행"});
  if(wip) out.push({op:"wait",label:"⏸ 대기로"});
  if(key!=="confirm") out.push({act:"confirm",label:"✓ 완료"});
  out.push({act:"snooze",label:"⏳ 연기"});
  out.push({act:"dismiss",label:"✕ 취소",danger:true});
  return out;
}
function tsMs(v){ const t=String(v||"").trim(); if(!t) return null; const d=new Date(t.replace(" ","T")); return isNaN(d)?null:d.getTime(); }
function mmdd(v){ return String(v||"").replace("T"," ").slice(5,10); }
function titleOf(x){
  if(x.title&&String(x.title).trim()) return {t:String(x.title).trim()};
  const msg=String(x.message||"").trim();
  if(!msg) return {t:"⚠️ 제목 없음 — 원 요청 보기", none:true};
  const p=msgSplit(msg);
  let t=p.title||msg.split("\n")[0].trim();
  // 선두 [태그] 묶음에서 [컨펌]·[사람] 은 뺀다(묶음 이름이 이미 말한다) · 같은 태그 반복은 한 번만
  const tm=t.match(/^\s*((?:\[[^\[\]\n]{1,30}\]\s*)+)/);
  if(tm){
    const tags=[...new Set((tm[1].match(/\[[^\]]+\]/g)||[]).filter(g=>g!=="[컨펌]"&&g!=="[사람]"))];
    const rest=t.slice(tm[0].length).trim();
    t=[tags.join(" "),rest].filter(Boolean).join(" ")||t;
  }
  return {t};
}
// 상태 칩 — 내부 상태명이 아니라 사람말
function stateChip(x){
  const st=x.status||"", day=86400000;
  if(x._bucket==="done") return {t:"종결됨"};
  if(st==="waiting") return {t:"⏳ 대기"+(x.recheck_ts?` · ${mmdd(x.recheck_ts)} 재확인`:"")};
  if(st==="in_progress"){
    if(ballOf(x)==="human") return {t:"🙋 내 차례", c:"late"};
    const s=x._wip_age_sec; return {t:"🔨 작업 중"+(s!=null?` · ${fmtAge(s)}`:"")};
  }
  if(st==="done_unacked"||x.type==="alert") return {t:"알림"};
  const due=tsMs(x.due_ts);
  if(due!=null && due>SNOW) return {t:`${mmdd(x.due_ts)} 예정`};
  if(due!=null){
    const d=Math.floor((SNOW-due)/day);
    if(x.expire_class==="old_decision") return {t:`오래된 결정 · ${d}일`, c:"old"};
    return d<1?{t:"오늘 기한", c:"late"}:{t:`기한 지남 ${d}일`, c:d>=7?"old":"late"};
  }
  return {t:st||"-"};
}
function prjOf(x){
  if(x.subject_prj) return String(x.subject_prj);
  const m=String(x.source||"").match(/@([^ (]+)/);
  return m?m[1]:"";
}
// 알림 접기 — 같은 source + dedup_key(없으면 본문 첫 줄)
function foldAlerts(rows){
  const by=new Map();
  for(const x of rows){
    const k=String(x.source||"")+"\u0000"+(x.dedup_key||String(x.message||"").split("\n")[0].trim());
    if(!by.has(k)) by.set(k,[]); by.get(k).push(x);
  }
  return [...by.values()].map(ms=>{ ms.sort((a,b)=>String(b.id).localeCompare(String(a.id))); return {x:ms[0], members:ms}; });
}
function gRow(g,x,members){
  const ms=members||[x], n=ms.length, ak=ACKED[x.id], ti=titleOf(x), ch=stateChip(x), pj=prjOf(x), exp=!!GEXP[x.id];
  const m=mainAct(x);
  let main="";
  if(ak) main=`<span class="chip">처리 중…</span>`;
  else if(m&&n>1&&m.act==="ack") main=`<button class="a go gmain" onclick="ackMany('${esc(x.id)}',this)" title="같은 알림 ${n}건을 모두 확인(acked_done)">👁 모두 확인 ×${n}</button>`;
  else if(m&&m.dec) main=`<button class="a go gmain" onclick="decAct('${esc(x.id)}','${m.dec}',this)" title="${esc(m.tip||m.label)}">${m.label}</button>`;
  else if(m&&m.act) main=`<button class="a go gmain" onclick="act('${esc(x.id)}','${m.act}',this)" title="${esc(m.tip||m.label)}">${m.label}</button>`;
  else if(m&&m.op) main=`<button class="a go gmain" onclick="mqOp('${esc(x.id)}','${m.op}',this)" title="${esc(m.tip||m.label)}">${m.label}</button>`;
  const more=`<button class="mini gmore" data-id="${esc(x.id)}" onclick="mqMoreOpen(this)" aria-haspopup="menu" aria-label="나머지 처리" title="나머지 처리 · ID · 문서">⋯</button>`;
  const det=!exp?"":`<div class="gdet">${msgCell(x)}`
    +(n>1?`<ul class="fold">`+ms.map(y=>`<li><code>${esc(y.id)}</code> ${esc(titleOf(y).t)}</li>`).join("")+`</ul>`:"")
    +`<div class="gmeta">ID <code>${esc(x.id)}</code> · 보낸 곳 ${esc(x.source||"-")} · 마감 ${esc(String(x.due_ts||"–").replace("T"," "))} · 상태 ${esc(x.status||"-")}/${esc(x.type||"-")}${(x._subs||[]).length?` · 받는 곳 ${esc(x._subs.map(chLabel).join(" · "))}`:""}</div></div>`;
  GMEM[x.id]=ms.map(y=>y.id);                                     // Issue703: 접힌 행 선택 = 구성원 전부
  const sel=g==="done"?"":`<input type="checkbox" class="gsel" ${GMEM[x.id].every(i=>SEL.has(i))?"checked":""} onclick="event.stopPropagation()" onchange="gSel('${esc(x.id)}',this.checked)" aria-label="선택">`;
  return `<div class="grow${ak?" acked":""}" data-id="${esc(x.id)}" data-g="${g}"><div class="gline">${sel}`
    +`<span class="gtw" onclick="gExp('${esc(x.id)}')">${exp?"▾":"▸"}</span>`
    +`<span class="gtitle${ti.none?" notitle":""}" onclick="gExp('${esc(x.id)}')" title="${esc(String(x.message||"").slice(0,400))}">${esc(ti.t)}</span>`
    +(n>1?`<span class="gx">×${n}</span>`:"")
    +`<span class="gst${ch.c?" "+ch.c:""}">${esc(ch.t)}</span>`
    +(pj?`<span class="gprj">${esc(pj)}</span>`:"")
    +`<span class="gbtn">${main}${more}</span></div>${det}</div><!--/grow-->`;
}
function groupRows(){
  const rows=DATA.filter(pass).filter(x=>!STALEF||(x._bucket!=="done"&&isOld(x)))
    .sort((a,b)=>String(b.id).localeCompare(String(a.id)));
  const by={}; for(const x of rows){ const g=mqGroup(x); (by[g]=by[g]||[]).push(x); }
  return by;
}
function renderGroups(){
  const by=groupRows(); GMEM={};
  // Issue783 B6: 건수는 지금 보이는 보기 기준 — 묶음 보기에서도 필터를 바꾸면 «N / M 건» 이 따라와야 한다
  //   (종전엔 표 보기 render() 만 고쳐 키워드로 목록이 줄어도 «11 / 51 건» 이 그대로였다)
  $("cnt").textContent=`${Object.values(by).reduce((a,l)=>a+l.length,0)} / ${DATA.length} 건`;
  for(const id of [...SEL]) if(!DATA.some(x=>x.id===id&&x._bucket!=="done")) SEL.delete(id);   // 종결·사라진 항목은 선택에서 뺀다
  const nOld=DATA.filter(x=>x._bucket!=="done"&&isOld(x)).length;
  const tool=((nOld||STALEF)?`<button class="mini fchip${STALEF?" on":""}" id="f-stale" onclick="toggleStale()" title="prj3 만료 정책이 «오래됨»·«오래된 결정» 으로 표지한 항목만 보기 — 한 번에 골라 정리한다">🗄 오래됨 ${nOld}</button>`:"")
    +batchBar();
  const html=GROUPS.filter(g=>(by[g.k]||[]).length).map(g=>{
    const list=by[g.k], open=STALEF||((g.k in GOPEN)?GOPEN[g.k]:g.open);
    const all=g.k==="done"?"":`<input type="checkbox" class="gall" ${list.every(x=>SEL.has(x.id))?"checked":""} onclick="event.stopPropagation()" onchange="gSelAll('${g.k}',this.checked)" title="이 묶음 ${list.length}건 전체 선택" aria-label="${g.label} 전체 선택">`;
    const items=g.k==="alert"?foldAlerts(list):list.map(x=>({x,members:null}));
    const body=open?items.map(o=>gRow(g.k,o.x,o.members)).join(""):"";
    return `<section class="grp" data-g="${g.k}" data-open="${open?1:0}"><h3 onclick="gToggle('${g.k}')" title="${esc(g.tip)}">`
      +`<span class="tw">${open?"▾":"▸"}</span>${all}${g.icon} ${g.label} <b class="gn">${list.length}</b><small>${esc(g.tip)}</small></h3>${body}</section>`;
  }).join("");
  $("groups").innerHTML=`<div class="gtool">${tool}</div>`+(html||'<div class="gempty">조건에 맞는 항목이 없습니다.</div>');
}
// ── Issue703: 일괄 처리 — 체크박스 → POST /mq-ack-batch(항목별 inbox 1파일 · consume 1회, tick 계약 그대로) ──
function batchBar(){
  if(!SEL.size) return "";
  return `<span class="gbatch" id="gbatch"><b>${SEL.size}건 선택</b>`
    +`<button class="a go" onclick="batchAct('ok',this)" title="알림은 확인(acked_done) · 그 밖은 완료(confirmed)">✓ 확인</button>`
    +`<button class="a" onclick="batchAct('snooze',this)" title="기한을 7일 뒤로">⏳ 연기 +7d</button>`
    +`<button class="a" onclick="batchAct('dismiss',this)" title="큐에서 제거(dismissed)">✕ 취소</button>`
    +`<button class="mini" onclick="SEL.clear();renderGroups()">선택 해제</button></span>`;
}
function gSel(id,on){ for(const i of (GMEM[id]||[id])) on?SEL.add(i):SEL.delete(i); renderGroups(); }
function gSelAll(k,on){ for(const x of (groupRows()[k]||[])) if(x._bucket!=="done") on?SEL.add(x.id):SEL.delete(x.id); renderGroups(); }
function toggleStale(){ STALEF=!STALEF; renderGroups(); }
async function batchAct(kind,btn){
  const xs=[...SEL].map(id=>DATA.find(x=>x.id===id)).filter(x=>x&&x._bucket!=="done");
  if(!xs.length) return;
  const L={ok:"확인",snooze:"7일 연기",dismiss:"취소(드롭)"}[kind]||kind;
  const nDec=xs.filter(isDecision).length;
  // [컨펌]·[사람] 이 섞이면 한 번 묻는다 — 취소는 늘 묻는다(단건 ✕ 와 같은 규칙)
  if(kind==="dismiss"||(kind==="ok"&&nDec)){
    if(!confirm(`${xs.length}건을 ${L}할까요?`+(nDec?`\n\n⚠️ 결정([컨펌]·[사람]) ${nDec}건이 포함되어 있습니다.`:"")
                +(kind==="dismiss"?"\n취소하면 큐에서 제거됩니다.":""))) return;
  }
  const items=xs.map(x=>kind==="snooze"?{id:x.id,action:"snooze",days:7}
                       :kind==="dismiss"?{id:x.id,action:"dismiss"}
                       :{id:x.id,action:x.status==="done_unacked"?"ack":"confirm"});
  if(btn) btn.disabled=true;
  let j;
  try{
    const r=await fetch("/mq-ack-batch",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({items})});
    j=await r.json();
  }catch(e){ j={ok:false,error:e.message}; }
  if(btn) btn.disabled=false;
  if(!j||!j.ok){ toast(`일괄 ${L} 실패 — ${(j&&j.error)||"응답 없음"}`); return; }
  const now=Date.now(), pend=j.pending||[];
  for(const id of pend){ const row=DATA.find(x=>x.id===id)||{}, a=(items.find(i=>i.id===id)||{}).action;
    ACKED[id]={a,at:now,st:row.status,due:row.due_ts,bk:row._bucket,ap:row.approved_ts}; }
  SEL.clear();
  toast(`일괄 ${L} ${j.written}건 접수`+(pend.length?` — ${pend.length}건은 다음 tick 이 반영`:" — 처리됨"));
  await load();
  if(pend.length) schedAckFollowUp();
}
function gToggle(k){ const g=GROUPS.find(x=>x.k===k)||{}; GOPEN[k]=!((k in GOPEN)?GOPEN[k]:g.open); renderGroups(); }
function gExp(id){ GEXP[id]=!GEXP[id]; renderGroups(); }
function renderAll(){ if(VIEW==="t") render(); else renderGroups(); }
function setView(v){
  VIEW=v==="t"?"t":"g";
  try{ localStorage.setItem("mq.view",VIEW); }catch(e){}
  $("groups").hidden=VIEW!=="g"; $("tview").hidden=VIEW!=="t";
  $("v-g").classList.toggle("on",VIEW==="g"); $("v-t").classList.toggle("on",VIEW==="t");
  renderAll();
}
// 접힌 알림 ×N 을 한 번에 확인 — 항목마다 종전과 같은 ack 경로(/mq-ack)를 탄다
async function ackMany(id,btn){
  const rep=DATA.find(x=>x.id===id); if(!rep) return;
  const key=String(rep.source||"")+"\u0000"+(rep.dedup_key||String(rep.message||"").split("\n")[0].trim());
  const ids=DATA.filter(x=>x._bucket!=="done"&&mqGroup(x)==="alert"&&(String(x.source||"")+"\u0000"+(x.dedup_key||String(x.message||"").split("\n")[0].trim()))===key).map(x=>x.id);
  if(!confirm(`같은 알림 ${ids.length}건을 모두 확인(acked_done)할까요?`)) return;
  btn.disabled=true; let ok=0, bad=0;
  for(const i of ids){
    try{
      const r=await fetch("/mq-ack",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:"aoa-mq-ack:"+i+":ack"})});
      const j=await r.json(); if(!j.ok) throw new Error(j.error||"실패");
      const row=DATA.find(x=>x.id===i)||{};
      if(!j.consumed) ACKED[i]={a:"ack",at:Date.now(),st:row.status,due:row.due_ts,bk:row._bucket,ap:row.approved_ts};
      ok++;
    }catch(e){ bad++; }
  }
  toast(`확인 ${ok}건 접수`+(bad?` · 실패 ${bad}건`:""));
  await load(); schedAckFollowUp();
}
["kw","f-status","f-type","f-source","f-bucket"].forEach(i=>$(i).addEventListener("input",renderAll));
// Issue498: 상태·유형을 한 열로 합치면서 정렬 키가 같은 th 안에 둘이 됐다. th 자신과
//   내부 `[data-k]` 를 모두 대상으로 잡고, 버블링을 끊어 두 핸들러가 겹쳐 돌지 않게 한다.
document.querySelectorAll("th[data-k],th [data-k]").forEach(el=>el.onclick=ev=>{
  ev.stopPropagation();
  const k=el.dataset.k; SORT.asc = SORT.k===k ? !SORT.asc : true; SORT.k=k; render();
});
try{ if(localStorage.getItem("mq.view")==="t") VIEW="t"; }catch(e){}
if(VIEW==="t") setView("t");
load(); setInterval(load,60000);

// ── prj3#Issue570: 스케줄 탭 ─────────────────────────────────────────
// 데이터는 **탭을 열 때** 처음 가져온다(지연 로드) — 큐 탭 초기 렌더를 늦추지 않는다.
let SDATA=null, SLOADED=false;
let TDATA=null, TLOADED=false;   // Issue726 — 구독 탭 데이터(/topics-data)
// prj3#Issue584: 탭은 **주소를 갖는다**. 종전엔 둘 다 `/mq` 라 스케줄을 보다 새로고침하면
//   큐로 튕겼고 북마크·뒤로가기도 안 됐다. 별도 라우트를 신설하지 않는 이유는 Issue570
//   결정("화면이 늘면 어디를 볼지 다시 갈린다")이 그대로 유효하기 때문이다 — 쿼리로 가른다.
//     /mq                → 큐
//     /mq?tab=schedule   → 스케줄 (행 = 잡 × 시각 1쌍)
//     /mq?tab=job        → 잡 (카탈로그 — prj3#Issue691)
const TABQ={q:null, s:"schedule", j:"job", t:"topics"};
function showTab(t, push){
  for(const k of ["q","s","j","t"]){ $("pane-"+k).hidden=(k!==t); $("tab-"+k).classList.toggle("on",k===t); }
  if((t==="s"||t==="j") && !SLOADED){ SLOADED=true; loadSchedule(); }
  if(t==="t" && !TLOADED){ TLOADED=true; loadTopics(); }     // Issue726 — 구독 탭도 지연 로드
  if(push!==false){
    const u=new URL(location.href);
    if(!TABQ[t]) u.searchParams.delete("tab"); else u.searchParams.set("tab",TABQ[t]);
    for(const k of ["new","edit"]) u.searchParams.delete(k);      // 딥링크는 첫 진입 전용
    if(u.href!==location.href) history.pushState({tab:t}, "", u);
  }
}
function tabFromUrl(){
  const v=(new URLSearchParams(location.search).get("tab")||"").toLowerCase();
  return (v==="schedule"||v==="s") ? "s" : (v==="job"||v==="j") ? "j" : (v==="topics"||v==="t") ? "t" : "q";
}
addEventListener("popstate", ()=>showTab(tabFromUrl(), false));   // 뒤로가기
showTab(tabFromUrl(), false);                                     // 첫 진입·새로고침
let SDEEP=false;   // 딥링크는 첫 로드에 한 번만 적용한다 — 갱신마다 폼이 다시 열리면 안 된다
let CLOUD=null;   // Issue725 — ☁️ Cloud 루틴 스냅샷(읽기 전용). 로컬 잡 수집과 독립 — 실패해도 위 구획을 막지 않는다
async function loadCloud(){
  try{ const r=await fetch("/cloud-routines",{cache:"no-store"}); CLOUD=await r.json(); }
  catch(e){ CLOUD={ok:false,state:"missing",error:"수집 실패: "+e.message,routines:[]}; }
}
async function loadSchedule(){
  await loadCloud();
  try{
    const r=await fetch("/schedule-data",{cache:"no-store"});
    SDATA=await r.json();
  }catch(e){ SDATA={ok:false,error:"수집 실패: "+e.message,events:[],jobs:[],bindings:[],runs:[]}; }
  // prj3#Issue587·691: 딥링크 — &sys=1 (시스템 포함)
  //   ?tab=job&new=1 (새 잡) · ?tab=job&edit=<잡> (잡 수정) · ?tab=schedule&new=1 (새 스케줄)
  //   ?tab=schedule&edit=<잡> 은 종전 링크 호환 — 잡 수정은 잡 탭 소관이라 그리로 넘긴다
  if(!SDEEP){ SDEEP=true;
    const q=new URLSearchParams(location.search);
    if(q.get("sys")==="1") SSYS=true;
    renderSchedule(); renderJobs();
    const tab=tabFromUrl();
    if(tab==="j" && q.get("new")==="1") jfOpen();
    else if(q.get("edit")) jobEdit(q.get("edit"));
    else if(tab==="s" && q.get("new")==="1") bindForm();
    return;
  }
  renderSchedule(); renderJobs();
}
function rcCls(v){ return String(v)==="0" ? "rc0" : "rcx"; }
// prj3#Issue584: 화면은 **내가 만든 루틴**을 위한 곳이다.
//   시스템 배선(aoa-mq-tick·hub-probe…)이 기본으로 보이면 사용자 잡이 그 사이에 묻힌다.
//   ⚠️ 지우지는 않는다 — Issue570 이 세운 관측("안 도는 건가" 오해 해소)은 그대로 필요하다.
//      기본을 끄고 체크박스로 되살리면 두 요구가 다 선다.
let SSYS=false;
function toggleSys(on){
  SSYS=!!on; renderSchedule(); renderJobs();
  const u=new URL(location.href);                 // 딥링크와 같은 축 — 새로고침해도 상태가 남는다
  if(SSYS) u.searchParams.set("sys","1"); else u.searchParams.delete("sys");
  history.replaceState(null,"",u);
}

// prj3#Issue587 디자인 — 잡 한 행이 "무엇을·언제·최근·다음·액션" 을 다 답한다.
//   종전엔 잡·실행시각·배선 표 셋이 같은 사실(daily-digest 가 07:03·23:03 에 돈다)을
//   흩어 놓고 정작 잡 행에는 "언제" 가 없었다. 3축은 저장 구조이지 읽는 구조가 아니다.
//   이벤트·배선 표는 launchd 등재 상태를 보는 관측용이라 접힘 상세로 내린다(Issue570 유지).
function humanWhen(e){
  if(!e) return "";
  if(e.type==="timer"){
    const m=String(e.spec||"").match(/^(\d+)\s*([smh]?)$/);
    if(!m) return esc(e.spec);
    const n=+m[1], u=m[2]||"s";
    return u==="h"?`${n}시간마다`:u==="m"?(n%60===0&&n>=60?`${n/60}시간마다`:`${n}분마다`):`${n}초마다`;
  }
  if(e.type==="calendar"){
    // prj3#Issue691 후속: 날짜 축(weekday·day·month) — «매주 월·금 09:00» · «매월 1·15일» · «매년 1월 15일»
    const WD={sun:"일",mon:"월",tue:"화",wed:"수",thu:"목",fri:"금",sat:"토"};
    const WDN=["일","월","화","수","목","금","토"];
    const lst=v=>String(v).split(",").map(x=>x.trim()).filter(Boolean);
    if(e.weekday!=null&&e.weekday!=="") return `매주 ${lst(e.weekday).map(x=>/^\d$/.test(x)?WDN[+x]:(WD[x.slice(0,3).toLowerCase()]||x)).join("·")} ${esc(e.spec)}`;
    if(e.month!=null&&e.month!=="") return `매년 ${esc(e.month)}월 ${esc(e.day)}일 ${esc(e.spec)}`;
    if(e.day!=null&&e.day!=="") return `매월 ${lst(e.day).map(esc).join("·")}일 ${esc(e.spec)}`;
    return `매일 ${esc(e.spec)}`;
  }
  return esc(e.name);            // state·probe — 신호원 이름이 곧 "언제" 다
}
function rcPill(rc){
  const v=String(rc??"");
  if(v==="0") return '<span class="pill ok">✓ 0</span>';
  if(v==="timeout") return '<span class="pill warn">⏱ timeout</span>';
  if(v==="skip") return '<span class="pill dim">↷ skip</span>';
  if(v==="pause") return '<span class="pill pz">⏸ pause</span>';     // prj3#Issue691 — 전환 기록
  if(v==="resume") return '<span class="pill dim">▶ resume</span>';
  return `<span class="pill bad">✗ ${esc(v)}</span>`;
}
function fmtTs(ts){ return esc(String(ts||"").replace("T"," ").slice(5,16)); }
// Issue580: 실행 결과 링크 — rc pill 옆 📄 → 잡 로그 뷰(/sched-log). 회차는 원장 detail 의 pid 로 싣는다.
//   전환 기록(pause·resume)·락 skip 은 실행이 아니라 출력이 없다 — 링크를 달지 않는다.
//   ⚠️ 로그에 회차 경계가 없어 뷰는 누적 끝부분 + «회차 구분 불가» 로 답한다(서버 소관)
function logLink(r){
  if(!r||!r.job||["pause","resume","skip"].includes(String(r.rc??""))) return "";
  const pid=(String(r.detail||"").match(/\bpid=(\d+)/)||[])[1];
  const u="/sched-log?job="+encodeURIComponent(r.job)+(pid?"&run="+pid:"");
  return ` <a class="loglk" href="${u}" target="_blank" rel="noopener" title="실행 결과 로그 (stdout·stderr)">📄</a>`;
}

// Issue593: 잡 «📄 최신 결과» — prj3#Issue893 `result`(선언 glob)·`result_latest`({path,mtime}) 를 그대로 렌더한다(glob 재해석 없음).
//   result 없음 → 칸 없음 · 일치 0건 → «결과 없음» 회색 · .htm/.html 은 1차 범위 밖 → 파일명만 회색(거짓 링크 금지)
function ago(sec){
  const d=Math.max(0,Math.floor(Date.now()/1000-sec));
  return d<60?"방금":d<3600?`${Math.floor(d/60)}분 전`:d<86400?`${Math.floor(d/3600)}시간 전`:`${Math.floor(d/86400)}일 전`;
}
function resultLink(j){
  if(!j||!(j.result||[]).length) return "";
  const l=j.result_latest;
  if(!l||!l.path) return '<span class="id reslk none" title="result 선언과 일치하는 파일 없음">결과 없음</span>';
  const name=String(l.path).split("/").pop(), when=l.mtime?` · ${ago(l.mtime)}`:"";
  if(/\.html?$/i.test(name)) return `<span class="id reslk none" title="htm 결과는 이 화면에서 열지 않는다">${esc(name)}${when}</span>`;
  return `<a class="reslk" href="/sched-result?job=${encodeURIComponent(j.name)}" target="_blank" rel="noopener" title="${esc(l.path)}">📄 최신 결과 ${esc(name)}${when}</a>`;
}

// Issue578 — 발화 누락(prj3#Issue775 schedule-core `missed_slots()` 판정 그대로 — hub 는 렌더만).
//   up = 기계가 켜져 있었는데 안 돌았다(결함 → ⚠ 빨강) · off = 꺼져 있어서 못 돌았다(회색)
function missedCell(ms){
  const m=ms||[]; if(!m.length) return "";
  const up=m.filter(x=>x.cause==="up").length;
  const tip=m.map(x=>`${String(x.slot||"").replace("T"," ").slice(0,16)} — ${x.cause==="up"?"가동 중 누락":"꺼짐"}`).join("\n");
  return up?` <span class="pill bad" title="${esc(tip)}">⚠ 누락 ${m.length}</span>`
           :` <span class="pill dim" title="${esc(tip)}">꺼짐 누락 ${m.length}</span>`;
}
function missedSummary(M,evs){
  if(!M||typeof M.expected!=="number") return "";
  const all=evs.flatMap(e=>e.missed||[]), up=all.filter(x=>x.cause==="up").length;
  return ` <span class="miss-sum" title="calendar 기대 슬롯 ↔ 실행 원장 대조(prj3 schedule-core)">최근 ${esc(M.hours)}h 기대 ${esc(M.expected)} · 발화 ${esc(M.fired)}`
    +(all.length?` · <b class="${up?"bad":""}">${up?"⚠ ":""}누락 ${all.length}</b> (가동 중 ${up} · 꺼짐 ${all.length-up})`:"")+`</span>`;
}
// Issue725: ☁️ Cloud 루틴 — claude.ai `/schedule` 루틴을 로컬 잡과 한 화면에서 **본다**. 읽기 전용(정본은 claude.ai).
//   🔴 버튼·폼·onclick 을 두지 않는다 — 생성·편집·발화 경로가 없다는 것이 이 구획의 계약이다(링크만).
//   데이터는 Claude 세션이 떠 둔 스냅샷이다(hub 는 OAuth 를 못 부른다) → 스냅샷 시각을 항상 말하고,
//   없음·손상·낡음은 숨기지 않고 사유로 올린다(`_schedule_collect` 와 같은 원칙).
function cloudTs(iso){
  if(!iso) return "—";
  const d=new Date(iso); if(isNaN(d)) return esc(String(iso));
  const p=n=>String(n).padStart(2,"0");
  return esc(`${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`);
}
function renderCloudRoutines(){
  const c=CLOUD||{state:"missing",error:"아직 불러오지 않았다",routines:[]};
  const rs=c.routines||[];
  const KIND={schedule:"⏰ schedule",once:"1회 once",api:"🔌 api",github:"🐙 github"};
  let head="";
  if(c.state==="ok"||c.state==="stale"){
    const h=Math.floor((c.age_secs||0)/3600), m=Math.floor(((c.age_secs||0)%3600)/60);
    head=`<p class="hint">스냅샷 ${cloudTs(c.captured_at)} 기준 (${h?h+"시간 ":""}${m}분 전) · Claude 세션이 <code>RemoteTrigger list</code> 로 떠 둔 값 — hub 가 claude.ai 를 직접 부르지 않는다`
      +(c.truncated?" · <b>목록이 잘렸다(has_more)</b>":"")+`</p>`;
  }
  const warn=(c.state!=="ok"&&c.error)
    ?`<div class="banner ${c.state==="stale"?"warn":"bad"}">${c.state==="stale"?"🕓":"⚠️"} ${esc(c.error)}</div>`:"";
  const rows=rs.map(r=>{
    const kinds=(r.kinds||[]).map(k=>`<span class="chip">${esc(KIND[k]||k)}</span>`).join(" ")||'<span class="id">—</span>';
    const en=r.enabled?'<span class="pill ok">켜짐</span>'
      :`<span class="pill dim" title="${esc(r.ended_reason||"")}">꺼짐${r.ended_reason?" · "+esc(r.ended_reason):""}</span>`;
    const l=r.last_run;
    const st=l?(l.status==="succeeded"?'<span class="pill ok">성공</span>'
        :`<span class="pill bad" title="${esc(l.failure_reason||"")}">${esc(l.status)}${l.failure_reason?" · "+esc(l.failure_reason):""}</span>`)
        +` <span class="id">${cloudTs(l.fired_at)}</span>`
      :'<span class="id">—</span>';
    const sess=r.session_url?` <a class="jl" href="${esc(r.session_url)}" target="_blank" rel="noopener" title="claude.ai 세션">세션 ↗</a>`:"";
    return `<tr class="jrow${r.enabled?"":" paused"}">
      <td class="jjob"><div class="jname"><a class="jl" href="${esc(r.url)}" target="_blank" rel="noopener" title="claude.ai 에서 열기">${esc(r.name)}</a></div>
        <div class="jdesc id">${esc(r.id)}</div></td>
      <td>${kinds}${r.cron?` <span class="id">${esc(r.cron)}</span>`:""}</td>
      <td>${en}</td>
      <td class="jnext id">${cloudTs(r.next_run_at)}</td>
      <td class="jlast">${st}${sess}</td></tr>`;
  }).join("");
  const body=rs.length
    ?`<table class="jobs sched"><thead><tr><th>루틴</th><th>트리거</th><th>상태</th><th>다음 실행</th><th>최근 run</th></tr></thead><tbody>${rows}</tbody></table>`
    :(c.state==="ok"?'<p class="hint">이 계정에 Cloud 루틴이 없다</p>':"");
  return `<div class="sec" id="s-cloud">
      <div class="sech"><h2>☁️ Cloud 루틴 <span class="cnt">${rs.length}</span></h2></div>
      ${warn}${head}${body}
      <p class="hint" style="margin-top:.4rem">읽기 전용 — 만들기·고치기·실행은 claude.ai 에서 한다 · 위 로컬 스케줄과 별개의 실행 기반이다(프롬프트 전용·로컬 접근 없음)</p>
    </div>`;
}
function renderSchedule(){
  const d=SDATA||{}; const sub=$("s-sub");
  const keep=x=>SSYS||x.source==="user";
  const allEv=d.events||[], allBd=d.bindings||[];
  const evs=allEv.filter(keep), bds=allBd.filter(keep);
  const evByName=Object.fromEntries(allEv.map(e=>[e.name,e]));   // 사용자 배선이 시스템 이벤트(t-5m)를 써도 찾아야 한다
  const jobBy=Object.fromEntries((d.jobs||[]).map(j=>[j.name,j]));
  const userJobs=new Set((d.jobs||[]).filter(j=>j.source==="user").map(j=>j.name));
  const rns=(d.runs||[]).filter(r=>SSYS||userJobs.has(String(r.job).split("#")[0]));
  const nUserB=allBd.filter(b=>b.source==="user").length;
  const nSysB=allBd.length-nUserB;

  if(!d.ok){ sub.className="sub"; sub.innerHTML='<span style="color:#c0392b">⚠️ '+esc(d.error||"수집 실패")+'</span>'; }
  else sub.innerHTML=`<span class="subl">내 스케줄 <b>${nUserB}</b> 건`
    +` <label class="sys"><input type="checkbox" ${SSYS?"checked":""} onchange="toggleSys(this.checked)">`
    +` 시스템 배선 ${nSysB} 건도 보기</label>${missedSummary(d.missed,allEv)}</span>`
    +`<span class="subr" title="${esc(SSYS?(d.yml||""):(d.user_yml||""))}">${esc(((SSYS?d.yml:d.user_yml)||"").split("/").slice(-2).join("/"))}</span>`;

  // ── prj3#Issue691: 행 = 바인딩(잡 × 시각 1쌍). «무엇을» 은 잡 탭이 소유하고 여기는 «언제» 만 말한다
  const rows=bds.map(b=>{
    const e=evByName[b.event]||{}, j=jobBy[b.job]||{};
    const sys=b.source!=="user";
    const sig=e.type&&!(e.type==="timer"||e.type==="calendar");
    const when=`<span class="chip${sig?" sig":""}" title="${esc(b.event)}">${humanWhen(e)}`
      +(b.arg?`<i>${esc(b.arg)}</i>`:"")+(b.unless?`<u title="unless ${esc(b.unless)}">조건</u>`:"")+`</span>`
      // 스케줄 1건 설명 — 잡 desc(무엇을)와 별개로 «이 시각에 왜». 사용자 행만 ✎ 로 고친다
      +(b.desc?`<span class="bdesc">${esc(b.desc)}</span>`:"")
      +(sys?"":`<button class="mini bnote" title="${b.desc?"설명 수정":"설명 추가"}" onclick="bindNote('${esc(b.job)}','${esc(b.event)}')">✎${b.desc?"":" 설명"}</button>`);
    const l=j.last;
    const last=l?`${rcPill(l.rc)}${logLink(l)} <span class="id">${fmtTs(l.ts)}</span>`:'<span class="id">—</span>';
    const pz=b.paused?'<span class="pill pz" title="이 시각만 멈춤">⏸ 멈춤</span>'
            :j.paused?'<span class="pill pz" title="잡 전체가 멈춤 — 잡 탭에서 재개">⏸ 잡 멈춤</span>':"";
    const jlink=`<a class="jl" href="?tab=job&edit=${encodeURIComponent(b.job)}" onclick="event.preventDefault();jobEdit('${esc(b.job)}')">${esc(b.job)}</a>`;
    const badge=sys?' <span class="badge" title="data/schedule.yml — 사람이 편집한다">🔒 시스템</span>':"";
    // Issue540: 스케줄 ID 메뉴 — hub 📋 세션 ID 메뉴(Issue383·384)와 같은 꼴·같은 hover 규약
    const idBtn=`<button class="mini sid-copy" data-job="${esc(b.job)}" data-event="${esc(b.event)}" onclick="schMenuOpen(this)" aria-haspopup="menu" aria-label="스케줄 ID 메뉴">📋</button>`;
    const act=idBtn+(sys?'':(b.paused
        ?`<button class="mini" title="이 시각 재개" onclick="bindPause('${esc(b.job)}','${esc(b.event)}',false)">▶ 재개</button>`
        :`<button class="mini" title="이 시각만 멈춤" onclick="bindPause('${esc(b.job)}','${esc(b.event)}',true)">⏸ 멈춤</button>`)
      +`<button class="mini danger" title="이 시각 해제(잡은 남는다)" onclick="bindDel('${esc(b.job)}','${esc(b.event)}')">✕ 해제</button>`);
    return `<tr class="jrow${(b.paused||j.paused)?" paused":""}">
      <td class="jwhen">${when}</td>
      <td class="jjob"><div class="jname">${jlink}${badge}</div>${j.desc?`<div class="jdesc">${esc(j.desc)}</div>`:""}</td>
      <td class="jlast">${last}</td>
      <td class="jnext id">${esc(e.next||"")}</td>
      <td>${pz}${missedCell(e.missed)}</td>
      <td class="sacts">${act}</td></tr>`;
  }).join("");

  // ── 접힘 상세: 이벤트·배선 (launchd 등재 상태 관측용, Issue570) ──────
  const ev=evs.map(e=>{
    const os_=e.type==="timer"||e.type==="calendar"
      ? (e.loaded?`<span class="pill ok">등재 · runs ${e.runs??"?"}</span>`:'<span class="pill bad">미등재</span>')
      : '<span class="pill dim">신호원</span>';
    const os2=os_+missedCell(e.missed);   // Issue578
    const sb=(SSYS&&e.source==="user")?' <span class="badge u">사용자</span>':"";
    return `<tr><td class="id">${esc(e.name)}${sb}</td><td>${humanWhen(e)}</td><td class="id">${esc(e.type!=="timer"&&e.type!=="calendar"?e.spec:"")}</td>
      <td>${os2}</td><td class="id">${esc(e.next||"")}</td><td>${(e.jobs||[]).map(esc).join(" · ")||"—"}</td></tr>`;
  }).join("");
  const rn=rns.map(r=>`<tr><td class="id">${fmtTs(r.ts)}</td>
      <td>${esc(r.job)}</td><td class="id">${esc(r.event)}</td><td>${rcPill(r.rc)}${logLink(r)}</td>
      <td class="id">${esc(r.detail||"")}</td></tr>`).join("");

  const empty=(nUserB===0 && !SSYS);
  $("s-body").innerHTML= `
    <div class="sec">
      <div class="sech"><h2>스케줄 <span class="cnt">${bds.length}</span></h2>
        <button class="mini add" onclick="bindForm()">＋ 새 스케줄</button></div>
      <div id="s-msg"></div><div id="s-form"></div>
      ${empty?`<div class="empty"><p><b>아직 건 스케줄이 없다.</b></p>
        <p>＋ 새 스케줄 은 <b>잡 탭에 있는 잡</b>을 골라 시각을 붙인다. 잡이 없으면 <a class="jl" href="?tab=job&new=1" onclick="event.preventDefault();showTab('j');jfOpen()">잡 탭에서 먼저 만든다</a>.</p></div>`
      :`<table class="jobs sched"><thead><tr><th>언제</th><th>잡</th><th>최근</th><th>다음</th><th>상태</th><th></th></tr></thead><tbody>${rows}</tbody></table>`}
      <p class="hint" style="margin-top:.4rem">한 행 = 잡 × 시각 1쌍 · ⏸ 는 그 시각만 멈춘다(잡 전체 멈춤은 잡 탭) · ✕ 해제해도 잡은 잡 탭에 남는다</p>
    </div>
    <details class="detail" ${SSYS?"open":""}>
      <summary>이벤트 <span class="cnt">${evs.length}</span><span class="hint"> — launchd 등재 상태를 볼 때</span></summary>
      <div class="sec" style="margin-top:.5rem">
        <table><thead><tr><th>이벤트</th><th>언제</th><th>발생원</th><th>OS</th><th>다음</th><th>거는 잡</th></tr></thead><tbody>${ev}</tbody></table>
      </div>
    </details>
    <div class="sec"><h2>최근 실행 <span class="cnt">${rns.length}</span></h2>
      ${rns.length?"":'<p class="hint">아직 실행 기록이 없다 — 시각이 오거나 [실행] 을 누르면 여기 남는다'
        +(SSYS?"":" · 시스템 배선의 기록은 위 체크박스로 함께 볼 수 있다")+'</p>'}
      <table class="runs"><thead><tr><th>시각</th><th>잡</th><th>이벤트</th><th>결과</th><th>상세</th></tr></thead><tbody>${rn}</tbody></table></div>`
    +renderCloudRoutines();
  paintMsg("s-msg");
}

// ── prj3#Issue579: 스케줄 쓰기 ──────────────────────────────────────────
// 🔴 검증은 서버(prj3)가 한다 — 여기서 이름 충돌·시각 범위를 다시 판정하지 않는다.
//    화면이 자체 판정을 갖기 시작하면 CLI 와 갈려 "화면에선 되는데 CLI 에선 안 되는" 상태가 생긴다.
// 배너는 **값으로 들고 있다가** 재렌더 뒤 다시 칠한다 — 액션 직후 sReload() 가 표를 통째로
//   다시 그리며 배너 칸까지 비워, 성공·실패 사유가 눈에 띄기 전에 사라졌다(2026-09-26 브라우저 실측)
let LASTMSG={};
function bannerTo(id,ok,text){ LASTMSG[id]={ok,text,t:Date.now()}; paintMsg(id); }
function paintMsg(id){
  const el=$(id), m=LASTMSG[id]; if(!el) return;
  if(!m || Date.now()-m.t>(m.ok?6000:60000)){ el.innerHTML=""; return; }
  el.innerHTML=`<div class="banner ${m.ok?"good":"bad"}">${m.ok?"✅":"⚠️"} ${esc(m.text)}</div>`;
  if(m.ok) setTimeout(()=>paintMsg(id),6100);
}
function sMsg(ok,text){ bannerTo("s-msg",ok,text); }
function jMsg(ok,text){ bannerTo("j-msg",ok,text); }
async function sPost(payload){
  const r=await fetch("/schedule-write",{method:"POST",
    headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  let j={}; try{ j=await r.json(); }catch(e){ j={error:"응답 파싱 실패"}; }
  return {ok:r.ok&&j.ok!==false, msg:j.msg||j.error||("HTTP "+r.status)};
}
async function sReload(){ SDATA=null; await loadSchedule(); }

// prj3#Issue587: 실행시각은 **행**이다. 한 잡이 여러 시각에 걸리는 것이 정상이므로
//   (daily-digest = 아침 07:03 + 취침 23:03) 폼도 그것을 1급으로 다룬다.
let SROWS=[];
// prj3#Issue691 후속: 행 종류 5 — 매일·매주·매월·매년·N분마다. 서버에는 CLI 문법 그대로 넘긴다
//   (매주 `mon,fri@09:00` · 매월 `d1,15@09:00` · 매년 `y01-15@09:00`). 해석은 schedule-core 한 곳이다
const WD_KEYS=["sun","mon","tue","wed","thu","fri","sat"], WD_KO=["일","월","화","수","목","금","토"];
function newRow(){ return {when:"daily",time:"",wd:[],days:"",mo:"1",dd:"",spec:"",arg:""}; }
function rowPayload(r){
  const tm=String(r.time||"").trim();
  const pad=v=>String(v).padStart(2,"0");
  if(r.when==="every") return String(r.spec||"").trim() ? {when:"every",spec:String(r.spec).trim()} : null;
  if(!/^\d{1,2}:\d{2}$/.test(tm)) return null;
  if(r.when==="weekly") return r.wd.length ? {when:"at",spec:WD_KEYS.filter(k=>r.wd.includes(k)).join(",")+"@"+tm} : null;
  if(r.when==="monthly"){ const d=String(r.days||"").replace(/\s/g,""); return /^\d{1,2}(,\d{1,2})*$/.test(d) ? {when:"at",spec:"d"+d+"@"+tm} : null; }
  if(r.when==="yearly") return String(r.dd||"").trim() ? {when:"at",spec:"y"+pad(r.mo)+"-"+pad(String(r.dd).trim())+"@"+tm} : null;
  return {when:"at",spec:tm};
}
function schedRowsHtml(){
  const t=(v)=>esc(v==null?"":String(v));
  if(!SROWS.length) return '<p class="hint" style="margin:.2rem 0">시각 행을 하나 이상 넣는다</p>';
  const KINDS=[["daily","매일"],["weekly","매주"],["monthly","매월"],["yearly","매년"],["every","N분마다"]];
  return SROWS.map((r,i)=>{
    let axis="";
    if(r.when==="weekly") axis=`<span class="wdset">${WD_KEYS.map((k,n)=>
      `<button type="button" class="mini wd${r.wd.includes(k)?" on":""}" onclick="rowWd(${i},'${k}')">${WD_KO[n]}</button>`).join("")}</span>`;
    else if(r.when==="monthly") axis=`<input value="${t(r.days)}" placeholder="일자 1,15" oninput="SROWS[${i}].days=this.value" style="width:6.5rem">`;
    else if(r.when==="yearly") axis=`<select onchange="SROWS[${i}].mo=this.value">${[...Array(12)].map((_,m)=>
      `<option value="${m+1}" ${String(r.mo)===String(m+1)?"selected":""}>${m+1}월</option>`).join("")}</select>
      <input value="${t(r.dd)}" placeholder="일" oninput="SROWS[${i}].dd=this.value" style="width:3.5rem">`;
    const timeIn = r.when==="every"
      ? `<input value="${t(r.spec)}" placeholder="10m · 2h" oninput="SROWS[${i}].spec=this.value" style="width:6.5rem">`
      : `<input value="${t(r.time)}" placeholder="02:00" oninput="SROWS[${i}].time=this.value" style="width:5rem">`;
    return `<div class="srow">
    <select onchange="SROWS[${i}].when=this.value;redrawRows()">${KINDS.map(([v,l])=>
      `<option value="${v}" ${r.when===v?"selected":""}>${l}</option>`).join("")}</select>
    ${axis}${timeIn}
    <input value="${t(r.arg)}" placeholder="인자(선택)" oninput="SROWS[${i}].arg=this.value" style="width:8rem">
    <button class="mini danger" onclick="SROWS.splice(${i},1);redrawRows()">－</button>
  </div>`;}).join("");
}
function rowWd(i,k){ const w=SROWS[i].wd; const n=w.indexOf(k); n<0?w.push(k):w.splice(n,1); redrawRows(); }
function redrawRows(){ $("f-rows").innerHTML=schedRowsHtml(); }
function addRow(){ SROWS.push(newRow()); redrawRows(); }

// prj3#Issue691: 새 스케줄 = «잡 고르기 + 시각».
//   후속: 잡이 아직 없으면 **그 자리에서 프롬프트로 만든다** — 잡 탭의 같은 폼(jfOpen)을 이 폼 안에 띄운다.
//   저장 경로·검증(환각 잠금)은 잡 탭과 한 벌이다. 저장되면 새 잡이 선택된 채로 돌아온다(시각 행 보존)
const NEWJOB="__new__";
function bindForm(job, keepRows){
  const us=(SDATA&&SDATA.jobs||[]).filter(j=>j.source==="user");
  if(!keepRows) SROWS=[newRow()];
  $("s-form").innerHTML=`<div class="form">
    <div class="ftitle">새 스케줄</div>
    <div class="frow"><label>잡</label><select id="b-job" style="flex:1" onchange="bindJobPick(this.value)">${us.map(j=>
      `<option value="${esc(j.name)}" ${j.name===job?"selected":""}>${esc(j.name)}${j.desc?" — "+esc(j.desc):""}</option>`).join("")}
      <option value="${NEWJOB}" ${!us.length?"selected":""}>＋ 프롬프트로 새 잡 만들기…</option></select></div>
    <div id="s-newjob"></div>
    <div class="frow top"><label>실행시각</label><span style="flex:1">
      <div id="f-rows">${schedRowsHtml()}</div>
      <button class="mini" onclick="addRow()">＋ 시각 추가</button></span></div>
    <div class="frow fact"><label></label><span>
      <button class="mini add" onclick="bindSave()">걸기</button>
      <button class="mini" onclick="$('s-form').innerHTML='';if(JF&&JF.host==='s-newjob')JF=null">취소</button></span></div></div>`;
  if(!us.length) bindJobPick(NEWJOB);
}
function bindJobPick(v){
  if(v===NEWJOB) jfOpen(null,"s-newjob");
  else { if(JF&&JF.host==="s-newjob") JF=null; const h=$("s-newjob"); if(h) h.innerHTML=""; }
}
async function bindSave(){
  if($("b-job").value===NEWJOB){ sMsg(false,"새 잡을 먼저 저장한다 — 위 폼의 «③ 저장»"); return; }
  const rows=SROWS.map(r=>({p:rowPayload(r),arg:String(r.arg||"").trim()}));
  if(!rows.length||rows.some(x=>!x.p)){ sMsg(false,"시각 행이 비었거나 형식이 틀렸다 — 시각 HH:MM · 매주는 요일 · 매월은 일자(1,15)"); return; }
  const r=await sPost({action:"bind", name:$("b-job").value,
    schedules:rows.map(x=>({when:x.p.when, spec:x.p.spec, arg:x.arg}))});
  sMsg(r.ok,r.msg); if(r.ok){ $("s-form").innerHTML=""; await sReload(); }
}
async function bindPause(job,ev,on){
  const r=await sPost({action:on?"pause":"resume", name:job, event:ev});
  sMsg(r.ok,r.msg); if(r.ok) await sReload();
}
async function bindNote(job,ev){
  const cur=((SDATA&&SDATA.bindings)||[]).find(b=>b.job===job&&b.event===ev&&b.source==="user")||{};
  const v=prompt(`«${job}» · ${ev} 스케줄 설명 (한 줄 · 비우면 지운다)`, cur.desc||"");
  if(v===null) return;
  const r=await sPost({action:"note", name:job, event:ev, desc:v});
  sMsg(r.ok,r.msg); if(r.ok) await sReload();
}
// ── Issue540: 스케줄 ID 메뉴 ─────────────────────────────────────────────
//   ID = «잡@이벤트». CLI 의 `--job J --event E` 쌍과 1:1 이라 붙여 넣으면 그대로 쓴다.
//   hub 📋 세션 ID 메뉴의 규약을 그대로 옮겼다 — ① hover-intent 로 열고 ② 버튼↔메뉴 사이 이동은
//   이탈로 보지 않으며 ③ 같은 행 재진입은 멱등(5초 갱신이 행을 다시 그려도 깜빡이지 않는다).
//   클릭 경로도 남긴다 — 터치·키보드에는 hover 가 없다.
function schId(job,ev){ return job+"@"+ev; }
function copyText(text,label){
  const ok=()=>toast(`${label} 복사됨 — ${text.length>60?text.slice(0,60)+"…":text}`);
  const fb=()=>{   // HTTP 원격(host-1.local 등)은 secure context 가 아니라 clipboard API 가 없다
    try{ const ta=document.createElement("textarea"); ta.value=text;
      ta.style.cssText="position:fixed;opacity:0"; document.body.appendChild(ta); ta.select();
      const r=document.execCommand("copy"); ta.remove(); if(r) return ok(); }catch(e){}
    prompt(`${label} — 복사하세요`, text);
  };
  if(navigator.clipboard&&window.isSecureContext) navigator.clipboard.writeText(text).then(ok).catch(fb);
  else fb();
}
function schMenuEl(){
  let m=document.getElementById("sch-menu");
  if(!m){ m=document.createElement("div"); m.id="sch-menu"; m.setAttribute("role","menu"); m.hidden=true;
    document.body.appendChild(m); }
  return m;
}
function schMenuClose(){ const m=schMenuEl(); m.hidden=true; m.innerHTML=""; m.dataset.id=""; }
// 버튼 아래(넘치면 위)·오른쪽 정렬 — 스케줄·잡 메뉴 공용(Issue558)
function schMenuPlace(m,btn){
  const br=btn.getBoundingClientRect(), mr=m.getBoundingClientRect(), gap=6;
  let top=br.bottom+gap;
  if(top+mr.height>innerHeight-8) top=Math.max(8,br.top-mr.height-gap);
  m.style.left=Math.max(8,Math.min(br.right-mr.width,innerWidth-mr.width-8))+"px";   // 오른쪽 끝 열이라 오른쪽 정렬
  m.style.top=top+"px";
}
// hover-intent 진입점 — 📋 의 data-kind 로 스케줄/잡/mq 메뉴를 가른다(Issue558·565)
function idMenuOpen(btn){
  const k=btn.dataset.kind;
  (k==="job"?jobMenuOpen:k==="mq"?mqMenuOpen:schMenuOpen)(btn);
}
function schMenuOpen(btn){
  const job=btn.dataset.job, ev=btn.dataset.event, id=schId(job,ev), m=schMenuEl();
  if(!m.hidden && m.dataset.id===id) return;
  const b=((SDATA&&SDATA.bindings)||[]).find(x=>x.job===job&&x.event===ev)||{};
  const sys=b.source!=="user";
  const cmd="bash ~/.claude/hooks/schedule.sh dispatch --job "+job+(b.arg?" --arg "+b.arg:"");
  const dis=sys?' disabled title="시스템 스케줄 — data/schedule.yml 은 사람이 편집한다"':"";
  m.innerHTML=`<div class="sch-menu-head">${esc(id)}</div>`
    +`<button type="button" data-act="id">📋 <span>스케줄 ID 복사</span></button>`
    +`<button type="button" data-act="cmd">⌨️ <span>실행 명령 복사</span></button>`
    +`<button type="button" data-act="run">▶ <span>지금 실행${b.arg?" ("+esc(b.arg)+")":""}</span></button>`
    +`<button type="button" data-act="note"${dis}>✎ <span>설명 ${b.desc?"수정":"추가"}</span></button>`
    +`<button type="button" data-act="job">🧩 <span>잡 열기</span></button>`;
  m.hidden=false; m.dataset.id=id;
  schMenuPlace(m,btn);
  m.onclick=async e=>{
    const x=e.target.closest("button[data-act]"); if(!x||x.disabled) return;
    const act=x.dataset.act; schMenuClose();
    if(act==="id") copyText(id,"스케줄 ID");
    else if(act==="cmd") copyText(cmd,"실행 명령");
    else if(act==="note") bindNote(job,ev);
    else if(act==="job") jobEdit(job);
    else if(act==="run"){
      if(!confirm(`«${job}» 을 지금 실행한다${b.arg?" (인자 "+b.arg+")":""}.\n\n멈춤 상태여도 돈다.`)) return;
      sMsg(true,`${job} 실행 중…`);
      const r=await sPost({action:"run",name:job,arg:b.arg||""});
      sMsg(r.ok,r.msg); await sReload();
    }
  };
}
// ── Issue558: 잡 ID 메뉴 ─────────────────────────────────────────────────
//   ID = 잡 이름. CLI `schedule.sh dispatch --job <이름>`·큐 `job:` 필드가 그대로 쓰는 식별자다.
//   #sch-menu 한 벌을 스케줄 메뉴와 나눠 쓴다 — 동시에 둘이 열리지 않고 닫기·Esc·스크롤·hover 규약이 같다.
//   «🗓 스케줄 보기» 는 스케줄 메뉴 «🧩 잡 열기» 의 짝이다
function jobMenuOpen(btn){
  const name=btn.dataset.job, key="job:"+name, m=schMenuEl();
  if(!m.hidden && m.dataset.id===key) return;
  const j=((SDATA&&SDATA.jobs)||[]).find(x=>x.name===name)||{};
  const sys=j.source!=="user";
  const cmd="bash ~/.claude/hooks/schedule.sh dispatch --job "+name;
  const dis=sys?' disabled title="시스템 잡 — data/schedule.yml 은 사람이 편집한다"':"";
  m.innerHTML=`<div class="sch-menu-head">${esc(name)}</div>`
    +`<button type="button" data-act="id">📋 <span>잡 ID 복사</span></button>`
    +`<button type="button" data-act="cmd">⌨️ <span>실행 명령 복사</span></button>`
    +`<button type="button" data-act="run">▶ <span>지금 실행</span></button>`
    +`<button type="button" data-act="note"${dis}>✎ <span>설명 ${j.desc?"수정":"추가"}</span></button>`
    +`<button type="button" data-act="sched">🗓 <span>스케줄 보기 (${j.bindings_n||0})</span></button>`;
  m.hidden=false; m.dataset.id=key;
  schMenuPlace(m,btn);
  m.onclick=async e=>{
    const x=e.target.closest("button[data-act]"); if(!x||x.disabled) return;
    const act=x.dataset.act; schMenuClose();
    if(act==="id") copyText(name,"잡 ID");
    else if(act==="cmd") copyText(cmd,"실행 명령");
    else if(act==="note") jobNote(name);
    else if(act==="sched") showTab("s");
    else if(act==="run"){
      if(!confirm(`«${name}» 을 지금 실행한다.\n\n멈춤 상태여도 돈다.`)) return;
      await jobRun(name);
    }
  };
}
// ── Issue565: mq ID 메뉴 ─────────────────────────────────────────────────
//   ID = 큐 파일명(`YYYYMMDD-HHMMSS-SEQ`). MCP `aoa_mq_ack`·`/mq-handoff <id>`·본문 속 «리마인드 <id>» 가
//   그대로 쓰는 식별자다. #sch-menu 한 벌을 스케줄·잡 메뉴와 나눠 쓴다(닫기·Esc·스크롤·hover 규약 공유).
function mqMenuOpen(btn){
  const id=btn.dataset.id, key="mq:"+id, m=schMenuEl();
  if(!m.hidden && m.dataset.id===key) return;
  const x=(DATA||[]).find(r=>r.id===id)||{};
  m.innerHTML=`<div class="sch-menu-head">${esc(id)}</div>`
    +`<button type="button" data-act="id">📋 <span>mq ID 복사</span></button>`
    +`<button type="button" data-act="msg"${x.message?"":" disabled"}>📝 <span>내용 복사</span></button>`
    +`<button type="button" data-act="doc">📄 <span>문서로 보기</span></button>`
    +`<button type="button" data-act="link">🔗 <span>문서 링크 복사</span></button>`;
  m.hidden=false; m.dataset.id=key;
  schMenuPlace(m,btn);
  m.onclick=e=>{
    const b=e.target.closest("button[data-act]"); if(!b||b.disabled) return;
    const act=b.dataset.act; schMenuClose();
    if(act==="id") copyText(id,"mq ID");
    else if(act==="msg") copyText(String(x.message||""),"내용");
    else if(act==="doc") openView(mqDocUrl(id),"📮 "+id);   // Issue602
    else if(act==="link") copyText(new URL(mqDocUrl(id),location.href).href,"문서 링크");
  };
}
// Issue702: 묶음 행의 ⋯ — 주 버튼 밖의 처리(진행·대기로·완료·연기·취소) + 종전 📋 메뉴(ID·내용·문서)
function mqMoreOpen(btn){
  const id=btn.dataset.id, key="mqx:"+id, m=schMenuEl();
  if(!m.hidden && m.dataset.id===key){ schMenuClose(); return; }
  const x=(DATA||[]).find(r=>r.id===id)||{}, ops=moreActs(x);
  m.innerHTML=`<div class="sch-menu-head">${esc(titleOf(x).t).slice(0,60)}</div>`
    +ops.map((o,i)=>`<button type="button" data-op="${i}"${o.danger?' class="danger"':''}>${esc(o.label)}</button>`).join("")
    +`<button type="button" data-act="id">📋 <span>mq ID 복사</span></button>`
    +`<button type="button" data-act="msg"${x.message?"":" disabled"}>📝 <span>내용 복사</span></button>`
    +`<button type="button" data-act="doc">📄 <span>문서로 보기</span></button>`;
  m.hidden=false; m.dataset.id=key;
  schMenuPlace(m,btn);
  m.onclick=e=>{
    const b=e.target.closest("button"); if(!b||b.disabled) return;
    schMenuClose();
    if(b.dataset.op!=null){
      const o=ops[+b.dataset.op]; if(!o) return;
      // act()/mqOp() 는 누른 버튼의 묶음(.acts)을 잠근다 — 메뉴 버튼은 곧 사라지므로 행의 주 버튼을 넘긴다
      const row=document.querySelector(`.grow[data-id="${id}"]`), rb=(row&&row.querySelector(".gmain"))||btn;
      if(o.dec) decAct(id,o.dec,rb); else if(o.act) act(id,o.act,rb); else mqOp(id,o.op,rb);
      return;
    }
    const a=b.dataset.act;
    if(a==="id") copyText(id,"mq ID");
    else if(a==="msg") copyText(String(x.message||""),"내용");
    else if(a==="doc") openView(mqDocUrl(id),"📮 "+id);
  };
}
// Issue602-click
// 렌더된 same-origin `a[target=_blank]`(문서·결과·로그 링크)도 임베드 시 셸 탭으로. 외부 origin·수정키 클릭은 브라우저 몫.
document.addEventListener("click",function(ev){
  if(window.top===window.self||ev.defaultPrevented||ev.button||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey) return;
  const a=ev.target&&ev.target.closest&&ev.target.closest('a[target="_blank"]'); if(!a) return;
  let u; try{ u=new URL(a.getAttribute("href")||"",window.location.href); }catch(e){ return; }
  if(u.origin!==window.location.origin) return;
  ev.preventDefault();
  openView(u.pathname+u.search+u.hash,(a.textContent||"").trim()||a.getAttribute("title")||"");
});
// /Issue602-click
document.addEventListener("mousedown",e=>{
  const m=document.getElementById("sch-menu"); if(!m||m.hidden) return;
  if(e.target.closest("#sch-menu,.sid-copy")) return;
  schMenuClose();
},true);
document.addEventListener("keydown",e=>{ if(e.key==="Escape") schMenuClose(); });
addEventListener("scroll",()=>{ const m=document.getElementById("sch-menu"); if(m&&!m.hidden) schMenuClose(); },true);
const SCH_HOVER_IN=220, SCH_HOVER_OUT=260;   // hub 세션 ID 메뉴와 같은 값
let schOpenT=null, schCloseT=null;
document.addEventListener("mouseover",e=>{
  const btn=e.target.closest(".sid-copy");
  if(btn){ clearTimeout(schOpenT); clearTimeout(schCloseT); schOpenT=setTimeout(()=>idMenuOpen(btn),SCH_HOVER_IN); }
  else if(e.target.closest("#sch-menu")) clearTimeout(schCloseT);
});
document.addEventListener("mouseout",e=>{
  if(!e.target.closest(".sid-copy,#sch-menu")) return;
  const rt=e.relatedTarget;
  if(rt&&rt.closest&&rt.closest(".sid-copy,#sch-menu")) return;   // 버튼↔메뉴 브리지
  clearTimeout(schOpenT); clearTimeout(schCloseT);
  schCloseT=setTimeout(schMenuClose,SCH_HOVER_OUT);
});
async function bindDel(job,ev){
  if(!confirm(`«${job}» 의 이 시각(${ev})을 해제한다.\n\n잡은 잡 탭에 그대로 남는다.`)) return;
  const r=await sPost({action:"unbind", name:job, event:ev});
  sMsg(r.ok,r.msg); if(r.ok) await sReload();
}

// ── prj3#Issue691: 잡 탭 — 카탈로그 ──────────────────────────────────────
const KIND_ICON={job:"🧩",scar:"🤖",prompt:"💬",script:"📜",sh:"⌨️"};
const KIND_VAL={job:"ref",scar:"cmd",prompt:"text",script:"path",sh:"run"};
function stepLabel(st){
  const v=String(st[KIND_VAL[st.kind]]||"");
  if(st.kind==="prompt") return v.length>40 ? v.slice(0,40)+"…" : v;   // 긴 자연어는 칩에서 자른다(전문은 title)
  return st.kind==="script" ? v.split("/").pop() : v;
}
function stepsHtml(steps){
  return (steps||[]).map(st=>`<span class="stp k-${esc(st.kind)}" title="${esc(st.kind)}: ${esc(st[KIND_VAL[st.kind]]||"")}${st.cwd?" @ "+esc(st.cwd):""}">${KIND_ICON[st.kind]||"?"} ${esc(stepLabel(st))}</span>`).join("");
}
function queuedFor(name){ return (DATA||[]).filter(x=>x.job===name && x._bucket!=="done").length; }
function renderJobs(){
  const d=SDATA||{}; const sub=$("j-sub"); if(!sub) return;
  const keep=x=>SSYS||x.source==="user";
  const jbs=(d.jobs||[]).filter(keep);
  const nUser=(d.jobs||[]).filter(j=>j.source==="user").length, nSys=(d.jobs||[]).length-nUser;
  if(!d.ok){ sub.innerHTML='<span style="color:#c0392b">⚠️ '+esc(d.error||"수집 실패")+'</span>'; }
  else sub.innerHTML=`<span class="subl">내 잡 <b>${nUser}</b> 개`
    +` <label class="sys"><input type="checkbox" ${SSYS?"checked":""} onchange="toggleSys(this.checked)"> 시스템 잡 ${nSys} 개도 보기</label></span>`;
  const rows=jbs.map(j=>{
    const sys=j.source!=="user";
    const nq=queuedFor(j.name);
    const l=j.last;
    const last=l?`${rcPill(l.rc)}${logLink(l)} <span class="id">${fmtTs(l.ts)}</span>`:'<span class="id">—</span>';
    const meta=[j.cwd?esc(j.cwd):"", j.timeout?j.timeout+"s":"", j.lock?"lock":"",
                (j.steps||[]).length>1&&j.on_error==="continue"?"실패 무시":""].filter(Boolean).join(" · ");
    const badge=sys?'<span class="badge" title="data/schedule.yml — 사람이 편집한다">🔒 시스템</span>':"";
    // Issue554: 상태 표시(🔒 시스템·⏸ 멈춤)는 이름 줄에서 빼 «걸린 곳» 왼쪽에 둔다.
    //   멈춤은 «모든 스케줄·큐 지목이 멈춘다» 라 바로 옆 🗓·⏰ 를 수식한다
    const state=badge+(j.paused?'<span class="pill pz" title="자동 발화(스케줄·큐 지목)가 멈춤 — ▶ 실행은 돈다">⏸ 멈춤</span>':"");
    // Issue549: 잡 설명(«무엇을») 도 스케줄 탭의 ✎ 처럼 **한 번 클릭**으로 붙인다 — 폼(✎ 수정)을 열 필요가 없다.
    //   사용자 잡만. desc 없으면 «✎ 설명»(추가), 있으면 «✎»(수정). hover 노출 CSS(.mini.bnote)는 스케줄 탭과 공유
    const noteBtn=sys?"":`<button class="mini bnote" title="${j.desc?"설명 수정":"설명 추가"}" onclick="jobNote('${esc(j.name)}')">✎${j.desc?"":" 설명"}</button>`;
    // Issue554: 설명은 스케줄 탭처럼 **이름 옆**(.bdesc) — 별도 줄을 두지 않아 1열이 한 줄 짧아진다
    const desc=j.desc?`<span class="bdesc">${esc(j.desc)}</span>`:"";
    const nb=j.bindings_n||0;
    const refs=`<a class="jl" href="?tab=schedule" onclick="event.preventDefault();showTab('s')" title="걸린 스케줄">🗓 ${nb}</a>`
      +(nq?` · <a class="jl" href="/mq" onclick="event.preventDefault();showTab('q');$('kw').value='${esc(j.name)}';render()" title="큐 예약(미종결)">⏰ ${nq}</a>`:"");
    // Issue558: 잡 ID 팝업 — 스케줄 탭 📋(Issue540)과 같은 꼴. 복사·실행은 편집이 아니라 시스템 잡에도 단다
    const idBtn=`<button class="mini sid-copy" data-kind="job" data-job="${esc(j.name)}" onclick="jobMenuOpen(this)" aria-haspopup="menu" aria-label="잡 ID 메뉴">📋</button>`;
    const act=idBtn+(sys?'':`<div class="agrid">`   // Issue554: 3열 grid → 2행
      +`<button class="mini" title="지금 실행 — 멈춤이어도 돈다" onclick="jobRun('${esc(j.name)}')">▶ 실행</button>`
      +`<button class="mini" onclick="jobEdit('${esc(j.name)}')">✎ 수정</button>`
      +(j.paused?`<button class="mini" onclick="jobPause('${esc(j.name)}',false)">▶ 재개</button>`
                :`<button class="mini" title="모든 스케줄·큐 지목이 멈춘다" onclick="jobPause('${esc(j.name)}',true)">⏸ 멈춤</button>`)
      +`<button class="mini" title="큐에 1회 예약" onclick="jobQueue('${esc(j.name)}')">⏰ 예약</button>`
      +`<button class="mini" title="스케줄 걸기" onclick="showTab('s');bindForm('${esc(j.name)}')">🗓＋</button>`
      +`<button class="mini danger" onclick="jobDel('${esc(j.name)}')">✕ 삭제</button></div>`);
    // Issue554·555: 4열 — 잡(이름 줄만) | 스텝(칩 + 실행 조건 메타) | 최근 · 걸린 곳(최근 아래 줄에 상태 표시 + 🗓·⏰) | 액션
    return `<tr class="jrow${j.paused?" paused":""}">
      <td><div class="jname">${esc(j.name)}${desc}${noteBtn}</div></td>
      <td class="jsteps"><div class="jsteps-in"><div>${stepsHtml(j.steps)}</div>${meta?`<div class="jmeta">${meta}</div>`:""}</div></td>
      <td class="jlast"><div>${last}</div>${resultLink(j)?`<div>${resultLink(j)}</div>`:""}<div class="jref">${state}${refs}</div>${j.subscribe?`<div class="jsub">${subSummary(j.subscribe)}</div>`:""}</td>
      <td class="sacts">${act}</td></tr>`;
  }).join("");
  $("j-body").innerHTML=`<div class="sec">
    <div class="sech"><h2>잡 <span class="cnt">${jbs.length}</span></h2>
      <button class="mini add" onclick="jfOpen()">＋ 새 잡</button></div>
    <div id="j-msg"></div><div id="j-form"></div>
    ${jbs.length?`<table class="jobs"><thead><tr><th>잡</th><th>스텝</th><th>최근 · 걸린 곳</th><th></th></tr></thead><tbody>${rows}</tbody></table>`
      :'<div class="empty"><p><b>아직 만든 잡이 없다.</b></p><p>＋ 새 잡 에서 하고 싶은 일을 문장으로 적으면 후보를 제안한다. 스텝을 직접 짜도 된다.</p></div>'}
    <p class="hint" style="margin-top:.4rem">🧩 잡 · 🤖 커맨드 · 💬 프롬프트(둘 다 claude -p) · 📜 스크립트 · ⌨️ 셸 — 잡은 시각을 모른다. 🗓 스케줄 탭·⏰ 큐 예약이 이름으로 지목한다 · ⏸ 는 자동 발화만 막고 ▶ 실행은 돈다</p>
  </div>`;
  paintMsg("j-msg");
}
function jobEdit(name){
  const j=(SDATA&&SDATA.jobs||[]).find(x=>x.name===name);
  if(!j){ showTab("j"); jMsg(false,"잡을 찾을 수 없다: "+name); return; }
  if(j.source!=="user"){ showTab("j"); jMsg(false,"시스템 잡은 화면에서 바꾸지 않는다: "+name); return; }
  showTab("j"); jfOpen(j);
}
async function jobDel(name){
  if(!confirm(`잡 «${name}» 을 지운다.\n\n걸린 스케줄과 그 잡만 쓰던 launchd 등재도 함께 정리된다.`)) return;
  const r=await sPost({action:"remove",name:name});
  jMsg(r.ok,r.msg); if(r.ok) await sReload();
}
async function jobRun(name){
  jMsg(true,`${name} 실행 중…`);
  const r=await sPost({action:"run",name:name});
  jMsg(r.ok,r.msg); await sReload();
}
async function jobPause(name,on){
  const r=await sPost({action:on?"pause":"resume",name:name});
  jMsg(r.ok,r.msg); if(r.ok) await sReload();
}
// Issue549: 설명만 바꾼다. job-edit 는 prj3 _build_job 이 **기존 잡 위에 덮는** 경로라 steps·cwd·timeout 을
//   싣지 않아도 보존되고, 빈 desc 는 지운다(--desc ""). 스케줄 탭 bindNote 와 같은 규약 — 한 줄·200자·비우면 삭제
async function jobNote(name){
  const cur=((SDATA&&SDATA.jobs)||[]).find(j=>j.name===name&&j.source==="user")||{};
  const v=prompt(`잡 «${name}» 설명 (한 줄 · 비우면 지운다)`, cur.desc||"");
  if(v===null) return;
  const desc=v.trim();
  if(desc.length>200){ jMsg(false,"설명은 한 줄 200자 이내다"); return; }
  const r=await sPost({action:"job-edit", name:name, desc:desc});
  jMsg(r.ok,r.msg); if(r.ok) await sReload();
}
async function jobQueue(name){
  const t=new Date(Date.now()+86400000), p=n=>String(n).padStart(2,"0");
  const def=`${t.getFullYear()}-${p(t.getMonth()+1)}-${p(t.getDate())}T09:00`;
  const due=prompt(`«${name}» 을 큐에 1회 예약한다.\n\n시각 — YYYY-MM-DDTHH:MM · YYYY-MM-DD(09:00) · +Nd`, def);
  if(!due) return;
  const j=(SDATA.jobs||[]).find(x=>x.name===name)||{};
  const usesArg=JSON.stringify(j.steps||[]).includes("{arg}");
  const arg=usesArg?(prompt("이 잡은 {arg} 를 쓴다 — 넘길 값(비워도 된다)","")||""):"";
  const r=await sPost({action:"enqueue",name:name,due:due.trim(),arg:arg});
  jMsg(r.ok,r.msg); if(r.ok){ await load(); renderJobs(); }
}

// ── 새 잡 폼 — ① 프롬프트 → 후보 ② 스텝 편집기 ③ 저장 ─────────────────
//   LLM 은 초안만 쓴다. 저장은 사람이 누른다. 후보의 invalid(없는 커맨드·경로)는 저장을 잠근다
let JF=null, CAT=null;
async function catLoad(){
  if(CAT) return CAT;
  try{ const r=await fetch("/job-catalog",{cache:"no-store"}); CAT=await r.json(); }
  catch(e){ CAT={ok:false,error:e.message}; }
  return CAT;
}
function toStepRow(st){
  return {kind:st.kind||"sh", val:st[KIND_VAL[st.kind]||"run"]||"", cwd:st.cwd||"",
          arg:st.kind==="job"?(st.arg||""):st.kind==="script"?(st.args||""):""};
}
function jfHostEl(){ return $((JF&&JF.host)||"j-form"); }
function jfMsg(ok,m){ (JF&&JF.host==="s-newjob"?sMsg:jMsg)(ok,m); }
async function jfOpen(j,host){
  await catLoad();
  JF={host:host||"j-form", mode:j?"edit":"new", name:j?j.name:"", desc:j&&j.desc||"", timeout:j&&j.timeout||"",
      on_error:j&&j.on_error||"stop", cwd:j&&j.cwd||"",
      steps:(j&&j.steps||[]).map(toStepRow), cands:[], sel:-1, lock:[], fallback:null, hints:[], busy:false, when:"",
      sub:j?subFromStatus(j.subscribe):subNew()};
  if(!JF.steps.length) JF.steps.push({kind:"scar",val:"",cwd:"",arg:""});
  jfDraw();
}
function jfOpts(){
  const c=CAT||{};
  const dl=(id,arr,key)=>`<datalist id="${id}">${(arr||[]).map(x=>`<option value="${esc(x[key])}">${esc(x.desc||"")}</option>`).join("")}</datalist>`;
  return dl("dl-scar",[...(c.commands||[]),...(c.skills||[])],"name")+dl("dl-job",c.jobs,"name")+dl("dl-script",c.scripts,"path");
}
function cwdSelect(i,cur){
  const ps=(CAT&&CAT.projects)||[];
  const home="~/.claude";
  let o=`<option value="">${home} (기본)</option>`;
  let hit=!cur;
  for(const p of ps){ const on=(p.path===cur); if(on) hit=true;
    o+=`<option value="${esc(p.path)}" ${on?"selected":""}>prj${esc(p.id)} ${esc(p.name)}</option>`; }
  if(!hit) o+=`<option value="${esc(cur)}" selected>${esc(cur)}</option>`;
  return `<select title="작업폴더" onchange="JF.steps[${i}].cwd=this.value;jfTouch()" style="max-width:13rem">${o}</select>`;
}
function stepRowsHtml(){
  const PH={job:"기존 잡 이름",scar:"/커맨드",prompt:"claude 에게 시킬 일 (자연어) — ex) 오늘 커밋을 요약해 Issue.md 에 메모",script:"경로 (~/.claude 기준 상대 가능)",sh:"셸 한 줄"};
  const XP={job:"arg(선택)",script:"인자(선택)"};
  return JF.steps.map((st,i)=>`<div class="stepr"><span class="sn">${i+1}</span>
    <select onchange="JF.steps[${i}].kind=this.value;jfTouch();jfDraw()">${["scar","prompt","script","job","sh"].map(k=>
      `<option value="${k}" ${st.kind===k?"selected":""}>${KIND_ICON[k]} ${k}</option>`).join("")}</select>
    ${st.kind==="prompt"
      ? `<textarea rows="2" placeholder="${PH.prompt}" style="width:24rem;min-height:2.6rem" oninput="JF.steps[${i}].val=this.value;jfTouch()">${esc(st.val)}</textarea>`
      : `<input value="${esc(st.val)}" ${st.kind!=="sh"?`list="dl-${st.kind}"`:""} placeholder="${PH[st.kind]}" spellcheck="false"
      class="mono" style="width:17rem" oninput="JF.steps[${i}].val=this.value;jfTouch()">`}
    ${XP[st.kind]?`<input value="${esc(st.arg)}" placeholder="${XP[st.kind]}" style="width:8rem" oninput="JF.steps[${i}].arg=this.value">`:""}
    ${(st.kind==="scar"||st.kind==="prompt")?cwdSelect(i,st.cwd):""}
    <button class="mini" ${i?"":"disabled"} onclick="jfMove(${i},-1)">↑</button>
    <button class="mini" ${i<JF.steps.length-1?"":"disabled"} onclick="jfMove(${i},1)">↓</button>
    <button class="mini danger" onclick="JF.steps.splice(${i},1);jfTouch();jfDraw()">✕</button></div>`).join("");
}
function jfMove(i,d){ const s=JF.steps, t=s[i]; s[i]=s[i+d]; s[i+d]=t; jfTouch(); jfDraw(); }
function jfTouch(){ if(JF.lock.length){ JF.lock=[]; const b=$("jf-save"); if(b){ b.disabled=false; b.title=""; } const w=$("jf-lock"); if(w) w.innerHTML=""; } }
function candsHtml(){
  let h="";
  if(JF.fallback) h+=`<div class="banner bad">⚠️ 제안 실패 → 키워드 폴백 (${esc(JF.fallback)}) — 아래 후보를 눌러 스텝으로 더한다</div>`
    +`<div>${JF.hints.map((x,i)=>`<span class="hintchip"><button class="mini" title="${esc(x.desc||"")}" onclick="jfHint(${i})">${KIND_ICON[x.kind]} ${esc(x[KIND_VAL[x.kind]])}</button></span>`).join("")||'<span class="hint">맞는 항목이 없다</span>'}</div>`;
  if(JF.cands.length) h+=`<div class="cands">${JF.cands.map((c,i)=>`<div class="cand${JF.sel===i?" sel":""}${c.invalid.length?" inv":""}" onclick="jfPick(${i})">
      <div class="cn"><input type="radio" ${JF.sel===i?"checked":""}> ${esc(c.name)}${c.when?` <span class="chip">${esc(c.when)}</span>`:""}</div>
      <div class="cd">${esc(c.desc)}</div><div>${stepsHtml(c.steps)}</div>
      ${c.invalid.length?`<div class="ci">⚠️ ${c.invalid.map(esc).join(" · ")}</div>`:""}
      ${reuseBtn(c)}</div>`).join("")}</div>`;
  return h;
}
// 스케줄 폼 안에서 후보가 «기존 잡 하나를 부르는 잡» 이면, 새로 만들 이유가 없다 — 그 잡을 바로 고르게 한다
//   (LLM 이 기존 잡과 같은 이름·자기참조를 내 저장이 잠기는 경우가 실측됐다 — 2026.09.26)
function reuseBtn(c){
  if(!JF||JF.host!=="s-newjob") return "";
  const us=new Set((SDATA&&SDATA.jobs||[]).filter(j=>j.source==="user").map(j=>j.name));
  const st=(c.steps||[]);
  const ref = st.length===1&&st[0].kind==="job"&&us.has(st[0].ref) ? st[0].ref : (us.has(c.name)?c.name:null);
  return ref ? `<div style="margin-top:.3rem"><button class="mini add" onclick="event.stopPropagation();useExisting('${esc(ref)}')">기존 잡 «${esc(ref)}» 으로 걸기</button></div>` : "";
}
function useExisting(ref){
  JF=null; const h=$("s-newjob"); if(h) h.innerHTML="";
  const b=$("b-job"); if(b) b.value=ref;
  sMsg(true,`기존 잡 «${ref}» 을 골랐다 — 시각을 넣고 «걸기»`);
}
function jfDraw(){
  const t=(v)=>esc(v==null?"":String(v));
  const edit=JF.mode==="edit";
  const hostEl=jfHostEl(); if(!hostEl) return;
  hostEl.innerHTML=`<div class="form">${jfOpts()}
    <div class="ftitle">${edit?`잡 수정 — <b>${t(JF.name)}</b>`:"새 잡"}</div>
    ${edit?"":`<div class="frow top"><label>① 하고 싶은 일</label><span style="flex:1;display:flex;gap:.4rem;align-items:flex-start">
      <textarea id="jf-prompt" placeholder="ex) 매일 밤 디스크 용량 보고하고 서버 상태도 확인">${t(JF.prompt||"")}</textarea>
      <button class="mini add" id="jf-sug" onclick="jfSuggest()" ${JF.busy?"disabled":""}>${JF.busy?"제안 중…":"후보 제안"}</button></span></div>
      <div class="frow top"><label></label><span style="flex:1" id="jf-cands">${candsHtml()}</span></div>`}
    <div class="frow"><label>${edit?"":"② "}이름</label><input id="jf-name" value="${t(JF.name)}" ${edit?"readonly":""} placeholder="nightly-check" spellcheck="false" oninput="JF.name=this.value"></div>
    <div class="frow"><label>설명</label><input id="jf-desc" value="${t(JF.desc)}" placeholder="한 줄 설명" oninput="JF.desc=this.value"></div>
    <div class="frow top"><label>스텝</label><span style="flex:1"><div id="jf-steps">${stepRowsHtml()}</div>
      <button class="mini" onclick="JF.steps.push({kind:'scar',val:'',cwd:'',arg:''});jfDraw()">＋ 스텝</button>
      <span class="hint" style="margin-left:.4rem">위에서부터 순서대로 돈다</span></span></div>
    <div class="frow"><label>옵션</label><span class="fopts">
      <input value="${t(JF.cwd)}" placeholder="작업폴더 — script·sh 기본 (비우면 ~/.claude)" class="mono" oninput="JF.cwd=this.value">
      <input value="${t(JF.timeout)}" placeholder="전체 타임아웃(초)" style="width:9rem" oninput="JF.timeout=this.value">
      <select onchange="JF.on_error=this.value"><option value="stop" ${JF.on_error!=="continue"?"selected":""}>실패 시 멈춤</option>
        <option value="continue" ${JF.on_error==="continue"?"selected":""}>실패해도 계속</option></select></span></div>
    <div class="frow top"><label>받는 곳</label><span style="flex:1">${subRowsHtml()}</span></div>
    <div class="frow fact"><label></label><span>
      <button class="mini add" id="jf-save" onclick="jfSave()" ${JF.lock.length?`disabled title="후보에 없는 커맨드·경로가 있다 — 스텝을 고치면 풀린다"`:""}>${edit?"저장":"③ 저장"}</button>
      <button class="mini" onclick="jfCancel()">취소</button>
      <span id="jf-lock">${JF.lock.length?`<span class="hint" style="color:#c0392b">⚠️ 저장 잠금 — ${JF.lock.map(esc).join(" · ")}</span>`:""}</span></span></div></div>`;
}
async function jfSuggest(){
  const pr=($("jf-prompt").value||"").trim(); if(!pr){ jfMsg(false,"하고 싶은 일을 적는다"); return; }
  JF.prompt=pr; JF.busy=true; jfDraw();
  let d={};
  try{ const r=await fetch("/job-suggest",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({prompt:pr})});
       d=await r.json(); }catch(e){ d={ok:false,error:e.message}; }
  JF.busy=false;
  if(d.ok===false){ JF.fallback=d.error||"제안 실패"; JF.hints=[]; JF.cands=[]; }
  else { JF.fallback=d.fallback?(d.reason||"LLM 실패"):null; JF.hints=d.step_hints||[]; JF.cands=d.candidates||[]; }
  JF.sel=-1; jfDraw();
  if(JF.cands.length===1) jfPick(0);
}
function jfPick(i){
  const c=JF.cands[i]; JF.sel=i;
  JF.name=c.name; JF.desc=c.desc; JF.when=c.when||"";
  JF.steps=(c.steps||[]).map(toStepRow);
  JF.lock=[...(c.invalid||[])];
  jfDraw();
}
function jfHint(i){
  const h=JF.hints[i];
  const blank=JF.steps.length===1&&!JF.steps[0].val;
  if(blank) JF.steps=[];
  JF.steps.push(toStepRow(h)); jfDraw();
}
async function jfSave(){
  if(JF.lock.length) return;
  const steps=JF.steps.filter(st=>String(st.val).trim()).map(st=>{
    const o={kind:st.kind}; o[KIND_VAL[st.kind]]=String(st.val).trim();
    if((st.kind==="scar"||st.kind==="prompt")&&st.cwd) o.cwd=st.cwd;
    if(st.kind==="job"&&st.arg) o.arg=st.arg;
    if(st.kind==="script"&&st.arg) o.args=st.arg;
    return o;
  });
  if(!steps.length){ jfMsg(false,"스텝이 비었다"); return; }
  const p={action:JF.mode==="edit"?"job-edit":"job-add", name:String(JF.name).trim(),
           desc:JF.desc, timeout:String(JF.timeout||"").trim(), cwd:String(JF.cwd||"").trim()};
  // 셸 한 줄짜리는 종전 `run:` 형태로 저장한다 — 한 잡의 정본을 굳이 바꾸지 않는다
  if(steps.length===1&&steps[0].kind==="sh") p.run=steps[0].run;
  else { p.steps=steps; p.on_error=JF.on_error; }
  // Issue704: 받는 곳은 **손댄 경우에만** 싣는다 — 손대지 않은 저장이 선언을 지우거나 덮지 않게
  if(JF.sub&&JF.sub.dirty){ const sp=subPayload(JF.sub); if(!sp.ok){ jfMsg(false,sp.err); return; } p.subscribe=sp.val; }
  const r=await sPost(p);
  const when=JF.when, host=JF.host, nm=p.name;
  if(host==="s-newjob"){
    // 스케줄 폼 안에서 만든 잡 — 저장되면 그 잡을 고른 채 시각 행을 살려 폼을 다시 연다
    sMsg(r.ok, r.msg+(r.ok&&when?` — 제안 시각 «${when}» 을 아래 시각 행에 넣고 «걸기»`:""));
    if(r.ok){ JF=null; await sReload(); bindForm(nm,true); }
    return;
  }
  jMsg(r.ok, r.msg+(r.ok&&when?` — 제안 시각 «${when}» 은 🗓＋ 로 건다`:""));
  if(r.ok){ $("j-form").innerHTML=""; JF=null; await sReload(); }
}
// ── Issue704: 받는 곳 — prj3 `subscribe:` 선언(설계 ~/.claude/_doc_arch/schedule-arch/05-subscribe.md) ──
//   읽기는 status --json 의 `jobs[].subscribe`(prj3 subscribers_of 판정 그대로) · 쓰기는 job-add|job-edit 의
//   `subscribe` → schedule.sh user --subscribe-json. 이벤트·채널 검증은 prj3 가 한다(틀리면 사유가 그대로 뜬다)
const SUB_N_DEF=3;      // prj3 failwatch 전역 기본 — 요약에서 기본값은 적지 않는다
function chLabel(t){
  t=String(t||"");
  if(t==="mq-alert") return "mq 알림";
  if(t==="discord") return "Discord";
  if(t==="session:default") return "기본 세션";
  if(t.startsWith("session:")) return t.slice(8)+" 세션";
  if(t.startsWith("bot:")) return "봇 "+t.slice(4);
  if(t.startsWith("digest:")) return "digest «"+t.slice(7)+"»";
  return t;
}
const chList=a=>(a||[]).map(chLabel).join(", ");
function subSummary(s){
  if(!s) return "";
  if(!s.declared) return `<span class="pill nosub" title="subscribe 미선언 — 종전 동작(연속 실패 ${SUB_N_DEF}회 → mq 알림)만 적용 중이다. ✎ 수정 의 «받는 곳» 에서 선언한다">🔕 구독 미선언</span>`;
  if(s.none) return `<span title="subscribe: none — 명시적 무통지">🔇 무통지</span>`;
  const e=s.events||{}, f=e.fail||{}, p=[];
  p.push((f.to||[]).length?`실패${f.n&&f.n!==SUB_N_DEF?" "+f.n+"회":""} → ${chList(f.to)}`:"실패 무통지");
  if((e.success&&e.success.to||[]).length) p.push("성공 → "+chList(e.success.to));
  if((e.result&&e.result.to||[]).length) p.push("결과 → "+chList(e.result.to));
  if((e.stale&&e.stale.to||[]).length) p.push(`${e.stale.after} 정체 → ${chList(e.stale.to)}`);
  return `<span title="받는 곳 — prj3 subscribe 선언">📣 ${esc(p.join(" · "))}</span>`;
}
function subNew(){      // 새 잡은 «실패 → mq 알림» 선언을 기본으로 싣는다 — 미선언 경고를 새로 만들지 않는다
  return {mode:"declared", dirty:true,
          ev:{fail:{n:"",to:"mq-alert"}, success:{to:""}, result:{to:""}, stale:{after:"",to:""}}};
}
function subFromStatus(s){
  const S=subNew(); S.dirty=false;
  if(!s||!s.declared){ S.mode="undeclared"; return S; }
  if(s.none){ S.mode="none"; return S; }
  const e=s.events||{}, L=a=>(a||[]).join(", "), f=e.fail||{};
  S.ev.fail={n:f.n&&f.n!==SUB_N_DEF?String(f.n):"", to:L(f.to)};
  S.ev.success={to:L(e.success&&e.success.to)};
  S.ev.result={to:L(e.result&&e.result.to)};
  S.ev.stale={after:(e.stale&&e.stale.after)||"", to:L(e.stale&&e.stale.to)};
  return S;
}
function subPayload(S){
  if(S.mode==="none") return {ok:true, val:"none"};
  if(S.mode==="undeclared") return {ok:true, val:""};
  const sp=v=>String(v||"").split(/[,\s]+/).map(x=>x.trim()).filter(Boolean);
  const e=S.ev, o={};
  const ft=sp(e.fail.to);
  if(ft.length){
    const n=String(e.fail.n||"").trim();
    if(n&&!/^[1-9][0-9]*$/.test(n)) return {ok:false, err:"실패 횟수(n)는 1 이상의 정수다: "+n};
    o.fail=n?{n:+n,to:ft}:ft;
  }
  for(const k of ["success","result"]){ const t=sp(e[k].to); if(t.length) o[k]=t; }
  const st=sp(e.stale.to);
  if(st.length){
    const a=String(e.stale.after||"").trim();
    if(!/^[1-9][0-9]*[dh]$/.test(a)) return {ok:false, err:"정체(stale)에는 after 가 필요하다 — 8d·12h 처럼 단위까지"};
    o.stale={after:a,to:st};
  }
  if(!Object.keys(o).length) return {ok:false, err:"선언하려면 이벤트를 하나 이상 채운다 — 아무도 안 받게 하려면 «무통지»"};
  return {ok:true, val:o};
}
function jfSubSet(path,v){
  const S=JF.sub, [a,b]=path.split(".");
  if(b) S.ev[a][b]=v; else S[a]=v;
  S.dirty=true;
}
function subRowsHtml(){
  const S=JF.sub, t=v=>esc(v==null?"":String(v));
  const modes=[["declared","선언 — 아래 이벤트만 받는다"],["none","무통지 — 아무도 받지 않는다"],
               ["undeclared",`미선언 — 종전 동작(연속 실패 ${SUB_N_DEF}회 → mq 알림) + 경고`]];
  const sel=`<select onchange="jfSubSet('mode',this.value);jfDraw()">`
    +modes.map(([v,l])=>`<option value="${v}" ${S.mode===v?"selected":""}>${l}</option>`).join("")+`</select>`;
  if(S.mode!=="declared") return sel;
  const ch=k=>`<input class="mono" list="dl-subch" value="${t(S.ev[k].to)}" placeholder="채널 — 쉼표 구분" spellcheck="false" style="width:16rem" oninput="jfSubSet('${k}.to',this.value)">`;
  return sel
    +`<datalist id="dl-subch">${["mq-alert","discord","session:prj","bot:","digest:"].map(x=>`<option value="${x}">`).join("")}</datalist>`
    +`<div class="subr"><span class="subk">실패</span>${ch("fail")}<input value="${t(S.ev.fail.n)}" placeholder="연속 n회 (기본 ${SUB_N_DEF})" style="width:9rem" oninput="jfSubSet('fail.n',this.value)"></div>`
    +`<div class="subr"><span class="subk">성공</span>${ch("success")}</div>`
    +`<div class="subr"><span class="subk">결과</span>${ch("result")}<span class="hint">새 결과 파일 — 잡에 result: 가 있어야 한다</span></div>`
    +`<div class="subr"><span class="subk">정체</span>${ch("stale")}<input value="${t(S.ev.stale.after)}" placeholder="after — 8d·12h" style="width:8rem" oninput="jfSubSet('stale.after',this.value)"></div>`
    +`<div class="hint" style="margin-top:.25rem">채널: mq-alert(mq 알림) · discord · session:prj&lt;N&gt; · bot:&lt;id&gt; · digest:&lt;절&gt; — 비운 이벤트는 받지 않는다(실패를 비우면 실패도 통지 안 함). 검증은 prj3 가 한다</div>`;
}
function jfCancel(){
  const host=JF&&JF.host; JF=null;
  if(host==="s-newjob"){ const h=$("s-newjob"); if(h) h.innerHTML=""; const b=$("b-job"); if(b&&b.value===NEWJOB&&b.options.length>1){ b.selectedIndex=0; } }
  else $("j-form").innerHTML="";
}
// ── Issue726: 📡 구독 탭 — aoa-mq 토픽 발행·구독 등록부(prj3#Issue1287) ────────────────
// 판정(검증·감사·허가·후행)은 전부 엔진(aoa-topic.py) 소관이다. 화면은 /topics-data(엔진 JSON 그대로)를 그리고,
// 쓰기는 /topics-write 가 엔진 CLI 에 넘긴다. hub 에서 쓰는 등급은 log·notify 뿐 — act·dispatch 는 승인 기록이 필요해
// 서버가 «터미널에서 사람이 칠 명령» 을 돌려준다(hub 경유 자기 승인 세탁 차단).
async function loadTopics(){
  try{ const r=await fetch("/topics-data",{cache:"no-store"}); TDATA=await r.json(); }
  catch(e){ TDATA={ok:false,error:"수집 실패: "+e.message,topics:[],subscriptions:[],findings:[],prj_edges:{edges:[],outside:[]}}; }
  renderTopics();
}
async function tReload(){ await loadTopics(); }
async function tPost(payload){
  const r=await fetch("/topics-write",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  let j={}; try{ j=await r.json(); }catch(e){ j={msg:"응답 파싱 실패"}; }
  return {ok:r.ok&&j.ok!==false, msg:j.msg||j.error||("HTTP "+r.status), cli:j.cli||"", warn:j.warn||""};
}
function tMsg(ok,text,cli){
  const h=$("t-msg"); if(!h) return;
  h.innerHTML=`<div class="banner ${ok?"good":"bad"}">${esc(text)}${cli?`<br><code class="mono" style="user-select:all">${esc(cli)}</code>`:""}</div>`;
}
const TGRADE_KO={log:"기록",notify:"알림",act:"할 일",dispatch:"배분"};
function renderTopics(){
  const D=TDATA||{}, sub=$("t-sub"), body=$("t-body");
  const topics=D.topics||[], subs=D.subscriptions||[], fs=D.findings||[], pe=D.prj_edges||{edges:[],outside:[]};
  if(!D.ok){
    sub.innerHTML=`엔진 <span class="mono">${esc(D.engine||"aoa-topic.py")}</span>`;
    body.innerHTML=`<div class="banner bad">구독 등록부를 읽지 못했다 — ${esc(D.error||"사유 없음")}</div>`;
    return;
  }
  sub.innerHTML=`토픽 ${topics.length} · 구독 ${subs.length} · prj 간 선 ${(pe.edges||[]).length}`
    +` <span class="subr">엔진 <span class="mono">${esc(D.engine||"")}</span></span>`;
  const out=[];
  if(D.empty) out.push(`<div class="banner warn">등록부 없음 또는 비어 있음 — 토픽은 터미널에서 <code class="mono">aoa-topic.py topic-add</code> 로 등록한다</div>`);
  const ne=fs.filter(f=>f.level==="error").length;
  if(!fs.length) out.push(`<div class="banner good">✅ 감사(check) 이상 없음</div>`);
  else{
    out.push(`<div class="banner ${ne?"bad":"warn"}">🔎 감사(check) 지적 ${fs.length}건 — 오류 ${ne} · 경고 ${fs.length-ne}${D.check_rc===1?" (check rc=1)":""}</div>`);
    out.push(`<ul class="tf">`+fs.map(f=>`<li>${f.level==="error"?"❌":"⚠️"} <b class="mono">${esc(f.kind)}</b> <span class="mono">${esc(f.target)}</span> — ${esc(f.msg)}</li>`).join("")+`</ul>`);
  }
  const cnt={}; for(const s of subs) cnt[s.topic]=(cnt[s.topic]||0)+1;
  out.push(`<h3>토픽</h3><table><thead><tr><th>토픽</th><th>소유·발행</th><th>등급 기본 → 상한</th><th>상태</th><th>구독</th><th>설명</th></tr></thead><tbody>`
    +topics.map(t=>`<tr><td class="mono">${esc(t.name)}</td><td>${esc(t.owner)} · ${esc(t.publisher)}</td>`
      +`<td>${esc(t.default_grade)} → ${esc(t.max_grade)}</td><td>${esc(t.status)}</td>`
      +`<td>${cnt[t.name]||0}${t.implicit?` + 암묵(${esc(t.implicit)})`:""}${t.derived_from?` · 파생 ← ${esc(t.derived_from)}`:""}</td>`
      +`<td>${esc(t.desc)}</td></tr>`).join("")
    +(topics.length?"":`<tr><td colspan="6" class="hint">토픽 없음</td></tr>`)+`</tbody></table>`);
  out.push(`<h3>구독</h3><table><thead><tr><th>id</th><th>토픽</th><th>채널</th><th>등급</th><th>소유</th><th>재확인</th><th>메모</th><th></th></tr></thead><tbody>`
    +subs.map(s=>`<tr><td class="mono">${esc(s.id)}</td><td class="mono">${esc(s.topic)}</td><td class="mono">${esc(s.channel)}</td>`
      +`<td>${esc(s.grade)}</td><td>${esc(s.owner)}${s.registered_by&&s.registered_by!=="human"?`<div class="hint">등록 ${esc(s.registered_by)}</div>`:""}</td>`
      +`<td>${esc(s.review_by)}</td><td>${esc(s.note||"")}${s.approved_by?`<div class="hint">승인 ${esc(s.approved_by)}</div>`:""}</td>`
      +`<td><button class="mini danger" title="구독 해지" onclick="tUnsub('${esc(s.id)}')">해지</button></td></tr>`).join("")
    +(subs.length?"":`<tr><td colspan="8" class="hint">명시 구독 없음 — 암묵 구독(depends·origin)은 등록 없이 동작한다</td></tr>`)+`</tbody></table>`);
  const ed=pe.edges||[], od=pe.outside||[];
  if(ed.length||od.length){
    out.push(`<h3>prj 간 구독</h3><ul class="tf">`
      +ed.map(e=>`<li>prj${esc(e.from)} → prj${esc(e.to)} <span class="mono">${esc(e.topic)}</span> [${esc(e.grade)}]</li>`).join("")
      +od.map(o=>`<li class="hint"><span class="mono">${esc(o.topic)}</span> → <span class="mono">${esc(o.channel)}</span> — ${esc(o.reason)}</li>`).join("")
      +`</ul>`);
  }
  const wg=D.write_grades||["log","notify"];
  const gopt=["log","notify","act","dispatch"].map(g=>`<option value="${g}">${g} — ${TGRADE_KO[g]}${wg.includes(g)?"":" (터미널 전용)"}</option>`).join("");
  out.push(`<h3>＋ 구독 추가</h3><div class="form">`
    +`<div class="frow"><label>토픽</label><select id="t-f-topic">${topics.map(t=>`<option value="${esc(t.name)}">${esc(t.name)}</option>`).join("")}</select></div>`
    +`<div class="frow"><label>채널</label><input id="t-f-channel" class="mono" placeholder="session:prj<N> · bot:<id> · log" spellcheck="false"></div>`
    +`<div class="frow"><label>소유</label><input id="t-f-owner" class="mono" placeholder="prj<N> · bot:<id> · human" spellcheck="false"></div>`
    +`<div class="frow"><label>등급</label><select id="t-f-grade">${gopt}</select></div>`
    +`<div class="frow"><label>메모</label><input id="t-f-note" placeholder="선택 — 한 줄"></div>`
    +`<div class="frow"><label></label><button class="mini add" onclick="tAdd()">구독 추가</button>`
    +`<span class="hint">검증은 엔진이 한다(토픽 상한·채널 prj 등록) · act·dispatch 는 승인 기록이 필요해 터미널 명령을 보여 준다</span></div></div>`);
  body.innerHTML=out.join("");
}
async function tAdd(){
  const v=id=>String(($(id)||{}).value||"").trim();
  const p={action:"subscribe", topic:v("t-f-topic"), channel:v("t-f-channel"), owner:v("t-f-owner"), grade:v("t-f-grade"), note:v("t-f-note")};
  const r=await tPost(p);
  tMsg(r.ok, r.msg+(r.warn?"\n"+r.warn:""), r.cli);
  if(r.ok) await tReload();
}
async function tUnsub(id){
  if(!confirm("구독 해지: "+id+" ?")) return;
  const r=await tPost({action:"unsubscribe", sub_id:id, reason:"hub 구독 탭에서 해지"});
  tMsg(r.ok, r.msg);
  if(r.ok) await tReload();
}
</script></body></html>"""


_MQ_PAGE_HTML = _MQ_PAGE_HTML.replace("<!--HUB_NAV-->", md_shell.hub_nav("mq"))   # Issue616_4
