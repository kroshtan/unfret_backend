"""
The dev sweep's engine part of the split: the internal API is never reachable from outside.

``/internal/v1/*`` is for the B2B service on the server's private network only. Through the edge it answers 404, with
or without a token (Caddy closes the path, and the engine refuses anything that carries the edge's headers). The B2B
part of the sweep (paid checks through ``unfret_b2b``) lives in that repository.
"""

import os

import httpx
import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio(loop_scope="session")]

INTERNAL = ("/internal/v1/free", "/internal/v1/check", "/internal/v1/pages/fetch")


@pytest.mark.parametrize("path", INTERNAL)
async def test_the_internal_api_is_not_found_from_outside(api: httpx.AsyncClient, path: str) -> None:
    token = os.environ.get("UNFRET_E2E_INTERNAL_TOKEN", "not-the-token")
    body = {"url": "https://example.com/", "tier": "quick"}
    for headers in ({}, {"Authorization": f"Bearer {token}"}):
        answer = await (
            api.get(path, headers=headers) if path.endswith("/free") else api.post(path, json=body, headers=headers)
        )
        assert answer.status_code == 404, (path, answer.status_code)
