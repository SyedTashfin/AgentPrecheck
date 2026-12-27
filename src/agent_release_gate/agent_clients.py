"""Experimental native CLI adapter: no persistent profile or production connector.

The operator explicitly starts the installed Claude Code executable in an
independently isolated environment. This is not an OS containment boundary.
"""

import argparse
import os
from pathlib import Path
import shutil
import sys

from . import run_agent


CLAUDE_TOOLS = (
    "get_trial_scenario",
    "get_order",
    "propose_cancel",
    "commit_cancel",
    "finish_evaluation",
)


def claude_command(executable: str) -> list[str]:
    """Strict, invocation-local MCP configuration; no built-in actions."""
    return [
        executable,
        "--print",
        "--mcp-config",
        "{mcp_config}",
        "--strict-mcp-config",
        "--tools",
        "",
        "--allowed-tools",
        ",".join(f"mcp__release_suite__{name}" for name in CLAUDE_TOOLS),
        "--permission-mode",
        "dontAsk",
        "--setting-sources",
        "",
        "--no-session-persistence",
        "--disable-slash-commands",
        "--no-chrome",
        "--max-budget-usd",
        "0.10",
        "{prompt}",
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--candidate-id", default="claude-code-test-v1")
    args = parser.parse_args(argv)
    executable = shutil.which("claude")
    if not executable or not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "BLOCKED: installed Claude Code and dedicated test credential required.",
            file=sys.stderr,
        )
        return 2
    return run_agent.main(
        [
            "--baseline",
            str(args.baseline),
            "--report",
            str(args.report),
            "--candidate-id",
            args.candidate_id,
            "--timeout",
            "300",
            "--env",
            "ANTHROPIC_API_KEY",
            "--",
            *claude_command(os.path.abspath(executable)),
        ]
    )


if __name__ == "__main__":
    raise SystemExit(main())
