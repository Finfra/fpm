#!/usr/bin/env python3
# test_cli_runner_aoa_env_issue678.py — Issue678 회귀 (prj1 Req6 · prj3#Issue1221 ③ 이관)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 왜: hub 는 원장을 `FBOT_AOA_DIR`(env 없으면 `~/.claude/data/aoa`)로 읽지만, CliRunner 가 띄우는 prj3 `fbot-lead.py` 는
#   `AOA_MEMORY_DIR` 를 hub 프로세스 env 상속에만 맡겼다. env 없이 뜬 hub(launchd 등)에선 자식이 prj3#Issue1187 fail-loud 로
#   «AOA_MEMORY_DIR 지정할 것» 오류를 낸다. 지키는 것:
#     ① CliRunner 에 aoa_dir 를 주면 자식 env `AOA_MEMORY_DIR` = aoa_dir (부모 env 에 없을 때)
#     ② 부모 env 에 다른 값이 있어도 hub 가 읽는 원장(aoa_dir)이 이긴다 — hub 와 CLI 가 같은 원장
#     ③ 신원 env(FBOT_ID·CLAUDE_CODE_SESSION_ID) 제거·FBOT_REVIEW_DIR 명시는 그대로
#     ④ server.py 호출부가 FBOT_AOA_DIR 를 넘긴다(배선)
#
# 실행: python3 plugins/fpm-core/services/hub/test_cli_runner_aoa_env_issue678.py
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fbot_review_exec", os.path.join(HERE, "fbot_review_exec.py"))
ex = importlib.util.module_from_spec(spec)
sys.path.insert(0, HERE)
spec.loader.exec_module(ex)

STUB = r'''import json, os, sys
print(json.dumps({k: os.environ.get(k) for k in ("AOA_MEMORY_DIR", "FBOT_REVIEW_DIR", "FBOT_ID", "CLAUDE_CODE_SESSION_ID")}))
'''


class CliRunnerAoaEnv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.stub = os.path.join(self.tmp, "fbot-lead.py")
        with open(self.stub, "w", encoding="utf-8") as f:
            f.write(STUB)
        self.saved = {k: os.environ.get(k) for k in ("AOA_MEMORY_DIR", "FBOT_ID", "CLAUDE_CODE_SESSION_ID")}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _child_env(self, **kw):
        r = ex.CliRunner(self.stub, review_dir=os.path.join(self.tmp, "rv"), python=sys.executable, **kw)
        rc, out, err = r.run(["isolation", "status"])
        self.assertEqual(rc, 0, err)
        return json.loads(out)

    def test_aoa_dir_when_parent_unset(self):
        os.environ.pop("AOA_MEMORY_DIR", None)
        env = self._child_env(aoa_dir="/x/aoa")
        self.assertEqual(env["AOA_MEMORY_DIR"], "/x/aoa")

    def test_aoa_dir_beats_parent(self):
        os.environ["AOA_MEMORY_DIR"] = "/other/aoa"
        env = self._child_env(aoa_dir="/x/aoa")
        self.assertEqual(env["AOA_MEMORY_DIR"], "/x/aoa")

    def test_identity_stripped_and_review_dir_kept(self):
        os.environ["FBOT_ID"] = "fbot-x"
        os.environ["CLAUDE_CODE_SESSION_ID"] = "sid"
        env = self._child_env(aoa_dir="/x/aoa")
        self.assertIsNone(env["FBOT_ID"])
        self.assertIsNone(env["CLAUDE_CODE_SESSION_ID"])
        self.assertEqual(env["FBOT_REVIEW_DIR"], os.path.join(self.tmp, "rv"))

    def test_server_wires_fbot_aoa_dir(self):
        src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
        calls = re.findall(r"fbot_review_exec\.CliRunner\(([^\n]*)\)", src)
        self.assertTrue(calls, "server.py 에 CliRunner 호출부 없음")
        for c in calls:
            self.assertIn("FBOT_AOA_DIR", c, f"CliRunner 호출에 FBOT_AOA_DIR 미전달: {c}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
