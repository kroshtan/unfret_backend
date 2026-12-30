"""
The site's pages: home, sign-in, checkout, the link checker, accuracy, and the pages about Unfret.

``/`` introduces Unfret (``/nl`` is its one Dutch counterpart), ``/welcome`` greets a new extension install,
``/connect`` signs in and hands the session to the extension, then ``/checkout`` (which hands a new API key to the
extension). ``/about``,
``/why``, ``/money``, ``/press``, ``/terms``, ``/privacy`` and ``/objection`` (for shop owners) are in the footer.
``/check`` checks a link from any browser, phones first. It is a web page, not an installable app: on a phone,
Unfret's website is ``/check`` in the browser. ``/pass`` is where a pass's QR code points: the Android app opens it
when installed, and the page forwards to ``/check`` otherwise. ``/about``, ``/objection``, ``/privacy`` and ``/terms``
have a variant for the Google Play app (``?app=play``): no menu, and no link to buying (:func:`play_variant`).

Static HTML and vanilla JS from ``unfret/static``, no framework and no third-party requests; a strict Content Security
Policy lets them load only their own scripts and talk only to this API.
"""

import contextlib
import html
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from unfret import __version__, accuracy, edge, levels, shopper, spend
from unfret.config import settings

# The production site's host: its robots file welcomes crawlers; every other deployment (dev) asks them to stay out.
PRODUCTION_HOST = "unfret.net"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# Pages may load only their own scripts, styles and font, images from here (the QR code) or inline data (wallet
# icons, the icons in the stylesheet), and call only this API. No framing (clickjacking a sign-in), no forms posting
# elsewhere.
PAGE_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
    # A site that opens one of these pages gets no handle on it (it can't navigate it on, say from /check#pass=… to
    # /checkout?send=pass); popups the page opens itself (a wallet's) keep theirs.
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
}

# Every page names its scripts, styles and images under a folder for the running build (/static/v-<commit>/…), which
# the static server ignores when it finds the file. A deploy changes every address, so no cache
# can hand a new page an old stylesheet, and the scripts' relative imports stay within the same build.
_ASSET_TAG_RE = re.compile(r"[^0-9A-Za-z.]")


def asset_tag() -> str:
    """
    The folder name for this build's static files.

    :return: ``v-`` and the first 12 characters of the commit (the version outside a built image).
    """
    return "v-" + _ASSET_TAG_RE.sub("", settings.git_sha.strip() or __version__)[:12]


def versioned(page: str) -> str:
    """
    Point a page's ``/static/`` addresses at this build's folder.

    :param page: The page's HTML.
    :return: The HTML with ``"/static/`` turned into ``"/static/v-<build>/``.
    """
    return page.replace('"/static/', f'"/static/{asset_tag()}/')


PARTIALS_DIR = STATIC_DIR / "partials"
_NAV_LINK_RE = r'(<a\b[^>]*\bhref="{}")'


def _indented(block: str, indent: str) -> str:
    return block.rstrip("\n").replace("\n", "\n" + indent)


_CTA_RE = re.compile(r'<a class="cta" href="[^"]*">[^<]*</a>')


def template(
    name: str,
    current: str | None = None,
    cta: tuple[str, str] | None = None,
    footer: str = "footer.html",
    header: str = "header.html",
) -> str:
    """
    A page's HTML with the shared header and footer in place of ``{{header}}`` and ``{{footer}}``.

    The header and footer come from ``static/partials``, with the page's own menu link marked as the current page.
    Every page has the same header and footer, so a change to the menu is made once. The result still carries the
    page's other placeholders and its ``/static/`` addresses unversioned (see :func:`versioned`).

    :param name: The page's file in the static directory.
    :param current: The page's own path (``/checkout``), marked ``aria-current="page"`` in the menu.
    :param cta: The menu's button as ``(href, text)``, for a page where "Get Unfret" makes no sense (``/welcome``).
    :param footer: The footer's file in ``static/partials`` (``footer-nl.html`` for ``/nl``: the same links, in Dutch).
    :param header: The header's file in ``static/partials`` (``header-play.html`` for the Play app's variant).
    :return: The HTML.
    """
    page = (STATIC_DIR / name).read_text(encoding="utf-8")
    header = (PARTIALS_DIR / header).read_text(encoding="utf-8")
    if current and "<nav" in header:
        logo, nav = header.split("<nav", 1)
        nav = re.sub(_NAV_LINK_RE.format(re.escape(current)), r'\1 aria-current="page"', nav, count=1)
        header = f"{logo}<nav{nav}"
    if cta:
        href, text = cta
        header = _CTA_RE.sub(f'<a class="cta" href="{html.escape(href)}">{html.escape(text)}</a>', header, count=1)
    bottom = (PARTIALS_DIR / footer).read_text(encoding="utf-8")
    return page.replace("{{header}}", _indented(header, "  ")).replace("{{footer}}", _indented(bottom, "  "))


def _data_block(value: Any) -> str:
    # JSON inside <script type="application/json">: nothing in it can close the element or start markup.
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")


def fill_page(name: str, fields: dict[str, Any], data: Any, markup: dict[str, str] | None = None) -> str:
    """
    A result page from its template, in one pass (so text from a page can't bring in a placeholder of its own).

    :param name: The template's file name in the static directory.
    :param fields: Text for ``{{name}}`` placeholders, HTML-escaped.
    :param data: The result, for the ``{{data}}`` block (JSON, made safe inside a script element).
    :param markup: Trusted HTML for other placeholders.
    :return: The page.
    """
    values = {key: html.escape(str(value)) for key, value in fields.items()} | (markup or {})
    values["data"] = _data_block(data)
    page = versioned(template(name))
    return _PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), m.group(0)), page)


router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
def home(app: str | None = None) -> HTMLResponse:
    """
    The home page: Unfret for shoppers (also the homepage of the store listing).

    The hero is the demo: the test shop with Unfret's marks, and its receipt beside it; then its promises, the
    add-ons and paying it forward. Its menu leads within the page (``header-landing.html``). The risk levels are named
    in the result card's words (the copy catalogue), and the page names ``/nl`` as its Dutch counterpart. The Play app
    links to ``/?app=play``: no menu, no install links, no link checker and no mention of donating (Google Play's
    payments policy), its links kept to the pages that have a Play variant (:func:`play_variant`).

    :param app: ``play`` for the Play app's variant.

    :return: The page.
    """
    play = app == PLAY_APP
    if play:
        page = template("index.html", header="header-play.html", footer="footer-play.html")
    else:
        page = with_store_links(template("index.html", header="header-landing.html"))
    page = with_level_labels(page.replace("{{hreflang}}", "" if play else hreflang_links()))
    if play:
        return HTMLResponse(versioned(play_variant(page, "/")), headers=PLAY_HEADERS)
    return HTMLResponse(versioned(web_variant(page)), headers=PAGE_HEADERS)


def with_level_labels(page: str) -> str:
    """
    Fill in the risk levels' words (``{{level_0}}`` … ``{{level_4}}``), as the result card says them.

    :param page: A page's HTML.
    :return: The HTML with the levels' words.
    """
    for level, key in levels.KEYS.items():
        page = page.replace(f"{{{{level_{level}}}}}", html.escape(level_label(key)))
    return page


def level_label(key: str) -> str:
    """
    A risk level's words, as the result card says them.

    :param key: The level's key (``wont_arrive`` … ``none``).
    :return: The words.
    """
    return str(shopper.catalogue()["levels"]["labels"][key])


def hreflang_links() -> str:
    """
    The home page and the Dutch landing page name each other as the same page in another language.

    :return: ``<link rel="alternate">`` elements for English (also the default) and Dutch, with absolute addresses.
    """
    base = html.escape(settings.public_base_url.rstrip("/"))
    return "\n  ".join(
        f'<link rel="alternate" hreflang="{lang}" href="{base}{path}">'
        for lang, path in (("en", "/"), ("nl", "/nl"), ("x-default", "/"))
    )


@router.get("/nl", response_class=HTMLResponse)
def dutch() -> HTMLResponse:
    """
    The one Dutch page: the home page in Dutch, with the same test shop and receipt.

    The receipts stay in English, as Unfret prints them. Everything else is on the English pages it links to; the
    menu leads within the page (``partials/header-landing-nl.html``) and the footer is the shared one's Dutch copy
    (``partials/footer-nl.html``: the same links, marked as English pages).

    :return: The page.
    """
    page = with_store_links(template("nl.html", footer="footer-nl.html", header="header-landing-nl.html"))
    page = with_level_labels(page.replace("{{hreflang}}", hreflang_links()))
    return HTMLResponse(versioned(web_variant(page)), headers=PAGE_HEADERS)


def with_store_links(template: str) -> str:
    """
    Fill in the store listings: the extension's (Chrome Web Store, Firefox Add-ons) and the app's (Google Play).

    :param template: A page's HTML with ``{{store_url}}``, ``{{firefox_url}}`` and ``{{play_url}}``.
    :return: The HTML with all three filled in.
    """
    return (
        template.replace("{{store_url}}", html.escape(settings.chrome_store_url))
        .replace("{{firefox_url}}", html.escape(settings.firefox_store_url))
        .replace("{{play_url}}", html.escape(settings.play_store_url))
    )


def _page(name: str, current: str | None = None, cta: tuple[str, str] | None = None) -> HTMLResponse:
    page = with_store_links(template(name, current, cta))
    return HTMLResponse(versioned(page), headers=PAGE_HEADERS)


# The Google Play build of the Android app opens only these pages, as ``<page>?app=play``: Google Play's payments
# policy allows no link from the app to buying elsewhere. The variant has no menu and no footer links, and every link
# in the text becomes plain text except mail addresses, links among these pages (which keep ``?app=play``) and the
# outside sites in PLAY_LINK_HOSTS. The text itself is the same. It is noindex, with the normal page as canonical.
PLAY_PAGES = ("/about", "/objection", "/privacy", "/terms")
PLAY_APP = "play"
PLAY_LINK_HOSTS = frozenset({"www.autoriteitpersoonsgegevens.nl"})
PLAY_HEADERS = {**PAGE_HEADERS, "X-Robots-Tag": "noindex"}
_ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.DOTALL)
# Text the Play app's variant leaves out (donations: Google Play's payments policy) or shows instead, marked in the
# page as <!-- play:off -->…<!-- /play:off --> and <!-- play:on … -->.
_PLAY_OFF_RE = re.compile(r"<!-- play:off -->.*?<!-- /play:off -->\n?", re.DOTALL)
_PLAY_ON_RE = re.compile(r"<!-- play:on (.*?) -->\n?", re.DOTALL)
_PLAY_MARK_RE = re.compile(r"<!-- /?play:off -->\n?")


def web_variant(page: str) -> str:
    """
    A page for the web: the Play app's alternative text (``<!-- play:on … -->``) and the markers removed.

    :param page: The page's HTML.
    :return: The HTML.
    """
    return _PLAY_MARK_RE.sub("", _PLAY_ON_RE.sub("", page))


def play_text(page: str) -> str:
    """
    A page's text for the Play app: what is marked ``play:off`` left out, what is marked ``play:on`` shown.

    :param page: The page's HTML.
    :return: The HTML.
    """
    return _PLAY_ON_RE.sub(lambda m: m.group(1) + "\n", _PLAY_OFF_RE.sub("", page))


_HREF_RE = re.compile(r'\bhref="([^"]*)"')


def _play_link(match: re.Match[str]) -> str:
    attributes, text = match.group(1), match.group(2)
    href = _HREF_RE.search(attributes)
    url = urlsplit(html.unescape(href.group(1))) if href else None
    if url is None or url.scheme == "mailto":
        return match.group(0)
    if not url.scheme and not url.netloc and (url.path in PLAY_PAGES or url.path == "/"):
        fragment = f"#{url.fragment}" if url.fragment else ""
        target = html.escape(f"{url.path}?app={PLAY_APP}{fragment}")
        return "<a" + _HREF_RE.sub(lambda _: f'href="{target}"', attributes, count=1) + f">{text}</a>"
    if url.scheme == "https" and url.netloc in PLAY_LINK_HOSTS:
        return match.group(0)
    return text


def play_variant(page: str, path: str) -> str:
    """
    The Play app's variant of a page: links to anything but the policy pages turned into plain text, noindex.

    :param page: The page's HTML, built with the ``header-play.html`` and ``footer-play.html`` partials.
    :param path: The page's own path (``/privacy``), for the canonical link.
    :return: The HTML.
    """
    canonical = html.escape(settings.public_base_url.rstrip("/") + path)
    head = f'  <meta name="robots" content="noindex">\n  <link rel="canonical" href="{canonical}">\n</head>'
    return _ANCHOR_RE.sub(_play_link, play_text(page).replace("</head>", head, 1))


def _policy_page(
    name: str, path: str, app: str | None, fill: Callable[[str], str] = lambda page: page
) -> HTMLResponse:
    if app == PLAY_APP:
        page = template(name, header="header-play.html", footer="footer-play.html")
        return HTMLResponse(versioned(play_variant(fill(page), path)), headers=PLAY_HEADERS)
    return HTMLResponse(versioned(web_variant(with_store_links(fill(template(name, path))))), headers=PAGE_HEADERS)


@router.get("/accuracy", response_class=HTMLResponse)
def accuracy_page() -> HTMLResponse:
    """
    How often the verdicts are right: the method, the numbers per verdict, the limits and the scorer's history.

    The numbers come from ``static/accuracy.json`` (the open model) and ``static/accuracy-history.json`` (every
    published scorer version, of the open model and of the private model unfret.net runs), both from
    ``make accuracy`` (aggregates of a corpus replay, no corpus records), filled into the page here so it needs no
    script (:mod:`unfret.accuracy`).

    :return: The page.
    """
    page = accuracy.render(template("accuracy.html", "/accuracy"))
    return HTMLResponse(versioned(page), headers=PAGE_HEADERS)


@router.get("/privacy", response_class=HTMLResponse)
def privacy(app: str | None = None) -> HTMLResponse:
    """
    The privacy statement the extension's consent screen links to.

    :param app: ``play`` for the Google Play app's variant (:func:`play_variant`).
    :return: The page.
    """
    return _policy_page("privacy.html", "/privacy", app)


@router.get("/about", response_class=HTMLResponse)
def about(app: str | None = None) -> HTMLResponse:
    """
    About Unfret: what it does, who makes it, open source, and how it makes money in short.

    :param app: ``play`` for the Google Play app's variant (:func:`play_variant`).
    :return: The page.
    """
    return _policy_page("about.html", "/about", app)


@router.get("/why", response_class=HTMLResponse)
def why() -> HTMLResponse:
    """
    Why Unfret: questions to ask any checker, and Unfret next to free scam checkers and AI assistants.

    Compares with kinds of tools, never a named one (Fakespot, closed in 2025, only as the closed service it is). The
    free tier's numbers come from the settings, like the home page's.

    :return: The page.
    """
    page = with_store_links(template("why.html", "/why"))
    for name, value in {
        "quick_per_minute": settings.quick_checks_per_minute,
    }.items():
        page = page.replace("{{" + name + "}}", str(value))
    return HTMLResponse(versioned(page), headers=PAGE_HEADERS)


@router.get("/money", response_class=HTMLResponse)
def money() -> HTMLResponse:
    """
    How Unfret makes money: paid checks, and nothing else.

    :return: The page.
    """
    return _page("money.html", "/money")


DONATE_CLICKS = "donate_clicks"


# What a small donation keeps free, in the visitor's currency: dollars for the US (Cloudflare's country, only behind
# Cloudflare), else euros. unfret.net is DNS only now, so it shows euros to everyone.
DONATION_EXAMPLE = {"usd": ("$5", "dollar"), "eur": ("€5", "euro")}


@router.get("/support", response_class=HTMLResponse)
def support(request: Request) -> HTMLResponse:
    """
    Support Unfret: what a donation pays for (the free deep checks), and that it buys nothing.

    :param request: The incoming request (Cloudflare's country hint, if any, picks dollars or euros).
    :return: The page.
    """
    if settings.donate_url:
        button = '<p><a class="button primary large" href="/donate">Donate</a></p>'
    else:
        button = '<p class="notice">Donations aren\'t open yet.</p>'
    amount, unit = DONATION_EXAMPLE["usd" if edge.edge_country(request.headers) == "US" else "eur"]
    page = template("support.html", "/support").replace("{{donate}}", button)
    page = page.replace("{{donation_amount}}", amount).replace("{{donation_unit}}", unit)
    target, day = pool_checks()
    page = page.replace("{{pool_target_checks}}", f"{target:,}").replace("{{day_checks}}", f"{day:,}")
    return HTMLResponse(versioned(page), headers=PAGE_HEADERS)


def pool_checks() -> tuple[int, int]:
    """
    The free pool's figures for /support, in checks at the public cost (rounded down, as /live counts them).

    :return: What the maker's top-ups fill the pool to (``free_pool_target_days`` × the daily base), and what a day
        may use while the pool is at or below that (``free_pool_daily_max_multiple`` × the daily base).
    """
    base = int(settings.free_pool_daily_base_eur * spend.MICRO)
    return (
        spend.public_checks(settings.free_pool_target_days * base),
        spend.public_checks(settings.free_pool_daily_max_multiple * base),
    )


@router.get("/donate", response_model=None)
async def donate(request: Request) -> Response:
    """
    Where every "Support Unfret" link goes: a redirect to the current way to donate (``donate_url``).

    Clients link here, never to the payment page itself, so it can change (a new payment link) without a release.
    Counted as a number a month (``usage_counters``), nothing else. Without ``donate_url``: the support page.

    :param request: The incoming request.
    :return: A 302 to the payment page, or one to ``/support`` while donations aren't open.
    """
    if not settings.donate_url:
        return RedirectResponse("/support", status_code=302, headers={"Cache-Control": "no-store"})
    pool = request.app.db_pool
    if pool is not None:
        with contextlib.suppress(Exception):  # a count is never worth a failed redirect
            await pool.execute(
                "INSERT INTO usage_counters (name, period, count) VALUES ($1, to_char(NOW() AT TIME ZONE 'UTC', "
                "'YYYY-MM'), 1) ON CONFLICT (name, period) DO UPDATE SET count = usage_counters.count + 1",
                DONATE_CLICKS,
            )
    return RedirectResponse(settings.donate_url, status_code=302, headers={"Cache-Control": "no-store"})


@router.get("/press", response_class=HTMLResponse)
def press() -> HTMLResponse:
    """
    For the press: a fact sheet, the logo files and screenshots of the test shop.

    :return: The page.
    """
    return _page("press.html", "/press")


# Shown at the top of /terms while UNFRET_TERMS_DRAFT is on: for a new version of the terms that isn't approved yet.
TERMS_DRAFT_NOTE = (
    '<aside class="panel notice draft-note" role="note" aria-label="Draft">\n'
    "      <p><strong>Draft, not in force.</strong> These terms are a draft and don't apply until they are\n"
    "        approved.</p>\n"
    "    </aside>"
)


@router.get("/terms", response_class=HTMLResponse)
def terms(app: str | None = None) -> HTMLResponse:
    """
    The terms of use for the site, the extension, the app and the API; marked as a draft while ``terms_draft`` is on.

    :param app: ``play`` for the Google Play app's variant (:func:`play_variant`).
    :return: The page.
    """

    def fill(page: str) -> str:
        return page.replace("{{draft_note}}", TERMS_DRAFT_NOTE if settings.terms_draft else "")

    return _policy_page("terms.html", "/terms", app, fill)


@router.get("/objection", response_class=HTMLResponse)
def objection(app: str | None = None) -> HTMLResponse:
    """
    For shop owners and sellers: what Unfret keeps about shops, and a form to object, correct or remove.

    The form posts to ``/v1/objections`` (:mod:`unfret.routes.objections`) from its script; the page itself is static.

    :param app: ``play`` for the Google Play app's variant (:func:`play_variant`).
    :return: The page.
    """
    return _policy_page("objection.html", "/objection", app)


# Big shops that turn the server's fetch away (a refusal, a bot check, or a page that only its scripts fill in), so a
# link from them can't be checked on /check: the extension and the Android app read them in the shopper's own browser.
# Each was tried with a product page and its home page from unfret.net's server (2026-11-17). Technical notes, never a
# judgement of the shop. ``hosts`` let /check's script recognise a link before it asks (check.js).
BROWSER_ONLY_SHOPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("AliExpress", ("aliexpress.com", "aliexpress.us")),
    ("Allbirds", ("allbirds.com", "allbirds.eu", "allbirds.co.uk", "allbirds.ca", "allbirds.com.au")),
    ("Best Buy", ("bestbuy.com", "bestbuy.ca")),
    ("bol.com", ("bol.com",)),
    ("Coolblue", ("coolblue.nl", "coolblue.be", "coolblue.de")),
    ("Costco", ("costco.com", "costco.ca", "costco.co.uk")),
    ("De Bijenkorf", ("debijenkorf.nl", "debijenkorf.be")),
    (
        "Decathlon",
        ("decathlon.com", "decathlon.nl", "decathlon.be", "decathlon.fr", "decathlon.de", "decathlon.es"),
    ),
    (
        "eBay",
        ("ebay.com", "ebay.nl", "ebay.de", "ebay.co.uk", "ebay.fr", "ebay.it", "ebay.es", "ebay.be", "ebay.at"),
    ),
    ("Etsy", ("etsy.com",)),
    ("Fnac", ("fnac.com", "fnac.be", "fnac.es", "fnac.pt")),
    ("Gamma", ("gamma.nl", "gamma.be")),
    ("H&M", ("hm.com",)),
    ("Home Depot", ("homedepot.com", "homedepot.ca")),
    ("MediaMarkt", ("mediamarkt.nl", "mediamarkt.de", "mediamarkt.be", "mediamarkt.es", "mediamarkt.at")),
    ("Otto", ("otto.de",)),
    ("Temu", ("temu.com",)),
    ("Wehkamp", ("wehkamp.nl",)),
)


def browser_only_list() -> str:
    """
    The shops of :data:`BROWSER_ONLY_SHOPS` as list items, each with its hosts for the page's script.

    :return: ``<li>`` elements.
    """
    return "\n          ".join(
        f'<li data-hosts="{html.escape(" ".join(hosts))}">{html.escape(name)}</li>'
        for name, hosts in BROWSER_ONLY_SHOPS
    )


@router.get("/check", response_class=HTMLResponse)
def check_page() -> HTMLResponse:
    """
    The link checker: paste or share a product link and check it, signed in with a wallet or an API key.

    The page is static: a shared link (``?url=``, ``?text=``, ``?title=``, or the same after ``#``) is read by its
    script in the browser, never by the server, and the script removes it from the address bar. The examples are
    links to the made-up shops; a click checks one here, and a new tab (or no script) opens the shop.

    :return: The page.
    """
    examples = "\n        ".join(
        f'<li><a href="{html.escape(link)}" data-example="{html.escape(link)}">{html.escape(label)}</a></li>'
        for label, link in settings.check_examples
    )
    page = (
        template("check.html", "/check")
        .replace("{{examples}}", examples)
        .replace("{{browser_only_shops}}", browser_only_list())
    )
    return HTMLResponse(versioned(page), headers=PAGE_HEADERS)


# /pass is a hop, never a page to find or keep: no index, no cache, and no referrer for wherever it leads.
SITEMAP_PATHS = (
    "/",
    "/nl",
    "/check",
    "/extension",
    "/why",
    "/about",
    "/accuracy",
    "/money",
    "/support",
    "/developers",
    "/developers/http",
    "/connect",
    "/press",
    "/objection",
    "/privacy",
    "/terms",
)


@router.get("/sitemap.xml")
def sitemap() -> Response:
    """
    The sitemap: the public pages of :data:`SITEMAP_PATHS`, at this server's public address (dev lists dev's).

    :return: The sitemap (XML).
    """
    base = settings.public_base_url.rstrip("/")
    urls = "".join(f"  <url><loc>{html.escape(base + path)}</loc></url>\n" for path in SITEMAP_PATHS)
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'
    )
    return Response(
        body,
        media_type="application/xml",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"},
    )


@router.get("/robots.txt")
def robots_txt() -> Response:
    """
    The robots file: on production every crawler, search engine and AI agent is welcome; dev asks them all to stay out.

    Production (unfret.net) allows everything, says so in Cloudflare's Content Signals syntax and points at the
    sitemap and at what agents read. Nothing public is disallowed: the private pages (shared results, /checkout,
    /my-checks, /welcome, /android) carry noindex, which a crawler only sees if it may fetch them. Dev mirrors
    production, so it disallows everything to keep a duplicate site out of search results; agents calling its API
    don't read this file.

    :return: The robots file (plain text).
    """
    base = settings.public_base_url.rstrip("/")
    if urlsplit(base).hostname == PRODUCTION_HOST:
        body = (
            "# Unfret checks the seller before you pay. All public pages may be crawled, indexed and used by AI.\n"
            f"# For agents: {base}/llms.txt (how to use Unfret), {base}/.well-known/x402 (pay per check, no account)\n"
            f"# and {base}/openapi.json (the API).\n"
            "\n"
            "User-agent: *\n"
            "Content-Signal: search=yes, ai-input=yes, ai-train=yes\n"
            "Allow: /\n"
            "\n"
            f"Sitemap: {base}/sitemap.xml\n"
        )
    else:
        body = "# A test copy of Unfret: not for search results.\n\nUser-agent: *\nDisallow: /\n"
    return Response(
        body,
        media_type="text/plain",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"},
    )


@router.get("/check-sw.js")
def service_worker() -> Response:
    """
    The link checker's old service worker, replaced by one that removes itself.

    ``/check`` was once an installable web app with a service worker. Browsers keep a worker they installed and look
    for a new version of it at this address, so it stays served: the new version clears any caches and unregisters
    itself, and the phones that had it go back to the plain web page. Nothing registers it any more.

    :return: The script.
    """
    return Response(
        (STATIC_DIR / "check-sw.js").read_bytes(),
        media_type="text/javascript",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"},
    )


@router.get("/favicon.ico")
def favicon() -> Response:
    """
    The site's icon where browsers and feed readers look without being told: Unfret's mark at 16, 32 and 48 px.

    Pages name ``/static/icons/icon.svg``; this is the fallback. No touch icon or manifest: the site is no
    installable app.

    :return: The icon.
    """
    return Response(
        (STATIC_DIR / "icons" / "favicon.ico").read_bytes(),
        media_type="image/x-icon",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=86400"},
    )
