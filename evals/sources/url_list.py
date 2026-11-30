"""
Import a dated list of shop URLs (a regulator's warning list, a trust mark's member list) with one label for all.

The list itself is private corpus data: it lives in the corpus repository (``raw/url_lists/<name>/``), never here.

**Snapshots.** ``snapshot`` stores a list as published on a date (``<date>.txt``, one URL or domain per line, as
listed, ``#`` comments allowed) and records it in ``snapshots.json``. The first snapshot is the list's **base**:
entries first seen in a later snapshot are recorded there as ``new`` and their pages are pinned to the **test**
split (``split_pin``), never train, so a list that keeps growing gives a held-out test set of entries the scorers
were never trained on. Base entries are pinned to train, except a seeded random sample of ``--hold-out`` entries
(seed and ids recorded in ``snapshots.json``), pinned to test, and any entries named with ``--pin-test`` (recorded
as ``hold_out.pinned``: e.g. shops already used for testing by hand).

**Collecting.** ``collect`` takes every entry of the list's snapshots not collected yet and, for each:

- **live**: the home page fetched the way a URL-only check fetches it (:func:`unfret.page_fetch.fetch_page`, through
  :func:`unfret.net.fetch_public`), only where ``robots.txt`` lets Unfret in, then one product page found among the
  home page's own links (a page with a price: :func:`evals.sources.us_shops.is_product_page`);
- **dead-archived**: when the site can't be reached at all (no such host, no answer, an error status), the Internet
  Archive's newest capture of the home page (or, with ``--archive-date``, the one closest to that date: a fake shop's
  domain is often parked once it is taken down), and of a product page it links to when that was archived too;
- **dead-no-archive**: neither (``--archive-only`` skips the live fetch, for sites taken down long ago);
- **robots**: ``robots.txt`` disallows the home page (nothing fetched); **error**: the site answers but can't be read
  (a bot wall, a page that needs a browser);
- **not-a-site**: the entry is an e-mail address (kept in the snapshot as listed, never fetched).

A bare domain is fetched in lower case; the snapshot keeps it as listed.

One request at a time per site, ``--pause`` seconds apart, several sites at once; the archive gets one request at a
time for the whole run. Every entry's outcome goes to ``status.tsv`` next to the list; re-runs skip entries already
there (``--retry`` tries the non-live ones again, ``--retry-products`` looks again for a product page where a live
entry has none). A product page is looked for among the home page's links first, then in the site's sitemaps.

**Labels.** ``--label scam|junk|legit`` gives every page that legacy label (``label_source`` ``dataset``; ``scam``
is exactly level 4, :data:`evals.corpus.LEGACY_LEVELS`); ``--level-bound LOW-HIGH`` gives no label, only the bound
(``level_bound``): e.g. ``0-3`` for a trust mark's members, who are buyer-protected but can still have level 1-3
problems, so they are never "legit" or level 0. With ``--require-shop`` an entry whose home page doesn't look like a
shop (a parked or repurposed domain) keeps its pages but not the label (``notes`` start with ``dropped:``).

**Hidden text aimed at AI tools.** Every stored page is scanned (:mod:`evals.hidden_text`); matches go to
``reports/hidden-ai-text/<name>.jsonl`` and the counts to ``reports/<name>/summary.json``.

Usage: ``uv run python -m evals.sources.url_list snapshot --name NAME --date YYYY-MM-DD --from FILE``, then
``... collect --name NAME --prefix ID_PREFIX --dataset ORIGIN_DATASET (--label scam | --level-bound 0-3)
[--hold-out 50 --seed 2026] [--require-shop]``.
"""

import argparse
import asyncio
import csv
import gzip
import json
import random
import re
import shutil
import time
import urllib.robotparser
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import structlog

from evals import hidden_text
from evals.corpus import Corpus, Label, LabelRecord, Split, dump_json, now_iso, page_id
from evals.shopcheck import looks_like_shop
from evals.sources._http import PoliteClient
from evals.sources.eu_shops import ROBOTS_AGENT
from evals.sources.golden import candidates, product_score
from evals.sources.us_shops import is_product_page
from evals.sources.wayback import WaybackUnavailableError, fetch_closest
from unfret.facts import parse_page
from unfret.net import fetch_public
from unfret.page_fetch import PageUnreadableError, fetch_page

logger = structlog.get_logger("unfret.evals")

LISTS = Path("raw") / "url_lists"
MAX_PRODUCT_TRIES = 5  # links from the home page
MAX_SITEMAP_TRIES = 3  # then URLs from the sitemaps
MAX_SITEMAPS = 3  # sitemap files read per site
_SITEMAP_BYTES = 24 * 1024 * 1024
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_SITEMAP_LINE_RE = re.compile(r"^\s*sitemap:\s*(\S+)", re.IGNORECASE | re.MULTILINE)
_ROBOTS_MAX_BYTES = 512 * 1024
_HREF_RE = re.compile(r"""href\s*=\s*["']([^"'#]+)""", re.IGNORECASE)
_DROPPED = "dropped: home page doesn't look like a shop; "
STATUSES = ("live", "dead-archived", "dead-no-archive", "robots", "error", "not-a-site")
_EMAIL_RE = re.compile(r"^[^@\s/]+@[^@\s/]+\.[^@\s/]+$")


# ── Snapshots ─────────────────────────────────────────────────────────────────────────────────────────────────


def read_list(text: str) -> list[str]:
    """
    A list file's entries: one per line, as listed, without blanks, ``#`` comments or repeats.

    :param text: The file's text.
    :return: The entries in list order.
    """
    lines = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return list(dict.fromkeys(line for line in lines if line))


def entry_key(entry: str) -> str:
    """
    What makes two entries the same site: the host without ``www.`` and the path, lower case, no scheme.

    :param entry: A URL or a bare domain.
    :return: The key.
    """
    parts = urlsplit(entry if "://" in entry else f"//{entry}")
    host = (parts.hostname or "").removeprefix("www.")
    return (host + parts.path.rstrip("/")).lower()


def diff(base: list[str], later: list[str]) -> list[str]:
    """
    The entries of a later snapshot that the base snapshot doesn't have (by :func:`entry_key`).

    :param base: The base snapshot's entries.
    :param later: The later snapshot's entries.
    :return: The new entries, in list order.
    """
    known = {entry_key(e) for e in base}
    return [e for e in later if entry_key(e) not in known]


def add_snapshot(folder: Path, date: str, text: str) -> dict[str, Any]:
    """
    Store a list as published on ``date`` and record what is new since the base snapshot.

    :param folder: The list's folder (``raw/url_lists/<name>``).
    :param date: The date it was fetched, ``YYYY-MM-DD``.
    :param text: The list, one entry per line.
    :return: The updated ``snapshots.json``.
    :raises SystemExit: For a date before the base snapshot's.
    """
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "snapshots.json"
    index: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {"base": date, "snapshots": {}}
    if date < index["base"]:
        raise SystemExit(f"{date} is before the base snapshot {index['base']}: the base can't move")
    entries = read_list(text)
    (folder / f"{date}.txt").write_text("".join(f"{e}\n" for e in entries))
    base = read_list((folder / f"{index['base']}.txt").read_text())
    new = diff(base, entries) if date != index["base"] else []
    index["snapshots"][date] = {"fetched": date, "entries": len(entries), "new": new}
    dump_json(path, index)
    return index


def hold_out(entries: list[str], n: int, seed: int) -> list[str]:
    """
    A seeded random sample of entries to keep out of training.

    :param entries: The base snapshot's entries.
    :param n: How many.
    :param seed: The seed.
    :return: The sample, in list order.
    """
    picked = set(random.Random(seed).sample(sorted(entries), min(n, len(entries))))
    return [e for e in entries if e in picked]


def pins(index: dict[str, Any], folder: Path) -> dict[str, tuple[str, Split]]:
    """
    Every entry of a list's snapshots, with the snapshot it was first seen in and its pinned split.

    :param index: ``snapshots.json``.
    :param folder: The list's folder.
    :return: ``{entry: (first snapshot date, split)}``: base entries train (held-out ones test), later ones test.
    """
    held_out = index.get("hold_out", {})
    held = {entry_key(e) for e in [*held_out.get("entries", []), *held_out.get("pinned", [])]}
    out: dict[str, tuple[str, Split]] = {}
    seen: set[str] = set()
    for date in sorted(index["snapshots"]):
        for entry in read_list((folder / f"{date}.txt").read_text()):
            if entry_key(entry) in seen:
                continue
            seen.add(entry_key(entry))
            split: Split = "train" if date == index["base"] and entry_key(entry) not in held else "test"
            out[entry] = (date, split)
    return out


# ── Fetching ──────────────────────────────────────────────────────────────────────────────────────────────────


class Host:
    """Requests to one site: one at a time, ``pause`` seconds apart, ``robots.txt`` read once."""

    def __init__(self, pause: float) -> None:
        """
        Start with no request made.

        :param pause: Seconds between two requests.
        """
        self.pause = pause
        self._last = 0.0
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    async def _turn(self) -> None:
        delay = self._last + self.pause - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        self._last = time.monotonic()

    async def allowed(self, url: str) -> bool:
        """
        Whether the site's ``robots.txt`` lets Unfret fetch ``url`` (no file, or an unreadable one, allows it).

        :param url: The page.
        :return: ``True`` when allowed.
        """
        parts = urlsplit(url)
        root = f"{parts.scheme}://{parts.netloc}"
        if root not in self._robots:
            await self._turn()
            try:
                body = await fetch_public(f"{root}/robots.txt", max_bytes=_ROBOTS_MAX_BYTES)
            except Exception:  # noqa: BLE001 - no robots.txt, or none we can read: allowed
                self._robots[root] = None
            else:
                parser = urllib.robotparser.RobotFileParser()
                parser.parse(body.decode("utf-8", errors="replace").splitlines())
                self._robots[root] = parser
        robots = self._robots[root]
        return robots is None or robots.can_fetch(ROBOTS_AGENT, url)

    async def text(self, url: str) -> str:
        """
        Fetch a text file (``robots.txt``, a sitemap, gzipped or not); empty when it can't be had.

        :param url: The file.
        :return: Its text.
        """
        await self._turn()
        try:
            body: bytes = await fetch_public(url, max_bytes=_SITEMAP_BYTES)
        except Exception:  # noqa: BLE001 - no file is the same as an empty one here
            return ""
        if body[:2] == b"\x1f\x8b":
            try:
                body = gzip.decompress(body)
            except OSError:
                return ""
        return body.decode("utf-8", errors="replace")

    async def page(self, url: str) -> tuple[str | None, str, str]:
        """
        Fetch a page the way a URL-only check does.

        :param url: The page.
        :return: ``(html, final URL, "")``, or ``(None, "", reason)``: ``PAGE_UNAVAILABLE`` and the other
            :class:`~unfret.page_fetch.PageUnreadableError` reasons, or the exception's name.
        """
        await self._turn()
        try:
            fetched = await fetch_page(url)
        except PageUnreadableError as exc:
            return None, "", exc.reason
        except Exception as exc:  # noqa: BLE001 - one bad site must not end the run
            return None, "", type(exc).__name__
        return fetched.html, fetched.url, ""


def is_email(entry: str) -> bool:
    """
    Whether an entry is an e-mail address (a list may name one): kept in the snapshot, never fetched.

    :param entry: A list entry.
    :return: ``True`` for an e-mail address.
    """
    return "://" not in entry and bool(_EMAIL_RE.match(entry))


def start_urls(entry: str) -> list[str]:
    """
    The home page addresses to try for an entry: as listed, else https then http for a bare domain (lower case).

    :param entry: A URL or a domain.
    :return: The addresses; none for an e-mail address.
    """
    if is_email(entry):
        return []
    if "://" in entry:
        return [entry]
    domain = entry.strip("/")
    host, _, path = domain.partition("/")
    domain = host.lower() + (f"/{path}" if path else "")
    return [f"https://{domain}/", f"http://{domain}/"]


def product_links(html: str, base: str) -> list[str]:
    """
    A home page's links that may be one product's page, best first: the generic hints, then weaker same-site links.

    :param html: The home page.
    :param base: Its URL.
    :return: Absolute URLs.
    """
    try:
        strong = candidates(html, base)
    except ValueError:  # a malformed link (e.g. "Invalid IPv6 URL") the generic ranking can't parse
        strong = []
    host = (urlsplit(base).hostname or "").removeprefix("www.")
    weak: dict[str, int] = {}
    for href in _HREF_RE.findall(html):
        try:
            url = urljoin(base, href.strip())
            parts = urlsplit(url)
            parts.hostname  # noqa: B018 - raises on a malformed host
        except ValueError:
            continue
        if parts.scheme not in {"http", "https"} or (parts.hostname or "").removeprefix("www.") != host:
            continue
        clean = f"{parts.scheme}://{parts.netloc}{parts.path}"
        if clean not in strong and clean.rstrip("/") != base.rstrip("/") and product_score(parts.path) >= 2:
            weak[clean] = product_score(parts.path)
    return strong + sorted(weak, key=lambda u: -weak[u])


@dataclass
class Page:
    """A stored page of an entry."""

    role: str  # home or product
    url: str
    html: str
    fetched: str  # live or wayback
    capture: str = ""


@dataclass
class Outcome:
    """What collecting one entry gave."""

    entry: str
    status: str
    reason: str = ""
    pages: list[Page] = field(default_factory=list)


async def collect_live(host: Host, entry: str) -> Outcome:
    """
    An entry's home page and one product page, live.

    :param host: The site's pacing.
    :param entry: The entry.
    :return: ``live`` with the pages, or ``robots``, ``dead-…`` (reason ``PAGE_UNAVAILABLE``) or ``error``.
    """
    reason = ""
    for url in start_urls(entry):
        if not await host.allowed(url):
            return Outcome(entry, "robots")
        html, final, reason = await host.page(url)
        if html is None:
            if reason == "PAGE_UNAVAILABLE":
                continue
            return Outcome(entry, "error", reason)
        out = Outcome(entry, "live", pages=[Page("home", final, html, "live")])
        if (product := await find_product(host, html, final)) is not None:
            out.pages.append(product)
        return out
    return Outcome(entry, "dead", reason or "PAGE_UNAVAILABLE")


async def find_product(host: Host, home_html: str, home_url: str) -> Page | None:
    """
    One product page of a live site: among the home page's links first, then among its sitemaps' URLs.

    :param host: The site's pacing.
    :param home_html: The home page.
    :param home_url: Its URL.
    :return: The first that reads as a product page with a price, or ``None``.
    """
    tried: set[str] = set()

    async def first(links: list[str], limit: int) -> Page | None:
        for link in links:
            if len(tried) >= limit:
                break
            if link in tried or not await host.allowed(link):
                continue
            tried.add(link)
            page, page_url, _ = await host.page(link)
            if page is not None and await _is_product(page, page_url):
                return Page("product", page_url, page, "live")
        return None

    found = await first(product_links(home_html, home_url), MAX_PRODUCT_TRIES)
    if found is None:
        found = await first(await sitemap_products(host, home_url), len(tried) + MAX_SITEMAP_TRIES)
    return found


async def sitemap_products(host: Host, base: str) -> list[str]:
    """
    Product-like URLs from a site's sitemaps: those ``robots.txt`` names, else ``/sitemap.xml``; product ones first.

    :param host: The site's pacing.
    :param base: The home page.
    :return: Same-site URLs whose path looks like one product's page.
    """
    parts = urlsplit(base)
    root = f"{parts.scheme}://{parts.netloc}"
    queue = _SITEMAP_LINE_RE.findall(await host.text(f"{root}/robots.txt")) or [f"{root}/sitemap.xml"]
    host_name = (parts.hostname or "").removeprefix("www.")
    found: list[str] = []
    read = 0
    while queue and read < MAX_SITEMAPS and len(found) < 50:
        text = await host.text(queue.pop(0))
        read += 1
        locs = [unescape(u) for u in _LOC_RE.findall(text)]
        if "<sitemapindex" in text[:2000].lower():
            queue = (
                sorted(locs, key=lambda u: ("product" not in u.lower(), "post" in u.lower()))[:MAX_SITEMAPS] + queue
            )
            continue
        for url in locs:
            try:
                loc = urlsplit(url)
                same = (loc.hostname or "").removeprefix("www.") == host_name
            except ValueError:
                continue
            if same and (product_score(loc.path) >= 3 or "/product" in loc.path):
                found.append(url)
    return found


async def _is_product(html: str, url: str) -> bool:
    facts, text = await asyncio.to_thread(parse_page, html, url)
    return is_product_page(html, facts, text)


async def collect_archived(archive: PoliteClient, entry: str, newest: str) -> Outcome:
    """
    A dead entry's newest archived home page, and a product page it links to when that was archived too.

    :param archive: The rate-limited client for the archive.
    :param entry: The entry.
    :param newest: The date to look back from, ``YYYYMMDD``.
    :return: ``dead-archived`` with the pages, or ``dead-no-archive``.
    """
    for url in start_urls(entry)[:1]:  # the archive finds a capture whichever scheme it was made with
        try:
            home = await fetch_closest(archive, newest, url)
        except WaybackUnavailableError:
            return Outcome(entry, "dead-no-archive", "archive_unavailable")
        if home is None:
            continue
        timestamp, original, html = home
        out = Outcome(entry, "dead-archived", pages=[Page("home", original, html, "wayback", timestamp)])
        for link in product_links(html, original)[:MAX_PRODUCT_TRIES]:
            try:
                found = await fetch_closest(archive, timestamp[:8], link)
            except WaybackUnavailableError:
                break
            if found is not None and await _is_product(found[2], found[1]):
                out.pages.append(Page("product", found[1], found[2], "wayback", found[0]))
                break
        return out
    return Outcome(entry, "dead-no-archive")


# ── Records ───────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Labelling:
    """What a list says about its pages."""

    label: Label | None
    level_bound: tuple[int, int] | None
    require_shop: bool


def to_records(
    outcome: Outcome, *, name: str, prefix: str, dataset: str, labelling: Labelling, first_seen: str, split: Split
) -> list[tuple[LabelRecord, str]]:
    """
    An entry's pages as corpus records.

    :param outcome: The entry's pages.
    :param name: The list's name.
    :param prefix: The page id prefix.
    :param dataset: The origin dataset.
    :param labelling: The list's label.
    :param first_seen: The snapshot the entry was first seen in.
    :param split: Its pinned split.
    :return: ``(record, html)`` per page.
    """
    home = next((p for p in outcome.pages if p.role == "home"), None)
    shop = home is not None and looks_like_shop(home.html)
    keep = shop or not labelling.require_shop
    out = []
    for page in outcome.pages:
        notes: dict[str, Any] = {
            "list": name,
            "entry": outcome.entry,
            "snapshot": first_seen,
            "role": page.role,
            "fetched": page.fetched,
            "status": outcome.status,
            "looks_like_shop": shop,
        }
        if page.capture:
            notes["capture"] = page.capture
        text = json.dumps(notes, sort_keys=True)
        record = LabelRecord(
            id=page_id(prefix, page.url),
            label=labelling.label if keep else None,
            label_source="dataset" if keep and labelling.label else None,
            prior_label=labelling.label,
            level_bound=labelling.level_bound if keep else None,
            page_type="storefront",
            source="wayback" if page.fetched == "wayback" else "live",
            origin_dataset=dataset,
            origin_url=page.url,
            origin_id=outcome.entry,
            collected_at=now_iso(),
            notes=text if keep else _DROPPED + text,
            split_pin=split,
            split=split,
        )
        out.append((record, page.html))
    return out


def read_status(path: Path) -> dict[str, list[str]]:
    """
    ``status.tsv``: per entry, its status, reason and page ids.

    :param path: The file.
    :return: ``{entry: row}``.
    """
    if not path.exists():
        return {}
    with path.open(newline="") as f:
        return {row[0]: row for row in csv.reader(f, delimiter="\t") if row and row[0] != "entry"}


def write_status(path: Path, rows: dict[str, list[str]]) -> None:
    """
    Write ``status.tsv``.

    :param path: The file.
    :param rows: ``{entry: [entry, first_seen, split, status, reason, home id, product id]}``.
    """
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["entry", "first_seen", "split", "status", "reason", "home_id", "product_id"])
        writer.writerows(rows[e] for e in sorted(rows))
    shutil.move(tmp, path)


class Run:
    """One ``collect`` run: the list's state and how pages are stored."""

    def __init__(self, corpus: Corpus, args: argparse.Namespace) -> None:
        """
        Read the list's snapshots and status; record the held-out sample on the first run.

        :param corpus: The corpus.
        :param args: The command line.
        """
        self.corpus = corpus
        self.args = args
        folder = corpus.root / LISTS / args.name
        index = json.loads((folder / "snapshots.json").read_text())
        if args.hold_out and "hold_out" not in index:
            base = read_list((folder / f"{index['base']}.txt").read_text())
            held = hold_out(base, args.hold_out, args.seed)
            index["hold_out"] = {"n": args.hold_out, "seed": args.seed, "entries": held}
            dump_json(folder / "snapshots.json", index)
        if args.pin_test:
            pinned = read_list(args.pin_test.read_text())
            index.setdefault("hold_out", {"n": 0, "seed": args.seed, "entries": []})["pinned"] = pinned
            dump_json(folder / "snapshots.json", index)
        self.entries = pins(index, folder)
        self.status_path = folder / "status.tsv"
        self.status = read_status(self.status_path)
        self.labelling = Labelling(args.label, _bound(args.level_bound), args.require_shop)
        self.hidden_path = corpus.root / "reports" / "hidden-ai-text" / f"{args.name}.jsonl"
        self.hidden_path.parent.mkdir(parents=True, exist_ok=True)
        self.semaphore = asyncio.Semaphore(args.concurrency)
        self.lock = asyncio.Lock()
        self.archive = PoliteClient(interval=args.pause)
        self.newest = args.archive_date or datetime.now(UTC).strftime("%Y%m%d")

    def records(self, outcome: Outcome, first_seen: str, split: Split) -> list[tuple[LabelRecord, str]]:
        """
        An outcome's pages as records of this list.

        :param outcome: The entry's pages.
        :param first_seen: The snapshot it was first seen in.
        :param split: Its pinned split.
        :return: ``(record, html)`` per page.
        """
        args = self.args
        return to_records(
            outcome,
            name=args.name,
            prefix=args.prefix,
            dataset=args.dataset,
            labelling=self.labelling,
            first_seen=first_seen,
            split=split,
        )

    async def store(self, entry: str, records: list[tuple[LabelRecord, str]], row: list[str]) -> None:
        """
        Store pages, their hidden-text matches and the entry's status row, under the run's lock.

        :param entry: The entry.
        :param records: Its pages.
        :param row: Its ``status.tsv`` row.
        """
        scans = [(r.id, hidden_text.scan(html)) for r, html in records]
        async with self.lock:
            if records:
                await asyncio.to_thread(self.corpus.add_many, records)
            with self.hidden_path.open("a") as f:
                for page_ident, matches in scans:
                    for match in hidden_text.as_rows(matches):
                        f.write(json.dumps({"id": page_ident, **match}, ensure_ascii=False) + "\n")
            self.status[entry] = row
            write_status(self.status_path, self.status)

    async def entry(self, entry: str) -> None:
        """
        Collect one entry: live, else archived.

        :param entry: The entry.
        """
        if is_email(entry):
            first_seen, split = self.entries[entry]
            await self.store(entry, [], [entry, first_seen, split, "not-a-site", "email", "", ""])
            return
        async with self.semaphore:
            try:
                if self.args.archive_only:
                    outcome = Outcome(entry, "dead", "ARCHIVE_ONLY")
                else:
                    outcome = await collect_live(Host(self.args.pause), entry)
                if outcome.status == "dead":
                    outcome = await collect_archived(self.archive, entry, self.newest)
            except Exception as exc:  # noqa: BLE001 - one bad site must not end the run
                outcome = Outcome(entry, "error", type(exc).__name__)
        first_seen, split = self.entries[entry]
        records = self.records(outcome, first_seen, split)
        ids = {p.role: r.id for p, (r, _) in zip(outcome.pages, records, strict=True)}
        row = [entry, first_seen, split, outcome.status, outcome.reason, ids.get("home", ""), ids.get("product", "")]
        await self.store(entry, records, row)
        logger.info("entry_done", status=outcome.status, pages=len(records))

    async def product(self, entry: str) -> None:
        """
        Look again for a live entry's product page, from its stored home page; the page shares its label.

        :param entry: The entry.
        """
        row = self.status[entry]
        home = self.corpus.labels()[row[5]]
        async with self.semaphore:
            try:
                page = await find_product(Host(self.args.pause), self.corpus.read_page(home.id), home.origin_url)
            except Exception:  # noqa: BLE001 - one bad site must not end the run
                page = None
        if page is None:
            return
        record, html = self.records(Outcome(entry, row[3], row[4], [page]), row[1], self.entries[entry][1])[0]
        notes = record.notes.removeprefix(_DROPPED)
        record = record.model_copy(
            update={
                "label": home.label,
                "label_source": home.label_source,
                "level_bound": home.level_bound,
                "notes": _DROPPED + notes if home.notes.startswith(_DROPPED) else notes,
            }
        )
        await self.store(entry, [(record, html)], [*row[:6], record.id])
        logger.info("product_found")


async def collect(corpus: Corpus, args: argparse.Namespace) -> dict[str, Any]:
    """
    Collect every entry not collected yet (and with ``--retry-products`` the live ones' missing product pages).

    :param corpus: The corpus.
    :param args: The command line.
    :return: The summary.
    """
    run = Run(corpus, args)
    status = run.status
    try:
        if args.retry_products:
            missing = [e for e, row in status.items() if row[3] == "live" and row[5] and not row[6]]
            await asyncio.gather(*(run.product(e) for e in missing[: args.limit]))
        todo = [e for e in run.entries if e not in status or (args.retry and status[e][3] != "live")]
        await asyncio.gather(*(run.entry(e) for e in todo[: args.limit]))
    finally:
        await run.archive.aclose()
    return summarise(corpus, args.name, args.dataset, status)


def summarise(corpus: Corpus, name: str, dataset: str, status: dict[str, list[str]]) -> dict[str, Any]:
    """
    A list's counts: entries by status and split, pages by label, pages with hidden text aimed at AI tools.

    :param corpus: The corpus.
    :param name: The list's name.
    :param dataset: Its origin dataset.
    :param status: ``status.tsv``'s rows.
    :return: The summary (also written to ``reports/<name>/summary.json``).
    """
    records = [r for r in corpus.labels().values() if r.origin_dataset == dataset]
    hidden_path = corpus.root / "reports" / "hidden-ai-text" / f"{name}.jsonl"
    rows = [json.loads(line) for line in hidden_path.read_text().splitlines()] if hidden_path.exists() else []
    current = {r.id for r in records}
    rows = [row for row in rows if row["id"] in current]
    aimed = {row["id"] for row in rows if row["aimed"]}
    summary = {
        "entries": len(status),
        "by_status": dict(Counter(row[3] for row in status.values())),
        "errors": dict(Counter(row[4] for row in status.values() if row[3] == "error")),
        "entries_by_split": dict(Counter(row[2] for row in status.values())),
        "pages": len(records),
        "pages_by_role": dict(Counter(json.loads(r.notes.removeprefix(_DROPPED))["role"] for r in records)),
        "pages_by_label": dict(
            Counter(
                r.label or (f"bound {r.level_bound[0]}-{r.level_bound[1]}" if r.level_bound else "none")
                for r in records
            )
        ),
        "pages_by_split": dict(Counter(str(r.split_pin) for r in records)),
        "hidden_text_pages_aimed_at_ai": len(aimed),
        "hidden_text_pages_mention_only": len({row["id"] for row in rows} - aimed),
    }
    out = corpus.root / "reports" / name
    out.mkdir(parents=True, exist_ok=True)
    dump_json(out / "summary.json", summary)
    return summary


def _bound(value: str | None) -> tuple[int, int] | None:
    if not value:
        return None
    low, high = (int(v) for v in value.split("-"))
    if not 0 <= low <= high <= 4:
        raise SystemExit(f"bad level bound {value!r}")
    return low, high


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot", help="store a dated list and record what is new since the base")
    snap.add_argument("--name", required=True)
    snap.add_argument("--date", default=datetime.now(UTC).date().isoformat())
    snap.add_argument("--from", dest="source", type=Path, required=True, help="the list, one entry per line")
    col = sub.add_parser("collect", help="fetch the entries not collected yet and store their pages")
    col.add_argument("--name", required=True)
    col.add_argument("--prefix", required=True, help="page id prefix")
    col.add_argument("--dataset", required=True, help="origin dataset")
    group = col.add_mutually_exclusive_group(required=True)
    group.add_argument("--label", choices=["legit", "junk", "scam"])
    group.add_argument("--level-bound", help="LOW-HIGH, e.g. 0-3: no label, only this bound on the level")
    col.add_argument("--hold-out", type=int, default=0, help="base entries pinned to test (once, recorded)")
    col.add_argument("--seed", type=int, default=2026)
    col.add_argument(
        "--pin-test",
        type=Path,
        default=None,
        help="a file of entries pinned to test besides the sample (e.g. shops already used for testing; recorded)",
    )
    col.add_argument("--require-shop", action="store_true", help="drop the label where the home isn't a shop")
    col.add_argument("--pause", type=float, default=3.0, help="seconds between two requests to one site")
    col.add_argument("--concurrency", type=int, default=8, help="sites at once")
    col.add_argument("--limit", type=int, default=None)
    col.add_argument("--retry", action="store_true", help="try entries that weren't live again")
    col.add_argument(
        "--archive-only",
        action="store_true",
        help="never fetch live: for sites taken down long ago, whose domains may hold someone else's site now",
    )
    col.add_argument(
        "--archive-date",
        default=None,
        help="YYYYMMDD: a dead entry's capture closest to this date (default today), e.g. when a warning was issued",
    )
    col.add_argument("--retry-products", action="store_true", help="look again for live entries' product pages")
    args = parser.parse_args()
    corpus = Corpus()
    folder = corpus.root / LISTS / args.name
    if args.command == "snapshot":
        index = add_snapshot(folder, args.date, args.source.read_text())
        logger.info(
            "snapshot",
            date=args.date,
            entries=index["snapshots"][args.date]["entries"],
            new=len(index["snapshots"][args.date]["new"]),
        )
        return
    logger.info("collect_done", **{k: str(v) for k, v in asyncio.run(collect(corpus, args)).items()})


if __name__ == "__main__":
    main()
