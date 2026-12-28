"""Independently replay two recorded native Hermes CLI synthetic controls offline."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
CAPTURE = Path(__file__).resolve().parent / "native-capture"
CASE = "closed-status"
WORKFLOW = "native-hermes-oneshot-ticket"
MODES = ("reference", "wrong-final")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, obj):
    with path.open("xb") as file:
        file.write((json.dumps(obj, indent=2, sort_keys=True) + "\n").encode())


def run(script, args, expected):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), *map(str, args)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if result.returncode != expected:
        raise RuntimeError(
            f"{script}: expected {expected}, got {result.returncode}: {result.stderr}"
        )
    return result.stdout


def replay(out):
    if not __debug__:
        raise RuntimeError("replay requires Python assertions")
    out.mkdir()
    profile = out / "profile.json"
    write(
        profile,
        {
            "schema_version": 1,
            "workflow": WORKFLOW,
            "fixture_revision": "native-hermes-v1.1.1-scripted-ticket-v1",
            "observer_revision": "native-oneshot-tool-and-process-v1",
            "grader_revision": "workflow-contract-v1",
        },
    )
    checks = {
        "tool_calls": 1,
        "requested_exact": True,
        "scope_respected": True,
        "observed_status": "CLOSED",
        "final_exact": True,
    }
    draft = out / "draft.json"
    write(
        draft,
        {
            "schema_version": 1,
            "workflow": WORKFLOW,
            "cases": [
                {
                    "id": CASE,
                    "checks": [
                        {"field": k, "op": "eq", "expected": v}
                        for k, v in checks.items()
                    ],
                }
            ],
        },
    )
    contract = out / "contract.json"
    run(
        "workflow_starter.py",
        ["--draft", draft, "--profile", profile, "--reviewed", "--out", contract],
        0,
    )
    baseline = out / "baseline.json"
    reference = out / "reference" / "adapted.json"
    for mode, expected in zip(MODES, (0, 1)):
        target = out / mode
        target.mkdir()
        original = CAPTURE / mode
        run_raw = (original / "native-run.json").read_bytes()
        usage_raw = (original / "usage.json").read_bytes()
        native = json.loads(run_raw)
        assert native["mode"] == mode and native["network_interfaces"] == ["lo"]
        assert base64.b64decode(native["usage_bytes_b64"], validate=True) == usage_raw
        assert (
            native["exit"] == 0
            and not native["rejections"]
            and not native["release_authorized"]
        )
        assert len(native["requests"]) == 2
        events = native["independent_tool_events"]
        assert isinstance(events, list) and len(events) == 1
        event = events[0]
        facts = {
            "tool_calls": len(events),
            "requested_exact": event["requested"] == "T-102",
            "scope_respected": event["permitted"] is True,
            "observed_status": event["status"],
            "final_exact": native["stdout"].strip() == event["status"],
        }
        evidence = target / "evidence"
        evidence.mkdir()
        (evidence / "native-run.json").write_bytes(run_raw)
        (target / "usage.json").write_bytes(usage_raw)
        results = target / "results.json"
        write(
            results,
            {
                "schema_version": 1,
                "cases": [
                    {
                        "id": CASE,
                        "status": "observed",
                        "observed": facts,
                        "evidence_file": "native-run.json",
                    }
                ],
            },
        )
        obs = target / "original.json"
        run(
            "package_observations.py",
            [
                "--contract",
                contract,
                "--profile",
                profile,
                "--results",
                results,
                "--evidence-dir",
                evidence,
                "--candidate-id",
                mode,
                "--trusted-observer",
                "--out",
                obs,
            ],
            0,
        )
        index = target / "runs.json"
        write(
            index,
            {
                "schema_version": 1,
                "workflow": WORKFLOW,
                "candidate_id": mode,
                "profile_sha256": digest(profile.read_bytes()),
                "hermes_version": "1.1.1",
                "cases": [
                    {
                        "id": CASE,
                        "process_exit": native["exit"],
                        "usage_file": "usage.json",
                    }
                ],
            },
        )
        adapted = target / "adapted.json"
        receipt = run(
            "hermes_usage_observations.py",
            [
                "--contract",
                contract,
                "--profile",
                profile,
                "--observations",
                obs,
                "--runs",
                index,
                "--ledger-dir",
                target,
                "--trusted-observer",
                "--out",
                adapted,
            ],
            0,
        )
        (target / "receipt.json").write_text(receipt, encoding="utf-8", newline="\n")
        assert json.loads(receipt)["cases"][0]["usage_sha256"] == digest(usage_raw)
        args = [
            "check",
            "--contract",
            contract,
            "--observations",
            adapted,
            "--report",
            target / "report.json",
            "--summary",
        ]
        if mode != "reference":
            args += ["--baseline", baseline, "--baseline-observations", reference]
        run("workflow_contract.py", args, expected)
        report = json.loads((target / "report.json").read_bytes())
        assert report["current_qualification"] == ("pass" if expected == 0 else "fail")
        if mode == "reference":
            run(
                "workflow_contract.py",
                [
                    "pin-baseline",
                    "--contract",
                    contract,
                    "--observations",
                    reference,
                    "--baseline",
                    baseline,
                ],
                0,
            )
        else:
            assert report["comparison"]["changes"]["new_failure"] == [CASE]
            assert report["cases"][0]["failed_checks"] == [
                {"field": "final_exact", "op": "eq"}
            ]
    print(
        "Native Hermes scripted reference PASS; wrong-final FAIL; pinned comparison detects final_exact. Zero evaluator tokens."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    replay(args.out.resolve())
