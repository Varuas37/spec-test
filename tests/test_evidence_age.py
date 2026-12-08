import json
import os
import subprocess

from typer.testing import CliRunner

from spec_test import spec
from spec_test.cli import app

FEATURE = "# Orders\n\n- **ORDER-001**: Confirm once.\n  Required scenarios: first\n"
START = 1_700_000_000


def history(root):
    root.mkdir()
    (root / "design/features/orders").mkdir(parents=True)
    (root / "tests").mkdir()

    def git(*args, at=None):
        env = dict(os.environ)
        if at is not None:
            env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = f"@{START + at * 3600} +0000"
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=root, text=True, env=env,
        ).strip()

    def commit(text, at):
        (root / "design/features/orders/confirm.md").write_text(FEATURE + text)
        git("add", ".")
        git("commit", "-qm", text or "start", at=at)
        return git("rev-parse", "HEAD")

    git("init", "-q", "-b", "main")
    old = commit("", 0)
    near = commit("Near.\n", 20)
    git("checkout", "-q", "-b", "side", old)
    sibling = commit("Side.\n", 23)
    git("checkout", "-q", "main")
    head = commit("Head.\n", 24)
    return {"old": old, "near": near, "sibling": sibling, "head": head}


def receipt(root, name, pin, status="passed"):
    path = root / f"{name}.json"
    path.write_text(json.dumps({"schema_version": 1, "source_revision": pin, "checks": [
        {"spec_id": "ORDER-001", "kind": "test", "runner": name, "name": f"{name}-first",
         "scenario": "first", "status": status},
    ]}))
    return path.name


def verify(root, monkeypatch, *args):
    monkeypatch.chdir(root)
    return CliRunner().invoke(app, ["verify", *args])


@spec("AGE-001", "A recent ancestor's evidence counts", scenario="recent-ancestor-counts")
def test_recent_ancestor_counts(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    near = receipt(root, "nightly", revs["near"])
    git_exclude(root)
    assert verify(root, monkeypatch, "--evidence", near).exit_code == 2
    result = verify(root, monkeypatch, "--evidence", near, "--ancestor-evidence-hours", "6")
    assert result.exit_code == 0, result.output


@spec("AGE-001", "An ancestor outside the window does not count", scenario="old-ancestor-does-not")
def test_old_ancestor_does_not(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    old = receipt(root, "nightly", revs["old"])
    git_exclude(root)
    assert verify(root, monkeypatch, "--evidence", old, "--ancestor-evidence-hours", "23").exit_code == 2
    assert verify(root, monkeypatch, "--evidence", old, "--ancestor-evidence-hours", "24").exit_code == 0


@spec("AGE-001", "A recent sibling revision does not count", scenario="sibling-does-not")
def test_sibling_does_not(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    sibling = receipt(root, "nightly", revs["sibling"])
    git_exclude(root)
    result = verify(root, monkeypatch, "--evidence", sibling, "--ancestor-evidence-hours", "48")
    assert result.exit_code == 2, result.output
    assert "no evidence for the current clean revision" in " ".join(result.output.split())


@spec("AGE-002", "A newer pass from another check never hides a failure", scenario="newer-pass-does-not-hide-older-failure")
def test_newer_pass_does_not_hide_older_failure(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    failed = receipt(root, "nightly", revs["near"], "failed")
    passed = receipt(root, "pr", revs["head"])
    git_exclude(root)
    for age in ("6", "48"):
        assert verify(root, monkeypatch, "--evidence", failed, "--evidence", passed, "--ancestor-evidence-hours", age).exit_code == 1
    assert verify(root, monkeypatch, "--evidence", passed, "--ancestor-evidence-hours", "6").exit_code == 0


@spec("AGE-001", "A shallow clone names the revision it lacks", scenario="shallow-clone-says-so")
def test_shallow_clone_says_so(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    shallow = tmp_path / "shallow"
    subprocess.check_call(["git", "clone", "-q", "--depth", "1", "--branch", "main", root.as_uri(), str(shallow)])
    near = receipt(shallow, "nightly", revs["near"])
    git_exclude(shallow)
    result = verify(shallow, monkeypatch, "--evidence", near, "--ancestor-evidence-hours", "6")
    assert result.exit_code == 2, result.output
    assert f"Evidence revision {revs['near']} is not in this clone's history" in result.stderr
    subprocess.check_call(["git", "-C", str(root), "branch", "nightly", revs["near"]])
    subprocess.check_call(["git", "-C", str(shallow), "fetch", "-q", "--depth", "1", "origin", "nightly"])
    result = verify(shallow, monkeypatch, "--evidence", near, "--ancestor-evidence-hours", "6")
    assert result.exit_code == 2, result.output
    assert f"Evidence revision {revs['near']} is not in this clone's history" in result.stderr


@spec("AGE-002", "A failure with no newer counted run still fails", scenario="older-failure-still-fails")
def test_older_failure_still_fails(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    failed = receipt(root, "older", revs["old"], "failed")
    git_exclude(root)
    assert verify(root, monkeypatch, "--evidence", failed, "--ancestor-evidence-hours", "6").exit_code == 1
    assert verify(root, monkeypatch, "--evidence", failed, "--ancestor-evidence-hours", "48").exit_code == 1


@spec("AGE-003", "A receipt pinned to a recent ancestor loads under --evidence-revision", scenario="pinned-ancestor-receipt-loads")
def test_pinned_ancestor_receipt_loads(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    near = receipt(root, "nightly", revs["near"])
    current = receipt(root, "pr", revs["head"])
    git_exclude(root)
    pinned = ["--evidence-revision", revs["head"], "--evidence", near, "--evidence", current]
    assert verify(root, monkeypatch, *pinned).exit_code == 5
    result = verify(root, monkeypatch, *pinned, "--ancestor-evidence-hours", "6")
    assert result.exit_code == 0, result.output


@spec("AGE-003", "Any other receipt is still refused", scenario="foreign-receipt-refused")
def test_foreign_receipt_refused(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    sibling = receipt(root, "nightly", revs["sibling"])
    old = receipt(root, "older", revs["old"])
    git_exclude(root)
    for path in (sibling, old):
        result = verify(root, monkeypatch, "--evidence-revision", revs["head"], "--evidence", path,
                        "--ancestor-evidence-hours", "6")
        assert result.exit_code == 5, result.output
        assert "or an ancestor committed at most 6 hours earlier" in result.output


def test_negative_age_and_short_revision_are_refused(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    near = receipt(root, "nightly", revs["near"])
    git_exclude(root)
    assert verify(root, monkeypatch, "--evidence", near, "--ancestor-evidence-hours", "-1").exit_code == 2
    current = receipt(root, "pr", revs["head"])
    result = verify(root, monkeypatch, "--evidence-revision", "HEAD", "--evidence", current, "--ancestor-evidence-hours", "6")
    assert result.exit_code == 5, result.output


def test_ancestor_committed_after_head_does_not_count(tmp_path):
    from spec_test.evidence import ancestor_ages

    root = tmp_path / "repo"
    revs = history(root)
    subprocess.check_call(["git", "-C", str(root), "checkout", "-q", revs["old"]])
    env = dict(os.environ, GIT_COMMITTER_DATE=f"@{START - 3600} +0000", GIT_AUTHOR_DATE=f"@{START - 3600} +0000")
    subprocess.check_call(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", "-C", str(root),
                           "commit", "-q", "--allow-empty", "-m", "skewed"], env=env)
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    assert ancestor_ages(root, head, {revs["old"]}, 48) == {}


def git_exclude(root):
    (root / ".git/info/exclude").write_text("*.json\n")


def test_pinned_revision_must_be_the_verified_tree(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    older = receipt(root, "nightly", revs["old"])
    git_exclude(root)
    result = verify(root, monkeypatch, "--evidence-revision", revs["near"], "--evidence", older,
                    "--ancestor-evidence-hours", "48")
    assert result.exit_code == 5, result.output
    assert f"verifies the tree at {revs['near']}" in result.output


def test_unclean_tree_says_so(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    revs = history(root)
    near = receipt(root, "nightly", revs["near"])
    git_exclude(root)
    (root / "untracked.py").write_text("changed = True\n")
    result = verify(root, monkeypatch, "--evidence-revision", revs["head"], "--evidence", near,
                    "--ancestor-evidence-hours", "6")
    assert result.exit_code == 5, result.output
    assert "not an unclean or unpinned tree" in " ".join(result.output.split())
