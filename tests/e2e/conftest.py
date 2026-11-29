"""
Fixtures of the engine's dev sweep: the target (refused if it is production) and this run's marker.

Nothing here runs unless the sweep is selected (``pytest -m e2e tests/e2e``; ``make e2e``): the default test run
neither collects ``tests/e2e`` (``testpaths``) nor selects the marker (``addopts``).
"""

from collections.abc import AsyncIterator, Generator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio

from tests.e2e.helpers import E2EConfig, E2EConfigError, refuse_production, run_nonce


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Generator[None, Any]:
    """With ``UNFRET_E2E_NO_SKIP`` (the production gate), a skipped part of the sweep fails it instead."""
    outcome = yield
    report = outcome.get_result()
    if report.skipped and "e2e" in item.keywords and E2EConfig.from_env().no_skip:
        report.outcome = "failed"
        report.longrepr = f"skipped, but UNFRET_E2E_NO_SKIP is set: {report.longrepr}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@dataclass(frozen=True)
class Target:
    """The deployment under test, as it described itself before the sweep started."""

    health: dict[str, Any]
    fixture_ref: str  # the commit the fixture pages are served from
    nonce: str  # this run's marker in every fixture URL
    started_at: datetime


@pytest.fixture(scope="session")
def config() -> E2EConfig:
    config = E2EConfig.from_env()
    try:
        refuse_production(config.base_url)
    except E2EConfigError as exc:
        pytest.exit(str(exc), returncode=3)
    return config


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def api(config: E2EConfig) -> AsyncIterator[httpx.AsyncClient]:
    # Analyses answer within analysis_timeout_s (90 s).
    timeout = httpx.Timeout(150, connect=15)
    async with httpx.AsyncClient(base_url=config.base_url, timeout=timeout, headers={"User-Agent": "unfret-e2e"}) as c:
        yield c


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def target(api: httpx.AsyncClient, config: E2EConfig) -> Target:
    """Check the commit and pick the fixtures' commit, before anything runs."""
    started = datetime.now(UTC) - timedelta(seconds=30)  # some slack for the server's clock
    health = (await api.get("/v1/health")).json()
    commit = health.get("commit") or ""
    if config.expected_commit and commit != config.expected_commit:
        pytest.fail(f"{config.base_url} runs commit {commit or 'unknown'}, not {config.expected_commit}")
    ref = config.fixture_ref or commit
    if not ref:
        pytest.fail(f"{config.base_url} reports no commit; set UNFRET_E2E_FIXTURE_REF to a pushed commit")
    return Target(health, ref, run_nonce(), started)
