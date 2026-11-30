# Run tests directly linked to changed files

## User intent

Given a Git diff, execute only the tests named by the supplied source trace for the changed files. Show the file, rule and exact selected test. Identify every changed path with no mapping. The first slice follows direct links only.

## Requirements

- **DIRECT-001**: A changed implementation file selects the verifying symbols for its rules in its language. A changed verifier file selects the verifying symbols in that file. A test selected by several files executes once.
  Required scenarios: direct-execution
- **DIRECT-002**: Failures propagate, and absent links, tests that never ran, or unsupported targets leave the run incomplete.
  Required scenarios: unmapped-change

## Plan

Read the net change from the specified Git base to the working tree and include untracked, non-ignored paths. Use the existing v1 trace join. Run exact native targets behind the existing repository trust switch. Report mixed diffs as incomplete after running their mapped tests.

## Adversarial review

An implementation file and a verifier can share a path. Include both reasons. A renamed file can leave only one side mapped. Report the other path. A skipped test, a similar test name or an old receipt must never qualify a missing target. Check this with a linked test and an unlinked failing sentinel in the same file. V1 is a supplied source index with no revision or completeness attestation. A successful run describes the exact executed tests within that index.

## Verification

The end-to-end command tests change a tracked implementation and use side effects to record which test bodies execute. The pytest case exercises both parameterizations while an unrelated, failing test shares the file. The TypeScript case generates the trace with the repository scanner and gives an unrelated Vitest test the same title as the selected test. In both projects the linked failure propagates to the command. Mixed diffs report the unmapped path and exit incomplete.

The independent reviewer found two ways an unrelated pytest test could run. Project addopts can introduce extra items, and a stale index can contradict the rule declared by the collected function. Direct execution now filters the native collection to the requested symbols and checks explicit runtime rule bindings before execution. Untagged pytest functions use the supplied trace association. [Command regressions](../../../tests/test_direct.py)
