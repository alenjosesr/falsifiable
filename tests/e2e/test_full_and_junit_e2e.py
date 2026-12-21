"""--full runs the whole suite on head; junit_command checks any runner through JUnit XML."""

import sys

from e2e.projects import CALC_BROKEN, CALC_FIXED, TEST_TOTAL, project
from falsifiable import check
from falsifiable import verdicts as v
from helpers import Repo

OTHER = "from calc import total\n\n\ndef test_empty():\n    assert total([]) == 0\n"


def run(repo, **kw):
    report = check.run(repo.root, base_ref="HEAD", **kw)
    assert report.error is None, report.to_json()
    return report


def test_full_catches_an_untouched_test_the_change_breaks(tmp_path):
    repo = project(tmp_path / "p", {"calc.py": CALC_FIXED, "tests/test_other.py": OTHER})
    repo.write("calc.py", "def total(xs):\n    return sum(xs) + 1\n")
    assert run(repo).verdict == v.NO_TESTS
    report = run(repo, full=True)
    assert report.verdict == v.BREAKS, report.to_json()
    assert report.suite
    assert any(t.id.endswith("test_empty") for t in report.packages[0].tests)


def test_full_ignores_a_test_that_already_failed(tmp_path):
    old_red = "def test_old():\n    assert 1 == 2\n"
    repo = project(tmp_path / "p", {"calc.py": CALC_BROKEN, "tests/test_old.py": old_red})
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    assert run(repo, full=True).verdict == v.PROVEN


def junit_project(root, files):
    repo = Repo(root)
    cmd = f"{sys.executable} -m pytest -q -p no:cacheprovider --junitxml {{junit}}"
    repo.write("falsifiable.toml", f"junit_command = '''{cmd}'''\n")
    for path, text in files.items():
        repo.write(path, text)
    repo.commit("base")
    return repo


def test_junit_proof(tmp_path):
    repo = junit_project(tmp_path / "p", {"calc.py": CALC_BROKEN})
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    report = run(repo)
    assert report.verdict == v.PROVEN, report.to_json()
    assert report.packages[0].runner == "junit"
    assert report.suite


def test_junit_not_proven(tmp_path):
    loop = "def total(xs):\n    s = 0\n    for x in xs:\n        s += x\n    return s\n"
    repo = junit_project(tmp_path / "p", {"calc.py": loop})
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    assert run(repo).verdict == v.NOT_PROVEN


def test_junit_breaks_tests(tmp_path):
    repo = junit_project(tmp_path / "p", {"calc.py": CALC_FIXED, "tests/test_other.py": OTHER})
    repo.write("calc.py", "def total(xs):\n    return sum(xs) + 1\n")
    repo.write(
        "tests/test_calc.py",
        "from calc import total\n\n\ndef test_one():\n    assert total([0]) == 1\n",
    )
    assert run(repo).verdict == v.BREAKS


def test_junit_new_test_red_on_head_is_tests_failing(tmp_path):
    repo = junit_project(tmp_path / "p", {"calc.py": CALC_BROKEN})
    repo.write("calc.py", CALC_BROKEN + "\n# still broken\n")
    repo.write("tests/test_calc.py", TEST_TOTAL)
    assert run(repo).verdict == v.FAILING


def test_junit_without_a_report_couldnt_check(tmp_path):
    repo = Repo(tmp_path / "p")
    repo.write("falsifiable.toml", "junit_command = 'true'\n")
    repo.write("calc.py", CALC_BROKEN)
    repo.commit("base")
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    report = check.run(repo.root, base_ref="HEAD")
    assert report.verdict == v.COULDNT
    assert "JUnit" in " ".join(report.packages[0].reasons)


def test_full_catches_a_test_module_that_no_longer_imports(tmp_path):
    calc = CALC_FIXED + "\n\ndef mean(xs):\n    return total(xs) / len(xs)\n"
    test_mean = "from calc import mean\n\n\ndef test_mean():\n    assert mean([2, 4]) == 3\n"
    repo = project(tmp_path / "p", {"calc.py": calc, "tests/test_mean.py": test_mean})
    repo.write("calc.py", CALC_FIXED)
    report = run(repo, full=True)
    assert report.verdict == v.BREAKS, report.to_json()
