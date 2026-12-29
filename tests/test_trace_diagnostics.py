"""Offline behavior and privacy controls for one OTLP JSON diagnostic."""

import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "trace_diagnostics.py"
SPEC = importlib.util.spec_from_file_location("trace_diagnostics", SCRIPT)
diag = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = diag
SPEC.loader.exec_module(diag)

SECRET = "PRIVATE-PROMPT-OR-API-KEY"
TRACE_1 = "1" * 32
TRACE_2 = "2" * 32


def attr(key, value):
    return {"key": key, "value": value}


def span(
    index,
    operation="execute_tool",
    *,
    name=SECRET,
    trace=TRACE_1,
    parent=None,
    kind=1,
    code=None,
    call_id=None,
    args=None,
    input_=None,
    output=None,
    duration=20,
    extra=(),
):
    attrs = [attr("gen_ai.operation.name", {"stringValue": operation})]
    if name is not None:
        attrs.append(attr("gen_ai.tool.name", {"stringValue": name}))
    if call_id is not None:
        attrs.append(attr("gen_ai.tool.call.id", {"stringValue": call_id}))
    if args is not None:
        attrs.append(attr("gen_ai.tool.call.arguments", args))
    if input_ is not None:
        attrs.append(attr("gen_ai.usage.input_tokens", input_))
    if output is not None:
        attrs.append(attr("gen_ai.usage.output_tokens", output))
    attrs.extend(extra)
    result = {
        "traceId": trace,
        "spanId": f"{index:016x}",
        "kind": kind,
        "name": SECRET,
        "attributes": attrs,
    }
    if parent is not None:
        result["parentSpanId"] = f"{parent:016x}"
    if code is not None:
        result["status"] = {"code": code, "message": SECRET}
    if duration is not None:
        start = 1_000 + index * 100
        result.update(
            startTimeUnixNano=str(start), endTimeUnixNano=str(start + duration)
        )
    return result


def bundle(*spans):
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [attr("service.name", {"stringValue": SECRET})]
                },
                "scopeSpans": [{"scope": {"name": SECRET}, "spans": spans}],
            }
        ]
    }


def analyze(*spans):
    return diag.diagnose(json.dumps(bundle(*spans)).encode())


def check_cli(trace, report, *args):
    return subprocess.run(
        [
            sys.executable,
            "-I",
            str(SCRIPT),
            "--trace",
            str(trace),
            "--report",
            str(report),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )


def test_reports_observed_only_and_redacts_every_raw_value():
    result = analyze(
        span(
            1,
            "invoke_agent",
            name=None,
            extra=[attr("gen_ai.input.messages", {"stringValue": SECRET})],
        ),
        span(
            2, parent=1, code=1, call_id="private-call-1", args={"stringValue": SECRET}
        ),
        span(
            3,
            parent=1,
            code=2,
            call_id="private-call-2",
            args={"stringValue": SECRET},
            extra=[attr("gen_ai.tool.call.result", {"stringValue": SECRET})],
        ),
        span(4, parent=1, name=None),
        span(
            5,
            "chat",
            parent=1,
            kind=3,
            input_={"intValue": "25"},
            output={"intValue": 10},
        ),
        span(
            6,
            "chat",
            parent=5,
            kind=2,
            input_={"intValue": "25"},
            output={"intValue": 10},
        ),
    )
    assert result["status"] == "DIAGNOSTIC_ONLY"
    assert result["release_authorized"] is False
    assert set(result["coverage"].values()) == {"UNKNOWN"}
    assert result["scope"] == {
        "trace_count": 1,
        "span_count": 6,
        "genai_span_count": 6,
        "missing_parent_count": 0,
    }
    assert result["tool_calls"]["observed_spans"] == 3
    assert result["tool_calls"]["unknown_name_spans"] == 1
    row = result["tool_calls"]["tools"][0]
    assert row == {
        "tool_alias": "tool-001",
        "observed_spans": 2,
        "reported_error_spans": 1,
        "reported_ok_spans": 1,
        "unset_or_missing_status_spans": 0,
        "repeated_name_spans": 1,
        "repeated_argument_spans": 1,
        "argument_comparable_spans": 2,
        "evidence": [2, 3],
        "latency": {
            "recorded_spans": 2,
            "missing_spans": 0,
            "total_ns": 40,
            "min_ns": 20,
            "max_ns": 20,
        },
    }
    models = result["model_calls"]
    assert (
        models["observed_client_spans"] == models["excluded_nonclient_model_spans"] == 1
    )
    assert models["input_tokens"] == {
        "recorded_spans": 1,
        "missing_spans": 0,
        "total": 25,
    }
    assert models["output_tokens"]["total"] == 10
    encoded = json.dumps(result)
    for private in (SECRET, TRACE_1, "private-call-1", "private-call-2", f"{2:016x}"):
        assert private not in encoded


def test_repetition_not_cross_trace_or_duplicate_id_or_nested_span():
    spans = [
        span(1, call_id="same", args={"stringValue": "a"}),
        span(2, call_id="same", args={"stringValue": "a"}),
        span(3, parent=2, call_id="nested", args={"stringValue": "a"}),
        span(4, trace=TRACE_2, call_id="new", args={"stringValue": "a"}),
        span(5, trace=TRACE_2, call_id="another", args={"stringValue": "b"}),
    ]
    row = analyze(*spans)["tool_calls"]["tools"][0]
    assert row["observed_spans"] == 5
    assert row["repeated_argument_spans"] == 0
    assert row["repeated_name_spans"] == 1
    assert row["latency"]["total_ns"] is None  # Nested double count risk.


def test_unknown_token_latency_or_status_not_zero():
    result = analyze(
        span(
            1,
            "chat",
            kind=3,
            input_={"intValue": "0"},
            output={"intValue": "1"},
            duration=None,
        ),
        span(
            2,
            "embeddings",
            kind=3,
            input_={"intValue": "-1"},
            output={"doubleValue": 3.2},
        ),
        span(3, args={"stringValue": 123}),  # ill-typed argument not comparable
        span(4, args={"stringValue": 123}),
    )
    models = result["model_calls"]
    assert models["input_tokens"] == {
        "recorded_spans": 1,
        "missing_spans": 1,
        "total": None,
    }
    assert models["output_tokens"]["total"] is None
    assert models["latency"]["total_ns"] is None
    assert models["latency"]["recorded_spans"] == 1
    assert result["tool_calls"]["unset_or_missing_status_spans"] == 2
    assert result["tool_calls"]["tools"][0]["argument_comparable_spans"] == 0
    # In contrast an explicitly recorded zero is valid.
    known = analyze(
        span(1, "chat", kind=3, input_={"intValue": 0}, output={"intValue": "0"})
    )
    assert known["model_calls"]["input_tokens"]["total"] == 0
    assert known["model_calls"]["output_tokens"]["total"] == 0


def test_nested_clients_must_not_aggregate_duplicate_model_usage():
    result = analyze(
        span(1, "chat", kind=3, input_={"intValue": 10}, output={"intValue": 3}),
        span(2, "other_operation", parent=1),
        span(
            3, "chat", kind=3, parent=2, input_={"intValue": 10}, output={"intValue": 3}
        ),
    )
    model = result["model_calls"]
    assert model["observed_client_spans"] == 2
    assert model["input_tokens"]["recorded_spans"] == 2
    assert model["input_tokens"]["total"] is None
    assert model["latency"]["total_ns"] is None
    assert "Detected nested model CLIENT spans" in " ".join(result["notes"])


def test_partial_parent_evidence_visible_and_nonclient_tokens_not_counted():
    result = analyze(
        span(1, parent=99), span(2, "chat", kind=1, input_={"intValue": "5"})
    )
    assert result["scope"]["missing_parent_count"] == 1
    assert result["model_calls"]["excluded_nonclient_model_spans"] == 1
    assert result["model_calls"]["observed_client_spans"] == 0
    assert result["model_calls"]["input_tokens"]["total"] is None


def test_structured_otlp_anyvalue_exact_encoding_only():
    value = {
        "kvlistValue": {"values": [{"key": SECRET, "value": {"stringValue": SECRET}}]}
    }
    result = analyze(span(1, args=value), span(2, args=value))
    tool = result["tool_calls"]["tools"][0]
    assert tool["repeated_argument_spans"] == 1
    assert SECRET not in json.dumps(result)


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (b"{", "INVALID_JSON"),
        (b'{"resourceSpans": [], "resourceSpans": []}', "DUPLICATE_JSON_KEY"),
        (b'{"resourceSpans": NaN}', "INVALID_JSON_NUMBER"),
        (b'{"resourceSpans": {}}', "INVALID_OTLP_SHAPE"),
        (b'{"resourceSpans": []}', "NO_SPANS"),
        (
            b"[" * (diag.MAX_DEPTH + 1) + b"]" * (diag.MAX_DEPTH + 1),
            "MAX_DEPTH_EXCEEDED",
        ),
    ],
)
def test_malformed_blocked(raw, reason):
    result = diag.diagnose(raw)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == reason
    assert result["release_authorized"] is False
    assert result["scope"]["span_count"] == 0


def test_no_recognized_operation():
    result = analyze(span(1, "http.request"))
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "NO_SUPPORTED_GENAI_SPANS"


def test_duplicate_ids_across_resources_or_scopes_block():
    document = bundle(span(1))
    document["resourceSpans"].append(bundle(span(1))["resourceSpans"][0])
    result = diag.diagnose(json.dumps(document).encode())
    assert result["reason"] == "DUPLICATE_SPAN_ID"
    # Same span id in a different trace is not duplicate.
    assert analyze(span(1), span(1, trace=TRACE_2))["status"] == "DIAGNOSTIC_ONLY"


def test_duplicate_attribute_key_cannot_override_operation_or_token():
    result = analyze(
        span(1, extra=[attr("gen_ai.operation.name", {"stringValue": "chat"})])
    )
    assert result["reason"] == "DUPLICATE_ATTRIBUTE_KEY"


@pytest.mark.parametrize(
    "spans", [(span(1, parent=1),), (span(1, parent=2), span(2, parent=1))]
)
def test_parent_cycles_block(spans):
    assert analyze(*spans)["reason"] == "CYCLIC_SPAN_HIERARCHY"


def test_bad_ids_and_enum_types_block():
    bad = span(1)
    bad["traceId"] = "0" * 32
    assert analyze(bad)["reason"] == "INVALID_SPAN_ID"
    assert analyze(span(1, code=True))["reason"] == "INVALID_SPAN_STATUS"
    assert analyze(span(1, kind=9))["reason"] == "INVALID_SPAN_KIND"


def test_cli_exact_bytes_private_no_overwrite_and_failed_file(tmp_path):
    trace = tmp_path / (SECRET + ".json")
    trace.write_text(json.dumps(bundle(span(1, code=2, args={"stringValue": SECRET}))))
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    run = check_cli(trace, a, "--summary")
    assert run.returncode == 0
    assert "DIAGNOSTIC ONLY" in run.stdout
    assert SECRET not in run.stdout + run.stderr + a.read_text()
    assert check_cli(trace, b, "--summary").returncode == 0
    assert a.read_bytes() == b.read_bytes()
    if os.name == "posix":
        assert a.stat().st_mode & 0o777 == 0o600
    before = a.read_bytes()
    assert check_cli(trace, a).returncode == 2
    assert a.read_bytes() == before
    trace.write_text("invalid " + SECRET)
    blocked = tmp_path / "blocked.json"
    run = check_cli(trace, blocked)
    assert run.returncode == 2
    assert SECRET not in run.stderr + blocked.read_text()
    assert json.loads(blocked.read_text())["status"] == "BLOCKED"


def test_cli_read_limits(tmp_path, monkeypatch):
    trace = tmp_path / "oversize.json"
    trace.write_bytes(b"x" * 10)
    monkeypatch.setattr(diag, "MAX_BYTES", 9)
    report = tmp_path / "blocked.json"
    assert diag.main(["--trace", str(trace), "--report", str(report)]) == 2
    assert json.loads(report.read_text())["reason"] == "FILE_TOO_LARGE"
    monkeypatch.setattr(diag, "MAX_BYTES", 1_000_000)
    monkeypatch.setattr(diag, "MAX_SPANS", 1)
    assert analyze(span(1), span(2))["reason"] == "MAX_SPANS_EXCEEDED"


def test_no_network_even_when_socket_creation_forbidden(tmp_path, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("network is not allowed")

    monkeypatch.setattr(socket, "socket", forbidden)
    trace = tmp_path / "trace.json"
    trace.write_text(json.dumps(bundle(span(1))))
    assert diag.main(["--trace", str(trace), "--report", str(tmp_path / "r.json")]) == 0


def test_operation_status_errors_even_without_tool_errors():
    result = analyze(
        span(1, "invoke_agent", code=2),
        span(2, "chat", parent=1, kind=3, code=2),
        span(3, "chat", parent=2, kind=2, code=2),
        span(4, "retrieval", parent=1, code=2),
        span(5, "execute_tool", parent=1, code=1),
        span(6, "invoke_workflow", code=1),
        span(7, "create_agent"),
        span(8, "embeddings", kind=3),
        span(9, "generate_content", kind=1, code=1),
        span(10, "http.request", code=2),  # Unsupported, not included.
    )
    assert result["operation_status"] == {
        "agent_spans": {
            "observed_spans": 3,
            "reported_error_spans": 1,
            "reported_ok_spans": 1,
            "unset_or_missing_status_spans": 1,
            "evidence_error_ordinals": [1],
        },
        "model_spans": {
            "observed_spans": 4,
            "reported_error_spans": 2,
            "reported_ok_spans": 1,
            "unset_or_missing_status_spans": 1,
            "evidence_error_ordinals": [2, 3],
        },
        "other_supported_spans": {
            "observed_spans": 1,
            "reported_error_spans": 1,
            "reported_ok_spans": 0,
            "unset_or_missing_status_spans": 0,
            "evidence_error_ordinals": [4],
        },
    }
    assert result["tool_calls"]["reported_error_spans"] == 0
    assert result["coverage"]["task_completion"] == "UNKNOWN"
    assert result["release_authorized"] is False
    assert SECRET not in json.dumps(result)


def test_blocked_operation_status_has_no_claims():
    result = diag.diagnose(b"{invalid")
    assert set(result["operation_status"]) == {
        "agent_spans",
        "model_spans",
        "other_supported_spans",
    }
    for row in result["operation_status"].values():
        assert row == {
            "observed_spans": 0,
            "reported_error_spans": 0,
            "reported_ok_spans": 0,
            "unset_or_missing_status_spans": 0,
            "evidence_error_ordinals": [],
        }


def jsonl(*batches):
    return b"\n".join(json.dumps(batch).encode() for batch in batches) + b"\n"


def test_jsonl_explicit_batches_global_hierarchy_and_order(tmp_path):
    first = bundle(
        span(1, "invoke_agent", code=2), span(2, parent=1, args={"stringValue": SECRET})
    )
    second = bundle(
        span(3, parent=1, args={"stringValue": SECRET}),
        span(
            4,
            "chat",
            parent=1,
            kind=3,
            input_={"intValue": "3"},
            output={"intValue": "1"},
        ),
    )
    raw = jsonl(first) + b"\r\n  \n" + jsonl(second)
    merged = {"resourceSpans": first["resourceSpans"] + second["resourceSpans"]}
    result = diag.diagnose(raw, format="jsonl")
    assert result == diag.diagnose(json.dumps(merged).encode())
    assert result["scope"]["missing_parent_count"] == 0
    assert result["tool_calls"]["tools"][0]["repeated_argument_spans"] == 1
    assert result["operation_status"]["agent_spans"]["evidence_error_ordinals"] == [1]
    assert SECRET not in json.dumps(result)
    assert diag.diagnose(raw)["status"] == "BLOCKED"
    trace = tmp_path / "native-like.jsonl"
    trace.write_bytes(raw)
    report = tmp_path / "out.json"
    assert check_cli(trace, report, "--format", "jsonl", "--summary").returncode == 0
    assert json.loads(report.read_text()) == result


def test_jsonl_bad_line_duplicate_and_mixed_signal_block_entire_file():
    first = bundle(span(1))
    for raw, reason in (
        (jsonl(first, first), "DUPLICATE_SPAN_ID"),
        (jsonl(first) + b"broken PRIVATE\n", "INVALID_JSON"),
        (jsonl(first, {"resourceMetrics": []}), "INVALID_OTLP_SHAPE"),
        (jsonl(first, {"resourceSpans": [], "resourceLogs": []}), "INVALID_OTLP_SHAPE"),
        (b"\n \n", "NO_SPANS"),
    ):
        report = diag.diagnose(raw, format="jsonl")
        assert report["status"] == "BLOCKED"
        assert report["scope"]["span_count"] == 0
        assert report["reason"] == reason
        assert "PRIVATE" not in json.dumps(report)


def test_jsonl_shared_limits(monkeypatch):
    first, second = bundle(span(1)), bundle(span(2))
    raw = jsonl(first, second)
    with monkeypatch.context() as m:
        m.setattr(diag, "MAX_LINES", 1)
        assert diag.diagnose(raw, format="jsonl")["reason"] == "MAX_LINES_EXCEEDED"
        assert diag.diagnose(b"\n\n", format="jsonl")["reason"] == "MAX_LINES_EXCEEDED"
    with monkeypatch.context() as m:
        m.setattr(diag, "MAX_NODES", diag.decode(json.dumps(first).encode())[1])
        assert diag.diagnose(raw, format="jsonl")["reason"] == "MAX_NODES_EXCEEDED"
    with monkeypatch.context() as m:
        m.setattr(diag, "MAX_BYTES", len(raw) - 1)
        assert diag.diagnose(raw, format="jsonl")["reason"] == "FILE_TOO_LARGE"
    with monkeypatch.context() as m:
        m.setattr(diag, "MAX_SPANS", 1)
        assert diag.diagnose(raw, format="jsonl")["reason"] == "MAX_SPANS_EXCEEDED"
