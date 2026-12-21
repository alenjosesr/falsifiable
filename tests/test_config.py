from falsifiable import config


def test_config_defaults_match_section_10(tmp_path):
    c = config.load(tmp_path, tmp_path)
    assert c.mode == "nudge"
    assert c.runner == "auto"
    assert c.timeout_seconds == 120
    assert c.cache_max_gb == 5
    assert c.snapshot_max_file_mb == 50
    assert c.nudge_on_no_tests is False
    assert c.check_lock == "worktree"
    assert c.overlay == [] and c.test_patterns == [] and c.extra_test_patterns == []
    assert c.python == c.test_command == c.build_command == c.install_command == ""
    assert c.base_python == ""


def test_root_pyproject_is_read(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.falsifiable]\nmode = "report"\n')
    assert config.load(tmp_path, tmp_path).mode == "report"


def test_package_config_overrides_root(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.falsifiable]\nmode = "report"\ntimeout_seconds = 60\n'
    )
    pkg = tmp_path / "libs" / "core"
    pkg.mkdir(parents=True)
    (pkg / "pyproject.toml").write_text("[tool.falsifiable]\ntimeout_seconds = 30\n")
    c = config.load(pkg, tmp_path)
    assert c.mode == "report"
    assert c.timeout_seconds == 30


def test_falsifiable_toml(tmp_path):
    (tmp_path / "falsifiable.toml").write_text('overlay = [".env"]\n')
    assert config.load(tmp_path, tmp_path).overlay == [".env"]


def test_unknown_and_bad_values_ignored(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.falsifiable]\nmode = "loud"\nnope = 1\ntimeout_seconds = "x"\n'
    )
    c = config.load(tmp_path, tmp_path)
    assert c.mode == "nudge"
    assert c.timeout_seconds == 120
    assert c.warnings


def test_broken_toml_gives_defaults_with_warning(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.falsifiable\n")
    c = config.load(tmp_path, tmp_path)
    assert c.mode == "nudge"
    assert c.warnings


def test_float_and_int_numbers_accepted(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.falsifiable]\ntimeout_seconds = 60.5\ncache_max_gb = 2\n"
    )
    c = config.load(tmp_path, tmp_path)
    assert c.timeout_seconds == 60.5
    assert c.cache_max_gb == 2


def test_load_at_commit_ignores_untracked_and_ignored_files(repo):
    from falsifiable import config

    repo.write("pyproject.toml", "[tool.falsifiable]\ntimeout_seconds = 30\n")
    repo.write(".gitignore", "falsifiable.toml\n")
    head = repo.commit()
    repo.write("falsifiable.toml", "timeout_seconds = 1\npython = '/bin/true'\n")
    assert config.load(repo.root, repo.root).python == "/bin/true"
    at = config.load(repo.root, repo.root, commit=head)
    assert (at.timeout_seconds, at.python) == (30.0, "")
