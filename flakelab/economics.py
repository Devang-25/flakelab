"""What any of this costs.

Three bills, and the third is the one teams get wrong.

1. **Grid time.** Executions times duration times the per-minute rate, plus
   whatever reruns the retry policy bought.
2. **Engineer time.** Triage hours times a loaded rate. This is almost always
   the largest number and almost never the measured one.
3. **Model tokens.** Small here, and that is a design outcome rather than luck.
   `per_selector_month` prices the obvious architecture -- a model call behind
   every selector resolution -- against the tiered one, where the deterministic
   scorer handles the bulk and the model sees only the ambiguous tail. The gap
   is roughly four orders of magnitude, which is why the tiering is the
   interesting engineering and the model call is not.

Every rate is an input, stated in one place. Replace them with yours before
quoting any of this to someone who signs invoices.
"""
from __future__ import annotations

from dataclasses import dataclass

from .adjudicator import USD_PER_MTOK_IN, USD_PER_MTOK_OUT


@dataclass(frozen=True)
class Rates:
    """All of the money assumptions, in one place, so they can be argued with."""

    # Loaded cost of an engineer-hour. Salary plus overhead, not salary.
    engineer_usd_per_hour: float = 95.0
    # Cost of one minute of one parallel grid session. Device-cloud plans are
    # sold per parallel session per month; this is that, divided out.
    grid_usd_per_minute: float = 0.08
    # Published token prices for the adjudicator model.
    usd_per_mtok_in: float = USD_PER_MTOK_IN
    usd_per_mtok_out: float = USD_PER_MTOK_OUT
    # Selectors resolved per test execution, for the per-selector comparison.
    selectors_per_execution: int = 15
    # Observed token shape of one adjudication, from the committed cassette.
    tokens_in_per_call: int = 416
    tokens_out_per_call: int = 63


DEFAULT_RATES = Rates()


@dataclass
class ReleaseCost:
    """The bill for ONE release landing on the suite.

    Grid time is per CI run and a release gets several; triage is paid once for
    the release, however many times CI ran. Charging a release's triage to every
    run -- which is the easy mistake -- inflates the before-number by an order
    of magnitude and makes the whole saving unbelievable.
    """

    executions: int
    reruns: int
    runs_per_release: int
    grid_minutes: float
    grid_usd: float            # across every run of this release
    triage_hours: float        # paid once
    triage_usd: float
    llm_calls: int
    llm_usd: float

    @property
    def total_usd(self) -> float:
        return self.grid_usd + self.triage_usd + self.llm_usd


def release_cost(executions: int, reruns: int, median_seconds: float,
             triage_minutes: int, llm_calls: int, llm_tokens_in: int,
             llm_tokens_out: int, runs_per_release: int = 3,
             rates: Rates = DEFAULT_RATES) -> ReleaseCost:
    grid_minutes = (executions + reruns) * median_seconds / 60.0 * runs_per_release
    grid_usd = grid_minutes * rates.grid_usd_per_minute
    triage_hours = triage_minutes / 60.0
    triage_usd = triage_hours * rates.engineer_usd_per_hour
    llm_usd = (llm_tokens_in / 1e6 * rates.usd_per_mtok_in
               + llm_tokens_out / 1e6 * rates.usd_per_mtok_out)
    return ReleaseCost(executions, reruns, runs_per_release, grid_minutes,
                       grid_usd, triage_hours, triage_usd, llm_calls, llm_usd)


def monthly(cost_per_run: float, runs_per_day: int, days: int) -> float:
    return cost_per_run * runs_per_day * days


@dataclass
class ArchitectureComparison:
    """Model-per-selector against model-on-the-ambiguous-tail."""

    per_selector_calls_per_run: int
    per_selector_usd_per_run: float
    per_selector_usd_per_month: float
    tiered_calls_per_run: int
    tiered_usd_per_run: float
    tiered_usd_per_month: float

    @property
    def ratio(self) -> float:
        if self.tiered_usd_per_month <= 0:
            return float("inf")
        return self.per_selector_usd_per_month / self.tiered_usd_per_month


def compare_architectures(executions: int, tiered_calls_per_run: int,
                          runs_per_day: int, days: int,
                          rates: Rates = DEFAULT_RATES) -> ArchitectureComparison:
    """Price both designs on the same traffic.

    The per-selector figure is not a strawman: it is what you get by wiring a
    model into the locator-resolution path, which is the first design anyone
    draws and the one several products ship.
    """
    def usd(calls: int) -> float:
        return (calls * rates.tokens_in_per_call / 1e6 * rates.usd_per_mtok_in
                + calls * rates.tokens_out_per_call / 1e6 * rates.usd_per_mtok_out)

    per_sel_calls = executions * rates.selectors_per_execution
    per_sel_run = usd(per_sel_calls)
    tiered_run = usd(tiered_calls_per_run)
    return ArchitectureComparison(
        per_sel_calls, per_sel_run, monthly(per_sel_run, runs_per_day, days),
        tiered_calls_per_run, tiered_run, monthly(tiered_run, runs_per_day, days))
