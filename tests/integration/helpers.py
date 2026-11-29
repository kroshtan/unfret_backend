"""What the engine's integration tests share: a page to check, a solver for the proof of work, a bearer header."""

import itertools

from unfret.pow import pow_ok

PAGE = {"page_content": "<h1>Sweater</h1>", "url": "https://shop.test/sweater"}


def solve(challenge: str, bits: int) -> str:
    for n in itertools.count():
        if pow_ok(challenge, str(n), bits):
            return str(n)
    raise AssertionError  # pragma: no cover


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
