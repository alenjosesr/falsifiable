"""Any test runner, through a JUnit XML report (``junit_command``).

The command runs the whole suite in a worktree and writes JUnit XML to ``{junit}``,
a file or a folder of files. Outcomes come only from that report: an assertion
failure (``<failure>``) on the base is a proof, an error (``<error>``) is not
understood, so it is never counted as one.
"""

from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.parsers import expat

from falsifiable import gitx

MAX_BYTES = 50 * 1024 * 1024


@dataclass
class Case:
    outcome: str  # passed, failed or skipped
    kind: str | None = None  # behaviour (an assertion failed) or error
    message: str = ""
    file: str = ""


@dataclass
class Result:
    cases: dict = field(default_factory=dict)  # "classname::name" -> Case
    timed_out: bool = False
    output_tail: str = ""


def parse(path: Path) -> dict:
    """Test id -> Case from a report file or a folder of them; {} when there is none."""
    path = Path(path)
    files = sorted(path.rglob("*.xml")) if path.is_dir() else [path]
    cases: dict = {}
    for f in files:
        try:
            if f.stat().st_size > MAX_BYTES:
                continue
            data = f.read_bytes()
        except OSError:
            continue
        for tid, case in _read(data):
            seen = cases.get(tid)
            if seen is None or (case.outcome == "failed" and seen.outcome != "failed"):
                cases[tid] = case
    return cases


def relative(cases: dict, tree: Path) -> dict:
    """Worktree paths in ids and files made repository paths, so both sides' ids match."""
    prefixes = sorted({str(tree) + "/", os.path.realpath(tree) + "/"}, key=len, reverse=True)

    def strip(text: str) -> str:
        for prefix in prefixes:
            text = text.replace(prefix, "")
        return text

    out = {}
    for tid, case in cases.items():
        case.file = strip(case.file)
        out[strip(tid)] = case
    return out


class _Refused(Exception):
    pass


def _refuse(*_args):
    raise _Refused  # test reports have no use for DTDs or entities, which can expand without end


def _read(data: bytes) -> list:
    """(test id, Case) for each ``<testcase>``, through expat with every DTD refused."""
    found, current, text = [], None, []

    def start(tag, attrs):
        nonlocal current
        if tag == "testcase":
            tid = f"{attrs.get('classname') or ''}::{attrs.get('name') or ''}"
            current = [tid, Case("passed", file=attrs.get("file") or "")]
        elif current is not None and tag in ("failure", "error") and current[1].outcome != "failed":
            kind = "behaviour" if tag == "failure" else "error"
            current[1] = Case("failed", kind, (attrs.get("message") or "")[:500], current[1].file)
            text.clear()
        elif current is not None and tag == "skipped" and current[1].outcome == "passed":
            current[1].outcome = "skipped"

    def end(tag):
        nonlocal current
        if tag in ("failure", "error") and current is not None and not current[1].message:
            current[1].message = "".join(text).strip()[:500]
        if tag == "testcase" and current is not None:
            found.append(tuple(current))
            current = None

    parser = expat.ParserCreate()
    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler = lambda t: text.append(t) if len(text) < 1000 else None
    parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = _refuse
    parser.ExternalEntityRefHandler = _refuse
    try:
        parser.Parse(data, True)
    except (_Refused, expat.ExpatError):
        return []
    return found


def run(tree: Path, package: str, command: str, timeout: float, label: str) -> Result:
    """Run ``command`` through the shell in the package folder of ``tree``."""
    work = Path(tempfile.mkdtemp(prefix=f"falsifiable-junit-{label}-"))
    report = work / "junit"
    (work / "tmp").mkdir()
    env = gitx.clean_env(
        {"CI": "true", "TZ": "UTC", "TMPDIR": str(work / "tmp"), "FALSIFIABLE_JUNIT": str(report)}
    )
    cmd = command.replace("{junit}", shlex.quote(str(report)))
    out_path = work / "output.txt"
    result = Result()
    with open(out_path, "wb") as out:
        try:
            proc = subprocess.Popen(
                ["/bin/sh", "-c", cmd], cwd=Path(tree) / package, env=env, stdout=out,
                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
            )  # fmt: skip
        except OSError as e:
            shutil.rmtree(work, ignore_errors=True)
            return Result(output_tail=str(e))
        try:
            proc.wait(timeout=max(1.0, timeout))
        except subprocess.TimeoutExpired:
            result.timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # whatever the suite left running
        except OSError:
            pass
        proc.wait()
    result.output_tail = out_path.read_text(errors="replace")[-1000:]
    if not result.timed_out:
        result.cases = relative(parse(report), Path(tree))
    shutil.rmtree(work, ignore_errors=True)
    return result
