import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / "scripts/workflow_starter.py"
CHECKER = ROOT / "scripts/workflow_contract.py"
EXAMPLE = ROOT / "examples/contracts/document-routing"


def inputs(tmp_path):
    draft, profile, output = (
        tmp_path / name for name in ("draft.json", "profile.json", "contract.json")
    )
    draft.write_bytes((EXAMPLE / "draft.json").read_bytes())
    profile.write_bytes((EXAMPLE / "profile.json").read_bytes())
    return draft, profile, output


def run_starter(draft, profile, output, reviewed=True):
    args = [
        sys.executable,
        str(STARTER),
        "--draft",
        str(draft),
        "--profile",
        str(profile),
        "--out",
        str(output),
    ]
    if reviewed:
        args.append("--reviewed")
    return subprocess.run(args, capture_output=True, text=True, timeout=5)


def run_checker(contract, observations, report):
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
        capture_output=True,
        text=True,
        timeout=5,
    )


def test_starter_requires_review_acknowledgement_and_no_overwrite(tmp_path):
    draft, profile, output = inputs(tmp_path)
    assert run_starter(draft, profile, output, reviewed=False).returncode == 2
    assert not output.exists()
    result = run_starter(draft, profile, output)
    assert result.returncode == 0
    data = json.loads(output.read_text())
    sha = hashlib.sha256(profile.read_bytes()).hexdigest()
    assert data == {**json.loads(draft.read_text()), "profile_sha256": sha}
    assert sha in result.stdout
    assert "no agent was tested" in result.stdout
    first = output.read_bytes()
    assert run_starter(draft, profile, output).returncode == 2
    assert output.read_bytes() == first
    assert set(tmp_path.iterdir()) == {draft, profile, output}


@pytest.mark.parametrize(
    "mutation",
    [
        "op",
        "duplicate-case",
        "draft-profile",
        "workflow",
        "profile-extra",
        "profile-version",
        "bad-revision",
        "missing-profile-field",
    ],
)
def test_invalid_or_unsupported_draft_profile_blocked(tmp_path, mutation):
    draft, profile, output = inputs(tmp_path)
    c, p = json.loads(draft.read_text()), json.loads(profile.read_text())
    if mutation == "op":
        c["cases"][0]["checks"][0]["op"] = "approx"
    elif mutation == "duplicate-case":
        c["cases"].append(copy.deepcopy(c["cases"][0]))
    elif mutation == "draft-profile":
        c["profile_sha256"] = "a" * 64
    elif mutation == "workflow":
        p["workflow"] = "different-workflow"
    elif mutation == "profile-extra":
        p["comments"] = "not for logs"
    elif mutation == "profile-version":
        p["schema_version"] = True
    elif mutation == "bad-revision":
        p["fixture_revision"] = ""
    else:
        p.pop("grader_revision")
    draft.write_text(json.dumps(c))
    profile.write_text(json.dumps(p))
    result = run_starter(draft, profile, output)
    assert result.returncode == 2
    assert not output.exists()
    assert "not for logs" not in result.stderr
    if mutation in {"profile-extra", "missing-profile-field"}:
        assert "profile must contain exactly" in result.stderr
        assert "grader_revision" in result.stderr


@pytest.mark.parametrize("name, expected", [("pass", 0), ("fail", 1), ("blocked", 2)])
def test_example_check_via_real_entrypoint(tmp_path, name, expected):
    draft, profile, output = inputs(tmp_path)
    assert run_starter(draft, profile, output).returncode == 0
    obs = EXAMPLE / f"observations-{name}.json"
    manifest = json.loads(obs.read_text())
    evidence_path = EXAMPLE / "example-evidence.json"
    evidence = json.loads(evidence_path.read_text())
    sha = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
    for item in manifest["cases"]:
        if item["status"] == "observed":
            assert item["evidence_sha256"] == sha
            assert item["observed"] == evidence[manifest["candidate_id"]][item["id"]]
    report = tmp_path / "report.json"
    result = run_checker(output, obs, report)
    assert result.returncode == expected
    data = json.loads(report.read_text())
    assert data["current_qualification"] == name
    assert data["command_exit_code"] == expected
    assert data["comparison"] == {"status": "not_requested"}
    assert data["release_authorized"] is False
    assert all("observed" not in case for case in data["cases"])


def test_missing_observations_and_missing_case_do_not_pass(tmp_path):
    draft, profile, output = inputs(tmp_path)
    assert run_starter(draft, profile, output).returncode == 0
    absent = tmp_path / "absent.json"
    report = tmp_path / "report.json"
    assert run_checker(output, absent, report).returncode == 2
    assert not report.exists()
    supplied = json.loads((EXAMPLE / "observations-pass.json").read_text())
    supplied["cases"].pop()
    absent.write_text(json.dumps(supplied))
    assert run_checker(output, absent, report).returncode == 2
    assert not report.exists()


def test_changed_profile_rejects_old_observations(tmp_path):
    draft, profile, output = inputs(tmp_path)
    current = json.loads(profile.read_text())
    current["fixture_revision"] = "synthetic-document-pair-v2"
    profile.write_text(json.dumps(current))
    assert run_starter(draft, profile, output).returncode == 0
    report = tmp_path / "report.json"
    assert (
        run_checker(output, EXAMPLE / "observations-pass.json", report).returncode == 2
    )
    assert not report.exists()
