import os
import time

from falsifiable import gitx, snapshot


def _status(repo):
    return repo.git("status", "--porcelain", "--untracked-files=all")


def test_snapshot_leaves_index_and_tree_untouched(repo):
    repo.write("a.py", "a = 1\n")
    repo.write("b.py", "b = 1\n")
    repo.commit()
    repo.write("a.py", "a = 2\n")
    repo.git("add", "a.py")  # staged
    repo.write("b.py", "b = 2\n")  # unstaged
    repo.write("new.py", "n = 1\n")  # untracked
    before = _status(repo)  # status refreshes the index, so read it after
    index = (repo.root / ".git" / "index").read_bytes()
    head = repo.git("rev-parse", "HEAD")
    snap = snapshot.take(gitx.repo_paths(repo.root), 50)
    assert (repo.root / ".git" / "index").read_bytes() == index
    assert _status(repo) == before
    assert repo.git("rev-parse", "HEAD") == head
    assert snap.head_commit == head
    assert repo.git("show", f"{snap.commit}:a.py") == "a = 2"
    assert repo.git("show", f"{snap.commit}:b.py") == "b = 2"
    assert repo.git("show", f"{snap.commit}:new.py") == "n = 1"
    assert snap.extra_files == 3


def test_snapshot_excludes_ignored(repo):
    repo.write(".gitignore", ".env\n")
    repo.commit()
    repo.write(".env", "SECRET=1\n")
    snap = snapshot.take(gitx.repo_paths(repo.root), 50)
    assert ".env" not in repo.git("ls-tree", "-r", "--name-only", snap.commit)


def test_snapshot_skips_large_untracked(repo):
    repo.write("a.py", "")
    repo.commit()
    (repo.root / "big.bin").write_bytes(b"x" * (2 * 1024 * 1024))
    snap = snapshot.take(gitx.repo_paths(repo.root), 1)
    assert snap.skipped_large == ["big.bin"]
    assert "big.bin" not in repo.git("ls-tree", "-r", "--name-only", snap.commit)


def test_race_suspect_after_edit(repo):
    repo.write("a.py", "a = 1\n")
    repo.commit()
    snap = snapshot.take(gitx.repo_paths(repo.root), 50)
    assert not snapshot.race_suspect(repo.root, snap)
    p = repo.write("a.py", "a = 2\n")
    future = time.time() + 5
    os.utime(p, (future, future))
    assert snapshot.race_suspect(repo.root, snap)


def test_head_moved_ignores_commit_checkout_b_and_stash(repo):
    repo.write("a.py", "a = 1\n")
    repo.commit()
    snap = snapshot.take(gitx.repo_paths(repo.root), 50)
    repo.git("checkout", "-q", "-b", "fix")
    repo.write("a.py", "a = 2\n")
    repo.git("stash", "-q")
    repo.git("stash", "pop", "-q")
    repo.commit("fix")
    repo.git("commit", "-q", "--amend", "-m", "fix 2")
    assert (
        snapshot.head_moved(gitx.repo_paths(repo.root), snap.head_commit, snap.reflog_len) is None
    )


def test_head_moved_flags_outside_commits(repo, tmp_path):
    repo.write("a.py", "a = 1\n")
    repo.commit()
    repo.git("checkout", "-q", "-b", "other")
    repo.write("b.py", "b = 1\n")
    repo.commit("someone else's work")
    repo.git("checkout", "-q", "main")
    snap = snapshot.take(gitx.repo_paths(repo.root), 50)
    repo.git("merge", "-q", "other")
    assert snapshot.head_moved(gitx.repo_paths(repo.root), snap.head_commit, snap.reflog_len)
