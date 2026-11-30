---
name: spec-workflow
description: Guide a feature from its user's intent through adversarial review, implementation and verification.
---

# Deliver a feature

Start with the user's domain name for the behavior. Use the existing feature that owns it, or create `design/features/<bounded-context>/<feature>.md`. Keep the request, named rules, implementation plan, review decisions and unresolved product questions together. Follow links to existing specs, issues and ADRs when they already own part of the design.

1. Use `spec-feature` to write the intent, permitted outcomes and required scenarios. Check which existing component makes each decision. Use the shared Nessa `spec-test` skill for the plan and its independent adversarial review through `spec-review`. Incorporate the counterexamples into the same feature. Ask the user about a remaining choice when plausible outcomes differ.
2. Use `spec-implement` to implement the reviewed rule through the normal application entry point. Link native checks to the rule and, where specified, to each scenario. Give clocks, network, persistence and scheduling a controlled interface where they affect this rule. Exercise the relevant real boundary as well.
3. Use `spec-verify` to reconcile actual results with the feature's obligations. Give the independent code reviewer the same user intent, accepted counterexamples, changed code, revision and results. Record the disposition in the existing review.
4. To browse the plan in Nessa Docs, run `spec-test docs export` in the project and open the project in Nessa Docs. Edit the owning feature when the intent or plan changes, then export again.

## Native commands

Run `spec-test plan --root .` to discover native checks. For a monorepo or custom commands, review a version 1 `spec-test.toml` with explicit `id`, `language`, `cwd` and `argv` entries. `spec-test plan --write-config` writes the detected configuration. Use `spec-test run-checks --trust-repo` only with authorization to execute the checkout. Use `spec-test verify` for rule evidence.
