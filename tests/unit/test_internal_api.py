"""The engine's internal API for the B2B service (/internal/v1/*): auth, funding, the meter and the semaphore."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from unfret import spend
from unfret.config import settings
from unfret.main import app
from unfret.routes import internal

TOKEN = "internal-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BODY = {"url": "https://shop.test/p/1", "page_content": "<h1>Earbuds</h1>", "tier": "deep", "policy": "balanced"}
SNAPSHOT = Path(__file__).parents[1] / "snapshots" / "internal-openapi.json"


class MeteredGraph:
    """A graph whose analysis makes one metered LLM call, and sees whether it ran as paid."""

    def __init__(self) -> None:
        self.paid: list[bool] = []
        self.score = 25
        self.gate: asyncio.Event | None = None

    async def ainvoke(self, state: dict[str, Any], config: Any = None) -> dict[str, Any]:
        if self.gate is not None:
            await self.gate.wait()
        self.paid.append(spend._paid.get())
        spend.record(settings.llm_model, 1_000_000, 0)
        return {"score": self.score, "explanation": "x", "skill_results": ["[page_content]\nUnknown brand."]}


@pytest.fixture
def graph() -> MeteredGraph:
    return MeteredGraph()


@pytest.fixture
async def client(graph: MeteredGraph, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setattr(settings, "internal_token", SecretStr(TOKEN))
    monkeypatch.setattr(settings, "llm_prices_eur_per_mtok", f"{settings.llm_model}=1/0")
    monkeypatch.setattr(app, "graph", graph)
    monkeypatch.setattr(app, "quick_graph", graph)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://engine") as c:
        yield c


async def test_off_without_a_token(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "internal_token", SecretStr(""))
    assert (await client.post("/internal/v1/check", json=BODY, headers=AUTH)).status_code == 404


async def test_a_wrong_token_or_one_through_the_edge_is_not_found(client: httpx.AsyncClient) -> None:
    wrong = {"Authorization": "Bearer nope"}
    assert (await client.post("/internal/v1/check", json=BODY, headers=wrong)).status_code == 404
    assert (await client.get("/internal/v1/free")).status_code == 404
    for edge in ({"CF-Connecting-IP": "192.0.2.1"}, {"X-Edge-Peer": "172.64.1.2"}):
        answer = await client.post("/internal/v1/check", json=BODY, headers={**AUTH, **edge})
        assert answer.status_code == 404


async def test_a_paid_check_is_paid_and_metered(client: httpx.AsyncClient, graph: MeteredGraph) -> None:
    answer = await client.post("/internal/v1/check", json={**BODY, "funding": "paid"}, headers=AUTH)
    assert answer.status_code == 200
    data = answer.json()
    assert data["verdict"]["tier"] == "deep"
    assert data["assessed"] is True
    assert data["meter"] == {"llm_micro_eur": 1_000_000, "source": "analysis"}
    assert graph.paid == [True]


async def test_a_developer_free_check_draws_from_the_pool(
    client: httpx.AsyncClient, graph: MeteredGraph, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def open_(*_: Any, **__: Any) -> spend.Standing:
        return spend.Standing(pool_micro_eur=9_000_000, spent_today_micro_eur=0, day_limit_micro_eur=9_000_000)

    monkeypatch.setattr(spend, "standing", open_)
    answer = await client.post("/internal/v1/check", json={**BODY, "funding": "dev_free"}, headers=AUTH)
    assert answer.status_code == 200
    assert graph.paid == [False]


async def test_a_developer_free_check_waits_while_the_pool_is_paused(
    client: httpx.AsyncClient, graph: MeteredGraph, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def paused(*_: Any, **__: Any) -> spend.Standing:
        return spend.Standing(pool_micro_eur=0, spent_today_micro_eur=1, day_limit_micro_eur=1)

    monkeypatch.setattr(spend, "standing", paused)
    answer = await client.post("/internal/v1/check", json={**BODY, "funding": "dev_free"}, headers=AUTH)
    assert answer.status_code == 429
    assert answer.json()["error_code"] == "FREE_CHECKS_PAUSED"
    assert graph.paid == []
    # A paid check runs all the same.
    assert (await client.post("/internal/v1/check", json=BODY, headers=AUTH)).status_code == 200


async def test_an_unassessable_page_says_so(client: httpx.AsyncClient, graph: MeteredGraph) -> None:
    graph.score = -1
    data = (await client.post("/internal/v1/check", json=BODY, headers=AUTH)).json()
    assert data["assessed"] is False


async def test_recall_only_without_a_stored_verdict(client: httpx.AsyncClient, graph: MeteredGraph) -> None:
    body = {"url": BODY["url"], "tier": "deep", "recall_only": True}
    data = (await client.post("/internal/v1/check", json=body, headers=AUTH)).json()
    assert data["verdict"] is None
    assert data["meter"]["source"] == "store"
    assert graph.paid == []


async def test_the_semaphore_turns_away_what_waits_too_long(
    client: httpx.AsyncClient, graph: MeteredGraph, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "internal_max_concurrent_checks", 1)
    monkeypatch.setattr(settings, "internal_check_wait_s", 0.05)
    graph.gate = asyncio.Event()
    first = asyncio.create_task(client.post("/internal/v1/check", json=BODY, headers=AUTH))
    await asyncio.sleep(0.02)
    second = await client.post("/internal/v1/check", json=BODY, headers=AUTH)
    assert second.status_code == 503
    assert second.json()["error_code"] == "ENGINE_BUSY"
    graph.gate.set()
    assert (await first).status_code == 200


async def test_the_page_fetch_reports_an_unreadable_page(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing(*_: Any, **__: Any) -> Any:
        raise OSError("down")

    monkeypatch.setattr(internal, "fetch_public_page", failing)
    answer = await client.post("/internal/v1/pages/fetch", json={"url": BODY["url"]}, headers=AUTH)
    assert answer.status_code == 422
    assert answer.json()["error_code"] == "PAGE_UNAVAILABLE"


async def test_the_free_standing(client: httpx.AsyncClient) -> None:
    data = (await client.get("/internal/v1/free", headers=AUTH)).json()
    assert set(data) == {"paused", "retry_after_s", "deep_checks_left_today", "metadata"}


def test_the_public_document_has_no_internal_paths() -> None:
    assert not [path for path in app.openapi()["paths"] if path.startswith("/internal")]


def internal_document() -> str:
    alone = FastAPI(title="Unfret engine, internal API", version="1")
    alone.include_router(internal.router)
    return json.dumps(alone.openapi(), indent=1, sort_keys=True) + "\n"


def test_the_internal_contract_is_unchanged() -> None:
    """Pinned: the B2B service keeps a copy of this snapshot and tests its client against it."""
    if os.environ.get("UNFRET_UPDATE_SNAPSHOTS"):
        SNAPSHOT.write_text(internal_document())
    assert internal_document() == SNAPSHOT.read_text(), (
        "The internal API changed. If that's intended, rerun with UNFRET_UPDATE_SNAPSHOTS=1, commit "
        "tests/snapshots/internal-openapi.json and copy it into unfret_b2b."
    )
