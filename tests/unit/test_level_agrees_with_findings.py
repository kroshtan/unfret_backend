"""
The risk level agrees with the findings it names, on a made-up shop built like the fake shops that contradicted it.

The pattern: a brand-new web shop that copies a company's details and sells a known brand's product. The scorer calls
it "Looks fine" or "Worth a look"; the one finding is "Brand-new web shop" (evidence for level 4). Before, the card
said "May not work as described" (level 3) because of it, or level 2 or 3 with no finding at all, because

- the band translation capped "Worth a look" at level 3 below the level-4 finding it named, and
- the level judge's ``used`` was optional, so the model left it out and answered a bare number between the scorer's
  "fine" and the finding's level 4.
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
    verdict, _ = checked(score, confidence=0.6)
    risk = verdict["risk"]
    assert verdict["band"] == band
    assert risk["level"] == 4 and risk["because"][0]["type"] == "new_domain"  # was level 3 ("may not work")
    assert risk["explanation"].startswith("Level 4 because: brand-new web shop")
    assert agrees(risk)


def fake_llm(answer: level_judge.JudgeAnswer, monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        async def ainvoke(self, messages: list[Any]) -> dict[str, Any]:
            return {"parsed": answer, "raw": None}

    monkeypatch.setattr(level_judge, "get_structured_claims_llm", lambda schema: Fake())


async def test_a_bare_level_without_findings_keeps_the_findings_level(monkeypatch: pytest.MonkeyPatch) -> None:
    # What the model answered on such shops: a level and a confidence, nothing in "used".
    verdict, st = checked(90, confidence=0.55)
    inputs = level_judge.inputs_from_state(st, verdict)
    assert level_judge.gate(inputs, levels.NONE) == "disagrees"
    fake_llm(level_judge.JudgeAnswer(used=[], level=3, confidence=0.6), monkeypatch)
    risk = (await graph._level_judged(st, verdict))["risk"]  # type: ignore[arg-type]
    assert risk == verdict["risk"] and risk["level"] == 4 and agrees(risk)


@pytest.mark.parametrize("answered", [2, 3])
async def test_a_level_below_the_finding_it_keeps_is_the_findings(
    monkeypatch: pytest.MonkeyPatch, answered: int
) -> None:
    verdict, st = checked(90, confidence=0.55)
    fake_llm(level_judge.JudgeAnswer(used=["new_domain"], level=answered, confidence=0.5), monkeypatch)
    risk = (await graph._level_judged(st, verdict))["risk"]  # type: ignore[arg-type]
    assert (risk["source"], risk["level"], risk["changed_from"]) == ("judge", 4, 0)
    assert risk["explanation"] == "Level 4 because: brand-new web shop." and agrees(risk)


async def test_the_judge_may_still_find_no_concern(monkeypatch: pytest.MonkeyPatch) -> None:
    # Leaving the finding out is the judge's call (a new shop it believes is real): then there is nothing to name.
    verdict, st = checked(90, confidence=0.55)
    fake_llm(level_judge.JudgeAnswer(used=[], level=0, confidence=0.6), monkeypatch)
    risk = (await graph._level_judged(st, verdict))["risk"]  # type: ignore[arg-type]
    assert (risk["level"], risk["because"], risk["judged"]) == (0, [], "disagrees") and agrees(risk)


def test_the_judge_names_its_findings_before_the_level() -> None:
    schema = level_judge.JudgeAnswer.model_json_schema()
    assert "used" in schema["required"]  # optional, the model left it out
    order = list(schema["properties"])
    assert order.index("used") < order.index("level")
    assert "kind of problem, not a degree of worry" in level_judge.SYSTEM


@pytest.mark.parametrize(
    ("answered", "used", "combined", "modifier", "level"),
    [
        (3, ["new_domain"], [], None, 4),  # below its own finding
        (4, ["timer_resets"], [], None, 1),  # above it, with nothing to lift it
        (4, ["claim_contradicted", "generic_brand", "timer_resets"], ["generic_brand", "timer_resets"], None, 4),
        (2, ["claim_contradicted"], [], "lowered", 2),  # recourse lowers one step
        (1, ["claim_contradicted"], [], "lowered", 2),  # never more
        (4, ["generic_brand"], [], "raised", 3),  # payment you can't get back raises one step
        (3, ["safety_gate_alert"], [], "lowered", 4),  # recourse never lowers level 4
        (2, ["data_inconsistency"], [], None, 0),  # a note is never the reason
    ],
)
def test_the_level_is_what_its_findings_support(
    answered: int, used: list[str], combined: list[str], modifier: levels.Direction | None, level: int
) -> None:
    assert levels.supported(answered, used, combined=combined, modifier=modifier) == level
