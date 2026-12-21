import json
import subprocess
import sys
from pathlib import Path

import pytest

from falsifiable import cli, config, gitx, session

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def proj(repo, monkeypatch):
    repo.write("pyproject.toml", "[project]\nname = 'calc'\n")
    repo.write("calc.py", "def total(xs):\n    return sum(xs)\n")
    repo.write(
        "tests/test_calc.py",
        "from calc import total\n\n\ndef test_total():\n    assert total([1]) == 1\n",
    )
    repo.commit()
    monkeypatch.chdir(repo.root)
    return repo


def test_cli_check_strict_exit_code(proj, capsys):
    proj.write("calc.py", "def total(xs):\n    return 0\n")
    assert cli.main(["check", "--base", "HEAD", "--strict"]) == 0  # no tests: never sends back
    proj.write("tests/test_calc.py", "import pytest\nfrom calc import total\n\n\n@pytest.mark.skip\n"
               "def test_total():\n    assert total([1]) == 1\n")  # fmt: skip
    assert cli.main(["check", "--base", "HEAD", "--strict"]) == 1
    assert cli.main(["check", "--base", "HEAD"]) == 0
    out = capsys.readouterr().out
    assert "### falsifiable: unverified" in out


def test_cli_check_json(proj, capsys):
    proj.write("calc.py", "def total(xs):\n    return 0\n")
    assert cli.main(["check", "--base", "HEAD", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "no tests"


def test_cli_mode_project_writes_config(proj, capsys):
    assert cli.main(["mode", "off", "--project"]) == 0
    assert config.load(proj.root, proj.root).mode == "off"
    assert cli.main(["mode", "report", "--project"]) == 0
    text = (proj.root / "pyproject.toml").read_text()
    assert text.count("[tool.falsifiable]") == 1 and 'mode = "report"' in text
    assert cli.main(["mode", "on", "--project"]) == 0
    assert config.load(proj.root, proj.root).mode == "nudge"


def test_cli_mode_session_records_shell_switch(proj):
    paths = gitx.repo_paths(proj.root)
    session.ensure_base(paths, "s1", None, config.Config(), "start")
    assert cli.main(["mode", "off"]) == 0
    s = session.load(paths, "s1")
    assert s.mode == "off" and s.switches[-1]["by"] == "shell"


def test_cli_declare_refactor_records_declaration(proj):
    paths = gitx.repo_paths(proj.root)
    session.ensure_base(paths, "s1", None, config.Config(), "start")
    assert cli.main(["declare", "refactor", "split parse() in two"]) == 0
    d = session.load(paths, "s1").declarations[-1]
    assert (d["kind"], d["reason"], d["by"], d["after_nudge"]) == (
        "refactor",
        "split parse() in two",
        "shell",
        False,
    )


def test_cli_receipt_last_and_pr(proj, capsys):
    proj.write("calc.py", "def total(xs):\n    return 0\n")
    cli.main(["check", "--base", "HEAD"])
    capsys.readouterr()
    assert cli.main(["receipt", "--last", "--pr"]) == 0
    assert "### falsifiable: no tests" in capsys.readouterr().out


def test_cli_usage_error_is_2(proj):
    with pytest.raises(SystemExit) as e:
        cli.main(["nonsense"])
    assert e.value.code == 2


def test_cli_trust(proj):
    assert cli.main(["trust"]) == 0
    assert session.trusted(proj.root)


def test_bin_shim_runs(proj):
    out = subprocess.run([sys.executable, str(ROOT / "bin" / "falsifiable"), "--version"],
                         capture_output=True, text=True)  # fmt: skip
    assert out.returncode == 0 and out.stdout.startswith("falsifiable ")


def test_stats(proj, capsys):
    proj.write("calc.py", "def total(xs):\n    return 0\n")
    cli.main(["check", "--base", "HEAD"])
    capsys.readouterr()
    assert cli.main(["stats"]) == 0
    assert "no tests" in capsys.readouterr().out
