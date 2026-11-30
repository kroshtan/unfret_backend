"""
Collect every values topic's findings for a deep check (:mod:`unfret.values`).

Local copies first (the EU Ecolabel catalogue, the UFLPA and OFAC lists) and the page's own statements; the one lookup
is the EU energy label of a registration number the page shows (:mod:`unfret.values.eprel`). Any failure means no
finding, never a failed check.
"""

import asyncio
from collections.abc import Mapping
from typing import Any

import structlog

from unfret.facts import PageFacts
from unfret.values import ValueFinding, Values, ecolabel, effect_for, entities, eprel, green, page

logger = structlog.get_logger("unfret")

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


async def _energy(facts: PageFacts, raw: str, text: str) -> list[ValueFinding]:
    out: list[ValueFinding] = []
    for number in eprel.registration_numbers(facts, (raw, text)):
        label = await eprel.lookup(number)
        if label is None:
            continue
        scale = f"{label.scale[0]}–{label.scale[-1]}" if label.scale else ""
        where = eprel.position(label.energy_class, label.scale)
        what = " ".join(p for p in (label.supplier, label.model) if p)
        out.append(
            ValueFinding(
                topic="environment",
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
        if label.repairability:
            grades = tuple("ABCDE")
            spot = eprel.position(label.repairability, grades)
            out.append(
                ValueFinding(
                    topic="environment",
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


def _ecolabel(facts: PageFacts, text: str) -> list[ValueFinding]:
    idx = ecolabel.index()
    found = ecolabel.match(facts, text, idx)
    if found is None:
        return []
    when = idx.updated[:10]
    licence = found.licence
    if found.on in {"barcode", "licence"} and licence is not None:
        if ecolabel.expired(licence):
            return [
                ValueFinding(
                    topic="environment",
                    area="ecolabel",
                    type="ecolabel_expired",
                    effect="note",
                    text=f"EU Ecolabel licence {licence.number} expired on {licence.expires}.",
                    source=ecolabel.SOURCE,
                    source_url=ecolabel.SOURCE_URL,
                    date=when,
                )
            ]
        what = "This product (barcode {v}) has" if found.on == "barcode" else "The page's licence {v} is"
        return [
            ValueFinding(
                topic="environment",
                area="ecolabel",
                type="ecolabel_verified",
                effect="positive",
                text=what.format(v=found.value)
                + f" in the EU Ecolabel catalogue: licence {licence.number}, {licence.group}, valid until "
                f"{licence.expires}.",
                source=ecolabel.SOURCE,
                source_url=ecolabel.SOURCE_URL,
                date=when,
            )
        ]
    if found.on == "unknown_licence":
        return [
            ValueFinding(
                topic="environment",
                area="ecolabel",
                type="ecolabel_licence_not_found",
                effect="note",
                text=f"The page shows EU Ecolabel licence {found.value}, which the EU Ecolabel catalogue of {when} "
                "doesn't list.",
                source=ecolabel.SOURCE,
                source_url=ecolabel.SOURCE_URL,
                date=when,
            )
        ]
    return [
        ValueFinding(
            topic="environment",
            area="certification",
            type="ecolabel_claimed",
            effect="note",
            text="The page mentions the EU Ecolabel without a licence number or a barcode in its catalogue: claimed, "
            "not verified.",
            source=ecolabel.SOURCE,
            source_url=ecolabel.SOURCE_URL,
            date=when,
        )
    ]


def _entities(facts: PageFacts) -> list[ValueFinding]:
    idx = entities.index()
    out = []
    for m in entities.match(facts, idx)[:2]:
        kind = m.entity.list
        since = f" since {m.entity.date}" if m.entity.date else f" (list of {idx.updated[:10]})"
        out.append(
            ValueFinding(
                topic="human_rights",
                area="forced_labour" if kind == "uflpa" else "sanctions",
                type=f"{kind}_entity",
                effect="raises",
                text=f"{m.entity.name} is on {entities.LIST_NAMES[kind]}{since}; the page names it as the company "
                f"behind the offer ('{m.page_name[:80]}').",
                source=entities.LIST_SOURCES[kind],
                source_url=entities.LIST_URLS[kind],
                date=m.entity.date or idx.updated[:10],
            )
        )
    return out


async def collect(state: Mapping[str, Any]) -> Values:
    """
    Every topic's findings for one page, as the result keeps them (``topics`` empty: nothing applied yet).

    :param state: The analysis state (``facts``, ``cleaned_content``, ``page_content``, ``findings``).
    :return: The findings.
    """
    facts = state.get("facts")
    if not isinstance(facts, PageFacts):
        return Values()
    text = page_text(facts, str(state.get("cleaned_content") or ""))
    raw = str(state.get("page_content") or "")
    found: list[ValueFinding] = []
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
        found += await asyncio.to_thread(_entities, facts)
    except Exception:  # a values check never fails the check it rides on
        logger.warning("values_collect_failed", exc_info=True)
    counts = {t: sum(1 for f in found if f.topic == t) for t in ("environment", "human_rights")}
    logger.info("values_collected", **counts)
    return Values(findings=found)
