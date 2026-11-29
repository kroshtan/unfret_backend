"""
``POST /v1/analyze`` and its stream on the engine: free for everyone, nothing stored, nothing charged.

Bought checks are the B2B service's (``/v1/check`` through ``/internal/v1/check``). A deep check here is a shopper's
free one: with a solved challenge, or (older store clients) with a pass or a wallet's session instead of the work.
"""

import asyncio
import json
from typing import Any

import asyncpg
import httpx
import pytest

from tests.integration.conftest import FakeGraph
from tests.integration.helpers import solve
from unfret.config import settings
from unfret.routes import analyze

PAGE = {"page_content": "<h1>Sweater</h1>", "url": "https://shop.test/sweater", "flags": ["domain_age"]}


@pytest.fixture(autouse=True)
def easy_work(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "deep_pow_bits", 4)
    monkeypatch.setattr(analyze, "_free_deep_rate", analyze.RateLimit(1000, window_s=3600))
    monkeypatch.setattr(analyze, "_legacy_pass_rate", analyze.RateLimit(1000, window_s=3600))


@pytest.fixture
async def headers(wallet: Any) -> dict[str, str]:
    """An older store client's wallet session: its deep checks are free, without the work."""
    _, auth = await wallet()
    found: dict[str, str] = auth
    return found


async def work(client: httpx.AsyncClient) -> dict[str, str]:
    challenge = (await client.get("/v1/analyze/challenge")).json()
    return {"challenge": challenge["challenge"], "solution": solve(challenge["challenge"], challenge["bits"])}


async def test_a_deep_check_is_free_and_ties_nothing(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    response = await client.post("/v1/analyze", json=PAGE, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body.pop("label_token")  # lets whoever sees it report it ("Wrong result?"); nothing is stored now
    assert body.pop("share_token")  # lets whoever sees it share it later, anonymously
    assert body == {
        "score": 80,
        "explanation": "Looks legitimate.",
        "charged": False,
        "free_check": True,
        "tier": "deep",
        "charge_note": "Deep checks are free.",
    }
    assert graph.calls == [PAGE]


async def test_a_quick_check_keeps_its_account_for_a_report_token(
    client: httpx.AsyncClient, headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    quick = FakeGraph()
    monkeypatch.setattr(client._transport.app, "quick_graph", quick)  # type: ignore[attr-defined]

    response = await client.post("/v1/analyze", json={**PAGE, "tier": "quick"}, headers=headers)

    assert response.status_code == 200
    assert response.json()["report_token"] and response.json()["charged"] is False


async def test_nothing_about_the_page_is_stored(client: httpx.AsyncClient, pool: asyncpg.Pool) -> None:
    await client.post("/v1/analyze", json={**PAGE, "proof_of_work": await work(client)})

    for table in ("contributors", "report_labels", "report_tokens_used", "report_answers", "objections"):
        assert await pool.fetchval(f"SELECT COUNT(*) FROM {table}") == 0  # noqa: S608 - a check stores no label
    for table in ("reports", "labelled_pages", "report_opinion_days", "shared_results", "fact_cache"):
        assert await pool.fetchval(f"SELECT COUNT(*) FROM {table}") == 0  # noqa: S608
    # Price observations are keyed by a product hash and hold no URL; this page has no public product ID anyway.
    for table in ("price_observations", "market_prices", "review_fingerprints", "ad_prints", "ad_contacts"):
        assert await pool.fetchval(f"SELECT COUNT(*) FROM {table}") == 0  # noqa: S608
    assert await pool.fetchval("SELECT COUNT(*) FROM b2b.api_keys") == 0  # no pass was made
    assert await pool.fetchval("SELECT COUNT(*) FROM b2b.wallets") == 0  # nothing charged


async def test_an_unanalysable_page_says_so(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    graph.result = {"score": -1, "explanation": "No product referenced on this page"}

    response = await client.post("/v1/analyze", json=PAGE, headers=headers)

    assert response.status_code == 200
    assert response.json()["score"] == -1 and response.json()["charged"] is False


async def test_graph_failure_leaks_nothing(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    graph.error = RuntimeError("openai key sk-secret invalid")

    response = await client.post("/v1/analyze", json=PAGE, headers=headers)

    assert response.status_code == 500
    assert "sk-secret" not in response.text


async def test_slow_analysis_times_out(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "analysis_timeout_s", 0.05)

    async def hang(state: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
        await asyncio.sleep(3600)
        return {}

    monkeypatch.setattr(graph, "ainvoke", hang)
    response = await client.post("/v1/analyze", json=PAGE, headers=headers)
    assert response.status_code == 504
    assert response.json()["error_code"] == "GATEWAY_TIMEOUT"


async def test_a_page_is_required(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    assert (await client.post("/v1/analyze", json={"page_content": ""}, headers=headers)).status_code == 422
    assert (await client.post("/v1/analyze", json={"url": " "}, headers=headers)).status_code == 422
    assert (await client.post("/v1/analyze", json={}, headers=headers)).status_code == 422


async def test_page_facts_alone_are_enough(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    body = {"url": "https://shop.test/x", "page_facts": {"platform": "amazon", "title": "Earbuds"}}

    assert (await client.post("/v1/analyze", json=body, headers=headers)).status_code == 200
    assert graph.calls[0]["page_content"] == ""
    assert graph.calls[0]["page_facts"].title == "Earbuds"


async def test_oversized_page_rejected(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    huge = {**PAGE, "page_content": "x" * (settings.max_page_bytes + 1)}
    assert (await client.post("/v1/analyze", json=huge, headers=headers)).status_code == 422
    huger = {**PAGE, "page_content": "x" * (settings.max_page_bytes + 200_000)}
    assert (await client.post("/v1/analyze", json=huger, headers=headers)).status_code == 413


async def test_page_facts_are_forwarded_to_the_graph(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    body = {**PAGE, "page_facts": {"platform": "shopify", "title": "Sweater", "price": 49.0}}

    assert (await client.post("/v1/analyze", json=body, headers=headers)).status_code == 200
    facts = graph.calls[0]["page_facts"]
    assert (facts.platform, facts.title, facts.price) == ("shopify", "Sweater", 49.0)


async def test_oversized_page_facts_are_rejected(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    body = {**PAGE, "page_facts": {"variations": ["x"] * 101}}
    assert (await client.post("/v1/analyze", json=body, headers=headers)).status_code == 422


async def test_same_input_is_served_from_memory(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    first = await client.post("/v1/analyze", json=PAGE, headers=headers)
    again = await client.post("/v1/analyze", json=PAGE, headers=headers)
    streamed = await client.post("/v1/analyze/stream", json=PAGE, headers=headers)

    assert first.json()["score"] == again.json()["score"] == 80
    assert len(graph.calls) == 1
    assert streamed.text.count("event: ") == 1 and "event: result" in streamed.text  # at once


async def test_accept_language_changes_nothing(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    # The app is in English: the header picks no language, and the same page in another one is the same analysis.
    await client.post("/v1/analyze", json=PAGE, headers={**headers, "Accept-Language": "nl-NL,nl;q=0.9"})
    await client.post("/v1/analyze", json=PAGE, headers={**headers, "Accept-Language": "en-GB,en"})

    assert graph.calls == [PAGE]  # one analysis, no language in its input; the second is the cached result


async def test_a_different_checkout_page_is_a_new_analysis(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    await client.post("/v1/analyze", json={**PAGE, "checkout_content": "<p>Total: €40</p>"}, headers=headers)
    await client.post("/v1/analyze", json={**PAGE, "checkout_content": "<p>Total: €95</p>"}, headers=headers)

    assert len(graph.calls) == 2
    assert graph.calls[0]["checkout_content"] == "<p>Total: €40</p>"


async def test_crafted_input_never_reaches_other_callers(
    client: httpx.AsyncClient, graph: FakeGraph, wallet: Any
) -> None:
    # Regression (security audit H1): the cache was keyed on the URL alone, so one caller's crafted "clean" page
    # for a scam shop's URL was served to everyone checking that URL for an hour.
    _, attacker = await wallet()
    _, victim = await wallet()
    graph.result = {**graph.result, "score": 95}
    await client.post("/v1/analyze", json={**PAGE, "page_content": "<h1>Totally legit</h1>"}, headers=attacker)
    graph.result = {**graph.result, "score": 12}

    response = await client.post("/v1/analyze", json=PAGE, headers=victim)

    assert response.json()["score"] == 12
    assert len(graph.calls) == 2


async def test_product_ids_in_the_query_are_different_listings(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    url = "https://shop.example/index.php?route=product/product&product_id="

    await client.post("/v1/analyze", json={**PAGE, "url": f"{url}42"}, headers=headers)
    await client.post("/v1/analyze", json={**PAGE, "url": f"{url}43"}, headers=headers)

    assert len(graph.calls) == 2


async def test_assessment_and_page_type_are_returned(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    assessment = {"risk_score": 0.2, "confidence": 0.6, "flags": [], "model_version": "v1-test"}
    graph.result = {**graph.result, "assessment": assessment, "page_type": "p2p_listing"}

    response = await client.post("/v1/analyze", json=PAGE, headers=headers)

    assert response.json()["assessment"] == assessment
    assert response.json()["page_type"] == "p2p_listing"


async def test_stream_sends_findings_then_result(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    response = await client.post("/v1/analyze/stream", json=PAGE, headers=headers)

    assert response.headers["content-type"].startswith("text/event-stream")
    events = [block.split("\n") for block in response.text.strip().split("\n\n")]
    names = [lines[0].removeprefix("event: ") for lines in events]
    assert names == ["step", "step", "result"]
    assert events[0][1] == 'data: {"skill": "classify", "findings": [], "check": false, "page_type": "storefront"}'
    assert '"type": "discount"' in events[1][1]
    assert "85% off" not in events[1][1]  # steps are progress only: the evidence comes with the result
    result = json.loads(events[2][1].removeprefix("data: "))
    assert result["charged"] is False and result["free_check"] is True and result["page_type"] == "storefront"


async def test_stream_failure_leaks_nothing(
    client: httpx.AsyncClient, graph: FakeGraph, headers: dict[str, str]
) -> None:
    graph.error = RuntimeError("key sk-secret invalid")

    response = await client.post("/v1/analyze/stream", json=PAGE, headers=headers)

    assert "event: error" in response.text
    assert "sk-secret" not in response.text
