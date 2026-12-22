"""
Optional add-ons on top of the consumer protection scan: Environment, Ethics and Data.

The consumer protection scan is the base check: its level (0–4) is what Unfret answers. A shopper (in the extension's
or app's settings) or a developer (the ``addons`` request option) can turn on any of the add-ons; the switches are
sent with a check as plain on/off flags and never stored.

**Each add-on has its own level 0–4** (:data:`FINDING_LEVELS`; the definitions are in ``docs/addons.md``), or "not
enough data" when there is too little to judge (:attr:`Collected.looked`), so a 0 always means "looked, found
nothing". **The overall level is the worst of the consumer protection level and every turned-on add-on's level**
(:func:`apply`): the label then says why ("Level 4 · Raised for Ethics"), ``risk.raised_by`` names the add-ons, and the
unadjusted consumer protection level and each add-on's level are always given underneath (``verdict.addons``).
Positives never lower anything.

**Facts only.** Every add-on finding is a fact with its source and date ("found in X on date"): a public registry,
an official list, or what the page itself states or loads. Never "scam", "fraud" or "fake", and no company character
scores. A level 4 needs a hard, sourced fact (an official list, a regulator's or a court's decision), never a news
report. Absence on the page can be evidence (materials left out of a clothing page); absence in an outside registry is
not (it is "not enough data").

**No add-on changes the consumer protection scan**: its prompts, features, findings and level are the same whatever is
turned on. Every deep check collects every add-on's facts (:func:`unfret.addons.collect.collect`, no LLM), so the
cached result is the same whoever asked; :func:`apply` uses the turned-on ones for one response only. The paid steps
run only for a request that turned their add-on on: reading the shop's privacy policy for Data
(:func:`unfret.addons.policy.findings`, cached per policy for a week), and reading what the page sells for Environment
and Ethics (:func:`unfret.addons.read.findings`, cached per page text for a week; levels 1-2 only).
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

AddOn = Literal["environment", "ethics", "data"]
Effect = Literal["concern", "positive", "note"]

ADDONS: tuple[AddOn, ...] = ("environment", "ethics", "data")

# Each concern's level on its add-on's own scale (the definitions: docs/addons.md). Positives and notes have none.
FINDING_LEVELS: dict[str, int] = {
    # Environment. 1: green talk you can't check, or what an honest seller states left out.
    "generic_green_claim": 1,
    "unrecognised_badge": 1,
    "materials_missing": 1,
    "origin_missing": 1,
    # 2: costs the planet more than the page lets on.
    "energy_label_bottom": 2,
    "eu_repairability_bottom": 2,
    "french_repairability_index": 2,
    "french_durability_index": 2,
    "material_contradicts_claim": 2,
    "ships_from_other_continent": 2,
    # 3: a registry contradicts what the page states.
    "energy_class_contradicted": 3,
    "ecolabel_expired": 3,
    # From the page read (unfret.addons.read): 1 or 2 only, never 3-4 from a language model's read.
    "single_use": 1,
    "short_lived_novelty": 1,
    "excess_packaging": 1,
    "key_facts_missing": 1,
    "live_or_perishable_shipped_far": 1,  # the model's own reading of "far": weaker than the rule's distance
    "invasive_risk": 2,
    "wildlife_product": 2,
    # Ethics, from the page read (unfret.addons.read). 1: ethical questions about what is sold.
    "animal_derived": 1,
    "animal_testing": 1,
    "child_targeted": 1,
    # 2: serious concerns the page itself shows.
    "live_animals_by_mail": 2,
    "human_rights_risk": 2,
    # 4: on an official list (exact legal name only).
    "uflpa_entity": 4,
    "ofac_sdn_entity": 4,
    # Data. 1: asks for more of your data than the purchase needs.
    "gift_signup": 1,
    "preticked_consent": 1,
    "signup_phone": 1,
    "tied_to_order": 1,
    "partner_signup": 1,
    "cookie_no_reject": 1,
    "many_ad_trackers": 1,
    "privacy_no_company": 1,
    # 2: your details go to other companies.
    "data_broker_code": 2,
    "policy_shares_data": 2,
    # 3: your details may be at risk.
    "data_grab": 3,
    "form_not_https": 3,
}


class AddOnFinding(BaseModel):
    """One sourced, dated fact for an add-on."""

    addon: AddOn = Field(description="environment, ethics or data.")
    area: str = Field(
        description="The sub-topic: energy_label, repairability, ecolabel, certification, green_claim, materials, "
        "origin, production_energy, packaging, shipping, recyclability, single_use, invasive_species, wildlife, "
        "forced_labor, sanctions, animal_welfare, human_rights, marketing_to_children, signup, consent, cookies, "
        "trackers, privacy_policy, forms."
    )
    type: str = Field(description='The finding\'s stable key, e.g. "energy_label_bottom", "uflpa_entity".')
    effect: Effect = Field(
        description="concern (counts toward the add-on's level), positive (shown, never lowers anything) or note "
        "(shown, changes nothing)."
    )
    level: int | None = Field(
        default=None, ge=1, le=4, description="A concern's level on the add-on's own scale; null otherwise."
    )
    text: str = Field(max_length=400, description='The fact in words: "The EU energy label for this model is G."')
    source: str = Field(max_length=160, description='Where it comes from: "EU energy label database (EPREL)".')
    source_url: str | None = Field(default=None, max_length=300, description="A public page with the record.")
    date: str = Field(
        default="",
        max_length=10,
        description="ISO date of the record, of the list copy it was matched in, or of "
        "the check (for what the page states).",
    )


class Collected(BaseModel):
    """Every add-on's facts for one page, as the result keeps them (nothing turned on yet)."""

    findings: list[AddOnFinding] = Field(default_factory=list)
    looked: list[AddOn] = Field(
        default_factory=list, description="The add-ons with enough data to judge (the others: not enough data)."
    )
    policy_path: str = Field(
        default="", max_length=300, description="The shop's privacy policy's path on its own site (Data reads it)."
    )
    read_text: str = Field(
        default="",
        description="The product text the page read gets (Environment and Ethics, on request; unfret.addons.read). "
        "Never sent, and left out of a stored answer (read_key finds a read already made).",
    )
    read_key: str = Field(default="", max_length=100, description="The page read's cache key: a hash, never the URL.")


class AddOnResult(BaseModel):
    """One turned-on add-on's answer: its own level, or not enough data."""

    addon: AddOn
    name: str = Field(description='The add-on in words: "Environment".')
    level: int | None = Field(
        ge=0, le=4, description="The add-on's own level (0 looked and found nothing … 4); null: not enough data."
    )
    label: str = Field(description='Its level in words ("Some environmental concerns"), or "Not enough data".')
    explanation: str = Field(description="One sentence: what the level rests on, or why there is no level.")
    because: list[str] = Field(default_factory=list, description="The finding types its level rests on.")
    findings: list[AddOnFinding] = Field(default_factory=list, description="Its facts, worst first.")


class Protection(BaseModel):
    """The consumer protection scan's own level, before any add-on: always shown underneath."""

    level: int = Field(ge=0, le=4)
    label: str


class AddOns(BaseModel):
    """The turned-on add-ons of a check: each one's level and facts, and whether one raised the overall level."""

    requested: list[AddOn] = Field(description="The add-ons turned on for this check.")
    protection: Protection = Field(description="The consumer protection level, unadjusted.")
    results: list[AddOnResult] = Field(description="One per turned-on add-on, in the order environment, ethics, data.")
    raised_by: list[AddOn] = Field(
        default_factory=list,
        description="The add-ons whose level is the overall level, when it is above the consumer protection level.",
    )
    raised_text: str = Field(
        default="",
        description='Names every add-on in raised_by: "Raised to 2 by Environment and Ethics. Environment: …. '
        'Ethics: …"; empty when not raised.',
    )


def parse_addons(raw: object) -> list[AddOn]:
    """
    The known add-ons in a request's list, in a fixed order, without repeats.

    :param raw: The request's list (unknown entries are ignored).
    :return: The add-ons.
    """
    given = {str(t) for t in raw} if isinstance(raw, list | tuple | set | frozenset) else set()
    return [t for t in ADDONS if t in given]


def leveled(finding: AddOnFinding) -> AddOnFinding:
    """
    A finding with its level from :data:`FINDING_LEVELS`: a concern without one there is a note.

    :param finding: The finding as a check wrote it.
    :return: The finding with ``level`` set (concerns) or cleared (the rest).
    """
    level = FINDING_LEVELS.get(finding.type) if finding.effect == "concern" else None
    effect: Effect = "note" if finding.effect == "concern" and level is None else finding.effect
    return finding.model_copy(update={"level": level, "effect": effect})


def _copy() -> dict[str, Any]:
    from unfret import levels  # noqa: PLC0415 - levels reads the shopper catalogue, which imports a lot

    copy: dict[str, Any] = levels.level_copy()["addons"]
    return copy


def name_of(addon: AddOn) -> str:
    """
    An add-on's name in words.

    :param addon: The add-on.
    :return: "Environment", "Ethics" or "Data".
    """
    return str(_copy()["names"][addon])


def _order(finding: AddOnFinding) -> tuple[int, int]:
    rank = {"concern": 0, "note": 1, "positive": 2}
    return rank[finding.effect], -(finding.level or 0)


def result_for(addon: AddOn, collected: Collected) -> AddOnResult:
    """
    One add-on's answer from the collected facts.

    :param addon: The add-on.
    :param collected: Every add-on's facts.
    :return: Its level (the worst of its concerns; 0 when it looked and found none) or not enough data.
    """
    copy = _copy()
    found = sorted((f for f in collected.findings if f.addon == addon), key=_order)
    concerns = [f for f in found if f.effect == "concern" and f.level]
    if concerns:
        level = max(f.level or 0 for f in concerns)
        top = [f for f in concerns if f.level == level]
        return AddOnResult(
            addon=addon,
            name=name_of(addon),
            level=level,
            label=str(copy["labels"][addon][str(level)]),
            explanation=top[0].text,
            because=list(dict.fromkeys(f.type for f in top)),
            findings=found,
        )
    if addon in collected.looked or found:
        return AddOnResult(
            addon=addon,
            name=name_of(addon),
            level=0,
            label=str(copy["labels"][addon]["0"]),
            explanation=str(copy["none_explanation"][addon]),
            findings=found,
        )
    return AddOnResult(
        addon=addon,
        name=name_of(addon),
        level=None,
        label=str(copy["not_enough_data"]),
        explanation=str(copy["not_enough_data_text"][addon]),
        findings=found,
    )


def raised_label(level: int, addons: list[AddOn]) -> str:
    """
    A raised level's own label: "Level 4 · Raised for Ethics", never the consumer protection level's usual name.

    :param level: The overall level.
    :param addons: The add-ons that set it.
    :return: The label.
    """
    copy = _copy()
    names = [name_of(a) for a in ADDONS if a in addons]
    return str(copy["raised_for"]).format(level=level, addons=str(copy["and"]).join(names))


def raised_text(level: int, raisers: list[AddOnResult]) -> str:
    """
    Why the overall level was raised, naming every add-on that set it: "Raised to 2 by Environment and Ethics. …".

    :param level: The overall level.
    :param raisers: The results of the add-ons at that level, in :data:`ADDONS` order.
    :return: The sentence, each add-on's fact after it (labelled with the add-on's name when there are several).
    """
    copy = _copy()
    names = str(copy["and"]).join(r.name for r in raisers)
    facts = [r.explanation.rstrip(".") + "." for r in raisers]
    if len(raisers) > 1:
        facts = [str(copy["raised_fact"]).format(addon=r.name, fact=f) for r, f in zip(raisers, facts, strict=True)]
    return str(copy["raised_text"]).format(level=level, addons=names, facts=" ".join(facts))


def apply(
    verdict: dict[str, Any],
    addons: list[AddOn],
    extra: list[AddOnFinding] | None = None,
    looked: list[AddOn] | None = None,
) -> dict[str, Any]:
    """
    A shopper or B2B verdict with the turned-on add-ons applied: each one's level and facts, the overall the worst.

    Without an add-on turned on, the verdict comes back without any add-on data (``addons_collected`` dropped).

    :param verdict: The verdict as a dict (``risk`` and ``addons_collected`` read; neither needs to be there).
    :param addons: The turned-on add-ons (:func:`parse_addons`).
    :param extra: Findings made for this request only (the privacy policy's, the page read's).
    :param looked: Add-ons that had enough data for this request only (the page read's).
    :return: A new verdict dict; the one given is not changed.
    """
    from unfret import levels  # noqa: PLC0415 - levels reads the shopper catalogue, which imports a lot

    out = dict(verdict)
    raw = out.pop("addons_collected", None)
    out.pop("addons", None)
    risk = out.get("risk")
    if not addons or not isinstance(risk, dict) or "level" not in risk:
        return out
    collected = Collected.model_validate(raw or {})
    collected.findings = [leveled(f) for f in [*collected.findings, *(extra or [])]]
    collected.looked = list(dict.fromkeys([*collected.looked, *(looked or [])]))
    results = [result_for(a, collected) for a in addons]
    before = int(risk["level"])
    copy = levels.level_copy()
    protection = Protection(level=before, label=str(risk.get("label") or copy["labels"][levels.KEYS[before]]))
    overall = max([before, *(r.level for r in results if r.level is not None)])
    shown = AddOns(requested=list(addons), protection=protection, results=results)
    if overall > before:
        raisers = sorted((r for r in results if r.level == overall), key=lambda r: ADDONS.index(r.addon))
        shown.raised_by = [r.addon for r in raisers]
        shown.raised_text = raised_text(overall, raisers)
        explanation = "" if before == levels.NONE else str(risk.get("explanation") or "")
        out["risk"] = {
            **risk,
            "level": overall,
            "key": levels.KEYS[overall],
            "label": raised_label(overall, shown.raised_by),
            "explanation": (explanation + " " + shown.raised_text).strip(),
            "raised_by": shown.raised_by,
        }
    out["addons"] = shown.model_dump()
    return out


def without_addons(verdict: dict[str, Any]) -> dict[str, Any]:
    """
    A verdict as shown with add-ons, back without them: what a "Wrong result?" report keeps.

    A report keeps the verdict its reporter was shown; the turned-on add-ons must not be kept with it. Their results
    go, and a level they raised goes back to the consumer protection level.

    :param verdict: The verdict as shown.
    :return: A new verdict dict without ``addons`` and without their raise.
    """
    from unfret import levels  # noqa: PLC0415 - levels reads the shopper catalogue, which imports a lot

    out = {k: v for k, v in verdict.items() if k not in {"addons", "addons_collected"}}
    risk = out.get("risk")
    shown = verdict.get("addons")
    if not isinstance(risk, dict):
        return out
    out["risk"] = {k: v for k, v in risk.items() if k != "raised_by"}
    if not isinstance(shown, dict) or not shown.get("raised_by"):
        return out
    protection = shown.get("protection") or {}
    stored = protection.get("level")
    before = int(stored) if isinstance(stored, int) else int(risk.get("level") or 0)
    key = levels.KEYS.get(before, "none")
    explanation = str(risk.get("explanation") or "").replace(str(shown.get("raised_text") or ""), "").strip()
    out["risk"] = {
        **out["risk"],
        "level": before,
        "key": key,
        "label": str(protection.get("label") or levels.level_copy()["labels"][key]),
        "explanation": explanation or str(levels.level_copy()["none_explanation"]),
    }
    return out


async def for_request(verdict: dict[str, Any], addons: list[AddOn], page_url: str) -> dict[str, Any]:
    """
    :func:`apply` with what only a request that turned an add-on on may cost.

    The privacy policy read for Data (:mod:`unfret.addons.policy`), and the page read for Environment and Ethics
    (:mod:`unfret.addons.read`): one language model call each, cached.

    :param verdict: The verdict as the result keeps it (with ``addons_collected``).
    :param addons: The turned-on add-ons.
    :param page_url: The checked page's address (the policy is on the same site).
    :return: The verdict for this response.
    """
    extra: list[AddOnFinding] = []
    looked: list[AddOn] = []
    raw = verdict.get("addons_collected")
    if "data" in addons and isinstance(raw, dict) and raw.get("policy_path"):
        from unfret.addons import policy  # noqa: PLC0415 - it imports the LLM client

        extra = await policy.findings(page_url, str(raw["policy_path"]))
    if {"environment", "ethics"} & set(addons) and isinstance(raw, dict):
        from unfret.addons import read  # noqa: PLC0415 - it imports the LLM client

        found, looked = await read.findings(raw, addons)
        extra += found
    return apply(verdict, addons, extra, looked)
