"""Turn JUnit XML from a native runner into a version-1 evidence receipt."""

import re
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from .evidence import Evidence, require_unique

_ID = r"[A-Z][A-Z0-9]*-\d+"
_SCENARIO = r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*"
TAG = re.compile(rf"\[({_ID})\|(test|property)(?:\|({_SCENARIO}))?\]")
RUST = re.compile(r"(spec|prop)_([a-z][a-z0-9]*)_(\d+)(?:__([a-z][a-z0-9]*(?:_[a-z0-9]+)*))?")
_KIND = {"spec": "test", "prop": "property"}
_REVISION = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")


def parse_tag(name: str) -> tuple[str, str, str | None] | None:
    tags = TAG.findall(name)
    if len(tags) > 1:
        raise ValueError(f"More than one rule tag in test name: {name}")
    if tags:
        spec_id, kind, scenario = tags[0]
        return spec_id, kind, scenario or None
    leaf = re.split(r"::|\.|/| > ", name)[-1].strip()
    match = RUST.fullmatch(leaf)
    if not match:
        return None
    prefix, prefix_id, number, scenario = match.groups()
    return f"{prefix_id.upper()}-{number}", _KIND[prefix], scenario.replace("_", "-") if scenario else None


_RANK = {"passed": 0, "unknown": 1, "skipped": 2, "failed": 3}
NEAR_MISS = re.compile(r"(?:^|[^a-z])(?:spec|prop)_[a-z]|\[[A-Z][A-Z0-9]*-\d")


def _status(case: ElementTree.Element, suite_broken: bool) -> tuple[str, str | None]:
    children = {child.tag for child in case}
    if children & {"failure", "error"} or (case.get("status") or "").lower() in {"failed", "failure", "error"}:
        return "failed", None
    if "skipped" in children or (case.get("status") or "").lower() in {"skipped", "disabled", "notrun"}:
        return "skipped", None
    if children & {"flakyFailure", "flakyError", "rerunFailure", "rerunError"}:
        return "unknown", "Passed only after a retry"
    if suite_broken:
        return "unknown", "The enclosing suite reported an error of its own"
    return "passed", None


def _cases(element: ElementTree.Element, broken: bool = False):
    if element.tag == "testsuite":
        broken = broken or any(child.tag in {"error", "failure"} for child in element)
    for child in element:
        if child.tag == "testcase":
            yield child, broken
        elif child.tag in {"testsuite", "testsuites"}:
            yield from _cases(child, broken)


def read_junit(paths: list[Path], runner: str, revision: str | None = None,
               warnings: list[str] | None = None) -> list[Evidence]:
    """Read tagged cases; repeated names (one test in several projects) merge, worst outcome wins."""
    if not runner.strip():
        raise ValueError("Name the runner that produced the JUnit report")
    if revision is not None and not _REVISION.fullmatch(revision):
        raise ValueError("--revision must be a full Git object ID")
    merged: dict[str, Evidence] = {}
    for path in paths:
        try:
            root = ElementTree.parse(path).getroot()
        except ElementTree.ParseError as exc:
            raise ValueError(f"{path}: not a JUnit XML report: {exc}") from exc
        if root.tag not in {"testsuites", "testsuite"}:
            raise ValueError(f"{path}: not a JUnit XML report")
        for case, suite_broken in _cases(root):
            name = case.get("name") or ""
            classname = case.get("classname") or ""
            tag = parse_tag(name)
            if tag is None:
                if warnings is not None and NEAR_MISS.search(name):
                    warnings.append(f"Not read as a rule check (check the name form): {name}")
                continue
            spec_id, kind, scenario = tag
            status, details = _status(case, suite_broken)
            check = Evidence(
                spec_id, kind, runner, f"{classname}::{name}" if classname else name, status, details,
                scenario=scenario, source_revision=revision,
            )
            previous = merged.get(check.name)
            if previous is not None:
                if (previous.spec_id, previous.kind, previous.scenario) != (spec_id, kind, scenario):
                    raise ValueError(f"One test name carries two rule tags: {check.name}")
                if _RANK[previous.status] >= _RANK[status]:
                    continue
            merged[check.name] = check
    checks = list(merged.values())
    if not checks:
        raise ValueError("No tagged test cases found; an empty report is not evidence")
    require_unique(checks)
    return sorted(checks, key=lambda check: check.key)
