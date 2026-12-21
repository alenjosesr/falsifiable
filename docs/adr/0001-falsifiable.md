# ADR 0001: falsifiable, proof that a change does what it claims

- **Status:** Proposed
- **Date:** 2026-12-21
- **Revised:** 2026-12-21, after nine review rounds; the record of each
  round is in [the review history](0001-review-history.md)
- **Owner:** Alen Joses R
- **Decides:** what falsifiable is, how it proves a change, how it plugs into
  Claude Code, Codex and Cursor, and what the first release includes

## 1. Summary

falsifiable is a plugin for AI coding agents. When the agent says it is done,
falsifiable runs the tests the agent added or changed **on the code before the
change and on the code after it**. A test that fails before and passes after
is proof that the change does something the test checks. A test that passes
on both is not proof of anything, however green it looks.

The answer is a short receipt with a verdict, such as **proven**, **not
proven**, **breaks tests** or **couldn't check** (section 6.7 has them all),
and the exact tests and commands behind it. When the tests prove nothing,
break, fail or were tampered with, the agent is sent back once with the
reason (section 8 lists exactly when); uncertain cases are reported, never
nudged. Every verdict comes
from running the project's own tests. No model decides anything.

The name comes from Karl Popper: a claim is scientific only if some result
could show it to be false. A test is evidence for a change only if it could
fail without that change.

## 2. Context

### 2.1 The problem

Coding agents now write a large share of committed code, and the people who
merge it don't trust it:

- In Sonar's 2026 State of Code survey, 96% of developers don't fully trust
  AI-written code, yet only 48% always check it before committing.
- Qodo's 2026 report ranks reviewing and validating AI-generated code as the
  top bottleneck to faster delivery.

Agents' own claims of success are a weak signal:

- Agents say "all tests pass" without running them. This is common enough
  that several community tools exist only to catch it (TruthGuard,
  touchstone, laravel-ai-verify).
- Agents include test changes in only 49.6% of the agent PRs that change code
  under test, and in Python, 64.8% of agent PRs have no changed line run by
  any existing test ("Test Coverage Analysis of Agentic Pull Requests",
  arXiv 2607.18057).
- A study of 86,156 test patches from five agents found weak or no explicit
  checks in 80.2% of them ("All Smoke, No Alarm", arXiv 2606.18168).
  Evidence here is mixed: another study rated agents' assertions nearly as
  strong as humans' (85.4% vs 88.1% strong) but found more flakiness risk
  (arXiv 2607.12068).

A green test run shows the code runs. It does not show that the tests check
the change. The cheapest reliable way to know is to run the new tests on the
old code: if they still pass, they don't test the change.

### 2.2 Who it is for

| Person | Question falsifiable answers |
|---|---|
| Software engineer using an agent | "Did the agent actually fix it, or just make the tests green?" |
| Reviewer of an agent's pull request | "Can I trust these tests, or must I check everything by hand?" |
| Tech lead or architect | "Are agent changes in this repo backed by evidence, and how often not?" |
| AI engineer (later phases) | "Did my prompt or model change make the evals better or worse, and where?" |

### 2.3 What exists already

| Project | What it does | Gap falsifiable fills |
|---|---|---|
| Probity (nizos/probity, about 260 stars), formerly TDD Guard (about 2,400 stars) | Checks every file write and shell command and blocks production code until a failing test has been seen in the session; the TDD rule is judged by a model reading the transcript, by default. Never runs tests. Claude Code, Codex, Copilot CLI | Enforces a TDD *process* on every write; it does not prove the finished change, and it blocks hard in code with few tests |
| Superpowers' `verification-before-completion` skill (obra/superpowers, about 341k stars) | Tells the agent not to claim success without fresh evidence | Instructions only; nothing checks that the agent followed them |
| Claude Code's built-in `/verify` | Runs the app to confirm a change works, when asked | Model-driven and Claude Code only; no repeatable before-and-after proof |
| TruthGuard | Hooks that check exit codes, phantom edits and dangerous commands, and run the suite on head before a commit | Checks that commands ran and tests pass, not that tests prove the change |
| redgreen (GitHub Action) | The same red-then-green check on the whole suite, any runner through JUnit XML, with flaky retries | Runs in CI after the PR is opened; the agent never sees it while working; no tampering check |
| agent-roast (Nari-Ab/agent-roast) | Static diff rules for weakened tests, lenient CI gates, self-mocking tests and skips, as a Stop hook in eight agents, a pre-commit hook and a PR Action | Never runs anything, so it can't see a test that passes on the old code |
| Veris, windtunnel, echoproof | Behavioural diffs between two versions | Early projects; general behaviour diffs, not a proof verdict |

The idea is not new. What is missing is a fast, local, deterministic check
that runs **inside the agent's loop**, runs the tests on both sides rather
than reading the diff or the transcript, and leaves a receipt a reviewer can
trust. A code-level comparison (2026-12-21) found no Claude Code or Codex
plugin that does this; the closest, redgreen, runs only in CI, and
agent-roast, whose weakening rules informed 6.4, never runs a test. Most projects above have
very few users, which means either an open gap or weak demand. Section 13
tests demand before the build gets large.

### 2.4 Position

Probity is the closest project and the one people will compare against.
The difference is what each one checks:

| | Probity | falsifiable |
|---|---|---|
| Checks | The process: a failing test before code, on every write | The result: the finished change, once, when the agent says it is done |
| Decided by | A model reading the transcript, for the TDD rule | Running the project's tests only |
| Workflow | The agent must work test-first | Any workflow, including tests written after the code |
| Code with few tests | Blocks most edits | Reports "no tests" and lets the agent stop |
| Output | A block message to the agent | A receipt a reviewer can paste into a pull request, and a CI check |

In one line: **Probity makes the agent do TDD; falsifiable proves the result,
however the code was written.** The two can run together. falsifiable does
not compete on process rules and does not add any.

## 3. Decision

Build falsifiable as:

1. **One engine**: a Python package with no installed dependencies (12) that takes a repository, a
   base and a change, and returns a verdict and a receipt.
2. **Thin adapters** for the end-of-turn hook of Claude Code and Codex in
   0.1, and Cursor in 0.2, each a few dozen lines that translate the host's
   JSON to and from the engine.
3. **A CLI** (`falsifiable check`) that does the same by hand or in CI.

The first release proves **bug fixes and features with tests** in **Python
(pytest)** and **TypeScript or JavaScript (Vitest, Jest)**. It runs locally,
makes no network calls of its own (an `install_command` the person sets
may) and no model calls, and defaults to a mode that sends the agent
back once and never blocks the person.

**Amended for 0.1 (2026-12-21).** 0.1 ships the Claude Code adapter only,
with Codex and Cursor in 0.2. Python (pytest) gets the full per-test
procedure; every other runner, Vitest and Jest included, is checked through
its JUnit XML report (`junit_command`): the whole suite on both sides, a
`<failure>` on the base counted as a proof and an `<error>` as couldn't
check. Dedicated Vitest and Jest runners, touched tests only, arrive in 0.2.
`--full` adds the rest of a pytest suite on the head, to catch a change that
breaks a test it didn't touch.

## 4. Goals and non-goals

### Goals

- **Repeatable.** The same repository state gives the same verdict. Flaky
  tests are the exception: deciding tests are rerun and a disagreement is
  reported as flaky, but a test that flakes rarely can still slip through a
  single rerun (section 6.5).
- **Honest.** "Couldn't check" is a first-class answer. It never reports
  proof it doesn't have.
- **Fast.** The median check finishes in under 10 seconds, the 90th
  percentile is measured and reported (section 13), and no check holds up
  the agent for more than the configured time limit (default 120 seconds).
- **Hard to game.** Deleting, skipping or weakening tests is reported, not
  rewarded.
- **Same behaviour in every host.** The engine owns every decision; adapters
  only translate.
- **Easy to trust.** Small, readable, nothing to install beyond the plugin,
  Apache-2.0.
- **Easy to switch off and on.** One command, per session by default
  (section 8.1).
- **Visible.** A local HTML board, and from 0.2 in Claude Code a band above
  the prompt, show what falsifiable found (section 9.1).

### Non-goals (first release)

- Judging whether the change is *good* or matches the request. That needs
  judgement; falsifiable only reports evidence.
- Writing tests for the agent.
- Mutation testing or coverage reports. Both are useful and both are too slow
  to run at the end of every turn.
- Running services, databases or browsers the tests need. If the project's
  own test command can't run, the answer is "couldn't check".
- Hosting anything. No server, no account, no upload.

## 5. Terms

| Term | Meaning |
|---|---|
| **Base** | The code before the change (section 6.1 says which commit) |
| **Head** | The code after the change: the working tree as the agent left it |
| **Touched tests** | Test files the change adds, modifies or deletes, including snapshot files (section 6.3) |
| **Changed test** | A test function or case in a touched file that the change adds or whose body it changes |
| **Head-only test** | A test ID that appears in the head run but not in the base run, although its file ran on both (section 6.5.3) |
| **Red** | A test fails |
| **Green** | A test passes |
| **Proof** | A touched test that is red on the base with head's tests, and green on head, for a reason the engine understands; the exact rule is row 8 of the table in 6.5.4, with the failure kinds of 6.6 |
| **Receipt** | The verdict, the evidence behind it, and the commands to repeat it |

## 6. How a check works

```text
agent says "done"
      |
  [host Stop hook] --> adapter --> engine
                                     |
   1. find the base and the change   |
   2. find touched tests             |
   3. tampering check ---------------+--> unverified
   4. nothing to prove? ------------ +--> skipped (no source or tests)
   5. run touched tests on head      |
   6. run them on base + head tests  |   (the session's base worktree)
   7. rerun deciding tests           |
   8. unchanged tests red on head:   |
      run on the plain base          |
   9. verdict + receipt              |
                                     v
      adapter <-- verdict ---------- +
         |
   turn ended in a question,  -> report only, let the agent stop
   or didn't complete (7)
   otherwise: section 8 says which verdicts send the agent back once
```

The base is recorded earlier, by the session-start or first-prompt hook
(section 6.1), before the agent edits anything.

### The decisions in section 6, in short

- **The base** is a snapshot of the working tree taken by a session-start
  hook, before the agent edits anything, so the person's uncommitted work
  is never blamed on the agent and an agent's mid-session commit is still
  checked (6.1).
- **Two equal worktrees.** Both runs happen in worktrees falsifiable owns,
  never in the person's tree, and they differ only by the source part of
  the change, plus the dependency files when those changed; the base run uses the head's tests and helpers (6.5).
  The base's own dependencies, when used, go into a separate environment,
  never the person's (6.5.1).
- **Tampering first.** Added skips, always-true assertions, edited
  expected values and runner config that excludes tests are found before
  anything else; in a change that touches only tests, any weakening counts
  (6.4).
- **Each test gets one class** from a first-match table: proof, green on
  both, breaks tests, tests failing, still failing or couldn't check (6.5.4).
  A failure only counts as proof when its cause is understood: an assertion
  or the project's own code is **behaviour** proof; a name the change adds,
  or a snapshot the change wrote, is **weak** proof; anything unclear claims
  nothing (6.6).
- **One verdict per package** from a fixed procedure: **unverified**,
  **skipped**, **couldn't check**, **breaks tests**, **tests failing**, **no
  tests**, **proven**, **proven (weak)**, **tests only**, **refactor,
  behaviour kept** or **not proven**; across packages, problems come first
  (6.7).
- **Refactors are declared, not guessed**, and are checked against the
  existing tests of the changed files (6.8, 6.9). **No tests** is reported,
  not nudged, by default (6.9).
- **What it can't check** (submodules, LFS, sparse or shallow clones and
  more) is answered with **couldn't check**, never a guess (6.10).

### Where the details are

The rules behind each step are kept in design files next to this ADR. They
keep this ADR's section numbers, so cross-references work in every file.

| Sections | File |
|---|---|
| 6.1 Base and change; 6.5 Running the tests, 6.5.1 dependencies, 6.5.2 imports, 6.5.5 worktrees; 6.10 What it won't check | [base-and-runs.md](../design/base-and-runs.md) |
| 6.2 Anything to prove; 6.3 Touched tests, 6.3.1 monorepos; 6.4 Tampering; 6.5.3 File-level results; 6.5.4 Outcomes and the classification table; 6.6 Failure kinds; 6.7 Verdicts; 6.8 Refactors; 6.9 No tests | [verdicts.md](../design/verdicts.md) |
| 7 Hooks; 8 Modes, 8.1 on and off; 9 Receipt, 9.1 board and band; 10 Configuration | [hosts-and-receipts.md](../design/hosts-and-receipts.md) |
| 13 The evaluation, in full | [evaluation.md](../design/evaluation.md) |
| 16.2 Phase 1 implementation checklist | [phase-1-checklist.md](../design/phase-1-checklist.md) |
| What each review round changed | [0001-review-history.md](0001-review-history.md) |

## 7–10. Hosts, modes, receipts and configuration

The decisions, in short. The details are in
[hosts-and-receipts.md](../design/hosts-and-receipts.md).

- **Hosts (7).** The engine runs from each host's end-of-turn hook: Claude
  Code and Codex in 0.1, Cursor in 0.2. Two more hooks record the base at
  session start (6.1). The agent is sent back at most once per turn, never
  after a turn that ends in a question or didn't complete, and a crash or
  time-out never fails the session.
- **Modes (8).** `off`, `report`, `nudge` (the default) and `strict`. Only
  **not proven**, **breaks tests**, **tests failing** and **unverified**
  send the agent back, plus **no tests** when a team opts in. `strict` is
  for pre-commit and CI.
- **On and off (8.1).** `/falsifiable off`, `report`, `nudge` and `on`, for
  the session by default; the person decides, and every switch is shown in
  the receipt.
- **Receipt (9).** Markdown and JSON inside `.git`, always with a line
  saying which tests it covers. A local HTML board ships in 0.1 and a
  Claude Code band in 0.2; both only read receipts (9.1).
- **Configuration (10).** Optional, in `pyproject.toml`, `falsifiable.toml`
  or `package.json`.

## 11. Security and privacy

- **It runs tests the agent wrote, outside the host's permission prompts.**
  An agent normally needs the person's approval, or a sandbox, to run a
  command. A hook runs as the person, without either. Codex runs agent
  commands in a sandbox with no network by default, so falsifiable running
  the same tests outside it would give agent-written code more power than
  the agent has. So:
  - **Per-repository trust.** falsifiable runs no tests in a repository
    until it has been trusted, with `/falsifiable trust` or `falsifiable
    trust`; until then the receipt says *"not trusted: run /falsifiable
    trust"*. The snapshot hooks still run, because they only write git
    objects and run no project code, so the first session after trusting
    still has a certain base. Trust is
    recorded outside the repository (`~/.local/state/falsifiable/`), keyed
    by its path, and like a mode switch (8.1) it is recorded as "by the
    person" or "from the shell".
  - **Phase 2 checks, per host,** whether hooks already run inside the
    host's sandbox, and runs the tests in an equivalent one where the
    platform allows it (no network; writes limited to the worktrees and a
    temporary folder). Until then, the trust step and this section say
    plainly that the tests run with the person's permissions.
  - It does not make an untrusted repository safe.
- **No network, no model, no telemetry.** Nothing leaves the machine.
  The one exception is a command the person configures: an
  `install_command`, or `--install-base` in CI, may download packages.
- **The worktrees live in a private cache folder** (`0700`), are reset
  before and after every check behind the guards in section 6.5.5, and are
  removed with their last lease, after 7 days, or over the size cap.
- **Runner output is parsed as data.** falsifiable reads its own reporters'
  JSON, not free-form output. Test names and messages are escaped wherever
  they are shown (receipt, board, pull request).
- **Receipts can contain test names and failure messages**, which may include
  data from the code. They stay in `.git` and are only shared if the person
  pastes them. The board carries the same data and the same rule: it is a
  local file, escapes every test name and message it shows, and loads
  nothing from the network.
- **Snapshot refs hold uncommitted work.** `refs/falsifiable/*` point at
  commits that include untracked files from the person's tree. A normal
  push never sends them, but `git push --mirror` would. The README and the
  receipt's help text say so, and the refs expire after 7 days (6.1).
- **Not tamper-proof.** An agent with shell access can edit falsifiable's
  config, its receipts or the hook. The goal is to catch shortcuts and honest
  mistakes, not to stop an adversary. A CI run of `falsifiable check
  --strict --install-base` from the default branch's configuration is the
  trusted version.

## 12. Packaging and layout

```text
falsifiable/
  src/falsifiable/        the engine: git, discovery, runners, verdict, receipt
    runners/pytest.py
    runners/vitest.py
    runners/jest.py
    reporters/            falsifiable_pytest.py (pytest plugin), jest.js,
                          vitest.js: per-test JSON (6.5.4); no packages
    cli.py
  plugins/
    claude/               .claude-plugin/plugin.json, hooks/hooks.json
    codex/                plugin manifest, hooks.json
    cursor/               .cursor-plugin/plugin.json, hooks.json (0.2)
    claude/band/          the optional band: a small TypeScript UI module
                          that reads the latest receipt (section 9.1)
    (each)                skills/falsifiable/SKILL.md: tells the agent what
                          the check does and that `declare refactor` exists;
                          commands/falsifiable: the `/falsifiable` command
  tests/
    fixtures/             small repos, one per verdict and per runner
  docs/adr/
```

- **Python 3.9 or newer** for the engine, the CLI and the board, because
  3.9 is the `python3` macOS ships, and hooks run with whatever Python the
  person has. Standard library only, with one exception: `tomli` (MIT,
  pure Python, a single small package) is vendored and used only when the
  standard library's `tomllib` (3.11 or newer) is missing, because the
  engine must read `pyproject.toml` (6.2, 6.5, 10). Hosts already need
  Python or Node; Python avoids a build step and is easy to read.
- **The pytest reporter is separate from the engine.** It runs in the
  project's interpreter, supports Python 3.8 or newer (6.5.4), imports
  nothing from the engine, and its folder, the one put on `PYTHONPATH`,
  holds only the reporter, so the vendored `tomli` and engine modules can't
  shadow the project's own packages.
- **The band is not Python.** It is TypeScript, because that is what
  Claude Code's UI modules run, and it is optional (9.1).
- Each plugin folder carries a copy of the engine, checked identical by a
  test, because hosts copy plugin folders on install.
- **Versioned state.** Session files, receipts and cache entries carry a
  format version. Two plugin copies of different versions can share one
  repository (for example Claude Code and Codex in the same checkout); a
  reader that meets a newer format than it knows ignores that file and says
  so, rather than misreading it.
- Also published to PyPI as `falsifiable`, so `uvx falsifiable check` works in
  CI without a plugin.

**Amended for 0.1 (2026-12-21).** The first release ships one host, so the
repository root is the Claude Code plugin (`.claude-plugin/`, `hooks/`,
`commands/`, `skills/`, `bin/falsifiable`) and the engine stays in
`src/falsifiable/`, with no per-host copies to keep identical. Runners are
one module (`pytest_runner.py`) until Vitest and Jest arrive in 0.2. The
`plugins/<host>/` layout above, and the identical-copy test, apply once a
second host needs its own folder. Until 0.1 is on PyPI, CI uses
`uvx --from git+https://github.com/alenjosesr/falsifiable falsifiable check`.

## 13. Proving it is worth building

Before any adapter is built, phase 1 runs the engine and CLI on real,
merged, agent-written bug-fix pull requests: at least 150 public Python ones
left after every exclusion, chosen by a written rule before anything runs.
It measures two things:

- **Is the problem real?** The share of pull requests whose changed tests
  all pass on both sides, before and after the fix, measured by an independent script
  that shares no code with the engine. Below about 1 in 10, the project
  stops or changes direction.
- **Is the tool accurate?** False **not proven** under 5%, **couldn't
  check** under 20%, and "proven" where a hand label says the test doesn't
  check the fix under 10%. Phase 2 starts only when these are met; missing
  only the last one changes the receipt's wording instead.

Every rule that decides the number errs toward a lower rate, the safe
direction. The same number, with the dataset, labels and script published,
is the launch headline. The procedure, harness, targets and funnel are in
[evaluation.md](../design/evaluation.md).

**Amended for 0.1 (2026-12-21).** The owner chose to build the Claude Code
adapter alongside the engine, before the 150-pull-request numbers exist,
so the gate above did not decide whether phase 2 started. The harness in
`eval/` is built and tried on a handful of pull requests; the full run and
its published numbers still decide what is said at launch, and whether the
project changes direction.

## 14. Alternatives considered

| Alternative | Why not (for now) |
|---|---|
| A skill that tells the agent to verify | Already exists (Superpowers); nothing checks it was followed |
| A model that judges the tests | Not deterministic, costs tokens, and the agent's own model shares its blind spots |
| CI only, like redgreen | Too late: the agent has finished and the person is reviewing. falsifiable also has a CI mode |
| Mutation testing of the changed lines | Strongest signal, but minutes per check. A later opt-in `--deep` mode |
| Coverage of the changed lines | Shows code ran, not that it was checked |
| A general behavioural diff of the whole app | Needs recorded inputs and running services; a later phase builds on the same before-and-after engine |
| Node or Go for the engine | Python is already present for most users and needs no build; startup time is small next to test runs |

## 15. Consequences

**Good**

- Reviewers get evidence instead of a claim, in one table.
- Agents get a concrete reason to write tests that matter, while they can
  still fix them.
- The same engine later serves CI, AI evals and architecture checks.

**Costs and risks**

| Risk | Mitigation |
|---|---|
| Slow test suites | Only touched files; time limit; "couldn't check" instead of waiting |
| Flaky tests | One rerun of deciding tests; flaky never counts as proof |
| Tests that need services | Reported as couldn't check, with the error |
| False alarms annoy people | `nudge` by default, at most once per turn, clear reasons, a `report` mode; refactors can be declared (6.8); **no tests** only reported by default (6.9) |
| The base run imports the head's code through an editable install or workspace link, giving false "not proven" | Worktree source first on the import path, a check that the import resolves inside the worktree, fixtures per layout (6.5.2) |
| The base is taken after the agent already committed | Base snapshot from a session-start hook (6.1) |
| Seen as a copy of Probity | Position on result, not process (2.4); work alongside it; never add process rules |
| An agent declares every change a refactor to avoid the nudge | The declaration is quoted in the receipt as a claim; breaks tests and tampering still apply; `falsifiable stats` shows how often each repo declares |
| An agent passes by changing only tests: skipping, weakening or deleting them | Tampering runs before the skip decision and covers deleted files and rewritten snapshots (6.2, 6.4) |
| A new test that fails on head hides behind another test's proof | Any changed test red on head is **tests failing** (6.7) |
| The two runs differ by more than the change (ignored files, caches, generated modules), giving a false proof | Both runs in engine-owned worktrees that differ by exactly the source change; an `overlay` for ignored files, copied to both; environment errors are never proof (6.5, 6.6) |
| Hooks run agent-written tests without the host's permission prompt or sandbox | Per-repository trust; per-host sandbox check in phase 2 (11) |
| One broken helper makes many tests look like proof | File-level errors map back to tests; helper failures are couldn't check; missing-code proof counts once per file (6.5.3) |
| The agent is sent back for asking a question | Turns that end in a question or don't complete are only reported (7) |
| Users remember one false alarm more than ten correct proofs | Few verdicts nudge (8); uncertain cases are couldn't check, not not proven; the false-alarm rate is a measured target (13) |
| Host hook formats change | Pinned adapter tests; small adapters |
| Built-in features overtake it, or a host ships its own "run the new tests on the old code" check | Stay deterministic, cross-host and CI-ready; compete on in-loop corrections that measurably produce better tests (13), and on the receipt and board |
| Low demand | Section 13 decides before the large work |

## 16. Roadmap

| Phase | Scope |
|---|---|
| 0 | This ADR; the evaluation set of real pull requests |
| 1 | Engine and CLI for pytest: the two equal worktrees with their guards, lock and hook settings (6.5, 6.5.5; no background build or leases yet), interpreter discovery and the shared runner config (6.5), the verdict procedure and its exhaustive test (6.7), package grouping with the covered and test-only rules (6.3.1), the separate base environment and `--base-python` (6.5.1), the pytest reporter plugin and isolation settings (6.5.4), the import check (6.5.2), file-level error mapping (6.5.3), failure classification (6.6), flaky reruns on both sides, tampering (6.4), detection of what it won't check (6.10); the evaluation harness (13); run on the 150 Python pull requests; publish the result |
| 2 | Claude Code adapter: the two snapshot hooks (6.1), the background worktree build, leases and eviction (6.5.5), per-repository trust and the sandbox check (11), question-turn handling (7), receipts, `declare refactor`, `falsifiable receipt --pr`, `/falsifiable` on and off (8.1); the in-loop measurement (13) |
| 3 | Vitest and Jest, with their reporter files (6.5.4); Codex adapter; `falsifiable stats`; the small board (9.1); the 150 TypeScript pull requests (13); 0.1 release |
| 4 | GitHub Action wrapper of `falsifiable check --strict --install-base` (6.5.1, 8); PR comment |
| 0.2 | Cursor adapter (7); Node workspace re-linking (6.5.2); the full board and the Claude Code band (9.1), once 0.1 has users |
| Later | Go and Rust runners; `--deep` mutation mode on changed lines |
| Later | **AI engineers:** the same before-and-after run for eval suites: score, cost and latency per case, before and after a prompt or model change |
| Later | **Architects:** before-and-after diffs of public APIs, database schemas and dependencies, checked against rules kept in the repository |

### 16.1 Reaching users

- **The receipt in the pull request is how the tool spreads.** Every pull
  request that carries a falsifiable receipt shows the tool to its
  reviewers. So `falsifiable receipt --pr` comes in phase 2, not later: it
  adds the latest receipt to the current branch's pull request description
  through `gh`, between marker comments so a rerun replaces it, with a
  one-line link to the project. It only runs when the person or agent calls
  it, never from a hook. Before posting, it makes the receipt safe for a
  pull request: test names and messages in code spans, no raw HTML,
  `@mentions` neutralised, long messages truncated.
- **`falsifiable stats`** reads the receipts in `.git/falsifiable` and
  prints, per week: checks, the share proven, not proven, no tests and
  declared refactors. It answers the tech lead's question in section 2.2
  with no server. **`falsifiable board`** shows the same as a page
  (section 9.1); a screenshot of it is the first image in the README and the
  release post.
- **Superpowers.** Its `verification-before-completion` skill tells the
  agent to verify; falsifiable checks that it did. Once 0.1 is out, offer
  the Superpowers maintainers a short mention in that skill, backed by the
  section 13 results.
- **Plugin listings.** Publish to the Claude Code plugin marketplace and the
  Codex plugin list at 0.1, Cursor's at 0.2, and to PyPI for `uvx`.

**What 0.1 is, after the review:** Claude Code and Codex; pytest, Vitest and
Jest; Python projects of any layout and TypeScript projects that aren't
workspaces (workspaces get **couldn't check**); the small board. Cut to 0.2:
Cursor, Node workspace re-linking, the full board and the band. Added to
0.1: the persistent base worktree, question-turn handling and file-level
error mapping. Kept despite the review's suggestion to cut: Jest, because
a small reporter file makes it cheap and it is still widely used, and import matching for
refactors (6.9), because it is one text search.

### 16.2 Phase 1 implementation checklist

In [phase-1-checklist.md](../design/phase-1-checklist.md).

## 17. Open questions

Two questions from the second review are left for phase 2, when the adapter
and real turns exist to measure them. Neither blocks phase 1.

1. **Turns that end in a question (section 7).** Agents often end finished
   work with an offer such as "Want me to also add X?". The rule that such
   a turn is only reported could then switch off most nudges, and an agent
   could trigger it on purpose. Options: count a turn as a question only
   when it ends in "?" *and* nothing changed since the last check; or keep
   the rule if the in-loop measurement (section 13) shows few finished
   turns end in "?". Decide from that measurement.
2. **Helper failures (section 6.5.3).** A new fixture in `conftest.py` that
   uses a new class is the normal way test-first features are written, and
   it makes every test under that `conftest.py` couldn't check, which
   pushes against the 20% target. Option: for test files that don't use
   the failing helper, rerun the base with the base's own version of it.
   Decide once the evaluation shows how often this happens.

Decided:

| Question | Decision | Section |
|---|---|---|
| Monorepos: one runner per package, or a config per package? | One runner per package, found automatically from the nearest `pyproject.toml` or `package.json`; config only to override | 6.3.1 |
| Dependency changes: install the base's dependencies, or keep head's? | Head's locally (no network, fast), with a caveat; the base's in CI with `--install-base`, or locally with `install_command` or `base_python`, always in a separate environment; without them, a dependency-only fix is **couldn't check**, never **not proven** | 6.5.1 |
| Cursor session start: `sessionStart` or the first `beforeSubmitPrompt`? | Both, in every host; the first to run takes the snapshot and the second does nothing. Cursor's ACP mode is not supported | 6.1, 7 |
| Band API: ship the band in 0.1 or 0.2? | 0.2, once 0.1 has users; the board ships in 0.1. Minimum Claude Code version is the oldest one tested, checked at load | 9.1, 16 |
| Refactor test matching: by name, or an import graph? | By name plus test files that directly import a changed module; no graph unless the evaluation shows too many misses | 6.9, 13 |
| No tests touched: nudge every time? | Report only by default; `nudge_on_no_tests` for teams that want it | 6.9 |
| Receipts in pull requests: by hand, or through `gh`? | `falsifiable receipt --pr`, when called by hand | 16.1 |
| Review: what goes in 0.1? | Claude Code and Codex; pytest, Vitest, Jest; no Node workspaces; small board. Cursor, workspace re-linking, the full board and the band in 0.2 | 16.1 |

## 18. References

- Sonar, State of Code Developer Survey 2026:
  https://www.sonarsource.com/blog/state-of-code-developer-survey-report-the-current-reality-of-ai-coding/
- Stack Overflow Developer Survey 2026 press release:
  https://stackoverflow.co/company/press/archive/stack-overflow-annual-developer-survey-ai-trust-conditional/
- Test Coverage Analysis of Agentic Pull Requests: https://arxiv.org/abs/2607.18057
- All Smoke, No Alarm: Oracle Signals in Agent-Authored Test Code: https://arxiv.org/abs/2606.18168
- Beyond Test Presence: https://arxiv.org/abs/2607.12068
- Claude Code hooks reference: https://code.claude.com/docs/en/hooks
- Codex hooks: https://developers.openai.com/codex/hooks
- Cursor hooks: https://cursor.com/docs/hooks
- Agent Plugins and its portability gaps: https://thenewstack.io/agent-plugins-portability-gaps/
- Probity: https://github.com/nizos/probity
- TDD Guard: https://github.com/nizos/tdd-guard
- redgreen: https://github.com/dhitalkamal/redgreen
- TruthGuard: https://github.com/spyrae/truthguard
- Superpowers: https://github.com/obra/superpowers
