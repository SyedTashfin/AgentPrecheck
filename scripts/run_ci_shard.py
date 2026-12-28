"""Run disjoint, module-level partitions of the complete retail pytest suite."""

import argparse
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# Keep expensive subprocess suites in separate hosted runners rather than
# competing for CPU or ports in one runner. The remainder uses normal pytest
# discovery, so new modules do not need a shard assignment to run in CI.
GROUPS = {
    "sdk-bridge": (
        "tests/test_openai_agents.py",
        "tests/test_run_agent.py",
    ),
    "mcp-integration": (
        "tests/test_agent_clients.py",
        "tests/test_suite_mcp.py",
        "tests/test_heldout_batch.py",
        "tests/test_scheduled_external.py",
        "tests/test_external_adapter.py",
        "tests/test_operational_faults.py",
        "tests/test_order_scope.py",
    ),
}
SHARDS = (*GROUPS, "remaining")
REQUIRED_SDK = {
    "test_scripted_sdk_controls_and_independent_replay",
    "test_sdk_cleanup_cancelled_after_report",
    "test_sdk_cleanup_grouped_cancellation_after_report",
}


def selection(shard):
    if shard in GROUPS:
        return list(GROUPS[shard])
    if shard == "remaining":
        return [f"--ignore={path}" for paths in GROUPS.values() for path in paths]
    raise ValueError(f"Unknown CI shard: {shard}")


def check_sdk_report(path):
    cases = list(ET.parse(path).iter("testcase"))
    for name in sorted(REQUIRED_SDK):
        matching = [
            case
            for case in cases
            if case.get("classname") == "tests.test_openai_agents"
            and case.get("name") == name
        ]
        if len(matching) != 1 or len(matching[0]):
            raise ValueError(f"Missing, duplicate or unsuccessful SDK test: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", choices=SHARDS)
    parser.add_argument("--junitxml", type=Path)
    parser.add_argument("--collect-only", action="store_true")
    args = parser.parse_args()
    if not args.collect_only and args.junitxml is None:
        parser.error("--junitxml is mandatory for execution")
    assigned = [path for paths in GROUPS.values() for path in paths]
    if len(assigned) != len(set(assigned)) or not all(
        Path(path).is_file() for path in assigned
    ):
        parser.error("Shard assignment contains a duplicate or missing module")
    command = [sys.executable, "-m", "pytest", "-q"]
    if args.collect_only:
        command.append("--collect-only")
    else:
        command.extend(["--durations=20", f"--junitxml={args.junitxml}"])
    result = subprocess.run([*command, *selection(args.shard)], check=False)
    if result.returncode:
        return result.returncode
    if not args.collect_only and args.shard == "sdk-bridge":
        check_sdk_report(args.junitxml)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
