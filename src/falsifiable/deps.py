"""Did dependency versions change? One definition, used everywhere (6.5.1).

A package that is on both sides has a different resolved version in a lock file,
or, when the repository has no lock file, a different version specifier in a
dependency file. Adding or removing a package doesn't count.
"""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

from falsifiable import gitx
from falsifiable.changes import LOCK_FILES, Change, show
from falsifiable.config import _toml

REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*([^;#]*)")


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _toml_lock(text: str) -> dict:
    data = _toml.loads(text)
    return {norm(p["name"]): str(p.get("version")) for p in data.get("package", []) if "name" in p}


def _pipfile_lock(text: str) -> dict:
    data = json.loads(text)
    out = {}
    for group in ("default", "develop"):
        for name, info in data.get(group, {}).items():
            out[norm(name)] = str(info.get("version"))
    return out


def _npm_lock(text: str) -> dict:
    data = json.loads(text)
    return {
        k.split("node_modules/")[-1]: str(v.get("version"))
        for k, v in data.get("packages", {}).items()
        if k
    }


LOCK_READERS = {
    "uv.lock": _toml_lock,
    "poetry.lock": _toml_lock,
    "pdm.lock": _toml_lock,
    "Pipfile.lock": _pipfile_lock,
    "package-lock.json": _npm_lock,
}


def _requirements(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        line = line.split(" #")[0].strip()
        if not line or line.startswith(("#", "-")):
            continue
        m = REQ.match(line)
        if m:
            out[norm(m.group(1))] = m.group(3).replace(" ", "")
    return out


def _pyproject(text: str) -> dict:
    data = _toml.loads(text)
    specs: list = list(data.get("project", {}).get("dependencies", []))
    for group in data.get("project", {}).get("optional-dependencies", {}).values():
        specs += group
    for group in data.get("dependency-groups", {}).values():
        specs += [s for s in group if isinstance(s, str)]
    out = _requirements("\n".join(specs))
    poetry = data.get("tool", {}).get("poetry", {})
    tables = [poetry.get("dependencies", {}), poetry.get("dev-dependencies", {})]
    tables += [g.get("dependencies", {}) for g in poetry.get("group", {}).values()]
    for table in tables:
        for name, spec in table.items():
            out[norm(name)] = json.dumps(spec, sort_keys=True)
    return out


def _differs(a: dict, b: dict) -> bool:
    return any(a[k] != b[k] for k in set(a) & set(b))


def versions_changed(root, base: str, head: str, change: Change) -> bool:
    """True when a dependency on both sides changed version (see the module docstring)."""
    dep_files = [
        f
        for f in change.files
        if f.kind == "deps"
        or (f.kind == "source" and PurePosixPath(f.path).name == "pyproject.toml")
    ]
    if not dep_files:
        return False
    tree = gitx.git(["ls-tree", "-r", "--name-only", head], root).splitlines()
    has_lock = any(PurePosixPath(p).name in LOCK_FILES for p in tree)
    for f in dep_files:
        name = PurePosixPath(f.path).name
        before, after = show(root, base, f.old_path or f.path), show(root, head, f.path)
        if before is None or after is None:
            continue
        try:
            if has_lock:
                if name in LOCK_READERS:
                    if _differs(LOCK_READERS[name](before), LOCK_READERS[name](after)):
                        return True
                elif name in LOCK_FILES:  # pnpm and yarn locks: not parsed, assume a change
                    return True
            elif name == "pyproject.toml":
                if _differs(_pyproject(before), _pyproject(after)):
                    return True
            elif name.endswith(".txt") or name == "Pipfile":
                if _differs(_requirements(before), _requirements(after)):
                    return True
        except (ValueError, KeyError, AttributeError, TypeError):
            return True  # unreadable: assume it changed, which only ever gives couldn't check
    return False
