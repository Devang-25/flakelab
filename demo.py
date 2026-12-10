#!/usr/bin/env python3
"""FlakeLab -- the live demo for BrowserStack Day Toronto, December 2026.

    python demo.py              the six acts, paced by Enter
    python demo.py --auto       no pauses, for a dry run
    python demo.py --experiment just the spec-blind experiment
    python demo.py --harness    just the verification harness
    python demo.py --loop       just the self-healing escape audit
    python demo.py --validate   just the reference checks

The question is not "can AI write code" -- it plainly can, in volume. It is:

    When an agent writes the code, who checks it,
    and what are they allowed to know while checking?

Runs offline. No browser, no grid, no API key, about two seconds of compute.
"""
from __future__ import annotations

import argparse
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

sys.path.insert(0, ".")

from flakelab.config import ACTS, run_all
from flakelab.harness import (GUIDELINES, ROLES, ROLE_BY_KEY,
                              sorted_rules)
from flakelab.heal import Decision
from flakelab.taxonomy import SPECS, signature_collisions

console = Console()

DIM = "grey58"
ACC = "bold cyan"
GOOD = "bold green"
BAD = "bold red"
WARN = "yellow"
AUTO = False


def pause(label: str = "next") -> None:
    if AUTO:
        console.print()
        return
    console.print(f"\n[{DIM}]— enter for {label} —[/]", end="")
    try:
        input()
    except EOFError:
        pass


def act_header(act) -> None:
    console.print()
    console.rule(f"[{ACC}]Act {act.n} · {act.title}", style="grey35")
    console.print(f"[{DIM}]{act.question}[/]\n")


def takeaway(text: str) -> None:
    console.print(Panel(Text(text, style="bold white"), border_style="cyan",
                        padding=(0, 2)))


# ---------------------------------------------------------------- act 1
def act_specimen(E) -> None:
    act_header(ACTS[0])
    x = E.experiment
    sa = x.source_aware
    v = E.verification

    t = Table.grid(padding=(0, 3))
    t.add_column(style=DIM, justify="right")
    t.add_column(style="white")
    t.add_row("the task", "implement spec/pricing_spec.md — 12 rules, "
                          "9 invariants")
    t.add_row("what came back", "app/pricing_ai.py — typed, documented, "
                                "integer-cent arithmetic")
    t.add_row("its own tests", f"{sa.tests} tests, written by a model that had "
                               f"read the implementation")
    t.add_row("result", f"[{GOOD}]{sa.tests} passed[/], 0 failed")
    t.add_row("", "")
    t.add_row("[bold]and yet[/bold]", f"[{BAD}]{len(v.known_violations)} "
                                      f"violations of the specification[/]")
    console.print(Panel(t, title="[bold]The code an agent wrote this "
                                 "morning[/bold]",
                        border_style="red", padding=(1, 2)))

    d = Table(box=None, padding=(0, 1))
    d.add_column("rule", style="white", width=6, no_wrap=True)
    d.add_column("what the model got wrong", style=DIM, width=58)
    for rule, detail in v.known_violations:
        text = detail if len(detail) <= 58 else detail[:57] + "…"
        d.add_row(rule, text)
    console.print(Panel(d, title="[bold]Four qualifiers, quietly dropped[/bold]",
                        border_style="grey35", padding=(1, 2)))
    console.print(f"[{DIM}]Not typos. Each one is the main clause of a rule "
                  f"handled correctly\nand the exception missed — which is what "
                  f"generated code actually gets wrong.[/]")
    takeaway(ACTS[0].takeaway)


# ---------------------------------------------------------------- act 2
def act_experiment(E) -> None:
    act_header(ACTS[1])
    x = E.experiment
    console.print(f"[{DIM}]Two suites, same model, same afternoon. One was "
                  f"shown app/pricing_ai.py.\nThe other was shown only "
                  f"spec/pricing_spec.md.[/]\n")

    t = Table(box=None, padding=(0, 1))
    t.add_column("suite", style="white", width=19, no_wrap=True)
    t.add_column("tests", justify="right", width=6)
    t.add_column("cov", justify="right", width=7)
    t.add_column("detection", justify="right", width=10)
    t.add_column("dead", justify="right", width=5)
    t.add_column("the specimen", width=12, no_wrap=True)
    for key in ("human", "spec", "source"):
        p = x.profiles[key]
        verdict = (f"[{GOOD}]caught {p.specimen_failures}[/]"
                   if p.caught_specimen else f"[{BAD}]MISSED[/]")
        t.add_row(p.label[:19], str(p.tests), f"{p.coverage:.1f}%",
                  f"{p.score:.1f}%", str(p.dead), verdict)
    console.print(Panel(t, title=f"[bold]{x.mutants} defects injected; who "
                                 f"noticed?[/bold]",
                        border_style="red", padding=(1, 2)))

    g = Table.grid(padding=(0, 3))
    g.add_column(style=DIM, justify="right")
    g.add_column(style="white")
    sp, sa = x.spec_blind, x.source_aware
    g.add_row("shown the code", f"{sa.tests} tests · {sa.score:.1f}% detection · "
                                f"[{BAD}]missed all four bugs[/]")
    g.add_row("shown the spec", f"{sp.tests} tests · {sp.score:.1f}% detection · "
                                f"[{GOOD}]caught all four[/]")
    g.add_row("", "")
    g.add_row("difference", f"[{GOOD}]{x.score_delta:+.1f} points of detection "
                            f"with {sa.tests - sp.tests} fewer tests[/]")
    g.add_row("and", f"the spec-blind suite beats the hand-written one too "
                     f"({sp.score:.1f}% vs {x.human.score:.1f}%)")
    g.add_row("", "")
    g.add_row("the change", "one line of the prompt: do not attach the "
                            "implementation")
    console.print(Panel(g, title="[bold]Same model. Same task. One "
                                 "difference.[/bold]",
                        border_style="green", padding=(1, 2)))
    console.print(f"[{DIM}]A verifier shown the code describes the code. "
                  f"A verifier shown only the\nspecification has to decide what "
                  f"correct means — it has nothing to copy.[/]")
    takeaway(ACTS[1].takeaway)


# ---------------------------------------------------------------- act 3
def act_harness(E) -> None:
    act_header(ACTS[2])
    v = E.verification

    t = Table(box=None, padding=(0, 1))
    t.add_column("role", style="white", width=19, no_wrap=True)
    t.add_column("may read", style=DIM, width=14, no_wrap=True)
    t.add_column("model", justify="center", width=6)
    t.add_column("approve", justify="center", width=8)
    t.add_column("found", width=20, no_wrap=True)
    for role in ROLES:
        res = v.by_role(role.key)
        flagged = sorted_rules(res.rules_flagged) if res else []
        found = (f"[{GOOD}]{', '.join(flagged)}[/]" if flagged
                 else f"[{DIM}]—[/]")
        t.add_row(role.name, "+".join(r.value for r in role.reads)[:14],
                  "yes" if role.is_model else f"[{DIM}]no[/]",
                  f"[{BAD}]never[/]", found)
    console.print(Panel(t, title="[bold]Six roles. Nothing may approve.[/bold]",
                        border_style="cyan", padding=(1, 2)))

    c = Table.grid(padding=(0, 3))
    c.add_column(style=DIM, justify="right")
    c.add_column(style="white")
    c.add_row("violations present", ", ".join(sorted_rules(v.rules_violated)))
    c.add_row("violations found",
              f"[{GOOD}]{', '.join(sorted_rules(v.rules_found))}[/]")
    c.add_row("missed", f"[{GOOD}]none[/]" if not v.missed_rules
              else f"[{BAD}]{', '.join(sorted_rules(v.missed_rules))}[/]")
    c.add_row("", "")
    adv = v.by_role("adversary")
    c.add_row("the adversary", f"{v.adversary_cases:,} carts in "
                               f"{v.adversary_seconds:.2f}s, no model involved")
    console.print(Panel(c, border_style="green", padding=(1, 2)))

    if v.counterexamples:
        x = Table(box=None, padding=(0, 1))
        x.add_column("", style="white", width=5, no_wrap=True)
        x.add_column("the smallest cart that breaks it", style=DIM, width=40,
                     no_wrap=True)
        x.add_column("", width=24, no_wrap=True)
        for ce in v.counterexamples:
            cart = ce.case.short()
            x.add_row(f"{ce.pid}", cart[:40] if len(cart) <= 40 else cart[:39] + "…",
                      f"spec {ce.rule}")
        console.print(Panel(x, title="[bold]Shrunk counterexamples — a cart, "
                                     "not a stack trace[/bold]",
                            border_style="grey35", padding=(1, 2)))

    if v.pairs:
        i = Table.grid(padding=(0, 3))
        i.add_column(style=DIM, justify="right")
        i.add_column(style="white")
        for p in v.pairs:
            flag = f"  [{WARN}]<- one checker, two invoices[/]" if p.redundant else ""
            i.add_row(f"{p.a} vs {p.b}", f"{p.overlap:.0%} overlap{flag}")
        i.add_row("", "")
        i.add_row("reading", "both derive from the same spec, so here they are")
        i.add_row("", "one check wearing two hats — worth knowing")
        i.add_row("", "before calling it defence in depth")
        console.print(Panel(i, title="[bold]Are the checkers actually "
                                     "different?[/bold]",
                            border_style="yellow", padding=(1, 2)))
    takeaway(ACTS[2].takeaway)


# ---------------------------------------------------------------- act 4
def act_loop(E) -> None:
    act_header(ACTS[3])
    console.print(f"[{DIM}]Agents write the code. Agents write the tests. And "
                  f"when a test goes red,\nagents are increasingly trusted to "
                  f"fix the test. Follow that round.[/]\n")

    t = Table(box=None, padding=(0, 1))
    t.add_column("how the healer was configured", style="white", width=32,
                 no_wrap=True)
    t.add_column("broken tests fixed", justify="right", width=18)
    t.add_column("score", justify="right", width=7)
    t.add_column("REAL BUGS HIDDEN", justify="right", width=18)
    plain = ["tuned to fix as much as possible",
             "matching on where things sit",
             "matching on what things are"]
    for st, label in zip(("permissive", "structure", "semantic"), plain):
        o = {"permissive": E.heal_permissive,
             "structure": E.heal_structure_first,
             "semantic": E.heal}[st]
        c = o.confusion
        safe = c.escape == 0
        t.add_row(label, f"{c.true_heal} of {c.benign}", f"{c.heal_rate:.0f}%",
                  f"[{GOOD if safe else BAD}]{c.escape} of {c.regressions}[/]")
    console.print(Panel(t, title="[bold]Same engine. Same page. Same "
                                 "score.[/bold]",
                        border_style="red", padding=(1, 2)))
    console.print(f"[bold]All three fixed "
                  f"{E.heal.confusion.heal_rate:.0f}% of the harmless "
                  f"breakage.[/bold] The score cannot separate them.\n")

    d = Table(box=None, padding=(0, 1))
    d.add_column("", style="white", width=6, no_wrap=True)
    d.add_column("what stopped it", style=DIM, width=42, no_wrap=True)
    d.add_column("", width=20, no_wrap=True)
    d.add_row("3 of 6", "the element was found and the value was wrong",
              f"[{GOOD}]a rule[/]")
    d.add_row("1 of 6", "three candidates, one identical label",
              f"[{GOOD}]refusing to guess[/]")
    d.add_row("2 of 6", "“Save for later” is not a submit button",
              f"[{GOOD}]the model declined[/]")
    console.print(Panel(d, title="[bold]What refused the six, in the safe "
                                 "configuration[/bold]",
                        border_style="green", padding=(1, 2)))
    takeaway(ACTS[3].takeaway)


# ---------------------------------------------------------------- act 5
def act_volume(E) -> None:
    act_header(ACTS[4])
    b = E.baseline
    coll = signature_collisions()
    worst = max(coll.items(), key=lambda kv: len(kv[1]))

    t = Table(box=None, padding=(0, 2))
    t.add_column("root cause", style="white", width=24)
    t.add_column("what the developer sees", style=DIM)
    for cause in worst[1]:
        t.add_row(cause.value.replace("_", " ").lower(),
                  SPECS[cause].stack_signature)
    console.print(Panel(t, title=f"[bold]{len(worst[1])} unrelated problems, "
                                 f"one error message[/bold]",
                        border_style="red", padding=(1, 2)))

    g = Table.grid(padding=(0, 3))
    g.add_column(style=DIM, justify="right")
    g.add_column(style="white")
    g.add_row("red test runs", f"{b.failures} across {b.red_tests} tests")
    g.add_row("error messages", f"{b.distinct_signatures}")
    g.add_row("actual problems", f"[bold]{b.root_causes}[/bold]")
    g.add_row("", "")
    g.add_row("sorting, per test", f"{b.minutes_by_symptom()/60:.1f} hours")
    g.add_row("sorting, per cause", f"[{GOOD}]{b.minutes_by_cause()/60:.1f} "
                                    f"hours[/]")
    g.add_row("AI calls needed", f"[{GOOD}]0[/]")
    console.print(Panel(g, title="[bold]Group by evidence, not by error "
                                 "message[/bold]",
                        border_style="green", padding=(1, 2)))
    takeaway(ACTS[4].takeaway)


# ---------------------------------------------------------------- act 6
def act_gate(E) -> None:
    act_header(ACTS[5])
    v = E.verification

    for title, verdict, colour in (
            ("as the agent submitted it", v.verdict, "red"),
            ("after acting on the findings", E.verdict_after, "green")):
        t = Table(box=None, padding=(0, 1))
        t.add_column("condition", style="white", width=30, no_wrap=True)
        t.add_column("", width=6, no_wrap=True)
        t.add_column("", style=DIM, width=36)
        for c in verdict.conditions:
            if c.satisfied:
                mark = f"[{GOOD}]PASS[/]"
            elif c.advisory:
                mark = f"[{WARN}]WARN[/]"
            else:
                mark = f"[{BAD}]BLOCK[/]"
            t.add_row(c.name, mark, c.detail[:36])
        head = ("APPROVED" if verdict.approved else "BLOCKED")
        console.print(Panel(
            t, title=f"[bold]{head} — {title}[/bold]",
            border_style=colour, padding=(1, 2)))

    g = Table.grid(padding=(0, 3))
    g.add_column(style=DIM, justify="right")
    g.add_column(style="white")
    g.add_row("note", "every condition is mechanical")
    g.add_row("", "no agent has a vote, including the reviewer")
    g.add_row("", f"[{DIM}]an approval you can talk an agent into is not an "
                  f"approval[/]")
    console.print(Panel(g, border_style="cyan", padding=(1, 2)))
    takeaway(ACTS[5].takeaway)


# ------------------------------------------------------------- extras
def extra_guidelines(E) -> None:
    console.rule(f"[{ACC}]The guidelines, in one place", style="grey35")
    t = Table(box=None, padding=(0, 1))
    t.add_column("", style="white", width=46, no_wrap=True)
    t.add_column("", style=DIM, width=30)
    for title, why in GUIDELINES:
        t.add_row(title, why[:30] + ("…" if len(why) > 30 else ""))
    console.print(Panel(t, border_style="cyan", padding=(1, 2)))


def extra_cost(E) -> None:
    console.rule(f"[{ACC}]Where the model goes decides the bill", style="grey35")
    a = E.arch
    t = Table(box=None, padding=(0, 2))
    t.add_column("architecture", style="white", width=36)
    t.add_column("calls / run", justify="right", width=12)
    t.add_column("$ / month", justify="right", width=12)
    t.add_row("a model behind every selector",
              f"{a.per_selector_calls_per_run:,}",
              f"[{BAD}]${a.per_selector_usd_per_month:,.0f}[/]")
    t.add_row("a model on the ambiguous tail only", f"{a.tiered_calls_per_run}",
              f"[{GOOD}]${a.tiered_usd_per_month:.2f}[/]")
    console.print(Panel(t, title=f"[bold]{a.ratio:,.0f}x — same traffic, same "
                                 f"model, different place in the stack[/bold]",
                        border_style="cyan", padding=(1, 2)))


def extra_counterexamples(E) -> None:
    console.rule(f"[{ACC}]The counterexamples in full", style="grey35")
    for ce in E.verification.counterexamples:
        t = Table.grid(padding=(0, 2))
        t.add_column(style=DIM, justify="right")
        t.add_column(style="white")
        t.add_row("cart", ce.case.describe())
        t.add_row("breaks", f"spec rule {ce.rule}")
        t.add_row("why", ce.detail)
        t.add_row("shrunk", f"{ce.shrink_steps} steps to the minimum")
        console.print(Panel(t, title=f"[bold]{ce.pid}[/bold]",
                            border_style="red", padding=(0, 2)))


def main() -> int:
    global AUTO
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--auto", action="store_true", help="no pauses")
    ap.add_argument("--experiment", action="store_true")
    ap.add_argument("--harness", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--validate", action="store_true")
    args = ap.parse_args()
    AUTO = args.auto

    if args.validate:
        from bench.validate import main as validate
        return validate()

    console.print()
    console.print(Panel(
        Text.from_markup(
            "[bold white]AI in Testing: From Flaky Tests to Self-Healing "
            "Test Suites[/]\n"
            f"[{DIM}]Devang Sharma · BrowserStack Day Toronto · "
            f"December 2026[/]\n\n"
            "[bold cyan]AI writes the code now. Who checks it?[/]\n"
            "[white]Everything here runs offline: no browser, no grid, "
            "no API key.[/]"),
        border_style="cyan", padding=(1, 3)))

    with console.status("[cyan]writing, verifying, searching, pricing…"):
        E = run_all()

    if args.experiment:
        act_experiment(E)
        return 0
    if args.harness:
        act_harness(E)
        extra_counterexamples(E)
        return 0
    if args.loop:
        act_loop(E)
        return 0

    for fn, nxt in ((act_specimen, "the experiment"),
                    (act_experiment, "the harness"),
                    (act_harness, "the loop"),
                    (act_loop, "the volume problem"),
                    (act_volume, "the merge gate"),
                    (act_gate, "the extras")):
        fn(E)
        pause(nxt)

    console.rule(f"[{ACC}]Extras", style="grey35")
    console.print(f"  [bold]g[/bold]  the guidelines, in one place\n"
                  f"  [bold]x[/bold]  the counterexamples in full\n"
                  f"  [bold]c[/bold]  where the model goes, and what it costs\n"
                  f"  [bold]q[/bold]  quit\n")
    if AUTO:
        extra_guidelines(E); extra_counterexamples(E); extra_cost(E)
        return 0
    while True:
        try:
            k = input("> ").strip().lower()
        except EOFError:
            break
        if k == "q":
            break
        elif k == "g":
            extra_guidelines(E)
        elif k == "x":
            extra_counterexamples(E)
        elif k == "c":
            extra_cost(E)
    console.print(f"\n[{DIM}]github.com/Devang-25/flakelab[/]\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
