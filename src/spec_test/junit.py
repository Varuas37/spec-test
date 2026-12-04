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


def _status(case: ElementTree.Element) -> tuple[str, str | None]:
    children = {child.tag for child in case}
    if children & {"failure", "error"}:
        return "failed", None
    if "skipped" in children:
        return "skipped", None
    if children & {"flakyFailure", "flakyError", "rerunFailure", "rerunError"}:
        return "unknown", "Passed only after a retry"
    return "passed", None


def read_junit(paths: list[Path], runner: str, revision: str | None = None) -> list[Evidence]:
    if not runner.strip():
        raise ValueError("Name the runner that produced the JUnit report")
    if revision is not None and not _REVISION.fullmatch(revision):
        raise ValueError("--revision must be a full Git object ID")
    checks = []
    for path in paths:
        try:
            root = ElementTree.parse(path).getroot()
        except ElementTree.ParseError as exc:
            raise ValueError(f"{path}: not a JUnit XML report: {exc}") from exc
        if root.tag not in {"testsuites", "testsuite"}:
            raise ValueError(f"{path}: not a JUnit XML report")
        for case in root.iter("testcase"):
            name = case.get("name") or ""
            classname = case.get("classname") or ""
            tag = parse_tag(name)
            if tag is None:
                continue
            spec_id, kind, scenario = tag
            status, details = _status(case)
            checks.append(Evidence(
                spec_id, kind, runner, f"{classname}::{name}" if classname else name, status, details,
                scenario=scenario, source_revision=revision,
            ))
    if not checks:
        raise ValueError("No tagged test cases found; an empty report is not evidence")
    require_unique(checks)
    return sorted(checks, key=lambda check: check.key)
