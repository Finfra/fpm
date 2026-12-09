/* fbot-map 화면 (prj1#Issue663_11_4) — v2 계약(/fbot-map.json?v=2 · /fbot-map/{bot,flow}/{id}.json · ledger.json · org.json)만 읽는다.
 *
 * 구조: 렌더 함수는 «데이터 → HTML 문자열» 순수 함수(DOM 무접촉, node vm 에서 테스트) · makeApi 는 ETag/304 · boot 만 DOM 을 만진다.
 * 원칙(정보 설계 R1~R10): 한 구획 = 한 질문 · 상태는 색+모양+글자 · 같은 원인은 묶음 · 말줄임엔 title · 빈 구획을 숨기지 않음.
 * 서버가 판정한 값(kind·actions·overdue_s·visible)을 화면이 다시 추론하지 않는다 — 한글 상태명도 labels 에서만 가져온다(R2).
 * v1 필드(cascade·jobs·dispatch·icon_uri …)는 읽지 않는다(정적 테스트가 잡는다). */
(function (root) {
  'use strict';

  var MY_TURN_LIMIT = 4, FEED_LIMIT = 12, BASE = '/fbot-map';
  var VIEWS = ['now', 'flow', 'org', 'ledger'];
  var VIEW_NAME = { now: '지금', flow: '흐름', org: '조직', ledger: '원장', review: '리뷰' };
  var VIEW_ASK = { now: '사람이 정할 것 · 막힌 것 · 일하는 봇', flow: '이 일이 어디까지 갔나', org: '팀별 자리·공석·활성', ledger: '지난 일 찾기', review: '격리 배분 결과 · 승인 전 마지막 확인' };
  var TAB_ALIAS = { board: 'now', map: 'flow', org: 'org', roster: 'ledger' };       // 구 4탭 쿼리 호환
  var ID_RE = /^[A-Za-z0-9_.:\-]{1,160}$/, PRJ_RE = /^[A-Za-z0-9]{1,8}$/;
  var KNOWN_ROLE = { chief: 1, lead: 1, developer: 1, qa: 1, architect: 1, release: 1, advisor: 1 };
  // 상태 → 칩 색 클래스·모양(색만으로 구분하지 않는다, WCAG 1.4.1). 글자는 labels 에서.
  var BOT_STATE = { working: ['working', '●'], waiting_input: ['waiting', '◐'], waiting_child: ['child', '◑'], checkin: ['waiting', '◔'], checkout: ['off', '○'] };
  var DISPATCH = { open: ['working', '●'], blocked: ['blocked', '▲'], deferred: ['waiting', '⏸'], done: ['done', '✓'], cancelled: ['off', '✕'], reaped: ['off', '⌇'], logged: ['off', '▪'] };
  var PHASES = ['dispatched', 'received', 'working', 'reported', 'closed'];
  var PHASE_NAME = ['배분', '수령', '진행', '보고', '종결'];
  var HIDE_NOTE = '시스템 이벤트(출근 권한·몸체 열림/닫힘·기상)';

  // ── 공용 ────────────────────────────────────────────────────────────────
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function num(n) { return String(Math.round(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }
  function lab(labels, group, key) {
    var g = labels && labels[group];
    return (g && g[key] != null) ? g[key] : (key == null ? '' : String(key));       // 라벨 누락은 코드 그대로 드러냄(조용히 지우지 않음)
  }
  function fmtAgo(ts, now) {
    var d = Math.max(0, Math.floor((now || 0) - (ts || 0)));
    if (!ts) return '';
    if (d < 60) return d + '초 전';
    if (d < 3600) return Math.floor(d / 60) + '분 전';
    if (d < 48 * 3600) return Math.floor(d / 3600) + '시간 전';
    return Math.floor(d / 86400) + '일 전';
  }
  function fmtDue(overdueS) {
    var s = Number(overdueS) || 0;
    if (s <= 0) return '기한 내';
    if (s >= 86400) return 'D+' + Math.floor(s / 86400);
    return Math.max(1, Math.floor(s / 3600)) + '시간 지남';
  }
  function fmtClock(ts) {
    var d = new Date((ts || 0) * 1000), p = function (n) { return (n < 10 ? '0' : '') + n; };
    return p(d.getMonth() + 1) + '.' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }
  function shortId(id) { return String(id || '').split('-').pop(); }
  function attr(name, v) { return ' ' + name + '="' + esc(v) + '"'; }
  function titled(cls, text) { return '<span class="' + cls + '"' + attr('title', text) + '>' + esc(text) + '</span>'; }
  function degradedCard(what, detail) {
    return '<div class="degraded" role="alert">⚠ ' + esc(what) + ' 을(를) 불러오지 못함' + (detail ? ' — ' + esc(detail) : '') + '</div>';
  }
  function sectionKey(env, key) { return !!(env && env.degraded && env.degraded.indexOf(key) >= 0); }

  // ── 라우트 ──────────────────────────────────────────────────────────────
  function routeOf(search, hash) {
    var q = new URLSearchParams(search || '');
    var view = q.get('view') || TAB_ALIAS[q.get('tab') || ''] || 'now';
    if (VIEWS.indexOf(view) < 0 && view !== 'review') view = 'now';           // review 는 레일에 없는 전용 뷰(일이 도착했을 때만 가는 곳)
    var h = new URLSearchParams(String(hash || '').replace(/^#/, ''));
    var pick = function (v, re) { return v && re.test(v) ? v : ''; };
    return {
      view: view, prj: pick(q.get('prj'), PRJ_RE), job: pick(q.get('job') || h.get('job'), ID_RE), bot: pick(h.get('bot'), ID_RE),
      kind: ['dispatch', 'request', 'event'].indexOf(q.get('kind')) >= 0 ? q.get('kind') : 'dispatch',
      status: ['', 'open', 'blocked', 'done'].indexOf(q.get('status') || '') >= 0 ? (q.get('status') || '') : '',
      since: ['3d', '7d', 'all'].indexOf(q.get('since')) >= 0 ? q.get('since') : '3d',
      flow: ['open', 'recent', 'all'].indexOf(q.get('flow')) >= 0 ? q.get('flow') : 'open',
      orgf: q.get('orgf') === 'all' ? 'all' : 'formed', q: (q.get('q') || '').slice(0, 80)
    };
  }
  function urlOf(r) {
    var p = ['ui=2', 'view=' + r.view];
    if (r.prj) p.push('prj=' + encodeURIComponent(r.prj));
    if (r.job) p.push('job=' + encodeURIComponent(r.job));
    if (r.view === 'ledger') {
      if (r.kind && r.kind !== 'dispatch') p.push('kind=' + r.kind);
      if (r.status) p.push('status=' + r.status);
      if (r.since && r.since !== '3d') p.push('since=' + r.since);
      if (r.q) p.push('q=' + encodeURIComponent(r.q));
    }
    if (r.view === 'flow' && r.flow !== 'open') p.push('flow=' + r.flow);
    if (r.view === 'org' && r.orgf === 'all') p.push('orgf=all');
    return BASE + '?' + p.join('&') + (r.bot ? '#bot=' + encodeURIComponent(r.bot) : '');
  }

  // ── 부품 ────────────────────────────────────────────────────────────────
  function chip(cls, glyph, text) {
    return '<span class="chip ' + cls + '"><span class="sh" aria-hidden="true">' + glyph + '</span>' + esc(text) + '</span>';
  }
  function stateChip(state, labels) {
    var m = BOT_STATE[state] || ['off', '○'];
    return chip(m[0], m[1], lab(labels, 'state', state));
  }
  function dispatchChip(status, labels) {
    var m = DISPATCH[status] || ['off', '·'];
    return chip(m[0], m[1], lab(labels, 'dispatch_status', status));
  }
  function avatar(role, state, size, labels) {
    var r = String(role || ''), name = lab(labels, 'role', r);
    var ch = (name || r || '·').charAt(0);
    var dot = state && BOT_STATE[state] ? '<i class="dot ' + BOT_STATE[state][0] + '"></i>' : '';
    return '<span class="avatar ' + (KNOWN_ROLE[r] ? r : '') + (size ? ' ' + size : '') + '" aria-hidden="true">' + esc(ch) + dot + '</span>';
  }
  function botLink(id, title, cls) {
    return '<a ' + (cls ? 'class="' + cls + '" ' : '') + 'href="#bot=' + esc(encodeURIComponent(id)) + '"' + attr('data-bot', id) + '>' + esc(title || id) + '</a>';
  }
  function section(id, title, count, ask, extra, body) {
    return '<section class="sec" aria-labelledby="' + id + '"><header><h2 id="' + id + '">' + esc(title) +
      (count == null ? '' : '<span class="c">' + count + '</span>') + '</h2><span class="ask">' + esc(ask) + '</span>' + (extra || '') +
      '</header>' + body + '</section>';
  }

  // ── 레일·상단 ───────────────────────────────────────────────────────────
  var ICON = {
    now: '<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="5.5"/><path d="M8 5v3.2l2 1.3"/></svg>',
    flow: '<svg viewBox="0 0 16 16"><circle cx="3.5" cy="8" r="1.8"/><circle cx="12.5" cy="3.5" r="1.8"/><circle cx="12.5" cy="12.5" r="1.8"/><path d="M5.3 8h2.2c1 0 1.5-.5 1.5-1.5V5.3c0-1 .5-1.8 1.7-1.8M9 9.5v1.2c0 1 .5 1.8 1.7 1.8"/></svg>',
    org: '<svg viewBox="0 0 16 16"><rect x="5.5" y="1.8" width="5" height="3.4" rx="1"/><rect x="1.5" y="10.8" width="5" height="3.4" rx="1"/><rect x="9.5" y="10.8" width="5" height="3.4" rx="1"/><path d="M8 5.2v2.8M4 10.8V8h8v2.8"/></svg>',
    ledger: '<svg viewBox="0 0 16 16"><rect x="2.5" y="2" width="11" height="12" rx="1.5"/><path d="M5.2 5.5h5.6M5.2 8h5.6M5.2 10.5h3.4"/></svg>'
  };
  function railHtml(view, counts, footText) {
    var c = counts || {}, badge = { now: [c.my_turn, 'hot'], flow: [c.open_dispatch, ''] };
    var items = VIEWS.map(function (v) {
      var b = badge[v], n = b && b[0] != null ? '<span class="n ' + (b[0] > 0 ? b[1] : '') + '">' + b[0] + '</span>' : '';
      return '<a href="' + esc(urlOf({ view: v, flow: 'open', orgf: 'formed', kind: 'dispatch', since: '3d' })) + '"' + attr('data-view', v) +
        (v === (view === 'review' ? 'flow' : view) ? ' aria-current="page"' : '') + '>' + ICON[v] + '<span>' + VIEW_NAME[v] + '</span>' + n + '</a>';
    }).join('');
    return '<div class="brand"><i aria-hidden="true">핀</i>핀봇</div><nav class="nav" aria-label="화면">' + items + '</nav><div class="sp"></div>' +
      '<div class="foot" id="rail-foot">' + esc(footText || '') + '<br><span class="kbd">G</span> <span class="kbd">N/F/O/L</span> 뷰 · <span class="kbd">/</span> 검색 · <span class="kbd">Esc</span> 닫기</div>';
  }
  function topbarHtml(view, v2, route) {
    var teams = (v2 && v2.teams) || [];
    var opts = '<option value="">전체 조직</option>' + teams.filter(function (t) { return t.formed; }).map(function (t) {
      var v = t.prj == null ? 'hq' : t.prj;
      return '<option value="' + esc(v) + '"' + (route && route.prj === v ? ' selected' : '') + '>' + esc(t.title) + '</option>';
    }).join('');
    return '<div class="crumb">' + VIEW_NAME[view] + '<small>' + esc(VIEW_ASK[view]) + '</small></div><span class="top-sp"></span>' +
      (view === 'review' ? '' : '<button class="btn s" type="button" data-act="open-reviews">검토 대기</button>') +
      '<select class="select" id="scope" aria-label="조직 범위">' + opts + '</select>' +
      '<form class="search" id="search" role="search"><span aria-hidden="true">⌕</span><input id="q" type="search" placeholder="배분·봇 검색" aria-label="검색"' +
      attr('value', (route && route.q) || '') + '></form><span class="live" id="live">실시간</span>' +
      '<button class="btn theme" type="button" data-act="theme" aria-label="테마 전환">◐</button>';
  }
  function bannerHtml(env, nowSec, note) {
    var out = [];
    if (env && env.error) out.push('서버 오류 — ' + esc(env.error.message || env.error.code || ''));
    if (env && env.stale) out.push(esc(fmtAgo(env.generated, nowSec || Math.floor(Date.now() / 1000)).replace(' 전', '')) + ' 전 데이터 — 서버가 캐시본을 보냄(화면은 그대로 둠)');
    if (note) out.push(esc(note));
    return out.length ? '<div class="banner" role="status">' + out.join(' · ') + '</div>' : '';
  }

  // ── 지금 뷰 ─────────────────────────────────────────────────────────────
  function myTurnRows(v2) {
    var m = v2.my_turn || {};
    return (m.decisions || []).map(function (d) { return ['decision', d]; }).concat((m.questions || []).map(function (q) { return ['question', q]; }));
  }
  function foldBreakdown(rows, labels) {
    var by = {}, order = [];
    rows.forEach(function (r) {
      var k = r[1].h_class || '';
      if (!(k in by)) { by[k] = 0; order.push(k); }
      by[k]++;
    });
    order.sort(function (a, b) { return by[b] - by[a]; });
    var parts = order.slice(0, 6).map(function (k) { return (k ? lab(labels, 'h_class', k) : '질문') + ' ' + by[k]; });
    return parts.join(' · ') + (order.length > 6 ? ' …' : '');
  }
  function myTurnRow(kind, d, v2) {
    var labels = v2.labels, h = d.h_class ? '<span class="chip accent h">H:' + esc(lab(labels, 'h_class', d.h_class)) + '</span>' : '';
    var late = d.overdue_s > 0 ? ' late' : '';
    var opts = (d.options || []).length ? '<div class="opts">' + d.options.map(function (o) {
      return '<span class="opt' + (o.recommended ? ' rec' : '') + '">' + esc(o.label) + (o.recommended ? ' · 권고' : '') + '</span>';
    }).join('') + '</div>' : '';
    // 답하기 — 버튼 위치만(D-2). 처리 경로는 기존 규약: 결정=mq [컨펌], 질문=보드 봇 카드의 답하기(Issue561)
    var href = kind === 'question' ? BASE + '?tab=board#bot=' + encodeURIComponent(d.to_bot || '') : '/mq';
    var who = kind === 'question' ? (d.owner_title || d.owner) + ' 가 질문' : (d.owner_title || d.owner) + ' 가 상신';
    return '<li' + attr('data-' + kind, d.id) + '><div class="row1">' + h + titled('t', d.title) + '<span class="r"><span class="due' + late + '">' + esc(fmtDue(d.overdue_s)) +
      '</span><a class="btn s primary" href="' + esc(href) + '" target="_blank" rel="noopener" data-act="answer"' + attr('data-id', d.id) + '>답하기</a></span></div>' +
      '<div class="row2"' + attr('title', d.ask) + '>' + esc(d.ask) + '</div>' + opts +
      '<div class="row3"><span class="mono">' + esc(d.id) + '</span><span>· ' + esc(who) + '</span></div></li>';
  }
  function mySection(v2, opts) {
    var c = v2.counts || {}, rows = myTurnRows(v2), labels = v2.labels;
    var oldest = rows.reduce(function (a, r) { return Math.max(a, r[1].overdue_s || 0); }, 0);
    var late = rows.filter(function (r) { return r[1].overdue_s > 0; }).length;
    var body;
    if (sectionKey(v2, 'my_turn')) body = degradedCard('내 차례');
    else if (!rows.length) body = '<div class="card"><div class="empty">처리할 것 없음 — 사람이 정해야 풀리는 일이 지금은 없음</div></div>';
    else {
      var shown = opts && opts.expandMy ? rows : rows.slice(0, MY_TURN_LIMIT), rest = rows.slice(shown.length);
      body = '<div class="card hot"><ul class="list">' + shown.map(function (r) { return myTurnRow(r[0], r[1], v2); }).join('') + '</ul>' +
        (rest.length ? '<button type="button" class="fold" data-act="expand-my">나머지 <b>' + rest.length + '건</b> — ' + esc(foldBreakdown(rest, labels)) + ' · 펼치기</button>' : '') + '</div>';
    }
    return { html: section('h-my', '내 차례', c.my_turn, '사람이 정해야 풀리는 것 — 가장 오래된 순', '', body), late: late, oldest: oldest };
  }
  function stuckGroups(stuck) {
    var map = {}, order = [];
    (stuck || []).forEach(function (s) {
      var k = s.kind + '|' + s.dst;
      if (!map[k]) { map[k] = { kind: s.kind, dst: s.dst, rows: [] }; order.push(k); }
      map[k].rows.push(s);
    });
    return order.map(function (k) { return map[k]; });
  }
  function stuckSection(v2) {
    var labels = v2.labels, now = v2.generated, body;
    if (sectionKey(v2, 'stuck')) body = degradedCard('막힘');
    else if (!(v2.stuck || []).length) body = '<div class="card"><div class="empty">막힌 것 없음</div></div>';
    else {
      var rows = stuckGroups(v2.stuck).map(function (g) {
        var first = g.rows[0], n = g.rows.length, act = (first.actions || []).indexOf('reassign') >= 0 ? '재배분' : '확인';
        var issues = g.rows.map(function (r) { return r.issue; }).join(' · ');
        var newest = g.rows.reduce(function (a, r) { return Math.max(a, r.ts); }, 0);
        return '<li' + attr('data-stuck', first.job) + '><div class="row1">' + chip('blocked', '▲', lab(labels, 'stuck_kind', g.kind) + (n > 1 ? ' ×' + n : '')) +
          titled('t', issues) + '<span class="r"><span class="due">' + esc(fmtAgo(newest, now)) + '</span>' +
          '<button class="btn s" type="button" data-act="open-flow"' + attr('data-job', first.job) + attr('title', '흐름에서 열기') + '>' + act + '</button></span></div>' +
          '<div class="row3"><span>' + esc(first.src_title || first.src) + ' → ' + esc(first.dst_title || first.dst) + '</span>' +
          titled('muted ell', '· ' + first.note) + '</div></li>';
      }).join('');
      var held = (v2.held || []);
      var heldNote = held.length ? '<span class="fold">참고 · 하위 보류 ' + held.length + '건(<b style="color:var(--text-2)">' + esc(held.map(function (h) { return h.issue; }).slice(0, 3).join(', ')) +
        '</b>)은 정상 대기라 막힘에 세지 않음</span>' : '';
      body = '<div class="card"><ul class="list">' + rows + '</ul>' + heldNote + '</div>';
    }
    var kinds = {};
    (v2.stuck || []).forEach(function (s) { kinds[s.kind] = 1; });
    return section('h-stuck', '막힘', (v2.counts || {}).stuck, '스스로 풀리지 않는 것 — 같은 원인은 한 줄로 묶음', '', body);
  }
  function workSection(v2) {
    var labels = v2.labels, now = v2.generated, body;
    if (sectionKey(v2, 'bots_active')) body = degradedCard('작업 중');
    else if (!(v2.bots_active || []).length) body = '<div class="card"><div class="empty">지금 몸체가 떠 있는 봇 없음</div></div>';
    else body = '<div class="grid">' + v2.bots_active.map(function (b) {
      var sub = '<span>' + esc(lab(labels, 'role', b.role)) + '</span>' + (b.prj ? '<span>· prj' + esc(b.prj) + '</span>' : '');
      return '<a class="bot" href="#bot=' + esc(encodeURIComponent(b.bot_id)) + '"' + attr('data-bot', b.bot_id) + '><div class="who">' + avatar(b.role, b.state, '', labels) +
        '<div><div class="nm">' + esc(b.title) + '</div><div class="sub">' + sub + '</div></div></div>' + titled('task', b.task) +
        '<div class="foot">' + stateChip(b.state, labels) + (b.inbox_open > 0 ? '<span class="chip accent">인박스 ' + b.inbox_open + '</span>' : '') +
        '<span class="r">' + esc(fmtAgo(b.last_active_at, now)) + '</span></div></a>';
    }).join('') + '</div>';
    return section('h-work', '작업 중', (v2.counts || {}).active, '지금 몸체가 떠 있는 봇 — 클릭하면 서랍이 열림', '', body);
  }
  // 이벤트 표기 1줄 — 회의는 형태(협의 외)를 덧붙인다(«회의 · 보고»). 글자는 labels 에서만(R2) · prj1 Issue729
  function evLabel(labels, e) {
    var s = lab(labels, 'event_type', e.type);
    return e.type === 'meeting' && e.form && e.form !== 'meeting' ? s + ' · ' + lab(labels, 'meeting_form', e.form) : s;
  }
  function feedSection(v2, opts) {
    var now = v2.generated, labels = v2.labels, body;
    if (sectionKey(v2, 'activity')) body = degradedCard('최근 활동');
    else {
      var all = v2.activity || [], vis = all.filter(function (a) { return a.visible !== false; }), hidden = all.length - vis.length;
      // prj1 Issue729 — 회의(fbot_event meeting, prj3#Issue1290)만 보기. 회의가 있을 때만 토글을 낸다
      var meets = all.filter(function (a) { return a.type === 'meeting'; }), onlyMeet = !!(opts && opts.meetingOnly) && meets.length > 0;
      var shown = onlyMeet ? meets.slice(0, FEED_LIMIT) : opts && opts.showSystem ? all : vis.slice(0, FEED_LIMIT);
      var cls = function (t) { return t === 'state:working' ? 'working' : (t === 'done' || t === 'reply:done' || t === 'close') ? 'done' : t === 'blocked' ? 'blocked' : t === 'meeting' ? 'meeting' : ''; };
      var gl = function (t) { return cls(t) === 'working' ? '●' : cls(t) === 'done' ? '✓' : cls(t) === 'blocked' ? '▲' : cls(t) === 'meeting' ? '↔' : (t === 'request' || t === 'dispatch') ? '→' : '○'; };
      var li = shown.map(function (a) {
        var link = a.ref && a.type !== 'meeting' ? attr('data-job', a.ref) : '';   // 회의 ref 는 상대 봇 id 다 — job 링크 아님
        return '<li class="feed-row"' + link + '><span class="ic ' + cls(a.type) + '" aria-hidden="true">' + gl(a.type) + '</span><div><b>' + esc(a.bot_title || a.bot) + '</b> ' +
          esc(evLabel(labels, a)) + (a.detail ? titled('d', a.detail) : '') + '</div><span class="tm">' + esc(fmtAgo(a.ts, now)) + '</span></li>';
      }).join('');
      var meetBtn = meets.length ? '<button type="button" class="fold" data-act="feed-meeting">' + (onlyMeet ? '전체 보기' : '회의만 <b>' + meets.length + '건</b> 보기') + '</button>' : '';
      body = '<div class="card">' + (li ? '<ul class="feed">' + li + '</ul>' : '<div class="empty">최근 활동 없음</div>') + meetBtn +
        (hidden > 0 && !onlyMeet && !(opts && opts.showSystem) ? '<button type="button" class="fold" data-act="show-system">' + HIDE_NOTE + ' ' + hidden + '건은 숨김 · <b>보기</b></button>' : '') + '</div>';
    }
    return section('h-feed', '최근 활동', null, '방금 무슨 일이 있었나', '<a class="more" href="' + esc(urlOf({ view: 'ledger', kind: 'dispatch', since: '3d' })) + '" data-view="ledger">원장 →</a>', body);
  }
  function nowHtml(v2, opts) {
    var c = v2.counts || {}, labels = v2.labels, my = mySection(v2, opts), kinds = {};
    (v2.stuck || []).forEach(function (s) { kinds[s.kind] = 1; });
    var kpi = function (cls, name, n, sub) {
      return '<div class="kpi ' + (n > 0 ? cls : 'zero') + '"><span class="lbl">' + name + '</span><span class="num">' + n + '</span><span class="sub">' + esc(sub) + '</span></div>';
    };
    var kpis = '<div class="kpis">' +
      kpi('hot', '내 차례', c.my_turn || 0, c.my_turn ? '기한 지남 ' + my.late + (my.late ? ' · 가장 오래된 ' + fmtDue(my.oldest) : '') : '처리할 것 없음') +
      kpi('bad', '막힘', c.stuck || 0, '원인별 ' + Object.keys(kinds).length + '종') +
      kpi('ok', '작업 중', c.active || 0, [lab(labels, 'state', 'working') + ' ' + (c.working || 0), lab(labels, 'state', 'waiting_input') + ' ' + (c.waiting_input || 0),
        lab(labels, 'state', 'waiting_child') + ' ' + (c.waiting_child || 0)].join(' · ')) + '</div>';
    var facts = '<div class="facts"><span>열린 배분 <b>' + (c.open_dispatch || 0) + '</b></span><span>퇴근 <b>' + num(c.checked_out) + '</b></span>' +
      '<span>자리 <b>' + num(c.seats) + '</b> · 공석 <b>' + num(c.vacant) + '</b></span><a href="' + esc(urlOf({ view: 'org', orgf: 'formed' })) + '" data-view="org">조직에서 보기</a></div>';
    return { main: kpis + facts + my.html + stuckSection(v2) + workSection(v2), side: feedSection(v2, opts) };
  }

  // ── 봇 서랍 ─────────────────────────────────────────────────────────────
  var DRAWER_TABS = [['overview', '개요'], ['work', '일감'], ['timeline', '타임라인'], ['body', '몸체']];
  function drawerShell(title, inner, tab, head) {
    var tabs = DRAWER_TABS.map(function (t) {
      return '<button type="button" role="tab"' + attr('data-tab', t[0]) + (t[0] === tab ? ' aria-current="true"' : '') + '>' + t[1] + '</button>';
    }).join('');
    return '<div class="scrim" data-act="close-drawer" aria-hidden="true"></div><aside class="drawer" role="dialog"' + attr('aria-label', '봇 상세 — ' + title) + '>' +
      '<div class="hd"><div class="top">' + head + '<button class="x" type="button" data-act="close-drawer" aria-label="닫기">✕</button></div>' +
      '<div class="tabs" role="tablist">' + tabs + '</div></div><div class="bd">' + inner + '</div></aside>';
  }
  function jobLine(chipHtml, text, right, job) {
    return '<div class="line"' + (job ? attr('data-job', job) : '') + '>' + chipHtml + titled('t', text) + (right ? '<span class="r">' + esc(right) + '</span>' : '') + '</div>';
  }
  function drawerHtml(bot, labels, tab) {
    if (!bot || bot.error) {
      return drawerShell('오류', degradedCard('봇 상세', bot && bot.error ? bot.error.message : ''), 'overview', '<div><h3>불러오기 실패</h3></div>');
    }
    var now = bot.generated, t = ['overview', 'work', 'timeline', 'body'].indexOf(tab) >= 0 ? tab : 'overview', inner = '';
    var head = avatar(bot.role, bot.state, 'l', labels) + '<div><h3>' + esc(bot.title) + '</h3><div class="chain">' + stateChip(bot.state, labels) +
      '<span class="chip role">' + esc(lab(labels, 'role', bot.role)) + '</span>' + (bot.prj ? '<span class="chip role">prj' + esc(bot.prj) + '</span>' : '') + '</div></div>';
    if (t === 'overview') {
      var chain = (bot.chain || []).map(function (c, i, a) {
        var last = i === a.length - 1;
        return avatar(c.role, '', 's', labels) + (last ? '<b>' + esc(c.title) + '</b>' : botLink(c.bot_id, c.title)) + (last ? '' : '<span class="arr">›</span>');
      }).join('');
      inner = '<div><h4 class="h3">지금 하는 일</h4><div class="row2" style="-webkit-line-clamp:4;color:var(--text)"' + attr('title', bot.current_task) + '>' +
        esc(bot.current_task || bot.last_task || '진행 중인 일 없음') + '</div></div>' +
        '<div><h4 class="h3">보고 라인</h4><div class="chain">' + (chain || '<span class="muted">최상위</span>') + '</div></div>' +
        '<dl class="kv"><dt>봇 ID</dt><dd class="mono">' + esc(bot.bot_id) + '</dd><dt>자리</dt><dd class="mono">' + esc(bot.seat || '-') + '</dd>' +
        '<dt>경력</dt><dd>' + esc(bot.career || '-') + ' · 누적 세션 ' + (bot.sessions || 0) + '</dd><dt>마지막 활동</dt><dd>' + esc(fmtAgo(bot.last_active_at, now) || '-') + '</dd></dl>' +
        '<div><h4 class="h3">맡긴 배분<span class="c">' + (bot.directing_total || 0) + '</span></h4><div class="row3"><a style="color:var(--accent);font-weight:600" href="#" data-tab="work">일감 탭에서 보기 →</a></div></div>' +
        '<div><h4 class="h3">받은 요청<span class="c">' + ((bot.work || {}).received || 0) + '</span><span class="c">· 진행 ' + ((bot.work || {}).doing || 0) + ' · 보류 ' + ((bot.work || {}).deferred || 0) + '</span></h4>' +
        '<div class="row3"><a style="color:var(--accent);font-weight:600" href="' + esc(urlOf({ view: 'ledger', q: bot.title, kind: 'dispatch', since: 'all' })) + '" data-view="ledger"' + attr('data-q', bot.title) + '>원장에서 보기 →</a></div></div>';
    } else if (t === 'work') {
      var dir = (bot.directing || []).map(function (d) { return jobLine(dispatchChip(d.status, labels), d.issue, '→ ' + (d.to_title || d.to), d.job); }).join('');
      var rec = ((bot.work || {}).recent || []).map(function (r) { return jobLine(dispatchChip(r.status, labels), r.issue, fmtAgo(r.ts, now), r.id); }).join('');
      inner = '<div><h4 class="h3">맡긴 배분<span class="c">' + (bot.directing_total || 0) + '</span></h4>' + (dir || '<div class="empty">맡긴 배분 없음</div>') +
        ((bot.directing_total || 0) > (bot.directing || []).length ? '<div class="row3">' + (bot.directing.length) + '건만 표시 — 나머지는 원장에서</div>' : '') + '</div>' +
        '<div><h4 class="h3">받은 요청 최근 ' + ((bot.work || {}).recent || []).length + '건</h4>' + (rec || '<div class="empty">받은 요청 없음</div>') + '</div>';
    } else if (t === 'timeline') {
      var ev = (bot.events || []).filter(function (e) { return e.visible !== false; }).map(function (e) {
        return '<div class="line"><span class="t"><b>' + esc(evLabel(labels, e)) + '</b>' + (e.detail ? ' · ' + esc(e.detail) : '') + '</span><span class="r">' + esc(fmtAgo(e.ts, now)) + '</span></div>';
      }).join('');
      inner = '<div><h4 class="h3">최근 이벤트</h4>' + (ev || '<div class="empty">이벤트 없음</div>') + '</div>';
    } else {
      var b = bot.body || {}, lease = b.lease_expires ? Math.max(0, Math.floor((b.lease_expires - now) / 60)) : 0;
      var bodies = (b.bodies || []).map(function (x) { return '<div class="line"><span class="t"><span class="mono">' + esc(x.session) + '</span> · ' + esc(x.flow) + ' · ' + esc(x.state) + '</span><span class="r">' + esc(fmtAgo(x.started_at, now)) + '</span></div>'; }).join('');
      inner = '<dl class="kv"><dt>세션</dt><dd class="mono">' + esc(b.session_id || '-') + '</dd><dt>tmux</dt><dd class="mono">' + esc(b.tmux_target || '-') + '</dd>' +
        '<dt>임대</dt><dd>' + (b.lease_expires ? (lease > 0 ? lease + '분 남음' : '만료') : '-') + '</dd></dl><div><h4 class="h3">몸체 기록</h4>' + (bodies || '<div class="empty">몸체 기록 없음</div>') + '</div>';
    }
    return drawerShell(bot.title, inner, t, head);
  }

  // ── 흐름 뷰 ─────────────────────────────────────────────────────────────
  function flowNodeHtml(n, labels, now, selected) {
    var ph = PHASES.indexOf(n.phase), cls = (DISPATCH[n.status] || ['off'])[0], gl = (DISPATCH[n.status] || [0, '·'])[1];
    var who = esc(n.src_title || n.src) + ' → ' + botLink(n.dst, n.dst_title);
    if (n.phase === 'closed' && !n.sel && n.job_id !== selected && n.depth > 0 && n.compact) {
      return '<div class="kid"' + attr('data-node', n.job_id) + '><span class="pin ' + cls + '">' + gl + '</span>' + titled('t', n.issue) + dispatchChip(n.status, labels) + '</div>';
    }
    var bar = '<div class="phase" aria-label="진행 단계">' + PHASES.map(function (_, i) { return '<span' + (i <= ph ? ' class="on"' : '') + '></span>'; }).join('') + '</div>' +
      '<div class="row3" style="justify-content:space-between">' + PHASE_NAME.map(function (s, i) { return '<span>' + (i === ph ? '<b>' + s + '</b>' : s) + '</span>'; }).join('') + '</div>' +
      (n.phase_source === 'status' ? '<div class="row3 muted">단계는 상태 기준(이벤트 이력 없음)</div>' : '');
    return '<div class="node' + (n.job_id === selected ? ' sel' : '') + '"' + attr('data-node', n.job_id) + '><span class="pin ' + cls + '">' + gl + '</span><div class="body"><div class="row1"><b>' + who +
      '</b><span class="r">' + dispatchChip(n.status, labels) + '</span></div><div class="row2" style="-webkit-line-clamp:3"' + attr('title', n.issue) + '>' + esc(n.issue) + '</div>' +
      '<div class="row3"><span class="mono">' + esc(shortId(n.job_id)) + '</span><span>· ' + esc(fmtAgo(n.ts, now)) + ' 배분</span>' + (n.note ? titled('muted ell', '· ' + n.note) : '') + '</div>' + bar + '</div></div>';
  }
  function flowHtml(list, flow, labels, selected, filter) {
    var f = filter || 'open', now = (flow && flow.generated) || (list && list.generated) || 0;
    var rows = (list && list.rows) || [];
    var seg = [['open', '열린 흐름 ' + rows.length], ['recent', '최근 3일'], ['all', '전체']].map(function (s) {
      return '<button type="button"' + attr('data-set', 'flow=' + s[0]) + (f === s[0] ? ' aria-current="true"' : '') + '>' + s[1] + '</button>';
    }).join('');
    var listHtml = list && list.error ? degradedCard('흐름 목록', list.error.message) :
      rows.length ? '<ul class="list jobs">' + rows.map(function (r) {
        return '<li' + (r.job_id === selected ? ' class="sel"' : '') + attr('data-flow', r.job_id) + '><div class="row1">' + titled('t', r.issue) + '<span class="r">' + dispatchChip(r.status, labels) + '</span></div>' +
          '<div class="row3"><span>' + esc(r.src_title || r.src) + ' → ' + esc(r.dst_title || r.dst) + '</span><span>· ' + esc(fmtAgo(r.ts, list.generated)) + '</span></div></li>';
      }).join('') + '</ul>' : '<div class="empty">조건에 맞는 흐름이 없음</div>';
    var tree;
    if (!flow) tree = '<div class="empty">왼쪽에서 배분을 고르면 그 일이 어디까지 갔는지 체인으로 보임</div>';
    else if (flow.error) tree = degradedCard('흐름 체인', flow.error.message);
    else {
      var selDepth = 0;
      (flow.nodes || []).forEach(function (n) { if (n.job_id === flow.selected) selDepth = n.depth; });
      var origin = flow.origin ? '<div class="node"><span class="pin done">✓</span><div class="body"><div class="row1"><b>사람 지시</b><span class="muted">' + esc(fmtClock(flow.origin.ts)) + '</span></div><div class="row2">' + esc(flow.origin.text) + '</div></div></div>' : '';
      var nodes = (flow.nodes || []).map(function (n) {
        return flowNodeHtml(Object.assign({}, n, { compact: n.depth > selDepth }), labels, flow.generated, flow.selected);
      });
      // 끝난 하위는 한 줄 규격(.kid)이라 .kids 묶음 안에 둔다
      var out = [], kid = [];
      nodes.forEach(function (h) {
        if (h.indexOf('class="kid"') === 0) kid.push(h);
        else { if (kid.length) { out.push('<div class="node"><span class="pin done">✓</span><div class="body"><div class="kids">' + kid.join('') + '</div></div></div>'); kid = []; } out.push(h); }
      });
      if (kid.length) out.push('<div class="node"><span class="pin done">✓</span><div class="body"><div class="kids">' + kid.join('') + '</div></div></div>');
      tree = '<div class="tree">' + origin + out.join('') + '</div>' +
        (flow.truncated ? '<div class="fold">전체 ' + num(flow.total_nodes) + '개 중 ' + (flow.nodes || []).length + '개만 표시 — 선택한 배분에 가까운 순</div>' : '');
    }
    return '<div class="filters"><div class="seg">' + seg + '</div><span class="muted" style="font-size:var(--fs-s)">배분 한 건을 따라가며 «어디까지 갔나» 를 본다</span></div>' +
      '<div class="split"><section class="card">' + listHtml + '</section><section class="card">' + tree + '</section></div>';
  }

  // ── 조직 뷰 ─────────────────────────────────────────────────────────────
  function teamKey(t) { return t.prj == null ? 'hq' : String(t.prj); }
  function orgHtml(teams, orgJson, labels, selPrj, filter) {
    var all = teams || [], formed = all.filter(function (t) { return t.formed; });
    var shown = filter === 'all' ? all : formed;
    var seg = [['formed', '편성 ' + formed.length], ['all', '전체 ' + all.length]].map(function (s) {
      return '<button type="button"' + attr('data-set', 'orgf=' + s[0]) + ((filter === 'all' ? 'all' : 'formed') === s[0] ? ' aria-current="true"' : '') + '>' + s[1] + '</button>';
    }).join('');
    var cards = shown.map(function (t) {
      var filled = Math.max(0, t.seats - t.vacant), cells = '';
      for (var i = 0; i < Math.min(t.seats, 40); i++) cells += '<i class="' + (i < filled ? 'f' + (i < t.active ? ' working' : '') : '') + '"></i>';
      return '<a class="team' + (teamKey(t) === selPrj ? ' sel' : '') + (t.formed ? '' : ' dim') + '" href="' + esc(urlOf({ view: 'org', prj: teamKey(t), orgf: filter })) + '"' + attr('data-team', teamKey(t)) + '><h4>' + esc(t.title) +
        '<span class="chip role">' + (t.prj == null ? '본사' : 'prj' + esc(t.prj)) + '</span>' + (t.active > 0 ? chip('working', '●', '활성 ' + t.active) : '') +
        '<span style="margin-left:auto">' + (t.formed ? '<span class="chip done">편성</span>' : '<span class="chip off">해산</span>') + '</span></h4>' +
        '<div class="seatbar" aria-label="자리 ' + t.seats + '">' + cells + '</div><div class="nums"><span>자리 <b>' + t.seats + '</b></span><span>공석 <b>' + t.vacant + '</b></span></div></a>';
    }).join('');
    var detail;
    if (!orgJson) detail = '<div class="empty">팀을 고르면 그 팀의 부서와 자리가 여기에 열림</div>';
    else if (orgJson.error) detail = degradedCard('팀 상세', orgJson.error.message);
    else detail = '<section class="sec"><header><h2>' + esc(orgJson.title) + '</h2><span class="ask">부서·자리</span></header><div class="card">' + (orgJson.depts || []).map(function (d) {
      return '<div class="dept"><h5>' + esc(d.label) + '</h5>' + (d.seats || []).map(function (s) {
        var who = s.vacant ? '<span class="chip off">공석</span>' : botLink(s.bot_id, s.bot_title, 'bn') + stateChip(s.state, labels);
        return '<div class="seat' + (s.vacant ? ' vac' : '') + '">' + avatar(s.role, s.vacant ? '' : s.state, 's', labels) + '<span>' + esc(lab(labels, 'role', s.role)) + '</span><span class="r">' + who + '</span></div>';
      }).join('') + '</div>';
    }).join('') + '</div></section>';
    return '<div class="col"><div class="filters"><div class="seg">' + seg + '</div><span class="muted" style="font-size:var(--fs-s)">팀(prj)별 자리·공석·활성 — 팀을 고르면 오른쪽에 부서와 자리가 열림</span></div>' +
      '<div class="teams">' + (cards || '<div class="empty">팀 없음</div>') + '</div></div><aside class="side">' + detail + '</aside>';
  }

  // ── 원장 뷰 ─────────────────────────────────────────────────────────────
  function ledgerHtml(ledger, params, labels) {
    var p = params || {}, kind = p.kind || 'dispatch', status = p.status || '', since = p.since || '3d';
    var seg = function (key, cur, items) {
      return '<div class="seg">' + items.map(function (s) {
        return '<button type="button"' + attr('data-set', key + '=' + s[0]) + (cur === s[0] ? ' aria-current="true"' : '') + '>' + s[1] + '</button>';
      }).join('') + '</div>';
    };
    var rows = (ledger && ledger.rows) || [], total = (ledger && ledger.total) || 0, now = (ledger && ledger.generated) || 0;
    var head = '<div class="filters">' + seg('kind', kind, [['dispatch', '배분'], ['request', '요청'], ['event', '이벤트']]) +
      seg('status', status, [['', '전체'], ['open', '열린'], ['blocked', '막힘'], ['done', '완료']]) + seg('since', since, [['3d', '최근 3일'], ['7d', '7일'], ['all', '전체']]) +
      '<span class="top-sp"></span><span class="muted" style="font-size:var(--fs-s)">' + num(total) + '건 중 최근 ' + num(rows.length) + '건' + (ledger && ledger.next_before ? ' · 더 보기로 이어서 불러옴' : '') + '</span></div>';
    if (ledger && ledger.error) return head + '<div class="card">' + degradedCard('원장', ledger.error.message) + '</div>';
    var tr = rows.map(function (r) {
      var party = function (id, title, role) { return avatar(role, '', 's', labels) + (id ? botLink(id, title) : esc(title)); };
      return '<tr data-job="' + esc(r.job_id) + '"><td class="num">' + esc(fmtClock(r.ts)) + '</td><td><div class="row1">' + party(r.src, r.src_title || r.src, '') +
        '<span class="muted">→</span>' + party(r.dst, r.dst_title || r.dst, r.role) + '</div></td><td class="ell"' + attr('title', r.issue) + '>' + esc(r.issue) + '</td><td>' +
        (r.status ? dispatchChip(r.status, labels) : (r.type ? '<span class="chip off">' + esc(lab(labels, 'event_type', r.type)) + '</span>' : '')) + '</td><td class="num mono" style="text-align:right">' + esc(shortId(r.job_id)) + '</td></tr>';
    }).join('');
    var table = '<table class="tbl"><thead><tr><th>시각</th><th>보낸 → 받는</th><th>내용</th><th>상태</th><th style="text-align:right">ID</th></tr></thead><tbody>' +
      (tr || '<tr><td colspan="5" class="empty">조건에 맞는 항목이 없음</td></tr>') + '</tbody></table>';
    var pager = ledger && ledger.next_before ? '<div class="pager"><span>' + num(rows.length) + '건 표시</span><button class="btn s" type="button" data-act="more"' + attr('data-before', ledger.next_before) + '>더 보기</button></div>' : '';
    return head + '<div class="card">' + table + pager + '</div>';
  }

  // ── 격리 결과 리뷰 (prj1#Issue663_11_3 ⓑ) — fbot-review/1 계약만 먹는다 ──────────────────────────────
  // 원칙: 승인 가능 여부·판정 3칸·꺼진 이유는 서버가 정한다(R1·C7) — 화면은 actions·verdict 를 그대로 그린다.
  //       경로는 v2 links 템플릿으로만 얻는다. 쓰기 가능 여부는 서버 세션(links.review_session — D-R1) 한 곳 — 루프백+같은 origin 일 때만 토큰을 주고, 아니면 결정 버튼은 사유와 함께 비활성.
  var DIFF_HUNK_CAP = 20;
  var TEST_RES = { pass: ['working', '✓', '통과'], fail: ['blocked', '▲', '실패'], skip: ['off', '○', '건너뜀'], partial: ['waiting', '◐', '부분'] };
  var KIND_NAME = { code: '코드', test: '테스트', doc: '문서', config: '설정', ledger: '장부', generated: '자동 생성' };
  var KIND_ORDER = ['code', 'test', 'doc', 'config', 'ledger', 'generated'];
  var KIND_VAR = { code: 'accent', test: 'st-working', doc: 'st-child', config: 'st-child', ledger: 'st-waiting', generated: 'st-off' };
  var METHOD_NAME = { squash: '스쿼시 1커밋', merge: '병합 커밋', 'cherry-pick': '체리픽' };
  var STEP_NAME = { merge: '병합', ledger: '장부 반영', cleanup: '격리 정리', job_close: '배분 종결' };
  var FILE_STATUS = { A: '추가', M: '수정', D: '삭제', R: '이름 변경' };
  var MERGE_CELL = { clean: ['ok', '✓ 충돌 없음'], conflict: ['bad', '▲ 충돌'], behind: ['warn', '◐ 대상이 앞섬'], overlap: ['bad', '▲ 공유 트리 겹침'] };
  var LIST_TESTS = { pass: ['working', '✓'], fail: ['blocked', '▲'], stale: ['waiting', '◐'], none: ['off', '○'] };
  var LIST_TESTS_TXT = { pass: '통과', fail: '실패', stale: '오래됨', none: '결과 없음' };
  var LIST_MERGE = { clean: ['working', '✓ 충돌 없음'], conflict: ['blocked', '▲ 충돌'], behind: ['waiting', '◐ 대상이 앞섬'], overlap: ['blocked', '▲ 공유 트리 겹침'] };

  function sha7(s) { return String(s || '').slice(0, 7); }
  function signed(n) { return '+' + num(n); }
  function minus(n) { return '−' + num(n); }
  function plain(cls, text) { return '<span class="chip ' + cls + '">' + esc(text) + '</span>'; }
  function splitPath(p) {
    var parts = String(p || '').split('/'), f = parts.pop(), d = parts.length > 2 ? '…/' + parts.slice(-2).join('/') + '/' : (parts.length ? parts.join('/') + '/' : '');
    return [d, f];
  }
  function reviewCell(cls, lbl, val, sub, href) {
    return '<a class="vc ' + cls + '" href="' + href + '"><span class="lbl">' + lbl + '</span><span class="val">' + val + '</span><span class="sub">' + sub + '</span></a>';
  }
  function verdictCells(rv) {
    var v = rv.verdict, t = rv.tests, m = rv.merge, sc = rv.scope, dg = rv.degraded || [], cells = [];
    var tc, tv, ts;
    if (v.tests === 'pass' && t) { tc = 'ok'; tv = '✓ 통과 <small>' + t.pass + '/' + t.total + '행</small>'; ts = '신규 <b>' + t.new + '</b> · 회귀 <b>' + t.regression + '</b> · 이 커밋 <b>' + esc(sha7(t.tested_sha)) + '</b> 에서 실행'; }
    else if (v.tests === 'fail' && t) {
      tc = 'bad'; tv = '▲ 실패 <small>' + t.fail + '행 · ' + t.pass + '/' + t.total + ' 통과</small>';
      ts = '실패 행: <b>' + esc(t.rows.filter(function (r) { return r.result === 'fail'; }).map(function (r) { return r.id + ' ' + r.name; }).join(', ')) + '</b>';
    } else if (v.tests === 'stale') { tc = 'warn'; tv = '◐ 오래됨'; ts = '테스트가 이 커밋이 아닌 이전 커밋' + (t ? '(<b>' + esc(sha7(t.tested_sha)) + '</b>)' : '') + '에서 실행됨'; }
    else { tc = 'off'; tv = '○ 결과 없음'; ts = '테스트 결과 없음 — 알 수 없음은 통과가 아니다'; }
    cells.push(reviewCell(tc, '테스트', tv, ts, '#h-t'));
    var mm = MERGE_CELL[v.merge] || ['off', '○ 판정 불가'];
    if (dg.indexOf('merge') >= 0 || !m) cells.push(reviewCell('off', '병합', '○ 확인 불가', '병합 점검 원천 실패', '#h-f'));
    else {
      var mv = mm[1] + (v.merge === 'conflict' ? ' <small>' + m.conflicts.length + '파일</small>' : '');
      var msub = v.merge === 'clean' ? '<b>' + esc(m.target) + '</b> 에 ' + esc(METHOD_NAME[m.method] || m.method) + ' · 공유 트리 겹침 <b>' + m.worktree_overlap.length + '</b>'
        : '대상이 <b>' + m.behind + '커밋</b> 앞섬 · 공유 트리에 같은 파일 미커밋 변경 <b>' + m.worktree_overlap.length + '</b>';
      cells.push(reviewCell(mm[0], '병합', mv, msub, '#h-f'));
    }
    if (v.scope === 'ok' && sc) {
      var ex = sc.exempt, conv = ex.ledger + ex.generated + ex.convention;
      cells.push(reviewCell('ok', '범위', '✓ 명세 안', '명세 파일 <b>' + Math.max(0, rv.files.length - conv) + '</b> + 관례 <b>' + conv + '</b>(장부·생성·등록부)', '#h-f'));
    } else if (v.scope === 'warn' && sc) cells.push(reviewCell('warn', '범위', '▲ 명세 밖 <small>' + sc.out_of_scope + '파일</small>', '구현 명세에 없는 파일 — 분리하거나 확인 필요', '#h-f'));
    else cells.push(reviewCell('off', '범위', '○ 판정 불가', '이슈 구현 명세에 파일 경로가 없음 — 승인을 막지 않음', '#h-f'));
    return '<div class="verdict">' + cells.join('') + '</div>' + dg.map(function (k) { return degradedCard({ tests: '테스트 결과', merge: '병합 점검', scope: '범위 판정', issue: '이슈 연결', files: '파일 목록' }[k] || k); }).join('');
  }
  function reviewHead(rv, nowSec, labels) {
    var j = rv.job, iso = rv.isolation, ref = j.issue_ref;
    return '<div class="card rvhead"><div class="ttl"><span class="ref">' + esc(ref) + '</span><h1' + attr('title', j.title) + '>' + esc(j.title) + '</h1>' + chip('accent', '◈', '격리 결과') +
      (rv.review.h_class ? chip('blocked', '▲', lab(labels, 'h_class', rv.review.h_class)) : '') + '</div>' +
      '<div class="meta"><span class="it">' + avatar(j.dst_role, null, 's', labels) + '<b>' + esc(j.dst_title) + '</b><span class="k">가 완료 · ' + esc(j.src_title) + ' 배분</span></span>' +
      '<span class="it"><span class="k">브랜치</span><span class="br">' + esc(iso.branch) + '</span><span class="k">→</span><span class="br to">' + esc(iso.base_branch) + '</span></span>' +
      '<span class="it"><span class="k">기준</span><span class="br">' + esc(sha7(iso.base_sha)) + '</span><span class="k">→</span><span class="br">' + esc(sha7(iso.head_sha)) + '</span><span class="k">커밋 ' + iso.commits + '</span></span>' +
      '<span class="it"><span class="k">완료</span>' + esc(fmtAgo(j.done_ts, nowSec)) + '</span><span class="it"><span class="k">격리</span>' + (iso.engine === 'claude-w' ? 'claude -w' : 'Agent isolation') + '</span></div>' +
      '<div class="rep"><b>워커 보고</b>' + esc(j.report.text) + '</div></div>';
  }
  function reviewTests(rv, nowSec) {
    var t = rv.tests;
    if (!t) return section('h-t', '테스트', null, '머지해도 깨지지 않나 — 실패가 맨 위', '', '<div class="card"><div class="empty">테스트 결과 없음 — 원천이 없으면 승인할 수 없다(알 수 없음은 통과가 아님)</div></div>');
    var body = t.rows.map(function (r) {
      var res = TEST_RES[r.result] || ['off', '·', r.result];
      var rf = r.red_first === 'observed' ? '<span class="rf"' + attr('title', r.red_note || '') + '>◉ red 먼저 확인</span>' : '';
      var kind = r.kind === 'new' ? chip('accent', '＋', '신규') : chip('off', '↺', '회귀');
      var ex = r.fail_excerpt ? '<span class="ex">' + esc(r.fail_excerpt) + '</span>' : '';
      return '<tr class="' + (r.result === 'fail' ? 'fail' : '') + '"><td class="id">' + esc(r.id) + '</td><td class="nm">' + esc(r.name) + rf + '</td><td>' + kind + '</td><td>' + chip(res[0], res[1], res[2]) +
        '</td><td class="nt">' + esc(r.note) + ex + '</td><td class="ms">' + (Math.round(r.ms / 100) / 10).toFixed(1) + 's</td></tr>';
    }).join('');
    var shaOk = t.tested_sha === t.head_sha;
    var sha = shaOk ? '<span class="sha">✓ ' + esc(sha7(t.head_sha)) + ' 에서 실행</span>' : '<span class="tag warn">▲ ' + esc(sha7(t.tested_sha)) + ' 에서 실행 — 현재 ' + esc(sha7(t.head_sha)) + '</span>';
    var ev = t.evidence.map(function (e) { return '<span class="ev">· ' + esc(e) + '</span>'; }).join('');
    return section('h-t', '테스트', t.total + '행', '머지해도 깨지지 않나 — 실패가 맨 위', '',
      '<div class="card"><div class="tsum"><span class="cmd">' + esc(t.command) + '</span>' + sha + '<span>' + esc(fmtAgo(t.ran_at, nowSec)) + '</span>' + ev + '</div>' +
      '<table class="ttab"><thead><tr><th>행</th><th>이름</th><th>구분</th><th>결과</th><th>비고</th><th style="text-align:right">시간</th></tr></thead><tbody>' + body + '</tbody></table></div>');
  }
  function diffPane(rv, file, diff, ui) {
    var p = splitPath(file.path), head = '<div class="dhead"><span class="p"' + attr('title', file.path) + '>' + esc(p[0] + p[1]) + '</span>' +
      (file.symbols.length ? '<span class="sy2">정의 · ' + esc(file.symbols.slice(0, 3).join(' · ')) + '</span>' : '') + '</div>';
    if (!diff) return '<div class="dv">' + head + '<div class="dnote">diff 를 불러오는 중…</div></div>';
    if (diff.error || !diff.hunks) return '<div class="dv">' + head + '<div class="dnote">이 파일의 diff 를 불러올 수 없음' + (diff.error ? ' — ' + esc(diff.error.message || diff.error.code) : '') + '</div></div>';
    if (file.binary || diff.binary) return '<div class="dv">' + head + '<div class="dnote">이진 파일 — 본문 없음</div></div>';
    var moved = diff.head_sha && diff.head_sha !== rv.isolation.head_sha;
    var banner = moved ? '<div class="why"><b>새 커밋 도착 — 다시 보기</b><button class="btn s" type="button" data-act="reload-review">다시 불러오기</button></div>' : '';
    var rows = '', shown = 0, exp = ui.expandAll ? true : (ui.expandedHunks || {});
    diff.hunks.forEach(function (h, hi) {
      rows += '<tr class="hh"><td class="ln"></td><td class="ln"></td><td class="mk"></td><td>@@ -' + h.old_start + ',' + h.old_lines + ' +' + h.new_start + ',' + h.new_lines + ' @@ ' + esc(h.header) + '</td></tr>';
      var open = exp === true || exp[hi], lines = open ? h.lines : h.lines.slice(0, DIFF_HUNK_CAP);
      lines.forEach(function (l) {
        rows += '<tr class="' + (l.t === '+' ? 'add' : l.t === '-' ? 'del' : '') + '"><td class="ln">' + (l.o == null ? '' : l.o) + '</td><td class="ln">' + (l.n == null ? '' : l.n) +
          '</td><td class="mk">' + (l.t === '+' ? '+' : l.t === '-' ? '−' : '') + '</td><td>' + (esc(l.s) || ' ') + '</td></tr>';
        shown++;
      });
      if (!open && h.lines.length > DIFF_HUNK_CAP) rows += '<tr class="hh"><td class="ln"></td><td class="ln"></td><td class="mk">⋯</td><td><button class="lnk" type="button" data-act="expand-hunk" data-hunk="' + hi + '">이 변경 구간 ' + (h.lines.length - DIFF_HUNK_CAP) + '줄 더 — 펼치기</button></td></tr>';
    });
    var cut = diff.truncated ? '<span class="tag warn">응답 상한으로 일부만 표시됨</span>' : '';
    return '<div class="dv">' + head + banner + '<div class="dscroll"><table class="dtab"><tbody>' + rows + '</tbody></table></div><div class="dfoot"><span>변경 구간 ' + diff.hunks_total + '개 · 전체 ' + num(diff.total_lines) + '줄 중 ' + shown + '줄 표시</span>' +
      '<button class="lnk" type="button" data-act="expand-all">구간 모두 펼치기</button>' + cut + '</div></div>';
  }
  function reviewFiles(rv, diff, ui) {
    var st = rv.stats, fs = rv.files, sel = ui.sel || (fs[0] && fs[0].path), folded = fs.filter(function (f) { return f.collapsed; }).length;
    var bar = KIND_ORDER.filter(function (k) { return st.by_kind[k]; }).map(function (k) { var b = st.by_kind[k]; return '<i class="' + k + '" style="flex:' + Math.max(1, b.add + b.del) + '"' + attr('title', KIND_NAME[k]) + '></i>'; }).join('');
    var legend = KIND_ORDER.filter(function (k) { return st.by_kind[k]; }).map(function (k) { var b = st.by_kind[k]; return '<span><i class="' + k + '" style="background:var(--' + KIND_VAR[k] + ')"></i>' + KIND_NAME[k] + ' ' + signed(b.add) + ' ' + minus(b.del) + '</span>'; }).join('');
    function row(f) {
      var p = splitPath(f.path), flags = '';
      if (f.in_scope === false) flags += '<span class="tag bad">▲ 명세 밖</span>';
      if (f.conflict) flags += '<span class="tag bad">▲ 충돌</span>';
      if (f.kind === 'ledger') flags += '<span class="tag warn">장부 — 승인이 반영</span>';
      if (f.generated) flags += '<span class="tag">병합 뒤 재생성</span>';
      var dim = f.collapsed && !ui.unfolded;
      return '<div class="frow' + (f.path === sel ? ' sel' : '') + (dim ? ' dim' : '') + '"' + attr('data-file', f.path) + ' role="button" tabindex="0"><span class="st ' + esc(f.status) + '"' + attr('title', FILE_STATUS[f.status] || f.status) + '>' + esc(f.status) + '</span>' +
        '<span class="pth"><span class="d">' + esc(p[0]) + '</span><span class="f">' + esc(p[1]) + '</span>' + (f.symbols.length ? '<span class="sy">' + esc(f.symbols.slice(0, 3).join(' · ')) + '</span>' : '') + '<span class="fl">' + flags + '</span></span>' +
        '<span class="cnt"><span class="a">' + signed(f.add) + '</span><br><span class="r">' + minus(f.del) + '</span></span></div>';
    }
    var main = fs.filter(function (f) { return !f.collapsed; }).map(row).join('');
    var fold = fs.filter(function (f) { return f.collapsed; });
    if (fold.length) main += '<div class="fgroup"><b>접힘 ' + folded + '</b> 리뷰 대상이 아닌 변경 — 장부·자동 생성 <button class="lnk" type="button" data-act="unfold">' + (ui.unfolded ? '다시 접기' : '펼치기') + '</button></div>' + fold.map(row).join('');
    var selFile = fs.filter(function (f) { return f.path === sel; })[0] || fs[0];
    return section('h-f', '변경 파일', st.files + '개 · ' + signed(st.add) + ' ' + minus(st.del), '무엇이 바뀌었나 — 명세 밖·충돌이 맨 위, 장부·생성은 접힘', '',
      '<div class="card"><div class="fd"><div class="flist"><div class="kbar" role="img" aria-label="종류별 변경량">' + bar + '</div><div class="klegend">' + legend + '</div>' + main + '</div>' +
      (selFile ? diffPane(rv, selFile, diff, ui) : '<div class="dv"><div class="dnote">변경 파일 없음</div></div>') + '</div></div>');
  }
  function ackText(code, rv) {
    if (code === 'scope_out_of_spec') return '명세 밖 파일 ' + rv.scope.out_of_scope + '개를 확인했다';
    if (code === 'closes_parent') return '이 승인으로 부모 ' + esc(String(rv.issue.parent && rv.issue.parent.ref || '').split('#').pop()) + ' 도 종결됨을 확인했다';
    if (code === 'merge_behind') return '대상 ' + esc(rv.merge.target) + ' 이(가) ' + rv.merge.behind + '커밋 앞선 것을 확인했다';
    return esc(code);
  }
  function decisionPanel(rv, ui) {
    var labels = ui.labels || {}, rvw = rv.review, act = {}, w = !!ui.write;
    rv.actions.forEach(function (a) { act[a.id] = a; });
    var iss = rv.issue, par = iss.parent, close = iss.close_plan, openState = rvw.state === 'ready' || rvw.state === 'partial';
    var authName = lab(labels, 'authority', rvw.authority), reason0 = String(rvw.authority_reason || '').split(' → ')[0];
    var auth = '<div class="auth"><b>' + esc(authName) + (rvw.authority === 'human' ? ' 승인 필요 (H)' : ' 전결 범위 (C)') + '</b> — ' + esc(reason0) + '.' + (rvw.authority === 'human' ? '' : ' 사람이 대신 승인해도 된다(승인자로 기록).') + '</div>';
    var side2 = '<div class="card panel2"><dl class="kv"><dt>Issue</dt><dd><span class="mono" style="color:var(--accent);font-weight:650">' + esc(iss.ref) + '</span> · ' + esc(iss.section) + '</dd><dt>배분</dt><dd class="mono">' + esc(shortId(rv.job.job_id)) + '</dd></dl></div>';
    if (!openState) {
      var d = rvw.decided;
      return '<div class="card dp"><h2>' + esc(lab(labels, 'review_state', rvw.state)) + '</h2>' + auth +
        (d ? '<div class="fine">' + esc(d.by) + ' 가 <b>' + esc({ approve: '승인', reject: '반려', reassign: '재배분' }[d.action] || d.action) + '</b> · ' + esc(fmtAgo(d.ts, ui.now)) + (d.merge_sha ? ' · 병합 <span class="mono">' + esc(sha7(d.merge_sha)) + '</span>' : '') + (d.note ? '<br>' + esc(d.note) : '') + '</div>' : '') +
        '<div class="fine">읽기 전용 — 이 건은 더 처리할 일이 없다.</div></div>' + side2;
    }
    var ap = act.approve || { enabled: false, requires_ack: [] }, canAp = !!ap.enabled, parts = String(ap.reason || '').split(' · ').filter(Boolean);
    var steps = '';
    if (canAp) {
      var m = rv.merge;
      steps = '<ol class="steps"><li><span class="n">1</span><span><span class="t">' + esc(m.target) + ' 에 병합</span><span class="d">' + esc(METHOD_NAME[m.method] || m.method) + ' · 충돌 없음' + (m.regen.length ? ' · 병합 뒤 <code>' + esc(m.regen[0]) + '</code> 재생성' : '') + '</span></span></li>' +
        '<li><span class="n">2</span><span><span class="t">장부 반영</span><span class="d">이 승인은 장부를 바꾸지 않는다(D-R2)' + (m.ledger_apply.length ? ' — <code>' + esc(m.ledger_apply[0]) + '</code> 변경은 반영 안 됨' : '') + ' · ' + esc(String(iss.ref).split('#').pop()) + ' ' + esc(iss.section) + ' → ' + esc(close.move_to) + ' 는 <code>' + esc(String(close.tool).split(' ')[0]) + '</code> 로 별도 반영</span></span></li>' +
        '<li><span class="n">3</span><span><span class="t">격리 정리</span><span class="d">worktree 와 브랜치 제거 — 병합 커밋으로 복구 가능</span></span></li>' +
        '<li><span class="n">4</span><span><span class="t">배분 종결</span><span class="d">sweep 이 완료를 대조해 닫음 · ' + esc(rv.job.src_title) + ' 인박스에 완료 통지</span></span></li></ol>';
    }
    var parentLine = '';
    if (par) parentLine = close.closes_parent
      ? '<div class="fine warn"><b>이 승인으로 부모 ' + esc(String(par.ref).split('#').pop()) + ' 도 종결됩니다</b> — 마지막 열린 서브 이슈</div>'
      : '<div class="fine">부모 <b>' + esc(String(par.ref).split('#').pop()) + '</b> 는 ' + par.open_children.map(esc).join(' · ') + ' 가 끝나야 종결 — <b>이 승인으로는 닫히지 않는다.</b></div>';
    var why = canAp ? '' : '<div class="why" id="why-approve"><b>승인 버튼이 꺼진 이유</b><ul>' + (parts.length ? parts : ['사유 없음']).map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul></div>';
    var writeWhy = w ? '' : (ui.writeReason
      ? '<div class="why mute" id="why-write"><b>결정은 읽기 전용</b>' + esc(ui.writeReason) + ' 지금은 검토만 가능하다.</div>'
      : '<div class="why mute" id="why-write"><b>결정 쓰기 미연결</b>쓰기 세션(D-R1 인증)을 받지 못함 — 지금은 검토만 가능하다. 아무것도 바꾸지 않는다.</div>');
    var rea = act.reassign || { enabled: false }, sug = rea.suggested_note || '';
    var acks = (ap.requires_ack || []).map(function (c) { return '<label class="ack"><input type="checkbox" data-ack value="' + esc(c) + '"> ' + ackText(c, rv) + '</label>'; }).join('');
    function btn(id, text, cls, kbd) {
      var a = act[id] || { enabled: false }, off = !w || !a.enabled;
      var desc = !a.enabled && id === 'approve' ? 'why-approve' : (!w ? 'why-write' : '');
      return '<button class="btn' + (cls ? ' ' + cls : '') + '" type="button" data-decide="' + id + '"' + (off ? ' disabled aria-disabled="true"' : '') + (off && desc ? ' aria-describedby="' + desc + '"' : '') + '>' + text + (kbd ? '<span class="kbd">⌘↵</span>' : '') + '</button>';
    }
    var primaryApprove = canAp;
    var acts = '<div class="acts">' + (primaryApprove ? btn('approve', '승인 · 병합', 'primary', true) : btn('reassign', '재배분 (같은 워커 · worktree 유지)', 'primary', true)) +
      '<div class="row2b">' + (primaryApprove ? btn('reassign', '재배분…') : btn('approve', '승인 · 병합')) + btn('reject', '반려…', 'danger') + '</div></div>';
    var noteField = '<textarea class="note' + (!primaryApprove && sug ? ' filled' : '') + '" id="note" rows="' + (primaryApprove ? 2 : 5) + '"' + attr('placeholder', primaryApprove ? '메모(선택) — 재배분·반려는 필수' : '메모 — 재배분·반려는 필수') + '>' + (!primaryApprove ? esc(sug) : '') + '</textarea>';
    var head = '<h2>' + (canAp ? '승인하면 ' + chip('working', '✓', '승인 가능') : '승인할 수 없음 ' + chip('blocked', '▲', '막힘')) + '</h2>';
    return '<div class="card dp">' + head + auth + why + steps + parentLine + writeWhy + acks + noteField + acts +
      '<div class="fine"><b>반려하면 격리 worktree·브랜치를 정리</b>한다. 고쳐서 이어가려면 반려 대신 재배분을 쓴다.</div>' +
      '<div id="outcome" role="status"></div></div>' + side2;
  }
  function reviewHtml(rv, diff, ui) {
    ui = ui || {};
    var nowSec = ui.now || Math.floor(Date.now() / 1000), labels = ui.labels || {};
    var note = '';
    if (rv.isolation && rv.isolation.exists === false) note = '<div class="degraded" role="alert">⚠ 격리 worktree 가 없음 — 브랜치·worktree 가 사라져 승인할 수 없다</div>';
    var bc = '<div class="bc"><a href="' + esc(urlOf({ view: 'flow', flow: 'open', orgf: 'formed', kind: 'dispatch', since: '3d' })) + '" data-view="flow">흐름</a><span>›</span><a href="' + esc(urlOf({ view: 'review' })) + '" data-act="open-reviews">격리 결과 리뷰</a><span>›</span><span class="mono">' + esc(shortId(rv.job.job_id)) + '</span></div>';
    return { main: bc + note + reviewHead(rv, nowSec, labels) + verdictCells(rv) + reviewTests(rv, nowSec) + reviewFiles(rv, diff, ui), side: decisionPanel(rv, ui) };
  }
  function reviewListHtml(list, labels, nowSec) {
    var rows = (list && list.rows) || [], c = (list && list.counts) || {};
    var body = rows.length ? '<ul class="list">' + rows.map(function (r) {
      var t = LIST_TESTS[r.tests] || ['off', '·'], mg = LIST_MERGE[r.merge] || ['off', '·'];
      return '<li><a class="rvrow" href="' + esc(urlOf({ view: 'review', job: r.job_id })) + '"' + attr('data-review-job', r.job_id) + '><div class="row1"><span class="ref mono">' + esc(r.issue_ref) + '</span><b' + attr('title', r.title) + '>' + esc(r.title) + '</b>' +
        (r.h_class ? plain('blocked', '▲ ' + lab(labels, 'h_class', r.h_class)) : '') + plain('off', lab(labels, 'authority', r.authority)) + '</div>' +
        '<div class="row2">' + plain(t[0], t[1] + ' 테스트 ' + (r.tests === 'pass' ? r.tests_total + '행 ' : '') + LIST_TESTS_TXT[r.tests]) + plain(mg[0], mg[1]) + '<span class="sz">' + r.files + '파일 ' + signed(r.add) + ' ' + minus(r.del) + '</span>' +
        '<span class="tm">' + esc(fmtAgo(r.ready_ts, nowSec)) + ' 도착 · ' + esc(r.dst_title) + '</span></div>' + (r.report_line ? '<div class="row3">' + esc(r.report_line) + '</div>' : '') + '</a></li>';
    }).join('') + '</ul>' : '<div class="empty">승인할 격리 결과 없음</div>';
    return section('h-rv', '격리 결과 리뷰', (c.ready != null ? c.ready : rows.length) + '건', '끝난 일을 확인하고 병합 — 기다린 시간이 긴 순', '', '<div class="card">' + body + '</div>');
  }
  function decisionRequest(rv, action, form) {
    form = form || {};
    var note = String(form.note == null ? '' : form.note).trim();
    var key = form.key || ('k-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10));
    var req = { action: action, expected_head: rv.isolation.head_sha, idempotency_key: key, ack: (form.ack || []).slice(), note: note || null, reassign_to: form.reassign_to || null, actor: 'human' };
    if (form.retry) req.retry = form.retry;
    return req;
  }
  function decisionOutcome(status, body) {
    var err = body && body.error, code = err && err.code, msg = (err && (err.message || err.code)) || ('HTTP ' + status);
    if (status === 409 && code === 'head_moved') return { kind: 'reload', text: '새 커밋 도착 — 다시 보기. 아무것도 실행되지 않았다' };
    if (status === 409) return { kind: 'reload', text: '이미 처리됨 — 결과 보기' };
    if (status === 501) return { kind: 'unavailable', text: '결정 실행기 미연결 — 아무것도 바뀌지 않았다' };
    if (status >= 400 || status === 0) return { kind: 'error', text: String(msg) };
    var st = body && body.state;
    if (st === 'partial') {
      var bad = ((body.steps || []).filter(function (s) { return s.state === 'failed'; })[0]) || null;
      return { kind: 'partial', retry: bad ? bad.id : null, text: '일부 실패 — ' + (bad ? (STEP_NAME[bad.id] || bad.id) + ' 단계 재시도(' + bad.id + '): ' + (bad.detail || '') : '실패 단계 확인') };
    }
    if (st === 'rejected') return { kind: 'done', next: body.next_job || null, text: body.keep_until ? '반려됨 — 브랜치는 7일 보관' : '반려됨 — 격리 worktree·브랜치 정리됨' };
    if (st === 'reassigned') return { kind: 'done', next: body.next_job || null, text: '재배분됨 — 새 배분으로 이어짐' };
    return { kind: 'done', next: body.next_job || null, text: '병합됨' };
  }

  // ── API: ETag/304 · 오류 봉투 ───────────────────────────────────────────
  function makeApi(fetchFn) {
    var etags = {}, cache = {};
    async function get(url, retried) {
      try {
        var h = {};
        if (etags[url] && cache[url]) h['If-None-Match'] = etags[url];
        var r = await fetchFn(url, { headers: h, cache: 'no-store' });
        if (r.status === 304) {
          if (cache[url]) return { status: 304, body: cache[url], notModified: true, error: null };
          if (!retried) { delete etags[url]; return get(url, true); }
        }
        var body = null;
        try { body = await r.json(); } catch (e) { body = null; }
        if (!r.ok) return { status: r.status, body: body, notModified: false, error: (body && body.error) || { code: 'http-' + r.status, message: 'HTTP ' + r.status } };
        var et = r.headers && r.headers.get && r.headers.get('ETag');
        if (et) { etags[url] = et; cache[url] = body; }
        return { status: r.status, body: body, notModified: false, error: null };
      } catch (e) {
        return { status: 0, body: null, notModified: false, error: { code: 'network', message: String((e && e.message) || e) } };
      }
    }
    return { get: get };
  }

  // ── 부트 ────────────────────────────────────────────────────────────────
  function tpl(t, k, v) { return String(t || '').replace('{' + k + '}', encodeURIComponent(v == null ? '' : v)); }
  function metaContent(doc, name) { var m = doc.querySelector('meta[name="' + name + '"]'); return m ? m.content : ''; }

  function boot(env) {
    var doc = env.document, api = makeApi(env.fetch), loc = env.location;
    var $ = function (id) { return doc.getElementById(id); };
    var st = { route: routeOf(loc.search, loc.hash), v2: null, view: null, ledger: null, flowList: null, flow: null, org: null, bot: null, tab: 'overview',
      expandMy: false, showSystem: false, meetingOnly: false, seq: null, opener: null, err: '',
      review: null, reviewDiff: null, reviewList: null, sel: '', unfolded: false, expandAll: false, expandedHunks: {} };
    var timer = null, gen = 0;
    var nowSec = function () { return Math.floor((env.now ? env.now() : Date.now()) / 1000); };

    function scopeQuery() { return st.route.prj && st.route.prj !== 'hq' ? '&prj=' + encodeURIComponent(st.route.prj) : ''; }
    function subUrl(kind, key) { var l = (st.v2 && st.v2.links) || {}; return tpl(l[kind], kind === 'bot' ? 'bot_id' : 'job_id', key); }
    function ledgerUrl(r, extra) {
      var base = (((st.v2 && st.v2.links) || {}).ledger || '').split('?')[0];       // 경로는 서버가 준 links 템플릿만 — 하드코딩 폴백 없음
      var p = ['kind=' + r.kind, 'limit=50'];
      if (r.status) p.push('status=' + r.status);
      if (r.since === 'all') p.push('since=0'); else if (r.since === '7d') p.push('since=' + (nowSec() - 7 * 86400));
      if (r.q) p.push('q=' + encodeURIComponent(r.q));
      return base + '?' + p.concat(extra || []).join('&');
    }

    function paintChrome() {
      var c = st.v2 && st.v2.counts;
      $('rail').innerHTML = railHtml(st.route.view, c, st.v2 ? '갱신 ' + fmtAgo(st.v2.generated, nowSec()).replace(' 전', ' 전') + ' · 실시간(SSE)' : '');
      $('topbar').innerHTML = topbarHtml(st.route.view, st.v2, st.route);
      $('banner').innerHTML = bannerHtml(st.v2 && st.v2.error ? st.v2 : (st.v2 && st.v2.stale ? st.v2 : null), nowSec(), st.err);
      doc.title = '핀봇 · ' + VIEW_NAME[st.route.view];
    }
    function paintView() {
      var v = $('view'), r = st.route, v2 = st.v2;
      if (!v2) { v.className = 'page'; v.innerHTML = '<div class="loading">불러오는 중…</div>'; return; }
      if (v2.error && !(v2.my_turn)) { v.className = 'page'; v.innerHTML = degradedCard('핀봇 화면', v2.error.message); return; }
      if (r.view === 'now') { var n = nowHtml(v2, st); v.className = 'page two'; v.innerHTML = '<div class="col">' + n.main + '</div><aside class="side">' + n.side + '</aside>'; }
      else if (r.view === 'flow') { v.className = 'page'; v.innerHTML = flowHtml(st.flowList, st.flow, v2.labels, r.job, r.flow); }
      else if (r.view === 'review') {
        var rl = (v2.links || {});
        if (!r.job) { v.className = 'page'; v.innerHTML = st.reviewList ? (st.reviewList.error ? degradedCard('검토 대기 목록', st.reviewList.error.message) : reviewListHtml(st.reviewList, v2.labels, nowSec())) : '<div class="loading">불러오는 중…</div>'; }
        else if (!rl.review) { v.className = 'page'; v.innerHTML = degradedCard('격리 결과 리뷰', '서버 links 에 review 템플릿이 없음'); }
        else if (!st.review) { v.className = 'page'; v.innerHTML = '<div class="loading">불러오는 중…</div>'; }
        else if (st.review.error && !st.review.job) { v.className = 'page'; v.innerHTML = degradedCard('격리 결과 리뷰', (st.review.error.message || st.review.error.code)); }
        else {
          var rh = reviewHtml(st.review, st.reviewDiff, { sel: st.sel, now: nowSec(), labels: v2.labels, write: !!(st.write && st.write.writable), writeReason: st.write && st.write.reason, unfolded: st.unfolded, expandAll: st.expandAll, expandedHunks: st.expandedHunks });
          v.className = 'page rv'; v.innerHTML = '<div class="col">' + rh.main + '</div><aside class="side">' + rh.side + '</aside>';
        }
      }
      else if (r.view === 'org') { v.className = 'page two'; v.innerHTML = orgHtml(v2.teams, st.org, v2.labels, r.prj, r.orgf); }
      else { v.className = 'page'; v.innerHTML = ledgerHtml(st.ledger, r, v2.labels); }
    }
    function paintDrawer() {
      var d = $('drawer');
      if (!st.route.bot) { d.innerHTML = ''; if (st.opener && st.opener.focus) st.opener.focus(); st.opener = null; return; }
      d.innerHTML = drawerHtml(st.bot, st.v2 ? st.v2.labels : {}, st.tab);
    }
    function paintAll() { paintChrome(); paintView(); paintDrawer(); }

    async function loadV2() {
      var res = await api.get(BASE + '.json?v=2' + scopeQuery());
      if (res.error && !res.body) { st.err = '연결 문제 — ' + res.error.message + ' (마지막 화면 유지)'; if (!st.v2) st.v2 = { error: res.error, labels: {}, counts: {} }; return; }
      st.err = '';
      st.v2 = res.body;
    }
    async function loadView() {
      var r = st.route, labels = st.v2 && st.v2.labels;
      if (!st.v2 || !st.v2.labels || !st.v2.links) return;
      if (r.view === 'flow') {
        var lq = { kind: 'dispatch', status: 'open,blocked,deferred', since: r.flow === 'open' ? 'all' : r.flow === 'recent' ? '3d' : 'all', q: '' };
        if (r.flow === 'all') lq.status = '';
        var lres = await api.get(ledgerUrl(lq));
        st.flowList = lres.error && !lres.body ? { error: lres.error, rows: [] } : lres.body;
        if (st.flowList && st.flowList.rows) st.flowList.rows = st.flowList.rows.slice(0, 100);
        if (r.job) { var f = await api.get(subUrl('flow', r.job)); st.flow = f.error && !f.body ? { error: f.error } : f.body; } else st.flow = null;
      } else if (r.view === 'review') {
        var links = st.v2.links || {};
        if (!r.job) {
          if (!links.reviews) { st.reviewList = { error: { message: 'links.reviews 없음' }, rows: [] }; }
          else { var rr = await api.get(links.reviews); st.reviewList = rr.error && !rr.body ? { error: rr.error, rows: [] } : rr.body; }
          st.review = null; st.reviewDiff = null;
        } else if (links.review) {
          var rv0 = await api.get(tpl(links.review, 'job_id', r.job));
          st.review = rv0.error && !rv0.body ? { error: rv0.error } : rv0.body;
          await loadWrite();
          if (st.review && st.review.files) {
            var paths = st.review.files.map(function (f) { return f.path; });
            if (paths.indexOf(st.sel) < 0) { var firstMain = st.review.files.filter(function (f) { return !f.collapsed; })[0] || st.review.files[0]; st.sel = firstMain ? firstMain.path : ''; }
            await loadDiff();
          } else st.reviewDiff = null;
        }
      } else if (r.view === 'org') {
        if (r.prj) { var key = r.prj === 'hq' ? '' : r.prj; var o = await api.get(tpl((st.v2.links || {}).org, 'prj', key)); st.org = o.error && !o.body ? { error: o.error } : o.body; } else st.org = null;
      } else if (r.view === 'ledger') {
        var res = await api.get(ledgerUrl(r));
        st.ledger = res.error && !res.body ? { error: res.error, rows: [] } : res.body;
      }
      void labels;
    }
    async function loadWrite() {
      // D-R1 — 쓰기 가능 여부·CSRF 토큰은 서버가 정한다(루프백+같은 origin 일 때만 토큰). 못 받으면 읽기 전용으로 둔다
      var links = (st.v2 && st.v2.links) || {};
      st.write = { writable: false, reason: null };
      if (!links.review_session) return;
      try {
        var res = await env.fetch(links.review_session, { cache: 'no-store' });
        var b = await res.json();
        if (b && typeof b.writable === 'boolean') st.write = b;
      } catch (e) { st.write = { writable: false, reason: '쓰기 세션 조회 실패: ' + (e && e.message || e) + '.' }; }
    }
    async function loadDiff() {
      var links = (st.v2 && st.v2.links) || {};
      if (!st.sel || !links.review_diff || !st.route.job) { st.reviewDiff = null; return; }
      var d = await api.get(tpl(tpl(links.review_diff, 'job_id', st.route.job), 'path', st.sel));
      st.reviewDiff = d.body || (d.error ? { error: d.error } : null);                 // 오류 봉투도 그대로 — diffPane 이 사유를 보인다
    }
    async function decide(action, retry) {
      var links = (st.v2 && st.v2.links) || {}, rv = st.review, out = $('outcome');
      if (!(st.write && st.write.writable && st.write.token) || !rv || !links.review_decision) return;
      var note = $('note'), acks = [].slice.call(doc.querySelectorAll('[data-ack]')).filter(function (c) { return c.checked; }).map(function (c) { return c.value; });
      var req = decisionRequest(rv, action, { note: note ? note.value : '', ack: acks, retry: retry });
      var res = await env.fetch(tpl(links.review_decision, 'job_id', st.route.job), { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-FBot-CSRF': st.write.token }, body: JSON.stringify(req) });
      var body = null; try { body = await res.json(); } catch (e) { body = null; }
      if (res.status === 403 && body && body.error && body.error.code === 'write_forbidden') await loadWrite();     // 토큰 만료(hub 재기동)·출처 변경 — 세션을 다시 받는다
      var oc = decisionOutcome(res.status, body);
      if (out) out.innerHTML = '<div class="why"><b>' + esc(oc.text) + '</b></div>';
      if (oc.kind === 'reload') return refresh(true);
      if (oc.kind === 'done') return oc.next ? go({ job: oc.next }) : go({ view: 'flow', job: '' });
    }
    async function loadBot() {
      if (!st.route.bot || !st.v2 || !st.v2.links) { st.bot = null; return; }
      var b = await api.get(subUrl('bot', st.route.bot));
      st.bot = b.error && !b.body ? { error: b.error } : (b.error ? { error: b.error } : b.body);
    }
    async function refresh(full) {
      var my = ++gen;
      await loadV2();
      if (my !== gen) return;
      if (full || st.v2) { await loadView(); await loadBot(); }
      if (my !== gen) return;
      var seq = st.v2 && st.v2.seq;
      paintAll();
      st.seq = seq;
    }
    function go(patch, replace) {
      st.route = Object.assign({}, st.route, patch);
      if (patch.view && patch.view !== 'ledger') { /* 뷰를 옮기면 원장 누적 쪽 초기화 */ }
      var u = urlOf(st.route);
      if (env.history) { if (replace) env.history.replaceState({}, '', u); else env.history.pushState({}, '', u); }
      return refresh(true);
    }
    function openBot(id) {
      st.opener = doc.activeElement || null; st.tab = 'overview';
      st.route.bot = id;
      if (env.history) env.history.pushState({}, '', urlOf(st.route));
      return refresh(true);
    }
    function closeDrawer() {
      st.route.bot = ''; st.bot = null;
      if (env.history) env.history.pushState({}, '', urlOf(st.route));
      paintDrawer();
    }
    async function more(before) {
      var res = await api.get(ledgerUrl(st.route, ['before=' + encodeURIComponent(before)]));
      if (res.body && res.body.rows) {
        var prev = st.ledger || { rows: [] };
        st.ledger = Object.assign({}, res.body, { rows: prev.rows.concat(res.body.rows) });
        paintView();
      } else { st.err = '다음 쪽을 불러오지 못함'; paintChrome(); }
    }

    function onClick(e) {
      var t = e.target && e.target.closest ? e.target : null;
      if (!t) return;
      var el = t.closest('[data-act],[data-set],[data-view],[data-bot],[data-tab],[data-team],[data-flow],[data-job],[data-file],[data-decide],[data-review-job]');
      if (!el) return;
      var act = el.getAttribute('data-act');
      if (act === 'answer') return;                                   // 링크 그대로 열림
      var stop = function () { if (e.preventDefault) e.preventDefault(); };
      if (act === 'close-drawer') { stop(); return closeDrawer(); }
      if (act === 'expand-my') { st.expandMy = true; return paintView(); }
      if (act === 'show-system') { st.showSystem = true; return paintView(); }
      if (act === 'feed-meeting') { st.meetingOnly = !st.meetingOnly; return paintView(); }   // prj1 Issue729
      if (act === 'more') return more(el.getAttribute('data-before'));
      if (act === 'open-reviews') { stop(); return go({ view: 'review', job: '', bot: '' }); }
      if (act === 'unfold') { st.unfolded = !st.unfolded; return paintView(); }
      if (act === 'expand-all') { st.expandAll = true; return paintView(); }
      if (act === 'expand-hunk') { st.expandedHunks[el.getAttribute('data-hunk')] = true; return paintView(); }
      if (act === 'reload-review') { stop(); return refresh(true); }
      var rj = el.getAttribute('data-review-job');
      if (rj) { stop(); st.sel = ''; st.expandAll = false; st.expandedHunks = {}; return go({ view: 'review', job: rj, bot: '' }); }
      var df = el.getAttribute('data-file');
      if (df) { st.sel = df; st.expandAll = false; st.expandedHunks = {}; return loadDiff().then(paintView); }
      var dc = el.getAttribute('data-decide');
      if (dc) { stop(); return decide(dc); }
      if (act === 'theme') { var r = doc.documentElement; r.dataset.theme = r.dataset.theme === 'dark' ? 'light' : 'dark'; return; }
      if (act === 'open-flow') { stop(); return go({ view: 'flow', job: el.getAttribute('data-job'), bot: '' }); }
      var set = el.getAttribute('data-set');
      if (set) { stop(); var kv = set.split('='), p = {}; p[kv[0]] = kv[1]; return go(p); }
      var tab = el.getAttribute('data-tab');
      if (tab) { stop(); st.tab = tab; return paintDrawer(); }
      var bot = el.getAttribute('data-bot');
      if (bot) { stop(); return openBot(bot); }
      var team = el.getAttribute('data-team');
      if (team) { stop(); return go({ view: 'org', prj: team }); }
      var fl = el.getAttribute('data-flow');
      if (fl) { stop(); return go({ job: fl }); }
      var view = el.getAttribute('data-view');
      if (view) { stop(); var q = el.getAttribute('data-q'); return go({ view: view, job: '', bot: '', q: q || '', since: q ? 'all' : st.route.since }); }
      var job = el.getAttribute('data-job');
      if (job) { stop(); return go({ view: 'flow', job: job, bot: '' }); }
    }
    function onKey(e) {
      if (e.key === 'Escape' && st.route.bot) { closeDrawer(); return; }
      var tag = e.target && e.target.tagName;
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
      if (e.key === '/') { var q = $('q'); if (q && q.focus) { if (e.preventDefault) e.preventDefault(); q.focus(); } return; }
      if (st.gPending) {
        var m = { n: 'now', f: 'flow', o: 'org', l: 'ledger' }[String(e.key).toLowerCase()];
        st.gPending = false;
        if (m) go({ view: m, job: '', bot: '' });
        return;
      }
      if (String(e.key).toLowerCase() === 'g') st.gPending = true;
    }
    function onChange(e) {
      var t = e.target;
      if (t && t.id === 'scope') go({ prj: t.value || '' });
    }
    function onSubmit(e) {
      if (e.target && e.target.id === 'search') { if (e.preventDefault) e.preventDefault(); var q = $('q'); go({ view: 'ledger', q: (q && q.value) || '', since: 'all', job: '', bot: '' }); }
    }
    function sse() {
      if (!env.EventSource) return;
      var cwd = metaContent(doc, 'fbot-sse-cwd'), tok = metaContent(doc, 'fbot-sse-token'), es;
      var again = function () { if (timer) env.clearTimeout(timer); timer = env.setTimeout(function () { refresh(false); }, 500); };    // 디바운스 500ms
      try {
        es = new env.EventSource('/events?cwd=' + encodeURIComponent(cwd) + '&token=' + encodeURIComponent(tok));
        es.addEventListener('fbot', again);
        es.onerror = function () { var live = $('live'); if (live) live.textContent = '재연결 중'; if (es.readyState === 2) env.setTimeout(sse, 5000); };
        es.onopen = function () { var live = $('live'); if (live) live.textContent = '실시간'; };
      } catch (e) { env.setTimeout(sse, 5000); }
      env.setTimeout(function poll() { refresh(false); env.setTimeout(poll, 30000); }, 30000);                    // SSE 폴백 30초 폴링(같으면 304)
    }

    doc.addEventListener('click', onClick);
    doc.addEventListener('keydown', onKey);
    doc.addEventListener('change', onChange);
    doc.addEventListener('submit', onSubmit);
    if (env.addEventListener) {
      env.addEventListener('popstate', function () { st.route = routeOf(loc.search, loc.hash); refresh(true); });
      env.addEventListener('hashchange', function () { var r = routeOf(loc.search, loc.hash); if (r.bot !== st.route.bot) { st.route.bot = r.bot; refresh(true); } });
    }
    paintAll();
    return refresh(true).then(function () { sse(); });
  }

  var api = {
    esc: esc, fmtAgo: fmtAgo, fmtDue: fmtDue, routeOf: routeOf, urlOf: urlOf, railHtml: railHtml, topbarHtml: topbarHtml, bannerHtml: bannerHtml,
    nowHtml: nowHtml, stuckGroups: stuckGroups, drawerHtml: drawerHtml, flowHtml: flowHtml, orgHtml: orgHtml, ledgerHtml: ledgerHtml, makeApi: makeApi, boot: boot,
    reviewHtml: reviewHtml, reviewListHtml: reviewListHtml, decisionRequest: decisionRequest, decisionOutcome: decisionOutcome
  };
  root.FbotMapUI = api;
  if (root.document && root.document.getElementById && root.document.getElementById('view') && root.fetch) {
    boot({ document: root.document, fetch: root.fetch.bind(root), EventSource: root.EventSource, location: root.location, history: root.history,
      setTimeout: root.setTimeout.bind(root), clearTimeout: root.clearTimeout.bind(root), addEventListener: root.addEventListener.bind(root) });
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
