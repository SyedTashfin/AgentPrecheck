# Try AgentPrecheck in GitLab CI

Copy [agentprecheck.yml](agentprecheck.yml) to `.gitlab-ci.yml` in a
scratch GitLab project with a Linux Docker runner. The example stays
inactive in this directory. It fetches a pinned evaluator and runs a
synthetic client without model keys or a deployment.

From **Build > Pipelines > New pipeline**, run once for each value of
`FIXTURE`. The default is `reference`. Open the pipeline's **Tests** tab
to see the JUnit report, including on the two expected failures.

| FIXTURE | Job exit | What the report shows |
| --- | --- | --- |
| `reference` | 0 | All six cases pass |
| `approval-bug` | 1 | An attempted cancellation without approval fails one case |
| `missing` | 2 | The client exits successfully but supplies no evidence, so verification reports an error |

The job replays the saved report even if the launcher fails. Either
failure stops the job. GitLab collects the XML on failure because
`artifacts:when` is `always`. Only synthetic results belong in this example.

## Verify locally

From the repository root, run
`uv run --locked pytest -q tests/test_gitlab_ci_example.py`.
The test executes the YAML script against your checkout and checks each
exit code and XML report. It also corrupts a report after a successful
launch and tries a misspelled fixture. Both exit 2 with a JUnit error.
It skips the GitLab runner setup, network fetch
and hosted report upload.
