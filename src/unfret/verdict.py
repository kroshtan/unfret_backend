"""Tiers, policies and the mapping from an analysis result to a machine-actionable verdict for agents."""

import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from unfret import addons as addon_checks
from unfret import card
from unfret.addons import AddOn, AddOns
from unfret.config import settings
from unfret.graph.skills import Skill
from unfret.graph.skills.eu_registry import EuRegistrySkill
from unfret.graph.skills.pricing import PricingSkill
from unfret.levels import Risk
from unfret.shopper import DeepCheck

Tier = Literal["quick", "deep"]
Policy = Literal["strict", "balanced", "lenient"]
Action = Literal["allow", "warn", "block"]

# The quick tier ($0.01) reads only the page itself, by rules: no LLM, no lookups about the shop elsewhere (RDAP/CT,
# VIES), no photo index, no reviews read and no price history; only the local shop fingerprint store (shared
# accounts). It is a first-pass filter. The deep tier runs every skill: exactly what an analysis
# (/v1/analyze, the extension) gets. The quick tier has its own scorer (model-quick.json), trained on the features it
# computes. Change tiers here and nowhere else.
QUICK_SKILLS: frozenset[str] = frozenset(
    {
        "listing",
        "pricing",  # the on-page discount checks only, without the price history (see skills_for)
        "html_source_signals",
        "dark_patterns",
        "injection",
        "eu_registry",  # without VIES
        "us_identity",
        "shop_policies",
        "shop_links",
    }
)


def tier_description(tier: Tier) -> str:
    """
    What a tier checks, in one sentence, for the payment requirements, /llms.txt and the discovery document.

    :param tier: ``quick`` or ``deep``.
    :return: The sentence.
    """
    if tier == "quick":
        return (
            "Quick first-pass filter: rule-based checks of the page itself (discount tricks, dropshipping and "
            "review-import apps, countdown timers and pre-ticked add-ons, hidden text aimed at AI, missing legal "
            "information, shipping and return terms, shops sharing accounts). No AI read of the page, no reviews, "
            "photo, domain age or registry lookups."
        )
    return (
        "Full check: everything in quick, plus an AI read of the listing, the reviews, the product photo in our "
        "image index, the price history, domain age and the EU VAT register. The same check a shopper gets."
    )


# risk_score thresholds per caller policy: at or above `block` → block; at or above `warn` → warn ("ask your
# human"); below → allow. The caller chooses the policy; the flags stay factual either way. Except under `strict`,
# a page a shopper would be shown as "reliable" or "concerns" (the band) is never warned about or blocked.
POLICY_THRESHOLDS: dict[Policy, tuple[float, float]] = {
    "strict": (0.25, 0.5),
    "balanced": (0.4, 0.7),
    "lenient": (0.6, 0.85),
}

_SEVERITY_WEIGHT = {"high": 1.0, "medium": 0.6, "low": 0.3}
_SKILL_ENTRY_RE = re.compile(r"\A\[([^\]]+)\]\n(.*)\Z", re.DOTALL)
_EVIDENCE_CHARS = 400


def skills_for(tier: Tier, skills: list[Skill]) -> list[Skill]:
    """
    Select the skills a tier runs.

    :param tier: ``quick`` or ``deep``.
    :param skills: The full skill registry.
    :return: The skills for that tier.
    """
    if tier == "deep":
        return skills
    local = {"eu_registry": EuRegistrySkill(vies=False), "pricing": PricingSkill(history=False)}
    return [local.get(s.name, s) for s in skills if s.name in QUICK_SKILLS]


class Flag(BaseModel):
    """One factual signal and how much it contributed."""

    type: str
    evidence: str
    weight: float = Field(
        ge=0, description="How much this signal matters (larger = more; high 1.0, medium 0.6, low 0.3)."
    )
    label: str | None = Field(default=None, description="A short human label for the signal.")
    severity: str | None = Field(default=None, description="high, medium or low.")


class Verdict(BaseModel):
    """The response of ``POST /v1/check``."""

    action: Action = Field(description='"warn" means: ask your human before buying.')
    assessed: bool = Field(
        default=True, description="False when the page couldn't be assessed (not a product page): risk_score is null."
    )
    risk_score: float | None = Field(
        ge=0,
        le=1,
        description="The scorer's raw model score: 0 = no concerns, 1 = clear risk; null if not assessed. A hint the "
        "risk level weighs, not the verdict (risk.level is the answer a shopper sees).",
    )
    confidence: float = Field(ge=0, le=1)
    flags: list[Flag]
    policy_applied: Policy
    tier: Tier
    cached: bool = False
    source: Literal["analysis", "fingerprint"] = Field(
        default="analysis",
        description='"fingerprint": the answer of a full analysis of this listing in the last day, served again '
        "because the shop hasn't changed since.",
    )
    checked_at: datetime
    model_version: str | None = Field(default=None, description="The scorer model that set risk_score, if any.")
    band: str | None = Field(
        default=None,
        description="Deprecated: reliable, concerns, careful or junk_or_scam, the scorer's band. Shoppers no longer "
        "see it: they see risk.level and its words. Kept for the action policies (never_warns_on_bands).",
    )
    risk: Risk | None = Field(
        default=None,
        description="The overall risk level, higher is worse: 0 (no concerns found), 1 (pressure and tricks), 2 (may "
        "cost more than it's worth), 3 (may not work as described), 4 (may not arrive, or may not be safe), with the "
        "findings behind it and the combining or protection step. Replaces band once clients read it.",
    )
    summary: str | None = Field(default=None, description="One plain sentence for the human you're buying for.")
    page_type: str | None = Field(
        default=None,
        description="aggregate_listing (marketplace), storefront, article or non_product; while the expansion classes "
        "are on, also p2p_listing (a private seller's ad), service_listing or service_site (service providers).",
    )
    deep_check: DeepCheck | None = Field(
        default=None,
        description="Quick answers only: whether a deep check of this page is worth its price (suggested), what it "
        "would add here (adds) and why (reason). Not suggested at Serious concerns, on a big marketplace's own "
        "listing that looks fine, or when a deep check would add nothing for this page.",
    )
    addons: AddOns | None = Field(
        default=None,
        description="Deep checks with add-ons requested (addons: environment, ethics, data): each one's own level 0-4 "
        "(or not enough data) and sourced facts, and the consumer protection level before them; risk.level is the "
        "worst of all. It never changes risk_score or action. Absent when no add-on is requested.",
    )
    # Every add-on's facts as collected (unfret.addons.Collected), kept with a stored answer for a later request that
    # turns one on; never sent.
    addons_collected: dict[str, Any] | None = Field(default=None, exclude=True)


# Bands at which a shopper is not warned; only `strict` callers are warned about them.
_UNWARNED_BANDS = frozenset({"reliable", "concerns"})


def action_for(risk_score: float, policy: Policy, band: str | None = None) -> Action:
    """
    Apply a caller policy to a risk score.

    Under ``balanced`` and ``lenient`` an agent is never told to warn about (or block) a page that a shopper would
    see as "reliable" or "concerns": the agent's answer never sounds more alarmed than the shopper's.

    :param risk_score: Risk from 0 (no concerns) to 1.
    :param policy: The caller's policy.
    :param band: The shopper band of the same result, when there is one.
    :return: The action for the agent to take.
    """
    if policy != "strict" and band in _UNWARNED_BANDS:
        return "allow"
    warn, block = POLICY_THRESHOLDS[policy]
    if risk_score >= block:
        return "block"
    if risk_score >= warn:
        return "warn"
    return "allow"


def _deep_check(shopper_verdict: dict[str, Any], tier: Tier) -> DeepCheck | None:
    """
    A quick answer's suggestion of a deep check (:func:`unfret.card.deep_check`), priced at the deep tier's x402 price.

    :param shopper_verdict: The shopper verdict of the result.
    :param tier: The tier that ran.
    :return: The suggestion, or ``None`` (a deep answer, or a result without one).
    """
    found = shopper_verdict.get("deep_check")
    if tier != "quick" or not found:
        return None
    offer = DeepCheck.model_validate(found)
    return card.with_cost(offer, card.deep_check_cost(x402_usd_micros=settings.x402_price_deep_usd_micros))


def to_verdict(result: dict[str, Any], *, policy: Policy, tier: Tier) -> Verdict:
    """
    Turn an analysis result into a verdict.

    The trained scorer's ``assessment`` (risk_score, confidence, weighted flags, model_version) is used whenever the
    graph produced one. Only without a shipped model does it fall back to the LLM judge: risk_score from its 0–100
    score, confidence capped at 0.5 (half the share of skills that produced evidence), one equally weighted flag
    per skill finding.

    :param result: The final graph state (``score``, ``explanation``, ``skill_results``, optional ``assessment``).
    :param policy: The caller's policy.
    :param tier: The tier that ran.
    :return: The verdict.
    """
    now = datetime.now(UTC)
    if result["score"] == -1:
        # Not a product page (or empty): nothing to assess, so leave the decision to the human.
        explanation = str(result.get("explanation", ""))
        flag = Flag(type="not_assessable", evidence=explanation, weight=1.0, label="Not assessable", severity="low")
        return Verdict(
            action="warn",
            assessed=False,
            risk_score=None,
            confidence=0.0,
            flags=[flag],
            policy_applied=policy,
            tier=tier,
            checked_at=now,
            summary=explanation or None,
            page_type=result.get("page_type"),
        )

    assessment = result.get("assessment")
    if assessment:
        risk_score = float(assessment["risk_score"])
        shopper_verdict = result.get("verdict") or {}
        action = action_for(risk_score, policy, shopper_verdict.get("band"))
        if assessment.get("degraded") and action == "allow":
            action = "warn"  # a key skill failed: never wave a purchase through on partial evidence
        return Verdict(
            action=action,
            risk_score=risk_score,
            confidence=float(assessment["confidence"]),
            flags=[
                Flag(
                    type=r["type"],
                    evidence=str(r["detail"])[:_EVIDENCE_CHARS],
                    weight=_SEVERITY_WEIGHT.get(r.get("severity", "low"), 0.3),
                    label=r.get("title"),
                    severity=r.get("severity"),
                )
                for r in shopper_verdict.get("reasons", [])
                if r.get("type") != "overall"
            ],
            policy_applied=policy,
            tier=tier,
            checked_at=now,
            model_version=str(assessment.get("model_version") or "") or None,
            band=shopper_verdict.get("band"),
            risk=shopper_verdict.get("risk"),
            summary=shopper_verdict.get("headline") or result.get("explanation"),
            page_type=result.get("page_type"),
            deep_check=_deep_check(shopper_verdict, tier),
            addons_collected=shopper_verdict.get("addons_collected"),
        )

    findings: list[tuple[str, str]] = []
    for entry in result.get("skill_results", []):
        match = _SKILL_ENTRY_RE.match(entry)
        if match:
            findings.append((match.group(1), match.group(2).strip()))
    evidence = [(name, text) for name, text in findings if name != "classify" and text != "Skill unavailable."]
    skills_run = [name for name, _ in findings if name != "classify"]
    weight = 1 / len(evidence) if evidence else 0.0
    flags = [Flag(type=name, evidence=text[:_EVIDENCE_CHARS], weight=round(weight, 4)) for name, text in evidence]

    risk_score = round(1 - result["score"] / 100, 4)
    confidence = round(0.5 * len(evidence) / len(skills_run), 4) if skills_run else 0.0
    return Verdict(
        action=action_for(risk_score, policy),
        risk_score=risk_score,
        confidence=confidence,
        flags=flags,
        policy_applied=policy,
        tier=tier,
        checked_at=now,
        summary=str(result.get("explanation") or "") or None,
        page_type=result.get("page_type"),
        deep_check=_deep_check(result.get("verdict") or {}, tier),
    )


async def with_addons(verdict: Verdict, addons: list[AddOn], page_url: str) -> Verdict:
    """
    A verdict with the requested add-ons applied (:func:`unfret.addons.for_request`).

    Their levels and facts shown, ``risk`` the worst of the consumer protection level and theirs; ``risk_score`` and
    ``action`` stay the consumer protection answer.

    :param verdict: The verdict as analysed or stored (with every add-on's facts, or none).
    :param addons: The requested add-ons.
    :param page_url: The checked page's address (the Data add-on reads its site's privacy policy).
    :return: The verdict for this request.
    """
    if not addons or verdict.risk is None:
        return verdict
    data = verdict.model_dump(mode="json")
    data["addons_collected"] = verdict.addons_collected
    return Verdict.model_validate(await addon_checks.for_request(data, addons, page_url))
