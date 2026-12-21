"""falsifiable's pytest plugin: one JSON line per test phase (6.5.4).

Loaded with ``-p falsifiable_reporter`` from a folder that holds nothing else. It
runs in the project's interpreter (Python 3.8+, pytest 7+), uses only the standard
library and imports nothing from falsifiable itself.

Environment:
    FALSIFIABLE_REPORT        file to append JSON lines to
    FALSIFIABLE_TREE          the worktree; frames inside it are "project" frames
    FALSIFIABLE_IMPORT_CHECK  JSON list of module names to check after collection

Records: ``start`` (at import), ``conftest_error``, ``test``, ``collect_error``,
``collect_skip``, ``collected``, ``import_check`` and ``end``.
"""

import importlib
import json
import os
import re
import sys
import traceback

import pytest

REPORT = os.environ.get("FALSIFIABLE_REPORT")
TREE = os.path.realpath(os.environ.get("FALSIFIABLE_TREE") or os.getcwd())
OUTSIDE = ("site-packages", "dist-packages", "node_modules")
NAME_RE = re.compile(
    r"cannot import name '(\w+)'|unexpected keyword argument '(\w+)'|"
    r"has no attribute '(\w+)'|name '(\w+)' is not defined"
)
_details = {}


def _emit(record):
    if not REPORT:
        return
    with open(REPORT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, default=str) + "\n")


def _rel(path):
    """The path relative to the worktree, or None when the frame isn't project code."""
    real = os.path.realpath(path)
    if not real.startswith(TREE + os.sep) or any(p in real.split(os.sep) for p in OUTSIDE):
        return None
    return os.path.relpath(real, TREE).replace(os.sep, "/")


def _missing_name(exc):
    """The name a test needed and didn't find, from the exception (6.5.4)."""
    if isinstance(exc, ModuleNotFoundError):
        return None  # a whole module is missing: see missing_module
    if isinstance(exc, (AttributeError, NameError)) and not isinstance(exc, ImportError):
        name = getattr(exc, "name", None)
        if isinstance(name, str):
            return name
    m = NAME_RE.search(str(exc))
    if m:
        return next(g for g in m.groups() if g)
    return None


def _chained_oserror(exc):
    seen = set()
    cur = exc.__cause__ or exc.__context__
    while cur is not None and id(cur) not in seen:
        if isinstance(cur, OSError):
            return True
        seen.add(id(cur))
        cur = cur.__cause__ or cur.__context__
    return False


def describe(exc, tb):
    """The facts about one exception that falsifiable classifies (6.6)."""
    frames = traceback.extract_tb(tb) if tb is not None else []
    project = [(f, _rel(f.filename)) for f in frames]
    project = [(f, rel) for f, rel in project if rel]
    inner = project[-1] if project else (None, None)
    last_tb = tb
    while last_tb is not None and last_tb.tb_next is not None:
        last_tb = last_tb.tb_next
    raise_file = frames[-1].filename if frames else None
    raise_module = last_tb.tb_frame.f_globals.get("__name__") if last_tb is not None else None
    frame_file = inner[1]
    frame_line = inner[0].lineno if inner[0] is not None else None
    if isinstance(exc, SyntaxError) and exc.filename and _rel(exc.filename):
        frame_file, frame_line = _rel(exc.filename), exc.lineno
    return {
        "exc_type": type(exc).__name__,
        "exc_mro": [c.__module__ + "." + c.__qualname__ for c in type(exc).__mro__],
        "message": str(exc)[:2000],
        "missing_name": _missing_name(exc),
        "missing_module": getattr(exc, "name", None)
        if isinstance(exc, ModuleNotFoundError)
        else None,
        "from_assert": isinstance(exc, AssertionError),
        "chained_oserror": _chained_oserror(exc),
        "frame_file": frame_file,
        "frame_line": frame_line,
        "raise_file": _rel(raise_file) if raise_file else None,
        "raise_path": raise_file,
        "raise_module": raise_module,
    }


def _from_exc(exc, tb):
    # pytest wraps a broken conftest in ConftestImportFailure; report the real error.
    cause = getattr(exc, "cause", None)
    if cause is None and type(exc).__name__ == "ConftestImportFailure":
        inner = getattr(exc, "excinfo", None)
        if inner:
            cause, tb = inner[1], inner[2]
    if isinstance(cause, BaseException):
        exc, tb = cause, cause.__traceback__ or tb
    # Collection errors arrive as pytest's CollectError, raised from the real error.
    while type(exc).__name__ == "CollectError" and exc.__cause__ is not None:
        exc = exc.__cause__
        tb = exc.__traceback__
    return describe(exc, tb)


_emit({"type": "start", "pid": os.getpid(), "python": sys.version.split()[0]})


@pytest.hookimpl(hookwrapper=True)
def pytest_load_initial_conftests(early_config, parser, args):
    outcome = yield
    if outcome.excinfo is not None:
        _emit({"type": "conftest_error", **_from_exc(outcome.excinfo[1], outcome.excinfo[2])})


def _skip(excinfo):
    return excinfo is None or type(excinfo.value).__name__ in ("Skipped", "XFailed")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not _skip(call.excinfo):
        _details[(report.nodeid, call.when)] = _from_exc(call.excinfo.value, call.excinfo.tb)


def pytest_exception_interact(node, call, report):
    # Collection errors arrive here before pytest_collectreport; test phases use makereport.
    if getattr(report, "when", None) in (None, "collect") and not _skip(call.excinfo):
        _details.setdefault(
            (report.nodeid, "collect"), _from_exc(call.excinfo.value, call.excinfo.tb)
        )


def pytest_runtest_logreport(report):
    if hasattr(report, "wasxfail"):
        outcome = "xfailed" if report.skipped else "xpassed"
    elif report.failed:
        outcome = "failed" if report.when == "call" else "error"
    else:
        outcome = report.outcome
    record = {
        "type": "test",
        "id": report.nodeid,
        "file": report.nodeid.split("::")[0],
        "phase": report.when,
        "outcome": outcome,
    }
    record.update(_details.pop((report.nodeid, report.when), {}))
    _emit(record)


def pytest_collectreport(report):
    if report.failed:
        record = {"type": "collect_error", "path": report.nodeid}
        record.update(_details.pop((report.nodeid, "collect"), {}))
        if "exc_type" not in record:
            record["message"] = str(report.longrepr)[-2000:]
        _emit(record)
    elif report.skipped:
        _emit({"type": "collect_skip", "path": report.nodeid})


def pytest_collection_finish(session):
    _emit({"type": "collected", "ids": [item.nodeid for item in session.items]})
    names = json.loads(os.environ.get("FALSIFIABLE_IMPORT_CHECK") or "[]")
    for name in names:
        record = {
            "type": "import_check",
            "module": name,
            "file": None,
            "inside": None,
            "error": None,
        }
        try:
            module = sys.modules.get(name) or importlib.import_module(name)
            path = getattr(module, "__file__", None)
            if path:
                record["file"] = path
                record["inside"] = os.path.realpath(path).startswith(TREE + os.sep)
        except BaseException as e:  # a module that raises on import is not a failed check
            record["error"] = f"{type(e).__name__}: {e}"[:500]
        _emit(record)


def pytest_sessionfinish(session, exitstatus):
    _emit({"type": "end", "exitstatus": int(exitstatus)})
