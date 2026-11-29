"""
The feature scorer: skill features → a calibrated probability that a page is unreliable (junk or scam).

A small logistic regression trained on the labelled corpus (``evals/train.py``) and shipped as a JSON artifact
(``model.json``): feature names, scaling, coefficients and an optional isotonic calibration table. Inference is
plain Python, so production needs no ML library. Because the model is linear, each feature's contribution to the
score is exact, and that is the ``weight`` of the flags: why a page scored as it did.

The score is deterministic (same features, same score), so page text can only move it through features, not by
talking to an LLM judge.

The artifacts in this package are the **open baseline**, what a self-hosted server runs. Retrained scorers are kept
out of this repository (``evals.release``); a server runs one when ``UNFRET_MODEL_PATH`` (and, for the quick tier,
``UNFRET_MODEL_QUICK_PATH``) names its file (:func:`configured_path`). The version a server runs is in the artifact
and in ``/v1/health`` (``model_version``, ``quick_model_version``).
"""

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from unfret.config import settings

if TYPE_CHECKING:  # the graph imports this module, so no runtime import back into it
    from unfret.graph.state import Finding

# The full scorer's slot, and its open baseline artifact (UNFRET_MODEL_PATH replaces it: configured_path).
MODEL_PATH = Path(__file__).with_name("model.json")
# The quick tier skips the skills that look the shop up elsewhere, so it has its own model trained on exactly the
# features it computes (scoring a missing feature as 0 would read "never checked" as "absent").
# UNFRET_MODEL_QUICK_PATH replaces it; without either, the quick tier falls back to the full scorer.
MODEL_QUICK_PATH = Path(__file__).with_name("model-quick.json")


@dataclass(frozen=True)
class Flag:
    """A signal that moved the score, with evidence a person can check."""

    type: str
    evidence: str
    weight: float


@dataclass(frozen=True)
class Assessment:
    """The scorer's output."""

    risk_score: float
    confidence: float
    flags: list[Flag] = field(default_factory=list)
    model_version: str = ""
    # A key skill (the content read) failed: the score rests on partial evidence, confidence is capped, and an
    # automated caller should not "allow" on it alone.
    degraded: bool = False


# Features that can only mean more risk, whatever an artifact trained before the constraint learned: a payment you
# can't get back mentioned on the page (next to others or not) is never a sign of a good shop. A negative weight
# (a retrain fitted one to the corpus's honest shops that list bank transfer) is scored as 0; evals.train
# constrains it the same way (FEATURE_SIGNS).
RISK_ONLY: frozenset[str] = frozenset({"payment_methods.irreversible", "payment_methods.irreversible_only"})


@dataclass(frozen=True)
class Model:
    """A trained linear model, loaded from its JSON artifact."""

    version: str
    features: list[str]
    means: list[float]
    scales: list[float]
    coefficients: list[float]
    intercept: float
    calibration: list[tuple[float, float]]  # isotonic (raw probability, calibrated) points, ascending
    # The shopper's "Worth a look" needs a reason with this scorer (artifact key ``verdict_needs_reason``, see
    # :func:`unfret.shopper.build`): measured per scorer, since a weaker scorer leaves more scams at that band.
    needs_reason: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Model:
        """
        Build a model from its artifact.

        :param data: The parsed ``model.json``.
        :return: The model.
        :raises ValueError: If the artifact is inconsistent.
        """
        n = len(data["features"])
        if not (len(data["means"]) == len(data["scales"]) == len(data["coefficients"]) == n):
            raise ValueError("model artifact: feature, scaling and coefficient lengths differ")
        return cls(
            version=str(data["version"]),
            features=list(data["features"]),
            means=[float(v) for v in data["means"]],
            scales=[float(v) or 1.0 for v in data["scales"]],
            coefficients=[
                max(float(v), 0.0) if name in RISK_ONLY else float(v)
                for name, v in zip(data["features"], data["coefficients"], strict=True)
            ],
            intercept=float(data["intercept"]),
            calibration=[(float(x), float(y)) for x, y in data.get("calibration", [])],
            needs_reason=bool(data.get("verdict_needs_reason", False)),
        )

    def contributions(self, features: dict[str, float]) -> list[float]:
        """
        Each feature's contribution to the log-odds (standardised value times coefficient).

        A skill that ran but had nothing to report leaves its features out, and training read those as 0, so
        missing ones count as 0. A skill that *failed* (it reports ``<skill>.unavailable``) never measured
        anything: its features are scored at the training mean, a contribution of 0, so a failure (an LLM outage,
        a timeout) can't make a page look safer than its evidence says. A skill whose rules don't apply to the page
        (``<skill>.not_applicable``, e.g. EU requirements on a US shop) is scored the same way, and so is a single
        feature that doesn't apply (``<skill>.<feature>.not_applicable``, e.g. an EU imprint on a US shop).

        :param features: Skill features.
        :return: One contribution per model feature.
        """
        neutral = neutral_features(features, self.features)
        return [
            0.0 if name in neutral else c * (features.get(name, 0.0) - m) / s
            for name, m, s, c in zip(self.features, self.means, self.scales, self.coefficients, strict=True)
        ]

    def probability(self, features: dict[str, float]) -> float:
        """
        The calibrated probability that the page is unreliable.

        :param features: Skill features.
        :return: A probability between 0 and 1.
        """
        logit = self.intercept + sum(self.contributions(features))
        raw = 1 / (1 + math.exp(-max(min(logit, 30.0), -30.0)))
        return _interpolate(self.calibration, raw) if self.calibration else raw


_UNAVAILABLE_SUFFIX = ".unavailable"  # = f".{unfret.graph.skills.UNAVAILABLE}" (no import: the graph imports us)
# Skills whose failure makes an assessment unreliable: the content read carries most of the model's weight.
KEY_SKILLS = frozenset({"content"})


def unavailable_skills(features: dict[str, float]) -> set[str]:
    """
    The skills that failed or timed out on this page.

    :param features: Skill features (a failed skill reports only ``<skill>.unavailable``).
    :return: Their names.
    """
    return {
        name.removesuffix(_UNAVAILABLE_SUFFIX) for name, v in features.items() if v and name.endswith(".unavailable")
    }


_NOT_APPLICABLE_SUFFIX = ".not_applicable"  # = f".{unfret.graph.skills.NOT_APPLICABLE}"


def not_applicable_skills(features: dict[str, float]) -> set[str]:
    """
    The skills whose rules don't apply to this page (they report ``<skill>.not_applicable``).

    :param features: Skill features.
    :return: Their names.
    """
    return {
        skill
        for name, v in features.items()
        if v
        and name.endswith(_NOT_APPLICABLE_SUFFIX)
        and "." not in (skill := name.removesuffix(_NOT_APPLICABLE_SUFFIX))
    }


def not_applicable_features(features: dict[str, float], names: Iterable[str]) -> set[str]:
    """
    The features whose rules don't apply to this page.

    That is every feature of a skill that doesn't apply, and single features reported as
    ``<skill>.<feature>.not_applicable``.

    :param features: Skill features.
    :param names: The feature names to check.
    :return: Those of ``names`` that don't apply.
    """
    skills = not_applicable_skills(features)
    return {n for n in names if n.split(".", 1)[0] in skills or features.get(n + _NOT_APPLICABLE_SUFFIX)}


def neutral_features(features: dict[str, float], names: Iterable[str]) -> set[str]:
    """
    The features scored as neutral (at the training mean): never measured, or not applicable to this page.

    :param features: Skill features.
    :param names: The feature names to check.
    :return: Those of ``names`` that are neutral.
    """
    names = list(names)
    failed = unavailable_skills(features)
    return {n for n in names if n.split(".", 1)[0] in failed} | not_applicable_features(features, names)


def _interpolate(points: list[tuple[float, float]], x: float) -> float:
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if x <= x1:
            return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


class ScorerVersions(TypedDict):
    """The scorers a server runs, by version (``None``: no scorer)."""

    model_version: str | None
    quick_model_version: str | None


def configured_path(path: Path) -> Path:
    """
    The artifact a scorer slot loads: the operator's own when one is configured, otherwise the baseline.

    :param path: The slot, :data:`MODEL_PATH` or :data:`MODEL_QUICK_PATH` (any other path is its own artifact).
    :return: ``UNFRET_MODEL_PATH`` / ``UNFRET_MODEL_QUICK_PATH`` when set for that slot, else ``path``.
    """
    configured = {MODEL_PATH: settings.model_path, MODEL_QUICK_PATH: settings.model_quick_path}.get(path, "")
    return Path(configured.strip()) if configured.strip() else path


@cache
def load_model(path: Path = MODEL_PATH) -> Model | None:
    """
    Load a scorer, once per process: the configured artifact for its slot (:func:`configured_path`) or the baseline.

    :param path: The slot or artifact path.
    :return: The model, or ``None`` when no artifact is shipped (the LLM judge scores instead).
    :raises FileNotFoundError: If ``UNFRET_MODEL_PATH`` or ``UNFRET_MODEL_QUICK_PATH`` names a missing file: a
        server told to run a particular scorer never quietly runs another.
    """
    source = configured_path(path)
    if source != path and not source.is_file():
        raise FileNotFoundError(f"scorer artifact {source} (UNFRET_MODEL_PATH / UNFRET_MODEL_QUICK_PATH) is missing")
    if not source.exists():
        return None
    return Model.from_dict(json.loads(source.read_text()))


def check_models(known_features: set[str]) -> ScorerVersions:
    """
    Load both scorers at start-up, so a bad configured artifact stops the service before it takes traffic.

    A configured artifact that is missing, malformed or made for other skills would otherwise fail (or score
    wrongly) on the first check.

    :param known_features: Every feature the skills produce.
    :return: The versions that run: ``model_version`` and ``quick_model_version`` (the quick tier falls back to the
        full scorer), ``None`` without a scorer.
    :raises ValueError: If a configured artifact names features no skill produces (it was trained for other code).
    """
    full = load_model()
    quick = load_model(MODEL_QUICK_PATH) or full
    for slot, model in ((MODEL_PATH, full), (MODEL_QUICK_PATH, quick)):
        unknown = sorted(set(model.features) - known_features) if model else []
        if unknown and configured_path(slot) != slot:
            raise ValueError(f"scorer {model.version if model else ''} uses features no skill produces: {unknown}")
    return running_versions()


def running_versions() -> ScorerVersions:
    """
    The versions of the scorers this process runs, for ``/v1/health``.

    :return: ``model_version`` and ``quick_model_version`` (``None`` without a scorer, or one that can't be loaded).
    """
    try:
        full = load_model()
        quick = load_model(MODEL_QUICK_PATH) or full
    except OSError, ValueError, KeyError, TypeError:  # start-up refuses these (check_models)
        return ScorerVersions(model_version=None, quick_model_version=None)
    return ScorerVersions(
        model_version=full.version if full else None, quick_model_version=quick.version if quick else None
    )


def _evidence(name: str, skill_findings: list[Finding]) -> str:
    # The finding of the feature's own type (html_source_signals.timer_app ↔ "timer_app"), else the first whose type
    # shares a word with it (listing.discount_pct ↔ "discount"); otherwise none. Never the raw value: clients show
    # the flag's human label (unfret.shopper.label_flags) instead.
    feature = name.split(".", 1)[-1]
    for f in skill_findings:
        if f.type == feature:
            return f.evidence
    words = set(feature.split("_"))
    for f in skill_findings:
        if words & set(f.type.split("_")):
            return f.evidence
    return ""


def score(
    features: dict[str, float], findings: list[Finding] | None = None, model: Model | None = None
) -> Assessment | None:
    """
    Score a page from its skill features.

    ``confidence`` combines how decisive the probability is (``|2p - 1|``) with how many of the model's features
    were measured on this page (a page where most skills found nothing to measure is scored, but less surely).
    ``flags`` are the measured features that pushed the score towards unreliable, strongest first, each with the
    matching skill's finding as evidence where there is one. Features absent from ``features`` are never flagged.

    :param features: The skill features from the graph state.
    :param findings: The skill findings, used as evidence for the flags.
    :param model: The model to use; the shipped one by default.
    :return: The assessment, or ``None`` when no model is available.
    """
    model = model or load_model()
    if model is None:
        return None
    risk = model.probability(features)
    failed = unavailable_skills(features)
    # A feature counts as measured when its skill measured it, or when it doesn't apply to the page.
    settled = not_applicable_features(features, model.features)
    measured = sum(
        1 for name in model.features if (name in features and name.split(".", 1)[0] not in failed) or name in settled
    ) / len(model.features)
    confidence = abs(2 * risk - 1) * (0.5 + 0.5 * measured)
    degraded = bool(failed & KEY_SKILLS)
    if degraded:
        confidence = min(confidence, 0.3)

    by_skill: dict[str, list[Finding]] = {}
    for f in findings or []:
        by_skill.setdefault(f.skill, []).append(f)
    contributions = sorted(
        zip(model.features, model.contributions(features), strict=True), key=lambda t: t[1], reverse=True
    )
    flags: list[Flag] = []
    for name, contribution in contributions:
        if contribution <= 0.05 or len(flags) >= 6:
            break
        if not features.get(name):
            # Not measured, or absent (0): the model may lean on an absence, but "Countdown timer" on a page without
            # one reads as an accusation. Absences that matter surface as plain reasons (unfret.shopper) instead.
            continue
        evidence = _evidence(name, by_skill.get(name.split(".", 1)[0], []))
        flags.append(Flag(type=name, evidence=evidence, weight=round(contribution, 3)))
    return Assessment(
        risk_score=round(risk, 4),
        confidence=round(confidence, 4),
        flags=flags,
        model_version=model.version,
        degraded=degraded,
    )
