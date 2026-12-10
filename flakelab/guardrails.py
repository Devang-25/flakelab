"""The CI policy that makes any of this safe to turn on.

Thresholds decide individual heals. Policy decides whether the *run* is
trustworthy at all, and that is a different question. A run in which four
selectors drifted is a normal Tuesday. A run in which eighty drifted is a
design-system migration, and auto-healing it one selector at a time produces a
green build that nobody reviewed and a suite that no longer tests what anyone
thinks it tests.

Each rule below exists because the failure it prevents is one teams actually hit
when they switch self-healing on. Every rule is auditable, every verdict carries
its reason, and the gate fails closed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Verdict(str, Enum):
    PASS = "pass"
    WARN = "warn"
    BLOCK = "block"


@dataclass(frozen=True)
class Policy:
    """The knobs, with the defaults this repo argues for."""

    # A heal is a proposed source change. It goes through review like any other.
    heals_land_as_pull_request: bool = True
    # Above this many heals in one run, stop and look at the release instead.
    max_heals_per_run: int = 25
    # Above this share of the recorded suite drifting, same conclusion.
    max_drift_share: float = 0.25
    # A quarantine with no expiry is a deletion with extra steps.
    quarantine_max_days: int = 14
    # Generated tests must demonstrate they can fail before they are trusted.
    min_mutation_score: float = 60.0
    # And a test that kills nothing is not a test.
    reject_zero_kill_tests: bool = True
    # Retries hide races. Allow enough to absorb grid blips and no more.
    max_retries: int = 1
    # Known real regressions must never be healed, at any confidence.
    escape_budget: int = 0


DEFAULT_POLICY = Policy()


@dataclass
class RuleResult:
    rule: str
    verdict: Verdict
    detail: str
    advice: str = ""


@dataclass
class GateReport:
    results: list[RuleResult] = field(default_factory=list)

    @property
    def verdict(self) -> Verdict:
        if any(r.verdict is Verdict.BLOCK for r in self.results):
            return Verdict.BLOCK
        if any(r.verdict is Verdict.WARN for r in self.results):
            return Verdict.WARN
        return Verdict.PASS

    @property
    def blocked(self) -> list[RuleResult]:
        return [r for r in self.results if r.verdict is Verdict.BLOCK]

    def add(self, rule: str, verdict: Verdict, detail: str, advice: str = "") -> None:
        self.results.append(RuleResult(rule, verdict, detail, advice))


@dataclass
class RunFacts:
    """What the gate is given about one CI run."""

    recorded_locators: int
    broken_locators: int
    heals_proposed: int
    heals_applied_in_place: int = 0
    escapes_detected: int = 0
    quarantined_without_expiry: int = 0
    longest_quarantine_days: int = 0
    retries_configured: int = 1
    generated_tests: int = 0
    generated_mutation_score: float = 100.0
    generated_zero_kill_tests: int = 0
    unknown_failures: int = 0
    real_bugs_found: int = 0


def evaluate(facts: RunFacts, policy: Policy = DEFAULT_POLICY) -> GateReport:
    rep = GateReport()

    # 1. A heal is a code change. Silent in-place rewrites remove the one
    #    control that makes healing reviewable.
    if policy.heals_land_as_pull_request and facts.heals_applied_in_place:
        rep.add("heals-are-reviewable", Verdict.BLOCK,
                f"{facts.heals_applied_in_place} heals were written in place",
                "emit a diff and let review approve it, like any other change")
    else:
        rep.add("heals-are-reviewable", Verdict.PASS,
                "heals land as a reviewable diff")

    # 2. Volume. Many simultaneous heals mean the page changed, not the selectors.
    if facts.heals_proposed > policy.max_heals_per_run:
        rep.add("heal-volume", Verdict.BLOCK,
                f"{facts.heals_proposed} heals proposed, limit {policy.max_heals_per_run}",
                "review the release as one change rather than healing piecemeal")
    else:
        rep.add("heal-volume", Verdict.PASS,
                f"{facts.heals_proposed} heals proposed, within {policy.max_heals_per_run}")

    share = facts.broken_locators / max(1, facts.recorded_locators)
    if share > policy.max_drift_share:
        rep.add("drift-share", Verdict.WARN,
                f"{share:.0%} of recorded locators drifted in one release",
                "this is a migration; batch-review the new anchors deliberately")
    else:
        rep.add("drift-share", Verdict.PASS, f"{share:.0%} of locators drifted")

    # 3. The rule the whole talk is about.
    if facts.escapes_detected > policy.escape_budget:
        rep.add("escape-budget", Verdict.BLOCK,
                f"{facts.escapes_detected} real regressions were healed",
                "a masked regression is strictly worse than a red build")
    else:
        rep.add("escape-budget", Verdict.PASS,
                "no real regression was healed")

    # 4. Quarantine without an expiry is silent deletion.
    if facts.quarantined_without_expiry:
        rep.add("quarantine-expiry", Verdict.BLOCK,
                f"{facts.quarantined_without_expiry} tests quarantined with no expiry",
                "every quarantine gets a date; it reopens and fails on that date")
    elif facts.longest_quarantine_days > policy.quarantine_max_days:
        rep.add("quarantine-expiry", Verdict.WARN,
                f"oldest quarantine is {facts.longest_quarantine_days} days",
                f"policy allows {policy.quarantine_max_days}")
    else:
        rep.add("quarantine-expiry", Verdict.PASS, "all quarantines carry an expiry")

    # 5. Retries. Generous retry policies are how races become invisible.
    if facts.retries_configured > policy.max_retries:
        rep.add("retry-budget", Verdict.WARN,
                f"{facts.retries_configured} retries configured",
                f"above {policy.max_retries} you stop measuring flakiness and "
                f"start hiding it")
    else:
        rep.add("retry-budget", Verdict.PASS,
                f"{facts.retries_configured} retry configured")

    # 6. Generated tests have to earn their place.
    if facts.generated_tests:
        if facts.generated_mutation_score < policy.min_mutation_score:
            rep.add("generated-mutation-floor", Verdict.BLOCK,
                    f"generated suite scores {facts.generated_mutation_score:.1f}%, "
                    f"floor {policy.min_mutation_score:.0f}%",
                    "coverage is not evidence; require a mutation score")
        else:
            rep.add("generated-mutation-floor", Verdict.PASS,
                    f"generated suite scores {facts.generated_mutation_score:.1f}%")
        if policy.reject_zero_kill_tests and facts.generated_zero_kill_tests:
            rep.add("zero-kill-tests", Verdict.BLOCK,
                    f"{facts.generated_zero_kill_tests} generated tests cannot fail "
                    f"for any single-token defect",
                    "drop them; they are maintenance weight with no detection value")
        else:
            rep.add("zero-kill-tests", Verdict.PASS, "every generated test kills something")

    # 7. The bucket to drive to zero.
    if facts.unknown_failures:
        rep.add("unclassified", Verdict.WARN,
                f"{facts.unknown_failures} failures were not classified",
                "each one is a missing signal, not a mystery")
    else:
        rep.add("unclassified", Verdict.PASS, "every failure was classified")

    return rep
