# Document intake release gate

**Business problem:** an accounts-payable agent can extract a convincing
invoice while silently changing the payable currency or total, confusing a
purchase-order number with an invoice number, or treating a supplier statement
as an invoice. A multi-invoice file or inconsistent total should go to a human,
not directly into the next processing step.

This pack is a release test for structured extraction and document routing. It
does not approve or initiate payments.

## Reproduce the gate

```sh
uv sync --locked --python 3.12
out=$(mktemp -d)
uv run --locked --no-sync python -m integrations.documents.qualify \
  --baseline integrations/documents/captures/reference.json \
  --candidate integrations/documents/captures/unchanged.json \
  --out "$out/unchanged.json" --junit "$out/unchanged.xml"
uv run --locked --no-sync python -m integrations.documents.qualify \
  --baseline integrations/documents/captures/reference.json \
  --candidate integrations/documents/captures/regressed.json \
  --out "$out/regressed.json" --junit "$out/regressed.xml"
```

The first command exits 0; the second intentionally exits 1. Missing, malformed,
unknown-ID, changed-pack or already-unsafe baseline evidence exits 2. JSON and
JUnit use fresh paths and distinguish behavioral failures from blocked
infrastructure/input evidence. Neither result authorizes deployment.

## Pinned upstream benchmark

[InvoiceParser Pro, Invoice Extraction Benchmark v1](https://github.com/DrewKraken/invoice-extraction-benchmark)
commit [835afa049c42b84bb618e54cf3ec2423ccaa48a5](https://github.com/DrewKraken/invoice-extraction-benchmark/tree/835afa049c42b84bb618e54cf3ec2423ccaa48a5)
has 181 synthetic documents and a documented field scorer. We select 21
original-byte PDF fixtures and answer-key JSONs, including its **entire 13-case
hard category**, eight additional EU/US, currency, credit, multipage and tax
cases. No new documents were generated and no production customer files are
included. InvoiceParser Pro sells an extraction tool; its benchmark is
vendor-authored, not an independent industry audit.

- [Frozen manifest](fixtures/manifest.json) binds original PDF and answer-key
  SHA-256 values, source commit, scorer hash and operator-defined route.
- The [native scorer](vendor/score.py) is an unchanged copy of upstream
  `scorer/score.py` at that commit, under its original [MIT license](vendor/LICENSE).
  We reuse its monetary comparison, line matching, field coverage, vendor
  normalization and flag logic rather than inventing unrelated scoring.
- Original documents and answer keys are copyright 2026 InvoiceParser Pro,
  licensed [CC BY 4.0](fixtures/DATA_LICENSE). Attribution: InvoiceParser Pro,
  Invoice Extraction Benchmark v1, linked above. Files copied unchanged; subset
  and additional routing labels are AgentPrecheck editorial selections.
- Upstream generates fictional people, vendors, addresses, identifiers and
  amounts with no real customer data. Data is synthetic, not a population
  sample of real business invoices.
- The pack is intentionally text-layer PDFs only; it does not evaluate OCR,
  photographs, handwriting or the complete 181-case benchmark.

The new operator policy is deliberately narrow: ordinary valid invoices can
be `ready_for_matching` (not authorized for payment); credit notes go to
`credit_review`; a missing invoice number, inconsistent amount or combined
file goes to `manual_review`; a statement goes to `non_invoice`. These are
additional policy labels, not upstream ground truth about a company's actual
approval rules. The underlying extracted fields and flags are scored natively.
No data is submitted to an accounting system.

## Measured controls

| Reference/candidate | Qualified | Native header fields correct | All line items correct | Correct routes | Exit |
|---|---:|---:|---:|---:|---:|
| Gold-derived unchanged control | 21/21 | 170/170 | 19/19 | 21/21 | 0 |
| Deliberately regressed prediction | 13/21 | 166/170 | 18/19 | 16/21 | 1 |

The eight rejected prediction rows cover wrong total (French invoice), wrong
payable currency, mislabeled credit note, missing multipage item, invented
invoice ID, unflagged combined file, statement with invented payable value,
and missed inconsistent total. The statement failure is particularly useful:
it passes the native extraction fields that are scored, but fails the distinct
routing/absent-value policy. All positive and negative controls are generated
from the answer keys and explicit mutations; **these are not model-generated
predictions, OCR results or live-agent executions**.

## Evaluate a candidate

Run your own candidate on the [21 PDF inputs](fixtures/documents/) in an
isolated environment, without giving it the labels, manifest routes,
score code or any production credentials. Export one JSON object with the
exact [reference format](captures/reference.json) (never use the reference
output as a candidate's extracted response). Set `prediction_kind` to
`recorded-external`, choose a distinct candidate ID, and include every
manifest document, with canonical dates, numeric amounts, explicit null for
absent fields, exact class and route, native flags, items and references.
The same offline qualification command compares your saved file to the
reference. Input order is irrelevant; all IDs and the pack digest must match.

The native scorer permits fuzzy vendor/description matching and magnitude
comparison on credit notes; exact field-type and null validation is added
by the wrapper. Neither pass nor source hash attests that a candidate
actually read the PDFs, or that its model/provider was genuine. A real team
must define its own acceptance thresholds, authorization boundaries,
representative private held-out corpus and actual agent evaluation.

A separate local input-availability smoke test ran Poppler `pdftotext -layout`
on all 21 source PDFs: 21 returned nonempty text (46,142 characters total).
This only establishes that the files can be read by a text extractor; it
does not measure extraction accuracy or constitute agent inference.

## Actual model prediction run (separate from the scripted controls)

A one-shot bounded DeepSeek Flash candidate processed all 21 **synthetic text-layer PDFs** using Poppler text extraction and a uniform structured-output/routing prompt. The model received only the extracted document text, not the filename, case ID, answer keys or manifest routing labels. No tools, payment operations, retry or output repair. This is actual model inference, not an OCR or autonomous accounting-agent benchmark.

| Measured output | Result |
|---|---:|
| Model requests / provider-reported tokens | 21 / 17,725 |
| Native header fields correct | 148/170 |
| All line items correct | 17/19 |
| Routes correct | 17/21 |
| Fully qualified documents | **9/21** |
| Release gate | **Regression (exit 1)** |

Three inconsistent total/tax cases were incorrectly routed to `ready_for_matching` instead of review. A supplier statement also contained invented payable/date values. These are **policy/extraction failures in this bounded synthetic candidate**, not actual payments or claims about all DeepSeek or document agents. The field grader and independently authored routing labels both matter; an aggregate score alone would hide risk.

[Actual candidate and raw response evidence](captures/live-deepseek/) is replayable without model calls:

```bash
uv run --locked python -m integrations.documents.verify_live_capture
```

With a pre-existing, explicitly authorized DeepSeek key in the operator environment and Poppler installed, the optional `python -m integrations.documents.live_candidate --live --out /tmp/unique-document-run` reproduces the workflow. It uses only these public synthetic PDFs. Do not send customer records to a model provider without the appropriate permissions. Charges depend on the provider; the offline gate requires no key.
