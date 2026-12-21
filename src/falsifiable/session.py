"""Per-session state: the base, the mode, declarations and nudges (6.1, 6.8, 8.1).

Session files live under the worktree's own git folder; trust and the list of
repositories live in ``~/.local/state/falsifiable`` (``XDG_STATE_HOME``).
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from falsifiable import gitx, snapshot
from falsifiable.config import Config
from falsifiable.gitx import RepoPaths

FORMAT = 1
MAX_AGE = 7 * 86400


@dataclass
class Session:
    id: str
    base_commit: str | None = None
    base_tree: str | None = None
    base_head: str | None = None
    base_started: float = 0.0
    base_extra_files: int = 0
    base_reflog_len: int = 0
    base_uncertain: str | None = None
    mode: str | None = None
    switches: list = field(default_factory=list)
    declarations: list = field(default_factory=list)
    nudges: list = field(default_factory=list)
    last_key: str | None = None
    created: float = field(default_factory=time.time)
    format: int = FORMAT


def safe_id(sid: str) -> str:
    """A session id that is safe in a file name and a ref name."""
    if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid or ""):
        return sid
    return "h" + hashlib.sha256((sid or "").encode()).hexdigest()[:16]


def folder(paths: RepoPaths) -> Path:
    d = paths.git_dir / "falsifiable"
    d.mkdir(parents=True, exist_ok=True)
    return d


def session_file(paths: RepoPaths, sid: str) -> Path:
    return folder(paths) / f"session-{safe_id(sid)}.json"


def load(paths: RepoPaths, sid: str) -> Session | None:
    try:
        data = json.loads(session_file(paths, sid).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format", 0) > FORMAT:
        return None
    known = Session.__dataclass_fields__
    return Session(**{k: v for k, v in data.items() if k in known})


def save(paths: RepoPaths, s: Session) -> None:
    f = session_file(paths, s.id)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(s), indent=1))
    os.replace(tmp, f)


@contextlib.contextmanager
def _locked(paths: RepoPaths, sid: str):
    with open(folder(paths) / f"session-{safe_id(sid)}.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _transcript_has_tool_call(path: str | None) -> bool | None:
    """True/False from the host's transcript; None when it can't be read."""
    if not path:
        return None
    try:
        with open(os.path.expanduser(path), encoding="utf-8", errors="replace") as f:
            return any('"tool_use"' in line for line in f)
    except OSError:
        return None


def ensure_base(
    paths: RepoPaths, sid: str, transcript: str | None, cfg: Config, source: str
) -> Session:
    """Take the session's base snapshot once; the first hook to run wins (6.1)."""
    with _locked(paths, sid):
        s = load(paths, sid) or Session(safe_id(sid))
        if s.base_commit:
            return s
        reason = None
        if source == "prompt":
            used = _transcript_has_tool_call(transcript)
            if used is None:
                reason = "the base was taken at the first prompt without a transcript to confirm it"
            elif used:
                reason = "the base was taken after the agent had already used tools"
        snap = snapshot.take(paths, cfg.snapshot_max_file_mb)
        if snapshot.race_suspect(paths.toplevel, snap):
            reason = reason or "files changed while the base snapshot was being taken"
        s.base_commit, s.base_tree, s.base_head = snap.commit, snap.tree, snap.head_commit
        s.base_started, s.base_extra_files = snap.started, snap.extra_files
        s.base_reflog_len = snap.reflog_len
        s.base_uncertain = reason
        gitx.git(["update-ref", f"refs/falsifiable/session-{s.id}", snap.commit], paths.toplevel)
        save(paths, s)
        return s


def fallback(paths: RepoPaths, sid: str) -> Session:
    """No hook took a snapshot: the base is ``HEAD``, marked uncertain (6.1)."""
    with _locked(paths, sid):
        s = load(paths, sid) or Session(safe_id(sid))
        if not s.base_commit:
            head = gitx.git(["rev-parse", "HEAD"], paths.toplevel)
            s.base_commit = s.base_head = head
            s.base_tree = gitx.git(["rev-parse", f"{head}^{{tree}}"], paths.toplevel)
            s.base_started = time.time()
            s.base_reflog_len = snapshot.reflog_length(paths.toplevel)
            s.base_uncertain = "no snapshot was taken at session start, so HEAD is the base"
            save(paths, s)
        return s


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    d = Path(base) / "falsifiable"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _trust_file() -> Path:
    return state_dir() / "trust.json"


def trusted(root: Path) -> bool:
    try:
        data = json.loads(_trust_file().read_text())
    except (OSError, ValueError):
        return False
    return str(Path(root).resolve()) in data


def trust(root: Path, how: str) -> None:
    f = _trust_file()
    try:
        data = json.loads(f.read_text())
    except (OSError, ValueError):
        data = {}
    data[str(Path(root).resolve())] = {"how": how, "at": time.time()}
    f.write_text(json.dumps(data, indent=1))


def register_repo(root: Path) -> None:
    f = state_dir() / "repos.txt"
    path = str(Path(root).resolve())
    existing = f.read_text().splitlines() if f.exists() else []
    if path not in existing:
        with open(f, "a") as fh:
            fh.write(path + "\n")


def repos() -> list:
    f = state_dir() / "repos.txt"
    return [Path(p) for p in f.read_text().splitlines() if p] if f.exists() else []


def prune(paths: RepoPaths) -> None:
    """Remove session files and refs older than 7 days."""
    now = time.time()
    for f in folder(paths).glob("session-*.json"):
        if now - f.stat().st_mtime > MAX_AGE:
            sid = f.stem[len("session-") :]
            f.unlink(missing_ok=True)
            (f.parent / f"session-{sid}.lock").unlink(missing_ok=True)
            gitx.git(["update-ref", "-d", f"refs/falsifiable/session-{sid}"], paths.toplevel,
                     check=False)  # fmt: skip
