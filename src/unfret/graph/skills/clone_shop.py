"""
Clone shops: a fake-shop template, a domain that imitates a brand the page sells, another shop's product photos.

Fake-shop operators copy a real brand's catalogue onto a new address, many shops at a time:

- ``shared_template``: the page carries traces of a template that known fake shops share (the same build's files, a
  logo path with only the domain swapped in, the same footer sentences; :mod:`unfret.shop_templates`). Told when a
  file or image path matches, or two footer sentences, or one footer sentence that many fake shops share.
- ``domain_lookalike``: the shop's address is a slip away from a brand name the page uses again and again, and the
  address's own name isn't on the page at all: "brontivo" selling "Brontavo" pans (made-up example names). Letters
  swapped, added or dropped, lookalike characters, or the brand with a word added ("-shop", "outlet", a country
  code) and then a slip.
- ``hotlinked_photos``: three or more of the page's photos are another shop's, loaded from that shop's Shopify store
  (``cdn.shopify.com/s/files/…``), while the page itself doesn't run on Shopify: a copied catalogue.

Findings only: the level judge and the learned model weigh them. No network: local rules and the private index
(``UNFRET_SHOP_TEMPLATES_PATH``; without it no template is told).
"""

import asyncio
import collections
import re
import unicodedata

from unfret import brands, shop_templates
from unfret.facts import PageFacts
from unfret.graph.skills import STOREFRONTS, Observation, Skill, SkillOutput
from unfret.graph.state import AnalysisState
from unfret.net import hostname
from unfret.price_store import registrable_domain

# One footer sentence alone tells a template only when this many fake shops share it.
FOOTER_ALONE = 4 * shop_templates.MIN_FAKE_DOMAINS
_WORD_RE = re.compile(r"[^\W\d_]{4,}")
_LETTERS_RE = re.compile(r"[^a-z]+")
# Words a shop adds to a brand's name in its address: where or how it sells, a country code.
_AFFIXES = (
    "shop",
    "shoppen",
    "store",
    "official",
    "outlet",
    "online",
    "onsale",
    "sale",
    "sales",
    "deals",
    "mall",
    "market",
    "neu",
    "new",
    "plus",
    "buy",
    "my",
    "the",
    "get",
    "best",
    "top",
    "on",
    "hq",
    "club",
    "direct",
    "world",
    "house",
    "home",
    "eu",
    "us",
    "uk",
    "de",
    "at",
    "nl",
    "fr",
    "it",
    "es",
    "ch",
    "dk",
    "cz",
    "pl",
    "se",
    "co",
)
_MIN_NAME = 5  # shorter names are ordinary words as often as brands
_MIN_MENTIONS = 3  # the brand is named this often on the page
_CAPITALISED = 0.7  # and written with a capital at least this share of the times (a name, not a word)
_SHOPIFY_PHOTO_RE = re.compile(r"^(?:https?:)?//cdn\.shopify\.com/s/files/1/(\d+/\d+/\d+)/", re.IGNORECASE)
# Traces of a shop that runs on Shopify itself: its theme object, its myshopify address, its own /cdn/shop/ files or
# Shopify's storefront scripts, and the sections its themes are built of.
_RUNS_ON_SHOPIFY_RE = re.compile(
    r"shopify\.theme|myshopify\.com|/cdn/shop/|cdn\.shopify\.com/s/(?:javascripts|assets|trekkie)|shopifycloud"
    r"|shopify-section|shopify-payment-button",
    re.IGNORECASE,
)
_MIN_HOTLINKED = 3


def _skeleton(text: str) -> str:
    """Lower case, accents off, Nordic and German letters and their ASCII spellings made one: "ø", "oe" → "o"."""
    lowered = text.lower().replace("ø", "o").replace("æ", "a").replace("ß", "s").replace("œ", "o")
    folded = "".join(c for c in unicodedata.normalize("NFKD", lowered) if not unicodedata.combining(c))
    for spelled, letter in (("ae", "a"), ("oe", "o"), ("ue", "u"), ("aa", "a")):
        folded = folded.replace(spelled, letter)
    return folded


def _address_names(domain: str) -> set[str]:
    """The name in a shop's address and that name without the words shops add to a brand's ("-shop", "de")."""
    label = domain.split(".", 1)[0]
    names = {max(_LETTERS_RE.split(label), key=len)}
    todo = list(names)
    while todo:
        name = todo.pop()
        for affix in _AFFIXES:
            for rest in (name.removeprefix(affix), name.removesuffix(affix)):
                if rest != name and len(rest) >= _MIN_NAME and rest not in names:
                    names.add(rest)
                    todo.append(rest)
    return {_skeleton(n) for n in names}


def domain_lookalike(host: str, text: str) -> tuple[str, str] | None:
    """
    A brand name the page uses often that the shop's address imitates, when the address's own name isn't on the page.

    :param host: The page's hostname.
    :param text: The page's title and text.
    :return: ``(address name, brand name as the page writes it)``, or ``None``.
    """
    domain = registrable_domain(host) if host else ""
    if not domain or "xn--" in domain:
        return None
    names = _address_names(domain)
    raw = _WORD_RE.findall(text)
    words = collections.Counter(_skeleton(w) for w in raw)
    capitals = collections.Counter(_skeleton(w) for w in raw if w[0].isupper())
    letters = _LETTERS_RE.sub("", _skeleton(text))
    pieces = [_skeleton(p) for p in _LETTERS_RE.split(domain.split(".", 1)[0]) if len(p) >= 4]
    if any(n in letters for n in names) or (len(pieces) > 1 and any(words[p] for p in pieces)):
        return None  # the shop names itself: whatever else it sells, its address is its own name
    written = {_skeleton(w): w for w in raw}
    for name in sorted(names, key=len, reverse=True):
        if len(name) < _MIN_NAME:
            continue
        for word, count in words.most_common():
            if count < _MIN_MENTIONS:
                break
            if len(word) < _MIN_NAME or capitals[word] < _CAPITALISED * count or abs(len(word) - len(name)) > 1:
                continue
            if name == word + "s" and re.search(re.escape(word) + r"['’]s", _skeleton(text)):
                continue  # a possessive shop name: "Quindle's" at quindles.com
            if brands.looks_like(name, word):
                return name, written[word]
    return None


def _runs_on_shopify(html: str, facts: PageFacts) -> bool:
    if _RUNS_ON_SHOPIFY_RE.search(html[:600_000]):
        return True
    return any(_RUNS_ON_SHOPIFY_RE.search(s) for s in [*facts.script_srcs, *facts.markup_names])


def hotlinked_photos(html: str, facts: PageFacts) -> tuple[int, int]:
    """
    The page's photos loaded from a Shopify store's file storage, on a page that doesn't run on Shopify.

    :param html: The raw HTML ("" or text when there is none).
    :param facts: The page facts (``image_urls``, ``script_srcs``, ``markup_names``).
    :return: ``(photos, stores)``; ``(0, 0)`` on a Shopify shop.
    """
    stores = [m.group(1) for u in facts.image_urls if (m := _SHOPIFY_PHOTO_RE.match(u))]
    if len(stores) < _MIN_HOTLINKED or _runs_on_shopify(html, facts):
        return 0, 0
    return len(stores), len(set(stores))


class CloneShopSkill(Skill):
    """A fake-shop template, a lookalike domain, and another shop's photos on a shop's own site."""

    name = "clone_shop"
    description = (
        "Checks for a template shared by shops on warning lists, a domain that imitates a brand, and another shop's "
        "photos."
    )
    page_types = STOREFRONTS
    features = ("shared_template", "template_shops", "domain_lookalike", "hotlinked_photos")

    async def run(self, state: AnalysisState) -> SkillOutput:
        """
        Match the page's template markers, its address against the brands it names, and its photos' origin.

        :param state: Current graph state; uses ``url``, ``page_content``, ``cleaned_content`` and ``facts``.
        :return: The skill's features and findings.
        """
        facts, html = state["facts"], state.get("page_content", "")
        host = hostname(state.get("url", "") or facts.url)
        text = f"{facts.title}\n{state['cleaned_content'][:40_000]}"
        found = await asyncio.to_thread(shop_templates.markers, html, host, facts.script_srcs)
        template = shop_templates.match(found)
        shared = template is not None and (
            template.kinds != ("footer",) or template.markers >= 2 or template.shops >= FOOTER_ALONE
        )
        observations: list[Observation] = []
        if template is not None and shared:
            observations.append(
                Observation(
                    type="shared_template",
                    evidence=f"The page is built on the same template as {template.shops:,} shops on consumer "
                    f"warning lists ({_kinds(template.kinds)}).",
                )
            )
        like = domain_lookalike(host, text)
        if like:
            observations.append(
                Observation(
                    type="domain_lookalike",
                    evidence=f'The address "{registrable_domain(host)}" looks like "{like[1]}", a name the page '
                    "uses again and again, but isn't it.",
                )
            )
        photos, stores = hotlinked_photos(html, facts)
        if photos:
            observations.append(
                Observation(
                    type="hotlinked_photos",
                    evidence=f"{photos} of the page's photos are loaded from "
                    f"{'another shop' if stores == 1 else f'{stores} other shops'} on Shopify, while this shop "
                    "doesn't run on Shopify itself.",
                )
            )
        return self.output(
            {
                "shared_template": shared,
                "template_shops": min(template.shops, 1000) / 1000 if template and shared else 0.0,
                "domain_lookalike": like is not None,
                "hotlinked_photos": photos > 0,
            },
            observations,
        )


_KIND_WORDS = {
    "asset": "the same script and style files",
    "image_name": "the same logo path",
    "footer": "the same footer text",
}


def _kinds(kinds: tuple[str, ...]) -> str:
    words = [_KIND_WORDS[k] for k in kinds if k in _KIND_WORDS]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
