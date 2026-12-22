"""
Risk levels on the corpus: the level classifier's training (ordinal), and the level judge against the labels.

**Labels.** From the level batches on a page's label is its OVERALL level (``level`` in ``labels.jsonl``, higher is
worse: 0 none, 1 pressure and tricks, 2 overpaying, 3 doesn't work, 4 may not arrive / unsafe / data theft), not its
most serious single finding. Older labels (legit / junk / scam) only bound it (:data:`evals.corpus.LEGACY_LEVELS`).

**The classifier (ordinal).** The classifier is four of the scorer's own sign-constrained, calibrated logistic
regressions (:func:`evals.train.fit`), one per threshold ``P(level >= k)``, k = 1..4, each trained on the pages whose
labels settle that threshold: a level label settles all four, an old label only some (scam all; junk "any concern"
yes and "won't arrive" no; legit "doesn't work" and "won't arrive" no). The level is the highest whose threshold
probability passes 0.5, after making the four monotone.
``train`` refuses with fewer than ``--min-level-labels`` level labels (no retrain before the labels exist);
``--dry-run`` prints what each threshold would train on. A trained classifier goes to the private model store, never
``src/``.

**A label file instead.** ``train --labels claude_labels.jsonl`` trains on a label file's ``training_level`` per page
(the teacher's or a reviewer's level combined with the lists, plan 3.4) instead of ``labels.jsonl``'s levels: only
usable train-split product pages count (never a gold page or its siblings), a page without a training level (unusable,
or waiting for adjudication) is left out. ``--with-lists`` adds the fraud-list pages no file labels (``scam``) as
level 4, ``--limit N --seed S`` trains on a seeded sample (a learning curve), ``--prior`` sets the calibration's base
rate (default: each threshold's own share of yes). ``--features`` takes a ``*-features.jsonl`` or a replay dump (one
``{"id", "features"}`` row per page).

**Measuring it on the gold set.** ``evaluate --model levels.json --features F --split gold-cal`` gives the gold
gate's numbers (:func:`evals.teacher.g1`: exact and within one, level-4 recall, reference 0-1 at 4, per language,
95% Wilson intervals) against the gold reference. The lockbox (``--split gold-lock``) needs ``--open-lockbox``, is
opened once per classifier version and every look is recorded in ``reports/levels/lockbox_looks.jsonl``.

**The judge.** ``compare`` runs the level judge (:mod:`unfret.level_judge`) on the level-labelled pages that have a
deep-check result, with the other labelled pages as its examples (leave-one-out), and compares it and the band's
translation (:func:`unfret.levels.from_band`) with the labels: exact agreement, within one level, and "any concern".
``--pin-disagreements N`` also runs it on the next N unlabelled queue pages and pins those where it disagrees with
the scorer's band translation to the front of the label queue (Floris's plan: judge–classifier disagreements first).
The judge's calls are paid: the run stops before ``--budget-eur``.

**The judge on the gold set.** ``judge-gold`` runs the level judge on the calibration pages (``gold-cal``, never the
lockbox) from their recorded gold rows and gives the gold gate's numbers against the gold reference (paid calls,
``--budget-eur``).

Usage: ``uv run python -m evals.levels train --dry-run``, ``... compare --budget-eur 5``, ``... judge-gold``.
"""

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

from evals import candidates as cand
from evals.corpus import (
    GOLD_CAL,
    GOLD_LOCK,
    Corpus,
    LabelRecord,
    confirmed_level,
    dump_json,
    is_gold,
    is_product,
    level_bounds,
    now_iso,
    proposal,
)
from evals.llm_label import append_jsonl, read_jsonl
from evals.train import Dataset, feature_names, fit, load_features
from unfret import level_judge, levels, scoring, shopper
from unfret.config import settings
from unfret.facts import parse_page
from unfret.graph.state import Finding
from unfret.html_cleaner import clean_html
from unfret.market import shop_market
from unfret.scoring import Model

THRESHOLDS = (1, 2, 3, 4)
MIN_LEVEL_LABELS = 150
LOOKS = Path("reports") / "levels" / "lockbox_looks.jsonl"


@dataclass
class Threshold:
    """One threshold's training data: which pages settle ``level >= k``, and how."""

    k: int
    records: list[LabelRecord]
    y: list[int]


def thresholds(records: Sequence[LabelRecord]) -> list[Threshold]:
    """
    Per threshold, the pages whose labels settle it.

    :param records: Labelled records.
    :return: One :class:`Threshold` per k in :data:`THRESHOLDS`.
    """
    out = []
    for k in THRESHOLDS:
        kept: list[LabelRecord] = []
        y: list[int] = []
        for r in records:
            bounds = level_bounds(r)
            if bounds is None:
                continue
            low, high = bounds
            if low >= k:
                kept.append(r)
                y.append(1)
            elif high < k:
                kept.append(r)
                y.append(0)
        out.append(Threshold(k, kept, y))
    return out


def predict_from_thresholds(probabilities: Sequence[float]) -> int:
    """
    The level from the four threshold probabilities, made monotone (``P(level >= k)`` can't grow with k).

    :param probabilities: ``P(level >= k)`` for k = 1..4.
    :return: 0–4.
    """
    monotone = np.minimum.accumulate(np.asarray(probabilities, dtype=float))
    return int((monotone >= 0.5).sum())


def predict_level(models: Sequence[Model], features: dict[str, float]) -> int:
    """
    The level a trained ordinal classifier gives a page.

    :param models: The four threshold models, k = 1..4.
    :param features: The page's features.
    :return: 0–4.
    """
    from unfret import scoring  # noqa: PLC0415

    probabilities = []
    for model in models:
        assessment = scoring.score(features, [], model)
        probabilities.append(assessment.risk_score if assessment is not None else 0.0)
    return predict_from_thresholds(probabilities)


def _matrix(records: list[LabelRecord], features: dict[str, dict[str, float]], names: list[str]) -> np.ndarray:
    from evals.train import _value  # noqa: PLC0415 - the scorer's own missing-value rule

    return np.array([[_value(features[r.id], n) for n in names] for r in records], dtype=float).reshape(
        len(records), len(names)
    )


def file_levels(corpus: Corpus, path: Path) -> dict[str, int]:
    """
    The training levels of a label file (``training_level`` per page id), for usable train-split product pages.

    A gold page or a gold sibling never counts (:func:`evals.corpus.is_gold`, :meth:`Corpus.usable`), nor does a
    page without a training level (unusable, or waiting for adjudication).

    :param corpus: The corpus.
    :param path: The label file, relative to the corpus or absolute.
    :return: Level by page id.
    """
    usable = corpus.usable()
    out: dict[str, int] = {}
    for row in read_jsonl(path if path.is_absolute() else corpus.root / path):
        record = usable.get(row["id"])
        level = row.get("training_level")
        if level is None or record is None or record.split != "train" or is_gold(record) or not is_product(record):
            continue
        out[row["id"]] = int(level)
    return out


def file_records(corpus: Corpus, path: Path, *, with_lists: bool) -> list[LabelRecord]:
    """
    The records a label file trains on: each with its file level as its level label.

    :param corpus: The corpus.
    :param path: The label file (:func:`file_levels`).
    :param with_lists: Also the usable train-split fraud-list pages (``scam``) the file doesn't hold at all, as level 4
        (a page the file holds without a training level, e.g. waiting for adjudication, stays out).
    :return: The records.
    """
    levels_by_id = file_levels(corpus, path)
    in_file = {row["id"] for row in read_jsonl(path if path.is_absolute() else corpus.root / path)}
    usable = corpus.usable()
    source = f"file:{path.name}"
    out = [
        usable[pid].model_copy(update={"level": level, "level_source": source, "label_source": source})
        for pid, level in sorted(levels_by_id.items())
    ]
    if with_lists:
        out += [
            r
            for r in usable.values()
            if r.split == "train" and r.label == "scam" and r.id not in in_file and is_product(r)
        ]
    return out


def sample(records: Sequence[LabelRecord], limit: int | None, seed: int) -> list[LabelRecord]:
    """
    A seeded sample of the records (all of them without a limit): one point of a learning curve.

    :param records: The records.
    :param limit: How many, or ``None`` for all.
    :param seed: The sample's seed.
    :return: The sample, in the records' order.
    """
    if limit is None or limit >= len(records):
        return list(records)
    picked = set(np.random.default_rng(seed).choice(len(records), size=limit, replace=False).tolist())
    return [r for i, r in enumerate(records) if i in picked]


def train(
    corpus: Corpus,
    *,
    features_path: Any,
    min_level_labels: int,
    dry_run: bool,
    labels_path: Path | None = None,
    with_lists: bool = False,
    limit: int | None = None,
    seed: int = 0,
    prior: float | None = 0.5,
) -> dict[str, Any]:
    """
    Train (or with ``dry_run`` only count) the ordinal level classifier.

    :param corpus: The corpus.
    :param features_path: A ``*-features.jsonl`` or replay dump (None: the newest features file in ``reports/``).
    :param min_level_labels: The fewest level labels to train on.
    :param dry_run: Only report what each threshold would train on.
    :param labels_path: A label file to train on instead of ``labels.jsonl``'s levels (:func:`file_records`).
    :param with_lists: With ``labels_path``, also the fraud-list pages it doesn't label, as level 4.
    :param limit: Train on a seeded sample of this many level-labelled pages (a learning curve).
    :param seed: The sample's seed.
    :param prior: The calibration's base rate per threshold; ``None``: the threshold's own share of yes.
    :return: The report.
    :raises SystemExit: With too few level labels and not a dry run.
    """
    if labels_path is not None:
        labelled = file_records(corpus, labels_path, with_lists=with_lists)
    else:
        labelled = [r for r in corpus.usable().values() if is_product(r) and level_bounds(r) is not None]
    with_level = [r for r in labelled if confirmed_level(r) is not None]
    if limit is not None:
        others = [r for r in labelled if confirmed_level(r) is None]
        with_level = sample(with_level, limit, seed)
        labelled = with_level + others
    report: dict[str, Any] = {
        "labels": str(labels_path) if labels_path is not None else "labels.jsonl",
        "level_labels": len(with_level),
        "levels": dict(Counter(str(confirmed_level(r)) for r in with_level)),
        "unconfirmed_proposals": sum(1 for r in corpus.usable().values() if is_product(r) and proposal(r)),
        "thresholds": {},
    }
    split = [r for r in labelled if r.split == "train"]
    for t in thresholds(split):
        report["thresholds"][f"level>={t.k}"] = {"pages": len(t.records), "positive": sum(t.y)}
    if dry_run:
        return report
    if len(with_level) < min_level_labels:
        raise SystemExit(f"{len(with_level)} level labels, fewer than {min_level_labels}: label first, then train.")
    reports = corpus.root / "reports"
    path = features_path or max(reports.glob("*-features.jsonl"), key=lambda p: p.stat().st_mtime)
    features = load_features(path)
    names = feature_names()
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    models: dict[str, Any] = {}
    report["pages_with_features"] = sum(1 for r in split if r.id in features)
    for t in thresholds([r for r in split if r.id in features]):
        records = [r for r in t.records if r.id in features]
        y = np.array([y for r, y in zip(t.records, t.y, strict=True) if r.id in features], dtype=int)
        base = prior if prior is not None else float(y.mean())
        model = fit(
            Dataset(records, _matrix(records, features, names), y), names, f"levels-{stamp}-k{t.k}", prior=base
        )
        models[str(t.k)] = model.__dict__
    out = corpus.root / "models" / f"levels-{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    trained_on = report | {
        "features": str(path),
        "with_lists": with_lists,
        "limit": limit,
        "seed": seed,
        "prior": prior,
    }
    artifact = {"version": f"levels-{stamp}", "thresholds": models, "trained_on": trained_on}
    (out / "levels.json").write_text(json.dumps(artifact, indent=1))
    report["artifact"] = str(out / "levels.json")
    return report


def load(path: Path) -> tuple[str, list[Model]]:
    """
    A trained level classifier (:func:`train`'s ``levels.json``).

    :param path: The artifact.
    :return: Its version and its four threshold models, k = 1..4.
    """
    data = json.loads(path.read_text())
    return str(data["version"]), [Model.from_dict(data["thresholds"][str(k)]) for k in THRESHOLDS]


def evaluate(
    corpus: Corpus, *, model_path: Path, features_path: Path, split: str, open_lockbox: bool
) -> dict[str, Any]:
    """
    A trained level classifier against the gold reference on one gold split (the gold gate's numbers).

    :param corpus: The corpus.
    :param model_path: The classifier (:func:`load`).
    :param features_path: The gold pages' features (a ``*-features.jsonl`` or a replay dump).
    :param split: ``gold-cal`` or ``gold-lock``.
    :param open_lockbox: Required for ``gold-lock``: the one look at the lockbox for this classifier version.
    :return: The report (:func:`evals.teacher.g1`); a page without features counts as queued.
    :raises SystemExit: The lockbox without ``open_lockbox``, or opened before for this version.
    """
    from evals import teacher  # noqa: PLC0415 - it builds the teacher's prompts at import

    version = str(json.loads(model_path.read_text())["version"])
    if split == GOLD_LOCK:
        if not open_lockbox:
            raise SystemExit("the lockbox is opened once per classifier version: pass --open-lockbox")
        looks = read_jsonl(corpus.root / LOOKS)
        if any(look["version"] == version for look in looks):
            raise SystemExit(f"the lockbox was already opened for {version}: train a new version on calibration first")
        (corpus.root / LOOKS).parent.mkdir(parents=True, exist_ok=True)
        append_jsonl(corpus.root / LOOKS, [{"version": version, "model": model_path.name, "at": now_iso()}])
    _, models = load(model_path)
    features = load_features(features_path)
    ref = {
        p: lv for p, lv in teacher.reference(corpus).items() if p in {r.id for r in teacher.gold_pages(corpus, split)}
    }
    predicted: dict[str, int | None] = {p: predict_level(models, features[p]) if p in features else None for p in ref}
    report = {"version": version, "split": split, **teacher.g1(predicted, ref, teacher.languages(corpus))}
    out = corpus.root / "reports" / "levels"
    out.mkdir(parents=True, exist_ok=True)
    dump_json(out / f"g1-{split}-{version}.json", report | {"levels": predicted})
    return report


# ── The judge against the labels ──────────────────────────────────────────────────────────────────────────────


def page_inputs(corpus: Corpus, record: LabelRecord, row: dict[str, Any]) -> tuple[levels.Risk, dict[str, Any]]:
    """
    A labelled page's band level and the judge's inputs, rebuilt from its deep-check result.

    :param corpus: The corpus.
    :param record: The page.
    :param row: Its deep-check result (``reports/deep-findings/results.jsonl``).
    :return: The band's risk and the judge's keyword arguments.
    """
    html = corpus.read_page(record.id)
    facts, _ = parse_page(html, record.origin_url)
    text = clean_html(html)
    findings = [Finding.model_validate(f) for f in row.get("findings", [])]
    page_type = str(row.get("page_type") or "storefront")
    features = row.get("features", {})
    page = {
        "features": features,
        "findings": findings,
        "facts": facts,
        "page_type": page_type,
        "market": shop_market(facts, record.origin_url, text),
    }
    fired = shopper.fired_reasons(**page)
    # The details the card shows (as the engine gives the judge): the reasons' copy with their facts filled in.
    details = {k: shopper._reason(k, params).detail for k, params in shopper._fired(shopper._evidence(**page)).items()}
    band = str(row.get("band") or "reliable")
    band_risk = levels.from_band(
        band,
        sorted(fired, key=levels.order_key),
        told_only=shopper.told_on_looks_fine(**page) if band == "reliable" else shopper.told_only(features),
        degraded=bool(scoring.unavailable_skills(features) & scoring.KEY_SKILLS),
        sure=levels.scorer_sure(row.get("risk"), row.get("confidence")),
    )
    # Every reason that fired, as the engine gives the judge (unfret.level_judge.inputs_from_state).
    because = [levels.LevelReason(type=t, level=levels.level_of(t), title=levels.title_of(t)) for t in fired]
    inputs = {
        "page_text": text,
        "reasons": [
            {
                "type": b.type,
                "title": b.title,
                "level": b.level,
                "strength": levels.strength_of(b.type),
                "detail": details.get(b.type, ""),
            }
            for b in because
        ],
        "positives": [],
        "findings": [f.model_dump() for f in findings],
        "classifier": (
            {"risk": float(row["risk"]), "confidence": float(row.get("confidence") or 0.0)}
            if row.get("risk") is not None
            else None
        ),
    }
    return band_risk, inputs


def examples_for(
    corpus: Corpus, labelled: Sequence[LabelRecord], inputs: dict[str, dict[str, Any]], leave_out: str
) -> list[level_judge.Example]:
    """
    The judge's examples: labelled pages other than the one being judged, one per level first.

    :param corpus: The corpus.
    :param labelled: Level-labelled pages.
    :param inputs: Their judge inputs, by id.
    :param leave_out: The page being judged.
    :return: Up to :data:`level_judge.MAX_EXAMPLES` examples.
    """
    by_level: dict[int, list[LabelRecord]] = {}
    for r in labelled:
        level = confirmed_level(r)
        if r.id != leave_out and r.id in inputs and level is not None:
            by_level.setdefault(level, []).append(r)
    picked: list[LabelRecord] = []
    while len(picked) < level_judge.MAX_EXAMPLES and any(by_level.values()):
        for lv in sorted(by_level):
            if by_level[lv] and len(picked) < level_judge.MAX_EXAMPLES:
                picked.append(by_level[lv].pop(0))
    out = []
    for r in picked:
        i = inputs[r.id]
        risk = i["classifier"]["risk"] if i["classifier"] else None
        summary = parse_page(corpus.read_page(r.id), r.origin_url)[0].title[:120] or r.id
        out.append(
            level_judge.Example(
                summary=summary, reasons=[x["type"] for x in i["reasons"]], classifier_risk=risk, level=r.level or 0
            )
        )
    return out


def agreement(pairs: Sequence[tuple[int, int]]) -> dict[str, Any]:
    """
    How a set of answers agrees with the labels.

    :param pairs: ``(label, answer)`` levels.
    :return: Pages, exact, within one level, any-concern agreement, and the confusion (label → answer → count).
    """
    n = len(pairs)
    if not n:
        return {"pages": 0}
    exact = sum(a == b for a, b in pairs)
    near = sum(abs(a - b) <= 1 for a, b in pairs)
    concern = sum((a == 0) == (b == 0) for a, b in pairs)
    confusion: dict[str, Counter[str]] = {}
    for a, b in pairs:
        confusion.setdefault(str(a), Counter())[str(b)] += 1
    return {
        "pages": n,
        "exact": round(exact / n, 3),
        "within_one": round(near / n, 3),
        "any_concern": round(concern / n, 3),
        "confusion": {k: dict(v) for k, v in confusion.items()},
    }


def _cost(tokens: dict[str, int]) -> Decimal:
    million = Decimal(1_000_000)
    return (
        Decimal(tokens.get("input_tokens", 0)) * settings.claim_audit_input_eur_per_mtok
        + Decimal(tokens.get("output_tokens", 0)) * settings.claim_audit_output_eur_per_mtok
    ) / million


async def compare(corpus: Corpus, *, budget: Decimal, pin_disagreements: int) -> dict[str, Any]:
    """
    The level judge and the band's translation against the level labels (see the module docstring).

    :param corpus: The corpus.
    :param budget: Stop the judge's calls before this many euros.
    :param pin_disagreements: Also judge this many unlabelled queue pages and pin the disagreements.
    :return: The report.
    """
    rows = cand.label_rows(corpus)
    known = corpus.labels()
    # The gold set is measured only on purpose (never the judge's examples or this comparison).
    labelled = [r for r in known.values() if confirmed_level(r) is not None and r.id in rows and not is_gold(r)]
    built = {r.id: page_inputs(corpus, r, rows[r.id]) for r in labelled}
    inputs = {k: v[1] for k, v in built.items()}
    spent = Decimal(0)
    band_pairs: list[tuple[int, int]] = []
    judge_pairs: list[tuple[int, int]] = []
    answers: list[dict[str, Any]] = []
    for r in labelled:
        assert r.level is not None
        band_pairs.append((r.level, built[r.id][0].level))
        if spent >= budget:
            continue
        risk, answer, tokens = await level_judge.judge(
            **inputs[r.id], examples=examples_for(corpus, labelled, inputs, r.id)
        )
        spent += _cost(tokens)
        judge_pairs.append((r.level, risk.level))
        answers.append({"id": r.id, "label": r.level, "band": built[r.id][0].level, "judge": answer.model_dump()})
    pinned: list[str] = []
    if pin_disagreements:
        queue = [
            i
            for i in cand.read_queue(corpus)
            if i.id in rows and known.get(i.id) and known[i.id].level is None and not is_gold(known[i.id])
        ]
        for item in queue[:pin_disagreements]:
            if spent >= budget:
                break
            band_risk, page = page_inputs(corpus, known[item.id], rows[item.id])
            risk, _, tokens = await level_judge.judge(**page, examples=examples_for(corpus, labelled, inputs, item.id))
            spent += _cost(tokens)
            if risk.level != band_risk.level:
                pinned.append(item.id)
        if pinned:
            cand.pin(corpus, pinned, "the level judge and the scorer disagree on the level")
    report = {
        "prompt": level_judge.prompt_version(),
        "model": settings.claim_audit_model,
        "band": agreement(band_pairs),
        "judge": agreement(judge_pairs),
        "pinned": len(pinned),
        "spent_eur": str(round(spent, 4)),
    }
    out = corpus.root / "reports" / "levels"
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    dump_json(out / f"compare-{stamp}.json", report | {"answers": answers})
    return report


async def judge_gold(corpus: Corpus, *, budget: Decimal, concurrency: int = 4) -> dict[str, Any]:
    """
    The level judge against the gold reference on the calibration pages (``gold-cal``; never the lockbox).

    Each page's inputs come from its recorded gold row (:func:`page_inputs`: the findings and features of the
    replay, no scorer risk, so the prompt has no classifier hint), without examples, as on dev and production. Where
    the judge gives no usable answer the band's translation stands, as in the service. The prompt follows
    ``UNFRET_FINDING_STRENGTH`` (:func:`unfret.level_judge.prompt_version`); the model is the claim audit's.

    :param corpus: The corpus.
    :param budget: Stop the judge's calls before this many euros.
    :param concurrency: Calls at once.
    :return: The report (:func:`evals.teacher.g1`) with each page's answer.
    """
    from evals import teacher  # noqa: PLC0415 - it builds the teacher's prompts at import

    rows = cand.gold_rows(corpus)
    pages = [r for r in teacher.gold_pages(corpus, GOLD_CAL) if r.id in rows]
    ref = {p: lv for p, lv in teacher.reference(corpus).items() if p in {r.id for r in pages}}
    spent = Decimal(0)
    answers: dict[str, dict[str, Any]] = {}
    gate = asyncio.Semaphore(concurrency)

    async def one(record: LabelRecord) -> None:
        nonlocal spent
        band_risk, inputs = page_inputs(corpus, record, rows[record.id])
        async with gate:
            if spent >= budget:
                return
            try:
                risk, answer, tokens = await level_judge.judge(**inputs, examples=())
            except ValueError as exc:  # no usable answer: the band's level stands, as in the service
                answers[record.id] = {"level": band_risk.level, "band": band_risk.level, "error": str(exc)[:200]}
                return
            spent += _cost(tokens)
        answers[record.id] = {
            "level": risk.level,
            "band": band_risk.level,
            "reasons": [r["type"] for r in inputs["reasons"]],
            "answer": answer.model_dump(),
        }

    await asyncio.gather(*(one(r) for r in pages if r.id in ref))
    predicted: dict[str, int | None] = {p: answers[p]["level"] if p in answers else None for p in ref}
    report = {
        "prompt": level_judge.prompt_version(),
        "model": settings.claim_audit_model,
        "split": GOLD_CAL,
        "exact_pages": sum(predicted[p] == ref[p] for p in ref),
        "spent_eur": str(round(spent, 4)),
        **teacher.g1(predicted, ref, teacher.languages(corpus)),
    }
    out = corpus.root / "reports" / "levels"
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    dump_json(out / f"judge-{GOLD_CAL}-{report['prompt']}-{stamp}.json", report | {"answers": answers})
    return report


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    tr = sub.add_parser("train", help="train the ordinal level classifier (refuses without enough level labels)")
    tr.add_argument("--features", default=None)
    tr.add_argument("--min-level-labels", type=int, default=MIN_LEVEL_LABELS)
    tr.add_argument("--dry-run", action="store_true", help="only count what each threshold would train on")
    tr.add_argument("--labels", type=Path, default=None, help="a label file's training_level instead of labels.jsonl")
    tr.add_argument("--with-lists", action="store_true", help="with --labels: the unlabelled fraud-list pages as 4")
    tr.add_argument("--limit", type=int, default=None, help="a seeded sample of this many level labels")
    tr.add_argument("--seed", type=int, default=0)
    tr.add_argument("--prior", type=float, default=None, help="calibration base rate (default: each threshold's)")
    ev = sub.add_parser("evaluate", help="a trained classifier against the gold reference (gold-cal or gold-lock)")
    ev.add_argument("--model", type=Path, required=True)
    ev.add_argument("--features", type=Path, required=True)
    ev.add_argument("--split", choices=["gold-cal", GOLD_LOCK], default="gold-cal")
    ev.add_argument("--open-lockbox", action="store_true", help="the one look at the lockbox for this version")
    cmp = sub.add_parser("compare", help="the level judge and the band's level against the level labels")
    cmp.add_argument("--budget-eur", type=Decimal, default=Decimal(5))
    cmp.add_argument("--pin-disagreements", type=int, default=0)
    jg = sub.add_parser(
        "judge-gold", help="the level judge against the gold reference on gold-cal (never the lockbox)"
    )
    jg.add_argument("--budget-eur", type=Decimal, default=Decimal(2))
    jg.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    corpus = Corpus()
    if args.command == "train":
        report = train(
            corpus,
            features_path=Path(args.features) if args.features else None,
            min_level_labels=args.min_level_labels,
            dry_run=args.dry_run,
            labels_path=args.labels,
            with_lists=args.with_lists,
            limit=args.limit,
            seed=args.seed,
            prior=args.prior,
        )
    elif args.command == "evaluate":
        report = evaluate(
            corpus,
            model_path=args.model,
            features_path=args.features,
            split=args.split,
            open_lockbox=args.open_lockbox,
        )
    elif args.command == "judge-gold":
        report = asyncio.run(judge_gold(corpus, budget=args.budget_eur, concurrency=args.concurrency))
    else:
        report = asyncio.run(compare(corpus, budget=args.budget_eur, pin_disagreements=args.pin_disagreements))
    print(json.dumps(report, indent=1))  # noqa: T201 - command-line report


if __name__ == "__main__":
    main()
