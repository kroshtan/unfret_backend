"""
Operator endpoints, behind ``UNFRET_ADMIN_TOKEN``.

Removing shops or contact details from the fingerprint store on request, the queue of shop owners' requests
(``/objection``), the review queue of reported results (``make reports``), the free pool and its donations, the review
of shared results a shop owner objected to, and how the photo, price and review stores are fed (counts only). The
payment side (x402 alerts, grants to passes, sales exports, retiring passes) is the B2B service's own admin API.
"""

import json
from decimal import Decimal
from typing import Annotated, Any, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from unfret import ad_store, crowd, objections, observations, recording, reports, shares, shop_store, spend
from unfret.auth import require_admin
from unfret.config import settings
from unfret.fingerprint import contact_hash, normalise_address, normalise_email, normalise_phone
from unfret.price_store import registrable_domain
from unfret.schemas.errors import BadRequestError

logger = structlog.get_logger("unfret")

router = APIRouter(prefix="/v1/admin", tags=["Admin"], dependencies=[Depends(require_admin)], include_in_schema=False)


class ForgetContact(BaseModel):
    """
    A merchant's contact detail to remove from the fingerprint store (sent in plaintext, never stored).

    A phone number with its country code (``+31 30 234 5678``), as service sites' numbers are stored that way.
    """

    kind: Literal["email", "phone", "address", "email_domain"]
    value: str = Field(min_length=3, max_length=300)


@router.delete("/shops/{domain}")
async def forget_shop(domain: str) -> dict[str, Any]:
    """
    Remove a shop and its identifiers from the fingerprint store (an objection or removal request).

    :param domain: The shop's domain; its registrable domain is removed.
    :return: Whether it was stored.
    """
    target = registrable_domain(domain)
    removed = await shop_store.store().forget_shop(target)
    logger.info("shop_forgotten", removed=removed)
    return {"domain": target, "removed": removed}


def _email_domain(value: str) -> str | None:
    domain = value.strip().lstrip("@").lower()
    return domain if "." in domain and "@" not in domain else None


@router.post("/contacts/forget")
async def forget_contact(body: ForgetContact) -> dict[str, Any]:
    """
    Remove a contact detail wherever it is linked (a merchant's objection or erasure request).

    :param body: The contact, normalised and hashed here exactly as when it was stored.
    :return: How many shop links and ad contacts were removed.
    :raises HTTPException: 422 if it isn't a valid address or number, 503 without a contact key.
    """
    normalise = {
        "email": normalise_email,
        "phone": normalise_phone,
        "address": normalise_address,
        "email_domain": _email_domain,
    }[body.kind]
    value = normalise(body.value)
    if value is None:
        raise HTTPException(422, "Not a valid contact.")
    key = shop_store.contact_key()
    if key is None:
        raise HTTPException(503, "No contact hash key configured, so no contacts are stored.")
    removed = await shop_store.store().forget_contact(body.kind, contact_hash(body.kind, value, key).hex())
    # Ads store phone numbers in their comparable form (country code added), so remove that form too.
    ad_values = {value, ad_store.comparable_phone(value) or value} if body.kind == "phone" else {value}
    for ad_value in ad_values:
        removed += await ad_store.store().forget_contact(contact_hash(body.kind, ad_value, key))
    logger.info("contact_forgotten", removed=removed)
    return {"removed": removed}


@router.get("/objections")
async def objection_queue(request: Request, limit: int = 100) -> dict[str, Any]:
    """
    Shop owners' and sellers' requests from ``/objection``, oldest first, as they sent them.

    Answer at ``reply_to`` (if given), act (``DELETE /v1/admin/shops/{domain}``, ``POST /v1/admin/contacts/forget``,
    or a look at the result), then delete the request (``DELETE /v1/admin/objections/{id}``).

    :param request: The incoming request.
    :param limit: How many (at most 500).
    :return: How many are open, and the requests.
    """
    pool = _pool(request)
    items = await objections.queue(pool, min(max(limit, 1), 500))
    return {"open": await pool.fetchval("SELECT COUNT(*) FROM objections"), "items": items}


@router.delete("/objections/{objection_id}")
async def objection_handled(objection_id: int, request: Request) -> dict[str, Any]:
    """
    Delete a shop owner's request once it is handled.

    :param objection_id: The request.
    :param request: The incoming request.
    :return: ``{"deleted": true}``.
    :raises HTTPException: 404 if there is none.
    """
    if not await objections.remove(_pool(request), objection_id):
        raise HTTPException(404, "No such request.")
    return {"deleted": True}


# Per store: rows, rows that count in verdicts, and rows seen in quick checks / client content / pages Unfret fetched.
_OBSERVED = """
SELECT {table!r} AS store, COUNT(*) AS rows,
       COUNT(*) FILTER (WHERE provenance & $1 <> 0 OR sources >= $2) AS counting,
       COUNT(*) FILTER (WHERE provenance & $3 <> 0) AS quick,
       COUNT(*) FILTER (WHERE provenance & $4 <> 0) AS client,
       COUNT(*) FILTER (WHERE provenance & $5 <> 0) AS fetched
FROM {table}
"""
_OBSERVED_SQL = " UNION ALL ".join(
    _OBSERVED.format(table=t)
    for t in ("image_prints", "price_observations", "market_prices", "review_fingerprints", "shop_links")
)


@router.get("/observations")
async def observed(request: Request) -> dict[str, Any]:
    """
    How free checks feed the stores: counts only, nothing about a page, shop or caller.

    ``stores`` has, per table, its rows, those that count in verdicts (seen on a page Unfret fetched, kept from before,
    or corroborated by ``min_sources`` sources), and those seen in quick checks, in client-supplied content and on
    pages Unfret fetched. ``quick_recording`` counts what this process recorded after quick checks since it started
    (pages, photos, prices, market prices, reviews) and what it skipped (queue full, over a network's daily limit,
    timed out, failed).

    :param request: The incoming request.
    :return: ``min_sources``, ``stores`` and ``quick_recording``.
    """
    rows = await _pool(request).fetch(
        _OBSERVED_SQL,
        *observations.trusted_params(),
        observations.QUICK,
        observations.CLIENT,
        observations.FETCHED,
    )
    return {
        "min_sources": settings.observation_min_sources,
        "stores": {r["store"]: {k: r[k] for k in ("rows", "counting", "quick", "client", "fetched")} for r in rows},
        "quick_recording": dict(recording.stats),
    }


@router.get("/crowd")
async def crowd_labels(request: Request) -> dict[str, Any]:
    """
    Labels from the product, in numbers.

    Settled answers against the level shown (held ones apart), the findings people disagree with against how often
    they were shown, and the counts.

    :param request: The incoming request.
    :return: The numbers (no page, no contributor).
    """
    return await crowd.summary(_pool(request))


@router.get("/reports")
async def report_queue(
    request: Request,
    limit: int = 50,
    order: reports.Order = "value",
    agreement: reports.Agreement | None = None,
    min_confidence: float | None = None,
) -> dict[str, Any]:
    """
    The review queue: open reports with their second opinions, without the reporters' accounts.

    :param request: The incoming request.
    :param limit: How many items (at most 1000).
    :param order: ``value`` (worth most first) or ``confidence`` (the most confident proposals first).
    :param agreement: Only items whose second opinion sides with the ``reporter``, the ``score``, ``neither``, is
        ``unsure``, or has ``none`` yet.
    :param min_confidence: Only items with a proposed label at least this confident (the preview of a bulk confirm).
    :return: The items, how many are open, and the second opinions' states.
    """
    pool = _pool(request)
    await reports.expire(pool, settings)
    items = await reports.queue(
        pool,
        settings,
        min(max(limit, 1), 1000),
        order=order,
        agreement_is=agreement,
        min_confidence=min_confidence,
    )
    for item in items:
        item["payload"] = json.loads(item["payload"])
        item["created_at"] = item["created_at"].isoformat()
    states = await pool.fetch("SELECT opinion_state, COUNT(*) AS n FROM reports GROUP BY opinion_state")
    return {
        "open": await pool.fetchval("SELECT COUNT(*) FROM reports"),
        "cap": settings.report_queue_cap,
        "second_opinions": {row["opinion_state"]: row["n"] for row in states},
        "items": items,
    }


class LabelRequest(BaseModel):
    """The human decision on a reported page."""

    label: Literal["legit", "junk", "scam", "reject"] | None = Field(
        default=None, description="legit, junk or scam, or reject (no sample); or give a level instead."
    )
    level: int | None = Field(
        default=None, ge=0, le=4, description="The page's level (higher is worse); sets the label."
    )


def _handled(done: reports.Handled) -> dict[str, Any]:
    return {
        "label": done.label,
        "gap": done.gap,
        "training": done.training,
        "level": done.level,
    }


@router.post("/reports/{report_id}/label")
async def label_report(report_id: int, body: LabelRequest, request: Request) -> dict[str, Any]:
    """
    Label a reported page: keep the page as training data, unlink it.

    :param report_id: The item.
    :param body: A level (0-4, higher is worse), or a label, or ``reject`` (not a product page, unusable, can't
        tell): no sample.
    :param request: The incoming request.
    :return: The gap and whether the page counts as training data.
    :raises HTTPException: 404 if the item is gone (handled or expired), 422 with neither a level nor a label.
    """
    if body.level is None and body.label is None:
        raise HTTPException(422, "Send a level or a label.")
    label = None if body.label is None or body.label == "reject" else body.label
    done = await reports.handle(_pool(request), settings, report_id, label, body.level)
    if done is None:
        raise HTTPException(404, "No such open report.")
    return _handled(done)


class ConfirmedProposal(BaseModel):
    """One previewed second opinion the operator confirms as their label."""

    id: int
    label: reports.Label


class ConfirmRequest(BaseModel):
    """Second opinions confirmed in bulk, after a preview (``GET /v1/admin/reports?min_confidence=…``)."""

    min_confidence: float = Field(ge=0.5, le=1, description="The confidence the preview was filtered by.")
    items: list[ConfirmedProposal] = Field(min_length=1, max_length=500)


@router.post("/reports/confirm")
async def confirm_reports(body: ConfirmRequest, request: Request) -> dict[str, Any]:
    """
    Confirm previewed second opinions as the operator's labels, in one go.

    Only items that still carry exactly the proposal shown (that label, at least ``min_confidence``) are labelled;
    the rest stay in the queue for one-by-one review. Each label then does what a typed one does.

    :param body: The confirmed ``(id, label)`` pairs and the preview's confidence.
    :param request: The incoming request.
    :return: Per item what happened, and the totals.
    """
    results = await reports.confirm_proposals(
        _pool(request), settings, [(item.id, item.label) for item in body.items], body.min_confidence
    )
    out = [{"id": rid, "outcome": outcome, **(_handled(done) if done else {})} for rid, outcome, done in results]
    labelled = [r for r in out if r["outcome"] == "labelled"]
    logger.info("reports_confirmed", labelled=len(labelled), left=len(out) - len(labelled))
    return {
        "labelled": len(labelled),
        "left": len(out) - len(labelled),
        "items": out,
    }


DonationAmount = Annotated[Decimal, Field(gt=0, le=Decimal(100_000), decimal_places=2)]


class DonationRequest(BaseModel):
    """Donations to add to the free pool: one amount or several (one ledger entry each), a short note, no donors."""

    amount_eur: DonationAmount | None = None
    amounts_eur: list[DonationAmount] = Field(default_factory=list, max_length=500)
    note: str = Field(default="", max_length=200)

    def amounts(self) -> list[Decimal]:
        """
        Every amount: ``amount_eur`` first, then ``amounts_eur``.

        :return: The amounts (possibly none).
        """
        return ([self.amount_eur] if self.amount_eur is not None else []) + list(self.amounts_eur)


@router.get("/free-pool")
async def free_pool(request: Request) -> dict[str, Any]:
    """
    The free pool (:mod:`unfret.spend`), for the operator.

    Euros in it, today's spend and limit, the average cost of a free deep check, the checks left today and the
    donations' ledger.

    :param request: The incoming request.
    :return: The summary.
    """
    return await spend.pool_summary(_pool(request), settings)


@router.post("/free-pool/donations")
async def add_donation(body: DonationRequest, request: Request) -> dict[str, Any]:
    """
    Add donations to the free pool by hand, one ledger entry each (in the pot and today's limit at once).

    ``{"amount_eur": 25}`` adds one; ``{"amounts_eur": [5, 10, 25]}`` adds three (three supporters on /live).

    :param body: The amount(s) in euros and a note (never a donor).
    :param request: The incoming request.
    :return: The ledger rows' ids (``id``: the first, for older callers) and the pool afterwards.
    :raises BadRequestError: Without an amount.
    """
    amounts = body.amounts()
    if not amounts:
        raise BadRequestError("Say how much: amount_eur, or amounts_eur for several donations.")
    pool = _pool(request)
    ids = await spend.add_donations(pool, amounts, body.note, settings)
    logger.info("free_pool_donations", count=len(ids), eur=str(sum(amounts)))
    return {"id": ids[0], "ids": ids, **await spend.pool_summary(pool, settings)}


# A grant is for support and store reviews, not a way to mint money: one grant is at most this much.
def _pool(request: Request) -> Any:
    if request.app.db_pool is None:
        raise HTTPException(503, "Database not ready.")
    return request.app.db_pool


# ── Shared results ───────────────────────────────────────────────────────────────────────────────────────────────


def _share_for_operator(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **shares.public_view(row),
        "checked_on": row["checked_on"].isoformat(),
        "expires_at": row["expires_at"].isoformat(),
        "hidden_reason": row["hidden_reason"],
    }


@router.get("/shares")
async def share_list(request: Request, hidden: bool = True, limit: int = 100) -> dict[str, Any]:
    """
    Shared results for review: by default the ones hidden after an objection.

    :param request: The incoming request.
    :param hidden: Only hidden ones (``false``: all, hidden first).
    :param limit: How many (at most 500).
    :return: The shares, as the public would see them, with why they are hidden.
    """
    rows = await shares.listing(_pool(request), hidden_only=hidden, limit=min(max(limit, 1), 500))
    return {"items": [_share_for_operator(row) for row in rows]}


@router.post("/shares/{share_id}/unhide")
async def share_unhide(share_id: str, request: Request) -> dict[str, Any]:
    """
    Put a hidden shared result back after review (the objection didn't hold).

    :param share_id: The share.
    :param request: The incoming request.
    :return: ``{"unhidden": true}``.
    :raises HTTPException: 404 if no hidden share has this id.
    """
    if not await shares.unhide(_pool(request), share_id):
        raise HTTPException(404, "No hidden share with this id.")
    return {"unhidden": True}


@router.delete("/shares/{share_id}")
async def share_delete(share_id: str, request: Request) -> dict[str, Any]:
    """
    Delete a shared result for good (after review of an objection).

    :param share_id: The share.
    :param request: The incoming request.
    :return: ``{"deleted": true}``.
    :raises HTTPException: 404 if there is none.
    """
    if not await shares.remove(_pool(request), share_id):
        raise HTTPException(404, "No such share.")
    return {"deleted": True}
