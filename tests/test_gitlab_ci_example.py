"""Run the GitLab job's script locally against the checked-out evaluator."""

import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/gitlab-ci/agentprecheck.yml"


@pytest.mark.parametrize(
    "fixture, corrupt, code, counts",
    [
        ("reference", False, 0, (6, 0, 0)),
        ("approval-bug", False, 1, (6, 1, 0)),
        ("missing", False, 2, (1, 0, 1)),
        ("reference", True, 2, (1, 0, 1)),
        ("typo", False, 2, (1, 0, 1)),
    ],
)
def test_gitlab_junit(tmp_path, fixture, corrupt, code, counts):
    job = yaml.safe_load(EXAMPLE.read_text())["agentprecheck"]
    assert job["artifacts"]["when"] == "always"
    assert not job.get("allow_failure", False)
    script = "\n".join(job["script"])
    if corrupt:
        # Only a successful launch with real evidence can exercise replay alone.
        script = script.replace(
            "replay=0",
            'test "$launch" -eq 0 && test -s "$out/suite.json" || exit 99\n'
            'echo "{}" > "$out/suite.json"\nreplay=0',
        )
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        cwd=ROOT,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "TMPDIR": str(tmp_path),
            "CI_PROJECT_DIR": str(tmp_path),
            "FIXTURE": fixture,
        },
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == code, result.stderr
    report = tmp_path / job["artifacts"]["reports"]["junit"]
    suite = ET.parse(report).getroot()
    assert tuple(int(suite.get(k)) for k in ("tests", "failures", "errors")) == counts
    if fixture == "typo":
        assert suite.find("testcase").get("name") == "fixture"
        assert not report.with_suffix(".json").exists()
