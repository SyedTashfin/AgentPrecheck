# CI/CD and repository security

Every change to this project should be reviewed as a pull request before merging into
`main`. CI tests the evaluator, its deliberately failing controls, replayed evidence
and integration boundaries. A green check is scoped evidence, not proof that any
agent is safe in production.

## Repository controls

The repository administrator configured strict protection on `main`: pull requests
are required; nine status checks (six integration lanes, source quality,
dependency review and dependency audit) must succeed from the GitHub Actions
app; branches must be up to date; conversations must be resolved. Force
pushes and deletion are prohibited, including routine administrator bypass.

The project has one maintainer, so it does not require an independent second
approval until another trusted maintainer exists. That is a governance limitation:
an administrator can still change protection settings. Contributors should not
request disabling checks to merge. Maintainers can inspect the live rules in
[Settings → Branches](https://github.com/SyedTashfin/AgentReleaseGate/settings/branches).

The public repository uses GitHub's free Dependabot alerts and automated security
updates, secret scanning and push protection, private vulnerability reporting,
and CodeQL default scanning for Python and Actions. Each workflow's action
references are pinned to full commit SHAs, with enforcement in repository
settings. There are no provider credentials required for CI. Do not copy real
agent secrets or customer data into fixtures or artifacts.

## Independent packaged site browser check

The [packaged-site-browser job](../.github/workflows/site-browser.yml) runs on
pull requests, pushes to main and manual dispatch with read-only contents access.
It has no deployment role, provider keys or artifact uploads. It leaves the
required checks and Pages qualification unchanged.

To provision once on Ubuntu 24.04 x86-64 with Python 3.12, GNU tar, GNU timeout
and Chromium system libraries, use a separate virtual environment outside the
checkout. From the repository root, run

```bash
python3.12 -m venv "$HOME/.venvs/agentprecheck-browser"
source "$HOME/.venvs/agentprecheck-browser/bin/activate"
python -m pip install --only-binary=:all: --require-hashes -r scripts/site-browser-requirements.txt
python -m playwright install --no-shell chromium
```

With that environment active, reproduce the offline check in one command.

```bash
timeout --kill-after=5s 120s python docs/site/verify_site.py --packaged
```

The verifier runs `scripts/package_pages.sh` once and serves its extracted
archive at `127.0.0.1` under `/AgentReleaseGate/`. Chromium checks all 12
synthetic cases against `examples/scheduled-development-gate.json` at 1440,
390 and 320 pixels. It exercises replay, keyboard focus, simulated clipboard
success and denial, JSON export and the exact skill bytes. Overflow, blocked
requests, failed assets and JavaScript errors fail the check.

Omit `--packaged` for local source screenshots and animated playback checks.
This mode defaults to the headless shell, which the setup above skips. Set
`CHROMIUM_PATH` to an existing H.264-capable Chromium executable for the
video metadata check.

Read the [workflow result](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/site-browser.yml)
for the tested revision. The eight-minute job logs the browser version and each
completed width, and writes a summary only after all 36 comparisons pass.

## Required test lanes

The six integration checks run on every pull request and push to main:

- `deterministic`: required aggregate of three isolated full-suite test shards
  and a parallel evidence-replay job. No test or replay is optional: failed,
  cancelled or skipped dependencies cannot qualify the gate. The stable check
  name and exact-commit Pages verification remain unchanged.
- `scripted-access`: AgentTwin scripted access integration.
- `onboarding`: first-run demo, candidate MCP and full suite/bridge smoke tests.
- `workspace`: native AgentDojo workspace qualification and negative controls.
- `rag-qualification`: pinned offline RAG evidence and multi-domain plan.
- `staging`: real isolated Gitea application and negative controls.

### CI feedback time

The previous serial retail job spent 24m41s in pytest alone (445 tests)
on [PR #45](https://github.com/SyedTashfin/AgentReleaseGate/actions/runs/52108729640).
The dependency cache already hit; setup took under 20 seconds. The expensive
tests launch actual MCP/SDK subprocesses repeatedly, so parallel hosted jobs
are a better first optimization than adding retries, skipping integrations or
reusing mutable runtime state.

`scripts/run_ci_shard.py` partitions by module: SDK/bridge, MCP integration and
all other normally discovered tests. New files automatically run in the
remaining shard; separate runners avoid competing for ports or subprocess
resources. Every shard uploads its own JUnit report and slow-test timings.
The SDK shard checks successful execution of all three real offline SDK
controls (including grouped cancellation). Evidence replay retains the same
positive and negative controls and artifact. The final required
`deterministic` job runs even if a prerequisite fails and accepts only success
from the full test matrix and replay. No new runtime dependency, permission,
credential or branch exemption is needed. A developer can still run the
ordinary full suite locally without sharding.

This trades a little extra runner startup time for lower elapsed feedback
time. Compare the longest hosted shard plus aggregate against the serial
baseline; do not claim a speed-up from estimates or a local machine alone.
Review the timing distribution as the corpus grows.

The required `quality` check rehearses the exact static Pages artifact without
deployment privileges and adds reproducible Ruff correctness rules
(`E9,F63,F7,F82`) across maintained Python sources, full default lint and
formatter checks for the deployment-verifier files and new Python files, shell
and browser JavaScript syntax, and checksum-verified Actionlint workflow checks.
It is intentionally not full style enforcement on every existing file. At the
start of this hardening work, the default Ruff rules reported 71 findings and
the formatter would change 122 files. New code should meet the fuller standard;
existing style debt can be fixed in focused PRs without disguising it through
global suppressions. Shell syntax is checked separately; Actionlint's optional
ShellCheck and Pyflakes integrations are not enabled. A full static type checker
has not been integrated.

Run the local checks from a fresh checkout:

```bash
uvx --from ruff==0.15.0 ruff check --select E9,F63,F7,F82 src tests integrations scripts docs/site
uvx --from ruff==0.15.0 ruff check scripts/verify_pages_gate.py tests/test_pages_gate.py
uvx --from ruff==0.15.0 ruff format --check scripts/verify_pages_gate.py tests/test_pages_gate.py
uv run --locked pytest -q
```

The required, pinned `dependency-audit` workflow audits the four `uv.lock` environments
with uv's OSV-backed audit and the Deep Agents requirements lock with a
checksum-verified OSV scanner. It runs on PRs, pushes and weekly; an advisory or
unavailable audit is a failing result, with JSON evidence retained seven days.
The separate, required PR-only `dependency-review` job rejects newly introduced
high/critical known advisories. Both checks became mandatory only after green
hosted results and the reviewed dependency-remediation sequence. See the
[dependency compatibility notes](dependency-risk.md) for what changed, the
remaining vendor-advisory ambiguity and the limits of zero scanner matches.
CodeQL scans are visible security checks; their results are not a blanket
security certification. No advisory was suppressed to get a green audit.

## Deployment trust boundary

Pages is the only public deployment. The publication workflow is triggered by
the completed retail CI **main push** workflow, never by a pull request's
artifact. It checks out only the fixed protected main branch without persisted Git
credentials, proves its actual HEAD matches the prevalidated target commit
before executing any repository script, verifies the same-commit push runs and
exact successful job/check identities for all six integration checks, source quality and dependency audit,
and confirms the target is still current main before packaging only the intended
static site. It also refuses symlinked site inputs. Missing, stale, failed,
skipped, fake-app, PR, fork or mismatched evidence cannot qualify.

The packaging job has only read permissions. The separate deployment job has
the minimum Pages/OIDC privileges plus read-only access to recheck current
main. It performs another current-head check before publishing the static
artifact. Packaging implements the official Linux Pages tar contract directly and invokes a fully SHA-pinned artifact uploader, avoiding a mutable action inside the pinned composite. The existing Pages environment permits only main. The job does not
execute or deploy candidate-agent code. A manual main-only retry can republish
an already validated commit without replaying untrusted PR artifacts.

The [first verified protected deployment](https://github.com/SyedTashfin/AgentReleaseGate/actions/runs/51999070870) and
[subsequent protected dependency-update deployment](https://github.com/SyedTashfin/AgentReleaseGate/actions/runs/52003838475)
provide reproducible run evidence. This is a release gate for the project's static site, not a continuous
deployment mechanism for customer agents. Review changes to CI policy itself;
branch protection cannot establish independent human separation of duties for
a single maintainer, and current-head checks cannot provide a transactional
lock across GitHub's API and deployment service. The dependency audit and
CodeQL scans detect known classes of issues, not all vulnerabilities.
