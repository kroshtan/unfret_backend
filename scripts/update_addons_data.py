#!/usr/bin/env python3
"""
Refresh the vendored registry copies of the optional add-ons (:mod:`unfret.addons`).

Three compact local copies, so a check asks no one about the page:

- ``src/unfret/addons/ecolabel_index.json.gz``: the **EU Ecolabel** catalogue (ECAT), from the Commission's open data
  export (data.europa.eu dataset ``eu-ecolabel-products``, licence **CC BY 4.0**, publisher: the European Commission,
  DG Environment). Kept: each licence number with its product group, licence holder, country and expiry, and every
  product barcode (EAN-13, GTIN-8/12/14 with a valid check digit) with its licence number. No product names beyond a
  short one per barcode, no VAT numbers.
- ``src/unfret/addons/entities_index.json.gz``: two US government lists of **entities** (never people): the **UFLPA
  Entity List** (Department of Homeland Security, the page at :data:`UFLPA_URL`; a US government work, public
  domain) with each entity's effective date, and the **OFAC SDN list** (Treasury, :data:`SDN_URL` and its aliases
  :data:`ALT_URL`; public domain), entities only, with their sanctions programmes. Names and aliases only.
- ``src/unfret/addons/brokers_index.json.gz``: the **California Data Broker Registry** (California Privacy Protection
  Agency, :data:`BROKERS_URL`; public domain under the State of California's conditions of use): each registered
  broker's name and the registrable domain of its primary website. Nothing else from the registration.

Left out, with why (``docs/addons.md``): the EU consolidated sanctions list (its files now need an
EU Login account) and the UN Security Council list (its terms of use are not confirmed for commercial reuse).

Usage:
    uv run scripts/update_addons_data.py           # rewrite both files (review the diff, then commit)
    uv run scripts/update_addons_data.py --check   # exit 1 when a copy is more than --max-age-days old
    uv run scripts/update_addons_data.py --cache DIR   # keep the downloads in DIR (re-runs read them from there)
"""

import argparse
import csv
import gzip
import html
import io
import json
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "unfret" / "addons"
ECOLABEL_URL = "https://publicstorage.data.env.service.ec.europa.eu/ecolabel/exports/most-recent-export.csv"
UFLPA_URL = "https://www.dhs.gov/uflpa-entity-list"
SDN_URL = "https://www.treasury.gov/ofac/downloads/sdn.csv"
ALT_URL = "https://www.treasury.gov/ofac/downloads/alt.csv"
BROKERS_URL = "https://cppa.ca.gov/data_broker_registry/registry.csv"
SOURCES: dict[str, dict[str, str]] = {
    "ecolabel": {
        "name": "EU Ecolabel catalogue (ECAT)",
        "url": ECOLABEL_URL,
        "dataset": "https://data.europa.eu/data/datasets/eu-ecolabel-products",
        "licence": "CC BY 4.0",
        "publisher": "European Commission, Directorate-General for Environment",
    },
    "uflpa": {
        "name": "UFLPA Entity List",
        "url": UFLPA_URL,
        "licence": "US government work (public domain, 17 U.S.C. 105)",
        "publisher": "US Department of Homeland Security, Forced Labor Enforcement Task Force",
    },
    "ofac_sdn": {
        "name": "OFAC Specially Designated Nationals (SDN) list",
        "url": SDN_URL,
        "licence": "US government work (public domain, 17 U.S.C. 105)",
        "publisher": "US Department of the Treasury, Office of Foreign Assets Control",
    },
    "ca_brokers": {
        "name": "California Data Broker Registry",
        "url": BROKERS_URL,
        "page": "https://cppa.ca.gov/data_broker_registry/",
        "licence": "Public domain (State of California conditions of use, https://www.ca.gov/legal/conditions-of-use/)",
        "publisher": "California Privacy Protection Agency (CalPrivacy)",
    },
}
# Hosts that serve many unrelated sites: a broker's "website" there names no domain of its own.
_SHARED_HOSTS = frozenset(
    {"google.com", "linkedin.com", "facebook.com", "wix.com", "wixsite.com", "squarespace.com", "github.io",
     "wordpress.com", "godaddysites.com", "weebly.com", "carrd.co", "notion.site", "webflow.io", "sites.google.com"}
)  # fmt: skip
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; Unfret registry importer; +https://unfret.net)"}
_GTIN_TYPES = {"EAN13", "GTIN14", "GTIN8", "GTIN12", "EAN8", "UPC"}
_ALIAS_LEAD_RE = re.compile(
    r"^(?:and\s+)?(?:(?:also|formerly)\s+known\s+as|including\s+\w+\s+alias(?:es)?|and\s+\w+\s+alias(?:es)?|"
    r"\w+\s+alias(?:es)?|a\.k\.a\.|f\.k\.a\.)\s*:?\s*",
    re.IGNORECASE,
)
_ALIAS_OPEN_RE = re.compile(
    r"\s*\((?=(?:and\s+)?(?:also\s+known|formerly\s+known|including|\w+\s+alias))", re.IGNORECASE
)
_TRAILING_RE = re.compile(r"\s+and\s+(?:its\s+)?(?:subsidiaries|subordinate.*)$", re.IGNORECASE)


def valid_gtin(digits: str) -> bool:
    """
    Whether a string is a GTIN-8/12/13/14 with a correct check digit (as :func:`unfret.price_store.valid_gtin`).

    :param digits: The candidate.
    :return: ``True`` for a valid GTIN.
    """
    if not digits.isdigit() or len(digits) not in {8, 12, 13, 14}:
        return False
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits[:-1])))
    return (10 - total % 10) % 10 == int(digits[-1])


def _get(url: str, cache: Path | None, name: str) -> bytes:
    if cache is not None and (cache / name).exists():
        return (cache / name).read_bytes()
    with httpx.Client(headers=_HEADERS, follow_redirects=True, timeout=120) as client:
        response = client.get(url)
        response.raise_for_status()
        body = response.content
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / name).write_bytes(body)
    return body


def ecolabel(raw: bytes, today: str) -> dict[str, Any]:
    """
    The Ecolabel copy: licences and barcodes.

    :param raw: The ECAT CSV export (semicolon-separated, UTF-8 with a BOM).
    :param today: The copy's date.
    :return: The index document.
    """
    csv.field_size_limit(10**8)
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")
    licences: dict[str, list[Any]] = {}
    by_gtin: dict[str, list[str]] = {}
    extract = ""
    for row in rows:
        number = (row.get("licence_number") or "").strip().upper()
        if not number:
            continue
        extract = row.get("extract_date") or extract
        entry = licences.setdefault(
            number,
            [
                (row.get("group_name") or "")[:120],
                (row.get("company_name") or "")[:120],
                (row.get("company_country") or "")[:40],
                (row.get("expiration_date") or "")[:10],
                0,
            ],
        )
        entry[4] += 1
        code = re.sub(r"\D", "", row.get("code_value") or "")
        if (row.get("code_type") or "").strip().upper() in _GTIN_TYPES and valid_gtin(code):
            by_gtin[code.zfill(14)] = [number, (row.get("product_or_service_name") or "")[:80]]
    return {
        "updated": extract or today,
        "source": SOURCES["ecolabel"],
        "licences": dict(sorted(licences.items())),
        "by_gtin": dict(sorted(by_gtin.items())),
    }


def _us_date(text: str) -> str:
    try:
        return datetime.strptime(text.strip(), "%B %d, %Y").date().isoformat()
    except ValueError:
        return ""


def uflpa_names(cell: str) -> list[str]:
    """
    A UFLPA list entry's name and aliases.

    :param cell: E.g. ``"Acme Trading Co., Ltd. (also known as Acme Trade; and Acme Co.)"``.
    :return: The name first, then each alias.
    """
    text = re.sub(r"\s+", " ", cell).strip()
    opening = _ALIAS_OPEN_RE.search(text)
    main = text[: opening.start()] if opening else text
    names = [_TRAILING_RE.sub("", main.strip()).strip()]
    if opening:
        depth, inner_chars = 1, []
        for char in text[opening.end() :]:
            depth += {"(": 1, ")": -1}.get(char, 0)
            if depth == 0:
                break
            inner_chars.append(char)
        inner = _ALIAS_LEAD_RE.sub("", "".join(inner_chars))
        for part in re.split(r";\s*", inner):
            alias = _TRAILING_RE.sub("", _ALIAS_LEAD_RE.sub("", part.strip())).strip(" .,")
            alias = re.sub(r"^and\s+", "", alias, flags=re.IGNORECASE)
            if alias and len(alias) > 3:
                names.append(alias)
    return [n for n in dict.fromkeys(names) if n]


def uflpa(raw: bytes) -> list[list[Any]]:
    """
    The UFLPA Entity List's entities.

    :param raw: The DHS page.
    :return: ``[list, names, date, programme]`` rows.
    """
    page = raw.decode("utf-8", "replace")
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.DOTALL):
        cells = [html.unescape(re.sub(r"<[^>]+>", " ", c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)]
        if len(cells) < 2 or not (when := _us_date(re.sub(r"\s+", " ", cells[1]))):
            continue
        rows.append(["uflpa", uflpa_names(cells[0]), when, ""])
    return rows


def sdn(raw: bytes, alt: bytes) -> list[list[Any]]:
    """
    The SDN list's entities (not people, vessels or aircraft), with their aliases.

    :param raw: ``sdn.csv`` (no header: number, name, type, programme, …; type ``-0-`` is an entity).
    :param alt: ``alt.csv`` (number, alias number, kind, alias, remarks).
    :return: ``[list, names, date, programme]`` rows (the list gives no designation date: the copy's date stands).
    """
    aliases: dict[str, list[str]] = {}
    for row in csv.reader(io.StringIO(alt.decode("latin-1"))):
        if len(row) >= 4 and row[3].strip() and row[3].strip() != "-0-":
            aliases.setdefault(row[0].strip(), []).append(row[3].strip())
    rows = []
    for row in csv.reader(io.StringIO(raw.decode("latin-1"))):
        if len(row) < 4 or row[2].strip() != "-0-":
            continue
        names = [row[1].strip(), *aliases.get(row[0].strip(), [])]
        rows.append(["ofac_sdn", list(dict.fromkeys(names)), "", row[3].strip()[:60]])
    return rows


def brokers(raw: bytes) -> list[list[str]]:
    """
    The registered data brokers: ``[domain, name]`` per broker with a website of its own.

    :param raw: The registry's CSV.
    :return: The rows, sorted by domain.
    """
    from unfret.price_store import registrable_domain  # noqa: PLC0415 - the package is only needed here

    rows: dict[str, str] = {}
    for row in csv.reader(io.StringIO(raw.decode("utf-8-sig", "replace"))):
        if len(row) < 4 or not row[1].strip() or row[0].strip().lower().startswith("broker"):
            continue
        site = re.sub(r"^[a-z]+://", "", row[3].strip().lower()).split("/")[0].split("?")[0].strip(" .")
        if "." not in site or "@" in site or " " in site:
            continue
        domain = registrable_domain(site)
        if domain in _SHARED_HOSTS or site in _SHARED_HOSTS:
            continue
        rows.setdefault(domain, re.sub(r"\s+", " ", row[1]).strip()[:120])
    return sorted([d, n] for d, n in rows.items())


def write(path: Path, data: dict[str, Any]) -> None:
    """
    Write an index file, gzipped, stable across runs with the same input.

    :param path: The file.
    :param data: The document.
    """
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(body, mtime=0))


def _age_days(path: Path) -> int | None:
    if not path.exists():
        return None
    updated = str(json.loads(gzip.decompress(path.read_bytes())).get("updated", ""))
    try:
        return (date.today() - date.fromisoformat(updated[:10])).days
    except ValueError:
        return None


def main() -> int:
    """
    Rewrite or check the copies.

    :return: The exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when a copy is older than --max-age-days")
    parser.add_argument("--max-age-days", type=int, default=35)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    files = [OUT / "ecolabel_index.json.gz", OUT / "entities_index.json.gz", OUT / "brokers_index.json.gz"]
    if args.check:
        stale = [(f.name, age) for f in files if (age := _age_days(f)) is None or age > args.max_age_days]
        for name, age in stale:
            print(f"{name}: {'missing' if age is None else f'{age} days old'}; run make addons-data and commit")
        return 1 if stale else 0
    today = datetime.now(UTC).date().isoformat()
    eco = ecolabel(_get(ECOLABEL_URL, args.cache, "ecolabel.csv"), today)
    write(files[0], eco)
    print(f"ecolabel: {len(eco['licences'])} licences, {len(eco['by_gtin'])} barcodes")
    entities = uflpa(_get(UFLPA_URL, args.cache, "uflpa.html"))
    print(f"uflpa: {len(entities)} entities")
    if len(entities) < 50:
        print("uflpa: the page's table changed (fewer than 50 entities); not written")
        return 1
    sanctioned = sdn(_get(SDN_URL, args.cache, "sdn.csv"), _get(ALT_URL, args.cache, "alt.csv"))
    print(f"ofac_sdn: {len(sanctioned)} entities")
    write(
        files[1],
        {
            "updated": today,
            "sources": {k: SOURCES[k] for k in ("uflpa", "ofac_sdn")},
            "entities": entities + sanctioned,
        },
    )
    registered = brokers(_get(BROKERS_URL, args.cache, "ca_brokers.csv"))
    print(f"ca_brokers: {len(registered)} brokers")
    if len(registered) < 100:
        print("ca_brokers: the registry's file changed (fewer than 100 brokers); not written")
        return 1
    write(files[2], {"updated": today, "sources": {"ca_brokers": SOURCES["ca_brokers"]}, "brokers": registered})
    return 0


if __name__ == "__main__":
    sys.exit(main())
