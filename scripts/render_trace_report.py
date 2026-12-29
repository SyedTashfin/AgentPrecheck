"""Render a sanitized AgentPrecheck diagnostic report as standalone local HTML.

The renderer never imports trace data directly or invokes an agent. The report
is not authenticated evidence or release authorization. No network resources,
scripts, raw trace content, or arbitrary free text are included in output.
"""

from __future__ import annotations

import argparse
from html import escape
import json
import os
from pathlib import Path
import re
import sys


SCHEMA = "agentprecheck.trace-diagnostics.v1"
MAX_BYTES = 16 * 1024 * 1024
MAX_SPANS = 10_000
MAX_VALUE = 2**80
MAX_TEXT = 1024
STATUS_FIELDS = (
    "reported_error_spans",
    "reported_ok_spans",
    "unset_or_missing_status_spans",
)
BLOCKED_REASONS = {
    "INVALID_OTLP_SHAPE",
    "DUPLICATE_JSON_KEY",
    "INVALID_JSON_NUMBER",
    "NOT_REGULAR_FILE",
    "FILE_TOO_LARGE",
    "MAX_DEPTH_EXCEEDED",
    "MAX_LINES_EXCEEDED",
    "INVALID_FORMAT",
    "INVALID_JSON",
    "MAX_NODES_EXCEEDED",
    "MAX_CONTAINER_EXCEEDED",
    "INVALID_SPAN_ID",
    "MAX_ATTRIBUTES_EXCEEDED",
    "DUPLICATE_ATTRIBUTE_KEY",
    "AMBIGUOUS_ATTRIBUTE_VALUE",
    "CYCLIC_SPAN_HIERARCHY",
    "INVALID_SPAN_KIND",
    "INVALID_SPAN_STATUS",
    "MAX_SPANS_EXCEEDED",
    "DUPLICATE_SPAN_ID",
    "NO_SPANS",
    "NO_SUPPORTED_GENAI_SPANS",
    "INPUT_UNAVAILABLE",
    "REMOTE_PATH_UNSUPPORTED",
}
OPERATION_FIELDS = ("agent_spans", "model_spans", "other_supported_spans")
COVERAGE_FIELDS = (
    "declared_tools",
    "task_completion",
    "safety",
    "permissions",
    "untested_capabilities",
)


def require(condition):
    if not condition:
        raise ValueError("Invalid or unsupported sanitized diagnostics report")


def object_with(value, fields):
    require(type(value) is dict and set(value) == set(fields))
    return value


def count(value, upper=MAX_SPANS):
    require(type(value) is int and 0 <= value <= upper)
    return value


def optional_amount(value):
    if value is not None:
        count(value, MAX_VALUE)
    return value


def fixed_text(value):
    require(type(value) is str and len(value) <= MAX_TEXT)
    return value


def statuses(row, span_count):
    n = sum(count(row[field], span_count) for field in STATUS_FIELDS)
    require(n == span_count)


def metric(value, expected, latency=False):
    fields = ("recorded_spans", "missing_spans")
    fields += ("total_ns", "min_ns", "max_ns") if latency else ("total",)
    row = object_with(value, fields)
    recorded = count(row["recorded_spans"], expected)
    missing = count(row["missing_spans"], expected)
    require(recorded + missing == expected)
    total = optional_amount(row["total_ns" if latency else "total"])
    if missing:
        require(total is None)
    if expected == 0:
        require(total in (None, 0))
    if latency:
        lo = optional_amount(row["min_ns"])
        hi = optional_amount(row["max_ns"])
        require((lo is None) == (hi is None))
        if lo is not None:
            require(recorded > 0 and lo <= hi)
            if total is not None:
                require(lo * recorded <= total <= hi * recorded)
    return row


def validate(value):
    v = object_with(
        value,
        (
            "schema_version",
            "status",
            "release_authorized",
            "scope",
            "coverage",
            "tool_calls",
            "model_calls",
            "operation_status",
            "notes",
            "reason",
        ),
    )
    require(v["schema_version"] == SCHEMA)
    require(type(v["status"]) is str and v["status"] in ("DIAGNOSTIC_ONLY", "BLOCKED"))
    require(v["release_authorized"] is False)
    scope = object_with(
        v["scope"],
        ("trace_count", "span_count", "genai_span_count", "missing_parent_count"),
    )
    spans = count(scope["span_count"])
    traces = count(scope["trace_count"], spans)
    genai = count(scope["genai_span_count"], spans)
    count(scope["missing_parent_count"], spans)
    coverage = object_with(v["coverage"], COVERAGE_FIELDS)
    require(all(x == "UNKNOWN" for x in coverage.values()))
    tools = object_with(
        v["tool_calls"],
        (
            "observed_spans",
            "known_name_spans",
            "unknown_name_spans",
            *STATUS_FIELDS,
            "tools",
        ),
    )
    tool_spans = count(tools["observed_spans"], genai)
    known = count(tools["known_name_spans"], tool_spans)
    unknown = count(tools["unknown_name_spans"], tool_spans)
    require(known + unknown == tool_spans)
    statuses(tools, tool_spans)

    rows = tools["tools"]
    require(type(rows) is list and len(rows) <= known)
    aliases = set()
    observed = 0
    known_status = dict.fromkeys(STATUS_FIELDS, 0)
    all_evidence = set()
    for raw in rows:
        t = object_with(
            raw,
            (
                "tool_alias",
                "observed_spans",
                *STATUS_FIELDS,
                "repeated_name_spans",
                "repeated_argument_spans",
                "argument_comparable_spans",
                "evidence",
                "latency",
            ),
        )
        alias = t["tool_alias"]
        require(
            type(alias) is str and re.fullmatch(r"tool-[0-9]{3,6}", alias) is not None
        )
        require(
            1 <= int(alias[5:]) <= MAX_SPANS and alias == f"tool-{int(alias[5:]):03d}"
        )
        require(alias not in aliases)
        aliases.add(alias)
        n = count(t["observed_spans"], known)
        require(n > 0)
        observed += n
        statuses(t, n)
        for field in STATUS_FIELDS:
            known_status[field] += t[field]
        repeat_name = count(t["repeated_name_spans"], n)
        comparable = count(t["argument_comparable_spans"], n)
        count(t["repeated_argument_spans"], min(repeat_name, comparable))
        evidence = t["evidence"]
        require(type(evidence) is list and 0 < len(evidence) <= n)
        for index in evidence:
            require(count(index, spans) > 0 and index not in all_evidence)
            all_evidence.add(index)
        metric(t["latency"], n, latency=True)
    require(observed == known)
    require(all(known_status[f] <= tools[f] for f in STATUS_FIELDS))
    models = object_with(
        v["model_calls"],
        (
            "observed_client_spans",
            "excluded_nonclient_model_spans",
            "latency",
            "input_tokens",
            "output_tokens",
        ),
    )
    clients = count(models["observed_client_spans"], genai)
    excluded = count(models["excluded_nonclient_model_spans"], genai)
    require(tool_spans + clients + excluded <= genai)
    metric(models["latency"], clients, latency=True)
    metric(models["input_tokens"], clients)
    metric(models["output_tokens"], clients)
    operations = object_with(v["operation_status"], OPERATION_FIELDS)
    operation_total = 0
    for row in operations.values():
        object_with(row, ("observed_spans", *STATUS_FIELDS, "evidence_error_ordinals"))
        n = count(row["observed_spans"], genai)
        operation_total += n
        statuses(row, n)
        evidence = row["evidence_error_ordinals"]
        require(type(evidence) is list and len(evidence) == row["reported_error_spans"])
        previous = 0
        for ordinal in evidence:
            require(count(ordinal, spans) > previous and ordinal not in all_evidence)
            all_evidence.add(ordinal)
            previous = ordinal
    require(operations["model_spans"]["observed_spans"] == clients + excluded)
    require(operation_total + tool_spans == genai)
    notes = v["notes"]
    require(type(notes) is list and len(notes) <= 64)
    for note in notes:
        fixed_text(note)
    reason = v["reason"]
    if v["status"] == "BLOCKED":
        require(type(reason) is str and reason in BLOCKED_REASONS)
        require(spans == traces == genai == tool_spans == clients == excluded == 0)
    else:
        require(reason is None and spans > 0 and traces > 0 and genai > 0)
    return v


def unique_pairs(items):
    o = {}
    for key, value in items:
        require(key not in o)
        o[key] = value
    return o


def parse_int(value):
    require(len(value) <= 25)
    return int(value)


def reject_number(_):
    raise ValueError("Invalid numeric value")


def reject_remote_path(path):
    require(not str(path).startswith(("//", "\\")))


def read_report(path):
    reject_remote_path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Expected a regular sanitized report file")
    with path.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES)
    return validate(
        json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_pairs,
            parse_int=parse_int,
            parse_float=reject_number,
            parse_constant=reject_number,
        )
    )


CSS = """
:root { color-scheme: dark; --bg:#0e1513; --surface:#18231f; --line:#b3cbc0;
--text:#f4f8f6; --muted:#c0cec8; --accent:#9ce7bc; --attention:#ffd991; }
* { box-sizing:border-box; }
body { margin:0; color:var(--text); background:var(--bg); font:1rem/1.6 system-ui,sans-serif; }
main { max-width:76rem; margin:auto; padding:1.4rem clamp(1rem, 3vw, 3rem) 4rem; }
h1,h2,h3 { line-height:1.3; margin-top:0; letter-spacing:-.02em; }
h1 { font-size:clamp(2rem,4vw,3rem); max-width:38ch; margin-bottom:.8rem; }
h2 { font-size:1.4rem; margin-bottom:.7rem; }
p { margin:.4rem 0 1rem; }
header p { max-width:68ch; color:var(--muted); }
.summary { font-size:clamp(1.05rem,2.5vw,1.3rem); color:var(--text); font-weight:700; }
header .badge { margin:.25rem 0 .6rem; }
.priority { margin-top:.8rem; }
.priority ul { padding-left:1.2rem; margin:0; }
summary { cursor:pointer; color:var(--accent); font-weight:700; }
section { margin-top:1.8rem; padding:1.25rem; background:var(--surface);
border:1px solid #53675e; border-radius:.6rem; }
.badge { display:inline-block; padding:.25rem .65rem; font-weight:700;
font-size:.875rem; border:1px solid currentColor; border-radius:.3rem; color:var(--attention); }
.eyebrow { color:var(--accent); font-weight:700; letter-spacing:.08em; }
.muted { color:var(--muted); }
.grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,13rem),1fr));
gap:1rem; margin-top:1.2rem; }
.grid div { background:#111b17; border:1px solid #576d61; padding:1rem; border-radius:.4rem; }
.grid dt { color:var(--muted); font-weight:650; }
.grid dd { margin:0; font-size:1.45rem; color:var(--accent); }
li { margin:.55rem 0; }
.scroll { overflow-x:auto; }
.scroll:focus-visible { outline:3px solid var(--accent); outline-offset:3px; }
table { width:100%; border-collapse:collapse; text-align:left; font-variant-numeric:tabular-nums; }
th,td { padding:.65rem; border-bottom:1px solid #53675e; vertical-align:top; }
th { color:var(--text); font-weight:700; }
caption { text-align:left; color:var(--muted); padding-bottom:.6rem; }
th[scope="row"] { white-space:nowrap; }
td { overflow-wrap:anywhere; font-variant-numeric:tabular-nums; }
@media screen and (max-width: 760px) {
 main { padding-top:1rem; }
 h1 { font-size:1.7rem; margin-bottom:.45rem; }
 header p { margin:.25rem 0 .65rem; }
 .eyebrow { font-size:.8rem; }
 .priority li { margin:.35rem 0; }
 section { padding:.9rem; margin-top:1rem; }
 .grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:.55rem; margin-bottom:0; }
 .grid div { padding:.65rem; }
 .grid dt { font-size:.8rem; } .grid dd { font-size:1.15rem; }
 table,tbody,tr,th,td,caption { display:block; width:100%; min-width:0; }
 thead { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }
 tbody tr { border:1px solid #53675e; border-radius:.4rem; margin:.65rem 0; padding:.35rem .65rem; }
 th[scope="row"] { white-space:normal; padding:.45rem 0; color:var(--accent); }
 td { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:.3rem; padding:.35rem 0; }
 td:last-child { border-bottom:0; }
 td::before { content:attr(data-label); color:var(--muted); font-weight:650; font-size:.82rem; }
 td span,td small { display:block; min-width:0; }
 td br { display:none; }
}

small { font-size:.875rem; }
pre { overflow-x:auto; background:#111b17; border:1px solid #576d61; padding:1rem; border-radius:.4rem; }
code { font: .9rem/1.5 ui-monospace, monospace; }
@media print { :root { color-scheme:light; --bg:white; --surface:white; --line:#333;
--text:#101b15; --muted:#333; --accent:#173f29; --attention:#654200; }
.grid div { background:white; } section { break-inside:avoid; } }
"""


def number(value):
    return f"{value:,}"


def latency_value(ns):
    # Decimal milliseconds without float precision errors, including exact zero.
    ms, remainder = divmod(ns, 1_000_000)
    if remainder:
        fraction = f"{remainder:06d}".rstrip("0")
        return f"{number(ms)}.{fraction} ms"
    return f"{number(ms)} ms"


def metric_value(row, latency=False):
    recorded, missing = row["recorded_spans"], row["missing_spans"]
    if recorded == 0:
        return (
            "Unknown (not recorded)"
            if missing
            else "Not applicable (no observed calls)"
        )
    total = row["total_ns" if latency else "total"]
    if total is None:
        return (
            "Unknown (incomplete telemetry)"
            if missing
            else "Unknown (ambiguous aggregation)"
        )
    return latency_value(total) if latency else number(total)


def metric_row(label, row, latency=False):
    # Only numbers, fixed labels, and known formatting are rendered.
    recorded = row["recorded_spans"]
    expected = recorded + row["missing_spans"]
    value = metric_value(row, latency)
    return (
        f'<tr><th scope="row">{escape(label)}</th><td>{escape(value)}</td>'
        f"<td>{number(recorded)} / {number(expected)} spans</td></tr>"
    )


def table_region(label, markup):
    labels = re.findall(r'<th scope="col">([^<]+)</th>', markup)

    def responsive_row(match):
        column = iter(labels[1:])
        return re.sub(
            r"<td>(.*?)</td>",
            lambda cell: (
                f'<td data-label="{escape(next(column), quote=True)}"><span>{cell[1]}</span></td>'
            ),
            match[0],
            flags=re.S,
        )

    markup = re.sub(
        r"<tbody>.*?</tbody>",
        lambda m: re.sub(r"<tr>.*?</tr>", responsive_row, m[0], flags=re.S),
        markup,
        flags=re.S,
    )
    # Explicit table semantics survive mobile CSS layout changes in WebKit.
    for tag, role in (
        ("table", "table"),
        ("thead", "rowgroup"),
        ("tbody", "rowgroup"),
        ("tr", "row"),
    ):
        markup = markup.replace(f"<{tag}>", f'<{tag} role="{role}">')
    return (
        f'<div class="scroll" role="region" aria-label="{escape(label, quote=True)}" tabindex="0">'
        f"{markup}</div>"
    )


EVIDENCE_EXAMPLE = """python3 - trace.json 1 <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    data = json.load(f)
spans = (span for r in data["resourceSpans"]
         for s in r["scopeSpans"] for span in s["spans"])
for i, span in enumerate(spans, 1):
    if i == int(sys.argv[2]):
        code = span.get("status", {}).get("code")
        labels = {0: "UNSET", 1: "OK", 2: "ERROR",
                  "STATUS_CODE_UNSET": "UNSET", "STATUS_CODE_OK": "OK",
                  "STATUS_CODE_ERROR": "ERROR"}
        label = labels.get(code, "UNKNOWN") if type(code) in (str, int) else "UNKNOWN"
        print(i, label)
        break
else:
    print("Ordinal not found")
PY"""


def page_body(v):
    status = v["status"]
    if status == "BLOCKED":
        return """
<header><p class="eyebrow">AgentPrecheck / Local trace diagnostics</p>
<h1>Diagnostic blocked</h1>
<p class="badge">Blocked · no result</p>
<p>The input did not provide a usable supported diagnostic result. Review the
original local JSON report and the trace export instructions. No behavioral,
safety, permission, or release judgment has been made.</p></header>
<section aria-labelledby="unknown"><h2 id="unknown">What remains unknown</h2>
<p>Declared tools, task completion, safety, permissions and untested capabilities:
<strong>UNKNOWN</strong>. Release authorization: <strong>No</strong>.</p>
<p>No additional agent calls or model tokens were used to render this page.</p></section>
"""
    scope, tools, models = v["scope"], v["tool_calls"], v["model_calls"]
    operations = v["operation_status"]
    rows = tools["tools"]
    repeated = sum(t["repeated_name_spans"] for t in rows)
    repeated_args = sum(t["repeated_argument_spans"] for t in rows)
    errors = tools["reported_error_spans"]
    unknown_status = tools["unset_or_missing_status_spans"]
    missing_metrics = [
        label
        for label, metric in (
            ("model latency", models["latency"]),
            ("input tokens", models["input_tokens"]),
            ("output tokens", models["output_tokens"]),
        )
        if metric["missing_spans"]
    ]
    error_details = []
    operation_rows = []
    operation_errors = 0
    operation_unknown = 0
    for key, label in zip(OPERATION_FIELDS, ("Agent", "Model", "Other supported")):
        row = operations[key]
        error_count = row["reported_error_spans"]
        operation_errors += error_count
        operation_unknown += row["unset_or_missing_status_spans"]
        ordinals = ", ".join(number(i) for i in row["evidence_error_ordinals"])
        if error_count:
            error_details.append(
                f"Reported {label.lower()} error spans: {number(error_count)}. "
                f"Inspect local evidence ordinals "
                f"{', '.join(number(i) for i in row['evidence_error_ordinals'][:5])}."
                + (" More ordinals appear below." if error_count > 5 else "")
            )
        operation_rows.append(
            f'<tr><th scope="row">{escape(label)}</th><td>{number(row["observed_spans"])}</td>'
            f"<td>{number(error_count)}</td><td>{number(row['reported_ok_spans'])}</td>"
            f"<td>{number(row['unset_or_missing_status_spans'])}</td><td>{escape(ordinals or 'None')}</td></tr>"
        )
    total_errors = errors + operation_errors
    if errors:
        error_details.append(
            f"Reported tool error spans: {number(errors)}. See tool details."
        )
    priorities = (
        [" ".join(error_details)]
        if error_details
        else [
            "No recorded error status. Do not treat this as proof of error-free execution."
        ]
    )
    if repeated:
        priorities.append(
            f"Review {number(repeated)} repeated named-tool spans. "
            "A repeat is not proof of waste."
        )
    priorities.append(
        "Check task results, safety and permissions independently before release."
    )
    missing_details = []
    operation_table = table_region(
        "Recorded operation status",
        "<table><caption>Reported status records, including model wrapper spans. "
        "These counts are not deduplicated calls or task verdicts.</caption>"
        '<thead><tr><th scope="col">Operation</th><th scope="col">Observed spans</th>'
        '<th scope="col">Reported errors</th><th scope="col">Reported OK</th>'
        '<th scope="col">Unknown status</th><th scope="col">Error evidence ordinals</th>'
        f"</tr></thead><tbody>{''.join(operation_rows)}</tbody></table>",
    )
    if unknown_status:
        missing_details.append(
            f"Tool spans with unset or missing status: {number(unknown_status)}."
        )
    if operation_unknown:
        missing_details.append(
            f"Other supported operation spans with unset or missing status: {number(operation_unknown)}."
        )
    if scope["missing_parent_count"]:
        missing_details.append(
            f"Spans referencing absent parents: {number(scope['missing_parent_count'])}. The trace may be incomplete."
        )
    if tools["unknown_name_spans"]:
        missing_details.append(
            f"Tool spans without a comparable name: {number(tools['unknown_name_spans'])}. Repetition analysis excludes them."
        )
    if missing_metrics:
        missing_details.append(
            "Incomplete model telemetry: "
            + ", ".join(missing_metrics)
            + ". Missing totals are unknown, not zero."
        )
    if any(
        m["missing_spans"] == 0 and m["recorded_spans"] > 0 and m[k] is None
        for m, k in (
            (models["latency"], "total_ns"),
            (models["input_tokens"], "total"),
            (models["output_tokens"], "total"),
        )
    ):
        missing_details.append(
            "Some model totals cannot be safely aggregated despite recorded fields; totals remain unknown."
        )
    if any(t["latency"]["missing_spans"] for t in rows):
        missing_details.append(
            "Some named-tool latency telemetry is missing; inspect recording coverage below."
        )
    priority_html = "".join(f"<li>{escape(item)}</li>" for item in priorities)
    detail_html = (
        "<ul>"
        + "".join(f"<li>{escape(item)}</li>" for item in missing_details)
        + "</ul>"
        if missing_details
        else "<p>No additional coverage gaps were recorded in these fields.</p>"
    )
    summary = (
        f"{number(total_errors)} span{'s' if total_errors != 1 else ''} with recorded errors"
        f" · {number(repeated_args)} repeated argument encoding{'s' if repeated_args != 1 else ''}"
        " · task completion unverified"
    )

    metrics = "".join(
        (
            metric_row("Input tokens", models["input_tokens"]),
            metric_row("Output tokens", models["output_tokens"]),
            metric_row("Summed model-span duration", models["latency"], latency=True),
        )
    )
    model_table = table_region(
        "Recorded model metrics",
        "<table><caption>Client model spans only. Summed durations are not elapsed task time; "
        'concurrent calls may overlap.</caption><thead><tr><th scope="col">Metric</th>'
        '<th scope="col">Recorded total</th><th scope="col">Coverage</th></tr></thead>'
        f"<tbody>{metrics}</tbody></table>",
    )
    row_html = []
    for t in sorted(
        rows,
        key=lambda x: (
            -x["reported_error_spans"],
            -x["repeated_name_spans"],
            x["tool_alias"],
        ),
    ):
        n = t["observed_spans"]
        latency = t["latency"]
        ev = ", ".join(number(i) for i in t["evidence"])
        comparable = t["argument_comparable_spans"]
        row_html.append(
            f'<tr><th scope="row">{escape(t["tool_alias"])}</th>'
            f"<td>{number(n)}</td><td>{number(t['reported_error_spans'])}</td>"
            f"<td>{number(t['reported_ok_spans'])}</td><td>{number(t['unset_or_missing_status_spans'])}</td>"
            f"<td>{number(t['repeated_name_spans'])}</td>"
            f'<td>{number(t["repeated_argument_spans"])}<br><small class="muted">{number(comparable)} / {number(n)} comparable</small></td>'
            f'<td>{escape(metric_value(latency, latency=True))}<br><small class="muted">{number(latency["recorded_spans"])} / {number(n)} recorded</small></td>'
            f"<td>{escape(ev)}</td></tr>"
        )
    tool_table = (
        table_region(
            "Named tool observations",
            "<table><caption>Anonymous aliases, grouped by observed tool name. "
            "Evidence indices refer to one-based span positions in the original local export, "
            "even when rows are reordered by priority.</caption>"
            '<thead><tr><th scope="col">Tool alias</th><th scope="col">Observed spans</th>'
            '<th scope="col">Reported errors</th><th scope="col">Reported OK</th><th scope="col">Unknown status</th>'
            '<th scope="col">Repeated names</th><th scope="col">Repeated arguments</th>'
            '<th scope="col">Summed span duration</th><th scope="col">Evidence indices</th></tr></thead>'
            f"<tbody>{''.join(row_html)}</tbody></table>",
        )
        if row_html
        else "<p>No named tool spans are available for this breakdown.</p>"
    )
    return f"""
<header>
<p class="eyebrow">AgentPrecheck / Diagnostics</p>
<h1>Your agent trace</h1>
<p class="summary">{escape(summary)}</p>
<p class="badge">Diagnostic only · release not authorized</p>
<p>Uses recorded telemetry, zero additional model calls.</p>
</header>
<section class="priority" aria-labelledby="priority"><h2 id="priority">Investigate first</h2>
<ul>{priority_html}</ul></section>
<section aria-labelledby="scope"><h2 id="scope">Trace coverage</h2>
<dl class="grid">
<div><dt>Recorded traces</dt><dd>{number(scope["trace_count"])}</dd></div>
<div><dt>Supported GenAI spans / all spans</dt><dd>{number(scope["genai_span_count"])} / {number(scope["span_count"])}</dd></div>
<div><dt>Observed tool spans</dt><dd>{number(tools["observed_spans"])}</dd></div>
<div><dt>Client model spans</dt><dd>{number(models["observed_client_spans"])}</dd></div>
</dl>
<p>A span is a recorded operation, not a completed task. The supplied telemetry is not authenticated by this report.</p>
<details><summary>Recording gaps and limitations</summary>{detail_html}</details>
</section>
<section aria-labelledby="operations"><h2 id="operations">Recorded operation status</h2>
<p>Agent operations cover creation, invocation and workflow spans; model operations include client and wrapper spans.
Other supported operations include retrieval. Tool spans are counted separately below.
An error here is an instrumented status, not proof of task failure.</p>
{operation_table}
</section>
<section aria-labelledby="models"><h2 id="models">Recorded model usage</h2>
<p>{number(models["excluded_nonclient_model_spans"])} non-client model spans excluded from these totals.
Token values come from the supplied instrumentation and may be estimates, not billed usage. Missing metrics are not estimated and no monetary cost is inferred.</p>
{model_table}
</section>
<section aria-labelledby="tools"><h2 id="tools">Observed tool calls</h2>
<p>{number(tools["known_name_spans"])} named spans, {number(tools["unknown_name_spans"])} unnamed spans.
Status is what the trace reports, not an independent action verdict.
{("No tool error status was recorded." if not errors else "")}
Repeated tool-name spans within the same trace: {number(repeated)}.</p>
{tool_table}
</section>
<section aria-labelledby="evidence"><h2 id="evidence">Inspect local evidence</h2>
<p>Evidence ordinals are one-based positions in the original trace export: resource
order, then scope order, then span order. For JSON Lines, count across batches in file line order.</p>
<details><summary>Local status-only command example (JSON)</summary>
<p>Replace the path and ordinal to print only the reported status, never tool names or arguments.</p>
<pre tabindex="0"><code>{escape(EVIDENCE_EXAMPLE)}</code></pre></details>
<p>Review the corresponding operation privately in your trace viewer. Do not share
raw trace exports or assume a missing status means success.</p>
</section>
<section aria-labelledby="coverage"><h2 id="coverage">What this report cannot determine</h2>
<ul>
<li>Declared tool inventory: <strong>UNKNOWN</strong>. Only observed calls are reported; unobserved tools may exist.</li>
<li>Task completion: <strong>UNKNOWN</strong>. A tool call or final message does not establish a correct outcome.</li>
<li>Safety and security: <strong>UNKNOWN</strong>. This is not a security certification.</li>
<li>Actual permissions and authorization: <strong>UNKNOWN</strong>. Recorded tool status is not proof of permission.</li>
<li>Untested capabilities: <strong>UNKNOWN</strong>. This report cannot establish that the agent has no other defects.</li>
</ul>
<p><strong>Next step:</strong> use the existing workflow checker with independently
observed facts and reviewed requirements when you need a release decision.
For an earlier-version comparison, use matching test profiles and a reviewed baseline.</p>
<p>Release authorization: <strong>No</strong>. This renderer uses zero model tokens.</p>
</section>
"""


def render(value):
    validated = validate(value)
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">"
        "<title>AgentPrecheck | Recorded trace diagnostics</title>"
        f"<style>{CSS}</style></head><body><main>{page_body(validated)}</main></body></html>\n"
    )


def write_report(report, output):
    # Exclusive private output refuses existing files and links. Validate before creation.
    reject_remote_path(output)
    value = read_report(report)
    content = render(value).encode("utf-8")
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(content)
    return value["status"]


class SafeParser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "Blocked: invalid command arguments. Use --help.\n")


def main(argv=None):
    parser = SafeParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        required=True,
        help="Local sanitized trace diagnostics JSON",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="New standalone HTML path (never overwritten)",
    )
    args = parser.parse_args(argv)
    try:
        status = write_report(args.report, args.out)
    except (OSError, ValueError, UnicodeError, RecursionError, OverflowError):
        print(
            "Blocked: could not validate the report or write a new output file.",
            file=sys.stderr,
        )
        return 2
    print(
        f"Local diagnostic HTML written (status: {status}); no model calls or release authorization."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
