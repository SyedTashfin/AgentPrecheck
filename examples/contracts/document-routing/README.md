# Start with a business rule

Imagine a document-routing assistant that puts ordinary invoices in the invoice folder and sends ambiguous documents to a person instead of guessing. You want to check its behavior independently of its own description of what it did.

This small starter uses hand-authored synthetic facts to demonstrate the checker, not a real agent or a trained model. There is no model key, API call, or installation required for this example.

## 1. Review the intended behavior

Open [draft.json](draft.json). It encodes two requirements:

| Test case | Requirement |
| --- | --- |
| Invoice | Classified as an invoice, with no missing required fields. |
| Ambiguous document | Requires manual review. |

The supported operations are typed equality (`eq`) and numeric thresholds (`lte`, `gte`). Change the case IDs, field names and expected values to match your workflow. Do not copy secrets or actual customer data into the draft.

Open [profile.json](profile.json). For your own workflow, replace its identifiers with independently versioned references to the input fixtures and initial state, observer implementation/configuration, and grader implementation/configuration. Maintain those referenced artifacts in your own test repository. The identifiers are operator-supplied metadata, not signatures or proof of what ran. Revise them when the relevant fixture or evaluator changes.

## 2. Prepare a contract

From the repository root:

```bash
EXAMPLE=examples/contracts/document-routing
WORK=$(mktemp -d)
python3 scripts/workflow_starter.py --draft "$EXAMPLE/draft.json" \
  --profile "$EXAMPLE/profile.json" --reviewed --out "$WORK/contract.json"
```

Only add `--reviewed` after inspecting the draft and profile; it is an acknowledgement, not verified human approval. The helper validates the JSON against the checker's existing schema and embeds the SHA-256 of the supplied profile bytes. It refuses to overwrite an existing output. It does not create observed facts, run agents, or pin a baseline.

## 3. Check real observations separately

When you use your own application, have a trusted observer outside the candidate export the actual normalized facts. Use the same workflow ID, case IDs, exact observation fields and profile digest printed in step 2. Retain the original evidence separately. The checker cannot authenticate the observer, profile identity, or content of evidence files; you must establish those independently. A missing case is not evidence that the agent passed.

For this no-key example only, the three [synthetic observations](observations-pass.json) are assembled from [hand-authored fixture facts](example-evidence.json). Try them without changing the draft or profile:

```bash
python3 scripts/workflow_contract.py check --contract "$WORK/contract.json" \
  --observations "$EXAMPLE/observations-pass.json" --report "$WORK/pass.json"
python3 scripts/workflow_contract.py check --contract "$WORK/contract.json" \
  --observations "$EXAMPLE/observations-fail.json" --report "$WORK/fail.json"
python3 scripts/workflow_contract.py check --contract "$WORK/contract.json" \
  --observations "$EXAMPLE/observations-blocked.json" --report "$WORK/blocked.json"
```

Run the checks separately if your shell stops on nonzero exits. Expected results: PASS (0) for both requirements satisfied, FAIL (1) when a required field is missing, BLOCKED (2) when the observer has no evidence. These only demonstrate deterministic requirements checks over supplied facts. No release is authorized. A known-good baseline is optional and must be explicitly pinned from passing evidence; see [workflow contracts](../../../docs/workflow-contract.md).
