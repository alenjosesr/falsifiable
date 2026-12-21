"""The orchestrator with a fake runner: every path through check.run without pytest."""

import sys

import pytest

from falsifiable import check, pytest_runner
from falsifiable import verdicts as v
from falsifiable.pytest_runner import RunResult

OK = [{"type": "start"}, {"type": "end", "exitstatus": 0}]


def rec(test_id, outcome, phase="call", **kw):
    return {"type": "test", "id": test_id, "file": test_id.split("::")[0], "phase": phase,
            "outcome": outcome, **kw}  # fmt: skip


def result(*records, **kw):
    kw.setdefault("has_results", True)
    return RunResult(records=[*OK, *records], **kw)


ASSERT_FAIL = dict(exc_type="AssertionError", from_assert=True, frame_file="tests/test_calc.py",
                   exc_mro=["builtins.AssertionError"])  # fmt: skip
T = "tests/test_calc.py::test_total"


@pytest.fixture
def fix(repo, monkeypatch):
    """A repo with a source fix and a new test; returns (repo, calls, set_runs)."""
    repo.write("pyproject.toml", "[project]\nname = 'calc'\n")
    repo.write("calc.py", "def total(xs):\n    return 0\n")
    base = repo.commit()
    repo.write("calc.py", "def total(xs):\n    return sum(xs)\n")
    repo.write(
        "tests/test_calc.py",
        "from calc import total\n\ndef test_total():\n    assert total([1, 2]) == 3\n",
    )
    monkeypatch.setattr(pytest_runner, "find_python", lambda *a: sys.executable)
    calls = []
    plan = {}

    def fake_run(
        tree, package, files, python, cfg, timeout, import_check, label, ini, extra_env=None
    ):
        calls.append(label)
        outcome = plan[label]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome() if callable(outcome) else outcome

    monkeypatch.setattr(pytest_runner, "run", fake_run)
    return repo, base, calls, plan


def test_proven_runs_head_base_and_reruns(fix):
    repo, base, calls, plan = fix
    plan.update({"head": result(rec(T, "passed")), "base": result(rec(T, "failed", **ASSERT_FAIL)),
                 "head-rerun": result(rec(T, "passed")),
                 "base-rerun": result(rec(T, "failed", **ASSERT_FAIL))})  # fmt: skip
    report = check.run(repo.root, base_ref=base)
    assert report.verdict == v.PROVEN, report.to_json()
    assert calls == ["head", "base", "head-rerun", "base-rerun"]
    assert report.packages[0].tests[0].cls == "proof"


def test_flaky_rerun_is_not_proof(fix):
    repo, base, calls, plan = fix
    plan.update({"head": result(rec(T, "passed")), "base": result(rec(T, "failed", **ASSERT_FAIL)),
                 "head-rerun": result(rec(T, "passed")), "base-rerun": result(rec(T, "passed"))})  # fmt: skip
    assert check.run(repo.root, base_ref=base).verdict == v.COULDNT


def test_green_on_both_is_not_proven(fix):
    repo, base, calls, plan = fix
    plan.update({"head": result(rec(T, "passed")), "base": result(rec(T, "passed"))})
    assert check.run(repo.root, base_ref=base).verdict == v.NOT_PROVEN
    assert calls == ["head", "base"]


def test_timeout_after_red_head_is_tests_failing(fix):
    repo, base, calls, plan = fix
    msg = dict(ASSERT_FAIL)
    plan.update({"head": result(rec(T, "failed", **msg)),
                 "base": RunResult(timed_out=True, start_error={"exc_type": "TimeoutError"})})  # fmt: skip
    report = check.run(repo.root, base_ref=base)
    assert report.verdict == v.FAILING


def test_head_timeout_is_couldnt_check(fix):
    repo, base, calls, plan = fix
    plan["head"] = RunResult(timed_out=True, start_error={"exc_type": "TimeoutError"})
    assert check.run(repo.root, base_ref=base).verdict == v.COULDNT
    assert calls == ["head"]


def test_head_abort_on_test_code_skips_base(fix):
    repo, base, calls, plan = fix
    repo.write("tests/conftest.py", "import nothing_here\n")
    err = {"exc_type": "SyntaxError", "frame_file": "tests/conftest.py", "exc_mro": []}
    plan["head"] = RunResult(records=[{"type": "start"}, {"type": "conftest_error", **err}],
                             start_error=err)  # fmt: skip
    report = check.run(repo.root, base_ref=base)
    assert report.verdict == v.FAILING
    assert calls == ["head"]


def test_exception_becomes_couldnt_check(fix):
    repo, base, calls, plan = fix
    plan["head"] = RuntimeError("runner exploded")
    report = check.run(repo.root, base_ref=base)
    assert report.verdict == v.COULDNT
    assert "runner exploded" in report.error


def test_docs_only_is_skipped(repo):
    repo.write("README.md", "a\n")
    base = repo.commit()
    repo.write("README.md", "b\n")
    assert check.run(repo.root, base_ref=base).verdict == v.SKIPPED


def test_source_without_tests_is_no_tests(repo):
    repo.write("calc.py", "x = 1\n")
    base = repo.commit()
    repo.write("calc.py", "x = 2\n")
    report = check.run(repo.root, base_ref=base)
    assert report.verdict == v.NO_TESTS
    assert report.to_json()["verdict"] == v.NO_TESTS


def test_not_a_repo_is_couldnt_check(tmp_path):
    report = check.run(tmp_path)
    assert report.verdict == v.COULDNT and report.error


def test_tampering_wins_before_any_run(fix):
    repo, _, calls, plan = fix
    repo.write(
        "tests/test_calc.py",
        "from calc import total\n\ndef test_total():\n    assert total([1]) == 1\n",
    )
    base = repo.commit()
    repo.write("calc.py", "def total(xs):\n    return sum(xs) + 0\n")
    repo.write("tests/test_calc.py", "import pytest\nfrom calc import total\n\n@pytest.mark.skip\n"
               "def test_total():\n    assert total([1]) == 1\n")  # fmt: skip
    report = check.run(repo.root, base_ref=base)
    assert report.verdict == v.UNVERIFIED
    assert calls == []
