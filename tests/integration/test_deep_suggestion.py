"""A quick result's suggestion of a deep check, priced for whoever asks: the cached result keeps no caller's price."""

from typing import Any

import httpx
import pytest

from tests.integration.conftest import FakeGraph
from tests.integration.helpers import PAGE, bearer
from tests.unit.test_card import state, verdict
from unfret import card
from unfret.facts import PageFacts
from unfret.graph import SKILLS
from unfret.main import app
from unfret.routes import analyze
from unfret.verdict import skills_for

QUICK = {**PAGE, "tier": "quick"}
FACTS = PageFacts(title="Sweater", price=29.0, image_urls=["https://shop.test/s.jpg"])


@pytest.fixture(autouse=True)
def easy_work(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analyze, "_quick_rate", analyze.RateLimit(1000))


def quick_result(band: str) -> dict[str, Any]:
    reasons = () if band == "reliable" else ("big_discount",)
    out = card.complete(verdict(band, reasons), state({}, facts=FACTS), available=skills_for("quick", SKILLS),
                        applicable=SKILLS)  # fmt: skip
    assessment = {"risk_score": 0.6, "confidence": 0.7, "flags": [], "model_version": "v1-quick-test"}
    return {"score": 60, "explanation": "A quick look.", "page_type": "storefront", "verdict": out,
            "assessment": assessment}  # fmt: skip


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> FakeGraph:
    graph = FakeGraph()
    graph.result = quick_result("careful")
    monkeypatch.setattr(app, "quick_graph", graph)
    return graph


def offer(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()["verdict"]["deep_check"]
    return found


async def test_the_suggestion_says_what_a_deep_check_costs_each_caller(
    client: httpx.AsyncClient, make_pass: Any, quick: FakeGraph
) -> None:
    anonymous = offer(await client.post("/v1/analyze", json=QUICK))
    assert anonymous["suggested"] and anonymous["reason"] == "on_the_fence"
    assert anonymous["text"].startswith("A deep check also looks at how old this shop is")
    assert (anonymous["cost"], anonymous["action"], anonymous["action_label"]) == (
        "Deep checks are free.", "run_deep", "Run a deep check"
    )  # fmt: skip

    token, _ = await make_pass()  # an older store client's pass: its deep check is a shopper's free one too
    with_pass = offer(await client.post("/v1/analyze", json=QUICK, headers=bearer(token)))
    assert (with_pass["cost"], with_pass["action"]) == ("Deep checks are free.", "run_deep")
    assert len(quick.calls) == 1  # one analysis, from the cache after that, each priced for its own caller


async def test_no_price_and_no_button_without_a_suggestion(client: httpx.AsyncClient, quick: FakeGraph) -> None:
    quick.result = quick_result("junk_or_scam")
    serious = offer(await client.post("/v1/analyze", json=QUICK))
    assert serious == card.DeepCheck(suggested=False, reason="serious_concerns").model_dump(exclude_none=True)
