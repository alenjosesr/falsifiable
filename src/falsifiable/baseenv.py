"""A separate environment with the base's own dependencies (6.5.1).

Base dependencies never go into the person's environment: they go into a venv
under falsifiable's cache, keyed by the hash of the base's dependency files and
reused while it matches. Afterwards the person's ``site-packages`` must be
unchanged, or the result is couldn't check.
"""

from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from falsifiable import __version__, changes, gitx, worktrees


class BaseEnvError(Exception):
    pass


def env_key(tree: Path, cmd: list, python: str) -> str:
    """The base's dependency files, the install command, the interpreter and this version:
    any change to one of them makes a new environment."""
    h = hashlib.sha256()
    real = os.path.realpath(python)
    h.update(
        "\0".join(
            [
                __version__,
                real,
                str(os.stat(real).st_mtime_ns) if os.path.exists(real) else "",
                *cmd,
            ]
        ).encode()
    )
    for path in sorted(Path(tree).rglob("*")):
        rel = path.relative_to(tree).as_posix()
        if "node_modules" in path.parts or "/." in "/" + rel or not path.is_file():
            continue
        if changes.match(rel, changes.DEPS_FILES) or path.name == "pyproject.toml":
            h.update(rel.encode() + b"\0" + path.read_bytes())
    return h.hexdigest()[:16]


def _detect(tree: Path) -> list | None:
    if (Path(tree) / "uv.lock").is_file():
        return ["uv", "sync", "--frozen"]
    return None


def _listing(python: str) -> dict:
    """Every file under the person's environment's site-packages, with its mtime."""
    prefix = Path(python).resolve().parent.parent
    out = {}
    for sp in prefix.glob("lib*/python*/site-packages"):
        for dirpath, _dirs, files in os.walk(sp):
            for name in files:
                p = os.path.join(dirpath, name)
                try:
                    out[p] = os.stat(p).st_mtime_ns
                except OSError:
                    continue
    return out


def ensure(
    paths: gitx.RepoPaths, tree: Path, python: str, command: str | None, timeout: float
) -> str:
    """The base environment's interpreter, created and installed when needed."""
    cmd = shlex.split(command) if command else _detect(tree)
    if not cmd:
        raise BaseEnvError("no install_command is set and no lock file says how to install")
    key = env_key(tree, cmd, python)
    venv = worktrees.repo_cache(paths) / f"venv-{key}"
    py = venv / "bin" / "python"
    ready = venv / ".falsifiable-ready"
    if ready.is_file() and ready.read_text() == key and py.exists():
        return str(py)
    shutil.rmtree(venv, ignore_errors=True)
    before = _listing(python)
    try:
        subprocess.run([python, "-m", "venv", str(venv)], check=True, capture_output=True,
                       timeout=timeout)  # fmt: skip
        env = gitx.clean_env(
            {
                "VIRTUAL_ENV": str(venv),
                "UV_PROJECT_ENVIRONMENT": str(venv),
                "PATH": f"{venv / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
            }
        )
        env.pop("PYTHONHOME", None)
        proc = subprocess.run(cmd, cwd=tree, env=env, capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)  # fmt: skip
    except (OSError, subprocess.SubprocessError) as e:
        raise BaseEnvError(f"installing the base's dependencies failed: {e}") from e
    if proc.returncode != 0:
        tail = (proc.stdout + proc.stderr)[-500:]
        raise BaseEnvError(f"`{' '.join(cmd)}` failed with exit {proc.returncode}: {tail}")
    if _listing(python) != before:
        raise BaseEnvError(f"`{' '.join(cmd)}` changed your own environment; nothing was trusted")
    ready.write_text(key)
    return str(py)
