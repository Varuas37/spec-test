import itertools
import types
from dataclasses import replace
from pathlib import Path

import pytest

import spec_test.verifier as verifier
from spec_test import spec
from spec_test.evidence import Evidence
from spec_test.types import SpecRequirement, SpecStatus, VerificationType

CURRENT, ANCESTOR, OLDER, FOREIGN = "c" * 40, "a" * 40, "b" * 40, "f" * 40
MODEL = VerificationType.MODEL
STATUSES = ("passed", "failed", "skipped", "unknown")
EVERY = [None] + [(status, pin) for status in STATUSES for pin in (CURRENT, ANCESTOR, FOREIGN, None)]
POOL = [
    (("test", "r1", "s", None), EVERY),
    (("property", "r2", "s", None), [None, ("passed", OLDER), ("failed", OLDER), ("passed", "local")]),
    (("model-proof", "tlc", None, "d#I"), [None] + [(status, None) for status in STATUSES]),
    (("test", "r3", None, None), [None, ("passed", CURRENT), ("skipped", CURRENT), ("failed", FOREIGN)]),
    (("model-proof", "tlc2", "s", None), [None, ("passed", CURRENT)]),
]
SHAPES = [
    (kind, scenarios, bindings)
    for kind in (VerificationType.TEST, VerificationType.PROPERTY, MODEL)
    for scenarios in ((), ("s",))
    for bindings in ((), ("d#I",))
]
CONTEXTS = [(CURRENT, {ANCESTOR: 3600, OLDER: 7200}), (CURRENT, {}), (None, {})]


def rule(kind, scenarios, bindings):
    return SpecRequirement("A-001", "rule", Path("a.md"), 1, kind, required_scenarios=scenarios, model_rules=bindings)


def checks_for(outcomes):
    checks, imported = [], set()
    for ((kind, runner, scenario, binding), _), outcome in zip(POOL, outcomes):
        if outcome is None:
            continue
        status, pin = outcome
        check = Evidence("A-001", kind, runner, binding or f"{runner}-case", status, scenario=scenario,
                         source_revision=None if pin == "local" else pin)
        checks.append(check)
        if pin != "local":
            imported.add(check.key)
    return checks, imported


def every_case():
    for shape in SHAPES:
        for outcomes in itertools.product(*(choices for _, choices in POOL)):
            for revision, ancestors in CONTEXTS:
                checks, imported = checks_for(outcomes)
                yield rule(*shape), checks, imported, revision, ancestors


def code_kinds(rule):
    return {"test", "property"} if rule.verification_type == MODEL else {rule.verification_type.value}


def counts(check, imported, revision, ancestors):
    return check.key not in imported or (revision is not None and check.source_revision in {revision, *ancestors})


def broken_promises(reconcile):
    for rule_, checks, imported, revision, ancestors in every_case():
        got, _ = reconcile(rule_, checks, imported, revision, ancestors)
        code = code_kinds(rule_)
        if any(c.status == "failed" for c in checks) and got != SpecStatus.FAILING:
            yield "a failure in either part fails the rule", rule_, checks, revision, ancestors, got
        if ancestors:
            pinned = [replace(c, source_revision=CURRENT) if c.source_revision in ancestors else c for c in checks]
            if reconcile(rule_, pinned, imported, revision, {})[0] != got:
                yield "a counted ancestor differs from the verified revision", rule_, checks, revision, ancestors, got
        if got != SpecStatus.PASSING:
            continue
        for name in rule_.required_scenarios:
            if not any(c.kind in code and c.scenario == name and c.status == "passed"
                       and counts(c, imported, revision, ancestors) for c in checks):
                yield "a scenario passed without counted code evidence", rule_, checks, revision, ancestors, got
        for name in rule_.model_rules:
            if not any(c.kind == "model-proof" and c.name == name and c.status == "passed" for c in checks):
                yield "a model rule passed without model evidence", rule_, checks, revision, ancestors, got
        own = "model-proof" if rule_.verification_type == MODEL else rule_.verification_type.value
        if not any(c.kind == own and c.status == "passed" for c in checks) and not (
                rule_.verification_type == MODEL and rule_.model_rules) and not (
                rule_.verification_type != MODEL and rule_.required_scenarios):
            yield "a rule with no named part passed without evidence of its own kind", rule_, checks, revision, ancestors, got
        if rule_.verification_type == MODEL and not any(c.kind == "model-proof" for c in checks):
            yield "a model rule passed with no model-proof evidence", rule_, checks, revision, ancestors, got
        named_code = rule_.verification_type != MODEL or bool(rule_.required_scenarios)
        named_model = bool(rule_.model_rules) or rule_.verification_type == MODEL
        for c in checks:
            part = (c.kind in code and named_code) or (c.kind == "model-proof" and named_model)
            if part and c.status != "passed":
                yield "a rule passed beside evidence of its own parts that did not pass", rule_, checks, revision, ancestors, got


def first_broken(reconcile):
    return next(iter(broken_promises(reconcile)), None)


@spec("MODEL-003", "Every small rule and evidence mix keeps the feature's promises")
def test_every_small_rule_and_evidence_mix_keeps_the_promises():
    assert first_broken(verifier.reconcile_rule) is None


@spec("AGE-001", "Without ancestors, a pin to another revision never counts for a scenario")
def test_without_ancestors_a_foreign_pin_never_counts():
    for rule_, checks, imported, revision, ancestors in every_case():
        if ancestors or not rule_.required_scenarios:
            continue
        got, _ = verifier.reconcile_rule(rule_, checks, imported, revision, ancestors)
        code = code_kinds(rule_)
        if got == SpecStatus.PASSING:
            assert any(c.kind in code and c.scenario == "s" and (c.key not in imported or (
                revision and c.source_revision == revision)) for c in checks)


def status(kind, scenarios, bindings, *outcomes):
    checks, imported = checks_for(outcomes + (None,) * (len(POOL) - len(outcomes)))
    return verifier.reconcile_rule(rule(kind, scenarios, bindings), checks, imported, CURRENT, {ANCESTOR: 3600})[0]


PASS, FAIL = ("passed", CURRENT), ("failed", CURRENT)
MODEL_PASS, MODEL_FAIL = ("passed", None), ("failed", None)


@spec("MODEL-003", "Both parts passing pass the rule", scenario="both-parts-pass")
def test_both_parts_pass():
    assert status(MODEL, ("s",), ("d#I",), PASS, None, MODEL_PASS) == SpecStatus.PASSING
    assert status(MODEL, ("s",), ("d#I",), None, ("passed", "local"), MODEL_PASS) == SpecStatus.PASSING
    assert status(VerificationType.TEST, ("s",), ("d#I",), PASS, None, MODEL_PASS) == SpecStatus.PASSING


@spec("MODEL-003", "A model pass does not stand in for a scenario", scenario="model-part-alone-is-not-enough")
def test_model_part_alone_is_not_enough():
    assert status(MODEL, ("s",), ("d#I",), None, None, MODEL_PASS, None, PASS) == SpecStatus.UNKNOWN


@spec("MODEL-003", "Scenario tests do not stand in for a model", scenario="scenarios-alone-are-not-enough")
def test_scenarios_alone_are_not_enough():
    assert status(MODEL, ("s",), ("d#I",), PASS) == SpecStatus.UNKNOWN
    assert status(MODEL, ("s",), (), PASS) == SpecStatus.PENDING


@spec("MODEL-003", "A failure in either part fails the rule", scenario="failure-in-either-part-fails")
def test_failure_in_either_part_fails():
    assert status(MODEL, ("s",), ("d#I",), FAIL, None, MODEL_PASS) == SpecStatus.FAILING
    assert status(MODEL, ("s",), ("d#I",), PASS, None, MODEL_FAIL) == SpecStatus.FAILING


MUTANTS = {
    "model proof counts for a scenario": (
        "code = {VerificationType.TEST.value, VerificationType.PROPERTY.value} if",
        "code = {VerificationType.TEST.value, VerificationType.PROPERTY.value, model} if",
    ),
    "model rules are not read": ("    for binding in spec.model_rules:\n", "    for binding in ():\n"),
    "ancestors are not counted": ("counted = {revision, *(ancestors or {})} if", "counted = {revision} if"),
    "a foreign pin counts": ("c.source_revision not in counted for c in candidates", "False for c in candidates"),
    "a failure is ignored once a newer pass exists": (
        'elif any(c.status == "failed" for c in all_checks):',
        'elif any(c.status == "failed" for c in all_checks) and not any(c.status == "passed" for c in all_checks):',
    ),
    "a skipped model proof does not hold the rule back": (
        "| (\n        {model} if", "| (\n        set() if",
    ),
    "a rule with no named part passes on another kind": (
        "        whole.append(kind.value)\n", "        pass\n",
    ),
}


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_negative_control_each_planted_mistake_is_caught(name):
    source = Path(verifier.__file__).read_text(encoding="utf-8")
    old, new = MUTANTS[name]
    assert source.count(old) == 1
    module = types.ModuleType("mutant")
    module.__dict__.update(vars(verifier))
    exec(compile(source.replace(old, new), "mutant", "exec"), module.__dict__)
    assert first_broken(module.reconcile_rule) is not None
