"""Clone shops: template markers, the private index, lookalike addresses and another shop's photos."""

import asyncio
import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from unfret import shop_templates
from unfret.config import settings
from unfret.facts import PageFacts
from unfret.graph.skills import clone_shop
from unfret.graph.skills.clone_shop import CloneShopSkill, domain_lookalike, hotlinked_photos
from unfret.shop_templates import Marker

TEMPLATE_PAGE = """<html><head>
<link rel="stylesheet" href="/_next/static/chunks/0ab1cd2ef3gh.css">
<link rel="icon" href="/media/site_favicons/plumtide.shop_favicon_raw.png">
<script src="https://cdn.example-analytics.net/x.js"></script>
<script src="/wp-content/themes/stocktheme/main.js"></script>
</head><body>
<img src="/media/site_logos/plumtide.shop_logo_raw.png">
<footer><p>Discover curated products and shop the latest arrivals.</p><p>Contact</p>
<p>© 2026 Plumtide. All rights reserved.</p><p>Write to hello@plumtide.shop for help with your order</p></footer>
</body></html>"""


def test_markers_make_a_template_comparable_across_shops() -> None:
    found = shop_templates.markers(TEMPLATE_PAGE, "www.plumtide.shop")
    assert Marker("image_name", "media/site_logos/{d}_logo_raw.png") in found
    assert Marker("image_name", "media/site_favicons/{d}_favicon_raw.png") in found
    assert Marker("asset", "_next/static/chunks/#ab#cd#ef#gh.css") in found
    assert Marker("footer", "discover curated products and shop the latest arrivals.") in found
    texts = {m.text for m in found}
    # Another site's file, a stock theme's file, a menu item, a copyright line and an e-mail line say nothing.
    assert not any("analytics" in t or "stocktheme" in t or t == "contact" for t in texts)
    assert not any("rights reserved" in t or "@" in t for t in texts)
    # Another shop on the same template gives the same markers.
    other = TEMPLATE_PAGE.replace("plumtide", "fernhollow")
    assert shop_templates.markers(other, "fernhollow.com") & found


def test_script_urls_alone_give_markers() -> None:
    found = shop_templates.markers("", "plumtide.shop", ["https://plumtide.shop/_next/static/chunks/9zz8yy.js"])
    assert found == {Marker("asset", "_next/static/chunks/#zz#yy.js")}


def test_match_counts_the_shops() -> None:
    logo = Marker("image_name", "media/site_logos/{d}_logo_raw.png")
    footer = Marker("footer", "discover curated products and shop the latest arrivals.")
    known = {logo.key: 900, footer.key: 400}
    hit = shop_templates.match({logo, footer, Marker("asset", "x.js")}, known)
    assert hit is not None and hit.markers == 2 and hit.shops == 900 and hit.kinds == ("image_name", "footer")
    assert shop_templates.match({Marker("asset", "x.js")}, known) is None


def test_the_index_comes_from_its_private_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    logo = Marker("image_name", "media/site_logos/{d}_logo_raw.png")
    path = tmp_path / shop_templates.INDEX_NAME
    path.write_bytes(gzip.compress(json.dumps({"markers": {logo.key: 974}}).encode()))
    monkeypatch.setattr(settings, "shop_templates_path", str(path))
    shop_templates.index.cache_clear()
    try:
        assert shop_templates.index() == {logo.key: 974}
        # A path that is set but holds nothing usable leaves the check silent rather than failing the page.
        monkeypatch.setattr(settings, "shop_templates_path", str(tmp_path / "missing.json.gz"))
        shop_templates.index.cache_clear()
        assert shop_templates.index() == {}
        # No path: no index (the open repository ships none).
        monkeypatch.setattr(settings, "shop_templates_path", "")
        shop_templates.index.cache_clear()
        assert shop_templates.index() == {}
    finally:
        shop_templates.index.cache_clear()


def _state(html: str, url: str, text: str = "", facts: PageFacts | None = None) -> dict[str, Any]:
    return {
        "url": url,
        "page_content": html,
        "cleaned_content": text,
        "facts": facts or PageFacts(url=url),
        "page_type": "storefront",
    }


def test_skill_tells_a_shared_template(monkeypatch: pytest.MonkeyPatch) -> None:
    logo = Marker("image_name", "media/site_logos/{d}_logo_raw.png")
    monkeypatch.setattr(shop_templates, "index", lambda: {logo.key: 974})
    out = asyncio.run(CloneShopSkill().run(_state(TEMPLATE_PAGE, "https://plumtide.shop/")))  # type: ignore[arg-type]
    finding = next(f for f in out["findings"] if f.type == "shared_template")
    assert (
        finding.evidence
        == "The page is built on the same template as 974 shops on consumer warning lists (the same logo path)."
    )
    assert out["features"]["clone_shop.shared_template"] == 1.0


def test_one_footer_line_alone_needs_many_shops(monkeypatch: pytest.MonkeyPatch) -> None:
    footer = Marker("footer", "discover curated products and shop the latest arrivals.")
    page = "<footer><p>Discover curated products and shop the latest arrivals.</p></footer>"
    state = _state(page, "https://plumtide.shop/")
    monkeypatch.setattr(shop_templates, "index", lambda: {footer.key: 20})
    assert not asyncio.run(CloneShopSkill().run(state))["findings"]  # type: ignore[arg-type]
    monkeypatch.setattr(shop_templates, "index", lambda: {footer.key: clone_shop.FOOTER_ALONE})
    out = asyncio.run(CloneShopSkill().run(state))  # type: ignore[arg-type]
    assert [f.type for f in out["findings"]] == ["shared_template"]


BRAND_TEXT = "Brontavo pan 28 cm. Brontavo lid. The Brontavo range: every Brontavo pan is oven safe. "


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("brontivo.com", "Brontavo"),  # a letter changed in a long name
        ("brontavos-shop.de", "Brontavo"),  # a word added, then a letter
        ("brnotavo.store", "Brontavo"),  # two letters swapped
    ],
)
def test_lookalike_addresses(host: str, expected: str) -> None:
    found = domain_lookalike(host, BRAND_TEXT)
    assert found is not None and found[1] == expected


@pytest.mark.parametrize(
    ("host", "text"),
    [
        ("brontavo.com", BRAND_TEXT),  # the brand's own name
        ("panhouse.com", BRAND_TEXT),  # another name altogether
        ("brontivo.com", BRAND_TEXT + " Brontivo is your shop for pans."),  # the shop names itself
        ("quindles.com", "Quindle's gifts. Quindle picks. Quindle's best. Quindle"),  # a possessive
        ("brontivo.com", "brontavo pan, brontavo lid, brontavo pot"),  # a word, not a name
        ("xn--brntavo-wxa.com", BRAND_TEXT),  # an internationalised address is left alone
    ],
)
def test_not_lookalikes(host: str, text: str) -> None:
    assert domain_lookalike(host, text) is None


SHOPIFY_PHOTOS = [f"https://cdn.shopify.com/s/files/1/0643/6015/3263/files/item_{i}.jpg?v=1" for i in range(4)]


def test_photos_from_another_shopify_store() -> None:
    facts = PageFacts(image_urls=SHOPIFY_PHOTOS)
    assert hotlinked_photos("<html><img src='x'></html>", facts) == (4, 1)
    # A shop that runs on Shopify loads its own photos from there.
    assert hotlinked_photos("<script>Shopify.theme = {}</script>", facts) == (0, 0)
    assert hotlinked_photos("", PageFacts(image_urls=SHOPIFY_PHOTOS, markup_names=["shopify-section"])) == (0, 0)
    assert hotlinked_photos("", PageFacts(image_urls=SHOPIFY_PHOTOS[:2])) == (0, 0)


def test_skill_tells_lookalike_and_photos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shop_templates, "index", dict)
    facts = PageFacts(url="https://brontivo.com/p/pan", title="Brontavo pan", image_urls=SHOPIFY_PHOTOS)
    out = asyncio.run(CloneShopSkill().run(_state("<html></html>", facts.url, BRAND_TEXT, facts)))  # type: ignore[arg-type]
    evidence = {f.type: f.evidence for f in out["findings"]}
    assert evidence["domain_lookalike"].startswith('The address "brontivo.com" looks like "Brontavo"')
    assert evidence["hotlinked_photos"].startswith("4 of the page's photos are loaded from another shop on Shopify")
    assert out["features"]["clone_shop.shared_template"] == 0.0
