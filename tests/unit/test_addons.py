"""The optional add-ons: each one's own level, the overall level, each source's matcher (with near misses).

Every company, brand and license here is made up; the shop is the Unfret test shop.
"""

import asyncio
from datetime import date
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from unfret import levels
from unfret.addons import (
    FINDING_LEVELS,
    AddOnFinding,
    Collected,
    apply,
    ecolabel,
    entities,
    eprel,
    green,
    page,
    parse_addons,
    without_addons,
)
from unfret.addons.collect import collect, page_text
from unfret.facts import PageFacts
from unfret.facts.schema import Review
from unfret.graph.state import Finding
from unfret.schemas.requests import AnalyzeRequest
from unfret.verdict import Verdict, with_addons

SHOP = "https://unfret.net/test-shop"
UFLPA_TEXT = "Fictional Lantern Trading Co., Ltd. is on the US UFLPA Entity List since 2025-01-15."


def _gtin(body: str) -> str:
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return body + str((10 - total % 10) % 10)


def _finding(addon: str = "environment", effect: str = "concern", **extra: Any) -> AddOnFinding:
    data: dict[str, Any] = {
        "addon": addon,
        "area": "energy_label",
        "type": "energy_label_bottom",
        "effect": effect,
        "text": "The EU energy label for this model (Lumo Widgets LW-100) is G on a scale of A–G.",
        "source": eprel.SOURCE,
        "date": "2026-05-01",
    }
    return AddOnFinding.model_validate(data | extra)


def _uflpa() -> AddOnFinding:
    return _finding("ethics", type="uflpa_entity", area="forced_labor", text=UFLPA_TEXT, source="UFLPA Entity List")


def _risk(level: int) -> dict[str, Any]:
    key = levels.KEYS[level]
    return {
        "level": level,
        "key": key,
        "label": levels.level_copy()["labels"][key],
        "explanation": "No concerns found." if level == 0 else f"Level {level} because: Fake countdown.",
        "source": "band",
    }


def _verdict(level: int, *found: AddOnFinding, looked: tuple[str, ...] = ()) -> dict[str, Any]:
    collected = Collected.model_validate({"findings": list(found), "looked": list(looked)})
    return {"risk": _risk(level), "addons_collected": collected.model_dump()}


# ── The overall level: the worst of consumer protection and every turned-on add-on ─────────────────────────────────


def test_an_add_on_level_above_the_protection_level_sets_the_overall_level() -> None:
    out = apply(_verdict(1, _finding()), ["environment"])
    assert out["risk"]["level"] == 2 and out["risk"]["key"] == "overpaying"
    shown = out["addons"]
    assert shown["protection"] == {"level": 1, "label": "Pressure and tricks"}
    [env] = shown["results"]
    assert env["level"] == 2 and env["label"] == "Serious environmental concerns"
    assert env["because"] == ["energy_label_bottom"]
    assert shown["raised_text"] == (
        "Raised to 2 by Environment. The EU energy label for this model (Lumo Widgets LW-100) is G on a scale of A–G."
    )
    assert out["risk"]["explanation"] == "Level 1 because: Fake countdown. " + shown["raised_text"]
    # Its own label, never the level's usual name ("May cost more than it's worth"), and the add-ons behind it.
    assert out["risk"]["label"] == "Level 2 · Raised for Environment"
    assert out["risk"]["raised_by"] == shown["raised_by"] == ["environment"]


def test_a_level_4_from_an_official_list_raises_any_level_to_4() -> None:
    for level in (0, 1, 2, 3):
        out = apply(_verdict(level, _uflpa()), ["ethics"])
        assert out["risk"]["level"] == 4 and out["risk"]["label"] == "Level 4 · Raised for Ethics"
        assert out["addons"]["results"][0]["label"] == "On an official forced-labor or sanctions list"
        assert out["addons"]["protection"]["level"] == level
    zero = apply(_verdict(0, _uflpa()), ["ethics"])
    assert "No concerns found" not in zero["risk"]["explanation"]


def test_an_add_on_level_at_or_below_the_protection_level_changes_nothing() -> None:
    for level in (2, 3, 4):
        out = apply(_verdict(level, _finding()), ["environment"])
        assert out["risk"] == _risk(level) and out["addons"]["raised_by"] == []
        assert out["addons"]["results"][0]["level"] == 2  # still shown underneath


def test_nothing_changes_when_the_add_on_is_not_turned_on() -> None:
    verdict = _verdict(1, _finding())
    out = apply(verdict, [])
    assert out["risk"] == verdict["risk"] and "addons" not in out and "addons_collected" not in out
    other = apply(verdict, ["ethics"])
    assert other["risk"] == verdict["risk"]
    [ethics] = other["addons"]["results"]
    assert ethics["findings"] == [] and ethics["level"] is None and ethics["label"] == "Not enough data"


def test_zero_means_looked_and_found_nothing() -> None:
    out = apply(_verdict(1, looked=("ethics",)), ["environment", "ethics"])
    env, ethics = out["addons"]["results"]
    assert env["level"] is None and env["label"] == "Not enough data"
    assert ethics["level"] == 0 and ethics["label"] == "No ethical concerns found"
    assert out["risk"] == _risk(1)


def test_positive_facts_and_notes_never_lower_or_raise() -> None:
    good = _finding(effect="positive", type="ecolabel_verified", area="ecolabel", text="Has the EU Ecolabel.")
    note = _finding(effect="note", type="materials_stated", area="materials", text="Materials: 100% cotton.")
    for level in (1, 2, 3):
        out = apply(_verdict(level, good, note), ["environment"])
        assert out["risk"] == _risk(level)
        [env] = out["addons"]["results"]
        assert env["level"] == 0 and [f["type"] for f in env["findings"]] == ["materials_stated", "ecolabel_verified"]


def test_every_concern_has_a_level_and_a_level_4_only_comes_from_an_official_list() -> None:
    assert {t for t, level in FINDING_LEVELS.items() if level == 4} == {"uflpa_entity", "ofac_sdn_entity"}
    unknown = apply(_verdict(1, _finding(type="made_up_type")), ["environment"])
    [env] = unknown["addons"]["results"]
    assert env["level"] == 0 and env["findings"][0]["effect"] == "note"  # a concern without a level is a note


def test_apply_leaves_the_given_verdict_alone_and_needs_a_risk() -> None:
    verdict = _verdict(1, _finding())
    apply(verdict, ["environment"])
    assert verdict["risk"]["level"] == 1 and "addons_collected" in verdict
    out = apply({"addons_collected": Collected(findings=[_finding()]).model_dump()}, ["environment"])
    assert "risk" not in out and "addons" not in out


def test_add_ons_parse_and_the_request_takes_only_known_add_ons() -> None:
    assert parse_addons(["data", "environment", "x", "environment"]) == ["environment", "data"]
    body = AnalyzeRequest(url=SHOP, addons=["environment", "data"])
    assert body.addons == ["environment", "data"]
    with pytest.raises(ValidationError):
        AnalyzeRequest.model_validate({"url": SHOP, "addons": ["politics"]})


def test_the_b2b_verdict_applies_the_requested_add_ons_only() -> None:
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
            "addons_collected": Collected(findings=[_finding()]).model_dump(),
        }
    )
    assert "addons_collected" not in stored.model_dump()  # never sent
    plain = asyncio.run(with_addons(stored, [], SHOP))
    assert plain.addons is None and plain.risk is not None and plain.risk.level == 1
    raised = asyncio.run(with_addons(stored, ["environment"], SHOP))
    assert raised.risk is not None and raised.risk.level == 2 and raised.addons and raised.addons.raised_by
    assert raised.action == stored.action and raised.risk_score == stored.risk_score


# ── Ethics: entity matching ────────────────────────────────────────────────────────────────────────────────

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


def _green(text: str, html: str = "", *, certified: bool = False, url: str = SHOP) -> dict[str, AddOnFinding]:
    facts = PageFacts(url=url, title="Lumo lamp", brand="Lumo Widgets")
    found = asyncio.run(green.findings(facts, text, html, certified=certified, date="2026-11-30"))
    return {f.type: f for f in found}


def test_a_generic_green_claim_with_nothing_behind_it_is_the_finding() -> None:
    found = _green("Lumo lamp. This eco-friendly lamp lights up any room.")
    claim = found["generic_green_claim"]
    assert claim.effect == "concern" and claim.text == "The page calls the product 'eco-friendly' without saying why."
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
    assert found["material_contradicts_claim"].effect == "concern"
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
    assert "OEKO-TEX (license 12.HCN.12345) (certification)" in backed["green_claim_backed"].text
    assert "green_claim_backed" in _green("eco-friendly", certified=True)
    fake = _green("Eco-friendly lamp ✓ Eco Certified")
    assert (
        fake["unrecognised_badge"].text
        == "The page shows an 'eco certified' badge that isn't from a recognized scheme."
    )
    assert fake["unrecognised_badge"].effect == "concern" and "generic_green_claim" in fake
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
    assert by_type["french_repairability_index"].effect == "concern"
    assert by_type["spare_parts"].effect == "positive"
    assert by_type["take_back"].effect == "note"
    good = page.findings(PageFacts(), "Indice de réparabilité 8,5/10", delivery=None)
    assert good[0].effect == "positive"


def test_shipping_distance_against_the_shops_market() -> None:
    far = page.shipping(PageFacts(ships_from="China", currency="EUR", url=SHOP), 20)
    assert (
        far
        and far.effect == "concern"
        and far.text
        == "Ships from China, delivery up to 20 days: sent from another continent, about 8,400 km in a straight line "
        "to Europe."
    )
    near = page.shipping(PageFacts(ships_from="Netherlands", currency="EUR", url=SHOP), None)
    assert near and near.effect == "positive"
    assert page.shipping(PageFacts(ships_from="China", url="https://shop.example"), None) is None  # no market known
    assert page.shipping(PageFacts(currency="EUR"), None) is None  # no ship-from on the page
    assert page.delivery_days(["Delivery can take up to 25 days."]) == 25
    stated = page.shipping(PageFacts(currency="USD"), None, "All orders ship from our warehouse in China.")
    assert (
        stated
        and stated.text
        == "Ships from China: sent from another continent, about 11,600 km in a straight line to the US."
    )
    assert page.stated_origin("Ships from Monday to Friday. Ships from CN") == ""
    us = page.shipping(PageFacts(currency="EUR"), 8, "Items are dispatched from United States")
    assert us and us.effect == "concern"
    assert page.shipping(PageFacts(currency="USD"), None, "Ships from United States.") is None  # its own market


# ── Collecting, the responses, reports and shares ────────────────────────────────────────────────────────────────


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
    collected = asyncio.run(collect(state))
    found = collected.findings
    assert asked == []
    assert {f.type for f in found} >= {"generic_green_claim", "materials_stated", "ships_from_other_continent"}
    assert all(f.addon == "environment" and f.date for f in found)
    assert collected.looked == ["environment"]  # no legal name, no page code: not enough data for the others
    for f in found:
        assert not any(w in f.text.lower() for w in ("unethical", "scam", "fraud", "fake"))


def test_collect_reads_the_energy_label_of_the_page_model(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub(monkeypatch, 200, _RECORD)
    state = {"facts": PageFacts(url=SHOP, external_refs=["eprel.ec.europa.eu/qr/1234567"]), "cleaned_content": ""}
    found = asyncio.run(collect(state)).findings
    label = next(f for f in found if f.area == "energy_label")
    assert label.text == "The EU energy label for this model (Lumo Widgets LW-100) is G on a scale of A–G."
    assert label.effect == "concern" and label.source_url == "https://eprel.ec.europa.eu/qr/1234567"
    assert label.date == "2025-05-01"


def test_a_page_that_states_a_better_energy_class_than_its_record_is_level_3(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub(monkeypatch, 200, _RECORD)
    state = {
        "facts": PageFacts(url=SHOP, external_refs=["eprel.ec.europa.eu/qr/1234567"]),
        "cleaned_content": "Lumo heater. Energy class: A. Quiet.",
    }
    found = {f.type: f for f in asyncio.run(collect(state)).findings}
    said = found["energy_class_contradicted"]
    assert said.text == (
        "The page states energy class A, but the model's record in the EU energy label database says G."
    )
    assert FINDING_LEVELS["energy_class_contradicted"] == 3
    same = {"facts": state["facts"], "cleaned_content": "Energy class: G."}
    assert "energy_class_contradicted" not in {f.type for f in asyncio.run(collect(same)).findings}


def test_omissions_count_where_they_matter_for_the_product() -> None:
    shirt = PageFacts(url="https://shop.example.nl/p/1", title="Linen-look summer shirt", price=29.0, currency="EUR")
    found = {f.type: f for f in page.findings(shirt, "Linen-look summer shirt. Machine washable.", delivery=None)}
    assert found["materials_missing"].effect == "concern" and FINDING_LEVELS["materials_missing"] == 1
    told = page.findings(shirt, "Summer shirt. 100% cotton.", delivery=None)
    assert "materials_missing" not in {f.type for f in told}
    lamp = PageFacts(url="https://shop.example.nl/p/2", title="Oak lamp", price=79.0, currency="EUR")
    assert "materials_missing" not in {f.type for f in page.findings(lamp, "Oak lamp.", delivery=None)}
    far = {f.type: f for f in page.findings(lamp, "Oak lamp.", delivery=20)}
    assert far["origin_missing"].text == (
        "Delivery takes up to 20 days, but the page says neither where the product ships from nor where it is made."
    )
    for said in ("Oak lamp. Made in Portugal.", "Oak lamp. Ships from Netherlands."):
        assert "origin_missing" not in {f.type for f in page.findings(lamp, said, delivery=20)}
    assert "origin_missing" not in {f.type for f in page.findings(lamp, "Oak lamp.", delivery=5)}


def test_packaging_claims_are_noted_as_claimed() -> None:
    found = {f.type: f for f in page.findings(PageFacts(), "Sent in plastic-free packaging.", delivery=None)}
    assert found["packaging_claim"].effect == "note"
    assert found["packaging_claim"].text == "The page says 'plastic-free packaging': claimed, not verified."


def test_ethics_has_enough_data_only_with_a_legal_name() -> None:
    named = PageFacts(url=SHOP, copyright_lines=["© 2026 Brackenfold Lighting B.V."])
    assert asyncio.run(collect({"facts": named, "cleaned_content": ""})).looked == ["ethics"]
    assert asyncio.run(collect({"facts": PageFacts(url=SHOP), "cleaned_content": ""})).looked == []


def test_the_response_applies_the_turned_on_add_ons_to_this_response_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import SecretStr  # noqa: PLC0415

    from unfret import crowd, shares  # noqa: PLC0415
    from unfret.config import settings  # noqa: PLC0415
    from unfret.routes import analyze  # noqa: PLC0415 - keep the app out of import time for the other tests

    monkeypatch.setattr(settings, "session_secret", SecretStr("test-session-secret"))
    verdict = {"band": "concerns", "label": "Worth a look", "headline": "x", **_verdict(1, _finding())}
    result = {"score": 70, "explanation": "x", "verdict": verdict, "page_type": "storefront", "facts": PageFacts()}
    kept = analyze._kept(result)

    plain_body = AnalyzeRequest(url=SHOP)
    plain = analyze._response(asyncio.run(analyze._with_addons(kept, plain_body)), None, charged=False)
    assert plain.verdict and plain.verdict.addons is None and plain.verdict.risk and plain.verdict.risk.level == 1

    body = AnalyzeRequest(url=SHOP, addons=["environment"])
    shown = asyncio.run(analyze._with_addons(kept, body))
    turned_on = analyze._response(shown, None, charged=False, shared_from=body)
    assert turned_on.verdict and turned_on.verdict.risk and turned_on.verdict.risk.level == 2
    assert turned_on.verdict.addons and turned_on.verdict.addons.raised_by == ["environment"]
    assert turned_on.verdict.addons.protection.level == 1
    # The share token vouches for what this shopper was shown; the label token for the level without the add-ons.
    dumped = turned_on.model_dump(mode="json", exclude_none=True)
    assert "addons_collected" not in dumped["verdict"]
    assert turned_on.share_token
    claim = shares.check_token("test-session-secret", turned_on.share_token, url=SHOP, response=dumped, ttl_s=3600)
    assert claim.product_url
    if turned_on.label_token:
        assert crowd.check_token("test-session-secret", turned_on.label_token).level == 1
    assert kept["verdict"]["risk"]["level"] == 1  # the cached result is unchanged
    quick = asyncio.run(analyze._with_addons(kept, AnalyzeRequest(url=SHOP, addons=["environment"], tier="quick")))
    assert quick is kept


async def test_deep_checks_keep_every_add_ons_facts_and_quick_checks_none(monkeypatch: pytest.MonkeyPatch) -> None:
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
    kept = Collected.model_validate(deep["verdict"]["addons_collected"])
    assert {f.type for f in kept.findings} >= {"generic_green_claim", "ships_from_other_continent"}
    assert deep["verdict"]["risk"] == _risk(1)  # the consumer protection level: nothing applied until a request asks
    quick = await graph._carded(
        class_judge, [s for s in skills_for("quick", graph.SKILLS) if s.page_types & types], types
    )(state)
    assert "addons_collected" not in quick["verdict"]
    monkeypatch.setattr(graph.settings, "addons", False)
    off = await graph._carded(
        class_judge, [s for s in skills_for("deep", graph.SKILLS) if s.page_types & types], types
    )(state)
    assert "addons_collected" not in off["verdict"]


def test_a_report_keeps_the_verdict_without_the_add_ons() -> None:
    for level in (0, 1):
        shown = apply(_verdict(level, _finding()), ["environment"])
        kept = without_addons(shown)
        assert "addons" not in kept and kept["risk"]["level"] == level and "raised_by" not in kept["risk"]
        assert kept["risk"]["label"] == _risk(level)["label"]
        assert kept["risk"]["explanation"] == _risk(level)["explanation"]
    plain = apply(_verdict(3, _finding()), ["environment"])
    assert without_addons(plain)["risk"] == _risk(3)


def test_a_raised_level_names_every_add_on_at_the_overall_level() -> None:
    both = apply(
        _verdict(0, _finding(), _finding("data", type="policy_shares_data", area="privacy_policy")),
        ["environment", "data"],
    )
    assert both["risk"]["label"] == "Level 2 · Raised for Environment and Data"
    assert both["risk"]["raised_by"] == ["environment", "data"]
    text = both["addons"]["raised_text"]
    assert text.startswith("Raised to 2 by Environment and Data. Environment: ")
    assert "Data: " in text and both["risk"]["explanation"] == text
    reordered = apply(
        _verdict(0, _finding(), _finding("data", type="policy_shares_data", area="privacy_policy")),
        ["data", "environment"],
    )
    assert reordered["addons"]["raised_text"] == text and reordered["risk"]["raised_by"] == ["environment", "data"]
    assert without_addons(both)["risk"] == _risk(0)
    worst = apply(_verdict(1, _finding(), _uflpa()), ["environment", "ethics"])
    assert worst["risk"]["label"] == "Level 4 · Raised for Ethics"  # only the add-on that set the overall level
    assert worst["addons"]["raised_text"].startswith("Raised to 4 by Ethics. ")
    assert "Environment" not in worst["addons"]["raised_text"]
    assert [r["level"] for r in worst["addons"]["results"]] == [2, 4]


def test_a_shared_raised_result_keeps_its_own_label_and_what_the_shopper_saw() -> None:
    from unfret.public_result import public_result  # noqa: PLC0415
    from unfret.routes.shares import render_share_page  # noqa: PLC0415

    shown = apply(_verdict(1, _finding()), ["environment"])
    verdict = {"band": "concerns", "label": "Worth a look", "headline": "x", "reasons": [], "positives": [], **shown}
    out = public_result({"score": 60, "verdict": verdict})["verdict"]
    risk = out["risk"]
    assert risk["label"] == "Level 2 · Raised for Environment" and risk["raised_by"] == ["environment"]
    assert out["addons"]["protection"] == {"level": 1, "label": "Pressure and tricks"}
    assert out["addons"]["results"][0]["level"] == 2
    plain = public_result({"score": 60, "verdict": {**verdict, "risk": _risk(1), "addons": None}})["verdict"]
    assert plain["risk"]["label"] == _risk(1)["label"] and "raised_by" not in plain["risk"] and "addons" not in plain
    view = {
        "result": {"verdict": out},
        "headline": "x",
        "label": "Worth a look",
        "band": "concerns",
        "symbol": "!",
        "title": "Lumo lamp",
        "host": "unfret.net",
        "product_url": SHOP,
        "checked_on_text": "December 19, 2026",
    }
    page_html = render_share_page(view)
    assert "Level 2 · Raised for Environment" in page_html and "Risk level 2 of 4" not in page_html


@pytest.mark.usefixtures("node")
def test_the_website_shows_a_raised_levels_own_label_and_the_add_ons(tmp_path: Any) -> None:
    import json  # noqa: PLC0415
    import subprocess  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    static = Path(__file__).parents[2] / "src" / "unfret" / "static"
    for name in ("check-render.js", "check-core.js"):
        (tmp_path / name).write_text((static / name).read_text())
    shown = apply(_verdict(1, _finding()), ["environment", "ethics"])
    script = (
        f"import {{ riskOf, addonsOf }} from {json.dumps((tmp_path / 'check-render.js').as_uri())};"
        f"const raised = {{ verdict: {json.dumps(shown)} }};"
        f"const plain = {{ verdict: {{ risk: {json.dumps(_risk(1))} }} }};"
        f"process.stdout.write(JSON.stringify([riskOf(raised), riskOf(plain),"
        f"addonsOf(raised), addonsOf({{ verdict: {{}} }})]));"
    )
    out = subprocess.run(["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True)
    risk, plain, addons, none = json.loads(out.stdout)
    assert risk["label"] == "Level 2 · Raised for Environment" and risk["raised"] is True
    assert plain["raised"] is False and none is None
    assert addons["protection"] == {"level": 1, "label": "Pressure and tricks"}
    assert [(r["name"], r["level"]) for r in addons["results"]] == [("Environment", 2), ("Ethics", None)]
    assert addons["results"][0]["findings"][0]["source"] == "EU energy label database (EPREL), found on 2026-05-01"
