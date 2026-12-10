"""Spec-derived properties, and the input space they are checked over.

The difference between this file and a test suite is where the expected answer
comes from.

A test says "for this input, the answer is 4859". Someone had to produce 4859,
and if they produced it by running the code, the test ratifies the code instead
of checking it. That is the failure mode this whole talk is about, and it is
exactly what happens when the thing writing the tests has read the
implementation.

A property says "whatever the answer is, it must satisfy this". The expected
answer is never written down, so there is nothing to copy from the code. Every
property below cites the rule in `spec/pricing_spec.md` it comes from, and none
of them were derived by reading an implementation.

That makes properties the natural verifier for generated code: they cannot
agree with a bug, because they do not know what the code does.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

# Thresholds are restated here FROM THE SPEC, deliberately as literals rather
# than imported from the implementation. Importing them would mean a property
# moves when the code moves, which is the tautology all over again.
SPEC_MAX_DISCOUNT_PCT = 20          # S6
SPEC_FREE_SHIPPING_THRESHOLD = 100_00   # S8
SPEC_ZERO_RATED = frozenset({"grocery"})     # S3
SPEC_EXCLUDED = frozenset({"giftcard"})      # S2
SPEC_GOLD = "gold"                  # S5
SPEC_TAX_RATES_BPS = {"AB": 500, "BC": 1200, "ON": 1300, "QC": 1498, "NS": 1500}

# Shrinking floor. See Case.shrink() -- a counterexample nobody believes is
# worth no more than no counterexample at all.
MIN_SHRINK_UNIT_CENTS = 1_00


@dataclass(frozen=True)
class Case:
    """One cart, expressed without reference to any implementation's types."""

    items: tuple[tuple[str, int, int, str], ...]   # sku, unit cents, qty, category
    tier: str = "none"
    province: str = "ON"
    # code, percent, min cents, max cents or None, free shipping
    promo: tuple[str, int, int, int | None, bool] | None = None

    # -- views of the cart, computed from the spec's definitions only
    @property
    def subtotal(self) -> int:
        return sum(u * q for _, u, q, _ in self.items)

    @property
    def discountable(self) -> int:
        return sum(u * q for _, u, q, c in self.items if c not in SPEC_EXCLUDED)

    @property
    def taxable_gross(self) -> int:
        return sum(u * q for _, u, q, c in self.items
                   if c not in SPEC_EXCLUDED and c not in SPEC_ZERO_RATED)

    @property
    def has_shippable(self) -> bool:
        return any(c not in SPEC_EXCLUDED for _, _, _, c in self.items)

    @property
    def giftcards_only(self) -> bool:
        return bool(self.items) and all(c in SPEC_EXCLUDED
                                        for _, _, _, c in self.items)

    def describe(self) -> str:
        lines = ", ".join(f"{s} ${u/100:.2f}x{q} ({c})"
                          for s, u, q, c in self.items)
        bits = [f"[{lines}]", f"tier={self.tier}", f"province={self.province}"]
        if self.promo:
            code, pct, mn, mx, fs = self.promo
            bits.append(f"promo={code} {pct}%"
                        + (f" min=${mn/100:.0f}" if mn else "")
                        + (f" max=${mx/100:.2f}" if mx is not None else "")
                        + (" +freeship" if fs else ""))
        return "  ".join(bits)

    def short(self) -> str:
        """A one-line cart for table display: defaults omitted."""
        lines = " + ".join(f"${u/100:,.2f}"
                           + (f"x{q}" if q > 1 else "")
                           + ("" if c == "standard" else f" {c}")
                           for _, u, q, c in self.items)
        bits = [lines]
        if self.tier != "none":
            bits.append(self.tier)
        if self.promo:
            code, pct, _, mx, fs = self.promo
            bits.append(f"{code} {pct}%" if pct else code)
        return "  ·  ".join(bits)

    def shrink(self):
        """Smaller cases that might still violate the same property.

        Used to minimise a counterexample so the report is something a reviewer
        acts on rather than closes. `MIN_SHRINK_UNIT_CENTS` is the reason this
        is not a plain numeric minimisation: an unconstrained shrinker happily
        reduces a cart to a zero-cent line item, which is mathematically a
        valid counterexample and rhetorically a useless one -- the reviewer
        dismisses it as a degenerate input and the real bug goes unfixed. The
        floor keeps the minimum recognisable as a cart somebody could place.
        """
        out = []
        if len(self.items) > 1:
            for i in range(len(self.items)):
                out.append(Case(self.items[:i] + self.items[i + 1:],
                                self.tier, self.province, self.promo))
        if self.promo is not None:
            out.append(Case(self.items, self.tier, self.province, None))
        if self.tier != "none":
            out.append(Case(self.items, "none", self.province, self.promo))
        for i, (s, u, q, c) in enumerate(self.items):
            if q > 1:
                out.append(Case(self.items[:i] + ((s, u, 1, c),)
                                + self.items[i + 1:],
                                self.tier, self.province, self.promo))
            # Round toward a whole dollar first: a counterexample at $94.00
            # reads better than the same one at $94.15 and is just as valid.
            rounded = (u // 100) * 100
            for smaller in (rounded, u // 2, u - 100, u - 1):
                if MIN_SHRINK_UNIT_CENTS <= smaller < u:
                    out.append(Case(self.items[:i] + ((s, smaller, q, c),)
                                    + self.items[i + 1:],
                                    self.tier, self.province, self.promo))
        return out


def build(mod, case: Case):
    """Price a `Case` using whichever implementation is handed in.

    Properties are implementation-agnostic by construction: the same property
    runs against the reference and against the specimen, and only the verdict
    differs.
    """
    items = [mod.LineItem(s, u, q, c) for s, u, q, c in case.items]
    cust = mod.Customer(loyalty_tier=case.tier, province=case.province)
    promo = None
    if case.promo is not None:
        code, pct, mn, mx, fs = case.promo
        promo = mod.Promo(code, percent_off=pct, min_subtotal_cents=mn,
                          max_discount_cents=mx, free_shipping=fs)
    return mod.quote_cart(items, cust, promo)


@dataclass(frozen=True)
class Property:
    pid: str
    rule: str                   # the spec rule this comes from
    statement: str
    check: Callable             # (case, quote) -> str | None   (None == holds)
    relational: bool = False    # needs more than one run to evaluate


# -- single-run invariants ------------------------------------------------
def _p1(case: Case, q) -> str | None:
    expected = q.subtotal_cents - q.discount_cents + q.shipping_cents + q.tax_cents
    if q.total_cents != expected:
        return (f"total {q.total_cents} != subtotal {q.subtotal_cents} "
                f"- discount {q.discount_cents} + shipping {q.shipping_cents} "
                f"+ tax {q.tax_cents} = {expected}")
    return None


def _p2(case: Case, q) -> str | None:
    # One cent of slack for half-up rounding at the boundary.
    ceiling = (case.discountable * SPEC_MAX_DISCOUNT_PCT) // 100 + 1
    if q.discount_cents > ceiling:
        pct = 100 * q.discount_cents / case.discountable if case.discountable else 0
        return (f"discount {q.discount_cents} is {pct:.1f}% of discountable "
                f"{case.discountable}, above the {SPEC_MAX_DISCOUNT_PCT}% cap "
                f"(ceiling {ceiling})")
    return None


def _p3(case: Case, q) -> str | None:
    post = case.discountable - q.discount_cents
    if case.has_shippable and post >= SPEC_FREE_SHIPPING_THRESHOLD \
            and q.shipping_cents != 0:
        return (f"post-discount discountable is {post} "
                f"(>= {SPEC_FREE_SHIPPING_THRESHOLD}) but shipping was charged "
                f"{q.shipping_cents}")
    if case.has_shippable and post < SPEC_FREE_SHIPPING_THRESHOLD \
            and q.shipping_cents == 0 and case.tier != SPEC_GOLD \
            and not (case.promo and case.promo[4]):
        return (f"post-discount discountable is {post} "
                f"(< {SPEC_FREE_SHIPPING_THRESHOLD}) and the customer has no "
                f"shipping waiver, but shipping was free")
    return None


def _p4(case: Case, q) -> str | None:
    if case.taxable_gross == 0 and q.tax_cents != 0:
        return (f"cart has no taxable merchandise but tax was "
                f"{q.tax_cents} cents")
    return None


def _p5(case: Case, q) -> str | None:
    net = q.subtotal_cents - q.discount_cents
    expected = (net // 100) * (2 if case.tier == SPEC_GOLD else 1)
    if q.loyalty_points != expected:
        return (f"points {q.loyalty_points} != floor(net {net} / 100)"
                f"{' x2 (gold)' if case.tier == SPEC_GOLD else ''} = {expected}")
    return None


def _p6(case: Case, q) -> str | None:
    if case.giftcards_only and q.total_cents != q.subtotal_cents:
        return (f"gift-cards-only cart: total {q.total_cents} != subtotal "
                f"{q.subtotal_cents} (discount {q.discount_cents}, shipping "
                f"{q.shipping_cents}, tax {q.tax_cents})")
    return None


def _p7(case: Case, q) -> str | None:
    for name in ("subtotal_cents", "discount_cents", "taxable_cents",
                 "shipping_cents", "tax_cents", "total_cents",
                 "loyalty_points"):
        if getattr(q, name) < 0:
            return f"{name} is negative: {getattr(q, name)}"
    return None


PROPERTIES: tuple[Property, ...] = (
    Property("P1", "S1,S8,S9",
             "total = subtotal - discount + shipping + tax", _p1),
    Property("P2", "S6",
             f"the combined discount never exceeds "
             f"{SPEC_MAX_DISCOUNT_PCT}% of the discountable subtotal", _p2),
    Property("P3", "S8",
             "shipping is free exactly when the POST-discount discountable "
             "subtotal clears the threshold", _p3),
    # Cites S9 alone: S2 and S3 define what "taxable" means, but the rule that
    # gets broken is the one about what tax applies to. Attributing a finding to
    # every rule it consulted inflates the count and sends reviewers to the
    # wrong paragraph.
    Property("P4", "S9",
             "a cart with no taxable merchandise is charged no tax", _p4),
    Property("P5", "S10",
             "points are one per whole dollar of NET, doubled for gold", _p5),
    Property("P6", "S2",
             "a gift-cards-only cart is charged exactly its subtotal", _p6),
    Property("P7", "S11", "no monetary output is ever negative", _p7),
)


# -- relational invariants -----------------------------------------------
# These need two runs to evaluate, which is why they live apart: a single
# priced cart cannot tell you whether the function is monotonic.
def check_relational(mod, case: Case) -> list[tuple[str, str, str]]:
    """P8 and P9: properties about how the answer MOVES, not what it is."""
    out: list[tuple[str, str, str]] = []
    try:
        base = build(mod, case)
    except Exception:
        return out

    # P8 (S1): adding a line never decreases the subtotal.
    bigger = Case(case.items + (("EXTRA", 1_00, 1, "standard"),),
                  case.tier, case.province, case.promo)
    try:
        b = build(mod, bigger)
        if b.subtotal_cents < base.subtotal_cents:
            out.append(("P8", "S1",
                        f"adding a $1.00 line reduced the subtotal from "
                        f"{base.subtotal_cents} to {b.subtotal_cents}"))
    except Exception:
        pass

    # P9 (S9): a higher province rate never produces less tax.
    order = sorted(SPEC_TAX_RATES_BPS, key=lambda p: SPEC_TAX_RATES_BPS[p])
    taxes = []
    for prov in order:
        try:
            taxes.append((prov, build(mod, Case(case.items, case.tier, prov,
                                                case.promo)).tax_cents))
        except Exception:
            return out
    for (lo_p, lo_t), (hi_p, hi_t) in zip(taxes, taxes[1:]):
        if hi_t < lo_t:
            out.append(("P9", "S9",
                        f"{hi_p} ({SPEC_TAX_RATES_BPS[hi_p]}bps) charged "
                        f"{hi_t} but {lo_p} ({SPEC_TAX_RATES_BPS[lo_p]}bps) "
                        f"charged {lo_t}"))
            break
    return out


def check(mod, case: Case) -> list[tuple[str, str, str]]:
    """Every property against one case. Returns (pid, rule, detail) failures."""
    try:
        q = build(mod, case)
    except Exception:
        # A refusal is a legitimate outcome (S12), not a property violation.
        return []
    out = []
    for prop in PROPERTIES:
        detail = prop.check(case, q)
        if detail:
            out.append((prop.pid, prop.rule, detail))
    out.extend(check_relational(mod, case))
    return out


def by_id() -> dict[str, Property]:
    return {p.pid: p for p in PROPERTIES}
