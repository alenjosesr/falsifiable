"""The evaluation's numbers, from the independent rerun and the tool's verdicts.

    python eval/compare.py RERUN.json [--tool TOOL.json] [--json]

RERUN.json comes from rerun.py: {pr: {status, reason, changed, tests: {id: {base, head}}}}.
TOOL.json maps each pr to falsifiable's verdict. Every number states its denominator.
The headline comes from the rerun only, never from the tool (evaluation.md).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

PROOFS = {"proven", "proven (weak)"}
EXPECTED = {  # tool verdict -> the rerun class it claims
    "proven": "proof",
    "proven (weak)": "proof",
    "not proven": "pass-both",
    "tests failing": "head-red",
    "breaks tests": "head-red",
}


def with_head(pr: dict) -> dict:
    """The changed tests that produced a result on head."""
    return {
        t: pr["tests"][t]
        for t in pr.get("changed", [])
        if pr["tests"].get(t, {}).get("head", "missing") != "missing"
    }


def reference(pr: dict) -> str:
    """What the rerun says the pull request's changed tests show."""
    tests = with_head(pr).values()
    if any(t["head"] == "failed" for t in tests):
        return "head-red"
    if any(t["base"] != "passed" and t["head"] == "passed" for t in tests):
        return "proof"
    if tests and all(t["base"] == "passed" and t["head"] == "passed" for t in tests):
        return "pass-both"
    return "other"


def summarise(rerun: dict, tool: dict | None) -> dict:
    excluded = Counter(
        pr.get("reason", "unknown") for pr in rerun.values() if pr.get("status") != "ok"
    )
    ok = {k: pr for k, pr in rerun.items() if pr.get("status") == "ok"}
    counted = {k: pr for k, pr in ok.items() if with_head(pr)}
    no_tests = len(ok) - len(counted)
    passing = sum(1 for pr in counted.values() if reference(pr) == "pass-both")
    out = {
        "headline": {
            "all_pass_both": passing,
            "denominator": len(counted),
            "rate": passing / len(counted) if counted else None,
        },
        "funnel": {
            "collected": len(rerun),
            "excluded": dict(excluded),
            "no changed test": no_tests,
        },
    }
    if tool is not None:
        judged = {k: v for k, v in tool.items() if k in counted}
        claims = {k: v for k, v in judged.items() if v in EXPECTED}
        agree = sum(1 for k, v in claims.items() if EXPECTED[v] == reference(counted[k]))
        not_proven = [k for k, v in judged.items() if v == "not proven"]
        missed = sum(1 for k in not_proven if reference(counted[k]) == "proof")
        couldnt = sum(1 for v in judged.values() if v == "couldn't check")
        out["agreement"] = {"agree": agree, "of": len(claims)}
        out["false_not_proven"] = {"count": missed, "of": len(not_proven)}
        out["couldnt_check"] = {
            "after_funnel": {"count": couldnt, "of": len(counted)},
            "all_collected": {"count": couldnt + sum(excluded.values()), "of": len(rerun)},
        }
        out["verdicts"] = dict(Counter(judged.values()))
    return out


def render(s: dict) -> str:
    h = s["headline"]
    rate = "n/a" if h["rate"] is None else f"{h['rate']:.0%}"
    lines = [
        f"Changed tests pass on both sides: {h['all_pass_both']} of {h['denominator']} pull requests ({rate})",
        f"Funnel: {s['funnel']['collected']} collected, excluded {s['funnel']['excluded'] or 'none'}, "
        f"{s['funnel']['no changed test']} without a changed test that ran on head",
    ]
    if "agreement" in s:
        a, f, c = s["agreement"], s["false_not_proven"], s["couldnt_check"]
        lines += [
            f"Tool agrees with the rerun: {a['agree']} of {a['of']}",
            f"False not proven: {f['count']} of {f['of']} not-proven verdicts",
            f"Couldn't check: {c['after_funnel']['count']} of {c['after_funnel']['of']} after the funnel, "
            f"{c['all_collected']['count']} of {c['all_collected']['of']} counting exclusions",
        ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("rerun")
    ap.add_argument("--tool")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    with open(args.rerun) as f:
        rerun = json.load(f)
    tool = None
    if args.tool:
        with open(args.tool) as f:
            tool = json.load(f)
    s = summarise(rerun, tool)
    print(json.dumps(s, indent=2) if args.json else render(s))


if __name__ == "__main__":
    main()
