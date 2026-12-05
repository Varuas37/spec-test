# Record Kani proofs of Rust code

## User intent

Prove small, pure Rust functions (a functional core) with Kani in any project,
not only the bundled pilot, and record each proof as `implementation-proof`
evidence. A harness that Kani reports as successful but that never reached the
cases it was written for must not count.

## Requirements

- **KANI-001**: A harness whose name is `proof_<prefix>_<number>`, optionally followed by `_<scenario_words>`, proves rule `PREFIX-number` for that scenario. Other harnesses are ignored; a run with no such harness is refused.
  Required scenarios: harness-name
- **KANI-002**: A harness passes only when Kani completed, the harness succeeded, it has at least one `kani::cover!` of its own and every one was satisfied, its own assertions were reachable and it asserts something. Only a failing check (a counterexample) is `failed`; an unreached cover, an unfinished run, or a harness Kani could not decide (undetermined, solver error) is `unknown`.
  Required scenarios: vacuous-harness, counterexample, inconclusive
- **KANI-003**: `spec-test receipt kani` runs `cargo kani` itself with a fresh report path, passes extra arguments through, and refuses a report whose timestamp is outside that run. A non-zero exit that no failing harness explains turns its passes into `unknown`.
  Required scenarios: real-kani

## Plan

- [ ] `name-convention` Decode the rule from the harness name.
- [ ] `judge-harness` Judge each harness from Kani's JSON export.
- [ ] `cli` Add `spec-test receipt kani --root DIR -o FILE [-- cargo kani args]`.

## Adversarial review

Kani reports `VERIFICATION:- SUCCESSFUL` for a harness whose `kani::assume`
excludes every input: its assertions become unreachable, and so does its cover.
Requiring a satisfied cover per harness and reachable harness assertions closes
that gap. Unreachable checks in library code (a panic branch the inputs never
take) are expected and do not block. A Kani proof is bounded by the harness's
inputs and unwinding: write the rule for that domain.

## Verification

[Kani receipt tests](../../../tests/test_kani_receipt.py) judge a real Kani
0.68.0 export with one sound and one vacuous harness, and, where `cargo kani`
is installed, run it end to end.
