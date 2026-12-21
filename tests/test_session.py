import json
import os
import time

from falsifiable import config, gitx, session


def _paths(repo):
    repo.write("a.py", "a = 1\n")
    repo.commit()
    return gitx.repo_paths(repo.root)


def test_ensure_base_is_idempotent(repo):
    p = _paths(repo)
    s1 = session.ensure_base(p, "abc", None, config.Config(), source="session-start")
    repo.write("a.py", "a = 2\n")
    s2 = session.ensure_base(p, "abc", None, config.Config(), source="prompt")
    assert s1.base_commit == s2.base_commit
    assert s2.base_uncertain is None
    assert repo.git("rev-parse", "refs/falsifiable/session-abc") == s1.base_commit


def test_prompt_hook_without_transcript_marks_uncertain(repo):
    p = _paths(repo)
    s = session.ensure_base(p, "s1", None, config.Config(), source="prompt")
    assert s.base_uncertain


def test_transcript_with_tool_call_marks_uncertain(repo, tmp_path):
    p = _paths(repo)
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"message": {"content": [{"type": "tool_use", "name": "Edit"}]}}))
    assert session.ensure_base(p, "s2", str(t), config.Config(), source="prompt").base_uncertain
    t2 = tmp_path / "t2.jsonl"
    t2.write_text(json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n")
    s = session.ensure_base(p, "s3", str(t2), config.Config(), source="prompt")
    assert s.base_uncertain is None


def test_session_ids_are_sanitised(repo):
    p = _paths(repo)
    s = session.ensure_base(p, "../../evil", None, config.Config(), source="session-start")
    assert "/" not in s.id and ".." not in s.id
    assert session.session_file(p, "../../evil").parent == p.git_dir / "falsifiable"


def test_fallback_base_is_head_and_uncertain(repo):
    p = _paths(repo)
    s = session.fallback(p, "nohook")
    assert s.base_commit == repo.git("rev-parse", "HEAD")
    assert s.base_uncertain


def test_trust_is_per_repository(repo, tmp_path):
    p = _paths(repo)
    assert not session.trusted(p.toplevel)
    session.trust(p.toplevel, "by the person")
    assert session.trusted(p.toplevel)
    assert not session.trusted(tmp_path)


def test_prune_removes_old_refs(repo):
    p = _paths(repo)
    s = session.ensure_base(p, "old", None, config.Config(), source="session-start")
    f = session.session_file(p, "old")
    old = time.time() - 8 * 86400
    os.utime(f, (old, old))
    session.prune(p)
    assert not f.exists()
    assert gitx.git(["for-each-ref", "refs/falsifiable/"], p.toplevel) == ""
    assert s.base_commit
