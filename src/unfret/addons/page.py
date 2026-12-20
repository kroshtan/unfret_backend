"""
Environment add-on: what the page itself states (and leaves out) about this product, as facts.

Page-stated facts about the product on sale are low-risk (the shop's own words, quoted), so they count, with the page
as the source and the check's date. Nothing is estimated: a fact the page doesn't state is no finding.

- **Green claims** and what backs them: `unfret.addons.green`.
- **Certifications** (FSC, GOTS, OEKO-TEX, GRS, RCS, Fairtrade, …) named on the page: "claimed, not verified" (their
  certifiers' databases have no open bulk copy); a note. The EU Ecolabel is checked in its catalogue instead
  (`unfret.addons.ecolabel`).
- **Materials** the page states ("95% polyester, 5% elastane", "PU leather", "solid oak"): a note, never judged.
- **Repairability**: the French repairability or durability index the page shows (an official score out of 10 the
  maker computes): under 4 is a concern (level 2), 8 or more is a positive. Spare parts for a stated number of
  years: a positive.
- **Recyclability and take-back**: "not recyclable" stated on the page is a note; a take-back program it states is a
  note ("claimed").
- **Production energy**: only an EPD (environmental product declaration) or a product carbon footprint the page cites
  with its registration or method; a note ("cited, not verified"). Nothing is estimated.
- **Shipping distance**: where the product ships from (the page's ship-from, and its delivery time) against the shop's
  market (its currency and address): from another continent is a concern (level 2), with the straight-line distance
  between the two countries ("Ships from China, delivery up to 20 days: about 8,900 km"); from stock in the shop's own
  country or the EU is a positive. Never the shopper's location.
- **Packaging claims** ("plastic-free packaging", "recyclable packaging"): a note ("claimed, not verified").

**Omission is a signal** where it matters for the product (Floris, 2026-12-19): absence *on the page* is evidence,
absence in an outside registry is not.

- ``materials_missing`` (level 1): a clothing or textile product for a European shop that states no fibre composition.
  EU law requires it on textiles (Regulation (EU) No 1007/2011), and the UK's rules do too.
- ``origin_missing`` (level 1): delivery takes 10 days or more, but the page says neither where the product ships from
  nor where it is made.
"""

import math
import re
from datetime import UTC, datetime
from urllib.parse import urlparse

from unfret.addons import AddOnFinding, Effect
from unfret.facts import PageFacts

PAGE = "The page"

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
_MADE_IN_RE = re.compile(
    r"\b(?:made|manufactured|produced|assembled)\s+in\s+[A-Z][a-z]+|\b(?:country\s+of\s+origin|origin)\s*:\s*\w+"
    r"|\bgemaakt\s+in\s+[A-Z]|\bhergestellt\s+in\s+[A-Z]|\bfabriqu[ée]e?\s+en\s+[A-Z]|\bherkunftsland\b",
    re.IGNORECASE,
)
# Any ship-from line that names a place ("Ships from Netherlands", "dispatched from our warehouse in Poland").
_ORIGIN_STATED_RE = re.compile(
    r"(?i:\b(?:ships?|shipped|dispatched|sent|verzonden|versand)\s+(?:from|vanuit|uit|aus)\s+"
    r"(?:(?:our|the|a)\s+(?:warehouse|factory|stock)\s+in\s+)?)[A-Z][a-z]{3,}"
)
_PACKAGING_RE = re.compile(
    r"\b(?:plastic[\s-]free|recyclable|recycled|compostable|biodegradable|minimal|eco[\s-]friendly|sustainable)\s+"
    r"packaging\b|\bpackaging\s+(?:is|made\s+(?:of|from))\s+(?:100\s?%\s+)?(?:recycled|recyclable|compostable|"
    r"plastic[\s-]free)|\b(?:plasticvrije|recyclebare)\s+verpakking\b|\bplastikfreie\s+verpackung\b",
    re.IGNORECASE,
)
_CLOTHING_RE = re.compile(
    r"\b(?:t-?shirts?|shirts?|blouses?|dress(?:es)?|skirts?|jackets?|coats?|jeans|trousers|pants|leggings|shorts|"
    r"sweaters?|jumpers?|cardigans?|hoodies?|sweatshirts?|pullovers?|pajamas|pyjamas|socks|underwear|bras?|briefs|"
    r"swimsuits?|bikinis?|scarf|scarves|beanies?|jurk|broek|trui|kleid|jacke|"
    r"chemise|pantalon)\b",
    re.IGNORECASE,
)
# Approximate centres of the places a ship-from names and of the shop's market (degrees), for a straight-line
# distance between two countries: an order of magnitude, never a route.
_PLACES: dict[str, tuple[float, float]] = {
    "china": (30.0, 114.0), "cn": (30.0, 114.0), "shenzhen": (22.5, 114.1), "guangzhou": (23.1, 113.3),
    "yiwu": (29.3, 120.1), "dongguan": (23.0, 113.7), "ningbo": (29.9, 121.5), "shanghai": (31.2, 121.5),
    "hangzhou": (30.3, 120.2), "hong kong": (22.3, 114.2), "hk": (22.3, 114.2), "taiwan": (23.7, 121.0),
    "vietnam": (16.0, 107.8), "thailand": (15.8, 100.9), "india": (21.0, 78.0), "indonesia": (-2.5, 118.0),
    "malaysia": (4.2, 102.0), "korea": (36.5, 127.9), "japan": (36.2, 138.2), "singapore": (1.35, 103.8),
    "bangladesh": (23.7, 90.4), "pakistan": (30.4, 69.3), "philippines": (12.9, 121.8),
    "united states": (39.8, -98.6), "usa": (39.8, -98.6), "us": (39.8, -98.6), "america": (39.8, -98.6),
    "canada": (56.0, -106.0), "mexico": (23.6, -102.5), "brazil": (-14.2, -51.9),
}  # fmt: skip
_MARKETS: dict[str, tuple[str, tuple[float, float]]] = {
    "nl": ("the Netherlands", (52.1, 5.3)), "be": ("Belgium", (50.5, 4.5)), "de": ("Germany", (51.2, 10.4)),
    "fr": ("France", (46.6, 2.2)), "es": ("Spain", (40.4, -3.7)), "it": ("Italy", (41.9, 12.6)),
    "pl": ("Poland", (52.0, 19.1)), "at": ("Austria", (47.5, 14.6)), "ie": ("Ireland", (53.4, -8.2)),
    "pt": ("Portugal", (39.4, -8.2)), "uk": ("the UK", (54.0, -2.0)), "se": ("Sweden", (62.0, 15.0)),
    "dk": ("Denmark", (56.0, 10.0)), "fi": ("Finland", (64.0, 26.0)), "ch": ("Switzerland", (46.8, 8.2)),
    "us": ("the US", (39.8, -98.6)), "ca": ("Canada", (56.0, -106.0)),
    "europe": ("Europe", (50.0, 10.0)), "americas": ("the US", (39.8, -98.6)),
}  # fmt: skip
_CURRENCY_MARKETS = {
    "GBP": "uk", "£": "uk", "USD": "us", "$": "us", "CAD": "ca", "SEK": "se", "DKK": "dk", "PLN": "pl", "CHF": "ch",
}  # fmt: skip


def today() -> str:
    """
    The check's date.

    :return: ISO date (UTC).
    """
    return datetime.now(UTC).date().isoformat()


def _quote(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:80]


def certifications(text: str) -> list[tuple[str, str]]:
    """
    The certification schemes the page names, with a license number when it shows one.

    :param text: The page's text.
    :return: ``(scheme, number)`` pairs (number ``""`` when none is shown).
    """
    found = []
    for name, mention, number in _CERTS:
        if mention.search(text):
            m = number.search(text) if number else None
            found.append((name, m.group(0) if m else ""))
    return found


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


def shipping(facts: PageFacts, delivery_days: int | None, text: str = "") -> AddOnFinding | None:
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
        far = distance_km(place, facts, market)
        how_far = f", about {far[0]:,} km in a straight line to {far[1]}" if far else ""
        return AddOnFinding(
            addon="environment",
            area="shipping",
            type="ships_from_other_continent",
            effect="concern",
            text=f"Ships from {place}{days}: sent from another continent{how_far}.",
            source=PAGE,
            date=today(),
        )
    if _EU_RE.search(place) and market == "europe":
        return AddOnFinding(
            addon="environment",
            area="shipping",
            type="ships_from_eu",
            effect="positive",
            text=f"Ships from {place} (stock in Europe).",
            source=PAGE,
            date=today(),
        )
    return None


def distance_km(place: str, facts: PageFacts, market: str) -> tuple[int, str] | None:
    """
    The straight-line distance between where a product ships from and the shop's market, rounded to 100 km.

    :param place: The ship-from, as the page writes it.
    :param facts: The page facts (``url``, ``currency``: the market's country).
    :param market: The shop's market (:func:`_market`).
    :return: ``(km, the market in words)``, or ``None`` when either end isn't known.
    """
    start = _PLACES.get(place.strip().lower())
    tld = (urlparse(facts.url).hostname or "").rsplit(".", 1)[-1].lower()
    key = tld if tld in _MARKETS else _CURRENCY_MARKETS.get(facts.currency.strip().upper(), market)
    end = _MARKETS.get(key)
    if start is None or end is None:
        return None
    (lat1, lon1), (lat2, lon2) = (math.radians(v) for v in start), (math.radians(v) for v in end[1])
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    km = 2 * 6371 * math.asin(math.sqrt(a))
    return int(round(km, -2)), end[0]


def delivery_days(evidence: list[str]) -> int | None:
    """
    The longest delivery time in the shop-policies check's findings ("Delivery can take up to 20 days.").

    :param evidence: The ``long_delivery`` findings' evidence.
    :return: Days, or ``None``.
    """
    days = [int(m.group(1)) for e in evidence for m in _DAYS_RE.finditer(e)]
    return max(days) if days else None


def findings(facts: PageFacts, text: str, *, delivery: int | None) -> list[AddOnFinding]:  # noqa: C901 - one rule each
    """
    Every page-stated Environment fact.

    :param facts: The page facts.
    :param text: The page's text (title, description, the cleaned page).
    :param delivery: The longest delivery time the page states, if any.
    :return: The findings.
    """
    date = today()
    out: list[AddOnFinding] = []
    certs = certifications(text)
    for name, number in certs[:3]:
        shown = f" (license {number})" if number else ""
        out.append(
            AddOnFinding(
                addon="environment",
                area="certification",
                type="certification_claimed",
                effect="note",
                text=f"The page names {name}{shown}: claimed, not verified (no open registry to check it in).",
                source=PAGE,
                date=date,
            )
        )
    if found := materials(text):
        out.append(
            AddOnFinding(
                addon="environment",
                area="materials",
                type="materials_stated",
                effect="note",
                text="The page states the materials: " + ", ".join(found) + ".",
                source=PAGE,
                date=date,
            )
        )
    if m := _REPAIR_RE.search(text):
        kind = "repairability" if m.group(1).lower().startswith("r") else "durability"
        score = float(m.group(2).replace(",", "."))
        if 0 <= score <= 10:
            effect: Effect = "concern" if score < 4 else "positive" if score >= 8 else "note"
            out.append(
                AddOnFinding(
                    addon="environment",
                    area="repairability",
                    type=f"french_{kind}_index",
                    effect=effect,
                    text=f"The page shows a French {kind} index of {m.group(2)}/10.",
                    source="The page (French repairability index, scored by the maker)",
                    date=date,
                )
            )
    if m := _SPARE_RE.search(text):
        years = next(g for g in m.groups() if g)
        out.append(
            AddOnFinding(
                addon="environment",
                area="repairability",
                type="spare_parts",
                effect="positive",
                text=f"The page says spare parts are available for {years} years.",
                source=PAGE,
                date=date,
            )
        )
    if m := _NOT_RECYCLABLE_RE.search(text):
        out.append(
            AddOnFinding(
                addon="environment",
                area="recyclability",
                type="not_recyclable",
                effect="note",
                text=f"The page says: '{_quote(m.group(0))}'.",
                source=PAGE,
                date=date,
            )
        )
    if _TAKE_BACK_RE.search(text):
        out.append(
            AddOnFinding(
                addon="environment",
                area="recyclability",
                type="take_back",
                effect="note",
                text="The page states a take-back program: claimed, not verified.",
                source=PAGE,
                date=date,
            )
        )
    if m := _EPD_RE.search(text):
        cited = next(g for g in m.groups() if g)
        out.append(
            AddOnFinding(
                addon="environment",
                area="production_energy",
                type="epd_cited",
                effect="note",
                text=f"The page cites {cited} for the product's footprint: cited, not verified.",
                source=PAGE,
                date=date,
            )
        )
    if (shipped := shipping(facts, delivery, text)) is not None:
        out.append(shipped)
    if m := _PACKAGING_RE.search(text):
        out.append(
            AddOnFinding(
                addon="environment",
                area="packaging",
                type="packaging_claim",
                effect="note",
                text=f"The page says '{_quote(m.group(0))}': claimed, not verified.",
                source=PAGE,
                date=date,
            )
        )
    out += omissions(facts, text, delivery=delivery, materials_stated=bool(materials(text)))
    return out


def clothing(facts: PageFacts) -> bool:
    """
    Whether the product on the page is clothing or another textile product, from its title.

    :param facts: The page facts.
    :return: ``True`` for a product page whose title names a garment.
    """
    return facts.price is not None and bool(_CLOTHING_RE.search(facts.title))


def omissions(facts: PageFacts, text: str, *, delivery: int | None, materials_stated: bool) -> list[AddOnFinding]:
    """
    What an honest seller would state and the page leaves out, where it matters for this product.

    :param facts: The page facts.
    :param text: The page's text.
    :param delivery: The longest delivery time the page states, if any.
    :param materials_stated: The page states the materials.
    :return: ``materials_missing`` and ``origin_missing`` (each a level 1 concern), when they hold.
    """
    date = today()
    out: list[AddOnFinding] = []
    if clothing(facts) and not materials_stated and _market(facts) == "europe":
        out.append(
            AddOnFinding(
                addon="environment",
                area="materials",
                type="materials_missing",
                effect="concern",
                text="The page doesn't say what this garment is made of; EU law requires the fiber composition on "
                "clothing.",
                source="The page; EU Textile Regulation (EU) No 1007/2011",
                source_url="https://eur-lex.europa.eu/eli/reg/2011/1007/oj",
                date=date,
            )
        )
    origin = facts.ships_from.strip() or _ORIGIN_STATED_RE.search(text) or _MADE_IN_RE.search(text)
    if delivery is not None and delivery >= 10 and not origin:
        out.append(
            AddOnFinding(
                addon="environment",
                area="origin",
                type="origin_missing",
                effect="concern",
                text=f"Delivery takes up to {delivery} days, but the page says neither where the product ships from "
                "nor where it is made.",
                source=PAGE,
                date=date,
            )
        )
    return out
