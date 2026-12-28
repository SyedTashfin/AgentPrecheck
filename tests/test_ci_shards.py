"""Keep the faster CI partition complete and its required gate fail-closed."""

from pathlib import Path

import pytest
import yaml

from scripts import run_ci_shard

ROOT = Path(__file__).resolve().parents[1]


def test_modules_are_disjoint_and_new_tests_use_default_discovery():
    groups = run_ci_shard.GROUPS
    explicit = [path for paths in groups.values() for path in paths]
    assert len(set(explicit)) == len(explicit)
    assert all((ROOT / path).is_file() for path in explicit)
    assert set(run_ci_shard.selection("remaining")) == {
        f"--ignore={path}" for path in explicit
    }
    assert (
        run_ci_shard.selection("sdk-bridge").count("tests/test_openai_agents.py") == 1
    )
    assert "tests/test_openai_agents.py" not in run_ci_shard.selection(
        "mcp-integration"
    )
    with pytest.raises(ValueError):
        run_ci_shard.selection("unknown")


def test_required_gate_waits_for_every_shard_and_replay():
    workflow = yaml.load(
        (ROOT / ".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader
    )
    jobs = workflow["jobs"]
    assert workflow["permissions"] == {"contents": "read"}
    assert tuple(jobs["tests"]["strategy"]["matrix"]["shard"]) == run_ci_shard.SHARDS
    assert jobs["tests"]["strategy"]["fail-fast"] == "false"
    assert jobs["deterministic"]["needs"] == ["tests", "replay"]
    assert jobs["deterministic"]["if"] == "always()"
    assert jobs["deterministic"]["permissions"] == {}
    step = jobs["deterministic"]["steps"][0]
    assert step["env"] == {
        "TEST_RESULT": "${{ needs.tests.result }}",
        "REPLAY_RESULT": "${{ needs.replay.result }}",
    }
    assert 'test "$TEST_RESULT" = success' in step["run"]
    assert 'test "$REPLAY_RESULT" = success' in step["run"]
    assert not any("continue-on-error" in job for job in jobs.values())


@pytest.mark.parametrize("mutation", ["none", "missing", "skip", "fail", "duplicate"])
def test_sdk_controls_cannot_be_omitted_or_skipped(tmp_path, mutation):
    names = sorted(run_ci_shard.REQUIRED_SDK)
    if mutation == "missing":
        names.pop()
    elif mutation == "duplicate":
        names.append(names[0])
    rows = []
    for i, name in enumerate(names):
        child = ""
        if i == 0 and mutation in ("skip", "fail"):
            child = "<skipped/>" if mutation == "skip" else "<failure/>"
        rows.append(
            f'<testcase classname="tests.test_openai_agents" name="{name}">'
            f"{child}</testcase>"
        )
    report = tmp_path / "report.xml"
    report.write_text(f"<testsuite>{''.join(rows)}</testsuite>")
    if mutation == "none":
        run_ci_shard.check_sdk_report(report)
    else:
        with pytest.raises(ValueError):
            run_ci_shard.check_sdk_report(report)
