"""The `falsifiable` command."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from falsifiable import __version__, gitx, receipt, session
from falsifiable import verdicts as v

MODES = ("off", "report", "nudge", "strict", "on")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="falsifiable",
        description="Proves that the tests an AI agent wrote fail without its change.",
    )
    p.add_argument("--version", action="version", version=f"falsifiable {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="command")

    c = sub.add_parser("check", help="check the change against its base")
    c.add_argument("--base", metavar="REF", help="the code before the change (default: merge base)")
    c.add_argument("--strict", action="store_true", help="exit 1 on a verdict that sends back")
    c.add_argument("--install-base", action="store_true", help="install the base's own deps")
    c.add_argument("--base-python", metavar="PATH", help="an interpreter with the base's deps")
    c.add_argument("--json", action="store_true", help="print the report as JSON")
    c.add_argument("--full", action="store_true", help="also run the rest of the suite on head")

    r = sub.add_parser("receipt", help="print the latest receipt")
    r.add_argument("--last", action="store_true", help="the latest receipt (the default)")
    r.add_argument("--pr", action="store_true", help="safe to paste into a pull request")

    b = sub.add_parser("board", help="open the local board of recent checks")
    b.add_argument("--all", action="store_true", help="every repository on this machine")
    b.add_argument("--no-open", action="store_true", help="write the file, don't open it")

    sub.add_parser("stats", help="verdict counts for this repository")

    st = sub.add_parser("status", help="the last verdict, this month's proof rate and the mode")
    st.add_argument("--json", action="store_true", help="print JSON")
    st.add_argument("--session", help="read this session's mode")

    m = sub.add_parser("mode", help="show or switch the mode")
    m.add_argument("mode", nargs="?", choices=MODES)
    m.add_argument("--project", action="store_true", help="change the repository's default")
    m.add_argument("--session", help="switch this session rather than the newest one")
    # Passed only by the band's buttons, so it isn't listed in the help.
    m.add_argument("--band", action="store_true", help=argparse.SUPPRESS)

    d = sub.add_parser("declare", help="declare the change a refactor")
    d.add_argument("what", choices=["refactor"])
    d.add_argument("reason")

    tr = sub.add_parser("trust", help="allow falsifiable to run tests in this repository")
    tr.add_argument("--band", action="store_true", help=argparse.SUPPRESS)

    h = sub.add_parser("hook", help=argparse.SUPPRESS)
    h.add_argument("event", choices=["session-start", "prompt", "stop", "session-end"])
    pr = sub.add_parser("prepare", help=argparse.SUPPRESS)
    pr.add_argument("--session", required=True)
    pr.add_argument("--repo", required=True)
    return p


def main(argv: list | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return COMMANDS[args.cmd](args)
    except gitx.NotARepo:
        print("falsifiable: not inside a git repository", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


def _paths():
    return gitx.repo_paths(Path.cwd())


def cmd_check(args) -> int:
    from falsifiable import check

    report = check.run(Path.cwd(), base_ref=args.base, install_base=args.install_base,
                       base_python=args.base_python, full=args.full)  # fmt: skip
    try:
        receipt.write(_paths(), report)
    except (gitx.NotARepo, OSError):
        pass
    if args.json:
        print(json.dumps(report.to_json(), indent=1, default=str))
    else:
        sys.stdout.write(receipt.render_markdown(report))
    return 1 if args.strict and report.verdict in v.NUDGE else 0


def cmd_receipt(args) -> int:
    last = receipt.latest(_paths())
    if last is None:
        print("falsifiable: no receipts yet; run `falsifiable check`", file=sys.stderr)
        return 1
    md = receipt.render_markdown(last)
    sys.stdout.write(receipt.pr_safe(md) if args.pr else md)
    return 0


def cmd_board(args) -> int:
    from falsifiable import board

    return board.main(all_repos=args.all, open_it=not args.no_open)


def cmd_stats(args) -> int:
    from falsifiable import stats

    sys.stdout.write(stats.render(_paths()))
    return 0


def cmd_status(args) -> int:
    from falsifiable import status

    s = status.status(_paths(), sid=args.session)
    sys.stdout.write(json.dumps(s) + "\n" if args.json else status.render(s))
    return 0


def newest_session(paths) -> session.Session | None:
    """The session that touched its file last: the one the agent's shell belongs to."""
    files = sorted(session.folder(paths).glob("session-*.json"), key=lambda p: p.stat().st_mtime)
    for f in reversed(files):
        s = session.load(paths, f.stem.removeprefix("session-"))
        if s is not None:
            return s
    return None


def cmd_mode(args) -> int:
    from falsifiable import config

    paths = _paths()
    if args.project:
        mode = "nudge" if args.mode in (None, "on") else args.mode
        target = set_project_mode(paths.toplevel, mode)
        print(f"falsifiable: default mode for this repository is {mode} ({target.name})")
        return 0
    default = config.load(paths.toplevel, paths.toplevel).mode
    if args.session:
        s = session.load(paths, session.safe_id(args.session))
    else:
        s = newest_session(paths)
    if args.mode is None:
        current = (s and s.mode) or default
        print(f"falsifiable: {current} (project default: {default})")
        return 0
    if s is None:
        print("falsifiable: no agent session in this repository; use --project", file=sys.stderr)
        return 1
    s.mode = None if args.mode == "on" else args.mode
    by = "person" if args.band else "shell"
    s.switches.append({"mode": s.mode or default, "at": time.time(), "by": by})
    session.save(paths, s)
    note = "" if args.band else " (recorded as from the shell)"
    print(f"falsifiable: {s.mode or default} for this session{note}")
    return 0


TABLE = re.compile(r"^\[tool\.falsifiable\]\s*$", re.M)


def set_project_mode(root: Path, mode: str) -> Path:
    """Write ``mode`` into the repository's config, so the change shows up in review."""
    own, py = root / "falsifiable.toml", root / "pyproject.toml"
    line = f'mode = "{mode}"'
    if own.exists() or not py.exists():
        text = own.read_text() if own.exists() else ""
        text, n = re.subn(r"^mode\s*=.*$", line, text, count=1, flags=re.M)
        own.write_text(text if n else f"{line}\n{text}")
        return own
    text = py.read_text()
    m = TABLE.search(text)
    if not m:
        py.write_text(text.rstrip("\n") + f"\n\n[tool.falsifiable]\n{line}\n")
        return py
    start = m.end()
    nxt = re.search(r"^\[", text[start:], re.M)
    end = start + nxt.start() if nxt else len(text)
    body, n = re.subn(r"^mode\s*=.*$", line, text[start:end], count=1, flags=re.M)
    if not n:
        body = f"\n{line}" + body
    py.write_text(text[:start] + body + text[end:])
    return py


def cmd_declare(args) -> int:
    paths = _paths()
    s = newest_session(paths)
    if s is None:
        print("falsifiable: no agent session in this repository to declare into", file=sys.stderr)
        return 1
    after = bool(s.nudges) and s.nudges[-1].get("verdict") == v.NOT_PROVEN
    s.declarations.append({"kind": "refactor", "reason": args.reason[:500], "at": time.time(),
                           "by": "shell", "after_nudge": after})  # fmt: skip
    session.save(paths, s)
    print(f'falsifiable: refactor declared: "{args.reason[:500]}"')
    return 0


def cmd_trust(args) -> int:
    paths = _paths()
    session.trust(paths.toplevel, "person" if args.band else "shell")
    print(f"falsifiable: trusted {paths.toplevel}; its tests will run with your permissions")
    return 0


def cmd_hook(args) -> int:
    from falsifiable import hooks

    return hooks.main(args.event)


def cmd_prepare(args) -> int:
    """Build the session's base worktree ahead of the first check (run detached)."""
    from falsifiable import worktrees

    paths = gitx.repo_paths(Path(args.repo))
    s = session.load(paths, args.session)
    if s is None or not s.base_commit:
        return 1
    with worktrees.lock(paths, "check", 60):
        worktrees.acquire(paths, s.base_commit, "base")
    return 0


COMMANDS = {
    "check": cmd_check, "receipt": cmd_receipt, "board": cmd_board, "stats": cmd_stats,
    "status": cmd_status, "mode": cmd_mode, "declare": cmd_declare, "trust": cmd_trust,
    "hook": cmd_hook, "prepare": cmd_prepare,
}  # fmt: skip
