"""Trace declared change impact across revisions and a working tree."""

import ast
import hashlib
import os
import stat
import subprocess
import tomllib
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .collector import parse_spec_text
from .types import SpecRequirement

MANIFEST = "design/impact.toml"


def _git(root: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "Git command failed")
    return result.stdout


@dataclass
class Snapshot:
    commit: str
    files: dict[str, tuple[str, str]]
    rules: dict[str, SpecRequirement]
    edges: set[tuple[str, str]]  # dependency -> consumer
    closed_files: set[str] = field(default_factory=set)


def _spec_file(path: str) -> bool:
    return (path.startswith(("design/features/", "design/specs/"))
            and path.endswith(".md") and not Path(path).name.startswith("_"))


def _manifest(content: bytes) -> tuple[set[tuple[str, str]], set[str]]:
    config = tomllib.loads(content.decode())
    table = config.get("depends_on")
    if set(config) - {"depends_on", "closed_files"} or not isinstance(table, dict):
        raise ValueError(f"{MANIFEST}: expected a [depends_on] table")
    edges = set()
    for consumer, inputs in table.items():
        if (not consumer.strip() or not isinstance(inputs, list)
                or not all(isinstance(v, str) and v.strip() for v in inputs)):
            raise ValueError(f"{MANIFEST}: {consumer!r} needs a list of dependency names")
        edges.update((source, consumer) for source in inputs)
    closed = config.get("closed_files", [])
    if not isinstance(closed, list) or not all(isinstance(path, str) and path for path in closed):
        raise ValueError(f"{MANIFEST}: closed_files must be an array of project-relative filenames")
    return edges, set(closed)


def _snapshot(root: Path, ref: str, blob: Callable[[str], bytes]) -> Snapshot:
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()
    files = {}
    for record in _git(root, "ls-tree", "-rz", commit, "--", ".").split(b"\0"):
        if not record:
            continue
        metadata, name = record.split(b"\t", 1)
        mode, _, oid = metadata.decode().split()
        path = os.fsdecode(name)
        files[path] = mode, oid
    return _read_snapshot(commit, files, blob)


def _read_snapshot(commit, files, blob):
    rules, edges, closed = {}, set(), set()
    for path, (mode, oid) in files.items():
        if mode not in {"100644", "100755"}:
            continue
        if path == MANIFEST:
            edges, closed = _manifest(blob(oid))
        elif _spec_file(path):
            for rule in parse_spec_text(blob(oid).decode(), Path(path), include_related_issues=False):
                if rule.id in rules:
                    raise ValueError(f"{commit}: duplicate requirement ID {rule.id}")
                rules[rule.id] = rule
    return Snapshot(commit, files, rules, edges, closed)


def _entities(content: bytes) -> dict[str, list[str]]:
    """Fingerprint file-level declarations; include class methods and module setup."""
    tree = ast.parse(content)
    entities = defaultdict(list)
    declarations = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    for node in tree.body:
        name = node.name if isinstance(node, declarations) else "<module>"
        entities[name].append(ast.dump(node))
        if isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, declarations):
                    entities[f"{name}.{member.name}"].append(ast.dump(member))
    return entities


def _paths(
    start: tuple[str, ...], consumers: dict[str, set[str]], rules: dict[str, SpecRequirement],
) -> Iterator[tuple[str, ...]]:
    """One shortest declared path from this change to each reachable rule."""
    queue = deque([start])
    seen = {start[-1]}
    while queue:
        path = queue.popleft()
        last = path[-1]
        if last in rules:
            yield path
        for consumer in sorted(consumers[last]):
            if consumer not in seen:
                seen.add(consumer)
                queue.append((*path, consumer))


def explain_impact(root: Path, base: str, head: str = "HEAD") -> dict:
    """Inspect committed blobs only. This report never authorizes skipping a check."""
    @lru_cache(maxsize=32)
    def blob(oid):
        return _git(root, "cat-file", "blob", oid)

    old = _snapshot(root, base, blob)
    new = _snapshot(root, head, blob)
    return _compare(old, new, blob, for_execution=False)


def _compare(old: Snapshot, new: Snapshot, blob, *, for_execution: bool) -> dict:
    snapshots = {"base": old, "head": new}
    starts = {"base": set(), "head": set()}
    gaps = set()
    changes = sorted(p for p in old.files.keys() | new.files.keys()
                     if old.files.get(p) != new.files.get(p))
    if for_execution:
        for path in changes:
            if path not in old.closed_files or path not in new.closed_files:
                gaps.add(f"{path}: downstream map is not declared complete in both trees")
            if path == MANIFEST:
                gaps.add(f"{path}: dependency declarations changed")
    for side, snapshot in snapshots.items():
        if for_execution:
            for path in changes:
                if path in snapshot.files and snapshot.files[path][0] not in {"100644", "100755"}:
                    gaps.add(f"{side}: {path} is opaque")
            # File-level execution includes all mapped entities, including declarations
            # whose relative ordering can change without changing their own AST.
            for dependency, _ in snapshot.edges:
                if dependency.split("::", 1)[0] in changes:
                    starts[side].add((dependency,))
        if MANIFEST not in snapshot.files:
            gaps.add(f"{side}: no {MANIFEST} dependency declarations")
        elif snapshot.files[MANIFEST][0] not in {"100644", "100755"}:
            gaps.add(f"{side}: {MANIFEST} is not a regular file")
        for edge in snapshot.edges - (new.edges if side == "base" else old.edges):
            starts[side].add(edge)
    for path in changes:
        if path == MANIFEST:
            continue
        entities = {}
        for side, snapshot in snapshots.items():
            if path not in snapshot.files:
                entities[side] = {}
                continue
            mode, oid = snapshot.files[path]
            starts[side].add((path,))
            if _spec_file(path):
                for rule in snapshot.rules.values():
                    if rule.source_file == Path(path):
                        starts[side].add((path, rule.id))
            if not path.endswith(".py"):
                continue
            if mode not in {"100644", "100755"}:
                gaps.add(f"{side}: {path} is not a regular file; entity coverage unknown")
                continue
            try:
                entities[side] = _entities(blob(oid))
            except (SyntaxError, ValueError, UnicodeError, RecursionError):
                gaps.add(f"{side}: could not parse {path}; entity coverage unknown")
        for side, local in entities.items():
            other = entities.get("base" if side == "head" else "head")
            for symbol, fingerprint in local.items():
                # An opaque counterpart leaves every readable declaration potentially affected.
                if other is None or other.get(symbol) != fingerprint:
                    starts[side].add((f"{path}::{symbol}",))

    rows = defaultdict(list)
    for side, snapshot in snapshots.items():
        consumers = defaultdict(set)
        for source, consumer in snapshot.edges:
            consumers[source].add(consumer)
        if for_execution:
            # A successful branch must not hide a sibling with no rule at its end.
            productive = set(snapshot.rules)
            inputs = defaultdict(set)
            for source, consumer in snapshot.edges:
                inputs[consumer].add(source)
            frontier = list(productive)
            while frontier:
                for dependency in inputs[frontier.pop()] - productive:
                    productive.add(dependency)
                    frontier.append(dependency)
            seen = set()
            frontier = [start[-1] for start in starts[side]]
            while frontier:
                node = frontier.pop()
                if node in seen:
                    continue
                seen.add(node)
                for child in consumers[node]:
                    if child not in productive:
                        gaps.add(f"{side}: branch {node} -> {child} has no known downstream rule")
                    frontier.append(child)
        explained_files = set()
        whole_file_paths = set()
        unknown = set()
        for start in sorted(starts[side]):
            paths = list(_paths(start, consumers, snapshot.rules))
            if not paths:
                unknown.add(start[-1])
            for path in paths:
                rows[path[-1]].append({"revision": side, "path": list(path)})
                source_file = path[0].split("::", 1)[0]
                explained_files.add(source_file)
                if start == (source_file,):
                    whole_file_paths.add(source_file)
        for node in unknown - explained_files:
            # An explicit whole-file dependency covers changed declarations inside it.
            if node.split("::", 1)[0] in whole_file_paths:
                continue
            gaps.add(f"{side}: no declared path from {node} to a rule")

    affected = []
    for rule_id, paths in sorted(rows.items()):
        previous, current = old.rules.get(rule_id), new.rules.get(rule_id)
        affected.append({
            "rule_id": rule_id,
            "required_scenarios": list(current.required_scenarios) if current else [],
            "previous_required_scenarios": list(previous.required_scenarios) if previous else [],
            "present_in_head": current is not None,
            "paths": paths,
        })
    return {
        "base": old.commit, "head": new.commit, "changed_files": changes,
        "affected_rules": affected, "coverage_gaps": sorted(gaps),
        "coverage": "Project subtree only. Python declarations and explicit effect, file and rule dependencies. External services and undeclared dependencies are unknown.",
        "verification_scope": "full-suite",
    }


def changed_files(root: Path, base: str) -> list[str]:
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").strip().decode()
    tracked = _git(root, "diff", "--relative", "--no-ext-diff", "--no-renames", "--name-only", "-z", commit, "--", ".")
    untracked = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", ".")
    return sorted({os.fsdecode(name) for name in (tracked + untracked).split(b"\0") if name})


def working_impact(root: Path, base: str) -> dict:
    """Compare committed base blobs with precisely the working files to be tested."""
    live = {}

    @lru_cache(maxsize=32)
    def blob(key):
        return live[key] if key in live else _git(root, "cat-file", "blob", key)

    old = _snapshot(root, base, blob)
    files = dict(old.files)
    changes = changed_files(root, old.commit)
    inventory = {os.fsdecode(name) for name in
                 _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ".").split(b"\0")}
    for name in changes:
        path = root / name
        files.pop(name, None)
        if name not in inventory:
            continue
        try:
            mode = path.lstat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            continue
        if path.resolve() != path or not stat.S_ISREG(mode):
            files[name] = ("opaque", name)
            continue
        if name == MANIFEST or _spec_file(name) or name.endswith(".py"):
            contents = path.read_bytes()
            key = "working:" + hashlib.sha256(contents).hexdigest()
            live[key] = contents
        else:
            with path.open("rb") as stream:
                key = "working:" + hashlib.file_digest(stream, "sha256").hexdigest()
        files[name] = ("100755" if mode & stat.S_IXUSR else "100644", key)
    current = _read_snapshot("working-tree", files, blob)
    report = _compare(old, current, blob, for_execution=True)
    report["tree_signature"] = hashlib.sha256(repr(sorted(files.items())).encode("utf-8", "surrogateescape")).hexdigest()
    repo_root = Path(os.fsdecode(_git(root, "rev-parse", "--show-toplevel")).strip()).resolve()
    report["outside_files"] = []
    if repo_root != root:
        prefix = root.relative_to(repo_root).as_posix() + "/"
        outside = [name for name in changed_files(repo_root, old.commit) if not name.startswith(prefix)]
        if outside:
            report["outside_files"] = outside
            report["coverage_gaps"].append("Changes outside the configured project: " + ", ".join(outside))
    return report
