"""Turn a model checker's baseline and negative-control report into model-proof evidence."""

import json
from pathlib import Path

from .collector import collect_specs
from .evidence import Evidence, require_unique
from .junit import _REVISION


def _rows(report: dict, key: str) -> list[dict]:
    rows = report.get(key, [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Model report field {key!r} must be a list of objects")
    return rows


def _judge(binding: str, baselines: dict[str, dict], controls: list[dict]) -> tuple[str, str]:
    document, rule = binding.split("#", 1)
    baseline = baselines.get(document)
    if baseline is None:
        return "unknown", f"{document} was not checked"
    if baseline.get("state") == "broke":
        return "failed", f"{document} broke in its unmodified model"
    if baseline.get("state") != "passed":
        return "unknown", f"{document} did not finish: {baseline.get('state')}"
    held = baseline.get("held")
    if not isinstance(held, list) or rule not in held:
        return "unknown", f"{rule} was not among the rules {document} checked"
    caught = [
        row.get("name") for row in controls
        if row.get("document") == document and row.get("ok") is True and row.get("state") == "broke"
        and isinstance(row.get("expected"), list) and rule in row["expected"]
        and isinstance(row.get("broke"), list) and rule in row["broke"]
    ]
    if not caught:
        return "unknown", f"No negative control broke {rule}, so the rule may hold vacuously"
    return "passed", f"Held in {document}; broken by control: {caught[0]}"


def model_receipt(report_path: Path, revision: str | None, *, specs_dir: Path | None = None,
                  project_root: Path = Path("."), runner: str = "tlc") -> list[Evidence]:
    if revision is not None and not _REVISION.fullmatch(revision):
        raise ValueError("--revision must be a full Git object ID")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        raise ValueError(f"{report_path}: expected a model report object")
    baselines: dict[str, dict] = {}
    for row in _rows(report, "baselines"):
        if not isinstance(row.get("document"), str) or row["document"] in baselines:
            raise ValueError(f"{report_path}: baselines need one row per document")
        baselines[row["document"]] = row
    controls = _rows(report, "results")
    checks = [
        Evidence(spec.id, "model-proof", runner, binding, *_judge(binding, baselines, controls),
                 source_revision=revision)
        for spec in collect_specs(specs_dir, project_root=project_root)
        for binding in spec.model_rules
    ]
    if not checks:
        raise ValueError("No requirement declares Model rules; nothing to record")
    require_unique(checks)
    return checks
