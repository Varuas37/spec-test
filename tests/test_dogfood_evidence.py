"""Spec-test checks the evidence contract of its own Python implementation."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from spec_test import SpecStatus, SpecVerifier, property_test
from spec_test.evidence import Evidence

st = pytest.importorskip("hypothesis.strategies", reason="Hypothesis extra not installed")


@property_test(
    "EVID-012",
    "The real verifier cannot turn wrong-kind, inconclusive or failed evidence green",
    strategies={
        "alternatives": st.permutations(("test", "property", "model-proof")),
        "inconclusive": st.sampled_from(("unknown", "skipped")),
        "failing_kind": st.sampled_from(("implementation-proof", "test", "property", "model-proof")),
        "reverse": st.booleans(),
    },
    settings={"max_examples": 35, "derandomize": True, "deadline": None},
)
def test_reconciliation_requires_the_declared_evidence_kind(
    alternatives, inconclusive, failing_kind, reverse
):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        requirements = root / "requirements.md"
        requirements.write_text(
            "- **BOUND-001** [provable]: An implementation proof is required.\n",
            encoding="utf-8",
        )
        verifier = SpecVerifier(specs_dir=root, tests_dir=root / "unused-tests")

        def check(kind, name, status):
            return Evidence("BOUND-001", kind, "property-input", name, status)

        def verdict(receipts):
            ordered = tuple(reversed(receipts)) if reverse else receipts
            report = verifier.verify(evidence=ordered)
            result, = report.results
            assert result.spec.id == "BOUND-001"
            return result.status

        wrong_kind_passes = tuple(check(kind, f"pass-{kind}", "passed") for kind in alternatives)
        matching_pass = check("implementation-proof", "first-proof", "passed")
        matching_unfinished = check("implementation-proof", "other-proof", inconclusive)
        linked_failure = check(failing_kind, "linked-failure", "failed")

        assert verdict(wrong_kind_passes) is SpecStatus.PENDING
        assert verdict((*wrong_kind_passes, linked_failure)) is SpecStatus.FAILING
        with_proof = (*wrong_kind_passes, matching_pass)
        assert verdict(with_proof) is SpecStatus.PASSING
        assert verdict((*with_proof, matching_unfinished)) is SpecStatus.UNKNOWN
        assert verdict((*with_proof, matching_unfinished, linked_failure)) is SpecStatus.FAILING
