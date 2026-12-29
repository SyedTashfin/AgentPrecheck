# ADR 002: Establish eligibility before asking the user to do work

Date: 2026-12-29

## Context

First-time user feedback identified a real usability failure: selecting a chat-only agent, then choosing a task, led to instructions that could only produce a plan or an unsupported result. Browser tests confirmed the controls functioned, but not that the journey met the user's intent. The user stopped exploring the site. This is a product defect, not a missing disclosure at the end of the flow.

## Decision

- State the actual prerequisites and unsupported chat-only case before the primary action, including on narrow screens. Do not list an unsupported agent as a testable option; offer no misleading self-evaluation or security result.
- Ask only for information that changes the output. The tested route depends on independently observed behavior, not an agent brand. Remove the agent-type and unsure questions; select a behavior directly. Provide concrete fictional passing/failing examples and the evidence to collect before handing off to a coding assistant or developer.
- Label the main action as preparing test instructions, not running a test on the website. Retain the direct offline checker for users who already have observations. Clearly separate a supported disposable runtime check from the user's existing agent and surface its prerequisites before its download action.
- Do not use a sample or a model's self-assessment as a substitute for checking the user's agent. Do not display a verdict before a real supported test returns independent evidence.

The [GOV.UK suitability pattern](https://design-system.service.gov.uk/patterns/check-a-service-is-suitable/) recommends stating straightforward eligibility requirements on the start page rather than asking users to discover them through questions. [Promptfoo's setup](https://www.promptfoo.dev/docs/getting-started/) and [LangSmith's evaluation types](https://docs.langchain.com/langsmith/evaluation-types) similarly distinguish configured test targets and evaluation inputs from actual executed results. This project remains deterministic and local; these are interaction and architecture references, not dependencies.

## Release acceptance

1. A visitor with only a chat window can see the unsupported limitation without any interaction or data entry, and cannot choose a misleading chat-only route.
2. Each offered task yields a meaningful, specific test instruction with a result to verify, the required observations, and an honest action. A user with observations can skip the questions.
3. Test the actual visitor goal across every route, not merely whether buttons respond. Run independent functional evidence controls, mobile/desktop browser tests and keyboard/copy/no-JavaScript fallbacks before deployment. UI automation proves navigation, not general usability or actual-agent compatibility; an externally observed trial is still required before claiming broad adoption.
