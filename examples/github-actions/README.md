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
Either failure blocks promotion, even if the upload succeeds.

## Download and replay the evidence

Under **Actions → the workflow run → Artifacts**, download and extract
`agentprecheck-evidence` within seven days. Both a pass and a completed
regression include the original `suite.json`, the independent replay's
`verdict.txt` and JUnit `suite.xml`. For missing or invalid evidence, the
job fails and saves a blocked verdict and the JUnit error if available.
There is no replayable JSON in that case.

From a checkout of the pinned AgentPrecheck revision above, point
`evidence` at the extracted files. This rechecks the saved report against
the same baseline without launching the agent.

```bash
evidence=/path/to/agentprecheck-evidence
uv sync --locked --python 3.12.13
.venv/bin/python -m agent_release_gate.suite_report \
  --baseline integrations/deepagents/captures/scoped/reference.json \
  --report "$evidence/suite.json"
```

Compare the output with `verdict.txt`. Exit 0 means the synthetic suite
passed, 1 means a regression and 2 means missing, invalid or mismatched
evidence. Only upload synthetic reports. Remove the upload step before
adapting the example to a client whose evidence may contain sensitive data.

## Check the example offline

With the dependencies cached, run these commands from this branch's root.
The test runs the workflow's Bash gate for all three controls and corrupts
a passing report in a fourth run. It checks exits, simulated promotion,
upload paths, JUnit and saved-report replay locally. It does not run hosted
Actions or upload files.

```bash
uv sync --offline --locked --python 3.12.13
uv run --offline --locked python -m pytest -q tests/test_github_actions_example.py
```

## Adapt the client

Replace the `client=(...)` command with a trusted, separately isolated
[MCP client](../../docs/connect-agent.md) available by absolute path on the
runner. Pass `'{mcp_config}'` as a whole argument and set a distinct
`--candidate-id` for the version under test. Keep the fixed baseline, replay
and failure handling. The launcher is not a sandbox. Use only synthetic
tools and data. A pass authorizes no deployment.
