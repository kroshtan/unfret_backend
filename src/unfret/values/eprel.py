"""
Environment: the EU energy label of the model, from the EU's product database (EPREL).

Only by **registration number**, read off the page: the link of the energy label's QR code
(``eprel.ec.europa.eu/qr/123456``), a link to the model's EPREL page, or "EPREL 123456" written next to the label.
That is the model's own registry ID, so the match is exact; there is no search by brand or model name.

EPREL has no bulk copy without an API key, so this is the one lookup per check (one HTTP GET of the public product
record the label's QR code opens, cached per process; only the registration number is sent). Records of suppliers
EPREL hasn't verified are not used. Terms: the Commission's reuse policy (Decision 2011/833/EU, reuse with the source
acknowledged); the source and the record's date are always shown.
"""

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog

from unfret.config import settings
from unfret.facts import PageFacts

logger = structlog.get_logger("unfret")

API_URL = "https://eprel.ec.europa.eu/api/product/{id}"
PUBLIC_URL = "https://eprel.ec.europa.eu/qr/{id}"
SOURCE = "EU energy label database (EPREL)"
_LINK_RE = re.compile(
    r"eprel\.ec\.europa\.eu/(?:qr|screen/product/[a-z0-9]+|api/products?/[a-z0-9]+)/(\d{4,8})\b", re.IGNORECASE
)
_TEXT_RE = re.compile(r"\bEPREL\b[^0-9\n]{0,40}?(\d{5,8})\b", re.IGNORECASE)
_HEADERS = {"User-Agent": "Unfret energy label check (+https://unfret.net)", "Accept": "application/json"}
# Tests stub the network with a transport.
transport: httpx.AsyncBaseTransport | None = None


@dataclass(frozen=True)
class Label:
    """The energy label facts of one EPREL record."""

    id: str
    energy_class: str  # "A" … "G", or "A+++" … on the older scales
    scale: tuple[str, ...]  # best first
    repairability: str  # "A" … "E" (phones and tablets), or ""
    supplier: str
    model: str
    group: str
    published: str  # ISO date


# Registration number → (when it was fetched, the record or None for "nothing usable"), per process.
_CACHE: dict[str, tuple[float, Label | None]] = {}
_CACHE_TTL_S = 7 * 24 * 3600
_CACHE_MAX = 5000


def registration_numbers(facts: PageFacts, texts: Sequence[str] = ()) -> list[str]:
    """
    The EPREL registration numbers a page shows: its label links first, then "EPREL 123456" in its text.

    :param facts: The page facts (its outbound links).
    :param texts: The page's HTML and text.
    :return: The numbers, without repeats (at most three).
    """
    found = [m.group(1) for ref in facts.external_refs if (m := _LINK_RE.search(ref))]
    for text in texts:
        found += [m.group(1) for m in _LINK_RE.finditer(text[:500_000])]
    for text in texts:
        found += [m.group(1) for m in _TEXT_RE.finditer(text[:500_000])]
    return list(dict.fromkeys(n.lstrip("0") for n in found if n.lstrip("0")))[:3]


def _class(code: str) -> str:
    return code.replace("P", "+") if code and code[0] in "ABCDEFG" else ""


def _scale(code: str) -> tuple[str, ...]:
    # "A_G" → A … G; "APPP_D" → A+++ … D
    best, _, worst = code.partition("_")
    letters = "ABCDEFG"
    if not best or not worst or best[0] not in letters or worst not in letters:
        return ()
    plus = [f"A{'+' * n}" for n in range(best.count("P"), 0, -1)]
    return (*plus, *letters[: letters.index(worst) + 1])


def parse(record: dict[str, Any]) -> Label | None:
    """
    The label facts of an EPREL product record.

    :param record: The record (``GET /api/product/{id}``).
    :return: The label, or ``None`` (no energy class, not published, or a supplier EPREL hasn't verified).
    """
    energy = _class(str(record.get("energyClass") or ""))
    if not energy or record.get("status") not in {None, "PUBLISHED"}:
        return None
    if record.get("orgVerificationStatus") not in {None, "VERIFIED"}:
        return None
    scale = _scale(str(record.get("energyClassRange") or "A_G")) or tuple("ABCDEFG")
    repair = next(
        (str(v) for k, v in record.items() if "repairab" in k.lower() and isinstance(v, str) and v[:1] in "ABCDE"),
        "",
    )
    stamp = record.get("publishedOnDateTS") or record.get("firstPublicationDateTS")
    published = ""
    if isinstance(stamp, int | float) and stamp > 0:
        seconds = stamp / 1000 if stamp > 10**11 else stamp
        published = datetime.fromtimestamp(seconds, UTC).date().isoformat()
    return Label(
        id=str(record.get("eprelRegistrationNumber") or ""),
        energy_class=energy,
        scale=scale,
        repairability=repair[:1],
        supplier=str(record.get("supplierOrTrademark") or "")[:80],
        model=str(record.get("modelIdentifier") or "")[:80],
        group=str(record.get("productGroup") or "")[:60],
        published=published,
    )


async def lookup(registration: str) -> Label | None:
    """
    The label of one registration number: from the per-process cache, else one GET.

    :param registration: The EPREL registration number.
    :return: The label, or ``None`` (not found, not usable, or the lookup failed or is off).
    """
    if not settings.values_eprel_lookup or not registration.isdigit():
        return None
    now = time.monotonic()
    if (hit := _CACHE.get(registration)) is not None and now - hit[0] < _CACHE_TTL_S:
        return hit[1]
    try:
        async with httpx.AsyncClient(
            headers=_HEADERS, timeout=settings.values_eprel_timeout_s, transport=transport
        ) as client:
            response = await client.get(API_URL.format(id=registration))
    except httpx.HTTPError as exc:
        logger.info("eprel_lookup_failed", error=type(exc).__name__)
        return None
    label: Label | None = None
    if response.status_code == 200:
        try:
            label = parse(response.json())
        except ValueError:
            label = None
    elif response.status_code >= 500:
        return None  # not cached: try again next time
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    _CACHE[registration] = (now, label)
    return label


def position(grade: str, scale: tuple[str, ...]) -> str:
    """
    Where a grade sits on its scale: ``top`` (the best two), ``bottom`` (the worst two) or ``middle``.

    :param grade: The grade.
    :param scale: The scale, best first.
    :return: The position.
    """
    if grade not in scale:
        return "middle"
    i = scale.index(grade)
    if i >= len(scale) - 2:
        return "bottom"
    return "top" if i <= 1 else "middle"
