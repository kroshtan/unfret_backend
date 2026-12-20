"""
Collect every add-on's facts for a deep check (:mod:`unfret.addons`).

Local copies first (the EU Ecolabel catalogue, the UFLPA and OFAC lists, the California Data Broker Registry) and the
page's own statements and code; the one lookup is the EU energy label of a registration number the page shows
(:mod:`unfret.addons.eprel`), and a link next to a green claim (:mod:`unfret.addons.green`). No LLM call: the privacy
policy is read only for a request that turns Data on (:func:`unfret.addons.for_request`). Any failure means no
finding, never a failed check. The product text is kept for the page read (:mod:`unfret.addons.read`), which runs
only for a request that turns Environment or Ethics on.
"""

import asyncio
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import structlog

from unfret.addons import (
    AddOn,
    AddOnFinding,
    Collected,
    Effect,
    data,
    ecolabel,
    entities,
    eprel,
    green,
    page,
    policy,
    read,
)
from unfret.config import settings
from unfret.facts import PageFacts

logger = structlog.get_logger("unfret")

# "Energy class A", "Energieeffizienzklasse B", "classe énergétique C": the class the page itself states.
_STATED_CLASS_RE = re.compile(
    r"(?:energy[\s-]+(?:efficiency\s+)?(?:class|label|rating)|energie(?:effizienz)?klasse|energielabel|"
    r"classe\s+(?:[ée]nerg[ée]tique|d'efficacit[ée]\s+[ée]nerg[ée]tique))\s*:?\s*([A-G]\+{0,3})(?![\w+])",
    re.IGNORECASE,
)


def effect_for(position: str) -> Effect:
    """
    A graded fact's effect from where its grade sits on its scale (:func:`unfret.addons.eprel.position`).

    :param position: ``bottom`` (the worst two grades), ``top`` (the best two) or ``middle``.
    :return: concern, positive or note.
    """
    return "concern" if position == "bottom" else "positive" if position == "top" else "note"


def stated_class(text: str) -> str:
    """
    The energy class the page's own text states, if any.

    :param text: The page's text.
    :return: The class ("A", "A++", …), or "".
    """
    m = _STATED_CLASS_RE.search(text[:200_000])
    return m.group(1).upper() if m else ""


_TEXT_CHARS = 200_000


def page_text(facts: PageFacts, cleaned: str) -> str:
    """
    The text the page states about its product: title, structured description and the cleaned page, without reviews.

    Shoppers' reviews are their words, not the shop's: a reviewer calling a product "eco-friendly" is no claim of it.

    :param facts: The page facts.
    :param cleaned: The page's cleaned text.
    :return: The text.
    """
    product = facts.json_ld[0] if facts.json_ld else {}
    description = product.get("description") if isinstance(product.get("description"), str) else ""
    text = "\n".join([facts.title, str(description or ""), cleaned[:_TEXT_CHARS]])
    for review in facts.reviews:
        for part in (review.body, review.title):
            if len(part) >= 20:
                text = text.replace(part, " ")
    return text


async def _energy(facts: PageFacts, raw: str, text: str) -> list[AddOnFinding]:
    out: list[AddOnFinding] = []
    for number in eprel.registration_numbers(facts, (raw, text)):
        label = await eprel.lookup(number)
        if label is None:
            continue
        scale = f"{label.scale[0]}–{label.scale[-1]}" if label.scale else ""
        where = eprel.position(label.energy_class, label.scale)
        what = " ".join(p for p in (label.supplier, label.model) if p)
        out.append(
            AddOnFinding(
                addon="environment",
                area="energy_label",
                type=f"energy_label_{where}",
                effect=effect_for(where),
                text=f"The EU energy label for this model ({what}) is {label.energy_class}"
                + (f" on a scale of {scale}" if scale else "")
                + ".",
                source=eprel.SOURCE,
                source_url=eprel.PUBLIC_URL.format(id=number),
                date=label.published,
            )
        )
        said = stated_class(text)
        grades = label.scale
        if said in grades and label.energy_class in grades and grades.index(said) < grades.index(label.energy_class):
            out.append(
                AddOnFinding(
                    addon="environment",
                    area="energy_label",
                    type="energy_class_contradicted",
                    effect="concern",
                    text=f"The page states energy class {said}, but the model's record in the EU energy label "
                    f"database says {label.energy_class}.",
                    source=eprel.SOURCE,
                    source_url=eprel.PUBLIC_URL.format(id=number),
                    date=label.published,
                )
            )
        if label.repairability:
            grades = tuple("ABCDE")
            spot = eprel.position(label.repairability, grades)
            out.append(
                AddOnFinding(
                    addon="environment",
                    area="repairability",
                    type=f"eu_repairability_{spot}",
                    effect=effect_for(spot),
                    text=f"The EU repairability class for this model is {label.repairability} on a scale of A–E.",
                    source=eprel.SOURCE,
                    source_url=eprel.PUBLIC_URL.format(id=number),
                    date=label.published,
                )
            )
        break  # one label: the page's own model
    return out


def _ecolabel(facts: PageFacts, text: str) -> list[AddOnFinding]:
    idx = ecolabel.index()
    found = ecolabel.match(facts, text, idx)
    if found is None:
        return []
    when = idx.updated[:10]
    licence = found.licence
    if found.on in {"barcode", "licence"} and licence is not None:
        if ecolabel.expired(licence):
            return [
                AddOnFinding(
                    addon="environment",
                    area="ecolabel",
                    type="ecolabel_expired",
                    effect="concern",
                    text=f"The page shows EU Ecolabel license {licence.number}, which expired on {licence.expires}.",
                    source=ecolabel.SOURCE,
                    source_url=ecolabel.SOURCE_URL,
                    date=when,
                )
            ]
        what = "This product (barcode {v}) has" if found.on == "barcode" else "The page's license {v} is"
        return [
            AddOnFinding(
                addon="environment",
                area="ecolabel",
                type="ecolabel_verified",
                effect="positive",
                text=what.format(v=found.value)
                + f" in the EU Ecolabel catalogue: license {licence.number}, {licence.group}, valid until "
                f"{licence.expires}.",
                source=ecolabel.SOURCE,
                source_url=ecolabel.SOURCE_URL,
                date=when,
            )
        ]
    if found.on == "unknown_licence":
        return [
            AddOnFinding(
                addon="environment",
                area="ecolabel",
                type="ecolabel_licence_not_found",
                effect="note",
                text=f"The page shows EU Ecolabel license {found.value}, which the EU Ecolabel catalogue of {when} "
                "doesn't list.",
                source=ecolabel.SOURCE,
                source_url=ecolabel.SOURCE_URL,
                date=when,
            )
        ]
    return [
        AddOnFinding(
            addon="environment",
            area="certification",
            type="ecolabel_claimed",
            effect="note",
            text="The page mentions the EU Ecolabel without a license number or a barcode in its catalogue: claimed, "
            "not verified.",
            source=ecolabel.SOURCE,
            source_url=ecolabel.SOURCE_URL,
            date=when,
        )
    ]


def _entities(facts: PageFacts) -> list[AddOnFinding]:
    idx = entities.index()
    out = []
    for m in entities.match(facts, idx)[:2]:
        kind = m.entity.list
        since = f" since {m.entity.date}" if m.entity.date else f" (list of {idx.updated[:10]})"
        out.append(
            AddOnFinding(
                addon="ethics",
                area="forced_labor" if kind == "uflpa" else "sanctions",
                type=f"{kind}_entity",
                effect="concern",
                text=f"{m.entity.name} is on {entities.LIST_NAMES[kind]}{since}; the page names it as the company "
                f"behind the offer ('{m.page_name[:80]}').",
                source=entities.LIST_SOURCES[kind],
                source_url=entities.LIST_URLS[kind],
                date=m.entity.date or idx.updated[:10],
            )
        )
    return out


def _policy_path(facts: PageFacts, url: str) -> str:
    """
    The shop's privacy policy's path on its own site, for the Data add-on to read on request.

    :param facts: The page facts (``policy_links``).
    :param url: The checked page's address.
    :return: The path ("/privacy-policy"), or "" when the page links none on its own site.
    """
    if "privacy" not in facts.policy_links:
        return ""
    found = policy.policy_url(facts.policy_links, url)
    if not found:
        return ""
    path = urlsplit(found).path or ""
    return path if path.startswith("/") and len(path) <= 300 else ""


async def collect(state: Mapping[str, Any]) -> Collected:
    """
    Every add-on's facts for one page, as the result keeps them (nothing turned on yet).

    :param state: The analysis state (``facts``, ``cleaned_content``, ``page_content``, ``findings``,
        ``checkout_content``, ``url``).
    :return: The facts, the add-ons with enough data to judge, and the privacy policy's path.
    """
    facts = state.get("facts")
    if not isinstance(facts, PageFacts):
        return Collected()
    text = page_text(facts, str(state.get("cleaned_content") or ""))
    raw = str(state.get("page_content") or "")
    found: list[AddOnFinding] = []
    looked: list[AddOn] = []
    try:
        eco = await asyncio.to_thread(_ecolabel, facts, text)
        found += eco
        found += await _energy(facts, raw, text)
        slow = [
            f.evidence
            for f in state.get("findings") or []
            if getattr(f, "type", None) == "long_delivery" and isinstance(getattr(f, "evidence", None), str)
        ]
        certified = any(f.type == "ecolabel_verified" for f in eco)
        found += page.findings(facts, text, delivery=page.delivery_days(slow))
        zone = green.product_zone(facts, str(state.get("cleaned_content") or ""))
        html = raw if "<a " in raw[:500_000] else ""
        found += await green.findings(facts, zone, html, certified=certified, date=page.today())
        if any(f.addon == "environment" for f in found):
            looked.append("environment")
        found += await asyncio.to_thread(_entities, facts)
        if entities.page_names(facts):
            looked.append("ethics")
        found += await data.findings(facts, str(state.get("checkout_content") or ""))
        if data.looked(facts):
            looked.append("data")
    except Exception:  # an add-on never fails the check it rides on
        logger.warning("addons_collect_failed", exc_info=True)
    counts = {a: sum(1 for f in found if f.addon == a) for a in ("environment", "ethics", "data")}
    logger.info("addons_collected", **counts)
    path = _policy_path(facts, str(state.get("url") or facts.url))
    product = green.product_zone(facts, str(state.get("cleaned_content") or ""))
    read_text = " ".join(product.split())[: settings.addons_page_read_chars]
    if len(read_text) < read.MIN_TEXT_CHARS:
        read_text = ""
    return Collected(
        findings=found,
        looked=looked,
        policy_path=path,
        read_text=read_text,
        read_key=read.key(read_text) if read_text else "",
    )
