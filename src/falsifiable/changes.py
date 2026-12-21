"""What a change touched: tests, source, dependencies, runner config, or inert files.

Implements the classification of section 6.2, the test patterns of 6.3 and the
package grouping of 6.3.1. Files that hold several kinds of setting
(``pyproject.toml``, ``setup.cfg``, ``tox.ini``, ``package.json``) are compared
section by section between base and head.
"""

from __future__ import annotations

import configparser
import fnmatch
import json
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from falsifiable import gitx
from falsifiable.config import Config, _toml

PYTEST_TESTS = ["test_*.py", "*_test.py", "tests/**/*.py", "conftest.py"]
JS_TESTS = [
    "*.test.ts", "*.test.tsx", "*.test.js", "*.test.jsx", "*.test.mts", "*.test.cts",
    "*.spec.ts", "*.spec.tsx", "*.spec.js", "*.spec.jsx", "*.spec.mts", "*.spec.cts",
    "__tests__/**", "*.snap", "__snapshots__/**",
]  # fmt: skip
# Test files of other runners, for junit_command projects (Go, Java, Kotlin, C#, Ruby, Elixir).
OTHER_TESTS = [
    "*_test.go", "*Test.java", "*Tests.java", "*Test.kt", "*Tests.kt", "*Test.cs", "*Tests.cs",
    "*_spec.rb", "*_test.rb", "*_test.exs",
]  # fmt: skip
TEST_DIRS = {"tests", "test", "__tests__", "testdata", "fixtures", "__snapshots__", "spec"}
PY_MODULE = ["test_*.py", "*_test.py"]
JS_MODULE = re.compile(r"\.(test|spec)\.(ts|tsx|js|jsx|mts|cts)$")

DEPS_FILES = [
    "requirements*.txt", "requirements/*.txt", "constraints*.txt", "Pipfile", "Pipfile.lock",
    "uv.lock", "poetry.lock", "pdm.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
]  # fmt: skip
LOCK_FILES = {"uv.lock", "poetry.lock", "pdm.lock", "Pipfile.lock", "package-lock.json",
              "pnpm-lock.yaml", "yarn.lock"}  # fmt: skip
RUNNER_FILES = [
    "pytest.ini", ".coveragerc", ".github/workflows/*", "vitest.config.*", "jest.config.*",
    "vitest.workspace.*", "noxfile.py", ".gitlab-ci.yml", ".circleci/*",
]  # fmt: skip
INERT = [
    "*.md", "*.rst", "docs/**", "LICENSE*", "COPYING*", "NOTICE*", "AUTHORS*", "CHANGELOG*",
    ".gitignore", ".gitattributes", ".editorconfig", ".pre-commit-config.yaml",
    "*.png", "*.jpg", "*.jpeg", "*.gif", "*.svg", "*.webp", "*.ico",
]  # fmt: skip
MIXED = {"pyproject.toml", "setup.cfg", "tox.ini", "package.json"}


@dataclass
class ChangedFile:
    path: str
    status: str  # A, M, D or R
    old_path: str | None
    kind: str  # test, source, deps, runner or inert
    package: str = ""


@dataclass
class Package:
    path: str
    runner: str  # pytest, js or none
    tests: list = field(default_factory=list)
    source: list = field(default_factory=list)
    deps: list = field(default_factory=list)

    @property
    def run_set(self) -> list:
        """Touched test files that are test modules and exist on head (6.7)."""
        out = []
        for f in self.tests:
            if f.status == "D":
                continue
            name = PurePosixPath(f.path).name
            if self.runner == "pytest" and any(fnmatch.fnmatch(name, p) for p in PY_MODULE):
                out.append(f.path)
            elif self.runner == "js" and JS_MODULE.search(name):
                out.append(f.path)
        return out


@dataclass
class Change:
    base: str
    head: str
    files: list
    packages: dict
    deps_as_source: bool = False

    @property
    def source_changed(self) -> bool:
        kinds = {"source", "deps"} if self.deps_as_source else {"source"}
        return any(f.kind in kinds for f in self.files)

    @property
    def tests_changed(self) -> bool:
        return any(f.kind == "test" for f in self.files)

    def of_kind(self, *kinds: str) -> list:
        return [f for f in self.files if f.kind in kinds]


def match(path: str, patterns: list) -> bool:
    """Match a repository path against glob patterns, on the name or the whole path."""
    p = PurePosixPath(path)
    for pat in patterns:
        if "/" not in pat.rstrip("*").rstrip("/"):
            if fnmatch.fnmatch(p.name, pat):
                return True
            if pat.endswith("/**") and pat[:-3] in p.parts[:-1]:
                return True
        if fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(path, "*/" + pat):
            return True
    return False


def is_test(path: str, cfg: Config) -> bool:
    if cfg.test_patterns:
        return match(path, cfg.test_patterns)
    if match(path, PYTEST_TESTS + JS_TESTS + OTHER_TESTS + cfg.extra_test_patterns):
        return True
    return any(part in TEST_DIRS for part in PurePosixPath(path).parts[:-1])


def show(root: Path, commit: str, path: str) -> str | None:
    """A file's text at a commit, or None when it isn't there."""
    try:
        return gitx.git(["show", f"{commit}:{path}"], root)
    except gitx.GitError:
        return None


# --- mixed files, compared part by part ---------------------------------------

PYPROJECT_PARTS = [
    (("project", "dependencies"), "deps"),
    (("project", "optional-dependencies"), "deps"),
    (("dependency-groups",), "deps"),
    (("tool", "poetry", "dependencies"), "deps"),
    (("tool", "poetry", "dev-dependencies"), "deps"),
    (("tool", "poetry", "group"), "deps"),
    (("tool", "uv"), "deps"),
    (("tool", "pytest"), "runner"),
    (("tool", "coverage"), "runner"),
    (("tool", "falsifiable"), "runner"),
    (("tool", "ruff"), "inert"),
    (("tool", "black"), "inert"),
    (("tool", "isort"), "inert"),
    (("tool", "mypy"), "inert"),
    (("tool", "pyright"), "inert"),
    (("tool", "codespell"), "inert"),
]
PACKAGE_JSON_PARTS = [
    (("dependencies",), "deps"),
    (("devDependencies",), "deps"),
    (("peerDependencies",), "deps"),
    (("optionalDependencies",), "deps"),
    (("jest",), "runner"),
    (("vitest",), "runner"),
    (("scripts", "test"), "runner"),
    (("falsifiable",), "runner"),
]
INI_SECTIONS = {
    "tool:pytest": "runner",
    "pytest": "runner",
    "tox": "runner",
    "flake8": "inert",
    "isort": "inert",
    "pycodestyle": "inert",
}


def _pop(d: dict, path: tuple):
    cur = d
    for key in path[:-1]:
        cur = cur.get(key) if isinstance(cur, dict) else None
        if cur is None:
            return None
    return cur.pop(path[-1], None) if isinstance(cur, dict) else None


def _dict_parts(base: dict, head: dict, parts: list) -> set:
    found = set()
    for path, kind in parts:
        if _pop(base, path) != _pop(head, path):
            found.add(kind)
    if base != head:
        found.add("source")
    return found


def _ini(text: str) -> dict:
    cp = configparser.ConfigParser(interpolation=None)
    cp.read_string(text)
    return {s: dict(cp[s]) for s in cp.sections()}


def _ini_parts(base: dict, head: dict) -> set:
    found = set()
    for name in set(base) | set(head):
        if base.get(name) == head.get(name):
            continue
        if name in INI_SECTIONS:
            found.add(INI_SECTIONS[name])
        elif name.startswith(("coverage:", "testenv")):
            found.add("runner")
        elif name.startswith("mypy"):
            found.add("inert")
        elif name == "options":
            b, h = dict(base.get(name, {})), dict(head.get(name, {}))
            for key in ("install_requires", "extras_require", "tests_require"):
                if b.pop(key, None) != h.pop(key, None):
                    found.add("deps")
            if b != h:
                found.add("source")
        else:
            found.add("source")
    return found


def mixed_kind(name: str, base_text: str | None, head_text: str | None) -> str:
    """Kind of a change to a mixed file; the strongest part wins (source > deps > runner)."""
    try:
        if name == "pyproject.toml":
            parts = _dict_parts(
                _toml.loads(base_text or ""), _toml.loads(head_text or ""), PYPROJECT_PARTS
            )
        elif name == "package.json":
            parts = _dict_parts(
                json.loads(base_text or "{}"), json.loads(head_text or "{}"), PACKAGE_JSON_PARTS
            )
        else:
            parts = _ini_parts(_ini(base_text or ""), _ini(head_text or ""))
    except (ValueError, configparser.Error, AttributeError, TypeError):
        return "source"
    for kind in ("source", "deps", "runner"):
        if kind in parts:
            return kind
    return "inert"


def classify(root: Path, base: str, head: str, path: str, old: str | None, cfg: Config) -> str:
    name = PurePosixPath(path).name
    if is_test(path, cfg):
        return "test"
    if name in MIXED:
        return mixed_kind(name, show(root, base, old or path), show(root, head, path))
    if match(path, DEPS_FILES):
        return "deps"
    if match(path, RUNNER_FILES):
        return "runner"
    if match(path, INERT):
        return "inert"
    return "source"


# --- packages ------------------------------------------------------------------


def _js_runner(text: str | None) -> bool:
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
    script = str(data.get("scripts", {}).get("test", ""))
    return any(r in deps or r in script for r in ("vitest", "jest"))


def find_packages(root: Path, head: str) -> dict:
    """Package folders in head: ``{folder: runner}`` for each pyproject or runner package.json."""
    out = {}
    for line in gitx.git(["ls-tree", "-r", "--name-only", head], root).splitlines():
        p = PurePosixPath(line)
        folder = "" if str(p.parent) == "." else str(p.parent)
        if any(part in TEST_DIRS for part in p.parts[:-1]):
            continue  # fixture projects inside test folders are not packages
        if p.name == "pyproject.toml":
            out[folder] = "pytest"
        elif p.name == "package.json" and folder not in out and _js_runner(show(root, head, line)):
            out[folder] = "js"
    return out


def package_of(path: str, packages: dict) -> str:
    parent = PurePosixPath(path).parent
    while str(parent) not in (".", ""):
        if str(parent) in packages:
            return str(parent)
        parent = parent.parent
    return ""


def analyze(root: Path, base: str, head: str, cfg: Config, deps_as_source: bool = False) -> Change:
    """Classify every file that differs between ``base`` and ``head`` (two commits)."""
    raw = gitx.git(
        ["diff", "--name-status", "-z", "--no-renames", "--no-ext-diff", base, head], root
    )
    files = []
    parts = raw.split("\0")
    i = 0
    while i < len(parts) - 1:
        status = parts[i][:1]
        path, old = parts[i + 1], None
        i += 2
        if status in ("R", "C"):
            old, path = path, parts[i]
            i += 1
        files.append(ChangedFile(path, "M" if status == "T" else status, old, ""))
    pkgs_found = find_packages(root, head)
    packages: dict = {}
    for f in files:
        f.kind = classify(root, base, head, f.path, f.old_path, cfg)
        f.package = package_of(f.path, pkgs_found)
        if f.kind in ("inert", "runner"):
            continue
        if f.package not in packages:
            runner = pkgs_found.get(f.package)
            packages[f.package] = Package(f.package, runner or "")
        pkg = packages[f.package]
        {"test": pkg.tests, "source": pkg.source, "deps": pkg.deps}[f.kind].append(
            f if f.kind == "test" else f.path
        )
    for pkg in packages.values():
        if not pkg.runner:
            exts = {PurePosixPath(t.path).suffix for t in pkg.tests} | {
                PurePosixPath(s).suffix for s in pkg.source
            }
            js = exts & {".ts", ".tsx", ".js", ".jsx", ".mts", ".cts"}
            pkg.runner = "js" if js and ".py" not in exts else "pytest"
    return Change(base, head, files, packages, deps_as_source)


# --- lines and names the change adds --------------------------------------------

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def added_lines(root: Path, base: str, head: str, path: str) -> dict:
    """``{head line number: text}`` for every line the change adds to ``path``."""
    out: dict = {}
    diff = gitx.git(
        ["diff", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", base, head, "--", path],
        root,
    )
    line = 0
    for row in diff.splitlines():
        m = HUNK.match(row)
        if m:
            line = int(m.group(1))
            continue
        if row.startswith("+") and not row.startswith("+++"):
            out[line] = row[1:]
            line += 1
    return out


PY_DEF = re.compile(r"^\s{0,8}(?:async\s+)?def\s+(\w+)\s*\(([^)]*)")
PY_CLASS = re.compile(r"^\s{0,8}class\s+(\w+)")
PY_ASSIGN = re.compile(r"^\s{0,4}(\w+)\s*(?::[^=]+)?=(?!=)")
PY_IMPORT = re.compile(r"^\s*from\s+\S+\s+import\s+\(?([^)#]+)")
QUOTED = re.compile(r"[\"'](\w+)[\"']")
JS_EXPORT = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|const|let|var|class)\s+(\w+)"
)
JS_EXPORT_LIST = re.compile(r"^\s*export\s*\{([^}]*)\}")
SOURCE_ROOTS = ("src/", "lib/")


def _params(text: str) -> set:
    out = set()
    for part in text.split(","):
        name = part.split("=")[0].split(":")[0].strip().lstrip("*")
        if name.isidentifier() and name not in ("self", "cls"):
            out.add(name)
    return out


def _module_names(path: str, package: str) -> set:
    rel = path[len(package) + 1 :] if package and path.startswith(package + "/") else path
    for prefix in SOURCE_ROOTS:
        if rel.startswith(prefix):
            rel = rel[len(prefix) :]
    p = PurePosixPath(rel).with_suffix("")
    parts = [x for x in p.parts if x != "__init__"]
    return {parts[-1], ".".join(parts)} if parts else set()


def _defined(text: str) -> set:
    """Names a file already defines, so an edited ``def`` line doesn't count as new."""
    out = set()
    for line in text.splitlines():
        for rx in (PY_CLASS, PY_ASSIGN, JS_EXPORT, PY_DEF):
            m = rx.match(line)
            if m:
                out.add(m.group(1))
    return out


def names_added(root: Path, base: str, head: str, change: Change) -> set:
    """Names the change adds (6.6): definitions, parameters, re-exports, new modules."""
    names: set = set()
    for f in change.files:
        if f.kind != "source" or f.status == "D":
            continue
        if f.status == "A":
            names |= _module_names(f.path, f.package)
        existing = _defined(show(root, base, f.old_path or f.path) or "")
        for text in added_lines(root, base, head, f.path).values():
            for rx in (PY_CLASS, PY_ASSIGN, JS_EXPORT, PY_DEF):
                m = rx.match(text)
                if m and m.group(1) not in existing:
                    names.add(m.group(1))
            m = PY_DEF.match(text)
            if m:
                names |= _params(m.group(2))
            for rx in (PY_IMPORT, JS_EXPORT_LIST):
                m = rx.match(text)
                if m:
                    for item in m.group(1).split(","):
                        item = item.strip().split(" as ")[-1].strip()
                        if item.isidentifier():
                            names.add(item)
            if "__all__" in text or text.strip().startswith(("'", '"')):
                names |= set(QUOTED.findall(text))
    names.discard("__all__")
    return names
