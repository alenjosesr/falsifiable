"""`falsifiable stats`: what the receipts of this repository say, in one table."""

from __future__ import annotations

from collections import Counter

from falsifiable import receipt
from falsifiable import verdicts as v


def summary(paths) -> dict:
    rows = receipt.all_receipts(paths)
    verdicts = Counter(r.get("verdict") for r in rows)
    declared = sum(1 for r in rows if r.get("declaration"))
    shell_off = sum(
        1
        for r in rows
        for s in r.get("switches") or []
        if s.get("by") == "shell" and s.get("mode") == "off"
    )
    return {"checks": len(rows), "verdicts": verdicts, "declared": declared, "shell_off": shell_off}


def render(paths) -> str:
    s = summary(paths)
    n = s["checks"]
    if not n:
        return "falsifiable stats: no receipts in this repository yet\n"
    lines = [f"falsifiable stats: {n} check{'s' if n != 1 else ''} in this repository", ""]
    width = max(len(x) for x in v.ORDER)
    for verdict in v.ORDER:
        count = s["verdicts"].get(verdict, 0)
        if count:
            bar = "█" * max(1, round(20 * count / n))
            lines.append(f"  {verdict:<{width}}  {count:>4}  {bar}")
    lines += [
        "",
        f"  declared refactors       {s['declared']} ({100 * s['declared'] // n}%)",
        f"  switched off from shell  {s['shell_off']}",
    ]
    return "\n".join(lines) + "\n"
