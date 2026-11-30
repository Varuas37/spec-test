# Execute checks for downstream domain rules

## User intent

A writer can break an unchanged reader. Follow declared dependencies from the Git diff to each affected rule, run all its scenario variants, and widen the run when the dependency map or test coverage is uncertain.

## Requirements

- **DOWN-001**: Changes to a shared writer execute every scenario on each reachable consumer rule. An observed consumer failure fails the run.
  Required scenarios: failing-consumer
- **DOWN-002**: An uncertain dependency or missing scenario broadens execution to the project's native suite. A missing required observation remains incomplete even if every executed test passes.
  Required scenarios: incomplete-map, missing-scenario

## Plan

- [x] `compare-trees` Reuse the impact walker for the base revision and current working tree, including untracked files and deleted edges.
- [x] `collect-scenarios` Select runtime pytest bindings for all affected rules. Preserve every matching item, including parameterizations.
- [x] `widen-run` Execute the configured project plan when the analysis or evidence cannot support a narrower run.

## Independent plan review

A known path from a writer to one rule cannot establish that a sibling path is covered. Require the project to identify files with a reviewed, complete downstream dependency map at both endpoints. Follow every declared input of each such changed file. Widen if reachable branches have no rule, if the map changes, or if runtime bindings leave a required scenario or test unaccounted for. A successful opaque native command cannot establish a missing rule observation. Check with a passing writer test, a deliberately failing unchanged consumer and an unrelated sentinel.

## Code review and verification

The independent code reviewer tried to make a passing sibling hide a skipped test,
a deleted rule, a removed required scenario, or a failing case hidden by pytest
options. Each attempt now has a runnable regression. A change to source during a
selective run also exercises the full-suite retry.

`tests/test_downstream.py` demonstrates a passing writer, two failing
parameterizations in an unchanged consumer, a passing affected variant, and an
unrelated test whose body stays out of the narrow run.
`tests/test_downstream_controls.py` exercises the review counterexamples.
`spec-test verify --require-features --specs design/features/verification`
reconciles the expected scenarios against the executed checks.

The public benchmark independently replays predictions on six seeded diffs. In
the reference run all ten expected failures were caught. Unassisted execution
ran 26 tests. Declared dependencies reduced execution to 22 tests across the
same six projects. [Benchmark results](https://github.com/nessalabs/distributed-systems-evals/blob/e6a2e8b/docs/spec-test-results.md)
