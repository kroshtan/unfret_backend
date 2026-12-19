"""
Payment in installments that costs more than paying at once.

Shops offer to split the price: "4 payments of $25", "or 10 x $12", "3 Raten à 39,99 €", "in 3 termijnen van
€ 33,33", "10 splátek po 1 200 Kč", "12 rater á 99 kr.", "$12/mo for 12 months". When the installments (plus any
down payment or fee in the same offer) add up to more than the cash price, the shopper pays more for the same item,
whether or not the page says "interest": "10 payments of $12" for a $100 item is $120, 20% more. Plans whose
installments add up to the price (Klarna's or Afterpay's "pay in 4", a 0% plan) are no finding.

The cash price the offer is measured against is, in order: the price written right before the offer ("$100 or 4
payments of $25"), else the page's price (``PageFacts.price``). The variant picker's prices count too: an offer
that adds up to any price on the page is a fair plan for that option, and an offer above the page's price is
measured against the dearest option it could belong to. An offer that adds up to far more than the price it is
measured against (3x a price written next to it, 1.5x the page's price) is taken to belong to another item (a
bundle, a product in a carousel) and left alone.

Where no offer can be added up but the page states an interest rate above 0% for paying over time ("19.99% APR",
"Sollzinssatz 9,9 %", "JKP 14%", "RPSN 15,2 %", "ÅOP 19,9 %"), that is a weaker finding of its own. A range from
0% ("0-36% APR") may be a 0% plan and doesn't count.

Patterns know English, German, Dutch, Czech and Danish. Offers drawn only by a payment provider's script (on-site
messaging widgets) are not in the page text and aren't seen. Findings only: the level comes from the level judge.
"""

import re
from dataclasses import dataclass

from unfret.facts._parse import parse_number
from unfret.facts.schema import PageFacts
from unfret.graph.skills import STOREFRONTS, Observation, Skill, SkillOutput
from unfret.graph.state import AnalysisState

_MAX_TEXT = 200_000
# How far an offer and the price, down payment or fee that go with it may be apart, in characters.
_NEAR = 60
# An offer that adds up to more than this times the price measured against belongs to another item.
_MAX_RATIO_LOCAL = 3.0
_MAX_RATIO_PAGE = 1.5
# Rounding: a cent per installment, or half a percent of the price, whichever is more.
_CENT = 0.01
_ROUNDING_SHARE = 0.005

# ── Amounts ───────────────────────────────────────────────────────────────────
# A currency before the number ("$25", "€ 33,33", "US$ 12", "EUR 39.99") or after it ("39,99 €", "1 200 Kč",
# "99 kr.", "12,- EUR"). Space-grouped thousands ("1 200") only with the currency after, as Czech and Danish
# write them.
_CUR_BEFORE = r"(?:US\s?\$|\$|€|£|(?:USD|EUR|GBP|CZK|DKK)\s)"
_CUR_AFTER = r"(?:€|\$|£|(?:USD|EUR|GBP|CZK|DKK|Kč|kr\.?)(?![^\W\d_]))"
_NUM_DOT = r"\d+(?:[.,]\d{3})*(?:[.,]\d{1,2}|,-)?(?!\d)"
_NUM_SPACE = r"\d+(?:[.,   ]\d{3})*(?:[.,]\d{1,2}|,-)?"
_AMOUNT = rf"(?:{_CUR_BEFORE}\s*{_NUM_DOT}|{_NUM_SPACE}\s*{_CUR_AFTER})"
_AMOUNT_RE = re.compile(_AMOUNT, re.IGNORECASE)
_CURRENCY_CODES = {"$": "USD", "€": "EUR", "£": "GBP", "kč": "CZK", "czk": "CZK", "kr": "KR", "dkk": "KR"}
_CURRENCY_CODES |= {"usd": "USD", "eur": "EUR", "gbp": "GBP"}
_SYMBOL_BEFORE = {"USD": "$", "EUR": "€", "GBP": "£"}
_SYMBOL_AFTER = {"CZK": "Kč", "KR": "kr"}


@dataclass(frozen=True)
class Money:
    """An amount and its currency (``USD``, ``EUR``, ``GBP``, ``CZK``, ``KR`` for any krone, ``""`` unknown)."""

    value: float
    currency: str


def parse_amount(text: str) -> Money | None:
    """
    An amount with its currency, as the offer patterns match it ("$25.00", "39,99 €", "1 200 Kč", "€ 12,-").

    :param text: The matched amount.
    :return: The amount, or ``None`` when it has no number.
    """
    digits = re.sub(r"[   ](?=\d{3}(?!\d))", "", text).replace(",-", "")
    value = parse_number(digits)
    if value is None:
        return None
    low = text.lower()
    currency = next((code for sign, code in _CURRENCY_CODES.items() if sign in low), "")
    return Money(value, currency)


def money(amount: Money) -> str:
    """
    An amount in US English: "$120", "€39.99", "1,200 Kč".

    :param amount: The amount.
    :return: The words.
    """
    number = f"{amount.value:,.0f}" if amount.value == round(amount.value) else f"{amount.value:,.2f}"
    if amount.currency in _SYMBOL_BEFORE:
        return _SYMBOL_BEFORE[amount.currency] + number
    if amount.currency in _SYMBOL_AFTER:
        return f"{number} {_SYMBOL_AFTER[amount.currency]}"
    return number


# ── Offers ────────────────────────────────────────────────────────────────────
_PAYMENT_WORDS = (
    r"payments?|installments?|instalments?|(?:monats)?raten|termijnen|splátk[ay]|splátek|rater|ydelser|afdrag"
)
_MONTH_WORDS = (
    r"mo\.?|mos?\.?|month|monat|mtl\.?|monatlich|maand|mnd\.?|měsíčně|měsíc|měs\.?|md\.?|måned(?:lig)?|mdr\.?"
    r"|om måneden"
)
_MONTHS = r"months?|mos?\.?|monate[n]?|monatsraten|maanden|měsíců|měsíce|måneder|mdr\.?|md\.?"
_EACH = r"(?:of|à|a|at|zu(?:\s+je)?|je|von|van|po|på|á|af|each|@|x|×)"
# "4 interest-free payments of $25", "3 Raten à 39,99 €", "in 3 termijnen van € 33,33", "10 splátek po 1 200 Kč",
# "12 månedlige rater på 99 kr."
_COUNT_FIRST_RE = re.compile(
    rf"(?<![\d.,])(?P<n>\d{{1,2}})\s+(?:[\w-]+\s+){{0,3}}?(?:{_PAYMENT_WORDS})\b\s*:?\s*(?:{_EACH}\s*)?"
    rf"(?P<amount>{_AMOUNT})",
    re.IGNORECASE,
)
# "or 10 x $12", "oder 3 x 39,99 €", "of 3x € 33,33", "nebo 10 × 1 200 Kč", "eller 12 x 99 kr."
_TIMES_RE = re.compile(
    rf"(?<![\d.,])(?P<n>\d{{1,2}})\s*[x×]\s*(?P<amount>{_AMOUNT})",
    re.IGNORECASE,
)
# What makes "N x amount" an offer rather than a quantity: "or" right before it, or installment words nearby.
_OR_BEFORE_RE = re.compile(r"\b(?:or|oder|of|nebo|eller|ou|in|i|v)\s*$", re.IGNORECASE)
_CUE_RE = re.compile(
    rf"\b(?:{_PAYMENT_WORDS}|klarna|afterpay|affirm|clearpay|riverty|sezzle|paypal pay|financ\w*|finanzier\w*"
    rf"|interest|zins\w*|rente\w*|úrok\w*|month\w*|monat\w*|maand\w*|měsí\w*|måned\w*|/mo)\b",
    re.IGNORECASE,
)
# "$12/mo for 12 months", "9,99 €/Monat für 12 Monate", "€ 10 per maand gedurende 12 maanden",
# "1 200 Kč měsíčně po dobu 10 měsíců", "99 kr./md. i 12 måneder"
_PER_MONTH_RE = re.compile(
    rf"(?P<amount>{_AMOUNT})\s*(?:/\s*|per\s+|a\s+|pro\s+|im\s+|p\.\s*)?(?:{_MONTH_WORDS})"
    rf"\s*(?:for|für|über|gedurende|voor|po\s+dobu|na|i|in|x|×|during|over)\s*(?P<n>\d{{1,2}})\s*(?:{_MONTHS})"
    rf"(?![^\W\d_])",
    re.IGNORECASE,
)
# "12 Monate à 9,99 €", "12 months at $9.99", "12 měsíců po 1 200 Kč"
_MONTHS_FIRST_RE = re.compile(
    rf"(?<![\d.,])(?P<n>\d{{1,2}})\s*(?:{_MONTHS})\s*{_EACH}\s*(?P<amount>{_AMOUNT})",
    re.IGNORECASE,
)
# A down payment that goes with the offer: "$20 down", "down payment of $20", "Anzahlung 20 €", "aanbetaling van
# € 20", "akontace 2 000 Kč", "udbetaling 200 kr."
_DOWN_WORDS = r"down\s+payment|deposit|anzahlung|aanbetaling|akontace|záloha|zálohou|udbetaling"
_DOWN_RE = re.compile(
    rf"(?P<a>{_AMOUNT})\s*(?:down\b|{_DOWN_WORDS})|(?:{_DOWN_WORDS})\s*:?\s*(?:of|von|van|ve\s+výši|på|af)?\s*"
    rf"(?P<b>{_AMOUNT})",
    re.IGNORECASE,
)
# A fee for the plan itself (not a late fee or shipping): "plus a $5 fee", "Bearbeitungsgebühr 9,90 €",
# "afsluitkosten € 15", "poplatek za sjednání 990 Kč", "oprettelsesgebyr 49 kr."
_FEE_WORDS = (
    r"(?:processing|setup|set-up|service|account|origination|one-time)\s+fee|bearbeitungsgebühr|abschlussgebühr"
    r"|administratiekosten|afsluitkosten|poplatek(?:\s+za\s+(?:sjednání|vyřízení))?|oprettelsesgebyr|etableringsgebyr"
)
_FEE_RE = re.compile(
    rf"(?P<a>{_AMOUNT})\s*(?:{_FEE_WORDS}|fee\b)|(?:{_FEE_WORDS})\s*:?\s*(?:of|von|van|ve\s+výši|på|af)?\s*"
    rf"(?P<b>{_AMOUNT})",
    re.IGNORECASE,
)
_NOT_THE_PLAN_RE = re.compile(r"late|shipping|delivery|versand|mahn|verzend|doprav|fragt|levering", re.IGNORECASE)
# Text between a price and the offer that joins them: "$100 or 4 payments", "129,00 € – oder in 3 Raten".
_JOIN_RE = re.compile(r"^[^\d$€£]{0,40}$")

# ── Interest rates ────────────────────────────────────────────────────────────
_RATE = r"\d{1,2}(?:[.,]\d{1,3})?"
_RATES = rf"(?:{_RATE}\s*%?\s*(?:-|–|to|bis|tot|až|til)\s*)?{_RATE}\s*%"
_RATE_WORDS = (
    r"apr|åop|rpsn|jkp|jaarlijks(?:e)?\s+kostenpercentage|interest(?:\s+rate)?|zinsen|(?:gebundener\s+)?sollzins"
    r"(?:satz)?|eff(?:ektiver|\.)\s*jahreszins|(?:debet)?rente(?:voet)?|úrok(?:ová\s+sazba)?|debitorrente"
)
_RATE_RE = re.compile(
    rf"(?P<a>{_RATES})\s*(?:p\.\s*a\.\s*)?(?:representative\s+|fixed\s+|variable\s+)?(?:{_RATE_WORDS})(?![-\w])"
    rf"|(?<![\w-])(?:{_RATE_WORDS})(?![-\w])\s*(?:\([^)]{{0,20}}\))?\s*(?:p\.\s*a\.\s*)?"
    rf"(?:of|von|van|:|is|bedraagt|ve\s+výši|på|af|=)?\s*(?:from|ab|vanaf|od|fra|as\s+low\s+as|only)?\s*"
    rf"(?P<b>{_RATES})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Offer:
    """One installment offer as the page writes it."""

    count: int
    installment: Money
    start: int
    end: int
    down: Money | None = None
    fee: Money | None = None

    @property
    def total(self) -> float:
        """What the installments, down payment and fee add up to."""
        extra = (self.down.value if self.down else 0) + (self.fee.value if self.fee else 0)
        return round(self.count * self.installment.value + extra, 2)

    def words(self) -> str:
        """The offer in words: "$20 down and 4 payments of $25 plus a $5 fee"."""
        one = "payment" if self.count == 1 else "payments"
        text = f"{self.count} {one} of {money(self.installment)}"
        if self.down:
            text = f"{money(self.down)} down and {text}"
        if self.fee:
            text += f" plus a {money(self.fee)} fee"
        return text


def _extra(pattern: re.Pattern[str], text: str, start: int, end: int, currency: str) -> Money | None:
    """A down payment or fee in the offer's sentence, near it, in its currency."""
    lo, hi = max(start - _NEAR, 0), min(end + _NEAR, len(text))
    lo = max(lo, text.rfind("\n", lo, start) + 1)
    newline = text.find("\n", end, hi)
    window = text[lo : newline if newline != -1 else hi]
    for m in pattern.finditer(window):
        if lo + m.start() < end and lo + m.end() > start:
            continue  # the offer's own amount
        if _NOT_THE_PLAN_RE.search(window[max(m.start() - 20, 0) : m.end()]):
            continue
        amount = parse_amount(m.group("a") or m.group("b"))
        if amount and amount.value > 0 and amount.currency in {currency, ""}:
            return amount
    return None


def find_offers(text: str) -> list[Offer]:
    """
    The installment offers in a page's text, in the page's order.

    :param text: Page text.
    :return: The offers, each with its count, installment, and any down payment or fee near it.
    """
    found: list[Offer] = []
    taken: list[tuple[int, int]] = []
    for pattern in (_COUNT_FIRST_RE, _PER_MONTH_RE, _MONTHS_FIRST_RE, _TIMES_RE):
        for m in pattern.finditer(text):
            if any(m.start() < e and m.end() > s for s, e in taken):
                continue
            if pattern is _TIMES_RE:
                before = text[max(m.start() - 12, 0) : m.start()]
                near = text[max(m.start() - _NEAR, 0) : m.end() + _NEAR]
                if not _OR_BEFORE_RE.search(before) and not _CUE_RE.search(near):
                    continue  # a quantity ("2 x $25.00" in a basket), not an offer
            count, installment = int(m.group("n")), parse_amount(m.group("amount"))
            if not 2 <= count <= 72 or installment is None or installment.value <= 0:
                continue
            taken.append((m.start(), m.end()))
            down = _extra(_DOWN_RE, text, m.start(), m.end(), installment.currency)
            fee = _extra(_FEE_RE, text, m.start(), m.end(), installment.currency)
            found.append(Offer(count, installment, m.start(), m.end(), down, fee))
    return sorted(found, key=lambda o: o.start)


def stated_rate(text: str) -> float:
    """
    The highest interest rate above 0% the page states for paying over time.

    A range counts by its low end: "0-36% APR" may be a 0% plan.

    :param text: Page text.
    :return: The rate in percent, or 0 when none is stated (or only 0%).
    """
    best = 0.0
    for m in _RATE_RE.finditer(text):
        rates = [parse_number(r) for r in re.findall(_RATE, m.group("a") or m.group("b"))]
        low = min((r for r in rates if r is not None), default=0.0)
        if 0 < low <= 99:
            best = max(best, low)
    return best


def _local_price(text: str, offer: Offer) -> Money | None:
    """The price written right before the offer and joined to it ("$100 or 4 payments of $25")."""
    lo = max(offer.start - _NEAR, 0)
    before = list(_AMOUNT_RE.finditer(text, lo, offer.start))
    if not before:
        return None
    last = before[-1]
    if not _JOIN_RE.match(text[last.end() : offer.start]):
        return None
    if re.match(rf"\s*(?:down\b|{_DOWN_WORDS}|{_FEE_WORDS}|fee\b)", text[last.end() : offer.start], re.IGNORECASE):
        return None
    return parse_amount(last.group())


def _page_prices(facts: PageFacts) -> list[float]:
    """The page's price and its variant picker's option prices."""
    prices = [facts.price] if facts.price else []
    if facts.variants:
        prices += [o.price for o in facts.variants.options if o.price]
    return prices


def _same_currency(offer: Offer, facts: PageFacts) -> bool:
    page = facts.currency.upper()
    mine = offer.installment.currency
    if not page or not mine:
        return True
    return mine == page or (mine == "KR" and page in {"DKK", "SEK", "NOK"})


@dataclass(frozen=True)
class Markup:
    """An offer that costs more than the price it is measured against."""

    offer: Offer
    price: Money

    @property
    def share(self) -> float:
        """How much more, as a share of the price (0.2 = 20%)."""
        return self.offer.total / self.price.value - 1

    def evidence(self) -> str:
        """The finding's evidence in words."""
        total = Money(self.offer.total, self.offer.installment.currency or self.price.currency)
        verb = "adds up" if self.offer.count == 1 and not self.offer.down else "add up"
        return (
            f"{self.offer.words()} {verb} to {money(total)} for a {money(self.price)} item: {percent(self.share)} "
            "more than paying at once."
        )


def percent(share: float) -> str:
    """
    A share in words: "20%", "4.5%".

    :param share: The share (0.2 = 20%).
    :return: The words.
    """
    pct = share * 100
    return f"{round(pct)}%" if pct >= 10 else f"{pct:.1f}".rstrip("0").rstrip(".") + "%"


def markup(offer: Offer, text: str, facts: PageFacts) -> Markup | None | bool:
    """
    Measure one offer against the cash price.

    :param offer: The offer.
    :param text: Page text.
    :param facts: The page's facts (price, currency, variant prices).
    :return: The markup when it costs more; ``True`` when it adds up to a price on the page (a fair plan);
        ``None`` when it can't be told (no price, another currency, another item).
    """
    if not _same_currency(offer, facts):
        return None
    total = offer.total
    local = _local_price(text, offer)
    page = _page_prices(facts)
    candidates = ([local.value] if local else []) + page
    rounding = max(_CENT * offer.count + _CENT, _ROUNDING_SHARE * max(candidates, default=0))
    if any(abs(total - p) <= max(rounding, _ROUNDING_SHARE * p) for p in candidates):
        return True
    reference = _reference(total, local, page)
    if reference is None:
        return None
    currency = offer.installment.currency or (local.currency if local else "") or _code(facts.currency)
    return Markup(offer, Money(reference, currency))


def _reference(total: float, local: Money | None, page: list[float]) -> float | None:
    """
    The cash price an offer that adds up to no price on the page is measured against.

    :param total: What the offer adds up to.
    :param local: The price written right before the offer, if any.
    :param page: The page's price and its options' prices.
    :return: The price, or ``None`` when the offer seems to belong to another item.
    """
    if local and 0 < local.value < total <= _MAX_RATIO_LOCAL * local.value:
        return local.value
    # The dearest option the offer could belong to: the smallest markup the page allows.
    below = [p for p in page if p < total]
    if not below or total > _MAX_RATIO_PAGE * max(below):
        return None
    return max(below)


def _code(currency: str) -> str:
    code = currency.upper()
    return "KR" if code in {"DKK", "SEK", "NOK"} else code


class InstallmentsSkill(Skill):
    """Installment offers whose payments add up to more than the cash price, and interest stated for them."""

    name = "installments"
    description = "Checks whether paying in installments costs more than paying the price at once."
    page_types = STOREFRONTS
    features = ("costs_more", "markup_pct", "interest_stated")

    async def run(self, state: AnalysisState) -> SkillOutput:
        """
        Add up the page's installment offers and compare them with the price.

        :param state: Current graph state; uses ``facts`` and ``cleaned_content``.
        :return: The skill's features and findings.
        """
        facts = state["facts"]
        text = state["cleaned_content"][:_MAX_TEXT]
        offers = find_offers(text)
        dearest: Markup | None = None
        for offer in offers:
            result = markup(offer, text, facts)
            if isinstance(result, Markup) and (dearest is None or result.share > dearest.share):
                dearest = result
        rate = stated_rate(text)
        observations: list[Observation] = []
        if dearest:
            observations.append(Observation(type="installment_markup", evidence=dearest.evidence()))
        elif rate > 0:
            observations.append(
                Observation(
                    type="installment_interest",
                    evidence=f"Paying in installments carries {rate:g}% interest: paying over time "
                    "costs more than paying at once.",
                )
            )
        return self.output(
            {
                "costs_more": dearest is not None,
                "markup_pct": round(dearest.share, 4) if dearest else 0.0,
                "interest_stated": rate > 0,
            },
            observations,
            note="" if offers or rate else "No installment offer on the page.",
        )
