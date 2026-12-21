# The evaluation harness

How falsifiable's two claims get measured on real pull requests: that the
problem is real (changed tests that pass on the old code too), and that the
tool is accurate. The procedure, targets and funnel are in
[docs/design/evaluation.md](../docs/design/evaluation.md).

| Script | What it does | Shares code with falsifiable? |
|---|---|---|
| `rerun.py` | The independent reference: a fresh clone per side, each side's own environment, a check that the project imports from that side's checkout, then the head's changed test files with plain pytest on both sides | No: a test checks it imports nothing from the engine |
| `run_tool.py` | falsifiable's verdict on each pull request, through its command line | Calls the CLI as a program |
| `compare.py` | The headline, the funnel, and the tool's agreement with the rerun | No |

## Running it

```bash
python3 eval/rerun.py eval/dataset.example.json out/      # needs git, uv and the network
python3 eval/run_tool.py eval/dataset.example.json out/   # offline, after the rerun
python3 eval/compare.py out/rerun.json --tool out/tool.json
```

The rerun clones each repository, builds environments with `uv` (at the merge
date, with `--exclude-newer`), and **runs the projects' own tests on your
machine**. Run it in a container or a throwaway VM if you don't trust the
repositories in the dataset.

## The dataset

One object per pull request:

| Field | Meaning |
|---|---|
| `id`, `repo`, `pr` | A name for the row, the clone URL, the pull request number |
| `merge_method` | `squash`, `merge` or `rebase`, as the host reports it |
| `base`, `head` | The two SHAs (evaluation.md step 2): for squash and merge, head is the merge commit and base its first parent |
| `merged_at` | Pins dependency resolution to what was current then |
| `package` | The import name checked to resolve inside each checkout |
| `python`, `install` | The interpreter version, and the `uv pip install` arguments (default `-e .`; pytest is always added) |

`dataset.example.json` holds three real merged bug fixes from python-humanize,
more-itertools and tenacity. It tries the harness out; it is not the
150-pull-request sample that decides the go/no-go.

## What the numbers mean

- **Headline:** pull requests whose changed tests all pass on both sides ÷
  pull requests with at least one changed test that produced a result on
  head. Changed tests, not touched files; on the base, anything but a pass
  (a failure, an error, a file that doesn't collect) counts as a result.
- **Agreement:** the tool's proven, not proven, tests failing and breaks tests
  verdicts against what the rerun's outcomes show.
- **False not proven:** not-proven verdicts where the rerun saw a test fail
  on the base and pass on head.
- **Couldn't check:** over the pull requests left after the funnel, and over
  every one collected with the exclusions counted in.

## Results

Not run yet in this repository's history: running the three example pull
requests needs the owner's go-ahead, because it executes third-party code.
