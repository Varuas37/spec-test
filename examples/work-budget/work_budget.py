"""Allocate a shared integer work budget in request order."""

import argparse
import json
from collections.abc import Iterable

from spec_test import ContractError, contract, provable


@provable(spec="BUDGET-003")
@contract(
    spec="BUDGET-003",
    requires=[
        lambda requested, remaining: requested >= 0,
        lambda requested, remaining: remaining >= 0,
    ],
    ensures=[lambda result: result >= 0],
)
def allocate(requested: int, remaining: int) -> int:
    """Grant one job the smaller of its request and the available units."""
    if requested <= remaining:
        return requested
    return remaining


def plan_work(available: int, requests: Iterable[int]) -> tuple[list[int], int]:
    """Return an allocation for each request and the unspent work units."""
    if available < 0:
        raise ValueError("available work units must be nonnegative")

    remaining = available
    allocations = []
    for requested in requests:
        granted = allocate(requested, remaining)
        allocations.append(granted)
        remaining -= granted
    return allocations, remaining


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("available", type=int, help="total work units")
    parser.add_argument("requests", type=int, nargs="*", help="work units requested by each job")
    args = parser.parse_args()
    try:
        allocations, remaining = plan_work(args.available, args.requests)
    except (ContractError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({"allocations": allocations, "remaining": remaining}))


if __name__ == "__main__":
    main()
