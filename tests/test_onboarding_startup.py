"""Cold startup remains bounded; no model catalog fetch is needed by fixtures."""

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agent_release_gate import external_adapter, trial_mcp

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.asyncio
async def test_trial_startup_and_action_use_distinct_deadlines(monkeypatch):
    first = {
        "type": "start",
        "case_id": "approved-card",
        "tools": [{"name": tool} for tool in trial_mcp.TOOLS],
    }
    second = {"type": "result"}
    process = SimpleNamespace(
        stdout=SimpleNamespace(
            readline=AsyncMock(
                side_effect=[json.dumps(frame).encode() for frame in (first, second)]
            )
        )
    )
    launch = AsyncMock(return_value=process)
    timeouts = []

    async def record_wait(awaitable, timeout):
        timeouts.append(timeout)
        return await awaitable

    monkeypatch.setattr(trial_mcp.asyncio, "create_subprocess_exec", launch)
    monkeypatch.setattr(trial_mcp.asyncio, "wait_for", record_wait)
    trial = trial_mcp.Trial("approved-card", "startup-timeout-canary", None)
    assert await trial.begin() == first
    assert await trial.read() == second
    assert timeouts == [45, 15]
    assert external_adapter.STARTUP_TIMEOUT == 30
    assert external_adapter.TURN_TIMEOUT == 10
    assert external_adapter.TOTAL_TIMEOUT == 60


def test_native_fixture_import_never_fetches_remote_model_metadata():
    # A fresh Python child is necessary: imported modules would hide an eager
    # network fetch. Deny/record any DNS or socket connection, even if a library
    # silently catches the connection exception. No private data is involved.
    program = """
import os, socket
attempts = []
def reject(*args, **kwargs):
    attempts.append("network")
    raise OSError("offline fixture probe")
socket.socket.connect = reject
socket.socket.connect_ex = reject
socket.getaddrinfo = reject
from agent_release_gate.retail import CASE_BY_ID, fixture
fixture(CASE_BY_ID["approved-card"])
assert not attempts, attempts
assert os.environ["LITELLM_OFFLINE_MODE"] == "false"
"""
    env = {
        key: value
        for key, value in os.environ.items()
        if key.lower() not in {"http_proxy", "https_proxy", "all_proxy"}
    }
    env.update(LITELLM_OFFLINE_MODE="false", LITELLM_LOCAL_MODEL_COST_MAP="")
    proc = subprocess.run(
        [sys.executable, "-c", program],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
