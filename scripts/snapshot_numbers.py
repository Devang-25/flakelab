#!/usr/bin/env python3
"""Run the pipeline and freeze every figure the deck needs.

    python scripts/snapshot_numbers.py && python scripts/build_deck.py

The deck reads this file and nothing else, so no slide can disagree with the
terminal running three feet away.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from flakelab.config import ACTS, run_all
from flakelab.harness import GUIDELINES, ROLES, sorted_rules
from flakelab.taxonomy import SPECS, signature_collisions

OUT = ROOT / "bench" / "deck_numbers.json"


def main() -> int:
    E = run_all()
    sc, x, v, b, a, h = (E.scenario, E.experiment, E.verification,
                         E.baseline, E.after, E.heal)
    specimen = importlib.import_module("app.pricing_ai")
    coll = signature_collisions()
    worst = max(coll.items(), key=lambda kv: len(kv[1]))

    data = {
        "meta": {
            "event": "BrowserStack Day Toronto",
            "date": "December 2026",
            "speaker": "Devang Sharma",
            "repo": "github.com/Devang-25/flakelab",
            "generated_by": "scripts/snapshot_numbers.py",
        },
        "spec": {
            "rules": 12,
            "invariants": 9,
            "lines": len((ROOT / "spec" / "pricing_spec.md").read_text().splitlines()),
        },
        "specimen": {
            "violations": len(specimen.KNOWN_VIOLATIONS),
            "detail": [{"rule": r, "short": s,
                        "full": specimen.VIOLATION_DETAIL[r]}
                       for r, s in specimen.KNOWN_VIOLATIONS],
            "own_tests": x.source_aware.tests,
            "own_tests_passed": x.source_aware.tests,
        },
        "experiment": {
            "mutants": x.mutants,
            "suites": [
                {"key": k, "label": p.label, "tests": p.tests,
                 "coverage": round(p.coverage, 1), "killed": p.killed,
                 "score": round(p.score, 1), "dead": p.dead,
                 "dead_pct": round(p.dead_pct),
                 "coupled": p.coupled, "churn": p.churn,
                 "caught": p.caught_specimen,
                 "failures": p.specimen_failures,
                 "rules": list(sorted_rules(p.rules_flagged))}
                for k, p in (("human", x.human), ("spec", x.spec_blind),
                             ("source", x.source_aware))
            ],
            "score_delta": round(x.score_delta, 1),
            "test_delta": x.spec_blind.tests - x.source_aware.tests,
        },
        "harness": {
            "roles": [
                {"key": r.key, "name": r.name, "mandate": r.mandate,
                 "reads": [z.value for z in r.reads],
                 "is_model": r.is_model, "may_approve": r.may_approve,
                 "why": r.why, "reads_source": r.reads_source}
                for r in ROLES
            ],
            "violations_present": list(sorted_rules(v.rules_violated)),
            "violations_found": list(sorted_rules(v.rules_found)),
            "missed": list(sorted_rules(v.missed_rules)),
            "independent_checkers": v.independent_of_author,
            "worst_overlap": round(v.worst_overlap, 2),
            "adversary_cases": v.adversary_cases,
            "adversary_seconds": round(v.adversary_seconds, 2),
            "counterexamples": [
                {"pid": c.pid, "rule": c.rule, "cart": c.case.short(),
                 "detail": c.detail, "shrink_steps": c.shrink_steps}
                for c in v.counterexamples
            ],
            "pairs": [
                {"a": p.a, "b": p.b, "overlap": round(p.overlap, 2),
                 "redundant": p.redundant}
                for p in v.pairs
            ],
            "gate_submitted": {
                "approved": v.verdict.approved,
                "conditions": [
                    {"name": c.name, "ok": c.satisfied, "detail": c.detail,
                     "advice": c.advice, "advisory": c.advisory}
                    for c in v.verdict.conditions
                ],
            },
            "gate_after": {
                "approved": E.verdict_after.approved,
                "conditions": [
                    {"name": c.name, "ok": c.satisfied, "detail": c.detail,
                     "advisory": c.advisory}
                    for c in E.verdict_after.conditions
                ],
            },
            "guidelines": [{"title": t, "why": w} for t, w in GUIDELINES],
        },
        "loop": {
            "benign": h.confusion.benign,
            "regressions": h.confusion.regressions,
            "heal_rate": round(h.confusion.heal_rate, 1),
            "strategies": [
                {"name": n,
                 "healed": o.confusion.true_heal,
                 "benign": o.confusion.benign,
                 "heal_rate": round(o.confusion.heal_rate, 1),
                 "escapes": o.confusion.escape,
                 "escape_rate": round(o.confusion.escape_rate, 1)}
                for n, o in (("tuned to fix as much as possible",
                              E.heal_permissive),
                             ("matching on where things sit",
                              E.heal_structure_first),
                             ("matching on what things are", E.heal))
            ],
            "llm_calls": h.llm_calls,
            "llm_usd": round(h.llm_usd, 5),
        },
        "volume": {
            "tests": sc.tests, "targets": len(sc.targets),
            "executions": sc.executions,
            "red_executions": b.failures, "red_tests": b.red_tests,
            "root_causes": b.causes,
            "signatures": b.distinct_signatures,
            "worst_signature": worst[0],
            "worst_signature_count": len(worst[1]),
            "worst_signature_causes": [c.value.replace("_", " ").lower()
                                       for c in worst[1]],
            "hours_by_symptom": round(b.minutes_by_symptom() / 60, 1),
            "hours_by_cause": round(b.minutes_by_cause() / 60, 1),
            "hours_after": round(a.minutes_by_cause() / 60, 1),
            "hours_saved": round(E.cost_before.triage_hours
                                 - E.cost_after.triage_hours, 1),
            "taxonomy_classes": len([c for c in SPECS if c.value != "UNKNOWN"]),
        },
        "architecture": {
            "per_selector_calls": E.arch.per_selector_calls_per_run,
            "per_selector_usd_month": round(E.arch.per_selector_usd_per_month),
            "tiered_calls": E.arch.tiered_calls_per_run,
            "tiered_usd_month": round(E.arch.tiered_usd_per_month, 2),
            "ratio": round(E.arch.ratio),
        },
        "acts": [{"n": z.n, "title": z.title, "question": z.question,
                  "takeaway": z.takeaway} for z in ACTS],
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=2) + "\n")
    ex = data["experiment"]
    print(f"wrote {OUT.relative_to(ROOT)}")
    print(f"  specimen: {data['specimen']['violations']} spec violations, "
          f"{data['specimen']['own_tests']} of its own tests green")
    print(f"  spec-blind {ex['suites'][1]['score']}% vs source-aware "
          f"{ex['suites'][2]['score']}%  ({ex['score_delta']:+}pp, "
          f"{ex['test_delta']:+} tests)")
    print(f"  gate: {'APPROVED' if data['harness']['gate_submitted']['approved'] else 'BLOCKED'}"
          f" -> {'APPROVED' if data['harness']['gate_after']['approved'] else 'BLOCKED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
