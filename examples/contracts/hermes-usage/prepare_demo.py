"""Generate fictional Hermes-shaped ledger metadata for the delivery fixture."""

import argparse
import json
from pathlib import Path


def write(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--mode", choices=("complete", "partial", "missing"), default="complete"
    )
    args = parser.parse_args()
    original = json.loads(args.observations.read_bytes())
    # This generator only supports the included delivery callback fixture.
    if original["workflow"] != "delivery-count" or [
        row["id"] for row in original["cases"]
    ] != ["delivery"]:
        raise SystemExit("Use the included scripted delivery fixture")
    args.out_dir.mkdir()
    usage_name = None
    if args.mode != "missing":
        usage_name = "delivery-usage.json"
        write(
            args.out_dir / usage_name,
            {
                "completed": args.mode == "complete",
                "failed": False,
                "partial": args.mode == "partial",
                "interrupted": False,
                "input_tokens": 25,
                "output_tokens": 11,
                "total_tokens": 36,
                "api_calls": 1,
            },
        )
    write(
        args.out_dir / "runs.json",
        {
            "schema_version": 1,
            "workflow": original["workflow"],
            "candidate_id": original["candidate_id"],
            "profile_sha256": original["profile_sha256"],
            "hermes_version": "1.1.1",
            "cases": [
                {
                    "id": "delivery",
                    "process_exit": 0
                    if args.mode == "complete"
                    else 2
                    if args.mode == "partial"
                    else None,
                    "usage_file": usage_name,
                }
            ],
        },
    )


if __name__ == "__main__":
    main()
