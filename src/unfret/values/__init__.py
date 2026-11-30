"""
Optional values checks: Environment and Human rights & ethics, on top of the consumer-protection check.

A deep check always covers consumer protection (the product, the money, the data). A shopper (in the extension's or
app's settings) or a developer (an API option) can also tick one or both **values topics**; the ticks are stored only
on the device and sent with a check as plain on/off flags, never stored with anything.

**Facts only.** A values finding is a dated fact with its source: a public registry (the EU energy label database,
the EU Ecolabel catalogue, the US forced-labour and sanctions lists) or what this page itself states about this
product (its materials, where it ships from, a repairability index). No data means no finding: most products have
none, and that neither raises nor lowers anything. Brand-level facts need an exact match (a registry ID, a barcode,
an exact legal name); when unsure, there is no finding. The texts never say "unethical", "scam" or "fraud".

**Effect on the level** (:func:`apply`): applied per request, after the scorer and the level judge, like the
protection modifier. A ticked topic with a finding that ``raises`` moves the overall level up by one step at most,
and never above :data:`MAX_LEVEL` (2): values never make level 3 or 4. Positive facts are shown but never lower the
consumer-protection level. Topics that aren't ticked change nothing and aren't shown.

Every deep check collects the findings of every topic (:func:`unfret.values.collect.collect`), so the cached result
is the same whoever asked; :func:`apply` keeps the ticked topics' findings for the response.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

Topic = Literal["environment", "human_rights"]
Effect = Literal["raises", "positive", "note"]

TOPICS: tuple[Topic, ...] = ("environment", "human_rights")
TOPIC_NAMES: dict[Topic, str] = {"environment": "Environment", "human_rights": "Human rights & ethics"}
# Values never set a level above this one (2: "May cost more than it's worth"), and move it one step at most.
MAX_LEVEL = 2
RAISED_TEXT = "Raised to {level} because {topic} is on: {fact}"
NOTHING_FOUND = "{topic}: no public data found for this product."


class ValueFinding(BaseModel):
    """One sourced, dated fact for a values topic."""

    topic: Topic = Field(description="environment or human_rights.")
    area: str = Field(
        description="The sub-topic: energy_label, repairability, ecolabel, certification, green_claim, materials, "
        "production_energy, shipping, recyclability, forced_labour, sanctions."
    )
    type: str = Field(description='The finding\'s stable key, e.g. "energy_label_low", "uflpa_entity".')
    effect: Effect = Field(
        description="raises (may raise the level one step, never above 2, when the topic is on), positive (shown, "
        "never lowers the level) or note (shown, changes nothing)."
    )
    text: str = Field(max_length=300, description='The fact in words: "The EU energy label for this model is G."')
    source: str = Field(max_length=120, description='Where it comes from: "EU energy label database (EPREL)".')
    source_url: str | None = Field(default=None, max_length=300, description="A public page with the record.")
    date: str = Field(
        default="", max_length=10, description="ISO date of the record (or of the list copy it was matched in)."
    )


class ValuesRaise(BaseModel):
    """A ticked topic raised the level."""

    topic: Topic
    type: str = Field(description="The finding behind it.")
    from_level: int = Field(ge=0, le=4)
    to_level: int = Field(ge=0, le=MAX_LEVEL)
    text: str = Field(description='"Raised to 2 because Environment is on: The EU energy label for this model is G."')


class Values(BaseModel):
    """The values topics of a check: what was ticked, what was found, and whether it moved the level."""

    topics: list[Topic] = Field(
        default_factory=list, description="The topics the caller ticked; empty in a stored result (nothing applied)."
    )
    findings: list[ValueFinding] = Field(
        default_factory=list, description="The ticked topics' findings (a stored result keeps every topic's)."
    )
    not_found: list[str] = Field(
        default_factory=list, description='Per ticked topic without a finding: "Environment: no public data found …".'
    )
    raised: ValuesRaise | None = Field(default=None, description="Set when a ticked topic raised the level.")


def effect_for(position: str) -> Effect:
    """
    A graded fact's effect from where its grade sits on its scale (:func:`unfret.values.eprel.position`).

    :param position: ``bottom`` (the worst two grades), ``top`` (the best two) or ``middle``.
    :return: raises, positive or note.
    """
    return "raises" if position == "bottom" else "positive" if position == "top" else "note"


def parse_topics(raw: object) -> list[Topic]:
    """
    The known topics in a request's list, in a fixed order, without repeats.

    :param raw: The request's list (unknown entries are ignored).
    :return: The topics.
    """
    given = {str(t) for t in raw} if isinstance(raw, list | tuple | set | frozenset) else set()
    return [t for t in TOPICS if t in given]


def _raising(findings: list[ValueFinding], topics: list[Topic]) -> ValueFinding | None:
    order = {"raises": 0, "note": 1, "positive": 2}
    found = sorted((f for f in findings if f.topic in topics), key=lambda f: (order[f.effect], TOPICS.index(f.topic)))
    return found[0] if found and found[0].effect == "raises" else None


def apply(verdict: dict[str, Any], topics: list[Topic]) -> dict[str, Any]:
    """
    A shopper or B2B verdict with the ticked values topics applied: their findings shown, the level raised at most.

    The level moves up one step when a ticked topic has a finding that ``raises``, never above :data:`MAX_LEVEL`,
    and never down. Nothing changes without a tick or without such a finding. The verdict's ``values`` (every topic's
    findings, as collected) is replaced by the ticked topics' only, or dropped when nothing is ticked.

    :param verdict: The verdict as a dict (``risk`` and ``values`` read; neither needs to be there).
    :param topics: The ticked topics (:func:`parse_topics`).
    :return: A new verdict dict; the one given is not changed.
    """
    out = dict(verdict)
    collected = Values.model_validate(out.get("values") or {})
    if not topics:
        out.pop("values", None)
        return out
    shown = [f for f in collected.findings if f.topic in topics]
    values = Values(
        topics=list(topics),
        findings=shown,
        not_found=[NOTHING_FOUND.format(topic=TOPIC_NAMES[t]) for t in topics if not any(f.topic == t for f in shown)],
    )
    risk = out.get("risk")
    reason = _raising(shown, topics)
    raised_by = [t for t in topics if any(f.topic == t and f.effect == "raises" for f in shown)]
    if reason is not None and isinstance(risk, dict) and "level" in risk:
        before = int(risk["level"])
        after = min(before + 1, MAX_LEVEL)
        if after > before:
            from unfret import levels  # noqa: PLC0415 - levels reads the shopper catalogue, which imports a lot

            text = RAISED_TEXT.format(level=after, topic=TOPIC_NAMES[reason.topic], fact=reason.text)
            values.raised = ValuesRaise(
                topic=reason.topic, type=reason.type, from_level=before, to_level=after, text=text
            )
            key = levels.KEYS[after]
            explanation = str(risk.get("explanation") or "")
            if before == levels.NONE:
                explanation = ""  # "No concerns found." no longer holds once a topic raised it
            out["risk"] = {
                **risk,
                "level": after,
                "key": key,
                "label": raised_label(after, raised_by),
                "explanation": (explanation + " " + text).strip(),
                "raised_by": raised_by,
            }
    out["values"] = values.model_dump()
    return out


def raised_label(level: int, topics: list[Topic]) -> str:
    """
    A raised level's own label: "Level 2 · Raised for Environment", never the level's usual name.

    :param level: The raised level.
    :param topics: The ticked topics with a finding that raises.
    :return: The label.
    """
    from unfret import levels  # noqa: PLC0415 - levels reads the shopper catalogue, which imports a lot

    copy = levels.level_copy()
    names = [str(copy["raised_for_topics"][t]) for t in TOPICS if t in topics]
    return str(copy["raised_for"]).format(level=level, topics=str(copy["raised_for_and"]).join(names))


def without_topics(verdict: dict[str, Any]) -> dict[str, Any]:
    """
    A verdict as shown with values topics, back without them: what a "Wrong result?" report keeps.

    A report keeps the verdict its reporter was shown; the ticked topics must not be kept with it (nor with its
    contributor key). Their findings go, and a level they raised goes back to the consumer-protection level.

    :param verdict: The verdict as shown.
    :return: A new verdict dict without ``values`` and without their raise.
    """
    out = {k: v for k, v in verdict.items() if k != "values"}
    if isinstance(out.get("risk"), dict):
        out["risk"] = {k: v for k, v in out["risk"].items() if k != "raised_by"}
    raised = (verdict.get("values") or {}).get("raised") if isinstance(verdict.get("values"), dict) else None
    risk = out.get("risk")
    if not isinstance(raised, dict) or not isinstance(risk, dict):
        return out
    from unfret import levels  # noqa: PLC0415 - levels reads the shopper catalogue, which imports a lot

    stored = raised.get("from_level")
    before = int(stored) if isinstance(stored, int) else int(risk.get("level") or 0)
    key = levels.KEYS.get(before, "none")
    explanation = str(risk.get("explanation") or "").replace(str(raised.get("text") or ""), "").strip()
    out["risk"] = {
        **risk,
        "level": before,
        "key": key,
        "label": levels.level_copy()["labels"][key],
        "explanation": explanation or str(levels.level_copy()["none_explanation"]),
    }
    return out
