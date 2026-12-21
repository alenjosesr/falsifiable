"""Running pytest in a worktree with falsifiable's reporter and isolation settings.

The command is the same on both sides (6.5, 6.5.4): the head's pytest settings in
one generated ini file, the worktree's source folders first on ``PYTHONPATH``,
isolation flags appended after the project's own options so they win, and a new
process group that is killed when the run ends or times out.
"""

from __future__ import annotations

import configparser
import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from falsifiable import gitx
from falsifiable.changes import TEST_DIRS
from falsifiable.config import Config, read_toml

REPORTER_DIR = Path(__file__).resolve().parent / "reporters"
_xdist: dict = {}


@dataclass
class RunResult:
    records: list = field(default_factory=list)
    has_results: bool = False
    start_error: dict | None = None
    timed_out: bool = False
    exitstatus: int | None = None
    duration: float = 0.0
    output_tail: str = ""

    def of(self, kind: str) -> list:
        return [r for r in self.records if r.get("type") == kind]


def find_python(cfg: Config, root: Path, package_dir: Path) -> str | None:
    """The interpreter for the tests (6.5): config, ``VIRTUAL_ENV``, then ``.venv``/``venv``."""
    if cfg.python:
        p = Path(cfg.python).expanduser()
        return str(p if p.is_absolute() else Path(root) / p)
    venv = os.environ.get("VIRTUAL_ENV")
    if venv and (Path(venv) / "bin" / "python").exists():
        return str(Path(venv) / "bin" / "python")
    for folder in dict.fromkeys([Path(package_dir), Path(root)]):
        for name in (".venv", "venv"):
            p = folder / name / "bin" / "python"
            if p.exists():
                return str(p)
    return None


def _ini_value(value) -> str:
    if isinstance(value, bool):
        return " true" if value else " false"
    if isinstance(value, list):
        return "\n" + "\n".join(f"    {v}" for v in value)
    return " " + str(value)


def pytest_settings(package_dir: Path) -> dict:
    """The package's pytest settings, from the file pytest itself would pick first."""
    d = Path(package_dir)
    for name, section in (("pytest.ini", "pytest"), (".pytest.ini", "pytest")):
        if (d / name).is_file():
            return _ini_section(d / name, section)
    if (d / "pyproject.toml").is_file():
        try:
            tool = read_toml(d / "pyproject.toml").get("tool", {})
        except (OSError, ValueError):
            tool = {}
        pytest_tool = tool.get("pytest", {})
        if isinstance(pytest_tool.get("ini_options"), dict):
            return dict(pytest_tool["ini_options"])
        if pytest_tool:
            return {k: v for k, v in pytest_tool.items() if k != "ini_options"}
    for name, section in (("tox.ini", "pytest"), ("setup.cfg", "tool:pytest")):
        if (d / name).is_file():
            found = _ini_section(d / name, section)
            if found:
                return found
    return {}


def _ini_section(path: Path, section: str) -> dict:
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(path)
    except configparser.Error:
        return {}
    return dict(cp[section]) if cp.has_section(section) else {}


# Options of the plugins the run switches off, which pytest would reject as unknown, and
# stepwise, which stops at the first failure.
PLUGIN_OPTS = re.compile(
    r"^--(?:reruns|reruns-delay|only-rerun|rerun-except|randomly-[\w-]+|sw|stepwise|sw-skip|stepwise-skip)(?:=.*)?$"
)
VALUE_OPTS = {"--reruns", "--reruns-delay", "--only-rerun", "--rerun-except", "--randomly-seed"}
OFF_PLUGINS = {
    "randomly",
    "no:randomly",
    "rerunfailures",
    "no:rerunfailures",
    "stepwise",
    "no:stepwise",
}


def neutral_addopts(value: str) -> str:
    """``addopts`` without the options of the plugins every run switches off."""
    try:
        tokens = shlex.split(value)
    except ValueError:
        return value
    out, skip = [], False
    for i, tok in enumerate(tokens):
        if skip:
            skip = False
            continue
        if tok == "-p" and i + 1 < len(tokens) and tokens[i + 1] in OFF_PLUGINS:
            skip = True
            continue
        if tok.startswith("-p") and tok[2:] in OFF_PLUGINS:
            continue
        if PLUGIN_OPTS.match(tok):
            skip = tok in VALUE_OPTS
            continue
        out.append(tok)
    return " ".join(shlex.quote(t) for t in out)


def write_ini(head_tree: Path, package: str) -> Path:
    """Write the head's pytest settings to one ini file outside both trees (6.5)."""
    settings = pytest_settings(Path(head_tree) / package)
    fd, name = tempfile.mkstemp(prefix="falsifiable-", suffix=".ini")
    with os.fdopen(fd, "w") as fh:
        fh.write("[pytest]\n")
        for key, value in settings.items():
            if key == "addopts":
                value = neutral_addopts(" ".join(value) if isinstance(value, list) else str(value))
            fh.write(f"{key} ={_ini_value(value)}\n")
    return Path(name)


def source_dirs(tree: Path) -> list:
    """Source folders of every package in the tree, for ``PYTHONPATH`` (6.5.2)."""
    out = []
    roots = [Path(tree)]
    for p in Path(tree).rglob("pyproject.toml"):
        rel = p.relative_to(tree).parts
        if any(
            part in TEST_DIRS or part.startswith(".") or part in ("node_modules",)
            for part in rel[:-1]
        ):
            continue
        roots.append(p.parent)
    for r in dict.fromkeys(roots):
        out.append(str(r / "src") if (r / "src").is_dir() else str(r))
    return out


def has_xdist(python: str) -> bool:
    if python not in _xdist:
        code = "import importlib.util,sys;sys.exit(0 if importlib.util.find_spec('xdist') else 1)"
        try:
            _xdist[python] = subprocess.run([python, "-c", code], timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _xdist[python] = False
    return _xdist[python]


def _kill(proc: subprocess.Popen) -> None:
    """Stop the run's whole process group, so servers and watchers tests started die too."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            break
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=2)
    proc.poll()


def run(
    tree: Path,
    package: str,
    files: list,
    python: str,
    cfg: Config,
    timeout: float,
    import_check: list,
    label: str,
    ini: Path,
    extra_env: dict | None = None,
) -> RunResult:
    """Run ``files`` (repository paths) with pytest in ``tree`` and read the reporter's records."""
    tree = Path(tree).resolve()
    pkg_dir = tree / package
    work = Path(tempfile.mkdtemp(prefix=f"falsifiable-{label}-"))
    report = work / "report.jsonl"
    for sub in ("tmp", "xdg-cache", "cache", "basetemp"):
        (work / sub).mkdir()
    args = [
        "-m", "pytest", "-c", str(ini), f"--rootdir={pkg_dir}", f"--confcutdir={tree}",
        "-p", "falsifiable_reporter", "-o", f"cache_dir={work / 'cache'}",
        "-p", "no:randomly", "-p", "no:rerunfailures", "-p", "no:stepwise",
    ]  # fmt: skip
    if has_xdist(python):
        args += ["-n", "0"]
    args += [
        "--maxfail=0", "--continue-on-collection-errors", f"--basetemp={work / 'basetemp'}",
        "-q", "-rN", "-W", "ignore::pytest.PytestAssertRewriteWarning",
    ]  # fmt: skip
    args += [os.path.relpath(tree / f, pkg_dir) for f in files]
    prefix = shlex.split(cfg.test_command) if cfg.test_command else []
    cmd = [*prefix, python, *args]
    env = gitx.clean_env(
        {
            "PYTHONPATH": os.pathsep.join([str(REPORTER_DIR), *source_dirs(tree)]),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONHASHSEED": "0",
            "TZ": "UTC",
            "LC_ALL": "C.UTF-8",
            "CI": "true",
            "TMPDIR": str(work / "tmp"),
            "XDG_CACHE_HOME": str(work / "xdg-cache"),
            "FALSIFIABLE_REPORT": str(report),
            "FALSIFIABLE_TREE": str(tree),
            "FALSIFIABLE_IMPORT_CHECK": json.dumps(import_check),
            **(extra_env or {}),
        }
    )
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    out_path = work / "output.txt"
    started = time.monotonic()
    timed_out = False
    with open(out_path, "wb") as out:
        try:
            proc = subprocess.Popen(
                cmd, cwd=pkg_dir, env=env, stdout=out, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True,
            )  # fmt: skip
        except OSError as e:
            return RunResult(start_error={"exc_type": "OSError", "message": str(e)})
        try:
            proc.wait(timeout=max(1.0, timeout))
        except subprocess.TimeoutExpired:
            timed_out = True
        _kill(proc)
    result = RunResult(timed_out=timed_out, duration=time.monotonic() - started)
    result.output_tail = out_path.read_text(errors="replace")[-3000:]
    if report.exists():
        for line in report.read_text(errors="replace").splitlines():
            try:
                result.records.append(json.loads(line))
            except ValueError:
                continue
    shutil.rmtree(work, ignore_errors=True)
    start = result.of("start")
    end = result.of("end")
    conftest = result.of("conftest_error")
    if end:
        result.exitstatus = end[-1].get("exitstatus")
    result.has_results = bool(
        start and end and not conftest and not timed_out and result.exitstatus in (0, 1, 5)
    )
    if not result.has_results:
        if conftest:
            result.start_error = conftest[0]
        elif timed_out:
            result.start_error = {
                "exc_type": "TimeoutError",
                "message": f"timed out after {timeout:.0f}s",
            }
        else:
            result.start_error = {"exc_type": "RunError", "message": result.output_tail[-1000:]}
    return result
