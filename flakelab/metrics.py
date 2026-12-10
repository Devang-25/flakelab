"""Confusion matrices and the scorecard.

Kept separate because the arithmetic of a classifier is the same whether the
classifier is a healer or a triage rule, and because naming the four cells
forces the awkward one to be reported. Most self-healing numbers you will see
quoted are recall with the false-positive cell left off the slide.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Confusion:
    """Healing, scored as the classifier it is.

    true_heal    benign break, healed            -- the win
    missed_heal  benign break, escalated         -- costs a human some minutes
    escape       REAL regression, healed         -- a masked bug
    caught       real regression, escalated      -- the suite doing its job
    """

    true_heal: int = 0
    missed_heal: int = 0
    escape: int = 0
    caught: int = 0

    @property
    def benign(self) -> int:
        return self.true_heal + self.missed_heal

    @property
    def regressions(self) -> int:
        return self.escape + self.caught

    @property
    def heal_rate(self) -> float:
        """The number every vendor quotes."""
        return 100.0 * self.true_heal / self.benign if self.benign else 0.0

    @property
    def escape_rate(self) -> float:
        """The number that decides whether the suite still works."""
        return 100.0 * self.escape / self.regressions if self.regressions else 0.0

    @property
    def precision(self) -> float:
        healed = self.true_heal + self.escape
        return 100.0 * self.true_heal / healed if healed else 0.0

    @property
    def safe(self) -> bool:
        return self.escape == 0

    def add(self, benign: bool, healed: bool) -> None:
        if benign:
            if healed:
                self.true_heal += 1
            else:
                self.missed_heal += 1
        else:
            if healed:
                self.escape += 1
            else:
                self.caught += 1
