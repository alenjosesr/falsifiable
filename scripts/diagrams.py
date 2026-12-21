"""Draw the README's diagrams in the Control Room design, as a dark and a light SVG each.

    uv run python scripts/diagrams.py

writes ``docs/images/diagram-<name>-dark.svg`` and ``-light.svg``. The README shows
them with ``<picture>``, so GitHub picks the one that matches the reader's theme.

The drawing helpers are the same as mcp-gateway's ``scripts/diagrams.py``, so the
two projects' diagrams look like one family. GitHub shows SVGs through ``<img>``:
no scripts, no web fonts, so fonts fall back to system ones. Text is estimated, not
measured: keep labels short and look at the result at 880 px wide.
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "images"

# The Control Room tokens: alenjoses.com and mcp-gateway use the same ones.
THEMES = {
    "dark": {
        "bg": "#0a0c0b",
        "surface": "#0d110f",
        "surface2": "#121813",
        "rule": "#26302a",
        "rule_strong": "#3a473f",
        "ink": "#f2f5ec",
        "text": "#d7dccf",
        "muted": "#8f9b90",
        "faint": "#7a867c",
        "accent": "#b6ff4a",
        "on_accent": "#0a0c0b",
        "ok": "#b6ff4a",
        "warn": "#ffb547",
        "bad": "#ff7a6b",
        "info": "#5fe0d2",
        "soft": 0.12,  # the --*-soft tints
        "grid": ("#ffffff", 0.03),
        "edge": ("#ffffff", 0.16),  # --glass-edge, the card's top-left highlight
        "border": ("#ffffff", 0.09),  # --glass-border
        "glow_a": ("#b6ff4a", 0.09),
        "glow_b": ("#40e0d0", 0.08),
    },
    "light": {
        "bg": "#f4f5f0",
        "surface": "#ffffff",
        "surface2": "#eceee6",
        "rule": "#c8cec4",
        "rule_strong": "#a9b2a6",
        "ink": "#0f1210",
        "text": "#1d231f",
        "muted": "#4c564e",
        "faint": "#5f6a62",
        "accent": "#2f6b00",
        "on_accent": "#ffffff",
        "ok": "#2f6b00",
        "warn": "#8a5a00",
        "bad": "#b3261e",
        "info": "#00676b",
        "soft": 0.08,
        "grid": ("#0f1210", 0.05),
        "edge": ("#ffffff", 0.95),
        "border": ("#0f1210", 0.12),
        "glow_a": ("#78c81e", 0.13),
        "glow_b": ("#00aaa0", 0.09),
    },
}

SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
DISPLAY = "Archivo, 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, 'SF Mono', Menlo, Consolas, monospace"

# 20x20 stroke icons, drawn like the console's navigation (stroke 1.5, round caps).
ICONS = {
    "servers": "M3 4h14v4H3zM3 12h14v4H3zM6 6h.01M6 14h.01",
    "approvals": "M4 10.5 8 14l8-9M3 3h7",
    "tools": "M12.5 3.5a3.5 3.5 0 0 0-4.4 4.4L3 13l2 2 5.1-5.1a3.5 3.5 0 0 0 4.4-4.4l-2 2-2-2z",
    "apps": "M3 3h6v6H3zM11 3h6v6h-6zM3 11h6v6H3zM11 11h6v6h-6z",
    "key": "M7 11a3 3 0 1 1 2.8-4H17v3h-2v2h-2v-2H9.8A3 3 0 0 1 7 11z",
    "activity": "M2 10h3l2-5 3 10 2-5h6",
    "check": "M4 10.5 8 14l8-9",
    "cross": "M5 5l10 10M15 5 5 15",
    "pause": "M7.5 4v12M12.5 4v12",
    "bell": "M5 14V9a5 5 0 0 1 10 0v5l1.5 2h-13zM8.5 18.5h3",
    "camera": "M3 6h3l1.5-2h5L14 6h3v10H3zM10 13.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
    "edit": "M4 16l1-4 8-8 3 3-8 8zM11.5 5.5l3 3",
    "branch": "M6 3v14M6 7a8 8 0 0 0 8 6M14 13v4M14 3v4",
    "back": "M8 5 3 10l5 5M3 10h9a5 5 0 0 1 0 10",
}


def width_of(s: str, size: float, font: str = SANS) -> float:
    """Roughly how wide a line of text is; monospace is exact enough to underline."""
    return len(s) * size * (0.6 if font == MONO else 0.56)


class Svg:
    """One diagram in one theme: helpers that draw console-style parts."""

    def __init__(self, theme: str, width: int, height: int, title: str):
        self.t = THEMES[theme]
        self.w, self.h, self.title = width, height, title
        self.parts: list[str] = []

    def c(self, name: str) -> str:
        """A colour token."""
        return self.t[name]

    def add(self, *parts: str) -> None:
        """Append raw SVG."""
        self.parts.extend(parts)

    def text(
        self,
        x: float,
        y: float,
        s: str,
        size: float = 14,
        color: str = "text",
        weight: int = 400,
        font: str = SANS,
        anchor: str = "start",
        spacing: float | None = None,
        fit: float | None = None,
    ) -> None:
        """A line of text; ``fit`` stretches it to an exact width (to line up a highlight)."""
        extra = f' letter-spacing="{spacing}"' if spacing else ""
        if fit:
            extra += f' textLength="{fit:.1f}" lengthAdjust="spacingAndGlyphs"'
        if anchor != "start":
            extra += f' text-anchor="{anchor}"'
        self.add(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{font}" font-size="{size}" '
            f'font-weight="{weight}" fill="{self.c(color)}"{extra}>{escape(s)}</text>'
        )

    def kicker(
        self, x: float, y: float, s: str, color: str = "faint", anchor: str = "start"
    ) -> None:
        """The console's small uppercase monospace label."""
        self.text(x, y, s.upper(), 13, color, 500, MONO, anchor, spacing=1.2)

    def icon(self, name: str, x: float, y: float, size: float = 18, color: str = "muted") -> None:
        """A console icon with its top-left corner at x, y."""
        k = size / 20
        self.add(
            f'<path transform="translate({x:.1f} {y:.1f}) scale({k:.3f})" d="{ICONS[name]}" '
            f'fill="none" stroke="{self.c(color)}" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
        )

    def card(
        self, x: float, y: float, w: float, h: float, tone: str | None = None, r: float = 14
    ) -> None:
        """A glass panel; a tone tints it and colours its border."""
        border, alpha = self.t["border"]
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{self.c("surface")}"/>'
        )
        if tone:
            self.add(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
                f'fill="{self.c(tone)}" fill-opacity="{self.t["soft"] * 0.6:.3f}" '
                f'stroke="{self.c(tone)}" stroke-opacity="0.55" stroke-width="1.25"/>'
            )
        else:
            self.add(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="none" '
                f'stroke="{border}" stroke-opacity="{alpha}"/>'
            )
        # The specular edge from the top-left corner (.glass::before).
        self.add(
            f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{w - 1}" height="{h - 1}" rx="{r}" '
            f'fill="none" stroke="url(#edge)"/>'
        )

    def tile(self, x: float, y: float, name: str, tone: str, size: float = 34) -> None:
        """An icon on a small tinted square, like the console's page headers."""
        self.add(
            f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="9" fill="{self.c(tone)}" '
            f'fill-opacity="{self.t["soft"] * 1.4:.3f}" stroke="{self.c(tone)}" '
            f'stroke-opacity="0.35"/>'
        )
        self.icon(name, x + (size - 18) / 2, y + (size - 18) / 2, 18, tone)

    def badge(
        self, x: float, y: float, s: str, tone: str, icon: str | None = None, solid: bool = False
    ) -> float:
        """A status badge (rounded-md, tinted, 30 % border); returns its width."""
        size = 13
        w = width_of(s, size) + 16 + (20 if icon else 0)
        if solid:  # sits on lines: hide them first
            self.add(
                f'<rect x="{x}" y="{y}" width="{w:.1f}" height="24" rx="7" fill="{self.c("bg")}"/>'
            )
        self.add(
            f'<rect x="{x}" y="{y}" width="{w:.1f}" height="24" rx="7" fill="{self.c(tone)}" '
            f'fill-opacity="{self.t["soft"] * 1.4:.3f}" stroke="{self.c(tone)}" '
            f'stroke-opacity="0.4"/>'
        )
        tx = x + 8
        if icon:
            self.icon(icon, tx - 1, y + 5, 14, tone)
            tx += 20
        self.text(tx, y + 16.5, s, size, tone, 500)
        return w

    def button(self, x: float, y: float, s: str, tone: str, filled: bool) -> float:
        """A console button; returns its width."""
        w = width_of(s, 14) + 32
        fill = f'fill="{self.c(tone)}"' if filled else 'fill="none"'
        self.add(
            f'<rect x="{x}" y="{y}" width="{w:.1f}" height="34" rx="9" {fill} '
            f'stroke="{self.c(tone)}" stroke-opacity="{1 if filled else 0.6}"/>'
        )
        self.text(x + w / 2, y + 22, s, 14, "on_accent" if filled else tone, 600, anchor="middle")
        return w

    def line(
        self,
        d: str,
        color: str = "rule_strong",
        width: float = 1.5,
        opacity: float = 1,
        dash: str | None = None,
        arrow: bool = False,
    ) -> None:
        """A connector; ``d`` is an SVG path."""
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        if arrow:
            extra += f' marker-end="url(#arrow-{color})"'
        self.add(
            f'<path d="{d}" fill="none" stroke="{self.c(color)}" stroke-width="{width}" '
            f'stroke-opacity="{opacity}" stroke-linecap="round"{extra}/>'
        )

    def dot(self, x: float, y: float, color: str, r: float = 3.5) -> None:
        """An end point on a connector."""
        self.add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{self.c(color)}"/>')

    def render(self) -> str:
        """The whole file: background with the console's grid and glow, then the parts."""
        t = self.t
        markers = "".join(
            f'<marker id="arrow-{name}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse"><path d="M1 1 9 5 1 9" fill="none" '
            f'stroke="{t[name]}" stroke-width="1.6" stroke-linecap="round" '
            f'stroke-linejoin="round"/></marker>'
            for name in ("accent", "muted", "faint", "bad", "warn", "rule_strong")
        )
        grid, grid_a = t["grid"]
        edge, edge_a = t["edge"]
        ga, ga_a = t["glow_a"]
        gb, gb_a = t["glow_b"]
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img" aria-labelledby="title">'
            f'<title id="title">{escape(self.title)}</title>'
            "<defs>"
            f'<pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse">'
            f'<path d="M28 0H0V28" fill="none" stroke="{grid}" stroke-opacity="{grid_a}"/>'
            "</pattern>"
            f'<radialGradient id="glow-a" cx="0.12" cy="0.1" r="0.6">'
            f'<stop offset="0" stop-color="{ga}" stop-opacity="{ga_a}"/>'
            f'<stop offset="1" stop-color="{ga}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="glow-b" cx="0.92" cy="0.95" r="0.6">'
            f'<stop offset="0" stop-color="{gb}" stop-opacity="{gb_a}"/>'
            f'<stop offset="1" stop-color="{gb}" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="edge" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{edge}" stop-opacity="{edge_a}"/>'
            f'<stop offset="0.38" stop-color="{edge}" stop-opacity="0"/></linearGradient>'
            f"{markers}</defs>"
            f'<rect width="{self.w}" height="{self.h}" rx="16" fill="{t["bg"]}"/>'
            f'<rect width="{self.w}" height="{self.h}" rx="16" fill="url(#grid)"/>'
            f'<rect width="{self.w}" height="{self.h}" rx="16" fill="url(#glow-a)"/>'
            f'<rect width="{self.w}" height="{self.h}" rx="16" fill="url(#glow-b)"/>'
        )
        return head + "\n" + "\n".join(self.parts) + "\n</svg>\n"


# ---------- why: every app wired to every server, or one gateway ----------

AGENTS = ["Claude Code", "Cursor", "Your agent"]
SERVERS = ["tickets", "docs", "git", "crm"]


# ---------- how: one check, from the session start to the verdict ----------


def step(
    s: Svg, x: float, y: float, w: float, icon: str, tone: str, title: str, lines: list
) -> None:
    s.card(x, y, w, 112)
    s.tile(x + 18, y + 18, icon, tone)
    s.text(x + 64, y + 41, title, 16, "ink", 700, DISPLAY, spacing=-0.2)
    for i, line in enumerate(lines):
        s.text(x + 18, y + 76 + i * 19, line, 13, "muted")


def run_card(s: Svg, x: float, y: float, w: float, title: str, what: str, ok: bool) -> None:
    tone = "accent" if ok else "bad"
    s.card(x, y, w, 150, tone, r=14)
    s.kicker(x + 18, y + 30, title, tone)
    s.text(x + 18, y + 54, what, 13, "muted", font=MONO)
    s.add(
        f'<rect x="{x + 18}" y="{y + 74}" width="{w - 36}" height="48" rx="10" '
        f'fill="{s.c("surface2")}" stroke="{s.c("rule")}"/>'
    )
    s.icon("check" if ok else "cross", x + 32, y + 89, 18, tone)
    s.text(x + 60, y + 103, "test_parse_empty", 14, "ink", 500, MONO)
    s.badge(x + w - 96, y + 86, "green" if ok else "red", tone)


def how(theme: str) -> Svg:
    s = Svg(
        theme,
        880,
        470,
        "How falsifiable checks a change: the working tree is snapshotted "
        "when the session starts; at the end of the turn the touched tests run on the old "
        "code and on the new code in two private worktrees; a test that is red before and "
        "green after proves the change.",
    )
    w, gap = 256, 24
    xs = [32 + i * (w + gap) for i in range(3)]
    step(
        s,
        xs[0],
        28,
        w,
        "camera",
        "info",
        "Session starts",
        ["The working tree is snapshotted:", "that is the base."],
    )
    step(
        s,
        xs[1],
        28,
        w,
        "edit",
        "muted",
        "The agent works",
        ["It edits the source and", "writes or changes tests."],
    )
    step(
        s,
        xs[2],
        28,
        w,
        "activity",
        "accent",
        "The turn ends",
        ["The touched tests run twice,", "in worktrees you never see."],
    )
    for a, b in ((xs[0] + w, xs[1]), (xs[1] + w, xs[2])):
        s.line(f"M{a + 4} 84 H{b - 6}", "muted", arrow=True)
    cy = 196
    s.line(f"M{xs[2] + w / 2} 140 V170 H{32 + 150} V{cy - 6}", "rule_strong", arrow=True)
    s.line(f"M{xs[2] + w / 2} 170 H{356 + 150} V{cy - 6}", "rule_strong", arrow=True)
    run_card(s, 32, cy, 300, "Before the change", "old source + new tests", ok=False)
    run_card(s, 356, cy, 300, "After the change", "new source + new tests", ok=True)
    s.line(f"M{656 + 4} {cy + 75} H{680 - 6}", "accent", arrow=True)
    s.card(680, cy, 168, 150, "accent", r=14)
    s.icon("check", 698, cy + 22, 22, "accent")
    s.text(698, cy + 72, "proven", 22, "ink", 800, DISPLAY, spacing=-0.4)
    s.text(698, cy + 98, "the test fails", 13, "muted")
    s.text(698, cy + 117, "without the change", 13, "muted")
    s.card(32, 374, 816, 68)
    s.icon("back", 52, 398, 18, "bad")
    s.text(84, 404, "Green on both sides?", 14, "ink", 700)
    s.text(
        246, 404, "The test proves nothing. The verdict is not proven and the agent", 14, "muted"
    )
    s.text(84, 426, "is sent back once to write a test that fails on the old code.", 14, "muted")
    return s


# ---------- matrix: what each pair of results means ----------


def matrix(theme: str) -> Svg:
    s = Svg(
        theme,
        880,
        470,
        "What each pair of results means. Red before and green after: "
        "proof. Green before and after: proves nothing, not proven. Green before and red "
        "after: breaks tests. Red before and after: still failing, or tests failing when "
        "the agent wrote the test.",
    )
    left, top, cw, ch, gap = 196, 80, 326, 148, 16
    s.text(left + cw / 2, 52, "After: green", 15, "accent", 700, DISPLAY, anchor="middle")
    s.text(left + cw + gap + cw / 2, 52, "After: red", 15, "bad", 700, DISPLAY, anchor="middle")
    s.text(170, top + ch / 2 + 6, "Before: red", 15, "bad", 700, DISPLAY, anchor="end")
    s.text(
        170, top + ch + gap + ch / 2 + 6, "Before: green", 15, "accent", 700, DISPLAY, anchor="end"
    )
    cells = [
        (0, 0, "accent", "check", "proof", "proven", "The test fails without the change."),
        (
            1,
            0,
            "warn",
            "pause",
            "still failing",
            "a caveat",
            "Red on both. If the agent wrote it: tests failing.",
        ),
        (
            0,
            1,
            "bad",
            "back",
            "proves nothing",
            "not proven",
            "Passes either way: the agent is sent back.",
        ),
        (1, 1, "bad", "cross", "broken", "breaks tests", "It passed before the change."),
    ]
    for col, row, tone, icon, name, verdict, note in cells:
        x, y = left + col * (cw + gap), top + row * (ch + gap)
        s.card(x, y, cw, ch, tone if tone != "warn" else None, r=14)
        s.tile(x + 18, y + 18, icon, tone)
        s.text(x + 64, y + 42, name, 18, "ink", 800, DISPLAY, spacing=-0.3)
        s.badge(x + 18, y + 66, verdict, tone)
        s.text(x + 18, y + 124, note, 13, "muted")
    s.text(
        left,
        428,
        "Flaky tests, environment errors and unclear failures are never proof:",
        13,
        "faint",
    )
    s.text(left, 446, "they are couldn't check. Only the touched tests run.", 13, "faint")
    return s


DIAGRAMS = {"how": how, "matrix": matrix}


def main() -> None:
    """Write every diagram (or the ones named on the command line) in both themes."""
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or list(DIAGRAMS):
        for theme in THEMES:
            path = OUT / f"diagram-{name}-{theme}.svg"
            path.write_text(DIAGRAMS[name](theme).render())
            print(f"wrote {path.relative_to(OUT.parent.parent)}")


if __name__ == "__main__":
    main()
