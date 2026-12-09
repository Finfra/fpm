#!/usr/bin/env python3
# test_projects_map_topics_issue726.py — Project Map «📡 구독» 오버레이 회귀 (Issue726 ③)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 검증 대상:
#   A. 빌더 산출물에 오버레이 패널(#topic-overlay)·스크립트가 들어간다 — 데이터 원천은 hub GET /topics-data 하나
#   B. 계획 함수 — 두 노드가 같은 맵(svg)에 있으면 선, 아니면 «맵에 없음» 으로 범례에만 / 같은 쌍 여러 토픽은 선 1개에 묶는다
#   C. 범례 — 엣지·prj 밖 구독·엔진 실패·비어 있음 문구, escape
#   D. 스크립트는 쓰기 경로가 없다(GET 전용 — /topics-write·POST 0)
#
# 구현 **전에** 먼저 써서 TOPIC_SCRIPT 부재로 red 를 기록했다.
# 실행: python3 plugins/fpm-core/services/hub/test_projects_map_topics_issue726.py   (node 필요)
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
BUILDER = os.path.join(ROOT, ".claude", "skills", "projects-map", "build_projects_map.py")

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


spec = importlib.util.spec_from_file_location("build_projects_map", BUILDER)
bpm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bpm)
SCRIPT = getattr(bpm, "TOPIC_SCRIPT", "")
PANEL = getattr(bpm, "TOPIC_PANEL_HTML", "")

print("A. 산출물 배선")
check("A TOPIC_SCRIPT·TOPIC_PANEL_HTML 정의", bool(SCRIPT) and bool(PANEL))
check("A 패널 #topic-overlay + 범례 #topic-legend + 토글", 'id="topic-overlay"' in PANEL and 'id="topic-legend"' in PANEL
      and 'id="topic-toggle"' in PANEL)
bsrc = open(BUILDER, encoding="utf-8").read()
check("A main 조립 목록에 패널·스크립트", re.search(r"TOPIC_PANEL_HTML,", bsrc) is not None and re.search(r"TOPIC_SCRIPT,", bsrc) is not None)
check("A 데이터 원천은 /topics-data", "'/topics-data'" in SCRIPT)

print("D. 쓰기 경로 없음")
check("D /topics-write·POST 없음", "/topics-write" not in SCRIPT and "POST" not in SCRIPT)

print("B·C. 계획·범례 (node vm)")
if not shutil.which("node"):
    check("node 필요", False)
else:
    js = re.sub(r"^\s*<script>|</script>\s*$", "", SCRIPT.strip())
    data = {
        "ok": True, "empty": False,
        "prj_edges": {
            "edges": [{"from": "7", "to": "1", "topic": "design.changed", "grade": "notify", "sub": "s1"},
                      {"from": "7", "to": "1", "topic": "design.<x>", "grade": "log", "sub": "s2"},
                      {"from": "3", "to": "42", "topic": "issue.closed", "grade": "notify", "sub": "s3"}],
            "outside": [{"sub": "s4", "topic": "design.changed", "channel": "bot:naru", "grade": "log", "reason": "prj 밖 채널(bot·log)"}]}}
    runner = r"""
const vm = require('vm');
const src = process.argv[1], data = JSON.parse(process.argv[2]);   // node -e 는 argv[1] 부터 인자
const el = () => ({ innerHTML:'', textContent:'', hidden:false, checked:true, style:{}, classList:{toggle(){},add(){},remove(){}},
  addEventListener(){}, setAttribute(){}, appendChild(){}, querySelectorAll:()=>[], remove(){} });
const els = {};
const ctx = { console, JSON, Math, setTimeout:()=>0, setInterval:()=>0,
  localStorage:{getItem:()=>null,setItem(){}},
  fetch:()=>Promise.reject(new Error('네트워크 미사용')),
  document:{ getElementById:id=>els[id]||(els[id]=el()), querySelectorAll:()=>[], createElementNS:()=>el(),
             addEventListener(){}, readyState:'complete' } };
ctx.window = ctx; ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const T = ctx.TopicOverlay;
const out = {};
out.has = !!(T && T.plan && T.legendHtml);
if (out.has) {
  // svg 2개: A 에는 P7·P1, B 에는 P3 만 있다
  const present = (svg, id) => ({A:['7','1'], B:['3']})[svg].includes(id);
  out.plan = T.plan(data.prj_edges.edges, ['A','B'], present);
  out.legend = T.legendHtml(data, out.plan);
  out.down = T.legendHtml({ok:false, error:'aoa-topic 엔진 없음: ~/x'}, {lines:[],missing:[]});
  out.empty = T.legendHtml({ok:true, empty:true, prj_edges:{edges:[],outside:[]}}, {lines:[],missing:[]});
  out.none = T.legendHtml({ok:true, empty:false, prj_edges:{edges:[],outside:[]}}, {lines:[],missing:[]});
}
console.log(JSON.stringify(out));
"""
    pr = subprocess.run(["node", "-e", runner, js, json.dumps(data, ensure_ascii=False)], capture_output=True, text=True)
    try:
        o = json.loads(pr.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        o = {}
        print(pr.stderr[-800:])
    check("B TopicOverlay.plan · legendHtml 노출", o.get("has") is True)
    plan = o.get("plan") or {}
    lines = plan.get("lines") or []
    check(f"B 같은 맵의 7→1 은 선 1개(토픽 2개 묶음) (실제 {lines})",
          len(lines) == 1 and lines[0].get("svg") == "A" and lines[0].get("from") == "7" and lines[0].get("to") == "1"
          and sorted(lines[0].get("topics") or []) == ["design.<x>", "design.changed"])
    miss = plan.get("missing") or []
    check("B 3→42 는 같은 맵에 노드가 없어 missing", [(m.get("from"), m.get("to")) for m in miss] == [("3", "42")])
    lg = o.get("legend") or ""
    check("C 범례에 엣지 prj7 → prj1 과 토픽", "prj7 → prj1" in lg and "design.changed" in lg)
    check("C 토픽 이름 escape", "design.&lt;x&gt;" in lg and "design.<x>" not in lg)
    check("C 맵에 없는 엣지 표기", "prj3 → prj42" in lg and "맵에 없음" in lg)
    check("C prj 밖 구독 사유", "bot:naru" in lg and "prj 밖 채널" in lg)
    check("C 엔진 실패 사유", "엔진 없음" in (o.get("down") or ""))
    check("C 비어 있음", "등록부 없음 또는 비어 있음" in (o.get("empty") or ""))
    check("C 구독 0 문구", "prj 간 구독 없음" in (o.get("none") or ""))

print(f"\n결과: {PASS} 통과 / {FAIL} 실패")
sys.exit(1 if FAIL else 0)
