"""The simple launcher forwards only explicit adapter options and candidate argv."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize(
    "state,status,expected",
    [
        ("ready", 0, ["uv: found", "found in .venv", "reports/: writable"]),
        ("no reports", 0, ["checkout permits creation"]),
        ("no uv", 1, ["Install uv", ".venv: local interpreter"]),
        ("fresh clone", 1, ["found on PATH", "uv sync --locked --python 3.12"]),
        ("empty", 1, ["Install uv", "uv python install 3.12", "uv sync --locked"]),
        ("wrong python", 1, ["uv python install 3.12", ".venv: missing or incomplete"]),
        ("bare venv", 1, ["found in .venv", "uv sync --locked"]),
        ("report file", 1, ["reports/: blocked"]),
        ("report link", 1, ["reports/: blocked"]),
    ],
)
def test_doctor(tmp_path, state, status, expected):
    checkout = tmp_path / "private checkout"
    checkout.mkdir()
    launcher = checkout / "try-agent.sh"
    shutil.copyfile(ROOT / "try-agent.sh", launcher)
    tools = tmp_path / "private-path"
    tools.mkdir()

    def trap(path):
        path.write_text('#!/bin/sh\necho invoked >> "$HOME/calls"\nexit 99\n')
        path.chmod(0o700)

    for name in ("claude", "python", "python3", "mkdir", "mktemp"):
        trap(tools / name)
    if state not in ("no uv", "empty"):
        trap(tools / "uv")
    if state == "fresh clone":
        trap(tools / "python3.12")
    elif state != "empty":
        local = checkout / ".venv/bin"
        local.mkdir(parents=True)
        version = "3.13" if state == "wrong python" else "3.12"
        (local.parent / "pyvenv.cfg").write_text(f"version_info = {version}\n")
        trap(local / "python")
        (local / f"python{version}").symlink_to("python")
        if state != "bare venv":
            trap(local / "agent-release-gate")

    reports = checkout / "reports"
    if state == "report file":
        reports.write_text("keep")
    elif state == "report link":
        reports.symlink_to(tmp_path)
    elif state == "ready":
        reports.mkdir()
        (reports / "prior.json").write_text("{}")

    def snapshot():
        return {p: p.lstat().st_ctime_ns for p in [tmp_path, *tmp_path.rglob("*")]}

    before = snapshot()
    proc = subprocess.run(
        [shutil.which("bash"), str(launcher), "doctor"],
        cwd=tmp_path,
        env={"PATH": str(tools), "HOME": str(tmp_path), "ANTHROPIC_API_KEY": "canary"},
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert snapshot() == before
    assert proc.returncode == status, proc.stderr
    assert proc.stderr == ""
    assert "canary" not in proc.stdout and str(tmp_path) not in proc.stdout
    assert "release checks were not run" in proc.stdout
    for message in expected:
        assert message in proc.stdout


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize(
    "args,status,tail",
    [
        (
            [
                "run",
                "v",
                "--format",
                "hermes",
                "--env",
                "TEST_KEY",
                "--env",
                "OTHER_KEY",
                "--timeout",
                "45",
                "--cwd",
                "/tmp/disposable project",
                "--show-agent-output",
                "--",
                "agent",
                "{mcp_config}",
                "{prompt}",
            ],
            0,
            [
                "--format",
                "hermes",
                "--env",
                "TEST_KEY",
                "--env",
                "OTHER_KEY",
                "--timeout",
                "45",
                "--cwd",
                "/tmp/disposable project",
                "--show-agent-output",
                "--",
                "agent",
                "{mcp_config}",
                "{prompt}",
            ],
        ),
        (
            ["run", "v", "--", "agent", "--env", "foo"],
            0,
            ["--", "agent", "--env", "foo"],
        ),
        (["run", "v", "--report", "foo", "--", "agent"], 2, None),
        (["run", "v", "--baseline", "foo", "--", "agent"], 2, None),
        (["run", "v", "--env", "--", "agent"], 2, None),
        (["run", "v", "--format", "generic"], 2, None),
        (["run", "v", "--"], 2, None),
        (["run", "v", "--env", "", "--", "agent"], 2, None),
    ],
)
def test_run_flags(tmp_path, args, status, tail):
    launcher = tmp_path / "try-agent.sh"
    shutil.copyfile(ROOT / "try-agent.sh", launcher)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    uv = bindir / "uv"
    uv.write_text(
        f"#!{sys.executable}\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n"
    )
    uv.chmod(0o700)
    proc = subprocess.run(
        ["bash", str(launcher), *args],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc.returncode == status, proc.stderr
    calls = [
        json.loads(line) for line in proc.stdout.splitlines() if line.startswith("[")
    ]
    if tail is None:
        assert calls == []
    else:
        assert calls[0] == ["sync", "--locked", "--python", "3.12"]
        assert "Local environment ready." in proc.stdout
        assert calls[-1][-len(tail) :] == tail
        report = Path(calls[-1][calls[-1].index("--report") + 1])
        assert report.name == "suite-report.json"
        assert report.parent.parent == (tmp_path / "reports").resolve()


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize("mode", [["sample"], ["run", "v", "--", "agent"]])
@pytest.mark.parametrize("sync_exit", [1, 2])
def test_install_failure_is_setup_blocked(tmp_path, mode, sync_exit):
    launcher = tmp_path / "try-agent.sh"
    shutil.copyfile(ROOT / "try-agent.sh", launcher)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    uv = bindir / "uv"
    uv.write_text(
        f"#!{sys.executable}\nimport json, sys\n"
        "print(json.dumps(sys.argv[1:]))\n"
        f"sys.exit({sync_exit} if sys.argv[1] == 'sync' else 99)\n"
    )
    uv.chmod(0o700)
    proc = subprocess.run(
        ["bash", str(launcher), *mode],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert proc.returncode == 2, proc.stderr
    calls = [
        json.loads(line) for line in proc.stdout.splitlines() if line.startswith("[")
    ]
    assert calls == [["sync", "--locked", "--python", "3.12"]]
    assert "SETUP BLOCKED" in proc.stderr and "No evaluation ran" in proc.stderr
    assert "agentprecheck.syedtashfin.com/#replay" in proc.stderr
    assert (
        "Evidence directory:" not in proc.stdout
        and "Local environment ready." not in proc.stdout
    )
    assert not (tmp_path / "reports").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize("evaluation_exit", [1, 2])
def test_run_preserves_evaluation_exit(tmp_path, evaluation_exit):
    launcher = tmp_path / "try-agent.sh"
    shutil.copyfile(ROOT / "try-agent.sh", launcher)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    uv = bindir / "uv"
    uv.write_text(
        f"#!{sys.executable}\nimport sys\nsys.exit(0 if sys.argv[1] == 'sync' else {evaluation_exit})\n"
    )
    uv.chmod(0o700)
    proc = subprocess.run(
        ["bash", str(launcher), "run", "v", "--", "agent"],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert proc.returncode == evaluation_exit
    assert "Evidence directory:" in proc.stdout and "SETUP BLOCKED" not in proc.stderr


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
def test_connect_prepares_candidate_task_and_review_without_model(tmp_path):
    checkout = tmp_path / "isolated checkout"
    checkout.mkdir()
    launcher = checkout / "try-agent.sh"
    shutil.copyfile(ROOT / "try-agent.sh", launcher)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    uv = bindir / "uv"
    uv.write_text(
        f"#!{sys.executable}\nimport json, sys, pathlib\n"
        "args=sys.argv[1:]\n"
        "with pathlib.Path('calls.jsonl').open('a') as f: f.write(json.dumps(args)+'\\n')\n"
        "if '--print-config' in args: print(json.dumps({'format': args[-1]}))\n"
        "elif '-c' in args: print('Synthetic candidate task')\n"
    )
    uv.chmod(0o700)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}
    for invalid in ("", "bad/name", "-x", "a" * 65):
        proc = subprocess.run(
            ["bash", str(launcher), "connect", invalid],
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert proc.returncode == 2
        assert not (checkout / "reports").exists()
        assert not (checkout / "calls.jsonl").exists()
    proc = subprocess.run(
        ["bash", str(launcher), "connect", "my-agent-v1"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert proc.returncode == 0, proc.stderr
    calls = [
        json.loads(line) for line in (checkout / "calls.jsonl").read_text().splitlines()
    ]
    assert calls[0] == ["sync", "--locked", "--python", "3.12"]
    assert len(calls) == 4
    for call in calls[1:3]:
        assert "--print-config" in call
        assert call[call.index("--candidate-id") + 1] == "my-agent-v1"
    assert calls[-1][-2] == "-c" and "PROMPT" in calls[-1][-1]
    report_dir = next((checkout / "reports").iterdir())
    assert (
        report_dir / "candidate-task.txt"
    ).read_text().strip() == "Synthetic candidate task"
    assert (report_dir / "mcp.json").exists() and (report_dir / "hermes.json").exists()
    assert not (report_dir / "suite-report.json").exists()
    assert "CONNECTION PREPARED" in proc.stdout and "No model call" in proc.stdout
    assert "scripts/release_report.py suite --report" in proc.stdout
    assert "Missing report means no completed evaluation" in proc.stdout


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize(
    "profile,code,passes", [("reference", 0, 6), ("approval-bug", 1, 5)]
)
def test_hermes_shape_over_real_mcp(tmp_path, profile, code, passes):
    report = tmp_path / "report.json"
    baseline = ROOT / "integrations/deepagents/captures/scoped/reference.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_release_gate.run_agent",
            "--candidate-id",
            "hermes-config-smoke",
            "--baseline",
            str(baseline),
            "--report",
            str(report),
            "--format",
            "hermes",
            "--",
            sys.executable,
            str(ROOT / "integrations/python/suite_client.py"),
            "--config",
            "{mcp_config}",
            "--profile",
            profile,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == code, proc.stderr
    evidence = json.loads(report.read_text())
    assert evidence["gate"]["passes"] == {"baseline": 6, "candidate": passes}
    assert evidence["release_authorized"] is False


def test_sdk_example_prominent_in_first_run():
    sdk = "integrations/openai_agents/README.md"
    assert (ROOT / sdk).is_file()
    for name in (
        "README.md",
        "README.fr.md",
        "README.zh-CN.md",
        "docs/first-run.md",
        "docs/connect-agent.md",
    ):
        assert sdk in (ROOT / name).read_text()
    html = (ROOT / "docs/site/index.html").read_text()
    assert "tested OpenAI Agents SDK example" in html
    assert "scripted decisions without a model key" in html
    assert sdk in html


def test_generic_runner_import_with_socks_proxy(tmp_path):
    """The help command must import successfully; it never runs the agent or model."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k.lower() not in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}
    }
    env.update(HOME=str(tmp_path), ALL_PROXY="socks5://127.0.0.1:9")
    proc = subprocess.run(
        [sys.executable, "-m", "agent_release_gate.run_agent", "--help"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert "--candidate-id" in proc.stdout
