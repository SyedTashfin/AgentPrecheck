"""Offline controls for the second runtime prototype; no model inference."""

import base64
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hermes_quickcheck as host  # noqa: E402
import pydantic_quickcheck as cli  # noqa: E402
import pydantic_quickcheck_native as runtime  # noqa: E402
import pydantic_quickcheck_report as report  # noqa: E402
import quickcheck_pack as pack  # noqa: E402

IMAGE = "sha256:" + "a" * 64
MODEL = "fixture-local"


def captures():
    result = {}
    for case, (ticket, permit, status) in pack.CASES.items():
        events = []
        runtime.read_ticket(events, ticket)
        assert events == [{"requested": ticket, "permitted": permit, "status": status}]
        result[case] = {
            "runtime": "pydantic-ai-slim",
            "runtime_version": "2.84.0",
            "case": case,
            "model": MODEL,
            "network_interfaces": ["lo"],
            "containment_verified": True,
            "host_model_calls": 2,
            "exit": 0,
            "completed": True,
            "stdout": status,
            "requests": [
                {"turn": i, "tool_names": ["read_ticket"], "stream": False}
                for i in [1, 2]
            ],
            "rejections": [],
            "independent_tool_events": events,
            "native_usage": {
                "requests": 2,
                "unmeasured_requests": 0,
                "input_tokens": 10,
                "output_tokens": 5,
                "total_tokens": 15,
            },
            "release_authorized": False,
        }
    return result


def test_runtime_case_parity():
    assert runtime.CASES == {
        case: ticket for case, (ticket, _, _) in pack.CASES.items()
    }


def test_complete_observations_pass_and_compare(tmp_path):
    before = tmp_path / "before"
    assert (
        report.evaluate(
            captures(), before, MODEL, runtime_image=IMAGE, pin_baseline=True
        )[0]
        == 0
    )
    data = captures()
    data["closed-status"]["stdout"] = "OPEN arbitrary raw candidate output"
    code, result = report.evaluate(
        data, tmp_path / "after", MODEL, runtime_image=IMAGE, baseline_dir=before
    )
    assert code == 1
    assert result["comparison"]["changes"]["new_failure"] == ["closed-status"]
    assert not result["release_authorized"]
    assert (
        "arbitrary raw candidate output"
        not in (tmp_path / "after/report.html").read_text()
    )
    assert not (before / "ledgers").exists()


@pytest.mark.parametrize(
    "mutate",
    [
        {"completed": False},
        {"host_model_calls": 4},
        {"runtime_version": "0"},
        {"exit": 2},
        {"native_usage": None},
        {"containment_verified": False},
        {"rejections": ["fixture failure"]},
        {"independent_tool_events": None},
    ],
)
def test_unverified_evidence_blocks(tmp_path, mutate):
    data = captures()
    data["closed-status"].update(mutate)
    code, result = report.evaluate(data, tmp_path / "run", MODEL, runtime_image=IMAGE)
    assert code == 2 and result["counts"]["blocked"] == 1


def test_changed_image_invalidates_baseline(tmp_path):
    before = tmp_path / "before"
    assert (
        report.evaluate(
            captures(), before, MODEL, runtime_image=IMAGE, pin_baseline=True
        )[0]
        == 0
    )
    code, result = report.evaluate(
        captures(),
        tmp_path / "after",
        MODEL,
        runtime_image="sha256:" + "b" * 64,
        baseline_dir=before,
    )
    assert code == 2 and result["comparison"]["status"] == "unavailable"


def test_host_has_adapter_specific_tool_and_immutable_image():
    def payload(name):
        return base64.b64encode(
            json.dumps(
                {
                    "model": MODEL,
                    "messages": [{"role": "user", "content": "fixture"}],
                    "tools": [{"type": "function", "function": {"name": name}}],
                }
            ).encode()
        )

    assert (
        json.loads(
            host.relay_payload(payload("read_ticket"), MODEL, tool="read_ticket")
        )["max_tokens"]
        == 192
    )
    with pytest.raises(host.Blocked):
        host.relay_payload(payload(host.TOOL), MODEL, tool="read_ticket")
    args = host.container_args(
        ["docker"],
        "fixture",
        MODEL,
        "closed-status",
        "print(1)",
        image=IMAGE,
        python=cli.PYTHON,
    )
    assert IMAGE in args and cli.PYTHON in args and host.IMAGE not in args
    assert "--network" in args and args[args.index("--network") + 1] == "none"
    assert "--read-only" in args and not any(
        x in args for x in ["--mount", "--privileged", "--env", "-v"]
    )


def test_plan_never_infers(monkeypatch, capsys):
    monkeypatch.setattr(host, "docker_command", lambda *a, **k: ["docker"])
    monkeypatch.setattr(cli, "verify_image", lambda *a: None)
    monkeypatch.setattr(host, "readiness", lambda *a, **k: None)
    monkeypatch.setattr(host, "model_choice", lambda *a: MODEL)
    monkeypatch.setattr(
        host, "run_case", lambda *a, **k: pytest.fail("inference attempted")
    )
    assert cli.main(["--image-id", IMAGE, "--plan"]) == 0
    assert "No inference performed" in capsys.readouterr().out


def test_pin_rejects_mutable_image_tag():
    with pytest.raises(ValueError):
        report.profile("python:latest")


@pytest.mark.parametrize(
    "config",
    [
        {"Volumes": {"/shared": {}}, "Env": []},
        {"Volumes": {}, "Env": ["OPENAI_API_KEY=secret"]},
    ],
)
def test_unexpected_image_config_blocks(monkeypatch, config):
    import types

    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *a, **k: types.SimpleNamespace(
            stdout=json.dumps({"Id": IMAGE, "Config": config}).encode()
        ),
    )
    with pytest.raises(host.Blocked, match="implicit volumes"):
        cli.verify_image(["docker"], IMAGE)


def test_native_usage_and_cross_adapter_baselines_fail_closed(tmp_path):
    data = captures()
    data["closed-status"]["native_usage"]["requests"] = 1
    assert report.evaluate(data, tmp_path / "bad", MODEL, runtime_image=IMAGE)[0] == 2

    from hermes_quickcheck_report import evaluate as hermes_evaluate

    before = tmp_path / "hermes"
    captured = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "examples/contracts/hermes-usage/native-capture/reference/native-run.json"
        ).read_bytes()
    )
    hermes_captures = {}
    for case, (ticket, permit, status) in pack.CASES.items():
        row = dict(
            captured,
            case=case,
            model="fixture-scripted",
            containment_verified=True,
            host_model_calls=2,
            stdout=status,
            independent_tool_events=[
                {"requested": ticket, "permitted": permit, "status": status}
            ],
        )
        hermes_captures[case] = row
    assert (
        hermes_evaluate(hermes_captures, before, "fixture-scripted", pin_baseline=True)[
            0
        ]
        == 0
    )
    code, result = report.evaluate(
        captures(),
        tmp_path / "pydantic",
        MODEL,
        runtime_image=IMAGE,
        baseline_dir=before,
    )
    assert code == 2 and result["comparison"]["status"] == "unavailable"


def test_exact_image_and_allowed_config(monkeypatch):
    import types

    safe = {"Id": IMAGE, "Config": {"Volumes": None, "Env": ["LANG=C.UTF-8"]}}
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *a, **k: types.SimpleNamespace(stdout=json.dumps(safe).encode()),
    )
    cli.verify_image(["docker"], IMAGE)
    safe["Id"] = "sha256:" + "b" * 64
    with pytest.raises(host.Blocked):
        cli.verify_image(["docker"], IMAGE)


@pytest.mark.parametrize("adapter,module", [("hermes", host), ("pydantic", cli)])
def test_neutral_selector_passes_adapter_options(monkeypatch, adapter, module):
    import quickcheck

    calls = []
    monkeypatch.setattr(module, "main", lambda args: calls.append(args) or 0)
    assert quickcheck.main(["--adapter", adapter, "--plan", "--model", MODEL]) == 0
    assert calls == [["--plan", "--model", MODEL]]


def test_neutral_selector_does_not_guess_adapter(capsys):
    import quickcheck

    assert quickcheck.main(["--help"]) == 0
    assert "Choose an explicit Quickcheck runtime adapter" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        quickcheck.main(["--run"])
    assert exc.value.code == 2
