from typing import Any

from pydantic import BaseModel, Field

from unfret import __version__
from unfret.shopper import Verdict


class Healthy(BaseModel):
    """Response schema for the health check endpoint."""

    status: str = Field(default="healthy", description="The status of the health check")
    version: str = Field(description="The version of the API", default=__version__)
    commit: str | None = Field(default=None, description="The git commit the running image was built from")
    model_version: str | None = Field(
        default=None,
        description="The scorer analyses and deep checks run (the open model in the code, or a private one)",
    )
    quick_model_version: str | None = Field(default=None, description="The scorer the quick tier runs")
    internal_api: str | None = Field(
        default=None, description="The internal API for the B2B service: on, or off (no internal token)"
    )


class FreePause(BaseModel):
    """Why free deep checks are paused, and what a client shows (the 429 ``FREE_CHECKS_PAUSED``'s ``metadata``)."""

    reason: str = Field(description="spend_ceiling: the free pool, or the day's limit on it, is used up.")
    scope: str = Field(description="Always day: back at 00:00 UTC.")
    retry_after_s: int = Field(description="Seconds until they are back, at 00:00 UTC.")
    quick_checks: bool = Field(description="Always true: quick checks still work.")
    message_key: str = Field(
        description="free_checks_run_on_donations: show that free checks run on donations, with donate_url; "
        "free_checks_paused: the same without a donate link (a client that sent X-Unfret-Donate: off)."
    )
    donate_url: str | None = Field(
        default=None,
        description="This site's /donate, which goes to the current way to donate (absent with X-Unfret-Donate: off).",
    )


class ChallengeResponse(BaseModel):
    """A proof-of-work challenge for a free deep check (``GET /v1/analyze/challenge``)."""

    challenge: str
    bits: int = Field(
        description="Find a solution with SHA-256(challenge + ':' + solution) starting with this many zero bits "
        "(solution: at most 32 characters, e.g. a decimal counter)."
    )
    expires_at: float = Field(description="Unix seconds; the challenge works once, until then.")
    paused: bool = Field(
        default=False,
        description="Free deep checks are paused (the free LLM budget, for today): don't solve this, show pause.",
    )
    pause: FreePause | None = Field(default=None, description="While paused: why, until when, and what to show.")


class AnalyzeResponse(BaseModel):
    """Response body for the analyze endpoint."""

    score: int = Field(
        ge=-1,
        le=100,
        description="The scorer's raw model score, 0 → 100 (100 × (1 − assessment.risk_score)); -1 = not analysed. "
        "A model score the risk level weighs as a hint, not the verdict: show verdict.risk.level (and its words), "
        "never this number, to shoppers. Kept for developers and older clients.",
    )
    explanation: str = Field(description="One line for the result: the risk level's headline (verdict.headline).")
    page_type: str | None = Field(
        default=None,
        description="What kind of page was checked: aggregate_listing (a product on a marketplace), storefront (a "
        "shop's own product page), p2p_listing (a private person's ad), service_listing (a service provider on a "
        "platform), service_site (a service company's own site), article or non_product (not analysed). The same "
        "value the stream's classify step carries; new values may be added.",
    )
    assessment: dict[str, Any] | None = Field(
        default=None,
        description="The trained scorer's raw output for developers: risk_score (0 = no concerns, 1 = clear risk; a "
        "model score, not the verdict), confidence, weighted flags and model_version. Not shown to shoppers.",
    )
    balance_usd_micros: int | None = Field(
        default=None,
        description="The account's balance after this analysis, in micro-dollars (1 USD = 1,000,000).",
    )
    balance_lamports: int | None = Field(
        default=None,
        deprecated=True,
        description="Deprecated alias of balance_usd_micros (same value; the name predates dollar prices). Kept for "
        "extension versions up to 0.5.0.",
    )
    charged: bool | None = Field(
        default=None,
        description="Whether this analysis used a check: false for pages that couldn't be analysed (score -1), "
        "quick checks, and a result this account already paid for within the hour, served again from the cache. "
        "Any other result from the cache uses a check like a fresh analysis.",
    )
    tier: str | None = Field(
        default=None, description="Which check this was: deep (the full analysis) or quick (rules only, free)."
    )
    free_check: bool | None = Field(
        default=None,
        description="True when this check was free: a shopper's deep check without bought checks, or one of a "
        "developer pass's free checks.",
    )
    charge_note: str | None = Field(
        default=None,
        description='What this check cost, as one sentence to show under the result: "This check used one of your '
        'free checks; 4 are left.", "This check used one of your checks; 23 are left.", "Quick checks are '
        'free.", "You checked this page recently, so no new check was used.", "This page couldn\'t be assessed, '
        "so no check was used.\". The count is left out when it isn't known. None on a shopper's deep check (no "
        "pass): those are free, so there is nothing to say under the result.",
    )
    report_token: str | None = Field(
        default=None,
        description="Deprecated: the older 'Wrong result?' (POST /v1/reports, by the same account). New clients use "
        "label_token with POST /v1/labels. Absent for pages that couldn't be analysed and without an account.",
    )
    label_token: str | None = Field(
        default=None,
        description="'Wrong result?': pass to POST /v1/labels (no sign-in) with the analysed request, the level you "
        "think is right and the findings that are wrong or missing (within 7 days). The report keeps the page, "
        "never who sent it. Absent for pages that couldn't be analysed.",
    )
    verdict: Verdict | None = Field(
        default=None,
        description="For shoppers: the risk level (verdict.risk) in words, its headline and up to three plain "
        "reasons, in English.",
    )
    share_token: str | None = Field(
        default=None,
        description="Pass to POST /v1/shares (without Authorization) with the url and this result to make the "
        "verdict public as a link (within 7 days; it names no account). Absent for pages that couldn't be analysed. "
        "A check that included checkout_content can't be shared.",
    )
