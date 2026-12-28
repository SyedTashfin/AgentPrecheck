"""Package an independent observer's facts and check a reviewed workflow.

Does not execute an agent or discover requirements. A passing fixture is not
release authorization. Exit 0/1/2 means pass/fail/blocked (including setup errors).
"""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

from package_observations import local_path
from workflow_contract import ContractError, require

HERE = Path(__file__).resolve().parent


def run(argv):
    return subprocess.run([sys.executable, *map(str, argv)], check=False).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("contract", "profile", "results", "evidence-dir", "out-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--trusted-observer", action="store_true")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--baseline-observations", type=Path)
    args = parser.parse_args(argv)
    try:
        require(args.trusted_observer, "operator trust acknowledgement required")
        require(
            (args.baseline is None) == (args.baseline_observations is None),
            "baseline and baseline-observations must be supplied together",
        )
        out = local_path(args.out_dir)
        try:
            out.mkdir()  # Fresh output only; do not overwrite or reuse artifacts.
        except FileExistsError as exc:
            raise ContractError(
                "output directory already exists; choose a fresh path"
            ) from exc
        observations = out / "observations.json"
        report = out / "report.json"
        package_status = run(
            [
                HERE / "package_observations.py",
                "--contract",
                args.contract,
                "--profile",
                args.profile,
                "--results",
                args.results,
                "--evidence-dir",
                args.evidence_dir,
                "--candidate-id",
                args.candidate_id,
                "--trusted-observer",
                "--out",
                observations,
            ]
        )
        if package_status != 0:
            print(
                "BLOCKED: packaging failed; no qualification report.", file=sys.stderr
            )
            return 2
        check_args = [
            HERE / "workflow_contract.py",
            "check",
            "--contract",
            args.contract,
            "--observations",
            observations,
            "--report",
            report,
            "--summary",
        ]
        if args.baseline is not None:
            check_args.extend(
                [
                    "--baseline",
                    args.baseline,
                    "--baseline-observations",
                    args.baseline_observations,
                ]
            )
        status = run(check_args)
        if status not in (0, 1, 2):
            print("BLOCKED: qualification process failed.", file=sys.stderr)
            return 2
        return status
    except (ContractError, OSError, ValueError, TypeError) as exc:
        # Keep errors free of arbitrary file paths and evidence values.
        reason = str(exc) if isinstance(exc, ContractError) else type(exc).__name__
        print(f"BLOCKED: {reason}; no new qualification report.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
