"""Optional configuration (section 10).

Read from ``[tool.falsifiable]`` in ``pyproject.toml``, from ``falsifiable.toml`` or
from the ``falsifiable`` key of ``package.json``. A package's own config wins over
the repository root's for that package (6.3.1). Unknown keys and values of the
wrong type are ignored with a warning, so a typo never breaks a check.
"""

from __future__ import annotations

import json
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


def _section(folder: Path, warnings: list) -> dict:
    out: dict = {}
    sources = [
        (folder / "pyproject.toml", lambda d: d.get("tool", {}).get("falsifiable", {})),
        (folder / "falsifiable.toml", lambda d: d),
    ]
    for path, pick in sources:
        if path.is_file():
            try:
                out.update(pick(read_toml(path)) or {})
            except (ValueError, OSError) as e:
                warnings.append(f"config not read: {e}")
    pkg = folder / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text())
            if isinstance(data, dict) and isinstance(data.get("falsifiable"), dict):
                out.update(data["falsifiable"])
        except (ValueError, OSError) as e:
            warnings.append(f"package.json not read: {e}")
    return out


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


def load(package_dir: Path, root: Path) -> Config:
    """The config for one package: defaults, then the root's, then the package's own."""
    cfg = Config()
    _apply(cfg, _section(Path(root), cfg.warnings))
    if Path(package_dir).resolve() != Path(root).resolve():
        _apply(cfg, _section(Path(package_dir), cfg.warnings))
    return cfg
