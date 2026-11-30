import json
from pathlib import Path

import pytest

from evals.corpus import EXCLUDE_ENV, Corpus, LabelRecord
from evals.remove_source import remove


def _record(record_id: str, dataset: str) -> LabelRecord:
    return LabelRecord(id=record_id, label="scam", label_source="dataset", source="live", origin_dataset=dataset)


@pytest.fixture
def corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Corpus:
    monkeypatch.delenv(EXCLUDE_ENV, raising=False)
    corpus = Corpus(tmp_path)
    corpus.add_many([(_record("a-1", "keep"), "<p>a</p>"), (_record("b-1", "gone"), "<p>b</p>")])
    return corpus


def test_usable_leaves_out_excluded_sources(corpus: Corpus, monkeypatch: pytest.MonkeyPatch) -> None:
    assert set(corpus.usable()) == {"a-1", "b-1"}
    (corpus.root / "excluded_sources.json").write_text(json.dumps({"gone": "terms pending"}))
    assert set(corpus.usable()) == {"a-1"}
    assert set(corpus.labels()) == {"a-1", "b-1"}  # the records stay
    monkeypatch.setenv(EXCLUDE_ENV, "keep, other")
    assert corpus.usable() == {}
    assert corpus.excluded_sources()["gone"] == "terms pending"


def test_remove_drops_pages_rows_and_lists(corpus: Corpus) -> None:
    (corpus.root / "excluded_sources.json").write_text(json.dumps({"gone": "terms pending"}))
    (corpus.root / "finding_labels.jsonl").write_text('{"id": "a-1"}\n{"id": "b-1"}\n')
    (corpus.root / "reports").mkdir()
    (corpus.root / "reports" / "x-features.jsonl").write_text('{"id": "b-1", "features": {}}\n')
    (corpus.root / "deep_label_pins.json").write_text(json.dumps({"b-1": "why", "a-1": "why"}))
    lst = corpus.root / "raw" / "url_lists" / "gone-list"
    lst.mkdir(parents=True)
    (lst / "2026-11-30.txt").write_text("shop.example\n")
    (corpus.root / "reports" / "hidden-ai-text").mkdir()
    (corpus.root / "reports" / "hidden-ai-text" / "gone-list.jsonl").write_text('{"id": "b-1"}\n')

    dry = remove(corpus, {"gone"}, ["gone-list"], dry_run=True)
    assert dry["label_records"] == 1
    assert set(corpus.labels()) == {"a-1", "b-1"}

    done = remove(corpus, {"gone"}, ["gone-list"])
    assert done["pages"] == 1
    assert set(corpus.labels()) == {"a-1"}
    assert not corpus.page_path("b-1").exists()
    assert corpus.page_path("a-1").exists()
    assert (corpus.root / "finding_labels.jsonl").read_text() == '{"id": "a-1"}\n'
    assert (corpus.root / "reports" / "x-features.jsonl").read_text() == ""
    assert json.loads((corpus.root / "deep_label_pins.json").read_text()) == {"a-1": "why"}
    assert not lst.exists()
    assert not (corpus.root / "reports" / "hidden-ai-text" / "gone-list.jsonl").exists()
    assert json.loads((corpus.root / "excluded_sources.json").read_text()) == {}
