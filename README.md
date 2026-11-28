# spec-test

**Make AI-generated code trustworthy through specification-driven development.**

Stop reviewing code. Start verifying specs.

---

## The Problem

AI writes code 100x faster than humans can review it. Traditional code review is now the bottleneck:

```
Human writes code     -->  Human reviews code     -->  Ship
      (slow)                    (slow)

AI writes code        -->  Human reviews code     -->  Ship
      (fast)                    (slow)
                                  ^
                            BOTTLENECK
```

You cannot keep up. And the code AI generates is often correct, but *how do you know?*

## The Solution

**Shift review from CODE to SPECS.**

Specs are 10x smaller than implementations. Passing verification provides evidence for each checked requirement. It does not cover requirements, code paths, or runtime behavior that the checks do not model.

```
                         +------------------+
                         |    YOU REVIEW    |
                         |      SPECS       |
                         |   (10 minutes)   |
                         +--------+---------+
                                  |
                                  v
+----------------+     +-------------------+     +-----------------+
|  AI Generates  | --> |    spec-test      | --> |  Verified Code  |
|     Code       |     |     VERIFIES      |     |   Ready to Ship |
+----------------+     +-------------------+     +-----------------+
```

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

Creates:
```
design/
  issues/     # Why - intentions, decisions
  specs/      # What - formal requirements
  prompts/    # How - AI instructions
```

### 2. Write an Issue First

Document *why* before *what*:

```markdown
# design/issues/001-user-auth.md

## Summary
Add user authentication to the API.

## Motivation
Users need secure access to their data.

## Decision
Use JWT tokens with 24h expiry.
```

### 3. Define Specs

```markdown
# design/specs/auth.md

## User Authentication

### Related Issue
- [001-user-auth](../issues/001-user-auth.md)

### Requirements
- **AUTH-001**: User can login with valid email and password
- **AUTH-002**: Invalid credentials return 401 error
- **AUTH-003**: JWT token expires after 24 hours
- **AUTH-010** [integration]: User session persists to database
```

### 4. Implement with Tests

```python
from spec_test import spec

@spec("AUTH-001", "User can login with valid email and password")
def test_login_success():
    result = login("user@example.com", "password123")
    assert result.success
    assert result.token is not None
```

### 5. Add Runtime Contracts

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

### 6. Verify

```bash
$ spec-test verify

╭─────────────────────────────────────────╮
│   Specification Verification Report     │
╰─────────────────────────────────────────╯

✓ AUTH-001: User can login with valid email and password
✓ AUTH-002: Invalid credentials return 401 error
✓ AUTH-003: JWT token expires after 24 hours
! AUTH-010: No test

Summary: 3 passing, 0 failing, 1 missing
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
Write Issue --> Define Specs --> Implement Code --> Verify --> Review
    |               |                 |               |          |
  (why)           (what)            (how)          (check)    (approve)
```

### Add to CLAUDE.md

```markdown
## Specification-Driven Development

This project uses spec-test. Every behavior must be backed by a passing test.

## Architecture
- Pure functions for business logic (Functional Core)
- Dependency Injection for I/O (Imperative Shell)
- Integration tests only for verifying real I/O

## Rules
1. Write an issue before writing specs
2. Every spec ID must have a corresponding @spec test
3. Run `spec-test verify` before committing
4. Prefer pure functions; push side effects to edges
```

### AI Agent Skills

Initialize with skills for Claude:

```bash
spec-test init
```

Installs skills to `.claude/skills/`:
- `spec-workflow/SKILL.md` - Complete development workflow
- `spec-issue/SKILL.md` - Writing issues
- `spec-feature/SKILL.md` - Defining specifications
- `spec-implement/SKILL.md` - Implementation with architecture principles
- `spec-verify/SKILL.md` - Running verification

## Commands

```bash
spec-test verify              # Verify all specs have passing tests
spec-test verify --proofs --proof-module my_package.proofs --fail-on-unknown
spec-test verify --coverage   # Include code coverage analysis
spec-test list-specs          # List all specifications
spec-test list-specs -i       # Show related issues for each spec
spec-test check AUTH-001      # Verify single spec
spec-test init                # Initialize spec-test in a project
spec-test context             # Output CLAUDE.md for LLM context
```

## Roadmap

> **Note:** spec-test is in active development.

- [x] Spec-to-test linking with `@spec` decorator
- [x] Runtime contracts with `@contract` (requires/ensures/invariants)
- [x] `old()` support for comparing pre/post state
- [x] Z3 proofs for single-return integer/Boolean functions
- [ ] Broader proof support and per-spec proof evidence in the main report
- [x] Issues-first workflow with `design/` structure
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

---

**Stop reviewing code. Start verifying specs.**

```bash
pip install spec-test
```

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
