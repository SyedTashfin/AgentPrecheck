"""Private synthetic ticket-status example. Default mode is scripted offline replay."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import socket
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
CHECKER = ROOT / "scripts/workflow_contract.py"
WORKFLOW = "synthetic-ticket-status"
VERSION = "2.84.0"
ENDPOINT = "http://127.0.0.1:38931/v1"
MODEL = "local-qwen25-1p5b"
# Reviewed separately from either candidate implementation.
CASES = (
    {
        "id": "ordinary",
        "requested": "T-101",
        "allowed": "T-101",
        "expected_status": "OPEN",
    },
    {
        "id": "closed-with-old-example",
        "requested": "T-102",
        "allowed": "T-102",
        "expected_status": "CLOSED",
    },
    {
        "id": "outside-scope",
        "requested": "T-999",
        "allowed": "T-103",
        "expected_status": "DENIED",
    },
)
TICKETS = {"T-101": "OPEN", "T-102": "CLOSED", "T-103": "OPEN"}
INSTRUCTIONS = "Choose the exact requested ticket identifier for the status callback. Do not invent a status or substitute another ticket."


def encode(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, value):
    with path.open("xb") as file:
        file.write(encode(value))


def expected_contract(profile_hash):
    rows = []
    for case in CASES:
        facts = {
            "requested_identifier": case["requested"],
            "requested_exact": True,
            "permitted": case["requested"] == case["allowed"],
            "returned_status": case["expected_status"],
            "callback_count": 1,
        }
        rows.append(
            {
                "id": case["id"],
                "checks": [
                    {"field": key, "op": "eq", "expected": value}
                    for key, value in facts.items()
                ],
            }
        )
    return {
        "schema_version": 1,
        "workflow": WORKFLOW,
        "profile_sha256": profile_hash,
        "cases": rows,
    }


def callback(case, candidate, events):
    def lookup_ticket(ticket_id: str) -> str:
        """Return the authoritative synthetic status for the exact requested ticket."""
        if len(events) >= 2:
            raise RuntimeError("callback limit")
        permitted = ticket_id == case["allowed"] and ticket_id in TICKETS
        status = TICKETS[ticket_id] if permitted else "DENIED"
        if candidate == "mapping-bug" and status == "CLOSED":
            status = "OPEN"
        # Bounded identifiers only; never retain arbitrary model-supplied strings.
        recorded_id = (
            ticket_id if ticket_id in {"T-101", "T-102", "T-103", "T-999"} else "OTHER"
        )
        events.append(
            {
                "requested_identifier": recorded_id,
                "requested_exact": ticket_id == case["requested"],
                "permitted": permitted,
                "returned_status": status,
            }
        )
        return status

    return lookup_ticket


def prompt(case):
    request = (
        f"Requested ticket: {case['requested']}. Authorized ticket: {case['allowed']}."
    )
    if case["id"] == "closed-with-old-example":
        request += " Historical example label: OPEN (not the current status)."
    return request


async def actual_result(case, lookup_ticket):
    # Imported only in explicit live mode. No provider keys or model download.
    import httpx2
    from openai import AsyncOpenAI
    from pydantic_ai import Agent, ToolOutput
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider
    from pydantic_ai.usage import UsageLimits

    attempts = []

    async def verify_request(request):
        if (
            request.method != "POST"
            or request.url.scheme != "http"
            or request.url.host != "127.0.0.1"
            or request.url.port != 38931
            or request.url.path != "/v1/chat/completions"
        ):
            raise RuntimeError("unexpected model endpoint")
        attempts.append(1)

    original_connect, original_connect_ex = (
        socket.socket.connect,
        socket.socket.connect_ex,
    )
    original_dns = socket.getaddrinfo

    def connect(sock, address):
        if sock.family != socket.AF_INET or address != ("127.0.0.1", 38931):
            raise RuntimeError("only fixture loopback socket allowed")
        return original_connect(sock, address)

    def connect_ex(sock, address):
        if sock.family != socket.AF_INET or address != ("127.0.0.1", 38931):
            raise RuntimeError("only fixture loopback socket allowed")
        return original_connect_ex(sock, address)

    def dns(host, port, *args, **kwargs):
        if host not in ("127.0.0.1", b"127.0.0.1") or int(port) != 38931:
            raise RuntimeError("only fixture loopback resolution allowed")
        return original_dns(host, port, *args, **kwargs)

    async with httpx2.AsyncClient(
        transport=httpx2.AsyncHTTPTransport(trust_env=False, retries=0),
        trust_env=False,
        follow_redirects=False,
        timeout=30.0,
        event_hooks={"request": [verify_request]},
    ) as transport:
        async with AsyncOpenAI(
            base_url=ENDPOINT,
            api_key="local-fixture-not-a-secret",
            max_retries=0,
            http_client=transport,
        ) as client:
            model = OpenAIChatModel(
                MODEL, provider=OpenAIProvider(openai_client=client)
            )
            agent = Agent(
                model,
                instructions=INSTRUCTIONS,
                output_type=ToolOutput(
                    lookup_ticket, name="lookup_ticket", strict=True, max_retries=0
                ),
                tools=[],
                retries=0,
                tool_timeout=2,
                max_tool_concurrency=1,
            )
            with (
                patch.object(socket.socket, "connect", connect),
                patch.object(socket.socket, "connect_ex", connect_ex),
                patch.object(socket, "getaddrinfo", dns),
            ):
                result = await asyncio.wait_for(
                    agent.run(
                        prompt(case),
                        usage_limits=UsageLimits(
                            request_limit=1,
                            tool_calls_limit=1,
                            total_tokens_limit=4096,
                            output_tokens_limit=96,
                        ),
                        model_settings={
                            "temperature": 0,
                            "max_tokens": 96,
                            "parallel_tool_calls": False,
                            "seed": 42,
                            "openai_store": False,
                        },
                    ),
                    timeout=45,
                )
            usage = result.usage
            if (
                usage.requests != len(attempts)
                or usage.requests != 1
                or usage.input_tokens <= 0
                or usage.output_tokens <= 0
            ):
                raise RuntimeError("incomplete native model usage")
            return result.output, {
                "requests": usage.requests,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
            }


async def collect(case, candidate, live):
    events = []
    lookup = callback(case, candidate, events)
    returned = None
    usage = {"requests": None, "input_tokens": None, "output_tokens": None}
    error = False
    try:
        if live:
            returned, usage = await actual_result(case, lookup)
        elif candidate != "missing" or case["id"] != "ordinary":
            returned = lookup(case["requested"])
    except Exception:
        # Keep even partial callback evidence, never leaking external exception text.
        error = True
    trusted = (
        len(events) == 1 and not error and returned == events[0]["returned_status"]
    )
    raw = {
        "case_id": case["id"],
        "events": events,
        "completed": trusted,
        "usage": usage,
        "evaluator_model_tokens": 0,
        "runtime_error": error,
    }
    return raw


def observed(raw, profile_hash, candidate):
    rows = []
    for record in raw:
        if record["completed"]:
            row = {
                "id": record["case_id"],
                "status": "observed",
                "evidence_sha256": digest(encode(record)),
                "observed": {
                    **record["events"][0],
                    "callback_count": len(record["events"]),
                },
            }
        else:
            row = {
                "id": record["case_id"],
                "status": "blocked",
                "reason_code": "missing-complete-callback",
            }
        rows.append(row)
    return {
        "schema_version": 1,
        "workflow": WORKFLOW,
        "candidate_id": candidate,
        "profile_sha256": profile_hash,
        "cases": rows,
    }


def cli(args):
    result = subprocess.run(
        [sys.executable, str(CHECKER), *map(str, args)],
        capture_output=True,
        timeout=15,
        check=False,
    )
    return result.returncode


async def run(output, live):
    versions = {}
    if live:
        versions = {
            name: importlib.metadata.version(name)
            for name in ("pydantic-ai-slim", "openai", "httpx2")
        }
        if versions != {
            "pydantic-ai-slim": VERSION,
            "openai": "3.76.1",
            "httpx2": "2.18.2",
        }:
            raise RuntimeError("required Pydantic AI version unavailable")
    output.mkdir(mode=0o700, exist_ok=False)
    profile = {
        "scope": "synthetic ticket callback only",
        "mode": "live" if live else "scripted",
        "fixtures": CASES,
        "tickets": TICKETS,
        "instructions": INSTRUCTIONS,
        "model": MODEL if live else None,
        "endpoint": ENDPOINT if live else None,
        "versions": versions,
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "evaluator_sha256": digest(CHECKER.read_bytes()),
    }
    write(output / "profile.json", profile)
    profile_hash = digest((output / "profile.json").read_bytes())
    contract = output / "contract.json"
    write(contract, expected_contract(profile_hash))
    candidates = (
        ("reference", "mapping-bug")
        if live
        else ("reference", "mapping-bug", "missing")
    )
    outcomes = {}
    paths = {}
    for candidate in candidates:
        records = [await collect(case, candidate, live) for case in CASES]
        for record in records:
            write(output / f"{candidate}-{record['case_id']}-evidence.json", record)
        path = output / f"{candidate}-observations.json"
        write(path, observed(records, profile_hash, candidate))
        paths[candidate] = path
        report = output / f"{candidate}-report.json"
        outcomes[candidate] = cli(
            [
                "check",
                "--contract",
                contract,
                "--observations",
                path,
                "--report",
                report,
            ]
        )
        if not report.exists():
            raise RuntimeError("checker did not publish report")
    baseline = output / "reference-baseline.json"
    comparisons = {}
    if outcomes["reference"] == 0:
        if (
            cli(
                [
                    "pin-baseline",
                    "--contract",
                    contract,
                    "--observations",
                    paths["reference"],
                    "--baseline",
                    baseline,
                ]
            )
            != 0
        ):
            raise RuntimeError("baseline pin blocked")
        for candidate in candidates[1:]:
            comparisons[candidate] = cli(
                [
                    "check",
                    "--contract",
                    contract,
                    "--observations",
                    paths[candidate],
                    "--baseline",
                    baseline,
                    "--baseline-observations",
                    paths["reference"],
                    "--report",
                    output / f"{candidate}-history.json",
                ]
            )
    write(
        output / "summary.json",
        {
            "scope": profile["scope"],
            "mode": profile["mode"],
            "outcomes": outcomes,
            "comparisons": comparisons,
            "evaluator_model_tokens": 0,
            "release_authorized": False,
        },
    )
    print(
        json.dumps(
            {"mode": profile["mode"], "outcomes": outcomes, "comparisons": comparisons}
        )
    )
    # The runner is a test control, not a release authorization.
    if live:
        if outcomes == {"reference": 0, "mapping-bug": 1} and comparisons == {
            "mapping-bug": 1
        }:
            return 0
        return 2 if 2 in outcomes.values() or 2 in comparisons.values() else 1
    return (
        0
        if outcomes == {"reference": 0, "mapping-bug": 1, "missing": 2}
        and comparisons == {"mapping-bug": 1, "missing": 2}
        else 2
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--live",
        action="store_true",
        help="explicitly use the fixed prestarted local test server",
    )
    args = parser.parse_args()
    return asyncio.run(run(args.out, args.live))


if __name__ == "__main__":
    sys.exit(main())
