"""The board (9.1): one self-contained HTML page built from the receipts.

Inline CSS and SVG only: no scripts, no fonts or images from the network, no
server. Every test name and message is escaped. The page only reads receipts; it
decides nothing.
"""

from __future__ import annotations

import html
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from falsifiable import gitx, receipt, session
from falsifiable import verdicts as v

ASSETS = Path(__file__).parent / "assets"
LOGO = (ASSETS / "logo.svg").read_text()
PAGE = (ASSETS / "board.html").read_text()  # str.format template: CSS braces are doubled
DAY = 86400
GOOD = {v.PROVEN, v.PROVEN_WEAK, v.REFACTOR, v.TESTS_ONLY}
BAD = {v.NOT_PROVEN, v.BREAKS, v.FAILING, v.UNVERIFIED}
UNSURE = {v.COULDNT, v.NO_TESTS}


def _e(text) -> str:
    return html.escape(str(text if text is not None else ""), quote=True)


def tone(verdict: str) -> str:
    if verdict in GOOD:
        return "good"
    if verdict in BAD:
        return "bad"
    if verdict in UNSURE:
        return "unsure"
    return "quiet"


def _recent(rows: list, now: float, days: int = 30) -> list:
    return [r for r in rows if now - float(r.get("written") or 0) <= days * DAY]


def proof_rate(rows: list, now: float) -> tuple:
    """(proven, checks with source changes) over the last 30 days (9.1)."""
    sourced = [r for r in _recent(rows, now) if (r.get("files") or {}).get("source")]
    proven = [r for r in sourced if r.get("verdict") in (v.PROVEN, v.PROVEN_WEAK)]
    return len(proven), len(sourced)


def _times(rows: list) -> tuple:
    durations = sorted(float(r.get("duration") or 0) for r in rows if r.get("duration"))
    if not durations:
        return None, None
    p90 = durations[min(len(durations) - 1, int(round(0.9 * (len(durations) - 1))))]
    return statistics.median(durations), p90


def _when(ts, now: float) -> str:
    ago = now - float(ts or 0)
    if ago < 3600:
        return f"{max(1, int(ago // 60))} min ago"
    if ago < DAY:
        return f"{int(ago // 3600)} h ago"
    return datetime.fromtimestamp(float(ts or 0)).strftime("%d %b %H:%M")


def _strip(rows: list, now: float) -> str:
    """One mark per check over 30 days, coloured by verdict: the page's one bold element."""
    recent = sorted(_recent(rows, now), key=lambda r: float(r.get("written") or 0))[-60:]
    if not recent:
        return ""
    w, gap, h = 12, 5, 56
    marks = []
    for i, r in enumerate(recent):
        t = tone(r.get("verdict", ""))
        tall = {"good": h, "bad": h, "unsure": h * 0.6, "quiet": h * 0.35}[t]
        marks.append(
            f'<rect class="m-{t}" x="{i * (w + gap)}" y="{h - tall:.0f}" width="{w}" '
            f'height="{tall:.0f}" rx="3"><title>{_e(r.get("verdict"))}, '
            f"{_e(_when(r.get('written'), now))}</title></rect>"
        )
    width = len(recent) * (w + gap) - gap
    return (
        f'<figure class="trace"><svg class="strip" viewBox="0 0 {width} {h}" '
        f'preserveAspectRatio="none" role="img" aria-label="The last {len(recent)} checks, '
        f'oldest first">{"".join(marks)}</svg><figcaption><span class="k-good">proven</span>'
        '<span class="k-bad">proves nothing, breaks or weakens tests</span>'
        '<span class="k-unsure">no tests or couldn\'t check</span>'
        f"<span>last {len(recent)} checks, oldest first</span></figcaption></figure>"
    )


def _tests_table(r: dict) -> str:
    rows = []
    for p in r.get("packages") or []:
        for t in p.get("tests") or []:
            rows.append(
                f'<tr><td class="id">{_e(t.get("id"))}</td>'
                f'<td class="s-{_e(t.get("base") or "none")}">{_e(t.get("base") or "not run")}</td>'
                f'<td class="s-{_e(t.get("head") or "none")}">{_e(t.get("head") or "not run")}</td>'
                f'<td>{_e(t.get("cls"))}</td><td class="msg">{_e(t.get("message"))}</td></tr>'
            )
    if not rows:
        return ""
    return (
        '<table class="tests"><thead><tr><th>Test</th><th>Before</th><th>After</th>'
        "<th>Class</th><th>Why</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )


def _check_row(r: dict, now: float, show_repo: bool) -> str:
    verdict = r.get("verdict", "")
    n = sum(len(p.get("tests") or []) for p in r.get("packages") or [])
    base = (r.get("base") or {}).get("commit") or ""
    repo = f'<span class="repo">{_e(r.get("_repo"))}</span>' if show_repo else ""
    looks = [x for p in r.get("packages") or [] for x in p.get("reasons") or []]
    looks += r.get("caveats") or []
    look = "".join(f"<li>{_e(x)}</li>" for x in dict.fromkeys(looks))
    return (
        f'<details class="check"><summary>'
        f'<span class="pill p-{tone(verdict)}">{_e(verdict)}</span>{repo}'
        f'<span class="when">{_e(_when(r.get("written"), now))}</span>'
        f'<span class="n">{n} test{"s" if n != 1 else ""}</span>'
        f'<span class="base">base {_e(base[:7])}</span>'
        f'<span class="dur">{float(r.get("duration") or 0):.1f}s</span></summary>'
        f'<div class="body">{_tests_table(r)}'
        + (
            f'<p class="look-h">A person should look:</p><ul class="look">{look}</ul>'
            if look
            else ""
        )
        + f'<pre class="receipt">{_e(receipt.render_markdown(r))}</pre></div></details>'
    )


def _nothing(rows: list, show_repo: bool) -> str:
    seen, items = set(), []
    for r in sorted(rows, key=lambda r: float(r.get("written") or 0), reverse=True):
        for p in r.get("packages") or []:
            for t in p.get("tests") or []:
                key = (r.get("_repo"), t.get("id"))
                if t.get("cls") == "green on both" and key not in seen:
                    seen.add(key)
                    where = f' <span class="repo">{_e(r.get("_repo"))}</span>' if show_repo else ""
                    items.append(f"<li><code>{_e(t.get('id'))}</code>{where}</li>")
    if not items:
        return '<p class="quiet">None. Every touched test failed on the code before its change.</p>'
    return f'<ul class="nothing">{"".join(items[:40])}</ul>'


def render(receipts: list, repo_name: str, now: float, show_repo: bool = False) -> str:
    rows = sorted(receipts, key=lambda r: float(r.get("written") or 0), reverse=True)
    proven, sourced = proof_rate(rows, now)
    median, p90 = _times(_recent(rows, now))
    recent = _recent(rows, now)
    if sourced:
        headline = f"{proven} of {sourced} changes this month were proven by their tests."
    elif rows:
        headline = "No source changes checked this month."
    else:
        headline = "No checks yet."
    facts = [f"{len(recent)} check{'s' if len(recent) != 1 else ''} in 30 days"]
    if median is not None:
        facts.append(f"median {median:.1f}s, 90th percentile {p90:.1f}s")
    if sourced:
        facts.append(f"proof rate {round(100 * proven / sourced)}%")
    if rows:
        checks = "".join(_check_row(r, now, show_repo) for r in rows[:20])
        latest = f'<div class="checks">{checks}</div>'
    else:
        latest = (
            '<p class="quiet">Run <code>falsifiable check</code> in this repository, or finish a '
            "turn with the plugin on, and the checks show up here.</p>"
        )
    return PAGE.format(
        title=_e(f"falsifiable: {repo_name}"),
        logo=LOGO,
        repo=_e(repo_name),
        headline=_e(headline),
        facts="".join(f"<li>{_e(f)}</li>" for f in facts),
        strip=_strip(rows, now),
        latest=latest,
        nothing=_nothing(rows, show_repo),
        made=_e(datetime.fromtimestamp(now).strftime("%d %b %Y %H:%M")),
    )


def _receipts_of(paths, name: str) -> list:
    rows = receipt.all_receipts(paths)
    for r in rows:
        r["_repo"] = name
    return rows


def write(paths, all_repos: bool = False) -> Path:
    rows = _receipts_of(paths, paths.toplevel.name)
    if all_repos:
        for root in session.repos():
            if Path(root).resolve() == paths.toplevel:
                continue
            try:
                rows += _receipts_of(gitx.repo_paths(Path(root)), Path(root).name)
            except (gitx.NotARepo, OSError):
                continue
    name = "all repositories" if all_repos else paths.toplevel.name
    out = Path(paths.git_dir) / "falsifiable" / "board.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(rows, name, time.time(), show_repo=all_repos))
    return out


def open_file(path: Path) -> None:
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    try:
        subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)  # fmt: skip
    except OSError:
        pass


def main(all_repos: bool = False, open_it: bool = True) -> int:
    path = write(gitx.repo_paths(Path(os.getcwd())), all_repos)
    print(f"falsifiable: board written to {path}")
    if open_it:
        open_file(path)
    return 0
