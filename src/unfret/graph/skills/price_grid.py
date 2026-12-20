"""
The reductions on a shop page's items: the same cut on all, 'was' prices far above the price, computed prices.

A shop page lists many items, each with its price and a struck 'was' price ("€234.15 €325.99 Save 28%"). Read from
the page text (the browser extension sends the same), only pairs the page itself confirms as a discount: two prices
side by side with a percentage next to them that matches the reduction (±1 point). Ranges, unit prices and
"free shipping over €50" have no such percentage.

- ``uniform_discount`` (weak): at least :data:`MIN_UNIFORM` confirmed items, and at least 80% of them reduced by the
  same percentage. Real shops run "20% off everything" sales too; fake shops set every item to the same cut.
- ``inflated_reference``: at least :data:`MIN_INFLATED` items reduced by 80% or more (a 'was' price five times the
  price or more): reference prices nobody paid.
- ``computed_prices`` (weak): at least :data:`MIN_COMPUTED` confirmed items, and on at least half of them both the
  price and the 'was' price end in odd cents (€185.55 instead of €234.31): prices worked out by a formula from
  another shop's, not set by a shop.

Findings only: the level judge and the learned model weigh them.
"""

import collections
import re
from dataclasses import dataclass

from unfret.facts._parse import parse_number
from unfret.graph.skills import STOREFRONTS, Observation, Skill, SkillOutput
from unfret.graph.state import AnalysisState

MIN_UNIFORM = 4
UNIFORM_SHARE = 0.8
MIN_INFLATED = 3
INFLATED_PCT = 80
MIN_COMPUTED = 3
COMPUTED_SHARE = 0.5
_MAX_TEXT = 60_000
_CURRENCY = r"(?:[€$£]|EUR|USD|GBP|CHF|Kč|kr\.?|zł)"
_AMOUNT = r"\d{1,3}(?:[.,  ]\d{3})*(?:[.,]\d{2})?|\d+(?:[.,]\d{2})?"
# A sign after the amount only when no amount follows it ("Item 3 $ 13.99" is "$ 13.99", not "3 $").
_PRICE = rf"(?:{_CURRENCY}\s?({_AMOUNT})|({_AMOUNT})\s?{_CURRENCY}(?!\s?\d))"
# Two prices side by side, at most a short label between them.
_PAIR_RE = re.compile(
    rf"{_PRICE}\s{{1,3}}(?:(?:regular price|sale price|was|statt|vorher|reg\.?|now|jetzt|uvp)\s*:?\s*)?{_PRICE}",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(?<![\d.,])(\d{1,2})\s?%")
_CONTEXT = 40
# Cent endings a shop chooses (.99, .95, .50, round tens): anything else on both prices looks computed.
_CHOSEN_CENTS = frozenset({0, 9, 19, 25, 29, 39, 45, 49, 50, 59, 69, 75, 79, 85, 88, 89, 90, 94, 95, 96, 97, 98, 99})
_CHOSEN_CENTS |= frozenset(range(0, 100, 10))


@dataclass(frozen=True)
class Reduction:
    """One item's price, its 'was' price and the reduction in whole percent, as the page writes them."""

    price: float
    was: float
    pct: int
    text: str

    @property
    def computed(self) -> bool:
        """Both prices end in cents a shop wouldn't choose."""
        return all(round(v * 100) % 100 not in _CHOSEN_CENTS for v in (self.price, self.was))


def _amount(text: str) -> float | None:
    return parse_number(re.sub(r"[  ](?=\d{3}\b)", "", text))


def reductions(text: str) -> list[Reduction]:
    """
    The page's confirmed reductions: price pairs with a matching percentage next to them.

    :param text: The page's cleaned text.
    :return: The reductions in page order.
    """
    found: list[Reduction] = []
    for m in _PAIR_RE.finditer(text[:_MAX_TEXT]):
        a, b = _amount(m.group(1) or m.group(2)), _amount(m.group(3) or m.group(4))
        if not a or not b or a == b:
            continue
        price, was = min(a, b), max(a, b)
        pct = round(100 * (1 - price / was))
        around = text[max(0, m.start() - _CONTEXT) : m.end() + _CONTEXT]
        if any(abs(int(p) - pct) <= 1 for p in _PERCENT_RE.findall(around)):
            found.append(Reduction(price, was, pct, " ".join(m.group(0).split())))
    return found


def _money(r: Reduction) -> str:
    return f"{r.price:.2f} instead of {r.was:.2f}"


class PriceGridSkill(Skill):
    """The same discount on every item, 'was' prices five times the price, and formula prices on a shop page."""

    name = "price_grid"
    description = "Checks the reductions on a shop page's items: all the same, implausibly deep, or computed."
    page_types = STOREFRONTS
    features = ("reduced_items", "uniform_discount", "inflated_reference", "computed_prices")

    async def run(self, state: AnalysisState) -> SkillOutput:
        """
        Read the page's confirmed reductions and look at them together.

        :param state: Current graph state; uses ``cleaned_content``.
        :return: The skill's features and findings.
        """
        items = reductions(state["cleaned_content"])
        observations: list[Observation] = []
        uniform = inflated = computed = False
        if len(items) >= MIN_UNIFORM:
            pct, count = collections.Counter(r.pct for r in items).most_common(1)[0]
            if 5 <= pct <= 95 and count >= UNIFORM_SHARE * len(items):
                uniform = True
                observations.append(
                    Observation(
                        type="uniform_discount",
                        evidence=f"{count} of the {len(items)} reduced items on the page are reduced by "
                        f"exactly {pct}%.",
                    )
                )
        deep = [r for r in items if r.pct >= INFLATED_PCT]
        if len(deep) >= MIN_INFLATED:
            inflated = True
            observations.append(
                Observation(
                    type="inflated_reference",
                    evidence=f"{len(deep)} items are reduced by {INFLATED_PCT}% or more, such as "
                    f"{_money(deep[0])} ({deep[0].pct}% off): 'was' prices nobody paid.",
                )
            )
        odd = [r for r in items if r.computed]
        if len(items) >= MIN_COMPUTED and len(odd) >= COMPUTED_SHARE * len(items):
            computed = True
            observations.append(
                Observation(
                    type="computed_prices",
                    evidence=f"On {len(odd)} of the {len(items)} reduced items both prices end in odd cents, such "
                    f"as {_money(odd[0])}: prices worked out by a formula, not set by a shop.",
                )
            )
        return self.output(
            {
                "reduced_items": min(len(items), 50),
                "uniform_discount": uniform,
                "inflated_reference": inflated,
                "computed_prices": computed,
            },
            observations,
            note="" if items else "No reduced items with a percentage on the page.",
        )
