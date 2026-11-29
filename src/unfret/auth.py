"""
Who is calling: the operator (the admin token), or the account behind a pass or a wallet's session.

Passes (``ufk_…``) and wallet sessions belong to the B2B service (``unfret_b2b``), which issues them. The engine only
recognises them, for what older store clients send with a check: a pass for their free deep checks, and a pass or
a session for a report token. A pass is looked up in ``b2b.legacy_pass_hashes`` (key id and SHA-256 of the key,
nothing else, :mod:`unfret.legacy_passes`); a session token is checked against the shared session secret. Either way
the caller is an account: the wallet's address, or ``key:<id>`` for a pass. Nothing here can charge an account.
"""

import base64
import hashlib
import hmac
import json
import time

from fastapi import Request

from unfret import legacy_passes
from unfret.config import settings
from unfret.schemas.errors import ServiceUnavailableError, UnauthorizedError


def is_admin(request: Request) -> bool:
    """
    Whether the request carries the operator's ``Authorization: Bearer`` token (constant-time comparison).

    :param request: The incoming request.
    :return: ``False`` also while no admin token is configured.
    """
    expected = settings.admin_token.get_secret_value()
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return bool(expected) and scheme.lower() == "bearer" and hmac.compare_digest(token.encode(), expected.encode())


def require_admin(request: Request) -> None:
    """
    FastAPI dependency: only the operator may call this.

    :param request: The incoming request.
    :raises UnauthorizedError: Without the admin token (or while none is configured).
    """
    if not is_admin(request):
        raise UnauthorizedError("Operator token required.")


def session_wallet(secret: str, token: str, now: float | None = None) -> str:
    """
    The wallet behind a session token the B2B service issued (its sign-in with Solana; the same token format).

    :param secret: The session secret both services share.
    :param token: The bearer token.
    :param now: The time (now by default).
    :return: The wallet address.
    :raises UnauthorizedError: If the token is forged, malformed or expired.
    """
    body, _, mac = token.partition(".")
    expected = hmac.new(secret.encode(), ("session:" + body).encode(), hashlib.sha256).hexdigest()
    if not body or not hmac.compare_digest(mac.encode(), expected.encode()):
        raise UnauthorizedError("Invalid session.")
    try:
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        address, expires = str(claims["a"]), int(claims["e"])
    except (ValueError, KeyError, TypeError) as exc:
        raise UnauthorizedError("Invalid session.") from exc
    if expires < (time.time() if now is None else now):
        raise UnauthorizedError("Session expired; sign in again.")
    return address


async def require_account(request: Request) -> str:
    """
    FastAPI dependency: the account behind ``Authorization: Bearer``, a pass or a wallet's session token.

    :param request: The incoming request.
    :return: ``key:<id>`` for a pass, or the wallet address (base58).
    :raises ServiceUnavailableError: If accounts can't be checked (no session secret or database).
    :raises UnauthorizedError: If the pass or token is missing, forged, expired or revoked.
    """
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise UnauthorizedError("Sign in first (Authorization: Bearer <token>).")
    if legacy_passes.is_pass(token):
        if request.app.db_pool is None:
            raise ServiceUnavailableError("Passes are not available right now.")
        account = await legacy_passes.authenticate(request.app.db_pool, token)
        if account is None:
            raise UnauthorizedError("Unknown or revoked API key.", error_code="INVALID_API_KEY")
        return account
    secret = settings.session_secret.get_secret_value()
    if not secret:
        raise ServiceUnavailableError("Sign-in is not available yet.")
    return session_wallet(secret, token)


async def optional_account(request: Request) -> str | None:
    """
    FastAPI dependency: the account behind ``Authorization: Bearer``, or ``None`` for a request without one.

    A header that is there but doesn't authenticate is refused as by :func:`require_account`, so an expired sign-in is
    still noticed.

    :param request: The incoming request.
    :return: The account, or ``None`` without an ``Authorization`` header.
    """
    if not request.headers.get("authorization", "").strip():
        return None
    return await require_account(request)
