"""Optional configuration (section 10).

Read from ``[tool.falsifiable]`` in ``pyproject.toml``, from ``falsifiable.toml`` or
from the ``falsifiable`` key of ``package.json``. A package's own config wins over
the repository root's for that package (6.3.1). Unknown keys and values of the
wrong type are ignored with a warning, so a typo never breaks a check.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields
from pathlib import Path

try:
    import tomllib as _toml
except ModuleNotFoundError:  # Python 3.9 and 3.10
    from falsifiable._vendor import tomli as _toml  # type: ignore[no-redef]

CHOICES = {
    "mode": {"off", "report", "nudge", "strict"},
    "runner": {"auto", "pytest", "vitest", "jest"},
    "check_lock": {"worktree", "repository"},
}


@dataclass
class Config:
    mode: str = "nudge"
    runner: str = "auto"
    python: str = ""
    test_command: str = ""
    junit_command: str = ""
    build_command: str = ""
    install_command: str = ""
    base_python: str = ""
    check_lock: str = "worktree"
    overlay: list = field(default_factory=list)
    cache_max_gb: float = 5.0
    snapshot_max_file_mb: float = 50.0
    timeout_seconds: float = 120.0
    nudge_on_no_tests: bool = False
    band: bool = True
    test_patterns: list = field(default_factory=list)
    extra_test_patterns: list = field(default_factory=list)
    warnings: list = field(default_factory=list, compare=False)


def read_toml(path: Path) -> dict:
    """Parse a TOML file; raises ``ValueError`` on bad TOML."""
    with open(path, "rb") as f:
        try:
            return _toml.load(f)
        except _toml.TOMLDecodeError as e:
            raise ValueError(f"{path}: {e}") from e


def _section(read, warnings: list) -> dict:
    """Settings from one folder; ``read(name)`` gives a file's text or None."""
    out: dict = {}
    for name, pick in (
        ("pyproject.toml", lambda d: d.get("tool", {}).get("falsifiable", {})),
        ("falsifiable.toml", lambda d: d),
    ):
        text = read(name)
        if text is not None:
            try:
                out.update(pick(_toml.loads(text)) or {})
            except (_toml.TOMLDecodeError, AttributeError) as e:
                warnings.append(f"config not read: {name}: {e}")
    text = read("package.json")
    if text is not None:
        try:
            data = json.loads(text)
            if isinstance(data, dict) and isinstance(data.get("falsifiable"), dict):
                out.update(data["falsifiable"])
        except ValueError as e:
            warnings.append(f"package.json not read: {e}")
    return out


def _disk(folder: Path):
    def read(name: str):
        try:
            return (folder / name).read_text()
        except (OSError, UnicodeDecodeError):
            return None

    return read


def _commit(root: Path, commit: str, folder: Path):
    # The repository path of the folder, from the path itself: never follow a symlink on
    # disk, which could point anywhere (or outside the repository).
    rel = os.path.relpath(os.path.abspath(folder), os.path.abspath(root)).replace(os.sep, "/")
    if rel == ".." or rel.startswith("../"):
        raise ValueError(f"{folder} is outside the repository")
    prefix = "" if rel == "." else rel + "/"

    def read(name: str):
        from falsifiable import gitx

        try:
            return gitx.git(["show", f"{commit}:{prefix}{name}"], root)
        except gitx.GitError:
            return None

    return read


def _apply(cfg: Config, values: dict) -> None:
    types = {f.name: type(f.default) if f.default is not None else str for f in fields(Config)}
    types.update({"overlay": list, "test_patterns": list, "extra_test_patterns": list})
    for key, val in values.items():
        if key == "warnings" or key not in types:
            cfg.warnings.append(f"unknown config key {key!r} ignored")
            continue
        want = types[key]
        if want is float and isinstance(val, (int, float)) and not isinstance(val, bool):
            val = float(val)
        if not isinstance(val, want) or (want is list and not all(isinstance(x, str) for x in val)):
            cfg.warnings.append(f"config key {key!r} has the wrong type; default used")
            continue
        if key in CHOICES and val not in CHOICES[key]:
            cfg.warnings.append(f"config key {key!r} = {val!r} isn't one of {sorted(CHOICES[key])}")
            continue
        setattr(cfg, key, val)


def load(package_dir: Path, root: Path, commit: str | None = None) -> Config:
    """The config for one package: defaults, then the root's, then the package's own.

    With ``commit``, the files are read from that commit instead of the disk, so an
    ignored or untracked config file can't steer a check (11)."""
    cfg = Config()

    def reader(folder):
        return _commit(root, commit, folder) if commit else _disk(Path(folder))

    _apply(cfg, _section(reader(root), cfg.warnings))
    if Path(package_dir).resolve() != Path(root).resolve():
        _apply(cfg, _section(reader(package_dir), cfg.warnings))
    return cfg
