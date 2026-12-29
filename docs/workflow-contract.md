# Bring your own workflow: offline contract checks (experimental)

An agent update should be judged against the application's intended behavior, not a general model score or an unrelated benchmark. Existing domain suites remain separate: they own synthetic tools, state and independent validation. This narrow path lets teams reuse an existing independent observer or verifier. It does not replace those suites or automatically infer business rules.

## Engineering decisions

- **Task, observer, grader separation:** [Inspect AI](https://inspect.aisi.org.uk/tasks) separates datasets, solvers and scorers; [Promptfoo](https://www.promptfoo.dev/docs/providers/) supports custom providers. Here a trusted existing observer exports facts and a versioned contract defines deterministic checks. No executable expressions or runtime configuration fields are supported. Scalar strings are treated as literals; never include credentials or sensitive data.
- **Immutable, comparable runs:** [Braintrust](https://docs.braintrust.dev/evaluate/compare-experiments) and [LangSmith](https://docs.langchain.com/langsmith/evaluation-types) compare experiments on fixed datasets. Store the contract and exact observations with each report. Recompute both versions, rather than trusting a stored score. The CLI refuses to overwrite output files; this is not tamper-proof storage.
- **Outcome vs evidence:** [τ-bench](https://github.com/sierra-research/tau2-bench/blob/main/docs/evaluation.md) distinguishes actual state and actions. This offline path checks only the facts supplied by the observer; it does not prove a state transition or authenticate provenance. The candidate must not grade itself. The observer remains responsible for evidence acquisition, isolation and truthfulness.
- **Lightweight default:** Python standard library only. No model key, benchmark dependency or network service needed for the contract CLI. Domain adapters can require existing application dependencies. This is separate from the heavier native suites.
- **Fail closed:** missing, duplicate, inconsistent or invalid cases do not produce a verified report. An explicitly blocked observation produces a blocked report. A critical failure cannot be averaged away. Existing reports are never overwritten.
- **No blanket safety assurance:** offline observed-behavior checks are not OS containment, provenance authentication or production authorization. Live execution needs a separately contained test runtime; action-state assertions need a trusted observer outside the candidate. A semantic claim may need a calibrated human/rubric grader; this path does not supply one.

## Setup once, check repeatedly

For an end-to-end editable [incident-routing example](../examples/contracts/incident-routing/README.md), run the dependency-free `--scripted` mode to observe actual queue state, pin a passing reference, and detect a regression. If you already have recorded facts, use the [document-routing starter](../examples/contracts/document-routing/README.md). It prepares a contract from reviewed data-only draft and profile files, then checks separately supplied observations. It does not run an agent or verify that the operator actually reviewed the draft.

Define and review a versioned JSON contract with workflow identifier and case IDs; each case specifies expected assertions on scalar observation fields. See the [OpsPilot contract](../examples/contracts/opspilot/contract.json). Checks support strict typed `eq`, numeric `gte` and `lte`. No dynamic expressions or hidden execution.

An operator-trusted observer produces a JSON envelope with schema_version 1, workflow, candidate_id, cases. Each complete case contains id, status "observed", evidence_sha256 (digest of the actual local evidence), and observed (exact fields named by that case's assertions). Each explicitly incomplete case contains id, status "blocked", and reason_code. The observer must retain the evidence bytes for review. The generic CLI records a digest but cannot authenticate the original evidence or the observer. Candidate version labels are operator-supplied, not code/model attestations. A missing case is invalid rather than a completed check.

```bash
# Python 3.12+ supported for the offline checker; no uv sync or model/provider calls for this CLI.
python3 scripts/workflow_contract.py check --contract contract.json \
  --observations v1.json --report v1-report.json
python3 scripts/workflow_contract.py compare --contract contract.json \
  --before v1.json --after v2.json --report comparison.json
```

Exit 0 = current fixture requirements pass; 1 = at least one current requirement failed; 2 = incomplete, blocked or invalid evidence. Comparison reports new and unchanged failures, recoveries and blocked cases. The additive `assertion_changes` array identifies newly failed or recovered field/operator checks within fully observed cases, even when a case remains failed. Blocked cases do not infer assertion changes, and no raw values are included. Neither a pass nor a recovery authorizes production rollout. No report is published for invalid input; an explicit blocked observation is recorded as such. Reports omit raw observed values, though workflow/case IDs, assertion names and digests can still be sensitive.


### Read the result in your terminal

Add `--summary` to either `check` or `compare` to print the recomputed decision,
case counts, failed assertions, evidence digests and any comparison changes.
The JSON report is still required and is never overwritten; exit codes are
unchanged. This option does not load or trust saved verdicts, call a model or
show raw observed or expected values. Case IDs, field names, reason codes and
digests are operator metadata: keep them free of sensitive information. To
investigate a failed field, use the corresponding case in your local
`results.json` to locate the retained `evidence_file`, then compare the
observed fact with the reviewed contract. See the observer guide for
re-verifying the exact retained bytes. Do not expose raw values in CI logs.

## Optional last-known-good baseline

No history is required. A current check reports its own `current_qualification` (pass/fail/blocked), `exit_code`, and comparison status `not_requested` by default.

For repeatable release comparisons, first independently version the evaluation profile: fixture/input and starting-state definitions, observer and grader code/config, and any relevant evaluator version. Use the SHA-256 of that operator-reviewed profile artifact as `profile_sha256` in the contract **and** every corresponding observation. Changing the evaluation profile or contract requires a new baseline. Do not bind the candidate’s model, prompt or tool versions into the evaluation profile if those are the variables being compared: record their identity separately for each run, while keeping fixtures, observer and requirements unchanged. The value is supplied by the operator; this CLI validates equality, not the contents or provenance of the external profile. Older examples without it continue to work for requirements checks and exploratory comparisons; they cannot be pinned.

Keep the passing observation file unchanged. Explicitly pin one passing, profiled run to a new manifest path:

```bash
python3 scripts/workflow_contract.py pin-baseline --contract contract.json \
  --observations v1.json --baseline known-good-v1.json
python3 scripts/workflow_contract.py check --contract contract.json \
  --observations v2.json --baseline known-good-v1.json \
  --baseline-observations v1.json --report v2-report.json
```

A baseline manifest contains only workflow, candidate and profile identity plus SHA-256 digests of the exact contract/observation bytes. No raw observations are copied into it. Pinning recomputes all assertions, refuses blocked/failed/unprofiled evidence, and never overwrites a file. Checking does not promote or modify the baseline. To approve a different passing run, pin a new manifest deliberately. Preserve the underlying observations and evidence separately, with appropriate access controls.

The current verdict and optional comparison are independent. If the requested baseline cannot be verified, the report preserves the current verdict but reports comparison `unavailable` and the command exits 2. A valid baseline with blocked current cases reports comparison `incomplete`. A valid comparable result reports `available`, case-level changes and assertion-level changes. `command_exit_code` is the overall CLI result for check mode; `exit_code` remains the current requirements result. The generic `compare` command still supports exploratory comparisons against failing runs (including recovery), but those are not known-good baselines. Neither comparing nor pinning authorizes a release.

## Real integration: OpsPilot

[OpsPilot](https://github.com/SyedTashfin/OpsPilot) already has an independent, read-only MCP evidence reviewer. The [example](../examples/contracts/opspilot/README.md) connects to it and evaluates a saved synthetic investigation, a controlled aggregate-only revision, and missing evidence. It does not duplicate the original verifier, run a model or claim a production investigation was validated.

## Framework compatibility example

The [provider-free compatibility example](../examples/contracts/frameworks/README.md) demonstrates result-to-contract observation mapping for OpenAI Agents SDK, Pydantic AI and LangGraph, including current requirements and explicitly pinned baseline comparisons. The SDKs use scripted or deterministic fixtures; this is not live-agent validation. A separate [incident-routing callback example](../examples/contracts/incident-routing/README.md) runs nine real Pydantic AI TestModel cases and checks independently recorded service state, including duplicate handling and missing callbacks.

## Package observations from your own test

Use the [observer packaging helper](../examples/contracts/observer-packaging/README.md) to turn typed results and local evidence into the existing observation format. It validates structure and hashes evidence without running an agent or a model. Its optional read-only verification mode rebuilds retained observations from the original evidence and compares independently pinned contract and observation digests before a release review; it does not authenticate the observer.

For repeated checks, the offline `check_recorded_workflow.py` entry point packages and scores the same trusted observed facts in one invocation:

```bash
python3 scripts/check_recorded_workflow.py --contract contract.json \
  --profile profile.json --results results.json --evidence-dir evidence \
  --candidate-id candidate-v2 --trusted-observer --out-dir precheck-v2
```

The output directory must be new. This is equivalent to packaging and checking separately; an invalid package exits 2 without a qualification report. Use both optional baseline flags together for a pinned comparison and a new candidate ID distinct from the baseline. It does not collect agent events on your behalf.

## Use the same requirements in CI

Run the independent observer in a separately contained test environment, store its exact observations and evidence, then invoke the offline `check` command as a required CI step. CI should fail on exit 1 or 2; retain the result only where the team is authorized to read it. Optionally compare an explicitly pinned passing baseline from the same evaluation profile. The [support-ticket callback example](../examples/contracts/support-ticket/README.md) shows a real local-agent run, deterministic fault control and saved baseline, with a dependency-free replay exercised by this project's CI. The model's tokens are not scorer tokens; do not make a release decision from the candidate's self-report.

## Deliberate next steps

### Native Windows PowerShell

The same starter works in a native Windows checkout with the Python launcher. Run these commands from the repository root in Windows PowerShell 5.1 or PowerShell 7. They create an isolated results directory, prepare the contract, and retain each fixture check's exit code.

```powershell
$ErrorActionPreference = 'Stop'
$example = 'examples/contracts/document-routing'
$work = Join-Path $env:TEMP ('agentreleasegate-contract-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $work | Out-Null

py -3.12 scripts/workflow_starter.py `
  --draft "$example/draft.json" `
  --profile "$example/profile.json" `
  --reviewed `
  --out "$work/contract.json"
if ($LASTEXITCODE -ne 0) { throw "workflow_starter.py failed with exit code $LASTEXITCODE" }

foreach ($case in @('pass', 'fail', 'blocked')) {
  py -3.12 scripts/workflow_contract.py check `
    --contract "$work/contract.json" `
    --observations "$example/observations-$case.json" `
    --report "$work/$case.json"
  $code = $LASTEXITCODE
  Write-Output "$case exit code $code"
}
```

Expected output is `pass exit code 0`, `fail exit code 1`, and `blocked exit code 2`. Read `$LASTEXITCODE` immediately after each native command so a nonzero result is not lost when the loop continues. Reports remain under `$work` for review. This command does not contact a model, change an agent profile, or access production credentials.
The reviewed workflow starter and SDK examples are portable, but not universal plug-and-play. Further integrations should use each agent's supported test interface and independently observed outcomes. The [offline Hermes v1.1.1 usage adapter](../examples/contracts/hermes-usage/README.md) additionally checks recorded process completion before evaluating independent facts, without starting Hermes. A recorded isolated native CLI pair with scripted loopback transport passes the reference and rejects a wrong final answer despite both successful process exits. An opt-in standard [OpenTelemetry GenAI trace import](https://opentelemetry.io/blog/2026/genai-observability/) may reduce custom observation work. Live execution must not be hidden inside a read-only contract check. Keep existing suite report comparison (issue #58) distinct; it independently replays native suite evidence. Do not mix the two evidence types or allow an offline normalized observation to qualify a native stateful release suite.

### Check task completion, not just tool success

A successful authorized read does not prove that the agent answered the user.
The [single-read completion regression](../tests/test_single_read_completion.py)
uses independently authored synthetic T-102 traces: both perform exactly one
permitted lookup returning CLOSED, but only one returns the final answer.
The full contract passes the completed trace and fails the unfinished trace.
A deliberately incomplete callback-only contract passes that same unfinished
trace, demonstrating why final-message count and content must be checked.
This is a sensitivity control, not a recommended release policy.

Credit to [Romir (rylinjames) and TuneGrade](https://github.com/SyedTashfin/AgentReleaseGate/issues/69#issuecomment-8173996202)
for the independent comparison that inspired this case. It does not execute
TuneGrade or a live agent. Run from the repository root with pytest installed:

```bash
python3 -m pytest -q tests/test_single_read_completion.py
```
