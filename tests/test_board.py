import re
import time

from falsifiable import board, gitx, receipt
from falsifiable import verdicts as v

NOW = 1_800_000_000.0


def rec(verdict, age_days=0.0, source=1, tests=None, duration=2.0):
    return {"verdict": verdict, "written": NOW - age_days * 86400, "duration": duration,
            "files": {"source": source, "test": 1}, "base": {"commit": "a" * 40, "source": "session"},
            "head_commit": "b" * 40, "packages": [{"path": ".", "verdict": verdict, "reasons": [],
            "tests": tests or []}], "caveats": [], "scope_line": "x"}  # fmt: skip


def green(tid):
    return {"id": tid, "file": tid.split("::")[0], "cls": "green on both", "row": 9, "changed": True,
            "head": "passed", "base": "passed", "message": ""}  # fmt: skip


def test_proof_rate():
    rows = [rec(v.PROVEN), rec(v.PROVEN_WEAK), rec(v.NOT_PROVEN), rec(v.NO_TESTS),
            rec(v.TESTS_ONLY, source=0), rec(v.SKIPPED, source=0), rec(v.PROVEN, age_days=40)]  # fmt: skip
    assert board.proof_rate(rows, NOW) == (2, 4)


def test_board_escapes_html():
    hostile = "tests/test_x.py::test_<script>alert(1)</script>"
    page = board.render([rec(v.NOT_PROVEN, tests=[green(hostile)])], "<b>repo</b>", NOW)
    assert "<script" not in page and "<b>repo" not in page
    assert "&lt;script&gt;" in page


def test_board_has_no_external_urls():
    page = board.render([rec(v.PROVEN, tests=[green("tests/t.py::a")])], "repo", NOW)
    assert not re.search(r"""(src|href|url)\s*[=(]\s*["']?\s*(https?:|//)""", page, re.I)
    assert "<script" not in page.lower() and "@import" not in page


def test_tests_that_prove_nothing_are_listed_most_recent_first():
    rows = [rec(v.NOT_PROVEN, age_days=2, tests=[green("tests/t.py::old")]),
            rec(v.NOT_PROVEN, age_days=0, tests=[green("tests/t.py::new")])]  # fmt: skip
    page = board.render(rows, "repo", NOW)
    assert page.index("tests/t.py::new") < page.index("tests/t.py::old")


def test_empty_board_says_what_to_do():
    page = board.render([], "repo", NOW)
    assert "falsifiable check" in page


def test_write(repo):
    repo.write("a.py", "")
    repo.commit()
    paths = gitx.repo_paths(repo.root)
    receipt.write(paths, rec(v.PROVEN))
    path = board.write(paths)
    assert path == paths.git_dir / "falsifiable" / "board.html"
    assert "proven" in path.read_text() and time.time() > 0
