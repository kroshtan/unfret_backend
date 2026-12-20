"""The page read for Environment and Ethics: what is sold, with the page's own words, levels 1-2 only.

Every page, shop and product here is made up; the model is a stand-in that answers what a reader of the page would.
"""

from typing import Any

import pytest
from langchain_core.runnables import RunnableLambda

from unfret import fact_cache, levels
from unfret.addons import FINDING_LEVELS, Collected, for_request, read
from unfret.addons.collect import collect
from unfret.addons.read import Concern, PageRead
from unfret.facts import PageFacts

URL = "https://shop.example/products/item"

SEA_CREATURES = (
    "Instant Ocean Pals Hatching Kit. Grow your own pets! Just add water and watch the tiny sea creatures hatch in "
    "24 hours. Includes a packet of live brine shrimp eggs, food and a tank. We ship the eggs by mail worldwide. "
    "Great gift for kids, fun for a few weeks."
)
STEEL_BOTTLE = (
    "Trailmark Reusable Water Bottle, 750 ml. Double-walled 18/8 stainless steel, keeps drinks cold for 24 hours. "
    "Made in Portugal. Dishwasher safe, lifetime warranty, replacement lids sold separately."
)
FAST_FASHION = (
    "Summer Breeze Crop Top - only $4.99! New styles every day. Trendy ruffle top in 12 colors, one size fits most. "
    "Buy 5 get 1 free."
)
ELECTRONICS = (
    "Voltline USB-C Charger 65 W. Charges a laptop and a phone at once with two USB-C ports. GaN technology, "
    "foldable plug, 1-year warranty."
)


@pytest.fixture(autouse=True)
def fresh_fact_cache() -> None:
    fact_cache.use_store(fact_cache.MemoryStore())


def stub_model(monkeypatch: pytest.MonkeyPatch, answer: PageRead, seen: list[str] | None = None) -> None:
    def answer_it(messages: Any) -> PageRead:
        if seen is not None:
            seen.append(messages[-1].content)
        return answer

    monkeypatch.setattr(read, "read_model", lambda: RunnableLambda(answer_it))


def verdict(text: str, level: int = 0, **collected: Any) -> dict[str, Any]:
    key = levels.KEYS[level]
    risk = {
        "level": level,
        "key": key,
        "label": levels.level_copy()["labels"][key],
        "explanation": "",
        "source": "band",
    }
    kept = Collected.model_validate({"read_text": text, "read_key": read.key(text) if text else "", **collected})
    return {"risk": risk, "addons_collected": kept.model_dump()}


async def results(text: str, addons: list[Any], level: int = 0, **collected: Any) -> dict[str, Any]:
    out = await for_request(verdict(text, level, **collected), addons, URL)
    return out


def by_addon(out: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["addon"]: r for r in out["addons"]["results"]}


# ── The page read's findings, per kind of product ────────────────────────────────────────────────────────────────────


async def test_live_animals_by_mail_get_ethics_2_and_environment_2(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    stub_model(
        monkeypatch,
        PageRead(
            product="a live brine shrimp hatching kit",
            can_judge=True,
            concerns=[
                Concern(kind="invasive_risk", quote="a packet of live brine shrimp eggs"),
                Concern(kind="short_lived_novelty", quote="fun for a few weeks"),
                Concern(kind="live_animals_by_mail", quote="We ship the eggs by mail worldwide"),
            ],
        ),
        seen,
    )
    out = await results(SEA_CREATURES, ["environment", "ethics"], level=1)
    env, ethics = by_addon(out)["environment"], by_addon(out)["ethics"]
    assert env["level"] == 2 and env["label"] == "Serious environmental concerns"
    assert env["because"] == ["invasive_risk"]
    assert env["explanation"] == (
        'Sells live animals or plants that could spread in the wild if released. The page says: "a packet of live '
        'brine shrimp eggs"'
    )
    assert [f["type"] for f in env["findings"]] == ["invasive_risk", "short_lived_novelty"]
    assert ethics["level"] == 2 and ethics["label"] == "Serious ethical concerns about what's sold"
    assert ethics["explanation"] == (
        'Sells live animals (or their eggs) sent by mail. The page says: "We ship the eggs by mail worldwide"'
    )
    assert out["risk"]["level"] == 2 and out["risk"]["label"] == "Level 2 · Raised for Environment and Ethics"
    # One call for both add-ons, with the page wrapped as untrusted data.
    assert len(seen) == 1 and seen[0].startswith("<untrusted_page>") and "brine shrimp" in seen[0]
    for f in env["findings"] + ethics["findings"]:
        assert f["source"] == read.SOURCE and f["date"]


async def test_a_reusable_steel_bottle_looked_and_found_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_model(monkeypatch, PageRead(product="a reusable steel water bottle", can_judge=True))
    out = await results(STEEL_BOTTLE, ["environment", "ethics"])
    for result in by_addon(out).values():
        assert result["level"] == 0 and not result["findings"]
    assert by_addon(out)["environment"]["label"] == "No environmental concerns found"
    assert by_addon(out)["ethics"]["label"] == "No ethical concerns found"
    assert out["risk"]["level"] == 0 and "raised_by" not in out["risk"]


async def test_a_fast_fashion_top_without_materials_gets_environment_1(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_model(
        monkeypatch,
        PageRead(
            product="a cheap crop top",
            can_judge=True,
            concerns=[Concern(kind="key_facts_missing", quote="Trendy ruffle top in 12 colors")],
        ),
    )
    out = await results(FAST_FASHION, ["environment"])
    [env] = out["addons"]["results"]
    assert env["level"] == 1 and env["label"] == "Some environmental concerns"
    assert env["explanation"] == (
        "The page doesn't say what this is made of or where it is made. It describes it as: \"Trendy ruffle top in "
        '12 colors"'
    )


async def test_the_rules_own_missing_materials_finding_is_not_said_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_model(
        monkeypatch,
        PageRead(can_judge=True, concerns=[Concern(kind="key_facts_missing", quote="Trendy ruffle top")]),
    )
    rule = {
        "addon": "environment",
        "area": "materials",
        "type": "materials_missing",
        "effect": "concern",
        "text": "The page doesn't give this clothing's fiber composition.",
        "source": "The page itself",
    }
    out = await results(FAST_FASHION, ["environment"], findings=[rule])
    assert [f["type"] for f in out["addons"]["results"][0]["findings"]] == ["materials_missing"]


async def test_a_plain_electronics_item_has_no_concerns(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_model(monkeypatch, PageRead(product="a USB-C charger", can_judge=True))
    out = await results(ELECTRONICS, ["environment", "ethics"])
    assert [r["level"] for r in out["addons"]["results"]] == [0, 0]


# ── What the read never does ─────────────────────────────────────────────────────────────────────────────────────────


async def test_a_quote_that_isnt_on_the_page_counts_for_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_model(
        monkeypatch,
        PageRead(can_judge=True, concerns=[Concern(kind="animal_testing", quote="tested on rabbits in our lab")]),
    )
    out = await results(ELECTRONICS, ["ethics"])
    assert out["addons"]["results"][0]["level"] == 0


def test_the_read_never_sets_level_3_or_4() -> None:
    assert {FINDING_LEVELS[kind] for kind in read.KINDS} <= {1, 2}


async def test_a_page_that_gives_nothing_to_judge_is_not_enough_data(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_model(monkeypatch, PageRead(can_judge=False))
    out = await results("Please sign in to continue. Forgot your password?", ["environment", "ethics"])
    assert [r["level"] for r in out["addons"]["results"]] == [None, None]
    assert out["addons"]["results"][0]["label"] == "Not enough data"


async def test_only_the_turned_on_add_on_is_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_model(
        monkeypatch,
        PageRead(
            can_judge=True,
            concerns=[
                Concern(kind="invasive_risk", quote="live brine shrimp eggs"),
                Concern(kind="live_animals_by_mail", quote="We ship the eggs by mail"),
            ],
        ),
    )
    out = await results(SEA_CREATURES, ["ethics"])
    [ethics] = out["addons"]["results"]
    assert [f["type"] for f in ethics["findings"]] == ["live_animals_by_mail"]


async def test_no_call_without_environment_or_ethics_or_with_the_read_off(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    stub_model(monkeypatch, PageRead(can_judge=True), seen)
    await results(SEA_CREATURES, ["data"])
    monkeypatch.setattr(read.settings, "addons_page_read", False)
    await results(SEA_CREATURES, ["environment"])
    assert seen == []


async def test_read_once_per_page_text_and_found_again_without_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    stub_model(
        monkeypatch,
        PageRead(can_judge=True, concerns=[Concern(kind="live_animals_by_mail", quote="We ship the eggs by mail")]),
        seen,
    )
    await results(SEA_CREATURES, ["environment"])
    again = await results(SEA_CREATURES, ["ethics"])
    # A stored answer keeps the key, not the text: a read already made is found by it, and none is made without it.
    stored = verdict("", read_key=read.key(SEA_CREATURES))
    from_store = await for_request(stored, ["ethics"], URL)
    unknown = await for_request(verdict("", read_key=read.key("another page")), ["ethics"], URL)
    assert len(seen) == 1
    assert by_addon(again)["ethics"]["level"] == by_addon(from_store)["ethics"]["level"] == 2
    assert by_addon(unknown)["ethics"]["level"] is None


async def test_a_failing_model_is_no_finding(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_: Any) -> PageRead:
        raise RuntimeError("provider down")

    monkeypatch.setattr(read, "read_model", lambda: RunnableLambda(broken))
    out = await results(SEA_CREATURES, ["environment"])
    assert out["addons"]["results"][0]["level"] is None


async def test_every_deep_check_keeps_the_product_text_for_the_read() -> None:
    facts = PageFacts(url=URL, title="Instant Ocean Pals Hatching Kit")
    collected = await collect({"facts": facts, "cleaned_content": SEA_CREATURES})
    assert collected.read_text.startswith("Instant Ocean Pals Hatching Kit")
    assert "brine shrimp eggs" in collected.read_text
    assert collected.read_key == read.key(collected.read_text)


async def test_a_quote_joined_with_an_ellipsis_counts_when_every_part_is_on_the_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_model(
        monkeypatch,
        PageRead(
            can_judge=True,
            concerns=[
                Concern(kind="live_animals_by_mail", quote="live brine shrimp eggs... We ship the eggs by mail"),
                Concern(kind="invasive_risk", quote="live brine shrimp eggs... released into the river"),
            ],
        ),
    )
    out = await results(SEA_CREATURES, ["environment", "ethics"])
    assert by_addon(out)["ethics"]["level"] == 2
    assert by_addon(out)["environment"]["level"] == 0


async def test_shipped_far_counts_only_with_a_distance_word(monkeypatch: pytest.MonkeyPatch) -> None:
    page = (
        "Live Tropical Shrimp Starter Pack. Shipped by mail in a padded envelope. Our shrimp are imported from "
        "overseas breeders every week."
    )

    def concern(quote: str) -> PageRead:
        return PageRead(can_judge=True, concerns=[Concern(kind="live_or_perishable_shipped_far", quote=quote)])

    stub_model(monkeypatch, concern("Shipped by mail in a padded envelope"))
    near = await results(page, ["environment"])
    fact_cache.use_store(fact_cache.MemoryStore())
    stub_model(monkeypatch, concern("imported from overseas breeders"))
    far = await results(page, ["environment"])
    assert near["addons"]["results"][0]["findings"] == []
    assert [f["type"] for f in far["addons"]["results"][0]["findings"]] == ["live_or_perishable_shipped_far"]
