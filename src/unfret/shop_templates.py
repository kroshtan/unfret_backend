"""
Shop templates: the structural traces a page's template leaves, and the ones known fake shops share.

Fake-shop operators run many shops from one template: the same build's script and style files (a static site's
``_next/static/chunks/<hash>.css``), the same logo path with only the domain swapped in
(``/media/site_logos/<domain>_logo_raw.png``), the same footer sentences, the same theme. A page's **markers** are
those traces, made comparable across shops: lower case, the shop's own domain and name replaced by ``{d}``, digits by
``#``, no query strings.

The index (``shop_templates.json.gz`` at ``UNFRET_SHOP_TEMPLATES_PATH``, built by ``make shop-templates`` from the
private corpus's train split and shipped privately like a retrained scorer; without it this check reports nothing)
holds, per marker that is **distinctive**, only a hash of it and on how many fake shops' domains it was
seen: no domain, no shop name, no marker text. A marker is distinctive when it was seen on at least
:data:`MIN_FAKE_DOMAINS` known fake shops' domains and on none of the trust-list shops (members of e-commerce trust
marks and established shops): a stock theme's files and footer lines that thousands of real shops use are on the
trust-list shops too, and drop out.

The browser extension never sends raw HTML; its script URLs (``PageFacts.script_srcs``) give the script markers, the
strongest kind, so a page it read is matched on those alone.
"""

import gzip
import hashlib
import html as html_lib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import structlog

from unfret.config import settings
from unfret.price_store import registrable_domain

logger = structlog.get_logger("unfret")

INDEX_NAME = "shop_templates.json.gz"
# A marker counts as a fake-shop template's when seen on at least this many known fake shops' domains (and on no
# trust-list shop).
MIN_FAKE_DOMAINS = 15
# Only the start of a very large page is read: the template's traces are in its head and first markup, the footer
# is looked for in the last part.
_HEAD_CHARS = 600_000
_TAIL_CHARS = 200_000

_ATTR_RE = re.compile(r"""\b(?:src|href)\s*=\s*["']([^"'<>\s]{1,400})["']""", re.IGNORECASE)
_URL_RE = re.compile(r"^(?:https?:)?//([^/?#]+)([^?#]*)", re.IGNORECASE)
_ASSET_EXT_RE = re.compile(r"\.(?:m?js|css)$")
_IMAGE_EXT_RE = re.compile(r"\.(?:png|jpe?g|webp|gif|svg|ico|avif)$")
_DIGITS_RE = re.compile(r"\d+")
_FOOTER_RE = re.compile(r"<footer\b.*?</footer>", re.IGNORECASE | re.DOTALL)
_DROP_RE = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]*>")
_SPACES_RE = re.compile(r"\s+")
# Footer lines this short are menu items ("Contact", "Terms of service"); longer ones are the template's sentences.
_LINE_MIN, _LINE_MAX = 24, 240
_FOOTER_MIN_WORDS = 6
_LEADING_RE = re.compile(r"^(?:\.{0,2}/)+")
# Folders of stock themes, plugins and shop-system templates (WordPress, Zen Cart, OpenCart, Shopify, PrestaShop,
# Magento): sold or given to thousands of shops, real ones too, so their files say nothing about one operator.
_STOCK_RE = re.compile(
    r"^(?:wp-content/(?:themes|plugins|mu-plugins|uploads)|wp-includes|includes/templates|catalog/view"
    r"|views/responsive_classic|cdn/shop|cdn/shopifycloud|modules|themes|skin/frontend|static/version)/"
)
# Copyright lines: every shop has one, with only its name and the year changed.
_COPYRIGHT_RE = re.compile(r"©|copyright|all rights|rechte vorbehalten|práva vyhrazena|tous droits|alle rechten")
_HASH_CHARS = 16


@dataclass(frozen=True)
class Marker:
    """One structural trace: its kind (``asset``, ``image_name``, ``footer``) and its normalised text."""

    kind: str
    text: str

    @property
    def key(self) -> str:
        """The marker's hash, as the index stores it."""
        return hashlib.sha256(f"{self.kind}\n{self.text}".encode()).hexdigest()[:_HASH_CHARS]


def _own_names(host: str) -> list[str]:
    """The shop's domain and name as they appear in its paths and text, longest first."""
    domain = registrable_domain(host) if host else ""
    if not domain:
        return []
    stem = domain.split(".", 1)[0]
    names = {host.removeprefix("www."), domain, stem, stem.replace("-", ""), stem.replace("-", " ")}
    return sorted((n for n in names if len(n) >= 3), key=len, reverse=True)


def _generic(text: str, names: list[str]) -> str:
    """Lower case, the shop's own names as ``{d}``, digits as ``#``."""
    lowered = text.lower()
    for name in names:
        lowered = lowered.replace(name, "{d}")
    return _DIGITS_RE.sub("#", lowered)


def _url_markers(value: str, host: str, names: list[str]) -> Iterable[Marker]:
    match = _URL_RE.match(value)
    if match:
        ref_host, path = match.group(1).lower().rsplit("@", 1)[-1].split(":", 1)[0], match.group(2)
    elif value.startswith(("/", "./")) or not re.match(r"^[a-z][a-z0-9+.-]*:", value, re.IGNORECASE):
        ref_host, path = host, value.split("?", 1)[0].split("#", 1)[0]
    else:
        return
    path = _LEADING_RE.sub("", path.lower())
    if ref_host and host and registrable_domain(ref_host) != registrable_domain(host):
        return  # another site's file: a platform's, a CDN's or an analytics tool's, the same for all its shops
    if _ASSET_EXT_RE.search(path):
        # A build's file names are the template's: kept whole (a hash in a name is the strongest trace).
        yield Marker("asset", _generic(path, names))
    elif _IMAGE_EXT_RE.search(path):
        directory, _, name = path.rpartition("/")
        generic_name = _generic(name, names)
        if "{d}" in generic_name:
            # The shop's name swapped into a fixed file name: "/media/site_logos/{d}_logo_raw.png".
            yield Marker("image_name", _generic(directory, names) + "/" + generic_name)


def _footer_lines(html: str, names: list[str]) -> Iterable[Marker]:
    for footer in _FOOTER_RE.findall(html[-_TAIL_CHARS:] if len(html) > _TAIL_CHARS else html):
        cleaned = _DROP_RE.sub(" ", footer)
        for piece in _TAG_RE.split(cleaned):
            line = _SPACES_RE.sub(" ", html_lib.unescape(piece)).strip()
            if _LINE_MIN <= len(line) <= _LINE_MAX:
                yield Marker("footer", _generic(line, names))


def markers(html: str, host: str, script_srcs: Iterable[str] = ()) -> frozenset[Marker]:
    """
    A page's template markers.

    :param html: The raw HTML ("" when there is none: the extension's facts).
    :param host: The page's hostname.
    :param script_srcs: The page's script URLs (``PageFacts.script_srcs``).
    :return: The markers.
    """
    names = _own_names(host)
    found: set[Marker] = set()
    head = html[:_HEAD_CHARS]
    for value in [*_ATTR_RE.findall(head), *script_srcs]:
        found.update(_url_markers(html_lib.unescape(value.strip()), host, names))
    if html:
        found.update(_footer_lines(html, names))
    return frozenset(m for m in found if usable(m))


def usable(marker: Marker) -> bool:
    """
    Whether a marker can tell a template: a file or an image path, or a footer sentence of six words or more.

    Shorter footer lines are menu items and stock phrases ("Free shipping on orders over"), a line with an e-mail
    address is the shop's own, and a copyright line is every shop's. A file in a stock theme's, plugin's or shop
    system's folder is in thousands of real shops too.

    :param marker: The marker.
    :return: ``True`` when it may go into the index.
    """
    if marker.kind == "footer":
        text = marker.text
        return len(text.split()) >= _FOOTER_MIN_WORDS and "@" not in text and not _COPYRIGHT_RE.search(text)
    if marker.kind == "asset":
        return "{d}" in marker.text or not _STOCK_RE.match(marker.text)
    return True


def family(marker: Marker) -> str:
    """
    The marker's family: a file's or image's first three directories (a platform's, plugin's or theme's folder).

    A file of a stock theme or plugin that a trust-list shop uses makes all files of that folder stock: real shops
    use them as much as fake ones, whichever files the sample happened to catch.

    :param marker: The marker.
    :return: The family (a footer sentence is its own).
    """
    if marker.kind in {"asset", "image_name"}:
        return marker.kind + ":" + "/".join([s for s in marker.text.split("/") if s][:-1][:3])
    return f"{marker.kind}:{marker.text}"


@dataclass(frozen=True)
class TemplateMatch:
    """The page's markers that known fake shops share."""

    markers: int  # how many of the page's markers are distinctive
    shops: int  # the most fake shops' domains any one of them was seen on
    kinds: tuple[str, ...]  # the kinds of the matching markers, most shops first


@cache
def index() -> dict[str, int]:
    """
    The index at ``UNFRET_SHOP_TEMPLATES_PATH``: marker hash to the number of known fake shops' domains it was seen on.

    :return: The index; empty when no path is set, or the file is missing or unreadable (logged): no template is
        then told.
    """
    path = settings.shop_templates_path
    if not path:
        return {}
    return load(Path(path))


def load(path: Path) -> dict[str, int]:
    """
    Read an index file.

    :param path: The file (gzipped JSON with a ``markers`` object of hash to count).
    :return: The index; empty when the file is missing or unreadable (logged).
    """
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
        return {str(k): int(v) for k, v in data["markers"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        logger.warning("shop_templates.unreadable", error=type(exc).__name__)
        return {}


def match(found: Iterable[Marker], known: dict[str, int] | None = None) -> TemplateMatch | None:
    """
    The page's markers that are in the index.

    :param found: The page's markers (:func:`markers`).
    :param known: The index (default: :func:`index`).
    :return: The match, or ``None`` when no marker is known.
    """
    known = index() if known is None else known
    hits = sorted(((known[m.key], m.kind) for m in found if m.key in known), reverse=True)
    if not hits:
        return None
    kinds = tuple(dict.fromkeys(kind for _, kind in hits))
    return TemplateMatch(markers=len(hits), shops=hits[0][0], kinds=kinds)
