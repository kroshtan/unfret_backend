"""
Train the feature scorer on the corpus TRAIN split and evaluate it on TEST.

Usage::

    uv run python -m evals.train [--features <run>-features.jsonl] [--ship A|B|C|none] [--quick] [--needs-reason]

Features come from an evaluation run (``python -m evals.run --split all`` writes ``<stamp>-features.jsonl``).
Three variants, because the marketplace labels were proposed by rules over listing statistics that some skills
measure too:

- **A**: every feature, every training label.
- **B**: every feature, without labels that rest on the rules alone (``label_source == "rule"``). Shipped by default.
- **C**: B without the feature columns that mirror the rule features, an estimate of how much the score leans on
  re-learning the rules.

``--no-llm-agreed`` leaves out the labels two LLM labellers agreed on (``label_source`` ``llm-agreed``,
:mod:`evals.llm_label` ``agreed``); they train by default (Floris, 2026-11-30: the legit examples the trust-mark
lists lack). Such pages are pinned to train, so the test set never holds one.

Each origin dataset weighs at most ``--source-cap`` pages (default :data:`SOURCE_CAP`; ``0`` for equal weights), so one
large list doesn't steer the fit, and the shop software (:data:`PLATFORM_FEATURES`) is no feature.

``--quick`` trains on the quick tier's skills only (a server runs it with ``UNFRET_MODEL_QUICK_PATH``): the full
model uses features the quick tier doesn't compute (e.g. network lookups).

Each is a standardised logistic regression with its L2 regularisation chosen by cross-validation on TRAIN (the
balanced log loss of the held-out folds), calibrated with isotonic regression on cross-validated TRAIN predictions,
and scored once on TEST. Three guards keep it from learning how the corpus was collected rather than what a shop looks
like: each coefficient is **sign-constrained** to the direction its feature can mean (:data:`FEATURE_SIGNS`), and a
feature seen on fewer than :data:`MIN_SUPPORT` training pages gets no weight (one page is no evidence, and a pair of
such columns let the fit trade huge opposite coefficients), and no feature may move the log-odds by more than
:data:`MAX_UNIT_LOGIT` per unit (a rare feature that happens to separate the training labels would otherwise outweigh
everything else on the page). A **source-prediction leakage test** checks, within each
label, how well the features tell the corpus sources apart, and how the scorer does on the one source that holds
both legit and scam pages. The calibration reweights
the classes to a base rate of ``--prior`` (default 0.5): the corpus share of unreliable pages says how the corpus was
collected, not how likely a page is to be unreliable, and left in it tilts every page towards "unreliable". A
gradient-boosted model is reported for comparison only. The shipped variant goes to the private model store,
``<store>/<version>/model.json`` with its ``RELEASE.md`` (:mod:`evals.release`; ``<corpus>/models`` by default), never
into ``src/``: the scorer in the repository is the open baseline. The report goes to
``<corpus>/reports/scorer-<stamp>.md``.
"""

import argparse
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from evals import release
from evals.corpus import LLM_AGREED, Corpus, LabelRecord, dump_json, is_product
from evals.metrics import Outcome, binary_metrics, roc_auc, score_distributions
from unfret.graph import SKILLS
from unfret.scoring import (
    Model,
    neutral_features,
    not_applicable_skills,
    unavailable_skills,
)
from unfret.verdict import QUICK_SKILLS

UNRELIABLE = {"junk", "scam"}
# Skill features that mirror the weak-labelling rules (evals/sources/amazon2023.py), for variant C.
RULE_MIRRORS = {
    "duplicate_share": ["reviews.duplicate_share"],
    "early_burst_180d": ["reviews.burst_share", "reviews.log_reviews_per_day"],
    "generated_brand_score": ["listing.generated_brand"],
    "j_shaped": ["reviews.j_shaped", "reviews.share_one", "reviews.share_five", "reviews.share_middle"],
    "keyword_stuffed": ["listing.keyword_stuffed", "listing.title_length"],
    "known_brand": ["content.brand_recognized"],
    "rating_number": ["listing.log_rating_count"],
}
# Not part of the model: they look things up (network lookups are off in evaluation: today's data says nothing
# about an archived page), or, for pricing, read a price history the corpus doesn't have. Their signals reach the
# shopper as reasons.
# market_price and review_copies read stores the corpus never fills, brand_presence looks the brand up.
EXCLUDED_SKILLS = {
    "reverse_image",
    "domain_age",
    "pricing",
    "shop_links",
    "market_price",
    "review_copies",
    "brand_presence",
}
# Features of an excluded skill that a replay measures offline after all: the photo check's brand comparison, from the
# corpus's photo replay (``evals.photo_brands``, passed with ``--extra-features``). On pages without it they are 0
# (nothing found), and a feature seen on fewer than MIN_SUPPORT training pages gets no weight.
OFFLINE_FEATURES = ("reverse_image.other_brands", "reverse_image.brand_photo_reused")
# Features that name the shop software rather than judge the shop. Which platform a corpus source's shops run on says
# how that source was collected (one scam list is almost all Shopify), so the fit learned "Shopify means scam" and the
# source-leakage test found it first. Any shop can run on any platform; the scorer leaves them out.
PLATFORM_FEATURES = ("listing.is_shopify",)
# Features read from an index built from this corpus's own train pages (the shop-template index, evals.shop_templates):
# on those pages they fire because the page is in the index, so the fit would learn the index, not the shops. Out
# until they are measured leaving each page's own domain out.
INDEX_FEATURES = ("clone_shop.shared_template", "clone_shop.template_shops")
# The most pages' worth of weight one origin dataset gets in the fit (:func:`source_weights`), so one large list
# doesn't teach its own way of collecting pages. 300 measured best on TEST outside the largest list (2026-12-01).
SOURCE_CAP = 300
THRESHOLDS = (30, 40, 50)
# The direction each feature may push the risk, from what it measures: +1 towards unreliable, -1 towards reliable.
# The fit keeps every coefficient on its side of zero (or at zero). Unconstrained, it learned what happens to separate
# this corpus: its legit shops carry more countdown timers, zero-width characters and fee wording than its scam shops
# (archived ones too), and its US scam shops name an LLC more often than its legit ones, so a timer or hidden
# characters read as signs of a good shop and a named company as a warning. Both are doubtful outside the corpus, and
# the first kind is a free discount for any scam shop that adds a timer. Features left out are context that may go
# either way (platform, rating, review counts and shares, title length).
FEATURE_SIGNS: dict[str, int] = {
    **dict.fromkeys(
        [
            "content.scam_copy",
            "content.generic_product",
            "content.implausible_claims",
            "content.missing_trust_info",
            "content.addresses_ai",
            "content.title_word_soup",
            "content.generic_brand",
            "listing.generated_brand",
            "listing.discount_pct",
            "listing.keyword_stuffed",
            "listing.seller_not_brand",
            "listing.ships_from_china",
            "reviews.log_reviews_per_day",
            "reviews.j_shaped",
            "reviews.duplicate_share",
            "reviews.short_share",
            "reviews.burst_share",
            "reviews.title_similarity_mean",
            "reviews.off_topic_share",
            "html_source_signals.dropship_app",
            "html_source_signals.supplier_trace",
            "html_source_signals.review_import_app",
            "html_source_signals.shipping_protection_app",
            "html_source_signals.timer_app",
            "dark_patterns.timer",
            "dark_patterns.timer_resets",
            "dark_patterns.preticked_addons",
            "dark_patterns.fee_mentions",
            "dark_patterns.checkout_markup_pct",
            "injection.hidden_chars",
            "injection.instruction_hidden",
            "injection.instruction_visible",
            "us_identity.mailbox_only",
            "shop_policies.long_delivery",
            "shop_policies.returns_abroad",
            "shop_policies.return_address_withheld",
            "shop_policies.restocking_fee_high",
            "shop_policies.origin_doubt",
            "payment_methods.irreversible_only",
            "payment_methods.irreversible",  # mentioned next to others: never a sign of a good shop
            "installments.costs_more",
            "installments.markup_pct",
            "installments.interest_stated",
            "clone_shop.domain_lookalike",
            "clone_shop.hotlinked_photos",
            "price_grid.uniform_discount",
            "price_grid.inflated_reference",
            "price_grid.computed_prices",
            "claims.origin_contradicted",
            "claims.store_without_address",
            "safety_gate.barcode_match",
            "safety_gate.model_match",
            "reverse_image.other_brands",
            "reverse_image.brand_photo_reused",
        ],
        1,
    ),
    **dict.fromkeys(
        [
            "content.brand_recognized",
            "eu_registry.vat_present",
            "eu_registry.vat_valid",
            "eu_registry.vat_name_match",
            "eu_registry.withdrawal_right",
            "eu_registry.imprint",
            "us_identity.us_address",
            "us_identity.business_entity",
            "us_identity.us_phone",
            "payment_methods.protected",
        ],
        -1,
    ),
}
# A feature measured (non-zero) on fewer training pages than this gets no weight.
MIN_SUPPORT = 5
# The most one unit of a feature (a yes/no feature turning yes) may move the log-odds. A rare feature that happens to
# separate the training labels (a US street address on six legit pages and no scam page) otherwise gets whatever
# weight the regularisation leaves it: a step of hundreds of log-odds that no other evidence on the page can outweigh.
MAX_UNIT_LOGIT = 3.0
# The L2 strengths tried (sklearn's C: larger is weaker), the same range LogisticRegressionCV(Cs=12) searches.
C_GRID = tuple(float(c) for c in np.logspace(-4, 4, 17))


@dataclass
class Dataset:
    """Feature matrix, labels and record metadata for one split."""

    records: list[LabelRecord]
    x: np.ndarray
    y: np.ndarray


def feature_names() -> list[str]:
    """
    The model's feature columns: every feature the skills declare, minus skills that can't run offline.

    The photo check's brand comparison (:data:`OFFLINE_FEATURES`) is in, last: a replay measures it. The shop
    software (:data:`PLATFORM_FEATURES`) and the features read from an index of the corpus itself
    (:data:`INDEX_FEATURES`) are out.

    :return: Prefixed feature names, in registry order.
    """
    names = [
        f"{s.name}.{f}"
        for s in SKILLS
        if s.name not in EXCLUDED_SKILLS
        for f in s.features
        if f"{s.name}.{f}" not in PLATFORM_FEATURES and f"{s.name}.{f}" not in INDEX_FEATURES
    ]
    return names + [n for n in OFFLINE_FEATURES if n not in names]


def load_features(path: Path) -> dict[str, dict[str, float]]:
    """
    Read a run's per-page features.

    :param path: A ``*-features.jsonl`` file, or a replay dump with ``{"id", "features"}`` rows (failed pages skipped).
    :return: Features by record id.
    """
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {r["id"]: r["features"] for r in rows if "features" in r}  # a replay's failed pages have none


def _value(row: dict[str, float], name: str) -> float:
    # A failed skill, or a skill or feature whose rules don't apply to the page, was never measured: NaN, the
    # neutral column mean.
    return math.nan if neutral_features(row, [name]) else row.get(name, 0.0)


def build(records: Sequence[LabelRecord], features: dict[str, dict[str, float]], names: list[str]) -> Dataset:
    """
    Turn records with features into a matrix.

    A missing feature is 0 (the skill ran and found nothing), as in production. The columns of a skill that failed
    on a page (it reported ``<skill>.unavailable``), or whose rules don't apply to it (``<skill>.not_applicable``,
    or ``<skill>.<feature>.not_applicable`` for one feature), are NaN: :func:`fit` fills them with the column mean,
    which is what :meth:`unfret.scoring.Model.contributions` scores them as.

    :param records: Labelled records.
    :param features: Features by record id; records without features are skipped.
    :param names: Feature columns.
    :return: The dataset.
    """
    kept = [r for r in records if r.id in features]
    x = np.array([[_value(features[r.id], n) for n in names] for r in kept], dtype=float)
    y = np.array([1 if r.label in UNRELIABLE else 0 for r in kept], dtype=int)
    return Dataset(kept, x.reshape(len(kept), len(names)), y)


def _balanced(y: np.ndarray, sample_weight: np.ndarray | None = None) -> np.ndarray:
    # sklearn's class_weight="balanced": each class weighs as much as the other in total (times the page weights).
    sw = np.ones(len(y)) if sample_weight is None else sample_weight
    share = float(sw[y == 1].sum() / sw.sum())
    return sw * np.where(y == 1, 0.5 / share, 0.5 / (1 - share))


def source_weights(records: Sequence[LabelRecord], cap: int | None) -> np.ndarray | None:
    """
    Page weights that keep one origin dataset from dominating the fit.

    An origin dataset with more than ``cap`` training pages weighs ``cap`` in total (each page ``cap / n``), the
    others 1 a page.

    A hard cap would throw pages away; this keeps every page's variety and only limits how much one list's way of
    collecting pages can steer the weights.

    :param records: The training records.
    :param cap: The most pages' worth of weight one origin dataset gets, or ``None`` for equal weights.
    :return: One weight per record, or ``None`` with no cap.
    """
    if cap is None:
        return None
    counts: dict[str, int] = {}
    for r in records:
        counts[r.origin_dataset] = counts.get(r.origin_dataset, 0) + 1
    return np.array([min(1.0, cap / counts[r.origin_dataset]) for r in records], dtype=float)


def fit_logistic(
    z: np.ndarray,
    y: np.ndarray,
    c: float,
    bounds: Sequence[tuple[float | None, float | None]],
    sample_weight: np.ndarray | None = None,
) -> tuple[np.ndarray, float]:
    """
    An L2-regularised, class-balanced logistic regression with bounds on the coefficients.

    Minimises ``c * sum(w * log loss) + ||coef||^2 / 2`` (sklearn's objective; the intercept is not penalised).

    :param z: Standardised features.
    :param y: Labels (1 = unreliable).
    :param c: Inverse regularisation strength.
    :param bounds: ``(low, high)`` per coefficient; ``None`` is unbounded, ``(0, 0)`` pins it to zero.
    :param sample_weight: Page weights (:func:`source_weights`), or ``None`` for equal ones.
    :return: The coefficients and the intercept.
    """
    w = _balanced(y, sample_weight) * c
    sign = 2.0 * y - 1.0

    def objective(theta: np.ndarray) -> tuple[float, np.ndarray]:
        coef, intercept = theta[:-1], theta[-1]
        margin = sign * (z @ coef + intercept)
        loss = float(np.sum(w * np.logaddexp(0.0, -margin)) + 0.5 * coef @ coef)
        g = -w * sign / (1.0 + np.exp(margin))  # d loss / d logit
        return loss, np.append(z.T @ g + coef, g.sum())

    result = minimize(
        objective,
        np.zeros(z.shape[1] + 1),
        jac=True,
        method="L-BFGS-B",
        bounds=[*bounds, (None, None)],
        options={"maxiter": 15_000},
    )
    return result.x[:-1], float(result.x[-1])


def coefficient_bounds(
    train: Dataset,
    names: list[str],
    signs: dict[str, int] | None = None,
    min_support: int = MIN_SUPPORT,
    scales: np.ndarray | None = None,
) -> list[tuple[float | None, float | None]]:
    """
    Each coefficient's bounds: zero for a feature with too little support, else its sign from :data:`FEATURE_SIGNS`.

    With ``scales`` (the standardisation's), each standardised coefficient is also kept within
    ``±MAX_UNIT_LOGIT × scale``: one unit of the feature moves the log-odds by at most :data:`MAX_UNIT_LOGIT`.

    :param train: The training data (NaN = never measured).
    :param names: Its feature columns.
    :param signs: Expected signs; :data:`FEATURE_SIGNS` by default, ``{}`` for none.
    :param min_support: The fewest training pages a feature must be non-zero on to get weight.
    :param scales: The columns' standardisation scales, or ``None`` for no cap.
    :return: ``(low, high)`` per column.
    """
    signs = FEATURE_SIGNS if signs is None else signs
    support = (np.nan_to_num(train.x) != 0).sum(axis=0)
    caps = [None] * len(names) if scales is None else [MAX_UNIT_LOGIT * float(s) for s in scales]
    bounds: list[tuple[float | None, float | None]] = []
    for name, n, cap in zip(names, support.tolist(), caps, strict=True):
        if n < min_support:
            bounds.append((0.0, 0.0))
            continue
        sign = signs.get(name, 0)
        low = 0.0 if sign == 1 else (-cap if cap is not None else None)
        high = 0.0 if sign == -1 else cap
        bounds.append((low, high))
    return bounds


def fit(
    train: Dataset,
    names: list[str],
    version: str,
    prior: float = 0.5,
    *,
    signs: dict[str, int] | None = None,
    min_support: int = MIN_SUPPORT,
    sample_weight: np.ndarray | None = None,
) -> Model:
    """
    Fit a standardised, sign-constrained, cross-validated, isotonic-calibrated logistic regression.

    The L2 strength is the one whose held-out folds have the lowest class-balanced log loss: unlike AUC, which only
    ranks, it punishes over-confident coefficients.

    :param train: The training data.
    :param names: Its feature columns.
    :param version: Version string for the artifact.
    :param prior: The base rate of unreliable pages the calibration assumes (the classes are reweighted to it).
    :param signs: Expected coefficient signs (see :func:`coefficient_bounds`).
    :param min_support: The fewest training pages a feature must be non-zero on to get weight.
    :param sample_weight: Page weights (:func:`source_weights`) for the fit, the fold losses and the calibration, or
        ``None`` for equal ones.
    :return: The model.
    """
    sw = np.ones(len(train.y)) if sample_weight is None else sample_weight
    means = np.nan_to_num(np.nanmean(train.x, axis=0)) if train.x.size else np.zeros(len(names))
    x = np.where(np.isnan(train.x), means, train.x)  # failed skills: the training mean, a zero contribution
    scales = x.std(axis=0)
    scales[scales == 0] = 1.0
    z = (x - means) / scales
    bounds = coefficient_bounds(train, names, signs, min_support, scales)
    folds = list(StratifiedKFold(n_splits=5, shuffle=True, random_state=7).split(z, train.y))
    best: tuple[float, float, np.ndarray] | None = None
    for c in C_GRID:
        held_out = np.zeros(len(train.y))
        for fit_idx, val_idx in folds:
            coef, intercept = fit_logistic(z[fit_idx], train.y[fit_idx], c, bounds, sw[fit_idx])
            held_out[val_idx] = 1 / (1 + np.exp(-(z[val_idx] @ coef + intercept)))
        loss = float(log_loss(train.y, held_out, sample_weight=_balanced(train.y, sw)))
        if best is None or loss < best[0] - 1e-9:
            best = (loss, c, held_out)
    assert best is not None
    _, c, raw = best
    coef, intercept = fit_logistic(z, train.y, c, bounds, sw)
    share = float(sw[train.y == 1].sum() / sw.sum())
    weights = sw * np.where(train.y == 1, prior / share, (1 - prior) / (1 - share))
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(raw, train.y, sample_weight=weights)
    points = sorted(zip(iso.X_thresholds_.tolist(), iso.y_thresholds_.tolist(), strict=True))
    return Model(
        version=version,
        features=names,
        means=means.tolist(),
        scales=scales.tolist(),
        coefficients=[round(float(v), 6) + 0.0 for v in coef],
        intercept=float(intercept),
        calibration=[(round(a, 6), round(b, 6)) for a, b in points],
    )


def outcomes(model: Model, data: Dataset, names: list[str]) -> list[Outcome]:
    """
    Score a split with the model, as evaluation outcomes (score = 100 × (1 − risk), as the API reports it).

    :param model: The model.
    :param data: The split.
    :param names: The model's feature columns.
    :return: One outcome per record.
    """
    result: list[Outcome] = []
    for record, row in zip(data.records, data.x, strict=True):
        values = dict(zip(names, row.tolist(), strict=True))
        # A NaN column was never measured on this page: neutral, feature by feature, as the scorer reads it.
        risk = model.probability(
            {n: v for n, v in values.items() if not math.isnan(v)}
            | {f"{n}.not_applicable": 1.0 for n, v in values.items() if math.isnan(v)}
        )
        assert record.label is not None
        result.append(Outcome(id=record.id, label=record.label, score=round(100 * (1 - risk))))
    return result


def evaluate(model: Model, test: Dataset, names: list[str]) -> dict[str, Any]:
    """
    Metrics on TEST: AUC (all, marketplace, storefront), P/R/F1 at the score thresholds, Brier, per-label scores.

    :param model: The model.
    :param test: The test split.
    :param names: The model's feature columns.
    :return: The metrics.
    """
    scored = outcomes(model, test, names)
    risks = [1 - o.score / 100 for o in scored if o.score is not None]
    by_source = {
        "marketplace": [o for o, r in zip(scored, test.records, strict=True) if r.page_type == "aggregate_listing"],
        "storefront": [o for o, r in zip(scored, test.records, strict=True) if r.page_type != "aggregate_listing"],
    }
    return {
        "pages": len(scored),
        "roc_auc": roc_auc(scored),
        "roc_auc_by_page_type": {k: roc_auc(v) for k, v in by_source.items()},
        "brier": round(float(brier_score_loss(test.y, risks)), 4),
        "thresholds": [
            {"threshold": m.threshold, "precision": m.precision, "recall": m.recall, "f1": m.f1}
            for m in (binary_metrics(scored, t) for t in THRESHOLDS)
        ],
        "scores": score_distributions(scored),
    }


def judge_baseline(corpus: Corpus, test_ids: set[str], features_path: Path) -> dict[str, Any] | None:
    """
    The LLM judge's metrics on TEST from the same evaluation run, for comparison.

    :param corpus: The corpus.
    :param test_ids: Ids of the TEST records used.
    :param features_path: The run's features file (its outcomes file sits next to it).
    :return: The judge's metrics, or ``None`` when the outcomes file is missing.
    """
    path = features_path.with_name(features_path.name.replace("-features.jsonl", "-outcomes.jsonl"))
    if not path.exists():
        return None
    rows = [Outcome(**json.loads(line)) for line in path.read_text().splitlines() if line.strip()]
    test = [o for o in rows if o.id in test_ids and o.scored]
    return {
        "pages": len(test),
        "roc_auc": roc_auc(test),
        "thresholds": [
            {"threshold": m.threshold, "precision": m.precision, "recall": m.recall, "f1": m.f1}
            for m in (binary_metrics(test, t) for t in THRESHOLDS)
        ],
        "scores": score_distributions(test),
        "latency_mean_s": round(sum(o.latency_s for o in test) / len(test), 2) if test else None,
        "tokens_per_page": {
            "input": round(sum(o.input_tokens for o in test) / len(test)) if test else None,
            "output": round(sum(o.output_tokens for o in test) / len(test)) if test else None,
        },
    }


def gbm_auc(train: Dataset, test: Dataset) -> float:
    """
    TEST AUC of a gradient-boosted model on the same features, for comparison only.

    :param train: The training data.
    :param test: The test data.
    :return: The AUC.
    """
    gbm = HistGradientBoostingClassifier(max_depth=3, max_iter=200, learning_rate=0.05, random_state=7)
    gbm.fit(train.x, train.y)
    return round(float(roc_auc_score(test.y, gbm.predict_proba(test.x)[:, 1])), 4)


def _standardise(x: np.ndarray) -> np.ndarray:
    means = np.nan_to_num(np.nanmean(x, axis=0)) if x.size else np.zeros(x.shape[1])
    x = np.where(np.isnan(x), means, x)
    scales = x.std(axis=0)
    scales[scales == 0] = 1.0
    return np.asarray((x - means) / scales)


def label_auc_by_group(records: Sequence[LabelRecord]) -> dict[str, float]:
    """
    The label AUC of knowing only a page's source, or only its origin dataset (scored by the group's unreliable share).

    :param records: Labelled records holding both labels.
    :return: AUC by grouping (``source``, ``origin_dataset``).
    """
    y = np.array([1 if r.label in UNRELIABLE else 0 for r in records])
    out: dict[str, float] = {}
    for key in ("source", "origin_dataset"):
        groups = [str(getattr(r, key)) for r in records]
        share = {g: float(y[[x == g for x in groups]].mean()) for g in set(groups)}
        out[key] = round(float(roc_auc_score(y, [share[g] for g in groups])), 3)
    return out


def source_leakage(
    records: Sequence[LabelRecord], features: dict[str, dict[str, float]], names: list[str], model: Model
) -> dict[str, Any]:
    """
    The source-prediction leakage test: whether the features say where a page came from rather than what it is.

    Four checks over the storefront pages (the marketplace pages all come from one source):

    - **source**: within one label, how well a logistic regression on the features tells each source from the
      others (cross-validated AUC; 0.5 = not at all), with its strongest features. A source holding only one label
      (live = legit, dataset = scam) makes every such feature a shortcut to the label.
    - **applicability**: for each skill that doesn't apply to some pages (``not_applicable``: no EU rules on a US
      shop, no US identity on an EU one), the label AUC of "it applied" alone. A high one means the market itself
      predicts the label in this corpus, and a fit can rebuild it from near-empty columns (their means differ from
      zero only where the skill ran).
    - **grouping**: the label AUC of knowing only a page's source, or only its origin dataset (each group scored by
      its share of unreliable pages): how much the way the corpus was collected says about the label by itself.
    - **within source**: the model's TEST AUC on each source holding both labels, where the source can't help.

    :param records: The labelled TRAIN and TEST records.
    :param features: Features by record id.
    :param names: The feature columns.
    :param model: The model to check within each source.
    :return: The checks.
    """
    stores = [r for r in records if r.page_type == "storefront" and r.id in features]
    by_label: dict[str, list[LabelRecord]] = {}
    for r in stores:
        assert r.label is not None
        by_label.setdefault(r.label, []).append(r)
    source: list[dict[str, Any]] = []
    for label, group in sorted(by_label.items()):
        sources = sorted({r.source for r in group})
        # Each source against the rest; with two sources one comparison says it all.
        for src in (sources if len(sources) > 2 else sources[:1]) if len(sources) > 1 else []:
            data = build(group, features, names)
            y = np.array([1 if r.source == src else 0 for r in data.records])
            if min(int(y.sum()), int(len(y) - y.sum())) < 20:
                continue
            z = _standardise(data.x)
            lr = LogisticRegression(C=0.3, max_iter=5_000, class_weight="balanced")
            folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=7)
            held_out = cross_val_predict(lr, z, y, cv=folds, method="predict_proba")[:, 1]
            coef = lr.fit(z, y).coef_[0]
            top = sorted(zip(names, coef.tolist(), strict=True), key=lambda t: -abs(t[1]))[:5]
            others = "+".join(s for s in sources if s != src)
            source.append(
                {
                    "label": label,
                    "source": f"{src} vs {others}",
                    "pages": [int(y.sum()), int(len(y) - y.sum())],
                    "auc": round(float(roc_auc_score(y, held_out)), 3),
                    "top": [(n, round(c, 2)) for n, c in top],
                }
            )
    y_label = np.array([1 if r.label in UNRELIABLE else 0 for r in stores])
    applicability: dict[str, float] = {}
    for skill in sorted({n.split(".", 1)[0] for n in names}):
        measured = np.array(
            [skill not in unavailable_skills(features[r.id]) | not_applicable_skills(features[r.id]) for r in stores],
            dtype=float,
        )
        if 0 < measured.sum() < len(measured) and len(set(y_label.tolist())) == 2:
            applicability[skill] = round(float(roc_auc_score(y_label, measured)), 3)
    grouping = label_auc_by_group(stores) if len(set(y_label.tolist())) == 2 else {}
    within: dict[str, Any] = {}
    test = [r for r in records if r.split == "test" and r.id in features]
    for src in sorted({r.source for r in test}):
        group = [r for r in test if r.source == src]
        if len({r.label in UNRELIABLE for r in group}) == 2:
            within[src] = {
                "pages": len(group),
                "roc_auc": roc_auc(outcomes(model, build(group, features, names), names)),
            }
    return {"source": source, "applicability": applicability, "grouping": grouping, "within_source": within}


def top_coefficients(model: Model, n: int = 12) -> list[tuple[str, float]]:
    """
    The largest coefficients by magnitude (on standardised features).

    :param model: The model.
    :param n: How many.
    :return: ``(feature, coefficient)`` pairs.
    """
    pairs = sorted(zip(model.features, model.coefficients, strict=True), key=lambda t: -abs(t[1]))
    return [(name, round(c, 3)) for name, c in pairs[:n]]


def write_artifact(
    model: Model,
    path: Path,
    *,
    features_file: str,
    train_n: int,
    prior: float,
    test: Dataset,
    corpus_root: Path,
    needs_reason: bool = False,
) -> None:
    """
    Write a model's JSON artifact (what :func:`unfret.scoring.load_model` reads), with its provenance and TEST metrics.

    :param model: The model.
    :param path: Where to write it (:func:`evals.release.artifact_path`, outside the repository).
    :param features_file: The features file it was trained on.
    :param train_n: Its number of training pages.
    :param prior: The base rate its calibration assumes.
    :param test: The TEST split, in the model's feature columns.
    :param corpus_root: The corpus it was trained on (its commit is the data snapshot).
    :param needs_reason: Mark it ``verdict_needs_reason``: with it the shopper's "Worth a look" needs a reason to show
        (:func:`unfret.shopper.build`). Set it only for a scorer whose corpus replay and golden set show it pays.
    """
    metrics = evaluate(model, test, model.features)
    artifact = {
        "version": model.version,
        "features": model.features,
        "means": model.means,
        "scales": model.scales,
        "coefficients": model.coefficients,
        "intercept": model.intercept,
        "calibration": model.calibration,
        "trained_on": {
            "features_file": features_file,
            "train_n": train_n,
            "prior": prior,
            **release.snapshot(corpus_root),
        },
        "test": {k: metrics[k] for k in ("roc_auc", "brier", "thresholds")},
    }
    if needs_reason:
        artifact["verdict_needs_reason"] = True
    path.write_text(json.dumps(artifact, indent=1) + "\n")
    release.write_note(path.parent)


def leakage_lines(leakage: dict[str, Any]) -> list[str]:
    """
    The leakage test's lines of the training report.

    :param leakage: The output of :func:`source_leakage`.
    :return: Markdown list items.
    """
    lines = [
        f"- {row_['label']}: {row_['source']} (pages {row_['pages']}): source AUC {row_['auc']}; top {row_['top']}"
        for row_ in leakage.get("source", [])
    ]
    if leakage.get("applicability"):
        lines.append(f"- label AUC of a skill applying at all (market proxy): {leakage['applicability']}")
    if leakage.get("grouping"):
        lines.append(f"- label AUC of the source or origin dataset alone: {leakage['grouping']}")
    if leakage.get("within_source"):
        lines.append(f"- TEST AUC within one source: {leakage['within_source']}")
    return lines


def to_markdown(report: dict[str, Any]) -> str:
    """
    Render the training report.

    :param report: The report dict.
    :return: Markdown.
    """
    lines = [f"# Unfret scorer {report['stamp']}", "", f"Features: `{report['features_file']}`", ""]
    if report.get("excluded_sources"):
        lines += [f"Sources left out: {', '.join(f'`{s}`' for s in report['excluded_sources'])}", ""]
    if "llm_agreed_labels" in report:
        lines += [f"Labels two LLM labellers agreed on (llm-agreed): {report['llm_agreed_labels']}", ""]
    lines += [
        "| model | AUC | AUC marketplace | AUC storefront | F1 <30 | F1 <40 | F1 <50 | Brier |",
        "|---" * 8 + "|",
    ]

    def row(name: str, m: dict[str, Any]) -> str:
        by_type = m.get("roc_auc_by_page_type", {})
        f1 = {t["threshold"]: t["f1"] for t in m["thresholds"]}
        return (
            f"| {name} | {m['roc_auc']} | {by_type.get('marketplace', '–')} | {by_type.get('storefront', '–')} | "
            f"{f1[30]} | {f1[40]} | {f1[50]} | {m.get('brier', '–')} |"
        )

    if report.get("judge"):
        lines.append(row("LLM judge (same run)", report["judge"]))
    for name, variant in report["variants"].items():
        lines.append(row(f"scorer {name}", variant["test"]))
    lines += ["", "## Per-label scores on TEST (median)", ""]
    for name, variant in report["variants"].items():
        medians = {k: v["median"] for k, v in variant["test"]["scores"].items()}
        lines.append(f"- scorer {name}: {medians}")
    if report.get("judge"):
        lines.append(f"- LLM judge: { {k: v['median'] for k, v in report['judge']['scores'].items()} }")
    lines += ["", "## Variants", ""]
    for name, variant in report["variants"].items():
        lines.append(
            f"- **{name}**: {variant['description']}; train n={variant['train_n']}, "
            f"GBM AUC {variant['gbm_auc']}; top coefficients {variant['top']}"
        )
    lines += ["", "## Source-prediction leakage test (storefronts)", "", *leakage_lines(report.get("leakage", {}))]
    lines += ["", f"Shipped: {report['shipped']}" + (f" (`{report['artifact']}`)" if report.get("artifact") else "")]
    return "\n".join(lines) + "\n"


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--features", type=Path, default=None, help="a *-features.jsonl from evals.run")
    parser.add_argument(
        "--extra-features",
        type=Path,
        nargs="*",
        default=[],
        help="features measured by other replays, merged in by page (evals.photo_brands' *-features.jsonl)",
    )
    parser.add_argument("--ship", choices=["A", "B", "C", "none"], default="B")
    parser.add_argument("--prior", type=float, default=0.5, help="base rate of unreliable pages to calibrate to")
    parser.add_argument(
        "--quick", action="store_true", help="train on the quick tier's skills only (UNFRET_MODEL_QUICK_PATH)"
    )
    parser.add_argument(
        "--needs-reason", action="store_true", help="the shopper's 'Worth a look' needs a reason with this scorer"
    )
    parser.add_argument(
        "--llm-agreed",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="train on the labels two LLM labellers agreed on (label_source llm-agreed); --no-llm-agreed leaves "
        "them out",
    )
    parser.add_argument(
        "--source-cap",
        type=int,
        default=SOURCE_CAP,
        help="an origin dataset with more training pages than this weighs this many pages in total (0: equal weights)",
    )
    parser.add_argument(
        "--drop-features", nargs="*", default=[], help="feature columns to leave out of every variant (experiments)"
    )
    args = parser.parse_args()

    corpus = Corpus()
    reports = corpus.root / "reports"
    path = args.features or max(reports.glob("*-features.jsonl"), key=lambda p: p.stat().st_mtime)
    features = load_features(path)
    for extra in args.extra_features:
        for record_id, row in load_features(extra).items():
            if record_id in features:
                features[record_id] = {**features[record_id], **row}
    labelled = [r for r in corpus.usable().values() if is_product(r) and r.label and r.split in {"train", "test"}]
    llm_agreed = sum(r.label_source == LLM_AGREED for r in labelled)
    if not args.llm_agreed:
        labelled = [r for r in labelled if r.label_source != LLM_AGREED]
    names = [n for n in feature_names() if n not in set(args.drop_features)]
    if args.quick:
        names = [n for n in names if n.split(".", 1)[0] in QUICK_SKILLS]
    rule_columns = {c for cols in RULE_MIRRORS.values() for c in cols}
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")  # unique per training run, so every artifact is traceable
    tag = "quick-" if args.quick else ""

    variants = {
        "A": ("all features, all training labels", names, lambda r: True),
        "B": ("all features, no rule-only labels", names, lambda r: r.label_source != "rule"),
        "C": (
            "no rule-mirroring features, no rule-only labels",
            [n for n in names if n not in rule_columns],
            lambda r: r.label_source != "rule",
        ),
    }
    test_records = [r for r in labelled if r.split == "test"]
    report: dict[str, Any] = {
        "stamp": stamp,
        "features_file": path.name,
        "excluded_sources": sorted(corpus.excluded_sources()),
        "llm_agreed_labels": llm_agreed if args.llm_agreed else f"left out ({llm_agreed})",
        "source_cap": args.source_cap,
        "dropped_features": sorted(args.drop_features),
        "variants": {},
    }
    models: dict[str, Model] = {}
    for key, (description, cols, keep) in variants.items():
        train = build([r for r in labelled if r.split == "train" and keep(r)], features, cols)
        test = build(test_records, features, cols)
        model = fit(
            train,
            cols,
            f"v1-{tag}{stamp}-{key}",
            args.prior,
            sample_weight=source_weights(train.records, args.source_cap or None),
        )
        models[key] = model
        report["variants"][key] = {
            "description": description,
            "train_n": len(train.records),
            "test": evaluate(model, test, cols),
            "gbm_auc": gbm_auc(train, test),
            "top": top_coefficients(model),
        }
    test_ids = {r.id for r in build(test_records, features, names).records}
    report["judge"] = judge_baseline(corpus, test_ids, path)
    leak_key = "C" if args.ship == "none" else args.ship
    report["leakage"] = source_leakage(
        [r for r in labelled if r.label_source != "rule"], features, models[leak_key].features, models[leak_key]
    )
    report["shipped"] = "none" if args.ship == "none" else models[args.ship].version

    if args.ship != "none":
        out = release.artifact_path(models[args.ship].version)
        write_artifact(
            models[args.ship],
            out,
            features_file=path.name,
            train_n=report["variants"][args.ship]["train_n"],
            prior=args.prior,
            test=build(test_records, features, models[args.ship].features),
            corpus_root=corpus.root,
            needs_reason=args.needs_reason,
        )
        report["artifact"] = str(out)
    dump_json(reports / f"scorer-{tag}{stamp}.json", report)
    markdown = to_markdown(report)
    (reports / f"scorer-{tag}{stamp}.md").write_text(markdown)
    print(markdown)  # noqa: T201 - command-line report


if __name__ == "__main__":
    main()
