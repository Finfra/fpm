#!/usr/bin/env python3
"""이슈맵 «종결 시 항상 생성 · 잔여 0건 맵 유지» 회귀 테스트 (prj3#Issue1039).

재생목록 id: `issue-map-zero-remaining` (prj3 `tdd/playlist.md`).

왜: hub 카드 미완료 배지가 이슈맵 머리 집계(`이슈 N건 · 완료 N건`)를 읽는다(prj1#Issue623).
  ① 종결 절차 3-2 가 `Issue_map.htm` 존재 시에만 돌아, 맵을 한 번도 안 만든 prj 는 배지가 영원히 `–`
  ② 생성기가 잔여 0건이면 맵을 지워(Issue606(A)) 마지막 이슈를 닫는 순간 배지가 0 이 아닌 `–`

검증 축:
  1. 잔여 0건 + 맵 부재 → 맵 생성(rc 0) · 기본 변형 집계 `이슈 N건 · 완료 N건` · GRAPH 블록에 `<svg` 없음
  2. 잔여 0건 + 기존 맵 → 지우지 않고 0건 집계로 갱신
  3. issue-closer-g «3-2» bash 블록을 맵 없는 fixture 에서 그대로 실행 → 맵 생성

mmdc 는 가짜 실행체로 대체한다(PATH 선두). 3-2 의 생성기 해석은 `CLAUDE_PLUGIN_ROOT` 로 이 저장소 생성기를 가리킨다.

실행:
    python3 ~/.claude/skills/issue-map/tests/test-zero-remaining.py
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "build_issue_map.py"
CLOSER = HERE.parents[2] / "commands" / "issue-closer-g.md"

# hub 배지 계약 — prj1 `services/hub/server.py` `_ISSUE_MAP_COUNT_BASE_RE` 와 같은 식
COUNT_BASE_RE = re.compile(r'data-variant="base"[^>]*>\s*이슈\s*(\d+)건\s*·\s*완료\s*(\d+)건')

ALL_DONE_MD = """# Issue Management
* Issue HWM: 2

# 🚧 진행중

# 📙 일반

# ✅ 완료
## Issue2: 두번째 이슈 (등록: 2026-10-09)
* 목적: 테스트
* depends: Issue1

## Issue1: 첫번째 이슈 (등록: 2026-10-09)
* 목적: 테스트
"""

REMAINING_MD = """# Issue Management
* Issue HWM: 2

# 🚧 진행중
## Issue2: 두번째 이슈 (등록: 2026-10-09)
* 목적: 테스트
* depends: Issue1

# 📙 일반

# ✅ 완료
## Issue1: 첫번째 이슈 (등록: 2026-10-09)
* 목적: 테스트
"""

FAKE_MMDC = r'''#!/usr/bin/env python3
import sys
a = sys.argv[1:]
open(a[a.index("-o") + 1], "w", encoding="utf-8").write(
    '<svg id="my-svg" width="100%" style="max-width: 400px;" viewBox="0 0 400 100" '
    'xmlns="http://www.w3.org/2000/svg"><g class="nodes"></g></svg>')
'''


class Fixture:
    """임시 repo·HOME·가짜 mmdc. `with` 로 쓴다."""

    def __init__(self, issue_md: str, existing_map: str | None = None):
        self.td = tempfile.TemporaryDirectory()
        tmp = Path(self.td.name)
        self.root = tmp / "repo"
        self.root.mkdir()
        (self.root / "Issue.md").write_text(issue_md, encoding="utf-8")
        if existing_map is not None:
            (self.root / "Issue_map.htm").write_text(existing_map, encoding="utf-8")
        home = tmp / "home"
        home.mkdir()
        bindir = tmp / "bin"
        bindir.mkdir()
        fake = bindir / "mmdc"
        fake.write_text(FAKE_MMDC, encoding="utf-8")
        fake.chmod(0o755)
        plugin = tmp / "plugin"
        (plugin / "skills" / "fpm-issue-map").mkdir(parents=True)
        (plugin / "skills" / "fpm-issue-map" / "build_issue_map.py").symlink_to(SCRIPT)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("FBOT_", "AOA_"))}
        self.env["PATH"] = f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}"
        self.env["HOME"] = str(home)
        self.env["CLAUDE_PLUGIN_ROOT"] = str(plugin)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.td.cleanup()

    @property
    def map_path(self) -> Path:
        return self.root / "Issue_map.htm"

    def run(self, cmd: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, cwd=self.root, env=self.env,
                              capture_output=True, text=True, timeout=60)


def graph_block(html_text: str) -> str:
    m = re.search(r"<!-- ISSUE-MAP:GRAPH:START -->(.*?)<!-- ISSUE-MAP:GRAPH:END -->",
                  html_text, re.S)
    return m.group(1) if m else ""


def closer_step_3_2() -> str:
    """issue-closer-g «3-2» 절의 첫 bash 블록 — 종결 절차가 실제로 돌리는 그 코드."""
    text = CLOSER.read_text(encoding="utf-8")
    sec = re.search(r"^### 3-2\..*?(?=^### )", text, re.S | re.M)
    if not sec:
        raise AssertionError("issue-closer-g.md 에 «### 3-2.» 절이 없다")
    code = re.search(r"```bash\n(.*?)```", sec.group(0), re.S)
    if not code:
        raise AssertionError("«3-2» 절에 bash 블록이 없다")
    return code.group(1)


class ZeroRemaining(unittest.TestCase):
    def test_creates_map_when_all_done(self):
        with Fixture(ALL_DONE_MD) as fx:
            r = fx.run([sys.executable, str(SCRIPT), "--no-cross"])
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            self.assertTrue(fx.map_path.exists(), f"잔여 0건이어도 맵을 만들어야 한다\n{r.stdout}")
            html_text = fx.map_path.read_text(encoding="utf-8")
            m = COUNT_BASE_RE.search(html_text)
            self.assertIsNotNone(m, "기본 변형 집계 문구(hub 배지 계약) 부재")
            self.assertEqual((m.group(1), m.group(2)), ("2", "2"))
            self.assertNotIn("<svg", graph_block(html_text),
                             "남은 노드 0건이면 GRAPH 블록에 <svg 가 없어야 한다(hub 🗺️ 숨김)")

    def test_keeps_existing_map_when_all_done(self):
        stale = '<div class="meta"><span class="im-v" data-variant="base">이슈 2건 · 완료 1건</span></div>'
        with Fixture(ALL_DONE_MD, existing_map=stale) as fx:
            r = fx.run([sys.executable, str(SCRIPT), "--no-cross"])
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            self.assertTrue(fx.map_path.exists(), "마지막 이슈 종결로 맵이 지워지면 배지가 `–` 가 된다")
            m = COUNT_BASE_RE.search(fx.map_path.read_text(encoding="utf-8"))
            self.assertEqual((m.group(1), m.group(2)), ("2", "2"), "0건 집계로 갱신돼야 한다")


class CloserStep(unittest.TestCase):
    def test_step_3_2_creates_missing_map(self):
        with Fixture(REMAINING_MD) as fx:
            self.assertFalse(fx.map_path.exists())
            r = fx.run(["bash", "-c", closer_step_3_2()])
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            self.assertTrue(fx.map_path.exists(), "맵이 없는 prj 도 종결 시 맵이 생겨야 한다")
            m = COUNT_BASE_RE.search(fx.map_path.read_text(encoding="utf-8"))
            self.assertEqual((m.group(1), m.group(2)), ("2", "1"))

    def test_step_3_2_new_map_stays_untracked_noise_free(self):
        """맵을 처음 만드는 prj 가 `.gitignore` 에 맵이 없어도 `git status` 에 미추적으로 뜨지 않는다."""
        with Fixture(REMAINING_MD) as fx:
            fx.run(["git", "init", "-q"])
            r = fx.run(["bash", "-c", closer_step_3_2()])
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            self.assertTrue(fx.map_path.exists())
            st = fx.run(["git", "status", "--porcelain", "--untracked-files=all"]).stdout
            self.assertNotIn("Issue_map.htm", st, "생성 산출물이 미추적 파일로 떠선 안 된다")
            self.assertFalse((fx.root / ".gitignore").exists(), "추적 파일(.gitignore)을 건드리지 않는다")

    def test_step_3_2_creates_map_when_all_done(self):
        with Fixture(ALL_DONE_MD) as fx:
            r = fx.run(["bash", "-c", closer_step_3_2()])
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            self.assertTrue(fx.map_path.exists(), "마지막 이슈 종결 후에도 맵이 있어야 한다")


if __name__ == "__main__":
    unittest.main(verbosity=2)
