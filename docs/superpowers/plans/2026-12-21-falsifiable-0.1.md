# falsifiable 0.1 (engine, CLI, Claude Code plugin) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working falsifiable for pytest projects: the engine and `falsifiable` CLI, the Claude Code plugin (base snapshot, end-of-turn check, one nudge, `/falsifiable` on and off, receipts), the HTML board in the Control Room design, and the evaluation harness tried on a few real pull requests.

**Architecture:** A standard-library Python package (`src/falsifiable`) does every decision; the repository root is also the Claude Code plugin and its marketplace, whose hooks call `bin/falsifiable hook <event>`. Tests run in two engine-owned git worktrees that differ only by the change; a bundled pytest plugin writes one JSON line per test phase; a first-match table classifies each test and a fixed procedure gives the verdict.

**Tech Stack:** Python 3.9+ standard library (vendored `tomli` for 3.9 and 3.10), git, pytest 7+ in the project under test; dev: uv, pytest, ruff; docs: SVG written by a Python script, board screenshots with headless Chrome.

**Spec:** `docs/adr/0001-falsifiable.md` and `docs/design/*.md`. Section numbers below (6.5.4, 6.7 step 11, ...) are the spec's.

## Global Constraints

- Engine, CLI and board: Python 3.9 or newer, standard library only, plus vendored `tomli` (MIT) used only when `tomllib` is missing (12).
- The pytest reporter: Python 3.8+, pytest 7+, imports nothing from the engine; its folder holds only the reporter (12).
- No network, no model, no telemetry from falsifiable itself (11). `receipt --pr` calls `gh` only when the person runs it (16.1).
- Never write into the person's working tree, index, branch or environment (6.1, 6.5, 6.5.1). All git calls strip inherited `GIT_*`, use `-c core.hooksPath=<empty dir>`, `GIT_LFS_SKIP_SMUDGE=1`, `GIT_NO_LAZY_FETCH=1` (6.5.5).
- No `shell=True` anywhere; every subprocess gets an argument list.
- Verdict names exactly: `proven`, `proven (weak)`, `not proven`, `breaks tests`, `tests failing`, `unverified`, `couldn't check`, `no tests`, `tests only`, `refactor, behaviour kept`, `skipped` (6.7).
- Cross-package order exactly: unverified, breaks tests, tests failing, not proven, couldn't check, no tests, proven (weak), refactor behaviour kept, tests only, proven, skipped (6.7).
- Defaults (10): `mode = "nudge"`, `timeout_seconds = 120`, `cache_max_gb = 5`, `snapshot_max_file_mb = 50`, `nudge_on_no_tests = false`, `check_lock = "worktree"`.
- Snapshot and worktree refs: `refs/falsifiable/session-<id>`, expire after 7 days; receipts kept 90 days, at most 1,000 (6.1, 6.5.5).
- Hooks: SessionStart and UserPromptSubmit timeout 30 s; Stop timeout `timeout_seconds + 30` (6.1, 7).
- Out of scope for this plan (spec says later): Vitest/Jest, Codex, Cursor, the band, Node workspaces, the per-host sandbox (11, phase 2). A JavaScript package gets **couldn't check** with "runner not supported yet".
- Design language: Control Room tokens from the website (`--bg #0a0c0b`, `--accent #b6ff4a`, info `#5fe0d2`, warn `#ffb547`, bad `#ff7a6b`; light: `#f4f5f0`, `#2f6b00`), glass tiles, Archivo/Inter/JetBrains Mono with system fallbacks, no web fonts.

## Review Focus

1. **A repository with uncommitted work and an agent that commits mid-session.** The base must be the session-start snapshot, and the person's files, index and branch must be byte-identical after a check. → Task 3 test `test_snapshot_leaves_index_and_tree_untouched`, Task 9 `test_agent_commit_is_still_checked`.
2. **A pytest project whose `addopts` has `-x`, `-n auto`, `--lf` or `-p randomly`.** Isolation flags must win and every touched test must report. → Task 5 `test_isolation_flags_override_addopts`.
3. **A test file that imports a name the fix adds (collection error on base).** Must be weak proof, never "no results". → Task 9 `test_new_import_is_weak_proof`.
4. **The Stop hook on a turn that ends in a question, a second continuation, or a crash.** Must never block; a crash lets the agent stop. → Task 11 tests.
5. **Hostile test names and messages (HTML, `@mentions`, backticks) in receipts and the board.** Must be escaped. → Task 10 `test_receipt_escapes_hostile_names`, Task 12 `test_board_escapes_html`.

---

### Task 1: Project skeleton, gitx and config

**Files:**
- Create: `pyproject.toml`, `Makefile`, `.gitignore` (extend), `src/falsifiable/__init__.py`, `src/falsifiable/__main__.py`, `src/falsifiable/gitx.py`, `src/falsifiable/config.py`, `src/falsifiable/_vendor/tomli/` (+ `LICENSE`), `tests/conftest.py`, `tests/helpers.py`, `tests/test_gitx.py`, `tests/test_config.py`, `.github/workflows/ci.yml`

**Interfaces:**
- Produces:
  - `gitx.git(args: list[str], cwd: Path, env: dict | None = None, check=True, input: bytes | None = None) -> str`
  - `gitx.clean_env(extra: dict | None = None) -> dict` (strips `GIT_*`, adds the three safety settings)
  - `gitx.RepoPaths(toplevel: Path, git_dir: Path, common_dir: Path)`; `gitx.repo_paths(cwd: Path) -> RepoPaths` (raises `gitx.NotARepo`)
  - `gitx.unsupported(paths: RepoPaths, explicit_base: bool) -> str | None` (6.10 reasons, including user-set `GIT_DIR`/`GIT_WORK_TREE` that disagree)
  - `config.Config` dataclass with every key of section 10; `config.load(package_dir: Path, root: Path) -> Config` (package `[tool.falsifiable]` wins over root; `falsifiable.toml` also read)
  - `config.read_toml(path: Path) -> dict` (tomllib or vendored tomli)
  - `tests/helpers.Repo(tmp_path)`: `.write(path, text)`, `.commit(msg) -> sha`, `.git(*args)`, `.run_check(**kw)`
- `pyproject.toml`: name `falsifiable`, version `0.1.0`, `requires-python = ">=3.9"`, no dependencies, script `falsifiable = "falsifiable.cli:main"`, build backend hatchling, dev group `pytest>=8`, `ruff`. Ruff: line length 100, rules E,F,I,B,UP (target py39).

- [ ] Write tests: `test_clean_env_strips_git_vars` (set `GIT_INDEX_FILE`, `GIT_DIR`; result has neither; has `GIT_LFS_SKIP_SMUDGE=1`, `GIT_NO_LAZY_FETCH=1`), `test_repo_paths_in_linked_worktree` (`git worktree add`; `git_dir != common_dir`), `test_unsupported_detects_submodule_shallow_sparse_bare`, `test_config_defaults_match_section_10`, `test_package_config_overrides_root`.
- [ ] Run `uv run pytest tests/test_gitx.py tests/test_config.py` → fail; implement; → pass.
- [ ] CI: jobs `lint` (ruff check, ruff format --check) and `test` (matrix 3.9, 3.13; `uv run pytest`).
- [ ] Commit `feat: project skeleton, git helpers and config`.

### Task 2: Change analysis and dependency versions

**Files:** Create `src/falsifiable/changes.py`, `src/falsifiable/deps.py`, `tests/test_changes.py`, `tests/test_deps.py`

**Interfaces:**
- Consumes: `gitx.git`.
- Produces:
  - `changes.ChangedFile(path: str, status: str  # A M D R, old_path: str | None, kind: str  # test|source|deps|runner|inert, package: str)`
  - `changes.Change(base: str, head: str, files: list[ChangedFile], source_changed: bool, packages: dict[str, Package])`; `Package(path: str, runner: str  # pytest|js|none, tests: list[str], source: list[str])`
  - `changes.analyze(root: Path, base: str, head: str, cfg: Config) -> Change`
  - `changes.added_lines(root, base, head, path) -> dict[int, str]` (head line number → text)
  - `changes.names_added(root, base, head, change) -> set[str]` (6.6 "added by the change": `def`/`class`/assignment at indent ≤ 4, `export`, re-exports, `__all__` entries, params of added `def` lines; plus module names of added source files)
  - `deps.versions_changed(root, base, head, change) -> bool` (6.5.1 definition: lock files `uv.lock`, `poetry.lock`, pinned `requirements*.txt`; otherwise specifier changes for packages on both sides; additions/removals don't count)
- Rules: test patterns and test-data folders of 6.3; `pyproject.toml`, `setup.cfg`, `tox.ini`, `package.json` classified per table/section by comparing base and head (6.2); inert list `*.md`, `*.rst`, `docs/**`, images, `LICENSE*`; packages from nearest `pyproject.toml` / runner `package.json` (6.3.1); `source_changed` is whole-change and counts dependency files only when the caller says the base has its own dependencies.

- [ ] Tests: `test_classifies_tests_source_inert`, `test_pyproject_dependency_only_change_is_deps`, `test_pyproject_pytest_table_change_is_runner`, `test_tests_data_folder_is_test`, `test_monorepo_packages`, `test_names_added_def_class_export_param`, `test_versions_changed_lock_vs_added_package`.
- [ ] Fail → implement → pass. Commit `feat: change analysis and dependency versions`.

### Task 3: Snapshots and the session file

**Files:** Create `src/falsifiable/snapshot.py`, `src/falsifiable/session.py`, `tests/test_snapshot.py`, `tests/test_session.py`

**Interfaces:**
- Produces:
  - `snapshot.take(paths: RepoPaths, max_file_mb: int) -> Snapshot(commit: str, tree: str, head_commit: str | None, extra_files: int, skipped_large: list[str], started: float)` (temp index copied from the real one, `add -A`, `write-tree`, `commit-tree`; untracked files over the limit left out)
  - `snapshot.race_suspect(root, snap) -> bool` (any snapshot file mtime > `started`)
  - `snapshot.head_moved(paths, snap) -> str | None` (6.1 reflog rule; returns reason or None)
  - `session.Session` (format version 1): `id, base_commit, base_tree, base_head, base_uncertain: str | None, mode: str | None, switches: list, declarations: list, nudges: list, created`; `session.load(paths, sid) -> Session | None`; `session.save(paths, s)`; `session.ensure_base(paths, sid, transcript_path, cfg) -> Session` (idempotent, first-hook-wins, transcript check of 6.1)
  - `session.trusted(root) -> bool`; `session.trust(root, how: str)`; `session.register_repo(root)` (state dir `~/.local/state/falsifiable/`, `XDG_STATE_HOME` respected)
  - Refs `refs/falsifiable/session-<id>`; `session.prune(paths)` removes refs and session files older than 7 days.

- [ ] Tests: `test_snapshot_leaves_index_and_tree_untouched` (staged + unstaged + untracked files; `git status --porcelain` and the index file bytes identical before and after), `test_snapshot_includes_untracked_excludes_ignored`, `test_snapshot_skips_large_untracked`, `test_ensure_base_is_idempotent`, `test_transcript_with_tool_call_marks_uncertain`, `test_head_moved_ignores_checkout_b_and_stash`, `test_head_moved_flags_pull_of_outside_commit`.
- [ ] Fail → implement → pass. Commit `feat: base snapshots and session state`.

### Task 4: Worktrees

**Files:** Create `src/falsifiable/worktrees.py`, `tests/test_worktrees.py`

**Interfaces:**
- Produces:
  - `worktrees.cache_root() -> Path` (`$XDG_CACHE_HOME/falsifiable` or `~/.cache/falsifiable`, mode 0700)
  - `worktrees.Tree(path: Path, commit: str)`; `worktrees.acquire(paths, commit, role: str  # base|head) -> Tree` (keyed by tree id under `cache_root()/<repo hash>/`, created with `git worktree add --detach`, marker file, reused when present)
  - `worktrees.reset(paths, tree, commit)` (guards of 6.5.5, then `checkout --force` and `clean -ffdx` with the cache allowlist)
  - `worktrees.overlay(person_root, tree, patterns: list[str])` (plus setuptools-scm version file automatically)
  - `worktrees.apply_files(paths, tree, head_commit, files: list[ChangedFile])` (head versions of test files; head deletions and renames applied)
  - `worktrees.lock(paths, key: str, timeout: float) -> ContextManager` (`fcntl.flock`, per base tree id; `"repository"` key when `check_lock = "repository"`)
  - `worktrees.evict(paths, max_gb: float)` (7 days, then LRU over the cap)
- Guard failure raises `worktrees.GuardError`; never touches a path outside `cache_root()`.

- [ ] Tests: `test_reset_refuses_person_checkout`, `test_reset_refuses_without_marker`, `test_apply_files_brings_head_tests_and_deletions`, `test_overlay_copies_ignored_env_file`, `test_lock_serialises`, `test_evict_removes_oldest`.
- [ ] Fail → implement → pass. Commit `feat: engine-owned worktrees with guards`.

### Task 5: The pytest reporter and runner

**Files:** Create `src/falsifiable/reporters/falsifiable_reporter.py`, `src/falsifiable/pytest_runner.py`, `tests/test_reporter.py`, `tests/test_pytest_runner.py`

**Interfaces:**
- Reporter (env `FALSIFIABLE_REPORT=<jsonl path>`, `FALSIFIABLE_TREE=<worktree>`, `FALSIFIABLE_IMPORT_CHECK=<json list of module names>`) writes lines:
  - `{"type":"start","pid":..}` at import; `{"type":"conftest_error", ...exc}` from a hookwrapper on `pytest_load_initial_conftests`
  - `{"type":"test","id","file","phase","outcome","exc_type","exc_mro","message","missing_name","from_assert","frame_file","frame_line","raise_file","raise_module"}` from `pytest_runtest_logreport` + `pytest_exception_interact`
  - `{"type":"collect_error","file", ...exc}`; `{"type":"collected","file","ids":[...]}`
  - `{"type":"import_check","module","file","inside":bool,"error":str|null}`; `{"type":"end","exitstatus"}`
- Runner produces:
  - `pytest_runner.RunResult(records: list[dict], has_results: bool, start_error: dict | None, timed_out: bool, exitstatus: int | None, duration: float)`
  - `pytest_runner.run(tree: Path, package: str, files: list[str], python: str, cfg: Config, timeout: float, import_check: list[str], person_root: Path, label: str) -> RunResult`
  - `pytest_runner.find_python(cfg, root) -> str | None` (6.5 order) and `pytest_runner.write_ini(head_root, package) -> Path` (head's pytest settings from `pyproject.toml` / `pytest.ini` / `setup.cfg` / `tox.ini` into one ini, written outside the tree)
- Command: `[python, -m, pytest, -c, ini, --rootdir, <pkg dir in tree>, -p, falsifiable_reporter, -o, cache_dir=<tmp>, -p, no:randomly, -p, no:rerunfailures, (-n, 0 if xdist importable), --maxfail=0, --continue-on-collection-errors, --basetemp=<tmp>, -q, -rN, *files]`. Env: `clean_env` + `PYTHONPATH=<reporter dir>:<all package source dirs in tree>`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONHASHSEED=0`, `TZ=UTC`, `LC_ALL=C.UTF-8`, `CI=true`, own `TMPDIR`, `XDG_CACHE_HOME`. New process group; killed on time-out.
- `has_results`: start and end records exist and every requested file reported tests, a collect error, or nothing at all (6.5.3, checklist).

- [ ] Tests (run against tiny projects built with `helpers.Repo`, using the dev venv's interpreter as the project's): `test_reporter_records_assert_failure_with_frames`, `test_reporter_records_collection_error_with_missing_name`, `test_reporter_records_broken_conftest`, `test_isolation_flags_override_addopts` (addopts `-x -p randomly --lf`; three failing tests all reported), `test_timeout_kills_process_group`, `test_import_check_flags_module_outside_tree`.
- [ ] Fail → implement → pass. Commit `feat: pytest reporter and isolated runner`.

### Task 6: Failure kinds and the classification table

**Files:** Create `src/falsifiable/verdicts.py` (constants), `src/falsifiable/classify.py`, `tests/test_classify.py`

**Interfaces:**
- Produces:
  - `verdicts.*` constants, `verdicts.ORDER: list[str]`, `verdicts.NUDGE: set[str]`
  - `classify.Outcome(outcome, phase, kind, message, missing_name, frame_file)`; `classify.outcome_from_records(records, test_id) -> Outcome | None` (phases combined: first failing phase wins, 6.5.4)
  - `classify.failure_kind(rec: dict, ctx: KindContext) -> str` (6.6 table, including arranged exceptions, DB-API errors, a missing module imported on an added line → `source`, snapshot entries the change wrote → `snapshot`, collection-error kinds of 6.5.3)
  - `classify.TestCase(id, file, changed: bool, base, head, plain_base, flaky: bool)`; `classify.classify(t: TestCase, deps_changed_no_own: bool, base_ran: bool) -> str` returning one of `couldn't check`, `tests failing`, `breaks tests`, `still failing`, `proof`, `weak proof`, `green on both`.
- `classify.ROWS`: the ordered rows 1–10 as `(number, description, predicate, class)` so the receipt can name the row; the exhaustive test of Task 7 reads it.

- [ ] Tests, one per row and kind: `test_row1_environment_on_head`, `test_row2_flaky`, `test_row3_changed_test_red_on_head`, `test_row4_base_passed_head_failed`, `test_row5_plain_base_pass_breaks`, `test_row6_still_failing`, `test_row7_deps_changed_base_failed`, `test_row8_behaviour_and_weak_proof`, `test_row9_green_on_both`, `test_mocked_connection_error_is_behaviour`, `test_operational_error_is_environment`, `test_missing_module_on_added_line_is_source`, `test_skipped_on_base_is_not_proof`, `test_head_only_id_is_couldnt_check`.
- [ ] Fail → implement → pass. Commit `feat: failure kinds and the classification table`.

### Task 7: Tampering and the verdict procedure

**Files:** Create `src/falsifiable/tamper.py`, `src/falsifiable/verdict.py`, `tests/test_tamper.py`, `tests/test_verdict.py`

**Interfaces:**
- Produces:
  - `tamper.Finding(path, line, rule, severity  # unverified|caveat, detail)`; `tamper.scan(root, base, head, change, source_changed_for_tamper: bool) -> list[Finding]` (every row of 6.4; Python and JS text rules; CRLF and trailing whitespace normalised)
  - `verdict.PackageInput(name, run_set_empty, only_tests, tests: list[ClassifiedTest], head_error: str | None  # environment|test-code|source|None, base_error: bool, check_error: str | None, head_red_changed_before_timeout: bool, refactor: Declaration | None, refused_refactor: bool, base_uncertain: bool, deps_changed_no_own: bool, tampering: list[Finding])`
  - `verdict.package_verdict(p: PackageInput, others_proven: bool | None) -> tuple[str, list[str]]` (steps 1–14 of 6.7; the step-8 refactor restart is the caller's job and is signalled by returning `"restart"`)
  - `verdict.overall(results: dict[str, str]) -> str` (cross-package order) and `verdict.covered(pkg, proofs, change, root) -> bool` (6.3.1)
- [ ] Tests: `test_tamper_rows` (one fixture per row, both columns, including parametrize entries and conditional `skipif` on a new test), `test_every_step_reachable`, `test_exhaustive_always_returns_a_verdict` (all combinations of 0/1/2 of each class × change kinds × declarations × uncertain × deps flag; result in `verdicts.ORDER`), `test_cross_package_tests_only_beside_proven`, `test_overall_order`.
- [ ] Fail → implement → pass. Commit `feat: tampering check and verdict procedure`.

### Task 8: The check orchestrator

**Files:** Create `src/falsifiable/check.py`, `tests/test_check_unit.py`

**Interfaces:**
- Consumes everything above.
- Produces:
  - `check.Report(verdict, packages: list[PackageReport], caveats: list[str], base: BaseInfo, head_commit, duration, scope_line, engine_version, mode, session_id, error: str | None)` with `to_json() -> dict`
  - `check.run(cwd: Path, base_ref: str | None = None, session: Session | None = None, install_base: bool = False, base_python: str | None = None, deadline: float | None = None) -> Report`
- Order (6.5, checklist): repo paths → unsupported → head snapshot → base (session base / `--base` / merge base with default branch) → analyze → tampering → skipped → per package: python, ini, worktrees under the lock, head run, base run (base tree + head tests + overlay), reruns of deciding tests on both sides (same file selection), plain-base run for unchanged tests red on head and step-10 refactor tests, classify, package verdict; covered/test-only second pass; overall; any exception → `couldn't check` with the error, never a crash.
- Separate base environment when `install_command`/`--install-base`: venv under cache keyed by dependency-file hash, `VIRTUAL_ENV`, `UV_PROJECT_ENVIRONMENT`, `PATH` set; person's `site-packages` listing checked unchanged (6.5.1).

- [ ] Tests (mocked runner): `test_timeout_after_red_head_is_tests_failing`, `test_head_abort_on_test_code_skips_base`, `test_exception_becomes_couldnt_check`.
- [ ] Fail → implement → pass. Commit `feat: check orchestrator`.

### Task 9: End-to-end fixtures

**Files:** Create `tests/e2e/test_verdicts_e2e.py`, `tests/e2e/projects.py` (fixture project builders)

- [ ] One real project per verdict, each a git repo built in `tmp_path`, checked with `check.run` using the dev interpreter: `test_behaviour_proof_is_proven`, `test_new_import_is_weak_proof`, `test_test_passes_on_both_is_not_proven`, `test_broken_unchanged_test_is_breaks_tests`, `test_broken_fixture_hidden_by_proof_is_breaks_tests`, `test_new_red_test_is_tests_failing`, `test_skip_added_is_unverified`, `test_docs_only_is_skipped`, `test_source_without_tests_is_no_tests`, `test_test_only_is_tests_only`, `test_declared_refactor_kept`, `test_src_layout_editable_install_imports_worktree`, `test_agent_commit_is_still_checked`, `test_person_tree_untouched_after_check`, `test_js_package_couldnt_check`.
- [ ] Run `uv run pytest tests/e2e -q` → all pass. Fix engine bugs found. Commit `test: end-to-end verdict fixtures`.

### Task 10: Receipts and the CLI

**Files:** Create `src/falsifiable/receipt.py`, `src/falsifiable/cli.py`, `src/falsifiable/stats.py`, `bin/falsifiable`, `tests/test_receipt.py`, `tests/test_cli.py`

**Interfaces:**
- `receipt.write(paths, report) -> Path` (`<git_dir>/falsifiable/receipts/<UTC timestamp>.md` and `.json`, pruned to 90 days / 1,000); `receipt.render_markdown(report) -> str` (format of section 9, scope line always, declared refactor quoted, mode switches); `receipt.pr_safe(md) -> str` (code spans, no raw HTML, `@` neutralised, messages cut at 300 chars); `receipt.latest(paths) -> dict | None`
- CLI (`argparse`): `check [--base REF] [--strict] [--install-base] [--base-python P] [--json]`, `receipt [--last] [--pr]`, `board [--all] [--no-open]`, `stats`, `mode [off|report|nudge|on] [--project]`, `declare refactor REASON`, `trust`, `hook {session-start,prompt,stop,session-end}`, `prepare` (internal, detached worktree build). Exit codes: 0; with `--strict`, 1 on any nudge verdict; 2 usage error.
- `bin/falsifiable`: `#!/usr/bin/env python3` shim that puts `../src` on `sys.path` and calls `falsifiable.cli.main()`; refuses Python < 3.9 with one line.

- [ ] Tests: `test_receipt_has_scope_line`, `test_receipt_escapes_hostile_names` (name `<img src=x onerror=1>` and `@team`), `test_cli_check_strict_exit_code`, `test_cli_mode_project_writes_config`, `test_cli_declare_refactor_records_declaration`.
- [ ] Fail → implement → pass. Commit `feat: receipts and CLI`.

### Task 11: The Claude Code plugin

**Files:** Create `src/falsifiable/hooks.py`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `hooks/hooks.json`, `commands/falsifiable.md`, `skills/falsifiable/SKILL.md`, `tests/test_hooks.py`

**Interfaces:**
- `hooks.main(event: str, stdin: IO, stdout: IO) -> int` — always exits 0, never raises.
  - `session-start`: `session.ensure_base`, spawn `falsifiable prepare` detached (new session), print nothing.
  - `prompt`: `ensure_base` if needed; if the prompt (after stripping any leading IDE context) is `/falsifiable[ args]`: apply `off|report|nudge|on|board|trust|band` and print `{"decision":"block","reason":"falsifiable: <state>","hookSpecificOutput":{"hookEventName":"UserPromptSubmit","suppressOriginalPrompt":true}}`; else print nothing.
  - `stop`: skip if mode off or `FALSIFIABLE=off`; untrusted → `{"systemMessage":"falsifiable: not trusted, run /falsifiable trust"}`; else `check.run` with the session, write receipt; block (`{"decision":"block","reason":...}`) only if verdict in `NUDGE`, mode is nudge/strict, `stop_hook_active` is false, base not uncertain, and the last non-empty line of `last_assistant_message` doesn't end in `?`; otherwise `{"systemMessage":"falsifiable: <verdict> · <one line>"}`. Never `additionalContext` (it would continue the turn). Check cache key of 7 (+ overlay and installed packages hash).
  - `session-end`: release the base worktree lease (fast; 1.5 s budget).
- `hooks/hooks.json`: SessionStart (matcher `startup|resume|clear|compact`, timeout 30), UserPromptSubmit (30), Stop (150), SessionEnd; command `python3 "${CLAUDE_PLUGIN_ROOT}/bin/falsifiable" hook <event>`.
- Nudge messages exactly as section 7's example, per verdict.

- [ ] Tests (stdin/stdout JSON): `test_stop_blocks_once_on_not_proven`, `test_stop_never_blocks_when_stop_hook_active`, `test_stop_reports_when_turn_ends_with_question`, `test_stop_crash_lets_agent_stop`, `test_prompt_off_blocks_and_switches_mode`, `test_untrusted_repo_runs_nothing`, `test_plugin_manifest_paths_exist`.
- [ ] Fail → implement → pass. Manual: `claude plugin validate .` if available. Commit `feat: Claude Code plugin`.

### Task 12: The board

**Files:** Create `src/falsifiable/board.py`, `tests/test_board.py`

**Interfaces:** `board.render(receipts: list[dict], repo_name: str, now: float) -> str`; `board.write(paths, all_repos=False) -> Path` (`<git_dir>/falsifiable/board.html`).
- 0.1 parts (9.1): header (proof rate 30 days = proven ÷ checks with source changes, checks, median and p90 time), latest checks (rows expand to the receipt with `<details>`), tests that prove nothing. Control Room tokens, dark and light by `prefers-color-scheme`, glass cards, inline SVG logo and sparkline, no scripts, no network, print styles.

- [ ] Tests: `test_board_escapes_html`, `test_board_has_no_external_urls` (no `http` in `src=`/`href=` except none), `test_proof_rate`.
- [ ] Fail → implement → pass. Commit `feat: HTML board`.

### Task 13: Logo, diagrams, README and project docs

**Files:** Create `docs/images/logo.svg`, `docs/images/logo-128.png`, `scripts/diagrams.py`, `docs/images/diagram-*.svg`, `scripts/board_shots.py`, `docs/images/screens/board-{dark,light}.png`, `README.md` (rewrite), `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`; Modify `docs/adr/0001-falsifiable.md` (record: repo root is the plugin instead of per-host copies; the owner chose to build the Claude Code plugin before the evaluation numbers).
- Logo: glass tile like mcp-gateway's; a red ring with a cross on the left (the base), a phosphor check with glow on the right (head), a thin vertical "change" line between them.
- README in the order of renowned READMEs: centred logo, tagline, badges, hero picture; the problem in one table; how it works diagram; a real receipt; verdicts table; install (Claude Code marketplace and `uvx`); commands; configuration; comparison with Probity / redgreen / skills; security and privacy; FAQ; roadmap; contributing; licence. Dark/light `<picture>` everywhere.

- [ ] `uv run python scripts/diagrams.py` writes the SVGs; `uv run python scripts/board_shots.py` writes board screenshots with headless Chrome from a demo receipt set.
- [ ] Check every README link and image path exists (test `test_readme_links`).
- [ ] Commit `docs: logo, diagrams, README and project docs`.

### Task 14: Evaluation harness

**Files:** Create `eval/README.md`, `eval/dataset.example.json`, `eval/rerun.py` (independent: no `falsifiable` import), `eval/compare.py`, `tests/test_eval_independent.py`

- `rerun.py DATASET OUT`: per PR (`repo`, `base`, `head`, `merge_method`): fresh clone per side, `uv venv` + install at each side, assert package `__file__` inside that checkout, run head's changed test files on both sides with plain pytest + `--junitxml`, write per-test outcomes. `compare.py` computes the section 13 headline and the tool's agreement.
- [ ] `test_eval_does_not_import_engine` (AST scan). Run on 3 real public Python PRs; record the results in `eval/README.md`.
- [ ] Commit `feat: evaluation harness`.

### Task 15: Whole-branch review and fixes

- [ ] Run `make lint test`; run the plugin against a real session in a throwaway repo (`claude -p` with `--plugin-dir .`), confirm a nudge and a receipt.
- [ ] Fresh reviewer on the whole branch (correctness, security, over-engineering); fix; repeat until clean.
- [ ] Push branch, open PR.
