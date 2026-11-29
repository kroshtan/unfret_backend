"""The engine's lifespan wires what production runs: both graphs, the Postgres stores, the free pool, housekeeping."""

import asyncio
import sys
from typing import Any

import asyncpg
import pytest
from pydantic import SecretStr

from tests.integration.conftest import POSTGRES_URI
from unfret import main
from unfret.ad_store import PostgresAdStore
from unfret.api import UnfretAPI
from unfret.config import Settings
from unfret.db import PostgresFactStore
from unfret.graph import SKILLS, node_names
from unfret.image_store import PostgresImageStore
from unfret.migrations import MIGRATIONS
from unfret.price_store import PostgresPriceStore
from unfret.shop_store import PostgresShopStore
from unfret.verdict import QUICK_SKILLS
from unfret.verdict_store import PostgresVerdictStore

STORES = {
    "unfret.ad_store": PostgresAdStore,
    "unfret.fact_cache": PostgresFactStore,
    "unfret.price_store": PostgresPriceStore,
    "unfret.shop_store": PostgresShopStore,
    "unfret.graph.skills.reverse_image": PostgresImageStore,
    "unfret.verdict_store": PostgresVerdictStore,
}


@pytest.fixture
def started(pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """
    Stub the outside world: the pool is the test database's, and the background jobs only say they started.

    :return: The background jobs started, in order (a job removes itself once cancelled).
    """
    jobs: list[str] = []

    def job(name: str) -> Any:
        async def run(*_: Any, **__: Any) -> None:
            jobs.append(name)
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                jobs.append(f"{name} cancelled")
                raise

        return run

    async def create_pool() -> asyncpg.Pool:
        return await asyncpg.create_pool(POSTGRES_URI)

    monkeypatch.setattr(main, "create_pool", create_pool)
    monkeypatch.setattr(main, "housekeeping", job("housekeeping"))
    monkeypatch.setattr(main.spend, "run_forever", job("spend"))
    for module in STORES:  # put the in-memory stores back afterwards
        monkeypatch.setattr(sys.modules[module], "_store", sys.modules[module]._store)
    return jobs


async def test_lifespan_wires_the_engine(started: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "settings", Settings(_env_file=None, session_secret=SecretStr("s")))  # type: ignore[call-arg]
    api = UnfretAPI()

    async with main.lifespan(api):
        await asyncio.sleep(0)  # let the background jobs start
        assert api.db_pool is not None and api.graph is not None and api.quick_graph is not None
        every_skill = {s.name for s in SKILLS}
        assert every_skill <= node_names(api.graph)  # the deep tier and /v1/analyze: every skill
        assert node_names(api.quick_graph) & every_skill == QUICK_SKILLS  # the quick tier: its skills only
        assert await api.db_pool.fetchval("SELECT COUNT(*) FROM schema_migrations") == len(MIGRATIONS)
        for module, store in STORES.items():
            assert isinstance(sys.modules[module]._store, store), module
        assert sorted(started) == ["housekeeping", "spend"]  # no payment work: that is the B2B service's
        db_pool = api.db_pool

    assert sorted(started) == ["housekeeping", "housekeeping cancelled", "spend", "spend cancelled"]
    assert db_pool.is_closing()


async def test_housekeeping_runs_every_job_even_when_one_fails(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []

    async def failing(*_: Any) -> None:
        ran.append("reports")
        raise RuntimeError("boom")

    async def fine(name: str) -> None:
        ran.append(name)

    monkeypatch.setattr(main.reports, "expire", failing)
    monkeypatch.setattr(main.shares, "purge", lambda *_: fine("shares"))
    monkeypatch.setattr(main.objections, "purge", lambda *_: fine("objections"))

    task = asyncio.create_task(main.housekeeping(pool, interval_s=0))
    while ran.count("reports") < 2:  # two rounds
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert ran[:3] == ["reports", "shares", "objections"]
