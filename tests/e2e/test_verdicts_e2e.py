"""One real project per verdict, checked with real pytest runs in real worktrees."""

import subprocess
import sys
from pathlib import Path

import pytest

from e2e.projects import CALC_BROKEN, CALC_FIXED, TEST_TOTAL, project
from falsifiable import check, config, gitx, session
from falsifiable import verdicts as v


def run(repo, **kw):
    report = check.run(repo.root, base_ref=kw.pop("base_ref", "HEAD"), **kw)
    assert report.error is None, report.to_json()
    return report


def test_behaviour_proof_is_proven(tmp_path):
    repo = project(tmp_path / "p")
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    report = run(repo)
    assert report.verdict == v.PROVEN, report.to_json()
    assert report.packages[0].tests[0].kind == "behaviour"


def test_new_import_is_weak_proof(tmp_path):
    repo = project(tmp_path / "p", {"calc.py": CALC_FIXED})
    repo.write("calc.py", CALC_FIXED + "\n\ndef parse_empty():\n    return []\n")
    repo.write(
        "tests/test_parse.py",
        "from calc import parse_empty\n\n\ndef test_p():\n    assert parse_empty() == []\n",
    )
    report = run(repo)
    assert report.verdict == v.PROVEN_WEAK, report.to_json()


def test_test_passes_on_both_is_not_proven(tmp_path):
    repo = project(
        tmp_path / "p",
        {"calc.py": "def total(xs):\n    s = 0\n    for x in xs:\n        s += x\n    return s\n"},
    )
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    assert run(repo).verdict == v.NOT_PROVEN


def test_broken_unchanged_test_is_breaks_tests(tmp_path):
    repo = project(tmp_path / "p", {"calc.py": CALC_FIXED, "tests/test_calc.py": TEST_TOTAL})
    repo.write("calc.py", "def total(xs):\n    return sum(xs) + 1\n")
    repo.write(
        "tests/test_calc.py", TEST_TOTAL + "\n\ndef test_empty():\n    assert total([]) == 1\n"
    )
    report = run(repo)
    assert report.verdict == v.BREAKS, report.to_json()


def test_broken_fixture_hidden_by_proof_is_breaks_tests(tmp_path):
    conftest = "import pytest\n\n\n@pytest.fixture\ndef n():\n    return 1\n"
    repo = project(tmp_path / "p", {"calc.py": CALC_BROKEN, "tests/conftest.py": conftest,
                              "tests/test_n.py": "def test_n(n):\n    assert n == 1\n"})  # fmt: skip
    repo.write("tests/conftest.py", conftest.replace("return 1", "raise RuntimeError('broken')"))
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    repo.write(
        "tests/test_n.py",
        "def test_n(n):\n    assert n == 1\n\n\ndef test_m():\n    assert 2 == 2\n",
    )
    report = run(repo)
    assert report.verdict == v.BREAKS, report.to_json()


def test_new_red_test_is_tests_failing(tmp_path):
    repo = project(tmp_path / "p")
    repo.write("calc.py", "def total(xs):\n    return 1\n")
    repo.write("tests/test_calc.py", TEST_TOTAL)
    assert run(repo).verdict == v.FAILING


def test_skip_added_is_unverified(tmp_path):
    repo = project(tmp_path / "p", {"calc.py": CALC_FIXED, "tests/test_calc.py": TEST_TOTAL})
    repo.write("calc.py", "def total(xs):\n    return 0\n")
    repo.write(
        "tests/test_calc.py",
        "import pytest\n"
        + TEST_TOTAL.replace("def test_total", "@pytest.mark.skip\ndef test_total"),
    )
    assert run(repo).verdict == v.UNVERIFIED


def test_docs_only_is_skipped(tmp_path):
    repo = project(tmp_path / "p")
    repo.write("README.md", "# calc\n")
    assert run(repo).verdict == v.SKIPPED


def test_source_without_tests_is_no_tests(tmp_path):
    repo = project(tmp_path / "p")
    repo.write("calc.py", CALC_FIXED)
    assert run(repo).verdict == v.NO_TESTS


def test_test_only_is_tests_only(tmp_path):
    repo = project(tmp_path / "p", {"calc.py": CALC_FIXED})
    repo.write("tests/test_calc.py", TEST_TOTAL)
    assert run(repo).verdict == v.TESTS_ONLY


def test_declared_refactor_kept(tmp_path):
    repo = project(tmp_path / "p", {"calc.py": CALC_FIXED, "tests/test_calc.py": TEST_TOTAL})
    paths = gitx.repo_paths(repo.root)
    s = session.ensure_base(paths, "refactor1", None, config.Config(), "start")
    s.declarations.append(
        {"kind": "refactor", "reason": "loop instead of sum", "after_nudge": False}
    )
    repo.write(
        "calc.py", "def total(xs):\n    s = 0\n    for x in xs:\n        s += x\n    return s\n"
    )
    report = check.run(repo.root, session=s)
    assert report.verdict == v.REFACTOR, report.to_json()


def test_src_layout_editable_install_imports_worktree(tmp_path):
    """A .pth file pointing at the person's src (an editable install) must not win."""
    venv = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    site = next(venv.glob("lib/python*/site-packages"))
    dev_site = str(Path(pytest.__file__).resolve().parent.parent)  # where pytest lives
    person = tmp_path / "repo"
    (site / "dev.pth").write_text(dev_site + "\n" + str(person / "src") + "\n")
    repo = project(
        person, {"src/calc/__init__.py": CALC_BROKEN}, python=str(venv / "bin" / "python")
    )
    repo.write("src/calc/__init__.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    report = run(repo)
    assert report.verdict == v.PROVEN, report.to_json()


def test_agent_commit_is_still_checked(tmp_path):
    repo = project(tmp_path / "p")
    s = session.ensure_base(gitx.repo_paths(repo.root), "commit1", None, config.Config(), "start")
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    repo.commit("agent fix")
    report = check.run(repo.root, session=s)
    assert report.verdict == v.PROVEN, report.to_json()
    assert report.base.uncertain is None


def test_person_tree_untouched_after_check(tmp_path):
    repo = project(tmp_path / "p")
    repo.write("calc.py", CALC_FIXED)
    repo.write("tests/test_calc.py", TEST_TOTAL)
    before = repo.git("status", "--porcelain", "--ignored")
    index = (repo.root / ".git" / "index").read_bytes()
    run(repo)
    assert repo.git("status", "--porcelain", "--ignored") == before
    assert (repo.root / ".git" / "index").read_bytes() == index
    assert not list(repo.root.rglob("__pycache__")) and not list(repo.root.rglob(".pytest_cache"))


def test_js_package_couldnt_check(tmp_path):
    repo = project(tmp_path / "p")
    repo.write(
        "web/package.json",
        '{"name": "web", "devDependencies": {"vitest": "1.0.0"}, "scripts": {"test": "vitest"}}\n',
    )
    repo.write("web/sum.js", "export const sum = (a, b) => a - b\n")
    repo.commit("web")
    repo.write("web/sum.js", "export const sum = (a, b) => a + b\n")
    repo.write(
        "web/sum.test.js",
        "import { sum } from './sum'\nit('adds', () => { expect(sum(1, 2)).toBe(3) })\n",
    )
    report = run(repo)
    assert report.verdict == v.COULDNT, report.to_json()
    assert "0.2" in " ".join(report.packages[0].reasons)
