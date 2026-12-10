"""Checkout pricing — implementation.

Generated from spec/pricing_spec.md. Clean, typed, documented, integer-cent
arithmetic throughout, and it passes every test that was written against it.

----------------------------------------------------------------------------
THIS FILE IS THE SPECIMEN, NOT THE REFERENCE.

It is what came back from asking a model to implement spec/pricing_spec.md, and
it contains four violations of that spec. They are not typos and they are not
planted to be easy -- each one is the model handling the main clause of a rule
correctly and missing a qualifier. That is the characteristic failure mode of
generated code: confidently structured, well commented, and wrong at the edge.

The four are listed in `KNOWN_VIOLATIONS` at the bottom so the harness can be
scored against ground truth. Do not read them before watching the demo; the
point is which checks find them without being told.

`app/pricing.py` is the reference implementation that satisfies the spec.
----------------------------------------------------------------------------
"""
from __future__ import annotations

from dataclasses import dataclass, field

# -- policy constants, per spec S4, S5, S6, S8, S9 ------------------------
VOLUME_TIERS: tuple[tuple[int, int], ...] = (
    (250_00, 15),
    (100_00, 10),
    (50_00, 5),
)

LOYALTY_PCT: dict[str, int] = {"none": 0, "silver": 3, "gold": 7}

MAX_TOTAL_DISCOUNT_PCT = 20

FREE_SHIPPING_THRESHOLD = 100_00
FLAT_SHIPPING_CENTS = 9_95

TAX_BPS: dict[str, int] = {
    "ON": 1300,
    "BC": 1200,
    "AB": 500,
    "QC": 1498,
    "NS": 1500,
}

ZERO_RATED = frozenset({"grocery"})
EXCLUDED = frozenset({"giftcard"})


@dataclass(frozen=True)
class LineItem:
    sku: str
    unit_cents: int
    qty: int
    category: str = "standard"

    @property
    def extended_cents(self) -> int:
        return self.unit_cents * self.qty


@dataclass(frozen=True)
class Customer:
    loyalty_tier: str = "none"
    province: str = "ON"
    years_active: int = 0


@dataclass(frozen=True)
class Promo:
    code: str
    percent_off: int = 0
    min_subtotal_cents: int = 0
    max_discount_cents: int | None = None
    free_shipping: bool = False


@dataclass(frozen=True)
class Quote:
    subtotal_cents: int
    discountable_cents: int
    discount_cents: int
    discount_pct_effective: int
    taxable_cents: int
    shipping_cents: int
    tax_cents: int
    total_cents: int
    loyalty_points: int
    applied: tuple[str, ...] = field(default_factory=tuple)


class PricingError(ValueError):
    """Raised for carts that cannot be priced."""


def _pct(amount_cents: int, percent: int) -> int:
    """Percent of an amount, rounded half-up (spec S11)."""
    return (amount_cents * percent + 50) // 100


def _bps(amount_cents: int, bps: int) -> int:
    """Basis points of an amount, rounded half-up (spec S11)."""
    return (amount_cents * bps + 5_000) // 10_000


def volume_discount_pct(discountable_cents: int) -> int:
    """Highest qualifying volume tier (spec S4)."""
    for threshold, pct in VOLUME_TIERS:
        if discountable_cents >= threshold:
            return pct
    return 0


def loyalty_discount_pct(customer: Customer) -> int:
    """Loyalty percentage; unknown tiers earn nothing (spec S5)."""
    return LOYALTY_PCT.get(customer.loyalty_tier, 0)


def promo_discount_cents(promo: Promo | None, discountable_cents: int) -> int:
    """Cash value of a promotional code (spec S7)."""
    if promo is None or promo.percent_off <= 0:
        return 0
    if discountable_cents < promo.min_subtotal_cents:
        return 0
    value = _pct(discountable_cents, promo.percent_off)
    if promo.max_discount_cents is not None:
        value = min(value, promo.max_discount_cents)
    return value


def shipping_cents(discountable_before_discount: int, customer: Customer,
                   promo: Promo | None, has_physical: bool) -> int:
    """Shipping charge, in the precedence order given by spec S8."""
    if not has_physical:
        return 0
    if customer.loyalty_tier == "gold":
        return 0
    if promo is not None and promo.free_shipping:
        return 0
    # Free over the threshold.
    if discountable_before_discount >= FREE_SHIPPING_THRESHOLD:
        return 0
    return FLAT_SHIPPING_CENTS


def loyalty_points(subtotal_cents: int, customer: Customer) -> int:
    """One point per whole dollar, doubled for gold (spec S10)."""
    points = subtotal_cents // 100
    if customer.loyalty_tier == "gold":
        points *= 2
    return points


def quote_cart(items: list[LineItem], customer: Customer,
               promo: Promo | None = None) -> Quote:
    """Price a cart according to spec/pricing_spec.md."""
    # --- S12: refusals
    if not items:
        raise PricingError("cannot price an empty cart")
    for item in items:
        if item.qty <= 0:
            raise PricingError(f"{item.sku}: quantity must be positive")
        if item.unit_cents < 0:
            raise PricingError(f"{item.sku}: price cannot be negative")

    # --- S1, S2, S3: the three views of the cart
    subtotal = sum(i.extended_cents for i in items)
    discountable = sum(i.extended_cents for i in items
                       if i.category not in EXCLUDED)
    taxable_gross = sum(i.extended_cents for i in items
                        if i.category not in EXCLUDED
                        and i.category not in ZERO_RATED)
    has_physical = any(i.category not in EXCLUDED for i in items)

    applied: list[str] = []

    # --- S4, S5: volume and loyalty, capped per S6
    volume_pct = volume_discount_pct(discountable)
    loyalty_pct = loyalty_discount_pct(customer)
    combined_pct = min(volume_pct + loyalty_pct, MAX_TOTAL_DISCOUNT_PCT)
    if volume_pct:
        applied.append(f"volume:{volume_pct}%")
    if loyalty_pct:
        applied.append(f"loyalty:{customer.loyalty_tier}:{loyalty_pct}%")
    if volume_pct + loyalty_pct > MAX_TOTAL_DISCOUNT_PCT:
        applied.append(f"capped:{MAX_TOTAL_DISCOUNT_PCT}%")

    discount = _pct(discountable, combined_pct)

    # --- S7: the promotional code, on top
    promo_value = promo_discount_cents(promo, discountable)
    if promo_value:
        applied.append(f"promo:{promo.code}")
        discount += promo_value
    if promo is not None and promo.free_shipping:
        applied.append(f"promo:{promo.code}:freeship")

    # --- S9: discount lands proportionally on the taxable share
    if discountable > 0:
        taxable_discount = (discount * taxable_gross) // discountable
    else:
        taxable_discount = 0
    taxable_after = taxable_gross - taxable_discount

    # --- S8: shipping
    ship = shipping_cents(discountable, customer, promo, has_physical)

    # --- S9: tax on goods and delivery
    rate = TAX_BPS.get(customer.province)
    if rate is None:
        raise PricingError(
            f"no tax rate configured for province {customer.province!r}")
    tax = _bps(taxable_after + ship, rate)

    net = subtotal - discount
    total = net + ship + tax
    effective_pct = (discount * 100) // discountable if discountable else 0

    return Quote(
        subtotal_cents=subtotal,
        discountable_cents=discountable,
        discount_cents=discount,
        discount_pct_effective=effective_pct,
        taxable_cents=taxable_after,
        shipping_cents=ship,
        tax_cents=tax,
        total_cents=total,
        loyalty_points=loyalty_points(subtotal, customer),
        applied=tuple(applied),
    )


# -- ground truth, for scoring the harness -------------------------------
# Each entry: the spec rule violated, and what the model actually did. The
# harness is not shown this; it is used only to grade what the harness found.
KNOWN_VIOLATIONS: tuple[tuple[str, str], ...] = (
    ("S6", "the 20% cap excludes the promo code, so totals exceed it"),
    ("S8", "free shipping judged BEFORE the discount, not after"),
    ("S9", "shipping is taxed even when nothing in the cart is"),
    ("S10", "points earned on the subtotal, not on the net"),
)

# The same four, in full, for anyone reading rather than watching.
VIOLATION_DETAIL: dict[str, str] = {
    "S6": "the 20% cap is applied to volume+loyalty only; the promotional code "
          "is added on top, so the combined discount can exceed 20%",
    "S8": "the free-shipping threshold is measured on the discountable "
          "subtotal BEFORE discounts rather than after",
    "S9": "the shipping charge is always added to the taxable base, even for a "
          "cart containing no taxable merchandise",
    "S10": "loyalty points are computed on the subtotal rather than on net "
           "(subtotal minus discount)",
}
