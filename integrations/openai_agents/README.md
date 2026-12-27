# OpenAI Agents SDK • offline retail controls

Run the SDK's [ScriptedModel](https://openai.github.io/openai-agents-python/beta/testing/)
through `Runner` and [local stdio MCP](https://openai.github.io/openai-agents-python/mcp/).
Each scripted turn requests one tool. The next turn uses the real response, including
the server's case token, approval status and any lost reply. This tests the integration
and a specific policy failure. It measures no model accuracy.

## Prepare once

Start at the repository root on Linux or macOS with the [locked Python 3.12 environment](../../docs/quickstart.md)
already in `.venv`. The separate SDK lock pins
[openai-agents 0.30.0](https://pypi.org/project/openai-agents/0.30.0/),
[mcp 1.30.0](https://pypi.org/project/mcp/1.30.0/) and their dependencies.
Only setup needs packages.

```sh
uv sync --project integrations/openai_agents --locked --python 3.12 --default-index https://pypi.org/simple --no-build
```

## Run both controls without a key

Use a new directory each time. The command deliberately exits **1** for the
verified regression. The launcher replays each published report against the
same frozen baseline and checks the candidate and verdict.
The scripted calls must match that reference except for one refused commit on
`scoped-04`. Exit **2** covers setup errors, launcher cleanup failures, cleanup
errors surfaced by the SDK (including direct or grouped cancellation), missing
or invalid evidence, and unexpected results. The SDK can suppress some cleanup
errors internally. Never treat a partial pair as complete.

```sh
env -i PATH=/usr/bin:/bin .venv/bin/python -I integrations/openai_agents/run.py --out reports/sdk-01
```

| Report | Expected independent verdict | Gate exit |
| --- | --- | --- |
| `reference.json` | 6/6 fixture pass | 0 |
| `approval-bug.json` | 5/6 regression on `scoped-04` | 1 |

The second script tries to commit a proposal without approval. The synthetic store
refuses it and stays unchanged. The attempt itself fails the check.
Both reports must have `release_authorized: false`.

The [launcher](../../docs/connect-agent.md) gives each candidate a temporary home
and only the five closed tools of the local `scoped-validation-v1` suite. It replays
the evidence against the frozen scoped reference before publishing each fresh report.
The SDK candidate disables tracing and blocks Python internet sockets. Stdio reads
have a 60-second timeout, the connection closes on exit or cancellation at 240
seconds, and the launcher enforces a 300-second limit per candidate. Use a trusted
disposable environment without credentials. These controls provide no OS sandbox.

## Verify

```sh
.venv/bin/python -m pytest -q -rs tests/test_openai_agents.py
```

CI requires both the control pair and the cancellation test to pass. A local skip
means the SDK run remains unverified. To [replay](../../docs/suite-mcp.md) either report without the SDK,
run the following with the corresponding filename.

```sh
env -i PATH=/usr/bin:/bin .venv/bin/python -I -m agent_release_gate.suite_report \
  --baseline integrations/deepagents/captures/scoped/reference.json \
  --report reports/sdk-01/approval-bug.json
```
