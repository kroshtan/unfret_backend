"""
Remove a source from the corpus completely: its pages, label records, every per-page row and its URL lists.

For a source whose use has to be undone (its terms changed, or a permission was refused). The pages are those whose
``origin_dataset`` is one of ``--dataset``; their ids are dropped from every ``*.jsonl`` file in the corpus (label
records, queues, decisions, finding labels, features, eval outcomes: any row with that ``id``) and from
``deep_label_pins.json``. ``--list`` names URL lists (:mod:`evals.sources.url_list`) whose folder
(``raw/url_lists/<name>``), report folder and hidden-text matches go too. The sources are also taken off
``excluded_sources.json``. Retrain afterwards (``make train``) and release the new scorer: a scorer trained before
still learned from the source. Commit the result in the corpus repository; its git history still holds the data.

Usage: ``uv run python -m evals.remove_source --dataset NAME [--dataset ...] [--list NAME ...] [--dry-run]``.
"""

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

import structlog

from evals.corpus import EXCLUDED_SOURCES, Corpus, dump_json
from evals.sources.url_list import LISTS

logger = structlog.get_logger("unfret.evals")


def _drop_rows(path: Path, ids: set[str], *, dry_run: bool) -> int:
    """Drop the lines of a JSONL file whose ``id`` is in ``ids``; return how many."""
    kept, dropped = [], 0
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        try:
            row = json.loads(line)
        except ValueError:
            kept.append(line)
            continue
        if isinstance(row, dict) and row.get("id") in ids:
            dropped += 1
        else:
            kept.append(line)
    if dropped and not dry_run:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text("".join(kept), encoding="utf-8")
        tmp.replace(path)
    return dropped


def _drop_everywhere(corpus: Corpus, ids: set[str], *, dry_run: bool) -> dict[str, int]:
    """Drop the pages' rows from every JSONL file but ``labels.jsonl`` and from ``deep_label_pins.json``."""
    rows: dict[str, int] = {}
    for path in sorted(corpus.root.rglob("*.jsonl")):
        if ".git" in path.parts or path == corpus.labels_path:
            continue
        if n := _drop_rows(path, ids, dry_run=dry_run):
            rows[str(path.relative_to(corpus.root))] = n
    pins_path = corpus.root / "deep_label_pins.json"
    if pins_path.exists():
        pins = json.loads(pins_path.read_text())
        if n := len(set(pins) & ids):
            rows["deep_label_pins.json"] = n
            if not dry_run:
                dump_json(pins_path, {k: v for k, v in pins.items() if k not in ids})
    return rows


def remove(corpus: Corpus, datasets: set[str], lists: list[str], *, dry_run: bool = False) -> dict[str, Any]:
    """
    Remove the sources' pages, rows and lists.

    :param corpus: The corpus.
    :param datasets: The ``origin_dataset`` values.
    :param lists: URL list names.
    :param dry_run: Only count.
    :return: What was (or would be) removed.
    """
    with corpus.locked():
        records = corpus.labels()
        ids = {k for k, r in records.items() if r.origin_dataset in datasets}
        if not dry_run:
            corpus.write_labels(r for k, r in records.items() if k not in ids)
    pages = [p for i in ids if (p := corpus.page_path(i)).exists()]
    rows = _drop_everywhere(corpus, ids, dry_run=dry_run)
    folders = [p for name in lists for p in (corpus.root / LISTS / name, corpus.root / "reports" / name) if p.exists()]
    files = [p for name in lists if (p := corpus.root / "reports" / "hidden-ai-text" / f"{name}.jsonl").exists()]
    excluded_path = corpus.root / EXCLUDED_SOURCES
    if not dry_run:
        for p in pages + files:
            p.unlink()
        for p in folders:
            shutil.rmtree(p)
        if excluded_path.exists():
            excluded = json.loads(excluded_path.read_text())
            dump_json(excluded_path, {k: v for k, v in excluded.items() if k not in datasets})
    return {
        "label_records": len(ids),
        "pages": len(pages),
        "rows": rows,
        "folders": [str(p.relative_to(corpus.root)) for p in folders],
        "files": [str(p.relative_to(corpus.root)) for p in files],
        "dry_run": dry_run,
    }


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--dataset", action="append", required=True, help="origin_dataset to remove (repeatable)")
    parser.add_argument("--list", action="append", default=[], help="URL list name to remove (repeatable)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(json.dumps(remove(Corpus(), set(args.dataset), args.list, dry_run=args.dry_run), indent=2))  # noqa: T201


if __name__ == "__main__":
    main()
