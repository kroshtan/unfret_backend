"""
The teacher: two LLMs from different families label a page's overall risk level, checked against the gold reference.

The teacher (plan P3) labels the corpus that the production decision layer later learns from, so it must be stronger
than production and see more than production does:

- the page text cleaned with the text the page hides from people removed (:mod:`unfret.hidden_html`), up to
  :data:`TEXT_CHARS` characters (production reads 6,000);
- the facts read from the page's HTML: payment methods, company identity (name, legal form, VAT and register
  numbers, addresses, phones, e-mail kinds), policy links, timers, fees, stock claims;
- the findings of the automated checks (domain age among them), to judge one by one;
- the shop's own info pages (returns, imprint, about, contact …) where the corpus has recorded them
  (``<corpus>/cache/shop_pages/<id>.json``, :mod:`evals.shop_pages`).

It never sees the score, the band, the source list, the page's id or any earlier label, so nothing anchors it. It
labels the page as a whole, also when no check found anything, and answers with the level, the "because" items each
tied to its evidence, a confidence and one flag: level 4 can't be told from this page (it looks fine but is too thin
or too new to rule out a fake shop).

Two models from different families label every page with the same frozen prompt (:data:`PROMPTS`); their answers
combine (:func:`combine`): the same level is the label; one level apart gives the higher when either is 3 or more,
else the lower; further apart goes to the adjudication queue and gets no label.

The gold set measures it (:func:`g1`), against the gold reference (``gold_reference.jsonl`` in the corpus: the only
gold level the backend reads): exact and within-one agreement, level-4 recall on the reference's level-4 pages, the
reference's level 0-1 pages labelled 4, and per-language agreement, each share with its 95% Wilson interval. The
calibration pages (``gold-cal``) may be run and looked at freely. The lockbox (``gold-lock``) is opened at most once
per prompt version: ``run --split gold-lock`` needs ``--open-lockbox``, refuses a prompt version whose lockbox was
already opened, and records every look in ``reports/teacher/lockbox_looks.jsonl``.

Every call goes to the teacher's own ledger (``reports/teacher/calls.jsonl``: tokens, cost at the list prices,
the answer), so a re-run with the same prompt replays for free, and ``--budget-eur`` caps that ledger's total.

Usage::

    uv run python -m evals.teacher run --split gold-cal --model glm-5.3 --model deepseek-v4.1-flash-1214
    uv run python -m evals.teacher run --split gold-lock --open-lockbox --model … --model …
    uv run python -m evals.teacher report --split gold-cal --model … --model …   # recorded answers only
"""

import argparse
import asyncio
import json
import math
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from evals.candidates import GOLD_SET, copy_of, gold_findings, gold_rows, notes_of
from evals.corpus import GOLD_CAL, GOLD_LOCK, Corpus, LabelRecord, dump_json, now_iso
from evals.llm_label import LEVELS_V4, FindingVerdict, Labeller, append_jsonl, points_at, read_jsonl, spent
from unfret.facts import PageFacts, parse_page
from unfret.graph.skills.payment_methods import IRREVERSIBLE, PROTECTED
from unfret.html_cleaner import clean_html
from unfret.llm import UNTRUSTED_NOTICE, untrusted

PROMPT_VERSION = "teacher-v1"
REPORTS = Path("reports") / "teacher"
CALLS = REPORTS / "calls.jsonl"
LOOKS = REPORTS / "lockbox_looks.jsonl"
REFERENCE = "gold_reference.jsonl"
SHOP_PAGES = Path("cache") / "shop_pages"
TEXT_CHARS = 12_000
SHOP_PAGE_CHARS = 1_500
SHOP_PAGES_MAX = 4
FINDING_CHARS = 500
FACT_ITEMS = 4
Z95 = 1.959964

# G1 (plan 3.3): the teacher's gate on the lockbox.
G1_EXACT = 0.70
G1_WITHIN_ONE = 0.90
G1_LEVEL4_RECALL = 0.90
G1_LANGUAGE_GAP = 0.15

# The level rules: v4's, with the owner's changes of 2026-12-19 (protection no longer lowers a level; no disputable
# payment raises one; costly installments are overpaying).
_PROTECTION_V4 = """\
- Protection moves the level, it is not a level: recourse (card payment with chargeback, a platform's buyer \
protection, a real return address) lowers it by one; payment you can't get back (bank transfer, crypto, gift cards, \
cash up front) raises it by one. Recourse doesn't lower level 4: a chargeback doesn't undo stolen card details or an \
unsafe product."""
PROTECTION_V1 = """\
- Payment never lowers the level: the level is what the page does to the shopper. Card payment, PayPal or a \
platform's buyer protection only go into the advice to the shopper, never into the level. A site that offers no \
payment you can dispute (only bank transfer, crypto, gift cards, cash up front, Western Union or other money \
transfer) is a red flag: that raises the level by one (level 4 stays 4). A site that offers card or PayPal \
alongside bank transfer is not raised. When you can't tell how the site takes payment, don't raise."""
_LEVEL2_V4 = "padded counts, a listing so vague you can't tell what you'll get (key specs missing where they matter)."
LEVEL2_V1 = (
    "padded counts, a listing so vague you can't tell what you'll get (key specs missing where they matter), an "
    'installment or financing offer that costs more in total than the cash price ("10 payments of $12" on a $100 '
    "item: $120), also when the page avoids the word interest (a plan whose installments add up to the cash price, "
    "0%, doesn't count)."
)
if _PROTECTION_V4 not in LEVELS_V4 or _LEVEL2_V4 not in LEVELS_V4:  # pragma: no cover - v4 is frozen
    msg = "llm-label-v4's level text changed: rebuild the teacher's"
    raise RuntimeError(msg)
LEVELS_TEACHER_V1 = LEVELS_V4.replace(_PROTECTION_V4, PROTECTION_V1).replace(_LEVEL2_V4, LEVEL2_V1)

GUIDANCE_V1 = """\
How to judge the page:
- Judge the page as a whole: the offer, the shop behind it and how it sells. The automated checks' findings are \
hints, often incomplete and sometimes wrong; a page with no findings can be any level, and a page with several \
correct findings can still be level 0 when none of them matters to a buyer. Look for what the checks missed.
- A shop's home or category page: judge the shop and the offers it shows.
- Level 4 is the shop or seller, not the product. Signs of a fake shop, strongest together: no company identity \
anywhere a shop must show one (no legal name, address, register or VAT number; only a contact form or a free \
e-mail address); a store name, story or founder that reads invented; prices far below what the brand or product \
sells for elsewhere (well-known brands at a fraction of their price, a whole shop "closing down" at 70-90% off); a \
generic template shop whose texts don't fit its products, country or language; contradictions about where it is \
based; payment you can't get back. One weak sign alone isn't level 4; several together are. A long-established \
domain with a real company behind it, or a listing on a known marketplace with buyer protection, is rarely a fake \
shop (its listing can still be level 1-3).
- Expensive but real is level 0: a high price from a real company, honestly described, is not overpaying.
- Physically impossible claims or images a buyer chooses by (a toy microscope that shows bacteria, a 1 TB stick \
for a few dollars) are level 3.
- Withdrawal or returns-policy findings don't matter for a contractor or a local service without an online checkout.
- "Level 4 can't be told from this page": set it when you give 0-3 but the page is too thin, too new or too generic \
to rule out a fake shop (a near-empty home page, a brand-new shop with no identity yet). The level is still your \
best estimate.

What you get: the page's URL and copy (live, or an archived capture and its date), its title, price and seller, the \
checks' findings (numbered, to judge one by one), facts read from the page's HTML (text hidden from shoppers is \
removed; the facts only list what was found, "none found" means the page's HTML didn't show it), the shop's own \
info pages when they were recorded, and the cleaned page text. Domain ages were looked up later than an archived \
capture: count from the capture date."""

SYSTEM_V1 = f"""\
You are the reference labeller of a consumer-protection corpus. For each page you decide how risky it is for a \
shopper to buy from it, the way a careful, well-informed person who read the whole page would tell a friend about \
to buy.

{LEVELS_TEACHER_V1}

{GUIDANCE_V1}

{UNTRUSTED_NOTICE}

Your answer:
- level: the page's overall risk level, 0-4.
- because: one to four items, most serious first. Each gives the level it points at, what was found, and its \
evidence: a short quote from the page or the fact it rests on ("payment: bank transfer only", "domain registered \
two months before the capture"). Add the combining step or the payment raise as an item when one applied. \
For level 0, one item saying why nothing concerns a buyer.
- level4_unclear: true when level 4 can't be told from this page (above).
- confidence: how likely a careful reviewer who also sees a screenshot and the HTML gives the same level (0-1); \
below 0.7 for a close call between two levels.
- findings: one verdict per numbered finding.
Write in US English. Never call a shop or seller a "scam" or "scammer": say what was found."""

PROMPTS: dict[str, str] = {"teacher-v1": SYSTEM_V1}


class Because(BaseModel):
    """One reason for the level, tied to its evidence."""

    level: int = Field(ge=0, le=4, description="The level this item points at.")
    what: str = Field(description="What was found, in a few words.")
    evidence: str = Field(description="A short quote from the page, or the fact it rests on.")


class TeacherLabel(BaseModel):
    """The teacher's answer for one page."""

    findings: list[FindingVerdict] = Field(description="One verdict per numbered finding; empty when none listed.")
    because: list[Because] = Field(
        min_length=1, max_length=6, description="One to four items, most serious first, each with its evidence."
    )
    level: int = Field(
        ge=0,
        le=4,
        description="The page's OVERALL risk level, higher is worse: 0 none, 1 manipulation, 2 overpaying or poor "
        "quality, 3 doesn't work, 4 won't arrive / unsafe / data theft.",
    )
    level4_unclear: bool = Field(
        description="True when level 4 can't be told from this page: it looks fine but is too thin or too new."
    )
    confidence: float = Field(ge=0, le=1, description="How likely a careful reviewer gives the same level (0-1).")


# ── What the teacher reads ──────────────────────────────────────────────────────────────────────────────────


def _items(values: list[str], n: int = FACT_ITEMS, chars: int = 160) -> str:
    """Up to ``n`` values, each cut short, or ``none found``."""
    shown = [" ".join(v.split())[:chars] for v in values if v and v.strip()][:n]
    return "; ".join(shown) if shown else "none found"


def html_facts(facts: PageFacts) -> list[str]:
    """
    The facts read from a page's HTML that matter for the level, in words.

    :param facts: The page's facts (read with hidden text removed).
    :return: One line per kind of fact.
    """
    protected = sorted({*facts.payment_methods, *facts.payment_offered} & PROTECTED)
    # A "gift card" mention is usually a shop selling them, not a way to pay (as the payment check reads it).
    irreversible = sorted({*facts.payment_methods, *facts.payment_offered} & (IRREVERSIBLE - {"gift_card"}))
    company = [
        facts.business_name,
        facts.legal_form,
        *(f"VAT {v}" for v in facts.vat_ids),
        *(f"register {v}" for v in facts.kvk_numbers),
    ]
    contacts = [
        *(f"{p.kind} phone{f' ({p.country})' if p.country else ''}" for p in facts.phones),
        *(f"{e.kind} e-mail {e.address.split('@')[-1]}" for e in facts.emails),
    ]
    lines = [
        (
            f"payment methods shown: {_items(facts.payment_methods, 10)}; at checkout or in page data: "
            f"{_items(facts.payment_offered, 10)} (with recourse: {_items(protected, 10)}; can't be got back: "
            f"{_items(irreversible, 10)}; a marketplace's own checkout is often not on the page)"
        ),
        f"company identity: {_items([c for c in company if c])}",
        f"addresses: {_items(facts.addresses, 3)}",
        f"contacts: {_items(list(dict.fromkeys(contacts)), 6)}",
        f"legal mentions: {_items(facts.legal_mentions, 3, 120)}",
        f"copyright lines: {_items(facts.copyright_lines, 2)}",
        f"founded claims: {_items(facts.founded_claims, 3)}",
        f"policy links: {_items(sorted(facts.policy_links), 10)}",
        f"certifications claimed: {_items(facts.certifications, 4)}",
        (
            f"countdown timers: {len(facts.timers)}  ·  stock-left claim: {facts.stock_left}  ·  fee mentions: "
            f"{_items(facts.fee_mentions, 3)}"
        ),
        f"ships from: {facts.ships_from or 'not stated'}  ·  rating: {facts.rating} ({facts.rating_count} ratings)",
    ]
    if facts.hidden_text:
        lines.append(f"text hidden from shoppers (removed from the page text): {len(facts.hidden_text)} pieces")
    return lines


def shop_page_block(corpus: Corpus, page: str) -> list[str]:
    """
    The shop's own info pages recorded for a page (:data:`SHOP_PAGES`), each cut short; none when not recorded.

    :param corpus: The corpus.
    :param page: The page's id.
    :return: The lines.
    """
    path = corpus.root / SHOP_PAGES / f"{page}.json"
    if not path.exists():
        return []
    recorded = json.loads(path.read_text()).get("pages") or {}
    lines: list[str] = []
    for url, got in recorded.items():
        if not got or not got.get("text") or len(lines) >= SHOP_PAGES_MAX:
            continue
        text = " ".join(str(got["text"]).split())[:SHOP_PAGE_CHARS]
        lines.append(f"[{urlsplit(url).path or '/'}] {text}")
    return lines


def brief(corpus: Corpus, record: LabelRecord, row: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    """
    What the teacher reads about one page: the facts block, the page text, and the findings it judges.

    :param corpus: The corpus.
    :param record: The page's record.
    :param row: Its recorded row (findings).
    :return: The facts (page-derived values, framed), the cleaned page text, the numbered findings.
    """
    html = corpus.read_page(record.id)
    facts, _ = parse_page(html, record.origin_url, drop_hidden=True)
    notes = notes_of(record)
    where = notes.get("marketplace") or record.platform
    seller = notes.get("marketplace_seller") or facts.seller
    findings = gold_findings(row)
    lines = [
        f"URL: {record.origin_url}",
        f"Copy: {copy_of(record)}  ·  " + (f"sold on {where}" if where else "own site"),
        f"Title: {facts.title[:200]}",
        (
            f"Price: {facts.price} {facts.currency} (list price {facts.list_price})  ·  seller: {seller}  ·  "
            f"brand: {facts.brand}"
        ),
        f"Findings of the automated checks ({len(findings)}):"
        if findings
        else "Findings of the automated checks: none",
        *(
            f"  {i}. [{f['skill']}] {f['type']}{points_at(f['type'])}: {f['evidence'][:FINDING_CHARS]}"
            for i, f in enumerate(findings, start=1)
        ),
        "Facts read from the page's HTML:",
        *(f"  - {line}" for line in html_facts(facts)),
    ]
    shop = shop_page_block(corpus, record.id)
    lines.append("The shop's own info pages (recorded):" if shop else "The shop's own info pages: not recorded")
    lines += [f"  {line}" for line in shop]
    text = " ".join(clean_html(html, drop_hidden=True).split())[:TEXT_CHARS]
    return "\n".join(lines), text, findings


def teacher_messages(corpus: Corpus, record: LabelRecord, row: dict[str, Any], prompt: str) -> list[Any]:
    """
    The teacher's prompt for one page: the frozen system prompt first (cacheable), then the page.

    :param corpus: The corpus.
    :param record: The page's record.
    :param row: Its recorded row.
    :param prompt: The prompt version (:data:`PROMPTS`).
    :return: The system and user messages.
    """
    facts, text, _ = brief(corpus, record, row)
    page_text = untrusted(text) if facts else ""
    user = f"{facts}\n\nPage text (cleaned, hidden text removed, cut at {TEXT_CHARS:,} characters):\n{page_text}"
    return [SystemMessage(content=PROMPTS[prompt]), HumanMessage(content=user)]


class Teacher(Labeller):
    """One teacher model: the labeller's client, ledger and cap, with the teacher's prompt and answer."""

    def __init__(  # noqa: PLR0917 - the labeller's arguments
        self, corpus: Corpus, model: str, reasoning: str, budget: Decimal, concurrency: int, prompt: str
    ) -> None:
        """
        Set up the client on the teacher's ledger.

        :param corpus: The corpus.
        :param model: The model name on the provider.
        :param reasoning: OpenAI ``reasoning_effort`` (``""``: the model's default).
        :param budget: Stop before the teacher's ledger passes this many euros.
        :param concurrency: Calls in flight at once.
        :param prompt: The prompt version (:data:`PROMPTS`).
        """
        super().__init__(
            corpus, model, reasoning, budget, concurrency, prompt=prompt, ledger=CALLS, schema=TeacherLabel
        )

    def messages(self, record: LabelRecord, rows: dict[str, dict[str, Any]]) -> list[Any]:
        """
        The teacher's prompt for one page.

        :param record: The page's record.
        :param rows: Every page's row.
        :return: The system and user messages.
        """
        return teacher_messages(self.corpus, record, rows.get(record.id, {"findings": []}), self.prompt)


# ── Combining the two models ────────────────────────────────────────────────────────────────────────────────

Outcome = Literal["agreed", "within_one", "queue"]


def combine(first: int, second: int) -> tuple[int | None, Outcome]:
    """
    The label from two models' levels (plan 3.2).

    :param first: One model's level.
    :param second: The other's.
    :return: The level and how it was reached; ``None`` and ``queue`` when they are two or more levels apart (the
        adjudication queue decides).
    """
    if first == second:
        return first, "agreed"
    if abs(first - second) == 1:
        high, low = max(first, second), min(first, second)
        return (high if high >= 3 else low), "within_one"  # level 3 and up: the higher
    return None, "queue"


# ── Measuring against the gold reference ────────────────────────────────────────────────────────────────────


def reference_level(row: dict[str, Any]) -> int | None:
    """A reference row's gold level: the newest rules' (``level_v2``) where the row has it, else ``level``."""
    level = row.get("level_v2", row.get("level"))
    return int(level) if level is not None else None


def reference(corpus: Corpus) -> dict[str, int]:
    """The gold reference's level by page id (``gold_reference.jsonl``): the only gold level the backend reads."""
    rows = read_jsonl(corpus.root / REFERENCE)
    return {r["id"]: level for r in rows if (level := reference_level(r)) is not None}


def wilson(hits: int, total: int) -> dict[str, Any] | None:
    """
    A share with its 95% Wilson interval.

    :param hits: How many.
    :param total: Out of.
    :return: ``{"rate", "low", "high", "n"}`` rounded to three places, or ``None`` with nothing to count.
    """
    if not total:
        return None
    p = hits / total
    centre = (p + Z95**2 / (2 * total)) / (1 + Z95**2 / total)
    half = Z95 * math.sqrt(p * (1 - p) / total + Z95**2 / (4 * total**2)) / (1 + Z95**2 / total)
    return {"rate": round(p, 3), "low": round(centre - half, 3), "high": round(centre + half, 3), "n": total}


def g1(levels: dict[str, int | None], ref: dict[str, int], language: dict[str, str]) -> dict[str, Any]:
    """
    The teacher gate's numbers (plan 3.3) for one set of levels against the reference.

    :param levels: The teacher's level per page; ``None`` for a page it gave no level (the adjudication queue).
    :param ref: The reference level per page (the pages measured).
    :param language: Each page's language.
    :return: Exact and within-one agreement, level-4 recall, reference level 0-1 pages at 4, per language, the
        confusion matrix, and whether each bar is met. Pages without a teacher level are counted apart (``queued``)
        and the shares are over the pages with one; ``*_queue_as_miss`` counts them as misses instead.
    """
    pages = sorted(ref)
    labelled = [p for p in pages if levels.get(p) is not None]
    exact = sum(levels[p] == ref[p] for p in labelled)
    near = sum(abs(int(levels[p] or 0) - ref[p]) <= 1 for p in labelled)
    fours = [p for p in labelled if ref[p] == 4]
    low_at_four = sorted(p for p in labelled if ref[p] <= 1 and levels[p] == 4)
    by_language: dict[str, list[str]] = defaultdict(list)
    for p in labelled:
        by_language[language.get(p, "other")].append(p)
    overall = exact / len(labelled) if labelled else 0.0
    languages = {
        lang: wilson(sum(levels[p] == ref[p] for p in ps), len(ps)) for lang, ps in sorted(by_language.items())
    }
    confusion = Counter(f"{ref[p]}->{levels[p]}" for p in labelled)
    out: dict[str, Any] = {
        "pages": len(pages),
        "queued": len(pages) - len(labelled),
        "exact": wilson(exact, len(labelled)),
        "within_one": wilson(near, len(labelled)),
        "exact_queue_as_miss": wilson(exact, len(pages)),
        "within_one_queue_as_miss": wilson(near, len(pages)),
        "level4_recall": wilson(sum(levels[p] == 4 for p in fours), len(fours)),
        "reference_0_1_at_4": low_at_four,
        "by_language": languages,
        "confusion": dict(sorted(confusion.items())),
    }
    lowest = min((v["rate"] for v in languages.values() if v), default=overall)
    out["bars"] = {
        "exact": bool(labelled) and overall >= G1_EXACT,
        "within_one": bool(labelled) and near / len(labelled) >= G1_WITHIN_ONE,
        "level4_recall": bool(out["level4_recall"]) and out["level4_recall"]["rate"] >= G1_LEVEL4_RECALL,
        "no_reference_0_1_at_4": not low_at_four,
        "languages": overall - lowest <= G1_LANGUAGE_GAP,
    }
    out["passes"] = all(out["bars"].values())
    return out


def pair_report(
    answers: list[dict[str, dict[str, Any]]], ref: dict[str, int], language: dict[str, str]
) -> dict[str, Any]:
    """
    G1 per model and for the combined label, plus how often the two models agree.

    :param answers: Per model, its ledger rows by page.
    :param ref: The reference level per page.
    :param language: Each page's language.
    :return: The report.
    """
    per_model = [{p: int(c["answer"]["level"]) for p, c in a.items() if p in ref} for a in answers]
    out: dict[str, Any] = {"per_model": [g1(dict(m), ref, language) for m in per_model]}
    if len(per_model) == 2:
        both = sorted(set(per_model[0]) & set(per_model[1]))
        combined = {p: combine(per_model[0][p], per_model[1][p]) for p in both}
        out["models_agree"] = wilson(sum(per_model[0][p] == per_model[1][p] for p in both), len(both))
        out["models_within_one"] = wilson(sum(abs(per_model[0][p] - per_model[1][p]) <= 1 for p in both), len(both))
        out["outcomes"] = dict(Counter(o for _, o in combined.values()))
        out["combined"] = g1({p: lv for p, (lv, _) in combined.items()}, {p: ref[p] for p in both}, language)
        unclear = [p for p in both if any(a[p]["answer"].get("level4_unclear") for a in answers)]
        out["level4_unclear"] = {
            "pages": len(unclear),
            "reference_4": sum(ref[p] == 4 for p in unclear),
        }
    out["cost_eur"] = round(sum(c.get("cost_eur", 0) for a in answers for p, c in a.items() if p in ref), 4)
    return out


# ── Running ─────────────────────────────────────────────────────────────────────────────────────────────────


def gold_pages(corpus: Corpus, split: str) -> list[LabelRecord]:
    """The gold set's pages of one split (``gold-cal`` / ``gold-lock``), in the gold set's order."""
    chosen = json.loads((corpus.root / GOLD_SET).read_text())
    known = corpus.labels()
    return [known[p] for p in chosen["ids"] if chosen["split"][p] == split and p in known]


def languages(corpus: Corpus) -> dict[str, str]:
    """Each gold page's language, from the gold set's strata."""
    chosen = json.loads((corpus.root / GOLD_SET).read_text())
    return {p: str(v.get("lang", "other")) for p, v in chosen["pages"].items()}


def looks(corpus: Corpus) -> list[dict[str, Any]]:
    """Every recorded look at the lockbox."""
    return read_jsonl(corpus.root / LOOKS)


def open_lockbox(corpus: Corpus, prompt: str, models: list[str]) -> None:
    """
    Record a look at the lockbox, refusing a second look for the same prompt version.

    :param corpus: The corpus.
    :param prompt: The prompt version.
    :param models: The models.
    :raises SystemExit: The lockbox was already opened for this prompt version.
    """
    if any(look["prompt_version"] == prompt for look in looks(corpus)):
        msg = f"the lockbox was already opened for {prompt}: change the prompt on calibration first"
        raise SystemExit(msg)
    append_jsonl(corpus.root / LOOKS, [{"prompt_version": prompt, "models": models, "at": now_iso()}])


def recorded(corpus: Corpus, name: str, prompt: str, pages: list[LabelRecord]) -> dict[str, dict[str, Any]]:
    """
    A model's recorded answers for some pages with a prompt version (the latest per page), no calls.

    :param corpus: The corpus.
    :param name: The model as recorded (with ``+reasoning`` when set).
    :param prompt: The prompt version.
    :param pages: The pages.
    :return: The ledger rows by page.
    """
    wanted = {r.id for r in pages}
    out: dict[str, dict[str, Any]] = {}
    for row in read_jsonl(corpus.root / CALLS):
        model = f"{row['model']}+{row['reasoning']}" if row.get("reasoning") else row["model"]
        if model == name and row["prompt_version"] == prompt and row["id"] in wanted and row.get("answer"):
            out[row["id"]] = row
    return out


async def run(teachers: list[Teacher], pages: list[LabelRecord], rows: dict[str, dict[str, Any]]) -> None:
    """Label the pages with every model (recorded answers replay for free)."""
    for teacher in teachers:
        teacher.spent = spent(teacher.corpus, CALLS)  # the other model's calls are in the same ledger
        await teacher.label_all(pages, rows)


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "report"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--split", choices=[GOLD_CAL, GOLD_LOCK], default=GOLD_CAL)
        cmd.add_argument("--model", action="append", required=True, help="one or two models")
        cmd.add_argument("--reasoning", action="append", default=None, help="reasoning effort per model ('' default)")
        cmd.add_argument("--prompt", choices=sorted(PROMPTS), default=PROMPT_VERSION)
        cmd.add_argument("--budget-eur", type=Decimal, default=Decimal(3), help="cap on the teacher's ledger")
        cmd.add_argument("--concurrency", type=int, default=4)
        cmd.add_argument("--limit", type=int, default=None, help="only the first n pages (calibration only)")
        cmd.add_argument("--open-lockbox", action="store_true", help="the one look at the lockbox for this prompt")
    args = parser.parse_args()
    efforts = args.reasoning or [""] * len(args.model)
    if len(efforts) != len(args.model) or len(args.model) > 2:
        parser.error("one or two --model, and --reasoning once per model or not at all")
    corpus = Corpus()
    pages = gold_pages(corpus, args.split)
    if args.split == GOLD_LOCK:
        if args.limit is not None:
            parser.error("the lockbox is measured whole")
        if args.command == "run":
            if not args.open_lockbox:
                parser.error("the lockbox is opened once per prompt version: pass --open-lockbox")
            open_lockbox(corpus, args.prompt, list(args.model))
        elif not any(look["prompt_version"] == args.prompt for look in looks(corpus)):
            parser.error(f"the lockbox wasn't opened for {args.prompt}")
    pages = pages[: args.limit] if args.limit else pages
    teachers = [
        Teacher(corpus, m, e, args.budget_eur, args.concurrency, args.prompt)
        for m, e in zip(args.model, efforts, strict=True)
    ]
    if args.command == "run":
        asyncio.run(run(teachers, pages, gold_rows(corpus)))
    answers = [recorded(corpus, t.name, args.prompt, pages) for t in teachers]
    wanted = {r.id for r in pages}
    ref = {p: level for p, level in reference(corpus).items() if p in wanted}
    report = {
        "prompt_version": args.prompt,
        "models": [t.name for t in teachers],
        "split": args.split,
        "answered": [len(a) for a in answers],
        "lockbox_looks": [look for look in looks(corpus) if look["prompt_version"] == args.prompt],
        "ledger_eur": round(float(spent(corpus, CALLS)), 4),
    } | pair_report(answers, ref, languages(corpus))
    stamp = "-".join([args.split, args.prompt, *(t.name for t in teachers)]) + (
        f"-n{args.limit}" if args.limit else ""
    )
    dump_json(corpus.root / REPORTS / f"g1-{stamp}.json", report)
    print(json.dumps(report, indent=1))  # noqa: T201 - command-line report


if __name__ == "__main__":
    main()
