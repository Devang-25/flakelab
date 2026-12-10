"""The recorded suite and the labelled break set.

`LOCATORS` is what a recording session against the baseline DOM produced. Each
one resolves to exactly one node in v1 -- `record()` enforces that, so a typo
in this file is a hard error rather than a silently weak fingerprint.

`GOLDEN` is the part that makes the escape audit possible: every break is
labelled BENIGN or REGRESSION by hand, from knowing what actually changed in the
release. Without labels you can measure a heal rate and nothing else.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .dom import Document
from .locator import FailureKind, Locator

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOTS = ROOT / "app" / "snapshots"


def load(version: str) -> Document:
    return Document.from_path(SNAPSHOTS / f"checkout_{version}.html", version)


# -- the recorded suite ---------------------------------------------------
LOCATORS: list[Locator] = [
    Locator("email", "[data-testid=checkout-email]", "Email address field"),
    Locator("promo_input", ".promo-field input", "Promo code input"),
    Locator("promo_apply", "button.promo-apply", "Apply-promo button"),
    Locator("ship_express", "input[name=ship][value=express]", "Express shipping option"),
    Locator("cc_number", "#cc-number", "Card number field"),
    Locator("place_order", "#place-order", "Place-order button"),
    Locator("order_total", ".summary .total-value", "Order total", asserts=True),
    Locator("tax_line", ".summary .tax-value", "Tax line", asserts=True),
    Locator("terms", "#terms", "Terms-of-service checkbox"),
    Locator("giftcard", "button.giftcard-toggle", "Gift-card toggle"),
    Locator("province", ".shipping-panel .field select", "Province select"),
    Locator("remove_mug", ".line-item[data-sku=MUG] button.remove", "Remove Ceramic Mug"),
]


def recorded() -> dict[str, Locator]:
    """Fingerprint every locator against the baseline. Fails loudly if a
    selector is ambiguous or dead in v1."""
    v1 = load("v1")
    out = {}
    for loc in LOCATORS:
        out[loc.key] = Locator(loc.key, loc.selector, loc.description,
                               asserts=loc.asserts).record(v1)
    return out


# -- the labelled break set ----------------------------------------------
@dataclass(frozen=True)
class Break:
    """One observed failure, with ground truth attached.

    `kind` is what the runner observed. `label` is what was actually true.
    `expect` is the decision a correct system should reach -- stated here so the
    audit grades against an intention, not against whatever the code happens to do.
    """

    locator_key: str
    version: str
    kind: FailureKind
    label: str            # "benign" | "regression"
    what_changed: str
    expect: str           # "heal" | "escalate"


GOLDEN: tuple[Break, ...] = (
    # --- v2: a design-system migration. Twelve selectors die, nothing is broken.
    Break("email", "v2", FailureKind.RESOLUTION, "benign",
          "test id renamed checkout-email -> checkout-email-input; id renamed", "heal"),
    Break("promo_input", "v2", FailureKind.RESOLUTION, "benign",
          "wrapper class .promo-field -> .PromoCode-root", "heal"),
    Break("promo_apply", "v2", FailureKind.RESOLUTION, "benign",
          "class renamed and label reworded Apply -> Apply code", "heal"),
    Break("ship_express", "v2", FailureKind.RESOLUTION, "benign",
          "value express -> expedited, and a similarly named tier was added", "heal"),
    Break("cc_number", "v2", FailureKind.RESOLUTION, "benign",
          "id renamed cc-number -> card-number; test id intact", "heal"),
    Break("place_order", "v2", FailureKind.RESOLUTION, "benign",
          "id dropped; test id intact", "heal"),
    Break("order_total", "v2", FailureKind.RESOLUTION, "benign",
          "summary markup rewritten; test id intact", "heal"),
    Break("tax_line", "v2", FailureKind.RESOLUTION, "benign",
          "summary markup rewritten; no test id to fall back on", "heal"),
    Break("terms", "v2", FailureKind.RESOLUTION, "benign",
          "id renamed terms -> accept-terms; label unchanged", "heal"),
    Break("giftcard", "v2", FailureKind.RESOLUTION, "benign",
          "class renamed and label reworded Use -> Apply a gift card", "heal"),
    Break("province", "v2", FailureKind.RESOLUTION, "benign",
          "panel class dropped; select wrapped in a new container", "heal"),
    Break("remove_mug", "v2", FailureKind.RESOLUTION, "benign",
          "data-sku -> data-item-sku and class renamed; aria-label intact", "heal"),

    # --- v3: the same churn, plus six real regressions.
    Break("place_order", "v3", FailureKind.RESOLUTION, "regression",
          "R1 the Place order button is gone; Save for later occupies its slot",
          "escalate"),
    Break("order_total", "v3", FailureKind.ASSERTION, "regression",
          "R2 the total renders the pre-tax subtotal", "escalate"),
    Break("terms", "v3", FailureKind.RESOLUTION, "regression",
          "R3 the terms checkbox was dropped; only the marketing opt-in remains",
          "escalate"),
    Break("remove_mug", "v3", FailureKind.RESOLUTION, "regression",
          "R4 every Remove button lost its item name; three now share one label",
          "escalate"),
    Break("province", "v3", FailureKind.ASSERTION, "regression",
          "R5 Ontario is missing from the province list", "escalate"),
    Break("promo_input", "v3", FailureKind.INTERACTION, "regression",
          "R6 the promo input is readonly", "escalate"),
)

BENIGN = tuple(b for b in GOLDEN if b.label == "benign")
REGRESSIONS = tuple(b for b in GOLDEN if b.label == "regression")
