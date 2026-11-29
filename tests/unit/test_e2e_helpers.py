"""The engine's dev sweep helpers (tests/e2e/helpers.py): settings, never production, fixture URLs, streams, ssh."""

from pathlib import Path

import pytest

from tests.e2e.helpers import (
    DEV_URL,
    FORGE_RAW,
    E2EConfig,
    E2EConfigError,
    fixture_url,
    nonce_hits,
    parse_sse,
    refuse_production,
    run_nonce,
    ssh_command,
)
from unfret.verdict_store import listing_key

ROOT = Path(__file__).resolve().parents[2]


def test_defaults_point_at_dev() -> None:
    config = E2EConfig.from_env({})
    assert config.base_url == DEV_URL == "https://dev.unfret.net"
    assert not config.no_skip
    assert not config.ssh_target


def test_settings_are_read_and_secrets_kept_out_of_repr() -> None:
    config = E2EConfig.from_env(
        {
            "UNFRET_E2E_URL": "http://localhost:8080/ ",
            "UNFRET_E2E_ADMIN_TOKEN": "operator",
            "UNFRET_E2E_INTERNAL_TOKEN": "internal",
            "UNFRET_E2E_NO_SKIP": "1",
            "UNFRET_E2E_COMMIT": "abc1234",
        }
    )
    assert config.base_url == "http://localhost:8080"
    assert config.no_skip and config.expected_commit == "abc1234"
    assert "operator" not in repr(config) and "internal" not in repr(config)


def test_production_is_refused() -> None:
    with pytest.raises(E2EConfigError):
        refuse_production("https://unfret.net")
    refuse_production(DEV_URL)


def test_fixture_urls_are_immutable_unique_and_keep_the_marker() -> None:
    nonce = run_nonce()
    url = fixture_url("d441b63f", "script-shell.html", nonce, "too thin")
    assert url == f"{FORGE_RAW}/d441b63f/tests/fixtures/pages/script-shell.html?e2e={nonce}-too%20thin"
    assert nonce != run_nonce() and len(nonce) == 27
    # The marker isn't dropped as a tracking parameter, so each use is its own listing (no fast-path answer).
    assert listing_key(url) != listing_key(fixture_url("d441b63f", "script-shell.html", nonce, "other"))
    with pytest.raises(E2EConfigError):
        fixture_url("main", "script-shell.html", nonce, "x")


@pytest.mark.parametrize("name", ["shopify-productgroup-us.html", "bot-check-interstitial.html", "script-shell.html"])
def test_the_fixture_pages_exist(name: str) -> None:
    assert (ROOT / "tests" / "fixtures" / "pages" / name).is_file()


def test_the_fixture_pages_read_as_intended() -> None:
    from unfret.page_fetch import is_challenge_page, is_too_thin  # noqa: PLC0415

    pages = ROOT / "tests" / "fixtures" / "pages"
    product = (pages / "shopify-productgroup-us.html").read_text()
    blocked = (pages / "bot-check-interstitial.html").read_text()
    shell = (pages / "script-shell.html").read_text()
    url = f"{FORGE_RAW}/abc1234/tests/fixtures/pages/page.html"
    assert not is_challenge_page(product) and not is_too_thin(product, url)
    assert is_challenge_page(blocked)
    assert not is_challenge_page(shell) and is_too_thin(shell, url)


def test_the_marker_is_counted() -> None:
    assert nonce_hits("a e2eabc b e2eabc", "e2eabc") == 2
    assert nonce_hits("nothing here", "e2eabc") == 0


def test_server_sent_events_are_parsed_in_order() -> None:
    text = 'event: step\ndata: {"skill": "a", "findings": []}\n\nevent: result\ndata: {"score": 80}\n\n'
    assert parse_sse(text) == [("step", {"skill": "a", "findings": []}), ("result", {"score": 80})]


def test_ssh_never_prompts_never_rewrites_known_hosts_and_quotes_the_remote_words() -> None:
    argv = ssh_command("kamal@git.kroshtan.com", "docker", "ps", "--format", "{{.Names}}")
    assert argv[:7] == ["ssh", "-o", "BatchMode=yes", "-o", "UpdateHostKeys=no", "-o", "CheckHostIP=no"]
    assert argv[7:9] == ["kamal@git.kroshtan.com", "--"]
    assert argv[9] == "docker ps --format '{{.Names}}'"


@pytest.mark.parametrize("target", ["-oProxyCommand=evil", "git.kroshtan.com", "kamal@host;rm"])
def test_ssh_targets_that_arent_user_at_host_are_refused(target: str) -> None:
    with pytest.raises(E2EConfigError):
        ssh_command(target, "true")
