"""
One overall risk level per result, with the reasons that set it.

Levels: a higher number is always worse.

4. ``wont_arrive``: the order may never arrive (a shop that may not be real), card or personal data may be taken,
   or the product may be unsafe.
3. ``doesnt_work``: the product may not do what the page says (claims that don't add up, specs that contradict).
2. ``overpaying``: it may cost much more than it is worth (generic goods relabelled, dropship markup, hidden costs,
   poor quality).
1. ``manipulation``: pressure and tricks (fake countdowns and scarcity, misleading discounts, fake reviews).
0. ``none``: no concern found.

**Strength.** Each finding is ``strong`` (seen alone, it makes its kind of problem likely: a VAT number that can't
exist, a Safety Gate alert, a countdown that resets) or ``weak`` (honest shops have it too: a brand-new domain, no
ratings yet, no imprint). A weak finding bears out its level only next to a strong finding of the same or a higher
level, or when the scorer is sure the page is bad (:func:`backed`, :func:`scorer_sure`); otherwise it is shown as a
reason, but the level doesn't rest on it and the card doesn't mark its area. Two things move a level that are not
levels themselves:

- **Combining.** Smaller problems add up: a page with problems at levels 1, 2 and 3 together counts as level 4
  (it doesn't work, costs too much and pushes you to buy anyway). Only findings that bear out their level count,
  and at least one of them must be strong.
- **Payment** is a modifier that only raises (Floris, 2026-12-19): a page offering no payment you can dispute (only
  bank transfer, crypto, gift cards, cash up front) raises the level by one; card or PayPal alongside bank transfer
  is not raised, and level 4 stays 4. Payment protection (card, PayPal, buyer protection, chargeback, a real return
  address) never lowers a level: it goes into the advice only.

**Who sets the level.** Checks only emit findings; a model sets the answer: the level judge
(:mod:`unfret.level_judge`) when it is on, a level classifier once one is trained on level labels. Until then the
level is a *translation of the band* the scorer set (:func:`from_band`, ``source="band"``): level 4 at "Serious
concerns", otherwise the level the findings point at, combined and modified as above. "Looks fine" is no concern
unless a finding seen on the page or elsewhere points at level 3 or 4 (a Safety Gate alert, a VAT number that
can't exist): the scorer may give such a finding no weight, and the band never hides it. The same holds when a key
step didn't finish (the assessment is degraded): the level is then what the findings that did come in point at,
never lower because the rest is missing. :data:`FINDING_LEVELS` is data (what each finding is evidence for, how
strongly, and the card's order), not a rule that sets the answer by itself.

The level always comes with its reasons (``because``): the findings that drove it, by level, and the combining or
protection step in words when one applied. The texts never call a shop a scam.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, Field

LevelKey = Literal["wont_arrive", "doesnt_work", "overpaying", "manipulation", "none"]
Direction = Literal["raised", "lowered"]
LevelSource = Literal["band", "judge", "classifier"]

NONE = 0
LEVELS: tuple[int, ...] = (1, 2, 3, 4)
KEYS: dict[int, LevelKey] = {4: "wont_arrive", 3: "doesnt_work", 2: "overpaying", 1: "manipulation", 0: "none"}
LEVEL_OF_KEY: dict[str, int] = {v: k for k, v in KEYS.items()}


Strength = Literal["strong", "weak"]


@dataclass(frozen=True)
class FindingLevel:
    """What one finding (a card reason's type) is evidence for, and how strongly."""

    level: int | None  # 1–4, or None: not a level of its own (a modifier, or a note)
    modifier: Direction | None = None  # "raised": no payment you can dispute (nothing lowers a level)
    # strong: the finding alone makes its kind of problem likely; weak: common among honest shops and sellers too, so
    # it bears its level out only next to a strong finding or a scorer sure the page is bad (:func:`backed`). None
    # for what has no level of its own.
    strength: Strength | None = None


def _table(level: int | None, keys: str, modifier: Direction | None = None) -> dict[str, FindingLevel]:
    """One level's findings: ``keys`` are ``type:s`` (strong) or ``type:w`` (weak); modifiers have no strength."""
    out: dict[str, FindingLevel] = {}
    for key in keys.split():
        name, _, mark = key.partition(":")
        strengths: dict[str, Strength] = {"s": "strong", "w": "weak"}
        strength = strengths[mark] if level is not None else None
        out[name] = FindingLevel(level, modifier, strength)
    return out


# Every card reason type (``copy/en.json`` "reasons"), what it is evidence for and how strongly (``:s`` strong, ``:w``
# weak). Data for the level judge, the classifier's features and the card's order; not a rule that sets the answer.
#
# Strength (Floris, 2026-11-30). Strong: seen alone, the finding makes its kind of problem likely: a false or
# impossible statement (a VAT or KvK number that can't exist, "founded 1998" on a new domain, a claim the audit
# disproved), a deliberate trick (hidden text for AI checks, a countdown that resets, a pre-ticked paid extra), an
# authority's record (Safety Gate) or Unfret's own records over days (a 'was' price never charged, stock that keeps
# going back up), or a link to other bad pages (shops sharing a pixel, the same ad text or phone number in many ads).
# Weak: honest shops, sellers and tradespeople have it too, often: a young domain or account, few or no ratings,
# something missing from the page (an imprint, a return policy, a KvK number, a street address), a stock photo, an
# unknown brand, delivery from abroad, a countdown or a big discount by itself. A weak finding is still shown; it
# only sets a level next to a strong finding of that level or higher, or when the scorer is sure the page is bad.
#
# Checked on the corpus (a replay of the 3,497 labelled pages with recorded LLM answers, no new calls; registry
# lookups from the deep-check results), share of scam / junk / legit pages each fired on. Weak ones fire on legit
# pages too: missing_trust_info 39 / 9 / 14%, countdown 18 / 7 / 10%, generic_brand 3 / 23 / 4%, seller_not_brand
# 0 / 6 / 4%, word_soup 8 / 62 / 6%, review_shape 0 / 18 / 3%, no_withdrawal 20 / 15 / 5%. Strong ones almost only
# on scam or junk pages: pushy_copy 14 / 1 / 0.5%, fake_urgency_app 8 / 0.1 / 0.3%, generic_product 10 / 21 / 1%,
# supplier_links 1 / 28 / 1%, implausible_claims 13 / 6 / 0.8%, review_import_app 10 / 1 / 0.3%. The corpus can't
# measure the young-domain findings fairly (its legit shops were picked for an old domain: new_domain and
# short_registration fired on none of them), so those are weak by what honest new shops look like; rare findings
# are set by what they establish (above).
FINDING_LEVELS: dict[str, FindingLevel] = {
    # 4 · won't arrive / a shop that may not be real / data theft / unsafe
    **_table(
        4,
        # Strong: statements that can't be true, deliberate tricks, an authority's alert, links to other new shops.
        # A price far below the usual for the same barcode is the fake shop's lure; an address in another country
        # than the one the shop claims, and an old address that showed something else months ago, are lies about who
        # sells. Weak: a young or short registration, missing shop details or imprint (absences), a mailbox or shared
        # (virtual office) address, a store mentioned without an address: all common among small honest shops.
        "new_domain:w domain_repurposed:s short_registration:w invalid_vat:s founded_contradicted:s "
        "far_below_market:s seller_lookalike:s linked_new_shops:s missing_trust_info:w no_imprint:w hidden_ai_text:s "
        "safety_gate_alert:s brand_photo_reused:s mailbox_address:w store_without_address:w shared_address:w "
        "origin_contradicted:s "
        # Clone shops: a template known fake shops share, an address that imitates a brand the page sells, another
        # shop's photos loaded from its Shopify store (on the corpus each fired on under 0.1% of trust-list shops).
        "shared_template:s domain_lookalike:s hotlinked_photos:s "
        # peer-to-peer ads. Strong: a photo, text or phone number seen in other ads, a seller who says they're
        # abroad, a price far below the usual, a burst of ads on a new account, wording that moves the deal off the
        # platform. Weak: a new account, no or low ratings, slow replies, shipping only, asking to chat by phone, a
        # shop's photo of a new item, little to go on: what most private sellers' ads look like.
        "p2p_photo_in_other_ads:s p2p_seller_abroad:s p2p_price_far_below:s p2p_new_account:w p2p_listing_burst:s "
        "p2p_duplicate_text:s p2p_shared_contact:s p2p_contact_outside:w p2p_llm_off_platform:s p2p_low_rating:w "
        "p2p_no_ratings:w p2p_little_known:w p2p_slow_responses:w p2p_shipping_only:w p2p_photo_on_shops:w "
        # service providers. Strong: town landing pages without an address, one company behind sites under other
        # local names, a KvK number that can't exist, a page that says the tradesperson isn't local. Weak: a new
        # site or profile, few reviews, slow replies, a national number, a trade-and-town name, a stock photo, a
        # missing street address, KvK or licence number, two company names (a trade name and a legal one), an
        # address in the next town, details on request, a shared (virtual office) address.
        "doorway_pages:s linked_sites:s copied_photo:w new_site:w kvk_malformed:s kvk_missing:w licence_no_number:w "
        "names_differ:w no_street_address:w new_on_platform:w few_platform_reviews:w low_response_rate:w "
        "service_little_known:w not_local:s trade_town_name:w national_number_only:w address_elsewhere:w "
        "details_on_request:w unproven_profile:w shared_address_sites:w",
    ),
    # 3 · doesn't work: false claims, specs that contradict each other or the photos
    # Strong: a claim the audit disproved, photos that show fewer pieces or a smaller item than stated, "Made in USA"
    # on goods shipped from overseas, a price that belongs to another item, hard-to-believe claims (the content
    # read's impression, but on the corpus 13% of scam pages and under 1% of legit ones; an established shop's one
    # such note is already dropped, shopper.build). Weak: a title of search terms (62% of junk pages, but also 5% of
    # legit ones: common on marketplaces), visible text addressed to AI tools, the note on details that don't
    # match, and a photo of a result the product can't give (the vision model's judgement: an honest maker's sample
    # shot can look professional too).
    **_table(
        3,
        "claim_contradicted:s implausible_claims:s data_inconsistency:w photo_count_mismatch:s photo_size_mismatch:s "
        "photo_result_mismatch:w "
        "origin_doubt:s word_soup:w ai_text:w variant_bait_price:s",
    ),
    # 2 · overpaying: generic goods relabelled, dropship markup, hidden costs, costly returns, poor quality
    # Strong: a product read as generic factory goods, a brand with no presence anywhere, the same photo under other
    # brand names, wholesale-site links or images on the page, a checkout total above the page's price, a costly
    # restocking fee, a premium-rate number, a near-free call-out fee, a low rating from many reviews, installments
    # that add up to more than the cash price. Weak: an unknown brand, the same (supplier's) photo on other shops,
    # dropshipping tools, shipping from far, long delivery, a reseller rather than the brand, fees shown at checkout,
    # no prices or a price set on site (each common among honest resellers and tradespeople), an interest rate stated
    # for installments that can't be added up (the plan shown may still be 0%).
    **_table(
        2,
        "generic_brand:w generic_product:s brand_no_presence:s rebranded_photo:s photo_reused:w "
        "dropshipping_tools:w supplier_links:s ships_from_far:w long_delivery:w seller_not_brand:w drip_pricing:s "
        "late_fees:w restocking_fee:s premium_number:s bait_callout:s vague_pricing:w quote_on_site:w "
        "low_platform_rating:s installment_markup:s installment_interest:w",
    ),
    # 2: returns that cost a lot or can't be made (the money is the buyer's risk; the payment modifier is separate).
    # Strong: returns that must go abroad. Weak: a return address only on request, no return or withdrawal policy
    # found (absences).
    **_table(2, "returns_abroad:s return_address_withheld:w no_return_policy:w no_withdrawal:w"),
    # 1 · manipulation: pressure, fake scarcity, misleading discounts, fake or inflated reviews
    # Strong: tricks seen working (a countdown that resets, an urgency app, a pre-ticked paid extra, pushy sales
    # talk, a never-ending sale), discounts Unfret's records or the 30-day low disprove, implausible discounts,
    # reviews or testimonials that repeat each other or other shops', placeholder names, a review count the listing's
    # age can't explain. Weak: a countdown or big discount by itself (real sales have them), a discount on a
    # recommended price, a J-shaped rating pattern (common on real products too), reviews about another variant,
    # emergency promises, testimonials from one week or all five stars, and the notes. An imported-reviews tool is
    # strong by the corpus (10% of scam pages, 0.3% of legit ones): the reviews aren't this shop's.
    **_table(
        1,
        "timer_resets:s fake_urgency_app:s countdown:w preticked_addon:s pushy_copy:s big_discount:w "
        "was_never_charged:s was_price_unseen:s discount_always_on:s implausible_discount:s reference_anchor:w "
        "marketplace_reference:w brand_reference:w disclosed_reference:w permanent_sale:s review_velocity:s "
        "review_shape:w duplicate_reviews:s off_topic_reviews:w review_import_app:s "
        "copied_reviews_elsewhere:s variants_grouped:w emergency_pressure:w copied_testimonials:s placeholder_names:s "
        "testimonial_dates:w all_five_testimonials:w "
        # A shop page's items: reductions of 80% or more on several (strong); the same cut on nearly all, and prices
        # that end in odd cents as if computed (weak: across-the-board sales and converted prices are honest too).
        "inflated_reference:s uniform_discount:w computed_prices:w",
    ),
    # 1: an "only N left" that never changes, or keeps going back up, across days (Unfret's records of the page)
    **_table(1, "scarcity_resets:s scarcity_static:s"),
    # Protection modifiers: payment you can't get back raises the level
    **_table(
        None,
        "irreversible_payment_only p2p_advance_payment p2p_untraceable_payment p2p_protection_refused "
        "p2p_bank_transfer upfront_payment cash_only",
        "raised",
    ),
    # The scorer's small signs standing in as one reason: no level of its own
    "overall": FindingLevel(None),
}
# Positives that give recourse (card or platform payment, buyer protection, pickup): shown and used in the advice,
# but they never lower the level (Floris, 2026-12-19).
RECOURSE_POSITIVES: frozenset[str] = frozenset({"protected_payment", "p2p_protection", "p2p_pickup"})
# Things missing from the page (= unfret.shopper.ABSENCE_REASONS): evidence the scorer weighs, not something seen, so
# they never lift a "Looks fine" page off no concern by themselves.
ABSENCES: frozenset[str] = frozenset({"no_withdrawal", "no_return_policy", "no_imprint", "missing_trust_info"})
# Notes the card shows but that never carry a level by themselves (a contradiction judged immaterial, a reference
# price the shop discloses): they are listed under the level, never the reason for it.
NOTES: frozenset[str] = frozenset(
    {"data_inconsistency", "variants_grouped", "marketplace_reference", "brand_reference", "disclosed_reference"}
)


# Finding types a shopper can mark as missing in a "Wrong result?" report: every card reason but the scorer's small
# signs ("overall", not a finding of its own). GET /v1/catalogue/findings lists them.
MARKABLE: tuple[str, ...] = tuple(t for t in FINDING_LEVELS if t != "overall")


def level_of(reason_type: str) -> int | None:
    """
    The level a finding is evidence for.

    :param reason_type: A card reason's type.
    :return: 1–4, or ``None`` (a modifier, the small signs, or a type this table doesn't know).
    """
    entry = FINDING_LEVELS.get(reason_type)
    return entry.level if entry else None


def strength_of(reason_type: str) -> Strength | None:
    """
    How strongly a finding bears out its level (:data:`FINDING_LEVELS`).

    :param reason_type: A card reason's type.
    :return: ``strong``, ``weak``, or ``None`` (no level of its own, or a type this table doesn't know).
    """
    entry = FINDING_LEVELS.get(reason_type)
    return entry.strength if entry else None


def scorer_sure(risk: float | None, confidence: float | None) -> bool:
    """
    Whether the scorer is sure the page is bad: what lets weak findings bear out their level without a strong one.

    Its calibrated risk (the probability that the page is unreliable) at least 0.5, and its confidence at least the
    level judge's own cut for a clear case (``settings.level_judge_below_confidence``, 0.5): the same confidence
    that lets the classifier decide without the judge. The confidence is ``|2p - 1|`` scaled by how much of the page
    was measured (:func:`unfret.scoring.score`), so this needs a calibrated risk of 0.75 or more even on a fully
    measured page, and more on a partly measured one; a degraded check (confidence capped at 0.3) is never sure.
    On a replay of the labelled corpus, 95% of the pages above that cut were unreliable (574 pages: 298 scam, 247
    junk, 29 legit), against 54% of all 2,860 scored pages; the scorer's release notes give 100% for "Serious
    concerns" (risk 0.75 at confidence 0.6). The cut is the judge's own, not tuned on pages. No scorer (peer-to-peer
    ads, service providers): never sure.

    :param risk: The scorer's calibrated risk (0-1), or ``None``.
    :param confidence: Its confidence (0-1), or ``None``.
    :return: Whether it is sure the page is bad.
    """
    from unfret.config import settings  # noqa: PLC0415 - kept out of the import path of the copy catalogue

    if risk is None or confidence is None:
        return False
    return risk >= 0.5 and confidence >= settings.level_judge_below_confidence


def strength_on() -> bool:
    """
    Whether findings' strength counts (``settings.finding_strength``, ``UNFRET_FINDING_STRENGTH``).

    Off, every finding bears out its level as before strengths existed: :func:`backed` keeps them all,
    :func:`unbacked` is empty, :func:`combine` and :func:`supported` don't ask for a strong finding, and the level
    judge gets its earlier prompt without strengths.

    :return: Whether strength counts.
    """
    from unfret.config import settings  # noqa: PLC0415 - kept out of the import path of the copy catalogue

    return settings.finding_strength


def backed(types: Iterable[str], *, sure: bool = False) -> list[str]:
    """
    The findings that bear out their level: the strong ones, and the weak ones a strong finding or the scorer backs.

    A weak finding (:func:`strength_of`) is common among honest shops too (a brand-new domain, no ratings yet), so
    it supports its level only next to a strong finding of the same or a higher level, or when the scorer is sure
    the page is bad (:func:`scorer_sure`). Otherwise it is still shown as a reason, but the level doesn't rest on it
    and its area isn't marked. Notes and modifiers carry no level and are left out.

    :param types: The finding types (card reason types).
    :param sure: The scorer is sure the page is bad.
    :return: The types that bear out their level, in the given order.
    """
    found = [t for t in dict.fromkeys(types) if t not in NOTES and level_of(t) is not None]
    if not strength_on():
        return found
    strongest = max((level_of(t) or 0 for t in found if strength_of(t) == "strong"), default=0)
    return [t for t in found if sure or strength_of(t) == "strong" or (level_of(t) or 0) <= strongest]


def unbacked(types: Iterable[str], *, sure: bool = False) -> list[str]:
    """
    The weak findings that don't bear out their level (:func:`backed`): shown on the card, never the level's reason.

    :param types: The finding types.
    :param sure: The scorer is sure the page is bad.
    :return: Those types, in the given order.
    """
    kept = set(backed(types, sure=sure))
    return [t for t in dict.fromkeys(types) if t not in NOTES and level_of(t) is not None and t not in kept]


def order_key(reason_type: str) -> int:
    """
    The card's sort key for a reason: the highest (worst) level first, reasons without a level last.

    :param reason_type: A card reason's type.
    :return: The key.
    """
    level = level_of(reason_type)
    return -level if level is not None else 1


class LevelReason(BaseModel):
    """One finding behind the level."""

    type: str = Field(description="The card reason's type (the same as in verdict.reasons).")
    level: int | None = Field(
        description="The level this finding is evidence for (1–4, higher is worse), or null for a modifier."
    )
    title: str = Field(description='The finding in words: "Fake countdown".')
    source: str | None = Field(
        default=None,
        description='Where the evidence comes from, in words, as on the card\'s reasons: "The page", '
        '"Domain registry (RDAP)", …',
    )


class LevelModifier(BaseModel):
    """Protection moved the level."""

    # "lowered" is no longer set (payment protection never lowers a level); kept so the pinned schemas stay the same.
    direction: Direction = Field(description="raised (payment you can't get back) or lowered (recourse).")
    type: str = Field(description="The reason (or positive) type behind it: irreversible_payment_only, …")
    text: str = Field(description='In words: "Raised: only payments you can\'t get back."')


class Risk(BaseModel):
    """The overall risk level and why."""

    level: int = Field(ge=0, le=4, description="0 no concern found, then 1 to 4: higher is worse.")
    key: LevelKey = Field(description="wont_arrive, doesnt_work, overpaying, manipulation or none.")
    label: str = Field(description='The level in words: "May not arrive, or may not be safe", …')
    because: list[LevelReason] = Field(
        default_factory=list, description="The findings that drove the level, ordered by level (most serious first)."
    )
    combined: str | None = Field(
        default=None,
        description="Set when lower-level problems together moved the level up: which ones, in words.",
    )
    modifier: LevelModifier | None = Field(default=None, description="Set when protection raised or lowered it.")
    explanation: str = Field(
        description='One line, naming what the level rests on, worst first, two and how many more: "Level 4 '
        "because: a claim that doesn't add up, far below the usual price and 1 more. Raised: Only payments you can't "
        'get back." Empty when the level rests on nothing that can be named (clients then show the headline).'
    )
    source: LevelSource = Field(
        description="Who set it: band (translated from the scorer's band, until a level model is on), judge (the "
        "level judge), classifier (a level classifier)."
    )
    confidence: float | None = Field(default=None, ge=0, le=1, description="The model's confidence, when it has one.")
    judged: Literal["unsure", "disagrees", "always"] | None = Field(
        default=None,
        description="Why the level judge ran: unsure (the classifier's confidence was low, or there is no classifier) "
        "or disagrees (a finding points at a level well above the classifier's), or always (it runs on every complete "
        "deep check, UNFRET_LEVEL_JUDGE_MODE=always). Null: the judge didn't run.",
    )
    changed_from: int | None = Field(
        default=None,
        ge=0,
        le=4,
        description="The classifier's level, when the level judge set a different one; null when it kept it.",
    )
    raised_by: list[Literal["environment", "ethics", "data"]] | None = Field(
        default=None,
        description="The turned-on add-ons (the request's addons) whose level is the overall level, above the "
        'consumer protection level: then label is "Level 4 · Raised for Ethics" instead of the level\'s usual name, '
        "and verdict.addons.protection keeps the consumer protection level. Null when none did.",
    )


@cache
def level_copy() -> dict[str, Any]:
    """
    The level texts of the copy catalogue (``copy/en.json`` "levels").

    :return: The texts.
    """
    from unfret.shopper import catalogue  # noqa: PLC0415 - shopper imports this module

    return dict(catalogue()["levels"])


def title_of(reason_type: str, titles: dict[str, str] | None = None) -> str:
    """
    A reason's (or positive's) title: as the card shows it, else the catalogue's.

    :param reason_type: The type.
    :param titles: Titles as the card shows them, by type.
    :return: The title.
    """
    from unfret.shopper import catalogue  # noqa: PLC0415 - shopper imports this module

    if titles and reason_type in titles:
        return titles[reason_type]
    copy = catalogue()
    entry = copy["reasons"].get(reason_type) or copy["positives"].get(reason_type) or {}
    return str(entry.get("title", reason_type))


def combine(levels: Iterable[int], *, strong: bool = True) -> int | None:
    """
    The combining step: problems at levels 1, 2 and 3 together count as level 4.

    Only findings that bear out their level take part (:func:`backed`), and reaching level 4 this way needs at least
    one strong finding among them: weak signals together don't make a shop look fake.

    :param levels: The levels found (1–4), of findings that bear them out.
    :param strong: At least one of those findings is strong (not asked for when :func:`strength_on` is off).
    :return: 4 when they combine upward, else ``None``.
    """
    strong = strong or not strength_on()
    found = set(levels)
    return 4 if strong and 4 not in found and {1, 2, 3} <= found else None


def supported(
    level: int,
    used: Iterable[str],
    *,
    combined: Iterable[str] = (),
    modifier: Direction | None = None,
    sure: bool = False,
) -> int:
    """
    The level the findings it rests on support: the answer's own level when they bear it out, else the nearest one.

    The level is a kind of problem, not a degree of worry: it is the most serious level among the findings it rests on
    that bear out their level (:func:`backed`: strong findings, and weak ones next to a strong finding of that level
    or higher, or with the scorer ``sure`` the page is bad; notes and modifiers carry none), one step more for each
    lower-level problem combining upward (:func:`combine` reaches 4 from levels 1, 2 and 3, with a strong finding
    among them) and for payment you can't get back. Payment protection never lowers it (a "lowered" modifier is
    ignored: the floor is the level the findings bear out). A level
    outside that range would say "may not work as described" because of a brand-new web shop, or "may not arrive"
    because of a brand-new web shop alone, so it is moved to the nearest level the findings support. Without any such
    finding there is no concern.

    :param level: The level as answered (0-4).
    :param used: The finding types it rests on.
    :param combined: The finding types that combined upward, if any.
    :param modifier: The payment step, if any (only "raised" moves the level).
    :param sure: The scorer is sure the page is bad (:func:`scorer_sure`).
    :return: The level, 0-4.
    """
    if not strength_on():
        found = [lv for t in used if t not in NOTES and (lv := level_of(t)) is not None]
        if not found:
            return NONE
        base = max(found)
        combining = [lv for t in combined if (lv := level_of(t)) is not None]
        high = 4 if combine([*found, *combining]) is not None else base + (1 if len(set(combining)) >= 2 else 0)
    else:
        found, base, high = _supported_strength(list(used), list(combined), sure=sure)
        if not found:
            return NONE
    if modifier == "raised":
        high += 1
    return min(max(level, base), high, 4)


def _supported_strength(used: list[str], combined: list[str], *, sure: bool) -> tuple[list[int], int, int]:
    """
    :func:`supported` with strengths: the levels found, the base level and the highest level they bear out.

    :param used: The finding types the level rests on.
    :param combined: The finding types that combined upward.
    :param sure: The scorer is sure the page is bad.
    :return: The levels found (empty: no concern), the base and the high level before the protection step.
    """
    kept = backed([*used, *combined], sure=sure)
    found = [lv for t in kept if t in used and (lv := level_of(t)) is not None]
    if not found:
        return [], 0, 0
    base = max(found)
    strong = any(strength_of(t) == "strong" for t in kept)
    combining = [lv for t in combined if t in kept and (lv := level_of(t)) is not None]
    if combine([*found, *combining], strong=strong) is not None:
        return found, base, 4
    high = base + (1 if len(set(combining)) >= 2 else 0)
    if not strong:
        high = min(high, max(base, 3))  # weak findings together never reach level 4
    return found, base, high


def _lowered(title: str) -> str:
    """A title inside a sentence: "Fake countdown" → "fake countdown"; "EU…" and "'Made in USA'…" stay as they are."""
    first = title.split(" ", 1)[0]
    return title[0].lower() + title[1:] if first[:1].isupper() and first[1:] == first[1:].lower() else title


def named(titles: Sequence[str], *, most: int = 2) -> str:
    """
    Findings in a sentence, worst first as given: at most two by name, then how many more.

    "fake countdown", "fake countdown and unknown brand", "brand-new web shop, hidden text to fool checks and 3 more".

    :param titles: The findings' titles (catalogue wording), worst first.
    :param most: How many to name before "and N more".
    :return: The words; empty without any.
    """
    words = [_lowered(t) for t in dict.fromkeys(titles) if t]
    copy = level_copy()
    if len(words) > most:
        words = [*words[:most], str(copy["more"]).format(count=len(words) - most)]
    if len(words) <= 2:
        return f" {copy['and']} ".join(words)
    return f"{', '.join(words[:-1])} {copy['and']} {words[-1]}"


def explain(
    level: int,
    because: list[LevelReason],
    *,
    combined: str | None,
    modifier: LevelModifier | None,
    signs: Sequence[str] = (),
) -> str:
    """
    The level's one-line explanation, naming what it rests on ("Level 1 because: fake countdown and 2 more.").

    The findings behind the level, worst first (:func:`named`); without any, the scorer's small signs it rests on, by
    name ("a brand we don't know"). With neither, no "because" line at all (never a vague "small signs"): only the
    protection step, if any, else nothing (clients then show the verdict's headline).

    :param level: 0–4.
    :param because: The findings behind it, worst first.
    :param combined: The combining step in words, if any.
    :param modifier: The protection step, if any.
    :param signs: The scorer's small signs in words (:func:`unfret.shopper.sign_text`), strongest first.
    :return: The line, or ``""``.
    """
    copy = level_copy()
    if level == NONE:
        return str(copy["none_explanation"])
    reasons = combined or named([r.title for r in because if r.level is not None]) or named(list(signs))
    parts = [str(copy["because"]).format(level=level, reasons=reasons)] if reasons else []
    if modifier:
        parts.append(modifier.text)
    return " ".join(parts)


def from_band(
    band: str,
    reason_types: Iterable[str],
    *,
    positive_types: Iterable[str] = (),
    titles: dict[str, str] | None = None,
    told_only: Iterable[str] = (),
    degraded: bool = False,
    signs: Sequence[str] = (),
    sure: bool = False,
) -> Risk:
    """
    The level as a translation of the scorer's band, until a level model sets it (``source="band"``).

    The most serious level the findings that bear out their level point at (:func:`backed`: strong findings, and weak
    ones next to a strong finding of that level or higher, or with the scorer ``sure`` the page is bad), level 4 at
    "Serious concerns" (which the scorer reserves for pages it is sure about), combined upward (:func:`combine`, which
    needs a strong finding to reach 4) and raised one step when the page offers no payment you can dispute. Payment
    protection (card, PayPal, buyer protection, a real return address) never lowers the level: a chargeback doesn't
    undo a bad product or stolen card details, so it goes into the advice only. The band never caps the level below the
    findings it names: "Level 3 because: Safety Gate alert" would contradict itself, so a "Worth a look" page with a
    strong level-4 finding is level 4, and the level judge (when on) decides whether that finding matters. A weak
    finding nothing backs (a brand-new web shop, and nothing else that says the shop may not be real) is shown, but
    the level doesn't rest on it: it is left out of ``because`` (and so of the card's marks).

    "Looks fine" is no concern, unless a finding seen on the page or elsewhere that bears out its level points at
    level 3 or 4 (not a thing missing from the page, :data:`ABSENCES`, nor one the verdict only tells,
    ``told_only``): the scorer may weigh it at nothing (Safety Gate alerts), so the band can't vouch for it, and the
    page is translated as "Worth a look". With ``degraded`` (a key step didn't finish), such a finding at any level
    does the same: the level is what is known, never lower because the rest is missing.

    :param band: reliable, concerns, careful or junk_or_scam.
    :param reason_types: Every reason that fired (not only the three shown), strongest first.
    :param positive_types: The positives shown (payment protection among them never lowers the level).
    :param titles: Reason titles as the card shows them (by type); the catalogue's otherwise.
    :param told_only: Reasons the verdict shows but doesn't weigh (a claim that only contradicts the page).
    :param degraded: A key step didn't finish (:attr:`unfret.scoring.Assessment.degraded`).
    :param signs: The scorer's small signs in words, strongest first: what a level without findings rests on.
    :param sure: The scorer is sure the page is bad (:func:`scorer_sure`); "Serious concerns" counts as sure.
    :return: The risk.
    """
    titles = titles or {}
    types = list(dict.fromkeys(reason_types))
    copy = level_copy()
    sure = sure or band == "junk_or_scam"
    weighed = backed(types, sure=sure)
    left_out = set(unbacked(types, sure=sure))
    if band == "reliable":
        quiet = ABSENCES | set(told_only)
        seen = [t for t in weighed if t not in quiet and (degraded or (level_of(t) or 0) >= 3)]
        if not seen:
            return Risk(
                level=NONE,
                key="none",
                label=copy["labels"]["none"],
                explanation=copy["none_explanation"],
                source="band",
            )
        band = "concerns"  # the band can't vouch for what it gave no weight: translated as "Worth a look"
    found = sorted({lv for t in weighed if (lv := level_of(t)) is not None})
    level = found[-1] if found else 1  # only the scorer's small signs (or weak findings nothing backs): the mildest
    combined_text: str | None = None
    if combine(found, strong=any(strength_of(t) == "strong" for t in weighed)) is not None:
        level = 4
        parts = [title_of(next(t for t in weighed if level_of(t) == lv), titles) for lv in (3, 2, 1)]
        combined_text = str(copy["combined"]).format(reasons=named(parts, most=len(parts)))
    if band == "junk_or_scam":
        level = 4
    modifier: LevelModifier | None = None
    del positive_types  # payment protection never lowers the level (Floris, 2026-12-19): advice only
    raising = next((t for t in types if (e := FINDING_LEVELS.get(t)) and e.modifier == "raised"), None)
    if raising and level < 4:
        level += 1
        modifier = LevelModifier(
            direction="raised", type=raising, text=str(copy["raised"]).format(reason=title_of(raising, titles))
        )
    because = sorted(
        (
            LevelReason(type=t, level=level_of(t), title=title_of(t, titles))
            for t in types
            if t != "overall" and t not in left_out
        ),
        key=lambda r: order_key(r.type),
    )
    return Risk(
        level=level,
        key=KEYS[level],
        label=copy["labels"][KEYS[level]],
        because=because,
        combined=combined_text,
        modifier=modifier,
        explanation=explain(level, because, combined=combined_text, modifier=modifier, signs=signs),
        source="band",
    )
