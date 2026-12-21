"""Engine-owned worktrees: where both test runs happen (6.5, 6.5.5).

Worktrees live in a private cache folder, keyed by repository and tree id, and are
reused across checks. Every reset is guarded: the folder must be under the cache,
carry falsifiable's marker in its git admin folder, and be its own toplevel, so a
bug can never reset or clean the person's checkout.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from falsifiable import gitx
from falsifiable.config import read_toml
from falsifiable.gitx import RepoPaths

MARKER = "falsifiable-worktree"
KEEP = ["node_modules"]  # cache folders a reset keeps (6.5.5)
MAX_AGE = 7 * 86400
RECENT = 3600


class GuardError(Exception):
    """A reset or removal was refused because the folder isn't falsifiable's."""


@dataclass
class Tree:
    path: Path
    commit: str


def cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    root = Path(base) / "falsifiable"
    root.mkdir(parents=True, exist_ok=True)
    os.chmod(root, 0o700)
    return root.resolve()


def repo_cache(paths: RepoPaths) -> Path:
    key = hashlib.sha256(str(paths.common_dir).encode()).hexdigest()[:16]
    d = cache_root() / key
    d.mkdir(exist_ok=True)
    return d


def admin_dir(tree_path: Path) -> Path:
    """The worktree's own git admin folder (outside the checkout, so clean keeps it)."""
    return Path(gitx.git(["rev-parse", "--absolute-git-dir"], tree_path))


def _guard(paths: RepoPaths, path: Path) -> None:
    path = Path(path).resolve()
    if cache_root() not in path.parents:
        raise GuardError(f"{path} is not under falsifiable's cache folder")
    if path == paths.toplevel or path in paths.toplevel.parents:
        raise GuardError(f"{path} is the person's checkout")
    try:
        top = Path(gitx.git(["rev-parse", "--show-toplevel"], path)).resolve()
        gdir = admin_dir(path).resolve()
    except gitx.GitError as e:
        raise GuardError(f"{path} is not a git worktree") from e
    if top != path or gdir == paths.git_dir:
        raise GuardError(f"{path} is not its own worktree")
    if not (gdir / MARKER).is_file():
        raise GuardError(f"{path} has no falsifiable marker")


def acquire(paths: RepoPaths, commit: str, role: str) -> Tree:
    """The worktree for ``commit``'s tree in ``role`` (base or head), created or reset."""
    tree_id = gitx.git(["rev-parse", f"{commit}^{{tree}}"], paths.toplevel)
    path = repo_cache(paths) / f"{role}-{tree_id[:16]}"
    try:
        if path.exists():
            _guard(paths, path)
            reset(paths, Tree(path, commit), commit)
            os.utime(path)
            return Tree(path, commit)
    except GuardError:
        shutil.rmtree(path, ignore_errors=True)
    # --force takes over a stale registration of this path; never `worktree prune`, which
    # would drop the person's own worktrees whose folders are missing right now.
    gitx.git(["worktree", "add", "--detach", "--force", "-q", str(path), commit], paths.toplevel)
    (admin_dir(path) / MARKER).write_text(str(paths.common_dir))
    return Tree(path, commit)


def reset(paths: RepoPaths, tree: Tree, commit: str) -> None:
    """Make the worktree exactly ``commit`` again, removing every file a run wrote."""
    _guard(paths, tree.path)
    gitx.git(["checkout", "--force", "--detach", "-q", commit], tree.path)
    excludes = [arg for k in KEEP for arg in ("-e", k)]
    gitx.git(["clean", "-ffdxq", *excludes], tree.path)
    tree.commit = commit


def apply_files(paths: RepoPaths, tree: Tree, head_commit: str, files: list) -> None:
    """Put the head's version of each file into the tree; head deletions are applied."""
    _guard(paths, tree.path)
    for f in files:
        target = (tree.path / f.path).resolve()
        if tree.path not in target.parents:
            continue
        if f.status == "D":
            target.unlink(missing_ok=True)
            continue
        data = gitx.git(["show", f"{head_commit}:{f.path}"], paths.toplevel, binary=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _scm_version_files(root: Path) -> list:
    """Version files that setuptools-scm, hatch-vcs or pdm write at install time. They are
    ignored, so the worktrees lack them, and the package can't import without them."""
    try:
        tool = read_toml(root / "pyproject.toml").get("tool", {})
    except (OSError, ValueError):
        return []

    def get(*keys):
        node = tool
        for key in keys:
            node = node.get(key, {}) if isinstance(node, dict) else {}
        return node

    scm = get("setuptools_scm")
    found = [
        scm.get("version_file") if isinstance(scm, dict) else None,
        scm.get("write_to") if isinstance(scm, dict) else None,
        get("hatch", "build", "hooks", "vcs", "version-file"),
        get("hatch", "build", "targets", "wheel", "hooks", "vcs", "version-file"),
        get("pdm", "version", "write_to"),
    ]
    paths = [v for v in found if isinstance(v, str) and v]
    pdm = get("pdm", "version", "write_to")
    if isinstance(pdm, str) and pdm:
        paths.append(f"src/{pdm}")  # pdm writes relative to the package folder
    return paths


def overlay(person_root: Path, tree: Tree, patterns: list) -> list:
    """Copy ignored files the tests need from the person's tree into ``tree`` (6.5)."""
    person_root = Path(person_root).resolve()
    copied = []
    for pattern in [*patterns, *_scm_version_files(person_root)]:
        for src in person_root.glob(pattern):
            src = src.resolve()
            if person_root not in src.parents or not src.exists():
                continue
            rel = src.relative_to(person_root)
            dst = tree.path / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True, symlinks=True)
            else:
                shutil.copy2(src, dst)
            copied.append(str(rel))
    return copied


@contextlib.contextmanager
def lock(paths: RepoPaths, key: str, timeout: float):
    """An OS file lock shared by every process on this machine; waits up to ``timeout``."""
    name = hashlib.sha256(key.encode()).hexdigest()[:16]
    with open(repo_cache(paths) / f"lock-{name}", "w") as fh:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"another check holds the lock {key!r}") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _size(path: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for name in files:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(dirpath, name)).st_size
    return total


def remove(paths: RepoPaths, path: Path) -> None:
    path = Path(path)
    if path.name.startswith("venv-") and path.parent.resolve() == repo_cache(paths).resolve():
        shutil.rmtree(path, ignore_errors=True)  # a base environment (6.5.1), not a worktree
        return
    _guard(paths, path)
    gitx.git(["worktree", "remove", "--force", str(path)], paths.toplevel, check=False)
    shutil.rmtree(path, ignore_errors=True)


def evict(paths: RepoPaths, max_gb: float) -> None:
    """Remove trees unused for 7 days, then the least recently used over the size cap."""
    now = time.time()
    trees = sorted(
        (p for p in repo_cache(paths).iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime
    )
    keep = []
    for p in trees:
        if now - p.stat().st_mtime > MAX_AGE:
            with contextlib.suppress(GuardError):
                remove(paths, p)
        else:
            keep.append(p)
    sizes = {p: _size(p) for p in keep}
    total = sum(sizes.values())
    for p in keep:
        if total <= max_gb * 1024**3:
            break
        if now - p.stat().st_mtime > RECENT:
            with contextlib.suppress(GuardError):
                remove(paths, p)
                total -= sizes[p]
