import itertools
import types
from pathlib import Path

import pytest

import spec_test.verifier as verifier
from spec_test import spec
from spec_test.evidence import Evidence
from spec_test.types import SpecRequirement, SpecStatus, VerificationType

CURRENT, ANCESTOR, OLDER, STALE = "c" * 40, "a" * 40, "b" * 40, "f" * 40
AGES = {ANCESTOR: 3600, OLDER: 7200}
EVERY = [None] + [(status, pin) for status in ("passed", "failed", "skipped") for pin in (CURRENT, ANCESTOR, STALE)]
POOL = [
    (("test", "r1", "s", None), EVERY),
    (("property", "r2", "s", None), EVERY),
    (("model-proof", "tlc", None, "d#I"), EVERY),
    (("model-proof", "tlc2", None, "d#I"), [None, ("failed", ANCESTOR), ("passed", CURRENT), ("failed", STALE)]),
    (("test", "r3", None, None), [None, ("passed", CURRENT), ("failed", CURRENT), ("skipped", CURRENT)]),
    (("model-proof", "tlc3", "s", None), [None, ("passed", CURRENT)]),
]
SHAPES = [
    (kind, scenarios, bindings)
    for kind in (VerificationType.TEST, VerificationType.MODEL)
    for scenarios in ((), ("s",))
    for bindings in ((), ("d#I",))
]


def rule(kind, scenarios, bindings):
    return SpecRequirement("A-001", "rule", Path("a.md"), 1, kind, required_scenarios=scenarios, model_rules=bindings)


def checks_for(outcomes):
    checks = []
    for ((kind, runner, scenario, binding), _), outcome in zip(POOL, outcomes):
        if outcome is not None:
            status, pin = outcome
            name = binding or f"{runner}-case"
            checks.append(Evidence("A-001", kind, runner, name, status, scenario=scenario, source_revision=pin))
    return checks


def expected(kind, scenarios, bindings, checks):
    code = {"test", "property"} if kind == VerificationType.MODEL else {kind.value}
    slots = [[c for c in checks if c.kind in code and c.scenario == name] for name in scenarios]
    slots += [[c for c in checks if c.kind == "model-proof" and c.name == name] for name in bindings]
    order = {CURRENT: 2, ANCESTOR: 1}
    replaced, gap = set(), False
    for slot in slots:
        newest = max((order[c.source_revision] for c in slot if c.source_revision in order), default=None)
        if newest is None:
            gap = True
        else:
            replaced |= {c.key for c in slot if order.get(c.source_revision) != newest}
    standing = [c for c in checks if c.key not in replaced]
    wanted = code | ({"model-proof"} if bindings or kind == VerificationType.MODEL else set())
    whole = ([kind.value] if kind != VerificationType.MODEL and not scenarios else []) + (
        ["model-proof"] if kind == VerificationType.MODEL and not bindings else [])
    if any(c.status == "failed" for c in standing):
        return SpecStatus.FAILING
    if gap:
        return SpecStatus.UNKNOWN
    if any(not any(c.kind == w for c in standing) for w in whole):
        return SpecStatus.PENDING
    if any(c.status != "passed" for c in standing if c.kind in wanted):
        return SpecStatus.UNKNOWN
    return SpecStatus.PASSING


def mismatches(reconcile, limit=1):
    found = []
    for shape in SHAPES:
        for outcomes in itertools.product(*(choices for _, choices in POOL)):
            if outcomes[0] and outcomes[1] and outcomes[0][1] == outcomes[1][1] == ANCESTOR:
                outcomes = (outcomes[0], (outcomes[1][0], OLDER), *outcomes[2:])
            checks = checks_for(outcomes)
            keys = {c.key for c in checks}
            got, _ = reconcile(rule(*shape), checks, keys, CURRENT, AGES)
            if got != expected(*shape, checks):
                found.append((shape, outcomes, got))
                if len(found) >= limit:
                    return found
    return found


@spec("MODEL-003", "Every small rule and evidence mix matches the feature")
def test_every_small_rule_and_evidence_mix_matches_the_feature():
    assert mismatches(verifier.reconcile_rule) == []


def status(kind, scenarios, bindings, *outcomes):
    checks = checks_for(outcomes + (None,) * (len(POOL) - len(outcomes)))
    return verifier.reconcile_rule(rule(kind, scenarios, bindings), checks, {c.key for c in checks}, CURRENT, AGES)[0]


MODEL = VerificationType.MODEL
PASS, FAIL = ("passed", CURRENT), ("failed", CURRENT)


@spec("MODEL-003", "Both parts passing pass the rule", scenario="both-parts-pass")
def test_both_parts_pass():
    assert status(MODEL, ("s",), ("d#I",), PASS, None, PASS) == SpecStatus.PASSING
    assert status(MODEL, ("s",), ("d#I",), None, PASS, PASS) == SpecStatus.PASSING


@spec("MODEL-003", "A model pass does not stand in for a scenario", scenario="model-part-alone-is-not-enough")
def test_model_part_alone_is_not_enough():
    assert status(MODEL, ("s",), ("d#I",), None, None, PASS, None, None, PASS) == SpecStatus.UNKNOWN


@spec("MODEL-003", "Scenario tests do not stand in for a model", scenario="scenarios-alone-are-not-enough")
def test_scenarios_alone_are_not_enough():
    assert status(MODEL, ("s",), ("d#I",), PASS, PASS) == SpecStatus.UNKNOWN
    assert status(MODEL, ("s",), (), PASS, PASS) == SpecStatus.PENDING


@spec("MODEL-003", "A failure in either part fails the rule", scenario="failure-in-either-part-fails")
def test_failure_in_either_part_fails():
    assert status(MODEL, ("s",), ("d#I",), FAIL, None, PASS) == SpecStatus.FAILING
    assert status(MODEL, ("s",), ("d#I",), PASS, None, FAIL) == SpecStatus.FAILING


MUTANTS = {
    "model proof counts for a scenario": (
        "code_kinds = {VerificationType.TEST.value, VerificationType.PROPERTY.value} if",
        "code_kinds = {VerificationType.TEST.value, VerificationType.PROPERTY.value, model} if",
    ),
    "model rules are not read": ("for binding in spec.model_rules\n", "for binding in ()\n"),
    "a replaced failure still fails": (
        "considered = [c for c in all_checks if c.key not in ignored]", "considered = list(all_checks)",
    ),
    "an ancestor outranks the verified revision": (
        "return (1, -ancestors[check.source_revision])", "return (3, -ancestors[check.source_revision])",
    ),
    "a foreign revision counts": ("        return None\n\n    kind =", "        return (0, 0)\n\n    kind ="),
}


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_negative_control_each_planted_mistake_is_caught(name):
    source = Path(verifier.__file__).read_text(encoding="utf-8")
    old, new = MUTANTS[name]
    assert source.count(old) == 1
    module = types.ModuleType("mutant")
    module.__dict__.update(vars(verifier))
    exec(compile(source.replace(old, new), "mutant", "exec"), module.__dict__)
    assert mismatches(module.reconcile_rule)
