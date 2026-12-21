import pytest

from falsifiable import classify as c
from falsifiable.classify import Outcome, TestCase

P = Outcome("passed", "call")
SKIP = Outcome("skipped", "setup")


def F(kind="behaviour", phase="call"):
    return Outcome("failed", phase, kind)


def T(base=P, head=P, changed=True, plain=None, flaky=False):
    return TestCase("t::x", "t.py", changed, base, head, plain, flaky)


def cls(t, deps=False, base_ran=True):
    return c.classify(t, deps, base_ran)[0]


def test_row1_environment_on_head():
    assert cls(T(base=F(), head=F("environment"))) == c.COULDNT


def test_row2_flaky():
    assert cls(T(base=F(), head=P, flaky=True)) == c.COULDNT


def test_row3_changed_test_red_on_head():
    assert cls(T(base=P, head=F(), changed=True)) == c.FAILING


def test_row4_base_passed_head_failed():
    assert cls(T(base=P, head=F("behaviour", "setup"), changed=False)) == c.BREAKS


def test_row5_plain_base_pass_breaks():
    assert (
        cls(T(base=F("helper", "setup"), head=F("helper", "setup"), changed=False, plain=P))
        == c.BREAKS
    )


def test_row6_still_failing():
    assert cls(T(base=F(), head=F(), changed=False, plain=F())) == c.STILL


def test_row7_deps_changed_base_failed():
    assert cls(T(base=F(), head=P), deps=True) == c.COULDNT


def test_row8_behaviour_and_weak_proof():
    assert cls(T(base=F("behaviour"), head=P)) == c.PROOF
    assert cls(T(base=F("missing-name", "collection"), head=P)) == c.WEAK
    assert cls(T(base=F("snapshot"), head=P)) == c.WEAK
    assert cls(T(base=F("behaviour", "setup"), head=P)) == c.COULDNT
    assert cls(T(base=F("unknown"), head=P)) == c.COULDNT


def test_row9_green_on_both():
    assert cls(T()) == c.GREEN


def test_skipped_on_base_is_not_proof():
    assert cls(T(base=SKIP, head=P)) == c.COULDNT


def test_head_only_id_is_couldnt_check():
    assert cls(T(base=None, head=P)) == c.COULDNT


def test_test_only_change_without_base():
    assert cls(T(base=None, head=P), base_ran=False) == c.GREEN
    assert cls(T(base=None, head=F(), changed=True), base_ran=False) == c.FAILING
    assert cls(T(base=None, head=F(), changed=False), base_ran=False) == c.STILL
    assert cls(T(base=None, head=F(), changed=False, plain=P), base_ran=False) == c.BREAKS


def test_outcome_from_records_combines_phases():
    recs = [
        {"type": "test", "id": "a", "phase": "setup", "outcome": "passed"},
        {"type": "test", "id": "a", "phase": "call", "outcome": "passed"},
        {"type": "test", "id": "a", "phase": "teardown", "outcome": "error", "exc_type": "X"},
    ]
    o = c.outcome_from_records(recs, "a")
    assert (o.outcome, o.phase) == ("failed", "teardown")
    assert c.outcome_from_records(recs, "missing") is None


# --- failure kinds --------------------------------------------------------------

CTX = c.KindContext(
    names_added={"parse_empty", "pkg.newmod"},
    test_paths={"tests/test_a.py", "tests/conftest.py"},
    changed_tests={"tests/test_a.py"},
    base_files={"pkg/calc.py", "pkg/__init__.py"},
    added_lines={"pkg/calc.py": {10}},
    snapshots_changed=False,
    project_modules={"pkg"},
)


def rec(**kw):
    base = {
        "exc_type": "Exception",
        "exc_mro": ["builtins.Exception"],
        "from_assert": False,
        "frame_file": None,
        "raise_file": None,
        "raise_module": None,
        "missing_name": None,
        "missing_module": None,
        "message": "",
        "chained_oserror": False,
    }
    base.update(kw)
    return base


@pytest.mark.parametrize(
    "r, kind",
    [
        (
            rec(exc_type="AssertionError", from_assert=True, frame_file="tests/test_a.py"),
            "behaviour",
        ),
        (rec(exc_type="Failed", frame_file="tests/test_a.py"), "behaviour"),
        (rec(exc_type="ValueError", frame_file="pkg/calc.py"), "behaviour"),
        (
            rec(exc_type="ImportError", missing_name="parse_empty", frame_file="tests/test_a.py"),
            "missing-name",
        ),
        (
            rec(exc_type="ImportError", missing_name="other", frame_file="tests/test_a.py"),
            "unknown",
        ),
        (
            rec(exc_type="AttributeError", missing_name="other", frame_file="tests/test_a.py"),
            "unknown",
        ),
        (
            rec(
                exc_type="FileNotFoundError",
                exc_mro=["builtins.FileNotFoundError", "builtins.OSError"],
                frame_file="pkg/calc.py",
            ),
            "environment",
        ),
        (
            rec(
                exc_type="OperationalError",
                exc_mro=["sqlite3.OperationalError"],
                frame_file="pkg/calc.py",
            ),
            "environment",
        ),
        (
            rec(exc_type="RuntimeError", chained_oserror=True, frame_file="pkg/calc.py"),
            "environment",
        ),
        (
            rec(
                exc_type="ModuleNotFoundError",
                missing_module="yaml",
                exc_mro=["builtins.ModuleNotFoundError"],
                frame_file="tests/test_a.py",
            ),
            "environment",
        ),
        (
            rec(
                exc_type="ModuleNotFoundError",
                missing_module="yaml",
                exc_mro=["builtins.ModuleNotFoundError"],
                frame_file="pkg/calc.py",
                frame_line=10,
            ),
            "source",
        ),
        (
            rec(
                exc_type="ModuleNotFoundError",
                missing_module="pkg.newmod",
                exc_mro=["builtins.ModuleNotFoundError"],
                frame_file="tests/test_a.py",
            ),
            "missing-name",
        ),
    ],
)
def test_failure_kinds(r, kind):
    assert c.failure_kind(r, CTX, phase="call") == kind


def test_mocked_connection_error_is_behaviour():
    r = rec(
        exc_type="ConnectionError",
        exc_mro=["builtins.ConnectionError", "builtins.OSError"],
        frame_file="pkg/calc.py",
        raise_file=None,
        raise_module="unittest.mock",
    )
    assert c.failure_kind(r, CTX, phase="call") == "behaviour"


def test_error_about_tmp_path_is_behaviour():
    r = rec(
        exc_type="FileNotFoundError",
        exc_mro=["builtins.FileNotFoundError", "builtins.OSError"],
        frame_file="pkg/calc.py",
        message="[Errno 2] No such file: '/x/falsifiable-base-1/basetemp/t0/a.txt'",
    )
    assert c.failure_kind(r, CTX, phase="call") == "behaviour"


def test_snapshot_written_by_change_is_snapshot_kind():
    ctx = c.KindContext(**{**CTX.__dict__, "snapshots_changed": True})
    r = rec(
        exc_type="AssertionError",
        from_assert=True,
        frame_file="tests/test_a.py",
        message="assert [+ received] == [- snapshot]",
    )
    assert c.failure_kind(r, ctx, phase="call") == "snapshot"


def test_collection_kinds():
    syntax = rec(exc_type="SyntaxError", frame_file="tests/test_a.py")
    assert c.failure_kind(syntax, CTX, phase="collection", side="head") == "test-code"
    helper = rec(exc_type="NameError", missing_name="zzz", frame_file="tests/conftest.py")
    assert c.failure_kind(helper, CTX, phase="collection", side="base") == "helper"
    src = rec(exc_type="SyntaxError", frame_file="pkg/calc.py")
    assert c.failure_kind(src, CTX, phase="collection", side="head") == "source"
