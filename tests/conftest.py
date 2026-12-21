import os

import pytest

from helpers import ENV, Repo


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    """Keep falsifiable's state and cache folders inside the test's tmp dir."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "_state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "_cache"))
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    for k in list(os.environ):
        if k.startswith("GIT_") and k not in ENV:
            monkeypatch.delenv(k, raising=False)


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "repo")
