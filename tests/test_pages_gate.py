"""Offline negative controls for exact-commit public Pages qualification."""

import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "verify_pages_gate",
    Path(__file__).parents[1] / "scripts" / "verify_pages_gate.py",
)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)

REPO = "example/gate"
SHA = "1" * 40
OTHER = "2" * 40


def evidence():
    responses = {
        f"repos/{REPO}/git/ref/heads/main": {
            "ref": "refs/heads/main",
            "object": {"type": "commit", "sha": SHA},
        },
    }
    for i, (workflow, job) in enumerate(gate.REQUIRED_WORKFLOWS.items(), 1):
        run = {
            "id": i,
            "run_attempt": 1,
            "head_sha": SHA,
            "head_branch": "main",
            "event": "push",
            "head_repository": {"full_name": REPO},
            "path": f".github/workflows/{workflow}",
            "status": "completed",
            "conclusion": "success",
        }
        run_path = (
            f"repos/{REPO}/actions/workflows/{workflow}/runs"
            f"?head_sha={SHA}&event=push&branch=main&per_page=100"
        )
        responses[run_path] = {"total_count": 1, "workflow_runs": [run]}
        raw_job = {
            "name": job,
            "head_sha": SHA,
            "run_id": i,
            "run_attempt": 1,
            "status": "completed",
            "conclusion": "success",
            "check_run_url": f"https://api.github.com/repos/{REPO}/check-runs/{i}",
        }
        responses[f"repos/{REPO}/actions/runs/{i}/jobs?filter=latest&per_page=100"] = {
            "total_count": 1,
            "jobs": [raw_job],
        }
        responses[f"repos/{REPO}/check-runs/{i}"] = {
            "id": i,
            "name": job,
            "head_sha": SHA,
            "app": {"id": gate.ACTIONS_APP_ID},
            "status": "completed",
            "conclusion": "success",
        }
    return responses


def test_all_exact_push_ci_pass():
    responses = evidence()
    assert gate.check_all(REPO, SHA, responses.__getitem__) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("event", "pull_request"),
        ("event", "workflow_dispatch"),
        ("head_branch", "feature"),
        ("head_sha", OTHER),
        ("head_repository", {"full_name": "fork/gate"}),
        ("path", ".github/workflows/fake.yml"),
        ("conclusion", "failure"),
        ("conclusion", "skipped"),
    ],
)
def test_wrong_run_never_authorizes_release(field, value):
    responses = evidence()
    path = (
        f"repos/{REPO}/actions/workflows/ci.yml/runs"
        f"?head_sha={SHA}&event=push&branch=main&per_page=100"
    )
    responses[path]["workflow_runs"][0][field] = value
    with pytest.raises(gate.GateBlocked):
        gate.check_all(REPO, SHA, responses.__getitem__)


def test_required_workflow_pending_is_not_pass():
    responses = evidence()
    path = (
        f"repos/{REPO}/actions/workflows/quality.yml/runs"
        f"?head_sha={SHA}&event=push&branch=main&per_page=100"
    )
    responses[path]["workflow_runs"] = []
    responses[path]["total_count"] = 0
    assert gate.check_all(REPO, SHA, responses.__getitem__) == ["quality"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "spoofed"),
        ("head_sha", OTHER),
        ("run_id", 9),
        ("run_attempt", 2),
        ("conclusion", "skipped"),
        ("check_run_url", "https://example.invalid/check-runs/1"),
    ],
)
def test_wrong_job_never_authorizes_release(field, value):
    responses = evidence()
    path = f"repos/{REPO}/actions/runs/1/jobs?filter=latest&per_page=100"
    responses[path]["jobs"][0][field] = value
    with pytest.raises(gate.GateBlocked):
        gate.check_all(REPO, SHA, responses.__getitem__)


def test_only_github_actions_app_can_provide_the_check():
    responses = evidence()
    responses[f"repos/{REPO}/check-runs/1"]["app"]["id"] = 9999
    with pytest.raises(gate.GateBlocked, match="provenance"):
        gate.check_all(REPO, SHA, responses.__getitem__)


def test_latest_run_failure_cannot_be_hidden_by_earlier_pass():
    responses = evidence()
    path = (
        f"repos/{REPO}/actions/workflows/ci.yml/runs"
        f"?head_sha={SHA}&event=push&branch=main&per_page=100"
    )
    first = responses[path]["workflow_runs"][0]
    responses[path] = {
        "total_count": 2,
        "workflow_runs": [first, {**first, "id": 99, "conclusion": "failure"}],
    }
    with pytest.raises(gate.GateBlocked):
        gate.check_all(REPO, SHA, responses.__getitem__)


def test_main_moved_during_gate_does_not_pass():
    responses = evidence()
    calls = 0

    def fetch(path):
        nonlocal calls
        if path.endswith("/git/ref/heads/main"):
            calls += 1
            if calls == 2:
                return {
                    "ref": "refs/heads/main",
                    "object": {"type": "commit", "sha": OTHER},
                }
        return responses[path]

    with pytest.raises(gate.GateBlocked, match="no longer exact main"):
        gate.check_all(REPO, SHA, fetch)


def test_incomplete_pagination_is_blocked():
    responses = evidence()
    path = (
        f"repos/{REPO}/actions/workflows/ci.yml/runs"
        f"?head_sha={SHA}&event=push&branch=main&per_page=100"
    )
    responses[path]["total_count"] = 101
    with pytest.raises(gate.GateBlocked, match="Incomplete"):
        gate.check_all(REPO, SHA, responses.__getitem__)


def test_deploy_workflow_separates_validation_and_privileged_publication():
    import yaml

    path = Path(__file__).parents[1] / ".github" / "workflows" / "pages.yml"
    workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_run", "workflow_dispatch"}
    assert workflow["on"]["workflow_run"]["workflows"] == ["Retail release gate"]
    assert workflow["on"]["workflow_run"]["branches"] == ["main"]
    assert workflow["permissions"] == {}
    package = workflow["jobs"]["package"]
    deploy = workflow["jobs"]["deploy"]
    assert "github.event.repository.id == 1511751072" in package["if"]
    assert "github.event.workflow_run.event == 'push'" in package["if"]
    assert (
        "github.event.workflow_run.head_repository.full_name == github.repository"
        in (package["if"])
    )
    assert package["permissions"] == {
        "contents": "read",
        "actions": "read",
        "checks": "read",
    }
    assert deploy["needs"] == "package"
    assert deploy["permissions"] == {
        "contents": "read",
        "pages": "write",
        "id-token": "write",
    }
    assert "github.event.workflow_run.head_sha == github.sha" in package["if"]
    steps = package["steps"]
    checkout = next(
        step for step in steps if step.get("uses", "").startswith("actions/checkout@")
    )
    assert checkout["with"] == {
        "ref": "refs/heads/main",
        "persist-credentials": "false",
    }
    verification = next(i for i, step in enumerate(steps) if step.get("id") == "verify")
    publication = next(
        i
        for i, step in enumerate(steps)
        if step.get("uses", "").startswith("actions/upload-artifact@")
    )
    archive = next(
        i
        for i, step in enumerate(steps)
        if step.get("name") == "Archive verified Pages assets"
    )
    assert verification < archive < publication
    assert "scripts/verify_pages_gate.py" in steps[verification]["run"]
    assert "bash scripts/package_pages.sh" in steps[archive]["run"]
    package_script = (
        Path(__file__).parents[1] / "scripts" / "package_pages.sh"
    ).read_text()
    assert "--dereference --hard-dereference" in package_script
    assert "--exclude=.git --exclude=.github" in package_script
    assert steps[publication]["with"] == {
        "name": "github-pages",
        "path": "${{ runner.temp }}/artifact.tar",
        "retention-days": "1",
        "if-no-files-found": "error",
    }
    assert not any(
        step.get("uses", "").startswith("actions/checkout@") for step in deploy["steps"]
    )
    assert deploy["steps"][0]["name"] == "Fail closed if main changed while packaging"
    for job in workflow["jobs"].values():
        for step in job["steps"]:
            if "uses" in step:
                assert gate.SHA_PATTERN.fullmatch(step["uses"].split("@")[-1])


def test_dependency_audit_failure_never_authorizes_release():
    responses = evidence()
    path = (
        f"repos/{REPO}/actions/workflows/dependency-audit.yml/runs"
        f"?head_sha={SHA}&event=push&branch=main&per_page=100"
    )
    responses[path]["workflow_runs"][0]["conclusion"] = "failure"
    with pytest.raises(gate.GateBlocked, match="dependency-audit"):
        gate.check_all(REPO, SHA, responses.__getitem__)
