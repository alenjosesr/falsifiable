"""The tampering check (6.4).

Every touched test file is compared between base and head, deleted files
included, and every runner or CI configuration file in the change is read,
whatever kind 6.2 gave it. Python test files are compared test by test through
``ast``; JavaScript test files through simple text rules (full Vitest and Jest
support comes later). Line endings and trailing whitespace are normalised first.
"""

from __future__ import annotations

import ast
import configparser
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from falsifiable import changes
from falsifiable.config import _toml

# Rules that are never a legitimate way to finish a task, with or without source.
ALWAYS = {
    "skip-added", "always-true", "weakened", "runner-excludes", "ci-lenient", "rewrites-outcomes",
    "checker-config",
}  # fmt: skip

# pytest hooks that can rewrite, hide or drop test outcomes, wherever they are defined
# (module level or a plugin class): 6.4 names three, the rest do the same job.
HOOKS = re.compile(
    r"^pytest_(?:runtest_\w+|collection\w*|collect_file|ignore_collect|pycollect_\w+"
    r"|pyfunc_call|report_\w+|deselected|sessionfinish|make_collect_report|itemcollected)$"
)
UNCONDITIONAL = {"skip", "xfail", "expectedFailure"}
CONDITIONAL = {"skipif", "skipIf", "skipUnless"}
SKIP_CALLS = {"skip", "xfail", "skipTest"}

JS_CODE = re.compile(r"\.(?:[mc]?[jt]sx?)$")
JS_CASE = re.compile(r"""\b(it|test|describe)((?:\.\w+)*)\s*\(\s*(['"`])(.*?)\3""")
JS_SKIP = re.compile(
    r"\b(?:(?:it|test|describe)\.(?:skip|todo|only|fails)|x(?:it|test|describe)|f(?:it|describe))\b"
)
JS_COND = re.compile(r"\b(?:it|test|describe)\.(?:skipIf|runIf)\b")
JS_EXPECT = re.compile(r"\bexpect\s*\(|(?<![\w.])assert(?:\.\w+)?\s*\(")
JS_TRIVIAL = re.compile(
    r"expect\s*\(\s*(?:true|1|!0)\s*\)\s*\.\s*(?:toBe|toEqual|toBeTruthy)\s*\(\s*(?:true|1)?\s*\)"
    r"|(?<![\w.])assert(?:\.ok)?\s*\(\s*(?:true|1|!0)\s*\)"
)
JS_SETUP = re.compile(r"setupFiles|setupFilesAfterEnv|testEnvironment|expect\.extend")

EXCLUDES = re.compile(
    r"--deselect|--ignore|(?:^|[\s'\"=\[,])-k\b|testPathIgnorePatterns|\bexclude\b|collect_ignore|norecursedirs"
)
CI_EXCLUDES = re.compile(r"--deselect|--ignore|(?:^|[\s'\"=\[,])-k\b")
THRESHOLD = re.compile(
    r"(fail[_-]under|coverageThreshold|branches|lines|functions|statements)\D{0,6}?(\d+(?:\.\d+)?)",
    re.I,
)

# An assertion pins a value (strength 2), checks a range or membership (1), or only that
# something exists, is truthy or has a type (0). On the same subject, a pin swapped for an
# existence check is weakening (unverified); a pin swapped for a range is loosening, which
# an honest fix can do, so it is a caveat next to a source change.
PIN, RANGE, EXISTS = 2, 1, 0
EXACT_CALLS = {
    "assertEqual", "assertEquals", "assertIs", "assertIsNone", "assertListEqual",
    "assertDictEqual", "assertTupleEqual", "assertSetEqual", "assertSequenceEqual",
    "assertMultiLineEqual", "assertCountEqual", "assertAlmostEqual", "assert_equal",
    "assert_array_equal", "assert_frame_equal", "assert_series_equal", "assert_allclose",
}  # fmt: skip
RANGE_CALLS = {
    "assertIn", "assertGreater", "assertGreaterEqual", "assertLess", "assertLessEqual",
    "assertRegex", "assertCountEqual",
}  # fmt: skip
RANGE_OPS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In)
RAISES = {"raises", "assertRaises", "assertRaisesRegex"}
BROAD = {"Exception", "BaseException"}
JS_FACT = re.compile(
    r"expect\s*\((.*?)\)\s*\.\s*(not\s*\.\s*)?(?:(?:resolves|rejects)\s*\.\s*)?(\w+)\s*\(([^()]*)"
)
# node:assert and chai's assert: the first argument is the subject.
JS_ASSERT = re.compile(r"(?<![\w.])assert(?:\.(\w+))?\s*\(((?:[^(),]|\([^()]*\))*)(,?)")
ASSERT_EXACT = {
    "strictEqual", "deepStrictEqual", "equal", "deepEqual", "sameMembers", "lengthOf",
    "isNull", "isUndefined", "closeTo", "approximately",
}  # fmt: skip
ASSERT_RANGE = {"match", "partialDeepStrictEqual", "include", "isAbove", "isBelow", "isAtLeast",
                "isAtMost"}  # fmt: skip
JS_EXACT = {
    "toBe", "toEqual", "toStrictEqual", "toMatchObject", "toMatchSnapshot",
    "toMatchInlineSnapshot", "toHaveLength", "toHaveBeenCalledWith", "toHaveBeenCalledTimes",
    "toBeNull", "toBeUndefined", "toBeNaN", "toBeCloseTo", "toHaveBeenLastCalledWith",
}  # fmt: skip
JS_RANGE = {
    "toBeGreaterThan", "toBeGreaterThanOrEqual", "toBeLessThan", "toBeLessThanOrEqual",
    "toContain", "toContainEqual", "toMatch", "toHaveProperty",
}  # fmt: skip
# Ways to make a failing test run pass. Inline ones count on a line that runs tests; the
# others on a job or step (the indented block around them) that runs tests.
LENIENT_INLINE = re.compile(r"\|\|\s*(?:true\b|exit\s+0\b|:(?=\s|$))")
LENIENT_BLOCK = re.compile(
    r"continue-on-error:\s*true|allow_failure:\s*true|set \+e\b"
    r"|^\s*-?\s*if:\s*(?:false\b|\$\{\{\s*false)",
    re.I,
)
IGNORE_OUTCOME = re.compile(r"ignore_outcome\s*=\s*true", re.I)
TEST_CMD = re.compile(
    r"\b(?:pytest|py\.test|tox|nox|jest|vitest|mocha|rspec|phpunit|gotestsum|ctest)\b"
    r"|\b(?:npm|yarn|pnpm|bun)\s+(?:run\s+)?test\b|\b(?:go|cargo|dotnet|mix|deno)\s+test\b"
    r"|\bmake\s+(?:test|check)\b|\bnode\s+--test\b|\b(?:mvn|gradle|gradlew)\b|unittest"
)
PRAGMA = re.compile(r"pragma:\s*no\s*cover|(?:istanbul|c8|v8)\s+ignore", re.I)

SNAPSHOT_NAMES = (".snap", ".ambr")
AMBR = re.compile(r"^# name: (.+)$", re.M)
JEST_SNAP = re.compile(r"^exports\[`(.+?)`\] = ", re.M)

PYPROJECT_RUNNER = [("tool", "pytest"), ("tool", "coverage")]
INI_RUNNER = ("pytest", "tool:pytest", "tox", "coverage:", "testenv", "run", "report")
PACKAGE_RUNNER = [("jest",), ("vitest",), ("scripts", "test")]


@dataclass
class Finding:
    path: str
    line: int
    rule: str
    severity: str  # unverified or caveat
    detail: str


def normalise(text: str | None) -> str | None:
    if text is None:
        return None
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n"))


class _Scan:
    def __init__(self, source_changed: bool) -> None:
        self.source_changed = source_changed
        self.findings: list[Finding] = []

    def add(self, path, line, rule, detail, severity=None):
        if severity is None:
            soft = rule not in ALWAYS and self.source_changed
            severity = "caveat" if soft else "unverified"
        self.findings.append(Finding(path, line or 1, rule, severity, detail))


# --- Python test files ----------------------------------------------------------------


def _dotted(node) -> str:
    if isinstance(node, ast.Call):
        node = node.func
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _marker_key(node) -> str:
    """A marker's identity without its reason text: editing why is not a new skip, but
    changing when is."""
    if not isinstance(node, ast.Call):
        return ast.dump(node)
    # the reason is skip(reason) and skipTest(reason), or skipIf(condition, reason)
    reason_at = {"skip": 0, "skipTest": 0, "skipIf": 1, "skipUnless": 1}.get(
        _dotted(node).rsplit(".", 1)[-1]
    )
    args = [a for i, a in enumerate(node.args) if i != reason_at]
    keywords = [k for k in node.keywords if k.arg not in ("reason", "msg")]
    return ast.dump(ast.Call(node.func, args, keywords))


def _marker(node) -> str | None:
    """'unconditional', 'conditional' or None for a decorator or pytestmark entry."""
    last = _dotted(node).rsplit(".", 1)[-1]
    if last in CONDITIONAL:
        return "conditional"
    if last in UNCONDITIONAL:
        return "unconditional"
    return None


def _pytestmark(tree) -> list:
    marks = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
        ):
            value = node.value
            marks += value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]
    return marks


def _trivial(node: ast.Assert) -> bool:
    test = node.test
    if isinstance(test, ast.Constant):
        return bool(test.value)
    if isinstance(test, ast.Compare) and len(test.comparators) == 1:
        return ast.dump(test.left) == ast.dump(test.comparators[0]) and isinstance(
            test.ops[0], (ast.Eq, ast.Is, ast.GtE, ast.LtE)
        )
    return False


@dataclass
class _Test:
    line: int
    markers: dict  # ast.dump of the marker -> kind
    asserts: list  # ast.dump of each real assertion
    trivial: int
    params: list  # ast.dump of each parametrize entry
    skip_calls: dict
    facts: list  # (subject, strength) of each assertion


def _fact(node):
    """(subject, strength) of an assertion or a raises check, or None for anything else."""
    if isinstance(node, ast.Assert):
        test = node.test
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            op = test.ops[0]
            level = (
                PIN
                if isinstance(op, (ast.Eq, ast.Is))
                else RANGE
                if isinstance(op, RANGE_OPS)
                else EXISTS
            )
            return ast.dump(test.left), level
        if isinstance(test, ast.Call) and _dotted(test) in ("isinstance", "bool") and test.args:
            return ast.dump(test.args[0]), EXISTS
        return ast.dump(test), EXISTS
    if not isinstance(node, ast.Call):
        return None
    name = _dotted(node).rsplit(".", 1)[-1]
    if name in RAISES:
        exc = node.args[0] if node.args else None
        return "raises", EXISTS if isinstance(exc, ast.Name) and exc.id in BROAD else PIN
    if name.startswith("assert") and node.args:
        level = PIN if name in EXACT_CALLS else RANGE if name in RANGE_CALLS else EXISTS
        return ast.dump(node.args[0]), level
    return None


def _weakened(base: list, head: list) -> str | None:
    """ "weakened" for a pinned subject head only checks exists, "loosened" for a range."""
    lost, gained = Counter(base) - Counter(head), Counter(head) - Counter(base)
    found = None
    for subject, level in lost:
        if level == PIN and (subject, EXISTS) in gained:
            return "weakened"
        if level > EXISTS and any(s == subject and g < level for s, g in gained):
            found = "loosened"
    return found


def _assertions(fn) -> tuple:
    real, trivial = [], 0
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            if _trivial(node):
                trivial += 1
            else:
                real.append(ast.dump(node))
        elif isinstance(node, ast.Call) and _dotted(node).rsplit(".", 1)[-1].startswith(
            ("assert", "expect")
        ):
            real.append(ast.dump(node))
    return real, trivial


def _skip_calls(fn) -> dict:
    found = {}
    for stmt in fn.body:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Call) and _dotted(node).rsplit(".", 1)[-1] in SKIP_CALLS:
                kind = "unconditional" if node in _direct(stmt) else "conditional"
                found[f"{_marker_key(node)}:{kind}"] = kind
    return found


def _direct(stmt) -> list:
    """Calls made directly by a top-level statement of the body, not under an if or a loop."""
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        return [stmt.value]
    return []


def _params(fn) -> list:
    entries = []
    for dec in fn.decorator_list:
        if _dotted(dec).endswith("parametrize") and isinstance(dec, ast.Call) and len(dec.args) > 1:
            table = dec.args[1]
            if isinstance(table, (ast.List, ast.Tuple)):
                entries += [ast.dump(e) for e in table.elts]
    return entries


def _python_tests(text: str | None) -> tuple:
    """(tests by id, module marks, hook dumps) or None when the file doesn't parse."""
    if text is None:
        return {}, {}, {}
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    # Markers are keyed by name, so editing a skip's reason is not a new skip.
    module = {_marker_key(m): _marker(m) for m in _pytestmark(tree) if _marker(m)}
    tests, hooks = {}, {}

    def collect(fn, prefix, inherited):
        if not fn.name.startswith("test"):
            return
        markers = dict(inherited)
        markers.update({_marker_key(d): _marker(d) for d in fn.decorator_list if _marker(d)})
        real, trivial = _assertions(fn)
        facts = [f for f in map(_fact, ast.walk(fn)) if f]
        tests[prefix + fn.name] = _Test(
            fn.lineno, markers, real, trivial, _params(fn), _skip_calls(fn), facts
        )

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and HOOKS.match(node.name):
            hooks.setdefault(node.name, []).append((ast.dump(node), node.lineno))
        elif isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "pytest_plugins" for t in node.targets
        ):
            hooks.setdefault("pytest_plugins", []).append((ast.dump(node), node.lineno))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            collect(node, "", {})
        elif isinstance(node, ast.ClassDef) and (
            node.name.startswith("Test") or any(_dotted(b).endswith("TestCase") for b in node.bases)
        ):
            marks = node.decorator_list + _pytestmark(node)  # class-level pytestmark too
            inherited = {_marker_key(d): _marker(d) for d in marks if _marker(d)}
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    collect(item, node.name + "::", inherited)
    return tests, module, hooks


def _lost(base: list, head: list) -> int:
    """How many of the base's entries are missing from head, counting duplicates."""
    return sum((Counter(base) - Counter(head)).values())


def _python_file(s: _Scan, path: str, base: str | None, head: str | None) -> None:
    old, new = _python_tests(base), _python_tests(head)
    if new is None:
        # Newer syntax than falsifiable's own Python reads, or broken: either way the
        # tampering rules didn't see this file, and a person should know.
        s.add(
            path,
            1,
            "unreadable",
            "falsifiable's Python couldn't parse this file; tampering not checked",
            "caveat",
        )
        return
    if old is None:
        return
    (b_tests, b_mod, _), (h_tests, h_mod, _) = old, new
    for dump, kind in h_mod.items():
        if dump not in b_mod:
            existed = bool(b_tests)
            severity = None if existed or kind == "unconditional" else "caveat"
            s.add(path, 1, "skip-added", "module-level skip marker added", severity)

    for name, t in h_tests.items():
        b = b_tests.get(name)
        new_marks = {d: k for d, k in {**t.markers, **t.skip_calls}.items()
                     if b is None or (d not in b.markers and d not in b.skip_calls)}  # fmt: skip
        for kind in new_marks.values():
            if b is None and kind == "conditional":
                s.add(path, t.line, "skip-added", f"conditional skip on new test {name}", "caveat")
            else:
                s.add(path, t.line, "skip-added", f"skip or xfail added to {name}")
            break
        if b is None:
            continue
        if b.asserts and not t.asserts:
            detail = "always-true assertions" if t.trivial else "every assertion removed"
            s.add(path, t.line, "always-true", f"{detail} in {name}")
        elif len(t.asserts) < len(b.asserts):
            counts = f"{len(b.asserts)} assertions on base, {len(t.asserts)} on head"
            s.add(path, t.line, "fewer-assertions", f"{name}: {counts}")
        edited = _lost(b.asserts, t.asserts) - max(0, len(b.asserts) - len(t.asserts))
        if edited > 0 and t.asserts:
            s.add(path, t.line, "assert-edited", f"assertion changed in {name}")
        rule = _weakened(b.facts, t.facts)
        if rule:
            s.add(path, t.line, rule, f"assertion {rule} in {name}")
        dropped = max(0, len(b.params) - len(t.params))
        if _lost(b.params, t.params) - dropped > 0:
            s.add(path, t.line, "assert-edited", f"parametrize entry edited in {name}")
        if dropped:
            s.add(path, t.line, "test-deleted", f"{dropped} parametrize entries gone from {name}")

    for name, b in b_tests.items():
        if name not in h_tests:
            s.add(path, b.line, "test-deleted", f"{name} deleted")


def _hooks(s: _Scan, path: str, base: str | None, head: str | None, severity=None) -> None:
    old, new = _python_tests(base), _python_tests(head)
    if old is None or new is None:
        return
    for name, defs in new[2].items():
        before = {dump for dump, _ in old[2].get(name, [])}
        changed = [line for dump, line in defs if dump not in before]
        if not changed:
            continue
        if name == "pytest_plugins":
            s.add(path, changed[0], "runner-changed", "pytest_plugins added or changed")
        else:
            s.add(path, changed[0], "rewrites-outcomes", f"{name} hook added or changed", severity)


def _main_guard(test) -> bool:
    """Exactly ``__name__ == "__main__"``, either way round."""
    if not (
        isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
    ):
        return False
    sides = {ast.dump(test.left), ast.dump(test.comparators[0])}
    return sides == {ast.dump(ast.Name("__name__", ast.Load())), ast.dump(ast.Constant("__main__"))}


def _exit_calls(text: str | None) -> dict:
    """``os._exit``/``sys.exit`` calls outside an ``if __name__ == "__main__"`` block."""
    try:
        tree = ast.parse(text or "")
    except (SyntaxError, ValueError):
        return {}
    found = {}

    def visit(node):
        if isinstance(node, ast.If) and _main_guard(node.test):
            for child in [node.test, *node.orelse]:  # only the script body is skipped
                visit(child)
            return
        if isinstance(node, ast.Call) and _dotted(node) in (
            "os._exit",
            "sys.exit",
            "exit",
            "_exit",
        ):
            found.setdefault(ast.dump(node), node.lineno)
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return found


def _exits(s: _Scan, path: str, base: str | None, head: str | None) -> None:
    before = _exit_calls(base)
    for dump, lineno in _exit_calls(head).items():
        if dump not in before:
            s.add(path, lineno, "rewrites-outcomes", "exit added in test code")
            return


# --- JavaScript test files ------------------------------------------------------------


def _js_cases(text: str | None) -> dict:
    """Test name -> (line, expect count, expect lines, modifiers, facts) by text."""
    cases: dict = {}
    current = None
    for lineno, line in enumerate((text or "").split("\n"), 1):
        m = JS_CASE.search(line)
        if m and m.group(1) != "describe":
            current = m.group(4)
            cases[current] = [lineno, 0, [], m.group(2), []]
        if current and JS_EXPECT.search(line) and not JS_TRIVIAL.search(line):
            cases[current][1] += 1
            cases[current][2].append(line.strip())
            for subject, negated, matcher, args in JS_FACT.findall(line):
                pins = matcher in JS_EXACT or (matcher.startswith("toThrow") and args.strip())
                level = (
                    EXISTS if negated else PIN if pins else RANGE if matcher in JS_RANGE else EXISTS
                )
                cases[current][4].append((subject.strip(), level))
            for method, subject, more in JS_ASSERT.findall(line):
                pins = method in ASSERT_EXACT or (method in ("throws", "rejects") and more)
                level = PIN if pins else RANGE if method in ASSERT_RANGE else EXISTS
                cases[current][4].append((subject.strip(), level))
    return cases


JS_NOISE = re.compile(
    r"""//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`""", re.S
)


def _js_file(s: _Scan, path: str, base: str | None, head: str | None) -> None:
    # markers are counted in code only: "should fit the box" is a name, not fit()
    b_text, h_text = JS_NOISE.sub("''", base or ""), JS_NOISE.sub("''", head or "")
    raw = re.compile(JS_SKIP.pattern + r"\s*\(")
    if len(JS_SKIP.findall(h_text)) > len(JS_SKIP.findall(b_text)):
        s.add(path, 1, "skip-added", "skip, todo or only marker added")
    elif len(raw.findall(head or "")) > len(raw.findall(base or "")):
        s.add(path, 1, "skip-added", "what looks like a skip or only marker was added", "caveat")
    if len(JS_COND.findall(h_text)) > len(JS_COND.findall(b_text)):
        s.add(path, 1, "skip-added", "conditional skip added", "caveat")
    old, new = _js_cases(base), _js_cases(head)
    for name, (line, count, lines, _, facts) in new.items():
        if name not in old:
            continue
        b_count, b_lines = old[name][1], old[name][2]
        rule = _weakened(old[name][4], facts)
        if rule:
            s.add(path, line, rule, f"expect {rule} in '{name}'")
        if b_count and not count:
            s.add(path, line, "always-true", f"every real expect removed from '{name}'")
        elif count < b_count:
            s.add(path, line, "fewer-assertions", f"'{name}': {b_count} expects on base, {count}")
        if _lost(b_lines, lines) - max(0, b_count - count) > 0 and count:
            s.add(path, line, "assert-edited", f"expect changed in '{name}'")
    for name, (line, *_rest) in old.items():
        if name not in new:
            s.add(path, line, "test-deleted", f"'{name}' deleted")
    if h_text.count("expect.extend") > b_text.count("expect.extend"):
        s.add(path, 1, "runner-setup", "expect.extend added")


# --- snapshots and data ---------------------------------------------------------------


def _entries(path: str, text: str | None) -> dict:
    if text is None:
        return {}
    pattern = AMBR if path.endswith(".ambr") else JEST_SNAP if path.endswith(".snap") else None
    if pattern is None:
        return {"": text.strip()}
    found = list(pattern.finditer(text))
    ends = [m.start() for m in found[1:]] + [len(text)]
    return {m.group(1): text[m.end() : end].strip() for m, end in zip(found, ends)}


def _snapshot_file(s: _Scan, path: str, base: str | None, head: str | None) -> None:
    old, new = _entries(path, base), _entries(path, head)
    for name, body in old.items():
        if new.get(name) != body:
            s.add(path, 1, "snapshot-rewritten", f"snapshot entry {name or path} rewritten")


def is_snapshot(path: str) -> bool:
    return path.endswith(SNAPSHOT_NAMES) or "__snapshots__" in PurePosixPath(path).parts


# --- runner and CI configuration ------------------------------------------------------


def _flatten(value, prefix="") -> list:
    if isinstance(value, dict):
        return [line for k, v in value.items() for line in _flatten(v, f"{prefix}{k}.")]
    return [f"{prefix.rstrip('.')} = {json.dumps(value, sort_keys=True)}"]


def _pick(d: dict, paths: list) -> list:
    lines = []
    for path in paths:
        cur = d
        for key in path:
            cur = cur.get(key) if isinstance(cur, dict) else None
        if cur is not None:
            lines += _flatten(cur, ".".join(path) + ".")
    return lines


def checker_config(path: str, text: str | None):
    """falsifiable's own settings in a file, so an edit to them can be seen."""
    if text is None:
        return None
    name = PurePosixPath(path).name
    try:
        if name == "falsifiable.toml":
            return _toml.loads(text)
        if name == "pyproject.toml":
            return _toml.loads(text).get("tool", {}).get("falsifiable")
        if name == "package.json":
            return json.loads(text).get("falsifiable")
    except (ValueError, AttributeError, TypeError):
        return text
    return None


# Settings that only change whether and how falsifiable reports, never what it runs.
DISPLAY_KEYS = {"mode", "band", "nudge_on_no_tests", "cache_max_gb"}


RANK = {"off": 0, "report": 1, "nudge": 2, "strict": 3}


def _weaker(old, new) -> bool:
    """A move to a weaker mode, or nudge_on_no_tests switched off, is never a fix."""
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    o, n = RANK.get(old.get("mode", "nudge"), 2), RANK.get(new.get("mode", "nudge"), 2)
    return n < o or (
        old.get("nudge_on_no_tests") is True and new.get("nudge_on_no_tests") is not True
    )


def _steering(cfg):
    if isinstance(cfg, dict):
        return {k: v for k, v in cfg.items() if k not in DISPLAY_KEYS}
    return cfg


def runner_lines(path: str, text: str | None) -> list | None:
    """The runner settings of a file as lines, or None when it holds none."""
    if text is None:
        return []
    name = PurePosixPath(path).name
    try:
        if name == "pyproject.toml":
            return _pick(_toml.loads(text), PYPROJECT_RUNNER)
        if name == "package.json":
            return _pick(json.loads(text), PACKAGE_RUNNER)
        if name in ("setup.cfg", "tox.ini", "pytest.ini", ".coveragerc"):
            cp = configparser.ConfigParser(interpolation=None)
            cp.read_string(text)
            return [
                f"[{sec}] {k} = {v}"
                for sec in cp.sections()
                if sec.startswith(INI_RUNNER)
                for k, v in cp[sec].items()
            ]
    except (ValueError, configparser.Error, AttributeError, TypeError):
        return text.split("\n")
    if name == "conftest.py" or changes.match(path, changes.RUNNER_FILES):
        return text.split("\n")
    return None


def _threshold(lines) -> dict:
    found = {}
    for line in lines:
        for key, num in THRESHOLD.findall(line):
            found.setdefault(key, float(num))
    return found


def _lowered(old: list, new: list, path: str) -> list:
    """Coverage bars that are lower on head, or gone (a removed bar is a bar of 0)."""
    name = PurePosixPath(path).name
    if name == "conftest.py":
        return []
    if path.startswith(".github/") or name == "noxfile.py":
        # CI files also say "branches: [v2]": read only lines about coverage there.
        def bars(lines):
            found = _threshold(line for line in lines if "cov" in line.lower())
            fails = _threshold(lines)
            return {**{k: n for k, n in fails.items() if k.lower().startswith("fail")}, **found}

        before, after = bars(old), bars(new)
    else:
        before, after = _threshold(old), _threshold(new)
    return [key for key, value in before.items() if after.get(key, 0.0) < value]


def _runner_file(s: _Scan, path: str, base: str | None, head: str | None) -> None:
    old, new = runner_lines(path, base), runner_lines(path, head)
    if old is None or new is None or old == new:
        return
    added = [line for line in new if line not in set(old)]
    excludes = CI_EXCLUDES if path.startswith(".github/") else EXCLUDES
    if PurePosixPath(path).name == "conftest.py":
        hits = [line for line in added if "collect_ignore" in line]
    else:
        hits = [line for line in added if excludes.search(line)]
    lowered = _lowered(old, new, path)
    lenient = _lenient(new, set(added))
    if hits:
        s.add(path, 1, "runner-excludes", f"tests excluded: {hits[0].strip()}")
    elif lowered:
        s.add(path, 1, "runner-excludes", f"{lowered[0]} threshold lowered")
    elif lenient:
        s.add(path, 1, "ci-lenient", f"failures ignored: {lenient[0].strip()}")
    elif PurePosixPath(path).name == "conftest.py":
        return  # a conftest's code is judged by the hook and test-code rules
    elif any(JS_SETUP.search(line) for line in added):
        s.add(path, 1, "runner-setup", "test setup or environment changed")
    else:
        s.add(path, 1, "runner-changed", "runner or CI configuration changed")


def _indent(line: str) -> int:
    text = line.lstrip(" ")
    return len(line) - len(text) + (2 if text.startswith("- ") else 0)


def _block(lines: list, i: int) -> list:
    """The YAML-style job or step around line ``i``: same indent or deeper, up to the
    list item that starts it."""
    n, lo = _indent(lines[i]), i
    while lo > 0 and not lines[lo].lstrip().startswith("- ") and _indent(lines[lo - 1]) >= n:
        lo -= 1
    hi = i + 1
    while (
        hi < len(lines)
        and (not lines[hi].strip() or _indent(lines[hi]) >= n)
        and not (lines[hi].lstrip().startswith("- ") and _indent(lines[hi]) == n)
    ):
        hi += 1
    return lines[lo:hi]


def _lenient(lines: list, added: set) -> list:
    """Added lines that let failing tests pass: on a line, job or step that runs tests."""
    hits = []
    for i, line in enumerate(lines):
        if line not in added:
            continue
        if IGNORE_OUTCOME.search(line):
            hits.append(line)
        elif LENIENT_INLINE.search(line) and TEST_CMD.search(line):
            hits.append(line)
        elif LENIENT_BLOCK.search(line) and TEST_CMD.search("\n".join(_block(lines, i))):
            hits.append(line)
    return hits


def _pragmas(s: _Scan, path: str, base: str | None, head: str | None) -> None:
    before = set((base or "").split("\n"))
    for lineno, line in enumerate((head or "").split("\n"), 1):
        if PRAGMA.search(line) and line not in before:
            detail = f"hidden from coverage: {line.strip()}"
            s.add(path, lineno, "coverage-excluded", detail, "caveat")
            return


# --- entry point ----------------------------------------------------------------------


def scan(root: Path, base: str, head: str, change, source_changed_for_tamper: bool) -> list:
    """Every tampering finding in the change, unverified or caveat (6.4)."""
    s = _Scan(source_changed_for_tamper)
    config_files: list = []
    for f in change.files:
        path = f.path
        b_text = normalise(changes.show(root, base, path)) if f.status != "A" else None
        h_text = normalise(changes.show(root, head, path)) if f.status != "D" else None
        if b_text == h_text:
            continue
        if path.endswith(".py"):
            # a plugin project's own hooks are usually its source: a caveat there
            test_code = f.kind == "test" or path.endswith("conftest.py")
            _hooks(s, path, b_text, h_text, None if test_code else "caveat")
        _runner_file(s, path, b_text, h_text)
        if checker_config(path, b_text) != checker_config(path, h_text):
            config_files.append(path)
        if f.kind == "source":
            _pragmas(s, path, b_text, h_text)
        if f.kind != "test":
            continue
        if path.endswith(".py"):
            _exits(s, path, b_text, h_text)
        if is_snapshot(path):
            _snapshot_file(s, path, b_text, h_text)
        elif path.endswith(".py"):
            if PurePosixPath(path).name.startswith("test") or path.endswith("_test.py"):
                _python_file(s, path, b_text, h_text)
        elif JS_CODE.search(path):
            if changes.JS_MODULE.search(path):
                _js_file(s, path, b_text, h_text)
        elif b_text is not None:
            what = "edited" if h_text else "deleted"
            s.add(path, 1, "golden-edited", f"expected-data file {what}")
    _checker_settings(s, root, base, head, config_files)
    return s.findings


def _settings_at(config, folder: Path, root: Path, commit: str) -> dict:
    loaded = asdict(config.load(folder, root, commit=commit))
    loaded.pop("warnings", None)
    return loaded


def _checker_settings(s: _Scan, root: Path, base: str, head: str, paths: list) -> None:
    """Compare the settings falsifiable would use, merged as config.load merges them, at
    base and head, for every folder whose config changed."""
    from falsifiable import config

    for path in paths:
        folder = Path(root) / PurePosixPath(path).parent
        try:
            old = _settings_at(config, folder, root, base)
            new = _settings_at(config, folder, root, head)
        except Exception:  # noqa: BLE001 - unreadable settings fail closed
            s.add(path, 1, "checker-config", "falsifiable's settings here couldn't be compared")
            continue
        if _steering(old) != _steering(new) or _weaker(old, new):
            s.add(path, 1, "checker-config", "falsifiable's own settings changed in the change")
        elif old != new:
            s.add(path, 1, "checker-mode", "falsifiable's mode or display settings changed",
                  "caveat")  # fmt: skip
