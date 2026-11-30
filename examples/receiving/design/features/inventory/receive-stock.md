# Receive stock from a supplier

## User intent

A receiving clerk can safely retry a delivery after an interruption. Each accepted receipt adds its own units to stock on hand and preserves contributions from other deliveries. In this example Receiving owns one item at one location. A receipt is identified by supplier and reference. It is retained for the life of the database, and a retry must repeat the original quantity.

## Requirements

- **INV-001**: Each accepted delivery contributes its received quantity to stock on hand exactly once, including after the service acknowledges the delivery and restarts.
  Required scenarios: first-acceptance, retry-after-another-delivery, overlapping-deliveries, retry-after-restart
- **INV-002**: Accept a new receipt when its supplier and reference are nonempty strings and its quantity is an integer from 1 through 1000. Reject an invalid identity without changing stock. A reused supplier and reference with a different quantity must be rejected without changing stock.
  Required scenarios: valid-receipt, conflicting-quantity, invalid-identity

## Plan

- [ ] `record-receipt` Use each accepted receipt as the durable record of its contribution. Commit the receipt before replying to the clerk.
- [ ] `check-stock` Exercise the Receiving process and its real SQLite file. Read the resulting stock through the public request interface.
- [ ] `replay-deliveries` Keep the ordered requests, responses, and process interruption with the verification evidence so another engineer can replay the interaction.

## Adversarial review

An implementation can acknowledge every retry and still restore a stale balance. Start with 10 units, accept R7 for 3, accept R8 for 2, kill the service after observing acceptance, reopen it on the same file, and retry R7. The read must return 15. Restoring R7's cached balance returns 13. Rejecting every delivery would also satisfy a rule scoped only to accepted deliveries, so INV-002 independently checks acceptance.

These histories exercise a killed service process on a running operating system. Power loss, filesystem damage, and multi-site coordination would require separate evidence.
