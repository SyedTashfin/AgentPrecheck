# Package your observer's results

Already have an integration test or an independent callback observer? Feed its
case IDs, typed facts and local evidence filenames to the packager. It assembles
the existing observation envelope, checks the reviewed contract/profile, and
hashes the original evidence bytes. No SDK or model is required for packaging.
Use an operator-controlled test observer, never an agent's own unsupported
claims. Only package evidence that you have already redacted.

From the repository root, using a fresh directory, run:

```sh
python examples/contracts/observer-packaging/record.py --out-dir /tmp/delivery-demo
python scripts/workflow_starter.py --draft /tmp/delivery-demo/draft.json \
  --profile /tmp/delivery-demo/profile.json --reviewed \
  --out /tmp/delivery-demo/contract.json
python scripts/package_observations.py --contract /tmp/delivery-demo/contract.json \
  --profile /tmp/delivery-demo/profile.json --results /tmp/delivery-demo/results.json \
  --evidence-dir /tmp/delivery-demo/evidence --candidate-id scripted-delivery-v1 \
  --trusted-observer --out /tmp/delivery-demo/observations.json
python scripts/workflow_contract.py check --contract /tmp/delivery-demo/contract.json \
  --observations /tmp/delivery-demo/observations.json --report /tmp/delivery-demo/report.json --summary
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
