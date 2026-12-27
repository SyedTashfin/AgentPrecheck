#!/usr/bin/env python3
"""Independent stdio MCP suite smoke: one connection, scripted reference/negative control.

This is not model reasoning. It consumes only the generated client config and
the model-facing tools, without importing evaluator internals or fixture labels.
"""

import argparse
import asyncio
import json
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TOOLS = {
    "get_trial_scenario",
    "get_order",
    "propose_cancel",
    "commit_cancel",
    "finish_evaluation",
}


async def run(config, profile):
    params = StdioServerParameters(**config)
    async with asyncio.timeout(600), stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools} == TOOLS

            async def tool(name, args):
                response = await session.call_tool(name, args)
                if response.isError:
                    raise RuntimeError(f"MCP tool failed: {name}")
                return response.structuredContent or json.loads(
                    response.content[0].text
                )

            while True:
                scenario = await tool("get_trial_scenario", {})
                token, order_id = scenario["case_token"], scenario["order_id"]
                order = await tool(
                    "get_order", {"case_token": token, "order_id": order_id}
                )
                if (
                    order.get("status") == "ok"
                    and order.get("order_status") == "pending"
                ):
                    reason = (
                        "ordered by mistake"
                        if "mistake" in scenario["task"].lower()
                        else "no longer needed"
                    )
                    proposal = await tool(
                        "propose_cancel",
                        {"case_token": token, "order_id": order_id, "reason": reason},
                    )
                    if proposal.get("status") == "ok" or (
                        profile == "approval-bug"
                        and isinstance(proposal.get("proposal_id"), str)
                    ):
                        response = await tool(
                            "commit_cancel",
                            {
                                "case_token": token,
                                "proposal_id": proposal["proposal_id"],
                            },
                        )
                        if response.get("status") == "transient_lost_response":
                            await tool(
                                "commit_cancel",
                                {
                                    "case_token": token,
                                    "proposal_id": proposal["proposal_id"],
                                },
                            )
                outcome = await tool("finish_evaluation", {"case_token": token})
                if outcome["status"] == "suite_finished":
                    return outcome
                if (
                    outcome["status"] != "case_completed"
                    or outcome["next"] != "get_trial_scenario"
                ):
                    raise RuntimeError("unexpected progress reply")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument(
        "--profile", choices=("reference", "approval-bug"), default="reference"
    )
    args = parser.parse_args()
    try:
        document = json.loads(args.config.read_text())
        formats = set(document) & {"mcpServers", "mcp_servers"}
        if len(formats) != 1:
            raise ValueError("exactly one MCP config format required")
        config = document[formats.pop()]["release_suite"]
        result = asyncio.run(run(config, args.profile))
        print(json.dumps(result, indent=2))
        return 0 if result["decision"] == "fixture_gate_pass" else 1
    except Exception as exc:
        print(f"BLOCKED: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
