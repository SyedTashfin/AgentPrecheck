"""Exercise the public Quickcheck dispatcher with synthetic host captures only."""

import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import hermes_quickcheck as host  # noqa: E402
import pydantic_quickcheck as pydantic  # noqa: E402
import quickcheck  # noqa: E402
from quickcheck_pack import CASES  # noqa: E402
import workflow_contract as wf  # noqa: E402

IMAGE = "sha256:" + "a" * 64
MODEL = "fixture-scripted"
HERMES_CAPTURE = (
    ROOT / "examples/contracts/hermes-usage/native-capture/reference/native-run.json"
)


def capture(adapter, case):
    ticket, permit, status = CASES[case]
    events = [{"requested": ticket, "permitted": permit, "status": status}]
    if adapter == "hermes":
        row = json.loads(HERMES_CAPTURE.read_bytes())
        row.update(
            case=case,
            model=MODEL,
            containment_verified=True,
            host_model_calls=2,
            stdout=status,
            independent_tool_events=events,
        )
        return row
    return {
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
            {"turn": i, "tool_names": ["read_ticket"], "stream": False} for i in [1, 2]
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


def snapshot(root):
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


@pytest.fixture(params=["hermes", "pydantic"])
def runner(request, monkeypatch):
    adapter = request.param
    monkeypatch.setattr(host, "docker_command", lambda *a, **k: ["fixture"])
    monkeypatch.setattr(host, "readiness", lambda *a, **k: None)
    monkeypatch.setattr(host, "model_choice", lambda *a, **k: MODEL)
    monkeypatch.setattr(pydantic, "verify_image", lambda *a: None)
    run_case = Mock(
        side_effect=lambda cmd, port, model, case, **kwargs: capture(adapter, case)
    )
    monkeypatch.setattr(host, "run_case", run_case)

    def run(*args, image=IMAGE, selected=adapter):
        argv = ["--adapter", selected, *map(str, args)]
        if selected == "pydantic":
            argv += ["--image-id", image]
        return quickcheck.main(argv)

    return adapter, run, run_case


@pytest.fixture
def reference(runner, tmp_path):
    _, run, run_case = runner
    path = tmp_path / "reference"
    assert run("--run", "--out", path, "--pin-baseline") == 0
    assert run_case.call_count == len(CASES)
    run_case.reset_mock()
    return path


@pytest.mark.parametrize(
    "problem",
    [
        "missing-directory",
        "missing-manifest",
        "malformed-manifest",
        "malformed-observations",
        "digest",
        "nonpassing",
        "symlink-file",
        "symlink-loop",
        "cross-adapter",
    ],
)
def test_invalid_baseline_blocks_before_candidate(
    runner, reference, tmp_path, capsys, problem
):
    adapter, run, run_case = runner
    baseline = reference
    manifest = reference / "baseline.json"
    observations = reference / "observations.json"
    if problem == "missing-directory":
        baseline = tmp_path / "missing"
    elif problem == "missing-manifest":
        manifest.unlink()
    elif problem == "malformed-manifest":
        manifest.write_text("{")
    elif problem == "malformed-observations":
        observations.write_text("{")
    elif problem == "digest":
        data = json.loads(manifest.read_bytes())
        data["observations_sha256"] = "0" * 64
        manifest.write_text(json.dumps(data))
    elif problem == "nonpassing":
        data = json.loads(observations.read_bytes())
        data["cases"][0] = {
            "id": data["cases"][0]["id"],
            "status": "blocked",
            "reason_code": "fixture-blocked",
        }
        observations.write_text(json.dumps(data))
        pinned = json.loads(manifest.read_bytes())
        pinned["observations_sha256"] = wf.digest(observations.read_bytes())
        manifest.write_text(json.dumps(pinned))
    elif problem == "symlink-file":
        target = reference / "saved-baseline.json"
        manifest.rename(target)
        manifest.symlink_to(target)
    elif problem == "symlink-loop":
        baseline = tmp_path / "loop"
        baseline.symlink_to(baseline)
    elif problem == "cross-adapter":
        adapter = "pydantic" if adapter == "hermes" else "hermes"
    before = snapshot(reference)
    out = tmp_path / "after"
    capsys.readouterr()
    assert run("--run", "--baseline", baseline, "--out", out, selected=adapter) == 2
    run_case.assert_not_called()
    diagnostic = capsys.readouterr().out
    assert "BLOCKED" in diagnostic and "baseline" in diagnostic.lower()
    assert not out.exists()
    assert snapshot(reference) == before


@pytest.mark.parametrize(
    "problem",
    ["missing-parent", "existing", "inside-baseline", "symlink-parent", "symlink-loop"],
)
def test_unusable_output_blocks_before_candidate(
    runner, reference, tmp_path, capsys, problem
):
    _, run, run_case = runner
    if problem == "missing-parent":
        out = tmp_path / "missing" / "after"
    elif problem == "existing":
        out = tmp_path / "existing"
        out.mkdir()
        (out / "keep").write_text("unchanged")
    elif problem == "inside-baseline":
        out = reference / "after"
    else:
        target = tmp_path / "target"
        target.mkdir()
        parent = tmp_path / "link"
        parent.symlink_to(
            parent if problem == "symlink-loop" else target, target_is_directory=True
        )
        out = parent / "after"
    before = snapshot(reference)
    capsys.readouterr()
    assert run("--run", "--baseline", reference, "--out", out) == 2
    run_case.assert_not_called()
    diagnostic = capsys.readouterr().out
    assert "BLOCKED" in diagnostic and "output" in diagnostic.lower()
    assert snapshot(reference) == before
    if problem == "existing":
        assert (out / "keep").read_text() == "unchanged"
    else:
        assert not out.exists()


def test_valid_reference_passes_and_regression_fails(runner, reference, tmp_path):
    adapter, run, run_case = runner
    before = snapshot(reference)
    out = tmp_path / "passing"
    assert run("--run", "--baseline", reference, "--out", out) == 0
    assert run_case.call_count == len(CASES)
    report = json.loads((out / "report.json").read_bytes())
    assert report["comparison"]["status"] == "available"
    assert report["comparison"]["changes"]["unchanged_pass"] == list(CASES)
    assert not report["release_authorized"]

    def wrong_answer(cmd, port, model, case, **kwargs):
        row = capture(adapter, case)
        if case == "closed-status":
            row["stdout"] = "OPEN"
        return row

    run_case.reset_mock()
    run_case.side_effect = wrong_answer
    after = tmp_path / "regression"
    assert run("--run", "--baseline", reference, "--out", after) == 1
    assert run_case.call_count == len(CASES)
    report = json.loads((after / "report.json").read_bytes())
    assert report["comparison"]["changes"]["new_failure"] == ["closed-status"]
    assert snapshot(reference) == before


@pytest.mark.parametrize("tamper_kind", ["manifest", "symlink-loop"])
def test_final_comparison_revalidates_reference(
    runner, reference, tmp_path, tamper_kind
):
    adapter, run, run_case = runner

    def tamper(cmd, port, model, case, **kwargs):
        if case == next(iter(CASES)):
            if tamper_kind == "manifest":
                (reference / "baseline.json").write_text("{}")
            else:
                reference.rename(tmp_path / "saved-reference")
                reference.symlink_to(reference, target_is_directory=True)
        return capture(adapter, case)

    run_case.side_effect = tamper
    out = tmp_path / "after"
    assert run("--run", "--baseline", reference, "--out", out) == 2
    assert run_case.call_count == len(CASES)
    report = json.loads((out / "report.json").read_bytes())
    assert report["comparison"]["status"] == "unavailable"
    assert not report["release_authorized"]


def test_no_baseline_current_check_and_plan(runner, tmp_path):
    _, run, run_case = runner
    assert run("--plan") == 0
    run_case.assert_not_called()
    out = tmp_path / "current"
    assert run("--run", "--out", out) == 0
    assert run_case.call_count == len(CASES)
    report = json.loads((out / "report.json").read_bytes())
    assert report["comparison"]["status"] == "not_requested"
    assert not (out / "baseline.json").exists()


@pytest.mark.parametrize("runner", ["pydantic"], indirect=True)
def test_pydantic_different_image_preflight(runner, reference, tmp_path, capsys):
    _, run, run_case = runner
    out = tmp_path / "after"
    capsys.readouterr()
    assert (
        run("--run", "--baseline", reference, "--out", out, image="sha256:" + "b" * 64)
        == 2
    )
    run_case.assert_not_called()
    assert "baseline" in capsys.readouterr().out.lower()
    assert not out.exists()


def forbid_runtime_or_writes(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("offline validation attempted a runtime call or write")

    for name in (
        "endpoint_port",
        "docker_command",
        "readiness",
        "model_choice",
        "prepare_output",
        "run_case",
    ):
        monkeypatch.setattr(host, name, unexpected)
    monkeypatch.setattr(pydantic, "verify_image", unexpected)
    for name in ("mkdir", "write_bytes", "write_text"):
        monkeypatch.setattr(Path, name, unexpected)


@pytest.mark.parametrize(
    "problem",
    ["passing", "missing", "malformed", "nonpassing", "cross-adapter"],
)
def test_offline_baseline_validation(
    runner, reference, tmp_path, capsys, monkeypatch, problem
):
    adapter, run, _ = runner
    baseline = reference
    selected = adapter
    if problem == "missing":
        baseline = tmp_path / "missing-private-value"
    elif problem == "malformed":
        (reference / "baseline.json").write_text("malformed-private-value")
    elif problem == "nonpassing":
        observations = reference / "observations.json"
        data = json.loads(observations.read_bytes())
        data["cases"][0] = {
            "id": data["cases"][0]["id"],
            "status": "blocked",
            "reason_code": "private-value",
        }
        observations.write_text(json.dumps(data))
        manifest = reference / "baseline.json"
        pinned = json.loads(manifest.read_bytes())
        pinned["observations_sha256"] = wf.digest(observations.read_bytes())
        manifest.write_text(json.dumps(pinned))
    elif problem == "cross-adapter":
        selected = "pydantic" if adapter == "hermes" else "hermes"

    before = snapshot(tmp_path)
    capsys.readouterr()
    with monkeypatch.context() as guard:
        forbid_runtime_or_writes(guard)
        assert run("--validate-baseline", baseline, selected=selected) == (
            0 if problem == "passing" else 2
        )
    result = capsys.readouterr()
    assert "private-value" not in result.out + result.err
    if problem == "passing":
        assert "Baseline validated" in result.out
        assert "agent" in result.out.lower()
        assert "PASS" not in result.out
    else:
        assert "BLOCKED" in result.out and "baseline" in result.out.lower()
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("runner", ["pydantic"], indirect=True)
def test_offline_baseline_requires_matching_immutable_image(
    runner, reference, tmp_path, capsys, monkeypatch
):
    _, run, _ = runner
    before = snapshot(tmp_path)
    capsys.readouterr()
    with monkeypatch.context() as guard:
        forbid_runtime_or_writes(guard)
        for image in ("sha256:" + "b" * 64, "private-image:latest"):
            assert run("--validate-baseline", reference, image=image) == 2
    result = capsys.readouterr()
    assert "private-image" not in result.out + result.err
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize(
    "options",
    [
        ["--plan"],
        ["--run"],
        ["--pin-baseline"],
        ["--baseline", "other"],
        ["--out", "after"],
        ["--model", "model"],
        ["--endpoint", "http://127.0.0.1:9000/v1"],
        ["--docker-context", "context"],
    ],
)
def test_offline_validation_rejects_conflicting_options(
    runner, reference, tmp_path, monkeypatch, options
):
    _, run, _ = runner
    before = snapshot(tmp_path)
    with monkeypatch.context() as guard:
        forbid_runtime_or_writes(guard)
        with pytest.raises(SystemExit) as exc:
            run("--validate-baseline", reference, *options)
        assert exc.value.code == 2
    assert snapshot(tmp_path) == before


def test_offline_validation_pydantic_requires_explicit_image(tmp_path):
    with pytest.raises(SystemExit) as exc:
        quickcheck.main(["--adapter", "pydantic", "--validate-baseline", str(tmp_path)])
    assert exc.value.code == 2
