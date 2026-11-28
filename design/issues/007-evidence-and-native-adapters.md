# ISSUE-007: Comparable verification evidence across languages

A specification must not look satisfied when its implementation check was
skipped, a sibling case failed, or only an independently written model passed.
Keep one requirement ID across backends and admit evidence from real execution
in each native runner. Avoid coupling project tests to a portable AST or test
runner. Publish diagnostics as data so CI can distinguish missing, inconclusive
and failed checks.

Apply that same contract to spec-test itself: generate linked receipt
combinations and run the real Python verifier. The scoped verification gate
must have passing property evidence for its own receipt reconciliation, not
an independently written model of the same rule.

Human judgments belong in a separate review record keyed to the tested change
and the exported review inputs. An offline handoff is useful without granting
a tool or an AI the power to approve those judgments as automated evidence.
