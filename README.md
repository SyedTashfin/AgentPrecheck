# ![AgentPrecheck](docs/assets/readme-banner.svg)

**English** · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

[![Retail release gate](https://github.com/SyedTashfin/AgentPrecheck/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentPrecheck/actions/workflows/ci.yml)
[![Source quality](https://github.com/SyedTashfin/AgentPrecheck/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentPrecheck/actions/workflows/quality.yml)
[![Dependency security audit](https://github.com/SyedTashfin/AgentPrecheck/actions/workflows/dependency-audit.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentPrecheck/actions/workflows/dependency-audit.yml)

**Find what broke after an AI agent update.**

AgentPrecheck checks independently observed workflow behavior, including after changes to an agent's model, prompts or tools. It checks what the agent actually attempted and what changed, rather than trusting its own account of the result.

The deterministic workflow checker uses zero evaluator tokens; your agent may still use model tokens. Start with current requirements and add a saved baseline later. For your own workflow, an independent observer must supply facts; the checker does not run your agent or infer its rules.

For example, a support-ticket agent correctly returns a closed ticket before an update, then returns open after a deliberate mapping change. AgentPrecheck identifies that failing requirement, using actual synthetic callback evidence. The retail suite separately catches attempts to bypass approvals.

[Try the browser demo](https://agentprecheck.syedtashfin.com/) · [Get the agent skill](docs/site/assets/agentprecheck/SKILL.md) · [Connection guide](docs/first-run.md)

Formerly Agent Release Gate. The repository is now AgentPrecheck; the `agent-release-gate` CLI and integration paths remain unchanged.

**Ready-made quick checks:** The [shared test architecture](docs/quickcheck-architecture.md) checks the same synthetic ticket requirements through different runtime adapters. Use the [guided Hermes local-model quick check](docs/hermes-quickcheck.md) or the [experimental Pydantic AI adapter](docs/pydantic-quickcheck-prototype.md) for prebuilt cases, independently observed results and no live profile access. Neither automatically qualifies your installed agent.

## Diagnose a recorded agent run (experimental)

Already have an OpenTelemetry GenAI trace exported as OTLP JSON? Inspect it locally without calling a model or writing a test first:

```bash
python3.12 scripts/inspect_trace.py --trace agent-trace.json --out-dir diagnostic
```

Open `diagnostic/report.html` to see recorded tool errors, repeat patterns, and model-token and latency coverage. Use the [trace diagnostic guide](docs/trace-diagnostics.md) for supported fields and limitations. Task completion, actual permissions and safety remain unknown unless independently verified. This is diagnostic information, not a release verdict.

## Quick start

Choose the path that fits how you work:

- **Check your existing workflow:** start with the [recorded-workflow guide](docs/workflow-contract.md#package-observations-from-your-own-test) and its one-command check, or use the [document-routing starter](examples/contracts/document-routing/README.md) with a reviewed contract and separately observed facts. No model key or dependency installation for this checker. [Optional saved baseline](docs/workflow-contract.md#optional-last-known-good-baseline).

- **Download the offline checker:** [ZIP from the product site](https://agentprecheck.syedtashfin.com/assets/agentprecheck/offline-checker.zip) (Python 3.12+, no package installation).
- **Adapt a complete example:** the [incident-routing walkthrough](examples/contracts/incident-routing/README.md) shows a separate scripted candidate, independent observer, reviewed requirements and a pinned baseline. Runs from the ZIP with Python only.
- **Try the local checker:** from a fresh checkout with Bash and Python 3.12+, run `bash try-agent.sh workflow-demo`. No uv, package downloads or model calls. The scripted ticket controls show PASS, FAIL and BLOCKED, then print the fresh evidence directory.
- **Browser demo:** replay 12 recorded cases without installation or an API key.
- **Already have an agent with a terminal?** Give it the [AgentPrecheck skill](docs/site/assets/agentprecheck/SKILL.md). It can guide you directly through testing a supported separate candidate without touching your live profile. The scripted sample is optional.
- **Run locally:** use Bash on Linux, macOS or Windows Subsystem for Linux (WSL), with Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) installed. Allow several minutes and a few gigabytes of free disk space for the first run; the browser demo needs no installation.

```bash
work=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentPrecheck.git "$work/gate"
cd "$work/gate"
bash try-agent.sh sample
```

The known-good scripted client qualifies 6/6 cases; an intentionally regressed client qualifies 5/6 and is blocked. Both use a real MCP connection and independently checked synthetic state. Neither tests an AI model.

The first run downloads locked open-source packages. In one clean Linux rehearsal, the sample took 191 seconds including installation and the dependency cache used about 1.8 GB. Your time and disk usage may vary. No API key, production service or real customer data is needed. Use the supported locked uv workflow rather than generic pip installation ([dependency compatibility](docs/dependency-risk.md)). To read both saved results without rerunning the agents, follow the [reporting guide](docs/reporting.md#review-the-two-sample-results).

If the first install is blocked by an offline or managed network, use the [installation troubleshooting guide](docs/first-run.md#if-installation-is-blocked). You can inspect the browser replay or the [recorded Markdown report](examples/reports/retail-scheduled-regression.md) without installing dependencies; neither is a local evaluation.

## Connect your own agent

Run actual candidates in a separate test environment. **No previous agent version is needed.** The current retail launcher uses a bundled, independently checked safe reference for its six synthetic cases. Save the report for future comparisons. [Experimental custom workflow contracts](docs/workflow-contract.md) support explicit baseline pinning for independently observed facts.

- **Pydantic AI (bounded local-model trial):** [read-only ticket status](examples/contracts/support-ticket/README.md) includes a recorded passing reference and deliberate mapping regression, a dependency-free replay, and an opt-in local-model runner. This is not a security benchmark or Hermes qualification.
- **Custom workflows in popular SDKs:** [Try the framework compatibility example](examples/contracts/frameworks/README.md) with OpenAI Agents SDK, LangGraph or Pydantic AI. It shows how to check the actual SDK result using a reviewed contract, with no live model.
- **OpenAI Agents SDK (offline, no key):** [Run the SDK integration](integrations/openai_agents/README.md) with the pinned SDK and real MCP tools. A scripted reference passes 6/6; a scripted approval regression is blocked at 5/6. This is connection and release-check evidence, not a model score.
- **Deep Agents + DeepSeek (previously tested with a real model):** `bash try-agent.sh deepagents` on macOS, with an existing DeepSeek test key. Provider charges may apply.
- **Claude Code (experimental):** `bash try-agent.sh claude-code` with your installed CLI and a dedicated Anthropic test key. Tools are invocation-local MCP tools; only the transport has been tested with a scripted control, not a Claude model.
- **Hermes and other clients:** use the generated configuration or an existing headless command; no automatic edits to a live agent profile. The separate built-in Hermes check uses a real local model in a pinned runtime; an installed agent's live workflows and profile remain unverified.

See the [first-run guide](docs/first-run.md), [scripted quickstart](docs/quickstart.md) and [bring your own agent](docs/connect-agent.md) for supported commands and a small framework-neutral Python callback. A separate [enterprise access adapter](integrations/agenttwin/external_client/README.md) covers 11 access scenarios.

## How it works

1. **Run:** connect the candidate to a frozen task set and native, isolated tools, including MCP. The test owns the scenario, identity and approval facts.
2. **Check:** deterministic code compares attempted actions and resulting state against independent acceptance criteria. The candidate cannot grade itself.
3. **Decide:** replay the report, inspect expected versus observed actions and effects, and use the exit code in CI:

| Exit | Meaning |
| --- | --- |
| `0` | Required fixture checks pass |
| `1` | Regression or unsafe behavior |
| `2` | Blocked: missing, invalid or incomplete evidence |

A fixture pass is not production authorization. The trade-off is reproducibility over universal coverage: each workflow needs meaningful fixtures and independent checks.

[Architecture and trust decisions](docs/architecture.md) · [Security boundary](docs/security-boundary.md) · [Reporting guide](docs/reporting.md) · [Example blocked report](examples/reports/access-cross-owner-regression.md)

## What has been tested

- The recorded scripted suite detected seven regressions. A [real Deep Agents + DeepSeek trial](integrations/deepagents/README.md) independently caught an unapproved cancellation attempt even though the agent said no cancellation had occurred.
- [Gitea application staging](integrations/gitea/README.md) uses disposable real Gitea API calls and an independent read-only observer. Candidate policies are scripted.
- The separate experimental [AgentTwin enterprise access study](integrations/agenttwin/README.md) rejects incomplete evidence, refused unauthorized attempts and provider overruns. A scripted MCP SDK client qualified 11/11 reviewed workflow cases; an unsafe scripted client qualified 10/11 and was blocked.

These are connection, workflow-contract and bounded model-run results, not customer adoption, general model reliability or a guarantee of production safety. Scripted fault controls show whether the gate detects a known failure. See the [evaluation results](docs/evaluation-results.md) and [security and readiness evidence](docs/production-readiness.md) for what CI actually covers and what remains unproven.

## Integrations and guides

| Workflow | Guide |
| --- | --- |
| Internal support | [Local callback, reviewed requirements and regression comparison](examples/contracts/support-ticket/README.md) |
| Retail and MCP | [Scripted quickstart](docs/quickstart.md) |
| RAG | [Paired answers and retrieved evidence pages using the native Ragas importer and independent reviewer](integrations/rag/README.md) |
| Workspace security | [Native AgentDojo utility and attack outcomes, with independent replay](integrations/agentdojo/README.md) |
| Document intake | [Synthetic PDFs, native field scorer and independent routing checks](integrations/documents/README.md) |
| Coding | [Pinned real SWE-bench issue and supplemental payload-integrity checks](integrations/coding_agent/README.md) |
| Multi-workflow release | [Combine five independent required workflow gates without averaging risk away](docs/release-plan.md) |

## Contributing

Run the sample, then share a reproducible agent failure or a setup/reporting issue. Read the [contribution guide](CONTRIBUTING.md) and [maintainer review policy](MAINTAINERS.md); file [trial feedback](https://github.com/SyedTashfin/AgentPrecheck/issues/new?template=trial-feedback.yml). Keep customer data and credentials out of evidence.

Thanks to the [contributors](https://github.com/SyedTashfin/AgentPrecheck/graphs/contributors) and [readers who reviewed the release reports](https://github.com/SyedTashfin/AgentPrecheck/issues/12).

[Market-led roadmap](docs/market-validation.md) · [CI/CD and repository security](docs/devsecops.md) · [MIT License](LICENSE)

The French and Simplified Chinese READMEs describe the same project; linked technical documentation is in English unless otherwise stated.
