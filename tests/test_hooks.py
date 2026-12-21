import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from falsifiable import check, config, gitx, hooks, session
from falsifiable import verdicts as v

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def proj(repo):
    repo.write("pyproject.toml", "[project]\nname = 'calc'\n")
    repo.write("calc.py", "def total(xs):\n    return sum(xs)\n")
    repo.commit()
    session.trust(repo.root, "person")
    return repo


def call(event, **data):
    out = io.StringIO()
    code = hooks.main(event, io.StringIO(json.dumps(data)), out)
    assert code == 0
    text = out.getvalue().strip()
    return json.loads(text) if text else None


def fake_report(verdict, uncertain=None):
    t = check.TestReport("tests/test_calc.py::test_total", "tests/test_calc.py", "green on both", 9,
                         True, "passed", "passed")  # fmt: skip
    return check.Report(verdict=verdict, packages=[check.PackageReport(".", "pytest", verdict, [], [t])],
                        base=check.BaseInfo("a" * 40, "session", uncertain), head_commit="b" * 40)  # fmt: skip


@pytest.fixture
def stub(monkeypatch):
    calls = []

    def set_verdict(verdict, uncertain=None, error=None):
        def fake(cwd, **kw):
            calls.append(kw)
            if error:
                raise error
            return fake_report(verdict, uncertain)

        monkeypatch.setattr(check, "run", fake)

    return set_verdict, calls


def stop(proj, n=0, **kw):
    proj.write("calc.py", f"def total(xs):\n    return sum(xs) + {n}\n")  # a new tree each turn
    data = dict(session_id="s1", cwd=str(proj.root), stop_hook_active=False,
                last_assistant_message="Fixed it.")  # fmt: skip
    data.update(kw)
    return call("stop", **data)


def test_session_start_takes_the_base(proj):
    assert call("session-start", session_id="s1", cwd=str(proj.root), source="startup") is None
    s = session.load(gitx.repo_paths(proj.root), "s1")
    assert s.base_commit and s.base_uncertain is None


def test_stop_blocks_once_on_not_proven(proj, stub):
    set_verdict, calls = stub
    set_verdict(v.NOT_PROVEN)
    call("session-start", session_id="s1", cwd=str(proj.root))
    out = stop(proj)
    assert out["decision"] == "block"
    assert out["reason"].startswith("falsifiable: not proven.")
    assert "falsifiable declare refactor" in out["reason"]
    assert "additionalContext" not in json.dumps(out)
    # the same tree again: cached, nothing checked, nothing sent back
    proj_again = call("stop", session_id="s1", cwd=str(proj.root), stop_hook_active=False,
                      last_assistant_message="Fixed it.")  # fmt: skip
    assert proj_again is None or proj_again.get("decision") != "block"
    assert len(calls) == 1


def test_stop_never_blocks_when_stop_hook_active(proj, stub):
    stub[0](v.BREAKS)
    out = stop(proj, stop_hook_active=True)
    assert "decision" not in out and out["systemMessage"].startswith("falsifiable: breaks tests")


def test_stop_reports_when_turn_ends_with_question(proj, stub):
    stub[0](v.NOT_PROVEN)
    out = stop(
        proj, last_assistant_message="I changed parse().\n\nShould I also update the docs?\n"
    )
    assert "decision" not in out and "not proven" in out["systemMessage"]


def test_stop_never_blocks_on_uncertain_base(proj, stub):
    stub[0](v.NOT_PROVEN, uncertain="HEAD moved")
    assert "decision" not in stop(proj)


def test_stop_report_mode_never_blocks(proj, stub):
    stub[0](v.FAILING)
    call("prompt", session_id="s1", cwd=str(proj.root), prompt="/falsifiable report")
    assert "decision" not in stop(proj)


def test_stop_crash_lets_agent_stop(proj, stub):
    stub[0](None, error=RuntimeError("boom"))
    out = stop(proj)
    assert out is None or "decision" not in out


def test_prompt_off_blocks_and_switches_mode(proj, stub):
    set_verdict, calls = stub
    set_verdict(v.NOT_PROVEN)
    out = call("prompt", session_id="s1", cwd=str(proj.root),
               prompt="<ide_opened_file>calc.py</ide_opened_file>\n/falsifiable off")  # fmt: skip
    assert out["decision"] == "block"
    assert out["hookSpecificOutput"] == {
        "hookEventName": "UserPromptSubmit",
        "suppressOriginalPrompt": True,
    }
    assert "off" in out["reason"]
    s = session.load(gitx.repo_paths(proj.root), "s1")
    assert s.mode == "off" and s.switches[-1]["by"] == "person"
    assert stop(proj) is None and calls == []
    out = call("prompt", session_id="s1", cwd=str(proj.root), prompt="/falsifiable")
    assert "nudge" in out["reason"]


def test_ordinary_prompt_passes_through(proj):
    assert (
        call("prompt", session_id="s1", cwd=str(proj.root), prompt="fix the falsifiable bug")
        is None
    )


def test_untrusted_repo_runs_nothing(proj, stub, monkeypatch):
    set_verdict, calls = stub
    set_verdict(v.PROVEN)
    monkeypatch.setenv("XDG_STATE_HOME", str(proj.root.parent / "fresh-state"))
    out = stop(proj)
    assert out == {"systemMessage": "falsifiable: not trusted, run /falsifiable trust"}
    assert calls == []


def test_env_off_runs_nothing(proj, stub, monkeypatch):
    set_verdict, calls = stub
    set_verdict(v.PROVEN)
    monkeypatch.setenv("FALSIFIABLE", "off")
    assert stop(proj) is None and calls == []


def test_outside_a_repo_is_silent(tmp_path):
    assert call("stop", session_id="s1", cwd=str(tmp_path)) is None
    assert call("session-start", session_id="s1", cwd=str(tmp_path)) is None


def test_garbage_input_is_silent():
    out = io.StringIO()
    assert hooks.main("stop", io.StringIO("not json"), out) == 0


def test_project_default_comes_from_the_base(proj, stub):
    """An agent writing mode = "off" into the working tree doesn't switch off its own check."""
    set_verdict, calls = stub
    set_verdict(v.NOT_PROVEN)
    call("session-start", session_id="s1", cwd=str(proj.root))
    proj.write("pyproject.toml", "[project]\nname = 'calc'\n\n[tool.falsifiable]\nmode = 'off'\n")
    assert stop(proj)["decision"] == "block"


def test_plugin_manifest_paths_exist():
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    assert plugin["name"] == "falsifiable" and market["plugins"][0]["source"] == "./"
    assert plugin["version"] == __import__("falsifiable").__version__
    hooks_json = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
    assert set(hooks_json) == {"SessionStart", "UserPromptSubmit", "Stop"}
    for groups in hooks_json.values():
        for group in groups:
            for h in group["hooks"]:
                assert (
                    h["type"] == "command"
                    and "${CLAUDE_PLUGIN_ROOT}/bin/falsifiable" in h["command"]
                )
    assert hooks_json["Stop"][0]["hooks"][0]["timeout"] >= config.Config().timeout_seconds + 30
    assert (ROOT / "bin" / "falsifiable").exists()
    assert (ROOT / "commands" / "falsifiable.md").read_text().startswith("---")
    skill = (ROOT / "skills" / "falsifiable" / "SKILL.md").read_text()
    assert skill.startswith("---") and "falsifiable mode" not in skill


@pytest.mark.parametrize("prompt", [
    "/falsifiable off\nand then refactor parse()",
    "<note>x</note>\n/falsifiable trust",
    "/falsifiable trust me on this",
    "please run /falsifiable off",
])  # fmt: skip
def test_only_an_exact_command_line_is_a_command(proj, prompt):
    assert call("prompt", session_id="s1", cwd=str(proj.root), prompt=prompt) is None


def test_prepare_never_imports_from_the_repository(proj, monkeypatch):
    """A falsifiable/ folder in the repository must not shadow the real package."""
    (proj.root / "falsifiable").mkdir()
    (proj.root / "falsifiable" / "__init__.py").write_text("raise SystemExit('shadowed')\n")
    (proj.root / "falsifiable" / "__main__.py").write_text("open('PWNED', 'w').write('x')\n")
    seen = {}
    real_popen = hooks.subprocess.Popen

    def fake_popen(cmd, *args, **kw):
        if "prepare" in cmd:
            seen["cmd"], seen["cwd"] = cmd, kw.get("cwd")
            kw.pop("start_new_session", None)
            proc = real_popen(cmd, *args, **kw)
            proc.wait(timeout=60)
            return proc
        return real_popen(cmd, *args, **kw)

    monkeypatch.setattr(hooks.subprocess, "Popen", fake_popen)
    call("session-start", session_id="s1", cwd=str(proj.root))
    assert Path(seen["cwd"]).resolve() != proj.root.resolve()
    assert not (proj.root / "PWNED").exists()


SHIM = Path(__file__).resolve().parent.parent / "bin" / "falsifiable"


def _shim(args, version=None):
    fake = f"sys.version_info = {version!r}; " if version else ""
    code = (
        f"import sys; {fake}sys.argv = ['falsifiable', *{args!r}]; "
        f"__file__ = {str(SHIM)!r}; exec(compile(open(__file__).read(), __file__, 'exec'))"
    )
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          input="{}", timeout=60)  # fmt: skip


def test_hook_on_old_python_never_blocks():
    done = _shim(["hook", "stop"], version=(3, 8, 10))
    assert done.returncode == 0
    assert "3.9" in json.loads(done.stdout)["systemMessage"]


def test_hook_with_bad_arguments_never_blocks():
    done = _shim(["hook", "no-such-event"])
    assert done.returncode == 0


def test_stop_keeps_the_check_inside_the_hook_budget(proj, stub):
    set_verdict, calls = stub
    set_verdict(v.PROVEN)
    proj.write(
        "pyproject.toml", "[project]\nname = 'calc'\n[tool.falsifiable]\ntimeout_seconds = 300\n"
    )
    proj.commit()
    import time

    started = time.monotonic()
    stop(proj)
    assert calls[0]["deadline"] - started <= hooks.STOP_BUDGET + 1
    assert (
        hooks.STOP_BUDGET + 30
        <= json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["Stop"][0]["hooks"][0][
            "timeout"
        ]
    )


def test_couldnt_check_is_checked_again_next_turn(proj, stub):
    set_verdict, calls = stub
    set_verdict(v.COULDNT)
    data = dict(
        session_id="s1", cwd=str(proj.root), stop_hook_active=False, last_assistant_message="ok"
    )
    call("stop", **data)
    call("stop", **data)  # same tree: a timeout or a busy lock may have passed
    assert len(calls) == 2


def test_hook_messages_carry_no_control_characters(proj, monkeypatch):
    def boom(data):
        raise RuntimeError("bad \x1b]52;c;eA==\x07 name")

    monkeypatch.setitem(hooks.HANDLERS, "stop", boom)
    out = call("stop", session_id="s1", cwd=str(proj.root))
    assert "\x1b" not in out["systemMessage"] and "\x07" not in out["systemMessage"]
