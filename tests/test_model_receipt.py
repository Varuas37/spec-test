import json

import pytest
from typer.testing import CliRunner

from spec_test import spec
from spec_test.cli import app
from spec_test.collector import collect_specs
from spec_test.model_receipt import model_receipt

FEATURE = """# Gate
- **GATE-001** [model]: One owner per entry.
  Required scenarios: two-owners
  Model rules: gateway-entry#OneOwner, gateway-entry#NoStaleWrite
- **GATE-002** [model]: No orphan.
  Model rules: gateway-entry#NoOrphan
"""

REPORT = {
    "ok": True,
    "baselines": [{"document": "gateway-entry", "state": "passed",
                   "held": ["OneOwner", "NoStaleWrite", "NoOrphan"]}],
    "results": [
        {"document": "gateway-entry", "name": "drop the fence", "ok": True,
         "expected": ["OneOwner"], "broke": ["OneOwner"]},
        {"document": "gateway-entry", "name": "drop the version", "ok": True,
         "expected": ["NoOrphan"], "broke": ["NoOrphan", "NoStaleWrite"]},
    ],
}


def project(tmp_path, feature=FEATURE, report=REPORT):
    (tmp_path / "specs").mkdir()
    (tmp_path / "specs" / "gate.md").write_text(feature)
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report))
    return path


@spec("MODEL-001", "Model rules are read beside required scenarios", scenario="declare-bindings")
def test_declare_bindings(tmp_path):
    project(tmp_path)
    rules = {s.id: s for s in collect_specs(tmp_path / "specs")}
    assert rules["GATE-001"].model_rules == ("gateway-entry#OneOwner", "gateway-entry#NoStaleWrite")
    assert rules["GATE-001"].required_scenarios == ("two-owners",)
    assert rules["GATE-002"].model_rules == ("gateway-entry#NoOrphan",)


@pytest.mark.parametrize("feature", [
    "- **A-001**: Code rule.\n  Model rules: doc#Inv\n",
    "- **A-001** [model]: Bad.\n  Model rules: doc#Inv, doc#Inv\n",
    "- **A-001** [model]: Bad.\n  Model rules: Doc Inv\n",
    "Model rules: doc#Inv\n",
])
@spec("MODEL-001", "Stray, duplicate or malformed bindings are refused", scenario="refuse-stray")
def test_refuse_stray(tmp_path, feature):
    project(tmp_path, feature)
    with pytest.raises(ValueError):
        collect_specs(tmp_path / "specs")


@spec("MODEL-002", "A held invariant with a breaking control passes", scenario="held-and-caught")
def test_held_and_caught(tmp_path):
    report = project(tmp_path)
    status = {c.name: c.status for c in model_receipt(report, None, specs_dir=tmp_path / "specs")}
    assert status["gateway-entry#OneOwner"] == "passed"
    assert status["gateway-entry#NoOrphan"] == "passed"


@spec("MODEL-002", "A rule only broken as a side effect of another control is unknown", scenario="no-control")
def test_no_control(tmp_path):
    report = project(tmp_path)
    checks = {c.name: c for c in model_receipt(report, None, specs_dir=tmp_path / "specs")}
    assert checks["gateway-entry#NoStaleWrite"].status == "unknown"
    assert "vacuously" in checks["gateway-entry#NoStaleWrite"].details
    unheld = dict(REPORT, baselines=[dict(REPORT["baselines"][0], held=["OneOwner", "NoStaleWrite"])])
    other = tmp_path / "unheld"
    other.mkdir()
    report = project(other, FEATURE, unheld)
    checks = {c.name: c for c in model_receipt(report, None, specs_dir=other / "specs")}
    assert checks["gateway-entry#NoOrphan"].status == "unknown"


@spec("MODEL-002", "A broken baseline fails, and verify reports the rule failing", scenario="broken-baseline")
def test_broken_baseline(tmp_path, monkeypatch):
    broken = {"ok": False, "baselines": [{"document": "gateway-entry", "state": "broke"}], "results": []}
    project(tmp_path, FEATURE, broken)
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    made = runner.invoke(app, ["receipt", "model", "report.json", "--specs", "specs", "-o", "m.json"])
    assert made.exit_code == 0, made.output
    assert {c["status"] for c in json.loads((tmp_path / "m.json").read_text())["checks"]} == {"failed"}
    result = runner.invoke(app, ["verify", "--specs", "specs", "--evidence", "m.json"])
    assert result.exit_code == 1, result.output
