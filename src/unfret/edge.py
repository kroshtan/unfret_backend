"""
Whether a request reached us through Cloudflare, and Cloudflare's idea of the visitor's country.

Caddy passes the peer it saw on as ``X-Edge-Peer``; it is checked against Cloudflare's published ranges, vendored in
``cloudflare_ips.json`` (refreshed by ``scripts/update_cloudflare_ips.py``). Only the country is used; the visitor's
address is never stored or logged.
"""

import ipaddress
import json
from collections.abc import Mapping
from functools import cache
from pathlib import Path

_DATA = Path(__file__).resolve().parent


@cache
def _cloudflare() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    ranges = json.loads((_DATA / "cloudflare_ips.json").read_text())["ranges"]
    return [ipaddress.ip_network(r) for r in ranges]


def normalise_country(value: str | None) -> str | None:
    """
    A country as an upper-case ISO 3166 alpha-2 code (Greece's ``EL`` as ``GR``), or ``None`` if it isn't one.

    :param value: What the buyer or Cloudflare gave.
    :return: The code, or ``None``.
    """
    code = (value or "").strip().upper()
    if len(code) != 2 or not code.isascii() or not code.isalpha() or code in {"XX", "T1"}:
        return None  # Cloudflare uses XX for unknown and T1 for Tor
    return "GR" if code == "EL" else code


def edge_country(headers: Mapping[str, str]) -> str | None:
    """
    Cloudflare's idea of the visitor's country, if the request really came through Cloudflare.

    :param headers: The request headers (lower-case names).
    :return: The country code, or ``None`` (not via Cloudflare, or unknown).
    """
    try:
        peer = ipaddress.ip_address(headers.get("x-edge-peer", "").strip())
    except ValueError:
        return None
    if not any(peer in network for network in _cloudflare()):
        return None
    return normalise_country(headers.get("cf-ipcountry"))
