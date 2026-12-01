"""The human gold set: pinned out of train and test, out of every queue and LLM labeller, labelled blind."""

import json
from pathlib import Path

import pytest

from evals import candidates as cand
from evals import llm_label
from evals.corpus import GOLD_CAL, GOLD_LOCK, Corpus, LabelRecord, is_gold
from evals.sources.deep_candidates import DATASET
from evals.split import assign_splits

FINDING = {"skill": "eu_registry", "type": "imprint", "evidence": "No company identity (imprint) found."}
QUOTE = {"skill": "content", "type": "quote", "evidence": '"Brand: unknown"'}


def _record(page: str, **update: object) -> LabelRecord:
    base = LabelRecord(
        id=page,
        source="live",
        origin_dataset="some-fraud-list",
        origin_url=f"https://shop-{page[-3:]}.example/p",
        collected_at="2026-11-30T10:00:00+00:00",
        notes=json.dumps({"pool": "coi-recent", "list": "some-fraud-list", "fetched": "live"}),
    )
    return base.model_copy(update=update)


def _gold_corpus(tmp_path: Path) -> Corpus:
    corpus = Corpus(tmp_path)
    html = "<html><title>Teddy bear</title><body>Free shipping on everything</body></html>"
    corpus.add_many(
        [
            (_record("wli-aaa", label="scam", label_source="dataset", split_pin=GOLD_LOCK, split=GOLD_LOCK), html),
            (_record("dfc-bbb", origin_dataset=DATASET, split_pin=GOLD_CAL, split=GOLD_CAL), html),
            (_record("dfc-ccc", origin_dataset=DATASET), html),
        ]
    )
    rows = {p: {"id": p, "score": 12, "band": "junk_or_scam", "findings": [QUOTE, FINDING]} for p in corpus.labels()}
    (tmp_path / cand.GOLD_ROWS).parent.mkdir(parents=True)
    (tmp_path / cand.GOLD_ROWS).write_text("".join(json.dumps(rows[p]) + "\n" for p in ("wli-aaa", "dfc-bbb")))
    cand.write_results(corpus, {"dfc-ccc": rows["dfc-ccc"] | {"new_findings": []}})
    (tmp_path / cand.GOLD_SET).write_text(json.dumps({"ids": ["wli-aaa", "dfc-bbb"]}))
    queue = [cand.QueueItem(id=p, reason="random slice", priority=0.5) for p in ("dfc-bbb", "dfc-ccc")]
    (tmp_path / cand.QUEUE).write_text("".join(i.model_dump_json() + "\n" for i in queue))
    return corpus


def test_gold_pins_survive_the_split_even_unlabelled() -> None:
    records = [
        _record("a", split_pin=GOLD_CAL),
        _record("b", label="scam", label_source="dataset", split_pin=GOLD_LOCK),
        _record("c", label="scam", label_source="dataset"),
    ]
    splits = {r.id: r.split for r in assign_splits(records, 0.3, "seed")}
    assert splits["a"] == GOLD_CAL and splits["b"] == GOLD_LOCK and splits["c"] in {"train", "test"}


def test_pinning_gold_pages_moves_no_other_page() -> None:
    pages = [_record(f"p{i:02d}", label="scam", label_source="dataset") for i in range(40)]
    before = {r.id: r.split for r in assign_splits(pages, 0.3, "seed")}
    pinned = [r.model_copy(update={"split_pin": GOLD_LOCK}) if i % 4 == 0 else r for i, r in enumerate(pages)]
    after = {r.id: r.split for r in assign_splits(pinned, 0.3, "seed")}
    assert all(after[r.id] == GOLD_LOCK for r in pinned if r.split_pin)
    assert all(after[r.id] == before[r.id] for r in pinned if not r.split_pin)


def test_gold_pages_are_not_usable_nor_queued_nor_llm_labelled(tmp_path: Path) -> None:
    corpus = _gold_corpus(tmp_path)
    assert set(corpus.usable()) == {"dfc-ccc"}
    assert corpus.gold_ids() == {"wli-aaa", "dfc-bbb"}
    assert all(is_gold(corpus.labels()[p]) for p in corpus.gold_ids())
    assert [i.id for i in cand.build_queue(corpus, seed=7)] == ["dfc-ccc"]
    assert [i.id for i in cand.pages_to_label(corpus, "queue")] == ["dfc-ccc"]
    assert [r.id for r in llm_label.to_label(corpus, 10)] == ["dfc-ccc"]
    assert [i.id for i in cand.pages_to_label(corpus, "gold")] == ["wli-aaa", "dfc-bbb"]


def test_gold_screen_shows_the_page_and_its_findings_only(tmp_path: Path) -> None:
    corpus = _gold_corpus(tmp_path)
    record = corpus.labels()["wli-aaa"]
    row = cand.label_rows(corpus)["wli-aaa"]
    screen = cand.describe_gold(record, row, n=1, total=2, html=corpus.read_page("wli-aaa"))
    for leak in ("wli-", "scam", "dataset", "fraud-list", "coi-recent", "12", "junk_or_scam", "Brand: unknown"):
        assert leak not in screen, leak
    assert "No company identity (imprint) found." in screen and "copy: live, fetched 2026-11-30" in screen
    assert "https://shop-aaa.example/p" in screen  # the page's own URL is the page


def test_gold_batch_is_blind_and_asks_every_finding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    corpus = _gold_corpus(tmp_path)
    keys = iter(["4", "w", "1", "c"])
    monkeypatch.setattr(cand, "read_key", lambda: next(keys))
    cand.label(corpus, batch=5, mode="gold")
    labels = corpus.labels()
    assert (labels["wli-aaa"].level, labels["wli-aaa"].label_source, labels["wli-aaa"].split) == (
        4,
        "human",
        GOLD_LOCK,
    )
    decisions = [json.loads(x) for x in (tmp_path / cand.DECISIONS).read_text().splitlines()]
    assert [(d["id"], d["blind"], d["gold"], d["before"]) for d in decisions] == [
        ("wli-aaa", True, GOLD_LOCK, "scam"),
        ("dfc-bbb", True, GOLD_CAL, None),
    ]
    verdicts = [json.loads(x) for x in (tmp_path / cand.FINDING_LABELS).read_text().splitlines()]
    assert [(v["type"], v["verdict"], v["blind"]) for v in verdicts] == [
        ("imprint", "wrong", True),
        ("imprint", "correct", True),
    ]
    # Floris's gold labels are never examples, validation pages or agreement input.
    assert llm_label.human_decisions(corpus) == {}
    assert llm_label.human_findings(corpus) == {}
    assert cand.pages_to_label(corpus, "gold") == []


def test_copy_of_says_live_or_archived_without_the_source() -> None:
    archived = _record("x", source="wayback", notes="Wayback capture 20230508023928 of https://x.example/")
    assert cand.copy_of(archived) == "archived, captured 2023-05-08"
    assert cand.copy_of(_record("y", source="dataset", notes="Saved HTML from the dataset")) == "archived copy"
