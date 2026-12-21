import os
import sys
import time

from falsifiable import config, pytest_runner

PY = sys.executable


def _run(repo, files, **kw):
    kw.setdefault("timeout", 60)
    kw.setdefault("import_check", [])
    return pytest_runner.run(
        tree=repo.root, package="", files=files, python=PY, cfg=config.Config(),
        label="t", ini=pytest_runner.write_ini(repo.root, ""), **kw,
    )  # fmt: skip


def _tests(res, phase="call"):
    return {r["id"]: r for r in res.records if r["type"] == "test" and r["phase"] == phase}


def test_reporter_records_assert_failure_with_frames(repo):
    repo.write("pkg/__init__.py", "")
    repo.write(
        "pkg/calc.py",
        "def total(xs):\n    return sum(xs)\n\ndef boom():\n    raise ValueError('bad')\n",
    )
    repo.write(
        "tests/test_calc.py",
        "from pkg.calc import total, boom\n\n"
        "def test_total():\n    assert total([1, 2]) == 4\n\n"
        "def test_boom():\n    boom()\n\n"
        "def test_ok():\n    assert total([1]) == 1\n",
    )
    res = _run(repo, ["tests/test_calc.py"])
    assert res.has_results
    t = _tests(res)
    a = t["tests/test_calc.py::test_total"]
    assert (a["outcome"], a["from_assert"], a["frame_file"]) == (
        "failed",
        True,
        "tests/test_calc.py",
    )
    b = t["tests/test_calc.py::test_boom"]
    assert (b["exc_type"], b["frame_file"]) == ("ValueError", "pkg/calc.py")
    assert t["tests/test_calc.py::test_ok"]["outcome"] == "passed"


def test_reporter_records_collection_error_with_missing_name(repo):
    repo.write("pkg/__init__.py", "")
    repo.write("pkg/calc.py", "def total(xs):\n    return sum(xs)\n")
    repo.write(
        "tests/test_new.py",
        "from pkg.calc import parse_empty\n\ndef test_p():\n    assert parse_empty() == []\n",
    )
    repo.write("tests/test_other.py", "def test_fine():\n    pass\n")
    res = _run(repo, ["tests/test_new.py", "tests/test_other.py"])
    assert res.has_results
    (err,) = [r for r in res.records if r["type"] == "collect_error"]
    assert err["path"] == "tests/test_new.py"
    assert err["exc_type"] == "ImportError" and err["missing_name"] == "parse_empty"
    assert _tests(res)["tests/test_other.py::test_fine"]["outcome"] == "passed"


def test_reporter_records_broken_conftest(repo):
    repo.write("conftest.py", "def oops(:\n")
    repo.write("tests/test_a.py", "def test_a():\n    pass\n")
    res = _run(repo, ["tests/test_a.py"])
    assert not res.has_results
    assert res.start_error and res.start_error["exc_type"] == "SyntaxError"
    assert res.start_error["frame_file"] == "conftest.py"


def test_isolation_flags_override_addopts(repo):
    repo.write("pyproject.toml", '[tool.pytest.ini_options]\naddopts = "-x --lf"\n')
    repo.write(
        "tests/test_f.py",
        "def test_1():\n    assert 0\n\ndef test_2():\n    assert 0\n\ndef test_3():\n    assert 0\n",
    )
    res = _run(repo, ["tests/test_f.py"])
    assert len([t for t in _tests(res).values() if t["outcome"] == "failed"]) == 3


def test_setup_error_is_error_outcome(repo):
    repo.write(
        "tests/conftest.py",
        "import pytest\n\n@pytest.fixture\ndef thing():\n    raise RuntimeError('no')\n",
    )
    repo.write("tests/test_s.py", "def test_s(thing):\n    pass\n")
    res = _run(repo, ["tests/test_s.py"])
    rec = _tests(res, "setup")["tests/test_s.py::test_s"]
    assert (rec["outcome"], rec["frame_file"]) == ("error", "tests/conftest.py")


def test_xfail_and_skip_outcomes(repo):
    repo.write(
        "tests/test_x.py",
        "import pytest\n\n@pytest.mark.xfail\ndef test_xf():\n    assert 0\n\n"
        "@pytest.mark.skip\ndef test_sk():\n    pass\n",
    )
    res = _run(repo, ["tests/test_x.py"])
    setup = _tests(res, "setup")
    assert _tests(res)["tests/test_x.py::test_xf"]["outcome"] == "xfailed"
    assert setup["tests/test_x.py::test_sk"]["outcome"] == "skipped"


def test_timeout_kills_process_group(repo, tmp_path):
    pidfile = tmp_path / "child.pid"
    repo.write(
        "tests/test_slow.py",
        "import subprocess, time\n\ndef test_slow():\n"
        f"    p = subprocess.Popen(['sleep', '60'])\n    open({str(pidfile)!r}, 'w').write(str(p.pid))\n"
        "    time.sleep(60)\n",
    )
    t0 = time.monotonic()
    res = _run(repo, ["tests/test_slow.py"], timeout=3)
    assert res.timed_out and not res.has_results
    assert time.monotonic() - t0 < 15
    pid = int(pidfile.read_text())
    time.sleep(0.3)
    try:
        os.kill(pid, 0)
        alive = True
    except ProcessLookupError:
        alive = False
    assert not alive


def test_import_check_flags_module_outside_tree(repo):
    repo.write("pkg/__init__.py", "")
    repo.write("tests/test_a.py", "def test_a():\n    pass\n")
    res = _run(repo, ["tests/test_a.py"], import_check=["pkg", "json"])
    checks = {r["module"]: r for r in res.records if r["type"] == "import_check"}
    assert checks["pkg"]["inside"] is True
    assert checks["json"]["inside"] is False


def test_write_ini_converts_pyproject_table(repo, tmp_path):
    repo.write(
        "pyproject.toml",
        '[tool.pytest.ini_options]\nasyncio_mode = "auto"\nmarkers = ["slow: slow", "db"]\nxfail_strict = true\n',
    )
    text = pytest_runner.write_ini(repo.root, "").read_text()
    assert "[pytest]" in text and "asyncio_mode = auto" in text
    assert "markers =\n    slow: slow\n    db" in text
    assert "xfail_strict = true" in text


def test_find_python_order(repo, monkeypatch, tmp_path):
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    assert pytest_runner.find_python(config.Config(), repo.root, repo.root) is None
    venv = repo.root / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("")
    assert pytest_runner.find_python(config.Config(), repo.root, repo.root) == str(venv / "python")
    assert pytest_runner.find_python(config.Config(python=PY), repo.root, repo.root) == PY


def test_plugin_options_are_taken_out_of_addopts():
    opts = "-q --reruns 2 --reruns-delay=1 -p randomly --randomly-seed=1 --only-rerun X --sw -p no:randomly -v"
    assert pytest_runner.neutral_addopts(opts) == "-q -v"


def test_stepwise_in_addopts_doesnt_hide_tests(repo):
    repo.write("pyproject.toml", '[tool.pytest.ini_options]\naddopts = "--sw"\n')
    repo.write("tests/test_f.py", "def test_1():\n    assert 0\n\ndef test_2():\n    assert 0\n")
    res = _run(repo, ["tests/test_f.py"])
    assert len([t for t in _tests(res).values() if t["outcome"] == "failed"]) == 2
