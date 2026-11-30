# Required case removed before collection

In a scratch copy of the working feature, remove the entire `test_empty_queue` function and decorator. Run `spec-test verify --require-features --proofs --proof-module work_budget`. All 4 submitted checks passed. The command exited 2.

| BUDGET-001 | Serve integer requests in input order, giving a partly funded job only the remaining units and later jobs zero once the budget is exhausted. | UNKNOWN | `request-order test (pytest): passed — Incomplete: required scenario 'empty-queue' has no test evidence` |
