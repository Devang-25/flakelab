"""Tests of the framework itself.

The app under test has `tests_human/` and `tests_ai/`. This is the other
direction: tests for the engine that measures them, because a measuring
instrument with a bug produces confident wrong numbers, which is worse than no
numbers at all.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from flakelab.dom import Document, normalize, tokens
from flakelab.heal import (PERMISSIVE, SEMANTIC_FIRST, STRUCTURE_FIRST,
                           Decision, heal, rank)
from flakelab.locator import FailureKind, Fingerprint, Locator, lcs_ratio, name_sim
from flakelab.metrics import Confusion
from flakelab.mutation import generate, prune, run_suite
from flakelab.refactor import analyse
from flakelab.taxonomy import SPECS, Cause
from flakelab.triage import Observation, classify, cluster, triage

ROOT = Path(__file__).resolve().parent.parent


def doc(body: str) -> Document:
    return Document(f"<main>{body}</main>", "fixture")


# -- dom -----------------------------------------------------------------
def test_normalize_collapses_whitespace_and_case():
    assert normalize("  Hello   WORLD \n") == "hello world"


def test_tokens_splits_on_punctuation():
    assert tokens("Express (2 days)") == frozenset({"express", "2", "days"})


def test_unnamed_landmark_does_not_name_itself_with_the_whole_page():
    d = doc('<section><p>lots of text here</p><button id="b">Go</button></section>')
    assert d.select("#b")[0].section == ""


def test_named_landmark_supplies_its_heading():
    d = doc('<section><h2>Order summary</h2><span id="v">$1</span></section>')
    assert d.select("#v")[0].section == "order summary"


def test_neighbor_text_is_bounded():
    big = "word " * 200
    d = doc(f'<div>{big}<span id="v">$1</span></div>')
    assert len(d.select("#v")[0].neighbor_text) <= 140


def test_disabled_and_readonly_are_not_interactable():
    d = doc('<button id="a" disabled>x</button>'
            '<input id="b" type="text" readonly>'
            '<button id="c">y</button>')
    assert not d.select("#a")[0].interactable
    assert not d.select("#b")[0].interactable
    assert d.select("#c")[0].interactable


def test_invalid_selector_resolves_to_nothing_rather_than_raising():
    assert doc("<p>x</p>").select("!!!not a selector") == []


# -- similarity ----------------------------------------------------------
def test_name_sim_is_asymmetric_in_the_right_direction():
    # The original is the specification: losing two of three words is a bigger
    # loss than gaining one.
    assert name_sim("Apply", "Apply code") > name_sim("Apply code", "Apply") - 0.01
    assert name_sim("Remove Ceramic Mug", "Remove") < 0.6


def test_name_sim_rejects_a_short_name_matching_any_longer_one():
    # The bug this replaced: raw containment scored both of these 1.00.
    assert name_sim("Apply", "Apply a gift card") < name_sim("Apply", "Apply code")


def test_lcs_ratio_bounds():
    assert lcs_ratio((), ("a",)) == 0.0
    assert lcs_ratio(("a", "b"), ("a", "b")) == 1.0
    assert 0.0 < lcs_ratio(("a", "b", "c"), ("a", "c")) < 1.0


# -- healing -------------------------------------------------------------
def test_assertion_failures_are_never_healable():
    d = doc('<button data-testid="x" id="a">Go</button>')
    loc = Locator("a", "#a").record(d)
    r = heal(loc, d, FailureKind.ASSERTION, SEMANTIC_FIRST)
    assert r.decision is Decision.FORBIDDEN
    assert "assertion" in r.reason


def test_interaction_failures_are_never_healable():
    d = doc('<button id="a">Go</button>')
    loc = Locator("a", "#a").record(d)
    assert heal(loc, d, FailureKind.INTERACTION,
                SEMANTIC_FIRST).decision is Decision.FORBIDDEN


def test_a_locator_without_a_fingerprint_is_refused():
    d = doc('<button id="a">Go</button>')
    r = heal(Locator("a", "#a"), d, FailureKind.RESOLUTION, SEMANTIC_FIRST)
    assert r.decision is Decision.FORBIDDEN


def test_identical_candidates_escalate_without_consulting_the_model():
    v1 = doc('<ul><li><button aria-label="Remove Mug">x</button></li></ul>')
    loc = Locator("rm", "button").record(v1)
    v2 = doc('<ul><li><button aria-label="Remove">x</button></li>'
             '<li><button aria-label="Remove">x</button></li></ul>')
    calls = []

    def adj(*a):
        calls.append(a)
        raise AssertionError("should not be consulted")

    r = heal(loc, v2, FailureKind.RESOLUTION, SEMANTIC_FIRST, adjudicator=adj)
    assert r.decision is Decision.ESCALATE
    assert calls == []


def test_a_role_change_is_refused_however_high_the_score():
    v1 = doc('<button id="a" data-testid="go">Continue</button>')
    loc = Locator("a", "#a").record(v1)
    v2 = doc('<input type="text" data-testid="go" aria-label="Continue">')
    r = heal(loc, v2, FailureKind.RESOLUTION, SEMANTIC_FIRST)
    assert r.decision is not Decision.HEAL
    assert "role changed" in r.reason


def test_a_disabled_candidate_is_refused():
    v1 = doc('<button id="a" data-testid="go">Continue</button>')
    loc = Locator("a", "#a").record(v1)
    v2 = doc('<button data-testid="go" disabled>Continue</button>')
    assert heal(loc, v2, FailureKind.RESOLUTION,
                SEMANTIC_FIRST).decision is not Decision.HEAL


def test_recording_an_ambiguous_selector_is_an_error():
    d = doc("<button>a</button><button>b</button>")
    with pytest.raises(ValueError):
        Locator("x", "button").record(d)


def test_healed_selector_prefers_a_test_id():
    v1 = doc('<button id="a" class="old">Go</button>')
    loc = Locator("a", "#a").record(v1)
    v2 = doc('<button data-testid="go-btn" class="new">Go</button>')
    r = heal(loc, v2, FailureKind.RESOLUTION, SEMANTIC_FIRST)
    assert r.decision is Decision.HEAL
    assert r.new_selector == "[data-testid=go-btn]"


# -- triage --------------------------------------------------------------
def _obs(**kw) -> Observation:
    base = dict(test="t", target="chrome", signature="TimeoutError",
                targets_run=4, targets_failed=4)
    base.update(kw)
    return Observation(**base)


def test_a_dead_session_is_infrastructure_whatever_else_is_true():
    c = classify(_obs(session_failed_to_start=True, dom_delta_explains=True))
    assert c.cause is Cause.ENV_INFRA


def test_element_present_later_is_a_race_not_drift():
    c = classify(_obs(element_present_later=True, dom_delta_explains=False))
    assert c.cause is Cause.RACE_WAIT


def test_drift_requires_the_dom_to_explain_it():
    assert classify(_obs(dom_delta_explains=True)).cause is Cause.LOCATOR_DRIFT
    assert classify(_obs(dom_delta_explains=False)).cause is Cause.APP_REGRESSION


def test_passes_in_isolation_separates_order_from_collision():
    assert classify(_obs(passes_in_isolation=True)).cause is Cause.ORDER_DEPENDENCE
    assert classify(_obs(passes_in_isolation=True,
                         concurrent_fixture_conflict=True)
                    ).cause is Cause.DATA_COLLISION


def test_a_wrong_value_is_never_classified_as_a_locator_problem():
    c = classify(_obs(assertion_value_only=True, dom_delta_explains=True))
    assert c.cause is not Cause.LOCATOR_DRIFT


def test_clustering_groups_by_cause_and_evidence():
    obs = [_obs(test=f"t{i}", dom_delta_explains=True, evidence_key="dom:x")
           for i in range(5)]
    obs += [_obs(test="t9", dom_delta_explains=True, evidence_key="dom:y")]
    causes = cluster([classify(o) for o in obs])
    assert len(causes) == 2
    assert sorted(c.count for c in causes) == [1, 5]


def test_triage_minutes_by_cause_is_never_worse_than_by_symptom():
    obs = [_obs(test=f"t{i}", dom_delta_explains=True, evidence_key="dom:x")
           for i in range(20)]
    rep = triage(obs)
    assert rep.minutes_by_cause() <= rep.minutes_by_symptom()


def test_every_taxonomy_entry_has_a_fix():
    for spec in SPECS.values():
        assert spec.fix and spec.triage_minutes > 0


# -- mutation ------------------------------------------------------------
def test_generated_mutants_compile_and_differ():
    target = ROOT / "app" / "pricing.py"
    original = target.read_text()
    ms = generate(target, limit=20)
    assert len(ms) == 20
    for m in ms:
        compile(m.source, "<m>", "exec")
        assert m.source != original


def test_a_suite_is_green_against_unmutated_source():
    res = run_suite(ROOT / "tests_human" / "test_pricing.py", None)
    assert res.green, res.errors


def test_the_runner_collects_test_classes():
    res = run_suite(ROOT / "tests_ai_source" / "test_pricing_source.py", None)
    # The source-aware suite has a TestPctHelper class; missing it would
    # undercount the suite and flatter its detection score.
    assert res.tests_run > 100


def test_prune_preserves_every_kill():
    from flakelab.config import SOURCE_SUITE, TARGET
    from flakelab.mutation import evaluate
    rep = evaluate(SOURCE_SUITE, TARGET, generate(TARGET, limit=30))
    pr = prune(rep)
    kept = set().union(*(rep.kills[t] for t in pr.kept)) if pr.kept else set()
    assert kept == set().union(*rep.kills.values())


# -- coupling ------------------------------------------------------------
def test_hand_written_suite_touches_no_internals():
    cp = analyse(ROOT / "tests_human" / "test_pricing.py")
    assert cp.coupled_count == 0


def test_source_aware_suite_does_touch_internals():
    cp = analyse(ROOT / "tests_ai_source" / "test_pricing_source.py")
    assert cp.coupled_count > 0


def test_spec_blind_suite_touches_no_internals():
    cp = analyse(ROOT / "tests_ai_spec" / "test_pricing_spec.py")
    assert cp.coupled_count == 0


# -- metrics -------------------------------------------------------------
def test_confusion_counts_the_four_cells():
    c = Confusion()
    c.add(True, True); c.add(True, False); c.add(False, True); c.add(False, False)
    assert (c.true_heal, c.missed_heal, c.escape, c.caught) == (1, 1, 1, 1)
    assert c.heal_rate == 50.0 and c.escape_rate == 50.0
    assert not c.safe


def test_a_config_with_no_escapes_is_safe():
    c = Confusion()
    c.add(True, True); c.add(False, False)
    assert c.safe and c.escape_rate == 0.0


# -- the pipeline --------------------------------------------------------
def test_tuned_pipeline_masks_no_regression_and_permissive_does():
    from flakelab.config import heal_pass
    assert heal_pass(SEMANTIC_FIRST).confusion.escape == 0
    assert heal_pass(PERMISSIVE, use_model=False).confusion.escape > 0


def test_every_recorded_locator_resolves_uniquely_in_the_baseline():
    from flakelab.corpus import recorded
    assert len(recorded()) == 12


# -- the specification, and the specimen ---------------------------------
def test_the_spec_exists_and_numbers_its_rules():
    text = (ROOT / "spec" / "pricing_spec.md").read_text()
    for rule in ("S1", "S4", "S6", "S8", "S9", "S10", "S12"):
        assert f"## {rule} ·" in text or f"**{rule}**" in text


def test_specimen_matches_the_reference_public_api():
    import importlib
    ref = importlib.import_module("app.pricing")
    spec = importlib.import_module("app.pricing_ai")
    public = {n for n in dir(ref) if not n.startswith("_")}
    assert public - {n for n in dir(spec) if not n.startswith("_")} == set()


def test_specimen_declares_its_violations():
    import importlib
    spec = importlib.import_module("app.pricing_ai")
    assert len(spec.KNOWN_VIOLATIONS) == 4
    assert all(r.startswith("S") for r, _ in spec.KNOWN_VIOLATIONS)


# -- properties ----------------------------------------------------------
def test_properties_are_silent_on_the_reference():
    import importlib
    from flakelab.properties import Case, check
    ref = importlib.import_module("app.pricing")
    cases = [
        Case((("A", 5000, 1, "standard"),)),
        Case((("A", 25000, 1, "standard"),), "gold"),
        Case((("A", 6000, 1, "grocery"),)),
        Case((("A", 10000, 1, "giftcard"),), "gold"),
        Case((("A", 11200, 1, "standard"),), "none", "ON",
             ("SAVE10", 10, 0, None, False)),
    ]
    for c in cases:
        assert check(ref, c) == [], (c.describe(), check(ref, c))


def test_properties_fire_on_the_specimen():
    import importlib
    from flakelab.properties import Case, check
    spec = importlib.import_module("app.pricing_ai")
    # $100 at 10% off lands under the threshold, so shipping must be charged.
    failures = check(spec, Case((("A", 10000, 1, "standard"),)))
    assert any(p == "P3" for p, _, _ in failures)


def test_properties_restate_thresholds_rather_than_importing_them():
    # Importing the implementation's constants would make a property move when
    # the code moves, which is the tautology the file exists to avoid.
    src = (ROOT / "flakelab" / "properties.py").read_text()
    assert "from app." not in src
    assert "import app" not in src


def test_a_refusal_is_not_a_property_violation():
    import importlib
    from flakelab.properties import Case, check
    ref = importlib.import_module("app.pricing")
    assert check(ref, Case(())) == []                       # empty cart
    assert check(ref, Case((("A", 100, 0, "standard"),))) == []   # zero qty


# -- the adversary -------------------------------------------------------
def test_adversary_is_deterministic():
    import importlib
    from flakelab.adversary import search
    spec = importlib.import_module("app.pricing_ai")
    a = search(spec, budget=800, seed=7)
    b = search(spec, budget=800, seed=7)
    assert [v.pid for v in a.violations] == [v.pid for v in b.violations]


def test_adversary_shrinks_to_plausible_carts():
    import importlib
    from flakelab.adversary import search
    spec = importlib.import_module("app.pricing_ai")
    for v in search(spec, budget=2000).violations:
        for _, unit, _, _ in v.case.items:
            assert unit >= 1_00, v.case.describe()


def test_adversary_finds_nothing_in_correct_code():
    import importlib
    from flakelab.adversary import search
    ref = importlib.import_module("app.pricing")
    assert search(ref, budget=3000).violations == []


# -- the harness ---------------------------------------------------------
def test_nothing_may_approve():
    from flakelab.harness import ROLES
    assert all(not r.may_approve for r in ROLES)


def test_the_spec_verifier_may_not_read_the_source():
    from flakelab.harness import ROLE_BY_KEY
    assert not ROLE_BY_KEY["spec_verifier"].reads_source
    assert not ROLE_BY_KEY["adversary"].reads_source


def test_rule_ids_sort_numerically():
    from flakelab.harness import sorted_rules
    assert sorted_rules(["S10", "S2", "S9"]) == ["S2", "S9", "S10"]


def test_identical_checkers_are_reported_as_redundant():
    from flakelab.harness import CheckerResult, independence
    a = CheckerResult("a", rules_flagged={"S6", "S8"})
    b = CheckerResult("b", rules_flagged={"S6", "S8"})
    pairs = independence([a, b])
    assert pairs and pairs[0].redundant


def test_differing_checkers_are_not_reported_as_redundant():
    from flakelab.harness import CheckerResult, independence
    a = CheckerResult("a", rules_flagged={"S6"})
    b = CheckerResult("b", rules_flagged={"S8"})
    assert not independence([a, b])[0].redundant


def test_merge_gate_blocks_on_an_outstanding_counterexample():
    from flakelab.harness import evaluate_merge
    v = evaluate_merge(counterexamples=1, mutation_score=99.0,
                       dead_test_pct=0.0, tests_were_spec_blind=True,
                       independent_checkers=3, worst_overlap=0.0)
    assert not v.approved


def test_merge_gate_blocks_when_tests_read_the_implementation():
    from flakelab.harness import evaluate_merge
    v = evaluate_merge(counterexamples=0, mutation_score=99.0,
                       dead_test_pct=0.0, tests_were_spec_blind=False,
                       independent_checkers=3, worst_overlap=0.0)
    assert not v.approved


def test_merge_gate_warns_but_does_not_block_on_redundant_checkers():
    from flakelab.harness import evaluate_merge
    v = evaluate_merge(counterexamples=0, mutation_score=99.0,
                       dead_test_pct=0.0, tests_were_spec_blind=True,
                       independent_checkers=3, worst_overlap=1.0)
    assert v.approved and v.warnings


def test_merge_gate_approves_a_clean_submission():
    from flakelab.harness import evaluate_merge
    v = evaluate_merge(counterexamples=0, mutation_score=72.0,
                       dead_test_pct=0.0, tests_were_spec_blind=True,
                       independent_checkers=3, worst_overlap=0.5)
    assert v.approved and not v.blockers


# -- the experiment ------------------------------------------------------
def test_source_aware_suite_cannot_distinguish_the_specimen():
    """The finding the talk is built on: 109 green tests on buggy code."""
    from flakelab.config import SOURCE_SUITE, SPECIMEN
    res = run_suite(SOURCE_SUITE, SPECIMEN.read_text())
    assert res.failed == 0


def test_spec_blind_suite_does_distinguish_the_specimen():
    from flakelab.config import SPEC_SUITE, SPECIMEN
    res = run_suite(SPEC_SUITE, SPECIMEN.read_text())
    assert res.failed > 0


def test_both_ai_suites_are_green_on_the_reference():
    from flakelab.config import SOURCE_SUITE, SPEC_SUITE
    assert run_suite(SOURCE_SUITE, None).green
    assert run_suite(SPEC_SUITE, None).green
