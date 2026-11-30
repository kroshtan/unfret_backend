# ruff: noqa: T201, D103, C901, E501 - an experiment script that prints its tables (branch only)
# mypy: ignore-errors
"""
The band's fallback when no finding is supported, measured on replayed rows with option B k=2 (no LLM calls).

- now: level 1 ("pressure and tricks") on a warning band with no supported finding (the band's mildest level).
- F1 always: the strongest weak finding's level (no "!" marks, "weak signs only"); level 1 when there is none.
- F1 careful: F1 only on "Think twice" (careful); "Worth a look" keeps the fallback.
- F3: level 1 only when a level-1 finding fired (weak or not); otherwise level 0 (small signs shown as info).
- F2: the level judge decides those pages: counted only (pages routed, extra calls beyond today's gate).

Usage: ``uv run python -m evals.strength_fallback <replay rows> <deep-check rows>``.
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from evals.strength_options import patched
from unfret import levels

LABELS = ("scam", "junk", "legit")
VARIANTS = ("B k=2 (now)", "F1 always", "F1 careful", "F3")


def evaluate(r: dict[str, Any]) -> dict[str, Any]:
    with patched(2, True, (), r.get("kind", "shop")):
        sure = levels.scorer_sure(r.get("risk"), r.get("confidence"))
        risk = levels.from_band(
            r["band"],
            r["every"],
            positive_types=r.get("positives", []),
            told_only=r.get("told", []),
            degraded=r.get("degraded", False),
            sure=sure,
        )
        supported = levels.backed(r["every"], sure=sure or r["band"] == "junk_or_scam")
        weak = levels.unbacked(r["every"], sure=sure or r["band"] == "junk_or_scam")
    fallback = r["band"] in {"concerns", "careful"} and not supported  # incl. a "Looks fine" lifted by degraded
    if r["band"] == "reliable" and risk.level > 0 and not supported:
        fallback = True
    raised = risk.modifier is not None and risk.modifier.direction == "raised"
    out = {"B k=2 (now)": risk.level, "fallback": fallback, "weak": weak}
    if not fallback:
        for v in VARIANTS[1:]:
            out[v] = risk.level
        return out
    strongest_weak = max((levels.level_of(t) or 0 for t in weak), default=0)
    f1 = strongest_weak or 1
    f1 = min(4, f1 + 1) if raised and f1 < 4 else f1
    out["F1 always"] = f1
    out["F1 careful"] = f1 if r["band"] == "careful" else risk.level
    has_l1 = any(levels.level_of(t) == 1 for t in r["every"])
    f3 = 1 if has_l1 else 0
    f3 = f3 + 1 if raised and f3 >= 1 else (1 if raised else f3)
    out["F3"] = f3
    return out


def report(rows: list[dict[str, Any]], title: str) -> None:
    res = [evaluate(r) for r in rows]
    n = Counter(r["label"] for r in rows)
    print(f"\n#### {title}\n")
    print("| variant | label | L0 | L1 | L2 | L3 | L4 |\n|---|---|---|---|---|---|---|")
    for v in VARIANTS:
        for lab in LABELS:
            c = Counter(x[v] for x, r in zip(res, rows, strict=True) if r["label"] == lab)
            print(f"| {v} | {lab} ({n[lab]}) | " + " | ".join(str(c[i]) for i in range(5)) + " |")
    kinds = sorted({r.get("kind", "shop") for r in rows})
    print("\nLevel 4, scam / legit, by kind:\n")
    print("| variant | " + " | ".join(kinds) + " |\n|---|" + "---|" * len(kinds))
    for v in VARIANTS:
        cells = []
        for kd in kinds:
            s = sum(
                1 for x, r in zip(res, rows, strict=True) if x[v] == 4 and r["label"] == "scam" and r["kind"] == kd
            )
            g = sum(
                1 for x, r in zip(res, rows, strict=True) if x[v] == 4 and r["label"] == "legit" and r["kind"] == kd
            )
            cells.append(f"{s} / {g}")
        print(f"| {v} | " + " | ".join(cells) + " |")
    print("\nAgreement with level labels, exact / within one:\n")
    print("| variant | scam | junk | legit | all |\n|---|---|---|---|---|")
    for v in VARIANTS:
        cells = []
        for lab in (*LABELS, None):
            p = [
                (r["level"], x[v])
                for x, r in zip(res, rows, strict=True)
                if r.get("level") is not None and (lab is None or r["label"] == lab)
            ]
            if not p:
                cells.append("-")
                continue
            cells.append(
                f"{sum(a == b for a, b in p) / len(p):.0%} / "
                f"{sum(abs(a - b) <= 1 for a, b in p) / len(p):.0%} (n={len(p)})"
            )
        print(f"| {v} | " + " | ".join(cells) + " |")
    print("\nScam pages at level 1 with no finding behind it (the fallback), and where scam pages below 4 land:\n")
    for v in VARIANTS:
        no_finding = sum(
            1
            for x, r in zip(res, rows, strict=True)
            if r["label"] == "scam"
            and x[v] == 1
            and x["fallback"]
            and not (v == "F3" and any(levels.level_of(t) == 1 for t in r["every"]))
            and not (v.startswith("F1") and x["weak"] and (v == "F1 always" or r["band"] == "careful"))
        )
        below = Counter(x[v] for x, r in zip(res, rows, strict=True) if r["label"] == "scam" and x[v] < 4)
        print(
            f"- **{v}**: {no_finding} at L1 with no finding; below 4: "
            + ", ".join(f"L{i} {below[i]}" for i in range(4))
        )
    top: dict[int, Counter] = defaultdict(Counter)
    for x, r in zip(res, rows, strict=True):
        if r["label"] == "scam" and x["F1 always"] < 4:
            top[x["F1 always"]][tuple(sorted(r["every"]))] += 1
    print("\nF1 always: scam pages still below 4, top findings:")
    for i in (0, 1, 2, 3):
        for combo, c in top[i].most_common(3):
            print(f"  - L{i} {c}x {', '.join(combo) or '(no findings)'}")
    # F2: the judge on the fallback pages
    fb = [(x, r) for x, r in zip(res, rows, strict=True) if x["fallback"]]
    unsure = [(x, r) for x, r in fb if r.get("risk") is None or (r.get("confidence") or 0) < 0.5]
    print(
        f"\nF2: {len(fb)} of {len(rows)} pages ({1000 * len(fb) / len(rows):.0f} per 1,000) have no supported finding on"
        f" a warning band; {len(unsure)} of them the gate already sends to the judge (scorer unsure or none), so"
        f" {len(fb) - len(unsure)} extra ({1000 * (len(fb) - len(unsure)) / len(rows):.0f} per 1,000)."
        f" By label: {dict(Counter(r['label'] for _, r in fb))}"
    )
    gate = sum(1 for r in rows if r.get("risk") is None or (r.get("confidence") or 0) < 0.5)
    print(f"   Today's gate (unsure part only): {gate} of {len(rows)} ({1000 * gate / len(rows):.0f} per 1,000).")


def main() -> None:
    for path, title in zip(
        sys.argv[1:3], ("Corpus replay (no network lookups)", "Deep-check results (live lookups)"), strict=False
    ):
        rows = [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]
        rows = [r for r in rows if "error" not in r and r.get("band")]
        for r in rows:
            r.setdefault("kind", "shop")
        report(rows, f"{title}, {len(rows)} pages")


if __name__ == "__main__":
    main()
