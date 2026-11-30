"""Adversarial controls for the complete native suite and its recorded obligations."""

import os
import py_compile
from pathlib import Path

import pytest

from spec_test.downstream import run_impact
from tests.test_downstream import commit, execute, project


def change_writer(root):
    (root / "writer.py").write_text("def record(q): return int(q)\n")


@pytest.mark.parametrize("source", ["environment", "project-configuration"])
def test_full_run_executes_hidden_variant(project, monkeypatch, source):
    root, _ = project
    extra = root / "tests/test_retry.py"
    extra.write_text(
        'from spec_test import spec\n'
        '@spec("READ-001", "Retry an accepted receipt", scenario="accepted")\n'
        'def test_retry(): assert False, "hidden failing variant"\n'
    )
    (root / "conftest.py").write_text(
        'def pytest_addoption(parser): parser.addoption("--integration", action="store_true")\n'
        'def pytest_runtest_setup(item): assert item.config.getoption("--integration")\n'
    )
    options = "--integration --ignore=tests/test_retry.py"
    if source == "environment":
        monkeypatch.setenv("PYTEST_ADDOPTS", options)
    else:
        (root / "pytest.ini").write_text(f"[pytest]\naddopts = {options}\n")
    base = commit(root, "configured scope and retry")
    change_writer(root)
    run, result = execute((root, base))
    assert run.returncode == 1, run.stdout + run.stderr
    assert result["scope"] == "full"
    assert result["outcomes"]["tests/test_retry.py::test_retry"] == "failed"
    assert result["test_rules"]["tests/test_retry.py::test_retry"] == ["READ-001"]
    assert result["outcomes"]["tests/test_inventory.py::test_view"] == "passed"


@pytest.mark.parametrize("skip", ["unclassified", "affected"])
def test_skips_remain_incomplete_after_full_execution(project, skip):
    root, _ = project
    suite = root / "tests/test_inventory.py"
    body = suite.read_text()
    if skip == "unclassified":
        body += '@pytest.mark.skip(reason="no backend")\ndef test_probe(): assert False\n'
    else:
        body = body.replace('def test_empty():', '@pytest.mark.skip(reason="no backend")\ndef test_empty():')
    suite.write_text(body)
    base = commit(root, "a native pytest variant requires an absent backend")
    change_writer(root)
    run, result = execute((root, base))
    assert run.returncode == 2, run.stdout + run.stderr
    assert result["scope"] == "full"
    assert "skipped" in result["outcomes"].values()
    assert result["outcomes"]["tests/test_inventory.py::test_view"] == "passed"


@pytest.mark.parametrize("change", ["rule", "named-case", "manual-only"])
def test_removed_or_unobservable_obligation_survives_full_run(project, change):
    root, base = project
    feature = root / "design/features/inventory/count.md"
    body = feature.read_text()
    if change == "rule":
        start, end = body.index("- **READ-001**"), body.index("- **VIEW-001**")
        body = body[:start] + body[end:]
    elif change == "named-case":
        body = body.replace("empty, accepted", "empty")
        suite = root / "tests/test_inventory.py"
        suite.write_text(suite.read_text().replace('scenario="accepted"', 'scenario="renamed"'))
    else:
        body = body.replace("**READ-001**:", "**READ-001** [manual]:")
    feature.write_text(body)
    change_writer(root)
    run, result = execute((root, base))
    assert run.returncode == 2, run.stdout + run.stderr
    assert result["scope"] == "full"
    assert result["outcomes"]["tests/test_inventory.py::test_view"] == "passed"
    assert any("READ-001" in reason for reason in result["reasons"])


def test_mid_run_source_change_executes_full_suite(project, monkeypatch):
    root, _ = project
    suite = root / "tests/test_inventory.py"
    suite.write_text(suite.read_text().replace("assert record(2)>0",
                     'open("writer.py", "w").write("def record(q): return q+0\\n"); assert record(2)>0'))
    base = commit(root, "test mutates its source during execution")
    change_writer(root)
    monkeypatch.chdir(root)
    result = run_impact(Path("."), base)
    assert result["exit_code"] == 2 and result["scope"] == "full"
    assert result["outcomes"]["tests/test_inventory.py::test_view"] == "passed"
    assert any("changed during execution" in reason for reason in result["reasons"])


def test_unresolved_native_plan_cannot_pass(project):
    root, _ = project
    (root / "package.json").write_text('{"packageManager":"unknown@1","scripts":{"test":"check-js"}}')
    base = commit(root, "project also requires a native JavaScript test runner")
    change_writer(root)
    run, result = execute((root, base))
    assert run.returncode == 2, run.stdout + run.stderr
    assert result["scope"] == "full"
    assert result["outcomes"]["tests/test_inventory.py::test_view"] == "passed"


def test_empty_pytest_session_is_incomplete(project):
    root, _ = project
    (root / "tests/test_inventory.py").write_text("# No tests remain\n")
    (root / "pytest.ini").write_text("[pytest]\n")
    base = commit(root, "native test suite is empty")
    change_writer(root)
    run, result = execute((root, base))
    assert run.returncode == 2, run.stdout + run.stderr
    assert result["executed_tests"] == []


def test_late_deselection_cannot_hide_a_parameterized_case(project):
    root, _ = project
    (root / "conftest.py").write_text(
        'import pytest\n'
        '@pytest.hookimpl(hookwrapper=True, tryfirst=True)\n'
        'def pytest_collection_modifyitems(config, items):\n'
        '    yield\n'
        '    for item in items[:]:\n'
        '        if item.name == "test_count[2]":\n'
        '            items.remove(item)\n'
        '            config.hook.pytest_deselected(items=[item])\n'
    )
    base = commit(root, "another pytest hook deselects a parameter after rule selection")
    change_writer(root)
    run, result = execute((root, base))
    assert run.returncode == 2, run.stdout + run.stderr
    assert result["scope"] == "full"
    assert result["outcomes"]["tests/test_inventory.py::test_view"] == "passed"
    assert "tests/test_inventory.py::test_count[2]" not in result["executed_tests"]

def test_impact_runs_changed_source_despite_matching_bytecode_timestamp(project):
    root, _ = project
    writer = root / "writer.py"
    original = writer.stat()
    py_compile.compile(str(writer), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    writer.write_text(writer.read_text().replace("return q", "return 0"))
    os.utime(writer, ns=(original.st_atime_ns, original.st_mtime_ns))
    run, result = execute(project)
    assert run.returncode == 1, run.stdout + run.stderr
    assert result["outcomes"]["tests/test_inventory.py::test_count[1]"] == "failed"


def test_full_retry_preserves_first_failure_in_receipt(project):
    root, _ = project
    module = root / "tests/test_inventory.py"
    body = module.read_text().replace("assert record(2)>0",
        "marker = Path(__file__).resolve().parents[2] / 'attempt'; first = not marker.exists(); marker.touch(); assert not first")
    body = body.replace("assert count([])==0", "pytest.skip('unavailable')")
    module.write_text("from pathlib import Path\n" + body)
    base = commit(root, "suite with a failure on first execution")
    change_writer(root)
    run, result = execute((root, base))
    assert run.returncode == 1 and result["scope"] == "full", run.stdout + run.stderr
    assert result["outcomes"]["tests/test_inventory.py::test_writer"] == "failed"
