# Receiving a delivery

Start with ten units of one item. Receiving accepts deliveries from two suppliers and keeps each supplier's receipts in SQLite. Read the [feature brief](design/features/inventory/receive-stock.md) for the rule, its assumptions, and the adversarial review.

From this directory, with this checkout of spec-test installed and its environment active:

```sh
PYTHONPATH=. spec-test verify --evidence-output verification/checks.json
python replay.py --output verification/restart.json
python replay.py --service restore-balance --output verification/counterexample.json
python replay.py verification/counterexample.json
```

The last two commands exit 1. The deliberately broken service in the test fixtures accepts both deliveries, then restores the first delivery's old balance on retry. Its final stock is 13. The correct service reports 15. The generated receipt includes every request, expected and observed replies, the exact point where the process was killed, and digests of the source used. If participating files or the clean revision differ at the end of the replay, the runner reports an unknown result. A stable working-tree edit is identified by its digest. Replaying a receipt starts with a fresh database and the implementation currently in the checkout.

The active interruption is a process kill after the clerk has seen acceptance, followed by a fresh process opening the same SQLite file. The [history](tests/fixtures/retry-after-restart.json) fixes the delivery order. The concurrent-submission check sends the same receipt from two processes while the database writer lock is held, then releases both to complete.

To interact with the service directly:

```sh
python receiving.py /tmp/receiving-demo.sqlite
```

Enter one JSON request per line, for example `{"operation":"receive","supplier":"north","reference":"R7","quantity":3}` followed by `{"operation":"stock"}`. The service replies to each line after its transaction completes.

The [impact map](design/impact.toml) follows the accepted receipts written by `receive`, read by `stock`, and required by INV-001. Comparing commits with `spec-test impact` explains which scenarios need checking. Run the full verification command above while evaluating that explanation.
