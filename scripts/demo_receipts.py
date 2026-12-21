"""Sample receipts for the board screenshots in the README (never shipped)."""

from __future__ import annotations

import random

from falsifiable import verdicts as v

TESTS = [
    ("tests/test_parse.py::test_parse_empty", "behaviour: AssertionError: assert parse('') == []"),
    ("tests/test_cart.py::test_total_with_discount", "behaviour: assert 90.0 == 81.0"),
    (
        "tests/test_export.py::test_csv_escapes_quotes",
        "missing-name: cannot import name 'escape_csv'",
    ),
    (
        "tests/test_auth.py::test_expired_token_rejected",
        "behaviour: AssertionError: expected 401, got 200",
    ),
    (
        "tests/test_dates.py::test_parse_iso_week",
        "behaviour: assert date(2026, 1, 5) == date(2025, 12, 29)",
    ),
    ("tests/test_retry.py::test_backoff_caps_at_30s", ""),
    ("tests/test_slug.py::test_unicode_slug", ""),
]
PLAN = (
    [v.PROVEN] * 11
    + [v.NOT_PROVEN] * 3
    + [v.PROVEN_WEAK] * 2
    + [v.NO_TESTS] * 3
    + [v.BREAKS, v.REFACTOR, v.COULDNT, v.TESTS_ONLY, v.UNVERIFIED]
)


def receipts(now: float, seed: int = 7) -> list:
    rnd = random.Random(seed)
    plan = PLAN[:]
    rnd.shuffle(plan)
    plan[-1] = v.PROVEN
    out = []
    for i, verdict in enumerate(plan):
        written = now - (len(plan) - i) * rnd.uniform(0.6, 1.3) * 86400 * 0.9
        tests = []
        for tid, msg in rnd.sample(TESTS, rnd.randint(1, 3)):
            if verdict in (v.PROVEN, v.PROVEN_WEAK):
                cls, base, head = (
                    ("proof" if verdict == v.PROVEN else "weak proof"),
                    "failed",
                    "passed",
                )
            elif verdict == v.NOT_PROVEN:
                cls, base, head, msg = "green on both", "passed", "passed", ""
            elif verdict == v.BREAKS:
                cls, base, head = "breaks tests", "passed", "failed"
            else:
                cls, base, head, msg = "green on both", "passed", "passed", ""
            tests.append(
                {
                    "id": tid,
                    "file": tid.split("::")[0],
                    "cls": cls,
                    "row": 8,
                    "changed": True,
                    "base": base,
                    "head": head,
                    "message": msg,
                    "flaky": False,
                }
            )
        if verdict in (v.NO_TESTS, v.UNVERIFIED, v.COULDNT):
            tests = []
        reasons = {
            v.UNVERIFIED: ["tests/test_cart.py:14 skip or xfail added to test_rounding"],
            v.COULDNT: ["the time limit passed during the base run"],
        }.get(verdict, [])
        out.append(
            {
                "verdict": verdict,
                "written": written,
                "duration": round(rnd.uniform(1.4, 9.5), 1),
                "files": {"source": 0 if verdict == v.TESTS_ONLY else 2, "test": 1},
                "base": {
                    "commit": f"{rnd.getrandbits(160):040x}",
                    "source": "session",
                    "uncertain": None,
                },
                "head_commit": f"{rnd.getrandbits(160):040x}",
                "scope_line": "The change is everything that differs from the base, whoever made it.",
                "packages": [
                    {
                        "path": ".",
                        "runner": "pytest",
                        "verdict": verdict,
                        "reasons": reasons,
                        "tests": tests,
                    }
                ],
                "caveats": [],
                "error": None,
            }
        )
    return out
