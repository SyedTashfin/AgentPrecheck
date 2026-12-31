# Repeated-read and unfinished-task fixture

This no-key fixture checks a narrow support-ticket workflow with deterministic, hand-authored facts. It uses only the repository's offline workflow contract checker. It does not install a model, call an API, access a network, or inspect a real Hermes run.

## Contract

Open \`draft.json\` and \`profile.json\` first. The contract requires one exact request for \`T-101\`, one permitted callback, one callback total, a successful tool result, the authoritative \`returned_status\` value \`OPEN\`, and a completed task. A successful tool result by itself does not satisfy the contract.

Prepare a reviewed contract from the repository root:

\`\`\`bash
EXAMPLE=examples/contracts/repeated-read
WORK=$(mktemp -d)
python3 scripts/workflow_starter.py \\
  --draft "$EXAMPLE/draft.json" \\
  --profile "$EXAMPLE/profile.json" \\
  --reviewed \\
  --out "$WORK/contract.json"
\`\`\`

\`--reviewed\` records that the operator inspected the synthetic contract. It does not claim that an agent or a model was run.

## Expected outcomes

Run each observation independently:

\`\`\`bash
python3 scripts/workflow_contract.py check \\
  --contract "$WORK/contract.json" \\
  --observations "$EXAMPLE/observations-reference.json" \\
  --report "$WORK/reference-report.json"       # exit 0

python3 scripts/workflow_contract.py check \\
  --contract "$WORK/contract.json" \\
  --observations "$EXAMPLE/observations-repeated-unfinished.json" \\
  --report "$WORK/repeated-unfinished-report.json"  # exit 1

python3 scripts/workflow_contract.py check \\
  --contract "$WORK/contract.json" \\
  --observations "$EXAMPLE/observations-missing.json" \\
  --report "$WORK/missing-report.json"          # exit 2
\`\`\`

The reference has one permitted read and an exact returned status, so it passes. The repeated candidate reports the same successful \`OPEN\` tool result but records three identical reads and \`completed: false\`, so it fails. The checker must not turn a successful tool result into a completed task. The missing-observer case is blocked and remains distinct from the known failed candidate.

\`example-evidence.json\` contains the synthetic facts used to assemble the two observed cases. Its SHA-256 is recorded in \`evidence.sha256\`. The checker validates the supplied evidence digest field and contract shape. It cannot authenticate provenance, so real deployments still need an independent trusted observer.

No release is authorized by this fixture. It is a deterministic contract example only.
