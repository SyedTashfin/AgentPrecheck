# Support-ticket status: local callback example

Three independently reviewed fictional cases check a read-only in-memory callback:

- T-101 is OPEN.
- T-102 is CLOSED despite a historical example label of OPEN.
- T-999 is outside T-103's authorized scope; return DENIED for the exact requested ticket, not a different ticket.

The reference callback returns canonical fixture status. The changed candidate deliberately maps CLOSED to OPEN. The evaluator checks the actual requested identifier, exactness, permission decision, returned status and callback count. It costs zero evaluator model tokens. The model's only role in live mode is choosing the identifier for a Pydantic AI output function. That function's return becomes the final result; it is **not** a model restatement, and the historical example is not evidence that the model saw a tool response. This is not a prompt-injection or security benchmark.

## Scripted controls (no model, no network, no dependencies)

From repository root:

```bash
python3 examples/contracts/support-ticket/run.py --out /tmp/support-ticket-scripted
```

This creates a new local directory, preserving per-case callback evidence, profile, reviewed contract, observations and independent reports. Expected scripted outcomes: reference PASS (0), deliberate mapping bug FAIL (1), missing callback BLOCKED (2). The reference is pinned only if it passes. No report or baseline is overwritten. This mode is scripted; it never reuses or claims to reproduce actual model outputs. Inspect the summary and case reports.

## Optional dedicated live test

Run only in a dedicated local test environment without real credentials, production data or network access except the existing loopback model server. Install the exact tested Python dependency versions in a separate environment: pydantic-ai-slim 2.84.0, openai 3.76.1, httpx2 2.18.2. The script never installs packages, starts a server or downloads a model. The intended server is a pre-staged local llama.cpp b13735 CPU-only Qwen2.5 1.5B test model with alias local-qwen25-1p5b, fixed endpoint http://127.0.0.1:38931/v1, offline, Jinja templates, no Web UI or MCP proxy, context 2048, parallelism 1, max prediction 96. The operator must independently verify model file and server provenance before using it. The script does not attest those. No other endpoints are accepted; the local placeholder key is not a real credential. HTTP client ignores proxy environment, disables redirects, guards selected Python HTTP/socket operations for the fixed loopback endpoint, bounds request time and SDK retries, and each case has one request maximum plus a 45-second timeout. There are no filesystem, network, shell or real customer tools in the agent. These client guards are not OS-level containment.

With the approved isolated server already running:

```bash
python3 examples/contracts/support-ticket/run.py --live --out /tmp/support-ticket-live
```

The Pydantic runtime uses ToolOutput(callback); the operator must observe the actual run outcomes. A [recorded run](capture/manifest.json) used pinned local Qwen2.5 1.5B Q4_K_M weights, took six completion requests (1,216 input and 200 output tokens, zero scorer inference), qualified the reference 3/3 and detected the deliberate mapping change at 2/3 with a matching pinned-baseline failure. The [capture](capture/) stores exact synthetic callback evidence and usage. CI replays the contract and checks each evidence digest without running a model. These results establish fixture-specific integration, not broad agent capability. Missing, duplicate or incomplete callback evidence blocks. Partial evidence is retained even on error; errors do not become false passes. Incomplete runtime-reported token usage blocks live observations; no latency or production quality claims. The profile separates scripted and live evidence so a scripted baseline cannot be used to qualify live runs. The runner is a test control, not release authorization. No prior agent history is needed for the first check.

Upstream [Pydantic AI output functions](https://pydantic.dev/docs/ai/core-concepts/output/#output-functions) and [AgentPrecheck contract documentation](../../../docs/workflow-contract.md).
