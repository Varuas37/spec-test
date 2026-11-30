import hashlib
import json
import shutil
import subprocess
import sqlite3
from contextlib import closing

import pytest

import replay

from replay import Client, FIXTURE, run_history
from spec_test import spec


def delivery(reference="R7", quantity=3, supplier="north"):
    return {"operation": "receive", "supplier": supplier, "reference": reference, "quantity": quantity}


@pytest.fixture
def client(tmp_path):
    client = Client(tmp_path / "stock.sqlite")
    try:
        yield client
    finally:
        client.close()


@spec("INV-001", "An accepted receipt contributes its units", scenario="first-acceptance")
def test_first_acceptance(client):
    assert client.request(delivery()) == {"status": "accepted"}
    assert client.request({"operation": "stock"}) == {"units": 13}


@spec("INV-001", "Retry preserves the intervening delivery", scenario="retry-after-another-delivery")
def test_retry_after_another_delivery(client):
    for request in [delivery(), delivery("R8", 2), delivery()]:
        assert client.request(request) == {"status": "accepted"}
    assert client.request({"operation": "stock"}) == {"units": 15}


@spec("INV-001", "Overlapping submissions share one receipt", scenario="overlapping-deliveries")
def test_overlapping_deliveries(tmp_path):
    database = tmp_path / "stock.sqlite"
    first, second = Client(database), Client(database)
    try:
        for client in (first, second):
            assert client.request({"operation": "stock"}) == {"units": 10}
        # Hold the write lock until both callers have submitted their request.
        with closing(sqlite3.connect(database)) as lock, lock:
            lock.execute("BEGIN IMMEDIATE")
            first.send(delivery())
            second.send(delivery())
        assert first.reply() == second.reply() == {"status": "accepted"}
        assert second.request({"operation": "stock"}) == {"units": 13}
    finally:
        first.close()
        second.close()


@spec("INV-001", "Acknowledged deliveries survive a process kill", scenario="retry-after-restart")
def test_retry_after_restart(tmp_path):
    check = run_history(tmp_path / "stock.sqlite", json.loads(FIXTURE.read_text()))
    assert check.status == "passed", check.details["observations"]


@spec("INV-002", "Each supplier can submit its own reference", scenario="valid-receipt")
def test_valid_receipt(client):
    assert client.request(delivery(quantity=1)) == {"status": "accepted"}
    assert client.request(delivery(quantity=1000, supplier="south")) == {"status": "accepted"}
    assert client.request({"operation": "stock"}) == {"units": 1011}


@pytest.mark.parametrize("field", ["supplier", "reference"])
@spec("INV-002", "Malformed identities leave stock and the service intact", scenario="invalid-identity")
def test_invalid_identity(client, field):
    for value in (True, ["north"], "", None):
        assert client.request({**delivery(), field: value}) == {"status": "invalid"}
    missing = delivery()
    del missing[field]
    assert client.request(missing) == {"status": "invalid"}
    assert client.request({"operation": "stock"}) == {"units": 10}
    assert client.request({**delivery(), field: "1"}) == {"status": "accepted"}
    assert client.request({"operation": "stock"}) == {"units": 13}


@spec("INV-002", "Reusing a receipt with a different quantity leaves stock alone", scenario="conflicting-quantity")
def test_conflicting_quantity(client):
    assert client.request(delivery()) == {"status": "accepted"}
    assert client.request(delivery(quantity=4)) == {"status": "conflict"}
    assert client.request({"operation": "stock"}) == {"units": 13}


def test_recorded_history_exposes_restored_balance(tmp_path):
    history = json.loads(FIXTURE.read_text())
    # This faulty implementation passes the first delivery and adjacent retry.
    client = Client(tmp_path / "adjacent.sqlite", "restore-balance")
    try:
        for _ in range(2):
            assert client.request(delivery()) == {"status": "accepted"}
            assert client.request({"operation": "stock"}) == {"units": 13}
    finally:
        client.close()
    check = run_history(tmp_path / "interleaved.sqlite", history, "restore-balance")
    assert check.status == "failed"
    mismatches = [row for row in check.details["observations"]
                  if "expect" in row and row["expect"] != row["observed"]]
    assert mismatches == [dict(request={"operation": "stock"}, expect={"units": 15}, observed={"units": 13})]


def test_incomplete_history_cannot_claim_the_restart_scenario(tmp_path):
    history = json.loads(FIXTURE.read_text())
    history["steps"].pop()
    with pytest.raises(ValueError, match="required scenario fixture"):
        run_history(tmp_path / "stock.sqlite", history)


@pytest.mark.parametrize("change", ["commit-change", "commit-same-files", "edit-dirty", "stable-dirty"])
def test_replay_identifies_the_sources_that_ran(tmp_path, monkeypatch, change):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    files = ["receiving.py", "replay.py", "tests/fixtures/retry-after-restart.json"]
    for name in files:
        (checkout / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(replay.ROOT / name, checkout / name)
    monkeypatch.setattr(replay, "ROOT", checkout)
    monkeypatch.setattr(replay, "FIXTURE", checkout / files[-1])

    def git(*args):
        subprocess.run(["git", "-c", "user.name=Replay", "-c", "user.email=replay@example.test",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                       cwd=checkout, capture_output=True, check=True)

    git("init")
    git("add", ".")
    git("commit", "-m", "Initial implementation")
    source = checkout / "receiving.py"
    if change in {"stable-dirty", "edit-dirty"}:
        source.write_text(source.read_text() + "\n# Local change before running\n")
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    request = Client.request

    def change_after_final_stock_read(client, payload):
        response = request(client, payload)
        if response == {"units": 15}:
            if change in {"commit-change", "edit-dirty"}:
                source.write_text(source.read_text() + "\n# Changed after the observation\n")
            if change in {"commit-change", "commit-same-files"}:
                git("commit", "-am", "Switch revision after the stock read", "--allow-empty")
        return response

    monkeypatch.setattr(Client, "request", change_after_final_stock_read)
    result = run_history(tmp_path / "stock.sqlite", json.loads(replay.FIXTURE.read_text()))
    assert result.status == ("passed" if change == "stable-dirty" else "unknown")
    assert result.source_revision is None
    assert result.details["source_sha256"]["receiving.py"] == before
    assert result.details["sources_changed"] is (change != "stable-dirty")
