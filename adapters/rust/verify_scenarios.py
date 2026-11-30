"""Run the current Cargo project and emit its v1 receipt with source provenance."""

import json
import subprocess
import sys
from pathlib import Path

from spec_test.evidence import clean_revision


def main() -> int:
    root = Path(__file__).resolve().parent
    sources = {root / name for name in ("Cargo.toml", "Cargo.lock", "src/lib.rs", "src/bin/verify.rs", "verify_scenarios.py")}
    revision = clean_revision(sources)
    # Cargo checks the project inputs and builds before executing the binary.
    run = subprocess.run(
        ["cargo", "run", "--locked", "--quiet", "--bin", "verify"],
        cwd=root, stdout=subprocess.PIPE, text=True,
    )
    if not run.stdout:
        return run.returncode or 1
    receipt = json.loads(run.stdout)
    if revision is not None and clean_revision(sources) == revision:
        receipt["source_revision"] = revision
    print(json.dumps(receipt))
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
