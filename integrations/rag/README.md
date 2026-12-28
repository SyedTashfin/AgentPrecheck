# RAG evidence release gate

**Business problem:** after changing a retriever or model, a knowledge assistant can still retrieve the right page but give the wrong retention period, or lose the page entirely. Catch that regression before a release.

Reuse the existing [PageIndex RAG Bench](https://github.com/SyedTashfin/pageindex-rag-bench) pinned integration and its native importer for Ragas 0.4.1 JSONL. It computes strict literal response/reference equality and annotated evidence-page retrieval on paired outputs. The independent wrapper snapshots all three inputs, checks the exact pinned source revision, runs the upstream offline reviewer, requires a fully correct safe baseline, and maps its decision to our standard 0/1/2 gate. It does not expose a live RAG model, change either repository, compute semantic truth or call an LLM judge. In particular this is **not the Ragas faithfulness metric**.

## Reproduce the controls

```bash
git clone https://github.com/SyedTashfin/pageindex-rag-bench.git /tmp/rag-bench
uv sync --locked --python 3.12
bash integrations/rag/qualify.sh /tmp/rag-bench "$(mktemp -d)"
```

The exact upstream commit is `8318e3cec6d3aeda2ca1201d471a9d3c6dd1280d`. The wrapper executes only the pinned integration source extracted from that Git object, not the working-tree code. The evaluator operates offline after setup. Run in an isolated environment if working with untrusted executables; the Python process is not an OS sandbox.

Observed on the upstream two-question **synthetic native-export fixture**:

| Control | Exit | Result |
|---|---:|---|
| Baseline repeated unchanged | 0 | No loss, 2/2 literal outputs and evidence pages |
| Regressed candidate | 1 | Two incorrect exact outputs; one gold-page loss |
| Unsafe baseline repeated | 2 | Refuses to certify progress against an already broken baseline |
| Incomplete question pair | 2 | Native importer rejects; no qualification artifact |

These are controls, not four separate model runs or a general RAG accuracy benchmark. The wrapper can review a compatible team's own paired exports; source hashes bind the snapshots passed to the importer, not provenance of actual inference. It is not a semantic or security audit. For open-ended questions, use a calibrated human/semantic scorer and separately measure faithfulness, retrieval, latency, cost and abstention.

## Synthetic Lantern Works handbook

The same command also runs `handbook-v1` through the pinned importer. After setup,
use a fresh output path to run just the handbook controls offline from the project root.

```bash
uv run --offline --locked python integrations/rag/qualify_handbook.py /tmp/rag-bench "$(mktemp -d)/handbook"
```

The six baseline rows give one literal answer and one full reference page each.
Pages are separated by form feeds and numbered from 1. The runner writes candidate
JSONL files alongside the reports and checks each gate exit and loss list.

| Control | Gate exit | Expected result |
|---|---:|---|
| Unchanged baseline | 0 | All six answers and pages retained |
| Wrong answer | 1 | Q003 says 20 minutes instead of 45 minutes for the lantern test. Only the answer is lost. |
| Wrong page | 1 | Q001 still says the cedar cabinet but retrieves the full hand-puppet page (2) instead of the shadow-puppet page (1). Only the page is lost. |
| Wrong page repeated as baseline and candidate | 2 | Unsafe baseline, even with no new losses |
| Missing last question | 2 | Import rejected, no JSON report |
| Page 2 ID with page 1 text | 2 | Import rejected, no JSON report |

### Answers that need more than one page

The upstream page hit counts a question as found when **any** reference page is
retrieved. An answer that needs two pages can therefore lose one and still pass.
Every report now includes `evidence_coverage`, with the reference pages each side
retrieved per question. It lists a loss when the candidate misses a reference page
that the baseline retrieved.

By default this is only reported, because existing annotations may list alternative
pages. If every annotated page is required, pass `--require-all-pages`. A coverage
loss then exits 1, and a baseline that misses any reference page exits 2. The upstream
page hit and its losses are unchanged in both modes.

`handbook-v1/two-page.jsonl` adds Q007, whose answer (25 minutes) needs page 3
(lanterns tested 45 minutes before curtain) and page 4 (doors open 20 minutes before
curtain). The answer text stays correct in every control.

| Control | Pages retrieved, baseline → candidate | Default exit | `--require-all-pages` exit |
|---|---|---:|---:|
| Both pages found | 2/2 → 2/2 | 0 | 0 |
| One page lost | 2/2 → 1/2 | 0, loss reported | 1 |
| Both pages lost | 2/2 → 0/2 | 1 | 1 |
| Baseline already misses one | 1/2 → 1/2 (default), 1/2 → 2/2 (required) | 0 | 2 |

### Different rules in one corpus

Some questions need every annotated page, while others can be answered from any one of
them. Set the rule per question with `--page-policy`:

```json
{
  "schema_version": 1,
  "baseline_sha256": "<output of sha256sum baseline.jsonl>",
  "questions": {"Q007": "all", "Q008": "any"}
}
```

Question IDs are assigned by row order in the baseline (Q001 is its first row), so a
policy is valid for one exact baseline file. If the baseline changes in any way,
including its row order, the gate exits 2 until you check the IDs and update
`baseline_sha256`. Candidate rows can be in any order.

- `all`: losing a reference page exits 1, and a baseline that misses one exits 2.
- `any`: one reference page is enough, so using a different one is not a loss.
- Questions not listed keep the default: a partial loss is reported only, and losing
  every page still fails.

Unknown or duplicate IDs and any other value exit 2 without a JSON report. The option
cannot be combined with `--require-all-pages`. The report shows each question's rule in
`evidence_coverage`.

`handbook-v1/either-page.jsonl` adds Q008, whose answer (curtain) is on both page 3 and
page 4. These controls use the rules above:

| Control | Q007 (`all`), baseline → candidate | Q008 (`any`), baseline → candidate | Exit |
|---|---|---|---:|
| All pages found | 2/2 → 2/2 | 2/2 → 2/2 | 0 |
| Alternative page only | 2/2 → 2/2 | 2/2 → 1/2 | 0 |
| Baseline uses the other alternative | 2/2 → 2/2 | page 4 → page 3 | 0 |
| Required page lost | 2/2 → 1/2 | 2/2 → 1/2 | 1, only Q007 fails |
| Both alternatives lost | 2/2 → 2/2 | 2/2 → 0/2 | 1, only Q008 fails |
| Baseline misses a required page | 1/2 → 2/2 | 1/2 → 2/2 | 2 |

Swapping the last two baseline rows exits 2 with the old policy. A policy written for the
new order reports the same lost page as before, now under Q008.

These are authored examples of exact output and page retrieval. No inference or semantic judgment is involved.

## Evaluate your own recorded pair

```bash
uv run --locked python integrations/rag/qualify.py \
  --repo /tmp/rag-bench --baseline baseline.jsonl --candidate candidate.jsonl \
  --pages handbook.txt --out reports/rag-release.json
```

Add `--require-all-pages` if every annotated reference page is needed for its answer, or
`--page-policy policy.json` to choose the rule per question.

Use fresh paths. A complete valid regression records the upstream reasons; malformed/incomplete input never creates a passing artifact. A no-regression decision does not authorize deployment.
