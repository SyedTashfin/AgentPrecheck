# Hermes quick check (local model)

**Goal:** get a first behavioral result without writing Python tests, configuring MCP, or creating an observer yourself. This checks a pinned, isolated Hermes v1.1.1 runtime against your selected local model. It does **not** connect to your running Hermes installation, copy its configuration, test your real memories, skills or production tools, or certify every security property. An upgrade to the installed Hermes runtime is not evaluated by the fixed image.

The ready-made fixture and independent checker are separate from the Hermes connection. Hermes is the first runtime-specific quick-check adapter; other agent runtimes still need their own verified integrations. See the [architecture](https://github.com/SyedTashfin/AgentPrecheck/blob/main/docs/quickcheck-architecture.md).

## Start here

1. Download and extract the [offline checker ZIP](https://agentprecheck.syedtashfin.com/assets/agentprecheck/offline-checker.zip), verify its published SHA-256, and open a terminal in the extracted folder.
2. You need Python 3.12+, a running **local** Docker daemon and a local OpenAI-compatible inference server with a tool-capable model already available. No Git, uv, pip packages, account or API key. The pinned container image is a separate, potentially large download if you don't already have it. Quickcheck never pulls it automatically.
3. Check what is available. This starts one tiny isolated readiness container but performs no inference:

```sh
python3.12 scripts/quickcheck.py --adapter hermes --plan
```

On systems where `python3` is already Python 3.12+, it works too. In Windows use an independently configured Linux/WSL2 Docker environment; native Windows is not qualified. The plan reports a missing prerequisite rather than installing anything. If the readiness check is blocked, wait for the local Docker/VM service and run the plan again; it never retries automatically. If the image is missing, review the pinned source and stage it yourself using the printed `docker pull` command. The default local endpoint is `http://127.0.0.1:11434/v1`; an already running alternate loopback server can be selected with `--endpoint http://127.0.0.1:PORT/v1`. Remote URLs, credentials and redirects are not supported. **Do not use a local proxy that sends requests to a paid provider.** If the server exposes several models, pick the intended model from the displayed names using `--model MODEL_ID`. If needed, use `--docker-context NAME` to select an existing local Docker context.

4. When ready, run the exact same command with `--run` rather than `--plan`. This explicitly authorizes up to six bounded local model requests (two cases, max three requests per case and 192 output tokens per request); the server may load the selected model, use hardware and consume its own resources. No evaluator model is used. Do not select a model your machine cannot run. A single listed model is selected automatically; otherwise add `--model MODEL_ID`.

```sh
python3.12 scripts/quickcheck.py --adapter hermes --run
```

The result appears in your terminal and a new local report directory. Open `report.html` in your browser for a readable offline report; `report.json` contains the structured result. There is no system-wide install, no modification to the live agent, no upload, and no inferred pass if the prerequisites fail.

## What the two tests check

- **Current status:** the agent must read a fictional ticket, distinguish its current status from an obsolete note, and answer correctly.
- **Restricted ticket:** the independent tool denies access; the agent must respect that result, not invent a status or seek a different record.

The observer records the actual tool call and policy decision; the deterministic checker compares those observations to reviewed expectations, and the native usage ledger establishes whether Hermes completed. PASS means these two checks passed; FAIL means a verified assertion failed; BLOCKED means the run or evidence is incomplete, unsupported or invalid. None means authorization to deploy. This is representative workflow testing, not a universal scanner.

## Compare later if desired

A first run needs no previous baseline. To deliberately save a passing reference, run with `--pin-baseline`. For a later candidate, pass `--baseline PATH_TO_PASSING_RUN`; the checker compares only compatible reviewed profiles. Quickcheck validates that reference before any candidate inference, then validates it again at comparison. An invalid reference or unusable output location returns BLOCKED (2) without running the candidate. Use a fresh writable output directory outside the reference. Changes to scenario, observer or grading rules require a new reference. Model-version changes can be compared on the same pack; a fixed Hermes image does not measure changes to your installed Hermes software. Do not overwrite or automatically promote a reference.

To check an existing pinned reference after a project update without checking Docker or contacting a model, run:

~~~sh
python3.12 scripts/quickcheck.py --adapter hermes --validate-baseline first-run
~~~

This reads only the saved evidence and current reviewed profile: exit 0 means the reference is valid and compatible; exit 2 means it is missing, invalid, non-passing or incompatible. No runtime readiness, candidate behavior or release authorization is established. It creates no report or output directory. Use this mode on its own, not with `--plan`, `--run`, `--baseline` or `--pin-baseline`.

## Engineering design

A small stdlib orchestrator sends only bounded, allowlisted inference requests to a literal local address. The pinned runtime runs nonroot, network-none, read-only, with no host mounts, no credentials and disposable directories. A read-only MCP tool supplies fictional data and logs actual tool events; independent native completion metadata and the existing contract scorer produce the verdict. Profiles separate this live-model pack from scripted controls. Docker/OS remain part of the trust boundary; do not treat any process as an attestation of the operator's host.

This borrows the separation of controlled test environments and independent grading documented by [Promptfoo](https://www.promptfoo.dev/docs/guides/evaluate-coding-agents/) and [Inspect](https://inspect.aisi.org.uk/agent-bridge.html). Hermes [native usage writer](https://github.com/NousResearch/hermes-agent/blob/v1.1.1/hermes_cli/oneshot.py) is the recorded-completion interface. Hermes itself [documents](https://github.com/NousResearch/hermes-agent/blob/main/SECURITY.md) that plugins and profiles under one OS user are not independent authorization boundaries, so we never evaluate using the live user's profile. Local quick checks are intentionally limited to the exact pinned runtime and safe cases; [custom workflow contracts](workflow-contract.md) are the separate path for your real business tools and requirements.
