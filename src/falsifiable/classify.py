"""Failure kinds (6.6) and the per-test classification table (6.5.4).

Every failure gets exactly one kind. Every touched test then gets exactly one
class from the first row of ``ROWS`` that matches. When the cause of a failure is
unclear, nothing is claimed: unclear failures are ``unknown`` and never proof.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

COULDNT = "couldn't check"
FAILING = "tests failing"
BREAKS = "breaks tests"
STILL = "still failing"
PROOF = "proof"
WEAK = "weak proof"
GREEN = "green on both"
CLASSES = [COULDNT, FAILING, BREAKS, STILL, PROOF, WEAK, GREEN]

MOCK_MODULES = ("unittest.mock", "pytest_mock", "responses", "respx", "requests_mock",
                "pytest_httpx", "aioresponses", "httpretty")  # fmt: skip
DB_ERRORS = {"OperationalError", "InterfaceError"}
NAME_ERRORS = {"ImportError", "ModuleNotFoundError", "AttributeError", "NameError", "TypeError"}
SNAPSHOT_WORDS = ("snapshot",)


@dataclass
class Outcome:
    outcome: str  # passed, failed, skipped, xfailed, xpassed, not_run
    phase: str  # collection, setup, call, teardown
    kind: str | None = None
    message: str = ""
    record: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def failed(self) -> bool:
        return self.outcome == "failed"

    @property
    def passed(self) -> bool:
        return self.outcome == "passed"


@dataclass
class TestCase:
    id: str
    file: str
    changed: bool
    base: Outcome | None
    head: Outcome | None
    plain_base: Outcome | None = None
    flaky: bool = False

    __test__ = False  # not a pytest test class


def outcome_from_records(records: list, test_id: str) -> Outcome | None:
    """One outcome per side: the first phase that failed wins, else the call phase."""
    phases = {r["phase"]: r for r in records if r.get("type") == "test" and r.get("id") == test_id}
    if not phases:
        return None
    for phase in ("setup", "call", "teardown"):
        r = phases.get(phase)
        if r and r["outcome"] in ("failed", "error"):
            return Outcome("failed", phase, None, r.get("message", ""), r)
    r = phases.get("call") or phases.get("setup") or next(iter(phases.values()))
    return Outcome(r["outcome"], r["phase"], None, r.get("message", ""), r)


# --- failure kinds (6.6) ----------------------------------------------------------


@dataclass
class KindContext:
    names_added: set
    test_paths: set  # every test file and helper in the run, touched or not
    changed_tests: set  # test files and helpers the change touched
    base_files: set  # project source files that exist on the base
    added_lines: dict  # source path -> set of head line numbers the change added
    snapshots_changed: bool
    project_modules: set  # top-level module names of the project


def is_test_path(path: str | None, ctx: KindContext) -> bool:
    if not path:
        return False
    if path in ctx.test_paths:
        return True
    p = PurePosixPath(path)
    return (
        p.name == "conftest.py"
        or p.name.startswith("test_")
        or p.stem.endswith("_test")
        or any(part in ("tests", "test", "__tests__", "testing") for part in p.parts[:-1])
    )


def _is_env(rec: dict) -> bool:
    mro = rec.get("exc_mro") or []
    return (
        "builtins.OSError" in mro
        or rec.get("exc_type") in DB_ERRORS
        or bool(rec.get("chained_oserror"))
        or rec.get("exc_type") in ("TimeoutError", "socket.timeout")
    )


def _arranged(rec: dict, ctx: KindContext) -> bool:
    """The test set up this exception itself: a mock raised it, or it's about tmp_path."""
    module = rec.get("raise_module") or ""
    if any(module == m or module.startswith(m + ".") for m in MOCK_MODULES):
        return True
    if is_test_path(rec.get("raise_file"), ctx):
        return True
    msg = rec.get("message") or ""
    return "/basetemp/" in msg and "falsifiable-" in msg


def _project_module(name: str | None, ctx: KindContext) -> bool:
    return bool(name) and name.split(".")[0] in ctx.project_modules


def failure_kind(rec: dict, ctx: KindContext, phase: str, side: str = "base") -> str:
    """The one kind of a failure (6.6, and 6.5.3 for collection errors)."""
    frame = rec.get("frame_file")
    missing_module = rec.get("missing_module")
    if missing_module and not _project_module(missing_module, ctx):
        if frame in ctx.added_lines and rec.get("frame_line") in ctx.added_lines[frame]:
            return "source"  # the change imports a package that isn't installed
        return "environment"
    if _is_env(rec) and not missing_module:
        return "behaviour" if phase != "collection" and _arranged(rec, ctx) else "environment"
    missing = rec.get("missing_name") or missing_module
    added = bool(missing) and (
        missing in ctx.names_added or missing.split(".")[-1] in ctx.names_added
    )
    raised_in_base_source = frame in ctx.base_files and not is_test_path(frame, ctx)
    if added and (
        phase == "collection" or (rec.get("exc_type") in NAME_ERRORS and not raised_in_base_source)
    ):
        return "missing-name"
    if phase == "collection":
        if is_test_path(frame, ctx):
            return "test-code" if side == "head" and frame in ctx.changed_tests else "helper"
        return "source" if frame else "unknown"
    in_test = is_test_path(frame, ctx)
    asserted = rec.get("from_assert") or rec.get("exc_type") == "Failed"
    if asserted and in_test:
        msg = (rec.get("message") or "").lower()
        if ctx.snapshots_changed and any(w in msg for w in SNAPSHOT_WORDS):
            return "snapshot"
        return "behaviour"
    if frame and not in_test and frame in ctx.base_files:
        return "behaviour"
    return "unknown"


# --- the classification table (6.5.4) ----------------------------------------------


def _row8_class(base: Outcome) -> str | None:
    if base.phase == "call" and base.kind == "behaviour":
        return PROOF
    if base.phase == "call" and base.kind == "snapshot":
        return WEAK
    if base.phase in ("call", "collection") and base.kind == "missing-name":
        return WEAK
    return None


ROWS = [
    (1, "head failed with kind environment", COULDNT),
    (2, "flaky on either side", COULDNT),
    (3, "head failed in a changed test", FAILING),
    (4, "base passed, head failed", BREAKS),
    (5, "head failed, unchanged test, passed on the plain base", BREAKS),
    (6, "base and head failed, unchanged test", STILL),
    (7, "base failed, head passed, dependency versions changed without the base's own", COULDNT),
    (8, "base failed for an understood reason, head passed", PROOF),
    (9, "base passed, head passed", GREEN),
    (10, "otherwise", COULDNT),
]


def classify(t: TestCase, deps_changed_no_own: bool, base_ran: bool) -> tuple:
    """``(class, row number)`` for one test: the first matching row of ``ROWS``."""
    head, base, plain = t.head, t.base, t.plain_base
    head_failed = head is not None and head.failed
    if head_failed and head.kind == "environment":
        return COULDNT, 1
    if t.flaky:
        return COULDNT, 2
    if head_failed and t.changed:
        return FAILING, 3
    if not base_ran:
        # Only tests changed: the source is the same on both sides, so only head ran.
        if head_failed and plain is not None and plain.passed:
            return BREAKS, 5
        if head_failed:
            return STILL, 6
        if head is not None and head.passed:
            return GREEN, 9
        return COULDNT, 10
    if head_failed and base is not None and base.passed:
        return BREAKS, 4
    if head_failed and not t.changed and plain is not None and plain.passed:
        return BREAKS, 5
    if head_failed and base is not None and base.failed and not t.changed:
        return STILL, 6
    if base is not None and base.failed and head is not None and head.passed:
        if deps_changed_no_own:
            return COULDNT, 7
        cls = _row8_class(base)
        if cls:
            return cls, 8
    if base is not None and base.passed and head is not None and head.passed:
        return GREEN, 9
    return COULDNT, 10
