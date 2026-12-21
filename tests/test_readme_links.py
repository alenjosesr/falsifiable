"""Every local link and image in the top-level docs points at a real file."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["README.md", "CONTRIBUTING.md", "SECURITY.md", "CHANGELOG.md"]
LINK = re.compile(r"""(?:\]\(|src=["']|srcset=["'])([^)"'\s#]+)""")


def local_targets(text):
    for target in LINK.findall(text):
        if re.match(r"[a-z]+:", target) or target.startswith("//"):
            continue
        yield target


@pytest.mark.parametrize("doc", DOCS)
def test_local_links_exist(doc):
    path = ROOT / doc
    missing = [t for t in local_targets(path.read_text()) if not (path.parent / t).exists()]
    assert missing == []


def test_finds_links():
    sample = '![a](docs/x.png) <img src="y.svg"> [b](https://e.com) [c](#top)'
    assert list(local_targets(sample)) == ["docs/x.png", "y.svg"]
