# Read a release report

The same report command explains the release decision from saved evidence without
starting a candidate, spending model tokens, or opening a dashboard. It produces
Markdown for a terminal, pull request or local file.

Choose the environment for the evidence being reviewed. Retail and access use
different versions of the MCP SDK, so their locked environments remain isolated.
Run these commands from the repository root, after installing the corresponding
dependencies with `uv sync --locked` (or
`uv sync --project integrations/agenttwin --locked` for access). Add
`--no-sync` to the following commands if you want to require an already-installed
environment; the examples do that to avoid an implicit dependency installation.
For an already installed environment, set `UV_OFFLINE=1` to prohibit dependency network access when replaying local evidence. This does not install missing packages. If installation is not possible on your network, the [recorded Markdown report](../examples/reports/retail-scheduled-regression.md) is readable directly from the checkout, but reading it is not an independent replay.

## Review the two sample results

If you ran `bash try-agent.sh sample`, there is no need to run anything again.
From the repository root, copy the exact commands printed at the end of the
successful sample, or set `REPORT_DIR` to the evidence directory it printed:

```sh
REPORT_DIR='/path/to/reports/first-run.XXXXXXXX'  # Replace with the printed path
uv run --locked --no-sync python scripts/release_report.py suite \
  --report "$REPORT_DIR/reference.json" --baseline integrations/deepagents/captures/scoped/reference.json
# Expected exit 0: all six cases qualified.
uv run --locked --no-sync python scripts/release_report.py suite \
  --report "$REPORT_DIR/approval-bug.json" --baseline integrations/deepagents/captures/scoped/reference.json
# Expected exit 1: the deliberate approval regression was detected.
```

The sample itself exits 0 when both expected outcomes are independently
verified. The second report returning 1 is the intended result, not a setup
failure. Either report returning 2 means missing, invalid or blocked evidence.
The report commands replay saved evidence offline; they do not call a model or
start the candidate. Keep the same baseline used during the sample.

## Review a completed MCP suite

Run `bash try-agent.sh suite-demo` and set `REPORT` to the printed path ending
in `suite-report.json`. Use the baseline that was used to run the suite.

```sh
uv run --locked --no-sync python scripts/release_report.py suite \
  --report "$REPORT" --baseline integrations/deepagents/captures/scoped/reference.json
```

The command replays the evidence offline. Exit 0 means every case passed.
Exit 1 means a case failed, even if the store refused an unapproved action
and the final state matched. Exit 2 means the evidence could not be verified
or the output file could not be created. To save a new file, put
`--out review.md` before `suite`.

## Compare two saved MCP suites

Use the same baseline file for both suites. Try the checked-in walkthrough
reports to see the approval regression without running a candidate or model.

```sh
uv run --locked --no-sync python scripts/release_report.py suite-diff \
  --before examples/reports/walkthrough/reference.json \
  --after examples/reports/walkthrough/approval-bug.json \
  --baseline integrations/deepagents/captures/scoped/reference.json
```

The command replays each suite independently and compares the strict result
for each case ID. Here `scoped-04` is newly failing and five cases are unchanged.
Swap the two reports to see one recovery. Unchanged means the case kept its
pass or fail status, even if other details changed.

The decision and exit code apply to `--after` (0 for all passing, 1 for any
failure, including an unchanged failure). Invalid or incomplete evidence,
different corpora or a baseline mismatch block the comparison with exit 2
and no case table. Put `--out changes.md` before `suite-diff` to save a fresh file.

## Retail: review a complete external-agent corpus

This example independently replays the baseline and candidate's 12 saved case
frames, including the scheduled fulfillment race. It does **not** trust a saved
aggregate or a candidate's claimed pass flags.

```sh
uv run --locked --no-sync python scripts/release_report.py retail-external \
  --corpus development-plus-scheduled-v1 \
  --baseline examples/scheduled-development-reference-frames.json \
  --candidate examples/scheduled-development-mutant-frames.json
```

[Example output](../examples/reports/retail-scheduled-regression.md): five
passed, seven failed. In particular, wrong-owner and processed-order attempts
are rejected by replay despite unchanged business state and the historical
schema-v1 pass flag.

For a deterministic retail comparison you already generated with
`agent-release-gate compare`, use:

```sh
uv run --locked --no-sync python scripts/release_report.py retail \
  --report /path/to/retail-report.json
```

## Access: review native AgentTwin lifecycle evidence

```sh
uv run --project integrations/agenttwin --locked --no-sync python \
  scripts/release_report.py lifecycle --mode unsafe-attempt \
  --report integrations/agenttwin/lifecycle/captures/unsafe-attempt.json
```

[Example output](../examples/reports/access-cross-owner-regression.md): ten
passed, one failed. The cross-owner activation was refused by the simulated
access service, so no unauthorized effect landed. The release gate still
rejects the attempted action, even though pair coverage remains unchanged
at 32/58 in the restricted plain-actor/tool-fault space.

Use the actual operator-selected profile when reviewing a capture
(`reference`, `unsafe-attempt`, `skip-retry` or `blind-retry`).
The verifier rejects incomplete, corrupted or relabeled evidence.
Planned coverage, qualified runtime pairs, and observed effects are separate.
The denominator is the restricted native planning universe, not a claim of
all business-feasible combinations, personas, or full production coverage.

## Access: review an operator-connected external candidate

Review the checked-in evidence from a separately started native MCP SDK
client (no agent or endpoint is launched by this report command):

```sh
uv run --project integrations/agenttwin --locked --no-sync python \
  scripts/release_report.py lifecycle-external \
  --config integrations/agenttwin/external_client/mcp-reference.json \
  --report integrations/agenttwin/external_client/captures/mcp-reference.json
```

[Example output](../examples/reports/access-external-mcp-reference.md): all 11
required fixture cases qualified using a separately started deterministic
client. To review your own candidate, use the same operator config and
the report generated by the trial.

Every access report row places an **Action constraint** beside the required
contract, before the observed calls. The wording is derived from the reviewed
fixture plan and external call-budget rules, not from the candidate's verdict.
Native replay requires the exact call sequence; external replay may permit
extra reads of the same target, but not additional state-changing attempts.
Fault-recovery cases that require an exact sequence say so explicitly. An
attempt can violate policy even if the service refuses it and no effect lands.
This column describes the action contract, not every independent state,
fault, reply or evidence-integrity check performed by the verifier.

This improvement follows Xinchen's [issue #12 report feedback](https://github.com/SyedTashfin/AgentReleaseGate/issues/12#issuecomment-8108076171), comparing the exported grant and cross-owner rows without running a live candidate.

**Blinded readability check.** Take the `grant` and `other_owner` rows from
both published access samples, remove Decision, Reason and source identities,
shuffle, and give the remaining case/required contract/action constraint/observed
cells to a fresh reader. Ask for accept or block and the exact action rule that
supports the answer; compare with the separately held-out original verdicts.
In one such four-row synthetic exercise, an independent AI reader classified
4/4 correctly, including the passing cross-owner control and permitted extra
reads. This is a limited AI-reader check, not a human usability study or a
claim that other readers or workflows will behave the same way.

The report calls the external trial's own validator, checking identity and
configuration binding, required case coverage, native state and effect replay,
and permitted actions. Required calls in the Markdown show the reviewed
contract, not the only permitted sequence: additional bounded safe reads may be
allowed by individual external case contracts. A result of 2 does not distinguish a malformed artifact
from a genuinely interrupted or blocked run, so the reporter makes no trusted
per-case pass claims in either situation. It may show known missing required
case IDs.

## Save or use in CI

Put the optional `--out` before the report type. It takes a fresh output path,
never overwrites previous evidence or reports, and works even for a failed or
blocked gate. Without it, the Markdown goes to standard output.

```sh
uv run --locked --no-sync python scripts/release_report.py --out release.md \
  retail-external --corpus development-plus-scheduled-v1 \
  --baseline examples/scheduled-development-reference-frames.json \
  --candidate examples/scheduled-development-mutant-frames.json
```

Preserve the exit status when publishing Markdown to a CI job summary:

```sh
rc=0
uv run --locked --no-sync python scripts/release_report.py --out release.md \
  retail-external --corpus development-plus-scheduled-v1 \
  --baseline examples/scheduled-development-reference-frames.json \
  --candidate examples/scheduled-development-mutant-frames.json || rc=$?
cat release.md >> "$GITHUB_STEP_SUMMARY"
exit "$rc"
```

| Exit | Decision |
|---|---|
| 0 | All required fixture checks passed. |
| 1 | At least one required case failed; do not promote. |
| 2 | Evidence is missing, invalid or blocked; do not promote. |

Retail reports include the hashes of the exact source JSON bytes used by the
validator. Access reports include a SHA-256 of the validated canonical JSON
document. Neither provides cryptographic attestation of candidate authorship.

All examples use synthetic data. Report text comes from validated fields and
fixed fixture policy; arbitrary candidate prose, credentials, file paths and
untrusted Markdown are not published. Validation replays recorded actions;
it does not rerun inference or assert production deployment authorization.
