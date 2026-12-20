"""
Environment: a green claim the shop makes about the product, and whether the page backs it up (Floris, 2026-11-30).

Not certification for its own sake, but a claim must be verifiable somehow. A generic claim ("eco-friendly",
"sustainable", "climate neutral", …; EU Directive 2024/825 bans unsubstantiated ones since 2026-09-27) counts as
**backed** when any of these holds:

1. **Materials**: the materials the page states support it (:data:`SUPPORTS`: "100% recycled aluminium", "organic
   cotton", "solid oak"). A material that contradicts the claim ("recycled" on 100% polyester with nothing recycled
   in it) is a finding of its own.
2. **An explanation with specifics**: what, how much, compared to what ("uses 40% less water than conventional
   cotton"). A vague restatement doesn't count.
3. **A link to evidence** near the claim (a sustainability report, an LCA or EPD, the material maker's or a
   certifier's page) that resolves and names the product, its brand or a material it states: one cached request
   through :func:`unfret.net.fetch_public`. Its content isn't judged beyond that.
4. **A recognised certification** (:data:`SCHEMES`), its licence number checked against the scheme's format where it
   has one. A badge that isn't from a recognized scheme.("Eco Certified ✓") backs nothing and is a finding.

A generic claim with none of the four is the finding ("The page calls the product 'eco-friendly' without saying
why"). Only the shop's own words about the product count (:func:`product_zone`: title, description, the product
section), not its footer, blog or supplier links, nor shoppers' reviews.
"""

import re
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from html import unescape
from urllib.parse import urljoin, urlparse

import structlog

from unfret.addons import AddOnFinding
from unfret.config import settings
from unfret.facts import PageFacts

logger = structlog.get_logger("unfret")

PAGE = "The page"
DIRECTIVE = "The page; EU Directive 2024/825 (generic environmental claims)"
DIRECTIVE_URL = "https://eur-lex.europa.eu/eli/dir/2024/825/oj"
# The product section: this many characters of the cleaned page from the product's title on (the buy area, the
# description and the specs come right after it; the footer, the blog and related products later).
ZONE_CHARS = 4_000
# Links to evidence count within this many characters of the claim in the page's HTML.
LINK_WINDOW = 1_500

# Generic environmental claims (Directive 2024/825, Annex I point 4a, 4c): phrases, not single words, so "Eco mode"
# on a washing machine or "durable" ("duurzaam") never count.
GENERIC_RE = re.compile(
    r"\b(?:eco[\s-]?friendly|environment(?:ally)?[\s-]friendly|earth[\s-]friendly|planet[\s-]friendly|"
    r"climate[\s-](?:friendly|neutral|positive)|carbon[\s-]neutral|co2[\s-]neutral|net[\s-]zero\s+product|"
    r"sustainabl[ey]\s+(?:made|sourced|produced|product|choice|alternative|materials?|fashion)|"
    r"green(?:er)?\s+choice|kind\s+to\s+the\s+planet|"
    r"milieuvriendelijk\w*|klimaatneutra\w*|co2[\s-]neutra\w*|duurzaam\s+geproduceerd|"
    r"umweltfreundlich\w*|klimaneutral\w*|nachhaltig\s+(?:hergestellt|produziert)|"
    r"[ée]co[\s-]?responsable|respectueu(?:x|se)\s+de\s+l['’]environnement|neutre\s+en\s+carbone)\b",
    re.IGNORECASE,
)
# "not eco-friendly", "how to be more eco-friendly": no claim about the product.
_NEGATED_RE = re.compile(
    r"(?:\b(?:not|no|niet|nicht|pas)\s+(?:\w+\s+)?|\bhow\s+to\s+(?:be\s+)?(?:more\s+)?)$", re.IGNORECASE
)
# Specific claims a stated material can contradict: the claim's kind and how the page writes it.
SPECIFIC: dict[str, re.Pattern[str]] = {
    "recycled": re.compile(
        r"\b(?:made\s+(?:from|of|with)\s+)?recycled\b|\bgerecycled\w*|\brecycelt\w*", re.IGNORECASE
    ),
    "organic": re.compile(r"\borganic\b|\bbiologisch\w*|\bbio[\s-]baumwolle\b", re.IGNORECASE),
    "biodegradable": re.compile(r"\b(?:bio[\s-]?degradable|compostable|biologisch\s+afbreekbaar)\b", re.IGNORECASE),
    "plastic_free": re.compile(
        r"\b(?:plastic[\s-]free|zero\s+plastic|no\s+plastic|plasticvrij|plastikfrei)\b", re.IGNORECASE
    ),
}
_MADE_OF = (
    r"\b(?:made\s+(?:of|from|with)|materials?\s*:|crafted\s+from|constructed\s+(?:of|from)|"
    r"(?:100\s?%|pure)\s+)\s*(?:\w+\s+){0,2}?"
)
_LEAD_WORDS_RE = re.compile(r"^(?:made\s+(?:of|from|with)|materials?\s*:|crafted\s+from|constructed\s+(?:of|from))\s*")
# Which stated materials support which kind of claim. A generic claim is supported by any of them.
SUPPORTS: dict[str, re.Pattern[str]] = {
    "recycled": re.compile(
        r"\b(?:\d{1,3}\s?%\s+)?recycled\s+(?:aluminium|aluminum|steel|polyester|PET|plastic|nylon|polyamide|cotton|"
        r"wool|paper|cardboard|glass|rubber)\b|\bECONYL\b|\brPET\b|"
        r"\b(?:polyester|polyamid\w*|nylon|aluminium|aluminum|plastic|kunststof|cotton|katoen|baumwolle)\s*"
        r"\(?\s*(?:min\.?\s*)?(?:\d{1,3}\s?%\s*)?(?:recycled|recycelt\w*|gerecycled\w*)|"
        r"\b(?:recycelte\w*|gerecyclede?)\s+(?:polyester|polyamid\w*|nylon|kunststof|plastik|aluminium)\b",
        re.IGNORECASE,
    ),
    "organic": re.compile(r"\borganic\s+(?:cotton|linen|hemp|wool|bamboo)\b|\bGOTS\b", re.IGNORECASE),
    # Natural and plastic-free materials count only as what the product is made of ("made of bamboo", "Material:
    # stainless steel", "100% linen", "solid oak"), not a glass cooktop the product sits on.
    "biodegradable": re.compile(
        rf"{_MADE_OF}(?:natural\s+rubber|cork|bamboo|hemp|linen|jute|sisal|cotton|wool)\b|"
        r"\b100\s?%\s+(?:cotton|wool|linen|hemp|silk)\b",
        re.IGNORECASE,
    ),
    "plastic_free": re.compile(
        rf"\bsolid\s+(?:oak|walnut|pine|beech|teak|wood)\b|{_MADE_OF}(?:stainless\s+steel|glass|cork|bamboo|ceramic)\b",
        re.IGNORECASE,
    ),
    "low_energy": re.compile(r"\benergy\s+(?:class|label)\s*:?\s*A\b|\bENERGY\s+STAR\b", re.IGNORECASE),
}
# A stated composition that contradicts a kind of claim: wholly synthetic, with nothing recycled in it.
_SYNTHETIC_RE = re.compile(
    r"\b(?:100\s?%\s+(?:polyester|nylon|polyamide|acrylic|polypropylene|PVC|polyurethane|PU|ABS)|"
    r"virgin\s+(?:polyester|plastic|nylon|PET))\b",
    re.IGNORECASE,
)
_QUALIFIED_RE = re.compile(r"recycl|recycel|gerecycl|organic|biolog|\bbio\b", re.IGNORECASE)
CONTRADICTED_BY_SYNTHETIC = frozenset({"recycled", "organic", "biodegradable", "plastic_free", "generic"})
# An explanation with specifics: a number with a comparison, or a measured quantity, about an environmental impact
# (never a price: "save up to 80%").
_IMPACT = r"water|energy|electricity|power|co2|carbon|emissions?|plastic|waste|packaging|fuel|kwh"
_SPECIFICS_RE = re.compile(
    rf"\b\d+(?:[.,]\d+)?\s?%\s+(?:less|fewer|lower|reduction|saving)\b[^.]{{0,30}}?\b(?:{_IMPACT})|"
    rf"\b(?:less|lower|fewer|saves?|reduces?|reduction\s+of)\s+(?:{_IMPACT})\b[^.]{{0,40}}?\b\d+(?:[.,]\d+)?\s?"
    r"(?:%|kg|g|litres?|liters?|l\b|kwh|tonnes?|tons?)|"
    r"\b\d+(?:[.,]\d+)?\s?(?:kg|g|t)\s?co2(?:e|-eq)?\b|"
    rf"\b(?:{_IMPACT})\b[^.]{{0,40}}?\b(?:compared\s+(?:to|with)|than\s+(?:conventional|regular|standard|virgin))\b"
    r"[^.]{0,60}?\d",
    re.IGNORECASE,
)
# Recognised certification schemes (curated), with the shape of their licence numbers where they have one.
SCHEMES: tuple[tuple[str, re.Pattern[str], re.Pattern[str] | None], ...] = (
    ("EU Ecolabel", re.compile(r"\bEU[\s-]?Ecolabel\b", re.IGNORECASE), re.compile(r"\b[A-Z]{2}/\d{3}/\d{3,5}\b")),
    ("FSC", re.compile(r"\bFSC\b"), re.compile(r"\bFSC[®\s-]*(?:C|N)\d{6}\b")),
    ("PEFC", re.compile(r"\bPEFC\b"), re.compile(r"\bPEFC/\d{2}-\d{2}-\d{2,4}\b")),
    ("GOTS", re.compile(r"\bGOTS\b|Global Organic Textile Standard", re.IGNORECASE), re.compile(r"\bCU\s?\d{5,7}\b")),
    ("OEKO-TEX", re.compile(r"\bOEKO[\s-]?TEX\b", re.IGNORECASE), re.compile(r"\b\d{2}\.[A-Z]{2,5}\.\d{5}\b")),
    ("Fairtrade", re.compile(r"\bFairtrade\b", re.IGNORECASE), re.compile(r"\bFLO\s?ID\s?\d{3,6}\b", re.IGNORECASE)),
    (
        "Blue Angel",
        re.compile(r"Blauer Engel|Blue Angel", re.IGNORECASE),
        re.compile(r"\bRAL-UZ\s?\d{1,3}\b", re.IGNORECASE),
    ),
    ("Nordic Swan", re.compile(r"Nordic Swan|Svanen|Nordic Ecolabel", re.IGNORECASE), None),
    ("Cradle to Cradle", re.compile(r"Cradle to Cradle", re.IGNORECASE), None),
    ("GRS", re.compile(r"\bGRS\b|Global Recycled Standard", re.IGNORECASE), None),
    ("RCS", re.compile(r"Recycled Claim Standard", re.IGNORECASE), None),
    ("B Corp", re.compile(r"\bB[\s-]?Corp(?:oration)?\b|Certified B Corporation", re.IGNORECASE), None),
    ("EU organic", re.compile(r"\bEU[\s-]organic\b|\bEU[\s-]Bio\b|\bEU-Biosiegel\b", re.IGNORECASE), None),
    ("ENERGY STAR", re.compile(r"\bENERGY\s?STAR\b", re.IGNORECASE), None),
    ("bluesign", re.compile(r"\bbluesign\b", re.IGNORECASE), None),
)
# A badge or label that claims a certification without a scheme behind it.
_BADGE_RE = re.compile(
    r"\b(?:(?:100\s?%\s+)?(?:eco|green|sustainab\w*|environment\w*|planet|nature)[\s-]+"
    r"(?:certified|approved|verified|seal|guaranteed)|certified\s+(?:eco|green|sustainable|eco[\s-]?friendly))\b",
    re.IGNORECASE,
)
# Words that make a link look like evidence: its address or its text.
_EVIDENCE_LINK_RE = re.compile(
    r"sustainab|report|lca\b|life[\s-]?cycle|\bepd\b|environmental[\s-]product[\s-]declaration|impact|"
    r"certificat|footprint|carbon|esg|csr|duurzaam|nachhaltig|\.pdf\b",
    re.IGNORECASE,
)
_ANCHOR_RE = re.compile(r"<a\b[^>]*?\bhref\s*=\s*[\"']([^\"'#][^\"']*)[\"'][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
# Address → (when it was checked, whether it resolved and named the product), per process.
_LINKS: dict[str, tuple[float, bool]] = {}
_LINK_TTL_S = 7 * 24 * 3600


@dataclass(frozen=True)
class Claim:
    """A green claim as the page writes it, and its kind (``generic`` or one of :data:`SPECIFIC`)."""

    text: str
    kind: str
    start: int


@dataclass
class Backing:
    """What backs the page's green claims, in words, by path."""

    materials: list[str] = field(default_factory=list)
    specifics: str = ""
    schemes: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    def words(self) -> str:
        """
        The backing in words: "recycled aluminium (materials); a linked report".

        :return: The words, or ``""`` when nothing backs the claims.
        """
        parts = [f"{m} (materials)" for m in self.materials[:2]]
        if self.specifics:
            parts.append(f"'{self.specifics}' (explained on the page)")
        parts += [f"{s} (certification)" for s in self.schemes[:2]]
        parts += ["a linked report or certificate" for _ in self.links[:1]]
        return "; ".join(parts)


def _quote(text: str, limit: int = 80) -> str:
    return re.sub(r"\s+", " ", text).strip()[:limit]


def product_zone(facts: PageFacts, cleaned: str) -> str:
    """
    The shop's own words about the product: title, structured and meta description, and the product section.

    The product section is :data:`ZONE_CHARS` characters of the cleaned page from the title on (the buy area,
    description and specs), or from the start when the title isn't found. Shoppers' reviews are removed.

    :param facts: The page facts.
    :param cleaned: The page's cleaned text.
    :return: The text.
    """
    product = facts.json_ld[0] if facts.json_ld else {}
    description = product.get("description") if isinstance(product.get("description"), str) else ""
    meta = facts.meta.get("og:description") or facts.meta.get("description") or ""
    start = cleaned.find(facts.title[:60]) if facts.title else -1
    section = cleaned[max(start, 0) : max(start, 0) + ZONE_CHARS]
    text = "\n".join([facts.title, str(description or ""), meta, section])
    for review in facts.reviews:
        for part in (review.body, review.title):
            if len(part) >= 20:
                text = text.replace(part, " ")
    return text


def claims(text: str) -> list[Claim]:
    """
    The green claims in the text: generic ones and the specific ones a material can contradict.

    :param text: The product zone.
    :return: The claims in page order, without repeats.
    """
    found = [
        Claim(_quote(m.group(0)).lower(), "generic", m.start())
        for m in GENERIC_RE.finditer(text)
        if not _NEGATED_RE.search(text[max(0, m.start() - 30) : m.start()])
    ]
    for kind, pattern in SPECIFIC.items():
        for m in pattern.finditer(text):
            if not _NEGATED_RE.search(text[max(0, m.start() - 30) : m.start()]):
                found.append(Claim(_quote(m.group(0)).lower(), kind, m.start()))
                break
    seen: set[tuple[str, str]] = set()
    unique = []
    for c in sorted(found, key=lambda c: c.start):
        if (c.text, c.kind) not in seen:
            seen.add((c.text, c.kind))
            unique.append(c)
    return unique


def supporting_materials(text: str, kinds: Iterable[str]) -> list[str]:
    """
    The stated materials that support a kind of claim (:data:`SUPPORTS`).

    :param text: The product zone.
    :param kinds: The claim kinds; ``generic`` is supported by any supporting material.
    :return: The materials as written, without repeats.
    """
    wanted = set(kinds)
    tables = SUPPORTS.values() if "generic" in wanted else [SUPPORTS[k] for k in wanted if k in SUPPORTS]
    found = (
        _LEAD_WORDS_RE.sub("", _quote(m.group(0).replace("(", " ")).lower()) for p in tables for m in p.finditer(text)
    )
    return list(dict.fromkeys(found))


def contradiction(text: str, kinds: Iterable[str]) -> str:
    """
    A stated composition that contradicts the claims: wholly synthetic, with nothing recycled or organic stated.

    :param text: The product zone.
    :param kinds: The claim kinds.
    :return: The composition as written ("100% polyester"), or ``""``.
    """
    if not set(kinds) & CONTRADICTED_BY_SYNTHETIC or supporting_materials(text, ["recycled", "organic"]):
        return ""
    for m in _SYNTHETIC_RE.finditer(text):
        around = text[max(0, m.start() - 25) : m.end() + 40]
        if not _QUALIFIED_RE.search(around):  # "100% polyester (min. 90% gerecycled)" is no contradiction
            return _quote(m.group(0)).lower()
    return ""


def specifics(text: str, near: int) -> str:
    """
    An explanation with specifics near a claim: a number with a comparison or a measured quantity.

    :param text: The product zone.
    :param near: Where the claim is.
    :return: The explanation's words, or ``""``.
    """
    window = text[max(0, near - 600) : near + 600]
    m = _SPECIFICS_RE.search(window)
    return _quote(m.group(0), 60) if m else ""


def schemes(text: str) -> tuple[list[str], list[str]]:
    """
    The recognised schemes the text names, and the badges that claim a certification without one.

    :param text: The product zone.
    :return: ``(schemes, badges)``: a scheme with its licence number when it shows one in the scheme's format
        ("OEKO-TEX (licence 12.HCN.12345)"); a badge as written ("eco certified").
    """
    named = []
    for name, mention, number in SCHEMES:
        if mention.search(text):
            m = number.search(text) if number else None
            named.append(f"{name} (license {m.group(0)})" if m else name)
    badges = []
    for m in _BADGE_RE.finditer(text):
        before = text[max(0, m.start() - 40) : m.start()]
        if not any(mention.search(before + m.group(0)) for _, mention, _ in SCHEMES):
            badges.append(_quote(m.group(0)).lower())
    return named, list(dict.fromkeys(badges))


def evidence_links(html: str, claim: str, base: str) -> list[str]:
    """
    Links near the claim in the page's HTML that look like evidence (a report, an LCA or EPD, a certificate).

    :param html: The page's HTML ("" when only its text was sent).
    :param claim: The claim as written.
    :param base: The page's address, for relative links.
    :return: Absolute http(s) addresses, at most two.
    """
    at = html.lower().find(claim.lower()[:30]) if html and claim else -1
    if at < 0:
        return []
    window = html[max(0, at - LINK_WINDOW) : at + LINK_WINDOW]
    found = []
    for m in _ANCHOR_RE.finditer(window):
        href, label = unescape(m.group(1)).strip(), _TAG_RE.sub(" ", m.group(2))
        if not _EVIDENCE_LINK_RE.search(href + " " + label):
            continue
        url = urljoin(base, href) if base else href
        if urlparse(url).scheme in {"http", "https"}:
            found.append(url)
    return list(dict.fromkeys(found))[:2]


async def link_backs(url: str, names: list[str]) -> bool:
    """
    Whether an evidence link resolves and names the product, its brand or a material (one cached request).

    :param url: The link.
    :param names: Words it should name (the brand, title words, materials), lower case.
    :return: ``True`` when it does; ``False`` when it doesn't, the request failed, or lookups are off.
    """
    if not settings.addons_evidence_lookup:
        return False
    now = time.monotonic()
    if (hit := _LINKS.get(url)) is not None and now - hit[0] < _LINK_TTL_S:
        return hit[1]
    from unfret.net import fetch_public  # noqa: PLC0415 - the network module, only when a link is checked

    try:
        body = await fetch_public(
            url,
            timeout=settings.addons_eprel_timeout_s,
            total_timeout=settings.addons_eprel_timeout_s * 2,
            max_bytes=2_000_000,
        )
    except Exception as exc:  # noqa: BLE001 - any failure: the link backs nothing
        logger.info("evidence_link_failed", error=type(exc).__name__)
        return False
    text = body[:500_000].decode("utf-8", "replace").lower()
    ok = any(n and n in text for n in names)
    if len(_LINKS) > 2_000:
        _LINKS.clear()
    _LINKS[url] = (now, ok)
    return ok


def _names(facts: PageFacts, materials: list[str]) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ]{5,}", facts.title)][:6]
    return [n for n in [facts.brand.lower().strip(), *words, *materials] if len(n) >= 4]


async def findings(facts: PageFacts, zone: str, html: str, *, certified: bool, date: str) -> list[AddOnFinding]:
    """
    The page's green claims, backed or not, and what contradicts them.

    :param facts: The page facts.
    :param zone: The product zone (:func:`product_zone`).
    :param html: The page's HTML, for links near the claim ("" without it).
    :param certified: A registry confirmed an environmental label for this product (the EU Ecolabel).
    :param date: The check's date.
    :return: The findings: an unbacked generic claim, a contradicting material, a badge without a scheme (each
        raises), or what backs the claims (a positive).
    """
    named, badges = schemes(zone)
    out = [
        AddOnFinding(
            addon="environment",
            area="certification",
            type="unrecognised_badge",
            effect="concern",
            text=f"The page shows an '{badge}' badge that isn't from a recognized scheme.",
            source=PAGE,
            date=date,
        )
        for badge in badges[:1]
    ]
    found = claims(zone)
    if not found:
        return out
    kinds = {c.kind for c in found}
    against = contradiction(zone, kinds)
    if against:
        claim = next((c for c in found if c.kind != "generic"), found[0])
        out.append(
            AddOnFinding(
                addon="environment",
                area="materials",
                type="material_contradicts_claim",
                effect="concern",
                text=f"The page says '{claim.text}' but lists {against}.",
                source=PAGE,
                date=date,
            )
        )
    generic = [c for c in found if c.kind == "generic"]
    if not generic:
        return out
    backing = Backing(
        materials=supporting_materials(zone, kinds) if not against else [],
        specifics=next((s for c in generic if (s := specifics(zone, c.start))), ""),
        schemes=named + (["EU Ecolabel (catalogue)"] if certified else []),
    )
    if not backing.words():
        for url in evidence_links(html, generic[0].text, facts.url):
            if await link_backs(url, _names(facts, backing.materials)):
                backing.links.append(url)
                break
    said = generic[0].text
    if backing.words():
        out.append(
            AddOnFinding(
                addon="environment",
                area="green_claim",
                type="green_claim_backed",
                effect="positive",
                text=f"The page calls the product '{said}'. Backed by: {backing.words()}.",
                source=PAGE,
                source_url=backing.links[0] if backing.links else None,
                date=date,
            )
        )
    elif not against:
        out.append(
            AddOnFinding(
                addon="environment",
                area="green_claim",
                type="generic_green_claim",
                effect="concern",
                text=f"The page calls the product '{said}' without saying why.",
                source=DIRECTIVE,
                source_url=DIRECTIVE_URL,
                date=date,
            )
        )
    return out
