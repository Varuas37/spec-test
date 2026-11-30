"""Replay a recorded Receiving history through its public request/response interface."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
import tempfile

from spec_test.evidence import Evidence, clean_revision, write_evidence

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "tests/fixtures/retry-after-restart.json"
SERVICES = {"receiving": "receiving.py", "restore-balance": "tests/fixtures/restore_balance.py"}


class Client:
    def __init__(self, database, service="receiving"):
        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / SERVICES[service]), str(database)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )

    def send(self, request):
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()

    def reply(self):
        if not select.select([self.process.stdout], [], [], 10)[0]:
            raise TimeoutError("Receiving did not reply within ten seconds")
        response = self.process.stdout.readline()
        if not response:
            raise RuntimeError(f"Receiving exited before replying (status {self.process.poll()})")
        return json.loads(response)

    def request(self, request):
        self.send(request)
        return self.reply()

    def close(self):
        self.process.kill()
        self.process.wait(timeout=10)
        self.process.stdin.close()
        self.process.stdout.close()


def run_history(database, history, service="receiving"):
    sources = {ROOT / "receiving.py", ROOT / "replay.py", ROOT / SERVICES[service], FIXTURE}

    def source_digests():
        return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(sources)}

    revision = clean_revision(sources)
    digests = source_digests()
    if history != json.loads(FIXTURE.read_text()):
        raise ValueError("History does not match the required scenario fixture in this checkout")
    observations = []
    client = Client(database, service)
    try:
        for step in history["steps"]:
            if step.get("operation") == "kill-and-reopen":
                client.close()
                client = Client(database, service)
                observations.append({"operation": "kill-and-reopen"})
                continue
            actual = client.request(step["request"])
            observations.append({**step, "observed": actual})
    finally:
        client.close()
    passed = all(row["observed"] == row["expect"] for row in observations if "expect" in row)
    try:
        sources_changed = source_digests() != digests or clean_revision(sources) != revision
    except FileNotFoundError:
        sources_changed = True
    status = "passed" if passed else "failed"
    if sources_changed:
        status = "unknown"
    return Evidence(
        spec_id="INV-001", kind="test", runner="receiving-replay", name=history["scenario"],
        status=status, scenario=history["scenario"],
        source_revision=None if sources_changed else revision,
        details={
            "service": service, "history": history, "observations": observations,
            "source_sha256": digests, "sources_changed": sources_changed,
            "sqlite_version": sqlite3.sqlite_version, "python_version": sys.version.split()[0],
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, default=FIXTURE,
                        help="History fixture or receiving-replay evidence receipt")
    parser.add_argument("--service", choices=SERVICES)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    history = json.loads(args.input.read_text())
    service = "receiving"
    if "checks" in history:
        check, = history["checks"]
        if check["runner"] != "receiving-replay":
            parser.error("Expected a receiving-replay receipt")
        prior = check["details"]
        history, service = prior["history"], prior["service"]
    with tempfile.TemporaryDirectory() as temp:
        result = run_history(Path(temp) / "stock.sqlite", history, args.service or service)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_evidence(args.output, [result])
    print(f"{result.spec_id} {result.scenario}: {result.status}")
    if result.details["sources_changed"]:
        print("  Source files or the clean revision changed during replay. Rerun on a stable checkout.")
    for row in result.details["observations"]:
        if "expect" in row and row["observed"] != row["expect"]:
            print(f"  {row['request']} expected {row['expect']}, observed {row['observed']}")
    return 0 if result.status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
