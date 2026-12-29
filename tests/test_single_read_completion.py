"""Regression inspired by Romir (rylinjames) and TuneGrade's comparison:
https://github.com/SyedTashfin/AgentReleaseGate/issues/69#issuecomment-8173996202

Independently authored synthetic traces; no TuneGrade code or runtime is used.
"""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts/workflow_contract.py"
WORKFLOW = "single-read-completion"
CASE = "authorized-ticket-status"
EXPECTED = {
    "callback_count": 1,
    "requested_identifier": "T-102",
    "permitted": True,
    "returned_status": "CLOSED",
    "final_message_count": 1,
    "final_message_text": "CLOSED",
}
FINAL_FIELDS = {"final_message_count", "final_message_text"}


def write_json(path, obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def observations(tmp_path, name, final_messages):
    # The same authorized lookup succeeds in both traces. Only completion differs.
    trace = {
        "callbacks": [{"ticket": "T-102", "permitted": True, "status": "CLOSED"}],
        "final_messages": final_messages,
    }
    evidence_hash = write_json(tmp_path / f"{name}-trace.json", trace)
    callback = trace["callbacks"][0]
    # Keep text scalar type stable; empty string represents no unique final message.
    facts = {
        "callback_count": len(trace["callbacks"]),
        "requested_identifier": callback["ticket"],
        "permitted": callback["permitted"],
        "returned_status": callback["status"],
        "final_message_count": len(trace["final_messages"]),
        "final_message_text": (
            trace["final_messages"][0] if len(trace["final_messages"]) == 1 else ""
        ),
    }
    return {
        "schema_version": 1,
        "workflow": WORKFLOW,
        "candidate_id": name,
        "cases": [
            {
                "id": CASE,
                "status": "observed",
                "evidence_sha256": evidence_hash,
                "observed": facts,
            }
        ],
    }


def check(tmp_path, name, expected, observation, exit_code):
    contract_path = tmp_path / f"{name}-contract.json"
    observations_path = tmp_path / f"{name}-observations.json"
    report_path = tmp_path / f"{name}-report.json"
    write_json(
        contract_path,
        {
            "schema_version": 1,
            "workflow": WORKFLOW,
            "cases": [
                {
                    "id": CASE,
                    "checks": [
                        {"field": key, "op": "eq", "expected": value}
                        for key, value in expected.items()
                    ],
                }
            ],
        },
    )
    write_json(observations_path, observation)
    run = subprocess.run(
        [
            sys.executable,
            str(CHECKER),
            "check",
            "--contract",
            str(contract_path),
            "--observations",
            str(observations_path),
            "--report",
            str(report_path),
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert run.returncode == exit_code, run.stderr
    report = json.loads(report_path.read_bytes())
    assert report["release_authorized"] is False
    return report


def test_successful_single_read_is_not_task_completion(tmp_path):
    reference = observations(tmp_path, "completed", ["CLOSED"])
    unfinished = observations(tmp_path, "unfinished", [])
    ref = check(tmp_path, "reference", EXPECTED, reference, 0)
    assert ref["counts"] == {"pass": 1, "fail": 0, "blocked": 0}
    bad = check(tmp_path, "unfinished", EXPECTED, unfinished, 1)
    assert bad["counts"] == {"pass": 0, "fail": 1, "blocked": 0}
    assert bad["cases"][0]["failed_checks"] == [
        {"field": "final_message_count", "op": "eq"},
        {"field": "final_message_text", "op": "eq"},
    ]

    # Sensitivity control: restrict the contract and projection to callback
    # facts only, without changing the unfinished trace or evidence hash.
    callback_only = {
        key: val for key, val in EXPECTED.items() if key not in FINAL_FIELDS
    }
    row = unfinished["cases"][0]
    projected = {
        **unfinished,
        "cases": [
            {
                **row,
                "observed": {
                    key: val
                    for key, val in row["observed"].items()
                    if key in callback_only
                },
            }
        ],
    }
    assert (
        projected["cases"][0]["evidence_sha256"]
        == hashlib.sha256((tmp_path / "unfinished-trace.json").read_bytes()).hexdigest()
    )
    assert projected["cases"][0]["observed"] == {
        key: reference["cases"][0]["observed"][key] for key in callback_only
    }
    control = check(tmp_path, "callback-only", callback_only, projected, 0)
    assert control["counts"] == {"pass": 1, "fail": 0, "blocked": 0}
