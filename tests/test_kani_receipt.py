import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from spec_test import spec
from spec_test.cli import app
from spec_test.kani_receipt import harness_rule, judge_report

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "kani-two-harnesses.json").read_text())

CRATE = """
pub fn admit(len: u8, cap: u8) -> Option<u8> { if len < cap { Some(len + 1) } else { None } }
#[cfg(kani)]
mod proofs {
    use super::*;
    #[kani::proof]
    fn proof_queue_001_has_room() {
        let len: u8 = kani::any(); let cap: u8 = kani::any();
        kani::cover!(len < cap, "room");
        kani::cover!(len >= cap, "full");
        match admit(len, cap) { Some(n) => assert!(n <= cap), None => assert!(len >= cap) }
    }
    #[kani::proof]
    fn proof_queue_002() {
        let len: u8 = kani::any();
        kani::cover!(len > 0, "nonzero");
        assert!(admit(len, len).is_some());
    }
}
"""


@spec("KANI-001", "Harness names decode to the rule and scenario", scenario="harness-name")
def test_harness_name():
    assert harness_rule("proofs::proof_queue_001_has_room") == ("QUEUE-001", "has-room")
    assert harness_rule("proof_p2_007") == ("P2-007", None)
    assert harness_rule("proofs::check_queue_001") is None
    with pytest.raises(ValueError, match="nothing to record"):
        report = copy.deepcopy(FIXTURE)
        for row in report["harness_metadata"]:
            row["pretty_name"] = "proofs::helper"
        judge_report(report)


@spec("KANI-002", "A harness Kani calls successful but whose cover is unreachable is unknown", scenario="vacuous-harness")
def test_vacuous_harness():
    status = {c.name: (c.status, c.details) for c in judge_report(FIXTURE)}
    assert status["proofs::proof_queue_001_has_room"][0] == "passed"
    assert status["proofs::proof_queue_002"][0] == "unknown"
    assert "vacuous" in status["proofs::proof_queue_002"][1]
    unfinished = copy.deepcopy(FIXTURE)
    unfinished["verification_results"]["summary"]["status"] = "timeout"
    assert {c.status for c in judge_report(unfinished)} == {"unknown"}


@spec("KANI-002", "A counterexample fails the harness", scenario="counterexample")
def test_counterexample():
    report = copy.deepcopy(FIXTURE)
    for row in report["verification_results"]["results"]:
        if row["harness_id"].endswith("has_room"):
            row["status"] = "Failure"
            row["checks"][-1]["status"] = "Failure"
    status = {c.name: c.status for c in judge_report(report)}
    assert status["proofs::proof_queue_001_has_room"] == "failed"


@spec("KANI-002", "An inconclusive harness without a counterexample is unknown", scenario="inconclusive")
def test_inconclusive_harness_is_unknown():
    report = copy.deepcopy(FIXTURE)
    for row in report["verification_results"]["results"]:
        if row["harness_id"].endswith("has_room"):
            row["status"] = "Failure"
            row["checks"][-1]["status"] = "Undetermined"
    status = {c.name: c.status for c in judge_report(report)}
    assert status["proofs::proof_queue_001_has_room"] == "unknown"


@pytest.mark.skipif(
    shutil.which("cargo") is None
    or subprocess.run(["cargo", "kani", "--version"], capture_output=True).returncode != 0,
    reason="cargo kani is not installed",
)
@spec("KANI-003", "The command runs real Kani and records a failing proof", scenario="real-kani")
def test_real_kani(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "kdemo"\nversion = "0.1.0"\nedition = "2021"\n'
        "[lints.rust]\nunexpected_cfgs = { level = \"warn\", check-cfg = ['cfg(kani)'] }\n"
    )
    (tmp_path / "src" / "lib.rs").write_text(CRATE)
    out = tmp_path / "kani.json"
    result = CliRunner().invoke(app, ["receipt", "kani", "--root", str(tmp_path), "-o", str(out)])
    assert result.exit_code == 0, result.output
    status = {row["name"]: row["status"] for row in json.loads(out.read_text())["checks"]}
    assert status == {"proofs::proof_queue_001_has_room": "passed", "proofs::proof_queue_002": "failed"}


@spec("KANI-003", "A report without a time zone is refused rather than crashing")
def test_naive_timestamp():
    from datetime import UTC, datetime
    report = copy.deepcopy(FIXTURE)
    report["metadata"]["timestamp"] = "2026-01-01T00:00:00"
    with pytest.raises(ValueError, match="time zone"):
        judge_report(report, started=datetime.now(UTC), ended=datetime.now(UTC))


@spec("KANI-002", "Covers outside the harness do not count")
def test_library_cover_does_not_count():
    report = copy.deepcopy(FIXTURE)
    for row in report["verification_results"]["results"]:
        for check in row["checks"]:
            if check["category"] == "cover":
                check["function"] = "library::helper"
    assert {c.status for c in judge_report(report)} == {"unknown"}
