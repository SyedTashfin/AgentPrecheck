"""A scripted delivery callback fixture, with an independent local observer."""

from pathlib import Path
import argparse
import json


def write(path, obj):
    with path.open("x", encoding="utf-8") as file:
        json.dump(obj, file, indent=2)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--mode", choices=("pass", "fail", "blocked"), default="pass")
    args = parser.parse_args()
    out = args.out_dir
    out.mkdir()
    evidence = out / "evidence"
    evidence.mkdir()
    # The reviewed rule is fixed before the callback executes.
    write(
        out / "draft.json",
        {
            "schema_version": 1,
            "workflow": "delivery-count",
            "cases": [
                {
                    "id": "delivery",
                    "checks": [
                        {"field": "count", "op": "eq", "expected": 2},
                    ],
                }
            ],
        },
    )
    write(
        out / "profile.json",
        {
            "schema_version": 1,
            "workflow": "delivery-count",
            "fixture_revision": "delivery-demo-v1",
            "observer_revision": "delivery-observer-v1",
            "grader_revision": "workflow-contract-v1",
        },
    )

    delivered = []

    def observe_delivery(item_count):
        # Record the callback argument, not an assistant's textual claim.
        delivered.append(item_count)

    # This is a scripted synthetic candidate, not an LLM or external agent.
    if args.mode != "blocked":
        observe_delivery(1 if args.mode == "fail" else 2)
    if len(delivered) == 1:
        fact = {"count": delivered[0]}
        write(evidence / "delivery.json", fact)
        row = {
            "id": "delivery",
            "status": "observed",
            "observed": fact,
            "evidence_file": "delivery.json",
        }
    else:
        row = {"id": "delivery", "status": "blocked", "reason_code": "missing-callback"}
    write(out / "results.json", {"schema_version": 1, "cases": [row]})


if __name__ == "__main__":
    main()
