"""fpm_orca_sync — Projects.md 표장(색·이모지·순서)을 Orca 사이드바로 투영 (Issue762_5).

fpm-projects-sync 의 «쓰는 대상» 하나. data/editor.yml enabled_editors 에 orca 가 있을 때만 돈다.

왜 내부 RPC 인가: Orca 공개 CLI(`orca repo set`)는 externalWorktreeVisibility 만 받는다.
  런타임 RPC `repo.update` 는 badgeColor·repoIcon 을, `repo.reorder` 는 orderedIds(전 repo) 를 받는다.
  공개 통로가 없어 앱 내부(runtime-client.js)에 기대는 **유일한 자리** — 그래서 가드를 둔다:
  확인된 판(KNOWN_VERSIONS + data/editor.yml orca_versions)은 그대로 쓴다. 그 밖의 판은 «판 번호» 가 아니라
  repo.list 응답 모양 프로브(Issue780)로 가른다 — 통과하면 쓰고(«새 판 N 을 모양 프로브로 통과» 기록),
  실패하면 대조 결과만 보고한다. 판이 오를 때마다 허용 목록을 사람이 더해야 쓰기가 풀리던 재발(1.4.266·1.4.271)을 끊는다.
  이식 원본: prj6 `.claude/skills/orca-open/scripts/orca-sync.js` (prj6#Issue51).

호출 경로: ELECTRON_RUN_AS_NODE=1 <Orca.app>/Contents/MacOS/Orca sh/orca-badge-rpc.js <Orca.app>
  stdin {"method","params"} → stdout {"ok":true,"result":…} | {"ok":false,"error":…}(rc≠0).
  RuntimeClient.call 은 Orca 를 띄우지 않는다 — 미실행이면 실패로 기록하고 끝난다.

실패 격리: sync() 는 예외를 내지 않는다. 결과 dict 의 status(ok|report|skip|error)·reason 으로만 알린다.
"""
import json
import os
import plistlib
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE_JS = os.path.join(HERE, 'orca-badge-rpc.js')
DEFAULT_APP = '/Applications/Orca.app'
# 내부 RPC 모양을 실측한 판 — 새 판은 data/editor.yml orca_versions 에 더해 연다(실측 후).
#   1.4.266(2026.11.22 실측, Issue772): 모듈이 out/cli/runtime/client.js 로 이동(다리 JS 가 신·구 경로 모두 처리) ·
#   repo.list→{repos} · repo.update→{repo}(값 보존) · repo.reorder→{status:'applied'} — 호출 문장·응답 모양은 1.4.258 과 같다.
#   1.4.271(2026.11.24 실측, Issue780): 실 Orca 에서 repo.list→{repos} · repo.update(값 그대로 no-op)→{repo} 값 보존 ·
#   repo.reorder(현재 순서 no-op)→{status:'applied'} — 1.4.266 과 같고 no-op 뒤 repo.list 도 불변.
KNOWN_VERSIONS = ('1.4.258', '1.4.266', '1.4.271')
DEFAULT_TIMEOUT = 15
# 모양 프로브(Issue780) — 쓰기 전 repo.list 응답이 우리가 아는 모양인지.
#   id·path: 모든 항목에 있어야 한다(없으면 대조·repo.update 대상 지정이 깨진다).
#   badgeColor·repoIcon: 한 항목이라도 키가 있으면 통과 — 값 없는 repo 는 키 자체가 빠질 수 있으나,
#   모든 항목에서 사라졌다면 판이 칸 이름을 바꾼 것이라 쓰면 값이 깨진다.
PROBE_EACH_KEYS = ('id', 'path')
PROBE_ANY_KEYS = ('badgeColor', 'repoIcon')


def app_path():
    return os.environ.get('FPM_ORCA_APP') or DEFAULT_APP


def app_version(app):
    """Orca.app 의 CFBundleShortVersionString. 읽지 못하면 None."""
    try:
        with open(os.path.join(app, 'Contents', 'Info.plist'), 'rb') as f:
            return str(plistlib.load(f).get('CFBundleShortVersionString') or '') or None
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None


class OrcaError(Exception):
    pass


def rpc(app, method, params, timeout=DEFAULT_TIMEOUT):
    """다리 JS 로 RPC 1회. 실패는 OrcaError(사유 문자열)."""
    exe = os.path.join(app, 'Contents', 'MacOS', 'Orca')
    env = dict(os.environ, ELECTRON_RUN_AS_NODE='1')
    try:
        p = subprocess.run([exe, BRIDGE_JS, app], input=json.dumps({'method': method, 'params': params}),
                           capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise OrcaError(f'{method} 시간 초과({timeout}s)')
    except OSError as e:
        raise OrcaError(f'{method} 실행 실패: {e}')
    last = (p.stdout.strip().splitlines() or [''])[-1]
    try:
        out = json.loads(last)
    except ValueError:
        out = None
    if p.returncode != 0 or not isinstance(out, dict) or not out.get('ok'):
        why = (out or {}).get('error') if isinstance(out, dict) else None
        raise OrcaError(f"{method} 실패(rc {p.returncode}): {why or (p.stderr.strip() or last)[:200]}")
    return out.get('result') or {}


def _norm(path, home):
    if path.startswith('~'):
        path = home + path[1:]
    return path.rstrip('/') or '/'


WT_VIS_VALUES = ('show', 'hide')


def _wt_updates(repo, wt_vis):
    """worktree 보이기(Issue762_6) — 등록 repo 의 외부 worktree 와 Claude Code worktree 를 같은 값으로.

    Orca 1.4.258 실측: `orca repo set --external-worktree-visibility` 는 소유가 `external`(손으로 만든 git worktree)인
    것만 다룬다. Claude Code 가 만든 `.claude/worktrees/agent-*` 는 `agent-scratch`(내장 출처 `claude`)라
    `worktreeVisibilitySourcePreferences.builtIn.claude` 가 정한다 — 공개 CLI 가 없어 RPC 로 둘 다 쓴다.
    다른 출처 선호(gsd·custom)는 보존한다. 이미 같으면 None."""
    prefs = repo.get('worktreeVisibilitySourcePreferences') or {}
    built = dict(prefs.get('builtIn') or {})
    if repo.get('externalWorktreeVisibility') == wt_vis and built.get('claude') == wt_vis:
        return None
    built['claude'] = wt_vis
    return {'externalWorktreeVisibility': wt_vis,
            'worktreeVisibilitySourcePreferences': dict(prefs, builtIn=built)}


def probe_shape(listed):
    """repo.list 응답 모양 프로브 (Issue780). 반환: 실패한 항목 목록(비면 통과).

    {repos:[…]} 여야 하고(repos 키가 없거나 리스트가 아니면 'repos'), 각 항목은 dict 로 id·path 키를 갖고,
    badgeColor·repoIcon 은 어느 항목에든 키가 있어야 한다. 값(None)은 따지지 않는다 — 키 존재만 본다."""
    if not isinstance(listed, dict) or not isinstance(listed.get('repos'), list):
        return ['repos']
    repos = listed['repos']
    missing = []
    if not all(isinstance(r, dict) for r in repos):
        return ['repos[] 항목(객체 아님)']
    for k in PROBE_EACH_KEYS:
        if any(k not in r for r in repos):
            missing.append(k)
    if repos:
        for k in PROBE_ANY_KEYS:
            if not any(k in r for r in repos):
                missing.append(k)
    return missing


def plan(rows, repos, home=None, wt_vis=None):
    """Projects.md 행 ↔ Orca repo 대조 계획.

    반환: changes=[{repo, row, updates}] · unregistered=[repo] · matched=N ·
          order=원하는 전체 id 순서(이미 같으면 None) — 등록 repo 는 Projects.md 순, 미등록은 뒤에 원래 순서 ·
          wt_changes=[{repo, updates}] — wt_vis(show|hide) 가 있을 때만, 등록 repo 한정(기본 None = 손대지 않음).
    """
    home = home or os.path.expanduser('~')
    by_path = {}
    for i, r in enumerate(rows):
        if r.get('path'):
            by_path.setdefault(_norm(r['path'], home), (i, r))
    changes, unregistered, registered, wt_changes = [], [], [], []
    matched = 0
    for repo in repos:
        hit = by_path.get(_norm(repo.get('path') or '', home))
        if not hit:
            unregistered.append(repo)
            continue
        i, row = hit
        registered.append((i, repo))
        if wt_vis in WT_VIS_VALUES:
            wu = _wt_updates(repo, wt_vis)
            if wu:
                wt_changes.append({'repo': repo, 'updates': wu})
        want_color = (row.get('color') or '').lower()
        want_emoji = (row.get('emoji') or '').strip()
        updates = {}
        if want_color and (repo.get('badgeColor') or '').lower() != want_color:
            updates['badgeColor'] = want_color
        icon = repo.get('repoIcon') or {}
        cur_emoji = icon.get('emoji') if icon.get('type') == 'emoji' else None
        if want_emoji and cur_emoji != want_emoji:
            updates['repoIcon'] = {'type': 'emoji', 'emoji': want_emoji}
        if updates:
            # 한쪽만 달라도 두 값을 함께 보낸다 — prj6 원본과 같은 문장(검증된 모양)
            full = {'badgeColor': want_color or repo.get('badgeColor')}
            if want_emoji:
                full['repoIcon'] = {'type': 'emoji', 'emoji': want_emoji}
            changes.append({'repo': repo, 'row': row, 'updates': full})
        else:
            matched += 1
    want = [r['id'] for _, r in sorted(registered, key=lambda t: t[0])] + [r['id'] for r in unregistered]
    cur = [r['id'] for r in repos]
    return {'changes': changes, 'unregistered': unregistered, 'matched': matched,
            'order': None if want == cur else want, 'wt_changes': wt_changes}


def sync(rows, app=None, home=None, known=None, apply=True, timeout=DEFAULT_TIMEOUT, wt_vis=None):
    """대조 → (확인된 판이고 apply 면) 갱신·순서 맞춤. 예외를 내지 않는다."""
    app = app or app_path()
    known = tuple(known) if known is not None else KNOWN_VERSIONS
    res = {'status': 'skip', 'reason': '', 'version': None, 'changed': 0, 'matched': 0,
           'mismatched': 0, 'unregistered': 0, 'reordered': False, 'order_drift': False, 'details': [],
           'wt_vis': wt_vis if wt_vis in WT_VIS_VALUES else None, 'wt_changed': 0, 'wt_drift': 0,
           'probe': None, 'probe_missing': [], 'probe_note': ''}
    if not os.path.isfile(os.path.join(app, 'Contents', 'MacOS', 'Orca')):
        res['reason'] = f'Orca 앱 없음({app})'
        return res
    ver = app_version(app)
    res['version'] = ver
    try:
        listed = rpc(app, 'repo.list', {}, timeout)
        unknown = ver not in known
        if unknown:
            res['probe_missing'] = probe_shape(listed)
            res['probe'] = 'fail' if res['probe_missing'] else 'pass'
        if res['probe'] == 'fail':
            # 모양이 어긋난 응답으로는 대조 수치도 믿을 수 없다 — 쓰기·대조 모두 하지 않고 실패한 키만 보고
            res['status'] = 'report'
            res['reason'] = (f'미확인 판 {ver or "?"} — 모양 프로브 실패(없는 키: {", ".join(res["probe_missing"])}) — '
                             f'대조만(확인된 판: {", ".join(known)})')
            repos = listed.get('repos') if isinstance(listed, dict) else None
            if isinstance(repos, list) and all(isinstance(r, dict) for r in repos):
                p = plan(rows, repos, home=home, wt_vis=wt_vis)
                res.update(matched=p['matched'], mismatched=len(p['changes']), unregistered=len(p['unregistered']),
                           order_drift=p['order'] is not None, wt_drift=len(p['wt_changes']))
            return res
        repos = listed.get('repos') if isinstance(listed, dict) else listed
        p = plan(rows, repos or [], home=home, wt_vis=wt_vis)
        res.update(matched=p['matched'], mismatched=len(p['changes']), unregistered=len(p['unregistered']),
                   order_drift=p['order'] is not None, wt_drift=len(p['wt_changes']))
        for c in p['changes']:
            r = c['repo']
            cur = (r.get('repoIcon') or {}).get('emoji') or '(none)'
            res['details'].append(f"prj{c['row']['id']} {r.get('displayName') or r.get('path')}: "
                                  f"{r.get('badgeColor')} {cur} → {c['updates'].get('badgeColor')} "
                                  f"{(c['updates'].get('repoIcon') or {}).get('emoji', '')}")
        if res['probe'] == 'pass':
            res['probe_note'] = f'새 판 {ver or "?"} 을 모양 프로브로 통과 — 실측 후 KNOWN_VERSIONS·orca_versions 에 더해 굳힐 것'
        if not apply:
            res['status'] = 'report'
            res['reason'] = ('dry-run — 대조만' if not res['probe_note'] else f'dry-run — 대조만 ({res["probe_note"]})')
            return res
        for c in p['changes']:
            rpc(app, 'repo.update', {'repo': 'id:' + c['repo']['id'], 'updates': c['updates']}, timeout)
            res['changed'] += 1
        for c in p['wt_changes']:
            rpc(app, 'repo.update', {'repo': 'id:' + c['repo']['id'], 'updates': c['updates']}, timeout)
            res['wt_changed'] += 1
        if p['order'] is not None:
            rpc(app, 'repo.reorder', {'orderedIds': p['order']}, timeout)
            res['reordered'] = True
        res['status'] = 'ok'
    except OrcaError as e:
        res['status'] = 'error'
        res['reason'] = str(e)
    except Exception as e:  # 다리 응답 모양이 판마다 다를 수 있다 — 다른 대상을 막지 않게 여기서 끊는다
        res['status'] = 'error'
        res['reason'] = f'{type(e).__name__}: {e}'
    return res


def summary_lines(res):
    """fpm-projects-sync 출력 줄. 첫 줄은 단계 요약, 나머지는 들여쓴 상세."""
    st = res['status']
    v = res.get('version') or '?'
    if st == 'skip':
        return [f'[orca] skip — {res["reason"]}']
    if st == 'error':
        return [f'[orca] ⚠️ Orca 동기 실패 (판 {v}) — {res["reason"]} · 다른 대상은 계속']
    head = (f'[orca] Orca 사이드바 (판 {v}) — 변경 {res["changed"]} · 일치 {res["matched"]} · '
            f'미등록 {res["unregistered"]} · 순서 {"맞춤" if res["reordered"] else "그대로"}'
            if st == 'ok' else
            f'[orca] Orca 대조만 — {res["reason"]} · 불일치 {res["mismatched"]} · '
            f'미등록 {res["unregistered"]} · 순서 {"어긋남" if res["order_drift"] else "같음"}')
    if res.get('probe_note') and st == 'ok':
        head += f' · {res["probe_note"]}'
    if res.get('wt_vis'):
        head += (f' · worktree 보이기={res["wt_vis"]} {res["wt_changed"]}개 바꿈' if st == 'ok' else
                 f' · worktree 보이기={res["wt_vis"]} 어긋남 {res["wt_drift"]}')
    return [head] + [f'       {d}' for d in res['details']]
