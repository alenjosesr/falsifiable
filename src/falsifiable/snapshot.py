"""Snapshots of a working tree as commit objects, without touching the person's files.

A snapshot goes through a temporary index seeded from the real one, so ``git add
-A`` only re-hashes files whose size or time changed (6.1). The person's index,
branch and files are never written.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from falsifiable import gitx
from falsifiable.gitx import RepoPaths

IDENTITY = {
    "GIT_AUTHOR_NAME": "falsifiable",
    "GIT_AUTHOR_EMAIL": "falsifiable@localhost",
    "GIT_COMMITTER_NAME": "falsifiable",
    "GIT_COMMITTER_EMAIL": "falsifiable@localhost",
}


@dataclass
class Snapshot:
    commit: str
    tree: str
    head_commit: str | None
    extra_files: int
    skipped_large: list
    started: float
    reflog_len: int = 0


def take(paths: RepoPaths, max_file_mb: float) -> Snapshot:
    """Write the working tree (untracked files included, ignored ones not) to a commit."""
    started = time.time()
    root = paths.toplevel
    head = gitx.git(["rev-parse", "--verify", "-q", "HEAD"], root, check=False) or None
    with tempfile.TemporaryDirectory(prefix="falsifiable-index-") as tmp:
        index = Path(tmp) / "index"
        real = paths.git_dir / "index"
        if real.exists():
            shutil.copy2(real, index)
        env = {"GIT_INDEX_FILE": str(index), **IDENTITY}
        limit = max_file_mb * 1024 * 1024
        others = gitx.git(["ls-files", "-z", "--others", "--exclude-standard"], root, env)
        skipped = sorted(f for f in others.split("\0") if f and _size(root / f) > limit)
        gitx.git(["add", "-A", "--", "."], root, env)
        if skipped:
            gitx.git(["rm", "-q", "--cached", "--", *skipped], root, env)
        tree = gitx.git(["write-tree"], root, env)
    parent = ["-p", head] if head else []
    commit = gitx.git(["commit-tree", tree, *parent, "-m", "falsifiable snapshot"], root, IDENTITY)
    extra = 0
    if head:
        extra = len(
            gitx.git(["diff", "--name-only", "--no-ext-diff", head, tree], root).splitlines()
        )
    return Snapshot(commit, tree, head, extra, skipped, started, reflog_length(root))


def reflog_length(root: Path) -> int:
    """How many entries HEAD's reflog has; entries past this count are this session's."""
    out = gitx.git(["log", "-g", "--format=%H", "HEAD"], root, check=False)
    return len(out.splitlines())


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def race_suspect(root: Path, snap: Snapshot) -> bool:
    """True when a changed file was modified after the snapshot started (6.1 "Races")."""
    files = gitx.git(["ls-files", "-z", "-m", "-o", "--exclude-standard"], root).split("\0")
    for f in filter(None, files):
        try:
            if os.stat(root / f).st_mtime > snap.started:
                return True
        except OSError:
            continue
    return False


MADE = re.compile(r"^commit( \((amend|initial|merge)\))?: ")


def head_moved(paths: RepoPaths, base_head: str | None, reflog_len: int) -> str | None:
    """Why the base is uncertain because ``HEAD`` brought in outside commits, or None.

    Every reflog entry since the base (the entries past ``reflog_len``) is checked
    the same way: the commits it makes reachable from ``HEAD`` that weren't
    reachable from the base's ``HEAD`` must each have been committed in this
    session. So plain commits, amends, ``checkout -b`` and ``stash`` pass, and a
    pull, merge or checkout of someone else's work doesn't (6.1).
    """
    if not base_head:
        return None
    root = paths.toplevel
    log = gitx.git(["log", "-g", "--format=%H%x09%gs", "HEAD"], root, check=False)
    lines = log.splitlines()
    entries = [ln.split("\t", 1) for ln in lines[: max(0, len(lines) - reflog_len)]]
    entries = [e for e in entries if len(e) == 2]
    made = {h for h, subject in entries if MADE.match(subject)}
    for new, subject in entries:
        reachable = gitx.git(["rev-list", new, f"^{base_head}"], root, check=False)
        outside = [c for c in reachable.splitlines() if c not in made]
        if outside:
            return f"HEAD moved since the base was taken ({subject})"
    return None
