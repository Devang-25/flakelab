"""The root-cause taxonomy.

The single most useful observation in this repo: **eight of these ten classes
can present as the same stack trace.** `TimeoutError: waiting for selector` is
emitted by a renamed CSS class, a wait that is too short, a modal still
animating, a sibling test that left state behind, two shards fighting over one
account, a flaky grid session, a slow payment sandbox, and an element the
developers actually deleted.

That is why grouping failures by stack trace -- which is what every CI dashboard
does by default -- produces a list that is the same length as the failure count
and tells you nothing. Grouping by *root cause* is what collapses it, and root
cause is not in the stack trace. It is in the evidence around the failure: did
it reproduce, did it fail on one browser or all of them, is the element in the
post-failure DOM, does it pass alone, was the network sick.

`triage_minutes` are PRIORS, not measurements of your team. They are here so the
hours saved can be computed at all; swap them for your own timings before
quoting the number to a finance person.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Cause(str, Enum):
    LOCATOR_DRIFT = "LOCATOR_DRIFT"
    RACE_WAIT = "RACE_WAIT"
    ANIMATION_INTERCEPT = "ANIMATION_INTERCEPT"
    ORDER_DEPENDENCE = "ORDER_DEPENDENCE"
    DATA_COLLISION = "DATA_COLLISION"
    ENV_INFRA = "ENV_INFRA"
    THIRD_PARTY = "THIRD_PARTY"
    APP_REGRESSION = "APP_REGRESSION"
    ASSERTION_DRIFT = "ASSERTION_DRIFT"
    TZ_LOCALE = "TZ_LOCALE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class CauseSpec:
    code: Cause
    label: str
    # The exception a developer actually sees. Note how many repeat.
    stack_signature: str
    healable: bool          # can a locator rewrite ever be the right fix?
    real_bug: bool          # does this one mean the product is broken?
    triage_minutes: int     # prior: median minutes to diagnose ONE root cause
    fix: str


SPECS: dict[Cause, CauseSpec] = {
    Cause.LOCATOR_DRIFT: CauseSpec(
        Cause.LOCATOR_DRIFT, "Locator drift after a DOM change",
        "TimeoutError: waiting for selector", True, False, 12,
        "rewrite the selector against a stable anchor (test id, role + name)"),
    Cause.RACE_WAIT: CauseSpec(
        Cause.RACE_WAIT, "Race: element arrives after the wait expires",
        "TimeoutError: waiting for selector", False, False, 35,
        "wait on the condition the user waits on, not a fixed duration"),
    Cause.ANIMATION_INTERCEPT: CauseSpec(
        Cause.ANIMATION_INTERCEPT, "Click intercepted by an in-flight transition",
        "ElementClickInterceptedError", False, False, 25,
        "wait for the transition to settle, or disable animations under test"),
    Cause.ORDER_DEPENDENCE: CauseSpec(
        Cause.ORDER_DEPENDENCE, "Order dependence on leaked state",
        "TimeoutError: waiting for selector", False, False, 55,
        "make setup and teardown total; stop sharing state between tests"),
    Cause.DATA_COLLISION: CauseSpec(
        Cause.DATA_COLLISION, "Fixture collision between parallel shards",
        "TimeoutError: waiting for selector", False, False, 45,
        "allocate fixtures per shard instead of sharing one pool"),
    Cause.ENV_INFRA: CauseSpec(
        Cause.ENV_INFRA, "Grid, session or network blip",
        "WebDriverException: session not created", False, False, 15,
        "retry at the infrastructure layer; do not let it reach triage"),
    Cause.THIRD_PARTY: CauseSpec(
        Cause.THIRD_PARTY, "Third-party dependency slow or down",
        "TimeoutError: waiting for selector", False, False, 20,
        "stub the dependency, or quarantine the journey that needs it"),
    Cause.APP_REGRESSION: CauseSpec(
        Cause.APP_REGRESSION, "The application is genuinely broken",
        "TimeoutError: waiting for selector", False, True, 40,
        "file the bug -- this is the suite doing its job"),
    Cause.ASSERTION_DRIFT: CauseSpec(
        Cause.ASSERTION_DRIFT, "Expected value is stale",
        "AssertionError", False, False, 18,
        "update the expectation, after confirming the new value is intended"),
    Cause.TZ_LOCALE: CauseSpec(
        Cause.TZ_LOCALE, "Timezone or locale formatting",
        "AssertionError", False, False, 30,
        "pin the locale and clock in the test environment"),
    Cause.UNKNOWN: CauseSpec(
        Cause.UNKNOWN, "Unclassified",
        "varies", False, False, 50,
        "a human reads the trace -- this is the bucket to drive to zero"),
}

# The number that makes the case for root-cause classification in one line.
AMBIGUOUS_SIGNATURE = "TimeoutError: waiting for selector"


def signature_collisions() -> dict[str, list[Cause]]:
    """Which causes are indistinguishable by stack trace alone."""
    out: dict[str, list[Cause]] = {}
    for spec in SPECS.values():
        if spec.code is Cause.UNKNOWN:
            continue
        out.setdefault(spec.stack_signature, []).append(spec.code)
    return out
