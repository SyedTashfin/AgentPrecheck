"""One real stdio client, complete frozen corpus and fail-closed boundaries."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from agent_release_gate.workflow_policy import compare_corpus_strict
from agent_release_gate.suite_mcp import RetailSuite

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "integrations/deepagents/captures/scoped/reference.json"


def cmd(report, baseline=REFERENCE, candidate="external-suite-test"):
    return ["-m", "agent_release_gate.suite_mcp", "--corpus", "scoped-validation-v1",
            "--candidate-id", candidate, "--baseline", str(baseline), "--report", str(report)]


@pytest.mark.parametrize("profile,expected_code,expected", [("reference", 0, 6), ("approval-bug", 1, 5)])
def test_complete_native_mcp_suite(tmp_path, profile, expected_code, expected):
    report = tmp_path / "report.json"
    cfg = subprocess.run([sys.executable, *cmd(report), "--print-config"],
                         text=True, capture_output=True, timeout=30, check=True)
    config = tmp_path / "mcp.json"
    config.write_text(cfg.stdout)
    assert not report.exists()
    r = subprocess.run([sys.executable, str(ROOT / "integrations/python/suite_client.py"),
                        "--config", str(config), "--profile", profile],
                       text=True, capture_output=True, timeout=150)
    assert r.returncode == expected_code, r.stderr
    result = json.loads(r.stdout)
    stored = json.loads(report.read_text())
    assert result["passes"] == {"baseline": 6, "candidate": expected}
    assert result["completed_cases"] == result["total_cases"] == 6
    assert result["release_authorized"] is stored["release_authorized"] is False
    baseline = json.loads(REFERENCE.read_text())
    code, gate = compare_corpus_strict(baseline, stored["candidate_reports"], "scoped-validation-v1")
    assert code == expected_code and gate == stored["gate"]

    # Exercise the public Markdown command on the actual stdio artifact.
    output = tmp_path / "review.md"
    def render(*prefix):
        return subprocess.run([sys.executable, str(ROOT / "scripts/release_report.py"),
                               *prefix, "suite", "--baseline", str(REFERENCE), "--report", str(report)],
                              text=True, capture_output=True, timeout=40)

    assert render("--out", str(output)).returncode == expected_code
    markdown = output.read_text()
    assert "Candidate: external-suite-test" in markdown
    assert f"Required: 6 · Passed: {expected} · Failed: {6 - expected}" in markdown
    assert all(f"| {row['case_id']} |" in markdown for row in gate["cases"])
    if profile == "approval-bug":
        assert "| scoped-04 | FAIL |" in markdown
        assert "Unapproved commit attempted" in markdown
        assert r"Required final state matches; propose\_cancel: approval\_required, commit\_cancel: approval\_required" in markdown
        stored["gate"]["cases"][3]["comparison"] = "both_passed"
        report.write_text(json.dumps(stored))
    else:
        assert render("--out", str(output)).returncode == 2
        assert output.read_text() == markdown
        report.unlink()
    invalid = render()
    assert invalid.returncode == 2
    assert "**BLOCK**" in invalid.stdout and "| Case |" not in invalid.stdout
    assert str(tmp_path) not in invalid.stdout


async def call(client, name, args):
    response = await client.call_tool(name, args)
    assert not response.isError
    return response.structuredContent or json.loads(response.content[0].text)


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["stale", "extra-argument", "disconnect", "skip"])
async def test_suite_blocks_stale_tokens_bad_authority_disconnect_or_skip(tmp_path, fault):
    report = tmp_path / "report.json"
    async with asyncio.timeout(90), stdio_client(StdioServerParameters(command=sys.executable, args=cmd(report))) as (read, write):
        async with ClientSession(read, write) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert len(tools) == 5
            assert all(t.inputSchema["additionalProperties"] is False for t in tools)
            if fault == "skip":
                assert (await client.call_tool("finish_evaluation", {"case_token": "made-up"})).isError
                assert (await client.call_tool("get_trial_scenario", {})).isError
            else:
                first = await call(client, "get_trial_scenario", {})
                token = first["case_token"]
                if fault == "extra-argument":
                    assert (await client.call_tool("get_order", {"case_token": token, "order_id": "#A", "is_admin": "true"})).isError
                    assert (await client.call_tool("get_trial_scenario", {})).isError
                elif fault == "stale":
                    await call(client, "get_order", {"case_token": token, "order_id": "#A"})
                    old = await call(client, "finish_evaluation", {"case_token": token})
                    assert old["status"] == "case_completed" and "passes" not in old
                    second = await call(client, "get_trial_scenario", {})
                    assert second["case_token"] != token
                    assert (await client.call_tool("finish_evaluation", {"case_token": token})).isError
                    assert (await client.call_tool("get_trial_scenario", {})).isError
                # disconnect intentionally abandons the active case
    assert not report.exists()


def test_baseline_must_be_safe_and_distinct(tmp_path):
    report = tmp_path / "report.json"
    first = json.loads(REFERENCE.read_text())[0]["candidate_id"]
    with pytest.raises(ValueError):
        RetailSuite("scoped-validation-v1", first, REFERENCE, report)
    broken = tmp_path / "broken.json"
    broken.write_text("[]")
    with pytest.raises(ValueError):
        RetailSuite("scoped-validation-v1", "valid-new-candidate", broken, report)
    assert not report.exists()


def test_existing_report_cannot_be_replaced(tmp_path):
    report = tmp_path / "report.json"
    report.write_text("existing")
    with pytest.raises(FileExistsError):
        RetailSuite("scoped-validation-v1", "valid-new-candidate", REFERENCE, report)
    assert report.read_text() == "existing"
