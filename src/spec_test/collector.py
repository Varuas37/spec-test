"""Collect specifications from markdown files."""

import re
from pathlib import Path
from typing import Iterator, Optional

from .evidence import is_scenario_name
from .types import RelatedIssue, SpecRequirement, VerificationType

# Pattern: **SPEC-001**: Description
# Or: - **SPEC-001**: Description
# Or with tags: **SPEC-001** [SKIP]: Description
# Or with multiple tags: **SPEC-001** [manual] [SKIP]: Description
SPEC_PATTERN = re.compile(
    r"^\s*(?:[-*+]\s+)?\*\*([A-Z][A-Z0-9]*-\d+)\*\*"  # **SPEC-001**
    r"((?:\s*\[\w+\])*)"  # Optional tags like [manual] [SKIP]
    r":\s*(.+?)$",  # : Description
    re.MULTILINE,
)

MODEL_RULE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*#[A-Za-z][A-Za-z0-9_]*")

# Pattern to extract individual tags
TAG_PATTERN = re.compile(r"\[(\w+)\]")

# Pattern: - [ISSUE-001: Title](path/to/issue.md)
# Or: - [Title](path/to/issue.md)
ISSUE_LINK_PATTERN = re.compile(
    r"-\s*\[([^\]]+)\]\(([^)]+\.md)\)",  # - [Title](path.md)
    re.MULTILINE,
)


def collect_specs(
    specs_dir: str | Path | None = None,
    *,
    project_root: Path = Path("."),
    parse_errors: list[str] | None = None,
) -> list[SpecRequirement]:
    """Read canonical feature rules and legacy specs, or only an explicit directory.

    If parse_errors is supplied, append file diagnostics and skip malformed files.
    """
    roots = [project_root / specs_dir] if specs_dir is not None else [
        project_root / "design/features", project_root / "design/specs"
    ]
    specs: dict[str, SpecRequirement] = {}
    for root in roots:
        for path in sorted(root.glob("**/*.md")):
            if path.name.startswith("_"):
                continue
            parsed: Iterator[SpecRequirement] | list[SpecRequirement]
            if parse_errors is None:
                parsed = _parse_spec_file(path)
            else:
                try:
                    parsed = list(_parse_spec_file(path))
                except UnicodeDecodeError as exc:
                    parse_errors.append(f"{path}: {exc}")
                    continue
                except ValueError as exc:
                    parse_errors.append(str(exc))
                    continue
            for spec in parsed:
                if spec.id in specs:
                    old = specs[spec.id]
                    raise ValueError(
                        f"Duplicate requirement ID: {spec.id} at {old.source_file}:{old.source_line}"
                        f" and {path}:{spec.source_line}"
                    )
                specs[spec.id] = spec
    return list(specs.values())


def _parse_spec_file(file_path: Path) -> Iterator[SpecRequirement]:
    return parse_spec_text(file_path.read_text(encoding="utf-8"), file_path)


def parse_spec_text(content: str, file_path: Path, *, include_related_issues: bool = True) -> Iterator[SpecRequirement]:
    """Read domain rules from a working file or a historical Git blob."""
    lines = content.split("\n")

    # Keep source positions while hiding fenced examples from both parsers.
    fence = None
    for index, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence is not None:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
            lines[index] = "<!-- fenced example -->"
        elif marker:
            fence = marker[1]
            lines[index] = "<!-- fenced example -->"

    related_issues = _extract_related_issues("\n".join(lines), file_path) if include_related_issues else []
    scenario_line = re.compile(r"^\s*Required scenarios\s*:\s*(.*?)\s*$", re.I)
    model_line = re.compile(r"^\s*Model rules\s*:\s*(.*?)\s*$", re.I)
    bound_lines: set[int] = set()
    for line_num, line in enumerate(lines, 1):
        if scenario_line.fullmatch(line) and line_num not in bound_lines:
            raise ValueError(f"{file_path}:{line_num}: duplicate or orphan required scenarios declaration")
        if model_line.fullmatch(line) and line_num not in bound_lines:
            raise ValueError(f"{file_path}:{line_num}: duplicate or orphan model rules declaration")
        match = SPEC_PATTERN.search(line)
        if not match:
            continue

        spec_id = match.group(1)
        tags_str = match.group(2)
        description = match.group(3).strip()

        # Parse tags
        tags = TAG_PATTERN.findall(tags_str) if tags_str else []
        tags_lower = [t.lower() for t in tags]

        # Determine verification type (priority: skip > manual > test)
        if {"skip", "future"} & set(tags_lower):
            verification_type = VerificationType.SKIP
        elif {"manual", "ai_review"} & set(tags_lower):
            verification_type = VerificationType.MANUAL
        elif "provable" in tags_lower:
            verification_type = VerificationType.PROOF
        elif "model" in tags_lower:
            verification_type = VerificationType.MODEL
        elif "property" in tags_lower:
            verification_type = VerificationType.PROPERTY
        else:
            verification_type = VerificationType.TEST

        scenarios = ()
        model_rules = ()
        next_line = line_num
        while True:
            while next_line < len(lines) and not lines[next_line].strip():
                next_line += 1
            if next_line >= len(lines):
                break
            bound = next_line + 1
            if not scenarios and (declaration := scenario_line.fullmatch(lines[next_line])):
                scenarios = tuple(name.strip() for name in declaration[1].split(","))
                if not all(is_scenario_name(name) for name in scenarios) or len(set(scenarios)) != len(scenarios):
                    raise ValueError(f"{file_path}:{bound}: expected distinct kebab-case required scenarios")
            elif not model_rules and (declaration := model_line.fullmatch(lines[next_line])):
                model_rules = tuple(name.strip() for name in declaration[1].split(","))
                if (
                    not all(MODEL_RULE.fullmatch(name) for name in model_rules)
                    or len(set(model_rules)) != len(model_rules)
                ):
                    raise ValueError(f"{file_path}:{bound}: expected distinct model rules as document#Invariant")
                if verification_type != VerificationType.MODEL:
                    raise ValueError(f"{file_path}:{bound}: model rules belong to a [model] requirement")
            else:
                break
            bound_lines.add(bound)
            next_line += 1

        if scenarios and model_rules:
            raise ValueError(
                f"{file_path}:{line_num}: a [model] requirement names model rules, not scenarios; "
                "put scenarios on the rule for the code"
            )
        yield SpecRequirement(
            id=spec_id,
            description=description,
            source_file=file_path,
            source_line=line_num,
            verification_type=verification_type,
            related_issues=related_issues,
            required_scenarios=scenarios,
            model_rules=model_rules,
            review_notes=_review_notes(lines, line_num) if "ai_review" in tags_lower else None,
        )


def _review_notes(lines: list[str], source_line: int) -> Optional[str]:
    # The first line following the declaration may carry the author's review hint.
    if source_line < len(lines):
        note = re.fullmatch(r"\s*<!--\s*ai:\s*(.*?)\s*-->\s*", lines[source_line])
        if note:
            return note.group(1)
    return None


def _extract_related_issues(content: str, file_path: Path) -> list[RelatedIssue]:
    """Extract related issue references from a spec file.

    Looks for a "Related Issue" or "Related Issues" section and extracts
    markdown links to issue files.
    """
    issues = []

    # Find the Related Issue(s) section
    # Match "## Related Issue" or "## Related Issues"
    section_pattern = re.compile(
        r"##\s*Related\s+(?:Issues?|Features?)\s*\n((?:.*\n)*?)(?=\n##|\Z)",
        re.IGNORECASE,
    )

    section_match = section_pattern.search(content)
    if not section_match:
        return issues

    section_content = section_match.group(1)

    # Extract all markdown links in the section
    for match in ISSUE_LINK_PATTERN.finditer(section_content):
        title = match.group(1)
        rel_path = match.group(2)

        # Resolve path relative to spec file
        abs_path = (file_path.parent / rel_path).resolve()

        issues.append(RelatedIssue(
            title=title,
            path=str(abs_path),
        ))

    return issues


def collect_spec_ids(specs_dir: str | Path) -> set[str]:
    """Collect just the spec IDs (for quick lookups)."""
    return {spec.id for spec in collect_specs(specs_dir)}
