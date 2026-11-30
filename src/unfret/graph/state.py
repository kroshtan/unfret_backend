from typing import Annotated, Any, Literal, NotRequired

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from unfret.facts import PageFacts

PageType = Literal[
    "aggregate_listing", "storefront", "p2p_listing", "service_listing", "service_site", "article", "non_product"
]
# The page classes, each analysed by its own subgraph (see :mod:`unfret.graph`). The p2p and service classes exist
# only while ``settings.expansion_classes`` is on; with it off, classification never returns them.
PRODUCT_TYPES: frozenset[PageType] = frozenset({"aggregate_listing", "storefront"})
P2P_TYPES: frozenset[PageType] = frozenset({"p2p_listing"})
SERVICE_TYPES: frozenset[PageType] = frozenset({"service_listing", "service_site"})
EXPANSION_TYPES: frozenset[PageType] = P2P_TYPES | SERVICE_TYPES


class Finding(BaseModel):
    """A factual observation by a skill: what was seen and the evidence for it, never a verdict."""

    skill: str
    type: str
    evidence: str = Field(max_length=500)
    thumbnails: list[str] = Field(
        default_factory=list, max_length=3, description="Up to three thumbnail URLs of the matching photos."
    )


def _append_results(left: list[str] | None, right: list[str]) -> list[str]:
    """Reducer: concatenate skill result lists, handling uninitialised state."""
    return (left or []) + right


def _append_findings(left: list[Finding] | None, right: list[Finding]) -> list[Finding]:
    """Reducer: concatenate findings from parallel skills."""
    return (left or []) + right


def _merge_features(left: dict[str, float] | None, right: dict[str, float]) -> dict[str, float]:
    """Reducer: merge feature dicts from parallel skills (names are prefixed per skill, so they don't clash)."""
    return {**(left or {}), **right}


class AnalysisState(TypedDict):
    """Shared state threaded through the analysis graph."""

    # ── Inputs (provided by the API route) ──────────────────────────────────
    page_content: str
    url: str
    flags: list[str]
    # Facts extracted by the client from the rendered page; the server extracts them from HTML otherwise.
    page_facts: NotRequired[PageFacts | None]
    # Optional checkout page HTML, to compare the final total with the listed price (drip pricing).
    checkout_content: NotRequired[str]
    # Whether an LLM writes the headline (default). Agents (x402) read the flags, so they get the template and
    # save a model call.
    explain: NotRequired[bool]
    # The shop's registrable domain when ``url`` is withheld (corpus runs): the content read names it the same way
    # it does from ``url`` in production. Only the domain, never the page address.
    shop_domain: NotRequired[str]

    # ── Pipeline (set by nodes) ──────────────────────────────────────────────
    facts: PageFacts
    cleaned_content: str
    skill_results: Annotated[list[str], _append_results]
    features: Annotated[dict[str, float], _merge_features]
    findings: Annotated[list[Finding], _append_findings]

    # ── Classification (set by classify_node) ───────────────────────────────
    # One of: "aggregate_listing", "storefront", "article", "non_product"; with the expansion classes on, also
    # "p2p_listing", "service_listing" and "service_site".
    page_type: PageType

    # ── Triage (set by the triage node) ──────────────────────────────────────
    triage_round: int
    # Expensive skills planned so far, one entry per run (the reverse image search picks the next photo from it).
    expensive_runs: Annotated[list[str], _append_results]
    next_skills: list[str]
    # The image index's likely same product on another shop (set by reverse_image; see unfret.card).
    same_product: NotRequired[dict[str, Any]]
    # Every checkable claim the listing makes (set by claim_audit; see unfret.graph.skills.claim_audit.ListingClaim).
    listing_claims: NotRequired[list[dict[str, Any]]]
    # The listing's total piece count and the parts it lists it as (set by claim_audit: PieceCount dumps).
    listing_piece_count: NotRequired[dict[str, Any]]

    # ── Outputs (set by judge node) ──────────────────────────────────────────
    score: int
    explanation: str
    verdict: NotRequired[dict[str, Any]]
    # The scorer's assessment (risk_score, confidence, flags, model_version) when a trained model is shipped.
    assessment: NotRequired[dict[str, object]]
