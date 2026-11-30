"""Private subprocess plugin that records pytest events rather than parsing stdout."""

import json
from pathlib import Path

import pytest


def pytest_addoption(parser):
    parser.addoption("--spec-test-receipt", type=str)
    parser.addoption("--spec-test-only", type=str)
    parser.addoption("--spec-test-impact", type=str)


def pytest_configure(config):
    receipt = Receipt(config.getoption("--spec-test-receipt"))
    config.pluginmanager.register(receipt)
    if impact := config.getoption("--spec-test-impact"):
        from .downstream import ImpactItems

        config.pluginmanager.register(ImpactItems(json.loads(Path(impact).read_text()), receipt))
    if allowed := config.getoption("--spec-test-only"):
        config.pluginmanager.register(DirectItems(json.loads(Path(allowed).read_text(encoding="utf-8")), receipt))


class DirectItems:
    """Keep extra collection arguments from introducing unrelated test bodies."""

    def __init__(self, selectors, receipt):
        self.receipt = receipt
        self.allowed = {}
        for selector, rules in selectors.items():
            file, _, name = selector.partition("::")
            self.allowed[Path(file).resolve(), name] = set(rules)

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config, items):
        kept, dropped = [], []
        for item in items:
            name = item.nodeid.partition("::")[2].split("[", 1)[0]
            expected = self.allowed.get((item.path.resolve(), name), set())
            actual = {link[0] for link in getattr(getattr(item, "obj", None), "_spec_links", ())}
            if actual and expected - actual:
                self.receipt.conflicts[item.nodeid] = sorted(expected - actual)
            if expected and (not actual or actual & expected):
                kept.append(item)
            else:
                dropped.append(item)
        items[:] = kept
        if dropped:
            config.hook.pytest_deselected(items=dropped)


class Receipt:
    def __init__(self, output):
        self.output = output
        self.tests = {}
        self.failures = {}
        self.conflicts = {}
        self.links = {}
        self.widened = []
        self.retry_options = None
        self.selected = set()
        self.deselected = set()

    def record_links(self, items):
        for item in items:
            self.links[item.nodeid] = getattr(getattr(item, "obj", None), "_spec_links", ())

    def pytest_deselected(self, items):
        self.record_links(items)
        self.deselected.update(item.nodeid for item in items)

    def pytest_collection_finish(self, session):
        self.record_links(session.items)
        self.selected.update(item.nodeid for item in session.items)

    def pytest_runtest_logreport(self, report):
        if report.failed:
            self.failures[report.nodeid] = report.longreprtext[-4000:]
        self.tests.setdefault(report.nodeid, []).append(
            (report.when, report.outcome, getattr(report, "wasxfail", None) is not None)
        )

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session, exitstatus):
        if self.output:
            with open(self.output, "w", encoding="utf-8") as file:
                json.dump(
                    {
                        "root": str(session.config.rootpath),
                        "widened": self.widened,
                        "retry_options": self.retry_options,
                        "tests": self.tests,
                        "failures": self.failures,
                        "links": self.links,
                        "conflicts": self.conflicts,
                        "selected": sorted(self.selected),
                        "deselected": sorted(self.deselected),
                    },
                    file,
                )
