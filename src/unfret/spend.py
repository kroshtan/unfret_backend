"""
The free pool: what free LLM work may spend, a day at a time, and the meter that counts what it spent.

Every chat model the service builds (:mod:`unfret.llm`, the reports' second opinion) carries a :class:`SpendMeter`:
after each call it prices the tokens the provider reported (input and output, per million tokens, in euros:
:attr:`unfret.config.Settings.llm_prices_eur_per_mtok`) and adds the cost to a counter in memory, as **free** spend
unless the call runs for a check someone paid for (:func:`paying`: a bought check, x402), which counts as **paid**. A
background task (:func:`run_forever`) adds those counters to the day's row in ``llm_spend_days`` every few seconds
(micro-euros free and paid, and how many free deep checks ran: one row a UTC day, nothing about a page, a caller or a
model) and draws the free spend from the pool.

**The pool** (``free_pool``, one row): everything in it, the developer's daily top-ups and donations together, less
what free work spent. With ``base`` the daily base (``free_pool_daily_base_eur``, €3) and the target
``free_pool_target_days`` days' worth of it (€90):

* **The daily top-up** (:func:`topup_micro_eur`), added once at the 00:00 UTC rollover, on the pot at that moment:
  ``max(0, min(base, target - pot))``. Under full use that is the base every day; once donations hold the pot at the
  target or more it stops by itself, and just under the target it tops up the difference. Each top-up is a row in
  ``free_pool_topups`` (day, amount), apart from the donations, so /live can tell the two apart.
* **Donations** go in by hand (:func:`add_donation`, ``POST /v1/admin/free-pool/donations``: amount, day, note;
  nothing about donors), one row each in ``free_pool_donations``, into the pot at once.
* **The day's limit** (:func:`day_limit_micro_eur`): ``max(free_pool_daily_max_multiple × base,
  funds ÷ free_pool_limit_divisor)`` (``max(€9, funds ÷ 10)``), never more than the funds, where *funds* is the pot at
  the start of the UTC day plus the day's donations so far (``free_pool.day_funds_micro_eur``). Today's spend doesn't
  lower it (it is spent from the pot, so it would count twice), so the limit only moves when a donation comes in,
  and then at once: a pot of €90 and a €50 donation make the day's limit €14. What is left today is
  ``min(limit - spent today, pot)``.

All free LLM spend draws from the pot: shoppers' free deep checks, developer passes' free deep checks, background
work that runs for no one in particular. Paid spend never does. Once the pot is empty, or the day's limit is spent,
free deep checks pause until 00:00 UTC (``FREE_CHECKS_PAUSED``, ``reason: "spend_ceiling"``, ``scope: "day"``): the
next day tops up and starts a fresh day's limit. A deep check that started before finishes (the pot can go a little
below zero; the next top-ups pay it back). Euros stay internal: in public the pool is a number of deep checks
(:func:`checks_left_today`: what is left today at ``public_cost_per_check_eur``, €0.03, the public figure, never the
measured average).

Embedding calls (the photo and review indexes) are not metered: they cost a fraction of the chat calls.
"""

import asyncio
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

import asyncpg
import structlog
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from unfret.config import Settings, settings

logger = structlog.get_logger("unfret")

type Executor = asyncpg.Pool | asyncpg.Connection

MICRO = Decimal(1_000_000)
_MTOK = Decimal(1_000_000)
# The days the average cost of a free deep check is measured over.
_COST_DAYS = 14


@dataclass(frozen=True)
class Price:
    """A model's list price in euros per million tokens."""

    input: Decimal
    output: Decimal


def parse_prices(value: str) -> dict[str, Price]:
    """
    Model prices as set: ``"model-a=0.15/0.35,model-b=1.80/5.50"`` (euros per million input/output tokens).

    :param value: The setting.
    :return: Model name → price.
    :raises ValueError: If it is malformed.
    """
    prices: dict[str, Price] = {}
    for part in filter(None, (p.strip() for p in value.split(","))):
        name, sep, pair = part.partition("=")
        given, slash, taken = pair.partition("/")
        try:
            price = Price(Decimal(given), Decimal(taken))
        except ArithmeticError as exc:
            raise ValueError(f"malformed model price: {part!r}") from exc
        if not sep or not slash or not name.strip() or price.input < 0 or price.output < 0:
            raise ValueError(f"malformed model price: {part!r}")
        prices[name.strip()] = price
    return prices


def price_of(model: str, config: Settings | None = None) -> Price:
    """
    A model's price: its own entry, else the price for models not listed (on the high side, never free).

    :param model: The model's name.
    :param config: The settings (the service's by default).
    :return: The price.
    """
    config = config or settings
    prices = parse_prices(config.llm_prices_eur_per_mtok)
    if model in prices:
        return prices[model]
    return parse_prices(f"x={config.llm_price_unlisted_eur_per_mtok}")["x"]


def cost_micro_eur(model: str, input_tokens: int, output_tokens: int, config: Settings | None = None) -> int:
    """
    What a call cost, rounded up to a micro-euro.

    :param model: The model's name.
    :param input_tokens: Tokens sent.
    :param output_tokens: Tokens received.
    :param config: The settings (the service's by default).
    :return: Micro-euros.
    """
    price = price_of(model, config)
    euros = (Decimal(max(input_tokens, 0)) * price.input + Decimal(max(output_tokens, 0)) * price.output) / _MTOK
    return int(-(-(euros * MICRO) // 1))


def today(now: datetime | None = None) -> date:
    """
    The pool's period: the UTC day.

    :param now: The time (now by default).
    :return: The day.
    """
    return (now or datetime.now(UTC)).date()


def seconds_to_tomorrow(now: datetime | None = None) -> int:
    """
    How long until free checks may run again: 00:00 UTC, when the day's top-up goes in and its limit starts over.

    :param now: The time (now by default).
    :return: Seconds, at least 1.
    """
    now = now or datetime.now(UTC)
    tomorrow = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), UTC)
    return max(1, int((tomorrow - now).total_seconds()))


class _Pending:
    """Amounts per day that aren't in the database yet (thread-safe: callbacks may run in threads)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_day: dict[date, int] = {}

    def add(self, amount: int, day: date | None = None) -> None:
        if amount <= 0:
            return
        day = day or today()
        with self._lock:
            self._by_day[day] = self._by_day.get(day, 0) + amount

    def get(self, day: date) -> int:
        with self._lock:
            return self._by_day.get(day, 0)

    def total(self) -> int:
        with self._lock:
            return sum(self._by_day.values())

    def take(self) -> dict[date, int]:
        with self._lock:
            taken, self._by_day = self._by_day, {}
        return taken

    def put_back(self, taken: dict[date, int]) -> None:
        for day, amount in taken.items():
            self.add(amount, day)


_pending = _Pending()  # free spend, micro-euros
_pending_paid = _Pending()  # spend for checks someone paid for
_pending_checks = _Pending()  # free deep checks run
# Whether the LLM calls of this task (and the tasks it starts) run for a check someone paid for.
_paid: ContextVar[bool] = ContextVar("unfret_paid_spend", default=False)


def paying(paid: bool = True) -> None:
    """
    Mark the current task's LLM calls (and those of tasks it starts from now on) as paid for, or as free.

    Call it before an analysis runs: a bought check or an x402 payment with ``True``.

    :param paid: Whether someone paid for what runs now.
    """
    _paid.set(paid)


class Meter:
    """What the LLM calls of one piece of work cost (:func:`metered`), whoever pays for it."""

    def __init__(self) -> None:
        """Start at zero."""
        self._lock = threading.Lock()
        self._micro_eur = 0

    def add(self, amount: int) -> None:
        """
        Count a call's cost.

        :param amount: Micro-euros.
        """
        with self._lock:
            self._micro_eur += max(0, amount)

    @property
    def micro_eur(self) -> int:
        """Micro-euros so far."""
        with self._lock:
            return self._micro_eur


_meter: ContextVar[Meter | None] = ContextVar("unfret_spend_meter", default=None)


@contextmanager
def metered() -> Iterator[Meter]:
    """
    Meter the LLM calls made inside the block (and in the tasks it starts), on top of the usual counting.

    :yield: The meter; read :attr:`Meter.micro_eur` when the work is done.
    """
    meter = Meter()
    token = _meter.set(meter)
    try:
        yield meter
    finally:
        _meter.reset(token)


def record(model: str, input_tokens: int, output_tokens: int, *, paid: bool | None = None) -> int:
    """
    Count a call's cost (in memory until the next flush): free, drawn from the pool, or paid (:func:`paying`).

    :param model: The model's name.
    :param input_tokens: Tokens sent.
    :param output_tokens: Tokens received.
    :param paid: Paid for, or free; by default what :func:`paying` set for this task.
    :return: The cost in micro-euros.
    """
    cost = cost_micro_eur(model, input_tokens, output_tokens)
    (_pending_paid if (_paid.get() if paid is None else paid) else _pending).add(cost)
    if (meter := _meter.get()) is not None:
        meter.add(cost)
    return cost


def count_free_check() -> None:
    """Count a free deep check that ran (a shopper's or a developer pass's): for the average cost of one."""
    _pending_checks.add(1)


class SpendMeter(BaseCallbackHandler):
    """A LangChain callback on a chat model: prices the tokens of every call it makes."""

    def __init__(self, model: str) -> None:
        """
        Meter one model.

        :param model: The configured model name, for its price (whatever name the provider echoes).
        """
        super().__init__()
        self.model = model

    def on_llm_end(self, response: LLMResult, **_: Any) -> None:
        """
        Price the call's tokens.

        :param response: The model's result.
        """
        for generations in response.generations:
            for generation in generations:
                message = generation.message if isinstance(generation, ChatGeneration) else None
                usage = message.usage_metadata if isinstance(message, AIMessage) else None
                if usage:
                    record(self.model, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)))


def _base_micro_eur(config: Settings) -> int:
    return int(config.free_pool_daily_base_eur * MICRO)


def topup_micro_eur(pot_micro_eur: int, config: Settings | None = None) -> int:
    """
    The developer's top-up at a 00:00 UTC rollover: ``max(0, min(base, target - pot))``.

    :param pot_micro_eur: What is in the pot at the rollover.
    :param config: The settings (the service's by default).
    :return: Micro-euros, 0 once the pot holds the target (``free_pool_target_days`` days' base) or more.
    """
    config = config or settings
    base = _base_micro_eur(config)
    return max(0, min(base, base * config.free_pool_target_days - pot_micro_eur))


def day_limit_micro_eur(funds_micro_eur: int, config: Settings | None = None) -> int:
    """
    A day's limit: ``max(multiple × base, funds ÷ divisor)``, never more than the funds.

    :param funds_micro_eur: The pot at the start of the UTC day plus the day's donations so far.
    :param config: The settings (the service's by default).
    :return: Micro-euros (0 when there are no funds).
    """
    config = config or settings
    floor = _base_micro_eur(config) * config.free_pool_daily_max_multiple
    return max(min(max(floor, funds_micro_eur // config.free_pool_limit_divisor), funds_micro_eur), 0)


def roll(
    pot_micro_eur: int, since: date, day: date, config: Settings | None = None
) -> tuple[int, list[tuple[date, int]]]:
    """
    The pot after the rollovers from ``since`` (exclusive) to ``day`` (inclusive), nothing spent in between.

    :param pot_micro_eur: The pot on ``since``.
    :param since: The last day already topped up.
    :param day: The day to bring the pot up to.
    :param config: The settings (the service's by default).
    :return: The pot, and each rollover's top-up (day, micro-euros; none once a top-up would be 0).
    """
    topups: list[tuple[date, int]] = []
    current = since
    while current < day:
        current += timedelta(days=1)
        amount = topup_micro_eur(pot_micro_eur, config)
        if amount <= 0:
            break  # nothing spent in between: every later rollover adds nothing either
        pot_micro_eur += amount
        topups.append((current, amount))
    return pot_micro_eur, topups


async def _ensure_pool(conn: asyncpg.Connection, config: Settings, day: date) -> None:
    """
    Make the pool row exist (the first day's top-up in it) and roll it over up to ``day``.

    :param conn: A connection (in a transaction).
    :param config: The settings.
    :param day: The day to bring the pool up to.
    """
    first = topup_micro_eur(0, config)
    created = await conn.fetchval(
        "INSERT INTO free_pool (id, micro_eur, day_funds_micro_eur, credited_day) VALUES (1, $1, $1, $2) "
        "ON CONFLICT (id) DO NOTHING RETURNING id",
        first,
        day,
    )
    if created is not None and first > 0:
        await conn.execute(
            "INSERT INTO free_pool_topups (day, micro_eur) VALUES ($1, $2) ON CONFLICT (day) DO NOTHING", day, first
        )
    row = await conn.fetchrow("SELECT micro_eur, credited_day FROM free_pool WHERE id = 1 FOR UPDATE")
    if row["credited_day"] >= day:
        return
    pot, topups = roll(int(row["micro_eur"]), row["credited_day"], day, config)
    # The new day's funds: the pot at its start (no donations yet).
    await conn.execute(
        "UPDATE free_pool SET micro_eur = $1, day_funds_micro_eur = $1, credited_day = $2 WHERE id = 1", pot, day
    )
    for topped, amount in topups:
        await conn.execute(
            "INSERT INTO free_pool_topups (day, micro_eur) VALUES ($1, $2) ON CONFLICT (day) DO NOTHING",
            topped,
            amount,
        )


async def _draw(conn: asyncpg.Connection, amount: int) -> None:
    """
    Draw free spend from the pot (past zero it goes into debt that the next top-ups pay off).

    :param conn: A connection (in a transaction; the pool row exists).
    :param amount: Micro-euros.
    """
    await conn.execute("UPDATE free_pool SET micro_eur = micro_eur - $1 WHERE id = 1", amount)


async def flush(db: asyncpg.Pool, config: Settings | None = None) -> None:
    """
    Add what is in memory to the database: each day's spend and free checks, the free spend drawn from the pool.

    :param db: The pool.
    :param config: The settings (the service's by default).
    """
    config = config or settings
    free, paid, checks = _pending.take(), _pending_paid.take(), _pending_checks.take()
    try:
        async with db.acquire() as conn, conn.transaction():
            for day in sorted(set(free) | set(paid) | set(checks)):
                # Roll over up to the spend's day first: a top-up is computed on the pot as it was at midnight.
                await _ensure_pool(conn, config, day)
                spent = free.get(day, 0)
                await conn.execute(
                    "INSERT INTO llm_spend_days (day, free_micro_eur, paid_micro_eur, free_checks) "
                    "VALUES ($1, $2, $3, $4) ON CONFLICT (day) DO UPDATE SET "
                    "free_micro_eur = llm_spend_days.free_micro_eur + EXCLUDED.free_micro_eur, "
                    "paid_micro_eur = llm_spend_days.paid_micro_eur + EXCLUDED.paid_micro_eur, "
                    "free_checks = llm_spend_days.free_checks + EXCLUDED.free_checks",
                    day,
                    spent,
                    paid.get(day, 0),
                    checks.get(day, 0),
                )
                if spent:
                    await _draw(conn, spent)
            await _ensure_pool(conn, config, today())
        free, paid, checks = {}, {}, {}
    finally:
        _pending.put_back(free)
        _pending_paid.put_back(paid)
        _pending_checks.put_back(checks)


@dataclass(frozen=True)
class Standing:
    """Where the free pool and today's limit stand."""

    pool_micro_eur: int
    spent_today_micro_eur: int
    day_limit_micro_eur: int  # max(€9, today's funds ÷ 10), never above the funds (:func:`day_limit_micro_eur`)

    @property
    def reached(self) -> bool:
        """Whether free LLM work pauses: the pool is empty, or today's limit is spent."""
        return self.pool_micro_eur <= 0 or self.spent_today_micro_eur >= self.day_limit_micro_eur

    @property
    def scope(self) -> Literal["day"] | None:
        """
        Until when free checks are paused, if they are: always until 00:00 UTC.

        :return: ``day``, or ``None``.
        """
        return "day" if self.reached else None

    @property
    def left_micro_eur(self) -> int:
        """What free work may still spend today: ``min(limit - spent today, pot)``, at least 0."""
        return max(min(self.pool_micro_eur, self.day_limit_micro_eur - self.spent_today_micro_eur), 0)

    def retry_after_s(self, now: datetime | None = None) -> int:
        """
        Seconds until free checks are back: 00:00 UTC.

        :param now: The time (now by default).
        :return: Seconds (1 at least; 0 when they aren't paused).
        """
        return seconds_to_tomorrow(now) if self.reached else 0


async def standing(db: Executor | None, config: Settings | None = None, now: datetime | None = None) -> Standing:
    """
    Where the pool stands now, what is in memory counted. Without a database it counts as empty.

    :param db: A pool or connection, or ``None``.
    :param config: The settings (the service's by default).
    :param now: The time (now by default).
    :return: The standing.
    """
    config = config or settings
    if db is None:
        limit = _base_micro_eur(config) * config.free_pool_daily_max_multiple
        return Standing(0, limit, limit)
    day = today(now)
    row = await db.fetchrow("SELECT micro_eur, day_funds_micro_eur, credited_day FROM free_pool WHERE id = 1")
    if row is None:
        pool = funds = topup_micro_eur(0, config)  # the first day's top-up, added at the first flush
    elif row["credited_day"] < day:
        pool, _ = roll(int(row["micro_eur"]), row["credited_day"], day, config)  # rollovers not written yet
        funds = pool
    else:
        pool, funds = int(row["micro_eur"]), int(row["day_funds_micro_eur"])
    spent = int(await db.fetchval("SELECT free_micro_eur FROM llm_spend_days WHERE day = $1", day) or 0)
    return Standing(pool - _pending.total(), spent + _pending.get(day), day_limit_micro_eur(funds, config))


async def average_free_check_micro_eur(db: Executor, config: Settings | None = None) -> int:
    """
    The measured average cost of a free deep check: free spend over free deep checks, the last two weeks.

    :param db: A pool or connection.
    :param config: The settings (the estimate ``free_check_cost_eur`` until there is something to measure).
    :return: Micro-euros, at least 1.
    """
    config = config or settings
    row = await db.fetchrow(
        "SELECT COALESCE(SUM(free_micro_eur), 0) AS spent, COALESCE(SUM(free_checks), 0) AS checks "
        "FROM llm_spend_days WHERE day > $1",
        today() - timedelta(days=_COST_DAYS),
    )
    if row is None or int(row["checks"]) < 20:  # too few to measure
        return max(int(config.free_check_cost_eur * MICRO), 1)
    return max(int(row["spent"]) // int(row["checks"]), 1)


async def checks_left_today(db: Executor | None, config: Settings | None = None) -> int:
    """
    How many free deep checks may still run today, in public: what is left ÷ ``public_cost_per_check_eur``.

    The public figure (€0.03 a check: €3 shows 100), not the measured average, which stays internal.

    :param db: A pool or connection, or ``None``.
    :param config: The settings (the service's by default).
    :return: A count (0 when paused).
    """
    if db is None:
        return 0
    config = config or settings
    return public_checks((await standing(db, config)).left_micro_eur, config)


def public_checks(micro_eur: int, config: Settings | None = None) -> int:
    """
    Euros as a number of free deep checks, in public: ``micro_eur`` ÷ ``public_cost_per_check_eur``, rounded down.

    The one count /v1/pricing and /live both show (€0.03 a check: €3 is 100).

    :param micro_eur: Micro-euros (negative counts as none).
    :param config: The settings (the service's by default).
    :return: The checks.
    """
    config = config or settings
    return max(micro_eur, 0) // int(config.public_cost_per_check_eur * MICRO)


async def add_donations(
    db: asyncpg.Pool, amounts_eur: list[Decimal], note: str = "", config: Settings | None = None
) -> list[int]:
    """
    Add donations to the pool: one ledger entry each (amount, day, note).

    The ledger, ``free_pool_donations``, has one row per donation, so its rows count the donations
    (:func:`donation_count`, what /live shows as supporters). A donation is in the pot at once and in today's funds,
    so it raises today's limit at once when the funds pass ten times the €9 floor (:func:`day_limit_micro_eur`).

    :param db: The pool.
    :param amounts_eur: The donations' amounts in euros (each positive), one entry each.
    :param note: A short note for every entry (never anything about a donor).
    :param config: The settings (the service's by default).
    :return: The ledger rows' ids, in order.
    :raises ValueError: If there is none, or an amount isn't positive.
    """
    if not amounts_eur or any(a <= 0 for a in amounts_eur):
        raise ValueError("donations must be positive, at least one")
    micros = [int(a * MICRO) for a in amounts_eur]
    day = today()
    async with db.acquire() as conn, conn.transaction():
        await _ensure_pool(conn, config or settings, day)
        await conn.execute(
            "UPDATE free_pool SET micro_eur = micro_eur + $1, day_funds_micro_eur = day_funds_micro_eur + $1 "
            "WHERE id = 1",
            sum(micros),
        )
        return [
            int(
                await conn.fetchval(
                    "INSERT INTO free_pool_donations (day, micro_eur, note) VALUES ($1, $2, $3) RETURNING id",
                    day,
                    micro,
                    note[:200],
                )
            )
            for micro in micros
        ]


async def add_donation(db: asyncpg.Pool, amount_eur: Decimal, note: str = "", config: Settings | None = None) -> int:
    """
    Add one donation to the pool (:func:`add_donations`).

    :param db: The pool.
    :param amount_eur: The amount in euros (positive).
    :param note: A short note (never anything about the donor).
    :param config: The settings (the service's by default).
    :return: The ledger row's id.
    """
    return (await add_donations(db, [amount_eur], note, config))[0]


async def donation_count(db: asyncpg.Pool) -> int:
    """
    How many donations the ledger holds: one entry each, nothing about who gave.

    :param db: The pool.
    :return: The number of donations.
    """
    return int(await db.fetchval("SELECT count(*) FROM free_pool_donations"))


async def pool_summary(db: asyncpg.Pool, config: Settings | None = None) -> dict[str, Any]:
    """
    The pool for the operator: euros, today's spend and limit, the average cost of a check, the ledgers.

    ``topped_up_eur`` and ``donated_eur`` are what went in since the start (the developer's top-ups, donations).

    :param db: The pool.
    :param config: The settings (the service's by default).
    :return: The summary.
    """
    config = config or settings
    async with db.acquire() as conn, conn.transaction():
        await _ensure_pool(conn, config, today())
    now = await standing(db, config)
    row = await db.fetchrow(
        "SELECT (SELECT COALESCE(SUM(micro_eur), 0) FROM free_pool_topups) AS topped_up, "
        "(SELECT COALESCE(SUM(micro_eur), 0) FROM free_pool_donations) AS donated, "
        "(SELECT COALESCE(SUM(micro_eur), 0) FROM free_pool_topups WHERE day = $1) AS topped_up_today",
        today(),
    )
    assert row is not None  # noqa: S101 - one row of subqueries
    donations = await db.fetch("SELECT id, day, micro_eur, note FROM free_pool_donations ORDER BY id DESC LIMIT 50")

    def eur(micro: int) -> str:
        return format(Decimal(micro) / MICRO, ".2f")

    return {
        "pool_eur": eur(now.pool_micro_eur),
        "topped_up_eur": eur(int(row["topped_up"])),
        "topped_up_today_eur": eur(int(row["topped_up_today"])),
        "donated_eur": eur(int(row["donated"])),
        "spent_today_eur": eur(now.spent_today_micro_eur),
        "day_limit_eur": eur(now.day_limit_micro_eur),
        "paused": now.reached,
        "average_check_eur": format(Decimal(await average_free_check_micro_eur(db, config)) / MICRO, ".4f"),
        "checks_left_today": await checks_left_today(db, config),
        "donations": [
            {"id": d["id"], "day": d["day"].isoformat(), "eur": eur(int(d["micro_eur"])), "note": d["note"]}
            for d in donations
        ],
    }


async def spent_free_micro_eur(db: Executor, day: date | None = None) -> int:
    """
    A day's free spend: the database's row plus what is still in memory.

    :param db: A pool or connection.
    :param day: The day (today by default).
    :return: Micro-euros.
    """
    day = day or today()
    stored = await db.fetchval("SELECT free_micro_eur FROM llm_spend_days WHERE day = $1", day)
    return int(stored or 0) + _pending.get(day)


async def run_forever(pool: asyncpg.Pool, interval_s: float = 5.0) -> None:
    """
    Flush the meter every ``interval_s`` until cancelled (then once more).

    :param pool: The database pool.
    :param interval_s: Seconds between flushes.
    """
    try:
        while True:
            await asyncio.sleep(interval_s)
            try:
                await flush(pool)
            except Exception as exc:  # noqa: BLE001 - kept in memory, retried next round
                logger.warning("llm_spend_flush_failed", error=type(exc).__name__)
    finally:
        try:
            await asyncio.shield(flush(pool))
        except Exception as exc:  # noqa: BLE001 - shutting down
            logger.warning("llm_spend_flush_failed", error=type(exc).__name__)
