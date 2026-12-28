"""Package local observer results; never run or qualify an agent.

The observer and redacted evidence must already be trusted by the operator.
A digest identifies bytes, not who produced them or whether they are true.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import stat
import sys
import json

from workflow_contract import (
    MAX_BYTES,
    ContractError,
    digest,
    fields,
    identifier,
    index_cases,
    read_json,
    require,
    sha_value,
    validate_contract,
    validate_observations,
    write_report,
)

MAX_TOTAL_EVIDENCE_BYTES = 8 * MAX_BYTES


def local_path(path):
    """Reject symlink traversal; caller supplies a trusted local directory."""
    path = Path(path).absolute()
    require(".." not in path.parts, "parent path segments are not allowed")
    require(path.resolve(strict=False) == path, "symbolic link path")
    return path


def evidence_bytes(root, name):
    """Read one bounded regular file directly under a local evidence root."""
    identifier(name)  # Deliberately only basenames, no directories or URLs.
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    path = root / name
    require(not path.is_symlink(), "symbolic link evidence")
    with os.fdopen(os.open(path, flags), "rb") as file:
        info = os.fstat(file.fileno())
        require(
            stat.S_ISREG(info.st_mode) and 0 < info.st_size <= MAX_BYTES,
            "invalid evidence file size/type",
        )
        raw = file.read(MAX_BYTES + 1)
    require(0 < len(raw) <= MAX_BYTES, "invalid evidence length")
    return raw


def prepare(contract_path, profile_path, results_path, evidence_dir, candidate_id):
    """Rebuild the observation envelope in memory from the trusted source files."""
    contract, contract_hash = read_json(local_path(contract_path))
    cases = validate_contract(contract)
    profile, profile_hash = read_json(local_path(profile_path))
    require(
        type(profile) is dict and contract.get("profile_sha256") == profile_hash,
        "reviewed profile mismatch or missing",
    )
    require(
        profile.get("workflow") == contract["workflow"], "profile workflow mismatch"
    )
    identifier(candidate_id)
    results, _ = read_json(local_path(results_path))
    fields(results, "schema_version cases")
    require(
        type(results["schema_version"]) is int and results["schema_version"] == 1,
        "unsupported observer results schema",
    )
    indexed = index_cases(results["cases"])
    require(set(indexed) == set(cases), "missing or unexpected case evidence")
    root = local_path(evidence_dir)
    require(root.is_dir(), "evidence directory required")
    total = 0
    used = set()
    rows = []
    for case_id in cases:
        row = indexed[case_id]
        if row.get("status") == "blocked":
            fields(row, "id status reason_code")
            rows.append(row)
            continue
        fields(row, "id status observed evidence_file")
        require(row["status"] == "observed", "unknown evidence status")
        name = identifier(row["evidence_file"])
        require(name not in used, "duplicate evidence file")
        used.add(name)
        raw = evidence_bytes(root, name)
        total += len(raw)
        require(total <= MAX_TOTAL_EVIDENCE_BYTES, "total evidence too large")
        rows.append(
            {
                "id": case_id,
                "status": "observed",
                "observed": row["observed"],
                "evidence_sha256": digest(raw),
            }
        )
    observations = {
        "schema_version": 1,
        "workflow": contract["workflow"],
        "profile_sha256": profile_hash,
        "candidate_id": candidate_id,
        "cases": rows,
    }
    # Reuse the grader's type/field/case checks, not its qualification logic.
    validate_observations(observations, contract, cases)
    encoded = (
        json.dumps(observations, indent=2, allow_nan=False).encode("utf-8") + b"\n"
    )
    require(len(encoded) <= MAX_BYTES, "packaged observations too large")
    return observations, {
        "contract_sha256": contract_hash,
        "profile_sha256": profile_hash,
        "observations_sha256": digest(encoded),
    }


def package(contract_path, profile_path, results_path, evidence_dir, candidate_id, out):
    """Validate and atomically create an existing schema-v1 observation envelope."""
    observations, receipt = prepare(
        contract_path, profile_path, results_path, evidence_dir, candidate_id
    )
    write_report(local_path(out), observations)
    return receipt


def verify(
    contract_path,
    profile_path,
    results_path,
    evidence_dir,
    candidate_id,
    existing,
    expected_contract_sha256,
    expected_observations_sha256,
):
    """Read-only re-verification of exact retained observation and evidence bytes."""
    sha_value(expected_contract_sha256)
    sha_value(expected_observations_sha256)
    _, receipt = prepare(
        contract_path, profile_path, results_path, evidence_dir, candidate_id
    )
    require(
        receipt["contract_sha256"] == expected_contract_sha256,
        "reviewed contract digest mismatch",
    )
    _, existing_hash = read_json(local_path(existing))
    require(
        existing_hash == receipt["observations_sha256"] == expected_observations_sha256,
        "retained observations or source evidence mismatch",
    )
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("contract", "profile", "results", "evidence-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="write a new observation envelope")
    mode.add_argument(
        "--verify-existing",
        type=Path,
        help="rebuild in memory and verify retained exact bytes",
    )
    parser.add_argument(
        "--expected-contract-sha256",
        help="independently retained contract digest; required for verification",
    )
    parser.add_argument(
        "--expected-observations-sha256",
        help="independently retained observations digest; required for verification",
    )
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument(
        "--trusted-observer",
        action="store_true",
        help="acknowledge operator trust in the observer and redacted evidence",
    )
    args = parser.parse_args(argv)
    try:
        require(args.trusted_observer, "operator trust acknowledgement required")
        inputs = (
            args.contract,
            args.profile,
            args.results,
            args.evidence_dir,
            args.candidate_id,
        )
        if args.verify_existing is not None:
            require(
                args.expected_contract_sha256 is not None
                and args.expected_observations_sha256 is not None,
                "expected contract and observations digests required for verification",
            )
            receipt = verify(
                *inputs,
                args.verify_existing,
                args.expected_contract_sha256,
                args.expected_observations_sha256,
            )
        else:
            require(
                args.expected_contract_sha256 is None
                and args.expected_observations_sha256 is None,
                "expected digests are only valid for verification",
            )
            receipt = package(*inputs, args.out)
    except ContractError as exc:
        print(f"BLOCKED: {exc}; no observations published.", file=sys.stderr)
        return 2
    except (
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        RuntimeError,
        OverflowError,
    ) as exc:
        print(
            f"BLOCKED: {type(exc).__name__}; no observations published.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(receipt, sort_keys=True))
    if args.verify_existing is not None:
        print(
            "Verified retained observation and source evidence bytes; not a qualification or authenticity check."
        )
    else:
        print(
            "Packaged observations only; run workflow_contract.py check for qualification."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
