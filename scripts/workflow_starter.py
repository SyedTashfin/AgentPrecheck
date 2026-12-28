"""Validate a reviewed, data-only workflow draft and bind its local profile.

No agent, external observer, or model is executed. The --reviewed flag is an
operator acknowledgement, not evidence of human review or authorization.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from workflow_contract import (
    ContractError,
    fields,
    identifier,
    read_json,
    require,
    validate_contract,
    write_report,
)


def prepare_contract(draft, profile, profile_hash):
    fields(draft, "schema_version workflow cases")
    validate_contract(draft)
    require(
        type(profile) is dict
        and set(profile)
        == {
            "schema_version",
            "workflow",
            "fixture_revision",
            "observer_revision",
            "grader_revision",
        },
        "profile must contain exactly schema_version, workflow, fixture_revision, "
        "observer_revision, grader_revision",
    )
    require(
        type(profile["schema_version"]) is int and profile["schema_version"] == 1,
        "unsupported starter profile schema",
    )
    require(profile["workflow"] == draft["workflow"], "workflow mismatch")
    for key in ("fixture_revision", "observer_revision", "grader_revision"):
        identifier(profile[key])
    contract = {**draft, "profile_sha256": profile_hash}
    validate_contract(contract)
    return contract


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--reviewed",
        action="store_true",
        help="acknowledge that you reviewed the local draft and profile",
    )
    args = parser.parse_args(argv)
    try:
        require(args.reviewed, "review the draft and profile before using --reviewed")
        draft, _ = read_json(args.draft)
        profile, profile_hash = read_json(args.profile)
        contract = prepare_contract(draft, profile, profile_hash)
        write_report(args.out, contract)
    except ContractError as exc:
        print(f"BLOCKED: {exc}; no contract published.", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        print(f"BLOCKED: {type(exc).__name__}; no contract published.", file=sys.stderr)
        return 2
    print(
        f"Prepared contract: {args.out}\n"
        f"Profile SHA-256: {profile_hash}\n"
        "Supply separate observations from your trusted observer; no agent was tested."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
