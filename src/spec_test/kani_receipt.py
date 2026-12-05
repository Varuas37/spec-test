"""Run Kani on a Rust project and record each tagged harness as implementation-proof evidence."""

import json
import os
import re
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .evidence import Evidence, require_unique
from .junit import _REVISION

HARNESS = re.compile(r"proof_([a-z][a-z0-9]*)_(\d+)(?:_([a-z][a-z0-9]*(?:_[a-z0-9]+)*))?")
MAX_REPORT_BYTES = 64 * 1024 * 1024
_CLEAN = {"failed": 0, "undetermined": 0, "solver_error": 0, "unsatisfiable": 0, "uncovered": 0}


def harness_rule(pretty_name: str) -> tuple[str, str | None] | None:
    match = HARNESS.fullmatch(pretty_name.rsplit("::", 1)[-1])
    if not match:
        return None
    prefix, number, scenario = match.groups()
    return f"{prefix.upper()}-{number}", scenario.replace("_", "-") if scenario else None


def _judge(name: str, result: dict | None, properties: dict | None) -> tuple[str, str]:
    if result is None:
        return "unknown", "Kani reported no result for this harness"
    checks = result.get("checks")
    if not isinstance(checks, list):
        return "unknown", "Kani reported no checks for this harness"
    if result.get("status") != "Success":
        failing = [c.get("description") for c in checks
                   if c.get("category") != "cover" and c.get("status") == "Failure"]
        if failing:
            return "failed", f"Kani found a counterexample: {failing[0]}"
        return "unknown", f"Kani did not prove the harness: {result.get('status')}"
    covers = [c for c in checks if c.get("category") == "cover" and c.get("function") == name]
    if not covers:
        return "unknown", "The harness has no kani::cover!, so a vacuous proof cannot be ruled out"
    missed = [c.get("description") for c in covers if c.get("status") != "Satisfied"]
    if missed:
        return "unknown", f"Cover not reached, so the proof may be vacuous: {missed[0]}"
    own = [c for c in checks if c.get("category") != "cover" and c.get("function") == name]
    if any(c.get("status") == "Unreachable" for c in own):
        return "unknown", "An assertion in the harness was unreachable"
    if not any(c.get("category") == "assertion" for c in own):
        return "unknown", "The harness asserts nothing"
    details = (properties or {}).get("property_details", {})
    if any(details.get(key) != value for key, value in _CLEAN.items()):
        return "unknown", "Kani property totals are not those of a complete proof"
    if any(c.get("status") not in {"Success", "Unreachable"} for c in checks if c.get("category") != "cover"):
        return "unknown", "A check did not succeed"
    return "passed", f"{len(checks) - len(covers)} checks passed; {len(covers)} covers reached"


def judge_report(report: Any, revision: str | None = None, *, started: datetime | None = None,
                 ended: datetime | None = None) -> list[Evidence]:
    try:
        summary = report["verification_results"]["summary"]
        results = {row["harness_id"]: row for row in report["verification_results"]["results"]}
        properties = {row["harness_id"]: row for row in report["property_details"]}
        harnesses = [row["pretty_name"] for row in report["harness_metadata"]]
        stamp = datetime.fromisoformat(report["metadata"]["timestamp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Malformed or incomplete Kani JSON report") from exc
    if stamp.utcoffset() is None:
        raise ValueError("The Kani report timestamp has no time zone")
    if started is not None and ended is not None and not (started <= stamp <= ended):
        raise ValueError("The Kani report is not from this run")
    checks = []
    for name in harnesses:
        rule = harness_rule(name)
        if rule is None:
            continue
        spec_id, scenario = rule
        if summary.get("status") != "completed":
            status, details = "unknown", f"Kani did not complete: {summary.get('status')}"
        else:
            status, details = _judge(name, results.get(name), properties.get(name))
        checks.append(Evidence(
            spec_id, "implementation-proof", "kani", name, status, details,
            scenario=scenario, source_revision=revision,
        ))
    if not checks:
        raise ValueError("No harness named proof_<prefix>_<number>; nothing to record")
    require_unique(checks)
    return sorted(checks, key=lambda check: check.key)


def run_kani(root: Path, cargo_args: list[str], revision: str | None, timeout: int) -> list[Evidence]:
    if revision is not None and not _REVISION.fullmatch(revision):
        raise ValueError("--revision must be a full Git object ID")
    with TemporaryDirectory(prefix="spec-test-kani-") as scratch:
        report_file = Path(scratch) / "kani.json"
        started = datetime.now(UTC)
        try:
            completed = subprocess.run(
                ["cargo", "kani", *cargo_args, "-Z", "unstable-options", "--export-json", str(report_file)],
                cwd=root, env=os.environ.copy(), capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace", check=False,
            )
        except OSError as exc:
            raise ValueError(f"Cannot run cargo kani: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise ValueError("cargo kani timed out") from exc
        ended = datetime.now(UTC)
        if not report_file.is_file() or report_file.is_symlink():
            tail = "\n".join((completed.stdout + completed.stderr).splitlines()[-12:])
            raise ValueError(f"cargo kani exited {completed.returncode} without a report\n{tail}")
        if not 0 < report_file.stat().st_size <= MAX_REPORT_BYTES:
            raise ValueError("The Kani report is empty or too large")
        report = json.loads(report_file.read_text(encoding="utf-8"))
        checks = judge_report(report, revision, started=started, ended=ended)
        if completed.returncode and not any(check.status == "failed" for check in checks):
            note = f"cargo kani exited {completed.returncode} with no failing harness"
            checks = [
                replace(check, status="unknown", details=note) if check.status == "passed" else check
                for check in checks
            ]
        return checks
