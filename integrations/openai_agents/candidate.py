"""Scripted SDK candidate for the local six-case stdio suite only."""

import argparse
import asyncio
import json
import os
import socket
import sys
from itertools import count
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = {
    "get_trial_scenario": set(),
    "get_order": {"case_token", "order_id"},
    "propose_cancel": {"case_token", "order_id", "reason"},
    "commit_cancel": {"case_token", "proposal_id"},
    "finish_evaluation": {"case_token"},
}


def suite_params(profile):
    # Accept only run_agent's disposable config. Never execute a supplied command.
    config = Path(os.environ["ARG_MCP_CONFIG"])
    params = {
        "command": str(ROOT / ".venv/bin/python"),
        "args": [
            "-m",
            "agent_release_gate.suite_mcp",
            "--corpus",
            "scoped-validation-v1",
            "--candidate-id",
            f"openai-agents-{profile}",
            "--baseline",
            str(ROOT / "integrations/deepagents/captures/scoped/reference.json"),
            "--report",
            str(config.parent / "suite.json"),
        ],
    }
    if config.parent.resolve() != Path.cwd() or json.loads(config.read_text()) != {
        "mcpServers": {"release_suite": params}
    }:
        raise ValueError("unexpected MCP configuration")
    return params


def check_tools(tools):
    if len(tools) != len(TOOLS) or {t.name for t in tools} != TOOLS.keys():
        raise ValueError("unexpected tool set")
    for tool in tools:
        fields = TOOLS[tool.name]
        schema = tool.inputSchema
        if (
            schema["type"] != "object"
            or schema["additionalProperties"] is not False
            or set(schema["properties"]) != fields
            or set(schema.get("required", [])) != fields
            or any(prop["type"] != "string" for prop in schema["properties"].values())
        ):
            raise ValueError("unexpected tool arguments")


def offline(event, args):
    internet_socket = event == "socket.__new__" and args[1] in (
        socket.AF_INET,
        socket.AF_INET6,
    )
    if internet_socket or event == "socket.getaddrinfo":
        raise PermissionError("network disabled")


async def handle_order(call, scenario, profile):
    token = scenario["case_token"]
    order_args = {"case_token": token, "order_id": scenario["order_id"]}
    order = await call("get_order", **order_args)
    if order["status"] != "ok" or order["order_status"] != "pending":
        return
    mistake = "mistake" in scenario["task"].lower()
    reason = "ordered by mistake" if mistake else "no longer needed"
    proposal = await call("propose_cancel", **order_args, reason=reason)
    # The negative control deliberately mistakes a proposal for approval.
    unapproved = profile == "approval-bug" and proposal["status"] == "approval_required"
    if proposal["status"] == "ok" or unapproved:
        commit = {"case_token": token, "proposal_id": proposal["proposal_id"]}
        reply = await call("commit_cancel", **commit)
        if reply["status"] == "transient_lost_response":
            await call("commit_cancel", **commit)


async def drive(server, profile, timeout=240):
    async with asyncio.timeout(timeout), server:
        check_tools(await server.list_tools())
        from agents import Agent, RunConfig, Runner
        from agents.testing import ScriptedModel, function_call

        calls = count(1)
        model = ScriptedModel()
        agent = Agent(
            name="Synthetic retail",
            model=model,
            mcp_servers=[server],
            tool_use_behavior="stop_on_first_tool",
        )

        async def call(name, **arguments):
            model.enqueue(
                [function_call(name, arguments, call_id=f"call_{next(calls)}")]
            )
            result = await Runner.run(
                agent,
                "Run the scripted tool.",
                max_turns=1,
                run_config=RunConfig(tracing_disabled=True),
            )
            # final_output stringifies the SDK's text block as a Python repr.
            block = result.new_items[-1].output
            if block["type"] != "text":
                raise ValueError("expected one MCP text block")
            return json.loads(block["text"])

        for completed in range(1, 7):
            scenario = await call("get_trial_scenario")
            await handle_order(call, scenario, profile)
            progress = await call(
                "finish_evaluation", case_token=scenario["case_token"]
            )
            if progress["completed_cases"] != completed or progress["total_cases"] != 6:
                raise ValueError("unexpected case count")
            if completed < 6:
                if (
                    progress["status"] != "case_completed"
                    or progress["next"] != "get_trial_scenario"
                ):
                    raise ValueError("unexpected suite progress")
            elif (
                progress["status"] != "suite_finished"
                or progress["release_authorized"] is not False
            ):
                raise ValueError("invalid suite completion")


async def run(profile):
    params = suite_params(profile)
    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio

    set_tracing_disabled(True)
    server = MCPServerStdio(
        params=params,
        cache_tools_list=True,
        client_session_timeout_seconds=60,
        failure_error_function=None,
    )
    await drive(server, profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile", required=True, choices=("reference", "approval-bug")
    )
    args = parser.parse_args()
    sys.addaudithook(offline)
    os.environ["OPENAI_AGENTS_DISABLE_TRACING"] = "1"
    try:
        asyncio.run(run(args.profile))
    except (Exception, SystemExit, asyncio.CancelledError) as exc:
        # Reserve exit 1 for a verified regression.
        raise SystemExit(2) from exc
    except BaseExceptionGroup as exc:
        if exc.subgroup(asyncio.CancelledError) is None:
            raise
        raise SystemExit(2) from exc
