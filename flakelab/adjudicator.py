"""The model tier: judgment for the ambiguous tail only.

The deterministic scorer resolves most breaks on its own. What it cannot do is
weigh *meaning*: that "Expedited (2 days)" is the same shipping promise as
"Express (2 days)" while "Express Saver (3 days)" is a different product, or
that agreeing to receive marketing is not agreeing to terms of service. Those
are reading-comprehension problems, and a language model is the right instrument.

The architectural point is where it sits. Putting a model behind every selector
resolution is the obvious design and the wrong one: it is slow, it is
non-deterministic on the hot path, and it costs real money per CI run (the
`economics` module prices both). Here the model is consulted only for breaks the
scorer flagged as ambiguous -- a few calls per run, not tens of thousands.

Offline by default. Calls are served from a committed cassette so the demo runs
with no network and no key; `MODE=live` re-records. Cassette provenance is in
`eval/cassette.json` itself.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from .dom import normalize
from .locator import Fingerprint, Locator

CASSETTE = Path(__file__).resolve().parent.parent / "eval" / "cassette.json"

# Haiku 4.5 is the right tier for this: the task is short, well-scoped reading
# comprehension over a handful of candidates. Pricing as published 2026-12.
MODEL = "claude-haiku-4-5"
USD_PER_MTOK_IN = 1.00
USD_PER_MTOK_OUT = 5.00


@dataclass
class Verdict:
    index: int | None          # None == decline to heal
    reason: str
    tokens_in: int = 0
    tokens_out: int = 0
    cached: bool = True


def build_prompt(locator: Locator, fp: Fingerprint, candidates) -> str:
    """The prompt sent for one adjudication.

    Deliberately narrow. The model is not asked to find the element, rank the
    page, or reason about the test -- the scorer already did that. It is asked
    one question about a shortlist, and it is told that declining is a correct
    answer, because a model that believes it must choose will always choose.
    """
    lines = [
        "A UI test locator stopped resolving after a front-end change.",
        "Decide whether one of the candidate elements is the SAME element the",
        "test was recorded against, or whether the element is genuinely gone.",
        "",
        f"Recorded target ({locator.key}): {locator.description}",
        f"  role            : {fp.role}",
        f"  accessible name : {fp.accessible_name!r}",
        f"  section         : {fp.section!r}",
        f"  nearby text     : {fp.neighbor_text!r}",
        "",
        "Candidates in the new page:",
    ]
    for i, c in enumerate(candidates):
        el = c.element
        lines += [
            f"  [{i}] <{el.name}> role={el.role} score={c.score:.3f}",
            f"      accessible name : {el.accessible_name!r}",
            f"      section         : {el.section!r}",
            f"      nearby text     : {el.neighbor_text!r}",
        ]
    lines += [
        "",
        "Rules:",
        "  - Same element means same purpose for the user, not merely a similar",
        "    label or the same position on the page.",
        "  - If the recorded element looks removed or replaced by something that",
        "    does a different job, answer index=null. A wrong heal hides a real",
        "    bug, which is far worse than escalating to a human.",
        "",
        'Reply as JSON: {"index": <int|null>, "reason": "<one sentence>"}',
    ]
    return "\n".join(lines)


def _key(locator: Locator, fp: Fingerprint, candidates) -> str:
    """Cassette key: stable across runs, sensitive to anything that changes the
    question being asked."""
    payload = json.dumps({
        "locator": locator.key,
        "role": fp.role,
        "name": normalize(fp.accessible_name),
        "section": normalize(fp.section),
        "candidates": [
            {"role": c.element.role,
             "name": normalize(c.element.accessible_name),
             "section": normalize(c.element.section)}
            for c in candidates
        ],
    }, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


class Adjudicator:
    """Callable that resolves one ambiguous break. Counts its own usage."""

    def __init__(self, mode: str | None = None, cassette: Path = CASSETTE):
        self.mode = mode or os.environ.get("FLAKELAB_LLM", "replay")
        self.path = cassette
        self.calls = 0
        self.declines = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.misses: list[dict] = []
        self._data = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text())
            self._data = raw.get("entries", {})
            self.meta = raw.get("meta", {})
        else:
            self.meta = {}

    # -- accounting -----------------------------------------------------
    @property
    def usd(self) -> float:
        return (self.tokens_in / 1e6 * USD_PER_MTOK_IN
                + self.tokens_out / 1e6 * USD_PER_MTOK_OUT)

    def __call__(self, locator: Locator, fp: Fingerprint, candidates) -> Verdict:
        self.calls += 1
        key = _key(locator, fp, candidates)
        hit = self._data.get(key)

        if hit is None:
            if self.mode == "live":
                hit = self._live(locator, fp, candidates, key)
            else:
                # An unrecorded question must not silently become a heal.
                self.misses.append({"key": key, "locator": locator.key})
                return Verdict(None, "no cassette entry for this question "
                                     "(declining rather than guessing)")

        self.tokens_in += hit.get("tokens_in", 0)
        self.tokens_out += hit.get("tokens_out", 0)
        idx = hit.get("index")
        if idx is None:
            self.declines += 1
        return Verdict(idx, hit.get("reason", ""),
                       hit.get("tokens_in", 0), hit.get("tokens_out", 0))

    def _live(self, locator, fp, candidates, key) -> dict:  # pragma: no cover
        """Record a real call. Only runs with FLAKELAB_LLM=live and a key set."""
        import anthropic

        client = anthropic.Anthropic()
        prompt = build_prompt(locator, fp, candidates)
        resp = client.messages.create(
            model=MODEL, max_tokens=300,
            output_config={"format": {"type": "json_schema", "schema": {
                "type": "object",
                "properties": {"index": {"type": ["integer", "null"]},
                               "reason": {"type": "string"}},
                "required": ["index", "reason"],
                "additionalProperties": False}}},
            messages=[{"role": "user", "content": prompt}],
        )
        text = next(b.text for b in resp.content if b.type == "text")
        parsed = json.loads(text)
        entry = {"index": parsed["index"], "reason": parsed["reason"],
                 "tokens_in": resp.usage.input_tokens,
                 "tokens_out": resp.usage.output_tokens,
                 "locator": locator.key, "model": MODEL}
        self._data[key] = entry
        raw = {"meta": self.meta, "entries": self._data}
        self.path.write_text(json.dumps(raw, indent=2, sort_keys=True))
        return entry
