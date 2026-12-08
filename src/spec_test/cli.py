"""Command-line interface for spec-test."""

import hashlib
import json
import re
import shutil
import stat
import subprocess
import sys
from importlib import import_module, resources
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel

from . import __version__, repo_plan
from .collector import collect_specs
from .evidence import Evidence, load_evidence, write_evidence
from .prover import (
    ProofResult,
    Z3_AVAILABLE,
    get_provable_registry,
    verify_function,
)
from .reporter import Reporter
from .runner import discover_spec_test_groups
from .trace import build_trace
from .types import SpecStatus, VerificationType
from .verification_scope import reviewed_gaps
from .verifier import SpecVerifier

app = typer.Typer(
    name="spec-test",
    help="Make AI-generated code trustworthy through mathematical verification",
)
console = Console()


def version_callback(value: bool):
    """Display version and exit."""
    if value:
        console.print(f"spec-test version {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        help="Show version and exit",
        callback=version_callback,
        is_eager=True,
    ),
):
    """spec-test: Make AI-generated code trustworthy through mathematical verification."""
    pass


@app.command()
def trace(
    index: list[Path] = typer.Option(..., "--index", help="Versioned source annotation index (repeatable)"),
    specs_dir: Optional[Path] = typer.Option(None, "--specs"),
    required: Optional[list[str]] = typer.Option(None, "--require", help="Required spec ID"),
) -> None:
    """List source links for requirements. Trace links are not verification evidence."""
    try:
        result = build_trace(specs_dir, index, required or [])
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result, indent=2))


def _refuse_foreign_receipts(paths: list[Path], checks: dict[Path, list], revision: str, verifier, hours: float) -> None:
    if all(check.source_revision == revision for path in paths for check in checks[path]):
        return
    if verifier.revision != revision:
        raise ValueError(
            f"--ancestor-evidence-hours verifies the tree at {revision}, "
            f"not {verifier.revision or 'an unclean or unpinned tree'}"
        )
    allowed = {revision, *verifier.ancestors}
    for path in paths:
        if any(check.source_revision not in allowed for check in checks[path]):
            raise ValueError(
                f"{path}: receipt must identify source revision {revision} "
                f"or an ancestor committed at most {hours:g} hours earlier"
            )


@app.command()
def verify(
    specs_dir: Optional[Path] = typer.Option(
        None,
        "--specs",
        "-s",
        help="Read only this directory (default: design/features and design/specs)",
    ),
    tests_dir: Path = typer.Option(
        Path("tests"),
        "--tests",
        "-t",
        help="Directory containing test files",
    ),
    source_dir: Optional[Path] = typer.Option(
        None,
        "--source",
        help="Source directory for coverage (e.g., src/mypackage)",
    ),
    output: Optional[Path] = typer.Option(
        None,
        "--output",
        "-o",
        help="Output markdown report to file",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Verbose output",
    ),
    fail_on_missing: bool = typer.Option(
        True,
        "--fail-on-missing/--no-fail-on-missing",
        help="Exit with error if specs are missing tests",
    ),
    coverage: bool = typer.Option(
        False,
        "--coverage",
        "-c",
        help="Run with code coverage analysis",
    ),
    coverage_threshold: int = typer.Option(
        80,
        "--coverage-threshold",
        help="Minimum coverage percentage required (default: 80)",
    ),
    proofs: bool = typer.Option(
        False,
        "--proofs",
        "-p",
        help="Run Z3 formal proof verification on @provable functions",
    ),
    proof_module: Optional[list[str]] = typer.Option(
        None, "--proof-module", help="Import a trusted module containing proofs (repeatable)"
    ),
    fail_on_unknown: bool = typer.Option(
        False, "--fail-on-unknown", help="Fail if any requested proof is unknown or skipped"
    ),
    receipts: Optional[list[Path]] = typer.Option(
        None, "--evidence", help="Load a trusted native runner receipt (repeatable)"
    ),
    evidence_output: Optional[Path] = typer.Option(
        None, "--evidence-output", help="Write all observed checks as JSON"
    ),
    scope: Optional[Path] = typer.Option(
        None, "--scope", help="Reviewed TOML deferrals; still reports every requirement"
    ),
    evidence_revision: Optional[str] = typer.Option(
        None, "--evidence-revision", help="Require every imported check to identify this source revision"
    ),
    ancestor_hours: Optional[float] = typer.Option(
        None, "--ancestor-evidence-hours", min=0,
        help="Also count scenario evidence from an ancestor whose commit is at most HOURS before the verified revision's (needs that history in the clone)",
    ),
    require_issues: bool = typer.Option(
        False, "--require-features", "--require-issues", "--check-issues", help="Require feature ownership or valid local planning links"
    ),
):
    """
    Verify all specifications have passing tests.

    Reads specs from markdown files, discovers @spec decorated tests,
    runs tests, and reports spec coverage. Optionally checks code coverage.
    """
    if scope is not None and not fail_on_missing:
        raise typer.BadParameter("--scope requires strict missing-evidence checks")
    if not proofs and (proof_module or fail_on_unknown):
        raise typer.BadParameter("Proof options require --proofs")
    if proofs:
        if not Z3_AVAILABLE:
            console.print("Z3 is not installed. Install with: pip install 'spec-test[z3]'")
            raise typer.Exit(code=4)
        for module_name in proof_module or []:
            try:
                import_module(module_name)
            except Exception as exc:
                console.print(f"Cannot import proof module {module_name}: {exc}", markup=False)
                raise typer.Exit(code=4) from exc
        if not get_provable_registry():
            console.print("No proofs registered. Use --proof-module with an importable module.")
            raise typer.Exit(code=4)

    verifier = SpecVerifier(
        specs_dir=specs_dir,
        tests_dir=tests_dir,
    )

    parse_errors: list[str] = []
    try:
        if evidence_revision is not None and ancestor_hours is not None and not re.fullmatch(
                r"(?:[a-f0-9]{40}|[a-f0-9]{64})", evidence_revision):
            raise ValueError("--evidence-revision must be a full Git object ID")
        pinned_here = None if ancestor_hours is not None else evidence_revision
        loaded = {path: load_evidence(path, expected_revision=pinned_here) for path in receipts or []}
        external = [check for checks in loaded.values() for check in checks]
        proof_checks = _run_proofs(verbose) if proofs else []
        report = verifier.verify(
            verbose=verbose, evidence=tuple(external + proof_checks), parse_errors=parse_errors,
            ancestor_hours=ancestor_hours,
        )
        if evidence_revision is not None and ancestor_hours is not None:
            _refuse_foreign_receipts(list(loaded), loaded, evidence_revision, verifier, ancestor_hours)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=5) from exc
    finally:
        for error in parse_errors:
            typer.echo(f"Parse error: {error}", err=True)
        for unseen in sorted(verifier.unseen_revisions):
            typer.echo(f"Evidence revision {unseen} is not in this clone's history, so it cannot count as an ancestor; fetch more history", err=True)

    gaps = {}
    try:
        known = {result.spec.id for result in report.results}
        named_checks = external if scope is None else external + proof_checks
        unknown_ids = sorted({check.spec_id for check in named_checks} - known)
        if unknown_ids:
            raise ValueError(f"Evidence references undefined specifications: {', '.join(unknown_ids)}")
        gaps = reviewed_gaps(scope, report) if scope is not None else {}
        if evidence_output:
            write_evidence(evidence_output, report.evidence)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc))
        if not parse_errors:
            raise typer.Exit(code=5) from exc

    bad_links = {}
    for result in report.results:
        spec = result.spec
        if not spec.has_valid_origin:
            bad_links.setdefault(str(spec.source_file), []).append(spec.id)
    for file, ids in sorted(bad_links.items()):
        console.print(
            f"Missing or broken Related Issue link in {file}: {', '.join(ids)}",
            markup=False,
        )

    reporter = Reporter()
    reporter.print_terminal(report)
    if gaps:
        console.print(
            f"Scope decision: {len(gaps)} deferred requirements are still missing evidence.",
            markup=False,
        )

    # Run coverage analysis if requested
    coverage_percent = None
    if coverage:
        coverage_percent = _run_coverage(tests_dir, source_dir, verbose)

        if coverage_percent is not None:
            status = "[green]PASS[/green]" if coverage_percent >= coverage_threshold else "[red]FAIL[/red]"
            console.print(Panel(
                f"Code Coverage: {coverage_percent:.1f}% (threshold: {coverage_threshold}%) {status}",
                title="Coverage Report",
                border_style="blue",
            ))

    proof_failures = any(
        check.status == "failed"
        or (fail_on_unknown and check.status in {"unknown", "skipped"})
        for check in proof_checks
    )

    if output:
        reporter.generate_markdown(report, output)
        console.print(f"\n[green]Report saved to {output}[/green]")

    # Exit codes
    if parse_errors or (require_issues and (bad_links or not report.results)):
        raise typer.Exit(code=5)
    if proof_failures:
        raise typer.Exit(code=4)
    if report.failing > 0:
        raise typer.Exit(code=1)
    if fail_on_missing and (report.missing > len(gaps) or report.unknown):
        raise typer.Exit(code=2)
    if coverage and (coverage_percent is None or coverage_percent < coverage_threshold):
        raise typer.Exit(code=3)


def _run_proofs(verbose: bool) -> list[Evidence]:
    """Run Z3 formal proof verification on @provable functions.

    Returns typed receipts for the combined report.
    """
    registry = get_provable_registry()

    if not registry:
        if verbose:
            console.print("[dim]No @provable functions registered[/dim]")
        return []

    results = {"proven": 0, "refuted": 0, "unknown": 0, "skipped": 0}
    outcomes = []
    checks = []

    console.print(f"\n[bold]Running Z3 Proof Verification[/bold] ({len(registry)} functions)")
    console.print()

    result_status = {
        ProofResult.PROVEN: "passed",
        ProofResult.REFUTED: "failed",
        ProofResult.UNKNOWN: "unknown",
        ProofResult.SKIPPED: "skipped",
    }
    for spec_id, info in registry.items():
        witness = None
        try:
            if info.function is None:
                result, message = ProofResult.SKIPPED, "Function not found"
            else:
                outcome = verify_function(info.function)
                result, message = outcome.result, outcome.message
                witness = outcome.counter_example
        except Exception as exc:
            result, message = ProofResult.SKIPPED, str(exc)
        outcomes.append((spec_id, info.func_name, result, message))
        results[result.value] += 1
        checks.append(Evidence(
            spec_id, "implementation-proof", "z3-python", info.full_name,
            result_status[result], {"message": message, "counterexample": witness},
        ))
        if result == ProofResult.REFUTED and witness is not None:
            console.print(f"  Counter-example: {witness}", markup=False)

    # Display results
    for spec_id, func_name, result, message in outcomes:
        if result == ProofResult.PROVEN:
            status = "[green]✓ PROVEN[/green]"
        elif result == ProofResult.REFUTED:
            status = "[red]✗ REFUTED[/red]"
        elif result == ProofResult.UNKNOWN:
            status = "[yellow]? UNKNOWN[/yellow]"
        else:
            status = "[dim]○ SKIPPED[/dim]"

        console.print(f"  {status} {spec_id}: {func_name}")
        if message and (verbose or result != ProofResult.PROVEN):
            console.print(f"    {message}", markup=False, style="dim")

    # Summary panel
    summary = f"Proven: {results['proven']} | Refuted: {results['refuted']} | Unknown: {results['unknown']} | Skipped: {results['skipped']}"

    if results["refuted"] > 0:
        border_style = "red"
    elif results["proven"] > 0 and results["unknown"] == 0 and results["skipped"] == 0:
        border_style = "green"
    else:
        border_style = "yellow"

    console.print(Panel(
        summary,
        title="Proof Verification Summary",
        border_style=border_style,
    ))

    return checks


def _run_coverage(tests_dir: Path, source_dir: Optional[Path], verbose: bool) -> Optional[float]:
    """Run pytest with coverage and return coverage percentage."""
    cmd = [
        sys.executable, "-m", "pytest",
        str(tests_dir),
        "--cov-report=term-missing",
        "--cov-report=json:.coverage.json",
    ]

    if source_dir:
        cmd.append(f"--cov={source_dir}")
    else:
        # Try to auto-detect source directory
        for candidate in ["src", "."]:
            if Path(candidate).exists():
                cmd.append(f"--cov={candidate}")
                break

    if not verbose:
        cmd.append("-q")

    try:
        result = subprocess.run(cmd, capture_output=not verbose, text=True)

        # Parse coverage from JSON report
        import json
        coverage_file = Path(".coverage.json")
        if coverage_file.exists():
            with open(coverage_file) as f:
                data = json.load(f)
                return data.get("totals", {}).get("percent_covered", 0)
    except Exception as e:
        if verbose:
            console.print(f"[yellow]Coverage analysis failed: {e}[/yellow]")

    return None


@app.command()
def list_specs(
    specs_dir: Optional[Path] = typer.Option(
        None,
        "--specs",
        "-s",
        help="Read only this directory (default: design/features and design/specs)",
    ),
    tests_dir: Path = typer.Option(Path("tests"), "--tests", "-t", help="Test discovery root"),
    show_issues: bool = typer.Option(
        False,
        "--show-issues",
        "--show-features",
        "-i",
        help="Show related issue status for each spec",
    ),
):
    """List all specifications found in spec files."""
    parse_errors: list[str] = []
    try:
        specs = collect_specs(specs_dir, parse_errors=parse_errors)
    finally:
        for error in parse_errors:
            typer.echo(f"Parse error: {error}", err=True)

    if not specs:
        console.print("[yellow]No specifications found[/yellow]")
        raise typer.Exit(code=5 if parse_errors else 0)

    # Count specs with/without issues
    with_issues = sum(
        1 for s in specs if s.has_valid_origin
    )
    without_issues = len(specs) - with_issues

    console.print(f"\n[bold]Found {len(specs)} specifications:[/bold]")
    if show_issues:
        issue_status = f"[green]{with_issues} with issues[/green]"
        if without_issues > 0:
            issue_status += f", [yellow]{without_issues} missing issues[/yellow]"
        console.print(f"  {issue_status}\n")
    else:
        console.print()

    groups = discover_spec_test_groups(tests_dir)
    for spec in sorted(specs, key=lambda s: s.id):
        console.print(f"  [cyan]{spec.id}[/cyan]: {spec.description}")
        if any(check.evidence_kind == "property" for check in groups.get(spec.id, ())):
            console.print("    [property] linked test (not run)", markup=False)
        console.print(f"    [dim]{spec.source_file}:{spec.source_line}[/dim]")

        if spec.required_scenarios:
            console.print("    Required scenarios: " + ", ".join(spec.required_scenarios), markup=False)
        if show_issues:
            if spec.feature_owned:
                console.print(f"    Feature: {spec.source_file}", markup=False)
            if spec.has_issue:
                for issue in spec.related_issues:
                    exists = issue.exists
                    status = "[green]✓[/green]" if exists else "[red]✗ not found[/red]"
                    console.print(f"    Issue: {status} {issue.title}")
            elif not spec.feature_owned:
                console.print(f"    Issue: [yellow]⚠ No related issue[/yellow]")

    console.print()
    if parse_errors:
        raise typer.Exit(code=5)


@app.command()
def check(
    spec_id: str = typer.Argument(..., help="Spec ID to check (e.g., AUTH-001)"),
    specs_dir: Optional[Path] = typer.Option(None, "--specs", "-s"),
    tests_dir: Path = typer.Option(Path("tests"), "--tests", "-t"),
):
    """Check a single specification."""
    verifier = SpecVerifier(specs_dir=specs_dir, tests_dir=tests_dir)
    result = verifier.verify_single(spec_id)

    if not result:
        console.print(f"[red]Spec {spec_id} not found[/red]")
        raise typer.Exit(code=1)

    reporter = Reporter()
    status_str = reporter._status_emoji(result.status)

    console.print(f"\n{status_str} [bold]{result.spec.id}[/bold]: {result.spec.description}")

    if result.test:
        console.print(f"  Test: [dim]{result.test.test_path}[/dim]")
    if result.error_message:
        console.print(f"  [red]{result.error_message}[/red]")
    if result.status in {SpecStatus.FAILING, SpecStatus.PENDING, SpecStatus.UNKNOWN}:
        raise typer.Exit(code=1)


@app.command("review-packet")
def review_packet(
    specs_dir: Optional[Path] = typer.Option(None, "--specs", "-s"),
    output: Path = typer.Option(..., "--output", "-o"),
):
    """Export manual/AI-assisted review inputs without calling an external service."""
    packet = []
    for requirement in collect_specs(specs_dir):
        if requirement.verification_type is not VerificationType.MANUAL:
            continue
        item = {
            "spec_id": requirement.id,
            "requirement": requirement.description,
            "source": str(requirement.source_file),
            "line": requirement.source_line,
            "issue_titles": [issue.title for issue in requirement.related_issues],
            "review_hint": requirement.review_notes,
            "status": "needs-human-review",
        }
        # Binds an external review note to the exact exported inputs, not to
        # the code under review or the reviewer's identity.
        encoded = json.dumps(item, sort_keys=True, separators=(",", ":")).encode("utf-8")
        packet.append({**item, "review_input_sha256": hashlib.sha256(encoded).hexdigest()})
    output.write_text(
        json.dumps({"schema_version": 1, "items": packet}, indent=2) + "\n",
        encoding="utf-8",
    )
    console.print(f"Prepared {len(packet)} unverified review items.")


_DEFAULT_AGENT_CONTEXT = """# Spec-test agent instructions

Write new features in `design/features/<bounded-context>/<feature>.md`. Start with **User intent**, name the domain rules, and describe the observations and assumptions under which each rule holds. Use the existing owner and retain its rule ID when changing behavior. Legacy specs, issues and architectural decisions remain linkable.

Use `spec-feature` and the Nessa `spec-test` skill to prepare the plan and its independent adversarial review. Link each required scenario to an executed check. The code reviewer uses the accepted intent, obligations, implementation and observed results. Follow `spec-review` for the handoff. Record review decisions in the feature and evidence in verification output.

```markdown
- **CART-001**: Opening a confirmed order shows the agreed price.
  Required scenarios: open-after-confirmation, open-after-price-change
```

```python
@spec("CART-001", "Retain the agreed price", scenario="open-after-price-change")
def test_agreed_price_survives_price_change():
    ...
```

Run `spec-test list-specs` to discover rules, `spec-test verify` to reconcile results and `spec-test docs export` to render feature plans in Nessa Docs. Use `spec-test plan` for native check discovery.
"""


@app.command()
def context(
    path: Path = typer.Argument(
        Path("."),
        help="Project root to search for CLAUDE.md",
    ),
):
    """
    Output CLAUDE.md content for LLM context.

    Searches for CLAUDE.md in the project root and outputs its contents.
    Useful for providing spec-test workflow instructions to AI assistants.
    """
    claude_md = path / "CLAUDE.md"

    if not claude_md.exists():
        # Try to output a default CLAUDE.md template
        console.print(
            "[yellow]No CLAUDE.md found. Here's the default spec-test context:[/yellow]\n"
        )
        console.print(_DEFAULT_AGENT_CONTEXT)
        return

    content = claude_md.read_text()
    console.print(content)


def _install_skills(path: Path) -> list[str]:
    """Install AI agent skills from the package to the project.

    Returns list of installed skill filenames.
    """
    skills_dir = path / ".claude" / "skills"
    installed = []

    # Try to find skills in package first, then fall back to project root (dev mode)
    skills_sources = []

    try:
        # Try package location first
        skills_pkg = resources.files("spec_test") / "skills"
        if skills_pkg.is_dir():
            skills_sources.append(("package", skills_pkg))
    except (TypeError, AttributeError, FileNotFoundError):
        pass

    # Fall back to src/spec_test/skills for development mode
    # __file__ is src/spec_test/cli.py
    dev_skills = Path(__file__).parent / "skills"
    if dev_skills.exists() and dev_skills.is_dir():
        skills_sources.append(("dev", dev_skills))

    if not skills_sources:
        return []

    skills_dir.mkdir(parents=True, exist_ok=True)

    # Use the first available source
    source_type, source_path = skills_sources[0]

    if source_type == "package":
        # Use importlib.resources traversable
        for skill_item in source_path.iterdir():
            # Copy skill directories (each contains SKILL.md)
            if skill_item.is_dir() and skill_item.name.startswith("spec-"):
                dest_dir = skills_dir / skill_item.name
                dest_dir.mkdir(exist_ok=True)

                # Copy SKILL.md from the skill directory
                skill_file = skill_item / "SKILL.md"
                if skill_file.exists():
                    dest_file = dest_dir / "SKILL.md"
                    dest_file.write_text(skill_file.read_text())
                    installed.append(skill_item.name)
    else:
        # Use regular Path for dev mode
        for skill_item in source_path.iterdir():
            # Copy skill directories (each contains SKILL.md)
            if skill_item.is_dir() and skill_item.name.startswith("spec-"):
                dest_dir = skills_dir / skill_item.name
                if dest_dir.exists():
                    shutil.rmtree(dest_dir)
                shutil.copytree(skill_item, dest_dir)
                installed.append(skill_item.name)

    return sorted(installed)


def _setup_git_hooks(path: Path) -> bool:
    """Set up git pre-commit hook to run spec-test verify.

    Returns True if successful, False otherwise.
    """
    git_dir = path / ".git"
    if not git_dir.exists() or not git_dir.is_dir():
        console.print("[yellow]Warning: .git directory not found. Initialize git first.[/yellow]")
        return False

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(exist_ok=True)

    pre_commit_hook = hooks_dir / "pre-commit"

    # Check if hook already exists
    if pre_commit_hook.exists():
        console.print(f"[yellow]Warning: {pre_commit_hook} already exists.[/yellow]")
        console.print("Backing up existing hook to pre-commit.backup")
        backup_path = hooks_dir / "pre-commit.backup"
        shutil.copy(pre_commit_hook, backup_path)

    # Create pre-commit hook script
    hook_script = """#!/bin/sh
# spec-test verification hook
# Prevents commits when specs are failing or missing tests

echo "Running spec-test verification..."

# Use the installed CLI, or a Python interpreter that can import it.
if command -v spec-test >/dev/null 2>&1; then
    set -- spec-test
else
    if command -v python3 >/dev/null 2>&1; then
        PYTHON=python3
    elif command -v python >/dev/null 2>&1; then
        PYTHON=python
    else
        echo "❌ Cannot find spec-test or python. Install spec-test first."
        exit 1
    fi
    if ! "$PYTHON" -c 'import importlib.util, sys; sys.exit(importlib.util.find_spec("spec_test") is None)'; then
        echo "❌ spec-test is not installed for $PYTHON. Install with: $PYTHON -m pip install spec-test"
        exit 1
    fi
    set -- "$PYTHON" -m spec_test.cli
fi

"$@" verify
verification_status=$?

if [ "$verification_status" -ne 0 ]; then
    echo ""
    echo "❌ Commit blocked: spec-test verification failed"
    echo "   - Fix failing tests"
    echo "   - Add missing tests"
    echo "   - Or skip with: git commit --no-verify"
    exit "$verification_status"
fi

echo "✅ All specs verified"
exit 0
"""

    pre_commit_hook.write_text(hook_script)

    # Make hook executable
    pre_commit_hook.chmod(pre_commit_hook.stat().st_mode | stat.S_IEXEC)

    return True


@app.command()
def init(
    path: Path = typer.Argument(
        Path("."),
        help="Project root to initialize",
    ),
    enable_git_workflow: bool = typer.Option(
        False,
        "--enable-git-workflow",
        help="Set up git pre-commit hook to run spec-test verify",
    ),
):
    """Initialize spec-test in a project."""
    design_dir = path / "design"
    features_dir = design_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (design_dir / "prompts").mkdir(exist_ok=True)
    console.print(f"Created {design_dir}/ (features/, prompts/)")

    # Existing projects already have their own requirements and rule IDs.
    if not any(
        next(directory.rglob("*.md"), None)
        for directory in (features_dir, design_dir / "specs", design_dir / "issues")
    ):
        example = features_dir / "verification" / "verify-starter.md"
        example.parent.mkdir(exist_ok=True)
        template = resources.files("spec_test").joinpath("templates", "starter-feature.md")
        example.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
        console.print(f"Created {example}")

    # Create CLAUDE.md with spec-test instructions
    claude_md = path / "CLAUDE.md"
    if not claude_md.exists():
        claude_md.write_text(_DEFAULT_AGENT_CONTEXT)
        console.print("Created CLAUDE.md")

    # Install AI agent skills
    installed_skills = _install_skills(path)
    if installed_skills:
        console.print("\n[bold cyan]AI Agent Skills Installed[/bold cyan]")
        console.print("Installed skills to .claude/skills/:")
        for skill in installed_skills:
            console.print(f"  - {skill}")
        console.print("Start new features with spec-feature and hand the plan to spec-review.")

    # Set up git workflow if requested
    if enable_git_workflow:
        console.print()
        if _setup_git_hooks(path):
            console.print("[bold green]✓ Git pre-commit hook installed[/bold green]")
            console.print("  Specs will be verified before each commit")
            console.print("  Skip verification with: [dim]git commit --no-verify[/dim]")
        else:
            console.print("[yellow]Git workflow setup skipped[/yellow]")

    console.print("\n[green]Ready! Run 'spec-test verify' to check your specs.[/green]")


@app.command()
def plan(
    root: Path = typer.Option(Path("."), "--root", help="Repository or project directory"),
    write_config: bool = typer.Option(False, "--write-config", help="Save detected checks without overwriting"),
) -> None:
    """Detect native checks or read spec-test.toml, without running commands."""
    try:
        result = repo_plan.discover(root)
        if write_config:
            repo_plan.write_config(root, result)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result.as_dict(), indent=2))


docs = typer.Typer(help="Render the project's domain feature plans.")
app.add_typer(docs, name="docs")


@docs.command("export")
def docs_export(root: Path = typer.Option(Path("."), "--root", help="Project containing design/features")) -> None:
    """Render feature plans as native Nessa Docs pages in docs/state."""
    from yaml import YAMLError
    from .docs_export import export_docs

    try:
        result = export_docs(root)
    except (OSError, ValueError, YAMLError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result, indent=2))


receipt = typer.Typer(help="Turn native runner output into evidence receipts.")
app.add_typer(receipt, name="receipt")


@receipt.command("junit")
def receipt_junit(
    reports: list[Path] = typer.Argument(..., help="JUnit XML reports from one runner"),
    runner: str = typer.Option(..., "--runner", help="Runner name recorded on each check, such as nextest"),
    output: Path = typer.Option(..., "--output", "-o", help="Receipt to write"),
    revision: Optional[str] = typer.Option(None, "--revision", help="Full Git commit the run tested"),
) -> None:
    """Record tagged JUnit test cases; a tag is [ID|kind|scenario] or a spec_/prop_ Rust name."""
    from .junit import read_junit

    try:
        notes: list[str] = []
        checks = read_junit(reports, runner, revision, notes)
        write_evidence(output, checks)
        for note in notes:
            typer.echo(note, err=True)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    failed = sum(check.status == "failed" for check in checks)
    typer.echo(f"{len(checks)} checks, {failed} failed -> {output}")


@receipt.command("model")
def receipt_model(
    report: Path = typer.Argument(..., help="Model checker report with baselines and negative-control results"),
    output: Path = typer.Option(..., "--output", "-o", help="Receipt to write"),
    specs_dir: Optional[Path] = typer.Option(None, "--specs", help="Read only this directory"),
    revision: Optional[str] = typer.Option(None, "--revision", help="Full Git commit the models were checked at"),
    runner: str = typer.Option("tlc", "--runner", help="Model checker name recorded on each check"),
) -> None:
    """Record each Model rules binding: passed only if its model held it and a negative control broke it."""
    from .model_receipt import model_receipt

    try:
        checks = model_receipt(report, revision, specs_dir=specs_dir, runner=runner)
        write_evidence(output, checks)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    passed = sum(check.status == "passed" for check in checks)
    typer.echo(f"{passed}/{len(checks)} model rules held with a breaking control -> {output}")


@receipt.command("kani", context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def receipt_kani(
    ctx: typer.Context,
    output: Path = typer.Option(..., "--output", "-o", help="Receipt to write"),
    root: Path = typer.Option(Path("."), "--root", help="Cargo package or workspace to run Kani in"),
    revision: Optional[str] = typer.Option(None, "--revision", help="Full Git commit the proofs ran at"),
    timeout: int = typer.Option(1800, "--timeout", help="Seconds before cargo kani is stopped"),
) -> None:
    """Run cargo kani (extra arguments pass through) and record proof_<prefix>_<number> harnesses."""
    from .kani_receipt import run_kani

    try:
        checks = run_kani(root, list(ctx.args), revision, timeout)
        write_evidence(output, checks)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    passed = sum(check.status == "passed" for check in checks)
    typer.echo(f"{passed}/{len(checks)} harnesses proved without a vacuous cover -> {output}")


@app.command()
def impact(
    base: str = typer.Argument(..., help="Base Git revision"),
    head: str = typer.Argument("HEAD", help="Target Git revision"),
    root: Path = typer.Option(Path("."), "--root", help="Project directory"),
) -> None:
    """Explain which rules a committed change may affect. Always retain full CI."""
    from .impact import explain_impact

    try:
        result = explain_impact(root, base, head)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result, indent=2))


@app.command("run-checks")
def run_checks(
    root: Path = typer.Option(Path("."), "--root", help="Repository or project directory"),
    trust_repo: bool = typer.Option(False, "--trust-repo", help="Authorize execution of repository code"),
    since: Optional[str] = typer.Option(None, "--since", help="Base revision for diff-based execution"),
    impact_mode: bool = typer.Option(False, "--impact", help="Follow downstream rules; widen to the native suite on uncertainty"),
    result_json: Optional[Path] = typer.Option(None, "--result-json", help="Write fresh impact execution observations to JSON"),
    index: Optional[list[Path]] = typer.Option(None, "--index", help="Supplied v1 trace index for direct selection (repeatable, omit with --impact)"),
) -> None:
    """Run planned native checks in a trusted checkout; does not satisfy spec IDs by itself."""
    if not trust_repo:
        typer.echo("Review spec-test plan, then use --trust-repo to run repository code.", err=True)
        raise typer.Exit(2)
    try:
        root = root.resolve(strict=True)
        if impact_mode:
            if not since or index:
                raise ValueError("--impact requires --since BASE and uses design/impact.toml instead of a trace index")
            from .downstream import run_impact

            outcome = run_impact(root, since)
            print(f"Execution scope: {outcome['scope']}")
            for reason in outcome["reasons"]:
                print(reason)
            if result_json:
                result_json.write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
            raise typer.Exit(outcome["exit_code"])
        if result_json:
            raise ValueError("--result-json requires --impact")
        if bool(index) != (since is not None):
            raise ValueError("Supply --since BASE and at least one --index together")
        if since is not None:
            from .direct import run_direct

            raise typer.Exit(run_direct(root, since, index or []))
        result = repo_plan.discover(root)
        for note in result.notes:
            typer.echo(note, err=True)
        if not result.checks:
            raise ValueError("No runnable checks in this project")
        status = repo_plan.run_checks(root, result)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if status:
        raise typer.Exit(status)


if __name__ == "__main__":
    app()
