#!/usr/bin/env python3
"""이슈맵 «토픽 구독 표식» 회귀 테스트 (prj3#Issue1299, prj1#Issue726 ② 이관).

재생목록 id: `issue-map-topic-marks` (prj3 `tdd/playlist.md`).

왜: `* on-unlock: dispatch …` 를 선언한 후행이 «선행이 닫히면 자동 배분되는가» 는 그 선언(의사) + 등록부의 dispatch
  구독(허가)이 맞아야 한다. 이 허가 판정은 엔진 `aoa-topic.py plan()` 한 곳이 소유한다 — 빌더는 그 판정을 호출해
  엣지에 표식만 붙이고 매칭 로직을 복제하지 않는다. 엔진을 못 읽으면 표식 없이 넘기지 않고 범례에 사유 1줄을 남긴다.

검증 축:
  1. on-unlock 有 + 허가(dispatch 구독 role·by 일치) → `dispatch` (자동 배분)
  2. on-unlock 有 + 불일치(구독 없음 · by 불일치) → `unapproved` (미승인)
  3. on-unlock 無 → 표식 없음(키 부재) — 후행이 있어도 표식은 on-unlock 선언 엣지에만
  4. 엔진 부재 → 표식 없음 + `reason` 1줄, HTML 범례에 같은 사유
  5. 엣지 라벨(mermaid) — 표식은 on-unlock 후행으로 들어가는 모든 엣지에만, 표식 없는 엣지 라벨은 종전과 동일
  6. 표식 계산은 `--json` 기본 출력에 영향 없음(엔진이 `--json` 을 호출하므로 재귀·부하 금지) — `--topics` 옵트인

실행:
    python3 ~/.claude/skills/issue-map/tests/test-topic-marks.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "build_issue_map.py"

# Issue1(선행) → Issue2(on-unlock 有·허가 일치) · Issue3(有·by 불일치) · Issue4(無)
FIXTURE = """# Issue Management
* Issue HWM: 4

# 🚧 진행중
## Issue1: 선행 (등록: 2026-11-05)
* 목적: 테스트

## Issue2: 허가 일치 후행 (등록: 2026-11-05)
* 목적: 테스트
* depends: Issue1
* on-unlock: dispatch role=developer by=fbot-lead-claude

## Issue3: 허가 불일치 후행 (등록: 2026-11-05)
* 목적: 테스트
* depends: Issue1
* on-unlock: dispatch role=developer by=fbot-lead-other

## Issue4: on-unlock 없는 후행 (등록: 2026-11-05)
* 목적: 테스트
* depends: Issue1
"""

REGISTRY = """version: 1
topics:
  issue.closed:
    owner: prj3
    publisher: issue-closer-g
    desc: 종결
    default_grade: log
    max_grade: notify
    status: active
    implicit: depends
  issue.successor-startable:
    owner: prj3
    publisher: aoa-topic
    desc: 후행 착수 가능
    default_grade: notify
    max_grade: dispatch
    status: active
    derived_from: issue.closed
subscriptions:
- id: sub-test-1
  topic: issue.successor-startable
  channel: dispatch:prj77
  grade: dispatch
  owner: prj77
  role: developer
  by: fbot-lead-claude
  approved_by: human
  created: 2026.11.05
  review_by: 2027.02.03
"""


class TopicMarksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        td = Path(cls._td.name)
        cls.repo = td / "repo"
        cls.repo.mkdir()
        (cls.repo / "Issue.md").write_text(FIXTURE, encoding="utf-8")
        cls.projects = td / "projects"
        cls.projects.mkdir()
        (cls.projects / "77").write_text(str(cls.repo), encoding="utf-8")   # prj77 = fixture repo
        cls.registry = td / "topics.yml"
        cls.registry.write_text(REGISTRY, encoding="utf-8")
        cls.env = dict(os.environ, AOA_TOPIC_REGISTRY=str(cls.registry), AOA_MQ_PROJECTS_DIR=str(cls.projects))
        cls.env.pop("ISSUE_MAP_TOPIC_ENGINE", None)

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def run_map(self, *flags, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), "--no-cross", *flags], cwd=self.repo,
                              capture_output=True, text=True, env=env or self.env)

    def marks(self, env=None):
        p = self.run_map("--json", "--topics", env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        doc = json.loads(p.stdout)
        return {i["id"]: i for i in doc["issues"]}, doc

    def test_grant_match_is_dispatch(self):
        by, doc = self.marks()
        self.assertTrue(doc["topics"]["ok"], doc["topics"])
        self.assertEqual(by["Issue2"]["topic_mark"], "dispatch")

    def test_grant_mismatch_is_unapproved(self):
        by, _ = self.marks()
        self.assertEqual(by["Issue3"]["topic_mark"], "unapproved")

    def test_no_on_unlock_has_no_mark(self):
        by, _ = self.marks()
        self.assertNotIn("topic_mark", by["Issue4"])
        self.assertNotIn("topic_mark", by["Issue1"])

    def test_engine_absent_reports_reason(self):
        env = dict(self.env, ISSUE_MAP_TOPIC_ENGINE=str(self.repo / "no-such-engine.py"))
        by, doc = self.marks(env=env)
        self.assertFalse(doc["topics"]["ok"])
        self.assertTrue(doc["topics"]["reason"].strip())
        self.assertNotIn("\n", doc["topics"]["reason"], "사유는 1줄")
        for i in by.values():
            self.assertNotIn("topic_mark", i, "엔진이 없으면 표식을 추측해 붙이지 않는다")

    def test_json_default_has_no_topic_keys(self):
        p = self.run_map("--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        doc = json.loads(p.stdout)
        self.assertNotIn("topics", doc)
        for i in doc["issues"]:
            self.assertNotIn("topic_mark", i)

    def test_edge_labels_only_on_on_unlock_successors(self):
        spec = importlib.util.spec_from_file_location("build_issue_map", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        issues = mod.parse_issue_md(self.repo / "Issue.md")
        marks = {"Issue2": "dispatch", "Issue3": "unapproved"}
        mmd = mod.build_graph_mmd(issues, {}, topic_marks=marks)
        edge = {ln.split()[-1]: ln for ln in mmd.splitlines() if "-->" in ln}
        self.assertIn("자동 배분", edge["Issue2"])
        self.assertIn("미승인", edge["Issue3"])
        self.assertNotIn("자동 배분", edge["Issue4"])
        self.assertNotIn("미승인", edge["Issue4"])
        plain = mod.build_graph_mmd(issues, {})
        self.assertEqual([ln for ln in plain.splitlines() if "-->" in ln and ln.endswith(" Issue4")],
                         [ln for ln in mmd.splitlines() if "-->" in ln and ln.endswith(" Issue4")],
                         "표식 없는 엣지는 종전 출력과 동일")

    def test_html_legend_carries_marks_and_reason(self):
        out = self.repo / "map.htm"
        p = self.run_map("--out", str(out))
        self.assertEqual(p.returncode, 0, p.stderr)
        html_text = out.read_text(encoding="utf-8")
        self.assertIn("자동 배분", html_text)
        self.assertIn("미승인", html_text)
        env = dict(self.env, ISSUE_MAP_TOPIC_ENGINE=str(self.repo / "no-such-engine.py"))
        out2 = self.repo / "map2.htm"
        p = self.run_map("--out", str(out2), env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("토픽 구독 표식 생략", out2.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
