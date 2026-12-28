# Maintenance and review

[@SyedTashfin](https://github.com/SyedTashfin) is the sole maintainer of AgentPrecheck. Contributors and reviewers are welcome; repository ownership and merge responsibility remain with the maintainer. [CODEOWNERS](.github/CODEOWNERS) identifies sensitive paths. It does not claim independent human approval or introduce a second-approval requirement.

## Review before merging

- Use a pull request and preserve the required checks and branch protections described in [CI/CD and repository security](docs/devsecops.md). Do not merge on a passing badge alone: check the latest diff, relevant test evidence, review comments and unresolved failures.
- Changes to permissions, evaluator contracts, fixtures, scorers, evidence generation, dependencies and workflows receive particular review. For a changed release decision, require both a successful reference and a known regression that is rejected; explain compatibility and distinguish scripted, replayed and live evidence.
- Before approving any workflow run from an untrusted fork, inspect the exact proposed changes, including workflow definitions, dependency manifests, scripts, tests and other code that workflows execute. Recheck on new commits. Do not approve suspicious runs or grant secrets, extra privileges or deployment access to obtain a green check. Use synthetic data and follow [SECURITY.md](SECURITY.md).
- Explain requested changes or declined contributions respectfully, based on evidence, scope, compatibility or safety. A contributor's account age, use of AI or unfamiliarity with the project is not by itself a reason to reject a contribution; review the actual work.

There is no promised response time or independent second maintainer. Security reports follow [SECURITY.md](SECURITY.md); conduct concerns follow the [code of conduct](CODE_OF_CONDUCT.md).
