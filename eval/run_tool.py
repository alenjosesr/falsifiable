"""falsifiable's verdicts on the dataset, through its command line only.

    python eval/run_tool.py DATASET.json OUT_DIR

Run after rerun.py. For each pull request it runs ``falsifiable check --base
<base> --json`` in the rerun's installed head checkout with its environment, as
in a person's checkout, and writes OUT_DIR/tool.json.
It calls the CLI as a program and imports nothing from it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CLI = Path(__file__).resolve().parent.parent / "bin" / "falsifiable"


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dataset, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]).resolve()
    rerun = json.loads((out / "rerun.json").read_text())
    verdicts, reports = {}, {}
    for pr in dataset:
        if rerun.get(pr["id"], {}).get("status") != "ok":
            continue
        work = out / "work" / pr["id"]
        tree = work / "head"  # the installed head checkout, as a person's would be
        dirty = subprocess.run(["git", "-C", str(tree), "status", "--porcelain"],
                               capture_output=True, text=True).stdout.strip()  # fmt: skip
        env = dict(
            os.environ, VIRTUAL_ENV=str(work / "head-venv"), XDG_CACHE_HOME=str(work / "cache")
        )
        done = subprocess.run([sys.executable, str(CLI), "check", "--base", pr["base"], "--json"],
                              cwd=tree, capture_output=True, text=True, env=env)  # fmt: skip
        try:
            report = json.loads(done.stdout)
        except ValueError:
            report = {"verdict": "couldn't check", "error": done.stderr.strip()[-300:]}
        if dirty:
            report.setdefault("caveats", []).append(
                f"untracked build files in the checkout: {dirty[:200]}"
            )
        verdicts[pr["id"]], reports[pr["id"]] = report["verdict"], report
        print(pr["id"], report["verdict"], report.get("error") or "", flush=True)
    (out / "tool.json").write_text(json.dumps(verdicts, indent=2))
    (out / "tool-reports.json").write_text(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
