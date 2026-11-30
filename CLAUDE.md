# Spec-test agent instructions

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

## Versioning

Follow semantic versioning (0.MINOR.PATCH) in pre-1.0:

- **PATCH** (0.x.Y): Bug fixes, performance improvements, refactoring
- **MINOR** (0.X.0): New features, breaking changes (API changes)
- **MAJOR** (X.0.0): Reserved for 1.0.0+ stable release

Examples:
- Performance optimization: 0.3.3 → 0.3.4 ✓
- Bug fix: 0.3.3 → 0.3.4 ✓
- New feature: 0.3.3 → 0.4.0 ✓
- Breaking change: 0.3.3 → 0.4.0 ✓
