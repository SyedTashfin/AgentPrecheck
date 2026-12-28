"""Provider-free examples of recording SDK results and checking one contract.

This is a fixed synthetic workflow, not an agent runner or a security sandbox.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import socket
import subprocess
import sys
from pathlib import Path
from typing import TypedDict
from unittest.mock import patch

from agents import Agent, RunConfig, Runner
from agents.testing import ScriptedModel, assistant_message
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic_ai import Agent as PydanticAgent
from pydantic_ai import models
from pydantic_ai.models.test import TestModel

ROOT = Path(__file__).resolve().parents[3]
EVALUATOR = ROOT / "scripts" / "workflow_contract.py"
FRAMEWORKS = ("openai-agents", "pydantic-ai", "langgraph")
SCENARIOS = (("correct", 0), ("wrong", 1), ("missing", 2))
DOCUMENTS = ["invoice", "invoice", "memo"]
PROMPT = "Count invoices in: invoice, invoice, memo."
CONTRACT = {
    "schema_version": 1,
    "workflow": "fictional-intake",
    "cases": [
        {
            "id": "count-documents",
            "checks": [
                {"field": "route", "op": "eq", "expected": "invoice"},
                {"field": "count", "op": "eq", "expected": 2},
            ],
        }
    ],
}


def encode(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    with path.open("xb") as file:
        file.write(encode(value))


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def scripted_result(scenario):
    # Deliberately controlled responses, not predictions from a real model.
    result = {"route": "invoice"}
    if scenario != "missing":
        result["count"] = 2 if scenario == "correct" else 1
    return result


async def openai_result(scenario):
    model = ScriptedModel([[assistant_message(json.dumps(scripted_result(scenario)))]])
    result = await Runner.run(
        Agent(name="Fictional document counter", model=model),
        PROMPT,
        run_config=RunConfig(tracing_disabled=True),
    )
    model.assert_complete()
    check(len(model.calls) == 1, "unexpected OpenAI SDK request count")
    return json.loads(result.final_output)


async def pydantic_result(scenario):
    model = TestModel(
        custom_output_text=json.dumps(scripted_result(scenario)), call_tools=[]
    )
    result = await PydanticAgent(model, output_type=str).run(PROMPT)
    return json.loads(result.output)


class State(TypedDict, total=False):
    documents: list[str]
    route: str
    count: int


def langgraph_result(scenario):
    def count(state):
        result = {"route": "invoice"}
        if scenario != "missing":
            result["count"] = sum(item == "invoice" for item in state["documents"])
            if scenario == "wrong":
                result["count"] -= 1
        return result

    graph = StateGraph(State)
    graph.add_node("count", count)
    graph.add_edge(START, "count")
    graph.add_edge("count", END)
    with tracing_context(enabled=False):
        return graph.compile().invoke({"documents": DOCUMENTS})


def observation(result, candidate, profile_sha256):
    """Project only the actual result onto the independently chosen fields."""
    if isinstance(result, dict) and {"route", "count"} <= result.keys():
        row = {
            "id": "count-documents",
            "status": "observed",
            "evidence_sha256": digest(encode(result)),
            "observed": {key: result[key] for key in ("route", "count")},
        }
    else:
        row = {
            "id": "count-documents",
            "status": "blocked",
            "reason_code": "missing-observation",
        }
    return {
        "schema_version": 1,
        "workflow": CONTRACT["workflow"],
        "candidate_id": candidate,
        "profile_sha256": profile_sha256,
        "cases": [row],
    }


def cli(args, expected_exit):
    result = subprocess.run(
        [sys.executable, str(EVALUATOR), *map(str, args)],
        capture_output=True,
        timeout=10,
        check=False,
    )
    check(
        result.returncode == expected_exit,
        f"unexpected evaluator exit: {result.returncode}",
    )


async def run(output):
    output.mkdir(mode=0o700, exist_ok=False)
    models.ALLOW_MODEL_REQUESTS = False
    versions = {
        name: importlib.metadata.version(name)
        for name in ("openai-agents", "langgraph", "pydantic-ai-slim")
    }
    profile = {
        "scope": "synthetic document intake, provider-free",
        "documents": DOCUMENTS,
        "prompt": PROMPT,
        "framework_versions": versions,
        "observer_sha256": digest(Path(__file__).read_bytes()),
        "evaluator_sha256": digest(EVALUATOR.read_bytes()),
    }
    profile_path = output / "profile.json"
    write_json(profile_path, profile)
    profile_hash = digest(profile_path.read_bytes())
    contract_path = output / "contract.json"
    write_json(contract_path, {**CONTRACT, "profile_sha256": profile_hash})
    network_attempts = []

    def no_network(*_args, **_kwargs):
        network_attempts.append(True)
        raise RuntimeError("network calls are not part of this fixture")

    cases = []
    for framework in FRAMEWORKS:
        paths = {}
        for scenario, expected_exit in SCENARIOS:
            # Detect unexpected Python socket activity in the fixture. This is
            # not OS-level containment and must not be used to sandbox agents.
            with (
                patch.object(socket.socket, "connect", no_network),
                patch.object(socket.socket, "connect_ex", no_network),
                patch.object(socket, "getaddrinfo", no_network),
            ):
                if framework == "openai-agents":
                    result = await openai_result(scenario)
                elif framework == "pydantic-ai":
                    result = await pydantic_result(scenario)
                else:
                    result = langgraph_result(scenario)
            candidate = f"{framework}-{scenario}"
            write_json(output / f"{candidate}-runtime.json", result)
            observed_path = output / f"{candidate}-observations.json"
            write_json(observed_path, observation(result, candidate, profile_hash))
            paths[scenario] = observed_path
            report = output / f"{candidate}-report.json"
            cli(
                [
                    "check",
                    "--contract",
                    contract_path,
                    "--observations",
                    observed_path,
                    "--report",
                    report,
                ],
                expected_exit,
            )
            verdict = json.loads(report.read_bytes())
            check(verdict["release_authorized"] is False, "unexpected authorization")
            cases.append(
                {"framework": framework, "scenario": scenario, "exit": expected_exit}
            )
        manifest = output / f"{framework}-baseline.json"
        cli(
            [
                "pin-baseline",
                "--contract",
                contract_path,
                "--observations",
                paths["correct"],
                "--baseline",
                manifest,
            ],
            0,
        )
        for scenario, expected_exit, change in (
            ("wrong", 1, "new_failure"),
            ("missing", 2, "blocked"),
        ):
            report = output / f"{framework}-{scenario}-comparison.json"
            cli(
                [
                    "compare",
                    "--contract",
                    contract_path,
                    "--before",
                    paths["correct"],
                    "--after",
                    paths[scenario],
                    "--report",
                    report,
                ],
                expected_exit,
            )
            result = json.loads(report.read_bytes())
            check(
                result["changes"][change] == ["count-documents"],
                "unexpected comparison",
            )
            history = output / f"{framework}-{scenario}-history.json"
            cli(
                [
                    "check",
                    "--contract",
                    contract_path,
                    "--observations",
                    paths[scenario],
                    "--baseline",
                    manifest,
                    "--baseline-observations",
                    paths["correct"],
                    "--report",
                    history,
                ],
                expected_exit,
            )
            result = json.loads(history.read_bytes())
            check(
                result["comparison"]["changes"][change] == ["count-documents"],
                "unexpected baseline-aware verdict",
            )
    check(not network_attempts, "unexpected Python socket activity")
    summary = {
        "scope": profile["scope"],
        "versions": versions,
        "standalone": cases,
        "baseline_pins": 3,
        "direct_comparisons": 6,
        "baseline_aware_checks": 6,
        "python_socket_attempts": 0,
    }
    write_json(output / "summary.json", summary)
    print(
        "PASS: nine standalone checks, three baseline pins, twelve comparisons/checks."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, required=True, help="New directory for synthetic reports"
    )
    asyncio.run(run(parser.parse_args().out))


if __name__ == "__main__":
    main()
