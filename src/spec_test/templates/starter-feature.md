# Verify a starter project

## User intent

A developer trying spec-test wants to see which written rules have passing checks and which still need evidence. This feature exercises both outcomes in one run.

## Requirements

- **EXAMPLE-001**: A starter requirement with passing evidence is reported as passing.
  Required scenarios: passing-check
- **EXAMPLE-002**: A starter requirement without evidence is reported as missing and verification exits nonzero.
- **EXAMPLE-003** [manual]: Code follows project naming conventions.

## Plan

- [ ] `verify-passing-rule` Run verification with a passing check linked to EXAMPLE-001.
- [ ] `check-missing-evidence` Omit the check for EXAMPLE-002 and observe the missing rule and exit status.

## Adversarial review

Could the verifier mark every rule as passing when just one check succeeds? Compare the result for each ID with the actual evidence. A complete run should report both outcomes.
