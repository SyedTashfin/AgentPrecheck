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
        assert calls[-1][-len(tail) :] == tail
        report = Path(calls[-1][calls[-1].index("--report") + 1])
        assert report.name == "suite-report.json"
        assert report.parent.parent == (tmp_path / "reports").resolve()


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
