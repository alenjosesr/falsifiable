"""The release script keeps every version in step and reads the changelog."""

import importlib.util
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load():
    spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_version_in_the_repository_agrees():
    release = load()
    versions = release.versions(ROOT)
    assert len(set(versions.values())) == 1, versions


def test_check_refuses_a_tag_that_doesnt_match():
    release = load()
    current = next(iter(release.versions(ROOT).values()))
    release.check(ROOT, current)
    with pytest.raises(SystemExit):
        release.check(ROOT, "9.9.9")


def test_notes_are_the_changelog_section():
    release = load()
    current = next(iter(release.versions(ROOT).values()))
    notes = release.notes(ROOT, current)
    assert notes.startswith("### ") and "## [" not in notes
    first = release.notes(ROOT, "0.1.0")
    assert first.startswith("### Added") and "junit_command" in first and "## [" not in first


def test_bump_changes_every_file(tmp_path):
    release = load()
    for rel in release.FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    release.bump(tmp_path, "0.2.0")
    assert set(release.versions(tmp_path).values()) == {"0.2.0"}


def test_the_pypi_readme_links_only_to_full_urls():
    """PyPI shows the README without the repository's files: every link must be absolute."""
    import re

    try:
        import tomllib as toml
    except ImportError:  # Python < 3.11
        from falsifiable._vendor import tomli as toml

    conf = toml.loads((ROOT / "pyproject.toml").read_text())
    hook = conf["tool"]["hatch"]["metadata"]["hooks"]["fancy-pypi-readme"]
    text = (ROOT / "README.md").read_text()
    for sub in hook["substitutions"]:
        text = re.sub(sub["pattern"], sub["replacement"], text)
    relative = re.findall(
        r'(?:src|srcset|href)="(?!https://)[^"]*"|\]\((?!https://|#)[^)]*\)', text
    )
    assert relative == []
    assert (
        'src="https://raw.githubusercontent.com/alenjosesr/falsifiable/main/docs/images/logo.svg"'
        in text
    )
