# spec-test

Spec-test links the behavior a user asks for to the plan, implementation and checks that exercise it. Write each independently checkable domain rule once, give it a stable ID, and name the scenarios the rule requires. Review the plan and code against that intent. Verification reports the evidence for each rule and any missing or failing cases.

## Quick Start

Want to run a complete project first? Start with [the work-budget example](examples/work-budget/),
which links an implementation to written requirements, tests, and a scoped Z3 proof.
The [examples index](examples/) also points to the Rust and TypeScript adapter projects.

### Installation

```bash
pip install spec-test

# With Z3 formal proofs (optional)
pip install spec-test[z3]
```

### 1. Initialize Project

```bash
spec-test init
```

A fresh project gets a feature in `design/features/verification/verify-starter.md`, an agent guide, and the spec-test workflow skills.

### 2. Write the feature

Keep its intent, domain rules, plan and review in one Markdown file such as `design/features/identity/sign-in.md`. Use an existing rule ID when the behavior already has an owner. Historical `design/issues/`, `design/specs/` and ADR links can remain at their original paths.

```markdown
# Sign in

## User intent

A returning customer can open their account with valid credentials. A failed attempt should leave the account signed out.

## Requirements

- **AUTH-001**: A customer with valid credentials can sign in.
  Required scenarios: valid-credentials
- **AUTH-002**: Invalid credentials leave the account signed out.

## Plan

- [ ] `check-credentials` Exercise the supported sign-in entry point.
- [ ] `check-account-access` Read the account as the caller after each outcome.

## Adversarial review

A handler could return success and issue a token that never opens the account. Exercise the account read with the issued token.
```

Review each plan against the original request before implementing. Use `spec-test docs export` to project it into the Nessa Docs reader.

### 3. Implement with Tests

```python
from spec_test import spec

@spec("AUTH-001", "User can login with valid email and password", scenario="valid-credentials")
def test_login_success():
    result = login("user@example.com", "password123")
    assert result.success
    assert result.token is not None
```

### 4. Add Runtime Contracts

```python
from spec_test import contract

@contract(
    spec="AUTH-001",
    requires=[
        lambda email, password: "@" in email,
        lambda email, password: len(password) >= 8,
    ],
    ensures=[
        lambda result: result.token is not None,
    ],
)
def login(email: str, password: str) -> LoginResult:
    user = db.get_user(email)
    if verify_password(password, user.password_hash):
        return LoginResult(success=True, token=generate_jwt(user))
    return LoginResult(success=False, token=None)
```

### 5. Verify

```bash
$ spec-test verify

╭─────────────────────────────────────────╮
│   Specification Verification Report     │
╰─────────────────────────────────────────╯

✓ AUTH-001: A customer with valid credentials can sign in.
! AUTH-002: No test
```

## Architecture: Functional Core, Imperative Shell

All code should follow this pattern with **Dependency Injection**:

```
┌─────────────────────────────────────────────────────────────┐
│                    Imperative Shell                         │
│           (thin layer, injected dependencies)               │
│  ┌───────────────────────────────────────────────────────┐  │
│  │                 Functional Core                        │  │
│  │           (pure functions, all business logic)         │  │
│  │                                                        │  │
│  │   • Deterministic (same input → same output)          │  │
│  │   • No side effects                                    │  │
│  │   • Easy to test (unit tests)                         │  │
│  │   • Can be formally proven (Z3)                       │  │
│  └───────────────────────────────────────────────────────┘  │
│                                                             │
│   • Database, Email, API calls via DI                      │
│   • Testable with mocks                                     │
│   • Integration tests verify real I/O                       │
└─────────────────────────────────────────────────────────────┘
```

### Example

```python
# FUNCTIONAL CORE: Pure function, no dependencies
def calculate_total(items: list[Item]) -> Decimal:
    return sum(item.price * item.quantity for item in items)

# IMPERATIVE SHELL: Thin layer with injected dependencies
class OrderService:
    def __init__(self, db: Database, email: EmailSender):  # DI
        self.db = db
        self.email = email

    def place_order(self, items: list[Item]) -> Order:
        total = calculate_total(items)  # Call pure function
        order = Order(items=items, total=total)
        self.db.save(order)             # Injected dependency
        self.email.send_confirmation()  # Injected dependency
        return order
```

### Testing Strategy

```
┌─────────────┬────────────────┬─────────────────────┬───────────┐
│  Test Type  │      What      │         How         │   Speed   │
├─────────────┼────────────────┼─────────────────────┼───────────┤
│ Unit        │ Pure functions │ Direct call         │ Fast (ms) │
├─────────────┼────────────────┼─────────────────────┼───────────┤
│ Mock        │ Service wiring │ Inject mocks via DI │ Fast (ms) │
├─────────────┼────────────────┼─────────────────────┼───────────┤
│ Integration │ Real I/O works │ Real DB/API         │ Slow (s)  │
└─────────────┴────────────────┴─────────────────────┴───────────┘
```

**Aim for ~90% unit/mock tests, ~10% integration tests.**

## Verification Types

Mark specs with verification type in brackets:

| Type | Meaning |
|------|---------|
| (none) | Automated unit test |
| `[integration]` | Integration test (real I/O) |
| `[manual]` | Manual human verification |
| `[contract]` | Runtime contract verification |
| `[provable]` | Z3 formal proof |

```markdown
- **AUTH-001**: User can login (unit test)
- **AUTH-010** [integration]: Session persists to database
- **AUTH-020** [manual]: UI follows brand guidelines
- **AUTH-030** [provable]: Token expiry is always positive
```

## Runtime Contracts

### Basic Contract

```python
from spec_test import contract

@contract(
    spec="CART-001",
    requires=[lambda items: len(items) > 0],
    ensures=[lambda result: result >= 0],
)
def calculate_total(items: list[Item]) -> Decimal:
    return sum(item.price * item.quantity for item in items)
```

### With Invariants

```python
@contract(
    spec="CART-002",
    requires=[lambda items, discount: discount >= 0],
    ensures=[lambda result: result >= 0],
    invariants=[lambda items, discount: discount <= 100],
)
def apply_discount(items: list[Item], discount: int) -> Decimal:
    total = calculate_total(items)
    return total * (1 - discount / 100)
```

### Comparing Pre/Post State with `old()`

```python
from spec_test import contract, Old

@contract(
    spec="LIST-001",
    capture_old=True,
    ensures=[lambda result, old: len(result) == len(old.items) + 1],
)
def append_item(items: list, item) -> list:
    return items + [item]
```

## Z3 Formal Proofs

For mathematical verification of pure functions:

```bash
pip install spec-test[z3]
```

```python
# my_package/proofs.py (must be importable)
from spec_test import provable, contract

@provable(spec="MATH-001")
@contract(
    requires=[lambda x, y: x >= 0, lambda x, y: y >= 0],
    ensures=[lambda result: result >= 0],
)
def add_positive(x: int, y: int) -> int:
    return x + y
```

```bash
$ spec-test verify --proofs --proof-module my_package.proofs --fail-on-unknown

╭─────────────────────────────────────╮
│   Proof Verification Summary        │
╰─────────────────────────────────────╯
Proven: 1 | Refuted: 0 | Unknown: 0 | Skipped: 0
```

The proof subset uses explicit Python `int` and `bool` values, including
arithmetic (`+`, `-`, `*`), comparisons, Boolean logic, and ternaries. Pure
`if`/`elif`/`else` statements and early returns are supported when every
structural path returns the declared type. Z3 checks the actual modeled return against every
postcondition, under every precondition. Unsupported code or predicates and
contradictory preconditions never count as proved. A refutation prints the input
values. Runtime checks remain on. Use `--fail-on-unknown` in CI to reject skipped
and unknown proofs as well as refutations. Only import proof modules you trust:
they run normal Python import code.

## For AI Agents

spec-test is designed for AI-assisted development.

### Workflow

```
User intent → Draft rules and plan → Independent adversarial review → Implement → Verify
```

The feature owns the user's intent, rule definitions, required scenarios and plan. Have a fresh reviewer read the original request and the actual feature. The [Nessa spec-test skill](https://github.com/nessalabs/skills/tree/wip/skills/engineering/spec-test) guides independent plan review. Give the code reviewer those same obligations and the observed evidence alongside the [Nessa pull-requests skill](https://github.com/nessalabs/skills/tree/wip/skills/engineering/pull-requests). Record findings in the existing feature and code review. See the [review workflow](src/spec_test/skills/spec-review/SKILL.md) and [Nessa installation options](https://github.com/nessalabs/skills#installation).

### AI Agent Skills

Initialize with skills for Claude:

```bash
spec-test init
```

Installs skills to `.claude/skills/`:
- `spec-workflow/SKILL.md` - Complete development workflow
- `spec-issue/SKILL.md` - Following historical issue briefs
- `spec-feature/SKILL.md` - Writing user intent, rules and the feature plan
- `spec-review/SKILL.md` - Independent plan and code review
- `spec-implement/SKILL.md` - Implementation with architecture principles
- `spec-verify/SKILL.md` - Running verification

## Commands

```bash
spec-test verify              # Verify all specs have passing tests
spec-test verify --proofs --proof-module my_package.proofs --fail-on-unknown
spec-test verify --coverage   # Include code coverage analysis
spec-test list-specs          # List all specifications
spec-test list-specs -i       # Show related planning links for each rule
spec-test docs export --root . # Render feature plans for Nessa Docs
spec-test impact HEAD~1 HEAD   # Explain changed rules across committed revisions
spec-test check AUTH-001      # Verify single spec
spec-test init                # Initialize spec-test in a project
spec-test context             # Output CLAUDE.md for LLM context
```

## Browse a feature plan and explain a change

Edit the feature under `design/features/<context>/`, then run `spec-test docs export --root .` and open that project in Nessa Docs. The Details view shows the intent, assumptions and review from the brief. Give a checklist item under `## Plan` a stable ID (for example, ``- [ ] \`record-delivery\` Record the accepted delivery``) to put it in the native Work view. Task progress belongs in Nessa Docs' work records. Export creates proposed pages and preserves project-owned pages and reference settings. A generated page that someone edits raises a conflict on the next export. Source briefs remain the place to revise a plan.

For change explanations, declare the dependencies you know in `design/impact.toml`. The [Receiving map](examples/receiving/design/impact.toml) links the receipt writer to stored receipts, the stock reader and the inventory rule. Run `spec-test impact BASE HEAD --root PROJECT` on two commits. Read the old and new paths, the required scenarios, and the reported gaps. Entity comparisons currently cover Python declarations. File and declared state edges can cross other source files within the project. Dynamic calls, external services and environmental inputs require explicit knowledge. Keep full CI while evaluating selective execution against failing changes.

## Roadmap

> **Note:** spec-test is in active development.

- [x] Spec-to-test linking with `@spec` decorator
- [x] Runtime contracts with `@contract` (requires/ensures/invariants)
- [x] `old()` support for comparing pre/post state
- [x] Z3 proofs for single-return integer/Boolean functions
- [ ] Broader proof support and per-spec proof evidence in the main report
- [x] Feature-first workflow with `design/features/<bounded-context>/`
- [x] AI agent skills
- [ ] Hypothesis property testing integration
- [ ] Spec coverage reporting

## Contributing

```bash
git clone https://github.com/Varuas37/spec-test.git
cd spec-test
uv sync

# Run tests
uv run pytest

# Dogfood check: verify the real evidence reconciler
uv run --locked --extra all spec-test check EVID-012
```

spec-test uses its own CLI in [CI](.github/workflows/verify.yml) to verify this
repository's supported requirements, including fresh Rust and TypeScript receipts.
The [evidence requirements](design/specs/verification-evidence.md) and their tests cover
how the actual verifier decides which evidence can satisfy a requirement. The
[scope file](design/verification-scope.toml) records what is still deferred, rather than
counting that work as verified.

## License

MIT

## Verification evidence and native adapter pilots

A spec tagged `[property]`, `[provable]`, or `[model]` requires the matching kind
of evidence. Untagged requirements expect tests. A model proof is not an
implementation proof. An expected failure, skipped case, or missing test run
does not satisfy an automated requirement. When more than one check is linked,
a failing check cannot be hidden by another passing one.

- `spec-test verify --require-issues` checks that every requirement has an existing
  local issue link. Without the flag, missing or broken links are warnings.
- `spec-test verify --evidence path.json --evidence-output combined.json` consumes
  an explicitly trusted runner receipt and exports the observed results. Supply
  fresh receipts from the same checkout. The schema validates shape and refuses
  duplicates, but does not authenticate the runner or source revision.
- `spec-test verify --scope design/verification-scope.toml` keeps the full report
  and enforces strict evidence for the supported requirements. This project's
  [reviewed scope](design/verification-scope.toml) lists the exact deferred IDs
  and reasons. Deferrals neither pass nor disappear; a new missing requirement,
  unexpected evidence for a deferred ID, a linked failure, or inconclusive
  required evidence still blocks. Plain `verify` without the scope continues to require evidence
  for the entire automated roadmap. Treat scope edits as product decisions
  in code review, not a way to dismiss regressions.
- `spec-test review-packet --output review.json` exports manual and
  `[ai_review]` requirements and optional hints. It calls no AI service and does
  not mark anything as passed. Review those items against the exact commit or
  artifact you inspected. In your PR or review log, record the revision,
  `spec_id`, `review_input_sha256`, reviewer, observation, and disposition
  (accepted, rejected, or not inspected). Re-export if the inputs change.
  The digest identifies the exported item, not the source revision or reviewer.
  Any AI suggestion is a draft until a human checks it. Do not pass this log
  or the packet to `verify --evidence`: manual decisions stay outside automated
  coverage.

Install `spec-test[hypothesis]` for generated implementation checks:

```python
from spec_test import property_test

@property_test("MATH-020", "Doubling produces an even integer")
def test_even(x: int):
    assert (2 * x) % 2 == 0
```

The adapter accepts explicit Hypothesis strategies and settings, and keeps its
native shrinking and replay. It does not turn generated tests into proofs.

The [Rust](adapters/rust/) and [TypeScript](adapters/typescript/) pilots verify
the same [queue admission requirement](design/specs/queue-only/queue.md).
They produce the same receipt format without using the same test runner. Rust
also supplies a separately runnable Kani harness; the ordinary Rust receipt
marks it skipped. TypeScript checks the real implementation without claiming
a TypeScript solver proof.

## Import JUnit results

Any runner that writes JUnit XML can supply evidence without a language adapter.
Nextest writes JUnit only for a profile that names a path, in
`.config/nextest.toml`:

```toml
[profile.ci.junit]
path = "junit.xml"
```

```sh
cargo nextest run --profile ci            # writes target/nextest/ci/junit.xml
spec-test receipt junit target/nextest/ci/junit.xml --runner nextest \
  --revision "$(git rev-parse HEAD)" -o nextest.json
spec-test verify --evidence nextest.json
```

A case names its rule with a `[GATE-001|test|two-owners]` tag anywhere in its
name (Vitest, Playwright), or, where a name cannot hold brackets (Rust), with a
final path segment `spec_gate_001_two_owners` for a test or `prop_gate_001`
for a property. A pass that needed a retry is `unknown`, and a report with no
tagged case is refused. See [the feature](design/features/verification/import-junit-results.md).

## Record Kani proofs and model checks

Prove a pure Rust function with [Kani](https://model-checking.github.io/kani/)
and record it. Name the harness after the rule, give it at least one
`kani::cover!`, and run it through spec-test:

```rust
#[kani::proof]
fn proof_queue_001_has_room() {
    let len: u8 = kani::any();
    let cap: u8 = kani::any();
    kani::cover!(len < cap, "room");
    kani::cover!(len >= cap, "full");
    match admit(len, cap) { Some(n) => assert!(n <= cap), None => assert!(len >= cap) }
}
```

```sh
spec-test receipt kani --root . -o kani.json -- -p my-crate
```

Kani calls a harness successful even when an assumption leaves no input, so a
harness passes here only when every cover was reached and its assertions were
reachable. See [the feature](design/features/verification/record-kani-proofs.md).

A `[model]` rule names the model invariants that state it:

```markdown
- **GATE-001** [model]: An entry has one owner.
  Model rules: gateway-entry#OneOwner
```

`spec-test receipt model probes.json -o model.json` reads a Nessa Docs probe
report (each model's baseline and its negative controls) and passes a binding
only when the unmodified model held the invariant and a negative control that
expected it actually broke it.

A rule can also name the scenarios its code must show. It then has two parts,
and it passes only when both do: the model rules need `model-proof` evidence,
and each scenario needs `test` or `property` evidence. Neither kind stands in
for the other.

```markdown
- **GATE-002** [model]: A stale write never lands.
  Model rules: gateway-entry#NoStaleWrite
  Required scenarios: write-after-takeover-is-refused
```

See [the feature](design/features/verification/record-model-checks.md).

## Count a recent nightly run

Imported scenario and model-rule evidence normally counts only for the exact
revision being verified. `verify --ancestor-evidence-hours HOURS` also counts a
receipt pinned to an ancestor of that revision whose commit is at most HOURS
before the verified commit, so a pull request can use slow checks that ran on
its base. HOURS measures the gap between the two commits, not when the run
happened. It only widens
which passes count: a failure from any run still fails the rule. With
`--evidence-revision`, receipts from such an ancestor load and any other
revision is still refused. The clone must hold that history
(`fetch-depth: 0` on GitHub Actions); a revision it lacks is reported. See [the feature](design/features/verification/accept-ancestor-evidence.md).

## Plan and run repository checks

From a Python, Rust or TypeScript project root:

```sh
spec-test plan
spec-test run-checks --trust-repo
```

`plan` only inspects manifests and prints the chosen commands as JSON. It
recognizes pytest, Cargo packages/workspaces, and Node packages with a test
script (using the declared package manager or an unambiguous lockfile).
Use `--root path` to inspect a subproject. Inspect the plan before running.
`run-checks` executes repository code, is not a sandbox, and does not install
dependencies. Only pass `--trust-repo` on a checkout you intend to execute.

For a monorepo, an unusual test setup, or a custom command, save a starter
with `spec-test plan --write-config` (never overwrites), or commit a
`spec-test.toml` with version 1 and one record per check:

```toml
schema_version = 1

[[checks]]
id = "web"
language = "typescript"
cwd = "packages/web"
argv = ["pnpm", "test"]
```

Use repository-relative working directories and argument arrays. An agent can
inspect or propose this config without executing anything. A native command
passing is not a spec-level receipt; use `spec-test verify --evidence …` for
requirement outcomes and optional prover receipts.

### Run tests directly linked to changed files

From the project root, generate a current v1 trace index and pass it to the existing runner. This example uses the TypeScript pilot after its dependencies have been installed.

```sh
node adapters/typescript/trace.mjs adapters/typescript/src/queue.ts \
  adapters/typescript/test/queue.test.ts > /tmp/spec-test-ts-index.json
spec-test run-checks --since HEAD --index /tmp/spec-test-ts-index.json --trust-repo
```

`--since HEAD` compares HEAD with the working tree. Use a base commit or a merge base to include committed branch changes. The command includes untracked, non-ignored files under `--root` and considers both names on a rename. Trace paths are relative to that root. Repeat `--index` for additional current indexes and keep generated indexes outside the checkout or in an ignored directory.

For each changed implementation file, spec-test runs the verification symbols linked to its rule IDs in the same language. For a changed verification file, it runs the indexed verification symbols in that file. A target reached multiple times executes once. Output names the changed path, rule, native test and outcome. Direct selection depends on the supplied index; v1 has no revision or completeness attestation, and this command follows no downstream dependencies.

The TypeScript runner supports the pilot’s top-level `specTest` and `specProperty` calls in packages with the plain `vitest run` test script and Vitest 4 installed. Python accepts supplied v1 rows with language `python` and exact pytest symbols such as `test_release` or `TestRelease::test_paid`, including their collected parameterizations. The repository ships source-index producers for TypeScript and Rust. Rust/Kani proof symbols, arbitrary annotated helpers and custom runner commands currently report incomplete. Use the normal project verification workflow for these.

Exit **0** means the directly selected tests ran and passed. Exit **1** means a selected run failed. Exit **2** means empty, incomplete, or invalid selection, including unmapped files and skipped or missing targets. On a mixed diff the mapped tests still run and every unmapped path is printed. To execute the ordinary native plan, omit both `--since` and `--index`.

### Execute downstream rules affected by a Git diff

```sh
spec-test run-checks --root . --since HEAD --impact --trust-repo --result-json /tmp/impact-result.json
```

A changed writer can break an unchanged reader. This mode follows the dependency paths in both the base commit and the working tree, including declared state, event, and configuration dependencies. It prints the paths, runs each affected rule's collected pytest cases (including parameterizations), and records the observed test IDs and outcomes.

A project can attest that it has reviewed the downstream dependencies of specific files. In `design/impact.toml`, list those filenames before the dependency table. For example:

```toml
closed_files = ["writer.py"]
[depends_on]
"state:receipts" = ["writer.py::record"]
"reader.py::count" = ["state:receipts"]
"READ-001" = ["reader.py::count"]
```

This declaration is a maintained assertion about the project. An undeclared database reader, callback or remote service can invalidate it. Only claim closure when all consumer rules are represented. A narrower run requires closure for every changed file on both sides, a dependency path to a known rule, required scenarios in the spec, and runnable pytest bindings. An opaque change, modified dependency map or incomplete inventory widens execution to the configured native project suite. Pytest can account for tests it collects or explicitly deselects. A custom collector that silently hides an undeclared variant before discovery falls outside this guarantee. Coverage ends at the configured project boundary. External services need their own checks or a configured cross-service test.

The JSON distinguishes selected execution and full fallback, gives the reasons, and names tests that actually reached the call phase. Exit 1 means a check failed. Exit 2 means evidence is incomplete or no tests ran. Selective downstream execution currently supports pytest. Rust, TypeScript and custom plans run through their existing commands on fallback and lack per-scenario receipts in this mode.
