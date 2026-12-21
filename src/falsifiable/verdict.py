"""The verdict procedure inside a package (6.7) and the rules across packages (6.3.1)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from falsifiable import changes
from falsifiable import classify as c
from falsifiable import verdicts as v

PROOFS = {v.PROVEN, v.PROVEN_WEAK}


@dataclass
class ClassifiedTest:
    id: str
    cls: str  # one of classify.CLASSES
    reason: str = ""


@dataclass
class PackageInput:
    name: str
    source_changed: bool  # for the whole change, not this package (6.3.1)
    tests_changed: bool  # this package has touched test files
    run_set_empty: bool
    only_tests: bool  # this package's only edits are tests
    tests: list = field(default_factory=list)  # ClassifiedTest
    head_error: str | None = None  # environment, test-code or source when head had no results
    base_error: bool = False  # a base run was needed and produced no results
    check_error: str | None = None  # why the check as a whole couldn't run
    head_red_changed_before_timeout: bool = False
    base_passed_any: bool = False  # a touched test passed on the base (step 4)
    run_set_has_changed: bool = False  # the run set holds a changed test (step 4)
    refactor: str | None = None  # the declared reason
    refactor_matched: bool = False  # existing tests of the changed files were found (6.9)
    refused_refactor: bool = False  # declared after a not-proven nudge, with new cases (6.8)
    base_uncertain: bool = False
    deps_changed_no_own: bool = False
    tampering: list = field(default_factory=list)  # tamper.Finding


def _listed(tests: list, cls: str) -> list:
    return [f"{t.id}: {cls}" + (f" ({t.reason})" * bool(t.reason)) for t in tests if t.cls == cls]


def package_verdict(p: PackageInput, others_proven: bool | None) -> tuple:
    """Steps 1 to 14 of 6.7. Returns (verdict, reasons); "restart" asks the caller to run
    the refactor's matched tests and call again (step 8)."""
    reasons = [f"{f.path}:{f.line} {f.detail}" for f in p.tampering if f.severity == "caveat"]
    has = {t.cls for t in p.tests}

    def done(verdict: str, *why: str):
        return verdict, list(why) + reasons

    unverified = [f for f in p.tampering if f.severity == "unverified"]
    if unverified:  # 1
        return done(v.UNVERIFIED, *(f"{f.path}:{f.line} {f.detail}" for f in unverified))
    if not p.source_changed and not p.tests_changed:  # 2
        return done(v.SKIPPED)
    if p.check_error:  # 3
        if p.head_red_changed_before_timeout:
            return done(v.FAILING, "a changed test is red on head")
        return done(v.COULDNT, p.check_error)
    if p.head_error:  # 4
        if p.head_error == "environment":
            return done(v.COULDNT, "the head run hit an environment error")
        if p.head_error == "test-code":
            return done(v.FAILING, "the test code doesn't load on head")
        if p.base_passed_any:
            return done(v.BREAKS, "the source doesn't load on head")
        if p.run_set_has_changed:
            return done(v.FAILING, "the source doesn't load on head, so the new tests can't pass")
        return done(v.COULDNT, "the head run produced no results")
    if p.base_error and p.source_changed:  # 5
        return done(v.COULDNT, "the base run produced no results")
    if c.BREAKS in has:  # 6
        return done(v.BREAKS, *_listed(p.tests, c.BREAKS))
    if c.FAILING in has:  # 7
        return done(v.FAILING, *_listed(p.tests, c.FAILING))
    if p.run_set_empty and p.source_changed:  # 8
        if p.refactor and p.refactor_matched:
            return "restart", reasons
        return done(v.NO_TESTS)
    unchecked = _listed(p.tests, c.COULDNT) + _listed(p.tests, c.STILL)
    if c.PROOF in has:  # 9
        return done(v.PROVEN, *unchecked)
    if c.WEAK in has:  # 10
        return done(v.PROVEN_WEAK, *_listed(p.tests, c.WEAK), *unchecked)
    if not p.source_changed and c.COULDNT not in has:  # 11, first case
        return done(v.TESTS_ONLY)
    if p.only_tests and others_proven:  # 11, second case
        return done(v.TESTS_ONLY, *_listed(p.tests, c.COULDNT))
    if p.refactor and not p.refused_refactor and c.GREEN in has:  # 12
        return done(v.REFACTOR, f'declared refactor: "{p.refactor}"')
    if (
        c.GREEN in has
        and c.COULDNT not in has
        and not p.base_uncertain
        and not p.deps_changed_no_own
    ):  # 13
        why = [f'declared refactor refused: "{p.refactor}"'] if p.refused_refactor else []
        return done(v.NOT_PROVEN, *why, *_listed(p.tests, c.GREEN))
    why = []  # 14
    if p.base_uncertain:
        why.append("the base is uncertain")
    if p.deps_changed_no_own:
        why.append("dependency versions changed and the base ran without its own")
    return done(v.COULDNT, *why, *unchecked)


def overall(results: dict) -> str:
    """The worst package verdict by the cross-package order (6.7)."""
    if not results:
        return v.SKIPPED
    return min(results.values(), key=v.ORDER.index)


@dataclass
class Proof:
    test_file: str
    frame_file: str | None  # innermost project frame of the base failure, repo-relative
    missing_name: str | None  # for a missing-code proof


PY_FROM = re.compile(r"^\s*from\s+([\w.]+)\s+import\s+\(?([\w\s,]+)", re.M)
PY_IMPORT = re.compile(r"^\s*import\s+([\w., ]+)", re.M)
JS_IMPORT = re.compile(r"""(?:from\s+|require\(\s*|import\(\s*)['"]([^'"]+)['"]""")


def imported_modules(text: str) -> set:
    """Module names a file imports directly, one level only (6.9)."""
    found = set()
    for mod, names in PY_FROM.findall(text):
        found.add(mod)
        found |= {f"{mod}.{n.strip().split(' ')[0]}" for n in names.split(",") if n.strip()}
    for mods in PY_IMPORT.findall(text):
        found |= {m.strip().split(" ")[0] for m in mods.split(",") if m.strip()}
    for spec in JS_IMPORT.findall(text):
        if spec.startswith("."):
            found.add(spec.rsplit("/", 1)[-1].split(".")[0])
    return found


def imports_any(text: str, modules: set) -> bool:
    for name in imported_modules(text):
        for mod in modules:
            if name == mod or name.endswith("." + mod):
                return True
    return False


def covered(pkg: str, proofs: list, change, root: Path) -> bool:
    """Whether a package with changed source but no touched tests is covered by a proof
    in another package (6.3.1)."""
    package = change.packages.get(pkg)
    if package is None or not package.source:
        return False
    modules: set = set()
    defined: set = set()
    for path in package.source:
        names = changes._module_names(path, "" if pkg == "." else pkg)
        modules.add(max(names, key=len, default=""))
        defined |= changes._defined(changes.show(root, change.head, path) or "")
    modules.discard("")
    for proof in proofs:
        if proof.frame_file and changes.package_of(proof.frame_file, change.packages) == pkg:
            return True
        if proof.missing_name and proof.missing_name in defined:
            return True
        text = changes.show(root, change.head, proof.test_file) or ""
        if imports_any(text, modules):
            return True
    return False
