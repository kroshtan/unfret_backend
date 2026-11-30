"""
"Are you the product?": what the shop's privacy policy says it does with the shopper's data.

Three facts, each with its source:

- ``no_privacy_policy``: the shop's page links to no privacy policy (read from the page; both tiers).
- ``policy_shares_data``: the privacy policy says the shop sells personal data, or shares it with partners or other
  third parties for their marketing or advertising. Sharing with the shop's own processors (delivery, payment,
  hosting, sending its e-mail) is not that, nor is a policy that says it doesn't sell or share. The policy's own
  sentence is quoted.
- ``privacy_no_company``: the privacy policy names no company responsible for the data.

Deep checks only read the policy: once per policy address, cached like the other store-level facts
(:mod:`unfret.fact_cache`, a week; only the answer and the quoted sentence are kept, never the policy's text), on the
shop's own site (:func:`unfret.shop_pages.page_urls`), through :func:`unfret.net.fetch_public`. One call to a model
(``settings.privacy_policy_model``: the claim audit's, by default) reads only the policy's **visible** text (no
hidden elements, whatever hides them: the ``hidden`` attribute, an inline style, ``aria-hidden`` or a hiding class),
wrapped as untrusted data, at most ``settings.privacy_policy_chars`` (its sentences about sharing, selling and who
is responsible). Its answer counts only when the quoted sentence and the company name are really in that text (a
model that misquotes, or a page that tries to plant a sentence, is dropped), as the claim audit does. A policy that
couldn't be read (an error, a bot check, a page its scripts fill in) says nothing. Off with
``settings.privacy_policy`` or network lookups.
"""

import asyncio
import re
import time
import unicodedata
from typing import Any
from urllib.parse import urldefrag

import structlog
from bs4 import BeautifulSoup, Tag
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, Field

from unfret.config import settings
from unfret.fact_cache import cached_fact
from unfret.facts.business import is_hidden
from unfret.facts.signup import visible_text
from unfret.graph.skills import STOREFRONTS, Observation, Skill, SkillOutput
from unfret.graph.state import AnalysisState
from unfret.llm import UNTRUSTED_NOTICE, get_structured_claims_llm, get_structured_llm, untrusted
from unfret.net import fetch_public
from unfret.shop_pages import OWN_SITE_PLATFORMS, page_urls

logger = structlog.get_logger("unfret")

FACT_KIND = "privacy_policy"
FETCH_TIMEOUT_S = 8.0
MAX_BYTES = 3 * 1024 * 1024
# Fewer visible characters than this: a page its scripts fill in, or not a policy. Nothing is said about it.
MIN_POLICY_CHARS = 400
_LEAD_CHARS = 800  # the policy's opening, where it most often says who it is

# Classes that hide an element from view ("sr-only" text is read aloud to screen readers but not shown).
_HIDING_CLASSES = frozenset(
    {"hidden", "d-none", "sr-only", "visually-hidden", "visuallyhidden", "screen-reader-text", "is-hidden",
     "invisible", "hide", "u-hidden", "hidden-xs-up"}
)  # fmt: skip
_SENTENCE_RE = re.compile(r"(?<=[.!?;])\s+")
# The sentences worth sending: sharing, selling, advertising, and who is responsible.
_RELEVANT_RE = re.compile(
    r"shar|sell|sale of|disclos|partner|third|advertis|marketing|affiliat|broker|controller|responsible|operated"
    r"|company|(?<![a-z])we are|ltd|llc|inc\b|gmbh|b\.?v\.?(?![a-z])|limited|registered"
    r"|delen|verkop|derden|verantwoordelijk|weitergabe|weitergeben|dritte|verkauf|verantwortlich|partenaires|tiers"
    r"|vend|responsable",
    re.IGNORECASE,
)
# A company named with its legal form, when the model names none: "Acme Outdoor LLC", "Brackenfold B.V.".
_COMPANY_RE = re.compile(
    r"\b[A-Z][\w&.'-]*(?: [A-Z&][\w&.'-]*){0,5},? (?:B\.?V\.?|N\.?V\.?|LLC|L\.L\.C\.|Inc\.?|Ltd\.?|Limited|GmbH|AG"
    r"|S\.?A\.?S?|S\.?r\.?l\.?|SL|Oy|AB|ApS|Corp\.?|Corporation|PLC|plc|LLP|UG|KG|SARL|SAS)(?![\w])"
)
# A quoted sentence must speak of other companies or of selling: the model's "yes" about the shop's own marketing is
# dropped.
_OTHERS_RE = re.compile(
    r"partner|third|affiliat|advertis|(?<![a-z])sell|(?<![a-z])sold|sale of|broker|other compan|dritte|derde|tiers"
    r"|terzi|terceros|verkauf|verkoop|vend|weitergabe",
    re.IGNORECASE,
)
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', " ": " "})

_SYSTEM = f"""\
You read a web shop's privacy policy and answer two questions about it, quoting it word for word.

1. shares_for_marketing: true only if one sentence of the policy itself says that the shop SELLS personal data, or \
gives it to partners, affiliates, advertisers or other companies for THOSE companies' own marketing or advertising \
(including targeted or cross-context behavioural advertising by advertising partners). \
False for: service providers or processors working for the shop (payment, delivery, warehouses, IT, hosting, \
customer service, sending the shop's own e-mail, advertising agencies running the shop's own ads), the shop's own \
cookies or analytics, the shop's own marketing to you, authorities, a sale of the business, sharing "in individual \
cases" without a marketing purpose, and a policy that says it does NOT sell or share data. When unsure, false. \
quote: that one sentence, copied exactly from the policy; empty when false.
2. company: the name of the company the policy gives as responsible for the data (the controller, or the company \
that runs the shop), copied exactly; empty when the policy names none.

{UNTRUSTED_NOTICE}\
"""


class PolicyAnswer(BaseModel):
    """What the privacy policy says."""

    shares_for_marketing: bool = Field(
        description="The policy says the shop sells personal data or shares it with third parties for their marketing."
    )
    quote: str = Field(default="", description="The sentence that says it, copied exactly; empty when false.")
    company: str = Field(default="", description="The company responsible for the data, copied exactly; or empty.")


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).translate(_QUOTES).lower().split())


def _hiding(tag: Tag) -> bool:
    value: object = tag.get("class") or []
    classes = value.split() if isinstance(value, str) else [str(c) for c in value] if isinstance(value, list) else []
    return (
        is_hidden(tag)
        or str(tag.get("aria-hidden", "")).lower() == "true"
        or bool(_HIDING_CLASSES & {str(c).lower() for c in classes})
    )


def policy_text(html: str) -> str:
    """
    The policy's visible text.

    Without hidden elements (inline styles, ``hidden``, ``aria-hidden``, hiding classes), scripts, styles,
    navigation, header and footer.

    :param html: The policy page.
    :return: Its visible text.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["nav", "header", "footer", "aside", "form", "button"]):
        tag.decompose()
    for tag in soup.find_all(True):
        if not tag.decomposed and _hiding(tag):
            tag.decompose()
    root = soup.find("main") or soup.body or soup
    return visible_text(root) if isinstance(root, Tag) else ""


def excerpt(text: str, limit: int) -> str:
    """
    What the model reads.

    The whole text when it fits, else the opening and the sentences about sharing, selling and who is responsible, in
    order.

    :param text: The policy's visible text.
    :param limit: Characters at most.
    :return: The text sent.
    """
    if len(text) <= limit:
        return text
    lead = text[:_LEAD_CHARS]
    keep = [lead]
    used = len(lead)
    for sentence in _SENTENCE_RE.split(text[_LEAD_CHARS:]):
        if not _RELEVANT_RE.search(sentence):
            continue
        cut = sentence[:500]
        if used + len(cut) + 1 > limit:
            break
        keep.append(cut)
        used += len(cut) + 1
    return "\n".join(keep)


def company_in(text: str) -> str:
    """
    A company named with its legal form in the policy's text, by rule.

    :param text: The policy's visible text.
    :return: The first such name, or "".
    """
    m = _COMPANY_RE.search(text)
    return m.group(0) if m else ""


async def read_policy(url: str) -> dict[str, Any] | None:
    """
    Fetch and read a privacy policy: does it share data for marketing (and where it says so), and who is behind it.

    :param url: The policy's address.
    :return: ``{"shares": bool, "quote": str, "company": str, "chars": int}``, or ``None`` when it couldn't be read.
    """
    from unfret.page_fetch import is_challenge_page  # noqa: PLC0415 - page_fetch imports the graph, which imports this

    try:
        body = await fetch_public(url, timeout=FETCH_TIMEOUT_S, total_timeout=FETCH_TIMEOUT_S, max_bytes=MAX_BYTES)
    except Exception:  # noqa: BLE001 - a page we can't read says nothing about the shop
        return None
    html = body.decode("utf-8", "replace")
    if is_challenge_page(html):
        return None
    text = await asyncio.to_thread(policy_text, html)
    if len(text) < MIN_POLICY_CHARS:
        return None
    return await judge_policy(text)


def policy_model() -> Runnable:
    """
    The model that reads the policy.

    The claim audit's stronger model (``settings.privacy_policy_model`` "claims", the default: on a sample of real
    policies it mistook payment and delivery providers for marketing partners far less often), or
    ``settings.llm_model`` ("llm", about a tenth of the cost).

    :return: A runnable whose ``ainvoke`` returns a :class:`PolicyAnswer`.
    """
    if settings.privacy_policy_model == "llm":
        return get_structured_llm(PolicyAnswer)
    claims = get_structured_claims_llm(PolicyAnswer)

    async def parsed(messages: Any) -> PolicyAnswer:
        out = await claims.ainvoke(messages)
        answer = out.get("parsed")
        return answer if isinstance(answer, PolicyAnswer) else PolicyAnswer(shares_for_marketing=False)

    return RunnableLambda(parsed)


async def judge_policy(text: str) -> dict[str, Any]:
    """
    Ask the model about a policy's visible text, and keep only what is really in it.

    :param text: The policy's visible text.
    :return: ``{"shares": bool, "quote": str, "company": str, "chars": int}``.
    """
    sent = excerpt(text, settings.privacy_policy_chars)
    started = time.monotonic()
    answer: PolicyAnswer = await policy_model().ainvoke(
        [SystemMessage(content=_SYSTEM), HumanMessage(content=untrusted(sent))]
    )
    logger.info("privacy_policy_read", chars=len(sent), seconds=round(time.monotonic() - started, 2))
    whole = _norm(text)
    quote = answer.quote.strip().strip('"').strip()
    shares = (
        answer.shares_for_marketing and len(quote) >= 20 and _norm(quote) in whole and bool(_OTHERS_RE.search(quote))
    )
    company = answer.company.strip()
    if not company or _norm(company) not in whole:
        company = company_in(text)
    return {"shares": shares, "quote": quote[:300] if shares else "", "company": company[:120], "chars": len(text)}


def policy_url(facts_links: dict[str, str], page_url: str) -> str | None:
    """
    The shop's own privacy policy page: on its own site, not a PDF and not the checked page.

    :param facts_links: ``PageFacts.policy_links``.
    :param page_url: The checked page's URL.
    :return: The policy's address without its query or fragment, or ``None``.
    """
    from unfret.facts import PageFacts  # noqa: PLC0415 - only for the helper's argument

    pages = page_urls(PageFacts(policy_links=facts_links), page_url, ("privacy",))
    return urldefrag(pages[0][1])[0].split("?")[0] if pages else None


class PrivacyPolicySkill(Skill):
    """The shop's privacy policy: linked at all, sharing or selling data for marketing, a company behind it."""

    name = "privacy_policy"
    description = (
        "Reads the shop's privacy policy for sharing or selling data for marketing and the company behind it."
    )
    page_types = STOREFRONTS
    retry = True
    # Whether a policy is linked is no feature: it is info only (unfret.levels.INFO), as common on honest shops.
    features = ("read", "shares_for_marketing", "names_company")

    def __init__(self, *, read: bool = True) -> None:
        """
        Configure the skill.

        :param read: Whether to read the policy (deep checks). The quick tier only tells whether one is linked.
        """
        self.read = read

    async def run(self, state: AnalysisState) -> SkillOutput:
        """
        Whether the shop links a privacy policy, and on deep checks what it says.

        :param state: Current graph state; uses ``facts``, ``url`` and ``page_type``.
        :return: The skill's features and findings.
        """
        facts = state["facts"]
        if facts.platform not in OWN_SITE_PLATFORMS:
            return self.not_applicable("Not a shop's own site: its privacy policy is the platform's.")
        linked = "privacy" in facts.policy_links
        observations: list[Observation] = []
        if not linked:
            observations.append(
                Observation(type="no_privacy_policy", evidence="No link to a privacy policy on the page.")
            )
        result: dict[str, Any] | None = None
        url = policy_url(facts.policy_links, state.get("url", "")) if linked else None
        if url and self.read and settings.privacy_policy and settings.network_lookups:
            result = await cached_fact(FACT_KIND, url, lambda: read_policy(url))
        if result:
            if result.get("shares"):
                quote = str(result.get("quote", ""))
                observations.append(
                    Observation(type="policy_shares_data", evidence=f'The privacy policy says: "{quote}"'[:500])
                )
            if not result.get("company"):
                observations.append(
                    Observation(
                        type="privacy_no_company",
                        evidence="The privacy policy names no company responsible for your data.",
                    )
                )
        return self.output(
            {
                "read": result is not None,
                "shares_for_marketing": bool(result and result.get("shares")),
                "names_company": bool(result and result.get("company")),
            },
            observations,
            note="The privacy policy says nothing of note." if result else "",
        )
