"""Reference checks, each stating its own tolerance.

Different claims deserve different confidence, and reporting them as one number
hides that. Reproducing the ARIA accessible-name precedence order is exact or it
is wrong. A classifier's accuracy under degraded evidence is a floor, not an
equality. Those are not the same kind of check and they are not reported as one.

    python bench/validate.py
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flakelab.dom import Document
from flakelab.heal import PERMISSIVE, SEMANTIC_FIRST, STRUCTURE_FIRST
from flakelab.locator import name_sim
from flakelab.metrics import Confusion
from flakelab.mutation import generate, prune
from flakelab.taxonomy import SPECS, signature_collisions

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Check:
    name: str
    expected: str
    actual: str
    ok: bool
    tolerance: str


RESULTS: list[Check] = []


def check(name: str, expected, actual, tolerance: str = "exact",
          ok: bool | None = None) -> None:
    if ok is None:
        ok = expected == actual
    RESULTS.append(Check(name, str(expected), str(actual), bool(ok), tolerance))


def _doc(body: str) -> Document:
    return Document(f"<main>{body}</main>", "fixture")


def run() -> None:
    # -- 1. ARIA accessible-name precedence. Exact: this is a specification.
    d = _doc('<label for="a">Label text</label>'
             '<input id="a" aria-label="Aria label" placeholder="Placeholder">')
    check("accname: aria-label outranks label[for]", "aria label",
          d.select("#a")[0].accessible_name)

    d = _doc('<span id="ref">Referenced</span>'
             '<input id="b" aria-labelledby="ref" placeholder="Placeholder">')
    check("accname: aria-labelledby outranks placeholder", "referenced",
          d.select("#b")[0].accessible_name)

    d = _doc('<label for="c">From label</label>'
             '<input id="c" placeholder="Placeholder">')
    check("accname: label[for] outranks placeholder", "from label",
          d.select("#c")[0].accessible_name)

    d = _doc('<label class="r"><input type="checkbox" id="d"> Wrapping text</label>')
    check("accname: wrapping label supplies the name", "wrapping text",
          d.select("#d")[0].accessible_name)

    d = _doc('<input id="e" placeholder="Only placeholder">')
    check("accname: placeholder is the last resort before text",
          "only placeholder", d.select("#e")[0].accessible_name)

    # -- 2. Implied ARIA roles for the controls a checkout page uses.
    d = _doc('<input type="checkbox" id="f"><input type="radio" id="g">'
             '<select id="h"></select><button id="i">x</button>'
             '<input type="email" id="j">')
    got = tuple(d.select(f"#{x}")[0].role for x in "fghij")
    check("implied roles: checkbox/radio/combobox/button/textbox",
          ("checkbox", "radio", "combobox", "button", "textbox"), got)

    # -- 3. An explicit role overrides the implied one.
    d = _doc('<div role="button" id="k">Press</div>')
    check("explicit role overrides implied", "button", d.select("#k")[0].role)

    # -- 4. Name similarity is asymmetric, and that asymmetry is the point.
    hi = name_sim("Apply", "Apply code")
    lo = name_sim("Remove Ceramic Mug", "Remove")
    # The property that matters is which side of the decisive line each lands
    # on, not the size of the gap: a rename must stay a candidate for healing
    # while a truncated name must not.
    check("name_sim: rename stays healable, truncation does not",
          "rename > 0.60 > truncation", f"{hi:.2f} > 0.60 > {lo:.2f}",
          tolerance="ordering", ok=hi > 0.60 > lo)
    check("name_sim: unrelated labels score low", "< 0.45",
          f"{name_sim('Place order', 'Save for later'):.2f}",
          tolerance="< 0.45", ok=name_sim("Place order", "Save for later") < 0.45)
    check("name_sim: identical strings score 1.00", 1.0,
          name_sim("Total", "Total"))

    # -- 5. The taxonomy claim the talk opens with.
    coll = signature_collisions()
    worst = max(len(v) for v in coll.values())
    check("taxonomy: one stack trace covers >= 6 causes", ">= 6", worst,
          tolerance=">= 6", ok=worst >= 6)
    check("taxonomy: 10 causes collapse to 4 distinct traces", 4, len(coll))

    # -- 6. Mutation operators must produce code that compiles and differs.
    target = ROOT / "app" / "pricing.py"
    mutants = generate(target)
    compiles = sum(1 for m in mutants
                   if _compiles(m.source) and m.source != target.read_text())
    check("mutation: every mutant compiles and differs from the original",
          len(mutants), compiles)
    check("mutation: operator families represented", ">= 5",
          len({m.operator for m in mutants}), tolerance=">= 5",
          ok=len({m.operator for m in mutants}) >= 5)

    # -- 7. The full pipeline. Escape rate is the load-bearing assertion.
    from flakelab.config import run_all
    E = run_all()
    check("escape audit: tuned configuration masks no real regression",
          0, E.heal.confusion.escape)
    check("escape audit: a recall-tuned configuration does mask some",
          "> 0", E.heal_permissive.confusion.escape, tolerance="> 0",
          ok=E.heal_permissive.confusion.escape > 0)
    check("escape audit: heal rate is identical across configurations",
          True,
          E.heal.confusion.heal_rate == E.heal_permissive.confusion.heal_rate
          == E.heal_structure_first.confusion.heal_rate)

    # -- 8. Classification under degraded evidence: a floor, not an equality.
    from flakelab.suite import DEFAULT, observations, simulate
    injs = simulate(DEFAULT)
    truth = {id(o): inj.cause for inj in injs for o in inj.observations}
    from flakelab.triage import triage
    rep = triage(observations(injs, DEFAULT))
    acc = 100.0 * sum(1 for c in rep.classifications
                      if truth[id(c.observation)] == c.cause) / len(rep.classifications)
    check("triage: accuracy under 18% evidence loss", ">= 90%", f"{acc:.1f}%",
          tolerance=">= 90%", ok=acc >= 90.0)
    check("triage: nothing lands in the unclassified bucket", 0, rep.unknown)

    # -- 9. Clustering must not lose or invent failures.
    total = sum(r.count for r in rep.root_causes)
    check("clustering: every failure belongs to exactly one cause",
          rep.failures, total)

    # -- 10. The greedy prune must preserve every kill.
    from flakelab.config import SOURCE_SUITE, TARGET
    from flakelab.mutation import evaluate as mutation_evaluate
    rep_src = mutation_evaluate(SOURCE_SUITE, TARGET, generate(TARGET))
    pr = prune(rep_src)
    kept_kills = set()
    for t in pr.kept:
        kept_kills |= rep_src.kills[t]
    all_kills = set().union(*rep_src.kills.values())
    check("prune: the minimal cover kills everything the full suite kills",
          len(all_kills), len(kept_kills))
    check("prune: and it is smaller than the suite",
          f"< {rep_src.tests_run}", pr.kept_count, tolerance="< suite size",
          ok=pr.kept_count < rep_src.tests_run)

    # -- 11. Confusion-matrix arithmetic.
    c = Confusion()
    for _ in range(8):
        c.add(benign=True, healed=True)
    for _ in range(2):
        c.add(benign=True, healed=False)
    for _ in range(1):
        c.add(benign=False, healed=True)
    for _ in range(3):
        c.add(benign=False, healed=False)
    check("confusion: heal rate = TP / benign", 80.0, c.heal_rate)
    check("confusion: escape rate = escapes / regressions", 25.0, c.escape_rate)
    check("confusion: precision = TP / (TP + escapes)", "88.9%",
          f"{c.precision:.1f}%")

    # -- 12. Pricing arithmetic against the published Ontario rate.
    from app.pricing import Customer, LineItem, quote_cart
    q = quote_cart([LineItem("X", 10000, 1, "standard")], Customer(province="ON"))
    # $100 at 10% volume = $90 taxable, HST 13% = $11.70, plus $9.95 shipping
    # which is itself taxable: 13% of (9000 + 995) = 1299.
    check("pricing: Ontario HST 13% on goods plus shipping", 1299, q.tax_cents)
    check("pricing: percentages round half-up in integer cents", 251,
          quote_cart([LineItem("X", 5010, 1)], Customer()).discount_cents)

    # -- 13. The specimen, and whether the harness actually catches it.
    import importlib

    from flakelab import adversary, harness
    # Aliased: a bare `check` would shadow this module's own helper and
    # turn every earlier call into an UnboundLocalError.
    from flakelab.properties import Case
    from flakelab.properties import check as check_properties

    specimen = importlib.import_module("app.pricing_ai")
    reference = importlib.import_module("app.pricing")

    check("specimen: declares its own spec violations", 4,
          len(specimen.KNOWN_VIOLATIONS))

    adv_bad = adversary.search(specimen, budget=4000)
    adv_ok = adversary.search(reference, budget=4000)
    check("adversary: finds a counterexample for every violation", 4,
          len(adv_bad.violations))
    check("adversary: no false positives against the reference", 0,
          len(adv_ok.violations))
    check("adversary: every counterexample cites a spec rule", True,
          all(v.rule for v in adv_bad.violations))
    check("adversary: counterexamples stay above the plausibility floor",
          True, all(all(u >= 1_00 for _, u, _, _ in v.case.items)
                    for v in adv_bad.violations),
          tolerance=">= $1.00")

    found = set()
    for v in adv_bad.violations:
        found |= {r.strip() for r in v.rule.split(",")}
    check("harness: rules found match rules violated exactly",
          sorted(harness.sorted_rules({r for r, _ in specimen.KNOWN_VIOLATIONS})),
          sorted(harness.sorted_rules(found)))

    # -- 14. The experiment: spec-blind beats source-aware.
    check("experiment: source-aware suite is GREEN on the buggy specimen",
          True, not E.experiment.source_aware.caught_specimen,
          tolerance="the finding")
    check("experiment: spec-blind suite is RED on the buggy specimen",
          True, E.experiment.spec_blind.caught_specimen)
    check("experiment: spec-blind detects more than source-aware", "> 0",
          f"{E.experiment.score_delta:+.1f}pp", tolerance="> 0",
          ok=E.experiment.score_delta > 0)
    check("experiment: with fewer tests", True,
          E.experiment.spec_blind.tests < E.experiment.source_aware.tests)
    check("experiment: spec-blind suite has no internal coupling", 0,
          E.experiment.spec_blind.coupled)

    # -- 15. The harness rules themselves.
    check("harness: no role may approve", True,
          all(not r.may_approve for r in harness.ROLES))
    check("harness: only the mechanical checker may read the source",
          {"author", "mutation_sentinel", "reviewer"},
          {r.key for r in harness.ROLES if r.reads_source})
    check("harness: rule ids sort numerically", ["S6", "S8", "S9", "S10"],
          harness.sorted_rules(["S10", "S6", "S9", "S8"]))
    check("gate: blocks the specimen as submitted", False,
          E.verification.verdict.approved)
    check("gate: approves once the findings are acted on", True,
          E.verdict_after.approved)
    check("gate: redundant checkers warn rather than block", True,
          any(c.advisory for c in E.verification.verdict.conditions))

    # -- 16. Properties must not fire on a correct implementation.
    clean = 0
    for i in range(400):
        c = Case((("A", 1_00 * (1 + i % 400), 1 + i % 3,
                   ("standard", "grocery", "giftcard")[i % 3]),),
                 ("none", "silver", "gold")[i % 3], "ON", None)
        clean += len(check_properties(reference, c))
    check("properties: silent against the reference across 400 carts", 0, clean)

    # -- 17. The cassette must be deterministic and complete.
    from flakelab.adjudicator import Adjudicator
    a1, a2 = Adjudicator(mode="replay"), Adjudicator(mode="replay")
    from flakelab.config import heal_pass
    o1, o2 = heal_pass(SEMANTIC_FIRST), heal_pass(SEMANTIC_FIRST)
    check("adjudicator: replay is deterministic",
          (o1.confusion.true_heal, o1.confusion.escape),
          (o2.confusion.true_heal, o2.confusion.escape))
    check("adjudicator: no question went unanswered by the cassette",
          0, len(Adjudicator(mode="replay").misses) if False else _misses())


def _misses() -> int:
    from flakelab.adjudicator import Adjudicator
    from flakelab.config import heal_pass
    adj = Adjudicator(mode="replay")
    from flakelab.corpus import GOLDEN, load, recorded
    from flakelab.heal import heal
    locs = recorded()
    for b in GOLDEN:
        heal(locs[b.locator_key], load(b.version), b.kind, SEMANTIC_FIRST, adj)
    return len(adj.misses)


def _compiles(src: str) -> bool:
    try:
        compile(src, "<m>", "exec")
        return True
    except SyntaxError:
        return False


def main() -> int:
    run()
    width = max(len(c.name) for c in RESULTS) + 2
    print()
    print(f"{'check':<{width}} {'expected':>22} {'actual':>22}  {'tol':<14} ")
    print("-" * (width + 66))
    for c in RESULTS:
        mark = "PASS" if c.ok else "FAIL"
        print(f"{c.name:<{width}} {c.expected[:22]:>22} {c.actual[:22]:>22}  "
              f"{c.tolerance:<14} {mark}")
    passed = sum(1 for c in RESULTS if c.ok)
    print("-" * (width + 66))
    print(f"{passed}/{len(RESULTS)} passed")
    print()
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
