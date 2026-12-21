import os
import threading
import time

import pytest

from falsifiable import changes, config, gitx, worktrees


def _setup(repo):
    repo.write("src/pkg/mod.py", "x = 1\n")
    repo.write("tests/test_mod.py", "def test_x(): pass\n")
    repo.write("tests/old_helper.py", "y = 1\n")
    repo.write(".gitignore", ".env\n")
    base = repo.commit()
    return gitx.repo_paths(repo.root), base


def test_acquire_creates_tree_under_cache(repo):
    paths, base = _setup(repo)
    t = worktrees.acquire(paths, base, "base")
    assert worktrees.cache_root() in t.path.parents
    assert (t.path / "src/pkg/mod.py").read_text() == "x = 1\n"
    assert oct(worktrees.cache_root().stat().st_mode & 0o777) == "0o700"
    again = worktrees.acquire(paths, base, "base")
    assert again.path == t.path


def test_reset_cleans_written_files(repo):
    paths, base = _setup(repo)
    t = worktrees.acquire(paths, base, "base")
    (t.path / "junk.txt").write_text("x")
    (t.path / "src/pkg/mod.py").write_text("changed")
    worktrees.reset(paths, t, base)
    assert not (t.path / "junk.txt").exists()
    assert (t.path / "src/pkg/mod.py").read_text() == "x = 1\n"


def test_reset_refuses_person_checkout(repo):
    paths, base = _setup(repo)
    with pytest.raises(worktrees.GuardError):
        worktrees.reset(paths, worktrees.Tree(paths.toplevel, base), base)
    assert (repo.root / "src/pkg/mod.py").exists()


def test_reset_refuses_without_marker(repo, tmp_path):
    paths, base = _setup(repo)
    t = worktrees.acquire(paths, base, "base")
    (worktrees.admin_dir(t.path) / worktrees.MARKER).unlink()
    with pytest.raises(worktrees.GuardError):
        worktrees.reset(paths, t, base)


def test_reset_refuses_folder_outside_cache(repo, tmp_path):
    paths, base = _setup(repo)
    repo.git("worktree", "add", "-q", "--detach", str(tmp_path / "elsewhere"), base)
    with pytest.raises(worktrees.GuardError):
        worktrees.reset(paths, worktrees.Tree(tmp_path / "elsewhere", base), base)


def test_apply_files_brings_head_tests_and_deletions(repo):
    paths, base = _setup(repo)
    repo.write("tests/test_mod.py", "def test_x(): assert 1\n")
    repo.write("tests/data/case.json", "{}\n")
    repo.rm("tests/old_helper.py")
    repo.write("src/pkg/mod.py", "x = 2\n")
    head = repo.commit()
    ch = changes.analyze(repo.root, base, head, config.Config())
    t = worktrees.acquire(paths, base, "base")
    worktrees.apply_files(paths, t, head, ch.of_kind("test"))
    assert (t.path / "tests/test_mod.py").read_text() == "def test_x(): assert 1\n"
    assert (t.path / "tests/data/case.json").exists()
    assert not (t.path / "tests/old_helper.py").exists()
    assert (t.path / "src/pkg/mod.py").read_text() == "x = 1\n"


def test_overlay_copies_ignored_env_file(repo):
    paths, base = _setup(repo)
    (repo.root / ".env").write_text("TOKEN=1\n")
    t = worktrees.acquire(paths, base, "base")
    worktrees.overlay(repo.root, t, [".env", "../outside"])
    assert (t.path / ".env").read_text() == "TOKEN=1\n"
    assert not (t.path.parent / "outside").exists()


def test_lock_serialises(repo):
    paths, _ = _setup(repo)
    order = []

    def hold():
        with worktrees.lock(paths, "k", timeout=5):
            order.append("a")
            time.sleep(0.3)
            order.append("b")

    th = threading.Thread(target=hold)
    th.start()
    time.sleep(0.1)
    with worktrees.lock(paths, "k", timeout=5):
        order.append("c")
    th.join()
    assert order == ["a", "b", "c"]


def test_lock_times_out(repo):
    paths, _ = _setup(repo)
    with worktrees.lock(paths, "k", timeout=1):
        with pytest.raises(TimeoutError):
            with worktrees.lock(paths, "k", timeout=0.2):
                pass


def test_evict_removes_old_trees(repo):
    paths, base = _setup(repo)
    t = worktrees.acquire(paths, base, "base")
    old = time.time() - 8 * 86400
    os.utime(t.path, (old, old))
    worktrees.evict(paths, max_gb=5)
    assert not t.path.exists()
    assert str(t.path) not in repo.git("worktree", "list")


def test_checks_leave_the_persons_own_worktrees_registered(repo, tmp_path):
    import shutil

    paths, base = _setup(repo)
    theirs = tmp_path / "theirs"
    repo.git("worktree", "add", "-q", "--detach", str(theirs), base)
    shutil.rmtree(theirs)  # an unmounted drive, for example
    t = worktrees.acquire(paths, base, "base")
    old = time.time() - 8 * 86400
    os.utime(t.path, (old, old))
    worktrees.evict(paths, max_gb=5)
    assert str(theirs) in repo.git("worktree", "list")


def test_evict_removes_old_base_environments(repo):
    paths, _ = _setup(repo)
    venv = worktrees.repo_cache(paths) / "venv-abc"
    (venv / "bin").mkdir(parents=True)
    old = time.time() - 8 * 86400
    os.utime(venv, (old, old))
    worktrees.evict(paths, max_gb=5)
    assert not venv.exists()


@pytest.mark.parametrize(
    "table",
    [
        '[tool.hatch]\nbuild.hooks.vcs.version-file = "pkg/_version.py"\n',
        '[tool.pdm.version]\nsource = "scm"\nwrite_to = "pkg/_version.py"\n',
        '[tool.setuptools_scm]\nversion_file = "pkg/_version.py"\n',
    ],
)
def test_generated_version_files_reach_the_trees(repo, table):
    repo.write(".gitignore", "pkg/_version.py\n")
    repo.write("pyproject.toml", "[project]\nname = 'pkg'\n" + table)
    paths, base = _setup(repo)
    (repo.root / "pkg").mkdir(exist_ok=True)
    (repo.root / "pkg" / "_version.py").write_text("version = '1.0'\n")
    t = worktrees.acquire(paths, base, "head")
    worktrees.overlay(repo.root, t, [])
    assert (t.path / "pkg" / "_version.py").read_text() == "version = '1.0'\n"
