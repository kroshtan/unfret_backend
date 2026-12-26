"""
Data add-on: whose code a page loads, and whether that company is a registered data broker.

Two sources, both usable commercially:

- **Unfret's own list of well-known tracking hosts** (:data:`HOSTS`, below; AGPL-3.0 with the rest of the code): which
  company serves a script or pixel host and what for (advertising, analytics, session recording, social media). Each
  entry is a plain fact from the company's own documentation (the host its tag loads from), written here by hand. No
  third-party block list is copied: EasyPrivacy is GPL / CC BY-SA, DuckDuckGo Tracker Radar, Disconnect's list and
  Ghostery's TrackerDB are non-commercial.
- **The California Data Broker Registry** (California Privacy Protection Agency; public domain under the State of
  California's conditions of use), a local copy (``brokers_index.json.gz``, ``make addons-data``): each registered
  broker's name and website domain. A host matches when its registrable domain is a broker's website domain, or when
  :data:`HOSTS` says it belongs to a company whose website domain is. Being on the registry is the company's own legal
  registration as a business that sells or shares personal data of people it has no direct relationship with.

Only the hosts the page's own markup loads are read: its scripts (``PageFacts.script_srcs``) and the images, frames and
stylesheets it loads from elsewhere (``external_refs`` without a path; a ref with a path is a link, which loads
nothing). A tag injected
later by a script (a tag manager) shows only in the page the extension reads after it ran.
"""

import gzip
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from unfret.facts import PageFacts
from unfret.price_store import registrable_domain

Category = Literal["advertising", "analytics", "session_recording", "social"]

INDEX_PATH = Path(__file__).with_name("brokers_index.json.gz")
REGISTRY_NAME = "California Data Broker Registry"
REGISTRY_URL = "https://cppa.ca.gov/data_broker_registry/"


@dataclass(frozen=True)
class Host:
    """Who serves a tracking host, and what for."""

    company: str
    category: Category
    domain: str  # the company's own website domain (what a registry lists)


# Host (or a parent domain of it) → who serves it. Unfret's own list, from each company's tag documentation.
HOSTS: dict[str, Host] = {
    # Advertising
    "doubleclick.net": Host("Google", "advertising", "google.com"),
    "googleadservices.com": Host("Google", "advertising", "google.com"),
    "googlesyndication.com": Host("Google", "advertising", "google.com"),
    "connect.facebook.net": Host("Meta", "advertising", "meta.com"),
    "facebook.com/tr": Host("Meta", "advertising", "meta.com"),
    "analytics.tiktok.com": Host("TikTok", "advertising", "tiktok.com"),
    "ct.pinterest.com": Host("Pinterest", "advertising", "pinterest.com"),
    "s.pinimg.com": Host("Pinterest", "advertising", "pinterest.com"),
    "sc-static.net": Host("Snap", "advertising", "snap.com"),
    "snap.licdn.com": Host("LinkedIn", "advertising", "linkedin.com"),
    "px.ads.linkedin.com": Host("LinkedIn", "advertising", "linkedin.com"),
    "static.ads-twitter.com": Host("X", "advertising", "x.com"),
    "bat.bing.com": Host("Microsoft", "advertising", "microsoft.com"),
    "criteo.com": Host("Criteo", "advertising", "criteo.com"),
    "criteo.net": Host("Criteo", "advertising", "criteo.com"),
    "adsrvr.org": Host("The Trade Desk", "advertising", "thetradedesk.com"),
    "rlcdn.com": Host("LiveRamp", "advertising", "liveramp.com"),
    "pippio.com": Host("LiveRamp", "advertising", "liveramp.com"),
    "id5-sync.com": Host("ID5", "advertising", "id5.io"),
    "pubmatic.com": Host("PubMatic", "advertising", "pubmatic.com"),
    "rubiconproject.com": Host("Magnite", "advertising", "magnite.com"),
    "taboola.com": Host("Taboola", "advertising", "taboola.com"),
    "outbrain.com": Host("Outbrain", "advertising", "outbrain.com"),
    "adnxs.com": Host("Microsoft Xandr", "advertising", "microsoft.com"),
    "amazon-adsystem.com": Host("Amazon", "advertising", "amazon.com"),
    "quantserve.com": Host("Quantcast", "advertising", "quantcast.com"),
    "crwdcntrl.net": Host("Lotame", "advertising", "lotame.com"),
    "tapad.com": Host("Tapad", "advertising", "tapad.com"),
    "agkn.com": Host("TransUnion", "advertising", "transunion.com"),
    "bluekai.com": Host("Oracle", "advertising", "oracle.com"),
    "exelator.com": Host("Nielsen", "advertising", "nielsen.com"),
    "rfihub.com": Host("Zeta Global", "advertising", "zetaglobal.com"),
    "awin1.com": Host("Awin", "advertising", "awin.com"),
    "klaviyo.com": Host("Klaviyo", "advertising", "klaviyo.com"),
    # Analytics
    "google-analytics.com": Host("Google", "analytics", "google.com"),
    "googletagmanager.com": Host("Google", "analytics", "google.com"),
    "scorecardresearch.com": Host("Comscore", "analytics", "comscore.com"),
    "segment.com": Host("Twilio Segment", "analytics", "segment.com"),
    "cdn.segment.com": Host("Twilio Segment", "analytics", "segment.com"),
    "mixpanel.com": Host("Mixpanel", "analytics", "mixpanel.com"),
    "amplitude.com": Host("Amplitude", "analytics", "amplitude.com"),
    "heapanalytics.com": Host("Heap", "analytics", "heap.io"),
    # Session recording (every click, scroll and keystroke on the page)
    "hotjar.com": Host("Hotjar", "session_recording", "hotjar.com"),
    "clarity.ms": Host("Microsoft Clarity", "session_recording", "microsoft.com"),
    "fullstory.com": Host("FullStory", "session_recording", "fullstory.com"),
    "mouseflow.com": Host("Mouseflow", "session_recording", "mouseflow.com"),
    "luckyorange.com": Host("Lucky Orange", "session_recording", "luckyorange.com"),
    "smartlook.com": Host("Smartlook", "session_recording", "smartlook.com"),
    "contentsquare.net": Host("Contentsquare", "session_recording", "contentsquare.com"),
    # Social
    "platform.twitter.com": Host("X", "social", "x.com"),
    "addthis.com": Host("Oracle AddThis", "social", "oracle.com"),
    "sharethis.com": Host("ShareThis", "social", "sharethis.com"),
}

CATEGORY_WORDS: dict[Category, str] = {
    "advertising": "advertising",
    "analytics": "analytics",
    "session_recording": "session recording (it records clicks, scrolling and typing on the page)",
    "social": "social media",
}


@dataclass(frozen=True)
class Brokers:
    """The registered data brokers by website domain."""

    by_domain: dict[str, str]
    updated: str


@cache
def brokers(path: Path = INDEX_PATH) -> Brokers:
    """
    The vendored registry copy, loaded once per process.

    :param path: The index file.
    :return: The brokers (none when the file is missing).
    """
    if not path.exists():
        return Brokers({}, "")
    data = json.loads(gzip.decompress(path.read_bytes()))
    return Brokers({str(d): str(n) for d, n in data.get("brokers", [])}, str(data.get("updated", "")))


def _host_and_path(ref: str) -> tuple[str, str]:
    text = ref.strip().lower()
    if text.startswith("//"):
        text = "https:" + text
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    return (parts.hostname or "").removeprefix("www."), parts.path


def known(ref: str) -> Host | None:
    """
    Who serves a script, pixel or frame address, from :data:`HOSTS`.

    :param ref: An address or a host (with or without a path).
    :return: The entry for the host or its nearest listed parent domain, or ``None``.
    """
    host, path = _host_and_path(ref)
    if not host:
        return None
    if (entry := HOSTS.get(f"{host}{path[:3]}")) is not None:  # "facebook.com/tr"
        return entry
    labels = host.split(".")
    for i in range(len(labels) - 1):
        if (entry := HOSTS.get(".".join(labels[i:]))) is not None and "/" not in ".".join(labels[i:]):
            return entry
    return None


@dataclass(frozen=True)
class Seen:
    """A company whose code the page loads."""

    company: str
    category: Category | None
    host: str
    broker: str  # the registry's name for it, when it is a registered data broker


def seen(facts: PageFacts) -> list[Seen]:
    """
    The tracking companies and registered data brokers whose code the page loads, one per company.

    :param facts: The page facts (``script_srcs``, ``external_refs``, ``url``).
    :return: The companies, brokers first.
    """
    own = registrable_domain(_host_and_path(facts.url)[0]) if facts.url else ""
    index = brokers()
    out: dict[str, Seen] = {}
    loaded = [r for r in facts.external_refs if "/" not in r.split("://")[-1].strip("/")]  # links have a path
    for ref in [*facts.script_srcs, *loaded]:
        host, _ = _host_and_path(ref)
        if not host or "." not in host:
            continue
        domain = registrable_domain(host)
        if domain == own:
            continue
        entry = known(ref)
        broker = index.by_domain.get(entry.domain if entry else domain, "") or index.by_domain.get(domain, "")
        if entry is None and not broker:
            continue
        company = entry.company if entry else broker
        if company in out and (out[company].broker or not broker):
            continue
        out[company] = Seen(company, entry.category if entry else None, host, broker)
    return sorted(out.values(), key=lambda s: (not s.broker, s.company))
