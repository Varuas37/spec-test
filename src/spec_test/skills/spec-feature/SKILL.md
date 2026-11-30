---
name: spec-feature
description: Author a feature, its user intent, domain rules and reviewable plan.
---

# Write the feature

Choose the bounded context whose vocabulary the user is using. Open the feature in `design/features/<bounded-context>/<feature>.md`. A rule may span services. Name an aggregate when it explains which facts must change together.

- **User intent.** Capture the outcome, constraints, source, examples and corrections in a cohesive paragraph. Identify a suggested implementation and any assumptions. Look for answers in existing agreements, specs, code and real infrastructure. Use a concrete example to ask the user when the evidence permits materially different outcomes.
- **Requirements.** Give each independently checkable rule one stable ID and one definition. Describe the preconditions and allowed observations over time. Keep existing IDs during a migration and leave a relative link at the old path. Link existing ADRs, rules and issue briefs where relevant.
- **Plan.** Identify the owner of each decision before adding a class or abstraction. Show which histories are hard to reproduce and where controlling a clock, delivery, failure or interruption would make one observable. Include an acceptance case to catch an implementation that rejects every valid operation.
  For a task that should appear in the reader’s Work view, add a Markdown checklist item under `## Plan`, such as ``- [ ] `check-reopened-order` Read the price on a confirmed order``. Keep that task ID when renaming the task.
- **Adversarial review.** Use the installed Nessa `spec-test` skill and the `spec-review` handoff. Record the counterexample, accepted response or user decision in the feature.

Use the repository's existing prefix. A definition and its required scenarios look like this:

```markdown
- **ORDER-001**: A confirmed order retains its agreed price when a customer opens it again.
  Required scenarios: open-after-confirmation, open-after-price-change
```

A scenario name identifies a domain obligation and is stable across language adapters. One rule can require several scenarios. Link a test to its scenario with `@spec("ORDER-001", "Reopen a confirmed order", scenario="open-after-price-change")`. Select evidence appropriate to the claim, such as a test, generated property, bounded model or implementation proof. A plan-review decision is recorded as a decision.

Legacy projects can keep authoritative rules in `design/specs/` and context in `design/issues/`. Refer to those rules by ID in new feature prose. Define a rule at the new path only when its earlier definition has moved.
