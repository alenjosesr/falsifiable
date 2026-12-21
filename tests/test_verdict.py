import itertools
from dataclasses import replace

import pytest

from falsifiable import changes, config, verdict
from falsifiable import classify as c
from falsifiable import verdicts as v
from falsifiable.tamper import Finding


def inp(*classes, **kw):
    tests = [verdict.ClassifiedTest(f"t{i}", cls) for i, cls in enumerate(classes)]
    base = dict(name=".", source_changed=True, tests_changed=True, run_set_empty=not tests,
                only_tests=False, tests=tests)  # fmt: skip
    base.update(kw)
    return verdict.PackageInput(**base)


UNVERIFIED = Finding("tests/test_a.py", 3, "skip-added", "unverified", "skip added")
CAVEAT = Finding("tests/test_a.py", 3, "test-deleted", "caveat", "test_b deleted")


@pytest.mark.parametrize("p, others, expected", [
    # step 1
    (inp(c.PROOF, tampering=[UNVERIFIED]), None, v.UNVERIFIED),
    # step 2
    (inp(source_changed=False, tests_changed=False), None, v.SKIPPED),
    # step 3 and its exception
    (inp(c.PROOF, check_error="time limit"), None, v.COULDNT),
    (inp(c.GREEN, check_error="time limit", head_red_changed_before_timeout=True), None, v.FAILING),
    # step 4
    (inp(head_error="environment"), None, v.COULDNT),
    (inp(head_error="test-code"), None, v.FAILING),
    (inp(head_error="source", base_passed_any=True), None, v.BREAKS),
    (inp(head_error="source", run_set_has_changed=True), None, v.FAILING),
    (inp(head_error="source"), None, v.COULDNT),
    # step 5, and not for a change with only tests
    (inp(c.GREEN, base_error=True), None, v.COULDNT),
    (inp(c.GREEN, base_error=True, source_changed=False), None, v.TESTS_ONLY),
    # steps 6 and 7
    (inp(c.PROOF, c.BREAKS, c.FAILING), None, v.BREAKS),
    (inp(c.PROOF, c.FAILING), None, v.FAILING),
    # step 8
    (inp(), None, v.NO_TESTS),
    (inp(refactor="split parse"), None, v.NO_TESTS),
    (inp(refactor="split parse", refactor_matched=True), None, "restart"),
    # steps 9 and 10
    (inp(c.PROOF, c.GREEN, c.COULDNT), None, v.PROVEN),
    (inp(c.WEAK, c.GREEN), None, v.PROVEN_WEAK),
    # step 11, both cases
    (inp(c.GREEN, source_changed=False), None, v.TESTS_ONLY),
    (inp(c.GREEN, c.COULDNT, source_changed=False), None, v.COULDNT),
    (inp(c.GREEN, c.COULDNT, only_tests=True), True, v.TESTS_ONLY),
    (inp(c.GREEN, only_tests=True), False, v.NOT_PROVEN),
    # step 12
    (inp(c.GREEN, refactor="split parse"), None, v.REFACTOR),
    (inp(c.GREEN, refactor="split parse", refused_refactor=True), None, v.NOT_PROVEN),
    # step 13 and 14
    (inp(c.GREEN, c.STILL), None, v.NOT_PROVEN),
    (inp(c.GREEN, c.COULDNT), None, v.COULDNT),
    (inp(c.GREEN, base_uncertain=True), None, v.COULDNT),
    (inp(c.GREEN, deps_changed_no_own=True), None, v.COULDNT),
    (inp(c.STILL), None, v.COULDNT),
])  # fmt: skip
def test_every_step_reachable(p, others, expected):
    assert verdict.package_verdict(p, others)[0] == expected


def test_caveats_and_unchecked_tests_are_listed_beside_proven():
    verdict_, reasons = verdict.package_verdict(inp(c.PROOF, c.STILL, tampering=[CAVEAT]), None)
    assert verdict_ == v.PROVEN
    assert any("test_b deleted" in r for r in reasons)
    assert any("still failing" in r for r in reasons)


def test_exhaustive_always_returns_a_verdict():
    allowed = set(v.ORDER) | {"restart"}
    for counts in itertools.product((0, 1, 2), repeat=len(c.CLASSES)):
        classes = [cls for cls, n in zip(c.CLASSES, counts) for _ in range(n)]
        for source, only, ref, uncertain, deps, others in itertools.product(
            (True, False),
            (True, False),
            (None, "r"),
            (True, False),
            (True, False),
            (None, True, False),
        ):
            p = inp(*classes, source_changed=source, only_tests=only, refactor=ref,
                    refactor_matched=bool(ref), base_uncertain=uncertain, deps_changed_no_own=deps)  # fmt: skip
            result, reasons = verdict.package_verdict(p, others)
            assert result in allowed and isinstance(reasons, list)
            if result == "restart":  # at most once: after it the run set is not empty
                again = replace(
                    p, run_set_empty=False, tests=[verdict.ClassifiedTest("m", c.GREEN)]
                )
                assert verdict.package_verdict(again, others)[0] in v.ORDER


def test_cross_package_tests_only_beside_proven():
    proven = verdict.package_verdict(inp(c.PROOF), None)[0]
    test_only = inp(c.GREEN, c.COULDNT, only_tests=True)
    result, reasons = verdict.package_verdict(test_only, proven in verdict.PROOFS)
    assert result == v.TESTS_ONLY and any("couldn't check" in r for r in reasons)
    # tests only sits before proven in the order (6.7); what matters is that it is no problem
    assert verdict.overall({"a": proven, "b": result}) == v.TESTS_ONLY
    not_proven = verdict.package_verdict(inp(c.GREEN, only_tests=True), False)[0]
    assert verdict.overall({"a": v.NO_TESTS, "b": not_proven}) == v.NOT_PROVEN


def test_overall_order():
    for i, first in enumerate(v.ORDER):
        for later in v.ORDER[i:]:
            assert verdict.overall({"a": later, "b": first}) == first
    assert verdict.overall({}) == v.SKIPPED


def test_overall_over_every_three_package_combination():
    for combo in itertools.product(v.ORDER, repeat=3):
        result = verdict.overall(dict(zip("abc", combo)))
        assert result == min(combo, key=v.ORDER.index)


@pytest.fixture
def mono(repo):
    repo.write("libs/core/pyproject.toml", "[project]\nname = 'core'\n")
    repo.write("libs/core/src/core/parse.py", "def parse(s):\n    return s\n")
    repo.write("apps/api/pyproject.toml", "[project]\nname = 'api'\n")
    repo.write("apps/api/tests/test_api.py", "def test_x():\n    assert 1\n")
    repo.write("apps/api/tests/test_other.py", "import json\n\ndef test_y():\n    assert 1\n")
    base = repo.commit()
    repo.write(
        "libs/core/src/core/parse.py",
        "def parse(s):\n    return s.strip()\n\ndef tokens(s):\n    return s.split()\n",
    )
    repo.write(
        "apps/api/tests/test_api.py",
        "from core.parse import parse\n\ndef test_x():\n    assert parse(' a') == 'a'\n",
    )
    repo.write("apps/api/tests/test_other.py", "import json\n\ndef test_y():\n    assert 2\n")
    head = repo.commit()
    return repo, changes.analyze(repo.root, base, head, config.Config())


def test_covered_by_frame_in_package(mono):
    repo, ch = mono
    proof = verdict.Proof("apps/api/tests/test_other.py", "libs/core/src/core/parse.py", None)
    assert verdict.covered("libs/core", [proof], ch, repo.root)


def test_covered_by_missing_name_defined_in_package(mono):
    repo, ch = mono
    proof = verdict.Proof("apps/api/tests/test_other.py", "apps/api/tests/test_other.py", "tokens")
    assert verdict.covered("libs/core", [proof], ch, repo.root)


def test_covered_by_direct_import(mono):
    repo, ch = mono
    proof = verdict.Proof("apps/api/tests/test_api.py", "apps/api/tests/test_api.py", None)
    assert verdict.covered("libs/core", [proof], ch, repo.root)


def test_not_covered(mono):
    repo, ch = mono
    proof = verdict.Proof("apps/api/tests/test_other.py", "apps/api/tests/test_other.py", "nothing")
    assert not verdict.covered("libs/core", [proof], ch, repo.root)
