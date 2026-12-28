"""Public no-dependency entry point for the scripted workflow controls."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")


@unittest.skipUnless(BASH, "Bash is required for the public entry point")
class WorkflowDemoTest(unittest.TestCase):
    def test_cold_no_uv_and_no_inherited_credentials(self):
        with tempfile.TemporaryDirectory() as name:
            temp = Path(name)
            tools = temp / "bin"
            tools.mkdir()
            (tools / "python3").symlink_to(sys.executable)
            uv = tools / "uv"
            uv.write_text("#!/bin/sh\nexit 99\n")
            uv.chmod(0o700)
            env = {
                "HOME": name,
                "TMPDIR": name,
                "PATH": str(tools) + os.pathsep + os.defpath,
                "ANTHROPIC_API_KEY": "synthetic-not-a-credential",
                "DEEPSEEK_API_KEY": "synthetic-not-a-credential",
                "PYTHONPATH": str(temp / "not-importable"),
                "HTTP_PROXY": "http://127.0.0.1:9",
            }
            outputs = []
            for _ in range(2):
                result = subprocess.run(
                    [BASH, str(ROOT / "try-agent.sh"), "workflow-demo"],
                    cwd=temp,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("Preparing locked local environment", result.stdout)
                self.assertNotIn("synthetic-not-a-credential", result.stdout)
                directory = next(
                    Path(line.removeprefix("Evidence directory: "))
                    for line in result.stdout.splitlines()
                    if line.startswith("Evidence directory: ")
                )
                self.assertTrue(directory.resolve().is_relative_to(temp.resolve()))
                summary = json.loads((directory / "summary.json").read_text())
                self.assertEqual(
                    summary["outcomes"],
                    {"reference": 0, "mapping-bug": 1, "missing": 2},
                )
                self.assertEqual(
                    summary["comparisons"], {"mapping-bug": 1, "missing": 2}
                )
                self.assertEqual(summary["evaluator_model_tokens"], 0)
                self.assertIs(summary["release_authorized"], False)
                outputs.append(directory)
            self.assertNotEqual(*outputs)
            self.assertTrue((outputs[0] / "summary.json").exists())
            result = subprocess.run(
                [BASH, str(ROOT / "try-agent.sh"), "workflow-demo", "--live"],
                cwd=temp,
                env=env,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Evidence directory:", result.stdout)


if __name__ == "__main__":
    unittest.main()
