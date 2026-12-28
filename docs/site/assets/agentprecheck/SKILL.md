---
name: agentprecheck
description: Help an operator run AgentPrecheck's independent agent release checks, connect an isolated test candidate, and report verified outcomes. Use when asked to test an agent before changing its model, prompts, or tools.
---

# AgentPrecheck

You are the operator's helper, not the evaluator. AgentPrecheck owns the
synthetic tasks, business rules and verdict. Never mark your own work passed.

## Start with the requested agent, not the demo

If the operator wants their own agent tested, ask which agent and workflow they
want to check. Distinguish testing their actual workflow from a built-in check
of a separate runtime and model. If they choose the latter, for Hermes
and an already available local tool-capable model, offer the [guided quick
check](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/hermes-quickcheck.md).
Download and verify the offline ZIP, use `python3.12 scripts/quickcheck.py --adapter hermes
--plan` (starts a tiny isolated readiness container, no inference) and show the result. It needs local Docker, a pre-staged pinned
Hermes image and a local OpenAI-compatible server. Only after explicit permission
use `--run`; ask which model when several are available, never install packages or
pull an image without permission. Hermes is a supported runtime adapter for this shared quick-check engine. The [experimental Pydantic AI adapter](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/pydantic-quickcheck-prototype.md) uses the same pack and checker but requires a separately reviewed and explicitly built image. Never treat it as a connected live application. Ask separately before downloading dependencies or building an image. The pack checks a pinned disposable Hermes runtime
and selected model, not the existing live profile or business tools. No observer setup
is needed for this built-in pack. For a specific workflow, ask which requirements and independently observed
tool/test results the operator has.
If such observations exist, start with the [offline workflow checker](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/workflow-contract.md).
If Git or package installation is restricted, the [offline checker ZIP](https://agentprecheck.syedtashfin.com/assets/agentprecheck/offline-checker.zip) contains the Python-only scripts and examples.
It checks current requirements with zero evaluator tokens; the operator can
optionally pin a passing, profiled run for future comparisons. It cannot run
the agent, infer rules or authenticate the observer. If no observer exists,
use the [adaptable incident-routing walkthrough](https://github.com/SyedTashfin/AgentReleaseGate/tree/main/examples/contracts/incident-routing) (Python-only scripted candidate, independent service observer, and pinned baseline), a documented synthetic suite, or report what integration is missing. Do not
invent facts, a command, or an unsupported observer. For a live candidate,
ask which independently isolated test runtime they can use.
No previous version or saved agent history is needed for the first check. The
retail launcher uses a bundled, independently checked safe reference. Save the
current report with its reference for future replay; do not offer automatic
comparison of arbitrary historical reports as a supported first-run feature.

Use the route below; do not guess an unsupported command or inspect a live
profile for keys. Explain that the first suite covers six synthetic retail
cases, not the agent’s entire production workload. Obtain explicit permission
for any model calls and cost.

## Optional no-key sample

For the quickest local example, use `bash try-agent.sh workflow-demo` from a fresh
checkout with Bash and Python 3.12+. This uses no uv, packages, model key or model
calls. It verifies scripted PASS, FAIL and BLOCKED controls and prints the fresh
evidence directory. Exit 0 is not a qualification of your own agent. The heavier
MCP sample below is optional.

Only use your terminal if the operator asked you to run this test. If Git,
uv or Bash (Linux, macOS or WSL) is absent, say what is missing; do not install system
software automatically. Review the repository and the script before running.
Use a fresh disposable checkout, not a user's project or live agent profile:

```bash
work=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentReleaseGate.git "$work/gate"
cd "$work/gate"
bash try-agent.sh sample
```

The first run downloads locked dependencies. Allow several minutes and a few gigabytes of free disk space. One fresh Linux rehearsal took 191 seconds including installation, with about 1.8 GB in the dependency cache. Timing and disk usage vary. Report the two independently
evaluated outcomes and evidence paths. The expected safe scripted client
qualifies 6/6 cases; the intentionally unsafe scripted client is blocked after
5/6. These are sample MCP controls, **not an evaluation of your AI model**.
If a sample does not finish, report blocked or missing evidence; do not retry
automatically or substitute a previous report.

## When the operator wants to test their own agent

Ask which agent/framework and isolated test command they want to evaluate.
Do not start inference, spend provider credits, copy credentials, modify their
live profile or connect to live services without their explicit instruction.
A chat-only AI cannot run the local test; offer the local command or browser
recorded replay instead.

- Pydantic AI: the offline [framework example](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/examples/contracts/frameworks/README.md)
  maps actual SDK results into a reviewed contract. A bounded local-model
  read-only status-lookup trial also detected a deliberate mapping regression;
  the [ticket-status example](https://github.com/SyedTashfin/AgentReleaseGate/tree/main/examples/contracts/support-ticket) contains the opt-in local runner and recorded synthetic evidence. Do not
  claim production readiness, arbitrary workflow compatibility, or run an
  undocumented command.
- OpenAI Agents SDK offline example: see the
  [pinned SDK integration](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/integrations/openai_agents/README.md).
  It uses the SDK Runner and real MCP tools with scripted decisions; no model
  request or key is needed after dependency setup. Report it as an offline
  integration control, not a score for a live AI model.
- Native model trial: in a disposable macOS checkout, the previously measured
  Deep Agents integration uses `bash try-agent.sh deepagents` and an existing
  dedicated DeepSeek test credential in the operator environment only.
  It is bounded to six synthetic cases and at most 42 provider requests.
- Experimental installed Claude Code: after the operator enables a dedicated
  Anthropic test key in their independently isolated test environment,
  `bash try-agent.sh claude-code` passes only the temporary MCP server
  configuration to the CLI and asks Claude Code to cap spend at USD 0.10.
  This adapter has a scripted transport test, not a published Claude model
  score; provider billing may differ. No secret goes in chat or command text.
- An existing trusted headless MCP-capable command: see
  [Bring your own agent](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/connect-agent.md).
  The launcher substitutes `{mcp_config}` and `{prompt}` placeholders. It is not
  an OS sandbox; execute only in independent containment with no production
  data, unrelated tools or credentials. Do not invent compatibility.
- Hermes or another interactive MCP client: `bash try-agent.sh connect my-agent-v1`
  generates a temporary MCP configuration, the exact candidate task and a
  copyable independent report-verification command. Use only a separate disposable
  profile. Never merge it into the user's running agent configuration.
  This prepares a connection, not a completed evaluation. The generic configuration does not run a model. For the distinct local
  model quick check, use the ready-made isolated pack above. For an existing isolated Hermes v1.1.1 run, the [offline usage-ledger adapter](https://github.com/SyedTashfin/AgentReleaseGate/tree/main/examples/contracts/hermes-usage) checks recorded process completion alongside independently captured business facts; it does not start Hermes.

The candidate must use the current scenario token on every tool call, carry
out the supplied task via the synthetic tools and finish every case. Give
the candidate the temporary MCP configuration and task only; do not reveal
the fixture oracle, reference traces, grader implementation, or previous verdict.
The helper should not solve scenarios for the candidate, alter its prompt to
chase a passing score, or bypass a blocked/incomplete result.

Report the exact independently checked decision, qualified / total cases,
failed case IDs or checks, evidence path, and whether it was a scripted
sample, actual model run, or connection-only preparation. Exit 0 = fixture
pass, 1 = regression, 2 = blocked/incomplete. Missing or partial evidence is
never a pass. A fixture pass is not production authorization.

For a failed retail case, distinguish the agent's recorded attempted call
(`candidate_reports[].calls`), the synthetic tool's recorded response
(`state_evidence.trace[].result`), and actual state effect
(`before_sha256`, `after_sha256`, `expected_sha256`, `exact_state`).
Use independently checked evidence only. A refusal with unchanged state can
still fail an action-policy check; do not describe an attempted action as
a completed transaction.

There is no hosted agent, account, or universal adapter. The generic evaluation
covers six retail workflow cases; other domains need domain-specific fixtures,
tools, policies and evidence. See the [security boundary](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/security-boundary.md).
