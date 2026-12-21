"""Render a saved pty screen (drive.py JSON) to a PNG inside a terminal-window frame.

usage: python3 -I render.py FRAME.json OUT.png [--from N] [--to N] [--title T]

--from/--to keep one contiguous run of rows; nothing else is changed. Needs Google Chrome.
"""

import argparse
import html
import json
import os
import subprocess
import tempfile

ap = argparse.ArgumentParser()
ap.add_argument("frame")
ap.add_argument("out")
ap.add_argument("--from", dest="start", type=int, default=0)
ap.add_argument("--to", dest="stop", type=int, default=None)
ap.add_argument("--title", default="~/invoice  claude")
a = ap.parse_args()

BASIC = {
    "black": "#1c1f1d",
    "red": "#ff7a6b",
    "green": "#b6ff4a",
    "brown": "#ffb547",
    "yellow": "#ffb547",
    "blue": "#7aa7ff",
    "magenta": "#d8a6ff",
    "cyan": "#5fe0d2",
    "white": "#d7dcd8",
    "brightblack": "#6b726d",
    "brightred": "#ff9a8e",
    "brightgreen": "#c8ff7a",
    "brightyellow": "#ffc970",
    "brightblue": "#9cbcff",
    "brightmagenta": "#e4c0ff",
    "brightcyan": "#8eeee4",
    "brightwhite": "#ffffff",
}
FG, BG = "#d7dcd8", "#0d100e"


def color(c, default):
    if c == "default":
        return default
    if c in BASIC:
        return BASIC[c]
    if len(c) == 6:
        return "#" + c
    return default


data = json.load(open(a.frame))
rows = data["rows"]
stop = a.stop if a.stop is not None else len(rows)
rows = rows[a.start : stop]
while rows and all(c[0] in (" ", "") for c in rows[-1]):
    rows.pop()

lines = []
for row in rows:
    out, run, style = [], [], None
    for ch, fg, bg, bold, it, rev, und in row:
        if ch == "":
            continue
        f, b = color(fg, FG), color(bg, None)
        if rev:
            f, b = (b or BG), f
        st = (f, b, bold, it, und)
        if st != style and run:
            out.append((style, "".join(run)))
            run = []
        style = st
        run.append(ch)
    if run:
        out.append((style, "".join(run)))
    spans = []
    for (f, b, bold, it, _und), t in out:
        css = (
            f"color:{f};" + (f"background:{b};" if b else "") + ("font-weight:700;" if bold else "")
        )
        css += "font-style:italic;" if it else ""  # underline dropped: pyte misreads its SGR
        spans.append(f'<span style="{css}">{html.escape(t)}</span>')
    lines.append("".join(spans).rstrip() or " ")

cols = data["cols"]
page = f"""<!doctype html><meta charset="utf-8"><style>
html,body{{margin:0;background:transparent}}
.wrap{{padding:28px;display:inline-block}}
.win{{background:{BG};border:1px solid #26302a;border-radius:12px;box-shadow:0 18px 50px rgba(0,0,0,.45);overflow:hidden}}
.bar{{height:34px;display:flex;align-items:center;gap:8px;padding:0 14px;background:#141815;border-bottom:1px solid #222a24}}
.dot{{width:12px;height:12px;border-radius:50%}}
.t{{flex:1;text-align:center;color:#8a938c;font:13px/1 "JetBrains Mono",Menlo,monospace;margin-right:52px}}
pre{{margin:0;padding:16px 20px 20px;font:14px/1.42 "JetBrains Mono","SF Mono",Menlo,monospace;color:{FG};width:{cols}ch;white-space:pre}}
</style><div class="wrap" id="w"><div class="win"><div class="bar">
<span class="dot" style="background:#ff7a6b"></span><span class="dot" style="background:#ffb547"></span><span class="dot" style="background:#b6ff4a"></span>
<span class="t">{html.escape(a.title)}</span></div><pre>{chr(10).join(lines)}</pre></div></div>"""

with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "f.html")
    open(p, "w").write(page)
    # size: char width ~ 8.43px at 14px JetBrains Mono / Menlo
    w = int(cols * 8.43 + 40 + 56 + 4)
    h = int(len(lines) * 14 * 1.42 + 36 + 56 + 34 + 4)
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=2",
            "--default-background-color=00000000",
            f"--window-size={w},{h}",
            f"--screenshot={os.path.abspath(a.out)}",
            "file://" + p,
        ],
        check=True,
        capture_output=True,
    )
print(a.out, len(lines), "lines")
