# falsifiable: hosts, modes, receipts and configuration

How the engine plugs into each host, when it sends the agent back, how
people switch it off and on, what the receipt and board show, and the
configuration.

Part of [ADR 0001](../adr/0001-falsifiable.md). Section numbers match the
ADR's, so a reference such as "(6.5.4)" or "step 14 of 6.7" means the same
section wherever it is written; the ADR's [section map](../adr/0001-falsifiable.md#where-the-details-are)
says which file holds each one.

## 7. Hooks in each host

All three hosts have an end-of-turn hook that can send the agent back with a
message. Their formats differ, so each gets an adapter. 0.1 ships Claude
Code and Codex; Cursor follows in 0.2, because its session-start event is
unreliable today (below).

Each adapter also registers **two hooks that record the base**
(section 6.1), and the first to run wins:

| Host | Session start | First prompt |
|---|---|---|
| Claude Code | `SessionStart` | `UserPromptSubmit` |
| Codex | `SessionStart` | `UserPromptSubmit` |
| Cursor | `sessionStart` | `beforeSubmitPrompt` |

Registering both costs almost nothing and covers known gaps. Cursor
documents `sessionStart`, but its forum has reports of the event being
rejected as an unknown hook type in settings, and of it not running for the
first chat a window opens. These hooks only take the snapshot, start building
the worktrees in the background (section 6.5.5), and read the
`/falsifiable` command (section 8.1). They never send the agent back and
print nothing to it; they can delay the start by up to their 30-second
timeout (section 6.1).

**Not supported:** Cursor's ACP mode, which forum reports say doesn't run
`sessionStart`, `beforeSubmitPrompt` or `stop` at all. falsifiable can't
check anything there; `falsifiable check` from the CLI or CI still works.

| Host | Event | Send the agent back | Loop protection | Plugin path variable |
|---|---|---|---|---|
| Claude Code | `Stop` | JSON `{"decision": "block", "reason": "..."}` | `stop_hook_active` in input | `CLAUDE_PLUGIN_ROOT` |
| Codex | `Stop` (needs `/hooks` trust) | Same JSON; `reason` becomes the next prompt | `stop_hook_active` in input | `PLUGIN_ROOT` (Codex also sets `CLAUDE_PLUGIN_ROOT`) |
| Cursor (0.2) | `stop` | JSON `{"followup_message": "..."}` | `loop_count` in input; `loop_limit` in config, default 5 | `CURSOR_PLUGIN_ROOT` |

Sources: the Claude Code hooks reference, the Codex hooks docs and Cursor's
hooks docs, read on 2026-12-21; the review confirmed these fields against
the docs. The Codex and Cursor doc addresses in section 18 now redirect, so
the adapters cite the pages they land on. These formats change; adapter
tests pin the exact JSON each host documents, and a host-format change is a
release.

Rules for every adapter:

- **The end of a turn is not always "done".** The stop hook runs at the
  end of every turn, including a turn where the agent asks the person a
  question. Sending it back then would make it answer its own question. So
  the adapter reads how the turn ended: `last_assistant_message` in Claude
  Code and Codex, `status` in Cursor (`completed`, `aborted` or `error`).
  If the turn didn't complete, or the last non-empty line of the agent's
  message ends with a question mark, the check still runs and the receipt
  is written, but the agent is never sent back. This is a text rule, not a
  model.
- **Send the agent back at most once per turn.** If the input says the turn
  was already continued by a stop hook (`stop_hook_active` or
  `loop_count > 0`), report and let it stop.
- **Never fail the session.** Any crash, time-out or unknown input lets the
  agent stop normally and writes the error to the receipt.
- **Short reasons.** The message to the agent names the verdict, the tests
  and one instruction, for example: *"falsifiable: not proven. The new test
  `test_parse_empty` also passes without your change, so it doesn't test the
  fix. Change it so it fails on the old code, explain why no test can, or
  if this was a refactor, run `falsifiable declare refactor "<why>"`."*
- **Only when something changed.** A check is cached by a key made of the
  hash of the change, the session's declarations, the base id, the engine
  version, a hash of the config, and a hash of the interpreter and lock
  files. An unchanged tree isn't checked twice; a new `declare refactor`, a
  new engine or a changed environment triggers a fresh verdict.
- **Time limits.** The stop hook is registered with a timeout of
  `timeout_seconds` plus 30 seconds, so the host never kills a check that
  is still inside its own budget. The budget covers everything: waiting for
  the worktrees and the lock, every package, both runs and the reruns.

The shared Agent Plugins standard (August 2026) covers skills and MCP
servers, not hooks, so each host keeps its own manifest and hook file.

## 8. Modes

| Mode | What happens on not proven, breaks tests, tests failing or unverified |
|---|---|
| `off` | Nothing |
| `report` | The receipt is written; the agent stops normally |
| `nudge` (default) | The agent is sent back once with the reason, then stops |
| `strict` | Like `nudge`, and `falsifiable check --strict` exits non-zero on any verdict that would send the agent back, for pre-commit and CI |

`--strict` only changes the exit code. Installing the base's own
dependencies is a separate flag, `--install-base` (6.5.1); the GitHub Action
(section 16) uses both.

Which verdicts send the agent back in `nudge` and `strict`:

| Sends the agent back once | Never sends it back |
|---|---|
| **not proven**, **breaks tests**, **tests failing**, **unverified**; **no tests** only with `nudge_on_no_tests` (6.9) | **proven**, **proven (weak)**, **refactor, behaviour kept**, **tests only**, **skipped**, **couldn't check**, **no tests** by default |

Nothing sends the agent back when the turn ended in a question or didn't
complete (section 7), when the base is uncertain (6.1), or when it was
already sent back this turn.

`nudge` is the default because blocking people on false alarms is the
fastest way to get uninstalled. `strict` exists for teams that want a gate
and is used in CI, not by hooks.

### 8.1 Turning it on and off

People must be able to switch falsifiable off for a spike, a prototype or a
messy afternoon, and back on, without uninstalling it or editing a file.
One command does it, the same way in every host:

| Command | What it does |
|---|---|
| `/falsifiable` | Shows the current mode and the last verdict. If falsifiable is off, switches it back on at the project's default mode |
| `/falsifiable off` | Off for this session. No checks, no receipts, no nudges |
| `/falsifiable report` | Checks and writes receipts, but never sends the agent back |
| `/falsifiable nudge` | The default: sends the agent back once on a missing proof |
| `/falsifiable on` | Back to the project's default mode |
| `/falsifiable off --project` | Off by default for this repository: writes `mode = "off"` to the config, so it is visible in review |

- **Session first.** A mode set with the slash command lasts for the
  session and is kept in `.git/falsifiable/session-<id>.json`. A new
  session starts in the project's default mode, so "off for now" never
  silently becomes "off forever". Only `--project` changes the default.
- **The person decides, not the agent.** The command is read by the
  prompt-submit hook from what the person typed, the way ponytail reads
  `/ponytail off`. The agent can't send a prompt, so it can't use this path.
  An agent with a shell could still run `falsifiable mode off`. That is
  allowed (section 11), but it is recorded as "switched off from the shell",
  and the next receipt and the board (section 9.1) say so. The exception is
  `--band`, which the band's buttons pass so a click counts as the person's:
  an agent that reads the source could pass it too. The plugin's
  skill text doesn't mention `falsifiable mode`, so the agent isn't shown
  the way out.
- **Every switch is in the receipt.** A receipt written after the mode
  changed says when and how, for example *"falsifiable was off from 14:02
  to 14:40 (by the person)"*, so a reviewer knows which work went unchecked.
- **Other ways in.** `FALSIFIABLE=off` in the environment switches it off
  for one process (useful in scripts and CI jobs that run agents), and
  `falsifiable mode <mode>` does the same as the slash command from any
  terminal, for hosts that don't pass slash commands to hooks.
- **Hosts.** The prompt-submit hook of each host (`UserPromptSubmit` in
  Claude Code and Codex, `beforeSubmitPrompt` in Cursor from 0.2) receives
  the typed prompt; the review confirmed that Claude Code passes a typed
  slash command as typed. Adapter tests pin it per host. If a host
  turns out not to pass it, the CLI command is the fallback, and the
  plugin's skill tells the person about it.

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
Scope: the 2 touched tests only; the rest of the suite was not run.
Base: HEAD a41c0de at session start, plus 3 uncommitted files.
Repeat locally: falsifiable check --base refs/falsifiable/session-7f2c
```

The base line names the commit a reviewer can fetch (the session-start
`HEAD`) and how many uncommitted files the snapshot added on top; the
snapshot ref itself exists only on the machine that made it.

The **scope line is always there**. "0 broken" means none of the touched
tests broke; it says nothing about the rest of the suite, and a reviewer
mustn't read it that way.

The JSON has the same facts for tools: verdict, base, head hash, each test
with both results and failure kinds, caveats, durations and the engine
version.

When a refactor was declared (section 6.8), the receipt quotes it on its own
line, for example *Declared refactor (by the agent): "split parse() into
tokenize() and build()"*, so a reviewer sees it was a claim.

### 9.1 The board and the band

A receipt answers "was this change proven?". People also want to *see* it:
the state of the current session at a glance, and the history across their
work. ponytail shows that this is a big part of why people keep a plugin
installed: its band and board make the plugin's value visible every day.
falsifiable gets the same two views. Both only **read** receipts. Neither
decides anything, so the verdict stays where section 6 puts it.

**The board: one local HTML page, every host**

`falsifiable board` (and `/falsifiable board`) writes one self-contained
HTML file, `.git/falsifiable/board.html`, and opens it in the browser. It
is built by the engine from the receipts, with the standard library only:
inline CSS and SVG, no JavaScript framework, no fonts or scripts from the
network, no server. It works the same for Claude Code, Codex, Cursor and
the CLI, and it can be attached to a pull request or a ticket as a file.

| Part of the page | What it shows | Release |
|---|---|---|
| Header | Proof rate over the last 30 days (proven ÷ checks with source changes), checks, median and 90th-percentile check time | 0.1 |
| Latest checks | One row per check: time, verdict, tests, base, duration; each row opens its full receipt | 0.1 |
| Tests that prove nothing | Touched tests that were green on both sides, most recent first: the shortest list of tests worth fixing | 0.1 |
| Verdicts over time | One stacked bar per day: proven, not proven, breaks tests, tests failing, unverified, no tests, refactors, couldn't check | 0.2 |
| Claims | Declared refactors with their reasons (marked when declared after a nudge), and every time falsifiable was switched off, with how (section 8.1) | 0.2 |
| Agents | Verdicts split by host (Claude Code, Codex, Cursor, CLI), when more than one was used | 0.2 |

0.1 keeps the board small: three parts, enough for the launch screenshot
and the daily "what did it find" glance.

- **One repo by default.** `falsifiable board --all` adds every repository
  on this machine where falsifiable has run. It finds them through
  `~/.local/state/falsifiable/repos.txt`, a list of repository paths and
  nothing else; receipts stay in each repository's `.git`.
- **Light and dark**, readable without the page's styles, and printable.
- **Nothing leaves the machine.** The page has no links that load anything.
  Sharing it is the person's choice, like pasting a receipt.
- `falsifiable stats` (section 16.1) prints the header numbers as text, for
  terminals and CI logs.

**The band: Claude Code only, optional, from 0.2**

In Claude Code, the plugin can also show a band above the prompt, through
Claude Code's plugin UI modules (the mechanism ponytail's band uses; it
shows in the terminal and desktop app, not in every surface). One line,
for example:

```text
falsifiable · nudge · last check: proven (1 proof, 0 broken) · 3.2s   [receipt] [add to PR] [board] [off]
```

- The buttons open the latest receipt, run `falsifiable receipt --pr`, open
  the board, and switch the mode (off, report, nudge). Switching from the
  band counts as "by the person".
- While a check runs, the band says so, with the elapsed time and the time
  limit, so a slow test suite is visible instead of a silent pause.
- `/falsifiable band off` hides it, `/falsifiable band on` brings it back.
  Hiding the band doesn't change the mode.
- The band is the only part not written in Python: it is a small TypeScript
  module in the Claude Code plugin folder that reads the latest receipt's
  JSON. If the module fails to load, everything else works as before.
- Codex and Cursor had no equivalent UI module when this ADR was written.
  There, the receipt, `/falsifiable` and the board give the same
  information.
- **The band ships in 0.2, not 0.1; the board ships in 0.1.** The band is
  the only part not in Python, works in one host, and rests on a new API.
  The board gives the same visual in every host with none of that risk. 0.1
  has to win users with the claim and the evaluation (section 13); the band
  helps keep them, so it comes once 0.1 has users. Its minimum Claude Code
  version is the oldest version it was tested on, stated in the README and
  checked at load (ponytail's band needs 2.1.290 or later, which is the
  likely floor). Below it, the band doesn't load and nothing else changes.

## 10. Configuration

Optional. Read from `[tool.falsifiable]` in `pyproject.toml`, or
`falsifiable.toml`, or the `falsifiable` key of `package.json`:

```toml
[tool.falsifiable]
mode = "nudge"              # off, report, nudge, strict
runner = "auto"             # auto, pytest, vitest, jest
python = ""                 # interpreter for the tests; else VIRTUAL_ENV, then .venv/ or venv/ (6.5)
test_command = ""           # prefix that falsifiable appends its arguments to, e.g. "uv run --frozen --offline"
junit_command = ""          # any other runner: a command that writes JUnit XML to {junit}; the whole suite runs on both sides (0.1)
build_command = ""          # rebuilds generated files in each worktree (6.5)
install_command = ""        # installs the base's dependencies into a separate environment (6.5.1)
base_python = ""            # an existing interpreter with the base's dependencies (6.5.1)
check_lock = "worktree"     # worktree, or repository to serialise all checks (6.5.5)
overlay = []                # ignored files copied into both worktrees (6.5), e.g. [".env", "src/pkg/_version.py"]
cache_max_gb = 5            # size cap for worktrees (6.5.5)
snapshot_max_file_mb = 50   # larger untracked files are left out of snapshots
timeout_seconds = 120
nudge_on_no_tests = false   # send the agent back when no test was touched
band = true                 # Claude Code, from 0.2: show the band above the prompt
test_patterns = []          # replace the defaults
extra_test_patterns = []    # add to the defaults
```

`runner = "auto"` picks pytest when the project has pytest configured or
installed, Vitest when `vitest` is in `package.json`, otherwise Jest. If it
can't decide, the verdict is "couldn't check" with a one-line fix.
