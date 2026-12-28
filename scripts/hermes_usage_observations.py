"""Conservatively gate existing workflow observations with Hermes v1.1.1 usage files.

No Hermes process is launched. The operator pairs one recorded native process
exit and usage file per case with an independently collected observation.
Neither the process metadata nor the observer's claims are authenticated.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from package_observations import local_path
from workflow_contract import (
    MAX_BYTES,
    ContractError,
    digest,
    fields,
    identifier,
    index_cases,
    read_json,
    require,
    validate_contract,
    validate_observations,
    write_report,
)

COUNTERS = ("input_tokens", "output_tokens", "total_tokens", "api_calls")
OPTIONAL_STOP_FLAGS = ("partial", "interrupted")
MAX_COUNTER = 10**12


def count(value):
    return type(value) is int and 0 <= value <= MAX_COUNTER


def ledger_status(ledger, process_exit):
    """Return fixed status and main-loop counters; never expose raw ledger strings."""
    require(type(ledger) is dict, "invalid usage ledger")
    main = {name: ledger.get(name) for name in COUNTERS}
    counters = main if all(count(value) for value in main.values()) else None
    # v1.1.1 writes null for absent optional stop flags; its own exit mapper
    # treats those as not stopped. Require explicit completed, false failed,
    # observed exit 0, and the exact keys emitted by the pinned writer.
    if process_exit is None:
        reason = "process-exit-missing"
    elif process_exit != 0:
        reason = "process-exit-nonzero"
    elif (
        ledger.get("completed") is not True
        or ledger.get("failed") is not False
        or any(
            name not in ledger
            or (ledger[name] is not False and ledger[name] is not None)
            for name in OPTIONAL_STOP_FLAGS
        )
        or "failure" in ledger
    ):
        reason = "native-completion-unverified"
    elif counters is None:
        reason = "native-usage-unverified"
    else:
        reason = None
    # An empty/missing auxiliary record may mean persistence was unavailable.
    # Do not infer grand totals or billing/latency from it.
    return {
        "runtime_status": "blocked" if reason else "completed",
        "reason_code": reason,
        "main_usage": counters,
        "auxiliary_usage": "not-verified",
    }


def adapt(contract_path, profile_path, observations_path, runs_path, ledger_dir, out):
    contract, contract_hash = read_json(local_path(contract_path))
    cases = validate_contract(contract)
    profile, profile_hash = read_json(local_path(profile_path))
    require(
        type(profile) is dict
        and profile.get("workflow") == contract["workflow"]
        and contract.get("profile_sha256") == profile_hash,
        "reviewed profile mismatch or missing",
    )
    observations, observer_hash = read_json(local_path(observations_path))
    original = validate_observations(observations, contract, cases)
    runs, run_hash = read_json(local_path(runs_path))
    fields(
        runs, "schema_version workflow candidate_id profile_sha256 hermes_version cases"
    )
    require(
        type(runs["schema_version"]) is int and runs["schema_version"] == 1,
        "unsupported run metadata schema",
    )
    require(
        runs["workflow"] == contract["workflow"]
        and runs["candidate_id"] == observations["candidate_id"]
        and runs["profile_sha256"] == profile_hash
        and runs["hermes_version"] == "1.1.1",
        "runtime identity mismatch or unsupported Hermes version",
    )
    indexed = index_cases(runs["cases"])
    require(set(indexed) == set(cases), "missing or unexpected runtime case")
    root = local_path(ledger_dir)
    require(root.is_dir(), "usage directory required")
    used = set()
    for row in indexed.values():
        fields(row, "id process_exit usage_file")
        code = row["process_exit"]
        require(
            code is None or (type(code) is int and 0 <= code <= 255),
            "invalid process exit",
        )
        if row["usage_file"] is not None:
            name = identifier(row["usage_file"])
            require(name not in used, "duplicate usage file")
            used.add(name)
    receipts = []
    normalized = []
    for key in cases:
        row = indexed[key]
        source = original[key]
        if row["usage_file"] is None:
            status = {
                "runtime_status": "blocked",
                "reason_code": "native-usage-missing",
                "main_usage": None,
                "auxiliary_usage": "not-verified",
            }
            ledger_hash = None
        else:
            # Missing or malformed runtime evidence is an explicit blocked case,
            # not a silently dropped case or proof of a business failure.
            try:
                ledger, ledger_hash = read_json(local_path(root / row["usage_file"]))
                status = ledger_status(ledger, row["process_exit"])
            except (
                OSError,
                ValueError,
                TypeError,
                RecursionError,
                RuntimeError,
                OverflowError,
            ):
                status = {
                    "runtime_status": "blocked",
                    "reason_code": "native-usage-invalid-or-missing",
                    "main_usage": None,
                    "auxiliary_usage": "not-verified",
                }
                ledger_hash = None
        if status["runtime_status"] == "blocked":
            normalized.append(
                {
                    "id": key,
                    "status": "blocked",
                    "reason_code": status["reason_code"],
                }
            )
        else:
            normalized.append(source)
        receipts.append(
            {
                "id": key,
                "usage_sha256": ledger_hash,
                "process_exit": row["process_exit"],
                "observer_status": source["status"],
                **status,
            }
        )
    output = {**observations, "cases": normalized}
    validate_observations(output, contract, cases)
    encoded = (json.dumps(output, indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(len(encoded) <= MAX_BYTES, "adapted observations too large")
    write_report(local_path(out), output)
    return {
        "schema_version": 1,
        "source": "hermes-v1.1.1-oneshot-usage",
        "contract_sha256": contract_hash,
        "profile_sha256": profile_hash,
        "observer_observations_sha256": observer_hash,
        "runtime_index_sha256": run_hash,
        "observations_sha256": digest(encoded),
        "cases": receipts,
        "release_authorized": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("contract", "profile", "observations", "runs", "ledger-dir", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument(
        "--trusted-observer",
        action="store_true",
        help="acknowledge operator trust in observer and run pairing",
    )
    args = parser.parse_args(argv)
    try:
        require(args.trusted_observer, "operator trust acknowledgement required")
        receipt = adapt(
            args.contract,
            args.profile,
            args.observations,
            args.runs,
            args.ledger_dir,
            args.out,
        )
    except ContractError as exc:
        print(f"BLOCKED: {exc}; no adapted observations published.", file=sys.stderr)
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
            f"BLOCKED: {type(exc).__name__}; no adapted observations published.",
            file=sys.stderr,
        )
        return 2
    # stdout is a digest receipt, not a qualification verdict. Persist it alongside
    # original inputs if reproducibility matters.
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
