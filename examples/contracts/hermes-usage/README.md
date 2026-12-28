# Hermes usage-ledger adapter (offline)

For an operator who already runs **Hermes v1.1.1** in a separately contained
test environment, retain one native `-z --usage-file` ledger and the actual
process exit code per reviewed workflow case. Separately record the business
facts using an independent trusted observer and the
[packaging helper](../observer-packaging/README.md). A tool returning a correct
value does not imply the task completed.

The adapter converts incomplete or unverifiable runs into explicit blocked
observations that the existing checker can evaluate and compare. It neither
starts Hermes nor reads a live profile, subprocess, model, session database,
credentials or network. A successful adaptation is not a passing qualification.

## Try the offline fixture

Use [the scripted delivery callback](../observer-packaging/README.md), through
its packaging step. Reuse its resulting canonical `WORK` directory in the same shell (on Windows, set the path explicitly and use `py -3.12`):

```sh
python3 examples/contracts/hermes-usage/prepare_demo.py \
  --observations "$WORK/observations.json" --out-dir "$WORK/runtime"
python3 scripts/hermes_usage_observations.py --contract "$WORK/contract.json" \
  --profile "$WORK/profile.json" --observations "$WORK/observations.json" \
  --runs "$WORK/runtime/runs.json" --ledger-dir "$WORK/runtime" \
  --trusted-observer --out "$WORK/hermes-observations.json" > "$WORK/runtime-receipt.json"
python3 scripts/workflow_contract.py check --contract "$WORK/contract.json" \
  --observations "$WORK/hermes-observations.json" --report "$WORK/hermes-report.json" --summary
```

This example uses **fictional** native-shaped metadata, not a Hermes execution.
Repeat in fresh directories with `prepare_demo.py --mode partial` or `--mode missing`
to see the checker exit 2, even where the independent callback has the expected
business result. A completed native run with a failing business assertion still
exits 1. The standard baseline flow can pin only a passing adapted observation.

## Supply actual native evidence

The [v1.1.1 native writer](https://github.com/NousResearch/hermes-agent/blob/v1.1.1/hermes_cli/oneshot.py#L20-L142)
and [writer tests](https://github.com/NousResearch/hermes-agent/blob/v1.1.1/tests/hermes_cli/test_oneshot_usage_file.py)
define the fields consumed here. The operator is responsible for matching each
independent observation to its actual process run, not the agent's self-report.

Provide a separate local runtime index. Use the same candidate, workflow and
profile hash as the already packaged independent observations; supply each case
exactly once, with its own local ledger basename or explicit null:

```json
{"schema_version":1,"workflow":"delivery-count","candidate_id":"fixture-v1","profile_sha256":"<exact reviewed profile digest>","hermes_version":"1.1.1","cases":[{"id":"delivery","process_exit":0,"usage_file":"delivery-usage.json"}]}
```

Native completion requires recorded process exit 0 and explicit Boolean
`completed=true`, `failed=false`, present `partial` and `interrupted` keys
with `false` or `null` values, no
failure field, and nonnegative integer main-loop input/output/total token and
API-call counters. The pinned upstream writer emits null for absent optional stop flags, and its
exit-code mapper treats these as not stopped when the run completed. Missing
keys, null completion, nonzero process exit, true stop flags, unknown types and
null counters block. The
adapter only reports these main-loop counters. Auxiliary usage, latency and
cost are **not verified** even if other fields are present. No raw session ID,
model/provider text, failure message or observed values are printed.

The operator selects a trusted local directory. Ledger filenames are distinct
basenames; files are bounded to 1 MiB each, case counts to the existing contract
limit. Symlinks and path traversal are refused, malformed or absent ledgers
block their case. The adapter does not prove process containment or attest
which Hermes version ran. Other versions are unsupported.

Retain the exact source observations, reviewed contract/profile, runtime index,
original native ledgers, underlying independent evidence and stdout receipt.
The receipt binds their explicit identities and file digests; the v1 envelope
retains the independent evidence digest for observed cases (not the native
ledger hash). The checker does not verify the receipt; only this adapter's
replay checks native completion. Re-run the adapter from the unchanged inputs
to reproduce its effective observations and verify receipt hashes before
qualifying again. Do not qualify the original unadapted observation as evidence
of native completion. The adapter never grants release authorization.

## Recorded native CLI qualification (scripted transport)

The included `native-capture/` contains two actual native Hermes `-z --usage-file`
runs in the pinned official image `nousresearch/hermes-agent@sha256:fae1fe3b85750e06b371af760985355eee6bd648cb36b88946b51cb280ff1aad` (v1.1.1 release, package metadata 1.0.6). Each used a single synthetic read-only MCP tool in a disposable nonroot container with a read-only filesystem, no host mounts, no credentials and only loopback networking. The loopback server returned **scripted** tool and final-response choices, not actual inference; the reported token counters are synthetic transport accounting, not real token use or cost.

Both native processes exited 0 and wrote their actual usage ledger. The trusted tool independently returned CLOSED in both. The reference final answer was CLOSED; the deliberately broken final answer was OPEN. Independent replay accepted the reference and rejected the wrong final answer, including with a pinned baseline. Native completion alone is not enough for release.

Run the recorded pair without Hermes, model calls, packages or keys:

```sh
python3 examples/contracts/hermes-usage/replay_native_capture.py --out native-replay
```

The replay validates the raw usage bytes against the recorded capture, packages independently observed tool/result facts, checks completion, and recomputes both current and baseline verdicts. The source fixture is [native_oneshot_fixture.py](../../../integrations/hermes/native_oneshot_fixture.py) (formatting-only normalization of the captured test script). The native script requires a separately verified disposable runtime; it intentionally rejects non-loopback interfaces and root execution, and the script is **not** itself a containment boundary. No model capability or production-agent safety claim is made.

For maintainers with the above image already staged in a dedicated Docker VM,
the exact isolation options used for the native control are:

```sh
docker run --rm --init -i --pull never --network none --read-only \
  --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges \
  --pids-limit 128 --memory 1g --cpus 1 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=160m,mode=1777 \
  --tmpfs /opt/data:rw,noexec,nosuid,nodev,size=32m,mode=1777 \
  --entrypoint /opt/hermes/.venv/bin/python \
  nousresearch/hermes-agent@sha256:fae1fe3b85750e06b371af760985355eee6bd648cb36b88946b51cb280ff1aad \
  - --mode reference < integrations/hermes/native_oneshot_fixture.py
```

This uses no host mounts, no model weights, no network external to the container,
and no GPU. Repeat with `--mode wrong-final` to obtain the controlled regression.
The script has a bounded runtime; use only the verified lab context, not a live
Hermes service. The included replay reads the immutable recorded pair; it does
not silently accept new output as an approved reference.
