# ADR 0001: review history

[ADR 0001](0001-falsifiable.md) went through nine review rounds on
2026-12-21 before any code was written. This file keeps the record: what
each round changed, and the review decisions behind it. The ADR and the
design files hold the current rules; this file is history only.

## What each revision changed

- **Revised:** 2026-12-21: added Probity and the position against it (2.4);
  base snapshot at session start (6.1); the base run imports the base's code
  (6.5.2); refactors (6.8) and no tests (6.9); evaluation as the launch (13);
  reaching users (16.1); turning it on and off (8.1); the board and the
  band (9.1); open questions decided: monorepos (6.3.1), dependency changes
  (6.5.1), two snapshot hooks (6.1, 7), band in 0.2 (9.1), refactor test
  matching (6.9)
- **Revised after review:** 2026-12-21: an independent review returned
  "build it after fixes". Fixed: tampering runs before skipping, and
  deleted tests count (6.2, 6.4); red tests on head block proof (6.7);
  file-level errors and head-only tests (6.5.3); failure classification
  (6.6); packages with no tests (6.3.1); snapshot speed and races (6.1);
  turns that end in a question (7); the import check (6.5.2); snapshot
  files (6.3, 6.4). Also: a persistent base worktree (6.5), flaky reruns
  on both sides, refactor declarations after a nudge (6.8), receipt scope
  (9), an evaluation that isn't circular (13), and a smaller 0.1 (16)
- **Revised after second review:** 2026-12-21: per-test "couldn't check"
  now reaches the verdict (6.7); edited expected values in test-only
  changes are tampering (6.4); tampering split into what always counts and
  what is only a caveat when source changed too (6.4); no base snapshot at
  check time (6.1); 150 Python pull requests for phase 1 (13); two questions left
  open for phase 2 (17)
- **Revised after third review (architecture):** 2026-12-21: both runs in
  engine-owned worktrees that differ by exactly the change (6.5); a bundled
  pytest plugin and JS reporters for per-test outcomes, and the same
  isolation settings on both sides (6.5.4); every outcome defined, not just
  red and green (6.5.4, 6.6); one verdict order everywhere (6.7); git paths
  from `git rev-parse`, guarded resets, locks, disk limits (6.1, 6.5.5);
  what it won't check (6.10); a per-repository trust step (11); an
  evaluation harness with a funnel and denominators (13)
- **Revised after fourth review:** 2026-12-21: verdicts as a procedure over
  per-test outcomes with an explicit "otherwise" (6.7); errors on head and
  aborted runs (6.5.3, 6.5.4); one pytest config for both runs, and config
  files classified per section (6.2, 6.5); all package sources on the
  import path (6.5.2); git hooks and filters off in the worktrees (6.5.5);
  interpreter discovery (6.5); an independent rerun of every **not proven**
  in the evaluation (13); a smaller phase 1 (16)
- **Revised after fifth review:** 2026-12-21: per-test classification is
  one table with explicit inputs, and file-level errors only rewrite raw
  outcomes (6.5.3, 6.5.4); inherited `GIT_*` variables are removed from
  every git call and test process (6.5.5); base and head for historical
  pull requests, and a headline metric that doesn't depend on the tool's
  own verdicts (13); the engine runs on Python 3.9 or newer with one
  vendored TOML reader (12); a phase 1 implementation checklist (16.2)
- **Revised after sixth review:** 2026-12-21: green on both is **couldn't
  check**, not **not proven**, when dependency versions changed and the base
  ran on the head's (6.5.1, 6.7); unchanged tests that fail on head run once
  on the plain base, so a broken helper can't pass as "still failing"
  (6.5, 6.5.4); collection errors no longer stop pytest, and results are
  read from records, not exit codes (6.5.3); the head run is judged before
  the base (6.7); one list of failure kinds (6.6); the independent script
  runs on every pull request, with the step 2 SHAs and a base environment
  for version changes (13); user-set `GIT_DIR` (6.10)
- **Revised after seventh review (architecture):** 2026-12-21: a fix in one
  package proven by a test in another is **proven** (6.3.1); branch, stash
  and amend no longer make the base uncertain (6.1); edited parametrize
  entries are tampering (6.4); exceptions a test arranges through mocks are
  behaviour, not environment (6.6); base dependencies go into a separate
  environment, never the person's, with `--base-python` (6.5.1); a head
  that won't load the agent's source is **tests failing** (6.7);
  **proven (weak)** replaces "missing code only" and covers snapshots the
  change wrote (6.6, 6.7); locks per base worktree (6.5.5); the evaluation
  counts changed tests, guards the import trap in its own script, sizes the
  sample after the funnel, and gates phase 2 on relevance too (13)
- **Revised after eighth review:** 2026-12-21, after the split into design
  files: a cross-package proof also counts through a direct import (6.3.1);
  a test-only package is **tests only** when every changed package is
  proven (6.3.1); one definition of "the base's own dependencies",
  including `base_python` (6.5.1); `PATH` points at the base environment
  (6.5.1); the import check fails only on a module outside the worktree
  (6.5.2, 6.7 step 3); **tests only** needs no couldn't check (6.7 step
  11); the reporter records the raising frame (6.5.4); a summary of the
  section 6 decisions in the ADR
- **Revised after ninth review:** 2026-12-21: step 11 says when a
  test-only package beside a proven one is **tests only**, and the
  exhaustive test covers packages (6.7, 6.3.1); dependency files count as
  source for tampering, and for everything when the base has its own
  dependencies (6.2, 6.4); unreachable databases are environment errors and
  a missing package the change imports is the agent's error (6.6); an
  install that fails is couldn't check (6.5.1); phase 1 includes package
  grouping and the base environment (16)

## Review decisions

| Review | Decision | Section |
|---|---|---|
| Second review: per-test couldn't check, edited expected values, tampering noise, snapshot fallback, evaluation size | Couldn't check when no proof and any test couldn't be checked; edited asserts are tampering in test-only changes; tampering split by "source changed too"; never snapshot at check time; 150 Python pull requests | 6.7, 6.4, 6.1, 13 |
| Third review (architecture): environment differences, outcomes, verdict order, git paths, security | Two equal engine-owned worktrees with an overlay; bundled reporters and isolation settings; every outcome defined, unclear failures claim nothing; one verdict order; paths from `git rev-parse`, guarded resets, a lock and disk caps; per-repository trust; unsupported setups listed | 6.5, 6.5.4, 6.6, 6.7, 6.5.5, 6.10, 11 |
| Fourth review: verdict gaps, head errors, mixed config files, workspaces, evaluation size, git hooks | A verdict procedure with an "otherwise" and an exhaustive test; first-match outcome table with breaks tests for head errors; start and end records; one runner config for both runs; config classified per section; every package's source on the import path; hooks and LFS smudging off; every "not proven" rerun independently | 6.7, 6.5.3, 6.5.4, 6.5, 6.2, 6.5.2, 6.5.5, 13 |
| Fifth review: classification as one function, inherited git variables, historical base and head, headline denominator, `tomllib` on old Pythons | One first-match table with explicit inputs, file-level errors as raw outcomes, the table as a data file; `GIT_*` removed everywhere; base = first parent, head = the merge or squash commit; headline from the independent rerun; Python 3.9+ with vendored `tomli` | 6.5.3, 6.5.4, 6.5.5, 13, 12 |
| Sixth review: dependency bumps green on both, still-failing tests measured with the head's helpers, the headline's independence, collection errors, head aborts | Green on both with changed versions is couldn't check; unchanged tests that fail on head also run on the plain base, and a pass there is breaks tests; the independent script runs every pull request with the step 2 SHAs and a base environment for version changes, and base collection errors stay in the denominator; `--continue-on-collection-errors` and results from records, not exit codes; the head is judged before the base | 6.5.1, 6.5, 6.5.4, 13, 6.5.3, 6.7 |
| Seventh review (architecture): cross-package proofs, reflog noise, parametrize edits, mocked errors, the person's venv, head load failures, weak proofs, locks, evaluation bias | A source-only package is covered by another package's proof; only reflog entries that bring in outside commits make the base uncertain; parametrize entries count as asserts; arranged exceptions are behaviour; a separate base environment and `--base-python`; **proven (weak)**; a lock per base worktree; changed tests in the headline, the import trap guarded in the script, 150 after the funnel, relevance in the phase 2 gate | 6.3.1, 6.1, 6.4, 6.6, 6.5.1, 6.7, 6.5.5, 13 |
| Eighth review: cross-package assertion proofs, test-only packages beside a proof, `base_python`, the person's `PATH`, the import check pre-empting head rules | Covered through a direct import; tests only when every changed package is proven; one "own dependencies" definition; `PATH` set like activation; the import check fails only on a path outside the worktree | 6.3.1, 6.5.1, 6.5.2, 6.7 |
| Ninth review: step 11 across packages, dependency files as source, the environment kind, failed installs | Tests only beside a proven package; dependency files are source for tampering, and for everything with the base's own dependencies; DB-API connection errors are environment, a newly imported missing package is source; a failed install is couldn't check | 6.7, 6.2, 6.4, 6.6, 6.5.1 |
