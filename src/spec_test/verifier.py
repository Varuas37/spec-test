"""Reconcile actual runner evidence with written specifications."""

from pathlib import Path
from typing import Optional

from rich.console import Console

from .collector import collect_specs
from .evidence import Evidence, ancestor_ages, clean_revision, require_unique
from .runner import discover_spec_test_groups, run_test_receipts
from .types import SpecRequirement, SpecResult, SpecStatus, VerificationReport, VerificationType


class SpecVerifier:
    """Verify each requirement using its declared kind of evidence."""

    def __init__(
        self,
        specs_dir: str | Path | None = None,
        tests_dir: str | Path = "tests",
        project_root: Optional[Path] = None,
    ):
        self.specs_dir = specs_dir
        self.project_root = project_root or Path(".")
        self.tests_dir = self.project_root / tests_dir
        # Older library callers used a top-level specs/ directory.
        if specs_dir is None and not (self.project_root / "design").exists() and (self.project_root / "specs").is_dir():
            self.specs_dir = Path("specs")
        self.console = Console()

    def verify(
        self,
        verbose: bool = False,
        evidence: tuple[Evidence, ...] = (),
        *,
        parse_errors: list[str] | None = None,
        evidence_max_age: float | None = None,
    ) -> VerificationReport:
        specs = collect_specs(
            self.specs_dir, project_root=self.project_root, parse_errors=parse_errors
        )
        if not specs:
            self.console.print("[yellow]No specifications found[/yellow]")
        return self._verify(specs, evidence, evidence_max_age)

    def _verify(self, specs: list[SpecRequirement], evidence: tuple[Evidence, ...], evidence_max_age: float | None = None):
        groups = discover_spec_test_groups(self.tests_dir)
        eligible = {
            spec.id
            for spec in specs
            if spec.verification_type not in {VerificationType.SKIP, VerificationType.MANUAL}
        }
        tests = [test for spec_id in sorted(eligible) for test in groups.get(spec_id, [])]
        files = {spec.source_file for spec in specs} | {test.test_file for test in tests}
        needs_revision = tests or (evidence and any(spec.required_scenarios or spec.model_rules for spec in specs))
        revision = clean_revision(files) if needs_revision else None
        observed_links: dict[str, set[tuple]] = {}
        outcomes = run_test_receipts([test.test_path for test in tests], observed_links=observed_links)
        if tests and revision is not None and clean_revision(files) != revision:
            revision = None
        checks = list(evidence)
        imported_keys = {check.key for check in evidence}
        for test in tests:
            status, details = outcomes[test.test_path]
            link = (test.spec_id, test.evidence_kind, test.scenario)
            if link not in observed_links.get(test.test_path, set()):
                status = "unknown"
                details = f"The collected pytest item did not confirm the expected spec link: {test.test_path}"
            checks.append(Evidence(
                test.spec_id, test.evidence_kind, "pytest", test.test_path, status, details,
                scenario=test.scenario, source_revision=revision,
            ))
        require_unique(checks)
        ancestors = {}
        if revision is not None and evidence_max_age is not None:
            pinned = {check.source_revision for check in evidence if check.source_revision}
            ancestors = ancestor_ages(self.project_root, revision, pinned, evidence_max_age)
        by_id: dict[str, list[Evidence]] = {}
        for check in checks:
            by_id.setdefault(check.spec_id, []).append(check)

        results = []
        for spec in specs:
            all_checks = by_id.get(spec.id, [])
            status, reason = reconcile_rule(spec, all_checks, imported_keys, revision, ancestors)
            test = next(iter(groups.get(spec.id, [])), None)
            results.append(SpecResult(spec, status, test, reason, all_checks))
        return VerificationReport(results=results, evidence=checks)

    def verify_single(self, spec_id: str) -> Optional[SpecResult]:
        specs = [s for s in collect_specs(self.specs_dir, project_root=self.project_root) if s.id == spec_id]
        results = self._verify(specs, ()).results
        return results[0] if results else None


def reconcile_rule(spec, all_checks, imported_keys, revision, ancestors=None):
    """Evaluate a single rule against the supplied observations."""
    ancestors = ancestors or {}

    def rank(check):
        if check.key not in imported_keys:
            return (2, 0)
        if revision and check.source_revision == revision:
            return (2, 0)
        if revision and check.source_revision in ancestors:
            return (1, -ancestors[check.source_revision])
        return None

    kind = spec.verification_type
    model = VerificationType.MODEL.value
    code_kinds = {VerificationType.TEST.value, VerificationType.PROPERTY.value} if kind == VerificationType.MODEL else {kind.value}
    slots = [
        (f"required scenario '{name}'", " or ".join(sorted(code_kinds)),
         [c for c in all_checks if c.kind in code_kinds and c.scenario == name])
        for name in spec.required_scenarios
    ] + [
        (f"model rule '{binding}'", model, [c for c in all_checks if c.kind == model and c.name == binding])
        for binding in spec.model_rules
    ]
    missing, ignored = [], set()
    for label, wanted, slot in slots:
        counted = [(rank(check), check) for check in slot if rank(check) is not None]
        if not slot:
            missing.append(f"{label} has no {wanted} evidence")
        elif not counted:
            missing.append(f"{label} has no evidence for the current clean revision")
        else:
            newest = max(order for order, _ in counted)
            ignored |= {check.key for check in slot} - {check.key for order, check in counted if order == newest}
    considered = [c for c in all_checks if c.key not in ignored]
    accepted = set(code_kinds) | ({model} if spec.model_rules or kind == VerificationType.MODEL else set())
    whole = []
    if kind != VerificationType.MODEL and not spec.required_scenarios:
        whole.append(kind.value)
    if kind == VerificationType.MODEL and not spec.model_rules:
        whole.append(model)
    absent = [wanted for wanted in whole if not any(c.kind == wanted for c in considered)]
    gaps = "; ".join(missing)
    if kind == VerificationType.SKIP:
        status, reason = SpecStatus.SKIPPED, "Explicitly deferred"
    elif kind == VerificationType.MANUAL:
        status, reason = SpecStatus.SKIPPED, "Human verification required"
    elif any(c.status == "failed" for c in considered):
        status, reason = SpecStatus.FAILING, "Linked verification failed"
        if gaps:
            reason += f"; {gaps}"
    elif missing:
        status, reason = SpecStatus.UNKNOWN, f"Incomplete: {gaps}"
    elif absent:
        status, reason = SpecStatus.PENDING, f"No {' or '.join(absent)} evidence"
    elif any(c.status != "passed" for c in considered if c.kind in accepted):
        status, reason = SpecStatus.UNKNOWN, "Required evidence was skipped or inconclusive"
    else:
        status, reason = SpecStatus.PASSING, None
    return status, reason
