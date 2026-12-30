import os
import shutil
from collections.abc import Awaitable, Callable, Iterator
from typing import Any, NoReturn

import pytest

from unfret import scoring
from unfret.net import FetchedPage
from unfret.reports import second_opinion
from unfret.visitors import DailyLimit, RateLimit


def unavailable(reason: str) -> NoReturn:
    """
    Skip a test whose prerequisite is missing locally; in CI (``CI`` set) a missing prerequisite is a failure.

    :param reason: What is missing.
    """
    if os.getenv("CI"):
        pytest.fail(f"{reason} (CI must run every test)")
    pytest.skip(reason)


def page_fetcher(fetch: Callable[..., Awaitable[bytes]]) -> Callable[..., Awaitable[FetchedPage]]:
    """
    A stand-in for :func:`unfret.net.fetch_public_page` from one for ``fetch_public``: the page, at the URL asked for.

    :param fetch: An async ``(url, **kwargs) -> bytes``.
    :return: An async ``(url, **kwargs) -> FetchedPage`` (no redirects).
    """

    async def fetch_page(url: str, **kwargs: Any) -> FetchedPage:
        return FetchedPage(await fetch(url, **kwargs), url)

    return fetch_page


@pytest.fixture(autouse=True)
def finding_strength_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Findings' strength counts (the default), whatever UNFRET_FINDING_STRENGTH says here; tests of it off set it."""
    monkeypatch.setattr(scoring.settings, "finding_strength", True)


@pytest.fixture(autouse=True)
def no_shipped_scorer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests use the LLM-judge path unless they pass a model explicitly; the shipped artifact changes over time."""
    monkeypatch.setattr(scoring, "load_model", lambda path=scoring.MODEL_PATH: None)
    # A retrained scorer configured on this machine (UNFRET_MODEL_PATH in the environment or .env) never reaches a
    # test: tests that read an artifact read the baseline.
    monkeypatch.setattr(scoring.settings, "model_path", "")
    monkeypatch.setattr(scoring.settings, "model_quick_path", "")


@pytest.fixture(autouse=True)
def no_second_opinion_calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test asks a real model for a report's second opinion (a provider key in .env would otherwise reach one)."""
    monkeypatch.setattr(scoring.settings, "report_second_opinion_model", "")
    yield
    second_opinion.use_model(None)


@pytest.fixture(autouse=True)
def no_photo_model_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test fetches product photos or asks a vision model about them unless it turns the photo check on."""
    monkeypatch.setattr(scoring.settings, "photo_claims", False)


@pytest.fixture(autouse=True)
def no_archive_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reaches Common Crawl or the Internet Archive (a shop without a registry date asks for a first copy)."""
    from unfret.graph.skills import common_crawl, domain_history  # noqa: PLC0415 - keep the graph out of import time

    async def offline(url: str, **_: object) -> bytes:
        raise ConnectionError("No web archives in tests: pass recorded answers (tests/fixtures/wayback, commoncrawl).")

    monkeypatch.setattr(domain_history, "fetch_public", offline)
    monkeypatch.setattr(common_crawl, "fetch_public", offline)
    monkeypatch.setattr(domain_history, "pace", domain_history.new_pace())
    monkeypatch.setattr(common_crawl, "pace", common_crawl.new_pace())
    monkeypatch.setattr(common_crawl, "_crawls", None)


@pytest.fixture(autouse=True)
def no_privacy_policy_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test fetches a shop's privacy policy unless it patches one in (unfret.addons.policy.fetch_public)."""
    from unfret.addons import policy  # noqa: PLC0415 - keep the LLM client out of import time

    async def offline(url: str, **_: object) -> bytes:
        raise ConnectionError("No privacy policy fetches in tests: patch unfret.addons.policy.fetch_public.")

    monkeypatch.setattr(policy, "fetch_public", offline)


@pytest.fixture(autouse=True)
def restore_app_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Whatever a test sets on the app (pool, graphs) is put back afterwards, so none leaks."""
    from unfret.main import app  # noqa: PLC0415 - keep the app out of import time for unrelated tests

    before = dict(vars(app))
    yield
    # Undo the monkeypatches first: one made after a fixture set an attribute would put that value back.
    monkeypatch.undo()
    for name in set(vars(app)) - set(before):
        delattr(app, name)
    for name, value in before.items():
        if vars(app).get(name) is not value:
            setattr(app, name, value)


@pytest.fixture(autouse=True)
def fresh_free_check_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks and reports are counted per visitor network and per account in memory: each test afresh."""
    from unfret.routes import analyze  # noqa: PLC0415 - keep the app out of import time for unrelated tests

    monkeypatch.setattr(
        analyze, "_free_deep_rate", RateLimit(analyze.settings.free_deep_checks_per_ip_per_hour, window_s=3600)
    )
    monkeypatch.setattr(
        analyze, "_legacy_pass_rate", RateLimit(analyze.settings.legacy_pass_free_deep_per_hour, window_s=3600)
    )
    monkeypatch.setattr(analyze, "_quick_rate", RateLimit(analyze.settings.quick_checks_per_minute))
    monkeypatch.setattr(
        analyze, "_challenge_rate", RateLimit(analyze.settings.challenges_per_ip_per_10_minutes, window_s=600)
    )
    monkeypatch.setattr(analyze, "_fetch_rate", RateLimit(analyze.settings.analyze_fetch_per_minute))
    from unfret.routes import labels  # noqa: PLC0415 - as above

    monkeypatch.setattr(labels, "_reports_from", DailyLimit(labels.settings.reports_per_network_per_day, 1 << 62))


@pytest.fixture
def node() -> None:
    """Tests that run the pages' JavaScript need node (CI has it: it runs the checkout action)."""
    if shutil.which("node") is None:
        unavailable("node not installed")


@pytest.fixture(autouse=True)
def fresh_thumbnail_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Thumbnails remember failed photos and count requests per visitor network in memory: each test starts afresh."""
    from unfret.routes import images  # noqa: PLC0415 - keep the app out of import time for unrelated tests

    monkeypatch.setattr(images, "_failed", {})
    monkeypatch.setattr(images, "_requests", RateLimit(120))


@pytest.fixture(autouse=True)
def no_claim_audit_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks the claim audit's stronger model about a page unless it turns the audit on (with a fake model)."""
    monkeypatch.setattr(scoring.settings, "claim_audit", False)


@pytest.fixture(autouse=True)
def no_variant_check_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks the variant check's model about a page unless it turns the check on (with a fake model)."""
    monkeypatch.setattr(scoring.settings, "variant_check", False)


@pytest.fixture(autouse=True)
def fresh_scarcity_store() -> Iterator[None]:
    """Stock claims are kept in memory by default: each test starts with none (a test may swap in Postgres)."""
    from unfret import scarcity_store  # noqa: PLC0415 - keep the stores out of import time for unrelated tests

    before = scarcity_store._store
    scarcity_store.use_store(scarcity_store.MemoryScarcityStore())
    yield
    scarcity_store.use_store(before)
