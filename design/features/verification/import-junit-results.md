# Import JUnit results as evidence

## User intent

A Rust, TypeScript or browser test suite already reports its results as JUnit
XML (cargo-nextest, Vitest, Playwright). Turn the cases that name a rule into a
version-1 receipt, so `spec-test verify` can reconcile them without a
language-specific adapter or an attribute crate in the project under test.

## Requirements

- **JUNIT-001**: A test case names a rule with a `[ID|kind|scenario]` tag anywhere in its name, or with a final path segment `spec_<prefix>_<number>` (test) or `prop_<prefix>_<number>` (property), optionally followed by `_<scenario_words>`. Each tagged case becomes one check named by its class and case name; untagged cases are ignored, and a name with two tags is refused.
  Required scenarios: bracket-tag, rust-name
- **JUNIT-002**: A failure or error is `failed`, a skip or a disabled case is `skipped`, a pass that needed a retry or sits in a suite (or an enclosing suite) whose own `<error>` or `<failure>` element reports a problem is `unknown`, and only a clean pass is `passed`. The same test reported more than once (one Playwright test in several browsers) is one check with its worst outcome. A report with no tagged case or a malformed report is refused rather than written.
  Required scenarios: retry-is-not-a-pass, empty-report

## Plan

- [ ] `parse-tags` Read both tag forms from the case name.
- [ ] `map-outcomes` Map JUnit outcome elements to receipt statuses.
- [ ] `cli` Add `spec-test receipt junit REPORT... --runner NAME --output FILE [--revision SHA]`.

## Adversarial review

A Rust function cannot carry brackets, so the snake-case form must decode to
the same ID and scenario the feature declares: `spec_gate_001_two_owners`
is `GATE-001`, scenario `two-owners`. Rust's `non_snake_case` lint
refuses a double underscore, so one underscore separates the number from the
scenario; that is unambiguous because the number is digits and a scenario
starts with a letter. A runner that retries flaky tests reports
the final pass; counting it would let a flaky check satisfy a rule, so it is
`unknown`. An empty or untagged report must never be green. The importer does
not know which commit ran, so the revision is only what the caller passes.

## Verification

[Importer tests](../../../tests/test_junit.py) cover both tag forms, every
outcome, a doubled tag, duplicate names and an empty report, and run the
command end to end into `spec-test verify`.
