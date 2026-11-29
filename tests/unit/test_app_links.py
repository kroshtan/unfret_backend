"""
The pass's phone link: ``/pass`` (the Android app's verified App Link, else a hop to ``/check``) and assetlinks.json.

The QR code on /my-checks holds ``<site>/pass#pass=<pass>``. With Unfret for Android installed, Android opens it in
the app, because ``/.well-known/assetlinks.json`` names the app's package and release certificate; anywhere else
``/pass`` forwards to ``/check`` with the fragment, and ``/check#pass=…`` (in older codes too) asks before it keeps
the pass.
"""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from unfret import android_app_links, android_release
from unfret.main import app
from unfret.routes.pages import STATIC_DIR, asset_tag

PASS = "ufk_abcdefghij_" + "a" * 52
# unfret_android/docs/release-cert.sha256, as assetlinks.json writes it; the package is the app's applicationId.
CERT = "3E:71:EF:6B:76:FA:BA:49:41:97:22:AE:99:8A:42:4B:38:A7:E9:05:C6:A4:48:4A:37:F8:A9:6F:E4:5F:66:34"
APP_REPO = Path(__file__).resolve().parents[3] / "unfret_android"


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ── /.well-known/assetlinks.json ─────────────────────────────────────────────────────────────────────────────────


async def test_assetlinks_names_the_app_and_its_release_certificate(client: httpx.AsyncClient) -> None:
    response = await client.get("/.well-known/assetlinks.json", follow_redirects=False)

    # Android's verifier is strict: a 200, application/json, and no redirect.
    assert response.status_code == 200 and "location" not in response.headers
    assert response.headers["content-type"] == "application/json"
    assert response.json() == [
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": "net.unfret.android",
                "sha256_cert_fingerprints": [CERT],
            },
        }
    ]
    assert android_release.fingerprint(android_release.SIGNING_CERT_SHA256) == CERT


async def test_assetlinks_is_the_same_on_dev(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from unfret.config import settings  # noqa: PLC0415 - patched for this test only

    production = (await client.get("/.well-known/assetlinks.json")).json()
    monkeypatch.setattr(settings, "public_base_url", "https://dev.example.test/")
    assert (await client.get("/.well-known/assetlinks.json")).json() == production


@pytest.mark.skipif(not APP_REPO.is_dir(), reason="the app's checkout isn't next to this one")
def test_assetlinks_matches_the_app_repository() -> None:
    gradle = (APP_REPO / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert f'applicationId = "{android_app_links.PACKAGE_NAME}"' in gradle
    pinned = (APP_REPO / "docs" / "release-cert.sha256").read_text(encoding="utf-8").strip()
    assert pinned.replace(":", "").lower() == android_release.SIGNING_CERT_SHA256


# ── /pass ────────────────────────────────────────────────────────────────────────────────────────────────────────


# ── /check#pass= still works (older QR codes, and where /pass forwards) ──────────────────────────────────────────


async def test_the_checker_still_takes_a_pass_from_the_fragment(client: httpx.AsyncClient) -> None:
    page = await client.get("/check")
    assert page.status_code == 200
    assert f'<script type="module" src="/static/{asset_tag()}/check.js">' in page.text
    assert 'id="pass-offer"' in page.text and "Use this pass here?" in page.text

    script = (STATIC_DIR / "check.js").read_text(encoding="utf-8")
    take = script.split("function takeSharedLink() {", 1)[1].split("\n}\n", 1)[0]
    assert "new URLSearchParams(window.location.hash.slice(1))" in take
    assert 'fragment.get("pass")' in take and "PASS_RE.test(pass)" in take
    assert 'history.replaceState(null, "", window.location.pathname)' in take  # cleared from the address bar
    # The pass found there goes to receivePass, which asks first (test_onboarding checks that it never just keeps it).
    assert "if (shared.pass) void receivePass(shared.pass);" in script
