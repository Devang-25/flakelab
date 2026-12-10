# Runbook — AI in Testing, BrowserStack Day Toronto 2026

Registered session title: *AI in Testing: From Flaky Tests to Self-Healing Test Suites*.
The deck opens on that name and widens on slide 2 — see PRESENTER_BRIEF §1.

Everything needed to deliver the talk, in the order it is needed.

---

## 1 · Pre-flight (do this the night before)

```bash
cd browserstack_Dec_2026
python3.11 -m venv .venv
.venv/bin/pip install -r requirements-demo.txt

# Four checks. All four must be clean.
.venv/bin/python bench/validate.py            # expect 47/47 passed
.venv/bin/python -m pytest tests/ -q          # expect 59 passed
.venv/bin/python -m pytest tests_human tests_ai_spec tests_ai_source -q   # 211
.venv/bin/python demo.py --auto               # expect a full run, no traceback
```

**Terminal setup.** 80 columns minimum; the tables are laid out for it and will
wrap below that. Font large enough to read from the back — test it from the back
of an empty room, not from your chair. Dark background.

```bash
# Reset scrollback immediately before going on stage.
clear && printf '\e[3J'
```

**Nothing needs the network.** No browser, no grid, no API key. If the venue
Wi-Fi dies mid-talk, nothing changes.

---

## 2 · Timing

| Slides | Section | Target | Running |
|---|---|---|---|
| 1–3 | Problem, and why heal rate is not an answer | 4:00 | 4:00 |
| 4 | Agenda — signpost and move | 0:20 | 4:20 |
| 5–7 | The project, the stack, what to watch for | 4:00 | 8:20 |
| 8 | **Demo** | 6:00 | 14:20 |
| 9–13 | Results and guardrails | 7:00 | 21:20 |
| 14 | The migration path | 2:00 | 23:20 |
| 15 | Q&A | 7:00 | 30:20 |

**If you are running long**, cut in this order:
1. Slide 6 (the stack) — say one sentence: "no browser, and the measured/modelled
   boundary is in the README."
2. Slide 13 (guardrails) — name only rule 1 and rule 3.
3. Slide 10 (triage detail) — the demo already showed it.

**Never cut:** slide 3 (the metric), slide 11 (the escape audit), or Act 4 of the
demo. Those are the talk.

---

## 3 · The deck

`slides/AI in Testing — BrowserStack Day Toronto 2026 — Devang Sharma.pptx`

15 slides. Regenerate after any change to the pipeline:

```bash
.venv/bin/python scripts/snapshot_numbers.py \
  && .venv/bin/python scripts/build_deck.py \
  && .venv/bin/python scripts/lint_deck.py
```

The deck reads `bench/deck_numbers.json` and nothing else, so a slide cannot
disagree with the terminal. If you change a threshold, re-run all three.

---

## 4 · Demo script

```bash
.venv/bin/python demo.py
```

Six acts, each advanced with **Enter**. Total compute ~2 seconds; all the time is
yours.

| Beat | What is on screen | Say |
|---|---|---|
| **Act 1** | 109/109 green, 4 spec violations | "It wrote the tests too. You can see where this is going." |
| **Act 2** | the three suites | **Slow down.** "Shown the code: missed all four. Shown the spec: caught all four." |
| **Act 3** | six roles, 100% overlap | "Nothing missed. And my two checkers are secretly one." |
| **Act 4** | three healer configs | "All 100%. Two, one, zero bugs hidden." |
| **Act 5** | one error message, six causes | "395 red runs, 34 problems, zero AI calls." |
| **Act 6** | BLOCKED → APPROVED | "Same policy, different inputs. No agent got a vote." |

Then the extras prompt. **`x`** is the strongest one — the four counterexamples
in full, each a one-line cart:

```
g    the six guidelines in one place
x    the counterexamples in full       <- use this one
c    where the model goes, and what it costs
q    quit
```

### Single-act fallbacks

If you are short on time or something misbehaves, these run standalone:

```bash
.venv/bin/python demo.py --experiment  # Act 2 only — the headline result
.venv/bin/python demo.py --harness     # Act 3 only, plus the counterexamples
.venv/bin/python demo.py --loop        # Act 4 only — the healing audit
.venv/bin/python demo.py --validate    # the 29 reference checks
.venv/bin/python demo.py --auto        # the whole thing, no pauses
```

---

## 5 · Failure recovery

| Symptom | Do this |
|---|---|
| Tables wrap or look mangled | Terminal is under 80 columns. Widen, re-run. `demo.py --auto` re-renders in a second. |
| `ModuleNotFoundError` | Wrong interpreter. Use `.venv/bin/python` explicitly, never bare `python`. |
| Demo throws anywhere | Fall back to `demo.py --experiment`, which exercises the smallest path. If that also fails, go to slides 9–12 — every number on them is in the deck already. |
| A number on screen differs from the slide | Someone changed a threshold without re-running `snapshot_numbers.py`. Trust the terminal, say so, move on. It is a better look than pretending. |
| "Is that a real browser?" from the floor | "No, and deliberately — the claim is about a scoring algorithm over structure and semantics, which the committed snapshots carry exactly. The grid adapter is one function." Then move on; do not get drawn in. |
| Projector loses the terminal | The scoreboard, escape audit and mutation table are all on slides 9–12. Keep talking. |

---

## 6 · Live-coding insurance

Do not live-code. If someone wants to see the result themselves, this is the
smallest honest thing to run:

```bash
.venv/bin/python -c "
from pathlib import Path
from flakelab.mutation import run_suite
ai = Path('app/pricing_ai.py').read_text()
for name, s in (('spec-blind  ', 'tests_ai_spec/test_pricing_spec.py'),
                ('source-aware', 'tests_ai_source/test_pricing_source.py')):
    r = run_suite(Path(s), ai)
    print(f'{name}  {r.passed:3d} pass  {r.failed:3d} fail')
"
```

Expected output:

```
spec-blind     63 pass   14 fail
source-aware  109 pass    0 fail
```

Two suites, same model, same afternoon, against the same buggy code. One was
shown the implementation. That is the whole talk in six lines of output, and it
is the thing worth running if someone pushes back.

## 7 · After the talk

- Repo link is on slides 1, 8 and 15: `github.com/Devang-25/flakelab`
- The ask: **stop showing the implementation to whatever writes your tests.**
  One line, measured here at +14.3 points of defect detection.
- Expect questions about writing specs for legacy systems, and about
  mutation-testing cost. Both are in the brief's Q&A.
