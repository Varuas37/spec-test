"""Exercise direct selection through the CLI and the actual native runners."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from spec_test import spec


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                           "-c", "commit.gpgsign=false", *args], cwd=root, capture_output=True, check=True)


def invoke(root, index, *extra, trust=True):
    return subprocess.run(
        [sys.executable, "-m", "spec_test.cli", "run-checks", "--root", str(root),
         "--since", "HEAD", "--index", str(index), *(["--trust-repo"] if trust else []), *extra],
        text=True, capture_output=True, cwd=root.parent,
    )


def row(rule, role, file, symbol):
    return dict(spec_id=rule, role=role, file=file, symbol=symbol, language="python", line=1)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "shop"
    rules = root / "design/features/shop"
    rules.mkdir(parents=True)
    (rules / "checkout.md").write_text("- **SHOP-001**: Accept an order.\n- **SHOP-002**: Return inventory.\n")
    (root / "order.py").write_text("def accept(): return 1\n")
    (root / "stock.py").write_text("def stock(): return 2\n")
    # An indirect neighbor exists, but has no direct trace link to the changed source.
    (root / "design/impact.toml").write_text('[depends_on]\n"SHOP-002" = ["order.py::accept"]\n')
    (root / "test_shop.py").write_text(
        "from pathlib import Path\nimport pytest\nfrom order import accept\n"
        "@pytest.mark.parametrize('n', [1, 2])\ndef test_order(n):\n"
        "    with Path('ran').open('a') as stream: stream.write(str(n))\n"
        "    assert accept() > 0\n"
        "def test_stock():\n    Path('unexpected').touch()\n    assert False\n"
    )
    (root / ".gitignore").write_text("__pycache__/\n.pytest_cache/\nran\nunexpected\n")
    index = tmp_path / "index.json"
    index.write_text(json.dumps(dict(schema_version=1, links=[
        row("SHOP-001", "implements", "order.py", "accept"),
        row("SHOP-001", "verifies", "test_shop.py", "test_order"),
        row("SHOP-002", "implements", "stock.py", "stock"),
        row("SHOP-002", "verifies", "test_shop.py", "test_stock"),
    ])))
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "baseline")
    return root, index


@spec("DIRECT-001", "Only linked pytest bodies run and an affected failure reaches the CLI", scenario="direct-execution")
def test_direct_execution(project, monkeypatch):
    root, index = project
    (root / "order.py").write_text("def accept(): return 12\n")
    assert invoke(root, index, trust=False).returncode == 2
    assert not (root / "ran").exists()
    monkeypatch.setenv("PYTEST_ADDOPTS", "test_shop.py::test_stock")
    run = invoke(root, index)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "test_shop.py::test_order <- SHOP-001 <- order.py" in run.stdout
    assert "test_shop.py::test_order[2]" in run.stdout
    assert (root / "ran").read_text() == "12" and not (root / "unexpected").exists()
    (root / "order.py").write_text("def accept(): return -100\n")
    git(root, "add", "order.py")
    run = invoke(root, index)
    assert run.returncode == 1 and "failed: test_shop.py::test_order" in run.stdout
    assert not (root / "unexpected").exists()


@spec("DIRECT-002", "Unmapped paths remain incomplete even alongside a passing test", scenario="unmapped-change")
def test_unmapped_and_mixed(project):
    root, index = project
    assert invoke(root, index).returncode == 2
    (root / "unknown file.txt").write_text("new input")
    run = invoke(root, index)
    assert run.returncode == 2 and "Unmapped: unknown file.txt" in run.stdout
    assert not (root / "ran").exists()
    (root / "order.py").rename(root / "renamed.py")
    # The old name still maps. Supply a compatible import for the linked test.
    (root / "order.py").write_text("from renamed import accept\n")
    run = invoke(root, index)
    assert run.returncode == 2, run.stdout + run.stderr
    assert "Unmapped: renamed.py" in run.stdout and "passed: test_shop.py::test_order" in run.stdout
    assert not (root / "unexpected").exists()


def test_rename_reports_both_names_and_runs_old_link(project):
    root, index = project
    # The indexed implementation disappeared. The unchanged test can still run
    # and fails collection when its original import no longer resolves.
    git(root, "mv", "order.py", "renamed.py")
    run = invoke(root, index)
    assert run.returncode != 0
    assert "SHOP-001 <- order.py" in run.stdout and "Unmapped: renamed.py" in run.stdout
    assert not (root / "unexpected").exists()


def test_unsupported_proof_symbol_is_incomplete(project):
    root, index = project
    rows = json.loads(index.read_text())["links"][:2]
    for item in rows:
        item["language"] = "rust"
    rows[1].update(file="proof.rs", symbol="proofs::admit")
    (root / "proof.rs").touch()
    index.write_text(json.dumps(dict(schema_version=1, links=rows)))
    run = invoke(root, index)
    assert run.returncode == 2 and "unqualified rust" in run.stdout
    assert not (root / "ran").exists()


def test_changed_verifier_selects_only_rows_in_that_file(project):
    root, index = project
    (root / "test_shop.py").write_text((root / "test_shop.py").read_text() + "# edited\n")
    run = invoke(root, index)
    assert run.returncode == 1 and "SHOP-002 <- test_shop.py" in run.stdout
    assert (root / "unexpected").exists()


def test_conflicting_runtime_binding_is_not_executed(project):
    root, index = project
    file = root / "test_shop.py"
    file.write_text("from spec_test import spec\n" + file.read_text().replace(
        "@pytest.mark.parametrize", '@spec("SHOP-002", "stock check")\n@pytest.mark.parametrize'))
    git(root, "add", "test_shop.py")
    git(root, "commit", "-qm", "reassign check")
    (root / "order.py").write_text("def accept(): return 10\n")
    result = invoke(root, index)
    assert result.returncode == 2 and "Runtime pytest binding contradicts trace: SHOP-001" in result.stdout
    assert not (root / "ran").exists() and not (root / "unexpected").exists()


def test_missing_test_does_not_pass(project):
    root, index = project
    data = json.loads(index.read_text())
    data["links"][1]["symbol"] = "test_gone"
    index.write_text(json.dumps(data))
    (root / "order.py").write_text("def accept(): return 3\n")
    run = invoke(root, index)
    assert run.returncode == 2 and "unknown: test_shop.py::test_gone" in run.stdout
    assert not (root / "unexpected").exists()


def test_actual_vitest_source_index_runs_exact_helper(project):
    root, index = project
    pilot = Path(__file__).resolve().parents[1] / "adapters/typescript"
    if not (pilot / "node_modules/vitest").is_dir():
        pytest.skip("Run after npm ci in adapters/typescript")
    (root / "node_modules").symlink_to(pilot / "node_modules", target_is_directory=True)
    (root / "package.json").write_text('{"type":"module","scripts":{"test":"vitest run"}}')
    (root / "src").mkdir()
    shutil.copy(pilot / "trace.mjs", root)
    shutil.copy(pilot / "src/spec.ts", root / "src")
    (root / "order.ts").write_text('/** @specTestImplements SHOP-001 */\nexport const value = 1;\n')
    (root / "stock.ts").write_text('/** @specTestImplements SHOP-002 */\nexport const stock = 2;\n')
    (root / "shop.test.ts").write_text(
        'import {specTest} from "./src/spec.js";\nimport {writeFileSync} from "node:fs";\n'
        'import {value} from "./order";\n'
        'specTest("SHOP-001","same [title].*",()=>{writeFileSync("ran","order"); if(value<0) throw Error("bad order");},"first-order");\n'
        'specTest("SHOP-002","same [title].*",()=>{writeFileSync("unexpected","stock");throw Error("unlinked");});\n'
    )
    git(root, "add", ".")
    git(root, "commit", "-qm", "native Vitest project")
    with index.open("w") as stream:
        subprocess.run(["node", "trace.mjs", "order.ts", "stock.ts", "shop.test.ts"], cwd=root, stdout=stream, check=True)
    src = root / "order.ts"
    src.write_text(src.read_text().replace("= 1", "= 2"))
    result = invoke(root, index)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "passed: shop.test.ts::[SHOP-001|test|first-order] same [title].*" in result.stdout
    assert (root / "ran").read_text() == "order" and not (root / "unexpected").exists()
    src.write_text(src.read_text().replace("= 2", "= -1"))
    result = invoke(root, index)
    assert result.returncode == 1, result.stdout + result.stderr
    assert not (root / "unexpected").exists()
