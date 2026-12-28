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
    "fixture, code, counts",
    [
        ("reference", 0, (6, 0, 0)),
        ("approval-bug", 1, (6, 1, 0)),
        ("missing", 2, (1, 0, 1)),
    ],
)
def test_gitlab_junit(tmp_path, fixture, code, counts):
    job = yaml.safe_load(EXAMPLE.read_text())["agentprecheck"]
    assert job["artifacts"]["when"] == "always"
    assert not job.get("allow_failure", False)
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", "\n".join(job["script"])],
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
