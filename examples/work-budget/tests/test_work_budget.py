import pytest
from hypothesis import strategies as st

from spec_test import ContractError, property_test, spec
from work_budget import plan_work


@spec("BUDGET-001", "Earlier requests receive units before later requests", scenario="request-order")
def test_plan_work_in_request_order():
    assert plan_work(7, [3, 8, 2]) == ([3, 4, 0], 0)


@spec("BUDGET-001", "With no jobs the entire budget remains", scenario="empty-queue")
def test_empty_queue():
    assert plan_work(7, []) == ([], 7)


@property_test(
    "BUDGET-002",
    "Every funded prefix consumes no more than its requests or the shared budget",
    strategies={
        "available": st.integers(min_value=0),
        "requests": st.lists(st.integers(min_value=0), max_size=24),
    },
)
def test_funded_prefixes(available: int, requests: list[int]):
    allocations, remaining = plan_work(available, requests)
    assert len(allocations) == len(requests)
    requested_so_far = granted_so_far = 0
    for requested, granted in zip(requests, allocations, strict=True):
        requested_so_far += requested
        granted_so_far += granted
        assert granted_so_far == min(available, requested_so_far)
    assert remaining == available - granted_so_far


@spec("BUDGET-004", "The planner rejects negative budgets and requests")
def test_negative_budgets_and_requests():
    with pytest.raises(ValueError, match="nonnegative"):
        plan_work(-1, [])
    with pytest.raises(ContractError) as rejected:
        plan_work(7, [3, -1])
    assert rejected.value.condition_type == "requires"
