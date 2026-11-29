"""
``GET /v1/pricing`` (the free tier) and ``GET /v1/schema/page-facts``: what shoppers' clients read from the engine.

Checks are free for shoppers, quick and deep (a deep one with a proof of work), while the free pool and the day's
limit allow (:mod:`unfret.spend`). The paid side (x402 tiers, top-ups, VAT, card currencies, developer passes) is the
B2B service's (``unfret_b2b``); where both run behind one host, its ``/v1/pricing`` answers with this document's
``free`` and ``reports`` plus its own prices, so clients see one price list. On its own (a self-hosted engine) this one
answers.
"""

from typing import Any

from fastapi import APIRouter, Request, Response

from unfret import spend
from unfret.config import settings
from unfret.facts import PageFacts
from unfret.routes.analyze import donate_allowed, donate_link, paused_metadata

router = APIRouter(tags=["Pricing"])


@router.get("/v1/pricing")
async def get_pricing(request: Request, response: Response) -> dict[str, Any]:
    """
    The free tier: whether free deep checks run now, how many are left today, and the proof of work they need.

    :param request: The incoming request.
    :param response: The response (uncacheable: the pool changes all day).
    :return: ``free`` and ``reports``.
    """
    standing = await spend.standing(request.app.db_pool, settings)
    paused = standing.scope is not None
    donate = donate_allowed(request)
    response.headers["Cache-Control"] = "private, no-store"
    return {
        "free": {
            "quick_checks": True,
            "deep_checks": True,
            "paused": paused,
            "back_at": "00:00 UTC",
            "deep_checks_left_today": await spend.checks_left_today(request.app.db_pool, settings),
            **({"pause": paused_metadata(standing, donate=donate)} if paused else {}),
            "proof_of_work": {"challenge_url": "/v1/analyze/challenge", "bits": settings.deep_pow_bits},
            **({"donate_url": donate_link()} if donate else {}),
            "checks_per_pass": 0,  # deprecated: a shopper's pass came with free checks; no pass is needed now
        },
        "reports": {"per_month": settings.reports_per_month},
    }


@router.get("/v1/schema/page-facts")
def page_facts_schema() -> dict[str, Any]:
    """
    The JSON schema of ``PageFacts``, for clients (the browser extension) that extract facts themselves.

    :return: The schema.
    """
    return PageFacts.model_json_schema()
