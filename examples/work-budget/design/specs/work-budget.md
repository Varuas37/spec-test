# Work-budget allocation

## Related Issue
- [Allocate a batch work budget](../issues/work-budget.md)

## Requirements

- **BUDGET-001**: Serve integer requests in input order, giving a partly funded job only the remaining units and later jobs zero once the budget is exhausted.
- **BUDGET-002** [property]: For nonnegative integer inputs, units granted through each prefix equal the smaller of the available budget and total requests through that prefix; unspent units equal the original budget minus all grants.
- **BUDGET-003** [provable]: A single grant is nonnegative when its requested and remaining units are nonnegative integers.
- **BUDGET-004**: Reject negative starting budgets and negative requests rather than treating them as additional available units.

## Source

[`allocate` and `plan_work`](../../work_budget.py) implement the requirements;
the [linked checks](../../tests/test_work_budget.py) execute the planner.
`allocate` carries the proof and its runtime contract.
