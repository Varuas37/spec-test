"""Predeclared impact oracles for three independent changes in real Git history."""
import json
import subprocess

import pytest

from typer.testing import CliRunner

from spec_test import spec
from spec_test.cli import app
from spec_test.impact import explain_impact

RULE = "INV-001"
SCENARIOS = ["first-delivery", "retry-after-restart"]
WRITER = "receipts.py::record"
READER = "stock.py::quantity"
STATE = "state:accepted-receipts"
WRITER_PATH = [WRITER, STATE, READER, RULE]
REMOVED_PATH = [STATE, READER, RULE]
GRAPH = f'''[depends_on]
"{RULE}" = ["{READER}"]
"{READER}" = ["{STATE}"]
"{STATE}" = ["{WRITER}", "config/retention.toml"]
'''


def git(root, *args):
    return subprocess.run(
        ["git", "-c", "user.name=Spec test", "-c", "user.email=spec@example.org",
         "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True, text=True,
    ).stdout.strip()


def commit(root, msg):
    git(root, "add", ".")
    git(root, "commit", "-qm", msg)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def project(tmp_path):
    git(tmp_path, "init", "-q")
    root = tmp_path / "receiving"
    feature = root / "design/features/inventory/receiving.md"
    feature.parent.mkdir(parents=True)
    feature.write_text(f"- **{RULE}**: Count every accepted delivery once.\n"
                       f"  Required scenarios: {', '.join(SCENARIOS)}\n")
    (root / "design/impact.toml").write_text(GRAPH)
    (root / "receipts.py").write_text("def record(qty):\n    return qty\n")
    (root / "stock.py").write_text("def quantity(receipts):\n    return sum(receipts)\n")
    (root / "config").mkdir()
    (root / "config/retention.toml").write_text("days = 30\n")
    return root, commit(root, "known receiving contract")


def test_changed_writer_reaches_unchanged_consumer_and_all_scenarios(project):
    root, base = project
    (root / "receipts.py").write_text("def record(qty):\n    return qty * 2\n")
    head = commit(root, "double the recorded contribution")
    report = explain_impact(root, base, head)
    [rule] = report["affected_rules"]
    assert rule["rule_id"] == RULE
    assert rule["required_scenarios"] == SCENARIOS
    assert rule["paths"] == [{"revision": s, "path": WRITER_PATH} for s in ["base", "head"]]
    assert report["changed_files"] == ["receipts.py"]
    assert report["verification_scope"] == "full-suite"


@spec("FLOW-003", "Removing a dependency retains its old consumer path", scenario="removed-edge")
def test_removed_edge_survives_only_in_old_graph(project):
    root, base = project
    (root / "design/impact.toml").write_text(GRAPH.replace(f'["{STATE}"]', "[]"))
    head = commit(root, "remove subscription")
    # A dirty checkout restores the declaration. Neither endpoint may read it.
    (root / "design/impact.toml").write_text(GRAPH)
    (root / "design/features/inventory/receiving.md").write_text("uncommitted replacement\n")
    report = explain_impact(root, base, head)
    [rule] = report["affected_rules"]
    assert rule["rule_id"] == RULE
    assert rule["required_scenarios"] == SCENARIOS
    assert rule["paths"] == [{"revision": "base", "path": REMOVED_PATH}]
    assert report["verification_scope"] == "full-suite"


def test_unknown_infrastructure_widens_even_with_no_known_rule(project):
    root, base = project
    (root / "broker.yml").write_text("retention: 5m\n")
    (root.parent / "other-project.txt").write_text("outside the project\n")
    head = commit(root, "configure unmanaged broker")
    report = explain_impact(root, base, head)
    assert report["coverage_gaps"] == ["head: no declared path from broker.yml to a rule"]
    assert report["affected_rules"] == []
    assert report["changed_files"] == ["broker.yml"]
    assert report["verification_scope"] == "full-suite"


def test_known_retention_file_explains_contract(project):
    root, base = project
    (root / "config/retention.toml").write_text("days = 0\n")
    report = explain_impact(root, base, commit(root, "expire receipts immediately"))
    [rule] = report["affected_rules"]
    assert rule["required_scenarios"] == SCENARIOS
    assert rule["paths"][1] == {"revision": "head", "path": ["config/retention.toml", *REMOVED_PATH]}


@pytest.mark.parametrize("opaque", ["syntax-error", "symlink"])
def test_cli_retains_available_writer_when_other_revision_is_opaque(project, opaque):
    root, valid = project
    writer = root / "receipts.py"
    if opaque == "syntax-error":
        writer.write_text("def record(:\n")
    else:
        writer.unlink()
        writer.symlink_to("stock.py")
    broken = commit(root, "replace the readable writer")
    for base, head, readable, unknown in [
        (valid, broken, "base", "head"), (broken, valid, "head", "base"),
    ]:
        invocation = CliRunner().invoke(app, ["impact", base, head, "--root", str(root)])
        assert invocation.exit_code == 0, invocation.output
        report = json.loads(invocation.output)
        [rule] = report["affected_rules"]
        assert rule["paths"] == [{"revision": readable, "path": WRITER_PATH}]
        assert rule["required_scenarios"] == SCENARIOS
        assert any(gap.startswith(unknown + ":") and "entity coverage unknown" in gap
                   for gap in report["coverage_gaps"])
        assert report["verification_scope"] == "full-suite"
