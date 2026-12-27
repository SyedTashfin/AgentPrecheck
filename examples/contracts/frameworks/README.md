# Agent framework compatibility example

Already using an agent SDK? You do not have to replace it with AgentPrecheck. Keep running your application in its own test environment, collect the observed outcomes, and check those outcomes against a separately reviewed contract.

This example runs **OpenAI Agents SDK 0.30.0**, **Pydantic AI Slim 2.84.0** and **LangGraph 1.3.6** using a fictional document-counting workflow. The first two use their official scripted model helpers; LangGraph runs a deterministic state graph. The three candidates return a correct result, a deliberately wrong count or an incomplete result. No language model inference, tools, customer records or external service is involved.

## Run the compatibility example

Use a new disposable Python 3.12 environment. The optional package set is separate from AgentPrecheck's main locked environment; these exact package versions were exercised on Linux x86-64. Installing packages needs internet access; the example itself does not.

From the repository root:

```bash
python3.12 -m venv .venv-framework-example
. .venv-framework-example/bin/activate
python -m pip install --only-binary=:all: -r examples/contracts/frameworks/requirements.lock
python -m pip check
python examples/contracts/frameworks/smoke.py --out framework-example-results
```

Run in an isolated test environment without real provider credentials. The example disables SDK tracing and model requests and detects selected Python socket calls during fixture execution, but it is **not an OS sandbox**. The output directory must be new; choose another name to repeat the run. No existing report or baseline is overwritten. The package pins are a tested snapshot, not an assurance that every dependency is free of vulnerabilities.

| Framework | Requirements met | Wrong count | Missing evidence |
| --- | --- | --- | --- |
| OpenAI Agents SDK (scripted model) | PASS (0) | FAIL (1) | BLOCKED (2) |
| Pydantic AI (test model) | PASS (0) | FAIL (1) | BLOCKED (2) |
| LangGraph (deterministic graph) | PASS (0) | FAIL (1) | BLOCKED (2) |

The script also pins one passing result for each framework and verifies that the deliberately wrong and incomplete candidates are classified as new failures and blocked comparisons respectively. Each test uses actual public SDK result objects or graph state, not observations constructed from the expected contract. The fixture profile records the example, evaluator and installed framework versions; output includes separate observed results and reports.

## Use the same approach in your application

1. Choose a representative task and write down what correct means **before running the agent**. The [workflow starter](../document-routing/README.md) can help create a data-only draft to review.
2. Run your own dedicated test agent through its normal supported SDK/API. Record the actual result or independently observed state change. Do not have the tested agent decide whether it passed.
3. Map just the reviewed scalar fields to AgentPrecheck's [observation format](../../../docs/workflow-contract.md). A missing or untrusted result must block rather than become a pass. The `observation` function in `smoke.py` illustrates the small adapter at this boundary; its field names and values are specific to this fictional task. Validate real input schemas and reject ambiguous or malformed result data before projecting it.
4. Use `check` on the current result. Optionally pin a passing, profiled run and compare a future candidate against it. Keep the fixture, grader, observer and profile aligned. No previous release is necessary for the requirements-only route.

This verifies **result-to-contract plumbing**, including regression reporting; it does not establish model accuracy, live provider compatibility, complete security coverage or universal agent support. Actual task quality and permission behavior require representative independently observed runs. For agent applications that can expose supported MCP tools, the existing [native connection guide](../../../docs/first-run.md) is a separate integration path. Hermes live CLI compatibility is not verified by these examples. Do not send private profiles or credentials to AgentPrecheck.

Upstream references: [OpenAI Agents SDK testing](https://openai.github.io/openai-agents-python/testing/), [Pydantic AI unit testing](https://pydantic.dev/docs/ai/guides/testing/), [LangGraph graph API](https://docs.langchain.com/oss/python/langgraph/use-graph-api).
