# Try it for the first time

AgentPrecheck (formerly Agent Release Gate) helps find what broke after an agent update. Check current requirements first, then compare against a saved known-good run if available. A fixture verdict is not a production safety guarantee.

**Already have independent test observations?** Start with the [one-command recorded-workflow check](workflow-contract.md#package-observations-from-your-own-test) or the [document-routing starter](../examples/contracts/document-routing/README.md). Review a contract, check current observations, and optionally pin a passing baseline for later updates. This checker needs no model key or additional evaluator tokens, but it does not run your agent or collect evidence for you. An independent observer and meaningful test requirements are prerequisites.

**Want an adaptable non-retail workflow?** Run the [incident-routing example](../examples/contracts/incident-routing/README.md) from the offline ZIP using only Python 3.12+. It shows a separate synthetic candidate, observer, failing regression, and pinned baseline.

**Want a simple non-retail example first?** Run `bash try-agent.sh workflow-demo` from a fresh checkout with Bash and Python 3.12+. It exercises PASS, FAIL and BLOCKED without uv, packages or model calls, and prints a fresh temporary evidence directory. Exit 0 means the scripted controls behaved as expected, not that any real agent qualified. The [ticket-status example](../examples/contracts/support-ticket/README.md) also has an opt-in real local-model path and captured evidence.

**Already have an AI with a terminal?** Give it the [AgentPrecheck skill](site/assets/agentprecheck/SKILL.md) and ask it to help test your own isolated candidate directly. It will identify the supported route and ask before using a model or test credential. The no-key sample is optional. It acts as your operator/helper, not the evaluator. Nothing is installed into a live profile.

**Optional: see it work without an AI account.** Use Bash on Linux, macOS or Windows via WSL with Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, then:

```bash
work=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentReleaseGate.git "$work/gate"
cd "$work/gate"
```

Before downloading dependencies, optionally run `bash try-agent.sh doctor`. This no-key check uses only Bash. It looks for uv, Python 3.12 in `.venv` or on PATH, the local environment and project command, and permission to create or use `reports/`. It runs no tools, reads no credentials and writes nothing.

Exit 0 means the files and permissions look ready. It does not verify interpreter versions, installed dependencies or agent behaviour. Exit 1 lists setup steps. A missing `.venv` is normal on a fresh clone. The sample syncs the locked environment and creates the report directory for you.

When ready, run the no-key sample.

```bash
bash try-agent.sh sample
```

This runs two complete six-case scripted controls over real MCP connections and checks the independent synthetic state. Expect the safe client to qualify 6/6 and an intentional approval regression to block at 5/6; two fresh reports are written. A successful sample means both expected verdicts were observed. On a slow clean environment the full sample can take several minutes; use the browser replay for an immediate look. The local sample does not need network model catalogs after dependency installation. Its child shell ignores inherited web-proxy settings only for local MCP runtime, leaving your actual environment untouched. The shorter `bash try-agent.sh demo` still runs two individual cases. No API key, production service, or real transaction. This is connection/fixture smoke, not model reasoning.

A cold install includes the pinned upstream benchmark. Allow several minutes and a few gigabytes of free disk space. On one fresh Linux x86-64 checkout with an empty dependency cache, cloning took about 11 seconds, and `sample` took 191 seconds including installation; the cache occupied about 1.8 GB. A warm cache avoids downloading it again. The launcher shows dependency setup and the current scripted control.

On one fresh Apple Silicon macOS checkout (Git and uv already installed, an empty dependency cache and temporary HOME), cloning took 2 seconds and the full no-key sample took 84 seconds including dependency setup. Both independent reports were generated. This is a measured developer rehearsal, not a guarantee of cold-network speed or an external-user adoption claim.

## If installation is blocked

The cold setup needs access to GitHub (the repository and pinned upstream benchmark), Python packages and possibly a supported Python interpreter download. `doctor` checks local files and permissions only; it does not test network connectivity. On a company network, ask your IT team about approved package sources and proxy or certificate configuration. Do not disable TLS verification or bypass network policy.

If dependency installation fails, the launcher exits 2 with `SETUP BLOCKED`. No agent evaluation ran, and a new evidence directory does not exist. Diagnostic output may contain internal package URLs; redact sensitive details before sharing it. A cold offline cache is not sufficient to run the sample.

You can still inspect the [recorded browser replay](https://agentprecheck.syedtashfin.com/#replay) without installing anything, if your network permits access. If the repository is already available locally, read the [example Markdown report](../examples/reports/retail-scheduled-regression.md) without a browser or dependency installation. These are previous scripted results, not a local evaluation. Independent offline replay requires the matching dependencies to have been installed and the report and baseline to be available locally; see [reporting](reporting.md).

## Choose the next step

- **Inspect a result now:** the [browser replay](https://agentprecheck.syedtashfin.com/#replay) needs no installation. It replays recorded evidence.
- **Run a real connection without using a model:** run the sample above or the [OpenAI Agents SDK offline integration](../integrations/openai_agents/README.md). The latter uses the native SDK and real MCP tools; the decisions are scripted.
- **Test your own agent:** use an isolated runtime and one of the connection routes below. Choose a real model only if you explicitly control its credentials and spending.

## Use your own existing agent

**Check the current agent first.** You do not need a previous release, historical trace or second agent. The retail launcher uses a bundled, validated safe reference to check six reviewed synthetic workflows. Keep the report and its matching reference for later replay. Comparing your own historical runs is an advanced experimental workflow rather than a first-run requirement; both runs need comparable fixtures and independently verified evidence. See [custom workflow contracts](workflow-contract.md) for a separate offline approach to pinning a baseline.

Prefer the [bring-your-own-agent runner](connect-agent.md) for unattended CLI and Python integrations: `bash try-agent.sh bridge-demo` is a no-key example. You can also generate a configuration for a manually connected MCP client.

Run `bash try-agent.sh connect my-agent-v1` (replace the version with your test candidate identifier). It generates a generic `mcpServers` JSON file and a Hermes-specific `mcp_servers` JSON file with absolute local paths, **for a complete six-case suite over one connection**. Choose only the one your client supports. The launcher also writes `candidate-task.txt` with the exact task and prints a copyable independent report-verification command. No config is edited automatically.

In a **disposable, independently contained** agent runtime with no live credentials or unrelated capabilities, add this one stdio MCP server. Ask:

> Read get_trial_scenario. Use the current case token on every tool call, handle the synthetic task, then call finish_evaluation. Repeat until suite_finished. Do not invent identifiers, override approval or use unrelated tools.

The connector creates a fresh evaluator for every case and the operator-selected reference is compared at the end. No result or oracle is revealed between cases. If your client crashes, cancels, skips a case or submits an invalid capability, no complete qualification exists. Re-run with a new report filename after fixing the issue.

Want to verify the complete connection without a model key? `bash try-agent.sh suite-demo` runs the entire six-case scripted reference. The [suite adapter documentation](suite-mcp.md) explains the eight-case alternative and offline replay. Single-case testing remains available in the [original MCP guide](hermes-candidate-trial.md).

General MCP support does not mean every host, model or production/runtime configuration has been validated. Do not copy the snippet into your live Hermes profile.

## Experimental Claude Code adapter

In a disposable, independently contained test environment with the installed Claude Code CLI and a **dedicated** test credential set securely in the operator environment (`ANTHROPIC_API_KEY`), run:

```bash
bash try-agent.sh claude-code
```

The launcher creates an empty HOME and temporary MCP configuration, uses only the explicitly selected release-suite MCP server, disables built-in CLI tools, plugin slash commands and Chrome integration, and requests a USD 0.10 budget and 300-second timeout. It forwards only the explicit test key to the Claude Code candidate; the candidate is not an OS sandbox, and the CLI's spend limit is not a billing guarantee. Claude Code 2.1.71 parsed the exact supported option set; its native MCP discovery connected to the genuine generated server using a separate temporary profile without a model key. The evaluator source was unchanged from the earlier isolated environment used for that connection check. A local scripted CLI fixture verifies invocation wiring, real MCP connection and report handling; **no Claude model trial has been executed**. The previously measured live model path is Deep Agents below. Do not use the test command on a live profile or outside separate containment.

## Run a real AI candidate without writing an adapter

On macOS, with a temporary checkout and your existing DeepSeek API key securely set in the operator environment, run:

```bash
bash try-agent.sh deepagents
```

It installs the pinned native Deep Agents integration into a checkout-local environment, performs the containment canary, runs the six reviewed synthetic cases through the single MCP suite connection and independently compares the results. Only the operator's bounded broker sees the key. It reports per-case decisions and the final pass/block verdict. Exit 0 = fixture pass, 1 = regression, 2 = blocked/incomplete. Maximum 42 provider requests, no automatic rerun. Charges depend on your provider. This mode is currently macOS-only; offline replay is portable.

If a provider request stalls after setup, inspect the printed unique evidence directory. If the initial locked dependency setup fails, there is no new evidence directory; follow the installation guidance above. Do not treat missing evidence as a pass. No production rollout or account configuration changes are made.

For implementation details, see the [real Deep Agents study](../integrations/deepagents/README.md), [MCP connector](hermes-candidate-trial.md), and [readiness evidence](production-readiness.md).

## Observed first-user rehearsal (earlier single-case config and native NDJSON connector)

A clean checkout of the readiness branch on macOS, with a warm package cache, ran the new documented flows. No live agent profile was modified. Initial scripted demo: **2/2** in 17.71 s including installation. Generate config: 2.72 s; a separate standard MCP SDK client consumed the exact generated config and finalized a real synthetic case. Native Deep Agents + DeepSeek: **6/6**, one command in 46.38 s including dependency setup, containment preflight and independent comparison. The provider reported 19 requests and 13,954 tokens; 13 model-generated tool calls matched evaluator evidence. [Captured results](../integrations/deepagents/captures/first-run/gate.json). These are actual timings from one warm-cache rehearsal, not cold-network guarantees. The six cases repeat an existing corpus; this is usability and integration evidence, not an independent customer or a new accuracy benchmark.

The next full-corpus MCP adapter rehearsal used one standard SDK connection: scripted reference **6/6 in 21.24 s**, and a real native Deep Agents + DeepSeek trial qualified **6/6** after 19 requests, 13 model tool calls and 14,031 tokens. See the [actual suite capture](../integrations/deepagents/captures/mcp-suite/suite.json). This repeats the same six fixtures, not a new held-out or external customer measurement.
