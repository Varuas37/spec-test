# Record model checks as model-proof evidence

## User intent

A design-level rule is checked in a model (TLA+ with TLC through Nessa Docs)
before code is written. Bind the rule to the model invariant that states it,
and record the checker's result as `model-proof` evidence, so a rule whose
model was never run, never checked that invariant, or would pass even with the
guard removed cannot count as verified.

## Requirements

- **MODEL-001**: Any requirement may declare `Model rules: document#Invariant, ...` on a line after it, and a `[model]` requirement may also declare `Required scenarios:`. The bindings must be distinct and well formed; a declaration that follows no requirement, or one repeated on the same requirement, is refused.
  Required scenarios: declare-bindings, refuse-stray, declare-both
- **MODEL-002**: `spec-test receipt model REPORT` records one `model-proof` check per binding. It passes only when the unmodified model passed, the invariant was among the rules it held, and a negative control that expected that invariant actually broke it. A broken baseline is `failed`; anything else is `unknown`. `verify` requires a passing check named after every binding, so a receipt that lacks one leaves the rule incomplete.
  Required scenarios: held-and-caught, no-control, broken-baseline
- **MODEL-003**: A requirement that names model rules and required scenarios has two parts, and it passes only when both pass. `model-proof` evidence counts only toward the model rules. Code evidence counts only toward the scenarios: on a `[model]` requirement that is `test` or `property` evidence, and on any other requirement it is the requirement's own kind. A `[model]` requirement without model rules still needs passing `model-proof` evidence of its own. A failure in either part fails the requirement. Code evidence that is not passed holds back a `[model]` requirement only when it names scenarios.
  Required scenarios: both-parts-pass, model-part-alone-is-not-enough, scenarios-alone-are-not-enough, failure-in-either-part-fails

## Plan

- [ ] `collect-bindings` Parse `Model rules:` next to `Required scenarios:`.
- [ ] `two-parts` Reconcile the model part and the scenario part of one requirement separately.
- [ ] `judge-binding` Judge each binding from the report's `baselines` and `results`.
- [ ] `cli` Add `spec-test receipt model REPORT --output FILE [--revision SHA]`.

## Adversarial review

A model can pass because it checks nothing: an invariant that is not in the
config, or one whose guard the spec never exercises. Requiring the invariant in
`held` covers the first; requiring a control that names it and broke it covers
the second. A control that broke a different rule is not evidence for this one.
A model proof is not an implementation proof, so a `[model]` rule that also
names scenarios needs code evidence for each scenario as well. Authors did this
on one rule rather than pairing two: the rule ID, its `spec_` tests and its
model bindings stay together. Letting either kind of evidence satisfy the other
part would let a model pass hide a missing test, or a test hide a model that
never ran. The [exhaustive check](../../../tests/test_two_parts.py) states
the rule's promises (a failure anywhere fails, each part needs its own passing
evidence, nothing that did not pass stands beside a pass) and checks them over
about 98,000 small mixes of rule shape, evidence and revision; seven planted
mistakes in the verifier each break one of them. The report format is the Nessa Docs probe report
(`baselines[].document/state/held`, `results[].document/ok/state/expected/broke`).
The revision is what the caller passes: produce the report and the receipt in
the same CI job.

## Verification

[Model receipt tests](../../../tests/test_model_receipt.py).
