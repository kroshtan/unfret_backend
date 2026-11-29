"""The free pool's formula (unfret.spend): the daily top-up, the day's limit, what is left today."""

from datetime import date, timedelta

from unfret import spend
from unfret.config import Settings

CONFIG = Settings()
EUR = 1_000_000


def a_day(pot: int, funds_extra: int = 0) -> tuple[int, int]:
    """One day used to the full: (the pot after, what the day spent)."""
    limit = spend.day_limit_micro_eur(pot + funds_extra, CONFIG)
    spent = min(limit, pot + funds_extra)
    return pot + funds_extra - spent, spent


def test_full_use_without_donations_adds_three_euros_a_day_within_a_nine_euro_limit() -> None:
    pot = 0
    for _ in range(60):
        topup = spend.topup_micro_eur(pot, CONFIG)
        assert topup == 3 * EUR
        pot, spent = a_day(pot + topup)
        assert spent == 3 * EUR and pot == 0  # €3 in, €3 out: the limit (€9) is never what stops it
    assert spend.day_limit_micro_eur(30 * EUR, CONFIG) == 9 * EUR


def test_without_use_the_pot_grows_to_ninety_euros_and_stops() -> None:
    pot, topups = spend.roll(3 * EUR, date(2026, 11, 1), date(2026, 11, 1) + timedelta(days=365), CONFIG)
    assert pot == 90 * EUR and len(topups) == 29 and all(amount == 3 * EUR for _, amount in topups)
    assert spend.topup_micro_eur(90 * EUR, CONFIG) == 0
    assert spend.day_limit_micro_eur(90 * EUR, CONFIG) == 9 * EUR


def test_just_under_ninety_euros_the_top_up_is_the_difference() -> None:
    assert spend.topup_micro_eur(88 * EUR, CONFIG) == 2 * EUR
    assert spend.topup_micro_eur(87 * EUR, CONFIG) == 3 * EUR
    assert spend.topup_micro_eur(-5 * EUR, CONFIG) == 3 * EUR  # a pot in debt still gets the base only


def test_a_big_pot_spends_a_tenth_a_day_and_gets_no_top_up() -> None:
    assert spend.day_limit_micro_eur(500 * EUR, CONFIG) == 50 * EUR
    assert spend.topup_micro_eur(500 * EUR, CONFIG) == 0
    assert spend.roll(500 * EUR, date(2026, 11, 1), date(2026, 11, 20), CONFIG) == (500 * EUR, [])


def test_the_limit_is_never_above_the_pot() -> None:
    for funds in (0, 1, 2 * EUR, 3 * EUR, 8_999_999, 9 * EUR, 90 * EUR, 91 * EUR, 1000 * EUR):
        assert 0 <= spend.day_limit_micro_eur(funds, CONFIG) <= funds
    assert spend.day_limit_micro_eur(-4 * EUR, CONFIG) == 0
    assert spend.day_limit_micro_eur(3 * EUR, CONFIG) == 3 * EUR
    # What is left today is the pot when it is below the limit's remainder.
    assert spend.Standing(2 * EUR, 0, 9 * EUR).left_micro_eur == 2 * EUR


def test_a_donation_during_the_day_raises_whats_left_today() -> None:
    start = 90 * EUR
    spent = 9 * EUR  # the day's €9 limit, used up
    before = spend.Standing(start - spent, spent, spend.day_limit_micro_eur(start, CONFIG))
    assert before.reached and before.left_micro_eur == 0
    # A €50 donation: today's funds are €140, its limit €14, €5 of it still left.
    after = spend.Standing(start - spent + 50 * EUR, spent, spend.day_limit_micro_eur(start + 50 * EUR, CONFIG))
    assert after.day_limit_micro_eur == 14 * EUR and not after.reached and after.left_micro_eur == 5 * EUR


def test_spending_today_does_not_move_todays_limit() -> None:
    # The limit is set on the day's funds (its start plus donations), not on the pot as it drains.
    limit = spend.day_limit_micro_eur(200 * EUR, CONFIG)
    assert limit == 20 * EUR
    halfway = spend.Standing(190 * EUR, 10 * EUR, limit)
    assert halfway.left_micro_eur == 10 * EUR
