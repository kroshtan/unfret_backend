"""
The engine's internal API, ``/internal/v1/*``: what the B2B service in front of the engine calls.

The B2B service (keys, top-ups, x402, OAuth, the remote MCP server) owns the payments and the ledger; the engine owns
the analysis. It asks the engine for three things:

- ``POST /internal/v1/check``: a verdict for a page, with what its LLM calls cost (``meter``). ``funding`` says who
  pays: ``paid`` (a bought check or an x402 payment: never the free pool, no proof of work, no per-network limit) or
  ``dev_free`` (a developer pass's free check: drawn from the free pool, refused with 429 ``FREE_CHECKS_PAUSED``
  while the pool is paused). ``recall_only`` answers from the verdict store alone (the fast path, before a payment
  is settled), or ``verdict: null``.
- ``POST /internal/v1/pages/fetch``: the page at a link, fetched the way checks fetch it (before money moves, so a
  page that can't be read costs nobody anything), at the page's own address after a redirect.
- ``GET /internal/v1/free``: where the free pool stands, so the B2B service knows whether free checks may run.

**Auth.** A bearer token (``UNFRET_INTERNAL_TOKEN``); while it is empty the whole API answers 404. The B2B service
reaches the engine on the server's private network (``engine-<env>.internal`` through kamal-proxy), never through the
edge: a request that carries ``CF-Connecting-IP`` or ``X-Edge-Peer`` came through Cloudflare or Caddy and is refused
with 404, token or not.

**Load.** Analyses for the B2B service run at most ``internal_max_concurrent_checks`` at a time, so paid and
developer traffic can't crowd out the shoppers' own checks; a check that waits longer than ``internal_check_wait_s``
for a slot gets 503 ``ENGINE_BUSY`` with ``Retry-After``. Nothing here is stored about the caller beyond what a check
already records (:mod:`unfret.observations`); ``client`` is used only in memory, like a shopper's address.
"""

import asyncio
import hmac
from typing import Any, Literal

import structlog
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from unfret import observations, spend, usage, verdict_store
from unfret.addons import AddOn
from unfret.config import settings
from unfret.net import fetch_public_page
from unfret.page_fetch import final_address, is_challenge_page
from unfret.routes.analyze import paused_metadata
from unfret.schemas.errors import NotFoundError, TooManyRequestsError
from unfret.verdict import Policy, Tier, Verdict, to_verdict, with_addons

logger = structlog.get_logger("unfret")

# Headers only a request that came through the edge carries (Caddy sets X-Edge-Peer on every request it forwards).
EDGE_HEADERS = ("cf-connecting-ip", "x-edge-peer")
INTERNAL_PREFIX = "/internal/v1"

Funding = Literal["paid", "dev_free"]
MeterSource = Literal["analysis", "store"]


def require_internal(request: Request) -> None:
    """
    FastAPI dependency: only the B2B service, on the private network, with the internal token.

    :param request: The incoming request.
    :raises NotFoundError: While the internal API is off, for a request through the edge, or without the token (a
        404 either way, so the API doesn't show it exists).
    """
    expected = settings.internal_token.get_secret_value()
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if (
        not expected
        or any(name in request.headers for name in EDGE_HEADERS)
        or scheme.lower() != "bearer"
        or not hmac.compare_digest(token.encode(), expected.encode())
    ):
        raise NotFoundError("Not Found")


router = APIRouter(prefix=INTERNAL_PREFIX, tags=["Internal"], dependencies=[Depends(require_internal)])


class _Slots:
    """The semaphore in front of internal analyses (rebuilt when the setting changes, as in tests)."""

    def __init__(self) -> None:
        self.size = 0
        self.semaphore = asyncio.Semaphore(1)

    def get(self) -> asyncio.Semaphore:
        size = max(1, settings.internal_max_concurrent_checks)
        if size != self.size:
            self.size, self.semaphore = size, asyncio.Semaphore(size)
        return self.semaphore


_slots = _Slots()


class InternalCheckRequest(BaseModel):
    """A check for the B2B service: the page, the tier and policy, and who pays."""

    url: str = Field(description="URL of the store or product page (the page's own address after a redirect).")
    page_content: str | None = Field(default=None, max_length=settings.max_page_bytes)
    fetched_by_us: bool = Field(
        default=False,
        description="page_content came from /internal/v1/pages/fetch (Unfret fetched it), not from the caller.",
    )
    tier: Tier = "quick"
    policy: Policy = "balanced"
    funding: Funding = "paid"
    recall_only: bool = Field(default=False, description="Answer from the verdict store only, or verdict null.")
    caller: str | None = Field(
        default=None, max_length=200, description="Who pays, opaque (a pass's account); hashed for provenance."
    )
    client: str | None = Field(
        default=None, max_length=64, description="The visitor's address, in memory only (its network, hashed)."
    )
    addons: list[AddOn] = Field(
        default_factory=list,
        max_length=3,
        description="Add-ons the caller asked for (environment, ethics, data): applied to this answer only, never "
        "stored.",
    )


class Meter(BaseModel):
    """What the check's LLM calls cost, and where the verdict came from."""

    llm_micro_eur: int = 0
    source: MeterSource = "analysis"


class InternalCheckResponse(BaseModel):
    """A verdict (or none, for ``recall_only`` without a stored one) and its meter."""

    verdict: Verdict | None
    assessed: bool = Field(description="False when the page couldn't be assessed (score -1): nobody pays for it.")
    meter: Meter


class FetchRequest(BaseModel):
    """A link to fetch."""

    url: str


class FetchResponse(BaseModel):
    """The page at a link."""

    url: str = Field(description="The page's own address (after a redirect).")
    html: str


class FreeStanding(BaseModel):
    """Where the free pool stands."""

    paused: bool
    retry_after_s: int | None = Field(description="Seconds until free deep checks are back (while paused).")
    deep_checks_left_today: int
    metadata: dict[str, Any] | None = Field(description="What a 429 FREE_CHECKS_PAUSED carries (while paused).")


def _error(status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"detail": detail, "error_code": code, **extra}, status_code=status)


async def _fetch(url: str) -> FetchResponse | JSONResponse:
    try:
        fetched = await fetch_public_page(url, max_bytes=settings.max_page_bytes)
    except Exception as exc:  # noqa: BLE001
        logger.info("internal_page_fetch_failed", error=type(exc).__name__)
        return _error(422, "PAGE_UNAVAILABLE", "Could not fetch the page; send page_content instead.")
    html = fetched.body.decode("utf-8", errors="replace")
    if is_challenge_page(html):
        return _error(422, "PAGE_BLOCKED", "The page is a bot check, not the store; send the real page.")
    return FetchResponse(url=final_address(url, fetched.url), html=html)


@router.post("/pages/fetch", response_model=FetchResponse)
async def fetch_page(body: FetchRequest) -> Response | FetchResponse:
    """
    Fetch the page at a link, as a check would.

    :param body: The link.
    :return: The page and its own address, or 422 ``PAGE_UNAVAILABLE`` / ``PAGE_BLOCKED``.
    """
    return await _fetch(body.url)


@router.get("/free", response_model=FreeStanding)
async def free_standing(request: Request) -> FreeStanding:
    """
    Where the free pool stands: whether free deep checks run, and how many are left today.

    :param request: The incoming request.
    :return: The standing.
    """
    db = request.app.db_pool
    standing = await spend.standing(db, settings)
    paused = standing.scope is not None
    return FreeStanding(
        paused=paused,
        retry_after_s=standing.retry_after_s() if paused else None,
        deep_checks_left_today=await spend.checks_left_today(db, settings),
        metadata=paused_metadata(standing, donate=False) if paused else None,
    )


async def _gate(request: Request, body: InternalCheckRequest) -> None:
    """
    A developer pass's free deep check runs only while the free pool isn't paused.

    :param request: The incoming request.
    :param body: The request.
    :raises TooManyRequestsError: ``FREE_CHECKS_PAUSED``.
    """
    if body.funding != "dev_free" or body.tier != "deep":
        return
    standing = await spend.standing(request.app.db_pool, settings)
    if standing.scope is not None:
        raise TooManyRequestsError(
            "Free checks are paused until 00:00 UTC.",
            error_code="FREE_CHECKS_PAUSED",
            metadata=paused_metadata(standing, donate=False),
        )


@router.post("/check", response_model=InternalCheckResponse)
async def internal_check(body: InternalCheckRequest, request: Request) -> Response | InternalCheckResponse:  # noqa: C901, PLR0911, PLR0912
    """
    Check a page for the B2B service.

    :param body: The request.
    :param request: The incoming request.
    :return: The verdict and its meter, or an error the caller isn't charged for: 422 ``PAGE_UNAVAILABLE`` /
        ``PAGE_BLOCKED``, 429 ``FREE_CHECKS_PAUSED``, 503 ``SERVICE_UNAVAILABLE`` / ``ENGINE_BUSY``, 500
        ``INTERNAL_ERROR``, 504 ``GATEWAY_TIMEOUT``.
    """
    if not body.page_content:
        fast = await verdict_store.recall(body.url, body.tier, body.policy)
        if fast is not None or body.recall_only:
            with spend.metered() as extra:  # the Data add-on's privacy policy read, when asked for
                shown = await with_addons(fast, body.addons, body.url) if fast is not None else None
            return InternalCheckResponse(
                verdict=shown,
                assessed=fast is None or fast.assessed,
                meter=Meter(llm_micro_eur=extra.micro_eur, source="store"),
            )
    elif body.recall_only:
        return InternalCheckResponse(verdict=None, assessed=True, meter=Meter(source="store"))
    await _gate(request, body)
    if body.page_content:
        page, url = body.page_content, body.url
    else:
        fetched = await _fetch(body.url)
        if isinstance(fetched, Response):
            return fetched
        page, url = fetched.html, fetched.url
    fetched_by_us = body.fetched_by_us or not body.page_content
    graph = request.app.graph if body.tier == "deep" else request.app.quick_graph
    if graph is None:
        return _error(503, "SERVICE_UNAVAILABLE", "Analysis is not available.")
    semaphore = _slots.get()
    try:
        await asyncio.wait_for(semaphore.acquire(), timeout=settings.internal_check_wait_s)
    except TimeoutError:
        logger.warning("internal_check_busy")
        return JSONResponse(
            {"detail": "The engine is busy; try again shortly.", "error_code": "ENGINE_BUSY"},
            status_code=503,
            headers={"Retry-After": "5"},
        )
    try:
        spend.paying(body.funding == "paid")
        provenance = observations.for_request(
            body.client or "internal", body.caller, fetched=fetched_by_us, tier=body.tier
        )
        with spend.metered() as meter:
            try:
                async with asyncio.timeout(settings.analysis_timeout_s):
                    with observations.observed_as(provenance):
                        result = await graph.ainvoke({"page_content": page, "url": url, "flags": [], "explain": False})
            except Exception as exc:  # noqa: BLE001
                logger.warning("internal_check_failed", error=type(exc).__name__)
                timed_out = isinstance(exc, TimeoutError)
                return _error(
                    504 if timed_out else 500,
                    "GATEWAY_TIMEOUT" if timed_out else "INTERNAL_ERROR",
                    "The analysis " + ("timed out." if timed_out else "failed."),
                    meter={"llm_micro_eur": meter.micro_eur, "source": "analysis"},
                )
    finally:
        semaphore.release()
    verdict = to_verdict(result, policy=body.policy, tier=body.tier)
    assessed = result.get("score") != -1
    if body.funding == "dev_free" and body.tier == "deep":
        spend.count_free_check()
    if assessed:
        await verdict_store.remember(url, result, verdict, fetched_by_us=fetched_by_us)
    else:
        usage.note(unreadable=True)
    with spend.metered() as extra:  # the Data add-on's privacy policy read, when asked for
        shown = await with_addons(verdict, body.addons, url)
    return InternalCheckResponse(
        verdict=shown, assessed=assessed, meter=Meter(llm_micro_eur=meter.micro_eur + extra.micro_eur)
    )
