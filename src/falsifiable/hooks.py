"""Claude Code hook adapter (7): JSON on stdin, JSON on stdout, always exit 0.

- ``session-start`` and ``prompt`` take the base snapshot; the first to run wins.
- ``prompt`` also reads ``/falsifiable ...`` typed by the person (8.1).
- ``stop`` runs the check and sends the agent back at most once per turn, never
  when the turn ended in a question, never on an uncertain base. It never uses
  ``additionalContext``, which would continue the turn.

Any crash lets the agent stop normally.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from falsifiable import __version__, config, gitx, receipt, session, snapshot
from falsifiable import verdicts as v

# Context blocks an IDE puts before the person's text (<ide_opened_file>, <ide_selection>).
LEADING_CONTEXT = re.compile(r"^\s*(?:<(ide_\w+)\b[^>]*>.*?</\1>\s*)+", re.S)
# Only a whole one-line command counts: the word and an optional flag, nothing else.
COMMAND = re.compile(
    r"^/(?:falsifiable:)?falsifiable(?:[ \t]+([a-z]+))?(?:[ \t]+(--project|--all))?[ \t]*$"
)
SESSION_MODES = {"off", "report", "nudge", "strict"}


def main(event: str, stdin=None, stdout=None) -> int:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    try:
        data = json.loads(stdin.read() or "{}")
        if not isinstance(data, dict):
            data = {}
    except (ValueError, OSError):
        data = {}
    try:
        out = HANDLERS.get(event, lambda d: None)(data)
    except Exception as e:  # noqa: BLE001 - a hook must never fail the session
        out = {"systemMessage": f"falsifiable: couldn't check ({type(e).__name__}: {e})"[:300]}
    if out:
        for key in ("systemMessage", "reason"):  # test names reach the terminal through these
            if isinstance(out.get(key), str):
                out[key] = receipt.CONTROL.sub("", out[key])
        stdout.write(json.dumps(out))
    return 0


def _repo(data: dict):
    try:
        paths = gitx.repo_paths(Path(data.get("cwd") or os.getcwd()))
    except gitx.NotARepo:
        return None
    if gitx.unsupported(paths, explicit_base=False):
        return None
    return paths


def _sid(data: dict) -> str:
    return str(data.get("session_id") or "default")


def _base(paths, data: dict, source: str) -> session.Session:
    cfg = config.load(paths.toplevel, paths.toplevel, commit="HEAD")
    return session.ensure_base(paths, _sid(data), data.get("transcript_path"), cfg, source)


# --- session start ------------------------------------------------------------------


def on_session_start(data: dict):
    paths = _repo(data)
    if paths is None:
        return None
    s = _base(paths, data, "start")
    session.register_repo(paths.toplevel)
    session.prune(paths)
    _spawn_prepare(paths, s.id)
    return None


def _spawn_prepare(paths, sid: str) -> None:
    """Build the base worktree in the background, in a new session, so the hook returns now."""
    # The child runs from falsifiable's own folder, never the repository's: with
    # ``-m``, Python imports from the working folder first, and the repository isn't
    # trusted yet.
    src = str(Path(__file__).resolve().parents[1])
    env = gitx.clean_env({"PYTHONPATH": src})
    try:
        subprocess.Popen(
            [sys.executable, "-m", "falsifiable", "prepare", "--session", sid,
             "--repo", str(paths.toplevel)],
            cwd=src, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
        )  # fmt: skip
    except OSError:
        pass


# --- prompt -------------------------------------------------------------------------


def on_prompt(data: dict):
    paths = _repo(data)
    if paths is None:
        return None
    s = _base(paths, data, "prompt")
    prompt = LEADING_CONTEXT.sub("", str(data.get("prompt") or ""), count=1).strip()
    m = COMMAND.match(prompt)
    if not m:
        return None
    return _block(_command(paths, s, [x for x in m.groups() if x]))


def _block(text: str) -> dict:
    return {
        "decision": "block",
        "reason": f"falsifiable: {text}",
        "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True},
    }


def _default_mode(paths, s) -> str:
    return config.load(paths.toplevel, paths.toplevel, commit=s.base_commit or "HEAD").mode


def _switch(paths, s, mode: str | None) -> None:
    s.mode = mode
    s.switches.append({"mode": mode or _default_mode(paths, s), "at": time.time(), "by": "person"})
    session.save(paths, s)


def _command(paths, s, args: list) -> str:
    default = _default_mode(paths, s)
    word = args[0] if args else ""
    if "--project" in args:
        from falsifiable.cli import set_project_mode

        mode = "nudge" if word in ("", "on") else word
        if mode not in SESSION_MODES:
            return f"unknown mode {word!r}"
        target = set_project_mode(paths.toplevel, mode)
        return f"default mode for this repository set to {mode} in {target.name} (new sessions)"
    if word == "":
        if (s.mode or default) == "off":
            _switch(paths, s, None)
            return f"back on ({default})"
        last = receipt.latest(paths)
        said = f"; last verdict: {last['verdict']}" if last else ""
        trusted = (
            "" if session.trusted(paths.toplevel) else "; not trusted yet, run /falsifiable trust"
        )
        return f"{s.mode or default} (project default: {default}){said}{trusted}"
    if word in SESSION_MODES:
        _switch(paths, s, word)
        return f"{word} for this session"
    if word == "on":
        _switch(paths, s, None)
        return f"on ({default})"
    if word == "trust":
        session.trust(paths.toplevel, "person")
        return (
            "trusted; tests in this repository now run with your permissions at the end of a turn"
        )
    if word == "board":
        from falsifiable import board

        path = board.write(paths, all_repos="--all" in args)
        board.open_file(path)
        return f"board written to {path}"
    return f"unknown option {word!r}; use off, report, nudge, on, trust or board"


# --- stop ---------------------------------------------------------------------------


def _ends_with_question(message) -> bool:
    lines = [line.strip() for line in str(message or "").splitlines() if line.strip()]
    return bool(lines) and lines[-1].endswith("?")


def _cache_key(paths, s, python_hint: str) -> str:
    tree = snapshot.take(paths, config.Config().snapshot_max_file_mb).tree
    parts = [tree, s.base_commit or "", json.dumps(s.declarations, sort_keys=True), __version__,
             python_hint, os.environ.get("VIRTUAL_ENV", "")]  # fmt: skip
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


# The Stop hook's timeout in hooks.json is 150 s; the check keeps 35 s of it for the
# snapshot, the receipt and Python's start, so the host never kills a check (7).
STOP_BUDGET = 115.0


def on_stop(data: dict):
    started = time.monotonic()
    if os.environ.get("FALSIFIABLE", "").lower() == "off":
        return None
    paths = _repo(data)
    if paths is None:
        return None
    sid = _sid(data)
    s = session.load(paths, sid) or session.Session(session.safe_id(sid))
    cfg = config.load(paths.toplevel, paths.toplevel, commit=s.base_commit or "HEAD")
    mode = s.mode or cfg.mode
    if mode == "off":
        return None
    if not session.trusted(paths.toplevel):
        return {"systemMessage": "falsifiable: not trusted, run /falsifiable trust"}
    key = _cache_key(paths, s, cfg.python)
    if key == s.last_key:
        return None
    from falsifiable import check

    deadline = started + min(cfg.timeout_seconds, STOP_BUDGET)
    report = check.run(paths.toplevel, session=s, deadline=deadline)
    receipt.write(paths, report)
    s = session.load(paths, sid) or s  # check may have recorded a fallback base
    # couldn't check may have been a time limit or a busy lock: try the same tree again
    s.last_key = key if report.verdict != v.COULDNT else ""
    nudging = set(v.NUDGE) | ({v.NO_TESTS} if cfg.nudge_on_no_tests else set())
    send_back = (
        report.verdict in nudging
        and mode in ("nudge", "strict")
        and not data.get("stop_hook_active")
        and not report.base.uncertain
        and not _ends_with_question(data.get("last_assistant_message"))
    )
    if send_back:
        s.nudges.append({"verdict": report.verdict, "at": time.time()})
        session.save(paths, s)
        return {"decision": "block", "reason": nudge_message(report)}
    session.save(paths, s)
    if report.verdict == v.SKIPPED:
        return None
    return {"systemMessage": f"falsifiable: {report.verdict} · {summary_line(report)}"[:300]}


# --- messages -----------------------------------------------------------------------


def _tests(report, *classes) -> list:
    return [t for p in report.packages for t in p.tests if t.cls in classes]


def _names(tests, limit: int = 3) -> str:
    names = [f"`{t.id.split('::')[-1][:80]}`" for t in tests[:limit]]
    more = f" and {len(tests) - limit} more" if len(tests) > limit else ""
    return ", ".join(names) + more


def _detail(tests) -> str:
    msg = next((t.message for t in tests if t.message), "")
    return f" ({msg[:160]})" if msg else ""


def _s(tests) -> str:
    """The verb ending for one test against several: "fails" or "fail"."""
    return "s" if len(tests) == 1 else ""


def nudge_message(report) -> str:
    verdict = report.verdict
    reasons = [r for p in report.packages for r in p.reasons]
    if verdict == v.NOT_PROVEN:
        green = _tests(report, "green on both")
        which = _names(green) or "the touched tests"
        return (
            f"falsifiable: not proven. {which} also pass{'es' if len(green) == 1 else ''} "
            "without your change, so they don't test the fix. Change the test so it fails on "
            "the old code, explain why no test can, or if this was a refactor, run "
            '`falsifiable declare refactor "<why>"`.'
        )
    if verdict == v.BREAKS:
        broken = _tests(report, "breaks tests")
        which = _names(broken) or "a test"
        return (
            f"falsifiable: breaks tests. {which} passed before your change and fail{_s(broken)} "
            f"after it{_detail(broken)}. Fix the code, or explain why the old expectation is wrong."
        )
    if verdict == v.FAILING:
        red = _tests(report, "tests failing")
        which = _names(red) or "a test you added or edited"
        why = _detail(red) or (f" ({reasons[0][:160]})" if reasons else "")
        return (
            f"falsifiable: tests failing. {which} fail{_s(red)} with your change{why}. "
            "Make it pass, or explain why it can't."
        )
    if verdict == v.UNVERIFIED:
        what = reasons[0] if reasons else "a test was weakened or hidden"
        return (
            f"falsifiable: unverified. {what[:200]}. Weakening or hiding tests doesn't finish a "
            "task: restore the test, or explain to the person why it has to change."
        )
    return (
        "falsifiable: no tests. You changed source but no test. Add a test that fails without "
        "your change, or explain why none can."
    )


def summary_line(report) -> str:
    proofs = len(_tests(report, "proof", "weak proof"))
    n = sum(len(p.tests) for p in report.packages)
    if report.error:
        return report.error[:160]
    if proofs:
        return f"{proofs} of {n} touched tests fail without the change"
    reason = next((r for p in report.packages for r in p.reasons), "")
    return reason[:160] or f"{n} touched tests"


HANDLERS = {"session-start": on_session_start, "prompt": on_prompt, "stop": on_stop}
