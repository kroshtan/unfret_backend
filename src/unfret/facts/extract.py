"""
Extract :class:`~unfret.facts.schema.PageFacts` from raw HTML.

One parse per page: :func:`parse_page` reads the facts from the soup first and then strips it down to the plain
text the LLM sees, so the HTML is parsed once however many skills look at it. Platform-specific extractors
(Amazon, bol.com, Walmart) fill in what generic markup (JSON-LD, microdata, Open Graph) doesn't carry; on
peer-to-peer platforms (and eBay) :mod:`unfret.facts.p2p` reads the ad and the seller's account.
"""

import json
import re
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from unfret.config import settings
from unfret.facts import (
    amazon,
    bolcom,
    business,
    gallery,
    markup,
    p2p,
    service_platforms,
    signup,
    testimonials,
    variants,
    walmart,
    widgets,
)
from unfret.facts._parse import parse_count, parse_date, parse_number, parse_rating
from unfret.facts.brand import clean_brand
from unfret.facts.schema import P2P_PLATFORMS, PRIVATE_SELLER_PLATFORMS, Checkbox, PageFacts, Platform, Review
from unfret.hidden_html import hidden_elements
from unfret.html_cleaner import strip_to_text

_HIDDEN_STYLE_RE = business.HIDDEN_STYLE_RE
_TIMER_ATTR_RE = re.compile(r"countdown|count-down|timer|hurry|urgency|limited-time|flash-?sale", re.IGNORECASE)
# Only an element named a countdown or timer may be one while its text is still empty (a script fills it in).
_TIMER_NAME_RE = re.compile(r"countdown|count-down|timer", re.IGNORECASE)
# Timers that count down to a real deadline (delivery cut-off) or aren't countdowns at all (slider autoplay bars).
_NOT_A_COUNTDOWN_RE = re.compile(
    r"deliver|shipping|dispatch|cut_?-?off|versand|liefer|bezorg|verzend|livraison|env[ií]o|spedizion"
    r"|bannertimer|slide|carousel|progress|autoplay",
    re.IGNORECASE,
)
# What a countdown shows: a clock ("23:59:59", "00 H 00 M"), unit labels, or a reservation / "ends in" line.
_TIMER_TEXT_RE = re.compile(
    r"\d{1,2}\s*:\s*\d{2}|\b\d{1,3}\s*(?:d|h|m|s|t|hrs?|mins?|secs?|std|sek)\b"
    r"|\b(?:days|hours|minutes|seconds|tage|stunden|minuten|sekunden|dagen|uren|seconden|jours|heures|hrs|mins|secs)\b"
    r"|reserved|reserviert|gereserveerd|réservé|saved for|ends in|endet in|läuft ab|eindigt over|expires in",
    re.IGNORECASE,
)
_TIMER_SCRIPT_RE = re.compile(
    r"countdown|setInterval\s*\(.{0,200}?(?:hours|minutes|seconds)|evergreen[\s_-]?(?:timer|countdown|clock)"
    r"|deadline\s*=",
    re.IGNORECASE | re.DOTALL,
)
# A script countdown runs only with timer code near it, or as a switched-on app config with its shopper-facing line
# ("Your order is reserved for the next"). Theme translations ("countdown_days":"days") and app settings are neither.
_TIMER_CODE_RE = re.compile(
    r"setInterval|setTimeout|requestAnimationFrame|Date\.now\(|new Date\(|getTime\(|localStorage|sessionStorage",
    re.IGNORECASE,
)
_TIMER_LINE_RE = re.compile(
    r"reserved for|reserviert|gereserveerd|réservé|saved for the next|ends in|endet in|läuft ab|eindigt over"
    r"|offer ends|sale ends",
    re.IGNORECASE,
)
# A countdown switched off in its settings: showCountdown = false, "countdown_enabled":0, "countdown":{"is_active":0},
# display_on: 0, … = null.
_TIMER_OFF_RE = re.compile(
    r"(?:show|display|enable|active|visible)\w*count_?down\w*[\"']?\s*[:=]\s*[\"']?(?:false|0|null|off|no)\b"
    r"|count_?down\w*?(?:enabled?|active|display\w*|show\w*|visible|on)[\"']?\s*[:=]\s*[\"']?(?:false|0|null|off|no)\b"
    r"|count_?down\w*[\"']?\s*[:=]\s*\{[^{}]{0,40}?(?:active|enabled?|show|display|visible|open)[\"']?\s*[:=]\s*"
    r"[\"']?(?:false|0|null|off|no)\b"
    r"|_display_on[\"']?\s*:\s*[\"']?0\b|count_?downs?\w*\s*=\s*null",
    re.IGNORECASE,
)
# An unfilled clock: nothing but separators (" : : : ").
_EMPTY_CLOCK_RE = re.compile(r"[\s:.\-|/]+")
_SCRIPT_CODE_REACH = 1_500
_SCRIPT_LINE_REACH = 200
_SCRIPT_SWITCH_REACH = 600
# Wording for an extra charge on top of the price. Shipping wording ("zzgl. Versand", "shipping calculated at
# checkout", "inclusief verzendkosten") is the disclosure the law asks for, not a hidden fee: it is left out.
_FEE_RE = re.compile(
    r"(?:service|handling|processing|booking|convenience|admin(?:istration)?) fee"
    r"|servicekosten|administratiekosten|bearbeitungsgebühr|servicegebühr"
    r"|frais de (?:service|dossier|traitement)|gastos de gestión|spese di gestione",
    re.IGNORECASE,
)
# A fee the sentence rules out or only hedges about ("no service fee", "geen servicekosten", "exclusief eventuele
# servicekosten", "service fee: free") is no charge.
_FEE_DENIED_BEFORE_RE = re.compile(
    r"\b(?:no|without|free of|zero|geen|zonder|keine?n?|ohne|pas de|sans|sin|senza|eventuele|etwaige[nr]?"
    r"|eventuelle?n?|any|possible|applicable|ggf\.?)\b[^.]{0,30}$",
    re.IGNORECASE,
)
_FEE_DENIED_AFTER_RE = re.compile(
    r"^[^.]{0,20}?\b(?:free|gratis|kostenlos|gratuit|entfällt|vervalt|waived)\b|^\W{0,5}(?:[$€£]\s*)?0[.,]00\b",
    re.IGNORECASE,
)
# A low-stock claim with its count: "Only 3 left", "just 2 items remaining", "5 left in stock", "Nur noch 3 auf
# Lager", "Nog maar 2 op voorraad", "Plus que 3 en stock". A bare "3 left" isn't one (it needs "only" or "in stock").
_STOCK_LEFT_RE = re.compile(
    r"\b(?:only|just)\s+(\d{1,3})\s+(?:items?\s+|pieces?\s+|units?\s+|pcs\.?\s+)?(?:left|remaining|in stock)\b"
    r"|\b(\d{1,3})\s+(?:items?\s+|pieces?\s+|units?\s+)?(?:left|remaining) in stock\b"
    r"|\bnur noch\s+(\d{1,3})\s+(?:stück\s+)?(?:auf lager|verfügbar|vorrätig|übrig)"
    r"|\bnog (?:maar|slechts)\s+(\d{1,3})\s+(?:stuks?\s+)?(?:op voorraad|beschikbaar|over)\b"
    r"|\bplus que\s+(\d{1,3})\s+(?:articles?\s+|pièces?\s+)?(?:en stock|disponibles?|restants?)",
    re.IGNORECASE,
)
# EU VAT numbers per country (VIES formats), matched against a candidate with its separators removed.
_VAT_RE = re.compile(
    r"ATU\d{8}|BE0?\d{9}|BG\d{9,10}|CY\d{8}[A-Z]|CZ\d{8,10}|DE\d{9}|DK\d{8}|EE\d{9}|EL\d{9}|ES[A-Z0-9]\d{7}[A-Z0-9]"
    r"|FI\d{8}|FR[A-HJ-NP-Z0-9]{2}\d{9}|HR\d{11}|HU\d{8}|IE\d[A-Z0-9+*]\d{5}[A-Z]{1,2}|IT\d{11}|LT\d{9,12}|LU\d{8}"
    r"|LV\d{11}|MT\d{8}|NL\d{9}B\d{2}|PL\d{10}|PT\d{9}|RO\d{2,10}|SE\d{12}|SI\d{8}|SK\d{10}|XI\d{9}"
)
# A country prefix followed by a run that may contain spaces or dots ("DE 123 456 789", "NL 1234.56.789.B01").
_VAT_CANDIDATE_RE = re.compile(
    r"(?<![A-Z0-9])(?:AT|BE|BG|CY|CZ|DE|DK|EE|EL|ES|FI|FR|HR|HU|IE|IT|LT|LU|LV|MT|NL|PL|PT|RO|SE|SI|SK|XI)"
    r"[\s.]?[0-9A-Z][0-9A-Z\s.+*]{6,18}"
)
_LEGAL_RE = re.compile(
    r"(?:impressum|imprint|kvk|kamer van koophandel|handelsregister|registre du commerce|company number"
    r"|registered in|chamber of commerce|withdraw(?:al)?|widerruf|herroeping|bedenktijd|rétractation|desistimiento"
    r"|recesso|14[ -](?:day|dagen|tage|jours|días|giorni))",
    re.IGNORECASE,
)
# The copyright line ("© 2026 Acme Outdoor LLC. All rights reserved."): where a shop most often names its company.
# It sits in the footer, which the page text the skills read leaves out, so it travels with the facts. It names a
# company, but isn't an imprint: only us_identity reads it.
_COPYRIGHT_RE = re.compile(r"(?:\bcopyright\s*)?(?:©|\(c\)(?=\s*\d{4}))|\bcopyright(?=\s*\d{4})", re.IGNORECASE)
_MAX_COPYRIGHT = 3
_POLICY_KINDS: dict[str, re.Pattern[str]] = {
    "refund": re.compile(r"refund|return|retour|widerruf|rétractation|devoluci|reso", re.IGNORECASE),
    "shipping": re.compile(r"shipping|delivery|verzend|versand|livraison|envío|spedizion", re.IGNORECASE),
    "terms": re.compile(r"terms|conditions|voorwaarden|\bagb\b|cgv|condiciones|termini", re.IGNORECASE),
    "privacy": re.compile(r"privacy|datenschutz|confidentialit|privacidad", re.IGNORECASE),
    "contact": re.compile(r"contact|kontakt|contacto|contatti", re.IGNORECASE),
    # The shop's own story ("About us", /pages/about, "Over ons"): where it says who it is and where it makes things.
    "about": re.compile(
        r"about[ -]us|/about\b|/pages/about|our[ -]story|over[ -]ons|über[ -]uns|ueber-uns|qui[ -]sommes|chi[ -]siamo"
        r"|qui[eé]nes[ -]somos",
        re.IGNORECASE,
    ),
    "imprint": re.compile(
        r"impressum|imprint|legal notice|mentions légales|colofon|aviso legal|bedrijfsgegevens|company details",
        re.IGNORECASE,
    ),
}
_SHOPIFY_RE = re.compile(r"cdn\.shopify\.com|Shopify\.theme|myshopify\.com", re.IGNORECASE)
_WOO_RE = re.compile(r"woocommerce|wp-content/plugins/woocommerce", re.IGNORECASE)
_AMAZON_HOST_RE = re.compile(r"(?:^|[\s.])amazon\.[a-z.]+")
_BOL_HOST_RE = re.compile(r"(?:^|[\s.])bol\.com")
_WALMART_HOST_RE = re.compile(r"(?:^|[\s.])walmart\.com\b")
# Peer-to-peer marketplaces and service platforms, by host (the page type is decided by the classifier).
_HOST_PATTERNS: tuple[tuple[Platform, str], ...] = (
    ("ebay", r"ebay\.[a-z.]+"),
    ("marktplaats", r"marktplaats\.nl"),
    ("2dehands", r"2dehands\.be|2ememain\.be"),
    ("vinted", r"vinted\.[a-z.]+"),
    ("craigslist", r"craigslist\.[a-z.]+"),
    ("facebook", r"facebook\.com"),
    ("werkspot", r"werkspot\.nl"),
    ("thumbtack", r"thumbtack\.com"),
    ("angi", r"angi\.com|angieslist\.com"),
    ("homeadvisor", r"homeadvisor\.com"),
    ("checkatrade", r"checkatrade\.com"),
    ("taskrabbit", r"taskrabbit\.[a-z.]+"),
    ("bark", r"bark\.com"),
    ("houzz", r"houzz\.[a-z.]+"),
    ("myhammer", r"my-hammer\.de|myhammer\.de"),
    ("homeguide", r"homeguide\.com"),
)
_PLATFORM_HOSTS: tuple[tuple[Platform, re.Pattern[str]], ...] = (
    ("bol.com", _BOL_HOST_RE),
    ("walmart", _WALMART_HOST_RE),
    *((name, re.compile(rf"(?:^|[\s.])(?:{hosts})(?![a-z0-9-])")) for name, hosts in _HOST_PATTERNS),
)
_COMPARE_AT_RE = re.compile(r'"compare_at_price"\s*:\s*("?)(\d+(?:\.\d+)?)\1')
_VARIANT_PRICE_RE = re.compile(r'"price"\s*:\s*("?)(\d+(?:\.\d+)?)\1')
_VARIANT_ID_RE = re.compile(r'"id"\s*:\s*"?(\d{6,})')
_VARIANT_WINDOW = 1_500  # chars around a compare-at price that belong to the same variant object
_WS_RE = re.compile(r"\s+")
# A priceSpecification's priceType for a reference price ("https://schema.org/ListPrice", "StrikethroughPrice").
_REFERENCE_TYPE_RE = re.compile(r"(?:ListPrice|StrikethroughPrice|MSRP|SRP)$", re.IGNORECASE)
_SKIP_HIDDEN = {"script", "style", "noscript", "template", "head", "meta", "link", "svg", "input"}

_MAX_HIDDEN_CHARS = 300
_MAX_SNIPPETS = 20


def parse_page(html: str, url: str = "", *, drop_hidden: bool | None = None) -> tuple[PageFacts, str]:
    """
    Extract the facts from a page and the plain text for the LLM, parsing the HTML once.

    With ``drop_hidden`` (``settings.strip_hidden_text`` by default), the text the page hides from people
    (:func:`unfret.hidden_html.hidden_elements`) is left out of the plain text and the text signals, and kept in
    :attr:`PageFacts.hidden_text` for the injection check.

    :param html: Raw HTML of the page.
    :param url: The page's URL, used to resolve relative links and to recognise the platform.
    :param drop_hidden: Leave hidden text out; ``None``: ``settings.strip_hidden_text``.
    :return: The facts and the cleaned page text.
    """
    soup = BeautifulSoup(html, "html.parser")
    drop = settings.strip_hidden_text if drop_hidden is None else drop_hidden
    hidden = [tag for tag, _ in hidden_elements(soup)] if drop else None
    facts = extract_facts(soup, html, url, hidden=hidden)
    for tag in hidden or ():
        tag.decompose()
    return facts, strip_to_text(soup, drop_hidden=False)


def extract_facts(soup: BeautifulSoup, html: str, url: str = "", *, hidden: Sequence[Tag] | None = None) -> PageFacts:
    """
    Extract the facts from a parsed page without modifying it.

    :param soup: The parsed page.
    :param html: The raw HTML (some signals live in script text the soup keeps as strings).
    :param url: The page's URL.
    :param hidden: Elements the page hides from people: their text is left out of the text signals (imprint, VAT
        number, fees, stock) and added to :attr:`PageFacts.hidden_text`. ``None``: every element's text counts.
    :return: The facts.
    """
    facts = PageFacts(url=url, platform=_platform(soup, html, url))
    _scripts_and_meta(soup, url, facts)
    _hidden_text(soup, facts, hidden or ())
    facts.checkboxes = _checkboxes(soup)[:100]
    _timers(soup, facts)
    with _left_out(hidden or ()):
        _text_signals(soup, facts)
    _policy_links(soup, url, facts)
    _images(soup, url, facts)
    structured = _structured_data(soup, facts)
    main = structured or _main_photo_first(soup, url, facts, structured=bool(structured))
    gallery.extract(soup, url, facts, main=main)
    if facts.platform == "amazon":
        amazon.extract(soup, facts)
    elif facts.platform == "bol.com":
        bolcom.extract(soup, facts)
    elif facts.platform == "walmart":
        walmart.extract(soup, facts)
    elif facts.platform == "shopify":
        _shopify(html, facts, url)
    variants.extract(soup, url, facts)  # the variant picker's options, on any platform
    facts.brand = clean_brand(facts.brand)  # one brand string for every check: no byline phrase, no sentence
    if not facts.title:
        facts.title = _text(soup.find("h1")) or _meta(soup, "og:title")
    if not facts.image_urls and (image := _meta(soup, "og:image")):
        facts.image_urls = [urljoin(url, image)]
    if facts.platform in PRIVATE_SELLER_PLATFORMS:
        p2p.extract(soup, facts)  # the ad and the seller's account, never their name
    widgets.extract(soup, facts)  # reviews and a "was" price the structured data left out
    if facts.platform in P2P_PLATFORMS:
        facts.seller, facts.json_ld = "", without_seller(facts.json_ld)  # a private seller's name is never kept
    business.extract(soup, url, facts)
    signup.extract(soup, url, facts)  # what the page asks of the visitor: sign-up forms, the cookie banner
    _services(soup, facts)
    markup.extract(soup, url, facts)
    return facts


def _services(soup: BeautifulSoup, facts: PageFacts) -> None:
    # A provider's profile on a service platform (the platform's reviews, no names), or a company's testimonials
    # (not on a product page: its reviews are in ``reviews``). Never on a private seller's platform.
    if facts.platform in PRIVATE_SELLER_PLATFORMS:
        return
    orgs = business.organizations(soup)
    if facts.platform in service_platforms.SERVICE_PLATFORMS:
        service_platforms.extract(soup, facts, orgs)
    elif not facts.json_ld and facts.price is None:
        facts.testimonials = testimonials.extract(soup, orgs)


def without_seller(json_ld: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Product JSON-LD without the offers' seller (on a peer-to-peer ad, a private person's name).

    :param json_ld: The trimmed product nodes.
    :return: The same nodes, each offer without its ``seller``.
    """

    def offer(value: object) -> object:
        return {k: v for k, v in value.items() if k != "seller"} if isinstance(value, dict) else value

    out = []
    for node in json_ld:
        offers = node.get("offers")
        if offers is None:
            out.append(node)
        else:
            out.append({**node, "offers": [offer(o) for o in offers] if isinstance(offers, list) else offer(offers)})
    return out


def _platform(soup: BeautifulSoup, html: str, url: str) -> Platform:
    host = (urlparse(url).hostname or "").removeprefix("www.")
    canonical = soup.find("link", rel="canonical")
    canonical_host = (urlparse(str(canonical.get("href", ""))).hostname or "") if isinstance(canonical, Tag) else ""
    hosts = f"{host} {canonical_host}"
    if _AMAZON_HOST_RE.search(hosts) or (soup.find(id="productTitle") and soup.find(id="dp")):
        return "amazon"
    for name, pattern in _PLATFORM_HOSTS:
        if pattern.search(hosts):
            return name
    if _SHOPIFY_RE.search(html):
        return "shopify"
    if _WOO_RE.search(html):
        return "woocommerce"
    return "generic"


def _scripts_and_meta(soup: BeautifulSoup, url: str, facts: PageFacts) -> None:
    facts.script_srcs = [urljoin(url, str(s["src"])) for s in soup.find_all("script", src=True)][:300]
    meta: dict[str, str] = {}
    for tag in soup.find_all("meta"):
        key = tag.get("name") or tag.get("property") or tag.get("http-equiv")
        content = tag.get("content")
        if key and content and len(meta) < 100:
            meta[str(key).lower()[:100]] = str(content)[:300]
    facts.meta = meta


@contextmanager
def _left_out(tags: Sequence[Tag]) -> Iterator[None]:
    # Take elements out of the soup for a while (an empty string stands in for each), and put them back after.
    stand_ins = []
    for tag in tags:
        stand_in = NavigableString("")
        tag.replace_with(stand_in)
        stand_ins.append((stand_in, tag))
    try:
        yield
    finally:
        for stand_in, tag in stand_ins:
            stand_in.replace_with(tag)


def _hidden_text(soup: BeautifulSoup, facts: PageFacts, left_out: Sequence[Tag]) -> None:
    hidden: list[str] = []
    for tag in soup.find_all(True):
        if tag.name in _SKIP_HIDDEN:
            continue
        style = str(tag.get("style", ""))
        if tag.has_attr("hidden") or (style and _HIDDEN_STYLE_RE.search(style)):
            text = _text(tag)
            if len(text) >= 20:
                hidden.append(text[:_MAX_HIDDEN_CHARS])
    # The text left out of the AI reads, after the hidden text found here as before.
    hidden += [text[:_MAX_HIDDEN_CHARS] for tag in left_out if len(text := _text(tag)) >= 20]
    facts.hidden_text = _dedupe(hidden)[:100]


def _checkboxes(soup: BeautifulSoup) -> list[Checkbox]:
    labels_for = {str(lab["for"]): _text(lab) for lab in soup.find_all("label", attrs={"for": True})}
    boxes: list[Checkbox] = []
    for box in soup.find_all("input", attrs={"type": re.compile("^checkbox$", re.IGNORECASE)}):
        label = labels_for.get(str(box.get("id", "")), "")
        if not label and (parent := box.find_parent("label")):
            label = _text(parent)
        if not label and box.parent is not None:
            label = _text(box.parent)
        boxes.append(Checkbox(label=label[:300], name=str(box.get("name", ""))[:300], checked=box.has_attr("checked")))
    return boxes


def _timers(soup: BeautifulSoup, facts: PageFacts) -> None:
    elements = soup.find_all(True, attrs={"class": _TIMER_ATTR_RE}) + soup.find_all(True, id=_TIMER_ATTR_RE)
    timers = [
        f"<{tag.name} {_attr_summary(tag)}> {_text(tag)[:80]}".strip()
        for tag in elements
        if tag.name not in {"script", "style"} and shows_countdown(_attr_summary(tag), _text(tag))
    ]
    for script in soup.find_all("script", src=False):
        body = script.string or ""
        runs = (m for m in _TIMER_SCRIPT_RE.finditer(body) if script_countdown_runs(body, m.start(), m.group()))
        if m := next(runs, None):
            timers.append(f"script: {_squash(body[max(0, m.start() - 60) : m.end() + 120])}")
    # A countdown library loaded on the page (jquery.countdown.js) shows nothing by itself: not listed.
    facts.timers = _dedupe(timers)[:50]


def shows_countdown(attrs: str, text: str) -> bool:
    """
    Whether an element named like a countdown or urgency widget shows a countdown.

    It must show one (a clock, time units, a reservation or "ends in" line), or be named a countdown or timer and be
    empty (a script fills it in). Delivery cut-off timers and slider autoplay timers are no countdowns.

    :param attrs: The element's id and class (:func:`_attr_summary`).
    :param text: Its text.
    :return: ``True`` for a countdown.
    """
    if _NOT_A_COUNTDOWN_RE.search(attrs) or _NOT_A_COUNTDOWN_RE.search(text[:200]):
        return False
    if _TIMER_TEXT_RE.search(text):
        return True
    return not _EMPTY_CLOCK_RE.sub("", text) and _TIMER_NAME_RE.search(attrs) is not None


def script_countdown_runs(body: str, at: int, word: str = "countdown") -> bool:
    """
    Whether the countdown a script mentions at ``at`` runs.

    It must not be switched off or a delivery cut-off, and must have timer code (or, for an app's settings, the line
    it shows the shopper) close by. An "evergreen" timer needs no more: the name says it restarts for every visitor.

    :param body: The script.
    :param at: Where the countdown word is.
    :param word: The word found there.
    :return: ``True`` when it runs.
    """
    near = body[max(0, at - _SCRIPT_LINE_REACH) : at + _SCRIPT_LINE_REACH]
    # A settings object names its switch first ("countdown_setting":{"is_active":0, … "sale ends in" …}).
    settings_block = body[max(0, at - _SCRIPT_SWITCH_REACH) : at + _SCRIPT_LINE_REACH]
    if _TIMER_OFF_RE.search(settings_block) or _NOT_A_COUNTDOWN_RE.search(near):
        return False
    if word.lower().startswith("evergreen"):
        return True
    reach = body[max(0, at - _SCRIPT_CODE_REACH) : at + _SCRIPT_CODE_REACH]
    return bool(_TIMER_CODE_RE.search(reach) or _TIMER_LINE_RE.search(near))


def stock_left(text: str) -> int | None:
    """
    The count the page's first low-stock claim names ("Only 3 left" → 3).

    :param text: The page's visible text.
    :return: 1–999, or ``None`` without a claim (or one of 0).
    """
    for m in _STOCK_LEFT_RE.finditer(text):
        count = int(next(g for g in m.groups() if g))
        if count >= 1:
            return count
    return None


def _text_signals(soup: BeautifulSoup, facts: PageFacts) -> None:
    text = _squash(soup.get_text(" "))
    facts.fee_mentions = _dedupe(fee_mentions(text))[:_MAX_SNIPPETS]
    facts.stock_left = stock_left(text)
    facts.vat_ids = _dedupe(_vat_ids(text))[:10]
    facts.legal_mentions = _dedupe(_snippets(_LEGAL_RE, text, 60, 100))[:_MAX_SNIPPETS]
    # Not cut at the first full stop like the legal snippets: "Co. LLC" and "L.L.C." have them inside the name.
    lines = _dedupe(_squash(text[m.start() : m.end() + 100]) for m in _COPYRIGHT_RE.finditer(text))
    facts.copyright_lines = lines[:_MAX_COPYRIGHT]


def fee_mentions(text: str) -> list[str]:
    """
    Sentences that name an extra charge on top of the price (a service, handling or booking fee).

    Shipping wording is not one, nor a fee the sentence rules out or hedges ("no service fee", "exclusief eventuele
    servicekosten", "service fee: free").

    :param text: The page's visible text.
    :return: The sentences, in order.
    """
    found = []
    for m, snippet in zip(_FEE_RE.finditer(text), _snippets(_FEE_RE, text, 80, 80), strict=True):
        head = text[max(0, m.start() - 60) : m.start()]
        if _FEE_DENIED_BEFORE_RE.search(head) or _FEE_DENIED_AFTER_RE.search(text[m.end() : m.end() + 40]):
            continue
        found.append(snippet)
    return found


def _snippets(pattern: re.Pattern[str], text: str, before: int, after: int) -> Iterable[str]:
    # The keyword plus its sentence (up to `before`/`after` chars either side). Widening by slicing instead of a
    # leading `[^.]{0,80}` in the pattern keeps matching linear: that prefix retried 80 starts at every character.
    for m in pattern.finditer(text):
        lo, hi = max(m.start() - before, 0), min(m.end() + after, len(text))
        head = text[lo : m.start()]
        tail = text[m.end() : hi]
        head = head[head.rfind(".") + 1 :] if "." in head else head
        cut = tail.find(".")
        yield _squash(head + m.group() + (tail[:cut] if cut >= 0 else tail))


def _vat_ids(text: str) -> list[str]:
    found: list[str] = []
    for m in _VAT_CANDIDATE_RE.finditer(text):
        squashed = re.sub(r"[\s.]", "", m.group())
        # The run may swallow what follows the number; keep its longest prefix that is a valid VAT format.
        for end in range(len(squashed), 7, -1):
            if _VAT_RE.fullmatch(squashed[:end]):
                found.append(squashed[:end])
                break
    return found


def _policy_links(soup: BeautifulSoup, url: str, facts: PageFacts) -> None:
    links: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        label = f"{_text(a)} {a['href']}"
        for kind, pattern in _POLICY_KINDS.items():
            if kind not in links and pattern.search(label):
                links[kind] = urljoin(url, str(a["href"]))[:500]
    facts.policy_links = links


def _images(soup: BeautifulSoup, url: str, facts: PageFacts) -> None:
    images: list[str] = []
    for img in soup.find_all("img"):
        src = img.get("data-old-hires") or img.get("src") or img.get("data-src")
        if isinstance(src, str) and src and not src.startswith("data:") and not src.lower().endswith(".svg"):
            images.append(urljoin(url, src))
    facts.image_urls = _dedupe(images)[:50]


# A product with variants is a schema.org ProductGroup (Google's variant markup, which Shopify themes emit) whose
# offers sit on its variants (``hasVariant``); a product page may also state its rating in a separate block whose
# ``itemReviewed`` is the product.
_PRODUCT_TYPES = frozenset({"Product", "ProductGroup"})


def _kinds(node: dict[str, Any]) -> set[str]:
    kind = node.get("@type", "")
    return {k for k in (kind if isinstance(kind, list) else [kind]) if isinstance(k, str) and k}


def _json_ld(soup: BeautifulSoup) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    products: list[dict[str, Any]] = []
    ratings: list[dict[str, Any]] = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            _walk_json_ld(json.loads(script.string or ""), products, ratings)
        except ValueError, TypeError:
            continue
    return products, ratings


def _walk_json_ld(node: object, products: list[dict[str, Any]], ratings: list[dict[str, Any]]) -> None:
    if isinstance(node, list):
        for item in node:
            _walk_json_ld(item, products, ratings)
    elif isinstance(node, dict):
        if _kinds(node) & _PRODUCT_TYPES:
            products.append(node)
        elif (rating := _product_rating(node)) is not None:
            ratings.append(rating)
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                _walk_json_ld(node[key], products, ratings)


def _about_a_product(item: object) -> bool:
    return isinstance(item, dict) and bool(_kinds(item) & _PRODUCT_TYPES)


def _product_rating(node: dict[str, Any]) -> dict[str, Any] | None:
    # An AggregateRating of a product, on its own or wrapped in an untyped block; never a shop's own rating.
    kinds = _kinds(node)
    rating = node if "AggregateRating" in kinds else node.get("aggregateRating") if not kinds else None
    return rating if isinstance(rating, dict) and _about_a_product(rating.get("itemReviewed")) else None


def _variant_images(product: dict[str, Any]) -> object:
    variants = product.get("hasVariant")
    for variant in variants if isinstance(variants, list) else [variants]:
        if isinstance(variant, dict) and variant.get("image"):
            return variant["image"]
    return None


def _variant_offers(product: dict[str, Any]) -> object:
    variants = product.get("hasVariant")
    for variant in variants if isinstance(variants, list) else [variants]:
        if isinstance(variant, dict) and variant.get("offers"):
            return variant["offers"]
    return None


def _main_photo_first(soup: BeautifulSoup, url: str, facts: PageFacts, *, structured: bool) -> list[str]:
    # The photo checks take a product page's first image as its main photo. Without one in the structured data, the
    # page's own markup comes first in document order: on most shops the header's logo, a flag or a menu's picture
    # of another product. A product page's Open Graph image is its product photo (Shopify, WooCommerce and most
    # shop systems set it to the featured image), so it goes first. Pages that don't say they are about a product
    # (a service company's site, whose Open Graph image is often its logo) keep their order.
    image = _meta(soup, "og:image:secure_url") or _meta(soup, "og:image")
    if structured or not image or image.startswith("data:"):
        return []
    if _meta(soup, "og:type").strip().lower() not in {
        "product",
        "product.item",
        "product.group",
        "og:product",
    } and not any(_about_a_product(p) for p in facts.json_ld):
        return []
    facts.image_urls = _dedupe([urljoin(url, image), *facts.image_urls])[:50]
    return [urljoin(url, image)]


def _structured_data(soup: BeautifulSoup, facts: PageFacts) -> list[str]:
    """
    Read the product, its offer, rating, reviews and photos from the page's JSON-LD.

    :param soup: The parsed page.
    :param facts: Filled in place.
    :return: The product's photos the structured data named (they then come first in ``image_urls``).
    """
    products, ratings = _json_ld(soup)
    facts.json_ld = [_trim(p) for p in products[:20]]
    photos: list[str] = []
    if products:
        product = products[0]
        facts.title = facts.title or str(product.get("name") or "")[:2000]
        brand = product.get("brand")
        facts.brand = facts.brand or str(brand.get("name", "") if isinstance(brand, dict) else brand or "")[:300]
        _apply_offer(product.get("offers"), facts)
        _apply_rating(product.get("aggregateRating"), facts)
        _apply_reviews(product.get("review"), facts)
        # A ProductGroup (Shopify's, among others) may name its photos on its variants only.
        photos = _apply_images(product.get("image") or _variant_images(product), facts)
    if ratings:
        _apply_rating(ratings[0], facts)
    if facts.price is None:
        facts.price = _number(_meta(soup, "product:price:amount") or _meta(soup, "og:price:amount"))
        facts.currency = facts.currency or _meta(soup, "product:price:currency") or _meta(soup, "og:price:currency")
    if facts.price is None and products:
        # A ProductGroup's own price is its variants' (the page's Open Graph price, read above, is the one on show).
        _apply_offer(_variant_offers(products[0]), facts)
    if products and facts.list_price is None and facts.price is not None:
        facts.list_price = reference_price(products[0].get("offers"), facts.price)
    if facts.rating is None or facts.rating_count is None:
        _microdata_rating(soup, facts)
    if not facts.reviews:
        _microdata_reviews(soup, facts)
    return photos if products else []


def _apply_offer(offers: object, facts: PageFacts) -> None:
    offer = offers[0] if isinstance(offers, list) and offers else offers
    if not isinstance(offer, dict):
        return
    if facts.price is None:
        facts.price = _number(offer.get("price") or offer.get("lowPrice"))
    facts.currency = facts.currency or str(offer.get("priceCurrency") or "")[:8]
    seller = offer.get("seller")
    if isinstance(seller, dict) and not facts.seller:
        facts.seller = str(seller.get("name") or "")[:300]


def reference_price(offers: object, price: float) -> float | None:
    """
    The offer's reference price in its structured data, above the price on offer.

    A ``priceSpecification`` whose ``priceType`` is a list or strike-through price (Google's markup for a "was" price).

    :param offers: The product's ``offers``.
    :param price: The price on offer.
    :return: The reference price, or ``None``.
    """
    offer = offers[0] if isinstance(offers, list) and offers else offers
    specs = offer.get("priceSpecification") if isinstance(offer, dict) else None
    for spec in specs if isinstance(specs, list) else [specs]:
        if not isinstance(spec, dict) or not _REFERENCE_TYPE_RE.search(str(spec.get("priceType") or "")):
            continue
        if (was := _number(spec.get("price"))) is not None and was > price:
            return was
    return None


def _microdata_rating(soup: BeautifulSoup, facts: PageFacts) -> None:
    rating = soup.find(itemprop="aggregateRating")
    if not isinstance(rating, Tag):
        return
    value, count = rating.find(itemprop="ratingValue"), rating.find(itemprop=["reviewCount", "ratingCount"])
    if facts.rating is None and isinstance(value, Tag):
        facts.rating = parse_rating(str(value.get("content") or _text(value)))
    if facts.rating_count is None and isinstance(count, Tag):
        facts.rating_count = parse_count(str(count.get("content") or _text(count)))


def _apply_rating(rating: object, facts: PageFacts) -> None:
    if not isinstance(rating, dict):
        return
    if facts.rating is None:
        facts.rating = _number(rating.get("ratingValue"), 5)
    if facts.rating_count is None:
        count = _number(rating.get("ratingCount") or rating.get("reviewCount"))
        facts.rating_count = int(count) if count is not None else None


def _apply_reviews(reviews: object, facts: PageFacts) -> None:
    items = reviews if isinstance(reviews, list) else [reviews] if isinstance(reviews, dict) else []
    for r in items[:100]:
        if not isinstance(r, dict):
            continue
        rating_node = r.get("reviewRating")
        stars = rating_node.get("ratingValue") if isinstance(rating_node, dict) else rating_node
        facts.reviews.append(
            Review(
                rating=_number(stars, 5),
                posted=parse_date(str(r.get("datePublished") or "")),
                title=str(r.get("name") or "")[:300],
                body=str(r.get("reviewBody") or "")[:2000],
            )
        )


def _apply_images(images: object, facts: PageFacts) -> list[str]:
    items = images if isinstance(images, list) else [images] if images else []
    # An ImageObject names its file as `url` or as `contentUrl` (IKEA's, among others).
    found = [(i.get("url") or i.get("contentUrl")) if isinstance(i, dict) else i for i in items]
    urls = [urljoin(facts.url, u) for u in found if isinstance(u, str) and u and not u.startswith("data:")]
    facts.image_urls = _dedupe([*urls, *facts.image_urls])[:50]
    return urls


def _microdata_reviews(soup: BeautifulSoup, facts: PageFacts) -> None:
    for container in soup.find_all(itemprop="review")[:100]:
        rating = container.find(itemprop="ratingValue")
        posted = container.find(itemprop="datePublished")
        body = container.find(itemprop="reviewBody")
        facts.reviews.append(
            Review(
                rating=parse_rating(str(rating.get("content") or _text(rating))) if isinstance(rating, Tag) else None,
                posted=parse_date(str(posted.get("content") or _text(posted))) if isinstance(posted, Tag) else None,
                body=_text(body)[:2000] if isinstance(body, Tag) else "",
            )
        )


def _shopify_amount(digits: str) -> float:
    # Shopify's product JSON stores integer amounts in cents; a decimal ("29.99", from a theme's money filter) is
    # already in the currency. An integer is never read as whole units: that turned "2495" into a 99% discount.
    return float(digits) if "." in digits else round(int(digits) / 100, 2)


def shopify_compare_at(html: str, price: float, url: str = "") -> float | None:
    """
    The struck-through "was" price of the variant on show, from Shopify's product JSON.

    Each compare-at price is bound to its variant: the one named by ``?variant=`` in the URL, else the one whose
    own price is the listed price. Without such a match, only a compare-at price every variant shares counts. A
    value at or below the listed price (an empty or stale compare-at) is never a discount.

    :param html: The page HTML.
    :param price: The listed price.
    :param url: The page URL (for ``?variant=``).
    :return: The was-price, or ``None``.
    """
    variant = parse_qs(urlsplit(url).query).get("variant", [""])[0]
    candidates: list[tuple[float, bool, bool]] = []  # (was, is the URL's variant, own price is the listed price)
    for m in _COMPARE_AT_RE.finditer(html):
        lo = max(m.start() - _VARIANT_WINDOW, 0)
        ids = _VARIANT_ID_RE.findall(html, lo, m.start())
        prices = list(_VARIANT_PRICE_RE.finditer(html, lo, m.end() + _VARIANT_WINDOW))
        nearest = min(prices, key=lambda p: abs(p.start() - m.start()), default=None)
        own = _shopify_amount(nearest.group(2)) if nearest else None
        candidates.append((_shopify_amount(m.group(2)), bool(variant) and ids[-1:] == [variant], own == price))
    if not candidates:
        return None
    chosen = [c for c in candidates if c[1]] or [c for c in candidates if c[2]]
    values = {c[0] for c in (chosen or candidates)}
    if len(values) != 1:
        return None  # variants disagree and none is the one on show
    was = values.pop()
    return was if was > price else None


def _shopify(html: str, facts: PageFacts, url: str) -> None:
    if facts.list_price is None and facts.price is not None:
        facts.list_price = shopify_compare_at(html, facts.price, url)


def _trim(node: dict[str, Any]) -> dict[str, Any]:
    keep = ("@type", "name", "brand", "sku", "gtin", "gtin13", "gtin12", "gtin8", "mpn", "offers", "aggregateRating")
    trimmed = {k: node[k] for k in keep if k in node}
    raw = json.dumps(trimmed, default=str)
    return trimmed if len(raw) <= 4_000 else {k: trimmed[k] for k in ("@type", "name", "brand") if k in trimmed}


def _meta(soup: BeautifulSoup, key: str) -> str:
    tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
    return str(tag.get("content", "")) if isinstance(tag, Tag) else ""


def _number(value: object, maximum: float | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    number = float(value) if isinstance(value, int | float) else parse_number(str(value))
    if number is None or number < 0 or (maximum is not None and number > maximum):
        return None
    return number


def _text(tag: object) -> str:
    return _squash(tag.get_text(" ")) if isinstance(tag, Tag) else ""


def _squash(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _attr_summary(tag: Tag) -> str:
    parts = [f'id="{tag["id"]}"'] if tag.get("id") else []
    if classes := tag.get("class"):
        parts.append(f'class="{" ".join(classes) if isinstance(classes, list) else classes}"')
    return " ".join(parts)[:120]


def _dedupe(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out
