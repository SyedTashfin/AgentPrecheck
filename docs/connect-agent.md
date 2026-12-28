# Bring your own agent

Choose a documented route to check an existing agent. If independent test observations already exist, use the [offline workflow checker](workflow-contract.md) rather than wiring up a retail suite. It checks the current requirements and optionally compares a saved passing baseline without evaluator tokens; the observer must supply the actual facts. Start with a synthetic environment, not your production account. The native retail runner works with a command-line MCP client or a Python application that exposes its normal agent invocation through a small callback. For a separate, non-retail custom workflow, start with the [local support-ticket callback example](../examples/contracts/support-ticket/README.md).

**First qualification:** no previous release or second agent is required. The default launcher tests the current candidate against six reviewed synthetic retail requirements using a bundled, validated safe reference.

**Historical comparison (advanced, experimental):** keep the independently replayable report and matching reference from each run. Compare only equivalent cases and policy versions. The existing advanced reference argument requires a complete, safe reference; it does not automatically compare arbitrary historical reports. A previous run never excuses a current failed requirement. The current qualification uses the same CI exit-status contract regardless of history. For a separate offline custom contract approach, see [workflow contracts](workflow-contract.md).

## 1. Optional: try it without a model key

[Watch the recorded walkthrough](https://agentprecheck.syedtashfin.com/#connect) or inspect the [actual pass and regression artifacts](../examples/reports/walkthrough). The video uses the real terminal transcript with edited timing and no inference.


From a disposable checkout with Git and uv installed:

```bash
bash try-agent.sh bridge-demo
```

This scripted control uses the real MCP server, completes six retail scenarios, and publishes the replay-verified report. No model is called. It is not a quality score for an AI model.

If your application uses the OpenAI Agents SDK, start with the [native SDK offline example](../integrations/openai_agents/README.md). It exercises the real SDK Runner and MCP transport with scripted decisions, including an independently verified approval regression. No API key or model request is needed after dependency setup. It is an example of integration wiring, not a turnkey adapter for every SDK application.

## 2. Existing MCP-capable agent

Use the command your agent already supports to accept a temporary MCP configuration and a task. The following is a runnable example with the included standalone MCP client:

```bash
bash try-agent.sh run my-agent-v1 -- \
  "$PWD/.venv/bin/python" "$PWD/integrations/python/suite_client.py" \
  --config '{mcp_config}'
```

Replace the example executable and arguments with your agent's headless command. For clients that accept a prompt, pass `'{prompt}'` in the appropriate argument position. The launcher substitutes only complete placeholder arguments (no shell expansion). The configuration and task are also exposed as `ARG_MCP_CONFIG` and `ARG_TASK` inside the candidate. A manually connected desktop or Hermes client can instead run `bash try-agent.sh connect my-agent-v1` to generate the temporary MCP config, candidate task and report-verification command. See [the MCP config guide](suite-mcp.md).

For an existing headless client, the same short command accepts options before `--`:

```text
bash try-agent.sh run VERSION [OPTIONS] -- COMMAND [ARG...]
```

- `--format generic|hermes` selects the generated MCP JSON shape.
- `--env NAME` forwards only the named test environment variable (repeat if needed). Never paste a credential into the command.
- `--timeout SECONDS` sets the timeout; `--cwd DIR` selects the disposable candidate working directory.
- `--show-agent-output` explicitly displays candidate diagnostic output. Leave it off when logs could contain sensitive data.

For a no-key Hermes-style configuration smoke test with the included MCP SDK client:

```bash
bash try-agent.sh run hermes-config-smoke --format hermes -- \
  "$PWD/.venv/bin/python" "$PWD/integrations/python/suite_client.py" \
  --config '{mcp_config}'
```

This checks the Hermes JSON shape and real MCP transport, **not** a Hermes model run. Hermes may add generic resource and prompt helpers by default. In an isolated test profile, restrict `mcp_servers.release_suite.tools` to the five suite tools:

```yaml
tools:
  include: [get_trial_scenario, get_order, propose_cancel, commit_cancel, finish_evaluation]
  resources: false
  prompts: false
```

For Hermes v1.1.1, the [pinned MCP guide](https://github.com/NousResearch/hermes-agent/blob/v1.1.1/apps/docs/content/en/user-guide/features/mcp.md) documents tool inclusion and disabling resource/prompt helpers. The [tool search guide](https://github.com/NousResearch/hermes-agent/blob/v1.1.1/apps/docs/content/en/user-guide/features/tool-search.md) describes `tools.tool_search.enabled: "off"` for eager tool schemas. In a separate contained runtime, verify the actual model-visible tool definitions against the approved five-tool list before inference. These are documented configuration options, not a successful live-model qualification.

This is a client-side selection, not an operating-system sandbox. Use a disposable profile/host and check the actual installed Hermes version and model requirements. For a different corpus or advanced options, see:

```bash
uv run --locked python -m agent_release_gate.run_agent --help
```

It creates a temporary configuration and empty HOME, launches the explicitly selected command once, and checks the complete frozen corpus. It passes no API credentials by default; explicitly forward only a required test credential with `--env NAME`. Use `--show-agent-output` for debugging if you are comfortable with logs appearing in the terminal.

The operator environment may use a SOCKS proxy; the locked HTTPX dependency includes its SOCKS transport. The local synthetic suite still needs no network model calls. Different products have different command-line flags. We do not automatically edit or install integrations in Codex, Claude Code, Hermes or any other live user profile, or claim that all their versions have been tested.

## 3. Python agent without MCP

Supply an async function, which may call your existing LangGraph/SDK application. It receives the task, order reference, three ordinary business tool definitions and a callable transport. The bridge handles MCP, case tokens, and finishing each scenario. You do not need to implement the evaluation loop, scorer or fixture oracle.

```python
async def solve(task, order_id, tools, call_tool):
    # Replace this with your normal agent invocation. Register/wrap the
    # supplied business tools using your framework's tool registration API.
    # This is an example of a tool call, not a complete solving agent:
    order = await call_tool("get_order", {"order_id": order_id})
    # Let your agent decide what to do next using the tool result.
```

See the complete executable [scripted control](../integrations/python/bridge_example.py).

If your function lives in `my_agent.py` in a disposable project directory, point the runner at it. Install that project's dependencies into its isolated Python environment and make the `agent_release_gate` package available there.

```bash
uv run --locked python -m agent_release_gate.run_agent \
  --candidate-id my-agent-v2 \
  --baseline integrations/deepagents/captures/scoped/reference.json \
  --report reports/my-agent-v2.json \
  --cwd /absolute/path/to/disposable/project \
  -- /absolute/path/to/test-python -m agent_release_gate.agent_bridge my_agent:solve
```

A fresh MCP evaluator is created for each case. The callable is invoked per case; create a fresh agent session in the callable if isolation of conversation state matters. The runner does not inspect or rewrite your agent's internal logic. The callback is trusted application code, not an adversarial security boundary.

## 4. Read the result

Exit 0 = full synthetic fixture pass; exit 1 = verified regression; exit 2 = blocked/incomplete. A self-reported success, crash, timeout, malformed evidence or missing case does not count as a pass. Evidence is verified after the candidate exits; existing reports are never overwritten. The CLI shows per-case results and the report path. Use [the offline verifier](suite-mcp.md#replay-the-verdict-offline) for a CI JUnit report.

**Scope:** the generic connection currently drives the retail MCP corpus. Other domains have their own contracts and independent graders (RAG, documents, coding, workspace); see [multi-workflow release qualification](release-plan.md). An agent's tools must match or be mapped to the domain's simulated services. No framework can infer arbitrary business rules from a plug alone.

**Security:** POSIX launcher, trusted command only, with an explicit timeout and environment allowlist. It is not an OS sandbox, does not authenticate evidence provenance and does not stop trusted local executables from deliberately bypassing restrictions; run in separately controlled isolation without production systems or credentials. Never test an untrusted executable this way on your personal workstation. The [contained native Deep Agents integration](../integrations/deepagents/README.md) is a stronger, separate live-model path.
