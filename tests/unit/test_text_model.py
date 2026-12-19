"""
The local text embedding model (unfret.text_embeddings) on made-up titles and reviews in a few languages.

Downloads the pinned model and tokenizer once (about 135 MB) into ``~/.cache/unfret`` (or
``UNFRET_TEST_MODEL_DIR``).
"""

import asyncio
import os
from pathlib import Path

import numpy as np
import pytest

from unfret import text_embeddings
from unfret.config import settings
from unfret.graph.skills import reviews
from unfret.text_embeddings import EMBEDDING_DIM, LocalEmbeddings

TITLE = "Stainless steel insulated water bottle, 750 ml"
ON_TOPIC = [
    "Keeps my water cold all day, the steel feels sturdy and the lid doesn't leak.",
    "Houdt mijn water de hele dag koud, de fles lekt niet en past in mijn tas.",
    "Die Flasche hält Getränke stundenlang kalt und ist absolut dicht.",
]
OFF_TOPIC = [
    "The phone case cracked after a week and the camera cutout doesn't line up.",
    "Mijn hond vindt dit speeltje geweldig, maar de piep was na twee dagen kapot.",
    "Das Kleid ist viel zu groß und die Farbe sieht ganz anders aus als auf dem Foto.",
]


@pytest.fixture(scope="module")
def model() -> LocalEmbeddings:
    directory = Path(os.environ.get("UNFRET_TEST_MODEL_DIR", Path.home() / ".cache" / "unfret"))
    return LocalEmbeddings(text_embeddings.ensure_model(directory / "multilingual-e5-small-int8.onnx"))


def test_vectors_are_unit_length_and_deterministic(model: LocalEmbeddings) -> None:
    first = np.array(model.embed_documents([TITLE, *ON_TOPIC]))
    assert first.shape == (4, EMBEDDING_DIM)
    assert np.allclose(np.linalg.norm(first, axis=1), 1.0, atol=1e-5)
    assert np.allclose(first, np.array(model.embed_documents([TITLE, *ON_TOPIC])), atol=1e-6)
    # A text's vector doesn't depend on the texts embedded with it.
    assert np.allclose(first[1], model.embed_query(ON_TOPIC[0]), atol=1e-5)


def test_reviews_about_the_product_score_higher_in_every_language(
    model: LocalEmbeddings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "embedding_provider", "local")
    vectors = np.array(asyncio.run(model.aembed_documents([TITLE, *ON_TOPIC, *OFF_TOPIC])))
    similarities = vectors[1:] @ vectors[0]
    on, off = similarities[: len(ON_TOPIC)], similarities[len(ON_TOPIC) :]
    assert on.min() > off.max()
    # Reviews about the product stay above the review check's threshold for this model.
    assert on.min() > reviews.off_topic_threshold()


def test_a_missing_model_fails_the_call_not_the_import(tmp_path: Path) -> None:
    missing = LocalEmbeddings(tmp_path / "absent.onnx")
    assert not missing.available()
    with pytest.raises(FileNotFoundError):
        missing.embed_documents(["anything"])
