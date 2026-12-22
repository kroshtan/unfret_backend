"""
Strong and weak findings: weak signals that honest new shops and sellers have too can't set a severe level alone.

Made-up pages, by the findings that fire on them. On dev, shops from a list of "problematic shops" (they deliver, but
with issues: about level 2) got level 4 because their most serious finding was "Brand-new web shop".
"""

from typing import Any

import pytest

from unfret import card, level_judge, levels
from unfret.facts import PageFacts
from unfret.graph import SKILLS

# A brand-new shop: young domain, registered for one year, no company details.
NEW_SHOP = ["new_domain", "short_registration", "no_imprint", "missing_trust_info"]
UNSURE = {"risk": 0.65, "confidence": 0.3}  # "Think twice", the scorer unsure (the judge's "unsure" range)
SURE = {"risk": 0.9, "confidence": 0.7}  # the scorer sure the page is bad


def level(band: str, reasons: list[str], scorer: dict[str, float] = UNSURE) -> levels.Risk:
    """The band's translation for a page with these findings."""
    return levels.from_band(band, reasons, sure=levels.scorer_sure(scorer["risk"], scorer["confidence"]))


def test_every_finding_has_a_strength() -> None:
    for t, entry in levels.FINDING_LEVELS.items():
        assert (entry.strength is None) == (entry.level is None), t
    counts = {lv: dict.fromkeys(("strong", "weak"), 0) for lv in levels.LEVELS}
    for entry in levels.FINDING_LEVELS.values():
        if entry.level is not None and entry.strength is not None:
            counts[entry.level][entry.strength] += 1
    assert all(c["strong"] and c["weak"] for c in counts.values())  # each level has both
    assert {t for t in levels.NOTES if levels.strength_of(t) != "weak"} == set()  # notes are never strong
    strong = {"safety_gate_alert", "invalid_vat", "seller_lookalike", "hidden_ai_text", "brand_photo_reused"}
    strong |= {"domain_repurposed", "founded_contradicted", "linked_new_shops"}
    assert {t for t in strong if levels.strength_of(t) != "strong"} == set()
    weak = {"new_domain", "short_registration", "missing_trust_info", "no_imprint", "p2p_no_ratings"}
    weak |= {"p2p_new_account", "p2p_slow_responses", "new_on_platform", "few_platform_reviews"}
    weak |= {"service_little_known", "new_site"}
    assert {t for t in weak if levels.strength_of(t) != "weak"} == set()


def test_a_new_shop_with_only_weak_signals_and_pushy_sales_is_level_1() -> None:
    risk = level("careful", [*NEW_SHOP, "pushy_copy"])
    assert risk.level == 1
    assert [b.type for b in risk.because] == ["pushy_copy"]  # the weak signals are not its reasons
    assert risk.explanation == "Level 1 because: pushy sales talk."


def test_a_new_shop_with_a_safety_gate_alert_is_level_4() -> None:
    risk = level("careful", [*NEW_SHOP, "safety_gate_alert"])
    assert risk.level == 4
    assert {b.type for b in risk.because} == {*NEW_SHOP, "safety_gate_alert"}  # the strong finding backs them
    # On a "Looks fine" page too: the scorer gives Safety Gate no weight.
    assert level("reliable", ["new_domain", "safety_gate_alert"], {"risk": 0.1, "confidence": 0.8}).level == 4


def test_a_new_shop_the_scorer_is_sure_about_is_level_4() -> None:
    risk = level("careful", NEW_SHOP, SURE)
    assert risk.level == 4 and {b.type for b in risk.because} == set(NEW_SHOP)
    assert risk.explanation.startswith("Level 4 because: brand-new web shop")


def test_the_scorer_is_sure_only_above_the_judges_own_cut() -> None:
    assert levels.scorer_sure(0.9, 0.7)
    assert not levels.scorer_sure(0.9, 0.3)  # unsure: the judge decides
    assert not levels.scorer_sure(0.1, 0.8)  # sure the page is fine
    assert not levels.scorer_sure(None, None)  # no scorer (ads, tradespeople)


def test_a_problematic_shop_is_about_level_2() -> None:
    # A new domain, a generic product, urgency: it delivers, but not what the page makes of it.
    risk = level("careful", ["new_domain", "generic_product", "countdown", "pushy_copy"])
    assert risk.level == 2
    assert [b.type for b in risk.because] == ["generic_product", "countdown", "pushy_copy"]
    assert "brand-new" not in risk.explanation


def test_impossible_specs_are_still_level_3() -> None:
    assert level("careful", ["claim_contradicted"]).level == 3
    assert level("careful", ["new_domain", "claim_contradicted", "word_soup"]).level == 3


@pytest.mark.parametrize("band", ["concerns", "careful"])
def test_a_new_account_without_ratings_is_not_level_4(band: str) -> None:
    ad = ["p2p_new_account", "p2p_no_ratings", "p2p_slow_responses"]
    no_scorer = {"risk": None, "confidence": None}  # peer-to-peer ads have no scorer
    assert level(band, ad, no_scorer).level < 4  # type: ignore[arg-type]
    # A photo seen in other ads is strong: then the account's age counts too.
    assert level(band, [*ad, "p2p_photo_in_other_ads"], no_scorer).level == 4  # type: ignore[arg-type]


def test_weak_findings_together_never_combine_to_level_4() -> None:
    weak = ["word_soup", "generic_brand", "countdown"]  # levels 3, 2, 1, all weak
    assert level("careful", weak, SURE).level == 3 and level("careful", weak, SURE).combined is None
    strong = ["claim_contradicted", "generic_brand", "countdown"]  # a strong level 3 backs the weak 2 and 1
    combined = level("careful", strong)
    assert combined.level == 4 and combined.combined


# ── The card agrees: no "!" for a weak finding the level doesn't rest on ───────────────────────────────────────

CLEAN = {
    "eu_registry.vat_valid": 1.0,
    "eu_registry.imprint": 1.0,
    "domain_age.known": 1.0,
    "domain_age.under_6_months": 1.0,
    "domain_age.age_years": 0.05,
    "domain_age.term_years": 1.0,
}


def carded(reasons: tuple[str, ...], assessment: dict[str, Any]) -> dict[str, Any]:
    from unfret.shopper import catalogue  # noqa: PLC0415

    copy = catalogue()
    verdict = {
        "band": "careful",
        "label": copy["labels"]["careful"],
        "headline": "…",
        "reasons": [
            {"type": k, "title": copy["reasons"][k]["title"], "detail": "…", "severity": "high"} for k in reasons
        ],
        "positives": [],
    }
    st: Any = {"features": CLEAN, "findings": [], "facts": PageFacts(), "page_type": "storefront", "url": ""}
    return card.complete(verdict, st | {"assessment": assessment}, available=SKILLS, applicable=SKILLS)


def test_the_card_marks_only_what_the_level_counts() -> None:
    out = carded(("new_domain",), {"risk_score": 0.65, "confidence": 0.3})
    assert "new_domain" in [r["type"] for r in out["reasons"]]  # still told
    assert "new_domain" not in [b["type"] for b in out["risk"]["because"]]
    assert {i["key"]: i["status"] for i in out["checklist"]}["who"] == "checked"
    sure = carded(("new_domain",), {"risk_score": 0.9, "confidence": 0.7})
    assert sure["risk"]["level"] == 4 and {i["key"]: i["status"] for i in sure["checklist"]}["who"] == "concern"


# ── The level judge ────────────────────────────────────────────────────────────────────────────────────────────


def test_the_judge_is_told_each_findings_strength() -> None:
    reasons = [
        {"type": "new_domain", "title": "Brand-new web shop", "level": 4},
        {"type": "invalid_vat", "title": "Invalid VAT number", "level": 4, "strength": "strong"},
    ]
    message = level_judge.prompt(
        page_text="", reasons=reasons, positives=[], findings=[], classifier=None, examples=()
    )
    assert "- new_domain | 4 | weak | Brand-new web shop" in message
    assert "- invalid_vat | 4 | strong | Invalid VAT number" in message
    assert "weak findings alone never establish a level" in level_judge.SYSTEM
    assert level_judge.PROMPT_VERSION == "level-judge-v6"


@pytest.mark.parametrize("system", list(level_judge.PROMPTS.values()))
def test_the_judge_is_told_a_one_year_registration_alone_sets_no_level(system: str) -> None:
    # A code forge on an 8-month-old domain registered for a year got level 4 on that alone (the scorer was sure):
    # most domains, honest ones included, are registered a year at a time. Both prompts say so, strength on or off.
    assert level_judge.REGISTRATION in system
    assert "short_registration" in level_judge.REGISTRATION
    assert "also when the classifier's risk is high" in level_judge.REGISTRATION


def test_a_level_only_weak_findings_back_is_no_answer_not_no_concern() -> None:
    # Weak findings alone bear out no level, and that never becomes "no concern": the band's level stands.
    used = ["new_domain", "no_imprint"]
    reasons = [{"type": t, "title": levels.title_of(t), "level": levels.level_of(t)} for t in used]
    answer = level_judge.JudgeAnswer(used=used, level=4, confidence=0.7)
    with pytest.raises(level_judge.UnsupportedLevelError):
        level_judge.to_risk(answer, reasons, [], sure=False)


@pytest.mark.parametrize(
    ("used", "sure", "level"),
    [
        (["new_domain", "no_imprint"], True, 4),  # the scorer is sure
        (["new_domain", "seller_lookalike"], False, 4),  # a strong finding backs it
        (["new_domain", "generic_product"], False, 2),  # only up to the strong finding's level
    ],
)
def test_the_judge_cant_pick_a_level_only_weak_findings_back(used: list[str], sure: bool, level: int) -> None:
    reasons = [{"type": t, "title": levels.title_of(t), "level": levels.level_of(t)} for t in used]
    answer = level_judge.JudgeAnswer(used=used, level=4, confidence=0.7)
    risk = level_judge.to_risk(answer, reasons, [], sure=sure)
    assert risk.level == level
    because = {b.type for b in risk.because}
    assert ("new_domain" in because) == (level == 4)  # a weak finding nothing backs is not a reason


def test_the_gate_counts_only_findings_that_bear_out_their_level() -> None:
    sure_fine = {"risk": 0.1, "confidence": 0.8}
    weak = {"reasons": [{"type": "new_domain"}], "classifier": sure_fine}
    assert level_judge.gate(weak, levels.NONE) is None
    strong = {"reasons": [{"type": "new_domain"}, {"type": "safety_gate_alert"}], "classifier": sure_fine}
    assert level_judge.gate(strong, levels.NONE) == "disagrees"


# ── The judge's finding vocabulary ─────────────────────────────────────────────────────────────────────────────

VOCAB_REASONS = [
    {"type": "seller_lookalike", "title": "Looks like another shop", "level": 4, "strength": "strong"},
    {"type": "new_domain", "title": "Brand-new web shop", "level": 4, "strength": "weak"},
]


class Scripted:
    """A judge model that gives the scripted answers in turn and keeps the messages it was sent."""

    def __init__(self, *answers: level_judge.JudgeAnswer | None) -> None:
        self.answers = list(answers)
        self.messages: list[str] = []
        self.schemas: list[type] = []

    def __call__(self, schema: type) -> Scripted:
        self.schemas.append(schema)
        return self

    async def ainvoke(self, messages: list[Any]) -> dict[str, Any]:
        self.messages.append(messages[1].content)
        answer = self.answers.pop(0)
        return {"parsed": answer, "raw": None, "parsing_error": None if answer else "not in the enum"}


async def _judge(model: Scripted, monkeypatch: pytest.MonkeyPatch) -> levels.Risk:
    monkeypatch.setattr(level_judge, "get_structured_claims_llm", model)
    risk, _, _ = await level_judge.judge(
        page_text="", reasons=VOCAB_REASONS, positives=["protected_payment"], findings=[], classifier=None, examples=[]
    )
    return risk


def test_the_judge_is_given_the_cards_types_and_the_schema_holds_them() -> None:
    message = level_judge.prompt(
        page_text="", reasons=VOCAB_REASONS, positives=["protected_payment"], findings=[], classifier=None, examples=()
    )
    assert (
        "The only reason types you may name in used and combined, written exactly so: seller_lookalike, new_domain"
        in (message)
    )
    schema = level_judge.answer_schema(level_judge.vocabulary(VOCAB_REASONS))
    items = schema.model_json_schema()["properties"]["used"]["items"]
    assert items["enum"] == ["seller_lookalike", "new_domain"]
    assert level_judge.answer_schema([]) is level_judge.JudgeAnswer


async def test_an_answer_naming_unlisted_types_is_asked_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Scripted(
        level_judge.JudgeAnswer(used=["no_company_details"], level=4, confidence=0.8),
        level_judge.JudgeAnswer(used=["seller_lookalike"], level=4, confidence=0.8),
    )
    risk = await _judge(model, monkeypatch)
    assert risk.level == 4 and [b.type for b in risk.because] == ["seller_lookalike"]
    assert len(model.messages) == 2 and "no_company_details" in model.messages[1]
    assert "written exactly so: seller_lookalike, new_domain" in model.messages[1].split("previous answer")[1]


async def test_an_unparsable_answer_is_asked_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Scripted(None, level_judge.JudgeAnswer(used=["seller_lookalike"], level=4, confidence=0.8))
    assert (await _judge(model, monkeypatch)).level == 4


async def test_a_second_unlisted_answer_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = level_judge.JudgeAnswer(used=["implausible_price"], level=4, confidence=0.8)
    model = Scripted(bad, bad)
    with pytest.raises(level_judge.UnlistedTypesError):
        await _judge(model, monkeypatch)
    assert len(model.messages) == 2  # one retry, no more


async def test_a_level_with_nothing_in_used_is_asked_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Scripted(
        level_judge.JudgeAnswer(used=[], level=3, confidence=0.6),
        level_judge.JudgeAnswer(used=[], level=0, confidence=0.6),
    )
    assert (await _judge(model, monkeypatch)).level == 0 and len(model.messages) == 2
