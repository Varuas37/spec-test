# Work-budget example

Each job asks for an integer number of work units. The planner serves jobs
in input order, gives each job up to its request and the remaining budget, and
returns the unspent units. For capacity 7 and requests of 3, 8, and 2, the
allocations are 3, 4, and 0.

From the repository root on macOS or Linux, install this checkout in a virtual
environment, then run the example and verify it:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[all]'
cd examples/work-budget

python -m work_budget 7 3 8 2
# {"allocations": [3, 4, 0], "remaining": 0}

evidence_dir=$(mktemp -d)
PYTHONPATH=. spec-test verify --require-issues --proofs --proof-module work_budget \
  --fail-on-unknown --evidence-output "$evidence_dir/budget.json"
cat "$evidence_dir/budget.json"
```

The [requirement file](design/features/planning/work-budget.md) links the [design
decision](design/issues/work-budget.md) and the actual code. The checks serve
different purposes:

| ID | What runs |
| --- | --- |
| `BUDGET-001` | A fixture checks how input order affects a partially funded job. |
| `BUDGET-002` | Hypothesis runs the actual planner and compares every funded prefix with its budget and total requests. |
| `BUDGET-003` | Z3 proves the actual `allocate` return is nonnegative for nonnegative integer inputs. It does not prove the whole batch planner. |
| `BUDGET-004` | Runtime tests check that the planner rejects negative budgets and requests. |

To see a real failure, try replacing `return requested` with `return 0` in
a disposable copy of `work_budget.py`. Rerun verification from that copy. The
example and property checks fail, even though the narrower nonnegativity proof
still holds.
