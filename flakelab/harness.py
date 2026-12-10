"""The verification harness: who is allowed to check whose work.

When most code is written by agents, review stops being the quality gate --
not because review got worse, but because the volume outran it. The gate has to
move from a human reading a diff to a machine verifying behaviour. The question
then becomes: which machine, and what is it allowed to know?

The organising principle of this file is one sentence:

    A verifier that shares the author's blind spot is not a verifier.

If the same model, with the same context, writes both the code and the tests,
the tests inherit the misunderstanding in the code. They will agree with each
other and both be wrong -- and the suite will be green, which is worse than red,
because green is what you ship on.

So each role below has an explicit *capability set*: what it may read, what it
may emit, and -- the load-bearing one -- whether it may approve. Nothing can
approve. Approval is a mechanical consequence of conditions holding, which is
the only kind of approval that cannot be talked into existence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class Reads(str, Enum):
    SPEC = "spec"
    SOURCE = "source"
    TESTS = "tests"
    NOTHING = "nothing"


class Emits(str, Enum):
    CODE = "code"
    TESTS = "tests"
    COUNTEREXAMPLES = "counterexamples"
    OBJECTIONS = "objections"
    EVIDENCE = "evidence"


@dataclass(frozen=True)
class Role:
    key: str
    name: str
    mandate: str
    reads: tuple[Reads, ...]
    emits: tuple[Emits, ...]
    may_approve: bool
    is_model: bool
    why: str

    @property
    def reads_source(self) -> bool:
        return Reads.SOURCE in self.reads


# The roster. The interesting column is `reads` -- it is the only thing that
# makes two model-driven roles genuinely different from each other.
ROLES: tuple[Role, ...] = (
    Role("author", "Author",
         "Implement the specification.",
         (Reads.SPEC, Reads.SOURCE), (Emits.CODE,), False, True,
         "Writes the code. Has every incentive to believe it is correct, which "
         "is exactly why it is not allowed to grade itself."),
    Role("spec_verifier", "Spec verifier",
         "Write tests from the specification. Never read the implementation.",
         (Reads.SPEC,), (Emits.TESTS,), False, True,
         "The read restriction IS the mechanism. A model shown the source "
         "writes tests that describe it; a model shown only the spec has to "
         "encode what the behaviour should be, because it has nothing to copy."),
    Role("adversary", "Adversary",
         "Find one input where the implementation contradicts the spec.",
         (Reads.SPEC,), (Emits.COUNTEREXAMPLES,), False, False,
         "Rewarded for a failing input, not a green suite. Searches boundaries "
         "derived from the spec, then shrinks what it finds so a human can act "
         "on it. No model involved -- this one is a search."),
    Role("property_prover", "Property prover",
         "Assert invariants that must hold for every input.",
         (Reads.SPEC,), (Emits.EVIDENCE,), False, False,
         "Never writes down an expected answer, so there is nothing to copy "
         "from the code. Catches the whole class of bugs that example-based "
         "tests walk past."),
    Role("mutation_sentinel", "Mutation sentinel",
         "Break the code on purpose and check the suite notices.",
         (Reads.SOURCE,), (Emits.EVIDENCE,), False, False,
         "The only role that is allowed to read the source, because it does "
         "not form an opinion about it -- it is arithmetic. This is what makes "
         "it un-foolable: it cannot be argued with and it has nothing to agree "
         "with."),
    Role("reviewer", "Reviewer",
         "Raise objections. May block; may never approve.",
         (Reads.SPEC, Reads.SOURCE, Reads.TESTS), (Emits.OBJECTIONS,),
         False, True,
         "Deliberately asymmetric. A model asked 'is this correct?' says yes "
         "far too often. A model asked 'what is wrong with this?' is useful. "
         "So the only button it has is the red one."),
)

ROLE_BY_KEY = {r.key: r for r in ROLES}

# Test names in the spec-derived suites carry the rule they check, so a failure
# can be attributed to a rule rather than to a line number.
_RULE_IN_NAME = re.compile(r"test_(s\d+)_", re.I)


def rule_sort_key(rule: str) -> tuple[str, int]:
    """Order rule ids numerically: S6, S8, S9, S10 -- not S10, S6, S8, S9.

    Lexical sorting of identifiers that end in numbers is a small thing that
    makes a slide look careless.
    """
    m = re.match(r"([A-Za-z]*)(\d*)", rule.strip())
    prefix, num = (m.group(1), m.group(2)) if m else (rule, "")
    return (prefix, int(num) if num else 0)


def sorted_rules(rules) -> list[str]:
    return sorted(rules, key=rule_sort_key)


@dataclass
class Finding:
    """One objection, attributed to the spec rule it violates."""

    role: str
    rule: str                  # spec rule id, or "?" when unattributable
    detail: str
    evidence: str = ""

    @property
    def attributed(self) -> bool:
        return self.rule != "?"


@dataclass
class CheckerResult:
    role: str
    ran: bool = True
    findings: list[Finding] = field(default_factory=list)
    rules_flagged: set[str] = field(default_factory=set)
    note: str = ""
    cost_hint: str = ""

    @property
    def caught_anything(self) -> bool:
        return bool(self.findings)


def rules_from_test_names(names) -> set[str]:
    """Map failing test names onto spec rules."""
    out = set()
    for n in names:
        m = _RULE_IN_NAME.search(n)
        if m:
            out.add(m.group(1).upper())
    return out


# -- independence ---------------------------------------------------------
@dataclass
class IndependencePair:
    a: str
    b: str
    overlap: float          # Jaccard over the rules each flagged
    shared: tuple[str, ...]
    only_a: tuple[str, ...]
    only_b: tuple[str, ...]

    @property
    def redundant(self) -> bool:
        return self.overlap >= 0.999


def independence(results: list[CheckerResult]) -> list[IndependencePair]:
    """How much the checkers duplicate each other.

    Independence from the *author* is what stops a bug being ratified.
    Independence from *each other* is a different property, and it is the one
    that tells you how many checks you actually have. Two verifiers that always
    agree are one verifier with a bigger invoice -- worth knowing before you
    conclude you have defence in depth.
    """
    live = [r for r in results if r.ran and r.rules_flagged]
    out: list[IndependencePair] = []
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            inter = a.rules_flagged & b.rules_flagged
            union = a.rules_flagged | b.rules_flagged
            out.append(IndependencePair(
                a.role, b.role, len(inter) / len(union) if union else 0.0,
                tuple(sorted(inter)),
                tuple(sorted(a.rules_flagged - b.rules_flagged)),
                tuple(sorted(b.rules_flagged - a.rules_flagged))))
    return sorted(out, key=lambda p: -p.overlap)


# -- the approval gate ----------------------------------------------------
@dataclass(frozen=True)
class MergePolicy:
    """What has to be true for generated code to merge.

    Every condition is mechanical. None of them is an agent's opinion, which is
    the point: an opinion can be produced on demand and a mutation score cannot.
    """

    # No counterexample may be outstanding.
    require_no_counterexamples: bool = True
    # The suite that will guard this code must demonstrably be able to fail.
    min_mutation_score: float = 60.0
    # A test that cannot fail is not a test.
    max_dead_test_pct: float = 10.0
    # Tests must not be written by anything that read the implementation.
    require_spec_blind_tests: bool = True
    # At least this many checkers must be independent of the author.
    min_independent_checkers: int = 2
    # Two checkers that always agree count as one.
    max_checker_overlap: float = 0.95


DEFAULT_MERGE_POLICY = MergePolicy()


@dataclass
class GateCondition:
    name: str
    satisfied: bool
    detail: str
    advice: str = ""
    # Advisory conditions are reported and do not block. Used for signals about
    # the health of the checker portfolio rather than about this change -- a
    # fake blocker trains people to override the gate, which costs more than
    # the signal is worth.
    advisory: bool = False


@dataclass
class MergeVerdict:
    conditions: list[GateCondition] = field(default_factory=list)

    @property
    def approved(self) -> bool:
        return all(c.satisfied for c in self.conditions if not c.advisory)

    @property
    def blockers(self) -> list[GateCondition]:
        return [c for c in self.conditions
                if not c.satisfied and not c.advisory]

    @property
    def warnings(self) -> list[GateCondition]:
        return [c for c in self.conditions if not c.satisfied and c.advisory]

    def add(self, name: str, ok: bool, detail: str, advice: str = "",
            advisory: bool = False) -> None:
        self.conditions.append(
            GateCondition(name, ok, detail, advice, advisory))


def evaluate_merge(*, counterexamples: int, mutation_score: float,
                   dead_test_pct: float, tests_were_spec_blind: bool,
                   independent_checkers: int, worst_overlap: float,
                   policy: MergePolicy = DEFAULT_MERGE_POLICY) -> MergeVerdict:
    """Decide whether generated code may merge. No agent gets a vote."""
    v = MergeVerdict()

    v.add("no outstanding counterexamples",
          counterexamples == 0 if policy.require_no_counterexamples else True,
          f"{counterexamples} spec violations with a reproducing input"
          if counterexamples else "none found",
          "each one names a rule and a cart; fix the code or change the rule")

    v.add("suite can actually fail",
          mutation_score >= policy.min_mutation_score,
          f"mutation score {mutation_score:.1f}% "
          f"(floor {policy.min_mutation_score:.0f}%)",
          "coverage is not evidence; require a detection score")

    v.add("few dead tests",
          dead_test_pct <= policy.max_dead_test_pct,
          f"{dead_test_pct:.0f}% of tests cannot fail for any single-token "
          f"defect (limit {policy.max_dead_test_pct:.0f}%)",
          "prune them; they are maintenance weight with no detection value")

    v.add("tests are spec-blind",
          tests_were_spec_blind if policy.require_spec_blind_tests else True,
          "written from the specification, implementation withheld"
          if tests_were_spec_blind
          else "written by something that had read the implementation",
          "a verifier that read the code describes the code")

    v.add("enough independent checkers",
          independent_checkers >= policy.min_independent_checkers,
          f"{independent_checkers} checker(s) independent of the author "
          f"(minimum {policy.min_independent_checkers})",
          "one check is a single point of failure")

    v.add("checkers are not duplicates",
          worst_overlap <= policy.max_checker_overlap,
          f"highest pairwise overlap {worst_overlap:.0%} "
          f"(limit {policy.max_checker_overlap:.0%})",
          "two checkers that always agree are one checker; vary what they read",
          advisory=True)

    return v


# -- guidance, for the humans ---------------------------------------------
GUIDELINES: tuple[tuple[str, str], ...] = (
    ("Never let the thing that wrote the code write its tests",
     "Not a style preference -- a measured 14 point difference in defect "
     "detection, and the difference between catching four live bugs and "
     "shipping them green."),
    ("Review the specification, not the diff",
     "The spec is small, stable and high-leverage; the diff is large, churning "
     "and mostly mechanical. Put the senior attention where it compounds."),
    ("Make approval mechanical",
     "Agents produce evidence and objections. Nothing merges because something "
     "said it looked fine."),
    ("Keep one checker that has no opinion",
     "Mutation testing cannot be reasoned with, which is the feature. Every "
     "other check is a judgement that can be confidently wrong."),
    ("Measure whether your checkers are actually different",
     "Defence in depth that all derives from one source of truth is defence in "
     "one layer, billed as several."),
    ("Write properties, not just examples",
     "An example asserts one answer and someone had to supply it. A property "
     "asserts a relationship and nobody did."),
)
