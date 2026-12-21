"""The evaluation's reference rerun shares no code with the engine (evaluation.md, step 4)."""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parent.parent / "eval"


def imported(path: Path) -> set:
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize("name", ["rerun.py", "compare.py", "run_tool.py"])
def test_eval_does_not_import_engine(name):
    assert "falsifiable" not in imported(EVAL / name)


def test_compare_headline(tmp_path):
    rerun = {
        "a": {"status": "ok", "changed": ["t1"], "tests": {"t1": {"base": "failed", "head": "passed"}}},
        "b": {"status": "ok", "changed": ["t1"], "tests": {"t1": {"base": "passed", "head": "passed"}}},
        "c": {"status": "ok", "changed": ["t1", "t2"],
              "tests": {"t1": {"base": "passed", "head": "passed"},
                        "t2": {"base": "error", "head": "passed"}}},
        "d": {"status": "excluded", "reason": "build failed"},
        "e": {"status": "ok", "changed": [], "tests": {}},
    }  # fmt: skip
    tool = {"a": "proven", "b": "not proven", "c": "not proven"}
    (tmp_path / "rerun.json").write_text(json.dumps(rerun))
    (tmp_path / "tool.json").write_text(json.dumps(tool))
    out = subprocess.run(
        [sys.executable, "-I", str(EVAL / "compare.py"), str(tmp_path / "rerun.json"),
         "--tool", str(tmp_path / "tool.json"), "--json"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    result = json.loads(out)
    assert result["headline"] == {"all_pass_both": 1, "denominator": 3, "rate": 1 / 3}
    assert result["funnel"] == {
        "collected": 5,
        "excluded": {"build failed": 1},
        "no changed test": 1,
    }
    assert result["false_not_proven"] == {"count": 1, "of": 2}  # c had a proof the tool missed
    assert result["agreement"] == {"agree": 2, "of": 3}


def load_rerun():
    import importlib.util

    spec = importlib.util.spec_from_file_location("eval_rerun", EVAL / "rerun.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rerun_matches_pytest_junit_ids(tmp_path):
    rerun = load_rerun()
    xml = """<testsuites><testsuite>
      <testcase classname="tests.test_calc" name="test_total"/>
      <testcase classname="tests.test_calc.TestParse" name="test_empty[a]"/>
      <testcase classname="tests.test_calc.TestParse" name="test_empty[b]"><failure/></testcase>
      <testcase classname="" name="tests.test_new"><error message="collection failure"/></testcase>
    </testsuite></testsuites>"""
    (tmp_path / "r.xml").write_text(xml)
    results = rerun.junit(tmp_path / "r.xml")
    assert rerun.outcome(results, "tests/test_calc.py", "test_total") == "passed"
    assert rerun.outcome(results, "tests/test_calc.py", "TestParse::test_empty") == "failed"
    assert rerun.outcome(results, "tests/test_new.py", "test_x") == "missing"


def test_rerun_finds_new_and_edited_test_functions():
    rerun = load_rerun()
    old = "def test_a():\n    assert 1\n\ndef test_b():\n    assert 2\n"
    new = "def test_a():\n    assert 1\n\ndef test_b():\n    assert 3\n\nclass TestC:\n    def test_d(self):\n        pass\n"
    changed = {
        n for n, src in rerun.test_functions(new).items() if rerun.test_functions(old).get(n) != src
    }
    assert changed == {"test_b", "TestC::test_d"}


def test_rerun_sees_a_test_changed_only_in_its_parametrize_table():
    rerun = load_rerun()
    old = "import pytest\n\n@pytest.mark.parametrize('a', [1])\ndef test_a(a):\n    assert a\n"
    new = old.replace("[1]", "[1, 10**400]")
    assert rerun.test_functions(old)["test_a"] != rerun.test_functions(new)["test_a"]
