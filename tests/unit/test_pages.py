"""The /connect and /checkout pages: a strict CSP, their assets load, and the JS sign-in text matches ours."""

import json
import re
import subprocess
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from unfret.config import settings
from unfret.main import app
from unfret.routes.pages import STATIC_DIR, asset_tag


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_privacy_statement_covers_private_sellers_ads(client: httpx.AsyncClient) -> None:
    text = " ".join((await client.get("/privacy")).text.split())

    assert "Never the seller's name." in text
    assert "Ad fingerprints" in text and "keyed one-way hash" in text
    assert "Kept 90 days after we last saw the ad." in text
    assert "For private sellers" in text


async def test_privacy_statement_names_the_price_observations(client: httpx.AsyncClient) -> None:
    response = await client.get("/privacy")

    assert response.status_code == 200
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "90 days" in response.text


def test_pages_are_english_only() -> None:
    # The app writes everything in English: no translated sections, and no page asks for a verdict in a language.
    # The one exception is the Dutch landing page (/nl), which links to the English pages for everything else.
    for page in STATIC_DIR.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        if page.name == "nl.html":
            assert '<html lang="nl">' in text, page.name
            continue
        assert '<html lang="en">' in text and 'lang="nl"' not in text, page.name
    for script in STATIC_DIR.glob("*.js"):
        text = script.read_text(encoding="utf-8")
        assert "Accept-Language" not in text and "navigator.language" not in text, script.name


@pytest.mark.parametrize(("path", "script"), [("/check", "/static/check.js"), ("/", "/static/home.js")])
async def test_pages_are_served_with_a_strict_policy(client: httpx.AsyncClient, path: str, script: str) -> None:
    response = await client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert f'<script type="module" src="{script.replace("/static/", f"/static/{asset_tag()}/")}">' in response.text
    assert "http://" not in response.text.replace("http://test", "")  # nothing loaded from elsewhere


@pytest.mark.parametrize("asset", ["wallet.js", "check.js", "site.css", "home.js"])
async def test_assets_are_served(client: httpx.AsyncClient, asset: str) -> None:
    response = await client.get(f"/static/{asset}")
    assert response.status_code == 200
    assert response.headers["content-type"].split(";")[0] in {"text/javascript", "application/javascript", "text/css"}
    # Caches (Cloudflare) must check before reusing, or a deploy serves a new page with an old stylesheet or script.
    assert response.headers["cache-control"] == "no-cache"


# Links the user may click to reopen /connect inside a wallet app's browser: navigations, never requests.
WALLET_UNIVERSAL_LINKS = ("https://phantom.app/ul/browse/", "https://solflare.com/ul/v1/browse/")
# A reason's links to archived copies of a shop's address (domain_history): links the user may open, never requests.
ARCHIVE_LINKS = ('"https://web.archive.org/web/"', '"https://index.commoncrawl.org/CC-MAIN-"')


# The link checker completes a typed bare domain ("shop.example/item") to a link; it is checked, never fetched here.
BARE_DOMAIN_PREFIX = "`https://${value}`"


def test_scripts_make_no_third_party_requests() -> None:
    for script in STATIC_DIR.glob("*.js"):
        text = script.read_text().replace(BARE_DOMAIN_PREFIX, "")
        for archive in ARCHIVE_LINKS:
            text = text.replace(archive, '""')
        for link in WALLET_UNIVERSAL_LINKS:
            text = text.replace(f"`{link}", "`")
        assert "https://" not in text and "http://" not in text, script.name


async def test_home_page_introduces_unfret_without_third_party_requests(client: httpx.AsyncClient) -> None:
    response = await client.get("/")
    assert response.status_code == 200
    assert "Let's look at that first." in response.text and "<span>Unfret</span>" in response.text
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert 'href="/extension"' in response.text and 'href="/privacy"' in response.text
    # Both stores filled in for the browser link's script, which points it at the visitor's own (install-button.js).
    assert "{{" not in response.text
    assert response.text.count(f'data-chrome="{settings.chrome_store_url}"') == 1
    assert response.text.count(f'data-firefox="{settings.firefox_store_url}"') == 1
    assert 'data-firefox="https://addons.mozilla.org/' in response.text
    # Its script: the browser link, the marks, the countdown and the add-on switches.
    assert response.text.count("<script") == 1
    assert f'<script type="module" src="/static/{asset_tag()}/home.js"></script>' in response.text


async def test_home_page_shows_made_up_examples_without_real_shops(client: httpx.AsyncClient) -> None:
    text = (await client.get("/")).text
    main = text.split("<main", 1)[1].split("</main>", 1)[0]
    # The test shop (a made-up shop) and a made-up example shop: no shop's photo, link or screenshot.
    assert "<img" not in main and "unfret.net/test-shop" in main and "example shop (made up)" in main
    for word in ("scam", "fraud", "fake", "shop smarter", "peace of mind", "seamless", "AI-powered", "!"):
        assert word.lower() not in re.sub(r"<[^>]+>", " ", main).lower(), word
    assert "spotted" not in text.lower() and "/v1/showcase" not in text


def test_scripts_only_load_images_the_policy_allows() -> None:
    # The pages' CSP allows images from 'self' and data: only; a blob: URL (createObjectURL) would render nothing,
    # as the checkout's QR code once did.
    for script in STATIC_DIR.glob("*.js"):
        assert "createObjectURL" not in script.read_text(encoding="utf-8"), script.name


async def test_pages_name_their_assets_under_the_build(client: httpx.AsyncClient) -> None:
    # A deploy changes every asset address, so no cache can give a new page an old stylesheet or script.
    tag = asset_tag()
    for path in ("/", "/check", "/privacy", "/extension"):
        page = (await client.get(path)).text
        assert f'"/static/{tag}/site.css"' in page, path
        assert '"/static/site.css"' not in page, path
    built = await client.get(f"/static/{tag}/site.css")
    assert built.status_code == 200 and "--bg-glow" in built.text
    assert built.headers["cache-control"] == "public, max-age=31536000, immutable"
    plain = await client.get("/static/site.css")  # an old page's address still works, and is revalidated
    assert plain.status_code == 200 and plain.headers["cache-control"] == "no-cache"
    module = await client.get(f"/static/{tag}/check-render.js")  # what check.js imports relatively
    assert module.status_code == 200


# ── One header and footer, one typeface, drawn icons ──────────────────────────────────────────────────────────

SITE_PAGES = {
    "/": None,
    "/check": "/check",
    "/privacy": None,  # in the footer, not the menu
    "/extension": "/extension",
}


@pytest.mark.parametrize(("path", "current"), SITE_PAGES.items())
async def test_every_page_has_the_shared_header_and_footer(
    client: httpx.AsyncClient, path: str, current: str | None
) -> None:
    page = (await client.get(path)).text
    assert "{{" not in page and "}}" not in page
    assert page.count('<header class="site-header">') == 1 and page.count('<footer class="site-footer">') == 1
    footer = page.split('<footer class="site-footer">', 1)[1]
    assert (
        '<p class="line">Unfret, the consumer protection tool, free for every shopper.</p>' in footer
        and "Shop without the worry" not in page
    )  # the home's line
    nav = page.split('<nav class="site-nav"', 1)[1].split("</nav>", 1)[0]
    marked = [line.strip() for line in nav.splitlines() if 'aria-current="page"' in line]
    if current is None:
        assert marked == []
    else:
        assert len(marked) == 1 and f'href="{current}"' in marked[0], marked


def test_no_page_carries_its_own_header_or_footer() -> None:
    # A change to the menu or the footer is made once, in static/partials.
    for page in STATIC_DIR.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert "{{header}}" in text and "{{footer}}" in text, page.name
        assert "<header" not in text and "<footer" not in text, page.name


async def test_the_typeface_is_served_from_here(client: httpx.AsyncClient) -> None:
    csp = (await client.get("/")).headers["content-security-policy"]
    assert "font-src 'self'" in csp
    css = (STATIC_DIR / "site.css").read_text()
    assert "@import" not in css and "fonts.googleapis" not in css and "fonts.gstatic" not in css
    for name in (
        "familjen-grotesk-latin-wght-normal",
        "familjen-grotesk-latin-ext-wght-normal",
        "space-mono-latin-400-normal",
        "space-mono-latin-700-normal",
    ):
        assert f'url("fonts/{name}.woff2")' in css, name
        font = await client.get(f"/static/{asset_tag()}/fonts/{name}.woff2")
        assert font.status_code == 200 and font.headers["content-type"] == "font/woff2", name
    # The licences ship with them: both are under the SIL Open Font License.
    for licence in ("OFL-FamiljenGrotesk.txt", "OFL-SpaceMono.txt"):
        assert "SIL Open Font License, Version 1.1" in (STATIC_DIR / "fonts" / licence).read_text(), licence


def test_icons_are_drawn_not_typed() -> None:
    # A typed symbol looks different on every phone, and Android may draw ⚠ as a colour emoji.
    for path in [*STATIC_DIR.glob("*.html"), *STATIC_DIR.glob("*.css"), *(STATIC_DIR / "partials").glob("*.html")]:
        text = path.read_text(encoding="utf-8")
        assert 'content: "✓"' not in text and "⚠" not in text, path.name
    css = (STATIC_DIR / "site.css").read_text()
    for band, icon in (("reliable", "check"), ("concerns", "bang"), ("careful", "warn"), ("junk_or_scam", "cross")):
        assert f"--sym: var(--i-{icon})" in css.split(f".{band} .symbol", 1)[1].split("}", 1)[0], band
    assert "::-webkit-details-marker { display: none; }" in css  # fold-outs get a chevron, not the browser's triangle


async def test_the_install_page_offers_check_on_a_phone(client: httpx.AsyncClient) -> None:
    page = (await client.get("/extension")).text
    assert 'id="phone"' in page and 'href="/check"' in page
    assert 'src="data:image/svg+xml;base64,' in page  # the QR code, an image the policy allows
    host = settings.public_base_url.split("://")[-1]
    assert f'Check a link on your phone: open <a href="/check">{host}/check</a>' in " ".join(page.split())
    # On a phone Unfret is /check in the browser, not an app to install from it.
    assert "Nothing to install." in page and "as an app" not in page and "Add to Home" not in page
    assert 'href="/android"' not in page  # /android stays unlisted for now


# ── Plain words for shoppers: a pass, a backup code, My checks ───────────────────────────────────────────────

SHOPPER_PAGES = ("index.html", "check.html", "extension.html")


@pytest.mark.parametrize("name", SHOPPER_PAGES)
def test_shopper_pages_speak_of_a_pass_not_an_api_key(name: str) -> None:
    text = " ".join((STATIC_DIR / name).read_text(encoding="utf-8").split())
    # The home page's section for developers and agents is meant to talk about x402, USDC and SOL, and one quiet line
    # under the prices says crypto works too.
    text = re.sub(r'<section[^>]*aria-labelledby="dev-heading".*?</section>', "", text)
    text = re.sub(r"<p[^>]*>[^<]*Paying with crypto\?.*?</p>", "", text)
    assert "API key" not in text and "ufk_" not in text and "ufr_" not in text and "credits" not in text, name
    if name != "checkout.html":  # its crypto tab names the coins it takes
        assert "Solana" not in text and "SOL" not in text, name


def test_the_menu_is_for_shoppers_and_the_developer_pass_is_in_the_footer() -> None:
    header = (STATIC_DIR / "partials" / "header.html").read_text()
    footer = (STATIC_DIR / "partials" / "footer.html").read_text()
    assert 'href="/support">Support Unfret</a>' in header and "/checkout" not in header and "/my-checks" not in header
    assert 'href="/my-checks">Developer pass</a>' in footer
    assert "/connect" not in header and "/connect" not in footer and "Sign in" not in header


# ── Developers and AI agents: easy to find, in the site's own look ─────────────────────────────────────────────


async def test_developers_are_one_click_away_from_every_page(client: httpx.AsyncClient) -> None:
    header = (STATIC_DIR / "partials" / "header.html").read_text()
    footer = (STATIC_DIR / "partials" / "footer.html").read_text()
    assert 'href="/developers">Developers</a>' in header
    assert 'href="/developers">Developers</a>' in footer
    assert 'href="/llms.txt"' not in footer  # humans get a page, machines get llms.txt from it
    home = (await client.get("/")).text
    assert 'href="/developers">Developers</a>' in home.split('<footer class="site-footer">', 1)[1]
    assert "/developers" in app.openapi()["info"]["description"]  # /docs points there too


def test_the_home_page_leads_with_the_demo_then_what_it_wont_do() -> None:
    page = (STATIC_DIR / "index.html").read_text()
    names = ('class="say"', 'class="browser"', 'class="act"', 'class="rcpt"', 'id="wont"', 'id="addons"', 'id="pay"')
    order = [page.index(name) for name in names]
    assert order == sorted(order)  # the headline, the shop and the install links, the receipt, then the sections
    assert "<h1><b>Hang on.</b> Let's look at that first.</h1>" in page


@pytest.mark.parametrize("path", ["/check", "/"])
async def test_pages_cannot_be_steered_by_the_window_that_opened_them(client: httpx.AsyncClient, path: str) -> None:
    # Another site that opens one of our pages must not keep a handle on it (navigating it on to a page that hands a
    # pass to the extension, say); popups our pages open themselves (wallets) keep theirs.
    response = await client.get(path)

    assert response.headers["cross-origin-opener-policy"] == "same-origin-allow-popups"


@pytest.mark.parametrize("path", ["/v1/showcase", "/v1/showcase/1", "/showcase/1", "/showcase/1/screenshot"])
async def test_the_showcase_is_retired(client: httpx.AsyncClient, path: str) -> None:
    assert (await client.get(path)).status_code == 404


async def test_no_page_mentions_the_retired_showcase(client: httpx.AsyncClient) -> None:
    for path in ("/", "/check", "/privacy"):
        text = (await client.get(path)).text.lower()
        assert "spotted recently" not in text and "showcase" not in text, path


async def test_privacy_statement_covers_storage_logs_bases_and_rights(client: httpx.AsyncClient) -> None:
    text = " ".join((await client.get("/privacy")).text.split())
    assert "sets <strong>no cookies</strong>" in text
    # unfret-developer-sign-in (unfret-account before), unfret-new-key, unfret-invite-claims, unfret-free-pass,
    # unfret-developer-pass
    for key in ("Your sign-in", "A new pass", "Claim tokens", "A note", "A date", "A contributor key", "Your add-ons"):
        assert f"<strong>{key}</strong>" in text
    assert "no request log" in text and "proxy log" not in text  # kamal-proxy runs with Docker's `none` log driver
    assert "salted one-way hash, in memory only" in text
    assert "Why we may use it (legal basis)" in text and "Because the law requires it" in text
    assert "Autoriteit Persoonsgegevens" in text and "mailto:hello@unfret.net" in text
    assert "Polar Software Inc., United States" in text
    assert "no CDN or proxy in front" in text and "Cloudflare" not in text  # unfret.net is DNS only
    main = text.split("<main>", 1)[1].split("</main>", 1)[0]
    assert "kroshtan.com" not in main  # one contact address: hello@unfret.net (the footer links the maker)


def test_the_privacy_statement_names_every_key_the_site_keeps_in_the_browser() -> None:
    keys = set()
    for script in STATIC_DIR.glob("*.js"):
        keys |= set(re.findall(r'"(unfret-[a-z-]+)"', script.read_text()))
    # Message types between the page and the extension, not storage.
    messages = {"unfret-key", "unfret-key-received", "unfret-session-status"}
    messages |= {"unfret-free-ask", "unfret-free-answer"}
    # The engine's own pages; the B2B service's pages (checkout, developer pass) keep their own keys there.
    assert keys - messages <= {
        "unfret-account",
        "unfret-developer-sign-in",
        "unfret-new-key",
        "unfret-invite-claims",
        "unfret-session",
        "unfret-free-pass",
        "unfret-developer-pass",
        "unfret-contributor-key",
        "unfret-addons",
    }


# ── What a tester found on 0.12.0: honest promises, the phone's main button, who handles a card ────────────────


async def test_the_home_page_says_which_shops_need_the_extension_or_app(client: httpx.AsyncClient) -> None:
    page = (await client.get("/")).text
    web = " ".join(page.split('<p class="web">', 1)[1].split("</p>", 1)[0].split())
    assert web == (
        'Only have a link and no time to install? <a href="/check">Check it on the web</a>. Some shops turn that'
        " away; the extension and app still read them."
    )


def _run_install_button(tmp_path: Path, calls: list[str]) -> list[Any]:
    module = tmp_path / "install-button.mjs"
    module.write_text((STATIC_DIR / "install-button.js").read_text())
    script = (
        f"import * as m from {json.dumps(module.as_uri())}; process.stdout.write(JSON.stringify([{','.join(calls)}]));"
    )
    run = subprocess.run(
        ["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True, timeout=30
    )
    results: list[Any] = json.loads(run.stdout)
    return results


def _button_plans(tmp_path: Path, agents: list[str]) -> list[dict[str, object]]:
    calls = [f"m.buttonPlan(m.browserChoice({json.dumps(agent)}, undefined, 0))" for agent in agents]
    plans: list[dict[str, object]] = _run_install_button(tmp_path, calls)
    return plans


ANDROID_CHROME = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Mobile Safari/537.36"
ANDROID_FIREFOX = "Mozilla/5.0 (Android 14; Mobile; rv:140.0) Gecko/140.0 Firefox/140.0"
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1"
    " Mobile/15E148 Safari/604.1"
)
IPHONE_CHROME = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0"
    " Mobile/15E148 Safari/604.1"
)
MAC_SAFARI = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1"
    " Safari/605.1.15"
)
DESKTOP_CHROME = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
DESKTOP_FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
DESKTOP_EDGE = DESKTOP_CHROME + " Edg/130.0"


@pytest.mark.usefixtures("node")
def test_android_gets_google_play_and_iphones_the_link_checker(tmp_path: Path) -> None:
    android, firefox_android, iphone, iphone_chrome = _button_plans(
        tmp_path, [ANDROID_CHROME, ANDROID_FIREFOX, IPHONE, IPHONE_CHROME]
    )

    # Android: the app on Google Play is the main button, the APK the second; checking a link is the fallback.
    play = {"store": "play", "mainText": "Get it on Google Play", "second": "apk",
            "secondText": "Download the app (APK)", "also": "android", "fallback": "No app? Paste a link"}  # fmt: skip
    assert android == play
    assert firefox_android == {**play, "also": "android-firefox"}
    # iPhone and iPad: no app and no add-on, so no buttons: the paste-a-link field is the way.
    assert iphone == iphone_chrome == {"store": None, "mainText": "", "second": None, "secondText": "",
                                       "also": "computer", "fallback": "Paste a link to check it"}  # fmt: skip
    script = (STATIC_DIR / "install-button.js").read_text()
    assert '"/android#download"' in script and "Firefox add-on" in script
    assert "donat" not in script.lower()  # nothing about money next to the Play button


@pytest.mark.usefixtures("node")
def test_the_device_comes_from_client_hints_first_then_the_user_agent(tmp_path: Path) -> None:
    calls = [
        # Chrome on Android asking for desktop pages: a desktop User-Agent, but Client Hints still say Android.
        f"m.browserChoice({json.dumps(DESKTOP_CHROME)}, {{platform: 'Android', mobile: false}}, 5)",
        # An iPad asks for desktop pages as a Mac, with touch; a Mac has none.
        f"m.browserChoice({json.dumps(MAC_SAFARI)}, undefined, 5)",
        f"m.browserChoice({json.dumps(MAC_SAFARI)}, undefined, 0)",
        f"m.browserChoice({json.dumps(DESKTOP_CHROME)}, {{platform: 'Linux', mobile: true}}, 5)",
        f"m.browserChoice({json.dumps(DESKTOP_CHROME)}, {{platform: 'Windows', mobile: false}}, 0)",
        f"m.browserChoice({json.dumps(DESKTOP_EDGE)}, {{platform: 'Windows', mobile: false}}, 0)",
        f"m.browserChoice({json.dumps(DESKTOP_FIREFOX)}, undefined, 0)",
    ]
    assert _run_install_button(tmp_path, calls) == [
        "android", "ios", "chrome", "phone", "chrome", "edge", "firefox"
    ]  # fmt: skip
    script = (STATIC_DIR / "install-button.js").read_text()
    # Only what the browser already has: no high-entropy hints asked for, nothing fetched or sent.
    assert "getHighEntropyValues" not in script and "fetch(" not in script and "sendBeacon" not in script


@pytest.mark.usefixtures("node")
def test_a_computer_gets_its_browsers_store_and_the_app(tmp_path: Path) -> None:
    desktop, desktop_firefox, edge = _button_plans(tmp_path, [DESKTOP_CHROME, DESKTOP_FIREFOX, DESKTOP_EDGE])

    assert desktop == {"store": "chrome", "mainText": "Add to Chrome", "second": "play",
                       "secondText": "Get the Android app", "also": "firefox",
                       "fallback": "No extension? Paste a link"}  # fmt: skip
    assert desktop_firefox["store"] == "firefox" and desktop_firefox["also"] == "chrome"
    assert desktop_firefox["mainText"] == "Add to Firefox"
    # Edge installs from the Chrome Web Store (Unfret has no Edge Add-ons listing).
    assert edge["store"] == "chrome" and edge["mainText"] == "Add to Edge"
    script = (STATIC_DIR / "install-button.js").read_text()
    # The extension and the app first on every width: no narrow-window rule puts the link checker first any more.
    assert "max-width" not in script and "linkFirst" not in script


@pytest.mark.usefixtures("node")
def test_the_result_card_puts_the_same_product_first_and_says_what_was_checked(tmp_path: Path) -> None:
    for name in ("check-render.js", "check-core.js"):
        (tmp_path / name).write_text((STATIC_DIR / name).read_text())
    render = (tmp_path / "check-render.js").as_uri()
    origin = "https://unfret.net"
    same = {
        "title": "Looks like the same product, sold elsewhere for $12.99",
        "detail": "The main photo is the same photo as on cheap.shop.",
        "where": "cheap.shop",
        "image": f"{origin}/v1/images/1/thumbnail.jpg",
        "own_image": "https://cheap.shop/photo.jpg",  # never loaded from anywhere but this server
    }
    verdict = {
        "band": "careful",
        "reasons": [
            {"type": "photo_reused", "title": "Same photo on other shops", "detail": "…", "severity": "medium",
             "thumbnails": [f"{origin}/v1/images/1/thumbnail.jpg"], "source": "Unfret's image index"},
        ],
        "positives": [],
        "same_product": same,
        "next_step": {"type": "compare_elsewhere", "text": "Compare."},
        "checklist": [{"key": "who", "label": "Who's behind the shop", "status": "concern", "note": "New"},
                      {"key": "reviews", "label": "Reviews", "status": "not_checked", "note": "No reviews."}],
        "checks_run": 9,
        "incomplete": {"steps": ["content"], "text": "Part of this check didn't finish."},
    }  # fmt: skip
    clean = {"band": "reliable", "reasons": [], "positives": [{"title": "Established shop"}], "checks_run": 14}
    script = (
        f"import {{ cardOf }} from {json.dumps(render)};"
        f"const origin = {json.dumps(origin)};"
        "process.stdout.write(JSON.stringify(["
        f"cardOf({{ verdict: {json.dumps(verdict)} }}, 'careful', origin),"
        f"cardOf({{ verdict: {json.dumps(clean)} }}, 'reliable', origin),"
        "cardOf({ score: 30, verdict: { band: 'careful', reasons: [] } }, 'careful', origin)]));"
    )
    card, clean_card, older = json.loads(
        subprocess.run(
            ["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True
        ).stdout
    )
    assert card["sameProduct"] == {
        "title": same["title"], "detail": same["detail"], "where": "cheap.shop", "image": same["image"],
    }  # fmt: skip
    assert card["reasons"][0]["thumbs"] == [] and card["reasons"][0]["source"] == "Unfret's image index"
    assert card["nextStep"] == "Compare." and card["checks"] == 9
    assert card["incomplete"] == "Part of this check didn't finish." and clean_card["incomplete"] is None
    assert [i["status"] for i in card["checklist"]] == ["concern", "not_checked"]
    assert clean_card["clean"] == "Nothing worrying in 14 checks." and clean_card["positivesFirst"]
    # A result from before the card: its reasons as ever, and no checklist, step or same product.
    assert older["reasons"][0]["title"] == "Several small things together"
    assert (older["checklist"], older["nextStep"], older["sameProduct"], older["clean"], older["incomplete"]) == (
        [], None, None, None, None,
    )  # fmt: skip


@pytest.mark.usefixtures("node")
def test_the_checklist_heading_adds_up_and_the_charge_line_is_a_sentence(tmp_path: Path) -> None:
    for name in ("check-render.js", "check-core.js"):
        (tmp_path / name).write_text((STATIC_DIR / name).read_text())
    render = (tmp_path / "check-render.js").as_uri()
    items = [
        {
            "key": "who",
            "label": "Who's behind the shop",
            "status": "concern",
            "note": "Brand-new web shop",
            "checks": 4,
        },
        {"key": "reviews", "label": "Reviews", "status": "checked", "note": "", "checks": 1},
        {"key": "prices", "label": "Prices", "status": "not_checked", "note": "No prices.", "checks": 0},
    ]
    verdict = {"band": "careful", "reasons": [], "checklist": items, "checks_run": 5}
    older = {"band": "careful", "reasons": [], "checklist": [{**i, "checks": None} for i in items], "checks_run": 5}
    charges = [
        {"tier": "deep", "score": 40, "charged": True, "free_check": True,
         "charge_note": "This check used one of your free checks; 4 are left."},
        {"tier": "deep", "score": 40, "charged": False, "free_check": True},  # a shopper's: nothing to say
        {"tier": "quick", "score": 40, "charged": False},
        {"tier": "deep", "score": -1, "charged": False,
         "charge_note": "This page couldn't be assessed, so no check was used."},
    ]  # fmt: skip
    script = (
        f"import {{ cardOf, chargeNoteOf }} from {json.dumps(render)};"
        "process.stdout.write(JSON.stringify(["
        f"cardOf({{ verdict: {json.dumps(verdict)} }}, 'careful', 'https://unfret.net'),"
        f"cardOf({{ verdict: {json.dumps(older)} }}, 'careful', 'https://unfret.net'),"
        f"{json.dumps(charges)}.map(chargeNoteOf)]));"
    )
    card, older_card, notes = json.loads(
        subprocess.run(
            ["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True
        ).stdout
    )
    assert card["checklistHeading"] == {"title": "What we checked: 5 checks in 2 areas", "count": ""}
    assert sum(i["checks"] for i in card["checklist"]) == card["checks"]
    assert [i["checks"] for i in card["checklist"]] == [4, 1, 0]
    # An older result without per-area counts keeps the old heading.
    assert older_card["checklistHeading"] == {"title": "What we checked", "count": " · 5 checks"}
    assert notes == [
        "This check used one of your free checks; 4 are left.",  # the server's, with the count
        None,  # never "Deep checks are free." under a shopper's result, nor a guess from the other fields
        "Quick checks are free.",
        "This page couldn't be assessed, so no check was used.",
    ]


async def test_the_support_page_says_what_a_donation_keeps_free_in_the_visitors_currency(
    client: httpx.AsyncClient,
) -> None:
    euro = " ".join((await client.get("/support")).text.split())
    assert "€5 keeps about 150 checks free." in euro and "Every donated euro goes into free checks" in euro
    us = {"x-edge-peer": "172.64.0.1", "cf-ipcountry": "US"}
    dollar = " ".join((await client.get("/support", headers=us)).text.split())
    assert "$5 keeps about 150 checks free." in dollar and "Every donated dollar goes into free checks" in dollar
    for page in (euro, dollar):
        assert "{{" not in page and "budget" not in page.lower()  # never the daily budget in money


async def test_the_support_page_counts_the_pool_from_the_settings(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    for cost, target, day in (("0.05", "1,800", "180"), ("0.03", "3,000", "300"), ("0.07", "1,285", "128")):
        monkeypatch.setattr(settings, "public_cost_per_check_eur", Decimal(cost))
        page = " ".join((await client.get("/support")).text.split())
        assert f"until it holds about {target} checks." in page, cost
        assert f"A day can use about {day} checks," in page, cost


@pytest.mark.usefixtures("node")
def test_the_landing_browser_link_goes_to_the_visitors_own_store(tmp_path: Path) -> None:
    agents = [DESKTOP_CHROME, DESKTOP_EDGE, DESKTOP_FIREFOX, ANDROID_FIREFOX, ANDROID_CHROME, IPHONE, MAC_SAFARI]
    calls = [f"m.browserLink(m.browserChoice({json.dumps(agent)}, undefined, 0))" for agent in agents]
    assert _run_install_button(tmp_path, calls) == [
        "chrome", "chrome", "firefox", "firefox", "extension", "extension", "chrome"
    ]  # fmt: skip
