"""
What a page asks of the visitor: its sign-up forms and its cookie banner.

These are ``PageFacts.signup_forms`` and ``PageFacts.cookie_banner``.

A "free gift" that is a marketing sign-up, a newsletter box ticked in advance, a "10% off" pop-up that wants a phone
number too: the evidence is in the forms the shop puts on the page, what they ask for and what their small print
says. The Data add-on (:mod:`unfret.addons.data`) reads these facts; the consumer protection scan does not.

Never what the visitor typed: a field is told by its kind only (from its type, autocomplete hint, name, id,
placeholder, aria-label or label, never its value), and the text kept is what the shop wrote around the form
(headings, small print, button labels), without the contents of any field, text area or list. Forms in checkout,
billing, delivery, account and login areas (:data:`unfret.facts.business.PRIVATE_WORDS`) and every form on a
checkout, basket, account or login page are left out, as the other extractors leave those areas out.

Only what the shopper can see counts: a form, field, checkbox, link or text hidden by its own markup (the ``hidden``
attribute or an inline style, as the hidden-text check reads it: :func:`unfret.facts.business.is_hidden`) is left out,
with everything inside it. A form a stylesheet keeps closed until it pops up still counts: it is shown to shoppers.

The browser extension ports this module (``src/extract/signup.ts``); its parity tests keep the two in step.
"""

import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import PreformattedString

from unfret.facts.business import PRIVATE_WORDS, is_hidden
from unfret.facts.schema import Checkbox, CookieBanner, FieldKind, PageFacts, SignupForm

MAX_FORMS = 10
MAX_BOXES = 10
MAX_TEXT = 600
# The area around a form: up to this many parents, while their visible text stays this short.
_AREA_STEPS = 3
_AREA_CHARS = 600
_BANNER_CHARS = 1_500
_BANNER_TEXT = 300
_BUTTON_CHARS = 60
_MAX_BUTTONS = 10

# Pages that are the visitor's own (checkout, basket, account, login): no form there is read.
_PRIVATE_PATH_RE = re.compile(
    r"/(?:checkouts?|cart|basket|winkelwagen|warenkorb|panier|kasse|account|my-account|login|signin|sign-in"
    r"|payment|betalen)(?:[/.?#]|$)",
    re.IGNORECASE,
)
_SKIP_FIELD_TYPES = frozenset(
    {"hidden", "submit", "button", "reset", "image", "checkbox", "radio", "file", "range", "color", "search"}
)
# Text never read: not page text (scripts, styles), or what the visitor fills in (fields, text areas, lists).
_NO_TEXT_TAGS = frozenset(
    {"script", "style", "template", "noscript", "svg", "input", "textarea", "select", "option", "head"}
)
_POPUP_WORDS = ("modal", "popup", "pop-up", "lightbox", "overlay", "flyout")
_POPUP_ROLES = frozenset({"dialog", "alertdialog"})

# A field's kind, from its hints (name, id, placeholder, aria-label, label), in this order.
_CARD_RE = re.compile(
    r"card.?(?:number|num|no\b|nr)|cardnumber|credit.?card|debit.?card|(?<![a-z])cc.?(?:num|number|exp|cvc|cvv|csc)"
    r"|(?<![a-z])cvv|(?<![a-z])cvc|(?<![a-z])csc(?![a-z])|security.?code|expir|kaartnummer|kartennummer"
    r"|numéro de carte",
    re.IGNORECASE,
)
_ID_RE = re.compile(
    r"passport|paspoort|social.?security|(?<![a-z])ssn(?![a-z])|(?<![a-z])bsn(?![a-z])|national.?id"
    r"|(?<![a-z])id.?(?:number|nummer|no\b|nr|card)|identity.?(?:number|card)|identiteitsbewijs|personalausweis"
    r"|driver.?s?.?licen[cs]e|rijbewijs|tax.?id",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"e-?mail|courriel", re.IGNORECASE)
_PHONE_RE = re.compile(
    r"phone|mobile|(?<![a-z])tel(?![a-z])|telefoon|telefon|téléphone|(?<![a-z])sms(?![a-z])|whatsapp|(?<![a-z])cell",
    re.IGNORECASE,
)
_BIRTH_RE = re.compile(r"birth|bday|(?<![a-z])dob(?![a-z])|geboorte|geburt|naissance", re.IGNORECASE)
_ADDRESS_RE = re.compile(r"address|street|postcode|postal|(?<![a-z])zip|adres|straat|stra(?:ss|ß)e", re.IGNORECASE)
_NAME_RE = re.compile(r"name|naam|(?<![a-z])nom(?![a-z])", re.IGNORECASE)
_PRIVACY_RE = re.compile(r"privacy|datenschutz|confidentialit|privacidad|privé", re.IGNORECASE)
_TERMS_RE = re.compile(r"terms|conditions|voorwaarden|(?<![a-z])agb(?![a-z])|(?<![a-z])cgv(?![a-z])", re.IGNORECASE)
_UNSUBSCRIBE_RE = re.compile(
    r"unsubscri|opt.?out|afmeld|uitschrijv|abmeld|abbestell|désabonn|desinscri|désinscri", re.IGNORECASE
)
# A cookie banner: marked as one (or as a known consent tool), with "cookie" in its words.
_COOKIE_MARK_RE = re.compile(
    r"cookie|consent|gdpr|(?<![a-z])cmp(?![a-z])|onetrust|cookiebot|didomi|usercentrics|cc-window|cc-banner"
    r"|tarteaucitron|iubenda|klaro|osano|termly|quantcast|truste",
    re.IGNORECASE,
)
_COOKIE_TEXT_RE = re.compile(r"cookie", re.IGNORECASE)
_BUTTON_TYPES = frozenset({"button", "submit"})
_WS_RE = re.compile(r"\s+")


def _squash(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _attr(tag: Tag, name: str) -> str:
    value = tag.get(name)
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value) if value is not None else ""


def _chain(tag: Tag) -> list[Tag]:
    """The element and its parents, up to the document's root element."""
    return [tag, *(p for p in tag.parents if isinstance(p, Tag) and p.name != "[document]")]


def _private(tag: Tag) -> bool:
    marks = " ".join(_attr(tag, a) for a in ("id", "class", "data-testid", "aria-label")).lower()
    return any(word in marks for word in PRIVATE_WORDS)


def _popup(tag: Tag) -> bool:
    if tag.name == "dialog" or _attr(tag, "role").lower() in _POPUP_ROLES or _attr(tag, "aria-modal") == "true":
        return True
    marks = f"{_attr(tag, 'id')} {_attr(tag, 'class')}".lower()
    return any(word in marks for word in _POPUP_WORDS)


def _hidden_within(tag: Tag, root: Tag) -> bool:
    """Whether the element, or a parent of it up to ``root`` (included), is hidden by its own markup."""
    node: Tag | None = tag
    while node is not None:
        if is_hidden(node):
            return True
        if node is root:
            return False
        node = node.parent if isinstance(node.parent, Tag) else None
    return False


def visible_text(root: Tag) -> str:
    """
    The text a shopper sees in an element: no hidden parts, no scripts or styles, and nothing a visitor fills in.

    :param root: The element.
    :return: Its visible text, whitespace collapsed.
    """
    parts: list[str] = []
    stack: list[Tag | NavigableString] = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, Tag):
            if node.name in _NO_TEXT_TAGS or is_hidden(node) or node.has_attr("contenteditable"):
                continue
            stack.extend(reversed(node.contents))  # type: ignore[arg-type]
        elif not isinstance(node, PreformattedString):  # comments, doctypes and the like aren't text
            parts.append(str(node))
    return _squash(" ".join(parts))


def _labels(soup: BeautifulSoup | Tag) -> dict[str, str]:
    return {_attr(lab, "for"): visible_text(lab) for lab in soup.find_all("label", attrs={"for": True})}


def _label_of(field: Tag, labels: dict[str, str]) -> str:
    label = labels.get(_attr(field, "id"), "") if field.get("id") else ""
    if not label and (parent := field.find_parent("label")):
        label = visible_text(parent)
    return label


def field_kind(field: Tag, labels: dict[str, str]) -> FieldKind:  # noqa: PLR0911 - one answer per kind
    """
    What a form field asks for, from its markup and its label, never its value.

    :param field: An ``input``, ``select`` or ``textarea``.
    :param labels: The page's labels, by the ``id`` they label.
    :return: The kind.
    """
    kind = _attr(field, "type").lower()
    auto = _attr(field, "autocomplete").lower()
    hint = " ".join(
        [*(_attr(field, a) for a in ("name", "id", "placeholder", "aria-label")), _label_of(field, labels)]
    ).lower()
    typed = field.name != "select"  # a list to pick from never holds a card or ID number
    if typed and (auto.startswith("cc-") or (_CARD_RE.search(hint) and "gift" not in hint)):
        return "card"
    if typed and _ID_RE.search(hint):
        return "id"
    if kind == "email" or "email" in auto or _EMAIL_RE.search(hint):
        return "email"
    if kind == "tel" or auto.startswith("tel") or _PHONE_RE.search(hint):
        return "phone"
    if kind == "password" or "password" in auto:
        return "password"
    if auto.startswith("bday") or _BIRTH_RE.search(hint):
        return "birthdate"
    if any(a in auto for a in ("street", "address", "postal")) or _ADDRESS_RE.search(hint):
        return "address"
    if field.name == "textarea":
        return "message"
    if "name" in auto or _NAME_RE.search(hint):
        return "name"
    return "other"


def _fields(form: Tag, labels: dict[str, str]) -> tuple[list[FieldKind], list[FieldKind]]:
    asked: list[FieldKind] = []
    required: list[FieldKind] = []
    for field in form.find_all(["input", "select", "textarea"]):
        if field.name == "input" and _attr(field, "type").lower() in _SKIP_FIELD_TYPES:
            continue
        if _hidden_within(field, form):
            continue
        kind = field_kind(field, labels)
        if kind not in asked:
            asked.append(kind)
        if (field.has_attr("required") or _attr(field, "aria-required") == "true") and kind not in required:
            required.append(kind)
    return asked[:20], required[:20]


def _boxes(form: Tag, labels: dict[str, str]) -> list[Checkbox]:
    boxes: list[Checkbox] = []
    for box in form.find_all("input", attrs={"type": re.compile("^checkbox$", re.IGNORECASE)}):
        if _hidden_within(box, form):
            continue
        label = _label_of(box, labels)
        if not label and isinstance(box.parent, Tag):
            label = visible_text(box.parent)
        boxes.append(Checkbox(label=label[:300], name=_attr(box, "name")[:300], checked=box.has_attr("checked")))
    return boxes[:MAX_BOXES]


def _area(form: Tag) -> Tag:
    """The form and what frames it: its parents while their text stays short and they hold no other form."""
    area = form
    for _ in range(_AREA_STEPS):
        parent = area.parent
        if not isinstance(parent, Tag) or parent.name in {"body", "html", "main", "[document]"}:
            break
        if len(parent.find_all("form")) + (parent.name == "form") > 1 or len(visible_text(parent)) > _AREA_CHARS:
            break
        area = parent
    return area


def _link_area(form: Tag, area: Tag) -> Tag:
    """Where a form's links are looked for: its footer when it sits in one (the footer's links are right there)."""
    footer = form.find_parent("footer")
    return footer if isinstance(footer, Tag) else area


def _links(area: Tag) -> list[str]:
    found: set[str] = set()
    for a in area.find_all("a", href=True):
        if _hidden_within(a, area):
            continue
        words = f"{visible_text(a)} {_attr(a, 'href')}"
        if _PRIVACY_RE.search(words):
            found.add("privacy")
        if _TERMS_RE.search(words):
            found.add("terms")
        if _UNSUBSCRIBE_RE.search(words):
            found.add("unsubscribe")
    return [k for k in ("privacy", "terms", "unsubscribe") if k in found]


def private_page(url: str) -> bool:
    """
    Whether a page is the visitor's own (checkout, basket, account, login), whose forms are never read.

    :param url: The page's URL.
    :return: ``True`` for such a page.
    """
    return bool(_PRIVATE_PATH_RE.search(urlparse(url).path)) if url else False


def signup_forms(soup: BeautifulSoup | Tag, url: str = "", *, checkout: bool = False) -> list[SignupForm]:
    """
    The visible forms that ask for an email address, a phone number, card or ID details, outside private areas.

    :param soup: The parsed page (or a part of it).
    :param url: The page's URL (a checkout, basket, account or login page has none).
    :param checkout: The page is a checkout a caller sent on purpose (an agent can): its forms are read too, still
        never a field's value.
    :return: At most :data:`MAX_FORMS` forms, in page order.
    """
    if private_page(url) and not checkout:
        return []
    labels = _labels(soup)
    forms: list[SignupForm] = []
    for form in soup.find_all("form"):
        chain = _chain(form)
        if any(is_hidden(t) or (_private(t) and not checkout) for t in chain):
            continue
        asked, required = _fields(form, labels)
        if not {"email", "phone", "card", "id"} & set(asked):
            continue
        area = _area(form)
        forms.append(
            SignupForm(
                fields=asked,
                required=required,
                checkboxes=_boxes(form, labels),
                text=visible_text(area)[:MAX_TEXT],
                links=_links(_link_area(form, area)),  # type: ignore[arg-type]
                popup=any(_popup(t) for t in chain),
            )
        )
        if len(forms) >= MAX_FORMS:
            break
    return forms


def _buttons(banner: Tag) -> list[str]:
    labels: list[str] = []
    for el in banner.find_all(True):
        role = _attr(el, "role").lower()
        if el.name in {"button", "a"} or role == "button":
            label = visible_text(el)
        elif el.name == "input" and _attr(el, "type").lower() in _BUTTON_TYPES:
            label = _squash(_attr(el, "value"))
        else:
            continue
        if label and label[:_BUTTON_CHARS] not in labels and not _hidden_within(el, banner):
            labels.append(label[:_BUTTON_CHARS])
    return labels[:_MAX_BUTTONS]


def cookie_banner(soup: BeautifulSoup | Tag) -> CookieBanner | None:
    """
    The page's visible cookie banner.

    The first element marked as one whose text speaks of cookies and that has a button or link, not hidden by its own
    markup, and short (a whole page that carries a consent class isn't one).

    :param soup: The parsed page.
    :return: The banner, or ``None``.
    """
    for tag in soup.find_all(True):
        if tag.name in _NO_TEXT_TAGS or tag.name in {"html", "body"}:
            continue
        if not _COOKIE_MARK_RE.search(f"{_attr(tag, 'id')} {_attr(tag, 'class')}"):
            continue
        if any(is_hidden(t) for t in _chain(tag)):
            continue
        text = visible_text(tag)
        if not _COOKIE_TEXT_RE.search(text) or len(text) > _BANNER_CHARS:
            continue
        buttons = _buttons(tag)
        if buttons:
            return CookieBanner(text=text[:_BANNER_TEXT], buttons=buttons)
    return None


def extract(soup: BeautifulSoup, url: str, facts: PageFacts) -> None:
    """
    Fill ``signup_forms`` and ``cookie_banner``.

    :param soup: The parsed page.
    :param url: Its URL.
    :param facts: The facts to fill.
    """
    facts.signup_forms = signup_forms(soup, url)
    facts.cookie_banner = cookie_banner(soup)
