# Runnable examples

- [Python: allocate a shared work budget](work-budget/). Run the small CLI,
  then use spec-test to check the same implementation with examples,
  Hypothesis, and Z3.
- [Rust: bounded queue admission](../adapters/rust/). Run the Cargo tests,
  generate native evidence, and optionally run the Kani implementation proof.
- [TypeScript: bounded queue admission](../adapters/typescript/). Run Vitest and
  fast-check and consume the native evidence. This is a test example, not a
  TypeScript solver proof.

The Rust and TypeScript examples live in their actual adapter directories and
share one [queue specification](../design/specs/queue-only/queue.md). They are
runnable from this checkout and are not standalone packages.
