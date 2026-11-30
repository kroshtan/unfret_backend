"""
Environment: what the page itself states about this product, as facts.

Page-stated facts about the product on sale are low-risk (the shop's own words, quoted), so they count, with the page
as the source and the check's date. Nothing is estimated: a fact the page doesn't state is no finding.

- **Generic green claims** ("eco-friendly", "climate neutral", …) on a page that shows no certification: a claim of a
  type EU Directive 2024/825 bans (generic environmental claims, in force since 2026-09-27). Raises.
- **Certifications** (FSC, GOTS, OEKO-TEX, GRS, RCS, Fairtrade, …) named on the page: "claimed, not verified" (their
  certifiers' databases have no open bulk copy); a note. The EU Ecolabel is checked in its catalogue instead
  (:mod:`unfret.values.ecolabel`).
- **Materials** the page states ("95% polyester, 5% elastane", "PU leather", "solid oak"): a note, never judged.
- **Repairability**: the French repairability or durability index the page shows (an official score out of 10 the
  maker computes): under 4 raises, 8 or more is a positive. Spare parts for a stated number of years: a positive.
- **Recyclability and take-back**: "not recyclable" stated on the page is a note; a take-back programme it states is a
  note ("claimed").
- **Production energy**: only an EPD (environmental product declaration) or a product carbon footprint the page cites
  with its registration or method; a note ("cited, not verified"). Nothing is estimated.
- **Shipping distance**: where the product ships from (the page's ship-from, and its delivery time) against the shop's
  market (its currency and address): from another continent raises ("Ships from China, delivery up to 20 days"); from
  stock in the shop's own country or the EU is a positive. Never the shopper's location.
"""

import re
from datetime import UTC, datetime
from urllib.parse import urlparse

from unfret.facts import PageFacts
from unfret.values import Effect, ValueFinding

PAGE = "The page"
DIRECTIVE = "The page; EU Directive 2024/825 (generic environmental claims)"
DIRECTIVE_URL = "https://eur-lex.europa.eu/eli/dir/2024/825/oj"

# Generic environmental claims (Directive 2024/825, Annex I point 4a, 4c): phrases, not single words, so "Eco mode"
# on a washing machine or "durable" ("duurzaam") never count.
_GREEN_RE = re.compile(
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
# Certification schemes, with the shape of their licence or certificate numbers where they have one.
_CERTS: tuple[tuple[str, re.Pattern[str], re.Pattern[str] | None], ...] = (
    ("FSC", re.compile(r"\bFSC\b"), re.compile(r"\bFSC[®\s-]*(?:C|N)\d{6}\b")),
    ("PEFC", re.compile(r"\bPEFC\b"), re.compile(r"\bPEFC/\d{2}-\d{2}-\d{2,4}\b")),
    ("GOTS", re.compile(r"\bGOTS\b|Global Organic Textile Standard", re.IGNORECASE), re.compile(r"\bCU\s?\d{5,7}\b")),
    ("OEKO-TEX", re.compile(r"\bOEKO[\s-]?TEX\b", re.IGNORECASE), re.compile(r"\b\d{2}\.[A-Z]{2,5}\.\d{5}\b")),
    ("GRS", re.compile(r"\bGRS\b|Global Recycled Standard", re.IGNORECASE), None),
    ("RCS", re.compile(r"Recycled Claim Standard", re.IGNORECASE), None),
    ("Fairtrade", re.compile(r"\bFairtrade\b", re.IGNORECASE), re.compile(r"\bFLO\s?ID\s?\d{3,6}\b", re.IGNORECASE)),
    ("bluesign", re.compile(r"\bbluesign\b", re.IGNORECASE), None),
    ("Cradle to Cradle", re.compile(r"Cradle to Cradle", re.IGNORECASE), None),
    ("Blue Angel", re.compile(r"Blauer Engel|Blue Angel", re.IGNORECASE), None),
    ("Nordic Swan", re.compile(r"Nordic Swan|Svanen", re.IGNORECASE), None),
)
_MATERIAL_WORDS = (
    r"cotton|organic cotton|recycled polyester|polyester|elastane|spandex|lycra|nylon|polyamide|acrylic|viscose|rayon|"
    r"modal|lyocell|tencel|linen|wool|merino|cashmere|silk|leather|polyurethane|PU|PVC|polypropylene|ABS|"
    r"katoen|wol|zijde|leer|baumwolle|wolle|seide|leder|coton|laine|soie|cuir"
)
_PERCENT_RE = re.compile(rf"\b(\d{{1,3}})\s?%\s?(?:of\s+)?({_MATERIAL_WORDS})\b", re.IGNORECASE)
_NAMED_MATERIAL_RE = re.compile(
    r"\b(?:PU|faux|vegan|genuine|full[\s-]grain|bonded)\s+leather\b|\bsolid\s+(?:oak|walnut|pine|beech|teak|wood)\b|"
    r"\b(?:recycled|virgin)\s+(?:plastic|polyester|PET|aluminium|aluminum|nylon)\b|\bbamboo\b|"
    r"\b(?:stainless\s+steel|tempered\s+glass|MDF|particle\s?board)\b",
    re.IGNORECASE,
)
_REPAIR_RE = re.compile(
    r"\bindice\s+de\s+(r[ée]parabilit[ée]|durabilit[ée])\b[^0-9]{0,40}?(\d{1,2}(?:[.,]\d)?)\s*(?:/|sur)\s*10\b",
    re.IGNORECASE,
)
_SPARE_RE = re.compile(
    r"\b(?:spare\s+parts?\s+(?:are\s+)?available\s+(?:for\s+)?(\d{1,2})\s+years?|"
    r"pi[èe]ces\s+d[ée]tach[ée]es\s+(?:sont\s+)?disponibles\s+(?:pendant\s+)?(\d{1,2})\s+ans|"
    r"onderdelen\s+(?:zijn\s+)?(\d{1,2})\s+jaar\s+beschikbaar|"
    r"ersatzteile\s+(?:sind\s+)?(?:f[üu]r\s+)?(\d{1,2})\s+jahre?\s+verf[üu]gbar)",
    re.IGNORECASE,
)
_NOT_RECYCLABLE_RE = re.compile(
    r"\b(?:not\s+recyclable|non[\s-]recyclable|niet\s+recyclebaar|nicht\s+recycelbar|non\s+recyclable)\b",
    re.IGNORECASE,
)
_TAKE_BACK_RE = re.compile(
    r"\b(?:take[\s-]back\s+(?:program(?:me)?|scheme|service)|we\s+take\s+(?:it|them|your\s+old\s+\w+)\s+back|"
    r"inruilprogramma|r[üu]cknahmeprogramm|programme\s+de\s+reprise)\b",
    re.IGNORECASE,
)
_EPD_RE = re.compile(
    r"\b(?:EPD[\s-]?(?:registration\s+)?(?:no\.?|number|nr\.?)?\s*:?\s*(S-P-\d{5}|EPD-[A-Z]{2,6}-\d{4,}[\w-]*)|"
    r"(S-P-\d{5}))\b|\b(ISO\s?14067)\b",
    re.IGNORECASE,
)
# Where a product ships from, by continent (names and ISO codes a ship-from line uses).
_ASIA = (
    "china|cn|shenzhen|guangzhou|yiwu|hong kong|hk|dongguan|ningbo|shanghai|hangzhou|taiwan|vietnam|thailand|"
    "india|indonesia|malaysia|korea|japan|singapore|bangladesh|pakistan|philippines"
)
_EU = (
    "netherlands|nederland|nl|belgium|belgi[eë]|be|germany|deutschland|de|france|fr|spain|espa[ñn]a|es|italy|italia|"
    "it|poland|polska|pl|austria|at|ireland|ie|portugal|pt|czechia|czech republic|cz|denmark|dk|sweden|se|finland|fi|"
    "luxembourg|lu|greece|gr|hungary|hu|romania|ro|slovakia|sk|slovenia|si|croatia|hr|bulgaria|bg|estonia|ee|"
    "latvia|lv|lithuania|lt|eu|europe|european union"
)
_AMERICAS = "united states|usa|us|america|canada|mexico|brazil"
_ASIA_RE = re.compile(rf"\b(?:{_ASIA})\b", re.IGNORECASE)
_EU_RE = re.compile(rf"\b(?:{_EU})\b", re.IGNORECASE)
_AMERICAS_RE = re.compile(rf"\b(?:{_AMERICAS})\b", re.IGNORECASE)
_EUROPE_CURRENCIES = frozenset({"EUR", "€", "GBP", "£", "CHF", "SEK", "DKK", "NOK", "PLN", "CZK", "HUF", "RON"})
_AMERICAS_CURRENCIES = frozenset({"USD", "$", "CAD", "MXN", "BRL"})
_EU_TLDS = frozenset(_EU.replace("|", " ").split()) - {"eu", "europe"}
_SHIPS_FROM_RE = re.compile(
    r"\b(?:ships?|shipped|dispatched|sent|verzonden|versand|exp[ée]di[ée]e?s?)\s+(?:directly\s+)?"
    r"(?:from|vanuit|uit|aus|depuis)\s+(?:(?:our|the|a)\s+(?:warehouse|factory|supplier|stock)s?\s+in\s+)?"
    r"(?P<place>[A-Z][A-Za-z]+(?:\s[A-Z][a-z]+)?)"
)
_DAYS_RE = re.compile(r"(\d{1,3})\s*days?")


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _quote(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:80]


def certifications(text: str) -> list[tuple[str, str]]:
    """
    The certification schemes the page names, with a licence number when it shows one.

    :param text: The page's text.
    :return: ``(scheme, number)`` pairs (number ``""`` when none is shown).
    """
    found = []
    for name, mention, number in _CERTS:
        if mention.search(text):
            m = number.search(text) if number else None
            found.append((name, m.group(0) if m else ""))
    return found


def green_claims(text: str) -> list[str]:
    """
    The generic environmental claims on the page, as written.

    :param text: The page's text.
    :return: The claims (at most three, without repeats).
    """
    found = []
    for m in _GREEN_RE.finditer(text):
        if _NEGATED_RE.search(text[max(0, m.start() - 30) : m.start()]):
            continue
        found.append(_quote(m.group(0)))
    return list(dict.fromkeys(c.lower() for c in found))[:3]


def materials(text: str) -> list[str]:
    """
    The materials the page states, as written ("95% polyester", "PU leather").

    :param text: The page's text.
    :return: Up to five, without repeats.
    """
    found = [f"{m.group(1)}% {m.group(2).lower()}" for m in _PERCENT_RE.finditer(text) if 0 < int(m.group(1)) <= 100]
    found += [_quote(m.group(0)).lower() for m in _NAMED_MATERIAL_RE.finditer(text)]
    return list(dict.fromkeys(found))[:5]


def _market(facts: PageFacts) -> str:
    """
    The shop's market, from its currency and web address: ``europe``, ``americas``, ``asia`` or ``""``.

    :param facts: The page facts.
    :return: The market.
    """
    currency = facts.currency.strip().upper()
    if currency in _EUROPE_CURRENCIES:
        return "europe"
    if currency in _AMERICAS_CURRENCIES:
        return "americas"
    tld = (urlparse(facts.url).hostname or "").rsplit(".", 1)[-1].lower()
    if tld in _EU_TLDS or tld in {"uk", "ch", "no"}:
        return "europe"
    if tld in {"cn", "hk", "jp", "kr", "in", "sg", "tw"}:
        return "asia"
    return ""


def _continent(place: str) -> str:
    """
    The continent a ship-from names: ``asia``, ``europe``, ``americas`` or ``""`` (none, or more than one).

    :param place: The ship-from, as the page writes it.
    :return: The continent.
    """
    found = {
        c
        for c, pattern in (("asia", _ASIA_RE), ("europe", _EU_RE), ("americas", _AMERICAS_RE))
        if pattern.search(place)
    }
    return found.pop() if len(found) == 1 else ""


def stated_origin(text: str) -> str:
    """
    Where the page's text says the product ships from ("Ships from our warehouse in China"), when it names a country.

    :param text: The page's text.
    :return: The place as written, or ``""``.
    """
    for m in _SHIPS_FROM_RE.finditer(text):
        place = m.group("place").strip()
        if len(place) > 3 and (_ASIA_RE.fullmatch(place) or _EU_RE.fullmatch(place) or _AMERICAS_RE.fullmatch(place)):
            return place
    return ""


def shipping(facts: PageFacts, delivery_days: int | None, text: str = "") -> ValueFinding | None:
    """
    Where the product ships from (the page's ship-from, else what its text states), against the shop's market.

    :param facts: The page facts (``ships_from``, ``currency``, ``url``).
    :param delivery_days: The longest delivery time the page states, if any.
    :param text: The page's text, for a stated origin when the facts have no ship-from.
    :return: The finding, or ``None`` (no ship-from on the page, or no market to compare it with).
    """
    place = _quote(facts.ships_from) or stated_origin(text)
    market = _market(facts)
    if not place or not market:
        return None
    days = f", delivery up to {delivery_days} days" if delivery_days else ""
    continent = _continent(place)
    if continent and continent != market:
        return ValueFinding(
            topic="environment",
            area="shipping",
            type="ships_from_other_continent",
            effect="raises",
            text=f"Ships from {place}{days}: sent from another continent.",
            source=PAGE,
            date=_today(),
        )
    if _EU_RE.search(place) and market == "europe":
        return ValueFinding(
            topic="environment",
            area="shipping",
            type="ships_from_eu",
            effect="positive",
            text=f"Ships from {place} (stock in Europe).",
            source=PAGE,
            date=_today(),
        )
    return None


def delivery_days(evidence: list[str]) -> int | None:
    """
    The longest delivery time in the shop-policies check's findings ("Delivery can take up to 20 days.").

    :param evidence: The ``long_delivery`` findings' evidence.
    :return: Days, or ``None``.
    """
    days = [int(m.group(1)) for e in evidence for m in _DAYS_RE.finditer(e)]
    return max(days) if days else None


def findings(facts: PageFacts, text: str, *, certified: bool, delivery: int | None) -> list[ValueFinding]:  # noqa: C901
    """
    Every page-stated Environment fact.

    :param facts: The page facts.
    :param text: The page's text (title, description, the cleaned page).
    :param certified: Whether a registry confirmed an environmental label for this product (the EU Ecolabel).
    :param delivery: The longest delivery time the page states, if any.
    :return: The findings.
    """
    today = _today()
    out: list[ValueFinding] = []
    certs = certifications(text)
    claims = green_claims(text)
    if claims and not certs and not certified:
        out.append(
            ValueFinding(
                topic="environment",
                area="green_claim",
                type="generic_green_claim",
                effect="raises",
                text=f"The page uses the generic claim '{claims[0]}' without a certification shown.",
                source=DIRECTIVE,
                source_url=DIRECTIVE_URL,
                date=today,
            )
        )
    for name, number in certs[:3]:
        shown = f" (licence {number})" if number else ""
        out.append(
            ValueFinding(
                topic="environment",
                area="certification",
                type="certification_claimed",
                effect="note",
                text=f"The page names {name}{shown}: claimed, not verified (no open registry to check it in).",
                source=PAGE,
                date=today,
            )
        )
    if found := materials(text):
        out.append(
            ValueFinding(
                topic="environment",
                area="materials",
                type="materials_stated",
                effect="note",
                text="The page states the materials: " + ", ".join(found) + ".",
                source=PAGE,
                date=today,
            )
        )
    if m := _REPAIR_RE.search(text):
        kind = "repairability" if m.group(1).lower().startswith("r") else "durability"
        score = float(m.group(2).replace(",", "."))
        if 0 <= score <= 10:
            effect: Effect = "raises" if score < 4 else "positive" if score >= 8 else "note"
            out.append(
                ValueFinding(
                    topic="environment",
                    area="repairability",
                    type=f"french_{kind}_index",
                    effect=effect,
                    text=f"The page shows a French {kind} index of {m.group(2)}/10.",
                    source="The page (French repairability index, scored by the maker)",
                    date=today,
                )
            )
    if m := _SPARE_RE.search(text):
        years = next(g for g in m.groups() if g)
        out.append(
            ValueFinding(
                topic="environment",
                area="repairability",
                type="spare_parts",
                effect="positive",
                text=f"The page says spare parts are available for {years} years.",
                source=PAGE,
                date=today,
            )
        )
    if m := _NOT_RECYCLABLE_RE.search(text):
        out.append(
            ValueFinding(
                topic="environment",
                area="recyclability",
                type="not_recyclable",
                effect="note",
                text=f"The page says: '{_quote(m.group(0))}'.",
                source=PAGE,
                date=today,
            )
        )
    if _TAKE_BACK_RE.search(text):
        out.append(
            ValueFinding(
                topic="environment",
                area="recyclability",
                type="take_back",
                effect="note",
                text="The page states a take-back programme: claimed, not verified.",
                source=PAGE,
                date=today,
            )
        )
    if m := _EPD_RE.search(text):
        cited = next(g for g in m.groups() if g)
        out.append(
            ValueFinding(
                topic="environment",
                area="production_energy",
                type="epd_cited",
                effect="note",
                text=f"The page cites {cited} for the product's footprint: cited, not verified.",
                source=PAGE,
                date=today,
            )
        )
    if (shipped := shipping(facts, delivery, text)) is not None:
        out.append(shipped)
    return out
