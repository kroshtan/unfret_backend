"""
Build the shop-template index (:mod:`unfret.shop_templates`) from the corpus's train split into the private store.

The index is built from the private corpus, so it never goes into this repository: it is written to the corpus's
model store (``<corpus>/models/shop_templates.json.gz``, next to the retrained scorers), from where a deploy mounts it
at ``/app/private-model`` (``scripts/private-model.sh``) and ``UNFRET_SHOP_TEMPLATES_PATH`` points at it.

Two pools of web-shop pages, train split only (never test or gold):

- **Known fake shops**: pages labelled scam from the fake-shop lists (:data:`FAKE_SOURCES`).
- **Trust-list shops**: pages from e-commerce trust marks' member lists and established-shop lists
  (:data:`TRUST_SOURCES`), labelled legit or not labelled at all (a member of a trust mark is no fake shop).

A marker (:func:`unfret.shop_templates.markers`) goes into the index when it is :func:`~unfret.shop_templates.usable`,
was seen on at least :data:`~unfret.shop_templates.MIN_FAKE_DOMAINS` fake shops' domains, on no trust-list shop, and
no marker of its :func:`~unfret.shop_templates.family` (a stock theme's or plugin's folder) was seen on a trust-list
shop. The index holds the marker's hash and its count of fake shops' domains: no domain, no text.

Usage:
    uv run python -m evals.shop_templates build      # write the index into the model store (commit it there)
    uv run python -m evals.shop_templates build --out FILE
    uv run python -m evals.shop_templates evaluate   # held-out numbers: see :func:`evaluate`
"""

import argparse
import gzip
import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from evals.corpus import Corpus
from unfret import shop_templates
from unfret.price_store import registrable_domain
from unfret.shop_templates import Marker

FAKE_SOURCES = frozenset(
    {
        "watchlist-internet",
        "coi-risky-eshops",
        "coi-risky-eshops-recent",
        "politie-malafide",
        "beyondphish-sp2023",
        "mendeley-m7xtkx7g5m",
        "ftc-covid-fake-shops-2020",
    }
)
TRUST_SOURCES = frozenset(
    {
        "emaerket-dk",
        "thuiswinkel-waarborg",
        "guetezeichen-at",
        "cz-established-shops",
        "wikidata-us-retailers",
        "mendeley-m7xtkx7g5m",
        "us-established-shops",
        "eu-legit-shops-2026",
        "golden-well-known-sellers",
    }
)


@dataclass(frozen=True)
class Page:
    """One pool page's domain and markers."""

    fake: bool
    domain: str
    markers: frozenset[Marker]


def _pool(corpus: Corpus) -> list[tuple[str, str, bool]]:
    """The train split's fake-shop and trust-list storefront pages: ``(id, url, fake)``."""
    pages: list[tuple[str, str, bool]] = []
    for record in corpus.usable().values():
        if record.split != "train" or record.page_type != "storefront":
            continue
        label = record.label
        if label == "scam" and record.origin_dataset in FAKE_SOURCES:
            pages.append((record.id, record.origin_url, True))
        elif label in {"legit", None} and record.origin_dataset in TRUST_SOURCES:
            pages.append((record.id, record.origin_url, False))
    return pages


def _read(item: tuple[str, str, bool, str]) -> Page | None:
    record_id, url, fake, root = item
    try:
        with open(f"{root}/pages/{record_id}.html", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return None
    return Page(fake, registrable_domain(host), shop_templates.markers(text, host))


def read_pages(corpus: Corpus, workers: int = 8) -> list[Page]:
    """
    Every pool page's markers.

    :param corpus: The corpus.
    :param workers: Processes to read with.
    :return: The pages.
    """
    items = [(i, u, f, str(corpus.root)) for i, u, f in _pool(corpus)]
    with ProcessPoolExecutor(workers) as pool:
        return [p for p in pool.map(_read, items, chunksize=20) if p is not None]


def distinctive(pages: Iterable[Page], min_domains: int = shop_templates.MIN_FAKE_DOMAINS) -> dict[Marker, set[str]]:
    """
    The markers that tell a fake-shop template, with the fake shops' domains each was seen on.

    :param pages: The pool's pages.
    :param min_domains: Fake shops' domains a marker must be seen on.
    :return: The markers and their domains.
    """
    fake: dict[Marker, set[str]] = defaultdict(set)
    trusted: set[Marker] = set()
    trusted_families: set[str] = set()
    for page in pages:
        for marker in page.markers:
            if page.fake:
                fake[marker].add(page.domain)
            else:
                trusted.add(marker)
                trusted_families.add(shop_templates.family(marker))
    return {
        m: domains
        for m, domains in fake.items()
        if len(domains) >= min_domains and m not in trusted and shop_templates.family(m) not in trusted_families
    }


def build(corpus: Corpus, out: Path | None = None) -> None:
    """
    Write the index.

    :param corpus: The corpus.
    :param out: The file (default: :func:`default_out`).
    """
    out = out or default_out(corpus)
    out.parent.mkdir(parents=True, exist_ok=True)
    pages = read_pages(corpus)
    found = distinctive(pages)
    data = {
        "built": datetime.now(UTC).date().isoformat(),
        "min_fake_domains": shop_templates.MIN_FAKE_DOMAINS,
        "pages": {"fake": sum(p.fake for p in pages), "trust": sum(not p.fake for p in pages)},
        "markers": {m.key: len(d) for m, d in sorted(found.items(), key=lambda kv: kv[0].key)},
    }
    payload = json.dumps(data, separators=(",", ":")).encode()
    out.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    print(f"{len(found)} markers from {data['pages']} pages -> {out}")  # noqa: T201 - CLI


def default_out(corpus: Corpus) -> Path:
    """
    Where the index goes by default: the corpus's private model store.

    :param corpus: The corpus.
    :return: ``<corpus>/models/shop_templates.json.gz``.
    """
    return corpus.root / "models" / shop_templates.INDEX_NAME


def _half(domain: str) -> int:
    return int(hashlib.sha256(domain.encode()).hexdigest(), 16) % 2


def evaluate(corpus: Corpus) -> None:
    """
    Held-out numbers: trust-list shops split in two by domain; the index built from one half, the other measured.

    Recall on the fake shops counts a page only by markers that other fake shops' domains (at least the minimum,
    without the page's own) share, as for a shop the index has never seen.

    :param corpus: The corpus.
    """
    pages = read_pages(corpus)
    build_pages = [p for p in pages if p.fake or _half(p.domain) == 0]
    found = distinctive(build_pages)
    fakes = [p for p in pages if p.fake]
    held = [p for p in pages if not p.fake and _half(p.domain) == 1]
    minimum = shop_templates.MIN_FAKE_DOMAINS
    caught = sum(any(len(found.get(m, set()) - {p.domain}) >= minimum for m in p.markers) for p in fakes)
    false = sum(any(m in found for m in p.markers) for p in held)
    print(  # noqa: T201 - CLI
        f"fake shops caught: {caught}/{len(fakes)} ({caught / max(len(fakes), 1):.1%}); "
        f"held-out trust-list shops matched: {false}/{len(held)} ({false / max(len(held), 1):.2%})"
    )


def main() -> None:
    """Build or evaluate the index."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("build", "evaluate"))
    parser.add_argument("--out", type=Path, help="the index file (default: the corpus's models/ directory)")
    args = parser.parse_args()
    corpus = Corpus()
    build(corpus, args.out) if args.command == "build" else evaluate(corpus)


if __name__ == "__main__":
    main()
