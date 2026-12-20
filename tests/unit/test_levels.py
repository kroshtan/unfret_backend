import json

from unfret import levels
from unfret.shopper import catalogue


def test_every_card_reason_has_an_entry_in_the_level_table() -> None:
    assert set(catalogue()["reasons"]) == set(levels.FINDING_LEVELS)
    assert set(catalogue()["positives"]) >= levels.RECOURSE_POSITIVES


def test_looks_fine_is_no_concern() -> None:
    risk = levels.from_band("reliable", ["countdown"])
    assert (risk.level, risk.key, risk.because, risk.source) == (0, "none", [], "band")
    assert risk.explanation == "No concerns found."


def test_the_level_is_the_most_serious_finding_with_its_reasons_in_level_order() -> None:
    risk = levels.from_band("careful", ["timer_resets", "claim_contradicted", "big_discount"])
    assert risk.level == 3 and risk.key == "doesnt_work"
    assert [r.type for r in risk.because] == ["claim_contradicted", "timer_resets", "big_discount"]
    # Worst first, at most two by name, then how many more, in the catalogue's words.
    assert risk.explanation == "Level 3 because: a claim that doesn't add up, fake countdown and 1 more."
    assert risk.combined is None and risk.modifier is None


def test_smaller_problems_combine_upward_and_say_so() -> None:
    risk = levels.from_band("careful", ["claim_contradicted", "generic_brand", "timer_resets"])
    assert risk.level == 4 and risk.key == "wont_arrive"
    assert risk.combined == "a claim that doesn't add up, unknown brand and fake countdown together"
    assert risk.explanation == f"Level 4 because: {risk.combined}."


def test_the_explanation_names_what_the_level_rests_on_or_says_nothing() -> None:
    # Floris, production 0.16.1: "Level 1 because: small signs". Only the scorer's signs: they are named.
    signs = ["A brand we don't know", "Little information about the seller", "A sizeable discount"]
    risk = levels.from_band("concerns", [], signs=signs)
    assert (
        risk.explanation == "Level 1 because: a brand we don't know, little information about the seller and 1 more."
    )
    # Nothing to name: no "because" line rather than a vague one.
    assert levels.from_band("careful", []).explanation == ""
    assert "sign" not in json.dumps(levels.level_copy()).lower()
    one = levels.from_band("careful", ["timer_resets"])
    assert one.explanation == "Level 1 because: fake countdown."
    # Acronyms and quotes keep their case.
    assert (
        levels.named(["EU register: no match", "'Made in USA' doubtful"])
        == "EU register: no match and 'Made in USA' doubtful"
    )


def test_payment_you_cant_get_back_raises_and_protection_never_lowers() -> None:
    raised = levels.from_band("careful", ["generic_product", "irreversible_payment_only"])
    assert raised.level == 3 and raised.modifier and raised.modifier.direction == "raised"
    assert raised.explanation.endswith("Raised: Only payments you can't get back.")
    # Level 4 stays 4.
    top = levels.from_band("careful", ["safety_gate_alert", "irreversible_payment_only"])
    assert top.level == 4 and top.modifier is None
    # Payment protection goes into the advice only (Floris, 2026-12-19): never a lower level.
    for positive in sorted(levels.RECOURSE_POSITIVES):
        for reasons, level in ((["claim_contradicted"], 3), (["generic_product"], 2), (["safety_gate_alert"], 4)):
            kept = levels.from_band("careful", reasons, positive_types=[positive])
            assert (kept.level, kept.modifier) == (level, None)
    # Installments that cost more than the cash price are level 2.
    assert levels.from_band("careful", ["installment_markup"]).level == 2


def test_the_translation_follows_the_findings_it_names() -> None:
    # never "Level 3 because: Safety Gate alert"
    worth_a_look = levels.from_band("concerns", ["safety_gate_alert"])
    assert worth_a_look.level == 4
    assert worth_a_look.explanation == "Level 4 because: on the EU list of dangerous products."
    # A brand-new shop alone is a weak finding: the level doesn't rest on it (shown, not in "because")
    new = levels.from_band("concerns", ["new_domain"])
    assert new.level == 1 and new.because == [] and new.explanation == ""
    assert levels.from_band("concerns", ["new_domain"], sure=True).level == 4  # the scorer is sure the page is bad
    assert levels.from_band("junk_or_scam", ["countdown"]).level == 4  # the scorer is sure
    assert levels.from_band("careful", []).level == 1  # only small signs
    assert levels.from_band("careful", ["data_inconsistency"]).level == 1  # a note is never the reason


def test_a_higher_level_is_always_worse() -> None:
    assert levels.KEYS == {0: "none", 1: "manipulation", 2: "overpaying", 3: "doesnt_work", 4: "wont_arrive"}
    assert levels.level_of("safety_gate_alert") == 4 and levels.level_of("timer_resets") == 1
    assert min(["countdown", "new_domain", "generic_brand"], key=levels.order_key) == "new_domain"


def test_no_level_text_calls_a_shop_a_scam() -> None:
    text = str(catalogue()["levels"]).lower()
    assert "scam" not in text and "fraud" not in text


async def test_the_findings_catalogue_lists_what_a_shopper_can_mark_missing() -> None:
    import httpx  # noqa: PLC0415

    from unfret.main import app  # noqa: PLC0415

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/v1/catalogue/findings")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=86400"
    findings = response.json()["findings"]
    assert {f["type"] for f in findings} == set(levels.FINDING_LEVELS) - {"overall"}
    countdown = next(f for f in findings if f["type"] == "timer_resets")
    assert countdown == {"type": "timer_resets", "title": "Fake countdown", "level": 1, "key": "manipulation"}
    assert findings[0]["level"] == 4 and findings[-1]["level"] is None  # worst first, payment modifiers last
    assert all(f["title"] and "scam" not in f["title"].lower() for f in findings)


def test_every_finding_behind_the_level_says_where_its_evidence_comes_from() -> None:
    from unfret import card  # noqa: PLC0415
    from unfret.shopper import Reason, Verdict  # noqa: PLC0415

    verdict = Verdict(
        band="careful",
        label="Think twice",
        headline="x",
        reasons=[Reason(type="timer_resets", title="Fake countdown", detail="d", severity="high", source="The page")],
        risk=levels.from_band("careful", ["timer_resets", "new_domain", "invalid_vat"]),
    )
    card._because_sources(verdict, {})
    assert verdict.risk is not None
    sources = {b.type: b.source for b in verdict.risk.because}
    assert sources["timer_resets"] == "The page" and sources["new_domain"]
