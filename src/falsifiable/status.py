"""`falsifiable status`: the last verdict, this month's proof rate and the mode, for the band."""

from __future__ import annotations

import time

from falsifiable import board, config, receipt, session

RECENT = 12


def summary(r: dict) -> str:
    """The receipt's one line, as the Stop hook says it."""
    tests = [t for p in r.get("packages") or [] for t in p.get("tests") or []]
    proofs = sum(1 for t in tests if t.get("cls") in ("proof", "weak proof"))
    if r.get("error"):
        return str(r["error"])[:160]
    if proofs:
        return f"{proofs} of {len(tests)} touched tests fail without the change"
    reason = next((x for p in r.get("packages") or [] for x in p.get("reasons") or []), "")
    n = len(tests)
    return reason[:160] or f"{n} touched test{'s' if n != 1 else ''}"


def status(paths, sid: str | None = None, now: float | None = None) -> dict:
    rows = receipt.all_receipts(paths)
    now = time.time() if now is None else now
    proven, sourced = board.proof_rate(rows, now)
    s = session.load(paths, session.safe_id(sid)) if sid else None
    last = rows[-1] if rows else None
    return {
        "repo": paths.toplevel.name,
        "trusted": session.trusted(paths.toplevel),
        "mode": (s and s.mode) or config.load(paths.toplevel, paths.toplevel).mode,
        "last": last
        and {
            "verdict": last.get("verdict", ""),
            "tone": board.tone(last.get("verdict", "")),
            "summary": summary(last),
            "written": last.get("written"),
        },
        "month": {"proven": proven, "sourced": sourced},
        "recent": [board.tone(r.get("verdict", "")) for r in rows[-RECENT:]],
    }


def render(s: dict) -> str:
    last = s["last"]
    head = f"{last['verdict']} · {last['summary']}" if last else "no checks yet"
    month = s["month"]
    trust = "" if s["trusted"] else " · not trusted, run /falsifiable trust"
    return (
        f"falsifiable: {head}\n"
        f"  {month['proven']} of {month['sourced']} changes proven this month · "
        f"mode {s['mode']}{trust}\n"
    )
