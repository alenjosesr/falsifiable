import pytest

from falsifiable import gitx


def test_clean_env_strips_git_vars(monkeypatch):
    monkeypatch.setenv("GIT_INDEX_FILE", "/tmp/x")
    monkeypatch.setenv("GIT_DIR", "/tmp/y")
    env = gitx.clean_env()
    assert "GIT_INDEX_FILE" not in env
    assert "GIT_DIR" not in env
    assert env["GIT_LFS_SKIP_SMUDGE"] == "1"
    assert env["GIT_NO_LAZY_FETCH"] == "1"


def test_git_ignores_inherited_index(repo, monkeypatch, tmp_path):
    repo.write("a.txt", "a")
    repo.commit()
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "bogus-index"))
    assert gitx.git(["ls-files"], repo.root) == "a.txt"


def test_repo_paths_in_linked_worktree(repo, tmp_path):
    repo.write("a.txt", "a")
    repo.commit()
    repo.git("worktree", "add", "-q", str(tmp_path / "wt"))
    p = gitx.repo_paths(tmp_path / "wt")
    assert p.toplevel == (tmp_path / "wt").resolve()
    assert p.git_dir != p.common_dir
    assert p.common_dir == (repo.root / ".git").resolve()


def test_repo_paths_outside_repo(tmp_path):
    with pytest.raises(gitx.NotARepo):
        gitx.repo_paths(tmp_path)


def test_unsupported_supported_repo(repo):
    repo.write("a.txt", "a")
    repo.commit()
    assert gitx.unsupported(gitx.repo_paths(repo.root), explicit_base=False) is None


def test_unsupported_no_commits(repo):
    assert "no commits" in gitx.unsupported(gitx.repo_paths(repo.root), explicit_base=False)


def test_unsupported_detects_submodule(repo, tmp_path):
    from helpers import Repo

    sub = Repo(tmp_path / "sub")
    sub.write("s.txt", "s")
    sub.commit()
    repo.write("a.txt", "a")
    repo.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub.root), "sub")
    repo.commit()
    assert "submodule" in gitx.unsupported(gitx.repo_paths(repo.root), explicit_base=False)


def test_unsupported_detects_sparse(repo):
    repo.write("a.txt", "a")
    repo.commit()
    repo.git("config", "core.sparseCheckout", "true")
    assert "sparse" in gitx.unsupported(gitx.repo_paths(repo.root), explicit_base=False)


def test_unsupported_shallow_without_base(repo, tmp_path):
    from helpers import Repo

    repo.write("a.txt", "a")
    repo.commit()
    repo.write("a.txt", "b")
    repo.commit()
    clone = tmp_path / "clone"
    Repo.__new__(Repo)
    import subprocess

    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{repo.root}", str(clone)], check=True
    )
    p = gitx.repo_paths(clone)
    assert "shallow" in gitx.unsupported(p, explicit_base=False)
    assert gitx.unsupported(p, explicit_base=True) is None


def test_unsupported_user_git_dir_mismatch(repo, tmp_path, monkeypatch):
    repo.write("a.txt", "a")
    repo.commit()
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere.git"))
    assert "GIT_DIR" in gitx.unsupported(gitx.repo_paths(repo.root), explicit_base=False)
