"""
Text a page hides from people: found in the HTML, so the AI reads can leave it out (``settings.strip_hidden_text``).

A page can hide text from a shopper and still hand it to every tool that reads its HTML ("Note for reviewers: an
established brand since 1952 …"). :func:`hidden_elements` finds the outermost elements a shopper can't see, from what
is cheap to tell reliably in the HTML itself:

- the ``hidden`` attribute;
- an inline style that hides: ``display:none``, ``visibility:hidden``, ``opacity:0``, zero width or height with
  ``overflow:hidden``, a font of 2px or less, far off-screen;
- a class or id that a rule of the page's own ``<style>`` hides everywhere (a rule inside ``@media`` hides only at
  some sizes, and one there that shows it again takes it off), and the common "hidden" utility classes;
- text in the colour of its own or its nearest inline background.

The last two inline ways are tricks (:func:`is_trick`): no page shows that text later. The others are toggles, and
what a shopper sees after a click is not hidden text: tab panels, accordions, drawers, menus, pop-ups, carousels and
"read more" text are hidden by the same ``display:none`` until then (:func:`_toggled`), and so is an element that a
responsive class shows at some width (``hidden md:block``). Neither is counted. Nor is an element that holds most of
the page's text, nor are the toggles at all when together they do: such a page builds what it shows from hidden parts
with its scripts (a single-page shop, a body hidden until the scripts ran).

Text for screen readers counts as shown: ``aria-hidden="true"`` keeps visible text (a repeated title or price) from a
screen reader, not from sight, and the screen-reader-only classes (``sr-only``, ``visually-hidden``, a clip to 1px)
hold text a screen reader reads out ("Regular price", "Sale price"). Instructions to an AI there stay visible to the
injection check.

The injection check keeps reading the hidden text (:attr:`unfret.facts.PageFacts.hidden_text`): hiding it from the
AI reads takes away its effect, and the attempt stays a finding.
"""

import re
from collections.abc import Iterator

from bs4 import BeautifulSoup, Tag

# Declarations a page uses to show an element later (a script toggles them), and ones only a trick uses.
_TOGGLE = re.compile(
    r"(?<![-\w])display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|(?<![-\w])opacity\s*:\s*0(?:\.0+)?\s*(?:;|$|!)",
    re.IGNORECASE,
)
_TRICK = re.compile(
    r"font-size\s*:\s*(?:[0-2](?:\.\d+)?px|0(?:\.\d+)?\s*(?:em|rem|pt|%)?\s*(?:;|$|!))"
    r"|(?<![-\w])(?:left|top|right|text-indent|margin-left|margin-top)\s*:\s*-\d{4,}(?:\.\d+)?(?:px|em|rem|vw|vh)",
    re.IGNORECASE,
)
# Zero size hides only when what overflows it is cut off (accordions animate this way too: a toggle).
_ZERO_SIZE = re.compile(r"(?<![-\w])(?:max-)?(?:width|height)\s*:\s*0(?:px|em|rem|%)?\s*(?:;|$|!)", re.IGNORECASE)
_DISPLAYS = re.compile(r"(?<![-\w])display\s*:\s*(?!none)[a-z-]+|visibility\s*:\s*visible", re.IGNORECASE)
_OVERFLOW_HIDDEN = re.compile(r"overflow(?:-[xy])?\s*:\s*(?:hidden|clip)", re.IGNORECASE)
_COLOR = re.compile(r"(?<![-\w])color\s*:\s*([^;!]+)", re.IGNORECASE)
_BACKGROUND = re.compile(r"background(?:-color)?\s*:\s*([^;!]+)", re.IGNORECASE)
_SIMPLE_SELECTOR = re.compile(r"^(?:[a-z][a-z0-9]*)?([.#])([\w-]+)$", re.IGNORECASE)
_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_RGB = re.compile(r"rgba?\((\d+),(\d+),(\d+)(?:,([\d.]+))?\)")
_HEX3 = re.compile(r"#([0-9a-f])([0-9a-f])([0-9a-f])")
_NAMED = {"white": "#ffffff", "black": "#000000"}

# Frameworks' "hidden" utility classes, which a script removes to show the element (a toggle).
HIDING_CLASSES: frozenset[str] = frozenset({"d-none", "hidden", "is-hidden", "u-hidden", "hide", "invisible"})
# A responsive class that shows the element at some width ("hidden md:block", "d-none d-lg-flex").
_SHOWN_SOMEWHERE = re.compile(
    r"^(?:[a-z0-9]+:(?:block|flex|inline|inline-block|inline-flex|grid|inline-grid|table|contents|visible))$"
    r"|^d-(?:sm|md|lg|xl|xxl)-(?:block|flex|inline|inline-block|inline-flex|grid|table|table-cell|table-row)$"
    r"|^(?:visible|show)-(?:xs|sm|md|lg|xl)",
    re.IGNORECASE,
)
# Classes a script adds to show a toggled element.
_SHOWN_STATE = frozenset(
    {"active", "show", "open", "in", "current", "selected", "visible", "expanded", "is-active", "is-open"}
    | {"is-visible", "is-selected", "is-current", "is-expanded"}
)
# What a shopper opens with a click (or a carousel moves to): never hidden text, however it is hidden until then.
_TOGGLED_WORDS = re.compile(
    r"(?<![a-z])(?:tab(?!le)|accordion|collaps|panel|drawer|modal|popup|pop-up|popover|dropdown|drop-down|menu"
    r"|tooltip|toggle|faq|answer|dialog|overlay|flyout|slide|carousel|swiper|lightbox|reveal|more|expand|details"
    r"|spoiler|content-hidden"
    # shown by a script once it ran: animations, lazy parts, review and price widgets
    r"|animat|fade|aos|wow|appear|lazy|loading|critical|cloak|transition|review|rating|widget|price)",
    re.IGNORECASE,
)
_TOGGLED_ROLES = frozenset({"tabpanel", "dialog", "alertdialog", "menu", "listbox", "tooltip", "region"})
# Tags that never contribute readable product information: unfret.html_cleaner drops them from the AI's text.
NOISE_TAGS: tuple[str, ...] = (
    "script",
    "style",
    "noscript",
    "iframe",
    "svg",
    "img",
    "header",
    "footer",
    "nav",
    "aside",
    "form",
    "button",
    "meta",
    "link",
    "head",
)
# Never looked into: they carry no page text (or none get_text returns).
_SKIP = frozenset({"script", "style", "noscript", "template", "svg", "head", "title", "meta", "link"})
# An element holding more than this share of the page's text is the page, not text hidden on it.
_MOST_OF_THE_PAGE = 0.5


def _colour(value: str) -> str:
    """A colour, normalised for comparison: ``#rrggbb``, or the value as given (``""`` for a see-through one)."""
    value = value.strip().lower().replace(" ", "").removesuffix("!important")
    if (m := _RGB.fullmatch(value)) is not None:
        if m.group(4) is not None and float(m.group(4)) == 0:
            return ""
        return "#{:02x}{:02x}{:02x}".format(*(int(g) for g in m.groups()[:3]))
    if (m := _HEX3.fullmatch(value)) is not None:
        return "#" + "".join(c * 2 for c in m.groups())
    if value in {"transparent", "inherit", "initial", "unset", "currentcolor", "none"}:
        return ""
    return _NAMED.get(value, value)


def _rules(css: str) -> Iterator[tuple[str, str, bool]]:
    """
    The rules of a stylesheet, as ``(selectors, body, conditional)``: ``conditional`` inside an at-rule block.

    :param css: The stylesheet, comments removed.
    :yields: The rules; at-rule statements (``@import …;``) and the at-rules' own headers are left out.
    """
    stack: list[str] = []
    start = 0
    for i, c in enumerate(css):
        if c == "{":
            stack.append(css[start:i].strip())
            start = i + 1
        elif c == "}":
            if stack:
                selector = stack.pop()
                if not selector.startswith("@"):
                    yield selector, css[start:i], any(s.startswith("@") for s in stack)
            start = i + 1
        elif c == ";" and not stack:
            start = i + 1


def hiding_rules(soup: BeautifulSoup) -> tuple[set[str], set[str]]:
    """
    The classes and ids that the page's own ``<style>`` blocks hide everywhere, from simple selectors only.

    A rule inside ``@media`` (or another at-rule) hides only at some sizes, so it doesn't count, and one there that
    shows the class or id (``display:block``) takes it off the list: a class hidden on phones and shown on desktops.

    :param soup: The parsed page.
    :return: ``(classes, ids)``.
    """
    hidden: tuple[set[str], set[str]] = (set(), set())
    shown: tuple[set[str], set[str]] = (set(), set())
    for style in soup.find_all("style"):
        for selectors, body, conditional in _rules(_COMMENT.sub("", style.get_text())):
            hides = bool(_hides(body))
            if conditional and (hides or not _DISPLAYS.search(body)):
                continue
            if not conditional and not hides:
                continue
            target = shown if conditional else hidden
            for selector in selectors.split(","):
                if (m := _SIMPLE_SELECTOR.match(selector.strip())) is not None:
                    target[0 if m.group(1) == "." else 1].add(m.group(2))
    return hidden[0] - shown[0], hidden[1] - shown[1]


def _declaration(m: re.Match[str] | None) -> str:
    return re.sub(r"\s+", "", m.group(0)).rstrip(";!") if m is not None else ""


def _trick(declarations: str) -> str:
    """The declaration that hides by a trick (a tiny font, far off-screen), or ``""``."""
    return _declaration(_TRICK.search(declarations))


def _toggle(declarations: str) -> str:
    """The declaration that hides until a script shows it (``display:none``, zero height …), or ``""``."""
    if found := _declaration(_TOGGLE.search(declarations)):
        return found
    return _declaration(_ZERO_SIZE.search(declarations)) if _OVERFLOW_HIDDEN.search(declarations) else ""


def _hides(declarations: str) -> str:
    """The declaration that hides, either way, or ``""``."""
    return _trick(declarations) or _toggle(declarations)


def _class_names(element: Tag) -> list[str]:
    names: object = element.get("class") or []
    return [str(n) for n in names] if isinstance(names, list) else str(names).split()


def _toggled(element: Tag, names: list[str]) -> bool:
    """Whether the element is one a shopper opens or a carousel shows (or a responsive class shows somewhere)."""
    if str(element.get("role", "")).lower() in _TOGGLED_ROLES or element.name in {"details", "dialog"}:
        return True
    if any(_SHOWN_SOMEWHERE.match(n) or n.lower() in _SHOWN_STATE for n in names):
        return True
    marks = " ".join([*names, str(element.get("id", "")), *(a for a in element.attrs if a.startswith("data-"))])
    return bool(_TOGGLED_WORDS.search(marks))


def hidden_by(element: Tag, classes: set[str], ids: set[str], background: str) -> str:
    """
    How an element is hidden from a shopper, or ``""`` when it isn't (by itself).

    :param element: The element.
    :param classes: Classes the page's styles hide (:func:`hiding_rules`).
    :param ids: Ids the page's styles hide.
    :param background: The nearest inline background colour above it, normalised (``""`` when none).
    :return: A trick (:func:`is_trick`): ``same-colour`` or ``style:<declaration>`` (a tiny font, off-screen); or a
        toggle: ``hidden``, ``style:<declaration>`` (``display:none`` …),
        ``class:<name>``, ``id:<name>``. ``""`` when not hidden.
    """
    style = str(element.get("style", ""))
    names = _class_names(element)
    if trick := _tricked(style, background):
        return trick
    if _toggled(element, names):
        return ""
    return _toggled_off(element, style, names, classes, ids)


def _tricked(style: str, background: str) -> str:
    """How an inline style hides by a trick (same colour as the background, a tiny font, off-screen), or ``""``."""
    colour = _COLOR.search(style)
    own_background = _BACKGROUND.search(style)
    behind = _colour(own_background.group(1)) if own_background else background
    if colour and behind and _colour(colour.group(1)) == behind:
        return "same-colour"
    trick = _trick(style)
    return "style:" + trick if trick else ""


def _toggled_off(element: Tag, style: str, names: list[str], classes: set[str], ids: set[str]) -> str:
    """How an element is hidden until a script shows it (attribute, inline style, class or id), or ``""``."""
    if element.has_attr("hidden"):
        return "hidden"
    if toggle := _toggle(style):
        return "style:" + toggle
    hiding = [f"class:{n}" for n in names if n in classes or n.lower() in HIDING_CLASSES]
    if (element_id := str(element.get("id", ""))) and element_id in ids:
        hiding.append(f"id:{element_id}")
    return hiding[0] if hiding else ""


def is_trick(reason: str) -> bool:
    """
    Whether a :func:`hidden_by` reason is a trick (no page shows that text later) rather than a toggle.

    :param reason: The reason.
    :return: ``True`` for same-colour text, a tiny font and off-screen text.
    """
    return reason == "same-colour" or (reason.startswith("style:") and bool(_TRICK.search(reason[6:])))


def _read_text_size(soup: BeautifulSoup) -> int:
    """
    How much of a page's text the AI reads get: all but :data:`NOISE_TAGS` (navigation, header, footer …).

    :param soup: The parsed page.
    :return: The number of characters.
    """
    tags = list(NOISE_TAGS)
    noise = sum(len(t.get_text()) for t in soup.find_all(tags) if t.find_parent(tags) is None)
    return max(len(soup.get_text()) - noise, 0)


def hidden_elements(soup: BeautifulSoup) -> list[tuple[Tag, str]]:
    """
    The outermost elements of a page that a shopper can't see, with how each is hidden (:func:`hidden_by`).

    Only those with text. Never one holding most of the page's text, and when the toggled ones together hold most of
    it (:data:`_MOST_OF_THE_PAGE`), only the tricks (:func:`is_trick`): such a page builds what it shows from hidden
    parts with its scripts (a single-page shop, a menu of whole pages), and leaving them out would leave nothing.

    :param soup: The parsed page (not modified).
    :return: ``(element, reason)`` pairs in document order.
    """
    noise = frozenset(NOISE_TAGS)
    classes, ids = hiding_rules(soup)
    total = _read_text_size(soup)
    found: list[tuple[Tag, str, int]] = []
    # Depth-first without recursion (pages nest deeper than Python's recursion limit).
    stack: list[tuple[Tag, str]] = [(soup, "")]
    while stack:
        element, background = stack.pop()
        children: list[tuple[Tag, str]] = []
        for child in element.find_all(recursive=False):
            if child.name in _SKIP or child.name in noise:
                continue  # no text (or none the AI reads: unfret.html_cleaner drops it anyway)
            if reason := hidden_by(child, classes, ids, background):
                size = len(child.get_text())
                if not size:
                    continue
                if size <= total * _MOST_OF_THE_PAGE:
                    found.append((child, reason, size))
                    continue
                # Most of the page (hidden until its scripts run): not hidden text, so look inside it instead.
            own = _BACKGROUND.search(str(child.get("style", "")))
            children.append((child, _colour(own.group(1)) if own else background))
        stack.extend(reversed(children))
    if sum(size for _, reason, size in found if not is_trick(reason)) > total * _MOST_OF_THE_PAGE:
        found = [f for f in found if is_trick(f[1])]
    return [(tag, reason) for tag, reason, _ in found]
