"""Execute affected behavioral rules in the configured project boundary."""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from . import repo_plan
from .collector import collect_specs
from .evidence import Evidence
from .impact import _git, working_impact
from .runner import _pytest_env, case_outcome
from .types import SpecStatus
from .verifier import reconcile_rule


RETRY_WITHOUT_FILTERS = "Native pytest options filter collection; retry with unrestricted collection"


def _unrestricted_options(config):
    # pytest has already validated these arguments. Remove just collection filters,
    # retaining options needed by the project's fixtures and plugins.
    options = [*config.getini("addopts"), *shlex.split(os.environ.get("PYTEST_ADDOPTS", ""))]
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("-k", "-m", "--ignore", "--ignore-glob", "--deselect", action="append")
    parser.add_argument("--lf", "--last-failed", "--sw", "--stepwise", "--sw-skip",
                        "--stepwise-skip", "--sw-reset", "--stepwise-reset", "--co",
                        "--collect-only", "--collectonly", action="store_true")
    _, remaining = parser.parse_known_args(options)
    for path in config.option.file_or_dir:
        if remaining.count(path) != 1:
            return None
        remaining.remove(path)
    return remaining


class ImpactItems:
    """Choose whole rules after native collection, or leave the whole suite selected."""

    def __init__(self, plan, receipt):
        self.plan = plan
        self.receipt = receipt

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config, items):
        options = config.option
        if (config.getini("addopts") or os.environ.get("PYTEST_ADDOPTS")) and (
            getattr(getattr(config, "args_source", None), "name", "ARGS") == "ARGS"
            or any(getattr(options, name, None) for name in (
                "keyword", "markexpr", "ignore", "ignore_glob", "deselect",
                "lf", "stepwise", "stepwise_skip", "stepwise_reset", "collectonly",
            ))
        ):
            self.receipt.widened.append(RETRY_WITHOUT_FILTERS)
            self.receipt.retry_options = _unrestricted_options(config)
            items.clear()
            return
        self.receipt.record_links(items)
        targets = self.plan["targets"]
        if targets is None:
            return
        known = set(self.plan["known"])
        reasons = self.receipt.widened
        if self.receipt.deselected:
            reasons.append("pytest options or plugins deselected cases before impact selection")
        bindings = set()
        keep, drop = [], []
        for item in items:
            links = self.receipt.links[item.nodeid]
            ids = {link[0] for link in links}
            if not ids or ids - known:
                reasons.append(f"unclassified pytest item {item.nodeid}")
            bindings.update(links)
            (keep if ids.intersection(targets) else drop).append(item)
        for rule, (kind, scenarios) in targets.items():
            for scenario in scenarios:
                if (rule, kind, scenario) not in bindings:
                    reasons.append(f"{rule}: missing {kind} binding for required scenario {scenario}")
        if not reasons:
            items[:] = keep
            if drop:
                config.hook.pytest_deselected(items=drop)


def _native_pytest(root, check, targets, known, *, full_options=None):
    directory = root / check.cwd
    with tempfile.TemporaryDirectory() as tmp:
        selection = Path(tmp) / "selection.json"
        receipt = Path(tmp) / "receipt.json"
        selection.write_text(json.dumps({"targets": targets, "known": sorted(known)}))
        command = [*check.argv, "-q", "-p", "spec_test.pytest_receipt",
                   f"--spec-test-impact={selection}", f"--spec-test-receipt={receipt}"]
        env = _pytest_env(Path(tmp))
        if full_options is not None:
            command.extend(["-o", "addopts=", *full_options])
            env.pop("PYTEST_ADDOPTS", None)
        print(f"[{check.id}] pytest in {directory}", flush=True)
        run = subprocess.run(command, cwd=directory, env=env)
        data = json.loads(receipt.read_text()) if receipt.is_file() else {}
    return run.returncode, data


def run_impact(root: Path, base: str) -> dict:
    root = root.resolve(strict=True)
    base = _git(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").decode().strip()
    reasons = []
    try:
        report = working_impact(root, base)
    except (ValueError, OSError, SyntaxError) as exc:
        reasons.append(f"Could not resolve the dependency map: {exc}")
        report = {}
    reasons.extend(report.get("coverage_gaps", []))
    impacted = {row["rule_id"] for row in report.get("affected_rules", [])}
    for row in report.get("affected_rules", []):
        for path in row["paths"]:
            print(f'{path["revision"]}: {" -> ".join(path["path"])}', flush=True)
    result = dict(scope="full", changed_files=report.get("changed_files", []),
                  affected_rules=report.get("affected_rules", []), selected_rules=sorted(impacted),
                  executed_tests=[], outcomes={}, test_rules={},
                  reasons=reasons, exit_code=2)
    if report and not report["changed_files"] and not reasons:
        reasons.append("No changed files; no tests ran")
        return result
    invalid_specs = False
    try:
        specs = {s.id: s for s in collect_specs(project_root=root)}
    except (OSError, ValueError) as exc:
        reasons.append(f"Invalid rule inventory: {exc}")
        invalid_specs, specs = True, {}
    inconclusive = invalid_specs or bool(report.get("outside_files"))
    former = {row["rule_id"]: row["previous_required_scenarios"] for row in report.get("affected_rules", [])}
    targets = {}
    for rule in sorted(impacted):
        spec = specs.get(rule)
        if not spec or spec.verification_type.value not in {"test", "property"}:
            reasons.append(f"{rule}: no complete runnable pytest scenario inventory")
            inconclusive = True
            continue
        removed = set(former[rule]) - set(spec.required_scenarios)
        if removed:
            reasons.append(f"{rule}: required scenarios removed since base: {', '.join(sorted(removed))}")
            spec = specs[rule] = replace(spec, required_scenarios=(*spec.required_scenarios, *sorted(removed)))
        if not spec.required_scenarios:
            reasons.append(f"{rule}: no complete runnable pytest scenario inventory")
            inconclusive = True
            continue
        targets[rule] = (spec.verification_type.value, spec.required_scenarios)
    if not impacted:
        reasons.append("No affected rule could be established")
    plan = repo_plan.discover(root)
    checks = plan.checks
    if not checks:
        reasons.extend(plan.notes or ["No runnable checks in the project"])
        return result
    if plan.notes:
        reasons.extend(plan.notes)
        inconclusive = True

    def plain_pytest(check):
        return check.language == "python" and check.argv == [sys.executable, "-m", "pytest"]
    if len(checks) != 1 or not plain_pytest(checks[0]):
        reasons.append("The configured native plan requires a full run")
    narrow = not reasons
    print("Running affected rules" if narrow else "Running full project suite: " + "; ".join(reasons), flush=True)
    failed = False
    # If a skipped/inconclusive result is discovered only after execution,
    # perform one full retry. Keep the earlier failure or missing observation visible.
    for attempt in range(2):
        evidence = []
        incomplete_run = False
        for check in checks:
            if not plain_pytest(check):
                status = repo_plan.run_checks(root, repo_plan.Plan(plan.source, [check], []))
                failed |= bool(status)
                reasons.append(f"{check.id}: native exit {status}; per-scenario evidence unavailable")
                incomplete_run = True
                continue
            status, data = _native_pytest(root, check, targets if narrow else None, specs)
            if RETRY_WITHOUT_FILTERS in data.get("widened", []):
                narrow = False
                reasons.extend(data["widened"])
                options = data.get("retry_options")
                if options is None:
                    reasons.append("Could not distinguish pytest paths from project option values")
                    inconclusive = True
                status, data = _native_pytest(root, check, None, specs, full_options=options or [])
            failed |= status == 1
            incomplete_run |= status not in (0, 1) or not data
            if data.get("widened"):
                reasons.extend(data["widened"])
                narrow = False
            # In a full run, pre-existing native deselection still limits coverage.
            omitted = set(data.get("deselected", [])) - set(data.get("selected", []))
            if any(not narrow or any(link[0] in targets for link in data.get("links", {}).get(node, []))
                   for node in omitted):
                reasons.append("Native selection excluded cases needed for the requested scope")
                incomplete_run = True
            tests = data.get("tests", {})
            if set(data.get("selected", [])) - tests.keys():
                reasons.append("Collected pytest cases never produced an execution report")
                incomplete_run = True
            if not tests:
                incomplete_run = True
            for node, stages in sorted(tests.items()):
                file, _, suffix = node.partition("::")
                location = (Path(data["root"]) / file).resolve()
                label = str(location.relative_to(root) if location.is_relative_to(root) else location) + "::" + suffix
                state = case_outcome(stages)
                if any(phase == "call" for phase, _, _ in stages) and label not in result["executed_tests"]:
                    result["executed_tests"].append(label)
                previous = result["outcomes"].get(label, "passed")
                if previous == "passed" or state == "failed":
                    result["outcomes"][label] = state
                links = data.get("links", {}).get(node, [])
                rule_ids = sorted({sid for sid, _, _ in links})
                result["test_rules"][label] = rule_ids
                print(f"{state}: {label}" + (f" [{', '.join(rule_ids)}]" if rule_ids else ""))
                failed |= state == "failed"
                incomplete_run |= state in {"skipped", "unknown"}
                for sid, kind, scenario in links:
                    evidence.append(Evidence(sid, kind, "pytest", label, state, scenario=scenario))
        required = impacted if narrow else specs.keys()
        for sid in sorted(required):
            state, detail = reconcile_rule(specs[sid], [c for c in evidence if c.spec_id == sid], set(), None)
            if state not in {SpecStatus.PASSING, SpecStatus.SKIPPED, SpecStatus.FAILING}:
                reasons.append(f"{sid}: {detail}")
                incomplete_run = True
        if not any(value == "passed" for value in result["outcomes"].values()) and not failed:
            incomplete_run = True
        if narrow:
            try:
                stable = working_impact(root, base)
                if stable["tree_signature"] != report["tree_signature"] or stable["coverage_gaps"] != report["coverage_gaps"]:
                    incomplete_run = True
                    reasons.append("Working tree changed during execution; rerun against a stable checkout")
            except (OSError, ValueError, SyntaxError):
                incomplete_run = True
                reasons.append("Could not confirm the tested working tree")
        inconclusive |= incomplete_run
        if not (attempt == 0 and narrow and incomplete_run):
            break
        narrow = False
        print("Widening to full project suite after incomplete observations.", flush=True)
    result["scope"] = "selected" if narrow else "full"
    result["exit_code"] = 1 if failed else 2 if inconclusive else 0
    return result
