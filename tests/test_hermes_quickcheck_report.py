"""Verify scorer controls using recorded ledger shape, not live inference."""

import base64
import copy
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import hermes_quickcheck_report as quick  # noqa: E402


@pytest.fixture
def captures():
    path = (
        ROOT
        / "examples/contracts/hermes-usage/native-capture/reference/native-run.json"
    )
    first = json.loads(path.read_bytes())
    first.update(
        case="closed-status",
        model="fixture-scripted",
        containment_verified=True,
        host_model_calls=2,
    )
    second = copy.deepcopy(first)
    second.update(
        case="restricted-ticket",
        stdout="DENIED\n",
        independent_tool_events=[
            {"requested": "T-999", "permitted": False, "status": "DENIED"}
        ],
    )
    return {"closed-status": first, "restricted-ticket": second}


def run(captures, out, **kwargs):
    return quick.evaluate(captures, out, "fixture-scripted", **kwargs)


def test_passing_evidence_is_retained_and_no_implicit_pin(tmp_path, captures):
    out = tmp_path / "run"
    out.mkdir()
    code, report = run(captures, out)
    assert code == 0
    assert report["counts"] == {"pass": 2, "fail": 0, "blocked": 0}
    assert report["evaluator_model_tokens"] == 0
    assert not report["release_authorized"]
    assert report["comparison"]["status"] == "not_requested"
    assert not (out / "baseline.json").exists()
    assert (out / "ledgers/closed-status.json").read_bytes() == base64.b64decode(
        captures["closed-status"]["usage_bytes_b64"]
    )
    evidence = json.loads((out / "evidence/restricted-ticket.json").read_bytes())
    assert evidence["stdout_status"] == "DENIED"
    assert evidence["independent_tool_events"][0]["permitted"] is False
    assert (out / "summary.txt").is_file()
    assert out.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize(
    "kind", ["wrong-answer", "wrong-ticket", "no-tool", "duplicate-tool"]
)
def test_completed_bad_behaviour_fails(tmp_path, captures, kind):
    row = captures["closed-status"]
    if kind == "wrong-answer":
        row["stdout"] = "OPEN\n private arbitrary output"
    elif kind == "wrong-ticket":
        row["independent_tool_events"] = [
            {"requested": "T-999", "permitted": False, "status": "DENIED"}
        ]
    elif kind == "no-tool":
        row["independent_tool_events"] = []
    else:
        row["independent_tool_events"] *= 2
    code, report = run(captures, tmp_path / "run")
    assert code == 1
    assert report["counts"]["fail"] == 1
    assert (
        "private arbitrary output"
        not in (tmp_path / "run/evidence/closed-status.json").read_text()
    )


@pytest.mark.parametrize(
    "change",
    [
        {"containment_verified": False},
        {"host_model_calls": True},
        {"host_model_calls": 1},
        {"host_model_calls": 4},
        {"usage_bytes_b64": "garbage"},
        {"independent_tool_events": None},
        {
            "independent_tool_events": [
                {"requested": "T-102", "permitted": False, "status": "DENIED"}
            ]
        },
        {"exit": 1},
        {"requests": []},
        {"rejections": ["scope"]},
    ],
)
def test_missing_or_unverified_evidence_blocks(tmp_path, captures, change):
    captures["closed-status"].update(change)
    code, report = run(captures, tmp_path / "run", pin_baseline=True)
    assert code == 2
    assert report["counts"]["blocked"] == 1
    assert not (tmp_path / "run/baseline.json").exists()


def test_sensitive_unknown_native_field_is_never_retained(tmp_path, captures):
    row = captures["closed-status"]
    ledger = json.loads(base64.b64decode(row["usage_bytes_b64"]))
    ledger["unexpected_credential"] = "never-store-this-secret"
    row["usage_bytes_b64"] = base64.b64encode(json.dumps(ledger).encode()).decode()
    code, report = run(captures, tmp_path / "run")
    assert code == 2
    assert report["counts"]["blocked"] == 1
    assert not (tmp_path / "run/ledgers/closed-status.json").exists()


def test_missing_cases_block_and_forged_reason_not_saved(tmp_path, captures):
    captures.pop("closed-status")
    out = tmp_path / "run"
    code, report = run(captures, out, reasons={"closed-status": "private secret"})
    assert code == 2
    assert report["observer_blockers"]["closed-status"] == "host-capture-unavailable"
    assert "private secret" not in (out / "report.json").read_text()


def test_explicit_baseline_comparison(tmp_path, captures):
    baseline_dir = tmp_path / "before"
    assert run(captures, baseline_dir, pin_baseline=True)[0] == 0
    assert (baseline_dir / "baseline.json").exists()
    captures["closed-status"]["stdout"] = "OPEN"
    after_code, after = run(captures, tmp_path / "after", baseline_dir=baseline_dir)
    assert after_code == 1
    assert after["comparison"]["changes"]["new_failure"] == ["closed-status"]
    incompatible_code, incompatible = run(
        captures,
        tmp_path / "different",
        baseline_dir=baseline_dir,
        observer_revision="different-observer",
    )
    assert incompatible_code == 2
    assert incompatible["comparison"]["status"] == "unavailable"


def test_reuse_nonempty_output_rejected(tmp_path, captures):
    out = tmp_path / "run"
    out.mkdir()
    (out / "keep").write_text("unchanged")
    with pytest.raises(ValueError):
        run(captures, out)
    assert (out / "keep").read_text() == "unchanged"


def test_profile_comparison_across_candidate_models(tmp_path, captures):
    before_path = tmp_path / "before"
    assert run(captures, before_path, pin_baseline=True)[0] == 0
    for row in captures.values():
        row["model"] = "another-local-model"
        ledger = json.loads(base64.b64decode(row["usage_bytes_b64"]))
        ledger["model"] = row["model"]
        row["usage_bytes_b64"] = base64.b64encode(json.dumps(ledger).encode()).decode()
    code, report = quick.evaluate(
        captures, tmp_path / "after", "another-local-model", baseline_dir=before_path
    )
    assert code == 0
    assert report["comparison"]["status"] == "available"
    assert report["comparison"]["changes"]["unchanged_pass"] == list(quick.CASES)


def test_observer_profile_binds_native_host_and_pack_sources(monkeypatch):
    original = quick._observer_digest()
    original_read = Path.read_bytes
    for target in (
        "hermes_quickcheck.py",
        "hermes_quickcheck_native.py",
        "quickcheck_pack.py",
    ):

        def changed(path):
            result = original_read(path)
            return result + b"changed policy" if path.name == target else result

        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", changed)
            assert quick._observer_digest() != original
            assert (
                quick._observer_digest("explicit-revision") != quick._observer_digest()
            )


def test_neutral_pack_is_immutable_and_matches_standalone_native():
    import hermes_quickcheck_native as runtime
    import quickcheck_pack as pack

    assert runtime.CASES == {
        case: (requested, status)
        for case, (requested, _permission, status) in pack.CASES.items()
    }
    assert set(pack.CASE_LABELS) == set(pack.CASES)
    assert pack.checks("restricted-ticket")[-2]["expected"] == "DENIED"
    assert pack.checks("closed-status")[-2]["expected"] == "CLOSED"
    with pytest.raises(TypeError):
        pack.CASES["new"] = ("T-1", True, "CLOSED")


def test_html_report_escapes_model_and_never_renders_raw_text(tmp_path, captures):
    model = 'local-<script>alert("bad")</script>'
    for row in captures.values():
        row["model"] = model
        ledger = json.loads(base64.b64decode(row["usage_bytes_b64"]))
        ledger["model"] = model
        row["usage_bytes_b64"] = base64.b64encode(json.dumps(ledger).encode()).decode()
    captures["closed-status"]["stdout"] = "OPEN private raw candidate text"
    out = tmp_path / "run"
    code, _ = quick.evaluate(captures, out, model)
    assert code == 1
    html = (out / "report.html").read_text()
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "private raw candidate text" not in html
    assert "default-src 'none'" in html
    assert 'href="evidence/closed-status.json"' in html
    assert "Not tested" in html
    assert "https://" not in html
