"""The healing engine: candidate scoring and the decision policy.

Two ideas carry the whole talk.

1. Healing is a *classifier*. It emits a decision under uncertainty, so it has a
   false-positive rate, and a false positive here is a masked regression. Any
   tool can quote you a heal rate. The number that matters is the false-heal
   rate on real bugs, and you only get it by labelling a set and measuring.

2. Tier order decides the escape rate. Score an element by what it *is* (role,
   accessible name, test id) and a removed button fails to match anything. Score
   it by where it *sits* (xpath, sibling index, class path) and a different
   button in the same slot matches perfectly. `Strategy` makes that switchable
   so the difference can be measured instead of argued about.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .dom import Document, Element, normalize
from .locator import FailureKind, Fingerprint, Locator, lcs_ratio, name_sim


# How many candidates an adjudication is allowed to consider. Bounded because a
# longer list costs tokens on every call and gives the model more near-misses to
# be distracted by, without adding candidates that could plausibly win.
SHORTLIST = 4


class Decision(str, Enum):
    HEAL = "heal"              # confident; rewrite the selector, open a PR
    ADJUDICATE = "adjudicate"  # plausible but ambiguous; ask the model
    ESCALATE = "escalate"      # not a locator problem; a human must look
    FORBIDDEN = "forbidden"    # a guardrail refused outright


@dataclass(frozen=True)
class Strategy:
    """How much to trust semantics versus structure, and where the lines are.

    SEMANTIC_FIRST is the configuration this repo argues for. STRUCTURE_FIRST is
    what a lot of self-healing tooling actually ships, because xpath proximity is
    cheap to compute and demos beautifully. The escape audit prices the
    difference.
    """

    name: str
    w_semantic: float = 0.75
    w_structural: float = 0.25
    accept: float = 0.86        # heal at or above this score
    consult: float = 0.70       # ask the model between consult and accept
    margin_min: float = 0.12    # ...and only if the winner is this far clear
    tie_epsilon: float = 0.02   # closer than this is a tie: nothing can resolve it


SEMANTIC_FIRST = Strategy("semantic-first")
STRUCTURE_FIRST = Strategy("structure-first", w_semantic=0.25, w_structural=0.75)
# A permissive variant: the "95% heal rate" setting, which is what you get by
# tuning for recall on a benign-churn corpus and never labelling a regression.
PERMISSIVE = Strategy("permissive", accept=0.55, consult=0.40, margin_min=0.0,
                      tie_epsilon=0.0)


@dataclass
class Signals:
    """Per-signal breakdown, kept so every heal can explain itself."""

    testid: float = 0.0
    role: float = 0.0
    name: float = 0.0
    text: float = 0.0
    neighbor: float = 0.0
    tag: float = 0.0
    ancestors: float = 0.0
    section: float = 0.0
    sibling: float = 0.0
    attrs: float = 0.0

    @property
    def semantic(self) -> float:
        """What the element IS. A max, not a sum: these are alternative
        identifiers, and having two of them is no better than having the best."""
        return max(
            self.testid,
            0.52 * self.role + 0.44 * self.name,
            0.74 * self.text,
            0.70 * self.neighbor * self.tag,
        )

    @property
    def structural(self) -> float:
        """Where the element SITS. A weighted sum: these genuinely accumulate."""
        return (0.40 * self.ancestors + 0.22 * self.tag + 0.16 * self.section
                + 0.12 * self.sibling + 0.10 * self.attrs)

    def top_signal(self) -> str:
        parts = {
            "test id": self.testid,
            "role + name": 0.52 * self.role + 0.44 * self.name,
            "text": 0.74 * self.text,
            "neighbour text": 0.70 * self.neighbor * self.tag,
        }
        return max(parts, key=parts.get)


@dataclass
class Candidate:
    element: Element
    signals: Signals
    score: float

    @property
    def why(self) -> str:
        return self.signals.top_signal()


def score_candidate(fp: Fingerprint, el: Element, strategy: Strategy) -> Candidate:
    """Score one element in the new DOM against the recorded fingerprint."""
    s = Signals()

    if fp.test_id and el.test_id:
        s.testid = 1.0 if fp.test_id == el.test_id else 0.0
    s.role = 1.0 if (fp.role and el.role and fp.role == el.role) else 0.0
    s.name = name_sim(fp.accessible_name, el.accessible_name)
    s.text = name_sim(fp.text, el.text)
    s.neighbor = name_sim(fp.neighbor_text, el.neighbor_text)
    s.tag = 1.0 if fp.tag == el.name else 0.0
    s.ancestors = lcs_ratio(fp.ancestor_chain, el.ancestor_chain)
    s.section = name_sim(fp.section, el.section) if fp.section else 0.0
    s.sibling = 1.0 / (1.0 + abs(fp.sibling_index - el.sibling_index))

    want, got = fp.attr_map, {k: v for k, v in el.attrs.items() if k in dict(fp.attrs) or k in
                              ("type", "name", "inputmode", "autocomplete", "href", "for")}
    if want:
        hits = sum(1 for k, v in want.items() if got.get(k) == v)
        s.attrs = hits / len(want)

    score = strategy.w_semantic * s.semantic + strategy.w_structural * s.structural
    return Candidate(el, s, round(score, 4))


def rank(fp: Fingerprint, doc: Document, strategy: Strategy = SEMANTIC_FIRST,
         limit: int = 6) -> list[Candidate]:
    """Score every plausible element and return the best few."""
    scored = [score_candidate(fp, el, strategy) for el in doc.candidates()]
    scored.sort(key=lambda c: -c.score)
    return scored[:limit]


@dataclass
class HealResult:
    locator: Locator
    kind: FailureKind
    decision: Decision
    strategy: str
    candidates: list[Candidate] = field(default_factory=list)
    chosen: Candidate | None = None
    margin: float = 0.0
    reason: str = ""
    adjudicated: bool = False
    decisive: bool = False
    tokens_in: int = 0
    tokens_out: int = 0

    @property
    def score(self) -> float:
        return self.chosen.score if self.chosen else 0.0

    @property
    def new_selector(self) -> str | None:
        """The selector a heal would write back. Test id first when there is one,
        because a heal that rewrites to another brittle path heals once and
        breaks next sprint."""
        if self.decision is not Decision.HEAL or self.chosen is None:
            return None
        el = self.chosen.element
        if el.test_id:
            for attr in ("data-testid", "data-test-id", "data-test", "data-qa", "data-cy"):
                if attr in el.attrs:
                    return f"[{attr}={el.attrs[attr]}]"
        if el.attrs.get("id"):
            return f"#{el.attrs['id']}"
        if el.role and el.accessible_name:
            return f'role={el.role}[name="{el.accessible_name}"]'
        return el.css_path


# -- hard guardrails ------------------------------------------------------
# These run before any score is looked at. They are rules, not thresholds,
# because the failures they prevent are not matters of confidence.

def _forbidden(locator: Locator, kind: FailureKind) -> str | None:
    if kind is FailureKind.ASSERTION:
        return ("assertion failures are never healable -- the element was found "
                "and the value was wrong, which is the suite working")
    if kind is FailureKind.INTERACTION:
        return ("the element resolved but refused the interaction; that is an "
                "application state problem, not a locator problem")
    if locator.fingerprint is None:
        return "no fingerprint was recorded, so there is nothing to match against"
    return None


def _semantic_drift(fp: Fingerprint, cand: Candidate) -> str | None:
    """Refuse a heal that would silently retarget a different kind of thing."""
    el = cand.element
    if fp.role and el.role and fp.role != el.role:
        return f"role changed {fp.role} -> {el.role}"
    if not el.interactable:
        return "candidate is disabled, readonly or hidden"
    # A control that lost most of its accessible name has lost its identity,
    # however well it still fits the slot.
    if fp.accessible_name and cand.signals.name < 0.40:
        return (f'accessible name drifted too far: "{fp.accessible_name}" -> '
                f'"{el.accessible_name}"')
    return None


def heal(locator: Locator, doc: Document, kind: FailureKind,
         strategy: Strategy = SEMANTIC_FIRST,
         adjudicator=None) -> HealResult:
    """Decide what to do about one broken locator."""
    blocked = _forbidden(locator, kind)
    if blocked:
        return HealResult(locator, kind, Decision.FORBIDDEN, strategy.name,
                          reason=blocked)

    fp = locator.fingerprint
    assert fp is not None
    cands = rank(fp, doc, strategy)
    res = HealResult(locator, kind, Decision.ESCALATE, strategy.name, candidates=cands)
    if not cands:
        res.reason = "no candidate elements in the new DOM"
        return res

    top = cands[0]
    runner_up = cands[1].score if len(cands) > 1 else 0.0
    res.margin = round(top.score - runner_up, 4)
    res.chosen = top

    tied = [c for c in cands if top.score - c.score <= strategy.tie_epsilon]
    if len(tied) > 1:
        # A tie means the scorer cannot separate them. Whether anything *can*
        # depends on why they tied. Candidates with distinct accessible names
        # tied on arithmetic, and a reader can still tell "Expedited (2 days)"
        # from "Express Saver (3 days)" -- that is worth a model call. Candidates
        # with the *same* name are genuinely indistinguishable, and no amount of
        # reasoning invents evidence that is not in the page. Do not pay for
        # that call.
        distinct = {normalize(c.element.accessible_name) for c in tied}
        if len(distinct) <= 1:
            res.chosen = None
            res.decision = Decision.ESCALATE
            res.reason = (f"{len(tied)} candidates tie at {top.score:.2f} and share "
                          f'the name "{tied[0].element.accessible_name}" -- nothing '
                          f"in the page separates them")
            return res
        if adjudicator is None:
            res.chosen = None
            res.decision = Decision.ESCALATE
            res.reason = (f"{len(tied)} candidates tie at {top.score:.2f} with "
                          f"different names and no adjudicator is configured")
            return res
        verdict = adjudicator(locator, fp, tied)
        res.adjudicated = True
        res.tokens_in, res.tokens_out = verdict.tokens_in, verdict.tokens_out
        if verdict.index is None:
            res.chosen = None
            res.decision = Decision.ESCALATE
            res.reason = f"model declined: {verdict.reason}"
            return res
        picked = tied[verdict.index]
        drift = _semantic_drift(fp, picked)
        if drift:
            res.chosen = None
            res.decision = Decision.ESCALATE
            res.reason = f"model chose a candidate a guardrail refuses: {drift}"
            return res
        res.chosen = picked
        res.decision = Decision.HEAL
        res.reason = f"model broke a {len(tied)}-way tie: {verdict.reason}"
        return res

    # An exact identity match is not a judgment call, so the margin rule does
    # not gate it. Margin exists to stop a *fuzzy* winner being picked over an
    # equally fuzzy runner-up; it has no business vetoing an exact test-id or an
    # exact role+accessible-name match just because the page holds similar nodes.
    decisive = top.signals.testid >= 1.0 or (
        top.signals.role >= 1.0
        and normalize(fp.accessible_name) != ""
        and normalize(fp.accessible_name) == normalize(top.element.accessible_name))
    res.decisive = decisive

    if top.score >= strategy.accept and (decisive or res.margin >= strategy.margin_min):
        drift = _semantic_drift(fp, top)
        if drift:
            res.decision = Decision.ESCALATE
            res.reason = f"score {top.score:.2f} but refused: {drift}"
            return res
        res.decision = Decision.HEAL
        res.reason = f"{top.why} matched at {top.score:.2f}, clear by {res.margin:.2f}"
        return res

    if top.score >= strategy.consult:
        if adjudicator is None:
            res.decision = Decision.ESCALATE
            res.reason = (f"score {top.score:.2f} is short of {strategy.accept:.2f} "
                          f"(margin {res.margin:.2f}) and no adjudicator is configured")
            return res
        shortlist = cands[:SHORTLIST]
        verdict = adjudicator(locator, fp, shortlist)
        res.adjudicated = True
        res.tokens_in, res.tokens_out = verdict.tokens_in, verdict.tokens_out
        if verdict.index is None:
            res.decision = Decision.ESCALATE
            res.chosen = None
            res.reason = f"model declined: {verdict.reason}"
            return res
        picked = shortlist[verdict.index]
        drift = _semantic_drift(fp, picked)
        if drift:
            res.decision = Decision.ESCALATE
            res.chosen = None
            res.reason = f"model chose a candidate a guardrail refuses: {drift}"
            return res
        res.chosen = picked
        res.decision = Decision.HEAL
        res.reason = f"model: {verdict.reason}"
        return res

    res.decision = Decision.ESCALATE
    res.chosen = None
    res.reason = (f"best candidate scored {top.score:.2f}, below the "
                  f"{strategy.consult:.2f} floor -- treat as a real failure")
    return res
