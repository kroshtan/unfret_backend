"""
What the engine's dev sweep (``make e2e``) shares: its settings, the fixture pages' addresses, and the privacy check.

The engine's sweep covers what shoppers' clients use (free quick and deep checks, the free pool, reports, public
pages). Passes, x402, top-ups and OAuth are the B2B service's; its own sweep covers them. Settings come from
``UNFRET_E2E_*`` environment variables (:meth:`E2EConfig.from_env`; README, "End-to-end sweep").
"""

import json
import os
import re
import secrets
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlsplit

DEV_URL = "https://dev.unfret.net"
PRODUCTION_HOST = "unfret.net"
# Fixture pages are served from the forge at an immutable commit, so the page a run checks can't change under it.
FORGE_RAW = "https://git.kroshtan.com/kroshtan/unfret_backend/raw/commit"
FIXTURES = "tests/fixtures/pages"
SSH_OPTIONS = ("-o", "BatchMode=yes", "-o", "UpdateHostKeys=no", "-o", "CheckHostIP=no")
# The dev containers on the server (config/deploy.dev.yml): Kamal labels the app's, the accessory has a fixed name.
DEV_APP_FILTER = (
    "--filter",
    "label=service=unfret",
    "--filter",
    "label=destination=dev",
    "--filter",
    "label=role=web",
)
DEV_DB_CONTAINER = "unfret-dev-db"


class E2EConfigError(RuntimeError):
    """A setting the sweep needs is missing or malformed."""


@dataclass(frozen=True)
class E2EConfig:
    """What the sweep runs against and with which (test-only) credentials."""

    base_url: str = DEV_URL
    expected_commit: str = ""
    fixture_ref: str = ""
    admin_token: str = field(default="", repr=False)
    internal_token: str = field(default="", repr=False)
    ssh_target: str = ""
    no_skip: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> E2EConfig:
        """
        Read the ``UNFRET_E2E_*`` settings.

        :param env: The environment (default: ``os.environ``).
        :return: The configuration.
        """
        env = os.environ if env is None else env

        def get(name: str, default: str = "") -> str:
            return env.get(f"UNFRET_E2E_{name}", "").strip() or default

        return cls(
            base_url=get("URL", DEV_URL).rstrip("/"),
            expected_commit=get("COMMIT"),
            fixture_ref=get("FIXTURE_REF"),
            admin_token=get("ADMIN_TOKEN"),
            internal_token=get("INTERNAL_TOKEN"),
            ssh_target=get("SSH"),
            no_skip=get("NO_SKIP") in {"1", "true", "yes"},
        )


def refuse_production(base_url: str) -> None:
    """
    Refuse to run against production: the sweep is for dev.

    :param base_url: The target.
    :raises E2EConfigError: For unfret.net.
    """
    if urlsplit(base_url).hostname == PRODUCTION_HOST:
        raise E2EConfigError("the sweep runs against dev only, never unfret.net")


def run_nonce() -> str:
    """
    A per-run marker for the fixture URLs, searched for in the logs and the database afterwards.

    :return: ``e2e`` and 24 hex digits.
    """
    return "e2e" + secrets.token_hex(12)


def fixture_url(ref: str, name: str, nonce: str, label: str) -> str:
    """
    A fixture page's URL at an immutable commit, unique to this run and this use of it.

    The marker goes in a query parameter that the listing key keeps (``e2e``; tracking parameters are dropped), so
    every use is a distinct page for the result cache and the x402 fast path.

    :param ref: The commit the fixtures are served from.
    :param name: The fixture's file name (in ``tests/fixtures/pages``).
    :param nonce: The run's marker.
    :param label: Which use of the page this is.
    :return: The URL.
    :raises E2EConfigError: If ``ref`` isn't a commit SHA.
    """
    if not re.fullmatch(r"[0-9a-f]{7,40}", ref):
        raise E2EConfigError(f"not a commit to serve the fixtures from: {ref!r}")
    return f"{FORGE_RAW}/{ref}/{FIXTURES}/{name}?e2e={nonce}-{quote(label)}"


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    """
    Server-sent events as ``(event, data)`` pairs.

    :param text: The stream's body.
    :return: The events in order.
    """
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        name, data = "message", []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if data:
            events.append((name, json.loads("\n".join(data))))
    return events


def ssh_command(target: str, *remote: str) -> list[str]:
    """
    An ssh invocation that never prompts and never rewrites known_hosts (Kamal's Net::SSH must keep accepting it).

    :param target: ``user@host``.
    :param remote: The remote command's words, each quoted for the remote shell.
    :return: The argv.
    :raises E2EConfigError: For a target that could be read as an option.
    """
    if not re.fullmatch(r"[A-Za-z0-9._][A-Za-z0-9._-]*@[A-Za-z0-9.-]+", target):
        raise E2EConfigError(f"UNFRET_E2E_SSH must read like user@host, not {target!r}")
    return ["ssh", *SSH_OPTIONS, target, "--", " ".join(shlex.quote(word) for word in remote)]


def nonce_hits(text: str, nonce: str) -> int:
    """
    How often the run's marker appears.

    :param text: Logs or a database dump.
    :param nonce: The marker.
    :return: The count.
    """
    return text.count(nonce)
