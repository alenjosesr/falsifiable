"""The verdicts and their order (6.7)."""

PROVEN = "proven"
PROVEN_WEAK = "proven (weak)"
NOT_PROVEN = "not proven"
BREAKS = "breaks tests"
FAILING = "tests failing"
UNVERIFIED = "unverified"
COULDNT = "couldn't check"
NO_TESTS = "no tests"
TESTS_ONLY = "tests only"
REFACTOR = "refactor, behaviour kept"
SKIPPED = "skipped"

# Across packages: problems first, then uncertain results, then good ones.
ORDER = [
    UNVERIFIED, BREAKS, FAILING, NOT_PROVEN, COULDNT, NO_TESTS,
    PROVEN_WEAK, REFACTOR, TESTS_ONLY, PROVEN, SKIPPED,
]  # fmt: skip

# Verdicts that send the agent back once in nudge and strict mode (8).
NUDGE = {NOT_PROVEN, BREAKS, FAILING, UNVERIFIED}
