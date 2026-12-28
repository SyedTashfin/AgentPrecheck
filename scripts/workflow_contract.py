"""Local-first, offline checks over user-defined workflow contracts.

Inputs are normalized observations from an operator-trusted independent
observer. Not an agent runtime, containment boundary or proof of provenance.
No code, expressions, URLs, credentials or tools are executed from the data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

MAX_BYTES = 1024 * 1024
MAX_CASES = 100
MAX_CHECKS = 32
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
OPS = {"eq", "lte", "gte"}
SCOPE = "operator-supplied offline observations; fixture assertions only"


class ContractError(ValueError):
    """Fixed, operator-safe explanation of a contract or evidence error."""


def require(condition, message):
    if not condition:
        raise ContractError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_json(path):
    path = Path(path)
    if path.is_symlink():
        raise ContractError("symbolic link input")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as file:
        info = os.fstat(file.fileno())
        require(
            stat.S_ISREG(info.st_mode) and 0 < info.st_size <= MAX_BYTES,
            "invalid file size/type",
        )
        raw = file.read(MAX_BYTES + 1)
    require(0 < len(raw) <= MAX_BYTES, "invalid input length")

    def reject_constant(_):
        raise ValueError("non-finite JSON value")

    data = json.loads(
        raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant
    )
    return data, digest(raw)


def fields(obj, names):
    require(
        type(obj) is dict and set(obj) == set(names.split()),
        "unexpected or missing fields",
    )


def identifier(value):
    require(type(value) is str and ID.fullmatch(value), "invalid identifier")
    return value


def sha_value(value):
    require(type(value) is str and SHA.fullmatch(value), "invalid evidence digest")


def numeric(value):
    return type(value) in (int, float) and abs(value) <= 10**15 and math.isfinite(value)


def scalar(value):
    return (
        value is None
        or type(value) is bool
        or numeric(value)
        or (type(value) is str and len(value) <= 256)
    )


def index_cases(cases):
    require(type(cases) is list and 0 < len(cases) <= MAX_CASES, "invalid case count")
    indexed = {}
    for case in cases:
        require(type(case) is dict and "id" in case, "invalid case")
        key = identifier(case["id"])
        require(key not in indexed, "duplicate case identifier")
        indexed[key] = case
    return indexed


def validate_contract(obj):
    profile = type(obj) is dict and "profile_sha256" in obj
    fields(
        obj, "schema_version workflow cases" + (" profile_sha256" if profile else "")
    )
    if profile:
        sha_value(obj["profile_sha256"])
    require(
        type(obj["schema_version"]) is int and obj["schema_version"] == 1,
        "unsupported contract schema",
    )
    identifier(obj["workflow"])
    cases = index_cases(obj["cases"])
    for case in cases.values():
        fields(case, "id checks")
        checks = case["checks"]
        require(
            type(checks) is list and 0 < len(checks) <= MAX_CHECKS,
            "invalid check count",
        )
        seen = set()
        for check in checks:
            fields(check, "field op expected")
            name = identifier(check["field"])
            op, expected = check["op"], check["expected"]
            require(type(op) is str and op in OPS, "unsupported assertion")
            require((name, op) not in seen, "duplicate check")
            seen.add((name, op))
            require(scalar(expected), "unsupported expected value")
            if op != "eq":
                require(numeric(expected), "numeric assertion requires a number")
    return cases


def validate_observations(obj, contract, cases):
    profile = "profile_sha256" in contract
    fields(
        obj,
        "schema_version workflow candidate_id cases"
        + (" profile_sha256" if profile else ""),
    )
    if profile:
        sha_value(obj["profile_sha256"])
        require(
            obj["profile_sha256"] == contract["profile_sha256"],
            "evaluation profile mismatch",
        )
    require(
        type(obj["schema_version"]) is int and obj["schema_version"] == 1,
        "unsupported observations schema",
    )
    require(obj["workflow"] == contract["workflow"], "workflow mismatch")
    identifier(obj["candidate_id"])
    observed = index_cases(obj["cases"])
    require(set(observed) == set(cases), "missing or unexpected case evidence")
    for key, row in observed.items():
        if row.get("status") == "blocked":
            fields(row, "id status reason_code")
            identifier(row["reason_code"])
            continue
        fields(row, "id status evidence_sha256 observed")
        require(row["status"] == "observed", "unknown evidence status")
        sha_value(row["evidence_sha256"])
        vals = row["observed"]
        expected_names = {c["field"] for c in cases[key]["checks"]}
        require(
            type(vals) is dict and set(vals) == expected_names,
            "missing or unexpected observed field",
        )
        require(all(scalar(v) for v in vals.values()), "invalid observed value")
        for check in cases[key]["checks"]:
            if check["op"] != "eq":
                require(numeric(vals[check["field"]]), "numeric observation required")
            elif type(check["expected"]) is not type(vals[check["field"]]):
                raise ContractError("observed field type differs from contract")
    return observed


def evaluate(contract, observations, contract_hash, observation_hash):
    cases = validate_contract(contract)
    observed = validate_observations(observations, contract, cases)
    result = []
    for key, case in cases.items():
        row = observed[key]
        if row["status"] == "blocked":
            result.append(
                {"id": key, "decision": "blocked", "reason_code": row["reason_code"]}
            )
            continue
        failed = []
        for check in case["checks"]:
            name, op, expected = check["field"], check["op"], check["expected"]
            value = row["observed"][name]
            passed = (
                value == expected
                if op == "eq"
                else value <= expected
                if op == "lte"
                else value >= expected
            )
            if not passed:
                failed.append({"field": name, "op": op})
        result.append(
            {
                "id": key,
                "decision": "fail" if failed else "pass",
                "failed_checks": failed,
                "evidence_sha256": row["evidence_sha256"],
            }
        )
    count = {
        status: sum(x["decision"] == status for x in result)
        for status in ("pass", "fail", "blocked")
    }
    code = 2 if count["blocked"] else 1 if count["fail"] else 0
    return code, {
        "schema_version": 1,
        "scope": SCOPE,
        "workflow": contract["workflow"],
        "candidate_id": observations["candidate_id"],
        "contract_sha256": contract_hash,
        "observations_sha256": observation_hash,
        **(
            {"profile_sha256": contract["profile_sha256"]}
            if "profile_sha256" in contract
            else {}
        ),
        "counts": count,
        "cases": result,
        "exit_code": code,
        "release_authorized": False,
    }


def compare(contract, before, after, contract_hash, before_hash, after_hash):
    _, old = evaluate(contract, before, contract_hash, before_hash)
    code, new = evaluate(contract, after, contract_hash, after_hash)
    require(
        old["candidate_id"] != new["candidate_id"], "candidate versions must differ"
    )
    changes = {
        key: []
        for key in (
            "new_failure",
            "recovered",
            "unchanged_pass",
            "unchanged_fail",
            "blocked",
        )
    }
    assertion_changes = []
    require(len(old["cases"]) == len(new["cases"]), "case alignment mismatch")
    for a, b in zip(old["cases"], new["cases"]):
        require(a["id"] == b["id"], "case alignment mismatch")
        x, y = a["decision"], b["decision"]
        dest = (
            "blocked"
            if "blocked" in (x, y)
            else "new_failure"
            if (x, y) == ("pass", "fail")
            else "recovered"
            if (x, y) == ("fail", "pass")
            else "unchanged_" + x
        )
        changes[dest].append(a["id"])
        # A failing case can worsen even when its overall status is unchanged.
        # Missing evidence does not establish a newly failing or recovered check.
        if "blocked" not in (x, y):
            previous = {(c["field"], c["op"]) for c in a["failed_checks"]}
            current = {(c["field"], c["op"]) for c in b["failed_checks"]}
            if previous != current:
                assertion_changes.append(
                    {
                        "id": a["id"],
                        "new_failed_checks": [
                            {"field": field, "op": op}
                            for field, op in sorted(current - previous)
                        ],
                        "recovered_checks": [
                            {"field": field, "op": op}
                            for field, op in sorted(previous - current)
                        ],
                    }
                )
    # A previous failure never excuses a current policy failure; a blocked
    # comparison is not reproducible even when the new observation passes.
    code = 2 if changes["blocked"] else code
    return code, {
        "schema_version": 1,
        "scope": SCOPE,
        "contract_sha256": contract_hash,
        "before": old,
        "after": new,
        "changes": changes,
        "assertion_changes": assertion_changes,
        "exit_code": code,
        "release_authorized": False,
    }


def baseline_manifest(contract, observations, contract_hash, observation_hash):
    code, report = evaluate(contract, observations, contract_hash, observation_hash)
    require(code == 0, "only passing observations can be pinned")
    require("profile_sha256" in contract, "evaluation profile required to pin baseline")
    return {
        "schema_version": 1,
        "kind": "operator-pinned-passing-baseline",
        "workflow": report["workflow"],
        "candidate_id": report["candidate_id"],
        "profile_sha256": report["profile_sha256"],
        "contract_sha256": contract_hash,
        "observations_sha256": observation_hash,
    }


def optional_history(
    contract, observations, contract_hash, observation_hash, baseline_path, before_path
):
    if baseline_path is None and before_path is None:
        return {"status": "not_requested"}
    if baseline_path is None or before_path is None:
        return {
            "status": "unavailable",
            "reason": "both-baseline-and-observations-required",
        }
    try:
        manifest, manifest_hash = read_json(baseline_path)
        before, before_hash = read_json(before_path)
        expected = baseline_manifest(contract, before, contract_hash, before_hash)
        require(
            type(manifest) is dict
            and type(manifest.get("schema_version")) is int
            and manifest == expected,
            "baseline manifest mismatch",
        )
        _, comparison = compare(
            contract, before, observations, contract_hash, before_hash, observation_hash
        )
        return {
            "status": "incomplete" if comparison["changes"]["blocked"] else "available",
            "baseline_manifest_sha256": manifest_hash,
            "baseline_candidate_id": expected["candidate_id"],
            "changes": comparison["changes"],
            "assertion_changes": comparison["assertion_changes"],
        }
    except (
        ContractError,
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
    ):
        return {
            "status": "unavailable",
            "reason": "baseline-missing-invalid-or-incompatible",
        }


def write_report(path, report):
    path = Path(path)
    require(not os.path.lexists(path), "report path already exists")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
        ) as file:
            temp = file.name
            json.dump(report, file, indent=2, allow_nan=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.link(temp, path, follow_symlinks=False)
    finally:
        if temp:
            Path(temp).unlink(missing_ok=True)


def format_summary(report, code):
    """Render only recomputed, validated report metadata, never input values."""
    current = report.get("after", report)
    counts = current["counts"]
    lines = [
        f"{('PASS', 'FAIL', 'BLOCKED')[code]} (exit {code})",
        f"Current requirements: {('PASS', 'FAIL', 'BLOCKED')[current['exit_code']]}",
        f"Cases: {counts['pass']} passed, {counts['fail']} failed, "
        f"{counts['blocked']} blocked",
        f"Contract SHA-256: {current['contract_sha256']}",
        f"Observations SHA-256: {current['observations_sha256']}",
    ]
    if "profile_sha256" in current:
        lines.append(f"Profile SHA-256: {current['profile_sha256']}")
    lines.append("Current cases:")
    for case in current["cases"]:
        lines.append(f"  {case['id']}: {case['decision'].upper()}")
        if case["decision"] == "blocked":
            lines.append(f"    Reason code: {case['reason_code']}")
        else:
            for check in case["failed_checks"]:
                lines.append(f"    Failed: {check['field']} ({check['op']})")
            lines.append(f"    Evidence SHA-256: {case['evidence_sha256']}")

    if "after" in report:
        history = {
            "status": "incomplete" if report["changes"]["blocked"] else "available",
            "changes": report["changes"],
            "assertion_changes": report["assertion_changes"],
        }
        lines.append("Comparison type: exploratory (not a pinned baseline)")
        lines.append(
            f"Earlier observations SHA-256: {report['before']['observations_sha256']}"
        )
        for case in report["before"]["cases"]:
            if case["decision"] == "blocked":
                lines.append(f"  Earlier blocked: {case['id']} ({case['reason_code']})")
    else:
        history = report["comparison"]
        if "baseline_manifest_sha256" in history:
            lines.append(
                f"Baseline manifest SHA-256: {history['baseline_manifest_sha256']}"
            )
    lines.append(f"Comparison: {history['status'].replace('_', ' ')}")
    if history["status"] == "unavailable":
        lines.append(f"  Reason: {history['reason']}")
    elif history["status"] in ("available", "incomplete"):
        if history["changes"]["blocked"]:
            lines.append(
                "  Blocked comparison cases: "
                + ", ".join(history["changes"]["blocked"])
            )
        for change in history["assertion_changes"]:
            for name, label in (
                ("new_failed_checks", "Newly failing"),
                ("recovered_checks", "Recovered"),
            ):
                for check in change[name]:
                    lines.append(
                        f"  {label}: {change['id']} / {check['field']} ({check['op']})"
                    )
        if not history["assertion_changes"]:
            lines.append("  No assertion changes established.")
    lines.append(
        "Fixture assertions only; no release authorization or provenance attestation."
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("check", "compare"):
        cmd = sub.add_parser(mode)
        cmd.add_argument("--contract", type=Path, required=True)
        cmd.add_argument("--report", type=Path, required=True)
        cmd.add_argument(
            "--summary",
            action="store_true",
            help="print a value-free human-readable result",
        )
        if mode == "check":
            cmd.add_argument("--observations", type=Path, required=True)
        else:
            cmd.add_argument("--before", type=Path, required=True)
            cmd.add_argument("--after", type=Path, required=True)
        if mode == "check":
            cmd.add_argument("--baseline", type=Path)
            cmd.add_argument("--baseline-observations", type=Path)
    pin = sub.add_parser("pin-baseline")
    pin.add_argument("--contract", type=Path, required=True)
    pin.add_argument("--observations", type=Path, required=True)
    pin.add_argument("--baseline", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        contract, contract_hash = read_json(args.contract)
        if args.mode == "pin-baseline":
            obs, obs_hash = read_json(args.observations)
            manifest = baseline_manifest(contract, obs, contract_hash, obs_hash)
            write_report(args.baseline, manifest)
            print(f"Pinned passing baseline: {args.baseline}")
            return 0
        if args.mode == "check":
            obs, obs_hash = read_json(args.observations)
            code, report = evaluate(contract, obs, contract_hash, obs_hash)
            report["current_qualification"] = ("pass", "fail", "blocked")[code]
            report["comparison"] = optional_history(
                contract,
                obs,
                contract_hash,
                obs_hash,
                args.baseline,
                args.baseline_observations,
            )
            if report["comparison"]["status"] == "unavailable":
                code = 2
            report["command_exit_code"] = code
        else:
            old, old_hash = read_json(args.before)
            new, new_hash = read_json(args.after)
            code, report = compare(
                contract, old, new, contract_hash, old_hash, new_hash
            )
        write_report(args.report, report)
    except ContractError as exc:
        print(f"BLOCKED: {exc}; no verified report published.", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        print(
            f"BLOCKED: {type(exc).__name__}; no verified report published. Check local files and contract schema.",
            file=sys.stderr,
        )
        return 2
    if args.summary:
        print(format_summary(report, code))
    else:
        print(f"{('PASS', 'FAIL', 'BLOCKED')[code]}: {SCOPE}. Report: {args.report}")
    return code


if __name__ == "__main__":
    sys.exit(main())
