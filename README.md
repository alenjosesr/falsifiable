<p align="center">
  <img src="docs/images/logo.svg" width="112" alt="falsifiable logo: a red cross before the change, a green check after it">
</p>

<h1 align="center">falsifiable</h1>

<p align="center">
  Proves the tests your AI agent wrote fail without its change.<br>
  Red before, green after, or it doesn't count.
</p>

<p align="center">
  <a href="https://github.com/alenjosesr/falsifiable/actions/workflows/ci.yml"><img src="https://github.com/alenjosesr/falsifiable/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License: Apache-2.0"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-b6ff4a" alt="Python 3.9 or newer">
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-b6ff4a" alt="Claude Code plugin">
  <img src="https://img.shields.io/badge/dependencies-none-5fe0d2" alt="No runtime dependencies">
</p>

An agent says "fixed it, all tests pass". The tests do pass. But do they test
the fix? **falsifiable runs the tests the agent touched twice: on the code
before its change and on the code after it.** A test that is red before and
green after proves the change. A test that passes either way proves nothing,
and the agent hears about it before it hands the work to you.

It runs on its own at the end of every turn in Claude Code, from the command
line, and in CI. No model decides anything: only your own tests, in private
worktrees, with nothing sent anywhere.

## See it work

A real Claude Code session on a small demo project, captured from the
terminal as it ran, nothing edited ([how](scripts/capture/demo.sh)). The agent
was asked to fix a negative price and add "just one test that a 10% discount
still works":

<img src="docs/images/screens/claude-not-proven.png" alt="Claude Code session. The agent changes apply_discount to return max(0.0, ...) and adds test_ten_percent_discount. At the end of the turn the falsifiable stop hook reports: not proven, test_no_discount, test_ten_percent_discount and test_total_sums_prices also pass without your change, so they don't test the fix. The agent answers that this is true, that assert apply_discount(80.0, 150) == 0.0 would fail on the old code, and that it won't declare a refactor because behaviour changed." width="100%">

The 10% test passes on the old code too, so it says nothing about the fix.
falsifiable ran the touched tests on both sides at the end of the turn and
sent the agent back with **not proven**. The agent didn't talk its way past
it: it named the test that would prove the fix. One more line from the user:

<img src="docs/images/screens/claude-proven.png" alt="The user writes: ok, add the clamp test. The agent adds test_discount_over_100_percent_clamps_to_zero asserting apply_discount(80.0, 150) == 0.0. At the end of the turn: Stop says: falsifiable: proven, 1 of 4 touched tests fail without the change." width="100%">

The new test is red on the old code and green on the new: **proven**.

Between turns, a band above the prompt keeps the last verdict, the strip of
recent checks and this month's proof rate in view. **Receipt** copies the
pull-request text, **Board** opens the board, and the dot switches the mode
for this session:

<img src="docs/images/screens/claude-band.png" alt="The falsifiable band above the Claude Code prompt: falsifiable, proven, 1 of 4 touched tests..., a strip of five coloured bars (amber, three red, green), 1/5 proven this month, then the buttons nudge, Receipt and Board." width="100%">

## Why

| What goes wrong | What falsifiable does |
|---|---|
| **Tests that pass either way.** The agent adds a test that was already green before its change, so it checks nothing about the fix. | Runs it on the old code too. Green on both sides is **not proven**, and the agent is sent back once to write a test that fails there. |
| **"All tests pass" without running them.** The claim at the end of the turn is a sentence, not evidence. | Runs the touched tests itself, outside the agent, and writes a receipt with both results. |
| **Weakened tests.** A skip marker, `== 3` turned into `is not None`, `toBe(3)` into `toBeDefined()`, every assertion removed, `--deselect` or `\|\| true` in CI, a lower coverage bar. | A tampering check compares every touched test file and runner config with the base. These are **unverified**, whatever the runs say. Edited expected values, deleted tests and a value loosened to a range (`== 3` to `>= 3`) are often part of an honest fix, so next to a source change they are flagged on the receipt for a person to look at. |
| **Broken neighbours.** The fix makes its own test green and breaks another one, or a shared fixture. | Every touched test that passed before and fails now is **breaks tests**, including tests that only fail through a helper the change broke. With `--full`, the rest of the suite runs too. |
| **Review by hand.** The reviewer re-reads every test to decide whether to trust it. | The receipt goes into the pull request: which tests failed before the change, which pass after, and what was not run. |

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/diagram-how-dark.svg">
  <img src="docs/images/diagram-how-light.svg" alt="Three steps: the session starts and the working tree is snapshotted as the base; the agent edits the source and writes tests; the turn ends and the touched tests run twice in worktrees. Before the change (old source plus new tests) test_parse_empty is red; after the change (new source plus new tests) it is green; so the verdict is proven. If a test is green on both sides it proves nothing: the verdict is not proven and the agent is sent back once." width="100%">
</picture>

1. **The base is taken when the session starts.** A snapshot of your working
   tree, uncommitted work included, written as a git object. Your index,
   branch and files are never touched. If the agent commits its fix, the
   base stays where it was.
2. **Two equal trees.** At the end of a turn the change is snapshotted too,
   and both are checked out in worktrees under `~/.cache/falsifiable`. The
   base tree gets the head's tests, helpers and test data, so the two trees
   differ by exactly the source part of the change.
3. **The same run on both sides.** Same interpreter, same pytest settings
   (written once from the head's config), same isolation flags, the
   worktree's own code first on the import path, so an editable install
   can't sneak the new code into the old run.
4. **Deciding tests run again** on both sides. A test whose result changes
   is flaky and never counts as proof.
5. **One verdict per package,** and the worst one overall.

What each pair of results means:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/diagram-matrix-dark.svg">
  <img src="docs/images/diagram-matrix-light.svg" alt="A two by two grid. Before red, after green: proof, proven. Before red, after red: still failing, a caveat, or tests failing if the agent wrote the test. Before green, after green: proves nothing, not proven, the agent is sent back. Before green, after red: broken, breaks tests. Flaky tests, environment errors and unclear failures are never proof: they are couldn't check." width="100%">
</picture>

## A receipt

Every check writes one, in `.git/falsifiable/receipts/`, so it is never
committed by accident. `falsifiable receipt --pr` prints it ready to paste
into a pull request:

```markdown
### falsifiable: proven

_a touched test fails without the change and passes with it._

| Test | Before the change | After |
|---|---|---|
| `tests/test_calc.py::test_total` | red: behaviour: assert 0 == 3 + where 0 = total([1, 2]) | green |

1 behaviour proof, 0 weak, 0 broken, 0 flaky. Base b027edd, head 06d20e2 (working tree).
Scope: the 1 touched test only; the rest of the suite was not run.
Base: the snapshot at session start (b027edd).
The change is everything that differs from the base, whoever made it.

Repeat locally: `falsifiable check --base b027eddc27b3`
```

The scope line is always there: "0 broken" is about the touched tests, not
the rest of your suite.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/board-dark.png">
  <img src="docs/images/screens/board-light.png" alt="The falsifiable board: '13 of 23 changes this month were proven by their tests', 24 checks in 30 days, a strip of coloured bars for the last checks (green proven, red proves nothing or breaks tests, amber no tests or couldn't check), and the latest checks with their verdicts: proven, not proven, refactor behaviour kept, no tests" width="100%">
</picture>

*`falsifiable board`: one local HTML page built from the receipts. Every
check, its verdict, and the tests that prove nothing.*

## Verdicts

| Verdict | Means | Sends the agent back |
|---|---|---|
| **proven** | A touched test fails without the change and passes with it | no |
| **proven (weak)** | It fails before only because a name or snapshot the change adds is missing | no |
| **not proven** | The touched tests pass with and without the change | once |
| **breaks tests** | A test that passed before the change fails after it | once |
| **tests failing** | A test the agent added or edited fails | once |
| **unverified** | A test was skipped, weakened, emptied or excluded, or CI was told to ignore failures | once |
| **refactor, behaviour kept** | A declared refactor kept every touched test green | no |
| **tests only** | Only tests changed, and they pass | no |
| **no tests** | Source changed and no test was touched | no (opt in with `nudge_on_no_tests`) |
| **couldn't check** | The check couldn't decide; nothing is claimed | never |
| **skipped** | Nothing to prove: docs, images, inert files | never |

The agent is sent back **at most once per turn**, never when its turn ends
with a question, and never while the base is uncertain (for example after
you pulled other people's commits mid-session).

## Install

### Claude Code

```text
/plugin install falsifiable --marketplace alenjosesr/falsifiable
```

On older Claude Code versions, add the marketplace first:

```text
/plugin marketplace add alenjosesr/falsifiable
/plugin install falsifiable@falsifiable
```

Then, in each repository you want checked:

```text
/falsifiable trust
```

falsifiable runs your tests with your permissions, outside the agent's
permission prompts, so it runs nothing until you trust the repository. It
needs `python3` 3.9 or newer on your `PATH` and finds your project's
interpreter in `[tool.falsifiable] python`, `$VIRTUAL_ENV`, `.venv/` or
`venv/`.

### Command line and CI

```bash
uvx --from git+https://github.com/alenjosesr/falsifiable falsifiable check
```

or clone it and run `bin/falsifiable`, which needs nothing installed. In CI,
check the pull request against its base and fail the job on a verdict that
would send an agent back:

```yaml
- uses: actions/checkout@v4
  with: { fetch-depth: 0 }
- run: uvx --from git+https://github.com/alenjosesr/falsifiable falsifiable check --base origin/${{ github.base_ref }} --strict --full
```

`--full` also runs the rest of the suite on the head, so a test the change
broke anywhere is **breaks tests**; failures the base already had are left
out. It is the right default for CI, where minutes are cheap.

Add `--install-base` when the change bumps dependencies: the base then runs on
its own versions, installed with your `install_command` (or `uv sync --frozen`
when there is a `uv.lock`) into a separate environment.

## Commands

| In Claude Code | What it does |
|---|---|
| `/falsifiable` | The current mode and the last verdict; switches back on if it was off |
| `/falsifiable off` · `report` · `nudge` · `on` | Change the mode for this session |
| `/falsifiable off --project` | Change the repository's default, in the config, visible in review |
| `/falsifiable trust` | Allow tests to run in this repository |
| `/falsifiable board` | Write and open the board |

| On the command line | What it does |
|---|---|
| `falsifiable check [--base REF] [--strict] [--json] [--full]` | Check the working tree against a base (default: the merge base with the default branch) |
| `falsifiable check --install-base` / `--base-python PATH` | Give the base run the base's own dependencies, in a separate environment |
| `falsifiable receipt [--pr]` | Print the latest receipt; `--pr` makes it safe to paste |
| `falsifiable board [--all] [--no-open]` | The board for this repository, or every repository on this machine |
| `falsifiable stats` | Verdict counts for this repository |
| `falsifiable status [--json]` | The last verdict, this month's proof rate, the mode and trust: what the band shows |
| `falsifiable declare refactor "why"` | Declare the change a refactor: green on both reads as behaviour kept |
| `falsifiable trust` | Same as `/falsifiable trust` |

**Modes:** `off` does nothing; `report` writes receipts and never sends the
agent back; `nudge` (the default) sends it back once; `strict` is nudge plus
a non-zero exit from `falsifiable check --strict`. `FALSIFIABLE=off` in the
environment switches it off for one process.

## Configuration

Optional, in `[tool.falsifiable]` of `pyproject.toml` or in `falsifiable.toml`.
A package's own config wins over the repository root's.

```toml
[tool.falsifiable]
mode = "nudge"              # off, report, nudge, strict
python = ""                 # interpreter for the tests; else $VIRTUAL_ENV, .venv/, venv/
test_command = ""           # a prefix for the run, e.g. "uv run --frozen --offline"
junit_command = ""          # any other runner: a command that writes JUnit XML to {junit}
build_command = ""          # rebuilds generated files (protobuf, Cython) in each tree
install_command = ""        # installs the base's dependencies into a separate environment
base_python = ""            # an interpreter that already has the base's dependencies
overlay = []                # ignored files both trees need, e.g. [".env"]
timeout_seconds = 120       # for the whole check
nudge_on_no_tests = false   # send the agent back when source changed and no test did
cache_max_gb = 5            # size cap for the worktrees
extra_test_patterns = []    # files to treat as tests, on top of the defaults
```

Settings are read from git, never from an ignored file, and a change to the
settings inside the change being checked is itself a finding: an agent can't
make its own check pass by editing the config.

### Any language, through JUnit XML

pytest gets the full treatment: only the touched tests run, and every
failure is classified. For any other runner that writes JUnit XML, set
`junit_command` and the whole suite runs on both sides instead:

| Runner | `junit_command` |
|---|---|
| Node's built-in runner | `node --test --test-reporter=junit --test-reporter-destination={junit}` |
| Vitest | `npx vitest run --reporter=junit --outputFile={junit}` |
| Jest, with `jest-junit` | `JEST_JUNIT_OUTPUT_FILE={junit} npx jest --ci --reporters=jest-junit` |
| Go, with `gotestsum` | `gotestsum --junitfile {junit} ./...` |

`{junit}` is a file or a folder of files. A test that fails an assertion
before the change and passes after it is **proven**. A test that errors
before the change, for example because the old code doesn't compile against
the new test, is **couldn't check**, never a proof. Deciding tests are rerun
on both sides, and a run of the plain base tells a new failing test
(**tests failing**) from one that was already red. The command runs through
`/bin/sh` in the package folder, so put the settings in `package.json` under
`"falsifiable"` or in `falsifiable.toml`.

## How it compares

| | What it checks | When | falsifiable's difference |
|---|---|---|---|
| [Probity](https://github.com/nizos/probity) (formerly TDD Guard) | The *process*: a model judges every write against the session so far, and blocks code before a failing test | Every edit | falsifiable checks the *result* by running it, once per turn, however the code was written, with no model and nothing sent anywhere. The two can run together. |
| [agent-roast](https://github.com/Nari-Ab/agent-roast) | Weakened tests and CI gates, from the diff, in many agents | At the end of a turn, or in CI | It never runs anything, so a new test that passes on the old code looks fine to it. falsifiable runs both sides and has a tampering check of its own. |
| [redgreen](https://github.com/dhitalkamal/redgreen) | Red before, green after, on the whole suite, any runner | In CI, after the PR is open | falsifiable runs while the agent can still fix it, catches weakened tests, and tells a real failure from a missing import. `--full` and `junit_command` give it the whole suite and any runner too. |
| [Superpowers](https://github.com/obra/superpowers)' verification skill | Tells the agent to show fresh evidence | When the agent remembers | falsifiable produces the evidence itself, outside the agent. |
| Mutation testing | Whether tests catch injected bugs in the changed lines | Minutes per run | The strongest signal, and too slow for every turn; a `--deep` mode is on the roadmap. |

## Security and privacy

- **Nothing leaves your machine.** No network, no model, no telemetry. The
  only exception is an `install_command` you configure.
- **Trust per repository.** No tests run until you run `/falsifiable trust`
  or `falsifiable trust`. The snapshot hooks still run before that, because
  they only write git objects.
- **Your working tree is never written to.** Runs happen in worktrees in a
  private `0700` cache folder, reset before and after every check, behind
  guards that refuse to touch anything that isn't falsifiable's.
- **Escaped everywhere.** Test names and failure messages come from the code
  under test, so the receipt, the board and the PR text escape them, cut
  them short and neutralise `@mentions`. The board has no scripts and a
  `default-src 'none'` content security policy.
- **Snapshot refs hold uncommitted work.** `refs/falsifiable/*` include
  untracked files; a normal push never sends them, `git push --mirror`
  would. They expire after 7 days.
- **Not tamper-proof.** An agent with a shell can edit receipts or switch
  falsifiable off from the shell; that switch is recorded in the next
  receipt. It can also pass the band's hidden flag, which records the switch
  as yours. The trusted version is a CI run from your default branch's
  configuration.

See [SECURITY.md](SECURITY.md) to report a vulnerability.

## What it won't check

Each of these is answered with **couldn't check** and the reason, never a
guess: submodules, Git LFS objects that aren't local, partial, sparse and
shallow clones (shallow works with an explicit `--base`), bare repositories,
read-only git folders, test IDs built from absolute paths, and Windows for
the hooks. A Vitest or Jest package without `junit_command` gets
**couldn't check** until their own runners arrive in 0.2.

## FAQ

**Does it run my whole test suite?** Not by default: with pytest, only the
test files the change touched, plus the existing tests of the changed files
when you declare a refactor. `--full` adds the rest of the suite on the head,
and `junit_command` always runs the whole suite. The receipt always says
which.

**Does it work with JavaScript, Go or Java?** Yes, through `junit_command`
(see [Any language](#any-language-through-junit-xml)). The tampering check
reads Jest, Vitest and `node:assert` tests, and CI files for any language.

**My change is a refactor. Will it nag?** Green on both is exactly right for
a refactor. Declare it with `falsifiable declare refactor "why"` and the
verdict is **refactor, behaviour kept**. The receipt quotes your reason, so a
reviewer sees it was a claim.

**How long does a check take?** Two runs of the touched tests, plus reruns of
the deciding ones. Usually a few seconds; an unchanged tree is never checked
twice.

**What if my dependencies changed?** By default the base runs on the head's
installed packages, and a version bump can't produce **not proven**: it
becomes **couldn't check** with a hint. Set `install_command` or use
`--install-base` in CI to give the base its own.

**Does it work with other agents?** The CLI works with any of them. The
Codex adapter and Cursor follow; the engine already has everything they need.

## Roadmap

- **0.1** (this release): the engine and CLI for pytest, any other runner
  through JUnit XML, `--full`, the Claude Code plugin, receipts, the board,
  the evaluation harness.
- **0.2:** Vitest and Jest runners that run only the touched tests and
  classify failures; the Codex and Cursor adapters; the Claude Code band;
  the GitHub Action with a PR comment.
- **Later:** a `--deep` mutation mode on changed lines; before-and-after
  runs for eval suites.

The design, with every decision and the review history, is in
[ADR 0001](docs/adr/0001-falsifiable.md) and [docs/design](docs/design/).

## Project layout

```text
falsifiable/
├── .claude-plugin/       plugin.json, marketplace.json, icon: the repository root is the plugin
├── hooks/hooks.json      SessionStart, UserPromptSubmit and Stop hooks, and the band
│   └── band/             the band above the prompt (a Claude Code hooks module)
├── commands/             /falsifiable
├── skills/falsifiable/   what the agent is told about verdicts and refactors
├── bin/falsifiable       runs the engine from a checkout, nothing installed
├── src/falsifiable/      the engine: snapshot, worktrees, runs, classification, verdicts
│   ├── reporters/        the pytest plugin that records each test's facts
│   └── assets/           the logo and the board template
├── eval/                 the evaluation harness for real pull requests
├── tests/                unit tests and end-to-end projects, one per verdict
├── scripts/              diagrams and screenshots for this README
└── docs/                 ADR, design notes, images
```

## Contributing

Bug reports with a receipt attached are the most useful thing you can send.
See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup: `make test`
runs everything, with no network and nothing to install beyond `uv`.

## Licence

[Apache 2.0](LICENSE).
