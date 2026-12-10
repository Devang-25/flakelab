# Checkout pricing — specification

**Status:** authoritative. When this document and the code disagree, the code is
wrong.

This is the artifact a human reviews. It is deliberately small, deliberately
stable, and deliberately free of implementation detail — because when machines
write most of the code, the thing worth a senior engineer's attention is the
statement of intent, not the diff that implements it.

Every rule has an ID. Tests and property checks cite them, so a failure points
at a rule rather than at a line number.

---

## Vocabulary

| Term | Meaning |
|---|---|
| **cents** | All money is an integer number of cents. No floating point anywhere. |
| **subtotal** | Every line in the cart, at its full price. |
| **discountable** | The part of the subtotal that a discount may apply to. |
| **taxable** | The part of the subtotal that sales tax may apply to. |
| **net** | Subtotal minus total discount. Before shipping and before tax. |

Categories: `standard`, `grocery`, `giftcard`.

---

## S1 · Subtotal

The subtotal is the sum over every line of `unit price × quantity`.

## S2 · Gift cards are outside the pricing system

A `giftcard` line:
- is **not** discountable (S4–S7 never reduce it),
- is **not** taxable (S9 never taxes it),
- does **not** make an order shippable (S8).

A cart containing nothing but gift cards is charged **exactly its subtotal** —
no discount, no shipping, no tax.

## S3 · Groceries are zero-rated, not exempt

A `grocery` line **is** discountable but is **not** taxable.

The distinction matters: a discount applies to groceries, tax does not.

## S4 · Volume discount

Based on the **discountable** subtotal:

| Discountable subtotal | Discount |
|---|---|
| at least $250.00 | 15% |
| at least $100.00 | 10% |
| at least $50.00 | 5% |
| below $50.00 | none |

The **highest qualifying** tier applies. A $300 cart receives 15%, not 5%.
Thresholds are inclusive: exactly $50.00 receives 5%.

## S5 · Loyalty discount

| Tier | Discount |
|---|---|
| `gold` | 7% |
| `silver` | 3% |
| `none` | none |

An unrecognised tier earns **nothing** and must **not** raise an error. A bad
tier string in a session should never fail a checkout.

## S6 · The stacking cap

Volume (S4), loyalty (S5) and a promotional code (S7) may all apply to the same
order.

> **The combined discount must never exceed 20% of the discountable subtotal.**

This is a cap on the **total**. A promotional code may not push the combined
discount past it, and neither may any future discount source. When the cap
binds, the order records that it bound.

## S7 · Promotional codes

A promotional code carries a percentage, an optional minimum, an optional
maximum cash value, and an optional free-shipping flag.

- It applies to the **discountable** subtotal.
- It applies **only** if the discountable subtotal is at or above its minimum.
- Its cash value is capped at its maximum, when one is set.
- A non-positive percentage contributes nothing.
- It is still subject to the overall cap in S6.

## S8 · Shipping

Evaluated in this order:

1. No shippable goods (gift cards only, per S2) → **no charge**.
2. Customer is `gold` → **free**.
3. The promotional code sets free shipping → **free**.
4. **The discountable subtotal, after every discount has been applied**, is at
   or above $100.00 → **free**.
5. Otherwise → **$9.95**.

> Rule 4 is measured **after** discounts, not before. A $105 order that receives
> 10% off lands at $94.50 and is therefore charged shipping. This is deliberate:
> the customer pays for what the order is worth, not what it was worth before
> the discount.

## S9 · Tax

Applied at the customer's province rate:

| Province | Rate |
|---|---|
| ON | 13.00% |
| BC | 12.00% |
| NS | 15.00% |
| QC | 14.98% |
| AB | 5.00% |

An unconfigured province is a refusal (S12).

The taxable base is:

- the taxable subtotal (S2, S3), reduced by the **taxable share** of the total
  discount — a discount on zero-rated groceries must not shelter taxable goods
  from tax;
- **plus** the shipping charge, **but only if the order contains taxable
  merchandise.** Shipping follows the goods: a cart of nothing but zero-rated
  groceries does not become taxable because it had to be delivered.

## S10 · Loyalty points

One point per **whole dollar of net** (S-vocabulary: subtotal minus discount).
Fractions are discarded. A `gold` customer earns **double**.

> Points are earned on what the customer actually pays for the goods — net of
> discount, before shipping and tax.

## S11 · Arithmetic

- Every monetary field is an integer number of cents.
- Percentages round **half-up**: 5% of $50.05 is 250 cents; 5% of $50.10 is 251.

## S12 · Refusals

The following are refused with an error, not priced:

- an empty cart,
- any line with a quantity of zero or less,
- any line with a negative unit price,
- a province with no configured rate (S9).

---

## Invariants

These must hold for **every** cart that prices successfully. They are checked
over generated inputs by `flakelab/properties.py`, which cites the rule IDs.

| ID | Invariant | From |
|---|---|---|
| **P1** | `total = subtotal − discount + shipping + tax` | S1, S8, S9 |
| **P2** | `discount ≤ 20% of discountable`, always | S6 |
| **P3** | post-discount discountable ≥ $100 ⟹ shipping is free | S8 |
| **P4** | no taxable merchandise ⟹ tax is zero | S2, S3, S9 |
| **P5** | `points = ⌊net/100⌋`, doubled for gold | S10 |
| **P6** | gift-cards-only ⟹ `total = subtotal` | S2 |
| **P7** | every monetary output is ≥ 0 | S11 |
| **P8** | adding a line never decreases the subtotal | S1 |
| **P9** | a higher province rate never produces less tax | S9 |

---

## Change control

Changing a rule here is a product decision and needs a human.
Changing the code to match a rule is an implementation detail and does not.

That asymmetry is the whole point of keeping this file.
