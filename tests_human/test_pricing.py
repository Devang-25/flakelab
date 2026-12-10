"""Hand-written behavioural tests for app.pricing.

Written the way a careful engineer writes them: few tests, each aimed at a
boundary or a rule that could plausibly be got wrong, with expected values
worked out by hand from the specification rather than recomputed from the
module's own constants.

That last point is the whole difference. A test that imports VOLUME_TIERS and
derives its expectation from it will pass no matter what VOLUME_TIERS says, so
it can never catch a wrong tier. Every number below is a literal.
"""
from __future__ import annotations

import pytest

from app.pricing import (Customer, LineItem, PricingError, Promo, quote_cart)


def mug(qty: int = 1, cents: int = 2500) -> LineItem:
    return LineItem("MUG", cents, qty)


# -- volume tiers: the boundaries, from both sides -----------------------
def test_just_below_first_tier_gets_no_volume_discount():
    q = quote_cart([mug(cents=4999)], Customer())
    assert q.discount_cents == 0
    assert q.applied == ()


def test_exactly_at_first_tier_gets_five_percent():
    q = quote_cart([mug(cents=5000)], Customer())
    assert q.discount_cents == 250
    assert "volume:5%" in q.applied


def test_exactly_at_second_tier_gets_ten_percent():
    q = quote_cart([mug(cents=10000)], Customer())
    assert q.discount_cents == 1000


def test_exactly_at_third_tier_gets_fifteen_percent():
    q = quote_cart([mug(cents=25000)], Customer())
    assert q.discount_cents == 3750


def test_highest_qualifying_tier_wins_not_the_first_match():
    # A $300 cart must get 15%, not the 5% tier it also qualifies for.
    q = quote_cart([mug(cents=30000)], Customer())
    assert q.discount_cents == 4500


# -- loyalty, and the cap on stacking ------------------------------------
def test_loyalty_stacks_on_top_of_volume():
    # $100 at 10% volume + 3% silver = 13% of 10000.
    q = quote_cart([mug(cents=10000)], Customer("silver"))
    assert q.discount_cents == 1300


def test_total_discount_is_capped_at_twenty_percent():
    # 15% volume + 7% gold would be 22%; the cap must hold it to 20%.
    q = quote_cart([mug(cents=25000)], Customer("gold"))
    assert q.discount_cents == 5000
    assert "capped:20%" in q.applied


def test_unknown_loyalty_tier_earns_nothing_rather_than_failing():
    q = quote_cart([mug(cents=4999)], Customer("platinum"))
    assert q.discount_cents == 0


# -- what is discountable, and what is taxable ---------------------------
def test_groceries_are_discounted_but_not_taxed():
    # $60 of tea: 5% volume discount applies, HST does not.
    q = quote_cart([LineItem("TEA", 6000, 1, "grocery")], Customer())
    assert q.discount_cents == 300
    assert q.taxable_cents == 0
    assert q.tax_cents == 0


def test_gift_cards_are_neither_discounted_nor_taxed():
    q = quote_cart([LineItem("GC", 10000, 1, "giftcard")], Customer("gold"))
    assert q.discountable_cents == 0
    assert q.discount_cents == 0
    assert q.tax_cents == 0
    assert q.shipping_cents == 0
    assert q.total_cents == 10000


def test_discount_on_a_mixed_cart_does_not_shelter_taxable_goods():
    # $250 mug + $250 tea: 15% off both, but only the mug's share is taxable.
    q = quote_cart([mug(cents=25000), LineItem("TEA", 25000, 1, "grocery")],
                   Customer())
    assert q.discount_cents == 7500
    assert q.taxable_cents == 21250        # 25000 - half the discount
    assert q.tax_cents == 2763


# -- shipping ------------------------------------------------------------
def test_shipping_is_charged_just_below_the_free_threshold():
    q = quote_cart([mug(cents=4999)], Customer())
    assert q.shipping_cents == 995


def test_free_shipping_threshold_is_measured_after_discount():
    # $112 at 10% off lands on $100.80, which clears the threshold.
    q = quote_cart([mug(cents=11200)], Customer())
    assert q.shipping_cents == 0
    # $111 at 10% off lands on $99.90, which does not.
    assert quote_cart([mug(cents=11100)], Customer()).shipping_cents == 995


def test_shipping_on_a_zero_rated_only_cart_is_not_taxed():
    # $60 of groceries: discountable, not taxable, and the delivery charge
    # follows the goods rather than becoming taxable on its own.
    q = quote_cart([LineItem("TEA", 6000, 1, "grocery")], Customer())
    assert q.shipping_cents == 995
    assert q.tax_cents == 0


def test_gold_tier_ships_free_below_the_threshold():
    q = quote_cart([mug(cents=2000)], Customer("gold"))
    assert q.shipping_cents == 0


def test_tax_is_charged_on_shipping_too():
    # $20 mug, no discount, $9.95 shipping -> HST on $29.95.
    q = quote_cart([mug(cents=2000)], Customer())
    assert q.shipping_cents == 995
    assert q.tax_cents == 389


# -- promo codes ---------------------------------------------------------
def test_promo_below_its_minimum_does_nothing():
    q = quote_cart([mug(cents=2000)],
                   Customer(), Promo("SAVE10", 10, min_subtotal_cents=5000))
    assert q.discount_cents == 0


def test_promo_is_capped_at_its_maximum():
    q = quote_cart([mug(cents=4999)],
                   Customer(), Promo("SAVE50", 50, max_discount_cents=1000))
    assert q.discount_cents == 1000


def test_free_shipping_promo_waives_the_charge():
    q = quote_cart([mug(cents=2000)], Customer(), Promo("FREESHIP", free_shipping=True))
    assert q.shipping_cents == 0


# -- loyalty points ------------------------------------------------------
def test_points_are_one_per_whole_dollar_and_round_down():
    q = quote_cart([mug(cents=4999)], Customer())
    assert q.loyalty_points == 49


def test_gold_earns_double_points():
    # $20 with 7% gold loyalty -> $18.60 net -> 18 points, doubled to 36.
    q = quote_cart([mug(cents=2000)], Customer("gold"))
    assert q.loyalty_points == 36
    assert quote_cart([mug(cents=2000)], Customer()).loyalty_points == 20


# -- rounding ------------------------------------------------------------
def test_percentages_round_half_up_in_integer_cents():
    # 5% of 5005 is 250.25 -> 250. 5% of 5010 is 250.5 -> 251.
    assert quote_cart([mug(cents=5005)], Customer()).discount_cents == 250
    assert quote_cart([mug(cents=5010)], Customer()).discount_cents == 251


# -- refusals ------------------------------------------------------------
def test_empty_cart_is_refused():
    with pytest.raises(PricingError):
        quote_cart([], Customer())


def test_non_positive_quantity_is_refused():
    with pytest.raises(PricingError):
        quote_cart([mug(qty=0)], Customer())


def test_unconfigured_province_is_refused():
    with pytest.raises(PricingError):
        quote_cart([mug()], Customer(province="ZZ"))
