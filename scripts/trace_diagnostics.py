"""Private, offline diagnostic of one OpenTelemetry OTLP/JSON or JSONL trace export.

This is telemetry analysis, not an agent test, permission check or release gate.
No model/provider calls, uploads, raw content or business-policy interpretation.
Reference: https://opentelemetry.io/docs/specs/otlp/
https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/
https://opentelemetry.io/docs/specs/otel/protocol/file-exporter/
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import sys

MAX_BYTES = 8 * 1024 * 1024
MAX_SPANS = 10_000
MAX_LINES = 10_000
MAX_DEPTH = 32
MAX_NODES = 500_000
MAX_CONTAINER = 20_000
MAX_ATTRIBUTES = 256
MAX_NAME_CHARS = 256
MAX_UINT64 = 2**64 - 1
MAX_INT64 = 2**63 - 1
SCHEMA = "agentprecheck.trace-diagnostics.v1"

MODEL_OPERATIONS = {"chat", "text_completion", "generate_content", "embeddings"}
AGENT_OPERATIONS = {"create_agent", "invoke_agent", "invoke_workflow"}
OTHER_SUPPORTED_OPERATIONS = {"retrieval"}
SUPPORTED_OPERATIONS = (
    MODEL_OPERATIONS | AGENT_OPERATIONS | OTHER_SUPPORTED_OPERATIONS | {"execute_tool"}
)

NOTES = [
    "One local OTLP/JSON or JSONL export; no agent execution, model calls or network access.",
    "Counts refer to recorded spans, not all actions or all deployed capabilities.",
    "Missing parent spans indicate incomplete hierarchy; a missing parent may be outside this export.",
    "Tool aliases are local to this export and must not be matched across exports; evidence numbers are one-based positions in flattened resourceSpans/scopeSpans/spans order.",
    "Tool repetitions count later recorded spans in the same trace; same call IDs and nested spans are suppressed. Matching argument encoding is only a heuristic, not proof of waste or a loop.",
    "OTel status OK describes the instrumented operation, not business-task success; unset is unknown.",
    "Agent, model and other operation statuses count recorded spans, including model wrappers and clients; repeated instrumentation is not deduplicated and errors are not distinct incident counts.",
    "Model totals include only explicit CLIENT model-operation spans; non-client wrappers are excluded. Nested model-client spans make aggregates ambiguous and totals unknown.",
    "Missing, invalid or ambiguous telemetry is unknown; token totals and latency sums apply only to the scoped recorded spans, not the full agent or monetary cost.",
    "Latency is the sum of recorded span durations, not wall-clock elapsed time.",
    "Coverage, permissions, safety and task completion require independent evidence and reviewed requirements; this report never authorizes release.",
]


class DiagnosticError(ValueError):
    """Fixed, safe reason code only; never embed arbitrary telemetry or paths."""


def need(condition, reason="INVALID_OTLP_SHAPE"):
    if not condition:
        raise DiagnosticError(reason)


def _object_pairs(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _parse_int(value):
    # Reject huge integer payloads without invoking expensive int conversions.
    need(len(value) <= 21, "INVALID_JSON_NUMBER")
    return int(value)


def _parse_float(value):
    need(len(value) <= 32, "INVALID_JSON_NUMBER")
    number = float(value)
    need(number == number and abs(number) != float("inf"), "INVALID_JSON_NUMBER")
    return number


def _reject_constant(_):
    raise DiagnosticError("INVALID_JSON_NUMBER")


def local_bytes(path):
    # Avoid reading device files, sockets and FIFOs. Non-blocking open protects
    # POSIX against replacement between stat/open; fstat checks the open file.
    need(not str(path).startswith(("//", "\\")), "REMOTE_PATH_UNSUPPORTED")
    fd = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0),
    )
    with os.fdopen(fd, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        need(stat.S_ISREG(metadata.st_mode), "NOT_REGULAR_FILE")
        need(metadata.st_size <= MAX_BYTES, "FILE_TOO_LARGE")
        raw = stream.read(MAX_BYTES + 1)
    need(len(raw) <= MAX_BYTES, "FILE_TOO_LARGE")
    return raw


def decode(raw, *, node_budget=MAX_NODES):
    need(len(raw) <= MAX_BYTES, "FILE_TOO_LARGE")
    # Count syntax depth before parsing. Unlike a regex, this walker respects
    # quoted braces and JSON escaping; the decoder validates actual syntax.
    depth = 0
    quote = False
    escaped = False
    for byte in raw:
        if quote:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quote = False
        elif byte == 34:
            quote = True
        elif byte in (91, 123):
            depth += 1
            need(depth <= MAX_DEPTH, "MAX_DEPTH_EXCEEDED")
        elif byte in (93, 125):
            depth -= 1
    try:
        document = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_object_pairs,
            parse_int=_parse_int,
            parse_float=_parse_float,
            parse_constant=_reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError) as exc:
        raise DiagnosticError("INVALID_JSON") from exc
    # Bound total values and individual containers, including ignored content.
    stack = [document]
    count = 0
    while stack:
        item = stack.pop()
        count += 1
        need(count <= node_budget, "MAX_NODES_EXCEEDED")
        if isinstance(item, dict):
            need(len(item) <= MAX_CONTAINER, "MAX_CONTAINER_EXCEEDED")
            stack.extend(item.values())
        elif isinstance(item, list):
            need(len(item) <= MAX_CONTAINER, "MAX_CONTAINER_EXCEEDED")
            stack.extend(item)
    return document, count


def decode_batches(raw, format):
    need(len(raw) <= MAX_BYTES, "FILE_TOO_LARGE")
    if format == "json":
        yield decode(raw, node_budget=MAX_NODES)[0]
        return
    need(format == "jsonl", "INVALID_FORMAT")
    # Count before splitting: do not allocate a huge list for a file of blank lines.
    line_count = raw.count(b"\n") + int(bool(raw) and not raw.endswith(b"\n"))
    need(line_count <= MAX_LINES, "MAX_LINES_EXCEEDED")
    budget = MAX_NODES
    start = 0
    while start < len(raw):
        end = raw.find(b"\n", start)
        if end == -1:
            end = len(raw)
        line = raw[start:end]
        start = end + 1
        if not line.strip(b" \t\r"):
            continue
        document, count = decode(line, node_budget=budget)
        budget -= count
        # OTLP file exporter traces must not mix in other signal types.
        need(
            isinstance(document, dict)
            and "resourceSpans" in document
            and "resourceMetrics" not in document
            and "resourceLogs" not in document,
            "INVALID_OTLP_SHAPE",
        )
        yield document


def list_field(obj, key, *, optional=False):
    need(isinstance(obj, dict))
    value = obj.get(key, [] if optional else None)
    need(isinstance(value, list))
    return value


def hex_id(value, size, *, parent=False):
    if parent and (value == "" or value is None):
        return None
    need(
        isinstance(value, str)
        and len(value) == size
        and re.fullmatch(r"[a-fA-F0-9]+", value)
        and value != "0" * size,
        "INVALID_SPAN_ID",
    )
    return value.lower()


def unsigned(value, max_value):
    # OTLP fixed64/int64 proto3 JSON normally strings, integer numbers accepted.
    if type(value) is int:
        result = value
    elif isinstance(value, str) and len(value) <= 20 and re.fullmatch(r"[0-9]+", value):
        result = int(value)
    else:
        return None
    return result if 0 <= result <= max_value else None


def extract_attributes(span):
    attributes = list_field(span, "attributes", optional=True)
    need(len(attributes) <= MAX_ATTRIBUTES, "MAX_ATTRIBUTES_EXCEEDED")
    result = {}
    for attr in attributes:
        need(isinstance(attr, dict))
        key, value = attr.get("key"), attr.get("value")
        need(isinstance(key, str) and key and isinstance(value, dict))
        need(key not in result, "DUPLICATE_ATTRIBUTE_KEY")
        # A protobuf AnyValue has one selected value. Empty is permitted,
        # but multiple alternatives are ambiguous.
        need(len(value) <= 1, "AMBIGUOUS_ATTRIBUTE_VALUE")
        result[key] = value
    return result


def string_attr(attributes, name):
    value = attributes.get(name, {}).get("stringValue")
    # Never emit names, even if they look harmless. Extremely long strings
    # are not treated as identifiable capabilities.
    if isinstance(value, str) and 0 < len(value) <= MAX_NAME_CHARS:
        return value
    return None


def valid_argument(value):
    """Recognize well-typed OTLP AnyValue without interpreting its content."""
    if not isinstance(value, dict) or len(value) != 1:
        return False
    key, item = next(iter(value.items()))
    if key in {"stringValue", "bytesValue"}:
        return isinstance(item, str)
    if key == "boolValue":
        return type(item) is bool
    if key == "intValue":
        if type(item) is int:
            return -MAX_INT64 - 1 <= item <= MAX_INT64
        return (
            isinstance(item, str)
            and len(item) <= 21
            and re.fullmatch(r"-?[0-9]+", item) is not None
            and -MAX_INT64 - 1 <= int(item) <= MAX_INT64
        )
    if key == "doubleValue":
        return type(item) in (float, int)
    if key not in {"arrayValue", "kvlistValue"} or not isinstance(item, dict):
        return False
    if set(item) - {"values"}:
        return False
    values = item.get("values", [])
    if not isinstance(values, list):
        return False
    if key == "arrayValue":
        return all(valid_argument(v) for v in values)
    keys = set()
    for pair in values:
        if (
            not isinstance(pair, dict)
            or set(pair) != {"key", "value"}
            or not isinstance(pair["key"], str)
            or pair["key"] in keys
            or not valid_argument(pair["value"])
        ):
            return False
        keys.add(pair["key"])
    return True


def token_attr(attributes, name):
    return unsigned(attributes.get(name, {}).get("intValue"), MAX_INT64)


def duration_ns(span):
    start = unsigned(span.get("startTimeUnixNano"), MAX_UINT64)
    end = unsigned(span.get("endTimeUnixNano"), MAX_UINT64)
    if start is None or end is None or start == 0 or end < start:
        return None
    return end - start


@dataclass(frozen=True)
class Span:
    index: int
    trace_id: str
    span_id: str
    parent_id: str | None
    operation: str | None
    kind: int
    status: int
    duration: int | None
    start: int | None
    tool_name: str | None
    tool_call_id: str | None
    argument_encoding: str | None
    input_tokens: int | None
    output_tokens: int | None


def parse_span(raw, index):
    need(isinstance(raw, dict))
    trace_id = hex_id(raw.get("traceId"), 32)
    span_id = hex_id(raw.get("spanId"), 16)
    parent_id = hex_id(raw.get("parentSpanId"), 16, parent=True)
    need(parent_id != span_id, "CYCLIC_SPAN_HIERARCHY")
    kind = raw.get("kind", 0)
    need(type(kind) is int and kind in range(6), "INVALID_SPAN_KIND")
    status = raw.get("status", {})
    need(isinstance(status, dict), "INVALID_SPAN_STATUS")
    status = status.get("code", 0)
    need(type(status) is int and status in range(3), "INVALID_SPAN_STATUS")
    attrs = extract_attributes(raw)
    operation = string_attr(attrs, "gen_ai.operation.name")
    tool_name = tool_call_id = encoding = None
    if operation == "execute_tool":
        tool_name = string_attr(attrs, "gen_ai.tool.name")
        tool_call_id = string_attr(attrs, "gen_ai.tool.call.id")
        argument = attrs.get("gen_ai.tool.call.arguments")
        if valid_argument(argument):
            # Compare exact typed encoding only, in memory. Never serialize it
            # or a hash of it to report. Opt-in OTel attributes may be missing.
            encoding = json.dumps(
                argument,
                sort_keys=True,
                ensure_ascii=True,
                separators=(",", ":"),
                allow_nan=False,
            )
    return Span(
        index,
        trace_id,
        span_id,
        parent_id,
        operation,
        kind,
        status,
        duration_ns(raw),
        unsigned(raw.get("startTimeUnixNano"), MAX_UINT64),
        tool_name,
        tool_call_id,
        encoding,
        token_attr(attrs, "gen_ai.usage.input_tokens"),
        token_attr(attrs, "gen_ai.usage.output_tokens"),
    )


def flatten(documents):
    spans = []
    by_id = {}
    resource_count = scope_count = 0
    for document in documents:
        for resource in list_field(document, "resourceSpans"):
            resource_count += 1
            need(resource_count <= MAX_CONTAINER, "MAX_CONTAINER_EXCEEDED")
            for scope in list_field(resource, "scopeSpans"):
                scope_count += 1
                need(scope_count <= MAX_CONTAINER, "MAX_CONTAINER_EXCEEDED")
                for raw in list_field(scope, "spans"):
                    need(len(spans) < MAX_SPANS, "MAX_SPANS_EXCEEDED")
                    span = parse_span(raw, len(spans) + 1)
                    key = (span.trace_id, span.span_id)
                    need(key not in by_id, "DUPLICATE_SPAN_ID")
                    by_id[key] = span
                    spans.append(span)
    need(spans, "NO_SPANS")
    # Check cycles efficiently using completed ancestor walks. Missing parents
    # are legal in partial exports, reported rather than silently considered roots.
    visited = set()
    missing = 0
    for span in spans:
        if span.parent_id and (span.trace_id, span.parent_id) not in by_id:
            missing += 1
        active = set()
        current = span
        while current is not None:
            key = (current.trace_id, current.span_id)
            need(key not in active, "CYCLIC_SPAN_HIERARCHY")
            if key in visited:
                break
            active.add(key)
            current = by_id.get((current.trace_id, current.parent_id))
        visited.update(active)
    return spans, by_id, missing


def latency(spans, *, ambiguous=False):
    values = [span.duration for span in spans if span.duration is not None]
    return {
        "recorded_spans": len(values),
        "missing_spans": len(spans) - len(values),
        "total_ns": sum(values)
        if spans and len(values) == len(spans) and not ambiguous
        else None,
        "min_ns": min(values, default=None),
        "max_ns": max(values, default=None),
    }


def tokens(spans, field, *, ambiguous=False):
    values = [
        getattr(span, field) for span in spans if getattr(span, field) is not None
    ]
    return {
        "recorded_spans": len(values),
        "missing_spans": len(spans) - len(values),
        "total": sum(values)
        if spans and len(values) == len(spans) and not ambiguous
        else None,
    }


def status_counts(spans):
    counts = Counter(span.status for span in spans)
    return {
        "reported_error_spans": counts[2],
        "reported_ok_spans": counts[1],
        "unset_or_missing_status_spans": counts[0],
    }


def operation_status(spans):
    result = {}
    for key, operations in (
        ("agent_spans", AGENT_OPERATIONS),
        ("model_spans", MODEL_OPERATIONS),
        ("other_supported_spans", OTHER_SUPPORTED_OPERATIONS),
    ):
        group = [span for span in spans if span.operation in operations]
        result[key] = {
            "observed_spans": len(group),
            **status_counts(group),
            "evidence_error_ordinals": [s.index for s in group if s.status == 2],
        }
    return result


def ancestor_contains(spans, by_id, candidate_keys):
    # Walk each parent edge at most once using a memo. This also handles parent
    # spans in a different resource/scope and valid partial trees.
    memo = {}
    result = {}
    for span in spans:
        chain = []
        current = span
        while current is not None:
            key = (current.trace_id, current.span_id)
            if key in memo:
                ancestor = memo[key]
                break
            parent = (current.trace_id, current.parent_id)
            chain.append(key)
            if parent in candidate_keys:
                ancestor = True
                break
            current = by_id.get(parent)
        else:
            ancestor = False
        for key in chain:
            memo[key] = ancestor
        result[(span.trace_id, span.span_id)] = ancestor
    return result


def tool_inventory(spans, by_id):
    tools = [span for span in spans if span.operation == "execute_tool"]
    known = [span for span in tools if span.tool_name is not None]
    groups = defaultdict(list)
    for span in known:
        groups[span.tool_name].append(span)
    keys = {(span.trace_id, span.span_id) for span in tools}
    nested = ancestor_contains(tools, by_id, keys)
    rows = []
    for index, name in enumerate(sorted(groups), 1):
        group = groups[name]
        seen_ids = set()
        seen_names = set()
        seen_args = set()
        repeated_name = repeated_args = 0
        # Evidence refers to input order. For repetition chronology use explicit
        # start time then input index, still only a heuristic when times missing.
        for span in sorted(
            group, key=lambda x: (x.start is None, x.start or 0, x.index)
        ):
            if nested[(span.trace_id, span.span_id)]:
                continue
            call = (span.trace_id, span.tool_call_id)
            if span.tool_call_id and call in seen_ids:
                continue
            if span.tool_call_id:
                seen_ids.add(call)
            if span.trace_id in seen_names:
                repeated_name += 1
            seen_names.add(span.trace_id)
            if span.argument_encoding is not None:
                arg_key = (span.trace_id, span.argument_encoding)
                if arg_key in seen_args:
                    repeated_args += 1
                seen_args.add(arg_key)
        rows.append(
            {
                "tool_alias": f"tool-{index:03d}",
                "observed_spans": len(group),
                **status_counts(group),
                "repeated_name_spans": repeated_name,
                "repeated_argument_spans": repeated_args,
                "argument_comparable_spans": sum(
                    s.argument_encoding is not None for s in group
                ),
                "evidence": [s.index for s in group],
                "latency": latency(
                    group, ambiguous=any(nested[(s.trace_id, s.span_id)] for s in group)
                ),
            }
        )
    return {
        "observed_spans": len(tools),
        "known_name_spans": len(known),
        "unknown_name_spans": len(tools) - len(known),
        **status_counts(tools),
        "tools": rows,
    }


def report_template():
    return {
        "schema_version": SCHEMA,
        "status": "BLOCKED",
        "release_authorized": False,
        "scope": {
            "trace_count": 0,
            "span_count": 0,
            "genai_span_count": 0,
            "missing_parent_count": 0,
        },
        "coverage": {
            key: "UNKNOWN"
            for key in (
                "declared_tools",
                "task_completion",
                "safety",
                "permissions",
                "untested_capabilities",
            )
        },
        "tool_calls": tool_inventory([], {}),
        "operation_status": operation_status([]),
        "model_calls": {
            "observed_client_spans": 0,
            "excluded_nonclient_model_spans": 0,
            "latency": latency([]),
            "input_tokens": tokens([], "input_tokens"),
            "output_tokens": tokens([], "output_tokens"),
        },
        "notes": list(NOTES),
        "reason": None,
    }


def diagnose(raw, *, format="json"):
    result = report_template()
    try:
        spans, by_id, missing = flatten(decode_batches(raw, format))
        supported = [span for span in spans if span.operation in SUPPORTED_OPERATIONS]
        need(supported, "NO_SUPPORTED_GENAI_SPANS")
        model = [span for span in supported if span.operation in MODEL_OPERATIONS]
        clients = [span for span in model if span.kind == 3]  # SPAN_KIND_CLIENT
        keys = {(span.trace_id, span.span_id) for span in clients}
        ambiguous = any(ancestor_contains(clients, by_id, keys).values())
        result["status"] = "DIAGNOSTIC_ONLY"
        result["scope"] = {
            "trace_count": len({span.trace_id for span in spans}),
            "span_count": len(spans),
            "genai_span_count": len(supported),
            "missing_parent_count": missing,
        }
        result["tool_calls"] = tool_inventory(supported, by_id)
        result["operation_status"] = operation_status(supported)
        result["model_calls"] = {
            "observed_client_spans": len(clients),
            "excluded_nonclient_model_spans": len(model) - len(clients),
            "latency": latency(clients, ambiguous=ambiguous),
            "input_tokens": tokens(clients, "input_tokens", ambiguous=ambiguous),
            "output_tokens": tokens(clients, "output_tokens", ambiguous=ambiguous),
        }
        if ambiguous:
            result["notes"].append(
                "Detected nested model CLIENT spans; token and latency totals withheld."
            )
    except DiagnosticError as exc:
        result = report_template()
        result["reason"] = str(exc)
    return result


def write_report(path, report):
    need(not str(path).startswith(("//", "\\")), "REMOTE_PATH_UNSUPPORTED")
    raw = (
        json.dumps(report, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False)
        + "\n"
    ).encode("utf-8")
    # Atomic exclusive creation; no overwrite, private mode on POSIX.
    fd = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600
    )
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)


def print_summary(report):
    if report["status"] == "BLOCKED":
        print(f"BLOCKED: {report['reason']}; no agent qualification.", file=sys.stderr)
        return
    scope = report["scope"]
    calls = report["tool_calls"]
    models = report["model_calls"]
    print(
        f"DIAGNOSTIC ONLY: {scope['trace_count']} trace(s), {scope['span_count']} recorded spans."
    )
    print(
        f"Tool spans: {calls['observed_spans']}; reported errors: {calls['reported_error_spans']}; "
        f"status unknown: {calls['unset_or_missing_status_spans']}."
    )
    for row in calls["tools"]:
        print(
            f"  {row['tool_alias']}: {row['observed_spans']} spans, "
            f"{row['reported_error_spans']} errors, {row['repeated_argument_spans']} repeated argument encodings."
        )
    for label, key in (
        ("Agent", "agent_spans"),
        ("Model", "model_spans"),
        ("Other supported", "other_supported_spans"),
    ):
        row = report["operation_status"][key]
        print(
            f"{label} operation spans: {row['observed_spans']}; reported errors: {row['reported_error_spans']}; status unknown: {row['unset_or_missing_status_spans']}."
        )
    for field in ("input_tokens", "output_tokens"):
        metric = models[field]
        print(
            f"Model {field}: {metric['total'] if metric['total'] is not None else 'UNKNOWN'} "
            f"({metric['recorded_spans']}/{models['observed_client_spans']} client spans recorded)."
        )
    print("Task completion, permissions and safety UNKNOWN. Release not authorized.")


class SafeParser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "BLOCKED: invalid command arguments. Use --help.\n")


def main(argv=None):
    parser = SafeParser(description=__doc__)
    parser.add_argument(
        "--trace", type=Path, required=True, help="Local OTLP/JSON or JSONL export"
    )
    parser.add_argument(
        "--format",
        choices=("json", "jsonl"),
        default="json",
        help="Explicit input format (default: json)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        required=True,
        help="Fresh local output JSON; never overwritten",
    )
    parser.add_argument(
        "--summary", action="store_true", help="Print privacy-minimized summary"
    )
    args = parser.parse_args(argv)
    try:
        report = diagnose(local_bytes(args.trace), format=args.format)
    except (DiagnosticError, OSError) as exc:
        report = report_template()
        report["reason"] = (
            str(exc) if isinstance(exc, DiagnosticError) else "INPUT_UNAVAILABLE"
        )
    try:
        write_report(args.report, report)
    except (DiagnosticError, OSError):
        print("BLOCKED: unable to create fresh report.", file=sys.stderr)
        return 2
    if args.summary or report["status"] == "BLOCKED":
        print_summary(report)
    return 0 if report["status"] == "DIAGNOSTIC_ONLY" else 2


if __name__ == "__main__":
    sys.exit(main())
