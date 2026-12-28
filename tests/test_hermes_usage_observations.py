"""Offline v1.1.1 ledger shapes, not a Hermes invocation or model benchmark."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "scripts/hermes_usage_observations.py"
CHECK = ROOT / "scripts/workflow_contract.py"


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args):
    return subprocess.run(
        [sys.executable, *map(str, args)], capture_output=True, text=True, timeout=10
    )


def ledger():
    # Upstream writer fields; opaque metadata is intentionally not exposed.
    return {
        "estimated_cost_usd": None,
        "cost_status": None,
        "cost_source": None,
        "input_tokens": 25,
        "output_tokens": 11,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "reasoning_tokens": 0,
        "total_tokens": 36,
        "api_calls": 1,
        "model": "private-model",
        "provider": "private-provider",
        "session_id": "private-session",
        "completed": True,
        "failed": False,
        "partial": False,
        "interrupted": False,
        "turn_exit_reason": None,
        "service_tier": None,
    }


@pytest.fixture
def setup(tmp_path):
    profile = tmp_path / "profile.json"
    contract = tmp_path / "contract.json"
    original = tmp_path / "original.json"
    runs = tmp_path / "runs.json"
    out = tmp_path / "adapted.json"
    ledgers = tmp_path / "ledgers"
    ledgers.mkdir()
    write(profile, {"workflow": "delivery"})
    write(
        contract,
        {
            "schema_version": 1,
            "workflow": "delivery",
            "profile_sha256": sha(profile),
            "cases": [
                {
                    "id": "delivery",
                    "checks": [{"field": "count", "op": "eq", "expected": 2}],
                },
                {
                    "id": "review",
                    "checks": [{"field": "needs_review", "op": "eq", "expected": True}],
                },
            ],
        },
    )
    write(
        original,
        {
            "schema_version": 1,
            "workflow": "delivery",
            "profile_sha256": sha(profile),
            "candidate_id": "fixture-v1",
            "cases": [
                {
                    "id": "delivery",
                    "status": "observed",
                    "evidence_sha256": "a" * 64,
                    "observed": {"count": 2},
                },
                {
                    "id": "review",
                    "status": "observed",
                    "evidence_sha256": "b" * 64,
                    "observed": {"needs_review": True},
                },
            ],
        },
    )
    write(
        runs,
        {
            "schema_version": 1,
            "workflow": "delivery",
            "candidate_id": "fixture-v1",
            "profile_sha256": sha(profile),
            "hermes_version": "1.1.1",
            "cases": [
                {"id": "delivery", "process_exit": 0, "usage_file": "delivery.json"},
                {"id": "review", "process_exit": 0, "usage_file": "review.json"},
            ],
        },
    )
    write(ledgers / "delivery.json", ledger())
    write(ledgers / "review.json", ledger())
    args = [
        ADAPTER,
        "--contract",
        contract,
        "--profile",
        profile,
        "--observations",
        original,
        "--runs",
        runs,
        "--ledger-dir",
        ledgers,
        "--out",
        out,
        "--trusted-observer",
    ]
    return args, contract, profile, original, runs, ledgers, out


@pytest.mark.parametrize(
    "change,expected",
    [
        ("complete", 0),
        ("business-fail", 1),
        ("observer-blocked", 2),
        ("partial", 2),
        ("interrupted", 2),
        ("failed", 2),
        ("null-flags", 0),
        ("missing-flag", 2),
        ("bad-flag", 2),
        ("null-completed", 2),
        ("nonzero", 2),
        ("exit-unknown", 2),
        ("missing-ledger", 2),
        ("missing-index-ledger", 2),
        ("bad-ledger", 2),
        ("oversize", 2),
        ("nonfinite", 2),
        ("negative", 2),
        ("bool-counter", 2),
        ("symlink", 2),
        ("failure-present", 2),
    ],
)
def test_adapter_then_real_checker(setup, change, expected):
    args, contract, profile, original, runs, ledgers, out = setup
    usage = ledger()
    run_index = json.loads(runs.read_text())
    source = json.loads(original.read_text())
    if change == "business-fail":
        source["cases"][0]["observed"]["count"] = 1
    elif change == "observer-blocked":
        source["cases"][0] = {
            "id": "delivery",
            "status": "blocked",
            "reason_code": "no-observation",
        }
    elif change in ("partial", "interrupted", "failed"):
        usage[change] = True
    elif change == "null-flags":
        # Native writer uses get() and can emit null partial/interrupted.
        usage["partial"] = usage["interrupted"] = None
    elif change == "missing-flag":
        del usage["partial"]
    elif change == "bad-flag":
        usage["partial"] = 0
    elif change == "null-completed":
        usage["completed"] = None
    elif change == "nonzero":
        run_index["cases"][0]["process_exit"] = 130
    elif change == "exit-unknown":
        run_index["cases"][0]["process_exit"] = None
    elif change == "missing-index-ledger":
        run_index["cases"][0]["usage_file"] = None
    elif change == "nonfinite":
        usage["total_tokens"] = float("nan")
    elif change == "negative":
        usage["api_calls"] = -1
    elif change == "bool-counter":
        usage["api_calls"] = True
    elif change == "failure-present":
        usage["failure"] = "private-error"
    write(original, source)
    write(runs, run_index)
    path = ledgers / "delivery.json"
    write(path, usage)
    if change == "missing-ledger":
        path.unlink()
    elif change == "bad-ledger":
        path.write_text('{"failed":false,"failed":true}')
    elif change == "oversize":
        path.write_bytes(b"x" * (1024 * 1024 + 1))
    elif change == "symlink":
        path.unlink()
        path.symlink_to(profile)
    result = run(args)
    assert result.returncode == 0, result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["observations_sha256"] == sha(out)
    assert receipt["contract_sha256"] == sha(contract)
    assert receipt["observer_observations_sha256"] == sha(original)
    assert "private-" not in result.stdout
    assert receipt["release_authorized"] is False
    assert receipt["cases"][1]["auxiliary_usage"] == "not-verified"
    report = out.with_name("report.json")
    checked = run(
        [
            CHECK,
            "check",
            "--contract",
            contract,
            "--observations",
            out,
            "--report",
            report,
        ]
    )
    assert checked.returncode == expected, checked.stderr
    assert json.loads(report.read_bytes())["release_authorized"] is False
    assert '"observed"' not in report.read_text()
    if expected == 2:
        assert json.loads(out.read_bytes())["cases"][0]["status"] == "blocked"


@pytest.mark.parametrize(
    "change",
    [
        "duplicate",
        "omitted",
        "traversal",
        "unknown",
        "bad-exit",
        "shared-ledger",
        "profile-change",
        "wrong-version",
        "wrong-candidate",
        "wrong-workflow",
        "ack",
        "overwrite",
    ],
)
def test_invalid_metadata_does_not_publish(setup, change):
    args, _, profile, _, runs, _, out = setup
    data = json.loads(runs.read_text())
    row = data["cases"][0]
    if change == "duplicate":
        data["cases"].append(row)
    elif change == "omitted":
        data["cases"].pop()
    elif change == "traversal":
        row["usage_file"] = "../profile.json"
    elif change == "unknown":
        row["id"] = "unknown"
    elif change == "bad-exit":
        row["process_exit"] = True
    elif change == "shared-ledger":
        row["usage_file"] = "review.json"
    elif change == "profile-change":
        profile.write_text("{}")
    elif change == "wrong-version":
        data["hermes_version"] = "1.2.0"
    elif change == "wrong-candidate":
        data["candidate_id"] = "other"
    elif change == "wrong-workflow":
        data["workflow"] = "other"
    elif change == "ack":
        args.remove("--trusted-observer")
    elif change == "overwrite":
        out.write_bytes(b"keep")
    write(runs, data)
    assert run(args).returncode == 2
    if change == "overwrite":
        assert out.read_bytes() == b"keep"
    else:
        assert not out.exists()


def test_replay_and_baseline_incomplete(setup):
    args, contract, _, original, runs, ledgers, out = setup
    first = run(args)
    assert first.returncode == 0
    replay = out.with_name("replay.json")
    args[args.index("--out") + 1] = replay
    second = run(args)
    assert second.returncode == 0
    assert replay.read_bytes() == out.read_bytes()
    assert first.stdout == second.stdout
    baseline = out.with_name("baseline.json")
    pin = run(
        [
            CHECK,
            "pin-baseline",
            "--contract",
            contract,
            "--observations",
            out,
            "--baseline",
            baseline,
        ]
    )
    assert pin.returncode == 0, pin.stderr
    baseline_bytes = baseline.read_bytes()
    source = json.loads(original.read_text())
    source["candidate_id"] = "fixture-v2"
    write(original, source)
    index = json.loads(runs.read_text())
    index["candidate_id"] = "fixture-v2"
    index["cases"][0]["process_exit"] = 2
    write(runs, index)
    candidate = out.with_name("candidate.json")
    args[args.index("--out") + 1] = candidate
    assert run(args).returncode == 0
    report = out.with_name("comparison.json")
    result = run(
        [
            CHECK,
            "check",
            "--contract",
            contract,
            "--observations",
            candidate,
            "--baseline",
            baseline,
            "--baseline-observations",
            out,
            "--report",
            report,
        ]
    )
    assert result.returncode == 2, result.stderr
    decision = json.loads(report.read_bytes())
    assert decision["current_qualification"] == "blocked"
    assert decision["comparison"]["status"] == "incomplete"
    assert baseline.read_bytes() == baseline_bytes
