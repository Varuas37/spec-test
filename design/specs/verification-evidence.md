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
