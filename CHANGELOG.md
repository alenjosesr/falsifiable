# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- A mode switch or Trust made with the band's buttons was recorded as "from
  the shell". It is now recorded as by the person, so receipts and
  `falsifiable stats` no longer count your own clicks as shell switches.

## [0.1.1] - 2026-12-22

### Fixed

- The images and links on the PyPI page: the README PyPI shows now points at
  GitHub, since PyPI has none of the repository's files.

## [0.1.0] - 2026-12-22

### Added

- The engine and CLI for pytest: the base snapshot, two private worktrees, the
  isolated run with falsifiable's own reporter, reruns of deciding tests on both
  sides, the plain-base run, per-package grouping, and the verdict procedure.
- The tampering check: skips, always-true and removed assertions, edited
  expected values and parametrize entries, deleted tests, rewritten snapshots,
  outcome-rewriting hooks, excluded tests and lowered coverage bars, and
  changes to falsifiable's own settings.
- The Claude Code plugin: base snapshot at session start, the check at the end
  of each turn, one nudge per turn, `/falsifiable` modes and per-repository
  trust.
- The Claude Code band above the prompt: the last verdict, recent checks, this
  month's proof rate and the mode, with Receipt, Board and mode buttons;
  `falsifiable status [--json]` and `falsifiable mode --session` behind it.
- Receipts in `.git/falsifiable/receipts/`, `falsifiable receipt --pr`,
  `falsifiable stats` and the HTML board.
- `falsifiable declare refactor` and the existing-test search for refactors.
- A separate base environment for dependency changes (`install_command`,
  `--install-base`, `--base-python`).
- The evaluation harness for real pull requests.
- `junit_command`: any runner that writes JUnit XML (Node, Vitest, Jest, Go and
  others) is checked on the whole suite, before and after the change.
- `falsifiable check --full`: the rest of a pytest suite runs on head too, so a
  change that breaks a test it didn't touch is **breaks tests**.
- Tampering rules for weakened assertions (`==` to `>=`, `assertEqual` to
  `assertTrue`, `toBe` to `toBeDefined`, broadened `raises` and `toThrow`),
  `node:assert`, CI that ignores failures, and coverage pragmas.
