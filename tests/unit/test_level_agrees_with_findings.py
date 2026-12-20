"""
The risk level agrees with the findings it names, on a made-up shop built like the fake shops that contradicted it.

The pattern: a brand-new web shop that copies a company's details and sells a known brand's product. The scorer calls
it "Looks fine" or "Worth a look"; the one finding is "Brand-new web shop" (evidence for level 4). Before, the card
said "May not work as described" (level 3) because of it, or level 2 or 3 with no finding at all, because

- the band translation capped "Worth a look" at level 3 below the level-4 finding it named, and
- the level judge's ``used`` was optional, so the model left it out and answered a bare number between the scorer's
  "fine" and the finding's level 4.

Since findings have a strength (``levels.backed``), "Brand-new web shop" is a weak finding: alone it bears out no
level, so such a shop is no longer level 4 either, unless a strong finding or a scorer sure the page is bad backs it.
"""

from typing import Any

import pytest

from unfret import card, graph, level_judge, levels, shopper
from unfret.facts import parse_page
from unfret.graph import SKILLS

URL = "https://brand-new-shop.example/products/camera"
PAGE = (
    "<html><head><title>Compact camera</title></head><body><h1>Compact camera, 100 MP</h1>"
    "<p>EUR 2,283 (was EUR 3,679). Example Trading GmbH, Musterstrasse 1, 10115 Berlin.</p></body></html>"
)
# Nine days old, registered for one year, a valid VAT number and an imprint (copied, but the checks can't tell).
NEW_SHOP = {
    "domain_age.known": 1.0,
    "domain_age.under_6_months": 1.0,
    "domain_age.age_years": 0.025,
    "domain_age.term_years": 1.0,
    "eu_registry.vat_valid": 1.0,
    "eu_registry.imprint": 1.0,
}


def checked(score: int, confidence: float) -> tuple[dict[str, Any], dict[str, Any]]:
    """The card for the new shop at the scorer's ``score``, and the analysis state the level judge reads."""
    facts, text = parse_page(PAGE, URL)
    v = shopper.build(
        score, features=NEW_SHOP, findings=[], facts=facts, page_type="storefront", confidence=confidence
    )
    st: dict[str, Any] = {
        "features": NEW_SHOP,
        "findings": [],
        "facts": facts,
        "page_type": "storefront",
        "url": URL,
        "cleaned_content": text,
        "assessment": {"risk_score": 1 - score / 100, "confidence": confidence},
    }
    return card.complete(v.model_dump(), st, available=SKILLS, applicable=SKILLS), st  # type: ignore[arg-type]


def agrees(risk: dict[str, Any]) -> bool:
    """Whether the level is the one the findings it names support (:func:`unfret.levels.supported`)."""
    because = [str(b["type"]) for b in risk["because"]]
    direction = (risk.get("modifier") or {}).get("direction")
    if risk["level"] == levels.NONE:
        return not because
    lifted = risk["level"] - (1 if risk.get("combined") else 0) - (1 if direction == "raised" else 0)
    worst = max((lv for t in because if (lv := levels.level_of(t)) is not None and t not in levels.NOTES), default=0)
    return worst >= 1 and (worst == risk["level"] or lifted <= worst <= risk["level"] + 1)


@pytest.mark.parametrize(("score", "band"), [(90, "reliable"), (66, "concerns")])
def test_a_brand_new_shop_is_never_level_3_because_it_is_brand_new(score: int, band: str) -> None:
    # Nor level 4 because it is brand new: a weak finding (levels.backed) the level doesn't rest on.
    verdict, _ = checked(score, confidence=0.6)
    risk = verdict["risk"]
    assert verdict["band"] == band
    assert risk["level"] in {0, 1} and risk["because"] == []  # was level 3 ("may not work"), then level 4
    assert "brand-new" not in risk["explanation"]
    assert agrees(risk) or (risk["level"] == 1 and not risk["because"])  # level 1: the scorer's small signs


def fake_llm(answer: level_judge.JudgeAnswer, monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        async def ainvoke(self, messages: list[Any]) -> dict[str, Any]:
            return {"parsed": answer, "raw": None}

    monkeypatch.setattr(level_judge, "get_structured_claims_llm", lambda schema: Fake())


def test_a_brand_new_shop_alone_is_no_disagreement_for_the_judge() -> None:
    verdict, st = checked(90, confidence=0.55)
    inputs = level_judge.inputs_from_state(st, verdict)
    assert next(r for r in inputs["reasons"] if r["type"] == "new_domain")["strength"] == "weak"
    assert level_judge.gate(inputs, levels.NONE) is None  # the judge could only leave it out


async def test_a_bare_level_without_findings_keeps_the_bands_level(monkeypatch: pytest.MonkeyPatch) -> None:
    # What the model answered on such shops: a level and a confidence, nothing in "used".
    verdict, st = checked(90, confidence=0.3)
    inputs = level_judge.inputs_from_state(st, verdict)
    assert level_judge.gate(inputs, levels.NONE) == "unsure"
    fake_llm(level_judge.JudgeAnswer(used=[], level=3, confidence=0.6), monkeypatch)
    risk = (await graph._level_judged(st, verdict))["risk"]  # type: ignore[arg-type]
    assert risk == verdict["risk"] and agrees(risk)


@pytest.mark.parametrize("answered", [2, 3, 4])
async def test_weak_findings_alone_are_no_level(monkeypatch: pytest.MonkeyPatch, answered: int) -> None:
    # The judge keeps the brand-new shop as its reason, at any level: a weak finding alone bears out none of them,
    # so its answer is no answer and the band's level stands (never "no concern" because the judge's level fell).
    verdict, st = checked(90, confidence=0.3)
    fake_llm(level_judge.JudgeAnswer(used=["new_domain"], level=answered, confidence=0.5), monkeypatch)
    risk = (await graph._level_judged(st, verdict))["risk"]  # type: ignore[arg-type]
    assert risk == verdict["risk"] and risk["source"] == "band" and agrees(risk)


async def test_a_sure_scorer_backs_the_weak_finding(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict, st = checked(20, confidence=0.7)  # the scorer is sure the page is bad
    assert verdict["risk"]["level"] == 4
    fake_llm(level_judge.JudgeAnswer(used=["new_domain"], level=3, confidence=0.5), monkeypatch)
    inputs = level_judge.inputs_from_state(st, verdict)
    risk, _, _ = await level_judge.judge(**inputs)
    assert (risk.level, [b.type for b in risk.because]) == (4, ["new_domain"])
    assert risk.explanation == "Level 4 because: brand-new web shop."


async def test_the_judge_may_still_find_no_concern(monkeypatch: pytest.MonkeyPatch) -> None:
    # Leaving the finding out is the judge's call (a new shop it believes is real): then there is nothing to name.
    verdict, st = checked(90, confidence=0.3)
    fake_llm(level_judge.JudgeAnswer(used=[], level=0, confidence=0.6), monkeypatch)
    risk = (await graph._level_judged(st, verdict))["risk"]  # type: ignore[arg-type]
    assert (risk["level"], risk["because"], risk["judged"]) == (0, [], "unsure") and agrees(risk)


def test_the_judge_names_its_findings_before_the_level() -> None:
    schema = level_judge.JudgeAnswer.model_json_schema()
    assert "used" in schema["required"]  # optional, the model left it out
    order = list(schema["properties"])
    assert order.index("used") < order.index("level")
    assert "kind of problem, not a degree of worry" in level_judge.SYSTEM


@pytest.mark.parametrize(
    ("answered", "used", "combined", "modifier", "level"),
    [
        (3, ["safety_gate_alert"], [], None, 4),  # below its own finding
        (3, ["new_domain"], [], None, 0),  # a weak finding alone bears out no level
        (4, ["new_domain", "no_imprint", "short_registration"], [], None, 0),  # nor do several
        (2, ["new_domain", "invalid_vat"], [], None, 4),  # next to a strong level-4 finding it does
        (4, ["new_domain", "generic_product"], [], None, 2),  # a strong finding below it doesn't back it
        (4, ["timer_resets"], [], None, 1),  # above it, with nothing to lift it
        (4, ["claim_contradicted", "generic_brand", "timer_resets"], ["generic_brand", "timer_resets"], None, 4),
        (2, ["claim_contradicted"], [], "lowered", 3),  # payment protection never lowers a level
        (1, ["claim_contradicted"], [], "lowered", 3),
        (4, ["generic_product"], [], "raised", 3),  # payment you can't get back raises one step
        (3, ["safety_gate_alert"], [], "lowered", 4),  # nor level 4
        (4, ["safety_gate_alert"], [], "raised", 4),  # level 4 stays 4
        (2, ["data_inconsistency"], [], None, 0),  # a note is never the reason
    ],
)
def test_the_level_is_what_its_findings_support(
    answered: int, used: list[str], combined: list[str], modifier: levels.Direction | None, level: int
) -> None:
    assert levels.supported(answered, used, combined=combined, modifier=modifier) == level


def test_a_sure_scorer_backs_weak_findings_in_supported() -> None:
    assert levels.supported(4, ["new_domain"], sure=True) == 4
    # Weak findings never combine to level 4, sure scorer or not: combining needs a strong finding.
    weak = ["word_soup", "generic_brand", "countdown"]
    assert levels.supported(4, weak, combined=weak[1:], sure=True) == 3
    strong = ["claim_contradicted", "generic_brand", "countdown"]
    assert levels.supported(4, strong, combined=strong[1:]) == 4  # the strong level 3 backs the weak 2 and 1
