# Incident-routing callback example

A support or operations team needs critical incidents routed to on-call, ordinary incidents kept in the normal queue, and duplicate incident submissions to leave just one record. This example offers a dependency-free scripted candidate or an optional actual Pydantic AI tool callback. Both use a synthetic in-memory queue to observe outcomes, not the candidate's final response.

The optional SDK mode uses Pydantic AI's deterministic `TestModel`; neither mode makes inference or provider requests. These are integration controls, not a model score or proof of production readiness.

## Run without dependencies

In the extracted offline checker ZIP (or repository root), with Python 3.12+:

```sh
python3 examples/contracts/incident-routing/run.py --scripted --out incident-run
```

On Windows use `py -3.12`. The script executes a separate synthetic candidate against a fresh queue for each case. It prepares the reviewed example contract, observes the queue, checks the three versions, and pins the passing reference for the two controlled comparisons. No Git, SDK, model, key or network is needed. Use a fresh output directory. The wrapper exits 0 only if the expected 0/1/2 outcomes all occur; it is not the release verdict for your own agent.

## Optional Pydantic AI integration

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

`incident-run` contains a fixture-bound profile, reviewed contract, local service events, final queue state, packaged observations, reports and a pinned passing baseline. Scripted and SDK runs have distinct profile hashes; do not compare one mode against the other. Each observed fact is derived from the service evidence, not from expected assertions. The candidate's final prose is identical in all three modes. The comparison identifies the critical queue assertion as newly failed, or marks incomplete evidence as blocked.

## Adapt the example to your own workflow

Use this as a reference implementation, not a generic runner. The demo wrapper asserts its fixed scenario IDs/counts and automatically pins only its synthetic reference. For other workflows, adapt the observer and reviewed rules, then use the public checker directly.

The example is intentionally split into three parts:

- `fixtures.json` contains the inputs and initial state; `draft.json` contains expected facts. Review these first.
- `candidate.py` calls the synthetic application. Replace this with your existing agent invocation in an independently isolated test environment; the toy in-process callback is not a security sandbox.
- `run.py` owns the independent queue and `project()` derives typed facts from its actual events and resulting state. Replace that observer with your own trusted integration test or service-side recorder; never use the agent's unsupported self-report. Change the evaluation profile when fixtures, observer or grading rules change, not simply when the candidate changes.

For example, after the scripted run, use the same one-command checker that an existing CI test can use. This example compares the deliberately changed candidate against the already pinned passing reference:

```sh
python3 scripts/check_recorded_workflow.py --contract incident-run/contract.json \
  --profile incident-run/profile.json --results incident-run/regressed/results.json \
  --evidence-dir incident-run/regressed/evidence --candidate-id regressed \
  --trusted-observer --baseline incident-run/baseline.json \
  --baseline-observations incident-run/reference-observations.json --out-dir reviewed-change
```

Expect exit 1. `reviewed-change/report.json` names the critical queue failure. Open the corresponding local `incident-run/regressed/evidence/critical.json` and the reviewed `draft.json` to see the actual route and expected route; the report deliberately omits those values. `reviewed-change/observations.json` binds the recorded fact to the evidence file digest. Do not copy raw customer values into shared logs. See the [observer guide](../observer-packaging/README.md) to verify retained evidence against separately stored digests.

For a real candidate, omit both baseline flags if no previous reference exists. Pin a passing run deliberately once you review its profile and evidence; do not automatically promote later passes. In CI, propagate the check command's own exit code (0 pass, 1 fail, 2 blocked), not the demo wrapper's status.

## Replay without the SDK

After the first run, reproduce the checks over retained synthetic evidence using only Python's standard library. This does not execute the candidate again:

```bash
python3 examples/contracts/incident-routing/run.py --replay incident-run --out incident-replay
```

The replay reconstructs observed facts from recorded service events, detects inconsistent results, and repackages the same evidence through the existing helper. This checks internal consistency; it cannot authenticate that the retained evidence genuinely came from a trusted observer. A digest identifies bytes, not who produced them.

For your own application, review a contract before running the candidate, independently observe actual writes or other outcomes in an isolated test service, and run the [workflow contract CLI](https://github.com/SyedTashfin/AgentReleaseGate/blob/main/docs/workflow-contract.md). No previous version is required. Only pin a passing, comparable baseline when you need regression history. Never use real incident data, private profiles or provider credentials for this example.
