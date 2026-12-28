import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "scripts/package_observations.py"
CHECK = ROOT / "scripts/workflow_contract.py"


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def sh(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def fixture(tmp_path):
    profile = write(tmp_path / "profile.json", {"workflow": "delivery-count"})
    contract = write(
        tmp_path / "contract.json",
        {
            "schema_version": 1,
            "workflow": "delivery-count",
            "profile_sha256": sh(profile),
            "cases": [
                {
                    "id": "delivery",
                    "checks": [{"field": "count", "op": "eq", "expected": 2}],
                },
                {
                    "id": "review",
                    "checks": [{"field": "review", "op": "eq", "expected": True}],
                },
            ],
        },
    )
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "delivery.json").write_bytes(b'{"count":2}\n')
    (evidence / "review.json").write_bytes(b'{"review":true}\n')
    results = {
        "schema_version": 1,
        "cases": [
            {
                "id": "delivery",
                "status": "observed",
                "observed": {"count": 2},
                "evidence_file": "delivery.json",
            },
            {
                "id": "review",
                "status": "observed",
                "observed": {"review": True},
                "evidence_file": "review.json",
            },
        ],
    }
    source = write(tmp_path / "results.json", results)
    out = tmp_path / "observations.json"
    args = [
        sys.executable,
        str(PACK),
        "--contract",
        str(contract),
        "--profile",
        str(profile),
        "--evidence-dir",
        str(evidence),
        "--results",
        str(source),
        "--candidate-id",
        "synthetic-v1",
        "--trusted-observer",
        "--out",
        str(out),
    ]
    return args, results, source, out, evidence, contract, profile


def run(args):
    return subprocess.run(args, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("decision,code", [("pass", 0), ("fail", 1), ("blocked", 2)])
def test_package_then_qualify(fixture, decision, code):
    args, results, source, out, evidence, contract, profile = fixture
    if decision == "fail":
        results["cases"][0]["observed"]["count"] = 1
        (evidence / "delivery.json").write_bytes(b'{"count":1}\n')
    elif decision == "blocked":
        results["cases"][0] = {
            "id": "delivery",
            "status": "blocked",
            "reason_code": "no-observation",
        }
        (evidence / "delivery.json").unlink()
    write(source, results)
    packed = run(args)
    assert packed.returncode == 0, packed.stderr
    receipt = json.loads(packed.stdout.splitlines()[0])
    assert receipt == {
        "contract_sha256": sh(contract),
        "profile_sha256": sh(profile),
        "observations_sha256": sh(out),
    }
    envelope = json.loads(out.read_bytes())
    assert envelope["cases"][1]["evidence_sha256"] == sh(evidence / "review.json")
    assert "evidence_file" not in out.read_text()
    report = out.with_name("report.json")
    checked = run(
        [
            sys.executable,
            str(CHECK),
            "check",
            "--contract",
            str(contract),
            "--observations",
            str(out),
            "--report",
            str(report),
        ]
    )
    assert checked.returncode == code, checked.stderr
    report_obj = json.loads(report.read_bytes())
    assert report_obj["current_qualification"] == decision
    assert report_obj["release_authorized"] is False
    assert "observed" not in report.read_text()


@pytest.mark.parametrize(
    "change",
    [
        "duplicate",
        "omitted",
        "unexpected",
        "wrong_type",
        "missing_file",
        "duplicate_file",
        "traversal",
        "absolute",
        "url",
        "nonfinite",
        "extra",
        "symlink",
        "oversize",
        "profile_mismatch",
        "ack",
        "empty",
        "fifo",
        "results_duplicate_key",
    ],
)
def test_invalid_input_never_writes(fixture, change):
    args, results, source, out, evidence, contract, profile = fixture
    row = results["cases"][0]
    if change == "duplicate":
        results["cases"].append(row)
    elif change == "omitted":
        results["cases"].pop()
    elif change == "unexpected":
        row["id"] = "not-reviewed"
    elif change == "wrong_type":
        row["observed"]["count"] = True
    elif change == "missing_file":
        row["evidence_file"] = "missing.json"
    elif change == "duplicate_file":
        row["evidence_file"] = "review.json"
    elif change == "traversal":
        row["evidence_file"] = "../profile.json"
    elif change == "absolute":
        row["evidence_file"] = str(profile)
    elif change == "url":
        row["evidence_file"] = "https://example.invalid"
    elif change == "nonfinite":
        row["observed"]["count"] = float("nan")
    elif change == "extra":
        row["observed"]["extra"] = "unused"
    elif change == "symlink":
        (evidence / "delivery.json").unlink()
        (evidence / "delivery.json").symlink_to(profile)
    elif change == "oversize":
        (evidence / "delivery.json").write_bytes(b"a" * (1024 * 1024 + 1))
    elif change == "profile_mismatch":
        profile.write_text("{}")
    elif change == "ack":
        args.remove("--trusted-observer")
    elif change == "empty":
        (evidence / "delivery.json").write_bytes(b"")
    elif change == "fifo":
        import os

        (evidence / "delivery.json").unlink()
        os.mkfifo(evidence / "delivery.json")
    write(source, results)
    if change == "results_duplicate_key":
        source.write_text('{"schema_version":1,"schema_version":1,"cases":[]}')
    packed = run(args)
    assert packed.returncode == 2, packed.stdout
    assert not out.exists()


def test_preserves_existing_destination(fixture):
    args, _, _, out, *_ = fixture
    out.write_bytes(b"keep")
    assert run(args).returncode == 2
    assert out.read_bytes() == b"keep"


def test_rejects_symlink_evidence_root(fixture):
    args, _, _, out, evidence, *_ = fixture
    alias = evidence.with_name("alias")
    alias.symlink_to(evidence, target_is_directory=True)
    args[args.index("--evidence-dir") + 1] = str(alias)
    assert run(args).returncode == 2
    assert not out.exists()


def verify_args(fixture):
    args, _, _, out, _, contract, _ = fixture
    verify = args.copy()
    verify[verify.index("--out")] = "--verify-existing"
    return verify + [
        "--expected-contract-sha256",
        sh(contract),
        "--expected-observations-sha256",
        sh(out),
    ]


def test_read_only_verify_archived_evidence(fixture):
    args, _, _, out, *_ = fixture
    packaged = run(args)
    assert packaged.returncode == 0, packaged.stderr
    original = out.read_bytes()
    assert b"\r\n" not in original  # canonical bytes even on Windows
    verified = run(verify_args(fixture))
    assert verified.returncode == 0, verified.stderr
    assert json.loads(verified.stdout.splitlines()[0]) == json.loads(
        packaged.stdout.splitlines()[0]
    )
    assert out.read_bytes() == original


@pytest.mark.parametrize(
    "mutation",
    [
        "evidence",
        "facts",
        "observations",
        "contract",
        "both",
        "missing",
        "profile",
        "digest",
    ],
)
def test_verify_blocks_modified_archive(fixture, mutation):
    args, results, source, out, evidence, contract, profile = fixture
    assert run(args).returncode == 0
    verify = verify_args(fixture)
    original = out.read_bytes()
    if mutation == "evidence":
        (evidence / "delivery.json").write_bytes(b'{"count":1}\n')
    elif mutation == "facts":
        results["cases"][0]["observed"]["count"] = 1
        write(source, results)
    elif mutation == "observations":
        out.write_bytes(original + b"\n")
    elif mutation == "contract":
        obj = json.loads(contract.read_bytes())
        obj["cases"][0]["checks"][0]["expected"] = 1
        write(contract, obj)
    elif mutation == "both":
        results["cases"][0]["observed"]["count"] = 1
        write(source, results)
        (evidence / "delivery.json").write_bytes(b'{"count":1}\n')
        out.unlink()
        assert run(args).returncode == 0
    elif mutation == "missing":
        (evidence / "delivery.json").unlink()
    elif mutation == "profile":
        profile.write_bytes(profile.read_bytes() + b"\n")
    elif mutation == "digest":
        verify[-1] = "z" * 64
    bytes_before = out.read_bytes()
    verified = run(verify)
    assert verified.returncode == 2, verified.stdout
    assert out.read_bytes() == bytes_before


def test_verification_requires_both_independent_digests(fixture):
    args, _, _, out, *_ = fixture
    assert run(args).returncode == 0
    verify = verify_args(fixture)
    assert run(verify[:-2]).returncode == 2
    assert out.exists()
