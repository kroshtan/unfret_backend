"""
The proof of work both the engine (deep checks, :mod:`unfret.deep_pow`) and the developer pass check.

A challenge is solved by a ``solution`` for which ``SHA-256(challenge + ":" + solution)`` starts with the asked
number of zero bits. This module has no other dependencies, so a service in front of the engine can copy it as is.
"""

import hashlib


def _leading_zero_bits(digest: bytes) -> int:
    bits = 0
    for byte in digest:
        if byte:
            return bits + 8 - byte.bit_length()
        bits += 8
    return bits


def pow_ok(challenge: str, solution: str, bits: int) -> bool:
    """
    Whether ``SHA-256(challenge + ":" + solution)`` starts with ``bits`` zero bits.

    :param challenge: The challenge string.
    :param solution: The caller's answer (at most 32 characters).
    :param bits: The difficulty.
    :return: ``True`` if the work was done.
    """
    if not 0 < len(solution) <= 32:
        return False
    return _leading_zero_bits(hashlib.sha256(f"{challenge}:{solution}".encode()).digest()) >= bits
