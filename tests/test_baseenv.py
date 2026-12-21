from falsifiable import baseenv


def test_env_key_depends_on_command_and_interpreter(tmp_path):
    (tmp_path / "requirements.txt").write_text("attrs==23.1\n")
    a = baseenv.env_key(tmp_path, ["pip", "install", "-r", "requirements.txt"], "/usr/bin/python3")
    b = baseenv.env_key(tmp_path, ["pip", "install", "attrs"], "/usr/bin/python3")
    c = baseenv.env_key(
        tmp_path, ["pip", "install", "-r", "requirements.txt"], "/opt/py/bin/python"
    )
    assert len({a, b, c}) == 3
    (tmp_path / "requirements.txt").write_text("attrs==23.2\n")
    assert (
        baseenv.env_key(tmp_path, ["pip", "install", "-r", "requirements.txt"], "/usr/bin/python3")
        != a
    )


def test_missing_command_is_an_error(tmp_path, repo):
    from falsifiable import gitx

    repo.write("a.py", "")
    repo.commit()
    try:
        baseenv.ensure(gitx.repo_paths(repo.root), tmp_path, "/usr/bin/python3", None, 5)
    except baseenv.BaseEnvError as e:
        assert "install_command" in str(e)
    else:
        raise AssertionError("expected BaseEnvError")
