"""Versioned receipts from verification backends; receipts are not attestations."""

import json
import os
import subprocess
import tempfile
import re
from dataclasses import asdict, dataclass
from pathlib import Path

KINDS = {"test", "property", "implementation-proof", "model-proof"}
STATUSES = {"passed", "failed", "skipped", "unknown"}


def is_scenario_name(name: object) -> bool:
    return isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", name) is not None


@dataclass(frozen=True)
class Evidence:
    spec_id: str
    kind: str
    runner: str
    name: str
    status: str
    details: object = None
    scenario: str | None = None
    source_revision: str | None = None

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.spec_id, self.kind, self.runner, self.name)


def clean_revision(paths: set[Path]) -> str | None:
    """Return the clean Git revision when all participating files belong to it."""
    if not paths:
        return None
    files = sorted({p.resolve() for p in paths})
    directory = os.path.commonpath([p.parent for p in files])
    def git(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", "-C", directory, "--literal-pathspecs", *args], capture_output=True, text=True, check=False,
            )
        except OSError:
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    if git("status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none") != "":
        return None
    if git("ls-files", "--error-unmatch", "--", *(str(p) for p in files)) is None:
        return None
    return git("rev-parse", "--verify", "HEAD")


def ancestor_ages(directory: Path, head: str, revisions: set[str], max_hours: float,
                  unseen: set[str] | None = None) -> dict[str, int]:
    unseen = set() if unseen is None else unseen
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(directory), *args], capture_output=True, text=True, check=False)

    def committed(revision: str) -> int | None:
        result = git("show", "-s", "--format=%ct", f"{revision}^{{commit}}")
        return int(result.stdout.strip()) if result.returncode == 0 and result.stdout.strip().isdigit() else None

    full = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
    if max_hours < 0 or not full.fullmatch(head):
        raise ValueError("Ancestor evidence needs a full head revision and a nonnegative age")
    head_time = committed(head)
    ages = {}
    for revision in sorted(revisions - {head}):
        if head_time is None or not full.fullmatch(revision):
            continue
        time = committed(revision)
        if time is None:
            unseen.add(revision)
            continue
        if git("merge-base", "--is-ancestor", revision, head).returncode != 0:
            if git("rev-parse", "--is-shallow-repository").stdout.strip() == "true":
                unseen.add(revision)
            continue
        if 0 <= head_time - time <= max_hours * 3600:
            ages[revision] = head_time - time
    return ages


def load_evidence(path: Path, *, expected_revision: str | None = None) -> list[Evidence]:
    """Read a trusted runner's local receipt. Malformed or empty input is not green."""
    record = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(record, dict)
        or type(record.get("schema_version")) is not int
        or record["schema_version"] != 1
        or not isinstance(record.get("checks"), list)
        or not record["checks"]
    ):
        raise ValueError(f"{path}: expected nonempty evidence schema version 1")
    revision = record.get("source_revision")
    checks = []
    for row in record["checks"]:
        fields = ("spec_id", "kind", "runner", "name", "status")
        if not isinstance(row, dict) or any(
            not isinstance(row.get(field), str) or not row[field].strip() for field in fields
        ):
            raise ValueError(f"{path}: invalid evidence check")
        if (
            not re.fullmatch(r"[A-Z][A-Z0-9]*-\d+", row["spec_id"])
            or row["kind"] not in KINDS
            or row["status"] not in STATUSES
        ):
            raise ValueError(f"{path}: invalid spec ID, evidence kind or check status")
        if "scenario" in row and not is_scenario_name(row["scenario"]):
            raise ValueError(f"{path}: invalid scenario name")
        pin = row.get("source_revision", revision)
        if pin is not None and (not isinstance(pin, str) or not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", pin)):
            raise ValueError(f"{path}: source_revision must be a full Git object ID")
        if revision is not None and pin != revision:
            raise ValueError(f"{path}: check and receipt source revisions disagree")
        if expected_revision is not None and pin != expected_revision:
            raise ValueError(f"{path}: receipt must identify source revision {expected_revision}")
        checks.append(Evidence(
            *(row[field] for field in fields), details=row.get("details"),
            scenario=row.get("scenario"), source_revision=pin,
        ))
    require_unique(checks)
    return checks


def require_unique(checks: list[Evidence]) -> None:
    seen = set()
    for check in checks:
        if check.key in seen:
            raise ValueError(f"Duplicate evidence: {check.key}")
        seen.add(check.key)


def write_evidence(path: Path, checks: list[Evidence]) -> None:
    require_unique(checks)
    rows = []
    for check in checks:
        row = asdict(check)
        for field in ("scenario", "source_revision"):
            if row[field] is None:
                del row[field]
        rows.append(row)
    record = {"schema_version": 1, "checks": rows}
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(record, stream, indent=2)
            stream.write("\n")
            stream.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
