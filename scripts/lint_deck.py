#!/usr/bin/env python3
"""Catch layout defects without a renderer.

The two things that actually go wrong when slides are generated from code are
shapes that run off the canvas and text that cannot fit the box it was given.
Both are invisible in the XML and obvious from the back of a room.

    python scripts/lint_deck.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = (ROOT / "slides" /
           "AI in Testing — BrowserStack Day Toronto 2026 — Devang Sharma.pptx")

# Helvetica Neue averages ~0.50 em per character; Menlo ~0.60.
AVG_EM = {"Menlo": 0.60}
DEFAULT_EM = 0.50
LINE_FACTOR = 1.28
EMU = 914400


def main() -> int:
    deck = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    prs = Presentation(deck)
    W, H = prs.slide_width / EMU, prs.slide_height / EMU
    problems: list[str] = []

    for i, s in enumerate(prs.slides, 1):
        for sh in s.shapes:
            if sh.left is None or sh.top is None:
                continue
            x, y = sh.left / EMU, sh.top / EMU
            w = (sh.width or 0) / EMU
            h = (sh.height or 0) / EMU

            if x < -0.01 or y < -0.01 or x + w > W + 0.02 or y + h > H + 0.02:
                problems.append(f"slide {i:>2}: '{sh.name}' out of bounds "
                                f"({x:.2f},{y:.2f} {w:.2f}x{h:.2f})")

            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue

            total = 0.0
            for para in sh.text_frame.paragraphs:
                runs = para.runs
                if not runs:
                    continue
                size = max((r.font.size.pt for r in runs if r.font.size),
                           default=14.0)
                font = next((r.font.name for r in runs if r.font.name), "")
                em = AVG_EM.get(font, DEFAULT_EM)
                text = "".join(r.text for r in runs)
                char_w = size * em / 72.0
                per_line = max(int(w / char_w), 1) if w else 1
                lines = max(1, -(-len(text) // per_line))
                spacing = (para.line_spacing
                           if isinstance(para.line_spacing, float) else 1.0)
                total += lines * size * LINE_FACTOR * spacing / 72.0

            if h and total > h * 1.6:
                problems.append(
                    f"slide {i:>2}: '{sh.name}' text likely overflows "
                    f"(needs ~{total:.2f}in, box {h:.2f}in) :: "
                    f"{sh.text_frame.text[:58].replace(chr(10), ' / ')}")

    if problems:
        print(f"{len(problems)} potential layout issue(s):")
        for p in problems:
            print("  " + p)
        return 1
    print(f"{len(prs.slides._sldIdLst)} slides · no shapes out of bounds · "
          f"no estimated text overflow")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
