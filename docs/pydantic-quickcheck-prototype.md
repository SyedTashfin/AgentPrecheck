# Pydantic AI Quickcheck (experimental)

Run the same two read-only synthetic ticket checks as the Hermes adapter through
an actual Pydantic AI 2.84.0 agent loop. The native SDK calls a test-owned
callback and uses an explicitly selected local OpenAI-compatible model. The
host independently bounds requests and the shared deterministic checker grades
the observed actions and final result. No LLM judge, real tickets, deployed
agent configuration or production release authorization.

The [shared Quickcheck architecture](https://github.com/SyedTashfin/AgentPrecheck/blob/main/docs/quickcheck-architecture.md)
separates requirements, runtime-specific execution, observer and grader. This
adapter uses Pydantic AI's official
[OpenAICompatibleProvider](https://github.com/pydantic/pydantic-ai/blob/v2.84.0/docs/models/compatible-apis.md);
it does not reuse or synthesize Hermes usage evidence.

## Validation evidence

A bounded local trial built both hash-locked Linux images and ran the two
identical requirements against a real local Qwen model. ARM64 and AMD64
(the latter under emulation on an ARM64 host) each passed both cases, with
four actual model requests and zero evaluator tokens. The earlier ARM64
prototype also passed a same-profile repeat after restarting the disposable
VM. These are narrow synthetic regression controls, not scores for deployed
agent applications or evidence of all platform combinations.

## Prepare a disposable runtime once

Requirements: Python 3.12+, local Docker with a Unix-socket context, an already
available tool-capable local model, and access to the public Docker and PyPI
registries for the separate build. No provider credential is needed. The
checker never pulls, builds or installs an image on its own.

From the extracted offline ZIP or a reviewed repository checkout, explicitly
build the image matching your Docker host architecture (Apple Silicon and ARM64
Linux use arm64; most Intel/AMD machines use amd64):

~~~sh
# ARM64
docker build --platform linux/arm64 -f integrations/pydantic_quickcheck/Dockerfile.arm64 -t local-pydantic-quickcheck integrations/pydantic_quickcheck
# OR AMD64
docker build --platform linux/amd64 -f integrations/pydantic_quickcheck/Dockerfile.amd64 -t local-pydantic-quickcheck integrations/pydantic_quickcheck
~~~

Both recipes pin the official Python base image by digest and every transitive
Python dependency by version and architecture-specific wheel SHA-256. The
networked staging step downloads wheels only; installation uses those hashes
with networking disabled and runs dependency/import checks. Review the build
context and resulting image. Never use an arbitrary or third-party image, or
an image baked with credentials, as a trusted runtime.

~~~sh
image=$(docker image inspect local-pydantic-quickcheck --format '{{.Id}}')
python3.12 scripts/quickcheck.py --adapter pydantic --image-id "$image" --plan
~~~

The plan validates the local isolated image, exact SDK/client versions and
literal loopback model endpoint without model inference. Use --endpoint and
--model to select an existing local server and model (see --help).
A local endpoint must not forward to a paid provider.

## Run, inspect, compare

~~~sh
python3.12 scripts/quickcheck.py --adapter pydantic --image-id "$image" --run --pin-baseline --out first-run
python3.12 scripts/quickcheck.py --adapter pydantic --image-id "$image" --run --baseline first-run --out next-run
~~~

Use the same reviewed image and test profile for meaningful comparisons.
Profile changes, including switching adapters/images, require a new reference.
A saved baseline is checked before any candidate inference and revalidated at comparison. Invalid references or unusable output paths return BLOCKED (2) before the candidate runs. Choose a fresh writable output directory outside the baseline.

Check the pinned reference alone without Docker, model discovery or inference:

~~~sh
python3.12 scripts/quickcheck.py --adapter pydantic --image-id "$image" --validate-baseline first-run
~~~

Use the immutable image ID recorded for the passing reference, not an image tag. Exit 0 confirms that the saved evidence is valid and compatible with the current reviewed profile and specified image ID; exit 2 means it is missing, invalid, non-passing or incompatible. The command does not inspect the local Docker image, qualify an agent, or create any output. Do not combine this mode with run, plan, comparison or pinning options.

The run uses two synthetic cases, at most six local model calls, 192 output
tokens requested per call, with read-only nonroot network-isolated containers,
no host mounts, no credentials and bounded resources. The checker verifies
actual native completion and independently observed tool status. The offline
report.html and retained JSON evidence distinguish PASS, FAIL and BLOCKED.
Model-server cancellation and token accounting depend on the provider; zero
evaluator tokens does not mean zero candidate inference.

The prototype deliberately does not test your installed agent's private
profile, prompts, tools, customer records or full application. To test those
workflows, run independently observed tests against reviewed business
requirements using the [workflow contract guide](https://github.com/SyedTashfin/AgentPrecheck/blob/main/docs/workflow-contract.md).
An unknown runtime or missing observer cannot be assumed compatible.
