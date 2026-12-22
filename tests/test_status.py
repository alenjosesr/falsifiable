import json

import pytest

from falsifiable import cli, config, gitx, receipt, session, status
from falsifiable import verdicts as v


def rec(verdict, tests=(), reasons=(), error=None, source=1):
    return {"verdict": verdict, "duration": 1.0, "error": error,
            "files": {"source": source, "test": 1}, "base": {"commit": "a" * 40, "source": "session"},
            "head_commit": "b" * 40, "packages": [{"path": ".", "verdict": verdict,
            "reasons": list(reasons), "tests": list(tests)}], "caveats": [], "scope_line": "x"}  # fmt: skip


def t(name, cls):
    return {"id": f"tests/test_a.py::{name}", "file": "tests/test_a.py", "cls": cls, "row": 8,
            "changed": True, "head": "passed", "base": "failed", "message": ""}  # fmt: skip


@pytest.fixture
def paths(repo, monkeypatch):
    repo.write("a.py", "")
    repo.commit()
    monkeypatch.chdir(repo.root)
    return gitx.repo_paths(repo.root)


def test_status_with_no_receipts(paths):
    s = status.status(paths)
    assert s["last"] is None and s["recent"] == []
    assert s["month"] == {"proven": 0, "sourced": 0}
    assert s["mode"] == "nudge" and s["trusted"] is False


def test_status_summarises_the_latest_receipt(paths):
    receipt.write(paths, rec(v.NOT_PROVEN, [t("a", "green on both")]))
    receipt.write(paths, rec(v.COULDNT, error="the head run hit an environment error"))
    receipt.write(paths, rec(v.PROVEN, [t("a", "green on both"), t("b", "proof")]))
    s = status.status(paths)
    assert s["last"]["verdict"] == "proven" and s["last"]["tone"] == "good"
    assert s["last"]["summary"] == "1 of 2 touched tests fail without the change"
    assert s["recent"] == ["bad", "unsure", "good"]
    assert s["month"] == {"proven": 1, "sourced": 3}


def test_status_summary_falls_back_to_the_error_then_a_reason():
    assert status.summary(rec(v.COULDNT, error="time limit")) == "time limit"
    assert status.summary(rec(v.UNVERIFIED, reasons=["a skip marker was added"])) == (
        "a skip marker was added"
    )
    assert status.summary(rec(v.NOT_PROVEN, [t("a", "green on both")])) == "1 touched test"


def test_status_keeps_the_last_twelve(paths):
    for _ in range(14):
        receipt.write(paths, rec(v.PROVEN, [t("a", "proof")]))
    assert len(status.status(paths)["recent"]) == 12


def test_status_reads_the_named_session_mode_and_trust(paths):
    session.ensure_base(paths, "s1", None, config.Config(), "start")
    s1 = session.load(paths, "s1")
    s1.mode = "report"
    session.save(paths, s1)
    session.trust(paths.toplevel, "test")
    s = status.status(paths, sid="s1")
    assert s["mode"] == "report" and s["trusted"] is True
    assert status.status(paths, sid="other")["mode"] == "nudge"


def test_cli_status_json(paths, capsys):
    receipt.write(paths, rec(v.PROVEN, [t("b", "proof")]))
    assert cli.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["last"]["verdict"] == "proven"
    assert cli.main(["status"]) == 0
    assert "proven" in capsys.readouterr().out


def test_cli_mode_session_switches_only_that_session(paths):
    for sid in ("s1", "s2"):
        session.ensure_base(paths, sid, None, config.Config(), "start")
    assert cli.main(["mode", "off", "--session", "s1"]) == 0
    assert session.load(paths, "s1").mode == "off"
    assert session.load(paths, "s2").mode is None
    assert session.load(paths, "s1").switches[-1]["by"] == "shell"
    assert cli.main(["mode", "off", "--session", "missing"]) == 1


def test_cli_mode_from_the_band_is_recorded_as_the_person(paths):
    session.save(paths, session.Session("s1"))
    assert cli.main(["mode", "off", "--session", "s1", "--band"]) == 0
    assert session.load(paths, "s1").switches[-1]["by"] == "person"


def test_cli_trust_from_the_band_is_recorded_as_the_person(paths):
    assert cli.main(["trust", "--band"]) == 0
    trusted = json.loads(session._trust_file().read_text())
    assert trusted[str(paths.toplevel.resolve())]["how"] == "person"
    assert cli.main(["trust"]) == 0
    trusted = json.loads(session._trust_file().read_text())
    assert trusted[str(paths.toplevel.resolve())]["how"] == "shell"
