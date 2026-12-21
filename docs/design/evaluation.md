# falsifiable: the evaluation

How phase 1 decides whether the problem is real and the tool is
accurate, before any adapter is built.

Part of [ADR 0001](../adr/0001-falsifiable.md). Section numbers match the
ADR's, so a reference such as "(6.5.4)" or "step 14 of 6.7" means the same
section wherever it is written; the ADR's [section map](../adr/0001-falsifiable.md#where-the-details-are)
says which file holds each one.

## 13. Proving it is worth building

Steps 1 to 4 run in phase 1, on the engine and CLI alone; step 5 needs the
Claude Code adapter and runs in phase 2:

1. Collect merged, agent-written Python bug-fix pull requests with test
   changes for phase 1, until **at least 150 are left after the funnel**
   (below), from public repositories (the AIDev dataset used by the
   studies in section 2.1 of the ADR is one source). "Bug fix" and "changes a test" are decided from
   the pull request's title, labels, linked issue and diff before anything
   runs, by a written rule published with the dataset, so the tool's
   results can't shape the sample. The owner's own repositories are
   reported separately and don't count toward the go/no-go. Before 0.1 (phase 3), add **at least 150
   TypeScript ones**. At 150 per language, a 1-in-10 rate is about 15
   cases, enough for the go/no-go to mean something; at 30 to 50 it would
   rest on three to five. The go/no-go is decided on the public Python set
   alone.
2. **Define base and head for each pull request,** and record both SHAs in
   the dataset, with the merge method read from the hosting API (squash,
   merge or rebase), never guessed from the commit graph. For a squash or
   merge commit, head is that commit and base is its first parent. For a rebase-merged pull request, base is the
   parent of the pull request's first commit and head is its last commit,
   or the pull request is excluded if those can't be found. Never the
   parent of the last commit (which can already contain the fix, giving a
   false **not proven** that the rerun would "confirm" by the same rule),
   and never the pull request's merge base with the merge commit (which
   adds upstream changes and false proofs). Then run `falsifiable check
   --base <base>` on all of them, with the working tree at head.
3. **Hand-label a random 50** per language, with two labels each:
   - **Relevance,** by reading only (the issue, the diff and the tests,
     without running anything): does a touched test check the behaviour
     the pull request says it fixes?
   - **Mechanics,** by running by hand: run the head's versions of the
     touched tests against the base's source and against the head, using
     the step 2 SHAs, each in its own environment (below), and record each
     test's outcome.

   The mechanics label checks that the tool runs the procedure correctly.
   The relevance label is the one the tool can't compute, so agreement with
   it says whether "proven" means what people will think it means. A label
   that only repeats the tool's own procedure would make agreement
   circular.
4. **Rerun every pull request independently.** A separate script, not
   sharing code with the engine, runs the mechanics procedure above on
   **every** pull request that survives the funnel, whatever the tool's
   verdict, using the step 2 SHAs. It is the reference for the headline,
   the go/no-go and the tool's accuracy targets. Rerunning only the tool's
   **not proven** cases would let the tool choose which cases are checked,
   and a real proof the tool missed in another verdict would never be
   seen.
5. **Measure the in-loop claim.** On 20 to 30 real tasks, run an agent with
   falsifiable in `nudge` mode. Record how often a nudge for **not proven**
   leads, in the same turn, to a test that fails on the base. This is the
   number that separates falsifiable from a CI check like redgreen.

| Measure | Target |
|---|---|
| Agreement with the mechanics labels | 95% or more |
| "Proven" where the relevance label says the test doesn't check the fix | under 10% |
| False "not proven" (a real proof missed) | under 5% |
| False alarms: the agent sent back when it shouldn't have been | under 5% of checks |
| "Couldn't check" | under 20% |
| Median check time, with the base worktree warm | under 10 seconds |
| 90th-percentile check time | reported; under 30 seconds |
| Nudges for **not proven** that lead to a test failing on the base | reported; the release post quotes it |
| Finished turns whose last line ends in "?" (section 7) | reported; decides open question 1 in section 17 |

**The harness.** Historical pull requests have no "head's installed
dependencies", so the evaluation builds them, the same way for every pull
request:

- For each pull request: the Python version its project declares, and an
  environment built from its lock file at head, or, when it has none,
  resolved with `uv pip compile --exclude-newer <merge date>` so it matches
  what was current then. Most libraries have no lock file, and excluding
  them would hollow out the sample. The build may use the network; the
  check runs offline once it is built. A build that takes more than 10
  minutes or fails excludes the pull request.
- **Pull requests that change dependency versions** (6.5.1) get a second
  environment, built the same way from the base. The independent script
  runs the base side in it; the tool runs with `--base-python` pointed at
  it (6.5.1). If the base build fails, the pull request is reported in its
  own line of the funnel and left out of the headline, rather than run on
  the head's versions, which would count fixes that adapt to a new library
  as tests that prove nothing. Without a lock file, both sides are
  resolved at the merge date, so a changed specifier can resolve to the
  same version on both; when the resolved versions match while the
  specifiers differ, the pull request goes to that same funnel line.
- **The independent script avoids the import trap too** (6.5.2). It uses
  its own fresh checkout for each side, installs the project into each
  side's environment from that checkout (not as a link to another), and
  asserts that the package's `__file__` resolves inside that side's
  checkout before it runs any test. Otherwise the base side could import
  the head's code, every test would pass on both sides, and the rate would
  be pushed up.
- **A funnel** is published with the results: pull requests collected,
  excluded at each step (environment couldn't be resolved, build failed,
  tests need services, unsupported per section 6.10) and why, and the
  number left. The **couldn't check** rate is reported twice: over the
  pull requests left after the funnel (the 20% target), and over every
  pull request collected, counting the excluded ones as couldn't check,
  because those exclusions are exactly where the tool would say it.
- **Every target states its denominator**: checks that ran, pull requests
  that reached a verdict, or labelled cases.
- **The headline comes from the independent script only** (below), so a
  false **not proven** from the tool can never inflate it.
- **A second person** labels at least 20 of the relevance cases, and the
  agreement between the two labellers is reported. Relevance is a judgement,
  so its reliability has to be shown.

**The headline metric doesn't depend on the tool.** It comes from the
independent rerun (step 4), not from falsifiable's verdicts: **pull requests
whose changed tests all pass on both sides ÷ pull requests with at least one
changed test (section 5) that produced a per-test result on head.** Changed
tests, not touched ones: unchanged tests in a touched file, and edits to
helpers or test data alone, would make "all pass on both" true by
default. On the base side, **any outcome other than a
pass counts as a result**, including a file that fails to collect and a run
that aborts: a test file that imports a name only the fix adds fails to
collect on the base, and that is a likely proof, not a missing result.
Dropping such pull requests from the denominator would push the rate up.
Only pull requests whose head run couldn't produce results are left out,
and they are reported in the funnel. Every rule here errs toward a lower
rate, the safe direction for both the go/no-go and the launch number.

**Go/no-go:** if that rate is below about 1 in 10, i.e. fewer than 1 in 10
pull requests have tests that also pass on the old code, the problem is smaller than this
ADR assumes, and the project stops or changes direction. If more, those
cases are the launch evidence. **Phase 2 also needs the tool to be
accurate**, not only the problem to be real: phase 2 starts only when phase
1 meets the targets for false **not proven** (under 5%) and **couldn't
check** (under 20%), measured against the independent rerun, and for
**"proven" where the relevance label says the test doesn't check the fix**
(under 10%), the product's core claim. If only the relevance target is
missed, phase 2 may still start, but the receipt's wording changes from
"proven" to "a test fails without this change", which claims only what was
measured. Adapters are
not built until phase 1's numbers are in.

The evaluation set must include cases for the traps in this ADR that
historical pull requests can exercise: projects with an editable install or
a workspace (section 6.5.2), refactors (section 6.8), helpers or
`conftest.py` changed alongside the tests (6.5.3), parametrized tests
(6.5.3) and snapshot tests (6.3) in phase 1, and Vitest tests of new
exports (6.6) in the TypeScript set. Traps that need a live session (an
agent committing mid-session, 6.1) and the warm-worktree timing are
measured in phase 2, during step 5.
A false **not proven** on any of them counts against the 5% target. For
refactors, also record how many find at least one existing test through
section 6.9, by name or by direct import.

**The evaluation is also the launch.** The single number it produces, "N%
of merged agent bug fixes in public repositories have tests that also pass
on the old code", is the headline for the release post, with two or three
real pull requests as worked examples. Publish the dataset, the hand labels
and the script so anyone can rerun it. A measured, reproducible number is
what gets a tool like this shared; a feature list is not.
