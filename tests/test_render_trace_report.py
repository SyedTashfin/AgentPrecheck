"""Strict, local-only rendering of sanitized recorded-trace diagnostics."""

import copy
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_trace_report as view  # noqa: E402


def latency(n, missing, total, lo, hi):
    return dict(
        recorded_spans=n, missing_spans=missing, total_ns=total, min_ns=lo, max_ns=hi
    )


def tokens(n, missing, total):
    return dict(recorded_spans=n, missing_spans=missing, total=total)


def operation(observed, errors, ok, unknown, ordinals):
    return dict(
        observed_spans=observed,
        reported_error_spans=errors,
        reported_ok_spans=ok,
        unset_or_missing_status_spans=unknown,
        evidence_error_ordinals=ordinals,
    )


@pytest.fixture
def report():
    return {
        "schema_version": view.SCHEMA,
        "status": "DIAGNOSTIC_ONLY",
        "release_authorized": False,
        "scope": {
            "trace_count": 1,
            "span_count": 6,
            "genai_span_count": 6,
            "missing_parent_count": 1,
        },
        "coverage": dict.fromkeys(view.COVERAGE_FIELDS, "UNKNOWN"),
        "tool_calls": {
            "observed_spans": 3,
            "known_name_spans": 2,
            "unknown_name_spans": 1,
            "reported_error_spans": 1,
            "reported_ok_spans": 1,
            "unset_or_missing_status_spans": 1,
            "tools": [
                {
                    "tool_alias": "tool-001",
                    "observed_spans": 2,
                    "reported_error_spans": 1,
                    "reported_ok_spans": 1,
                    "unset_or_missing_status_spans": 0,
                    "repeated_name_spans": 1,
                    "repeated_argument_spans": 1,
                    "argument_comparable_spans": 2,
                    "evidence": [2, 4],
                    "latency": latency(2, 0, 3_000_000, 1_000_000, 2_000_000),
                }
            ],
        },
        "model_calls": {
            "observed_client_spans": 2,
            "excluded_nonclient_model_spans": 1,
            "latency": latency(2, 0, 5_000_000, 2_000_000, 3_000_000),
            "input_tokens": tokens(2, 0, 0),
            "output_tokens": tokens(1, 1, None),
        },
        "operation_status": {
            "agent_spans": operation(0, 0, 0, 0, []),
            "model_spans": operation(3, 1, 1, 1, [5]),
            "other_supported_spans": operation(0, 0, 0, 0, []),
        },
        "notes": ["A stable diagnostic note."],
        "reason": None,
    }


def blocked_report():
    return {
        "schema_version": view.SCHEMA,
        "status": "BLOCKED",
        "release_authorized": False,
        "scope": dict.fromkeys(
            ("trace_count", "span_count", "genai_span_count", "missing_parent_count"), 0
        ),
        "coverage": dict.fromkeys(view.COVERAGE_FIELDS, "UNKNOWN"),
        "tool_calls": {
            **dict.fromkeys(
                (
                    "observed_spans",
                    "known_name_spans",
                    "unknown_name_spans",
                    *view.STATUS_FIELDS,
                ),
                0,
            ),
            "tools": [],
        },
        "model_calls": {
            "observed_client_spans": 0,
            "excluded_nonclient_model_spans": 0,
            "latency": latency(0, 0, None, None, None),
            "input_tokens": tokens(0, 0, None),
            "output_tokens": tokens(0, 0, None),
        },
        "operation_status": {
            key: operation(0, 0, 0, 0, []) for key in view.OPERATION_FIELDS
        },
        "notes": [],
        "reason": "INVALID_JSON",
    }


def test_real_zero_and_missing_are_distinct(report):
    html = view.render(report)
    assert (
        'Input tokens</th><td data-label="Recorded total"><span>0</span></td><td data-label="Coverage"><span>2 / 2 spans'
        in html
    )
    assert (
        'Output tokens</th><td data-label="Recorded total"><span>Unknown (incomplete telemetry)</span></td><td data-label="Coverage"><span>1 / 2 spans'
        in html
    )
    assert (
        'Summed model-span duration</th><td data-label="Recorded total"><span>5 ms'
        in html
    )
    assert "Reported tool error spans: 1" in html
    assert "Repeated tool-name spans within the same trace: 1" in html
    assert "A repeat is not proof of waste" in html
    assert "2, 4</span></td>" in html
    assert "Task completion: <strong>UNKNOWN</strong>" in html
    assert "Release authorization: <strong>No</strong>" in html
    assert "release not authorized" in html


def test_nested_ambiguity_can_withhold_total_even_with_complete_coverage(report):
    report["model_calls"]["input_tokens"] = tokens(2, 0, None)
    report["tool_calls"]["tools"][0]["latency"] = latency(2, 0, None, 1, 2)
    html = view.render(report)
    assert "Unknown (ambiguous aggregation)" in html
    assert "2 / 2 spans" in html
    assert "cannot be safely aggregated" in html


def test_blocked_does_not_display_empty_metrics_as_success():
    html = view.render(blocked_report())
    assert "Diagnostic blocked" in html
    assert "no result" in html
    assert "No behavioral," in html
    assert "UNKNOWN" in html
    assert "Investigate first" not in html
    assert "INVALID_JSON" not in html


def test_arbitrary_notes_not_rendered(report):
    report["notes"] = [
        '<script src="https://evil.invalid/token=PRIVATE"></script>',
        "secret-123",
    ]
    html = view.render(report)
    assert "evil.invalid" not in html
    assert "PRIVATE" not in html
    assert "secret-123" not in html
    assert "<script" not in html


@pytest.mark.parametrize(
    "case",
    [
        "alias",
        "extra",
        "true",
        "negative",
        "missing",
        "extra-metric",
        "reason",
        "evidence",
        "duplicates",
        "count",
        "contradiction",
        "types",
        "float",
        "null-missing-count",
        "nontotal",
        "too-many",
        "unknown-status",
        "safety",
    ],
)
def test_bad_structure_rejected(report, case):
    if case == "alias":
        report["tool_calls"]["tools"][0]["tool_alias"] = "<img src=x onerror=alert(1)>"
    elif case == "extra":
        report["raw_prompt"] = "PRIVATE"
    elif case == "true":
        report["release_authorized"] = True
    elif case == "negative":
        report["scope"]["trace_count"] = -1
    elif case == "missing":
        del report["model_calls"]["output_tokens"]
    elif case == "extra-metric":
        report["model_calls"]["input_tokens"]["price"] = 42
    elif case == "reason":
        report = blocked_report()
        report["reason"] = "<script>alert(1)</script>"
    elif case == "evidence":
        report["tool_calls"]["tools"][0]["evidence"][0] = 900
    elif case == "duplicates":
        report["tool_calls"]["tools"][0]["evidence"] = [2, 2]
    elif case == "count":
        report["tool_calls"]["reported_ok_spans"] = 0
    elif case == "contradiction":
        report["tool_calls"]["tools"][0]["repeated_argument_spans"] = 2
    elif case == "types":
        report["scope"]["trace_count"] = True
    elif case == "float":
        report["scope"]["trace_count"] = 1.0
    elif case == "null-missing-count":
        report["model_calls"]["output_tokens"]["missing_spans"] = None
    elif case == "nontotal":
        report["model_calls"]["output_tokens"]["total"] = 10
    elif case == "too-many":
        report["scope"]["span_count"] = view.MAX_SPANS + 1
    elif case == "unknown-status":
        report["status"] = "PASS"
    elif case == "safety":
        report["coverage"]["safety"] = "PASS"
    with pytest.raises(ValueError):
        view.render(report)


def cli(source, target):
    return subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts/render_trace_report.py"),
            "--report",
            str(source),
            "--out",
            str(target),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_cli_exclusive_and_deterministic(tmp_path, report):
    source = tmp_path / "report.json"
    source.write_text(json.dumps(report), encoding="utf-8")
    a, b = tmp_path / "a.html", tmp_path / "b.html"
    assert cli(source, a).returncode == cli(source, b).returncode == 0
    assert a.read_bytes() == b.read_bytes()
    if os.name == "posix":
        assert a.stat().st_mode & 0o777 == 0o600
    previous = a.read_bytes()
    assert cli(source, a).returncode == 2
    assert a.read_bytes() == previous
    assert cli(source, source).returncode == 2
    assert json.loads(source.read_text()) == report


@pytest.mark.parametrize(
    "bad",
    [
        '{"status":"BLOCKED","status":"DIAGNOSTIC_ONLY"}',
        '{"x":NaN}',
        '{"x":1.0}',
        '{"x":123456789012345678901234567890}',
        "[" * 2000,
        "not JSON",
        "{}",
    ],
)
def test_invalid_json_never_writes(tmp_path, bad):
    source = tmp_path / "bad.json"
    source.write_text(bad, encoding="utf-8")
    out = tmp_path / "out.html"
    result = cli(source, out)
    assert result.returncode == 2 and not out.exists()
    assert "Traceback" not in result.stderr
    assert bad not in result.stderr


def test_oversized_input_never_writes(tmp_path):
    source = tmp_path / "oversized.json"
    with source.open("wb") as f:
        f.truncate(view.MAX_BYTES + 1)
    target = tmp_path / "result.html"
    assert cli(source, target).returncode == 2
    assert not target.exists()


def test_exclusive_output_link(tmp_path, report):
    source = tmp_path / "report.json"
    source.write_text(json.dumps(report), encoding="utf-8")
    outside = tmp_path / "not-created.html"
    symlink = tmp_path / "link.html"
    symlink.symlink_to(outside)
    assert cli(source, symlink).returncode == 2
    assert not outside.exists()


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.attributes = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes.append((tag, dict(attrs)))


def test_accessibility_and_no_network_resources(report):
    parser = Markup()
    parser.feed(view.render(report))
    assert parser.tags.count("h1") == 1
    assert parser.tags.count("main") == 1
    assert parser.tags.count("caption") == 3
    assert ("html", {"lang": "en"}) in parser.attributes
    for tag in ("script", "iframe", "img", "link", "object", "form"):
        assert tag not in parser.tags
    assert not any("src" in attrs or "href" in attrs for _, attrs in parser.attributes)
    assert all("scope" in a for t, a in parser.attributes if t == "th")
    csp = next(
        a["content"]
        for t, a in parser.attributes
        if t == "meta" and a.get("http-equiv") == "Content-Security-Policy"
    )
    assert "default-src 'none'" in csp
    assert "form-action 'none'" in csp


def test_render_does_not_mutate_input(report):
    before = copy.deepcopy(report)
    view.render(report)
    assert before == report


def test_cli_invalid_arguments_do_not_echo_raw_values():
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts/render_trace_report.py"),
            "--report",
            "secret-location",
            "--unrecognized-value=PRIVATE",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 2
    assert "secret-location" not in result.stderr
    assert "PRIVATE" not in result.stderr


def test_agent_and_model_errors_without_tool_errors(report):
    report["scope"]["span_count"] = report["scope"]["genai_span_count"] = 7
    report["operation_status"]["agent_spans"] = operation(1, 1, 0, 0, [7])
    report["tool_calls"]["reported_error_spans"] = 0
    report["tool_calls"]["reported_ok_spans"] = 2
    report["tool_calls"]["tools"][0]["reported_error_spans"] = 0
    report["tool_calls"]["tools"][0]["reported_ok_spans"] = 2
    html = view.render(report)
    assert "Reported agent error spans: 1. Inspect local evidence ordinals 7." in html
    assert "Reported model error spans: 1. Inspect local evidence ordinals 5." in html
    assert "No tool error status was recorded" in html
    assert html.index("Reported agent error spans") < html.index("No tool error status")
    assert html.index("Reported model error spans") < html.index("No tool error status")
    assert "Task completion: <strong>UNKNOWN</strong>" in html
    assert "These counts are not deduplicated calls or task verdicts" in html
    assert "Inspect local evidence" in html


@pytest.mark.parametrize(
    "kind", ["missing", "extra", "duplicate", "ordinal", "bool", "count", "overlap"]
)
def test_operation_validation(report, kind):
    row = report["operation_status"]["model_spans"]
    if kind == "missing":
        del report["operation_status"]["agent_spans"]
    elif kind == "extra":
        row["raw_status"] = "PRIVATE"
    elif kind == "duplicate":
        row["reported_error_spans"] = 2
        row["reported_ok_spans"] = 0
        row["evidence_error_ordinals"] = [5, 5]
    elif kind == "ordinal":
        row["evidence_error_ordinals"] = [8]
    elif kind == "bool":
        row["evidence_error_ordinals"] = [True]
    elif kind == "count":
        row["evidence_error_ordinals"] = []
    elif kind == "overlap":
        row["evidence_error_ordinals"] = [2]
    with pytest.raises(ValueError):
        view.render(report)


def test_cli_blocked_render_is_not_diagnostic_success(tmp_path):
    source = tmp_path / "report.json"
    source.write_text(json.dumps(blocked_report()), encoding="utf-8")
    target = tmp_path / "report.html"
    result = cli(source, target)
    assert result.returncode == 0
    assert "status: BLOCKED" in result.stdout
    assert "Diagnostic blocked" in target.read_text()


def test_actionable_outcome_precedes_volume_and_technical_details(report):
    html = view.render(report)
    assert (
        html.index("2 spans with recorded errors")
        < html.index("Investigate first")
        < html.index("Trace coverage")
    )
    assert html.index("Investigate first") < html.index("Recorded model usage")
    assert "task completion unverified" in html
    assert (
        "<details><summary>Local status-only command example (JSON)</summary>" in html
    )
    parser = Markup()
    parser.feed(html)
    assert all("data-label" in attrs for tag, attrs in parser.attributes if tag == "td")
