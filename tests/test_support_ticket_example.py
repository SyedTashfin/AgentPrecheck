"""The support-ticket example must prove PASS/FAIL/BLOCKED without inference."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "examples/contracts/support-ticket/run.py"


def test_scripted_ticket_example_and_pinned_baseline(tmp_path):
    out = tmp_path / "run"
    result = subprocess.run(
        [sys.executable, str(RUNNER), "--out", str(out)],
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    summary = json.loads((out / "summary.json").read_bytes())
    assert summary["mode"] == "scripted"
    assert summary["outcomes"] == {"reference": 0, "mapping-bug": 1, "missing": 2}
    assert summary["comparisons"] == {"mapping-bug": 1, "missing": 2}
    assert (
        summary["evaluator_model_tokens"] == 0
        and summary["release_authorized"] is False
    )
    for name in ("reference", "mapping-bug", "missing"):
        report = json.loads((out / f"{name}-report.json").read_bytes())
        assert report["release_authorized"] is False
        observations = json.loads((out / f"{name}-observations.json").read_bytes())
        for row in observations["cases"]:
            if row["status"] == "observed":
                evidence = out / f"{name}-{row['id']}-evidence.json"
                assert (
                    hashlib.sha256(evidence.read_bytes()).hexdigest()
                    == row["evidence_sha256"]
                )
    history = json.loads((out / "mapping-bug-history.json").read_bytes())["comparison"]
    assert history["changes"]["new_failure"] == ["closed-with-old-example"]
    assert history["assertion_changes"] == [
        {
            "id": "closed-with-old-example",
            "new_failed_checks": [{"field": "returned_status", "op": "eq"}],
            "recovered_checks": [],
        }
    ]
    baseline = (out / "reference-baseline.json").read_bytes()
    rerun = subprocess.run(
        [sys.executable, str(RUNNER), "--out", str(out)],
        capture_output=True,
        timeout=30,
    )
    assert (
        rerun.returncode != 0
        and (out / "reference-baseline.json").read_bytes() == baseline
    )


def test_actual_capture_replays_without_model_or_network(tmp_path):
    capture = RUNNER.parent / "capture"
    manifest = json.loads((capture / "manifest.json").read_bytes())
    entries = manifest["evidence"]
    assert set(entries) == {p.name for p in capture.glob("*.json")} - {"manifest.json"}
    for name, digest in entries.items():
        assert Path(name).name == name and not (capture / name).is_symlink()
        assert hashlib.sha256((capture / name).read_bytes()).hexdigest() == digest
    sums = {
        "requests": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "evaluator_model_tokens": 0,
    }
    for candidate in ("reference", "mapping-bug"):
        observations = json.loads(
            (capture / f"{candidate}-observations.json").read_bytes()
        )
        for row in observations["cases"]:
            record = capture / f"{candidate}-{row['id']}-evidence.json"
            assert row["status"] == "observed"
            assert (
                hashlib.sha256(record.read_bytes()).hexdigest()
                == row["evidence_sha256"]
            )
            raw = json.loads(record.read_bytes())
            assert (
                raw["completed"]
                and not raw["runtime_error"]
                and len(raw["events"]) == 1
            )
            assert row["observed"] == {**raw["events"][0], "callback_count": 1}
            assert raw["evaluator_model_tokens"] == 0
            for key in ("requests", "input_tokens", "output_tokens"):
                sums[key] += raw["usage"][key]
    assert sums == manifest["usage"]
    checker = ROOT / "scripts/workflow_contract.py"
    for candidate, code in (("reference", 0), ("mapping-bug", 1)):
        report = tmp_path / f"{candidate}-report.json"
        args = [
            sys.executable,
            str(checker),
            "check",
            "--contract",
            str(capture / "contract.json"),
            "--observations",
            str(capture / f"{candidate}-observations.json"),
            "--report",
            str(report),
        ]
        if candidate == "mapping-bug":
            args += [
                "--baseline",
                str(capture / "reference-baseline.json"),
                "--baseline-observations",
                str(capture / "reference-observations.json"),
            ]
        run = subprocess.run(args, capture_output=True, timeout=15, check=False)
        assert run.returncode == code, run.stderr
        replay = json.loads(report.read_bytes())
        assert replay["release_authorized"] is False
        assert replay["counts"] == (
            {"pass": 3, "fail": 0, "blocked": 0}
            if code == 0
            else {"pass": 2, "fail": 1, "blocked": 0}
        )
        if code == 1:
            assert replay["comparison"]["changes"]["new_failure"] == [
                "closed-with-old-example"
            ]
            assert replay["comparison"]["assertion_changes"] == [
                {
                    "id": "closed-with-old-example",
                    "new_failed_checks": [{"field": "returned_status", "op": "eq"}],
                    "recovered_checks": [],
                }
            ]
