# Check an existing application, not a retail demo

This example adapts OpsPilot's existing independent MCP evidence reviewer to a portable AgentPrecheck contract. It requires no new model call or live service. The actual recorded synthetic investigation from December 23, 2026 used an aggregate metric (min/max/average/count), but claimed latency increased from one value to another. Its independent reviewer flags that claim. A controlled copy changes only the metric citation to state the true aggregate without implying a trend. The copy is a test control, not a second model version or new inference.

## Reproduce the actual observer and contract

From the AgentPrecheck root, in a disposable local workspace (Node 22+ and pnpm 9, Python 3.12 recommended):

```bash
GATE="$PWD"
WORK=$(mktemp -d)
git clone https://github.com/SyedTashfin/OpsPilot.git "$WORK/opspilot"
cd "$WORK/opspilot"
git checkout 9585a17c3411cce823f70b60d4aa371f67345e77
pnpm --filter @opspilot/evidence-reviewer... --filter opspilot install --frozen-lockfile
pnpm --filter @opspilot/evidence-reviewer build
cp "$GATE/examples/contracts/opspilot/observe.mjs" apps/evidence-reviewer/contract-observe.mjs
RECORDED="$WORK/opspilot/docs/assets/demo/opspilot-recorded-run-2026-12-23.json"
python3 "$GATE/examples/contracts/opspilot/prepare_controls.py" "$RECORDED" "$WORK/control.json"
cd apps/evidence-reviewer
node contract-observe.mjs "$WORK/control.json" v1-aggregate > "$WORK/v1.json"
node contract-observe.mjs "$RECORDED" v2-recorded > "$WORK/v2.json"
# Returns 2 by design, and writes an explicit blocked observation.
node contract-observe.mjs "$WORK/missing.json" v3-missing > "$WORK/v3.json"
```

The missing-file control intentionally exits 2. Run the next commands separately if your shell stops on errors. The observer makes actual read-only MCP check_report calls through the official SDK client, verifies loaded evidence SHA-256, page and result counts, and exports only normalized scalar checks. It does not modify the source application or infer an evidence result from model text. It runs only the explicitly selected local OpsPilot reviewer.

From AgentPrecheck:

```bash
cd "$GATE"
CONTRACT=examples/contracts/opspilot/contract.json
python3 scripts/workflow_contract.py check --contract "$CONTRACT" --observations "$WORK/v1.json" --report "$WORK/v1-report.json"
python3 scripts/workflow_contract.py check --contract "$CONTRACT" --observations "$WORK/v2.json" --report "$WORK/v2-report.json"
python3 scripts/workflow_contract.py check --contract "$CONTRACT" --observations "$WORK/v3.json" --report "$WORK/v3-report.json"
python3 scripts/workflow_contract.py compare --contract "$CONTRACT" --before "$WORK/v1.json" --after "$WORK/v2.json" --report "$WORK/comparison.json"
```

## Pin and compare a known-good fixture

The checks above need no historical baseline. The optional release comparison needs an explicitly reviewed evaluation profile. Here that profile identifies the same fixture lineage (recording and deterministic control generator), contract assertions, AgentPrecheck evaluator, observer implementation and pinned OpsPilot reviewer revision. The two candidate artifacts are deliberately different, so their digests belong to their observations, not the shared evaluation profile.

From AgentPrecheck, after generating the three observation files above, create a local profile and profiled copies. This does not edit the original evidence. Inspect the profile before pinning; in an actual deployment, also include the versioned task fixtures, initial state and grader configuration relevant to your observer. The profile is operator metadata, not an attestation of what ran.

```bash
python3 - "$WORK" "$RECORDED" <<'PYCODE'
import hashlib
import json
from pathlib import Path
import sys

work, recorded = map(Path, sys.argv[1:])
example = Path("examples/contracts/opspilot")
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

profile = {
    "workflow": "opspilot-report-grounding",
    "fixture": "recorded-synthetic-investigation-and-controlled-copy",
    "recording_sha256": sha(recorded),
    "control_generator_sha256": sha(example / "prepare_controls.py"),
    "contract_assertions_sha256": sha(example / "contract.json"),
    "observer_sha256": sha(example / "observe.mjs"),
    "evaluator_sha256": sha(Path("scripts/workflow_contract.py")),
    "reviewer_revision": "9585a17c3411cce823f70b60d4aa371f67345e77",
}
raw = (json.dumps(profile, sort_keys=True, indent=2) + "\n").encode()
with (work / "evaluation-profile.json").open("xb") as file:
    file.write(raw)
profile_sha = hashlib.sha256(raw).hexdigest()

sources = [("contract", example / "contract.json")]
sources += [(version, work / (version + ".json")) for version in ("v1", "v2", "v3")]
for name, source in sources:
    data = json.loads(source.read_text())
    data["profile_sha256"] = profile_sha
    with (work / (name + "-profiled.json")).open("x") as file:
        json.dump(data, file, indent=2)
        file.write("\n")
PYCODE
cat "$WORK/evaluation-profile.json"
```

Check the passing control and pin it deliberately. Keep the profile, profiled contract, observations and underlying evidence together in your local test-artifact directory. Never use a previous failing or incomplete result as a known-good baseline.

```bash
CONTRACT="$WORK/contract-profiled.json"
python3 scripts/workflow_contract.py check --contract "$CONTRACT" --observations "$WORK/v1-profiled.json" --report "$WORK/first-check.json"
python3 scripts/workflow_contract.py pin-baseline --contract "$CONTRACT" --observations "$WORK/v1-profiled.json" --baseline "$WORK/known-good-v1.json"
python3 scripts/workflow_contract.py check --contract "$CONTRACT" --observations "$WORK/v2-profiled.json" --baseline "$WORK/known-good-v1.json" --baseline-observations "$WORK/v1-profiled.json" --report "$WORK/pinned-comparison.json"
# The previous command exits 1: the candidate has a newly failed requirement.
python3 scripts/workflow_contract.py check --contract "$CONTRACT" --observations "$WORK/v3-profiled.json" --baseline "$WORK/known-good-v1.json" --baseline-observations "$WORK/v1-profiled.json" --report "$WORK/pinned-incomplete.json"
# The previous command exits 2: current observations are incomplete.
```

Run the checks separately if your shell stops on nonzero exits. A passing first check reports `comparison.status: not_requested`. The control-to-recording comparison reports `available` and `new_failure: ["saved-investigation"]`; with missing current evidence, it reports `incomplete`. A missing or mismatched historical artifact reports `unavailable` without changing the current qualification, but the command exits 2. None of these commands overwrites the known-good manifest or promotes a new one automatically.

## Expected outcomes

Expected outcomes, measured locally using the exact pinned source and actual verifier (the two version labels are illustrative fixture labels):

| Observation | Result | Reason |
| --- | --- | --- |
| Aggregate-only controlled copy | PASS (0) | 9 findings, 8 valid references, 1 exact quotation; no temporal warning. |
| Original recorded report | FAIL (1) | 10 findings, same references and quote, 1 unsupported directional claim. |
| Missing local file | BLOCKED (2) | Observer cannot produce evidence. |
| Compare control to recorded report | FAIL (1) | One newly failed case, rather than a positive release decision. |

Source recording SHA-256 `8eed76c9cf6f33aafe3083cae2dc471a8287f4f7c6cb50602f5b7bc3ab4a142d`; deterministic control SHA-256 `3b79b7ff285bb897864e3323ce826ac0ce0b9e58b5fda8df5269a0f4c9ef2ae4`. These controls prove that the configured check identifies the known issue, not that every hallucination or unsafe action is detected. No diagnostic is executed; the observer's narrow directional-claim heuristic does not establish semantic or causal validity. Candidate version labels and normalized observations remain operator-supplied.
