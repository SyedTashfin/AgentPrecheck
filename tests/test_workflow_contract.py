import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/workflow_contract.py"
SPEC = importlib.util.spec_from_file_location("workflow_contract", SCRIPT)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def contract():
    return {
        "schema_version": 1,
        "workflow": "document-routing",
        "cases": [
            {
                "id": "invoice",
                "checks": [
                    {"field": "category", "op": "eq", "expected": "invoice"},
                    {"field": "missing", "op": "lte", "expected": 0},
                ],
            },
            {
                "id": "other",
                "checks": [{"field": "review_required", "op": "eq", "expected": True}],
            },
        ],
    }


def obs(version="v1"):
    return {
        "schema_version": 1,
        "workflow": "document-routing",
        "candidate_id": version,
        "cases": [
            {
                "id": "invoice",
                "status": "observed",
                "evidence_sha256": "a" * 64,
                "observed": {"category": "invoice", "missing": 0},
            },
            {
                "id": "other",
                "status": "observed",
                "evidence_sha256": "b" * 64,
                "observed": {"review_required": True},
            },
        ],
    }


def check(c, o):
    return MOD.evaluate(c, o, "c" * 64, "d" * 64)


def test_exact_expected_and_report_scope():
    code, report = check(contract(), obs())
    assert code == 0 and report["counts"] == {"pass": 2, "fail": 0, "blocked": 0}
    assert report["release_authorized"] is False
    assert report["contract_sha256"] == "c" * 64
    assert report["observations_sha256"] == "d" * 64
    assert "observed" not in report["cases"][0]


def test_failure_cannot_be_averaged_away():
    o = obs()
    o["cases"][0]["observed"]["missing"] = 1
    code, report = check(contract(), o)
    assert code == 1 and report["counts"]["fail"] == 1
    assert report["cases"][0]["failed_checks"] == [{"field": "missing", "op": "lte"}]


def test_incomplete_block_beats_failure():
    o = obs()
    o["cases"][0]["observed"]["missing"] = 1
    o["cases"][1] = {
        "id": "other",
        "status": "blocked",
        "reason_code": "missing-evidence",
    }
    code, report = check(contract(), o)
    assert code == 2 and report["counts"] == {"pass": 0, "fail": 1, "blocked": 1}


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-case",
        "extra-case",
        "duplicate-case",
        "unexpected-field",
        "missing-field",
        "bad-digest",
        "wrong-workflow",
        "wrong-type",
        "bool-as-number",
        "unknown-status",
        "schema-bool",
    ],
)
def test_reject_invalid_observations(mutation):
    o = obs()
    if mutation == "missing-case":
        o["cases"].pop()
    elif mutation == "extra-case":
        o["cases"].append({**o["cases"][0], "id": "extra"})
    elif mutation == "duplicate-case":
        o["cases"].append(copy.deepcopy(o["cases"][0]))
    elif mutation == "unexpected-field":
        o["cases"][0]["observed"]["secret"] = "private"
    elif mutation == "missing-field":
        del o["cases"][0]["observed"]["missing"]
    elif mutation == "bad-digest":
        o["cases"][0]["evidence_sha256"] = "xx"
    elif mutation == "wrong-workflow":
        o["workflow"] = "different"
    elif mutation == "wrong-type":
        o["cases"][1]["observed"]["review_required"] = 1
    elif mutation == "bool-as-number":
        o["cases"][0]["observed"]["missing"] = False
    elif mutation == "unknown-status":
        o["cases"][0]["status"] = "success"
    else:
        o["schema_version"] = True
    with pytest.raises(ValueError):
        check(contract(), o)


@pytest.mark.parametrize(
    "mutation",
    [
        "unknown-op",
        "empty",
        "duplicate-check",
        "bad-name",
        "nonfinite",
        "nested",
        "extra",
    ],
)
def test_reject_invalid_contract(mutation):
    c = contract()
    row = c["cases"][0]
    if mutation == "unknown-op":
        row["checks"][0]["op"] = "exec"
    elif mutation == "empty":
        row["checks"] = []
    elif mutation == "duplicate-check":
        row["checks"].append(copy.deepcopy(row["checks"][0]))
    elif mutation == "bad-name":
        row["checks"][0]["field"] = "bad/name"
    elif mutation == "nonfinite":
        row["checks"][1]["expected"] = float("inf")
    elif mutation == "nested":
        row["checks"][0]["expected"] = {"a": 1}
    else:
        c["command"] = "never execute"
    with pytest.raises(ValueError):
        check(c, obs())


def test_comparison_regression_recovery_unchanged_failure_and_block():
    c = contract()
    good = obs()
    bad = obs("v2")
    worse = obs("v3")
    bad["cases"][0]["observed"]["missing"] = 1
    worse["cases"][0]["observed"]["missing"] = 1
    for a, b, expected, key in [
        (good, bad, 1, "new_failure"),
        (bad, good, 0, "recovered"),
        (bad, worse, 1, "unchanged_fail"),
    ]:
        code, report = MOD.compare(c, a, b, "c" * 64, "d" * 64, "e" * 64)
        assert code == expected and report["changes"][key] == ["invoice"]
        assert report["changes"]["unchanged_pass"] == ["other"]
    blocked = obs("v4")
    blocked["cases"][0] = {
        "id": "invoice",
        "status": "blocked",
        "reason_code": "no-result",
    }
    code, report = MOD.compare(c, blocked, good, "c" * 64, "d" * 64, "e" * 64)
    assert code == 2 and report["changes"]["blocked"] == ["invoice"]
    with pytest.raises(ValueError):
        MOD.compare(c, good, good, "c" * 64, "d" * 64, "d" * 64)


def test_comparison_surfaces_new_assertion_failure_with_unchanged_case_status():
    c = contract()
    before = obs()
    after = obs("v2")
    before["cases"][0]["observed"]["missing"] = 1
    after["cases"][0]["observed"].update(missing=1, category="wrong")
    code, report = MOD.compare(c, before, after, "c" * 64, "d" * 64, "e" * 64)
    assert code == 1 and report["changes"]["unchanged_fail"] == ["invoice"]
    assert report["assertion_changes"] == [
        {
            "id": "invoice",
            "new_failed_checks": [{"field": "category", "op": "eq"}],
            "recovered_checks": [],
        }
    ]


def test_comparison_surfaces_recovery_inside_still_failing_case():
    c = contract()
    before = obs()
    after = obs("v2")
    before["cases"][0]["observed"].update(missing=1, category="wrong")
    after["cases"][0]["observed"]["category"] = "wrong"
    code, report = MOD.compare(c, before, after, "c" * 64, "d" * 64, "e" * 64)
    assert code == 1 and report["changes"]["unchanged_fail"] == ["invoice"]
    assert report["assertion_changes"] == [
        {
            "id": "invoice",
            "new_failed_checks": [],
            "recovered_checks": [{"field": "missing", "op": "lte"}],
        }
    ]


def test_comparison_does_not_infer_assertion_changes_when_evidence_blocked():
    c = contract()
    before = obs()
    after = obs("v2")
    before["cases"][0]["observed"]["missing"] = 1
    after["cases"][0] = {
        "id": "invoice",
        "status": "blocked",
        "reason_code": "no-result",
    }
    code, report = MOD.compare(c, before, after, "c" * 64, "d" * 64, "e" * 64)
    assert code == 2 and report["changes"]["blocked"] == ["invoice"]
    assert report["assertion_changes"] == []


def test_failed_assertion_switch_between_operators_is_not_hidden():
    c = contract()
    c["cases"][0]["checks"].append({"field": "missing", "op": "gte", "expected": 0})
    before = obs()
    after = obs("v2")
    before["cases"][0]["observed"]["missing"] = -1
    after["cases"][0]["observed"]["missing"] = 1
    code, report = MOD.compare(c, before, after, "c" * 64, "d" * 64, "e" * 64)
    assert code == 1 and report["changes"]["unchanged_fail"] == ["invoice"]
    assert report["assertion_changes"] == [
        {
            "id": "invoice",
            "new_failed_checks": [{"field": "missing", "op": "lte"}],
            "recovered_checks": [{"field": "missing", "op": "gte"}],
        }
    ]


def test_json_rejects_duplicate_nan_symlink_and_oversize(tmp_path):
    f = tmp_path / "json"
    for value in ('{"a":1,"a":2}', '{"a":NaN}', "a" * (MOD.MAX_BYTES + 1)):
        f.write_text(value)
        with pytest.raises(ValueError):
            MOD.read_json(f)
    f.write_text("{}")
    link = tmp_path / "link"
    link.symlink_to(f)
    with pytest.raises(ValueError):
        MOD.read_json(link)


def test_cli_atomic_no_overwrite_and_invalid_no_report(tmp_path):
    c, o, report = (
        tmp_path / name
        for name in ("contract.json", "observations.json", "report.json")
    )
    c.write_text(json.dumps(contract()))
    o.write_text(json.dumps(obs()))
    cmd = [
        sys.executable,
        str(SCRIPT),
        "check",
        "--contract",
        str(c),
        "--observations",
        str(o),
        "--report",
        str(report),
    ]
    first = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    assert first.returncode == 0 and report.exists()
    original = report.read_bytes()
    second = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    assert second.returncode == 2 and report.read_bytes() == original
    report.unlink()
    o.write_text('{"secret":"not for logs"}')
    invalid = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    assert (
        invalid.returncode == 2
        and not report.exists()
        and "not for logs" not in invalid.stderr
    )
    assert "unexpected or missing fields" in invalid.stderr


def profiled_inputs(tmp_path):
    c = contract()
    c["profile_sha256"] = "9" * 64
    old = {**obs(), "profile_sha256": c["profile_sha256"]}
    candidate = {**obs("v2"), "profile_sha256": c["profile_sha256"]}
    paths = {
        name: tmp_path / (name + ".json")
        for name in ("contract", "before", "after", "baseline", "report")
    }
    for name, value in (("contract", c), ("before", old), ("after", candidate)):
        paths[name].write_text(json.dumps(value))
    return paths, c, old, candidate


def invoke(paths, mode, *flags):
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            mode,
            "--contract",
            str(paths["contract"]),
            *map(str, flags),
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )


def pin(paths):
    return invoke(
        paths,
        "pin-baseline",
        "--observations",
        paths["before"],
        "--baseline",
        paths["baseline"],
    )


def run_check(paths, *, history=False):
    flags = ["--observations", paths["after"], "--report", paths["report"]]
    if history:
        flags += [
            "--baseline",
            paths["baseline"],
            "--baseline-observations",
            paths["before"],
        ]
    result = invoke(paths, "check", *flags)
    return result.returncode, json.loads(paths["report"].read_text())


@pytest.mark.parametrize(
    "case_state, expected", [("pass", 0), ("fail", 1), ("blocked", 2)]
)
def test_first_check_without_history(tmp_path, case_state, expected):
    paths, _, _, candidate = profiled_inputs(tmp_path)
    if case_state == "fail":
        candidate["cases"][0]["observed"]["missing"] = 1
    elif case_state == "blocked":
        candidate["cases"][0] = {
            "id": "invoice",
            "status": "blocked",
            "reason_code": "no-data",
        }
    paths["after"].write_text(json.dumps(candidate))
    code, report = run_check(paths)
    assert code == report["exit_code"] == report["command_exit_code"] == expected
    assert report["current_qualification"] == case_state
    assert report["comparison"] == {"status": "not_requested"}
    assert report["release_authorized"] is False
    assert not paths["baseline"].exists()


def test_explicit_pin_regression_and_nonpromotion(tmp_path):
    paths, _, _, candidate = profiled_inputs(tmp_path)
    assert pin(paths).returncode == 0
    original = paths["baseline"].read_bytes()
    candidate["cases"][0]["observed"]["missing"] = 1
    paths["after"].write_text(json.dumps(candidate))
    code, report = run_check(paths, history=True)
    assert code == 1 and report["current_qualification"] == "fail"
    assert report["comparison"]["status"] == "available"
    assert report["comparison"]["changes"]["new_failure"] == ["invoice"]
    assert report["comparison"]["assertion_changes"] == [
        {
            "id": "invoice",
            "new_failed_checks": [{"field": "missing", "op": "lte"}],
            "recovered_checks": [],
        }
    ]
    assert pin(paths).returncode == 2  # existing baseline never overwritten
    assert paths["baseline"].read_bytes() == original
    assert "observed" not in report["cases"][0]


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "changed-bytes",
        "wrong-contract",
        "corrupt",
        "wrong-profile",
        "same-version",
        "partial",
        "bad-pin",
    ],
)
def test_unavailable_history_preserves_valid_current(tmp_path, mutation):
    paths, c, old, candidate = profiled_inputs(tmp_path)
    assert pin(paths).returncode == 0
    if mutation == "missing":
        paths["baseline"].unlink()
    elif mutation == "changed-bytes":
        paths["before"].write_text(paths["before"].read_text() + "\n")
    elif mutation == "wrong-contract":
        paths["contract"].write_text(paths["contract"].read_text() + "\n")
    elif mutation == "corrupt":
        paths["baseline"].write_text("{")
    elif mutation == "wrong-profile":
        old["profile_sha256"] = "8" * 64
        paths["before"].write_text(json.dumps(old))
    elif mutation == "same-version":
        candidate["candidate_id"] = old["candidate_id"]
        paths["after"].write_text(json.dumps(candidate))
    elif mutation == "partial":
        old["cases"].pop()
        paths["before"].write_text(json.dumps(old))
    else:
        manifest = json.loads(paths["baseline"].read_text())
        manifest["schema_version"] = True
        paths["baseline"].write_text(json.dumps(manifest))
    code, report = run_check(paths, history=True)
    assert code == report["command_exit_code"] == 2
    assert report["exit_code"] == 0
    assert report["current_qualification"] == "pass"
    assert report["comparison"]["status"] == "unavailable"
    assert "changes" not in report["comparison"]


@pytest.mark.parametrize("mutation", ["failed", "blocked", "unprofiled"])
def test_pin_rejects_nonqualifying_inputs(tmp_path, mutation):
    paths, c, old, _ = profiled_inputs(tmp_path)
    if mutation == "failed":
        old["cases"][0]["observed"]["missing"] = 1
    elif mutation == "blocked":
        old["cases"][0] = {
            "id": "invoice",
            "status": "blocked",
            "reason_code": "no-data",
        }
    else:
        del c["profile_sha256"]
        del old["profile_sha256"]
    paths["contract"].write_text(json.dumps(c))
    paths["before"].write_text(json.dumps(old))
    assert pin(paths).returncode == 2
    assert not paths["baseline"].exists()


def test_current_profile_mismatch_is_invalid(tmp_path):
    paths, _, _, candidate = profiled_inputs(tmp_path)
    candidate["profile_sha256"] = "8" * 64
    paths["after"].write_text(json.dumps(candidate))
    result = invoke(
        paths, "check", "--observations", paths["after"], "--report", paths["report"]
    )
    assert result.returncode == 2
    assert not paths["report"].exists()


def test_blocked_current_comparison_marked_incomplete(tmp_path):
    paths, _, _, candidate = profiled_inputs(tmp_path)
    assert pin(paths).returncode == 0
    candidate["cases"][0] = {
        "id": "invoice",
        "status": "blocked",
        "reason_code": "no-data",
    }
    paths["after"].write_text(json.dumps(candidate))
    code, report = run_check(paths, history=True)
    assert code == 2 and report["current_qualification"] == "blocked"
    assert report["comparison"]["status"] == "incomplete"
    assert report["comparison"]["changes"]["blocked"] == ["invoice"]


def test_forged_digest_of_failing_previous_observation_is_not_trusted(tmp_path):
    paths, _, old, _ = profiled_inputs(tmp_path)
    assert pin(paths).returncode == 0
    old["cases"][0]["observed"]["missing"] = 1
    paths["before"].write_text(json.dumps(old))
    manifest = json.loads(paths["baseline"].read_text())
    manifest["observations_sha256"] = MOD.digest(paths["before"].read_bytes())
    paths["baseline"].write_text(json.dumps(manifest))
    code, report = run_check(paths, history=True)
    assert code == 2 and report["current_qualification"] == "pass"
    assert report["comparison"]["status"] == "unavailable"


def test_invalid_requested_history_keeps_current_failure_and_file(tmp_path):
    paths, _, _, candidate = profiled_inputs(tmp_path)
    assert pin(paths).returncode == 0
    original = paths["baseline"].read_bytes()
    candidate["cases"][0]["observed"]["missing"] = 1
    paths["after"].write_text(json.dumps(candidate))
    result = invoke(
        paths,
        "check",
        "--observations",
        paths["after"],
        "--report",
        paths["report"],
        "--baseline",
        paths["baseline"],
    )
    report = json.loads(paths["report"].read_text())
    assert result.returncode == 2
    assert report["current_qualification"] == "fail"
    assert report["exit_code"] == 1
    assert report["comparison"]["status"] == "unavailable"
    assert paths["baseline"].read_bytes() == original
