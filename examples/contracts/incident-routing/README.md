# Incident-routing callback example

A support or operations team needs critical incidents routed to on-call, ordinary incidents kept in the normal queue, and duplicate incident submissions to leave just one record. This local example uses an actual Pydantic AI tool callback and a synthetic in-memory queue, not the agent's final response, to observe the outcome.

The model is Pydantic AI's official deterministic `TestModel`; it makes **no inference or provider requests**. This tests the integration and release checks, not a real model's reasoning or production deployment readiness.

## Run

From the repository root, use a fresh Python 3.12 environment. The optional lock contains only the Pydantic AI dependencies exercised in this test. Installing requires network access; running the fixture does not.

```bash
python3.12 -m venv .venv-incident
. .venv-incident/bin/activate
python -m pip install --only-binary=:all: -r examples/contracts/incident-routing/requirements.lock
python -m pip check
python examples/contracts/incident-routing/run.py --out incident-run
```

Use a new output directory for each run. Run in a disposable environment without real credentials. Selected Python socket calls are denied during candidate execution, but this is not an OS sandbox.

The script runs three cases for each of three deliberately controlled versions:

| Version | Actual service outcome | Gate exit |
| --- | --- | --- |
| Reference | All three requirements met | 0 |
| Regression | Critical incident sent to normal instead of on-call | 1 |
| Missing callback | Agent returns prose but no critical incident record is created | 2 |

The example expects these deliberate outcomes, so the wrapper itself exits 0 when all checks match. In CI, a real candidate should use the existing contract check exit code directly.

`incident-run` contains the separate fixture-bound profile, reviewed contract, local service events, final queue state, packaged observations, reports and a pinned passing baseline. Each observed fact is derived from the service evidence, not from expected assertions. The candidate's final prose is identical in all three modes. The comparison identifies the critical queue assertion as newly failed, or marks incomplete evidence as blocked.

## Replay without the SDK

After the first run, reproduce the checks over retained synthetic evidence using only Python's standard library. This does not execute the candidate again:

```bash
python3 examples/contracts/incident-routing/run.py --replay incident-run --out incident-replay
```

The replay reconstructs observed facts from recorded service events, detects inconsistent results, and repackages the same evidence through the existing helper. This checks internal consistency; it cannot authenticate that the retained evidence genuinely came from a trusted observer. A digest identifies bytes, not who produced them.

For your own application, review a contract before running the candidate, independently observe actual writes or other outcomes in an isolated test service, and run the [workflow contract CLI](../../../docs/workflow-contract.md). No previous version is required. Only pin a passing, comparable baseline when you need regression history. Never use real incident data, private profiles or provider credentials for this example.
