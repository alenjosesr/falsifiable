"""Receipts (9): one Markdown and one JSON file per check, inside the git folder.

Test names and messages come from the code under test, so every one of them is
shown as a code span with backticks, pipes and newlines removed, and cut at 300
characters. ``pr_safe`` then neutralises mentions and any HTML outside code spans,
for pasting into a pull request.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from falsifiable import verdicts as v

MAX_MESSAGE = 300
KEEP = 1000
DAYS = 90
STATE = {"passed": "green", "failed": "red", "skipped": "skipped", "xfailed": "xfailed",
         "xpassed": "xpassed", None: "not run"}  # fmt: skip
WHY = {
    v.PROVEN: "a touched test fails without the change and passes with it",
    v.PROVEN_WEAK: "a touched test fails without the change, for a weak reason (missing code or "
    "a snapshot)",
    v.NOT_PROVEN: "the touched tests pass with and without the change, so they prove nothing",
    v.BREAKS: "a test that passed before the change fails after it",
    v.FAILING: "a test the change added or edited fails",
    v.UNVERIFIED: "the change weakens or hides tests",
    v.COULDNT: "the check couldn't decide; nothing is claimed",
    v.NO_TESTS: "source changed and no test was touched",
    v.TESTS_ONLY: "only tests changed, and they pass",
    v.REFACTOR: "a declared refactor kept every touched test green",
    v.SKIPPED: "nothing to prove: no source and no tests changed",
}


# Control characters from the code under test could drive a terminal (OSC 52 writes the
# clipboard), so they never reach a receipt.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _cut(text) -> str:
    text = CONTROL.sub("", str(text or ""))
    text = re.sub(r"\s+", " ", text).replace("|", "/").replace("`", "'")
    return text if len(text) <= MAX_MESSAGE else text[: MAX_MESSAGE - 1] + "…"


def _code(text) -> str:
    text = _cut(text)
    return f"`{text}`" if text else ""


def _cell(state: str | None, message: str, failed: bool) -> str:
    word = STATE.get(state, state or "not run")
    if failed and message:
        return f"{word}: {_cut(message)}"
    return word


def _clock(ts) -> str:
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%H:%M")
    except (TypeError, ValueError, OSError):
        return "?"


def _switch_lines(switches: list) -> list:
    out = []
    for i, sw in enumerate(switches or []):
        if sw.get("mode") != "off":
            continue
        end = next((s for s in switches[i + 1 :] if s.get("mode") != "off"), None)
        by = "from the shell" if sw.get("by") == "shell" else f"by the {sw.get('by', 'person')}"
        until = f"to {_clock(end.get('at'))}" if end else "until now"
        out.append(f"falsifiable was off from {_clock(sw.get('at'))} {until} ({by}).")
    return out


def render_markdown(report) -> str:
    r = report if isinstance(report, dict) else report.to_json()
    lines = [f"### falsifiable: {r['verdict']}", ""]
    why = WHY.get(r["verdict"])
    if why:
        lines += [f"_{why}._", ""]
    tests = [(p, t) for p in r.get("packages", []) for t in p.get("tests", [])]
    many = len(r.get("packages", [])) > 1
    if tests:
        lines += ["| Test | Before the change | After |", "|---|---|---|"]
        for _pkg, t in tests:
            before = _cell(t.get("base"), t.get("message"), t.get("base") == "failed")
            after = _cell(t.get("head"), t.get("message"), t.get("head") == "failed")
            if t.get("base") is None and t.get("cls") != "proof":
                before = "not run (only tests changed)" if t.get("head") else before
            lines.append(f"| {_code(t['id'])} | {before} | {after} |")
        lines.append("")
    if many:
        for p in r["packages"]:
            lines.append(f"- package {_code(p['path'])}: **{p['verdict']}**")
        lines.append("")
    count = lambda cls: sum(1 for _p, t in tests if t.get("cls") == cls)  # noqa: E731
    flaky = sum(1 for _p, t in tests if t.get("flaky"))
    base = r.get("base") or {}
    b7, h7 = (base.get("commit") or "?")[:7], (r.get("head_commit") or "?")[:7]
    lines.append(
        f"{count('proof')} behaviour proof, {count('weak proof')} weak, "
        f"{count('breaks tests')} broken, {flaky} flaky. Base {b7}, head {h7} (working tree)."
    )
    n, plural = len(tests), "s" if len(tests) != 1 else ""
    if r.get("suite"):
        lines.append(f"Scope: the whole suite ran on head; {n} test{plural} shown.")
    else:
        lines.append(
            f"Scope: the {n} touched test{plural} only; the rest of the suite was not run."
        )
    extra = r.get("base_extra_files") or 0
    source = {"session": "the snapshot at session start", "ref": "the --base ref",
              "merge-base": "the merge base with the default branch",
              "HEAD": "HEAD"}.get(base.get("source"), "unknown")  # fmt: skip
    plus = f", plus {extra} uncommitted file{'s' if extra != 1 else ''}" if extra else ""
    lines.append(f"Base: {source} ({b7}){plus}.")
    lines.append(r.get("scope_line") or "")
    decl = r.get("declaration")
    if decl:
        by = "from the shell" if decl.get("by") == "shell" else f"by the {decl.get('by', 'agent')}"
        when = ", after a nudge" if decl.get("after_nudge") else ""
        lines.append(f'Declared refactor ({by}{when}): "{_cut(decl.get("reason"))}"')
    lines += _switch_lines(r.get("switches"))
    look = []
    for p in r.get("packages", []):
        look += [_cut(x) for x in p.get("reasons", [])]
    look += [_cut(x) for x in r.get("caveats", [])]
    if r.get("error"):
        look.insert(0, f"error: {_cut(r['error'])}")
    if look:
        lines += ["", "A person should look:"] + [f"- {x}" for x in dict.fromkeys(look)]
    if base.get("commit"):
        lines += ["", f"Repeat locally: `falsifiable check --base {base['commit'][:12]}`"]
    return "\n".join(lines).rstrip() + "\n"


def pr_safe(md: str) -> str:
    """Neutralise @mentions everywhere, and HTML, images and links outside code spans."""
    parts = re.split(r"(`[^`\n]*`)", md)
    out = []
    for i, part in enumerate(parts):
        if i % 2 == 0:
            part = part.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            # backslashes first, so one in the text can't cancel the bracket escapes
            part = part.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
        out.append(part.replace("@", "@\u200b"))
    return "".join(out)


def folder(paths) -> Path:
    d = Path(paths.git_dir) / "falsifiable" / "receipts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write(paths, report) -> Path:
    """Write the receipt as Markdown and JSON; returns the Markdown path."""
    d = folder(paths)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    data = report if isinstance(report, dict) else report.to_json()
    data = {**data, "written": time.time()}
    md = d / f"{stamp}.md"
    (d / f"{stamp}.json").write_text(json.dumps(data, indent=1, default=str))
    md.write_text(render_markdown(data))
    prune(paths)
    return md


def prune(paths, keep: int = KEEP, days: int = DAYS) -> None:
    d = folder(paths)
    receipts = sorted(d.glob("*.json"), reverse=True)
    cutoff = time.time() - days * 86400
    for i, path in enumerate(receipts):
        if i >= keep or path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)
            path.with_suffix(".md").unlink(missing_ok=True)


def latest(paths) -> dict | None:
    for path in sorted(folder(paths).glob("*.json"), reverse=True):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            continue
    return None


def all_receipts(paths) -> list:
    out = []
    for path in sorted(folder(paths).glob("*.json")):
        try:
            out.append(json.loads(path.read_text()))
        except (OSError, ValueError):
            continue
    return out
