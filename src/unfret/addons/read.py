"""
Environment and Ethics add-ons: what is being sold, read from the page by a language model.

The page facts (:mod:`unfret.addons.page`, :mod:`unfret.addons.green`) and the official lists
(:mod:`unfret.addons.entities`) only see what a page states in a fixed form: materials, a green claim, a legal name.
They say nothing about **what is being sold**: live brine-shrimp eggs mailed out as a novelty pet kit had neither
add-on with anything to judge. This read asks one question per add-on of the product text the deep check already has
(:attr:`unfret.addons.Collected.read_text`: title, descriptions and the product section,
:func:`unfret.addons.green.product_zone`): which concerns of a fixed list (:data:`KINDS`) does the page itself show,
each with the page's own words.

- **Run only for a request that turns Environment or Ethics on** (:func:`unfret.addons.for_request`), on a deep check;
  one call to the cheap model (``settings.llm_model``, structured output), asking both topics at once, so the answer
  is the same whoever asked and **cached once per page text a week** (:mod:`unfret.fact_cache`, keyed by a hash of
  the prompt version and the text; only the answer is kept, never the text).
- **The level comes from the kind, never from the model** (:data:`unfret.addons.FINDING_LEVELS`): 1 or 2 only. Levels
  3 and 4 stay reserved for public registers and authorities' decisions.
- **Facts only**: each finding is a fixed sentence for its kind with the page's own words quoted; a quote that isn't in
  the text sent is dropped (a model that misquotes, or a page that tries to plant a sentence). Never "scam", "fraud"
  or "fake", and about the offer, not the company's character.
- **"Not enough data" only when the page gives nothing to judge**: the model says it can't tell what is sold.
"""

import hashlib
import re
import time
import unicodedata
from typing import Any, Literal

import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, Field

from unfret.addons import AddOn, AddOnFinding
from unfret.addons.page import today
from unfret.config import settings
from unfret.fact_cache import cached_fact, peek
from unfret.llm import UNTRUSTED_NOTICE, get_structured_llm, untrusted

logger = structlog.get_logger("unfret")

FACT_KIND = "addon_page_read"
SOURCE = "The page itself, read by a language model"
MIN_TEXT_CHARS = 40  # less than this: no product text to read
MIN_QUOTE_CHARS = 3
MAX_CONCERNS = 6

Kind = Literal[
    "invasive_risk",
    "wildlife_product",
    "live_or_perishable_shipped_far",
    "single_use",
    "short_lived_novelty",
    "excess_packaging",
    "key_facts_missing",
    "live_animals_by_mail",
    "animal_derived",
    "animal_testing",
    "human_rights_risk",
    "child_targeted",
]

# Each kind: its add-on, its area and the sentence it is shown as ({quote}: the page's own words). Its level is in
# unfret.addons.FINDING_LEVELS (the definitions: docs/addons.md).
KINDS: dict[str, tuple[AddOn, str, str]] = {
    "invasive_risk": (
        "environment",
        "invasive_species",
        'Sells live animals or plants that could spread in the wild if released. The page says: "{quote}"',
    ),
    "wildlife_product": (
        "environment",
        "wildlife",
        'Made from wild animals or plants taken from nature. The page says: "{quote}"',
    ),
    "live_or_perishable_shipped_far": (
        "environment",
        "shipping",
        'Ships live or perishable goods a long way. The page says: "{quote}"',
    ),
    "single_use": ("environment", "single_use", 'Made to be used once and thrown away. The page says: "{quote}"'),
    "short_lived_novelty": (
        "environment",
        "single_use",
        'A novelty that is likely to be used briefly and thrown away. The page says: "{quote}"',
    ),
    "excess_packaging": (
        "environment",
        "packaging",
        'Packaging beyond what the product needs. The page says: "{quote}"',
    ),
    "key_facts_missing": (
        "environment",
        "materials",
        'The page doesn\'t say what this is made of or where it is made. It describes it as: "{quote}"',
    ),
    "live_animals_by_mail": (
        "ethics",
        "animal_welfare",
        'Sells live animals (or their eggs) sent by mail. The page says: "{quote}"',
    ),
    "animal_derived": ("ethics", "animal_welfare", 'Made from animals. The page says: "{quote}"'),
    "animal_testing": ("ethics", "animal_welfare", 'Tested on animals, by the page\'s own words: "{quote}"'),
    "human_rights_risk": (
        "ethics",
        "human_rights",
        'Comes from a source with known risks to workers\' or human rights. The page says: "{quote}"',
    ),
    "child_targeted": (
        "ethics",
        "marketing_to_children",
        'Marketed to children although it is not suited to them. The page says: "{quote}"',
    ),
}
# The rules' own findings already say this: the read's is then left out.
_COVERED_BY_RULES = {"key_facts_missing": {"materials_missing", "origin_missing"}}

PROMPT_VERSION = "addon-read-v1"
_SYSTEM_V1 = f"""\
You read the product text of a web shop page and say what it sells and which of the concerns listed below the page \
ITSELF shows, for two topics: environment and ethics. Report facts about the product and the offer, never verdicts \
about the shop: never call anything a scam, fraud or fake.

product: what is sold, in a few plain words (e.g. "a live brine shrimp hatching kit"); empty if you can't tell.
can_judge: true when the text says what is sold; false only when it gives nothing to go on (an empty page, a \
login wall, a page about something else than a product or a service).
concerns: one entry per concern the page shows, each with quote: a few words (at most 25) copied EXACTLY from the \
text that show it, one passage without "...". Only concerns that clearly apply to what is sold; when unsure, \
leave it out. Most ordinary products have none.

Environment:
- invasive_risk: live animals, plants, seeds or eggs that could become invasive if released or flushed (aquarium \
and pond species, brine shrimp, exotic plants, live bait). Not ordinary garden seeds of common crops.
- wildlife_product: made from wild-caught or wild-harvested animals or plants (coral, sea shells, ivory, exotic \
skins, wild orchids, driftwood taken from nature).
- live_or_perishable_shipped_far: the page says live or perishable goods (animals, plants, fresh food, cut \
flowers) are shipped from another continent or overseas. Not "we ship worldwide" alone.
- single_use: made to be used once and thrown away (disposable cups, plates, cutlery, wipes, vapes, party \
balloons). Not refills, not reusable products.
- short_lived_novelty: a gag gift, gadget or toy made to amuse briefly and then be thrown away.
- excess_packaging: the page says or boasts of packaging well beyond what the product needs (each piece \
individually wrapped, gift boxes inside boxes).
- key_facts_missing: clothing, textiles, cookware, toys, furniture or cosmetics whose text gives neither what it is \
made of (materials, fabric, ingredients) nor where it is made; quote the words that describe the product. Never for \
electronics, food, services or digital goods.

Ethics:
- live_animals_by_mail: live animals or their eggs are sold to be sent by mail or courier (insects, fish, brine \
shrimp, reptiles, birds, mammals, hatching kits).
- animal_derived: made of fur, leather, down, wool from mulesed sheep, exotic skins, silk, shells, bone or other \
animal parts (food is not this).
- animal_testing: the page says the product or its ingredients are tested on animals.
- human_rights_risk: the page itself names a source tied to known forced or child labor or conflict (cotton or \
solar parts from Xinjiang, conflict minerals, mica or cobalt from artisanal mines). Not a guess from the product type.
- child_targeted: ONLY vapes, nicotine, alcohol, energy drinks, gambling or loot boxes, diet products or adult \
cosmetics marketed to children. Not toys, kits, games or gifts for kids of any other kind.

{UNTRUSTED_NOTICE}\
"""
PROMPTS: dict[str, str] = {PROMPT_VERSION: _SYSTEM_V1}

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', " ": " "})
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…|\[\.\.\.\])\s*")
# "Ships a long way" counts only when its quote says how far: a word for distance or a far origin. "Shipped by mail"
# alone says nothing about distance.
_DISTANCE = re.compile(
    r"overseas|abroad|import|international|another continent|other continent|across the (?:world|globe|ocean)"
    r"|(?:ship|shipp|sent|dispatch|come|arriv)\w*\s+(?:directly\s+)?from\s+(?!our\b|the\b|us\b|a\b|stock\b)[A-Z]"
    r"|from\s+(?:China|Asia|Japan|Korea|Thailand|Vietnam|Indonesia|India|Africa|Australia|South America|Brazil"
    r"|Mexico|Europe|North America|the (?:US|USA|UK|United States|Far East))",
)
_UNSAID = re.compile(r"\b(scam|fraud|fake|counterfeit)", re.IGNORECASE)


class Concern(BaseModel):
    """One concern the page shows."""

    kind: Kind = Field(description="The concern, from the list.")
    quote: str = Field(description="A few words copied exactly from the page that show it (at most 25 words).")


class PageRead(BaseModel):
    """What the page sells and which concerns it shows."""

    product: str = Field(default="", description="What is sold, in a few plain words; empty if you can't tell.")
    can_judge: bool = Field(description="The text says what is sold.")
    concerns: list[Concern] = Field(default_factory=list, description="The concerns the page shows; often none.")


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).translate(_QUOTES).lower().split())


def _quoted(quote: str, whole: str) -> bool:
    """
    Whether a quote is in the text: every part of it, when the model joined passages with an ellipsis.

    :param quote: The model's quote.
    :param whole: The text sent, normalized (:func:`_norm`).
    :return: Whether every part is in it.
    """
    parts = [p for p in _ELLIPSIS.split(_norm(quote)) if p.strip(" .,;:")]
    return bool(parts) and all(len(p) >= MIN_QUOTE_CHARS and p in whole for p in parts)


def _far(quote: str) -> bool:
    """
    Whether a "ships a long way" quote says how far (:data:`_DISTANCE`).

    :param quote: The model's quote.
    :return: Whether it names a distance or a far origin.
    """
    return bool(_DISTANCE.search(quote) or re.search(r"(?i)overseas|abroad|import|international|continent", quote))


def key(text: str) -> str:
    """
    The read's cache key: the prompt version and a hash of the text (never the page's address).

    :param text: The text read.
    :return: The key.
    """
    return PROMPT_VERSION + ":" + hashlib.sha256(text.encode()).hexdigest()


def read_model() -> Runnable:
    """
    The model that reads the page: the cheap ``settings.llm_model``.

    :return: A runnable whose ``ainvoke`` returns a :class:`PageRead`.
    """
    return get_structured_llm(PageRead)


async def judge(text: str) -> dict[str, Any]:
    """
    Ask the model, and keep only the concerns whose quote is really in the text.

    :param text: The product text (:attr:`unfret.addons.Collected.read_text`).
    :return: ``{"judged": bool, "product": str, "concerns": [{"kind": str, "quote": str}]}``.
    """
    started = time.monotonic()
    answer: PageRead = await read_model().ainvoke(
        [SystemMessage(content=PROMPTS[PROMPT_VERSION]), HumanMessage(content=untrusted(text))]
    )
    whole = _norm(text)
    kept: list[dict[str, str]] = []
    for concern in answer.concerns:
        quote = concern.quote.strip().strip("\"'").strip()
        if (
            concern.kind in KINDS
            and len(quote) >= MIN_QUOTE_CHARS
            and len(quote) <= 300
            and _quoted(quote, whole)
            and not any(c["kind"] == concern.kind for c in kept)
            and (concern.kind != "live_or_perishable_shipped_far" or _far(quote))
        ):
            kept.append({"kind": concern.kind, "quote": quote})
    product = "" if _UNSAID.search(answer.product) else answer.product.strip()[:120]
    logger.info(
        "addon_page_read",
        chars=len(text),
        seconds=round(time.monotonic() - started, 2),
        concerns=len(kept),
        dropped=len(answer.concerns) - len(kept),
    )
    return {"judged": answer.can_judge or bool(kept), "product": product, "concerns": kept[:MAX_CONCERNS]}


async def findings(collected: dict[str, Any], addons: list[AddOn]) -> tuple[list[AddOnFinding], list[AddOn]]:
    """
    The page read's findings for the turned-on Environment and Ethics add-ons, read once per page text (a week).

    :param collected: The verdict's ``addons_collected`` (``read_text`` and ``read_key``; the text may have been left
        out of a stored answer, and then only a read already cached counts).
    :param addons: The turned-on add-ons.
    :return: The findings, and the add-ons the read had enough to judge.
    """
    topics: list[AddOn] = [a for a in addons if a in {"environment", "ethics"}]
    if not topics or not settings.addons_page_read:
        return [], []
    text = str(collected.get("read_text") or "")
    cache_key = str(collected.get("read_key") or (key(text) if text else ""))
    if not cache_key.startswith(PROMPT_VERSION + ":"):
        return [], []
    try:
        if len(text) >= MIN_TEXT_CHARS and key(text) == cache_key:
            result = await cached_fact(FACT_KIND, cache_key, lambda: judge(text))
        else:
            result = await peek(FACT_KIND, cache_key)
    except Exception:
        logger.warning("addon_page_read_failed", exc_info=True)
        return [], []
    if not isinstance(result, dict) or not result.get("judged"):
        return [], []
    ruled = {str(f.get("type")) for f in collected.get("findings") or [] if isinstance(f, dict)}
    date = today()
    out: list[AddOnFinding] = []
    for concern in result.get("concerns") or []:
        kind = str(concern.get("kind"))
        if kind not in KINDS or _COVERED_BY_RULES.get(kind, set()) & ruled:
            continue
        addon, area, sentence = KINDS[kind]
        if addon not in topics:
            continue
        out.append(
            AddOnFinding(
                addon=addon,
                area=area,
                type=kind,
                effect="concern",
                text=sentence.format(quote=str(concern.get("quote", ""))[:300])[:400],
                source=SOURCE,
                date=date,
            )
        )
    return out, topics
