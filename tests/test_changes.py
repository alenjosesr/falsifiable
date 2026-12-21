from falsifiable import changes, config


def _analyze(repo, base, head, **kw):
    return changes.analyze(repo.root, base, head, config.Config(), **kw)


def _kinds(ch):
    return {f.path: f.kind for f in ch.files}


def test_classifies_tests_source_inert(repo):
    repo.write("pkg/mod.py", "x = 1\n")
    repo.write("tests/test_mod.py", "def test_x(): pass\n")
    repo.write("README.md", "hi\n")
    base = repo.commit()
    repo.write("pkg/mod.py", "x = 2\n")
    repo.write("tests/test_mod.py", "def test_x(): assert 1\n")
    repo.write("README.md", "hello\n")
    repo.write("docs/guide.rst", "g\n")
    repo.write("pkg/templates/page.html", "<p>\n")
    head = repo.commit()
    ch = _analyze(repo, base, head)
    assert _kinds(ch) == {
        "pkg/mod.py": "source",
        "tests/test_mod.py": "test",
        "README.md": "inert",
        "docs/guide.rst": "inert",
        "pkg/templates/page.html": "source",
    }
    assert ch.source_changed


def test_docs_only_has_no_source(repo):
    repo.write("README.md", "a\n")
    base = repo.commit()
    repo.write("README.md", "b\n")
    ch = _analyze(repo, base, repo.commit())
    assert not ch.source_changed
    assert not ch.tests_changed


def test_deleted_test_file_is_touched(repo):
    repo.write("tests/test_a.py", "def test_a(): pass\n")
    base = repo.commit()
    repo.rm("tests/test_a.py")
    ch = _analyze(repo, base, repo.commit())
    (f,) = ch.files
    assert (f.kind, f.status) == ("test", "D")
    assert ch.packages[""].run_set == []


def test_tests_data_folder_and_snapshots_are_tests(repo):
    repo.write("a.py", "")
    base = repo.commit()
    repo.write("tests/data/case.json", "{}\n")
    repo.write("tests/__snapshots__/test_a.ambr", "x\n")
    repo.write("conftest.py", "\n")
    k = _kinds(_analyze(repo, base, repo.commit()))
    assert set(k.values()) == {"test"}


def test_pyproject_dependency_only_change_is_deps(repo):
    repo.write("pyproject.toml", '[project]\nname = "p"\ndependencies = ["a==1"]\n')
    base = repo.commit()
    repo.write("pyproject.toml", '[project]\nname = "p"\ndependencies = ["a==2"]\n')
    ch = _analyze(repo, base, repo.commit())
    assert _kinds(ch) == {"pyproject.toml": "deps"}
    assert not ch.source_changed
    assert _analyze(repo, base, ch.head, deps_as_source=True).source_changed


def test_pyproject_pytest_table_change_is_runner(repo):
    repo.write("pyproject.toml", '[project]\nname = "p"\n[tool.pytest.ini_options]\naddopts = ""\n')
    base = repo.commit()
    repo.write(
        "pyproject.toml", '[project]\nname = "p"\n[tool.pytest.ini_options]\naddopts = "-k x"\n'
    )
    assert _kinds(_analyze(repo, base, repo.commit())) == {"pyproject.toml": "runner"}


def test_pyproject_other_change_is_source(repo):
    repo.write("pyproject.toml", '[project]\nname = "p"\n[project.scripts]\na = "m:f"\n')
    base = repo.commit()
    repo.write("pyproject.toml", '[project]\nname = "p"\n[project.scripts]\na = "m:g"\n')
    assert _kinds(_analyze(repo, base, repo.commit())) == {"pyproject.toml": "source"}


def test_workflow_is_runner_and_requirements_is_deps(repo):
    repo.write("a.py", "")
    base = repo.commit()
    repo.write(".github/workflows/ci.yml", "on: push\n")
    repo.write("requirements-dev.txt", "pytest==8\n")
    k = _kinds(_analyze(repo, base, repo.commit()))
    assert k == {".github/workflows/ci.yml": "runner", "requirements-dev.txt": "deps"}


def test_monorepo_packages(repo):
    repo.write("libs/core/pyproject.toml", '[project]\nname = "core"\n')
    repo.write("libs/core/src/core/calc.py", "x = 1\n")
    repo.write("apps/api/pyproject.toml", '[project]\nname = "api"\n')
    repo.write("apps/api/tests/test_api.py", "def test_a(): pass\n")
    repo.write("web/package.json", '{"devDependencies": {"vitest": "1"}}\n')
    repo.write("web/src/a.test.ts", "test('a', () => {})\n")
    base = repo.commit()
    repo.write("libs/core/src/core/calc.py", "x = 2\n")
    repo.write("apps/api/tests/test_api.py", "def test_a(): assert 1\n")
    repo.write("web/src/a.test.ts", "test('a', () => { expect(1) })\n")
    ch = _analyze(repo, base, repo.commit())
    assert set(ch.packages) == {"libs/core", "apps/api", "web"}
    assert ch.packages["libs/core"].source == ["libs/core/src/core/calc.py"]
    assert ch.packages["apps/api"].run_set == ["apps/api/tests/test_api.py"]
    assert ch.packages["apps/api"].runner == "pytest"
    assert ch.packages["web"].runner == "js"


def test_custom_test_patterns(repo):
    repo.write("a.py", "")
    base = repo.commit()
    repo.write("checks/verify_a.py", "def test_a(): pass\n")
    cfg = config.Config(extra_test_patterns=["checks/verify_*.py"])
    ch = changes.analyze(repo.root, base, repo.commit(), cfg)
    assert ch.files[0].kind == "test"


def test_added_lines(repo):
    repo.write("m.py", "a = 1\nb = 2\n")
    base = repo.commit()
    repo.write("m.py", "a = 1\nc = 3\nb = 2\n")
    head = repo.commit()
    assert changes.added_lines(repo.root, base, head, "m.py") == {2: "c = 3"}


def test_names_added_def_class_export_param(repo):
    repo.write("pkg/parse.py", "def parse(s):\n    return s\n")
    repo.write("web/a.ts", "export const x = 1\n")
    base = repo.commit()
    repo.write(
        "pkg/parse.py",
        "def parse(s, strict=False):\n    return s\n\n"
        "def parse_empty():\n    return []\n\nclass Parser:\n    LIMIT = 3\n",
    )
    repo.write("pkg/__init__.py", "from .parse import parse_empty as pe\n__all__ = ['pe']\n")
    repo.write("pkg/newmod.py", "y = 1\n")
    repo.write("web/a.ts", "export const x = 1\nexport function total() {}\nexport { a, b as c }\n")
    head = repo.commit()
    ch = _analyze(repo, base, head)
    names = changes.names_added(repo.root, base, head, ch)
    for n in [
        "parse_empty",
        "Parser",
        "LIMIT",
        "strict",
        "pe",
        "newmod",
        "pkg.newmod",
        "total",
        "c",
    ]:
        assert n in names, n
    assert "parse" not in names


def test_pytest_and_linter_tables_in_pyproject(repo):
    from falsifiable import changes, config

    repo.write(
        "pyproject.toml",
        "[tool.pytest.ini_options]\naddopts = '-q'\n[tool.ruff]\nline-length = 90\n",
    )
    base = repo.commit()
    repo.write(
        "pyproject.toml",
        "[tool.pytest.ini_options]\naddopts = '-x'\n[tool.ruff]\nline-length = 100\n",
    )
    head = repo.commit()
    ch = changes.analyze(repo.root, base, head, config.Config())
    assert [f.kind for f in ch.files] == ["runner"]


def test_other_languages_test_files_are_tests():
    cfg = config.Config()
    for path in [
        "calc/calc_test.go", "src/test/java/CalcTest.java", "spec/calc_spec.rb",
        "lib/calc_spec.rb", "Calc.Tests/CalcTests.cs", "test/calc_test.exs",
    ]:  # fmt: skip
        assert changes.is_test(path, cfg), path
    assert not changes.is_test("calc/calc.go", cfg)


def test_added_lines_ignore_an_external_diff_tool(repo):
    import subprocess

    repo.write("tests/test_a.py", "def test_a():\n    assert 1\n")
    base = repo.commit()
    repo.write("tests/test_a.py", "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n")
    head = repo.commit()
    subprocess.run(["git", "-C", str(repo.root), "config", "diff.external", "true"], check=True)
    subprocess.run(
        ["git", "-C", str(repo.root), "config", "diff.python.textconv", "true"], check=True
    )
    assert changes.added_lines(repo.root, base, head, "tests/test_a.py")
