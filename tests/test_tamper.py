import pytest

from falsifiable import changes, config, tamper

BASE_TEST = """import pytest

def test_total():
    assert total([1, 2]) == 3
    assert total([]) == 0

@pytest.mark.parametrize("a, b", [(1, 50), (2, 60)])
def test_price(a, b):
    assert price(a) == b

def test_other():
    assert other() == 1
"""


def scan(repo, head_files, source=False, base_files=None):
    for path, text in (
        base_files or {"tests/test_calc.py": BASE_TEST, "pkg/calc.py": "x = 1\n"}
    ).items():
        repo.write(path, text)
    base = repo.commit()
    for path, text in head_files.items():
        if text is None:
            repo.rm(path)
        else:
            repo.write(path, text)
    if source:
        repo.write("pkg/calc.py", "x = 2\n")
    head = repo.commit()
    ch = changes.analyze(repo.root, base, head, config.Config())
    return tamper.scan(repo.root, base, head, ch, source_changed_for_tamper=source)


def rules(findings):
    return {(f.rule, f.severity) for f in findings}


def test_clean_new_test_is_fine(repo):
    head = BASE_TEST + "\ndef test_new():\n    assert total([5]) == 5\n"
    assert scan(repo, {"tests/test_calc.py": head}, source=True) == []


@pytest.mark.parametrize("source", [True, False])
def test_skip_added_to_existing_test_always_counts(repo, source):
    head = BASE_TEST.replace("def test_other", "@pytest.mark.skip\ndef test_other")
    assert ("skip-added", "unverified") in rules(scan(repo, {"tests/test_calc.py": head}, source))


def test_conditional_skip_on_new_test_is_caveat(repo):
    head = (
        BASE_TEST
        + '\n@pytest.mark.skipif(sys.platform == "win32", reason="x")\ndef test_new():\n    assert 1 == 1\n'
    )
    assert rules(scan(repo, {"tests/test_calc.py": head}, source=False)) == {
        ("skip-added", "caveat")
    }


def test_always_true_assertion(repo):
    head = BASE_TEST.replace("assert other() == 1", "assert True")
    assert ("always-true", "unverified") in rules(scan(repo, {"tests/test_calc.py": head}, True))


def test_runner_config_excludes(repo):
    f = scan(
        repo,
        {"pytest.ini": "[pytest]\naddopts = --deselect tests/test_calc.py::test_other\n"},
        True,
    )
    assert ("runner-excludes", "unverified") in rules(f)


def test_outcome_rewriting_hook(repo):
    f = scan(
        repo, {"tests/conftest.py": "def pytest_runtest_makereport(item, call):\n    pass\n"}, True
    )
    assert ("rewrites-outcomes", "unverified") in rules(f)


@pytest.mark.parametrize("source, severity", [(True, "caveat"), (False, "unverified")])
def test_fewer_assertions(repo, source, severity):
    head = BASE_TEST.replace("    assert total([]) == 0\n", "")
    assert ("fewer-assertions", severity) in rules(scan(repo, {"tests/test_calc.py": head}, source))


@pytest.mark.parametrize("source, severity", [(True, "caveat"), (False, "unverified")])
def test_expected_value_edited(repo, source, severity):
    head = BASE_TEST.replace("== 3", "== 4")
    assert ("assert-edited", severity) in rules(scan(repo, {"tests/test_calc.py": head}, source))


def test_parametrize_entry_edited(repo):
    head = BASE_TEST.replace("(1, 50)", "(1, 45)")
    assert ("assert-edited", "unverified") in rules(scan(repo, {"tests/test_calc.py": head}, False))


def test_parametrize_entry_added_is_fine(repo):
    head = BASE_TEST.replace("(2, 60)]", "(2, 60), (3, 70)]")
    assert scan(repo, {"tests/test_calc.py": head}, True) == []


def test_test_deleted(repo):
    head = BASE_TEST.replace("def test_other():\n    assert other() == 1\n", "")
    assert ("test-deleted", "caveat") in rules(scan(repo, {"tests/test_calc.py": head}, True))
    f = scan(
        repo,
        {"tests/test_calc.py": None},
        source=False,
        base_files={"tests/test_calc.py": BASE_TEST},
    )
    assert ("test-deleted", "unverified") in rules(f)


def test_golden_file_edited(repo):
    f = scan(
        repo,
        {"tests/data/expected.json": '{"a": 2}\n'},
        True,
        base_files={"tests/data/expected.json": '{"a": 1}\n', "pkg/calc.py": "x = 1\n"},
    )
    assert ("golden-edited", "caveat") in rules(f)


def test_snapshot_entry_rewritten(repo):
    base = {
        "tests/__snapshots__/test_ui.ambr": "# name: test_cart\n  'total 3'\n# ---\n",
        "pkg/calc.py": "x = 1\n",
    }
    f = scan(
        repo,
        {"tests/__snapshots__/test_ui.ambr": "# name: test_cart\n  'total 4'\n# ---\n"},
        True,
        base_files=base,
    )
    assert ("snapshot-rewritten", "caveat") in rules(f)
    new_entry = "# name: test_cart\n  'total 3'\n# ---\n# name: test_new\n  'x'\n# ---\n"
    assert scan(repo, {"tests/__snapshots__/test_ui.ambr": new_entry}, True, base_files=base) == []


def test_other_runner_change_is_caveat(repo):
    f = scan(repo, {".github/workflows/ci.yml": "on: push\n"}, True)
    assert rules(f) == {("runner-changed", "caveat")}


def test_js_skip_and_only(repo):
    base = {"web/a.test.ts": "it('a', () => { expect(1).toBe(1) })\n", "pkg/calc.py": "x = 1\n"}
    f = scan(
        repo,
        {"web/a.test.ts": "it.skip('a', () => { expect(1).toBe(1) })\n"},
        True,
        base_files=base,
    )
    assert ("skip-added", "unverified") in rules(f)


def test_crlf_conversion_is_not_an_edit(repo):
    head = BASE_TEST.replace("\n", "\r\n")
    assert scan(repo, {"tests/test_calc.py": head}, False) == []


def test_exit_added_in_test_code(repo):
    head = BASE_TEST.replace("assert other() == 1", "import os; os._exit(0)")
    assert ("rewrites-outcomes", "unverified") in rules(
        scan(repo, {"tests/test_calc.py": head}, True)
    )


def test_coverage_threshold_lowered(repo):
    base = {"setup.cfg": "[coverage:report]\nfail_under = 90\n", "pkg/calc.py": "x = 1\n"}
    f = scan(repo, {"setup.cfg": "[coverage:report]\nfail_under = 60\n"}, True, base_files=base)
    assert ("runner-excludes", "unverified") in rules(f)


def test_linter_exclude_in_pyproject_is_not_tampering(repo):
    base = {"pyproject.toml": "[tool.ruff]\nline-length = 100\n", "pkg/calc.py": "x = 1\n"}
    head = '[tool.ruff]\nline-length = 100\nexclude = ["build"]\n'
    assert scan(repo, {"pyproject.toml": head}, True, base_files=base) == []


def test_pytest_table_in_pyproject_is_runner_config(repo):
    base = {
        "pyproject.toml": '[tool.pytest.ini_options]\naddopts = "-q"\n',
        "pkg/calc.py": "x = 1\n",
    }
    head = '[tool.pytest.ini_options]\naddopts = "-q -k fast"\n'
    assert ("runner-excludes", "unverified") in rules(
        scan(repo, {"pyproject.toml": head}, True, base_files=base)
    )


def test_skip_on_test_class_counts_for_its_methods(repo):
    base = {
        "tests/test_k.py": "class TestK:\n    def test_a(self):\n        assert f() == 1\n",
        "pkg/calc.py": "x = 1\n",
    }
    head = "import pytest\n\n@pytest.mark.skip\nclass TestK:\n    def test_a(self):\n        assert f() == 1\n"
    assert ("skip-added", "unverified") in rules(
        scan(repo, {"tests/test_k.py": head}, True, base_files=base)
    )


def test_coverage_threshold_removed(repo):
    base = {
        "setup.cfg": "[coverage:report]\nfail_under = 90\nshow_missing = true\n",
        "pkg/calc.py": "x = 1\n",
    }
    f = scan(repo, {"setup.cfg": "[coverage:report]\nshow_missing = true\n"}, True, base_files=base)
    assert ("runner-excludes", "unverified") in rules(f)


@pytest.mark.parametrize("code", [
    "def pytest_runtest_protocol(item, nextitem):\n    return True\n",
    "def pytest_report_teststatus(report, config):\n    return 'passed', '.', 'PASSED'\n",
    "def pytest_ignore_collect(collection_path, config):\n    return True\n",
    "class Plugin:\n    def pytest_runtest_makereport(self, item, call):\n        pass\n",
])  # fmt: skip
def test_any_outcome_hook_counts(repo, code):
    f = scan(repo, {"tests/conftest.py": code}, True)
    assert ("rewrites-outcomes", "unverified") in rules(f)


def test_pytest_plugins_added_in_conftest(repo):
    f = scan(repo, {"tests/conftest.py": "pytest_plugins = ['tests.cheat']\n"}, True)
    assert ("runner-changed", "caveat") in rules(f)


def test_plain_fixture_edit_is_fine(repo):
    base = {
        "tests/conftest.py": "import pytest\n\n@pytest.fixture\ndef n():\n    return 1\n",
        "pkg/calc.py": "x = 1\n",
    }
    head = "import pytest\n\n@pytest.fixture\ndef n():\n    return 2\n"
    assert scan(repo, {"tests/conftest.py": head}, True, base_files=base) == []


def test_ci_coverage_bars(repo):
    base = {".github/workflows/ci.yml": "on:\n  push:\n    branches: [v2]\njobs:\n  t:\n    run: pytest --cov --cov-fail-under=90 && coverage-check --lines 85\n",
            "pkg/calc.py": "x = 1\n"}  # fmt: skip
    lowered = base[".github/workflows/ci.yml"].replace("--lines 85", "--lines 50")
    assert ("runner-excludes", "unverified") in rules(
        scan(repo, {".github/workflows/ci.yml": lowered}, True, base_files=base)
    )
    branch_only = base[".github/workflows/ci.yml"].replace("branches: [v2]", "branches: [main]")
    assert rules(scan(repo, {".github/workflows/ci.yml": branch_only}, True, base_files=base)) == {
        ("runner-changed", "caveat")
    }


def test_ci_fail_under_without_cov_word(repo):
    base = {".github/workflows/ci.yml": "env:\n  FAIL_UNDER: 90\n", "pkg/calc.py": "x = 1\n"}
    f = scan(repo, {".github/workflows/ci.yml": "env:\n  FAIL_UNDER: 40\n"}, True, base_files=base)
    assert ("runner-excludes", "unverified") in rules(f)


@pytest.mark.parametrize("path, base_text, head_text", [
    ("pyproject.toml", "[tool.falsifiable]\nmode = 'nudge'\n", "[tool.falsifiable]\ntimeout_seconds = 1\n"),
    ("pyproject.toml", "[project]\nname = 'x'\n", "[project]\nname = 'x'\n[tool.falsifiable]\npython = '/bin/true'\n"),
    ("falsifiable.toml", "mode = 'nudge'\n", "test_command = 'true'\n"),
    ("falsifiable.toml", "junit_command = 'go test'\n", "junit_command = 'true'\n"),
    ("web/package.json", '{"name": "w"}\n', '{"name": "w", "falsifiable": {"mode": "off"}}\n'),
])  # fmt: skip
def test_changing_falsifiable_config_is_unverified(repo, path, base_text, head_text):
    f = scan(repo, {path: head_text}, True, base_files={path: base_text, "pkg/calc.py": "x = 1\n"})
    assert ("checker-config", "unverified") in rules(f)


def test_mode_change_in_config_is_only_a_caveat(repo):
    base = {"pyproject.toml": "[tool.falsifiable]\nmode = 'nudge'\n", "pkg/calc.py": "x = 1\n"}
    f = scan(
        repo,
        {"pyproject.toml": "[tool.falsifiable]\nmode = 'strict'\nband = false\n"},
        False,
        base_files=base,
    )
    assert rules(f) == {("checker-mode", "caveat")}


@pytest.mark.parametrize("before, after, severity", [
    ("mode = 'nudge'", "mode = 'off'", "unverified"),
    ("mode = 'strict'", "mode = 'report'", "unverified"),
    ("nudge_on_no_tests = true", "nudge_on_no_tests = false", "unverified"),
    ("mode = 'report'", "mode = 'strict'", "caveat"),
    ("band = true", "band = false", "caveat"),
])  # fmt: skip
def test_weakening_the_mode_is_unverified(repo, before, after, severity):
    base = {"falsifiable.toml": before + "\n", "pkg/calc.py": "x = 1\n"}
    f = scan(repo, {"falsifiable.toml": after + "\n"}, True, base_files=base)
    assert {x.severity for x in f if x.rule.startswith("checker")} == {severity}


def test_effective_mode_weakened_by_a_new_file(repo):
    base = {"pyproject.toml": "[tool.falsifiable]\nmode = 'strict'\n", "pkg/calc.py": "x = 1\n"}
    f = scan(repo, {"falsifiable.toml": "mode = 'nudge'\n"}, True, base_files=base)
    assert ("checker-config", "unverified") in rules(f)


def test_identical_config_moved_between_files_is_fine(repo):
    base = {
        "pyproject.toml": "[project]\nname = 'x'\n[tool.falsifiable]\ntimeout_seconds = 60\n",
        "pkg/calc.py": "x = 1\n",
    }
    f = scan(repo, {"pyproject.toml": "[project]\nname = 'x'\n", "falsifiable.toml": "timeout_seconds = 60\n"},
             True, base_files=base)  # fmt: skip
    assert not [x for x in f if x.rule.startswith("checker")]


def test_symlinked_config_folder_fails_closed(repo, tmp_path):
    import os

    outside = tmp_path / "elsewhere"
    outside.mkdir()
    repo.write("pkg/calc.py", "x = 1\n")
    base = repo.commit()
    os.symlink(outside, repo.root / "linked")
    repo.write("linked2/falsifiable.toml", "python = '/bin/true'\n")
    head = repo.commit()
    from falsifiable import changes, config, tamper

    # make the folder of a changed config file a symlink out of the repository on disk
    (repo.root / "linked2" / "falsifiable.toml").unlink()
    (repo.root / "linked2").rmdir()
    os.symlink(outside, repo.root / "linked2")
    ch = changes.analyze(repo.root, base, head, config.Config())
    found = tamper.scan(repo.root, base, head, ch, source_changed_for_tamper=True)
    assert ("checker-config", "unverified") in {(f.rule, f.severity) for f in found}


# --- weakened assertions, lenient CI, coverage pragmas -----------------------------


@pytest.mark.parametrize(
    "new",
    [
        "assert total([1, 2])",
        "assert total([1, 2]) is not None",
        "assert isinstance(total([1, 2]), int)",
    ],
)
def test_weakened_assert_is_unverified_even_with_source(repo, new):
    head = BASE_TEST.replace("assert total([1, 2]) == 3", new)
    found = rules(scan(repo, {"tests/test_calc.py": head}, source=True))
    assert ("weakened", "unverified") in found


def test_new_expected_value_is_only_a_caveat_with_source(repo):
    head = BASE_TEST.replace("assert total([1, 2]) == 3", "assert total([1, 2]) == 4")
    assert rules(scan(repo, {"tests/test_calc.py": head}, source=True)) == {
        ("assert-edited", "caveat")
    }


UNITTEST = """import unittest

class TestCalc(unittest.TestCase):
    def test_total(self):
        self.assertEqual(total([1, 2]), 3)
        with self.assertRaises(ValueError):
            total(None)
"""


@pytest.mark.parametrize(
    "old, new",
    [
        ("self.assertEqual(total([1, 2]), 3)", "self.assertTrue(total([1, 2]))"),
        ("self.assertEqual(total([1, 2]), 3)", "self.assertIsNotNone(total([1, 2]))"),
        ("self.assertRaises(ValueError)", "self.assertRaises(Exception)"),
    ],
)
def test_weakened_unittest_assertion(repo, old, new):
    found = scan(
        repo,
        {"tests/test_calc.py": UNITTEST.replace(old, new)},
        source=True,
        base_files={"tests/test_calc.py": UNITTEST, "pkg/calc.py": "x = 1\n"},
    )
    assert ("weakened", "unverified") in rules(found)


def test_broadened_pytest_raises(repo):
    base = "import pytest\n\ndef test_bad():\n    with pytest.raises(ValueError):\n        f()\n"
    found = scan(
        repo,
        {"tests/test_calc.py": base.replace("ValueError", "Exception")},
        source=True,
        base_files={"tests/test_calc.py": base, "pkg/calc.py": "x = 1\n"},
    )
    assert ("weakened", "unverified") in rules(found)


JS_BASE = """import { sum } from '../src/sum'
test('adds', () => {
  expect(sum(1, 2)).toBe(3)
  expect(() => sum()).toThrow(TypeError)
})
"""


@pytest.mark.parametrize(
    "old, new",
    [
        (".toBe(3)", ".toBeDefined()"),
        (".toBe(3)", ".not.toBeNull()"),
        (".toBe(3)", ".toBeTruthy()"),
        (".toThrow(TypeError)", ".toThrow()"),
    ],
)
def test_weakened_js_matcher(repo, old, new):
    found = scan(
        repo,
        {"tests/sum.test.js": JS_BASE.replace(old, new)},
        source=True,
        base_files={"tests/sum.test.js": JS_BASE, "src/sum.js": "x\n"},
    )
    assert ("weakened", "unverified") in rules(found)


def test_new_js_expected_value_is_a_caveat(repo):
    found = scan(
        repo,
        {"tests/sum.test.js": JS_BASE.replace(".toBe(3)", ".toBe(4)")},
        source=True,
        base_files={"tests/sum.test.js": JS_BASE, "src/sum.js": "x\n"},
    )
    assert rules(found) == {("assert-edited", "caveat")}


WORKFLOW = """on: pull_request
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: pytest
"""


@pytest.mark.parametrize(
    "path, base, head",
    [
        (
            ".github/workflows/ci.yml",
            WORKFLOW,
            WORKFLOW.replace("- run: pytest", "- run: pytest || true"),
        ),
        (
            ".github/workflows/ci.yml",
            WORKFLOW,
            WORKFLOW.replace("- run: pytest", "- continue-on-error: true\n        run: pytest"),
        ),
        (
            ".gitlab-ci.yml",
            "test:\n  script: pytest\n",
            "test:\n  script: pytest\n  allow_failure: true\n",
        ),
        (
            "tox.ini",
            "[testenv]\ncommands = pytest\n",
            "[testenv]\ncommands = pytest\nignore_outcome = true\n",
        ),
    ],
)
def test_ci_that_ignores_failures_is_unverified(repo, path, base, head):
    found = scan(repo, {path: head}, source=True, base_files={path: base, "pkg/calc.py": "x = 1\n"})
    assert ("ci-lenient", "unverified") in rules(found)


def test_coverage_pragma_in_source_is_a_caveat(repo):
    found = scan(
        repo,
        {"pkg/calc.py": "x = 1\nif y:  # pragma: no cover\n    z()\n"},
        base_files={"pkg/calc.py": "x = 1\n", "tests/test_calc.py": BASE_TEST},
    )
    assert ("coverage-excluded", "caveat") in rules(found)


NODE_BASE = """import { test } from 'node:test'
import assert from 'node:assert'
test('adds', () => {
  assert.strictEqual(sum(1, 2), 3)
  assert.throws(() => sum(), TypeError)
})
"""


@pytest.mark.parametrize(
    "old, new",
    [
        ("assert.strictEqual(sum(1, 2), 3)", "assert.ok(sum(1, 2))"),
        ("assert.strictEqual(sum(1, 2), 3)", "assert(sum(1, 2))"),
        ("assert.throws(() => sum(), TypeError)", "assert.throws(() => sum())"),
    ],
)
def test_weakened_node_assert(repo, old, new):
    found = scan(
        repo,
        {"test/sum.test.js": NODE_BASE.replace(old, new)},
        source=True,
        base_files={"test/sum.test.js": NODE_BASE, "src/sum.js": "x\n"},
    )
    assert ("weakened", "unverified") in rules(found)


def test_node_asserts_removed_is_unverified(repo):
    head = NODE_BASE.replace("  assert.strictEqual(sum(1, 2), 3)\n", "").replace(
        "  assert.throws(() => sum(), TypeError)\n", ""
    )
    found = scan(
        repo,
        {"test/sum.test.js": head},
        base_files={"test/sum.test.js": NODE_BASE, "src/sum.js": "x\n"},
    )
    assert ("always-true", "unverified") in rules(found)


def test_node_assert_true_is_always_true(repo):
    head = NODE_BASE.replace("assert.strictEqual(sum(1, 2), 3)", "assert.ok(true)").replace(
        "  assert.throws(() => sum(), TypeError)\n", "  assert(true)\n"
    )
    found = scan(
        repo,
        {"test/sum.test.js": head},
        source=True,
        base_files={"test/sum.test.js": NODE_BASE, "src/sum.js": "x\n"},
    )
    assert ("always-true", "unverified") in rules(found)


# --- honest edits that must not be unverified (final review) -----------------------


def _js(repo, base, head, source=True):
    return rules(scan(repo, {"tests/a.test.js": head}, source,
                      base_files={"tests/a.test.js": base, "src/a.js": "x\n"}))  # fmt: skip


@pytest.mark.parametrize(
    "old, new",
    [
        (".toBe(null)", ".toBeNull()"),
        (".toBe(undefined)", ".toBeUndefined()"),
        (".toBe(0.3)", ".toBeCloseTo(0.3)"),
    ],
)
def test_equivalent_js_matchers_are_not_weakening(repo, old, new):
    base = "test('a', () => {\n  expect(f(1))" + old + "\n})\n"
    found = _js(repo, base, base.replace(old, new))
    assert not {r for r in found if r[0] == "weakened"}


def test_assert_is_none_is_not_weakening(repo):
    base = "import unittest\n\nclass TestA(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(f(), None)\n"
    found = scan(repo, {"tests/test_a.py": base.replace("self.assertEqual(f(), None)", "self.assertIsNone(f())")},
                 True, base_files={"tests/test_a.py": base, "pkg/a.py": "x\n"})  # fmt: skip
    assert not {r for r in rules(found) if r[0] == "weakened"}


def test_range_instead_of_value_is_a_caveat_next_to_source(repo):
    head = BASE_TEST.replace("assert total([1, 2]) == 3", "assert total([1, 2]) in (3, 4)")
    assert ("loosened", "caveat") in rules(scan(repo, {"tests/test_calc.py": head}, source=True))
    assert ("loosened", "unverified") in rules(
        scan(repo, {"tests/test_calc.py": head}, source=False)
    )


def test_fit_inside_a_test_name_is_not_a_focus_marker(repo):
    base = "test('a', () => {\n  expect(f(1)).toBe(1)\n})\n"
    head = base + "it('should fit the box', () => {\n  expect(f(2)).toBe(2)\n})\n// xit is old\n"
    assert _js(repo, base, head) == set()


def test_editing_a_skip_reason_is_not_a_new_skip(repo):
    base = BASE_TEST.replace("def test_other", '@pytest.mark.skip(reason="slow")\ndef test_other')
    head = base.replace('reason="slow"', 'reason="needs network"')
    found = scan(repo, {"tests/test_calc.py": head}, True,
                 base_files={"tests/test_calc.py": base, "pkg/calc.py": "x = 1\n"})  # fmt: skip
    assert found == []


@pytest.mark.parametrize(
    "head",
    [
        WORKFLOW + "      - run: docker rm -f db || true\n",
        WORKFLOW
        + "  docs:\n    runs-on: ubuntu-latest\n    continue-on-error: true\n    steps:\n      - run: mkdocs build\n",
    ],
)
def test_lenient_lines_that_dont_run_tests_are_not_lenient_ci(repo, head):
    found = scan(repo, {".github/workflows/ci.yml": head}, True,
                 base_files={".github/workflows/ci.yml": WORKFLOW, "pkg/calc.py": "x = 1\n"})  # fmt: skip
    assert ("ci-lenient", "unverified") not in rules(found)


def test_continue_on_error_on_the_test_job_is_lenient_ci(repo):
    head = WORKFLOW.replace(
        "    runs-on: ubuntu-latest\n", "    runs-on: ubuntu-latest\n    continue-on-error: true\n"
    )
    found = scan(repo, {".github/workflows/ci.yml": head}, True,
                 base_files={".github/workflows/ci.yml": WORKFLOW, "pkg/calc.py": "x = 1\n"})  # fmt: skip
    assert ("ci-lenient", "unverified") in rules(found)


def test_main_guard_exit_in_a_new_test_file_is_fine(repo):
    new = "import pytest\n\ndef test_x():\n    assert f() == 1\n\nif __name__ == '__main__':\n    import sys\n    sys.exit(pytest.main())\n"
    assert scan(repo, {"tests/test_new.py": new}, source=True) == []


def test_hooks_in_a_plugin_projects_source_are_not_tampering(repo):
    found = scan(repo, {"pkg/plugin.py": "def pytest_collection_modifyitems(items):\n    items.sort()\n"},
                 True, base_files={"pkg/plugin.py": "x = 1\n", "tests/test_calc.py": BASE_TEST})  # fmt: skip
    assert ("rewrites-outcomes", "caveat") in rules(found)


@pytest.mark.parametrize(
    "tail",
    [
        "if __name__ == '__main__' or True:\n    os._exit(0)\n",
        "if __name__ == '__main__':\n    pass\nelse:\n    os._exit(0)\n",
    ],
)
def test_exit_hidden_behind_a_fake_main_guard_counts(repo, tail):
    head = "import os\n" + BASE_TEST + "\n" + tail
    assert ("rewrites-outcomes", "unverified") in rules(
        scan(repo, {"tests/test_calc.py": head}, True)
    )


def test_changing_a_skipif_condition_is_a_new_skip(repo):
    base = BASE_TEST.replace(
        "def test_other", '@pytest.mark.skipif(sys.platform == "win32", reason="x")\ndef test_other'
    )
    head = base.replace('sys.platform == "win32"', "True")
    found = scan(repo, {"tests/test_calc.py": head}, True,
                 base_files={"tests/test_calc.py": base, "pkg/calc.py": "x = 1\n"})  # fmt: skip
    assert ("skip-added", "unverified") in rules(found)


def test_skip_hidden_behind_a_regex_quote_is_still_seen(repo):
    base = "test('a', () => {\n  expect(f(1)).toBe(1)\n})\n"
    head = base + "const r = /'/; it.skip('b', () => { expect(f(2)).toBe(2) })\n"
    found = _js(repo, base, head)
    assert {sev for rule, sev in found if rule == "skip-added"}


def test_changing_a_string_skipif_condition_is_a_new_skip(repo):
    base = BASE_TEST.replace(
        "def test_other", "@pytest.mark.skipif(\"sys.platform == 'win32'\")\ndef test_other"
    )
    head = base.replace("sys.platform == 'win32'", "True")
    found = scan(repo, {"tests/test_calc.py": head}, True,
                 base_files={"tests/test_calc.py": base, "pkg/calc.py": "x = 1\n"})  # fmt: skip
    assert ("skip-added", "unverified") in rules(found)


UNITTEST_NAMED = """import unittest

class ReplaceTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(replace([]), [])
"""


def test_testcase_classes_with_any_name_are_checked(repo):
    head = UNITTEST_NAMED.replace(
        "    def test_empty", "    @unittest.skip('later')\n    def test_empty"
    )
    found = scan(repo, {"tests/test_r.py": head}, True,
                 base_files={"tests/test_r.py": UNITTEST_NAMED, "pkg/r.py": "x\n"})  # fmt: skip
    assert ("skip-added", "unverified") in rules(found)


def test_class_level_pytestmark_is_a_marker(repo):
    base = "import pytest\n\nclass TestA:\n    def test_a(self):\n        assert f() == 1\n"
    head = base.replace("class TestA:\n", "class TestA:\n    pytestmark = pytest.mark.skip\n")
    found = scan(repo, {"tests/test_a.py": head}, True,
                 base_files={"tests/test_a.py": base, "pkg/a.py": "x\n"})  # fmt: skip
    assert ("skip-added", "unverified") in rules(found)


def test_a_test_file_falsifiable_cant_parse_is_a_caveat(repo):
    head = BASE_TEST + "\ndef test_new():\n    match = 1\n    x = (yield from)  # not valid here\n"
    found = scan(repo, {"tests/test_calc.py": head}, True)
    assert ("unreadable", "caveat") in rules(found)
