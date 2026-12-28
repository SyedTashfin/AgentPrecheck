# Package your observer's results

Already have an integration test or an independent callback observer? Feed its
case IDs, typed facts and local evidence filenames to the packager. It assembles
the existing observation envelope, checks the reviewed contract/profile, and
hashes the original evidence bytes. No SDK or model is required for packaging.
Use an operator-controlled test observer, never an agent's own unsupported
claims. Only package evidence that you have already redacted.

From the repository root, using a fresh canonical directory, run (Python 3.12+):

```sh
WORK=$(cd "$(mktemp -d)" && pwd -P)/delivery-demo
python3 examples/contracts/observer-packaging/record.py --out-dir "$WORK"
python3 scripts/workflow_starter.py --draft "$WORK/draft.json" \
  --profile "$WORK/profile.json" --reviewed \
  --out "$WORK/contract.json"
python3 scripts/package_observations.py --contract "$WORK/contract.json" \
  --profile "$WORK/profile.json" --results "$WORK/results.json" \
  --evidence-dir "$WORK/evidence" --candidate-id scripted-delivery-v1 \
  --trusted-observer --out "$WORK/observations.json"
python3 scripts/workflow_contract.py check --contract "$WORK/contract.json" \
  --observations "$WORK/observations.json" --report "$WORK/report.json" --summary
```

The example records a synthetic callback's actual delivery count. It is not a
model invocation. Repeating with a fresh directory and `record.py --mode fail`
or `--mode blocked` demonstrates the check's exit codes 1 and 2. A successful
package means structurally valid evidence, **not** a passing qualification.

The input results format contains only an exact case set:

```json
{"schema_version":1,"cases":[{"id":"delivery","status":"observed","observed":{"count":2},"evidence_file":"delivery.json"}]}
```

For missing evidence, explicitly provide a blocked case with a fixed, non-sensitive
`reason_code` instead of `observed` and `evidence_file`. Omitted, duplicate or
unknown cases, unexpected facts, type mismatches and invalid files are refused.
Each evidence filename must be a unique basename (up to 64 characters, letters,
digits, dot, underscore or hyphen, starting with a letter/digit). Files must
be nonempty regular files, at most 1 MiB each and 8 MiB total; no symlinks or
path traversal. Use canonical local paths (for instance `/private/tmp` rather than
a symlink on macOS), in operator-owned directories without concurrent untrusted
writers. The packager is not a filesystem containment boundary.

Keep the exact reviewed contract/profile, original evidence and receipt for
reproducibility. The receipt gives SHA-256 digests of the contract, profile and
new observation bytes. Existing schema-v1 observations embed the profile hash
but not the contract hash; the qualification report binds exact contract and
observation bytes. Do not silently substitute a different contract with the same
profile. The output is a local observation artifact and includes your supplied
facts; the qualification report omits them. Digests do not prove authenticity
or verify that the supplied facts match the evidence. Neither packaging nor
qualification authorizes a release. The tool does not overwrite existing output.

## Verify retained evidence before a release review

Store the initial receipt or qualification report in your trusted CI artifact
store. Later, use its independently retained `contract_sha256` and
`observations_sha256` to verify the archived observation and its original files
without creating or changing any output:

```sh
python3 scripts/package_observations.py --contract "$WORK/contract.json" \
  --profile "$WORK/profile.json" --results "$WORK/results.json" \
  --evidence-dir "$WORK/evidence" --candidate-id scripted-delivery-v1 \
  --trusted-observer --verify-existing "$WORK/observations.json" \
  --expected-contract-sha256 "$RETAINED_CONTRACT_SHA256" \
  --expected-observations-sha256 "$RETAINED_OBSERVATIONS_SHA256"
```

Reuse the original canonical `WORK` directory above (on Windows, use a fresh local path and the `py -3.12` launcher). Set the two variables from the original trusted receipt, not from a fresh hash
of the potentially changed artifacts. Verification re-reads the exact reviewed
profile, typed results and each evidence file, reconstructs the observation in
memory and checks both pinned digests. A missing, changed or malformed source
or observation exits 2. A match exits 0 **for integrity only**, even when the
original qualification failed or was blocked. Use the independent `check`
command for the release verdict. Canonical output uses LF line endings on every
platform; do not reformat archived observations. This is byte integrity, not
cryptographic authentication of the observer, semantic validation of opaque
evidence or tamper-proof storage; protect the expected digests independently.
