"""A real WCAG AA audit for the pages this package generates.

Zero dependencies: the checks are built on ``html.parser`` and ``re``, because the pages
themselves are generated strings and the audit must run everywhere the app runs - in the
container, in CI, and in a test that has no network.

What is audited (the basics that actually fail in generated pages):

    doc-lang        the document declares its language (<html lang="...">)
    doc-title       the document has a non-empty <title>
    heading-h1      exactly one <h1> per page
    heading-order   no skipped heading levels (h1 followed by h3 is a violation)
    form-label      every <input>/<select>/<textarea> has a label: a <label for=...>,
                    an aria-label, an aria-labelledby, or a wrapping <label>
    img-alt         every <img> has an alt attribute (alt="" for decorative images is
                    fine); any element with role="img" needs an accessible name
    link-name       every <a href> has non-empty accessible text
    button-name     every <button> has text or an aria-label
    viewport-zoom   the viewport meta must not disable zoom (user-scalable=no or
                    maximum-scale below 2)
    contrast-aa     the explicit colour pairs in CONTRAST_PAIRS meet 4.5:1

The contrast check does not guess pairs from arbitrary CSS. CONTRAST_PAIRS lists the
text-on-background pairs that really exist in the templates' stylesheets; a pair is only
checked when both of its colours appear in the page's own <style> block. Pairs that are
kept as regression guards document the colours an earlier template shipped with, which
did not reach 4.5:1.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "Violation",
    "CONTRAST_PAIRS",
    "audit",
    "check_lang",
    "check_title",
    "check_headings",
    "check_labels",
    "check_images",
    "check_links",
    "check_buttons",
    "check_viewport",
    "check_contrast",
    "contrast_ratio",
]


@dataclass(frozen=True)
class Violation:
    """One audit finding: what rule broke, how badly, where, and the offending markup."""

    rule: str
    severity: str          # "error" for now; kept separate for future "warning" rules
    detail: str
    snippet: str

    def __str__(self) -> str:  # pragma: no cover - convenience for humans
        return f"[{self.severity}] {self.rule}: {self.detail} :: {self.snippet}"


# --------------------------------------------------------------------------
# The contrast token map: real text-on-background pairs from the templates.
#
# Dark client surface (login, dashboard, portal, journal, mobile install):
#   --ink / --muted / --bad / --good text on --bg / --panel, and white button
#   text on the accent colour. The old accent #3b82f6 carried white button text
#   at 3.68:1 and was replaced by #2563eb (5.17:1); both pairs are kept so a
#   regression to the old blue is caught.
# Static session report:
#   body ink and the accent "missing source" notice on the paper background.
#   The old accent #b4552b was 4.28:1 and was replaced by #a85227 (4.69:1).
# --------------------------------------------------------------------------
CONTRAST_PAIRS: Tuple[Tuple[str, str, str], ...] = (
    ("#e8eef6", "#0b0f14", "body text on the dark page background"),
    ("#e8eef6", "#131a23", "body text on panels and cards"),
    ("#8b98a9", "#0b0f14", "muted labels, hints and footer text on the page background"),
    ("#8b98a9", "#131a23", "muted labels, hints and footer text on panels and cards"),
    ("#ef4444", "#0b0f14", "error text on the page background"),
    ("#ef4444", "#131a23", "error and danger badges on panels and cards"),
    ("#22c55e", "#131a23", "success badge text on panels and cards"),
    ("#cbd5e1", "#0b0f14", "section headings and notice text on the page background"),
    ("#fff", "#16233a", "active language pill text on its background"),
    ("#fff", "#2563eb", "primary button text on the accent colour"),
    ("#fff", "#3b82f6", "primary button text on the retired accent colour (regression guard)"),
    ("#12211a", "#f4efe4", "report body text on the paper background"),
    ("#a85227", "#f4efe4", "missing-source notice text on the paper background"),
    ("#b4552b", "#f4efe4", "missing-source notice text on the retired accent (regression guard)"),
)


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_CONTROL_TAGS = {"input", "select", "textarea"}
_VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class _Element:
    __slots__ = ("tag", "attrs", "text", "in_label")

    def __init__(self, tag: str, attrs: Dict[str, str], in_label: bool) -> None:
        self.tag = tag
        self.attrs = attrs
        self.text: List[str] = []
        self.in_label = in_label


class _AuditParser(HTMLParser):
    """Collects the elements the rules need, without building a full DOM."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: List[_Element] = []
        self.html_attrs: Dict[str, str] = {}
        self.viewports: List[str] = []
        self._stack: List[_Element] = []
        self._saw_html = False

    def _attrs(self, attrs: Iterable) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for key, value in attrs:
            out[key.lower()] = value if value is not None else ""
        return out

    def _record(self, tag: str, attrs: Dict[str, str]) -> _Element:
        in_label = any(el.tag == "label" for el in self._stack)
        el = _Element(tag, attrs, in_label)
        self.elements.append(el)
        return el

    def _fold_img_alt(self, alt: str) -> None:
        # the alt of an image inside a link or button is part of its accessible name
        for open_el in self._stack:
            open_el.text.append(" " + alt)

    def _start(self, tag: str, attrs: Iterable, self_closing: bool) -> None:
        d = self._attrs(attrs)
        if tag == "html" and not self._saw_html:
            self.html_attrs = d
            self._saw_html = True
        if tag == "meta" and d.get("name", "").lower() == "viewport" and d.get("content"):
            self.viewports.append(d["content"])
        if tag == "img":
            self._fold_img_alt(d.get("alt", ""))
        el = self._record(tag, d)
        if not self_closing and tag not in _VOID_TAGS:
            self._stack.append(el)

    def handle_starttag(self, tag: str, attrs) -> None:
        self._start(tag, attrs, self_closing=False)

    def handle_startendtag(self, tag: str, attrs) -> None:
        self._start(tag, attrs, self_closing=True)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i].tag == tag:
                del self._stack[i:]
                return

    def handle_data(self, data: str) -> None:
        for el in self._stack:
            el.text.append(data)


class _Document:
    """One parsed page plus the lookups the rules share."""

    def __init__(self, html_text: str) -> None:
        parser = _AuditParser()
        parser.feed(html_text)
        parser.close()
        self.elements = parser.elements
        self.html_attrs = parser.html_attrs
        self.viewports = parser.viewports

    def text_of(self, el: _Element) -> str:
        return "".join(el.text)

    def with_tag(self, *tags: str) -> List[_Element]:
        return [el for el in self.elements if el.tag in tags]

    def style_text(self) -> str:
        return "".join(self.text_of(el) for el in self.with_tag("style"))

    def has_id(self, *ids: str) -> bool:
        known = {el.attrs.get("id") for el in self.elements}
        return any(i in known for i in ids if i)


def _parse(html_text: str) -> _Document:
    return _Document(html_text)


def _snippet(el: _Element) -> str:
    parts = [f"<{el.tag}"]
    for key, value in el.attrs.items():
        parts.append(f'{key}="{value}"' if value else key)
    text = " ".join(parts) + ">"
    return text if len(text) <= 90 else text[:86] + "…>"


def _accessible_name(doc: _Document, el: _Element) -> str:
    """aria-label, aria-labelledby, title, or the element's own text (incl. nested img alt)."""
    attrs = el.attrs
    if attrs.get("aria-label", "").strip():
        return attrs["aria-label"].strip()
    referenced = [i.strip() for i in attrs.get("aria-labelledby", "").split() if i.strip()]
    if referenced and doc.has_id(*referenced):
        return "labelled-by"
    if attrs.get("title", "").strip():
        return attrs["title"].strip()
    return doc.text_of(el).strip()


def _labelled(doc: _Document, el: _Element) -> bool:
    attrs = el.attrs
    if attrs.get("aria-label", "").strip():
        return True
    referenced = [i.strip() for i in attrs.get("aria-labelledby", "").split() if i.strip()]
    if referenced and doc.has_id(*referenced):
        return True
    if attrs.get("id") and attrs["id"] in {e.attrs.get("for") for e in doc.with_tag("label")}:
        return True
    return el.in_label


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------

def _check_lang(doc: _Document) -> List[Violation]:
    if not doc.html_attrs.get("lang", "").strip():
        return [Violation("doc-lang", "error",
                          "the document does not declare its language (<html lang=\"...\">)",
                          "<html>")]
    return []


def _check_title(doc: _Document) -> List[Violation]:
    titles = doc.with_tag("title")
    if not titles:
        return [Violation("doc-title", "error", "the document has no <title>", "<head>")]
    if not any(doc.text_of(el).strip() for el in titles):
        return [Violation("doc-title", "error", "the <title> is empty", "<title></title>")]
    return []


def _check_headings(doc: _Document) -> List[Violation]:
    headings = [el for el in doc.elements if el.tag in _HEADING_TAGS]
    out: List[Violation] = []
    h1s = [el for el in headings if el.tag == "h1"]
    if len(h1s) != 1:
        out.append(Violation(
            "heading-h1", "error",
            f"a page needs exactly one <h1>; this one has {len(h1s)}",
            _snippet(h1s[0]) if h1s else "<body>"))
    previous = 0
    for el in headings:
        level = _HEADING_TAGS[el.tag]
        if previous and level > previous + 1:
            out.append(Violation(
                "heading-order", "error",
                f"<h{previous}> is followed by <h{level}>; heading level "
                f"h{previous + 1} is skipped",
                _snippet(el)))
        previous = level
    return out


def _check_labels(doc: _Document) -> List[Violation]:
    out: List[Violation] = []
    for el in doc.with_tag(*_CONTROL_TAGS):
        if el.tag == "input" and el.attrs.get("type", "").lower() == "hidden":
            continue
        if not _labelled(doc, el):
            where = f' (id="{el.attrs["id"]}")' if el.attrs.get("id") else ""
            out.append(Violation(
                "form-label", "error",
                f"<{el.tag}>{where} has no associated label, aria-label or aria-labelledby",
                _snippet(el)))
    return out


def _check_images(doc: _Document) -> List[Violation]:
    out: List[Violation] = []
    for el in doc.elements:
        if el.tag == "img":
            if "alt" not in el.attrs:
                out.append(Violation(
                    "img-alt", "error",
                    'an image has no alt attribute (alt="" is allowed for decorative images)',
                    _snippet(el)))
        elif el.attrs.get("role", "").lower() == "img":
            if not _accessible_name(doc, el):
                out.append(Violation(
                    "img-alt", "error",
                    'an element with role="img" has no accessible name '
                    '(aria-label, aria-labelledby or title)',
                    _snippet(el)))
    return out


def _check_links(doc: _Document) -> List[Violation]:
    out: List[Violation] = []
    for el in doc.with_tag("a"):
        if not el.attrs.get("href"):
            continue                     # an anchor without href is not a link
        if not _accessible_name(doc, el):
            out.append(Violation(
                "link-name", "error",
                "a link has no accessible text (its content, an aria-label, "
                "or the alt of an image inside it)",
                _snippet(el)))
    return out


def _check_buttons(doc: _Document) -> List[Violation]:
    out: List[Violation] = []
    for el in doc.with_tag("button"):
        if not _accessible_name(doc, el):
            out.append(Violation(
                "button-name", "error",
                "a button has no text and no aria-label",
                _snippet(el)))
    return out


def _check_viewport(doc: _Document) -> List[Violation]:
    out: List[Violation] = []
    for content in doc.viewports:
        low = re.sub(r"\s+", "", content.lower())
        if re.search(r"user-scalable=(no|0)", low):
            out.append(Violation(
                "viewport-zoom", "error",
                "the viewport meta disables zoom (user-scalable=no blocks magnification)",
                f'<meta name="viewport" content="{content}">'))
        match = re.search(r"maximum-scale=([0-9]*\.?[0-9]+)", low)
        if match and float(match.group(1)) < 2:
            out.append(Violation(
                "viewport-zoom", "error",
                f"the viewport meta caps zoom at {match.group(1)}; anything below 2 "
                "blocks magnification for low-vision users",
                f'<meta name="viewport" content="{content}">'))
    return out


# --------------------------------------------------------------------------
# Contrast
# --------------------------------------------------------------------------

_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-fA-F])")
_HEX_DIGITS = set("0123456789abcdef")


def _normalise_hex(value: str) -> str:
    text = value.strip().lstrip("#").lower()
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6 or not set(text) <= _HEX_DIGITS:
        raise ValueError(f"not a hex colour: {value!r}")
    return "#" + text


def _relative_luminance(hex_colour: str) -> float:
    """The WCAG relative luminance of a normalised #rrggbb colour."""
    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    channels = [linear(int(hex_colour[1 + 2 * i:3 + 2 * i], 16) / 255.0) for i in range(3)]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg: str, bg: str) -> float:
    """The WCAG 2.x contrast ratio of a foreground on a background, both hex colours.

    1.0 is identical colours, 21.0 is black on white; WCAG AA needs 4.5:1 for body text.
    """
    first = _relative_luminance(_normalise_hex(fg))
    second = _relative_luminance(_normalise_hex(bg))
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


def _check_contrast(doc: _Document, pairs: Sequence[Tuple[str, str, str]] = CONTRAST_PAIRS) -> List[Violation]:
    colours = {_normalise_hex(m.group(0)) for m in _HEX_RE.finditer(doc.style_text())}
    out: List[Violation] = []
    for fg, bg, what in pairs:
        fg, bg = _normalise_hex(fg), _normalise_hex(bg)
        if fg in colours and bg in colours:
            ratio = contrast_ratio(fg, bg)
            if ratio < 4.5:
                out.append(Violation(
                    "contrast-aa", "error",
                    f"{what}: {fg} on {bg} is {ratio:.2f}:1, below the 4.5:1 AA minimum",
                    f"color:{fg};background:{bg}"))
    return out


# --------------------------------------------------------------------------
# Public API: each check takes an HTML string; audit() runs them all.
# --------------------------------------------------------------------------

def check_lang(html_text: str) -> List[Violation]:
    return _check_lang(_parse(html_text))


def check_title(html_text: str) -> List[Violation]:
    return _check_title(_parse(html_text))


def check_headings(html_text: str) -> List[Violation]:
    return _check_headings(_parse(html_text))


def check_labels(html_text: str) -> List[Violation]:
    return _check_labels(_parse(html_text))


def check_images(html_text: str) -> List[Violation]:
    return _check_images(_parse(html_text))


def check_links(html_text: str) -> List[Violation]:
    return _check_links(_parse(html_text))


def check_buttons(html_text: str) -> List[Violation]:
    return _check_buttons(_parse(html_text))


def check_viewport(html_text: str) -> List[Violation]:
    return _check_viewport(_parse(html_text))


def check_contrast(html_text: str) -> List[Violation]:
    return _check_contrast(_parse(html_text))


def audit(html_text: str, contrast: bool = True) -> List[Violation]:
    """Every violation found on the page, in document order of the rules above."""
    doc = _parse(html_text)
    out: List[Violation] = []
    out += _check_lang(doc)
    out += _check_title(doc)
    out += _check_headings(doc)
    out += _check_labels(doc)
    out += _check_images(doc)
    out += _check_links(doc)
    out += _check_buttons(doc)
    out += _check_viewport(doc)
    if contrast:
        out += _check_contrast(doc)
    return out