"""Contract checks for the experimental Claude Code adapter, no model keys."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from agent_release_gate.agent_clients import CLAUDE_TOOLS, claude_command, main

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "integrations/deepagents/captures/scoped/reference.json"


def test_exact_cli_surface():
    command = claude_command("/test/claude")
    assert command[0] == "/test/claude"
    assert command[-1] == "{prompt}"
    for flag in (
        "--strict-mcp-config",
        "--no-session-persistence",
        "--disable-slash-commands",
        "--no-chrome",
    ):
        assert flag in command
    assert command[command.index("--mcp-config") + 1] == "{mcp_config}"
    assert command[command.index("--tools") + 1] == ""
    assert command[command.index("--setting-sources") + 1] == ""
    assert command[command.index("--permission-mode") + 1] == "dontAsk"
    assert command[command.index("--max-budget-usd") + 1] == "0.10"
    assert set(command[command.index("--allowed-tools") + 1].split(",")) == {
        "mcp__release_suite__" + name for name in CLAUDE_TOOLS
    }


def test_adapter_fails_closed_without_key(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda _: "/no-call")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    report = tmp_path / "report.json"
    assert main(["--baseline", str(BASELINE), "--report", str(report)]) == 2
    assert not report.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize(
    "profile,exit_code,passed", [("reference", 0, 6), ("approval-bug", 1, 5)]
)
def test_cli_adapter_scripted_mcp_transport(tmp_path, profile, exit_code, passed):
    """The CLI executable is a fixture; actual MCP tools and replay are real."""
    fake_cli = tmp_path / "claude"
    fake_cli.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "assert args[args.index('--tools') + 1] == ''\n"
        "assert args[args.index('--permission-mode') + 1] == 'dontAsk'\n"
        "assert '--strict-mcp-config' in args\n"
        "assert '--no-session-persistence' in args\n"
        "assert os.environ['ANTHROPIC_API_KEY'] == 'synthetic-only'\n"
        "assert 'UNRELATED_TEST_SECRET' not in os.environ\n"
        "assert not list(Path(os.environ['HOME']).iterdir())\n"
        "config = args[args.index('--mcp-config') + 1]\n"
        "assert set(json.loads(Path(config).read_text())['mcpServers']) == {'release_suite'}\n"
        "assert 'finish_evaluation' in args[-1]\n"
        f"os.execv(sys.executable, [sys.executable, {str(ROOT / 'integrations/python/suite_client.py')!r}, "
        f"'--config', config, '--profile', {profile!r}])\n"
    )
    fake_cli.chmod(0o700)
    report = tmp_path / "report.json"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "ANTHROPIC_API_KEY": "synthetic-only",
        "UNRELATED_TEST_SECRET": "not-forwarded",
    }
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_release_gate.agent_clients",
            "--baseline",
            str(BASELINE),
            "--report",
            str(report),
        ],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == exit_code, proc.stderr
    evidence = json.loads(report.read_text())
    assert evidence["gate"]["passes"] == {"baseline": 6, "candidate": passed}
    assert evidence["release_authorized"] is False
