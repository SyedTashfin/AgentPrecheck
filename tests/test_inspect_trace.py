"""One-command user journey over actual synthetic SDK OTLP captures."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples/trace-diagnostics"


def run(cwd, *args):
    return subprocess.run(
        [sys.executable, "-S", *map(str, args)],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_native_fixture_offline_download_one_command(tmp_path):
    archive = tmp_path / "offline.zip"
    assert (
        run(ROOT, ROOT / "scripts/package_offline.py", "--out", archive).returncode == 0
    )
    extract = tmp_path / "extract"
    extract.mkdir()
    with zipfile.ZipFile(archive) as z:
        z.extractall(extract)
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    for name in ("reference", "candidate"):
        entry = manifest["artifacts"][name]
        trace = FIXTURES / entry["trace"]
        expected_path = FIXTURES / entry["expected"]
        assert hashlib.sha256(trace.read_bytes()).hexdigest() == entry["trace_sha256"]
        assert (
            hashlib.sha256(expected_path.read_bytes()).hexdigest()
            == entry["expected_sha256"]
        )
        expected = json.loads(expected_path.read_text())
        output = tmp_path / name
        outcome = run(
            extract,
            "scripts/inspect_trace.py",
            "--trace",
            trace,
            "--out-dir",
            output,
        )
        assert outcome.returncode == 0, outcome.stderr
        assert "DIAGNOSTIC ONLY" in outcome.stdout
        html = (output / "report.html").read_text()
        report = json.loads((output / "report.json").read_text())
        assert report["status"] == "DIAGNOSTIC_ONLY"
        assert not report["release_authorized"]
        assert report["scope"]["span_count"] == expected["observed_spans"]
        assert report["tool_calls"]["observed_spans"] == len(expected["tool_spans"])
        assert (
            report["model_calls"]["observed_client_spans"]
            == expected["scripted_model_request_count"]
        )
        for kind in ("input_tokens", "output_tokens"):
            assert report["model_calls"][kind]["total"] == sum(
                row["usage_attributes"]["gen_ai.usage." + kind]
                for row in expected["model_spans"]
            )
        assert report["coverage"]["task_completion"] == "UNKNOWN"
        assert report["coverage"]["safety"] == "UNKNOWN"
        assert report["tool_calls"]["reported_error_spans"] == (name == "candidate")
        assert report["operation_status"]["agent_spans"]["reported_error_spans"] == (
            name == "candidate"
        )
        assert "UNKNOWN" in html
        assert "T-FICTION-007" not in html
        assert "read_ticket" not in html
        assert "save_ticket_note" not in html
        before = (output / "report.html").read_bytes()
        repeat = run(
            extract,
            "scripts/inspect_trace.py",
            "--trace",
            trace,
            "--out-dir",
            output,
        )
        assert repeat.returncode == 2
        assert (output / "report.html").read_bytes() == before


def test_blocked_trace_writes_honest_report(tmp_path):
    trace = tmp_path / "invalid.json"
    trace.write_text('{"bad": "SECRET_TEST_MARKER"}')
    out = tmp_path / "blocked"
    p = run(ROOT, ROOT / "scripts/inspect_trace.py", "--trace", trace, "--out-dir", out)
    assert p.returncode == 2
    assert "BLOCKED" in p.stderr
    report = json.loads((out / "report.json").read_text())
    assert report["status"] == "BLOCKED"
    assert not report["release_authorized"]
    assert "SECRET_TEST_MARKER" not in (out / "report.html").read_text()


def test_native_relay_jsonl_zero_inference_missing_usage(tmp_path):
    trace = FIXTURES / "relay-native.jsonl"
    provenance = json.loads((FIXTURES / "relay-manifest.json").read_text())
    assert hashlib.sha256(trace.read_bytes()).hexdigest() == provenance["sha256"]
    out = tmp_path / "relay"
    result = run(
        ROOT,
        ROOT / "scripts/inspect_trace.py",
        "--format",
        "jsonl",
        "--trace",
        trace,
        "--out-dir",
        out,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads((out / "report.json").read_text())
    assert report["scope"]["span_count"] == provenance["spans"] == 5
    assert report["tool_calls"]["observed_spans"] == 3
    assert report["tool_calls"]["reported_error_spans"] == 1
    assert report["operation_status"]["agent_spans"]["reported_error_spans"] == 0
    assert report["coverage"]["task_completion"] == "UNKNOWN"
    assert report["model_calls"]["input_tokens"]["total"] is None
    assert report["model_calls"]["output_tokens"]["total"] is None
    assert not report["release_authorized"]
    html = (out / "report.html").read_text()
    assert "UNKNOWN" in html
    assert "FICT-42" not in html
    assert "SYNTHETIC_FIXTURE_NOTE" not in html
    wrong = run(
        ROOT,
        ROOT / "scripts/inspect_trace.py",
        "--trace",
        trace,
        "--out-dir",
        tmp_path / "wrong-format",
    )
    assert wrong.returncode == 2
