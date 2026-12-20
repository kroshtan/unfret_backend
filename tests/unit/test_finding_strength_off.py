"""
``UNFRET_FINDING_STRENGTH=false``: everything as before findings had a strength (production until the retrain).

Every finding bears out its level (a brand-new web shop alone is level 4), the combining step needs no strong finding,
the level judge gets its earlier prompt (``level-judge-v3``) without strengths, its gate counts every finding, and the
card marks every finding's area.
"""

from typing import Any

import pytest

from tests.unit.test_finding_strength import NEW_SHOP, UNSURE, carded, level
from tests.unit.test_level_agrees_with_findings import checked, fake_llm
from unfret import graph, level_judge, levels
from unfret.config import settings


@pytest.fixture(autouse=True)
def strength_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "finding_strength", False)


def test_the_setting_is_on_by_default() -> None:
    from unfret.config import Settings  # noqa: PLC0415

    assert Settings.model_fields["finding_strength"].default is True


def test_a_brand_new_shop_alone_is_level_4_as_before() -> None:
    risk = levels.from_band("concerns", ["new_domain"])
    assert risk.level == 4 and risk.explanation == "Level 4 because: brand-new web shop."
    unsure = level("careful", NEW_SHOP, UNSURE)
    assert unsure.level == 4 and {b.type for b in unsure.because} == set(NEW_SHOP)
    assert levels.backed(NEW_SHOP) == NEW_SHOP and levels.unbacked(NEW_SHOP) == []


def test_a_new_shop_with_pushy_sales_is_level_4_as_before() -> None:
    risk = level("careful", [*NEW_SHOP, "pushy_copy"])
    assert risk.level == 4 and {b.type for b in risk.because} == {*NEW_SHOP, "pushy_copy"}


def test_weak_findings_combine_to_level_4_as_before() -> None:
    weak = ["word_soup", "generic_brand", "countdown"]  # levels 3, 2, 1, all weak
    risk = level("careful", weak)
    assert risk.level == 4 and risk.combined
    assert levels.combine([1, 2, 3], strong=False) == 4


@pytest.mark.parametrize(
    ("answered", "used", "combined", "level"),
    [
        (3, ["new_domain"], [], 4),  # below its own finding
        (4, ["new_domain", "no_imprint", "short_registration"], [], 4),
        (4, ["new_domain", "generic_product"], [], 4),
        (4, ["word_soup", "generic_brand", "countdown"], ["generic_brand", "countdown"], 4),
        (2, ["data_inconsistency"], [], 0),  # a note is never the reason
    ],
)
def test_supported_is_as_before(answered: int, used: list[str], combined: list[str], level: int) -> None:
    assert levels.supported(answered, used, combined=combined) == level


def test_the_judges_level_rests_on_weak_findings_as_before() -> None:
    used = ["new_domain", "no_imprint"]
    reasons = [{"type": t, "title": levels.title_of(t), "level": levels.level_of(t)} for t in used]
    risk = level_judge.to_risk(level_judge.JudgeAnswer(used=used, level=4, confidence=0.7), reasons, [])
    assert risk.level == 4 and {b.type for b in risk.because} == set(used)


def test_the_gate_counts_every_finding_as_before() -> None:
    weak = {"reasons": [{"type": "new_domain"}], "classifier": {"risk": 0.1, "confidence": 0.8}}
    assert level_judge.gate(weak, levels.NONE) == "disagrees"
    verdict, st = checked(90, confidence=0.55)
    inputs = level_judge.inputs_from_state(st, verdict)
    assert all("strength" not in r for r in inputs["reasons"])  # the judge gets no strength
    assert level_judge.gate(inputs, levels.NONE) == "disagrees"


def test_the_card_marks_a_weak_findings_area_as_before() -> None:
    out = carded(("new_domain",), {"risk_score": 0.65, "confidence": 0.3})
    assert out["risk"]["level"] == 4 and "new_domain" in [b["type"] for b in out["risk"]["because"]]
    assert {i["key"]: i["status"] for i in out["checklist"]}["who"] == "concern"


def test_the_judge_gets_the_prompt_from_before_strengths() -> None:
    assert level_judge.prompt_version() == "level-judge-v5-no-strength"
    system = level_judge.PROMPTS[level_judge.prompt_version()]
    assert system == level_judge.SYSTEM_NO_STRENGTH and "strength" not in system.lower()
    assert "kind of problem, not a degree of worry" in system
    reasons = [{"type": "new_domain", "title": "Brand-new web shop", "level": 4, "strength": "weak"}]
    message = level_judge.prompt(
        page_text="", reasons=reasons, positives=[], findings=[], classifier=None, examples=()
    )
    assert "- new_domain | 4 | Brand-new web shop | " in message and "weak" not in message
    assert "(type | level it is evidence for | title | detail)" in message


def test_the_prompt_version_follows_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    assert level_judge.prompt_version() == level_judge.PROMPT_VERSION_NO_STRENGTH
    monkeypatch.setattr(settings, "finding_strength", True)
    assert level_judge.prompt_version() == level_judge.PROMPT_VERSION == "level-judge-v5"
    assert level_judge.PROMPTS[level_judge.prompt_version()] == level_judge.SYSTEM


async def test_the_judge_is_sent_the_selected_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    answer = level_judge.JudgeAnswer(used=["new_domain"], level=3, confidence=0.5)

    class Fake:
        async def ainvoke(self, messages: list[Any]) -> dict[str, Any]:
            sent.extend(messages)
            return {"parsed": answer, "raw": None}

    monkeypatch.setattr(level_judge, "get_structured_claims_llm", lambda schema: Fake())
    verdict, st = checked(90, confidence=0.3)
    risk, _, _ = await level_judge.judge(**level_judge.inputs_from_state(st, verdict))
    assert sent[0].content == level_judge.SYSTEM_NO_STRENGTH
    assert (risk.level, [b.type for b in risk.because]) == (4, ["new_domain"])  # as before: below its finding


async def test_the_judged_level_on_a_brand_new_shop_is_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict, st = checked(90, confidence=0.55)
    fake_llm(level_judge.JudgeAnswer(used=["new_domain"], level=2, confidence=0.5), monkeypatch)
    risk = (await graph._level_judged(st, verdict))["risk"]  # type: ignore[arg-type]
    assert (risk["source"], risk["level"], risk["changed_from"]) == ("judge", 4, 0)
    assert risk["explanation"] == "Level 4 because: brand-new web shop."


async def test_production_judge_gets_the_type_list_and_one_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    # Strength off (production): the no-strength prompt, but the card's type list, its schema and one retry, as with
    # strengths (GLM-5.3 on the co-op gateway named types off the card on 13 of 30 gold-cal pages without them).
    calls: list[tuple[type, str]] = []

    class Fake:
        def __init__(self, schema: type) -> None:
            self.schema = schema

        async def ainvoke(self, messages: list[Any]) -> dict[str, Any]:
            calls.append((self.schema, messages[1].content))
            return {"parsed": level_judge.JudgeAnswer(used=["unknown_type"], level=4, confidence=0.7), "raw": None}

    monkeypatch.setattr(level_judge, "get_structured_claims_llm", Fake)
    reasons = [{"type": "seller_lookalike", "title": "Looks like another shop", "level": 4}]
    with pytest.raises(ValueError, match="names types that aren't listed"):
        await level_judge.judge(page_text="", reasons=reasons, positives=[], findings=[], classifier=None, examples=[])
    assert len(calls) == 2 and calls[0][0] is not level_judge.JudgeAnswer
    assert "The only reason types" in calls[0][1] and "Your previous answer could not be used" in calls[1][1]
