"""Exercise required scenarios at both the pytest and native receipt boundaries."""

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from spec_test import spec
from spec_test.cli import app
from spec_test.collector import collect_specs, parse_spec_text
from spec_test.evidence import load_evidence
from spec_test.types import SpecStatus
from spec_test.verifier import SpecVerifier


def project(root):
    feature = root / "design/features/orders/confirm.md"
    feature.parent.mkdir(parents=True)
    feature.write_text(
        "- **ORDER-001**: Confirm a request once.\n"
        "  Required scenarios: first-request, repeated-request\n"
    )
    return feature


def test_domain_rule_has_one_authority_and_explicit_search_stays_scoped(tmp_path):
    feature = project(tmp_path)
    specs = tmp_path / "design/specs"
    specs.mkdir()
    (specs / "other.md").write_text("- **OTHER-001**: An older rule.\n")
    assert [rule.id for rule in collect_specs(specs)] == ["OTHER-001"]
    rules = collect_specs(project_root=tmp_path)
    assert [rule.id for rule in rules] == ["ORDER-001", "OTHER-001"]
    assert rules[0].feature_owned and rules[0].required_scenarios == ("first-request", "repeated-request")
    (specs / "copy.md").write_text(feature.read_text())
    with pytest.raises(ValueError, match="Duplicate requirement ID: ORDER-001"):
        collect_specs(project_root=tmp_path)


@spec("FLOW-002", "A passing run identifies the omitted required scenario", scenario="missing-case")
def test_missing_case(tmp_path, monkeypatch):
    project(tmp_path)
    tests = tmp_path / "tests"
    tests.mkdir()
    first = (
        'from spec_test import spec\n'
        '@spec("ORDER-001", "First confirmation", scenario="first-request")\n'
        'def test_first(): assert True\n'
    )
    file = tests / "test_order.py"
    file.write_text(first)
    monkeypatch.chdir(tmp_path)
    invoke = CliRunner().invoke
    result = invoke(app, ["verify", "--require-features", "--output", "report.md", "--evidence-output", "checks.json"])
    assert result.exit_code == 2, result.output
    assert "required scenario 'repeated-request'" in result.output
    assert "required scenario 'repeated-request'" in Path("report.md").read_text()
    check, = load_evidence(Path("checks.json"))
    assert (check.status, check.scenario) == ("passed", "first-request")

    second = '@spec("ORDER-001", "Retry confirmation", scenario="repeated-request")\ndef test_repeat(): '
    file.write_text(first + second + 'assert False, "duplicate confirmation"\n')
    report = SpecVerifier().verify()
    assert report.results[0].status is SpecStatus.FAILING
    assert "duplicate confirmation" in next(c.details for c in report.evidence if c.status == "failed")
    file.write_text(first + second + "assert True\n")
    assert invoke(app, ["verify"]).exit_code == 0
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k first")
    assert invoke(app, ["verify"]).exit_code == 2


def test_external_scenarios_require_same_clean_tree(tmp_path):
    root = tmp_path / "project"
    project(root)
    legacy = root / "design/specs"
    legacy.mkdir()
    (legacy / "other.md").write_text("- **OTHER-001**: Legacy rule.\n")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
    git("init", "--quiet")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    revision = git("rev-parse", "HEAD")
    rows = [dict(spec_id="ORDER-001", kind="test", runner="native", name=name, scenario=name, status="passed")
            for name in ("first-request", "repeated-request")]
    rows.append(dict(spec_id="OTHER-001", kind="test", runner="native", name="old", status="passed"))
    receipt = tmp_path / "receipt.json"

    def statuses(pin=None):
        doc = {"schema_version": 1, "checks": rows}
        if pin is not None:
            doc["source_revision"] = pin
        receipt.write_text(json.dumps(doc))
        verifier = SpecVerifier(tests_dir=root / "tests", project_root=root)
        return [r.status.value for r in verifier.verify(evidence=tuple(load_evidence(receipt))).results]

    assert statuses(revision) == ["passing", "passing"]
    assert statuses("f"*40) == statuses() == ["unknown", "passing"]
    source = root / "untracked-implementation.py"
    source.write_text("changed = True")
    assert statuses(revision) == ["unknown", "passing"]
    source.unlink()
    feature = root / "design/features/orders/confirm.md"
    feature.write_text(feature.read_text() + "Updated intent.\n")
    assert statuses(revision) == ["unknown", "passing"]
    git("add", ".")
    assert statuses(revision) == ["unknown", "passing"]
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "feature changed")
    assert statuses(revision) == ["unknown", "passing"]
    rows[1]["kind"] = "property"
    assert statuses(git("rev-parse", "HEAD")) == ["unknown", "passing"]


def test_invalid_and_fenced_scenario_declarations(tmp_path):
    file = tmp_path / "format.md"
    for names in ("x, x", "restart after retry", "", "retry,"):
        with pytest.raises(ValueError, match="required scenarios"):
            list(parse_spec_text(f"**RULE-001**: Named rule\n  Required scenarios: {names}", file))
    fenced = "~~~md\n**RULE-002**: Example only\n~~~\n"
    rule, = parse_spec_text(fenced + "**RULE-001**: Real\n  Required scenarios: retry", file)
    assert rule.required_scenarios == ("retry",)
    rule, = parse_spec_text("**RULE-001**: Real\n\n  Required scenarios: retry", file)
    assert rule.required_scenarios == ("retry",)
    for text, line in [
        ("Required scenarios: retry", 1),
        ("**RULE-001**: Real\n  Required scenarios: retry\n  Required scenarios: reboot", 3),
        ("**RULE-001**: Real\nUnrelated heading\n  Required scenarios: retry", 3),
    ]:
        with pytest.raises(ValueError, match=rf"format.md:{line}: duplicate or orphan"):
            list(parse_spec_text(text, file))


def test_shadowed_declaration_cannot_borrow_a_passing_pytest_item(tmp_path, monkeypatch):
    feature = project(tmp_path)
    feature.write_text("**ORDER-001**: Deduplicate retries.\n  Required scenarios: retry")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_order.py").write_text(
        'from spec_test import spec\n'
        '@spec("ORDER-001", "Deduplicate retries", scenario="retry")\n'
        'def test_receipt(): assert False\n'
        'def test_receipt(): assert True\n'
    )
    monkeypatch.chdir(tmp_path)
    run = CliRunner().invoke(app, ["verify", "--evidence-output", "checks.json"])
    assert run.exit_code == 2, run.output
    check, = load_evidence(Path("checks.json"))
    assert check.status == "unknown" and "did not confirm" in check.details
