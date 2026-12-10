"""Checkout pricing for the storefront under test.

All money is integer cents. No floats touch a total -- that is not a style
preference, it is the reason the rounding tests below are stable.

The rules encoded here are the ones that actually generate edge cases in a real
checkout: tiered volume discounts, loyalty on top of them, a cap on how much
total discount may stack, zero-rated groceries, gift cards that are neither
discountable nor taxable, and a free-shipping threshold that is evaluated
against the *taxable* subtotal rather than the cart total.

This module is the mutation-testing target. Every boundary in it is a boundary a
real pricing bug has lived on.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# -- policy constants -----------------------------------------------------
# Volume discount tiers, as (minimum subtotal in cents, discount percent).
# Evaluated highest-first, so a $2,500 cart gets 15% and not 5%.
VOLUME_TIERS: tuple[tuple[int, int], ...] = (
    (250_00, 15),
    (100_00, 10),
    (50_00, 5),
)

LOYALTY_PCT: dict[str, int] = {"none": 0, "silver": 3, "gold": 7}

# No combination of volume + loyalty + promo may exceed this.
MAX_TOTAL_DISCOUNT_PCT = 20

# Free shipping at or above this taxable subtotal, measured AFTER discounts.
FREE_SHIPPING_THRESHOLD = 100_00
FLAT_SHIPPING_CENTS = 9_95

# Combined sales tax by province, in basis points (1300 = 13.00%).
TAX_BPS: dict[str, int] = {
    "ON": 1300,
    "BC": 1200,
    "AB": 500,
    "QC": 1498,
    "NS": 1500,
}

# Categories that are zero-rated: no tax, but still discountable.
ZERO_RATED = frozenset({"grocery"})

# Categories that are neither discountable nor taxable.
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
    """The priced cart. Every field is in integer cents except the rates."""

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
    """Raised for carts that cannot be priced at all."""


def _pct(amount_cents: int, percent: int) -> int:
    """Percent of an amount, rounded half-up, in integer cents."""
    return (amount_cents * percent + 50) // 100


def _bps(amount_cents: int, bps: int) -> int:
    """Basis points of an amount, rounded half-up, in integer cents."""
    return (amount_cents * bps + 5_000) // 10_000


def volume_discount_pct(discountable_cents: int) -> int:
    """The volume tier a cart qualifies for, by discountable subtotal."""
    for threshold, pct in VOLUME_TIERS:
        if discountable_cents >= threshold:
            return pct
    return 0


def loyalty_discount_pct(customer: Customer) -> int:
    """Loyalty percentage for a customer.

    Unknown tiers earn nothing rather than raising: a bad tier string in the
    session should not fail a checkout.
    """
    return LOYALTY_PCT.get(customer.loyalty_tier, 0)


def promo_discount_cents(promo: Promo | None, discountable_cents: int) -> int:
    """Cash value of a promo code against a discountable subtotal."""
    if promo is None:
        return 0
    if promo.percent_off <= 0:
        return 0
    if discountable_cents < promo.min_subtotal_cents:
        return 0
    raw = _pct(discountable_cents, promo.percent_off)
    if promo.max_discount_cents is not None and raw > promo.max_discount_cents:
        return promo.max_discount_cents
    return raw


def shipping_cents(taxable_after_discount: int, customer: Customer,
                   promo: Promo | None, has_physical: bool) -> int:
    """Shipping charge.

    Gift-card-only orders ship nothing. Gold tier and a free-shipping promo both
    waive the charge. Otherwise it is free at or above the threshold.
    """
    if not has_physical:
        return 0
    if customer.loyalty_tier == "gold":
        return 0
    if promo is not None and promo.free_shipping:
        return 0
    if taxable_after_discount >= FREE_SHIPPING_THRESHOLD:
        return 0
    return FLAT_SHIPPING_CENTS


def loyalty_points(net_pre_tax_cents: int, customer: Customer) -> int:
    """One point per whole dollar of post-discount, pre-tax spend. Gold earns 2x."""
    points = net_pre_tax_cents // 100
    if customer.loyalty_tier == "gold":
        points *= 2
    return points


def quote_cart(items: list[LineItem], customer: Customer,
               promo: Promo | None = None) -> Quote:
    """Price a cart. The single entry point the UI and the tests both use."""
    if not items:
        raise PricingError("cannot price an empty cart")
    for it in items:
        if it.qty <= 0:
            raise PricingError(f"{it.sku}: quantity must be positive")
        if it.unit_cents < 0:
            raise PricingError(f"{it.sku}: price cannot be negative")

    subtotal = sum(it.extended_cents for it in items)
    discountable = sum(it.extended_cents for it in items
                       if it.category not in EXCLUDED)
    taxable_gross = sum(it.extended_cents for it in items
                        if it.category not in EXCLUDED
                        and it.category not in ZERO_RATED)
    has_physical = any(it.category not in EXCLUDED for it in items)

    applied: list[str] = []

    vol_pct = volume_discount_pct(discountable)
    loy_pct = loyalty_discount_pct(customer)
    stacked_pct = vol_pct + loy_pct
    capped = stacked_pct > MAX_TOTAL_DISCOUNT_PCT
    if capped:
        stacked_pct = MAX_TOTAL_DISCOUNT_PCT
    if vol_pct:
        applied.append(f"volume:{vol_pct}%")
    if loy_pct:
        applied.append(f"loyalty:{customer.loyalty_tier}:{loy_pct}%")

    if capped:
        applied.append(f"capped:{MAX_TOTAL_DISCOUNT_PCT}%")

    discount = _pct(discountable, stacked_pct)

    promo_value = promo_discount_cents(promo, discountable)
    if promo_value:
        applied.append(f"promo:{promo.code}")
    discount += promo_value

    # The cap is on the total, so a promo cannot push past it either.
    ceiling = _pct(discountable, MAX_TOTAL_DISCOUNT_PCT)
    if discount > ceiling:
        discount = ceiling
        if not capped:
            applied.append(f"capped:{MAX_TOTAL_DISCOUNT_PCT}%")

    if promo is not None and promo.free_shipping:
        applied.append(f"promo:{promo.code}:freeship")

    # Discount lands proportionally on the taxable share of the discountable
    # subtotal: discounting a zero-rated grocery must not shelter taxable goods.
    if discountable > 0:
        taxable_discount = (discount * taxable_gross) // discountable
    else:
        taxable_discount = 0
    taxable_after = taxable_gross - taxable_discount

    ship = shipping_cents(discountable - discount, customer, promo, has_physical)

    rate = TAX_BPS.get(customer.province)
    if rate is None:
        raise PricingError(f"no tax rate configured for province {customer.province!r}")
    # Shipping follows the goods: a cart of nothing but zero-rated groceries
    # does not become taxable because it had to be delivered.
    taxable_base = taxable_after + (ship if taxable_gross > 0 else 0)
    tax = _bps(taxable_base, rate)

    net_pre_tax = subtotal - discount
    total = net_pre_tax + ship + tax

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
        loyalty_points=loyalty_points(net_pre_tax, customer),
        applied=tuple(applied),
    )
