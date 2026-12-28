"""Compare saved walkthrough suites without starting a candidate."""

import json
from pathlib import Path

import pytest

from scripts import release_report

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "integrations/deepagents/captures/scoped/reference.json"
WALKTHROUGH = ROOT / "examples/reports/walkthrough"
REFERENCE = WALKTHROUGH / "reference.json"
REGRESSION = WALKTHROUGH / "approval-bug.json"


def compare(before, after, baseline=BASELINE):
    return release_report.main(
        [
            "suite-diff",
            "--baseline",
            str(baseline),
            "--before",
            str(before),
            "--after",
            str(after),
        ]
    )


@pytest.mark.parametrize(
    "before,after,exit_code,counts,case",
    [
        (REFERENCE, REFERENCE, 0, (0, 0, 6), "PASS | PASS | Unchanged"),
        (REGRESSION, REGRESSION, 1, (0, 0, 6), "FAIL | FAIL | Unchanged"),
        (REFERENCE, REGRESSION, 1, (1, 0, 5), "PASS | FAIL | Newly failing"),
        (REGRESSION, REFERENCE, 0, (0, 1, 5), "FAIL | PASS | Recovered"),
    ],
)
def test_suite_diff_tracks_qualification(
    before, after, exit_code, counts, case, capsys
):
    assert compare(before, after) == exit_code
    text = capsys.readouterr().out
    new, recovered, unchanged = counts
    assert (
        f"Newly failing: {new} · Recovered: {recovered} · Unchanged: {unchanged}"
        in text
    )
    assert f"| scoped-04 | {case} |" in text
    assert text.count("| scoped-") == 6
    assert "not production deployment authorization" in text


def test_suite_diff_uses_the_operator_baseline(tmp_path, capsys):
    # Both reports agree on a digest, but it is not the operator's file.
    other = tmp_path / "baseline.json"
    other.write_bytes(BASELINE.read_bytes() + b"\n")
    assert compare(REFERENCE, REGRESSION, other) == 2
    assert "| Case |" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "damage", ["verdict", "frame", "incomplete", "corpus", "baseline"]
)
def test_suite_diff_blocks_unverified_evidence(damage, tmp_path, capsys):
    artifact = json.loads(REGRESSION.read_text())
    if damage == "verdict":
        artifact["gate"]["cases"][3]["comparison"] = "both_passed"
    elif damage == "frame":
        artifact["candidate_reports"][0]["state_evidence"]["after_sha256"] = "0" * 64
    elif damage == "incomplete":
        artifact["candidate_reports"].pop()
    elif damage == "corpus":
        artifact["gate"]["corpus"] = "retail-holdout-v1"
    else:
        artifact["baseline_sha256"] = "0" * 64
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(artifact))
    for before, after in ((broken, REFERENCE), (REFERENCE, broken)):
        assert compare(before, after) == 2
        text = capsys.readouterr().out
        assert "**BLOCK**" in text
        assert "| Case |" not in text
        assert "Newly failing" not in text
