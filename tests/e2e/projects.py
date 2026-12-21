"""Small real projects for the end-to-end checks: a git repo per verdict."""

from __future__ import annotations

import sys

from helpers import Repo

CALC_BROKEN = "def total(xs):\n    return 0\n"
CALC_FIXED = "def total(xs):\n    return sum(xs)\n"
TEST_TOTAL = "from calc import total\n\n\ndef test_total():\n    assert total([1, 2]) == 3\n"


def project(root, files: dict | None = None, python: str = sys.executable) -> Repo:
    """A flat-layout project that tests run in with ``python``, committed once."""
    repo = Repo(root)
    repo.write(
        "pyproject.toml",
        f"[project]\nname = 'calc'\nversion = '0'\n\n[tool.falsifiable]\npython = '{python}'\n",
    )
    for path, text in (files or {"calc.py": CALC_BROKEN}).items():
        repo.write(path, text)
    repo.commit("base")
    return repo
