"""Root-cause classification, and then clustering.

Two stages, and the second is where the hours come from.

**Classify.** An ordered decision procedure over evidence collected around the
failure -- not over the stack trace, which is ambiguous six ways (see
`taxonomy`). Deliberately *not* a model: these features are cheap, the rules are
auditable, and a wrong answer here is expensive. This is the part of "AI in
testing" that turns out to be feature engineering, and saying so is more useful
to a QA team than selling them a classifier.

**Cluster.** 217 red tests are not 217 problems. Failures that share a root
cause *and* the same evidence are one problem with one fix. Triage effort scales
with distinct root causes, so collapsing symptoms into causes is the actual
saving -- healing selectors is only the most visible part of it.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .taxonomy import SPECS, Cause


@dataclass
class Observation:
    """Everything the harness collected about one failed test execution.

    Every field here is something a real runner can capture: a retry, a
    post-failure DOM dump, a HAR, an isolation re-run, the shard map. None of it
    requires a model, and none of it is in the stack trace.
    """

    test: str
    target: str                      # browser/device the execution ran on
    signature: str                   # the exception a developer would see
    locator_key: str | None = None

    reproduces_on_retry: bool = True       # deterministic vs intermittent
    targets_failed: int = 1                # how many targets saw it...
    targets_run: int = 1                   # ...out of how many
    dom_delta_explains: bool = False       # healer found a strong candidate
    element_present_later: bool = False    # element WAS in the post-failure DOM
    passes_in_isolation: bool = False      # green when run alone
    shared_fixture: str | None = None      # fixture held by a concurrent failure
    concurrent_fixture_conflict: bool = False
    network_errors: tuple[tuple[str, int], ...] = ()   # (domain, status)
    external_domain: bool = False
    assertion_value_only: bool = False     # element fine, value wrong
    locale_sensitive_value: bool = False
    animation_in_flight: bool = False
    session_failed_to_start: bool = False
    evidence_key: str = ""                 # what makes two failures the SAME problem

    @property
    def target_fraction(self) -> float:
        return self.targets_failed / max(1, self.targets_run)


@dataclass
class Classification:
    observation: Observation
    cause: Cause
    confidence: float
    evidence: str

    @property
    def spec(self):
        return SPECS[self.cause]


def classify(obs: Observation) -> Classification:
    """Ordered rules, most specific evidence first.

    Order matters: infrastructure is checked before anything else because a dead
    session explains every subsequent symptom, and an assertion failure is
    checked before locator drift because an element that was found is not a
    locator problem no matter how much the DOM moved underneath it.
    """
    # 1. The session never came up. Nothing downstream is meaningful.
    if obs.session_failed_to_start:
        return Classification(obs, Cause.ENV_INFRA, 0.97,
                              "the browser session failed to start")

    # 2. Only some targets failed, and it did not reproduce -> environment.
    if obs.target_fraction < 0.5 and not obs.reproduces_on_retry:
        return Classification(obs, Cause.ENV_INFRA, 0.86,
                              f"failed on {obs.targets_failed} of {obs.targets_run} "
                              f"targets and passed on retry")

    # 3. The element resolved and the value was wrong. Not a locator problem.
    if obs.assertion_value_only:
        if obs.locale_sensitive_value:
            return Classification(obs, Cause.TZ_LOCALE, 0.88,
                                  "value differs in a locale-sensitive format")
        if obs.reproduces_on_retry and obs.target_fraction >= 0.99:
            return Classification(obs, Cause.APP_REGRESSION, 0.93,
                                  "element found, wrong value, reproduces on every target")
        return Classification(obs, Cause.ASSERTION_DRIFT, 0.80,
                              "element found, value differs, not reproducible everywhere")

    # 4. The network was sick, and it was someone else's network.
    if obs.network_errors and obs.external_domain:
        domains = ", ".join(sorted({d for d, _ in obs.network_errors}))
        return Classification(obs, Cause.THIRD_PARTY, 0.90,
                              f"errors from external dependency: {domains}")

    # 5. Green alone, red in a suite. Something upstream leaked.
    if obs.passes_in_isolation and not obs.concurrent_fixture_conflict:
        return Classification(obs, Cause.ORDER_DEPENDENCE, 0.91,
                              "passes in isolation, fails in suite order")

    # 6. Green alone AND a concurrent test held the same fixture.
    if obs.passes_in_isolation and obs.concurrent_fixture_conflict:
        return Classification(obs, Cause.DATA_COLLISION, 0.92,
                              f"fixture {obs.shared_fixture!r} contended by a "
                              f"concurrent shard")

    # 7. A transition was mid-flight when the click landed.
    if obs.animation_in_flight:
        return Classification(obs, Cause.ANIMATION_INTERCEPT, 0.89,
                              "an animation was in flight at click time")

    # 8. The element WAS there, just late. A wait problem, not a locator problem.
    #    Checked before drift on purpose: both look identical in the trace, and
    #    healing the selector would "fix" it while leaving the race in place.
    if obs.element_present_later and not obs.dom_delta_explains:
        return Classification(obs, Cause.RACE_WAIT, 0.90,
                              "element absent at the deadline, present shortly after")

    # 9. The DOM moved and the healer can point at where it went.
    if obs.dom_delta_explains and obs.reproduces_on_retry:
        return Classification(obs, Cause.LOCATOR_DRIFT, 0.94,
                              "a DOM change explains the miss and the element still exists")

    # 10. Deterministic, every target, nothing explains it, element gone.
    if obs.reproduces_on_retry and obs.target_fraction >= 0.99 \
            and not obs.element_present_later and not obs.dom_delta_explains:
        return Classification(obs, Cause.APP_REGRESSION, 0.87,
                              "deterministic on every target and the element is simply gone")

    # 11. Intermittent with nothing else to go on: most likely a race.
    if not obs.reproduces_on_retry:
        return Classification(obs, Cause.RACE_WAIT, 0.62,
                              "intermittent with no other distinguishing evidence")

    return Classification(obs, Cause.UNKNOWN, 0.30, "no rule matched")


@dataclass
class RootCause:
    """One problem. Possibly many red tests."""

    cause: Cause
    evidence_key: str
    members: list[Classification] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.members)

    @property
    def spec(self):
        return SPECS[self.cause]

    @property
    def confidence(self) -> float:
        return sum(m.confidence for m in self.members) / max(1, self.count)

    @property
    def tests(self) -> list[str]:
        return sorted({m.observation.test for m in self.members})

    @property
    def targets(self) -> list[str]:
        return sorted({m.observation.target for m in self.members})

    @property
    def headline(self) -> str:
        return f"{self.spec.label} -- {self.evidence_key}"


def cluster(classifications: list[Classification]) -> list[RootCause]:
    """Collapse symptoms into problems.

    Two failures are the same problem when they share a root cause AND the same
    evidence -- the same changed DOM node, the same contended fixture, the same
    external domain. Without the evidence half, every locator drift in a release
    would merge into one giant bucket and the fix list would be useless.
    """
    groups: dict[tuple[Cause, str], RootCause] = {}
    for c in classifications:
        key = (c.cause, c.observation.evidence_key or c.observation.locator_key or "-")
        rc = groups.get(key)
        if rc is None:
            rc = RootCause(c.cause, key[1])
            groups[key] = rc
        rc.members.append(c)
    return sorted(groups.values(), key=lambda r: (-r.count, r.cause.value))


@dataclass
class TriageReport:
    classifications: list[Classification]
    root_causes: list[RootCause]

    @property
    def failures(self) -> int:
        return len(self.classifications)

    @property
    def causes(self) -> int:
        return len(self.root_causes)

    @property
    def distinct_signatures(self) -> int:
        return len({c.observation.signature for c in self.classifications})

    @property
    def real_bugs(self) -> list[RootCause]:
        return [r for r in self.root_causes if r.spec.real_bug]

    @property
    def unknown(self) -> int:
        return sum(r.count for r in self.root_causes if r.cause is Cause.UNKNOWN)

    @property
    def by_cause(self) -> Counter:
        return Counter({r.cause: r.count for r in self.root_causes})

    def minutes_by_symptom(self) -> int:
        """Triaging each failing TEST on its own, with no clustering.

        Deduplicated by test name on purpose: nobody triages the same test four
        times because it went red on four browsers. Charging per execution would
        inflate the before-number and the saving with it.
        """
        per_test: dict[str, int] = {}
        for c in self.classifications:
            m = SPECS[c.cause].triage_minutes
            per_test[c.observation.test] = max(per_test.get(c.observation.test, 0), m)
        return sum(per_test.values())

    @property
    def red_tests(self) -> int:
        return len({c.observation.test for c in self.classifications})

    def minutes_by_cause(self) -> int:
        """What it costs to triage each distinct problem once."""
        return sum(r.spec.triage_minutes for r in self.root_causes)


def triage(observations: list[Observation]) -> TriageReport:
    cls = [classify(o) for o in observations]
    return TriageReport(cls, cluster(cls))
