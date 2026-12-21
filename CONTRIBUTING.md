# Contributing

Thanks for helping. The most useful thing you can send is a **receipt**: run
`falsifiable receipt --pr` after a check that looks wrong and paste it into an
issue, with what you expected instead.

## Setup

You need [uv](https://docs.astral.sh/uv/) and git. Nothing else, and no network
once uv has fetched the two dev tools (pytest and ruff).

```bash
git clone https://github.com/alenjosesr/falsifiable
cd falsifiable
make test     # unit tests and end-to-end projects, in parallel: about 25 seconds
make lint     # ruff check and format check
```

To try your copy in Claude Code, point a session at the checkout:

```bash
claude --plugin-dir /path/to/falsifiable
```

## How the code is organised

| Where | What |
|---|---|
| `src/falsifiable/check.py` | One check, start to finish: snapshot, base, change, tampering, runs, verdict |
| `changes.py`, `deps.py` | What changed, by kind and by package; whether dependency versions changed |
| `snapshot.py`, `session.py` | The base snapshot and the per-session state in `.git/falsifiable/` |
| `worktrees.py` | The two private worktrees, their guards and the lock |
| `pytest_runner.py`, `reporters/` | The isolated pytest run and the plugin that records each test |
| `classify.py`, `verdict.py`, `verdicts.py` | Failure kinds, the per-test table and the verdict procedure |
| `tamper.py` | The tampering check |
| `receipt.py`, `board.py`, `stats.py` | What people read |
| `hooks.py`, `cli.py` | The Claude Code adapter and the command line |

The design behind every rule is in [ADR 0001](docs/adr/0001-falsifiable.md);
section numbers in comments, such as "(6.5.4)", point into it.

## Rules for changes

- **Test first.** Write the test, watch it fail, then make it pass. A new
  verdict path needs an end-to-end project in `tests/e2e/`.
- **When in doubt, couldn't check.** A wrong "proven" or "not proven" costs
  more than no answer. New failure handling should fail closed.
- **No runtime dependencies.** The engine runs inside people's projects with
  their interpreters; it uses the standard library only (tomli is vendored
  for Python 3.9 and 3.10).
- **Escape what the code under test says.** Test names and messages are
  untrusted wherever they are shown.
- **Never write to the person's working tree.** Runs happen in worktrees only.

## Images

The diagrams and screenshots in the README are generated:

```bash
make diagrams   # docs/images/diagram-*.svg, dark and light
make shots      # board screenshots and PNG logos, needs Google Chrome
```

## CI and releases

Every push and pull request runs lint, the tests on Linux and macOS with
Python 3.9 and 3.13 in parallel, a build that installs the wheel, and, on pull
requests, falsifiable on its own change with the receipt in the run's summary.
Each job finishes in a minute or two.

To release:

```bash
make bump VERSION=0.2.0            # every file that holds the version
# add a "## [0.2.0] - <date>" section to CHANGELOG.md, merge to main
git tag v0.2.0 && git push origin v0.2.0
```

The tag starts the release workflow. It checks that the tag matches every
version and the changelog, runs the tests, builds, and creates the GitHub
release with the wheel, the sdist and the changelog section as notes.

Publishing to PyPI is off until the project is set up there. To switch it on:
add a trusted publisher on pypi.org (this repository, workflow
`release.yml`, environment `pypi`), create the `pypi` environment in the
repository settings, and set the repository variable `PUBLISH_PYPI` to
`true`. No token is stored anywhere.

## Commits

Small commits with a message that says what changed and why. Sign-off is not
required.
