"""The application under test.

`pricing.py` is real business logic: integer-cent arithmetic, tiered discounts,
province tax rules, and a stacking cap. It is the mutation-testing target, so it
is written the way production code is written -- the boundaries are real, not
planted.

`snapshots/` holds three committed DOM snapshots of the checkout page. They are
real HTML, parsed by a real parser. v1 is the baseline the suite was recorded
against; v2 is a benign refactor; v3 contains genuine regressions.
"""
