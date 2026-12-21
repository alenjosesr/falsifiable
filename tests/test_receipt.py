import json
import re

from falsifiable import check, gitx, receipt
from falsifiable import verdicts as v


def report(**kw):
    t = check.TestReport("tests/test_parse.py::test_empty", "tests/test_parse.py", "proof", 8,
                         True, "passed", "failed", kind="behaviour",
                         message="behaviour: AssertionError: expected []")  # fmt: skip
    pkg = check.PackageReport(".", "pytest", v.PROVEN, [], [t])
    base = dict(verdict=v.PROVEN, packages=[pkg], base=check.BaseInfo("a" * 40, "session", None),
                head_commit="b" * 40, session_id="s1")  # fmt: skip
    base.update(kw)
    return check.Report(**base)


def outside_code(md: str) -> str:
    return re.sub(r"`[^`\n]*`", "", md)


def test_receipt_has_scope_line():
    md = receipt.render_markdown(report())
    assert md.startswith("### falsifiable: proven")
    assert "Scope: the 1 touched test only; the rest of the suite was not run." in md
    assert check.SCOPE in md
    assert (
        "| `tests/test_parse.py::test_empty` | red: behaviour: AssertionError: expected [] | green |"
        in md
    )


def test_receipt_escapes_hostile_names():
    hostile = "tests/test_x.py::test_<img src=x onerror=1>[@team]"
    t = check.TestReport(hostile, "tests/test_x.py", "green on both", 9, True, "passed", "passed",
                         message="see `rm -rf` | @org/admins")  # fmt: skip
    pkg = check.PackageReport(".", "pytest", v.NOT_PROVEN, ["@team look <script>"], [t])
    md = receipt.pr_safe(receipt.render_markdown(report(verdict=v.NOT_PROVEN, packages=[pkg])))
    assert "<" not in outside_code(md) and ">" not in outside_code(md)
    assert "@team" not in md and "@org" not in md
    for line in md.splitlines():
        if line.startswith("| `tests/test_x.py"):
            assert line.count(" | ") == 2  # the hostile name didn't add table cells


def test_receipt_quotes_declared_refactor_and_switches():
    md = receipt.render_markdown(report(
        verdict=v.REFACTOR,
        declaration={"kind": "refactor", "reason": "split parse()", "after_nudge": True, "by": "shell"},
        switches=[{"mode": "off", "at": 0, "by": "person"}, {"mode": "nudge", "at": 60, "by": "person"}],
    ))  # fmt: skip
    assert 'Declared refactor (from the shell, after a nudge): "split parse()"' in md
    assert "falsifiable was off from" in md


def test_messages_are_cut():
    long = "x" * 1000
    t = check.TestReport(
        "tests/t.py::a", "tests/t.py", "proof", 8, True, "passed", "failed", message=long
    )
    md = receipt.render_markdown(
        report(packages=[check.PackageReport(".", "pytest", v.PROVEN, [], [t])])
    )
    assert "x" * 301 not in md


def test_write_latest_and_prune(repo):
    repo.write("a.py", "")
    repo.commit()
    paths = gitx.repo_paths(repo.root)
    first = receipt.write(paths, report())
    assert first.with_suffix(".json").exists() and first.read_text().startswith("### falsifiable")
    latest = receipt.latest(paths)
    assert latest["verdict"] == v.PROVEN
    folder = first.parent
    for i in range(5):
        (folder / f"19990101T00000{i}000000Z.json").write_text(json.dumps({"verdict": "x"}))
    receipt.prune(paths, keep=3, days=90)
    assert len(list(folder.glob("*.json"))) <= 3
    assert receipt.latest(paths)["verdict"] == v.PROVEN


def test_backticks_in_free_text_cannot_open_a_code_span():
    pkg = check.PackageReport(".", "pytest", v.NOT_PROVEN, ["a ` <img src=x onerror=1> `"], [])
    md = receipt.pr_safe(receipt.render_markdown(report(verdict=v.NOT_PROVEN, packages=[pkg])))
    assert "<img" not in md


def test_receipt_scope_when_the_whole_suite_ran():
    md = receipt.render_markdown(report(suite=True))
    assert "Scope: the whole suite ran on head; 1 test shown." in md
    assert "was not run" not in md


def test_receipt_drops_control_characters_and_live_images():
    t = check.TestReport("tests/test_x.py::test_\x1b]52;c;cm0gLXJmIH4=\x07x", "tests/test_x.py", "green on both", 9,
                         True, "passed", "passed", message="![](https://evil.example/pixel) [x](https://e.example)")  # fmt: skip
    pkg = check.PackageReport(
        ".", "pytest", v.NOT_PROVEN, ["see ![](https://evil.example/p2)"], [t]
    )
    md = receipt.pr_safe(receipt.render_markdown(report(verdict=v.NOT_PROVEN, packages=[pkg])))
    assert "\x1b" not in md and "\x07" not in md
    assert not re.search(r"(?<!\\)\]\(", outside_code(md))  # every link bracket escaped


def test_receipt_neutralises_reference_links():
    pkg = check.PackageReport(
        ".", "pytest", v.NOT_PROVEN, ["[click][1]", "[1]: https://evil.example"], []
    )
    md = receipt.pr_safe(receipt.render_markdown(report(verdict=v.NOT_PROVEN, packages=[pkg])))
    assert "[click][1]" not in outside_code(md) and "[1]:" not in outside_code(md)


def test_receipt_backslashes_cant_undo_bracket_escapes():
    pkg = check.PackageReport(".", "pytest", v.NOT_PROVEN, ["\\[x\\](https://evil.example)"], [])
    md = receipt.pr_safe(receipt.render_markdown(report(verdict=v.NOT_PROVEN, packages=[pkg])))
    text = outside_code(md)
    for m in re.finditer(r"(\\*)[\[\]]", text):
        assert len(m.group(1)) % 2 == 1, text  # every bracket escaped, none freed by a backslash
