"""Derive a single transparent control from the pinned public synthetic report."""

import argparse
import hashlib
import json
from pathlib import Path

PINNED = "8eed76c9cf6f33aafe3083cae2dc471a8287f4f7c6cb50602f5b7bc3ab4a142d"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    raw = args.source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PINNED:
        raise SystemExit("Unexpected public recording hash")
    report = json.loads(raw)
    matches = [
        item for item in report["report"]["evidence"] if item["source"] == "metric"
    ]
    if len(matches) != 1:
        raise SystemExit("Unexpected metric citation count")
    matches[0]["detail"] = (
        "p95 window summary has min 420ms and max 2130ms across six samples; ordering unavailable."
    )
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False)


if __name__ == "__main__":
    main()
