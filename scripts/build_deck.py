#!/usr/bin/env python3
"""Generate the BrowserStack Day deck.

Every figure is read from bench/deck_numbers.json, which is produced by the
pipeline. Nothing on a slide is typed by hand, so the deck cannot disagree with
the demo running three feet away from it.

    python scripts/snapshot_numbers.py && python scripts/build_deck.py \
        && python scripts/lint_deck.py
"""
from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
N = json.loads((ROOT / "bench" / "deck_numbers.json").read_text())
OUT = (ROOT / "slides" /
       "AI in Testing — BrowserStack Day Toronto 2026 — Devang Sharma.pptx")

# -- design system (matched to the ClueCon and LLM Day decks) -------------
NAVY = RGBColor(0x16, 0x32, 0x4F)
BLUE = RGBColor(0x2E, 0x74, 0xB5)
DEEP = RGBColor(0x1F, 0x4E, 0x79)
SLATE = RGBColor(0x5A, 0x6B, 0x7B)
MUTED = RGBColor(0x7F, 0x97, 0xA8)
GREEN = RGBColor(0x2E, 0x8B, 0x57)
ORANGE = RGBColor(0xE8, 0x86, 0x2A)
RED = RGBColor(0xC0, 0x39, 0x2B)
DARKBG = RGBColor(0x0B, 0x1B, 0x2E)
DARK2 = RGBColor(0x12, 0x28, 0x40)
PANEL = RGBColor(0xEE, 0xF2, 0xF6)
PANEL2 = RGBColor(0xF3, 0xF6, 0xFA)
PANELG = RGBColor(0xE4, 0xEF, 0xE7)
PANELR = RGBColor(0xFA, 0xEC, 0xEA)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PALE = RGBColor(0xCF, 0xDD, 0xEA)

FONT = "Helvetica Neue"
MONO = "Menlo"
FOOTER = "AI in Testing  ·  Devang Sharma  ·  BrowserStack Day Toronto 2026"

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)


def slide(dark: bool = False):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0,
                            prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = DARKBG if dark else WHITE
    bg.line.fill.background()
    bg.shadow.inherit = False
    return s


def tb(s, x, y, w, h, text, size=14, color=NAVY, bold=False,
       align=PP_ALIGN.LEFT, font=FONT, italic=False, spacing=1.0,
       anchor=MSO_ANCHOR.TOP):
    box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = 0
    tf.margin_top = tf.margin_bottom = 0
    for i, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        r = p.add_run()
        r.text = line
        r.font.name = font
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.italic = italic
        r.font.color.rgb = color
    return box


def card(s, x, y, w, h, fill=PANEL, line=None, radius=0.06):
    sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                            Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(1)
    sh.shadow.inherit = False
    try:
        sh.adjustments[0] = radius
    except Exception:
        pass
    return sh


def bar(s, x, y, w, h, color):
    sh = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                            Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = color
    sh.line.fill.background()
    sh.shadow.inherit = False
    return sh


def badge(s, x, y, d, text, color, size=13, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(d), Inches(d))
    sh.fill.solid()
    sh.fill.fore_color.rgb = color
    sh.line.fill.background()
    sh.shadow.inherit = False
    p = sh.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = WHITE
    return sh


def head(s, title, kicker=None, n=None, dark=False, eyebrow=None):
    y = 0.42
    if eyebrow:
        tb(s, 0.70, 0.40, 12.0, 0.28, eyebrow.upper(), 10.5, BLUE, True)
        y = 0.70
    tb(s, 0.70, y, 12.0, 0.72, title, 29, WHITE if dark else NAVY, True)
    bar(s, 0.72, y + 0.84, 1.70, 0.045, BLUE)
    if kicker:
        tb(s, 0.70, y + 1.04, 11.9, 0.45, kicker, 14.5, PALE if dark else SLATE)
    if n is not None:
        tb(s, 0.70, 7.02, 9.0, 0.32, FOOTER, 9, MUTED)
        tb(s, 12.00, 7.02, 1.0, 0.32, str(n), 9, MUTED, align=PP_ALIGN.RIGHT)


SPEC, SPM, EX, HN, LP, VOL, AR = (N["spec"], N["specimen"], N["experiment"],
                                  N["harness"], N["loop"], N["volume"],
                                  N["architecture"])
SUITES = {s["key"]: s for s in EX["suites"]}


def big(s, x, y, w, value, label, color=NAVY, size=44, lsize=11.5):
    tb(s, x, y, w, 0.66, value, size, color, True)
    tb(s, x, y + 0.68, w, 0.48, label, lsize, SLATE, spacing=1.12)


# ============================================================ 1 · title
s = slide(dark=True)
bar(s, 0, 0, 13.333, 0.10, BLUE)
tb(s, 0.90, 1.88, 11.0, 0.40,
   "B R O W S E R S T A C K   D A Y   ·   T O R O N T O   ·   D E C E M B E R   2 0 2 6",
   12, BLUE, True)
tb(s, 0.85, 2.26, 11.8, 0.92, "AI in Testing", 50, WHITE, True)
tb(s, 0.87, 3.16, 11.8, 0.80,
   "From Flaky Tests to Self-Healing Test Suites", 26, PALE)
bar(s, 0.92, 4.14, 2.2, 0.03, BLUE)
tb(s, 0.90, 4.40, 11.5, 0.46,
   "AI writes the code now. Who checks it?", 22, BLUE, True)
tb(s, 0.90, 4.98, 7.4, 1.10,
   "Devang Sharma\nStaff AI Engineer @ Meta   ·   prev. Amazon, Cisco", 15, PALE)
card(s, 8.60, 4.80, 3.85, 1.45, DARK2)
tb(s, 8.85, 5.02, 3.4, 0.35, "LIVE DEMO + OPEN SOURCE", 10.5, BLUE, True)
tb(s, 8.85, 5.42, 3.4, 0.70, "github.com/Devang-25/\nflakelab", 12, WHITE,
   font=MONO)
tb(s, 0.90, 6.42, 11.5, 0.60,
   "Self-healing selectors, failure classification, AI-authored tests — and the "
   "one measurement\nthat separates the tooling that helps from the tooling "
   "that hides bugs.", 13, MUTED, spacing=1.2)

# ============================================================ 2 · the shift
s = slide()
head(s, "You came for flaky tests. Let me widen it slightly.",
     None, 2, eyebrow="1 · the problem")
tb(s, 0.70, 1.84, 12.0, 0.44,
   "Flaky suites, self-healing selectors, AI-written tests — all of it is in "
   "here, and all of it turns out to be\none problem wearing three hats.",
   14, SLATE, spacing=1.18)
card(s, 0.70, 2.42, 12.0, 1.00, PANEL, BLUE)
tb(s, 1.05, 2.62, 11.3, 0.62,
   "Code review was the quality gate. It does not scale to machine output.",
   23, DEEP, True)
tb(s, 0.70, 3.58, 12.0, 0.36, "WHAT CHANGED", 11, BLUE, True)
rows = [
    ("Volume", "A team with agents produces more diff per day than it can "
     "read per week. The reviewer became the bottleneck, so the reviewing "
     "quietly stopped."),
    ("Uniformity", "Generated code is clean, typed, commented and "
     "plausible. It reads as reviewed-already, which is the opposite of what "
     "it is."),
    ("Failure mode", "It is rarely a typo. It is the main clause of a "
     "requirement handled correctly and the exception dropped — exactly the "
     "thing skim-reading misses."),
]
y = 3.96
for t, d in rows:
    card(s, 0.70, y, 12.0, 0.78, PANEL2)
    bar(s, 0.70, y, 0.055, 0.78, BLUE)
    tb(s, 1.10, y + 0.11, 2.3, 0.30, t, 13.5, DEEP, True)
    tb(s, 3.70, y + 0.12, 8.7, 0.56, d, 11.5, SLATE, spacing=1.1)
    y += 0.86
card(s, 0.70, 6.60, 12.0, 0.78, DARKBG)
tb(s, 0.95, 6.74, 11.5, 0.30,
   "So the gate has to move: from a human reading the diff to a machine "
   "verifying the behaviour.", 14, WHITE, True)
tb(s, 0.95, 7.06, 11.5, 0.26,
   "Which makes testing the constraint on shipping speed — and the people who "
   "do it the most leveraged in the building.", 11.5, PALE)

# ============================================================ 3 · the loop
s = slide()
head(s, "The loop nobody draws", None, 3, eyebrow="1 · the problem")
steps = [
    ("1", "An agent writes the code", BLUE),
    ("2", "An agent writes its tests", BLUE),
    ("3", "The tests pass", GREEN),
    ("4", "A test goes red later — an agent fixes the test", ORANGE),
]
y = 1.86
for n_, t, col in steps:
    card(s, 0.70, y, 7.60, 0.66, PANEL2)
    badge(s, 0.90, y + 0.13, 0.40, n_, col, size=12)
    tb(s, 1.46, y + 0.19, 6.6, 0.30, t, 14, NAVY, True)
    y += 0.74
card(s, 8.50, 1.86, 4.20, 2.22, PANELR, RED)
tb(s, 8.80, 2.10, 3.7, 0.30, "QUESTION", 10.5, RED, True)
tb(s, 8.80, 2.46, 3.72, 1.30,
   "At which step\ndid anybody\ncheck the\nbehaviour?", 20, NAVY, True,
   spacing=1.16)
card(s, 0.70, 4.92, 12.0, 1.06, DARKBG)
tb(s, 1.00, 5.10, 11.4, 0.70,
   "Author and verifier are the same model, with the same context and the same "
   "misreading.\nThe tests agree with the code because they were written from "
   "it.", 15.5, WHITE, True, spacing=1.2)
tb(s, 0.70, 6.14, 12.0, 0.36,
   "We have achieved Looks Good To Me at a scale no human has ever Looked.",
   14, SLATE, italic=True)
card(s, 0.70, 6.60, 12.0, 0.70, PANEL, BLUE)
tb(s, 1.00, 6.76, 11.4, 0.36,
   "A green suite is not evidence of correctness. It is evidence of agreement "
   "— and agreement is cheap when both sides read the same file.",
   13.5, DEEP, True)

# ============================================================ 4 · agenda
s = slide()
head(s, "Agenda", "30 minutes, and a working demo in the middle of it.", 4,
     eyebrow="2 · what we'll cover")
ag = [
    ("1", "The problem, exactly", "Why review stopped working, and the one "
     "principle that replaces it.", "4 min", BLUE),
    ("2", "Live demo", "Code an agent wrote, and six checkers arguing about "
     "it. Offline, two seconds.", "7 min", GREEN),
    ("3", "What we built", "The harness, the guardrails, self-healing "
     "selectors and failure triage at volume.", "6 min", GREEN),
    ("4", "Wrap up", "What to do on Monday, and what the QA role becomes.",
     "3 min", ORANGE),
    ("5", "Q&A", "Bring your worst generated pull request.", "9 min", MUTED),
]
y = 2.40
for n_, t, d, dur, col in ag:
    card(s, 0.70, y, 12.0, 0.84, PANEL2)
    badge(s, 0.90, y + 0.20, 0.44, n_, col)
    tb(s, 1.52, y + 0.26, 3.2, 0.32, t, 15, NAVY, True)
    tb(s, 4.90, y + 0.28, 6.3, 0.32, d, 12.5, SLATE)
    tb(s, 11.30, y + 0.28, 1.15, 0.3, dur, 12, MUTED, True,
       align=PP_ALIGN.RIGHT)
    y += 0.92
card(s, 0.70, 7.04, 12.0, 0.0)
tb(s, 0.70, 6.96, 12.0, 0.40,
   "Everything shown is measured, open source, and runs on a laptop with no "
   "network.", 13.5, NAVY, True)

# ============================================================ 5 · principle
s = slide()
head(s, "The principle that replaces code review", None, 5,
     eyebrow="3 · how we solve it")
card(s, 0.70, 1.86, 12.0, 1.22, PANEL, BLUE)
tb(s, 1.05, 2.10, 11.3, 0.76,
   "A verifier that shares the author's blind spot is not a verifier.",
   26, DEEP, True)
tb(s, 0.70, 3.26, 12.0, 0.40, "WHICH GIVES ONE CONCRETE RULE", 11, BLUE, True)
card(s, 0.70, 3.66, 5.85, 1.56, PANELR, RED)
tb(s, 1.00, 3.86, 5.3, 0.30, "SHOWN THE IMPLEMENTATION", 10.5, RED, True)
tb(s, 1.00, 4.20, 5.4, 0.90,
   "It writes tests that describe what\nthe code does. A bug becomes the\n"
   "expected answer.", 13.5, NAVY, spacing=1.18)
card(s, 6.85, 3.66, 5.85, 1.56, PANELG, GREEN)
tb(s, 7.15, 3.86, 5.3, 0.30, "SHOWN ONLY THE SPECIFICATION", 10.5, GREEN, True)
tb(s, 7.15, 4.20, 5.4, 0.90,
   "It has to decide what correct\nmeans. There is nothing to copy\n"
   "from.", 13.5, NAVY, spacing=1.18)
tb(s, 0.70, 5.40, 12.0, 0.40, "SO THE SPEC BECOMES THE ARTIFACT HUMANS REVIEW",
   11, BLUE, True)
items = [
    (f"{SPEC['rules']} rules, {SPEC['invariants']} invariants",
     "small, stable, and worth a senior engineer's afternoon"),
    ("The diff", "large, churning, mostly mechanical — and now machine-checked"),
    ("The asymmetry", "changing a rule needs a human; changing code to match "
     "one does not"),
]
y = 5.80
for t, d in items:
    card(s, 0.70, y, 12.0, 0.44, PANEL2)
    tb(s, 1.00, y + 0.09, 4.0, 0.28, t, 12.5, DEEP, True)
    tb(s, 5.20, y + 0.10, 7.2, 0.28, d, 11.5, SLATE)
    y += 0.50

# ============================================================ 6 · harness
s = slide()
head(s, "Six roles, and nothing may approve",
     "The only interesting column is what each one is allowed to read.", 6,
     eyebrow="3 · how we solve it")
hdr = [(0.95, 3.0, "role", PP_ALIGN.LEFT),
       (4.10, 2.5, "may read", PP_ALIGN.LEFT),
       (6.80, 1.4, "model?", PP_ALIGN.CENTER),
       (8.40, 1.5, "approve?", PP_ALIGN.CENTER),
       (10.20, 2.2, "independent", PP_ALIGN.RIGHT)]
for x, w_, t, al in hdr:
    tb(s, x, 2.30, w_, 0.3, t, 10.5, MUTED, True, align=al)
y = 2.60
for r in HN["roles"]:
    indep = not r["reads_source"] and r["key"] != "author"
    card(s, 0.70, y, 12.0, 0.54, PANELG if indep else PANEL2)
    tb(s, 0.95, y + 0.13, 3.0, 0.3, r["name"], 12.5, NAVY, indep)
    tb(s, 4.10, y + 0.14, 2.5, 0.3, " + ".join(r["reads"]), 11.5, SLATE)
    tb(s, 6.80, y + 0.14, 1.4, 0.3, "yes" if r["is_model"] else "no", 11.5,
       SLATE, align=PP_ALIGN.CENTER)
    tb(s, 8.40, y + 0.13, 1.5, 0.3, "never", 12, RED, True,
       align=PP_ALIGN.CENTER)
    tb(s, 10.20, y + 0.13, 2.2, 0.3,
       "of the author" if indep else "—", 11.5,
       GREEN if indep else MUTED, indep, align=PP_ALIGN.RIGHT)
    y += 0.58
card(s, 0.70, y + 0.10, 5.85, 1.06, PANEL)
tb(s, 1.00, y + 0.24, 5.3, 0.26, "WHY NOTHING APPROVES", 10.5, DEEP, True)
tb(s, 1.00, y + 0.54, 5.4, 0.54,
   "Approval is a mechanical consequence of\nconditions holding — the only kind "
   "you\ncannot talk an agent into.", 11.5, SLATE, spacing=1.12)
card(s, 6.85, y + 0.10, 5.85, 1.06, PANEL)
tb(s, 7.15, y + 0.24, 5.3, 0.26, "WHY ONE CHECKER HAS NO OPINION", 10.5,
   DEEP, True)
tb(s, 7.15, y + 0.54, 5.4, 0.54,
   "Mutation testing cannot be reasoned\nwith. It is arithmetic, so it has "
   "nothing\nto agree with.", 11.5, SLATE, spacing=1.12)

# ============================================================ 7 · guardrails
s = slide()
head(s, "The guardrails", "Six rules. Each exists because of a failure that is "
     "cheap to cause and expensive to find.", 7, eyebrow="3 · how we solve it")
y = 2.26
for i, g in enumerate(HN["guidelines"], 1):
    card(s, 0.70, y, 12.0, 0.74, PANEL2)
    badge(s, 0.90, y + 0.15, 0.44, str(i), GREEN, shape=MSO_SHAPE.OVAL,
          size=12.5)
    tb(s, 1.52, y + 0.11, 5.0, 0.30, g["title"], 13, NAVY, True)
    tb(s, 6.80, y + 0.13, 5.6, 0.52, g["why"], 11, SLATE, spacing=1.1)
    y += 0.82
card(s, 0.70, 7.18, 12.0, 0.0)
tb(s, 0.70, 7.08, 12.0, 0.40,
   "Rule 1 is the one with a number attached. The rest are judgement — but "
   "rule 1 we measured.", 13.5, NAVY, True)

# ============================================================ 8 · DEMO
s = slide(dark=True)
bar(s, 0, 0, 13.333, 0.10, BLUE)
tb(s, 0.85, 1.55, 11.5, 1.5, "Demo", 76, WHITE, True)
bar(s, 0.90, 3.05, 2.2, 0.04, BLUE)
card(s, 0.85, 3.50, 6.4, 1.55, DARK2)
tb(s, 1.15, 3.72, 5.8, 0.3, "RUN IT", 10.5, BLUE, True)
tb(s, 1.15, 4.06, 5.9, 0.50, "python demo.py", 19, WHITE, font=MONO)
tb(s, 1.15, 4.58, 5.9, 0.35, "no browser  ·  no grid  ·  no API key", 11, PALE)
card(s, 7.55, 3.50, 4.9, 1.55, DARK2)
tb(s, 7.85, 3.72, 4.4, 0.3, "THE SPECIMEN", 10.5, BLUE, True)
tb(s, 7.85, 4.06, 4.4, 0.90,
   f"{SPM['own_tests']} tests, all green\n"
   f"{SPM['violations']} spec violations", 13, WHITE, spacing=1.24)
tb(s, 0.90, 5.45, 11.6, 0.50,
   "Code an agent wrote, and six checkers arguing about whether it is "
   "correct.", 16, PALE)
tb(s, 0.90, 6.25, 11.6, 0.40, "github.com/Devang-25/flakelab", 14, BLUE, True,
   font=MONO)

# ============================================================ 9 · specimen
s = slide()
head(s, "The code an agent wrote this morning",
     "Clean, typed, documented. It passes every test it was given.", 9,
     eyebrow="4 · results")
card(s, 0.70, 2.16, 5.85, 1.30, PANELG, GREEN)
tb(s, 1.00, 2.36, 5.3, 0.30, "WHAT THE PIPELINE SAW", 10.5, GREEN, True)
big(s, 1.00, 2.68, 5.3, f"{SPM['own_tests']} / {SPM['own_tests']}",
    "of its own tests passing", GREEN, 32)
card(s, 6.85, 2.16, 5.85, 1.30, PANELR, RED)
tb(s, 7.15, 2.36, 5.3, 0.30, "WHAT WAS ACTUALLY TRUE", 10.5, RED, True)
big(s, 7.15, 2.68, 5.3, f"{SPM['violations']} violations",
    "of the specification it was given", RED, 32)
tb(s, 0.70, 3.66, 12.0, 0.40, "THE FOUR, IN ORDER", 11, BLUE, True)
y = 4.06
for d in SPM["detail"]:
    card(s, 0.70, y, 12.0, 0.54, PANEL2)
    tb(s, 0.95, y + 0.13, 0.8, 0.3, d["rule"], 12.5, DEEP, True)
    tb(s, 2.00, y + 0.14, 10.4, 0.3, d["short"], 12, SLATE)
    y += 0.60
card(s, 0.70, y + 0.14, 12.0, 0.92, DARKBG)
tb(s, 1.00, y + 0.28, 11.4, 0.30,
   "Not typos. Each is the main clause of a rule handled correctly and the "
   "exception dropped.", 14, WHITE, True)
tb(s, 1.00, y + 0.62, 11.4, 0.26,
   "It also wrote the tests. You can see where this is going.", 11.5, PALE,
   italic=True)

# ============================================================ 10 · experiment
s = slide()
head(s, "Same model. Same task. One difference.",
     "One suite was shown the implementation. The other was shown only the "
     "specification.", 10, eyebrow="4 · results")
hdr = [(0.95, 3.6, "who wrote the tests", PP_ALIGN.LEFT),
       (4.80, 1.4, "tests", PP_ALIGN.RIGHT),
       (6.40, 1.6, "coverage", PP_ALIGN.RIGHT),
       (8.20, 1.8, "detection", PP_ALIGN.RIGHT),
       (10.30, 2.1, "THE 4 BUGS", PP_ALIGN.RIGHT)]
for x, w_, t, al in hdr:
    tb(s, x, 2.32, w_, 0.3, t, 10.5, MUTED, True, align=al)
y = 2.66
for key in ("human", "spec", "source"):
    p = SUITES[key]
    good = p["caught"]
    card(s, 0.70, y, 12.0, 0.70, PANELG if good else PANELR)
    tb(s, 0.95, y + 0.20, 3.6, 0.3, p["label"], 13, NAVY, key == "spec")
    tb(s, 4.80, y + 0.20, 1.4, 0.3, str(p["tests"]), 12.5, SLATE,
       align=PP_ALIGN.RIGHT)
    tb(s, 6.40, y + 0.20, 1.6, 0.3, f"{p['coverage']}%", 12.5, SLATE,
       align=PP_ALIGN.RIGHT)
    tb(s, 8.20, y + 0.18, 1.8, 0.32, f"{p['score']}%", 15, NAVY, True,
       align=PP_ALIGN.RIGHT)
    tb(s, 10.30, y + 0.16, 2.1, 0.34,
       f"caught {p['failures']}" if good else "MISSED ALL", 15,
       GREEN if good else RED, True, align=PP_ALIGN.RIGHT)
    y += 0.78
card(s, 0.70, y + 0.10, 12.0, 1.10, DARKBG)
tb(s, 1.00, y + 0.26, 11.4, 0.38,
   f"{EX['score_delta']:+} points of defect detection, with "
   f"{abs(EX['test_delta'])} fewer tests.", 20, WHITE, True)
tb(s, 1.00, y + 0.72, 11.4, 0.30,
   "The change is one line of the prompt: do not attach the implementation.",
   13, PALE)
tb(s, 0.70, y + 1.34, 12.0, 0.62,
   "Note the coverage column. It moved barely at all — which is why a team "
   "watching coverage would\nhave shipped the first row and never known.",
   13.5, NAVY, True, spacing=1.2)

# ============================================================ 11 · who caught
s = slide()
head(s, "Who caught it, and were they really different?",
     None, 11, eyebrow="4 · results")
card(s, 0.70, 1.84, 5.85, 1.34, PANELG, GREEN)
tb(s, 1.00, 2.02, 5.3, 0.28, "THE SCORECARD", 10.5, GREEN, True)
tb(s, 1.00, 2.34, 5.4, 0.76,
   f"violations present   {', '.join(HN['violations_present'])}\n"
   f"violations found     {', '.join(HN['violations_found'])}\n"
   f"missed               none",
   12, NAVY, font=MONO, spacing=1.3)
card(s, 6.85, 1.84, 5.85, 1.34, PANEL, DEEP)
tb(s, 7.15, 2.02, 5.3, 0.28, "THE ADVERSARY", 10.5, DEEP, True)
tb(s, 7.15, 2.34, 5.4, 0.76,
   f"{HN['adversary_cases']:,} carts searched in "
   f"{HN['adversary_seconds']}s,\nall four found and shrunk to a\n"
   f"one-line cart. No model involved.", 12, SLATE, spacing=1.2)
tb(s, 0.70, 3.32, 12.0, 0.36,
   "A counterexample is a cart, not a stack trace:", 12.5, BLUE, True)
y = 3.74
for ce in HN["counterexamples"]:
    card(s, 0.70, y, 12.0, 0.48, PANEL2)
    tb(s, 0.95, y + 0.11, 0.7, 0.28, ce["pid"], 12, DEEP, True)
    tb(s, 1.80, y + 0.11, 3.0, 0.28, ce["cart"][:30], 11.5, NAVY, font=MONO)
    tb(s, 5.10, y + 0.12, 6.3, 0.28, ce["detail"][:66], 10.5, SLATE)
    tb(s, 11.60, y + 0.11, 0.8, 0.28, ce["rule"], 11, MUTED, True,
       align=PP_ALIGN.RIGHT)
    y += 0.54
card(s, 0.70, y + 0.10, 12.0, 1.16, PANELR, ORANGE)
tb(s, 1.00, y + 0.26, 11.4, 0.30,
   f"And the uncomfortable bit: those two checkers overlap "
   f"{int(HN['worst_overlap']*100)}%.", 15, NAVY, True)
tb(s, 1.00, y + 0.60, 11.4, 0.48,
   "Both derive from the same spec, so on this codebase they are one check "
   "wearing two hats.\nI only know that because I measured it — so the gate "
   "warns rather than congratulating me.", 11.5, SLATE, spacing=1.14)

# ============================================================ 12 · the loop
s = slide()
head(s, "And if an agent also fixes the failing tests",
     "The same question, one step later: a healer is a classifier, and its "
     "mistakes hide bugs.", 12, eyebrow="4 · results")
hdr = [(0.95, 4.4, "how the healer was configured", PP_ALIGN.LEFT),
       (5.60, 2.0, "breakage fixed", PP_ALIGN.RIGHT),
       (7.90, 1.6, "score", PP_ALIGN.RIGHT),
       (9.90, 2.5, "REAL BUGS HIDDEN", PP_ALIGN.RIGHT)]
for x, w_, t, al in hdr:
    tb(s, x, 2.30, w_, 0.3, t, 10.5, MUTED, True, align=al)
y = 2.64
for st in LP["strategies"]:
    safe = st["escapes"] == 0
    card(s, 0.70, y, 12.0, 0.70, PANELG if safe else PANELR)
    tb(s, 0.95, y + 0.20, 4.4, 0.3, st["name"], 13, NAVY, safe)
    tb(s, 5.60, y + 0.20, 2.0, 0.3, f"{st['healed']} of {st['benign']}", 12.5,
       SLATE, align=PP_ALIGN.RIGHT)
    tb(s, 7.90, y + 0.18, 1.6, 0.32, f"{st['heal_rate']:.0f}%", 15, NAVY, True,
       align=PP_ALIGN.RIGHT)
    tb(s, 9.90, y + 0.16, 2.5, 0.34, f"{st['escapes']} of {LP['regressions']}",
       17, GREEN if safe else RED, True, align=PP_ALIGN.RIGHT)
    y += 0.78
card(s, 0.70, y + 0.08, 12.0, 0.74, DARKBG)
tb(s, 1.00, y + 0.22, 11.4, 0.44,
   f"All three fixed {LP['heal_rate']:.0f}% of the harmless breakage. The "
   f"score cannot separate them.", 15.5, WHITE, True)
tb(s, 0.70, y + 1.00, 12.0, 0.36,
   "Same shape as the tests: the thing everyone measures could not tell a safe "
   "configuration from a dangerous one.", 13, NAVY, True)
card(s, 0.70, y + 1.46, 5.85, 0.94, PANEL)
tb(s, 1.00, y + 1.60, 5.3, 0.28, "AND THE VOLUME PROBLEM", 10.5, DEEP, True)
tb(s, 1.00, y + 1.90, 5.4, 0.42,
   f"{VOL['worst_signature_count']} unrelated causes emit one error message. "
   f"Grouping by evidence: {VOL['red_executions']} red runs → "
   f"{VOL['root_causes']} problems.", 11.5, SLATE, spacing=1.12)
card(s, 6.85, y + 1.46, 5.85, 0.94, PANELG, GREEN)
tb(s, 7.15, y + 1.60, 5.3, 0.28, "WITH NO AI IN IT AT ALL", 10.5, GREEN, True)
tb(s, 7.15, y + 1.90, 5.4, 0.42,
   f"{VOL['hours_by_symptom']}h of sorting → {VOL['hours_by_cause']}h. "
   f"The cheapest win here needs zero model calls.", 11.5, SLATE, spacing=1.12)

# ============================================================ 13 · monday
s = slide()
head(s, "What to do on Monday", "In this order. The first two are free.", 13,
     eyebrow="5 · wrap up")
steps = [
    ("Write the spec down", "If there is no written statement of intent, there "
     "is nothing to verify against — only the code, which is the problem.",
     "free", MUTED),
    ("Stop showing the implementation to the test writer",
     f"One line of the prompt. Worth {EX['score_delta']:+} points of defect "
     f"detection here, and four live bugs.", "free", BLUE),
    ("Add properties, not just examples",
     "An example asserts one answer somebody had to supply. A property "
     "asserts a relationship nobody did.", "half a day", GREEN),
    ("Keep one checker with no opinion",
     "Mutation testing cannot be argued with. Everything else is a judgement "
     "that can be confidently wrong.", "a day", GREEN),
    ("Make approval mechanical",
     "Agents produce evidence and objections. Nothing merges because something "
     "said it looked fine.", "a sprint", ORANGE),
    ("Measure whether your checkers differ",
     "Defence in depth that all derives from one source of truth is one layer, "
     "billed as several.", "ongoing", RED),
]
y = 2.26
for i, (t, d, tag, col) in enumerate(steps, 1):
    card(s, 0.70, y, 12.0, 0.74, PANEL2)
    badge(s, 0.90, y + 0.15, 0.44, str(i), col, shape=MSO_SHAPE.OVAL, size=12.5)
    tb(s, 1.52, y + 0.11, 4.7, 0.30, t, 13, NAVY, True)
    tb(s, 6.40, y + 0.13, 4.8, 0.52, d, 10.5, SLATE, spacing=1.1)
    tb(s, 11.40, y + 0.22, 1.0, 0.30, tag, 10.5, col, True,
       align=PP_ALIGN.RIGHT)
    y += 0.82
card(s, 0.70, 7.18, 12.0, 0.0)
tb(s, 0.70, 7.08, 12.0, 0.40,
   "And one question for any AI coding tool: “what did your verifier read?” If "
   "the answer is the code, it is not a verifier.", 13.5, NAVY, True)

# ============================================================ 14 · the role
s = slide()
head(s, "What the QA role becomes",
     "Not smaller. Differently placed — and considerably harder to replace.",
     14, eyebrow="5 · wrap up")
rows = [
    ("Owner of the specification",
     "The spec is now the highest-leverage artifact in the repo, and it needs "
     "someone whose instinct is “what happens at the boundary?”. That is a QA "
     "instinct, not a product one.", DEEP),
    ("Designer of the harness",
     "Choosing what each checker may read, and proving they are independent, "
     "is a test-architecture problem. Nobody else in the building thinks about "
     "verification for a living.", GREEN),
    ("Keeper of the mechanical floor",
     "Mutation scores, property suites, escape rates. The numbers that decide "
     "what merges — which means QA now holds the gate rather than queueing "
     "behind it.", BLUE),
    ("Where it goes next",
     "From diagnosis to the fix: the harness already names the broken rule and "
     "the cart. The next step is a reviewable patch, and a human deciding "
     "whether the rule or the code was wrong.", ORANGE),
]
y = 2.26
for t, d, col in rows:
    card(s, 0.70, y, 12.0, 1.12, PANEL2)
    bar(s, 0.70, y, 0.055, 1.12, col)
    tb(s, 1.10, y + 0.16, 4.1, 0.30, t, 13.5, DEEP, True)
    tb(s, 5.50, y + 0.16, 6.9, 0.84, d, 11.5, SLATE, spacing=1.14)
    y += 1.20
card(s, 0.70, 7.06, 12.0, 0.0)
tb(s, 0.70, 6.96, 12.0, 0.40,
   "The volume of code went up by an order of magnitude. The value of knowing "
   "how to verify it went up with it.", 13.5, NAVY, True)

# ============================================================ 15 · thanks
s = slide(dark=True)
bar(s, 0, 0, 13.333, 0.10, BLUE)
tb(s, 0.90, 1.30, 11.5, 0.45, "T H A N K   Y O U", 15, BLUE, True)
tb(s, 0.85, 1.84, 11.8, 1.1, "Questions?", 52, WHITE, True)
tb(s, 0.90, 3.02, 11.4, 0.5,
   "Generated code, verification harnesses, or which step to start with.",
   17, PALE)
card(s, 0.85, 3.86, 3.75, 1.80, DARK2)
tb(s, 1.10, 4.08, 3.3, 0.28, "SPEAKER", 10, BLUE, True)
tb(s, 1.10, 4.42, 3.3, 0.95,
   "Devang Sharma\nStaff AI Engineer @ Meta\n@idevangsharma", 13, WHITE,
   spacing=1.2)
card(s, 4.79, 3.86, 3.75, 1.80, DARK2)
tb(s, 5.04, 4.08, 3.3, 0.28, "THE REPO", 10, BLUE, True)
tb(s, 5.04, 4.42, 3.4, 0.95, "github.com/\nDevang-25/\nflakelab", 12, WHITE,
   font=MONO, spacing=1.2)
card(s, 8.73, 3.86, 3.75, 1.80, DARK2)
tb(s, 8.98, 4.08, 3.3, 0.28, "THE ONE TAKEAWAY", 10, BLUE, True)
tb(s, 8.98, 4.42, 3.4, 1.14,
   "Never let the thing\nthat wrote the code\nwrite its tests.\n"
   "It costs one line.", 12.5, WHITE, spacing=1.22)
tb(s, 0.90, 6.00, 11.5, 0.45,
   f"{EX['score_delta']:+} points of defect detection, {SPM['violations']} live "
   f"bugs caught, and one line of a prompt.", 15, PALE, True)
tb(s, 0.90, 6.44, 11.5, 0.30,
   "Ask any AI coding tool what its verifier was allowed to read.", 12.5,
   MUTED)

OUT.parent.mkdir(parents=True, exist_ok=True)
prs.save(OUT)
print(f"wrote {OUT.name}  ({len(prs.slides._sldIdLst)} slides)")
