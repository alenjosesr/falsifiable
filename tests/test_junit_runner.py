from falsifiable import junit_runner

XML = """<?xml version="1.0"?>
<testsuites><testsuite name="s">
  <testcase classname="pkg.calc" name="adds" file="tests/calc_test.go"/>
  <testcase classname="pkg.calc" name="subtracts"><failure message="want 1 got 2">trace</failure></testcase>
  <testcase classname="pkg.calc" name="divides"><error message="panic"/></testcase>
  <testcase classname="pkg.calc" name="later"><skipped/></testcase>
  <testcase classname="pkg.calc" name="retried"><failure/></testcase>
  <testcase classname="pkg.calc" name="retried"/>
</testsuite></testsuites>
"""


def test_parse_reads_each_outcome(tmp_path):
    (tmp_path / "r.xml").write_text(XML)
    cases = junit_runner.parse(tmp_path / "r.xml")
    assert cases["pkg.calc::adds"].outcome == "passed"
    assert cases["pkg.calc::adds"].file == "tests/calc_test.go"
    sub = cases["pkg.calc::subtracts"]
    assert (sub.outcome, sub.kind, sub.message) == ("failed", "behaviour", "want 1 got 2")
    assert (cases["pkg.calc::divides"].outcome, cases["pkg.calc::divides"].kind) == (
        "failed",
        "error",
    )
    assert cases["pkg.calc::later"].outcome == "skipped"
    assert cases["pkg.calc::retried"].outcome == "failed"  # any failure of a repeated id wins


def test_parse_reads_a_folder_of_reports(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "a.xml").write_text(XML)
    (tmp_path / "out" / "b.xml").write_text(
        '<testsuite><testcase classname="x" name="y"/></testsuite>'
    )
    assert "x::y" in junit_runner.parse(tmp_path / "out")


def test_parse_refuses_entities(tmp_path):
    bomb = '<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "aaaa">]><testsuite>&a;</testsuite>'
    (tmp_path / "r.xml").write_text(bomb)
    assert junit_runner.parse(tmp_path / "r.xml") == {}


def test_parse_of_nothing_is_empty(tmp_path):
    assert junit_runner.parse(tmp_path / "missing.xml") == {}
    (tmp_path / "bad.xml").write_text("<testsuite><testcase")
    assert junit_runner.parse(tmp_path / "bad.xml") == {}


def test_parse_refuses_entities_in_utf16(tmp_path):
    xml = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE t [<!ENTITY a "x">]><testsuite/>'
    (tmp_path / "r.xml").write_bytes(b"\xff\xfe" + xml.encode("utf-16-le"))
    assert junit_runner.parse(tmp_path / "r.xml") == {}


def test_paths_inside_the_worktree_become_repository_paths(tmp_path):
    tree = tmp_path / "head-1"
    xml = (
        f'<testsuite><testcase classname="{tree}/test/sum.test.js" name="adds" '
        f'file="{tree}/test/sum.test.js"/></testsuite>'
    )
    (tmp_path / "r.xml").write_text(xml)
    cases = junit_runner.relative(junit_runner.parse(tmp_path / "r.xml"), tree)
    assert list(cases) == ["test/sum.test.js::adds"]
    assert cases["test/sum.test.js::adds"].file == "test/sum.test.js"
