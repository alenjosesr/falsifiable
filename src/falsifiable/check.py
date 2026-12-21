"""One check, start to finish (6.5): snapshot, base, change, tampering, runs, verdict.

Any exception becomes **couldn't check** with the error; a check never crashes
its caller and never writes into the person's working tree.
"""

from __future__ import annotations

import ast
import contextlib
import shlex
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

from falsifiable import (
    __version__,
    baseenv,
    changes,
    config,
    deps,
    gitx,
    junit_runner,
    pytest_runner,
    snapshot,
    tamper,
    verdict,
    worktrees,
)
from falsifiable import classify as c
from falsifiable import verdicts as v

SCOPE = "The change is everything that differs from the base, whoever made it."
GENERATED_FROM = (".proto", ".pyx", ".pxd", ".c", ".cc", ".cpp", ".h")


@dataclass
class TestReport:
    id: str
    file: str
    cls: str
    row: int
    changed: bool
    head: str | None
    base: str | None
    plain_base: str | None = None
    flaky: bool = False
    kind: str | None = None
    message: str = ""

    __test__ = False


@dataclass
class PackageReport:
    path: str
    runner: str
    verdict: str  # a verdict, or "covered" (6.3.1)
    reasons: list = field(default_factory=list)
    tests: list = field(default_factory=list)


@dataclass
class BaseInfo:
    commit: str | None = None
    source: str | None = None  # session, ref, merge-base or HEAD
    uncertain: str | None = None


@dataclass
class Report:
    verdict: str = v.COULDNT
    packages: list = field(default_factory=list)
    caveats: list = field(default_factory=list)
    base: BaseInfo = field(default_factory=BaseInfo)
    head_commit: str | None = None
    duration: float = 0.0
    scope_line: str = SCOPE
    engine_version: str = __version__
    mode: str = "nudge"
    session_id: str | None = None
    error: str | None = None
    files: dict = field(default_factory=dict)  # kind -> count
    declaration: dict | None = None  # the declared refactor, quoted in the receipt (6.8)
    switches: list = field(default_factory=list)  # mode switches this session (8.1)
    base_extra_files: int = 0  # uncommitted files the base snapshot added on top of HEAD
    suite: bool = False  # the whole suite ran on head (--full or junit_command)

    def to_json(self) -> dict:
        return asdict(self)


def run(
    cwd: Path,
    base_ref: str | None = None,
    session=None,
    install_base: bool = False,
    base_python: str | None = None,
    deadline: float | None = None,
    full: bool = False,
) -> Report:
    """Check the change in the repository around ``cwd``. Never raises.

    With ``full``, the rest of each package's suite also runs on head, and a test the
    change broke there makes the verdict **breaks tests**."""
    started = time.monotonic()
    rep = Report(session_id=getattr(session, "id", None))
    try:
        chk = _Check(rep, Path(cwd), base_ref, session, install_base, base_python, deadline)
        chk.full = full
        chk.run()
    except gitx.NotARepo:
        rep.verdict, rep.error = v.COULDNT, "not inside a git repository"
    except Exception as e:  # noqa: BLE001 - a check must never crash its caller
        rep.verdict, rep.error = v.COULDNT, f"{type(e).__name__}: {e}"
    rep.duration = round(time.monotonic() - started, 2)
    return rep


class _Stop(Exception):
    """Ends a package's runs early; the PackageInput already says why."""


class _Check:
    def __init__(self, rep, cwd, base_ref, session, install_base, base_python, deadline):
        self.rep, self.cwd, self.base_ref, self.session = rep, cwd, base_ref, session
        self.install_base, self.base_python_arg, self.deadline = install_base, base_python, deadline
        self.trees = None
        self.base_python = None
        self.global_error = None
        self.full = False

    # --- setup ----------------------------------------------------------------------

    def run(self) -> None:
        rep = self.rep
        self.paths = paths = gitx.repo_paths(self.cwd)
        self.root = root = paths.toplevel
        # Settings come from commits, never straight from the disk: an ignored or untracked
        # config file can't steer a check, and a changed one is a tampering finding (6.4).
        self.cfg = cfg = config.load(root, root, commit="HEAD")
        rep.mode = (self.session and self.session.mode) or cfg.mode
        if self.session is not None:
            rep.switches = list(self.session.switches)
            rep.base_extra_files = self.session.base_extra_files
            refactors = [d for d in self.session.declarations if d.get("kind") == "refactor"]
            rep.declaration = refactors[-1] if refactors else None
        if self.deadline is None:
            self.deadline = time.monotonic() + cfg.timeout_seconds
        why = gitx.unsupported(paths, explicit_base=bool(self.base_ref))
        if why:
            rep.verdict, rep.error = v.COULDNT, why
            return
        snap = snapshot.take(paths, cfg.snapshot_max_file_mb)
        self.head = rep.head_commit = snap.commit
        self.cfg = cfg = config.load(root, root, commit=self.head)
        if snap.skipped_large:
            rep.caveats.append(f"files over the size limit were left out: {snap.skipped_large}")
        self.base, source, uncertain = self._base()
        rep.base = BaseInfo(self.base, source, uncertain)
        if uncertain:
            rep.caveats.append(f"the base is uncertain: {uncertain}")
        self.own_deps = bool(
            self.install_base or self.base_python_arg or cfg.base_python or cfg.install_command
        )
        self.change = change = changes.analyze(root, self.base, self.head, cfg, self.own_deps)
        for f in change.files:
            rep.files[f.kind] = rep.files.get(f.kind, 0) + 1
        dep_files = change.of_kind("deps")
        source_or_deps = change.source_changed or bool(dep_files)
        findings = tamper.scan(root, self.base, self.head, change, source_or_deps)
        self.versions_changed = bool(dep_files) and deps.versions_changed(
            root, self.base, self.head, change
        )
        if dep_files and not self.own_deps:
            names = ", ".join(sorted(f.path for f in dep_files))
            rep.caveats.append(f"dependency files changed ({names}); the base ran on the head's")
            if not change.source_changed and change.tests_changed:
                self.global_error = (
                    "only dependency files and tests changed, and the base ran without its own "
                    "dependencies; set install_command or rely on the CI run"
                )
        generated = [f.path for f in change.of_kind("source") if f.path.endswith(GENERATED_FROM)]
        if generated and not cfg.build_command:
            self.global_error = (
                f"{generated[0]} builds a generated module both trees would share; "
                "set build_command"
            )
        self._decide(findings)

    def _base(self) -> tuple:
        paths, s = self.paths, self.session
        if s is not None:
            if not s.base_commit:
                from falsifiable import session as sessions

                s = sessions.fallback(self.paths, s.id)
            moved = snapshot.head_moved(paths, s.base_head, s.base_reflog_len)
            return s.base_commit, "session", s.base_uncertain or moved
        if self.base_ref:
            ref = gitx.git(["rev-parse", "--verify", f"{self.base_ref}^{{commit}}"], paths.toplevel)
            return ref, "ref", None
        for cand in self._default_branches():
            mb = gitx.git(["merge-base", "HEAD", cand], paths.toplevel, check=False)
            if mb:
                return mb, "merge-base", None
        return gitx.git(["rev-parse", "HEAD"], paths.toplevel), "HEAD", None

    def _default_branches(self) -> list:
        root = self.paths.toplevel
        found = gitx.git(["symbolic-ref", "-q", "refs/remotes/origin/HEAD"], root, check=False)
        out = [found] if found else []
        current = gitx.git(["symbolic-ref", "-q", "--short", "HEAD"], root, check=False)
        for name in ("origin/main", "origin/master", "main", "master"):
            if name != current and gitx.ok(["rev-parse", "--verify", "-q", name], root):
                out.append(name)
        return out

    # --- deciding -------------------------------------------------------------------

    def _decide(self, findings: list) -> None:
        change, rep = self.change, self.rep
        by_pkg: dict = {}
        for f in findings:
            by_pkg.setdefault(changes.package_of(f.path, change.packages), []).append(f)
        names = sorted(change.packages, key=lambda p: (not change.packages[p].source, p))
        loose = [p for p in by_pkg if p not in change.packages]
        inputs, reports, proofs = {}, {}, []
        for name in names:
            pkg = change.packages[name]
            report = PackageReport(name or ".", pkg.runner, v.COULDNT)
            p = self._package(pkg, by_pkg.get(name, []), report, proofs)
            inputs[name], reports[name] = p, report
        for name in loose:  # findings in files outside every package belong to the root
            bad = [f for f in by_pkg[name] if f.severity == "unverified"]
            if not bad:
                rep.caveats += [f"{f.path}:{f.line} {f.detail}" for f in by_pkg[name]]
                continue
            p = verdict.PackageInput(name, change.source_changed, False, True, False,
                                     tampering=by_pkg[name])  # fmt: skip
            inputs[name], reports[name] = p, PackageReport(name or ".", "", v.COULDNT)
        try:
            results = {}
            with_source = [n for n in inputs if not inputs[n].only_tests]
            for name in with_source:
                results[name] = self._verdict(inputs[name], None, reports[name])
            for name in with_source:
                pkg = change.packages.get(name)
                if (results[name] == v.NO_TESTS and pkg and pkg.source
                        and verdict.covered(name, proofs, change, self.root)):  # fmt: skip
                    results[name] = reports[name].verdict = "covered"
            sourced = [results[n] for n in with_source if change.packages.get(n, None)
                       and change.packages[n].source]  # fmt: skip
            others = None
            if sourced:
                others = all(r in verdict.PROOFS or r == "covered" for r in sourced)
            for name in inputs:
                if name not in with_source:
                    results[name] = self._verdict(inputs[name], others, reports[name])
        finally:
            self._cleanup()
        rep.packages = [reports[n] for n in inputs]
        rep.verdict = verdict.overall({n: r for n, r in results.items() if r != "covered"})
        if all(r == "covered" for r in results.values()) and results:
            rep.verdict = v.PROVEN

    def _verdict(self, p, others, report) -> str:
        result, reasons = verdict.package_verdict(p, others)
        if result == "restart":  # the run set is filled before deciding, so this can't stay
            result = v.NO_TESTS
        report.verdict = result
        report.reasons = reasons + report.reasons
        return result

    # --- one package ----------------------------------------------------------------

    def _package(self, pkg, findings, report, proofs):
        change, session = self.change, self.session
        refactor, after_nudge = None, False
        for d in getattr(session, "declarations", None) or []:
            if d.get("kind") == "refactor":
                refactor, after_nudge = d.get("reason") or "refactor", bool(d.get("after_nudge"))
        pcfg = config.load(self.root / pkg.path, self.root, commit=self.head)
        run_set = pkg.run_set
        if pcfg.junit_command:
            report.runner = "junit"
            run_set = [f.path for f in pkg.tests if f.status != "D"]
        p = verdict.PackageInput(
            name=pkg.path,
            source_changed=change.source_changed,
            tests_changed=bool(pkg.tests),
            run_set_empty=not run_set,
            only_tests=bool(pkg.tests) and not pkg.source and not pkg.deps,
            refactor=refactor,
            refused_refactor=bool(refactor and after_nudge and self._new_cases(pkg)),
            base_uncertain=bool(self.rep.base.uncertain),
            deps_changed_no_own=self.versions_changed and not self.own_deps,
            tampering=findings,
        )
        if any(f.severity == "unverified" for f in findings):
            return p  # step 1 decides; nothing needs to run
        if not run_set and change.source_changed and refactor:
            run_set = ["."] if pcfg.junit_command else self._refactor_tests(pkg)
            p.run_set_empty, p.refactor_matched = not run_set, bool(run_set)
        if not run_set and not (self.full and pkg.source):
            return p
        if self.global_error:
            p.check_error = self.global_error
            return p
        try:
            if pcfg.junit_command:
                self._junit(pkg, pcfg, run_set, p, report)
                return p
            if pkg.runner != "pytest":
                p.check_error = (
                    "Vitest and Jest get their own runner in falsifiable 0.2; "
                    "until then, set junit_command"
                )
                return p
            python = pytest_runner.find_python(pcfg, self.root, self.root / pkg.path)
            if not python:
                p.check_error = "no Python found: set python in [tool.falsifiable] or create .venv"
                return p
            if run_set:
                self._runs(pkg, pcfg, python, run_set, p, report, proofs)
            if self.full and pkg.source:
                self._suite(pkg, pcfg, python, run_set, p, report)
        except _Stop:
            pass
        except (TimeoutError, baseenv.BaseEnvError, worktrees.GuardError) as e:
            p.check_error = str(e)
        return p

    def _left(self) -> float:
        return self.deadline - time.monotonic()

    def _run(self, tree, pkg, pcfg, python, files, label, ini, import_check=()):
        if self._left() < 1:
            return pytest_runner.RunResult(timed_out=True, start_error={"exc_type": "TimeoutError"})
        return pytest_runner.run(tree, pkg.path, files, python, pcfg, self._left(),
                                 list(import_check), label, ini)  # fmt: skip

    def _runs(self, pkg, pcfg, python, run_set, p, report, proofs) -> None:
        head_tree, base_tree = self._trees()
        ctx = self._kind_context(run_set)
        ini = pytest_runner.write_ini(head_tree.path, pkg.path)
        try:
            imports = self._import_check(pkg)
            head = self._run(head_tree.path, pkg, pcfg, python, run_set, "head", ini, imports)
            if head.timed_out:
                p.check_error = "the time limit passed during the head run"
                raise _Stop
            outside = [r for r in head.of("import_check") if r.get("inside") is False]
            if outside:
                r = outside[0]
                p.check_error = f"{r['module']} was imported from {r['file']}, outside the worktree"
                raise _Stop
            base = None
            if not head.has_results:
                p.head_error = self._head_error(head, ctx)
                report.reasons.append(_message(head.start_error))
                if p.head_error == "source" and self.change.source_changed:
                    base = self._base_run(pkg, pcfg, python, run_set, ini)
                    p.base_passed_any = any(r.get("outcome") == "passed" for r in base.of("test"))
                raise _Stop
            changed = self._changed_tests(pkg)
            p.run_set_has_changed = any(f in changed for f in run_set)
            if self.change.source_changed:
                base = self._base_run(pkg, pcfg, python, run_set, ini)
            cases = self._cases(pkg, head, base, changed, ctx)
            p.head_red_changed_before_timeout = any(
                t.changed and t.head and t.head.failed and t.head.kind != "environment"
                for t in cases
            )
            if base is not None and (base.timed_out or not base.has_results):
                if base.timed_out:
                    p.check_error = "the time limit passed during the base run"
                else:
                    p.base_error = True
                    report.reasons.append(_message(base.start_error))
                raise _Stop
            self._reruns(pkg, pcfg, python, run_set, ini, cases, ctx, base is not None, p)
            self._plain_base(pkg, pcfg, python, ini, cases, ctx, p)
            for t in cases:
                cls, row = c.classify(t, p.deps_changed_no_own, base is not None)
                p.tests.append(verdict.ClassifiedTest(t.id, cls, _short(t)))
                report.tests.append(_test_report(t, cls, row))
                if cls in (c.PROOF, c.WEAK):
                    rec = t.base.record
                    missing = rec.get("missing_name") if t.base.kind == "missing-name" else None
                    proofs.append(verdict.Proof(t.file, rec.get("frame_file"), missing))
        finally:
            ini.unlink(missing_ok=True)

    def _base_run(self, pkg, pcfg, python, run_set, ini):
        _, base_tree = self._trees()
        python = self._base_interpreter(python, base_tree)
        return self._run(base_tree.path, pkg, pcfg, python, run_set, "base", ini,
                         self._import_check(pkg))  # fmt: skip

    def _base_interpreter(self, python: str, base_tree) -> str:
        if self.base_python:
            return self.base_python
        chosen = self.base_python_arg or self.cfg.base_python
        if chosen and not Path(chosen).expanduser().is_absolute():
            chosen = str(self.root / chosen)  # relative to the repository, never to PATH
        if chosen:
            try:
                subprocess.run([chosen, "-c", "pass"], check=True, timeout=30, capture_output=True)
            except (OSError, subprocess.SubprocessError) as e:
                raise baseenv.BaseEnvError(f"base_python {chosen} doesn't run: {e}") from e
            self.base_python = chosen
        elif self.cfg.install_command or self.install_base:
            self.base_python = baseenv.ensure(
                self.paths, base_tree.path, python, self.cfg.install_command, max(self._left(), 1)
            )
        else:
            self.base_python = python
        return self.base_python

    def _head_error(self, head, ctx) -> str:
        if not head.of("start") or not head.start_error:
            return "environment"  # pytest never started: no record is never a failure
        kind = c.failure_kind(head.start_error, ctx, "collection", side="head")
        if kind == "test-code":
            return "test-code"
        if kind in ("environment", "unknown"):
            return "environment"
        return "source"

    # --- outcomes -------------------------------------------------------------------

    def _cases(self, pkg, head, base, changed, ctx) -> list:
        h_ids = _ids(head)
        b_ids = _ids(base) if base else set()
        h_out = _outcomes(head, b_ids)
        b_out = _outcomes(base, h_ids) if base else {}
        both_failed = _collect_errors(head) & (_collect_errors(base) if base else set())
        for path in both_failed:
            h_out.setdefault(path, _collection(head, path))
            if base:
                b_out.setdefault(path, _collection(base, path))
        cases = []
        base_only = set(b_out) - set(h_out)
        for tid in base_only:
            self.rep.caveats.append(f"{_repo_id(pkg, tid)} ran on the base only")
        for tid in sorted(h_out):
            file = _join(pkg.path, tid.split("::")[0])
            head_o, base_o = h_out[tid], b_out.get(tid)
            for side, o in (("head", head_o), ("base", base_o)):
                if o is not None and o.failed:
                    o.kind = c.failure_kind(o.record, ctx, o.phase, side)
            cases.append(c.TestCase(tid, file, _is_changed(tid, file, changed), base_o, head_o))
        return cases

    def _reruns(self, pkg, pcfg, python, run_set, ini, cases, ctx, base_ran, p) -> None:
        deciding = [
            t for t in cases
            if (t.head and t.head.failed)
            or (base_ran and t.base and t.base.failed and t.head and t.head.passed)
        ]  # fmt: skip
        if not deciding:
            return
        head_tree, base_tree = self._trees()
        again = {"head": self._run(head_tree.path, pkg, pcfg, python, run_set, "head-rerun", ini)}
        if base_ran:
            bp = self._base_interpreter(python, base_tree)
            again["base"] = self._run(base_tree.path, pkg, pcfg, bp, run_set, "base-rerun", ini)
        if any(r.timed_out for r in again.values()):
            p.check_error = "the time limit passed during the reruns"
            raise _Stop
        ids = {t.id for t in cases}
        for t in deciding:
            for side, res in again.items():
                first = getattr(t, side)
                second = _outcomes(res, ids).get(t.id)
                if first is not None and (second is None or second.passed != first.passed):
                    t.flaky = True

    def _plain_base(self, pkg, pcfg, python, ini, cases, ctx, p) -> None:
        """Unchanged tests red on head, run once more on the plain base snapshot (6.5 step 5)."""
        wanted = [t for t in cases if t.head and t.head.failed and not t.changed and not t.flaky]
        base_files = ctx.base_files
        files = sorted({t.file for t in wanted if t.file in base_files})
        if not files:
            return
        _, base_tree = self._trees()
        bp = self._base_interpreter(python, base_tree)
        worktrees.reset(self.paths, base_tree, self.base)
        worktrees.overlay(self.root, base_tree, self.cfg.overlay)
        try:
            rel = files
            first = self._run(base_tree.path, pkg, pcfg, bp, rel, "plain-base", ini)
            passed = {tid for tid, o in _outcomes(first, set()).items() if o.passed}
            second = None
            if passed:
                second = self._run(base_tree.path, pkg, pcfg, bp, rel, "plain-base-rerun", ini)
            for t in wanted:
                o = _plain_outcome(first, t.id)
                t.plain_base = o
                if o is not None and o.passed and second is not None:
                    again = _plain_outcome(second, t.id)
                    if again is None or not again.passed:
                        t.flaky = True
        finally:
            self._prepare_base(base_tree)

    def _suite(self, pkg, pcfg, python, run_set, p, report) -> None:
        """``--full``: the rest of the suite on head. A test red twice there that passes on
        the plain base is one the change broke; failures it already had are left out."""
        head_tree, _ = self._trees()
        ini = pytest_runner.write_ini(head_tree.path, pkg.path)
        try:
            res = self._run(head_tree.path, pkg, pcfg, python, [], "suite", ini)
            self.rep.suite = res.has_results and not res.timed_out
            if not self.rep.suite:
                self.rep.caveats.append(
                    f"the rest of the suite didn't run: {_message(res.start_error)}"
                )
                return
            touched = set(run_set)
            red = {
                tid: o for tid, o in _outcomes(res, set()).items()
                if o.failed and _join(pkg.path, tid.split("::")[0]) not in touched
            }  # fmt: skip
            for path in _collect_errors(res):  # a module that no longer imports
                if path and _join(pkg.path, path) not in touched:
                    red[path] = _collection(res, path)
            if not red:
                return
            files = sorted({_join(pkg.path, tid.split("::")[0]) for tid in red})
            rerun = self._run(head_tree.path, pkg, pcfg, python, files, "suite-rerun", ini)
            again = _outcomes(rerun, set())
            again.update({p: _collection(rerun, p) for p in _collect_errors(rerun) if p})
            ctx = self._kind_context(run_set)
            cases = []
            for tid, o in sorted(red.items()):
                if tid in again and again[tid].failed:
                    o.kind = c.failure_kind(o.record, ctx, o.phase, "head")
                    cases.append(
                        c.TestCase(tid, _join(pkg.path, tid.split("::")[0]), False, None, o)
                    )
            self._plain_base(pkg, pcfg, python, ini, cases, ctx, p)
            for t in cases:
                cls, row = c.classify(t, p.deps_changed_no_own, False)
                if cls == c.BREAKS:
                    p.tests.append(verdict.ClassifiedTest(t.id, cls, _short(t)))
                    report.tests.append(_test_report(t, cls, row))
        finally:
            ini.unlink(missing_ok=True)

    def _junit(self, pkg, pcfg, run_set, p, report) -> None:
        """Any runner, through JUnit XML: the whole suite on head and base (6.5 by report)."""
        head_tree, base_tree = self._trees()

        def go(tree, label):
            if self._left() < 1:
                p.check_error = f"the time limit passed before the {label} run"
                raise _Stop
            res = junit_runner.run(tree.path, pkg.path, pcfg.junit_command, self._left(), label)
            if res.timed_out:
                p.check_error = f"the time limit passed during the {label} run"
                raise _Stop
            return res

        head = go(head_tree, "head")
        self.rep.suite = bool(head.cases)
        if not head.cases:
            p.check_error = "the test command wrote no JUnit report to {junit}"
            report.reasons.append(head.output_tail.strip()[-300:] or "no output")
            raise _Stop
        base = None
        if self.change.source_changed:
            base = go(base_tree, "base")
            if not base.cases:
                p.base_error = True
                report.reasons.append(
                    "no JUnit report on the base: " + base.output_tail.strip()[-300:]
                )
                raise _Stop
        touched = set(run_set)
        cases = [
            c.TestCase(tid, h.file, h.file in touched,
                       _junit_outcome(base.cases.get(tid)) if base else None, _junit_outcome(h))
            for tid, h in sorted(head.cases.items())
        ]  # fmt: skip
        proofs = [t for t in cases if t.base and t.base.failed and t.head.passed]
        red = [t for t in cases if t.head.failed]
        again = {}
        if red:
            again["head"] = go(head_tree, "head-rerun").cases
        if proofs:
            again["base"] = go(base_tree, "base-rerun").cases
        for t in proofs + red:
            for side, seen in again.items():
                first, second = getattr(t, side), seen.get(t.id)
                if first is not None and (
                    second is None or (second.outcome == "passed") != first.passed
                ):
                    t.flaky = True
        unexplained = [t for t in red if not t.changed and not t.flaky]
        if unexplained:  # new tests are missing from the plain base; old ones show what it did
            worktrees.reset(self.paths, base_tree, self.base)
            worktrees.overlay(self.root, base_tree, self.cfg.overlay)
            try:
                plain = go(base_tree, "plain-base").cases
            finally:
                self._prepare_base(base_tree)
            for t in unexplained:
                t.plain_base = _junit_outcome(plain.get(t.id))
                t.changed = t.id not in plain
        for t in cases:
            cls, row = c.classify(t, p.deps_changed_no_own, base is not None)
            p.tests.append(verdict.ClassifiedTest(t.id, cls, _short(t)))
            if cls != c.GREEN or t.changed:
                report.tests.append(_test_report(t, cls, row))
        p.run_set_has_changed = any(t.changed for t in cases)

    # --- trees ----------------------------------------------------------------------

    def _trees(self):
        if self.trees is None:
            self._lock = worktrees.lock(self.paths, "check", max(self._left(), 1))
            self._lock.__enter__()
            head = worktrees.acquire(self.paths, self.head, "head")
            worktrees.overlay(self.root, head, self.cfg.overlay)
            base = worktrees.acquire(self.paths, self.base, "base")
            self._prepare_base(base)
            self._build(head)
            self._build(base)
            self.trees = (head, base)
        return self.trees

    def _prepare_base(self, base) -> None:
        worktrees.reset(self.paths, base, self.base)
        keep = [f for f in self.change.files if f.kind not in ("source", "deps")]
        worktrees.apply_files(self.paths, base, self.head, keep)
        worktrees.overlay(self.root, base, self.cfg.overlay)

    def _build(self, tree) -> None:
        if not self.cfg.build_command:
            return
        try:
            subprocess.run(shlex.split(self.cfg.build_command), cwd=tree.path, check=True,
                           capture_output=True, timeout=max(self._left(), 1),
                           env=gitx.clean_env(), stdin=subprocess.DEVNULL)  # fmt: skip
        except (OSError, subprocess.SubprocessError) as e:
            raise baseenv.BaseEnvError(f"build_command failed: {e}") from e

    def _cleanup(self) -> None:
        if self.trees is not None:
            for tree in self.trees:
                with contextlib.suppress(Exception):
                    worktrees.reset(self.paths, tree, tree.commit)
            self._lock.__exit__(None, None, None)
        with contextlib.suppress(Exception):
            worktrees.evict(self.paths, self.cfg.cache_max_gb)

    # --- facts about the change -----------------------------------------------------

    def _kind_context(self, run_set) -> c.KindContext:
        if getattr(self, "_ctx", None) is None:
            root, base, head, change = self.root, self.base, self.head, self.change
            touched = {f.path for f in change.of_kind("test")}
            listing = gitx.git(["ls-tree", "-r", "--name-only", base], root).splitlines()
            head_files = gitx.git(["ls-tree", "-r", "--name-only", head], root).splitlines()
            added = {
                f.path: set(changes.added_lines(root, base, head, f.path))
                for f in change.of_kind("source")
                if f.status != "D"
            }
            modules = set()
            for path in head_files:
                if path.endswith(".py"):
                    pkg = changes.package_of(path, change.packages)
                    rel = path[len(pkg) + 1 :] if pkg else path
                    rel = rel[4:] if rel.startswith("src/") else rel
                    modules.add(rel.split("/")[0].removesuffix(".py"))
            self._ctx = c.KindContext(
                names_added=changes.names_added(root, base, head, change),
                test_paths=set(touched),
                changed_tests=touched,
                base_files=set(listing),
                added_lines=added,
                snapshots_changed=any(tamper.is_snapshot(p) for p in touched),
                project_modules=modules - {"tests", "test", "conftest", "setup", "noxfile"},
            )
        self._ctx.test_paths |= set(run_set)
        return self._ctx

    def _import_check(self, pkg) -> list:
        both = [s for s in pkg.source if s.endswith(".py") and self._status(s) == "M"]
        names = [max(changes._module_names(s, pkg.path), key=len, default="") for s in both]
        return [n for n in names if n and "-" not in n]

    def _status(self, path: str) -> str:
        return next((f.status for f in self.change.files if f.path == path), "")

    def _changed_tests(self, pkg) -> dict:
        """``{test file: set of changed test names, or None when every test is new}``."""
        out = {}
        for f in pkg.tests:
            if f.status == "D":
                continue
            if f.status == "A":
                out[f.path] = None
                continue
            lines = set(changes.added_lines(self.root, self.base, self.head, f.path))
            out[f.path] = _functions_touching(changes.show(self.root, self.head, f.path), lines)
        return out

    def _new_cases(self, pkg) -> bool:
        for f in pkg.tests:
            if f.status == "A":
                return True
            if f.status == "M":
                added = changes.added_lines(self.root, self.base, self.head, f.path).values()
                if any(t.lstrip().startswith(("def test", "async def test")) for t in added):
                    return True
        return False

    def _refactor_tests(self, pkg) -> list:
        """Existing tests of the changed source files, by name and by direct import (6.9)."""
        root, head = self.root, self.head
        prefix = pkg.path + "/" if pkg.path else ""
        listing = gitx.git(["ls-tree", "-r", "--name-only", head, "--", pkg.path or "."], root)
        candidates = [
            p for p in listing.splitlines()
            if p.startswith(prefix) and changes.match(p, changes.PY_MODULE)
            and p in self._base_set()
        ]  # fmt: skip
        stems = {PurePosixPath(s).stem for s in pkg.source}
        modules = {max(changes._module_names(s, pkg.path), key=len, default="") for s in pkg.source}
        modules.discard("")
        found = []
        for path in candidates:
            name = PurePosixPath(path).stem
            if name.removeprefix("test_") in stems or name.removesuffix("_test") in stems:
                found.append(path)
            elif verdict.imports_any(changes.show(root, head, path) or "", modules):
                found.append(path)
        return found

    def _base_set(self) -> set:
        if getattr(self, "_base_listing", None) is None:
            out = gitx.git(["ls-tree", "-r", "--name-only", self.base], self.root)
            self._base_listing = set(out.splitlines())
        return self._base_listing


# --- helpers --------------------------------------------------------------------------


def _plain_outcome(res, tid: str) -> c.Outcome | None:
    """A test's outcome, or for a whole module that failed to load on head (an id with
    no ``::``), whether every test in it passed."""
    outs = _outcomes(res, set())
    if "::" in tid or tid in outs:
        return outs.get(tid)
    if tid in _collect_errors(res):
        return _collection(res, tid)
    in_file = [o for t, o in outs.items() if t.split("::")[0] == tid]
    if in_file and not any(o.failed for o in in_file):
        return c.Outcome("passed", "call")
    return None


def _junit_outcome(case) -> c.Outcome | None:
    if case is None:
        return None
    return c.Outcome(case.outcome, "call", case.kind, case.message)


def _join(pkg: str, rel: str) -> str:
    return f"{pkg}/{rel}" if pkg else rel


def _repo_id(pkg, tid: str) -> str:
    return _join(pkg.path, tid)


def _ids(res) -> set:
    return {r["id"] for r in res.of("test")} if res else set()


def _collect_errors(res) -> set:
    return {r.get("path") for r in res.of("collect_error")} if res else set()


def _collection(res, path: str) -> c.Outcome:
    rec = next(r for r in res.of("collect_error") if r.get("path") == path)
    return c.Outcome("failed", "collection", None, rec.get("message", ""), rec)


def _outcomes(res, other_ids: set) -> dict:
    """Test id -> outcome on one side, with file-level errors spread over the other side's
    tests in that file (6.5.3)."""
    if res is None:
        return {}
    out = {}
    for tid in _ids(res):
        o = c.outcome_from_records(res.records, tid)
        if o is not None:
            out[tid] = o
    for rec in res.of("collect_error"):
        path = rec.get("path") or ""
        for tid in other_ids:
            if tid.split("::")[0] == path and tid not in out:
                out[tid] = c.Outcome("failed", "collection", None, rec.get("message", ""), rec)
    return out


def _functions_touching(text: str | None, lines: set) -> set:
    """Names (``Class::name``) of test functions whose lines the change added or edited."""
    try:
        tree = ast.parse(text or "")
    except (SyntaxError, ValueError):
        return set()
    names = set()

    def visit(node, prefix):
        for item in node.body:
            if isinstance(item, ast.ClassDef):
                visit(item, prefix + item.name + "::")
            elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = min([item.lineno] + [d.lineno for d in item.decorator_list])
                end = getattr(item, "end_lineno", item.lineno) or item.lineno
                if any(start <= n <= end for n in lines):
                    names.add(prefix + item.name)

    visit(tree, "")
    return names


def _is_changed(tid: str, file: str, changed: dict) -> bool:
    if file not in changed:
        return False
    names = changed[file]
    if names is None or "::" not in tid:
        return True
    qual = tid.split("::", 1)[1].split("[", 1)[0]
    return qual in names


def _message(err: dict | None) -> str:
    if not err:
        return "the run produced no results"
    where = f" ({err['frame_file']}:{err.get('frame_line')})" if err.get("frame_file") else ""
    return f"{err.get('exc_type', 'error')}: {str(err.get('message', ''))[:300]}{where}"


def _short(t: c.TestCase) -> str:
    for o in (t.head, t.base):
        if o is not None and o.failed:
            return f"{o.kind or 'unknown'}: {o.message[:160]}"
    return ""


def _state(o: c.Outcome | None) -> str | None:
    return None if o is None else o.outcome


def _test_report(t: c.TestCase, cls: str, row: int) -> TestReport:
    kind = (t.base.kind if t.base and t.base.failed else None) or (
        t.head.kind if t.head and t.head.failed else None
    )
    return TestReport(
        id=t.file + ("::" + t.id.split("::", 1)[1] if "::" in t.id else ""),
        file=t.file,
        cls=cls,
        row=row,
        changed=t.changed,
        head=_state(t.head),
        base=_state(t.base),
        plain_base=_state(t.plain_base),
        flaky=t.flaky,
        kind=kind,
        message=_short(t),
    )
