import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import asyncpg
import httpx
import pytest
from pydantic import SecretStr

from tests.conftest import unavailable
from unfret import result_cache
from unfret.config import settings
from unfret.db import init_db
from unfret.graph.state import Finding
from unfret.main import app

POSTGRES_URI = os.getenv("UNFRET_TEST_POSTGRES_URI")
SESSION_SECRET = "test-session-secret"
# Every table any migration creates (plus the pre-migration ones), dropped before each test.
DROP_ALL = (
    # The B2B service's tables live in schema b2b once migration 51 moved them.
    "DROP SCHEMA IF EXISTS b2b CASCADE; "
    "DROP TABLE IF EXISTS analyze_log, accounts, wallets, scan_cursor, fact_cache, usage_counters, "
    "price_observations, shop_links, shops, api_keys, fiat_payments, fiat_checkouts, report_votes, "
    "report_quota, reports, labelled_pages, vat_quotes, crypto_sales, image_prints, listing_verdicts, "
    "showcase_cases, shared_results, invites, intro_codes, market_prices, review_fingerprints, ad_prints, "
    "ad_contacts, x402_audit_cursor, x402_audit_flags, affiliates, bonus_codes, affiliate_passes, "
    "affiliate_earnings, affiliate_reversals, affiliate_payouts, objections, report_opinion_days, oauth_codes, "
    "oauth_spent_refresh, oauth_grants, oauth_clients, usage_events, uptime_probes, crowd_answers, crowd_tokens_used, "
    "crowd_labels, report_answers, report_tokens_used, report_labels, contributors, llm_spend, llm_spend_days, "
    "free_pool, free_pool_donations, free_pool_topups, scarcity_claims, schema_migrations "
    "CASCADE"
)


class FakeGraph:
    """Stand-in for the compiled LangGraph so API tests never call an LLM."""

    def __init__(self) -> None:
        self.result: dict[str, Any] = {"score": 80, "explanation": "Looks legitimate.", "skill_results": []}
        self.error: Exception | None = None
        self.calls: list[dict[str, Any]] = []

    async def ainvoke(self, state: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
        self.calls.append(state)
        if self.error:
            raise self.error
        return self.result

    async def astream(
        self,
        state: dict[str, Any],
        config: dict[str, Any] | None = None,
        stream_mode: str = "updates",
        subgraphs: bool = False,
    ) -> AsyncIterator[tuple[tuple[str, ...], dict[str, Any]]]:
        # As the real graph streams with subgraphs=True: (namespace, update); the skills run in a class subgraph.
        assert subgraphs
        self.calls.append(state)
        product = ("product:1",)
        yield (), {"classify": {"page_type": "storefront"}}
        yield product, {"listing": {"findings": [Finding(skill="listing", type="discount", evidence="85% off.")]}}
        if self.error:
            raise self.error
        result = {"score": self.result["score"], "explanation": self.result["explanation"]}
        yield product, {"judge": result}
        yield (), {"product": {**result, "findings": [Finding(skill="listing", type="discount", evidence="85% off.")]}}


@pytest.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    """Fresh schema per test. Without a test database integration tests are skipped (and fail in CI)."""
    if not POSTGRES_URI:
        unavailable("UNFRET_TEST_POSTGRES_URI not set")
    pool = await asyncpg.create_pool(POSTGRES_URI)
    await pool.execute(DROP_ALL)
    await pool.execute("DROP SCHEMA IF EXISTS stats CASCADE")
    await init_db(pool)
    yield pool
    await pool.close()


@pytest.fixture
def graph() -> FakeGraph:
    return FakeGraph()


@pytest.fixture
async def client(
    pool: asyncpg.Pool, graph: FakeGraph, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    # Bypass the lifespan (which builds the real graph) and inject test doubles; sign-in on. The
    # app's attributes are put back after the test (tests/conftest.py, restore_app_state).
    monkeypatch.setattr(settings, "session_secret", SecretStr(SESSION_SECRET))
    app.db_pool = pool
    app.graph = graph  # type: ignore[assignment]
    result_cache.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


def session_token(secret: str, address: str, ttl_s: int = 3600) -> str:
    """A wallet session as the B2B service issues it (its sign-in with Solana): what older clients send."""
    body = base64.urlsafe_b64encode(json.dumps({"a": address, "e": int(time.time()) + ttl_s}).encode())
    text = body.rstrip(b"=").decode()
    return f"{text}.{hmac.new(secret.encode(), ('session:' + text).encode(), hashlib.sha256).hexdigest()}"


def bearer(address: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {session_token(SESSION_SECRET, address)}"}


def new_pass() -> tuple[str, str]:
    """A pass in the B2B service's format, and its id: ``ufk_<id>_<secret>``."""
    alphabet = "abcdefghijklmnopqrstuvwxyz234567"
    key_id = "".join(secrets.choice(alphabet) for _ in range(10))
    return f"ufk_{key_id}_" + "".join(secrets.choice(alphabet) for _ in range(52)), key_id


@pytest.fixture
def make_pass(pool: asyncpg.Pool) -> Callable[[], Awaitable[tuple[str, str]]]:
    """A pass the B2B service issued (a row in api_keys, as it writes it): the pass and its account."""

    async def _create() -> tuple[str, str]:
        token, key_id = new_pass()
        await pool.execute(
            "INSERT INTO b2b.api_keys (id, key_hash, recovery_hash) VALUES ($1, $2, $3)",
            key_id,
            hashlib.sha256(token.encode()).digest(),
            hashlib.sha256(b"recovery-" + token.encode()).digest(),
        )
        return token, f"key:{key_id}"

    return _create


@pytest.fixture
def wallet(
    make_pass: Callable[[], Awaitable[tuple[str, str]]],
) -> Callable[[int], Awaitable[tuple[str, dict[str, str]]]]:
    """
    An older store client's credentials: a pass (it stands in for a deep check's proof of work), its account and
    auth headers. A wallet's session no longer does (:func:`session_wallet_headers`).
    """

    async def _create(_lamports: int = 0) -> tuple[str, dict[str, str]]:
        token, account = await make_pass()
        return account, {"Authorization": f"Bearer {token}"}

    return _create


@pytest.fixture
def session_wallet_headers() -> Callable[[], tuple[str, dict[str, str]]]:
    """A wallet signed in with the B2B service (its session token): its address and auth headers."""

    def _create() -> tuple[str, dict[str, str]]:
        address = "W" + secrets.token_hex(16)
        return address, bearer(address)

    return _create
