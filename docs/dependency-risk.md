# Temporary LiteLLM compatibility qualification

This is a **temporary, tested uv-only compatibility override**, not a claim
that the dependency graph has no vulnerabilities. The deterministic retail tests still execute the
pinned native τ² retail database and tool code. They do not execute the LiteLLM
proxy or require provider credentials; the upstream package nevertheless eagerly
imports its model runtime and therefore installs/imports LiteLLM.

## Why explicitly override the pin?

The exact upstream τ² revision
[`9daa383b5fe51615248e320759c86a9e100ba5fa`](https://github.com/sierra-research/tau2-bench/tree/9daa383b5fe51615248e320759c86a9e100ba5fa)
requires `litellm>=1.80.15,<1.82.7`. That cap was introduced by upstream
[PR #193](https://github.com/sierra-research/tau2-bench/pull/193) to exclude
the compromised 1.82.7 and 1.82.8 uploads, not because of a demonstrated
incompatibility with every later version. The current lock at 1.82.6 has
19 GitHub-reviewed advisories. Normal dependency resolution cannot choose
a patched version while retaining the cap.

An [unmerged upstream proposal, #835](https://github.com/sierra-research/tau2-bench/pull/835),
would raise the minimum to 1.110.0. It is not a trusted upstream release and
that exact version is already within ranges of subsequently published vendor
advisories. We do not execute or pin that PR branch.

The local resolver exception instead explicitly selects **exactly 1.114.1**,
published December 18, 2026 ([official release](https://github.com/BerriAI/litellm/releases/tag/v1.114.1),
[PyPI](https://pypi.org/project/litellm/1.114.1/)). It excludes the compromised
versions and the known current reviewed vulnerability ranges. No τ² native
source, evaluation fixture, scorer or test is replaced. This is a uv-only
compatibility exception for the documented checked-out repository workflow:
ordinary unconstrained pip installation is not supported by this exception.
Remove it when upstream has published a suitably patched compatible pin.

## Evidence and remaining risks

On December 26, 2026, the two exact official release artifacts used for
the normal CI targets were cryptographically verified using
[PyPI's documented procedure](https://docs.pypi.org/attestations/consuming-attestations/)
and `pypi-attestations==0.0.32`, against publisher
`https://github.com/BerriAI/project-releaser`:

| Artifact | SHA-256 | Verification |
|---|---|---|
| `litellm-1.114.1-cp310-abi3-manylinux_2_28_x86_64.whl` | `46bb1bc2e96d9a15ad1b4c17b3063c8c41ee6d08ac407308a6c3fbbcff053161` | OK |
| `litellm-1.114.1-cp310-abi3-macosx_11_0_arm64.whl` | `c70c0a59b8d8d6fff0efd44d927f7b3e21cabc33bae349bbf0eb19ffaa0ad96c` | OK |

Publisher verification binds an artifact to its release workflow; it does not
prove the code is bug-free. The Linux wheel was also inspected as data
without importing it: no `.pth` files, expected τ² import symbols and
bundled cost-map introspection present. The exact merged candidate passed the existing complete hosted CI checks,
including the offline import test. The candidate was **not installed or
executed on the developer's production device**.

- GitHub's reviewed advisory database was checked for the exact proposed
  version: no currently reported affected range.
- An [OSV batch query](https://google.github.io/osv.dev/api/#tag/Query/operation/OSV_QueryBatch)
  on every registry package/version in this branch's locked root environment
  returned no matching advisories over 129 pins (with the separately proposed
  pytest 9.0.3 fix). The two local/Git source packages are outside that registry
  check; this is not a guarantee of zero vulnerabilities.
- The vendor's own published advisory list was also examined, not just
  Dependabot. One old advisory,
  [GHSA-mpqq-3cc5-fgh2](https://github.com/BerriAI/litellm/security/advisories/GHSA-mpqq-3cc5-fgh2),
  is recorded as low severity and gives an open-ended range `>=1.86.0` but identifies 1.86.3 as patched. Its
  inconsistent metadata prevents an unqualified assertion that the vendor
  list has no matches; its scope is proxy authorization-failure logging,
  not AgentPrecheck's offline retail operations. Do not ignore this
  discrepancy or infer that previously exposed keys are safe.
  Independent review of the verified Linux release wheel found
  `redact_logged_api_key` hashing the normalized key and called by the
  spend-log row builder, metadata cleanup and database spend-update writer.
  That matches the described correction; the project does not execute or
  validate LiteLLM's proxy authorization-failure logging runtime.
- After both independently merged pytest fixes, the same compatibility
  change was rebased onto main and the four locked environments audited
  without installing this candidate on the developer device. The root
  (130 audited package versions), AgentDojo (73), AgentTwin (39) and
  Deep Agents (60 requirements found by OSV Scanner) returned no matching
  advisories in those scans. The earlier hosted candidate at
  [75cb23c8](https://github.com/SyedTashfin/AgentPrecheck/commit/75cb23c8de12fb3442ae10719a88c6cbb9421cff)
  also passed the ordinary integration checks. Neither the earlier hosted
  run nor offline advisory lookups substitute for the current full CI.
  The final reviewed [PR #18](https://github.com/SyedTashfin/AgentPrecheck/pull/18)
  passed all eight then-required checks, the four-environment dependency audit
  and CodeQL before its protected merge on December 26. The dependency audit
  then also succeeded on main and became a ninth required check. After
  the dependency graph refreshed, GitHub Dependabot reported all 21 original
  tracked advisory entries fixed and zero entries open. This is a point-in-time
  result for the reviewed advisory database, not clearance of the separate
  vendor metadata ambiguity or a guarantee against future findings.
- The targeted resolver changed only LiteLLM and required dependencies:
  four additions (cachetools, h2, hpack, hyperframe), importlib-metadata and
  tokenizers constraints, and deletion of the now-unused lazy-importer.
  No advisory is suppressed.

**Future compatibility changes:** review vendor advisory ambiguity and verify the full
credential-free protected CI suite for this exact revision, including native
retail, replay evidence, prompt-injection captures, no-key installation,
and explicit no-network import. A failed runtime or security check blocks
promotion; do not bypass, remove, or weaken any test. Provider-model behavior,
LiteLLM proxy deployment and arbitrary platform wheel compatibility are not
established by these tests.
