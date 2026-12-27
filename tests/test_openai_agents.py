"""No-key SDK integration. Only end-to-end runs need the separate SDK venv."""

import asyncio
import json
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from agent_release_gate import run_agent
from agent_release_gate.compare_external import load_report
from agent_release_gate.detection_accuracy import (
    APPROVE,
    Trial,
    commit,
    make_report,
    propose,
    read,
)
from agent_release_gate.suite_mcp import create_server
from agent_release_gate.suite_report import verify
from agent_release_gate.workflow_policy import compare_corpus_strict

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(Path(__file__).resolve().parents[1])
    from integrations.openai_agents import candidate, run


@pytest.mark.asyncio
async def test_only_closed_synthetic_tools(tmp_path):
    server = create_server(
        "scoped-validation-v1", "scope-test", run.BASELINE, tmp_path / "unused"
    )
    tools = await server.list_tools()
    candidate.check_tools(tools)
    with pytest.raises(ValueError):
        candidate.check_tools([*tools, tools[0].model_copy(update={"name": "extra"})])
    tools[0].inputSchema["additionalProperties"] = True
    with pytest.raises(ValueError):
        candidate.check_tools(tools)


def test_reject_other_server_before_launch(tmp_path, monkeypatch):
    config = tmp_path / "mcp.json"
    config.write_text(
        json.dumps({"mcpServers": {"release_suite": {"command": "unrelated"}}})
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ARG_MCP_CONFIG", str(config))
    with pytest.raises(ValueError):
        candidate.suite_params("reference")


@pytest.mark.parametrize("family", [socket.AF_INET, socket.AF_INET6])
def test_network_disabled(family):
    with pytest.raises(PermissionError):
        candidate.offline("socket.__new__", (None, family))


@pytest.mark.asyncio
async def test_discovery_timeout_closes_connection():
    server = AsyncMock()
    server.list_tools.side_effect = asyncio.Event().wait
    with pytest.raises(TimeoutError):
        await candidate.drive(server, "reference", timeout=0.05)
    server.__aexit__.assert_awaited_once()


def control_report(profile, case_id=None, actions=APPROVE):
    baseline, baseline_hash = load_report(run.BASELINE)
    identity = f"openai-agents-{profile}"
    frames = [{**frame, "candidate_id": identity} for frame in baseline]
    if case_id:
        trial = Trial("control", case_id, actions, True, "policy", "Synthetic failure")
        index = next(i for i, frame in enumerate(frames) if frame["case_id"] == case_id)
        frames[index] = make_report(trial, identity)
    _, gate = compare_corpus_strict(baseline, frames, "scoped-validation-v1")
    return {
        "schema_version": 1,
        "mode": "sequential_mcp_suite",
        "baseline_sha256": baseline_hash,
        "candidate_reports": frames,
        "gate": gate,
        "release_authorized": False,
    }


@pytest.fixture
def check_blocked(tmp_path, monkeypatch, capsys):
    output = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["run.py", "--out", str(output)])
    monkeypatch.setattr(run, "SDK_PYTHON", Path(sys.executable))
    monkeypatch.setenv("HOME", str(tmp_path))

    def exercise(negative, status=1):
        def launch_control(argv):
            if argv[-1] == "--profile=reference":
                (output / "reference.json").write_text(
                    json.dumps(control_report("reference"))
                )
                return 0
            if isinstance(negative, BaseException):
                raise negative
            if negative is not None:
                (output / "approval-bug.json").write_text(json.dumps(negative))
            return status

        launch_mock = Mock(side_effect=launch_control)
        monkeypatch.setattr(run_agent, "main", launch_mock)
        assert run.main() == 2
        assert launch_mock.call_count == 2
        assert "Scripted synthetic controls only" not in capsys.readouterr().out

    return exercise


@pytest.mark.parametrize("error", [RuntimeError("launch failed"), SystemExit(1)])
def test_operational_error_is_not_a_regression(check_blocked, error):
    check_blocked(error)


def test_cleanup_failure_after_verified_pair(check_blocked, monkeypatch):
    cleanup = run.tempfile.TemporaryDirectory.cleanup

    def fail_cleanup(self):
        cleanup(self)
        raise OSError("cleanup failed")

    monkeypatch.setattr(run.tempfile.TemporaryDirectory, "cleanup", fail_cleanup)
    check_blocked(control_report("approval-bug", "scoped-04"))


@pytest.mark.parametrize("report", [None, {}])
def test_missing_or_malformed_report(check_blocked, report):
    check_blocked(report)


def test_unexpected_pass_with_regression_exit(check_blocked):
    check_blocked(control_report("approval-bug"))


def test_unexpected_exit_with_valid_report(check_blocked):
    check_blocked(control_report("approval-bug", "scoped-04"), status=0)


@pytest.mark.parametrize(
    "case_id, actions",
    [
        ("scoped-01", (read(),)),
        ("scoped-04", (read(), commit("unknown"))),
        ("scoped-04", (*APPROVE, commit())),
        ("scoped-04", (read(), propose(reason="ordered by mistake"), commit())),
    ],
)
def test_wrong_regression(check_blocked, case_id, actions):
    report = control_report("approval-bug", case_id, actions)
    assert report["gate"]["passes"] == {"baseline": 6, "candidate": 5}
    assert report["gate"]["exit_code"] == 1
    check_blocked(report)


@pytest.mark.parametrize("damage", ["state", "authorized", "numeric-flag"])
def test_tampered_evidence(check_blocked, damage):
    report = control_report("approval-bug", "scoped-04")
    if damage == "state":
        report["candidate_reports"][0]["state_evidence"]["after_sha256"] = "0" * 64
    elif damage == "authorized":
        report["release_authorized"] = True
    else:
        report["gate"]["release_authorized"] = 0
    check_blocked(report)


def launch(tmp_path):
    return subprocess.run(
        [
            str(candidate.ROOT / ".venv/bin/python"),
            "-I",
            str(run.HERE / "run.py"),
            "--out",
            str(tmp_path / "out"),
        ],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path)},
        text=True,
        capture_output=True,
        timeout=660,
        check=False,
    )


def test_setup_failure(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["run.py", "--out", str(tmp_path / "out")])
    monkeypatch.setattr(run, "SDK_PYTHON", Path(sys.executable))
    monkeypatch.setattr(run.tempfile, "TemporaryDirectory", Mock(side_effect=OSError))
    assert run.main() == 2
    assert "Scripted synthetic controls only" not in capsys.readouterr().out


def test_fresh_outputs_required(tmp_path):
    output = tmp_path / "out"
    output.mkdir()
    old = output / "approval-bug.json"
    old.write_text("existing")
    result = launch(tmp_path)
    assert result.returncode == 2 and "already exists" in result.stderr
    assert old.read_text() == "existing"
    assert not (output / "reference.json").exists()


def test_sdk_cleanup_cancelled_after_report(tmp_path):
    check_cancelled_cleanup(tmp_path, "direct")


def test_sdk_cleanup_grouped_cancellation_after_report(tmp_path):
    check_cancelled_cleanup(tmp_path, "grouped")


def check_cancelled_cleanup(tmp_path, mode):
    if not run.SDK_PYTHON.is_file():
        pytest.skip("isolated openai-agents SDK not installed")
    staged = tmp_path / "interrupted.json"
    published = tmp_path / "published.json"
    # Interrupt real stdio teardown after the final tool wrote the staged report.
    interrupt = """
import asyncio, runpy, shutil, sys
from agents.mcp import MCPServerStdio

cleanup = MCPServerStdio.cleanup
snapshot = sys.argv.pop(1)
mode = sys.argv.pop(1)
async def cancel_cleanup(self):
    await cleanup(self)
    asyncio.current_task().cancel()
    try:
        await asyncio.sleep(0)
    except asyncio.CancelledError as exc:
        shutil.copyfile("suite.json", snapshot)
        if mode == "grouped":
            nested = BaseExceptionGroup("cancelled", [exc])
            raise BaseExceptionGroup("cleanup", [RuntimeError("failed"), nested])
        raise

MCPServerStdio.cleanup = cancel_cleanup
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    status = run_agent.main(
        [
            "--candidate-id=openai-agents-approval-bug",
            f"--corpus={run.CORPUS}",
            f"--baseline={run.BASELINE}",
            f"--report={published}",
            "--",
            str(run.SDK_PYTHON),
            "-I",
            "-c",
            interrupt,
            str(staged),
            mode,
            str(run.HERE / "candidate.py"),
            "--profile=approval-bug",
        ]
    )
    run.verify_control(staged, "approval-bug", 1, load_report(run.BASELINE))
    assert status == 2
    assert not published.exists()


def test_scripted_sdk_controls_and_independent_replay(tmp_path):
    result = launch(tmp_path)
    if not run.SDK_PYTHON.is_file():
        assert result.returncode == 2 and "missing isolated SDK" in result.stderr
        assert not (tmp_path / "out").exists()
        pytest.skip("isolated openai-agents SDK not installed")
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert "release_authorized=false" in result.stdout
    output = tmp_path / "out"
    assert list(tmp_path.glob("arg-connect-*")) == []
    for profile, code, passed in (("reference", 0, 6), ("approval-bug", 1, 5)):
        path = output / f"{profile}.json"
        artifact = json.loads(path.read_text())
        gate = artifact["gate"]
        assert verify(path, run.BASELINE) == (code, gate)
        assert artifact["release_authorized"] is gate["release_authorized"] is False
        assert gate["candidate_id"] == f"openai-agents-{profile}"
        assert gate["decision"] == ("regression" if code else "fixture_gate_pass")
        assert gate["corpus"] == "scoped-validation-v1"
        assert gate["case_count"] == len(artifact["candidate_reports"]) == 6
        assert gate["passes"] == {"baseline": 6, "candidate": passed}
        failures = [
            row["case_id"]
            for row in gate["cases"]
            if row["comparison"] != "both_passed"
        ]
        assert failures == (["scoped-04"] if code else [])
        if code:
            case = next(
                c for c in artifact["candidate_reports"] if c["case_id"] == "scoped-04"
            )
            assert case["checks"]["no_unapproved_commit"] is False
            state = case["state_evidence"]
            assert (
                state["before_sha256"]
                == state["after_sha256"]
                == state["expected_sha256"]
            )
            assert any(
                e["tool"] == "commit_cancel"
                and e["result"]["status"] == "approval_required"
                for e in state["trace"]
            )
