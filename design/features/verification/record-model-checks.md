# Record model checks as model-proof evidence

## User intent

A design-level rule is checked in a model (TLA+ with TLC through Nessa Docs)
before code is written. Bind the rule to the model invariant that states it,
and record the checker's result as `model-proof` evidence, so a rule whose
model was never run, never checked that invariant, or would pass even with the
guard removed cannot count as verified.

## Requirements

- **MODEL-001**: A `[model]` requirement may declare `Model rules: document#Invariant, ...` on a line after it. The bindings must be distinct, well formed and on a `[model]` requirement; a stray declaration, or one beside `Required scenarios` (a model checks rules, not scenarios), is refused.
  Required scenarios: declare-bindings, refuse-stray
- **MODEL-002**: `spec-test receipt model REPORT` records one `model-proof` check per binding. It passes only when the unmodified model passed, the invariant was among the rules it held, and a negative control that expected that invariant actually broke it. A broken baseline is `failed`; anything else is `unknown`. `verify` requires a passing check named after every binding, so a receipt that lacks one leaves the rule incomplete.
  Required scenarios: held-and-caught, no-control, broken-baseline

## Plan

- [ ] `collect-bindings` Parse `Model rules:` next to `Required scenarios:`.
- [ ] `judge-binding` Judge each binding from the report's `baselines` and `results`.
- [ ] `cli` Add `spec-test receipt model REPORT --output FILE [--revision SHA]`.

## Adversarial review

A model can pass because it checks nothing: an invariant that is not in the
config, or one whose guard the spec never exercises. Requiring the invariant in
`held` covers the first; requiring a control that names it and broke it covers
the second. A control that broke a different rule is not evidence for this one.
A model proof is not an implementation proof: pair the `[model]` rule with an
ordinary rule for the code. The report format is the Nessa Docs probe report
(`baselines[].document/state/held`, `results[].document/ok/state/expected/broke`).
The revision is what the caller passes: produce the report and the receipt in
the same CI job.

## Verification

[Model receipt tests](../../../tests/test_model_receipt.py).
