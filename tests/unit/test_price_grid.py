"""The reductions on a shop page's items: the same cut on all, cuts of 80% or more, prices that look computed."""

import asyncio
from typing import Any

from unfret.facts import PageFacts
from unfret.graph.skills.price_grid import PriceGridSkill, reductions


def _run(text: str) -> dict[str, Any]:
    state = {"cleaned_content": text, "facts": PageFacts(), "page_type": "storefront", "url": ""}
    return asyncio.run(PriceGridSkill().run(state))  # type: ignore[arg-type]


def _types(text: str) -> list[str]:
    return [f.type for f in _run(text)["findings"]]


def test_only_pairs_the_page_confirms_count() -> None:
    text = "Vest €234.15 €325.99 Save 28% Jacket €261.26 €358.45 -27% Bag €20 €40 Free shipping over €50 €99"
    found = reductions(text)
    assert [(r.price, r.was, r.pct) for r in found] == [(234.15, 325.99, 28), (261.26, 358.45, 27)]


def test_the_same_cut_on_nearly_every_item() -> None:
    items = " ".join(f"Item {i} $ {10 + i}.99 $ {(10 + i) * 2 + 1}.98 50% off" for i in range(5))
    assert _types(items) == ["uniform_discount"]
    evidence = _run(items)["findings"][0].evidence
    assert evidence == "5 of the 5 reduced items on the page are reduced by exactly 50%."
    # Different cuts are an ordinary sale.
    mixed = "A €10.00 €20.00 -50% B €15.00 €20.00 -25% C €9.00 €10.00 -10% D €30.00 €40.00 -25%"
    assert "uniform_discount" not in _types(mixed)


def test_was_prices_five_times_the_price() -> None:
    text = "Boot €28.00 €140.00 -80% Shoe €29.00 €145.00 -80% Sandal €18.00 €90.00 -80% Cap €9.00 €10.00 -10%"
    found = _run(text)["findings"]
    deep = next(f for f in found if f.type == "inflated_reference")
    assert deep.evidence.startswith("3 items are reduced by 80% or more, such as 28.00 instead of 140.00 (80% off)")


def test_prices_that_look_computed() -> None:
    text = "A €185.55 €234.31 Save 21% B €199.76 €269.38 Save 26% C €273.43 €376.57 Save 27%"
    assert "computed_prices" in _types(text)
    chosen = "A €189.95 €239.99 Save 21% B €199.99 €269.95 Save 26% C €279.00 €379.00 Save 26%"
    assert "computed_prices" not in _types(chosen)


def test_nothing_reduced() -> None:
    out = _run("A plain shop page with €12.99 prices.")
    assert out["findings"] == [] and out["features"]["price_grid.reduced_items"] == 0.0
