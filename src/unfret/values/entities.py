"""
Human rights & ethics: the company a page names, on the US forced-labour (UFLPA) or sanctions (OFAC SDN) lists.

The main risk is a wrong match, and a wrong match is defamatory, so matching favours precision over everything:

- **Only legal names.** The candidates are names the page gives *as a company*: its Organization data's legal name,
  its business name with a legal form, and the "<name> <legal form>" phrases of its imprint and copyright lines
  ("Acme Outdoor Co., Ltd."). Every candidate ends in a legal form (Co., Ltd., LLC, GmbH, …). A brand, a shop's
  display name or a seller nickname is never matched.
- **Whole and exact.** The candidate is the whole run of name words before the legal form (never a shorter part of
  it), compared with a list name or alias after folding case, accents and punctuation and writing legal forms one way
  ("Company Limited" = "Co., Ltd."). No fuzzy matching, no partial names: "Acme Outdoors Co., Ltd." is not
  "Acme Outdoor Co., Ltd.".
- **Entities only.** People, vessels and aircraft are left out of the copy (:mod:`scripts.update_values_data`).

The finding says only what the list says, with the list's date: "<Name> is on the US UFLPA Entity List since
2024-11-25", never a judgement about the company.
"""

import gzip
import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from unfret.facts import PageFacts
from unfret.safety_gate import fold

INDEX_PATH = Path(__file__).with_name("entities_index.json.gz")
LIST_NAMES = {"uflpa": "the US UFLPA Entity List", "ofac_sdn": "the US OFAC sanctions list (SDN)"}
LIST_URLS = {
    "uflpa": "https://www.dhs.gov/uflpa-entity-list",
    "ofac_sdn": "https://sanctionssearch.ofac.treas.gov/",
}
LIST_SOURCES = {"uflpa": "UFLPA Entity List (US DHS)", "ofac_sdn": "OFAC SDN list (US Treasury)"}

# Legal forms, longest first; each folds to one canonical spelling (:data:`_CANONICAL`).
_FORMS = (
    r"Co\.?,?\s*Ltd\.?|Company\s+Limited|Co\.?,?\s*Limited|Limited|Ltd\.?|L\.?L\.?C\.?|Inc\.?|Incorporated|"
    r"Corp\.?|Corporation|GmbH|AG|B\.\s?V\.?|BV|N\.\s?V\.?|NV|S\.?A\.?S\.?|S\.\s?A\.?|SA|S\.?r\.?l\.?|S\.?p\.?A\.?|"
    r"Sp\.\s?z\s?o\.\s?o\.?|PLC|plc|JSC|LLP|OOO|Pty\.?\s+Ltd\.?|Pte\.?\s+Ltd\.?|K\.K\.|Co\.?"
)
_FORM_END_RE = re.compile(rf"(?:^|\s|,)(?:{_FORMS})\s*$", re.IGNORECASE)
_NAME_WORD = r"(?:\(?[A-Z0-9][\w&'()./\-]*|and|of|und|en|de|the|for|&)"
# The legal form in any case ("CO., LTD.", "Limited"): lists write names in capitals, pages often don't.
_PHRASE_RE = re.compile(rf"((?:{_NAME_WORD},?\s+){{1,10}})((?i:{_FORMS}))(?=$|[\s,;.)|])")
_LEAD_RE = re.compile(
    r"^(?:(?:©|\(c\)|\b(?:copyright|all|rights|reserved|by|the|and|of|for|en|de|und)\b|&|\d{4}(?:\s*[-–]\s*\d{4})?)"
    r"[\s,.:]*)+",
    re.IGNORECASE,
)
_CANONICAL = (
    (re.compile(r"\bcompany limited\b"), "co ltd"),
    (re.compile(r"\bco limited\b"), "co ltd"),
    (re.compile(r"\blimited\b"), "ltd"),
    (re.compile(r"\bcorporation\b"), "corp"),
    (re.compile(r"\bincorporated\b"), "inc"),
    (re.compile(r"\bl l c\b"), "llc"),
    (re.compile(r"\bb v\b"), "bv"),
    (re.compile(r"\bn v\b"), "nv"),
    (re.compile(r"\bs a\b"), "sa"),
    (re.compile(r"\bpty ltd\b"), "pty ltd"),
)
_FORM_WORDS = frozenset(
    [
        "co",
        "ltd",
        "llc",
        "inc",
        "corp",
        "gmbh",
        "ag",
        "bv",
        "nv",
        "sa",
        "sas",
        "srl",
        "spa",
        "sp",
        "z",
        "o",
        "plc",
        "jsc",
        "llp",
        "ooo",
        "pty",
        "pte",
        "k",
        "company",
        "limited",
    ]
)


@dataclass(frozen=True)
class Entity:
    """One listed entity."""

    list: str  # "uflpa" or "ofac_sdn"
    name: str  # as listed
    date: str  # the listing's effective date ("" when the list gives none)
    programme: str


@dataclass(frozen=True)
class Match:
    """A company the page names, found on a list."""

    entity: Entity
    page_name: str  # as the page writes it


def canonical(name: str) -> str:
    """
    A company name's comparable form: folded (:func:`unfret.safety_gate.fold`), legal forms written one way.

    :param name: E.g. ``"Acme Outdoor Company Limited"``.
    :return: E.g. ``"acme outdoor co ltd"``.
    """
    text = fold(name)
    for pattern, replacement in _CANONICAL:
        text = pattern.sub(replacement, text)
    return re.sub(r"\s+", " ", text).strip()


def _distinctive(key: str) -> bool:
    # At least two words that aren't a legal form, and nine letters in them: "AB Co., Ltd." is too short to be sure.
    words = [w for w in key.split() if w not in _FORM_WORDS]
    return len(words) >= 2 and sum(len(w) for w in words) >= 9


@dataclass(frozen=True)
class Index:
    """The listed entities by canonical name."""

    by_name: dict[str, list[Entity]]
    updated: str
    sources: dict[str, Any]


def build_index(data: dict[str, Any]) -> Index:
    """
    Index a copy of the lists.

    :param data: The parsed index file (``entities``: ``[list, names, date, programme]`` rows).
    :return: The index.
    """
    by_name: dict[str, list[Entity]] = {}
    for kind, names, when, programme in data.get("entities", []):
        if not names:
            continue
        entity = Entity(str(kind), str(names[0]), str(when), str(programme))
        for name in names:
            key = canonical(str(name))
            if _FORM_END_RE.search(str(name)) and _distinctive(key):
                by_name.setdefault(key, []).append(entity)
    return Index(by_name, str(data.get("updated", "")), dict(data.get("sources", {})))


@cache
def index(path: Path = INDEX_PATH) -> Index:
    """
    The vendored copy, loaded once per process.

    :param path: The index file.
    :return: The index (empty when the file is missing).
    """
    if not path.exists():
        return Index({}, "", {})
    return build_index(json.loads(gzip.decompress(path.read_bytes())))


_LOWER_WORD_RE = re.compile(r"(?:^|\s)[a-z]+$")


def _starts_a_name(before: str) -> bool:
    """
    Whether a phrase can start right after ``before``: the start, a symbol ("©", ":", …) or a lowercase word ("by").

    After a capitalised word, a digit or "/" the phrase is the end of a longer name ("IMPORT/EXPORT CORPORATION"),
    and a part of a name is never matched.

    :param before: The text before the phrase.
    :return: Whether it starts a name.
    """
    tail = before.rstrip()
    return not tail or tail[-1] in "©:;|,(\"'" or bool(_LOWER_WORD_RE.search(tail))


def _phrases(text: str) -> list[str]:
    found = []
    text = text[:2000]
    for m in _PHRASE_RE.finditer(text):
        if not _starts_a_name(text[: m.start()]):
            continue
        name = _LEAD_RE.sub("", m.group(1)).strip(" ,")
        if name:
            found.append(f"{name} {m.group(2)}".strip())
    return found


def page_names(facts: PageFacts) -> list[str]:
    """
    The legal names a page gives for the company behind it.

    :param facts: The page facts.
    :return: Names that end in a legal form, as the page writes them.
    """
    names: list[str] = []
    names += [
        value.strip()
        for org in facts.organization_ld
        for field in ("legalName", "name")
        if isinstance(value := org.get(field), str) and _FORM_END_RE.search(value.strip())
    ]
    business = facts.business_name.strip()
    if business:
        if _FORM_END_RE.search(business):
            names.append(business)
        elif facts.legal_form:
            names.append(f"{business} {facts.legal_form}")
    for line in [*facts.copyright_lines, *facts.legal_mentions]:
        names += _phrases(line)
    if facts.seller and _FORM_END_RE.search(facts.seller.strip()):
        names.append(facts.seller.strip())
    return list(dict.fromkeys(n[:200] for n in names))


def match(facts: PageFacts, idx: Index | None = None) -> list[Match]:
    """
    The listed entities whose exact legal name the page gives as the company behind it.

    :param facts: The page facts.
    :param idx: The index; the vendored one by default.
    :return: One match per list entry found (UFLPA first).
    """
    idx = idx or index()
    found: dict[tuple[str, str], Match] = {}
    for name in page_names(facts):
        for entity in idx.by_name.get(canonical(name), []):
            found.setdefault((entity.list, entity.name), Match(entity, name))
    return sorted(found.values(), key=lambda m: (m.entity.list != "uflpa", m.entity.name))
