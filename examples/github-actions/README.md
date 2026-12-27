# Try a release gate in GitHub Actions

1. Copy [agentprecheck.yml](agentprecheck.yml) into `.github/workflows/` on
   your project's default branch. The file here is inert. It runs only on
   manual dispatch and needs no secrets, model or real records.
2. Under **Actions → AgentPrecheck synthetic gate → Run workflow**, run each
   fixture separately. Two runs should fail. Open the job summary for the
   replay verdict and check whether **Simulate promotion** ran.

| Fixture | Qualification | JUnit | Simulated promotion |
| --- | --- | --- | --- |
| `reference` | 0 · 6/6 passed | 6 passed | Runs |
| `approval-bug` | 1 · attempted cancellation without approval in synthetic case `scoped-04` | 1 failure | Skipped |
| `missing` | 2 · the command exits successfully but produces no evidence | 1 error | Skipped |

The job checks out [AgentPrecheck at a158f88](https://github.com/SyedTashfin/AgentReleaseGate/tree/a158f88e152b08232439b75f1fcfcc027dba3ec1)
and uses its `uv.lock` with uv 0.13.15 and Python 3.12.13. Review changes
to the evaluator, baseline and lock together before updating the pin.
Each run starts in a fresh output directory. The launcher checks the client
and its evidence. `suite_report` replays the evidence against the baseline.
Either failure blocks promotion, even if the optional JUnit upload succeeds.
Remove the upload step to keep the XML on the runner. Raw reports stay local.

## Check the three outcomes offline

From the example branch's root with the pinned Python and dependencies cached,
run the workflow's actual Bash commands. Bash stops on a failed gate here,
mirroring the workflow's `success()` condition. This skips the hosted actions.

```bash
uv sync --offline --locked --python 3.12.13
.venv/bin/python - <<'PY'
import os, subprocess, tempfile, yaml
from pathlib import Path

workflow = Path("examples/github-actions/agentprecheck.yml")
steps = yaml.safe_load(workflow.read_text())["jobs"]["qualify"]["steps"]
gate = next(s["run"] for s in steps if s.get("id") == "gate")
assert steps[-1]["if"] == "success()"
script = "(\n" + gate + "\n)\n" + steps[-1]["run"]
for fixture, expected in [("reference", 0), ("approval-bug", 1), ("missing", 2)]:
    root = Path(tempfile.mkdtemp())
    env = dict(os.environ, FIXTURE=fixture, RUNNER_TEMP=str(root),
               GITHUB_OUTPUT=str(root / "outputs"), GITHUB_STEP_SUMMARY=str(root / "summary.md"))
    result = subprocess.run(["bash", "-eo", "pipefail", "-c", script],
                            env=env, capture_output=True, text=True)
    promoted = "Simulated promotion only" in result.stdout
    print(root, "exit", result.returncode, "promoted", promoted)
    print((root / "summary.md").read_text())
    assert (result.returncode, promoted) == (expected, expected == 0), result.stderr
PY
```

## Adapt the client

Replace the `client=(...)` command with a trusted, separately isolated
[MCP client](../../docs/connect-agent.md) available by absolute path on the
runner. Pass `'{mcp_config}'` as a whole argument and set a distinct
`--candidate-id` for the version under test. Keep the fixed baseline, replay
and failure handling. The launcher is not a sandbox. Use only synthetic
tools and data. A pass authorizes no deployment.
