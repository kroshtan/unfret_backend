"""
The Thuiswinkel Waarborg member list, as a dated URL list for :mod:`evals.sources.url_list`.

Thuiswinkel.org certifies Dutch web shops (law, security, financial stability) and publishes its members: a paged
list (``/ledenlijst-zoeken/?page=N``, server-rendered) and one page per member that names the shop's website. This
reads both, one request at a time with :data:`PAUSE_S` between them, only where ``robots.txt`` allows, and writes
the list to the corpus (``raw/url_lists/<name>/<date>.txt``, one shop URL per line, as listed) with the member
details next to it (``<date>.members.tsv``: member page slug, certificate status, website). Only members whose
certificate is valid go in the list; the others are kept in the details file.

The member list is private corpus data: it stays in the corpus repository, never here.

Usage: ``uv run python -m evals.sources.thuiswinkel [--date YYYY-MM-DD] [--name thuiswinkel-waarborg]``.
"""

import argparse
import asyncio
import csv
import re
import time
from datetime import UTC, datetime
from html import unescape
from pathlib import Path

import structlog

from evals.corpus import Corpus
from evals.sources.eu_shops import robots_allows
from unfret.net import fetch_public

logger = structlog.get_logger("unfret.evals")

BASE = "https://www.thuiswinkel.org"
LIST = BASE + "/ledenlijst-zoeken/?page={page}"
PAUSE_S = 3.0
VALID = "Certificaat geldig"

_PAGE_RE = re.compile(r"/ledenlijst-zoeken/\?page=(\d+)")
_CARD_RE = re.compile(
    r'<h3[^>]*>\s*<a href="(/leden/[^"]+/)"[^>]*>(.*?)</a>.*?<span class="font-bold">([^<]+)</span>', re.DOTALL
)
_WEBSITE_RE = re.compile(r'Website URL</span>.*?<a [^>]*href="([^"]+)"', re.DOTALL)


class _Paced:
    """One request at a time to the list's site, :data:`PAUSE_S` apart."""

    def __init__(self) -> None:
        self._last = 0.0

    async def get(self, url: str) -> str:
        delay = self._last + PAUSE_S - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        self._last = time.monotonic()
        body: bytes = await fetch_public(url)
        return body.decode("utf-8", errors="replace")


def parse_cards(html: str) -> list[tuple[str, str]]:
    """
    The members on one list page.

    :param html: The list page.
    :return: ``(member page path, certificate status)`` per member card.
    """
    return [(path, status.strip()) for path, _name, status in _CARD_RE.findall(html)]


def last_page(html: str) -> int:
    """
    The number of the list's last page.

    :param html: The list's first page.
    :return: The highest page number it links to (1 without paging links).
    """
    return max((int(n) for n in _PAGE_RE.findall(html)), default=1)


def website(html: str) -> str:
    """
    The shop's website on its member page.

    :param html: The member page.
    :return: The URL, or ``""`` when the page names none.
    """
    m = _WEBSITE_RE.search(html)
    return unescape(m.group(1)).strip() if m else ""


async def read_members() -> list[tuple[str, str, str]]:
    """
    Read the whole member list.

    :return: ``(member page path, certificate status, website)`` per member, in list order.
    :raises SystemExit: When ``robots.txt`` disallows the list.
    """
    if not await robots_allows(LIST.format(page=1)):
        raise SystemExit("robots.txt disallows the member list")
    site = _Paced()
    first = await site.get(LIST.format(page=1))
    cards = parse_cards(first)
    pages = last_page(first)
    for page in range(2, pages + 1):
        cards += parse_cards(await site.get(LIST.format(page=page)))
    logger.info("member_list", pages=pages, members=len(cards))
    seen: set[str] = set()
    out: list[tuple[str, str, str]] = []
    for path, status in cards:
        if path in seen:
            continue
        seen.add(path)
        try:
            url = website(await site.get(BASE + path))
        except Exception as exc:  # noqa: BLE001 - one member page must not end the run
            logger.info("member_page_failed", error=type(exc).__name__)
            url = ""
        out.append((path, status, url))
    return out


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--date", default=datetime.now(UTC).date().isoformat(), help="the list's date (fetched)")
    parser.add_argument("--name", default="thuiswinkel-waarborg", help="the list's name under raw/url_lists/")
    args = parser.parse_args()
    members = asyncio.run(read_members())
    folder = Corpus().root / "raw" / "url_lists" / args.name
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{args.date}.members.tsv").open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["member_page", "certificate", "website"])
        writer.writerows(members)
    urls = [url for _path, status, url in members if status == VALID and url]
    Path(folder / f"{args.date}.txt").write_text("".join(f"{u}\n" for u in dict.fromkeys(urls)))
    logger.info("member_list_written", members=len(members), valid_with_website=len(urls))


if __name__ == "__main__":
    main()
