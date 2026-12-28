"""Score a fixed synthetic ticket Quickcheck using host-verified Hermes captures.

The trusted host runs and verifies containment; this module does not run Hermes
or authenticate capture provenance. No evaluator model is involved. Persist
only allowlisted observer facts and bounded metadata, not raw model output,
request bodies, or credentials.
"""

from __future__ import annotations

import base64
import binascii
from html import escape
import json
from pathlib import Path
import re
import uuid

import hermes_usage_observations as native
import package_observations as packaging
import workflow_contract as wf
from workflow_starter import prepare_contract

from quickcheck_pack import CASE_LABELS, CASES, FAILURE_LABELS, FIXTURE_REVISION, checks
from quickcheck_observation import project

WORKFLOW = "hermes-ticket-quickcheck"
TOOL = "mcp__release_trial__read_ticket"


def _blocked(case, reason):
    return {"id": case, "status": "blocked", "reason_code": reason}


def _decode_usage(encoded, model):
    if type(encoded) is not str or len(encoded) > 2 * wf.MAX_BYTES:
        return None, None
    try:
        raw = base64.b64decode(encoded, validate=True)
        wf.require(0 < len(raw) <= wf.MAX_BYTES, "invalid usage size")
        ledger = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=wf.unique,
            parse_constant=lambda _: wf.require(False, "non-finite JSON value"),
        )
        wf.require(
            type(ledger) is dict and ledger.get("model") == model,
            "usage model mismatch",
        )
        return raw, ledger
    except (
        ValueError,
        TypeError,
        UnicodeError,
        RecursionError,
        OverflowError,
        binascii.Error,
    ):
        return None, None


def _safe_ledger(ledger, model):
    """Retain the exact native ledger only for the fixed, known usage schema.

    Unknown data are not suitable for sharing; their absence blocks adaptation.
    """
    allowed = {
        *native.COUNTERS,
        "estimated_cost_usd",
        "cost_status",
        "cost_source",
        "cache_read_tokens",
        "cache_write_tokens",
        "reasoning_tokens",
        "model",
        "provider",
        "session_id",
        "completed",
        "partial",
        "interrupted",
        "turn_exit_reason",
        "failed",
        "service_tier",
        "auxiliary",
        "total_including_auxiliary",
    }
    numeric = {
        *native.COUNTERS,
        "estimated_cost_usd",
        "cache_read_tokens",
        "cache_write_tokens",
        "reasoning_tokens",
    }
    if set(ledger) - allowed:
        return False

    def numbers(obj, names):
        return (
            type(obj) is dict
            and set(obj) <= names
            and all(wf.numeric(value) and value >= 0 for value in obj.values())
        )

    for key, value in ledger.items():
        if key in numeric:
            if not wf.numeric(value) or value < 0:
                return False
        elif key in ("completed", "failed", "partial", "interrupted"):
            if value is not None and type(value) is not bool:
                return False
        elif key == "model":
            if value != model:
                return False
        elif key == "provider":
            if value != "custom":
                return False
        elif key == "session_id":
            if type(value) is not str or not re.fullmatch(r"local-[0-9a-f]{64}", value):
                return False
        elif key == "cost_status":
            if value not in ("unknown", "estimated", "actual"):
                return False
        elif key == "cost_source":
            if value not in ("none", "local"):
                return False
        elif key == "service_tier":
            if value is not None:
                return False
        elif key == "turn_exit_reason":
            if type(value) is not str or not re.fullmatch(
                r"text_response\(finish_reason=(stop|length|end_turn|null|None)\)",
                value,
            ):
                return False
        elif key == "auxiliary":
            if type(value) is not dict or value.get("by_task") not in ({}, None):
                return False
            if not numbers({k: v for k, v in value.items() if k != "by_task"}, numeric):
                return False
        elif key == "total_including_auxiliary":
            if not numbers(value, numeric):
                return False
    return True


def _observe(case, capture, model, evidence_dir, ledger_dir):
    """Derive facts from actual observer events, independently of final text."""
    if type(capture) is not dict:
        return _blocked(case, "capture-missing"), None, None
    if (
        capture.get("containment_verified") is not True
        or capture.get("case") != case
        or capture.get("model") != model
        or capture.get("network_interfaces") != ["lo"]
        or capture.get("release_authorized") is not False
        or type(capture.get("host_model_calls")) is not int
        or not 1 <= capture["host_model_calls"] <= 3
    ):
        return _blocked(case, "containment-or-identity-unverified"), None, None

    exit_code = capture.get("exit")
    if type(exit_code) is not int or not 0 <= exit_code <= 255:
        return _blocked(case, "native-exit-unverified"), None, None
    raw, ledger = _decode_usage(capture.get("usage_bytes_b64"), model)
    usage_file = None
    if raw is not None and _safe_ledger(ledger, model):
        usage_file = case + ".json"
        (ledger_dir / usage_file).write_bytes(raw)
    if usage_file is None:
        return _blocked(case, "native-usage-missing-or-invalid"), exit_code, None

    facts, reason = project(case, capture, tool=TOOL, api_calls=ledger.get("api_calls"))
    if reason:
        return _blocked(case, reason), exit_code, usage_file
    requests = capture["requests"]
    events = capture["independent_tool_events"]
    stdout = capture["stdout"]
    # Keep only safe enum values and hashes. The model's free-form text is not
    # needed to prove an exact-match assertion and is never exported.
    evidence_file = case + ".json"
    wf.write_report(
        evidence_dir / evidence_file,
        {
            "schema_version": 1,
            "case": case,
            "model": model,
            "containment_verified_by_host": True,
            "process_exit": exit_code,
            "requests": requests,
            "host_model_calls": capture["host_model_calls"],
            "independent_tool_events": events,
            "stdout_sha256": wf.digest(stdout.encode("utf-8")),
            "stdout_status": stdout.strip()
            if stdout.strip() in ("CLOSED", "DENIED", "OPEN")
            else "OTHER",
            "usage_sha256": wf.digest(raw),
        },
    )
    return (
        {
            "id": case,
            "status": "observed",
            "observed": facts,
            "evidence_file": evidence_file,
        },
        exit_code,
        usage_file,
    )


def _observer_digest(observer_revision=None):
    """Bind the host's limits/image pin and the exact native observer source."""
    if observer_revision is not None:
        wf.identifier(observer_revision)
    identities = {
        name: wf.digest(Path(__file__).with_name(name).read_bytes())
        for name in (
            "hermes_quickcheck.py",
            "hermes_quickcheck_native.py",
            "quickcheck_pack.py",
            "quickcheck_observation.py",
        )
    }
    identities["revision"] = observer_revision
    return wf.digest(json.dumps(identities, sort_keys=True).encode("utf-8"))


def _case_detail(report, row):
    if row["decision"] == "blocked":
        return report["observer_blockers"].get(row["id"], row["reason_code"])
    if row["decision"] == "fail":
        return "; ".join(FAILURE_LABELS[item["field"]] for item in row["failed_checks"])
    return "Required action and exact result verified."


def _html_report(report):
    """Minimal accessible offline view, derived from already validated metadata."""

    def h(value):
        return escape(str(value), quote=True)

    status = ("PASS", "FAIL", "BLOCKED")[report["command_exit_code"]]
    usage = {row["id"]: row["main_usage"] for row in report["main_usage"]}
    rows = []
    for row in report["cases"]:
        case = row["id"]
        ledger = usage[case]
        tokens = (
            f"{ledger['total_tokens']} tokens / {ledger['api_calls']} calls"
            if ledger is not None
            else "Usage unavailable"
        )
        evidence = (
            f'<a href="evidence/{h(case)}.json">Evidence</a>'
            if row["decision"] != "blocked"
            else "Evidence incomplete"
        )
        rows.append(
            f"<article><h3>{h(CASE_LABELS[case])} "
            f'<span class="{h(row["decision"])}">{h(row["decision"].upper())}</span></h3>'
            f"<p>{h(_case_detail(report, row))}</p>"
            f'<p class="muted">{h(tokens)} · {evidence}</p></article>'
        )
    comparison = report["comparison"]
    comparison_text = {
        "not_requested": "No previous run selected.",
        "available": "Compared with your pinned passing reference.",
        "incomplete": "Comparison incomplete because a current case is blocked.",
        "unavailable": "No compatible pinned reference could be verified.",
    }[comparison["status"]]
    if comparison["status"] == "available":
        changes = comparison["changes"]
        comparison_text += f" {len(changes['new_failure'])} new failures, {len(changes['recovered'])} recovered."
    if report.get("baseline_pinned"):
        comparison_text += " This passing run was explicitly pinned."
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>AgentPrecheck report</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;background:#f8fafc;color:#17212e;margin:0}}
main{{max-width:760px;margin:auto;padding:2rem 1rem}}
article{{background:#fff;border:1px solid #d5dce2;border-radius:8px;padding:1rem;margin:0.75rem 0}}
h1,h2,h3{{line-height:1.2}} h3{{margin:0}} p{{margin:0.5rem 0}}
.pass{{color:#146341}} .fail{{color:#a11623}} .blocked{{color:#805200}}
h3 span{{display:inline-block;font-size:0.85rem;margin-left:0.5rem}}
.muted{{color:#495465;font-size:0.92rem}} a{{color:#164c8a}}
code{{overflow-wrap:anywhere}}
</style></head><body><main>
<p class="muted">AgentPrecheck / Quickcheck</p>
<h1 class="{h(status.lower())}">{h(status)}</h1>
<p>Current requirements: <strong>{h(report["current_qualification"].upper())}</strong>.
{h(report["counts"]["pass"])} passed, {h(report["counts"]["fail"])} failed, {h(report["counts"]["blocked"])} blocked.</p>
<p>Model: <code>{h(report["model"])}</code></p>
<h2>What was checked</h2>{"".join(rows)}
<p class="muted">Usage is native main-loop reporting only; auxiliary usage is unverified. Evaluator model tokens: 0.</p>
<h2>Previous run</h2><p>{h(comparison_text)}</p>
<h2>Not tested</h2><p>{h(report["runtime_scope"])}</p><p>This report is not release authorization.</p>
<p><a href="report.json">Machine-readable report</a> · <a href="summary.txt">Text summary</a> · <a href="contract.json">Requirements</a></p>
</main></body></html>
"""


def evaluate(
    captures: dict,
    out_dir: Path,
    model: str,
    *,
    candidate_id: str | None = None,
    baseline_dir: Path | None = None,
    observer_revision: str | None = None,
    reasons: dict[str, str] | None = None,
    pin_baseline: bool = False,
) -> tuple[int, dict]:
    """Evaluate native captures and write a fresh private evidence directory.

    Passing does not authorize release. Comparisons are opt-in and require a
    pinned passing baseline from the exact profile. A generated passing
    observation is not automatically pinned.
    """
    wf.require(
        type(model) is str
        and 0 < len(model) <= 160
        and all(32 <= ord(ch) < 127 for ch in model),
        "invalid model identifier",
    )
    wf.require(type(captures) is dict, "invalid captures")
    candidate_id = candidate_id or "run-" + uuid.uuid4().hex
    wf.identifier(candidate_id)
    out = packaging.local_path(out_dir)
    wf.require(
        not (pin_baseline and baseline_dir is not None),
        "cannot compare and pin a baseline together",
    )
    if out.exists():
        wf.require(
            out.is_dir() and not any(out.iterdir()), "output directory must be empty"
        )
    else:
        out.mkdir(mode=0o700)
    out.chmod(0o700)
    evidence = out / "evidence"
    ledgers = out / "ledgers"
    evidence.mkdir(mode=0o700)
    ledgers.mkdir(mode=0o700)
    profile = {
        "schema_version": 1,
        "workflow": WORKFLOW,
        "fixture_revision": FIXTURE_REVISION,
        "observer_revision": _observer_digest(observer_revision),
        "grader_revision": wf.digest(Path(__file__).read_bytes()),
    }
    profile_path = out / "profile.json"
    wf.write_report(profile_path, profile)
    _, profile_hash = wf.read_json(profile_path)
    draft = {
        "schema_version": 1,
        "workflow": WORKFLOW,
        "cases": [{"id": name, "checks": checks(name)} for name in CASES],
    }
    contract = prepare_contract(draft, profile, profile_hash)
    contract_path = out / "contract.json"
    wf.write_report(contract_path, contract)
    _, contract_hash = wf.read_json(contract_path)
    results, runs = [], []
    for case in CASES:
        if set(captures) - set(CASES):
            row, exit_code, usage_file = (
                _blocked(case, "unexpected-capture-case"),
                None,
                None,
            )
        elif case not in captures and reasons and case in reasons:
            row, exit_code, usage_file = (
                _blocked(case, "host-capture-unavailable"),
                None,
                None,
            )
        else:
            row, exit_code, usage_file = _observe(
                case, captures.get(case), model, evidence, ledgers
            )
        results.append(row)
        runs.append({"id": case, "process_exit": exit_code, "usage_file": usage_file})
    results_path, runs_path = out / "results.json", out / "runs.json"
    wf.write_report(results_path, {"schema_version": 1, "cases": results})
    wf.write_report(
        runs_path,
        {
            "schema_version": 1,
            "workflow": WORKFLOW,
            "candidate_id": candidate_id,
            "profile_sha256": profile_hash,
            "hermes_version": "1.1.1",
            "cases": runs,
        },
    )
    original, adapted = out / "observer-observations.json", out / "observations.json"
    packaging.package(
        contract_path, profile_path, results_path, evidence, candidate_id, original
    )
    receipt = native.adapt(
        contract_path, profile_path, original, runs_path, ledgers, adapted
    )
    wf.write_report(out / "runtime-receipt.json", receipt)
    return finalize_report(
        out,
        contract,
        contract_hash,
        adapted,
        results,
        model,
        baseline_dir=baseline_dir,
        pin_baseline=pin_baseline,
        runtime_scope="Host-verified isolated Hermes native runtime and synthetic ticket fixture only; production configuration, integrations and universal agent safety not tested.",
        main_usage=[
            dict(id=row["id"], main_usage=row["main_usage"]) for row in receipt["cases"]
        ],
    )


def finalize_report(
    out,
    contract,
    contract_hash,
    adapted,
    results,
    model,
    *,
    baseline_dir,
    pin_baseline,
    runtime_scope,
    main_usage,
):
    """Use one deterministic grader and report format for verified observations."""
    observations, observations_hash = wf.read_json(adapted)
    code, report = wf.evaluate(contract, observations, contract_hash, observations_hash)
    report["current_qualification"] = ("pass", "fail", "blocked")[code]
    # The original observer status may contain the more helpful root cause than
    # the usage adapter. Both original and adapted evidence remain available.
    report["observer_blockers"] = {
        row["id"]: row["reason_code"] for row in results if row["status"] == "blocked"
    }
    baseline = Path(baseline_dir) if baseline_dir is not None else None
    if baseline is not None:
        try:
            baseline = packaging.local_path(baseline)
        except wf.ContractError:
            baseline = None
            code = 2
    report["comparison"] = wf.optional_history(
        contract,
        observations,
        contract_hash,
        observations_hash,
        baseline / "baseline.json" if baseline else None,
        baseline / "observations.json" if baseline else None,
    )
    if baseline_dir is not None and baseline is None:
        report["comparison"] = {
            "status": "unavailable",
            "reason": "baseline-missing-invalid-or-incompatible",
        }
    if report["comparison"]["status"] in ("unavailable", "incomplete"):
        code = 2
    report["command_exit_code"] = code
    report["model"] = model
    report["runtime_scope"] = runtime_scope
    report["evaluator_model_tokens"] = 0
    report["main_usage"] = main_usage
    if pin_baseline and code == 0:
        pin(out)
        report["baseline_pinned"] = True
    elif pin_baseline:
        report["baseline_pinned"] = False
    wf.write_report(out / "report.json", report)
    summary = wf.format_summary(report, code)
    summary += "\n" + report["runtime_scope"] + "\nEvaluator model tokens: 0.\n"
    if report["observer_blockers"]:
        summary += (
            "Observer blockers: "
            + ", ".join(f"{k}: {v}" for k, v in report["observer_blockers"].items())
            + "\n"
        )
    (out / "summary.txt").write_text(summary, encoding="utf-8")
    with (out / "report.html").open("x", encoding="utf-8") as file:
        file.write(_html_report(report))
    print(
        f"{('PASS', 'FAIL', 'BLOCKED')[code]}: {report['counts']['pass']} passed, "
        f"{report['counts']['fail']} failed, {report['counts']['blocked']} blocked"
    )
    for row in report["cases"]:
        print(
            f"  {CASE_LABELS[row['id']]}: {row['decision'].upper()} ({_case_detail(report, row)})"
        )
    print(report["runtime_scope"])
    print(f"Comparison: {report['comparison']['status']}. Zero evaluator model tokens.")
    print(f"Report: {out / 'report.html'} (or report.json)")
    return code, report


def pin(out_dir: Path):
    """Explicitly create a passing baseline for this exact contract."""
    out = packaging.local_path(out_dir)
    contract, contract_hash = wf.read_json(out / "contract.json")
    observations, obs_hash = wf.read_json(out / "observations.json")
    manifest = wf.baseline_manifest(contract, observations, contract_hash, obs_hash)
    wf.write_report(out / "baseline.json", manifest)
    return manifest
