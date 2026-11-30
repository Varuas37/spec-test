# Verification evidence

## Related Issue
- [ISSUE-007: Comparable verification evidence](../issues/007-evidence-and-native-adapters.md)

- **EVID-005**: Exporting manual and AI-assisted review inputs does not count as verified behavior.
- **EVID-006**: A linked Hypothesis property runs via pytest and is receipted as property evidence, not proof.
- **EVID-007**: A requirement ID with an alphanumeric prefix (for example, Z3) is discoverable and can receive evidence.
- **EVID-008**: A function requirement is inconclusive when one of its collected parameter cases was deselected or did not run.
- **EVID-009**: An explicit selection of one parametrized case has its own outcome, independent of siblings.

- **EVID-010**: The offline review packet supplies a reproducible input digest; neither an edited packet nor a manual approval receipt satisfies automated verification.
- **EVID-011**: A reviewed deferral identifies a missing requirement without changing its reported status. New requirements without evidence, linked failures, and inconclusive required evidence remain blocking.
- **EVID-012** [property]: For an implementation-proof requirement, passing tests, properties, and models cannot substitute for a passed implementation-proof receipt. Skipped or unknown matching evidence is inconclusive, and any linked failure blocks regardless of receipt order.

EVID-012 links the real [Python verifier](../../src/spec_test/verifier.py)
to the [reconciliation property](../../tests/test_dogfood_evidence.py).
Run `uv run --locked --extra all spec-test check EVID-012` to verify it.
The generated receipts are test inputs, not solver runs; the resulting
evidence is a property check of the Python reconciliation behavior.

## Named scenarios and source revisions

Write `Required scenarios: first-request, retry-after-restart` immediately
after the owning rule. Blank lines are allowed. A local Python test names its
scenario with `@spec("INV-001", "Retry an accepted delivery", scenario="retry-after-restart")`.
A property test accepts the same keyword. Each named scenario needs a result of the
rule's declared evidence kind. The verifier compares the collected pytest item
with its expected rule, kind and scenario. A passing sibling cannot discharge a
missing scenario. The report identifies each missing scenario, and shows linked
failures even when a different check succeeds.

A trusted native runner can add `scenario` on a v1 check and a full Git
`source_revision` on the receipt or check. Imported results can satisfy named
scenarios when that revision matches the reviewed clean checkout. Write run
output outside the checkout or to a deliberately ignored evidence directory.
Tracked staged or unstaged changes and nonignored untracked files make the
checkout ineligible for this match. Older rules without named scenarios keep
their existing receipt behavior. Local pytest runs also work outside Git and
can exercise a dirty tree directly. `--evidence-output` writes the observed
checks, including their source revision when known. `--output` writes the
reconciled report, including scenario obligations for which no check ran.

The Git ID identifies the tracked sources. Ignored files, mutable external
services, installed dependencies and the behavior of a clock can affect the
outcome at the same Git revision. The trusted runner owns these assumptions.
For a rule that depends on them, record the inputs, schedule, configuration
or fixture alongside the observation, or perform a fresh check against the
environment under review. The receipt is a record from that runner, and its
source revision alone cannot establish environmental isolation.
