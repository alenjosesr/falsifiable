"""Running git safely: a clean environment, no hooks, no network.

Every git command falsifiable runs goes through :func:`git`. It drops every inherited
``GIT_*`` variable (a pre-commit hook exports ``GIT_INDEX_FILE``, and an inherited
value would make a worktree checkout write into the person's commit), turns hooks
and LFS smudging off, and never lets a partial clone fetch objects (6.5.5, 6.10).
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path


class NotARepo(Exception):
    """The folder is not inside a git working tree."""


class GitError(Exception):
    """A git command failed."""


SAFE = {"GIT_LFS_SKIP_SMUDGE": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}


def clean_env(extra: dict | None = None) -> dict:
    """The current environment without any ``GIT_*`` variable, plus the safety settings."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(SAFE)
    if extra:
        env.update(extra)
    return env


def git(
    args: list[str],
    cwd: Path,
    env: dict | None = None,
    check: bool = True,
    input: bytes | None = None,
    binary: bool = False,
):
    """Run ``git <args>`` in ``cwd`` and return stdout (stripped text, or bytes if ``binary``)."""
    cmd = [
        "git",
        "-c", f"core.hooksPath={os.devnull}",
        "-c", "core.fsmonitor=false",
        "-c", "core.quotePath=false",
        *args,
    ]  # fmt: skip
    proc = subprocess.run(cmd, cwd=cwd, env=clean_env(env), input=input, capture_output=True)
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {proc.stderr.decode(errors='replace').strip()}")
    if binary:
        return proc.stdout
    return proc.stdout.decode(errors="replace").strip()


def ok(args: list[str], cwd: Path, env: dict | None = None) -> bool:
    """True when ``git <args>`` exits with 0."""
    try:
        git(args, cwd, env)
        return True
    except GitError:
        return False


@dataclass(frozen=True)
class RepoPaths:
    """Where a working tree and its git folders are (6.1 "Git paths")."""

    toplevel: Path
    git_dir: Path
    common_dir: Path


def repo_paths(cwd: Path) -> RepoPaths:
    """Find the working tree around ``cwd``. Linked worktrees work like any checkout."""
    cwd = Path(cwd)
    try:
        out = git(["rev-parse", "--show-toplevel", "--absolute-git-dir", "--git-common-dir"], cwd)
    except (GitError, FileNotFoundError, NotADirectoryError) as e:
        raise NotARepo(str(cwd)) from e
    top, gdir, common = out.splitlines()
    common_p = Path(common)
    if not common_p.is_absolute():
        common_p = cwd / common_p
    return RepoPaths(Path(top).resolve(), Path(gdir).resolve(), common_p.resolve())


def _config(paths: RepoPaths, key: str) -> str:
    return git(["config", "--get", key], paths.toplevel, check=False)


def unsupported(paths: RepoPaths, explicit_base: bool) -> str | None:
    """Why this repository can't be checked (6.10), or None when it can."""
    root = paths.toplevel
    for var, want in (("GIT_DIR", paths.git_dir), ("GIT_WORK_TREE", paths.toplevel)):
        val = os.environ.get(var)
        if val and Path(val).expanduser().resolve() != want:
            return f"{var} is set to {val}, which isn't the repository git finds here"
    if not ok(["rev-parse", "--verify", "-q", "HEAD"], root):
        return "the repository has no commits yet"
    if git(["rev-parse", "--is-bare-repository"], root) == "true":
        return "bare repositories aren't supported"
    if _config(paths, "core.worktree"):
        return "setups using core.worktree aren't supported"
    if _config(paths, "core.sparseCheckout") == "true":
        return "sparse checkouts aren't supported"
    if _config(paths, "extensions.partialClone") or git(
        ["config", "--get-regexp", r"^remote\..*\.promisor$"], root, check=False
    ):
        return "partial or blobless clones aren't supported (checking out could fetch objects)"
    if (root / ".gitmodules").exists() or "160000 " in git(["ls-files", "-s"], root):
        return "submodules aren't supported"
    if not explicit_base and git(["rev-parse", "--is-shallow-repository"], root) == "true":
        return "shallow clones need an explicit --base"
    if not os.access(paths.git_dir, os.W_OK) or not os.access(paths.common_dir, os.W_OK):
        return "the git folder is read-only"
    return None


LFS_HEADER = b"version https://git-lfs.github.com/spec/"


def is_lfs_pointer(path: Path) -> bool:
    """True when a checked-out file is still an LFS pointer, not its content."""
    try:
        with open(path, "rb") as f:
            return f.read(len(LFS_HEADER)) == LFS_HEADER
    except OSError:
        return False
