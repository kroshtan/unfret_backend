"""
The engine's end-to-end sweep: every path a shopper's client takes, against dev (real infrastructure).

Free quick and deep checks (with the proof of work), the free pool in ``/v1/pricing``, streamed analyses, pages that
can't be read, an older store client's pass, the public pages and the operator endpoints, and that nothing of the
checked pages stays in dev's logs or database. Passes, x402, top-ups, OAuth and the remote MCP server are the B2B
service's: its own sweep covers them. Fixture pages are served from the forge at the commit dev runs, each URL carrying
this run's marker. Settings: ``UNFRET_E2E_*`` (README, "End-to-end sweep").
"""

import subprocess
from typing import Any

import httpx
import pytest

from tests.e2e.conftest import Target, bearer
from tests.e2e.helpers import (
    DEV_APP_FILTER,
    DEV_DB_CONTAINER,
    E2EConfig,
    fixture_url,
    nonce_hits,
    parse_sse,
    ssh_command,
)
from unfret.pow import pow_ok

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio(loop_scope="session")]

PRODUCT_PAGE = "shopify-productgroup-us.html"  # a product page with a price: assessed by both tiers
BOT_CHECK_PAGE = "bot-check-interstitial.html"
THIN_PAGE = "script-shell.html"
MISSING_PAGE = "no-such-page.html"  # not in the repository: the forge answers 404


def page(target: Target, name: str, label: str) -> str:
    return fixture_url(target.fixture_ref, name, target.nonce, label)


def solve(challenge: str, bits: int) -> str:
    """A solution to a proof-of-work challenge, as the extension and the app find one."""
    n = 0
    while not pow_ok(challenge, str(n), bits):
        n += 1
    return str(n)


async def pricing(api: httpx.AsyncClient) -> dict[str, Any]:
    response = await api.get("/v1/pricing")
    assert response.status_code == 200
    document: dict[str, Any] = response.json()
    return document


# ── The deployment ─────────────────────────────────────────────────────────────────────────────────────────────


async def test_health_and_readiness_report_the_release(api: httpx.AsyncClient, config: E2EConfig) -> None:
    live = await api.get("/v1/health")
    assert live.status_code == 200
    assert live.json()["status"] == "healthy"
    assert live.json()["commit"], "the image doesn't report its commit (GIT_SHA build argument)"
    if config.expected_commit:
        assert live.json()["commit"] == config.expected_commit

    ready = await api.get("/v1/health/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ready"
    assert body["commit"] == live.json()["commit"]
    assert body["model_version"]
    assert body["internal_api"] == "on", "the B2B service can't reach the engine without its internal token"


# ── Free checks for shoppers (no pass) ─────────────────────────────────────────────────────────────────────────


def assert_free(response: httpx.Response) -> dict[str, Any]:
    """
    Check that a deep check was a shopper's free one: answered, not charged, tied to no pass.

    :param response: The response of ``POST /v1/analyze``.
    :return: Its body.
    """
    if response.status_code == 429 and response.json().get("error_code") == "FREE_CHECKS_PAUSED":
        pytest.fail(f"dev's free pool is paused, so free deep checks can't be tested: {response.text[:200]}")
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    assert result["free_check"] is True
    assert result["charged"] is False
    assert "report_token" not in result
    assert "balance_usd_micros" not in result or result["balance_usd_micros"] is None
    return result


async def solved_challenge(api: httpx.AsyncClient) -> dict[str, str]:
    challenge = await api.get("/v1/analyze/challenge")
    assert challenge.status_code == 200, challenge.text
    body = challenge.json()
    if body["paused"]:
        pytest.fail(f"dev's free pool is paused, so free deep checks can't be tested: {body.get('pause')}")
    return {"challenge": body["challenge"], "solution": solve(body["challenge"], body["bits"])}


async def test_a_deep_check_without_a_pass_needs_a_solved_challenge(api: httpx.AsyncClient, target: Target) -> None:
    body = {"url": page(target, PRODUCT_PAGE, "anonymous")}

    anonymous = await api.post("/v1/analyze", json=body)
    forged = await api.post("/v1/analyze", json=body, headers=bearer("ufk_" + "a" * 10 + "_" + "a" * 52))

    assert anonymous.status_code == 428, anonymous.text
    assert anonymous.json()["error_code"] == "PROOF_OF_WORK_REQUIRED"
    assert forged.status_code == 401
    assert forged.json()["error_code"] == "INVALID_API_KEY"


async def test_a_free_deep_check_with_its_proof_of_work_and_a_wrong_result_label_token(
    api: httpx.AsyncClient, target: Target
) -> None:
    proof = await solved_challenge(api)
    body = {"url": page(target, PRODUCT_PAGE, "free-deep"), "proof_of_work": proof}

    first = await api.post("/v1/analyze", json=body)
    again = await api.post("/v1/analyze", json=body)  # a challenge works once

    result = assert_free(first)
    assert result["share_token"] and result["label_token"]
    assert result["verdict"]["risk"]["level"] in range(5)
    assert (again.status_code, again.json()["error_code"]) == (400, "BAD_CHALLENGE")


async def test_a_streamed_free_deep_check_reports_steps_then_the_result(
    api: httpx.AsyncClient, target: Target
) -> None:
    proof = await solved_challenge(api)

    response = await api.post(
        "/v1/analyze/stream", json={"url": page(target, PRODUCT_PAGE, "stream"), "proof_of_work": proof}
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names.count("result") == 1 and names[-1] == "result", names
    assert "step" in names
    assert events[-1][1]["charged"] is False


async def test_a_quick_check_is_free_for_everyone(api: httpx.AsyncClient, target: Target) -> None:
    response = await api.post("/v1/analyze", json={"url": page(target, PRODUCT_PAGE, "free-quick"), "tier": "quick"})

    assert response.status_code == 200, response.text
    assert response.json()["charged"] is False


async def test_pricing_describes_free_checks_and_the_donate_link(api: httpx.AsyncClient) -> None:
    free = (await pricing(api))["free"]
    donate = await api.get("/donate", follow_redirects=False)

    assert free["quick_checks"] is True and free["deep_checks"] is True
    assert free["proof_of_work"]["challenge_url"] == "/v1/analyze/challenge"
    assert free["checks_per_pass"] == 0
    assert donate.status_code == 302
    assert donate.headers["location"].startswith("https://toolshed.kroshtan.com/donate"), donate.headers["location"]


@pytest.mark.parametrize(
    ("fixture", "url", "code"),
    [
        (BOT_CHECK_PAGE, None, "PAGE_BLOCKED"),
        (MISSING_PAGE, None, "PAGE_UNAVAILABLE"),
        (None, "http://127.0.0.1/products/e2e", "INVALID_URL"),
        (THIN_PAGE, None, "PAGE_TOO_THIN"),
    ],
)
async def test_a_page_that_cant_be_read_is_a_free_422(
    *, api: httpx.AsyncClient, target: Target, fixture: str | None, url: str | None, code: str
) -> None:
    response = await api.post(
        "/v1/analyze", json={"url": url or page(target, str(fixture), code.lower()), "tier": "quick"}
    )

    assert response.status_code == 422, response.text
    assert response.json()["error_code"] == code


async def test_an_invalid_request_is_a_free_validation_error(api: httpx.AsyncClient) -> None:
    response = await api.post("/v1/analyze", json={"flags": "not-a-list"})

    assert response.status_code == 422
    assert response.json()["error_code"] == "VALIDATION_ERROR"


# ── Public pages and operator endpoints ───────────────────────────────────────────────────────────────────────


async def test_the_retired_showcase_is_gone(api: httpx.AsyncClient) -> None:
    for path in ("/v1/showcase", "/v1/showcase/1", "/showcase/1"):
        assert (await api.get(path)).status_code == 404, path


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/v1/admin/reports"), ("GET", "/v1/admin/free-pool"), ("GET", "/v1/admin/objections")],
)
async def test_operator_endpoints_need_the_operator_token(api: httpx.AsyncClient, method: str, path: str) -> None:
    anonymous = await api.request(method, path)
    wrong = await api.request(method, path, headers=bearer("not-the-operator-token"))

    assert anonymous.status_code == 401
    assert wrong.status_code == 401
    assert anonymous.json()["error_code"] == "UNAUTHORIZED"


# ── Privacy: nothing of the checked pages stayed behind (last: after every check above) ───────────────────────


def _remote(config: E2EConfig, *words: str) -> str:
    done = subprocess.run(
        ssh_command(config.ssh_target, *words), capture_output=True, text=True, timeout=300, check=False
    )
    assert done.returncode == 0, f"ssh {' '.join(words[:3])}…: exit {done.returncode}: {done.stderr[-300:]}"
    return done.stdout + done.stderr


async def test_no_checked_url_is_in_devs_logs_or_database(config: E2EConfig, target: Target) -> None:
    if not config.ssh_target:
        pytest.skip("set UNFRET_E2E_SSH=kamal@git.kroshtan.com to search dev's logs and database")
    since = target.started_at.strftime("%Y-%m-%dT%H:%M:%SZ")

    names = _remote(config, "docker", "ps", "--format", "{{.Names}}", *DEV_APP_FILTER).split()
    assert names, "no running dev app container found"
    logs = "".join(_remote(config, "docker", "logs", "--since", since, name) for name in names)
    dump = _remote(config, "docker", "exec", DEV_DB_CONTAINER, "pg_dump", "-U", "unfret", "unfret")

    assert "skills_used" in logs, "the logs searched don't cover this run"
    assert "PostgreSQL database dump complete" in dump
    assert nonce_hits(logs, target.nonce) == 0, "a checked URL is in dev's logs"
    assert nonce_hits(dump, target.nonce) == 0, "a checked URL is in dev's database"
