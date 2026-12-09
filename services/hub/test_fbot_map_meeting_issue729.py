#!/usr/bin/env python3
"""test_fbot_map_meeting_issue729.py — hub /fbot-map 회의(fbot_event type=meeting) 표시·필터 (prj1 Issue729 · prj3#Issue1290 후속)

왜: prj3#Issue1290 으로 핀봇 협의(SendMessage)가 원장에 `fbot_event type=meeting`(payload form·peer·direction)으로 남게 됐는데
    v2 계약 `EVENT_TYPES` 닫힌 목록·`labels.event_type` 에 meeting 이 없어 화면엔 원문 `meeting` 으로, 계약 검증 기준으론 목록 밖으로 나왔다.
    같은 갈림 기존분 isolation-resolved·isolation-conflict 도 함께 등재한다.
무엇을 지키나:
  ① 계약 — meeting·isolation-* 가 EVENT_TYPES 안 · labels.event_type 한글 · labels.meeting_form(협의·보고·지시(미기록)) · 활동 행·봇 서랍 events 에 form
  ② 서버 — server.py v1 이벤트 정규화가 payload.form 을 싣는다
  ③ 화면 — 활동 피드에 «회의» 라벨·형태 표기 · 회의가 있으면 «회의만» 토글 · 켜면 회의만 · 봇 서랍 events 형태 표기
실행: python3 plugins/fpm-core/services/hub/test_fbot_map_meeting_issue729.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ok   {name}")
    else:
        FAIL += 1; print(f"  FAIL {name} {str(detail)[:300]}")


def load(name, path):
    sp = importlib.util.spec_from_file_location(name, path)
    md = importlib.util.module_from_spec(sp); sp.loader.exec_module(md)
    return md


JS_RUNNER = r"""
'use strict';
const fs = require('fs'), vm = require('vm');
const [jsPath, fxPath] = process.argv.slice(2);
const FX = JSON.parse(fs.readFileSync(fxPath, 'utf8'));
const ctx = { console, URLSearchParams, Date, Math, JSON, Promise, Map, Set, RegExp, Array, Object, String, Number, Boolean, Error,
  encodeURIComponent, decodeURIComponent, setTimeout: () => 0, clearTimeout() {} };
ctx.window = ctx; ctx.globalThis = ctx; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(jsPath, 'utf8'), ctx, { filename: 'fbot-map.js' });
const U = ctx.FbotMapUI;
const out = {
  side: U.nowHtml(FX.v2, {}).side,
  sideOnly: U.nowHtml(FX.v2, { meetingOnly: true }).side,
  sideNone: U.nowHtml(FX.v2none, {}).side,
  drawer: U.drawerHtml(FX.bot, FX.v2.labels, 'timeline'),
};
process.stdout.write(JSON.stringify(out));
"""


def main():
    m = load("fbot_map_v2_t729", os.path.join(HERE, "fbot_map_v2.py"))
    base = load("t663_11_t729", os.path.join(HERE, "test_fbot_map_v2_issue663_11.py"))
    NOW = base.NOW
    v1 = base.make_v1()
    meet = [
        {"ts": NOW + 30, "bot": "fbot-lead-7", "type": "meeting", "id": "evm1", "by_session": "S",
         "detail": "범위는 CLI 까지 — fbot-dev-7 의견?", "ref": "fbot-dev-7", "form": "meeting"},
        {"ts": NOW + 20, "bot": "fbot-dev-7", "type": "meeting", "id": "evm2", "by_session": "S",
         "detail": "Issue1 끝났습니다", "ref": "fbot-lead-7", "form": "report"},
        {"ts": NOW + 10, "bot": "fbot-lead-7", "type": "isolation-resolved", "id": "evi1", "by_session": "S",
         "detail": "격리 병합", "ref": ""},
    ]
    v1["events"] = meet + list(v1.get("events") or [])

    print("[① 계약]")
    check("EVENT_TYPES 에 meeting · isolation-resolved · isolation-conflict",
          {"meeting", "isolation-resolved", "isolation-conflict"} <= set(m.EVENT_TYPES))
    v2 = m.build(v1, NOW)
    check("🔑 회의가 든 v2 가 validate 통과", m.validate(v2) == [], m.validate(v2))
    lb = v2["labels"]
    check("labels.event_type meeting=회의 · isolation 한글", (lb.get("event_type") or {}).get("meeting") == "회의"
          and (lb["event_type"].get("isolation-resolved") or "").strip() and (lb["event_type"].get("isolation-conflict") or "").strip(),
          lb.get("event_type"))
    check("labels.meeting_form — 협의·보고·지시(미기록)",
          lb.get("meeting_form") == {"meeting": "협의", "report": "보고", "directive-unrecorded": "지시(미기록)"}, lb.get("meeting_form"))
    ac = {a["id"]: a for a in v2["activity"]}
    a1 = ac.get("evm1") or {}
    check("🔑 활동 행 — type meeting · form meeting · visible True", a1.get("type") == "meeting" and a1.get("form") == "meeting"
          and a1.get("visible") is True, a1)
    check("활동 행 detail 의 봇 id → 호칭 치환(기존 clean)", "fbot-dev-7" not in a1.get("detail", "") and "cg 개발핀봇" in a1.get("detail", ""), a1)
    check("보고 형태 form=report", (ac.get("evm2") or {}).get("form") == "report", ac.get("evm2"))
    check("회의 아닌 행은 form None", all(a.get("form") is None for a in v2["activity"] if a["type"] != "meeting"))
    bt = m.build_bot(v1, "fbot-lead-7", NOW)
    check("🔑 봇 서랍 — validate_sub('bot') 통과 · events 에 meeting form", m.validate_sub("bot", bt) == []
          and any(e.get("type") == "meeting" and e.get("form") == "meeting" for e in bt["events"]), m.validate_sub("bot", bt))
    bad = json.loads(json.dumps(v2))
    bad["activity"][0]["form"] = "nope"
    check("모르는 form 은 validate 가 잡는다", m.validate(bad) != [])

    print("[② 서버 정규화]")
    src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
    i = src.find('events.append({"ts": ts, "bot": ent["owner"], "type": pl.get("type") or ""')
    seg = src[i:i + 400] if i >= 0 else ""
    check("server.py v1 events 에 payload.form 을 싣는다", i >= 0 and '"form": pl.get("form")' in seg, seg[:200])

    print("[③ 화면]")
    node = shutil.which("node")
    check("node 사용 가능", node is not None)
    if node:
        v1n = base.make_v1()
        fx = {"v2": v2, "v2none": m.build(v1n, NOW), "bot": bt}
        with tempfile.TemporaryDirectory() as td:
            fp, rp = os.path.join(td, "fx.json"), os.path.join(td, "run.js")
            json.dump(fx, open(fp, "w", encoding="utf-8"), ensure_ascii=False)
            open(rp, "w", encoding="utf-8").write(JS_RUNNER)
            p = subprocess.run([node, rp, os.path.join(HERE, "assets", "fbot-map", "fbot-map.js"), fp], capture_output=True, text=True)
        try:
            o = json.loads(p.stdout)
        except ValueError:
            o = {}
            check("렌더 러너 실행", False, p.stderr[:300])
        side, only, none, drawer = o.get("side", ""), o.get("sideOnly", ""), o.get("sideNone", ""), o.get("drawer", "")
        check("🔑 피드에 «회의» 라벨(원문 meeting 아님)", "회의" in side and ">meeting<" not in side and " meeting<" not in side, side[:400])
        check("보고 형태 표기 «회의 · 보고»", "회의 · 보고" in side, side[:600])
        check("🔑 회의가 있으면 «회의만» 토글(data-act=feed-meeting)", 'data-act="feed-meeting"' in side and "회의만" in side)
        n_rows = only.count('class="feed-row"')
        check("🔑 회의만 켜면 회의 행만(2건) · 토글 문구 «전체 보기»", n_rows == 2 and "전체 보기" in only and "격리" not in only, (n_rows, only[:500]))
        check("회의 없으면 토글 없음", 'data-act="feed-meeting"' not in none)
        import re as _re
        mrows = [r for r in _re.findall(r'<li class="feed-row"[^>]*>.*?</li>', only)]
        check("🔑 회의 행은 data-job 링크를 걸지 않는다(ref 는 상대 봇 id — 흐름 오열림 방지)",
              mrows and all("data-job" not in r.split(">", 1)[0] for r in mrows), mrows[:1])
        check("봇 서랍 events 에 «회의» 라벨", "회의" in drawer, drawer[:300])
    js = open(os.path.join(HERE, "assets", "fbot-map", "fbot-map.js"), encoding="utf-8").read()
    check("화면 클릭 처리에 feed-meeting 토글 배선", "act === 'feed-meeting'" in js)
    check("화면에 회의 형태 상수 0(labels 에서만 — R2)", "'지시(미기록)'" not in js and "'협의'" not in js)

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
