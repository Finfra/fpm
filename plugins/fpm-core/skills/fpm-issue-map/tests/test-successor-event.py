#!/usr/bin/env python3
"""이슈맵 실행 그래프 계약 회귀 테스트 — 엣지 id · 후행 착수 이벤트 (prj3#Issue1236, prj1 P3-d · M9a·M9b).

재생목록 id: `issue-map-successor-event` (prj3 `tdd/playlist.md`).

왜: issue map(`depends`)을 «보는 그림» 에서 «도는 그래프» 로 쓰려면 ① 엣지에 안정 id 가 있어야 배분 payload·종결 알림이
  같은 키로 만나고 ② «선행 종결 → 후행 startable 전이» 가 이벤트로 정의돼야 한다. 판정은 `blocking_of` 단일 지점 —
  이 테스트는 그 위에 얹은 표현만 본다(재판정 금지).

검증 축:
  1. `--json` 의 각 이슈에 `edge_ids`(`<선행>-><후행>`, depends 순서) · 선행 없는 이슈는 빈 목록
  2. `--unlock <선행>` — 그 이슈가 완료되면 startable 로 **전이하는** 후행만 이벤트(다른 선행이 남은 후행·이미 완료·보류 제외)
  3. 이벤트 형식 — `event`=successor-startable · `corr`=엣지 id · predecessor/successor/edge_ids
  4. 없는 이슈·이미 완료된 이슈에 대한 `--unlock` 은 거부(rc≠0) — 빈 이벤트로 오독 금지

실행:
    python3 ~/.claude/skills/issue-map/tests/test-successor-event.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "build_issue_map.py"

# Issue1 → Issue2(단독 후행) · Issue3(단독 후행) · Issue4(Issue1+Issue5 둘 다 필요) · Issue6(보류 — 전이 대상 아님)
FIXTURE = """# Issue Management
* Issue HWM: 7

# 🚧 진행중
## Issue1: 선행 (등록: 2026-10-31)
* 목적: 테스트

## Issue2: 단독 후행 (등록: 2026-10-31)
* 목적: 테스트
* depends: Issue1

## Issue3: 또 하나의 후행 (등록: 2026-10-31)
* 목적: 테스트
* depends: Issue1

## Issue4: 이중 선행 후행 (등록: 2026-10-31)
* 목적: 테스트
* depends: Issue1, Issue5

## Issue5: 다른 선행 (등록: 2026-10-31)
* 목적: 테스트

# ⏸️ 보류
## Issue6: 보류된 후행 (등록: 2026-10-31)
* 목적: 테스트
* depends: Issue1

# ✅ 완료
## Issue7: 이미 끝난 이슈 (등록: 2026-10-30)
* 목적: 테스트
"""


def run(cwd: Path, *flags: str):
    return subprocess.run([sys.executable, str(SCRIPT), "--no-cross", *flags], cwd=cwd, capture_output=True, text=True)


class SuccessorEventTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.cwd = Path(cls._td.name)
        (cls.cwd / "Issue.md").write_text(FIXTURE, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def test_json_edge_ids(self):
        p = run(self.cwd, "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        by = {i["id"]: i for i in json.loads(p.stdout)["issues"]}
        self.assertEqual(by["Issue2"].get("edge_ids"), ["Issue1->Issue2"])
        self.assertEqual(by["Issue4"].get("edge_ids"), ["Issue1->Issue4", "Issue5->Issue4"])
        self.assertEqual(by["Issue1"].get("edge_ids"), [])

    def test_unlock_events_only_for_transitioning_successors(self):
        p = run(self.cwd, "--unlock", "Issue1")
        self.assertEqual(p.returncode, 0, p.stderr)
        doc = json.loads(p.stdout)
        self.assertEqual(doc["closed"], "Issue1")
        succ = [e["successor"] for e in doc["events"]]
        self.assertEqual(sorted(succ), ["Issue2", "Issue3"], "Issue4(Issue5 남음)·Issue6(보류) 는 전이하지 않는다")

    def test_event_shape(self):
        doc = json.loads(run(self.cwd, "--unlock", "Issue1").stdout)
        ev = {e["successor"]: e for e in doc["events"]}["Issue2"]
        self.assertEqual(ev["event"], "successor-startable")
        self.assertEqual(ev["corr"], "Issue1->Issue2")
        self.assertEqual(ev["predecessor"], "Issue1")
        self.assertEqual(ev["edge_ids"], ["Issue1->Issue2"])

    def test_unlock_second_predecessor_releases_join(self):
        # Issue5 만 완료돼서는 Issue4 가 전이하지 않는다(Issue1 남음) — 합류 노드는 마지막 선행에서만
        doc = json.loads(run(self.cwd, "--unlock", "Issue5").stdout)
        self.assertEqual(doc["events"], [])

    def test_unlock_rejects_unknown_and_done(self):
        for iid in ("Issue" + "99", "Issue7"):   # 없는 번호는 조립 — 태그 정합 검사가 실이슈 오타로 읽지 않게
            p = run(self.cwd, "--unlock", iid)
            self.assertNotEqual(p.returncode, 0, f"{iid} 는 거부돼야 한다")
            self.assertEqual(p.stdout.strip(), "", "거부 시 stdout 은 비어야 한다(빈 이벤트로 오독 금지)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
