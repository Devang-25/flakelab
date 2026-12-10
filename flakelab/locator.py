"""Locators and the fingerprints recorded alongside them.

A selector is a *query*. A fingerprint is a *description of the thing the query
was pointing at when it worked. Healing is only possible because the second
exists; a tool that stores selectors alone has nothing to match against and can
do no better than guess.

Fingerprints are captured once, against the baseline DOM, and committed. That is
the whole mechanism: record what you meant, so that later you can tell a moved
element from a missing one.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from enum import Enum

from .dom import Document, Element, normalize, tokens

# Attributes stable enough to carry signal across a refactor. Classes are
# excluded on purpose -- they are precisely what gets rewritten.
STABLE_ATTRS = ("type", "name", "inputmode", "autocomplete", "href", "for")


class FailureKind(str, Enum):
    """Why a step failed. This is the single most important distinction here.

    RESOLUTION  the selector matched nothing -- a locator may be at fault, so
                healing is *permitted* (not guaranteed).
    AMBIGUOUS   the selector matched more than one node.
    INTERACTION the element resolved but refused the interaction (disabled,
                readonly, obscured).
    ASSERTION   the element resolved, the interaction worked, and the value was
                wrong.

    Only RESOLUTION and AMBIGUOUS are ever healable. An ASSERTION failure is the
    suite doing its job; healing one would be forging a green build.
    """

    RESOLUTION = "resolution"
    AMBIGUOUS = "ambiguous"
    INTERACTION = "interaction"
    ASSERTION = "assertion"


def name_sim(original: str, candidate: str) -> float:
    """Similarity of a candidate's name to the one we recorded.

    Asymmetric by design: the denominator for containment is the *original's*
    token count, because the original is the specification. "Apply" surviving as
    "Apply code" is a rename (1.0); "Remove Ceramic Mug" collapsing to "Remove"
    has lost two thirds of what identified it (0.33), and must not score as a
    clean match just because the remaining word happens to fit.
    """
    a, b = normalize(original), normalize(candidate)
    if not a and not b:
        return 0.0
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    ta, tb = tokens(a), tokens(b)
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    shared = len(ta & tb)
    # Recall: how much of what we recorded survived. Precision: how much of the
    # candidate is actually the thing we wanted. Both matter -- measuring recall
    # alone makes a one-word name match every longer name that contains it, so
    # "Apply" scores a perfect hit against "Apply a gift card".
    recall = shared / len(ta) if ta else 0.0
    precision = shared / len(tb) if tb else 0.0
    f1 = (2 * recall * precision / (recall + precision)) if (recall + precision) else 0.0
    return max(ratio, f1)


def lcs_ratio(a: tuple[str, ...], b: tuple[str, ...]) -> float:
    """Longest-common-subsequence overlap of two ancestor chains."""
    if not a:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b)
    matched = sum(block.size for block in sm.get_matching_blocks())
    return min(1.0, matched / len(a))


@dataclass(frozen=True)
class Fingerprint:
    """Everything recorded about a target at record time."""

    tag: str
    role: str | None
    accessible_name: str
    test_id: str | None
    text: str
    section: str
    neighbor_text: str
    ancestor_chain: tuple[str, ...]
    sibling_index: int
    attrs: tuple[tuple[str, str], ...]
    css_path: str

    @classmethod
    def of(cls, el: Element) -> "Fingerprint":
        return cls(
            tag=el.name,
            role=el.role,
            accessible_name=el.accessible_name,
            test_id=el.test_id,
            text=el.text,
            section=el.section,
            neighbor_text=el.neighbor_text,
            ancestor_chain=el.ancestor_chain,
            sibling_index=el.sibling_index,
            attrs=tuple(sorted((k, v) for k, v in el.attrs.items()
                               if k in STABLE_ATTRS)),
            css_path=el.css_path,
        )

    @property
    def attr_map(self) -> dict[str, str]:
        return dict(self.attrs)

    def summary(self) -> str:
        bits = []
        if self.test_id:
            bits.append(f"testid={self.test_id}")
        if self.role:
            bits.append(f"role={self.role}")
        if self.accessible_name:
            bits.append(f'name="{self.accessible_name}"')
        return "  ".join(bits) or f"<{self.tag}>"


@dataclass
class Locator:
    """A named selector plus the fingerprint of what it used to resolve to."""

    key: str
    selector: str
    description: str = ""
    fingerprint: Fingerprint | None = None
    # Whether this step's purpose is to read a value rather than act on one.
    asserts: bool = False

    def resolve(self, doc: Document) -> list[Element]:
        return doc.select(self.selector)

    def record(self, doc: Document) -> "Locator":
        """Capture the fingerprint against a baseline document."""
        found = self.resolve(doc)
        if len(found) != 1:
            raise ValueError(
                f"{self.key}: selector {self.selector!r} matched {len(found)} "
                f"nodes in {doc.label}; a fingerprint needs exactly one")
        self.fingerprint = Fingerprint.of(found[0])
        return self


@dataclass
class Step:
    """One recorded interaction in a test. The unit the healer operates on."""

    locator: Locator
    action: str                      # fill | click | select | expect_text
    value: str | None = None
    expected: str | None = None
    test: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)
