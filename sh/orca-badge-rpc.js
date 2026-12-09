// orca-badge-rpc.js — fpm_orca_sync 의 다리: Orca 내부 RuntimeClient 로 RPC 1회 (Issue762_5)
//
// 실행: ELECTRON_RUN_AS_NODE=1 <Orca.app>/Contents/MacOS/Orca orca-badge-rpc.js <Orca.app>
//   stdin  {"method": "...", "params": {...}}
//   stdout {"ok": true, "result": ...}  |  {"ok": false, "error": "..."} (rc 1)
//
// 왜 앱 번들 Electron 을 node 로 띄우나: CLI 와 같은 RuntimeClient(같은 소켓·인증)를 쓰기 위해서다.
// 공개 CLI 에 표장(badgeColor·repoIcon)·순서 통로가 없어 내부 RPC 에 기댄다 — 판 가드는 호출자(fpm_orca_sync.py) 몫.
// 이식 원본: prj6 .claude/skills/orca-open/scripts/orca-sync.js (prj6#Issue51)
'use strict';
const fs = require('fs');
const path = require('path');

// 표장 투영에 필요한 것만 연다 — 다리를 범용 RPC 통로로 쓰지 못하게 한다
const ALLOWED = new Set(['repo.list', 'repo.update', 'repo.reorder']);

// RuntimeClient 모듈 위치 — 판마다 옮겨진다(Issue772). 앞에 둔 것이 새 배치.
//   1.4.258 이하: out/cli/runtime-client.js · 1.4.266 이상: out/cli/runtime/client.js
const MODULE_CANDIDATES = [
  'Contents/Resources/app.asar.unpacked/out/cli/runtime/client.js',
  'Contents/Resources/app.asar.unpacked/out/cli/runtime-client.js',
];

function appVersion(app) {
  try {
    const m = /CFBundleShortVersionString<\/key>\s*<string>([^<]+)</.exec(
      fs.readFileSync(path.join(app, 'Contents/Info.plist'), 'utf8'));
    return m ? m[1] : '?';
  } catch (e) { return '?'; }
}

// 있는 첫 후보를 고른다. 모두 없으면 시도한 경로와 판 번호를 담은 실패 문구 — 판이 오른 뒤 첫 의심처가 «판 번호를 보라».
function pickModule(app) {
  const tried = MODULE_CANDIDATES.map((r) => path.join(app, r));
  const hit = tried.find((p) => fs.existsSync(p));
  if (hit) return { path: hit };
  return { error: 'MODULE_NOT_FOUND: Orca 판 ' + appVersion(app) + ' 에서 RuntimeClient 모듈을 못 찾음 — 시도: '
    + MODULE_CANDIDATES.join(' · ') + ' (내부 모듈 배치가 판마다 바뀐다 — 판 번호를 보고 후보를 더할 것)' };
}

function done(obj, rc) {
  process.stdout.write(JSON.stringify(obj) + '\n');
  process.exit(rc);
}

let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (d) => { input += d; });
process.stdin.on('end', async () => {
  try {
    const app = process.argv[2];
    if (!app) return done({ ok: false, error: 'usage: orca-badge-rpc.js <Orca.app>' }, 1);
    const req = JSON.parse(input || '{}');
    if (!ALLOWED.has(req.method)) return done({ ok: false, error: 'method not allowed: ' + req.method }, 1);
    const lib = pickModule(app);
    if (lib.error) return done({ ok: false, error: lib.error }, 1);
    const { RuntimeClient } = require(lib.path);
    const c = new RuntimeClient();
    const res = await c.call(req.method, req.params || {});
    done({ ok: true, result: res && 'result' in res ? res.result : res }, 0);
  } catch (e) {
    done({ ok: false, error: [e && e.code, e && e.message].filter(Boolean).join(': ') || String(e) }, 1);
  }
});
