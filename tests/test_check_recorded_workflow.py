"""One-command entry point for trusted recorded workflow results."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def cli(root, name, *args):
    return subprocess.run(
        [sys.executable, str(root / name), *map(str, args)],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=15,
    )


@pytest.fixture
def bundle(tmp_path):
    archive = tmp_path / "offline.zip"
    assert cli(ROOT, "scripts/package_offline.py", "--out", archive).returncode == 0
    extract = tmp_path / "extract"
    extract.mkdir()
    with zipfile.ZipFile(archive) as z:
        manifest = json.loads(z.read("manifest.json"))
        for path, digest in manifest["files"].items():
            assert hashlib.sha256(z.read(path)).hexdigest() == digest
        z.extractall(extract)
    return extract


def observer_fixture(bundle, mode):
    work = bundle / mode
    assert (
        cli(
            bundle,
            "examples/contracts/observer-packaging/record.py",
            "--out-dir",
            work,
            "--mode",
            mode,
        ).returncode
        == 0
    )
    assert (
        cli(
            bundle,
            "scripts/workflow_starter.py",
            "--draft",
            work / "draft.json",
            "--profile",
            work / "profile.json",
            "--reviewed",
            "--out",
            work / "contract.json",
        ).returncode
        == 0
    )
    return work


def check_args(work, output):
    return [
        "--contract",
        work / "contract.json",
        "--profile",
        work / "profile.json",
        "--results",
        work / "results.json",
        "--evidence-dir",
        work / "evidence",
        "--candidate-id",
        f"candidate-{work.name}",
        "--out-dir",
        output,
    ]


@pytest.mark.parametrize(("mode", "code"), [("pass", 0), ("fail", 1), ("blocked", 2)])
def test_composed_command_matches_existing_cli(bundle, mode, code):
    work = observer_fixture(bundle, mode)
    result = cli(
        bundle,
        "scripts/check_recorded_workflow.py",
        *check_args(work, work / "combined"),
        "--trusted-observer",
    )
    assert result.returncode == code, result.stderr
    standalone = work / "standalone.json"
    assert (
        cli(
            bundle,
            "scripts/package_observations.py",
            "--contract",
            work / "contract.json",
            "--profile",
            work / "profile.json",
            "--results",
            work / "results.json",
            "--evidence-dir",
            work / "evidence",
            "--candidate-id",
            f"candidate-{work.name}",
            "--trusted-observer",
            "--out",
            standalone,
        ).returncode
        == 0
    )
    report = work / "standalone-report.json"
    assert (
        cli(
            bundle,
            "scripts/workflow_contract.py",
            "check",
            "--contract",
            work / "contract.json",
            "--observations",
            standalone,
            "--report",
            report,
        ).returncode
        == code
    )
    assert standalone.read_bytes() == (work / "combined/observations.json").read_bytes()
    assert report.read_bytes() == (work / "combined/report.json").read_bytes()
    assert json.loads(report.read_bytes())["release_authorized"] is False
    old = report.read_bytes()
    assert (
        cli(
            bundle,
            "scripts/check_recorded_workflow.py",
            *check_args(work, work / "combined"),
            "--trusted-observer",
        ).returncode
        == 2
    )
    assert (work / "combined/report.json").read_bytes() == old


def test_rejects_missing_trust_or_baseline_half_without_output(bundle):
    work = observer_fixture(bundle, "pass")
    output = work / "combined"
    script = "scripts/check_recorded_workflow.py"
    assert cli(bundle, script, *check_args(work, output)).returncode == 2
    assert not output.exists()
    assert (
        cli(
            bundle,
            script,
            *check_args(work, output),
            "--trusted-observer",
            "--baseline",
            work / "fake-baseline.json",
        ).returncode
        == 2
    )
    assert not output.exists()


def test_invalid_observer_no_report(bundle):
    work = observer_fixture(bundle, "pass")
    output = work / "combined"
    (work / "evidence/delivery.json").unlink()
    result = cli(
        bundle,
        "scripts/check_recorded_workflow.py",
        *check_args(work, output),
        "--trusted-observer",
    )
    assert result.returncode == 2
    assert not (output / "report.json").exists()
    assert not (output / "observations.json").exists()


def test_pinned_comparison_fails_on_regression(bundle):
    ref = observer_fixture(bundle, "pass")
    candidate = observer_fixture(bundle, "fail")
    script = "scripts/check_recorded_workflow.py"
    assert (
        cli(
            bundle, script, *check_args(ref, ref / "combined"), "--trusted-observer"
        ).returncode
        == 0
    )
    baseline = ref / "baseline.json"
    prior = ref / "combined/observations.json"
    assert (
        cli(
            bundle,
            "scripts/workflow_contract.py",
            "pin-baseline",
            "--contract",
            ref / "contract.json",
            "--observations",
            prior,
            "--baseline",
            baseline,
        ).returncode
        == 0
    )
    output = candidate / "combined"
    r = cli(
        bundle,
        script,
        *check_args(candidate, output),
        "--trusted-observer",
        "--baseline",
        baseline,
        "--baseline-observations",
        prior,
    )
    assert r.returncode == 1, r.stderr
    report = json.loads((output / "report.json").read_bytes())
    assert report["comparison"]["status"] == "available"
    assert report["release_authorized"] is False
