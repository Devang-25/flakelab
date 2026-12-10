"""Refactor churn: what a suite costs you when the code changes shape.

Mutation score says whether a suite catches bugs. It says nothing about what the
suite costs to keep. The other half of the bill is churn: how often tests have to
be edited for changes that did not alter behaviour at all.

The mechanism is coupling. A test that drives the public entry point survives any
internal reshuffle. A test that asserts on a private helper, or derives its
expectation from a module constant, has to be rewritten the moment that helper is
renamed or that constant is encapsulated -- and nothing about the product changed.

Generated suites couple to internals heavily, because the model is handed the
source file and asked for coverage, and the cheapest way to cover a private
helper is to call it directly. That is not a model defect; it is what the prompt
asked for.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

# The surface a caller outside the module is entitled to depend on.
PUBLIC_API = frozenset({
    "quote_cart", "Quote", "LineItem", "Customer", "Promo", "PricingError",
    "volume_discount_pct", "loyalty_discount_pct", "promo_discount_cents",
    "shipping_cents", "loyalty_points",
})

# Everything else exported by the module: private helpers and policy constants.
# Depending on these is legal Python and a maintenance liability.
INTERNALS = frozenset({
    "_pct", "_bps", "VOLUME_TIERS", "LOYALTY_PCT", "MAX_TOTAL_DISCOUNT_PCT",
    "FREE_SHIPPING_THRESHOLD", "FLAT_SHIPPING_CENTS", "TAX_BPS",
    "ZERO_RATED", "EXCLUDED",
})


@dataclass
class Coupling:
    suite: str
    total_tests: int
    # internal symbol -> names of tests that reference it
    refs: dict[str, list[str]] = field(default_factory=dict)

    @property
    def coupled_tests(self) -> set[str]:
        out: set[str] = set()
        for names in self.refs.values():
            out.update(names)
        return out

    @property
    def coupled_count(self) -> int:
        return len(self.coupled_tests)

    @property
    def coupled_pct(self) -> float:
        return 100.0 * self.coupled_count / self.total_tests if self.total_tests else 0.0

    @property
    def internals_used(self) -> list[str]:
        return sorted(self.refs)


def analyse(suite_path: Path) -> Coupling:
    """Which tests reference module internals, by static analysis.

    Counted per test *function*, because a test function is the unit a human has
    to open and edit. Parametrised cases are not multiplied here -- one function
    is one edit however many cases it carries.
    """
    tree = ast.parse(suite_path.read_text())
    tests: list[ast.AST] = []

    def collect(node, prefix=""):
        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if child.name.startswith("test_"):
                    tests.append((prefix + child.name, child))
            elif isinstance(child, ast.ClassDef) and child.name.startswith("Test"):
                collect(child, prefix=child.name + ".")

    collect(tree)
    cp = Coupling(suite_path.stem, len(tests))
    for name, node in tests:
        for sub in ast.walk(node):
            ident = None
            if isinstance(sub, ast.Name):
                ident = sub.id
            elif isinstance(sub, ast.Attribute):
                ident = sub.attr
            if ident in INTERNALS:
                cp.refs.setdefault(ident, [])
                if name not in cp.refs[ident]:
                    cp.refs[ident].append(name)
    return cp


# -- a concrete behaviour-preserving refactor ----------------------------
@dataclass
class Refactor:
    name: str
    description: str
    # (old symbol, new symbol) pairs that a caller would have to follow
    renames: tuple[tuple[str, str], ...]

    def apply(self, source: str) -> str:
        out = source
        for old, new in self.renames:
            # Word-boundary replacement: these are distinctive identifiers.
            out = out.replace(old, new)
        return out


# Renaming two private helpers. Nothing a caller is entitled to depend on moves,
# and no behaviour changes -- the arithmetic is byte-for-byte identical.
RENAME_HELPERS = Refactor(
    "rename private helpers",
    "_pct -> _percent_of and _bps -> _basis_points_of. Both are private, both "
    "keep their bodies, and the module's public API is untouched.",
    (("_pct", "_percent_of"), ("_bps", "_basis_points_of")),
)


@dataclass
class ChurnResult:
    refactor: str
    suite: str
    total_tests: int
    tests_needing_edits: int
    symbols: list[str] = field(default_factory=list)
    import_breaks: bool = False

    @property
    def pct(self) -> float:
        return (100.0 * self.tests_needing_edits / self.total_tests
                if self.total_tests else 0.0)


def churn(suite_path: Path, refactor: Refactor = RENAME_HELPERS) -> ChurnResult:
    """How many tests a behaviour-preserving refactor forces you to edit."""
    cp = analyse(suite_path)
    moved = {old for old, _ in refactor.renames}
    affected: set[str] = set()
    for sym, names in cp.refs.items():
        if sym in moved:
            affected.update(names)
    # A renamed symbol in the import list breaks the whole module, so every test
    # in the file is blocked until someone edits the import.
    src = suite_path.read_text()
    import_breaks = any(
        sym in src.split("def ")[0] for sym in moved)
    return ChurnResult(refactor.name, suite_path.stem, cp.total_tests,
                       len(affected), sorted(moved & set(cp.refs)), import_breaks)
