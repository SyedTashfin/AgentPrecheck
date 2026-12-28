"""Run a synthetic tool-callback workflow or replay its saved evidence."""

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[2] / "scripts"
MODES = {"reference": 0, "regressed": 1, "missing": 2}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open("x") as file:
        json.dump(value, file, sort_keys=True, indent=2, allow_nan=False)
        file.write("\n")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def cli(script, expected, *args):
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / script), *map(str, args)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    require(
        result.returncode == expected,
        f"{script}: expected {expected}, got {result.returncode}: {result.stderr}",
    )


class Queue:
    """Independent synthetic service, holding actual resulting state and events."""

    def __init__(self, initial):
        self.records = dict(initial)
        self.events = []

    def enqueue(self, incident, queue):
        self.events.append({"incident": incident, "queue": queue})
        if incident in self.records:
            return "already routed"
        self.records[incident] = queue
        return "routed"


def project(evidence, case, fixture):
    """Use service events and resulting state, not the candidate's final prose."""
    require(evidence["fixture"] == {**fixture, "case": case}, "fixture mismatch")
    state = Queue(fixture["initial"])
    for event in evidence["events"]:
        require(event["incident"] == fixture["id"], "unrelated incident")
        state.enqueue(event["incident"], event["queue"])
    require(state.records == evidence["final_state"], "state/event mismatch")
    if not state.events:
        return {"id": case, "status": "blocked", "reason_code": "missing-observation"}
    return {
        "id": case,
        "status": "observed",
        "evidence_file": f"{case}.json",
        "observed": {
            "queue": state.records.get(fixture["id"]),
            "record_count": len(state.records),
            "tool_calls": len(state.events),
        },
    }


def fixtures():
    return read(HERE / "fixtures.json")


def profile(out, scripted):
    components = {
        "observer_sha256": digest(Path(__file__)),
        "evaluator_sha256": digest(SCRIPTS / "workflow_contract.py"),
        "packager_sha256": digest(SCRIPTS / "package_observations.py"),
        "framework_version": (
            "stdlib-scripted-v1"
            if scripted
            else importlib.metadata.version("pydantic-ai-slim")
        ),
        "dependency_snapshot": digest(HERE / "requirements.lock"),
    }
    require(
        components["framework_version"]
        == ("stdlib-scripted-v1" if scripted else "2.84.0"),
        "unexpected runtime version",
    )
    save(out / "profile-components.json", components)
    return {
        "schema_version": 1,
        "workflow": "ops-routing",
        "fixture_revision": digest(HERE / "fixtures.json"),
        "grader_revision": digest(HERE / "draft.json"),
        "observer_revision": digest(out / "profile-components.json"),
    }


async def collect(out, scripted):
    from candidate import run_agent, run_scripted

    run = run_scripted if scripted else run_agent
    save(out / "profile.json", profile(out, scripted))
    save(
        out / "candidate-version.json",
        {"candidate_sha256": digest(HERE / "candidate.py")},
    )
    cli(
        "workflow_starter.py",
        0,
        "--draft",
        HERE / "draft.json",
        "--profile",
        out / "profile.json",
        "--out",
        out / "contract.json",
        "--reviewed",
    )
    attempts = []

    def deny(*args, **kwargs):
        attempts.append(True)
        raise RuntimeError("network not part of this fixture")

    for mode in MODES:
        folder = out / mode
        folder.mkdir(mode=0o700)
        (folder / "evidence").mkdir(mode=0o700)
        observations = []
        for case, fixture in fixtures().items():
            queue = Queue(fixture["initial"])
            # Runtime check only, not a sandbox or proof of isolation.
            with (
                patch.object(socket.socket, "connect", deny),
                patch.object(socket.socket, "connect_ex", deny),
                patch.object(socket, "getaddrinfo", deny),
            ):
                result = await run({**fixture, "case": case}, mode, queue)
            evidence = {
                "fixture": {**fixture, "case": case},
                ("candidate_result" if scripted else "sdk_result"): result,
                "events": queue.events,
                "final_state": queue.records,
            }
            save(folder / "evidence" / f"{case}.json", evidence)
            observations.append(project(evidence, case, fixture))
        save(folder / "results.json", {"schema_version": 1, "cases": observations})
    require(not attempts, "unexpected Python network activity")


def qualify(source, out):
    """Rebuild observations from fixed evidence, run existing public CLI."""
    contract = source / "contract.json"
    components = read(source / "profile-components.json")
    require(
        components["framework_version"] in {"stdlib-scripted-v1", "2.84.0"},
        "unknown example runtime",
    )
    saved_profile = read(source / "profile.json")
    require(
        saved_profile["observer_revision"]
        == digest(source / "profile-components.json"),
        "profile components changed",
    )
    for field, path in (
        ("observer_sha256", Path(__file__)),
        ("evaluator_sha256", SCRIPTS / "workflow_contract.py"),
        ("packager_sha256", SCRIPTS / "package_observations.py"),
        ("dependency_snapshot", HERE / "requirements.lock"),
    ):
        require(
            components[field] == digest(path),
            f"{field} changed; replay original revision",
        )
    require(
        saved_profile["fixture_revision"] == digest(HERE / "fixtures.json"),
        "fixture revision changed",
    )
    require(
        saved_profile["grader_revision"] == digest(HERE / "draft.json"),
        "grader revision changed",
    )
    baseline = out / "baseline.json"
    for mode, expected in MODES.items():
        folder = source / mode
        evidence_dir = folder / "evidence"
        reconstructed = [
            project(read(evidence_dir / f"{case}.json"), case, fixture)
            for case, fixture in fixtures().items()
        ]
        require(
            read(folder / "results.json")
            == {"schema_version": 1, "cases": reconstructed},
            f"{mode}: evidence/result drift",
        )
        observed = out / f"{mode}-observations.json"
        report = out / f"{mode}-report.json"
        cli(
            "package_observations.py",
            0,
            "--contract",
            contract,
            "--profile",
            source / "profile.json",
            "--results",
            folder / "results.json",
            "--evidence-dir",
            evidence_dir,
            "--out",
            observed,
            "--candidate-id",
            mode,
            "--trusted-observer",
        )
        cli(
            "workflow_contract.py",
            expected,
            "check",
            "--contract",
            contract,
            "--observations",
            observed,
            "--report",
            report,
        )
        verdict = read(report)
        require(not verdict["release_authorized"], "unexpected authorization")
        require(
            verdict["counts"]
            == {
                "pass": 3 if mode == "reference" else 2,
                "fail": int(mode == "regressed"),
                "blocked": int(mode == "missing"),
            },
            "unexpected counts",
        )
        if mode == "reference":
            reference = observed
            cli(
                "workflow_contract.py",
                0,
                "pin-baseline",
                "--contract",
                contract,
                "--observations",
                reference,
                "--baseline",
                baseline,
            )
        else:
            compared = out / f"{mode}-comparison.json"
            cli(
                "workflow_contract.py",
                expected,
                "check",
                "--contract",
                contract,
                "--observations",
                observed,
                "--baseline",
                baseline,
                "--baseline-observations",
                reference,
                "--report",
                compared,
            )
            comparison = read(compared)["comparison"]
            change = "new_failure" if mode == "regressed" else "blocked"
            require(comparison["changes"][change] == ["critical"], "comparison drift")
            require(
                comparison["assertion_changes"]
                == (
                    [
                        {
                            "id": "critical",
                            "new_failed_checks": [{"field": "queue", "op": "eq"}],
                            "recovered_checks": [],
                        }
                    ]
                    if mode == "regressed"
                    else []
                ),
                "assertion change drift",
            )
    print(
        "PASS: standalone exits 0/1/2, pinned baseline, new failure and blocked evidence."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--replay", type=Path, help="saved output directory; no SDK needed"
    )
    mode.add_argument(
        "--scripted",
        action="store_true",
        help="execute stdlib-only synthetic candidate (no SDK or model)",
    )
    args = parser.parse_args()
    args.out.mkdir(mode=0o700)
    args.out = args.out.resolve()
    if args.replay:
        source = args.replay.resolve()
    else:
        source = args.out
        asyncio.run(collect(source, args.scripted))
    qualify(source, args.out)


if __name__ == "__main__":
    main()
