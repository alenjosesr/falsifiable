"""Release helper: one version everywhere, checked against the tag.

python scripts/release.py bump 0.2.0     set the version in every file
python scripts/release.py check 0.2.0    fail unless every file says 0.2.0
python scripts/release.py notes 0.2.0    print the changelog section for 0.2.0
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = r"\d+\.\d+\.\d+(?:[-.]?(?:a|b|rc)\d+)?"
FILES = {
    "pyproject.toml": re.compile(rf'^(version = ")({VERSION})(")', re.M),
    "src/falsifiable/__init__.py": re.compile(rf'^(__version__ = ")({VERSION})(")', re.M),
    ".claude-plugin/plugin.json": re.compile(rf'("version": ")({VERSION})(")'),
    ".claude-plugin/marketplace.json": re.compile(rf'("version": ")({VERSION})(")'),
}


def versions(root: Path) -> dict:
    out = {}
    for rel, pattern in FILES.items():
        m = pattern.search((root / rel).read_text())
        out[rel] = m.group(2) if m else None
    return out


def check(root: Path, version: str) -> None:
    wrong = {rel: v for rel, v in versions(root).items() if v != version}
    if wrong:
        sys.exit(f"version {version} expected, found: {wrong}")
    if f"## [{version}]" not in (root / "CHANGELOG.md").read_text():
        sys.exit(f"CHANGELOG.md has no section for {version}")


def notes(root: Path, version: str) -> str:
    text = (root / "CHANGELOG.md").read_text()
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    if not m:
        sys.exit(f"CHANGELOG.md has no section for {version}")
    return m.group(1).strip() + "\n"


def bump(root: Path, version: str) -> None:
    if not re.fullmatch(VERSION, version):
        sys.exit(f"not a version: {version}")
    for rel, pattern in FILES.items():
        path = root / rel
        text, n = pattern.subn(rf"\g<1>{version}\g<3>", path.read_text())
        if n == 0:
            sys.exit(f"no version found in {rel}")
        if rel.endswith(".json"):
            json.loads(text)  # still valid
        path.write_text(text)


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] not in ("bump", "check", "notes"):
        sys.exit(__doc__)
    command, version = sys.argv[1], sys.argv[2].removeprefix("v")
    if command == "bump":
        bump(ROOT, version)
    elif command == "check":
        check(ROOT, version)
    else:
        sys.stdout.write(notes(ROOT, version))


if __name__ == "__main__":
    main()
