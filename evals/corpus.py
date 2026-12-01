"""
The corpus on disk: ``pages/<id>.html``, ``labels.jsonl`` and ``review_queue.jsonl``.

Every page has exactly one record in ``labels.jsonl``. Records are rewritten in full on update, which is fine at
corpus sizes of a few thousand pages and keeps the files diff-friendly in the corpus's own git repository.
"""

import fcntl
import hashlib
import json
import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from evals.config import eval_settings

Label = Literal["legit", "junk", "scam"]
SOURCES: frozenset[str] = frozenset({"dataset", "rule", "llm", "agreed", "human", "llm-agreed"})
LLM_SOURCE = "llm:"  # an LLM labeller's labels: ``llm:<model>:<prompt version>`` (evals.llm_label)
# Two LLM labellers agreed on a page no person labelled (``evals.llm_label agreed``): a label for the binary scorer
# (``evals.train --no-llm-agreed`` leaves them out), but its level stays a proposal for the level classifier.
LLM_AGREED = "llm-agreed"


def _label_source(value: str) -> str:
    if value in SOURCES or value.startswith(LLM_SOURCE):
        return value
    msg = f"unknown label source {value!r}"
    raise ValueError(msg)


LabelSource = Annotated[str, AfterValidator(_label_source)]


def is_llm(source: str | None) -> bool:
    """Whether a label source is an LLM's (``llm``, or an LLM labeller's ``llm:<model>:<prompt>``)."""
    return source is not None and (source == "llm" or source.startswith(LLM_SOURCE))


Split = Literal["train", "test", "gold-cal", "gold-lock"]
# The human gold set (Floris labels it blind, ``make deep-label-gold``): a calibration part that may be looked at and
# tuned on, and a lockbox looked at once per prompt version. Gold pages are pinned there (``split_pin``) and are never
# training data, few-shot examples or tuning input: :meth:`Corpus.usable` leaves them out, as do the LLM labeller's
# and the labelling queue's page lists. Only the gold tooling reads them (``labels()``, :func:`is_gold`).
GOLD_CAL = "gold-cal"
GOLD_LOCK = "gold-lock"
GOLD_SPLITS: frozenset[str] = frozenset({GOLD_CAL, GOLD_LOCK})
UNRELIABLE: frozenset[str] = frozenset({"junk", "scam"})
# Page classes. ``product`` is every product page (``aggregate_listing``, ``storefront``, or no page type recorded):
# the shipped scorers, product metrics and the product split only ever see those. The new classes each have their
# own labels, split strata and reports.
PRODUCT_CLASS = "product"
NEW_CLASSES: tuple[str, ...] = ("p2p_listing", "service_site", "service_listing")
PAGE_CLASSES: tuple[str, ...] = (PRODUCT_CLASS, *NEW_CLASSES)


class LabelRecord(BaseModel):
    """Ground truth and provenance for one corpus page."""

    id: str
    label: Label | None = Field(
        default=None,
        description="The legacy label (legit, junk, scam): None while no source is confident enough. For pages "
        "labelled with a level it is derived from the level (:func:`legacy_label`).",
    )
    label_source: LabelSource | None = None
    level: int | None = Field(
        default=None,
        ge=0,
        le=4,
        description="The overall risk level, higher is worse (0 none, 1 manipulation, 2 overpaying, 3 doesn't "
        "work, 4 won't arrive), from the level-labelling batches on. "
        "The OVERALL level, not the most serious single finding.",
    )
    level_source: LabelSource | None = None
    level_bound: tuple[int, int] | None = Field(
        default=None,
        description="What the page's source alone says about its level, as (lowest, highest), when it gives neither "
        "a level nor a legacy label: e.g. (0, 3) for a member of a buyer-protection scheme, which can still have "
        "level 1-3 problems. Only a bound: such a page has no ``label``, so the binary scorer and the evals that "
        "read ``label`` never see it as legit; the level classifier trains only the thresholds it settles.",
    )
    split_pin: Split | None = Field(
        default=None,
        description="A split its source fixed, which ``make split`` keeps: a held-out test set (entries a list "
        "added after its first snapshot, a sample kept out of training), a snapshot kept for training, or the "
        "human gold set (``gold-cal`` / ``gold-lock``, kept even on a page without a label yet).",
    )
    confidence: float = 0.0
    platform: str = Field(default="", description="Marketplace name, or empty for a brand's own shop.")
    page_type: str = Field(
        default="", description="Expected page type: storefront, aggregate_listing, or one of the new classes."
    )
    source: str = Field(description="How the HTML was obtained: dataset, wayback or synthetic.")
    origin_dataset: str
    origin_url: str = ""
    origin_id: str = ""
    collected_at: str = ""
    notes: str = ""
    # Second opinion, kept alongside the final label so agreement can be recomputed.
    prior_label: Label | None = Field(default=None, description="The dataset or rule label before review.")
    llm_label: Label | None = None
    llm_confidence: float = 0.0
    llm_reason: str = ""
    # Training support for the feature scorer.
    split: Split | None = Field(
        default=None, description="Fixed, seeded train/test split (or the gold set's pin); None while unlabelled."
    )
    rule_features: list[str] = Field(
        default_factory=list, description="Features a labelling rule used; exclude or check them when training."
    )


# Levels are ordinal, higher is worse: 0 none, 1 manipulation, 2 overpaying, 3 doesn't work, 4 won't arrive. The
# ordinal scorer learns P(level >= k) for k = 1..4.
# What an old label says about the level, as (lowest, highest): the old labels only mean "something wrong" or not.
# scam = 4; junk = deceptively or badly represented (Floris): manipulation, overpaying or doesn't work (not a shop that
# may not deliver); legit = not misrepresented: no concern, or pressure or overpaying at most.
LEGACY_LEVELS: dict[str, tuple[int, int]] = {"scam": (4, 4), "junk": (1, 3), "legit": (0, 2)}


def legacy_label(level: int) -> Label:
    """
    The legacy label for a level label, so the binary scorer keeps training on new labels.

    :param level: 0–4.
    :return: legit for no concern, scam for level 4, junk for levels 1–3 (deceptively or badly represented).
    """
    return "legit" if level == 0 else "scam" if level == 4 else "junk"


def proposal(record: LabelRecord) -> bool:
    """
    Whether a page's level is an LLM labeller's proposal no person has confirmed yet (``make deep-label``).

    Two labellers agreeing (:data:`LLM_AGREED`) is still no person: its level is a proposal too.
    """
    return (
        record.level is not None
        and (is_llm(record.level_source) or record.level_source == LLM_AGREED)
        and record.label_source != "human"
    )


def confirmed_level(record: LabelRecord) -> int | None:
    """
    A record's level label, or ``None`` for none or an unconfirmed LLM proposal (:func:`proposal`).

    Only these count as level labels for the level classifier, its threshold and the level judge's examples.

    :param record: The record.
    :return: 0–4, or ``None``.
    """
    return None if proposal(record) else record.level


def level_bounds(record: LabelRecord) -> tuple[int, int] | None:
    """
    What a record's labels say about its level: exact for a level label, a range for an old one.

    An unconfirmed LLM level proposal (:func:`proposal`) says nothing beyond the page's source bound
    (``level_bound``, if any), nor does the legacy label derived from it: both wait for a person in
    ``make deep-label``. A page with only a source's bound (``level_bound``, no level and no legacy label) gives that
    bound.

    :param record: The record.
    :return: ``(lowest, highest)``, or ``None`` when unlabelled or only proposed (without a bound).
    """
    if proposal(record):
        return record.level_bound
    if record.level is not None:
        return record.level, record.level
    if record.label is not None:
        return LEGACY_LEVELS[record.label]
    return record.level_bound


def page_class(record: LabelRecord) -> str:
    """
    The page class a record belongs to: one of :data:`NEW_CLASSES`, or :data:`PRODUCT_CLASS` for everything else.

    :param record: The record.
    :return: The class name.
    """
    return record.page_type if record.page_type in NEW_CLASSES else PRODUCT_CLASS


def is_gold(record: LabelRecord) -> bool:
    """Whether a page is in the human gold set (pinned to ``gold-cal`` or ``gold-lock``): never trained or tuned on."""
    return record.split_pin in GOLD_SPLITS or record.split in GOLD_SPLITS


def is_product(record: LabelRecord) -> bool:
    """Whether a record is a product page (the class every product scorer and report is limited to)."""
    return page_class(record) == PRODUCT_CLASS


def _unset_optional(record: LabelRecord) -> set[str] | None:
    exclude = {"level", "level_source"} if record.level is None and record.level_source is None else set()
    exclude |= {name for name in ("level_bound", "split_pin") if getattr(record, name) is None}
    return exclude or None


EXCLUDED_SOURCES = "excluded_sources.json"
EXCLUDE_ENV = "UNFRET_EXCLUDE_SOURCES"


class QueueItem(BaseModel):
    """A page that needs a human decision, and why."""

    id: str
    reason: str
    priority: float


def page_id(prefix: str, key: str) -> str:
    """Stable page id from a source prefix and the page's origin URL or ASIN."""
    return f"{prefix}-{hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:12]}"


def now_iso() -> str:
    """Current UTC time as an ISO 8601 string."""
    return datetime.now(UTC).isoformat(timespec="seconds")


class Corpus:
    """Read and write access to a corpus directory."""

    def __init__(self, root: Path | None = None) -> None:
        """
        Open (and create if needed) a corpus directory.

        :param root: The corpus directory; defaults to ``UNFRET_CORPUS_DIR``.
        """
        self.root = root or eval_settings.corpus_dir
        self.pages_dir = self.root / "pages"
        self.pages_dir.mkdir(parents=True, exist_ok=True)
        self.labels_path = self.root / "labels.jsonl"
        self.queue_path = self.root / "review_queue.jsonl"
        self._lock_path = self.root / ".labels.lock"
        self.features_path = self.root / "features.jsonl"

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Hold an exclusive lock on the label files, so concurrent source scripts don't overwrite each other."""
        with self._lock_path.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def page_path(self, record_id: str) -> Path:
        """Path of a page's HTML file."""
        return self.pages_dir / f"{record_id}.html"

    def read_page(self, record_id: str) -> str:
        """Return a page's HTML."""
        return self.page_path(record_id).read_text(encoding="utf-8", errors="replace")

    def labels(self) -> dict[str, LabelRecord]:
        """All label records, keyed by id."""
        if not self.labels_path.exists():
            return {}
        records = (LabelRecord.model_validate_json(line) for line in self.labels_path.read_text().splitlines())
        return {r.id: r for r in records}

    def excluded_sources(self) -> dict[str, str]:
        """
        Sources (``origin_dataset``) that training and evaluation must leave out, and why.

        Listed in the corpus's ``excluded_sources.json`` (``{origin_dataset: reason}``, e.g. a source whose terms
        are not settled yet), plus any named in ``UNFRET_EXCLUDE_SOURCES`` (comma-separated) for one run. The pages
        and labels stay in the corpus: only :meth:`usable` leaves them out.

        :return: ``{origin_dataset: reason}``.
        """
        path = self.root / EXCLUDED_SOURCES
        listed: dict[str, str] = json.loads(path.read_text()) if path.exists() else {}
        extra = (name.strip() for name in os.environ.get(EXCLUDE_ENV, "").split(","))
        return {**listed, **{name: f"{EXCLUDE_ENV}" for name in extra if name and name not in listed}}

    def usable(self) -> dict[str, LabelRecord]:
        """
        The records training and evaluation may use: :meth:`labels` without the excluded sources and the gold set.

        The gold set (:func:`is_gold`) is measured only by its own tooling, so no scorer, classifier or report trains,
        tunes or looks at it by accident. Read-modify-write code must keep using :meth:`labels`, or it would drop the
        excluded records from the file.

        :return: The records, keyed by id.
        """
        excluded = self.excluded_sources()
        return {k: r for k, r in self.labels().items() if r.origin_dataset not in excluded and not is_gold(r)}

    def gold_ids(self) -> set[str]:
        """The pages of the human gold set (:func:`is_gold`), which LLM labellers, examples and queues leave out."""
        return {k for k, r in self.labels().items() if is_gold(r)}

    def write_labels(self, records: Iterable[LabelRecord]) -> None:
        """Replace ``labels.jsonl`` with ``records``, sorted by id."""
        # The level fields only on records that have a level, and the bound and pin only where set, so older
        # records stay byte-for-byte the same.
        lines = [r.model_dump_json(exclude=_unset_optional(r)) for r in sorted(records, key=lambda r: r.id)]
        tmp = self.labels_path.with_suffix(".tmp")
        tmp.write_text("".join(f"{line}\n" for line in lines))
        tmp.replace(self.labels_path)

    def add(self, record: LabelRecord, html: str) -> None:
        """
        Store a page and its record, replacing an earlier version with the same id.

        :param record: The page's label record.
        :param html: The page's HTML.
        """
        self.add_many([(record, html)])

    def add_many(self, items: Iterable[tuple[LabelRecord, str]]) -> int:
        """
        Store several pages with one rewrite of ``labels.jsonl``.

        :param items: Pairs of label record and HTML.
        :return: The number of pages stored.
        """
        pairs = list(items)
        for record, html in pairs:
            self.page_path(record.id).write_text(html, encoding="utf-8")
        with self.locked():
            records = self.labels()
            records.update((record.id, record) for record, _ in pairs)
            self.write_labels(records.values())
        return len(pairs)

    def update(self, records: Iterable[LabelRecord]) -> None:
        """
        Replace existing records (matched by id) under the lock, leaving all others untouched.

        :param records: The updated records.
        """
        with self.locked():
            current = self.labels()
            current.update((r.id, r) for r in records)
            self.write_labels(current.values())

    def features(self) -> dict[str, dict[str, object]]:
        """Computed per-item features (``features.jsonl``), keyed by id."""
        if not self.features_path.exists():
            return {}
        rows = (json.loads(line) for line in self.features_path.read_text().splitlines())
        return {str(row["id"]): row["features"] for row in rows}

    def write_features(self, features: dict[str, dict[str, object]]) -> None:
        """
        Merge ``features`` into ``features.jsonl`` (replacing items with the same id).

        :param features: Feature dicts keyed by item id.
        """
        with self.locked():
            merged = {**self.features(), **features}
            lines = (json.dumps({"id": k, "features": v}, sort_keys=True) for k, v in sorted(merged.items()))
            self.features_path.write_text("".join(f"{line}\n" for line in lines))

    def queue(self) -> list[QueueItem]:
        """The review queue, highest priority first."""
        if not self.queue_path.exists():
            return []
        items = [QueueItem.model_validate_json(line) for line in self.queue_path.read_text().splitlines()]
        return sorted(items, key=lambda i: -i.priority)

    def write_queue(self, items: Iterable[QueueItem]) -> None:
        """Replace the review queue."""
        lines = [i.model_dump_json() for i in sorted(items, key=lambda i: -i.priority)]
        self.queue_path.write_text("".join(f"{line}\n" for line in lines))


def dump_json(path: Path, data: object) -> None:
    """Write ``data`` as indented JSON."""
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
