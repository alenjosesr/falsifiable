from falsifiable import changes, config, deps


def _vc(repo, base, head):
    ch = changes.analyze(repo.root, base, head, config.Config())
    return deps.versions_changed(repo.root, base, head, ch)


LOCK = """version = 1
[[package]]
name = "urllib3"
version = "{v}"
{extra}"""


def test_versions_changed_lock_bump(repo):
    repo.write("uv.lock", LOCK.format(v="1.26.0", extra=""))
    base = repo.commit()
    repo.write("uv.lock", LOCK.format(v="2.0.0", extra=""))
    assert _vc(repo, base, repo.commit())


def test_added_package_is_not_a_version_change(repo):
    repo.write("uv.lock", LOCK.format(v="1.26.0", extra=""))
    base = repo.commit()
    repo.write(
        "uv.lock",
        LOCK.format(v="1.26.0", extra='[[package]]\nname = "rich"\nversion = "13"\n'),
    )
    assert not _vc(repo, base, repo.commit())


def test_requirements_specifier_change(repo):
    repo.write("requirements.txt", "requests>=2.0\nrich==13.0  # ui\n")
    base = repo.commit()
    repo.write("requirements.txt", "requests>=2.0\nrich==14.0\n")
    assert _vc(repo, base, repo.commit())


def test_requirements_addition_only(repo):
    repo.write("requirements.txt", "requests>=2.0\n")
    base = repo.commit()
    repo.write("requirements.txt", "requests>=2.0\nrich==14.0\n")
    assert not _vc(repo, base, repo.commit())


def test_pyproject_specifier_change(repo):
    repo.write("pyproject.toml", '[project]\nname = "p"\ndependencies = ["Click>=7"]\n')
    base = repo.commit()
    repo.write("pyproject.toml", '[project]\nname = "p"\ndependencies = ["click>=8"]\n')
    assert _vc(repo, base, repo.commit())


def test_specifier_change_with_unchanged_lock_is_not_a_change(repo):
    repo.write("pyproject.toml", '[project]\nname = "p"\ndependencies = ["click>=7"]\n')
    repo.write("uv.lock", LOCK.format(v="1.26.0", extra=""))
    base = repo.commit()
    repo.write("pyproject.toml", '[project]\nname = "p"\ndependencies = ["click>=7.1"]\n')
    assert not _vc(repo, base, repo.commit())


def test_no_dependency_files(repo):
    repo.write("a.py", "x = 1\n")
    base = repo.commit()
    repo.write("a.py", "x = 2\n")
    assert not _vc(repo, base, repo.commit())
