"""Exercise the copyable Bash gate locally, without uploading artifacts."""

import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from agent_release_gate.suite_report import verify

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "examples/github-actions/agentprecheck.yml"
BASELINE = ROOT / "integrations/deepagents/captures/scoped/reference.json"


@pytest.mark.parametrize(
    "fixture, corrupt, launch, replay, junit",
    [
        ("reference", False, 0, 0, (6, 0, 0)),
        ("approval-bug", False, 1, 1, (6, 1, 0)),
        ("missing", False, 2, 2, (1, 0, 1)),
        ("reference", True, 0, 2, (1, 0, 1)),
    ],
)
def test_synthetic_evidence(tmp_path, fixture, corrupt, launch, replay, junit):
    workflow = yaml.safe_load(WORKFLOW.read_text())
    gate, upload, promote = workflow["jobs"]["qualify"]["steps"][-3:]
    script = gate["run"]
    if corrupt:
        # Damage a real passing report between launch and independent replay.
        script = script.replace("replay=0", 'echo "{}" > "$out/suite.json"\nreplay=0')
    outputs = tmp_path / "outputs"
    summary = tmp_path / "summary.md"
    assert promote["if"] == "success()"
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", f"(\n{script}\n)\n{promote['run']}"],
        cwd=ROOT,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "TMPDIR": str(tmp_path),
            "FIXTURE": fixture,
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_OUTPUT": str(outputs),
            "GITHUB_STEP_SUMMARY": str(summary),
        },
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == (launch or replay), result.stderr
    assert ("Simulated promotion only" in result.stdout) == (launch == replay == 0)
    assert f"Launcher exit {launch} · Replay exit {replay}" in summary.read_text()

    # Resolve only the explicit upload paths, including on failed runs.
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["if"] == "${{ !cancelled() && steps.gate.outputs.verdict != '' }}"
    assert upload["with"]["path"].splitlines() == [
        "${{ steps.gate.outputs.verdict }}",
        "${{ steps.gate.outputs.junit }}",
        "${{ steps.gate.outputs.report }}",
    ]
    paths = dict(line.split("=", 1) for line in outputs.read_text().splitlines())
    (out,) = tmp_path.glob("agentprecheck.*")
    expected = {"verdict": str(out / "verdict.txt"), "junit": str(out / "suite.xml")}
    if replay != 2:
        expected["report"] = str(out / "suite.json")
    assert paths == expected
    suite = ET.parse(paths["junit"]).getroot()
    assert tuple(int(suite.get(k)) for k in ("tests", "failures", "errors")) == junit
    verdict = Path(paths["verdict"]).read_text()
    if replay == 2:
        assert verdict.startswith("BLOCKED:")
        assert "fixture_gate_pass" not in summary.read_text()
    else:
        code, decision = verify(Path(paths["report"]), BASELINE)
        assert code == replay
        assert verdict.startswith(f"Decision: {decision['decision']}")
