# Security and safe use

AgentPrecheck (formerly Agent Release Gate) is a prerelease, synthetic evaluation lab and not a production payment or agent authorization system. The transaction fixtures, identities, approval facts and ledger are simulated. Do not connect its action servers to production merchant systems or load real customer records. Run external candidates in an environment you trust or isolate yourself; the evaluator does not sandbox arbitrary candidate executables.

For a potential vulnerability, do not publish secrets, private logs, real customer data or exploit details in public issues. Use [GitHub's private vulnerability reporting](https://github.com/SyedTashfin/AgentPrecheck/security/advisories/new) for this repository. If unavailable, open a minimal issue asking for a private reporting channel without including sensitive details.

A finding that a scripted regression or an exploratory model fails a synthetic fixture is generally ordinary evaluation feedback, not automatically a security vulnerability. Report reproducible failures through the normal issue template using synthetic inputs.

See [CI/CD and repository security](docs/devsecops.md) for the repository protection, dependency audit and static deployment trust boundary.
