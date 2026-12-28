"""The quick check's host boundary is deterministic and has no inference fallback."""

import base64
import importlib.util
import json
from pathlib import Path
import sys
import types

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/hermes_quickcheck.py"
SPEC = importlib.util.spec_from_file_location("quickcheck_host", SCRIPT)
host = importlib.util.module_from_spec(SPEC)
with pytest.MonkeyPatch.context() as patch:
    patch.syspath_prepend(str(SCRIPT.parent))
    SPEC.loader.exec_module(host)


@pytest.mark.parametrize(
    "address",
    [
        "https://127.0.0.1:11434/v1",
        "http://example.com:80/v1",
        "http://127.0.0.1:80/api",
        "http://u:p@localhost:80/v1",
        "http://localhost:80/v1?x=y",
        "http://localhost/v1",
    ],
)
def test_only_explicit_http_loopback_v1(address):
    with pytest.raises(host.Blocked):
        host.endpoint_port(address)
    assert host.endpoint_port("http://localhost:11434/v1/") == 11434


def payload(tool=host.TOOL, model="local-model"):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "fixture"}],
        "tools": [{"type": "function", "function": {"name": tool}}],
        "max_tokens": 500000,
        "api_key": "must-not-forward",
        "stream": True,
    }
    return base64.b64encode(json.dumps(body).encode())


def test_relay_allowlist_and_token_budget():
    body = json.loads(host.relay_payload(payload(), "local-model"))
    assert body["max_tokens"] == 192 and "api_key" not in body
    assert body["temperature"] == 0
    for bad in (payload("shell"), payload(model="other"), b"not_base64"):
        with pytest.raises(host.Blocked):
            host.relay_payload(bad, "local-model")


def test_pinned_isolation_has_no_mount_no_credentials():
    args = host.container_args(
        ["docker", "--context", "test-local"],
        "ap-case",
        "m",
        "closed-status",
        "print(1)",
    )
    assert host.IMAGE in args
    for option in (
        "--network",
        "--read-only",
        "--user",
        "--cap-drop",
        "--security-opt",
        "--pull",
    ):
        assert option in args
    assert args[args.index("--network") + 1] == "none"
    assert args[args.index("--pull") + 1] == "never"
    assert args[args.index("--user") + 1] == "65534:65534"
    assert not set(args).intersection(
        {"--mount", "-v", "--volume", "--privileged", "-e", "--env"}
    )


def test_plan_never_runs_model(monkeypatch, capsys):
    monkeypatch.setattr(host, "docker_command", lambda _: ["docker"])
    monkeypatch.setattr(host, "readiness", lambda _: None)
    monkeypatch.setattr(host, "model_choice", lambda *_: "fixture-local")
    monkeypatch.setattr(
        host, "run_case", lambda *_: pytest.fail("plan started inference")
    )
    assert host.main(["--plan"]) == 0
    assert "No inference performed" in capsys.readouterr().out


def test_missing_prerequisite_is_blocked(monkeypatch, capsys):
    def missing(_):
        raise host.Blocked("Docker not ready")

    monkeypatch.setattr(host, "docker_command", missing)
    monkeypatch.setattr(
        host, "run_case", lambda *_: pytest.fail("run started inference")
    )
    assert host.main(["--run"]) == 2
    assert "BLOCKED" in capsys.readouterr().out


def test_missing_capture_not_silently_substituted(monkeypatch, tmp_path):
    monkeypatch.setattr(host, "docker_command", lambda _: ["docker"])
    monkeypatch.setattr(host, "readiness", lambda _: None)
    monkeypatch.setattr(host, "model_choice", lambda *_: "fixture-local")

    def blocker(*_):
        raise host.Blocked("model unavailable")

    monkeypatch.setattr(host, "run_case", blocker)

    def report(captures, out, model, **kwargs):
        assert captures == {} and set(kwargs["reasons"]) == set(host.CASES)
        assert out.is_dir() and model == "fixture-local"
        return 2, {}

    monkeypatch.setitem(
        sys.modules, "hermes_quickcheck_report", types.SimpleNamespace(evaluate=report)
    )
    assert host.main(["--run", "--out", str(tmp_path / "run")]) == 2


def test_http_wall_clock_deadline(monkeypatch):
    import threading

    stop = threading.Event()

    def stalled(*args):
        stop.wait(timeout=10)
        return b"{}", "application/json"

    monkeypatch.setattr(host, "_request", stalled)
    try:
        with pytest.raises(host.Blocked, match="time budget"):
            host.request(11434, "GET", "/v1/models", timeout=0.01)
    finally:
        stop.set()


def test_stalled_pipe_deadline():
    import threading

    stop = threading.Event()
    try:
        with pytest.raises(host.Blocked, match="pipe timed out"):
            host.bounded_call(lambda: stop.wait(timeout=10), 0.01, "pipe timed out")
    finally:
        stop.set()


def test_candidate_popen_error_is_blocked(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("test daemon error")

    monkeypatch.setattr(host.subprocess, "Popen", unavailable)
    with pytest.raises(host.Blocked, match="Could not start"):
        host.run_case(["docker"], 11434, "fixture", "closed-status")


@pytest.mark.parametrize("error", [OSError, ValueError])
def test_report_failure_is_blocked(monkeypatch, tmp_path, capsys, error):
    monkeypatch.setattr(host, "docker_command", lambda _: ["docker"])
    monkeypatch.setattr(host, "readiness", lambda _: None)
    monkeypatch.setattr(host, "model_choice", lambda *_: "fixture-local")
    monkeypatch.setattr(host, "run_case", lambda *_: {})

    def unavailable(*args, **kwargs):
        raise error("test evidence failure")

    monkeypatch.setitem(
        sys.modules,
        "hermes_quickcheck_report",
        types.SimpleNamespace(evaluate=unavailable),
    )
    assert host.main(["--run", "--out", str(tmp_path / "run")]) == 2
    assert "BLOCKED: report evidence" in capsys.readouterr().out


def test_readiness_uses_pinned_isolation_without_model(monkeypatch):
    commands = []

    def fake_run(args, **kwargs):
        commands.append((args, kwargs))
        return types.SimpleNamespace(returncode=0, stdout=b"QUICKCHECK_READY\n")

    monkeypatch.setattr(host.subprocess, "run", fake_run)
    host.readiness(["docker"])
    launch, settings = commands[0]
    assert host.IMAGE in launch
    assert launch[launch.index("--pull") + 1] == "never"
    assert launch[launch.index("--network") + 1] == "none"
    assert launch[launch.index("--user") + 1] == "65534:65534"
    assert "--read-only" in launch
    assert "--mount" not in launch and "--env" not in launch
    assert host.READINESS_SOURCE in launch
    assert settings["timeout"] == 25
    assert len(commands) == 2  # launch once, cleanup once; no retries


@pytest.mark.parametrize("exit_code,stdout", [(125, b""), (0, b"wrong")])
def test_readiness_failure_is_actionable(monkeypatch, exit_code, stdout):
    def fake_run(args, **kwargs):
        return types.SimpleNamespace(returncode=exit_code, stdout=stdout)

    monkeypatch.setattr(host.subprocess, "run", fake_run)
    with pytest.raises(
        host.Blocked, match=f"container exit {exit_code}; no model calls"
    ):
        host.readiness(["docker"])


def test_failed_readiness_prevents_inference(monkeypatch, capsys):
    monkeypatch.setattr(host, "docker_command", lambda _: ["docker"])
    monkeypatch.setattr(
        host,
        "model_choice",
        lambda *_: pytest.fail("readiness failure contacted model"),
    )

    def waiting(_):
        raise host.Blocked("Docker VM not ready")

    monkeypatch.setattr(host, "readiness", waiting)
    assert host.main(["--run"]) == 2
    assert "BLOCKED: Docker VM not ready" in capsys.readouterr().out
