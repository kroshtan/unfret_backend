"""
Passes the B2B service issued, recognised (never charged) by the engine: ``b2b.legacy_pass_hashes``.

Older store clients (the extension up to 0.14, the Android app up to 0.2) send a pass with their checks instead of a
proof of work, and with their reports. The passes themselves live in the B2B service's database tables; the engine
reads one SELECT-only view of them (migration 50): each pass's id and the SHA-256 of its key, nothing about balances,
purchases or their owner. A pass is ``ufk_<id>_<secret>``: 10 and 52 base32 characters (the B2B service's format).
"""

import hashlib
import hmac
import re

import asyncpg

KEY_PREFIX = "ufk_"
ACCOUNT_PREFIX = "key:"
_PASS_RE = re.compile(r"^ufk_([a-z2-7]{10})_[a-z2-7]{52}$")

type Executor = asyncpg.Pool | asyncpg.Connection


def is_pass(token: str) -> bool:
    """
    Whether a bearer token is meant as a pass (rather than a wallet's session token).

    :param token: The token.
    :return: ``True`` for anything starting ``ufk_``.
    """
    return token.startswith(KEY_PREFIX)


def is_pass_account(account: str) -> bool:
    """
    Whether an account is a pass's (``key:<id>``) rather than a wallet's.

    :param account: The account.
    :return: ``True`` for ``key:<id>``.
    """
    return account.startswith(ACCOUNT_PREFIX)


async def authenticate(db: Executor, token: str) -> str | None:
    """
    The account of a pass, if it is one the B2B service issued and hasn't rotated away.

    :param db: A pool or connection.
    :param token: The pass, as sent.
    :return: ``key:<id>``, or ``None`` for a malformed, unknown or rotated pass.
    """
    match = _PASS_RE.fullmatch(token.strip())
    if match is None:
        return None
    stored = await db.fetchval("SELECT key_hash FROM b2b.legacy_pass_hashes WHERE id = $1", match.group(1))
    if stored is None or not hmac.compare_digest(bytes(stored), hashlib.sha256(token.strip().encode()).digest()):
        return None
    return ACCOUNT_PREFIX + match.group(1)
