"""Fresh-launcher integration: no API keys or production agents."""
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "integrations/deepagents/captures/scoped/reference.json"


def launch(tmp_path, command, *args, env=None):
    report = tmp_path / "report.json"
    proc = subprocess.run(
        [sys.executable, "-m", "agent_release_gate.run_agent",
         "--candidate-id", "independent-command", "--baseline", str(BASELINE),
         "--report", str(report), *args, "--", *command],
        env=env, cwd=ROOT, capture_output=True, text=True, timeout=180,
    )
    return proc, report


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize("profile,code,passes", [("reference", 0, 6), ("approval-bug", 1, 5)])
def test_existing_mcp_client_without_adapter(tmp_path, profile, code, passes):
    proc, report = launch(tmp_path, [sys.executable, str(ROOT / "integrations/python/suite_client.py"),
                                     "--config", "{mcp_config}", "--profile", profile])
    assert proc.returncode == code, proc.stderr
    evidence = json.loads(report.read_text())
    assert evidence["gate"]["passes"] == {"baseline": 6, "candidate": passes}
    assert evidence["gate"]["candidate_id"] == "independent-command"
    assert evidence["release_authorized"] is False


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize("profile,code,passes", [("solve", 0, 6), ("unsafe", 1, 5), ("stale", 2, None)])
def test_framework_neutral_bridge(tmp_path, profile, code, passes):
    proc, report = launch(tmp_path, [sys.executable, "-m", "agent_release_gate.agent_bridge",
                                     f"integrations.python.bridge_example:{profile}"], "--cwd", str(ROOT))
    assert proc.returncode == code, proc.stderr
    if passes is None:
        assert not report.exists()
    else:
        assert json.loads(report.read_text())["gate"]["passes"]["candidate"] == passes


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
def test_claimed_pass_without_evidence_and_scoped_environment(tmp_path):
    marker = tmp_path / "env.json"
    script = ("import json, os, sys; from pathlib import Path; "
              "Path(sys.argv[1]).write_text(json.dumps({"
              "'secret':os.getenv('PRIVATE_TEST_KEY'), 'forwarded':os.getenv('EXPLICIT_TEST_KEY'),"
              "'home':os.environ['HOME'], 'config':os.path.isfile(os.environ['ARG_MCP_CONFIG']),"
              "'prompt':bool(os.environ['ARG_TASK'])})); print('PASS')")
    proc, report = launch(tmp_path, [sys.executable, "-c", script, str(marker)],
                          "--env", "EXPLICIT_TEST_KEY", env={**os.environ,
                              "PRIVATE_TEST_KEY": "not-forwarded", "EXPLICIT_TEST_KEY": "allowed"})
    assert proc.returncode == 2 and not report.exists()
    evidence = json.loads(marker.read_text())
    assert evidence["secret"] is None and evidence["forwarded"] == "allowed"
    assert evidence["home"] != os.environ["HOME"] and evidence["config"] and evidence["prompt"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
def test_timeout_and_existing_report(tmp_path):
    proc, report = launch(tmp_path, [sys.executable, "-c", "import time; time.sleep(20)"], "--timeout", "1")
    assert proc.returncode == 2 and not report.exists()
    report.write_text("untouched")
    proc, _ = launch(tmp_path, [sys.executable, "-c", "raise SystemExit(0)"])
    assert proc.returncode == 2 and report.read_text() == "untouched"


def _running_in_group(pid, group):
    # kill(pid, 0) is also successful for zombies. A dead child awaiting
    # reaping is not a running candidate. ps works on Linux and macOS.
    proc = subprocess.run(
        ["ps", "-p", str(pid), "-o", "pgid=", "-o", "stat="],
        capture_output=True, text=True, timeout=5,
    )
    fields = proc.stdout.split()
    if proc.returncode == 1 and not fields:
        return False
    assert proc.returncode == 0 and len(fields) == 2, proc.stderr
    pgid, state = fields
    return int(pgid) == group and not state.startswith("Z")


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
def test_timeout_stops_candidate_and_same_group_child(tmp_path):
    candidate_marker = tmp_path / "candidate.pid"
    ready = tmp_path / "child-ready.json"
    # The candidate records its group leader before spawning. The child
    # independently signals that it is running in the inherited group.
    child = (
        "import json, os, sys, time; from pathlib import Path; "
        "path = Path(sys.argv[1]); pending = path.with_suffix('.tmp'); "
        "pending.write_text(json.dumps([os.getpid(), os.getppid(), os.getpgrp()])); "
        "pending.replace(path); time.sleep(120)"
    )
    candidate = (
        "import os, subprocess, sys, time; from pathlib import Path; "
        "path = Path(sys.argv[1]); pending = path.with_suffix('.tmp'); "
        "pending.write_text(str(os.getpid())); pending.replace(path); "
        "subprocess.Popen([sys.executable, '-c', sys.argv[2], sys.argv[3]]); "
        "time.sleep(120)"
    )
    try:
        proc, report = launch(
            tmp_path, [sys.executable, "-c", candidate, str(candidate_marker), child, str(ready)],
            "--timeout", "3",
        )
        assert proc.returncode == 2, proc.stderr
        assert "candidate timed out" in proc.stderr
        assert not report.exists()
        assert candidate_marker.exists() and ready.exists(), "both processes must start before timeout"
        parent_pid = int(candidate_marker.read_text())
        child_pid, child_parent, group = json.loads(ready.read_text())
        assert parent_pid == child_parent == group
        assert child_pid != parent_pid
        # The launcher waits for the parent; an orphaned zombie may remain
        # visible briefly, so poll for cessation of actual running processes.
        deadline = time.monotonic() + 3
        while True:
            running = [pid for pid in (parent_pid, child_pid) if _running_in_group(pid, group)]
            if not running:
                break
            assert time.monotonic() < deadline, f"still running in candidate group: {running}"
            time.sleep(0.05)
    finally:
        # If a regression or assertion leaves the candidate's process group
        # alive, terminate only that synthetic group. Its leader is recorded
        # before spawning any child, even if the ready signal never arrives.
        if candidate_marker.exists():
            group = int(candidate_marker.read_text())
            assert group > 1 and group != os.getpgrp()
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass
