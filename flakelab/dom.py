"""The DOM layer.

Real HTML, a real parser, and a real-enough accessible-name computation. No
browser: a browser would make the demo slower, flakier and no more convincing,
because nothing here depends on layout or script -- only on structure and
semantics, which the committed snapshots carry exactly.

Where this plugs into a grid: `Element` is the only type the healer understands,
so the adapter you need for Selenium, Playwright or a BrowserStack session is a
function that produces `Element`s from the live page. `adapters.md` has the shape.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from bs4 import BeautifulSoup
from bs4.element import Tag

# -- ARIA-in-HTML: the subset of implied roles a checkout page actually uses.
# Interactive elements only; a role we cannot imply is better than one we guess.
_INPUT_TYPE_ROLES = {
    "text": "textbox",
    "email": "textbox",
    "tel": "textbox",
    "url": "textbox",
    "search": "searchbox",
    "password": "textbox",
    "number": "spinbutton",
    "checkbox": "checkbox",
    "radio": "radio",
    "submit": "button",
    "button": "button",
    "range": "slider",
}

_TAG_ROLES = {
    "button": "button",
    "a": "link",
    "select": "combobox",
    "textarea": "textbox",
    "option": "option",
    "h1": "heading",
    "h2": "heading",
    "h3": "heading",
    "fieldset": "group",
    "ul": "list",
    "li": "listitem",
    "form": "form",
    "main": "main",
    "section": "region",
    "aside": "complementary",
}

# Attributes conventionally used to mark a stable test hook, best first.
TEST_ID_ATTRS = ("data-testid", "data-test-id", "data-test", "data-qa", "data-cy")

_WS = re.compile(r"\s+")

# Past this, a container is not "near" the element in any useful sense.
NEIGHBOR_TEXT_LIMIT = 140


def normalize(text: str | None) -> str:
    """Collapse whitespace and casefold. Accessible names compare normalized."""
    if not text:
        return ""
    return _WS.sub(" ", text).strip().casefold()


def tokens(text: str | None) -> frozenset[str]:
    """Word tokens of a normalized string, for set-similarity measures."""
    if not text:
        return frozenset()
    return frozenset(w for w in re.split(r"[^a-z0-9]+", normalize(text)) if w)


@dataclass
class Element:
    """One node, plus everything the healer is allowed to reason about."""

    tag: Tag
    doc: "Document"

    # -- identity -------------------------------------------------------
    @cached_property
    def name(self) -> str:
        return self.tag.name

    @cached_property
    def attrs(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for k, v in self.tag.attrs.items():
            out[k] = " ".join(v) if isinstance(v, list) else str(v)
        return out

    @cached_property
    def test_id(self) -> str | None:
        for a in TEST_ID_ATTRS:
            if a in self.attrs:
                return self.attrs[a]
        return None

    @cached_property
    def role(self) -> str | None:
        """Explicit role wins; otherwise the HTML-implied role."""
        if "role" in self.attrs:
            return self.attrs["role"].split()[0]
        if self.name == "input":
            return _INPUT_TYPE_ROLES.get(self.attrs.get("type", "text").lower())
        return _TAG_ROLES.get(self.name)

    @cached_property
    def text(self) -> str:
        return normalize(self.tag.get_text(" ", strip=True))

    @cached_property
    def own_text(self) -> str:
        """Text in this node but not in its element children.

        A wrapping <label> contributes its own text to the control it wraps; the
        control's descendants do not.
        """
        parts = [s for s in self.tag.find_all(string=True, recursive=False)]
        return normalize(" ".join(parts))

    # -- accessible name ------------------------------------------------
    @cached_property
    def accessible_name(self) -> str:
        """A pragmatic accname computation, in specification precedence order.

        aria-label, then aria-labelledby, then an associated <label> (either
        `for=` or a wrapping label), then placeholder, then title, then the
        element's own text content. Stops at the first non-empty result, which
        is what makes it a precedence chain rather than a concatenation.
        """
        a = self.attrs
        if a.get("aria-label"):
            return normalize(a["aria-label"])

        if a.get("aria-labelledby"):
            parts = []
            for ref in a["aria-labelledby"].split():
                node = self.doc.by_id(ref)
                if node is not None:
                    parts.append(node.text)
            if any(parts):
                return normalize(" ".join(parts))

        if a.get("id"):
            lbl = self.doc.label_for(a["id"])
            if lbl is not None:
                # Strip the control's own text out of the label's text so a
                # wrapping label does not include the control twice.
                return normalize(lbl.own_text or lbl.text)

        wrapper = self.tag.find_parent("label")
        if wrapper is not None:
            own = normalize(" ".join(
                s for s in wrapper.find_all(string=True, recursive=False)))
            if own:
                return own

        for attr in ("placeholder", "title", "alt", "value"):
            if a.get(attr):
                return normalize(a[attr])

        return self.text

    # -- context --------------------------------------------------------
    @cached_property
    def ancestor_chain(self) -> tuple[str, ...]:
        """Ancestors as role-or-tag tokens, nearest first.

        Deliberately not class names: classes are exactly what a design-system
        migration rewrites, so a chain built from them cannot survive one.
        """
        out: list[str] = []
        for p in self.tag.parents:
            if not isinstance(p, Tag) or p.name in ("[document]", "html", "body"):
                continue
            el = self.doc.wrap(p)
            out.append(el.role or p.name)
        return tuple(out)

    @cached_property
    def sibling_index(self) -> int:
        parent = self.tag.parent
        if parent is None:
            return 0
        peers = [c for c in parent.find_all(recursive=False)
                 if isinstance(c, Tag) and c.name == self.name]
        try:
            return peers.index(self.tag)
        except ValueError:
            return 0

    @cached_property
    def neighbor_text(self) -> str:
        """Text of the nearest container that holds more than this element.

        This is what rescues an unlabelled value cell: the row around it still
        says "Tax (HST 13%)".
        """
        node = self.tag.parent
        hops = 0
        while isinstance(node, Tag) and hops < 3:
            txt = normalize(node.get_text(" ", strip=True))
            # A locality signal, not a document dump: a container whose text has
            # ballooned is no longer "nearby", so stop rather than absorb it.
            if txt and txt != self.text and len(txt) <= NEIGHBOR_TEXT_LIMIT:
                return txt
            node = node.parent
            hops += 1
        return ""

    @cached_property
    def section(self) -> str:
        """The *name* of the enclosing landmark, if it has one.

        Named explicitly -- aria-label, aria-labelledby, or a heading. The
        accessible-name fallback to text content is deliberately not used here:
        an unnamed <main> would "name" itself with the entire page, which is
        both a useless locality signal and, when it reaches a prompt, a large
        and expensive one. An unnamed landmark contributes nothing instead.
        """
        for p in self.tag.parents:
            if not isinstance(p, Tag):
                continue
            if p.name not in ("section", "aside", "main", "form", "fieldset", "nav"):
                continue
            a = {k: (" ".join(v) if isinstance(v, list) else str(v))
                 for k, v in p.attrs.items()}
            if a.get("aria-label"):
                return normalize(a["aria-label"])
            if a.get("aria-labelledby"):
                node = self.doc.by_id(a["aria-labelledby"].split()[0])
                if node is not None and node.text:
                    return node.text
            heading = p.find(["h1", "h2", "h3", "legend"])
            if heading is not None:
                return normalize(heading.get_text(" ", strip=True))
        return ""

    # -- selectors ------------------------------------------------------
    @cached_property
    def css_path(self) -> str:
        """A structural path good enough to re-find the node in this document."""
        parts: list[str] = []
        node: Tag | None = self.tag
        while isinstance(node, Tag) and node.name not in ("[document]", "html"):
            seg = node.name
            nid = node.attrs.get("id")
            if nid:
                parts.append(f"{seg}#{nid}")
                break
            parent = node.parent
            if isinstance(parent, Tag):
                peers = [c for c in parent.find_all(recursive=False)
                         if isinstance(c, Tag) and c.name == node.name]
                if len(peers) > 1:
                    seg += f":nth-of-type({peers.index(node) + 1})"
            parts.append(seg)
            node = parent if isinstance(parent, Tag) else None
        return " > ".join(reversed(parts))

    @cached_property
    def interactable(self) -> bool:
        """Whether a click or a fill would actually land.

        `disabled` and `readonly` matter because an element that resolves but
        refuses input is a different failure class from one that is missing --
        and only one of the two is ever a locator problem.
        """
        a = self.attrs
        if "disabled" in a or a.get("aria-disabled") == "true":
            return False
        if "readonly" in a and self.role in ("textbox", "searchbox", "spinbutton"):
            return False
        if a.get("hidden") is not None or a.get("aria-hidden") == "true":
            return False
        return True

    def describe(self) -> str:
        bits = [f"<{self.name}"]
        if self.test_id:
            bits.append(f'testid="{self.test_id}"')
        elif self.attrs.get("id"):
            bits.append(f'id="{self.attrs["id"]}"')
        if self.role:
            bits.append(f"role={self.role}")
        nm = self.accessible_name
        if nm:
            bits.append(f'name="{nm[:34]}"')
        return " ".join(bits) + ">"

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Element({self.describe()})"


@dataclass
class Document:
    """A parsed snapshot. Wrapping is memoized so identity comparisons hold."""

    html: str
    label: str = "dom"
    _soup: BeautifulSoup = field(init=False, repr=False)
    _cache: dict[int, Element] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        # html.parser keeps this dependency-light: no lxml, no C extension, so
        # `pip install` cannot fail on a conference laptop.
        self._soup = BeautifulSoup(self.html, "html.parser")

    @classmethod
    def from_path(cls, path: str | Path, label: str | None = None) -> "Document":
        p = Path(path)
        return cls(p.read_text(encoding="utf-8"), label or p.stem)

    def wrap(self, tag: Tag) -> Element:
        key = id(tag)
        hit = self._cache.get(key)
        if hit is None:
            hit = Element(tag, self)
            self._cache[key] = hit
        return hit

    def select(self, css: str) -> list[Element]:
        """CSS selection. Invalid selectors resolve to nothing, as in a browser."""
        try:
            return [self.wrap(t) for t in self._soup.select(css)]
        except Exception:
            return []

    def by_id(self, element_id: str) -> Element | None:
        t = self._soup.find(id=element_id)
        return self.wrap(t) if isinstance(t, Tag) else None

    def label_for(self, element_id: str) -> Element | None:
        for lbl in self._soup.find_all("label"):
            if lbl.attrs.get("for") == element_id:
                return self.wrap(lbl)
        return None

    def elements(self) -> list[Element]:
        """Every tag in the document, wrapped."""
        return [self.wrap(t) for t in self._soup.find_all(True)]

    def candidates(self) -> list[Element]:
        """Elements a locator could plausibly be aiming at.

        Layout containers are excluded: no test targets a wrapper div, and
        leaving them in the pool only adds noise for the scorer to beat.
        """
        out = []
        for el in self.elements():
            if el.name in ("html", "body", "head", "script", "style", "meta",
                           "link", "title", "br", "hr"):
                continue
            if el.name in ("div", "ul", "ol", "form", "fieldset", "section",
                           "main", "aside", "nav") and not el.test_id:
                continue
            out.append(el)
        return out
