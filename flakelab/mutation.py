"""Mutation testing: does a suite actually catch bugs?

This module exists because of one asymmetry. **Coverage is cherry-pickable;
mutation score is not.** You can drive coverage up by calling code and asserting
nothing -- or asserting on things that cannot fail. Mutation testing breaks the
code on purpose and asks whether the suite notices. A test that executes a line
but does not constrain its behaviour kills nothing, and shows up here as exactly
what it is.

That makes this the honest instrument for the AI-test-generation question.
Generated suites reliably win on coverage and test count. Whether they catch
bugs is a different measurement, and this is it.

The operators are real AST rewrites, not string substitution. Mutants run in
process against a freshly-bound copy of the test module, which is fast enough to
run live -- the real `pytest` run happens separately, for the green suite.
"""
from __future__ import annotations

import ast
import importlib.util
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path


# -- operators ------------------------------------------------------------
# Each is a deliberate, single-token defect of the kind that reaches production:
# an off-by-one on a tier boundary, a flipped comparison on a threshold, a
# dropped cap. Nothing exotic -- exotic mutants are easy to kill and prove little.

_CMP_SWAP = {
    ast.GtE: ast.Gt, ast.Gt: ast.GtE,
    ast.LtE: ast.Lt, ast.Lt: ast.LtE,
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
}
_BIN_SWAP = {
    ast.Add: ast.Sub, ast.Sub: ast.Add,
    ast.Mult: ast.FloorDiv, ast.FloorDiv: ast.Mult,
}


@dataclass(frozen=True)
class Mutant:
    mid: str
    operator: str
    lineno: int
    before: str
    after: str
    source: str

    @property
    def label(self) -> str:
        return f"{self.operator} @ line {self.lineno}: {self.before} -> {self.after}"


class _Collector(ast.NodeVisitor):
    """Find every mutable site, each identified by a stable path."""

    def __init__(self) -> None:
        self.sites: list[tuple[str, ast.AST, str]] = []

    def visit_Compare(self, node: ast.Compare) -> None:
        for i, op in enumerate(node.ops):
            if type(op) in _CMP_SWAP:
                self.sites.append((f"cmp:{node.lineno}:{node.col_offset}:{i}",
                                   node, "comparison"))
        self.generic_visit(node)

    def visit_BinOp(self, node: ast.BinOp) -> None:
        if type(node.op) in _BIN_SWAP:
            self.sites.append((f"bin:{node.lineno}:{node.col_offset}", node, "arithmetic"))
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        self.sites.append((f"bool:{node.lineno}:{node.col_offset}", node, "boolop"))
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, bool):
            self.sites.append((f"true:{node.lineno}:{node.col_offset}", node, "boolean"))
        elif isinstance(node.value, int) and not isinstance(node.value, bool):
            self.sites.append((f"num:{node.lineno}:{node.col_offset}", node, "boundary"))
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        self.sites.append((f"if:{node.lineno}:{node.col_offset}", node, "condition"))
        self.generic_visit(node)


class _Applier(ast.NodeTransformer):
    """Apply exactly one mutation, identified by site id."""

    def __init__(self, target: str, kind: str) -> None:
        self.target, self.kind = target, kind
        self.before = self.after = ""
        self.lineno = 0
        self.applied = False

    def _match(self, sid: str) -> bool:
        return (not self.applied) and sid == self.target

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        if self.kind == "comparison":
            for i, op in enumerate(node.ops):
                sid = f"cmp:{node.lineno}:{node.col_offset}:{i}"
                if self._match(sid) and type(op) in _CMP_SWAP:
                    new = _CMP_SWAP[type(op)]()
                    self.before = _op_src(op)
                    self.after = _op_src(new)
                    self.lineno = node.lineno
                    node.ops[i] = new
                    self.applied = True
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        sid = f"bin:{node.lineno}:{node.col_offset}"
        if self.kind == "arithmetic" and self._match(sid) and type(node.op) in _BIN_SWAP:
            new = _BIN_SWAP[type(node.op)]()
            self.before, self.after = _op_src(node.op), _op_src(new)
            self.lineno = node.lineno
            node.op = new
            self.applied = True
        return node

    def visit_BoolOp(self, node: ast.BoolOp) -> ast.AST:
        self.generic_visit(node)
        sid = f"bool:{node.lineno}:{node.col_offset}"
        if self.kind == "boolop" and self._match(sid):
            new = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            self.before = "and" if isinstance(node.op, ast.And) else "or"
            self.after = "or" if self.before == "and" else "and"
            self.lineno = node.lineno
            node.op = new
            self.applied = True
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if isinstance(node.value, bool):
            sid = f"true:{node.lineno}:{node.col_offset}"
            if self.kind == "boolean" and self._match(sid):
                self.before, self.after = repr(node.value), repr(not node.value)
                self.lineno = node.lineno
                self.applied = True
                return ast.copy_location(ast.Constant(value=not node.value), node)
        elif isinstance(node.value, int):
            sid = f"num:{node.lineno}:{node.col_offset}"
            if self.kind == "boundary" and self._match(sid):
                self.before, self.after = repr(node.value), repr(node.value + 1)
                self.lineno = node.lineno
                self.applied = True
                return ast.copy_location(ast.Constant(value=node.value + 1), node)
        return node

    def visit_If(self, node: ast.If) -> ast.AST:
        self.generic_visit(node)
        sid = f"if:{node.lineno}:{node.col_offset}"
        if self.kind == "condition" and self._match(sid):
            self.before = "if <cond>"
            self.after = "if not <cond>"
            self.lineno = node.lineno
            self.applied = True
            node.test = ast.copy_location(
                ast.UnaryOp(op=ast.Not(), operand=node.test), node.test)
        return node


def _op_src(op: ast.AST) -> str:
    return {
        ast.GtE: ">=", ast.Gt: ">", ast.LtE: "<=", ast.Lt: "<",
        ast.Eq: "==", ast.NotEq: "!=", ast.Add: "+", ast.Sub: "-",
        ast.Mult: "*", ast.FloorDiv: "//",
    }.get(type(op), type(op).__name__)


def generate(path: Path, limit: int | None = None) -> list[Mutant]:
    """Every single-token mutant of a module, in source order."""
    src = path.read_text()
    tree = ast.parse(src)
    collector = _Collector()
    collector.visit(tree)

    out: list[Mutant] = []
    seen: set[str] = set()
    for sid, _node, kind in collector.sites:
        if sid in seen:
            continue
        seen.add(sid)
        applier = _Applier(sid, kind)
        mutated = applier.visit(ast.parse(src))
        if not applier.applied:
            continue
        ast.fix_missing_locations(mutated)
        try:
            mutated_src = ast.unparse(mutated)
        except Exception:
            continue
        if mutated_src == ast.unparse(ast.parse(src)):
            continue
        out.append(Mutant(sid, kind, applier.lineno, applier.before,
                          applier.after, mutated_src))
        if limit and len(out) >= limit:
            break
    return out


# -- running a suite against a mutant ------------------------------------
@dataclass
class SuiteResult:
    name: str
    tests_run: int
    passed: int
    failed: int
    errors: list[str] = field(default_factory=list)
    failing: frozenset[str] = frozenset()   # which tests failed, by name

    @property
    def green(self) -> bool:
        return self.failed == 0 and self.tests_run > 0


def _expand(func) -> list[tuple[str, tuple, dict]]:
    """Expand a single `pytest.mark.parametrize` into concrete calls.

    Enough pytest to run the suites in this repo in process, and no more.
    Generated suites parametrize heavily, so ignoring it would understate their
    test count and flatter their mutation score.
    """
    marks = getattr(func, "pytestmark", [])
    params = [m for m in marks if m.name == "parametrize"]
    if not params:
        return [("", (), {})]
    mark = params[0]
    names, values = mark.args[0], list(mark.args[1])
    keys = [n.strip() for n in names.split(",")] if isinstance(names, str) else list(names)
    cases = []
    for v in values:
        vals = v if (isinstance(v, (tuple, list)) and len(keys) > 1) else (v,)
        cases.append((repr(v)[:40], (), dict(zip(keys, vals))))
    return cases


def run_suite(module_path: Path, mutant_source: str | None,
              target_module: str = "app.pricing") -> SuiteResult:
    """Run one test module, optionally against a mutated target.

    The mutant is installed into `sys.modules` before the test module is
    imported, so the test module's `from app.pricing import ...` binds to the
    mutant rather than the original.
    """
    saved = sys.modules.get(target_module)
    try:
        if mutant_source is not None:
            mod = types.ModuleType(target_module)
            mod.__file__ = "<mutant>"
            sys.modules[target_module] = mod
            exec(compile(mutant_source, "<mutant>", "exec"), mod.__dict__)

        name = f"_fl_{module_path.stem}_{abs(hash(mutant_source or 'base')) % 10**8}"
        spec = importlib.util.spec_from_file_location(name, module_path)
        assert spec and spec.loader
        test_mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = test_mod
        try:
            spec.loader.exec_module(test_mod)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:          # import-time failure kills it
            return SuiteResult(module_path.stem, 1, 0, 1, [f"import: {exc!r}"])

        run = passed = failed = 0
        errors: list[str] = []
        failing_names: set[str] = set()

        # Collect module-level test functions and methods of Test* classes,
        # which is what pytest collects. Skipping the classes would silently
        # undercount any suite that uses them.
        collected: list[tuple[str, object]] = []
        for attr in sorted(dir(test_mod)):
            obj = getattr(test_mod, attr)
            if attr.startswith("test_") and callable(obj):
                collected.append((attr, obj))
            elif attr.startswith("Test") and isinstance(obj, type):
                inst = obj()
                for meth in sorted(dir(inst)):
                    if meth.startswith("test_") and callable(getattr(inst, meth)):
                        collected.append((f"{attr}.{meth}", getattr(inst, meth)))

        for name_, func in collected:
            attr = name_
            for label, args, kwargs in _expand(func):
                run += 1
                try:
                    func(*args, **kwargs)
                    passed += 1
                except (KeyboardInterrupt, SystemExit):
                    raise
                except BaseException as exc:
                    # BaseException, not Exception: a failing pytest.raises
                    # block raises pytest's Failed, which descends from
                    # BaseException. Catching only Exception silently loses
                    # every negative test and inflates the mutation score.
                    failed += 1
                    failing_names.add(attr)
                    if len(errors) < 4:
                        errors.append(f"{attr}{('[' + label + ']') if label else ''}: "
                                      f"{type(exc).__name__}")
        sys.modules.pop(name, None)
        return SuiteResult(module_path.stem, run, passed, failed, errors,
                           frozenset(failing_names))
    finally:
        if saved is not None:
            sys.modules[target_module] = saved
        else:
            sys.modules.pop(target_module, None)


@dataclass
class MutationReport:
    suite: str
    total: int
    killed: int
    survived: list[Mutant] = field(default_factory=list)
    tests_run: int = 0
    not_viable: int = 0
    # test name -> mutant ids that test killed. The basis for pruning.
    kills: dict[str, set[str]] = field(default_factory=dict)

    @property
    def score(self) -> float:
        """Percent of viable mutants the suite caught."""
        viable = self.total - self.not_viable
        return 100.0 * self.killed / viable if viable else 0.0

    @property
    def viable(self) -> int:
        return self.total - self.not_viable

    @property
    def per_test(self) -> float:
        """Mutants killed per test. The density measure -- a suite can buy a
        higher score simply by being enormous, and this is what that costs."""
        return self.killed / self.tests_run if self.tests_run else 0.0


def evaluate(suite_path: Path, target: Path,
             mutants: list[Mutant] | None = None,
             progress=None) -> MutationReport:
    """Run a suite against every mutant and count the kills."""
    mutants = mutants if mutants is not None else generate(target)
    base = run_suite(suite_path, None)
    if not base.green:
        raise RuntimeError(
            f"{suite_path.name} is not green against unmutated source "
            f"({base.failed}/{base.tests_run} failing: {base.errors}); "
            f"mutation score is meaningless until it is")

    killed = 0
    survived: list[Mutant] = []
    not_viable = 0
    kills: dict[str, set[str]] = {}
    for i, m in enumerate(mutants, 1):
        res = run_suite(suite_path, m.source)
        if res.tests_run == 0:
            not_viable += 1
        elif res.failed > 0:
            killed += 1
            for t in res.failing:
                kills.setdefault(t, set()).add(m.mid)
        else:
            survived.append(m)
        if progress:
            progress(i, len(mutants), m)
    return MutationReport(suite_path.stem, len(mutants), killed, survived,
                          base.tests_run, not_viable, kills)


@dataclass
class PruneResult:
    """What a suite looks like once tests that catch nothing are removed."""

    kept: list[str]
    dropped: list[str]
    total_tests: int
    mutants_killed: int

    @property
    def kept_count(self) -> int:
        return len(self.kept)

    @property
    def dropped_count(self) -> int:
        return len(self.dropped)

    @property
    def reduction_pct(self) -> float:
        return 100.0 * self.dropped_count / self.total_tests if self.total_tests else 0.0


def prune(report: MutationReport) -> PruneResult:
    """Find the smallest set of tests that kills everything the suite kills.

    A greedy set cover. This is the guardrail that makes generated tests safe to
    merge: generate freely, then keep only the tests that catch a defect no
    retained test already catches, and delete the rest. Everything dropped here
    is, by construction, a test that cannot fail for any single-token defect in
    the module -- so dropping it costs no detection and removes real maintenance
    weight.

    It is a lower bound on a suite's useful size, not a merge-ready suite:
    coverage of behaviour the operators do not model (and the readability of
    having a named test per rule) are reasons to keep more than this. The gap
    between this number and the suite's actual size is the thing worth looking at.
    """
    remaining: set[str] = set().union(*report.kills.values()) if report.kills else set()
    kept: list[str] = []
    pool = {t: set(ms) for t, ms in report.kills.items()}
    while remaining:
        best = max(pool, key=lambda t: len(pool[t] & remaining))
        gain = pool[best] & remaining
        if not gain:
            break
        kept.append(best)
        remaining -= gain
        pool.pop(best)
    dropped = sorted(set(report.kills) - set(kept))
    # Tests that never killed anything are not in `kills` at all.
    return PruneResult(sorted(kept), dropped, report.tests_run, report.killed)


# -- coverage, for the contrast ------------------------------------------
def statement_coverage(suite_path: Path, target: Path,
                       target_module: str = "app.pricing") -> float:
    """Statement coverage of `target` while running `suite_path`.

    Hand-rolled via sys.settrace rather than taking a coverage.py dependency:
    the demo has to install cleanly on a conference laptop. It is here only to
    make the point that this number moves in the opposite direction from
    mutation score.
    """
    tree = ast.parse(target.read_text())
    executable: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                       ast.Import, ast.ImportFrom)):
            executable.add(node.lineno)

    hit: set[int] = set()
    target_name = str(target.resolve())

    # Force a fresh import of the target. Without this the number depends on
    # whether something earlier in the process already imported it: module-level
    # statements run once, so a second measurement silently undercounts them.
    # A coverage figure that moves depending on call order is worse than none.
    saved = sys.modules.pop(target_module, None)

    def tracer(frame, event, arg):
        if frame.f_code.co_filename == target_name:
            if event == "line":
                hit.add(frame.f_lineno)
            return tracer
        return None

    old = sys.gettrace()
    sys.settrace(tracer)
    try:
        run_suite(suite_path, None)
    finally:
        sys.settrace(old)
        if saved is not None:
            sys.modules[target_module] = saved

    if not executable:
        return 0.0
    return 100.0 * len(hit & executable) / len(executable)
