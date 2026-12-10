"""The adversary: an agent whose only job is to find a failing input.

Most generated tests are optimistic. They are rewarded for producing a green
suite, so they describe what the code does and then agree with it. This one is
rewarded for the opposite -- it is looking for a cart where the implementation
contradicts the specification, and it has succeeded only when it finds one.

Two design decisions do most of the work.

**Boundaries come from the spec, not the code.** Random carts almost never land
on a tier edge or in the narrow window where a shipping rule is wrong, so the
search is biased toward values derived from `spec/pricing_spec.md`: each
threshold, one cent either side of it, and the values that make a discount land
exactly on a rounding boundary. Deriving them from the implementation instead
would mean the adversary inherits the author's blind spot, which is the thing
the harness exists to prevent.

**Counterexamples are shrunk.** The first failing cart a search finds is usually
a mess of five line items and a promotional code. A reviewer needs the smallest
cart that still fails, so once a violation is found the search minimises it
before reporting. This is ordinary property-based-testing machinery and it is
the difference between a finding someone acts on and a finding someone closes.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .properties import (SPEC_FREE_SHIPPING_THRESHOLD, SPEC_TAX_RATES_BPS,
                         Case, check)

# Boundary values read off the specification: the volume tiers (S4), the
# free-shipping threshold (S8), and a few rounding edges (S11).
SPEC_BOUNDARIES: tuple[int, ...] = (
    1_00, 9_99, 10_00,
    49_99, 50_00, 50_01,
    50_05, 50_10,                      # half-up rounding edges
    99_99, 100_00, 100_01,
    104_99, 105_00,                    # just above the threshold pre-discount
    111_00, 111_12, 112_00,            # lands on the threshold POST-discount
    249_99, 250_00, 250_01,
    300_00, 500_00,
)

CATEGORIES = ("standard", "standard", "standard", "grocery", "giftcard")
TIERS = ("none", "none", "silver", "gold", "platinum")
PROVINCES = tuple(SPEC_TAX_RATES_BPS)

PROMOS: tuple[tuple[str, int, int, int | None, bool] | None, ...] = (
    None, None,
    ("SAVE10", 10, 0, None, False),
    ("SAVE25", 25, 0, None, False),
    ("SAVE50", 50, 0, 10_00, False),
    ("BIG", 15, 50_00, None, False),
    ("FREESHIP", 0, 0, None, True),
    ("STACK", 10, 0, None, True),
)


@dataclass
class Counterexample:
    pid: str
    rule: str
    detail: str
    case: Case
    shrink_steps: int = 0

    @property
    def headline(self) -> str:
        return f"{self.pid} (spec {self.rule})"


@dataclass
class SearchReport:
    cases_tried: int = 0
    violations: list[Counterexample] = field(default_factory=list)
    properties_checked: int = 0
    seconds: float = 0.0

    @property
    def rules_violated(self) -> list[str]:
        seen: list[str] = []
        for v in self.violations:
            for r in v.rule.split(","):
                if r not in seen:
                    seen.append(r)
        return seen

    @property
    def clean(self) -> bool:
        return not self.violations


def _random_case(rng: random.Random) -> Case:
    """One cart, weighted toward spec boundaries rather than uniform."""
    n = rng.choice((1, 1, 2, 2, 3))
    items = []
    for i in range(n):
        # Most of the time pick a boundary value; occasionally go off-grid so
        # the search is not purely a boundary enumeration.
        if rng.random() < 0.78:
            unit = rng.choice(SPEC_BOUNDARIES)
        else:
            unit = rng.randint(1_00, 400_00)
        items.append((f"SKU{i}", unit, rng.choice((1, 1, 1, 2, 3)),
                      rng.choice(CATEGORIES)))
    return Case(tuple(items), rng.choice(TIERS), rng.choice(PROVINCES),
                rng.choice(PROMOS))


def _shrink(mod, case: Case, pid: str) -> tuple[Case, int]:
    """Minimise a failing case while it still fails the same property."""
    current, steps = case, 0
    improved = True
    while improved and steps < 120:
        improved = False
        for candidate in current.shrink():
            if any(p == pid for p, _, _ in check(mod, candidate)):
                current, improved = candidate, True
                steps += 1
                break
    return current, steps


def search(mod, budget: int = 4000, seed: int = 20261207,
           stop_after: int | None = None) -> SearchReport:
    """Hunt for carts where `mod` contradicts the specification.

    One counterexample per property is enough -- a reviewer needs to know
    *which rule* is broken and see one clear instance, not two hundred
    instances of the same bug.
    """
    import time

    from .properties import PROPERTIES

    t0 = time.perf_counter()
    rng = random.Random(seed)
    rep = SearchReport(properties_checked=len(PROPERTIES) + 2)
    found: dict[str, Counterexample] = {}

    for _ in range(budget):
        rep.cases_tried += 1
        case = _random_case(rng)
        for pid, rule, detail in check(mod, case):
            if pid in found:
                continue
            small, steps = _shrink(mod, case, pid)
            # Re-derive the detail against the shrunk case so the message
            # describes the cart actually being shown.
            fresh = [d for p, _, d in check(mod, small) if p == pid]
            found[pid] = Counterexample(pid, rule,
                                        fresh[0] if fresh else detail,
                                        small, steps)
        if stop_after is not None and len(found) >= stop_after:
            break

    rep.violations = [found[k] for k in sorted(found)]
    rep.seconds = time.perf_counter() - t0
    return rep


def differential(ref_mod, spec_mod, budget: int = 2000,
                 seed: int = 20261207) -> list[tuple[Case, str, int, int]]:
    """Where two implementations of one spec disagree.

    Useful when a reference exists, and a reminder of its limit: a differential
    check tells you the two differ, never which one is right. Only the spec can
    say that, which is why the property search above is the primary instrument
    and this is the supporting one.
    """
    rng = random.Random(seed)
    out: list[tuple[Case, str, int, int]] = []
    fields = ("discount_cents", "shipping_cents", "tax_cents",
              "loyalty_points", "total_cents")
    for _ in range(budget):
        case = _random_case(rng)
        from .properties import build
        try:
            a = build(ref_mod, case)
            b = build(spec_mod, case)
        except Exception:
            continue
        for f in fields:
            if getattr(a, f) != getattr(b, f):
                out.append((case, f, getattr(a, f), getattr(b, f)))
                break
    return out
