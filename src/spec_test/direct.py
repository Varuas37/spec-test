"""Execute the native verification symbols named by a direct file-to-rule trace."""

import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from . import repo_plan
from .impact import changed_files
from .runner import run_test_receipts
from .trace import TraceLink, build_trace


def _runner_root(root: Path, file: Path, language: str, plan: repo_plan.Plan) -> Path:
    if plan.source == repo_plan.CONFIG:
        candidates = [c for c in plan.checks if c.language == language and file.is_relative_to(root / c.cwd)]
        if len(candidates) != 1:
            raise ValueError(f"No unique configured {language} runner for {file.relative_to(root)}")
        check, = candidates
        allowed = ([sys.executable, "-m", "pytest"],) if language == "python" else (
            ["npm", "test"], ["pnpm", "test"], ["yarn", "test"], ["bun", "run", "test"])
        if check.argv not in allowed:
            raise ValueError(f"Cannot selectively invoke configured command {check.id}")
        return root / check.cwd
    if language == "typescript":
        for directory in (file.parent, *file.parent.parents):
            if directory.is_relative_to(root) and (directory / "package.json").is_file():
                return directory
        raise ValueError(f"No package.json for {file.relative_to(root)}")
    return root


def _vitest(directory: Path, file: Path, links: list[TraceLink]) -> list[tuple[str, str]]:
    package = json.loads((directory / "package.json").read_text(encoding="utf-8"))
    scripts = package.get("scripts", {})
    if scripts.get("test") != "vitest run" or "pretest" in scripts or "posttest" in scripts:
        raise ValueError("Only a plain vitest run script can be narrowed")
    adapter = Path(__file__).with_name("direct-vitest.mjs")
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "result.json"
        proc = subprocess.run(["node", str(adapter), str(file), str(output)], cwd=directory,
                              input=json.dumps([{"id": link.spec_id, "symbol": link.symbol} for link in links]),
                              text=True, check=False)
        if not output.is_file() or proc.returncode not in (0, 1):
            raise ValueError(f"Vitest did not complete its selective run (exit {proc.returncode})")
        results = json.loads(output.read_text(encoding="utf-8"))
        if not results:
            raise ValueError("Vitest returned no target observations")
        if proc.returncode and not any(state == "failed" for _, state in results):
            results.append(["Vitest session", "unknown"])
        return results


def run_direct(root: Path, base: str, indexes: list[Path]) -> int:
    changed = changed_files(root, base)
    if not changed:
        print("No changed files. No tests ran.")
        return 2
    try:
        trace = build_trace(None, indexes, [], project_root=root, allow_empty=True)
    except (OSError, ValueError) as exc:
        for path in changed:
            print(f"Unresolved: {path} (invalid or unavailable trace index)")
        raise ValueError(f"No tests ran: {exc}") from exc

    selected = defaultdict(set)
    unmapped = set(changed)
    for rule in trace["requirements"]:
        links = [TraceLink(**row) for row in rule["links"]]
        for source in links:
            if source.file not in changed:
                continue
            destinations = [source] if source.role == "verifies" else [
                link for link in links if link.role == "verifies" and link.language == source.language]
            for target in destinations:
                selected[target].add(source.file)
                unmapped.discard(source.file)
    for path in sorted(unmapped):
        print(f"Unmapped: {path}")
    if not selected:
        print("No directly linked tests ran.")
        return 2

    plan = repo_plan.discover(root)
    python = defaultdict(lambda: defaultdict(list))
    typescript = defaultdict(list)
    incomplete = bool(unmapped)
    failed = False
    for link, sources in sorted(selected.items()):
        print(f"Selected {link.file}::{link.symbol} <- {link.spec_id} <- {', '.join(sorted(sources))}", flush=True)
        file = root / link.file
        try:
            if file.resolve() != file or not file.is_file():
                raise ValueError("target is absent or is a symlink")
            if link.language == "python" and re.fullmatch(r"(?:\w+::)?\w+", link.symbol) and file.suffix == ".py":
                directory = _runner_root(root, file, link.language, plan)
                python[directory][f"{file.relative_to(directory)}::{link.symbol}"].append(link.spec_id)
            elif link.language == "typescript" and link.symbol.startswith(("specTest: ", "specProperty: ")):
                directory = _runner_root(root, file, link.language, plan)
                typescript[directory, file].append(link)
            else:
                raise ValueError(f"unqualified {link.language} verification symbol")
        except ValueError as exc:
            print(f"Incomplete: {link.file}::{link.symbol}: {exc}")
            incomplete = True

    for directory, nodes in python.items():
        cases = {}
        outcomes = run_test_receipts(list(nodes), cwd=directory, observed_cases=cases, direct_rules=nodes)
        for name, (status, detail) in outcomes.items():
            print(f"{status}: {directory.relative_to(root) / name}")
            for case, outcome in cases.get(name, []):
                if case != name.split("::", 1)[1]:
                    print(f"  {outcome}: {directory.relative_to(root) / name.split('::', 1)[0]}::{case}")
            if detail:
                print(detail)
            incomplete |= status != "passed"
            failed |= status == "failed"
    for (directory, file), links in typescript.items():
        try:
            results = _vitest(directory, file, links)
            for name, status in results:
                print(f"{status}: {file.relative_to(root)}::{name}")
                incomplete |= status != "passed"
                failed |= status == "failed"
        except (OSError, ValueError) as exc:
            print(f"Incomplete: {file.relative_to(root)}: {exc}")
            incomplete = True
    if failed:
        return 1
    return 2 if incomplete else 0
