"""The content read's "generic brand": only for a brand name the page writes, never for a missing brand field."""

from typing import Any

import pytest
from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableLambda

from unfret.facts import PageFacts
from unfret.graph.skills import content
from unfret.graph.skills.content import ContentSkill

# Made-up shops and addresses; a well-known brand name only in a neutral, made-up page.
URL = "https://www.acmebricks.example/de-de/product/made-up-keyring-000001?ref=abc"
TEXT = "LEGO® Schlüsselanhänger mit 2x4 Stein. Ein Klassiker für deinen Schlüsselbund."


def _answer(**signals: Any) -> content._Signals:
    base: dict[str, Any] = {
        "scam_copy": 0.0,
        "generic_product": 0.0,
        "brand_recognized": False,
        "implausible_claims": 0.0,
        "missing_trust_info": 0.0,
        "addresses_the_reader_ai": False,
    }
    return content._Signals(**(base | signals))


async def _read(
    monkeypatch: pytest.MonkeyPatch, answer: content._Signals, *, brand: str = "", text: str = TEXT, url: str = URL
) -> tuple[dict[str, Any], str]:
    prompts: list[list[BaseMessage]] = []

    def read(messages: list[BaseMessage]) -> content._Signals:
        prompts.append(messages)
        return answer

    monkeypatch.setattr(content, "get_structured_llm", lambda schema, **_: RunnableLambda(read))
    state: Any = {
        "facts": PageFacts(title="Schlüsselanhänger mit 2x4 Stein", brand=brand),
        "cleaned_content": text,
        "page_type": "storefront",
        "url": url,
    }
    out = await ContentSkill().run(state)
    return out["features"], str(prompts[0][1].content)


async def test_a_missing_brand_field_is_not_called_unknown_and_the_shop_domain_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, prompt = await _read(monkeypatch, _answer())
    assert "Brand: unknown" not in prompt
    assert "Brand: (no brand field)" in prompt
    assert "Shop domain: acmebricks.example" in prompt
    assert "made-up-keyring" not in prompt and "ref=abc" not in prompt  # the domain only, never the page address


async def test_generic_brand_without_a_quoted_brand_name_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    # What the read answered for well-known brands' own shops when told "Brand: unknown".
    for quote in ("", "unknown", "(no brand field)", "Zorblax"):  # nothing, the header's words, a name not on the page
        features, _ = await _read(monkeypatch, _answer(generic_brand=1.0, brand_quote=quote))
        assert features["content.generic_brand"] == 0.0, quote


async def test_generic_brand_with_the_page_s_own_brand_name_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "QWZUNO 12 in 1 phone holder car mount bike mount desk stand for all phones"
    features, _ = await _read(
        monkeypatch, _answer(generic_brand=0.9, brand_quote='"Qwzuno"'), text=text, url="https://qwzuno.example/p/1"
    )
    assert features["content.generic_brand"] == 0.9  # quoted from the page (case aside)
    generic, _ = await _read(
        monkeypatch, _answer(generic_brand=0.8, brand_quote="Generic"), brand="Generic", text=text
    )
    assert generic["content.generic_brand"] == 0.8  # "Generic" in the brand field is a brand line, and generic


async def test_a_private_ad_gets_no_shop_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[list[BaseMessage]] = []

    def read(messages: list[BaseMessage]) -> content._AdSignals:
        prompts.append(messages)
        return content._AdSignals(**_answer().model_dump())

    monkeypatch.setattr(content, "get_structured_llm", lambda schema, **_: RunnableLambda(read))
    state: Any = {
        "facts": PageFacts(title="Bike"),
        "cleaned_content": "Used bike, pickup only.",
        "page_type": "p2p_listing",
        "url": "https://classifieds.example/ad/123",
    }
    await ContentSkill().run(state)
    assert "Shop domain" not in str(prompts[0][1].content)


async def test_with_no_brand_field_the_shop_s_own_name_is_the_brand(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "Phone holder 12 in 1, car mount, bike mount, desk stand. Free shipping worldwide."
    url = "https://www.qwzuno-store.example/products/holder"
    features, _ = await _read(
        monkeypatch, _answer(generic_brand=0.9, brand_quote="qwzuno-store.example"), url=url, text=text
    )
    assert "with no brand field, it is the shop's own name" in content._SYSTEM
    assert features["content.generic_brand"] == 0.9  # the shop domain the header gives counts as quoted


async def test_a_corpus_run_without_the_address_still_names_the_shop_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    from evals.run import shop_domain  # noqa: PLC0415

    assert shop_domain("https://www.acmebricks.example/de-de/product/1?ref=abc") == "acmebricks.example"
    assert shop_domain(None) == shop_domain("") == ""
    prompts: list[list[BaseMessage]] = []

    def read(messages: list[BaseMessage]) -> content._Signals:
        prompts.append(messages)
        return _answer()

    monkeypatch.setattr(content, "get_structured_llm", lambda schema, **_: RunnableLambda(read))
    state: Any = {
        "facts": PageFacts(title="Keyring"),
        "cleaned_content": TEXT,
        "page_type": "storefront",
        "url": "",
        "shop_domain": "acmebricks.example",
    }
    await ContentSkill().run(state)
    assert "Shop domain: acmebricks.example" in str(prompts[0][1].content)
