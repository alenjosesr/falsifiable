"""The independent rerun (evaluation.md, step 4). Shares no code with falsifiable.

    python eval/rerun.py DATASET.json OUT_DIR

For each pull request in the dataset: a fresh clone per side, an environment
built from each side's own checkout, a check that the project imports from that
checkout, then the head's changed test files run with plain pytest on both
sides. Writes OUT_DIR/rerun.json for compare.py, and keeps each side's checkout
in OUT_DIR/work/<id>/ so the tool can be run on the same SHAs.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.parsers import expat

TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")
TEST_SUPPORT = re.compile(r"(^|/)(tests?/|conftest\.py$)")
BUILD_TIMEOUT = 600
RUN_TIMEOUT = 600


class Excluded(Exception):
    """The pull request leaves the funnel, with the reason."""


def sh(
    cmd: list, cwd: Path | None = None, timeout: float = BUILD_TIMEOUT, env: dict | None = None
) -> str:
    try:
        done = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env
        )
    except subprocess.TimeoutExpired as e:
        raise Excluded(f"timed out: {cmd[0]}") from e
    if done.returncode != 0:
        raise Excluded(f"{' '.join(cmd[:3])} failed: {done.stderr.strip()[-300:]}")
    return done.stdout


def git(repo: Path, *args: str) -> str:
    return sh(["git", "-C", str(repo), *args])


# --- which tests changed ----------------------------------------------------------------


def test_functions(text: str) -> dict:
    """``Class::name`` -> source of each test function, from the file's text."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    out = {}

    def visit(body, prefix):
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, prefix + node.name + "::")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test"
            ):
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                lines = text.splitlines()[start - 1 : node.end_lineno]  # decorators included
                out[prefix + node.name] = "\n".join(lines)

    visit(tree.body, "")
    return out


def changed_tests(mirror: Path, base: str, head: str, files: list) -> set:
    """(file, Class::name) of each test function new or edited at head."""
    out = set()
    for path in files:
        new = test_functions(show(mirror, head, path) or "")
        old = test_functions(show(mirror, base, path) or "")
        out |= {(path, name) for name, src in new.items() if old.get(name) != src}
    return out


def show(mirror: Path, sha: str, path: str) -> str | None:
    try:
        return git(mirror, "show", f"{sha}:{path}")
    except Excluded:
        return None


# --- JUnit ------------------------------------------------------------------------------


def junit(path: Path) -> dict:
    """``classname::name`` -> passed, failed, error or skipped; {} if unreadable."""
    found: dict = {}
    current: list = []

    def start(tag, attrs):
        if tag == "testcase":
            current[:] = [f"{attrs.get('classname', '')}::{attrs.get('name', '')}", "passed"]
        elif current and tag in ("failure", "error") and current[1] == "passed":
            current[1] = "failed" if tag == "failure" else "error"
        elif current and tag == "skipped" and current[1] == "passed":
            current[1] = "skipped"

    def end(tag):
        if tag == "testcase" and current:
            found[current[0]] = current[1]
            current.clear()

    def refuse(*_):
        raise ValueError("DTD in a test report")

    p = expat.ParserCreate()
    p.StartElementHandler, p.EndElementHandler = start, end
    p.StartDoctypeDeclHandler = p.EntityDeclHandler = p.ExternalEntityRefHandler = refuse
    try:
        p.Parse(path.read_bytes(), True)
    except (OSError, ValueError, expat.ExpatError):
        return {}
    return found


def outcome(results: dict, path: str, name: str) -> str:
    """One changed test's outcome; parametrized cases fold into the worst one.

    pytest's JUnit classname is the module's dotted path from its rootdir, plus the
    class for a method, so it is matched on its end."""
    cls, _, func = name.rpartition("::")
    want = Path(path).stem + ("." + cls.replace("::", ".") if cls else "")
    seen = []
    for tid, result in results.items():
        classname, _, case = tid.rpartition("::")
        if case.split("[")[0] == func and (classname == want or classname.endswith("." + want)):
            seen.append(result)
    if not seen:
        return "missing"
    for worst in ("failed", "error", "skipped"):
        if worst in seen:
            return worst
    return "passed"


# --- one side ---------------------------------------------------------------------------


def side(pr: dict, mirror: Path, work: Path, name: str, overlay: dict, files: list) -> dict:
    tree, venv = work / name, work / f"{name}-venv"
    shutil.rmtree(tree, ignore_errors=True)
    sh(["git", "clone", "--quiet", "--shared", "--no-checkout", str(mirror), str(tree)])
    git(tree, "checkout", "--quiet", "--detach", pr[name])
    for path, text in overlay.items():  # the head's tests and helpers, on the base's source
        target = tree / path
        if text is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
    if not venv.exists():
        sh(["uv", "venv", "--quiet", "--python", pr.get("python", "3.12"), str(venv)])
        cmd = ["uv", "pip", "install", "--quiet", "--python", str(venv / "bin" / "python")]
        if pr.get("merged_at"):
            cmd += ["--exclude-newer", pr["merged_at"]]
        sh(cmd + pr.get("install", ["-e", "."]) + ["pytest"], cwd=tree)
    python = str(venv / "bin" / "python")
    where = sh(
        [python, "-c", f"import os, {pr['package']} as m; print(os.path.realpath(m.__file__))"],
        cwd=work,
    )
    if not where.strip().startswith(os.path.realpath(tree) + os.sep):
        raise Excluded(
            f"{name}: {pr['package']} imports from {where.strip()}, outside its checkout"
        )
    report = work / f"{name}.xml"
    report.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "VIRTUAL_ENV"))}
    env.update(CI="true", PYTHONDONTWRITEBYTECODE="1")
    try:
        subprocess.run([python, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}", *files],
                       cwd=tree, capture_output=True, timeout=RUN_TIMEOUT, env=env)  # fmt: skip
    except subprocess.TimeoutExpired:
        return {}
    return junit(report)


def one(pr: dict, out: Path) -> dict:
    work = out / "work" / pr["id"]
    work.mkdir(parents=True, exist_ok=True)
    mirror = work / "mirror.git"
    if not mirror.exists():
        sh(["git", "clone", "--quiet", "--bare", pr["repo"], str(mirror)], timeout=BUILD_TIMEOUT)
    diff = git(mirror, "diff", "--name-status", "--no-renames", pr["base"], pr["head"]).splitlines()
    status = {line.split("\t")[1]: line.split("\t")[0] for line in diff if "\t" in line}
    files = sorted(p for p, s in status.items() if TEST_FILE.search(p) and s != "D")
    if not files:
        raise Excluded("no changed test file")
    overlay = {
        p: (None if s == "D" else show(mirror, pr["head"], p))
        for p, s in status.items()
        if TEST_FILE.search(p) or TEST_SUPPORT.search(p)
    }
    changed = changed_tests(mirror, pr["base"], pr["head"], files)
    head = side(pr, mirror, work, "head", {}, files)
    if not head:
        raise Excluded("head run produced no results")
    base = side(pr, mirror, work, "base", overlay, files)
    tests = {
        f"{path}::{name}": {"base": outcome(base, path, name), "head": outcome(head, path, name)}
        for path, name in sorted(changed)
    }
    return {"status": "ok", "changed": sorted(tests), "tests": tests}


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dataset, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for pr in dataset:
        try:
            results[pr["id"]] = one(pr, out)
        except Excluded as e:
            results[pr["id"]] = {"status": "excluded", "reason": str(e)}
        print(
            pr["id"],
            results[pr["id"]].get("status"),
            results[pr["id"]].get("reason", ""),
            flush=True,
        )
    (out / "rerun.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
