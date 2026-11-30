import json

import pytest
import yaml
from typer.testing import CliRunner

from spec_test import spec
from spec_test.cli import app
from spec_test.docs_export import export_docs


def brief(project):
    source = project / "design/features/shipping/release.md"
    source.parent.mkdir(parents=True)
    source.write_text(
        "# Release a parcel\n\n## User intent\nRelease after payment.\n\n"
        "## Requirements\n- **SHIP-001**: Release exactly once.\n"
        "  Required scenarios: paid-order\n\n"
        ">```mermaid card=map\n>flowchart TB\n> A-->B\n>```\n\n"
        "## Plan\n- [ ] `release-paid` Record one release\n\n"
        "## Adversarial review\nRetry after acknowledgment. [ADR](../../decisions/receipt.md)\n"
    )
    return source


def page(root):
    return root / "docs/state/spec-feature-shipping-release.md"


@spec("FLOW-001", "Render the current feature in the native reader format", scenario="publish-plan")
def test_publish_plan(tmp_path):
    source = brief(tmp_path)
    call = ["docs", "export", "--root", str(tmp_path)]
    runner = CliRunner()
    result = runner.invoke(app, call)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["pages"][str(source.relative_to(tmp_path))] == page(tmp_path).stem
    rendered = page(tmp_path).read_text()
    front, body = rendered.split("---\n")[1:]
    fields = yaml.safe_load(front)
    assert fields["work"] == [{"id": "release-paid", "title": "Record one release",
                               "anchor": {"diagram": 0, "node": "Task0"}}]
    assert fields["sources"] == [source.relative_to(tmp_path).as_posix()]
    assert body.index("Task0[") < body.index("mermaid card=map")
    assert "Retry after acknowledgment." in body and "### SHIP-001" in body
    assert "../../design/decisions/receipt.md" in body and "Record one release" in body
    assert runner.invoke(app, call).exit_code == 0
    assert page(tmp_path).read_text() == rendered
    source.write_text(source.read_text().replace("Release after payment.", "Release after settlement."))
    assert runner.invoke(app, call).exit_code == 0
    assert "Release after settlement." in page(tmp_path).read_text()


@spec("FLOW-001", "Retain authored or edited pages on export", scenario="protect-authored-page")
@pytest.mark.parametrize("collision", ["authored", "edited", "symlink"])
def test_protect_authored_page(tmp_path, collision):
    brief(tmp_path)
    candidate = page(tmp_path)
    candidate.parent.mkdir(parents=True)
    if collision == "edited":
        export_docs(tmp_path)
    if collision == "symlink":
        outside = tmp_path.parent / (tmp_path.name + "-author.md")
        outside.write_text("Author text")
        candidate.symlink_to(outside)
    else:
        with candidate.open("a") as stream:
            stream.write("Author text")
    original = candidate.read_bytes()
    with pytest.raises(ValueError):
        export_docs(tmp_path)
    assert candidate.read_bytes() == original


def test_removing_feature_prunes_only_owned_pages(tmp_path):
    source = brief(tmp_path)
    export_docs(tmp_path)
    authored = page(tmp_path).with_name("spec-feature-personal-notes.md")
    authored.write_text("Keep me")
    source.unlink()
    export_docs(tmp_path)
    assert not page(tmp_path).exists()
    assert authored.read_text() == "Keep me"


def test_project_keeps_its_root_and_reference_configuration(tmp_path):
    brief(tmp_path)
    state = tmp_path / "docs/state"
    state.mkdir(parents=True)
    root = state / "README.md"
    root.write_text("---\nid: shipping\nparent: null\n---\n# Shipping\n")
    config = state / "nessa-docs.yaml"
    config.write_text("version: 1\nreferences: []\n")
    export_docs(tmp_path)
    assert "parent: shipping" in page(tmp_path).read_text()
    assert config.read_text() == "version: 1\nreferences: []\n"
    assert root.read_text().endswith("# Shipping\n")
