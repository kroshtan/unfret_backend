"""The optional values checks: the level modifier, each source's matcher (with near misses) and the card text.

Every company, brand and licence here is made up; the shop is the Unfret test shop.
"""

import asyncio
from datetime import date
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from unfret import levels
from unfret.facts import PageFacts
from unfret.facts.schema import Review
from unfret.graph.state import Finding
from unfret.schemas.requests import AnalyzeRequest
from unfret.values import MAX_LEVEL, ValueFinding, Values, apply, ecolabel, entities, eprel, green, page, parse_topics
from unfret.values.collect import collect, page_text
from unfret.verdict import Verdict, with_values

SHOP = "https://unfret.net/test-shop"


def _gtin(body: str) -> str:
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return body + str((10 - total % 10) % 10)


def _finding(topic: str = "environment", effect: str = "raises", **extra: Any) -> ValueFinding:
    data: dict[str, Any] = {
        "topic": topic,
        "area": "energy_label",
        "type": "energy_label_bottom",
        "effect": effect,
        "text": "The EU energy label for this model (Lumo Widgets LW-100) is G on a scale of A–G.",
        "source": eprel.SOURCE,
        "date": "2026-05-01",
    }
    return ValueFinding.model_validate(data | extra)


def _risk(level: int) -> dict[str, Any]:
    key = levels.KEYS[level]
    return {
        "level": level,
        "key": key,
        "label": levels.level_copy()["labels"][key],
        "explanation": "No concerns found." if level == 0 else f"Level {level} because: Fake countdown.",
        "source": "band",
    }


def _verdict(level: int, *found: ValueFinding) -> dict[str, Any]:
    return {"risk": _risk(level), "values": Values(findings=list(found)).model_dump()}


# ── The modifier ─────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_ticked_topic_with_a_sourced_finding_raises_one_step() -> None:
    out = apply(_verdict(1, _finding()), ["environment"])
    assert out["risk"]["level"] == 2 and out["risk"]["key"] == "overpaying"
    raised = out["values"]["raised"]
    assert raised["from_level"] == 1 and raised["to_level"] == 2 and raised["topic"] == "environment"
    assert raised["text"] == (
        "Raised to 2 because Environment is on: The EU energy label for this model (Lumo Widgets LW-100) is G on a "
        "scale of A–G."
    )
    assert out["risk"]["explanation"].endswith(raised["text"])
    # Its own label, never the level's usual name ("May cost more than it's worth"), and the topics behind it.
    assert out["risk"]["label"] == "Level 2 · Raised for Environment"
    assert out["risk"]["raised_by"] == ["environment"]
    assert out["risk"]["explanation"].startswith("Level 1 because: Fake countdown.")


def test_values_never_raise_above_two_nor_more_than_one_step() -> None:
    for level in (2, 3, 4):
        out = apply(_verdict(level, _finding(), _finding(type="ships_from_other_continent")), ["environment"])
        assert out["risk"]["level"] == level and out["values"]["raised"] is None
    zero = apply(
        _verdict(0, _finding(), _finding(topic="human_rights", type="uflpa_entity")), ["environment", "human_rights"]
    )
    assert zero["risk"]["level"] == 1 <= MAX_LEVEL
    assert zero["risk"]["explanation"].startswith("Raised to 1 because Environment is on")
    assert "No concerns found" not in zero["risk"]["explanation"]


def test_nothing_changes_when_the_topic_is_not_ticked() -> None:
    verdict = _verdict(1, _finding())
    out = apply(verdict, [])
    assert out["risk"] == verdict["risk"] and "values" not in out
    other = apply(verdict, ["human_rights"])
    assert other["risk"]["level"] == 1
    assert other["values"]["findings"] == []  # the Environment finding isn't shown
    assert other["values"]["not_found"] == ["Human rights & ethics: no public data found for this product."]


def test_no_data_means_no_change() -> None:
    out = apply(_verdict(1), ["environment", "human_rights"])
    assert out["risk"]["level"] == 1 and out["values"]["raised"] is None
    assert len(out["values"]["not_found"]) == 2


def test_positive_facts_and_notes_never_lower_or_raise() -> None:
    good = _finding(effect="positive", type="ecolabel_verified", area="ecolabel", text="Has the EU Ecolabel.")
    note = _finding(effect="note", type="materials_stated", area="materials", text="Materials: 100% cotton.")
    for level in (1, 2, 3):
        out = apply(_verdict(level, good, note), ["environment"])
        assert out["risk"]["level"] == level and out["values"]["raised"] is None
        assert [f["type"] for f in out["values"]["findings"]] == ["ecolabel_verified", "materials_stated"]


def test_apply_leaves_the_given_verdict_alone_and_works_without_a_risk() -> None:
    verdict = _verdict(1, _finding())
    apply(verdict, ["environment"])
    assert verdict["risk"]["level"] == 1
    out = apply({"values": Values(findings=[_finding()]).model_dump()}, ["environment"])
    assert "risk" not in out and out["values"]["findings"]


def test_topics_parse_and_the_request_takes_only_known_topics() -> None:
    assert parse_topics(["human_rights", "environment", "x", "environment"]) == ["environment", "human_rights"]
    body = AnalyzeRequest(url=SHOP, values=["environment"])
    assert body.values == ["environment"]
    with pytest.raises(ValidationError):
        AnalyzeRequest(url=SHOP, values=["politics"])  # type: ignore[list-item]


def test_the_b2b_verdict_applies_the_requested_topics_only() -> None:
    stored = Verdict.model_validate(
        {
            "action": "allow",
            "risk_score": 0.2,
            "confidence": 0.8,
            "flags": [],
            "policy_applied": "balanced",
            "tier": "deep",
            "checked_at": "2026-11-30T00:00:00Z",
            "risk": _risk(1),
            "values": Values(findings=[_finding()]).model_dump(),
        }
    )
    plain = with_values(stored, [])
    assert plain.values is None and plain.risk is not None and plain.risk.level == 1
    raised = with_values(stored, ["environment"])
    assert raised.risk is not None and raised.risk.level == 2 and raised.values and raised.values.raised
    assert raised.action == stored.action and raised.risk_score == stored.risk_score


# ── Human rights: entity matching ────────────────────────────────────────────────────────────────────────────────

_ENTITIES = entities.build_index(
    {
        "updated": "2026-11-30",
        "entities": [
            [
                "uflpa",
                ["Fictional Lantern Trading Co., Ltd.", "Lantern Imaginary Textiles Co., Ltd", "FLT"],
                "2025-01-15",
                "",
            ],
            ["ofac_sdn", ["NOWHERE HARBOUR SHIPPING LLC"], "", "SDGT"],
            ["ofac_sdn", ["Ab Co., Ltd."], "", "X"],  # too short to be sure: never matched
            ["ofac_sdn", ["EXPORT HARBOUR CORPORATION"], "", "X"],
        ],
    }
)


def _company(**facts: Any) -> list[str]:
    return [m.entity.name for m in entities.match(PageFacts(url=SHOP, **facts), _ENTITIES)]


def test_an_exact_legal_name_matches_in_any_legal_form_spelling() -> None:
    assert _company(copyright_lines=["© 2026 Fictional Lantern Trading Co., Ltd. All rights reserved."]) == [
        "Fictional Lantern Trading Co., Ltd."
    ]
    assert _company(legal_mentions=["Operated by Fictional Lantern Trading Company Limited, Room 5"]) == [
        "Fictional Lantern Trading Co., Ltd."
    ]
    assert _company(organization_ld=[{"legalName": "Nowhere Harbour Shipping L.L.C."}]) == [
        "NOWHERE HARBOUR SHIPPING LLC"
    ]
    assert _company(business_name="Lantern Imaginary Textiles", legal_form="Co., Ltd.") == [
        "Fictional Lantern Trading Co., Ltd."
    ]


def test_near_misses_brands_and_parts_of_longer_names_never_match() -> None:
    assert _company(copyright_lines=["© Fictional Lanterns Trading Co., Ltd."]) == []  # one letter off
    assert _company(copyright_lines=["© Fictional Lantern Trade Co., Ltd."]) == []
    assert _company(copyright_lines=["© Shenzhen Fictional Lantern Trading Co., Ltd."]) == []  # a longer name
    assert _company(brand="Fictional Lantern Trading", seller="Fictional Lantern Trading") == []  # no legal form
    assert _company(brand="FLT Co., Ltd.") == []  # brands are never matched
    assert _company(copyright_lines=["© 2026 FLT Co., Ltd."]) == []  # an alias without a legal form on the list
    assert _company(copyright_lines=["© 2026 Ab Co., Ltd."]) == []  # too short to be sure
    assert _company(copyright_lines=["Fictional Lantern Trading"]) == []
    # A listed name at the end of a longer one is part of another company's name.
    assert _company(legal_mentions=["FICTION IMPORT/EXPORT HARBOUR CORPORATION, Harbour Road 1"]) == []
    assert _company(legal_mentions=["Nordwind Export Harbour Corporation"]) == []
    assert _company(legal_mentions=["Sold by Export Harbour Corporation."]) == ["EXPORT HARBOUR CORPORATION"]


def test_names_in_capitals_match_like_any_other() -> None:
    assert _company(copyright_lines=["© 2026 FICTIONAL LANTERN TRADING CO., LTD."]) == [
        "Fictional Lantern Trading Co., Ltd."
    ]


def test_the_vendored_lists_hold_entities_with_dates() -> None:
    idx = entities.index()
    if not idx.by_name:
        pytest.skip("no vendored copy")
    assert idx.updated and {"uflpa", "ofac_sdn"} <= set(idx.sources)
    listed = [e for es in idx.by_name.values() for e in es if e.list == "uflpa"]
    assert listed and all(len(e.date) == 10 for e in listed)


# ── Environment: the EU Ecolabel ─────────────────────────────────────────────────────────────────────────────────

_GTIN = _gtin("871234567890")
_ECO = ecolabel.build_index(
    {
        "updated": "2026-11-30",
        "licences": {
            "NL/020/999": ["Hard surface cleaning products", "Lumo Widgets B.V.", "Netherlands", "2029-12-31", 3],
            "DE/044/998": ["Paints", "Imaginary Paints GmbH", "Germany", "2020-01-31", 1],
        },
        "by_gtin": {_GTIN.zfill(14): ["NL/020/999", "Lumo cleaner 500 ml"]},
    }
)


def test_a_barcode_in_the_catalogue_is_a_verified_ecolabel() -> None:
    found = ecolabel.match(PageFacts(product_ids={"gtin13": _GTIN}), "", _ECO)
    assert found and found.on == "barcode" and found.licence and found.licence.number == "NL/020/999"
    near = _gtin("871234567891")  # another valid barcode, one digit off
    assert ecolabel.match(PageFacts(product_ids={"gtin13": near}), "", _ECO) is None


def test_licence_numbers_are_checked_near_a_mention_of_the_label() -> None:
    def on(text: str) -> ecolabel.Found | None:
        return ecolabel.match(PageFacts(), text, _ECO)

    assert (found := on("EU Ecolabel NL/020/999")) and found.on == "licence"
    assert (found := on("EU Ecolabel licence NL/020/998")) and found.on == "unknown_licence"  # a near miss
    assert (found := on("We carry the EU Ecolabel.")) and found.on == "mention"
    assert on("Order NL/020/999 shipped.") is None  # no mention of the label
    assert (
        (found := on("EU Ecolabel DE/044/998"))
        and found.licence
        and ecolabel.expired(found.licence, date(2026, 11, 30))
    )


# ── Environment: the EU energy label (EPREL) ─────────────────────────────────────────────────────────────────────

_RECORD = {
    "eprelRegistrationNumber": 1234567,
    "energyClass": "G",
    "energyClassRange": "A_G",
    "status": "PUBLISHED",
    "orgVerificationStatus": "VERIFIED",
    "supplierOrTrademark": "Lumo Widgets",
    "modelIdentifier": "LW-100",
    "productGroup": "lightsources",
    "publishedOnDateTS": 1746057600000,
}


def test_registration_numbers_come_from_label_links_and_text() -> None:
    facts = PageFacts(external_refs=["eprel.ec.europa.eu/qr/1234567"])
    assert eprel.registration_numbers(facts) == ["1234567"]
    text = 'Energy label <a href="https://eprel.ec.europa.eu/screen/product/lightsources/7654321">'
    assert eprel.registration_numbers(PageFacts(), (text, "EPREL-nummer: 2345678")) == ["7654321", "2345678"]
    assert eprel.registration_numbers(PageFacts(), ("Order 1234567 shipped",)) == []


def test_eprel_records_parse_and_unverified_suppliers_are_not_used() -> None:
    label = eprel.parse(_RECORD)
    assert label and label.energy_class == "G" and label.scale[0] == "A" and label.published == "2025-05-01"
    assert eprel.position("G", label.scale) == "bottom" and eprel.position("B", label.scale) == "top"
    assert eprel.position("D", label.scale) == "middle"
    old = eprel.parse(_RECORD | {"energyClass": "APP", "energyClassRange": "APPP_D"})
    assert old and old.energy_class == "A++" and old.scale == ("A+++", "A++", "A+", "A", "B", "C", "D")
    assert eprel.parse(_RECORD | {"orgVerificationStatus": "UNVERIFIED"}) is None
    assert eprel.parse({"code": "UNVERIFIED_SUPPLIER"}) is None


def _stub(monkeypatch: pytest.MonkeyPatch, status: int, body: dict[str, Any]) -> list[str]:
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(status, json=body)

    monkeypatch.setattr(eprel, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(eprel, "_CACHE", {})
    return asked


def test_the_lookup_asks_once_and_caches(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _stub(monkeypatch, 200, _RECORD)
    first = asyncio.run(eprel.lookup("1234567"))
    second = asyncio.run(eprel.lookup("1234567"))
    assert first == second and first is not None and asked == ["https://eprel.ec.europa.eu/api/product/1234567"]
    _stub(monkeypatch, 403, {"code": "UNVERIFIED_SUPPLIER"})
    assert asyncio.run(eprel.lookup("1234567")) is None


# ── Environment: what the page states ───────────────────────────────────────────────────────────────────────────


def _green(text: str, html: str = "", *, certified: bool = False, url: str = SHOP) -> dict[str, ValueFinding]:
    facts = PageFacts(url=url, title="Lumo lamp", brand="Lumo Widgets")
    found = asyncio.run(green.findings(facts, text, html, certified=certified, date="2026-11-30"))
    return {f.type: f for f in found}


def test_a_generic_green_claim_with_nothing_behind_it_is_the_finding() -> None:
    found = _green("Lumo lamp. This eco-friendly lamp lights up any room.")
    claim = found["generic_green_claim"]
    assert claim.effect == "raises" and claim.text == "The page calls the product 'eco-friendly' without saying why."
    assert "2024/825" in claim.source
    assert not green.claims("Eco mode saves water. Built to be durable.")
    assert not green.claims("This bag is not eco-friendly, but cheap.")
    assert not green.claims("Read how to be more eco-friendly with your lamps")


def test_a_claim_backed_by_its_materials() -> None:
    found = _green("Eco-friendly bottle, made from 100% recycled aluminium.")
    assert set(found) == {"green_claim_backed"} and found["green_claim_backed"].effect == "positive"
    assert found["green_claim_backed"].text == (
        "The page calls the product 'eco-friendly'. Backed by: 100% recycled aluminium (materials)."
    )
    assert "green_claim_backed" in _green("Sustainably made from organic cotton.")


def test_a_material_that_contradicts_the_claim_is_a_finding_of_its_own() -> None:
    found = _green("Made from recycled materials, kind to the planet. Composition: 100% polyester.")
    assert found["material_contradicts_claim"].text.startswith("The page says 'made from recycled")
    assert found["material_contradicts_claim"].text.endswith("but lists 100% polyester.")
    assert found["material_contradicts_claim"].effect == "raises"
    assert "generic_green_claim" not in found  # one finding for one claim
    # Recycled polyester is no contradiction.
    assert "material_contradicts_claim" not in _green("Eco-friendly: 100% polyester, of which 80% recycled polyester.")
    # Recycled said right after the material, in any of the page's languages, is no contradiction either.
    assert "material_contradicts_claim" not in _green(
        "Duurzaam en gerecycled. Stof: 100% polyester (min. 90% gerecycled)"
    )
    assert "material_contradicts_claim" not in _green("Recycelt! Futter: 100% Polyester (recycelt)")


def test_a_claim_explained_with_specifics_is_backed_and_a_vague_one_is_not() -> None:
    backed = _green("Eco-friendly dye: uses 40% less water than conventional dyeing, measured per kilo of yarn.")
    assert "green_claim_backed" in backed and "explained on the page" in backed["green_claim_backed"].text
    vague = _green("Eco-friendly dye. It is good for the planet and better for everyone.")
    assert "generic_green_claim" in vague
    assert "generic_green_claim" in _green(
        "Eco-friendly coffee pods: save up to 80% over prepackaged pods."
    )  # a price


def test_a_material_counts_only_as_what_the_product_is_made_of() -> None:
    assert "generic_green_claim" in _green("Eco-friendly stove liners for your glass cooktop.")
    assert "green_claim_backed" in _green("Eco-friendly straws, made of stainless steel.")


def test_a_recognised_certification_backs_a_claim_and_a_made_up_badge_does_not() -> None:
    backed = _green("Eco-friendly towel, OEKO-TEX STANDARD 100, 12.HCN.12345.")
    assert "OEKO-TEX (licence 12.HCN.12345) (certification)" in backed["green_claim_backed"].text
    assert "green_claim_backed" in _green("eco-friendly", certified=True)
    fake = _green("Eco-friendly lamp ✓ Eco Certified")
    assert (
        fake["unrecognised_badge"].text
        == "The page shows an 'eco certified' badge that isn't from a recognised scheme."
    )
    assert fake["unrecognised_badge"].effect == "raises" and "generic_green_claim" in fake
    assert "unrecognised_badge" not in _green("EU Ecolabel certified cleaner, eco-friendly.")


def test_a_link_to_evidence_near_the_claim_backs_it_when_it_resolves(monkeypatch: pytest.MonkeyPatch) -> None:
    from unfret import net  # noqa: PLC0415

    asked: list[str] = []

    async def fetch(url: str, **_: Any) -> bytes:
        asked.append(url)
        return b"<h1>Lumo Widgets impact report 2026</h1>" if "report" in url else b"<h1>Nothing here</h1>"

    monkeypatch.setattr(net, "fetch_public", fetch)
    monkeypatch.setattr(green, "_LINKS", {})
    html = '<p>An eco-friendly lamp. <a href="/pages/impact-report.pdf">Our impact report</a></p>'
    found = _green("An eco-friendly lamp.", html)
    assert asked == ["https://unfret.net/pages/impact-report.pdf"]
    assert found["green_claim_backed"].text.endswith("Backed by: a linked report or certificate.")
    assert found["green_claim_backed"].source_url == "https://unfret.net/pages/impact-report.pdf"
    _green("An eco-friendly lamp.", html)
    assert len(asked) == 1  # cached
    elsewhere = '<p>An eco-friendly lamp. <a href="/pages/other-certificate">Certificate</a></p>'
    assert "generic_green_claim" in _green("An eco-friendly lamp.", elsewhere)  # doesn't name the product
    far = "<p>An eco-friendly lamp.</p>" + "x" * 4000 + '<a href="/impact-report.pdf">Report</a>'
    assert "generic_green_claim" in _green("An eco-friendly lamp.", far)  # not near the claim


def test_only_the_shops_words_about_the_product_count() -> None:
    facts = PageFacts(title="Lumo lamp", reviews=[Review(body="Lovely and so eco-friendly, I recommend it to all!")])
    cleaned = "Menu Home Lumo lamp Bright light. " + "Specs. " * 800 + "Blog: how we became eco-friendly"
    zone = green.product_zone(facts, cleaned + " Lovely and so eco-friendly, I recommend it to all!")
    assert "eco-friendly" not in zone and "Bright light" in zone


def test_reviews_are_not_the_shops_claims() -> None:
    review = "Lovely and so eco-friendly, I recommend this to everyone!"
    facts = PageFacts(title="Lumo lamp", reviews=[Review(body=review)])
    assert "eco-friendly" not in page_text(facts, "Lumo lamp\n" + review)


def test_materials_repairability_and_take_back_are_stated_facts() -> None:
    text = (
        "Shell: 95% polyester, 5% elastane. Lining in PU leather. Indice de réparabilité : 3,2/10. "
        "Spare parts available for 7 years. Our take-back programme collects old lamps."
    )
    by_type = {f.type: f for f in page.findings(PageFacts(), text, delivery=None)}
    assert by_type["materials_stated"].text == "The page states the materials: 95% polyester, 5% elastane, pu leather."
    assert by_type["french_repairability_index"].effect == "raises"
    assert by_type["spare_parts"].effect == "positive"
    assert by_type["take_back"].effect == "note"
    good = page.findings(PageFacts(), "Indice de réparabilité 8,5/10", delivery=None)
    assert good[0].effect == "positive"


def test_shipping_distance_against_the_shops_market() -> None:
    far = page.shipping(PageFacts(ships_from="China", currency="EUR", url=SHOP), 20)
    assert (
        far
        and far.effect == "raises"
        and far.text == "Ships from China, delivery up to 20 days: sent from another continent."
    )
    near = page.shipping(PageFacts(ships_from="Netherlands", currency="EUR", url=SHOP), None)
    assert near and near.effect == "positive"
    assert page.shipping(PageFacts(ships_from="China", url="https://shop.example"), None) is None  # no market known
    assert page.shipping(PageFacts(currency="EUR"), None) is None  # no ship-from on the page
    assert page.delivery_days(["Delivery can take up to 25 days."]) == 25
    stated = page.shipping(PageFacts(currency="USD"), None, "All orders ship from our warehouse in China.")
    assert stated and stated.text == "Ships from China: sent from another continent."
    assert page.stated_origin("Ships from Monday to Friday. Ships from CN") == ""
    us = page.shipping(PageFacts(currency="EUR"), 8, "Items are dispatched from United States")
    assert us and us.effect == "raises"
    assert page.shipping(PageFacts(currency="USD"), None, "Ships from United States.") is None  # its own market


# ── Collecting and the card ──────────────────────────────────────────────────────────────────────────────────────


def test_collect_on_the_test_shop_needs_no_lookup_without_a_registration_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = _stub(monkeypatch, 200, _RECORD)
    facts = PageFacts(url=SHOP, title="Lumo lamp", ships_from="China", currency="EUR")
    state = {
        "facts": facts,
        "cleaned_content": "Lumo lamp. Eco-friendly. Shade: 60% cotton, 40% polyester.",
        "page_content": "",
        "findings": [
            Finding(skill="shop_policies", type="long_delivery", evidence="Delivery can take up to 20 days.")
        ],
    }
    found = asyncio.run(collect(state)).findings
    assert asked == []
    assert {f.type for f in found} >= {"generic_green_claim", "materials_stated", "ships_from_other_continent"}
    assert all(f.topic == "environment" and f.date for f in found)
    for f in found:
        assert not any(w in f.text.lower() for w in ("unethical", "scam", "fraud", "fake"))


def test_collect_reads_the_energy_label_of_the_page_model(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub(monkeypatch, 200, _RECORD)
    state = {"facts": PageFacts(url=SHOP, external_refs=["eprel.ec.europa.eu/qr/1234567"]), "cleaned_content": ""}
    found = asyncio.run(collect(state)).findings
    label = next(f for f in found if f.area == "energy_label")
    assert label.text == "The EU energy label for this model (Lumo Widgets LW-100) is G on a scale of A–G."
    assert label.effect == "raises" and label.source_url == "https://eprel.ec.europa.eu/qr/1234567"
    assert label.date == "2025-05-01"


def test_the_response_applies_the_ticked_topics_to_this_response_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import SecretStr  # noqa: PLC0415

    from unfret import shares  # noqa: PLC0415
    from unfret.config import settings  # noqa: PLC0415
    from unfret.routes import analyze  # noqa: PLC0415 - keep the app out of import time for the other tests

    monkeypatch.setattr(settings, "session_secret", SecretStr("test-session-secret"))
    verdict = {"band": "concerns", "label": "Worth a look", "headline": "x", **_verdict(1, _finding())}
    result = {"score": 70, "explanation": "x", "verdict": verdict, "page_type": "storefront", "facts": PageFacts()}
    kept = analyze._kept(result)

    plain = analyze._response(kept, None, charged=False, shared_from=AnalyzeRequest(url=SHOP))
    assert plain.verdict and plain.verdict.values is None and plain.verdict.risk and plain.verdict.risk.level == 1

    body = AnalyzeRequest(url=SHOP, values=["environment"])
    ticked = analyze._response(kept, None, charged=False, shared_from=body, values=body.values)
    assert ticked.verdict and ticked.verdict.risk and ticked.verdict.risk.level == 2
    assert ticked.verdict.values and ticked.verdict.values.raised and ticked.verdict.values.topics == ["environment"]
    # The share token vouches for what this shopper was shown; the label token for the level without the topics.
    shown = ticked.model_dump(mode="json", exclude_none=True)
    assert ticked.share_token
    claim = shares.check_token("test-session-secret", ticked.share_token, url=SHOP, response=shown, ttl_s=3600)
    assert claim.product_url
    assert kept["verdict"]["risk"]["level"] == 1  # the cached result is unchanged


async def test_deep_checks_keep_every_topics_findings_and_quick_checks_none(monkeypatch: pytest.MonkeyPatch) -> None:
    from unfret import card, graph  # noqa: PLC0415
    from unfret.verdict import skills_for  # noqa: PLC0415

    async def class_judge(state: Any) -> dict[str, Any]:
        return {"verdict": {"band": "concerns", "label": "Worth a look", "headline": "x", "risk": _risk(1)}}

    monkeypatch.setattr(card, "complete", lambda verdict, *_, **__: verdict)  # the card is tested on its own
    monkeypatch.setattr(graph.settings, "level_judge", False)
    types = graph.PAGE_CLASSES["product"]
    facts = PageFacts(url=SHOP, title="Lumo lamp, eco-friendly", ships_from="China", currency="EUR")
    state: Any = {"findings": [], "features": {}, "page_type": "storefront", "facts": facts, "cleaned_content": ""}
    deep = await graph._carded(
        class_judge, [s for s in skills_for("deep", graph.SKILLS) if s.page_types & types], types
    )(state)
    kept = Values.model_validate(deep["verdict"]["values"])
    assert kept.topics == [] and {f.type for f in kept.findings} >= {
        "generic_green_claim",
        "ships_from_other_continent",
    }
    assert deep["verdict"]["risk"]["level"] == 1  # nothing applied until a request ticks a topic
    quick = await graph._carded(
        class_judge, [s for s in skills_for("quick", graph.SKILLS) if s.page_types & types], types
    )(state)
    assert "values" not in quick["verdict"]
    monkeypatch.setattr(graph.settings, "values_checks", False)
    off = await graph._carded(
        class_judge, [s for s in skills_for("deep", graph.SKILLS) if s.page_types & types], types
    )(state)
    assert "values" not in off["verdict"]


def test_a_report_keeps_the_verdict_without_the_ticked_topics() -> None:
    from unfret.values import without_topics  # noqa: PLC0415

    for level in (0, 1):
        shown = apply(_verdict(level, _finding()), ["environment"])
        kept = without_topics(shown)
        assert "values" not in kept and kept["risk"]["level"] == level and "raised_by" not in kept["risk"]
        assert kept["risk"]["label"] == _risk(level)["label"]
        assert kept["risk"]["explanation"] == _risk(level)["explanation"]
    plain = apply(_verdict(3, _finding()), ["environment"])
    assert without_topics(plain)["risk"] == _risk(3)


def test_a_raised_level_names_every_topic_that_raised_it() -> None:
    both = apply(
        _verdict(0, _finding(), _finding(topic="human_rights", type="uflpa_entity")), ["environment", "human_rights"]
    )
    assert both["risk"]["label"] == "Level 1 · Raised for Environment and Human rights"
    assert both["risk"]["raised_by"] == ["environment", "human_rights"]
    only = apply(_verdict(1, _finding(topic="human_rights", type="uflpa_entity")), ["environment", "human_rights"])
    assert only["risk"]["label"] == "Level 2 · Raised for Human rights"
    kept = apply(_verdict(2, _finding()), ["environment"])  # not raised: the usual name, no raised_by
    assert kept["risk"]["label"] == _risk(2)["label"] and "raised_by" not in kept["risk"]


def test_a_shared_raised_result_keeps_its_own_label() -> None:
    from unfret.public_result import public_result  # noqa: PLC0415

    shown = apply(_verdict(1, _finding()), ["environment"])
    verdict = {"band": "concerns", "label": "Worth a look", "headline": "x", "reasons": [], "positives": [], **shown}
    risk = public_result({"score": 60, "verdict": verdict})["verdict"]["risk"]
    assert risk["label"] == "Level 2 · Raised for Environment" and risk["raised_by"] == ["environment"]
    plain = public_result({"score": 60, "verdict": {**verdict, "risk": _risk(1)}})["verdict"]["risk"]
    assert plain["label"] == _risk(1)["label"] and "raised_by" not in plain


@pytest.mark.usefixtures("node")
def test_the_website_shows_a_raised_levels_own_label(tmp_path: Any) -> None:
    import json  # noqa: PLC0415
    import subprocess  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    static = Path(__file__).parents[2] / "src" / "unfret" / "static"
    for name in ("check-render.js", "check-core.js"):
        (tmp_path / name).write_text((static / name).read_text())
    raised = apply(_verdict(1, _finding()), ["environment"])["risk"]
    script = (
        f"import {{ riskOf }} from {json.dumps((tmp_path / 'check-render.js').as_uri())};"
        f"process.stdout.write(JSON.stringify([riskOf({{ verdict: {{ risk: {json.dumps(raised)} }} }}),"
        f"riskOf({{ verdict: {{ risk: {json.dumps(_risk(1))} }} }})]));"
    )
    out = subprocess.run(["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True)
    shown, plain = json.loads(out.stdout)
    assert shown["label"] == "Level 2 · Raised for Environment" and shown["raised"] is True
    assert plain["raised"] is False
