import json
import sys
import subprocess
from pathlib import Path

import pytest
from spec_test import spec
from tests.test_impact import git, commit


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "inventory"
    root.mkdir()
    git(root, "init", "-q")
    (root / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    feature = root / "design/features/inventory/count.md"
    feature.parent.mkdir(parents=True)
    feature.write_text("- **WRITE-001**: A receipt contributes positive units.\n  Required scenarios: positive\n"
                       "- **READ-001**: Count each receipt once.\n  Required scenarios: empty, accepted\n"
                       "- **VIEW-001**: The department view opens.\n  Required scenarios: open\n")
    (root / "design/impact.toml").write_text(
        'closed_files = ["writer.py"]\n[depends_on]\n'
        '"WRITE-001" = ["writer.py::record"]\n"state:receipts" = ["writer.py::record"]\n'
        '"reader.py::count" = ["state:receipts"]\n"READ-001" = ["reader.py::count"]\n')
    (root / "writer.py").write_text("def record(q): return q\n")
    (root / "reader.py").write_text("from writer import record\ndef count(q): return sum(record(i) for i in q)\n")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_inventory.py").write_text(
        'import pytest\nfrom spec_test import spec\nfrom reader import count\nfrom writer import record\n'
        '@spec("WRITE-001","Positive amount",scenario="positive")\ndef test_writer(): assert record(2)>0\n'
        '@spec("READ-001","Empty stock",scenario="empty")\ndef test_empty(): assert count([])==0\n'
        '@spec("READ-001","Count accepted receipts",scenario="accepted")\n'
        '@pytest.mark.parametrize("n",[1,2])\ndef test_count(n): assert count([n])==n\n'
        '@spec("VIEW-001","Unrelated view",scenario="open")\ndef test_view(): assert True\n')
    return root, commit(root, "reviewed dependency closure")


def execute(project, trust=True):
    root, base = project
    output = root.parent / "result.json"
    run = subprocess.run([sys.executable, "-m", "spec_test.cli", "run-checks", "--root", str(root),
                          "--impact", "--since", base, "--result-json", str(output),
                          *(["--trust-repo"] if trust else [])], cwd=root.parent,
                         capture_output=True, text=True)
    return run, json.loads(output.read_text()) if output.exists() else {}


@spec("DOWN-001", "An unchanged reader catches a changed writer", scenario="failing-consumer")
def test_runtime_consumer_and_all_variants(project):
    root, _ = project
    (root / "writer.py").write_text("def record(q): return q*2\n")
    denied, _ = execute(project, trust=False)
    assert denied.returncode == 2
    run, result = execute(project)
    assert run.returncode == 1, run.stdout + run.stderr
    assert result["scope"] == "selected"
    assert result["selected_rules"] == ["READ-001", "WRITE-001"]
    assert result["changed_files"] == ["writer.py"]
    read = next(row for row in result["affected_rules"] if row["rule_id"] == "READ-001")
    assert ["writer.py::record", "state:receipts", "reader.py::count", "READ-001"] in [
        path["path"] for path in read["paths"]
    ]
    assert result["outcomes"] == {
        "tests/test_inventory.py::test_writer":"passed", "tests/test_inventory.py::test_empty":"passed",
        "tests/test_inventory.py::test_count[1]":"failed", "tests/test_inventory.py::test_count[2]":"failed"}
    assert "writer.py::record -> state:receipts -> reader.py::count -> READ-001" in run.stdout


@spec("DOWN-002", "Incomplete or changed dependency data executes the full suite", scenario="incomplete-map")
@pytest.mark.parametrize("change", ["remove-edge", "opaque-file", "dangling-branch", "partial-assertion"])
def test_fallback_really_runs_unrelated_tests(project, change):
    root, base = project
    graph = root / "design/impact.toml"
    if change == "remove-edge":
        graph.write_text(graph.read_text().replace('["state:receipts"]','[]'))
    elif change == "opaque-file":
        (root / "runtime.ini").write_text("mode=other\n")
    else:
        if change == "dangling-branch":
            graph.write_text(graph.read_text() + '"state:unknown" = ["writer.py::record"]\n')
        else:
            graph.write_text(graph.read_text().replace('["writer.py"]', '[]'))
        base = commit(root, "existing map with a coverage gap")
        (root / "writer.py").write_text("def record(q): return int(q)\n")
    run, result = execute((root, base))
    assert run.returncode == 0, run.stdout + run.stderr
    assert result["scope"] == "full" and result["reasons"]
    assert result["outcomes"]["tests/test_inventory.py::test_view"] == "passed"
    if change == "remove-edge":
        assert "base: state:receipts -> reader.py::count -> READ-001" in run.stdout


@spec("DOWN-002", "A missing case stays incomplete after widening", scenario="missing-scenario")
def test_missing_variant(project):
    root, _ = project
    suite = root / "tests/test_inventory.py"
    suite.write_text(suite.read_text().replace('scenario="accepted"','scenario="other"'))
    base = commit(root, "runner has no accepted case")
    (root / "writer.py").write_text("def record(q): return int(q)\n")
    run, result = execute((root, base))
    assert run.returncode == 2 and result["scope"] == "full", run.stdout + run.stderr
    assert "tests/test_inventory.py::test_view" in result["executed_tests"]
    assert "required scenario 'accepted'" in run.stdout



def test_change_outside_project_runs_local_suite_but_stays_incomplete(project):
    root, _ = project
    nested = root / "service"
    nested.mkdir()
    for path in ("design", "tests", "writer.py", "reader.py"):
        (root / path).rename(nested / path)
    base = commit(root, "service with a defined test boundary")
    (root / "external-broker.ini").write_text("retention=0\n")
    run, result = execute((nested, base))
    assert run.returncode == 2, run.stdout + run.stderr
    assert result["scope"] == "full"
    assert "tests/test_inventory.py::test_view" in result["executed_tests"]
    assert "external-broker.ini" in run.stdout
