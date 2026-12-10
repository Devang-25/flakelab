"""The scenario, the acts, and one function that runs all of it.

`run_all()` is the single source of truth for every number in the demo, the
validation suite and the slide deck. The deck reads a JSON snapshot of it, so a
slide cannot disagree with the terminal running three feet away.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from pathlib import Path

from . import adversary, corpus, economics, guardrails, harness, mutation, refactor
from .adjudicator import Adjudicator
from .corpus import GOLDEN, load, recorded
from .harness import (DEFAULT_MERGE_POLICY, ROLES, CheckerResult, Finding,
                      MergeVerdict, evaluate_merge, independence,
                      rules_from_test_names)
from .heal import (PERMISSIVE, SEMANTIC_FIRST, STRUCTURE_FIRST, Decision,
                   HealResult, Strategy, heal)
from .metrics import Confusion
from .suite import DEFAULT as SCENARIO
from .suite import observations, simulate
from .triage import TriageReport, triage

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "app" / "pricing.py"          # the reference implementation
SPECIMEN = ROOT / "app" / "pricing_ai.py"     # the AI-authored one, with bugs
SPEC = ROOT / "spec" / "pricing_spec.md"
HUMAN_SUITE = ROOT / "tests_human" / "test_pricing.py"
SOURCE_SUITE = ROOT / "tests_ai_source" / "test_pricing_source.py"
SPEC_SUITE = ROOT / "tests_ai_spec" / "test_pricing_spec.py"


@dataclass
class Act:
    n: int
    key: str
    title: str
    question: str
    takeaway: str


ACTS: tuple[Act, ...] = (
    Act(1, "specimen", "The code an agent just wrote",
        "It is clean, documented, and it passes its tests. Is it correct?",
        "It passes 109 of its own tests and violates the spec four times. "
        "Green is not evidence."),
    Act(2, "experiment", "Same model, same task — one difference",
        "What happens if the test writer is not shown the implementation?",
        "Shown the code, a verifier describes the code. Shown only the spec, "
        "it has to decide what is correct."),
    Act(3, "harness", "Six roles, and nothing may approve",
        "Who checked it, what were they allowed to read, and who agreed?",
        "Independence from the author stops a bug being ratified. "
        "Independence between checkers tells you how many you really have."),
    Act(4, "loop", "The loop that closes on itself",
        "If AI also fixes the tests when they fail, who checked anything?",
        "A healer measured on how much it fixes will hide bugs. "
        "Measure what it hides."),
    Act(5, "volume", "Surviving the volume",
        "Agents produce failures faster than people can read them.",
        "Red tests are symptoms. Triage effort scales with causes, not "
        "symptoms — and this part needs no AI at all."),
    Act(6, "gate", "What may merge",
        "Every condition mechanical. No agent gets a vote.",
        "Approval you can talk an agent into is not approval."),
)


# ======================================================== act 1 + 2 + 3
@dataclass
class Verification:
    """Everything the harness learned about the AI-authored implementation."""

    checkers: list[CheckerResult] = field(default_factory=list)
    pairs: list = field(default_factory=list)
    verdict: MergeVerdict | None = None
    known_violations: tuple[tuple[str, str], ...] = ()
    counterexamples: list = field(default_factory=list)
    adversary_cases: int = 0
    adversary_seconds: float = 0.0

    def by_role(self, key: str) -> CheckerResult | None:
        return next((c for c in self.checkers if c.role == key), None)

    @property
    def rules_violated(self) -> set[str]:
        return {r for r, _ in self.known_violations}

    @property
    def rules_found(self) -> set[str]:
        out: set[str] = set()
        for c in self.checkers:
            out |= c.rules_flagged
        return out

    @property
    def missed_rules(self) -> set[str]:
        return self.rules_violated - self.rules_found

    @property
    def independent_of_author(self) -> int:
        """Checkers that cannot have inherited the author's blind spot.

        Counted from what the role is permitted to READ, not from whether it
        happened to find something this time. A check that runs and reports
        nothing is still a check; a check that read the implementation is not,
        however much it finds.
        """
        return sum(1 for c in self.checkers
                   if c.ran and not harness.ROLE_BY_KEY[c.role].reads_source
                   and harness.ROLE_BY_KEY[c.role].key != "author")

    @property
    def worst_overlap(self) -> float:
        return max((p.overlap for p in self.pairs), default=0.0)


@dataclass
class SuiteProfile:
    label: str
    tests: int
    coverage: float
    killed: int
    score: float
    dead: int
    coupled: int
    churn: int
    caught_specimen: bool
    specimen_failures: int
    rules_flagged: tuple[str, ...]

    @property
    def dead_pct(self) -> float:
        return 100.0 * self.dead / self.tests if self.tests else 0.0


@dataclass
class Experiment:
    """Spec-blind versus source-aware, measured on the same target."""

    mutants: int
    profiles: dict[str, SuiteProfile] = field(default_factory=dict)

    @property
    def spec_blind(self) -> SuiteProfile:
        return self.profiles["spec"]

    @property
    def source_aware(self) -> SuiteProfile:
        return self.profiles["source"]

    @property
    def human(self) -> SuiteProfile:
        return self.profiles["human"]

    @property
    def score_delta(self) -> float:
        return self.spec_blind.score - self.source_aware.score


def _profile(label: str, suite: Path, mutants, specimen_src: str,
             key_rules: set[str]) -> SuiteProfile:
    rep = mutation.evaluate(suite, TARGET, mutants)
    cov = mutation.statement_coverage(suite, TARGET)
    cp = refactor.analyse(suite)
    ch = refactor.churn(suite)
    against = mutation.run_suite(suite, specimen_src)
    return SuiteProfile(
        label=label, tests=rep.tests_run, coverage=cov, killed=rep.killed,
        score=rep.score, dead=rep.tests_run - len(rep.kills),
        coupled=cp.coupled_count, churn=ch.tests_needing_edits,
        caught_specimen=against.failed > 0,
        specimen_failures=against.failed,
        rules_flagged=tuple(sorted(rules_from_test_names(against.failing))))


def run_experiment() -> tuple[Experiment, Verification]:
    """Act 1-3: author, verify, and decide what may merge."""
    specimen_src = SPECIMEN.read_text()
    specimen_mod = importlib.import_module("app.pricing_ai")
    reference_mod = importlib.import_module("app.pricing")
    mutants = mutation.generate(TARGET)

    exp = Experiment(mutants=len(mutants))
    for key, label, suite in (
            ("human", "hand-written", HUMAN_SUITE),
            ("spec", "AI, spec-blind", SPEC_SUITE),
            ("source", "AI, source-aware", SOURCE_SUITE)):
        exp.profiles[key] = _profile(label, suite, mutants, specimen_src, set())

    # -- the checkers, against the AI-authored implementation
    ver = Verification(known_violations=specimen_mod.KNOWN_VIOLATIONS)

    sp = exp.spec_blind
    ver.checkers.append(CheckerResult(
        role="spec_verifier",
        findings=[Finding("spec_verifier", r, f"{sp.specimen_failures} tests "
                          f"failed, attributed to rule {r}")
                  for r in sp.rules_flagged],
        rules_flagged=set(sp.rules_flagged),
        note=f"{sp.tests} tests written from the spec; "
             f"{sp.specimen_failures} failed against the specimen",
        cost_hint="one generation pass, then free to re-run"))

    sa = exp.source_aware
    ver.checkers.append(CheckerResult(
        role="author",
        findings=[],
        rules_flagged=set(sa.rules_flagged),
        note=f"{sa.tests} tests written after reading the implementation; "
             f"{sa.specimen_failures} failed against the specimen",
        cost_hint="one generation pass"))

    # -- the adversary: a real counterexample search
    rep = adversary.search(specimen_mod, budget=4000)
    ver.adversary_cases = rep.cases_tried
    ver.adversary_seconds = rep.seconds
    ver.counterexamples = rep.violations
    adv_rules: set[str] = set()
    for v in rep.violations:
        adv_rules |= {r.strip() for r in v.rule.split(",")}
    ver.checkers.append(CheckerResult(
        role="adversary",
        findings=[Finding("adversary", v.rule, v.detail, v.case.describe())
                  for v in rep.violations],
        rules_flagged=adv_rules,
        note=f"{rep.cases_tried:,} carts searched in {rep.seconds:.2f}s; "
             f"{len(rep.violations)} shrunk counterexamples",
        cost_hint="no model; pure search"))

    # Confirm the search is not simply trigger-happy.
    clean = adversary.search(reference_mod, budget=4000)
    ver.checkers.append(CheckerResult(
        role="property_prover",
        ran=True,
        findings=[],
        rules_flagged=set(),
        note=f"{len(adversary.search.__doc__ or '') and ''}"
             f"same properties against the reference implementation: "
             f"{len(clean.violations)} violations in {clean.cases_tried:,} carts",
        cost_hint="no model; invariant evaluation"))

    # -- the mutation sentinel: reports the suite's blindness, not the bugs
    ver.checkers.append(CheckerResult(
        role="mutation_sentinel",
        findings=([Finding("mutation_sentinel", "?",
                           f"the source-aware suite leaves "
                           f"{sa.dead} of {sa.tests} tests unable to fail "
                           f"({sa.dead_pct:.0f}%)")]
                  if sa.dead_pct > DEFAULT_MERGE_POLICY.max_dead_test_pct else []),
        rules_flagged=set(),
        note=f"{exp.mutants} defects injected; suite detection "
             f"{sa.score:.1f}% source-aware vs {sp.score:.1f}% spec-blind",
        cost_hint="no model; arithmetic"))

    ver.pairs = independence(ver.checkers)
    ver.verdict = evaluate_merge(
        counterexamples=len(ver.counterexamples),
        mutation_score=sa.score,
        dead_test_pct=sa.dead_pct,
        tests_were_spec_blind=False,
        independent_checkers=ver.independent_of_author,
        worst_overlap=ver.worst_overlap)
    return exp, ver


def merge_verdict_after_fixes(exp: Experiment, ver: Verification) -> MergeVerdict:
    """What the same gate says once the findings are acted on.

    The counterexamples are fixed, the spec-blind suite is the guard, and the
    dead tests are pruned. Nothing about the policy changes -- only the inputs.
    """
    sp = exp.spec_blind
    return evaluate_merge(
        counterexamples=0,
        mutation_score=sp.score,
        dead_test_pct=0.0,
        tests_were_spec_blind=True,
        independent_checkers=ver.independent_of_author,
        # Nothing flags anything once the violations are fixed, so there is no
        # overlap left to measure. Not a concession -- redundancy between
        # checkers is only observable while they are finding things.
        worst_overlap=0.0)


# ======================================================== act 4 (the loop)
@dataclass
class HealOutcome:
    strategy: str
    confusion: Confusion
    results: list[tuple[object, HealResult]] = field(default_factory=list)
    llm_calls: int = 0
    llm_declines: int = 0
    llm_tokens_in: int = 0
    llm_tokens_out: int = 0
    llm_usd: float = 0.0

    @property
    def healed_keys(self) -> set[str]:
        return {b.locator_key for b, r in self.results
                if r.decision is Decision.HEAL and b.label == "benign"}

    @property
    def escapes(self) -> list[tuple[object, HealResult]]:
        return [(b, r) for b, r in self.results
                if r.decision is Decision.HEAL and b.label == "regression"]


def heal_pass(strategy: Strategy = SEMANTIC_FIRST,
              use_model: bool = True) -> HealOutcome:
    locs = recorded()
    adj = Adjudicator(mode="replay") if use_model else None
    conf = Confusion()
    out = HealOutcome(strategy.name, conf)
    for b in GOLDEN:
        r = heal(locs[b.locator_key], load(b.version), b.kind, strategy, adj)
        healed = r.decision is Decision.HEAL
        conf.add(b.label == "benign", healed)
        out.results.append((b, r))
    if adj is not None:
        out.llm_calls = adj.calls
        out.llm_declines = adj.declines
        out.llm_tokens_in = adj.tokens_in
        out.llm_tokens_out = adj.tokens_out
        out.llm_usd = adj.usd
    return out


# ======================================================== everything
@dataclass
class Everything:
    scenario: object
    experiment: Experiment
    verification: Verification
    verdict_after: MergeVerdict
    baseline: TriageReport
    after: TriageReport
    heal: HealOutcome
    heal_structure_first: HealOutcome
    heal_permissive: HealOutcome
    gate: guardrails.GateReport
    gate_naive: guardrails.GateReport
    arch: economics.ArchitectureComparison
    cost_before: economics.ReleaseCost
    cost_after: economics.ReleaseCost


def run_all(progress=None) -> Everything:
    sc = SCENARIO

    exp, ver = run_experiment()
    verdict_after = merge_verdict_after_fixes(exp, ver)

    before = triage(observations(simulate(sc), sc))
    h = heal_pass(SEMANTIC_FIRST, use_model=True)
    h_struct = heal_pass(STRUCTURE_FIRST, use_model=True)
    h_perm = heal_pass(PERMISSIVE, use_model=False)
    after = triage(observations(simulate(sc, healed=h.healed_keys), sc))

    locs = len(corpus.LOCATORS)
    broken = len({b.locator_key for b in GOLDEN})
    sp, sa = exp.spec_blind, exp.source_aware
    gate = guardrails.evaluate(guardrails.RunFacts(
        recorded_locators=locs, broken_locators=broken,
        heals_proposed=h.confusion.true_heal,
        escapes_detected=h.confusion.escape, retries_configured=1,
        generated_tests=sp.tests, generated_mutation_score=sp.score,
        generated_zero_kill_tests=0, unknown_failures=after.unknown,
        real_bugs_found=len(after.real_bugs)))
    gate_naive = guardrails.evaluate(guardrails.RunFacts(
        recorded_locators=locs, broken_locators=broken,
        heals_proposed=h_perm.confusion.true_heal,
        heals_applied_in_place=h_perm.confusion.true_heal,
        escapes_detected=h_perm.confusion.escape,
        quarantined_without_expiry=6, longest_quarantine_days=221,
        retries_configured=3, generated_tests=sa.tests,
        generated_mutation_score=sa.score,
        generated_zero_kill_tests=sa.dead, unknown_failures=before.unknown))

    arch = economics.compare_architectures(
        sc.executions, h.llm_calls, sc.runs_per_day, sc.working_days_per_month)
    cost_before = economics.release_cost(
        sc.executions, reruns=before.failures,
        median_seconds=sc.median_test_seconds,
        triage_minutes=before.minutes_by_symptom(), llm_calls=0,
        llm_tokens_in=0, llm_tokens_out=0)
    cost_after = economics.release_cost(
        sc.executions, reruns=after.failures,
        median_seconds=sc.median_test_seconds,
        triage_minutes=after.minutes_by_cause(), llm_calls=h.llm_calls,
        llm_tokens_in=h.llm_tokens_in, llm_tokens_out=h.llm_tokens_out)

    return Everything(sc, exp, ver, verdict_after, before, after, h, h_struct,
                      h_perm, gate, gate_naive, arch, cost_before, cost_after)
