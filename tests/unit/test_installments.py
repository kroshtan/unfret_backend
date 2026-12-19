"""Installment offers that cost more than the cash price (unfret.graph.skills.installments)."""

from typing import Any

import pytest

from unfret import card, levels, shopper
from unfret.facts import PageFacts
from unfret.facts.schema import VariantOption, Variants
from unfret.graph.skills.installments import InstallmentsSkill, find_offers, parse_amount, stated_rate
from unfret.graph.state import Finding


def state(facts: PageFacts, text: str) -> Any:
    return {
        "page_content": "",
        "url": "https://shop.example.com/products/thing",
        "flags": [],
        "facts": facts,
        "cleaned_content": text,
        "page_type": "storefront",
    }


async def run(text: str, price: float | None, currency: str, **facts: Any) -> dict[str, Any]:
    out = await InstallmentsSkill().run(state(PageFacts(price=price, currency=currency, **facts), text))
    return {"features": out["features"], "findings": [(f.type, f.evidence) for f in out["findings"]]}


# ── Offers that cost more, in each language ───────────────────────────────────


@pytest.mark.parametrize(
    ("text", "price", "currency", "evidence"),
    [
        # English: the hidden-interest case, no word about interest.
        (
            "Cordless Drill Set $100.00 or 10 payments of $12.00 with ShopPay Later.",
            100.0,
            "USD",
            "10 payments of $12 add up to $120 for a $100 item: 20% more than paying at once.",
        ),
        (
            "Only $100! Or 10 x $12, approved in seconds.",
            100.0,
            "USD",
            "10 payments of $12 add up to $120 for a $100 item: 20% more than paying at once.",
        ),
        (
            "Take it home today for $12/mo for 12 months.",
            120.0,
            "USD",
            "12 payments of $12 add up to $144 for a $120 item: 20% more than paying at once.",
        ),
        # German
        (
            "Kaffeevollautomat 119,99 € – oder bequem in 3 Raten à 43,00 € zahlen.",
            119.99,
            "EUR",
            "3 payments of €43 add up to €129 for a €119.99 item: 7.5% more than paying at once.",
        ),
        (
            "Finanzierung: 9,99 €/Monat für 12 Monate.",
            99.0,
            "EUR",
            "12 payments of €9.99 add up to €119.88 for a €99 item: 21% more than paying at once.",
        ),
        # Dutch
        (
            "Betaal in 3 termijnen van € 36,00, zonder gedoe.",
            99.0,
            "EUR",
            "3 payments of €36 add up to €108 for a €99 item: 9.1% more than paying at once.",
        ),
        # Czech (space-grouped thousands)
        (
            "Cena 10 000 Kč. Nebo 10 splátek po 1 200 Kč měsíčně.",
            10000.0,
            "CZK",
            "10 payments of 1,200 Kč add up to 12,000 Kč for a 10,000 Kč item: 20% more than paying at once.",
        ),
        (
            "Na splátky: 1 100 Kč měsíčně po dobu 10 měsíců.",
            10000.0,
            "CZK",
            "10 payments of 1,100 Kč add up to 11,000 Kč for a 10,000 Kč item: 10% more than paying at once.",
        ),
        # Danish
        (
            "Betal i rater: 12 månedlige rater på 99 kr.",
            999.0,
            "DKK",
            "12 payments of 99 kr add up to 1,188 kr for a 999 kr item: 19% more than paying at once.",
        ),
        (
            "Kun 99 kr./md. i 12 måneder.",
            999.0,
            "DKK",
            "12 payments of 99 kr add up to 1,188 kr for a 999 kr item: 19% more than paying at once.",
        ),
    ],
)
async def test_installments_that_add_up_to_more_are_flagged(
    text: str, price: float, currency: str, evidence: str
) -> None:
    out = await run(text, price, currency)
    assert out["findings"] == [("installment_markup", evidence)]
    assert out["features"]["installments.costs_more"] == 1.0
    assert out["features"]["installments.markup_pct"] > 0


async def test_a_down_payment_counts_towards_the_total() -> None:
    out = await run("Pay $20 down, then 4 payments of $25.", 100.0, "USD")
    assert out["findings"] == [
        (
            "installment_markup",
            "$20 down and 4 payments of $25 add up to $120 for a $100 item: 20% more than paying at once.",
        )
    ]


async def test_a_plan_fee_counts_towards_the_total() -> None:
    out = await run("Or 4 payments of $25 plus a $5 processing fee.", 100.0, "USD")
    assert out["findings"][0][1].startswith("4 payments of $25 plus a $5 fee add up to $105 for a $100 item: 5%")


async def test_a_down_payment_that_makes_up_the_price_is_fair() -> None:
    out = await run("Anzahlung 40 € und 3 Raten à 20,00 €.", 100.0, "EUR")
    assert out["findings"] == []


async def test_shipping_and_late_fees_are_not_part_of_the_plan() -> None:
    out = await run("4 payments of $25. A $10 late fee applies to missed payments.", 100.0, "USD")
    assert out["findings"] == []


# ── Plans that add up: no finding ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "price", "currency"),
    [
        ("$100.00 or 4 interest-free payments of $25.00 with a pay-later service.", 100.0, "USD"),
        ("Pay in 3 installments of $33.33. 0% APR.", 99.99, "USD"),
        ("Pay in 3 installments of $33.34", 99.99, "USD"),  # a cent of rounding per installment
        ("Oder 3 Raten à 33,33 € (0 % Zinsen).", 99.99, "EUR"),
        ("Betaal in 3 termijnen van € 33,33, 0% rente.", 99.99, "EUR"),
        ("Nebo 10 splátek po 1 000 Kč, RPSN 0 %.", 10000.0, "CZK"),
        ("Del betalingen op: 4 rater á 250 kr., 0 % rente.", 1000.0, "DKK"),
    ],
)
async def test_zero_percent_plans_that_add_up_are_not_flagged(text: str, price: float, currency: str) -> None:
    out = await run(text, price, currency)
    assert out["findings"] == []
    assert out["features"] == {
        "installments.costs_more": 0.0,
        "installments.markup_pct": 0.0,
        "installments.interest_stated": 0.0,
    }


# ── Interest stated, total unknown: the weaker finding ────────────────────────


@pytest.mark.parametrize(
    ("text", "rate"),
    [
        ("Financing available. Representative 19.99% APR.", "19.99%"),
        ("Finanzierung möglich, Sollzinssatz 9,9 % p. a.", "9.9%"),
        ("effektiver Jahreszins 12,9 %", "12.9%"),
        ("Gespreid betalen met JKP 14%.", "14%"),
        ("Splátky s RPSN 15,2 %.", "15.2%"),
        ("Betal i rater, ÅOP 19,9 %.", "19.9%"),
    ],
)
async def test_a_stated_interest_rate_is_a_weaker_finding(text: str, rate: str) -> None:
    out = await run(text, 100.0, "USD")
    assert len(out["findings"]) == 1
    kind, evidence = out["findings"][0]
    assert kind == "installment_interest"
    assert evidence.startswith(f"Paying in installments carries {rate} interest")
    assert out["features"]["installments.interest_stated"] == 1.0
    assert out["features"]["installments.costs_more"] == 0.0


def test_rates_that_may_be_zero_or_are_no_interest_are_not_counted() -> None:
    assert stated_rate("Rates from 0-36% APR with an approved lender.") == 0
    assert stated_rate("0% APR for 12 months") == 0
    assert stated_rate("4 interest-free payments. Save 20% interest-free today") == 0
    assert stated_rate("Save 20% today, 30% off the second item") == 0
    assert stated_rate("10-36% APR") == 10


async def test_a_computed_markup_wins_over_the_rate() -> None:
    out = await run("$100 or 10 payments of $12 (19.99% APR).", 100.0, "USD")
    assert [kind for kind, _ in out["findings"]] == ["installment_markup"]
    assert out["features"]["installments.interest_stated"] == 1.0


# ── Other items, variants, prices that don't match ────────────────────────────


async def test_an_offer_for_a_pricier_variant_that_adds_up_is_fair() -> None:
    variants = Variants(options=[VariantOption(label="Small", price=100.0), VariantOption(label="Large", price=120.0)])
    out = await run("Or 4 payments of $30.00 with a pay-later service.", 100.0, "USD", variants=variants)
    assert out["findings"] == []


async def test_an_offer_is_measured_against_the_dearest_option_it_could_belong_to() -> None:
    variants = Variants(options=[VariantOption(label="Small", price=100.0), VariantOption(label="Large", price=110.0)])
    out = await run("Or 10 payments of $12.", 100.0, "USD", variants=variants)
    assert out["findings"] == [
        ("installment_markup", "10 payments of $12 add up to $120 for a $110 item: 9.1% more than paying at once.")
    ]


async def test_an_offer_written_next_to_another_items_price_is_measured_against_that_price() -> None:
    # A related product in a carousel: its own price and its own 0% plan.
    text = "Coffee grinder $49. You may also like: Espresso machine $499.00 or 4 payments of $124.75."
    out = await run(text, 49.0, "USD")
    assert out["findings"] == []


async def test_an_offer_far_above_the_page_price_belongs_to_another_item() -> None:
    out = await run("Frequently bought together. 12 payments of $40.", 100.0, "USD")
    assert out["findings"] == []


async def test_an_offer_in_another_currency_is_left_alone() -> None:
    out = await run("Or 10 payments of $12.", 100.0, "EUR")
    assert out["findings"] == []


async def test_no_price_no_markup() -> None:
    out = await run("Or 10 payments of $12.", None, "")
    assert out["findings"] == []


@pytest.mark.parametrize(
    "text",
    [
        "Basket: 2 x $25.00, subtotal $50.00",  # a quantity, not an offer
        "Pack of 4 for $25",
        "Dimensions: 10 x 12 cm",
        "30-day returns, delivered in 3-5 days. Rated 4.8 by 1 200 customers.",
    ],
)
def test_quantities_and_other_numbers_are_no_offers(text: str) -> None:
    assert find_offers(text) == []


def test_parse_amount() -> None:
    assert parse_amount("1 200 Kč") == parse_amount("1.200 Kč")
    amount = parse_amount("€ 12,-")
    assert amount is not None and amount.value == 12 and amount.currency == "EUR"
    amount = parse_amount("99 kr.")
    assert amount is not None and amount.value == 99 and amount.currency == "KR"


# ── Wiring: level table, card, shopper copy ───────────────────────────────────


def test_the_findings_are_overpaying_evidence() -> None:
    assert levels.level_of("installment_markup") == 2
    assert levels.strength_of("installment_markup") == "strong"
    assert levels.level_of("installment_interest") == 2
    assert levels.strength_of("installment_interest") == "weak"
    assert card.area_of("installment_markup", "shop") == "prices"
    assert card.STEP_FOR_REASON["installment_interest"] == "pay_at_once"


def test_the_shopper_sees_both_reasons_in_plain_words() -> None:
    facts = PageFacts(price=100.0, currency="USD")
    markup = shopper.build(
        60,
        features={"installments.costs_more": 1.0, "installments.markup_pct": 0.2},
        findings=[
            Finding(
                skill="installments",
                type="installment_markup",
                evidence="10 payments of $12 add up to $120 for a $100 item: 20% more than paying at once.",
            )
        ],
        facts=facts,
        page_type="storefront",
    )
    reason = next(r for r in markup.reasons if r.type == "installment_markup")
    assert reason.detail == "Paying in installments costs 20% more: 10 payments of $12 add up to $120 for a $100 item."
    interest = shopper.build(
        60,
        features={"installments.interest_stated": 1.0},
        findings=[
            Finding(
                skill="installments",
                type="installment_interest",
                evidence="Paying in installments carries 19.99% interest: paying over time costs more than paying at "
                "once.",
            )
        ],
        facts=facts,
        page_type="storefront",
    )
    reason = next(r for r in interest.reasons if r.type == "installment_interest")
    assert "19.99%" in reason.detail
