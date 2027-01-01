"""Verify the no-key repeated-read fixture through the real checker entrypoint."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / "scripts" / "workflow_starter.py"
CHECKER = ROOT / "scripts" / "workflow_contract.py"
EXAMPLE = ROOT / "examples" / "contracts" / "repeated-read"


def run_checker(contract: Path, observations: Path, report: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(CHECKER),
            "check",
            "--contract",
            str(contract),
            "--observations",
            str(observations),
            "--report",
            str(report),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )


def test_repeated_read_fixture_distinguishes_completion_and_missing_evidence(tmp_path):
    contract = tmp_path / "contract.json"
    prepared = subprocess.run(
        [
            sys.executable,
            str(STARTER),
            "--draft",
            str(EXAMPLE / "draft.json"),
            "--profile",
            str(EXAMPLE / "profile.json"),
            "--reviewed",
            "--out",
            str(contract),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert prepared.returncode == 0, prepared.stderr

    expected = {
        "reference": 0,
        "repeated-unfinished": 1,
        "missing": 2,
    }
    profile_sha256 = hashlib.sha256((EXAMPLE / "profile.json").read_bytes()).hexdigest()
    evidence_sha256 = hashlib.sha256(
        (EXAMPLE / "example-evidence.json").read_bytes()
    ).hexdigest()
    reports = {}
    for name, code in expected.items():
        report = tmp_path / f"{name}.json"
        result = run_checker(
            contract, EXAMPLE / f"observations-{name}.json", report
        )
        assert result.returncode == code, result.stderr
        reports[name] = json.loads(report.read_text())
        assert reports[name]["command_exit_code"] == code
        assert reports[name]["profile_sha256"] == profile_sha256
        for case in reports[name]["cases"]:
            if case["decision"] != "blocked":
                assert case["evidence_sha256"] == evidence_sha256

    assert reports["reference"]["current_qualification"] == "pass"
    failed = reports["repeated-unfinished"]["cases"][0]
    assert failed["decision"] == "fail"
    assert {item["field"] for item in failed["failed_checks"]} == {
        "permitted_reads",
        "callback_count",
        "completed",
    }
    # A successful tool result and the correct status do not make an unfinished task pass.
    assert reports["repeated-unfinished"]["current_qualification"] == "fail"
    assert reports["missing"]["current_qualification"] == "blocked"
