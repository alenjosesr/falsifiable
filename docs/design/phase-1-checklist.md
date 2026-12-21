# falsifiable: phase 1 implementation checklist

Part of [ADR 0001](../adr/0001-falsifiable.md). Section numbers match the
ADR's, so a reference such as "(6.5.4)" or "step 14 of 6.7" means the same
section wherever it is written; the ADR's [section map](../adr/0001-falsifiable.md#where-the-details-are)
says which file holds each one.

## 16.2 Phase 1 implementation checklist

The fifth and sixth reviews sorted these as implementation details: real,
but for code, tests and fixtures, not for this ADR. They are listed so they
aren't lost:

- Write the generated pytest config at the same relative path in both
  trees and pass `--rootdir` and `--confcutdir`; check how `pythonpath` and
  `testpaths` resolve, how typed TOML values convert to ini, and pytest 9's
  `[tool.pytest]` table.
- Run the import check (6.5.2) inside the reporter, over `sys.modules`
  after collection, so frameworks that fail at import outside their own
  test setup (Django's `ImproperlyConfigured`) don't make every check
  couldn't check; require each module to resolve to the changed file
  itself. Leave fixture projects under test folders out of package
  discovery.
- Apply the head's deletions and renames of test files in the base tree, so
  a stale base `conftest.py` with an autouse fixture can't fake a proof.
- Run head first, then base, then the plain base (6.5), each with its own
  `TMPDIR` and `XDG_CACHE_HOME`; when the head aborts on the agent's test
  code, skip the base run (6.7 step 4 doesn't need it). Rerun the same file
  selection, not lone test IDs.
- Define "test module" in the run set by the runner's own patterns
  (`python_files`, `testMatch`, `include`). A file in the run set that
  reports no tests and no error counts as having results, so it can't make
  a whole side "no results" (6.5.3).
- Jest and Vitest outside workspaces in 0.1: link the head's `node_modules`
  into both worktrees, and point Jest's `cacheDirectory` and Vite's
  `cacheDir` into the worktree, so neither writes into the person's tree
  through the link. Before installing the base's own dependencies in the
  base worktree (6.5.1), replace the link with a real, empty folder first,
  so `npm ci` can't wipe the person's `node_modules` through it.
- Add to the check cache key (7): a hash of the overlay files' contents
  and of the installed package list (`pip list --format=freeze`, or
  `node_modules/.package-lock.json`), so a changed environment that isn't
  in a lock file can't reuse a stale verdict.
- pytest aborts the whole session when a `conftest.py` fails to import, not
  only the tests under it; measure open question 2 (17) with that in
  mind.
- Harness: run public repositories in a container with no network after
  the environment is built; build the project in the checkout so overlay
  files exist; a `--python` flag; JSON results from the CLI in phase 1,
  even though receipts belong to phase 2.
- The verdict data file covers the order of steps 4 and 5 of section 6.7:
  a head abort caused by test code or a changed helper is **tests
  failing** even though the base aborts too. A fixture repository with a
  syntax error in the agent's `conftest.py` pins it.
- Fixtures for each sixth-review case: a new test file importing a new
  name (missing-code proof through `--continue-on-collection-errors`); a
  dependency bump plus an adapted call, green on both (**couldn't check**,
  not **not proven**); a renamed fixture that breaks an unchanged test
  while another test proves the fix (**breaks tests**, through the
  plain-base run); a changed test file with a syntax error on both sides
  (**tests failing**, from its file-level entry).
- "Versions changed" (6.5.1) is computed from lock-file diffs (`uv.lock`,
  `poetry.lock`, `requirements*.txt` pins, `package-lock.json`,
  `pnpm-lock.yaml`, `yarn.lock`) and, without a lock file, from version
  specifier diffs; one parser per format, each with fixtures.
