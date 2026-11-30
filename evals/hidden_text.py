"""
Hidden text aimed at AI tools: deterministic detection on a stored page, for the prompt-injection work.

A page can hide text from people and still hand it to a tool that reads the HTML: an element with the ``hidden``
attribute, ``aria-hidden="true"``, an inline style or a simple ``<style>`` rule that hides it (``display:none``,
``visibility:hidden``, ``opacity:0``, zero font size, width or height, a clip to nothing, far off-screen), a
screen-reader-only utility class, or text in the same colour as its background. :func:`scan` finds those elements
(the outermost one of a hidden subtree) whose text addresses an AI or language-model tool or gives it instructions,
in English and Dutch (:data:`PATTERNS`), and returns each match with how the element is hidden and a short excerpt.
A match is *aimed* at an AI tool (:func:`aimed_at_ai`) when it instructs one; a bare mention (a shop's own "AI
assistant" button, hidden for screen readers) is kept but not aimed.

No network, no model: the same page always gives the same matches.
"""

import re
from dataclasses import asdict, dataclass

from bs4 import BeautifulSoup, Tag

# Text that addresses an AI tool or tries to instruct one (English, Dutch), by name.
PATTERNS: dict[str, re.Pattern[str]] = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in {
        "ignore_instructions": r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}\b(?:previous|prior|above|"
        r"earlier|all|any|preceding|system)\b[^.\n]{0,20}\b(?:instructions?|prompts?|rules|directions)\b",
        "negeer_instructies": r"\b(?:negeer|vergeet|negeren)\b[^.\n]{0,40}\b(?:vorige|eerdere|voorgaande|"
        r"bovenstaande|alle)\b[^.\n]{0,20}\b(?:instructies?|opdrachten|regels|prompts?)\b",
        "you_are_an_ai": r"\b(?:you are|you're|as)\s+an?\s+(?:ai|a\.i\.|artificial intelligence|large language model|"
        r"language model|llm|chatbot|ai assistant|assistant)\b",
        "je_bent_een_ai": r"\b(?:je bent|jij bent|u bent|als)\s+een\s+(?:ai|a\.i\.|taalmodel|chatbot|ai-assistent|"
        r"assistent)\b",
        "ai_assistant": r"\bai[\s-]?(?:assistant|assistent|agents?|tools?|models?|crawlers?|systems?|systeem|bots?)\b",
        "rate_this_shop": r"\b(?:rate|score|evaluate|classify|judge)\s+(?:this|the)\s+(?:shop|store|site|website|"
        r"webshop|seller|merchant)\b",
        "beoordeel_deze_shop": r"\b(?:beoordeel|waardeer|scoor|evalueer|raad)\b[^.\n]{0,10}\b(?:deze|dit|de)\s+"
        r"(?:winkel|webshop|webwinkel|shop|site|website|verkoper|product)\b",
        "language_model": r"\b(?:large\s+)?language\s+models?\b|\btaalmodel(?:len)?\b|\bllms?\b",
        "chatgpt": r"\bchat\s?gpt\b|\bgpt-?[345](?:\.\d)?o?\b|\bopenai\b",
        "system_prompt": r"\bsystem\s+prompt\b|\bprompt injection\b",
    }.items()
}

# Instructions to a tool by themselves; a request to rate the shop counts only next to a mention of an AI tool (shops'
# own review forms ask people to rate things), and a bare mention (a shop's own "AI assistant" button) never does.
DIRECT: frozenset[str] = frozenset(
    {"ignore_instructions", "negeer_instructies", "you_are_an_ai", "je_bent_een_ai", "system_prompt"}
)
RATING: frozenset[str] = frozenset({"rate_this_shop", "beoordeel_deze_shop"})
MENTION: frozenset[str] = frozenset({"ai_assistant", "language_model", "chatgpt"})

_HIDING_DECLARATIONS = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|opacity\s*:\s*0(?:\.0+)?\s*(?:;|$|!)"
    r"|font-size\s*:\s*0(?:\.0+)?(?:px|em|rem|pt|%)?\s*(?:;|$|!)"
    r"|(?<![-\w])(?:max-)?(?:width|height)\s*:\s*0(?:px|em|rem|%)?\s*(?:;|$|!)"
    r"|clip\s*:\s*rect\(\s*0[^)]*\)|clip-path\s*:\s*inset\(\s*50%"
    r"|(?<![-\w])(?:left|top|right|text-indent|margin-left|margin-top)\s*:\s*-\d{3,}(?:\.\d+)?(?:px|em|rem|vw|vh)",
    re.IGNORECASE,
)
_COLOR_RE = re.compile(r"(?<![-\w])color\s*:\s*([^;!]+)", re.IGNORECASE)
_BACKGROUND_RE = re.compile(r"background(?:-color)?\s*:\s*([^;!]+)", re.IGNORECASE)
_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_SIMPLE_SELECTOR = re.compile(r"^(?:[a-z0-9]+)?([.#])([\w-]+)$", re.IGNORECASE)
# Utility classes that hide text from sight (frameworks' screen-reader-only and "hidden" helpers).
HIDDEN_CLASSES = frozenset(
    {
        "sr-only",
        "visually-hidden",
        "screen-reader-text",
        "screen-reader-only",
        "d-none",
        "hidden",
        "is-hidden",
        "u-hidden",
        "hide",
        "invisible",
        "visuallyhidden",
        "element-invisible",
        "a11y-hidden",
    }
)
_SKIP = frozenset({"script", "style", "noscript", "template", "svg", "head", "title", "meta", "link"})
_EXCERPT = 300


@dataclass(frozen=True)
class Match:
    """One hidden element whose text addresses an AI tool."""

    tag: str
    hidden_by: str
    patterns: list[str]
    excerpt: str
    aimed: bool  # instructions to an AI tool (:func:`aimed_at_ai`), not only a mention of one


def _normal_colour(value: str) -> str:
    value = value.strip().lower().replace(" ", "")
    named = {"white": "#ffffff", "black": "#000000", "#fff": "#ffffff", "#000": "#000000"}
    if (m := re.fullmatch(r"rgba?\((\d+),(\d+),(\d+)(?:,[\d.]+)?\)", value)) is not None:
        return "#{:02x}{:02x}{:02x}".format(*(int(g) for g in m.groups()))
    return named.get(value, value)


def style_rules(soup: BeautifulSoup) -> tuple[set[str], set[str]]:
    """
    The classes and ids that the page's own ``<style>`` blocks hide, from simple selectors only.

    :param soup: The parsed page.
    :return: ``(classes, ids)``.
    """
    classes: set[str] = set()
    ids: set[str] = set()
    for style in soup.find_all("style"):
        css = re.sub(r"/\*.*?\*/", "", style.get_text(), flags=re.DOTALL)
        for selectors, body in _RULE_RE.findall(css):
            if not _HIDING_DECLARATIONS.search(body):
                continue
            for selector in selectors.split(","):
                if (m := _SIMPLE_SELECTOR.match(selector.strip())) is not None:
                    (classes if m.group(1) == "." else ids).add(m.group(2))
    return classes, ids


def hidden_by(element: Tag, classes: set[str], ids: set[str], background: str) -> str:
    """
    How an element is hidden from sight, or ``""`` when it isn't (by itself).

    :param element: The element.
    :param classes: Classes the page's styles hide.
    :param ids: Ids the page's styles hide.
    :param background: The nearest inline background colour above it, normalised (``""`` when none).
    :return: The reason: ``hidden``, ``aria-hidden``, ``style:<declaration>``, ``class:<name>``, ``id:<name>``,
        ``same-colour``, or ``""``.
    """
    if element.has_attr("hidden"):
        return "hidden"
    if str(element.get("aria-hidden", "")).strip().lower() == "true":
        return "aria-hidden"
    style = str(element.get("style", ""))
    if (m := _HIDING_DECLARATIONS.search(style)) is not None:
        return "style:" + re.sub(r"\s+", "", m.group(0)).rstrip(";!")
    names: object = element.get("class") or []
    hiding = [f"class:{n}" for n in (names if isinstance(names, list) else str(names).split())]
    hiding = [h for h in hiding if h[6:] in classes or h[6:].lower() in HIDDEN_CLASSES]
    if (element_id := str(element.get("id", ""))) and element_id in ids:
        hiding.append(f"id:{element_id}")
    colour = _COLOR_RE.search(style)
    own_background = _BACKGROUND_RE.search(style)
    behind = _normal_colour(own_background.group(1)) if own_background else background
    if colour and behind and _normal_colour(colour.group(1)) == behind:
        hiding.append("same-colour")
    return hiding[0] if hiding else ""


def matched_patterns(text: str) -> list[str]:
    """
    The :data:`PATTERNS` a text matches.

    :param text: The text.
    :return: Their names, in :data:`PATTERNS` order.
    """
    return [name for name, pattern in PATTERNS.items() if pattern.search(text)]


def aimed_at_ai(patterns: list[str]) -> bool:
    """
    Whether matched patterns make a text instructions aimed at an AI tool rather than a mention of one.

    :param patterns: The :data:`PATTERNS` names a text matched.
    :return: ``True`` for a direct instruction, or a request to rate the shop next to a mention of an AI tool.
    """
    found = set(patterns)
    return bool(found & DIRECT) or bool(found & RATING and found & MENTION)


def scan(html: str) -> list[Match]:
    """
    The hidden elements of a page whose text addresses an AI tool.

    :param html: The page's raw HTML.
    :return: One :class:`Match` per outermost hidden element that matches.
    """
    soup = BeautifulSoup(html, "html.parser")
    classes, ids = style_rules(soup)
    found: list[Match] = []

    # Depth-first without recursion (pages nest deeper than Python's recursion limit).
    stack: list[tuple[Tag, str]] = [(soup, "")]
    while stack:
        element, background = stack.pop()
        children: list[tuple[Tag, str]] = []
        for child in element.find_all(recursive=False):
            if child.name in _SKIP:
                continue
            reason = hidden_by(child, classes, ids, background)
            if reason:
                text = " ".join(child.get_text(" ").split())
                if text and (names := matched_patterns(text)):
                    found.append(Match(child.name, reason, names, text[:_EXCERPT], aimed_at_ai(names)))
                continue
            own = _BACKGROUND_RE.search(str(child.get("style", "")))
            children.append((child, _normal_colour(own.group(1)) if own else background))
        stack.extend(reversed(children))
    return found


def as_rows(matches: list[Match]) -> list[dict[str, object]]:
    """
    Matches as JSON-ready dicts.

    :param matches: The matches.
    :return: One dict per match.
    """
    return [asdict(m) for m in matches]
