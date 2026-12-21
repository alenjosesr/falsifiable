# falsifiable: the base, the runs and the worktrees

How a check picks the code before the change, builds two equal trees
and runs the tests in them without touching the person's files.

Part of [ADR 0001](../adr/0001-falsifiable.md). Section numbers match the
ADR's, so a reference such as "(6.5.4)" or "step 14 of 6.7" means the same
section wherever it is written; the ADR's [section map](../adr/0001-falsifiable.md#where-the-details-are)
says which file holds each one.

## 6.1 Base and change

- **Inside an agent session (hooks):** the base is a snapshot of the working
  tree **when the session starts**, taken by a session-start hook before the
  agent can edit anything. The change is everything between that snapshot
  and the current working tree, including uncommitted files. If the agent
  commits during the session, the base stays where it was, so a committed
  fix is still proven against the code before it.
  - **Snapshot, not `HEAD`.** The person may have uncommitted work when the
    session starts. That work is not the agent's change, so the base must
    include it. The engine writes the working tree, untracked files
    included and ignored files excluded, to a commit object through a
    temporary index (`GIT_INDEX_FILE`, `git add -A`, `git write-tree`,
    `git commit-tree`). This leaves the person's index, branch and files
    untouched. The temporary index starts as a **copy of `.git/index`**, so
    `git add -A` only re-hashes files whose size or time changed, instead
    of the whole tree; on a large repository that is the difference between
    milliseconds and many seconds. The commit is kept alive by the ref
    `refs/falsifiable/session-<id>` and recorded in
    `.git/falsifiable/session-<id>.json`. Refs older than 7 days are
    removed.
  - **Why at session start.** An earlier draft recorded the base at the
    first check, which runs at the end of the first turn. By then the agent
    may already have committed its fix, and the check would compare the fix
    with itself.
  - **Two hooks, first one wins.** The snapshot is taken by whichever runs
    first: the session-start hook or the first prompt-submit hook of the
    session. Both run before the agent edits anything. The snapshot is
    idempotent: if the session file already has a base, the second hook
    does nothing. So one missed event can't leave a wrong base. If neither
    ran (for example the plugin was installed mid-session), the first check
    falls back to `HEAD` and marks the base **uncertain**: if the agent
    committed in the first turn, `HEAD` already holds its fix, so a
    caveat alone would let a false **not proven** through.
  - **"First prompt" must really be first.** The prompt hook can't count
    prompts reliably (after Codex's `/hooks` trust step or a mid-session
    install, its first run may be the third prompt). So it takes the
    snapshot only when the session transcript the host passes to hooks
    (`transcript_path`) shows no tool call before it. Without a transcript,
    or with earlier tool calls, it snapshots anyway and marks the base
    **uncertain**.
  - **Time limit.** Both hooks are registered with an explicit timeout of 30
    seconds. In Claude Code and Codex these hooks run before the session or
    the prompt goes on, so the snapshot can delay the start by up to that
    long; seeding the index (above) keeps it short. A snapshot that doesn't
    finish in time is abandoned. The first-prompt hook tries again only if
    it hasn't run yet, because it still runs before the agent edits.
  - **Never at check time.** If no hook finished a snapshot, the first check
    falls back to `HEAD` and marks the base **uncertain**, as when neither
    hook ran. A snapshot
    taken at the first check would already hold the first turn's edits, and
    their modification times would all be earlier than the check, so the
    race rule below couldn't catch it: the agent's change would vanish from
    the comparison.
  - **Races.** Some hosts don't wait for the session-start hook (Cursor's
    docs call `sessionStart` fire-and-forget), so the agent could edit
    files while the snapshot is being taken. The hook records its start
    time. If any file in the snapshot has a modification time later than
    that, the base is marked **uncertain**. With an uncertain base, a
    result that would be **not proven** becomes **couldn't check**, and
    the agent is never sent back, because part of the agent's change may
    already be in the base.
  - **The person moved `HEAD`.** If the reflog shows a checkout, pull,
    rebase, merge or reset since the base was taken **that brought in
    commits not made in this session**, the base is marked **uncertain**:
    upstream changes, including other people's test edits, would otherwise
    be blamed on the agent. These don't count, because they bring in
    nothing: plain commits; entries whose old and new commit are the same
    (`git checkout -b`, `git switch -c`, and the `reset: moving to HEAD`
    that `git stash` writes, often run precisely to see a test fail without
    the fix); `commit --amend` of a commit made since the base; and resets
    or checkouts to a commit made since the base. "Made since the base"
    means reachable from `HEAD` now and not from the base's `HEAD` commit,
    with a reflog entry of its own in this session.
  - **What "uncertain" does.** It never outranks a real result. It turns a
    result that would be **not proven** into **couldn't check**, the agent
    is never sent back while the base is uncertain, whatever the verdict
    (section 8), and the receipt shows the reason (section 6.7). Since
    ordinary branch and stash commands no longer make the base uncertain,
    this stays rare.
  - **Git paths.** Every path this ADR writes as `.git/...` means the path
    `git rev-parse --git-path` gives, so linked worktrees, where `.git` is a
    file, work like any checkout. Session files live under each worktree's
    own git folder (`--git-dir`), keyed by worktree; refs and shared caches
    live under `--git-common-dir`.
- **From the CLI:** `--base <ref>` (default: the merge base of `HEAD` and the
  default branch). The change is from that base to the working tree.

Untracked files count as part of the change, except files ignored by
`.gitignore`.

The change is everything that differs from the base, whoever made it. Edits
the person makes during the session, and edits by another agent session in
the same working tree, count as part of it. The receipt says so in one
line, so a reviewer doesn't read the whole change as the agent's.

## 6.5 Running the tests

**Two equal trees.** Both runs happen in worktrees that the engine owns,
never in the person's working tree. The rule is: **the two trees differ by
exactly the source part of the change, and nothing else.** Anything else
that differs, such as an ignored `.env` file, a generated module, a stale
cache or a leftover database file, could make the base fail for a reason
that has nothing to do with the change, and that would be a false proof.

- **Head tree.** At the start of each check, the engine snapshots the
  working tree the same way as the base (section 6.1: a temporary index
  seeded from the real one, written to a commit object, the person's files
  untouched) and checks that commit out in the session's **head worktree**.
  Edits the agent makes while a check runs don't leak into it, and the
  check never writes into the person's tree: no `__pycache__`, no
  `.pytest_cache`, no temporary files.
- **Base tree.** The session's **base worktree**, checked out at the base
  snapshot, plus the head version of every changed file that isn't source
  or a dependency file (section 6.2): tests, helpers, snapshot files and
  test data. So the two trees differ only in source files, and in
  dependency files when those changed (6.5.1).
- **Overlay.** Some files the tests need aren't in git at all: an ignored
  `.env`, a generated `_version.py` or `*_pb2.py`, a built extension
  module. The config's `overlay` lists patterns for these, and the engine
  copies them from the person's working tree into **both** trees, so they
  are the same on both sides and can't create a difference. If a run fails
  because a file is missing that exists, ignored, in the person's tree, the
  verdict is **couldn't check** with a hint to add it to `overlay`.
  - The overlay can't add a difference, but it can **hide** one. A
    `*_pb2.py` generated from a changed `.proto`, or a `.so` built from
    changed C, C++ or Cython, would be the same stale file on both sides.
    So when a changed file is the source of a generated file the overlay
    or the import path brings in (`.proto`, `.pyx`, `.c`, `.cpp`), the
    result is **couldn't check**, unless `build_command` is set; then it
    runs in each tree before its run.
  - setuptools-scm's version file (`version_file` or `write_to` in
    `[tool.setuptools_scm]`) is overlaid automatically: it is generated,
    ignored, and doesn't change behaviour, and without it many libraries
    would fail to import in every worktree.
- **The same settings on both sides:** the same interpreter and installed
  dependencies (6.5.1), the same import-path rules (6.5.2), the same
  working folder relative to the package, the same isolation settings
  (6.5.4), and **the same runner configuration**. The engine writes the
  head's pytest settings (from whichever of `pyproject.toml`, `pytest.ini`,
  `setup.cfg` or `tox.ini` holds them, read with `tomllib` or
  `configparser`) into one ini file and passes it with `-c` to both runs;
  for Jest, the head's config is passed with `--config`. Otherwise a base
  that keeps its own `pyproject.toml` because dependencies changed would
  also keep its old runner settings, and a test could fail on the base for
  that reason alone (for example a missing `asyncio_mode = "auto"`).
- **The interpreter** is found in this order: `python` in the config; the
  `VIRTUAL_ENV` the hook or CLI was started with; `.venv/` or `venv/` in the
  repository root; otherwise **couldn't check** with a hint. Tests always
  run as `<python> -m pytest <falsifiable's arguments>`, so nothing is
  installed or synced in a worktree. `test_command`, when set, is a prefix
  that falsifiable appends its arguments to (for example `uv run --frozen
  --offline`); a command that tries to reach the network fails, and the
  result is **couldn't check**.

Then:

1. **Head run.** Run the touched test files that exist on head, in the head
   tree, with falsifiable's own reporter (6.5.4) and with snapshot writing
   off:

   | Runner | Snapshots |
   |---|---|
   | pytest | syrupy fails on a missing snapshot unless `--snapshot-update` is given; it never is |
   | Vitest | run with `CI=true`, so new snapshots fail instead of being written, and never with `-u` |
   | Jest | `--ci`, so new snapshots fail instead of being written, and never with `-u` |

2. **Base run.** The same test files, run the same way, in the base tree.
3. **Compare** the two runs test by test, by test ID (6.5.3, 6.5.4).
4. **Rerun** the tests that decide the verdict, once more, **on both
   sides**: every test that would count as proof (failed on base, passed on
   head) and every test that failed on head. If either side's rerun
   disagrees with its first run, the test is **flaky** and can't count as
   proof. Rerunning only the failing side would let a test that fails half
   the time give a false proof about a quarter of the time.
5. **Plain-base run, only when needed.** The base run uses the head's
   helpers, so a fixture the agent broke fails on both sides and would look
   like a test that was already failing. So every **unchanged** test that
   fails on head is run once more on the **plain base snapshot**, with the
   base's own test files and helpers: the base worktree is reset to the
   base snapshot (6.5.5) without the head's files, after the other runs,
   and the overlay is copied in again, because the reset removes it. If it
   passes there, the change broke it (6.5.4). The same run also takes the
   tests that step 10 of 6.7 sends there under a declared refactor. It is
   usually empty, so it costs nothing in the common case.
6. **Reset** both worktrees (6.5.5).

### 6.5.1 When dependencies changed

If dependency files changed (`pyproject.toml` dependencies,
`requirements*.txt`, `package.json` dependencies, lock files), the base run
may need the base's own dependencies. Installing them needs the network and
takes minutes, which would break two goals (no network, fast). So:

| Where | Base run uses |
|---|---|
| Hooks and `falsifiable check` (local) | The head's installed dependencies, with a caveat in the receipt naming the changed files. `install_command`, when set, installs the base's into a **separate base environment** (below) |
| `falsifiable check --install-base` (CI) | The base's own dependencies, installed with `install_command`, or detected from the lock file when it is not set (`uv sync --frozen`, `npm ci`, `pnpm install --frozen-lockfile`, `yarn install --immutable`). The network and the time are available there |

**The base environment never touches the person's.** Both runs use one
interpreter by default (6.5), so installing the base's dependencies into it
would overwrite the person's virtual environment. So base dependencies
always go into a separate environment under falsifiable's cache folder,
keyed by the hash of the base's dependency files and reused while it
matches:

- **Python:** falsifiable creates it with `<python> -m venv`, and runs
  `install_command` (or the detected lock-file command) in the base
  worktree with `VIRTUAL_ENV` and `UV_PROJECT_ENVIRONMENT` pointing at it
  and `PATH` starting with its `bin/` folder, as activation does, so a bare
  `pip` or `python` in the command is the base environment's, not the
  person's.
  Afterwards it checks that the person's environment is unchanged (its
  `site-packages` listing and modification times); if it changed, the
  result is **couldn't check** with a warning naming the command.
- **Node:** the install runs in the base worktree, into its own
  `node_modules`.
- **An existing environment:** `base_python` in the config, or
  `--base-python <path>`, names an interpreter whose environment already
  holds the base's dependencies. Nothing is installed. The evaluation
  (section 13) uses this.

The base run then uses that environment's interpreter; everything else in
"the same settings on both sides" (6.5) still holds.

This is right for most fixes: the old code doesn't import a dependency that
only the change adds. The one trap is a fix that **is** a dependency change,
such as a version bump, where the old code would run on the new version and
pass. So when the change touches only dependency files and tests, with no
source files and the base runs without its own dependencies, the verdict
is **couldn't check**, with the reason and a hint to set `install_command`
or rely on the CI run. It is never **not proven**. With the base's own
dependencies, the base run happens and the change is judged like any
other.

A second trap: when dependency **versions** changed and the base runs on
the head's versions, neither side of the base run means what it should.

- The old code can **fail** inside its own source because a library changed
  under it, which would look like behaviour proof. So a test that fails on
  the base can't be proof: it is **couldn't check** for that test.
- The old code can **pass** on the new library when the fix *is* adapting to
  it (a bump of `urllib3` plus a changed call), which would look like a test
  that proves nothing. So green on both can't give **not proven**: the
  package verdict is **couldn't check** (6.7, step 14), with the reason and
  a hint to set `install_command` or rely on the CI run.

Both apply only when the base runs **without its own dependencies**. The
base has its own dependencies when any of these is set **and worked**:
`install_command`, `base_python` (or `--base-python`), or `--install-base`.
An install that fails, or a `base_python` that doesn't run, is **couldn't
check** with the error, never a quiet fallback to the head's dependencies
with the version guards off. Every rule in
this ADR that depends on dependency versions uses this one definition.
**"Versions changed"** has one definition: a package that is on both sides
has a different resolved version in a lock file, or, with no lock file, a
different version specifier in a dependency file. Adding or removing a
package doesn't count; the old code doesn't import a package only the
change adds.

### 6.5.2 The base run must import the base's code

Reusing the head's dependencies has a trap. Most projects install their own
code into those dependencies as a link back to the original checkout:

- **Python:** an editable install (`pip install -e .`, `uv sync`,
  `poetry install`) adds a `.pth` file or import hook that points at the
  original checkout's source folder. In the base worktree, `import mypkg`
  would still load the head's code.
- **Node:** npm, pnpm and Yarn workspaces link workspace packages in
  `node_modules` back to the original checkout, so an import of a sibling
  package loads the head's code.

If this is missed, the base run tests the head's code, every touched test
passes on both sides, and the verdict is a false **not proven**. Since both
runs now happen in worktrees (6.5), the same trap applies to the head run,
which would test the person's tree instead of the head snapshot. So the
rules below apply to **both** runs, each with its own worktree:

1. **Python:** run with the worktree's source folders first on
   `PYTHONPATH`, for **every package in the repository**, not only the one
   whose tests run (`src/` when it exists, else the package root, plus any
   `packages`/`package-dir` folders named in its `pyproject.toml`), and with
   the worktree as pytest's `rootdir`. In a uv or Poetry workspace, a fix in
   `libs/core` tested from `apps/api/tests` would otherwise import `core`
   through its editable install from the person's checkout, which has the
   fix, and give a false **not proven**. falsifiable's reporter folder is
   also on `PYTHONPATH`, because `-p` takes a module name.
2. **Node, from 0.2:** run the base with a `node_modules` folder in the
   worktree whose workspace links point into the worktree, and whose other
   entries link to the head's installed packages. **In 0.1**, a package
   whose `node_modules` holds workspace links into the repository gets
   **couldn't check** for its base run, with the reason. A wrong answer is
   worse than none.
3. **Check it worked.** In each run, after collection (16.2 has how), the
   engine imports or resolves
   **every changed source module that exists on both sides**, and if there
   is none, the package's root module (the top-level package's
   `__init__.py`, or the `main` or `exports` entry of its `package.json`),
   and confirms each file path is inside that run's worktree. A module that only the change adds can't be used,
   because it doesn't exist on the base; checking it would give a false
   **couldn't check** for every feature that adds a module. The check
   **fails only when a module resolves outside the worktree**; then the
   verdict is **couldn't check** with the path it found, never a guess. A
   module that raises on import, or a run that aborted before the check
   could run, is not a failed check: it goes to the head and base rules
   (6.7 steps 4 to 7), so a source error the agent made is still **tests
   failing** or **breaks tests**.
4. **Fixtures.** The test fixtures include a `src/` layout with an editable
   install and a flat layout, which must reach **proven** on a real fix, and
   an npm and a pnpm workspace, which must reach **couldn't check** in 0.1
   and **proven** from 0.2.

### 6.5.5 The worktrees: lifecycle, safety and disk

- **Built once, in the background.** The base and head worktrees are
  created once per session, right after the snapshot, by a fully detached
  process (a new session on Unix). A `ready` marker is written last. A check
  waits for it within its time budget, and otherwise is **couldn't check**.
- **A clean git environment.** Every git command the engine runs, and every
  test process, starts with **all inherited `GIT_*` variables removed**
  (`GIT_DIR`, `GIT_INDEX_FILE`, `GIT_WORK_TREE`, `GIT_OBJECT_DIRECTORY` and
  the rest), and the engine then sets only what it needs, explicitly,
  addressing each repository and worktree with `git -C <path>`. When
  `falsifiable check --strict` runs from a pre-commit hook during `git
  commit -a`, git exports `GIT_INDEX_FILE` pointing at a temporary index;
  an inherited value would make a worktree checkout write the snapshot's
  tree into the person's commit. The guards below also check `git
  rev-parse --git-dir`, not only `--show-toplevel`. Tests that call git
  themselves (setuptools-scm, GitPython) then see the worktree, not the
  person's repository.
- **No hooks or filters.** Every git command the engine runs uses `-c
  core.hooksPath=<an empty folder>` and `GIT_LFS_SKIP_SMUDGE=1`, so a
  repository's post-checkout hooks (husky, lefthook, a `uv sync` hook) and
  smudge filters never run in the worktrees. A hook that ran `uv sync`
  there could point the person's editable install at the cache. An LFS
  pointer file among the files a run needs makes the result **couldn't
  check** (6.10).
- **Reset at the start and the end of every check:** `git checkout --force
  <snapshot>` and `git clean -ffdx` with exclusions for a short allowlist
  of cache folders (the linked `node_modules`, Vite's, Jest's and
  TypeScript's caches). Resetting at the start too covers a host that kills
  the hook at its time limit before the reset at the end runs. Cleaning
  ignored files as well means files a test wrote can't carry into the next
  check.
- **Guarded.** Before any reset or clean, the engine checks that the folder
  holds falsifiable's marker file, that `git rev-parse --show-toplevel` is
  a path under falsifiable's cache folder, and that it is not the person's
  checkout or any other worktree in `git worktree list`. The path is
  computed by the engine from the repository and session id, never taken
  only from a session file that the agent could edit.
- **Processes.** Each test run starts in its own process group, which is
  killed when the run ends or times out, so servers and watchers that tests
  start don't outlive the check.
- **One check at a time per base worktree.** An OS file lock (`flock` on
  Unix) per base tree id makes checks that share a base worktree take
  turns, and makes two sessions with the same base build it only once.
  Parallel agents in separate linked worktrees, now a common setup,
  usually have different bases and run in parallel, as their own test runs
  already do. `check_lock = "repository"` in the config makes every check
  in the repository take turns, for projects whose tests fight over fixed
  ports or a shared database. Waiting counts against the time budget.
- **Disk.** Base worktrees are keyed by the snapshot's tree id and shared by
  sessions with the same base, each holding a lease. A worktree is removed
  when its last lease ends (on the host's session-end hook where there is
  one), after 7 days, or when the cache passes `cache_max_gb` (default 5),
  least recently used first. Untracked files larger than
  `snapshot_max_file_mb` (default 50) are left out of snapshots, with a
  caveat. Receipts are kept for 90 days, up to 1,000 per repository.
- **From the CLI,** without a session, both worktrees are created for the
  one check and removed after it.
- **Phasing.** Phase 1 (the CLI) needs only one-check worktrees, the
  guards, the reset, process groups, the lock and the hook and filter
  settings. The background build, leases, sharing by tree id and size-based
  eviction come with the first adapter in phase 2.

## 6.10 What it won't check

Each of these is detected and answered with **couldn't check** and the
reason, never with a guess:

- **Submodules:** edits inside a submodule, or packages that live in one.
  The worktrees don't populate submodules.
- **Git LFS files** whose objects aren't stored locally, and **partial or
  blobless clones**: checking out the worktrees would fetch from the
  network. The engine sets `GIT_NO_LAZY_FETCH=1` and fails closed.
- **Sparse checkouts:** the worktrees would be full checkouts.
- **Shallow clones** without an explicit `--base`, and **repositories with
  no commits** (from the CLI).
- A **read-only** git folder or cache folder; **bare repositories**;
  setups using `core.worktree`.
- **A repository found only through `GIT_DIR` or `GIT_WORK_TREE`** set by
  the person (a bare dotfiles repository, for example). The engine reads
  these once, before it removes inherited `GIT_*` variables (6.5.5); if
  they point somewhere other than what `git -C <working folder>` finds on
  its own, the result is **couldn't check**, rather than a guess about
  which repository was meant.
- **Test IDs built from absolute paths or runtime data,** which differ
  between the two worktrees.
- **Windows,** for the hooks in 0.1. Path handling, file locks during reset
  and long paths need their own CI before it is supported. The CLI runs
  there on a best-effort basis.
