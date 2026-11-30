# ruff: noqa: T201, D103, C901, PLR0912 - an experiment script that prints its tables (branch only, not for main)
# mypy: ignore-errors
"""
Options for weak level-4 findings, measured on replayed rows (no LLM calls): what each does to the band's levels.

Experiment only (Floris to pick): each option patches :func:`unfret.levels.backed` or the strength table for the
duration of one measurement; nothing here changes what the service runs.

- A (k): k or more weak level-4 findings from different evidence sources back each other.
- B (k): A, plus on ads and services (no scorer) a platform signal and a strong finding of any level back them.
- C: ``p2p_little_known`` and ``unproven_profile`` strong.
- D (k): A and B together (B already holds A, so D equals B; kept so the table answers as asked).
- E (k): B and C together.
- C2: only ``unproven_profile`` strong (``p2p_little_known`` fires on almost every legit ad); F (k): B and C2.

Usage: ``uv run python -m evals.strength_options <replay rows.jsonl> [<deep-check rows.jsonl>]``; rows as written by
the replay (id, label, level, kind, band, every, told, positives, degraded, risk, confidence).
"""

import contextlib
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from unfret import levels

# Where a weak level-4 finding's evidence comes from: two from the same source (a young domain registered for one
# year) are one piece of evidence, not two.
SOURCE: dict[str, str] = {
    **dict.fromkeys(["new_domain", "short_registration", "new_site", "kvk_missing"], "registry"),
    **dict.fromkeys(
        [
            "missing_trust_info",
            "no_imprint",
            "store_without_address",
            "details_on_request",
            "licence_no_number",
            "names_differ",
            "trade_town_name",
            "national_number_only",
            "p2p_little_known",
            "service_little_known",
            "p2p_shipping_only",
            "p2p_contact_outside",
        ],
        "page",
    ),
    **dict.fromkeys(
        [
            "p2p_new_account",
            "p2p_no_ratings",
            "p2p_low_rating",
            "p2p_slow_responses",
            "new_on_platform",
            "few_platform_reviews",
            "low_response_rate",
            "unproven_profile",
        ],
        "platform",
    ),
    **dict.fromkeys(
        ["mailbox_address", "shared_address", "no_street_address", "address_elsewhere", "shared_address_sites"],
        "address",
    ),
    **dict.fromkeys(["p2p_photo_on_shops", "copied_photo"], "photo"),
}
ORIGINAL_BACKED = levels.backed


def weak4(types: Iterable[str]) -> list[str]:
    return [t for t in types if levels.level_of(t) == 4 and levels.strength_of(t) == "weak"]


def option_backed(k: int | None, stand_in: bool, kind: str) -> Callable[..., list[str]]:
    def backed(types: Iterable[str], *, sure: bool = False) -> list[str]:
        types = list(types)
        kept = ORIGINAL_BACKED(types, sure=sure)
        w4 = weak4(types)
        extra = False
        if k is not None and len({SOURCE.get(t, t) for t in w4}) >= k:
            extra = True
        if stand_in and kind != "shop":
            platform = any(SOURCE.get(t) == "platform" for t in types)
            strong = any(levels.strength_of(t) == "strong" for t in types)
            extra = extra or (platform and strong)
        if not extra:
            return kept
        return [t for t in dict.fromkeys(types) if t in kept or t in w4]

    return backed


@contextlib.contextmanager
def patched(k: int | None, stand_in: bool, strong: Iterable[str], kind: str) -> Iterator[None]:
    saved = dict(levels.FINDING_LEVELS)
    for t in strong:
        levels.FINDING_LEVELS[t] = replace(levels.FINDING_LEVELS[t], strength="strong")
    levels.backed = option_backed(k, stand_in, kind)
    try:
        yield
    finally:
        levels.backed = ORIGINAL_BACKED
        levels.FINDING_LEVELS.clear()
        levels.FINDING_LEVELS.update(saved)


def level(r: dict[str, Any], k: int | None, stand_in: bool, strong: Iterable[str]) -> int:
    with patched(k, stand_in, strong, r.get("kind", "shop")):
        return levels.from_band(
            r["band"],
            r["every"],
            positive_types=r.get("positives", []),
            told_only=r.get("told", []),
            degraded=r.get("degraded", False),
            sure=levels.scorer_sure(r.get("risk"), r.get("confidence")),
        ).level


C = ("p2p_little_known", "unproven_profile")
OPTIONS: dict[str, tuple[int | None, bool, tuple[str, ...]]] = {
    "now (#405)": (None, False, ()),
    "A k=2": (2, False, ()),
    "A k=3": (3, False, ()),
    "B k=2": (2, True, ()),
    "B k=3": (3, True, ()),
    "C": (None, False, C),
    "D k=2 (=B)": (2, True, ()),
    "D k=3 (=B)": (3, True, ()),
    "E k=2 (B+C)": (2, True, C),
    "E k=3 (B+C)": (3, True, C),
    "C2 (unproven_profile only)": (None, False, ("unproven_profile",)),
    "F k=2 (B+C2)": (2, True, ("unproven_profile",)),
}
LABELS = ("scam", "junk", "legit")


def fallback_l1(r: dict[str, Any], name: str) -> bool:
    k, stand_in, strong = OPTIONS.get(name, (None, False, ()))
    with patched(k, stand_in, strong, r.get("kind", "shop")):
        sure = levels.scorer_sure(r.get("risk"), r.get("confidence")) or r["band"] == "junk_or_scam"
        return not [t for t in levels.backed(r["every"], sure=sure) if levels.level_of(t) == 1]


def report(rows: list[dict[str, Any]], title: str, old: Callable[[dict[str, Any]], int] | None) -> None:
    print(f"\n#### {title}\n")
    results: dict[str, list[int]] = {}
    if old is not None:
        results["before (#399)"] = [old(r) for r in rows]
    for name, (k, stand_in, strong) in OPTIONS.items():
        results[name] = [level(r, k, stand_in, strong) for r in rows]
    n = Counter(r["label"] for r in rows)
    print("| option | label | L0 | L1 | L2 | L3 | L4 |\n|---|---|---|---|---|---|---|")
    for name, lv in results.items():
        for lab in LABELS:
            c = Counter(x for x, r in zip(lv, rows, strict=True) if r["label"] == lab)
            print(f"| {name} | {lab} ({n[lab]}) | " + " | ".join(str(c[i]) for i in range(5)) + " |")
    kinds = sorted({r.get("kind", "shop") for r in rows})
    print("\nLevel 4, scam / legit, by kind:\n")
    print("| option | " + " | ".join(kinds) + " |\n|---|" + "---|" * len(kinds))
    for name, lv in results.items():
        cells = []
        for kd in kinds:
            s = sum(1 for x, r in zip(lv, rows, strict=True) if x == 4 and r["label"] == "scam" and r["kind"] == kd)
            g = sum(1 for x, r in zip(lv, rows, strict=True) if x == 4 and r["label"] == "legit" and r["kind"] == kd)
            cells.append(f"{s} / {g}")
        print(f"| {name} | " + " | ".join(cells) + " |")
    print("\nAgreement with level labels, exact / within one:\n")
    print("| option | scam | junk | legit | all |\n|---|---|---|---|---|")
    for name, lv in results.items():
        cells = []
        for lab in (*LABELS, None):
            p = [
                (r["level"], x)
                for x, r in zip(lv, rows, strict=True)
                if r.get("level") is not None and (lab is None or r["label"] == lab)
            ]
            if not p:
                cells.append("-")
                continue
            ex = sum(a == b for a, b in p) / len(p)
            w1 = sum(abs(a - b) <= 1 for a, b in p) / len(p)
            cells.append(f"{ex:.0%} / {w1:.0%} (n={len(p)})")
        print(f"| {name} | " + " | ".join(cells) + " |")
    print("\nScam pages below level 4: where they land, and their top findings:\n")
    for name, lv in results.items():
        below = [(x, r) for x, r in zip(lv, rows, strict=True) if r["label"] == "scam" and x < 4]
        land = Counter(x for x, _ in below)
        top: dict[int, Counter[tuple[str, ...]]] = defaultdict(Counter)
        for x, r in below:
            top[x][tuple(sorted(r["every"]))] += 1
        fallback = sum(1 for x, r in below if x == 1 and fallback_l1(r, name))
        print(
            f"- **{name}**: {len(below)} below 4: "
            + ", ".join(f"L{i} {land[i]}" for i in range(4))
            + f" (of the L1, {fallback} rest on no finding: the band's mildest-level fallback)"
        )
        for i in (1, 2, 3):
            for combo, c in top[i].most_common(3):
                print(f"  - L{i} {c}x {', '.join(combo) or '(no findings)'}")


def rates(rows: list[dict[str, Any]], types: Iterable[str]) -> None:
    print("\nFiring rates (pages of the kind it fires on), scam / junk / legit:\n")
    for t in types:
        kinds = {r["kind"] for r in rows if t in r["every"]}
        pool = [r for r in rows if r["kind"] in kinds]
        n = Counter(r["label"] for r in pool)
        c = Counter(r["label"] for r in pool if t in r["every"])
        cells = [f"{c[lab]}/{n[lab]} ({c[lab] / n[lab]:.0%})" if n[lab] else "-" for lab in LABELS]
        print(f"- {t} ({', '.join(sorted(kinds))}): " + " | ".join(cells))


def main() -> None:
    """Command-line entry point."""
    old = None
    if len(sys.argv) > 3:
        import importlib.util  # noqa: PLC0415

        spec = importlib.util.spec_from_file_location("levels_old", sys.argv[3])
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        def old(r: dict[str, Any]) -> int:
            return int(
                module.from_band(
                    r["band"],
                    r["every"],
                    positive_types=r.get("positives", []),
                    told_only=r.get("told", []),
                    degraded=r.get("degraded", False),
                ).level
            )

    replay = [json.loads(x) for x in Path(sys.argv[1]).read_text().splitlines() if x.strip()]
    replay = [r for r in replay if "error" not in r and r.get("band")]
    rates(replay, C)
    report(replay, f"Corpus replay ({len(replay)} pages, no network lookups)", old)
    if len(sys.argv) > 2 and sys.argv[2] != "-":
        deep = [json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines() if x.strip()]
        report(deep, f"Deep-check results ({len(deep)} pages, live registry lookups)", old)


if __name__ == "__main__":
    main()
