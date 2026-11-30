"""
Environment: the EU Ecolabel, checked in the Commission's catalogue (ECAT, a local copy; CC BY 4.0).

Two exact matches, no lookups:

- **Barcode**: a valid GTIN on the page equal to a product barcode in the catalogue: this product has the label.
- **Licence number**: an EU Ecolabel licence number written on the page ("FR/044/014") found in the catalogue: the
  licence is valid, for its holder and product group. One the catalogue doesn't have is said as such (the catalogue
  itself says it may be incomplete, so that is a note, never a raise).
"""

import gzip
import json
import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from unfret.facts import PageFacts
from unfret.market_prices import barcode
from unfret.price_store import gtins, valid_gtin

INDEX_PATH = Path(__file__).with_name("ecolabel_index.json.gz")
SOURCE = "EU Ecolabel catalogue (ECAT)"
SOURCE_URL = "https://environmental-data.ec.europa.eu/ecolabel/product_list.html"
LICENCE_RE = re.compile(r"\b([A-Z]{2})\s?/\s?(\d{3})\s?/\s?(\d{3,5})\b")
_MENTION_RE = re.compile(
    r"\b(?:eu[\s-]?ecolabel|ecolabel\s+(?:de\s+l'?ue|europ\w*|der\s+eu|van\s+de\s+eu)|eu-?umweltzeichen)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Licence:
    """One EU Ecolabel licence."""

    number: str
    group: str
    holder: str
    country: str
    expires: str


@dataclass(frozen=True)
class Index:
    """The catalogue copy."""

    licences: dict[str, Licence]
    by_gtin: dict[str, tuple[str, str]]
    updated: str


@dataclass(frozen=True)
class Found:
    """What the page's Ecolabel facts are."""

    on: str  # "barcode", "licence", "unknown_licence" or "mention"
    licence: Licence | None
    value: str  # the barcode or licence number


def build_index(data: dict[str, Any]) -> Index:
    """
    Index a copy.

    :param data: The parsed index file.
    :return: The index.
    """
    licences = {k: Licence(k, *[str(x) for x in v[:4]]) for k, v in data.get("licences", {}).items()}
    by_gtin = {k: (str(v[0]), str(v[1])) for k, v in data.get("by_gtin", {}).items()}
    return Index(licences, by_gtin, str(data.get("updated", "")))


@cache
def index(path: Path = INDEX_PATH) -> Index:
    """
    The vendored copy, loaded once per process.

    :param path: The index file.
    :return: The index (empty when the file is missing).
    """
    if not path.exists():
        return Index({}, {}, "")
    return build_index(json.loads(gzip.decompress(path.read_bytes())))


def page_gtins(facts: PageFacts) -> list[str]:
    """
    The page's valid barcodes, as 14 digits.

    :param facts: The page facts.
    :return: The barcodes.
    """
    found = [g.zfill(14) for g in [barcode(facts)] if g]
    found += [g.zfill(14) for g in gtins(facts.json_ld)]
    found += [v.zfill(14) for k, v in facts.product_ids.items() if k.startswith("gtin") and valid_gtin(v)]
    return list(dict.fromkeys(found))


def match(facts: PageFacts, text: str, idx: Index | None = None) -> Found | None:
    """
    The page's EU Ecolabel facts: its barcode or a licence number in the catalogue, or a label it only mentions.

    :param facts: The page facts.
    :param text: The page's text (licence numbers are read near a mention of the label).
    :param idx: The index; the vendored one by default.
    :return: What was found, or ``None`` (no barcode in the catalogue and no mention of the label).
    """
    idx = idx or index()
    for gtin in page_gtins(facts):
        if hit := idx.by_gtin.get(gtin):
            return Found("barcode", idx.licences.get(hit[0]), gtin.lstrip("0"))
    mention = _MENTION_RE.search(text)
    if mention is None:
        return None
    window = text[max(0, mention.start() - 200) : mention.end() + 300]
    for m in LICENCE_RE.finditer(window):
        number = f"{m.group(1)}/{m.group(2)}/{m.group(3)}"
        if number in idx.licences:
            return Found("licence", idx.licences[number], number)
        return Found("unknown_licence", None, number)
    return Found("mention", None, "")


def expired(licence: Licence, today: date | None = None) -> bool:
    """
    Whether a licence's expiry date has passed.

    :param licence: The licence.
    :param today: Today (for tests).
    :return: ``True`` when it has.
    """
    try:
        return date.fromisoformat(licence.expires[:10]) < (today or date.today())
    except ValueError:
        return False
