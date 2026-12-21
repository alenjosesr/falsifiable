# ADR 0001: falsifiable, proof that a change does what it claims

- **Status:** Proposed
- **Date:** 2026-12-21
- **Owner:** Alen Joses R
- **Decides:** what falsifiable is, how it proves a change, how it plugs into
  Claude Code, Codex and Cursor, and what the first release includes

## 1. Summary

falsifiable is a plugin for AI coding agents. When the agent says it is done,
falsifiable runs the tests the agent added or changed **on the code before the
change and on the code after it**. A test that fails before and passes after
is proof that the change does something the test checks. A test that passes
on both is not proof of anything, however green it looks.

The answer is a short receipt: **proven**, **not proven**, **breaks tests** or
**couldn't check**, with the exact tests and commands behind it. If there is
no proof, the agent is sent back once with the reason. Every verdict comes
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
| Superpowers' `verification-before-completion` skill (obra/superpowers, about 341k stars) | Tells the agent not to claim success without fresh evidence | Instructions only; nothing checks that the agent followed them |
| Claude Code's built-in `/verify` | Runs the app to confirm a change works, when asked | Model-driven and Claude Code only; no repeatable before-and-after proof |
| TruthGuard | Hooks that check exit codes, phantom edits and dangerous commands | Checks that commands ran, not that tests prove the change |
| redgreen (GitHub Action) | The same red-then-green check, per pull request | Runs in CI after the PR is opened; the agent never sees it while working |
| agent-roast | Stop hook that catches weakened tests and CI gates | Catches tampering, but not tests that never tested the change |
| Veris, windtunnel, echoproof | Behavioural diffs between two versions | Early projects; general behaviour diffs, not a proof verdict |

The idea is not new. What is missing is a fast, local, deterministic check
that runs **inside the agent's loop**, works the same in the three main agent
tools, and leaves a receipt a reviewer can trust. Most projects above have
very few users, which means either an open gap or weak demand. Section 13
tests demand before the build gets large.

## 3. Decision

Build falsifiable as:

1. **One engine**: a stdlib-only Python package that takes a repository, a
   base and a change, and returns a verdict and a receipt.
2. **Thin adapters** for the end-of-turn hook of Claude Code, Codex and
   Cursor, each a few dozen lines that translate the host's JSON to and from
   the engine.
3. **A CLI** (`falsifiable check`) that does the same by hand or in CI.

The first release proves **bug fixes and features with tests** in **Python
(pytest)** and **TypeScript or JavaScript (Vitest, Jest)**. It runs locally,
uses no network and no model, and defaults to a mode that sends the agent
back once and never blocks the person.

## 4. Goals and non-goals

### Goals

- **Deterministic.** The same repository state gives the same verdict, or
  says it is flaky.
- **Honest.** "Couldn't check" is a first-class answer. It never reports
  proof it doesn't have.
- **Fast.** A typical check finishes in under 10 seconds, and never holds up
  the agent for more than the configured time limit (default 120 seconds).
- **Hard to game.** Deleting, skipping or weakening tests is reported, not
  rewarded.
- **Same behaviour in every host.** The engine owns every decision; adapters
  only translate.
- **Easy to trust.** Small, readable, no dependencies, Apache-2.0.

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
| **Touched tests** | Test files the change adds or modifies |
| **Red** | A test fails |
| **Green** | A test passes |
| **Proof** | A touched test that is red on the base with head's tests, and green on head |
| **Receipt** | The verdict, the evidence behind it, and the commands to repeat it |

## 6. How a check works

```text
agent says "done"
      |
  [host Stop hook] --> adapter --> engine
                                     |
   1. find the base and the change   |
   2. nothing to prove? ------------ +--> skip (docs, config only)
   3. find touched tests             |
   4. tampering check ---------------+--> unverified
   5. run touched tests on head      |
   6. run them on base + head tests  |   (separate git worktree)
   7. rerun disagreements            |
   8. verdict + receipt              |
                                     v
      adapter <-- verdict ---------- +
         |
   proven / couldn't check  -> let the agent stop, show the receipt
   not proven / breaks      -> send the agent back once, with the reason
```

### 6.1 Base and change

- **Inside an agent session (hooks):** the base is the commit `HEAD` pointed
  to **when the session's first check ran**, recorded in
  `.git/falsifiable/session-<id>.json`. The change is everything between that
  commit and the current working tree, including uncommitted files. If the
  agent commits during the session, the base stays where it was, so a
  committed fix is still proven against the code before it.
- **From the CLI:** `--base <ref>` (default: the merge base of `HEAD` and the
  default branch). The change is from that base to the working tree.

Untracked files count as part of the change, except files ignored by
`.gitignore`.

### 6.2 Is there anything to prove?

The change is classified by its files:

- **Source:** files in the project's languages that are not tests.
- **Tests:** files matching the test patterns (section 6.3).
- **Other:** docs, lock files, images, config.

If the change has no source files, the check ends with **skipped** and the
agent stops normally. A docs change needs no proof.

### 6.3 Finding touched tests

Default patterns, overridable in the config:

| Runner | Test files |
|---|---|
| pytest | `test_*.py`, `*_test.py`, `tests/**/*.py`, `conftest.py` |
| Vitest, Jest | `*.test.{ts,tsx,js,jsx,mts,cts}`, `*.spec.{...}`, `__tests__/**` |

Helpers that tests import (fixtures, factories, `conftest.py`) count as test
files, so the base run uses the head's helpers too.

### 6.4 Tampering check

Before running anything, the engine compares each touched test file between
base and head. Each of these marks the result **unverified**, with the
reason, whatever the tests later do:

- a test function or case that existed on the base is deleted or renamed;
- a skip or expected-failure marker is added (`@pytest.mark.skip`, `xfail`,
  `it.skip`, `test.todo`, `describe.skip`, `.only` elsewhere);
- assertions are removed from a test that still exists, or replaced with
  always-true ones (`assert True`, `expect(true).toBe(true)`);
- test runner or CI configuration changes (`pytest.ini`, the `[tool.pytest]`
  table, `vitest.config.*`, `jest.config.*`, coverage thresholds,
  `.github/workflows/*`).

The checks are textual and per language. They catch the common cases, not a
determined adversary (section 11).

### 6.5 Running the tests

1. **Head run.** Run only the touched test files in the working tree, with
   the runner's JUnit XML reporter.
2. **Base run.** Create a git worktree of the base in a temporary folder.
   Copy in the head version of every touched test file and helper. Reuse the
   head's installed dependencies by default (the virtual environment or
   `node_modules`), and run the same test files the same way.
3. **Compare** the two runs test by test, by test ID from the XML.
4. **Rerun** each test whose result would decide the verdict (red on base or
   red on head) once more on the same side. If the two runs disagree, that
   test is **flaky** and can't count as proof.
5. **Clean up** the worktree, also after errors and time-outs.

If dependency files changed (`pyproject.toml`, `requirements*.txt`,
`package.json`, lock files), the base run may need the base's own
dependencies. The first release reports this as a caveat and uses head's
dependencies; `install_command` in the config reinstalls them for the base
run when set.

### 6.6 Red for the right reason

A test that is red on the base only because something doesn't exist yet
(an `ImportError`, a missing export, a TypeScript compile error) shows that
the change adds code the test uses. It doesn't show that the code behaves
correctly. So base failures are classified:

| Failure on the base | Counts as |
|---|---|
| Assertion failure, or an error raised from project code during the test | **Behaviour proof** |
| Import, collection or compile error, missing name | **Missing-code proof**: weaker, shown as such |
| Time-out, crash of the runner, environment error | Not proof; **couldn't check** for that test |

### 6.7 Verdicts

Checked in this order; the first that applies wins:

| Verdict | When |
|---|---|
| **skipped** | No source files changed |
| **unverified** | The tampering check found something |
| **couldn't check** | The head run itself couldn't run, the time limit passed, or every deciding test was flaky |
| **breaks tests** | A test in the touched files is green on the base and red on head |
| **proven** | At least one touched test shows behaviour proof, and none breaks |
| **proven (missing code only)** | Only missing-code proof |
| **not proven** | Touched tests exist, all green on both sides |
| **no tests** | Source changed, no test files touched |

A red test on head that is also red on the base is reported as **still
failing**, not as broken by the change.

## 7. Hooks in each host

All three hosts have an end-of-turn hook that can send the agent back with a
message. Their formats differ, so each gets an adapter.

| Host | Event | Send the agent back | Loop protection | Plugin path variable |
|---|---|---|---|---|
| Claude Code | `Stop` | JSON `{"decision": "block", "reason": "..."}` | `stop_hook_active` in input; Claude Code ends the turn after 8 continuations in a row | `CLAUDE_PLUGIN_ROOT` |
| Codex | `Stop` (needs `/hooks` trust) | Same JSON; `reason` becomes the next prompt | `stop_hook_active` in input | plugin folder |
| Cursor | `stop` | JSON `{"followup_message": "..."}` | `loop_count` in input, `loop_limit` in config | `CURSOR_PLUGIN_ROOT` |

Sources: the Claude Code hooks reference, the Codex hooks docs and Cursor's
hooks docs, read on 2026-12-21. These formats change; adapter tests pin the
exact JSON each host documents, and a host-format change is a release.

Rules for every adapter:

- **Send the agent back at most once per turn.** If the input says the turn
  was already continued by a stop hook (`stop_hook_active` or
  `loop_count > 0`), report and let it stop.
- **Never fail the session.** Any crash, time-out or unknown input lets the
  agent stop normally and writes the error to the receipt.
- **Short reasons.** The message to the agent names the verdict, the tests
  and one instruction, for example: *"falsifiable: not proven. The new test
  `test_parse_empty` also passes without your change, so it doesn't test the
  fix. Change it so it fails on the old code, or explain why no test can."*
- **Only when something changed.** A check is cached by the hash of the
  change; an unchanged tree isn't checked twice.

The shared Agent Plugins standard (August 2026) covers skills and MCP
servers, not hooks, so each host keeps its own manifest and hook file.

## 8. Modes

| Mode | What happens on not proven, breaks tests or unverified |
|---|---|
| `off` | Nothing |
| `report` | The receipt is written; the agent stops normally |
| `nudge` (default) | The agent is sent back once with the reason, then stops |
| `strict` | Like `nudge`, and `falsifiable check --strict` exits non-zero, for pre-commit and CI |

`nudge` is the default because blocking people on false alarms is the
fastest way to get uninstalled. `strict` exists for teams that want a gate
and is used in CI, not by hooks.

## 9. The receipt

Written to `.git/falsifiable/receipts/<timestamp>.md` and `.json`, inside
`.git` so it is never committed by accident. `falsifiable receipt --last`
prints the latest one, ready to paste into a pull request:

```markdown
### falsifiable: proven

| Test | Before the change | After |
|---|---|---|
| tests/test_parse.py::test_parse_empty | red: AssertionError: expected [] | green |
| tests/test_parse.py::test_parse_one | green | green |

1 behaviour proof, 0 broken, 0 flaky. Base 3f2a1c9, head working tree.
Repeat: falsifiable check --base 3f2a1c9
```

The JSON has the same facts for tools: verdict, base, head hash, each test
with both results and failure kinds, caveats, durations and the engine
version.

## 10. Configuration

Optional. Read from `[tool.falsifiable]` in `pyproject.toml`, or
`falsifiable.toml`, or the `falsifiable` key of `package.json`:

```toml
[tool.falsifiable]
mode = "nudge"              # off, report, nudge, strict
runner = "auto"             # auto, pytest, vitest, jest
test_command = ""           # override, e.g. "uv run pytest"
install_command = ""        # reinstall dependencies for the base run
timeout_seconds = 120
test_patterns = []          # replace the defaults
extra_test_patterns = []    # add to the defaults
```

`runner = "auto"` picks pytest when the project has pytest configured or
installed, Vitest when `vitest` is in `package.json`, otherwise Jest. If it
can't decide, the verdict is "couldn't check" with a one-line fix.

## 11. Security and privacy

- **It runs the project's own tests**, which the agent could run anyway. It
  gives code no more power than the agent already has. It does not make an
  untrusted repository safe.
- **No network, no model, no telemetry.** Nothing leaves the machine.
- **Worktrees live in a private temporary folder** (`0700`) and are removed
  after every check.
- **Receipts can contain test names and failure messages**, which may include
  data from the code. They stay in `.git` and are only shared if the person
  pastes them.
- **Not tamper-proof.** An agent with shell access can edit falsifiable's
  config, its receipts or the hook. The goal is to catch shortcuts and honest
  mistakes, not to stop an adversary. A CI run of `falsifiable check
  --strict` from the default branch's configuration is the trusted version.

## 12. Packaging and layout

```text
falsifiable/
  src/falsifiable/        the engine: git, discovery, runners, verdict, receipt
    runners/pytest.py
    runners/vitest.py
    runners/jest.py
    cli.py
  plugins/
    claude/               .claude-plugin/plugin.json, hooks/hooks.json
    codex/                plugin manifest, hooks.json
    cursor/               .cursor-plugin/plugin.json, hooks.json
  tests/
    fixtures/             small repos, one per verdict and per runner
  docs/adr/
```

- Python 3.10 or newer, standard library only. Hosts already need Python or
  Node; Python avoids a build step and is easy to read.
- Each plugin folder carries a copy of the engine, checked identical by a
  test, because hosts copy plugin folders on install.
- Also published to PyPI as `falsifiable`, so `uvx falsifiable check` works in
  CI without a plugin.

## 13. Proving it is worth building

Before the second host adapter is written:

1. Collect **30 to 50 merged, agent-written bug-fix pull requests** with test
   changes, in Python and TypeScript, from public repositories (the AIDev
   dataset used by the studies above is one source) and from the owner's own
   repositories.
2. Label each by hand: does a touched test fail without the fix?
3. Run `falsifiable check` on each and compare.

| Measure | Target |
|---|---|
| Agreement with the hand labels | 90% or more |
| False "not proven" (a real proof missed) | under 5% |
| "Couldn't check" | under 20% |
| Median check time | under 10 seconds |

**Go/no-go:** if fewer than about 1 in 10 of those pull requests turn out to
have tests that also pass on the old code, the problem is smaller than this
ADR assumes, and the project stops or changes direction. If more, those
cases are the launch evidence.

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
| False alarms annoy people | `nudge` by default, at most once per turn, clear reasons, a `report` mode |
| Host hook formats change | Pinned adapter tests; small adapters |
| Built-in features overtake it | Stay deterministic, cross-host and CI-ready; those are hard for a single host's model-driven feature |
| Low demand | Section 13 decides before the large work |

## 16. Roadmap

| Phase | Scope |
|---|---|
| 0 | This ADR; the evaluation set of real pull requests |
| 1 | Engine and CLI for pytest; run on the evaluation set |
| 2 | Claude Code adapter; receipts; tampering check |
| 3 | Vitest and Jest; flaky handling; Codex and Cursor adapters; 0.1 release |
| 4 | GitHub Action wrapper of `falsifiable check --strict`; PR comment |
| Later | Go and Rust runners; `--deep` mutation mode on changed lines |
| Later | **AI engineers:** the same before-and-after run for eval suites: score, cost and latency per case, before and after a prompt or model change |
| Later | **Architects:** before-and-after diffs of public APIs, database schemas and dependencies, checked against rules kept in the repository |

## 17. Open questions

1. **Monorepos:** run one runner per package, or require a config per
   package?
2. **Dependency changes:** install the base's dependencies by default (slower,
   more correct) or keep head's (faster)?
3. **No tests touched:** should `nudge` send the agent back to add a test for
   every source change, or only when the change looks like a fix?
4. **Receipts in pull requests:** paste by hand only, or offer a command that
   adds the receipt to the PR description through `gh`?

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
- redgreen: https://github.com/dhitalkamal/redgreen
- TruthGuard: https://github.com/spyrae/truthguard
- Superpowers: https://github.com/obra/superpowers
