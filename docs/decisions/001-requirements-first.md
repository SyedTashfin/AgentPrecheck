# ADR-001: Requirements-first release checks with optional historical comparison

Status: proposed for independent review, 2026-12-27. Not a claim of implementation or production qualification.

## Context and decision

The existing AgentPrecheck native oracle-based suites compare candidate behavior against reviewed, synthetic scenarios and known-good controls. These remain unchanged. A previous customer run is not required for current qualification. A prior candidate's behavior is not a substitute for an independent requirement. Add a lightweight experimental workflow-contract layer for externally observed tasks, then an opt-in comparison against an explicitly promoted known-good result. Preserve the existing native comparison task (#58) as a distinct contribution.

## Contract and evidence

Version stable case identifiers, expected outcomes and evaluator rules. Input data and starting state must be comparable, with versioned task fixture/config and grader identity. Candidate identity is separate from case/contract identity; a version label alone is not attestation. Capture observed facts from an independent evaluator in an isolated test environment; prohibit arbitrary executable content in user contracts. Store sufficient bounded, local evidence to reproduce decisions, with sensitive content excluded by default. Local run results are immutable; the baseline is an explicit reference to a passing run, never silently replaced. Do not copy entire agent memory or credentials. Reject invalid or incomplete inputs as blocked; keep required failures separate from aggregate quality metrics. No history is a normal condition; incomparable history is reported as unavailable; neither can silently change the current verdict. No automatic release authorization.

## User experience and CI

A single check entry path should produce current requirement PASS, FAIL, or BLOCKED. If an accepted compatible baseline exists, include comparisons; otherwise indicate not available. Promotion is deliberate, auditable, and separate from checking. The same check may run in existing CI with fixed artifacts. Runtime adapters must be explicit, bounded and isolated; no live profile or production credentials. Report 'comparison unavailable' when previous evidence is missing, incompatible, or incomplete. Distinguish exact deterministic observations from stochastic quality estimates. Later repeat trials for variance and report samples/ranges, not unjustified one-shot rankings. Separate discovery/configuration from execution, hide no costs or dependency requirements.

## Alternatives

- Mandatory before/after: reproducible but excludes users who already updated. Reject as obligatory.
- Golden benchmark only: easy first run but limited to supplied scenario; cannot establish personal historical change. Retain as first route.
- Universal safety score: lacks evidence coverage and could hide critical failures. Reject.
- Hosted evaluation/dashboard: useful at scale but burdens privacy and onboarding; defer, keep simple local artifacts and CI.

## Evidence from primary sources

- Inspect AI tasks and logs: separate task, solver, scoring, reproducible execution evidence. https://inspect.aisi.org.uk/tasks.html ; https://inspect.aisi.org.uk/eval-logs.html
- LangSmith versions datasets, compares experiments for the same examples. https://docs.langchain.com/langsmith/manage-datasets ; https://docs.langchain.com/langsmith/compare-experiment-results
- Braintrust preserves experiments and explicit/default baseline selection, with branch/dataset alignment and comparative results. https://docs.braintrust.dev/evaluate/run-evaluations ; https://docs.braintrust.dev/evaluate/compare-experiments
- Paris-area employer postings explicitly list agent functional/performance/regression testing (SCC), test environments and regression tests (Alphaguard), evaluation platforms (Doctolib), reliable evaluation infrastructure (Mistral). These establish relevant engineering demand, not willingness to adopt AgentPrecheck or job eligibility. https://fr.linkedin.com/jobs/view/junior-agentic-ai-engineer-h-f-at-scc-france-4503503742 ; https://www.welcometothejungle.com/fr/companies/alphaguard-antler-portfolio/jobs/08da5fe4-2faf-4217-a04f-365ff94bf5c6 ; https://jobs.ashbyhq.com/doctolib/75d2e4d3-4ddc-40e1-9e6c-b5cc499e27a1/ ; https://jobs.ashbyhq.com/mistral.ai/ff382d26-285e-499d-973f-3d789d995ff9

## Acceptance criteria and rollout

1. Current valid passing/failing/blocked observations each produce their own outcome without prior storage. Test missing history as an explicit normal state.
2. An approved passing baseline remains intact across failed, blocked, incompatible and subsequent checks. Profile/contract identity and canonical provenance must match before comparison.
3. Known controlled regression and recovery show per-case changes; missing/corrupt/mismatched evidence never reports a trusted comparison. Verify reports and inputs independently, never trust candidate self-score.
4. Local example executes against a separate existing app with an independent observer; distinguish recorded controls from live inference or genuine new/old releases. Before claiming real-agent UX, run an isolated genuine candidate on both versions and independently verify outcomes on representative tasks.
5. No provider/credentials/network required for offline mode. New surface doesn't change native scorers, mandatory CI or branch protection. Test entrypoint, docs and CI; normal protected merge only when authorized and green. Later integrate one explicit live adapter and first-run guide after verification. No outreach until verified actual onboarding.
