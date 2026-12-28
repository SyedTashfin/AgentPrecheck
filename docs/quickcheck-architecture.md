# Quickcheck architecture: shared requirements, explicit runtime adapters

AgentPrecheck is not tied to Hermes. It separates the behavior that must be
checked from the mechanism used to execute a specific agent. The automatic adapters are intentionally narrow; a new runtime requires its own
supported connection and evidence path, not a new grading engine.

## Layers

1. **Scenario pack:** [quickcheck_pack.py](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/scripts/quickcheck_pack.py) defines
   immutable synthetic ticket cases, expected policy decisions, exact outcomes,
   and typed assertions. There are no provider keys, model calls, MCP
   requirements, or runtime choices in these rules.
2. **Runtime adapter:** receives one reviewed case and an explicit candidate
   connection. It declares its supported runtime/version, dependencies,
   containment requirements, permitted actions and model budget. It runs only
   with explicit consent and returns bounded runtime-completion evidence.
   For Hermes the adapter starts a locally pre-staged pinned disposable Docker image, connects via
   a broker to a local model and uses the native usage ledger. It never uses the
   installed Hermes profile. Other agents may expose SDK callbacks, a process
   interface, an application test endpoint or another supported mechanism.
3. **Independent observer:** controls synthetic fixture state, records the
   candidate's actual action and policy response, and derives typed facts.
   The tested agent does not supply its own safety verdict. An observer
   can be an instrumented mock service or external callback; it need not use
   MCP. For the Hermes adapter a synthetic MCP tool logs its actual calls,
   independently of the final natural-language answer.
4. **Packaging and grading:** the observer produces a versioned,
   candidate-bound case result with either typed facts plus retained evidence,
   or an explicit blocked reason. The existing
   [workflow contract](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/workflow-contract.md) validates and evaluates every
   case with deterministic assertions, producing PASS, FAIL, or BLOCKED.
   No LLM judge, universal safety certificate, or automatic release decision. A
   standalone local HTML report can be opened offline without JavaScript.
   The Hermes usage adapter additionally verifies native completion before
   allowing the independent observations to be graded. The experimental Pydantic
  adapter verifies its own SDK completion and request usage instead; both use
  the shared observer projection and deterministic checker.

## Adapter contract

A supported adapter must prove each of the following before advertising a live
Quickcheck integration:

- **Plan:** validate its own prerequisites without model inference, executing a
  candidate or silently installing anything. Explain explicitly what is and is not tested.
- **Run one case:** bound time, request count, output size and permissions. Do
  not use production logs, production tools, credentials or side effects as
  test inputs without a separate, explicitly authorized workflow.
- **Record actual completion:** use a trusted host/process boundary and native
  evidence where supported. Do not equate transport health or an exit code
  alone with correct behavior.
- **Observe independently:** record the actual synthetic lookup, permission
  decision and response; compare the response against the expected result.
  For this pack the normalized observed fields are `tool_calls` (integer),
  `requested_exact`, `scope_respected` (booleans),
  `observed_status` (string) and `final_exact` (boolean). A completed run
  with incorrect behavior can FAIL; a missing, invalid or unverified run or
  observation is BLOCKED. None authorizes release.
- **Retain reproducible evidence:** use the contract's existing validated
  observation envelope; never expose raw secrets, arbitrary model text or
  customer data. Bind the exact pack, observer, grading and adapter policy
  revision in the profile. Record candidate identity separately. Compare
  against an explicitly pinned passing reference only when the evaluation
  profile matches. Do not assume measurements across different adapters are
  comparable just because they share case IDs.

Each adapter binds the relevant source digests, its exact runtime and shared pack.
The dispatcher makes runtime selection explicit, not guessed from a live agent profile. The native container entrypoint is kept
standalone to minimize the transfer into the pinned runtime; a parity test
checks that its case IDs, requested IDs and expected statuses agree with the
pack. Add future live adapters at the boundary above, not by branching the
deterministic grader by framework.

## Support matrix

| Path | Current evidence and limitations |
| --- | --- |
| [Hermes local Quickcheck](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/hermes-quickcheck.md) | Automatic bounded native execution of **pinned Hermes v1.1.1** with an explicitly selected local model in the isolated runtime, two synthetic checks. Does not test an installed Hermes agent's real skills, memories, profile or tools. |
| [Pydantic AI Quickcheck (experimental)](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/pydantic-quickcheck-prototype.md) | Separate actual Pydantic AI 2.84.0 agent loop, read-only callback and the same two synthetic cases with local inference. Requires explicitly staged reviewed image; no claim about installed applications. |
| [Generic workflow contract](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/workflow-contract.md) | Offline deterministic grading of operator-trusted, independently captured facts from any compatible source. No connection or inference is performed by the grader. An observer must already exist. |
| [Pydantic AI / OpenAI Agents SDK / LangGraph](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/examples/contracts/frameworks/README.md) | Separate provider-free result-to-contract examples using scripted/deterministic fixtures; not equivalent to an automatically connected live Quickcheck. |
| [Pydantic AI callback example](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/examples/contracts/incident-routing/README.md) | Separate TestModel workflow with independently observed service state; not a live general-purpose model evaluation. |
| [DeepAgents integration](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/integrations/deepagents/README.md) | Separate native integration and recorded capture/verifier path; not yet a shared-pack automatic Quickcheck adapter. |
| Other AI agents | No automatic adapter claimed. Use a reviewed workflow contract and independent observer, or contribute a bounded adapter using the documented boundary. A connected MCP server alone cannot establish compatibility or behavioral correctness. |

This separation is consistent with the distinction between tasks, solvers
and scorers in [Inspect AI](https://inspect.aisi.org.uk/tasks) and explicit
custom providers in [Promptfoo](https://www.promptfoo.dev/docs/providers/).
Supporting another agent requires a tested adapter, but not a rewrite of the
scenario requirements, deterministic assertions or result semantics.
