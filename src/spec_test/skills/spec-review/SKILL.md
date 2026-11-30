---
name: spec-review
description: Hand the feature plan and implementation to independent reviewers using the Nessa review skills.
---

# Review the feature against user intent

Use the shared Nessa **spec-test** skill and its **Adversarial Plan Review and Formal Verification** rubric to derive obligations from the original user request. Both reviewers receive the user's words and corrections, the feature path, the domain rule IDs and the existing decision owners. Resolve the skill through the agent host (`nessalabs-skills:spec-test`) or the upstream source when the host lacks it. [Spec-test skill](https://github.com/nessalabs/skills/blob/wip/skills/engineering/spec-test/SKILL.md) · [Review rubric](https://github.com/nessalabs/skills/blob/wip/skills/engineering/spec-test/references/adversarial-review.md)

- **Plan review**. Give a fresh reviewer the feature, draft plan and relevant source paths. Have it derive its own invariant and find an implementation that would pass the proposed checks while violating the goal. Where risks interact, give the shortest failing history, expected domain observation and a check that would catch it. Record the finding and disposition in the feature. Show a simpler existing primitive or preparatory refactor when supported by the code, and ask for a product decision where appropriate.
- **Code review**. Give an independent reviewer the same accepted intent and obligations, the diff, revision, native results and replay inputs. Use the shared rubric for the intent comparison and `nessalabs-skills:pull-requests` for diff review. Trace the actual caller and effects, look for implementations that could pass the tests for the wrong reason, and report uncovered scenarios or a concrete counterexample through the existing review. [Code review skill](https://github.com/nessalabs/skills/blob/wip/skills/engineering/pull-requests/SKILL.md)

Record who performed the review. `spec-test review-packet` collects manual review items. Always send the actual feature and required scenarios, including rules with automated checks. `spec-test verify` reconciles executed evidence. State the exact scope, backend and result when describing a proof.
