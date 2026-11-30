# Work-budget allocation

## User intent

Distribute a fixed work budget among jobs in the order they arrive. A job can
receive part of its request. A caller needs to see what each job received and
what remains. The same starting budget and request sequence yield the same plan.

## Plan

- [ ] `grant-units` Grant units from the remaining budget.
- [ ] `check-prefixes` Check funding order for every prefix, including exhaustion.
- [ ] `reject-negative-input` Reject a negative starting budget or request.

## Adversarial review

A planner can spend the correct total on the wrong jobs. For a budget of 7
and requests of 3, 8, 2, the grants must be 3, 4, 0. The prefix property in
BUDGET-002 and the request-order scenario in BUDGET-001 check this directly.
The implementation proof for BUDGET-003 covers the sign of a single grant.
[Recorded example runs](../../../verification/baseline.json) show the evidence
collected from the original implementation.

## Related Issue
- [Allocate a batch work budget](../../issues/work-budget.md)

## Requirements

- **BUDGET-001**: Serve integer requests in input order, giving a partly funded job only the remaining units and later jobs zero once the budget is exhausted.
  Required scenarios: request-order, empty-queue
- **BUDGET-002** [property]: For nonnegative integer inputs, units granted through each prefix equal the smaller of the available budget and total requests through that prefix; unspent units equal the original budget minus all grants.
- **BUDGET-003** [provable]: A single grant is nonnegative when its requested and remaining units are nonnegative integers.
- **BUDGET-004**: Reject negative starting budgets and negative requests rather than treating them as additional available units.

## Source

[`allocate` and `plan_work`](../../../work_budget.py) implement the requirements;
the [linked checks](../../../tests/test_work_budget.py) execute the planner.
`allocate` carries the proof and its runtime contract.
