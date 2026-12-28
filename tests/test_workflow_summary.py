"""CLI summary regression checks over local, deterministic fixture data."""

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/workflow_contract.py"
EXAMPLE = ROOT / "examples/contracts/document-routing"


def run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def setup(tmp_path):
    target = tmp_path / "contract.json"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/workflow_starter.py"),
            "--draft",
            str(EXAMPLE / "draft.json"),
            "--profile",
            str(EXAMPLE / "profile.json"),
            "--reviewed",
            "--out",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return target


def check(tmp_path, contract, obs, name, *extra):
    target = tmp_path / name
    result = run(
        "check",
        "--contract",
        contract,
        "--observations",
        obs,
        "--report",
        target,
        "--summary",
        *extra,
    )
    return result, target


def test_summary_exact_fixture_controls(tmp_path):
    c = setup(tmp_path)
    for name, code, word in (
        ("pass", 0, "PASS"),
        ("fail", 1, "FAIL"),
        ("blocked", 2, "BLOCKED"),
    ):
        result, target = check(
            tmp_path, c, EXAMPLE / f"observations-{name}.json", f"{name}.json"
        )
        assert result.returncode == code
        assert result.stdout.startswith(f"{word} (exit {code})")
        report = json.loads(target.read_text())
        counts = report["counts"]
        assert (
            f"Cases: {counts['pass']} passed, {counts['fail']} failed, "
            f"{counts['blocked']} blocked"
        ) in result.stdout
        assert report["contract_sha256"] in result.stdout
        assert report["observations_sha256"] in result.stdout
        assert "Comparison: not requested" in result.stdout
        assert "no release authorization" in result.stdout
        assert str(tmp_path) not in result.stdout


def test_summary_pinned_regression_and_invalid_baseline(tmp_path):
    c = setup(tmp_path)
    earlier = EXAMPLE / "observations-pass.json"
    baseline = tmp_path / "baseline.json"
    assert (
        run(
            "pin-baseline",
            "--contract",
            c,
            "--observations",
            earlier,
            "--baseline",
            baseline,
        ).returncode
        == 0
    )
    args = ("--baseline", baseline, "--baseline-observations", earlier)
    result, _ = check(
        tmp_path, c, EXAMPLE / "observations-fail.json", "bad.json", *args
    )
    assert result.returncode == 1
    assert "Comparison: available" in result.stdout
    assert "Newly failing:" in result.stdout
    assert "Baseline manifest SHA-256:" in result.stdout
    baseline.write_text("{}")
    result, _ = check(tmp_path, c, earlier, "invalid.json", *args)
    assert result.returncode == 2
    assert "Current requirements: PASS" in result.stdout
    assert "Comparison: unavailable" in result.stdout
    assert "baseline-missing-invalid-or-incompatible" in result.stdout


def test_summary_recovery_and_blocked_precedence(tmp_path):
    c = setup(tmp_path)
    result = run(
        "compare",
        "--contract",
        c,
        "--before",
        EXAMPLE / "observations-fail.json",
        "--after",
        EXAMPLE / "observations-pass.json",
        "--report",
        tmp_path / "compare.json",
        "--summary",
    )
    assert result.returncode == 0
    assert "Recovered:" in result.stdout
    assert "exploratory (not a pinned baseline)" in result.stdout
    blocked = json.loads((EXAMPLE / "observations-fail.json").read_text())
    blocked["cases"][1] = {
        "id": blocked["cases"][1]["id"],
        "status": "blocked",
        "reason_code": "no-observation",
    }
    source = tmp_path / "blocked.json"
    source.write_text(json.dumps(blocked))
    result, _ = check(tmp_path, c, source, "mixed.json")
    assert result.returncode == 2
    assert "1 failed, 1 blocked" in result.stdout
    assert "Reason code: no-observation" in result.stdout


def test_summary_omits_raw_values_and_paths_and_never_overwrites(tmp_path):
    c = setup(tmp_path)
    contract = json.loads(c.read_text())
    contract.pop("profile_sha256")
    c.write_text(json.dumps(contract))
    observations = json.loads((EXAMPLE / "observations-pass.json").read_text())
    observations.pop("profile_sha256")
    # Preserve exact valid schema; modify existing string field only.
    string_field = next(
        k for k, v in observations["cases"][0]["observed"].items() if type(v) is str
    )
    observations["cases"][0]["observed"][string_field] = "PRIVATE-RAW-VALUE"
    source = tmp_path / "PRIVATE-PATH.json"
    source.write_text(json.dumps(observations))
    result, target = check(tmp_path, c, source, "new.json")
    assert result.returncode == 1, result.stderr
    assert "PRIVATE-RAW-VALUE" not in result.stdout + target.read_text()
    assert "PRIVATE-PATH" not in result.stdout
    previous = target.read_bytes()
    result, _ = check(tmp_path, c, source, "new.json")
    assert result.returncode == 2
    assert not result.stdout
    assert target.read_bytes() == previous
    source.write_text('{"PRIVATE-MALFORMED":')
    result, target = check(tmp_path, c, source, "malformed.json")
    assert result.returncode == 2
    assert not target.exists()
    assert "PRIVATE-MALFORMED" not in result.stdout + result.stderr
