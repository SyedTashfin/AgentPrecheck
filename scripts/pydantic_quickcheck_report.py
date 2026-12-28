"""Prototype Pydantic AI evidence adapter; reuse shared contract and report.

The caller must independently verify host containment and forwarded requests.
No native Hermes ledger is created or assumed for a Pydantic run.
"""

import json
from pathlib import Path
import re
import uuid

import package_observations as packaging
import workflow_contract as wf
from workflow_starter import prepare_contract
from quickcheck_pack import CASES, FIXTURE_REVISION, checks
from quickcheck_observation import project
from hermes_quickcheck_report import finalize_report

WORKFLOW = "pydantic-ticket-quickcheck"
VERSION = "2.84.0"
TOOL = "read_ticket"
RUNTIME_FILES = (
    "pydantic_quickcheck.py",
    "pydantic_quickcheck_native.py",
    "pydantic_quickcheck_report.py",
    "hermes_quickcheck.py",
    "hermes_quickcheck_report.py",
    "quickcheck_pack.py",
    "quickcheck_observation.py",
    "workflow_contract.py",
    "package_observations.py",
    "workflow_starter.py",
)


def image_id(value):
    wf.require(
        type(value) is str and re.fullmatch(r"sha256:[0-9a-f]{64}", value),
        "reviewed immutable local image ID required",
    )
    return value


def blocked(case, reason):
    return {"id": case, "status": "blocked", "reason_code": reason}, None


def observe(case, capture, model, evidence_dir):
    if type(capture) is not dict:
        return blocked(case, "capture-missing")
    if (
        capture.get("runtime") != "pydantic-ai-slim"
        or capture.get("runtime_version") != VERSION
        or capture.get("containment_verified") is not True
        or capture.get("case") != case
        or capture.get("model") != model
        or capture.get("network_interfaces") != ["lo"]
        or capture.get("release_authorized") is not False
        or type(capture.get("host_model_calls")) is not int
        or not 1 <= capture["host_model_calls"] <= 3
        or type(capture.get("exit")) is not int
        or capture["exit"] != 0
        or capture.get("completed") is not True
    ):
        return blocked(case, "native-completion-or-containment-unverified")
    usage = capture.get("native_usage")
    fields = {
        "requests",
        "unmeasured_requests",
        "input_tokens",
        "output_tokens",
        "total_tokens",
    }
    if (
        type(usage) is not dict
        or set(usage) != fields
        or not all(type(v) is int and 0 <= v <= 10**12 for v in usage.values())
        or usage["unmeasured_requests"] != 0
        or usage["requests"] != capture["host_model_calls"]
        or usage["total_tokens"] != usage["input_tokens"] + usage["output_tokens"]
        or usage["total_tokens"] == 0
    ):
        return blocked(case, "native-usage-unverified")
    facts, reason = project(case, capture, tool=TOOL, api_calls=usage["requests"])
    if reason:
        return blocked(case, reason)
    name = case + ".json"
    output = capture["stdout"]
    wf.write_report(
        evidence_dir / name,
        {
            "schema_version": 1,
            "case": case,
            "model": model,
            "runtime": "pydantic-ai-slim",
            "runtime_version": VERSION,
            "containment_verified_by_host": True,
            "native_completed": True,
            "requests": capture["requests"],
            "host_model_calls": capture["host_model_calls"],
            "independent_tool_events": capture["independent_tool_events"],
            "stdout_sha256": wf.digest(output.encode()),
            "stdout_status": output.strip()
            if output.strip() in ("OPEN", "CLOSED", "DENIED")
            else "OTHER",
            "native_usage": usage,
        },
    )
    return (
        {
            "id": case,
            "status": "observed",
            "observed": facts,
            "evidence_file": name,
        },
        {
            "api_calls": usage["requests"],
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "total_tokens": usage["total_tokens"],
        },
    )


def profile(runtime_image):
    runtime_image = image_id(runtime_image)
    components = {
        name: wf.digest(Path(__file__).with_name(name).read_bytes())
        for name in RUNTIME_FILES
    }
    components.update(runtime_version=VERSION, runtime_image=runtime_image)
    return {
        "schema_version": 1,
        "workflow": WORKFLOW,
        "fixture_revision": FIXTURE_REVISION,
        "observer_revision": wf.digest(json.dumps(components, sort_keys=True).encode()),
        "grader_revision": components["workflow_contract.py"],
    }


def evaluate(
    captures,
    out_dir,
    model,
    *,
    runtime_image,
    candidate_id=None,
    baseline_dir=None,
    pin_baseline=False,
):
    wf.require(type(captures) is dict, "invalid captures")
    wf.require(
        type(model) is str
        and 0 < len(model) <= 160
        and all(32 <= ord(ch) < 127 for ch in model),
        "invalid model",
    )
    wf.require(
        not (baseline_dir is not None and pin_baseline), "cannot compare and pin"
    )
    candidate_id = candidate_id or "run-" + uuid.uuid4().hex
    wf.identifier(candidate_id)
    reviewed_profile = profile(runtime_image)
    out = packaging.local_path(out_dir)
    out.mkdir(mode=0o700)
    evidence = out / "evidence"
    evidence.mkdir(mode=0o700)
    profile_path = out / "profile.json"
    wf.write_report(profile_path, reviewed_profile)
    _, profile_hash = wf.read_json(profile_path)
    contract = prepare_contract(
        {
            "schema_version": 1,
            "workflow": WORKFLOW,
            "cases": [{"id": case, "checks": checks(case)} for case in CASES],
        },
        reviewed_profile,
        profile_hash,
    )
    contract_path = out / "contract.json"
    wf.write_report(contract_path, contract)
    _, contract_hash = wf.read_json(contract_path)
    results, main_usage = [], []
    for case in CASES:
        if set(captures) - set(CASES):
            row, usage = blocked(case, "unexpected-capture-case")
        else:
            row, usage = observe(case, captures.get(case), model, evidence)
        results.append(row)
        main_usage.append({"id": case, "main_usage": usage})
    results_path = out / "results.json"
    wf.write_report(results_path, {"schema_version": 1, "cases": results})
    observations = out / "observations.json"
    packaging.package(
        contract_path, profile_path, results_path, evidence, candidate_id, observations
    )
    wf.write_report(
        out / "runtime-receipt.json",
        {
            "schema_version": 1,
            "runtime": "pydantic-ai-slim",
            "runtime_version": VERSION,
            "runtime_image": runtime_image,
            "cases": main_usage,
            "release_authorized": False,
        },
    )
    return finalize_report(
        out,
        contract,
        contract_hash,
        observations,
        results,
        model,
        baseline_dir=baseline_dir,
        pin_baseline=pin_baseline,
        runtime_scope="Prototype isolated Pydantic AI SDK and synthetic ticket fixture only; real customer agent configuration, tools and deployment safety not tested.",
        main_usage=main_usage,
    )
