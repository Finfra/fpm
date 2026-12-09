#!/usr/bin/env node
// Issue663_11_3 ⓑ 렌더 테스트 — assets/fbot-map/fbot-map.js 의 «격리 결과 리뷰» 순수 렌더 함수를 계약 fixture(fbot-review/1)로 검증한다.
//   Python 러너(test_fbot_review_ui_issue663_11_3.py)가 fixtures/fbot-review/ 골든과 v2(labels·links)를 JSON 으로 넘긴다.
//   브라우저 없이 vm 으로 로드 — DOM 이 없으면 FbotMapUI 만 노출하고 부트하지 않는 구조여야 한다.
//   실행: node test_fbot_review_ui_issue663_11_3.js <fbot-map.js> <fixtures.json>
//   종료: 0=전건 통과 · 1=실패. 마지막 줄 «결과: PASS n · FAIL m» 을 Python 러너가 합산한다.
'use strict';
const fs = require('fs');
const vm = require('vm');
const [jsPath, fxPath] = process.argv.slice(2);
const FX = JSON.parse(fs.readFileSync(fxPath, 'utf8'));
let PASS = 0, FAIL = 0;
function check(name, cond, detail) {
  if (cond) { PASS++; console.log('  ✓ ' + name); }
  else { FAIL++; console.log('  ✗ ' + name + (detail ? ' ' + String(detail).slice(0, 300) : '')); }
}
const clone = o => JSON.parse(JSON.stringify(o));
const count = (s, re) => (s.match(re) || []).length;
const idx = (s, k) => s.indexOf(k);

const ctx = { console, URLSearchParams, Date, Math, JSON, Promise, Map, Set, RegExp, Array, Object, String, Number, Boolean, Error,
  encodeURIComponent, decodeURIComponent, setTimeout: () => 0, clearTimeout() {} };
ctx.window = ctx; ctx.globalThis = ctx;
vm.createContext(ctx);
try { vm.runInContext(fs.readFileSync(jsPath, 'utf8'), ctx, { filename: 'fbot-map.js' }); }
catch (e) { console.log('  ✗ fbot-map.js 로드 예외: ' + e.message); console.log('\n결과: PASS 0 · FAIL 1'); process.exit(1); }
const U = ctx.FbotMapUI;
const need = ['reviewHtml', 'reviewListHtml', 'decisionRequest', 'decisionOutcome'];
check('FbotMapUI 리뷰 함수 4종 노출', !!U && need.every(k => typeof U[k] === 'function'), U && need.filter(k => typeof U[k] !== 'function'));
if (!U || !need.every(k => typeof U[k] === 'function')) { console.log('\n결과: PASS ' + PASS + ' · FAIL ' + FAIL); process.exit(1); }

const { ready, blocked, diffs, list, v2 } = FX;
const labels = v2.labels, now = ready.generated;
const sel = ready.files[0].path;
const R = (rv, diff, ui) => U.reviewHtml(rv, diff === undefined ? diffs[sel] : diff, Object.assign({ sel, now, labels }, ui || {}));

console.log('[라우트·레일]');
let r = U.routeOf('?ui=2&view=review&job=fbotdisp-1793273000-a1c9e2d4', '');
check('routeOf: view=review · job', r.view === 'review' && r.job === 'fbotdisp-1793273000-a1c9e2d4', JSON.stringify(r));
check('urlOf: review 뷰는 view·job 을 되돌려 줌', U.urlOf(r).includes('view=review') && U.urlOf(r).includes('job=fbotdisp-1793273000-a1c9e2d4'), U.urlOf(r));
check('routeOf: 알 수 없는 view 는 여전히 now', U.routeOf('?view=zzz', '').view === 'now');
const rail = U.railHtml('review', v2.counts);
check('레일: 리뷰는 5번째 항목이 아님(4뷰 유지) · 흐름이 활성', count(rail, /data-view="/g) === 4 && /data-view="flow"[^>]*aria-current="page"|aria-current="page"[^>]*data-view="flow"/.test(rail), rail);

console.log('[구획 순서 — 머리 → 판정 3칸 → 테스트 → 파일 · 우측 결정 패널]');
const ok = R(ready);
const m = ok.main;
check('{main, side} 반환', typeof m === 'string' && typeof ok.side === 'string');
check('순서: 머리 → 판정 → 테스트 → 변경 파일', idx(m, 'class="card rvhead"') >= 0 && idx(m, 'class="card rvhead"') < idx(m, 'class="verdict"')
  && idx(m, 'class="verdict"') < idx(m, 'id="h-t"') && idx(m, 'id="h-t"') < idx(m, 'id="h-f"'));
check('breadcrumb 흐름 › 격리 결과 리뷰 › job 끝 8자', /class="bc"/.test(m) && m.includes('a1c9e2d4') && m.includes('격리 결과 리뷰'));
check('머리: 이슈 ref · 제목 · 워커 · 브랜치→대상 · 워커 보고', m.includes(ready.job.issue_ref) && m.includes(ready.job.title) && m.includes(ready.job.dst_title)
  && m.includes(ready.isolation.branch) && m.includes(ready.isolation.base_branch) && m.includes(ready.job.report.text.slice(0, 20)));
check('판정 칸은 정확히 3개', count(m, /class="vc /g) === 3, count(m, /class="vc /g));
check('승인 가능 건: 3칸 모두 ok', count(m, /class="vc ok"/g) === 3, m.match(/class="vc [a-z]+"/g));
check('판정 칸 앵커: 칸 클릭 = 해당 구획으로 점프(href #h-t · #h-f)', m.includes('href="#h-t"') && m.includes('href="#h-f"'));

console.log('[판정 3칸 — 서버 값만 읽는다(R1·C7)]');
const bl = R(blocked, diffs[blocked.files[0].path], { sel: blocked.files[0].path }).main;
check('승인 불가 건: 테스트 bad · 병합 bad · 범위 warn', /class="vc bad"[\s\S]*?class="vc bad"[\s\S]*?class="vc warn"/.test(bl), bl.match(/class="vc [a-z]+"/g));
check('테스트 칸에 실패 행 수와 실패 행 이름', bl.includes('실패') && blocked.tests.rows.filter(x => x.result === 'fail').every(x => bl.includes(x.name)));
check('병합 칸에 충돌 파일 수', bl.includes('충돌') && bl.includes(String(blocked.merge.conflicts.length)));
const stale = clone(ready); stale.verdict.tests = 'stale'; stale.tests.tested_sha = 'deadbeef';
const st = R(stale).main;
check('verdict.tests=stale → 테스트 칸 warn · «오래됨» (화면이 sha 를 다시 대조하지 않고 서버 값을 읽음)', /class="vc warn"/.test(st) && st.includes('오래됨'), st.match(/class="vc [a-z]+"/g));
check('stale: 테스트 요약 줄에 tested_sha ≠ head 경고(▲ …에서 실행)', st.includes('deadbeef'.slice(0, 7)) && /▲[^<]*에서 실행/.test(st));
const none = clone(ready); none.tests = null; none.verdict.tests = 'none'; none.verdict.can_approve = false; none.verdict.blockers = ['tests_none'];
none.actions[0].enabled = false; none.actions[0].reason = '테스트 결과 없음';
const nn = R(none);
check('R3: tests=null → 테스트 칸은 통과가 아님(회색 «결과 없음»)', !/class="vc ok"[^>]*>\s*<span class="lbl">테스트/.test(nn.main) && nn.main.includes('테스트 결과 없음'), nn.main.match(/class="vc [a-z]+"/g));
check('R3: tests=null → 테스트 구획에 빈 표를 «통과» 처럼 그리지 않음', !/<table class="ttab">/.test(nn.main));

console.log('[테스트 구획]');
const tr = U.reviewHtml(blocked, diffs[blocked.files[0].path], { sel: blocked.files[0].path, now, labels }).main;
const failAt = tr.search(/<tr class="fail"/), firstTd = tr.search(/<tr class="/);
check('실패 행이 표 맨 위(서버 정렬을 화면이 바꾸지 않음)', failAt >= 0 && failAt === firstTd, [failAt, firstTd]);
check('실패 발췌 노출(fail_excerpt)', blocked.tests.rows.filter(x => x.fail_excerpt).every(x => tr.includes(U.esc(x.fail_excerpt.split('\n')[0]).slice(0, 30))));
const redObs = ready.tests.rows.filter(x => x.red_first === 'observed').length;
check('◉ red 먼저 확인 — observed 행에만', count(m, /◉ red 먼저 확인/g) === redObs && redObs >= 1, [count(m, /◉ red 먼저 확인/g), redObs]);
const decl = clone(ready); decl.tests.rows.forEach(x => { if (x.red_first === 'observed') x.red_first = 'declared'; });
check('declared 는 표시하지 않음(보고서에만 있는 red)', !/◉ red 먼저 확인/.test(R(decl).main));
check('신규/회귀 구분 칩 · 결과 칩(색+모양+글자)', m.includes('신규') && m.includes('회귀') && /class="chip working[^"]*"><span class="sh" aria-hidden="true">✓<\/span>통과/.test(m));
check('증적(evidence)은 «보고» 임을 구분한 회색 목록(검증된 사실 아님)', ready.tests.evidence.every(e => m.includes(U.esc(e).slice(0, 12))) && /class="ev"/.test(m));

console.log('[변경 파일·diff]');
const fm = m.slice(idx(m, 'id="h-f"'));
check('파일 행 수 = 접히지 않은 파일 + 접힘 파일', count(fm, /class="frow/g) === ready.files.length, count(fm, /class="frow/g));
const folded = ready.files.filter(f => f.collapsed).length;
check('접힘 줄 «접힘 N» 에 개수 + 펼치는 길(R3)', fm.includes('접힘 ' + folded) && /data-act="unfold"/.test(fm), fm.match(/접힘[^<]*/g));
check('장부 파일 — «장부 — 승인이 반영» 표지(병합 대상 아님)', /장부 — 승인이 반영/.test(fm));
check('자동 생성 파일 — «병합 뒤 재생성» 표지', /병합 뒤 재생성/.test(fm));
check('종류별 막대 + 범례', /class="kbar"/.test(fm) && /class="klegend"/.test(fm));
check('파일 행은 diff 선택 훅(data-file) 보유 · 선택 행 1개', count(fm, /data-file="/g) === ready.files.length && count(fm, /class="frow[^"]*\bsel\b/g) === 1);
check('명세 밖·충돌 표지(blocked)', /▲ 명세 밖/.test(bl) && /▲ 충돌/.test(bl));
const srvPath = ready.files.find(f => /server\.py$/.test(f.path)).path;
const sm = R(ready, diffs[srvPath], { sel: srvPath }).main;
check('+/− 기호 열 + 줄 번호 2열 + 구간 머리글 @@ (삭제 줄이 있는 server.py 선택)', /class="mk">\+</.test(sm) && /class="mk">−</.test(sm) && /class="ln"/.test(sm) && /@@ -\d+,\d+ \+\d+,\d+ @@/.test(sm));
check('+/− 줄은 배경 클래스(add·del)도 가짐 — 색만으로 구분하지 않음(기호 열 병행)', /<tr class="add">/.test(sm) && /<tr class="del">/.test(sm));
const dd = diffs[sel];
const bigSrv = diffs[srvPath].hunks.find(h => h.lines.length > 20);
check('(전제) fixture 에 20줄 넘는 구간이 있음 — 상한 검사가 공허하지 않게', !!bigSrv);
check('구간 20줄 상한 + «N줄 더 — 펼치기»', !!bigSrv && new RegExp((bigSrv.lines.length - 20) + '줄 더 — 펼치기').test(sm) && /data-act="expand-hunk"/.test(sm)
  && count(sm, /<tr class="(?:add|del| )?"><td class="ln">\d*<\/td><td class="ln">\d*<\/td><td class="mk">[+−]?<\/td>/g) <= diffs[srvPath].hunks.reduce((a, h) => a + Math.min(20, h.lines.length), 0));
const exp = R(ready, diffs[srvPath], { sel: srvPath, expandAll: true }).main;
check('구간 모두 펼치기 → 펼치기 줄 0', !/줄 더 — 펼치기/.test(exp.slice(idx(exp, 'id="h-f"'))));
check('푸터: 변경 구간 N개 · 전체 M줄 중 K줄 표시', new RegExp('변경 구간 ' + dd.hunks_total + '개 · 전체 [\\d,]+줄 중 \\d+줄 표시').test(fm), fm.match(/변경 구간[^<]*/g));
const noDiff = R(ready, null).main;
check('diff 본문 로딩 전: 전체 스피너 없이 파일 목록 + «불러오는 중» 한 줄', /diff 를 불러오는 중/.test(noDiff) && count(noDiff, /class="frow/g) === ready.files.length);
const xss = clone(dd); xss.hunks[0].lines[0].s = '<img src=x onerror=alert(1)>'; xss.hunks[0].header = '"><script>x</script>';
const xs = R(ready, xss).main;
check('XSS: diff 줄·머리글 이스케이프', !/<img src=x/.test(xs) && !/<script>x/.test(xs) && xs.includes('&lt;img src=x'));
const moved = clone(dd); moved.head_sha = 'cafebabe';
check('diff.head_sha ≠ 요약 head_sha → «새 커밋 도착 — 다시 보기» 띠', /새 커밋 도착 — 다시 보기/.test(R(ready, moved).main) && !/새 커밋 도착/.test(m));
const bin = clone(ready); bin.files[0].binary = true; const bd = { path: sel, head_sha: ready.isolation.head_sha, hunks: [], hunks_total: 0, total_lines: 0, truncated: false, binary: true };
check('이진 파일: 본문 없음 안내', /이진 파일/.test(R(bin, bd).main));
const derr = { schema: 'fbot-review/1', error: { code: 'diff_unavailable', message: '이 경로의 diff 원천이 없음' } };
let dem = ''; try { dem = R(ready, derr).main; } catch (e) { dem = 'EXC ' + e.message; }
check('diff 응답이 error 봉투여도 화면이 죽지 않고 사유 표시(파일 목록은 유지)', /이 파일의 diff 를 불러올 수 없음/.test(dem) && dem.includes('diff 원천이 없음') && count(dem, /class="frow/g) === ready.files.length, dem.slice(0, 120));
const tru = clone(dd); tru.truncated = true;
check('truncated: 잘림 안내 표시', /잘림|일부만/.test(R(ready, tru).main));

console.log('[결정 패널 — 서버 actions 를 그대로 (R1)]');
const sd = ok.side;
check('패널: 권한(전결 범위) 문구 = authority_reason 앞부분', sd.includes('팀장') && sd.includes(ready.review.authority_reason.split(' → ')[0]));
check('승인하면 4단계 · 대상 브랜치 표기', count(sd, /<li><span class="n">/g) === 4 && sd.includes(ready.merge.target));
check('부모 이슈는 이 승인으로 닫히지 않는다 문구(closes_parent=false)', sd.includes('부모') && sd.includes('닫히지 않는다') && ready.issue.parent.open_children.every(c => sd.includes(c)));
check('병합 방식 squash 명시(D-R3)', /스쿼시/.test(sd));
check('반려 문구: prj3 reject 는 브랜치를 정리하므로 «7일 보관» 이라 말하지 않는다(ⓒ)', /정리/.test(sd) && !/7일 보관/.test(sd));
check('승인 단계 2·4 문구는 실행기 실제(D-R2 장부 미반영 · sweep 종결)와 같다', /장부를 바꾸지 않는다/.test(sd) && /sweep/.test(sd));
check('쓰기 세션 없음(기본): 3 버튼 모두 disabled + 사유 «쓰기» 표시 — 막히지 않고 진행', count(sd, /<button[^>]*data-decide="[a-z]+"[^>]*disabled/g) === 3 && /쓰기[^<]*(미연결|대기)/.test(sd), sd.match(/<button[^>]*>/g));
const ro = U.reviewHtml(ready, diffs[sel], { sel, now, labels, write: false, writeReason: '외부 접속은 읽기만 가능 — 결정은 이 PC 의 화면에서 한다.' }).side;
check('외부 접속(세션 writable=false): 버튼 3개 disabled + 서버가 준 사유를 그대로 표시(D-R1)', count(ro, /<button[^>]*data-decide="[a-z]+"[^>]*disabled/g) === 3 && ro.includes('외부 접속은 읽기만 가능'), ro.match(/<button[^>]*>/g));
const w = U.reviewHtml(ready, diffs[sel], { sel, now, labels, write: true }).side;
check('write=true + approve.enabled → 승인 버튼 활성', /<button[^>]*data-decide="approve"(?![^>]*disabled)[^>]*>/.test(w), w.match(/<button[^>]*>/g));
const off = clone(ready); off.actions[0].enabled = false; off.actions[0].reason = '테스트 실패 1행 · 병합 충돌 1파일';
const ow = U.reviewHtml(off, diffs[sel], { sel, now, labels, write: true }).side;
check('서버가 approve.enabled=false → verdict 가 ok 여도 승인 꺼짐(R1) + aria-disabled', /<button[^>]*data-decide="approve"[^>]*disabled/.test(ow) && /aria-disabled="true"/.test(ow));
check('꺼진 이유는 « · » 로 쪼갠 목록 + aria-describedby', count(ow, /<li>테스트 실패 1행<\/li>|<li>병합 충돌 1파일<\/li>/g) === 2 && /aria-describedby="why-approve"/.test(ow), ow.slice(0, 400));
const bw = U.reviewHtml(blocked, diffs[blocked.files[0].path], { sel: blocked.files[0].path, now, labels, write: true }).side;
const sug = blocked.actions.find(a => a.id === 'reassign').suggested_note;
check('승인 불가: suggested_note 가 메모 칸에 미리 채워짐 + 주 버튼이 재배분', bw.includes(U.esc(sug)) && /class="btn primary"[^>]*data-decide="reassign"/.test(bw), bw.slice(0, 300));
check('승인 불가: ack(명세 밖 파일 확인) 체크박스 노출(scope_out_of_spec)', /type="checkbox"[^>]*value="scope_out_of_spec"/.test(bw));
const cp = clone(ready); cp.issue.close_plan.closes_parent = true; cp.issue.parent.open_children = []; cp.actions[0].requires_ack = ['closes_parent', 'merge_behind'];
const cps = U.reviewHtml(cp, diffs[sel], { sel, now, labels, write: true }).side;
check('closes_parent: 강조 한 줄 + 확인 체크(D-R4)', /이 승인으로 부모[^<]*종결/.test(cps) && /value="closes_parent"/.test(cps) && /value="merge_behind"/.test(cps), cps.slice(0, 200));
const merged = clone(ready); merged.review.state = 'merged'; merged.review.decided = { action: 'approve', by: 'human', ts: now, note: null, merge_sha: 'a3f09c1e' };
const mg = U.reviewHtml(merged, diffs[sel], { sel, now, labels, write: true }).side;
check('merged: 읽기 전용(결정 버튼 0) + 병합 해시', count(mg, /data-decide=/g) === 0 && mg.includes('a3f09c1'), mg.slice(0, 200));
check('state 한글은 labels.review_state 에서 (R2)', mg.includes(labels.review_state.merged), labels.review_state);
const gone = clone(ready); gone.isolation.exists = false; gone.error = { code: 'isolation_missing', message: 'worktree 없음' };
check('isolation.exists=false → «격리 worktree 가 없음» 안내', /격리 worktree 가 없음/.test(R(gone).main));
const deg = clone(ready); deg.degraded = ['merge'];
check('degraded 구획만 오류 카드(병합)', /class="degraded"/.test(R(deg).main) && count(R(deg).main, /class="degraded"/g) === 1);

console.log('[쓰기 요청·응답 — 계약 §6]');
const req = U.decisionRequest(ready, 'approve', { ack: ['scope_out_of_spec'], note: ' 메모 ', key: 'k-1' });
check('요청: action·expected_head=isolation.head_sha·idempotency_key·actor=human', req.action === 'approve' && req.expected_head === ready.isolation.head_sha
  && req.idempotency_key === 'k-1' && req.actor === 'human', JSON.stringify(req));
check('요청: ack 배열 · note 트림 · reassign_to 기본 null', JSON.stringify(req.ack) === '["scope_out_of_spec"]' && req.note === '메모' && req.reassign_to === null);
const rq2 = U.decisionRequest(ready, 'reject', { note: '' });
check('요청: 메모 비면 null · key 는 호출 때마다 생성(빈 값 금지)', rq2.note === null && typeof rq2.idempotency_key === 'string' && rq2.idempotency_key.length >= 8 && rq2.ack.length === 0);
const o = (s, b) => U.decisionOutcome(s, b);
check('409 head_moved → 새 커밋 도착 다시 보기', o(409, { error: { code: 'head_moved' } }).kind === 'reload' && /새 커밋 도착/.test(o(409, { error: { code: 'head_moved' } }).text));
check('409 already_decided → 이미 처리됨 — 결과 보기(D-R7)', o(409, { error: { code: 'already_decided' } }).kind === 'reload' && /이미 처리됨/.test(o(409, { error: { code: 'already_decided' } }).text));
check('501 executor_unavailable → 실행기 미연결 안내', o(501, { error: { code: 'executor_unavailable' } }).kind === 'unavailable' && /실행기/.test(o(501, { error: { code: 'executor_unavailable' } }).text));
check('403/412/422 → 사유 표시(kind=error)', ['403', '412', '422'].every(c => o(+c, { error: { code: 'x', message: '사유' } }).kind === 'error'));
const part = o(200, { state: 'partial', steps: [{ id: 'merge', state: 'done', detail: 'squash 1커밋 a3f09c1', sha: 'a3f09c1e' }, { id: 'ledger', state: 'failed', detail: '잠금 충돌' }, { id: 'cleanup', state: 'skipped', detail: '' }, { id: 'job_close', state: 'skipped', detail: '' }] });
check('200 partial → 실패 단계 강조 + 재시도 대상 ledger', part.kind === 'partial' && part.retry === 'ledger' && /ledger|장부/.test(part.text), JSON.stringify(part));
check('200 merged → next_job 으로 곧장 이동', o(200, { state: 'merged', next_job: 'fbotdisp-2-bb', steps: [] }).next === 'fbotdisp-2-bb');
check('200 rejected(keep_until 있음) → 7일 보관 안내', /7일/.test(o(200, { state: 'rejected', keep_until: now + 7 * 86400 }).text));
check('200 rejected(keep_until=null) → 정리됨 안내 · 보관한다고 말하지 않음', /정리/.test(o(200, { state: 'rejected', keep_until: null }).text) && !/7일/.test(o(200, { state: 'rejected', keep_until: null }).text));
check('403 write_forbidden → 사유 표시(kind=error)', o(403, { error: { code: 'write_forbidden', message: 'csrf: 토큰 불일치' } }).kind === 'error');

console.log('[검토 대기 목록 — reviews.json]');
const L = U.reviewListHtml(list, labels, now);
check('목록: 행 수 = rows', count(L, /data-review-job="/g) === list.rows.length);
check('목록: 서버 순서 유지(human → … ready_ts 오래된 순)', list.rows.map(x => x.job_id).every((id, i, a) => i === 0 || L.indexOf(id) > L.indexOf(a[i - 1])));
check('목록 행: 테스트·병합 칩 + 파일·줄 수 + 리뷰 열기 링크(view=review&job=)', /✓[^<]*테스트/.test(L) && /충돌 없음/.test(L) && L.includes('view=review&amp;job=' + list.rows[0].job_id), L.slice(0, 300));
check('목록: H 분류 칩(배포)', L.includes('배포'));
check('목록 빈 상태: 구획을 숨기지 않고 «승인할 격리 결과 없음»', /승인할 격리 결과 없음/.test(U.reviewListHtml({ counts: { ready: 0, human: 0, lead: 0, chief: 0 }, rows: [] }, labels, now)));
const lx = clone(list); lx.rows[0].title = '<b>x</b>';
check('목록 XSS 이스케이프', !/<b>x<\/b>/.test(U.reviewListHtml(lx, labels, now)));

console.log('\n결과: PASS ' + PASS + ' · FAIL ' + FAIL);
process.exit(FAIL ? 1 : 0);
