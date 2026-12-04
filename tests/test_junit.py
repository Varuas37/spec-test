import json

import pytest
from typer.testing import CliRunner

from spec_test import spec
from spec_test.cli import app
from spec_test.junit import parse_tag, read_junit

REPORT = """<?xml version="1.0"?>
<testsuites>
  <testsuite name="nessa">
    <testcase classname="gateway" name="entry::tests::spec_gate_001__two_owners"/>
    <testcase classname="gateway" name="entry::tests::prop_gate_002"/>
    <testcase classname="gateway" name="entry::tests::spec_gate_003"><failure message="boom"/></testcase>
    <testcase classname="gateway" name="entry::tests::spec_gate_004"><skipped/></testcase>
    <testcase classname="gateway" name="entry::tests::spec_gate_005"><flakyFailure message="once"/></testcase>
    <testcase classname="ui" name="chat &gt; [CHAT-001|test|long-list] scrolls"/>
    <testcase classname="ui" name="untagged helper"/>
  </testsuite>
</testsuites>
"""


def write(tmp_path, body=REPORT):
    path = tmp_path / "junit.xml"
    path.write_text(body)
    return path


@spec("JUNIT-001", "Bracket tags anywhere in a name decode to rule, kind and scenario", scenario="bracket-tag")
def test_bracket_tag():
    assert parse_tag("chat > [CHAT-001|test|long-list] scrolls") == ("CHAT-001", "test", "long-list")
    assert parse_tag("[P2-007|property] holds") == ("P2-007", "property", None)
    assert parse_tag("no tag here") is None
    with pytest.raises(ValueError):
        parse_tag("[A-001|test] and [B-001|test]")


@spec("JUNIT-001", "Rust snake-case names decode to the declared rule and scenario", scenario="rust-name")
def test_rust_name(tmp_path):
    assert parse_tag("entry::tests::spec_gate_001__two_owners") == ("GATE-001", "test", "two-owners")
    assert parse_tag("prop_p2_007") == ("P2-007", "property", None)
    assert parse_tag("entry::tests::spec_gate") is None
    assert parse_tag("entry::spec_gate_001::helper") is None
    names = {c.name: c for c in read_junit([write(tmp_path)], "nextest")}
    assert names["gateway::entry::tests::spec_gate_001__two_owners"].scenario == "two-owners"
    assert "ui::untagged helper" not in names


@spec("JUNIT-002", "Only a clean pass is passed; a retried pass is unknown", scenario="retry-is-not-a-pass")
def test_outcomes(tmp_path):
    status = {c.spec_id: c.status for c in read_junit([write(tmp_path)], "nextest")}
    assert status == {
        "GATE-001": "passed", "GATE-002": "passed", "GATE-003": "failed",
        "GATE-004": "skipped", "GATE-005": "unknown", "CHAT-001": "passed",
    }


@spec("JUNIT-002", "Empty, malformed and duplicated reports are refused", scenario="empty-report")
def test_refusals(tmp_path):
    with pytest.raises(ValueError, match="empty report"):
        read_junit([write(tmp_path, '<testsuites><testcase name="plain"/></testsuites>')], "nextest")
    with pytest.raises(ValueError, match="not a JUnit"):
        read_junit([write(tmp_path, "<nope")], "nextest")
    with pytest.raises(ValueError, match="full Git"):
        read_junit([write(tmp_path)], "nextest", "abc")


@spec("JUNIT-002", "The command writes a receipt that verify reconciles, failures included")
def test_command_into_verify(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "gate.md").write_text(
        "- **GATE-001**: One owner.\n  Required scenarios: two-owners\n"
        "- **GATE-003**: Fails.\n"
    )
    (tmp_path / "tests").mkdir()
    report = write(tmp_path, """<testsuite>
<testcase classname="g" name="spec_gate_001__two_owners"/>
<testcase classname="g" name="spec_gate_003"><failure/></testcase>
</testsuite>""")
    runner = CliRunner()
    made = runner.invoke(app, ["receipt", "junit", str(report), "--runner", "nextest", "-o", "r.json"])
    assert made.exit_code == 0, made.output
    assert json.loads((tmp_path / "r.json").read_text())["checks"][0]["scenario"] == "two-owners"
    result = runner.invoke(app, ["verify", "--specs", "specs", "--evidence", "r.json"])
    assert result.exit_code == 1, result.output


@spec("JUNIT-002", "Repeated names merge with the worst outcome; suite errors and disabled cases never pass")
def test_merge_and_suite_errors(tmp_path):
    first = tmp_path / "chromium.xml"
    second = tmp_path / "webkit.xml"
    first.write_text('<testsuite><testcase classname="c" name="[A-001|test] x"/></testsuite>')
    second.write_text('<testsuite><testcase classname="c" name="[A-001|test] x"><failure/></testcase></testsuite>')
    assert [c.status for c in read_junit([first, second], "playwright")] == ["failed"]
    assert [c.status for c in read_junit([second, first], "playwright")] == ["failed"]
    broken = write(tmp_path, '<testsuite><error message="setup"/><testcase name="[A-001|test] x"/></testsuite>')
    assert [c.status for c in read_junit([broken], "vitest")] == ["unknown"]
    disabled = write(tmp_path, '<testsuite><testcase name="[A-001|test] x" status="disabled"/></testsuite>')
    assert [c.status for c in read_junit([disabled], "vitest")] == ["skipped"]


@spec("JUNIT-001", "A name that looks like a rule check but does not parse is reported")
def test_near_miss_warning(tmp_path):
    notes = []
    report = write(tmp_path, '<testsuite><testcase name="spec_a_001"/><testcase name="m::spec_a_001__x[case 2]"/></testsuite>')
    read_junit([report], "nextest", warnings=notes)
    assert notes == ["Not read as a rule check (check the name form): m::spec_a_001__x[case 2]"]


@spec("JUNIT-002", "An error on an outer suite reaches cases in nested suites; a failed status attribute fails")
def test_nested_suite_error(tmp_path):
    nested = write(tmp_path, '<testsuites><testsuite name="o"><error message="boom"/>'
                   '<testsuite name="i"><testcase classname="c" name="[A-001|test] x"/></testsuite>'
                   '</testsuite></testsuites>')
    assert [c.status for c in read_junit([nested], "vitest")] == ["unknown"]
    attr = write(tmp_path, '<testsuite><testcase name="[A-001|test] x" status="failed"/></testsuite>')
    assert [c.status for c in read_junit([attr], "vitest")] == ["failed"]
