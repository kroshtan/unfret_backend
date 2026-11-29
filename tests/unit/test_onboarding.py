"""
Onboarding: /welcome (opened once by the extension after installing) and the key hand-off from /checkout.

A new key shown on /checkout is posted to the page itself for the Unfret extension's content script (``handoff.js``);
links from the extension name a key's ID to top up (``?mode=topup&key_id=``), never the key itself.
"""

import json
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from unfret.config import settings
from unfret.main import app
from unfret.routes.pages import STATIC_DIR

KEY = "ufk_abcdefghij_" + "a" * 52


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _run(tmp_path: Path, body: str) -> Any:
    """
    Run ``body`` in node with ``handoff.js`` imported and a fake same-origin window; it prints JSON.

    :param tmp_path: Where to put the module.
    :param body: An async function body using ``handOffKey``, ``awaitConfirmation``, ``topupKeyId`` and
        ``makeWindow``.
    :return: What it printed, parsed.
    """
    module = tmp_path / "handoff.mjs"
    module.write_text((STATIC_DIR / "handoff.js").read_text())
    script = f"""
import {{ awaitConfirmation, handOffKey, topupKeyId }} from {json.dumps(module.as_uri())};
// A window that delivers posted messages to its listeners, and lets a test play the extension's content script.
function makeWindow(extension) {{
  const listeners = new Set();
  const win = {{
    location: {{ origin: "https://unfret.net" }},
    posted: [],
    addEventListener: (type, fn) => listeners.add(fn),
    removeEventListener: (type, fn) => listeners.delete(fn),
    deliver(data, {{ source = win, origin = "https://unfret.net" }} = {{}}) {{
      for (const fn of [...listeners]) fn({{ data, source, origin }});
    }},
    postMessage(data, targetOrigin) {{
      win.posted.push({{ data, targetOrigin }});
      setTimeout(() => extension?.(data, win), 5);
    }},
  }};
  return win;
}}
const out = await (async () => {{ {body} }})();
process.stdout.write(JSON.stringify(out));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True, timeout=30
    )
    return json.loads(result.stdout)


@pytest.mark.usefixtures("node")
def test_hand_off_signs_the_extension_in(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        f"""
        const win = makeWindow((data, w) => {{
          if (data.type === "unfret-key") w.deliver({{ type: "unfret-key-received", status: "signed-in" }});
        }});
        const status = await handOffKey({json.dumps(KEY)}, {{ win, waitMs: 500 }});
        return {{ status, posted: win.posted }};
        """,
    )
    assert out["status"] == "signed-in"
    # Only to this page's own origin, never "*"; the key goes out, nothing else.
    assert out["posted"] == [{"data": {"type": "unfret-key", "key": KEY}, "targetOrigin": "https://unfret.net"}]


@pytest.mark.usefixtures("node")
def test_hand_off_asks_again_only_to_replace(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        f"""
        const win = makeWindow((data, w) => {{
          if (data.type !== "unfret-key") return;
          w.deliver({{ type: "unfret-key-received", status: data.replace ? "signed-in" : "other-account" }});
        }});
        const first = await handOffKey({json.dumps(KEY)}, {{ win, waitMs: 500 }});
        const second = await handOffKey({json.dumps(KEY)}, {{ win, waitMs: 500, replace: true }});
        return {{ first, second, replace: win.posted.map((p) => p.data.replace ?? null) }};
        """,
    )
    assert out == {"first": "other-account", "second": "signed-in", "replace": [None, True]}


@pytest.mark.usefixtures("node")
def test_hand_off_ignores_answers_from_elsewhere(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        f"""
        const win = makeWindow((data, w) => {{
          if (data.type !== "unfret-key") return;
          w.deliver({{ type: "unfret-key-received", status: "signed-in" }}, {{ source: {{}} }}); // an iframe
          w.deliver({{ type: "unfret-key-received", status: "signed-in" }}, {{ origin: "https://evil.example" }});
          w.deliver({{ type: "unfret-key-received", status: "anything" }});
          w.deliver({{ type: "unfret-key-received" }});
          w.deliver("unfret-key-received");
          w.deliver(null);
        }});
        const ignored = await handOffKey({json.dumps(KEY)}, {{ win, waitMs: 200 }});
        const silent = await handOffKey({json.dumps(KEY)}, {{ win: makeWindow(null), waitMs: 50 }});
        const bad = makeWindow(null);
        const invalid = await handOffKey("ufk_not_a_key", {{ win: bad, waitMs: 50 }});
        return {{ ignored, silent, invalid, postedInvalid: bad.posted.length }};
        """,
    )
    assert out == {"ignored": "no-extension", "silent": "no-extension", "invalid": "invalid", "postedInvalid": 0}


@pytest.mark.usefixtures("node")
def test_top_up_links_name_a_key_id_only(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        """
        const ids = ["abcdefghij", "ABCDEFGHIJ", " abcdefghij ", "abcdefghi1", "abcdefghijk", "abc", "", KEY_ARG];
        return ids.map((id) => topupKeyId(new URLSearchParams({ key_id: id })))
          .concat([topupKeyId(new URLSearchParams("mode=topup"))]);
        """.replace("KEY_ARG", json.dumps(KEY)),
    )
    assert out == ["abcdefghij", "abcdefghij", "abcdefghij", None, None, None, None, None, None]


async def test_the_link_checker_offers_examples_starting_with_the_test_shop(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = (await client.get("/check")).text
    examples = page.split('<ul class="example-links">', 1)[1].split("</ul>", 1)[0]
    assert examples.count("<li>") == len(settings.check_examples)
    assert examples.index('data-example="/test-shop"') >= 0
    # Real links to the made-up shops (for a new tab, a screen reader or an agent); a plain click checks one here.
    for _, link in settings.check_examples:
        assert f'<a href="{link}" data-example="{link}">' in examples
    assert "<button" not in examples
    script = (STATIC_DIR / "check.js").read_text()
    assert "event.ctrlKey || event.metaKey" in script and "event.preventDefault();" in script
    monkeypatch.setattr(settings, "check_examples", [("A <b>shop</b>", '/x?a="1"'), ("Two", "/y"), ("Three", "/z")])
    page = (await client.get("/check")).text
    examples = page.split('<ul class="example-links">', 1)[1].split("</ul>", 1)[0]
    assert examples.count("<li>") == 3 and "A &lt;b&gt;shop&lt;/b&gt;" in examples and "&quot;1&quot;" in examples


def test_the_link_checker_runs_free_deep_checks_without_a_pass() -> None:
    script = (STATIC_DIR / "check.js").read_text()
    assert 'import { solve } from "./new-pass.js";' in script and "makePass" not in script
    assert 'getJson("/v1/analyze/challenge")' in script and "body.proof_of_work =" in script
    # A check goes with no Authorization; paused for the day: a quick check, saying why, with /donate.
    assert 'headers: { "Content-Type": "application/json", Accept: "text/event-stream" }' in script
    assert "Bearer" not in script
    assert 'run(link, "quick", abort, work ? "paused" : "none")' in script
    assert 'error.code === "FREE_CHECKS_PAUSED"' in script
    assert '<a id="buy-card" class="button primary" href="/donate">' in (STATIC_DIR / "check.html").read_text()


def _run_welcome(tmp_path: Path, body: str) -> Any:
    """
    Run ``body`` in node with ``welcome.js`` and a fake same-origin window.

    :param tmp_path: Where to put the modules.
    :param body: An async function body using ``askFreeChecks``, ``nextWelcome``, ``makeWindow`` and ``makeStorage``.
    :return: What it printed, parsed.
    """
    for name in ("welcome.js",):
        (tmp_path / name).write_text((STATIC_DIR / name).read_text())
    script = f"""
import {{ askFreeChecks, nextWelcome }} from {json.dumps((tmp_path / "welcome.js").as_uri())};
// A window that delivers posted messages to its listeners; `extension` plays the extension's content script.
function makeWindow(extension, search = "") {{
  const listeners = new Set();
  const win = {{
    location: {{
      origin: "https://unfret.net", search, replaced: [], replace: (path) => win.location.replaced.push(path),
    }},
    posted: [],
    addEventListener: (type, fn) => listeners.add(fn),
    deliver(data, {{ source = win, origin = "https://unfret.net" }} = {{}}) {{
      for (const fn of [...listeners]) fn({{ data, source, origin }});
    }},
    postMessage(data, targetOrigin) {{
      win.posted.push({{ data, targetOrigin }});
      setTimeout(() => extension?.(data, win), 5);
    }},
  }};
  return win;
}}
function makeStorage(items = {{}}) {{
  return {{ items, getItem: (k) => items[k] ?? null, setItem: (k, v) => {{ items[k] = String(v); }} }};
}}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const out = await (async () => {{ {body} }})();
process.stdout.write(JSON.stringify(out));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True, timeout=30
    )
    return json.loads(result.stdout)
