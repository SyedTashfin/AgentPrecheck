# AgentPrecheck offline checker

Check your existing workflow results against reviewed requirements or compare
with a saved passing reference. This bundle contains only the Python standard
library checker, observer packager, starter, offline Hermes usage-ledger adapter
and small synthetic examples. It requires Python 3.12+, not Git, uv, an API key, or a model download.

## Test a real Hermes candidate with your local model

The optional Hermes quick check is the first runtime adapter for the independent quick-check engine. It handles two read-only test cases, observation and reporting. It requires local Docker, a staged pinned Hermes image, and a local compatible model server; no live profile is read or changed.

```sh
python3.12 scripts/quickcheck.py --adapter hermes --plan
```

The plan starts a tiny isolated readiness container, without inference. Use `--run` rather than `--plan` to explicitly authorize limited local inference. See [HERMES-QUICKCHECK.md](HERMES-QUICKCHECK.md) in this ZIP for exact prerequisites and scope; the same guide is [online](https://github.com/SyedTashfin/AgentPrecheck/blob/main/docs/hermes-quickcheck.md). This tests an isolated pinned Hermes runtime and the selected local model, not your installed agent’s real settings, memories or tools. See [QUICKCHECK-ARCHITECTURE.md](QUICKCHECK-ARCHITECTURE.md) for how adapters and the shared checker fit together. The [experimental Pydantic AI adapter](PYDANTIC-QUICKCHECK.md) is also included as lightweight source, with separate hashed build recipes; no SDK or image is automatically downloaded.

## Start from a complete, adaptable example

Extract the ZIP into a new directory. Using Python 3.12+, run:

```sh
python3 examples/contracts/incident-routing/run.py --scripted --out incident-run
```

The fictional incident-routing workflow runs an actual local scripted candidate
against a test-owned in-memory queue. It demonstrates a passing run, a wrong
queue regression, missing evidence, and a pinned passing baseline. The
[example walkthrough](https://github.com/SyedTashfin/AgentPrecheck/tree/main/examples/contracts/incident-routing) (also included at
`examples/contracts/incident-routing/README.md`) shows the
separate candidate, fixtures and observer, how to adapt them, and exactly how
to inspect the local evidence. This exercise needs no SDK or model; it does not
qualify your own agent.

## See the support-ticket checker work

Extract the ZIP into a new directory and open a terminal there. Run:

```sh
python3 examples/contracts/support-ticket/run.py --out trial-results
```

On Windows PowerShell, use `py -3.12` instead of `python3`. Pick a fresh output
name on every run. The scripted ticket controls should yield reference PASS (0),
changed mapping FAIL (1), and missing evidence BLOCKED (2). The command exits 0
only when all expected controls occurred. It does not evaluate your own agent.

## Check your own tests (no earlier version needed)

1. Review the intended rules and evaluation profile. See the example
   `examples/contracts/document-routing/draft.json` and `profile.json`.
2. Prepare a contract with `python3 scripts/workflow_starter.py --draft draft.json
   --profile profile.json --reviewed --out contract.json`. Acknowledge review
   only after reading the inputs.
3. Have your own integration test or tool-side observer record typed facts and
   retained redacted evidence in an isolated test environment. Never use an
   agent's unsupported self-report. The observer example is
   `examples/contracts/observer-packaging/record.py`. Package real observations
   with `python3 scripts/package_observations.py --help` if needed.
4. For existing normalized observer results and evidence, package and check in one command (using a fresh report directory):

```sh
python3 scripts/check_recorded_workflow.py --contract contract.json \
  --profile profile.json --results results.json --evidence-dir evidence \
  --candidate-id my-agent-v2 --trusted-observer --out-dir precheck-v2
```

This produces `precheck-v2/observations.json` and `precheck-v2/report.json`, with the same exact exit codes and rules as the two separate commands. Supply `--baseline` and `--baseline-observations` together if you have pinned a passing reference; use a different candidate ID for each compared version. This does not start your agent or infer business rules; retain the observer's original evidence.

If you already packaged current observations, check them directly with:

```sh
python3 scripts/workflow_contract.py check --contract contract.json --observations current.json --report current-report.json --summary
```

Exit 0 = all specified assertions passed, 1 = at least one failed, 2 = evidence
missing/blocked/invalid. Save a passing observation and its reviewed profile
and contract. Once independently reviewed, pin it deliberately:

```sh
python3 scripts/workflow_contract.py pin-baseline --contract contract.json \
  --observations precheck-v2/observations.json --baseline known-good.json
```

For the next candidate, rerun the documented one-command check with its new
results/evidence, a new candidate ID/output directory and both
`--baseline known-good.json --baseline-observations precheck-v2/observations.json`.
Do not overwrite or silently promote a baseline. Failed reports show case IDs,
field names, operators and evidence hashes but not raw values. Find the case's
`evidence_file` in your `results.json`, open that retained redacted evidence
locally and compare the fact with its expected value in the reviewed contract.
Evidence integrity can be re-verified against separately retained digests with
`python3 scripts/package_observations.py --verify-existing` (see `--help`).

Use the same commands as required CI checks; preserve evidence securely. The
checker uses zero extra model tokens, but any actual agent run may use its own
model. This is not an agent sandbox, a universal prompt-injection scanner, or
an authorization to deploy. Customer-specific fixtures, a trusted independent
observer and real staging still matter.

Full instructions: https://github.com/SyedTashfin/AgentPrecheck/blob/main/docs/workflow-contract.md

The included manifest lists exact SHA-256 digests of the bundled files; it is
not a signature. The published ZIP checksum is separately available from the
project landing page. Use the same reviewed release in CI and local tests.

For a contained Hermes v1.1.1 test, the optional `examples/contracts/hermes-usage/README.md` shows how to combine a native usage ledger and operator-paired independent business observations. It never starts Hermes.

## Inspect a saved agent trace (experimental)

If you already have a local OpenTelemetry GenAI OTLP JSON export:

```bash
python3.12 scripts/inspect_trace.py --trace agent-trace.json --out-dir diagnostic
```

Open the generated `diagnostic/report.html`. This offline route reads telemetry without model calls or credentials; it does not run the agent or prove safety. Missing evidence stays unknown. See the [trace diagnostics guide](https://github.com/SyedTashfin/AgentPrecheck/blob/main/docs/trace-diagnostics.md).
