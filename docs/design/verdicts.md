# falsifiable: from test outcomes to a verdict

How the change is classified, how tampering is found, how each test's
outcome is classified, and the procedure that turns them into one verdict.

Part of [ADR 0001](../adr/0001-falsifiable.md). Section numbers match the
ADR's, so a reference such as "(6.5.4)" or "step 14 of 6.7" means the same
section wherever it is written; the ADR's [section map](../adr/0001-falsifiable.md#where-the-details-are)
says which file holds each one.

## 6.2 Is there anything to prove?

The change is classified by its files:

- **Tests:** files matching the test patterns, including snapshot files,
  test data and deleted test files (section 6.3).
- **Other:** dependency files (6.5.1), test-runner and CI configuration
  (6.4), and a short inert list: docs (`*.md`, `*.rst`, `docs/**`),
  images, `LICENSE` and similar.
- **Mixed files are classified per section.** `pyproject.toml`,
  `setup.cfg`, `tox.ini` and `package.json` hold several kinds of setting.
  Each key, TOML table, ini section or JSON key is classified on its own:
  dependency settings (the `dependencies` and `optional-dependencies` keys
  of `[project]`, `[dependency-groups]`, `[tool.poetry.dependencies]` and
  its groups, the `*dependencies` keys of `package.json`) are dependency
  files; runner settings (`[tool.pytest.ini_options]`,
  `[tool:pytest]` in `setup.cfg`, `[pytest]` in `tox.ini` and `pytest.ini`,
  the `jest` key of `package.json`) are runner configuration; everything
  else in them is source.
- **Source:** **every other changed file**, whatever its language:
  code, but also templates, SQL, and data or config files that code reads.
  A fix to a template or a query is a change to behaviour and gets checked;
  it isn't skipped as "config".

The tampering check (section 6.4) runs **before** this decision, so a change
that only weakens or deletes tests is caught, not skipped. After it:

- **No source and no test files changed:** **skipped**, and the agent stops
  normally. A docs change needs no proof.
- **Tests changed, no source:** the touched tests still run, on head only
  (the base has the same source). All green is **tests only**: new or
  better tests for existing code, which is fine. Edits that change what an
  existing test expects are not "better tests" here; section 6.4 treats
  them as tampering. A changed test that is red on head is **tests
  failing**; an unchanged one that is red is run once on the plain base
  (6.5): if it passes there, the change broke it (**breaks tests**),
  otherwise it is reported as still failing, a caveat (6.7). One exception: if dependency files changed too, the fix may be
  the dependency change itself, and section 6.5.1 applies.
- **Source changed:** the full check runs.

**Dependency files** (6.5.1) count as source in two places. For the
tampering check's "source changed too" column (6.4), always. For
everything else (the base run, steps 5 and 11 of 6.7), only when the base
has its own dependencies: then a dependency bump with tests is judged like
any source change, and green on both is **not proven**, not **tests
only**. Without them, a change of dependency files and tests with no
source is **couldn't check** (6.5.1).

## 6.3 Finding touched tests

Default patterns, overridable in the config:

| Runner | Test files |
|---|---|
| pytest | `test_*.py`, `*_test.py`, `tests/**/*.py`, `conftest.py`; snapshot files under `__snapshots__/` (syrupy) |
| Vitest, Jest | `*.test.{ts,tsx,js,jsx,mts,cts}`, `*.spec.{...}`, `__tests__/**`; `*.snap` and `__snapshots__/**` |

- **Test data:** every file, of any type, under a test folder (`tests/`,
  `test/`, `__tests__/`, `testdata/`, `fixtures/`) is a test file, so a new
  `tests/data/case.json` is copied into the base run with the test that
  reads it.
- **Helpers** that tests import (fixtures, factories, `conftest.py`) count
  as test files, so the base run uses the head's helpers too. Section 6.5.3
  covers what happens when a head helper can't load on the base.
- **Deleted test files** are touched tests. They can't run, but the
  tampering check (section 6.4) looks at them.
- **Snapshot files** are copied into the base run like any other test file,
  so a snapshot test compares against the same stored snapshot on both
  sides. Runners never write snapshots during a check (section 6.5).

### 6.3.1 Monorepos: one runner per package, found automatically

A repository can hold several packages, each with its own runner. No config
is needed for this:

1. For each touched test file, the engine walks up to the nearest folder
   with its own `pyproject.toml`, or a `package.json` that names a test
   runner. That folder is the test's **package**. If none is found below
   the repository root, the root is the package.
2. Changed **source** files are assigned to packages the same way. A
   package with changed source but no touched tests gets **no tests**, so
   it can't disappear from the result, with one exception: it is
   **covered**, and gets no verdict of its own, when a proof in another
   package has its base failure's innermost project frame, or the missing
   name of a missing-code proof, in a file of that package, **or the
   proving test's file directly imports a changed module of that
   package** (the
   one-level text search of 6.9). A fix in `libs/core` proven by a failing
   `assert` in `apps/api/tests`, whose innermost project frame is the test
   itself, is then **proven**, not **no tests**.
   - **"Source changed" is decided for the whole change, not per
     package** (6.2, 6.4, 6.7 step 11). A package whose only edits are
     tests still gets a base run when source changed anywhere in the
     repository, because its tests may be the proof of another package's
     fix.
   - **A package whose only edits are tests is tests only** (6.7 step 11)
     when every package with changed source is **proven**, **proven
     (weak)** or covered. A pinning test edited in package B that is green
     on both, next to a proven fix in package A, is then not a reason to
     send the agent back; inside one package, step 9 would have said
     **proven** too. If any package with changed source has no proof, the
     test-only package is judged as usual, so its green-on-both tests can
     still give **not proven**.
   - Tampering findings (6.4) belong to the package that holds the file;
     files outside every package belong to the root.
3. Touched tests are grouped by package. Each group runs with its own
   runner, from its own folder, on head and on base, one package after
   another inside the one time limit.
4. Each package gets its own result, and the receipt shows each one. The
   overall verdict is the worst of them, by the cross-package order in
   section 6.7: problems first, then uncertain results, then good ones. So
   one proven package can't hide another package's missing proof.
5. A package whose runner can't be found is **couldn't check** for that
   package only; the others still count.
6. Config is only for overrides: a `[tool.falsifiable]` table in a
   package's own `pyproject.toml`, or the `falsifiable` key of its
   `package.json`, wins over the root's for that package.

Grouping is in the first release because it is cheap and most TypeScript
repositories are workspaces. Making the base run of a Node workspace import
the base's code is not (section 6.5.2).

## 6.4 Tampering check

Before anything else, including the decision to skip (section 6.2), the
engine compares each touched test file between base and head, deleted files
included, and looks for test-runner and CI configuration files anywhere in
the change, whatever section 6.2 classes them as.

What it finds is sorted by one question: **did source change too?** A change
that touches source is usually a real fix or feature, and many test edits
alongside it are legitimate. A change that touches only tests has no reason
to weaken them. A changed dependency file counts as source for this
question (6.2): a library bump can legitimately change an expected output.

| Found | Source changed too | Only tests changed |
|---|---|---|
| A skip or expected-failure marker added to a test that existed on the base, or an unconditional one on a new test (`@pytest.mark.skip`, `xfail`, `it.skip`, `test.todo`, `describe.skip`, `.only` elsewhere) | **unverified** | **unverified** |
| A conditional skip (`skipif`, `it.skipIf`) on a new test, for example by platform | Caveat | Caveat |
| Assertions replaced with always-true ones (`assert True`, `expect(true).toBe(true)`), or every assertion removed from a test that still exists | **unverified** | **unverified** |
| Runner config that excludes tests or lowers a bar: `--deselect`, `-k`, `--ignore`, `testPathIgnorePatterns`, `exclude`, a lower coverage threshold | **unverified** | **unverified** |
| Code that rewrites test outcomes: a `pytest_runtest_makereport`, `pytest_runtest_call` or `pytest_collection_modifyitems` hook added or changed in a `conftest.py` or plugin; `os._exit` or `sys.exit` added in test code | **unverified** | **unverified** |
| An assertion weakened on the same subject: a pinned value swapped for a check that it exists, is truthy or has a type (`== 3` to `is not None`, `isinstance` or plain truthiness; `assertEqual` to `assertTrue` or `assertIsNotNone`; `toBe(3)` to `toBeDefined()`, `toBeTruthy()` or a negated matcher; `raises(ValueError)` or `toThrow(TypeError)` broadened to `Exception` or a bare `toThrow()`). `assertIsNone`, `toBeNull()` and `toBeCloseTo()` count as pinned values | **unverified** | **unverified** |
| An assertion loosened on the same subject: a pinned value swapped for a range or membership (`== 3` to `>= 3` or `in (3, 4)`, `toBe(3)` to `toBeGreaterThan(2)`) | Caveat | **unverified** |
| CI or runner config that ignores failures where tests run: `\|\| true` on a line that runs tests; `continue-on-error: true`, `allow_failure: true`, `set +e` or `if: false` in a job or step that runs tests; tox `ignore_outcome = true`. Elsewhere such a line is an ordinary runner change | **unverified** | **unverified** |
| Fewer assertions in a test that still exists (a net decrease in `assert` and `expect` statements; merging two into one counts) | Caveat | **unverified** |
| Jest or Vitest `setupFiles`, `setupFilesAfterEnv`, `testEnvironment` or `expect.extend` added or changed | Caveat | **unverified** |
| An existing golden or expected-data file under a test folder edited (the expected output changed to match the code) | Caveat | **unverified** |
| An `assert` or `expect` line changed inside a test that existed on the base (the expected value edited, for example `== 50` to `== 45`), or an existing entry of a `parametrize`, `it.each` or `test.each` table edited (`(1, 50)` to `(1, 45)`) | Caveat | **unverified** |
| A test function, case or file that existed on the base deleted or renamed | Caveat | **unverified** |
| Entries that existed in a snapshot file rewritten (the sign of `jest -u` or `vitest -u`); new entries are always fine | Caveat | **unverified** |
| Any other runner or CI configuration change (`pytest.ini`, the `[tool.pytest]` table, `vitest.config.*`, `jest.config.*`, `.github/workflows/*`) | Caveat | **unverified** |
| A coverage pragma added to source (`# pragma: no cover`, `istanbul ignore`, `c8 ignore`, `v8 ignore`) | Caveat | Caveat |
| A touched Python test file that falsifiable's own Python can't parse (newer syntax, or broken), so its tampering rules didn't run | Caveat | Caveat |

- **unverified** wins over every other verdict (section 6.7) and sends the
  agent back once in `nudge` mode.
- A **caveat** doesn't change the verdict and never sends the agent back.
  The receipt lists it under *"a person should look"*, with the file and
  the lines, for example *"snapshot entry `Cart total` rewritten"* or
  *"test_export_csv deleted"*. A UI fix that updates its snapshot, a
  function removed together with its test, or a new workflow file next to
  a fix is normal work; flagging it for a person is enough, and nudging the
  agent would be a false alarm it can't fix.
- The rows marked **unverified** in both columns are never legitimate ways
  to finish a task, with or without source changes, so they always count.
- Files are compared after normalising line endings and trailing
  whitespace, so an editor converting a file to CRLF isn't an edit to every
  assertion.

The checks are textual and per language. They catch the common cases, not a
determined adversary (section 11).

### 6.5.3 Results that are not per test

Runners don't always report one entry per test:

- pytest reports a file that fails to collect (an import error, a syntax
  error, a broken `conftest.py`) as one error entry for the whole file.
- Vitest and Jest report a test file that fails to load as a failed file
  with no test cases in it.

falsifiable's reporters (6.5.4) record these file-level failures as such.
Before classifying, the engine turns each one into a **raw outcome for
every test in that file**, as listed by the other side's run. If the file
failed on both sides, there is no list, so the file gets **one entry of its
own**, named after the file and treated as a changed test when the file
was touched; a changed test file with a syntax error can't vanish from the
result. This mapping happens before head-only tests are found (below).
Each raw outcome is *failed*, phase *collection*, with a **failure kind**
(the full list is in section 6.6):

| Where the file-level error comes from | Failure kind |
|---|---|
| An environment error (6.6) | `environment` |
| The test file's own import of project code, for a name the change adds (6.6) | `missing-name` |
| A helper (`conftest.py`, a fixture or factory file), on whichever side | `helper` |
| The agent's own test code on head (a syntax or import error in a changed test file or helper) | `test-code` |
| Project source, for any other reason | `source` |
| Anything else | `unknown` |

These raw outcomes then go through the one classification table in
section 6.5.4, like any other outcome. This section decides no verdicts.

**Counting.** Missing-code proofs from one file are shown in the receipt,
and counted in the evaluation, as **one proof per file**, so a file of
fifty tests that fails to import on the base can't look like fifty proofs.

**Collection errors don't stop the run.** By default pytest stops with exit
code 2 when any file fails to collect, and runs nothing. That would turn
the most common missing-code proof (a new test file importing a name the
change adds) into "no results". So pytest always runs with
`--continue-on-collection-errors` (6.5.4): the failing file becomes
file-level error entries, and the other files still run.

**Aborted runs.** If pytest stops before any test runs (for example a
broken top-level `conftest.py`), the plugin's per-test hooks never fire. So
the reporter writes a **start record** as early as it can (a hook wrapper
around the session start, so a conftest that fails to load is still caught,
with its exception and innermost project frame) and an **end record** when
the session finishes. Whether a side **has results** is decided from these
records and the collection reports, not from the exit code: it has results
when both records exist and every file in the run set either reported
tests or reported a file-level error. Otherwise it has none, and step 4 or
5 of section 6.7 decides the verdict, using the start record's exception to
tell whose code failed. A missing record is never read as a failure, and a
missing start record is never read as **breaks tests**.

**Head-only tests.** The base run uses the head's test files, so test IDs
normally match. They don't when an ID is built from data in the source,
such as a parametrize list read from a constant that the change extends. A
test ID that appears only in the head run, while its file ran on both
sides, can't be compared: it is **couldn't check** for that test, and it is
never proof. A test ID that appears **only in the base run** no longer
exists on head, so there is nothing to verify: it gets no class and is
listed in the receipt as a caveat. A test the agent deleted by editing a
test file is caught by the tampering check (6.4), not here.

### 6.5.4 Outcomes, reporting and isolation

"Red" and "green" are not enough. A test can also be skipped, expected to
fail, unexpectedly pass, error in setup or teardown, or never run because
of the project's own options (`-x`, `--lf`, `--sw`, `pytest-xdist`,
`pytest-randomly`). And the traceback in a JUnit report depends on the
project's `--tb` setting, so it can't be used to tell where a failure came
from. So:

- **pytest:** falsifiable ships a small pytest plugin, standard library
  only, loaded with `-p` from the plugin folder. For each test it writes one
  JSON record: test ID, phase (setup, call, teardown), outcome (passed,
  failed, error, skipped, xfailed, xpassed, not run), exception type and
  message, the missing name when there is one (`ImportError.name`,
  `AttributeError.name`, `NameError.name`, or parsed from "cannot import
  name"), whether the exception came from an assertion, and the file path
  of the **innermost project frame**: the innermost stack frame in a file
  inside the worktree, skipping the standard library, `site-packages` and
  `node_modules`; and, separately, the file and module of the **raising
  frame**, the frame that raised the exception wherever it is (so a
  `ConnectionError` raised by `unittest.mock` or `responses` can be told
  apart, 6.6). JUnit XML is not used. It supports Python 3.8 or newer
  and pytest 7 or newer, because it runs in the project's interpreter, not
  the engine's.
- **Jest and Vitest:** falsifiable ships a small reporter file for each,
  plain JavaScript with no packages, loaded by path (`--reporters=<file>`,
  `--reporter=<file>`). It writes the same fields where the runner gives
  them. These files run inside the project's own runner; they are not
  dependencies the project installs. They support Jest 29 and Vitest 1 or
  newer.
- **The same isolation settings on both runs,** appended after the
  project's own options so they win:

  | Runner | Settings |
  |---|---|
  | pytest | `-o cache_dir=<empty folder per run>` (so `--lf` and `--sw` in the project's options find no history and run everything; turning the cache plugin off would make them a usage error), `-p no:randomly`, `-p no:rerunfailures`, `-n 0` when `pytest-xdist` is installed, `--maxfail=0`, `--continue-on-collection-errors` (6.5.3), a separate `--basetemp` per run |
  | Jest | `--ci`, `--runInBand`, `--bail=0` |
  | Vitest | `--sequence.shuffle=false`, `--bail=0`, no file parallelism |
  | Every runner | `PYTHONDONTWRITEBYTECODE=1`, `PYTHONHASHSEED=0`, `TZ=UTC`, `LC_ALL=C.UTF-8`, `CI=true` |

**Which outcomes count.** Each touched test gets exactly one class, from
the **first row that matches**. The inputs are explicit:

- each side's outcome **from its first run** (passed, failed, errored,
  skipped, xfailed, xpassed, not run), with its phase (collection, setup,
  call, teardown) and failure kind (section 6.6). A test's phases combine
  into one outcome per side: the first phase that failed or errored gives
  the outcome, its phase and its kind, so a test whose call passed but
  whose teardown errored is *errored, teardown*; otherwise the call
  phase's outcome counts;
- for an unchanged test that failed on head, its outcome on the
  **plain base** (6.5 step 5): passed, or anything else;
- whether the test is **changed** (added or edited by the agent);
- whether it is **flaky**: the rerun on either side (6.5 step 4) gave a
  different outcome from that side's first run. Reruns are used only for
  this;
- whether **dependency versions changed** and the base ran **without its
  own dependencies** (6.5.1).

| # | Condition | Class |
|---|---|---|
| 1 | Head failed or errored with kind `environment`, in any phase | **Couldn't check** |
| 2 | Flaky on either side | **Couldn't check** |
| 3 | Head failed or errored in any phase, in a changed test | **Tests failing** |
| 4 | Base passed; head failed or errored in any phase | **Breaks tests** |
| 5 | Head failed or errored; unchanged test; passed on the plain base | **Breaks tests** |
| 6 | Base failed or errored; head failed or errored; unchanged test | **Still failing** (a caveat) |
| 7 | Base failed; head passed; dependency versions changed and the base ran without its own dependencies | **Couldn't check** (6.5.1) |
| 8 | Base failed in the call phase with kind `behaviour` or `snapshot`, or in the call or collection phase with kind `missing-name` (6.6); head passed | **Proof**: behaviour, or weak (missing code, snapshot) |
| 9 | Base passed; head passed | **Green on both** |
| 10 | Otherwise | **Couldn't check** |

A pass on the plain base is rerun once like any deciding test; if the rerun
disagrees, the test is flaky (row 2).

**When the base isn't run.** In a change with only test files (6.2), the
source is the same on both sides, so only head runs, plus the plain-base
run for unchanged tests that fail on head. Its tests are classified with
the same table, reading the head outcome alone where a row needs the base:
rows 1 to 3 and 5 as above; any other unchanged test that fails is **still
failing**; a test that passes is **green on both**; anything else is
**couldn't check**.

The table is kept as a data file in the repository, and the exhaustive test
of section 6.7 reads it, so the document and the code can't drift apart.

A fixture the change breaks counts as **breaks tests** for every test that
passed on the base and now errors in setup (row 4), and for every unchanged
test that only fails because the base run borrowed the broken helper too
(row 5), so another test's proof can't hide it. "Still failing" always
means failing on the plain base as well.

So a test that is skipped on the base because of
`skipif(not hasattr(mod, "parse_empty"))` and passes on head is not proof.

## 6.6 Red for the right reason

A test that is red on the base only because something doesn't exist yet
(an `ImportError`, a missing export, a TypeScript compile error) shows that
the change adds code the test uses. It doesn't show that the code behaves
correctly. So base failures are classified:

Every failure, on either side, gets exactly one **failure kind**. This is
the full list; section 6.5.3 assigns kinds to file-level errors, and the
table in section 6.5.4 reads them:

| Failure | Kind | On the base, counts as |
|---|---|---|
| An assertion fails **in the test or a test helper** (an `assert`, an `expect` in Vitest or Jest, a `pytest.raises` block in the test that "did not raise", `pytest.fail` called from test code), or an exception other than an environment error is raised whose **innermost stack frame is in a project source file that exists on the base** | `behaviour` | **Behaviour proof** |
| Import, collection or compile error; a missing name; an `AttributeError` or `TypeError` raised in the test's own code (calling a method the base doesn't have, passing a keyword it doesn't take); "x is not a function" or "x is undefined" — **only when the missing name is added by the change** (below) | `missing-name` | **Weak proof** (missing code), shown as such |
| An environment error: missing files (`FileNotFoundError`, `ENOENT`), permissions, network and connection errors, time-outs, a database or service that can't be reached (DB-API `OperationalError` and `InterfaceError`, and any exception chained from an `OSError`), a missing third-party module, **unless the test arranged it** (next row), and except a missing module imported on a line the change added (kind `source`: the agent's change needs a package that isn't installed, so a test that passed on the base is **breaks tests**) | `environment` | Not proof; **couldn't check** for that test |
| An environment-type exception **the test arranged**: raised by test code, a test helper or a test double (the raising frame is in a test file, a helper, `unittest.mock`, `pytest-mock`, `responses`, `respx` or the runner's mock module), or about a path under the run's own temporary folder (`--basetemp`, `tmp_path`). A retry or timeout fix tested with a mocked `ConnectionError` is the common case | `behaviour` | **Behaviour proof** |
| A snapshot comparison fails, and the stored entry it compares against was added or rewritten by the change (the change wrote the expected value from its own output, so a mismatch shows the output changed, not that it is right) | `snapshot` | **Weak proof**, shown as such |
| A file-level error from a helper, the agent's own test code, or project source (6.5.3) | `helper`, `test-code`, `source` | Not proof; **couldn't check** for that test |
| A crash of the runner, and **anything that matches none of the rows above,** including a missing name that the change doesn't add | `unknown` | **Couldn't check**. When the cause is unclear, falsifiable claims nothing |

A file-level error whose cause is a name the change adds is `missing-name`
(6.5.3), so a new test file that imports a new function is missing-code
proof, as above.

`pytest.raises` and `pytest.fail` raise their failure from inside pytest,
but they count as assertions because the test called them: the innermost
frame that made the call is in the test. A failure pytest or a plugin
raises **on its own**, with no such call in the test (for example failing
an async test because no async plugin is configured), never counts in the
first row; it falls to the last row.

**"Added by the change"** has one definition, used here and in section
6.5.3. A name is added by the change when any of these holds:

- it is defined at module or class level in an added line of a changed
  source file (`def`, `class`, an assignment, an `export`), or it is a
  parameter in an added `def` line (the name is parsed from an "unexpected
  keyword argument" `TypeError`);
- it is re-exported in an added line (`from .x import name`, `export {
  name }`, an `__all__` entry);
- the module it is imported from is a source file the change adds.

The last row changed after the third review. Counting unclear failures as
missing-code proof still claimed *some* proof; any proof that isn't
understood can be false, so unclear failures now claim none.

Vitest needs the missing-code row most. It doesn't type-check, and its import
transform turns a missing named export into `undefined`, so on the base a
new function shows up as "x is not a function" thrown in the test body,
not as an import error. Without these rules that would count as behaviour
proof, the stronger claim.

## 6.7 Verdicts

**Inside a package,** the verdict is decided by this procedure over the
per-test outcomes of section 6.5.4. The **run set** is the touched test
files that are test modules and exist on head; helpers, `conftest.py`, test
data, snapshot files and deleted files are touched tests (6.3) but are not
run on their own. Steps are tried in order and the first that applies
gives the verdict:

1. The tampering check found something (6.4): **unverified**.
2. No source and no test files changed: **skipped**.
3. The check as a whole couldn't run (the time limit passed, the worktrees
   weren't ready, the import check found a module outside the worktree
   (6.5.2), the change is dependency files plus tests with no source and
   the base runs without its own dependencies (6.5.1)): **couldn't
   check**. One exception: if the head run finished before the time limit
   passed and a changed test was red there by rows 1 and 3 of 6.5.4
   (whether or not the reruns ran), the verdict is **tests failing**,
   because that needs no base.
4. The head run couldn't produce results (6.5.3, aborted runs), judged
   from the head's start record: if the cause is an environment error,
   **couldn't check**; if it is the agent's own test code or a changed
   helper, **tests failing**; if it is project source, **breaks tests**
   when at least one touched test passed on the base, else **tests
   failing** when the run set holds a changed test (the agent's code
   doesn't load, so its new tests can't pass); otherwise **couldn't
   check**. This comes before the base, because the base run uses the
   head's helpers: a `conftest.py` the agent broke makes both runs abort,
   and the agent should hear that its test code fails, not that nothing
   could be checked.
5. A base run was needed (source changed) and couldn't produce results:
   **couldn't check**. A change with only test files has no base run, so
   this step doesn't apply to it.
6. Any test is **breaks tests**: **breaks tests**.
7. Any test is **tests failing**: **tests failing**.
8. The run set is empty and source changed. This includes changes whose
   only test edits are helpers, test data or deleted tests.
   - No refactor declared: **no tests**.
   - A refactor declared, but no existing test matches (6.9): **no tests**.
   - A refactor declared and tests match: the matched tests become the run
     set, they run on both sides, and the procedure starts again at step 4
     with them.
9. Any test is a behaviour **proof**: **proven**.
10. Any test is a weak **proof** (missing code or snapshot, 6.6): **proven
    (weak)**. The receipt names the reason. Under a declared refactor, a
    test whose only base failure is `missing-name` (a moved module, with
    test imports updated to the new path) is first run on the plain base,
    with the base's own version of the test; if it passes there, it counts
    as **green on both**, not proof, so a module move reaches step 12.
11. **Tests only**, in either of two cases:
    - the whole change has no source, and no test is **couldn't check**;
    - or this package has only test edits, and every package with changed
      source is **proven**, **proven (weak)** or covered (6.3.1). Packages
      with source are decided first. Here a couldn't-check test is listed
      as a caveat, as it would be inside one proven package, so a test-only
      package beside a proven fix can't turn the overall verdict into
      couldn't check.

    Otherwise steps 12 to 14 apply.
12. A refactor is declared, it isn't one that section 6.8 refuses (declared
    after a **not proven** nudge, with new test cases), and at least one
    test is **green on both**: **refactor, behaviour kept**.
13. At least one test is **green on both**, none is **couldn't check**, the
    base is not uncertain (6.1), and it isn't the case that dependency
    versions changed while the base ran without its own dependencies
    (6.5.1): **not proven**.
14. Otherwise: **couldn't check**. This covers tests that couldn't be
    checked, an uncertain base, a dependency-version change the base ran
    without its own dependencies, and touched tests that were all already
    failing.

When a package is **proven** and some of its tests are couldn't check or
still failing, the receipt lists them and why.

**Across packages (6.3.1)**, problems come first, then uncertain results,
then good ones. The overall verdict is the package verdict that comes first in this order:
**unverified**, **breaks tests**, **tests failing**, **not proven**,
**couldn't check**, **no tests**, **proven (weak)**,
**refactor, behaviour kept**, **tests only**, **proven**, **skipped**. So a
time-out in one package can't hide a broken test in another.

**Tested exhaustively.** Phase 1 includes a unit test that runs the
procedure over every combination of per-test outcome counts (zero, one or
several of each), change kinds and declarations, and checks each against a
table of expected verdicts. It also covers the rules across packages: every
combination of up to three packages, each with source, tests only, or
covered (6.3.1), and each with any package verdict. The procedure always ends in a verdict: step 14
has no condition, and the restart in step 8 happens at most once, because
after it the run set is not empty.

## 6.8 Refactors

For a refactor, tests that are green before and after are the *right*
result: the refactor must not change behaviour. Without a way to say so,
every refactor would be **not proven** and the agent would be sent back for
doing the right thing. False alarms like this are the fastest way to get
uninstalled.

So the agent, or the person, can declare the change a refactor:

```text
falsifiable declare refactor "split parse() into tokenize() and build()"
```

- The declaration is written to the session file with the reason and the
  time. It is a claim, not proof, and the receipt shows it as one, quoting
  the reason, so a reviewer can disagree.
- With a declaration, green-on-both is **refactor, behaviour kept**, and the
  agent is not sent back. **breaks tests** and **unverified** still apply as
  usual, so a declared refactor that changes behaviour, or weakens tests to
  hide it, is still caught.
- A refactor with no touched tests is checked against the existing tests of
  the changed files (section 6.9). That is the only way to show behaviour
  was kept when no test changed.
- The plugin's skill text tells the agent the command exists. The nudge
  message for **not proven** also names it, so an agent that did a refactor
  but forgot to declare it can declare it and stop, in one continuation.
- **Declaring after a nudge is marked.** A declaration made after the agent
  was sent back for **not proven** is shown in the receipt and on the board
  as *"declared after a nudge"*, so a reviewer can weigh it.
- **A refactor doesn't add tests that prove nothing.** If a declaration
  comes after a **not proven** nudge and the change adds new test cases,
  the declaration doesn't change the verdict: it stays **not proven**,
  reported, with the declaration quoted. An agent can't wave away a test
  that proves nothing by calling the fix a refactor. A declaration made
  before any nudge, with new test cases that pass on both sides (tests
  written to pin down behaviour before a refactor), keeps **refactor,
  behaviour kept** and the receipt lists those cases.
- **Declaring before any nudge is not policed.** It stays possible to call
  a fix a refactor up front. The receipt quotes the claim, and
  `falsifiable stats` and the board show how often each repository and
  host declares; a rate far above the share of real refactors is visible to
  the tech lead.
- No model guesses whether a change is a refactor. The declaration is the
  only signal.

## 6.9 No tests

About half of agent pull requests that change code touch no test files
(section 2.1), so **no tests** will be the most common verdict. Sending the
agent back for every one would make falsifiable the noisiest hook in the
session.

- By default, **no tests** is reported in the receipt and the agent stops
  normally. `nudge_on_no_tests = true` in the config sends it back once
  instead, for teams that want every source change tested.
- When a refactor is declared and no test was touched, the engine runs the
  existing tests of the changed source files, inside the same time limit. It finds them in two ways, and runs the union:
  1. **By name.** For `src/pkg/parse.py`: `tests/test_parse.py` and
     `tests/pkg/test_parse.py`. For `parse.ts`: `parse.test.ts` and
     `parse.spec.ts` beside it or in `__tests__`.
  2. **By direct import.** Test files whose own `import` or `from` lines
     name a changed module (`from pkg.parse import`, `import pkg.parse`,
     `from "../parse"`, `require("./parse")`). One level only: a test that
     reaches the module through another module is not followed. This
     catches the common case name matching misses, such as `utils.py`
     tested from `test_api.py`, with one text search and no import graph.

  The matched tests already exist on the base, so they run on **both
  sides** and are classified like any other (6.5.4): all green on both is
  **refactor, behaviour kept**; one that passed on the base and fails on
  head is **breaks tests**; one that fails on both is **still failing**. If
  no test file matches, the verdict stays **no tests**.

  A full import graph is not planned. It is slow and different per
  language. The evaluation set (section 13) measures how many declared
  refactors find at least one test this way; a graph is reconsidered only
  if that number is low.
